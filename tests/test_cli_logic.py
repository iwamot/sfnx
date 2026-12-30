"""What the CLI writes for the definitions of a source, and where, as its help
and the README say it."""

from pathlib import Path

import pytest

from sfnx.cli_logic import Asked, asked, document, failure, outputs, shown, unwritten
from sfnx.diagnostics_logic import CompileError

PAY = {"StartAt": "pay"}
REFUND = {"StartAt": "refund"}
PAY_TEXT = b'{\n  "StartAt": "pay"\n}\n'
REFUND_TEXT = b'{\n  "StartAt": "refund"\n}\n'


@pytest.mark.parametrize(
    ("command", "instructions", "expected"),
    [
        (None, False, Asked.HELP),
        ("", False, Asked.HELP),
        ("compile", False, Asked.COMPILE),
        ("placeholders", False, Asked.PLACEHOLDERS),
        # --instructions prints the paragraph and exits.
        (None, True, Asked.INSTRUCTIONS),
        ("compile", True, Asked.INSTRUCTIONS),
    ],
)
def test_asked(command, instructions, expected):
    assert asked(command, instructions) is expected


@pytest.mark.parametrize(
    ("used", "as_envsubst", "expected"),
    [
        (
            {"ChargeArn": ["Pay.charge", "Pay.again"], "Table": ["Pay.get"]},
            False,
            "ChargeArn  Pay.charge, Pay.again\nTable      Pay.get\n",
        ),
        (
            {"ChargeArn": ["Pay.charge", "Pay.again"], "Table": ["Pay.get"]},
            True,
            "${ChargeArn} ${Table}\n",
        ),
        ({}, False, ""),
        ({}, True, "\n"),
    ],
)
def test_shown(used, as_envsubst, expected):
    assert shown(used, as_envsubst) == expected


@pytest.mark.parametrize(
    ("source", "definitions", "output", "expected"),
    [
        # The only machine goes to the standard output or to the .json file.
        ("app.py", {"pay": PAY}, None, [(None, PAY_TEXT)]),
        ("app.py", {"pay": PAY}, "x.json", [(Path("x.json"), PAY_TEXT)]),
        ("app.py", {"pay": PAY}, "o/X.ASL.JSON", [(Path("o/X.ASL.JSON"), PAY_TEXT)]),
        # Anything else is a directory.
        ("app.py", {"pay": PAY}, "out", [(Path("out/pay.asl.json"), PAY_TEXT)]),
        (
            "app.py",
            {"pay": PAY, "refund": REFUND},
            "out/",
            [
                (Path("out/pay.asl.json"), PAY_TEXT),
                (Path("out/refund.asl.json"), REFUND_TEXT),
            ],
        ),
        ("app.py", {"pay": PAY}, "x.json/", [(Path("x.json/pay.asl.json"), PAY_TEXT)]),
        ("app.py", {"pay": PAY}, "", [(Path("pay.asl.json"), PAY_TEXT)]),
        ("app.py", {}, "out", []),
        (
            "app.py",
            {"pay": PAY, "refund": REFUND},
            None,
            ValueError(
                "app.py defines 2 state machines (pay, refund); pass -o out/ to write"
                " one file each"
            ),
        ),
        (
            "app.py",
            {"pay": PAY, "refund": REFUND},
            "x.json",
            ValueError(
                "app.py defines 2 state machines (pay, refund); pass -o out/ to write"
                " one file each"
            ),
        ),
    ],
)
def test_outputs(source, definitions, output, expected):
    assert repr(outputs(source, definitions, output)) == repr(expected)


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        # The keys stay in their order, each member on a line of its own.
        (
            {"b": [1, {"c": None}], "a": {}},
            '{\n  "b": [\n    1,\n    {\n      "c": null\n    }\n  ],\n  "a": {}\n}\n',
        ),
        # Text is as written, but for what JSON has to escape.
        (
            {"日本語 é 🧾": 'a "b" \\ \n\x01\u2028'},
            '{\n  "日本語 é 🧾": "a \\"b\\" \\\\ \\n\\u0001\u2028"\n}\n',
        ),
        # Half of a surrogate pair has no bytes in UTF-8.
        ({"\ud83e": "é\udfff"}, '{\n  "\\ud83e": "é\\udfff"\n}\n'),
    ],
)
def test_document(definition, expected):
    assert document(definition).decode() == expected


@pytest.mark.parametrize(
    ("failed", "target", "expected"),
    [
        # A write does not name its file, and the opening before it does.
        (
            OSError(28, "No space left on device"),
            Path("out/pay.asl.json"),
            "[Errno 28] No space left on device: 'out/pay.asl.json'",
        ),
        (
            OSError(28, "No space left on device", ""),
            Path("out/pay.asl.json"),
            "[Errno 28] No space left on device: 'out/pay.asl.json'",
        ),
        (
            PermissionError(13, "Permission denied", "other"),
            Path("out/pay.asl.json"),
            "[Errno 13] Permission denied: 'other'",
        ),
    ],
)
def test_unwritten(failed, target, expected):
    assert str(unwritten(failed, target)) == expected


# The codes are those the README documents.
@pytest.mark.parametrize(
    ("failed", "expected"),
    [
        (
            CompileError("no", line=2, column=3, filename="app.py"),
            ("app.py:2:3: no", 1),
        ),
        (ValueError("two machines"), ("two machines", 2)),
        (
            PermissionError(13, "Permission denied", "app.py"),
            ("app.py: Permission denied", 2),
        ),
        (PermissionError(13, "Permission denied"), ("[Errno 13] Permission denied", 2)),
        (OSError(), ("", 2)),
        (KeyError("x"), ("Internal error: 'x'", 3)),
        (RecursionError("too deep"), ("Internal error: too deep", 3)),
    ],
)
def test_failure(failed, expected):
    assert failure(failed) == expected
