#!/usr/bin/env bash
# Render every SVG to PNGs at PWA/favicon sizes and build a contact sheet.
set -euo pipefail
cd "$(dirname "$0")"
python3 generate.py
python3 generate_neon.py
mkdir -p png
for f in svg/*.svg; do
  n=$(basename "$f" .svg)
  magick -background none "$f" "png/$n-512.png"
  magick "png/$n-512.png" -resize 192x192 "png/$n-192.png"
  magick "png/$n-512.png" -resize 180x180 "png/$n-180.png"
  magick "png/$n-512.png" -resize 32x32 "png/$n-32.png"
done
python3 sheet.py "goblin-|market-" contact-sheet.png 5
python3 sheet.py "neon-" contact-sheet-neon.png 4
