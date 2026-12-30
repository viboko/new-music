"""Shared helpers: paths, settings, cached HTTP and text matching. Standard library only, Python 3.9."""
import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WEEKS = DATA / "weeks"
CACHE = DATA / "cache"
USER_AGENT = "NewMusic/0.1 ( https://github.com/viboko )"
HOUR = 3600
DAY = 24 * HOUR


class PipelineError(Exception):
    """Something the person running this needs to fix. Shown without a traceback."""


def log(message):
    print(message, flush=True)


def load_env(path=ROOT / ".env"):
    """Read KEY=value lines from .env. Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, equals, value = line.strip().partition("=")
        if equals and not key.startswith("#"):
            os.environ.setdefault(key.replace("export ", "").strip(), value.strip().strip("\"'"))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def cached(kind, key, max_age, make):
    """Return make()'s JSON result, reusing one saved in data/cache/ if it's recent enough."""
    path = CACHE / kind / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".json")
    if path.exists() and time.time() - path.stat().st_mtime < max_age:
        return read_json(path)
    value = make()
    write_json(path, value)
    return value


def fetch(request, attempts=6, timeout=60):
    """Fetch JSON, waiting and retrying when a server is busy."""
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == attempts:
                raise
            wait = error.headers.get("Retry-After") or ""
            wait = int(wait) if wait.isdigit() else 2 ** attempt
            if wait > 120:
                raise PipelineError(f"{request.host} has had too many requests and won't take more for {wait / HOUR:.1f} hours. Try again then.")
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
            if attempt == attempts:
                raise
            wait = 2 ** attempt
        time.sleep(wait)


def get_json(url, max_age=12 * HOUR, headers=None):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return cached("http", url, max_age, lambda: fetch(request))


# ---------- text matching ----------

BRACKETS = re.compile(r"\s*[(\[（【][^)\]）】]*[)\]）】]")


def normalise(text):
    """Lower case, with no accents, punctuation or repeated spaces. Keeps every script's letters."""
    text = unicodedata.normalize("NFKD", text).casefold().replace("&", " and ")
    text = "".join(c if c.isalnum() else "" if unicodedata.combining(c) or c in "'’‘" else " " for c in text)
    return " ".join(text.split())


def without_brackets(text):
    return BRACKETS.sub("", text).strip() or text


def album_key(artist, title):
    """The same for two listings of one album, such as the standard and deluxe editions."""
    return normalise(without_brackets(artist)) + " / " + normalise(without_brackets(title))
