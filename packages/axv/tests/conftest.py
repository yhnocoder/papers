import ipaddress
import os
import socket

import pytest
from support import boundary

FOREIGN_VARIABLES = ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME")
PROXY_VARIABLES = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")


def on_this_machine(host):
    if isinstance(host, bytes):
        host = host.decode()
    if host is None or host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def kept_on_this_machine(connect):
    def guarded(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not on_this_machine(address[0]):
            raise boundary.unprepared(f"a connection to {address[0]} was opened")
        return connect(self, address)

    return guarded


def resolved_on_this_machine(resolve):
    def guarded(host, *rest, **named):
        if not on_this_machine(host):
            raise boundary.unprepared(f"the address of {host} was looked up")
        return resolve(host, *rest, **named)

    return guarded


socket.socket.connect = kept_on_this_machine(socket.socket.connect)
socket.socket.connect_ex = kept_on_this_machine(socket.socket.connect_ex)
socket.getaddrinfo = resolved_on_this_machine(socket.getaddrinfo)


@pytest.fixture(autouse=True)
def closed_environment(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
    for name in [*FOREIGN_VARIABLES, *PROXY_VARIABLES, *(name.upper() for name in PROXY_VARIABLES)]:
        monkeypatch.delenv(name, raising=False)
    for name in [name for name in os.environ if name.startswith("AXV_")]:
        monkeypatch.delenv(name)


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
