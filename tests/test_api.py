"""compile_source: every machine of a source by its function's name, or an
error that says where in the source it is."""

import ast
import itertools

import pytest

from sfnx.compiler import CompileError, compile_source

IMPORT = "from sfnx import state_machine\n"
MACHINE = "\n\n@state_machine\ndef {0}(input):\n    return {1!r}\n"
NAMES = ["pay", "refund", "支払い", "a"]
FILES = ["app.py", "dir/日本語.py", "<string>"]
# What the compiler rejects, with the text the error points at and the start
# of its message. Each is a line of its own at the end of a source.
REJECTED = [
    ("def f(input:", "(", "'(' was never closed"),
    ("y = = 3", "= 3", "invalid syntax"),
    (
        '@state_machine\ndef f(input):\n    return input["a"] + input["b"]',
        'input["a"] +',
        "+ adds numbers, joins strings or lists",
    ),
    (
        '@state_machine\ndef f(input):\n    return ["日本語 🧾", frozenset(input)]',
        "frozenset",
        "calling frozenset()",
    ),
]


def test_every_machine_is_returned_under_its_name_in_the_order_written():
    for size in range(1, len(NAMES) + 1):
        for names in itertools.permutations(NAMES, size):
            source = IMPORT + "".join(MACHINE.format(name, name) for name in names)
            compiled = compile_source(source)
            assert list(compiled) == list(names)
            for name in names:
                # Each is what it is alone in its module.
                alone = compile_source(IMPORT + MACHINE.format(name, name))
                assert {name: compiled[name]} == alone


@pytest.mark.parametrize("filename", FILES)
def test_an_error_carries_the_line_the_cli_prints(filename):
    for (rejected, pointed, message), above in itertools.product(REJECTED, range(4)):
        source = IMPORT + MACHINE.format("ok", 1) + "# 注\n" * above + rejected + "\n"
        with pytest.raises(CompileError) as raised:
            compile_source(source, filename)
        error = raised.value
        assert isinstance(error, ValueError)
        assert error.filename == filename
        assert error.message.startswith(message)
        line = source.split("\n")[error.line - 1]
        assert error.line == source[: source.rindex(pointed)].count("\n") + 1
        assert line[error.column - 1 :].startswith(pointed)
        assert str(error) == f"{filename}:{error.line}:{error.column}: {error.message}"


def test_a_source_without_a_machine_is_an_error_at_its_start():
    plain = ["", "x = 1\n", IMPORT, "def pay(input):\n    return 1\n", IMPORT + "\n#\n"]
    for source in plain:
        ast.parse(source)
        with pytest.raises(CompileError, match="no state machine here") as raised:
            compile_source(source)
        assert str(raised.value).startswith("<string>:1:1: ")
