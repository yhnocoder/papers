import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..config import cache_dir
from .network import download, paper_folder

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


def render_svg(data: bytes) -> bytes:
    import resvg_py

    return bytes(resvg_py.svg_to_bytes(svg_string=data.decode("utf-8"), background="#ffffff", dpi=96, width=1800))


def preview(path: Path) -> Path:
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() != ".svg":
        return path
    data = path.read_bytes()
    png = cache_dir() / "figures" / f"{sha256(data).hexdigest()}.png"
    if png.is_file() and valid_image(png, png.read_bytes()):
        return png
    write(png, render_svg(data))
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
            paths.append(image_path(paper_folder(match["paper"]), match["file"]))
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
        for url, path in zip(self.images, self.fetch(), strict=True):
            relative = Path("figures") / url.split("/", 5)[5]
            view = preview(path) if render else path
            if output:
                target = image_path(output, str(relative.relative_to("figures")))
                write(target, path.read_bytes())
                if view != path:
                    target = target.with_name(target.name + ".png")
                    write(target, view.read_bytes())
                view = target
            files.append({"src": relative.as_posix(), "path": str(view)})
        return files

    def render(self) -> list[Path]:
        return [preview(path) for path in self.paths]
