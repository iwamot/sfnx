"""ASL snapshots are independent of mutable compiler expression templates."""

import itertools
from dataclasses import replace

import pytest

from sfnx.compiler import snapshot
from sfnx.expressions import expression
from sfnx.jsontypes import of

LEAVES = [None, True, 0, "", "x", "{% $x %}", [], {}]
JSON = [
    *LEAVES,
    *[[one, {"k": other}] for one in LEAVES for other in LEAVES],
    *[{"k": [one], "": {"a": other}} for one in LEAVES for other in LEAVES],
]


@pytest.mark.parametrize("value", JSON)
def test_a_snapshot_survives_later_changes_inside_an_expression(value):
    template = {"payload": [value]}
    leaf = replace(expression("$x"), template=template)
    definition = {"States": {"done": {"Type": "Succeed", "Output": leaf}}}
    before = snapshot(definition)
    expected = {"States": {"done": {"Type": "Succeed", "Output": {"payload": [value]}}}}
    assert before == expected
    template["payload"].append("later")
    assert before == expected


def test_what_an_expression_is_known_to_do_is_not_part_of_a_snapshot():
    """Two expressions of one template give one snapshot, whatever else the
    compiler knows of them."""
    known = {
        "variables": frozenset({"x"}),
        "type": of("number"),
        "boolean": True,
        "constructor": True,
        "defined": True,
        "total": True,
        "reads": frozenset({("x", 7)}),
        "defines": 3,
        "excepts": frozenset({("task", 0)}),
        "fails": frozenset({frozenset({("task", 0)})}),
    }
    leaf = expression("$x")
    for picked in itertools.product([False, True], repeat=len(known)):
        changed = replace(leaf, **dict(itertools.compress(known.items(), picked)))
        assert (leaf != changed) == any(picked)
        for holds in [lambda e: {"Output": e}, lambda e: [{"a": [e, 1]}], lambda e: e]:
            assert snapshot(holds(leaf)) == snapshot(holds(changed))
