"""What a Task call is translated to when botocore's data on the service it
calls cannot be read. That is no fault of the source, so the failure comes out
as it is, not as a CompileError at a line of it."""

import ast

from botocore.exceptions import DataNotFoundError
from botocore.session import Session
from footfault import Failure, Patch, Result, check, run

from sfnx import integrations_service
from sfnx.compiler import emitted
from sfnx.translate import Translator

ARN = "arn:aws:states:::aws-sdk:dynamodb:getItem"
FAILURES = [
    Failure(DataNotFoundError(data_path="dynamodb/service-2")),
    Failure(PermissionError("no access to the data")),
]
DATA = [
    Patch(Session.get_available_services, failures=FAILURES),
    Patch(Session.get_service_model, failures=FAILURES),
]
CACHES = [
    integrations_service.session.cache_clear,
    integrations_service.services.cache_clear,
    integrations_service.service_ids.cache_clear,
    integrations_service.integration.cache_clear,
]


def translator() -> Translator:
    """One of a statement that can become a Task, with no variable to read."""

    def compose(call: ast.Call, kind: str) -> tuple[dict[str, object], None]:
        raise AssertionError(kind)

    made = Translator({}, {}, {}, {}, set(), compose, {})
    made.accepts_task = True
    return made


def the_failure_comes_out_as_it_is(result: Result) -> None:
    if result.failures():
        assert result.raised is result.failures()[-1].effect


def test_a_resource_is_what_its_arn_calls_or_the_failure():
    def it_is_the_operation_of_the_arn(result: Result) -> None:
        if not result.failures():
            resource, called = result.return_value
            assert resource == ARN
            assert called.kind == "sdk"
            assert called.required == {"TableName", "Key"}

    check(
        run(
            translator().resource,
            args=[ast.parse(repr(ARN), mode="eval").body],
            patches=DATA,
            reset=CACHES,
        ),
        it_is_the_operation_of_the_arn,
        the_failure_comes_out_as_it_is,
    )


def test_an_operation_leaves_its_task_for_the_statement_only_when_it_is_known():
    code = 'aws.sdk.dynamodb.get_item(TableName="t", Key={"id": {"S": "a"}}, timeout=3)'
    call = ast.parse(code, mode="eval").body
    given = translator()
    state = {
        "Type": "Task",
        "Resource": ARN,
        "Arguments": {"TableName": "t", "Key": {"id": {"S": "a"}}},
        "TimeoutSeconds": 3,
    }

    def the_whole_task_is_left_or_none_of_it(result: Result) -> None:
        if result.failures():
            assert given.task is None
        else:
            assert result.return_value.code == "$states.result"
            assert given.task is not None
            assert given.task.node is call
            assert emitted(given.task.state) == state

    def the_statement_can_still_take_a_task(result: Result) -> None:
        assert given.accepts_task

    check(
        run(
            given.operation_call,
            args=[call, "sfnx.aws.sdk.dynamodb.get_item"],
            patches=DATA,
            reset=[given, *CACHES],
        ),
        the_whole_task_is_left_or_none_of_it,
        the_statement_can_still_take_a_task,
        the_failure_comes_out_as_it_is,
    )
