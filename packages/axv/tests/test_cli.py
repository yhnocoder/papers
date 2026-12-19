import pytest
from support import running
from support.running import without_optional_packages

from axv.cli import parser


def test_every_command_is_explained_without_any_optional_package(tmp_path):
    ran = without_optional_packages(tmp_path, "--help")
    assert (ran.returncode, ran.stderr) == (0, "")
    assert all(f"    {command} " in ran.stdout for command in ("catalog", "fetch", "to", "recall", "compose"))


def commands_under(command_parser, words=()):
    yield words
    for action in command_parser._actions:  # noqa: SLF001
        if isinstance(action.choices, dict):
            for name, below in action.choices.items():
                yield from commands_under(below, (*words, name))


@pytest.mark.parametrize("words", list(commands_under(parser())), ids=lambda words: " ".join(["axv", *words]))
def test_the_help_of_every_command_is_shown(tmp_path, words, capsys):
    ran = running.run([*words, "--help"], tmp_path, tmp_path / "home")
    assert ran.code == 0
    assert capsys.readouterr().out.startswith(f"usage: {' '.join(['axv', *words])} ")
