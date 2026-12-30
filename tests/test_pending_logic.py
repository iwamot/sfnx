import pytest

from sfnx.locations_logic import Origin
from sfnx.pending_logic import (
    Pending,
    always_the_same,
    ending,
    gives_way,
    kept,
    parameters_pending,
    pending_pass,
    replaceable,
    right_after,
    spelled_values,
    succeeding,
    with_value,
)
from tests.tables import FAILING, MISSING, ONE, TWO, M, N, S, function, js, line

RESULT = js("$states.result", "states", defined=True, total=True)
ERROR = js("$states.errorOutput", "states", defined=True, total=True)
RANDOM = js("$random()", "random", defined=True)
ASSIGNS = line("a = 1")
OTHER = line("b = 2")
STEP = Origin(OTHER, "loop step")
ORIGIN = Origin(ASSIGNS)
WAITING = Pending({"a": ONE}, "a", ASSIGNS, (ORIGIN,), ("one",))
NAMED = Pending(
    {"a": ONE}, "a", ASSIGNS, (ORIGIN,), (), ("Start", ASSIGNS), frozenset({"a"})
)
STEPS = [STEP]
SPELLINGS = {"_a": "a_2"}
TASK: dict[str, object] = {"Type": "Task"}
RULE: dict[str, object] = {}
FIRST = function("def f(a, b): pass")


@pytest.mark.parametrize(("pending", "expected"), [(Pending(), False), (WAITING, True)])
def test_pending_is_there(pending, expected):
    assert bool(pending) is expected


@pytest.mark.parametrize(
    ("pending", "expected"), [(Pending(), False), (WAITING, True), (NAMED, False)]
)
def test_movable(pending, expected):
    assert pending.movable is expected


@pytest.mark.parametrize(
    ("pending", "expected"),
    [
        (WAITING, {"a": ONE}),
        (Pending({"a": N}, caught={"a": ERROR}), {"a": ERROR}),
        # The catchers cannot take them all.
        (Pending({"a": N, "b": M}, caught={"a": ERROR}), {"a": N, "b": M}),
    ],
)
def test_there(pending, expected):
    assert pending.there == expected


@pytest.mark.parametrize(
    ("pending", "expected"),
    [
        (WAITING, "a"),
        (Pending({"i": ONE}, "i", OTHER, (STEP,)), "next"),
        (Pending({"i": ONE, "a": ONE}, "a", ASSIGNS, (ORIGIN, STEP)), "a"),
        (Pending(), "next"),
    ],
)
def test_base(pending, expected):
    assert pending.base == expected


@pytest.mark.parametrize(
    ("pending", "remark", "expected"),
    [
        (WAITING, "two", "one\ntwo"),
        (WAITING, None, "one"),
        (Pending(), None, None),
    ],
)
def test_comment_before(pending, remark, expected):
    assert pending.comment_before(remark) == expected


@pytest.mark.parametrize(("pending", "expected"), [(WAITING, [ORIGIN, STEP])])
def test_origins_before(pending, expected):
    assert pending.origins_before(STEPS) == expected


@pytest.mark.parametrize(
    ("pending", "remark", "expected"),
    [
        (
            WAITING,
            "two",
            Pending({"a": ONE}, "a", ASSIGNS, (ORIGIN,), ("one", "two")),
        ),
        (WAITING, None, WAITING),
    ],
)
def test_remarked(pending, remark, expected):
    assert pending.remarked(remark) == expected


@pytest.mark.parametrize(
    ("pending", "name", "statement", "folded", "caught", "expected"),
    [
        (
            Pending(),
            "a",
            ASSIGNS,
            RESULT,
            ERROR,
            Pending(
                {"a": TWO},
                "a",
                ASSIGNS,
                (STEP,),
                folded={"a": RESULT},
                caught={"a": ERROR},
            ),
        ),
        (
            WAITING,
            "b",
            None,
            None,
            None,
            Pending({"a": ONE, "b": TWO}, "a", ASSIGNS, (ORIGIN, STEP), ("one",)),
        ),
        # Assigned again, it is evaluated last, and can go nowhere else.
        (
            Pending(
                {"a": ONE, "b": N},
                "a",
                ASSIGNS,
                (ORIGIN,),
                folded={"a": ONE, "b": N},
                caught={"a": ONE},
            ),
            "a",
            None,
            None,
            None,
            Pending({"b": N, "a": TWO}, "a", ASSIGNS, (ORIGIN, STEP), folded={"b": N}),
        ),
        # The statement a comment names assigns this one too, or not.
        (
            NAMED,
            "b",
            ASSIGNS,
            None,
            None,
            Pending(
                {"a": ONE, "b": TWO},
                "a",
                ASSIGNS,
                (ORIGIN, STEP),
                (),
                ("Start", ASSIGNS),
                frozenset({"a", "b"}),
            ),
        ),
        (
            NAMED,
            "b",
            OTHER,
            None,
            None,
            Pending(
                {"a": ONE, "b": TWO},
                "a",
                ASSIGNS,
                (ORIGIN, STEP),
                (),
                ("Start", ASSIGNS),
                frozenset({"a"}),
            ),
        ),
    ],
)
def test_adding(pending, name, statement, folded, caught, expected):
    added = pending.adding(name, TWO, ASSIGNS, STEP, statement, folded, caught)
    assert added == expected


@pytest.mark.parametrize(
    ("reads", "expected"),
    [
        (
            {"a": N, "b": M},
            Pending(
                {"a": N, "b": M},
                "a",
                FIRST,
                (Origin(FIRST, "parameters", header=True),),
            ),
        ),
        (
            {},
            Pending({}, None, FIRST, (Origin(FIRST, "parameters", header=True),)),
        ),
    ],
)
def test_parameters_pending(reads, expected):
    assert parameters_pending(reads, FIRST) == expected


@pytest.mark.parametrize(
    ("values", "given", "expected"),
    [
        ({"a": ONE, "b": N}, TWO, [("b", N), ("a", TWO)]),
        ({"b": N}, TWO, [("b", N), ("a", TWO)]),
        ({"a": ONE, "b": N}, None, [("b", N)]),
    ],
)
def test_with_value(values, given, expected):
    assert list(with_value(values, "a", given).items()) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(RESULT, {"End": True}), (N, {"Output": N, "End": True})],
)
def test_ending(value, expected):
    assert ending(value) == expected


@pytest.mark.parametrize(("value", "expected"), [(N, {"Type": "Succeed", "Output": N})])
def test_succeeding(value, expected):
    assert succeeding(value) == expected


@pytest.mark.parametrize(
    ("pending", "expected"),
    [
        (
            Pending({"_a": ONE, "b": N}, "_a", ASSIGNS, (), ("one", "two")),
            {"Type": "Pass", "Comment": "one\ntwo", "Assign": {"a_2": ONE, "b": N}},
        ),
        (
            Pending(
                {"b": N, "_a": ONE, "c": N},
                named=("Start", ASSIGNS),
                own=frozenset({"b", "_a"}),
            ),
            {
                "Type": "Pass",
                "Assign": {"b": N, "a_2": ONE, "c": N},
                "sfnx.named_assigns": ["a_2", "b"],
            },
        ),
    ],
)
def test_pending_pass(pending, expected):
    assert pending_pass(pending, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("values", "expected"), [({"_a": ONE, "b": N}, {"a_2": ONE, "b": N}), ({}, {})]
)
def test_spelled_values(values, expected):
    assert spelled_values(values, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(N, True), (ONE, True), (MISSING, False), (FAILING, False), (RANDOM, False)],
)
def test_always_the_same(value, expected):
    assert always_the_same(value) is expected


@pytest.mark.parametrize(
    ("tails", "expected"),
    [
        ([(TASK, "Next")], True),
        ([(TASK, "Next"), (RULE, "Next")], False),
        ([(RULE, "Next")], False),
        # Another state that is written the same.
        ([({"Type": "Task"}, "Next")], False),
        ([(TASK, "Default")], False),
        ([], False),
    ],
)
def test_right_after(tails, expected):
    assert right_after(TASK, tails) is expected


# $number($s) fails where s is no number; the new value reads $a.
@pytest.mark.parametrize(
    ("first", "value", "expected"),
    [
        (ONE, TWO, True),
        (ONE, N, True),
        (FAILING, js("$a + 1"), True),
        (FAILING, js("$a > 1 ? 2 : $a"), True),
        (FAILING, js("$n > 1 ? $a : 2"), False),
        (FAILING, TWO, False),
        (MISSING, js("$a + 1"), False),
        (RANDOM, js("$a + 1"), False),
    ],
)
def test_replaceable(first, value, expected):
    assert replaceable(first, value, "a") is expected


@pytest.mark.parametrize(
    ("first", "value", "others", "expected"),
    [
        (ONE, TWO, [], True),
        (FAILING, TWO, [S], False),
        (FAILING, TWO, [S, FAILING], True),
        (MISSING, TWO, [MISSING], True),
        (js("$random()", defined=True, total=True), TWO, [], False),
        (FAILING, js("$a + 1", "a"), [], True),
        (FAILING, js("$t ? $a : 1", "t a"), [], False),
        (MISSING, js("$a + 1", "a"), [], False),
        (ONE, js("$a + 1", "a"), [], True),
    ],
)
def test_gives_way(first, value, others, expected):
    assert gives_way(first, value, "a", others) is expected


@pytest.mark.parametrize(
    ("first", "others", "expected"),
    [
        (FAILING, [N, FAILING], True),
        (FAILING, [js("$number($s) + 1")], False),
        (FAILING, [], False),
        # Evaluated once where the two assignments read it apart.
        (RANDOM, [RANDOM], False),
    ],
)
def test_kept(first, others, expected):
    assert kept(first, others) is expected
