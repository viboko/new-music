#!/usr/bin/env python3
"""Find new albums from around the world, pick some, write about them and add them to this week's file.

Usage: python3 scripts/gather.py [days]                look back this many days from today (default 7)
       python3 scripts/gather.py [days] --candidates   only list what it would choose from
       python3 scripts/gather.py --spotify             fill in missing Spotify links in the existing week files

Each run adds about 20 albums per 7 days, leaving out any already on the site. If it stops part way, run it
again: finished work is kept in data/cache/.
"""
import argparse
import datetime as dt
import sys

import weeks
from common import CACHE, WEEKS, PipelineError, load_env, log, read_json, write_json
from lookup import MusicBrainz, Spotify
from notes import pick, write_notes
from sources import find_candidates

ALBUMS_PER_WEEK = 20
MOST_ALBUMS = 60


def add_lookups(candidates, spotify, musicbrainz):
    """Keep the albums that are on Spotify, adding their links and covers, and what's known about the artists."""
    kept = []
    for done, album in enumerate(candidates, 1):
        if done % 50 == 0:
            log(f"  {done} of {len(candidates)}")
        match = spotify.find(album)
        if not match and album.get("release_mbid"):
            linked = musicbrainz.spotify_id(album["release_mbid"])
            match = spotify.album(linked) if linked else None
        if not match:
            continue
        artist = musicbrainz.artist(album["artist_mbids"][0]) if album.get("artist_mbids") else {}
        if album["type"] in ("Live", "Demo") and not artist.get("established"):
            continue
        kept.append({**album, **artist, "spotify_url": match["spotify_url"], "cover_url": match["cover_url"] or album["cover_url"]})
    return kept


def finished_album(album, note):
    """An album as the site stores it. Only the writing comes from Claude; the facts and Spotify link don't."""
    return {
        **{field: album[field] for field in ("id", "mbid", "artist", "title", "release_date")},
        "country": note["country"].strip().upper(),
        "place_genre": note["place_genre"].strip(),
        **{field: album[field] for field in ("source", "source_url", "spotify_url", "cover_url")},
        "description": note["description"].strip(),
        "description_by": "claude",
        "links": note["links"],
        "sources": [url for url in note["sources"] if weeks.is_web_url(url)],
    }


def merge(week, name, start, end, albums, now):
    """Add albums to a week, or start a new one."""
    window = (week or {}).get("window", {"from": start.isoformat(), "to": end.isoformat()})
    return {
        **(week or {}),
        "week": name,
        "window": {"from": min(window["from"], start.isoformat()), "to": max(window["to"], end.isoformat())},
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "albums": (week or {}).get("albums", []) + albums,
    }


def week_name(day):
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def gather(days, only_candidates=False):
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    count = min(MOST_ALBUMS, max(3, round(days * ALBUMS_PER_WEEK / 7)))
    spotify, musicbrainz = Spotify(), MusicBrainz()

    log(f"Finding albums released from {start} to {end}")
    candidates = find_candidates(start, end, weeks.featured(weeks.load_weeks()))
    log(f"Looking up {len(candidates)} albums on Spotify and MusicBrainz (several minutes the first time)")
    candidates = add_lookups(candidates, spotify, musicbrainz)
    log(f"  {len(candidates)} are on Spotify")
    if only_candidates:
        for album in candidates:
            log(f"{album['release_date']}  {album['artist']} – {album['title']}  ({album.get('country') or album.get('chart') or 'country unknown'})")
        return
    if not candidates:
        raise PipelineError("Found nothing new to add.")

    log(f"Asking Claude to pick about {count}")
    chosen = pick(candidates, count)
    log("Researching and writing the notes")
    known, albums = weeks.countries(), []
    for album, note in write_notes(chosen, count):
        album = finished_album(album, note)
        problems = weeks.problems_with(album, known)
        if problems:
            log(f"  Left out {album['artist']} – {album['title']}: it {', '.join(problems)}")
        else:
            albums.append(album)
    if len(albums) < min(count, len(candidates)) / 2:
        raise PipelineError(f"Only {len(albums)} of {count} albums worked out, so nothing was saved.")

    name = week_name(end)
    path = WEEKS / f"{name}.json"
    existing = read_json(path) if path.exists() else None
    write_json(path, merge(existing, name, start, end, albums, dt.datetime.now(dt.timezone.utc)))
    weeks.write_index()
    summary = "\n".join(f"- {album['artist']} – {album['title']} ({album['place_genre']})" for album in albums)
    (CACHE / "summary.md").write_text(summary + "\n", encoding="utf-8")
    log(f"Added {len(albums)} albums to data/weeks/{name}.json")


def fill_spotify():
    """Find Spotify links for albums that don't have one yet."""
    musicbrainz = MusicBrainz()
    try:
        spotify = Spotify()
    except PipelineError as error:
        log(f"{error}\nUsing only the links MusicBrainz has.")
        spotify = None
    for name, week in weeks.load_weeks().items():
        missing = [album for album in week["albums"] if not album["spotify_url"]]
        for album in missing:
            match = spotify.find(album) if spotify else None
            if not match and album["mbid"]:
                linked = next(filter(None, map(musicbrainz.spotify_id, musicbrainz.releases(album["mbid"]))), None)
                if linked:
                    match = spotify.album(linked) if spotify else {"spotify_url": f"https://open.spotify.com/album/{linked}", "cover_url": None}
            if match:
                album["spotify_url"] = match["spotify_url"]
                album["cover_url"] = match["cover_url"] or album["cover_url"]
            log(f"{'found  ' if match else 'missing'} {album['artist']} – {album['title']}")
        if missing:
            write_json(WEEKS / f"{name}.json", week)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("days", nargs="?", type=int, default=7)
    parser.add_argument("--candidates", action="store_true")
    parser.add_argument("--spotify", action="store_true")
    options = parser.parse_args()
    if not 1 <= options.days <= 90:
        parser.error("days must be from 1 to 90")
    load_env()
    try:
        fill_spotify() if options.spotify else gather(options.days, options.candidates)
    except PipelineError as error:
        sys.exit(f"\n{error}")


if __name__ == "__main__":
    main()
