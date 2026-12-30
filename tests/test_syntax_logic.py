"""What each function of sfnx.syntax_logic says of code. How often code is
evaluated, what binds a name and what gives an item follow from the JSONata
documentation; what Step Functions rejects was measured."""

import math
import re
from collections.abc import Iterable

import pytest
from jsonata.parser import Parser

from sfnx.syntax_logic import (
    SYMBOLS,
    EvaluationCount,
    Facts,
    Place,
    Sensitivity,
    Strictness,
    UndefinedPropagation,
    always_read,
    atomic,
    binds,
    builds,
    carries,
    changes,
    children,
    closed,
    constant,
    deeper,
    eager,
    eager_in,
    evaluated,
    evaluations,
    facts,
    fields,
    filled_from_context,
    filling,
    filtered,
    free,
    grouped,
    lone_variable,
    looser_than_and,
    may_be_null,
    may_fill,
    mentions,
    most,
    most_in,
    most_reads,
    named,
    names_read,
    nodes,
    numeric_test,
    opposite_numeric_test,
    parameters,
    path_alone,
    per_item,
    places_in,
    plain,
    propagation,
    readable,
    reads_context,
    reads_of,
    reads_own_context,
    reads_own_states,
    reads_state_name,
    reads_the_input,
    reads_the_name,
    references,
    repeats,
    representable,
    sensitivity,
    shared,
    spelled_out,
    states_read,
    steps_of,
    strictness,
    stronger_numeric_test,
    symbols_of,
    text,
    tree_of,
    unsupported_reference,
    within,
)

ANY = SYMBOLS


def names(spelled: str = "") -> frozenset[str]:
    """A set of names, written with spaces between them."""
    return frozenset(spelled.split())


def tree(code: str) -> Parser.Symbol:
    """The syntax tree of code the parser can read."""
    parsed = tree_of(code)
    assert parsed is not None, code
    return parsed


def first(kind: str, code: str) -> Parser.Symbol:
    """The first node of a type in the syntax tree of the code."""
    return next(node for node in nodes(tree(code)) if node.type == kind)


def shown(found: Iterable[Parser.Symbol]) -> list[str]:
    """Each node as its type and its value, as a node is equal to itself
    alone."""
    return [f"{node.type} {node.value}" for node in found]


def every(node: Parser.Symbol | None) -> list[str]:
    """Each node of a syntax tree, as shown gives it."""
    return [] if node is None else shown(nodes(node))


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$a + 1", Facts(names("a"), names(), names(), frozenset())),
        # A function called by its name is a variable that is read.
        ("$count($a)", Facts(names("count a"), names(), names(), frozenset())),
        ("($w := 1; $w)", Facts(names(), names("w"), names(), frozenset())),
        ("$f(($w := 1)) + $w", Facts(names("f w"), names("w"), names(), frozenset())),
        (
            "$xs@$e#$j.($e + $j)",
            Facts(names("xs"), names("e j"), names(), frozenset()),
        ),
        (
            "function($a, $b) { $a }",
            Facts(names(), names("a b"), names(), frozenset()),
        ),
        # What a string, a key or a regular expression spells is no read.
        ("'$w := 1'", Facts(names(), names(), names("w"), frozenset())),
        ('"a $n and $m"', Facts(names(), names(), names("n m"), frozenset())),
        ('{"$k": 1}', Facts(names(), names(), names("k"), frozenset())),
        (
            "$match($s, /a$n/)",
            Facts(names("match s"), names(), names("n"), frozenset()),
        ),
        # No name starts with a digit.
        ("'$1 $'", Facts(names(), names(), names(), frozenset())),
        ("/* $a */ 1", Facts(names(), names(), names(), frozenset())),
        # $states, by the names after it.
        (
            "$states.input.a",
            Facts(names("states"), names(), names(), frozenset({("input", "a")})),
        ),
        (
            "$states.input & $states",
            Facts(names("states"), names(), names(), frozenset({("input",), ()})),
        ),
        ("$states[0].a", Facts(names("states"), names(), names(), frozenset({()}))),
        ("$x.states", Facts(names("x"), names(), names(), frozenset())),
        # What the parser cannot read.
        ("$x +", None),
        ("$foo(", None),
        ("", None),
    ],
)
def test_facts(code, expected):
    assert facts(code) == expected


@pytest.mark.parametrize(
    ("head", "steps", "expected"),
    [
        (tree("$states"), [], ()),
        (tree("$states"), steps_of(tree("$states.a"))[1:], ("a",)),
        (
            tree("$states"),
            steps_of(tree("$states.a.`b c`.入力"))[1:],
            ("a", "b c", "入力"),
        ),
        # A name that is filtered is a plain name, and what is no name ends them.
        (tree("$states"), steps_of(tree("$states.a[0].b"))[1:], ("a", "b")),
        (tree("$states"), steps_of(tree("$states.a.(b).c"))[1:], ("a",)),
        (tree("$states"), steps_of(tree("$states.*.a"))[1:], ()),
        (tree("$states"), steps_of(tree("$states.$f().a"))[1:], ()),
        # A path that filters $states itself, or binds a name to it.
        (tree("$states[0]"), steps_of(tree("$states.a"))[1:], ()),
        (first("variable", "$states@$s.a"), steps_of(tree("$states.a"))[1:], ()),
        (first("variable", "$states#$i.a"), steps_of(tree("$states.a"))[1:], ()),
    ],
)
def test_fields(head, steps, expected):
    assert fields(head, steps) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$a", ["variable a"]),
        ("$a + 1", ["binary +", "variable a", "number 1"]),
        ("$a.b", ["path None", "variable a", "name b"]),
        # A comment says nothing, wherever it stands and however the code ends.
        ("1 /* c */", ["number 1"]),
        ("/* c */ /**/ 1", ["number 1"]),
        ("1 /* / * \n */\n", ["number 1"]),
        # A pattern that re does not take, or that means something else there.
        ("/\\p{L}/ + 1", ["binary +", r"regex re.compile('\\\\p\\{L\\}')", "number 1"]),
    ],
)
def test_tree_of(code, expected):
    assert every(tree_of(code)) == expected


@pytest.mark.parametrize(
    "code",
    [
        "",
        "/* c */",
        "$foo(",
        "$x +",
        "[$x",
        "1 /",
        # A symbol that is not known, and % with no parent to read.
        "! 1",
        "~",
        "%.a",
        # A comment that is not closed.
        "$x /*",
        "$x /* c *",
        # More levels than are read.
        "(" * 2001 + "1" + ")" * 2001,
        "1" + " + 1" * 2001,
        "[" * 9000,
    ],
)
def test_tree_of_code_not_read(code):
    assert tree_of(code) is None


@pytest.mark.parametrize(
    ("node", "levels", "expected"),
    [
        (tree("1"), 1, False),
        (tree("1"), 0, True),
        (tree("$a + 1"), 1, True),
        (tree("$a + 1"), 2, False),
        # The deepest branch counts, on either side.
        (tree("(1 + 2) * 3"), 3, True),
        (tree("(1 + 2) * 3"), 4, False),
        (tree("3 * (1 + 2)"), 3, True),
    ],
)
def test_deeper(node, levels, expected):
    assert deeper(node, levels) == expected


@pytest.mark.parametrize(
    ("pattern", "flags", "expected"),
    [
        ("ab", "g", re.compile("ab")),
        ("a$n", "g", re.compile(r"a\$n")),
        ("(?<y>[0-9]+", "gi", re.compile(r"\(\?<y>\[0\-9\]\+")),
        ("", "g", re.compile("")),
    ],
)
def test_spelled_out(pattern, flags, expected):
    assert spelled_out(pattern, flags) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$a.b.c"), ["variable a", "name b", "name c"]),
        (tree("a"), ["name a"]),
        (tree("$a"), []),
        (tree("$a.b + 1"), []),
    ],
)
def test_steps_of(node, expected):
    assert shown(steps_of(node)) == expected


@pytest.mark.parametrize(
    ("code", "expected"), [("1", "1 "), ("1 /* c */", "1 /* c */ "), ("", " ")]
)
def test_readable(code, expected):
    assert readable(code) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$x"), False),
        (tree("$x[0]"), True),
        (tree("$x[a = 1]"), True),
        (tree("$f(1)[0]"), True),
        (tree("(1)[0]"), True),
        (first("variable", "$x@$e.a"), True),
        (first("variable", "$x#$i.a"), True),
        # The filter of another step, and one inside.
        (first("variable", "$x.a[0]"), False),
        (first("name", "$x.a[0]"), True),
        (tree("($x[0])"), False),
        # A grouping is no filter.
        (tree("$x{'k': 1}"), False),
    ],
)
def test_filtered(node, expected):
    assert filtered(node) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x", "x"),
        (" $x\n", "x"),
        ("$x /* c */", "x"),
        ("$入力", "入力"),
        ("$states", "states"),
        ("$", None),
        ("$$", None),
        ("$x[0]", None),
        ("$x.a", None),
        ("($x)", None),
        ("$x()", None),
        ("$x + 1", None),
        ("'$x'", None),
        ("x", None),
        ("$x +", None),
    ],
)
def test_lone_variable(code, expected):
    assert lone_variable(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x", True),
        ("$states", True),
        ("$a.b.c", True),
        ("$a.`b c`", True),
        (" $a . b ", True),
        ("$x[0]", False),
        ("$a.b[0]", False),
        ("$a[0].b", False),
        ("$a@$e.b", False),
        ("$a.(b)", False),
        ("$a.*", False),
        ("$a.$f()", False),
        ("$.a", False),
        ("$$.a", False),
        ("$", False),
        ("a.b", False),
        ("$f($x).a", False),
        ("'s'", False),
        ("$x +", False),
    ],
)
def test_path_alone(code, expected):
    assert path_alone(code) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$x"), True),
        (tree("$入力"), True),
        (tree("$states"), True),
        (first("variable", "$x.a"), True),
        (tree("$"), False),
        (tree("$$"), False),
        (tree("$x[0]"), False),
        (tree("$x[$ > 1]"), False),
        (first("variable", "$x@$e.a"), False),
        (first("variable", "$x#$i.a"), False),
        (tree("'$x'"), False),
        (tree("($x)"), False),
        (tree("$x()"), False),
        (first("name", "x"), False),
    ],
)
def test_named(node, expected):
    assert named(node) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x", True),
        ("$a.b.c", True),
        ("$", True),
        ("$count($x)", True),
        ("($v := 1; $v)", True),
        ("($x or $y)", True),
        ("'s'", True),
        ("1.5", True),
        ("true", True),
        ("null", True),
        # A - binds to what is after it alone.
        ("-1", False),
        (" -1", False),
        ("[1, 2]", False),
        ('{"k": 1}', False),
        ("$x[0]", False),
        ("$count($x)[0]", False),
        ("$a.b[0]", False),
        ("$a + 1", False),
        ("$a or $b", False),
        ("('(') + (')')", False),
        ("function($v) { $v }", False),
        ("$x +", False),
    ],
)
def test_atomic(code, expected):
    assert atomic(code) == expected


@pytest.mark.parametrize(
    ("code", "read", "expected"),
    [
        ("$m", {"m"}, [(0, 2, "m", Place.OPERAND)]),
        ("$string($m)", {"m"}, [(8, 10, "m", Place.OPERAND)]),
        ("$m & ''", {"m"}, [(0, 2, "m", Place.OPERAND)]),
        # The one item of an array, with its brackets.
        ("[$m]", {"m"}, [(0, 4, "m", Place.ITEM)]),
        ("[[$m]]", {"m"}, [(1, 5, "m", Place.ITEM)]),
        ("1 + [$m]", {"m"}, [(4, 8, "m", Place.ITEM)]),
        # Written with a space, it is an item whose brackets are not next to it.
        ("[ $m ]", {"m"}, [(2, 4, "m", Place.OTHER)]),
        ("[$m, 1]", {"m"}, [(1, 3, "m", Place.OTHER)]),
        ("$m.a", {"m"}, [(0, 2, "m", Place.OTHER)]),
        ("$x.$m", {"m"}, [(3, 5, "m", Place.OTHER)]),
        ("$m[0]", {"m"}, [(0, 2, "m", Place.OTHER)]),
        ("[$m[0]]", {"m"}, [(1, 3, "m", Place.OTHER)]),
        ("$m{'a': 1}", {"m"}, [(0, 2, "m", Place.OTHER)]),
        # In the order of the text.
        (
            "[$n] & $m & $n",
            {"m", "n"},
            [
                (0, 4, "n", Place.ITEM),
                (7, 9, "m", Place.OPERAND),
                (12, 14, "n", Place.OPERAND),
            ],
        ),
        # What only looks like a read, and characters of more than one byte.
        ("'$m' & $m", {"m"}, [(7, 9, "m", Place.OPERAND)]),
        ("/* $m */ $m", {"m"}, [(9, 11, "m", Place.OPERAND)]),
        ("$mm & $m", {"m"}, [(6, 8, "m", Place.OPERAND)]),
        ("'é😀' & $入力", {"入力"}, [(7, 10, "入力", Place.OPERAND)]),
        ("$m", {"n"}, []),
        ("$m", set(), []),
        ("[]", {"m"}, []),
        ("$m +", {"m"}, None),
    ],
)
def test_reads_of(code, read, expected):
    assert reads_of(code, read) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$x"), False),
        (tree("$x[0]"), True),
        (tree("$x{'k': 1}"), True),
        (tree("$f(1){'k': 1}"), True),
        (first("variable", "$x@$e.a"), True),
        (first("variable", "$x.a{'k': 1}"), False),
        (tree("$x.a{'k': 1}"), True),
    ],
)
def test_grouped(node, expected):
    assert grouped(node) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("[]", True),
        ("[1, [2]]", True),
        ("{}", True),
        ("{'k': $a}", True),
        (" [1] ", True),
        ("[1][0]", False),
        ("[1] & ''", False),
        ("[1]{'a': 1}", False),
        ("{'k': 1}.k", False),
        ("([1])", False),
        ("$f([1])", False),
        ("-1", False),
        ("-(1)", False),
        ("$a", False),
        ("[1", False),
    ],
)
def test_builds(code, expected):
    assert builds(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$a or $b", True),
        ("$a ? 1 : 2", True),
        ("$a ? 1", True),
        ("$v := 1", True),
        ("$a and $b or $c", True),
        ("$a and $b", False),
        ("$a = 1", False),
        ("$a = 'or'", False),
        ("$a & $b", False),
        ("$a", False),
        ("($a or $b)", False),
        ("$f($a or $b)", False),
        ("$a or", True),
    ],
)
def test_looser_than_and(code, expected):
    assert looser_than_and(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$a + $b", names("a b")),
        ("$count($a)", names("count a")),
        ("($w := 1; $w)", names()),
        ("'$n' & $m", names("m")),
        ("1", names()),
        # What the parser cannot read reads every name it spells.
        ("$f($x", names("f x")),
        ("'$n' +", names("n")),
        ("1 +", names()),
    ],
)
def test_names_read(code, expected):
    assert names_read(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x", names("x")),
        ("$x.a", names("x")),
        ("$x[0]", names("x")),
        ("'$x'", names()),
        # The operands of an operator, but for the right of and and or.
        ("$x + $y", names("x y")),
        ("'a' & $x", names("x")),
        ("$x = $y", names("x y")),
        ("-$x", names("x")),
        ("$x and $y", names("x")),
        ("$x or $y", names("x")),
        # The test of a conditional, not its branches, even where both read it.
        ("$c ? $x : $x", names("c")),
        ("$c ? $x", names("c")),
        # The arguments of a call, with the function.
        ("$f($x, $y.a)", names("f x y")),
        ("$x ~> $f", names()),
        ("[$x, 1]", names("x")),
        ("{'k': $x}", names("x")),
        ("{$x: 1}", names("x")),
        ("($x; $y)", names("x y")),
        ("($v := $x; $v)", names("x")),
        # Before it is bound, the name is the variable's.
        ("($y; $y := 1)", names("y")),
        # What may not be evaluated, or may be for each of no items.
        ("function() { $x }", names()),
        ("$map($r, function($i) { $x })", names("map r")),
        ("$r[$x = 1]", names("r")),
        ("$r.($x)", names("r")),
        ("$r^($x)", names("r")),
        ("$r{$x: 1}", names("r")),
        # One form in another.
        ("$c ? [$x] : 1", names("c")),
        ("[($c ? $x : 1), $x]", names("c x")),
        ("$count([-$x])", names("count x")),
        ("$ & $$", names()),
        ("$x +", names()),
    ],
)
def test_always_read(code, expected):
    assert always_read(code) == expected


@pytest.mark.parametrize(
    ("code", "name", "expected"),
    [
        ("$x + 1", "x", Strictness.ALWAYS),
        ("$x and $y", "x", Strictness.ALWAYS),
        ("$x and $y", "y", Strictness.CONDITIONAL),
        ("$c ? $x : 1", "x", Strictness.CONDITIONAL),
        ("$r[$x = 1]", "x", Strictness.CONDITIONAL),
        ("$xx & '$x'", "x", Strictness.NEVER),
        ("($x := 1; $x)", "x", Strictness.NEVER),
        # What the parser cannot read may read each name it spells.
        ("$x +", "x", Strictness.CONDITIONAL),
        ("$x +", "y", Strictness.NEVER),
    ],
)
def test_strictness(code, name, expected):
    assert strictness(code, name) is expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x", UndefinedPropagation.PROPAGATES),
        ("2 * $x + 1", UndefinedPropagation.PROPAGATES),
        ("$y", UndefinedPropagation.UNKNOWN),
        ("$x & 'a'", UndefinedPropagation.UNKNOWN),
        ("$x +", UndefinedPropagation.UNKNOWN),
    ],
)
def test_propagation(code, expected):
    assert propagation(code, "x") is expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$x"), True),
        (tree("$x + 1"), True),
        (tree("$a - $x"), True),
        (tree("2 * $x"), True),
        (tree("$x / $a"), True),
        (tree("$x % $a"), True),
        (tree("$a + $x * 2"), True),
        (tree("$y"), False),
        (tree("$y + 1"), False),
        (tree("'$x'"), False),
        # What gives a value for undefined, or is not known to give undefined.
        (tree("$x & 'a'"), False),
        (tree("$x = 1"), False),
        (tree("$x and true"), False),
        (tree("$type($x)"), False),
        (tree("$exists($x)"), False),
        (tree("[$x]"), False),
        (tree("-$x"), False),
        (tree("($x)"), False),
        (tree("$x.k"), False),
        (tree("$x[0]"), False),
        (tree("$c ? $x : 1"), False),
        (tree("($x & 'a') + 1"), False),
    ],
)
def test_carries(node, expected):
    assert carries(node, "x") == expected


@pytest.mark.parametrize(
    ("node", "bound", "expected"),
    [
        (tree("$x + $y"), names(), names("x y")),
        (tree("$x + $y"), names("x"), names("y")),
        (tree("$f($x)"), names("f"), names("x")),
        (tree("$x.a"), names("x"), names()),
        (tree("($v := $x; $v & $y)"), names("x"), names("y")),
        # Bound in the block, it is another's until its end only.
        (tree("[($x := 1; $x), $x]"), names(), names("x")),
        (tree("1"), names("x"), names()),
    ],
)
def test_eager(node, bound, expected):
    assert eager(node, bound) == expected


@pytest.mark.parametrize(
    ("parts", "bound", "expected"),
    [
        ([tree("$x"), None, [tree("$y + 1")]], names(), names("x y")),
        ([tree("$x"), tree("$y")], names("y"), names("x")),
        (tree("$x"), names(), names("x")),
        (None, names(), names()),
        ([], names(), names()),
    ],
)
def test_eager_in(parts, bound, expected):
    assert eager_in(parts, bound) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x", EvaluationCount(1, 1)),
        ("$x + $x", EvaluationCount(1, 2)),
        ("$c ? $x : 1", EvaluationCount(0, 1)),
        ("$c ? $x : [$x, $x]", EvaluationCount(0, 2)),
        ("$r.($x)", EvaluationCount(0, None)),
        ("$x & $r.($x)", EvaluationCount(1, None)),
        ("$y", EvaluationCount(0, 0)),
        ("$x +", EvaluationCount(0, None)),
    ],
)
def test_evaluations(code, expected):
    assert evaluations(code, "x") == expected


# The opposite of an order gives undefined and fails where the order does.
@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x > 1", "$x <= 1"),
        ("$x >= 1", "$x < 1"),
        ("$x < 1", "$x >= 1"),
        ("$x <= 1", "$x > 1"),
        # The operands stay as they are written.
        ("$x.`a > b` >= -1.50", "$x.`a > b` < -1.50"),
        ("$入力.a>0", "$入力.a<=0"),
        ("$x /* < */ < 1 /* > */", "$x /* < */ >= 1 /* > */"),
        ("$x = 1", None),
        ("$x > $n", None),
        ("$x > (", None),
    ],
)
def test_opposite_numeric_test(code, expected):
    assert opposite_numeric_test(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x > 1", (("x",), ">", 1)),
        ("$x >= -2", (("x",), ">=", -2)),
        ("$x < 1.5", (("x",), "<", 1.5)),
        ("$x <= 0", (("x",), "<=", 0)),
        (" $x.a.b>1 ", (("x", "a", "b"), ">", 1)),
        # A name in backquotes is the name.
        ("$x.`a` > 1", (("x", "a"), ">", 1)),
        ("$x.`a and b` > 1", (("x", "a and b"), ">", 1)),
        ("$x > 9007199254740991", (("x",), ">", 9007199254740991)),
    ],
)
def test_numeric_test(code, expected):
    assert numeric_test(code) == expected


@pytest.mark.parametrize(
    "code",
    [
        "$x > (",
        "$x",
        "$x = 1",
        "$x != 1",
        "1 > 0",
        "1 < $x",
        "$x > $n",
        "$x > '1'",
        # The context, a call or a block may give anything.
        "$ > 1",
        "$.a > 1",
        "a > 1",
        "$random() > 1",
        "($x := 1; $x) > 0",
        # A filter, a grouping, a binding or [] on any part of it.
        "$x[0] > 1",
        "$x.a[0] > 1",
        '$x.a{"k": 1} > 1',
        "$x@$e.a > 1",
        "$x.$sum(a) > 1",
        "$x[] > 1",
        "$x.a[] > 1",
        "$x > 1[]",
        "$x > 1[0]",
        # A double may stand for more than one number from here on.
        "$x > 9007199254740992",
        "$x > -9007199254740992",
    ],
)
def test_numeric_test_of_no_plain_test(code):
    assert numeric_test(code) is None


@pytest.mark.parametrize(
    ("one", "other", "expected"),
    [
        ("$x > 1", "$x > 2", "$x > 2"),
        ("$x > 2", "$x > 1", "$x > 2"),
        ("$x > 1", "$x >= 1", "$x > 1"),
        ("$x >= 1", "$x > 1", "$x > 1"),
        ("$x >= 2", "$x > 1", "$x >= 2"),
        ("$x < 1", "$x < 2", "$x < 1"),
        ("$x <= 2", "$x < 1.5", "$x < 1.5"),
        ("$x < 1", "$x <= 1", "$x < 1"),
        ("$x <= 1", "$x < 1", "$x < 1"),
        ("$x <= -1", "$x < 0", "$x <= -1"),
        # The first of two that say the same.
        ("$x.a > 1", "$x.`a`>1", "$x.a > 1"),
        ("$x.a >= 2", "$x.`a` > 2", "$x.`a` > 2"),
        # Another direction, another path, or no plain test.
        ("$x > 1", "$x < 2", None),
        ("$x > 1", "$y > 2", None),
        ("$x.a > 1", "$x.b > 2", None),
        ("$x > 1", "$x.a > 2", None),
        ("$x[0] > 1", "$x > 2", None),
        ("$x > 2", "$x[0] > 1", None),
        ("$x[0] > 1", "$x[0] > 1", None),
    ],
)
def test_stronger_numeric_test(one, other, expected):
    assert stronger_numeric_test(one, other) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$x", 1),
        ("$x.a", 1),
        ("$x[0]", 1),
        ("$y", 0),
        ("$xx", 0),
        ("'$x'", 0),
        ("1", 0),
        # Each place it is read in counts.
        ("$x + $x", 2),
        ("[$x, -$x, {'k': $x}]", 3),
        ("$f($x, $x)", 2),
        ("$x and $x", 2),
        ("$x ~> $f($x)", 2),
        # The test of a conditional and the branch that reads more.
        ("$x ? $x : 1", 2),
        ("$c ? $x : [$x, $x]", 2),
        ("$c ? $x", 1),
        ("($c ? $x : 1) + ($c ? 1 : $x)", 2),
        # A name bound in a block is not the variable from there on.
        ("($x := 1; $x + $x)", 0),
        ("($x := $x + 1; $x)", 1),
        ("($z := $x; $z + $z)", 1),
        ("($x; ($x := 1; $x); $x)", 2),
        # What may be evaluated for each item.
        ("function() { $x }", math.inf),
        ("$map($r, function($i) { $i + $x })", math.inf),
        ("$map($r, function($x) { $x })", 0),
        ("$r[$x = 1]", math.inf),
        ("$r.b[$x]", math.inf),
        ("$r.($x)", math.inf),
        ("$r^($x)", math.inf),
        ("$r{$string($x): 1}", math.inf),
        ("$r{'k': $x}", math.inf),
        ("$x.($y)", 1),
        # Bound to each item by the path.
        ("$r@$x.($x)", 0),
        ("$r#$x.b.($x)", 0),
        ("$r.b@$x.($x)", 0),
        # One form in another.
        ("[$c ? $r.($x) : 1]", math.inf),
        ("$x +", math.inf),
    ],
)
def test_most_reads(code, expected):
    assert most_reads(code, "x") == expected


@pytest.mark.parametrize(
    ("node", "bound", "expected"),
    [
        (tree("$x + $x"), names(), 2),
        (tree("$x + $x"), names("y"), 2),
        (tree("$x + $x"), names("x y"), 0),
        (tree("$r.($x)"), names(), math.inf),
        (tree("$r.($x)"), names("x"), 0),
        (tree("$r[$x]"), names("x"), 0),
        (tree("function() { $x }"), names("x"), 0),
        (tree("$x ? $x : $x"), names("x"), 0),
    ],
)
def test_most(node, bound, expected):
    assert most(node, "x", bound) == expected


@pytest.mark.parametrize(
    ("parts", "bound", "expected"),
    [
        ([tree("$x"), None, [tree("$x + $x")]], names(), 3),
        ([tree("$x"), tree("$r.($x)")], names(), math.inf),
        ([tree("$x"), tree("$x")], names("x"), 0),
        (tree("$x"), names(), 1),
        (None, names(), 0),
    ],
)
def test_most_in(parts, bound, expected):
    assert most_in(parts, "x", bound) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$r"), []),
        (tree("$r[0]"), ["filter None"]),
        (first("name", "$r.b[0][1]"), ["filter None", "filter None"]),
        # The parser keeps the terms of a sort, and a grouping, in nodes that have
        # no type.
        (first("sort", "$r^(a, >b)"), ["None None", "None None"]),
        (tree("$r{'k': 1, 'l': 2}"), ["None None"]),
        (tree("$r.b[0]"), []),
        (tree("$r + 1"), []),
    ],
)
def test_per_item(node, expected):
    assert shown(per_item(node)) == expected


@pytest.mark.parametrize(
    ("node", "bound", "expected"),
    [
        (tree("$y + $x"), names(), True),
        (tree("$y + $x"), names("y"), True),
        (tree("$y + $x"), names("x"), False),
        (tree("function() { $x }"), names(), True),
        (tree("function($x) { $x }"), names(), False),
        (tree("$y & '$x'"), names(), False),
    ],
)
def test_repeats(node, bound, expected):
    assert repeats(node, "x", bound) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("1", 1),
        ("'a'", "a"),
        ("true", True),
        ("-3", -3),
        ("9007199254740991", 9007199254740991),
        ("(2 + 3) * -1", -5),
        ("1.5 * 2", 3),
        ("3 / 3", 1),
        ("7 % 4", 3),
        ("1 = 1.0", True),
        ("'a' != 'b'", True),
        ("[1] = [1]", True),
        ("1 < 2", True),
        ("2 <= 1.5", False),
        ("true and (1 = 2)", False),
        ("false or 1", True),
        ("false ? 1 : 2", 2),
        ("[1, [2], 'a']", [1, [2], "a"]),
        ("[]", []),
        ("{'a': [1, 2]}", {"a": [1, 2]}),
        ("{'a': [1, 2]}.a[1]", 2),
        ("[1, 2][0]", 1),
        ("$count([1, 2])", 2),
        ("$exists(1)", True),
        ("$not(true)", False),
        ("$boolean([0])", False),
        ("$append([1], [2])", [1, 2]),
        ("$type('a')", "string"),
        ("1 /* c */", 1),
        ("'é😀'", "é😀"),
        # The escape of one character JSON writes with one, next to the surrogates.
        (r"'\ud7ff\ue000'", "\ud7ff\ue000"),
    ],
)
def test_constant(code, expected):
    assert constant(code) == (True, expected)


@pytest.mark.parametrize(
    "code",
    [
        # What reads something, or gives another value each time.
        "$x + 1",
        "$states.input",
        "a",
        "$",
        "$random()",
        "$now()",
        "function() { 1 }",
        "($v := 1; 2)",
        # What JSONata and jsonata-python may give differently.
        "$string(1)",
        "'a' & 'b'",
        "'a' < 'b'",
        "1 / 3",
        "1.5",
        "[1.5]",
        "9007199254740993 - 1",
        "9007199254740991 + 1",
        r"'\ud83d\ude00'",
        r"{'\ud83d': 1}",
        # What the deployment replaces.
        "'${Name}' = 'a'",
        # Step Functions counts a null as one item, and jsonata-python as none.
        "$count(null)",
        "$count((null))",
        "$count({'a': null}.a)",
        "$count(true ? null : 1)",
        # What is null or undefined, or fails.
        "null",
        "[null]",
        "{'a': 1}.b",
        "false ? 1",
        "1 / 0",
        "-'a'",
        "1 + 'a'",
        "$count(1, 2)",
        "$x +",
    ],
)
def test_constant_of_no_constant(code):
    assert constant(code) == (False, None)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("2", (True, "2")),
        ("2.0", (True, "2")),
        ("1 + 1", (True, "2")),
        ("'é😀'", (True, '"é😀"')),
        (r"""'q"\\\n'""", (True, r'"q\"\\\n"')),
        ("{'k': [1, true]}", (True, '{"k": [1, true]}')),
        ("[]", (True, "[]")),
        ("1.5", (False, "")),
        ("null", (False, "")),
        ("1 / 0", (False, "")),
        ("$x", (False, "")),
        ("$x +", (False, "")),
    ],
)
def test_evaluated(code, expected):
    assert evaluated(code) == expected


@pytest.mark.parametrize(
    ("node", "strings", "expected"),
    [
        (tree("1"), False, True),
        (tree("9007199254740991"), False, True),
        (tree("9007199254740992"), False, False),
        (tree("'a'"), True, True),
        (tree("'${Name}'"), True, False),
        (tree("'$Name'"), True, True),
        (tree(r"'\ud83d\ude00'"), True, False),
        (tree("null"), False, True),
        (tree("1 + 2 * 3 - 4 / 5 % 6"), False, True),
        (tree("1 = 2 and 1 != 2 or true"), False, True),
        (tree("'a' & 'b'"), True, False),
        (tree("1 in [1]"), False, False),
        (tree("[1..3]"), False, False),
        # An order may be of strings where any is written.
        (tree("1 < 2"), False, True),
        (tree("1 < 2"), True, False),
        (tree("[1, {'k': -(2)}]"), True, True),
        (tree("true ? 1 : 2"), False, True),
        (tree("(1; 2)"), False, True),
        (tree("$count([1])"), False, True),
        (tree("$count($x)"), False, False),
        (tree("$string(1)"), False, False),
        (tree("$random()"), False, False),
        (tree("(function() { 1 })()"), False, False),
        (tree("[1, 2][1]"), False, True),
        (tree("[1, 2][$x]"), False, False),
        (tree("{'k': 1}.k"), True, True),
        (tree("{'k': [1]}.k[0]"), True, True),
        (tree("{'k': [1]}.k[$x]"), True, False),
        (tree("k"), False, False),
        (tree("$x"), False, False),
        (tree("function($v) { $v }"), False, False),
        (tree("/a/"), False, False),
        # In any place of what is closed.
        (tree("[1, $x]"), False, False),
        (tree("{'k': $x}"), True, False),
        (tree("true ? 1 : $x"), False, False),
    ],
)
def test_closed(node, strings, expected):
    assert closed(node, strings) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, True),
        ("", True),
        (-7, True),
        (2**53 - 1, True),
        (2**53, False),
        (1 - 2**53, True),
        (-(2**53), False),
        (2.0, True),
        (1.5, False),
        (2.0**53, False),
        (math.inf, False),
        (math.nan, False),
        (None, False),
        ([], True),
        ({}, True),
        ([1, {"k": [2.0]}], True),
        ([1, {"k": [1.5]}], False),
        ([None], False),
        ({"k": None}, False),
        ({1: 2}, False),
        (len, False),
    ],
)
def test_representable(value, expected):
    assert representable(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "None"),
        (True, "True"),
        ("é", "'é'"),
        (1, "1"),
        (1.5, "1.5"),
        (2.0, "2"),
        (-0.0, "0"),
        (2.0**53, "9007199254740992.0"),
        (math.inf, "inf"),
        ([2.0, [1.5, []]], "[2, [1.5, []]]"),
        ({"k": 2.0, "l": {"m": [3.0]}}, "{'k': 2, 'l': {'m': [3]}}"),
    ],
)
def test_plain(value, expected):
    # 2 and 2.0 are equal, and written differently.
    assert repr(plain(value)) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$order.id", True),
        ("($order := 1; 2)", True),
        ("function($order) { 1 }", True),
        ("$uppercase('$order')", True),
        ("$orders.id", False),
        ("order", False),
        ("'order'", False),
        ("1 +", True),
    ],
)
def test_mentions(code, expected):
    assert mentions(code, "order") == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$states.input.a", {("input", "a")}),
        ("$states.context.State.Name", {("context", "State", "Name")}),
        ("$states.input & $states.context.Task", {("input",), ("context", "Task")}),
        ("$states.context.(Execution)", {("context",)}),
        ("$states", {()}),
        ("$states[0].input", {()}),
        ("'$states.input'", set()),
        ("$x.states", set()),
        # Where the parser cannot read it, it may be read in any way.
        ("$states.input(", {()}),
        ("$x +", set()),
    ],
)
def test_states_read(code, expected):
    assert states_read(code) == expected


# The parts of the context, as the documentation of the Context object names them.
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (("context", "Execution"), True),
        (("context", "Execution", "Input", "a"), True),
        (("context", "StateMachine", "Id"), True),
        (("context", "Map", "Item", "Index"), True),
        (("context", "State", "Name"), False),
        (("context", "Task", "Token"), False),
        (("context",), False),
        ((), False),
        (("input", "Execution"), False),
        (("Execution", "Id"), False),
    ],
)
def test_shared(path, expected):
    assert shared(path) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$states.context.Execution.Input.a", False),
        ("$states.context.StateMachine.Id", False),
        ("$states.context.Map.Item.Index", False),
        ("$x.states & '$states.input'", False),
        ("$states.input.a", True),
        ("$states.result", True),
        ("$states.errorOutput", True),
        ("$states.context.Task.Token", True),
        ("$states.context.State.Name", True),
        # Read whole, or another way, any part may be read.
        ("$states.context", True),
        ("$states", True),
        ("$states[0]", True),
        ("$states.context.(Execution)", True),
        ("$states.input(", True),
        ("[$states.context.Execution.Id, $states.input]", True),
    ],
)
def test_reads_own_states(code, expected):
    assert reads_own_states(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$states.context.Execution.Id", False),
        ("$states.input.a", False),
        ("$states.result", False),
        ("$x", False),
        ("$states.context.Task.Token", True),
        ("$states.context.State.EnteredTime", True),
        ("$states.context", True),
        ("$states", True),
        ("$states.input(", True),
        ("[$states.input, $states.context.Task.Token]", True),
    ],
)
def test_reads_own_context(code, expected):
    assert reads_own_context(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$states.context.State.Name", True),
        ("$states.context.State.Name.x", True),
        ("$states.context.State", True),
        ("$states.context", True),
        ("$states", True),
        ("$states.context.(State)", True),
        ("$states.input(", True),
        ("$states.context.State.EnteredTime", False),
        ("$states.context.State.RetryCount", False),
        ("$states.context.Task.Token", False),
        ("$states.context.Execution.Name", False),
        ("$states.input.Name", False),
        ("$x", False),
    ],
)
def test_reads_the_name(code, expected):
    assert reads_the_name(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$states.context.State.Name", True),
        ("$states.context.State.EnteredTime", True),
        ("$states.context.State", True),
        ("$states.context", True),
        ("$states", True),
        ("$states.input(", True),
        ("$states.context.Task.Token", False),
        ("$states.context.Execution.Name", False),
        ("$states.input.State", False),
        ("$x", False),
    ],
)
def test_reads_state_name(code, expected):
    assert reads_state_name(code) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (Sensitivity(), False),
        (Sensitivity(evaluation_count=True), True),
        (Sensitivity(evaluation_instance=True), True),
        (Sensitivity(dependencies_unknown=True), True),
    ],
)
def test_varies(given, expected):
    assert given.varies == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$a + 1", Sensitivity()),
        ("$random()", Sensitivity(evaluation_count=True)),
        ("$uuid()", Sensitivity(evaluation_count=True)),
        ("$shuffle($xs)", Sensitivity(evaluation_count=True)),
        # Passed on, as to $map, it may be called too.
        ("$map($r, $random)", Sensitivity(evaluation_count=True)),
        ("$now()", Sensitivity(evaluation_instance=True)),
        ("$millis()", Sensitivity(evaluation_instance=True)),
        (
            "$c ? $uuid() : [$now()]",
            Sensitivity(evaluation_count=True, evaluation_instance=True),
        ),
        ("$eval('1')", Sensitivity(dependencies_unknown=True)),
        ("'$random()' & random", Sensitivity()),
        ("($random := function() { 1 }; $random())", Sensitivity()),
        ("1 +", Sensitivity(dependencies_unknown=True)),
        (
            "$random(",
            Sensitivity(evaluation_count=True, dependencies_unknown=True),
        ),
    ],
)
def test_sensitivity(code, expected):
    assert sensitivity(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$a + 1", False),
        ("$random()", True),
        ("$now()", True),
        ("$eval('1')", True),
        ("1 +", True),
    ],
)
def test_changes(code, expected):
    assert changes(code) == expected


@pytest.mark.parametrize(
    ("node", "bound", "expected"),
    [
        (tree("$a + $b"), names(), ["a", "b"]),
        (tree("$a + $b"), names("a"), ["b"]),
        (tree("$ & $$ & '$a'"), names(), []),
        (tree("$count($a)"), names("a"), ["count"]),
        # A block binds a name for what comes after.
        (tree("($x := $x + 1; $x * $y)"), names(), ["x", "y"]),
        (tree("($w := 1; $w)[$w]"), names(), ["w"]),
        (tree("($w := 1; ($w := 2); $w)"), names(), []),
        # A binding anywhere but right in a block binds nothing for certain.
        (tree("$f(($w := 1)) + $w"), names("f"), ["w"]),
        # A function binds its parameters for its body.
        (tree("function($k) { $k + $a }"), names(), ["a"]),
        (tree("[function($k) { 1 }, $k]"), names(), ["k"]),
        # A step binds its names for its filters and the steps after it.
        (tree("$xs#$j[$j > $b].($j)"), names(), ["xs", "b"]),
        (tree("$xs@$e.($e + $f)"), names(), ["xs", "f"]),
        (tree("$xs.a.b@$e.($e)"), names(), ["xs"]),
        (tree("$xs.($e).b@$e"), names(), ["xs", "e"]),
        (tree("$ys[$ != $n]"), names(), ["ys", "n"]),
        (tree("$c ? $a : $b"), names(), ["b", "c", "a"]),
    ],
)
def test_free(node, bound, expected):
    assert sorted(free(node, bound)) == sorted(expected)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("foo", "foo"),
        ("foo.bar", "foo"),
        ("$", "$"),
        ("$.foo", "$"),
        ("$exists(foo)", "foo"),
        ("function() { foo }", "foo"),
        ("[1, {'k': foo}]", "foo"),
        ("$c ? 1 : foo", "foo"),
        ("(foo).bar", "foo"),
        # Rejected everywhere.
        ("$$", "$$"),
        ("$x[$$.a = 1]", "$$"),
        # These give an item.
        ("$x.foo", None),
        ("$x.(foo)", None),
        ("$x[foo]", None),
        ("$x[$ > 1]", None),
        ("$x{$string(a): foo}", None),
        ("$x^(a)", None),
        ("$x.($exists(foo))", None),
        # These need none.
        ("$string()", None),
        ("'$ foo'", None),
        ("$a + 1", None),
        ("foo +", None),
    ],
)
def test_unsupported_reference(code, expected):
    assert unsupported_reference(code) == expected


@pytest.mark.parametrize(
    ("node", "given", "expected"),
    [
        (tree("foo & bar"), False, ["foo", "bar"]),
        (tree("foo & bar"), True, []),
        (tree("$count([foo, $$, $])"), False, ["foo", "$$", "$"]),
        (tree("$count([foo, $$, $])"), True, ["$$"]),
        (tree("foo[bar].baz"), False, ["foo"]),
        (tree("$x[$$ = foo]"), False, ["$$"]),
        (tree("$x"), False, []),
    ],
)
def test_references(node, given, expected):
    assert list(references(node, given)) == expected


# The functions whose first argument, left out, is the context, by their
# signatures in JSONata: m stands for a value that is missing.
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        # x-b?, s-nn?, s-(sf)n?, o-f? and (nsb)-.
        ("string", "^([asnblfom]?)([bm]?)$"),
        ("substring", "^([sm]?)([nm])([nm]?)$"),
        ("split", "^([sm]?)([sfm])([nm]?)$"),
        ("sift", "^([om]?)(f?)$"),
        ("number", "^([nsbm]?)$"),
    ],
)
def test_filled_from_context(name, expected):
    assert filled_from_context()[name].pattern == expected


@pytest.mark.parametrize(
    "expected",
    [
        names(
            "string substring substringBefore substringAfter lowercase uppercase"
            " length trim pad match contains replace split formatNumber formatBase"
            " formatInteger parseInteger number floor ceil round abs sqrt power"
            " boolean not sift keys lookup spread each base64encode base64decode"
            " encodeUrlComponent encodeUrl decodeUrlComponent decodeUrl toMillis"
            " fromMillis clone"
        )
    ],
)
def test_filled_from_context_names(expected):
    assert filled_from_context().keys() == expected


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        # Left out, by the documentation of each function, and then given.
        ("string", (), True),
        ("string", ("s",), False),
        ("length", (), True),
        ("length", ("s",), False),
        ("number", (), True),
        ("number", ("s",), False),
        ("floor", (), True),
        ("boolean", (), True),
        ("keys", (), True),
        ("keys", ("o",), False),
        ("substring", ("n",), True),
        ("substring", ("n", "n"), True),
        ("substring", ("s", "n"), False),
        ("substring", ("s", "n", "n"), False),
        ("substringBefore", ("s",), True),
        ("substringBefore", ("s", "s"), False),
        ("contains", ("f",), True),
        ("contains", ("s", "s"), False),
        ("split", ("s",), True),
        ("split", ("s", "n"), True),
        ("split", ("s", "s"), False),
        ("match", ("f",), True),
        ("match", ("s", "f"), False),
        ("replace", ("s", "s"), True),
        ("replace", ("s", "s", "s"), False),
        ("pad", ("n",), True),
        ("pad", ("s", "n"), False),
        ("formatNumber", ("s",), True),
        ("formatNumber", ("n", "s"), False),
        ("formatBase", (), True),
        ("formatBase", ("n",), False),
        ("round", ("n", "n"), False),
        ("power", ("n",), True),
        ("power", ("n", "n"), False),
        ("lookup", ("s",), True),
        ("lookup", ("o", "s"), False),
        ("each", ("f",), True),
        ("each", ("o", "f"), False),
        ("toMillis", (), True),
        ("toMillis", ("s", "s"), False),
        ("fromMillis", ("n", "s", "s"), False),
        ("fromMillis", ("s",), True),
        # What may be missing, or anything, may leave the first place empty.
        ("pad", ("ns", "nm"), True),
        ("pad", ("s", "nm"), False),
        ("substring", ("s", ANY), False),
        ("substring", (ANY, ANY), True),
        ("substring", (ANY, "n"), True),
        ("substring", (ANY, "n", "n"), False),
        ("string", (ANY,), False),
        # More arguments than there are places, and functions that take none
        # from the context.
        ("string", ("s", "b", "b"), False),
        ("count", (), False),
        ("f", (), False),
    ],
)
def test_may_fill(name, arguments, expected):
    assert may_fill(name, arguments) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("1.5"), "n"),
        (tree("'a'"), "s"),
        (tree("true"), "b"),
        (tree("/a/"), "f"),
        (tree("function($v) { $v }"), "f"),
        (tree("[1]"), "a"),
        (tree("{'a': 1}"), "o"),
        (tree("$a & 1"), "s"),
        (tree("$a and $b"), "b"),
        (tree("$a or $b"), "b"),
        # Undefined where an operand is.
        (tree("$a + 1"), "nm"),
        (tree("$a % 2"), "nm"),
        (tree("-$a"), "nm"),
        (tree("$a = 1"), "bm"),
        (tree("$a <= 1"), "bm"),
        (tree("$a in [1]"), "bm"),
        # What is only known when it is evaluated.
        (tree("$x"), ANY),
        (tree("$x.a"), ANY),
        (tree("$f(1)"), ANY),
        (tree("(1)"), ANY),
        (tree("true ? 1 : 2"), ANY),
        (tree("null"), ANY),
        (tree("[1..2]"), "a"),
    ],
)
def test_symbols_of(node, expected):
    assert symbols_of(node) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$string()", True),
        ("$exists($string())", True),
        ("$c ? 1 : $string()", True),
        ("function() { $string() }", True),
        ("$substring($s, 1)", True),
        ("$split('b', 2)", True),
        # -$n is a number or undefined, and with undefined after it, a number in
        # $s is the width, which leaves the first place to the context.
        ("$pad($s, -$n)", True),
        ("$pad($s, -10)", False),
        ("$string($x)", False),
        ("$split($v, '')", False),
        ("$formatNumber($x, '0.00')", False),
        ("$match($text, /a/)", False),
        # A step or a filter gives an item.
        ("$xs.$string()", False),
        ("$xs[$string() = 'a']", False),
        ("$xs^($string())", False),
        ("$a + 1", False),
        ("$string(", True),
    ],
)
def test_reads_context(code, expected):
    assert reads_context(code) == expected


@pytest.mark.parametrize(
    ("node", "given", "applied", "expected"),
    [
        (tree("$string()"), False, False, [True]),
        (tree("$string()"), True, False, []),
        (tree("$string($x)"), False, False, [False]),
        (tree("$f()"), False, False, []),
        # Its arguments are not all written in the call.
        (tree("$pad(?, -10)"), False, False, [True]),
        (tree("$pad(?, -10)"), True, False, []),
        # Passed or bound as a value, wherever that is.
        (tree("$map($xs, $string)"), False, False, [True]),
        (tree("$map($xs, $string)"), True, False, [True]),
        (tree("($f := $string; $f())"), False, False, [True]),
        # ~> writes an argument before those of the call.
        (tree("$string()"), False, True, [False]),
        (tree("$substring(1)"), False, True, [True]),
        (tree("$s ~> $pad(-10)"), False, False, [False]),
        (tree("$s ~> $contains($string())"), False, False, [False, True]),
        (tree("$string() ~> $f()"), False, False, [True]),
        (tree("$xs.$string()"), False, False, []),
        (tree("$string().a"), False, False, [True]),
        # What is called may be no name, and may read the context itself.
        (tree("(function() { $string() })()"), False, False, [True]),
        (tree("$a + 1"), False, False, []),
    ],
)
def test_filling(node, given, applied, expected):
    assert list(filling(node, given, applied)) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$xs"), names()),
        (first("variable", "$xs@$e.a"), names("e")),
        (first("variable", "$xs#$j.a"), names("j")),
        (first("variable", "$xs@$e#$j.a"), names("e j")),
        (first("name", "$xs@$e.a#$j.b"), names("j")),
        (first("name", "$xs@$e.a.b"), names()),
    ],
)
def test_binds(node, expected):
    assert binds(node) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("function() { $a }"), names()),
        (tree("function($a) { $b }"), names("a")),
        (tree("function($a, $入力) { 1 }"), names("a 入力")),
    ],
)
def test_parameters(node, expected):
    assert parameters(node) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("$入力"), "入力"),
        (tree("$"), ""),
        (tree('"$a \\"b\\" \\n"'), '$a "b" \n'),
        (tree("''"), ""),
        (first("name", "`a b`"), "a b"),
        # What has no name and is no text.
        (tree("1"), ""),
        (tree("true"), ""),
        (tree("$a.b"), ""),
        (None, ""),
    ],
)
def test_text(node, expected):
    assert text(node) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("1"), ["number 1"]),
        (
            tree("[$a, -$b]"),
            ["unary [", "variable a", "unary -", "variable b"],
        ),
        (
            tree("$a.b[0]"),
            ["path None", "variable a", "name b", "filter None", "number 0"],
        ),
        (tree("{'k': $a}"), ["unary {", "string k", "variable a"]),
    ],
)
def test_nodes(node, expected):
    assert shown(nodes(node)) == expected


@pytest.mark.parametrize(
    ("node", "skipped", "expected"),
    [
        (tree("1"), (), []),
        (tree("$a + 1"), (), ["variable a", "number 1"]),
        (tree("$a + 1"), ("lhs",), ["number 1"]),
        (tree("$a + 1"), ("lhs", "rhs"), []),
        (tree("$a + 1"), ("steps",), ["variable a", "number 1"]),
        (tree("$a.b.c"), (), ["variable a", "name b", "name c"]),
        (tree("$a.b"), ("steps",), []),
        (
            tree("{'k': $a, 'l': 2}"),
            (),
            ["string k", "variable a", "string l", "number 2"],
        ),
        # Not what is under those in turn.
        (tree("$a + ($b * 2)"), (), ["variable a", "block None"]),
    ],
)
def test_children(node, skipped, expected):
    assert shown(children(node, *skipped)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (tree("1"), ["number 1"]),
        ([tree("1"), tree("2")], ["number 1", "number 2"]),
        (
            (tree("1"), [tree("2"), (tree("3"),)]),
            ["number 1", "number 2", "number 3"],
        ),
        ([None, "1", tree("2"), 3, {"k": tree("4")}], ["number 2"]),
        ([], []),
        ("text", []),
        (None, []),
    ],
)
def test_within(value, expected):
    assert shown(within(value)) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$states.input.a", True),
        ("$states", True),
        ("$states.input(", True),
        ("[$x, $states.input]", True),
        ("$states.result", False),
        ("$states.errorOutput.Error", False),
        ("$states.context.Execution.Input", False),
        ("$input", False),
    ],
)
def test_reads_the_input(code, expected):
    assert reads_the_input(code) is expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (tree("null"), True),
        (tree("(null)"), True),
        (tree("{'a': null}.a"), True),
        (tree("true ? null : 1"), True),
        (tree("[null]"), False),
        (tree("true"), False),
        (tree("1"), False),
    ],
)
def test_may_be_null(node, expected):
    assert may_be_null(node) is expected


def placed(code: str) -> list[tuple[object, tuple[int, int, Place]]]:
    """What places_in says of the parts of code, each by its value."""
    found = tree(code)
    places = places_in(found, code)
    return [(n.value, places[id(n)]) for n in nodes(found) if id(n) in places]


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$m", []),
        ("[$m]", [("m", (0, 4, Place.ITEM))]),
        ("[$m, 1]", [("m", (0, 0, Place.OTHER)), (1, (0, 0, Place.OTHER))]),
        ("$m.$n", [("m", (0, 0, Place.OTHER)), ("n", (0, 0, Place.OTHER))]),
    ],
)
def test_places_in(code, expected):
    assert placed(code) == expected
