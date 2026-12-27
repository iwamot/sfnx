"""Which ${Name} placeholders a definition holds, and which states use each."""

import copy
import itertools
import re

from sfnx.placeholders import (
    envsubst,
    names,
    placeholders,
    states,
    table,
    without_states,
)

# Text a definition holds, with the names envsubst would fill in there. A name
# is a letter or _ and then letters, digits and _.
TEXTS: list[tuple[str, list[str]]] = [
    ("arn:aws:states:::lambda:invoke", []),
    ("${B}", ["B"]),
    ("${B}-${A_1}${B}", ["B", "A_1"]),
    ("{% $states.input.n & '${_c}' %}", ["_c"]),
    ('日本語 "${B}"\\n', ["B"]),
    ("${} ${1st} ${a-b} ${a b} $ {Name} $Name {% $count + 1 %} ${日本}", []),
]


def used(found: dict[str, list[str]], text: list[str], where: str) -> None:
    for name in text:
        users = found.setdefault(name, [])
        if where not in users:
            users.append(where)


def machine(
    texts: tuple[tuple[str, list[str]], ...], several: bool, name: str
) -> tuple[dict[str, object], dict[str, list[str]]]:
    """A definition with a text at each place a state or a machine holds one,
    and the states that hold each name, in the order they are written."""
    top, both, inner, config, store = texts
    found: dict[str, list[str]] = {}
    prefix = f"{name}." if several else ""
    # Outside every state is the machine's own.
    used(found, top[1], name)
    used(found, both[1], prefix + "both")
    used(found, inner[1], prefix + "fetch")
    # What a Map holds beside its states is the Map's own.
    used(found, config[1], prefix + "each")
    used(found, store[1], prefix + "store")
    branch = {
        "StartAt": "fetch",
        "States": {"fetch": {"Type": "Task", "Resource": inner[0], "End": True}},
    }
    definition: dict[str, object] = {
        "Comment": top[0],
        "StartAt": "both",
        "States": {
            "both": {
                "Type": "Parallel",
                "Branches": [branch, branch],
                "Assign": {"deep": [{"er": both[0]}]},
                "Next": "each",
            },
            "each": {
                "Type": "Map",
                "Items": [1],
                "ItemProcessor": {
                    "ProcessorConfig": {"Mode": config[0]},
                    "StartAt": "store",
                    "States": {"store": {"Type": "Succeed", "Output": {"k": store[0]}}},
                },
                "End": True,
            },
        },
    }
    return definition, found


def test_each_name_is_listed_with_the_states_that_hold_it():
    for texts in itertools.product(TEXTS, repeat=5):
        definition, expected = machine(texts, False, "pay")
        given = copy.deepcopy(definition)
        found = placeholders({"pay": definition})
        assert found == expected, texts
        assert list(found) == sorted(expected)
        assert definition == given


def test_each_of_several_machines_names_its_states_as_its_own():
    for texts in itertools.product(TEXTS, repeat=3):
        both = texts[0], texts[1], texts[2], texts[0], texts[1]
        pay, in_pay = machine(both, True, "pay")
        refund, in_refund = machine(both[::-1], True, "refund")
        found = placeholders({"pay": pay, "refund": refund})
        assert found == {
            name: in_pay.get(name, []) + in_refund.get(name, [])
            for name in in_pay.keys() | in_refund.keys()
        }


USERS = [["charge"], ["notify", "receipt"], ["pay.日本", "a b"]]
NAMES = ["A", "ChargeArn", "_"]


FOUND = [
    dict(zip(listed, users, strict=True))
    for size in range(len(NAMES) + 1)
    for listed in itertools.permutations(NAMES, size)
    for users in itertools.product(USERS, repeat=size)
]


def test_a_table_has_a_line_for_each_name_with_its_states_in_one_column():
    for found in FOUND:
        lines = table(found).splitlines()
        read = [re.split(r" {2,}", line) for line in lines]
        assert {name: users.split(", ") for name, users in read} == found
        assert [name for name, _ in read] == list(found)
        starts = {
            line.index(users) for line, (_, users) in zip(lines, read, strict=False)
        }
        assert len(starts) <= 1


def test_envsubst_is_given_each_name_and_nothing_else():
    for found in FOUND:
        line = envsubst(found)
        assert line.endswith("\n") and line.count("\n") == 1
        assert re.findall(r"\$\{(\w+)\}", line) == list(found)
        assert re.sub(r"\$\{\w+\}", "", line).strip() == ""


def test_the_names_of_a_value_are_those_of_every_text_it_holds_each_once():
    for (one, first), (other, second) in itertools.product(TEXTS, repeat=2):
        expected = list(dict.fromkeys([*first, *second]))
        for value in [[one, other], {"a": {"b": one}, "c": [1, None, other]}]:
            assert names(value) == expected
        assert names({one: other}) == expected
        assert names(one) == list(dict.fromkeys(first))


def leaf(name: str) -> dict[str, object]:
    return {"StartAt": name, "States": {name: {"Type": "Succeed", "Output": name}}}


def test_states_are_all_of_them_each_with_what_it_holds_itself():
    """A state in a branch or a processor comes after the one that holds it,
    and is in no other's body."""
    for branches, mapped, deep in itertools.product(range(3), [False, True], range(3)):
        inner = leaf("bottom")
        for level in range(deep):
            held = {"Type": "Parallel", "Branches": [inner], "Comment": f"of n{level}"}
            inner = {"StartAt": f"n{level}", "States": {f"n{level}": held}}
        top: dict[str, object] = {"a": {"Type": "Pass"}}
        top["b"] = {
            "Type": "Parallel",
            "Branches": [leaf(f"b{i}") for i in range(branches)],
        }
        if mapped:
            top["m"] = {"Type": "Map", "ItemProcessor": {"Mode": "x", **inner}}
        given = copy.deepcopy(top)
        found = states({"StartAt": "a", "States": top})
        nested = ["m", *(f"n{i}" for i in reversed(range(deep))), "bottom"]
        listed = [name for name, _ in found]
        assert listed == [
            "a",
            "b",
            *(f"b{i}" for i in range(branches)),
            *(nested if mapped else []),
        ]
        for _, body in found:
            assert "States" not in str(body)
        bodies = dict(found)
        if mapped:
            assert bodies["m"] == {
                "Type": "Map",
                "ItemProcessor": {"Mode": "x", "StartAt": inner["StartAt"]},
            }
        assert top == given


def test_a_container_without_its_states_keeps_the_rest():
    keys = ["StartAt", "States", "Comment", "states"]
    for size in range(len(keys) + 1):
        for picked in itertools.permutations(keys, size):
            container: dict[str, object] = {key: {"States": key} for key in picked}
            given = copy.deepcopy(container)
            rest = without_states(container)
            assert list(rest) == [key for key in picked if key != "States"]
            assert all(rest[key] == given[key] for key in rest)
            assert container == given
