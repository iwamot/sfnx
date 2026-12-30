"""What the names a workflow imports work out when its module runs as Python."""

import pytest

from sfnx.runtime_logic import (
    dotted,
    each,
    given,
    named,
    only_there,
    private,
    written_call,
)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("get_item", False),
        ("ConditionalCheckFailedException", False),
        # The _ after a Python keyword.
        ("lambda_", False),
        # What copy and pickle look for, and find none of.
        ("__deepcopy__", True),
        ("_services", True),
        ("_", True),
        ("", False),
    ],
)
def test_private(name, expected):
    assert private(name) is expected


@pytest.mark.parametrize(
    ("before", "name", "expected"),
    [
        ("sdk", "dynamodb", "sdk.dynamodb"),
        ("sdk.s3", "get_object", "sdk.s3.get_object"),
    ],
)
def test_dotted(before, name, expected):
    assert dotted(before, name) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [("aws.sdk.s3.get_object()", "aws.sdk.s3.get_object() runs in Step Functions")],
)
def test_only_there(call, expected):
    assert only_there(call) == expected


@pytest.mark.parametrize(
    ("function", "argument", "expected"),
    [
        (
            "task",
            "arn:aws:states:::sqs:sendMessage",
            "task('arn:aws:states:::sqs:sendMessage')",
        ),
        ("jsonata", "$pad($s, 5, '0')", "jsonata(\"$pad($s, 5, '0')\")"),
        ("activity", "", "activity('')"),
    ],
)
def test_written_call(function, argument, expected):
    assert written_call(function, argument) == expected


@pytest.mark.parametrize(
    ("items", "parameters", "expected"),
    [
        (["a", None], 1, [("a",), (None,)]),
        (["a", None], 2, [("a", 0), (None, 1)]),
        ([[1, 2]], 1, [([1, 2],)]),
        ([], 1, []),
        ([], 2, []),
        # Python says what is wrong with a function of another number.
        (["a"], 0, [("a",)]),
        (["a"], 3, [("a",)]),
    ],
)
def test_given(items, parameters, expected):
    assert given(items, parameters) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [(None, {}), ({}, {}), ({"a": 1, "b": None}, {"a": 1, "b": None})],
)
def test_named(args, expected):
    assert named(args) == expected


@pytest.mark.parametrize(
    ("items", "batch", "expected"),
    [
        ([1, None, [2]], None, [1, None, [2]]),
        ({"a": 1, "b": [2]}, None, [1, [2]]),
        ([], None, []),
        # Batches in order, the last with what is left.
        ([1, 2, 3], {"MaxItemsPerBatch": 1}, [[1], [2], [3]]),
        ([1, 2, 3], {"MaxItemsPerBatch": 2}, [[1, 2], [3]]),
        ([1, 2, 3], {"MaxItemsPerBatch": 3}, [[1, 2, 3]]),
        ([1, 2, 3], {"MaxItemsPerBatch": 9}, [[1, 2, 3]]),
        ({"a": 1, "b": 2}, {"MaxItemsPerBatch": 9}, [[1, 2]]),
        ([], {"MaxItemsPerBatch": 2}, []),
        # One batch takes them all, as it does in Step Functions.
        ([1, 2, 3], {"MaxItemsPerBatch": 0}, [[1, 2, 3]]),
        ([1, 2, 3], {"MaxInputBytesPerBatch": 9000}, [[1, 2, 3]]),
        ([], {}, []),
    ],
)
def test_each(items, batch, expected):
    assert each(items, batch) == expected


# The compiler takes none of these either.
@pytest.mark.parametrize(
    ("items", "batch", "expected"),
    [
        (
            [1, 2],
            {"MaxItemsPerBatch": -1},
            ValueError("MaxItemsPerBatch is a whole number, such as 10"),
        ),
        (
            [1, 2],
            {"MaxItemsPerBatch": 1.5},
            ValueError("MaxItemsPerBatch is a whole number, such as 10"),
        ),
        (
            [1, 2],
            {"MaxItemsPerBatch": True},
            ValueError("MaxItemsPerBatch is a whole number, such as 10"),
        ),
        (
            [1, 2],
            {"MaxItemsPerBatch": "2"},
            ValueError("MaxItemsPerBatch is a whole number, such as 10"),
        ),
        (
            [],
            {"MaxItemsPerBatch": None},
            ValueError("MaxItemsPerBatch is a whole number, such as 10"),
        ),
    ],
)
def test_each_of_a_size_that_is_none(items, batch, expected):
    assert repr(each(items, batch)) == repr(expected)
