#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
out=../../dist
ref="$out/Reference"
if [[ ! -f "$ref/Icon.png" || -n "${PAPERS_FIGURES:-}" ]] || ! grep -qs '"caption":' "$ref/Pages/issue.json"; then
  if [[ ! -d ../web/node_modules || ! -d ../../packages/press/node_modules ]]; then
    echo 'From repo root: npm ci --prefix apps/web && (cd packages/press && npx playwright-core install chromium)' >&2
    exit 1
  fi
  mkdir -p .build/issue
  cp ../../packages/press/test/fixtures/edition-2026-12-10.json .build/issue/edition.json
  node ../web/site/build.ts --edition .build/issue --out .build/site
  node Tools/capture.mjs .build/site .build/issue/edition.json "${PAPERS_FIGURES:-Fixtures/2026-12-10}" "$ref" Resources/Papers.svg
fi
app="$out/Papers.app"
resources="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$resources" .build/Papers.iconset
icon=.build/Papers.iconset
if [[ ! -f "$resources/Papers.icns" || "$ref/Icon.png" -nt "$resources/Papers.icns" ]]; then
  for size in 16 32 128 256 512; do
    sips -z "$size" "$size" "$ref/Icon.png" --out "$icon/icon_${size}x${size}.png" >/dev/null
    sips -z "$((size*2))" "$((size*2))" "$ref/Icon.png" --out "$icon/icon_${size}x${size}@2x.png" >/dev/null
  done
  iconutil -c icns "$icon" -o "$resources/Papers.icns"
fi
cp Info.plist "$app/Contents/"
cp ../web/site/{paper,oil,crease}.webp Resources/{Edges.bin,Desk.metal,Turn.metal} "$resources/"
ditto "$ref/Pages" "$resources/Pages"
swiftc -O -swift-version 6 -module-cache-path .build/modules -module-name Papers Sources/Papers/*.swift -o .build/Papers
cp .build/Papers "$app/Contents/MacOS/Papers.new"
mv "$app/Contents/MacOS/Papers.new" "$app/Contents/MacOS/Papers"
codesign --force --sign - "$app"
if [[ "${1:-}" == "--compare" ]]; then
  "$app/Contents/MacOS/Papers" --export "$ref/Mac"
  cp Tools/compare.html "$ref/index.html"
fi
echo "$(cd "$out" && pwd)/Papers.app"
