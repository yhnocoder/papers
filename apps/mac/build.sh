#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
configuration=${1:-release}
export CLANG_MODULE_CACHE_PATH="$PWD/.build/clang"
swift build --disable-automatic-resolution -c "$configuration" --product Papers
bin=".build/$configuration"
out="${PAPERS_OUTPUT:-../../dist}"
mkdir -p "$out"
app="$out/Papers.app"
resources="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$resources"
cp Info.plist "$app/Contents/"
cp "$bin/Papers" "$app/Contents/MacOS/"
ditto "$bin/better-swift-markdown_MarkdownUI.bundle" "$resources/better-swift-markdown_MarkdownUI.bundle"
cp ../web/site/{oil,paper,crease}.webp "$resources/"
cp ../../packages/press/test/fixtures/edition-2026-12-10.json "$resources/edition.json"
cp .build/checkouts/better-swift-markdown/LICENSE "$resources/Markdown-LICENSE"
cp Resources/Turn.metal "$resources/"
toolchains="$(xcodebuild -showComponent MetalToolchain 2>/dev/null | sed -n 's/^Toolchain Search Path: //p' || true)"
tools="$toolchains/Metal.xctoolchain/usr/bin"
if [[ -x "$tools/metal" ]]; then
  "$tools/metal" -isysroot "$(xcrun --sdk macosx --show-sdk-path)" -c Resources/Turn.metal -o .build/Turn.air
  "$tools/metallib" .build/Turn.air -o "$resources/Turn.metallib"
elif xcrun -sdk macosx metal --version >/dev/null 2>&1; then
  xcrun -sdk macosx metal -c Resources/Turn.metal -o .build/Turn.air
  xcrun -sdk macosx metallib .build/Turn.air -o "$resources/Turn.metallib"
elif [[ -f "$resources/Turn.metallib" ]]; then
  mv "$resources/Turn.metallib" .build/Turn.metallib
fi
icon=.build/Papers.iconset
mkdir -p "$icon"
if [[ ! -f "$resources/Papers.icns" || Resources/Papers.svg -nt "$resources/Papers.icns" ]]; then
  for size in 16 32 128 256 512; do
    rsvg-convert -w "$size" Resources/Papers.svg -o "$icon/icon_${size}x${size}.png"
    rsvg-convert -w "$((size * 2))" Resources/Papers.svg -o "$icon/icon_${size}x${size}@2x.png"
  done
  iconutil -c icns "$icon" -o "$resources/Papers.icns"
fi
fixtures=../../packages/axv/tests/fixtures
compose="$fixtures/pipeline/compose"
graphs="$fixtures/skills/reading/2612.17319/papers/2612.17319/figures"
illustration() {
  if [[ ! -f "$resources/$2.png" || "$1" -nt "$resources/$2.png" ]]; then
    rsvg-convert --width 2200 --keep-aspect-ratio "$1" -o "$resources/$2.png"
  fi
}
illustration "$compose"/data/reading/runs/*/*/reading/notes/2612.17319/figures/opsd.svg 2612.17319-drawn-opsd
illustration "$compose"/data/reading/runs/*/*/reading/notes/2612.16829/figures/mechanism.svg 2612.16829-drawn-reward
illustration "$compose"/papers/2612.16829v1/figures/terminal_bench_heuristics.svg 2612.16829-terminal_bench_heuristics
illustration Resources/patch.svg 2612.16829-patch_heuristics
illustration Resources/process.svg 2612.16829-process_heuristics
for graph in "$graphs"/*.svg; do
  illustration "$graph" "2612.17319-$(basename "$graph" .svg)"
done
codesign --force --sign - "$app"
echo "$(cd "$out" && pwd)/Papers.app"
