import io
import threading
import time

from axv.pipeline.runtime.agents.processes import Children


def test_the_agents_are_stopped_when_axv_disappears_without_stopping_them(tmp_path):
    children = Children()
    ended = []
    worker = threading.Thread(target=lambda: ended.append(children.run(["sleep", "30"], io.BytesIO(), tmp_path / "errors.txt", lambda _line: None)))
    worker.start()
    while not children.running:
        time.sleep(0.01)
    reaper_input = children.reaper.stdin
    assert reaper_input is not None
    reaper_input.close()
    worker.join(timeout=10)
    assert ended
    assert ended[0].code == -15
    assert not ended[0].stopped
