from dataclasses import replace

import pytest

from sfnx.checking_logic import (
    after,
    assigned_numbers,
    assigning_numbered,
    by_name,
    caught_ways,
    expressions_of,
    expressions_within,
    judged_reads,
    may_fail,
    miscaught,
    misread,
    note_reads,
    numbered,
    reaching,
    reaching_both,
    reaching_of,
    read_at,
    state_at_entry,
    unnoted,
    wrong_reads,
)
from tests.tables import FAILING, MISSING, ONE, READING, TWO, M, N, S, js

type State = dict[str, object]

DONE: State = {"Type": "Succeed"}
READS_N: State = {"Type": "Succeed", "Output": N}
CATCHER: State = {"ErrorEquals": ["States.ALL"], "Next": "c"}
CALL_ONLY: State = {"ErrorEquals": ["States.TaskFailed"], "Next": "c"}
# Assignments as they are numbered, on no catcher's way.
FIRST = replace(ONE, defines=1)
SECOND = replace(TWO, defines=2)
THIRD = replace(ONE, defines=3)
# $n where the assignment 1, or 2, may give it its value.
N_OF_1 = replace(N, reads=frozenset({("n", 1)}))
N_OF_0 = replace(N, reads=frozenset({("n", 0)}))


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        # The catcher itself, and what follows it.
        (
            {
                "a": {"Type": "Task", "Catch": [CATCHER], "Next": "b"},
                "b": DONE,
                "c": {"Type": "Pass", "Next": "d"},
                "d": {"Type": "Pass", "End": True},
            },
            {("a", 1): {("a", 0)}, ("c", 0): {("a", 0)}, ("d", 0): {("a", 0)}},
        ),
        # A second catcher, and one with a catcher of its own after the first.
        (
            {
                "a": {
                    "Type": "Task",
                    "Catch": [CATCHER, {"ErrorEquals": ["E"], "Next": "b"}],
                    "End": True,
                },
                "b": {"Type": "Wait", "End": True},
                "c": {
                    "Type": "Task",
                    "Catch": [{"ErrorEquals": ["E"], "Next": "b"}],
                    "End": True,
                },
            },
            {
                ("a", 1): {("a", 0)},
                ("a", 2): {("a", 1)},
                ("b", 0): {("a", 0), ("a", 1), ("c", 0)},
                ("c", 0): {("a", 0)},
                ("c", 1): {("a", 0), ("c", 0)},
            },
        ),
        # The rules of a Choice are parts of their own.
        (
            {
                "a": {"Type": "Task", "Catch": [CATCHER], "End": True},
                "c": {"Type": "Choice", "Choices": [{"Next": "b"}], "Default": "b"},
                "b": DONE,
            },
            {("a", 1): {("a", 0)}, ("c", 0): {("a", 0)}, ("c", 1): {("a", 0)}},
        ),
        ({"a": {"Type": "Task", "Catch": [{}]}}, {("a", 1): {("a", 0)}}),
        ({"a": DONE}, {}),
    ],
)
def test_caught_ways(states, expected):
    assert caught_ways(states) == expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        # A catcher before its state, and the states in their order.
        (
            {
                "a": {
                    "Type": "Task",
                    "Assign": {"n": ONE, "m": TWO},
                    "Catch": [{**CATCHER, "Assign": {"n": TWO}}],
                    "End": True,
                },
                "c": {"Type": "Pass", "Assign": {"n": ONE}, "End": True},
            },
            {
                "a": {
                    "Type": "Task",
                    "Assign": {
                        "n": replace(ONE, defines=2),
                        "m": replace(TWO, defines=3),
                    },
                    "Catch": [
                        {
                            **CATCHER,
                            "Assign": {
                                "n": replace(
                                    TWO, defines=1, excepts=frozenset({("a", 0)})
                                )
                            },
                        }
                    ],
                    "End": True,
                },
                "c": {
                    "Type": "Pass",
                    "Assign": {
                        "n": replace(ONE, defines=4, excepts=frozenset({("a", 0)}))
                    },
                    "End": True,
                },
            },
        ),
        ({"a": DONE}, {"a": DONE}),
        ({}, {}),
    ],
)
def test_numbered(states, expected):
    assert numbered(states) == expected


@pytest.mark.parametrize(
    ("part", "excepts", "expected"),
    [
        (
            {"Assign": {"n": ONE, "m": TWO}, "Next": "b"},
            {("a", 0)},
            {
                "Assign": {
                    "n": replace(ONE, defines=7, excepts=frozenset({("a", 0)})),
                    "m": replace(TWO, defines=8, excepts=frozenset({("a", 0)})),
                },
                "Next": "b",
            },
        ),
        # A value written out becomes an expression.
        ({"Assign": {"n": 1}}, set(), {"Assign": {"n": replace(ONE, defines=7)}}),
        # One that is no one expression stays, and takes no number.
        (
            {"Assign": {"n": ["{% $n %}"], "m": ONE}},
            set(),
            {"Assign": {"n": ["{% $n %}"], "m": replace(ONE, defines=7)}},
        ),
        ({"Next": "b"}, {("a", 0)}, {"Next": "b"}),
    ],
)
def test_assigning_numbered(part, excepts, expected):
    assert assigning_numbered(part, 7, excepts) == expected


AT = {"n": frozenset({1, 2}), "m": frozenset({3}), "x": frozenset({-1})}
SEEN = frozenset({frozenset({("n", 1), ("n", 2), ("m", 3), ("x", -1)})})
NOTED = replace(N, reads=frozenset({("n", 1), ("n", 2)}), fails=SEEN)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {"Type": "Pass", "Comment": N, "Assign": {"Comment": N}, "Output": [N, 1]},
            {
                "Type": "Pass",
                "Comment": N,
                "Assign": {"Comment": NOTED},
                "Output": [NOTED, 1],
            },
        ),
        # A branch has variables of its own.
        ({"Branches": [N], "ItemProcessor": N}, {"Branches": [N], "ItemProcessor": N}),
    ],
)
def test_state_at_entry(state, expected):
    assert state_at_entry(state, AT) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (N, NOTED),
        # One the scope does not assign.
        (S, replace(S, reads=frozenset({("s", 0)}), fails=SEEN)),
        # Those an object or an array holds inside an expression.
        (
            replace(READING, template=[N]),
            replace(READING, template=[NOTED], reads=NOTED.reads, fails=SEEN),
        ),
        ({"Branches": [N], "a": "{% $n %}"}, {"Branches": [NOTED], "a": "{% $n %}"}),
        (None, None),
    ],
)
def test_read_at(node, expected):
    assert read_at(node, AT) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Pass", "Assign": {"n": FIRST}, "Next": "b"},
                    "b": {"Type": "Pass", "Assign": {"m": SECOND}, "Next": "c"},
                    "c": DONE,
                    "gone": DONE,
                },
            },
            {
                "a": {},
                "b": {"n": frozenset({1})},
                "c": {"n": frozenset({1}), "m": frozenset({2})},
            },
        ),
        # Two ways join: by the rule n is what it was where the machine starts.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Choice",
                        "Choices": [{"Condition": N, "Next": "b"}],
                        "Assign": {"n": FIRST},
                        "Default": "b",
                    },
                    "b": DONE,
                },
            },
            {"a": {}, "b": {"n": frozenset({0, 1})}},
        ),
        # Around a loop.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Pass", "Assign": {"n": FIRST}, "Next": "b"},
                    "b": {"Type": "Wait", "Assign": {"n": SECOND}, "Next": "b"},
                },
            },
            {"a": {}, "b": {"n": frozenset({1, 2})}},
        ),
        # Nothing the state assigns is assigned on a catcher's way.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Task",
                        "Assign": {"n": FIRST},
                        "Catch": [{**CATCHER, "Assign": {"m": SECOND}}],
                        "End": True,
                    },
                    "c": DONE,
                },
            },
            {"a": {}, "c": {"m": frozenset({2})}},
        ),
        # A value without its number.
        (
            {
                "StartAt": "a",
                "States": {"a": {"Type": "Pass", "Assign": {"n": 1}, "Next": "b"}},
            },
            {"a": {}, "b": {"n": frozenset({-1})}},
        ),
    ],
)
def test_reaching(definition, expected):
    assert reaching(definition) == expected


@pytest.mark.parametrize(
    ("holder", "expected"),
    [
        (
            {"Assign": {"n": FIRST, "m": ONE, "s": "x"}},
            {"n": frozenset({1}), "m": frozenset({-1}), "s": frozenset({-1})},
        ),
        ({"Next": "a"}, {}),
    ],
)
def test_assigned_numbers(holder, expected):
    assert assigned_numbers(holder) == expected


@pytest.mark.parametrize(
    ("before", "out", "expected"),
    [
        (None, {"n": frozenset({1})}, {"n": frozenset({1})}),
        (
            {"n": frozenset({1}), "m": frozenset({3})},
            {"n": frozenset({2}), "s": frozenset({4})},
            {"n": frozenset({1, 2}), "m": frozenset({0, 3}), "s": frozenset({0, 4})},
        ),
        ({}, {}, {}),
    ],
)
def test_reaching_both(before, out, expected):
    assert reaching_both(before, out) == expected


@pytest.mark.parametrize(
    ("name", "expected"), [("n", frozenset({1, 2})), ("s", frozenset({0}))]
)
def test_reaching_of(name, expected):
    assert reaching_of(AT, name) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {"Comment": S, "Assign": {"Comment": N, "ItemProcessor": M}, "Output": [S]},
            [N, M, S],
        ),
        ({"Branches": [N], "ItemProcessor": {"States": N}, "Items": M}, [M]),
        (DONE, []),
    ],
)
def test_expressions_of(state, expected):
    assert expressions_of(state) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        ({"Comment": N, "a": [M, "{% $n %}"]}, [N, M]),
        # Those an object or an array holds before itself.
        (
            replace(READING, template=[N, {"a": M}]),
            [N, M, replace(READING, template=[N, {"a": M}])],
        ),
        (1, []),
    ],
)
def test_expressions_within(node, expected):
    assert expressions_within(node) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        # The Output reads the first assignment, and is noted to.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Pass", "Assign": {"n": FIRST}, "Next": "b"},
                    "b": {"Type": "Succeed", "Output": N_OF_1},
                },
            },
            [],
        ),
        # Another assignment came between.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Pass", "Assign": {"n": FIRST}, "Next": "b"},
                    "b": {"Type": "Wait", "Assign": {"n": SECOND}, "Next": "c"},
                    "c": {"Type": "Succeed", "Output": N_OF_1},
                },
            },
            ["c: $n reads n of [2]"],
        ),
        # The assignment went.
        (
            {
                "StartAt": "b",
                "States": {"b": {"Type": "Succeed", "Output": N_OF_1}},
            },
            ["b: $n reads n of [0]"],
        ),
        # A failure after n was assigned, whose clause reads n.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Task",
                        "Assign": {
                            "n": FIRST,
                            "m": replace(
                                FAILING, fails=frozenset({frozenset({("n", 1)})})
                            ),
                        },
                        "Catch": [CATCHER],
                        "End": True,
                    },
                    "c": READS_N,
                },
            },
            ["a: the except clause reads n of [0] where $number($s) fails"],
        ),
        # Nothing leads to the state.
        ({"StartAt": "a", "States": {"a": DONE, "b": READS_N}}, []),
    ],
)
def test_misread(definition, expected):
    assert misread(definition) == expected


@pytest.mark.parametrize(
    ("value", "at", "expected"),
    [
        (N_OF_1, {"n": frozenset({1})}, []),
        (N_OF_1, {"n": frozenset({1, 3, 2})}, ["$n reads n of [2, 3]"]),
        (N_OF_1, {}, ["$n reads n of [0]"]),
        (N_OF_0, {}, []),
        (N_OF_1, {"n": frozenset({-1})}, []),
        # A pass wrote it, without its note.
        (N, {"n": frozenset({1})}, []),
        (
            replace(js("$n + $m", "n m"), reads=frozenset({("n", 1), ("m", 3)})),
            {"n": frozenset({2}), "m": frozenset({3})},
            ["$n + $m reads n of [2]"],
        ),
    ],
)
def test_wrong_reads(value, at, expected):
    assert wrong_reads(value, at) == expected


@pytest.mark.parametrize(
    ("pairs", "expected"),
    [
        ([("n", 1), ("m", 3), ("n", 2)], {"n": {1, 2}, "m": {3}}),
        (frozenset[tuple[str, int]](), {}),
    ],
)
def test_by_name(pairs, expected):
    assert by_name(pairs) == expected


@pytest.mark.parametrize(
    ("name", "numbers", "expected"),
    [
        ("n", {1}, [2]),
        ("n", set(), [1, 2]),
        ("n", {1, 2, 5}, []),
        ("s", {1}, [0]),
        ("s", {0}, []),
        # One a pass wrote without its number.
        ("x", {1}, []),
    ],
)
def test_unnoted(name, numbers, expected):
    assert unnoted(AT, name, numbers) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (replace(ONE, excepts=frozenset({("a", 0)})), True),
        (replace(ONE, excepts=frozenset({("a", 1), ("b", 0)})), False),
        (ONE, False),
    ],
)
def test_after(value, expected):
    assert after(value, ("a", 0)) is expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [([N, FAILING, MISSING, "{% $n %}", None], [FAILING, MISSING]), ([], [])],
)
def test_may_fail(values, expected):
    assert may_fail(values) == expected


# Fails where n holds the assignment 1.
FAILS = replace(FAILING, fails=frozenset({frozenset({("n", 1)})}))
LIVE = {"c": {"n"}}


@pytest.mark.parametrize(
    ("state", "at", "expected"),
    [
        (
            {"Type": "Task", "Assign": {"m": FAILS}, "Catch": [CATCHER]},
            {"n": frozenset({1})},
            [],
        ),
        (
            {"Type": "Task", "Output": FAILS, "Catch": [CATCHER]},
            {"n": frozenset({2})},
            ["a: the except clause reads n of [2] where $number($s) fails"],
        ),
        # The catcher assigns what Python's statement before the failure did.
        (
            {
                "Type": "Task",
                "Assign": {"m": FAILS},
                "Catch": [{**CATCHER, "Assign": {"n": FIRST}}],
            },
            {"n": frozenset({2})},
            [],
        ),
        # Python's except clause assigns it itself.
        (
            {
                "Type": "Task",
                "Assign": {"m": FAILS},
                "Catch": [
                    {
                        **CATCHER,
                        "Assign": {"n": replace(THIRD, excepts=frozenset({("a", 0)}))},
                    }
                ],
            },
            {"n": frozenset({2})},
            [],
        ),
        # Neither a catcher of the call's errors nor a value that cannot fail.
        (
            {"Type": "Task", "Assign": {"m": FAILS}, "Catch": [CALL_ONLY]},
            {"n": frozenset({2})},
            [],
        ),
        (
            {"Type": "Task", "Assign": {"m": N}, "Catch": [CATCHER]},
            {"n": frozenset({2})},
            [],
        ),
    ],
)
def test_miscaught(state, at, expected):
    assert miscaught("a", state, at, LIVE) == expected


@pytest.mark.parametrize(
    ("catcher", "expected"),
    [
        (CATCHER, {"n"}),
        ({**CATCHER, "Assign": {"n": FIRST, "e": S}}, {"n", "s"}),
        (
            {
                **CATCHER,
                "Assign": {"n": replace(ONE, excepts=frozenset({("a", 0)}))},
            },
            set(),
        ),
        ({**CATCHER, "Assign": {"n": "x"}}, {"n"}),
    ],
)
def test_judged_reads(catcher, expected):
    assert judged_reads(catcher, ("a", 0), LIVE) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (
            {
                "StartAt": "a",
                "Comment": "c",
                "States": {
                    "a": {"Type": "Pass", "Assign": {"n": 1}, "Next": "b"},
                    "b": READS_N,
                    "gone": READS_N,
                },
            },
            {
                "StartAt": "a",
                "Comment": "c",
                "States": {
                    "a": {
                        "Type": "Pass",
                        "Assign": {
                            "n": replace(
                                ONE, defines=1, fails=frozenset({frozenset[tuple]()})
                            )
                        },
                        "Next": "b",
                    },
                    "b": {
                        "Type": "Succeed",
                        "Output": replace(
                            N_OF_1, fails=frozenset({frozenset({("n", 1)})})
                        ),
                    },
                    "gone": READS_N,
                },
            },
        ),
    ],
)
def test_note_reads(definition, expected):
    assert note_reads(definition) == expected
