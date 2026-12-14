import itertools
import json
import multiprocessing
from datetime import UTC, datetime, timedelta

import pytest

from axv.pacing import Pacing
from axv.sites import Site
from axv.web import Reply

QUICK = Site("ar5iv.labs.arxiv.org", 5.0)
SLOW = Site("arxiv.org", 15.0)
START = datetime(2026, 12, 14, 6, 30, tzinfo=UTC)
ROUNDING = 1e-6


class Clock:
    def __init__(self):
        self.moment = START
        self.pauses = []

    def now(self):
        return self.moment

    def pause(self, seconds):
        self.pauses.append(seconds)
        self.moment += timedelta(seconds=seconds)

    def after(self, seconds):
        return START.timestamp() + seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pacing(tmp_path, clock):
    return Pacing(tmp_path / "cache" / "schedule.json", clock.now, clock.pause)


def booked(pacing):
    return json.loads(pacing.path.read_text())


def test_the_first_request_goes_out_at_once_to_the_site_with_the_shorter_interval(pacing, clock):
    assert pacing.reserve([SLOW, QUICK]) == (QUICK, clock.after(0))
    assert booked(pacing) == {QUICK.host: clock.after(5)}


def test_requests_spread_over_the_sites_by_which_is_free_first(pacing, clock):
    taken = [pacing.reserve([QUICK, SLOW]) for _ in range(6)]
    assert taken == [
        (QUICK, clock.after(0)),
        (SLOW, clock.after(0)),
        (QUICK, clock.after(5)),
        (QUICK, clock.after(10)),
        (QUICK, clock.after(15)),
        (SLOW, clock.after(15)),
    ]


def test_only_the_sites_that_can_answer_are_considered(pacing, clock):
    assert pacing.reserve([SLOW]) == (SLOW, clock.after(0))
    assert pacing.reserve([SLOW]) == (SLOW, clock.after(15))
    assert pacing.reserve([QUICK, SLOW]) == (QUICK, clock.after(0))


def test_a_time_that_has_passed_delays_nothing(pacing, clock):
    pacing.reserve([QUICK])
    clock.moment += timedelta(seconds=1000)
    assert pacing.reserve([QUICK]) == (QUICK, clock.after(1000))


@pytest.mark.parametrize("content", [b"", b"{not json", b"[1, 2]", b'{"arxiv.org": "soon"}', b'{"arxiv.org": true}', b"\xff\xfe\x00"])
def test_a_record_that_cannot_be_believed_means_every_site_is_free(pacing, clock, content):
    pacing.path.parent.mkdir(parents=True)
    pacing.path.write_bytes(content)
    assert pacing.reserve([SLOW]) == (SLOW, clock.after(0))
    assert booked(pacing) == {SLOW.host: clock.after(15)}


def test_a_time_far_in_the_future_is_not_believed(pacing, clock):
    pacing.path.parent.mkdir(parents=True)
    pacing.path.write_text(json.dumps({SLOW.host: clock.after(601), QUICK.host: clock.after(599)}))
    assert pacing.reserve([QUICK, SLOW]) == (SLOW, clock.after(0))
    assert booked(pacing)[QUICK.host] == clock.after(599)


def test_waiting_for_a_site_pauses_until_an_interval_after_the_request_before_began(pacing, clock):
    assert (pacing.wait_for([SLOW]), clock.pauses) == (SLOW, [])
    clock.moment += timedelta(seconds=4)
    assert (pacing.wait_for([SLOW]), clock.pauses) == (SLOW, [11.0])
    assert clock.now().timestamp() == clock.after(15)


def test_a_request_that_took_longer_than_the_interval_is_followed_at_once(pacing, clock):
    pacing.wait_for([SLOW])
    clock.moment += timedelta(seconds=40)
    assert (pacing.wait_for([SLOW]), clock.pauses) == (SLOW, [])
    assert booked(pacing) == {SLOW.host: clock.after(55)}


def test_a_request_made_through_the_pacing_takes_its_turn_at_its_site(pacing, clock):
    asked = []

    def get(url):
        asked.append((url, clock.now().timestamp()))
        clock.moment += timedelta(seconds=8)
        return Reply(url, 200, b"page")

    paced = pacing.paced(get, Site("oaipmh.arxiv.org", 10.0))
    assert [paced("first").body, paced("second").body, paced("third").body] == [b"page"] * 3
    assert asked == [("first", clock.after(0)), ("second", clock.after(10)), ("third", clock.after(20))]
    assert clock.pauses == [2.0, 2.0]


def reserve_many(path, interval, count, queue):
    pacing = Pacing(path, lambda: datetime.now(UTC), lambda _seconds: None)
    queue.put([pacing.reserve([Site("example.org", interval)])[1] for _ in range(count)])


def test_processes_running_at_once_get_times_at_least_an_interval_apart(tmp_path):
    interval, workers, count = 0.001, 4, 100
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    processes = [context.Process(target=reserve_many, args=(tmp_path / "schedule.json", interval, count, queue)) for _ in range(workers)]
    for process in processes:
        process.start()
    times = sorted(itertools.chain.from_iterable(queue.get(timeout=60) for _ in processes))
    for process in processes:
        process.join(timeout=60)
    assert len(times) == workers * count
    assert all(later - earlier >= interval - ROUNDING for earlier, later in itertools.pairwise(times))
