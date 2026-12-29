from pydantic import BaseModel, ConfigDict, PositiveInt

from .papers import CONVERTER_VERSION, ConversionError, Paper, PaperUnavailable, Source, Text
from .papers.fetch import fetch


class FullTextPaper(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    paper: Paper
    title: str
    source: Source
    converter_version: PositiveInt

    @property
    def id(self) -> str:
        return self.paper.id

    def check_converter(self) -> None:
        if self.converter_version != CONVERTER_VERSION[self.source]:
            raise ConversionError(f"{self.paper.name}: unsupported {self.source} converter v{self.converter_version}")

    @property
    def text(self) -> Text:
        self.check_converter()
        return self.paper.text(self.source)


def prepare_paper(paper: Paper, title: str) -> tuple[FullTextPaper, str]:
    result = fetch(paper, None, refresh=False)
    try:
        paper.text(result.source)
    except ConversionError as error:
        if result.source == "pdf":
            raise
        try:
            result = fetch(paper, "pdf", refresh=False)
            paper.text(result.source)
        except (PaperUnavailable, ConversionError) as fallback:
            raise ConversionError(f"{error}. PDF fallback: {fallback}") from fallback
    source = result.source
    full = FullTextPaper(paper=paper, title=title, source=source, converter_version=CONVERTER_VERSION[source])
    return full, result.origin
