import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from .network import cache_root, download

IMAGE = re.compile(
    r"https://arxiv\.org/html/(?P<paper>[0-9]{4}\.[0-9]{4,5}v[1-9][0-9]*)/"
    r"(?P<file>(?:[\w-][\w.-]*/)*[\w-][\w.-]*\.(?:svg|png|jpe?g))",
    re.ASCII | re.IGNORECASE,
)


def image_path(root: Path, name: str) -> Path:
    path = root / "figures" / name
    if not path.resolve().is_relative_to(root.resolve() / "figures"):
        raise ValueError(f"Image outside target directory: {path}")
    return path


def write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as tmp:
        tmp.write(data)
        tmp.close()
        Path(tmp.name).replace(path)


def valid_image(path: Path, data: bytes) -> bool:
    match path.suffix.lower():
        case ".svg":
            return b"<svg" in data[:4096] and b"</svg>" in data
        case ".png":
            return data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in data[-32:]
        case _:
            return data.startswith(b"\xff\xd8") and b"\xff\xd9" in data[-32:]


def preview(path: Path) -> Path:
    import resvg_py

    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() != ".svg":
        return path
    png = path.with_name(path.name + ".png")
    if not png.is_symlink() and png.is_file() and png.stat().st_mtime_ns >= path.stat().st_mtime_ns:
        return png
    data = resvg_py.svg_to_bytes(svg_string=path.read_text(encoding="utf-8"), background="#ffffff", dpi=96, width=1800)
    write(png, bytes(data))
    return png


@dataclass(frozen=True)
class Figure:
    id: str
    label: str
    caption: str
    images: tuple[str, ...]

    @property
    def paths(self) -> list[Path]:
        paths = []
        for url in self.images:
            match = IMAGE.fullmatch(url)
            if not match:
                raise ValueError(f"Unsupported arXiv image: {url}")
            paths.append(image_path(cache_root() / match["paper"], match["file"]))
        return paths

    def fetch(self) -> list[Path]:
        paths = self.paths
        for url, path in zip(self.images, paths, strict=True):
            if path.is_file() and valid_image(path, path.read_bytes()):
                continue
            content = download(url.removeprefix("https://arxiv.org/"))
            if content is None or not valid_image(path, content):
                raise FileNotFoundError(f"No usable image at {url}")
            write(path, content)
        return paths

    def prepare(self, *, render: bool, output: Path | None = None) -> list[dict[str, str]]:
        files = []
        for path in self.fetch():
            relative = Path(*path.relative_to(cache_root()).parts[1:])
            view = preview(path) if render else path
            if output:
                target = image_path(output, str(relative.relative_to("figures")))
                write(target, path.read_bytes())
                if view != path:
                    write(target.with_name(view.name), view.read_bytes())
                view = target.with_name(view.name)
            files.append({"src": relative.as_posix(), "path": str(view)})
        return files

    def render(self) -> list[Path]:
        return [preview(path) for path in self.paths]
