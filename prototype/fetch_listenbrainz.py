#!/usr/bin/env python3
"""Fetch a week of new releases from ListenBrainz "fresh releases" and print CSV.

Usage: python3 music_week.py 2026-12-12 2026-12-18 > week.csv
Standard library only. One request; data comes from MusicBrainz via ListenBrainz.
"""
import csv
import datetime as dt
import json
import sys
import urllib.parse
import urllib.request

UA = "Albums2027/0.1 ( https://github.com/viboko )"


def main(start, end):
    d0 = dt.date.fromisoformat(start)
    d1 = dt.date.fromisoformat(end)
    pivot = d0 + (d1 - d0) // 2
    days = max((d1 - pivot).days, (pivot - d0).days) + 1
    url = "https://api.listenbrainz.org/1/explore/fresh-releases/?" + urllib.parse.urlencode(
        {"release_date": pivot.isoformat(), "days": days, "sort": "release_date"}
    )
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)

    payload = data.get("payload", data)
    releases = payload.get("releases", payload) if isinstance(payload, dict) else payload

    seen = {}
    counts = {}
    for rel in releases:
        date = rel.get("release_date") or ""
        if not (start <= date <= end):
            continue
        ptype = rel.get("release_group_primary_type") or ""
        counts[ptype] = counts.get(ptype, 0) + 1
        if ptype != "Album":
            continue
        rgid = rel.get("release_group_mbid") or rel.get("release_mbid")
        if rgid in seen:
            continue
        seen[rgid] = {
            "date": date,
            "artist": rel.get("artist_credit_name", ""),
            "title": rel.get("release_name", ""),
            "secondary_type": rel.get("release_group_secondary_type") or "",
            "tags": ";".join(rel.get("release_tags") or []),
            "listens": rel.get("listen_count", ""),
            "mbid": rgid,
        }

    rows = sorted(seen.values(), key=lambda r: (r["date"], r["artist"].lower()))
    w = csv.DictWriter(sys.stdout, fieldnames=["date", "artist", "title", "secondary_type", "tags", "listens", "mbid"])
    w.writeheader()
    w.writerows(rows)
    print(f"all types in range: {counts}", file=sys.stderr)
    print(f"{len(rows)} distinct albums written", file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
