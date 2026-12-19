import itertools
import json
import multiprocessing
import time
from datetime import UTC, datetime, timedelta

import pytest

from axv.catalog.oai import OAI_SITE
from axv.common.pacing import HORIZON, Pacing, Site, Turn
from axv.common.web import Reply
from axv.papers.sources import EXPORT

START = datetime(2026, 12, 14, 6, 30, tzinfo=UTC)
ROUNDING = 1e-6


class Clock:
    def __init__(self):
        self.moment = START
        self.pauses = []
        self.on_pause = None

    def now(self):
        return self.moment

    def pause(self, seconds):
        self.pauses.append(seconds)
        self.moment += timedelta(seconds=seconds)
        if self.on_pause is not None:
            self.on_pause()

    def after(self, seconds):
        return START.timestamp() + seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pacing(tmp_path, clock):
    return Pacing(tmp_path / "cache" / "pacing.json", clock.now, clock.pause)


def booked(pacing):
    return json.loads(pacing.path.read_text())


def requests_taking(clock, seconds):
    asked = []

    def get(url, _seconds):
        began = clock.now().timestamp()
        clock.moment += timedelta(seconds=seconds)
        asked.append((url, began - clock.after(0), clock.now().timestamp() - clock.after(0)))
        return Reply(url, 200, b"page")

    return get, asked


def test_export_is_asked_three_times_in_a_row_then_rests_a_second_after_the_third_answer(pacing, clock):
    get, asked = requests_taking(clock, 0.5)
    paced = pacing.paced(get, EXPORT)
    for number in range(7):
        paced(str(number))
    starts = [round(began, 6) for _url, began, _ended in asked]
    assert starts == [0.0, 0.5, 1.0, 2.5, 3.0, 3.5, 5.0]
    assert clock.pauses == [1.0, 1.0]
    assert booked(pacing) == {EXPORT.host: {"free_at": clock.after(5.5), "done": 1, "busy": False}}


def test_a_page_of_oai_goes_an_interval_after_the_one_before_began(pacing, clock):
    get, asked = requests_taking(clock, 8.0)
    paced = pacing.paced(get, OAI_SITE)
    for number in range(3):
        paced(str(number))
    assert [began for _url, began, _ended in asked] == [0.0, 10.0, 20.0]
    assert clock.pauses == [2.0, 2.0]


def test_a_request_that_took_longer_than_the_interval_is_followed_at_once(pacing, clock):
    get, asked = requests_taking(clock, 40.0)
    paced = pacing.paced(get, OAI_SITE)
    paced("first")
    paced("second")
    assert ([began for _url, began, _ended in asked], clock.pauses) == ([0.0, 40.0], [])


def test_one_site_does_not_delay_another(pacing, clock):
    pacing.wait_for(OAI_SITE)
    assert pacing.wait_for(EXPORT).start == clock.after(0)
    assert clock.pauses == []


def test_a_request_that_fails_still_counts_and_releases_the_site(pacing, clock):
    def broken(_url, _seconds):
        clock.moment += timedelta(seconds=0.5)
        raise OSError("reset")

    paced = pacing.paced(broken, EXPORT)
    for _ in range(3):
        with pytest.raises(OSError, match="reset"):
            paced("page")
    assert booked(pacing) == {EXPORT.host: {"free_at": clock.after(2.5), "done": 0, "busy": False}}


def test_a_site_another_process_is_asking_is_waited_for_until_its_answer_and_no_longer(tmp_path, clock):
    path = tmp_path / "pacing.json"
    other, waiting = Pacing(path, clock.now, clock.pause), Pacing(path, clock.now, clock.pause)
    held = other.wait_for(EXPORT)
    answered_after = 0.35

    def answer_arrives():
        if clock.now().timestamp() >= clock.after(answered_after):
            other.finish(held)

    clock.on_pause = answer_arrives
    turn = waiting.wait_for(EXPORT)
    assert turn.start - clock.after(0) == pytest.approx(0.4)
    assert sum(clock.pauses) == pytest.approx(0.4)


@pytest.mark.parametrize(("site", "hold"), [(OAI_SITE, 120.0), (EXPORT, 600.0)])
def test_a_site_left_held_by_a_process_that_died_is_free_again_after_the_time_a_request_may_take(tmp_path, clock, site, hold):
    path = tmp_path / "pacing.json"
    died, waiting = Pacing(path, clock.now, clock.pause), Pacing(path, clock.now, clock.pause)
    for _ in range(site.burst):
        died.finish(died.wait_for(site))
    turn = died.take(site)
    assert isinstance(turn, Turn)
    assert turn.start > clock.after(0)
    assert waiting.wait_for(site).start - turn.start == pytest.approx(hold)


def test_each_site_is_paced_with_the_time_a_request_to_it_may_take(pacing):
    allowed = []

    def fetch(url, seconds):
        allowed.append(seconds)
        return Reply(url, 200)

    pacing.paced(fetch, OAI_SITE)("page")
    pacing.paced(fetch, EXPORT)("paper")
    assert allowed == [120.0, 600.0]


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"{not json",
        b"[1, 2]",
        b'{"export.arxiv.org": 1797316492.0}',
        b'{"export.arxiv.org": {"free_at": "soon", "done": 0, "busy": false}}',
        b"\xff\xfe\x00",
    ],
)
def test_a_record_that_cannot_be_believed_means_every_site_is_free(pacing, clock, content):
    pacing.path.parent.mkdir(parents=True)
    pacing.path.write_bytes(content)
    assert pacing.wait_for(EXPORT).start == clock.after(0)


def test_a_time_far_in_the_future_is_not_believed(pacing, clock):
    pacing.path.parent.mkdir(parents=True)
    slot = {"done": 0, "busy": False}
    beyond, within = clock.after(HORIZON + 1), clock.after(HORIZON - 1)
    pacing.path.write_text(json.dumps({EXPORT.host: {**slot, "free_at": beyond}, OAI_SITE.host: {**slot, "free_at": within}}))
    assert (pacing.wait_for(EXPORT).start, pacing.wait_for(OAI_SITE).start) == (clock.after(0), within)


SHARED = Site("example.org", 0.0, burst=3, rest=0.05)


def ask_many(path, count, queue):
    pacing = Pacing(path, lambda: datetime.now(UTC), time.sleep)
    asked = []

    def get(url, _seconds):
        began = time.time()
        time.sleep(0.01)
        asked.append((began, time.time()))
        return Reply(url, 200)

    paced = pacing.paced(get, SHARED)
    for _ in range(count):
        paced("page")
    queue.put(asked)


def test_processes_asking_at_once_never_overlap_and_rest_after_every_third_request(tmp_path):
    workers, count = 4, 6
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    processes = [context.Process(target=ask_many, args=(tmp_path / "pacing.json", count, queue)) for _ in range(workers)]
    for process in processes:
        process.start()
    asked = sorted(itertools.chain.from_iterable(queue.get(timeout=60) for _ in processes))
    for process in processes:
        process.join(timeout=60)
    assert len(asked) == workers * count
    assert all(later[0] >= earlier[1] - ROUNDING for earlier, later in itertools.pairwise(asked))
    third_answers = [ended for _began, ended in asked[2::3]]
    following = [began for began, _ended in asked[3::3]]
    assert all(began - ended >= SHARED.rest - ROUNDING for ended, began in zip(third_answers, following, strict=False))
