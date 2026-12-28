"""Types read as the values they admit: what joining, narrowing and writing
one as an annotation keeps."""

import ast
import itertools
from collections.abc import Callable

import pytest

from sfnx.jsontypes import (
    ANNOTATIONS,
    ARRAY,
    BOOLEAN,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    AnnotationError,
    Type,
    annotation,
    article,
    elements,
    exclude,
    holds_no_items,
    of,
    restrict,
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


KINDS = (NUMBER, STRING, NULL, BOOLEAN, ARRAY, OBJECT)
KIND_SETS = [
    frozenset(picked)
    for size in range(1, len(KINDS) + 1)
    for picked in itertools.combinations(KINDS, size)
]


def test_a_test_that_passes_keeps_the_values_of_the_kinds_it_tests():
    for declared, kinds in itertools.product([None, *TYPES], KIND_SETS):
        kept = restrict(declared, kinds)
        assert kept.kinds and kept.kinds <= kinds
        for value in VALUES:
            if admits(declared, value) and kind(value) in kinds:
                assert admits(kept, value), (declared, kinds, value)


def test_a_test_that_fails_keeps_the_values_of_the_other_kinds():
    for declared, kinds in itertools.product(TYPES, KIND_SETS):
        kept = exclude(declared, kinds)
        # Nothing is left where the test cannot fail, and the type stays.
        assert kept.kinds == (declared.kinds - kinds or declared.kinds)
        for value in VALUES:
            if admits(declared, value) and kind(value) not in kinds:
                assert admits(kept, value), (declared, kinds, value)


Admits = Callable[[object], bool]


def of_kind(name: str) -> Admits:
    return lambda value: kind(value) == name


def listing(item: Admits) -> Admits:
    return lambda value: isinstance(value, list) and all(map(item, value))


def keyed(item: Admits) -> Admits:
    return lambda value: isinstance(value, dict) and all(map(item, value.values()))


def either(one: Admits, other: Admits) -> Admits:
    return lambda value: one(value) or other(value)


# Annotations with the values they stand for in Python, a TypedDict class
# named Named among them.
NAMED = structure(("a", NUM))
SCALARS: list[tuple[str, Admits]] = [
    ("float", of_kind(NUMBER)),
    ("int", of_kind(NUMBER)),
    ("str", of_kind(STRING)),
    ("bool", of_kind(BOOLEAN)),
    ("None", of_kind(NULL)),
    ("list", of_kind(ARRAY)),
    ("dict", of_kind(OBJECT)),
    ("Named", lambda value: admits(NAMED, value)),
]
NESTED = [
    *SCALARS,
    *((f"list[{text}]", listing(holds)) for text, holds in SCALARS),
    *((f"dict[str, {text}]", keyed(holds)) for text, holds in SCALARS),
]
DEEPER = [
    *NESTED,
    *((f"list[{text}]", listing(holds)) for text, holds in NESTED),
    *((f"dict[str, {text}]", keyed(holds)) for text, holds in NESTED),
]


def parsed(text: str) -> ast.expr:
    return ast.parse(text, mode="eval").body


def test_an_annotation_admits_the_values_it_stands_for():
    for text, holds in DEEPER:
        declared = annotation(parsed(text), {"Named": NAMED})
        assert [admits(declared, v) for v in VALUES] == [holds(v) for v in VALUES], text


def test_a_union_admits_the_values_of_each_side():
    for (one, holds), (other, holds_too) in itertools.product(NESTED, repeat=2):
        declared = annotation(parsed(f"{one} | {other}"), {"Named": NAMED})
        left = annotation(parsed(one), {"Named": NAMED})
        right = annotation(parsed(other), {"Named": NAMED})
        assert declared.kinds == left.kinds | right.kinds
        for value in VALUES:
            if holds(value) or holds_too(value):
                assert admits(declared, value), (one, other, value)


def test_what_declares_no_json_type_is_refused_where_it_is_written():
    bad = ["Any", "object", "set", "Named", "'str'", "1", "True", "x.y", "list & str"]
    bad += [
        "set[str]",
        "x.list[str]",
        "dict[str]",
        "dict[int, str]",
        "dict[str, str, 1]",
    ]
    bad += ["dict['str', str]", "tuple[str, str]", "()"]
    holders = ["{}", "list[{}]", "dict[str, {}]", "{} | None", "str | list[{}]"]
    for text, holder in itertools.product(bad, holders):
        written = holder.format(text)
        with pytest.raises(AnnotationError) as raised:
            annotation(parsed(written))
        assert ast.get_source_segment(written, raised.value.node) == text
        assert str(raised.value) == ANNOTATIONS


def test_a_type_is_described_by_the_name_of_each_kind():
    for kinds in KIND_SETS:
        described = Type(kinds).describe().split(" | ")
        assert frozenset(described) == kinds
        assert len(described) == len(kinds)


def test_a_type_has_one_kind_only_where_it_admits_one():
    for kinds in KIND_SETS:
        found = Type(kinds).kind
        assert (found is not None) == (len(kinds) == 1)
        assert found is None or found in kinds


def test_an_article_is_an_before_the_sound_of_a_vowel():
    """Only array and object start with one."""
    for first, rest in itertools.product(KINDS, ["", *(f" | {k}" for k in KINDS)]):
        said, _, described = article(first + rest).partition(" ")
        assert described == first + rest
        assert said == ("an" if first in {ARRAY, OBJECT} else "a")


def test_a_field_has_the_type_of_the_values_under_it():
    for declared, value in itertools.product(TYPES, VALUES):
        if isinstance(value, dict) and admits(declared, value):
            for key, item in value.items():
                assert admits(declared.field(key), item), (declared, value)


def test_a_type_holds_no_items_where_it_admits_no_array_with_any():
    for declared in TYPES:
        items = [v for v in VALUES if isinstance(v, list) and v]
        assert holds_no_items(declared) == (not any(admits(declared, v) for v in items))


def test_the_elements_of_a_join_are_those_of_each_side_that_has_the_kind():
    for one, other in itertools.product(TYPES, repeat=2):
        for name, held in [(ARRAY, "items"), (OBJECT, "values")]:
            sides = [(side, getattr(side, held)) for side in (one, other)]
            found = elements(one, other, name, sides[0][1], sides[1][1])
            having = [inner for side, inner in sides if name in side.kinds]
            for value in VALUES:
                if any(admits(inner, value) for inner in having):
                    assert admits(found, value)
                elif len(having) == 1:
                    # A side without the kind says nothing of its elements.
                    assert not admits(found, value)


def test_a_structure_admits_the_objects_whose_fields_are_of_their_types():
    members: list[Type | None] = [NUM, STR, NUL, None, of(ARRAY, items=NUM)]
    for a, b in itertools.product(members, repeat=2):
        declared = structure(("a", a), ("b", b))
        assert declared.kind == OBJECT
        for one, other in itertools.product(VALUES, repeat=2):
            held = {"a": one, "b": other}
            assert admits(declared, held) == (admits(a, one) and admits(b, other))
        assert declared.field("c") is None
    assert not any(admits(structure(), v) for v in VALUES if kind(v) != OBJECT)
