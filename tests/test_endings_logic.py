from dataclasses import replace

import pytest

from sfnx.drafts_logic import Draft, Refusal
from sfnx.endings_logic import (
    end_before_returns,
    ended_as_returned,
    ends_as_it_returns,
    named_by_context,
    read_assigned,
    return_in_place_of_passes,
    returned,
    same_states,
    share_states,
    shared_state,
    succeed_for_both,
    with_pass_returned,
    with_return,
    with_states_shared,
    without_location,
    without_unused_returns,
)
from sfnx.expressions_logic import ADD, WRITTEN
from sfnx.legality_logic import Reject
from sfnx.states_logic import NAMED
from tests.tables import FAILING, MISSING, NUM, M, N, S, X, js

type State = dict[str, object]

DONE: State = {"Type": "Succeed"}
READS_N: State = {"Type": "Succeed", "Output": N}
ALL: State = {"ErrorEquals": ["States.ALL"], "Next": "c"}
RESULT = js("$states.result", "states", defined=True, total=True)
RANDOM = js("$random()", "random", type=NUM, defined=True)
NOW = js("$millis()", "millis", type=NUM, defined=True)
PLUS = js("$n + 1", "n", ADD, NUM, defined=True)
NAME = js("$states.context.State.Name", "states", defined=True)
OUTER: list[str] = ["outer"]
INNER: list[str] = ["inner"]
NONE_REFUSED: list[Refusal] = []
SOURCE = 'sfnx-source: {"file": "m.py", "spans": [{"at": "1:1-1:2"}]}'
LATER = 'sfnx-source: {"file": "m.py", "spans": [{"at": "3:1-3:2"}]}'
BOTH = 'sfnx-source: {"file": "m.py", "spans": [{"at": "1:1-1:2"}, {"at": "3:1-3:2"}]}'

# Two paths that clean up and end alike.
CLEANS: State = {"Type": "Task", "Resource": "r", "Next": "e1"}
TWICE = Draft(
    "a",
    {
        "a": {
            "Type": "Choice",
            "Choices": [{"Condition": X, "Next": "c1"}],
            "Default": "c2",
        },
        "c1": CLEANS,
        "c2": {**CLEANS, "Next": "e2"},
        "e1": DONE,
        "e2": DONE,
    },
)


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        # The ends are shared first, which makes the Tasks the same.
        (
            TWICE,
            (
                Draft(
                    "a",
                    {
                        "a": {
                            "Type": "Choice",
                            "Choices": [{"Condition": X, "Next": "c1"}],
                            "Default": "c1",
                        },
                        "c1": CLEANS,
                        "e1": DONE,
                    },
                    {"e1": ()},
                ),
                NONE_REFUSED,
            ),
        ),
        # Each gives its own name.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "b"},
                    "b": {"Type": "Succeed", "Output": NAME},
                    "c": {"Type": "Succeed", "Output": NAME},
                },
            ),
            (
                Draft(
                    "a",
                    {
                        "a": {"Type": "Wait", "Next": "b"},
                        "b": {"Type": "Succeed", "Output": NAME},
                        "c": {"Type": "Succeed", "Output": NAME},
                    },
                ),
                [
                    Refusal("share_states", Reject.NAME_READ),
                    Refusal("share_states", Reject.NAME_READ),
                ],
            ),
        ),
    ],
)
def test_share_states(draft, expected):
    assert share_states(draft) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Succeed", "Output": NAME}, Reject.NAME_READ),
        (READS_N, None),
        # When a state was entered is the same for one that takes its place.
        ({"Type": "Succeed", "Output": js("$states.context.State.EnteredTime")}, None),
        # A comment is not evaluated; an argument named so is.
        ({"Type": "Task", "Comment": "{% $states.context.State.Name %}"}, None),
        ({"Type": "Task", "Arguments": {"Comment": NAME}}, Reject.NAME_READ),
    ],
)
def test_named_by_context(state, expected):
    assert named_by_context(state) == expected


@pytest.mark.parametrize(
    ("draft", "shared", "expected"),
    [
        (
            Draft(
                "b",
                {
                    "a": {"Type": "Wait", "Next": "c"},
                    "b": {"Type": "Wait", "Next": "c"},
                    "c": {"Type": "Pass", "Next": "b"},
                },
                {"a": (OUTER, INNER), "b": (OUTER,)},
            ),
            {"b": "a"},
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "c"},
                    "c": {"Type": "Pass", "Next": "a"},
                },
                {"a": (OUTER,), "b": (OUTER,)},
            ),
        ),
    ],
)
def test_with_states_shared(draft, shared, expected):
    assert with_states_shared(draft, shared) == expected


@pytest.mark.parametrize(
    ("one", "other", "expected"),
    [
        (
            {"Output": replace(N, reads=frozenset({("n", 1)})), "Comment": SOURCE},
            {"Output": replace(N, reads=frozenset({("n", 2)})), "Comment": LATER},
            {
                "Output": replace(N, reads=frozenset({("n", 1), ("n", 2)})),
                "Comment": BOTH,
            },
        ),
        # The same words are said once.
        ({"Comment": "why"}, {"Comment": "why"}, {"Comment": "why"}),
        (DONE, DONE, DONE),
    ],
)
def test_shared_state(one, other, expected):
    assert shared_state(one, other) == expected


CALLS: State = {"Type": "Task", "Assign": {"n": RESULT}, "Next": "b"}
TRIES: State = {**CALLS, "Catch": [ALL]}


@pytest.mark.parametrize(
    ("state", "output", "codes", "expected"),
    [
        (CALLS, PLUS, ["$n + 1"], None),
        (TRIES, PLUS, ["$n + 1"], Reject.HANDLER_TAKES_FAILURE),
        # Nothing in it can fail.
        (TRIES, N, ["$n"], None),
        ({**CALLS, "Retry": [ALL]}, PLUS, ["$n + 1"], Reject.HANDLER_TAKES_FAILURE),
        (CALLS, js("$eval($s)"), ["$eval($s)"], Reject.DEPENDENCIES_UNKNOWN),
        (
            CALLS,
            js("$states.input"),
            ["$states.input"],
            Reject.STATE_CONTEXT_CHANGES,
        ),
        # The input of the execution is the same everywhere.
        (
            CALLS,
            js("$states.context.Execution.Input"),
            ["$states.context.Execution.Input"],
            None,
        ),
    ],
)
def test_ends_as_it_returns(state, output, codes, expected):
    assert ends_as_it_returns(state, output, codes) == expected


@pytest.mark.parametrize(
    ("state", "output", "codes", "expected"),
    [
        (CALLS, {"n": N, "s": S}, ["$n", "$s"], {"n": RESULT, "s": S}),
        ({"Type": "Task"}, N, ["$n"], N),
        # The Assign evaluates it as well.
        (
            {"Type": "Task", "Assign": {"n": RANDOM}},
            N,
            ["$n"],
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        (
            {"Type": "Task", "Assign": {"n": ["{% $x %}"]}},
            N,
            ["$n"],
            Reject.UNRESOLVED_READ,
        ),
        (CALLS, js("$n & '$n'"), ["$n & '$n'"], Reject.NAME_CAPTURE),
    ],
)
def test_read_assigned(state, output, codes, expected):
    assert read_assigned(state, output, codes) == expected


MOVES: State = {"Type": "Pass", "Assign": {"n": M}, "Next": "b"}


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        # Two in a row.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Pass", "Assign": {"m": S}, "Next": "p"},
                    "p": MOVES,
                    "b": READS_N,
                },
            ),
            (Draft("b", {"b": {"Type": "Succeed", "Output": S}}), NONE_REFUSED),
        ),
        # A value that fails, which the return does not read.
        (
            Draft("a", {"a": {**MOVES, "Assign": {"k": FAILING}}, "b": READS_N}),
            (
                Draft("a", {"a": {**MOVES, "Assign": {"k": FAILING}}, "b": READS_N}),
                [Refusal("return_in_place_of_passes", Reject.DROPS_FAILURE)],
            ),
        ),
    ],
)
def test_return_in_place_of_passes(draft, expected):
    assert return_in_place_of_passes(draft) == expected


@pytest.mark.parametrize(
    ("draft", "led", "expected"),
    [
        (
            Draft(
                "w",
                {"w": {"Type": "Wait", "Next": "a"}, "a": MOVES, "b": READS_N},
            ),
            {"a": ["w"], "b": ["a"]},
            Draft(
                "w",
                {
                    "w": {"Type": "Wait", "Next": "b"},
                    "b": {"Type": "Succeed", "Output": M},
                },
            ),
        ),
        # Another way leads to the Succeed, which stays.
        (
            Draft("a", {"a": MOVES, "b": READS_N}),
            {"b": ["a", "x"]},
            Draft("a", {"a": {"Type": "Succeed", "Output": M}, "b": READS_N}),
        ),
        (
            Draft("a", {"a": MOVES, "b": {**READS_N, "sfnx.name": "keep"}}),
            {"b": ["a", "x"]},
            None,
        ),
        (
            Draft("a", {"a": MOVES, "b": {**READS_N, "sfnx.name": "keep"}}),
            {"b": ["a"]},
            Draft("b", {"b": {"Type": "Succeed", "Output": M, "sfnx.name": "keep"}}),
        ),
        # After a Task whose Catch takes a failure of an expression.
        (
            Draft("t", {"t": {**TRIES, "Next": "a"}, "a": MOVES, "b": READS_N}),
            {"a": ["t"], "b": ["a"]},
            None,
        ),
        (
            Draft("a", {"a": {**MOVES, "Assign": {"k": FAILING}}, "b": READS_N}),
            {"b": ["a"]},
            Reject.DROPS_FAILURE,
        ),
        # No Pass that only assigns, or no Succeed after it.
        (Draft("a", {"a": {**MOVES, "Output": 1}, "b": READS_N}), {"b": ["a"]}, None),
        (Draft("a", {"a": MOVES, "b": {"Type": "Fail"}}), {"b": ["a"]}, None),
        (Draft("a", {"a": {**MOVES, "Next": "a"}}), {"a": ["a"]}, None),
        (Draft("a", {"a": {"Type": "Pass", "End": True}}), {}, None),
    ],
)
def test_with_pass_returned(draft, led, expected):
    assert with_pass_returned(draft, "a", led) == expected


@pytest.mark.parametrize(
    ("state", "ending", "expected"),
    [
        (
            {"Type": "Pass", "Assign": {"n": M}, "Next": "b"},
            READS_N,
            {"Type": "Succeed", "Output": M},
        ),
        (
            {"Type": "Pass", "Comment": "one", "Assign": {"n": M}, "Next": "b"},
            {"Type": "Succeed", "Comment": "two", "Output": [N, 1]},
            {"Type": "Succeed", "Comment": "one\ntwo", "Output": [M, 1]},
        ),
        # One that fails is read each time, and one that may be undefined is
        # the whole Output.
        (
            {"Type": "Pass", "Assign": {"n": FAILING}, "Next": "b"},
            {"Type": "Succeed", "Output": PLUS},
            {
                "Type": "Succeed",
                "Output": js(
                    "($number($s)) + 1", "number s", WRITTEN, NUM, defined=True
                ),
            },
        ),
        (
            {"Type": "Pass", "Assign": {"n": MISSING}, "Next": "b"},
            READS_N,
            {"Type": "Succeed", "Output": MISSING},
        ),
        (
            {"Type": "Pass", "Assign": {"n": MISSING}, "Next": "b"},
            {"Type": "Succeed", "Output": [N]},
            Reject.DROPS_FAILURE,
        ),
        (
            {"Type": "Pass", "Assign": {"n": FAILING}, "Next": "b"},
            {"Type": "Succeed", "Output": js("$t ? $n : 1", "t n")},
            Reject.DROPS_FAILURE,
        ),
        (
            {"Type": "Pass", "Assign": {"k": FAILING}, "Next": "b"},
            READS_N,
            Reject.DROPS_FAILURE,
        ),
        # A random number read twice, and the time in two expressions.
        (
            {"Type": "Pass", "Assign": {"n": RANDOM}, "Next": "b"},
            {"Type": "Succeed", "Output": js("$n + $n", "n")},
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        (
            {"Type": "Pass", "Assign": {"n": NOW}, "Next": "b"},
            {"Type": "Succeed", "Output": [N, N]},
            Reject.CHANGES_EVALUATION_INSTANCE,
        ),
        (
            {"Type": "Pass", "Assign": {"n": NAME}, "Next": "b"},
            READS_N,
            Reject.STATE_CONTEXT_CHANGES,
        ),
        (
            {"Type": "Pass", "Assign": {"n": M}, "Next": "b"},
            {"Type": "Succeed", "Output": NAME},
            Reject.STATE_NAME_READ,
        ),
        (
            {"Type": "Pass", "Assign": {"n": ["{% $x %}"]}, "Next": "b"},
            READS_N,
            Reject.UNRESOLVED_READ,
        ),
        (
            {"Type": "Pass", "Assign": {"n": M}, "Next": "b"},
            {"Type": "Succeed", "Output": js("$n & '$n'")},
            Reject.NAME_CAPTURE,
        ),
    ],
)
def test_returned(state, ending, expected):
    assert returned(state, ending) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            Draft("a", {"a": CALLS, "b": READS_N}),
            (
                Draft(
                    "a",
                    {
                        "a": {
                            "Type": "Task",
                            "Assign": {"n": RESULT},
                            "Output": RESULT,
                            "End": True,
                        }
                    },
                ),
                NONE_REFUSED,
            ),
        ),
        # The catcher still leads to the Succeed, and one starts the machine.
        (
            Draft("s", {"s": DONE, "a": {**TRIES, "Next": "c"}, "c": DONE}),
            (
                Draft(
                    "s",
                    {
                        "s": DONE,
                        "a": {
                            "Type": "Task",
                            "Assign": {"n": RESULT},
                            "Catch": [ALL],
                            "Output": None,
                            "End": True,
                        },
                        "c": DONE,
                    },
                ),
                NONE_REFUSED,
            ),
        ),
        (
            Draft("a", {"a": TRIES, "b": {"Type": "Succeed", "Output": PLUS}}),
            (
                Draft("a", {"a": TRIES, "b": {"Type": "Succeed", "Output": PLUS}}),
                [Refusal("end_before_returns", Reject.HANDLER_TAKES_FAILURE)],
            ),
        ),
    ],
)
def test_end_before_returns(draft, expected):
    assert end_before_returns(draft) == expected


ENDS: dict[str, State] = {
    "b": {"Type": "Succeed", "Output": 1},
    "kept": {"Type": "Succeed", "Output": 1, "sfnx.name": "kept"},
    "p": {"Type": "Pass", "End": True},
}


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {"Type": "Task", "Next": "b"},
            {"Type": "Task", "Output": 1, "End": True},
        ),
        (
            {"Type": "Wait", "Seconds": 1, "Next": "b"},
            {"Type": "Wait", "Seconds": 1, "Output": 1, "End": True},
        ),
        ({"Type": "Pass", "Next": "b"}, {"Type": "Pass", "Next": "b"}),
        ({"Type": "Task", "Next": "p"}, {"Type": "Task", "Next": "p"}),
        ({"Type": "Task", "Next": "kept"}, {"Type": "Task", "Next": "kept"}),
        (
            {"Type": "Task", "Output": 2, "Next": "b"},
            {"Type": "Task", "Output": 2, "Next": "b"},
        ),
        ({"Type": "Task", "End": True}, {"Type": "Task", "End": True}),
    ],
)
def test_with_return(state, expected):
    assert with_return(ENDS, state) == expected


@pytest.mark.parametrize(
    ("state", "succeed", "expected"),
    [
        (
            {**CALLS, "Comment": "one"},
            {**READS_N, "Comment": "two"},
            {
                "Type": "Task",
                "Comment": "one\ntwo",
                "Assign": {"n": RESULT},
                "Output": RESULT,
                "End": True,
            },
        ),
        # A value of the source fails nowhere.
        (
            {"Type": "Map", "Catch": [ALL], "Next": "b"},
            {"Type": "Succeed", "Output": [1]},
            {"Type": "Map", "Catch": [ALL], "Output": [1], "End": True},
        ),
        # A Wait evaluates it when it is over.
        (
            {"Type": "Wait", "Assign": {"n": M}, "Next": "b"},
            {"Type": "Succeed", "Output": {"n": N, "at": js("$states.input")}},
            {
                "Type": "Wait",
                "Assign": {"n": M},
                "Output": {"n": M, "at": js("$states.input", "states")},
                "End": True,
            },
        ),
        (
            {"Type": "Wait", "Next": "b"},
            {"Type": "Succeed", "Output": NAME},
            Refusal("end_before_returns", Reject.STATE_NAME_READ),
        ),
        (
            CALLS,
            {"Type": "Succeed", "Output": NAME},
            Refusal("end_before_returns", Reject.STATE_CONTEXT_CHANGES),
        ),
        (
            {"Type": "Wait", "Assign": {"n": RANDOM}, "Next": "b"},
            READS_N,
            Refusal("read_assigned", Reject.CHANGES_EVALUATION_COUNT),
        ),
    ],
)
def test_ended_as_returned(state, succeed, expected):
    assert ended_as_returned(state, succeed) == expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (
            {
                "a": {"Type": "Succeed", "Output": 1},
                "b": {"Output": 1, "Type": "Succeed"},
                "c": {"Type": "Succeed", "Output": 2},
                "d": {"Type": "Succeed", "Output": 1, "Comment": "why"},
                "e": {"Type": "Succeed", "Output": 1, "Comment": SOURCE},
            },
            {"b": "a", "e": "a"},
        ),
        # JSON tells true from 1.
        ({"a": {"Output": 1}, "b": {"Output": True}}, {}),
        ({"a": READS_N, "b": {"Type": "Succeed", "Output": "{% $n %}"}}, {"b": "a"}),
    ],
)
def test_same_states(states, expected):
    assert same_states(states) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {"Type": "Succeed", "Output": N, "Comment": f"why\n{SOURCE}"},
            '{"Comment": "why", "Output": "{% $n %}", "Type": "Succeed"}',
        ),
        (DONE, '{"Comment": null, "Type": "Succeed"}'),
    ],
)
def test_without_location(state, expected):
    assert without_location(state) == expected


@pytest.mark.parametrize(
    ("state", "ending", "expected"),
    [
        (
            {"Type": "Pass", "Next": "b"},
            {"Type": "Succeed", "Output": N},
            {"Type": "Succeed", "Output": 1},
        ),
        (
            {"Type": "Pass", "Comment": "a", NAMED: 1, "Next": "b"},
            {"Type": "Succeed", "Comment": "b", NAMED: 2, "Output": N},
            {"Type": "Succeed", "Comment": "a\nb", "Output": 1, NAMED: 2},
        ),
    ],
)
def test_succeed_for_both(state, ending, expected):
    assert succeed_for_both(state, ending, 1) == expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (
            {"s": {"Type": "Pass", "Next": "a"}, "a": DONE, "b": DONE},
            {"s": {"Type": "Pass", "Next": "a"}, "a": DONE},
        ),
        # The start, and what is no Succeed.
        ({"s": DONE}, {"s": DONE}),
        (
            {"s": DONE, "p": {"Type": "Fail"}},
            {"s": DONE, "p": {"Type": "Fail"}},
        ),
    ],
)
def test_without_unused_returns(states, expected):
    assert without_unused_returns(states, "s") == expected
