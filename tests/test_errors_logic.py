"""What is read as the name of an error, and the retriers that name them. The
names of the errors and the ranges of a retrier are those of the Amazon States
Language and of the Step Functions documentation."""

import ast

import pytest

from sfnx.diagnostics import accepted
from sfnx.errors_logic import (
    SdkError,
    caught,
    declared_name,
    defined,
    error_named,
    errors_listed,
    errors_of,
    nested,
    optimized_error,
    raised,
    retrier,
    retrier_setting,
    retriers,
    sdk,
    segment,
    with_errors,
)
from sfnx.module_logic import Constant, Module, Names, module
from tests.tables import node, told


def read(source: str) -> Module:
    """What a module binds."""
    return accepted(module(ast.parse(source), source))


def written(source: str) -> ast.ClassDef:
    """The node of a class written in Python."""
    (tree,) = ast.parse(source).body
    assert isinstance(tree, ast.ClassDef)
    return tree


CONTEXT = read("""\
import sfnx
import shop.errors
import shop.order
from sfnx import Timeout, aws
from shop import Lambda as L, OrderFailed as Failed


class TooLarge(Exception):
    pass


class Named(Exception):
    error = "Order not found"


class Reserved(Exception):
    error = "States.Timeout"


class Sandbox(Exception):
    class Timedout(Exception):
        class _416(Exception):
            pass

    class Other(Exception):
        error: str = "Its own"


class Wrong(TooLarge):
    pass
""")
OWN_EXCEPTION = read("class Exception: pass")
IMPORTED_EXCEPTION = read("from shop import Exception")
AT = node("x")
SQS = SdkError("sqs", "QueueDoesNotExistException", AT)
DEFINE = "define your own: class OrderFailed(Exception): pass"
PYTHON = f"is a Python exception and has no ASL error name; {DEFINE}"
AN_SDK_ERROR = (
    "<string>:1:1: an SDK integration's error is aws.sdk.<service>.errors.<Exception>, "
    "such as aws.sdk.dynamodb.errors.ConditionalCheckFailedException"
)
OPTIMIZED = (
    "<string>:1:1: an optimized integration's error is a class named as the "
    "integration reports it, nested for a dotted name; "
    "aws.optimized.lambda_.errors.<Error> names those of lambda:invoke"
)
LAMBDA = (
    "<string>:1:1: aws.optimized.lambda_.errors names AWSLambdaException, "
    "ClientExecutionTimeoutException, SdkClientException, ServiceException, "
    "TooManyRequestsException, Unknown, not "
)
NESTED = " (Sandbox.Timedout and others are nested classes)"
RESERVED = (
    "error names starting with States. are reserved for Step Functions; "
    "name the errors sfnx exports, such as Timeout, instead"
)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        # Classes of the module.
        ("TooLarge", "TooLarge"),
        ("Named", "Order not found"),
        ("Sandbox.Timedout", "Sandbox.Timedout"),
        ("Sandbox.Timedout._416", "Sandbox.Timedout.416"),
        ("Sandbox.Other", "Its own"),
        (
            "TooLarge.Inner",
            (
                "<string>:1:1: TooLarge has no class Inner; define it "
                "inside class TooLarge"
            ),
        ),
        # Imported ones, from the first class of the name on.
        ("Failed", "OrderFailed"),
        ("L.ServiceException", "Lambda.ServiceException"),
        ("L._416", "Lambda.416"),
        ("shop.errors.NotFound", "NotFound"),
        ("shop.order.failed", "failed"),
        # The errors a Retry or a Catch can name.
        ("Exception", "States.ALL"),
        ("Timeout", "States.Timeout"),
        ("sfnx.DataLimitExceeded", "States.DataLimitExceeded"),
        (
            "sfnx.ExceedToleratedFailureThreshold",
            "States.ExceedToleratedFailureThreshold",
        ),
        ("sfnx.HeartbeatTimeout", "States.HeartbeatTimeout"),
        ("sfnx.HttpSocket", "States.Http.Socket"),
        ("sfnx.ItemReaderFailed", "States.ItemReaderFailed"),
        ("sfnx.Permissions", "States.Permissions"),
        ("sfnx.QueryEvaluationError", "States.QueryEvaluationError"),
        ("sfnx.ResultWriterFailed", "States.ResultWriterFailed"),
        ("sfnx.TaskFailed", "States.TaskFailed"),
        ("sfnx.Timeout", "States.Timeout"),
        # Nothing catches States.Runtime.
        ("sfnx.Runtime", "<string>:1:1: sfnx has no error named Runtime"),
        # Errors of the services.
        (
            "aws.sdk.sqs.errors.QueueDoesNotExistException",
            (
                "('sqs', 'QueueDoesNotExistException', "
                "'aws.sdk.sqs.errors.QueueDoesNotExistException')"
            ),
        ),
        (
            "sfnx.aws.sdk.s3.errors.S3Exception",
            "('s3', 'S3Exception', 'sfnx.aws.sdk.s3.errors.S3Exception')",
        ),
        ("aws.optimized.lambda_.errors.Unknown", "Lambda.Unknown"),
        ("aws.sdk.sqs", AN_SDK_ERROR),
        # What names no error.
        ("ValueError", f"<string>:1:1: ValueError {PYTHON}"),
        ("TimeoutError", f"<string>:1:1: TimeoutError {PYTHON}"),
        ("BaseException", f"<string>:1:1: BaseException {PYTHON}"),
        ("Missing", f"<string>:1:1: Missing is not defined; {DEFINE}, or import it"),
        ("print", f"<string>:1:1: print is not defined; {DEFINE}, or import it"),
        ("int", f"<string>:1:1: int is not defined; {DEFINE}, or import it"),
        ("f()", f"<string>:1:1: name an exception class here; {DEFINE}"),
        ("'Failed'", f"<string>:1:1: name an exception class here; {DEFINE}"),
        ("missing.Failed", f"<string>:1:1: name an exception class here; {DEFINE}"),
    ],
)
def test_error_named(code, expected):
    assert str(told(error_named(node(code), CONTEXT))) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (["sdk", "sqs", "errors", "QueueDoesNotExistException"], SQS),
        # Whether the service has it is for its model to say.
        (["sdk", "nope", "errors", "X"], SdkError("nope", "X", AT)),
        (["optimized", "lambda_", "errors", "Unknown"], "Lambda.Unknown"),
    ],
)
def test_sdk(path, expected):
    assert sdk(path, AT) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (["optimized", "sqs", "errors", "X"], OPTIMIZED),
        ([], AN_SDK_ERROR),
        (["sdk"], AN_SDK_ERROR),
        (["sdk", "sqs", "errors"], AN_SDK_ERROR),
        (["sdk", "sqs", "errors", "X", "Y"], AN_SDK_ERROR),
        (["sdk", "sqs", "exceptions", "X"], AN_SDK_ERROR),
        (["other", "sqs", "errors", "X"], AN_SDK_ERROR),
        (["optimized", "lambda_", "invoke", "X"], AN_SDK_ERROR),
    ],
)
def test_sdk_refuses(path, expected):
    assert str(sdk(path, AT)) == expected


@pytest.mark.parametrize(
    ("service", "name", "expected"),
    [
        (
            "lambda_",
            "ClientExecutionTimeoutException",
            "Lambda.ClientExecutionTimeoutException",
        ),
        ("lambda_", "ServiceException", "Lambda.ServiceException"),
        ("lambda_", "AWSLambdaException", "Lambda.AWSLambdaException"),
        ("lambda_", "SdkClientException", "Lambda.SdkClientException"),
        ("lambda_", "TooManyRequestsException", "Lambda.TooManyRequestsException"),
        ("lambda_", "Unknown", "Lambda.Unknown"),
        ("lambda_", "Timedout", f"{LAMBDA}Timedout{NESTED}"),
        ("lambda_", "Unknow", f"{LAMBDA}Unknow; did you mean Unknown?{NESTED}"),
        (
            "lambda_",
            "ServiceExceptio",
            (
                f"{LAMBDA}ServiceExceptio; did you mean ServiceException or "
                f"SdkClientException?{NESTED}"
            ),
        ),
        ("lambda", "Unknown", OPTIMIZED),
        ("sqs", "Unknown", OPTIMIZED),
    ],
)
def test_optimized_error(service, name, expected):
    assert str(optimized_error(service, name, AT)) == expected


@pytest.mark.parametrize(
    ("outer", "path", "expected"),
    [
        ("Sandbox", [], "Sandbox"),
        ("Sandbox", ["Timedout"], "Sandbox.Timedout"),
        ("Sandbox", ["Timedout", "_416"], "Sandbox.Timedout.416"),
        # A name of its own is the whole name.
        ("Sandbox", ["Other"], "Its own"),
        (
            "Sandbox",
            ["Missing"],
            (
                "<string>:1:1: Sandbox has no class Missing; define it inside class "
                "Sandbox"
            ),
        ),
        (
            "Sandbox",
            ["Timedout", "_500"],
            (
                "<string>:1:1: Sandbox.Timedout has no class _500; define it inside class "
                "Timedout"
            ),
        ),
        (
            "Wrong",
            [],
            (
                "<string>:29:13: ASL error names have no hierarchy; derive Wrong from "
                "Exception directly, and catch several with except (A, B)"
            ),
        ),
        ("Reserved", [], f"<string>:17:13: {RESERVED}"),
    ],
)
def test_nested(outer, path, expected):
    assert str(nested(CONTEXT.classes[outer], path, AT, CONTEXT)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("class E(Exception): pass", "None"),
        ("class E(Exception): error = 'E'", "E"),
        ("class E(Exception): error = 'Order not found'", "Order not found"),
        ("class E(Exception): error: str = '注文'", "注文"),
        ("class E(Exception): a = error = 'E'", "E"),
        ("class E(Exception): 'doc'; x = 1; error: str; error = 'E'", "E"),
        # Not one that Step Functions reserves.
        ("class E(Exception): error = 'States'", "States"),
        ("class E(Exception): error = 'states.Timeout'", "states.Timeout"),
        ("class E(Exception): error: str", "None"),
        ("class E(Exception): a.error = 'E'", "None"),
        ("class E(Exception): error = 'States.Timeout'", f"<string>:1:29: {RESERVED}"),
        (
            "class E(Exception): error = ''",
            "<string>:1:29: an ASL error name has at least one character",
        ),
        (
            "class E(Exception): error = 1",
            (
                "<string>:1:29: error is the ASL error name, written as a string: "
                'error = "..."'
            ),
        ),
        (
            "class E(Exception): error: str = f()",
            (
                "<string>:1:34: error is the ASL error name, written as a string: "
                'error = "..."'
            ),
        ),
    ],
)
def test_declared_name(source, expected):
    assert str(declared_name(written(source))) == expected


HIERARCHY = (
    "ASL error names have no hierarchy; derive E from Exception directly, and "
    "catch several with except (A, B)"
)


@pytest.mark.parametrize(
    ("source", "context", "expected"),
    [
        ("class E(Exception): pass", CONTEXT, "E"),
        ("class E: pass", CONTEXT, f"<string>:1:1: {HIERARCHY}"),
        ("class E(TooLarge): pass", CONTEXT, f"<string>:1:9: {HIERARCHY}"),
        ("class E(ValueError): pass", CONTEXT, f"<string>:1:9: {HIERARCHY}"),
        ("class E(a.Exception): pass", CONTEXT, f"<string>:1:9: {HIERARCHY}"),
        ("class E(Exception, A): pass", CONTEXT, f"<string>:1:9: {HIERARCHY}"),
        ("class E(Exception, k=M): pass", CONTEXT, f"<string>:1:9: {HIERARCHY}"),
        # An Exception that is not Python's.
        ("class E(Exception): pass", OWN_EXCEPTION, f"<string>:1:9: {HIERARCHY}"),
        ("class E(Exception): pass", IMPORTED_EXCEPTION, f"<string>:1:9: {HIERARCHY}"),
    ],
)
def test_defined(source, context, expected):
    assert str(defined(written(source), context)) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Name", "Name"),
        ("_416", "416"),
        ("_4xx", "4xx"),
        ("_Internal", "_Internal"),
        ("_", "_"),
        ("__1", "__1"),
        ("a_1", "a_1"),
    ],
)
def test_segment(name, expected):
    assert segment(name) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("TooLarge", "TooLarge"),
        ("Named", "Order not found"),
        ("L.ServiceException", "Lambda.ServiceException"),
        (
            "aws.sdk.s3.errors.S3Exception",
            "('s3', 'S3Exception', 'aws.sdk.s3.errors.S3Exception')",
        ),
        ("Exception", f"<string>:1:1: raise names one error; {DEFINE}"),
        (
            "Timeout",
            (
                "<string>:1:1: error names starting with States. are reserved for Step "
                f"Functions; {DEFINE}"
            ),
        ),
        ("KeyError", f"<string>:1:1: KeyError {PYTHON}"),
    ],
)
def test_raised(code, expected):
    assert str(told(raised(node(code), CONTEXT))) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            {"ErrorEquals": ["States.Timeout", SQS], "MaxAttempts": 1},
            ["States.Timeout", SQS],
        ),
        ({"ErrorEquals": []}, []),
        ({"ErrorEquals": [1, "A", None]}, ["A"]),
        ({"ErrorEquals": "A"}, []),
        ({}, []),
    ],
)
def test_errors_of(given, expected):
    assert errors_of(given) == expected


# As text, which has the order of the fields as well.
@pytest.mark.parametrize(
    ("given", "names", "expected"),
    [
        (
            {"BackoffRate": 2, "ErrorEquals": [SQS], "MaxAttempts": 1},
            ["Sqs.X"],
            "{'BackoffRate': 2, 'ErrorEquals': ['Sqs.X'], 'MaxAttempts': 1}",
        ),
        ({"ErrorEquals": ["A"]}, [], "{'ErrorEquals': []}"),
    ],
)
def test_with_errors(given, names, expected):
    assert str(with_errors(given, names)) == expected


@pytest.mark.parametrize(
    ("types", "expected"),
    [
        ([], "[]"),
        ([node("TooLarge"), node("Timeout")], "['TooLarge', 'States.Timeout']"),
        (
            [node("aws.sdk.s3.errors.S3Exception")],
            "[('s3', 'S3Exception', 'aws.sdk.s3.errors.S3Exception')]",
        ),
        ([node("Exception")], "['States.ALL']"),
        (
            [node("Timeout"), node("Exception")],
            "<string>:1:1: Exception matches every error; list it on its own",
        ),
        ([node("Timeout"), node("OSError")], f"<string>:1:1: OSError {PYTHON}"),
    ],
)
def test_caught(types, expected):
    assert str(told(caught(types, CONTEXT))) == expected


# What names outside the machine hold: each of them stands for what is
# written, wherever it is read.
NAMES = Names(
    {},
    set(),
    {
        "ALL": Constant(node("[{'ErrorEquals': [Timeout]}]"), None, {}),
        "ONE": Constant(node("{'ErrorEquals': [Timeout]}"), None, {}),
        "ERRORS": Constant(node("[Timeout, TooLarge]"), None, {}),
        "ERROR": Constant(node("Timeout"), None, {}),
        "COUNT": Constant(node("5"), None, {}),
        "RUN": Constant(node("f()"), None, {}),
    },
)
RUN = (
    "RUN holds f(), which the compiler would have to run; a name outside the "
    "machine holds JSON data and exception classes"
)
EXAMPLE = 'retry=[{"ErrorEquals": [Timeout], "MaxAttempts": 3}]'
FIELDS = (
    "retrier fields are ErrorEquals, IntervalSeconds, MaxAttempts, BackoffRate, "
    "MaxDelaySeconds, JitterStrategy"
)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (
            (
                "[{'ErrorEquals': [Timeout], 'MaxAttempts': 0}, "
                "{'IntervalSeconds': 2, 'ErrorEquals': [Exception]}]"
            ),
            (
                "[{'ErrorEquals': ['States.Timeout'], 'MaxAttempts': 0}, "
                "{'IntervalSeconds': 2, 'ErrorEquals': ['States.ALL']}]"
            ),
        ),
        ("ALL", "[{'ErrorEquals': ['States.Timeout']}]"),
        ("[ONE]", "[{'ErrorEquals': ['States.Timeout']}]"),
        ("[]", f"<string>:1:1: retry is a list of retriers: {EXAMPLE}"),
        ("3", f"<string>:1:1: retry is a list of retriers: {EXAMPLE}"),
        ("ONE", f"<string>:1:1: retry is a list of retriers: {EXAMPLE}"),
        ("RUN", f"<string>:1:1: {RUN}"),
        ("[ONE, 3]", f"<string>:1:7: a retrier is a dict: {EXAMPLE}"),
        (
            "[{'ErrorEquals': [Exception]}, ONE]",
            (
                "<string>:1:2: a retrier for Exception matches every error, so it comes "
                "last"
            ),
        ),
    ],
)
def test_retriers(code, expected):
    assert str(retriers(node(code), CONTEXT, NAMES)) == expected


@pytest.mark.parametrize(
    ("code", "last", "expected"),
    [
        (
            (
                "{'ErrorEquals': [Timeout], 'IntervalSeconds': 2, 'MaxAttempts': 0, "
                "'BackoffRate': 1.5, 'MaxDelaySeconds': 60, 'JitterStrategy': 'FULL'}"
            ),
            False,
            (
                "{'ErrorEquals': ['States.Timeout'], 'IntervalSeconds': 2, "
                "'MaxAttempts': 0, 'BackoffRate': 1.5, 'MaxDelaySeconds': 60, "
                "'JitterStrategy': 'FULL'}"
            ),
        ),
        ("ONE", False, "{'ErrorEquals': ['States.Timeout']}"),
        (
            "{'ErrorEquals': ERRORS, 'MaxAttempts': COUNT}",
            False,
            "{'ErrorEquals': ['States.Timeout', 'TooLarge'], 'MaxAttempts': 5}",
        ),
        ("{'ErrorEquals': [Exception]}", True, "{'ErrorEquals': ['States.ALL']}"),
        (
            "{'ErrorEquals': [Exception]}",
            False,
            (
                "<string>:1:1: a retrier for Exception matches every error, so it comes "
                "last"
            ),
        ),
        ("[Timeout]", True, f"<string>:1:1: a retrier is a dict: {EXAMPLE}"),
        ("RUN", True, f"<string>:1:1: {RUN}"),
        (
            "{'MaxAttempts': 1}",
            True,
            f"<string>:1:1: a retrier needs ErrorEquals: {EXAMPLE}",
        ),
        ("{}", True, f"<string>:1:1: a retrier needs ErrorEquals: {EXAMPLE}"),
        ("{'ErrorEquals': [Timeout], 'Max': 1}", True, f"<string>:1:28: {FIELDS}"),
        ("{ERROR: 1}", True, f"<string>:1:2: {FIELDS}"),
        ("{1: 1}", True, f"<string>:1:2: {FIELDS}"),
        ("{**x}", True, f"<string>:1:4: {FIELDS}"),
        ("{'MaxAttempts': RUN}", True, f"<string>:1:17: {RUN}"),
        (
            "{'JitterStrategy': 'full'}",
            True,
            '<string>:1:20: JitterStrategy is "FULL" or "NONE"',
        ),
        (
            "{'ErrorEquals': Timeout}",
            True,
            (
                "<string>:1:17: ErrorEquals is a list of exception classes: "
                "[Timeout, TaskFailed]"
            ),
        ),
    ],
)
def test_retrier(code, last, expected):
    assert str(retrier(node(code), CONTEXT, NAMES, last)) == expected


LISTED = "ErrorEquals is a list of exception classes: [Timeout, TaskFailed]"


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("[Timeout, TooLarge]", "['States.Timeout', 'TooLarge']"),
        ("(ERROR,)", "['States.Timeout']"),
        ("[]", f"<string>:1:1: {LISTED}"),
        ("Timeout", f"<string>:1:1: {LISTED}"),
        ("'States.Timeout'", f"<string>:1:1: {LISTED}"),
        ("[Timeout, RUN]", f"<string>:1:11: {RUN}"),
        (
            "['States.Timeout']",
            f"<string>:1:2: name an exception class here; {DEFINE}",
        ),
        (
            "[Timeout, Exception]",
            "<string>:1:2: Exception matches every error; list it on its own",
        ),
    ],
)
def test_errors_listed(code, expected):
    assert str(errors_listed(node(code), CONTEXT, NAMES)) == expected


INTERVAL = "<string>:1:1: IntervalSeconds is a whole number from 1 to 99,999,999"
ATTEMPTS = "<string>:1:1: MaxAttempts is a whole number from 0 to 99,999,999"
DELAY = "<string>:1:1: MaxDelaySeconds is a whole number from 1 to 31,622,400"
RATE = "<string>:1:1: BackoffRate is a number of 1.0 or more"
JITTER = '<string>:1:1: JitterStrategy is "FULL" or "NONE"'


@pytest.mark.parametrize(
    ("name", "code", "expected"),
    [
        ("IntervalSeconds", "0", INTERVAL),
        ("IntervalSeconds", "1", "1"),
        ("IntervalSeconds", "99999999", "99999999"),
        ("IntervalSeconds", "100000000", INTERVAL),
        ("IntervalSeconds", "1.0", INTERVAL),
        ("IntervalSeconds", "True", INTERVAL),
        ("IntervalSeconds", "'1'", INTERVAL),
        ("IntervalSeconds", "x", INTERVAL),
        ("MaxAttempts", "-1", ATTEMPTS),
        ("MaxAttempts", "0", "0"),
        ("MaxAttempts", "99999999", "99999999"),
        ("MaxAttempts", "100000000", ATTEMPTS),
        ("MaxDelaySeconds", "0", DELAY),
        ("MaxDelaySeconds", "1", "1"),
        ("MaxDelaySeconds", "31622400", "31622400"),
        ("MaxDelaySeconds", "31622401", DELAY),
        ("BackoffRate", "0.9", RATE),
        ("BackoffRate", "1", "1"),
        ("BackoffRate", "1.0", "1.0"),
        ("BackoffRate", "2.5", "2.5"),
        ("BackoffRate", "True", RATE),
        ("BackoffRate", "'2'", RATE),
        ("BackoffRate", "None", RATE),
        ("BackoffRate", "1 + 1", RATE),
        # JSON has no such number.
        ("BackoffRate", "1e999", RATE),
        ("JitterStrategy", "'FULL'", "FULL"),
        ("JitterStrategy", "'NONE'", "NONE"),
        ("JitterStrategy", "'full'", JITTER),
        ("JitterStrategy", "None", JITTER),
        ("JitterStrategy", "1", JITTER),
    ],
)
def test_retrier_setting(name, code, expected):
    assert str(retrier_setting(name, node(code))) == expected
