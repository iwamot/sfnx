import pytest

from sfnx.drafts_logic import (
    Draft,
    broken,
    changes_of,
    drafted,
    narrow,
    same_tries,
    shared_tries,
    without_unreachable,
)
from tests.tables import N, js

DONE: dict[str, object] = {"Type": "Succeed"}
PASS: dict[str, object] = {"Type": "Pass", "Next": "b"}
TASK: dict[str, object] = {"Type": "Task", "Resource": "r", "Next": "b"}
# The clauses of three try statements. Two are alike, and not the same.
OUTER: list[str] = ["outer"]
INNER: list[str] = ["inner"]
ALIKE: list[str] = ["inner"]
STATES: dict[str, dict[str, object]] = {"a": PASS, "b": DONE, "t": TASK}
WENT_PAST = Draft("a", {}, passed={("a", 1): frozenset({"b", "c"})})
ONE = Draft("a", {"a": PASS, "b": DONE}, {"a": (OUTER,)})


@pytest.mark.parametrize(
    ("definition", "enclosing", "expected"),
    [
        (
            {"StartAt": "a", "States": {"a": PASS, "b": DONE}, "Comment": "c"},
            {"a": (OUTER,)},
            ONE,
        ),
        ({}, {}, Draft("", {}, {})),
    ],
)
def test_drafted(definition, enclosing, expected):
    assert drafted(definition, enclosing) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [(ONE, {"StartAt": "a", "States": {"a": PASS, "b": DONE}})],
)
def test_definition(draft, expected):
    assert draft.definition() == expected


@pytest.mark.parametrize(
    ("name", "part", "expected"),
    [
        ("a", 1, frozenset({"b", "c"})),
        ("a", 0, frozenset()),
        ("b", 1, frozenset()),
    ],
)
def test_past(name, part, expected):
    assert WENT_PAST.past(name, part) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ((), (), True),
        ((OUTER, INNER), (OUTER, INNER), True),
        ((OUTER,), (OUTER, INNER), False),
        ((OUTER, INNER), (OUTER,), False),
        ((INNER,), (ALIKE,), False),
        ((OUTER, INNER), (OUTER, ALIKE), False),
    ],
)
def test_same_tries(first, second, expected):
    assert same_tries(first, second) is expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ((OUTER, INNER), (OUTER, INNER), (OUTER, INNER)),
        ((OUTER, INNER), (OUTER, ALIKE), (OUTER,)),
        ((OUTER,), (OUTER, INNER), (OUTER,)),
        # Only from the outermost on.
        ((OUTER, INNER), (ALIKE, INNER), ()),
        ((OUTER,), (), ()),
    ],
)
def test_shared_tries(first, second, expected):
    assert shared_tries(first, second) == expected


@pytest.mark.parametrize(
    ("enclosing", "into", "source", "expected"),
    [
        (
            {"a": (OUTER, INNER), "b": (OUTER,)},
            "a",
            "b",
            {"a": (OUTER,), "b": (OUTER,)},
        ),
        # The Catch of a Task is its own, whatever goes in the Task.
        (
            {"t": (OUTER, INNER), "b": (OUTER,)},
            "t",
            "b",
            {"t": (OUTER, INNER), "b": (OUTER,)},
        ),
        # A state in no try body.
        ({"a": (OUTER,)}, "a", "b", {"a": ()}),
        ({"b": (OUTER,)}, "a", "b", {"a": (), "b": (OUTER,)}),
    ],
)
def test_narrow(enclosing, into, source, expected):
    assert narrow(enclosing, STATES, into, source) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            Draft("a", {"a": PASS, "x": PASS, "b": DONE}, {"x": (OUTER,)}),
            Draft("a", {"a": PASS, "b": DONE}, {"x": (OUTER,)}),
        ),
        # States that lead to each other, and nothing to either.
        (
            Draft("b", {"b": DONE, "x": {"Next": "y"}, "y": {"Next": "x"}}),
            Draft("b", {"b": DONE}),
        ),
        (ONE, ONE),
    ],
)
def test_without_unreachable(draft, expected):
    assert without_unreachable(draft) == expected


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (
            ONE,
            Draft("b", {"b": DONE}),
            ["StartAt: a -> b", '- a: {"Type": "Pass", "Next": "b"}'],
        ),
        (
            Draft("b", {"b": {"Type": "Succeed", "Output": N}}),
            Draft("b", {"b": {"Type": "Succeed", "Output": js("$m")}}),
            [
                '- b: {"Type": "Succeed", "Output": "{% $n %}"}',
                '+ b: {"Type": "Succeed", "Output": "{% $m %}"}',
            ],
        ),
        (ONE, ONE, []),
    ],
)
def test_changes_of(before, after, expected):
    assert changes_of(before, after) == expected


@pytest.mark.parametrize(
    ("found", "after", "expected"),
    [
        (
            ["b: $n reads n of [2]"],
            Draft("b", {"b": DONE}),
            (
                "fold in round 3:\nb: $n reads n of [2]\nchanged:\nStartAt: a -> b\n"
                '- a: {"Type": "Pass", "Next": "b"}'
            ),
        ),
    ],
)
def test_broken(found, after, expected):
    assert broken("fold", 3, found, ONE, after) == expected
