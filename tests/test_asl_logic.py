import pytest

from sfnx.asl_logic import branches_of, dicts_in, processor_of, scope_states, text_in

DONE: dict[str, object] = {"Type": "Succeed"}
SCOPE: dict[str, object] = {"StartAt": "a", "States": {"a": DONE}}


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (SCOPE, {"a": DONE}),
        ({"States": {"a": DONE, "b": "x", "c": None}}, {"a": DONE}),
        ({"States": {}}, {}),
        ({"States": [DONE]}, {}),
        ({"States": None}, {}),
        ({}, {}),
    ],
)
def test_scope_states(scope, expected):
    assert scope_states(scope) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Parallel", "Branches": [SCOPE, SCOPE]}, [SCOPE, SCOPE]),
        ({"Type": "Parallel", "Branches": []}, []),
        ({"Type": "Parallel", "Branches": SCOPE}, []),
        ({"Type": "Pass"}, []),
    ],
)
def test_branches_of(state, expected):
    assert branches_of(state) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Map", "ItemProcessor": SCOPE}, SCOPE),
        ({"Type": "Map", "ItemProcessor": {}}, {}),
        ({"Type": "Map", "ItemProcessor": [SCOPE]}, None),
        # The name the field had before ItemProcessor.
        ({"Type": "Map", "Iterator": SCOPE}, None),
        ({"Type": "Pass"}, None),
    ],
)
def test_processor_of(state, expected):
    assert processor_of(state) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([{"Next": "a"}, {"Next": "b"}], [{"Next": "a"}, {"Next": "b"}]),
        ([{"Next": "a"}, "b", None, [{"Next": "c"}]], [{"Next": "a"}]),
        ([], []),
        ({"Next": "a"}, []),
        ("a", []),
        (None, []),
    ],
)
def test_dicts_in(value, expected):
    assert dicts_in(value) == expected


@pytest.mark.parametrize(
    ("holder", "key", "expected"),
    [
        ({"Type": "Pass", "Next": "a"}, "Next", "a"),
        ({"Type": "Pass", "Next": ""}, "Next", ""),
        ({"Type": "Pass"}, "Next", ""),
        ({"Next": None}, "Next", ""),
        ({"End": True}, "End", ""),
    ],
)
def test_text_in(holder, key, expected):
    assert text_in(holder, key) == expected
