from pathlib import Path

from axv2.briefing import LINK, check

if __name__ == "__main__":
    try:
        section = check(Path.cwd(), {str(p) for p in Path("notes").glob("*.md")})
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
    text = LINK.sub(r"\g<label>", section.body)
    cited = {paper.name for paper in section.papers}
    length = sum("一" <= c <= "鿿" for c in text)
    print(f"通过。正文 {length} 个汉字，引用 {len(cited)} 篇。")
