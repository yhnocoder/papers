from pydantic import BaseModel, ConfigDict, PositiveInt

from .papers import CONVERTER_VERSION, ConversionError, Paper, PaperUnavailable, Source, Text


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


def prepare_paper(paper: Paper, title: str) -> FullTextPaper:
    source = paper.fetch()
    try:
        paper.text(source)
    except ConversionError as error:
        if source == "pdf":
            raise
        try:
            source = paper.fetch("pdf")
            paper.text(source)
        except (PaperUnavailable, ConversionError) as fallback:
            raise ConversionError(f"{error}. PDF fallback: {fallback}") from fallback
    return FullTextPaper(paper=paper, title=title, source=source, converter_version=CONVERTER_VERSION[source])
