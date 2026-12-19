import struct
import sys
from pathlib import Path

import resvg_py

DPI_FOR_POINT_SIZES = 96
ZOOM = 2
WIDEST = 2400
MEASURING_ZOOM = 1 / 16
BACKGROUND = "#ffffff"
RENDERED = ".png"


def rendering_of(svg: Path) -> Path:
    return svg.with_name(svg.name + RENDERED)


def seen(svg: Path) -> bool:
    rendering = rendering_of(svg)
    return rendering.is_file() and rendering.stat().st_mtime >= svg.stat().st_mtime


def drawn(svg: Path, *, zoom: float | None = None, width: int | None = None) -> bytes:
    picture = resvg_py.svg_to_bytes(
        svg_path=str(svg), background=BACKGROUND, dpi=DPI_FOR_POINT_SIZES, zoom=zoom, width=width, resources_dir=str(svg.parent.resolve())
    )
    return bytes(picture)


def png_of(svg: Path) -> bytes:
    measured_width, _height = struct.unpack(">II", drawn(svg, zoom=MEASURING_ZOOM)[16:24])
    if measured_width / MEASURING_ZOOM * ZOOM > WIDEST:
        return drawn(svg, width=WIDEST)
    return drawn(svg, zoom=ZOOM)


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
