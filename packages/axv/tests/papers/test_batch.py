from pathlib import Path

import pytest

from axv.papers.batch import StoppedError, obtain_each
from axv.papers.cache import Copy
from axv.papers.library import AbsentError, Obtained, RefusedError, TroubleError
from axv.papers.sources import ARXIV
from axv.papers.target import Versioned

DOWNLOADED = Obtained(Copy(Versioned("2606.01234", 1), "arxiv.html", Path("kept")), ARXIV, cached=False)
CACHED = Obtained(DOWNLOADED.copy, ARXIV, cached=True)
ABSENT = AbsentError("absent")
TROUBLE = TroubleError("trouble")
REFUSED = RefusedError("arxiv.org refused the request")


class Work:
    def __init__(self, **outcomes):
        self.outcomes = {name: list(each) if isinstance(each, list) else [each] for name, each in outcomes.items()}
        self.attempts = []
        self.reports = []
        self.any_missed = None
        self.stopped = None

    def obtain(self, name):
        self.attempts.append(name)
        outcome = self.outcomes[name].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def run(self):
        try:
            self.any_missed = obtain_each(
                list(self.outcomes),
                self.obtain,
                lambda name, got: self.reports.append((name, "cached" if got.cached else "downloaded")),
                lambda name, error: self.reports.append((name, str(error))),
            )
        except StoppedError as error:
            self.stopped = str(error)
        return self


def test_every_paper_is_attempted_in_order_and_reported_once():
    work = Work(a=DOWNLOADED, b=CACHED, c=DOWNLOADED).run()
    assert (work.attempts, work.any_missed, work.stopped) == (["a", "b", "c"], False, None)
    assert work.reports == [("a", "downloaded"), ("b", "cached"), ("c", "downloaded")]


def test_an_absent_paper_is_missed_without_another_attempt_and_the_rest_goes_on():
    work = Work(a=ABSENT, b=DOWNLOADED).run()
    assert (work.attempts, work.any_missed, work.stopped) == (["a", "b"], True, None)
    assert work.reports == [("a", "absent"), ("b", "downloaded")]


def test_a_paper_in_trouble_is_attempted_once_more_after_all_the_others():
    work = Work(a=[TROUBLE, DOWNLOADED], b=DOWNLOADED, c=DOWNLOADED).run()
    assert (work.attempts, work.any_missed, work.stopped) == (["a", "b", "c", "a"], False, None)
    assert work.reports == [("b", "downloaded"), ("c", "downloaded"), ("a", "downloaded")]


def test_a_paper_in_trouble_twice_is_missed_and_not_attempted_a_third_time():
    work = Work(a=[TROUBLE, TROUBLE, DOWNLOADED], b=DOWNLOADED).run()
    assert (work.attempts, work.any_missed, work.stopped) == (["a", "b", "a"], True, None)
    assert work.reports == [("b", "downloaded"), ("a", "trouble")]


def test_three_troubles_in_a_row_stop_the_run_before_the_remaining_papers():
    work = Work(a=TROUBLE, b=TROUBLE, c=TROUBLE, d=DOWNLOADED, e=DOWNLOADED).run()
    assert work.attempts == ["a", "b", "c"]
    assert work.stopped == "3 requests in a row failed, the last one because trouble; nothing more is requested in this run"
    assert work.reports == [("c", "trouble"), ("a", "trouble"), ("b", "trouble")]


def test_a_single_paper_that_stays_in_trouble_is_missed_without_stopping_the_run():
    work = Work(a=[TROUBLE, TROUBLE]).run()
    assert (work.attempts, work.any_missed, work.stopped, work.reports) == (["a", "a"], True, None, [("a", "trouble")])


@pytest.mark.parametrize("answered", [DOWNLOADED, ABSENT])
def test_an_answer_from_the_site_between_troubles_starts_the_count_again(answered):
    work = Work(a=[TROUBLE, DOWNLOADED], b=[TROUBLE, DOWNLOADED], c=answered, d=[TROUBLE, DOWNLOADED], e=[TROUBLE, DOWNLOADED], f=DOWNLOADED).run()
    assert work.stopped is None
    assert work.attempts == ["a", "b", "c", "d", "e", "f", "a", "b", "d", "e"]


def test_a_paper_taken_from_the_cache_says_nothing_about_the_site_and_leaves_the_count():
    work = Work(a=TROUBLE, b=TROUBLE, c=CACHED, d=TROUBLE, e=DOWNLOADED).run()
    assert work.attempts == ["a", "b", "c", "d"]
    assert work.stopped is not None
    assert work.reports == [("c", "cached"), ("d", "trouble"), ("a", "trouble"), ("b", "trouble")]


def test_a_refusal_stops_the_run_at_once():
    work = Work(a=[TROUBLE, DOWNLOADED], b=DOWNLOADED, c=REFUSED, d=DOWNLOADED).run()
    assert work.attempts == ["a", "b", "c"]
    assert work.stopped == "arxiv.org refused the request; nothing more is requested in this run"
    assert work.reports == [("b", "downloaded"), ("c", "arxiv.org refused the request"), ("a", "trouble")]
