import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag
from markdownify import MarkdownConverter

from axv.papers.rendering import APPENDIX, BODY, REFERENCES, ConversionError, Rendering

SLOT_OPEN, SLOT_CLOSE = "", ""
SLOT = re.compile(f"{SLOT_OPEN}(\\d+){SLOT_CLOSE}")
PAGE_CHROME = "nav, button, .ltx_pagination, .ltx_listing_data, .ltx_rdf"
TEX_LINE_CONTINUATION = re.compile(r"(?<!\\)%\s*\n\s*")
BLANK_RUN = re.compile(r"\n{3,}")
TRAILING_SPACE = re.compile(r"[ \t]+$", re.MULTILINE)


class Slots:
    def __init__(self, soup: BeautifulSoup) -> None:
        self.soup = soup
        self.held: list[str] = []

    def token(self, text: str) -> str:
        self.held.append(text)
        return f"{SLOT_OPEN}{len(self.held) - 1}{SLOT_CLOSE}"

    def inline(self, node: Tag, text: str) -> None:
        node.replace_with(self.token(text))

    def block(self, node: Tag, text: str) -> None:
        paragraph = self.soup.new_tag("p")
        paragraph.string = self.token(text)
        node.replace_with(paragraph)

    def restore(self, markdown: str) -> str:
        return SLOT.sub(lambda match: self.held[int(match.group(1))], markdown)


def attribute(node: Tag, name: str) -> str:
    value = node.get(name, "")
    return value if isinstance(value, str) else " ".join(value or ())


def tex_of(math: Tag) -> str:
    return TEX_LINE_CONTINUATION.sub("", attribute(math, "alttext")).strip()


def outermost(root: Tag, selector: str) -> list[Tag]:
    found = root.select(selector)
    inner = {id(node) for outer in found for node in outer.select(selector)}
    return [node for node in found if id(node) not in inner]


def hold_equations(root: Tag, slots: Slots) -> None:
    for table in outermost(root, "table.ltx_eqn_table"):
        lines: list[str] = []
        for row in table.select("tr"):
            tex = " ".join(filter(None, (tex_of(math) for math in row.select("math"))))
            if not tex:
                continue
            tag = row.select_one(".ltx_tag_equation")
            number = tag.get_text(strip=True).strip("()") if tag else ""
            lines.append(tex + (f" \\tag{{{number}}}" if number else ""))
        if lines:
            slots.block(table, "$$\n" + " \\\\\n".join(lines) + "\n$$")
        else:
            table.decompose()


def hold_math(root: Tag, slots: Slots) -> None:
    for math in root.select("math"):
        tex = tex_of(math)
        if math.find_parent(["td", "th"]):
            tex = tex.replace("\\|", "\\Vert ").replace("|", "\\vert ")
        if not tex:
            math.decompose()
        elif math.get("display") == "block":
            slots.block(math, f"$$\n{tex}\n$$")
        else:
            slots.inline(math, f"${tex}$")


def hold_listings(root: Tag, slots: Slots) -> None:
    for listing in outermost(root, ".ltx_listing"):
        lines = listing.select(".ltx_listingline")
        text = "\n".join(line.get_text().rstrip("\n") for line in lines) if lines else listing.get_text()
        text = slots.restore(text.replace("\xa0", " "))
        slots.block(listing, f"```\n{text.strip(chr(10))}\n```")


def flatten_notes(root: Tag) -> None:
    for note in outermost(root, ".ltx_note"):
        content = note.select_one(".ltx_note_content") or note
        for mark in content.select(".ltx_note_mark, .ltx_tag_note"):
            mark.decompose()
        text = " ".join(content.get_text(" ").split())
        note.replace_with(f" (note: {text})" if text else "")


def simplify_links(root: Tag) -> None:
    for link in root.select("a"):
        address = attribute(link, "href")
        if address.startswith("#") or not address:
            link.unwrap()
        else:
            link.attrs = {"href": address}


def simplify_figures(root: Tag, soup: BeautifulSoup, base_url: str) -> None:
    for graphic in root.select("object.ltx_graphics"):
        graphic.replace_with(soup.new_tag("img", attrs={"src": attribute(graphic, "data")}))
    for image in root.select("img"):
        image.attrs = {"src": urljoin(base_url, attribute(image, "src")), "alt": "figure"}
    for picture in root.select("svg"):
        embedded_text = picture.select("foreignobject")
        if not embedded_text:
            picture.replace_with("[graphic]")
            continue
        box = soup.new_tag("div")
        for part in embedded_text:
            part.name = "div"
            box.append(part.extract())
        picture.replace_with(box)
    for caption in root.select("figcaption"):
        caption.name = "p"


def to_text(node: Tag) -> str:
    converter = MarkdownConverter(heading_style="ATX", bullets="-", escape_underscores=False, escape_asterisks=False)
    return converter.convert_soup(node)


def tidy(markdown: str) -> str:
    return BLANK_RUN.sub("\n\n", TRAILING_SPACE.sub("", markdown)).strip() + "\n"


def detach(root: Tag, selector: str, slots: Slots) -> str:
    sections = [section.extract() for section in outermost(root, selector)]
    return tidy(slots.restore("\n\n".join(to_text(section) for section in sections))) if sections else ""


def to_markdown(html: str, base_url: str) -> Rendering:
    soup = BeautifulSoup(html, "lxml")
    root = soup.select_one("article.ltx_document")
    if root is None:
        raise ConversionError("the page holds no article made by LaTeXML")
    counts = {
        "tables": len(root.select("figure.ltx_table")),
        "figures": len(root.select("figure.ltx_figure")),
        "conversion_errors": len(root.select(".ltx_ERROR")),
    }
    for chrome in root.select(PAGE_CHROME):
        chrome.decompose()
    slots = Slots(soup)
    hold_equations(root, slots)
    hold_math(root, slots)
    hold_listings(root, slots)
    flatten_notes(root)
    simplify_links(root)
    simplify_figures(root, soup, base_url)
    for heading in root.select("h6.ltx_title_abstract"):
        heading.name = "h2"
    references = detach(root, "section.ltx_bibliography", slots)
    appendix = detach(root, "section.ltx_appendix", slots)
    body = tidy(slots.restore(to_text(root)))
    return Rendering({BODY: body, APPENDIX: appendix, REFERENCES: references}, counts)
