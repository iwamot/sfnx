"""What each name a workflow imports does when its module runs as Python."""

import copy
import itertools
import time
from datetime import UTC, datetime

import pytest

import sfnx
from sfnx import aws

ITEMS: list[list[object]] = [[], [None], [1, 1], ["a", [2], {"k": 0}], [3, 2, 1, 0]]
RESOURCES = ["arn:aws:states:::lambda:invoke", "${Arn}", ""]
SERVICES = ["dynamodb", "lambda_", "emr_containers", "S3", "no_such_service", "x1"]
NAMES = ["get_item", "ConditionalCheckFailedException", "errors_", "Zzz", "lambda_"]
# What a protocol looks for, as copy and pickle do, and finds none of.
PRIVATE = ["_services", "__deepcopy__", "__wrapped__", "_"]


def test_state_machine_gives_back_the_function_it_marks():
    def pay(input):
        return input

    assert sfnx.state_machine(pay) is pay
    for timeout in [None, 0, 300]:
        assert sfnx.state_machine(timeout=timeout)(pay) is pay


@pytest.mark.parametrize("resource", RESOURCES)
def test_task_raises_and_names_its_resource(resource):
    with pytest.raises(NotImplementedError, match="runs in Step Functions") as raised:
        sfnx.task(resource, {})
    assert f"task({resource!r})" in str(raised.value)


@pytest.mark.parametrize("resource", RESOURCES)
def test_activity_raises_and_names_its_resource(resource):
    with pytest.raises(NotImplementedError, match="runs in Step Functions") as raised:
        sfnx.activity(resource, {})
    assert f"activity({resource!r})" in str(raised.value)


@pytest.mark.parametrize("code", ["1", "$x", "'é'", ""])
def test_jsonata_raises_and_shows_its_expression(code):
    with pytest.raises(NotImplementedError, match="runs in Step Functions") as raised:
        sfnx.jsonata(code, x=1)
    assert f"jsonata({code!r})" in str(raised.value)


def test_an_operation_raises_and_names_itself():
    for name in ["sdk.dynamodb.get_item", "optimized.lambda_.invoke", ""]:
        operation = aws.Operation(name)
        for arguments in [{}, {"TableName": "t"}, {"timeout": 1}]:
            with pytest.raises(NotImplementedError, match="runs in Step F") as raised:
                operation(**arguments)
            assert f"aws.{name}()" in str(raised.value)


def test_error_is_one_class_for_each_service_and_name():
    """except compares classes, so two reads of one name are one class, and a
    class of another service or name does not catch it."""
    named = list(itertools.product(SERVICES, NAMES))
    for service, name in named:
        found = aws.error(service, name)
        assert aws.error(service, name) is found
        assert issubclass(found, Exception)
        assert found.__name__ == name
    for one, other in itertools.permutations(named, 2):
        assert not issubclass(aws.error(*one), aws.error(*other))


@pytest.mark.parametrize(
    "holder",
    [aws.Services("sdk"), aws.Service("sdk", "dynamodb"), aws.Errors("dynamodb")],
)
def test_an_attribute_is_there_for_every_name_but_a_private_one(holder):
    for name in NAMES:
        assert hasattr(holder, name)
    for name in PRIVATE:
        assert not hasattr(holder, name)


@pytest.mark.parametrize("kind", ["sdk", "optimized"])
def test_a_name_read_from_a_service_is_its_operation_or_its_error(kind):
    services = aws.Services(kind)
    for service, name in itertools.product(SERVICES, NAMES):
        with pytest.raises(NotImplementedError) as raised:
            getattr(getattr(services, service), name)()
        assert f"aws.{kind}.{service}.{name}()" in str(raised.value)
        errors = getattr(services, service).errors
        assert getattr(errors, name) is aws.error(service, name)


def test_parallel_gives_what_each_branch_returns_in_order():
    for values in ITEMS:
        given = copy.deepcopy(values)
        assert sfnx.parallel(*[lambda v=v: v for v in values]) == values
        assert sfnx.parallel(*[lambda v=v: v for v in values], retry=[]) == values
        assert values == given


def test_inline_map_calls_the_function_with_each_item_and_its_index_if_taken():
    for items in ITEMS:
        given = copy.deepcopy(items)
        assert sfnx.inline_map(lambda item: [item], items) == [[i] for i in items]
        paired = sfnx.inline_map(lambda item, index: (index, item), items)
        assert paired == list(enumerate(items))
        assert items == given


def test_distributed_map_calls_the_function_with_every_item_once_in_order():
    for items, args in itertools.product(ITEMS, [None, {}, {"a": 1, "b": [2]}]):
        given = copy.deepcopy(items)

        def called(item: object, **rest: object) -> tuple[object, dict[str, object]]:
            return item, rest

        keyed = {f"k{i}": item for i, item in enumerate(items)}
        for source in [items, keyed]:
            results = sfnx.distributed_map(called, source, args=args)
            assert results == [(item, args or {}) for item in items]
        for size in [None, 1, 2, 3, 9]:
            limit = {"MaxInputBytesPerBatch": 9000}
            batch = limit if size is None else {"MaxItemsPerBatch": size, **limit}
            results = sfnx.distributed_map(called, items, args=args, batch=batch)
            batches = [batch for batch, _ in results]
            # The batches are the items in order, all full but the last.
            assert [item for batch in batches for item in batch] == items
            assert all(rest == (args or {}) for _, rest in results)
            sizes = [len(batch) for batch in batches]
            assert all(sizes)
            assert set(sizes[:-1]) <= {size}
            assert size is None or all(s <= size for s in sizes)
        assert items == given
    for result in [None, {}]:
        with pytest.raises(NotImplementedError, match="runs in Step Functions"):
            sfnx.distributed_map(called, source={}, result=result)


def test_wait_returns_at_once_whatever_it_waits_for():
    far = datetime(9999, 1, 1, tzinfo=UTC)
    started = time.monotonic()
    for seconds in [0, 1, 0.5, 99_999_999]:
        assert sfnx.wait(seconds) is None
    for until in [far, "9999-01-01T00:00:00Z", "2000-01-01T00:00:00Z"]:
        assert sfnx.wait(until=until) is None
    assert time.monotonic() - started < 0.5
