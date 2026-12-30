"""How a local run goes through a definition: what each field takes, which
state comes next, and what a retrier or a catcher takes, as the Amazon States
Language says it and as Step Functions gave it (measured)."""

import jsonata
import pytest
from jsonata.utils import Utils

from sfnx.testing_logic import (
    Call,
    Ended,
    Failure,
    Moved,
    Source,
    Started,
    Wait,
    after,
    assign_and_output,
    assigning,
    attempts_made,
    batches,
    branch_input,
    caught_by,
    condition,
    context_object,
    error_of,
    error_output,
    exceeded,
    exceeds,
    execution_text,
    fail_texts,
    failed_items,
    failed_with,
    first_matching,
    formatted,
    frame_of,
    functions_given,
    is_distributed,
    item_frame,
    limited,
    map_items,
    map_limit,
    map_limits,
    map_results,
    matches,
    offset_date_time,
    otherwise,
    over_share,
    picked,
    query_failure,
    result_of,
    retrying,
    settling,
    share,
    shown,
    singles,
    source_of,
    text,
    unanswered,
    unselected,
    wait_of,
    waits_for,
    whole,
    with_field,
    writer_result,
    written,
)

LAMBDA = "arn:aws:states:::lambda:invoke"
QUERY = "States.QueryEvaluationError"
NULL = Utils.NULL_VALUE
THEN = "2026-01-01T00:00:00.000Z"
CALL = Call("t", LAMBDA, {"FunctionName": "f"})
UPPERCASE = jsonata.Jsonata("$uppercase").evaluate(None)
CYCLE: list[object] = []
CYCLE.append(CYCLE)
# A number of more digits than Python writes.
HUGE = 10**5000
# The Context Object with the placeholders docs/testing.md lists.
EXECUTION = {
    "Id": "arn:aws:states:us-east-1:123456789012:execution:machine:execution",
    "Input": {"id": 1},
    "Name": "execution",
    "RoleArn": "arn:aws:iam::123456789012:role/machine",
    "StartTime": THEN,
    "RedriveCount": 0,
}
MACHINE = {
    "Id": "arn:aws:states:us-east-1:123456789012:stateMachine:machine",
    "Name": "machine",
}
STARTED = Started({"id": 1}, THEN)
ORDERS = [{"order_id": "0"}, {"order_id": "1"}, {"order_id": "2"}]
EXCEEDED = "The specified tolerated failure threshold was exceeded"


@pytest.mark.parametrize(
    ("functions", "expected"),
    [(None, {}), ({}, {}), ({"now": "f", "uuid": "g"}, {"now": "f", "uuid": "g"})],
)
def test_functions_given(functions, expected):
    assert functions_given(functions) == expected


@pytest.mark.parametrize(
    ("states", "calls", "output", "error", "cause", "expected"),
    [
        ((), (), None, None, None, "Execution(states=(), calls=(), output=None)"),
        (
            ("t", "é"),
            (CALL,),
            {"a": [None, "b"]},
            None,
            None,
            (
                "Execution(states=('t', 'é'), calls=(Call(state='t',"
                " resource='arn:aws:states:::lambda:invoke',"
                " arguments={'FunctionName': 'f'}),), output={'a': [None, 'b']})"
            ),
        ),
        # A failed one has no output to show.
        (
            ("t",),
            (),
            1,
            "E",
            "why",
            "Execution(states=('t',), calls=(), error='E', cause='why')",
        ),
        (
            (),
            (),
            None,
            "",
            None,
            "Execution(states=(), calls=(), error='', cause=None)",
        ),
        # What Python does not write is told by its type.
        ((), (), [HUGE], None, None, "Execution(states=(), calls=(), output=a list)"),
    ],
)
def test_execution_text(states, calls, output, error, cause, expected):
    assert execution_text(states, calls, output, error, cause) == expected


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (None, (None, None)),
        (Failure("E", "why"), ("E", "why")),
        (Failure("States.Timeout"), ("States.Timeout", "")),
        (Failure("E", None), ("E", None)),
        (Failure("", ""), ("", "")),
    ],
)
def test_error_of(failure, expected):
    assert error_of(failure) == expected


@pytest.mark.parametrize(
    ("state", "resource", "expected"),
    [
        (
            "Charge",
            LAMBDA,
            ValueError(
                "Charge calls arn:aws:states:::lambda:invoke, and run() was given"
                " no tasks"
            ),
        ),
    ],
)
def test_unanswered(state, resource, expected):
    assert repr(unanswered(state, resource)) == repr(expected)


@pytest.mark.parametrize(
    ("cause", "expected"),
    [("why", Failure(QUERY, "why")), ("", Failure(QUERY, ""))],
)
def test_query_failure(cause, expected):
    assert repr(query_failure(cause)) == repr(expected)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "null"),
        (True, "true"),
        (1.5, "1.5"),
        ('a"', '"a\\""'),
        ({"a": [None, 1]}, '{"a": [null, 1]}'),
        # What JSON has no text for.
        (b"a", "\"b'a'\""),
        ({(1, 2): 1}, "a dict"),
        (CYCLE, "a list"),
    ],
)
def test_shown(value, expected):
    assert shown(value) == expected


@pytest.mark.parametrize(
    ("code", "result", "expected"),
    [
        ("$x", 0, 0),
        ("$x", "", ""),
        ("$x", False, False),
        ("$x", [], []),
        # JSONata's null is JSON's, and what is undefined fails the field.
        ("$x", NULL, None),
        ("$x", {"a": [NULL, 1]}, {"a": [None, 1]}),
        ("$none", None, Failure(QUERY, "$none is undefined")),
        (
            "$uppercase",
            UPPERCASE,
            Failure(QUERY, "$uppercase returned an unsupported result type"),
        ),
        (
            "[{'a': $f}]",
            [{"a": UPPERCASE}],
            Failure(QUERY, "[{'a': $f}] returned an unsupported result type"),
        ),
        # Nested deeper than Python goes.
        (
            "$x",
            CYCLE,
            Failure(QUERY, "$x: maximum recursion depth exceeded"),
        ),
    ],
)
def test_result_of(code, result, expected):
    assert repr(result_of(code, result)) == repr(expected)


@pytest.mark.parametrize(
    ("errors", "error", "expected"),
    [
        (["Oops"], "Oops", True),
        (["No", "Oops"], "Oops", True),
        (["No"], "Oops", False),
        ([], "Oops", False),
        # Error names are case-sensitive.
        (["oops"], "Oops", False),
        (["States.All"], "Oops", False),
        (["States.ALL"], "Oops", True),
        (["States.ALL"], "States.Timeout", True),
        (["States.ALL"], QUERY, True),
        (["States.ALL"], "States.DataLimitExceeded", True),
        (["States.TaskFailed"], "Oops", True),
        (["States.TaskFailed"], "States.TaskFailed", True),
        (["States.TaskFailed"], "States.DataLimitExceeded", True),
        (["States.TaskFailed"], "States.timeout", True),
        (["States.TaskFailed"], "States.Timeout", False),
        (["States.TaskFailed"], QUERY, False),
        (["States.TaskFailed", "States.Timeout"], "States.Timeout", True),
        (["States.TaskFailed", QUERY], QUERY, True),
        # Nothing catches States.Runtime, its own name either.
        (["States.ALL"], "States.Runtime", False),
        (["States.Runtime"], "States.Runtime", False),
        (["States.TaskFailed"], "States.Runtime", False),
    ],
)
def test_matches(errors, error, expected):
    assert matches(errors, error) is expected


@pytest.mark.parametrize(
    ("entries", "error", "expected"),
    [
        ([], "A", None),
        ([{"ErrorEquals": ["A"]}], "A", 0),
        ([{"ErrorEquals": ["A"]}], "B", None),
        # In the order they are listed, the first that matches takes it.
        ([{"ErrorEquals": ["B"]}, {"ErrorEquals": ["C", "A"]}], "A", 1),
        ([{"ErrorEquals": ["States.ALL"]}, {"ErrorEquals": ["A"]}], "A", 0),
        ([{"ErrorEquals": ["States.ALL"]}], "States.Runtime", None),
        ([{"Next": "a"}], "A", KeyError("ErrorEquals")),
        ([{"ErrorEquals": None}], "A", KeyError("ErrorEquals")),
        ([{"ErrorEquals": 1}, {"ErrorEquals": ["A"]}], "A", KeyError("ErrorEquals")),
        ([{"ErrorEquals": ["A"]}, {"ErrorEquals": 1}], "A", 0),
    ],
)
def test_first_matching(entries, error, expected):
    assert repr(first_matching(entries, error)) == repr(expected)


@pytest.mark.parametrize(
    ("retriers", "retries", "error", "expected"),
    [
        ([], {}, "A", None),
        ([{"ErrorEquals": ["A"]}], {}, "B", None),
        # Three attempts where MaxAttempts is left out.
        ([{"ErrorEquals": ["A"]}], {}, "A", {0: 1}),
        ([{"ErrorEquals": ["A"]}], {0: 2}, "A", {0: 3}),
        ([{"ErrorEquals": ["A"]}], {0: 3}, "A", None),
        ([{"ErrorEquals": ["A"], "MaxAttempts": 0}], {}, "A", None),
        ([{"ErrorEquals": ["A"], "MaxAttempts": 1}], {}, "A", {0: 1}),
        ([{"ErrorEquals": ["A"], "MaxAttempts": 1}], {0: 1}, "A", None),
        ([{"ErrorEquals": ["A"], "MaxAttempts": 2.0}], {0: 1}, "A", {0: 2}),
        # Each retrier counts its own.
        (
            [{"ErrorEquals": ["A"]}, {"ErrorEquals": ["B"]}],
            {0: 3},
            "B",
            {0: 3, 1: 1},
        ),
        # A later one that matches does not go on where the first is used up.
        (
            [{"ErrorEquals": ["A"], "MaxAttempts": 1}, {"ErrorEquals": ["States.ALL"]}],
            {0: 1},
            "A",
            None,
        ),
        ([{"MaxAttempts": 1}], {}, "A", KeyError("ErrorEquals")),
        (
            [{"ErrorEquals": ["A"], "MaxAttempts": "2"}],
            {},
            "A",
            TypeError('MaxAttempts is "2", not a number'),
        ),
    ],
)
def test_retrying(retriers, retries, error, expected):
    assert repr(retrying(retriers, retries, error)) == repr(expected)


@pytest.mark.parametrize(
    ("catchers", "error", "expected"),
    [
        ([], "A", None),
        ([{"ErrorEquals": ["A"], "Next": "a"}], "B", None),
        (
            [
                {"ErrorEquals": ["A"], "Next": "a"},
                {"ErrorEquals": ["States.ALL"], "Next": "b"},
            ],
            "A",
            {"ErrorEquals": ["A"], "Next": "a"},
        ),
        (
            [
                {"ErrorEquals": ["A"], "Next": "a"},
                {"ErrorEquals": ["States.ALL"], "Next": "b"},
            ],
            "B",
            {"ErrorEquals": ["States.ALL"], "Next": "b"},
        ),
        ([{"Next": "a"}], "A", KeyError("ErrorEquals")),
    ],
)
def test_caught_by(catchers, error, expected):
    assert repr(caught_by(catchers, error)) == repr(expected)


@pytest.mark.parametrize(
    ("started", "name", "state", "retries", "expected"),
    [
        (
            STARTED,
            "s",
            {"Type": "Pass"},
            0,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "s"},
            },
        ),
        # A Task, a Parallel and a Map count their retries, and a request
        # that waits for no answer has no token.
        (
            STARTED,
            "é",
            {"Type": "Task", "Resource": "arn:aws:states:::states:startExecution"},
            0,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "é", "RetryCount": 0},
            },
        ),
        (
            STARTED,
            "s",
            {"Type": "Parallel"},
            2,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "s", "RetryCount": 2},
            },
        ),
        (
            STARTED,
            "s",
            {"Type": "Map"},
            1,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "s", "RetryCount": 1},
            },
        ),
        (
            STARTED,
            "s",
            {"Type": "Task", "Resource": "arn:aws:states:::sqs:x.waitForTaskToken"},
            0,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "s", "RetryCount": 0},
                "Task": {"Token": "token"},
            },
        ),
        (
            STARTED,
            "s",
            {"Type": "Task", "Resource": "arn:aws:states:::glue:startJobRun.sync"},
            0,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "s", "RetryCount": 0},
                "Task": {"Token": "token"},
            },
        ),
        (
            STARTED,
            "s",
            {"Type": "Task", "Resource": "arn:aws:states:::states:x.sync:2"},
            0,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "s", "RetryCount": 0},
                "Task": {"Token": "token"},
            },
        ),
        (
            STARTED,
            "s",
            {"Resource": None},
            0,
            {
                "Execution": EXECUTION,
                "StateMachine": MACHINE,
                "State": {"EnteredTime": THEN, "Name": "s"},
            },
        ),
    ],
)
def test_context_object(started, name, state, retries, expected):
    assert context_object(started, name, state, retries) == expected


@pytest.mark.parametrize(
    ("started", "name", "state", "state_input", "retries", "expected"),
    [
        # The input of the state is not that of the execution.
        (
            STARTED,
            "s",
            {"Type": "Task", "Resource": LAMBDA},
            [2],
            3,
            {
                "input": [2],
                "context": {
                    "Execution": EXECUTION,
                    "StateMachine": MACHINE,
                    "State": {"EnteredTime": THEN, "Name": "s", "RetryCount": 3},
                },
            },
        ),
        (
            STARTED,
            "s",
            {"Type": "Succeed"},
            None,
            0,
            {
                "input": None,
                "context": {
                    "Execution": EXECUTION,
                    "StateMachine": MACHINE,
                    "State": {"EnteredTime": THEN, "Name": "s"},
                },
            },
        ),
    ],
)
def test_frame_of(started, name, state, state_input, retries, expected):
    assert frame_of(started, name, state, state_input, retries) == expected


@pytest.mark.parametrize(
    ("frame", "field", "given", "expected"),
    [
        ({"input": 1}, "result", None, {"input": 1, "result": None}),
        (
            {"input": 1, "context": {}},
            "errorOutput",
            {"Error": "E", "Cause": ""},
            {"input": 1, "context": {}, "errorOutput": {"Error": "E", "Cause": ""}},
        ),
    ],
)
def test_with_field(frame, field, given, expected):
    assert with_field(frame, field, given) == expected


@pytest.mark.parametrize(
    ("variables", "assigned", "expected"),
    [
        ({}, {}, {}),
        ({"x": 1}, {}, {"x": 1}),
        ({"x": 1, "y": 2}, {"y": None, "z": 3}, {"x": 1, "y": None, "z": 3}),
    ],
)
def test_assigning(variables, assigned, expected):
    assert assigning(variables, assigned) == expected


@pytest.mark.parametrize(
    ("retries", "expected"), [({}, 0), ({0: 2}, 2), ({0: 2, 3: 1}, 3)]
)
def test_attempts_made(retries, expected):
    assert attempts_made(retries) == expected


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (Failure("E", "why"), {"Error": "E", "Cause": "why"}),
        (Failure("E"), {"Error": "E", "Cause": ""}),
        # A catcher reads null for a Fail without a Cause.
        (Failure("E", None), {"Error": "E", "Cause": None}),
    ],
)
def test_error_output(failure, expected):
    assert error_output(failure) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Fail"}, {"Error": ""}),
        ({"Type": "Fail", "Error": "E"}, {"Error": "E"}),
        ({"Type": "Fail", "Cause": "why"}, {"Error": "", "Cause": "why"}),
        (
            {"Type": "Fail", "Cause": "", "Error": "{% $e %}", "Comment": "c"},
            {"Error": "{% $e %}", "Cause": ""},
        ),
    ],
)
def test_fail_texts(state, expected):
    assert fail_texts(state) == expected


@pytest.mark.parametrize(
    ("field", "given", "expected"),
    [
        ("Error", "", ""),
        ("Cause", "入力", "入力"),
        ("Cause", "{% x", "{% x"),
        ("Error", None, Failure(QUERY, "Error is null, not a string")),
        ("Cause", True, Failure(QUERY, "Cause is true, not a string")),
        ("Cause", 1.5, Failure(QUERY, "Cause is 1.5, not a string")),
        ("Cause", {"a": []}, Failure(QUERY, 'Cause is {"a": []}, not a string')),
    ],
)
def test_text(field, given, expected):
    assert repr(text(field, given)) == repr(expected)


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        ({"Error": "E", "Cause": "why"}, Failure("E", "why")),
        ({"Error": "E", "Cause": ""}, Failure("E", "")),
        ({"Error": "E"}, Failure("E", None)),
        ({}, Failure("", None)),
    ],
)
def test_failed_with(texts, expected):
    assert repr(failed_with(texts)) == repr(expected)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (True, True),
        (False, False),
        # Nothing else is read as a boolean.
        (None, Failure(QUERY, "None is not a boolean")),
        (0, Failure(QUERY, "0 is not a boolean")),
        (1, Failure(QUERY, "1 is not a boolean")),
        ("true", Failure(QUERY, "'true' is not a boolean")),
        ([True], Failure(QUERY, "[True] is not a boolean")),
        ({}, Failure(QUERY, "{} is not a boolean")),
        ([HUGE], Failure(QUERY, "a list is not a boolean")),
    ],
)
def test_condition(given, expected):
    assert repr(condition(given)) == repr(expected)


@pytest.mark.parametrize(
    ("name", "state", "expected"),
    [
        ("c", {"Choices": [], "Default": "d"}, None),
        ("c", {"Choices": []}, Failure("States.Runtime", "no rule of c matches")),
    ],
)
def test_otherwise(name, state, expected):
    assert repr(otherwise(name, state)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "assigned", "output", "expected"),
    [
        ({"End": True}, {"x": 1}, 2, Ended(2)),
        ({"Next": "b"}, {"x": 1}, 2, Moved("b", {"x": 1}, 2)),
        # An End of false is as none.
        ({"End": False, "Next": "b"}, {}, None, Moved("b", {}, None)),
        ({"End": False}, {}, None, KeyError("Next")),
        ({}, {}, None, KeyError("Next")),
        ({"Next": 1}, {}, None, KeyError("Next")),
    ],
)
def test_after(state, assigned, output, expected):
    assert repr(after(state, assigned, output)) == repr(expected)


@pytest.mark.parametrize(
    ("fields", "keys", "expected"),
    [
        ({}, ["a"], []),
        ({"a": 1, "b": None, "c": 3}, ["b", "a", "d"], [("b", None), ("a", 1)]),
        ({"a": 1}, [], []),
    ],
)
def test_picked(fields, keys, expected):
    assert list(picked(fields, keys).items()) == expected


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"Type": "Pass"}, {}),
        ({"Output": None}, {"Output": None}),
        (
            {"Output": 1, "Next": "a", "Assign": {"x": 2}},
            {"Assign": {"x": 2}, "Output": 1},
        ),
        ({"Assign": [1]}, TypeError("Assign is [1], not an object")),
        ({"Assign": None}, TypeError("Assign is null, not an object")),
        ({"Assign": "{% $x %}"}, TypeError('Assign is "{% $x %}", not an object')),
    ],
)
def test_settling(fields, expected):
    assert repr(settling(fields)) == repr(expected)


@pytest.mark.parametrize(
    ("evaluated", "default", "expected"),
    [
        ({}, "in", ({}, "in")),
        ({"Assign": {"x": 1}}, "in", ({"x": 1}, "in")),
        # An Output of null is one.
        ({"Output": None}, "in", ({}, None)),
        ({"Assign": {"x": 1}, "Output": 2}, "in", ({"x": 1}, 2)),
        ({"Assign": 5}, "in", ({}, "in")),
    ],
)
def test_assign_and_output(evaluated, default, expected):
    assert assign_and_output(evaluated, default) == expected


@pytest.mark.parametrize(
    ("evaluated", "state_input", "expected"),
    [({}, {"a": 1}, {"a": 1}), ({"Arguments": None}, 1, None)],
)
def test_branch_input(evaluated, state_input, expected):
    assert branch_input(evaluated, state_input) == expected


@pytest.mark.parametrize(
    ("field", "given", "expected"),
    [
        ("F", 0, 0),
        ("F", 7, 7),
        ("F", 2.0, 2),
        ("F", 0.0, 0),
        ("F", 1e20, 100000000000000000000),
        ("F", -1, Failure(QUERY, "F is -1, not a whole number of 0 or more")),
        ("F", 1.5, Failure(QUERY, "F is 1.5, not a whole number of 0 or more")),
        ("F", True, Failure(QUERY, "F is true, not a whole number of 0 or more")),
        ("F", "2", Failure(QUERY, 'F is "2", not a whole number of 0 or more')),
        ("F", None, Failure(QUERY, "F is null, not a whole number of 0 or more")),
        ("F", [2], Failure(QUERY, "F is [2], not a whole number of 0 or more")),
        (
            "F",
            float("nan"),
            Failure(QUERY, "F is NaN, not a whole number of 0 or more"),
        ),
        (
            "F",
            float("inf"),
            Failure(QUERY, "F is Infinity, not a whole number of 0 or more"),
        ),
    ],
)
def test_whole(field, given, expected):
    assert repr(whole(field, given)) == repr(expected)


@pytest.mark.parametrize(
    ("field", "given", "expected"),
    [
        ("F", 0, 0),
        ("F", 100, 100),
        ("F", 33.3, 33.3),
        ("F", -0.1, Failure(QUERY, "F is -0.1, not a number from 0 to 100")),
        ("F", 100.1, Failure(QUERY, "F is 100.1, not a number from 0 to 100")),
        ("F", float("nan"), Failure(QUERY, "F is NaN, not a number from 0 to 100")),
        ("F", True, Failure(QUERY, "F is true, not a number from 0 to 100")),
        ("F", "2", Failure(QUERY, 'F is "2", not a number from 0 to 100')),
        ("F", None, Failure(QUERY, "F is null, not a number from 0 to 100")),
    ],
)
def test_share(field, given, expected):
    assert repr(share(field, given)) == repr(expected)


@pytest.mark.parametrize(
    ("field", "given", "expected"),
    [
        ("TimeoutSeconds", 1, None),
        ("TimeoutSeconds", 60.0, None),
        ("HeartbeatSeconds", 1, None),
        # The most a timeout may be, and one more.
        ("TimeoutSeconds", 99_999_999, None),
        (
            "TimeoutSeconds",
            100_000_000,
            Failure(QUERY, "TimeoutSeconds is 100000000, more than 99999999"),
        ),
        (
            "HeartbeatSeconds",
            1e8,
            Failure(QUERY, "HeartbeatSeconds is 100000000, more than 99999999"),
        ),
        # A timeout of 0 has passed already.
        ("TimeoutSeconds", 0, Failure("States.Timeout", "")),
        ("TimeoutSeconds", 0.0, Failure("States.Timeout", "")),
        ("HeartbeatSeconds", 0, None),
        (
            "TimeoutSeconds",
            0.5,
            Failure(QUERY, "TimeoutSeconds is 0.5, not a whole number of 0 or more"),
        ),
        (
            "HeartbeatSeconds",
            None,
            Failure(QUERY, "HeartbeatSeconds is null, not a whole number of 0 or more"),
        ),
    ],
)
def test_limited(field, given, expected):
    assert repr(limited(field, given)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "expected"),
    [({"Seconds": 0}, "Seconds"), ({"Timestamp": "t"}, "Timestamp")],
)
def test_waits_for(state, expected):
    assert waits_for(state) == expected


@pytest.mark.parametrize(
    ("name", "field", "given", "expected"),
    [
        ("w", "Seconds", 10, Wait("w", 10, None)),
        ("w", "Seconds", 0.0, Wait("w", 0, None)),
        # No most is measured for a Wait.
        ("w", "Seconds", 100_000_000, Wait("w", 100_000_000, None)),
        (
            "w",
            "Seconds",
            "10",
            Failure(QUERY, 'Seconds is "10", not a whole number of 0 or more'),
        ),
        (
            "w",
            "Timestamp",
            "2024-03-14T01:59:00Z",
            Wait("w", None, "2024-03-14T01:59:00Z"),
        ),
        (
            "w",
            "Timestamp",
            "2024-03-14",
            Failure(
                QUERY,
                'Timestamp is "2024-03-14", not an ISO-8601 date and time with an'
                " offset",
            ),
        ),
        (
            "w",
            "Timestamp",
            1480973369,
            Failure(
                QUERY,
                "Timestamp is 1480973369, not an ISO-8601 date and time with an offset",
            ),
        ),
        (
            "w",
            "Timestamp",
            None,
            Failure(
                QUERY,
                "Timestamp is null, not an ISO-8601 date and time with an offset",
            ),
        ),
    ],
)
def test_wait_of(name, field, given, expected):
    assert repr(wait_of(name, field, given)) == repr(expected)


# Each part of a time was measured with TestState beside parts that are taken.
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2016-12-05T21:29:29Z", True),
        ("2016-02-29T21:29:29Z", True),
        ("2015-02-29T21:29:29Z", False),
        ("2016-02-30T21:29:29Z", False),
        ("2016-13-05T21:29:29Z", False),
        ("0000-01-01T00:00:00Z", True),
        ("16-12-05T21:29:29Z", False),
        ("20161205T21:29:29Z", False),
        ("2016-12-05t21:29:29Z", True),
        ("2016-12-05 21:29:29Z", False),
        ("2016-12-0521:29:29Z", False),
        ("2016-12-05T21:29Z", True),
        ("2016-12-05T21Z", False),
        ("2016-12-05T00:00:00.1Z", True),
        ("2016-12-05T00:00:00.123456789Z", True),
        ("2016-12-05T00:00:00.1234567890Z", False),
        ("2016-12-05T21:29:29.Z", False),
        ("2016-12-05T24:00:00Z", False),
        ("2016-12-05T21:60:29Z", False),
        ("2016-12-05T21:29:60Z", False),
        ("2016-12-05T21:29:29z", True),
        ("2016-12-05T21:29:29+09:00", True),
        ("2016-12-05T21:29:29-11:30", True),
        ("2016-12-05T21:29:29+0900", False),
        ("2016-12-05T21:29:29+09", False),
        ("2016-12-05T21:29:29", False),
        ("2016-12-05T21:29:29 Z", False),
        ("2016-12-05T21:29:29+18:00", True),
        ("2016-12-05T21:29:29-18:00", True),
        ("2016-12-05T21:29:29+17:59", True),
        ("2016-12-05T21:29:29+18:01", False),
        ("2016-12-05T21:29:29+23:59", False),
        ("2016-12-05T21:29:29+99:99", False),
        ("2016-12-05T21:29:29+09:60", False),
        ("２０１６-12-05T21:29:29Z", False),
        ("2016-12-05T21:29:29Z\n", False),
        ("", False),
    ],
)
def test_offset_date_time(text, expected):
    assert offset_date_time(text) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"ItemProcessor": {"ProcessorConfig": {"Mode": "DISTRIBUTED"}}}, True),
        ({"ItemProcessor": {"ProcessorConfig": {"Mode": "INLINE"}}}, False),
        # Without a ProcessorConfig, or a Mode in it, a Map is inline.
        ({"ItemProcessor": {"ProcessorConfig": {}}}, False),
        ({"ItemProcessor": {}}, False),
        ({"ItemProcessor": {"ProcessorConfig": "DISTRIBUTED"}}, False),
        ({"ItemProcessor": None}, False),
        ({}, False),
    ],
)
def test_is_distributed(state, expected):
    assert is_distributed(state) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"ItemReader": {}}, Source.READER),
        ({"Items": []}, Source.ITEMS),
        ({}, Source.INPUT),
        ({"Items": [], "ItemReader": {}}, Source.READER),
    ],
)
def test_source_of(state, expected):
    assert source_of(state) is expected


@pytest.mark.parametrize(
    ("items", "distributed", "source", "expected"),
    [
        ([], False, Source.INPUT, []),
        (
            ["a", None],
            False,
            Source.ITEMS,
            [{"Index": 0, "Value": "a"}, {"Index": 1, "Value": None}],
        ),
        # A distributed Map says that the items are the state's data, unless
        # an ItemReader read them.
        (
            [{"who": "bob"}, {"who": "meg"}],
            True,
            Source.INPUT,
            [
                {"Index": 0, "Value": {"who": "bob"}, "Source": "STATE_DATA"},
                {"Index": 1, "Value": {"who": "meg"}, "Source": "STATE_DATA"},
            ],
        ),
        (["a"], True, Source.READER, [{"Index": 0, "Value": "a"}]),
        (
            {"a": 1, "b": [2]},
            True,
            Source.ITEMS,
            [
                {"Index": 0, "Key": "a", "Value": 1, "Source": "STATE_DATA"},
                {"Index": 1, "Key": "b", "Value": [2], "Source": "STATE_DATA"},
            ],
        ),
        ({"a": 1}, True, Source.READER, [{"Index": 0, "Key": "a", "Value": 1}]),
        ({}, True, Source.ITEMS, []),
        # Only a distributed Map takes an object.
        (
            {"a": 1},
            False,
            Source.ITEMS,
            Failure(QUERY, 'the items are {"a": 1}, not an array'),
        ),
        (None, False, Source.ITEMS, Failure(QUERY, "the items are null, not an array")),
        (
            "x",
            True,
            Source.ITEMS,
            Failure(QUERY, 'the items are "x", not an array or an object'),
        ),
    ],
)
def test_map_items(items, distributed, source, expected):
    assert repr(map_items(items, distributed, source)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {"Type": "Map"},
            {
                "MaxConcurrency": 0,
                "ToleratedFailureCount": 0,
                "ToleratedFailurePercentage": 0,
            },
        ),
        (
            {
                "ToleratedFailurePercentage": "{% $p %}",
                "MaxConcurrency": 5,
                "ToleratedFailureCount": None,
            },
            {
                "MaxConcurrency": 5,
                "ToleratedFailureCount": None,
                "ToleratedFailurePercentage": "{% $p %}",
            },
        ),
    ],
)
def test_map_limits(state, expected):
    assert map_limits(state) == expected


@pytest.mark.parametrize(
    ("field", "given", "expected"),
    [
        ("ToleratedFailurePercentage", 33.3, 33.3),
        (
            "ToleratedFailurePercentage",
            101,
            Failure(
                QUERY,
                "ToleratedFailurePercentage is 101, not a number from 0 to 100",
            ),
        ),
        ("ToleratedFailureCount", 101, 101),
        (
            "ToleratedFailureCount",
            33.3,
            Failure(
                QUERY,
                "ToleratedFailureCount is 33.3, not a whole number of 0 or more",
            ),
        ),
        ("MaxConcurrency", 1000.0, 1000),
        (
            "MaxConcurrency",
            -1,
            Failure(QUERY, "MaxConcurrency is -1, not a whole number of 0 or more"),
        ),
    ],
)
def test_map_limit(field, given, expected):
    assert repr(map_limit(field, given)) == repr(expected)


@pytest.mark.parametrize(
    ("frame", "item", "expected"),
    [
        (
            {"input": 1, "context": {"State": {"Name": "m"}}},
            {"Index": 0, "Value": "a"},
            {
                "input": 1,
                "context": {
                    "State": {"Name": "m"},
                    "Map": {"Item": {"Index": 0, "Value": "a"}},
                },
            },
        ),
        # The item of a Map around it gives way.
        (
            {"input": 1, "context": {"Map": {"Item": {"Index": 4}}}},
            {"Index": 0},
            {"input": 1, "context": {"Map": {"Item": {"Index": 0}}}},
        ),
        (
            {"input": 1},
            {"Index": 0},
            {"input": 1, "context": {"Map": {"Item": {"Index": 0}}}},
        ),
        ({"context": None}, {"Index": 0}, {"context": {"Map": {"Item": {"Index": 0}}}}),
    ],
)
def test_item_frame(frame, item, expected):
    assert item_frame(frame, item) == expected


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ({"Index": 1, "Value": {"who": "meg"}}, {"who": "meg"}),
        ({"Index": 1, "Value": None, "Source": "STATE_DATA"}, None),
        (
            {"Index": 1, "Key": "a", "Value": [1], "Source": "STATE_DATA"},
            {"Key": "a", "Value": [1]},
        ),
        # A key of the item itself is not one of an object of items.
        ({"Index": 0, "Value": {"Key": 1}}, {"Key": 1}),
        ({"Index": 0}, None),
        ({"Key": "a"}, {"Key": "a", "Value": None}),
    ],
)
def test_unselected(item, expected):
    assert unselected(item) == expected


@pytest.mark.parametrize(
    ("selected", "expected"),
    [([], []), ([1, [2, 3], None], [(1, 1), ([2, 3], 1), (None, 1)])],
)
def test_singles(selected, expected):
    assert singles(selected) == expected


@pytest.mark.parametrize(
    ("selected", "batcher", "expected"),
    [
        (
            [1, 2, 3],
            {"MaxItemsPerBatch": 1},
            [({"Items": [1]}, 1), ({"Items": [2]}, 1), ({"Items": [3]}, 1)],
        ),
        # The last holds what is left.
        (
            [1, 2, 3, 4, 5],
            {"MaxItemsPerBatch": 3},
            [({"Items": [1, 2, 3]}, 3), ({"Items": [4, 5]}, 2)],
        ),
        ([1, 2], {"MaxItemsPerBatch": 2}, [({"Items": [1, 2]}, 2)]),
        # One batch takes them all.
        ([1, 2, 3], {"MaxItemsPerBatch": 1000}, [({"Items": [1, 2, 3]}, 3)]),
        ([1, 2, 3], {"MaxItemsPerBatch": 0}, [({"Items": [1, 2, 3]}, 3)]),
        ([1, 2, 3], {"MaxInputBytesPerBatch": 1000}, [({"Items": [1, 2, 3]}, 3)]),
        # BatchInput goes with each.
        (
            [1, 2, 3],
            {"MaxItemsPerBatch": 2.0, "BatchInput": {"k": 2}},
            [
                ({"Items": [1, 2], "BatchInput": {"k": 2}}, 2),
                ({"Items": [3], "BatchInput": {"k": 2}}, 1),
            ],
        ),
        ([1], {"BatchInput": None}, [({"Items": [1], "BatchInput": None}, 1)]),
        ([], {"MaxItemsPerBatch": 2, "BatchInput": 1}, []),
        ([], {}, []),
        ([1, 2], None, [({"Items": [1, 2]}, 2)]),
        (
            [1],
            {"MaxItemsPerBatch": -1},
            Failure(QUERY, "MaxItemsPerBatch is -1, not a whole number of 0 or more"),
        ),
        (
            [1],
            {"MaxItemsPerBatch": None},
            Failure(QUERY, "MaxItemsPerBatch is null, not a whole number of 0 or more"),
        ),
    ],
)
def test_batches(selected, batcher, expected):
    assert repr(batches(selected, batcher)) == repr(expected)


@pytest.mark.parametrize(
    ("inputs", "outcomes", "expected"),
    [
        ([], [], 0),
        ([("a", 1), ("b", 1)], [1, None], 0),
        ([("a", 1), ("b", 1), ("c", 1)], [Failure("E"), 1, Failure("E")], 2),
        # A failed batch fails each of its items.
        ([("a", 3), ("b", 2)], [1, Failure("E")], 2),
        ([("a", 3), ("b", 2)], [Failure("E"), 1], 3),
        # What failed is told by how it ended, not by what it gives.
        ([("a", 1)], [{"Status": "FAILED"}], 0),
    ],
)
def test_failed_items(inputs, outcomes, expected):
    assert failed_items(inputs, outcomes) == expected


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        ([], []),
        (
            [1, Failure("E", "why"), None, Failure("F", None)],
            [
                1,
                {"Status": "FAILED", "Error": "E", "Cause": "why"},
                None,
                {"Status": "FAILED", "Error": "F", "Cause": None},
            ],
        ),
    ],
)
def test_map_results(outcomes, expected):
    assert map_results(outcomes) == expected


@pytest.mark.parametrize(
    ("failed", "total", "count", "percentage", "expected"),
    [
        (0, 0, 0, 0, False),
        (0, 3, 0, 0, False),
        # Each of these was a distributed Map run in Step Functions.
        (1, 3, 0, 0, True),
        (1, 3, 1, 100, False),
        (3, 3, 1, 100, True),
        (3, 3, 3, 100, False),
        (1, 3, 0, 100, False),
        (1, 3, 100_000, 34, False),
        (1, 3, 100_000, 33, True),
        (1, 4, 100_000, 25, False),
        (1, 4, 100_000, 24, True),
        (1, 3, 0, 50, False),
        (3, 3, 0, 50, True),
        (3, 3, 5, 0, False),
        (2, 3, 1, 90, True),
        (2, 3, 5, 50, True),
        (2, 5, 2, 100, False),
        (2, 5, 100_000, 39, True),
        (2, 5, 100_000, 40, False),
        (3, 5, 0, 60, False),
        (3, 10, 0, 30, False),
        (1, 3, 0, 33.3, True),
        (1, 3, 0, 33.4, False),
        # The rest is what TestState gave for five items.
        (1, 5, 1, 0, False),
        (2, 5, 1, 0, True),
        (1, 5, 0, 0.5, True),
        (1, 5, 0, 20, False),
        (2, 5, 0, 39.9, True),
        (2, 5, 0, 40.1, False),
        (5, 5, 0, 60, True),
        (5, 5, 0, 100, False),
        (2, 5, 3, 20, True),
        # What an execution gave, where TestState says it exceeds.
        (3, 5, 3, 60, False),
    ],
)
def test_exceeds(failed, total, count, percentage, expected):
    assert exceeds(failed, total, count, percentage) is expected


@pytest.mark.parametrize(
    ("failed", "total", "percentage", "expected"),
    [
        # A percentage of 0 is not set.
        (3, 3, 0, False),
        (3, 3, 0.0, False),
        (3, 5, 60, False),
        (4, 5, 60, True),
        (1, 3, 33.3, True),
        (1, 3, 33.4, False),
        # The decimal written is compared, not the double nearest to it.
        (7, 1000, 0.7, False),
        (8, 1000, 0.7, True),
        (57, 100, 57.0, False),
        (3, 3, float("nan"), False),
        (3, 3, float("inf"), False),
    ],
)
def test_over_share(failed, total, percentage, expected):
    assert over_share(failed, total, percentage) is expected


@pytest.mark.parametrize(
    ("failed", "total", "limits", "expected"),
    [
        (0, 2, {}, None),
        (1, 2, {}, Failure("States.ExceedToleratedFailureThreshold", EXCEEDED)),
        (1, 2, {"ToleratedFailureCount": 1}, None),
        (1, 2, {"ToleratedFailurePercentage": 50}, None),
        (
            1,
            2,
            {"ToleratedFailureCount": 1, "ToleratedFailurePercentage": 49.9},
            Failure("States.ExceedToleratedFailureThreshold", EXCEEDED),
        ),
        (1, 2, {"MaxConcurrency": 9, "ToleratedFailureCount": 1}, None),
    ],
)
def test_exceeded(failed, total, limits, expected):
    assert repr(exceeded(failed, total, limits)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "results", "writer", "expected"),
    [
        (
            {"Label": "L"},
            [[1], 2],
            {
                "Resource": "arn:aws:states:::s3:putObject",
                "Arguments": {"Bucket": "b", "Prefix": "p"},
            },
            {
                "MapRunArn": "arn:aws:states:us-east-1:123456789012:mapRun:machine/L:run",
                "ResultWriterDetails": {"Bucket": "b", "Key": "p/run/manifest.json"},
            },
        ),
        # Where they are written, the format is that of the files.
        (
            {},
            [[1], 2],
            {
                "Resource": "arn:aws:states:::s3:putObject",
                "Arguments": {"Bucket": "b", "Prefix": "p"},
                "WriterConfig": {"Transformation": "FLATTEN", "OutputType": "JSON"},
            },
            {
                "MapRunArn": "arn:aws:states:us-east-1:123456789012:mapRun:machine/map"
                ":run",
                "ResultWriterDetails": {"Bucket": "b", "Key": "p/run/manifest.json"},
            },
        ),
        ({}, [[1], 2], {"Resource": "r"}, KeyError("Bucket")),
        (
            {},
            [[1], 2],
            {"WriterConfig": {"Transformation": "COMPACT", "OutputType": "JSON"}},
            [[1], 2],
        ),
        (
            {},
            [[1], 2],
            {"WriterConfig": {"Transformation": "FLATTEN", "OutputType": "JSON"}},
            [1, 2],
        ),
        ({}, [[1], 2], {"WriterConfig": None}, [1, 2]),
        ({}, [[1], 2], None, [1, 2]),
    ],
)
def test_writer_result(state, results, writer, expected):
    assert repr(writer_result(state, results, writer)) == repr(expected)


@pytest.mark.parametrize(
    ("results", "transformation", "expected"),
    [
        (
            [[{"order_id": "0"}, {"order_id": "1"}], [{"order_id": "2"}]],
            "COMPACT",
            [[{"order_id": "0"}, {"order_id": "1"}], [{"order_id": "2"}]],
        ),
        (
            [[{"order_id": "0"}, {"order_id": "1"}], [{"order_id": "2"}]],
            "FLATTEN",
            ORDERS,
        ),
        # Only a list is flattened, and only once.
        ([[1, [2]], [], {"a": [3]}, None], "FLATTEN", [1, [2], {"a": [3]}, None]),
        ([], "FLATTEN", []),
    ],
)
def test_formatted(results, transformation, expected):
    assert formatted(results, transformation) == expected


@pytest.mark.parametrize(
    ("label", "arguments", "expected"),
    [
        (
            "csv",
            {"Bucket": "b", "Prefix": "jobs"},
            {
                "MapRunArn": "arn:aws:states:us-east-1:123456789012:mapRun:machine/csv"
                ":run",
                "ResultWriterDetails": {"Bucket": "b", "Key": "jobs/run/manifest.json"},
            },
        ),
        (
            "map",
            {"Bucket": "b", "Prefix": ""},
            {
                "MapRunArn": "arn:aws:states:us-east-1:123456789012:mapRun:machine/map"
                ":run",
                "ResultWriterDetails": {"Bucket": "b", "Key": "/run/manifest.json"},
            },
        ),
        ("map", {"Prefix": "p"}, KeyError("Bucket")),
        ("map", {"Bucket": "b"}, KeyError("Prefix")),
        ("map", None, KeyError("Bucket")),
        # Python writes no number of so many digits.
        (
            [HUGE],
            {"Bucket": "b", "Prefix": HUGE},
            {
                "MapRunArn": "arn:aws:states:us-east-1:123456789012:mapRun:machine/"
                "a list:run",
                "ResultWriterDetails": {
                    "Bucket": "b",
                    "Key": "a int/run/manifest.json",
                },
            },
        ),
    ],
)
def test_written(label, arguments, expected):
    assert repr(written(label, arguments)) == repr(expected)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (Failure("E"), ("E: ", "E", "")),
        (Failure("E", "why"), ("E: why", "E", "why")),
        (Failure("E", None), ("E", "E", None)),
    ],
)
def test_failure(given, expected):
    assert (str(given), given.error, given.cause) == expected
