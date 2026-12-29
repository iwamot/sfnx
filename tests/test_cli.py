"""The sfnx command run from end to end: real files in, what it prints, writes
and exits with out."""

import itertools
import json

import pytest

from sfnx.cli import INSTRUCTIONS, main, parser

SOURCE = "from sfnx import state_machine\n\n\n@state_machine\ndef {name}(input):\n    return 1\n"


def test_prints_the_only_machine(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(SOURCE.format(name="pay"))
    assert main(["compile", str(source)]) == 0
    assert json.loads(capsys.readouterr().out)["StartAt"] == "return"


def test_writes_a_file(tmp_path):
    source = tmp_path / "app.py"
    source.write_text(SOURCE.format(name="pay"))
    output = tmp_path / "pay.asl.json"
    assert main(["compile", str(source), "-o", str(output)]) == 0
    assert json.loads(output.read_text())["StartAt"] == "return"


def test_writes_a_directory(tmp_path):
    source = tmp_path / "app.py"
    source.write_text(SOURCE.format(name="a") + "\n\n" + SOURCE.format(name="b"))
    assert main(["compile", str(source), "-o", str(tmp_path / "out")]) == 0
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [
        "a.asl.json",
        "b.asl.json",
    ]


def test_several_machines_need_a_directory(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(SOURCE.format(name="a") + "\n\n" + SOURCE.format(name="b"))
    assert main(["compile", str(source)]) == 2
    assert (
        "defines 2 state machines (a, b); pass -o out/ to write one file each"
        in capsys.readouterr().err
    )


def test_rejected_source(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text("x = 1\n")
    assert main(["compile", str(source)]) == 1
    assert capsys.readouterr().err.startswith(f"{source}:1:1: no state machine here")


def test_missing_file(tmp_path, capsys):
    missing = tmp_path / "missing.py"
    assert main(["compile", str(missing)]) == 2
    assert capsys.readouterr().err.startswith(f"{missing}: No such file")


def test_a_file_that_python_cannot_decode(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_bytes(b"\xff")
    assert main(["compile", str(source)]) == 1
    assert capsys.readouterr().err.startswith(
        f"{source}:1:1: invalid or missing encoding declaration; save the file as UTF-8"
    )
    source.write_bytes(b'x = 1\ny = "\xff"\n')
    assert main(["compile", str(source)]) == 1
    assert capsys.readouterr().err.startswith(
        f"{source}:2:1: the bytes are not utf-8: invalid start byte; save the file"
    )


def test_text_is_utf_8_whatever_the_locale(tmp_path, capsysbinary):
    # Python reads a source as UTF-8 unless it declares an encoding, and the
    # definition keeps the text as written.
    source = tmp_path / "app.py"
    body = 'from sfnx import state_machine\n\n\n@state_machine\ndef pay(input):\n    return "日本語"\n'
    source.write_bytes(body.encode())
    assert main(["compile", str(source)]) == 0
    assert '"Output": "日本語"'.encode() in capsysbinary.readouterr().out
    latin = tmp_path / "latin.py"
    latin.write_bytes(
        b"# -*- coding: latin-1 -*-\n" + body.replace("日本語", "é").encode("latin-1")
    )
    output = tmp_path / "nested" / "pay.ASL.JSON"
    assert main(["compile", str(latin), "-o", str(output)]) == 0
    assert '"Output": "é"'.encode() in output.read_bytes()


def test_machines_with_the_same_name(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(SOURCE.format(name="pay") + "\n\n" + SOURCE.format(name="pay"))
    assert main(["compile", str(source)]) == 1
    assert "another state machine is named pay; give each its own name" in (
        capsys.readouterr().err
    )


def test_internal_error(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(SOURCE.format(name="pay").replace("1", "input" + "[0]" * 5000))
    assert main(["compile", str(source)]) == 3
    assert capsys.readouterr().err.startswith("Internal error:")


def test_no_command(capsys):
    assert main([]) == 2
    assert "usage: sfnx" in capsys.readouterr().err


def test_instructions(capsys):
    assert main(["--instructions"]) == 0
    assert capsys.readouterr().out == INSTRUCTIONS + "\n"


def test_a_rejected_line_names_the_character_column(tmp_path, capsys):
    # The parser counts the column of a node in UTF-8 bytes; what is printed
    # counts characters, so an editor can open the character it names.
    body = (
        "from sfnx import state_machine\n\n\n@state_machine\ndef pay(input):\n"
        '    return {"日本語": frozenset(input)}\n'
    )
    source = tmp_path / "app.py"
    source.write_bytes(body.encode())
    assert main(["compile", str(source)]) == 1
    assert capsys.readouterr().err.startswith(f"{source}:6:20: calling frozenset()")
    latin = tmp_path / "latin.py"
    latin.write_bytes(
        b"# -*- coding: latin-1 -*-\n" + body.replace("日本語", "é").encode("latin-1")
    )
    assert main(["compile", str(latin)]) == 1
    assert capsys.readouterr().err.startswith(f"{latin}:7:18: calling frozenset()")


PLACED = """\
from sfnx import aws, state_machine


@state_machine
def pay(input):
    aws.optimized.lambda_.invoke(FunctionName="${ChargeFunctionArn}", Payload=input)
    return aws.sdk.dynamodb.get_item(TableName="${Table}", Key=input)
"""


def test_lists_the_placeholders_of_a_source(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(PLACED)
    assert main(["placeholders", str(source)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == ["ChargeFunctionArn", "Table"]
    assert main(["placeholders", "--envsubst", str(source)]) == 0
    assert capsys.readouterr().out == "${ChargeFunctionArn} ${Table}\n"


def test_placeholders_rejects_a_source_as_compile_does(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text("x = 1\n")
    assert main(["placeholders", str(source)]) == 1
    assert capsys.readouterr().err.startswith(f"{source}:1:1: no state machine here")


def test_source_locations_name_the_path_it_was_given(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text(
        "from sfnx import state_machine\n\n\n@state_machine\ndef pay(input):\n"
        "    # done\n    return 1\n"
    )
    assert main(["compile", "app.py", "--source-locations"]) == 0
    definition = json.loads(capsys.readouterr().out)
    assert definition["States"]["return"]["Comment"] == (
        'done\nsfnx-source: {"file": "app.py", "spans": [{"at": "7:5-7:13"}]}'
    )
    assert main(["compile", "app.py"]) == 0
    assert "sfnx-source" not in capsys.readouterr().out


def test_the_options_of_a_command_are_read_wherever_they_are():
    commands = {
        "compile": [["--source-locations"], ["-o", "out/"]],
        "placeholders": [["--envsubst"]],
    }
    given = {"compile": {"output": None, "source_locations": False}}
    given["placeholders"] = {"envsubst": False}
    says = {
        "--source-locations": ("source_locations", True),
        "--envsubst": ("envsubst", True),
        "-o": ("output", "out/"),
        "--output": ("output", "out/"),
    }
    for command, options in commands.items():
        for size in range(len(options) + 1):
            for parts in itertools.permutations([*options[:size], ["é.py"]]):
                for long in [False, True]:
                    words = [word for part in parts for word in part]
                    if long:
                        words = [{"-o": "--output"}.get(word, word) for word in words]
                    read = vars(parser().parse_args([command, *words]))
                    expected = {"command": command, "source": "é.py"}
                    expected |= {"instructions": False, **given[command]}
                    expected |= dict(says[word] for word in words if word in says)
                    assert read == expected, words


def test_a_call_that_is_wrong_is_refused(capsys):
    wrong = [["compile"], ["placeholders"], ["build", "a.py"], ["--none"]]
    wrong += [["compile", "a.py", "-o"], ["compile", "a.py", "--envsubst"]]
    wrong += [["compile", "a.py", "b.py"], ["placeholders", "a.py", "-o", "b"]]
    for words in wrong:
        with pytest.raises(SystemExit) as raised:
            parser().parse_args(words)
        assert raised.value.code == 2, words
        assert "usage: sfnx" in capsys.readouterr().err
