"""What each function of sfnx.syntax says of code: of small codes, and of those
codes inside every form of JSONata that holds another, one in the other, where
what is said follows from what the form does with the code in it."""

import itertools
import json
import math
import operator
import re
from dataclasses import dataclass

import jsonata
import pytest
from jsonata.parser import Parser

from sfnx import syntax
from sfnx.syntax import (
    SYMBOLS,
    EvaluationCount,
    Place,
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
    evaluations,
    facts,
    filled_from_context,
    filling,
    filtered,
    lone_variable,
    looser_than_and,
    may_fill,
    mentions,
    most_reads,
    names_read,
    nodes,
    numeric_test,
    opposite_numeric_test,
    path_alone,
    per_item,
    propagation,
    readable,
    reads_context,
    reads_of,
    reads_own_context,
    reads_own_states,
    reads_state_name,
    reads_the_name,
    references,
    repeats,
    representable,
    sensitivity,
    shape,
    states_read,
    strictness,
    stronger_numeric_test,
    symbols_of,
    tree_of,
    unsupported_reference,
    within,
)


@dataclass(frozen=True)
class Form:
    """Code with a place for another, HERE, evaluated from least to most times
    each time the form is, with the variables the form itself reads and binds,
    and whether it gives the code in it an item to read."""

    code: str
    least: int = 1
    most: float = 1
    reads: frozenset[str] = frozenset()
    bound: frozenset[str] = frozenset()
    item: bool = False

    def around(self, code: str) -> str:
        return self.code.replace("HERE", code)


def of(*names: str) -> frozenset[str]:
    return frozenset(names)


FORMS = [
    Form("(HERE)"),
    Form("(HERE) + 1"),
    Form("'a' & (HERE)"),
    Form("-(HERE)"),
    Form("[HERE, 1]"),
    Form('{"k": HERE}'),
    Form("[(HERE), (HERE)]", 2, 2),
    Form("(HERE) ? 1 : 2"),
    Form("$c ? (HERE) : 1", 0, 1, of("c")),
    Form("$c ? (HERE)", 0, 1, of("c")),
    Form("$c ? (HERE) : [HERE, HERE]", 0, 2, of("c")),
    Form("(HERE) or $c", 1, 1, of("c")),
    Form("$c and (HERE)", 0, 1, of("c")),
    Form("$count(HERE)", 1, 1, of("count")),
    Form("($v := (HERE); $v & $v)", 1, 1, of(), of("v")),
    Form("(HERE).b"),
    Form("$map($r, function($i) { [$i, HERE] })", 0, math.inf, of("map", "r"), of("i")),
    Form("$r[(HERE) = 1]", 0, math.inf, of("r"), of(), True),
    Form("$r.(HERE)", 0, math.inf, of("r"), of(), True),
    Form("$r^(HERE)", 0, math.inf, of("r"), of(), True),
    Form("$r{$string(HERE): 1}", 0, math.inf, of("r", "string"), of(), True),
]
# A form that reads once, one that may not, one that reads twice, one that
# gives an item, and one in a function, around every form.
OUTER = [FORMS[1], FORMS[8], FORMS[6], FORMS[17], FORMS[16]]
NESTED = [*[(form,) for form in FORMS], *itertools.product(FORMS, OUTER)]
# What the parser cannot read.
BROKEN = ["$foo(", "$x +", "[$x", "$states.input(", "$random("]
BROKEN += ["$x /*", "$x /* c", "$x /* c *"]


def held(code: str, forms: tuple[Form, ...]) -> str:
    for form in forms:
        code = form.around(code)
    return code


# Codes, with how often each evaluation reads $x, at least and at most.
READING = {
    "$x": (1, 1),
    "$x.a": (1, 1),
    "$x[0]": (1, 1),
    "$y": (0, 0),
    "$xx": (0, 0),
    "'$x'": (0, 0),
    "$x ? $x : $x": (1, 2),
    "$y ? $x : 1": (0, 1),
    "($x := 1; $x + $x)": (0, 0),
    "($z := $x; $z + $z)": (1, 1),
    "$map($r, function($x) { $x })": (0, 0),
}


def times(one: float, other: float) -> float:
    return 0 if 0 in {one, other} else one * other


def test_what_code_may_read_is_bounded_by_the_forms_it_is_in():
    for (code, (_, most)), forms in itertools.product(READING.items(), NESTED):
        bound = float(most)
        for form in forms:
            bound = times(bound, form.most)
        assert most_reads(held(code, forms), "x") == bound, held(code, forms)
    assert all(most_reads(code, "x") == math.inf for code in BROKEN)


def test_code_always_reads_what_every_form_around_it_evaluates():
    for (code, (least, _)), forms in itertools.product(READING.items(), NESTED):
        found = always_read(held(code, forms))
        always = least > 0 and all(form.least for form in forms)
        assert ("x" in found) == always, held(code, forms)
    # A function called by its name is read, and so is what a path starts from.
    assert always_read("$f($a.b[$c = 1])") == {"f", "a"}
    assert not any(always_read(code) for code in BROKEN)


def test_an_evaluation_count_is_both_bounds():
    for (code, (least, most)), form in itertools.product(READING.items(), FORMS):
        low = 1 if least and form.least else 0
        high = times(most, form.most)
        expected = EvaluationCount(low, None if high == math.inf else int(high))
        assert evaluations(form.around(code), "x") == expected


def test_a_read_is_always_conditional_or_never():
    for (code, (least, _)), form in itertools.product(READING.items(), FORMS):
        found = strictness(form.around(code), "x")
        if least and form.least:
            assert found is Strictness.ALWAYS
        elif code in {"$x", "$x.a", "$x[0]", "$x ? $x : $x", "$y ? $x : 1"} or (
            code == "($z := $x; $z + $z)"
        ):
            assert found is Strictness.CONDITIONAL
        else:
            assert found is Strictness.NEVER


# Codes, with the variables they read.
NAMES = {
    "$a + $b": of("a", "b"),
    "$states.input": of("states"),
    "$ys[$ != 1]": of("ys"),
    "($x := $x + 1; $x * $y)": of("x", "y"),
    "($w := 1; $w)": of(),
    "($w := 1; $w)[$w]": of("w"),
    "function($k) { $k + $a }": of("a"),
    "$xs#$j[$j > $b].($j)": of("xs", "b"),
    "$xs@$e.($e + $f)": of("xs", "f"),
    # A binding anywhere but right in a block binds nothing for certain.
    "$f(($w := 1)) + $w": of("f", "w"),
    "'$n' & $m": of("m"),
    "1": of(),
}


def test_names_are_read_wherever_they_are():
    for (code, reads), forms in itertools.product(NAMES.items(), NESTED):
        expected = reads.union(*(form.reads for form in forms))
        assert names_read(held(code, forms)) == expected, held(code, forms)
    # What the parser cannot read reads every name it spells.
    assert names_read("$f($x") == {"f", "x"}


def test_facts_say_what_is_bound_and_what_a_string_spells():
    codes = {
        "($w := 1; $w + 1)": (of("w"), of()),
        "$xs@$e#$j.($e + $j)": (of("e", "j"), of()),
        "function($a, $b) { $a }": (of("a", "b"), of()),
        "$w": (of(), of()),
        "'$w := 1'": (of(), of("w")),
        '"a $n and $m"': (of(), of("n", "m")),
        '{"$k": 1}': (of(), of("k")),
        "$match($s, /a$n/)": (of(), of("n")),
        "'$1'": (of(), of()),
    }
    for (code, (bound, spelled)), forms in itertools.product(codes.items(), NESTED):
        found = facts(held(code, forms))
        assert found is not None
        assert found.bound == bound.union(*(form.bound for form in forms))
        assert found.spelled == spelled
    assert all(facts(code) is None for code in BROKEN)


def test_a_name_is_mentioned_where_it_is_read_bound_or_spelled():
    codes = {
        "$order.id": True,
        "($order := 1; 2)": True,
        "$uppercase('$order')": True,
        "function($order) { 1 }": True,
        "$orders.id": False,
        "order": False,
        "'order'": False,
    }
    for (code, found), forms in itertools.product(codes.items(), NESTED):
        assert mentions(held(code, forms), "order") == found
    assert all(mentions(code, "order") for code in BROKEN)


# Codes, with how they read $states: a part of the state's own, a part of the
# context that is not the same in every state, the State part, and the name.
STATES = {
    "$states.context.Execution.Input.a": (False, False, False, False),
    "$states.context.StateMachine.Id": (False, False, False, False),
    "$states.context.Map.Item.Index": (False, False, False, False),
    "$states.input.a": (True, False, False, False),
    "$states.result": (True, False, False, False),
    "$states.errorOutput": (True, False, False, False),
    "$states.context.Task.Token": (True, True, False, False),
    "$states.context.State.EnteredTime": (True, True, True, False),
    "$states.context.State.RetryCount": (True, True, True, False),
    "$states.context.State.Name": (True, True, True, True),
    "$states.context.State": (True, True, True, True),
    # Read whole, or another way, any part may be read.
    "$states.context": (True, True, True, True),
    "$states": (True, True, True, True),
    "$states[0]": (True, True, True, True),
    "$states[0].input": (True, True, True, True),
    "$states.context.(Execution)": (True, True, True, True),
    "$states.input(": (True, True, True, True),
    "'$states.input'": (False, False, False, False),
    "$x.states": (False, False, False, False),
}


@pytest.mark.parametrize(
    "function, part",
    [
        (reads_own_states, 0),
        (reads_own_context, 1),
        (reads_state_name, 2),
        (reads_the_name, 3),
    ],
)
def test_a_part_of_states_is_read_wherever_the_read_is(function, part):
    for code, parts in STATES.items():
        assert function(code) == parts[part], code
        for forms in NESTED if not code.endswith("(") else []:
            assert function(held(code, forms)) == parts[part], held(code, forms)


# Codes, with whether each evaluation may give another value, whether each
# expression may, and whether what they read is not known.
CHANGING = {
    "$a + 1": (False, False, False),
    "$random()": (True, False, False),
    "$random": (True, False, False),
    "$uuid() & $now()": (True, True, False),
    "$millis()": (False, True, False),
    "$eval('1')": (False, False, True),
    "'$random()'": (False, False, False),
    "($random := function() { 1 }; $random())": (False, False, False),
    "random": (False, False, False),
}


def test_what_moving_code_must_keep_is_what_its_calls_ask():
    for (code, expected), forms in itertools.product(CHANGING.items(), NESTED):
        found = sensitivity(held(code, forms))
        assert (
            found.evaluation_count,
            found.evaluation_instance,
            found.dependencies_unknown,
        ) == expected
        assert found.varies == any(expected)
    for code in BROKEN:
        found = sensitivity(code)
        assert found.dependencies_unknown
        assert found.evaluation_count == ("random" in code)


def test_code_changes_where_any_call_in_it_does():
    for (code, expected), forms in itertools.product(CHANGING.items(), NESTED):
        assert changes(held(code, forms)) == any(expected)
    assert all(map(changes, BROKEN))


def test_undefined_passes_through_arithmetic_alone():
    """Where it is said to, evaluating the code with $x undefined does give
    undefined."""
    arithmetic = ["HERE", "HERE + 1", "2 * HERE", "$a - HERE", "HERE % $a"]
    others = ["(HERE) & 'a'", "-(HERE)", "(HERE) = 1", "$type(HERE)", "[HERE]"]
    others += ["(HERE).k", "$c ? (HERE) : 1", "$exists(HERE)"]
    for one, other in itertools.product([*arithmetic, *others], repeat=2):
        for name in ["x", "y"]:
            code = other.replace("HERE", one.replace("HERE", f"${name}"))
            found = propagation(code, "x")
            if found is UndefinedPropagation.PROPAGATES:
                assert name == "x"
                bindings = {"a": 3, "c": True}
                assert jsonata.Jsonata(code).evaluate(None, bindings) is None
            if name == "x" and one in arithmetic[:1] and other in arithmetic:
                assert found is UndefinedPropagation.PROPAGATES
            if {one, other} & set(others):
                assert found is UndefinedPropagation.UNKNOWN
    assert propagation("$x +", "x") is UndefinedPropagation.UNKNOWN


def test_a_reference_without_an_item_is_rejected_where_no_form_gives_one():
    codes = {
        "foo": ("foo", None),
        "$": ("$", None),
        "$.foo": ("$", None),
        "foo[0]": ("foo", None),
        "$exists(foo)": ("foo", None),
        "function() { foo }": ("foo", None),
        # Rejected everywhere.
        "$$": ("$$", "$$"),
        "$x[$$.a = 1]": ("$$", "$$"),
        # These give the item themselves, or need none.
        "$x.foo": (None, None),
        "$x.(foo)": (None, None),
        "$x[foo]": (None, None),
        "$x[$ > 1]": (None, None),
        "$x{$string(a): foo}": (None, None),
        "$x^(a)": (None, None),
        "$string()": (None, None),
        "'$ foo'": (None, None),
        "$a + 1": (None, None),
    }
    for (code, (alone, given)), forms in itertools.product(codes.items(), NESTED):
        expected = given if any(form.item for form in forms) else alone
        assert unsupported_reference(held(code, forms)) == expected
    assert all(unsupported_reference(code) is None for code in BROKEN)


# Codes, with whether they may read the context where no form gives an item,
# and where one does.
CONTEXT = {
    "$string()": (True, False),
    "$exists($string())": (True, False),
    "$substring($s, 1)": (True, False),
    "$substring(1, 2)": (True, False),
    "$split('b', 2)": (True, False),
    "$fromMillis($n)": (True, False),
    # -$n is a number or undefined, and undefined as the width leaves the
    # first place to the context.
    "$pad($s, -$n)": (True, False),
    # Its arguments are not all written in the call.
    "$pad(?, -10)": (True, False),
    "$map($xs, $string)": (True, True),
    "($f := $string; $f())": (True, True),
    "$string($x)": (False, False),
    "$substring($s, 1, 2)": (False, False),
    "$split($v, '')": (False, False),
    "$pad($s, -10)": (False, False),
    "$s ~> $pad(-10)": (False, False),
    "$formatNumber($x, '0.00')": (False, False),
    "$fromMillis($millis() + 3600000)": (False, False),
    "$match($text, /a/)": (False, False),
    "$xs.$string()": (False, False),
    "$xs[$string() = 'a']": (False, False),
    "$a + 1": (False, False),
}


def test_the_context_is_read_where_an_argument_is_left_to_it():
    for (code, (alone, given)), forms in itertools.product(CONTEXT.items(), NESTED):
        expected = given if any(form.item for form in forms) else alone
        assert reads_context(held(code, forms)) == expected, held(code, forms)
    assert all(map(reads_context, BROKEN))


# Codes, with whether they are a path alone and whether they are one operand.
SHAPES = {
    "$x": (True, True),
    "$states": (True, True),
    "$a.b.c": (True, True),
    "$x[0]": (False, False),
    "$a.b[0]": (False, False),
    "$": (False, True),
    "$count($x)": (False, True),
    "($v := 1; $v)": (False, True),
    "($x or $y)": (False, True),
    "'s'": (False, True),
    "1.5": (False, True),
    "true": (False, True),
    "-1": (False, False),
    "[1, 2]": (False, False),
    '{"k": 1}': (False, False),
    "$a + 1": (False, False),
    "$a or $b": (False, False),
    "('(') + (')')": (False, False),
}
SPACES = ["{}", " {} ", "\n{}"]


def test_a_lone_variable_is_the_variable_and_nothing_more():
    for code, space in itertools.product([*SHAPES, "$入力", "$x1"], SPACES):
        alone = code in {"$x", "$states", "$入力", "$x1"}
        expected = code[1:] if alone else None
        assert (
            lone_variable(space.format(code) if "{" not in code else code) == expected
        )
    assert all(lone_variable(code) is None for code in BROKEN)


def test_a_path_alone_has_only_names():
    for code, (path, _) in SHAPES.items():
        assert path_alone(code) == path
    assert not any(map(path_alone, BROKEN))


def test_one_operand_needs_no_parentheses():
    for code, (_, operand) in SHAPES.items():
        assert atomic(code) == operand
    assert not any(map(atomic, BROKEN))


def test_code_looser_than_and_is_read_otherwise_without_parentheses():
    """The oracle is the parser: `code and $z` is an and of the whole code, or
    the and is inside it."""
    codes = [*SHAPES, "$a and $b", "$a ? 1 : 2", "$v := 1", "$a = 'or'", "$a & $b"]
    for code in codes:
        tree = jsonata.Jsonata(f"{code} and $z").ast
        assert looser_than_and(code) == (tree.type != "binary" or tree.value != "and")
    assert all(map(looser_than_and, BROKEN))


def test_what_is_built_is_an_array_or_an_object_with_nothing_after_it():
    insides = ["", "1", "$a", "1, [2]"]
    for inside, after in itertools.product(insides, ["", "[0]", " & ''", "{'a': 1}"]):
        assert builds(f"[{inside}]{after}") == (after == "")
    for value in ["1", "$a", "[1]"]:
        assert builds(f'{{"k": {value}}}')
        assert not builds(value.strip("[]"))
        assert not builds(f'$f({{"k": {value}}})')
    assert not any(map(builds, BROKEN))


def test_a_read_is_found_where_it_is_in_the_text():
    """Around it is a place that is an item, an operand or another; before and
    after it are texts that read nothing."""
    places = {
        "$m": Place.OPERAND,
        "$string($m)": Place.OPERAND,
        "$m & ''": Place.OPERAND,
        "[$m]": Place.ITEM,
        "[[$m]]": Place.ITEM,
        "[$m, 1]": Place.OTHER,
        "$m.a": Place.OTHER,
        "$m[0]": Place.OTHER,
        "[$m[0]]": Place.OTHER,
        "$m{'a': 1}": Place.OTHER,
        "$x.$m": Place.OTHER,
    }
    before = ["", "$mm & ", "'$m' & ", "/* $m */ ", "'é😀' & "]
    for (one, first), (other, second), start in itertools.product(
        places.items(), places.items(), before
    ):
        code = f"{start}({one}) = ({other})"
        found = reads_of(code, {"m"})
        assert found is not None
        assert [place for *_, place in found] == [first, second]
        for begin, end, name, place in found:
            assert name == "m"
            assert code[begin:end] == ("[$m]" if place is Place.ITEM else "$m")
        gaps = [found[0][0], found[1][0] - found[0][1]]
        assert gaps[0] >= len(start) and gaps[1] > 0
        assert reads_of(code, {"n"}) == []
    assert reads_of("$m & $n", {"m", "n"}) == [
        (0, 2, "m", Place.OPERAND),
        (5, 7, "n", Place.OPERAND),
    ]
    assert all(reads_of(code, {"x"}) is None for code in BROKEN)


def test_a_constant_is_what_python_computes():
    """Operations on numbers that both languages mean the same way, one in
    another."""
    atoms = ["0", "2", "-3", "1.5"]
    computes = {
        "+": operator.add,
        "-": operator.sub,
        "*": operator.mul,
        "=": operator.eq,
        "!=": operator.ne,
        "<": operator.lt,
        "<=": operator.le,
        ">": operator.gt,
        ">=": operator.ge,
    }
    numeric = list(computes)[:3]
    for a, first, b, second, c in itertools.product(
        atoms, numeric, atoms, computes, atoms
    ):
        code = f"({a} {first} {b}) {second} {c}"
        inner = computes[first](float(a), float(b))
        value = computes[second](inner, float(c))
        if isinstance(value, float) and not value.is_integer():
            # One that is not whole is left for JSONata to write.
            assert constant(code) == (False, None)
        else:
            assert constant(code) == (True, value), code
            assert type(constant(code)[1]) is not float
    for code, value in {
        "$count([1, 2])": 2,
        "{'a': [1, 2]}.a[1]": 2,
        "false ? 1 : 2": 2,
        "$append([1], [2])": [1, 2],
        "true and (1 = 2)": False,
    }.items():
        assert constant(code) == (True, value)
        # Each caller gets a value of its own.
        assert constant(code)[1] is not constant(code)[1] or not isinstance(value, list)


def test_code_that_reads_something_or_may_differ_is_no_constant():
    codes = ["$x + 1", "$states.input", "a", "$random()", "$string(1)", "'a' & 'b'"]
    codes += ["'a' < 'b'", "1 / 3", "9007199254740993 - 1", "'${Name}' = 'a'"]
    codes += ["{'a': 1}.b", "1 / 0"]
    for code, around in itertools.product(codes, ["HERE", "[HERE]", "(HERE)"]):
        if (code, around) != ("{'a': 1}.b", "[HERE]"):
            assert constant(around.replace("HERE", code)) == (False, None)
    assert all(constant(code) == (False, None) for code in BROKEN)


def test_a_character_is_constant_unless_it_is_written_as_a_surrogate_pair():
    """jsonata-python reads the escapes as two characters, where they are one in
    JSON, so what it computes with them is not what JSONata does."""
    pair, lone = r"\ud83d\ude00", [r"\ud83d", r"\ude00"]
    for around in ["'{}'", "'a{}b'", "['{}']", "{{'{}': 1}}", "('{}' = '😀')"]:
        for written in ["😀", "é", r"\u00e9", r"\ud7ff", r"\ue000"]:
            found, value = constant(around.format(written))
            assert found, written
            assert json.dumps(value, ensure_ascii=False).encode()
        for written in [pair, *lone]:
            assert constant(around.format(written)) == (False, None), written


def shape_of(code: str) -> object:
    tree = tree_of(code)
    assert tree is not None, code
    return shape(tree)


def test_a_comment_says_nothing_wherever_it_stands_and_the_code_ends():
    codes = ["1", "$x.k", "'a' & $b", "$count([1, 2])", "($v := 1; $v)", "/a/"]
    comments = ["/* c */", "/**/", "/* c */ /* d */", "/* / * \n */"]
    for code, comment, end in itertools.product(codes, comments, ["", " ", "\n"]):
        for commented in [f"{code} {comment}{end}", f"{comment} {code}{end}"]:
            assert shape_of(commented) == shape_of(code), commented
            assert constant(commented) == constant(code), commented


def test_code_that_is_broken_or_only_a_comment_has_no_tree():
    for code in [*BROKEN, "/* c */", "/*", "1 /", ""]:
        assert tree_of(code) is None, code


def test_code_has_one_shape_however_it_is_written():
    written = [
        ["$a + 1", "$a+1", " ($a + 1) ", "$a /* one */ + 1"],
        ["1 + $a", "(1)+$a"],
        ["$a.b", "($a).b", "$a.`b`"],
        ["$a.b[0]"],
        ["'a'", '"a"'],
        ["$f($a, 1)", "$f( $a,1 )"],
    ]
    for one, other in itertools.product(range(len(written)), repeat=2):
        for first, second in itertools.product(written[one], written[other]):
            same = shape_of(first) == shape_of(second)
            assert same == (one == other), (first, second)


# Paths a numeric test may be of, and what is no plain test of one.
PATHS = ["$x", "$x.a", "$x.`a and b`", "$入力.a"]
ORDERS = [">", ">=", "<", "<="]
BOUNDS = [-2, 0, 1.5, 3]
NOT_PLAIN = ["$x > (", "$x", "$x = 1", "1 > 0", "$x > $n", "$x > '1'", "$ > 1"]
NOT_PLAIN += ["$random() > 1", "($x := 1; $x) > 0", "$x[0] > 1", "$x.a[0] > 1"]
NOT_PLAIN += ['$x.a{"k":1} > 1', "$x.$sum(a) > 1", "$x[] > 1", "$x.a[] > 1"]
NOT_PLAIN += ["$x > 1[]", "$x > 9007199254740992", "$x > -9007199254740992"]


def holds(code: str, value: object) -> object:
    """What the test gives where the end of its path is a value, or an error."""
    data = {"x": value, "入力": value}
    if "." in code.split()[0]:
        data = {name: {"a": value, "a and b": value} for name in data}
    try:
        return jsonata.Jsonata(code).evaluate(None, data)
    except jsonata.JException as exc:
        return exc.error


VALUES = [-3, -2, -1, 0, 1, 1.5, 2, 3, 4, None, "1", True]


def test_the_opposite_of_a_numeric_test_fails_and_is_undefined_alike():
    for path, order, bound in itertools.product(PATHS, ORDERS, BOUNDS):
        code = f"{path} {order} {bound}"
        opposite = opposite_numeric_test(code)
        assert opposite is not None
        # The operands are written as they were.
        assert opposite.startswith(f"{path} ") and opposite.endswith(f" {bound}")
        for value in VALUES:
            one, other = holds(code, value), holds(opposite, value)
            assert other == (not one if isinstance(one, bool) else one)
    assert all(opposite_numeric_test(code) is None for code in NOT_PLAIN)


def test_the_stronger_of_two_tests_holds_only_where_both_do():
    tests = list(itertools.product(PATHS[:3], ORDERS, BOUNDS))
    for (path, order, bound), (other, second, limit) in itertools.product(
        tests, repeat=2
    ):
        one, two = f"{path} {order} {bound}", f"{other} {second} {limit}"
        stronger = stronger_numeric_test(one, two)
        if path != other or order[0] != second[0]:
            assert stronger is None
            continue
        assert stronger in {one, two}
        for value in [-3, -2, -1, 0, 1, 1.5, 2, 3, 4]:
            both = holds(one, value) and holds(two, value)
            assert holds(stronger, value) == both
    for code in NOT_PLAIN:
        assert stronger_numeric_test(code, "$x > 2") is None
        assert stronger_numeric_test("$x > 2", code) is None
        assert stronger_numeric_test(code, code) is None
    # A name in backquotes is the name.
    assert stronger_numeric_test("$x.a >= 2", "$x.`a` > 2") == "$x.`a` > 2"


def node_of(code: str) -> Parser.Symbol:
    tree = tree_of(code)
    assert tree is not None, code
    return tree


def test_readable_code_gives_what_the_code_does_without_its_comment():
    for code, comment in itertools.product(["1", "$x.k", "'a' & 'b'"], ["", "/* c */"]):
        found = jsonata.Jsonata(readable(code + comment))
        assert found.evaluate(None, {"x": {"k": 5}}) == {
            "1": 1,
            "$x.k": 5,
            "'a' & 'b'": "ab",
        }.get(code)


def test_arithmetic_carries_the_undefined_of_every_variable_in_it():
    """JSONata is the oracle: with $x alone undefined, what carries $x is
    undefined, and other arithmetic is not."""
    atoms = ["$x", "$y", "1"]
    for a, first, b, second, c in itertools.product(atoms, "+-*/%", atoms, "+*", atoms):
        for code in [f"{a} {first} {b} {second} {c}", a]:
            found = jsonata.Jsonata(code).evaluate(None, {"y": 3})
            assert carries(node_of(code), "x") == (found is None), code
    for code in ["$x & 'a'", "$x = 1", "[$x]", "$type($x)", "$x and true", "'$x'"]:
        assert not carries(node_of(code), "x")
        assert not carries(node_of(f"({code}) + 1"), "x")


def test_a_name_bound_around_code_is_not_read_eagerly():
    for (code, (least, _)), form in itertools.product(READING.items(), FORMS):
        tree = node_of(form.around(code))
        free_reads = syntax.eager(tree, of())
        assert ("x" in free_reads) == bool(least and form.least)
        for bound in [of("x"), of("y"), of("x", "c", "r")]:
            assert syntax.eager(tree, bound) == free_reads - bound


def test_a_plain_numeric_test_is_its_path_its_operator_and_its_bound():
    tests = list(itertools.product(PATHS, ORDERS, BOUNDS))
    found = {}
    for path, order, bound in tests:
        parts = numeric_test(f"{path} {order} {bound}")
        assert parts is not None
        assert parts[1:] == (order, bound)
        assert numeric_test(f" {path}{order}{bound} ") == parts
        found[path] = parts[0]
        assert parts[0] == found[path]
    assert len(set(found.values())) == len(PATHS)
    assert all(numeric_test(code) is None for code in NOT_PLAIN)


def test_what_is_read_for_each_item_is_in_a_filter_a_group_or_a_sort():
    per = {"$r[(HERE) = 1]", "$r^(HERE)", "$r{$string(HERE): 1}"}
    codes = [*[form.code for form in FORMS], "$r.b[HERE]", "$r[0][HERE]", "$r[HERE].b"]
    per |= set(codes[-3:])
    for code in codes:
        tree = node_of(code.replace("HERE", "$x"))
        inner = [part for node in nodes(tree) for part in per_item(node)]
        read = {node.value for part in inner for node in nodes(part)}
        assert ("x" in read) == (code in per), code


def test_a_variable_repeats_wherever_it_is_read_and_not_bound():
    for (code, (_, most)), forms in itertools.product(READING.items(), NESTED):
        tree = node_of(held(code, forms))
        assert repeats(tree, "x", of()) == (most > 0)
        assert not repeats(tree, "x", of("x"))
        assert repeats(tree, "x", of("other")) == (most > 0)


def test_a_constant_is_closed_in_every_form_that_reads_nothing():
    around = ["(HERE)", "[HERE, 1]", "{'k': HERE}", "HERE = 1", "-(HERE)"]
    around += ["true ? (HERE) : 1", "$count(HERE)", "[1, 2][HERE]", "{'k': 1}.k[HERE]"]
    constants = ["1", "'a'", "true", "null", "1 + 2 * 3", "[1, [2]]", "'a' = 'b'"]
    others = ["$x", "a", "$random()", "'a' & 'b'", "'${Name}'", "9007199254740992"]
    others += ["$x.a", "function($v) { $v }", "$string(1)"]
    for one, other in itertools.product(["HERE", *around], around):
        for code in [*constants, *others]:
            tree = node_of(other.replace("HERE", one.replace("HERE", code)))
            for strings in [True, False]:
                assert closed(tree, strings) == (code in constants), code
            # An order may compare strings, where any is written.
            ordered = node_of(other.replace("HERE", f"1 < ({code})"))
            assert not closed(ordered, True)
            assert closed(ordered, False) == (code in constants)


def test_a_value_is_representable_unless_a_number_in_it_is_not_exact():
    held_as = [
        lambda value: value,
        lambda value: [1, value],
        lambda value: {"k": value},
        lambda value: [{"a": [value]}, "b"],
    ]
    exact = [True, False, "", "a", 0, -7, 2.0, 2**53 - 1, 1 - 2**53, [], {}]
    inexact = [None, 1.5, 2**53, -(2**53), 2.0**53, math.inf, math.nan, len, {1: 2}]
    for one, other in itertools.product(held_as, repeat=2):
        assert all(representable(one(other(value))) for value in exact)
        assert not any(representable(one(other(value))) for value in inexact)


def test_states_are_read_by_the_names_the_code_writes_after_it():
    codes = {
        "$states.input.a": {("input", "a")},
        "$states.context.State.Name": {("context", "State", "Name")},
        "$states.input & $states.context.Task": {("input",), ("context", "Task")},
        # A path is read up to the first step that is no name.
        "$states": {()},
        "$states[0].input": {()},
        "$states.context.(Execution)": {("context",)},
        "'$states.input'": set(),
        "$x.states": set(),
    }
    for (code, read), forms in itertools.product(codes.items(), NESTED):
        assert states_read(held(code, forms)) == read, held(code, forms)
    for code in BROKEN:
        assert states_read(code) == ({()} if "$states" in code else set())


def test_only_the_whole_input_is_unsupported_where_an_item_is_given():
    codes = {
        "foo": ["foo"],
        "$": ["$"],
        "foo & bar": ["foo", "bar"],
        "foo.bar": ["foo"],
        "foo[bar]": ["foo"],
        "$x.foo": [],
        "$$": ["$$"],
        "$x[$$ = foo]": ["$$"],
        "$count([foo, $$, $])": ["foo", "$$", "$"],
    }
    for (code, found), form in itertools.product(codes.items(), FORMS):
        tree = node_of(form.around(code))
        times_written = form.code.count("HERE")
        whole = [name for name in found if name == "$$"]
        alone = whole if form.item else found
        assert list(references(tree, False)) == alone * times_written
        assert list(references(tree, True)) == whole * times_written


# The built-in functions whose documentation says that the first argument, left
# out, is the context: those of one argument, and calls of the others that
# leave it out, with one that writes it.
FILLED = {
    "string": ("", "$s"),
    "length": ("", "$s"),
    "trim": ("", "$s"),
    "uppercase": ("", "$s"),
    "lowercase": ("", "$s"),
    "number": ("", "'1'"),
    "floor": ("", "1"),
    "ceil": ("", "1"),
    "abs": ("", "1"),
    "sqrt": ("", "1"),
    "boolean": ("", "$s"),
    "not": ("", "$s"),
    "keys": ("", "{}"),
    "spread": ("", "{}"),
    "base64encode": ("", "$s"),
    "base64decode": ("", "$s"),
    "encodeUrl": ("", "$s"),
    "encodeUrlComponent": ("", "$s"),
    "decodeUrl": ("", "$s"),
    "decodeUrlComponent": ("", "$s"),
    "substring": ("1", "'a', 1, 2"),
    "substringBefore": ("'a'", "'a', 'b'"),
    "substringAfter": ("'a'", "'a', 'b'"),
    "contains": ("'a'", "'a', 'b'"),
    "split": ("'a'", "'a', 'b'"),
    "match": ("/a/", "'a', /b/"),
    "replace": ("'a', 'b'", "'a', 'b', 'c'"),
    "pad": ("1", "'a', 1"),
    "formatNumber": ("'0'", "1, '0'"),
    "formatInteger": ("'0'", "1, '0'"),
    "parseInteger": ("'0'", "'1', '0'"),
    "formatBase": ("", "1, 2"),
    "round": ("", "1, 2"),
    "power": ("2", "1, 2"),
    "lookup": ("'a'", "{}, 'a'"),
    "each": ("function($v) { $v }", "{}, function($v) { $v }"),
    "toMillis": ("", "'a', 'b'"),
    "fromMillis": ("", "1, 'a', 'b'"),
}
# The signatures of the functions whose first argument, left out, is the
# context, as JSONata registers them: what each argument may be, - after what the
# context fills, and ? after what may be left out.
SIGNATURES = {
    "string": "x-b?",
    "substring": "s-nn?",
    "substringBefore": "s-s",
    "substringAfter": "s-s",
    "lowercase": "s-",
    "uppercase": "s-",
    "length": "s-",
    "trim": "s-",
    "pad": "s-ns?",
    "match": "s-fn?",
    "contains": "s-(sf)",
    "replace": "s-(sf)(sf)n?",
    "split": "s-(sf)n?",
    "formatNumber": "n-so?",
    "formatBase": "n-n?",
    "formatInteger": "n-s",
    "parseInteger": "s-s",
    "number": "(nsb)-",
    "floor": "n-",
    "ceil": "n-",
    "round": "n-n?",
    "abs": "n-",
    "sqrt": "n-",
    "power": "n-n",
    "boolean": "x-",
    "not": "x-",
    "sift": "o-f?",
    "keys": "x-",
    "lookup": "x-s",
    "spread": "x-",
    "each": "o-f",
    "base64encode": "s-",
    "base64decode": "s-",
    "encodeUrlComponent": "s-",
    "encodeUrl": "s-",
    "decodeUrlComponent": "s-",
    "decodeUrl": "s-",
    "toMillis": "s-s?",
    "fromMillis": "n-s?s?",
    "clone": "(oa)-",
}


def symbols(arguments: str) -> tuple[str, ...]:
    """What each argument written out is, as may_fill takes it."""
    call = node_of(f"$f({arguments})")
    assert call.arguments is not None
    return tuple(symbols_of(argument) for argument in call.arguments)


def test_a_function_takes_the_context_where_its_signature_says():
    """A pattern takes the calls its signature does, an argument to a group,
    and finds nothing for the first where the call leaves it out."""
    found = filled_from_context()
    assert set(found) == set(SIGNATURES)
    for name, signature in SIGNATURES.items():
        places = re.findall(r"([a-z]|\([a-z]+\))([-?]?)", signature)
        kinds = [SYMBOLS if kind == "x" else kind.strip("()") for kind, _ in places]
        needed = sum(mark != "?" for _, mark in places)
        assert found[name].groups == len(places), name
        for size in range(needed, len(places) + 1):
            left = ("",) * (len(places) - size)
            for given in itertools.product(*kinds[:size]):
                matched = found[name].fullmatch("".join(given))
                assert matched is not None, (name, given)
                assert matched.groups() == given + left, (name, given)
        for given in itertools.product(*kinds[1:needed]):
            matched = found[name].fullmatch("".join(given))
            assert matched is not None, (name, given)
            assert matched[1] == "", (name, given)
        # One argument more than there are places for.
        for given in itertools.product("asnblfo", repeat=len(places) + 1):
            assert found[name].fullmatch("".join(given)) is None, (name, given)


def test_an_argument_left_out_may_be_filled_and_one_written_is_not():
    for name, (left_out, given) in FILLED.items():
        assert may_fill(name, symbols(left_out)), name
        assert not may_fill(name, symbols(given)), name
        # An argument that may be anything may leave it out too.
        for k in range(len(symbols(left_out))):
            widened = list(symbols(left_out))
            widened[k] = SYMBOLS
            assert may_fill(name, tuple(widened)), name


def test_the_symbols_of_code_have_that_of_every_value_it_gives():
    kinds = {str: "s", bool: "b", int: "n", float: "n", dict: "o"}
    exact = ["1", "1.5", "'a'", "true", "[1]", "[]", "{'a': 1}", "'a' & 1"]
    exact += ["true and false", "false or true"]
    others = ["1 + 2", "-(1)", "1 = 2", "1 < 2", "1 in [1]", "$count([1])"]
    others += ["(1; 'a')", "true ? 'a' : 1", "{'a': 'b'}.a"]
    for code in [*exact, *others]:
        value = jsonata.Jsonata(code).evaluate(None)
        found = symbols_of(node_of(code))
        symbol = "a" if isinstance(value, list) else kinds[type(value)]
        assert symbol in found, code
        assert set(found) <= set(SYMBOLS)
        assert (len(found) == 1) == (code in exact), code
    assert {symbols_of(node_of(c)) for c in ["/a/", "function($v) { $v }"]} == {"f"}
    # What is only known when it is evaluated may be anything.
    for code in ["$x", "$x.a", "$f(1)", "null"]:
        assert symbols_of(node_of(code)) == SYMBOLS


def test_an_argument_is_filled_from_the_context_unless_an_item_is_given():
    for (code, (alone, given)), form in itertools.product(CONTEXT.items(), FORMS):
        tree = node_of(form.around(code))
        expected = given if form.item else alone
        assert any(filling(tree, False, False)) == expected
        assert any(filling(tree, True, False)) == given
    # ~> writes the first argument before those of the call it is applied to.
    applied = {"$string()": False, "$pad(-10)": False, "$substring(1, 2)": False}
    applied |= {"$substring(1)": True, "$contains($string())": True}
    for code, fills in applied.items():
        assert any(filling(node_of(code), False, True)) == fills
        assert any(filling(node_of(f"$s ~> {code}"), False, False)) == fills


def test_a_step_binds_the_names_written_after_it():
    binding = {"": set(), "@$e": {"e"}, "#$j": {"j"}, "@$e#$j": {"e", "j"}}
    for (first, one), (second, other) in itertools.product(binding.items(), repeat=2):
        second = second.replace("$", "$o_")
        steps = node_of(f"$xs{first}.ys{second}.($e + $w)").steps
        assert steps is not None
        assert [set(binds(step)) for step in steps] == [
            one,
            {f"o_{name}" for name in other},
            set(),
        ]


def test_a_step_is_filtered_by_what_is_written_after_it():
    after = ["", "[0]", "[k = 1]", "[0][1]", "@$e", "#$j", "@$e#$j", "[0]#$j"]
    for first, second in itertools.product(after, repeat=2):
        steps = node_of(f"$xs{first}.ys{second.replace('$', '$o_')}.zs").steps
        assert steps is not None
        assert [filtered(step) for step in steps] == [
            bool(first),
            bool(second),
            False,
        ], (first, second)


def test_the_nodes_right_under_one_are_what_is_written_in_it():
    codes = {
        "1": [],
        "$a": [],
        "$a + 1": ["a", 1],
        "[1, $a, 's']": [1, "a", "s"],
        "{'k': $a, 'l': 2}": ["k", "a", "l", 2],
        "$f($a, 1)": ["f", "a", 1],
        "$a ? 1 : 2": ["a", 1, 2],
        "$a.b.c": ["a", "b", "c"],
        # Not what is under those in turn.
        "$a + ($b * 2)": ["a", None],
    }
    for code, values in codes.items():
        found = [node.value for node in children(node_of(code))]
        assert sorted(map(str, found)) == sorted(map(str, values)), code
    for skipped, left in [("lhs", [1]), ("rhs", ["a"]), ("steps", ["a", 1])]:
        tree = node_of("$a + 1")
        assert [node.value for node in children(tree, skipped)] == left
    assert list(children(node_of("$a + 1"), "lhs", "rhs")) == []


def test_the_nodes_within_a_field_are_found_in_order_in_any_nesting():
    one, two, three = node_of("1"), node_of("2"), node_of("3")
    fields: list[tuple[object, list[Parser.Symbol]]] = [
        (one, [one]),
        ([], []),
        ([one, two], [one, two]),
        ((one, [two, (three,)]), [one, two, three]),
        ([[one, two], [three, one]], [one, two, three, one]),
        ([None, "1", one, 2, {"k": two}], [one]),
        ("text", []),
        (None, []),
    ]
    for (field, found), (other, more) in itertools.product(fields, repeat=2):
        assert list(within(field)) == found
        assert list(within([field, (other,)])) == [*found, *more]


def test_the_fields_of_states_are_the_names_right_after_it():
    names = {"a": "a", "`b c`": "b c", "入力": "入力", "d[0]": "d"}
    others = ["(e)", "*", "$f()", "**", "{'k': 1}"]
    for size in range(1, 4):
        for steps in itertools.product([*names, *others], repeat=size):
            tree = tree_of(".".join(["$states", *steps]))
            if tree is None or tree.type != "path":
                # Not each of the others may be a step after any other.
                assert set(steps) & set(others)
                continue
            assert tree.steps is not None
            plain = itertools.takewhile(lambda step: step in names, steps)
            expected = tuple(names[step] for step in plain)
            assert syntax.fields(tree.steps[0], tree.steps[1:]) == expected, steps
    # A path that filters $states itself, or binds a name to it.
    for head in ["$states[0]", "$states[a = 1]", "$states@$s", "$states#$i"]:
        steps = node_of(f"{head}.a.b").steps
        assert steps is not None
        assert syntax.fields(steps[0], steps[1:]) == ()


def test_only_a_variable_with_a_name_and_no_filter_is_named():
    after = ["", "[0]", "[$ > 1]", "@$e.a", "#$i.a"]
    for name, rest in itertools.product(["$x", "$入力", "$states", "$x1"], after):
        first = next(n for n in nodes(node_of(name + rest)) if n.type == "variable")
        assert syntax.named(first) == (rest == ""), name + rest
    for code in ["$", "$$", "x", "'$x'", "1", "($x)", "[$x]", "$x()", "$x.a", "-$x"]:
        assert not syntax.named(node_of(code)), code


def test_what_follows_a_node_and_would_take_another_in_its_place_groups_it():
    for code, after in itertools.product(
        ["$x", "$x.a", "($x)", "[1, 2]", "$f(1)"],
        ["", "[0]", "[a = 1]", "{'k': 1}", "[0]{'k': 1}", "@$e.a", "#$i.a"],
    ):
        found = [n for n in nodes(node_of(code + after)) if syntax.grouped(n)]
        assert bool(found) == (after != ""), code + after


def test_parentheses_wrap_one_expression_and_no_filter():
    insides = {"": 0, "1": 1, "$x": 1, "(1)": 1, "$x := 1": 1, "1; 2": 2, "(1); (2)": 2}
    for (inside, count), after in itertools.product(insides.items(), ["", "[0]"]):
        code = f"({inside}){after}"
        assert syntax.wraps(node_of(code)) == (count == 1 and not after), code
    for code in ["1", "[1]", "$f(1)", "(1) + (2)", "(1).a", "'(1)'", "{'k': (1)}"]:
        assert not syntax.wraps(node_of(code)), code


def test_a_node_reads_a_name_at_most_as_often_as_unbound_code_does():
    for (code, (_, most)), form in itertools.product(READING.items(), FORMS):
        tree = node_of(form.around(code))
        for bound in [of(), of("y"), of("c", "r", "v")]:
            assert syntax.most(tree, "x", bound) == times(most, form.most)
        # Bound around it, the name is another variable's.
        for bound in [of("x"), of("x", "y")]:
            assert syntax.most(tree, "x", bound) == 0


def test_json_evaluates_to_its_own_text():
    exact: list[object] = [True, False, 0, -7, 2**53 - 1, "", "a", "é😀", 'q"\\\n']
    around = [lambda v: v, lambda v: [v], lambda v: {"k é": v}, lambda v: [1, [v]]]
    for value, one, other in itertools.product(exact, around, around):
        given = other(one(value))
        code = json.dumps(given, ensure_ascii=False)
        assert syntax.evaluated(code) == (True, code), code
    # One text for one value, however the code writes it.
    for code in ["2", "2.0", "1 + 1", "(2)", "$count([0, 1])", "2 /* c */"]:
        assert syntax.evaluated(code) == (True, "2"), code
    for code in [*BROKEN, "$x", "a", "$random()", "1.5", "null", "1 / 0", "'${N}'", ""]:
        assert syntax.evaluated(code) == (False, ""), code


def test_plain_json_has_the_kinds_of_python_and_a_whole_number_as_an_int():
    scalars = [None, True, "é", 1, 1.5, 2.0, -0.0, float(2**53), math.inf]
    texts = ["null", "true", '"é"', "1", "1.5", "2", "0", "9007199254740992.0"]
    texts += ["Infinity"]
    around = [
        (lambda v: v, "{}"),
        (lambda v: [v, []], "[{}, []]"),
        (lambda v: {"k": v}, '{{"k": {}}}'),
    ]
    for (value, text), (one, first), (other, second) in itertools.product(
        zip(scalars, texts, strict=True), around, around
    ):
        given = other(one(value))
        before = repr(given)
        found = syntax.plain(given)
        assert json.dumps(found, ensure_ascii=False) == second.format(
            first.format(text)
        )
        assert repr(given) == before
    # What jsonata-python gives an array as is a list of its own kind.
    array = jsonata.Jsonata("[1, [2]]").evaluate(None)
    found = syntax.plain(array)
    assert type(array) is not list
    assert isinstance(found, list) and type(found) is type(found[1]) is list
    assert found == [1, [2]]


def test_a_part_of_the_context_every_state_reads_alike_is_shared():
    # The parts of the Context Object, by its documentation.
    parts = {"Execution": True, "StateMachine": True, "Map": True}
    parts |= {"State": False, "Task": False}
    heads = ["context", "input", "result", "errorOutput"]
    for head, (part, alike), rest in itertools.product(
        heads, parts.items(), [(), ("Id",), ("Item", "Index")]
    ):
        assert syntax.shared((head, part, *rest)) == (head == "context" and alike)
    # Read whole, it has the parts that differ too.
    for path in [(), *((head,) for head in heads), ("Execution", "Id")]:
        assert not syntax.shared(path)


def test_what_is_bound_around_a_node_is_not_free_in_it():
    for (code, reads), form in itertools.product(NAMES.items(), FORMS):
        tree = node_of(form.around(code))
        every = reads | form.reads
        for size in range(3):
            for bound in itertools.combinations(["a", "x", "w", "states", "c"], size):
                assert set(syntax.free(tree, of(*bound))) == every - of(*bound)


def test_the_parameters_of_a_function_are_the_names_it_is_written_with():
    names = ["a", "b1", "入力"]
    for size in range(4):
        for picked in itertools.permutations(names, size):
            written = ", ".join(f"${name}" for name in picked)
            tree = node_of(f"function({written}) {{ $a + $c }}")
            assert syntax.parameters(tree) == of(*picked)


def test_the_text_of_a_node_is_its_name_or_what_its_string_says():
    texts = ["a", "入力", "a_1", "states"]
    for text in texts:
        assert syntax.text(node_of(f"${text}")) == text
        assert syntax.text(node_of(f'"{text}"')) == text
    for text in ["", "$a", "it's", 'a"b', "\n", "\\", "😀"]:
        assert syntax.text(node_of(json.dumps(text, ensure_ascii=False))) == text
    assert syntax.text(node_of("$")) == ""
