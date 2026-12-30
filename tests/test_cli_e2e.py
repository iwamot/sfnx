"""The sfnx command run from end to end: a real file in, and what it prints and
writes out."""

import json

from sfnx.cli import main

SOURCE = """\
from sfnx import aws, state_machine


@state_machine
def pay(input):
    return aws.optimized.lambda_.invoke(FunctionName="${ChargeArn}", Payload=input)


@state_machine
def note(input):
    return "日本語"
"""


def test_the_machine_of_a_source_is_printed(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(SOURCE.replace("@state_machine\ndef pay", "def pay"), "utf-8")
    assert main(["compile", str(source)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["States"] == {"return": {"Type": "Succeed", "Output": "日本語"}}


def test_each_machine_of_a_source_is_written_to_a_directory(tmp_path):
    source, out = tmp_path / "app.py", tmp_path / "new" / "out"
    source.write_text(SOURCE, "utf-8")
    assert main(["compile", str(source), "-o", str(out)]) == 0
    assert sorted(path.name for path in out.iterdir()) == [
        "note.asl.json",
        "pay.asl.json",
    ]


def test_the_placeholders_of_a_source_are_listed(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(SOURCE, "utf-8")
    assert main(["placeholders", str(source)]) == 0
    assert capsys.readouterr().out.split() == ["ChargeArn", "pay.return"]
    assert main(["placeholders", "--envsubst", str(source)]) == 0
    assert capsys.readouterr().out == "${ChargeArn}\n"


def test_the_paragraph_for_an_agent_is_printed(capsys):
    assert main(["--instructions"]) == 0
    assert "sfnx compile app.py" in capsys.readouterr().out
