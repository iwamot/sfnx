"""What each function of sfnx.errors reads as the name of an error, and the
retriers that name them."""

import ast
import builtins
import itertools

import pytest

import sfnx
from sfnx.diagnostics import CompileError
from sfnx.errors import (
    EVERYTHING,
    LAMBDA_ERRORS,
    MAX_DELAY,
    MAX_SECONDS,
    STATES,
    attributes,
    caught,
    declared_name,
    defined,
    error_name,
    nested,
    optimized_error,
    raised,
    retrier_field,
    retriers,
    sdk,
    segment,
)
from sfnx.integrations_service import sdk_error
from sfnx.module import Module, module

SOURCE = """\
import sfnx
import shop.errors
from sfnx import Timeout, aws
from shop import Lambda as L, OrderFailed as Failed


class TooLarge(Exception):
    pass


class Named(Exception):
    error = "Order not found"


class Sandbox(Exception):
    class Timedout(Exception):
        class _416(Exception):
            pass

    class Other(Exception):
        error: str = "Its own"


class Wrong(TooLarge):
    pass
"""


def context(source: str = SOURCE) -> Module:
    return module(ast.parse(source), source)


def expr(code: str) -> ast.expr:
    return ast.parse(code, mode="eval").body


def declared(source: str) -> ast.ClassDef:
    (node,) = ast.parse(source).body
    assert isinstance(node, ast.ClassDef)
    return node


# What is written for an error, with its name.
ERRORS = {
    "TooLarge": "TooLarge",
    "Named": "Order not found",
    "Sandbox": "Sandbox",
    "Sandbox.Timedout": "Sandbox.Timedout",
    "Sandbox.Timedout._416": "Sandbox.Timedout.416",
    "Sandbox.Other": "Its own",
    "Failed": "OrderFailed",
    "L.ServiceException": "Lambda.ServiceException",
    "shop.errors.NotFound": "NotFound",
    "aws.sdk.sqs.errors.QueueDoesNotExistException": "Sqs.QueueDoesNotExistException",
    "aws.optimized.lambda_.errors.Unknown": "Lambda.Unknown",
}
RESERVED = {
    "Exception": "States.ALL",
    "Timeout": "States.Timeout",
    **{f"sfnx.{name}": error for name, error in STATES.items()},
}


def test_the_errors_sfnx_exports_are_those_that_have_a_name():
    """States.Runtime is not among them, as nothing catches it."""
    exported = {
        name
        for name in dir(sfnx)
        if isinstance(getattr(sfnx, name), type)
        and issubclass(getattr(sfnx, name), Exception)
    }
    assert STATES.keys() == exported
    assert "States.Runtime" not in STATES.values()


def test_an_error_has_the_name_its_class_spells():
    for code, name in {**ERRORS, **RESERVED}.items():
        assert error_name(expr(code), context()) == name
    exceptions = {
        name
        for name, value in vars(builtins).items()
        if isinstance(value, type) and issubclass(value, BaseException)
    }
    for name in exceptions - {"Exception"}:
        with pytest.raises(CompileError, match=f"{name} is a Python exception"):
            error_name(expr(name), context())
    refused = {
        "Missing": "Missing is not defined; define your own",
        "print": "print is not defined",
        "sfnx.Missing": "sfnx has no error named Missing",
        "TooLarge.Inner": "TooLarge has no class Inner",
        "Wrong": "derive Wrong from Exception directly",
        "f()": "name an exception class here",
        "'Failed'": "name an exception class here",
        "aws.sdk.sqs": "an SDK integration's error is",
    }
    for code, message in refused.items():
        with pytest.raises(CompileError, match=message):
            error_name(expr(code), context())


def test_an_sdk_error_is_a_path_of_four_names():
    node = expr("x")
    for service, name in [("dynamodb", "DynamoDbException"), ("s3", "S3Exception")]:
        path = ["sdk", service, "errors", name]
        assert sdk(path, node) == sdk_error(service, name)
        for wrong in [path[:3], [*path, "More"], ["sdk", service, "x", name], [name]]:
            with pytest.raises(CompileError, match="an SDK integration's error is aws"):
                sdk(wrong, node)
    for name in LAMBDA_ERRORS:
        assert sdk(["optimized", "lambda_", "errors", name], node) == f"Lambda.{name}"
    with pytest.raises(CompileError, match="sqs has no error Zzz"):
        sdk(["sdk", "sqs", "errors", "Zzz"], node)


def test_an_optimized_error_is_one_the_documentation_gives_lambda_invoke():
    documented = ["ClientExecutionTimeoutException", "ServiceException", "Unknown"]
    documented += [
        "AWSLambdaException",
        "SdkClientException",
        "TooManyRequestsException",
    ]
    node = expr("x")
    for name in documented:
        assert optimized_error("lambda_", name, node) == f"Lambda.{name}"
        wrong = name[:-2] + name[-1]
        with pytest.raises(CompileError) as refused:
            optimized_error("lambda_", wrong, node)
        said = f"{', '.join(sorted(documented))}, not {wrong}; did you mean "
        assert said in refused.value.message
        assert name in refused.value.message.partition("did you mean ")[2]
        for service in ["lambda", "sqs", "states"]:
            with pytest.raises(CompileError, match="is a class named as the integrat"):
                optimized_error(service, name, node)


def test_the_names_of_a_dotted_reference_are_all_of_them():
    for size in range(1, 4):
        for names in itertools.product(["a", "B"], repeat=size):
            assert attributes(expr(".".join(names))) == list(names)
            for other in ["f().{}", "[a].{}", "a[0].{}", "'{}'"]:
                assert attributes(expr(other.format(".".join(names)))) == []


def test_a_nested_class_is_named_by_the_classes_around_it():
    found = context()
    outer = found.classes["Sandbox"]
    paths = {
        (): "Sandbox",
        ("Timedout",): "Sandbox.Timedout",
        ("Timedout", "_416"): "Sandbox.Timedout.416",
        ("Other",): "Its own",
    }
    for path, name in paths.items():
        assert nested(outer, list(path), expr("x"), found) == name
        said = f"{'.'.join(['Sandbox', *path])} has no class Zzz; define it inside"
        with pytest.raises(CompileError, match=said):
            nested(outer, [*path, "Zzz"], expr("x"), found)


def test_a_class_declares_its_name_as_a_string():
    before = ["", "    'doc'\n", "    x = 1\n    error: str\n"]
    for start, name in itertools.product(before, ["a", "Order not found", "States"]):
        for line in [
            f"error = {name!r}",
            f"error: str = {name!r}",
            f"a = error = {name!r}",
        ]:
            node = declared(f"class E(Exception):\n{start}    {line}\n")
            assert declared_name(node) == name
        assert (
            declared_name(declared(f"class E(Exception):\n{start}    pass\n")) is None
        )
        for value, message in {
            "1": "written as a string",
            "f()": "written as a string",
            "''": "at least one character",
            "'States.Timeout'": "reserved for Step Functions",
        }.items():
            node = declared(f"class E(Exception):\n{start}    error = {value}\n")
            with pytest.raises(CompileError, match=message):
                declared_name(node)


def test_a_class_of_the_module_derives_from_exception_alone():
    node = declared("class E(Exception): pass")
    assert defined(node, context()) == "E"
    bases = ["", "()", "(TooLarge)", "(ValueError)", "(Exception, A)", "(a.Exception)"]
    for base in [*bases, "(Exception, metaclass=M)"]:
        with pytest.raises(CompileError, match="derive E from Exception directly"):
            defined(declared(f"class E{base}: pass"), context())
    # An Exception that is not Python's.
    for source in ["class Exception: pass", "from shop import Exception"]:
        with pytest.raises(CompileError, match="derive E from Exception directly"):
            defined(node, context(source))


def test_a_segment_drops_the_underscore_python_needs():
    for name in ["416", "4xx", "1"]:
        assert segment("_" + name) == name
    for name in ["_Internal", "Name", "_", "__", "__1", "a_1"]:
        assert segment(name) == name


def test_a_raise_names_one_error_that_is_not_reserved():
    for code, name in ERRORS.items():
        assert raised(expr(code), context()) == name
    for code, name in RESERVED.items():
        message = "raise names one error" if name == EVERYTHING else "are reserved for"
        with pytest.raises(CompileError, match=message):
            raised(expr(code), context())


def test_an_except_catches_each_name_or_everything_alone():
    written = {**ERRORS, "Timeout": "States.Timeout", "Exception": "States.ALL"}
    for size in range(1, 3):
        for codes in itertools.product(written, repeat=size):
            types = [expr(code) for code in codes]
            if "Exception" in codes and size > 1:
                with pytest.raises(CompileError, match="matches every error"):
                    caught(types, context())
            else:
                assert caught(types, context()) == [written[code] for code in codes]


def itself(node: ast.expr) -> ast.expr:
    return node


# The numbers a field of a retrier takes, as the Amazon States Language says.
RANGES = {
    "IntervalSeconds": (1, 99_999_999),
    "MaxAttempts": (0, 99_999_999),
    "MaxDelaySeconds": (1, 31_622_400),
}


def test_a_field_of_a_retrier_takes_what_the_language_takes():
    assert (MAX_SECONDS, MAX_DELAY) == (99_999_999, 31_622_400)

    def field(name: str, code: str) -> object:
        return retrier_field(name, expr(code), context(), itself)

    no_number = ["True", "'1'", "None", "x", "[1]", "1 + 1"]
    for name, (low, high) in RANGES.items():
        for value in [low, low + 1, high]:
            assert field(name, str(value)) == value
        for wrong in [str(low - 1), str(high + 1), "1.5", *no_number]:
            with pytest.raises(CompileError, match=f"{name} is a whole number from"):
                field(name, wrong)
    for value in [1, 1.0, 2.5]:
        assert field("BackoffRate", str(value)) == value
    for wrong in ["0.9", "0", *no_number]:
        with pytest.raises(CompileError, match="BackoffRate is a number of 1.0"):
            field("BackoffRate", wrong)
    for value in ["FULL", "NONE"]:
        assert field("JitterStrategy", repr(value)) == value
        with pytest.raises(CompileError, match='JitterStrategy is "FULL" or "NONE"'):
            field("JitterStrategy", repr(value.lower()))
    for code in ["[Timeout, TooLarge]", "(Timeout, TooLarge)"]:
        assert field("ErrorEquals", code) == ["States.Timeout", "TooLarge"]
    for wrong in ["[]", "Timeout", "'Timeout'"]:
        with pytest.raises(CompileError, match="ErrorEquals is a list of exception"):
            field("ErrorEquals", wrong)


def test_retriers_are_written_as_the_language_writes_them():
    fields = {
        "IntervalSeconds": 2,
        "MaxAttempts": 0,
        "BackoffRate": 1.5,
        "MaxDelaySeconds": 60,
        "JitterStrategy": "FULL",
    }
    first = {"ErrorEquals": "[Timeout]"}
    last = {"ErrorEquals": "[Exception]"}

    def code(retrier: dict[str, str]) -> str:
        return "{" + ", ".join(f"{k!r}: {v}" for k, v in retrier.items()) + "}"

    def read(written: str, holds=itself) -> list[dict[str, object]]:
        return retriers(expr(written), context(), holds)

    for size in range(len(fields) + 1):
        for names in itertools.combinations(fields, size):
            more = {name: repr(fields[name]) for name in names}
            expected = {name: fields[name] for name in names}
            assert read(f"[{code({**first, **more})}, {code({**more, **last})}]") == [
                {"ErrorEquals": ["States.Timeout"], **expected},
                {**expected, "ErrorEquals": ["States.ALL"]},
            ]
    # What a name assigned outside the machine holds, wherever it is written.
    named = {
        "R": f"[{code(first)}]",
        "ONE": code(first),
        "E": "[Timeout]",
        "T": "Timeout",
    }

    def holds(node: ast.expr) -> ast.expr:
        known = isinstance(node, ast.Name) and node.id in named
        return expr(named[node.id]) if known else node

    for written in ["R", "[ONE]", "[{'ErrorEquals': E}]", "[{'ErrorEquals': [T]}]"]:
        assert read(written, holds) == [{"ErrorEquals": ["States.Timeout"]}]
    refused = {
        "[]": "retry is a list of retriers",
        "3": "retry is a list of retriers",
        "[3]": "a retrier is a dict",
        "[{'MaxAttempts': 1}]": "a retrier needs ErrorEquals",
        "[{'ErrorEquals': [Timeout], 'Max': 1}]": "retrier fields are ErrorEquals, ",
        "[{**x}]": "retrier fields are ErrorEquals, ",
        f"[{code(last)}, {code(first)}]": "matches every error, so it comes last",
    }
    for written, message in refused.items():
        with pytest.raises(CompileError, match=message):
            read(written)
