"""Tests for the gathering pipeline. Nothing here uses the network."""
import csv
import datetime as dt
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import common  # noqa: E402
import gather  # noqa: E402
import lookup  # noqa: E402
import notes  # noqa: E402
import sources  # noqa: E402
import weeks  # noqa: E402

ID = "2RcVhJrn8tR5VWkMm3eDl9"
SPOTIFY_URL = f"https://open.spotify.com/album/{ID}"


def release(**changes):
    return {
        "artist_credit_name": "Someone", "artist_mbids": ["a1"], "caa_id": None, "release_date": "2026-12-20",
        "release_group_mbid": "g1", "release_group_primary_type": "Album", "release_mbid": "r1",
        "release_name": "Something", "release_tags": [], **changes}


def candidate(number=1, **changes):
    return {
        "id": f"mb:g{number}", "mbid": f"g{number}", "release_mbid": f"r{number}", "artist_mbids": [f"a{number}"],
        "artist": f"Artist {'abcdefghij'[number % 10]}{number}", "title": f"Title {number}", "release_date": "2026-12-20",
        "type": None, "tags": [], "source": "listenbrainz", "source_url": None, "cover_url": None,
        "spotify_url": SPOTIFY_URL, "country": "ML", **changes}


def note(**changes):
    return {
        "suitable": True, "reason": "", "country": "MLI", "place_genre": "Mali · kora", "description": "word " * 120,
        "links": [{"title": "On Wikipedia", "url": "https://en.wikipedia.org/wiki/Kora"}],
        "sources": ["https://example.com/review"], **changes}


def item(**changes):
    return {"id": ID, "name": "Something", "artists": [{"name": "Someone"}], "release_date": "2026-12-20",
            "album_type": "album", "total_tracks": 10, "images": [], **changes}


class Text(unittest.TestCase):
    def test_normalise(self):
        self.assertEqual(common.normalise("Djelimady N°1, Été!"), common.normalise("djelimady n°1 ete"))
        self.assertEqual(common.normalise("Don’t & Won't"), "dont and wont")
        self.assertEqual(common.normalise("Твоя"), "твоя")
        self.assertTrue(common.normalise("여음"))

    def test_album_key_ignores_editions(self):
        self.assertEqual(common.album_key("Seyi Vibez", "SWAGUU (Deluxe)"), common.album_key("seyi vibez", "Swaguu"))

    def test_env_file_does_not_override(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"NM_A": "real"}):
            path = Path(folder) / ".env"
            path.write_text("# comment\nNM_A=file\nexport NM_B=\"two\"\n")
            common.load_env(path)
            self.assertEqual((os.environ["NM_A"], os.environ["NM_B"]), ("real", "two"))


class Sources(unittest.TestCase):
    start, end = dt.date(2026, 12, 19), dt.date(2026, 12, 25)

    def parse(self, *releases):
        return sources.parse_listenbrainz(releases, self.start, self.end)

    def test_listenbrainz_keeps_albums_in_the_window(self):
        found = self.parse(
            release(), release(), release(release_group_mbid="g2", release_date="2026-12-18"),
            release(release_group_mbid="g3", release_group_primary_type="Single"))
        self.assertEqual([album["id"] for album in found], ["mb:g1"])

    def test_filter(self):
        rejected = [
            release(release_group_secondary_type="Compilation"), release(artist_credit_name="Various Artists"),
            release(release_tags=["pop", "AI"]), release(release_name="Something (Deluxe Edition)"),
            release(release_name="Something (2026 Remaster)" .replace("Remaster", "Remastered"))]
        for change in rejected:
            self.assertEqual(sources.filter_listenbrainz(self.parse(change)), [], change)
        for change in [release(), release(release_group_secondary_type="Live"), release(release_tags=["thai", "ambient"])]:
            self.assertEqual(len(sources.filter_listenbrainz(self.parse(change))), 1, change)

    def test_filter_drops_prolific_uploaders(self):
        found = self.parse(*[release(release_group_mbid=f"g{n}") for n in range(3)], release(release_group_mbid="x", artist_credit_name="Other"))
        self.assertEqual([album["artist"] for album in sources.filter_listenbrainz(found)], ["Other"])

    def test_filter_on_a_real_week(self):
        with open(ROOT / "prototype/data/listenbrainz-2026-12-12_18.csv", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        found = sources.parse_listenbrainz([release(
            artist_credit_name=row["artist"], release_name=row["title"], release_date=row["date"], release_group_mbid=row["mbid"],
            release_group_secondary_type=row["secondary_type"] or None, release_tags=row["tags"].split(";")) for row in rows],
            dt.date(2026, 12, 12), dt.date(2026, 12, 18))
        self.assertEqual(len(found), 576)
        self.assertTrue(250 < len(sources.filter_listenbrainz(found)) < 420)

    def test_apple(self):
        def result(**changes):
            return {"id": "1", "artistName": "A", "name": "B", "releaseDate": "2026-12-01", "url": "https://music.apple.com/x",
                    "artworkUrl100": "https://x.com/100x100bb.jpg", "genres": [{"name": "African"}, {"name": "Music"}], **changes}
        found = sources.parse_apple([
            result(), result(id="2", releaseDate="2026-10-01"), result(id="3", releaseDate="2027-01-15"),
            result(id="4", genres=[{"name": "Hip-Hop/Rap"}]), result(id="5", name="B - EP"),
            result(id="6", name="NYE 2027 (DJ Mix)"), result(id="7", name="Apple Music Live")], "Nigeria", self.end)
        self.assertEqual([album["id"] for album in found], ["apple:1"])
        self.assertEqual(found[0]["cover_url"], "https://x.com/600x600bb.jpg")
        self.assertEqual(found[0]["tags"], ["African"])

    def test_candidates_leave_out_featured_albums_and_duplicates(self):
        a, b, c = candidate(1), candidate(2), candidate(3)
        chart = candidate(1, id="apple:1", title="TITLE 1 (Deluxe)")
        with mock.patch.object(sources, "listenbrainz", return_value=[a, b, c]), \
                mock.patch.object(sources, "apple", return_value=[chart]), mock.patch.object(sources, "deezer", return_value=[]), \
                mock.patch.object(sources, "log"):
            found = sources.find_candidates(self.start, self.end, {common.album_key(b["artist"], b["title"])})
        self.assertEqual([album["id"] for album in found], ["apple:1", "mb:g3"])


class SpotifyMatching(unittest.TestCase):
    def match(self, items, **album):
        return lookup.best_match({"artist": "Someone", "title": "Something", "release_date": "2026-12-20", **album}, items)

    def test_matches_despite_case_accents_and_editions(self):
        self.assertTrue(self.match([item(name="SÓMETHING (Deluxe)", artists=[{"name": "SOMEONE"}])]))

    def test_prefers_the_exact_title(self):
        found = self.match([item(id="deluxe", name="Something (Deluxe)"), item(id="plain")])
        self.assertEqual(found["id"], "plain")

    def test_rejects_wrong_ones(self):
        for wrong in [item(name="Something Else"), item(artists=[{"name": "Some"}]), item(release_date="2019-01-01"),
                      item(release_date="2019"), item(album_type="single", total_tracks=1)]:
            self.assertIsNone(self.match([wrong]), wrong)

    def test_vague_dates_and_long_singles(self):
        self.assertTrue(self.match([item(release_date="2026")]))
        self.assertTrue(self.match([item(album_type="single", total_tracks=6)]))

    def test_artist_credits(self):
        self.assertTrue(lookup.same_artist("Jeezy & Metro Boomin", [{"name": "Metro Boomin"}]))
        self.assertTrue(lookup.same_artist("滅火器 (Fire EX.)", [{"name": "Fire EX."}]))
        self.assertTrue(lookup.same_artist("滅火器 (Fire EX.)", [{"name": "滅火器"}]))
        self.assertFalse(lookup.same_artist("Metronome", [{"name": "Metro"}]))

    def test_searches_by_title_when_the_artist_is_worded_differently(self):
        spotify = lookup.Spotify.__new__(lookup.Spotify)
        found = item(name="LA VIE EN ROSE", artists=[{"name": "Quartier Latin"}, {"name": "Koffi Olomide"}])
        other = item(name="La Vie en Rose", artists=[{"name": "Emily Watts"}])
        spotify.get = lambda path, q, **_: {"albums": {"items": [other, found] if "year:2026" in q else [other]}}
        album = {"artist": "Quartier Latin International", "title": "La Vie en Rose", "release_date": "2026-12-20"}
        self.assertEqual(spotify.find(album)["spotify_url"], SPOTIFY_URL)
        self.assertIsNone(spotify.find({**album, "artist": "Someone Else"}))

    def test_spotify_id(self):
        self.assertEqual(lookup.spotify_id_from(["https://x.com", f"https://open.spotify.com/intl-de/album/{ID}?si=1"]), ID)
        self.assertIsNone(lookup.spotify_id_from([f"https://open.spotify.com/artist/{ID}"]))


class Notes(unittest.TestCase):
    def test_pick_ignores_unknown_ids_and_repeated_artists(self):
        candidates = [candidate(1), candidate(2), candidate(3, artist=candidate(1)["artist"])]
        answer = {"picks": ["mb:g1", "made-up", "mb:g1", "mb:g3"], "reserves": ["mb:g2"]}
        self.assertEqual([a["id"] for a in notes.pick(candidates, 2, lambda *_: answer)], ["mb:g1", "mb:g2"])

    def test_reserves_replace_unsuitable_albums(self):
        def describe(album):
            if album["id"] == "mb:g2":
                raise common.PipelineError("broke")
            return note(suitable=album["id"] != "mb:g1", reason="AI")
        with mock.patch.object(notes, "log"):
            done = notes.write_notes([candidate(n) for n in range(1, 6)], 2, describe, lambda url: True)
        self.assertEqual([album["id"] for album, _ in done], ["mb:g3", "mb:g4"])

    def test_dead_links_are_dropped(self):
        with mock.patch.object(notes, "log"):
            done = notes.write_notes([candidate()], 1, lambda album: note(), lambda url: False)
        self.assertEqual(done[0][1]["links"], [])

    def test_links_to_this_computer_are_refused(self):
        for url in ["http://localhost/x", "http://127.0.0.1/", "file:///etc/passwd", "javascript:alert(1)"]:
            self.assertFalse(notes.link_works(url), url)

    def test_claude_never_uses_a_paid_key(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "claude"
            fake.write_text("#!/usr/bin/env python3\nimport json, os, sys\nsys.stdin.read()\n"
                            "print(json.dumps({'structured_output': {'key': os.environ.get('ANTHROPIC_API_KEY'), 'args': sys.argv}}))\n")
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            with mock.patch.dict(os.environ, {"CLAUDE_BIN": str(fake), "ANTHROPIC_API_KEY": "secret"}), \
                    mock.patch.object(common, "CACHE", Path(folder) / "cache"):
                answer = notes.ask_claude("hello", {}, "WebSearch")
        self.assertIsNone(answer["key"])
        self.assertEqual(answer["args"][answer["args"].index("--tools") + 1], "WebSearch")


class Weeks(unittest.TestCase):
    def problems(self, **changes):
        return weeks.problems_with({**gather.finished_album(candidate(), note()), **changes}, {"MLI"})

    def test_real_week_files_are_valid(self):
        self.assertEqual(weeks.check(weeks.load_weeks()), [])

    def test_a_good_album(self):
        self.assertEqual(self.problems(), [])

    def test_bad_albums(self):
        for change in [{"spotify_url": None}, {"spotify_url": "https://open.spotify.com/search/x"}, {"country": "ML"},
                       {"release_date": "2026"}, {"description": "Too short"}, {"title": ""}, {"source": "x"},
                       {"links": [{"title": "x", "url": "javascript:alert(1)"}]}, {"links": [{"title": "", "url": "https://a.com/x"}]}]:
            self.assertEqual(len(self.problems(**change)), 1, change)

    def test_dates_outside_the_window_are_fine(self):
        self.assertEqual(self.problems(release_date="2026-11-01"), [])

    def test_week_names(self):
        self.assertEqual(gather.week_name(dt.date(2026, 12, 29)), "2026-W53")
        self.assertEqual(gather.week_name(dt.date(2027, 1, 2)), "2026-W53")
        self.assertEqual(gather.week_name(dt.date(2027, 1, 9)), "2027-W01")

    def test_merge_adds_to_a_week(self):
        now = dt.datetime(2027, 1, 2, 7)
        first = gather.merge(None, "2026-W53", dt.date(2026, 12, 22), dt.date(2026, 12, 29), ["a"], now)
        second = gather.merge(first, "2026-W53", dt.date(2026, 12, 26), dt.date(2027, 1, 2), ["b"], now)
        self.assertEqual(second["window"], {"from": "2026-12-22", "to": "2027-01-02"})
        self.assertEqual(second["albums"], ["a", "b"])


class WholeRun(unittest.TestCase):
    """Runs gather() with everything outside this repo faked."""

    def test_gather(self):
        candidates = [candidate(n) for n in range(1, 31)] + [candidate(31, type="Live")]
        spotify, musicbrainz = mock.Mock(), mock.Mock()
        spotify.find.side_effect = lambda album: None if album["id"] == "mb:g30" else {"spotify_url": SPOTIFY_URL, "cover_url": "https://i.scdn.co/image/x"}
        musicbrainz.spotify_id.return_value = None
        musicbrainz.artist.return_value = {"country": "ML", "established": False}

        def ask(prompt, schema, tools=""):
            if schema is notes.PICKS:
                self.assertNotIn("{{", prompt)
                self.assertNotIn('"mb:g31"', prompt)  # a live album by someone unknown
                return {"picks": [f"mb:g{n}" for n in range(1, 20)] + ["mb:g30"], "reserves": ["mb:g21", "mb:g22", "mb:g23", "mb:g24"]}
            return note(suitable='"Title 5"' not in prompt)

        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            patches = [
                mock.patch.object(gather, "Spotify", return_value=spotify), mock.patch.object(gather, "MusicBrainz", return_value=musicbrainz),
                mock.patch.object(gather, "find_candidates", return_value=candidates), mock.patch.object(gather, "log"), mock.patch.object(notes, "log"),
                mock.patch.object(gather, "WEEKS", data / "weeks"), mock.patch.object(weeks, "WEEKS", data / "weeks"),
                mock.patch.object(weeks, "DATA", data), mock.patch.object(gather, "CACHE", data),
                mock.patch.object(gather, "pick", lambda c, n: notes.pick(c, n, ask)),
                mock.patch.object(gather, "write_notes", lambda c, n: notes.write_notes(c, n, lambda a: notes.describe(a, ask), lambda url: True))]
            for patch in patches:
                patch.start()
                self.addCleanup(patch.stop)
            gather.gather(7)
            name = gather.week_name(dt.date.today())
            week = json.loads((data / "weeks" / f"{name}.json").read_text(encoding="utf-8"))
            self.assertEqual(json.loads((data / "index.json").read_text()), {"weeks": [name]})
            self.assertEqual(weeks.check({name: week}), [])
        ids = [album["id"] for album in week["albums"]]
        self.assertEqual(len(ids), 20)
        self.assertNotIn("mb:g30", ids)  # not on Spotify, so g21 takes its place, and g22 replaces the unsuitable g5
        self.assertEqual(ids[-2:], ["mb:g21", "mb:g22"])
        self.assertEqual(spotify.find.call_count, 22)  # Spotify limits requests, so the rest are never looked up
        self.assertEqual(week["albums"][0]["cover_url"], "https://i.scdn.co/image/x")


if __name__ == "__main__":
    unittest.main()
