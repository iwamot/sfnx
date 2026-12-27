"""What each function of sfnx.syntax says of code: of small codes, and of those
codes inside every form of JSONata that holds another, one in the other, where
what is said follows from what the form does with the code in it."""

import itertools
import math
import operator
from dataclasses import dataclass

import jsonata
import pytest

from sfnx.syntax import (
    EvaluationCount,
    Place,
    Strictness,
    UndefinedPropagation,
    always_read,
    atomic,
    builds,
    changes,
    constant,
    evaluates,
    evaluations,
    facts,
    lone_variable,
    looser_than_and,
    mentions,
    most_reads,
    names_read,
    opposite_numeric_test,
    path_alone,
    propagation,
    reads_context,
    reads_of,
    reads_own_context,
    reads_own_states,
    reads_state_name,
    reads_the_name,
    same_code,
    sensitivity,
    strictness,
    stronger_numeric_test,
    tree_of,
    unsupported_reference,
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


def test_code_evaluates_each_code_it_holds_however_it_is_spaced():
    parts = {"$a.b": "( $a.b )", "$a + 1": "$a+1", "$f($a)": "($f( $a ))"}
    for (part, other), forms in itertools.product(parts.items(), NESTED):
        code = held(part, forms)
        assert evaluates(code, part) is True
        assert evaluates(code, other) is True
        for absent in ["$a.c", "$a + 2", "$g($a)", "$a.b.c", "$a.b[0]"]:
            assert evaluates(code, absent) is False
    # A path read further evaluates its start first, filters and all.
    for after in ["", ".c", "[0]", "[0].c", "{'a': 1}"]:
        assert evaluates(f"$count($a.b{after})", "$a.b") is True
        filtered = after.startswith("[0]")
        assert evaluates(f"$count($a.b{after})", "$a.b[0]") is filtered
    assert evaluates("$a.bc + 1", "$a.b") is False
    assert evaluates("$a.c.b", "$a.b") is False
    for code in BROKEN:
        assert evaluates(code, "$x") is evaluates("$x", code) is None


def test_a_comment_says_nothing_wherever_it_stands_and_the_code_ends():
    codes = ["1", "$x.k", "'a' & $b", "$count([1, 2])", "($v := 1; $v)", "/a/"]
    comments = ["/* c */", "/**/", "/* c */ /* d */", "/* / * \n */"]
    for code, comment, end in itertools.product(codes, comments, ["", " ", "\n"]):
        for commented in [f"{code} {comment}{end}", f"{comment} {code}{end}"]:
            assert same_code(commented, code), commented
            assert constant(commented) == constant(code), commented


def test_code_that_is_broken_or_only_a_comment_has_no_tree():
    for code in [*BROKEN, "/* c */", "/*", "1 /", ""]:
        assert tree_of(code) is None, code


def test_the_same_code_is_the_same_however_it_is_written():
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
            assert same_code(first, second) == (one == other), (first, second)
    assert not any(same_code(code, code) for code in BROKEN)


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
