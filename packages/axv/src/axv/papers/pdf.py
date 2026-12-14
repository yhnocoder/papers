from typing import cast

import pymupdf

from axv.papers.rendering import BODY, ConversionError, Rendering


def to_text(content: bytes) -> Rendering:
    try:
        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            pages = [cast("str", page.get_text()) for page in pdf]  # pyright: ignore[reportUnknownMemberType]
    except pymupdf.FileDataError as error:
        raise ConversionError(f"the pdf cannot be read: {error}") from None
    text = "\n\n".join(pages).strip()
    if not text:
        raise ConversionError("the pdf holds no text")
    return Rendering({BODY: text + "\n"}, {})
