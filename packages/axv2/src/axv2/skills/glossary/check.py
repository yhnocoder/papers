from pathlib import Path

from axv2.glossary.review import check

if __name__ == "__main__":
    try:
        check(Path.cwd())
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
    print("合格")
