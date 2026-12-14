import itertools
import json
import multiprocessing
from datetime import UTC, datetime, timedelta

import pytest

from axv.pacing import Pacing
from axv.sites import Site
from axv.web import Reply

ARXIV = Site("arxiv.org", 15.0)
OAI = Site("oaipmh.arxiv.org", 10.0)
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


def test_requests_to_one_site_get_times_an_interval_apart_from_the_first_which_goes_at_once(pacing, clock):
    assert [pacing.reserve(ARXIV) for _ in range(3)] == [clock.after(0), clock.after(15), clock.after(30)]
    assert booked(pacing) == {ARXIV.host: clock.after(45)}


def test_one_site_does_not_delay_another(pacing, clock):
    assert [pacing.reserve(ARXIV), pacing.reserve(ARXIV), pacing.reserve(OAI), pacing.reserve(OAI)] == [
        clock.after(0),
        clock.after(15),
        clock.after(0),
        clock.after(10),
    ]


def test_a_time_that_has_passed_delays_nothing(pacing, clock):
    pacing.reserve(ARXIV)
    clock.moment += timedelta(seconds=1000)
    assert pacing.reserve(ARXIV) == clock.after(1000)


@pytest.mark.parametrize("content", [b"", b"{not json", b"[1, 2]", b'{"arxiv.org": "soon"}', b'{"arxiv.org": true}', b"\xff\xfe\x00"])
def test_a_record_that_cannot_be_believed_means_every_site_is_free(pacing, clock, content):
    pacing.path.parent.mkdir(parents=True)
    pacing.path.write_bytes(content)
    assert pacing.reserve(ARXIV) == clock.after(0)
    assert booked(pacing) == {ARXIV.host: clock.after(15)}


def test_a_time_far_in_the_future_is_not_believed(pacing, clock):
    pacing.path.parent.mkdir(parents=True)
    pacing.path.write_text(json.dumps({ARXIV.host: clock.after(601), OAI.host: clock.after(599)}))
    assert (pacing.reserve(ARXIV), pacing.reserve(OAI)) == (clock.after(0), clock.after(599))


def test_waiting_for_a_site_pauses_until_an_interval_after_the_request_before_began(pacing, clock):
    pacing.wait_for(ARXIV)
    assert clock.pauses == []
    clock.moment += timedelta(seconds=4)
    pacing.wait_for(ARXIV)
    assert clock.pauses == [11.0]
    assert clock.now().timestamp() == clock.after(15)


def test_a_request_that_took_longer_than_the_interval_is_followed_at_once(pacing, clock):
    pacing.wait_for(ARXIV)
    clock.moment += timedelta(seconds=40)
    pacing.wait_for(ARXIV)
    assert clock.pauses == []
    assert booked(pacing) == {ARXIV.host: clock.after(55)}


def test_a_request_made_through_the_pacing_takes_its_turn_at_its_site(pacing, clock):
    asked = []

    def get(url):
        asked.append((url, clock.now().timestamp()))
        clock.moment += timedelta(seconds=8)
        return Reply(url, 200, b"page")

    paced = pacing.paced(get, OAI)
    assert [paced("first").body, paced("second").body, paced("third").body] == [b"page"] * 3
    assert asked == [("first", clock.after(0)), ("second", clock.after(10)), ("third", clock.after(20))]
    assert clock.pauses == [2.0, 2.0]


def reserve_many(path, interval, count, queue):
    pacing = Pacing(path, lambda: datetime.now(UTC), lambda _seconds: None)
    queue.put([pacing.reserve(Site("example.org", interval)) for _ in range(count)])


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
