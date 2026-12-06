import itertools

from sfnx.jsontypes import (
    ARRAY,
    BOOLEAN,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    of,
    structure,
    union,
)

NUM, STR, NUL, BOOL = of(NUMBER), of(STRING), of(NULL), of(BOOLEAN)
# Small types of every shape union reads: scalars, objects with values or
# known fields, arrays with items, with none, with places, and `[]`.
BASE = [
    NUM,
    STR,
    NUL,
    BOOL,
    of(OBJECT),
    of(OBJECT, values=NUM),
    structure(("a", NUM)),
    structure(("a", STR)),
    of(ARRAY),
    Type(frozenset({ARRAY}), empty=True),
    of(ARRAY, items=STR),
    of(ARRAY, items=NUM),
    of(ARRAY, items=of(OBJECT)),
    Type(frozenset({ARRAY}), items=STR, positions=(STR, STR)),
]
# And what two of them join to, which is what a join is mostly given.
TYPES = list(
    dict.fromkeys([*BASE, *(union(a, b) for a, b in itertools.product(BASE, repeat=2))])
)

# Values of every shape, to read each type as the values it admits.
VALUES = [
    1,
    "s",
    None,
    True,
    [],
    ["s"],
    [1],
    ["s", "t"],
    ["s", 1],
    [{"a": 1}],
    [[]],
    {},
    {"a": 1},
    {"a": "s"},
    {"b": 1},
    {"a": [1]},
]


def kind(value: object) -> str:
    if value is None:
        return NULL
    if isinstance(value, bool):
        return BOOLEAN
    if isinstance(value, int | float):
        return NUMBER
    if isinstance(value, str):
        return STRING
    return ARRAY if isinstance(value, list) else OBJECT


def admits(declared: Type | None, value: object) -> bool:
    """Whether a value may be of the type, read from the docstring of Type:
    None declares nothing."""
    if declared is None:
        return True
    if kind(value) not in declared.kinds:
        return False
    if isinstance(value, list):
        if declared.empty and value:
            return False
        if declared.positions is not None and (
            len(value) != len(declared.positions)
            or not all(map(admits, declared.positions, value))
        ):
            return False
        return all(admits(declared.items, item) for item in value)
    if isinstance(value, dict):
        if declared.fields is not None:
            return all(
                admits(declared.field(key), item)
                for key, item in value.items()
                if key in dict(declared.fields)
            )
        return all(admits(declared.values, item) for item in value.values())
    return True


def test_a_join_admits_whatever_either_side_does():
    for a, b in itertools.product(TYPES, repeat=2):
        joined = union(a, b)
        assert joined is not None
        assert joined.kinds == a.kinds | b.kinds
        for value in VALUES:
            if admits(a, value) or admits(b, value):
                assert admits(joined, value), (a, b, value)


def test_a_join_is_unknown_when_either_side_is():
    for declared in [*TYPES, None]:
        assert union(declared, None) is None
        assert union(None, declared) is None


def test_a_join_is_the_same_in_any_order_and_grouping():
    for a in TYPES:
        assert union(a, a) == a, a
    for a, b in itertools.product(TYPES, repeat=2):
        assert union(a, b) == union(b, a), (a, b)
    for a, b, c in itertools.product(TYPES, BASE, BASE):
        assert union(union(a, b), c) == union(a, union(b, c)), (a, b, c)


def test_an_empty_array_leaves_the_items_of_what_it_joins():
    # A string, `[]` and a list of strings, joined in any order: the array is
    # one of strings.
    empty = Type(frozenset({ARRAY}), empty=True)
    strings = of(ARRAY, items=STR)
    for first, second, third in itertools.permutations([STR, empty, strings]):
        joined = union(union(first, second), third)
        assert joined is not None and joined.items == STR, (first, second, third)
