import ast

import pytest

from sfnx.module_logic import Constant
from sfnx.names_logic import (
    Outline,
    change_problem,
    claim_problem,
    constants_read,
    definition_problem,
    free_name,
    free_names,
    fresh_name,
    loop_variable_problem,
    names_in_any,
    names_written,
    outline,
    variable_problem,
    with_own_names,
)
from tests.tables import function, node, told, written

AT = node("x")
LONGEST = "v" * 80
TOO_LONG = "v" * 81
OWN = ["own"]
PARAMETERS = ["event"]
FUNCTIONS = ["charge"]
OUTER = ["rate"]
NOTHING: frozenset[str] = frozenset()
NO_FLAGS: dict[str, list[ast.Compare]] = {}
NONE_USED: list[list[str]] = []
RATE = Constant(node("1"), None, {})
COUNTS = function("def f(a, b):\n    n = a\n    if n == 1: m = RATE")


@pytest.mark.parametrize(
    ("read", "expected"),
    [
        (
            Outline(frozenset("abn"), frozenset("ab"), NOTHING, NOTHING, NO_FLAGS),
            {"n"},
        ),
        (
            Outline(frozenset("ab"), frozenset("ab"), NOTHING, NOTHING, NO_FLAGS),
            set(),
        ),
    ],
)
def test_own(read, expected):
    assert read.own == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            COUNTS,
            (
                {"a", "b", "n", "m"},
                {"a", "b"},
                {"n", "m"},
                {"a", "n", "m", "RATE"},
                {"n": ["n == 1"]},
            ),
        ),
        (function("def f(): pass"), (set(), set(), set(), set(), {})),
    ],
)
def test_outline(given, expected):
    assert told(outline(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def f():\n    y = 1\n    global y"),
            (
                "<string>:3:5: global is not supported; return the value and assign it "
                "where the function is called"
            ),
        )
    ],
)
def test_outline_refused(given, expected):
    assert str(outline(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (node("a + b.c(d=[e for e in f])"), {"a", "b", "e", "f"}),
        (node("1"), set()),
    ],
)
def test_names_written(given, expected):
    assert names_written(given) == expected


@pytest.mark.parametrize(
    ("used", "expected"),
    [
        ([], "x"),
        ([["y"]], "x"),
        ([["x"]], "x_2"),
        ([["x", "x_3"], ["x_2"]], "x_4"),
    ],
)
def test_free_name(used, expected):
    assert free_name("x", used) == expected


@pytest.mark.parametrize(
    ("names", "used", "expected"),
    [
        (["y", "x"], [["x"]], {"x": "x_2", "y": "y"}),
        # The new name of one is taken for the others.
        (["x", "x_2"], [["x"]], {"x": "x_2", "x_2": "x_2_2"}),
        ([], [["x"]], {}),
    ],
)
def test_free_names(names, used, expected):
    assert free_names(names, used) == expected


@pytest.mark.parametrize(
    ("kept", "outside", "used", "expected"),
    [
        (
            [],
            {"n", "RATE"},
            [["n_2"]],
            "def f(a, b):\n    n_3 = a\n    if n_3 == 1:\n        m = RATE",
        ),
        (
            ["n"],
            {"n", "a"},
            [],
            "def f(a_2, b):\n    n = a_2\n    if n == 1:\n        m = RATE",
        ),
        (
            ["n"],
            {"n"},
            [],
            "def f(a, b):\n    n = a\n    if n == 1:\n        m = RATE",
        ),
    ],
)
def test_with_own_names(kept, outside, used, expected):
    assert told(with_own_names(COUNTS, kept, outside, used)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def f():\n    nonlocal y"),
            (
                "<string>:2:5: nonlocal is not supported; return the value and assign it "
                "where the function is called"
            ),
        )
    ],
)
def test_with_own_names_refused(given, expected):
    assert str(with_own_names(given, NOTHING, NOTHING, NONE_USED)) == expected


@pytest.mark.parametrize(
    ("name", "spelled", "expected"),
    [
        (LONGEST, LONGEST, "None"),
        ("_" + LONGEST, LONGEST, "None"),
        (
            TOO_LONG,
            TOO_LONG,
            (
                "<string>:1:1: Step Functions variable names are at most 80 characters; "
                "use a shorter name"
            ),
        ),
        (
            "_x",
            TOO_LONG,
            (
                f"<string>:1:1: _x is written {TOO_LONG} in the definition, and Step "
                "Functions variable names are at most 80 characters; use a shorter name"
            ),
        ),
    ],
)
def test_variable_problem(name, spelled, expected):
    assert str(variable_problem(name, spelled, AT)) == expected


@pytest.mark.parametrize(
    ("base", "used", "expected"),
    [
        ("x_index", [["x"]], "x_index"),
        ("x_index", [["x_index"]], "x_index_2"),
        (LONGEST, [], LONGEST),
        (
            LONGEST,
            [[LONGEST]],
            (
                f"<string>:1:1: the definition needs a variable {LONGEST}_2 here, and "
                "Step Functions variable names are at most 80 characters; use a shorter "
                "name"
            ),
        ),
    ],
)
def test_fresh_name(base, used, expected):
    assert str(fresh_name(base, used, AT)) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("x", "None"),
        (
            "charge",
            "<string>:1:1: charge is a function here; give the variable another name",
        ),
        (
            "event",
            (
                "<string>:1:1: event is the execution input; assign the new value to "
                "another name, such as data"
            ),
        ),
        (
            "rate",
            (
                "<string>:1:1: rate is assigned outside this function too, and Step "
                "Functions keeps the variables of a branch apart from the machine's; use "
                "another name here and in args="
            ),
        ),
    ],
)
def test_claim_problem(name, expected):
    found = claim_problem(name, name, AT, FUNCTIONS, PARAMETERS, OUTER)
    assert str(found) == expected


@pytest.mark.parametrize(
    ("spelled", "expected"),
    [
        (
            TOO_LONG,
            (
                f"<string>:1:1: rate is written {TOO_LONG} in the definition, and Step "
                "Functions variable names are at most 80 characters; use a shorter name"
            ),
        )
    ],
)
def test_claim_problem_of_a_long_name(spelled, expected):
    found = claim_problem("rate", spelled, AT, FUNCTIONS, PARAMETERS, OUTER)
    assert str(found) == expected


@pytest.mark.parametrize(
    ("target", "spelled", "expected"),
    [
        (written(ast.Name, "x"), "x", "None"),
        (
            written(ast.Name, "event"),
            "event",
            (
                "<string>:1:1: event is the execution input; name the loop variable "
                "otherwise"
            ),
        ),
        (
            written(ast.Name, "x"),
            TOO_LONG,
            (
                f"<string>:1:1: x is written {TOO_LONG} in the definition, and Step "
                "Functions variable names are at most 80 characters; use a shorter name"
            ),
        ),
    ],
)
def test_loop_variable_problem(target, spelled, expected):
    assert str(loop_variable_problem(target, spelled, PARAMETERS)) == expected


@pytest.mark.parametrize(
    ("held", "expected"),
    [
        (written(ast.Name, "own"), "None"),
        (
            written(ast.Name, "event"),
            (
                "<string>:1:1: event is a parameter here, and its changed copy would not "
                "reach the caller; build the new value in another name and return it"
            ),
        ),
        (
            written(ast.Name, "xs"),
            (
                "<string>:1:1: xs is a variable around this function, which the function "
                "cannot change; return the new value and assign it where the function's "
                "result is read"
            ),
        ),
    ],
)
def test_change_problem(held, expected):
    assert str(change_problem(held, AT, OWN, PARAMETERS)) == expected


@pytest.mark.parametrize(
    ("variables", "before_loops", "expected"),
    [
        (["a"], [["g"], []], "None"),
        (
            ["f"],
            [],
            "<string>:1:1: f is a variable here; give the function another name",
        ),
        (
            [],
            [["g"], ["f"]],
            (
                "<string>:1:1: f is defined before the loop too; give the function in the "
                "loop another name"
            ),
        ),
    ],
)
def test_definition_problem(variables, before_loops, expected):
    assert str(definition_problem(COUNTS, variables, before_loops)) == expected


@pytest.mark.parametrize(
    ("constants", "expected"),
    [({"RATE": RATE, "own": RATE, "event": RATE}, {"RATE": RATE}), ({}, {})],
)
def test_constants_read(constants, expected):
    assert constants_read(constants, OWN, PARAMETERS) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [(["a", "b"], {"b", "c"}, {"a", "b", "c"}), ([], [], set())],
)
def test_names_in_any(first, second, expected):
    assert names_in_any(first, second) == expected
