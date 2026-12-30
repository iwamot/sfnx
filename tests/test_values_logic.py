from dataclasses import replace

import pytest

from sfnx.expressions_logic import ADD, MULTIPLY, WRITTEN, Expr
from sfnx.jsontypes_logic import OBJECT, Type
from sfnx.values_logic import (
    as_expr,
    both,
    both_reads,
    bound_first,
    bound_in,
    bound_once,
    composed,
    grouped,
    in_place_of,
    put_in_place,
    read_through,
    shorter,
    spelled_in,
    template_code,
    written_sum,
    written_value,
)
from tests.tables import (
    DICT,
    FAILING,
    MINUS,
    MISSING,
    NO,
    NONE,
    NUM,
    NUMS,
    ONE,
    ONES,
    READING,
    SUM,
    TWO,
    YES,
    A,
    M,
    N,
    X,
    js,
    text,
)

PATH = js("$o.items", "o", defined=True, total=True)
LONG = js("$number($s) + $number($s)", "s", precedence=WRITTEN)
# Expressions a pass has noted: the assignments each reads, the one it is the
# value of, the catchers whose way it is on, and what reaches it where it fails.
NOTED = replace(
    N,
    reads=frozenset({("n", 1)}),
    defines=5,
    excepts=frozenset({("t", 0)}),
    fails=frozenset({frozenset({("n", 1)})}),
)
VALUE = replace(
    M,
    reads=frozenset({("m", 2)}),
    defines=6,
    fails=frozenset({frozenset({("m", 2)})}),
)
MAY_FAIL = replace(
    FAILING,
    reads=frozenset({("s", 3)}),
    fails=frozenset({frozenset({("s", 3)})}),
)


@pytest.mark.parametrize(
    ("template", "values", "expected"),
    [
        ("{% $n + 1 %}", {"n": M}, js("$m + 1", "m", WRITTEN)),
        ("{% $n %}", {"n": ONE}, ONE),
        ("{% $n + 1 %}", {"n": ONE}, js("1 + 1", "", WRITTEN)),
        ("{% [$n] %}", {"n": MINUS}, js("[(-1)]", "", WRITTEN)),
        ("{% 2 - $n %}", {"n": MINUS}, js("2 - (-1)", "", WRITTEN)),
        # In parentheses where an operator is around it.
        (
            "{% $n * 2 %}",
            {"n": js("$m + 1", "m", ADD)},
            js("($m + 1) * 2", "m", WRITTEN),
        ),
        # Read more than once: a path stays in place, and what is longer is
        # bound to the name of the variable.
        ("{% $n + $n %}", {"n": PATH}, js("$o.items + $o.items", "o", WRITTEN)),
        (
            "{% $n * $n %}",
            {"n": LONG},
            js("($n := $number($s) + $number($s); $n * $n)", "number s", WRITTEN),
        ),
        # Another value put in place reads m from before the state, so the one
        # of m is not bound to that name.
        (
            "{% $m * $m * $n %}",
            {"m": LONG, "n": js("$m + 1", "m", ADD)},
            js(
                "($number($s) + $number($s)) * ($number($s) + $number($s)) * ($m + 1)",
                "number s m",
                WRITTEN,
            ),
        ),
        # Two at once, each the other's variable from before.
        ("{% $n - $m %}", {"n": M, "m": N}, js("$m - $n", "n m", WRITTEN)),
        # A name that begins alike.
        ("{% $nn + $n %}", {"n": M}, js("$nn + $m", "nn m", WRITTEN)),
        ("{% $x %}", {"n": M}, js("$x", "x")),
        ("text $n", {"n": M}, "text $n"),
        (3, {"n": M}, 3),
        (
            {"a": "{% $n %}", "b": ["{% $n + 1 %}", 2], "Comment": "{% $n %}"},
            {"n": M},
            {"a": M, "b": [js("$m + 1", "m", WRITTEN), 2], "Comment": M},
        ),
        ([], {"n": M}, []),
        # What is known of the field stays, and what is noted on it.
        (
            js("$n + 1", "n", ADD, NUM, defined=True),
            {"n": TWO},
            js("2 + 1", "", WRITTEN, NUM, defined=True),
        ),
        (NOTED, {"n": VALUE}, replace(VALUE, defines=5, excepts=frozenset({("t", 0)}))),
        # The parts of an object read what the whole around them reads.
        (
            replace(NOTED, template={"a": "{% $n + 1 %}"}),
            {"m": VALUE},
            {
                "a": replace(
                    js("$n + 1", "n", WRITTEN),
                    reads=frozenset({("n", 1)}),
                    fails=frozenset({frozenset({("n", 1)})}),
                )
            },
        ),
    ],
)
def test_read_through(template, values, expected):
    assert read_through(template, values) == expected


@pytest.mark.parametrize(
    ("code", "name", "expected"),
    [
        ("$n + $n * $nn", "n", 2),
        ("$n.n + n", "n", 1),
        ("$n_2", "n", 0),
        ("1", "n", 0),
    ],
)
def test_spelled_in(code, name, expected):
    assert spelled_in(code, name) == expected


@pytest.mark.parametrize(
    ("code", "values", "alone", "expected"),
    [
        ("$x * 2", {"x": "$y + 1"}, {"x": "($y + 1)"}, "($y + 1) * 2"),
        # An array around a list is the list.
        ("[$x]", {"x": "[$y, 2]"}, {"x": "([$y, 2])"}, "[$y, 2]"),
        ("[$x]", {"x": "$y"}, {"x": "$y"}, "[$y]"),
        ("[$x]", {"x": '{"a": 1}'}, {"x": '({"a": 1})'}, '[({"a": 1})]'),
        # What builds an array or an object, by itself.
        ("$count($x)", {"x": "[1, 2]"}, {"x": "([1, 2])"}, "$count([1, 2])"),
        ("$keys($x)", {"x": '{"a": 1}'}, {"x": '({"a": 1})'}, '$keys({"a": 1})'),
        # One of several items, and what a step or a filter follows.
        ("[$x, 1]", {"x": "[1, 2]"}, {"x": "([1, 2])"}, "[([1, 2]), 1]"),
        ("$x[0]", {"x": "[1, 2]"}, {"x": "([1, 2])"}, "([1, 2])[0]"),
        ("$x.a", {"x": '{"a": 1}'}, {"x": '({"a": 1})'}, '({"a": 1}).a'),
        # Both at once, where each reads the other.
        ("$x - $y", {"x": "$y", "y": "$x"}, {"x": "$y", "y": "$x"}, "$y - $x"),
        # A text that spells the name is no read.
        ("$x & '$x'", {"x": "$y"}, {"x": "$y"}, "$y & '$x'"),
        ("$z", {"x": "$y"}, {"x": "$y"}, "$z"),
        # The parser cannot read it.
        ("$x + ", {"x": "$y"}, {"x": "$y"}, "$x + "),
    ],
)
def test_put_in_place(code, values, alone, expected):
    assert put_in_place(code, values, alone) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (ONE, N, True),
        (N, ONE, False),
        (N, M, False),
        # As they are written in a definition, not as code.
        (text("a", "'a' & ''"), N, True),
        (READING, N, False),
    ],
)
def test_shorter(first, second, expected):
    assert shorter(first, second) is expected


@pytest.mark.parametrize(
    ("value", "bindings", "expected"),
    [
        (
            js("$n * $n", "n", MULTIPLY, NUM),
            {"n": SUM},
            js("($n := $n + $m; $n * $n)", "n m", WRITTEN, NUM),
        ),
        (
            js("$a = $b", "a b", boolean=True, defined=True, total=True),
            {"a": N, "b": FAILING},
            js(
                "($a := $n; $b := $number($s); $a = $b)",
                "n number s",
                WRITTEN,
                boolean=True,
                defined=True,
            ),
        ),
    ],
)
def test_bound_in(value, bindings, expected):
    assert bound_in(value, bindings) == expected


@pytest.mark.parametrize(
    ("value", "reads", "expected"),
    [
        # ($n := $o.items; ) and $n at each read: 18 + 2 for each, against 8.
        (PATH, 2, False),
        (PATH, 3, False),
        (PATH, 4, True),
        # The parentheses around an operator count.
        (js("$m + 1", "m", ADD), 2, False),
        (js("$m + 1", "m", ADD), 3, True),
        (LONG, 2, True),
        (LONG, 1, False),
        # What the source writes out stays where it is read.
        (text("a long text of the source", "'a long text of the source'"), 9, False),
    ],
)
def test_bound_once(value, reads, expected):
    assert bound_once("n", value, reads) is expected


@pytest.mark.parametrize(
    ("leaf", "code", "values", "shape", "around", "expected"),
    [
        # What the values read, and what they fail for.
        (
            NOTED,
            "$m",
            [VALUE],
            None,
            None,
            replace(VALUE, defines=5, excepts=frozenset({("t", 0)}), fails=frozenset()),
        ),
        (
            NOTED,
            "$number($s)",
            [MAY_FAIL],
            None,
            None,
            replace(
                js("$number($s)", "number s", WRITTEN, NUM, defined=True),
                reads=frozenset({("s", 3)}),
                defines=5,
                excepts=frozenset({("t", 0)}),
                fails=frozenset({frozenset({("s", 3)})}),
            ),
        ),
        (
            MAY_FAIL,
            "$number($s) + $m",
            [VALUE],
            None,
            None,
            replace(
                js("$number($s) + $m", "number s m", WRITTEN, NUM, defined=True),
                reads=frozenset({("s", 3), ("m", 2)}),
                fails=frozenset({frozenset({("s", 3)})}),
            ),
        ),
        # One value that may be undefined makes the whole so, and it may fail.
        (N, "$o.a", [MISSING], None, None, js("$o.a", "o", type=NUM)),
        # Nothing is known of a template, but for what is around it.
        ("{% $n + 1 %}", "$m + 1", [M], None, None, js("$m + 1", "m", WRITTEN)),
        (
            "{% $n + $s %}",
            "$n + $number($s)",
            [MAY_FAIL],
            None,
            NOTED,
            replace(
                js("$n + $number($s)", "n number s", WRITTEN),
                reads=frozenset({("n", 1), ("s", 3)}),
                fails=frozenset({frozenset({("n", 1)}), frozenset({("s", 3)})}),
            ),
        ),
        # The object the field is written as.
        (
            js('{"a": $n}', "n", type=DICT, defined=True, total=True),
            '{"a": $m}',
            [M],
            {"a": "{% $m %}"},
            None,
            Expr(
                '{"a": $m}',
                {"a": "{% $m %}"},
                frozenset({"m"}),
                WRITTEN,
                DICT,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_composed(leaf, code, values, shape, around, expected):
    assert composed(leaf, code, values, shape, around) == expected


@pytest.mark.parametrize(
    ("leaf", "value", "expected"),
    [
        (NOTED, VALUE, replace(VALUE, defines=5, excepts=frozenset({("t", 0)}))),
        ("{% $n %}", VALUE, replace(VALUE, defines=None)),
        (NOTED, 3, 3),
        ("{% $n %}", [N], [N]),
    ],
)
def test_in_place_of(leaf, value, expected):
    assert in_place_of(leaf, value) == expected


@pytest.mark.parametrize(
    ("leaf", "expected"),
    [
        (N, N),
        ("{% $n + 1 %}", js("$n + 1")),
        ("a", A),
        (3, Expr("3", 3, type=NUM, defined=True, total=True)),
        ({"a": "{% $n %}", "b": 1}, js('{"a": $n, "b": 1}')),
    ],
)
def test_as_expr(leaf, expected):
    assert as_expr(leaf) == expected


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{% $n + 1 %}", "$n + 1"),
        (N, "$n"),
        (
            {"a b": [N, 1, None], "c": {"d": True}},
            '{"a b": [$n, 1, null], "c": {"d": true}}',
        ),
        ("it's", '"it\'s"'),
        ({}, "{}"),
        ([], "[]"),
    ],
)
def test_template_code(template, expected):
    assert template_code(template) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$n", "$n"),
        ("$o.a.b", "$o.a.b"),
        ("$sum($xs)", "$sum($xs)"),
        ("'a'", "'a'"),
        ("1", "1"),
        ("true", "true"),
        ("($a := 1; $a)", "($a := 1; $a)"),
        ("-1", "(-1)"),
        ("$n + 1", "($n + 1)"),
        ("$n ? 1 : 2", "($n ? 1 : 2)"),
        ("[1]", "([1])"),
        ("$xs[0]", "($xs[0])"),
        ("$n +", "($n +)"),
    ],
)
def test_grouped(code, expected):
    assert grouped(code) == expected


@pytest.mark.parametrize(
    ("first", "second", "first_follows", "expected"),
    [
        ("{% $x > 1 %}", "{% $y = 1 %}", False, js("$x > 1 and $y = 1", "x y", 0)),
        # What binds looser than `and`.
        (
            "{% $x or $y %}",
            "{% $y ? $x : $n %}",
            False,
            js("($x or $y) and ($y ? $x : $n)", "x y n", 0),
        ),
        # Written as true or false: the first decides, the second is written.
        (False, "{% $x %}", False, False),
        (True, "{% $x %}", False, "{% $x %}"),
        (NO, X, True, False),
        (YES, X, True, X),
        ("{% $x > 1 %}", True, False, js("$x > 1 and true", "x", 0)),
        ("{% $x > 1 %}", NO, False, js("$x > 1 and false", "x", 0)),
        # The stronger of two bounds of a path, where the first also follows.
        ("{% $x > 1 %}", "{% $x > 3 %}", False, js("$x > 1 and $x > 3", "x", 0)),
        ("{% $x > 1 %}", "{% $x > 3 %}", True, js("$x > 3", "x", 0)),
        ("{% $x < 1 %}", "{% $x < 3 %}", True, js("$x < 1", "x", 0)),
        ("{% $x > 1 %}", "{% $x < 3 %}", True, js("$x > 1 and $x < 3", "x", 0)),
        ("{% $x > 1 %}", "{% $y > 3 %}", True, js("$x > 1 and $y > 3", "x y", 0)),
        # What each reads and fails for.
        (
            NOTED,
            MAY_FAIL,
            False,
            replace(
                js("$n and $number($s)", "n number s", 0),
                reads=frozenset({("n", 1), ("s", 3)}),
                fails=frozenset({frozenset({("n", 1)}), frozenset({("s", 3)})}),
            ),
        ),
    ],
)
def test_both(first, second, first_follows, expected):
    assert both(first, second, first_follows=first_follows) == expected


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        (N, N),
        (1, ONE),
        (None, NONE),
        (True, YES),
        ("a", A),
        ([1], replace(ONES, type=NUMS)),
        (
            {"a": [1]},
            Expr(
                "{'a': [1]}",
                {"a": [1]},
                type=Type(frozenset({OBJECT}), values=NUMS, fields=(("a", NUMS),)),
                defined=True,
                total=True,
            ),
        ),
        # JSON has no sets: the text of it.
        (frozenset[str](), text("frozenset()", "'frozenset()'")),
    ],
)
def test_written_value(template, expected):
    assert written_value(template) == expected


@pytest.mark.parametrize(
    ("mine", "theirs", "expected"),
    [
        (NOTED, VALUE, replace(NOTED, reads=frozenset({("n", 1), ("m", 2)}))),
        (
            {"a": [NOTED, 1], "b": NOTED},
            {"a": [VALUE, 1]},
            {
                "a": [replace(NOTED, reads=frozenset({("n", 1), ("m", 2)})), 1],
                "b": NOTED,
            },
        ),
        (
            [NOTED],
            [VALUE, VALUE],
            [replace(NOTED, reads=frozenset({("n", 1), ("m", 2)}))],
        ),
        (
            [NOTED, NOTED],
            [VALUE],
            [replace(NOTED, reads=frozenset({("n", 1), ("m", 2)})), NOTED],
        ),
        (NOTED, "{% $n %}", NOTED),
        ({"a": NOTED}, [VALUE], {"a": NOTED}),
        ("x", "x", "x"),
    ],
)
def test_both_reads(mine, theirs, expected):
    assert both_reads(mine, theirs) == expected


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{% 0 + 1 %}", ONE),
        ("{% 1 - 2 %}", MINUS),
        ("{% -1 * -2 %}", TWO),
        (replace(js("0 + 1"), defines=5), replace(ONE, defines=5)),
        # Neither whole, nor of two, nor an expression.
        ("{% 1.5 + 1 %}", "{% 1.5 + 1 %}"),
        ("{% 1 + 1 + 1 %}", "{% 1 + 1 + 1 %}"),
        ("{% $n + 1 %}", "{% $n + 1 %}"),
        ("{% 1 / 1 %}", "{% 1 / 1 %}"),
        ("1 + 1", "1 + 1"),
        (2, 2),
    ],
)
def test_written_sum(template, expected):
    assert written_sum(template) == expected


@pytest.mark.parametrize(
    ("values", "reads", "expected"),
    [
        ({"n": LONG, "m": LONG}, {"n": 2, "m": 1}, ["n"]),
        ({"n": LONG}, {}, []),
        # Neither, where one would read the name of the other.
        ({"n": LONG, "s": LONG}, {"n": 2, "s": 2}, []),
        ({"s": LONG}, {"s": 2}, ["s"]),
        ({"s": LONG, "m": js("$s", "s")}, {"s": 2, "m": 1}, []),
        ({"s": LONG, "m": js("$s", "s")}, {"s": 2}, ["s"]),
        ({}, {}, []),
    ],
)
def test_bound_first(values, reads, expected):
    assert bound_first(values, reads) == expected
