#!/bin/bash
set -euo pipefail
edition=""
if [[ "${1:-}" == "--edition" ]]; then
  edition=$(cd "${2:?pass a directory containing edition.json and its figures}" && pwd)
  shift 2
fi
cd "$(dirname "$0")"
out=../../dist
ref="$out/Reference"
capture=false
if [[ ! -f "$ref/Icon.png" || ! -f "$ref/Web/Overview.png" || Tools/capture.mjs -nt "$ref/Pages/issue.json" || -n "${PAPERS_FIGURES:-}" ]] || ! grep -qs '"references":' "$ref/Pages/issue.json"; then
  capture=true
fi
if [[ "$capture" == true ]]; then
  if [[ ! -d ../web/node_modules || ! -d ../../packages/press/node_modules ]]; then
    echo 'From repo root: npm ci --prefix apps/web && (cd packages/press && npx playwright-core install chromium)' >&2
    exit 1
  fi
  mkdir -p .build/issue
  cp ../../packages/press/test/fixtures/edition-2026-12-10.json .build/issue/edition.json
  node ../web/site/build.ts --edition .build/issue --out .build/site
  node Tools/capture.mjs .build/site .build/issue/edition.json "${PAPERS_FIGURES:-Fixtures/2026-12-10}" "$ref" Resources/Papers.svg
fi
if [[ -n "$edition" ]]; then
  node Tools/import-edition.mjs "$edition" "$ref/Issues"
fi
font=../web/node_modules/@fontsource-variable/newsreader
if [[ -d "$font" ]]; then
  cp "$font/files/newsreader-latin-standard-normal.woff2" "$ref/Newsreader.woff2"
  cp "$font/files/newsreader-latin-standard-italic.woff2" "$ref/NewsreaderItalic.woff2"
  cp "$font/LICENSE" "$ref/Newsreader.LICENSE"
fi
sans=../web/node_modules/@fontsource-variable/noto-sans-sc
if [[ -d "$sans" ]]; then
  mkdir -p "$ref/Sans"
  cp "$sans"/files/*.woff2 "$sans/LICENSE" "$ref/Sans/"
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
cp "$ref"/Newsreader.{woff2,LICENSE} "$ref/NewsreaderItalic.woff2" "$resources/"
ditto "$ref/Sans" "$resources/Sans"
serif=.build/fonts/node_modules/@fontsource/noto-serif-sc
if [[ ! -d "$serif" ]] || ! cmp -s Tools/fonts/package-lock.json .build/fonts/package-lock.json; then
  mkdir -p .build/fonts
  cp Tools/fonts/package*.json .build/fonts/
  npm ci --prefix .build/fonts --ignore-scripts --no-audit --no-fund
fi
mkdir -p "$resources/Serif"
cp "$serif"/files/*-{400,700,900}-normal.woff2 "$serif/LICENSE" "$resources/Serif/"
cp ../web/site/{paper,oil,crease}.webp Resources/{Edges.bin,Desk.metal,Turn.metal,Ink.metal} "$resources/"
ditto "$ref/Pages" "$resources/Pages"
if [[ -d "$ref/Issues" ]]; then
  for folder in "$ref/Issues"/*; do
    [[ -d "$folder" ]] || continue
    if [[ -f "$folder/edition.json" ]]; then
      node Tools/import-edition.mjs "$folder" "$resources/Issues"
    else
      ditto "$folder" "$resources/Issues/$(basename "$folder")"
    fi
  done
fi
cp ../../packages/press/test/fixtures/edition-2026-12-10.json "$resources/Pages/edition.json"
swift build -c release --product Papers
products=$(swift build -c release --show-bin-path)
ditto "$products/better-swift-markdown_MarkdownUI.bundle" "$resources/better-swift-markdown_MarkdownUI.bundle"
cp "$products/Papers" "$app/Contents/MacOS/Papers.new"
mv "$app/Contents/MacOS/Papers.new" "$app/Contents/MacOS/Papers"
codesign --force --sign - "$app"
if [[ "${1:-}" == "--check-navigation" ]]; then
  cp "$ref/Newsreader.woff2" .build/
  swiftc -swift-version 6 -module-cache-path .build/modules Sources/Papers/{EditionSource,Magazine,Navigation,ReadingProgress,Stack,OverviewLayout,FeaturedInsert,FeatureProof,FeatureDraft,FeatureArchive,TitleMark}.swift Tests/{NavigationChecks,FeatureChecks}.swift -o .build/NavigationChecks
  .build/NavigationChecks "$resources/Pages/issue.json"
fi
if [[ "${1:-}" == "--compare" ]]; then
  "$app/Contents/MacOS/Papers" --export "$ref/Mac"
  cp Tools/compare.html "$ref/index.html"
fi
echo "$(cd "$out" && pwd)/Papers.app"
