# new-music

A personal project for Matthew's 2027 resolution: listen to more new music from around the world. Every week a GitHub Action finds new album releases worldwide, picks about 20 spread across regions, writes a short note on each, and publishes them to a GitHub Pages site. The site has two views: a "Latest" feed grouped by release day, and a world map.

Strictly personal and non-commercial, with one user. Keep it lean: no frameworks, servers or databases where a static file will do.

## Read first

- `docs/SPEC.md` is the full spec. Build to it.
- `docs/RESEARCH.md` records which APIs work and which don't, as of December 2026. Read it before choosing a data source; several obvious ones are dead ends.
- `data/weeks/2026-W51.json` is the first real week: 26 albums, already in the final schema. Keep it; don't regenerate it.
- `prototype/` holds a working single-file prototype of the site (`index.html`) and the scripts used to make it. Treat it as the design reference: the look, the two views and the map behaviour are agreed. Rebuild it properly; don't just copy it.

## Conventions

- **Task runner: `just`.** Every common action gets a justfile recipe (see "justfile" in the spec). Write the justfile in Matthew's usual format: check his global Claude Code config (`~/.claude/CLAUDE.md` and anything it references) for his justfile conventions and follow them exactly. If you can't find them, ask him before writing it. Don't invent a house style.
- **Scripts:** Python, standard library only, unless a dependency clearly earns its place (ask first). Keep them compatible with Python 3.9, which is the system Python on Matthew's Mac, so recipes run locally without extra setup.
- **Map data:** built once with Node (`scripts/build-map/`) and committed as JSON. The site itself has no build step.
- **Site:** plain HTML, CSS and JS in `site/`. It loads data from `data/` at runtime.
- **Tests:** unit tests for filtering, picking input, Spotify matching and schema validation, using saved fixtures. No network calls in tests.
- **Secrets:** never commit them. The workflow uses `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` and `CLAUDE_CODE_OAUTH_TOKEN`. Locally, read them from the environment or an untracked `.env`.
- **Being polite to free APIs:** MusicBrainz needs a real User-Agent with contact details and at most 1 request per second. ListenBrainz and Apple's feeds are free too: cache responses during development rather than hammering them.

## Working style

Matthew is an experienced developer (iOS and Swift background, plus Python and JS). Explain decisions briefly, prefer well-justified simple solutions over engineering overhead, and check with him before adding services, dependencies or costs. The Claude step must run on his Claude subscription through `CLAUDE_CODE_OAUTH_TOKEN`, never on a paid API key.
