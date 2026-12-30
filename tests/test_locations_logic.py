"""The spans of the source and the location line --source-locations writes."""

import ast

import pytest

from sfnx.locations_logic import (
    Locations,
    Origin,
    colon,
    extended,
    joined_comments,
    line_with,
    location_line,
    locations,
    read_line,
    read_span,
    shared_comment,
    span,
    spans,
    split_comment,
    with_new,
)

SOURCE = """\
def f(a: dict[str, int] = {"a": 1}, *, b=[1, 2][0:1]) -> list[int]:
    for row in rows[1:]:
        if (
            row["n"] > 0
            and row == {"a": 1}
        ):
            x = "日本語 🧾"; y = 2
        elif row["é"][1:2] == "a:b":  # not this : one
            while f"{x:>3}": pass
        else:
            pass
"""
WHERE = locations(SOURCE, "app.py")


def starting(line: int, column: int) -> ast.stmt:
    """The statement of the source that starts at a byte of a line."""
    return next(
        each
        for each in ast.walk(ast.parse(SOURCE))
        if isinstance(each, ast.stmt)
        and (each.lineno, each.col_offset) == (line, column)
    )


FUNCTION = starting(1, 0)
LOOP = starting(2, 4)
TEST = starting(3, 8)
X = starting(7, 12)
ELIF = starting(8, 8)
WHILE = starting(9, 12)
# The spans of the header of the loop, of the same for its counter, and of the
# test.
HEADER = {"at": "2:5-2:25"}
STEP = {"at": "2:5-2:25", "role": "loop step"}
WHOLE = {"at": "3:9-11:17"}
HEADER_LINE = 'sfnx-source: {"file": "app.py", "spans": [{"at": "2:5-2:25"}]}'
WHOLE_LINE = 'sfnx-source: {"file": "app.py", "spans": [{"at": "3:9-11:17"}]}'
BOTH_LINE = (
    'sfnx-source: {"file": "app.py", "spans": [{"at": "2:5-2:25"}, '
    '{"at": "3:9-11:17"}]}'
)
OTHER_WAY = (
    'sfnx-source: {"file": "app.py", "spans": [{"at": "3:9-11:17"}, '
    '{"at": "2:5-2:25"}]}'
)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("a\nb\n", Locations(("a", "b", ""), "app.py")),
        # Python ends no line at these.
        ("a\fb\u2028c", Locations(("a\fb\u2028c",), "app.py")),
        ("", Locations(("",), "app.py")),
    ],
)
def test_locations(source, expected):
    assert locations(source, "app.py") == expected


@pytest.mark.parametrize(
    ("origins", "expected"),
    [
        ([Origin(LOOP, header=True), Origin(TEST)], BOTH_LINE),
        (
            [Origin(LOOP, "loop step", header=True)],
            (
                'sfnx-source: {"file": "app.py", "spans": [{"at": "2:5-2:25", '
                '"role": "loop step"}]}'
            ),
        ),
        ([], 'sfnx-source: {"file": "app.py", "spans": []}'),
    ],
)
def test_location_line(origins, expected):
    assert location_line(WHERE, origins) == expected


@pytest.mark.parametrize(
    ("file", "found", "expected"),
    [
        ("app.py", [HEADER, WHOLE], BOTH_LINE),
        # One line, whatever the file is named.
        (
            'dir/a "b"\n日本.py',
            [],
            'sfnx-source: {"file": "dir/a \\"b\\"\\n日本.py", "spans": []}',
        ),
    ],
)
def test_line_with(file, found, expected):
    assert line_with(file, found) == expected


@pytest.mark.parametrize(
    ("origins", "expected"),
    [
        (
            [Origin(LOOP, header=True), Origin(LOOP, "loop step", True), Origin(TEST)],
            [HEADER, STEP, WHOLE],
        ),
        # Each once.
        ([Origin(TEST), Origin(LOOP, header=True), Origin(TEST)], [WHOLE, HEADER]),
        ([], []),
    ],
)
def test_spans(origins, expected):
    assert spans(WHERE, origins) == expected


@pytest.mark.parametrize(
    ("line", "origins", "expected"),
    [
        (HEADER_LINE, [Origin(TEST)], BOTH_LINE),
        (HEADER_LINE, [Origin(LOOP, header=True)], HEADER_LINE),
        (BOTH_LINE, [], BOTH_LINE),
        (None, [Origin(TEST)], WHOLE_LINE),
        ("another text", [Origin(TEST)], WHOLE_LINE),
        # The file is that of the line.
        (
            'sfnx-source: {"file": "b.py", "spans": []}',
            [Origin(TEST)],
            'sfnx-source: {"file": "b.py", "spans": [{"at": "3:9-11:17"}]}',
        ),
    ],
)
def test_extended(line, origins, expected):
    assert extended(WHERE, line, origins) == expected


@pytest.mark.parametrize(
    ("found", "added", "expected"),
    [
        ([HEADER], [WHOLE, STEP], [HEADER, WHOLE, STEP]),
        ([HEADER, WHOLE], [WHOLE, HEADER], [HEADER, WHOLE]),
        ([], [HEADER], [HEADER]),
        ([HEADER], [], [HEADER]),
    ],
)
def test_with_new(found, added, expected):
    assert with_new(found, added) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (BOTH_LINE, ("app.py", [HEADER, WHOLE])),
        ('sfnx-source: {"file": "日本 語", "spans": []}', ("日本 語", [])),
        ("", None),
        ("another text", None),
        (' sfnx-source: {"file": "a", "spans": []}', None),
        # Text a person wrote after the same word.
        ("sfnx-source: ", None),
        ("sfnx-source: {", None),
        ("sfnx-source: []", None),
        ("sfnx-source: {}", None),
        ('sfnx-source: {"file": "a"}', None),
        ('sfnx-source: {"spans": []}', None),
        ('sfnx-source: {"file": "a", "spans": 1}', None),
        ('sfnx-source: {"file": "a", "spans": [{"at": "1"}, 1]}', None),
        pytest.param("sfnx-source: " + "[" * 100_000, None, id="deep"),
    ],
)
def test_read_line(line, expected):
    assert read_line(line) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"at": "1:1-1:2"}, {"at": "1:1-1:2"}),
        ({"at": "1:1-1:2", "role": "loop"}, {"at": "1:1-1:2", "role": "loop"}),
        ({"role": "loop"}, None),
        ({"at": 1}, None),
        ({"at": "1:1-1:2", "role": None}, None),
        ("1:1-1:2", None),
        (None, None),
    ],
)
def test_read_span(value, expected):
    assert read_span(value) == expected


@pytest.mark.parametrize(
    ("comment", "expected"),
    [
        (f"one\ntwo\n{HEADER_LINE}", ("one\ntwo", HEADER_LINE)),
        (HEADER_LINE, (None, HEADER_LINE)),
        ("one\ntwo", ("one\ntwo", None)),
        ("", ("", None)),
        # Only the last line is one.
        (f"{HEADER_LINE}\none", (f"{HEADER_LINE}\none", None)),
        ("one\nsfnx-source: mine", ("one\nsfnx-source: mine", None)),
        (None, (None, None)),
        (1, (None, None)),
    ],
)
def test_split_comment(comment, expected):
    assert split_comment(comment) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (f"one\n{HEADER_LINE}", f"one\n{WHOLE_LINE}", f"one\n{BOTH_LINE}"),
        (HEADER_LINE, WHOLE_LINE, BOTH_LINE),
        ("one", "one", "one"),
        (f"one\n{HEADER_LINE}", "one", f"one\n{HEADER_LINE}"),
        (None, None, None),
    ],
)
def test_shared_comment(first, second, expected):
    assert shared_comment(first, second) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (f"one\n{HEADER_LINE}", f"two\n{WHOLE_LINE}", f"one\ntwo\n{BOTH_LINE}"),
        (f"one\n{WHOLE_LINE}", f"two\n{HEADER_LINE}", f"one\ntwo\n{OTHER_WAY}"),
        (BOTH_LINE, WHOLE_LINE, BOTH_LINE),
        ("one", f"two\n{WHOLE_LINE}", f"one\ntwo\n{WHOLE_LINE}"),
        ("one", "one", "one\none"),
        ("one", None, "one"),
        (None, "two", "two"),
        ("", "", None),
        (None, None, None),
    ],
)
def test_joined_comments(first, second, expected):
    assert joined_comments(first, second) == expected


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        (Origin(FUNCTION), "1:1-11:17"),
        (Origin(FUNCTION, header=True), "1:1-1:68"),
        (Origin(LOOP), "2:5-11:17"),
        (Origin(LOOP, header=True), "2:5-2:25"),
        (Origin(TEST, header=True), "3:9-6:11"),
        # In characters, not bytes.
        (Origin(X), "7:13-7:24"),
        (Origin(starting(7, 34)), "7:26-7:31"),
        (Origin(ELIF), "8:9-11:17"),
        (Origin(ELIF, header=True), "8:9-8:37"),
        (Origin(WHILE), "9:13-9:34"),
        (Origin(WHILE, header=True), "9:13-9:29"),
        # Python gives where each statement ends, and says it may not.
        (Origin(ast.Pass(lineno=2, col_offset=4)), "2:5-2:1"),
        # A header that ends nowhere is the statement.
        (Origin(starting(11, 12), header=True), "11:13-11:17"),
    ],
)
def test_span(origin, expected):
    assert span(WHERE, origin) == expected


@pytest.mark.parametrize(
    ("lines", "first", "expected"),
    [
        (["if y: pass"], 1, (1, 6)),
        (["", "while y :", "    pass"], 2, (2, 10)),
        (["else: x", "for x in y[1:2]: pass"], 2, (2, 17)),
        (["if {'日': 1}: pass"], 1, (1, 13)),
        (["if (", "  y[:]", "): y = {1: 2}  # not: this"], 1, (3, 3)),
        (["if 'a:b': pass"], 1, (1, 10)),
        (["if f'{y:>3}': pass"], 1, (1, 14)),
        (["if (z := y): pass"], 1, (1, 13)),
        (["if (lambda: y)(): pass"], 1, (1, 18)),
        (["if y \\", "  [::2]: pass"], 1, (2, 9)),
        (["if '''a:", ":b''': pass"], 1, (2, 7)),
        (["def f(a={'k': 1}, *b: int) -> y: pass"], 1, (1, 33)),
        (["x = 1"], 1, None),
        ([], 1, None),
        (["if y: pass"], 2, None),
        # What Python cannot read before a colon.
        (["if (y"], 1, None),
        (["if '''y: pass"], 1, None),
    ],
)
def test_colon(lines, first, expected):
    assert colon(lines, first) == expected
