"""Ask Claude Code to pick the albums and write about them, using a Claude subscription."""
import json
import os
import shutil
import socket
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from itertools import islice

from common import DAY, PipelineError, ROOT, cached, log, normalise

AT_ONCE = 4
LINK = {"type": "object", "additionalProperties": False, "required": ["title", "url"],
        "properties": {"title": {"type": "string"}, "url": {"type": "string"}}}
PICKS = {"type": "object", "additionalProperties": False, "required": ["picks", "reserves"],
         "properties": {name: {"type": "array", "items": {"type": "string"}} for name in ("picks", "reserves")}}
NOTE = {"type": "object", "additionalProperties": False,
        "required": ["suitable", "reason", "country", "place_genre", "description", "links", "sources"],
        "properties": {
            "suitable": {"type": "boolean"}, "reason": {"type": "string"}, "country": {"type": "string"},
            "place_genre": {"type": "string"}, "description": {"type": "string"},
            "links": {"type": "array", "items": LINK}, "sources": {"type": "array", "items": {"type": "string"}}}}


def ask_claude(prompt, schema, tools=""):
    """Run Claude Code once and return its answer. It gets no tools but the ones named, so can't touch any files."""
    claude = shutil.which(os.environ.get("CLAUDE_BIN", "claude"))
    if not claude:
        raise PipelineError("Can't find the claude command. Install it from https://claude.com/claude-code, then run `claude` once to log in.")
    model = os.environ.get("CLAUDE_MODEL", "sonnet")
    command = [claude, "-p", "--model", model, "--output-format", "json", "--json-schema", json.dumps(schema),
               "--tools", tools, "--allowedTools", tools,
               "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]
    # Always use the subscription, never a paid API key.
    env = {key: value for key, value in os.environ.items() if key not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}

    def run():
        problem = ""
        for _ in range(2):
            try:
                with tempfile.TemporaryDirectory() as folder:  # away from this repo's CLAUDE.md
                    done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=900, env=env, cwd=folder)
                answer = json.loads(done.stdout)
            except subprocess.TimeoutExpired:
                problem = "it took more than 15 minutes"
                continue
            except ValueError:
                problem = (done.stderr or done.stdout).strip()[-500:]
                continue
            if answer.get("structured_output") and not answer.get("is_error"):
                return answer["structured_output"]
            problem = str(answer.get("result"))[:500]
            if answer.get("api_error") == "no_credential" or "/login" in problem:
                raise PipelineError("Claude Code isn't logged in. Run `claude` in a terminal and log in, or set CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`.")
        raise PipelineError(f"Claude Code failed: {problem}")
    return cached("claude", "\n".join([model, tools, json.dumps(schema), prompt]), 3 * DAY, run)


def prompt_from(name, **values):
    text = (ROOT / "prompts" / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    return text


def pick(candidates, count, ask=ask_claude):
    """Choose the albums to feature, best first, followed by some reserves."""
    fields = ("id", "artist", "title", "release_date", "type", "country", "established", "tags", "chart")
    lines = [json.dumps({key: album[key] for key in fields if album.get(key)}, ensure_ascii=False) for album in candidates]
    reserves = count  # around half of all new albums aren't on Spotify
    answer = ask(prompt_from("pick.md", count=count, reserves=reserves, candidates="\n".join(lines)), PICKS)
    by_id = {album["id"]: album for album in candidates}
    chosen, artists = [], set()
    for album_id in answer["picks"] + answer["reserves"]:
        album = by_id.pop(album_id, None)
        if album and normalise(album["artist"]) not in artists:
            artists.add(normalise(album["artist"]))
            chosen.append(album)
    return chosen


def describe(album, ask=ask_claude):
    fields = ("artist", "title", "release_date", "type", "country", "tags", "chart", "source_url", "spotify_url", "mbid")
    facts = json.dumps({key: album[key] for key in fields if album.get(key)}, ensure_ascii=False, indent=2)
    return ask(prompt_from("describe.md", album=facts), NOTE, "WebSearch,WebFetch")


def link_works(url):
    """False only when a page is definitely missing: some sites turn away scripts but are fine in a browser."""
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
        if not url.startswith(("https://", "http://")) or "." not in host or host.replace(".", "").isdigit() or host.endswith(".local"):
            return False
        safe = urllib.parse.quote(url, safe=":/?&=#%+,;@!$'()*~[]")
        request = urllib.request.Request(safe, headers={"User-Agent": "Mozilla/5.0 (compatible; NewMusic/0.1)"})
        with urllib.request.urlopen(request, timeout=20):
            return True
    except urllib.error.HTTPError as error:
        return error.code not in (404, 410)
    except urllib.error.URLError as error:
        return not isinstance(error.reason, socket.gaierror)
    except (OSError, ValueError):
        return True


def write_notes(chosen, count, describe_one=describe, check=link_works):
    """Describe albums until there are enough, using reserves for any that turn out to be unsuitable."""
    finished, queue = [], iter(chosen)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        while len(finished) < count:
            batch = list(islice(queue, count - len(finished)))
            if not batch:
                break
            jobs = [(album, pool.submit(describe_one, album)) for album in batch]
            for album, job in jobs:
                name = f"{album['artist']} – {album['title']}"
                try:
                    note = job.result()
                except PipelineError as error:
                    if "logged in" in str(error):
                        raise
                    log(f"  Skipped {name}: {error}")
                    continue
                if not note["suitable"]:
                    log(f"  Skipped {name}: {note['reason']}")
                    continue
                note["links"] = [link for link in note["links"] if check(link["url"])]
                log(f"  {name}")
                finished.append((album, note))
    return finished
