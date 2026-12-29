# Research notes (December 2026)

What was tried while designing this, and what happened. Check these before reaching for a "better" source.

## Spotify Web API
- **New releases endpoint: gone.** In February 2026 Spotify removed `GET /browse/new-releases` (along with `GET /albums`, `GET /artists` and others) for Development Mode apps. It was also only ever editorial picks, so it wouldn't have given global variety anyway.
- **Development Mode now** requires the developer to have Premium, allows one Client ID per developer and up to 5 users, and only offers a reduced set of endpoints.
- **Still available and needed here:** `GET /search` (`limit` max 10), `GET /albums/{id}`, `GET /albums/{id}/tracks`, `POST /me/playlists`, `POST /playlists/{id}/items` and `GET /me/player/recently-played`.
- **Playlist folders** can't be read or created through the Web API at all. That's why the Spotify-playlist idea was dropped in favour of a web page with Spotify links.
- Changelog: https://developer.spotify.com/documentation/web-api/references/changes/february-2026

## MusicBrainz
- **Search (`/ws/2/release?query=…`) returns 503**, with the headers `x-ratelimit-zone: search` and `x-ratelimit-who: search-shed`, even with a proper User-Agent and backoff. They switched to a new search system on 15 December 2026 and are shedding search load.
- **Lookups (`/ws/2/artist/{mbid}`) work fine.** Use lookups only.
- It needs a User-Agent like `NewMusic/0.1 ( https://github.com/viboko )` and at most 1 request per second.
- Coverage of new releases is broad but noisy: lots of bedroom uploads, compilations, live tapes and AI slop. Tags are sparse (about 9% of albums have any), and almost nothing from Africa appears.

## ListenBrainz fresh releases ✅ main source
- `GET https://api.listenbrainz.org/1/explore/fresh-releases/?release_date=YYYY-MM-DD&days=N&sort=release_date` returns releases from N days either side of the pivot date in one request.
- For 12–18 December 2026: 576 albums, 204 EPs, 906 singles and some others. The CSV of the albums is in `prototype/data/`.
- Every `listen_count` was 0, so it's useless as a popularity signal.
- Friday is heavily skewed: 220 of the 576 albums came out on the 18th.

## Apple Music RSS charts ✅ African source
- `https://rss.marketingtools.apple.com/api/v2/{cc}/music/most-played/{n}/albums.json`, free with no key. Each entry has `releaseDate`, `genres`, `artworkUrl100` and `url`.
- Tested ng (afrobeats and street-pop), za (amapiano and afro-house) and ci (Francophone rap, mixed with French artists, which the "African"/"Musique africaine" genre tag separates out).
- It's mainstream by nature: it only shows albums that are already charting.

## Deezer
- `GET /editorial` lists sections; id 2 is "African Music" (also 16 Asian, 75 Brazilian, 81 Indian, 197 Latin).
- `/editorial/2/releases` returns **empty**, and probably `/editorial/0/releases` too, so the releases list is effectively dead.
- `/editorial/2/selection` is an evergreen showcase of old and new albums with no dates: not useful.
- `/editorial/2/charts` → `albums` had 2 albums, both good and less mainstream (Ballaké Sissoko's *Djelimady N°1*, Quartier Latin's *La Vie en Rose*). Kept as a small bonus source.
- The "New Afro" playlist (id 1257036831) by Deezer's Afro editor is mostly singles and Nigerian afrobeats, updated weekly with 3–6 tracks, and overlaps heavily with Apple's Nigeria chart. Not used.

## Claude
- The Claude Code GitHub Action can run on a Pro or Max subscription using `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`), so the AI step costs nothing extra but counts towards plan usage limits.
- Docs: https://code.claude.com/docs/en/github-actions

## Known gaps
- Desert blues, Ethio-jazz and similar African music on small labels is still poorly covered. A manual "add this album" option could fill the gap later.
- Artist countries come from MusicBrainz lookups. Some artists have no country recorded.

## Added while building the pipeline (29 December 2026)
- **MusicBrainz lookups** also answer 503 about half the time, even at one a second. Retrying with a growing wait gets through.
- **MusicBrainz has Spotify links** on some releases (`/release/{mbid}?inc=url-rels`): 14 of the 26 albums in 2026-W51, but none of the African chart albums, which have no MusicBrainz ID. It's a useful fallback, but not a replacement for Spotify's search.
- **Odesli (song.link)**, which turns an Apple or Deezer link into a Spotify one, has closed its public API (401 `PUBLIC_API_ACCESS_DEPRECATED`).
- **Spotify has a quota** on a developer account's total requests, as well as a short-term rate limit. The size isn't published. On 29 December 2026, several hundred searches in a few hours got the app blocked for 23 hours (`429` with `Retry-After: 83542`). Search only for what's needed, and cache it. Details: https://developer.spotify.com/documentation/web-api/concepts/rate-limits
