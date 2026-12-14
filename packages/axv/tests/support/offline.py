from axv.web import Reply


def no_get(url: str) -> Reply:
    raise AssertionError(f"unexpected request for {url}")


def no_pause(_seconds: float) -> None:
    return None
