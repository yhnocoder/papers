from email import message_from_string
from pathlib import Path

from axv.common.web import Reply, WebError

FOLDER = Path(__file__).parent.parent / "fixtures" / "papers"
PAGE = (FOLDER / "2606.06038v1" / "arxiv.html").read_bytes()
PDF = (FOLDER / "2606.02755" / "arxiv.pdf").read_bytes()
PDF_HEADERS = (FOLDER / "2606.02755" / "pdf.headers").read_text()
NO_PAGE = (404, (FOLDER / "2606.02755" / "html.body").read_bytes(), (FOLDER / "2606.02755" / "html.headers").read_text())
BROKEN_OFF_PAGE = (FOLDER / "2612.17333v1" / "arxiv.html").read_bytes()
BROKEN_OFF_PDF = (FOLDER / "2612.17333v1" / "arxiv.pdf").read_bytes()
BROKEN_OFF_PDF_HEADERS = (FOLDER / "2612.17333v1" / "pdf.headers").read_text()
WATERMARK = b"arXiv:2606.06038v1 [cs.CL] 04 Jun 2026"
CATALOG = FOLDER / "catalog"
CATALOG_CONFIG = f'[catalog]\ndir = "{CATALOG}"\n'
HTML = "https://export.arxiv.org/html/"
PDFS = "https://export.arxiv.org/pdf/"
AS_ARXIV_SERVED = {
    HTML + "2606.06038v1": (200, PAGE, ""),
    HTML + "2606.02755v1": NO_PAGE,
    PDFS + "2606.02755v1": (200, PDF, PDF_HEADERS),
    HTML + "2612.17333v1": (200, BROKEN_OFF_PAGE, ""),
    PDFS + "2612.17333v1": (200, BROKEN_OFF_PDF, BROKEN_OFF_PDF_HEADERS),
}


class Arxiv:
    def __init__(self, **changed):
        self.answers = AS_ARXIV_SERVED | {address: answer if isinstance(answer, tuple | list) else (answer, b"", "") for address, answer in changed.items()}
        self.requests = []
        self.allowed = {}

    def serving(self, address, *answers):
        self.answers[address] = list(answers)
        return self

    def fetch(self, url, seconds):
        self.allowed[url] = seconds
        return self.get(url)

    def get(self, url):
        self.requests.append(url)
        answer = self.answers.get(url, (404, b"", ""))
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if answer == "unreachable":
            raise WebError("export.arxiv.org could not be reached: timed out")
        status, body, headers = answer if isinstance(answer, tuple) else (answer, b"", "")
        return Reply(url, status, body, message_from_string(headers))
