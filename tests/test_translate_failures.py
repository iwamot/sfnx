"""What a Task call is translated to when botocore's data on the service it
calls cannot be read. That is no fault of the source, so the failure comes out
as it is, not as a CompileError at a line of it."""

import ast

from botocore.exceptions import DataNotFoundError
from botocore.loaders import Loader
from footfault import Failure, Patch, Result, check, run

from sfnx import integrations_service
from sfnx.compiler import emitted
from sfnx.translate import Translator

ARN = "arn:aws:states:::aws-sdk:dynamodb:getItem"
NO_DATA = Failure(DataNotFoundError(data_path="dynamodb/service-2"))
UNREADABLE = Failure(PermissionError("no access to the data"))
DATA = [
    Patch(Loader.list_available_services, failures=[UNREADABLE]),
    Patch(Loader.load_service_model, failures=[NO_DATA, UNREADABLE]),
]
CACHES = [
    integrations_service.loader.cache_clear,
    integrations_service.services.cache_clear,
    integrations_service.service_ids.cache_clear,
    integrations_service.integration.cache_clear,
]


def translator() -> Translator:
    """One with no variable to read."""

    def compose(
        translator: Translator, call: ast.Call, kind: str
    ) -> tuple[dict[str, object], None]:
        raise AssertionError(kind)

    return Translator({}, {}, {}, {}, set(), compose, {})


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


def test_an_operation_gives_its_task_only_when_it_is_known():
    code = 'aws.sdk.dynamodb.get_item(TableName="t", Key={"id": {"S": "a"}}, timeout=3)'
    call = ast.parse(code, mode="eval").body
    state = {
        "Type": "Task",
        "Resource": ARN,
        "Arguments": {"TableName": "t", "Key": {"id": {"S": "a"}}},
        "TimeoutSeconds": 3,
    }

    def it_is_the_whole_task(result: Result) -> None:
        if not result.failures():
            assert result.return_value.node is call
            assert emitted(result.return_value.state) == state

    check(
        run(
            translator().operation_call,
            args=[call, "sfnx.aws.sdk.dynamodb.get_item"],
            patches=DATA,
            reset=CACHES,
        ),
        it_is_the_whole_task,
        the_failure_comes_out_as_it_is,
    )
