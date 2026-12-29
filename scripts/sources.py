"""Find new albums from ListenBrainz, Apple Music and Deezer, and filter out the clutter."""
import datetime as dt
import re
import urllib.error
import urllib.parse
from collections import Counter

from common import DAY, album_key, get_json, log

VARIOUS_ARTISTS = "89ad4ac3-39f7-470e-963a-56509c546377"
CHART_COUNTRIES = {"ng": "Nigeria", "gh": "Ghana", "ke": "Kenya", "za": "South Africa", "ci": "Ivory Coast", "sn": "Senegal"}
CHART_GENRES = {"African", "Musique africaine"}
CHART_MAX_AGE = dt.timedelta(weeks=6)
AI_TAGS = {"ai", "ai generated", "ai-generated", "ai music", "artificial intelligence", "suno", "udio"}
REISSUE = re.compile(r"\b(deluxe|remaster(ed)?|anniversary|expanded edition|reissue)\b", re.I)

# Apple lists these as albums too
NOT_AN_ALBUM = re.compile(r" - (EP|Single)$|\bDJ Mix\b|^Apple Music Live\b", re.I)


def listenbrainz(start, end):
    """Albums from MusicBrainz released from start to end, both included."""
    middle = start + (end - start) // 2
    days = max((end - middle).days, (middle - start).days) + 1
    query = urllib.parse.urlencode({"release_date": middle.isoformat(), "days": days, "sort": "release_date"})
    data = get_json(f"https://api.listenbrainz.org/1/explore/fresh-releases/?{query}")
    return parse_listenbrainz(data["payload"]["releases"], start, end)


def parse_listenbrainz(releases, start, end):
    albums = {}
    for release in releases:
        date, group = release.get("release_date") or "", release.get("release_group_mbid")
        if not group or release.get("release_group_primary_type") != "Album" or not start.isoformat() <= date <= end.isoformat():
            continue
        albums.setdefault(group, {
            "id": f"mb:{group}",
            "mbid": group,
            "release_mbid": release.get("release_mbid"),
            "artist_mbids": release.get("artist_mbids") or [],
            "artist": release["artist_credit_name"],
            "title": release["release_name"],
            "release_date": date,
            "type": release.get("release_group_secondary_type"),
            "tags": release.get("release_tags") or [],
            "source": "listenbrainz",
            "source_url": None,
            "cover_url": f"https://coverartarchive.org/release-group/{group}/front-500" if release.get("caa_id") else None,
        })
    return list(albums.values())


def filter_listenbrainz(albums):
    """Drop compilations, reissues, AI albums and people who upload several albums a week."""
    per_artist = Counter(album["artist"] for album in albums)

    def keep(album):
        return (
            album["type"] in (None, "Live", "Demo")  # Live and Demo also need a known artist: see gather.py
            and VARIOUS_ARTISTS not in album["artist_mbids"]
            and album["artist"] != "Various Artists"
            and per_artist[album["artist"]] < 3
            and not AI_TAGS & {tag.lower() for tag in album["tags"]}
            and not REISSUE.search(album["title"])
        )
    return [album for album in albums if keep(album)]


def is_recent(date, today):
    return (today - CHART_MAX_AGE).isoformat() <= (date or "") <= today.isoformat()


def apple(today):
    """New albums in African countries' Apple Music charts."""
    albums = []
    for code, country in CHART_COUNTRIES.items():
        url = f"https://rss.marketingtools.apple.com/api/v2/{code}/music/most-played/50/albums.json"
        try:
            albums += parse_apple(get_json(url)["feed"]["results"], country, today)
        except (OSError, ValueError, KeyError) as error:
            log(f"  Skipping Apple's {country} chart: {error}")
    return albums


def parse_apple(results, country, today):
    return [{
        "id": f"apple:{result['id']}",
        "mbid": None,
        "artist": result["artistName"],
        "title": result["name"],
        "release_date": result["releaseDate"],
        "type": None,
        "tags": [genre["name"] for genre in result["genres"] if genre["name"] not in ("Music", "Musique")],
        "chart": f"Apple Music {country}, number {position}",
        "source": "apple",
        "source_url": result["url"],
        "cover_url": result["artworkUrl100"].replace("100x100bb", "600x600bb"),
    } for position, result in enumerate(results, 1)
        if is_recent(result.get("releaseDate"), today) and not NOT_AN_ALBUM.search(result["name"])
        and CHART_GENRES & {genre["name"] for genre in result["genres"]}]


def deezer(today):
    """New albums in Deezer's African chart: only a few, but less mainstream."""
    albums = []
    try:
        chart = get_json("https://api.deezer.com/editorial/2/charts")["albums"]["data"]
        for listed in chart:
            album = get_json(f"https://api.deezer.com/album/{listed['id']}", 7 * DAY)
            if is_recent(album.get("release_date"), today) and album.get("record_type") == "album":
                albums.append({
                    "id": f"deezer:{album['id']}",
                    "mbid": None,
                    "artist": album["artist"]["name"],
                    "title": album["title"],
                    "release_date": album["release_date"],
                    "type": None,
                    "tags": [genre["name"] for genre in album.get("genres", {}).get("data", [])],
                    "chart": "Deezer African albums",
                    "source": "deezer",
                    "source_url": album["link"],
                    "cover_url": album.get("cover_big"),
                })
    except (OSError, ValueError, KeyError) as error:
        log(f"  Skipping Deezer's chart: {error}")
    return albums


def find_candidates(start, end, featured):
    """Every album worth considering. featured holds the album keys and IDs already on the site."""
    found = listenbrainz(start, end)
    kept = filter_listenbrainz(found)
    charts = deezer(end) + apple(end)
    log(f"  {len(found)} albums from ListenBrainz, {len(kept)} after filtering; {len(charts)} from African charts")
    candidates = {}
    for album in charts + kept:  # charts first, so that an album in both keeps its chart position
        key = album_key(album["artist"], album["title"])
        if key not in featured and album["id"] not in featured:
            candidates.setdefault(key, album)
    return list(candidates.values())
