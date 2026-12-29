# new-music: spec

## 1. What it does

Every Saturday morning, a GitHub Actions workflow:

1. Fetches the previous week's new album releases from several free sources.
2. Filters out the clutter.
3. Looks up each candidate's country, Spotify link and cover art.
4. Runs Claude Code, on Matthew's subscription, to pick about 20 albums spread across regions and write a researched note on each.
5. Writes the week's data file, and opens a PR. Once Matthew merges it, the static site is deployed to GitHub Pages.

The site shows every album added so far, in two views:

- **Latest** (the default): albums grouped by release day, newest day first, 7 days at a time with a "Load more" button.
- **Map**: a world map with album counts per continent. Clicking a continent zooms in to show country borders, with countries that have albums coloured in and labelled with a count. Clicking a country lists its albums below the map.

Clicking any album opens a dialog with the cover, artist, title, date, genre or place line, the note, its sources and an "Open in Spotify" button.

Out of scope for now: a listening log or ratings, adding albums to Spotify playlists or the library, and notifications.

## 2. Repo layout

```
.github/workflows/weekly.yml   scheduled pipeline + manual trigger
scripts/
  gather.py                    the whole pipeline: `just gather`
  sources.py                   ListenBrainz, Apple and Deezer, and the clutter rules
  lookup.py                    Spotify links and covers, MusicBrainz countries
  notes.py                     runs Claude Code to pick and describe
  weeks.py                     checks the week files, rebuilds data/index.json
  common.py                    caching, retries, text matching
  build-map/                   Node script -> site/map.json (run rarely)
  icons/                       source of the home-screen icons
prompts/
  pick.md, describe.md         instructions for the two Claude Code steps
data/
  weeks/2026-W51.json          one file per week (see schema); W51 is the real first week
  index.json                   list of week files, newest first
  cache/                       gitignored: raw API responses for local runs
site/
  index.html, app.js, style.css, map.json
  favicon.*, *icon*.png, site.webmanifest
  data -> ../data              symlink, so the site finds data/ locally
tests/
justfile
```

**`data/weeks/2026-W51.json` is real data, not a placeholder.** It's the first week, picked and written up by hand in the design chat (`description_by` is `claude-chat-prototype`). Leave its notes as they are unless Matthew asks for them to be regenerated. `just spotify` fills in its missing Spotify links.

## 3. The weekly pipeline

`just gather` runs all of it, locally or in Actions, and saves the week file. The workflow then opens the PR.

**Window:** the last 7 days up to today, or the number of days given: `just gather 14`. It aims for 20 albums per 7 days (at least 3, at most 60).

**Week files:** a run saves to the file for today's ISO week, such as `2026-W53`, and adds to it if it already exists. Albums already on the site, in any week, are never picked again. So runs can overlap, and manual and scheduled runs don't get in each other's way.

The window decides what gets fetched, not what's valid: albums released outside it are fine (agreed 28 December 2026), so the checks don't reject them.

**Resuming:** API responses and Claude's answers are kept in `data/cache/`, so running it again after a failure carries on from where it stopped.

### 3.1 Fetch

**ListenBrainz fresh releases** (main source, free, no key):
`GET https://api.listenbrainz.org/1/explore/fresh-releases/?release_date=<middle of window>&days=<half the window, plus 1>&sort=release_date`
It returns releases around the pivot date, from MusicBrainz data, with `release_group_primary_type`, `release_group_secondary_type`, `release_tags`, `artist_credit_name`, `release_group_mbid` and `caa_release_mbid`. Keep only releases dated inside the window. One request covers a whole week, about 750 KB. See `prototype/fetch_listenbrainz.py`.

**Apple Music charts** (African coverage, free, no key):
`GET https://rss.marketingtools.apple.com/api/v2/{cc}/music/most-played/50/albums.json` for `cc` in `ng, gh, ke, za, ci, sn`. Only ng, za and ci have been tested; skip any country whose feed fails. Keep albums released within the last 6 weeks and not featured before (the same rule as Deezer) whose `genres` include "African" or "Musique africaine". Skip EPs, singles, DJ mixes and "Apple Music Live" sets, which Apple lists as albums. The genre filter removes the French rap that charts in Côte d'Ivoire. Each result gives `artworkUrl100` (swap in `600x600bb` for a bigger image) and an Apple `url`.

**Deezer African album chart** (small bonus, free, no key):
`GET https://api.deezer.com/editorial/2/charts`, using the `albums` part only. It usually has 1 or 2 albums, but they're the less mainstream kind, such as Malian kora or Congolese rumba. Look each one up (`/album/{id}`) for `release_date` and `record_type`. Accept these if released within the last 6 weeks and not featured before; they're rare enough to be worth keeping.

### 3.2 Filter (rules, no AI)

From the ListenBrainz results, keep only:

- primary type `Album`
- no secondary type, except `Live` and `Demo` when the artist is "established" (see Look up): the prototype's best picks included Phoebe Bridgers' demos and Yasmine Hamdan's live album
- not "Various Artists"
- not by an artist with 3 or more albums in the same window (prolific bedroom uploaders)
- not obviously AI-generated (tags containing "ai" or "artificial intelligence")
- not a "Deluxe", "Remastered" or "Anniversary" edition of an existing release, except for the African chart albums, where a deluxe edition charting is still news

In the test week (12–18 December 2026), these rules cut 576 albums to about 350.

### 3.3 Look up

**Spotify limits a personal app's total requests** and blocks it for about a day if it goes over, so only the albums Claude picks are looked up there, one at a time, until there are enough. Every candidate is looked up on MusicBrainz first, before the pick.

- **Spotify link and cover:** search with the client-credentials flow, `GET /v1/search?type=album` (`limit` is at most 10 for development-mode apps). Accept a match only if the artist and title match, ignoring case, accents, punctuation and bracketed suffixes, and the release date is within 60 days. If search finds nothing, use the Spotify link on the MusicBrainz release if it has one. **Albums that aren't on Spotify are dropped**, because the site only uses direct links. Results are for the UK (`SPOTIFY_MARKET` changes that).
- **Country:** look up the artist in MusicBrainz (`/ws/2/artist/{mbid}?inc=url-rels`) for their country, and whether they have a Wikidata or Wikipedia link (`established`). Lookups only, at most one a second, and it often answers 503, so retry. `Live` and `Demo` albums need an established artist.

### 3.4 Pick and describe (Claude Code)

`scripts/notes.py` runs `claude -p`, the same way locally and in Actions, rather than `claude-code-action`, so there's one path to test. It always uses the subscription and ignores `ANTHROPIC_API_KEY`. The model is Sonnet (`CLAUDE_MODEL` changes that).

1. **Pick** (`prompts/pick.md`, no tools): choose the albums, plus as many reserves, from the candidates. Reserves replace any that aren't on Spotify.
2. **Describe** (`prompts/describe.md`, web search and fetch only): one run per album, four at a time. It returns the note, "read more" links, sources, country and genre, or says the album isn't suitable, in which case a reserve takes its place.

- **Notes** are usually 120–200 words, enough to be worth reading with no idea who the artist is. **Never invent anything**: if little is known, say so and write less.
- **Links** are one to four pages about the artist or album, such as Wikipedia, a review or Bandcamp. The script drops any that don't exist.
- Claude only supplies the writing. The artist, title, date, Spotify link and cover come from the APIs, and Claude can't write files, so web pages it reads can't change anything else.

Each album is then checked (`scripts/weeks.py`), and left out if something's wrong. If fewer than half work out, nothing is saved and the run fails.

### 3.5 Publish

- `.github/workflows/weekly.yml` runs on Saturdays at 07:17 UTC, or by hand with a number of days. It opens a PR with the picks listed, for Matthew to look over and merge: `main` requires an approval (agreed 29 December 2026). Merge it before the next run, or the two PRs will conflict in `data/index.json`.
- The PR is raised by Matthew's GitHub App bot, because he can't approve a PR raised under his own account.
- `.github/workflows/deploy.yml` then publishes `site/` to GitHub Pages at https://new-music.viboko.dev, on any change to the site or albums on `main`. The `data` symlink brings `data/` along, because `actions/upload-pages-artifact` follows symlinks.

## 4. Data schema

`data/weeks/2026-W51.json`:

```json
{
  "week": "2026-W51",
  "window": {"from": "2026-12-12", "to": "2026-12-18"},
  "generated_at": "2026-12-19T07:12:00Z",
  "albums": [
    {
      "id": "mb:89ab2a56-…",
      "artist": "Jeezy & Metro Boomin",
      "title": "Abominable",
      "release_date": "2026-12-18",
      "country": "USA",
      "place_genre": "USA · hip-hop",
      "source": "listenbrainz",
      "mbid": "89ab2a56-eb05-4837-abab-08217e6addf9",
      "source_url": null,
      "spotify_url": "https://open.spotify.com/album/…",
      "cover_url": "https://i.scdn.co/image/…",
      "description": "…",
      "description_by": "claude",
      "links": [{"title": "Jeezy on Wikipedia", "url": "https://…"}],
      "sources": ["https://…"]
    }
  ]
}
```

- `id`: `mb:<release-group mbid>`, `apple:<id>` or `deezer:<id>`. Used to stop the same album being added twice across weeks.
- `country`: ISO 3166-1 alpha-3, matching the map data.
- `source`: `listenbrainz`, `apple` or `deezer`.
- `mbid`: the MusicBrainz release-group ID, or null for chart albums that weren't matched to MusicBrainz.
- `source_url`: the Apple Music or Deezer album page for chart albums; null for MusicBrainz ones.
- `spotify_url`: always a direct album link. Only the first week may have nulls.
- `links`: pages to read more, shown in the dialog. `sources`: what the note is based on.
- A week file may have a free-text top-level `notes` field.

`data/index.json` is `{"weeks": ["2026-W52", "2026-W51", …]}`. The site loads the index, then every week file. That's fine for a year: about 1,000 albums, about 1 MB in total.

## 5. The site

Use `prototype/index.html` as the agreed design. Split it into `index.html`, `app.js` and `style.css`, and load data from `data/` instead of the inline array. Behaviour to keep:

- **No header**, only the page title "New music". The Latest and Map tabs are round icon buttons floating at the bottom right. This replaces the prototype's title, intro and text tabs.
- **Latest:** all albums from all weeks, grouped by `release_date`, newest first. Each day has a heading like "Fri 18 Dec" with a count, then a grid of cards: the cover, with a coloured tile and the artist name if there's no cover; then title, artist and `place_genre`. Show 7 days, then a "Load more" button that adds 7 more.
- **Dialog:** the cover, title, artist, date and place line, the note, "Read more" links, a small "Note written by Claude" label with any other sources, and "Open in Spotify". On a computer that opens the Spotify app (`spotify:album:<id>`), with a "Web player" link beside it; on a phone it's an ordinary link, which opens the app by itself. It never links to a search: with no `spotify_url`, there's no button. Close by button, Escape or clicking the backdrop.
- **Map:** inline SVG built from `site/map.json`.
  - Between the title and the map is a bar with a rectangle for each month, from the earliest release to the latest. Dragging the ends of the selected region picks a contiguous run of months (at least one; all by default). It filters the map only, not Latest.
  - The world view is cropped to land (78°N to 56°S, Natural Earth projection, no Antarctica), with continents filled and a count badge on each.
  - Clicking a continent animates the viewBox to its zoom box, shows country borders, colours countries that have albums, and puts a count badge on each, so tiny countries like Jamaica stay clickable.
  - Clicking a country shows its name and album cards below the map.
  - Continents: Africa, Europe, Asia, North America (including Central America and the Caribbean), South America and Oceania, from the `world-countries` package's region and subregion. Overrides: Turkey is in Europe.
  - Zoom boxes (lon/lat): Europe −12..46 / 35..71, Asia 34..148 / −11..55, Africa −20..53 / −36..38, North America −128..−58 / 12..60 (mainland only, no Hawaii or western Alaska), South America −85..−33 / −56..13, Oceania 110..180 / −48..0.
  - `prototype/build-map.mjs` is the working build script, using world-atlas 50m with simplification, d3-geo and topojson.
- Light and dark themes, readable on a phone (2-column grid under 480 px), with keyboard focus visible.

## 6. Secrets and setup (for Matthew)

- **Spotify:** create one Development Mode app (requires Premium) at developer.spotify.com, then add `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` to `.env` (copy `.env.example`) and as repo secrets. Client credentials need no user login.
- **Claude:** run `claude setup-token` locally and add the result as the repo secret `CLAUDE_CODE_OAUTH_TOKEN`. To run locally, install the `claude` command and log in once.
- **Bot:** add the variable `BOT_APP_CLIENT_ID` and the secret `BOT_APP_PRIVATE_KEY`, for a GitHub App installed on this repo with write access to contents and pull requests.
- **Pages:** set Settings → Pages → Source to "GitHub Actions".

## 7. justfile

Write it in Matthew's usual format (see CLAUDE.md). Recipes needed, with names adapted to his conventions:

- `gather [days]` — the whole pipeline
- `candidates [days]` — list what `gather` would choose from, without asking Claude
- `spotify` — fill in missing Spotify links in existing week files
- `check` — check the week files, and rebuild `data/index.json`
- `map` — rebuild `site/map.json` (`npm` in `scripts/build-map`)
- `icons` — rebuild the favicon and home-screen icons
- `dev` and `open` — serve the site locally, and the same but opening the browser
- `test`

## 8. Build order

1. Repo skeleton, justfile and the site rebuilt from the prototype, loading `data/weeks/2026-W51.json`. Deploy to Pages by hand once to check.
2. The fetchers, filter and tests with fixtures (use `prototype/data/listenbrainz-2026-12-12_18.csv` and saved JSON).
3. Enrich, including Spotify matching and tests. Run it on 2026-W51 to fill in `spotify_url` and covers; for chart albums, match on artist and title.
4. The prompts and `just gather`. Tune them on a real run until the picks and notes are good.
5. The workflow: schedule, manual trigger, PR, then the Pages deployment when it's merged.

## 9. Open questions for Matthew

- GitHub Pages on a private repo needs a paid plan. Pay, make the repo public, or host it elsewhere?
- Should the picks lean towards anything, such as always including a classical or choral release when there is one? Default: no lean beyond the variety rules.
