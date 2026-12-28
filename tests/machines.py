"""Machines and graphs for the tests of the passes and what they read."""

import itertools
from collections.abc import Iterator, Sequence

from sfnx.compiler import Draft

LAMBDA = "arn:aws:states:::lambda:invoke"
INPUT = "$states.context.Execution.Input"
NAMES = ["a", "b", "c"]
# Values that never fail where each variable holds a number.
VALUES: list[object] = [0, 1, 2, "{% $a %}", "{% $b + 1 %}", "{% $a * $c %}"]
VALUES += ["{% 1 + 1 %}", "{% " + INPUT + ".n %}", "{% (2 - 2) * -1 %}", "{% $c - 1 %}"]
CONDITIONS = ["$a > 1", "$b = 1", "$c <= 2", "$a > 1 or $b < 1", INPUT + ".n > 2"]
CONDITIONS += ["1 = 1", "$b != 0", "$a >= 0", "$c < 1", "$a = $b"]


class Picks:
    """Choices that follow from a seed alone."""

    def __init__(self, seed: int) -> None:
        self.state = seed

    def randint(self, low: int, high: int) -> int:
        self.state = (self.state * 6364136223846793005 + 1442695040888963407) % 2**64
        return low + (self.state >> 33) % (high - low + 1)

    def random(self) -> float:
        return self.randint(0, 999) / 1000

    def choice(self, values: Sequence) -> object:
        return values[self.randint(0, len(values) - 1)]


def machine(seed: int) -> dict[str, dict | str]:
    """A machine that assigns a, b and c, then goes from each state to later
    ones, or once back to the first of them, to a Succeed that returns some of
    the three."""
    pick = Picks(seed)
    size = pick.randint(1, 7)
    names = [f"s{i}" for i in range(size)]
    ends = ["end0", "end1"]

    def assign() -> dict[str, dict[str, object]]:
        chosen = [name for name in NAMES if pick.random() < 0.4]
        if not chosen:
            return {}
        return {"Assign": {name: pick.choice(VALUES) for name in chosen}}

    def after(index: int) -> str:
        return pick.choice([*names[index + 1 : index + 3], *ends])

    states: dict[str, dict] = {}
    for index, name in enumerate(names):
        kind = pick.choice(
            ["Pass", "Pass", "Choice", "Choice", "Choice", "Task", "Wait"]
        )
        if kind == "Choice":
            rules = [
                {
                    "Condition": "{% " + pick.choice(CONDITIONS) + " %}",
                    **assign(),
                    "Next": after(index),
                }
                for _ in range(pick.randint(1, 2))
            ]
            states[name] = {
                "Type": kind,
                "Choices": rules,
                **assign(),
                "Default": after(index),
            }
            continue
        fields: dict[str, object] = {}
        if kind == "Wait":
            fields = {"Seconds": 1}
        if kind == "Task":
            fields = {"Resource": LAMBDA, "Arguments": {"x": pick.choice(VALUES)}}
            if pick.random() < 0.3:
                catcher = {
                    "ErrorEquals": ["Declined"],
                    **assign(),
                    "Next": after(index),
                }
                fields["Catch"] = [catcher]
        states[name] = {"Type": kind, **fields, **assign(), "Next": after(index)}
    # A loop, left by a count of its own.
    first = names[0]
    if pick.random() < 0.4:
        states["again"] = {
            "Type": "Choice",
            "Choices": [
                {
                    "Condition": "{% $n < 2 %}",
                    "Assign": {"n": "{% $n + 1 %}"},
                    "Next": first,
                }
            ],
            "Default": "end0",
        }
        states[pick.choice(names)].update(
            {"Default": "again"}
            if "Choices" in states[names[-1]] and len(names) == 1
            else {}
        )
        last = states[names[-1]]
        last["Default" if last["Type"] == "Choice" else "Next"] = "again"
    for end in ends:
        shown = [name for name in NAMES if pick.random() < 0.6]
        states[end] = {
            "Type": "Succeed",
            "Output": {name: "{% $" + name + " %}" for name in shown},
        }
    given = {"a": pick.choice([0, 1, "{% " + INPUT + ".n %}"]), "b": 1, "c": 2, "n": 0}
    whole = {"start": {"Type": "Pass", "Assign": given, "Next": first}, **states}
    entered = {"start"}
    pending = ["start"]
    while pending:
        state = whole[pending.pop()]
        for part in [state, *state.get("Choices", []), *state.get("Catch", [])]:
            for key in ["Next", "Default"]:
                if key in part and part[key] not in entered:
                    entered.add(part[key])
                    pending.append(part[key])
    kept = {name: state for name, state in whole.items() if name in entered}
    return {"QueryLanguage": "JSONata", "StartAt": "start", "States": kept}


def graphs() -> Iterator[dict[str, dict[str, object]]]:
    """Every way three Choices of one rule may lead to one another."""
    names = ["x", "y", "z"]
    for targets in itertools.product(names, repeat=6):
        yield {
            name: {
                "Type": "Choice",
                "Choices": [{"Condition": True, "Next": targets[2 * i]}],
                "Default": targets[2 * i + 1],
            }
            for i, name in enumerate(names)
        }


def drafted(definition: object) -> Draft:
    """A definition as the passes take it, with no state in a try."""
    assert isinstance(definition, dict)
    states = definition["States"]
    return Draft(definition["StartAt"], states, dict.fromkeys(states, ()))
