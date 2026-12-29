# new-music: spec

## 1. What it does

Every Saturday morning, a GitHub Actions workflow:

1. Fetches the previous week's new album releases from several free sources.
2. Filters out the clutter.
3. Looks up each candidate's country, Spotify link and cover art.
4. Runs Claude Code, on Matthew's subscription, to pick about 20 albums spread across regions and write a researched note on each.
5. Writes the week's data file, opens a PR, merges it, and deploys the static site to GitHub Pages.

The site shows every album added so far, in two views:

- **Latest** (the default): albums grouped by release day, newest day first, 7 days at a time with a "Load more" button.
- **Map**: a world map with album counts per continent. Clicking a continent zooms in to show country borders, with countries that have albums coloured in and labelled with a count. Clicking a country lists its albums below the map.

Clicking any album opens a dialog with the cover, artist, title, date, genre or place line, the note, its sources and an "Open in Spotify" button.

Out of scope for now: a listening log or ratings, adding albums to Spotify playlists or the library, and notifications.

## 2. Repo layout

```
.github/workflows/weekly.yml   scheduled pipeline + manual trigger
scripts/
  fetch_listenbrainz.py        new releases (main source)
  fetch_apple.py               African country charts
  fetch_deezer.py              Deezer African album chart
  filter.py                    clutter rules -> candidates.json
  enrich.py                    MusicBrainz country, Spotify link + art, fallback art
  validate.py                  schema check of a week file
  build_index.py               regenerate data/index.json
  build-map/                   Node script -> site/map.json (run rarely)
  icons/                       source of the home-screen icons
prompts/
  pick-and-describe.md         instructions for the Claude Code step
data/
  weeks/2026-W51.json          one file per week (see schema); W51 is the real first week
  index.json                   list of week files, newest first
  cache/                       gitignored: raw API responses for local runs
site/
  index.html, app.js, style.css, map.json
  favicon.*, *icon*.png, site.webmanifest
  data -> ../data              symlink, so the site finds data/ locally
tests/  fixtures/
justfile
```

**`data/weeks/2026-W51.json` is real data, not a placeholder.** It's the first week, picked and written up by hand in the design chat, and it's already in the final schema with IDs: 20 MusicBrainz albums (`mb:` IDs with `mbid`), 4 from Apple and 2 from Deezer (`apple:`/`deezer:` IDs with `source_url`). Keep it. Its `spotify_url` values are null and its `sources` are empty: fill in `spotify_url` and Spotify covers by running `enrich` on it. Leave the notes as they are unless Matthew asks for them to be regenerated. `data/index.json` already lists it.

The project starts now, not in 2027: the first automated run is **2026-W52** (19–25 December 2026), triggered by hand once the workflow works. The schedule takes over after that.

## 3. The weekly pipeline

**Window:** the 7 days ending on the most recent Friday (Saturday to Friday). Week IDs are ISO weeks, e.g. `2026-W51`. The workflow also takes a manual `week` input for backfills and reruns. If a week's file already exists, skip it unless the input `force: true` is set.

The window decides what gets fetched, not what's valid: albums released outside it are fine (agreed 28 December 2026), so `validate.py` mustn't reject them.

### 3.1 Fetch

**ListenBrainz fresh releases** (main source, free, no key):
`GET https://api.listenbrainz.org/1/explore/fresh-releases/?release_date=<middle of window>&days=4&sort=release_date`
It returns releases around the pivot date, from MusicBrainz data, with `release_group_primary_type`, `release_group_secondary_type`, `release_tags`, `artist_credit_name`, `release_group_mbid` and `caa_release_mbid`. Keep only releases dated inside the window. One request covers a whole week, about 750 KB. See `prototype/fetch_listenbrainz.py`.

**Apple Music charts** (African coverage, free, no key):
`GET https://rss.marketingtools.apple.com/api/v2/{cc}/music/most-played/50/albums.json` for `cc` in `ng, gh, ke, za, ci, sn`. Only ng, za and ci have been tested; skip any country whose feed fails. Keep albums released within the last 6 weeks and not featured before (the same rule as Deezer) whose `genres` include "African" or "Musique africaine". The genre filter removes the French rap that charts in Côte d'Ivoire. Each result gives `artworkUrl100` (swap in `600x600bb` for a bigger image) and an Apple `url`.

**Deezer African album chart** (small bonus, free, no key):
`GET https://api.deezer.com/editorial/2/charts`, using the `albums` part only. It usually has 1 or 2 albums, but they're the less mainstream kind, such as Malian kora or Congolese rumba. Look each one up (`/album/{id}`) for `release_date` and `record_type`. Accept these if released within the last 6 weeks and not featured before; they're rare enough to be worth keeping.

### 3.2 Filter (rules, no AI)

From the ListenBrainz results, keep only:

- primary type `Album`
- no secondary type, except `Live` and `Demo` when the artist is "established" (see enrich): the prototype's best picks included Phoebe Bridgers' demos and Yasmine Hamdan's live album
- not "Various Artists"
- not by an artist with 3 or more albums in the same window (prolific bedroom uploaders)
- not obviously AI-generated (tags containing "ai" or "artificial intelligence")
- not a "Deluxe", "Remastered" or "Anniversary" edition of an existing release, except for the African chart albums, where a deluxe edition charting is still news

In the test week (12–18 December 2026), these rules cut 576 albums to about 350.

### 3.3 Enrich

For each candidate:

- **Country:** look up the artist in MusicBrainz (`/ws/2/artist/{mbid}?fmt=json&inc=url-rels`) for `country`/`area`, and record whether they have a Wikidata or Wikipedia link (`established: true`). Use lookups only: MusicBrainz search is being load-shed at the moment (see RESEARCH). That means up to 350 lookups at 1 per second, about 6 minutes, which is fine in Actions. Apple and Deezer albums get the country from the feed they came from.
- **Spotify link and art:** use the client-credentials flow with `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET`, then `GET /v1/search?type=album&q=album:"<title>" artist:"<artist>"&limit=10` (10 is the maximum for development-mode apps). Accept a match only when the normalised artist and title match, ignoring case, accents, punctuation and bracketed suffixes. Take `external_urls.spotify` as `spotify_url` and the 640 px image as the cover. If nothing matches, set `spotify_url` to null; the site then falls back to a Spotify search link.
- **Fallback art**, in order: Spotify, then Cover Art Archive (`https://coverartarchive.org/release-group/{mbid}/front-500`), then Apple or Deezer art for chart albums, then null (the site shows a coloured tile). Store URLs only; don't download images.
- To keep the Claude step cheap, run enrich on the shortlist only, after the pick, if doing it before is too slow. The pick needs country and `established`, so do those first; Spotify can come after.

### 3.4 Pick and describe (Claude Code)

Run `anthropics/claude-code-action` with `claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` and the prompt from `prompts/pick-and-describe.md`, giving it `candidates.json`. It must:

- **Pick** about 20 albums, aiming for at least 4 continents and no more than 3 from any one country. Include about 4 from the African sources when available, plus at least one less mainstream pick and at least one well-known artist. Avoid two albums by the same artist. Prefer albums over curiosities.
- **Research** each pick with web search and write a **150–200 word** note: who the artist is and where from, what this record is, what it sounds like, and why it might be worth a listen. Plain, warm and specific, with no hype.
- **Never invent anything.** If little can be found, say so in the note, keep it shorter, and describe only what is known (title meaning, genre tags, country). The notes in `data/weeks/2026-W51.json` show the tone, though they are shorter than wanted.
- **List the URLs it used** in `sources`.
- Write the result to `data/weeks/<week>.json` and nothing else.

Then run `validate.py`. If validation fails, the workflow fails and nothing is merged.

### 3.5 Publish

- Commit the week file and the updated `data/index.json` on a branch `week/<week>`, open a PR titled "Albums <week>" with the picks listed in its body, and merge it (squash).
- **Gotcha:** a PR merged with the default `GITHUB_TOKEN` doesn't trigger other workflows, so deploy Pages from the same workflow, in a job after the merge, using `actions/upload-pages-artifact` and `actions/deploy-pages`. The alternative is Matthew's existing GitHub App identity (he has scripts and a Claude Code skill for it), which would let a separate deploy workflow run on push. Ask him which he prefers; default to deploying in the same workflow.
- The Pages artifact is `site/`. Its `data` symlink brings `data/` along, because `actions/upload-pages-artifact` follows symlinks.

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
- A week file may have a free-text top-level `notes` field.

`data/index.json` is `{"weeks": ["2026-W52", "2026-W51", …]}`. The site loads the index, then every week file. That's fine for a year: about 1,000 albums, about 1 MB in total.

## 5. The site

Use `prototype/index.html` as the agreed design. Split it into `index.html`, `app.js` and `style.css`, and load data from `data/` instead of the inline array. Behaviour to keep:

- **No header**, only the page title "New music". The Latest and Map tabs are round icon buttons floating at the bottom right. This replaces the prototype's title, intro and text tabs.
- **Latest:** all albums from all weeks, grouped by `release_date`, newest first. Each day has a heading like "Fri 18 Dec" with a count, then a grid of cards: the cover, with a coloured tile and the artist name if there's no cover; then title, artist and `place_genre`. Show 7 days, then a "Load more" button that adds 7 more.
- **Dialog:** the cover, title, artist, date and place line, the note, a small "Note written by Claude" label with the source links, and "Open in Spotify". That button uses `spotify_url`, or `https://open.spotify.com/search/<artist title>` if it's null. Close by button, Escape or clicking the backdrop.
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

- **Spotify:** create one Development Mode app (requires Premium) at developer.spotify.com, then add `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` as repo secrets. Client credentials need no user login.
- **Claude:** run `claude setup-token` locally and add the result as `CLAUDE_CODE_OAUTH_TOKEN`. Install the Claude GitHub app on the repo (`/install-github-app` in Claude Code helps). The workflow needs `id-token: write`.
- **Pages:** set Settings → Pages → Source to "GitHub Actions".
- **Workflow permissions:** `contents: write`, `pull-requests: write`, `pages: write`, `id-token: write`.

## 7. justfile

Write it in Matthew's usual format (see CLAUDE.md). Recipes needed, with names adapted to his conventions:

- `fetch week` — run the three fetchers into `data/cache/<week>/`
- `filter week` — produce `candidates.json`
- `enrich week` — country, Spotify and art for candidates, or for an existing week file
- `pick week` — run the Claude step locally with `claude -p` and the same prompt, for trying prompt changes before pushing
- `week week` — run all of the above end to end, locally
- `validate [file]` and `index` — schema check, and rebuild `data/index.json`
- `map` — rebuild `site/map.json` (`npm` in `scripts/build-map`)
- `icons` — rebuild the favicon and home-screen icons
- `dev` and `open` — serve the site locally, and the same but opening the browser
- `test`
- `run-workflow week` — trigger the GitHub workflow manually with `gh workflow run`

## 8. Build order

1. Repo skeleton, justfile and the site rebuilt from the prototype, loading `data/weeks/2026-W51.json`. Deploy to Pages by hand once to check.
2. The fetchers, filter and tests with fixtures (use `prototype/data/listenbrainz-2026-12-12_18.csv` and saved JSON).
3. Enrich, including Spotify matching and tests. Run it on 2026-W51 to fill in `spotify_url` and covers; for chart albums, match on artist and title.
4. The prompt and the local `pick` recipe. Tune it on the 2026-W51 candidates until the picks and notes are good.
5. The workflow: schedule, manual trigger, PR, merge and deploy. Its first run is 2026-W52 via `workflow_dispatch`.

## 9. Open questions for Matthew

- Deploy in the same workflow, or use the GitHub App identity with a separate deploy workflow? Default: same workflow.
- What time on Saturday to run? Suggest 07:00 UTC.
- Should the picks lean towards anything, such as always including a classical or choral release when there is one? Default: no lean beyond the variety rules.
