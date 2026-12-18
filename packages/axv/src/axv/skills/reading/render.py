import sys
from pathlib import Path

import resvg_py

DPI_FOR_POINT_SIZES = 96
ZOOM = 2
BACKGROUND = "#ffffff"
RENDERED = ".png"


def rendering_of(svg: Path) -> Path:
    return svg.with_name(svg.name + RENDERED)


def seen(svg: Path) -> bool:
    rendering = rendering_of(svg)
    return rendering.is_file() and rendering.stat().st_mtime >= svg.stat().st_mtime


def png_of(svg: Path) -> bytes:
    picture = resvg_py.svg_to_bytes(svg_path=str(svg), background=BACKGROUND, dpi=DPI_FOR_POINT_SIZES, zoom=ZOOM, resources_dir=str(svg.parent.resolve()))
    return bytes(picture)


def render(svg: Path) -> Path:
    png = rendering_of(svg)
    png.write_bytes(png_of(svg))
    return png


def main() -> None:
    paths = [Path(argument) for argument in sys.argv[1:]]
    if not paths or any(path.suffix != ".svg" for path in paths):
        sys.exit("用法：python3 .skills/reading/render.py <文件.svg>...，每个 SVG 渲染成同名加 .png 的图片")
    failed: list[str] = []
    for svg in paths:
        try:
            sys.stdout.write(f"{render(svg)}\n")
        except (OSError, ValueError) as error:
            failed.append(f"{svg}：渲染失败（{error}）")
    if failed:
        sys.exit("\n".join(failed))


if __name__ == "__main__":
    main()
