"""Which ${Name} placeholders a definition holds, and which states use each. A
name is a letter or _ and then letters, digits and _, as envsubst reads it."""

import pytest

from sfnx.placeholders_logic import (
    envsubst,
    names,
    placeholders,
    states,
    table,
    texts_of,
    without_states,
)

PAY = {
    "Comment": "Pays for ${Shop}",
    "StartAt": "charge",
    "States": {
        "charge": {
            "Type": "Task",
            "Resource": "${ChargeArn}",
            "Arguments": {"Shop": ["${Shop}", "${Shop}"]},
            "Next": "both",
        },
        "both": {
            "Type": "Parallel",
            "Branches": [
                {"Comment": "${B}", "States": {"b1": {"Output": "${ChargeArn}"}}},
                {"States": {"b2": {"Type": "Pass"}}},
            ],
            "Assign": {"a": "${A}"},
            "Next": "each",
        },
        "each": {
            "Type": "Map",
            "ItemProcessor": {
                "ProcessorConfig": {"Mode": "${Mode}"},
                "StartAt": "store",
                "States": {"store": {"Output": "${A}"}},
            },
            "End": True,
        },
    },
}
REFUND = {"StartAt": "charge", "States": {"charge": {"Output": "${ChargeArn}"}}}


# As text, which has the order of the names as well.
@pytest.mark.parametrize(
    ("definitions", "expected"),
    [
        (
            {"pay": PAY},
            (
                "{'A': ['both', 'store'], 'B': ['both'], 'ChargeArn': ['charge', 'b1'], "
                "'Mode': ['each'], 'Shop': ['pay', 'charge']}"
            ),
        ),
        (
            {"refund": REFUND, "pay": PAY},
            (
                "{'A': ['pay.both', 'pay.store'], 'B': ['pay.both'], 'ChargeArn': "
                "['refund.charge', 'pay.charge', 'pay.b1'], 'Mode': ['pay.each'], "
                "'Shop': ['pay', 'pay.charge']}"
            ),
        ),
        ({"pay": {"StartAt": "a", "States": {"a": {"Type": "Pass"}}}}, "{}"),
        ({}, "{}"),
    ],
)
def test_placeholders(definitions, expected):
    assert str(placeholders(definitions)) == expected


@pytest.mark.parametrize(
    ("container", "expected"),
    [
        (
            PAY,
            [
                (
                    "charge",
                    {
                        "Type": "Task",
                        "Resource": "${ChargeArn}",
                        "Arguments": {"Shop": ["${Shop}", "${Shop}"]},
                        "Next": "both",
                    },
                ),
                (
                    "both",
                    {
                        "Type": "Parallel",
                        "Branches": [{"Comment": "${B}"}, {}],
                        "Assign": {"a": "${A}"},
                        "Next": "each",
                    },
                ),
                ("b1", {"Output": "${ChargeArn}"}),
                ("b2", {"Type": "Pass"}),
                (
                    "each",
                    {
                        "Type": "Map",
                        "ItemProcessor": {
                            "ProcessorConfig": {"Mode": "${Mode}"},
                            "StartAt": "store",
                        },
                        "End": True,
                    },
                ),
                ("store", {"Output": "${A}"}),
            ],
        ),
        # A branch in a branch.
        (
            {
                "States": {
                    "a": {
                        "Branches": [
                            {"States": {"b": {"Branches": [{"States": {"c": {}}}]}}}
                        ]
                    }
                }
            },
            [("a", {"Branches": [{}]}), ("b", {"Branches": [{}]}), ("c", {})],
        ),
        ({"States": {"a": {"Branches": []}}}, [("a", {"Branches": []})]),
        ({"States": []}, []),
        ({}, []),
    ],
)
def test_states(container, expected):
    assert states(container) == expected


@pytest.mark.parametrize(
    ("container", "expected"),
    [
        (
            {"StartAt": "a", "States": {"a": {}}, "Comment": "c"},
            {"StartAt": "a", "Comment": "c"},
        ),
        # Only its own.
        ({"states": 1, "a": {"States": {}}}, {"states": 1, "a": {"States": {}}}),
        ({}, {}),
    ],
)
def test_without_states(container, expected):
    assert without_states(container) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("${B}", ["B"]),
        ("${B}-${A_1}${B}", ["B", "A_1"]),
        ("{% $states.input.n & '${_c}' %}", ["_c"]),
        ('日本語 "${B}"\\n', ["B"]),
        ("$${B}", ["B"]),
        ("${${B}}", ["B"]),
        # What envsubst leaves alone.
        ("${} ${1st} ${a-b} ${a b} $ {Name} $Name ${日本} ${B", []),
        ("arn:aws:states:::lambda:invoke", []),
        ({"${K}": {"b": "${B}"}, "c": [1, None, "${A}", "${K}"]}, ["K", "B", "A"]),
        # Not one of the text of two.
        (["${", "B}"], []),
        (1, []),
        (None, []),
    ],
)
def test_names(value, expected):
    assert names(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a", ["a"]),
        ({"a": ["b", {"c": "d"}], "e": ("f", 1)}, ["a", "b", "c", "d", "e", "f"]),
        ([], []),
        (True, []),
        (None, []),
    ],
)
def test_texts_of(value, expected):
    assert texts_of(value) == expected


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (
            {"A": ["charge"], "ChargeArn": ["pay.日本", "a b"], "_": []},
            "A          charge\nChargeArn  pay.日本, a b\n_          \n",
        ),
        ({}, ""),
    ],
)
def test_table(found, expected):
    assert table(found) == expected


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        ({"B": ["charge"], "ChargeArn": ["a", "b"]}, "${B} ${ChargeArn}\n"),
        ({"A": []}, "${A}\n"),
        ({}, "\n"),
    ],
)
def test_envsubst(found, expected):
    assert envsubst(found) == expected
