"""Each method of Translator that writes an expression, given the node it takes
and variables of known types. The JSONata it writes is evaluated for every value
of a small set and compared with what Python gives for the same expression, and
a value of a type the method does not take is rejected."""

import ast
import datetime as dt
import functools
import itertools
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import replace

import pytest

from sfnx import testing
from sfnx.diagnostics import CompileError
from sfnx.expressions import Expr, expression, literal
from sfnx.integrations import Integration
from sfnx.jsontypes import (
    ARRAY,
    BOOLEAN,
    CONTEXT,
    CONTEXT_OBJECTS,
    ERROR_OUTPUT,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    of,
    union,
)
from sfnx.module import constants, imports
from sfnx.translate import (
    FORMAT_SPEC,
    HASHES,
    MATH_FUNCTIONS,
    NUMBER_FUNCTIONS,
    Bound,
    Translator,
)
from tests.corpus import same

HEADER = """\
import base64, datetime as datetimes, hashlib, itertools, json, math, random, time
import uuid
from datetime import datetime, timedelta
from urllib.parse import unquote, unquote_plus
from sfnx import jsonata
"""

NUMBERS = of(ARRAY, items=of(NUMBER))
STRINGS = of(ARRAY, items=of(STRING))
# The variables an expression can read: the type of each, and its values. The
# names are those the translation would choose for its own, and x and y are
# also bound by the comprehensions below.
VALUES: dict[str, tuple[Type, list[object]]] = {
    "n": (of(NUMBER), [0, 1, -7, 2.5]),
    "i": (of(NUMBER), [2, -3]),
    "s": (of(STRING), ["", "a", " b a  b ", "日😀本"]),
    "a": (of(STRING), ["a", "b"]),
    "t": (of(BOOLEAN), [True, False]),
    "v": (NUMBERS, [[], [1], [3, 1, 2, 1]]),
    "x": (STRINGS, [[], ["b"], ["b", "a"]]),
    "w": (of(ARRAY, items=NUMBERS), [[], [[]], [[1]], [[1, 2], [], [3]]]),
    "d": (of(OBJECT, values=of(NUMBER)), [{}, {"a": 1}, {"a": 0, "b": 2}]),
    "o": (union(of(NUMBER), of(NULL)) or of(NULL), [None, 0, 4]),
    "p": (union(NUMBERS, of(NULL)) or of(NULL), [None, [], [0]]),
}
KINDS = {name: type.kinds for name, (type, _) in VALUES.items()}
# What an expression raises in Python for some of the values.
RAISED = (ZeroDivisionError, IndexError, KeyError, ValueError)


def knowing(untyped: str = "") -> Translator:
    """One where the variables are bound, those of untyped with no type."""

    def compose(
        translator: Translator, call: ast.Call, kind: str
    ) -> tuple[dict[str, object], None]:
        raise AssertionError(kind)

    bindings = {
        name: expression(
            f"${name}",
            frozenset({name}),
            type=None if name in untyped else type,
            defined=True,
            total=True,
        )
        for name, (type, _) in VALUES.items()
    }
    names = imports(ast.parse(HEADER))
    return Translator(bindings, names, {}, {}, set(), compose, {})


def parsed(code: str) -> ast.expr:
    return ast.parse(code, mode="eval").body


def kind_of(value: object) -> str:
    kinds = {bool: BOOLEAN, int: NUMBER, float: NUMBER, str: STRING, dict: OBJECT}
    return NULL if value is None else kinds.get(type(value), ARRAY)


def as_it_is(value: object) -> object:
    return value


def agrees[Node: ast.expr](
    kind: type[Node],
    translate: Callable[[Translator, Node], Expr],
    code: str,
    python: Callable[[object], object] = as_it_is,
    untyped: str = "",
) -> None:
    """Whether what a method writes for code gives what Python does, python
    being what the method makes of the value, for each value of the variables."""
    node = parsed(code)
    assert isinstance(node, kind)
    before = ast.dump(node)
    made = translate(knowing(untyped), node)
    assert ast.dump(node) == before
    names = [
        name
        for name in VALUES
        if any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(node))
    ]
    assert made.variables <= set(names), code
    compared = 0
    for values in itertools.product(*(VALUES[name][1] for name in names)):
        given = dict(zip(names, values, strict=True))
        scope: dict[str, object] = {}
        scope.update(given)
        try:
            exec(f"{HEADER}result = ({code})", scope)
            expected = python(scope["result"])
        except RAISED:
            continue
        expected = json.loads(json.dumps(expected, default=list))
        found = testing.evaluate(made.code, given, {})
        assert same(found, expected), f"{code} {given}: {found} from {made.code}"
        assert made.type is None or kind_of(found) in made.type.kinds
        assert isinstance(found, bool) or not made.boolean
        compared += 1
    assert compared, code


def takes[Node: ast.expr](
    kind: type[Node],
    translate: Callable[[Translator, Node], object],
    code: str,
    accepted: Callable[[frozenset[str]], bool],
) -> None:
    """Whether the variables a method takes in the place of {} are those of the
    types accepted, any other being rejected where it is written."""
    for name, kinds in KINDS.items():
        node = parsed(code.format(name))
        assert isinstance(node, kind)
        if accepted(kinds):
            translate(knowing(), node)
            continue
        with pytest.raises(CompileError) as raised:
            translate(knowing(), node)
        assert raised.value.line == 1


def only(*kinds: str) -> Callable[[frozenset[str]], bool]:
    return lambda given: given in [frozenset({kind}) for kind in kinds]


def rejects(call: Callable[[], object], text: str) -> None:
    with pytest.raises(CompileError, match=re.escape(text)):
        call()


def rejected[Node: ast.expr](
    kind: type[Node],
    translate: Callable[[Translator, Node], object],
    codes: Mapping[str, str],
) -> None:
    """Whether each of codes is rejected with the text it is given."""
    for code, text in codes.items():
        node = parsed(code)
        assert isinstance(node, kind)
        rejects(functools.partial(translate, knowing(), node), text)


def test_a_constant_is_its_value():
    for value in [None, True, False, 0, -0.0, 2.5, 2**70, "", "a", "{% a %}", "日😀"]:
        made = knowing().constant(ast.Constant(value))
        assert same(testing.evaluate(made.code, {}, {}), value)
        assert made.type is not None and made.type.kinds == {kind_of(value)}
    rejected(
        ast.Constant,
        Translator.constant,
        {"1e999": "finite", "b'a'": "JSON values", "...": "JSON values", "1j": "JSON"},
    )


def test_a_sign_or_not_gives_what_python_gives():
    for code in ["-n", "-(n - i)", "-7", "-2.5", "--n", "not n", "not s", "not v"]:
        agrees(ast.UnaryOp, Translator.unary, code)
    for code in ["not d", "not (n and s)", "not (s == a)", "not not v", "not o"]:
        agrees(ast.UnaryOp, Translator.unary, code)
    takes(ast.UnaryOp, Translator.unary, "-{}", only(NUMBER))
    rejected(ast.UnaryOp, Translator.unary, {"+n": "write n", "~n": "bitwise"})


def test_arithmetic_gives_what_python_gives():
    operators = ["+", "-", "*", "/", "//", "%", "**"]
    for operator in operators:
        # A power of a negative number may be complex, which JSON does not have.
        lefts = ["n", "(n - i)", "7", "-7"] if operator != "**" else ["2", "(n * n)"]
        for left, right in itertools.product(lefts, ["i", "(i + 1)", "2", "-2"]):
            agrees(ast.BinOp, Translator.arithmetic, f"{left} {operator} {right}")
        if operator != "+":
            for code in [f"n {operator} {{}}", f"{{}} {operator} n"]:
                takes(ast.BinOp, Translator.arithmetic, code, only(NUMBER))
    for code in ["s + a", "v + v", "sum(v) / len(v)", "n - i - i", "n - (i - i)"]:
        agrees(ast.BinOp, Translator.arithmetic, code)
    rejected(
        ast.BinOp,
        Translator.arithmetic,
        {
            "n | 1": "no bitwise",
            "n << 1": "no bitwise",
            "'%s' % s": "f-string",
            "datetime.now() - timedelta(days=1)": "is a datetime object",
        },
    )


def test_a_sum_is_of_two_numbers_two_strings_or_two_lists():
    operands = {
        NUMBER: ["n", "i", "0.1", "-2", "len(v)", "(n - i)", "(i + 0.2)"],
        STRING: ["s", "a", "''", "'日😀'", "str(i)", "(a + 'x')"],
        ARRAY: ["v", "x", "w", "[]", "[None]", "[[n]]", "[d, s]", "(v + [i])"],
    }
    for (kind, lefts), (other, rights) in itertools.product(operands.items(), repeat=2):
        for left, right in itertools.product(lefts, rights):
            code = f"{left} + {right}"
            if kind == other:
                agrees(ast.BinOp, Translator.add, code)
                continue
            node = parsed(code)
            assert isinstance(node, ast.BinOp)
            rejects(functools.partial(knowing().add, node), "+ cannot join")
    for name, kind in {"n": NUMBER, "s": STRING, "v": ARRAY}.items():
        for code in [f"{name} + {{}}", f"{{}} + {name}"]:
            takes(ast.BinOp, Translator.add, code, only(kind))
        # One side of a known type tells what the other is.
        for code in [f"{name} + {operands[kind][1]}", f"{operands[kind][1]} + {name}"]:
            agrees(ast.BinOp, Translator.add, code, untyped=name)
    rejected(
        ast.BinOp,
        Translator.add,
        {
            "d + d": "+ takes numbers, strings or lists",
            "t + t": "+ takes numbers, strings or lists",
            "None + None": "+ takes numbers, strings or lists",
            "o + o": "o may be ",
        },
    )
    unknown = parsed("n + i")
    assert isinstance(unknown, ast.BinOp)
    rejects(functools.partial(knowing("ni").add, unknown), "+ adds numbers, joins")


def test_a_number_is_all_an_arithmetic_operand_can_be():
    takes(ast.Name, lambda t, node: t.numeric(node, "-"), "{}", only(NUMBER))
    agrees(ast.Name, lambda t, node: t.numeric(node, "-"), "n")
    assert knowing("s").numeric(parsed("s"), "-").type is None


def test_an_operand_is_of_the_kind_asked_for_or_not_known():
    for kind in [NUMBER, STRING, BOOLEAN, ARRAY, OBJECT]:
        takes(
            ast.Name,
            functools.partial(
                lambda kind, t, node: t.operand(node, kind, "rule"), kind
            ),
            "{}",
            only(kind),
        )
        for name in VALUES:
            made = knowing(name).operand(parsed(name), kind, "rule")
            assert made.code == f"${name}"


def test_a_container_may_hold_what_is_asked_for():
    for name, kinds in KINDS.items():
        value = knowing().bindings[name]
        for kind in [ARRAY, OBJECT, NUMBER]:
            check = functools.partial(
                knowing().container, parsed(name), value, kind, "the rule"
            )
            if kind in kinds:
                check()
            else:
                rejects(check, "the rule")
            knowing().container(parsed(name), replace(value, type=None), kind, "")


def test_the_type_a_result_depends_on_is_known_and_one():
    for name, kinds in KINDS.items():
        value = knowing().bindings[name]
        ask = functools.partial(knowing().known, parsed(name), value, "list", "why")
        if len(kinds) == 1:
            assert {ask()} == kinds
        else:
            rejects(ask, f"{name} may be ")
        unknown = replace(value, type=None)
        rejects(
            functools.partial(knowing().known, parsed(name), unknown, "list", "why"),
            f"why, so the type of {name} must be known",
        )


def test_a_comparison_gives_what_python_gives():
    def compared(translator: Translator, node: ast.Compare) -> Expr:
        left, right = translator.expr(node.left), translator.expr(node.comparators[0])
        return translator.comparison(
            node.ops[0], node.left, left, node.comparators[0], right
        )

    for operator in ["==", "!=", "<", "<=", ">", ">="]:
        for code in ["n {} i", "n {} 1", "a {} 'b'", "s {} a", "len(v) {} n + 1"]:
            for translate in [compared, Translator.compare]:
                agrees(ast.Compare, translate, code.format(operator))
    for code in ["n {} s", "v {} w", "d {} {{'a': 1}}", "o {} None", "t {} True"]:
        for operator in ["==", "!="]:
            agrees(ast.Compare, compared, code.format(operator))
    for operator in ["is", "is not"]:
        for code in ["o {} None", "p {} None", "t {} True", "t {} False", "n {} False"]:
            agrees(ast.Compare, compared, code.format(operator))
    for operator in ["in", "not in"]:
        for code in ["n {} v", "a {} x", "a {} s", "a {} d", "'a' {} d", "'b' {} s"]:
            agrees(ast.Compare, compared, code.format(operator))
    for operator in ["<", ">="]:
        takes(ast.Compare, compared, f"{{}} {operator} n", only(NUMBER))
        takes(ast.Compare, compared, f"a {operator} {{}}", only(STRING))
    rejected(
        ast.Compare,
        compared,
        {"n is 1": "None, True or False only", "n in t": "in looks into"},
    )


def test_a_chain_of_comparisons_gives_what_python_gives():
    for code in ["0 < n < 3", "n == i == 2", "i < n <= i + 9", "-9 <= i < n < 9"]:
        agrees(ast.Compare, Translator.compare, code)


def test_the_comparisons_from_one_on_are_joined_as_python_joins_them():
    def chained(
        translator: Translator, node: ast.Compare, whole: ast.Compare, first: int
    ) -> Expr:
        """The comparisons of whole from the one at first on, which are node."""
        rights = [translator.expr(operand) for operand in whole.comparators]
        return translator.chain(whole, first, translator.expr(node.left), rights)

    codes = [
        "n < i",
        "-9 <= i < n < 9",
        "n == i == 2",
        "n != i != n",
        "9 > n >= i > -9",
    ]
    codes += [
        "n < i in v",
        "1 in v != [1] not in w",
        "i > n is not None",
        "a <= s < 'b'",
    ]
    codes += ["o is None is not True", "'a' in d == d != {}", "n + 1 > i + 2 > n - 3"]
    for code in codes:
        whole = parsed(code)
        assert isinstance(whole, ast.Compare)
        operands = [whole.left, *whole.comparators]
        for first in range(len(whole.ops)):
            rest = ast.Compare(
                operands[first], whole.ops[first:], operands[first + 1 :]
            )
            agrees(
                ast.Compare,
                functools.partial(chained, whole=whole, first=first),
                ast.unparse(rest),
            )


def test_an_operand_between_two_comparisons_is_read_once():
    # A number read again for the second comparison would pass both at times.
    for code, always in {
        "0.5 <= random.random() < 0.5": False,
        "n < random.random() + n <= n": False,
        "-1 < random.random() < 1 > random.random() >= 0": True,
        "0.5 > random.random() >= 0.5 > random.random()": False,
    }.items():
        node = parsed(code)
        assert isinstance(node, ast.Compare)
        given = knowing()
        rights = [given.expr(operand) for operand in node.comparators]
        made = given.chain(node, 0, given.expr(node.left), rights)
        for _ in range(100):
            assert testing.evaluate(made.code, {"n": 0}, {}) is always


def test_two_values_are_equal_where_python_says_so():
    names = [*VALUES, "None", "1", "'a'", "[1]", "{'a': 1}", "d.get('a')", "True"]
    for left, right in itertools.combinations(names, 2):
        booleans = {"t", "True"} & {left, right}
        if booleans and {left, right} & {"n", "i", "o", "1", "d.get('a')"}:
            # True == 1 in Python and not in JSON.
            continue
        for operator in ["==", "!="]:
            node = parsed(f"{left} {operator} {right}")
            assert isinstance(node, ast.Compare)

            def equal(translator: Translator, node: ast.Compare) -> Expr:
                pair = [node.left, node.comparators[0]]
                one, other = (translator.expr(operand) for operand in pair)
                made = translator.equality(node.ops[0], pair[0], one, pair[1], other)
                assert made.defined and made.boolean
                return made

            agrees(ast.Compare, equal, ast.unparse(node))


def test_a_value_is_in_what_holds_it():
    def held(translator: Translator, node: ast.Compare) -> Expr:
        pair = [node.left, node.comparators[0]]
        one, other = (translator.expr(operand) for operand in pair)
        return translator.membership(pair[0], one, pair[1], other)

    for code in ["n in v", "1 in v", "a in x", "a in s", "'b a' in s", "a in d"]:
        agrees(ast.Compare, held, code)
    agrees(ast.Compare, held, "'a' in d", untyped="d")
    takes(ast.Compare, held, "a in {}", only(ARRAY, OBJECT, STRING))
    rejects(
        lambda: held(knowing("d"), ast.Compare(ast.Name("a"), [], [ast.Name("d")])),
        "the type of d must be known",
    )


def test_a_position_a_key_or_a_slice_reads_what_python_reads():
    for code in ["v[0]", "v[-1]", "v[i]", "v[i - 1]", "x[1]", "w[0]", "w[-1]", "s[0]"]:
        agrees(ast.Subscript, Translator.subscript, code)
    for code in ["d['a']", "d[a]", "{'b': 1, 'a': [2]}['a']", "[n, i][1]", "s[2]"]:
        agrees(ast.Subscript, Translator.subscript, code)
    takes(ast.Subscript, Translator.subscript, "{}['a']", lambda k: k <= {OBJECT})
    takes(ast.Subscript, Translator.subscript, "{}[a]", lambda k: k <= {OBJECT})
    takes(
        ast.Subscript,
        Translator.subscript,
        "{}[n]",
        lambda k: ARRAY in k or k == {STRING},
    )
    takes(ast.Subscript, Translator.subscript, "v[{}]", only(NUMBER))


def test_a_slice_is_the_items_python_reads():
    def sliced(translator: Translator, node: ast.Subscript) -> Expr:
        assert isinstance(node.slice, ast.Slice)
        return translator.slice(node.value, translator.expr(node.value), node.slice)

    bounds = ["", "0", "1", "3", "-1", "-3", "i * i - 3", "len(v)"]
    for lower, upper in itertools.product(bounds, repeat=2):
        for name in "vws":
            agrees(ast.Subscript, sliced, f"{name}[{lower}:{upper}]")
    for name in "vwxs":
        agrees(ast.Subscript, sliced, f"{name}[::-1]")
    takes(ast.Subscript, sliced, "{}[1:]", only(ARRAY, STRING))
    rejected(ast.Subscript, sliced, {"v[::2]": "no step", "v[1::-1]": "no step"})


def test_a_bound_counts_from_the_side_it_is_written_for():
    assert knowing().bound(None) is None
    for code in ["1", "n", "n + 1", "-n * 2", "len(v)"]:
        value = knowing().expr(parsed(code))
        assert knowing().bound(parsed(code)) == Bound(value, back=False)
        assert knowing().bound(parsed(f"-({code})")) == Bound(value, back=True)
    takes(ast.Name, lambda t, node: t.bound(node), "{}", only(NUMBER))


def test_a_test_is_true_where_python_takes_the_value_for_true():
    def truth(translator: Translator, node: ast.expr) -> Expr:
        return translator.truth(node, translator.expr(node))

    codes = [*VALUES, "v + v", "n > 1", "[]", "[n]", "{}", "'a'", "None", "0.0"]
    for code in codes:
        for translate in [truth, Translator.condition]:
            agrees(ast.expr, translate, code, python=bool)

    def chosen(translator: Translator, node: ast.expr) -> Expr:
        value = translator.condition(node, cast=True)
        cast = translator.cast(node, translator.expr(node))
        if not isinstance(node, (ast.BoolOp, ast.UnaryOp)):
            assert cast == value
        return expression(f"(({value.code}) ? true : false)", value.variables)

    # JSONata casts what a conditional tests.
    for code in codes:
        agrees(ast.expr, chosen, code, python=bool)


def test_a_test_of_a_list_or_another_value_is_rejected():
    kinds = [of(NUMBER), of(STRING), of(NULL), NUMBERS, None]
    for one, other in itertools.product(kinds, repeat=2):
        type = union(one, other)
        value = expression("$n", type=type)
        check = functools.partial(knowing().check_tested, parsed("n"), value)
        mixed = type is not None and ARRAY in type.kinds
        if mixed and type is not None and type.kinds - {ARRAY, NULL}:
            rejects(check, "test isinstance(n, list) first")
        else:
            check()


def test_a_list_is_counted_as_having_items_or_not():
    for items in [[], [0], [[]], [1, 2]]:
        for total in [True, False]:
            made = knowing().counted(expression("$v", total=total))
            assert testing.evaluate(made.code, {"v": items}, {}) is bool(items)
            assert made.boolean
            assert made.total == total


def test_a_test_written_in_jsonata_is_used_as_it_is():
    for code in ["$x > 1", "$boolean($x)", "[]", "$n"]:
        node = parsed(f"jsonata({code!r})")
        assert knowing().written_test(node)
        for made in [knowing().condition(node), knowing().condition(node, cast=True)]:
            assert made.code == code
    for code in ["n", "n > 1", "len(s)", "not jsonata('$n')", "json.loads(s)"]:
        assert not knowing().written_test(parsed(code))


def test_and_and_or_are_true_where_python_takes_them_for_true():
    parts = ["n", "s", "v", "o", "n > 1", "not t", "d", "(t or s)", "(o and v)"]

    def joined(translator: Translator, node: ast.BoolOp) -> Expr:
        values = translator.operands(node, Translator.logical)
        assert len(values) == len(node.values)
        made = translator.junction(node, values)
        assert made.defined and made.boolean
        assert translator.logical(node) == translator.condition(node)
        return made

    for one, other in itertools.product(parts, repeat=2):
        for operator in ["and", "or"]:
            agrees(ast.BoolOp, joined, f"{one} {operator} {other}", python=bool)
    for name in VALUES:
        assert knowing().logical(parsed(name)) == knowing().expr(parsed(name))


def test_and_and_or_give_the_operand_python_gives():
    parts = ["n", "s", "v", "w", "d", "o", "p", "t", "None", "[]", "'0'", "[0]"]
    parts += ["n > 1", "{'a': n}", "(n - i)", "d.get('a')", "(s or None)"]
    for one, other in itertools.product(parts, repeat=2):
        for operator in ["and", "or"]:
            agrees(ast.BoolOp, Translator.boolean, f"{one} {operator} {other}")
    for picked in itertools.product(["n", "s", "p", "t", "(o and a)"], repeat=3):
        for operator in [" and ", " or "]:
            agrees(ast.BoolOp, Translator.boolean, operator.join(picked))
    # What decides leaves the rest unread, where reading it would fail.
    for code in ["n and 7 % n", "n == 0 or 7 % n > 1", "not s or int('x' + s)"]:
        agrees(ast.BoolOp, Translator.boolean, code)
    for code in [
        "v and v[0] + 1",
        "o is not None and o + 1",
        "o is None or o > 1",
        "p or []",
    ]:
        agrees(ast.BoolOp, Translator.boolean, code)
    # One test does not tell the truth of a list and of a boolean.
    agrees(ast.BoolOp, Translator.boolean, "t and v")
    rejected(ast.BoolOp, Translator.boolean, {"(t and v) or n": "t and v may be "})


def test_an_operand_is_read_with_what_the_ones_before_it_prove():
    codes = {
        "o is not None and o > 1": True,
        "o is None or o > 1": True,
        "p is not None and p[0:1] == [0]": True,
        "t and o is not None and o + 1 > 1": True,
        "not (o is None) and o > 1": True,
        "o is None and o > 1": False,
        "o is not None or o > 1": False,
        "o > 1 and o is not None": False,
    }
    for code, proven in codes.items():
        node = parsed(code)
        assert isinstance(node, ast.BoolOp)
        translate = functools.partial(knowing().operands, node, Translator.condition)
        if proven:
            translate()
            agrees(ast.BoolOp, Translator.condition, code, python=bool)
        else:
            with pytest.raises(CompileError):
                translate()


def test_a_test_proves_the_types_its_values_have():
    tests = ["{0} is None", "{0} is not None", "isinstance({0}, float)"]
    tests += ["isinstance({0}, (list, str))", "{0} == 1", "{0}"]
    combined = [*tests, *(f"not ({test})" for test in tests)]
    combined += [f"({a}) and ({b})" for a, b in itertools.product(tests, repeat=2)]
    combined += [f"({a}) or ({b})" for a, b in itertools.product(tests, repeat=2)]
    for name, test in itertools.product("nop", combined):
        code = test.format(name)
        when, unless = knowing().narrowing(parsed(code))
        assert {*when, *unless} <= {name}
        for value in VALUES[name][1]:
            scope: dict[str, object] = {name: value}
            exec(f"float = (int, float)\nresult = {code}", scope)
            proven = when if scope["result"] else unless
            if name in proven:
                assert kind_of(value) in proven[name].kinds, (code, value)
    for code in ["isinstance(o.a, str)", "unknown is None", "o['a'] is None"]:
        assert knowing().narrowing(parsed(code)) == ({}, {})


def test_a_comprehension_gives_the_list_python_gives():
    items = ["y", "[y]", "y == n", "[y, n]", "1", "[]", "[a, y]", "{'k': y}"]
    sources = ["v", "x", "w", "d", "[n]", "[[], [n]]", "range(3)", "v + v"]
    tests = ["", " if y != n", " if t", " if t if y == y", " if y"]
    for item, source, test in itertools.product(items, sources, tests):
        code = f"[{item} for y in {source}{test}]"
        agrees(ast.ListComp, Translator.comprehension, code)
        agrees(
            ast.ListComp, lambda t, node: t.mapped(node.generators[0], node.elt), code
        )


def test_a_comprehension_of_several_fors_gives_the_list_python_gives():
    fors = ["for y in w for x in y", "for y in v for x in [y, [y]]"]
    fors += ["for y in w if y for x in y if x > 1", "for y in v for x in range(y)"]
    fors += ["for y in w for a in y for x in [a, n]", "for y in d for x in w if t"]
    for clause, item in itertools.product(fors, ["x", "[x]", "[y, x]", "n"]):
        code = f"[{item} {clause}]"
        for translate in [
            Translator.comprehension,
            lambda t, node: t.flattened(node.generators, node.elt),
        ]:
            agrees(ast.ListComp, translate, code)


def test_a_comprehension_binds_one_name():
    for code, name in {"[y for y in v]": "y", "[1 for a in s]": "a"}.items():
        node = parsed(code)
        assert isinstance(node, ast.ListComp)
        assert knowing().comprehended(node.generators[0]) == name
    rejected(
        ast.ListComp,
        lambda t, node: t.comprehended(node.generators[0]),
        {
            "[y for y, z in w]": "iterates one variable",
            "[y for y, z in enumerate(v)]": "enumerate() is only for a for loop",
            "[y for y, z in zip(v, v)]": "zip() is a list here only as",
        },
    )
    # Only Python 3.15 and later parse [*y for y in w].
    node = parsed("[y for y in w]")
    assert isinstance(node, ast.ListComp)
    node.elt = ast.Starred(node.elt, ast.Load())
    rejects(functools.partial(knowing().comprehension, node), "unpacking with *")


def test_what_is_iterated_is_a_list_or_the_keys_of_a_dict():
    for name in "vxwd":
        agrees(ast.Name, lambda t, node: t.iterated(node, whole=True), name, list)
    # The keys of a dict are read as a list where a function maps them.
    for given in [{"a": 1}, {"a": 1, "b": 2}, {}]:
        made = knowing().iterated(parsed("d"))
        found = testing.evaluate(f"[{made.code}]", {"d": given}, {})
        assert found == list(given)
    takes(ast.Name, lambda t, node: t.iterated(node), "{}", only(ARRAY, OBJECT))
    for first, text in [(None, "annotate"), (parsed("w"), "the items of w")]:
        rejects(
            functools.partial(knowing("v").iterated, parsed("v"), first=first), text
        )


def test_a_dict_comprehension_gives_the_dict_python_gives():
    keys = ["y", "a", "y + 'k'", "str(len(y))"]
    for key, value, source, test in itertools.product(
        keys, ["y", "n", "[y]", "[]"], ["x", "d"], ["", " if y != a", " if t if y"]
    ):
        code = f"{{{key}: {value} for y in {source}{test}}}"
        agrees(ast.DictComp, Translator.dict_comprehension, code)
    rejected(
        ast.DictComp,
        Translator.dict_comprehension,
        {
            "{y: 1 for y in v}": "write str(y)",
            "{y: 1 for y in json.loads(s)}": "the type of json.loads(s) must be known",
            "{y: z for y, z in enumerate(x)}": "enumerate() is only for a for loop",
            "{y: z for y, z in w}": "iterates one variable",
        },
    )


def test_a_comprehension_of_items_gives_the_dict_python_gives():
    def of_items(translator: Translator, node: ast.DictComp) -> Expr:
        return translator.items_comprehension(node, node.generators[0])

    for key, value, test in itertools.product(
        ["y", "y + a", "str(z)"], ["z", "y", "z + n", "[z]"], ["", " if z", " if y < a"]
    ):
        code = f"{{{key}: {value} for y, z in d.items(){test}}}"
        for translate in [of_items, Translator.dict_comprehension]:
            agrees(ast.DictComp, translate, code)
    rejected(
        ast.DictComp,
        of_items,
        {
            "{y: 1 for y in d.items()}": "items() gives two variables",
            "{y: 1 for y, y in d.items()}": "different names",
            "{y: z for y, z in d.items(1)}": "items() is written",
            "{z: y for y, z in d.items()}": "write str(z)",
            "{y: z for y, z in v.items()}": "is a dict method",
        },
    )


def test_a_key_of_an_object_is_text():
    for name, kinds in KINDS.items():
        value = knowing().bindings[name]
        check = functools.partial(knowing().json_key, parsed(name), value)
        if kinds == {STRING}:
            check()
        else:
            rejects(check, f"write str({name})")
        unknown = replace(value, type=None)
        rejects(
            functools.partial(knowing().json_key, parsed(name), unknown),
            f"the type of {name} is not known",
        )


def test_any_and_all_give_what_python_gives():
    for name in ["any", "all"]:

        def quantified(translator: Translator, node: ast.Call, name=name) -> Expr:
            return translator.quantified(node, name)

        for given in ["v", "x", "w", "[n, o]", "[]", "[y > 1 for y in v]", "d"]:
            agrees(ast.Call, quantified, f"{name}({given})")
        for item, test in itertools.product(
            ["y", "y > n", "y == i or t", "[]"], ["", " if y != 1", " if t if y"]
        ):
            agrees(ast.Call, quantified, f"{name}({item} for y in v{test})")
        takes(ast.Call, quantified, f"{name}({{}})", only(ARRAY, OBJECT))
        rejected(
            ast.Call,
            quantified,
            {
                f"{name}()": "takes one argument",
                f"{name}(y for y, z in w)": "iterates one variable",
                f"{name}(y for y, z in enumerate(v))": "enumerate() is only for",
                f"{name}(y for z in w for y in z)": "takes one for",
            },
        )


def test_any_and_all_stop_where_python_stops():
    fails_on_zero = "jsonata('$y = 0 ? $error() : $y > 1', y=y)"
    for name, decided in {"any": 2, "all": 1}.items():
        node = parsed(f"{name}({fails_on_zero} for y in v)")
        assert isinstance(node, ast.Call)
        made = knowing().quantified(node, name)
        found = testing.evaluate(made.code, {"v": [decided, 0]}, {})
        assert found is (name == "any")
        with pytest.raises(testing.Failure):
            testing.evaluate(made.code, {"v": [0, decided]}, {})


def test_a_dict_written_out_is_the_dict_python_makes():
    for code in [
        "{}",
        "{'a': n, 'b': [s]}",
        "{'a': 1, 'a': n}",
        "{**d}",
        "{**d, 'a': n}",
        "{'a': n, **d}",
        "{'c': v, **d, 'b': 1, **{'a': []}}",
        "{'it\\'s \"x\"': None}",
    ]:
        agrees(ast.Dict, Translator.mapping, code)
    rejected(ast.Dict, Translator.mapping, {"{a: 1}": "in quotes", "{1: 1}": "keys"})
    takes(ast.Name, Translator.unpacked, "{}", only(OBJECT))
    agrees(ast.Name, Translator.unpacked, "d")
    assert knowing("d").unpacked(parsed("d")).type is None


def test_a_name_from_outside_the_machine_is_the_value_written_there():
    source = "n = 1\ntable = {'k': [n, 'x']}\nn = 5\nlimit: float = n\narn = 'r'"
    module = ast.parse(source)
    given = replace(knowing(), constants=constants(module))
    scope: dict[str, object] = {}
    exec(source, scope)
    for name in ["table", "limit", "arn", "n"]:
        node = ast.Name(name, ast.Load(), lineno=1, col_offset=0)
        made = given.outside(node)
        # The n inside is that of the module, though the machine has its own.
        assert same(testing.evaluate(made.code, {"n": 7}, {}), scope[name])
        assert made.type is not None
        assert kind_of(scope[name]) in made.type.kinds
    wrong = replace(knowing(), constants=constants(ast.parse("n: nothing = 1")))
    rejects(functools.partial(wrong.outside, ast.Name("n")), "annotate with")


def test_a_name_holds_the_value_written_for_it():
    module = constants(ast.parse("arn = 'r'\nsame_arn = arn\nn = 'other'"))
    given = replace(
        knowing(), constants=module, arguments={"p1": parsed("p2"), "p2": parsed("arn")}
    )
    for code in ["arn", "same_arn", "p1", "p2", "'r'"]:
        assert ast.unparse(given.holds(parsed(code))) == "'r'"
    # The machine binds n, and the others are written nowhere.
    for code in ["n", "unknown", "arn + 'x'", "f(arn)"]:
        assert ast.unparse(given.holds(parsed(code))) == code


def test_an_fstring_gives_the_text_python_gives():
    codes = ["f''", "f'a'", "f'{s}'", "f'{n}-{s}!'", "f'{{{a}}}'", "f'{1}{\"x\"}{a}'"]
    codes += ["f'{s:5}|'", "f'{s:*>6}|{a:-<3}'", "f'{n:.2f}'", "f'{n + 1:8.1f}|'"]
    codes += ["f'{len(s):05d}'", "f'{i:d}{i:4d}'", "f'{n * 1000:,.1f}'"]
    for code in codes:
        # A whole number written with its digits is the same text in both.
        agrees(ast.JoinedStr, Translator.formatted, code)
    rejected(
        ast.JoinedStr,
        Translator.formatted,
        {
            "f'{n!r}'": "conversions",
            "f'{n:x}'": "a format spec here",
            "f'{s:05}'": "a format spec here",
            "f'{datetime.now():%Y}'": "write the datetime with strftime",
            "f'{uuid.uuid4():40}'": "Python gives this one to the value",
        },
    )


def test_a_format_spec_writes_the_text_python_writes():
    def spec_of(node: ast.JoinedStr) -> tuple[ast.FormattedValue, str]:
        (value,) = node.values
        assert isinstance(value, ast.FormattedValue)
        assert isinstance(value.format_spec, ast.JoinedStr)
        (spec,) = value.format_spec.values
        assert isinstance(spec, ast.Constant) and isinstance(spec.value, str)
        return value, spec.value

    def whole(translator: Translator, node: ast.JoinedStr) -> Expr:
        value, spec = spec_of(node)
        return translator.formatted_value(translator.expr(value.value), value, spec)

    def unpadded(translator: Translator, node: ast.JoinedStr) -> Expr:
        value, spec = spec_of(node)
        found = FORMAT_SPEC.fullmatch(spec)
        assert found is not None
        return translator.spec_value(translator.expr(value.value), value, found)

    fills = ["", "<", ">", "*<", "0>", "日>"]
    for fill, width in itertools.product(fills, ["", "3", "7"]):
        for name, kinds in {"n": [".0f", ".2f", ",.1f"], "i": ["d"], "s": [""]}.items():
            for kind in kinds:
                if fill and not width or not (width or kind):
                    continue
                # Python rounds a half to even, as $formatNumber does.
                agrees(ast.JoinedStr, whole, f"f'{{{name}:{fill}{width}{kind}}}'")
    for spec in ["05d", "03d", "<05d"]:
        agrees(ast.JoinedStr, whole, f"f'{{i:{spec}}}'")
    for code in ["f'{n:.2f}'", "f'{n:,.0f}'", "f'{i:d}'", "f'{i:04d}'"]:
        agrees(ast.JoinedStr, unpadded, code)
    takes(ast.JoinedStr, whole, "f'{{{}:.1f}}'", only(NUMBER))
    takes(ast.JoinedStr, whole, "f'{{{}:9}}'", only(STRING))


def test_a_string_method_gives_what_python_gives():
    def method(translator: Translator, node: ast.Call) -> Expr:
        assert isinstance(node.func, ast.Attribute)
        return translator.string_method(node, node.func)

    codes = ["s.lower()", "(s + 'Ab').upper()", "s.strip()", "s.split()", "s.split(a)"]
    codes += ["s.split(' ')", "s.replace(a, 'xy')", "s.replace(' ', a, 2)"]
    codes += ["s.replace(a, '', 0)", "s.replace('.', '$1')", "'a.b$'.replace('.', a)"]
    codes += ["s.ljust(6)", "s.rjust(6, a)", "s.ljust(i + 4, '*')", "s.rjust(len(v))"]
    codes += ["s.startswith(a)", "s.endswith(a)", "s.startswith('')", "s.endswith('')"]
    codes += ["a.join(x)", "', '.join(x)", "a.join(s)", "'-'.join([s, a])"]
    codes += [
        "s.endswith('日😀本')",
        "s.startswith('日😀')",
        "s.rjust(0)",
        "s.ljust(i)",
    ]
    for code in codes:
        agrees(ast.Call, method, code)
    for code in ["{}.upper()", "s.split({})", "s.replace({}, a)", "s.endswith({})"]:
        takes(ast.Call, method, code, only(STRING))
    takes(ast.Call, method, "s.ljust({})", only(NUMBER))
    takes(ast.Call, method, "a.join({})", only(ARRAY, STRING))
    rejected(
        ast.Call,
        method,
        {
            "s.split('')": "one character or more",
            "s.split(a, 1)": "no maximum",
            "s.split(sep=a)": "no keyword arguments",
            "s.replace('', a)": "one character or more",
            "s.replace(a, a, -1)": "a whole number of 0 or more",
            "s.ljust(2.5)": "a whole number of 0 or more",
            "s.ljust(2, 'ab')": "one character",
            "s.upper(1)": "upper() is written",
            "s.join()": "join() is written",
        },
    )


def test_an_affix_is_the_part_as_long_as_it():
    affixes = ["", "a", "b ", "日", "😀本", " b a  b "]
    for name, affix in itertools.product(["startswith", "endswith"], affixes):
        for code in [f"s.{name}({affix!r})", f"s.{name}({affix!r} + a)"]:

            def compared(translator: Translator, node: ast.Call, name=name) -> Expr:
                text = translator.bindings["s"]
                return translator.affix(text, node.args[0], name)

            agrees(ast.Call, compared, code)
    # A placeholder has another length once it is replaced.
    made = knowing().affix(expression("$s"), parsed("'${Name}'"), "endswith")
    assert "$length" in made.code


def test_a_dict_method_gives_what_python_gives():
    def method(translator: Translator, node: ast.Call) -> Expr:
        assert isinstance(node.func, ast.Attribute)
        return translator.dict_method(node, node.func)

    for code in ["d.keys()", "d.values()", "{**d, 'k': v}.values()"]:
        agrees(ast.Call, method, code)
    for code in ["d.get('a')", "d.get(a)", "d.get('a', n)", "d.get(a, 'none')"]:
        agrees(ast.Call, method, code)
    for code in ["{}.keys()", "{}.values()", "{}.get('a')"]:
        takes(ast.Call, method, code, only(OBJECT))
    rejected(
        ast.Call,
        method,
        {"d.keys(1)": "keys() is written", "d.get()": "get() is written"},
    )


def test_a_key_is_read_or_the_default_is():
    keys = ["a", "b c", "it's", "`", "日😀", "$x", ""]
    values: list[object] = [None, False, 0, "", [], {}, [1], [[1]], [None], {"a": 1}]
    held: list[dict[str, object]] = [{}, {"other": 1}]
    held += [{key: value} for key in keys for value in values]
    defaults = [None, "None", "n", "[]", "[n]", "'none'", "d", "d.get('other')"]
    given = replace(
        knowing(),
        bindings={
            **knowing().bindings,
            "d": expression("$d", frozenset("d"), type=of(OBJECT), defined=True),
        },
    )
    for key, default in itertools.product(keys, defaults):
        for named, mapping in itertools.product([repr(key), "a"], ["d", "{**d}"]):
            arguments = [parsed(code) for code in [named, default] if code]
            made = given.get(given.expr(parsed(mapping)), arguments)
            assert made.defined
            code = f"{mapping}.get({', '.join(map(ast.unparse, arguments))})"
            for each in held:
                variables: dict[str, object] = {"d": each, "a": key, "n": 5}
                scope = dict(variables)
                exec(f"result = {code}", scope)
                found = testing.evaluate(made.code, variables, {})
                assert same(found, scope["result"]), f"{code} {variables}: {found}"
    # The type is that of a value or of the default.
    for default, kinds in {"None": {NUMBER, NULL}, "s": {NUMBER, STRING}}.items():
        for key in ["'a'", "a"]:
            made = knowing().get(
                knowing().bindings["d"], [parsed(key), parsed(default)]
            )
            assert made.type is not None and made.type.kinds == kinds
    rejects(
        lambda: knowing().get(knowing().bindings["d"], [parsed("n")]),
        "keys are strings",
    )


def test_a_key_that_may_be_missing_is_read_or_nothing_is():
    for key in ["'a'", "a"]:
        made = knowing().got(knowing().bindings["d"], parsed(key))
        for given, name in itertools.product(VALUES["d"][1], "ab"):
            assert isinstance(given, dict)
            read = testing.evaluate(
                f"[{made.code}]", {"d": given, "a": name if key == "a" else "a"}, {}
            )
            name = name if key == "a" else "a"
            assert read == ([given[name]] if name in given else [])


def test_a_key_compared_with_a_value_is_not_tested_for_first():
    given = knowing()
    for code in ["d.get('a')", "d.get(a)", "d.get('a', 1)", "d['a']", "n"]:
        node = parsed(code)
        value = given.expr(node)
        for other in [literal(1), literal("x"), literal(None), given.bindings["n"]]:
            made = given.compared_get(node, value, other)
            plain = other.template in (1, "x") and code in {"d.get('a')", "d.get(a)"}
            assert (made == value) == (not plain)
            for mapping, n in itertools.product([{}, {"a": 1}, {"a": 2}], [1, 2]):
                bound: dict[str, object] = {"d": mapping, "a": "a", "n": n}
                tests = [
                    testing.evaluate(f"({read.code}) = {other.code}", bound, {})
                    for read in (made, value)
                ]
                assert tests[0] == tests[1]


def test_a_list_made_of_a_value_is_the_one_python_makes():
    codes = ["d", "s", "v", "set(v)", "zip(v, x)", "zip(v, x, w)", "set(s)"]
    for code in codes:

        def listed(translator: Translator, node: ast.Call) -> Expr:
            made = translator.listed(node.args[0])
            assert made.type is not None and made.type.kinds == {ARRAY}
            return made

        if "set" in code:
            # Python gives a set in no order.
            given = code.removeprefix("set(").removesuffix(")")
            agrees(ast.Call, listed_once, f"list(dict.fromkeys({given}))")
        else:
            agrees(ast.Call, listed, f"list({code})")
    for size in ["1", "2", "len(v) + 1"]:
        code = f"list(itertools.batched(v, {size}))"
        agrees(ast.Call, Translator.call, code)
    takes(ast.Name, Translator.listed, "{}", only(ARRAY, OBJECT, STRING))
    for code in ["set(v)", "zip(v, x)", "itertools.batched(v, 2)"]:
        node = parsed(code)
        assert isinstance(node, ast.Call)
        assert knowing().made_list(node) == knowing().listed(node)
    for code in ["set()", "zip(v)", "sorted(v)", "f(v)", "set(v, k=1)", "a.set(v)"]:
        node = parsed(code)
        assert isinstance(node, ast.Call)
        assert knowing().made_list(node) is None
    for size in ["0", "-1", "1.5"]:
        node = parsed(f"itertools.batched(v, {size})")
        assert isinstance(node, ast.Call)
        rejects(functools.partial(knowing().made_list, node), "1 or more")


def listed_once(translator: Translator, node: ast.Call) -> Expr:
    """list(dict.fromkeys(x)), which keeps the order, as list(set(x))."""
    (inner,) = node.args
    assert isinstance(inner, ast.Call)
    return translator.listed(ast.Call(ast.Name("set"), inner.args, []))


def test_a_length_is_the_one_python_gives():
    def length(translator: Translator, node: ast.Call) -> Expr:
        return translator.length(node.args[0], translator.expr(node.args[0]))

    for name in "vxwds":
        agrees(ast.Call, length, f"len({name})")
    takes(ast.Call, length, "len({})", only(ARRAY, OBJECT, STRING))


def test_a_number_is_truncated_towards_zero():
    for value in [0, 1, -1, 1.5, -1.5, 0.9, -0.9, 7.0]:
        for number in [expression("$n"), expression("$n + 0"), literal(value)]:
            made = knowing().truncate(number)
            assert testing.evaluate(made.code, {"n": value}, {}) == int(value)
    made = knowing().truncate(expression("$random() * 9 - 4"))
    assert made.code.count("$random") == 1


def test_isinstance_gives_what_python_gives():
    classes = {"str": "str", "float": "(int, float)", "list": "list", "dict": "dict"}
    classes |= {"int": "(int, float)", "(str, list)": "(str, list)"}
    for name, (written, python) in itertools.product("nsvdop", classes.items()):
        node = parsed(f"isinstance({name}, {written})")
        assert isinstance(node, ast.Call)
        made = knowing().isinstance(node)
        for value in VALUES[name][1]:
            scope: dict[str, object] = {name: value}
            exec(f"result = isinstance({name}, {python})", scope)
            found = testing.evaluate(made.code, {name: value}, {})
            assert found is scope["result"]
    for value in [True, 1, "a"]:
        node = parsed("isinstance(o, bool)")
        assert isinstance(node, ast.Call)
        made = knowing().isinstance(node)
        found = testing.evaluate(made.code, {"o": value}, {})
        assert found is isinstance(value, bool)
    rejected(
        ast.Call,
        Translator.isinstance,
        {"isinstance(n)": "a value and a class", "isinstance(n, set)": "takes str"},
    )


def moments(start: float, end: float, seconds: object) -> bool:
    assert isinstance(seconds, (int, float))
    return start - 0.001 <= seconds <= end + 0.001


# Datetimes as they are written, and the milliseconds each is.
DATETIMES: dict[str, Callable[[float], float]] = {
    "datetime.fromtimestamp(n)": lambda n: n * 1000,
    "datetime.fromtimestamp(n) + timedelta(seconds=2)": lambda n: n * 1000 + 2000,
    "timedelta(hours=1) + datetime.fromtimestamp(n)": lambda n: n * 1000 + 3_600_000,
    "datetime.fromtimestamp(n) - timedelta(minutes=n)": lambda n: n * 1000 - n * 60_000,
    "datetime.fromisoformat('1970-01-02T00:00:00Z')": lambda n: 86_400_000,
}


def test_a_datetime_is_the_moment_python_reads():
    seconds = [1, 0, 1_700_000, 2.5]
    for (code, millis), n in itertools.product(DATETIMES.items(), seconds):
        node = parsed(code)
        moment = knowing().datetime_moment(node)
        assert moment is not None
        assert ast.unparse(moment[0]).startswith("datetime.from")
        made = knowing().datetime_millis(node)
        assert made is not None
        assert testing.evaluate(made.code, {"n": n}, {}) == millis(n)
        text = knowing().datetime_string(node)
        assert text is not None and text == knowing().stringified(node)
        written = testing.evaluate(text.code, {"n": n}, {})
        assert isinstance(written, str)
        assert dt.datetime.fromisoformat(written).timestamp() * 1000 == millis(n)
        stamp = parsed(f"({code}).timestamp()")
        assert isinstance(stamp, ast.Call) and isinstance(stamp.func, ast.Attribute)
        made = knowing().timestamp(stamp, stamp.func)
        assert testing.evaluate(made.code, {"n": n}, {}) == millis(n) / 1000
        assert not knowing().timedelta_span(node)
    for code in ["n", "s + a", "timedelta(days=1)", "datetime.now", "datetime(1)"]:
        node = parsed(code)
        assert knowing().datetime_moment(node) is None
        assert knowing().datetime_millis(node) is None
        assert knowing().datetime_string(node) is None
        assert knowing().stringified(node) is None


def test_strftime_writes_what_python_writes_or_is_rejected():
    def written(translator: Translator, code: str) -> Expr:
        node = called(code)
        assert isinstance(node.func, ast.Attribute)
        return translator.strftime(node, node.func)

    # Every directive Python documents, those of C89 and those added to them.
    documented = [*"aAwdbBmyYHIpMSfzZjUWcxX%GuV", ":z"]
    taken = [*"YymdHMSj%"]
    texts = ["", "at", " ", "[", "]", "[[Y]]", "'", '"', "\\", "\n", "日😀", "{", "$1"]
    texts += ["%Y-%m-%dT%H:%M:%SZ", "{%Y", "%%Y", "%%%Y", "Y0001", "[Y0001]"]
    stamps = ["2024-02-29T00:00:00Z", "2024-12-31T23:59:59Z", "1970-01-01T12:30:05Z"]
    stamps += [
        "2000-01-01T09:08:07.999Z",
        "1999-10-10T10:10:10Z",
        "2026-03-01T01:00:00Z",
    ]
    for template in [*(f"%{name}" for name in taken), *texts]:
        made = written(knowing(), f"datetime.fromisoformat(s).strftime({template!r})")
        assert made.type == of(STRING)
        moved = written(
            knowing(),
            "(datetime.fromisoformat(s) + timedelta(days=1, hours=n))"
            f".strftime({template!r})",
        )
        for stamp, n in itertools.product(stamps, [0, 1, -25]):
            moment = dt.datetime.fromisoformat(stamp)
            for read, expected in [
                (made, moment),
                (moved, moment + dt.timedelta(days=1, hours=n)),
            ]:
                found = testing.evaluate(read.code, {"s": stamp, "n": n}, {})
                assert found == expected.strftime(template), (template, stamp)
    for name in {*documented} - {*taken}:
        for template in [f"%{name}", f"%Y %{name}"]:
            code = f"datetime.now().strftime({template!r})"
            rejects(functools.partial(written, knowing(), code), "strftime() takes %Y")
    # The time in UTC, where the text names another time zone.
    made = written(knowing(), "datetime.fromisoformat(s).strftime('%d %H')")
    found = testing.evaluate(made.code, {"s": "2026-01-01T08:00:00+09:00"}, {})
    assert found == "31 23"
    start = dt.datetime.now(dt.UTC)
    made = written(knowing(), "datetime.now().strftime('%Y-%m-%dT%H:%M:%S+00:00')")
    now = testing.evaluate(made.code, {}, {})
    assert isinstance(now, str)
    read = dt.datetime.fromisoformat(now)
    assert start.replace(microsecond=0) <= read <= dt.datetime.now(dt.UTC)
    for code, text in {
        "datetime.now().strftime()": "strftime() is written",
        "datetime.now().strftime('%Y', '%m')": "strftime() is written",
        "datetime.now().strftime(format='%Y')": "strftime() is written",
        "datetime.now().strftime(s)": "is a literal string",
        "datetime.now().strftime(1)": "is a literal string",
        "s.strftime('%Y')": "strftime() is written",
    }.items():
        rejects(functools.partial(written, knowing(), code), text)


def test_the_moment_it_is_now_is_read_where_the_expression_is():
    start = dt.datetime.now(dt.UTC).timestamp()
    node = parsed("datetime.now()")
    assert isinstance(node, ast.Call)
    reads = [
        expression(f"{knowing().millis(node, 'datetime.datetime.now').code} / 1000"),
        expression(
            f"$toMillis({(knowing().stringified(node) or literal('')).code}) / 1000"
        ),
        knowing().call(called("datetime.now().timestamp()")),
        knowing().call(called("time.time()")),
    ]
    found = [testing.evaluate(read.code, {}, {}) for read in reads]
    end = dt.datetime.now(dt.UTC).timestamp()
    assert all(moments(start, end, seconds) for seconds in found)


def called(code: str) -> ast.Call:
    node = parsed(code)
    assert isinstance(node, ast.Call)
    return node


def test_the_milliseconds_of_a_datetime_are_those_python_gives():
    for text in ["1970-01-01T00:00:01Z", "2024-02-29T12:30:00.250+09:00"]:
        made = knowing().millis(
            called("datetime.fromisoformat(s)"), "datetime.datetime.fromisoformat"
        )
        found = testing.evaluate(made.code, {"s": text}, {})
        assert found == dt.datetime.fromisoformat(text).timestamp() * 1000
    target = "datetime.datetime.fromtimestamp"
    takes(ast.Call, lambda t, node: t.millis(node, target), "f({})", only(NUMBER))
    target = "datetime.datetime.fromisoformat"
    takes(ast.Call, lambda t, node: t.millis(node, target), "f({})", only(STRING))


def test_datetimes_are_ordered_as_python_orders_them():
    pair = (
        "datetime.fromtimestamp(n) {} datetime.fromtimestamp(i) + timedelta(seconds=1)"
    )
    for operator in ["==", "!=", "<", "<=", ">", ">="]:
        node = parsed(pair.format(operator))
        assert isinstance(node, ast.Compare)
        made = knowing().compare(node)
        for n, i in itertools.product([1, 2, 3, 4], repeat=2):
            scope: dict[str, object] = {"n": n, "i": i}
            exec(f"result = n {operator} i + 1", scope)
            assert testing.evaluate(made.code, {"n": n, "i": i}, {}) is scope["result"]
        operands = knowing().datetimes_compared(node)
        assert operands(node.left) == knowing().datetime_millis(node.left)
    plain = parsed("n < i")
    assert isinstance(plain, ast.Compare)
    given = knowing()
    assert given.datetimes_compared(plain)(plain.left) == given.expr(plain.left)
    rejected(
        ast.Compare,
        Translator.datetimes_compared,
        {
            "datetime.now() in v": "datetimes are compared with",
            "datetime.now() > n": "n is not a datetime",
        },
    )


def test_a_moment_is_moved_by_every_unit_of_a_span():
    units = ((parsed("n"), 60_000), (parsed("i"), -1000), (parsed("n"), 1))
    for size in range(len(units) + 1):
        for given in itertools.permutations(units, size):
            for counts in [(), ((2, 1000),), ((-1, 86_400_000), (3, 1))]:
                made = knowing().shifted(expression("$m"), (counts, given))
                for n, i in itertools.product([0, 1.5, -2], [2, -3]):
                    values = {"n": n, "i": i}
                    expected = 10 + sum(count * each for count, each in counts)
                    for node, each in given:
                        assert isinstance(node, ast.Name)
                        expected += values[node.id] * each
                    found = testing.evaluate(made.code, {"m": 10, **values}, {})
                    assert found == expected


def test_a_timedelta_spans_what_python_says():
    counts = ["0", "1", "-2", "0.5", "36"]
    units = ["weeks", "days", "hours", "minutes", "seconds", "milliseconds"]
    pairs = itertools.product(itertools.combinations(units, 2), counts, counts)
    for (one, other), first, second in pairs:
        code = f"timedelta({one}={first}, {other}={second})"
        scope: dict[str, object] = {"timedelta": dt.timedelta}
        exec(f"result = {code}", scope)
        expected = scope["result"]
        assert isinstance(expected, dt.timedelta)
        if expected % dt.timedelta(milliseconds=1):
            rejects(
                functools.partial(knowing().timedelta_millis, parsed(code)),
                "is a fraction of one",
            )
            continue
        span = knowing().timedelta_millis(parsed(code))
        assert span is not None
        assert not span[1]
        total = sum(count * each for count, each in span[0])
        assert total == expected / dt.timedelta(milliseconds=1)
        seconds = called(f"{code}.total_seconds()")
        assert isinstance(seconds.func, ast.Attribute)
        made = knowing().total_seconds(seconds, seconds.func)
        assert testing.evaluate(made.code, {}, {}) == expected.total_seconds()
        assert knowing().timedelta_span(parsed(code))
    for code in ["n", "s + a", "f(days=1)", "datetime.now()"]:
        assert knowing().timedelta_millis(parsed(code)) is None
        assert not knowing().timedelta_span(parsed(code))
    unimported = replace(knowing(), names={})
    rejects(
        lambda: unimported.timedelta_millis(parsed("timedelta(days=1)")),
        "is not imported",
    )
    rejected(
        ast.Call,
        Translator.timedelta_millis,
        {
            "timedelta(1)": "takes its units by name",
            "timedelta(microseconds=1)": "no microseconds",
            "timedelta(years=1)": "timedelta takes weeks",
            "timedelta(**d)": "timedelta takes weeks",
            "timedelta(days=9999999999)": "longer than a timedelta holds",
        },
    )


def test_the_seconds_between_two_datetimes_are_those_python_gives():
    def seconds(translator: Translator, node: ast.Call) -> Expr:
        assert isinstance(node.func, ast.Attribute)
        return translator.total_seconds(node, node.func)

    between = "datetime.fromtimestamp(n + 9) - datetime.fromtimestamp(i)"
    assert knowing().timedelta_span(parsed(between))
    agrees(ast.Call, seconds, f"({between}).total_seconds()")
    agrees(ast.Call, seconds, "timedelta(minutes=n, seconds=i).total_seconds()")
    rejected(
        ast.Call,
        seconds,
        {
            "n.total_seconds()": "total_seconds() is written",
            "(n - i).total_seconds()": "total_seconds() is written",
            "timedelta(days=1).total_seconds(1)": "total_seconds() is written",
        },
    )


def test_a_timestamp_is_read_of_a_datetime_alone():
    def timestamp(translator: Translator, node: ast.Call) -> Expr:
        assert isinstance(node.func, ast.Attribute)
        return translator.timestamp(node, node.func)

    rejected(
        ast.Call,
        timestamp,
        {
            "n.timestamp()": "timestamp() is written",
            "datetime.now().timestamp(1)": "timestamp() is written",
            "datetime.now(1).timestamp()": "write datetime.now()",
            "datetime.fromtimestamp(s).timestamp()": "takes numbers",
        },
    )


def test_a_uuid_is_text_of_its_own_each_time():
    made = knowing().stringified(parsed("uuid.uuid4()"))
    assert made is not None and made.volatile
    first, second = (testing.evaluate(made.code, {}, {}) for _ in range(2))
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", first)
    assert first != second
    assert knowing().stringified(parsed("uuid.uuid4(1)")) is None


def test_a_range_is_the_numbers_python_gives():
    parts = ["0", "3", "-2", "len(v)", "i"]
    for code in [f"range({stop})" for stop in parts]:
        agrees(ast.Call, Translator.range_list, code)
    for start, stop, step in itertools.product(parts, parts, ["1", "2", "-1", "-3"]):
        code = f"range({start}, {stop}, {step})"
        agrees(ast.Call, Translator.range_list, code)
        first, last, by = knowing().range_arguments(called(code))
        wanted = [knowing().expr(parsed(part)) for part in (start, stop, step)]
        assert [first, last, by] == wanted
    assert knowing().range_arguments(called("range(n)")) == (
        literal(0),
        knowing().bindings["n"],
        literal(1),
    )
    takes(ast.Call, Translator.range_arguments, "range({}, 1)", only(NUMBER))
    rejected(
        ast.Call,
        Translator.range_arguments,
        {
            "range()": "range takes a stop",
            "range(1, 2, 3, 4)": "range takes a stop",
            "range(1, 2, 0)": "nonzero whole number",
            "range(1, 2, n)": "nonzero whole number",
            "range(1, 2, 0.5)": "nonzero whole number",
        },
    )


def test_a_sorted_list_is_in_the_order_python_gives():
    keys = ["y", "-y", "y * y", "n - y", "[1, y][1]", "d.get(str(y), y)"]
    for key, reverse in itertools.product(keys, ["", ", reverse=True"]):
        agrees(ast.Call, Translator.ordered, f"sorted(v, key=lambda y: {key}{reverse})")
    for code in ["sorted(v)", "sorted(x)", "sorted(d)", "sorted(v, reverse=True)"]:
        agrees(ast.Call, Translator.ordered, code)
    # The names the comparison would take are those of the item and the key.
    for code in ["sorted(v, key=lambda b: b + n)", "sorted(x, key=lambda y: y + a)"]:
        agrees(ast.Call, Translator.ordered, code)
    rejected(
        ast.Call,
        Translator.ordered,
        {
            "sorted()": "one argument",
            "sorted(v, reverse=t)": "reverse=True or reverse=False",
            "sorted(w)": "orders numbers or strings",
            "sorted(v, key=len)": "a lambda of one item",
            "sorted(v, key=lambda y, z: y)": "a lambda of one item",
            "sorted(v, key=lambda y=1: y)": "a lambda of one item",
            "sorted(w, key=lambda y: y)": "orders numbers and strings",
        },
    )


def test_the_order_of_two_items_is_that_of_their_keys():
    items = [0, 1, 2, -3]
    for source, descending in itertools.product(["$v", "$a", "$b"], [False, True]):
        given = expression(source, frozenset({source[1:]}), type=NUMBERS)
        key = parsed("lambda y: y * y - i")
        made = knowing().comparator(given, key, "sorted", descending)
        for one, other in itertools.product(items, repeat=2):
            found = testing.evaluate(
                f"({made.code})({one}, {other})".replace("(-", "(0 - "), {"i": 2}, {}
            )
            keys = (one * one, other * other)
            assert found is (keys[0] < keys[1] if descending else keys[0] > keys[1])


def test_the_largest_and_smallest_by_a_key_are_those_python_gives():
    def extreme(translator: Translator, node: ast.Call) -> Expr:
        assert isinstance(node.func, ast.Name)
        return translator.extreme(node, node.func.id)

    for name in ["max", "min"]:
        for code in ["(v, key=lambda y: -y)", "(n, i, 1, key=lambda y: y * y)"]:
            agrees(ast.Call, extreme, name + code)
        rejected(
            ast.Call,
            extreme,
            {
                f"{name}(key=lambda y: y)": f"{name}() is written",
                f"{name}(v, default=1)": f"{name}() takes key=",
            },
        )


def test_items_with_the_same_key_are_read_in_the_order_they_came():
    for source in ["w", "[[1, 2], [2], [1], [2, 1]]"]:
        for key in ["len(y)", "len(y) % 2", "1"]:
            for call in [
                "sorted({})",
                "sorted({}, reverse=True)",
                "max({})",
                "min({})",
            ]:
                code = call.replace("{}", f"{source}, key=lambda y: {key}")
                agrees(ast.Call, Translator.call, code)


def test_a_function_of_math_gives_what_python_gives():
    for target in MATH_FUNCTIONS:
        translate = functools.partial(
            lambda target, t, node: t.math_function(node, target), target
        )
        if target == "random.random":
            made = translate(knowing(), called("random.random()"))
            found = testing.evaluate(made.code, {}, {})
            assert isinstance(found, float) and 0 <= found < 1
            rejected(ast.Call, translate, {"f(1)": "takes no arguments"})
            continue
        for argument in ["n * n", "2.5", "len(v)"]:
            agrees(ast.Call, translate, f"{target}({argument})")
        takes(ast.Call, translate, "f({})", only(NUMBER))
        rejected(ast.Call, translate, {"f()": "takes one number", "f(1, 2)": "one"})


def test_the_numbers_of_a_list_are_numbers():
    for name in ["sum", "max", "min"]:
        translate = functools.partial(lambda name, t, node: t.numbers(node, name), name)
        agrees(ast.expr, translate, "v")
        agrees(ast.expr, translate, "[n, i]")
        rejected(
            ast.expr,
            translate,
            {
                "x": "takes numbers here",
                "w": "takes numbers here",
                "n": "takes a list of numbers",
                "d": "takes a list of numbers",
            },
        )


def test_json_text_is_read_and_written_as_python_does():
    for name, (_, values) in VALUES.items():
        for given in values:
            made = knowing().json_dumps(called(f"json.dumps({name})"))
            text = testing.evaluate(made.code, {name: given}, {})
            assert text == json.dumps(given, ensure_ascii=False, separators=(",", ":"))
            back = knowing().json_loads(called("json.loads(s)"))
            assert same(testing.evaluate(back.code, {"s": text}, {}), given)
            if name in "sa":
                continue
            made = knowing().json_dumps(called(f"json.dumps({name}, indent=2)"))
            text = testing.evaluate(made.code, {name: given}, {})
            assert text == json.dumps(given, ensure_ascii=False, indent=2)
    takes(ast.Call, Translator.json_loads, "json.loads({})", only(STRING))
    rejected(ast.Call, Translator.json_loads, {"f()": "one string", "f(s, k=1)": "one"})
    rejected(
        ast.Call,
        Translator.json_dumps,
        {
            "f()": "takes one value",
            "f(d, indent=4)": "takes one value",
            "f(d, sort_keys=True)": "takes one value",
            "f(s, indent=2)": "known not to be a string",
        },
    )


def test_a_hash_is_the_one_python_gives():
    def digest(translator: Translator, node: ast.Call) -> Expr:
        assert isinstance(node.func, ast.Attribute)
        return translator.hexdigest(node, node.func)

    for target in HASHES:
        agrees(ast.Call, digest, f"{target}((s + a).encode()).hexdigest()")
    takes(ast.Call, digest, "hashlib.md5({}.encode()).hexdigest()", only(STRING))
    written = "hexdigest() is written"
    rejected(
        ast.Call,
        digest,
        dict.fromkeys(
            [
                "s.hexdigest()",
                "hashlib.md5(s).hexdigest()",
                "hashlib.md5(s.encode('x')).hexdigest()",
                "hashlib.blake2b(s.encode()).hexdigest()",
                "hashlib.md5(s.encode()).hexdigest(1)",
            ],
            written,
        ),
    )
    node = called("hashlib.md5(s.encode()).hexdigest()")
    rejects(lambda: digest(replace(knowing(), names={}), node), "is not imported")


def test_base64_text_is_the_one_python_gives():
    def decoded(translator: Translator, node: ast.Call) -> Expr:
        assert isinstance(node.func, ast.Attribute)
        return translator.decoded(node, node.func)

    encode = "base64.b64encode((s + a).encode()).decode()"
    agrees(ast.Call, decoded, encode)
    agrees(ast.Call, decoded, f"base64.b64decode({encode}).decode()")
    takes(ast.Call, decoded, "base64.b64decode({}).decode()", only(STRING))
    takes(ast.Call, decoded, "base64.b64encode({}.encode()).decode()", only(STRING))
    written = "is written base64.b64encode(s.encode()).decode()"
    rejected(
        ast.Call,
        decoded,
        {
            "s.decode()": written,
            "f(s).decode()": written,
            "base64.b64decode(s).decode('x')": written,
            "base64.b64encode(s).decode()": written,
        },
    )
    node = called("base64.b64decode(s).decode()")
    rejects(lambda: decoded(replace(knowing(), names={}), node), "is not imported")


def test_the_name_of_a_caught_error_is_read_from_its_output():
    caught = replace(knowing().bindings["n"], type=ERROR_OUTPUT)
    given = knowing().binding({"e": replace(caught, code="$e")})
    made = given.error_name(called("type(e)"))
    for name in ["ValueError", "States.Timeout"]:
        output = {"Error": name, "Cause": "why"}
        assert testing.evaluate(made.code, {"e": output}, {}) == name
    takes(ast.Call, Translator.error_name, "type({})", lambda kinds: False)
    rejected(ast.Call, Translator.error_name, {"type()": "one argument"})


def test_a_written_expression_reads_the_variables_nothing_around_it_binds():
    # The n of the source is written $n_val, so $n is no variable of its own.
    given = replace(knowing(), spellings={"n": "n_val"})
    # What each part reads of the variables, under the names of the source.
    parts = {
        "1": set(),
        "$n_val": {"n"},
        "$i": {"i"},
        "$d.a": {"d"},
        "d.i": set(),
        "$v[$i > 0]": {"v", "i"},
        "$sum($v)": {"v"},
        "$states.context.i": set(),
    }
    machine = set(VALUES)
    for codes in itertools.product(parts, repeat=2):
        written = f"[{', '.join(codes)}]"
        reads = set[str]().union(*(parts[code] for code in codes))
        for size in range(3):
            for bound in itertools.combinations(["n_val", "i", "v"], size):
                names = {"n" if name == "n_val" else name for name in bound}
                found = given.variables(written, [*bound])
                assert found & machine == reads - names
                # What a comprehension around it binds hides it as well.
                inside = replace(given, inner=bound)
                assert inside.variables(written, []) == found
    assert "n" not in given.variables("$n", [])
    assert "n" in knowing().variables("$n", [])
    assert replace(knowing(), bindings={}).variables("$日本", []) == {"日本"}


def test_a_name_of_sfnx_is_imported_before_it_is_used():
    for name in ["task", "wait", "parallel"]:
        check = functools.partial(knowing().check_import, ast.Name(name))
        rejects(check, f"write from sfnx import {name}")
        imported = replace(knowing(), names={name: f"sfnx.{name}"})
        imported.check_import(ast.Name(name))
        defined = replace(knowing(), is_function=lambda other, name=name: other == name)
        defined.check_import(ast.Name(name))
    knowing().check_import(ast.Name("other"))


def test_a_call_gives_what_python_gives():
    codes = ["len(v)", "float(str(i))", "int(n)", "int('12')", "str(i)", "str(s)"]
    codes += ["bool(v)", "bool(s)", "abs(n)", "round(n)", "round(n / 3, 2)", "sum(v)"]
    codes += ["max(v)", "min(v)", "max(n, i)", "min(n, i, 1)", "all(v)", "any(v)"]
    codes += ["list(range(3))", "sorted(v)", "list(d)", "list(s)", "list(reversed(v))"]
    codes += ["isinstance(o, list)", "s.upper()", "d.get('a')", "json.loads('[1]')"]
    codes += ["math.floor(n)", "unquote('a%20b+c')", "unquote_plus('a%20b+c')"]
    codes += [
        "max(v, key=lambda y: -y)",
        "sum(y for y in v)",
        "timedelta(days=1).total_seconds()",
    ]
    codes += [
        "hashlib.md5(s.encode()).hexdigest()",
        "datetime.fromtimestamp(i).timestamp()",
    ]
    codes += ["base64.b64decode('YQ==').decode()"]
    for code in codes:
        agrees(ast.Call, Translator.call, code)
    for name in ["abs", "round", "math.sqrt"]:
        takes(ast.Call, Translator.call, f"{name}({{}})", only(NUMBER))
    takes(ast.Call, Translator.call, "unquote({})", only(STRING))
    rejected(
        ast.Call,
        Translator.call,
        {f"{name}()": f"{name}() is written" for name in NUMBER_FUNCTIONS}
        | {
            "len(v, v)": "takes one argument",
            "len(v, k=1)": "no keyword arguments",
            "set(v)": "list(set(items))",
            "dict(v)": "declare the type instead",
            "enumerate(v)": "only for a for loop",
            "zip(v, v)": "list(zip(a, b))",
            "print(v)": "print()",
            "unknown(v)": "calling unknown() is not supported",
            "s.unknown()": "s.unknown() is not supported",
            "d.items()": "two variables",
            "uuid.uuid4()": "str(uuid.uuid4())",
            "datetime.now()": "is a datetime object",
            "timedelta(days=1)": "is a timedelta object",
            "hashlib.md5(s)": "is a hash object",
            "base64.b64decode(s)": "is bytes",
            "itertools.batched(v, 2)": "list(itertools.batched(items, n))",
            "time.time(1)": "takes no arguments",
            "task('a')": "task is not imported",
        },
    )


def test_a_function_called_reads_its_arguments_once_and_the_machine():
    given = replace(
        knowing(),
        is_function=lambda name: name == "f",
        returned=lambda call, bindings: (
            parsed("[p, p, n]"),
            {"p": call.args[0]},
        ),
    )
    for value in ["i", "i + 1", "v", "[n for y in v]"]:
        node = called(f"f({value})")
        made = given.inlined(node, "f")
        inside = given.within({"n": of(STRING)}).inlined(called("f(i)"), "f")
        for i in [1, 2]:
            scope: dict[str, object] = {"i": i, "n": 5, "v": [7]}
            exec(f"p = {value}\nresult = [p, p, n]", scope)
            bound = {"i": i, "n": 5, "v": [7]}
            assert testing.evaluate(made.code, bound, {}) == scope["result"]
            assert testing.evaluate(inside.code, bound, {}) == [i, i, 5]
    made = given.inlined(called("f(random.random())"), "f")
    found = testing.evaluate(made.code, {"n": 5}, {})
    assert isinstance(found, list) and found[0] == found[1]
    again = given.calling("f", {})
    rejects(lambda: again.inlined(called("f(1)"), "f"), "f() calls itself")
    assert again.bindings == given.bindings and not again.hidden
    assert given.calling("f", {"n": literal(1)}).bindings["n"] == literal(1)


def test_a_field_of_the_context_is_one_it_has_and_can_be_read_here():
    for parent, readable in itertools.product(CONTEXT_OBJECTS, [False, True]):
        given = replace(knowing(), token_readable=readable)
        for name, _ in parent.fields or ():
            read = functools.partial(
                given.context_field, parsed(repr(name)), parent, name
            )
            if parent == CONTEXT and name == "Map":
                rejects(read, "Map.Item is readable only where")
            elif parent == CONTEXT and name == "Task" and not readable:
                rejects(read, "the task token exists only in the arguments")
            else:
                read()
            rejects(
                functools.partial(
                    given.context_field, parsed("'k'"), parent, name + "s"
                ),
                f"did you mean {name}?",
            )


def test_a_parameter_hides_nothing_the_function_reads():
    pool = [expression(f"${name} + 1", frozenset({name})) for name in ("i", "v", "i2")]
    for size in range(len(pool) + 1):
        for reads in itertools.combinations(pool, size):
            for base in ["i", "v", "q"]:
                name = knowing().parameter(base, [*reads])
                assert name.startswith(base)
                assert not any(name in read.variables for read in reads)


def test_a_task_takes_its_arguments_and_options():
    call = called("task('arn')")
    called_api = Integration("optimized", "Invoke", required=frozenset({"A"}))
    waiting = replace(called_api, pattern=".waitForTaskToken")
    options = {"timeout": "9", "heartbeat": "n", "role": "s", "retry": "[]"}
    for size in range(len(options) + 1):
        for names in itertools.combinations(options, size):
            keywords = [ast.keyword(name, parsed(options[name])) for name in names]
            for code, api in [
                ("{'A': n}", called_api),
                ("{'A': jsonata('$states.context.Task.Token')}", waiting),
            ]:
                arguments, taken = knowing().task_arguments(
                    call, api, parsed(code), keywords
                )
                assert arguments == knowing().expr(parsed(code))
                # The statement reads retry.
                assert taken == {
                    name: knowing().expr(parsed(options[name]))
                    for name in names
                    if name != "retry"
                }

    def given(
        code: str | None, api: Integration = called_api, **keywords: str
    ) -> Callable[[], object]:
        return functools.partial(
            knowing().task_arguments,
            call,
            api,
            None if code is None else parsed(code),
            [ast.keyword(name, parsed(value)) for name, value in keywords.items()],
        )

    rejects(given(None), "Invoke needs A")
    rejects(given("{}"), "A")
    rejects(given("{'A': n}", waiting), "waits for its token to come back")
    rejects(given("{'A': n}", timeouts="1"), "task takes timeout=")
    rejects(given("{'A': n}", timeout="5", heartbeat="5"), "shorter than timeout")
    for kind in ["activity", "http"]:
        plain = Integration(kind, "Do")
        rejects(given(None, plain, role="s"), "not to activities or HTTP Tasks")


def test_the_state_of_a_task_holds_what_it_is_given():
    call = called("task('arn')")
    fields = {"timeout": "TimeoutSeconds", "heartbeat": "HeartbeatSeconds"}
    values = {"timeout": "9", "heartbeat": "n", "role": "s"}
    for kind, code in itertools.product(
        ["sdk", "optimized", "activity"], [None, "{'k': n}"]
    ):
        api = Integration(kind, "Do", result=of(OBJECT))
        for size in range(len(values) + 1):
            for names in itertools.combinations(values, size):
                if kind == "activity" and "role" in names:
                    continue
                made = knowing().task_state(
                    call,
                    "arn:x",
                    api,
                    None if code is None else parsed(code),
                    [ast.keyword(name, parsed(values[name])) for name in names],
                )
                state = dict(made.state)
                assert (made.node, made.name) == (call, "Do")
                assert (made.retry, made.type) == (None, of(OBJECT))
                assert state.pop("Type") == "Task"
                assert state.pop("Resource") == "arn:x"
                if code is not None:
                    assert state.pop("Arguments") == knowing().expr(parsed(code))
                elif kind != "activity":
                    assert state.pop("Arguments") == {}
                for name in names:
                    value = knowing().expr(parsed(values[name]))
                    if name == "role":
                        assert state.pop("Credentials") == {"RoleArn": value}
                    else:
                        assert state.pop(fields[name]) == value
                assert not state


def test_a_state_of_other_functions_is_the_one_composed_with_its_retry():
    asked: list[tuple[Translator, ast.Call, str]] = []

    def compose(
        translator: Translator, call: ast.Call, kind: str
    ) -> tuple[dict[str, object], Type | None]:
        asked.append((translator, call, kind))
        return {"Type": kind}, results[kind]

    results = {"parallel": NUMBERS, "inline_map": STRINGS, "distributed_map": None}
    names = {"parallel": "parallel", "inline_map": "map", "distributed_map": "map"}
    translator = replace(knowing(), compose=compose)
    for kind, retry in itertools.product(results, [None, "[r]"]):
        call = called(f"{kind}(f, v{'' if retry is None else f', retry={retry}'})")
        made = translator.composed_call(call, kind)
        assert asked.pop() == (translator, call, kind)
        assert not asked
        assert (made.node, made.name) == (call, names[kind])
        assert (made.state, made.type) == ({"Type": kind}, results[kind])
        assert (made.retry and ast.unparse(made.retry)) == retry
