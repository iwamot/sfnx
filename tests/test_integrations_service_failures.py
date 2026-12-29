"""What looking up a service gives when botocore cannot read its data."""

from collections.abc import Callable

import pytest
from botocore.exceptions import DataNotFoundError
from botocore.loaders import Loader
from footfault import Failure, Patch, Result, check, run

from sfnx.integrations import SERVICES
from sfnx.integrations_service import (
    integration,
    loader,
    operation_resource,
    sdk_error,
    sdk_service,
    service_ids,
    service_model,
    services,
)

# A directory of data that is not there is passed over, not told of.
UNREADABLE = Failure(PermissionError("no access to the data"))
NO_DATA = Failure(DataNotFoundError(data_path="sdb/service-2"))
NAMES = Patch(
    Loader.list_available_services,
    fake=lambda loader, type_name: ["dynamodb", "sdb", "emr-containers"],
    failures=[UNREADABLE],
)
MODELS = Patch(Loader.load_service_model, failures=[NO_DATA, UNREADABLE])
CACHES = [
    loader.cache_clear,
    services.cache_clear,
    service_ids.cache_clear,
    integration.cache_clear,
]
Lookup = Callable[..., object]


def it_is(
    right: object, seen: Callable[..., object] = lambda found: found
) -> Callable[[Result[object]], None]:
    """What holds of a lookup that gives right when nothing fails, seen as the
    function says."""

    def it_is_right_or_the_failure_itself(result: Result[object]) -> None:
        if result.failures():
            assert result.raised is result.failures()[-1].effect
        else:
            assert seen(result.return_value) == right

    return it_is_right_or_the_failure_itself


def a_failure_is_not_kept(function: Lookup) -> Callable[[Result[object]], None]:
    """The cache of the function, asked again, looks again after a failure."""

    def only_what_was_found_is_remembered(result: Result[object]) -> None:
        assert function.cache_info().currsize == (result.raised is None)

    return only_what_was_found_is_remembered


def test_services_are_all_of_them_or_the_failure():
    right = {"dynamodb": "dynamodb", "sdb": "sdb", "emrcontainers": "emr-containers"}
    check(
        run(services, [NAMES], reset=CACHES),
        it_is(right | SERVICES),
        a_failure_is_not_kept(services),
    )


def test_service_ids_are_all_of_them_or_the_failure():
    right = {
        "dynamodb": "dynamodb",
        "simpledb": "sdb",
        "emrcontainers": "emr-containers",
    }
    check(
        run(service_ids, [NAMES, MODELS], reset=CACHES),
        it_is(right),
        a_failure_is_not_kept(service_ids),
    )


@pytest.mark.parametrize(
    "service, name",
    [("dynamodb", "dynamodb"), ("simpledb", "sdb"), ("no such service", None)],
)
def test_a_service_model_is_none_only_for_a_service_that_is_not_there(service, name):
    check(
        run(service_model, args=[service], patches=[NAMES, MODELS], reset=CACHES),
        it_is(name, lambda model: model and model.service_name),
    )


@pytest.mark.parametrize(
    "service, name", [("dynamodb", "dynamodb"), ("simpledb", "sdb")]
)
def test_an_sdk_service_that_cannot_be_read_is_not_said_not_to_exist(service, name):
    check(
        run(sdk_service, args=[service], patches=[NAMES, MODELS], reset=CACHES),
        it_is(name, lambda model: model.service_name),
    )


@pytest.mark.parametrize("prefix", ["", "aws-sdk:"])
def test_an_integration_is_known_in_full_or_the_failure(prefix):
    """An optimized integration of a service botocore does not know has nothing
    to check against, which one whose data cannot be read must not pass for."""

    check(
        run(
            integration,
            args=[f"arn:aws:states:::{prefix}dynamodb:getItem"],
            patches=[NAMES, MODELS],
            reset=CACHES,
        ),
        it_is({"TableName", "Key"}, lambda found: found.required),
        a_failure_is_not_kept(integration),
    )


@pytest.mark.parametrize(
    "function, args, right",
    [
        (
            operation_resource,
            ["sdk", "dynamodb", "get_item"],
            "arn:aws:states:::aws-sdk:dynamodb:getItem",
        ),
        (
            sdk_error,
            ["dynamodb", "ConditionalCheckFailedException"],
            "DynamoDb.ConditionalCheckFailedException",
        ),
    ],
)
def test_a_name_is_looked_up_or_the_failure(function, args, right):
    check(
        run(function, args=args, patches=[NAMES, MODELS], reset=CACHES),
        it_is(right),
    )
