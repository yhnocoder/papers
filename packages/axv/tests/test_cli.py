import argparse

import pytest
from support import running
from support.running import without_optional_packages

from axv.cli import parser


def test_every_command_is_explained_without_any_optional_package(tmp_path):
    ran = without_optional_packages(tmp_path, "--help")
    assert (ran.returncode, ran.stderr) == (0, "")
    assert all(f"\n  {command} " in ran.stdout for command in ("catalog", "recall", "curate", "reading", "translate", "compose", "status", "publish", "paper"))


def actions_of(command):
    return command._actions  # noqa: SLF001


def subcommands_of(command):
    return next((action.choices for action in actions_of(command) if isinstance(action.choices, dict)), {})


def commands_under(command_parser, words=()):
    yield words
    for name, below in subcommands_of(command_parser).items():
        yield from commands_under(below, (*words, name))


@pytest.mark.parametrize("words", list(commands_under(parser())), ids=lambda words: " ".join(["axv", *words]))
def test_the_help_of_every_command_is_shown(tmp_path, words, capsys):
    ran = running.run([*words, "--help"], tmp_path, tmp_path / "home")
    assert ran.code == 0
    shown = capsys.readouterr().out
    assert shown.startswith(f"Usage: {' '.join(['axv', *words])} ")
    assert "\x1b" not in shown


def command_parser_of(words):
    found = parser()
    for word in words:
        found = subcommands_of(found)[word]
    return found


def flattened(text):
    return " ".join(text.split())


@pytest.mark.parametrize("words", list(commands_under(parser())), ids=lambda words: " ".join(["axv", *words]))
def test_the_help_of_every_command_keeps_every_word_of_its_texts(tmp_path, words, capsys):
    running.run([*words, "--help"], tmp_path, tmp_path / "home")
    shown = flattened(capsys.readouterr().out)
    command = command_parser_of(words)
    texts = [command.description or "", *(action.help or "" for action in actions_of(command) if action.help != argparse.SUPPRESS)]
    assert [text for text in texts if flattened(text) not in shown] == []


@pytest.mark.parametrize(
    "words",
    [words for words in commands_under(parser()) if subcommands_of(command_parser_of(words))],
    ids=lambda words: " ".join(["axv", *words]),
)
def test_a_command_named_without_its_subcommand_shows_its_help(tmp_path, words):
    ran = running.run(words, tmp_path, tmp_path / "home")
    assert (ran.code, ran.stdout) == (2, "")
    assert ran.stderr.startswith(f"Usage: {' '.join(['axv', *words])} ")


@pytest.mark.parametrize("words", [["recall", "2026-12-11"], ["catalog", "list", "2026-12-11"], ["paper", "md", "2612.16829"], ["status"]], ids=" ".join)
def test_an_argument_a_command_does_not_take_is_told_with_the_usage_of_that_command(tmp_path, words, capsys):
    ran = running.run([*words, "--no-such-option"], tmp_path, tmp_path / "home")
    told = capsys.readouterr().err
    assert ran.code == 2
    assert told.startswith(f"Usage: axv {' '.join(word for word in words if not word[0].isdigit())} ")
    assert told.endswith("unrecognized arguments: --no-such-option\n")
