import pytest
from support import boundary


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    boundary.drained()
    try:
        outcome = yield
    finally:
        problems = boundary.drained()
    if problems:
        pytest.fail(f"{item.name} reached outside what it prepared:\n" + "\n".join(problems), pytrace=False)
    return outcome
