"""The week files the site reads: loading, checking and listing them.

Usage: python3 scripts/weeks.py          check every week file, and rebuild data/index.json
"""
import datetime as dt
import re
import sys

from common import DATA, ROOT, WEEKS, album_key, read_json, write_json
from lookup import SPOTIFY_ALBUM

FIELDS = ("id", "mbid", "artist", "title", "release_date", "country", "place_genre", "source", "source_url",
          "spotify_url", "cover_url", "description", "description_by", "links", "sources")
SOURCES = ("listenbrainz", "apple", "deezer")
# Places with their own country code that the map doesn't draw separately. The site lists them under "Not on the map".
OFF_THE_MAP = {"BES", "CCK", "CXR", "GIB", "GLP", "GUF", "MTQ", "MYT", "REU", "SJM", "TKL", "TUV"}


def countries():
    return {country["iso"] for country in read_json(ROOT / "site" / "map.json")["countries"]} | OFF_THE_MAP


def load_weeks():
    return {path.stem: read_json(path) for path in sorted(WEEKS.glob("*.json"))}


def featured(weeks):
    """The IDs and album keys of everything on the site, so that nothing is picked twice."""
    albums = [album for week in weeks.values() for album in week["albums"]]
    return {album["id"] for album in albums} | {album_key(album["artist"], album["title"]) for album in albums}


def is_web_url(url):
    return isinstance(url, str) and re.match(r"https?://[^\s/]+\.[^\s]+$", url) is not None


def problems_with(album, known_countries):
    problems = [f"has no {field}" for field in FIELDS if field not in album]
    if problems:
        return problems
    # The first week was written by hand, before links and Spotify matches were required.
    by_hand = album["description_by"] == "claude-chat-prototype"
    if not re.match(r"(mb|apple|deezer):[\w-]+$", album["id"]):
        problems.append(f"has a bad id: {album['id']}")
    for field in ("artist", "title", "place_genre", "description"):
        if not isinstance(album[field], str) or not album[field].strip():
            problems.append(f"has an empty {field}")
    try:
        dt.date.fromisoformat(album["release_date"])
    except (TypeError, ValueError):
        problems.append(f"has a bad release_date: {album['release_date']}")
    if album["country"] not in known_countries:
        problems.append(f"has an unknown country: {album['country']}")
    if album["source"] not in SOURCES:
        problems.append(f"has an unknown source: {album['source']}")
    if not (album["spotify_url"] is None and by_hand) and not SPOTIFY_ALBUM.match(album["spotify_url"] or ""):
        problems.append(f"has no direct Spotify link: {album['spotify_url']}")
    for url in [album["cover_url"], album["source_url"], *album["sources"], *(link.get("url") for link in album["links"])]:
        if url is not None and not is_web_url(url):
            problems.append(f"has a bad URL: {url}")
    if any(not link.get("title") for link in album["links"]):
        problems.append("has a link with no title")
    words = len(str(album["description"]).split())
    if not by_hand and not 40 <= words <= 320:
        problems.append(f"has a {words}-word description")
    return problems


def check(weeks):
    known, seen, problems = countries(), {}, []
    for name, week in weeks.items():
        if week.get("week") != name or not re.match(r"\d{4}-W\d\d$", name):
            problems.append(f"{name}: the week doesn't match the file name")
        for album in week["albums"]:
            label = f"{name}: {album.get('artist')} – {album.get('title')}"
            problems += [f"{label} {problem}" for problem in problems_with(album, known)]
            if album.get("id") in seen:
                problems.append(f"{label} is also in {seen[album['id']]}")
            seen[album.get("id")] = name
    return problems


def write_index():
    write_json(DATA / "index.json", {"weeks": sorted((path.stem for path in WEEKS.glob("*.json")), reverse=True)})


if __name__ == "__main__":
    found = check(load_weeks())
    if found:
        sys.exit("\n".join(found))
    write_index()
    print("All week files are fine")
