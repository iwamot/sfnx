import pytest

from sfnx.drafts_logic import Refusal
from sfnx.expressions_logic import WRITTEN
from sfnx.jsontypes_logic import ERROR_OUTPUT
from sfnx.legality_logic import Reject
from sfnx.reading_logic import (
    all_held,
    all_replaced_by,
    any_changes,
    assigned_expressions,
    bound_inside,
    bound_reads,
    by_name,
    changing_marks,
    held_on_every_path,
    items_at,
    keeps_its_value,
    known_boolean,
    known_type,
    makes_state_in,
    markers,
    overlaid,
    past_reading,
    read_around,
    reads_among,
    reads_any,
    reads_once,
    replaced_by,
    starts_over,
    still,
    to_read,
    touches,
    typed_as,
    typed_from,
    variable_of,
    with_error,
    with_long_bound,
    without,
)
from tests.tables import (
    BOOL,
    FAILING,
    MISSING,
    NUM,
    ONE,
    TEXT,
    TWO,
    L,
    M,
    N,
    S,
    X,
    js,
    lines,
    node,
)

NAMES = {"task": "sfnx.task", "wait": "sfnx.wait"}
SPELLINGS = {"_n": "n_2"}
RANDOM = js("$random()", "random", type=NUM, defined=True)
NAME = js("$states.context.State.Name", "states", defined=True)
ERROR = js("$states.errorOutput", type=ERROR_OUTPUT)
HELD = {"n": M, "s": FAILING}
# A value longer than reading a variable twice.
LONG = js("$sum($items.price) * $rate", "sum items rate", WRITTEN, NUM, defined=True)
OWN = ["n"]
PAIR = ["n", "m"]
PARAMETERS = ["event"]
ASSIGNING = lines("n = 1\n_n = 1\nb = 1\nif x: a = 1\nevent = 1\nd = 1")
BEFORE = {"n": N, "u": js("$u")}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (node("[1, task(ARN)['a']]"), True),
        (node("len(xs)"), False),
        (node("task"), False),
    ],
)
def test_makes_state_in(value, expected):
    assert makes_state_in(value, NAMES) is expected


@pytest.mark.parametrize(
    ("name", "kind", "boolean", "expected"),
    [
        ("n", NUM, False, N),
        ("_n", None, False, js("$n_2", "_n", defined=True, total=True)),
        (
            "x",
            BOOL,
            True,
            js("$x", "x", type=BOOL, boolean=True, defined=True, total=True),
        ),
    ],
)
def test_variable_of(name, kind, boolean, expected):
    assert variable_of(name, SPELLINGS, kind, boolean) == expected


@pytest.mark.parametrize(
    ("value", "declared", "expected"),
    [
        (N, TEXT, js("$n", "n", type=TEXT, defined=True, total=True)),
        (N, None, N),
    ],
)
def test_typed_as(value, declared, expected):
    assert typed_as(value, declared) == expected


@pytest.mark.parametrize(
    ("declared", "value", "before", "expected"),
    [
        (TEXT, N, BOOL, TEXT),
        (None, N, BOOL, NUM),
        (None, X, BOOL, BOOL),
        (None, X, None, None),
    ],
)
def test_known_type(declared, value, before, expected):
    assert known_type(declared, value, before) == expected


@pytest.mark.parametrize(
    ("name", "value", "bound", "expected"),
    [
        ("n", node("n"), N, True),
        ("_n", node("_n"), js("$n_2"), True),
        ("n", node("m"), N, False),
        ("n", node("n + 0"), N, False),
        # The parameter of a function, bound to what the call gives it.
        ("n", node("n"), M, False),
        ("n", node("n"), None, False),
    ],
)
def test_keeps_its_value(name, value, bound, expected):
    assert keeps_its_value(name, value, bound, SPELLINGS) is expected


@pytest.mark.parametrize(
    ("value", "expected"), [(js("$n + $s + $z", "z s n"), ["n", "s"]), (X, [])]
)
def test_reads_among(value, expected):
    assert reads_among(value, HELD) == expected


@pytest.mark.parametrize(
    ("values", "expected"), [([N, RANDOM], True), ([N, FAILING], False), ([], False)]
)
def test_any_changes(values, expected):
    assert any_changes(values) is expected


@pytest.mark.parametrize(
    ("values", "reads", "expected"),
    [
        (HELD, ["n", "x"], {"n": M}),
        (HELD, ["x"], None),
        (HELD, [], None),
        ({"n": RANDOM, "s": S}, ["n", "s"], None),
        ({"n": RANDOM, "s": S}, ["s"], {"s": S}),
    ],
)
def test_to_read(values, reads, expected):
    assert to_read(values, reads) == expected


@pytest.mark.parametrize(
    ("reads", "expected"),
    [
        (["n", "s", "n"], {"n": M, "s": FAILING}),
        (["n", "x"], None),
        ([], {}),
    ],
)
def test_all_held(reads, expected):
    assert all_held(HELD, reads) == expected


@pytest.mark.parametrize(
    ("spelled", "expected"),
    [(js("$m + 1", "m"), js("$m + 1", "m")), (js("$m + $n", "m n"), ONE)],
)
def test_past_reading(spelled, expected):
    assert past_reading(spelled, ONE, HELD) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"n": ONE}, True),
        ({"x": js("$s", "s")}, True),
        ({"x": M}, False),
        ({}, False),
    ],
)
def test_touches(values, expected):
    assert touches(values, HELD) is expected


@pytest.mark.parametrize(
    ("local", "expected"), [(True, {"s": FAILING}), (False, {"n": M, "s": FAILING})]
)
def test_bound_inside(local, expected):
    assert bound_inside(HELD, OWN, local) == expected


@pytest.mark.parametrize(
    ("local", "expected"),
    [(True, ({"n": M, "s": FAILING}, {"event"})), (False, ({}, set()))],
)
def test_read_around(local, expected):
    assert read_around(HELD, PARAMETERS, local) == expected


@pytest.mark.parametrize(
    ("bindings", "expected"),
    [
        # n and _n are variables already, a and b expressions.
        (
            {
                "n": N,
                "_n": js("$n_2", "_n", type=NUM, defined=True, total=True),
                "b": M,
                "a": ONE,
                "c": M,
                "event": M,
            },
            [("a", ONE), ("b", M)],
        ),
        ({}, []),
    ],
)
def test_assigned_expressions(bindings, expected):
    found = assigned_expressions(ASSIGNING, bindings, PARAMETERS, SPELLINGS)
    assert list(found.items()) == expected


@pytest.mark.parametrize(
    ("names", "expected"), [(["n", "x"], {"s": FAILING}), ([], {"n": M, "s": FAILING})]
)
def test_without(names, expected):
    assert without(HELD, names) == expected


@pytest.mark.parametrize(
    ("value", "values", "expected"),
    [
        (js("$n + $n"), {"n": LONG}, {"n": LONG}),
        (js("$n_2 + $n_2"), {"_n": LONG}, {"_n": LONG}),
        # Read once, short, and not on every evaluation.
        (js("$n + 1"), {"n": LONG}, {}),
        (js("$n + $n"), {"n": M}, {}),
        (js("$x ? $n + $n : 1"), {"n": LONG}, {}),
        (js("$x"), {"n": LONG}, {}),
        (None, {"n": LONG}, {}),
    ],
)
def test_bound_reads(value, values, expected):
    assert bound_reads(value, values, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("whole", "partly", "bound", "expected"),
    [
        (
            js("$sum($items.price) * $rate + $sum($items.price) * $rate"),
            js("$n_2 + $n_2", "_n"),
            {"_n": LONG},
            js(
                "($n_2 := $sum($items.price) * $rate; $n_2 + $n_2)",
                "sum items rate",
                WRITTEN,
            ),
        ),
        (js("$m + $m"), js("$n_2 + $n_2", "_n"), {"_n": M}, js("$m + $m")),
        (js("$m + $m"), None, {"_n": LONG}, js("$m + $m")),
    ],
)
def test_with_long_bound(whole, partly, bound, expected):
    assert with_long_bound(whole, partly, bound, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("pending", "name", "value", "expected"),
    [
        ({"n": ONE}, "n", TWO, True),
        ({"n": ONE}, "m", TWO, True),
        ({"n": FAILING}, "n", TWO, False),
        ({"n": FAILING, "m": FAILING}, "n", TWO, True),
        ({"_n": FAILING}, "_n", js("$n_2 + 1"), True),
    ],
)
def test_replaced_by(pending, name, value, expected):
    assert replaced_by(pending, name, value, SPELLINGS) is expected


@pytest.mark.parametrize(
    ("pending", "values", "read", "expected"),
    [
        ({"n": ONE}, [TWO, TWO], [TWO, TWO], True),
        ({}, [TWO, TWO], [TWO, TWO], True),
        ({"n": FAILING}, [TWO, TWO], [TWO, TWO], False),
        # n, m = 2, n: m takes the pending value whole.
        ({"n": FAILING}, [TWO, N], [TWO, FAILING], True),
        # n, m = n + 1, 2
        ({"n": FAILING}, [js("$n + 1"), TWO], [TWO, TWO], True),
        ({"n": ONE, "m": FAILING}, [TWO, TWO], [TWO, TWO], False),
    ],
)
def test_all_replaced_by(pending, values, read, expected):
    assert all_replaced_by(pending, PAIR, values, read, SPELLINGS) is expected


@pytest.mark.parametrize(
    ("pending", "name", "expected"),
    [
        ({"n": ONE}, "n", True),
        ({"m": FAILING}, "n", True),
        ({"n": FAILING}, "n", False),
        # Another name that holds it does not count.
        ({"n": FAILING, "m": FAILING}, "n", False),
    ],
)
def test_starts_over(pending, name, expected):
    assert starts_over(pending, name, TWO, SPELLINGS) is expected


@pytest.mark.parametrize(
    ("whole", "expected"),
    [(L, {"n": js("$l[0]", "l"), "m": js("$l[1]", "l")})],
)
def test_items_at(whole, expected):
    assert items_at(whole, PAIR) == expected


@pytest.mark.parametrize(
    ("bindings", "partial", "expected"),
    [(["n", "m"], {"m", "x"}, {"n"}), ([], {"m"}, set())],
)
def test_held_on_every_path(bindings, partial, expected):
    assert held_on_every_path(bindings, partial) == expected


@pytest.mark.parametrize(("values", "expected"), [([ONE, TWO], {"n": ONE, "m": TWO})])
def test_by_name(values, expected):
    assert by_name(PAIR, values) == expected


@pytest.mark.parametrize(
    ("bound", "expected"),
    [
        (js("$x", boolean=True), True),
        # One declared bool may be something else at run time.
        (js("$x", type=BOOL), False),
        (None, False),
    ],
)
def test_known_boolean(bound, expected):
    assert known_boolean(bound) is expected


@pytest.mark.parametrize(
    ("more", "expected"),
    [
        ({"n": ONE, "x": X}, {"n": ONE, "s": FAILING, "x": X}),
        ({}, {"n": M, "s": FAILING}),
    ],
)
def test_overlaid(more, expected):
    assert overlaid(HELD, more) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("e", {"e": ERROR, "n": M, "s": FAILING}),
        # Assigned again, it is the error no more.
        ("n", {"n": M, "s": FAILING}),
    ],
)
def test_with_error(name, expected):
    assert with_error(name, HELD) == expected


@pytest.mark.parametrize(
    ("values", "hands_on", "expected"),
    [
        (
            [N, RANDOM, js("$now()"), js("$states.context.Execution.Name")],
            False,
            True,
        ),
        ([], False, True),
        ([js("$eval($s)")], True, False),
        ([js("$n +")], True, False),
        ([N, NAME], True, Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES)),
        ([js("$states.input")], True, True),
        (
            [N, js("$states.input.a")],
            False,
            Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES),
        ),
        # What a Task gives is read in the Task alone.
        ([js("$states.result")], False, True),
    ],
)
def test_still(values, hands_on, expected):
    assert still(values, hands_on) == expected


@pytest.mark.parametrize(
    ("pending", "expected"),
    [
        (
            {"n": N, "s": MISSING},
            {
                "n": js("$sfnx_pending_0_", type=NUM),
                "s": js("$sfnx_pending_1_"),
            },
        ),
        ({}, {}),
    ],
)
def test_markers(pending, expected):
    assert markers(pending) == expected


MARKED = js("$sfnx_read_0_", "random", type=NUM, defined=True)
MARKS = {"r": MARKED}


@pytest.mark.parametrize(
    ("values", "expected"), [({"n": N, "r": RANDOM}, {"r": MARKED}), ({"n": N}, {})]
)
def test_changing_marks(values, expected):
    assert changing_marks(values) == expected


COUNT_CHANGES = Refusal("read_result", Reject.CHANGES_EVALUATION_COUNT)


@pytest.mark.parametrize(
    ("marked", "expected"),
    [
        (js("$sfnx_read_0_ + 1"), True),
        (js("$n ? $sfnx_read_0_ : 1"), True),
        (js("$sfnx_read_0_ + $sfnx_read_0_"), COUNT_CHANGES),
        (js("$map($xs, function($x) { $x + $sfnx_read_0_ })"), COUNT_CHANGES),
        (js("$n"), True),
    ],
)
def test_reads_once(marked, expected):
    assert reads_once(marked, MARKS) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (
            {"n": S, "x": S},
            {"n": js("$s", "s", type=NUM, defined=True, total=True), "x": S},
        ),
        ({"u": S}, {"u": js("$s", "s", defined=True, total=True)}),
    ],
)
def test_typed_from(values, expected):
    assert typed_from(values, BEFORE) == expected


@pytest.mark.parametrize(
    ("argument", "expected"),
    [(node("f(n)[0]"), True), (node("'n' + m"), False), (node("x.n"), False)],
)
def test_reads_any(argument, expected):
    assert reads_any(argument, OWN) is expected
