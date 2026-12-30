from dataclasses import replace

import pytest

from sfnx.choices_logic import (
    Assigned,
    Taken,
    both_tested,
    choice_ways,
    default_merges,
    evaluated_on_each_way,
    joinable,
    merge_choices,
    past_when_taken_in,
    read_as_values,
    replaced,
    replaced_in_rule,
    take_in_choices,
    turned_test,
    with_choice_joined,
    with_choice_taken_in,
    with_default_merged,
    with_last_rule_turned,
    with_values,
    written_out,
)
from sfnx.drafts_logic import Draft, Refusal
from sfnx.expressions_logic import ADD, COMPARE, WRITTEN
from sfnx.legality_logic import Reject
from tests.tables import BOOL, NUM, ONE, READING, M, N, S, T, X, js

type State = dict[str, object]

DONE: State = {"Type": "Succeed"}
OVER_1 = js("$n > 1", "n", COMPARE, BOOL, boolean=True, defined=True)
OVER_0 = js("$n > 0", "n", COMPARE, BOOL, boolean=True, defined=True)
AT_MOST_0 = js("$n <= 0", "n", WRITTEN, BOOL, boolean=True, defined=True)
RANDOM = js("$random()", "random", type=NUM, defined=True)
NOW = js("$millis()", "millis", type=NUM, defined=True)
PLUS = js("$m + 1", "m", ADD, NUM, defined=True)
NONE_REFUSED: list[Refusal] = []
OUTER: list[str] = ["outer"]
INNER: list[str] = ["inner"]

# if t: ... into b, which tests n.
FIRST: State = {
    "Type": "Choice",
    "Choices": [{"Condition": T, "Next": "x"}],
    "Default": "b",
}
SECOND: State = {
    "Type": "Choice",
    "Choices": [{"Condition": OVER_1, "Next": "y"}],
    "Default": "z",
}
MERGED: State = {
    "Type": "Choice",
    "Choices": [{"Condition": T, "Next": "x"}, {"Condition": OVER_1, "Next": "y"}],
    "Default": "z",
}
INSIDE: State = {
    "Type": "Choice",
    "Choices": [{"Condition": T, "Next": "b"}],
    "Default": "x",
}
JOINED: State = {
    "Type": "Choice",
    "Choices": [
        {"Condition": js("$t and $n > 1", "t n", WRITTEN), "Next": "y"},
        {"Condition": T, "Next": "z"},
    ],
    "Default": "x",
}
# A Choice that leads back to itself.
ROUND: State = {
    "Type": "Choice",
    "Choices": [{"Condition": OVER_1, "Next": "b"}],
    "Default": "z",
}


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (FIRST, True),
        ({**FIRST, "sfnx.name": "check"}, False),
        ({"Type": "Pass", "Next": "b"}, False),
    ],
)
def test_joinable(state, expected):
    assert joinable(state) is expected


@pytest.mark.parametrize(
    ("states", "incoming", "expected"),
    [
        ({"a": FIRST, "b": SECOND}, {"b": 1}, True),
        ({"a": FIRST, "b": SECOND}, {"b": 2}, False),
        ({"a": FIRST, "b": DONE}, {"b": 1}, False),
        ({"a": FIRST, "b": {**SECOND, "sfnx.name": "check"}}, {"b": 1}, False),
        # The second reads n before the first has assigned it.
        ({"a": {**FIRST, "Assign": {"n": 1}}, "b": SECOND}, {"b": 1}, False),
        ({"a": {**FIRST, "Assign": {"m": 1}}, "b": SECOND}, {"b": 1}, True),
        ({"a": {"Type": "Choice", "Choices": [], "Default": "a"}}, {"a": 1}, False),
        ({"a": {"Type": "Choice", "Choices": []}}, {}, False),
        ({"a": {"Type": "Pass", "Next": "b"}, "b": SECOND}, {"b": 1}, False),
    ],
)
def test_default_merges(states, incoming, expected):
    assert default_merges(states, "a", incoming) is expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (Draft("a", {"a": FIRST, "b": SECOND}), Draft("a", {"a": MERGED}, {"a": ()})),
        # The first's own Assign and Comment go on each way of the second.
        (
            Draft(
                "a",
                {
                    "a": {**FIRST, "Comment": "one", "Assign": {"m": 1, "k": 1}},
                    "b": {
                        "Type": "Choice",
                        "Comment": "two",
                        "Choices": [
                            {"Condition": OVER_1, "Assign": {"m": 2}, "Next": "y"}
                        ],
                        "Assign": {"x": 3},
                        "Default": "z",
                    },
                },
                {"a": (OUTER, INNER), "b": (OUTER,)},
                {("b", 1): frozenset({"p"}), ("a", 1): frozenset({"q"})},
            ),
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {"Condition": T, "Next": "x"},
                            {
                                "Condition": OVER_1,
                                "Assign": {"k": 1, "m": 2},
                                "Next": "y",
                                "Comment": "one",
                            },
                        ],
                        "Default": "z",
                        "Comment": "one\ntwo",
                        "Assign": {"m": 1, "k": 1, "x": 3},
                    }
                },
                {"a": (OUTER,), "b": (OUTER,)},
                {
                    ("a", 1): frozenset({"q"}),
                    ("a", 2): frozenset({"p"}),
                    ("b", 1): frozenset({"p"}),
                },
            ),
        ),
        # No Default.
        (
            Draft("a", {"a": {"Type": "Choice", "Choices": []}}),
            Draft("a", {"a": {"Type": "Choice", "Choices": []}}),
        ),
    ],
)
def test_with_default_merged(draft, expected):
    assert with_default_merged(draft, "a") == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        # Three in a row.
        (
            Draft("a", {"a": FIRST, "b": {**SECOND, "Default": "c"}, "c": SECOND}),
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {"Condition": T, "Next": "x"},
                            {"Condition": OVER_1, "Next": "y"},
                            {"Condition": OVER_1, "Next": "y"},
                        ],
                        "Default": "z",
                    }
                },
                {"a": ()},
            ),
        ),
        # Another state leads to the second.
        (
            Draft("a", {"a": FIRST, "b": SECOND, "x": {"Type": "Wait", "Next": "b"}}),
            Draft("a", {"a": FIRST, "b": SECOND, "x": {"Type": "Wait", "Next": "b"}}),
        ),
    ],
)
def test_merge_choices(draft, expected):
    assert merge_choices(draft) == (expected, NONE_REFUSED)


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (
            {
                "a": {"Type": "Choice", "Choices": [{}, {}], "Default": "b"},
                "b": DONE,
                "c": FIRST,
            },
            [("a", 1), ("a", 2), ("a", 0), ("c", 1), ("c", 0)],
        ),
        ({"b": DONE}, []),
    ],
)
def test_choice_ways(states, expected):
    assert choice_ways(states) == expected


CALLS: State = {"Type": "Task", "Catch": [{"Next": "b"}], "Next": "a"}
WAY: State = {"Condition": T, "Assign": {"n": PLUS}, "Next": "b"}
ASSIGNING: State = {"Type": "Choice", "Choices": [WAY], "Default": "x"}
UNSTEADY: State = {
    "Type": "Choice",
    "Choices": [{"Condition": T, "Assign": {"n": RANDOM}, "Next": "b"}],
    "Default": "x",
}
# The parts of a that went past nothing.
PAST_3: dict[tuple[str, int], frozenset[str]] = {
    ("a", 0): frozenset(),
    ("a", 1): frozenset(),
    ("a", 2): frozenset(),
}


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        # if t: if n > 1: ...
        (
            Draft("a", {"a": INSIDE, "b": SECOND}),
            (Draft("a", {"a": JOINED}, {"a": ()}, PAST_3), []),
        ),
        # What the way assigns is read as the expression it assigns.
        (
            Draft("a", {"a": ASSIGNING, "b": SECOND}),
            (
                Draft(
                    "a",
                    {
                        "a": {
                            "Type": "Choice",
                            "Choices": [
                                {
                                    "Condition": js(
                                        "$t and ($m + 1) > 1", "t m", WRITTEN
                                    ),
                                    "Next": "y",
                                    "Assign": {"n": PLUS},
                                },
                                {"Condition": T, "Assign": {"n": PLUS}, "Next": "z"},
                            ],
                            "Default": "x",
                        }
                    },
                    {"a": ()},
                    PAST_3,
                ),
                [],
            ),
        ),
        # The Default takes the rules after its own, and another state still
        # leads to the second.
        (
            Draft("w", {"w": CALLS, "a": FIRST, "b": SECOND}),
            (
                Draft("w", {"w": CALLS, "a": MERGED, "b": SECOND}, {"a": ()}, PAST_3),
                [],
            ),
        ),
        # A Choice that leads back to itself is taken in once.
        (
            Draft("a", {"a": INSIDE, "b": ROUND}),
            (
                Draft(
                    "a",
                    {
                        "a": {
                            "Type": "Choice",
                            "Choices": [
                                {
                                    "Condition": js("$t and $n > 1", "t n", WRITTEN),
                                    "Next": "b",
                                },
                                {"Condition": T, "Next": "z"},
                            ],
                            "Default": "x",
                        },
                        "b": ROUND,
                    },
                    {"a": ()},
                    PAST_3,
                    frozenset({("a", "b")}),
                ),
                [],
            ),
        ),
        # A random number read twice is two of them.
        (
            Draft("a", {"a": UNSTEADY, "b": SECOND}),
            (
                Draft("a", {"a": UNSTEADY, "b": SECOND}),
                [Refusal("take_in_choices", Reject.CHANGES_EVALUATION_COUNT)],
            ),
        ),
    ],
)
def test_take_in_choices(draft, expected):
    assert take_in_choices(draft) == expected


@pytest.mark.parametrize(
    ("draft", "part", "expected"),
    [
        (
            Draft("a", {"a": INSIDE, "b": SECOND}),
            1,
            Draft("a", {"a": JOINED, "b": SECOND}, {"a": ()}, PAST_3),
        ),
        (
            Draft("a", {"a": FIRST, "b": SECOND}),
            0,
            Draft("a", {"a": MERGED, "b": SECOND}, {"a": ()}, PAST_3),
        ),
        # `n > 0` leads on: `n <= 0` leaves first instead.
        (
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [{"Condition": OVER_0, "Next": "b"}],
                        "Default": "x",
                    },
                    "b": {
                        "Type": "Choice",
                        "Choices": [{"Condition": T, "Next": "y"}],
                        "Default": "z",
                    },
                },
            ),
            1,
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [{"Condition": AT_MOST_0, "Next": "x"}],
                        "Default": "b",
                    },
                    "b": {
                        "Type": "Choice",
                        "Choices": [{"Condition": T, "Next": "y"}],
                        "Default": "z",
                    },
                },
                passed={("a", 0): frozenset(), ("a", 1): frozenset()},
            ),
        ),
        (
            Draft("a", {"a": UNSTEADY, "b": SECOND}),
            1,
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        # Taken in already.
        (
            Draft("a", {"a": INSIDE, "b": ROUND}, taken_in=frozenset({("a", "b")})),
            1,
            None,
        ),
        # To a state that is no Choice, one that is named, and itself.
        (Draft("a", {"a": INSIDE, "x": DONE}), 0, None),
        (Draft("a", {"a": INSIDE, "b": {**SECOND, "sfnx.name": "s"}}), 1, None),
        (Draft("b", {"b": ROUND, "a": ROUND}), 1, None),
        (Draft("a", {"a": {"Type": "Choice", "Choices": []}}), 0, None),
    ],
)
def test_with_choice_joined(draft, part, expected):
    assert with_choice_joined(draft, draft.start, part) == expected


NOT_LAST: State = {
    "Type": "Choice",
    "Choices": [{"Condition": OVER_0, "Next": "b"}, {"Condition": T, "Next": "y"}],
    "Default": "x",
}
LEADS_ON: State = {
    "Type": "Choice",
    "Choices": [{"Condition": OVER_0, "Next": "b"}],
    "Default": "x",
}


@pytest.mark.parametrize(
    ("draft", "part", "later", "expected"),
    [
        (Draft("a", {"a": LEADS_ON}), 1, [T], AT_MOST_0),
        (Draft("a", {"a": LEADS_ON}), 1, [T, OVER_1], AT_MOST_0),
        # Each later test is stronger by itself.
        (Draft("a", {"a": LEADS_ON}), 1, [OVER_1], None),
        (Draft("a", {"a": NOT_LAST}), 1, [T], None),
        (Draft("a", {"a": LEADS_ON}), 0, [T], None),
        # A variable alone is no comparison of numbers.
        (Draft("a", {"a": INSIDE}), 1, [OVER_1], None),
        (
            Draft(
                "a", {"a": {**LEADS_ON, "Choices": [{"Condition": True, "Next": "b"}]}}
            ),
            1,
            [T],
            None,
        ),
        # What a way does stays on that way.
        (Draft("a", {"a": {**LEADS_ON, "Assign": {"m": 1}}}), 1, [T], None),
        (Draft("a", {"a": {**LEADS_ON, "Output": 1}}), 1, [T], None),
        (
            Draft("a", {"a": {**LEADS_ON, "Choices": [{**WAY, "Condition": OVER_0}]}}),
            1,
            [T],
            None,
        ),
        # The exit is a Choice, or there is none.
        (Draft("a", {"a": LEADS_ON, "x": SECOND}), 1, [T], None),
        (Draft("a", {"a": {**LEADS_ON, "Default": None}}), 1, [T], None),
        # The other Choice leads back to itself.
        (Draft("a", {"a": LEADS_ON, "b": ROUND}), 1, [T], None),
    ],
)
def test_turned_test(draft, part, later, expected):
    assert turned_test(draft, "a", part, later) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            Draft(
                "a",
                {"a": NOT_LAST},
                passed={("a", 0): frozenset({"p"}), ("a", 2): frozenset({"q"})},
            ),
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {"Condition": OVER_0, "Next": "b"},
                            {"Condition": AT_MOST_0, "Next": "x"},
                        ],
                        "Default": "y",
                    }
                },
                passed={("a", 0): frozenset({"q"}), ("a", 2): frozenset({"p"})},
            ),
        ),
    ],
)
def test_with_last_rule_turned(draft, expected):
    assert with_last_rule_turned(draft, "a", AT_MOST_0) == expected


TAKEN = Taken([{"Condition": OVER_1, "Assign": {"k": 1}, "Next": "y"}], "z", {"s": 2})


@pytest.mark.parametrize(
    ("draft", "part", "expected"),
    [
        # A rule into the second: its rule, then its Default.
        (
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {"Condition": X, "Next": "x"},
                            {**WAY, "Comment": "way"},
                            {"Condition": X, "Next": "y"},
                        ],
                        "Default": "x",
                    },
                    "b": {**SECOND, "Comment": "two"},
                },
                passed={
                    ("a", 0): frozenset({"d"}),
                    ("a", 2): frozenset({"p"}),
                    ("a", 3): frozenset({"l"}),
                    ("b", 1): frozenset({"q"}),
                },
            ),
            2,
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {"Condition": X, "Next": "x"},
                            {
                                "Condition": js("$t and $n > 1", "t n", WRITTEN),
                                "Assign": {"n": PLUS, "k": 1},
                                "Next": "y",
                                "Comment": "way\ntwo",
                            },
                            {
                                "Condition": T,
                                "Assign": {"n": PLUS, "s": 2},
                                "Next": "z",
                                "Comment": "way\ntwo",
                            },
                            {"Condition": X, "Next": "y"},
                        ],
                        "Default": "x",
                    },
                    "b": {**SECOND, "Comment": "two"},
                },
                {"a": ()},
                {
                    ("a", 0): frozenset({"d"}),
                    ("a", 1): frozenset(),
                    ("a", 2): frozenset({"p", "q"}),
                    ("a", 3): frozenset({"p"}),
                    ("a", 4): frozenset({"l"}),
                    ("b", 1): frozenset({"q"}),
                },
            ),
        ),
        # The Default into it.
        (
            Draft(
                "a",
                {
                    "a": {**FIRST, "Comment": "one", "Assign": {"n": PLUS}},
                    "b": {**ROUND, "Comment": "two"},
                },
                {"a": (OUTER, INNER), "b": (OUTER,)},
            ),
            0,
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Comment": "one\ntwo",
                        "Choices": [
                            {"Condition": T, "Next": "x"},
                            {
                                "Condition": OVER_1,
                                "Assign": {"n": PLUS, "k": 1},
                                "Next": "y",
                                "Comment": "one",
                            },
                        ],
                        "Assign": {"n": PLUS, "s": 2},
                        "Default": "z",
                    },
                    "b": {**ROUND, "Comment": "two"},
                },
                {"a": (OUTER,), "b": (OUTER,)},
                PAST_3,
                frozenset({("a", "b")}),
            ),
        ),
    ],
)
def test_with_choice_taken_in(draft, part, expected):
    assert with_choice_taken_in(draft, "a", part, TAKEN) == expected


@pytest.mark.parametrize(
    ("way", "rule", "expected"),
    [
        (
            {"Condition": T, "Assign": {"m": 1}, "Next": "b"},
            {"Condition": OVER_1, "Next": "y"},
            {"Condition": js("$t and $n > 1", "t n", WRITTEN), "Next": "y"},
        ),
        # The first test follows as the rule of the Default.
        (
            {"Condition": OVER_0},
            {"Condition": OVER_1, "Next": "y"},
            {"Condition": js("$n > 1", "n", WRITTEN), "Next": "y"},
        ),
    ],
)
def test_both_tested(way, rule, expected):
    assert both_tested(way, rule) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {
                "Type": "Choice",
                "Choices": [
                    {"Condition": T, "Assign": {}, "Next": "x"},
                    {"Condition": T, "Assign": {"n": 1}, "Next": "y"},
                ],
                "Assign": {},
                "Default": "z",
            },
            {
                "Type": "Choice",
                "Choices": [
                    {"Condition": T, "Next": "x"},
                    {"Condition": T, "Assign": {"n": 1}, "Next": "y"},
                ],
                "Default": "z",
            },
        ),
    ],
)
def test_written_out(state, expected):
    assert written_out(state) == expected


@pytest.mark.parametrize(
    ("choice", "values", "expected"),
    [
        (
            {
                "Type": "Choice",
                "Comment": "{% $n %}",
                "Choices": [
                    {
                        "Comment": "$n",
                        "Condition": T,
                        "Assign": {"Comment": N, "Condition": N},
                        "Next": "y",
                    }
                ],
                "Assign": {"k": N},
                "Default": "z",
            },
            {"n": M, "unread": S},
            Taken(
                [
                    {
                        "Comment": "$n",
                        "Condition": T,
                        "Assign": {"Comment": M, "Condition": M},
                        "Next": "y",
                    }
                ],
                "z",
                {"k": M},
            ),
        ),
        # n is what it was where the way assigns another name.
        (
            SECOND,
            {"m": ONE},
            Taken([{"Condition": OVER_1, "Next": "y"}], "z", {}),
        ),
        (SECOND, {"n": RANDOM}, Reject.CHANGES_EVALUATION_COUNT),
        # The name of the state in the context is another one.
        (
            {
                "Type": "Choice",
                "Choices": [{"Condition": js("$states.context.State.Name = 'b'")}],
                "Default": "z",
            },
            {},
            Reject.STATE_NAME_READ,
        ),
        # A binding of the name, or a text that spells it.
        (
            {
                "Type": "Choice",
                "Choices": [{"Condition": js("($m := 1; $n > $m)")}],
                "Default": "z",
            },
            {"n": M},
            Reject.NAME_CAPTURE,
        ),
        (
            {
                "Type": "Choice",
                "Choices": [{"Condition": js("$n = '$n'")}],
                "Default": "z",
            },
            {"n": M},
            Reject.NAME_CAPTURE,
        ),
    ],
)
def test_read_as_values(choice, values, expected):
    assert read_as_values(choice, values) == expected


READ = {"n": Assigned(M, "$m"), "k": Assigned(3, "3")}


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        (
            {
                "Comment": "{% $n %}",
                "Condition": "{% $n %}",
                "Assign": {"Comment": N, "Condition": "{% $k %}"},
                "Next": "y",
            },
            {
                "Comment": "{% $n %}",
                "Condition": js("$m", "m"),
                "Assign": {"Comment": M, "Condition": 3},
                "Next": "y",
            },
        ),
    ],
)
def test_replaced_in_rule(rule, expected):
    assert replaced_in_rule(rule, READ) == expected


@pytest.mark.parametrize(
    ("leaf", "test", "around", "expected"),
    [
        ("{% $k %}", False, None, 3),
        # A test stays an expression.
        ("{% $k %}", True, None, js("3", "", WRITTEN)),
        ("{% $n + $k %}", False, None, js("$m + 3", "m", WRITTEN)),
        ("{% $x %}", False, None, js("$x", "x")),
        (
            {"a": [N, "text"], "Comment": N},
            True,
            None,
            {"a": [M, "text"], "Comment": M},
        ),
        # What the whole reads counts for its parts.
        (
            replace(READING, template=["{% $x + 1 %}"], reads=frozenset({("x", 4)})),
            False,
            None,
            [replace(js("$x + 1", "x", WRITTEN), reads=frozenset({("x", 4)}))],
        ),
        (
            "{% $x + 1 %}",
            False,
            replace(X, reads=frozenset({("x", 4)})),
            replace(js("$x + 1", "x", WRITTEN), reads=frozenset({("x", 4)})),
        ),
        (None, False, None, None),
    ],
)
def test_replaced(leaf, test, around, expected):
    assert replaced(leaf, READ, test, around) == expected


@pytest.mark.parametrize(
    ("code", "used", "expected"),
    [
        ("$n + 1", {"n": "$m * 2"}, "($m * 2) + 1"),
        ("$n > $k", {"n": "$k", "k": "$n"}, "$k > $n"),
        ("$n * $n + $k", {"n": "$m + 1", "k": "$s"}, "($n := $m + 1; $n * $n + $s)"),
        # The value of k, or of n itself, reads the n from before.
        (
            "$n * $n + $k",
            {"n": "$m + 1", "k": "$n"},
            "($m + 1) * ($m + 1) + $n",
        ),
        ("$n * $n", {"n": "$n + 1"}, "($n + 1) * ($n + 1)"),
        # One that is not read hides nothing.
        ("$n * $n", {"n": "$m + 1", "k": "$n"}, "($n := $m + 1; $n * $n)"),
        ("$nn", {"n": "$m"}, "$nn"),
        ("$x", {}, "$x"),
    ],
)
def test_with_values(code, used, expected):
    assert with_values(code, used) == expected


# Only n is read there; what it reads as does not matter here.
CODES = {"n": "$m"}


@pytest.mark.parametrize(
    ("choice", "values", "expected"),
    [
        (SECOND, {"n": PLUS}, None),
        # The Assign of the way evaluates it too.
        (SECOND, {"n": RANDOM}, Reject.CHANGES_EVALUATION_COUNT),
        (SECOND, {"n": NOW}, Reject.CHANGES_EVALUATION_INSTANCE),
        # The rule assigns n itself, and reads it once.
        (
            {
                "Type": "Choice",
                "Choices": [
                    {"Condition": T, "Assign": {"n": js("$n + 1", "n")}, "Next": "y"}
                ],
                "Assign": {"n": 1},
                "Default": "z",
            },
            {"n": RANDOM},
            None,
        ),
        # The Default's way reads it, the rule's does not.
        (
            {
                "Type": "Choice",
                "Choices": [{"Condition": T, "Next": "y"}],
                "Assign": {"k": N},
                "Default": "z",
            },
            {"n": RANDOM},
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        # The transition assigns n no value.
        (SECOND, {}, None),
    ],
)
def test_evaluated_on_each_way(choice, values, expected):
    assert evaluated_on_each_way(choice, values, CODES) == expected


PASSING = Draft(
    "a",
    {},
    passed={
        ("a", 0): frozenset({"d"}),
        ("a", 1): frozenset({"p"}),
        ("a", 2): frozenset({"q"}),
        ("b", 0): frozenset({"z"}),
        ("b", 1): frozenset({"x"}),
        ("b", 2): frozenset({"y"}),
    },
)


@pytest.mark.parametrize(
    ("part", "expected"),
    [
        # The Default: the rules of the second follow those of the first.
        (0, [{"d", "z"}, {"p"}, {"q"}, {"d", "x"}, {"d", "y"}]),
        # A rule: they take its place, then the second's Default as a rule.
        (1, [{"d"}, {"p", "x"}, {"p", "y"}, {"p", "z"}, {"q"}]),
        (2, [{"d"}, {"p"}, {"q", "x"}, {"q", "y"}, {"q", "z"}]),
    ],
)
def test_past_when_taken_in(part, expected):
    assert past_when_taken_in(PASSING, "a", part, 2, "b", 2) == expected
