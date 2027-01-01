#!/bin/bash
set -euo pipefail
configuration=debug
edition=""
action=""
while (( $# )); do
  case "$1" in
    --debug|--release) configuration="${1#--}" ;;
    --edition)
      edition=$(cd "${2:?pass a directory containing edition.json and its figures}" && pwd)
      shift
      ;;
    --check-navigation|--compare) action="$1" ;;
    *) echo "Usage: $0 [--debug|--release] [--edition DIR] [--check-navigation|--compare]" >&2; exit 2 ;;
  esac
  shift
done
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
  date=$(node -p 'require(process.argv[1]).date' "$edition/edition.json")
  [[ "$date" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || exit 1
  node Tools/import-edition.mjs "$edition/edition.json" "$edition" "$ref/Issues/$date"
fi
font=../web/node_modules/@fontsource-variable/newsreader
if [[ -d "$font" ]]; then
  rsync -a "$font/files/newsreader-latin-standard-normal.woff2" "$ref/Newsreader.woff2"
  rsync -a "$font/files/newsreader-latin-standard-italic.woff2" "$ref/NewsreaderItalic.woff2"
  rsync -a "$font/LICENSE" "$ref/Newsreader.LICENSE"
fi
sans=../web/node_modules/@fontsource-variable/noto-sans-sc
if [[ -d "$sans" ]]; then
  mkdir -p "$ref/Sans"
  rsync -a "$sans"/files/*.woff2 "$sans/LICENSE" "$ref/Sans/"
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
rsync -a Info.plist "$app/Contents/"
rsync -a "$ref"/Newsreader.{woff2,LICENSE} "$ref/NewsreaderItalic.woff2" "$resources/"
rsync -a "$ref/Sans/" "$resources/Sans/"
serif=.build/fonts/node_modules/@fontsource/noto-serif-sc
if [[ ! -d "$serif" ]] || ! cmp -s Tools/fonts/package-lock.json .build/fonts/package-lock.json; then
  mkdir -p .build/fonts
  cp Tools/fonts/package*.json .build/fonts/
  npm ci --prefix .build/fonts --ignore-scripts --no-audit --no-fund
fi
mkdir -p "$resources/Serif"
rsync -a "$serif"/files/*-{400,600,700,900}-normal.woff2 "$serif/LICENSE" "$resources/Serif/"
rsync -a ../web/site/{paper,oil,crease}.webp Resources/{Edges.bin,Desk.metal,Turn.metal,Ink.metal} "$resources/"
rsync -a "$ref/Pages/" "$resources/Pages/"
if [[ -d "$ref/Issues" ]]; then rsync -a "$ref/Issues/" "$resources/Issues/"; fi
fixture=../../packages/press/test/fixtures/edition-2026-12-10.json
manifest="$resources/Pages/magazine.json"
if [[ "$capture" == true || ! -f "$manifest" || "$fixture" -nt "$manifest" || Tools/import-edition.mjs -nt "$manifest" || "$ref/Pages/issue.json" -nt "$manifest" ]]; then
  node Tools/import-edition.mjs "$fixture" "$ref/Pages" "$resources/Pages"
fi
axv=../../packages/axv2/src/axv2
if command -v node >/dev/null; then
  node -p 'require("node:path").dirname(process.execPath)' > "$resources/node.path"
fi
if [[ -x ../../packages/axv2/.venv/bin/axv2 ]]; then
  echo "$(cd ../../packages/axv2 && pwd)/.venv/bin/axv2" > "$resources/axv2.path"
fi
rsync -a --delete "$axv/sql/" "$resources/SQL/"
profile=dev
if [[ "$configuration" == release ]]; then profile=release; fi
cargo rustc --locked --manifest-path ../../packages/glossary-search/Cargo.toml --lib --profile "$profile" --features swift --crate-type staticlib
swift build -c "$configuration" --product Papers
products=".build/$configuration"
if [[ -n "${SWIFTPM_BUILD_DIR:-}" || ! -x "$products/Papers" ]]; then
  products=$(swift build -c "$configuration" --show-bin-path)
fi
ditto "$products/better-swift-markdown_MarkdownUI.bundle" "$resources/better-swift-markdown_MarkdownUI.bundle"
cp "$products/Papers" "$app/Contents/MacOS/Papers.new"
mv "$app/Contents/MacOS/Papers.new" "$app/Contents/MacOS/Papers"
codesign --force --sign - "$app"
if [[ "$action" == "--check-navigation" ]]; then
  cp "$ref/Newsreader.woff2" .build/
  rsync -a --delete "$resources/SQL/" .build/SQL/
  swiftc -swift-version 6 -module-cache-path .build/modules -I "$products" "$products"/{MarkdownUI,MarkdownCore,CodeUI,CodeCore,TypesetCore,TestGuard}.o \
    Sources/Papers/{ArticleResources,TitleLayout,EditionSource,Magazine,Navigation,LibraryDatabase,ReadingProgress,Stack,OverviewLayout,FeatureDraft,FeatureJob,FeatureArchive,TitleMark}.swift Tests/{NavigationChecks,FeatureChecks}.swift -o .build/NavigationChecks
  .build/NavigationChecks "$resources/Pages/issue.json"
fi
if [[ "$action" == "--compare" ]]; then
  "$app/Contents/MacOS/Papers" --export "$ref/Mac"
  cp Tools/compare.html "$ref/index.html"
fi
echo "$(cd "$out" && pwd)/Papers.app"
