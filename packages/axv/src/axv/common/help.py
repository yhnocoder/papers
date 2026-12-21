import argparse
import textwrap
from collections.abc import Mapping, Sequence

from rich_argparse import RawDescriptionRichHelpFormatter, RichHelpFormatter

ORDER_GAP = "\u00a0\u00a0"
WIDTH = 79


def filled(text: str) -> str:
    return "\n\n".join(textwrap.fill(paragraph, WIDTH) for paragraph in text.split("\n\n"))


def sentence_case(title: str) -> str:
    return title[:1].upper() + title[1:]


class HelpFormatter(RichHelpFormatter):
    help_markup = False
    text_markup = False
    group_name_formatter = staticmethod(sentence_case)


class DescribedHelpFormatter(RawDescriptionRichHelpFormatter):
    help_markup = False
    text_markup = False
    group_name_formatter = staticmethod(sentence_case)


def grouped(
    parser: argparse.ArgumentParser, commands: argparse.Action, groups: Sequence[tuple[str, Sequence[str]]], order: Mapping[str, str] | None = None
) -> None:
    helps = {action.dest: action.help for action in getattr(commands, "_choices_actions", [])}
    commands.help = argparse.SUPPRESS
    parser.usage = "%(prog)s COMMAND ..."
    options = [group for group in parser._action_groups if group.title == "options"]  # noqa: SLF001
    for title, names in groups:
        group = parser.add_argument_group(title)
        for shown in names:
            name = shown.split()[0]
            numbered = f"{(order or {})[name]}{ORDER_GAP}" if name in (order or {}) else ""
            group._group_actions.append(argparse.Action([], dest=name, metavar=shown, help=f"{numbered}{helps[name]}"))  # noqa: SLF001
    for group in options:
        parser._action_groups.remove(group)  # noqa: SLF001
        parser._action_groups.append(group)  # noqa: SLF001
