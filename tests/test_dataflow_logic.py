import pytest

from sfnx.dataflow_logic import (
    assigning_read,
    caught_reads,
    drop_dead_assignments,
    excepted,
    idle_pass,
    live_reads,
    read_after,
    read_from,
    read_on_the_way,
    takes_failure,
    without_dead,
    without_pass,
)
from sfnx.drafts_logic import Draft, Refusal
from tests.tables import FAILING, ONE, M, N, S, X, js

type State = dict[str, object]

DONE: State = {"Type": "Succeed"}
READS_N: State = {"Type": "Succeed", "Output": N}
READS_X: State = {"Type": "Succeed", "Output": X}
READS_M: State = {"Type": "Succeed", "Output": M}
# Takes a failure of an expression, or only one of the call.
ANY: State = {"ErrorEquals": ["States.ALL"], "Next": "c"}
CALL: State = {"ErrorEquals": ["States.TaskFailed"], "Next": "c"}
RESULT = js("$states.result", "states")
NONE_REFUSED: list[Refusal] = []
LIVE = {"b": {"n"}, "c": {"m", "x"}, "d": frozenset[str]()}


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (
            {
                "a": {"Type": "Pass", "Assign": {"n": 1}, "Next": "b"},
                "b": {"Type": "Pass", "Assign": {"m": N}, "Next": "c"},
                "c": {"Type": "Succeed", "Output": js("$n + $m", "n m")},
            },
            {"a": set(), "b": {"n"}, "c": {"n", "m"}},
        ),
        # An Assign reads the values from before the state.
        (
            {
                "a": {"Type": "Pass", "Assign": {"n": js("$n + 1", "n")}, "Next": "b"},
                "b": READS_N,
            },
            {"a": {"n"}, "b": {"n"}},
        ),
        # Two ways of a Choice to the same state.
        (
            {
                "a": {
                    "Type": "Choice",
                    "Choices": [{"Condition": True, "Next": "b"}],
                    "Default": "b",
                },
                "b": {"Type": "Wait", "Next": "c"},
                "c": READS_N,
            },
            {"a": {"n"}, "b": {"n"}, "c": {"n"}},
        ),
        # Around a loop, what a later round reads.
        (
            {
                "a": {
                    "Type": "Choice",
                    "Choices": [{"Condition": js("$n > 1", "n"), "Next": "b"}],
                    "Default": "c",
                },
                "b": {"Type": "Pass", "Assign": {"n": M}, "Next": "a"},
                "c": READS_X,
            },
            {"a": {"n", "m", "x"}, "b": {"m", "x"}, "c": {"x"}},
        ),
        # A rule's own Assign hides what is read after the rule alone.
        (
            {
                "a": {
                    "Type": "Choice",
                    "Choices": [
                        {"Condition": "{% $m %}", "Assign": {"n": 1}, "Next": "b"}
                    ],
                    "Assign": {"m": 1},
                    "Default": "c",
                },
                "b": READS_N,
                "c": READS_M,
            },
            {"a": {"m"}, "b": {"n"}, "c": {"m"}},
        ),
        # On the way of a catcher the state's own Assign assigns nothing.
        (
            {
                "a": {
                    "Type": "Task",
                    "Assign": {"n": RESULT},
                    "Catch": [ANY],
                    "Next": "b",
                },
                "b": READS_N,
                "c": READS_N,
            },
            {"a": {"n", "states"}, "b": {"n"}, "c": {"n"}},
        ),
        # A variable of a name that is a field's.
        (
            {
                "a": {"Type": "Pass", "Assign": {"Comment": N}, "Next": "b"},
                "b": {"Type": "Succeed", "Output": js("$Comment", "Comment")},
            },
            {"a": {"n"}, "b": {"Comment"}},
        ),
        ({"a": {"Type": "Pass", "Next": "gone"}}, {"a": set()}),
        ({}, {}),
    ],
)
def test_live_reads(states, expected):
    assert live_reads(states) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [("b", {"n"}), ("d", set()), ("gone", set()), (None, set())],
)
def test_read_from(target, expected):
    assert read_from(LIVE, target) == expected


@pytest.mark.parametrize(
    ("catcher", "expected"),
    [
        ({"ErrorEquals": ["States.ALL"]}, True),
        ({"ErrorEquals": ["States.QueryEvaluationError"]}, True),
        ({"ErrorEquals": ["Declined", "States.QueryEvaluationError"]}, True),
        # It takes any error the call reports, not one of an expression.
        ({"ErrorEquals": ["States.TaskFailed"]}, False),
        ({"ErrorEquals": ["States.Timeout", "Declined"]}, False),
        ({"ErrorEquals": []}, False),
        ({"ErrorEquals": "States.ALL"}, False),
        ({"ErrorEquals": None}, False),
    ],
)
def test_takes_failure(catcher, expected):
    assert takes_failure(catcher) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Task", "Catch": [ANY]}, {"m", "x"}),
        ({"Type": "Task", "Catch": [CALL]}, set()),
        # What the catcher assigns hides what the state assigned.
        ({"Type": "Task", "Catch": [{**ANY, "Assign": {"m": S}}]}, {"x"}),
        ({"Type": "Task", "Catch": [CALL, {**ANY, "Next": "b"}]}, {"n"}),
        ({"Type": "Task"}, set()),
    ],
)
def test_excepted(state, expected):
    assert excepted(state, LIVE) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Task", "Catch": [ANY]}, {"m", "x"}),
        ({"Type": "Task", "Catch": [CALL]}, set()),
        # The catcher's own Assign reads, and hides nothing.
        ({"Type": "Task", "Catch": [{**ANY, "Assign": {"m": S}}]}, {"m", "x", "s"}),
        ({"Type": "Task", "Catch": [{**CALL, "Assign": {"m": S}}]}, set()),
        ({"Type": "Task"}, set()),
    ],
)
def test_caught_reads(state, expected):
    assert caught_reads(state, LIVE) == expected


@pytest.mark.parametrize(
    ("catcher", "expected"),
    [
        (ANY, {"m", "x"}),
        ({**ANY, "Assign": {"e": S}, "Output": N}, {"m", "x", "s", "n"}),
        ({**ANY, "Next": "d"}, set()),
    ],
)
def test_read_on_the_way(catcher, expected):
    assert read_on_the_way(catcher, LIVE) == expected


TASK: State = {"Type": "Task", "Catch": [ANY], "Next": "b"}
RULE: State = {"Condition": "{% $n %}", "Next": "b"}
CHOICE: State = {"Type": "Choice", "Choices": [RULE], "Default": "c"}


@pytest.mark.parametrize(
    ("state", "holder", "expected"),
    [
        (CHOICE, CHOICE, {"m", "x"}),
        (CHOICE, RULE, {"n"}),
        # The except clause reads what the state's own Assign assigns too.
        (TASK, TASK, {"n", "m", "x"}),
        (TASK, ANY, {"m", "x"}),
        ({"Type": "Pass", "End": True}, {"Type": "Pass", "End": True}, set()),
    ],
)
def test_read_after(state, holder, expected):
    assert read_after(state, holder, LIVE) == expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (
            {
                "a": {"Type": "Task", "Next": "b"},
                "b": {"Type": "Pass", "Next": "c"},
                "c": {"Type": "Pass", "Next": "d"},
            },
            "b",
        ),
        ({"b": {"Type": "Pass", "Comment": "why", "Next": "c"}}, "b"),
        ({"b": {"Type": "Pass", "Assign": {"n": 1}, "Next": "c"}}, None),
        ({"b": {"Type": "Pass", "Output": 1, "Next": "c"}}, None),
        # The end of a machine, and a loop that does nothing.
        ({"b": {"Type": "Pass", "End": True}}, None),
        ({"b": {"Type": "Pass", "Next": "b"}}, None),
        ({"b": {"Type": "Wait", "Next": "c"}}, None),
        ({}, None),
    ],
)
def test_idle_pass(states, expected):
    assert idle_pass(states) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {"Type": "Pass", "Assign": {"n": 1, "m": 2}, "Next": "b"},
            {"Type": "Pass", "Assign": {"n": 1}, "Next": "b"},
        ),
        (
            {"Type": "Pass", "Assign": {"m": 2}, "Next": "b"},
            {"Type": "Pass", "Next": "b"},
        ),
        # What the except clause reads stays.
        (
            {**TASK, "Assign": {"m": 1, "s": 2}},
            {**TASK, "Assign": {"m": 1}},
        ),
        (
            {
                "Type": "Choice",
                "Choices": [{**RULE, "Assign": {"n": 1, "x": 2}}],
                "Assign": {"n": 1, "x": 2},
                "Default": "c",
            },
            {
                "Type": "Choice",
                "Choices": [{**RULE, "Assign": {"n": 1}}],
                "Assign": {"x": 2},
                "Default": "c",
            },
        ),
        # A named assignment keeps what it assigns itself.
        (
            {
                "Type": "Pass",
                "Assign": {"s": 1, "t": 2},
                "sfnx.name": "keep",
                "sfnx.named_assigns": ["s"],
                "Next": "b",
            },
            {
                "Type": "Pass",
                "Assign": {"s": 1},
                "sfnx.name": "keep",
                "sfnx.named_assigns": ["s"],
                "Next": "b",
            },
        ),
        (
            {"Type": "Pass", "Assign": {"n": 1}, "End": True},
            {"Type": "Pass", "End": True},
        ),
    ],
)
def test_without_dead(state, expected):
    assert without_dead(state, LIVE) == expected


@pytest.mark.parametrize(
    ("part", "kept", "expected"),
    [
        (
            {"Assign": {"n": 1, "m": 2}, "Next": "b"},
            set(),
            {"Assign": {"n": 1}, "Next": "b"},
        ),
        (
            {"Assign": {"n": 1, "m": 2}, "Next": "b"},
            {"m"},
            {"Assign": {"n": 1, "m": 2}, "Next": "b"},
        ),
        ({"Assign": {"n": 1}, "Default": "c"}, set(), {"Default": "c"}),
        (
            {"Assign": {"x": 1}, "Default": "c"},
            set(),
            {"Assign": {"x": 1}, "Default": "c"},
        ),
        ({"Next": "b"}, {"n"}, {"Next": "b"}),
        ({"Assign": {"n": 1}, "End": True}, set(), {"End": True}),
    ],
)
def test_assigning_read(part, kept, expected):
    assert assigning_read(part, LIVE, kept) == expected


@pytest.mark.parametrize(
    ("draft", "name", "expected"),
    [
        # Every way to c passes through b, whose comment goes there.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "b"},
                    "b": {"Type": "Pass", "Comment": "why", "Next": "c"},
                    "c": DONE,
                },
            ),
            "b",
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "c"},
                    "c": {"Type": "Succeed", "Comment": "why"},
                },
            ),
        ),
        # Another way leads to c.
        (
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [{"Condition": N, "Next": "b"}],
                        "Default": "c",
                    },
                    "b": {"Type": "Pass", "Comment": "why", "Next": "c"},
                    "c": DONE,
                },
            ),
            "b",
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [{"Condition": N, "Next": "c"}],
                        "Default": "c",
                    },
                    "c": DONE,
                },
            ),
        ),
        # The first state.
        (
            Draft("b", {"b": {"Type": "Pass", "Next": "c"}, "c": DONE}),
            "b",
            Draft("c", {"c": DONE}),
        ),
        (
            Draft("b", {"b": {"Type": "Pass", "End": True}}),
            "b",
            Draft("b", {"b": {"Type": "Pass", "End": True}}),
        ),
    ],
)
def test_without_pass(draft, name, expected):
    assert without_pass(draft, name) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        # n is read; m is read only by what is dropped; the Pass goes.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE, "m": ONE}, "Next": "b"},
                    "b": {"Type": "Pass", "Assign": {"x": M}, "Next": "c"},
                    "c": READS_N,
                },
            ),
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "c"},
                    "c": READS_N,
                },
            ),
        ),
        # Assigned again before it is read.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "b"},
                    "b": {"Type": "Wait", "Assign": {"n": X}, "Next": "c"},
                    "c": READS_N,
                },
            ),
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "b"},
                    "b": {"Type": "Wait", "Assign": {"n": X}, "Next": "c"},
                    "c": READS_N,
                },
            ),
        ),
        # One that may fail goes as well.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": FAILING}, "Next": "b"},
                    "b": DONE,
                },
            ),
            Draft("a", {"a": {"Type": "Wait", "Next": "b"}, "b": DONE}),
        ),
        # A branch reads it.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "b"},
                    "b": {
                        "Type": "Parallel",
                        "Branches": [{"StartAt": "p", "States": {"p": READS_N}}],
                        "End": True,
                    },
                },
            ),
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "b"},
                    "b": {
                        "Type": "Parallel",
                        "Branches": [{"StartAt": "p", "States": {"p": READS_N}}],
                        "End": True,
                    },
                },
            ),
        ),
        # What $eval reads is not written out.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "b"},
                    "b": {"Type": "Succeed", "Output": js("$eval($s)", "s")},
                },
            ),
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "b"},
                    "b": {"Type": "Succeed", "Output": js("$eval($s)", "s")},
                },
            ),
        ),
        # An argument named as the comment of a state reads it.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "b"},
                    "b": {"Type": "Task", "Arguments": {"Comment": N}, "End": True},
                },
            ),
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Assign": {"n": ONE}, "Next": "b"},
                    "b": {"Type": "Task", "Arguments": {"Comment": N}, "End": True},
                },
            ),
        ),
    ],
)
def test_drop_dead_assignments(draft, expected):
    assert drop_dead_assignments(draft) == (expected, NONE_REFUSED)
