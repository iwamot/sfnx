import ast

import pytest

from sfnx.inlining_logic import (
    Expansion,
    Inlined,
    Passed,
    adds_states,
    expansion_of,
    given_back,
    inlined,
    loops_around,
    names_inside,
    names_running,
    nothing_at,
    renaming_of,
    returning_nothing,
    returns_only,
    value_returned,
    written_arguments,
)
from sfnx.loops_logic import Flow
from tests.tables import called, dumped, function, line, node, told, written

NAMES = {"task": "sfnx.task", "wait": "sfnx.wait"}
DOUBLES = function("def doubles(x, by=2):\n    return x * by")
SENDS = function("def sends(x):\n    y = task(ARN, x)\n    return y")
FUNCTIONS = {"doubles": DOUBLES, "sends": SENDS}
FLOW = Flow({}, {}, [], {}, set())
CALL = called("sends(1)")
LOCALS = frozenset({"x_2", "y"})
GIVEN = frozenset({"x_2"})
ASSIGNS = written(ast.Assign, "\ny = sends(1)['a']")
INNER = written(ast.Call, "sends(1)")
ALONE = written(ast.Expr, "sends(1)")
PART = ast.Assign([node("y")], ast.Subscript(INNER, node("'a'"), ast.Load()))
KEYED = ast.Expr(ast.Subscript(INNER, node("'a'"), ast.Load()))
RETURNS = written(ast.Return, "def f():\n    return sends(1)")
FRAME = Expansion(
    "sends", ASSIGNS, written(ast.Call, "sends(1)"), 2, LOCALS, GIVEN, [FLOW]
)
OUTER = Expansion("outer", RETURNS, CALL, 1, frozenset({"z"}), frozenset(), [])
JOINED = Expansion("sends", ALONE, CALL, 0, LOCALS, GIVEN, [FLOW, FLOW])


@pytest.mark.parametrize(
    ("frame", "expected"), [(OUTER, False), (FRAME, False), (JOINED, True)]
)
def test_joins(frame, expected):
    assert frame.joins is expected


@pytest.mark.parametrize(
    ("frame", "expected"), [(FRAME, True), (JOINED, True), (OUTER, False)]
)
def test_goes_on(frame, expected):
    assert frame.goes_on is expected


@pytest.mark.parametrize(
    ("given", "arguments", "renaming", "expected"),
    [
        (
            SENDS,
            {"x": node("n + 1")},
            {"x": "x_2", "y": "y"},
            (
                ["y = task(ARN, x_2)", "return y"],
                {"x_2", "y"},
                {"y"},
                [("x_2", "n + 1", "x", True)],
            ),
        ),
        # A parameter the body only assigns, and one the call gives nothing.
        (
            function("def f(a, b, c):\n    a = 1\n    return c"),
            {"a": node("1"), "c": node("2")},
            {"a": "a", "b": "b", "c": "c"},
            (
                ["a = 1", "return c"],
                {"a", "b", "c"},
                {"a"},
                [("a", "1", "a", False), ("c", "2", "c", True)],
            ),
        ),
    ],
)
def test_inlined(given, arguments, renaming, expected):
    assert told(inlined(given, arguments, renaming)) == expected


OWN = ["n"]
PARAMETERS = ["event"]
BODY = Inlined(
    [], LOCALS, frozenset({"y"}), [Passed("x_2", node("1"), ast.arg("x"), True)]
)


@pytest.mark.parametrize(
    ("statement", "expected"),
    [(ASSIGNS, Expansion("sends", ASSIGNS, CALL, 2, LOCALS, GIVEN, []))],
)
def test_expansion_of(statement, expected):
    assert expansion_of(SENDS, statement, CALL, 2, BODY) == expected


@pytest.mark.parametrize(
    ("names", "assigned", "expanded", "frames", "used", "expected"),
    [
        (["x"], set(), set(), [], [], {"x": "x"}),
        (["x"], {"x"}, set(), [], [], {"x": "x_2"}),
        # What only an earlier call of a function assigned.
        (["x"], {"x"}, {"x"}, [], [], {"x": "x"}),
        (["y"], set(), set(), [FRAME], [], {"y": "y_2"}),
        (["x"], set(), set(), [], [["x"], ["x_2"]], {"x": "x_3"}),
    ],
)
def test_renaming_of(names, assigned, expanded, frames, used, expected):
    assert renaming_of(names, assigned, expanded, frames, used) == expected


@pytest.mark.parametrize(
    ("frames", "expected"), [([OUTER, FRAME], ["outer", "sends"]), ([], [])]
)
def test_names_running(frames, expected):
    assert names_running(frames) == expected


@pytest.mark.parametrize(
    ("frames", "expected"),
    [([OUTER, FRAME], (LOCALS, GIVEN)), ([], (["n"], ["event"]))],
)
def test_names_inside(frames, expected):
    assert names_inside(frames, OWN, PARAMETERS) == expected


@pytest.mark.parametrize(("frames", "expected"), [([OUTER, FRAME], 2), ([], 0)])
def test_loops_around(frames, expected):
    assert loops_around(frames) == expected


@pytest.mark.parametrize(("given", "expected"), [(DOUBLES, "x * by")])
def test_value_returned(given, expected):
    assert told(value_returned(given, CALL)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            SENDS,
            (
                "<string>:1:1: sends() runs its body here, as states; call it on its own "
                "line, assign its result or return it: result = sends(...). A function "
                "whose body is one return of a value is called inside an expression"
            ),
        )
    ],
)
def test_value_returned_refused(given, expected):
    assert str(value_returned(given, CALL)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (node("task(ARN)"), True),
        (node("doubles(1)"), True),
        (node("len(xs)"), False),
        # It adds a state and has no value.
        (node("wait(1)"), False),
        (node("m.doubles(1)"), False),
        (node("doubles"), False),
    ],
)
def test_adds_states(given, expected):
    assert adds_states(given, NAMES, FUNCTIONS) is expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("doubles(1)"), True),
        (called("sends(1)"), False),
        (called("len(xs)"), False),
        (called("m.doubles(1)"), False),
    ],
)
def test_returns_only(call, expected):
    assert returns_only(call, FUNCTIONS) is expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("doubles(n + 1)"), {"x": "n + 1", "by": "2"}),
        (
            called("doubles(doubles(1), by=len(xs))"),
            {"x": "doubles(1)", "by": "len(xs)"},
        ),
    ],
)
def test_written_arguments(call, expected):
    assert told(written_arguments(DOUBLES, call, NAMES, FUNCTIONS)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("doubles()"), "<string>:1:1: doubles() needs x"),
        (
            called("doubles(1 + sends(1))"),
            (
                "<string>:1:13: doubles() takes values; call sends() on a line of its own "
                "first and pass its result"
            ),
        ),
        (
            called("doubles(1, by=[task(ARN)])"),
            (
                "<string>:1:16: doubles() takes values; call task() on a line of its own "
                "first and pass its result"
            ),
        ),
    ],
)
def test_written_arguments_refused(call, expected):
    assert str(written_arguments(DOUBLES, call, NAMES, FUNCTIONS)) == expected


def framed(statement: ast.stmt, call: ast.expr) -> Expansion:
    """A call of sends() that a statement makes, as its body is compiled."""
    assert isinstance(call, ast.Call)
    return Expansion("sends", statement, call, 0, LOCALS, GIVEN)


RETURNED = next(each for each in ast.walk(RETURNS) if isinstance(each, ast.Call))
WHOLE = written(ast.Assign, "y = sends(1)")


@pytest.mark.parametrize(
    ("frame", "returned", "expected"),
    [
        (framed(WHOLE, WHOLE.value), written(ast.Return, "return n + 1"), "y = n + 1"),
        (framed(WHOLE, WHOLE.value), written(ast.Return, "return "), "y = None"),
        (framed(PART, INNER), written(ast.Return, "return n"), "y = n['a']"),
        (framed(KEYED, INNER), written(ast.Return, "return task(ARN)"), "task(ARN)"),
        (framed(KEYED, INNER), written(ast.Return, "return doubles(1)"), "doubles(1)"),
        (framed(KEYED, INNER), written(ast.Return, "return wait(5)"), "wait(5)"),
        # A value on a line of its own does nothing.
        (framed(KEYED, INNER), written(ast.Return, "return n"), None),
        (framed(KEYED, INNER), written(ast.Return, "return "), None),
        (framed(RETURNS, RETURNED), written(ast.Return, "return n"), "return n"),
    ],
)
def test_given_back(frame, returned, expected):
    assert told(given_back(frame, returned, NAMES, FUNCTIONS)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            line("\nx"),
            (
                "Constant(value=None, lineno=2, col_offset=0, end_lineno=2, "
                "end_col_offset=1)"
            ),
        )
    ],
)
def test_nothing_at(given, expected):
    assert dumped(nothing_at(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            line("\nx"),
            "Return(lineno=2, col_offset=0, end_lineno=2, end_col_offset=1)",
        )
    ],
)
def test_returning_nothing(given, expected):
    assert dumped(returning_nothing(given)) == expected
