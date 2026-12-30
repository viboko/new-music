"""Look albums up on Spotify, for a direct link and cover, and on MusicBrainz, for the artist's country."""
import base64
import datetime as dt
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from common import DAY, PipelineError, USER_AGENT, cached, fetch, normalise, without_brackets

SPOTIFY_ALBUM = re.compile(r"^https://open\.spotify\.com/(?:intl-\w+/)?album/([A-Za-z0-9]{22})\b")
CLOSE_ENOUGH = dt.timedelta(days=60)


# ---------- MusicBrainz ----------

class MusicBrainz:
    """Lookups only, at most one a second, as MusicBrainz asks. Its search is unreliable: see docs/RESEARCH.md."""
    last_request = 0.0

    def get(self, path):
        url = f"https://musicbrainz.org/ws/2/{path}&fmt=json"

        def request():
            time.sleep(max(0, self.last_request + 1.1 - time.monotonic()))
            try:
                return fetch(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return {}
                raise
            finally:
                self.last_request = time.monotonic()
        return cached("http", url, 30 * DAY, request)

    def artist(self, mbid):
        """Where the artist is from, and whether they're known enough to be on Wikipedia or Wikidata."""
        artist = self.get(f"artist/{mbid}?inc=url-rels")
        links = [relation["url"]["resource"] for relation in artist.get("relations", []) if "url" in relation]
        return {
            "country": artist.get("country") or (artist.get("area") or {}).get("name"),
            "established": any("wikidata.org" in link or "wikipedia.org" in link for link in links),
        }

    def spotify_id(self, release_mbid):
        """The release's Spotify album ID, if someone has linked it."""
        release = self.get(f"release/{release_mbid}?inc=url-rels")
        return spotify_id_from(relation["url"]["resource"] for relation in release.get("relations", []) if "url" in relation)

    def releases(self, group_mbid):
        return [release["id"] for release in self.get(f"release-group/{group_mbid}?inc=releases").get("releases", [])]


def spotify_id_from(urls):
    return next((match[1] for match in map(SPOTIFY_ALBUM.match, urls) if match), None)


# ---------- Spotify ----------

class Spotify:
    """Personal apps have a limit on their total requests, so make as few as possible. See docs/RESEARCH.md."""
    last_request = 0.0

    def __init__(self):
        client, secret = os.environ.get("SPOTIFY_CLIENT_ID"), os.environ.get("SPOTIFY_CLIENT_SECRET")
        if not client or not secret:
            raise PipelineError(
                "Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET, in the environment or in .env.\n"
                "Create an app at https://developer.spotify.com/dashboard to get them.")
        self.market = os.environ.get("SPOTIFY_MARKET", "GB")
        login = base64.b64encode(f"{client}:{secret}".encode()).decode()
        try:
            token = fetch(urllib.request.Request(
                "https://accounts.spotify.com/api/token", data=b"grant_type=client_credentials",
                headers={"Authorization": f"Basic {login}"}))["access_token"]
        except urllib.error.HTTPError as error:
            raise PipelineError(f"Spotify didn't accept the client ID and secret ({error.code}).")
        self.headers = {"Authorization": f"Bearer {token}"}

    def get(self, path, **query):
        query = urllib.parse.urlencode({**query, "market": self.market})
        url = f"https://api.spotify.com/v1/{path}?{query}"

        def request():
            time.sleep(max(0, self.last_request + 1 - time.monotonic()))
            self.last_request = time.monotonic()
            return fetch(urllib.request.Request(url, headers=self.headers))
        return cached("http", url, DAY, request)

    def find(self, album):
        """The matching Spotify album's link and cover, or None."""
        artist, title = without_brackets(album["artist"]), without_brackets(album["title"])
        queries = (
            f'album:"{title}" artist:"{artist}"',
            f"{artist} {title}",
            f'album:"{title}" year:{album["release_date"][:4]}',  # in case Spotify words the artist's name differently
        )
        for query in queries:
            found = self.get("search", type="album", limit=10, q=query)["albums"]["items"]
            match = best_match(album, [item for item in found if item])
            if match:
                return link_and_cover(match)
        return None

    def album(self, spotify_id):
        try:
            return link_and_cover(self.get(f"albums/{spotify_id}"))
        except urllib.error.HTTPError as error:
            if error.code in (400, 404):
                return None
            raise


def link_and_cover(item):
    images = sorted(item.get("images") or [], key=lambda image: abs((image.get("width") or 0) - 640))
    return {
        "spotify_url": f"https://open.spotify.com/album/{item['id']}",
        "cover_url": images[0]["url"] if images else None,
    }


def names(text):
    """The ways a name with brackets might be written, such as "滅火器 (Fire EX.)"."""
    inside = re.findall(r"[(\[（【]([^)\]）】]+)[)\]）】]", text)
    return {name for name in map(normalise, [text, without_brackets(text), *inside]) if name}


def same_artist(credit, artists):
    """Whether any Spotify artist is credited: "Jeezy & Metro Boomin" matches either of them."""
    credited = [f" {name} " for name in names(credit)]
    return any(f" {name} " in credit_name for artist in artists for name in names(artist["name"]) for credit_name in credited)


def best_match(album, items):
    """The Spotify album that matches on artist, title and rough date, preferring the exact title and closest date."""
    released = dt.date.fromisoformat(album["release_date"])

    def days_apart(item):
        date = item.get("release_date") or ""
        try:
            return abs(dt.date.fromisoformat(date) - released)
        except ValueError:  # only the year or month is known
            return dt.timedelta(0) if date and album["release_date"].startswith(date) else dt.timedelta.max

    matches = [
        item for item in items
        if normalise(without_brackets(item["name"])) == normalise(without_brackets(album["title"]))
        and same_artist(album["artist"], item["artists"])
        and days_apart(item) <= CLOSE_ENOUGH  # or it could be an older album with the same name
        and not (item.get("album_type") == "single" and item.get("total_tracks", 0) < 5)  # the title track on its own
    ]
    return min(matches, key=lambda item: (normalise(item["name"]) != normalise(album["title"]), days_apart(item)), default=None)
