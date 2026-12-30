"""The Task a call makes, what is said of a call that makes none, and the names
of the states. What a Task may hold is that of the Amazon States Language and
of the service integrations of Step Functions."""

from dataclasses import replace

import pytest

from sfnx.expressions_logic import Expr
from sfnx.integrations_logic import Integration
from sfnx.jsontypes_logic import ARRAY, NULL, NUMBER, OBJECT, STRING, Type, of
from sfnx.tasks_logic import (
    Makes,
    StateCall,
    activity_called,
    activity_shape,
    called_target,
    check_arguments,
    check_fields,
    check_role,
    check_seconds,
    composed_state,
    composing,
    ended_with,
    first_problem,
    http_problem,
    integration_pattern,
    maker,
    misplaced,
    missing_arguments,
    missing_token,
    operation_arguments,
    operation_named,
    operation_options,
    option_name,
    options_given,
    options_problem,
    reads_token,
    resource_text,
    retry_option,
    second_argument,
    spelled,
    state_function,
    state_here,
    state_kind,
    task_shape,
    task_state,
)
from sfnx.translate_logic import Runs
from tests.tables import (
    DICT,
    LIST,
    NONE,
    NUM,
    ONE,
    TEXT,
    YES,
    N,
    S,
    X,
    called,
    js,
    node,
    text,
    told,
)

CALL = called("f(x, retry=[r])")
OPERATION = (
    "<string>:1:1: call an operation of a service: aws.sdk.<service>.<operation>(...),"
    " such as aws.sdk.dynamodb.update_item(...), or"
    " aws.optimized.<service>.<operation>(...)"
)
# An API with a member of each kind: a structure, and a list of them.
PAY = Integration(
    "sdk",
    "pay",
    required=frozenset({"Id"}),
    allowed=frozenset({"Id", "Item", "Tags"}),
    arguments=Type(
        frozenset({OBJECT}),
        fields=(
            ("Id", TEXT),
            ("Item", Type(frozenset({OBJECT}), fields=(("Size", NUM),))),
            ("Tags", of(ARRAY, Type(frozenset({OBJECT}), fields=(("Key", None),)))),
        ),
    ),
)
HTTP = Integration("http", "invoke", required=frozenset({"ApiEndpoint", "Method"}))
SDK = Integration("sdk", "Do", result=DICT)
OPTIMIZED = Integration("optimized", "Do")
ACTIVITY = Integration("activity", "review")
WAITING = Integration("optimized", "Do", pattern=".waitForTaskToken")
INVOKE = "arn:aws:states:::lambda:invoke"
PUT = "arn:aws:states:::dynamodb:putItem"
PUBLISH = "arn:aws:states:::sns:publish"
BEST = Type(frozenset({OBJECT}), fields=(("Best", None),))
CHARGE = Expr("", {"FunctionName": "charge"})
TOKEN = js('{"T": $states.context.Task.Token}')


def seconds(value: float) -> Expr:
    """A number written in the source."""
    return Expr(str(value), value, type=NUM, defined=True, total=True)


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            StateCall(CALL, "f", {}, None, TEXT),
            js("$states.result", type=TEXT, defined=True, total=True),
        ),
        (
            StateCall(CALL, "f", {}, None, None),
            js("$states.result", defined=True, total=True),
        ),
    ],
)
def test_state_call_value(call, expected):
    assert call.value == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("sfnx.task", "Task"),
        ("sfnx.activity", "Task"),
        ("sfnx.aws.sdk.s3.get_object", "Task"),
        ("sfnx.aws.optimized.sqs.send_message", "Task"),
        ("sfnx.parallel", "Parallel"),
        ("sfnx.inline_map", "Map"),
        ("sfnx.distributed_map", "Map"),
        ("sfnx.wait", None),
        ("sfnx.context.get", None),
        ("other.parallel", None),
        ("task", None),
        ("", None),
    ],
)
def test_state_kind(target, expected):
    assert state_kind(target) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("sfnx.task", Makes.TASK),
        ("sfnx.activity", Makes.ACTIVITY),
        ("sfnx.aws.sdk.s3.get_object", Makes.OPERATION),
        ("sfnx.parallel", Makes.FUNCTIONS),
        ("sfnx.inline_map", Makes.FUNCTIONS),
        ("sfnx.distributed_map", Makes.FUNCTIONS),
    ],
)
def test_maker(target, expected):
    assert maker(target) is expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [("sfnx.parallel", "parallel"), ("sfnx.inline_map", "inline_map")],
)
def test_composing(target, expected):
    assert composing(target) == expected


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("", "arn:aws:states:::lambda:invoke"),
        (".waitForTaskToken", "arn:aws:states:::lambda:invoke.waitForTaskToken"),
    ],
)
def test_ended_with(pattern, expected):
    assert ended_with(INVOKE, pattern) == expected


@pytest.mark.parametrize(
    ("keywords", "expected"),
    [
        (called("f(timeout=1, retry=[r], role=x)").keywords, ["timeout=1", "role=x"]),
        (called("f(retry=[r])").keywords, []),
        (called("f(**d)").keywords, ["**d"]),
        ([], []),
    ],
)
def test_options_given(keywords, expected):
    assert told(options_given(keywords)) == expected


@pytest.mark.parametrize(
    ("call", "target", "expected"),
    [
        (called("f(x)"), "sfnx.task", "task"),
        (called("sfnx.parallel(x)"), "sfnx.parallel", "parallel"),
        # An operation, as the source spells it.
        (
            called("sdk.s3.get_object()"),
            "sfnx.aws.sdk.s3.get_object",
            "sdk.s3.get_object",
        ),
        (called("send()"), "sfnx.aws.optimized.sqs.send_message", "send"),
        (called("f()"), "sfnx.aws.sdk.s3", OPERATION),
        (called("f()"), "sfnx.aws.sdk.s3.get_object.x", OPERATION),
        (called("f()"), "sfnx.aws.other.s3.get_object", OPERATION),
        (called("f()"), "sfnx.aws.sdk.s3.errors", OPERATION),
    ],
)
def test_state_function(call, target, expected):
    assert str(state_function(call, target)) == expected


@pytest.mark.parametrize(
    ("target", "kind", "expected"),
    [
        (
            "sfnx.task",
            "Task",
            (
                "<string>:1:1: task() makes a Task state; call it on its own line or"
                " assign its result: result = task(...)"
            ),
        ),
        (
            "sfnx.inline_map",
            "Map",
            (
                "<string>:1:1: inline_map() makes a Map state; call it on its own line or"
                " assign its result: result = inline_map(...)"
            ),
        ),
        ("sfnx.aws.sdk", "Task", OPERATION),
    ],
)
def test_state_here(target, kind, expected):
    assert str(state_here(CALL, target, kind)) == expected


@pytest.mark.parametrize(
    ("target", "runs", "alone", "expected"),
    [
        ("sfnx.task", Runs.ONCE, True, "None"),
        (
            "sfnx.task",
            Runs.ONCE,
            False,
            (
                "<string>:1:1: one task() or parallel() per line; assign each result to its"
                " own variable"
            ),
        ),
        (
            "sfnx.parallel",
            Runs.AGAIN,
            True,
            (
                "<string>:1:1: one task() or parallel() per line; assign each result to its"
                " own variable"
            ),
        ),
        (
            "sfnx.parallel",
            Runs.PERHAPS,
            True,
            (
                "<string>:1:1: parallel() here would run whether or not this part is taken;"
                " call it inside an if statement"
            ),
        ),
        # Where a part runs matters more than what is before it.
        (
            "sfnx.task",
            Runs.PERHAPS,
            False,
            (
                "<string>:1:1: task() here would run whether or not this part is taken;"
                " call it inside an if statement"
            ),
        ),
        (
            "sfnx.task",
            Runs.PER_ITEM,
            False,
            (
                "<string>:1:1: task() in a comprehension would need a state per item; use"
                " inline_map or a for loop"
            ),
        ),
        ("sfnx.aws.sdk", Runs.ONCE, True, OPERATION),
        ("sfnx.aws.sdk", Runs.PER_ITEM, True, OPERATION),
    ],
)
def test_misplaced(target, runs, alone, expected):
    assert str(misplaced(CALL, target, runs, alone)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (js("$states.context.Task.Token"), True),
        (js("$states.context.Task"), True),
        (TOKEN, True),
        (js("$string([1, $states.context.Task.Token]) & $x"), True),
        (js("$states.context"), False),
        (js("$states.context.State.Name"), False),
        (js("$states.input.context.Task"), False),
        (js("'$states.context.Task.Token'"), False),
        (js("$Task.Token"), False),
    ],
)
def test_reads_token(value, expected):
    assert reads_token(value) == expected


TASK_SHAPE = (
    "<string>:1:1: task takes a resource ARN and its arguments:"
    ' task("arn:aws:states:::lambda:invoke", {"FunctionName": ...})'
)
ACTIVITY_SHAPE = (
    "<string>:1:1: activity takes the activity ARN and its input:"
    ' activity("arn:aws:states:<region>:<account>:activity:review", {...})'
)


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("task()"), TASK_SHAPE),
        (called("task(arn=a)"), TASK_SHAPE),
        (called("task(a)"), "None"),
        (called("task(a, b, timeout=1)"), "None"),
        (called("task(a, b, c)"), TASK_SHAPE),
    ],
)
def test_task_shape(call, expected):
    assert str(task_shape(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("activity()"), ACTIVITY_SHAPE),
        (called("activity(a)"), "None"),
        (called("activity(a, b, timeout=1)"), "None"),
        (called("activity(a, b, c)"), ACTIVITY_SHAPE),
    ],
)
def test_activity_shape(call, expected):
    assert str(activity_shape(call)) == expected


NO_ACTIVITY = (
    "activity takes an activity ARN, arn:aws:states:<region>:<account>:activity:<name>,"
    " or a ${...} filled in when the machine is deployed; call other resources with"
    " task() or aws.sdk"
)


@pytest.mark.parametrize(
    ("call", "integration", "expected"),
    [
        (called("activity(a)"), ACTIVITY, repr(ACTIVITY)),
        (
            called("activity(a, timeout=1, heartbeat=1, retry=r)"),
            ACTIVITY,
            repr(ACTIVITY),
        ),
        # A name the deployment fills in.
        (
            called("activity(a)"),
            Integration("substituted", "${Arn}"),
            repr(Integration("substituted", "activity")),
        ),
        (called("activity(a)"), SDK, f"CompileError('<string>:1:10: {NO_ACTIVITY}')"),
        (called("activity(a)"), HTTP, f"CompileError('<string>:1:10: {NO_ACTIVITY}')"),
        (called("activity()"), SDK, f"CompileError('<string>:1:1: {NO_ACTIVITY}')"),
        # A role is for service integrations.
        (
            called("activity(a, role=x)"),
            ACTIVITY,
            (
                "CompileError('<string>:1:13: activity takes timeout=, heartbeat= and"
                " retry=; put what the worker reads in its input')"
            ),
        ),
        (
            called("activity(a, **d)"),
            Integration("substituted", "${Arn}"),
            (
                "CompileError('<string>:1:13: activity takes timeout=, heartbeat= and"
                " retry=; put what the worker reads in its input')"
            ),
        ),
    ],
)
def test_activity_called(call, integration, expected):
    assert repr(activity_called(call, integration)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("f(a)"), None),
        (called("f(a, {'k': b}, timeout=1)"), "{'k': b}"),
        (called("f(a, timeout=1)"), None),
        (called("f(a, b, c)"), None),
    ],
)
def test_second_argument(call, expected):
    assert told(second_argument(call)) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("sfnx.aws.sdk.s3.get_object", ("sdk", "s3", "get_object")),
        ("sfnx.aws.optimized.sqs.send_message", ("optimized", "sqs", "send_message")),
    ],
)
def test_operation_named(target, expected):
    assert operation_named(CALL, target) == expected


@pytest.mark.parametrize(
    "target",
    [
        "",
        "sfnx.task",
        "sfnx.aws.sdk.s3",
        "sfnx.aws.other.s3.f",
        "sfnx.aws.sdk.s3.f.g",
        "aws.sdk.s3.f",
    ],
)
def test_operation_named_wrong(target):
    assert str(operation_named(CALL, target)) == OPERATION


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            called("f(timeout=1, Key=2, retry=r, role=x, pattern=p, heartbeat=3, **d)"),
            ["timeout=1", "retry=r", "role=x", "heartbeat=3"],
        ),
        (called("f()"), []),
    ],
)
def test_operation_options(call, expected):
    assert told(operation_options(call)) == expected


NO_RESOURCE = (
    "<string>:1:1: the resource is a literal ARN string, as Step Functions requires"
)


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("'arn:aws:states:::sqs:sendMessage'"),
            "arn:aws:states:::sqs:sendMessage",
        ),
        (node("''"), ""),
        (node("arn"), NO_RESOURCE),
        (node("f'{a}'"), NO_RESOURCE),
        (node("1"), NO_RESOURCE),
        (node("'a' + b"), NO_RESOURCE),
    ],
)
def test_resource_text(written, expected):
    assert str(resource_text(written)) == expected


@pytest.mark.parametrize(
    ("integration", "written", "expected"),
    [
        (SDK, None, "None"),
        (PAY, None, "<string>:1:1: pay needs Id: pass them as task(resource, {...})"),
        (
            HTTP,
            None,
            (
                "<string>:1:1: invoke needs ApiEndpoint, Method: pass them as"
                " task(resource, {...})"
            ),
        ),
        (PAY, node("{'Id': x}"), "None"),
        (PAY, node("x"), "None"),
        (PAY, node("{'Item': x}"), "<string>:1:1: pay needs Id in the arguments"),
    ],
)
def test_missing_arguments(integration, written, expected):
    assert str(missing_arguments(CALL, integration, written)) == expected


NOT_GIVEN = (
    "<string>:1:1: a .waitForTaskToken task waits for its token to come back; pass"
    ' context["Task"]["Token"] in the arguments'
)


@pytest.mark.parametrize(
    ("integration", "arguments", "expected"),
    [
        (WAITING, TOKEN, "None"),
        (WAITING, js("$states.context.Execution.Id"), NOT_GIVEN),
        (WAITING, None, NOT_GIVEN),
        (OPTIMIZED, None, "None"),
        (replace(OPTIMIZED, pattern=".sync"), X, "None"),
    ],
)
def test_missing_token(integration, arguments, expected):
    assert str(missing_token(CALL, integration, arguments)) == expected


NO_OPTION = (
    "<string>:1:3: task takes timeout=, heartbeat=, role= and retry=; put API"
    " parameters in the arguments dict"
)
NO_ROLE = (
    "<string>:1:3: role= applies to Lambda functions and AWS service integrations, not"
    " to activities or HTTP Tasks"
)


@pytest.mark.parametrize(
    ("keyword", "integration", "expected"),
    [
        (called("f(timeout=1)").keywords[0], SDK, "timeout"),
        (called("f(heartbeat=1)").keywords[0], ACTIVITY, "heartbeat"),
        (called("f(timeout=1)").keywords[0], HTTP, "timeout"),
        (called("f(role=1)").keywords[0], SDK, "role"),
        (called("f(role=1)").keywords[0], OPTIMIZED, "role"),
        (called("f(role=1)").keywords[0], ACTIVITY, NO_ROLE),
        (called("f(role=1)").keywords[0], HTTP, NO_ROLE),
        (called("f(TableName=1)").keywords[0], SDK, NO_OPTION),
        (called("f(**d)").keywords[0], SDK, NO_OPTION),
    ],
)
def test_option_name(keyword, integration, expected):
    assert str(option_name(keyword, integration)) == expected


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, "None"),
        ({"timeout": seconds(9), "heartbeat": seconds(8), "role": S}, "None"),
        # HeartbeatSeconds is smaller than TimeoutSeconds.
        (
            {"timeout": seconds(9), "heartbeat": seconds(9)},
            "<string>:1:1: heartbeat must be shorter than timeout",
        ),
        ({"timeout": N, "heartbeat": seconds(9)}, "None"),
        ({"timeout": seconds(9), "heartbeat": N}, "None"),
        ({"heartbeat": seconds(9)}, "None"),
        (
            {"timeout": seconds(0)},
            "<string>:1:1: timeout is whole seconds from 1 to 99,999,999",
        ),
        (
            {"timeout": seconds(9), "heartbeat": S},
            "<string>:1:1: heartbeat is a number of seconds, not a string",
        ),
        (
            {"timeout": seconds(9), "heartbeat": seconds(9), "role": ONE},
            "<string>:1:1: role is the ARN of an IAM role, not a number",
        ),
    ],
)
def test_options_problem(options, expected):
    assert str(options_problem(CALL, options)) == expected


@pytest.mark.parametrize(
    ("resource", "integration", "arguments", "options", "expected"),
    [
        # Step Functions requires Arguments of a service integration.
        (
            "arn:x",
            SDK,
            None,
            {},
            StateCall(
                CALL,
                "Do",
                {"Type": "Task", "Resource": "arn:x", "Arguments": {}},
                CALL.keywords[0].value,
                DICT,
            ),
        ),
        (
            "arn:x",
            OPTIMIZED,
            None,
            {},
            StateCall(
                CALL,
                "Do",
                {"Type": "Task", "Resource": "arn:x", "Arguments": {}},
                CALL.keywords[0].value,
                None,
            ),
        ),
        (
            "arn:x",
            ACTIVITY,
            None,
            {},
            StateCall(
                CALL,
                "review",
                {"Type": "Task", "Resource": "arn:x"},
                CALL.keywords[0].value,
                None,
            ),
        ),
        (
            "arn:x",
            ACTIVITY,
            X,
            {"role": S, "heartbeat": ONE, "timeout": N},
            StateCall(
                CALL,
                "review",
                {
                    "Type": "Task",
                    "Resource": "arn:x",
                    "Arguments": X,
                    "TimeoutSeconds": N,
                    "HeartbeatSeconds": ONE,
                    "Credentials": {"RoleArn": S},
                },
                CALL.keywords[0].value,
                None,
            ),
        ),
        # Named after the function it calls.
        (
            INVOKE,
            OPTIMIZED,
            CHARGE,
            {},
            StateCall(
                CALL,
                "Do charge",
                {"Type": "Task", "Resource": INVOKE, "Arguments": CHARGE},
                CALL.keywords[0].value,
                None,
            ),
        ),
    ],
)
def test_task_state(resource, integration, arguments, options, expected):
    assert task_state(CALL, resource, integration, arguments, options) == expected


@pytest.mark.parametrize(
    ("call", "function", "state", "type", "expected"),
    [
        (
            called("parallel(f)"),
            "parallel",
            {"Type": "Parallel"},
            None,
            ("parallel(f)", "parallel", {"Type": "Parallel"}, None, None),
        ),
        (
            called("inline_map(f, retry=r)"),
            "inline_map",
            {"Type": "Map"},
            None,
            ("inline_map(f, retry=r)", "map", {"Type": "Map"}, "r", None),
        ),
        (
            called("distributed_map(f)"),
            "distributed_map",
            {"Type": "Map"},
            LIST,
            ("distributed_map(f)", "map", {"Type": "Map"}, None, told(LIST)),
        ),
    ],
)
def test_composed_state(call, function, state, type, expected):
    assert told(composed_state(call, function, state, type)) == expected


NO_CONNECTION = (
    "<string>:1:1: an HTTP Task needs a connection:"
    ' "InvocationConfig": {"ConnectionArn": ...}'
)


@pytest.mark.parametrize(
    ("written", "integration", "expected"),
    [
        (node("x"), PAY, "None"),
        (node("{'Id': 1}"), PAY, "None"),
        (
            node("{'Id': 1, 'Item': {'Size': 1}, 'Tags': [{'Key': {'a': 1}}, x]}"),
            PAY,
            "None",
        ),
        # What ** unpacks, or a key that is no literal, may be what is missing.
        (node("{**x}"), PAY, "None"),
        (node("{'Tags': [], k: 1}"), PAY, "None"),
        (node("{}"), PAY, "<string>:1:1: pay needs Id in the arguments"),
        (node("{'Item': x}"), PAY, "<string>:1:1: pay needs Id in the arguments"),
        (
            node("{'id': 1}"),
            PAY,
            "<string>:1:2: pay has no argument id; did you mean Id?",
        ),
        (node("{**x, 'zzz': 1}"), PAY, "<string>:1:7: pay has no argument zzz"),
        (
            node("{'Id': 1, 'Item': {'size': 1}}"),
            PAY,
            "<string>:1:20: pay has no field size here; did you mean Size?",
        ),
        # Nothing is known of what is called.
        (node("{'any': {'thing': 1}}"), ACTIVITY, "None"),
        (
            node("{'ApiEndpoint': x, 'Method': 'GET', 'Authentication': x}"),
            HTTP,
            "None",
        ),
        (
            node("{'ApiEndpoint': x, 'Method': m, 'InvocationConfig': x}"),
            HTTP,
            "None",
        ),
        (node("{'ApiEndpoint': x, 'Method': 'GET'}"), HTTP, NO_CONNECTION),
        (
            node("{'ApiEndpoint': x, 'Method': 'get', 'Authentication': x}"),
            HTTP,
            "<string>:1:30: Method is one of DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT",
        ),
        (
            node("{'Method': 'GET', 'Authentication': x}"),
            HTTP,
            "<string>:1:1: invoke needs ApiEndpoint in the arguments",
        ),
    ],
)
def test_check_arguments(written, integration, expected):
    assert str(check_arguments(written, integration)) == expected


@pytest.mark.parametrize(
    ("written", "type", "expected"),
    [
        (node("{'Best': 1}"), BEST, "None"),
        (
            node("{'best': 1}"),
            BEST,
            "<string>:1:2: pay has no field best here; did you mean Best?",
        ),
        (node("{'zzz': 1}"), BEST, "<string>:1:2: pay has no field zzz here"),
        # Within a list, a map and a structure.
        (
            node("[{'Best': 1}, {'best': 1}]"),
            of(ARRAY, BEST),
            "<string>:1:16: pay has no field best here; did you mean Best?",
        ),
        (
            node("{'any': {'best': 1}}"),
            of(OBJECT, values=BEST),
            "<string>:1:10: pay has no field best here; did you mean Best?",
        ),
        (
            node("{'K': [{'best': 1}]}"),
            Type(frozenset({OBJECT}), fields=(("K", of(ARRAY, BEST)),)),
            "<string>:1:9: pay has no field best here; did you mean Best?",
        ),
        # The first in the order of the source.
        (
            node("{'Best': 1, 'a': 1, 'b': 1}"),
            BEST,
            "<string>:1:13: pay has no field a here",
        ),
        (
            node("{'K': {'a': 1}, 'b': 1}"),
            Type(frozenset({OBJECT}), fields=(("K", BEST),)),
            "<string>:1:8: pay has no field a here",
        ),
        # What is known only when it runs.
        (node("x"), BEST, "None"),
        (node("{**x, k: 1}"), BEST, "None"),
        (node("{'best': 1}"), None, "None"),
        (node("{'best': 1}"), of(OBJECT), "None"),
        (node("[{'best': 1}]"), of(ARRAY), "None"),
    ],
)
def test_check_fields(written, type, expected):
    assert str(check_fields(written, type, PAY)) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([], "None"),
        ([(node("{'Best': 1}"), BEST), (node("{'a': 1}"), None)], "None"),
        (
            [
                (node("{'Best': 1}"), BEST),
                (node("{'a': 1}"), BEST),
                (node("{'b': 1}"), BEST),
            ],
            "<string>:1:2: pay has no field a here",
        ),
    ],
)
def test_first_problem(values, expected):
    assert str(first_problem(values, PAY)) == expected


@pytest.mark.parametrize(
    ("key", "known", "expected"),
    [
        (
            "dbInstanceIdentifier",
            ["DBInstanceIdentifier"],
            "; did you mean DBInstanceIdentifier?",
        ),
        ("Tag", ["Name", "Tags"], "; did you mean Tags?"),
        # The same letters come before what is only close.
        ("TAGS", ["TAG", "Tags"], "; did you mean Tags?"),
        ("zzz", ["Name", "Tags"], ""),
        ("Tags", [], ""),
    ],
)
def test_spelled(key, known, expected):
    assert spelled(key, known) == expected


NOT_WHOLE = "<string>:1:1: timeout is whole seconds from 1 to 99,999,999"


# TimeoutSeconds and HeartbeatSeconds are positive integers of at most 99999999.
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (seconds(1), "None"),
        (seconds(99_999_999), "None"),
        (seconds(100_000_000), NOT_WHOLE),
        (seconds(0), NOT_WHOLE),
        (seconds(-1), NOT_WHOLE),
        (seconds(1.5), NOT_WHOLE),
        (seconds(1.0), NOT_WHOLE),
        (N, "None"),
        (X, "None"),
        (S, "<string>:1:1: timeout is a number of seconds, not a string"),
        (YES, "<string>:1:1: timeout is a number of seconds, not a boolean"),
        (NONE, "<string>:1:1: timeout is a number of seconds, not a null"),
        (
            js("$x", type=Type(frozenset({NUMBER, NULL}))),
            "<string>:1:1: timeout is a number of seconds, not a null | number",
        ),
    ],
)
def test_check_seconds(value, expected):
    assert str(check_seconds(CALL, "timeout", value)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (text("arn", "'arn'"), "None"),
        (S, "None"),
        (X, "None"),
        (NONE, "<string>:1:1: role is the ARN of an IAM role, not a null"),
        (ONE, "<string>:1:1: role is the ARN of an IAM role, not a number"),
        (
            js("$x", type=Type(frozenset({STRING, NULL}))),
            "<string>:1:1: role is the ARN of an IAM role, not a null | string",
        ),
    ],
)
def test_check_role(value, expected):
    assert str(check_role(CALL, value)) == expected


NO_PATTERN = (
    "<string>:1:11: pattern is a literal string, as the resource ARN ends with it:"
    ' pattern=".waitForTaskToken"'
)


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("f(a=1, pattern='.sync:2', b=2)"), (".sync:2", "'.sync:2'")),
        (called("f(pattern='')"), ("", "''")),
        (called("f(a=1)"), ("", None)),
    ],
)
def test_integration_pattern(call, expected):
    assert told(integration_pattern(call)) == expected


@pytest.mark.parametrize(
    "call",
    [called("f(pattern=x)"), called("f(pattern=1)"), called("f(pattern=f'{x}')")],
)
def test_integration_pattern_not_literal(call):
    assert str(integration_pattern(call)) == NO_PATTERN


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("f(TableName='t', Key=x)"), "{'TableName': 't', 'Key': x}"),
        (called("f()"), "{}"),
        (
            called("f(A=1, timeout=1, heartbeat=1, role=r, retry=r, pattern='', B=2)"),
            "{'A': 1, 'B': 2}",
        ),
        (called("f(A=1, **d, **e)"), "{'A': 1, **d, **e}"),
        # One dict is the Arguments as it is.
        (called("f(**d, timeout=1)"), "d"),
        (
            called("f(x, A=1)"),
            "<string>:1:3: pass the API parameters by name, in PascalCase: TableName=...",
        ),
        (
            called("f(A=1, tableName=x)"),
            (
                "<string>:1:8: API parameters are PascalCase, and timeout=, heartbeat=,"
                " role=, retry= and pattern= set the Task; tableName is neither"
            ),
        ),
    ],
)
def test_operation_arguments(call, expected):
    assert str(told(operation_arguments(call))) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("f(a, timeout=1, retry=[r])"), "[r]"),
        (called("f(retry)"), None),
        (called("f(**d)"), None),
    ],
)
def test_retry_option(call, expected):
    assert told(retry_option(call)) == expected


# The names, ARNs, versions and aliases that Lambda, DynamoDB and SNS take, by
# their API references.
@pytest.mark.parametrize(
    ("resource", "arguments", "expected"),
    [
        (INVOKE, {"FunctionName": "charge", "Payload": {}}, "charge"),
        (INVOKE, {"FunctionName": "charge:live"}, "charge"),
        (INVOKE, {"FunctionName": "my-function:3"}, "my-function"),
        (INVOKE, {"FunctionName": "123456789012:function:charge"}, "charge"),
        (
            INVOKE,
            {"FunctionName": "arn:aws:lambda:us-east-1:123456789012:function:charge"},
            "charge",
        ),
        (
            INVOKE,
            {
                "FunctionName": "arn:aws-cn:lambda:cn-north-1:123456789012:function:a:$LATEST"
            },
            "a",
        ),
        (PUT, {"TableName": "orders"}, "orders"),
        (
            PUT,
            {"TableName": "arn:aws:dynamodb:us-east-1:123456789012:table/orders"},
            "orders",
        ),
        (PUBLISH, {"TopicArn": "arn:aws:sns:us-east-1:123456789012:news"}, "news"),
        # Of any partition, by the SDK, or with a pattern.
        ("arn:aws-us-gov:states:::sns:publish", {"TopicArn": "a:news"}, "news"),
        (
            "arn:aws:states:::aws-sdk:dynamodb:putItem",
            {"TableName": "orders"},
            "orders",
        ),
        (
            "arn:aws:states:::lambda:invoke.waitForTaskToken",
            {"FunctionName": "charge"},
            "charge",
        ),
        (INVOKE, Expr("", {"FunctionName": text("charge", "'charge'")}), "charge"),
        # What a reader does not know.
        (INVOKE, {"FunctionName": "{% $f %}"}, None),
        (INVOKE, {"FunctionName": "${Function}"}, None),
        (INVOKE, {"FunctionName": X}, None),
        (INVOKE, {"FunctionName": 1}, None),
        (INVOKE, {}, None),
        (INVOKE, X, None),
        (INVOKE, None, None),
        ("arn:aws:states:::sqs:sendMessage", {"QueueUrl": "orders"}, None),
        ("arn:aws:states:::dynamodb:getItem", {"TableName": "orders"}, None),
        ("arn:aws:lambda:us-east-1:123456789012:function:charge", {}, None),
    ],
)
def test_called_target(resource, arguments, expected):
    assert called_target(resource, arguments) == expected


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"Authentication": node("x"), "Method": node("'GET'")}, "None"),
        ({"InvocationConfig": node("x"), "Method": node("m")}, "None"),
        ({"Authentication": node("x")}, "None"),
        ({"Method": node("'GET'")}, NO_CONNECTION),
        (
            {"Method": node("'get'"), "Authentication": node("x")},
            "<string>:1:1: Method is one of DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT",
        ),
    ],
)
def test_http_problem(arguments, expected):
    assert str(http_problem(node("{}"), arguments)) == expected
