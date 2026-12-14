def no_fetch(url: str) -> bytes:
    raise AssertionError(f"unexpected request for {url}")


def no_pause(_seconds: float) -> None:
    return None
