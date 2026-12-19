import re

import pytest
from support.running import run

from axv.pipeline.flow import FLOW


@pytest.mark.parametrize("command", [command for command, steps in FLOW.commands.items() if steps[-1].expected])
def test_the_help_of_each_command_explains_every_value_its_expectations_may_name(tmp_path, command, capsys):
    assert run([*command.split(), "--help"], tmp_path, tmp_path / "home").code == 0
    explained = set(re.findall(r"^    (\w+) {2,}", capsys.readouterr().out.split("What it should get is one of these:")[1], re.MULTILINE))
    assert explained == set(FLOW.commands[command][-1].expected)
