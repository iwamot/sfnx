"""The JSONata written for each kind of expression, and what is known of the
value it gives. The syntax is that of the JSONata documentation, and what a
state's fields hold that of the Amazon States Language."""

from dataclasses import replace

import pytest

from sfnx.expressions_logic import (
    ADD,
    AND,
    ATOM,
    COMPARE,
    CONDITIONAL,
    MULTIPLY,
    UNARY,
    WRITTEN,
    Expr,
    array,
    binary,
    block,
    call,
    code_of,
    conditional,
    element,
    entry,
    expression,
    field,
    fold,
    folded_call,
    grouped,
    index,
    joined_text,
    json_number,
    kept,
    literal,
    makes_placeholder,
    merged,
    negate,
    obj,
    operand,
    spelling,
    spellings,
    string,
    template_of,
    uses,
    variable,
    written,
    written_scalar,
)
from sfnx.jsontypes_logic import (
    ARRAY,
    CONTEXT,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    of,
)
from sfnx.syntax_logic import Sensitivity
from tests.tables import (
    BOOL,
    BY_HAND,
    EITHER,
    EMPTY,
    FAILING,
    HALF,
    LIST,
    MINUS,
    MISSING,
    NO,
    NONE,
    NUM,
    ONE,
    ONES,
    PICKED,
    READING,
    SUM,
    TEXT,
    TWO,
    YES,
    A,
    B,
    L,
    M,
    N,
    S,
    T,
    X,
    js,
    text,
)


# $random and $uuid give another value at each call, $now and $millis one for
# each evaluation, and nobody knows what $eval reads.
@pytest.mark.parametrize(
    ("value", "sensitivity", "volatile"),
    [
        (js("$x"), Sensitivity(False, False, False), False),
        (js("'$random()'"), Sensitivity(False, False, False), False),
        (js("$random()"), Sensitivity(True, False, False), True),
        (js("$map($l, $uuid)"), Sensitivity(True, False, False), True),
        (js("[$now(), 1]"), Sensitivity(False, True, False), True),
        (js("$millis() & $uuid()"), Sensitivity(True, True, False), True),
        (js("$eval('1')"), Sensitivity(False, False, True), True),
        # What the parser cannot read may do anything.
        (js("$x +"), Sensitivity(False, False, True), True),
        # What else is known of the value says nothing of that.
        (
            js("$random()", defined=True, total=True),
            Sensitivity(True, False, False),
            True,
        ),
    ],
)
def test_sensitivity_and_volatile(value, sensitivity, volatile):
    assert (value.sensitivity, value.volatile) == (sensitivity, volatile)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (
            "$x",
            Expr("$x", "{% $x %}"),
        ),
        ("'{% %}'", Expr("'{% %}'", "{% '{% %}' %}")),
    ],
)
def test_expression(code, expected):
    assert expression(code) == expected


# Step Functions takes no variable that starts with _, and one named states or
# as a JSONata function hides that from every later state.
@pytest.mark.parametrize(
    ("identifiers", "expected"),
    [
        (frozenset(), {}),
        (frozenset({"x", "count_val", "a_"}), {}),
        (frozenset({"_x"}), {"_x": "x"}),
        (frozenset({"__x"}), {"__x": "x"}),
        (frozenset({"_"}), {"_": "value"}),
        (frozenset({"_1"}), {"_1": "value_1"}),
        (frozenset({"states"}), {"states": "states_val"}),
        (frozenset({"count"}), {"count": "count_val"}),
        (frozenset({"_count"}), {"_count": "count_val"}),
        # A name already taken is numbered, by the module or by another name.
        (frozenset({"_x", "x"}), {"_x": "x_2"}),
        (frozenset({"_x", "x", "x_2"}), {"_x": "x_3"}),
        (frozenset({"_", "__"}), {"_": "value", "__": "value_2"}),
        (
            frozenset({"count", "_count", "count_val"}),
            {"_count": "count_val_2", "count": "count_val_3"},
        ),
    ],
)
def test_spellings(identifiers, expected):
    assert spellings(identifiers) == expected


@pytest.mark.parametrize(
    ("name", "spelled", "expected"),
    [("count", {"count": "count_val"}, "count_val"), ("x", {"_x": "x_2"}, "x")],
)
def test_spelling(name, spelled, expected):
    assert spelling(name, spelled) == expected


@pytest.mark.parametrize(
    ("name", "spelled", "type", "expected"),
    [
        ("x", {}, None, js("$x", "x", defined=True, total=True)),
        (
            "_x",
            {"_x": "x"},
            NUM,
            js("$x", "_x", type=NUM, defined=True, total=True),
        ),
    ],
)
def test_variable(name, spelled, type, expected):
    assert variable(name, spelled, type) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, True),
        (-1.5, True),
        (1.7976931348623157e308, True),
        (-1.7976931348623157e308, True),
        # An integer of Python has no largest one.
        (10**308, True),
        (10**309, False),
        (-(10**309), False),
        (float("inf"), False),
        (float("-inf"), False),
        (float("nan"), False),
    ],
)
def test_json_number(value, expected):
    assert json_number(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a", A),
        ("", text("", "''")),
        ("it's", text("it's", '"it\'s"')),
        # Text of a deployment, of JSONata and of a comment is text.
        ("${A}", text("${A}", "'${A}'")),
        ("$n", text("$n", "'$n'")),
        ("/*", text("/*", "'/*'")),
        ("a {% b %} c", text("a {% b %} c", "'a {% b %} c'")),
        # Step Functions evaluates a string that opens and closes as a
        # template, and refuses one that does only one of them.
        ("{% 1 %}", js("'{% 1 %}'", type=TEXT, defined=True, total=True)),
        ("{% 1", js("'{% 1'", type=TEXT, defined=True, total=True)),
        ("1 %}", js("'1 %}'", type=TEXT, defined=True, total=True)),
        (True, YES),
        (False, NO),
        (None, NONE),
        (0, Expr("0", 0, type=NUM, defined=True, total=True)),
        (1, ONE),
        (2.5, HALF),
        (-1, MINUS),
        (-0.5, Expr("-0.5", -0.5, frozenset(), UNARY, NUM, defined=True, total=True)),
        (1e300, Expr("1e+300", 1e300, type=NUM, defined=True, total=True)),
        # Step Functions gives these as text.
        (float("inf"), text("Infinity", "'Infinity'")),
        (float("-inf"), text("-Infinity", "'-Infinity'")),
        (float("nan"), text("NaN", "'NaN'")),
        (10**309, text("Infinity", "'Infinity'")),
    ],
)
def test_literal(value, expected):
    assert literal(value) == expected


# A JSONata string has the escapes of JSON, and none for a single quote.
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", "''"),
        ("a", "'a'"),
        ('say "x"', "'say \"x\"'"),
        ("it's", '"it\'s"'),
        ('it\'s "x"', '"it\'s \\"x\\""'),
        ("\n\t\\", "'\\n\\t\\\\'"),
        ('\\"', "'\\\\\"'"),
        ("\\u0041", "'\\\\u0041'"),
        ("\x01", "'\\u0001'"),
        ("é 😀", "'é 😀'"),
    ],
)
def test_string(value, expected):
    assert string(value) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([], frozenset()),
        ([ONE], frozenset()),
        ([N, SUM, S], frozenset({"n", "m", "s"})),
    ],
)
def test_uses(values, expected):
    assert uses(values) == expected


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        (
            [],
            Expr(
                "[]",
                [],
                type=Type(frozenset({ARRAY}), empty=True),
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        (
            [ONE, N],
            Expr(
                "[1, $n]",
                [1, "{% $n %}"],
                frozenset({"n"}),
                type=of(ARRAY, NUM),
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        # A list of a list keeps it as its one item.
        (
            [L],
            Expr(
                "[[$l]]",
                ["{% $l %}"],
                frozenset({"l"}),
                type=of(ARRAY, LIST),
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        (
            [N, A],
            Expr(
                "[$n, 'a']",
                ["{% $n %}", "a"],
                frozenset({"n"}),
                type=of(ARRAY, Type(frozenset({NUMBER, STRING}))),
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        # Nothing is known of the items where nothing is of one of them.
        (
            [N, js("$f($n)", "n", type=None), ONES],
            Expr(
                "[$n, $type($f($n)) = 'array' ? [[$f($n)]] : $f($n), [1]]",
                ["{% $n %}", "{% $f($n) %}", [1]],
                frozenset({"n"}),
                type=LIST,
                constructor=True,
            ),
        ),
        (
            [FAILING],
            Expr(
                "[$number($s)]",
                ["{% $number($s) %}"],
                frozenset({"s"}),
                type=of(ARRAY, NUM),
                constructor=True,
                defined=True,
            ),
        ),
    ],
)
def test_array(items, expected):
    assert array(items) == expected


# [$xs] holds the items of $xs, and [[$xs]] holds $xs.
@pytest.mark.parametrize(
    ("item", "expected"),
    [
        (ONE, "1"),
        (N, "$n"),
        (SUM, "$n + $m"),
        (ONES, "[1]"),
        (L, "[$l]"),
        (X, "$type($x) = 'array' ? [[$x]] : $x"),
        (js("$e", type=EITHER), "$type($e) = 'array' ? [[$e]] : $e"),
    ],
)
def test_element(item, expected):
    assert element(item) == expected


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        (
            [],
            Expr(
                "{}",
                {},
                type=Type(frozenset({OBJECT}), fields=()),
                defined=True,
                total=True,
            ),
        ),
        (
            [("k", N), ("it's", ONES)],
            Expr(
                "{'k': $n, \"it's\": [1]}",
                {"k": "{% $n %}", "it's": [1]},
                frozenset({"n"}),
                type=Type(
                    frozenset({OBJECT}),
                    values=Type(frozenset({NUMBER, ARRAY})),
                    fields=(("k", NUM), ("it's", LIST)),
                ),
                defined=True,
                total=True,
            ),
        ),
        (
            [("a", N), ("b", MISSING), ("c", FAILING)],
            Expr(
                "{'a': $n, 'b': $o.a, 'c': $number($s)}",
                {"a": "{% $n %}", "b": "{% $o.a %}", "c": "{% $number($s) %}"},
                frozenset({"n", "o", "s"}),
                type=Type(
                    frozenset({OBJECT}),
                    fields=(("a", NUM), ("b", None), ("c", NUM)),
                ),
            ),
        ),
    ],
)
def test_obj(entries, expected):
    assert obj(entries) == expected


@pytest.mark.parametrize(
    ("value", "precedence", "expected"),
    [
        (N, ATOM, "$n"),
        (SUM, AND, "$n + $m"),
        (SUM, ADD, "$n + $m"),
        (SUM, MULTIPLY, "($n + $m)"),
        (PICKED, ADD, "($t ? $n : $m)"),
        (BY_HAND, CONDITIONAL, "($x ? 1)"),
        (BY_HAND, WRITTEN, "$x ? 1"),
    ],
)
def test_operand(value, precedence, expected):
    assert operand(value, precedence) == expected


@pytest.mark.parametrize(
    ("function", "arguments", "type", "expected"),
    [
        (
            "sort",
            [L, FAILING],
            LIST,
            js("$sort($l, $number($s))", "l s", type=LIST),
        ),
        # $exists and $count give a value for what is undefined.
        (
            "exists",
            [MISSING],
            BOOL,
            js("$exists($o.a)", "o", ATOM, BOOL, False, False, True, True),
        ),
        (
            "count",
            [MISSING],
            NUM,
            js("$count($o.a)", "o", ATOM, NUM, False, False, True, True),
        ),
        (
            "exists",
            [FAILING],
            BOOL,
            js("$exists($number($s))", "s", ATOM, BOOL, defined=True),
        ),
        # What a function of undefined gives is undefined.
        ("type", [MISSING], TEXT, js("$type($o.a)", "o", ATOM, TEXT, total=True)),
        ("type", [X], TEXT, js("$type($x)", "x", ATOM, TEXT, defined=True, total=True)),
        ("sum", [L], NUM, js("$sum($l)", "l", ATOM, NUM, defined=True)),
        ("sum", [MISSING], NUM, js("$sum($o.a)", "o", ATOM, NUM)),
        # $substring of a number is undefined.
        ("substring", [S, ONE], TEXT, js("$substring($s, 1)", "s", ATOM, TEXT)),
        # What is joined to nothing is itself.
        (
            "append",
            [MISSING, L],
            LIST,
            js("$append($o.a, $l)", "o l", ATOM, LIST, defined=True, total=True),
        ),
        (
            "append",
            [MISSING, MISSING],
            LIST,
            js("$append($o.a, $o.a)", "o", ATOM, LIST, total=True),
        ),
        # Of no argument, of the ones that take none.
        ("random", [], NUM, js("$random()", "", ATOM, NUM, defined=True, total=True)),
        ("uuid", [], TEXT, js("$uuid()", "", ATOM, TEXT, defined=True, total=True)),
        ("now", [], TEXT, js("$now()", "", ATOM, TEXT, defined=True, total=True)),
        ("millis", [], NUM, js("$millis()", "", ATOM, NUM, defined=True, total=True)),
        ("now", [S], TEXT, js("$now($s)", "s", ATOM, TEXT)),
        # What is written in the source is worked out.
        ("count", [EMPTY], NUM, Expr("0", 0, type=NUM, defined=True, total=True)),
        ("count", [ONES], NUM, ONE),
        (
            "count",
            [READING],
            NUM,
            js("$count([$n])", "n", ATOM, NUM, defined=True, total=True),
        ),
        ("length", [text("日😀", "'日😀'")], NUM, TWO),
        ("length", [ONE], NUM, js("$length(1)", "", ATOM, NUM, defined=True)),
        ("length", [S], NUM, js("$length($s)", "s", ATOM, NUM, defined=True)),
        # The deployment writes another text for a placeholder.
        (
            "length",
            [text("${A}", "'${A}'")],
            NUM,
            js("$length('${A}')", "", ATOM, NUM, defined=True),
        ),
        ("not", [YES], BOOL, NO),
        ("not", [NO], BOOL, YES),
        ("not", [T], BOOL, js("$not($t)", "t", ATOM, BOOL, defined=True, total=True)),
        ("not", [ONE], BOOL, js("$not(1)", "", ATOM, BOOL, defined=True, total=True)),
        (
            "append",
            [ONES, Expr('["é", null]', ["é", None], constructor=True)],
            LIST,
            Expr(
                '[1, "é", null]',
                [1, "é", None],
                type=LIST,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        (
            "append",
            [ONES, READING],
            LIST,
            js("$append([1], [$n])", "n", ATOM, LIST, defined=True, total=True),
        ),
        (
            "append",
            [ONES, L],
            LIST,
            js("$append([1], $l)", "l", ATOM, LIST, defined=True, total=True),
        ),
    ],
)
def test_call(function, arguments, type, expected):
    assert call(function, arguments, type) == expected


@pytest.mark.parametrize(
    ("arguments", "boolean", "expected"),
    [([S], True, js("$contains($s)", "s", ATOM, BOOL, True, defined=True))],
)
def test_call_of_what_gives_a_boolean(arguments, boolean, expected):
    assert call("contains", arguments, BOOL, boolean) == expected


@pytest.mark.parametrize(
    ("leaf", "expected"),
    [
        (N, "{% $n %}"),
        (ONES, [1]),
        (NONE, None),
        ("a", "a"),
        ({"a": 1}, {"a": 1}),
        (None, None),
    ],
)
def test_template_of(leaf, expected):
    assert template_of(leaf) == expected


@pytest.mark.parametrize(
    ("leaf", "expected"),
    [
        (SUM, "$n + $m"),
        ("{% $n %}", "$n"),
        ("{%$n%}", "$n"),
        ("{%  %}", ""),
        (A, None),
        ("a {% $n %}", None),
        (1, None),
        (None, None),
        # With an expression inside, a value holds more than it.
        (READING, None),
        (["{% $n %}"], None),
        ({"a": "{% $n %}"}, None),
    ],
)
def test_code_of(leaf, expected):
    assert code_of(leaf) == expected


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        (1, True),
        (None, True),
        ("a", True),
        ([], True),
        ({}, True),
        ({"a": [1, {"b": "c"}]}, True),
        ("{% $n %}", False),
        ([1, "{% $n %}"], False),
        ({"a": [1, {"b": "{% $n %}"}]}, False),
        # A key is never an expression.
        ({"{% $n %}": 1}, True),
        (A, True),
        (N, False),
        ([1, A], True),
        ({"a": [N]}, False),
    ],
)
def test_written(template, expected):
    assert written(template) is expected


@pytest.mark.parametrize(
    ("left", "operator", "right", "precedence", "type", "expected"),
    [
        (N, "+", M, ADD, NUM, js("$n + $m", "n m", ADD, NUM, defined=True)),
        # JSONata reads operators that bind alike from the left.
        (SUM, "-", N, ADD, NUM, js("$n + $m - $n", "n m", ADD, NUM, defined=True)),
        (N, "-", SUM, ADD, NUM, js("$n - ($n + $m)", "n m", ADD, NUM, defined=True)),
        (
            SUM,
            "*",
            N,
            MULTIPLY,
            NUM,
            js("($n + $m) * $n", "n m", MULTIPLY, NUM, defined=True),
        ),
        (N, "*", MINUS, MULTIPLY, NUM, js("$n * -1", "n", MULTIPLY, NUM, defined=True)),
        # A comparison of a comparison has both in parentheses.
        (
            js("$n < 1", "n", COMPARE, BOOL, True),
            "=",
            js("$m < 1", "m", COMPARE, BOOL, True),
            COMPARE,
            BOOL,
            js("($n < 1) = ($m < 1)", "n m", COMPARE, BOOL),
        ),
        (
            SUM,
            "<",
            N,
            COMPARE,
            BOOL,
            js("$n + $m < $n", "n m", COMPARE, BOOL, defined=True),
        ),
        # Equality and & fail for no value, and an order does for some.
        (
            N,
            "=",
            S,
            COMPARE,
            BOOL,
            js("$n = $s", "n s", COMPARE, BOOL, False, False, True, True),
        ),
        (
            N,
            "=",
            MISSING,
            COMPARE,
            BOOL,
            js("$n = $o.a", "n o", COMPARE, BOOL, total=True),
        ),
        (
            N,
            "=",
            FAILING,
            COMPARE,
            BOOL,
            js("$n = $number($s)", "n s", COMPARE, BOOL, defined=True),
        ),
        (
            S,
            "&",
            A,
            ADD,
            TEXT,
            js("$s & 'a'", "s", ADD, TEXT, False, False, True, True),
        ),
        # What is written in the source is worked out.
        (ONE, "+", ONE, ADD, NUM, TWO),
        (
            js("$s & 'a'", "s", ADD, TEXT, False, False, True, True),
            "&",
            B,
            ADD,
            TEXT,
            js("$s & 'ab'", "s", ADD, TEXT, False, False, True, True),
        ),
    ],
)
def test_binary(left, operator, right, precedence, type, expected):
    assert binary(left, operator, right, precedence, type) == expected


@pytest.mark.parametrize(
    ("left", "operator", "right", "boolean", "expected"),
    [(N, "<", M, True, js("$n < $m", "n m", COMPARE, BOOL, True, defined=True))],
)
def test_binary_of_what_gives_a_boolean(left, operator, right, boolean, expected):
    assert binary(left, operator, right, COMPARE, BOOL, boolean) == expected


@pytest.mark.parametrize(
    ("left", "operator", "right", "expected"),
    [
        (ONE, "+", TWO, Expr("3", 3, type=NUM, defined=True, total=True)),
        (ONE, "-", TWO, MINUS),
        (
            TWO,
            "*",
            MINUS,
            Expr("-2", -2, frozenset(), UNARY, NUM, defined=True, total=True),
        ),
        (ONE, "=", ONE, YES),
        (ONE, "=", TWO, NO),
        (ONE, "!=", TWO, YES),
        (ONE, "<", TWO, YES),
        (ONE, "<", ONE, NO),
        (ONE, "<=", ONE, YES),
        (TWO, "<=", ONE, NO),
        (TWO, ">", ONE, YES),
        (ONE, ">", ONE, NO),
        (ONE, ">=", ONE, YES),
        (ONE, ">=", TWO, NO),
        # The quotient and the remainder are left to JSONata.
        (TWO, "/", ONE, None),
        (TWO, "%", ONE, None),
        # A double holds every integer up to 2**53.
        (
            literal(2**53 - 1),
            "+",
            ONE,
            Expr("9007199254740992", 2**53, type=NUM, defined=True, total=True),
        ),
        (literal(2**53), "+", ONE, None),
        (literal(-(2**53)), "-", ONE, None),
        (literal(2**53 + 1), "-", ONE, None),
        (ONE, "=", literal(2**53 + 1), None),
        (A, "&", B, text("ab", "'ab'")),
        (A, "&", text("", "''"), A),
        (A, "=", A, YES),
        (A, "=", B, NO),
        (A, "!=", B, YES),
        (A, "!=", A, NO),
        # JSONata orders strings in another way than Python.
        (A, "<", B, None),
        # A placeholder stands for another text, which may be equal.
        (text("${A}", "'${A}'"), "=", A, None),
        (A, "!=", text("${A}", "'${A}'"), None),
        (text("${A}", "'${A}'"), "&", A, text("${A}a", "'${A}a'")),
        (text("$", "'$'"), "&", text("{A}", "'{A}'"), None),
        (text("$", "'$'"), "=", text("{A}", "'{A}'"), None),
        # Joined, they would be a template.
        (
            text("{", "'{'"),
            "&",
            text("% 1", "'% 1'"),
            js("'{% 1'", type=TEXT, defined=True, total=True),
        ),
        # Another type than an integer or a string, or not written out.
        (HALF, "+", ONE, None),
        (ONE, "+", YES, None),
        (NONE, "=", NONE, None),
        (A, "=", ONE, None),
        (N, "+", ONE, None),
        (ONE, "+", N, None),
    ],
)
def test_fold(left, operator, right, expected):
    assert fold(left, operator, right) == expected


@pytest.mark.parametrize(
    ("left", "operator", "right", "expected"),
    [
        (js("$s & 'a'"), "&", B, "$s & 'ab'"),
        (js("$s & 'a'"), "&", text("it's", '"it\'s"'), '$s & "ait\'s"'),
        (js("$s & $n & ''"), "&", B, "$s & $n & 'b'"),
        (js("$s & 'a'"), "&", text("${A}", "'${A}'"), "$s & 'a${A}'"),
        # A placeholder neither text holds.
        (js("$s & 'a$'"), "&", text("{A}", "'{A}'"), None),
        (S, "&", B, None),
        (A, "&", B, None),
        (js("$s & $n"), "&", B, None),
        (js("$s & 1"), "&", B, None),
        (js("($s & 'a')"), "&", B, None),
        (js("$n + 'a'"), "&", B, None),
        # Not spelled as string() spells it.
        (js('$s & "a"'), "&", B, None),
        (js("$s & 'a'"), "=", B, None),
        (js("$s & 'a'"), "&", ONE, None),
        (js("$s & 'a'"), "&", S, None),
        (js("$s & ("), "&", B, None),
    ],
)
def test_joined_text(left, operator, right, expected):
    assert joined_text(left, operator, right) == expected


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("$", "{A}", True),
        ("x$$", "{", True),
        ("$", "A}", False),
        ("$ ", "{A}", False),
        ("${", "A}", False),
        ("", "${A}", False),
        ("", "", False),
    ],
)
def test_makes_placeholder(a, b, expected):
    assert makes_placeholder(a, b) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (ONE, 1),
        (MINUS, -1),
        (A, "a"),
        (text("", "''"), ""),
        (YES, None),
        (HALF, None),
        (NONE, None),
        (ONES, None),
        (N, None),
        (js("'{% 1'"), None),
    ],
)
def test_written_scalar(value, expected):
    assert written_scalar(value) == expected


@pytest.mark.parametrize(
    ("test", "then", "otherwise", "expected"),
    [
        (
            T,
            N,
            M,
            js("$t ? $n : $m", "t n m", CONDITIONAL, NUM, defined=True, total=True),
        ),
        (
            T,
            YES,
            NO,
            js("$t ? true : false", "t", CONDITIONAL, NUM, True, False, True, True),
        ),
        (
            T,
            YES,
            X,
            js("$t ? true : $x", "t x", CONDITIONAL, NUM, False, False, True, True),
        ),
        # A conditional as the test is in parentheses.
        (
            PICKED,
            N,
            M,
            js(
                "($t ? $n : $m) ? $n : $m",
                "t n m",
                CONDITIONAL,
                NUM,
                False,
                False,
                True,
                True,
            ),
        ),
        (T, MISSING, N, js("$t ? $o.a : $n", "t o n", CONDITIONAL, NUM, total=True)),
        (T, N, MISSING, js("$t ? $n : $o.a", "t o n", CONDITIONAL, NUM, total=True)),
        # A test of nothing takes the other branch.
        (
            MISSING,
            N,
            M,
            js("$o.a ? $n : $m", "o n m", CONDITIONAL, NUM, defined=True, total=True),
        ),
        (
            FAILING,
            N,
            M,
            js("$number($s) ? $n : $m", "s n m", CONDITIONAL, NUM, defined=True),
        ),
        (
            T,
            FAILING,
            N,
            js("$t ? $number($s) : $n", "t s n", CONDITIONAL, NUM, defined=True),
        ),
        (
            T,
            N,
            FAILING,
            js("$t ? $n : $number($s)", "t s n", CONDITIONAL, NUM, defined=True),
        ),
    ],
)
def test_conditional(test, then, otherwise, expected):
    assert conditional(test, then, otherwise, NUM) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (N, N),
        (SUM, SUM),
        (BY_HAND, js("($x ? 1)", "x")),
        (
            js("$t ? true : false", "t", CONDITIONAL, BOOL, True),
            js("($t ? true : false)", "t", ATOM, BOOL, True),
        ),
    ],
)
def test_grouped(value, expected):
    assert grouped(value) == expected


@pytest.mark.parametrize(
    ("test", "value", "expected"),
    [
        (T, N, js("$t ? $n", "t n", CONDITIONAL, NUM)),
        (PICKED, S, js("($t ? $n : $m) ? $s", "t n m s", CONDITIONAL, TEXT)),
    ],
)
def test_kept(test, value, expected):
    assert kept(test, value) == expected


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        (S, N, js("{$s: $n}", "s n", type=of(OBJECT, values=NUM))),
        (A, X, js("{'a': $x}", "x", type=of(OBJECT))),
        (
            PICKED,
            PICKED,
            js("{($t ? $n : $m): $t ? $n : $m}", "t n m", type=of(OBJECT, values=NUM)),
        ),
    ],
)
def test_entry(key, value, expected):
    assert entry(key, value) == expected


@pytest.mark.parametrize(
    ("objects", "values", "expected"),
    [
        (
            js("$map($l, $f)", "l"),
            NUM,
            js("$merge([$map($l, $f)])", "l", type=of(OBJECT, values=NUM)),
        )
    ],
)
def test_merged(objects, values, expected):
    assert merged(objects, values) == expected


@pytest.mark.parametrize(
    ("bindings", "body", "expected"),
    [
        ([], N, N),
        (
            [("v", N)],
            js("$v < 1", "", COMPARE, BOOL, True, False, True, True),
            js("($v := $n; $v < 1)", "n", ATOM, BOOL, True, False, True, True),
        ),
        # A later value may read an earlier one.
        (
            [("v", SUM), ("w", js("$v", total=True))],
            js("$v & $w", "", ADD, TEXT, total=True),
            js("($v := ($n + $m); $w := $v; $v & $w)", "n m", ATOM, TEXT),
        ),
        (
            [("v", MISSING)],
            js("$v", total=True),
            js("($v := $o.a; $v)", "o", total=True),
        ),
        (
            [("v", FAILING)],
            js("1", "", ATOM, NUM, False, False, True, True),
            js("($v := $number($s); 1)", "s", ATOM, NUM, defined=True),
        ),
    ],
)
def test_block(bindings, body, expected):
    assert block(bindings, body) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (ONE, MINUS),
        (MINUS, ONE),
        (Expr("0", 0), Expr("0", 0, type=NUM, defined=True, total=True)),
        (HALF, js("-2.5", "", UNARY, NUM)),
        (N, js("-$n", "n", UNARY, NUM)),
        (SUM, js("-($n + $m)", "n m", UNARY, NUM)),
        # -- is no operator of JSONata.
        (js("-$n", "n", UNARY, NUM), js("-(-$n)", "n", UNARY, NUM)),
        (literal(2**53 + 1), js("-9007199254740993", "", UNARY, NUM)),
        (A, js("-'a'", "", UNARY, NUM)),
    ],
)
def test_negate(value, expected):
    assert negate(value) == expected


@pytest.mark.parametrize(
    ("value", "key", "expected"),
    [
        (X, "a", js("$x.a", "x", total=True)),
        (X, "a_1", js("$x.a_1", "x", total=True)),
        (FAILING, "a", js("$number($s).a", "s")),
        # Any other name is in backquotes, as are the literals; and, or and in
        # are names after a dot.
        (X, "a b", js("$x.`a b`", "x", total=True)),
        (X, "1", js("$x.`1`", "x", total=True)),
        (X, "é", js("$x.`é`", "x", total=True)),
        (X, "", js("$x.``", "x", total=True)),
        (X, "it's", js("$x.`it's`", "x", total=True)),
        (X, "true", js("$x.`true`", "x", total=True)),
        (X, "false", js("$x.`false`", "x", total=True)),
        (X, "null", js("$x.`null`", "x", total=True)),
        (X, "and", js("$x.and", "x", total=True)),
        # A backquote has no escape.
        (X, "a`b", js("$lookup($x, 'a`b')", "x")),
        (PICKED, "a", js("($t ? $n : $m).a", "t n m", total=True)),
        (
            js("$o", "o", type=of(OBJECT, values=NUM)),
            "a",
            js("$o.a", "o", type=NUM),
        ),
        (
            js("$o", "o", type=Type(frozenset({OBJECT}), fields=(("k", NUM),))),
            "k",
            js("$o.k", "o", type=NUM),
        ),
        (
            js("$o", "o", type=Type(frozenset({OBJECT}), fields=(("k", NUM),))),
            "a",
            js("$o.a", "o"),
        ),
        # Of the Context Object, what every execution has and every state reads
        # alike.
        (
            js("$states.context.Execution", type=CONTEXT.field("Execution")),
            "Id",
            js(
                "$states.context.Execution.Id", "", ATOM, TEXT, defined=True, total=True
            ),
        ),
        (
            js("$states.context.Execution"),
            "Input",
            js("$states.context.Execution.Input", defined=True, total=True),
        ),
        (
            js("$states.context.Execution"),
            "Name",
            js("$states.context.Execution.Name", defined=True, total=True),
        ),
        (
            js("$states.context.Execution"),
            "RoleArn",
            js("$states.context.Execution.RoleArn", defined=True, total=True),
        ),
        (
            js("$states.context.Execution"),
            "StartTime",
            js("$states.context.Execution.StartTime", defined=True, total=True),
        ),
        (
            js("$states.context.StateMachine"),
            "Id",
            js("$states.context.StateMachine.Id", defined=True, total=True),
        ),
        (
            js("$states.context.StateMachine"),
            "Name",
            js("$states.context.StateMachine.Name", defined=True, total=True),
        ),
        # An Express execution has no RedriveCount, and a State is each
        # state's own.
        (
            js("$states.context.Execution"),
            "RedriveCount",
            js("$states.context.Execution.RedriveCount"),
        ),
        (
            js("$states.context.State"),
            "Name",
            js("$states.context.State.Name"),
        ),
        (js("$Execution"), "Id", js("$Execution.Id")),
    ],
)
def test_field(value, key, expected):
    assert field(value, key) == expected


@pytest.mark.parametrize(
    ("value", "position", "expected"),
    [
        (X, ONE, js("$x[1]", "x")),
        (X, MINUS, js("$x[-1]", "x")),
        (X, SUM, js("$x[$n + $m]", "x n m")),
        (
            js("$v", "v", type=of(ARRAY, items=NUM)),
            N,
            js("$v[$n]", "v n", type=NUM),
        ),
        # A second position is of the item, not of the array.
        (js("$x[$n]", "x n"), ONE, js("($x[$n])[1]", "x n")),
        (PICKED, ONE, js("($t ? $n : $m)[1]", "t n m")),
        # The places of parallel() have a type each, from either end.
        (
            js("$p", type=Type(frozenset({ARRAY}), positions=(NUM, TEXT))),
            ONE,
            js("$p[1]", type=TEXT),
        ),
        (
            js("$p", type=Type(frozenset({ARRAY}), positions=(NUM, TEXT))),
            literal(-2),
            js("$p[-2]", type=NUM),
        ),
        (
            js("$p", type=Type(frozenset({ARRAY}), positions=(NUM, TEXT))),
            literal(-3),
            js("$p[-3]"),
        ),
        (
            js("$p", type=Type(frozenset({ARRAY}), positions=(NUM, TEXT))),
            TWO,
            js("$p[2]"),
        ),
        (
            js("$p", type=Type(frozenset({ARRAY}), positions=(NUM, TEXT))),
            YES,
            js("$p[true]"),
        ),
        (
            js("$p", type=Type(frozenset({ARRAY}), positions=(NUM, TEXT))),
            N,
            js("$p[$n]", "n"),
        ),
    ],
)
def test_index(value, position, expected):
    assert index(value, position) == expected


@pytest.mark.parametrize(
    ("function", "arguments", "type", "expected"),
    [
        ("count", [ONES], NUM, ONE),
        ("count", [READING], NUM, None),
        ("count", [ONES, ONES], NUM, None),
        ("length", [text("日😀", "'日😀'")], NUM, TWO),
        ("length", [text("${A}", "'${A}'")], NUM, None),
        ("not", [YES], BOOL, NO),
        ("not", [ONE], BOOL, None),
        ("append", [ONES, L], LIST, None),
        # A value in an Expr of its own, and one JSON has no text for.
        (
            "append",
            [ONES, replace(ONES, template=[literal(2)])],
            LIST,
            Expr(
                "[1, 2]",
                [1, literal(2)],
                type=LIST,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        ("append", [ONES, replace(ONES, template=[{1}])], LIST, None),
        (
            "append",
            [ONES, ONES],
            LIST,
            Expr(
                "[1, 1]",
                [1, 1],
                type=LIST,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        ("sum", [ONES], NUM, None),
        ("now", [], TEXT, None),
    ],
)
def test_folded_call(function, arguments, type, expected):
    assert folded_call(function, arguments, type) == expected
