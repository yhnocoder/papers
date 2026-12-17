from collections import deque
from collections.abc import Callable, Iterable

from axv.common.errors import AxvError
from axv.papers.library import AbsentError, Obtained, RefusedError, TroubleError

TROUBLES_BEFORE_STOPPING = 3


class StoppedError(AxvError):
    pass


def obtain_each[T](
    asked: Iterable[T],
    obtain: Callable[[T], Obtained],
    obtained: Callable[[T, Obtained], None],
    missed: Callable[[T, AxvError], None],
) -> bool:
    waiting: deque[tuple[T, AxvError | None]] = deque((each, None) for each in asked)
    troubles_in_a_row = 0
    any_missed = False
    while waiting:
        each, earlier_trouble = waiting.popleft()
        try:
            got = obtain(each)
        except RefusedError as error:
            raise stopped(str(error), [(each, error), *waiting], missed) from None
        except TroubleError as error:
            troubles_in_a_row += 1
            if troubles_in_a_row == TROUBLES_BEFORE_STOPPING:
                reason = f"{TROUBLES_BEFORE_STOPPING} requests in a row failed, the last one because {error}"
                raise stopped(reason, [(each, error), *waiting], missed) from None
            if earlier_trouble is None:
                waiting.append((each, error))
                continue
            failure: AxvError = error
        except AbsentError as error:
            troubles_in_a_row = 0
            failure = error
        else:
            troubles_in_a_row = troubles_in_a_row if got.cached else 0
            obtained(each, got)
            continue
        missed(each, failure)
        any_missed = True
    return any_missed


def stopped[T](reason: str, left: Iterable[tuple[T, AxvError | None]], missed: Callable[[T, AxvError], None]) -> StoppedError:
    for each, trouble in left:
        if trouble is not None:
            missed(each, trouble)
    return StoppedError(f"{reason}; nothing more is requested in this run")
