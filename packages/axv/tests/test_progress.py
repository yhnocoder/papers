import io

from axv.progress import STEP, progress_bar


class Terminal(io.StringIO):
    def isatty(self):
        return True


def test_nothing_is_drawn_when_the_stream_is_not_a_terminal():
    stream = io.StringIO()
    with progress_bar(stream, "Reading the snapshot") as report:
        report(STEP, 4 * STEP)
        report(4 * STEP, 4 * STEP)
    assert stream.getvalue() == ""


def test_a_bar_with_the_label_is_drawn_on_a_terminal():
    stream = Terminal()
    with progress_bar(stream, "Reading the snapshot") as report:
        report(STEP, 4 * STEP)
        report(4 * STEP, 4 * STEP)
    assert "Reading the snapshot" in stream.getvalue()
