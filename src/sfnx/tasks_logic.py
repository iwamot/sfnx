"""The state that task(), activity() and an operation of aws make, given their
arguments translated."""

import ast
import difflib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum

from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import Expr, expression, template_of
from sfnx.integrations_logic import HTTP_METHODS, PARTITION, Integration
from sfnx.jsontypes_logic import NUMBER, STRING, Type, article
from sfnx.syntax_logic import states_read
from sfnx.translate_logic import Runs, constant_text

MAX_SECONDS = 99_999_999
TASK_OPTIONS = ("timeout", "heartbeat", "role")
# The patterns whose Task has a token in the Context Object: a callback's, and
# a .sync Task's, which a request-response Task lacks (measured).
TOKENED = frozenset({".waitForTaskToken", ".sync", ".sync:2"})

COMPOSED = {"parallel": "Parallel", "inline_map": "Map", "distributed_map": "Map"}


@dataclass(frozen=True)
class StateCall:
    """A call that makes a state, such as task() or parallel(), found in a
    statement for the statement to add. name is the state name for a call on a
    line of its own; state holds its fields up to Retry, which resolves its
    error classes against the module; type is that of its result."""

    node: ast.Call
    name: str
    state: dict[str, object]
    retry: ast.expr | None
    type: Type | None

    @property
    def value(self) -> Expr:
        """The call as the statement reads it. A successful call has a JSON
        result, including null. Reading that result itself cannot fail; reading
        a field of it still may."""
        return expression("$states.result", type=self.type, defined=True, total=True)


def state_kind(target: str) -> str | None:
    """The type of the state a call of target makes, for one that makes one."""
    if target in {"sfnx.task", "sfnx.activity"} or target.startswith("sfnx.aws."):
        return "Task"
    return COMPOSED.get(target[5:]) if target.startswith("sfnx.") else None


class Makes(Enum):
    """What makes the state of a call, each compiled in its own way."""

    TASK = "task"
    ACTIVITY = "activity"
    OPERATION = "operation"
    FUNCTIONS = "functions"


def maker(target: str) -> Makes:
    """What makes the state of a call of target, one that makes a state."""
    if target == "sfnx.task":
        return Makes.TASK
    if target == "sfnx.activity":
        return Makes.ACTIVITY
    if target.startswith("sfnx.aws."):
        return Makes.OPERATION
    return Makes.FUNCTIONS


def composing(target: str) -> str:
    """The function of sfnx that makes a state of other functions, by the name
    sfnx gives it."""
    return target.removeprefix("sfnx.")


def ended_with(resource: str, pattern: str) -> str:
    """The resource ARN of an operation with the pattern it is called by."""
    return resource + pattern


def options_given(keywords: Sequence[ast.keyword]) -> list[ast.keyword]:
    """The keywords that set the Task itself: all but retry=, whose error
    classes the statement reads, as they resolve against the module."""
    return [keyword for keyword in keywords if keyword.arg != "retry"]


def state_function(node: ast.Call, target: str) -> str | CompileError:
    """How a message names the function of a call that makes a state, which
    has to be one that Step Functions can call."""
    if not target.startswith("sfnx.aws."):
        return target[5:]
    segments = target.split(".")
    if not (
        len(segments) == 5
        and segments[2] in {"sdk", "optimized"}
        and segments[4] != "errors"
    ):
        return CompileError(
            "call an operation of a service: aws.sdk.<service>.<operation>"
            "(...), such as aws.sdk.dynamodb.update_item(...), or "
            "aws.optimized.<service>.<operation>(...)",
            node,
        )
    return written_as(node.func)


def state_here(node: ast.Call, target: str, kind: str) -> CompileError:
    """The error for a call that makes a state of a kind inside an
    expression."""
    function = state_function(node, target)
    if isinstance(function, CompileError):
        return function
    return CompileError(
        f"{function}() makes a {kind} state; call it on its own line or "
        f"assign its result: result = {function}(...)",
        node,
    )


def misplaced(
    node: ast.Call, target: str, runs: Runs, alone: bool
) -> CompileError | None:
    """What is wrong with a call that a statement cannot make a state of: runs
    is how often its part of the expression runs, and alone says that no other
    call before it in the statement makes a state."""
    function = state_function(node, target)
    if isinstance(function, CompileError):
        return function
    if runs is Runs.PER_ITEM:
        return CompileError(
            f"{function}() in a comprehension would need a state per item; "
            "use inline_map or a for loop",
            node,
        )
    if runs is Runs.PERHAPS:
        return CompileError(
            f"{function}() here would run whether or not this part is taken; "
            "call it inside an if statement",
            node,
        )
    if runs is Runs.AGAIN or not alone:
        return CompileError(
            "one task() or parallel() per line; assign each result to its own variable",
            node,
        )
    return None


def reads_token(value: Expr) -> bool:
    """Whether a value reads the token of the task it is given to."""
    return any(path[:2] == ("context", "Task") for path in states_read(value.code))


def task_shape(node: ast.Call) -> CompileError | None:
    """What is wrong with how many arguments task() is given."""
    if 1 <= len(node.args) <= 2:
        return None
    return CompileError(
        "task takes a resource ARN and its arguments: "
        'task("arn:aws:states:::lambda:invoke", {"FunctionName": ...})',
        node,
    )


def activity_shape(node: ast.Call) -> CompileError | None:
    """What is wrong with how many arguments activity() is given."""
    if 1 <= len(node.args) <= 2:
        return None
    return CompileError(
        "activity takes the activity ARN and its input: "
        'activity("arn:aws:states:<region>:<account>:activity:review", {...})',
        node,
    )


def activity_called(node: ast.Call, called: Integration) -> Integration | CompileError:
    """What activity() calls, given what its resource names."""
    if called.kind == "substituted":
        called = replace(called, name="activity")
    elif called.kind != "activity":
        return CompileError(
            "activity takes an activity ARN, "
            "arn:aws:states:<region>:<account>:activity:<name>, or a ${...} "
            "filled in when the machine is deployed; call other resources "
            "with task() or aws.sdk",
            node.args[0] if node.args else node,
        )
    for keyword in node.keywords:
        if keyword.arg not in {"timeout", "heartbeat", "retry"}:
            return CompileError(
                "activity takes timeout=, heartbeat= and retry=; put what "
                "the worker reads in its input",
                keyword,
            )
    return called


def second_argument(node: ast.Call) -> ast.expr | None:
    """The arguments of task() or the input of activity(), if given."""
    return node.args[1] if len(node.args) == 2 else None


def operation_named(node: ast.Call, target: str) -> tuple[str, str, str] | CompileError:
    """The kind of integration, the service and the operation that a call of
    sfnx.aws names."""
    match target.split("."):
        case ["sfnx", "aws", "sdk" | "optimized" as kind, service, operation]:
            return kind, service, operation
        case _:
            return CompileError(OPERATION_USAGE, node)


OPERATION_USAGE = (
    "call an operation of a service: aws.sdk.<service>.<operation>"
    "(...), such as aws.sdk.dynamodb.update_item(...), or "
    "aws.optimized.<service>.<operation>(...)"
)


def operation_options(node: ast.Call) -> list[ast.keyword]:
    """The keywords of an operation call that set the Task."""
    return [k for k in node.keywords if k.arg in {*TASK_OPTIONS, "retry"}]


def resource_text(node: ast.expr) -> str | CompileError:
    """The resource ARN of a task() or an activity(), given what is written for
    it."""
    text = constant_text(node)
    if text is None:
        return CompileError(
            "the resource is a literal ARN string, as Step Functions requires", node
        )
    return text


def missing_arguments(
    node: ast.Call, called: Integration, written: ast.expr | None
) -> CompileError | None:
    """What is wrong with the arguments written for a task: some its
    integration needs that are not there, or some it does not have."""
    if written is not None:
        return check_arguments(written, called)
    if not called.required:
        return None
    return CompileError(
        f"{called.name} needs {', '.join(sorted(called.required))}: "
        "pass them as task(resource, {...})",
        node,
    )


def missing_token(
    node: ast.Call, called: Integration, arguments: Expr | None
) -> CompileError | None:
    """What is wrong with a task that waits for a token it does not give."""
    if called.pattern != ".waitForTaskToken":
        return None
    if arguments is not None and reads_token(arguments):
        return None
    return CompileError(
        "a .waitForTaskToken task waits for its token to come back; pass "
        'context["Task"]["Token"] in the arguments',
        node,
    )


def option_name(keyword: ast.keyword, called: Integration) -> str | CompileError:
    """The option of a task that a keyword gives."""
    if keyword.arg is None or keyword.arg not in TASK_OPTIONS:
        return CompileError(
            "task takes timeout=, heartbeat=, role= and retry=; "
            "put API parameters in the arguments dict",
            keyword,
        )
    if keyword.arg == "role" and called.kind in {"activity", "http"}:
        return CompileError(
            "role= applies to Lambda functions and AWS service "
            "integrations, not to activities or HTTP Tasks",
            keyword,
        )
    return keyword.arg


def options_problem(node: ast.Call, options: Mapping[str, Expr]) -> CompileError | None:
    """What is wrong with the values of the options of a task."""
    for name in ("timeout", "heartbeat"):
        problem = check_seconds(node, name, options[name]) if name in options else None
        if problem is not None:
            return problem
    problem = check_role(node, options["role"]) if "role" in options else None
    if problem is not None:
        return problem
    timeout, heartbeat = (
        options[name].template if name in options else None
        for name in ("timeout", "heartbeat")
    )
    if isinstance(timeout, int) and isinstance(heartbeat, int) and heartbeat >= timeout:
        return CompileError("heartbeat must be shorter than timeout", node)
    return None


def task_state(
    node: ast.Call,
    resource: str,
    called: Integration,
    arguments: Expr | None,
    options: Mapping[str, Expr],
) -> StateCall:
    """The Task of a call, named after what it calls."""
    state: dict[str, object] = {"Type": "Task", "Resource": resource}
    if arguments is not None:
        state["Arguments"] = arguments
    elif called.kind in {"sdk", "optimized"}:
        # Step Functions requires Arguments for service integrations.
        state["Arguments"] = {}
    fields = {"timeout": "TimeoutSeconds", "heartbeat": "HeartbeatSeconds"}
    for option, name in fields.items():
        if option in options:
            state[name] = options[option]
    if "role" in options:
        state["Credentials"] = {"RoleArn": options["role"]}
    target = called_target(resource, state.get("Arguments"))
    name = called.name if target is None else f"{called.name} {target}"
    return StateCall(node, name, state, retry_option(node), called.result)


def composed_state(
    node: ast.Call, function: str, state: dict[str, object], result: Type | None
) -> StateCall:
    """parallel() or a map: a state built from functions compiled as scopes
    of their own."""
    name = "parallel" if function == "parallel" else "map"
    return StateCall(node, name, state, retry_option(node), result)


def check_arguments(node: ast.expr, called: Integration) -> CompileError | None:
    """The keys of a literal arguments dict against the API."""
    if not isinstance(node, ast.Dict):
        return None
    # Any other key is a dict ** unpacks, whose keys are known only when it
    # runs.
    keys: dict[str, ast.expr] = {}
    for key, value in zip(node.keys, node.values, strict=False):
        name = constant_text(key)
        if name is None:
            continue
        keys[name] = value
        if called.allowed is not None and name not in called.allowed:
            hint = spelled(name, called.allowed)
            return CompileError(f"{called.name} has no argument {name}{hint}", key)
        expected = None if called.arguments is None else called.arguments.field(name)
        problem = check_fields(value, expected, called)
        if problem is not None:
            return problem
    if any(constant_text(key) is None for key in node.keys):
        return None
    missing = called.required - keys.keys()
    if missing:
        return CompileError(
            f"{called.name} needs {', '.join(sorted(missing))} in the arguments", node
        )
    return http_problem(node, keys) if called.kind == "http" else None


def http_problem(
    node: ast.expr, arguments: Mapping[str, ast.expr]
) -> CompileError | None:
    """What is wrong with the arguments of an HTTP Task: no connection, or a
    Method that is none of HTTP."""
    if not {"Authentication", "InvocationConfig"} & arguments.keys():
        return CompileError(
            "an HTTP Task needs a connection: "
            '"InvocationConfig": {"ConnectionArn": ...}',
            node,
        )
    method = arguments.get("Method")
    if isinstance(method, ast.Constant) and method.value not in HTTP_METHODS:
        return CompileError(
            f"Method is one of {', '.join(sorted(HTTP_METHODS))}", method
        )
    return None


def check_fields(
    node: ast.expr, expected: Type | None, called: Integration
) -> CompileError | None:
    """The keys of the literal dicts in an argument against the fields its
    shape has at each level, as Step Functions rejects a key it does not
    know. A value written some other way is left to Step Functions."""
    if expected is None:
        return None
    inner: list[tuple[ast.expr, Type | None]] = []
    if isinstance(node, ast.List):
        inner = [(item, expected.items) for item in node.elts]
    if isinstance(node, ast.Dict):
        fields = None if expected.fields is None else dict(expected.fields)
        for key, value in zip(node.keys, node.values, strict=False):
            name = constant_text(key)
            # Any other key is a dict ** unpacks.
            if name is None:
                continue
            if fields is None:
                inner.append((value, expected.values))
                continue
            if name not in fields:
                hint = spelled(name, fields)
                unknown = CompileError(
                    f"{called.name} has no field {name} here{hint}", key
                )
                return first_problem(inner, called) or unknown
            inner.append((value, fields[name]))
    return first_problem(inner, called)


def first_problem(
    values: Sequence[tuple[ast.expr, Type | None]], called: Integration
) -> CompileError | None:
    """What is wrong with the first of the values that does not fit its type."""
    for value, expected in values:
        problem = check_fields(value, expected, called)
        if problem is not None:
            return problem
    return None


def spelled(key: str, known: Iterable[str]) -> str:
    """A hint for a key an integration does not have: the one it has that
    differs only in case, such as DbInstanceIdentifier for botocore's
    DBInstanceIdentifier, or else the closest."""
    names = sorted(known)
    same = [name for name in names if name.lower() == key.lower()]
    close = same or difflib.get_close_matches(key, names, n=1)
    return f"; did you mean {close[0]}?" if close else ""


def check_seconds(node: ast.Call, name: str, value: Expr) -> CompileError | None:
    """What is wrong with timeout= or heartbeat=."""
    seconds = value.template
    if isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
        if not (isinstance(seconds, int) and 0 < seconds <= MAX_SECONDS):
            return CompileError(
                f"{name} is whole seconds from 1 to {MAX_SECONDS:,}", node
            )
    elif value.type is not None and value.type.kinds != {NUMBER}:
        return CompileError(
            f"{name} is a number of seconds, not {article(value.type.describe())}", node
        )
    return None


def check_role(node: ast.Call, value: Expr) -> CompileError | None:
    """role= is the ARN of an IAM role; Step Functions rejects a definition
    whose RoleArn is null."""
    if value.type is not None and value.type.kinds != {STRING}:
        return CompileError(
            f"role is the ARN of an IAM role, not {article(value.type.describe())}",
            node,
        )
    return None


def integration_pattern(node: ast.Call) -> tuple[str, ast.expr | None] | CompileError:
    """pattern=".sync", ".sync:2" or ".waitForTaskToken" of an operation call,
    which ends its resource ARN, and the value written for it."""
    value = next((k.value for k in node.keywords if k.arg == "pattern"), None)
    if value is None:
        return "", None
    if not (isinstance(value, ast.Constant) and isinstance(value.value, str)):
        return CompileError(
            "pattern is a literal string, as the resource ARN ends with it: "
            'pattern=".waitForTaskToken"',
            value,
        )
    return value.value, value


def operation_arguments(node: ast.Call) -> ast.expr | CompileError:
    """The Arguments of an operation call: its keyword arguments in PascalCase,
    and the dicts ** unpacks, as a dict written in their place. A dict unpacked
    on its own is the Arguments as it is, as task(resource, arguments) takes
    it."""
    if node.args:
        return CompileError(
            "pass the API parameters by name, in PascalCase: TableName=...",
            node.args[0],
        )
    keys: list[ast.expr | None] = []
    values: list[ast.expr] = []
    for keyword in node.keywords:
        if keyword.arg is None:
            keys.append(None)
        elif keyword.arg in {*TASK_OPTIONS, "retry", "pattern"}:
            continue
        elif keyword.arg[:1].isupper():
            keys.append(ast.copy_location(ast.Constant(keyword.arg), keyword))
        else:
            return CompileError(
                "API parameters are PascalCase, and timeout=, heartbeat=, "
                f"role=, retry= and pattern= set the Task; {keyword.arg} is "
                "neither",
                keyword,
            )
        values.append(keyword.value)
    if keys == [None]:
        return values[0]
    return ast.copy_location(ast.Dict(keys, values), node)


def retry_option(node: ast.Call) -> ast.expr | None:
    return next((k.value for k in node.keywords if k.arg == "retry"), None)


# The argument that names what an operation acts on, by service and action,
# and how to read the name out of an ARN written there.
TARGETS = {
    ("lambda", "invoke"): "FunctionName",
    ("dynamodb", "putItem"): "TableName",
    ("sns", "publish"): "TopicArn",
}


def called_target(resource: str, arguments: object) -> str | None:
    """What a Task on a line of its own calls, for its name: the function a
    Lambda invoke runs, the table a DynamoDB putItem writes, the topic an SNS
    publish sends to, where the argument is a string the definition holds as
    written. A value read at run time, or a ${...} placeholder filled in at
    deployment, names nothing a reader knows, so the action alone names the
    state."""
    operation = re.sub(rf"{PARTITION}:states:::(?:aws-sdk:)?", "", resource)
    service, _, action = operation.partition(":")
    action = action.split(".", 1)[0]
    argument = TARGETS.get((service, action))
    fields = template_of(arguments)
    if argument is None or not isinstance(fields, dict):
        return None
    value = template_of(fields.get(argument))
    if not isinstance(value, str) or value.startswith("{%") or "${" in value:
        return None
    if service == "lambda":
        # A name, a partial ARN `123456789012:function:name` or a full one,
        # with or without a version or an alias after it.
        _, found, after = value.partition(":function:")
        return (after if found else value).split(":", 1)[0]
    if service == "dynamodb":
        return value.rpartition("table/")[2]
    return value.rpartition(":")[2]
