import io

from rich.console import Console

from axv.common.progress import STEP, progress_bar, status_line, task_board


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


def test_a_board_writes_a_line_when_each_task_starts_and_ends_when_the_stream_is_not_a_terminal():
    stream = io.StringIO()
    with task_board(stream, "Judging 2 chunks", 2) as board:
        board.start("01", "attempt 1")
        board.end("01", "01: attempt 1 finished")
        board.finish(ok=True)
    assert stream.getvalue() == "Judging 2 chunks\n01: attempt 1 started\n01: attempt 1 finished\n"


def test_on_a_terminal_a_board_keeps_what_was_said_and_how_each_task_ended_but_not_when_it_started():
    stream = Terminal()
    with task_board(stream, "Judging 2 chunks", 2) as board:
        board.start("01", "attempt 1")
        board.say("01 reached the usage limit")
        board.end("01", "01: attempt 1 finished")
    shown = stream.getvalue()
    assert "01 reached the usage limit" in shown
    assert "01: attempt 1 finished" in shown
    assert "01: attempt 1 started" not in shown


def test_on_a_terminal_each_task_at_work_shows_what_it_last_did_on_one_line():
    stream = Terminal()
    with task_board(stream, "Judging 2 chunks", 2) as board:
        board.start("01", "attempt 1")
        board.doing("01", "Read: pages/01.md " + "x" * 200)
        board.finish(ok=True)
        drawn = io.StringIO()
        Console(file=drawn, width=60).print(board)
    lines = drawn.getvalue().splitlines()
    assert "1/2" in lines[0]
    assert lines[1].startswith("  01: attempt 1, 0s · Read: pages/01.md")
    assert len(lines) == 2


def test_the_bar_of_a_board_does_not_count_a_failed_task_as_done():
    stream = Terminal()
    with task_board(stream, "Judging 2 chunks", 2) as board:
        board.finish(ok=True)
        board.finish(ok=False)
        drawn = io.StringIO()
        Console(file=drawn, width=100).print(board)
    first = drawn.getvalue().splitlines()[0]
    assert "1/2" in first
    assert "1 failed" in first
