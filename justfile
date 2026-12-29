# List available recipes
default:
    @just --list

# Install the map build's dependencies
install:
    npm ci --prefix scripts/build-map

# Serve the site on http://localhost:8620, reachable from other devices on the local network (e.g. a phone)
dev port="8620":
    python3 -m http.server {{port}} --directory site

# Serve the site and open it in the browser
open port="8620":
    #!/usr/bin/env bash
    set -euo pipefail
    (sleep 1 && open "http://localhost:{{port}}") &
    just dev {{port}}

# Find, pick and write about new albums from the last few days and add them to the site, e.g. `just gather 14` (needs Spotify keys in .env, and `claude` logged in)
gather days="7":
    python3 scripts/gather.py {{days}}

# List the albums `just gather` would choose from, without asking Claude
candidates days="7":
    python3 scripts/gather.py {{days}} --candidates

# Fill in missing Spotify links in the existing week files
spotify:
    python3 scripts/gather.py --spotify

# Check every week file, and rebuild data/index.json
check:
    python3 scripts/weeks.py

# Run the tests
test:
    python3 -m unittest discover tests

# Rebuild site/map.json, the continent and country shapes (only needed if scripts/build-map changes)
map: install
    npm run build --prefix scripts/build-map

# Rebuild the icons in site/ from site/favicon.svg and scripts/icons/app-icon.svg (needs `brew install librsvg imagemagick`)
icons:
    #!/usr/bin/env bash
    set -euo pipefail
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    for size in 16 32 48; do
        rsvg-convert -w $size -h $size site/favicon.svg -o "$tmp/$size.png"
    done
    magick "$tmp/16.png" "$tmp/32.png" "$tmp/48.png" site/favicon.ico
    rsvg-convert -w 180 -h 180 scripts/icons/app-icon.svg -o "$tmp/180.png"
    # iOS wants an icon with no transparency
    magick "$tmp/180.png" -alpha off site/apple-touch-icon.png
    for size in 192 512; do
        rsvg-convert -w $size -h $size scripts/icons/app-icon.svg -o site/icon-$size.png
    done
