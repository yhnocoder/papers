import io
import json

from axv.common.output import write_result

RESULT = {"run": "20261214T093000Z", "counts": {"want": 2, "no": 8}, "note": "中文"}


class Terminal(io.StringIO):
    def isatty(self):
        return True


def test_a_result_is_one_line_of_json_when_the_stream_is_not_a_terminal():
    stream = io.StringIO()
    write_result(stream, RESULT)
    assert stream.getvalue() == json.dumps(RESULT, ensure_ascii=False) + "\n"


def test_a_result_is_indented_on_a_terminal():
    stream = Terminal()
    write_result(stream, RESULT)
    assert stream.getvalue().count("\n") > 1
    assert "中文" in stream.getvalue()
