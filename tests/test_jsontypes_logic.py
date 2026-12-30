"""Types read as the values they admit: what joining, narrowing and writing one
as an annotation keeps."""

import pytest

from sfnx.jsontypes_logic import (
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
    joined,
    of,
    restrict,
    structure,
    union,
)
from tests.tables import (
    BOOL,
    DICT,
    LIST,
    NOTHING,
    NUM,
    NUMS,
    TEXT,
    TEXTS,
    node,
    told,
)

NO_ITEMS = Type(frozenset({ARRAY}), empty=True)
PLACES = Type(frozenset({ARRAY}), positions=(NUM, None))
NAMED = Type(frozenset({OBJECT}), fields=(("a", NUM), ("b", None)))
DECLARED = {"Named": NAMED}
COUNTS = of(OBJECT, values=NUM)
EVERY = Type(
    frozenset({ARRAY, OBJECT, STRING}), TEXT, NUM, (("a", NUM),), False, (TEXT,)
)


def refused_at(found: Type | AnnotationError) -> object:
    """The part of an annotation that is refused, as it is written."""
    assert isinstance(found, AnnotationError)
    return told(found.node)


@pytest.mark.parametrize(
    ("declared", "key", "expected"),
    [
        (NAMED, "a", NUM),
        (NAMED, "b", None),
        (NAMED, "c", None),
        (COUNTS, "a", NUM),
        (DICT, "a", None),
        # The fields that are known come before what any value is.
        (Type(frozenset({OBJECT}), values=TEXT, fields=(("a", NUM),)), "a", NUM),
        (Type(frozenset({OBJECT}), values=TEXT, fields=()), "a", None),
    ],
)
def test_type_field(declared, key, expected):
    assert declared.field(key) == expected


@pytest.mark.parametrize(
    ("declared", "expected"),
    [(NUM, "number"), (EVERY, None), (Type(frozenset()), None)],
)
def test_type_kind(declared, expected):
    assert declared.kind == expected


@pytest.mark.parametrize(
    ("declared", "expected"),
    [
        (NUM, "number"),
        (Type(frozenset({STRING, NULL, BOOLEAN})), "boolean | null | string"),
        (Type(frozenset()), ""),
    ],
)
def test_type_describe(declared, expected):
    assert declared.describe() == expected


@pytest.mark.parametrize(
    ("described", "expected"),
    [
        ("number", "a number"),
        ("string", "a string"),
        ("boolean", "a boolean"),
        ("null", "a null"),
        ("array", "an array"),
        ("object", "an object"),
        ("array | null", "an array | null"),
        ("", "a "),
    ],
)
def test_article(described, expected):
    assert article(described) == expected


@pytest.mark.parametrize(
    ("kind", "items", "values", "expected"),
    [
        (NUMBER, None, None, Type(frozenset({"number"}))),
        (ARRAY, TEXT, None, Type(frozenset({"array"}), items=TEXT)),
        (OBJECT, None, TEXT, Type(frozenset({"object"}), values=TEXT)),
    ],
)
def test_of(kind, items, values, expected):
    assert of(kind, items, values) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (NUM, TEXT, Type(frozenset({NUMBER, STRING}))),
        (NUM, NUM, NUM),
        (NUM, None, None),
        (None, NUM, None),
        (None, None, None),
    ],
)
def test_union(first, second, expected):
    assert union(first, second) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (NUM, TEXT, Type(frozenset({NUMBER, STRING}))),
        # The items of an array and the values of an object stay beside another
        # kind, on either side.
        (NUMS, NOTHING, Type(frozenset({ARRAY, NULL}), items=NUM)),
        (NOTHING, NUMS, Type(frozenset({ARRAY, NULL}), items=NUM)),
        (COUNTS, NOTHING, Type(frozenset({OBJECT, NULL}), values=NUM)),
        (NUMS, COUNTS, Type(frozenset({ARRAY, OBJECT}), items=NUM, values=NUM)),
        # Two of one kind hold what either does.
        (NUMS, TEXTS, of(ARRAY, Type(frozenset({NUMBER, STRING})))),
        (NUMS, LIST, LIST),
        (
            COUNTS,
            of(OBJECT, values=TEXT),
            of(OBJECT, values=Type(frozenset({NUMBER, STRING}))),
        ),
        # The empty array says nothing of the items of the other.
        (NO_ITEMS, NUMS, NUMS),
        (NUMS, NO_ITEMS, NUMS),
        (NO_ITEMS, NO_ITEMS, NO_ITEMS),
        (NO_ITEMS, LIST, LIST),
        # That it is empty survives another kind.
        (NO_ITEMS, TEXT, Type(frozenset({ARRAY, STRING}), empty=True)),
        (TEXT, NO_ITEMS, Type(frozenset({ARRAY, STRING}), empty=True)),
        (
            Type(frozenset({ARRAY, STRING}), empty=True),
            TEXTS,
            Type(frozenset({ARRAY, STRING}), items=TEXT),
        ),
        # Fields and places are kept where both have the same, or only one can.
        (NAMED, NAMED, NAMED),
        (
            NAMED,
            NOTHING,
            Type(frozenset({OBJECT, NULL}), fields=(("a", NUM), ("b", None))),
        ),
        (
            NOTHING,
            NAMED,
            Type(frozenset({OBJECT, NULL}), fields=(("a", NUM), ("b", None))),
        ),
        (NAMED, DICT, DICT),
        (NAMED, structure(("a", NUM)), DICT),
        (PLACES, PLACES, PLACES),
        (PLACES, NOTHING, Type(frozenset({ARRAY, NULL}), positions=(NUM, None))),
        (NOTHING, PLACES, Type(frozenset({ARRAY, NULL}), positions=(NUM, None))),
        (PLACES, LIST, LIST),
    ],
)
def test_joined(first, second, expected):
    assert joined(first, second) == expected


@pytest.mark.parametrize(
    ("declared", "expected"),
    [
        (NO_ITEMS, True),
        (Type(frozenset({ARRAY, NULL}), empty=True), True),
        (NUM, True),
        (LIST, False),
        (NUMS, False),
        (Type(frozenset({ARRAY, NULL})), False),
    ],
)
def test_holds_no_items(declared, expected):
    assert holds_no_items(declared) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (NUMS, TEXTS, Type(frozenset({NUMBER, STRING}))),
        (NUMS, LIST, None),
        # A side without the kind says nothing of its elements.
        (NUMS, NOTHING, NUM),
        (NOTHING, TEXTS, TEXT),
        (NOTHING, NOTHING, None),
    ],
)
def test_elements(first, second, expected):
    assert elements(first, second, ARRAY, first.items, second.items) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("float"), NUM),
        (node("int"), NUM),
        (node("str"), TEXT),
        (node("bool"), BOOL),
        (node("list"), LIST),
        (node("dict"), DICT),
        (node("None"), NOTHING),
        # A TypedDict class of the module.
        (node("Named"), NAMED),
        (node("float | None"), Type(frozenset({NUMBER, NULL}))),
        (
            node("str | list[int] | None"),
            Type(frozenset({STRING, ARRAY, NULL}), items=NUM),
        ),
        (node("list[str]"), TEXTS),
        (node("list[list[Named]]"), of(ARRAY, of(ARRAY, NAMED))),
        (node("dict[str, float]"), COUNTS),
        (
            node("dict[str, list[str] | None]"),
            of(OBJECT, values=Type(frozenset({ARRAY, NULL}), items=TEXT)),
        ),
    ],
)
def test_annotation(written, expected):
    assert annotation(written, DECLARED) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("Named"), "Named"),
        (node("Any"), "Any"),
        (node("set[str]"), "set[str]"),
        (node("'str'"), "'str'"),
        (node("1"), "1"),
        (node("typing.Any"), "typing.Any"),
        (node("x.list[str]"), "x.list[str]"),
        (node("list & str"), "list & str"),
        (node("tuple[str, str]"), "tuple[str, str]"),
        # The keys of an object are strings.
        (node("dict[str]"), "dict[str]"),
        (node("dict[int, str]"), "dict[int, str]"),
        (node("dict['str', str]"), "dict['str', str]"),
        (node("dict[str, str, str]"), "dict[str, str, str]"),
        # The part that is wrong is the one named.
        (node("list[Any]"), "Any"),
        (node("dict[str, Any]"), "Any"),
        (node("Any | None"), "Any"),
        (node("None | list[Any]"), "Any"),
        (node("Any | object"), "Any"),
    ],
)
def test_annotation_of_no_json_type(written, expected):
    assert refused_at(annotation(written)) == expected


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            AnnotationError(node("Any")),
            (
                "annotate with float, str, bool, list, dict, None, list[X], dict[str, X], a"
                " union such as str | None, or a TypedDict class of this module"
            ),
        )
    ],
)
def test_annotation_error(error, expected):
    assert str(error) == expected


@pytest.mark.parametrize(
    ("declared", "kinds", "expected"),
    [
        (None, frozenset({STRING}), TEXT),
        (
            EVERY,
            frozenset({STRING, NUMBER}),
            Type(frozenset({STRING}), TEXT, NUM, (("a", NUM),), False, (TEXT,)),
        ),
        (NUMS, frozenset({ARRAY}), NUMS),
        (NAMED, frozenset({OBJECT, NULL}), NAMED),
        # A test that cannot pass, by the type, says more than the type.
        (NUMS, frozenset({STRING}), TEXT),
    ],
)
def test_restrict(declared, kinds, expected):
    assert restrict(declared, kinds) == expected


@pytest.mark.parametrize(
    ("declared", "kinds", "expected"),
    [
        (Type(frozenset({NUMBER, NULL})), frozenset({NULL}), NUM),
        (joined(NUMS, NOTHING), frozenset({NULL}), NUMS),
        (joined(PLACES, NOTHING), frozenset({NULL, STRING}), PLACES),
        (joined(NAMED, NOTHING), frozenset({NULL}), NAMED),
        (NUM, frozenset({STRING}), NUM),
        # Nothing is left where the test cannot fail, and the type stays.
        (NUM, frozenset({NUMBER, STRING}), NUM),
    ],
)
def test_exclude(declared, kinds, expected):
    assert exclude(declared, kinds) == expected


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ((("a", NUM), ("b", None)), NAMED),
        ((), Type(frozenset({OBJECT}), fields=())),
    ],
)
def test_structure(fields, expected):
    assert structure(*fields) == expected
