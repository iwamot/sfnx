from dataclasses import replace

import pytest

from sfnx.drafts_logic import Draft, Refusal
from sfnx.expressions_logic import ADD, WRITTEN
from sfnx.folding_logic import (
    assigned_before_failures,
    assigning,
    fold_constants,
    fold_into_catching_tasks,
    fold_start,
    folded,
    folded_field,
    folded_part,
    folded_whole,
    kept_by,
    led_past,
    may_hold,
    only_assigns,
    read_after_a_call,
    read_in,
    read_in_the_call,
    reads_as_expression,
    spread_passes,
    start_values,
    way_assign,
    ways_holding,
    with_next_folded,
    with_pass_spread,
)
from sfnx.legality_logic import Reject
from tests.tables import (
    FAILING,
    MISSING,
    NUM,
    ONE,
    READING,
    THREE,
    TWO,
    M,
    N,
    S,
    X,
    js,
    text,
)

type State = dict[str, object]

DONE: State = {"Type": "Succeed"}
READS_N: State = {"Type": "Succeed", "Output": N}
ALL: State = {"ErrorEquals": ["States.ALL"], "Next": "c"}
CALL_ONLY: State = {"ErrorEquals": ["States.TaskFailed"], "Next": "c"}
RETRY_ALL: State = {"ErrorEquals": ["States.ALL"], "MaxAttempts": 1}
RESULT = js("$states.result", "states", defined=True, total=True)
INPUT = js("$states.context.Execution.Input.n", "states")
RANDOM = js("$random()", "random", type=NUM, defined=True)
NOW = js("$millis()", "millis", type=NUM, defined=True)
PLUS = js("$n + 1", "n", ADD, NUM, defined=True)
RESULT_PLUS = js("$states.result + 1", "states", WRITTEN, NUM, defined=True)
CLAUSE: list[str] = ["clause"]
READ_AS_M = {"n": M}
NONE_REFUSED: list[Refusal] = []

# n = task(...), then m = n + 1, inside one try.
TASK: State = {"Type": "Task", "Assign": {"n": RESULT}, "Catch": [ALL], "Next": "b"}
AFTER: State = {"Type": "Pass", "Assign": {"m": PLUS}, "Next": "d"}
FOLDED: State = {
    "Type": "Task",
    "Assign": {"n": RESULT, "m": RESULT_PLUS},
    "Catch": [ALL],
    "Next": "d",
}
IN_TRY = {"a": (CLAUSE,), "b": (CLAUSE,)}
TRIED = Draft("a", {"a": TASK, "b": AFTER, "c": DONE, "d": DONE}, IN_TRY)
LED = {"b": ["a"], "c": ["a"]}


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            TRIED,
            (
                Draft("a", {"a": FOLDED, "c": DONE, "d": DONE}, IN_TRY),
                NONE_REFUSED,
            ),
        ),
        # Then a return: both go in the Task.
        (
            Draft(
                "a",
                {
                    "a": TASK,
                    "b": AFTER,
                    "c": DONE,
                    "d": {"Type": "Succeed", "Output": js("$m", "m")},
                },
                {**IN_TRY, "d": (CLAUSE,)},
            ),
            (
                Draft(
                    "a",
                    {
                        "a": {
                            "Type": "Task",
                            "Assign": {"n": RESULT, "m": RESULT_PLUS},
                            "Catch": [ALL],
                            "Output": RESULT_PLUS,
                            "End": True,
                        },
                        "c": DONE,
                    },
                    {**IN_TRY, "d": (CLAUSE,)},
                ),
                NONE_REFUSED,
            ),
        ),
        # After the try, a failure is not the clause's to take.
        (
            Draft("a", TRIED.states, {"a": (CLAUSE,)}),
            (
                Draft("a", TRIED.states, {"a": (CLAUSE,)}),
                [Refusal("fold_into_catching_tasks", Reject.OTHER_HANDLERS)],
            ),
        ),
    ],
)
def test_fold_into_catching_tasks(draft, expected):
    assert fold_into_catching_tasks(draft) == expected


@pytest.mark.parametrize(
    ("draft", "led", "expected"),
    [
        (
            Draft("a", TRIED.states, IN_TRY),
            LED,
            {"Type": "Pass", "Assign": {"m": RESULT_PLUS}, "Next": "d"},
        ),
        # A value that cannot fail gives the Catch nothing to take.
        (
            Draft(
                "a", {"a": TASK, "b": {**AFTER, "Assign": {"m": N}}}, {"a": (CLAUSE,)}
            ),
            LED,
            {"Type": "Pass", "Assign": {"m": RESULT}, "Next": "d"},
        ),
        # A Catch for the call's errors takes no failure of an expression.
        (
            Draft(
                "a", {"a": {**TASK, "Catch": [CALL_ONLY]}, "b": AFTER}, {"a": (CLAUSE,)}
            ),
            LED,
            {"Type": "Pass", "Assign": {"m": RESULT_PLUS}, "Next": "d"},
        ),
        (Draft("a", TRIED.states, {"a": (CLAUSE,)}), LED, Reject.OTHER_HANDLERS),
        # The retrier would call again.
        (
            Draft("a", {"a": {**TASK, "Retry": [RETRY_ALL]}, "b": AFTER}, IN_TRY),
            LED,
            Reject.HANDLER_TAKES_FAILURE,
        ),
        # The except clause reads n, which a failing Assign leaves unassigned.
        (
            Draft("a", {"a": TASK, "b": AFTER, "c": READS_N}, IN_TRY),
            LED,
            Reject.EXPOSES_PARTIAL_ASSIGN,
        ),
        # A catcher leads there too: a Succeed stays for it, a Pass would be
        # written twice.
        (
            Draft(
                "a",
                {"a": {**TASK, "Catch": [{**ALL, "Next": "b"}]}, "b": READS_N},
                IN_TRY,
            ),
            {"b": ["a", "a"]},
            {"Type": "Succeed", "Output": RESULT},
        ),
        (
            Draft(
                "a",
                {"a": {**TASK, "Catch": [{**ALL, "Next": "b"}]}, "b": AFTER},
                IN_TRY,
            ),
            {"b": ["a", "a"]},
            None,
        ),
        # Another state leads there.
        (Draft("a", TRIED.states, IN_TRY), {"b": ["a", "x"]}, None),
        # Not a call, no Catch, an Output of its own, and an end.
        (
            Draft(
                "a", {"a": {"Type": "Wait", "Catch": [], "Next": "b"}, "b": AFTER}, {}
            ),
            LED,
            None,
        ),
        (Draft("a", {"a": {"Type": "Task", "Next": "b"}, "b": AFTER}, {}), LED, None),
        (Draft("a", {"a": {**TASK, "Output": 1}, "b": AFTER}, IN_TRY), LED, None),
        (
            Draft("a", {"a": {"Type": "Task", "Catch": [ALL], "End": True}}, {}),
            LED,
            None,
        ),
        # What follows does something else, or is named.
        (
            Draft("a", {"a": TASK, "b": {"Type": "Wait", "Next": "d"}}, IN_TRY),
            LED,
            None,
        ),
        (Draft("a", {"a": TASK, "b": {**AFTER, "Output": 1}}, IN_TRY), LED, None),
        (
            Draft("a", {"a": TASK, "b": {**AFTER, "sfnx.name": "keep"}}, IN_TRY),
            LED,
            None,
        ),
        (
            Draft("a", {"a": TASK, "b": {"Type": "Fail", "Error": "E"}}, IN_TRY),
            LED,
            None,
        ),
        # A value that reads its own state's input.
        (
            Draft(
                "a",
                {"a": TASK, "b": {**AFTER, "Assign": {"m": js("$states.input")}}},
                IN_TRY,
            ),
            LED,
            Reject.STATE_CONTEXT_CHANGES,
        ),
    ],
)
def test_read_in_the_call(draft, led, expected):
    assert read_in_the_call(draft, "a", led) == expected


@pytest.mark.parametrize(
    ("draft", "moved", "expected"),
    [
        (
            Draft("a", {"a": {**TASK, "Comment": "one"}, "b": AFTER, "c": DONE}),
            {"Type": "Pass", "Comment": "two", "Assign": {"n": 1, "m": 2}, "Next": "d"},
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Task",
                        "Assign": {"n": 1, "m": 2},
                        "Catch": [ALL],
                        "Next": "d",
                        "Comment": "one\ntwo",
                    },
                    "c": DONE,
                },
            ),
        ),
        # A catcher still leads to the Succeed.
        (
            Draft("a", {"a": {**TASK, "Catch": [{**ALL, "Next": "b"}]}, "b": READS_N}),
            {"Type": "Succeed", "Output": RESULT},
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Task",
                        "Assign": {"n": RESULT},
                        "Catch": [{**ALL, "Next": "b"}],
                        "Output": RESULT,
                        "End": True,
                    },
                    "b": READS_N,
                },
            ),
        ),
    ],
)
def test_with_next_folded(draft, moved, expected):
    assert with_next_folded(draft, "a", moved) == expected


@pytest.mark.parametrize(
    ("task", "following", "expected"),
    [
        (TASK, AFTER, {"Type": "Pass", "Assign": {"m": RESULT_PLUS}, "Next": "d"}),
        (
            TASK,
            {"Type": "Succeed", "Comment": "{% $n %}", "Output": {"Comment": N}},
            {"Type": "Succeed", "Comment": "{% $n %}", "Output": {"Comment": RESULT}},
        ),
        (
            {"Type": "Task", "Assign": {"n": RESULT}},
            {"Type": "Succeed", "Output": js("$states.context.State.Name")},
            Reject.STATE_CONTEXT_CHANGES,
        ),
        # Evaluated in the state's Assign and once more.
        (
            {"Type": "Task", "Assign": {"n": RANDOM}},
            AFTER,
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        # The Pass assigns n again, so it is evaluated there alone.
        (
            {"Type": "Task", "Assign": {"n": RANDOM}},
            {"Type": "Pass", "Assign": {"n": PLUS}, "Next": "d"},
            {
                "Type": "Pass",
                "Assign": {
                    "n": js("($random()) + 1", "random", WRITTEN, NUM, defined=True)
                },
                "Next": "d",
            },
        ),
        (
            {"Type": "Task", "Assign": {"n": ["{% $x %}"]}},
            AFTER,
            Reject.UNRESOLVED_READ,
        ),
        (TASK, {"Type": "Succeed", "Output": js("$n = '$n'")}, Reject.NAME_CAPTURE),
    ],
)
def test_read_after_a_call(task, following, expected):
    assert read_after_a_call(task, following) == expected


@pytest.mark.parametrize(
    ("own", "following", "expected"),
    [
        ({"n": RESULT}, {"Assign": {"m": N, "k": M}}, {"n", "m"}),
        # A value written in the source does not fail.
        ({"n": RESULT}, {"Assign": {"m": 1}}, set()),
        ({"n": RESULT}, {"Assign": {"m": 1, "k": M}}, {"n", "m"}),
        ({"n": RESULT}, {"Output": N}, {"n"}),
        ({"n": RESULT}, {"Output": "done"}, set()),
        ({}, {"Assign": {"m": N}}, set()),
    ],
)
def test_assigned_before_failures(own, following, expected):
    assert assigned_before_failures(own, following) == expected


GONE: State = {"Type": "Pass", "Comment": "why", "Next": "c"}
COMMENTED: State = {"Type": "Pass", "Comment": "why"}
OPENING: State = {"Type": "Pass", "Assign": {"n": INPUT}, "Next": "b"}
READING_INPUT = js("$states.context.Execution.Input.n + 1", "states", WRITTEN, NUM)


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        # The Task reads the input itself, and assigns what is read later.
        (
            Draft(
                "a",
                {
                    "a": {**OPENING, "Comment": "why"},
                    "b": {"Type": "Task", "Arguments": {"n": N}, "Next": "c"},
                    "c": READS_N,
                },
            ),
            (
                Draft(
                    "b",
                    {
                        "b": {
                            "Type": "Task",
                            "Comment": "why",
                            "Arguments": {"n": INPUT},
                            "Assign": {"n": INPUT},
                            "Next": "c",
                        },
                        "c": READS_N,
                    },
                ),
                NONE_REFUSED,
            ),
        ),
        # Each way out of a Choice assigns it.
        (
            Draft(
                "a",
                {
                    "a": OPENING,
                    "b": {
                        "Type": "Choice",
                        "Choices": [{"Condition": X, "Next": "c"}],
                        "Assign": {"n": 0},
                        "Default": "c",
                    },
                    "c": READS_N,
                },
            ),
            (
                Draft(
                    "b",
                    {
                        "b": {
                            "Type": "Choice",
                            "Choices": [
                                {"Condition": X, "Assign": {"n": INPUT}, "Next": "c"}
                            ],
                            "Assign": {"n": 0},
                            "Default": "c",
                        },
                        "c": READS_N,
                    },
                    {"b": ()},
                ),
                NONE_REFUSED,
            ),
        ),
        # A Catch would take the failure of a key the input lacks.
        (
            Draft("a", {"a": OPENING, "b": {**TASK, "Next": "c"}, "c": READS_N}),
            (
                Draft("a", {"a": OPENING, "b": {**TASK, "Next": "c"}, "c": READS_N}),
                [Refusal("fold_start", Reject.HANDLER_TAKES_FAILURE)],
            ),
        ),
        (Draft("a", {"a": DONE}), (Draft("a", {"a": DONE}), NONE_REFUSED)),
    ],
)
def test_fold_start(draft, expected):
    assert fold_start(draft) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {"Type": "Pass", "Comment": "{% $n %}", "Assign": {"Comment": N}},
            {"Type": "Pass", "Comment": "{% $n %}", "Assign": {"Comment": M}},
        ),
        (
            {"Type": "Parallel", "Branches": [{"States": {"p": READS_N}}]},
            {
                "Type": "Parallel",
                "Branches": [{"States": {"p": {"Type": "Succeed", "Output": M}}}],
            },
        ),
    ],
)
def test_read_in(state, expected):
    assert read_in(state, READ_AS_M) == expected


@pytest.mark.parametrize(
    ("part", "taken", "expected"),
    [
        (
            {"Next": "c", "Assign": {"m": 1}},
            {"n": 2},
            {"Next": "c", "Assign": {"n": 2, "m": 1}, "Comment": "why"},
        ),
        # What the part assigns itself is assigned later.
        (
            {"Next": "c", "Assign": {"n": 1}},
            {"n": 2},
            {"Next": "c", "Assign": {"n": 1}, "Comment": "why"},
        ),
        ({"Next": "c"}, {}, {"Next": "c"}),
    ],
)
def test_assigning(part, taken, expected):
    assert assigning(part, taken, COMMENTED) == expected


def definition(state: State, **others: State) -> State:
    """A machine whose Pass assigns n of the input, before a state."""
    return {"StartAt": "a", "States": {"a": OPENING, "b": state, **others}}


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            definition({"Type": "Task", "Arguments": {"n": N}, "Next": "c"}, c=READS_N),
            ({"n": INPUT}, {"n": [0]}),
        ),
        # A value read nowhere is still evaluated once.
        (
            definition({"Type": "Wait", "Seconds": 1, "End": True}),
            ({"n": INPUT}, {"n": [0]}),
        ),
        (
            definition({"Type": "Choice", "Choices": [{}, {}], "Default": "c"}),
            ({"n": INPUT}, {"n": [0, 1, 2]}),
        ),
        # A Task whose Catch takes such a failure, or whose retrier does.
        (definition(TASK), Reject.HANDLER_TAKES_FAILURE),
        (
            definition({"Type": "Task", "Retry": [RETRY_ALL], "End": True}),
            Reject.HANDLER_TAKES_FAILURE,
        ),
        (
            definition({"Type": "Task", "Catch": [CALL_ONLY], "End": True}),
            ({"n": INPUT}, {"n": [0, 1]}),
        ),
        # A value that may fail: branches would run for nothing, and a Succeed
        # would not evaluate it.
        (definition({"Type": "Parallel", "Branches": [], "End": True}), None),
        (definition(DONE), None),
        (
            {
                "StartAt": "a",
                "States": {"a": {**OPENING, "Assign": {"n": 1}}, "b": READS_N},
            },
            ({"n": ONE}, {"n": []}),
        ),
        # Branches read a value of the source, and no other.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {**OPENING, "Assign": {"n": 1}},
                    "b": {"Type": "Parallel", "Branches": [{"States": {"p": READS_N}}]},
                },
            },
            ({"n": ONE}, {"n": [0]}),
        ),
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {**OPENING, "Assign": {"n": X}},
                    "b": {"Type": "Parallel", "Branches": [{"States": {"p": READS_N}}]},
                },
            },
            None,
        ),
        # Another Pass, a loop back to the start, and another way to the state.
        (definition({"Type": "Pass", "Assign": {"m": N}, "End": True}), None),
        (definition({"Type": "Wait", "Next": "a"}), None),
        (
            definition({"Type": "Wait", "Next": "c"}, c={"Type": "Wait", "Next": "b"}),
            None,
        ),
        # No Pass that only assigns.
        ({"StartAt": "a", "States": {"a": {**OPENING, "Output": 1}}}, None),
        ({"StartAt": "a", "States": {"a": {"Type": "Pass", "Next": "b"}}}, None),
        (
            {
                "StartAt": "a",
                "States": {"a": {**OPENING, "Assign": {"n": ["{% $x %}"]}}},
            },
            None,
        ),
        (
            {
                "StartAt": "a",
                "States": {"a": {**OPENING, "Assign": {"n": js("$eval($s)", "s")}}},
            },
            None,
        ),
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {**OPENING, "Assign": {"n": js("$states.context.State.Name")}}
                },
            },
            Reject.STATE_CONTEXT_CHANGES,
        ),
        (
            definition({"Type": "Wait", "Seconds": js("$n > '$n'"), "End": True}),
            Reject.NAME_CAPTURE,
        ),
        # A random number the Wait reads and the state after it too, and the
        # time read before the wait and assigned after it.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {**OPENING, "Assign": {"n": RANDOM}},
                    "b": {"Type": "Wait", "Seconds": N, "Next": "c"},
                    "c": READS_N,
                },
            },
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {**OPENING, "Assign": {"n": NOW}},
                    "b": {"Type": "Wait", "Seconds": 1, "Next": "c"},
                    "c": READS_N,
                },
            },
            Reject.CROSSES_EFFECT,
        ),
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {**OPENING, "Assign": {"n": RANDOM}},
                    "b": {"Type": "Wait", "Seconds": N, "End": True},
                },
            },
            ({"n": RANDOM}, {"n": []}),
        ),
    ],
)
def test_start_values(given, expected):
    assert start_values(given) == expected


ROUND: State = {"Type": "Pass", "Assign": {"m": 0}, "Next": "c"}


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        # Both ways into the body of a loop.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "b"},
                    "b": ROUND,
                    "c": {
                        "Type": "Choice",
                        "Choices": [{"Condition": X, "Next": "b"}],
                        "Default": "d",
                    },
                    "d": DONE,
                },
            ),
            (
                Draft(
                    "a",
                    {
                        "a": {"Type": "Wait", "Assign": {"m": 0}, "Next": "c"},
                        "c": {
                            "Type": "Choice",
                            "Choices": [
                                {"Condition": X, "Assign": {"m": 0}, "Next": "c"}
                            ],
                            "Default": "d",
                        },
                        "d": DONE,
                    },
                    {"a": (), "c": ()},
                ),
                NONE_REFUSED,
            ),
        ),
        # The Catch of the Task would take a failure of n + 1.
        (
            Draft("a", {"a": TASK, "b": AFTER, "c": DONE, "d": DONE}),
            (
                Draft("a", {"a": TASK, "b": AFTER, "c": DONE, "d": DONE}),
                [Refusal("spread_passes", Reject.HANDLER_TAKES_FAILURE)],
            ),
        ),
    ],
)
def test_spread_passes(draft, expected):
    assert spread_passes(draft) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (OPENING, True),
        ({"Type": "Pass", "Comment": "why", "Next": "b"}, True),
        ({"Type": "Pass", "Assign": {"n": 1}, "End": True}, False),
        ({**OPENING, "Output": 1}, False),
        ({**OPENING, "sfnx.name": "keep"}, False),
        ({"Type": "Wait", "Next": "b"}, False),
    ],
)
def test_only_assigns(state, expected):
    assert only_assigns(state) is expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            Draft(
                "a",
                {"a": {"Type": "Wait", "Assign": {"n": 1}, "Next": "b"}, "b": AFTER},
            ),
            {("a", 0): {"n": 1, "m": TWO}},
        ),
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Choice", "Choices": [{"Next": "b"}], "Default": "b"},
                    "b": ROUND,
                },
            ),
            {("a", 0): {"m": 0}, ("a", 1): {"m": 0}},
        ),
        (Draft("a", {"a": TASK, "b": AFTER}), [Reject.HANDLER_TAKES_FAILURE]),
        # Not where one of the ways cannot.
        (
            Draft("a", {"a": TASK, "b": AFTER, "c": {"Type": "Wait", "Next": "b"}}),
            [Reject.HANDLER_TAKES_FAILURE],
        ),
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "b"},
                    "b": {**AFTER, "Assign": {"m": js("$states.input", "states")}},
                },
            ),
            [Reject.STATE_CONTEXT_CHANGES],
        ),
        # The start, a loop of one, no such Pass, and $eval.
        (Draft("b", {"b": AFTER}), []),
        (Draft("a", {"a": {"Next": "b"}, "b": {**AFTER, "Next": "b"}}), []),
        (Draft("a", {"a": {"Type": "Wait", "Next": "b"}, "b": DONE}), []),
        (Draft("a", {"a": {"Next": "b"}, "b": {"Type": "Pass", "Next": "c"}}), []),
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Next": "b"},
                    "b": {**AFTER, "Assign": {"m": js("$eval($s)", "s")}},
                },
            ),
            [],
        ),
        # Nothing leads to it.
        (Draft("a", {"a": DONE, "b": AFTER}), []),
    ],
)
def test_ways_holding(draft, expected):
    assert ways_holding(draft, "b") == expected


@pytest.mark.parametrize(
    ("draft", "held", "expected"),
    [
        (
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {"Condition": X, "Next": "b"},
                            {"Condition": X, "Next": "c"},
                        ],
                        "Default": "b",
                    },
                    "b": {**ROUND, "Comment": "why"},
                    "c": DONE,
                },
                {"a": (CLAUSE,)},
            ),
            {("a", 0): {"m": 1}, ("a", 1): {"m": 2}},
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {
                                "Condition": X,
                                "Assign": {"m": 2},
                                "Next": "c",
                                "Comment": "why",
                            },
                            {"Condition": X, "Next": "c"},
                        ],
                        "Assign": {"m": 1},
                        "Default": "c",
                        "Comment": "why",
                    },
                    "c": DONE,
                },
                {"a": ()},
            ),
        ),
    ],
)
def test_with_pass_spread(draft, held, expected):
    assert with_pass_spread(draft, "b", held) == expected


@pytest.mark.parametrize(
    ("part", "values", "expected"),
    [
        (
            {"Type": "Wait", "Comment": "one", "Next": "b"},
            {"m": 1},
            {
                "Type": "Wait",
                "Comment": "one\nwhy",
                "Assign": {"m": 1},
                "Next": "c",
            },
        ),
        (
            {"Choices": [], "Default": "b"},
            {"m": 1},
            {"Choices": [], "Assign": {"m": 1}, "Default": "c", "Comment": "why"},
        ),
        ({"Next": "d"}, None, {"Next": "d"}),
    ],
)
def test_led_past(part, values, expected):
    assert led_past(part, GONE, values) == expected


WAIT: State = {"Type": "Wait", "Assign": {"n": TWO, "k": M}, "Next": "b"}


@pytest.mark.parametrize(
    ("holder", "owner", "assign", "codes", "expected"),
    [
        # n + 1 with the 2 the way assigns is written as 3.
        (WAIT, WAIT, {"m": PLUS}, ["$n + 1"], {"n": TWO, "k": M, "m": THREE}),
        # A name both assign holds the Pass's value.
        (WAIT, WAIT, {"n": PLUS}, ["$n + 1"], {"k": M, "n": THREE}),
        (WAIT, WAIT, {"s": S}, ["$s"], {"n": TWO, "k": M, "s": S}),
        # A catcher holds what its state's own Assign could not.
        (TASK, TASK, {"m": FAILING}, ["$number($s)"], Reject.HANDLER_TAKES_FAILURE),
        (
            ALL,
            TASK,
            {"m": FAILING},
            ["$number($s)"],
            {"m": js("$number($s)", "number s", WRITTEN, NUM, defined=True)},
        ),
        (TASK, TASK, {"m": 1}, [], {"n": RESULT, "m": 1}),
        (
            {"Assign": {"n": ["{% $x %}"]}, "Next": "b"},
            WAIT,
            {"m": N},
            ["$n"],
            Reject.UNRESOLVED_READ,
        ),
        # A value that may be undefined would pass through $type().
        (
            {"Assign": {"n": MISSING}, "Next": "b"},
            WAIT,
            {"n": js("$type($n)", "n")},
            ["$type($n)"],
            None,
        ),
        (
            {"Assign": {"n": RANDOM}, "Next": "b"},
            WAIT,
            {"m": N},
            ["$n"],
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        (
            {"Assign": {"n": ONE}, "Next": "b"},
            WAIT,
            {"m": js("$n & '$n'", "n")},
            ["$n & '$n'"],
            Reject.NAME_CAPTURE,
        ),
        (
            {"Assign": {"n": RANDOM}, "Next": "b"},
            WAIT,
            {"n": PLUS},
            ["$n + 1"],
            {"n": js("($random()) + 1", "random", WRITTEN, NUM, defined=True)},
        ),
        (
            {"Assign": {"n": RANDOM}, "Next": "b"},
            WAIT,
            {"n": js("[$n, $n]", "n")},
            ["[$n, $n]"],
            Reject.CHANGES_EVALUATION_COUNT,
        ),
        ({"Assign": {"n": FAILING}, "Next": "b"}, WAIT, {"n": 5}, [], {"n": 5}),
    ],
)
def test_way_assign(holder, owner, assign, codes, expected):
    assert way_assign(holder, owner, assign, codes) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Task",
                        "Arguments": {"n": js("(2 - 2) * -1")},
                        "Catch": [{**ALL, "Assign": {"m": js("1 + 1")}}],
                        "End": True,
                    }
                },
                IN_TRY,
            ),
            (
                Draft(
                    "a",
                    {
                        "a": {
                            "Type": "Task",
                            "Arguments": {"n": 0},
                            "Catch": [{**ALL, "Assign": {"m": TWO}}],
                            "End": True,
                        }
                    },
                    IN_TRY,
                ),
                NONE_REFUSED,
            ),
        ),
    ],
)
def test_fold_constants(draft, expected):
    assert fold_constants(draft) == expected


@pytest.mark.parametrize(
    ("part", "expected"),
    [
        (
            {"Condition": js("1 = 1"), "Assign": {"n": js("1 + 1")}, "Next": "b"},
            {"Condition": js("1 = 1"), "Assign": {"n": TWO}, "Next": "b"},
        ),
    ],
)
def test_folded_part(part, expected):
    assert folded_part(part) == expected


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("Output", js("1 + 1"), TWO),
        ("Assign", {"Comment": js("1 + 1"), "n": N}, {"Comment": TWO, "n": N}),
        ("Seconds", js("1 + 1"), TWO),
        # A Fail takes a string.
        ("Error", js("true ? 'a' : 'b'"), text("a", "'a'")),
        ("Cause", js("1 + 1"), js("1 + 1")),
        # What is folded by itself, or not at all.
        ("Condition", js("1 = 1"), js("1 = 1")),
        ("Branches", [js("1 + 1")], [js("1 + 1")]),
        ("Comment", "{% 1 + 1 %}", "{% 1 + 1 %}"),
        ("Retry", [js("1 + 1")], [js("1 + 1")]),
    ],
)
def test_folded_field(key, value, expected):
    assert folded_field(key, value) == expected


@pytest.mark.parametrize(
    ("leaf", "kinds", "expected"),
    [
        (
            replace(js("1 + 1"), defines=5, excepts=frozenset({("a", 0)})),
            (object,),
            replace(TWO, defines=5, excepts=frozenset({("a", 0)})),
        ),
        ("{% 1 + 1 %}", (object,), 2),
        (N, (object,), N),
        (js("1 + 1"), (str,), js("1 + 1")),
        (
            replace(READING, template=[N, js("1 + 1")]),
            (object,),
            replace(READING, template=[N, 2]),
        ),
    ],
)
def test_folded_whole(leaf, kinds, expected):
    assert folded_whole(leaf, kinds) == expected


@pytest.mark.parametrize(
    ("leaf", "kinds", "expected"),
    [
        ("{% 1 + 1 %}", (object,), 2),
        ("{% true ? 'a' : 'b' %}", (str,), "a"),
        ("{% 1 + 1 %}", (str,), "{% 1 + 1 %}"),
        # Inside an object any kind will do.
        ({"a": ["{% 1 + 1 %}", N, None]}, (str,), {"a": [2, N, None]}),
        # One that fails, one that is another each time, and one that reads as
        # an expression when it is written out.
        ("{% 1 + 'a' %}", (object,), "{% 1 + 'a' %}"),
        ("{% $random() %}", (object,), "{% $random() %}"),
        ("{% true ? '1 %}' : 2 %}", (object,), "{% true ? '1 %}' : 2 %}"),
        ("text", (object,), "text"),
    ],
)
def test_folded(leaf, kinds, expected):
    assert folded(leaf, kinds) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"a": ["{% x"]}, True),
        ("x %}", True),
        ("a {% b %} c", False),
        ({"{% x %}": 1}, False),
        ([1, None, True], False),
    ],
)
def test_reads_as_expression(value, expected):
    assert reads_as_expression(value) is expected


@pytest.mark.parametrize(
    ("state", "values", "expected"),
    [
        ({"Type": "Task", "Next": "b"}, [FAILING], True),
        (TASK, [FAILING], Reject.HANDLER_TAKES_FAILURE),
        (TASK, [N], True),
        ({"Type": "Choice", "Choices": []}, [FAILING], True),
        ({"Type": "Wait", "Seconds": 1}, [FAILING], True),
        ({"Type": "Pass"}, [N], False),
        # A Succeed has no Assign, and a Map runs before its Assign.
        (DONE, [N], True),
        (DONE, [FAILING], False),
        ({"Type": "Map"}, [N], True),
        ({"Type": "Map"}, [MISSING], False),
    ],
)
def test_may_hold(state, values, expected):
    assert may_hold(state, values) is expected


@pytest.mark.parametrize(
    ("states", "name", "values", "expected"),
    [
        (
            {"a": {"Type": "Wait", "Seconds": 1, "Next": "b"}, "b": READS_N},
            "a",
            {"n": RANDOM, "m": RANDOM, "x": M},
            {"n": [0], "m": [], "x": [0]},
        ),
        # Only the way that leads to the state that reads it.
        (
            {
                "a": {
                    "Type": "Choice",
                    "Choices": [{"Condition": True, "Next": "b"}],
                    "Default": "c",
                },
                "b": READS_N,
                "c": DONE,
            },
            "a",
            {"n": RANDOM},
            {"n": [1]},
        ),
        ({"a": DONE}, "a", {}, {}),
    ],
)
def test_kept_by(states, name, values, expected):
    assert kept_by(states, states[name], values) == expected
