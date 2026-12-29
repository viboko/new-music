# Prototype

Built in a Claude chat on 28 December 2026 to agree the design. None of this is production code.

- `index.html` is a single-file version of the site, with the 26 picks for 2026-W51 inline and the map data embedded. Open it in a browser. Covers load from the remote image hosts, and missing covers show a coloured tile.
- The same 26 albums are in `data/weeks/2026-W51.json` at the repo root, in the final schema. That's the live data, not a copy.
- `data/listenbrainz-2026-12-12_18.csv` is the raw ListenBrainz album list for that week, 576 rows. Useful as a test fixture.
- `fetch_listenbrainz.py` is the throwaway script that produced the CSV.
- `build-map.mjs` produces the map JSON embedded in `index.html`. Needs `npm i world-atlas@2 topojson-client@3 topojson-simplify@3 d3-geo@3 world-countries@5`.
