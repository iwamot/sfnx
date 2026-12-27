"""What compiling a source raises when its file cannot be read or does not hold
Python text, or botocore's data on a service it calls cannot be read."""

import ast
import errno
from pathlib import Path

import pytest
from botocore.exceptions import DataNotFoundError
from botocore.session import Session
from footfault import Failure, Patch, Result, check, run

from sfnx import errors, integrations
from sfnx.compiler import (
    CompileError,
    compile_file,
    compile_machine,
    compile_source,
    definitions,
    machines,
    read,
)
from sfnx.module import module

SOURCE = "from sfnx import state_machine\n\n\n@state_machine\ndef pay(input):\n    return 1\n"
UNREAD = [
    FileNotFoundError(errno.ENOENT, "No such file or directory", "app.py"),
    PermissionError(errno.EACCES, "Permission denied", "app.py"),
    IsADirectoryError(errno.EISDIR, "Is a directory", "app.py"),
]


def test_read_gives_the_text_or_the_error_python_would_give(tmp_path):
    path = tmp_path / "app.py"
    path.write_text(SOURCE)
    # What a file that does not hold text holds, with the place and the start
    # of the message for it.
    held = {
        b"\xff": "1:1: invalid or missing encoding declaration; save the file as UTF-8",
        b'x = 1\ny = "\xff"\n': (
            "2:1: the bytes are not utf-8: invalid start byte; save the file as UTF-8"
        ),
        b"# coding: ascii\n\n\n# \xe3\x81\x82\n": "4:1: the bytes are not ascii: ",
        b"# coding: none-such\n": "1:1: unknown encoding: none-such; save the file",
    }
    not_text = {Failure(data, label=repr(data)): at for data, at in held.items()}

    def a_file_that_is_read_is_its_text(result: Result) -> None:
        if not result.failures():
            assert result.return_value == SOURCE

    def an_error_of_the_file_comes_out_as_it_is(result: Result) -> None:
        for failure in result.failures():
            if failure not in not_text:
                assert result.raised is failure.effect

    def a_file_that_is_not_text_is_named_with_the_line(
        result: Result,
    ) -> None:
        for failure in result.failures():
            if failure in not_text:
                assert isinstance(result.raised, CompileError)
                assert result.raised.filename == str(path)
                assert str(result.raised).startswith(f"{path}:{not_text[failure]}")

    failures = [*map(Failure, UNREAD), *not_text]
    runs = check(
        run(read, args=[path], patches=[Patch(Path.read_bytes, failures=failures)]),
        a_file_that_is_read_is_its_text,
        an_error_of_the_file_comes_out_as_it_is,
        a_file_that_is_not_text_is_named_with_the_line,
    )
    assert runs == 1 + len(failures)


def test_compile_file_gives_machines_only_of_a_file_that_was_read_whole(tmp_path):
    path = tmp_path / "app.py"
    path.write_text(SOURCE)
    # A file cut short: nothing of it, or a line that ends in the middle.
    cut = {
        Failure(SOURCE.encode()[:size], label=f"cut to {size} bytes")
        for size in (0, len(SOURCE) - 20)
    }

    def a_whole_file_gives_its_machine(result: Result) -> None:
        if not result.failures():
            assert isinstance(result.return_value, dict)
            assert list(result.return_value) == ["pay"]

    def a_file_that_is_not_read_gives_its_error(result: Result) -> None:
        for failure in result.failures():
            if failure not in cut:
                assert result.raised is failure.effect

    def a_file_cut_short_is_named(result: Result) -> None:
        for failure in result.failures():
            if failure in cut:
                assert isinstance(result.raised, CompileError)
                assert result.raised.filename == str(path)

    check(
        run(
            compile_file,
            args=[path],
            patches=[Patch(Path.read_bytes, failures=[*map(Failure, UNREAD), *cut])],
        ),
        a_whole_file_gives_its_machine,
        a_file_that_is_not_read_gives_its_error,
        a_file_cut_short_is_named,
    )


CALLING = """\
from sfnx import aws, state_machine


@state_machine
def pay(input):
    return aws.sdk.dynamodb.get_item(TableName="t", Key=input)
"""
MACHINE = {
    "QueryLanguage": "JSONata",
    "StartAt": "return",
    "States": {
        "return": {
            "Type": "Task",
            "Resource": "arn:aws:states:::aws-sdk:dynamodb:getItem",
            "Arguments": {
                "TableName": "t",
                "Key": "{% $states.context.Execution.Input %}",
            },
            "End": True,
        }
    },
}


TREE = ast.parse(CALLING)
CONTEXT = module(TREE, CALLING)
DECLINED = "aws.sdk.dynamodb.errors.ConditionalCheckFailedException"
ERROR = ast.parse(DECLINED, mode="eval").body
NAME = "DynamoDb.ConditionalCheckFailedException"


@pytest.mark.parametrize(
    "function, args, right",
    [
        (compile_source, [CALLING], {"pay": MACHINE}),
        (definitions, [CALLING, "app.py", False], {"pay": MACHINE}),
        (compile_machine, [*machines(TREE, CONTEXT)[0], CONTEXT, None], MACHINE),
        (errors.sdk, [DECLINED.split(".")[1:], ERROR], NAME),
        (errors.error_name, [ERROR, CONTEXT], NAME),
        (errors.raised, [ERROR, CONTEXT], NAME),
        (errors.caught, [[ERROR], CONTEXT], [NAME]),
    ],
)
def test_data_that_cannot_be_read_is_no_fault_of_the_source(function, args, right):
    failures = [
        Failure(DataNotFoundError(data_path="dynamodb/service-2")),
        Failure(PermissionError("no access to the data")),
    ]

    def it_is_compiled_or_the_failure_comes_out(result: Result) -> None:
        if result.failures():
            assert result.raised is result.failures()[-1].effect
        else:
            assert result.return_value == right

    check(
        run(
            function,
            args=args,
            patches=[Patch(Session.get_service_model, failures=failures)],
            reset=[
                integrations.integration.cache_clear,
                integrations.session.cache_clear,
            ],
        ),
        it_is_compiled_or_the_failure_comes_out,
    )
