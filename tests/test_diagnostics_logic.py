"""The place an error names: the character an editor opens, whatever the
characters before it take in UTF-8."""

import ast

import pytest

from sfnx.diagnostics_logic import (
    CompileError,
    characters,
    line_of,
    source_of,
    written_as,
)
from tests.tables import node

SOURCE = "x = 1\ny = ['é日🧾', name]\n"


def named(source: str) -> ast.expr:
    """The node of name in a source."""
    return next(
        each
        for each in ast.walk(ast.parse(source))
        if isinstance(each, ast.Name) and each.id == "name"
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        # Without a place it is at the start.
        (CompileError("no state machine"), "<string>:1:1: no state machine"),
        (CompileError(""), "<string>:1:1: "),
        (CompileError("no", line=2, column=5), "<string>:2:5: no"),
        (CompileError("no", filename="app.py"), "app.py:1:1: no"),
        # The place of a node is over one given, and counts its bytes.
        (CompileError("no", named(SOURCE), line=9, column=9), "<string>:2:19: no"),
        # A module has no place.
        (CompileError("no", ast.parse("x"), line=2), "<string>:2:1: no"),
    ],
)
def test_compile_error(error, expected):
    assert str(error) == expected


LOCATED = CompileError("no", named(SOURCE)).located(SOURCE, "a.py")


@pytest.mark.parametrize(
    ("error", "filename", "expected"),
    [
        (CompileError("no", named(SOURCE)), "日本 語.py", "日本 語.py:2:13: no"),
        # A column of characters, as a syntax error of Python gives, stays.
        (CompileError("no", line=2, column=13), "app.py", "app.py:2:13: no"),
        # Read again, the place is the same.
        (LOCATED, "app.py", "app.py:2:13: no"),
        (CompileError("no"), "app.py", "app.py:1:1: no"),
        # A node of another source.
        (CompileError("no", named("if x:\n\n\n    name")), "app.py", "app.py:4:1: no"),
    ],
)
def test_compile_error_located(error, filename, expected):
    assert str(error.located(SOURCE, filename)) == expected


@pytest.mark.parametrize(
    ("lines", "number", "expected"),
    [
        (["a", "b"], 1, "a"),
        (["a", "b"], 2, "b"),
        (["a", "b"], 3, ""),
        (["a", "b"], 0, ""),
        (["a", "b"], -1, ""),
        ([], 1, ""),
    ],
)
def test_line_of(lines, number, expected):
    assert line_of(lines, number) == expected


@pytest.mark.parametrize(
    ("line", "column", "expected"),
    [
        ("abc", 1, 1),
        ("abc", 3, 3),
        # Characters of two, three and four bytes: each byte is of its own.
        ("éa", 1, 1),
        ("éa", 2, 1),
        ("éa", 3, 2),
        ("日a", 3, 1),
        ("日a", 4, 2),
        ("🧾a", 4, 1),
        ("🧾a", 5, 2),
        # A character that combines is one of its own, and so is a tab.
        ("e\u0301a", 4, 3),
        ("\ta", 2, 2),
        ("\u2028a", 4, 2),
        # Half of a pair takes three.
        ("\ud800a", 4, 2),
        # Right after the line, and beyond it.
        ("é", 3, 2),
        ("é", 9, 2),
        ("", 1, 1),
        ("a", 0, 1),
        ("a", -5, 1),
    ],
)
def test_characters(line, column, expected):
    assert characters(line, column) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("f( x )", "f(x)"),
        ("0xff", "255"),
        # A number longer than Python writes.
        pytest.param("0x" + "f" * 4000, None, id="long"),
    ],
)
def test_source_of(code, expected):
    assert source_of(node(code)) == expected


def dotted(depth: int) -> ast.expr:
    """a.b.b..., which the parser of some versions of Python does not read."""
    found: ast.expr = ast.Name("a")
    for _ in range(depth):
        found = ast.Attribute(found, "b")
    return found


@pytest.mark.parametrize(("depth", "expected"), [(2, "a.b.b"), (20_000, None)])
def test_source_of_nested_code(depth, expected):
    assert source_of(dotted(depth)) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("f( x )", "f(x)"),
        pytest.param("0x" + "f" * 4000, "this expression", id="long"),
    ],
)
def test_written_as(code, expected):
    assert written_as(node(code)) == expected
