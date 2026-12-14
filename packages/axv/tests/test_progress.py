import io

from axv.progress import STEP, progress_bar, status_line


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


def test_each_step_is_a_line_of_its_own_when_the_stream_is_not_a_terminal():
    stream = io.StringIO()
    with status_line(stream, "Reading the catalog") as say:
        assert stream.getvalue() == "Reading the catalog\n"
        say("Read page 1")
        say("Writing a file")
    assert stream.getvalue() == "Reading the catalog\nRead page 1\nWriting a file\n"


def test_on_a_terminal_the_steps_replace_one_another_and_nothing_stays():
    stream = Terminal()
    with status_line(stream, "Reading the catalog") as say:
        say("Read page 1")
    assert "Read page 1" in stream.getvalue()
    assert stream.getvalue().endswith("\x1b[2K")
