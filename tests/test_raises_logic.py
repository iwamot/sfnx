import ast

import pytest

from sfnx.jsontypes_logic import NUMBER, STRING, Type
from sfnx.locations_logic import Origin
from sfnx.loops_logic import Flow
from sfnx.raises_logic import (
    Handler,
    Raised,
    all_handlers,
    at_catchers,
    catcher_of,
    catcher_to,
    caught_around,
    error_and_message,
    error_held,
    error_output,
    everything_before,
    failing,
    failing_again,
    flows_counted,
    handlers_reached,
    is_known_text,
    nothing_reported,
    raised_again,
    raised_from,
    reraises,
    types_caught,
    without_finally,
)
from tests.tables import TEXT, N, S, X, js, line, lines, node, told, written

type State = dict[str, object]

EVERYTHING = "States.ALL"
CLAUSE = written(ast.ExceptHandler, "try: pass\nexcept E as e: pass")
FLOW = Flow({}, {}, [], {}, set())
FAILS = Handler(CLAUSE, ["OrderFailed"], "e", [FLOW, FLOW])
TIMES_OUT = Handler(CLAUSE, ["States.Timeout", "OrderFailed"], None)
ANYTHING = Handler(CLAUSE, [EVERYTHING], "_e", [FLOW])
OTHER = Handler(CLAUSE, ["Other"], None)
LINE = line("f()")
RAISE = written(ast.Raise, "raise")
SPELLINGS = {"_e": "e_2"}
TRY = written(ast.Try, "try: pass\nexcept A: pass\nexcept B: pass")
CATCHER: State = {"ErrorEquals": [EVERYTHING]}
ERROR = js("$states.errorOutput", defined=True, total=True)


@pytest.mark.parametrize(("handler", "expected"), [(FAILS, ["e"]), (TIMES_OUT, [])])
def test_bound(handler, expected):
    assert handler.bound == expected


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (node("OrderFailed"), ("OrderFailed", None)),
        (node("OrderFailed()"), ("OrderFailed", None)),
        (node("errors.OrderFailed(f'no {x}')"), ("errors.OrderFailed", "f'no {x}'")),
    ],
)
def test_error_and_message(exception, expected):
    assert told(error_and_message(exception)) == expected


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (
            node("OrderFailed('a', 1)"),
            '<string>:1:1: pass one message: raise OrderFailed("...")',
        ),
        (
            node("OrderFailed(message='a')"),
            '<string>:1:1: pass one message: raise OrderFailed("...")',
        ),
    ],
)
def test_error_and_message_refused(exception, expected):
    assert str(error_and_message(exception)) == expected


@pytest.mark.parametrize(
    ("errors", "tries", "expected"),
    [
        (["OrderFailed"], [[FAILS]], True),
        (["OrderFailed"], [[ANYTHING], []], True),
        (["States.Timeout"], [[FAILS], [TIMES_OUT]], True),
        (["States.Timeout"], [[FAILS]], False),
        # What is caught may be any error.
        ([EVERYTHING], [[FAILS]], True),
        ([EVERYTHING], [], False),
    ],
)
def test_caught_around(errors, tries, expected):
    assert caught_around(errors, tries) is expected


@pytest.mark.parametrize(
    ("error", "tries", "expected"),
    [
        # The innermost try, which is the last.
        ("OrderFailed", [[FAILS], [ANYTHING]], ANYTHING),
        ("OrderFailed", [[ANYTHING], [FAILS]], FAILS),
        # Its clauses in order.
        ("OrderFailed", [[TIMES_OUT, FAILS]], TIMES_OUT),
        ("Other", [[ANYTHING], [FAILS]], ANYTHING),
        ("Other", [[FAILS]], None),
        ("Other", [], None),
    ],
)
def test_catcher_of(error, tries, expected):
    assert catcher_of(error, tries) == expected


@pytest.mark.parametrize(
    ("tries", "expected"),
    [
        ([[FAILS], [TIMES_OUT, ANYTHING]], [TIMES_OUT, ANYTHING]),
        ([[ANYTHING], [FAILS, TIMES_OUT]], [FAILS, TIMES_OUT, ANYTHING]),
        ([[FAILS], [TIMES_OUT]], [TIMES_OUT, FAILS]),
        ([], []),
    ],
)
def test_handlers_reached(tries, expected):
    assert handlers_reached(tries) == expected


@pytest.mark.parametrize(
    ("handler", "expected"),
    [
        (ANYTHING, {"ErrorEquals": [EVERYTHING], "Assign": {"e_2": ERROR}}),
        (TIMES_OUT, {"ErrorEquals": ["States.Timeout", "OrderFailed"]}),
    ],
)
def test_catcher_to(handler, expected):
    assert catcher_to(handler, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("clause", "expected"),
    [
        (CLAUSE, ["E"]),
        (
            written(ast.ExceptHandler, "try: pass\nexcept (E, m.F): pass"),
            ["E", "m.F"],
        ),
    ],
)
def test_types_caught(clause, expected):
    assert told(types_caught(clause)) == expected


@pytest.mark.parametrize(
    ("clause", "expected"),
    [
        (
            written(ast.ExceptHandler, "try: pass\nexcept: pass"),
            "<string>:2:1: name what to catch: except Exception",
        )
    ],
)
def test_types_caught_refused(clause, expected):
    assert str(types_caught(clause)) == expected


@pytest.mark.parametrize(
    ("found", "cause", "expected"),
    [
        (Raised(None, [Origin(LINE)]), S, Raised(None, [Origin(LINE)])),
        (None, S, Raised(S, None)),
        (None, None, Raised(None, None)),
    ],
)
def test_raised_from(found, cause, expected):
    assert raised_from(found, cause) == expected


@pytest.mark.parametrize(
    ("cause", "expected"),
    [
        (None, {"Type": "Fail", "Error": "OrderFailed", "Cause": ""}),
        (S, {"Type": "Fail", "Error": "OrderFailed", "Cause": S}),
        (
            N,
            {
                "Type": "Fail",
                "Error": "OrderFailed",
                "Cause": js("$string($n)", "n", type=TEXT, defined=True, total=True),
            },
        ),
    ],
)
def test_failing(cause, expected):
    assert failing("OrderFailed", cause) == expected


@pytest.mark.parametrize(
    ("variable", "expected"),
    [
        (
            "e",
            {"Type": "Fail", "Error": js("$e.Error"), "Cause": js("$e.Cause")},
        )
    ],
)
def test_failing_again(variable, expected):
    assert failing_again(variable) == expected


@pytest.mark.parametrize(
    ("message", "known_text", "expected"),
    [
        (None, False, "{'Error': 'OrderFailed', 'Cause': ''}"),
        (node("s"), True, "{'Error': 'OrderFailed', 'Cause': s}"),
        (node("n"), False, "{'Error': 'OrderFailed', 'Cause': str(n)}"),
    ],
)
def test_error_output(message, known_text, expected):
    assert told(error_output("OrderFailed", message, known_text, RAISE)) == expected


@pytest.mark.parametrize(
    ("tails", "expected"),
    [
        ([(CATCHER, "Next"), (CATCHER, "Next")], True),
        ([(CATCHER, "Next"), ({"Type": "Pass"}, "Next")], False),
        ([], False),
    ],
)
def test_at_catchers(tails, expected):
    assert at_catchers(tails) is expected


@pytest.mark.parametrize(
    ("statements", "expected"),
    [
        (lines("raise"), True),
        (lines("x = 1\nif x:\n    y = 1\nelse:\n    raise"), True),
        (lines("for x in xs:\n    raise"), True),
        (lines("try:\n    raise\nexcept E:\n    pass"), True),
        # That raises again what the clause inside caught.
        (lines("try:\n    f()\nexcept E:\n    raise"), False),
        (lines("raise OrderFailed"), False),
        ([], False),
        (lines("while x:\n    raise"), True),
        (lines("raise e"), False),
        (lines("pass"), False),
    ],
)
def test_reraises(statements, expected):
    assert reraises(statements) is expected


@pytest.mark.parametrize(
    ("tries", "expected"),
    [([[FAILS], [TIMES_OUT, ANYTHING]], [FAILS, TIMES_OUT, ANYTHING]), ([], [])],
)
def test_all_handlers(tries, expected):
    assert all_handlers(tries) == expected


@pytest.mark.parametrize(
    ("tries", "expected"), [([[FAILS], [TIMES_OUT, ANYTHING]], [2, 0, 1]), ([], [])]
)
def test_flows_counted(tries, expected):
    assert flows_counted(tries) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (TRY, "None"),
        (
            written(ast.Try, "try: pass\nfinally:\n    f()"),
            (
                "<string>:3:5: finally is not supported; run the cleanup after the try "
                "and in each except"
            ),
        ),
    ],
)
def test_without_finally(statement, expected):
    assert str(without_finally(statement)) == expected


@pytest.mark.parametrize(
    ("clause", "errors", "expected"),
    [
        (
            TRY.handlers[0],
            [EVERYTHING],
            (
                "<string>:2:1: except Exception catches every error, so the clauses after "
                "it never run; move it last"
            ),
        ),
        (TRY.handlers[0], ["A"], "None"),
        (TRY.handlers[1], [EVERYTHING], "None"),
    ],
)
def test_everything_before(clause, errors, expected):
    assert str(everything_before(TRY, clause, errors)) == expected


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (
            1,
            1,
            (
                "<string>:1:1: nothing in this try reports an error to except; only "
                "task(), parallel(), the maps and a raise it catches do"
            ),
        ),
        (1, 2, "None"),
    ],
)
def test_nothing_reported(before, after, expected):
    assert str(nothing_reported(TRY, before, after)) == expected


@pytest.mark.parametrize(
    ("handling", "tries", "expected"),
    [
        ([ANYTHING, FAILS], [], "e"),
        ([FAILS], [[OTHER]], "e"),
        (
            [FAILS],
            [[ANYTHING]],
            (
                "<string>:1:1: raise ends the execution with a Fail state, which the "
                "except around it does not catch; handle the error in this clause "
                "instead"
            ),
        ),
        ([], [], '<string>:1:1: name the error to raise: raise OrderFailed("...")'),
        (
            [TIMES_OUT],
            [],
            '<string>:1:1: name the error to raise: raise OrderFailed("...")',
        ),
    ],
)
def test_raised_again(handling, tries, expected):
    assert str(raised_again(handling, tries, RAISE)) == expected


@pytest.mark.parametrize(
    ("handling", "tails", "expected"),
    [
        ([ANYTHING, FAILS], [(CATCHER, "Next")], "e"),
        ([TIMES_OUT], [(CATCHER, "Next")], None),
        ([FAILS], [({"Type": "Pass"}, "Next")], None),
        ([], [(CATCHER, "Next")], None),
    ],
)
def test_error_held(handling, tails, expected):
    assert error_held(handling, tails) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (S, True),
        (N, False),
        (X, False),
        (js("$x", type=Type(frozenset({STRING, NUMBER}))), False),
        (None, False),
    ],
)
def test_is_known_text(value, expected):
    assert is_known_text(value) is expected
