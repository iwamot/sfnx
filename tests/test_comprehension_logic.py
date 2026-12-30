"""The JSONata of the comprehensions, and of any() and all() of one. JSONata
gives a single value for a result of one item and nothing for one of none, and
merges a list into the one around it."""

import ast

import pytest

from sfnx.comprehension_logic import (
    as_it_is,
    dict_entry,
    dict_of,
    dict_of_items,
    filtered,
    flattened,
    hidden_by,
    item_read,
    item_type,
    items_apart,
    items_variables,
    iterated,
    json_key,
    mapped,
    one_for,
    one_variable_of,
    outermost,
    parameters_of,
    quantified,
    quantified_argument,
    starred_element,
    told_by_iterable,
    unpacked,
    unpacked_entry,
    unpacking,
    value_type,
    variable_of,
)
from sfnx.diagnostics_logic import CompileError
from sfnx.expressions_logic import COMPARE, CONDITIONAL, Expr
from sfnx.jsontypes_logic import ARRAY, NUMBER, OBJECT, STRING, Type, of
from sfnx.translate_logic import Around
from tests.tables import (
    BOOL,
    BY_HAND,
    DICT,
    LIST,
    MISSING,
    NUM,
    NUMS,
    ONE,
    TEXT,
    TEXTS,
    A,
    D,
    N,
    S,
    T,
    X,
    first_for,
    js,
    node,
    told,
)

# The lists and the dict that are gone through.
XS = js("$xs", "xs", type=NUMS, defined=True, total=True)
WORDS = js("$xs", "xs", type=TEXTS, defined=True, total=True)
ROWS = js("$xs", "xs", type=of(ARRAY, items=NUMS), defined=True, total=True)
ANY = js("$xs", "xs", type=LIST, defined=True, total=True)
COUNTS = js("$d", "d", type=of(OBJECT, values=NUM), defined=True, total=True)
# An item, as the function that is called with it reads it.
Y = js("$y", type=NUM, defined=True, total=True)
WORD = js("$y", type=TEXT, defined=True, total=True)
Z = js("$z", type=NUM, defined=True, total=True)
# Conditions on an item.
BIG = js("$y > 1", "", COMPARE, BOOL, True, defined=True)
SET = js("$y != $n", "n", COMPARE, BOOL, True, defined=True, total=True)
HERE = Around({})
# The variables of the value and of the key, and the key and the value.
PAIR = ("z", "y")
KEY = node("k")
NODE = node("x")
NAMES = (ast.Name("k"), ast.Name("v"))

PROBLEM = CompileError("a comprehension binds one variable", ast.Pass())


@pytest.mark.parametrize(
    ("iterable", "expected"),
    [
        (node("enumerate(xs)"), "enumerate"),
        (node("zip(a, b)"), "zip"),
        (node("d.items()"), "items"),
        (node("x['k'].items()"), "items"),
        (node("d.keys()"), None),
        (node("d.zip()"), None),
        (node("items(d)"), None),
        (node("range(3)"), None),
        (node("f()()"), None),
        (node("xs"), None),
        (node("enumerate"), None),
        (node("d.items"), None),
    ],
)
def test_unpacked(iterable, expected):
    assert unpacked(iterable) == expected


@pytest.mark.parametrize(
    ("iterable", "expected"),
    [
        (node("enumerate(xs)"), True),
        (node("zip(a, b)"), True),
        (node("d.items()"), False),
        (node("xs"), False),
    ],
)
def test_unpacking(iterable, expected):
    assert unpacking(iterable) is expected


@pytest.mark.parametrize(
    ("name", "iterable", "expected"),
    [
        (PROBLEM, node("enumerate(xs)"), True),
        (PROBLEM, node("zip(a, b)"), True),
        (PROBLEM, node("xs"), False),
        ("x", node("enumerate(xs)"), False),
    ],
)
def test_told_by_iterable(name, iterable, expected):
    assert told_by_iterable(name, iterable) is expected


@pytest.mark.parametrize(
    ("comprehension", "expected"),
    [
        (node("[x for x in xs if x]"), " for x in xs if x"),
        (node("(x for x in xs)"), " for x in xs"),
        (node("{x: 1 for x in xs}"), " for x in xs"),
    ],
)
def test_one_for(comprehension, expected):
    assert told(one_for(comprehension)) == expected


@pytest.mark.parametrize(
    ("comprehension", "expected"),
    [
        # The second for is where the message points.
        (
            node("[x for x in xs for y in ys]"),
            "<string>:1:20: a comprehension takes one for; nest a for loop for more",
        ),
        (
            node("{x: 1 for x in xs for y in ys for z in zs}"),
            "<string>:1:23: a comprehension takes one for; nest a for loop for more",
        ),
        # No source has none.
        (
            ast.ListComp(ast.Name("x"), []),
            "<string>:1:1: a comprehension takes one for; nest a for loop for more",
        ),
    ],
)
def test_one_for_of_another_number(comprehension, expected):
    assert str(one_for(comprehension)) == expected


@pytest.mark.parametrize(
    ("generator", "expected"),
    [
        (first_for("[1 for y in xs]"), "y"),
        (first_for("[1 for y in xs for z in y]"), "y"),
    ],
)
def test_variable_of(generator, expected):
    assert variable_of(generator, "the rule") == expected


@pytest.mark.parametrize(
    ("generator", "expected"),
    [
        (first_for("[1 for y, z in w]"), "<string>:1:8: the rule"),
        (first_for("[1 for [y] in w]"), "<string>:1:8: the rule"),
        (first_for("[1 for y[0] in w]"), "<string>:1:8: the rule"),
        (first_for("[1 for y.a in w]"), "<string>:1:8: the rule"),
    ],
)
def test_variable_of_what_is_no_name(generator, expected):
    assert str(variable_of(generator, "the rule")) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [("any", 'any() iterates one variable: any(x["ok"] for x in xs)')],
)
def test_one_variable_of(name, expected):
    assert one_variable_of(name) == expected


@pytest.mark.parametrize(
    ("first", "generator", "expected"),
    [
        (None, first_for("[x for x in xs]"), "xs"),
        (node("ys"), first_for("[x for x in xs]"), "ys"),
    ],
)
def test_outermost(first, generator, expected):
    assert told(outermost(first, generator)) == expected


@pytest.mark.parametrize(
    ("comprehension", "value", "expected"),
    [
        (node("{k: v for k, v in d.items()}"), node("v"), True),
        (node("{k: k for k, v in d.items()}"), KEY, False),
        (node("{v: v for k, v in d.items()}"), node("v"), False),
        (node("{str(k): v for k, v in d.items()}"), node("v"), False),
        (node("{k: v + 1 for k, v in d.items()}"), node("v + 1"), False),
    ],
)
def test_as_it_is(comprehension, value, expected):
    assert as_it_is(comprehension, value, NAMES) is expected


# Only Python 3.15 parses [*x for x in xs] and {**d for d in ds}.
@pytest.mark.parametrize(
    ("comprehension", "expected"),
    [
        (node("[y for y in w]"), "None"),
        (
            ast.ListComp(ast.Starred(ast.Name("y")), []),
            (
                "<string>:1:1: unpacking with * in a comprehension is not supported; take"
                " the items in another for: [x for xs in xss for x in xs]"
            ),
        ),
    ],
)
def test_starred_element(comprehension, expected):
    assert str(starred_element(comprehension)) == expected


@pytest.mark.parametrize(
    ("comprehension", "expected"),
    [
        (
            node("{d: d for d in ds}"),
            (
                "<string>:1:1: unpacking with ** in a comprehension is not supported;"
                " merge in a loop: for d in ds: merged = {**merged, **d}"
            ),
        )
    ],
)
def test_unpacked_entry(comprehension, expected):
    assert str(unpacked_entry(comprehension)) == expected


@pytest.mark.parametrize(
    ("source", "expected"), [(XS, NUM), (ANY, None), (COUNTS, None), (X, None)]
)
def test_item_type(source, expected):
    assert item_type(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"), [(COUNTS, NUM), (D, None), (XS, None), (X, None)]
)
def test_value_type(source, expected):
    assert value_type(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"), [(XS, js("$y", type=NUM)), (X, js("$y"))]
)
def test_item_read(source, expected):
    assert item_read("y", source) == expected


@pytest.mark.parametrize(
    ("names", "around", "expected"),
    [
        ({}, HERE, {}),
        (
            {"x": NUM, "count": None},
            Around({"count": "count_val"}),
            {
                "x": js("$x", type=NUM, defined=True, total=True),
                "count": js("$count_val", defined=True, total=True),
            },
        ),
    ],
)
def test_parameters_of(names, around, expected):
    assert parameters_of(names, around) == expected


@pytest.mark.parametrize(
    ("names", "values", "expected"),
    [
        ({"y": node("y")}, [XS, N], "None"),
        ({"y": node("y")}, [], "None"),
        # A name is hidden, not a part of one.
        ({"x": node("x")}, [XS], "None"),
        (
            {
                "y": ast.Name("y", lineno=1, col_offset=1),
                "n": ast.Name("n", lineno=1, col_offset=4),
            },
            [XS, N],
            (
                "<string>:1:5: n is a variable that this comprehension reads through"
                " another name, which its own n would hide; choose another name for it"
            ),
        ),
        # The first of them that hides one is named.
        (
            {
                "n": ast.Name("n", lineno=1, col_offset=1),
                "s": ast.Name("s", lineno=1, col_offset=4),
            },
            [S, N],
            (
                "<string>:1:2: n is a variable that this comprehension reads through"
                " another name, which its own n would hide; choose another name for it"
            ),
        ),
    ],
)
def test_hidden_by(names, values, expected):
    assert str(hidden_by(names, values)) == expected


@pytest.mark.parametrize(
    ("source", "whole", "first", "expected"),
    [
        (XS, False, None, XS),
        (XS, True, None, XS),
        (XS, False, node("ys"), XS),
        # $keys of an empty dict gives nothing, which $map takes as no item.
        (D, False, None, js("$keys($d)", "d", type=TEXTS, total=True)),
        (
            D,
            True,
            None,
            js(
                "[$keys($d)]",
                "d",
                type=TEXTS,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_iterated(source, whole, first, expected):
    assert iterated(NODE, source, "any()", whole, first) == expected


@pytest.mark.parametrize(
    ("source", "first", "expected"),
    [
        (
            X,
            None,
            (
                "<string>:1:1: any() depends on what it iterates, so the type of x must"
                " be known; annotate it where it is assigned: x: list = ..."
            ),
        ),
        (
            X,
            node("ys"),
            (
                "<string>:1:1: any() depends on what it iterates, so the type of x must"
                " be known; declare the type of the items of ys where it is assigned,"
                " such as list[dict[str, list]] or a list of a TypedDict class"
            ),
        ),
        (
            js("$x", type=Type(frozenset({ARRAY, STRING}))),
            None,
            (
                "<string>:1:1: x may be array | string; narrow it first with"
                " isinstance(x, ...) or x is not None"
            ),
        ),
        (
            S,
            None,
            "<string>:1:1: x is a string; any() iterates lists and the keys of dicts",
        ),
        (
            N,
            None,
            "<string>:1:1: x is a number; any() iterates lists and the keys of dicts",
        ),
    ],
)
def test_iterated_of_what_is_neither_a_list_nor_a_dict(source, first, expected):
    assert str(iterated(NODE, source, "any()", False, first)) == expected


@pytest.mark.parametrize(
    ("source", "tests", "expected"),
    [
        (XS, [], XS),
        (XS, [BIG], js("$filter($xs, function($y) { $y > 1 })", "xs", type=NUMS)),
        (
            XS,
            [BIG, SET],
            js(
                "$filter($xs, function($y) { $y > 1 and $y != $n })",
                "xs n",
                type=NUMS,
            ),
        ),
    ],
)
def test_filtered(source, tests, expected):
    assert filtered(source, "y", tests) == expected


@pytest.mark.parametrize(
    ("value", "kept", "item", "expected"),
    [
        (XS, False, None, XS),
        (XS, True, NUM, XS),
        # The one list $filter kept is a list of it with [].
        (ROWS, True, NUMS, js("$xs[]", "xs")),
        (ANY, True, None, js("$xs[]", "xs")),
        (ROWS, False, NUMS, ROWS),
    ],
)
def test_items_apart(value, kept, item, expected):
    assert items_apart(value, kept, item) == expected


@pytest.mark.parametrize(
    ("source", "tests", "inner", "around", "expected"),
    [
        (
            XS,
            [],
            js("[$y]", type=NUMS, constructor=True, defined=True, total=True),
            HERE,
            js(
                "$append([], $reduce($xs, function($a, $y) { $append($a, [$y]) }, []))",
                "xs",
                type=NUMS,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        # What the function would hide is named otherwise.
        (
            XS,
            [SET],
            js("[$a]", "a", type=NUMS, constructor=True, defined=True, total=True),
            Around({}, ("a_2",)),
            js(
                "$append([], $reduce($filter($xs, function($y) { $y != $n }),"
                " function($a_3, $y) { $append($a_3, [$a]) }, []))",
                "xs n a",
                type=NUMS,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        # It fails where a condition may, and goes through lists one by one.
        (
            ROWS,
            [BIG],
            js("[$y]", type=LIST, constructor=True, defined=True, total=True),
            HERE,
            js(
                "$append([], $reduce($filter($xs, function($y) { $y > 1 })[],"
                " function($a, $y) { $append($a, [$y]) }, []))",
                "xs",
                type=LIST,
                constructor=True,
                defined=True,
            ),
        ),
        (
            XS,
            [],
            js("[$number($y)]", type=NUMS, constructor=True, defined=True),
            HERE,
            js(
                "$append([], $reduce($xs, function($a, $y)"
                " { $append($a, [$number($y)]) }, []))",
                "xs",
                type=NUMS,
                constructor=True,
                defined=True,
            ),
        ),
    ],
)
def test_flattened(source, tests, inner, around, expected):
    assert flattened(source, "y", tests, inner, around) == expected


@pytest.mark.parametrize(
    ("source", "tests", "element", "itself", "expected"),
    [
        (
            XS,
            [],
            js("$y + 1", type=NUM, defined=True),
            False,
            js(
                "[$map($xs, function($y) { $y + 1 })]",
                "xs",
                type=NUMS,
                constructor=True,
                defined=True,
            ),
        ),
        (
            XS,
            [SET],
            S,
            False,
            js(
                "[$map($filter($xs, function($y) { $y != $n }), function($y) { $s })]",
                "xs n s",
                type=TEXTS,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        # The items as they are need no $map.
        (
            XS,
            [],
            Y,
            True,
            js("[$xs]", "xs", type=NUMS, constructor=True, defined=True, total=True),
        ),
        (
            XS,
            [BIG],
            Y,
            True,
            js(
                "[$filter($xs, function($y) { $y > 1 })]",
                "xs",
                type=NUMS,
                constructor=True,
                defined=True,
            ),
        ),
        # Brackets would merge a single result that is a list.
        (
            ROWS,
            [SET],
            Y,
            True,
            js(
                "$append([], $filter($xs, function($y) { $y != $n })[])",
                "xs n",
                type=of(ARRAY, items=NUMS),
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        (
            ROWS,
            [SET],
            js("$y[0]", type=NUM),
            False,
            js(
                "[$map($filter($xs, function($y) { $y != $n })[],"
                " function($y) { $y[0] })]",
                "xs n",
                type=NUMS,
                constructor=True,
                defined=True,
            ),
        ),
        (
            XS,
            [],
            X,
            False,
            js(
                "$append([], $map($xs, function($y) { $x })[])",
                "xs x",
                type=LIST,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        # A list written out is one already, and undefined where an item is.
        (
            Expr("[$n]", ["{% $n %}"], frozenset({"n"}), type=NUMS, constructor=True),
            [],
            Y,
            True,
            js("[$n]", "n", type=NUMS, constructor=True),
        ),
        (
            MISSING,
            [],
            ONE,
            False,
            js(
                "[$map($o.a, function($y) { 1 })]",
                "o",
                type=NUMS,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_mapped(source, tests, element, itself, expected):
    assert mapped(source, "y", tests, element, itself) == expected


# JSON has text for a key alone, where Python has 1 and "1" side by side.
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (S, "None"),
        (
            N,
            "<string>:1:1: JSON object keys are strings, and k is number; write str(k)",
        ),
        (
            X,
            (
                "<string>:1:1: JSON object keys are strings, and the type of k is not"
                " known here; write str(k)"
            ),
        ),
        (
            js("$k", type=Type(frozenset({STRING, NUMBER}))),
            (
                "<string>:1:1: JSON object keys are strings, and k is number | string;"
                " write str(k)"
            ),
        ),
    ],
)
def test_json_key(value, expected):
    assert str(json_key(KEY, value)) == expected


@pytest.mark.parametrize(
    ("key", "value", "tests", "expected"),
    [
        (WORD, N, [], js("{$y: $n}", "n", type=of(OBJECT, values=NUM))),
        (
            WORD,
            N,
            [BIG, SET],
            js(
                "$y > 1 and $y != $n ? {$y: $n}",
                "n",
                CONDITIONAL,
                of(OBJECT, values=NUM),
            ),
        ),
    ],
)
def test_dict_entry(key, value, tests, expected):
    assert dict_entry(KEY, key, value, tests) == expected


@pytest.mark.parametrize(
    ("key", "tests", "expected"),
    [
        (
            Y,
            [],
            "<string>:1:1: JSON object keys are strings, and k is number; write str(k)",
        )
    ],
)
def test_dict_entry_of_a_key_that_is_no_text(key, tests, expected):
    assert str(dict_entry(KEY, key, ONE, tests)) == expected


@pytest.mark.parametrize(
    ("tests", "expected"),
    [
        (
            [],
            js(
                "$merge([$map($xs, function($y) { {$y: $n} })])",
                "xs n",
                type=of(OBJECT, values=NUM),
            ),
        ),
        (
            [SET],
            js(
                "$merge([$map($xs, function($y) { $y != $n ? {$y: $n} })])",
                "xs n",
                type=of(OBJECT, values=NUM),
            ),
        ),
    ],
)
def test_dict_of(tests, expected):
    assert dict_of(WORDS, "y", tests, KEY, WORD, N) == expected


@pytest.mark.parametrize(
    ("key", "tests", "expected"),
    [
        (
            Y,
            [],
            "<string>:1:1: JSON object keys are strings, and k is number; write str(k)",
        )
    ],
)
def test_dict_of_a_key_that_is_no_text(key, tests, expected):
    assert str(dict_of(XS, "y", tests, KEY, key, ONE)) == expected


@pytest.mark.parametrize(
    ("generator", "expected"),
    [
        (first_for("{k: v for k, v in d.items()}"), ("k", "v", "d")),
        (first_for("{k: v for (k, v) in x['a'].items()}"), ("k", "v", "x['a']")),
    ],
)
def test_items_variables(generator, expected):
    assert told(items_variables(generator)) == expected


@pytest.mark.parametrize(
    ("generator", "expected"),
    [
        (
            first_for("[1 for k in d.items()]"),
            "<string>:1:8: items() gives two variables: {k: v for k, v in d.items()}",
        ),
        (
            first_for("[1 for k, v, w in d.items()]"),
            "<string>:1:8: items() gives two variables: {k: v for k, v in d.items()}",
        ),
        (
            first_for("[1 for k, v[0] in d.items()]"),
            "<string>:1:8: items() gives two variables: {k: v for k, v in d.items()}",
        ),
        (
            first_for("[1 for k, k in d.items()]"),
            (
                "<string>:1:11: the two variables need different names:"
                " {k: v for k, v in d.items()}"
            ),
        ),
        (
            first_for("[1 for k, v in d.items(1)]"),
            "<string>:1:16: items() is written {k: v for k, v in d.items()}",
        ),
        (
            first_for("[1 for k, v in d.items(a=1)]"),
            "<string>:1:16: items() is written {k: v for k, v in d.items()}",
        ),
        (
            first_for("[1 for k, v in items()]"),
            "<string>:1:16: items() is written {k: v for k, v in d.items()}",
        ),
    ],
)
def test_items_variables_of_what_is_written_otherwise(generator, expected):
    assert str(items_variables(generator)) == expected


# $sift and $each call their function with the value first and the key second.
@pytest.mark.parametrize(
    ("source", "tests", "key", "value", "itself", "expected"),
    [
        # A JSON value is a copy already.
        (COUNTS, [], WORD, Z, True, COUNTS),
        (
            X,
            [],
            WORD,
            Z,
            True,
            js("$x", "x", type=DICT, defined=True, total=True),
        ),
        (
            COUNTS,
            [SET],
            WORD,
            Z,
            True,
            js(
                "$merge([$sift($d, function($z, $y) { $y != $n })])",
                "d n",
                type=of(OBJECT, values=NUM),
            ),
        ),
        (
            COUNTS,
            [],
            WORD,
            S,
            False,
            js(
                "$merge([$each($d, function($z, $y) { {$y: $s} })])",
                "d s",
                type=of(OBJECT, values=TEXT),
            ),
        ),
        (
            COUNTS,
            [SET],
            A,
            Z,
            False,
            js(
                "$merge([$each($d, function($z, $y) { $y != $n ? {'a': $z} })])",
                "d n",
                type=of(OBJECT, values=NUM),
            ),
        ),
    ],
)
def test_dict_of_items(source, tests, key, value, itself, expected):
    assert dict_of_items(source, PAIR, tests, KEY, key, value, itself) == expected


@pytest.mark.parametrize(
    ("key", "tests", "expected"),
    [
        (
            Z,
            [],
            "<string>:1:1: JSON object keys are strings, and k is number; write str(k)",
        )
    ],
)
def test_dict_of_items_of_a_key_that_is_no_text(key, tests, expected):
    assert str(dict_of_items(COUNTS, PAIR, tests, KEY, key, Z, False)) == expected


# The result is kept once an item decides it, and no later item is evaluated.
@pytest.mark.parametrize(
    ("name", "tests", "element", "around", "expected"),
    [
        (
            "any",
            [],
            BIG,
            HERE,
            js(
                "$reduce($xs, function($a, $y) { $a ? true : $y > 1 }, false)",
                "xs",
                type=BOOL,
                boolean=True,
            ),
        ),
        (
            "all",
            [],
            BIG,
            HERE,
            js(
                "$reduce($xs, function($a, $y) { $a ? $y > 1 : false }, true)",
                "xs",
                type=BOOL,
                boolean=True,
            ),
        ),
        # An item that a condition drops decides nothing.
        (
            "any",
            [SET, T],
            BIG,
            HERE,
            js(
                "$reduce($xs, function($a, $y)"
                " { $a ? true : ($y != $n and $t ? $y > 1 : false) }, false)",
                "xs n t",
                type=BOOL,
                boolean=True,
            ),
        ),
        (
            "all",
            [SET],
            BIG,
            HERE,
            js(
                "$reduce($xs, function($a, $y)"
                " { $a ? ($y != $n ? $y > 1 : true) : false }, true)",
                "xs n",
                type=BOOL,
                boolean=True,
            ),
        ),
        (
            "all",
            [],
            js("$y = $a", "a", COMPARE, BOOL, True),
            Around({}, ("a_2",)),
            js(
                "$reduce($xs, function($a_3, $y) { $a_3 ? $y = $a : false }, true)",
                "xs a",
                type=BOOL,
                boolean=True,
            ),
        ),
        (
            "any",
            [],
            BY_HAND,
            HERE,
            js(
                "$reduce($xs, function($a, $y) { $a ? true : ($x ? 1) }, false)",
                "xs x",
                type=BOOL,
                boolean=True,
            ),
        ),
    ],
)
def test_quantified(name, tests, element, around, expected):
    assert quantified(name, XS, "y", tests, element, around) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [(node("any(xs)"), "xs"), (node("any(x for x in xs)"), "(x for x in xs)")],
)
def test_quantified_argument(given, expected):
    assert told(quantified_argument(given, "any")) == expected


@pytest.mark.parametrize(
    ("given", "name", "expected"),
    [
        (
            node("any()"),
            "any",
            '<string>:1:1: any() takes one argument: any(x["ok"] for x in xs)',
        ),
        (
            node("all(a, b)"),
            "all",
            '<string>:1:1: all() takes one argument: all(x["ok"] for x in xs)',
        ),
    ],
)
def test_quantified_argument_of_another_number(given, name, expected):
    assert str(quantified_argument(given, name)) == expected
