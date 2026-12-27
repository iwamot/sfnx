"""What the measurements of tests/optimization.py count."""

import itertools
import json

from tests.optimization import expression_lengths, footprint, workloads


def test_the_length_of_each_expression_is_counted_without_its_marks():
    codes = ["$x", "$x + 1", "é"]
    for one, other in itertools.product(codes, repeat=2):
        for template in [
            [f"{{% {one} %}}", {"Comment": [f"{{%{other}%}}", "text", 1]}],
            {"a": f"{{%  {one}  %}}", "b": None, "c": f"{{% {other} %}}"},
        ]:
            assert expression_lengths(template) == [len(one), len(other)]
    assert expression_lengths("text") == expression_lengths({}) == []


def test_a_footprint_counts_the_states_of_every_scope():
    """A Choice in a scope of its own, in each nesting of a branch and a Map
    processor of up to three; a comment of a state, a rule or a catcher is
    no expression, and one in the Arguments is data."""
    note = "{% a comment longer than any expression %}"
    for size in range(4):
        for nesting in itertools.product(["Parallel", "Map"], repeat=size):
            rules = [{"Condition": "{% $a %}", "Comment": note, "Next": "s"}] * 2
            states: dict[str, object] = {
                "s": {"Type": "Choice", "Choices": rules, "Comment": note},
                "t": {
                    "Type": "Task",
                    "Arguments": {"Comment": "{% $payload %}"},
                    "Catch": [{"Comment": note, "Next": "s"}],
                },
            }
            scope: dict[str, object] = {"StartAt": "s", "States": states}
            for kind in nesting:
                key = "Branches" if kind == "Parallel" else "ItemProcessor"
                held = [scope] if kind == "Parallel" else scope
                scope = {"StartAt": "o", "States": {"o": {"Type": kind, key: held}}}
            found = footprint({"one": scope, "two": scope})
            text = json.dumps(scope, ensure_ascii=False, separators=(",", ":"))
            assert found == {
                "states": 2 * (2 + size),
                "choice_rules": 4,
                "asl_bytes": 2 * len(text.encode()),
                "max_expression_chars": len("$payload"),
            }


def test_each_workload_has_an_id_of_its_own_and_an_example_no_case():
    found = workloads()
    assert len({workload.id for workload in found}) == len(found)
    assert {w.case is None for w in found if w.group == "examples"} == {True}
