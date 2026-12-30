"""ASL error names, from the exception classes that raise and except name."""

import ast
import builtins
import difflib
from dataclasses import dataclass

from sfnx.diagnostics_logic import CompileError
from sfnx.expressions_logic import json_number
from sfnx.module_logic import Module, Names, attributes, held, qualified

# The errors Step Functions reports in JSONata workflows that a Retry or Catch
# can name. States.Runtime is left out because nothing catches it.
STATES = {
    "DataLimitExceeded": "States.DataLimitExceeded",
    "ExceedToleratedFailureThreshold": "States.ExceedToleratedFailureThreshold",
    "HeartbeatTimeout": "States.HeartbeatTimeout",
    "HttpSocket": "States.Http.Socket",
    "ItemReaderFailed": "States.ItemReaderFailed",
    "Permissions": "States.Permissions",
    "QueryEvaluationError": "States.QueryEvaluationError",
    "ResultWriterFailed": "States.ResultWriterFailed",
    "TaskFailed": "States.TaskFailed",
    "Timeout": "States.Timeout",
}

EVERYTHING = "States.ALL"

DEFINE = "define your own: class OrderFailed(Exception): pass"


@dataclass(frozen=True)
class SdkError:
    """An error of a service, whose model says how the AWS SDK for Java names
    it: the service and the error of aws.sdk.<service>.errors.<Exception>, and
    where the source names it."""

    service: str
    name: str
    node: ast.expr


def error_named(node: ast.expr, context: Module) -> str | SdkError | CompileError:
    """The error name of an exception class. Exception stands for States.ALL.

    Nested classes spell dotted names: a class ServiceException inside a class
    Lambda is Lambda.ServiceException, as a Lambda integration reports it. A
    class of this module that assigns error = "..." in its body has that
    name instead, which a class name cannot spell, such as one with spaces.
    """
    chain = attributes(node)
    if chain and chain[0] in context.classes:
        return nested(context.classes[chain[0]], chain[1:], node, context)
    target = qualified(node, context.names)
    if target is not None:
        segments = target.split(".")
        if segments[:2] == ["sfnx", "aws"]:
            return sdk(segments[2:], node)
        if segments[0] == "sfnx" and len(segments) == 2:
            if segments[1] not in STATES:
                return CompileError(f"sfnx has no error named {segments[1]}", node)
            return STATES[segments[1]]
        # Modules are lowercase and classes capitalized, so the name starts
        # at the first class.
        start = next(
            (i for i, s in enumerate(segments) if s[:1].isupper()), len(segments) - 1
        )
        return ".".join(segment(s) for s in segments[start:])
    if isinstance(node, ast.Name):
        if node.id == "Exception":
            return EVERYTHING
        builtin = getattr(builtins, node.id, None)
        if isinstance(builtin, type) and issubclass(builtin, BaseException):
            return CompileError(
                f"{node.id} is a Python exception and has no ASL error name; {DEFINE}",
                node,
            )
        return CompileError(f"{node.id} is not defined; {DEFINE}, or import it", node)
    return CompileError(f"name an exception class here; {DEFINE}", node)


def sdk(path: list[str], node: ast.expr) -> str | SdkError | CompileError:
    """The error of aws.sdk.<service>.errors.<Exception>, or of
    aws.optimized.lambda_.errors.<Error>. The service is named as the resource
    ARN names it, with a _ after a Python keyword: lambda_ is lambda."""
    if len(path) == 4 and path[0] == "optimized" and path[2] == "errors":
        return optimized_error(path[1], path[3], node)
    if len(path) != 4 or path[0] != "sdk" or path[2] != "errors":
        return CompileError(
            "an SDK integration's error is aws.sdk.<service>.errors.<Exception>, "
            "such as aws.sdk.dynamodb.errors.ConditionalCheckFailedException",
            node,
        )
    return SdkError(path[1], path[3], node)


# The errors a lambda:invoke Task reports, as the Step Functions
# documentation names them ("Handle transient Lambda service exceptions" in
# its best practices): the four transient service exceptions it retries, the
# one of exceeding the invocations, and the one runtimes historically
# reported an unhandled error of the function as.
# A timeout of the function in a newer runtime is Sandbox.Timedout, which
# does not start with Lambda.
LAMBDA_ERRORS = frozenset(
    {
        "ClientExecutionTimeoutException",
        "ServiceException",
        "AWSLambdaException",
        "SdkClientException",
        "TooManyRequestsException",
        "Unknown",
    }
)


def optimized_error(service: str, name: str, node: ast.expr) -> str | CompileError:
    """Lambda.<Error> for aws.optimized.lambda_.errors.<Error>, of the names
    the Step Functions documentation gives a lambda:invoke Task: the other
    optimized integrations' errors are spelled with nested classes."""
    if service != "lambda_":
        return CompileError(
            "an optimized integration's error is a class named as the "
            "integration reports it, nested for a dotted name; "
            "aws.optimized.lambda_.errors.<Error> names those of lambda:invoke",
            node,
        )
    if name not in LAMBDA_ERRORS:
        close = difflib.get_close_matches(name, sorted(LAMBDA_ERRORS), n=3)
        hint = f"; did you mean {' or '.join(close)}?" if close else ""
        return CompileError(
            f"aws.optimized.lambda_.errors names {', '.join(sorted(LAMBDA_ERRORS))}"
            f", not {name}{hint} (Sandbox.Timedout and others are nested classes)",
            node,
        )
    return f"Lambda.{name}"


def nested(
    outer: ast.ClassDef, path: list[str], node: ast.expr, context: Module
) -> str | CompileError:
    """The error name of a class of this module, by the names of the classes
    inside it that lead to another."""
    current = outer
    names = [outer.name]
    for name in path:
        inner = next(
            (s for s in current.body if isinstance(s, ast.ClassDef) and s.name == name),
            None,
        )
        if inner is None:
            return CompileError(
                f"{'.'.join(names)} has no class {name}; define it inside "
                f"class {current.name}",
                node,
            )
        current = inner
        names.append(name)
    name = defined(current, context)
    if isinstance(name, CompileError):
        return name
    written = declared_name(current)
    if written is not None:
        return written
    return ".".join(segment(n) for n in names)


def declared_name(node: ast.ClassDef) -> str | CompileError | None:
    """The name a class declares with error = "..." in its body, if any."""
    for statement in node.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
        else:
            continue
        if not any(isinstance(t, ast.Name) and t.id == "error" for t in targets):
            continue
        value = statement.value
        if not (isinstance(value, ast.Constant) and isinstance(value.value, str)):
            return CompileError(
                'error is the ASL error name, written as a string: error = "..."',
                value,
            )
        if not value.value:
            return CompileError("an ASL error name has at least one character", value)
        if value.value.startswith("States."):
            return CompileError(
                "error names starting with States. are reserved for Step Functions; "
                "name the errors sfnx exports, such as Timeout, instead",
                value,
            )
        return value.value
    return None


def defined(node: ast.ClassDef, context: Module) -> str | CompileError:
    """A class of this module. ASL error names are flat, so it derives from
    Exception directly."""
    bases = node.bases
    if (
        len(bases) != 1
        or node.keywords
        or not isinstance(bases[0], ast.Name)
        or bases[0].id != "Exception"
        or "Exception" in context.classes
        or "Exception" in context.names
    ):
        location = bases[0] if bases else node
        return CompileError(
            f"ASL error names have no hierarchy; derive {node.name} from Exception "
            "directly, and catch several with except (A, B)",
            location,
        )
    return node.name


def segment(name: str) -> str:
    """One segment of an ASL error name, from the name of a class.

    ASL takes any characters in an error name, and a Python class name cannot
    start with a digit, so a leading _ is dropped where the rest is not a name
    on its own: _416 spells 416, while _Internal stays _Internal, which ASL
    takes as written.
    """
    if name.startswith("_"):
        rest = name[1:]
        if rest and not rest.isidentifier():
            return rest
    return name


def raised(node: ast.expr, context: Module) -> str | SdkError | CompileError:
    """The error name for a raise, which cannot be a Step Functions name."""
    name = error_named(node, context)
    if not isinstance(name, str):
        return name
    if name == EVERYTHING:
        return CompileError(f"raise names one error; {DEFINE}", node)
    if name.startswith("States."):
        return CompileError(
            f"error names starting with States. are reserved for Step Functions; "
            f"{DEFINE}",
            node,
        )
    return name


def errors_of(retrier: dict[str, object]) -> list[str | SdkError]:
    """The ErrorEquals of a retrier that retriers gives."""
    errors = retrier.get("ErrorEquals")
    listed = errors if isinstance(errors, list) else []
    return [error for error in listed if isinstance(error, (str, SdkError))]


def with_errors(retrier: dict[str, object], names: list[str]) -> dict[str, object]:
    """A retrier with the names of its errors for its ErrorEquals."""
    return {**retrier, "ErrorEquals": names}


MAX_SECONDS = 99_999_999
MAX_DELAY = 31_622_400
RETRIER_FIELDS = (
    "ErrorEquals",
    "IntervalSeconds",
    "MaxAttempts",
    "BackoffRate",
    "MaxDelaySeconds",
    "JitterStrategy",
)
EXAMPLE = 'retry=[{"ErrorEquals": [Timeout], "MaxAttempts": 3}]'


def caught(
    types: list[ast.expr], context: Module
) -> list[str | SdkError] | CompileError:
    """The ErrorEquals of an except clause or a retrier."""
    names: list[str | SdkError] = []
    for node in types:
        name = error_named(node, context)
        if isinstance(name, CompileError):
            return name
        names.append(name)
    if EVERYTHING in names and len(names) > 1:
        return CompileError(
            "Exception matches every error; list it on its own", types[0]
        )
    return names


def retriers(
    node: ast.expr, context: Module, names: Names
) -> list[dict[str, object]] | CompileError:
    """retry=, a list of ASL retriers written as dicts with error classes: the
    ErrorEquals of each holds what caught gives.

    A name assigned outside the machine is read as what it holds, so a retrier
    ASL repeats state by state is written once and named where it is used."""
    listed = held(node, names)
    if isinstance(listed, CompileError):
        return listed
    if not isinstance(listed, ast.List) or not listed.elts:
        return CompileError(f"retry is a list of retriers: {EXAMPLE}", listed)
    result = []
    for position, element in enumerate(listed.elts):
        found = retrier(element, context, names, position == len(listed.elts) - 1)
        if isinstance(found, CompileError):
            return found
        result.append(found)
    return result


def retrier(
    node: ast.expr, context: Module, names: Names, last: bool
) -> dict[str, object] | CompileError:
    """One retrier of a list, the last of it or not."""
    element = held(node, names)
    if isinstance(element, CompileError):
        return element
    if not isinstance(element, ast.Dict):
        return CompileError(f"a retrier is a dict: {EXAMPLE}", element)
    found: dict[str, object] = {}
    for key, written in zip(element.keys, element.values, strict=False):
        name = key.value if isinstance(key, ast.Constant) else None
        if not (isinstance(name, str) and name in RETRIER_FIELDS):
            return CompileError(
                f"retrier fields are {', '.join(RETRIER_FIELDS)}", key or written
            )
        value = held(written, names)
        if isinstance(value, CompileError):
            return value
        given = (
            errors_listed(value, context, names)
            if name == "ErrorEquals"
            else retrier_setting(name, value)
        )
        if isinstance(given, CompileError):
            return given
        found[name] = given
    errors = found.get("ErrorEquals")
    if not isinstance(errors, list):
        return CompileError(f"a retrier needs ErrorEquals: {EXAMPLE}", element)
    if EVERYTHING in errors and not last:
        return CompileError(
            "a retrier for Exception matches every error, so it comes last", element
        )
    return found


def errors_listed(
    node: ast.expr, context: Module, names: Names
) -> list[str | SdkError] | CompileError:
    """The ErrorEquals of a retrier."""
    if not isinstance(node, (ast.List, ast.Tuple)) or not node.elts:
        return CompileError(
            "ErrorEquals is a list of exception classes: [Timeout, TaskFailed]", node
        )
    types = []
    for element in node.elts:
        value = held(element, names)
        if isinstance(value, CompileError):
            return value
        types.append(value)
    return caught(types, context)


def retrier_setting(name: str, node: ast.expr) -> int | float | str | CompileError:
    """The value of a field of a retrier other than its ErrorEquals."""
    value = node.value if isinstance(node, ast.Constant) else None
    ranges = {
        "IntervalSeconds": (1, MAX_SECONDS),
        "MaxAttempts": (0, MAX_SECONDS),
        "MaxDelaySeconds": (1, MAX_DELAY),
    }
    if name in ranges:
        low, high = ranges[name]
        if not (type(value) is int and low <= value <= high):
            return CompileError(
                f"{name} is a whole number from {low} to {high:,}", node
            )
        return value
    if name == "BackoffRate":
        if not (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value >= 1
            and json_number(value)
        ):
            return CompileError("BackoffRate is a number of 1.0 or more", node)
        return value
    if isinstance(value, str) and value in ("FULL", "NONE"):
        return value
    return CompileError('JitterStrategy is "FULL" or "NONE"', node)
