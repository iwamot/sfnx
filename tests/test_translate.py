"""Each function beside the Translator class, and the methods of it that only
read what they are given, over values built in full. What a
function writes as JSONata is evaluated, and compared with what Python gives."""

import ast
import functools
import itertools
import operator
import re
from collections.abc import Callable
from dataclasses import fields as fields_of
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from sfnx import testing, translate
from sfnx.diagnostics import CompileError
from sfnx.expressions import Expr, expression, literal
from sfnx.integrations import HTTP_METHODS, Integration
from sfnx.jsontypes import (
    ARRAY,
    BOOLEAN,
    ERROR_OUTPUT,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    of,
    union,
)
from sfnx.translate import (
    CLASSES,
    DIRECTIVES,
    FORMAT_SPEC,
    MAX_SECONDS,
    MODULE_IMPORTS,
    TIMEDELTA_UNITS,
    UNPICTURED,
    Bound,
    Runs,
    Span,
    StateCall,
    StatePlace,
    Translator,
    as_fstring,
    called_target,
    check_arguments,
    check_fields,
    check_role,
    check_seconds,
    collapsed,
    conjunction,
    consumed,
    counted,
    difference,
    direct_call,
    formatting,
    function,
    integration_pattern,
    joined,
    keys_of,
    known_text,
    may_be_list,
    named,
    number_picture,
    offset,
    operation_arguments,
    parenthesized,
    picture,
    reads_token,
    retry_option,
    reversed_value,
    settled,
    several,
    shifted,
    signed,
    spelled,
    spoken,
    state_function,
    state_kind,
    sum_of,
    text,
    unit,
    unknown,
    unpacked,
    unpacking,
    unused,
    whole_number,
    written,
    written_kind,
    written_number,
    written_spec,
    written_text,
    written_unit,
)

SCALARS: list[object] = [None, True, False, 0, 1, -7, 2**53, 2.5, "", "a", "{% a %}"]
SCALARS += ["${Name}", 'it\'s "x"']


def parsed(code: str) -> ast.expr:
    return ast.parse(code, mode="eval").body


def called(code: str) -> ast.Call:
    node = parsed(code)
    assert isinstance(node, ast.Call)
    return node


def string_node(value: str) -> ast.Constant:
    node = parsed(repr(value))
    assert isinstance(node, ast.Constant)
    return node


def value_of(value: Expr, **variables: object) -> object:
    return testing.evaluate(value.code, variables, {})


def number_of(value: Expr, **variables: object) -> float:
    found = value_of(value, **variables)
    assert isinstance(found, (int, float))
    return float(found)


def rejects(call: Callable[[], object], text: str) -> None:
    with pytest.raises(CompileError, match=re.escape(text)):
        call()


@pytest.mark.parametrize(
    "code, expected",
    [
        ("$a + $b", True),
        ("$sum($xs)", False),
        ("$string($a)", True),
        ("$uuid()", False),
        ("$now()", False),
        ("$millis() + $a", False),
        ("$random()", False),
        ("$eval($a)", False),
        ("$states.input", False),
        ("$map([$a], function($v) { $v + $a })", True),
        ("$map([$a], function($t) { $t + $a })", False),
        ("($v := $a; $v + 1)", True),
        ("($t := $a; $t + 1)", False),
        ("$map([$a], $string)", True),
        ("$c", False),
        ("'$5' & $a", False),
        ("'costs $' & $a", False),
        ("'$$' & $a", False),
        ("$a.b ~> $uppercase", True),
        ("1 + 1", True),
        ("$replace($a, /-|:|\\s/, '')", True),
        ("$uppercase ($a)", True),
        ("($v := $a & 'x'; $v)", True),
        ("($t := 1; $t)", False),
        ("$ + 1", False),
        ("$$.a", False),
        ("($f := $millis; $f())", False),
        ("/^a$/i($a)", False),
        ("'$x' & $a", False),
    ],
)
def test_hand_written_code_is_settled_where_it_reads_only_what_is_bound(code, expected):
    """t is a variable of the definition, a and b are bound for the code."""
    bound, variables = {"a", "b"}, {"t"}
    assert settled(code, bound, variables) is expected
    assert (bound, variables) == ({"a", "b"}, {"t"})


def test_an_unknown_type_is_asked_for_where_it_can_be_written():
    for hint, purpose in itertools.product(["float", "list"], ["+ adds", "len counts"]):
        for code in ["x", "x['k']", "f(x)"]:
            for parameter in [True, False]:
                found = unknown(parsed(code), hint, purpose, parameter)
                assert found.startswith(
                    f"{purpose}, so the type of {code} must be known"
                )
                if parameter:
                    assert found.endswith(f"def ...({code}: {hint})")
                elif code == "x":
                    assert found.endswith(f"assigned: x: {hint} = ...")
                else:
                    assert found.endswith(f"first: value: {hint} = {code}")


def test_a_written_choice_suggests_the_type_of_its_first_literal():
    kinds = {"x": None, "1": None, "[]": "list", "[y for y in x]": "list"}
    kinds |= {"''": "str", "f'{x}'": "str", "None": None}
    for one, other in itertools.product(kinds, repeat=2):
        expected = kinds[one] or kinds[other]
        assert written_kind(parsed(f"{one} or {other}")) == expected
        assert written_kind(parsed(f"{one} if x else {other}")) == expected
        assert written_kind(parsed(one)) is None


def test_a_called_function_is_named_in_the_line_to_write():
    for name in ["f", "charge_card"]:
        found = direct_call(name)
        assert found.startswith(f"{name}() ") and f"result = {name}(...)" in found


def test_a_value_of_several_types_is_narrowed_by_name():
    for one, other in itertools.permutations([STRING, NUMBER, NULL, ARRAY], 2):
        kind = union(of(one), of(other))
        assert kind is not None
        found = several(parsed("x['k']"), kind)
        names = " | ".join(sorted([one, other]))
        assert found.startswith(f"x['k'] may be {names};")
        assert "isinstance(x['k'], ...)" in found


PIECES = ["%s", "%d", "%i", "%%", "a", " {b} ", "'", "%x", "%"]


def test_an_fstring_writes_what_percent_formatting_writes():
    """Every template of up to three pieces, with up to three values."""
    for size, count in itertools.product(range(4), repeat=2):
        for pieces in itertools.product(PIECES, repeat=size):
            template = "".join(pieces)
            values = list(range(3, 3 + count))
            nodes = [parsed(str(value)) for value in values]
            found = as_fstring(template, nodes)
            taken = re.findall(r"%(.?)", template)
            fits = all(kind in {"s", "d", "i", "%"} for kind in taken)
            if not fits or sum(kind != "%" for kind in taken) != count:
                assert found is None
                continue
            assert found is not None
            assert eval_fstring(found) == template % tuple(values)


def eval_fstring(code: str) -> str:
    """An f-string of numbers and text, put together from its syntax tree."""
    node = parsed(code)
    assert isinstance(node, ast.JoinedStr)
    parts = []
    for piece in node.values:
        held = piece.value if isinstance(piece, ast.FormattedValue) else piece
        assert isinstance(held, ast.Constant)
        parts.append(str(held.value))
    return "".join(parts)


@pytest.mark.parametrize(
    "template, right, advice",
    [
        ("%s", "x", "f'{x}'"),
        ("%s-%d", "(x, y)", "f'{x}-{y}'"),
        ("%s", "(x, y)", 'such as f"{n} items"'),
        ("%.2f", "x", 'such as f"{n} items"'),
    ],
)
def test_percent_formatting_is_answered_with_an_fstring(template, right, advice):
    found = formatting(template, parsed(right))
    assert found.startswith("old-style % formatting is not supported; ")
    assert found.endswith(advice)


def test_a_generator_given_whole_is_read_as_a_list():
    for name, inner in itertools.product(["sum", "sorted"], ["x for x in xs if x"]):
        for rest in ["", ", key=k"]:
            node = called(f"{name}(({inner}){rest})")
            before = ast.dump(node)
            assert ast.unparse(consumed(node)) == f"{name}([{inner}]{rest})"
            assert ast.dump(node) == before
        for other in [f"{name}(xs)", f"{name}()", f"{name}(({inner}), 1)"]:
            node = called(other)
            assert consumed(node) is node


ITERABLES = {
    "enumerate(xs)": "enumerate",
    "zip(a, b)": "zip",
    "d.items()": "items",
    "d.keys()": None,
    "d.zip()": None,
    "range(3)": None,
    "xs": None,
    "enumerate": None,
    "d.items": None,
}


def test_two_loop_variables_come_from_enumerate_zip_or_items():
    for code, expected in ITERABLES.items():
        assert unpacked(parsed(code)) == expected


def test_enumerate_and_zip_are_what_unpacking_names():
    for code, expected in ITERABLES.items():
        assert unpacking(parsed(code)) is (expected in {"enumerate", "zip"})


def test_a_narrowing_test_says_the_variable_and_its_types():
    for one, other in itertools.product(CLASSES, repeat=2):
        kinds = frozenset({CLASSES[one], CLASSES[other]})
        assert translate.tested(parsed(f"isinstance(x, ({one}, {other}))")) == (
            "x",
            kinds,
        )
        assert translate.tested(parsed(f"isinstance(x, {one})")) == (
            "x",
            {CLASSES[one]},
        )
    for code in ["x is None", "x is not None"]:
        assert translate.tested(parsed(code)) == ("x", frozenset({NULL}))
    others = ["x == None", "x is y", "x is True", "x['k'] is None", "x is None is None"]
    others += ["isinstance(x['k'], str)", "x", "f(x, str)", "not x"]
    for code in others:
        assert translate.tested(parsed(code)) == (None, frozenset())


def fields(**held: Type | None) -> Type:
    return Type(frozenset({OBJECT}), fields=tuple(held.items()))


PAY = Integration(
    "sdk",
    "pay",
    required=frozenset({"Id"}),
    allowed=frozenset({"Id", "Item", "Tags"}),
    arguments=fields(
        Id=of(STRING), Item=fields(Size=of(NUMBER)), Tags=of(ARRAY, fields(Key=None))
    ),
)


def test_written_arguments_are_checked_against_the_api():
    accepted = ["x", "{'Id': 1}", "{**x}", "{'Tags': [], **x}", "{'Id': 1, 'Item': x}"]
    accepted += ["{'Id': 1, 'Item': {'Size': 1}, 'Tags': [{'Key': {'a': 1}}, x]}"]
    for code in accepted:
        check_arguments(parsed(code), PAY)
    rejected = {
        "{}": "pay needs Id in the arguments",
        "{'Item': x}": "pay needs Id in the arguments",
        "{'id': 1}": "pay has no argument id; did you mean Id?",
        "{'Id': 1, 'zzz': 1}": "pay has no argument zzz",
        "{'zzz': 1, **x}": "pay has no argument zzz",
        "{'Id': 1, 'Item': {'size': 1}}": "no field size here; did you mean Size?",
        "{'Id': 1, 'Tags': [x, {'Keys': 1}]}": "no field Keys here; did you mean Key?",
    }
    for code, message in rejected.items():
        rejects(lambda code=code: check_arguments(parsed(code), PAY), message)
    # Keys that cannot be checked are left to Step Functions.
    check_arguments(parsed("{'any': {'thing': 1}}"), Integration("activity", "a"))


def test_an_http_task_names_its_connection_and_a_method_there_is():
    http = Integration("http", "invoke", required=frozenset({"ApiEndpoint", "Method"}))
    for method, connection in itertools.product(
        [*sorted(HTTP_METHODS), "FETCH", "get"],
        ["Authentication", "InvocationConfig", ""],
    ):
        code = f"{{'ApiEndpoint': x, 'Method': '{method}', '{connection}': x}}"
        if not connection:
            rejects(
                lambda c=code: check_arguments(parsed(c), http), "needs a connection"
            )
        elif method not in HTTP_METHODS:
            rejects(lambda c=code: check_arguments(parsed(c), http), "Method is one of")
        else:
            check_arguments(parsed(code), http)
    check_arguments(
        parsed("{'ApiEndpoint': x, 'Method': m, 'Authentication': x}"), http
    )


def test_a_field_is_checked_at_every_depth_its_shape_has():
    """The key b, under each nesting of lists, maps and structures of up to
    three."""
    wraps: list[tuple[Callable[[Type], Type], str]] = [
        (lambda kind: of(ARRAY, items=kind), "[{}]"),
        (lambda kind: of(OBJECT, values=kind), "{{'any': {}}}"),
        (lambda kind: fields(K=kind), "{{'K': {}}}"),
    ]
    for size in range(4):
        for picked in itertools.product(wraps, repeat=size):
            shape, good, bad = fields(Best=None), "{'Best': 1}", "{'best': 1}"
            for wrap, written_as in picked:
                shape = wrap(shape)
                good, bad = written_as.format(good), written_as.format(bad)
            check_fields(parsed(good), shape, PAY)
            check_fields(parsed("x"), shape, PAY)
            check_fields(parsed(bad), None, PAY)
            message = "pay has no field best here; did you mean Best?"
            rejects(lambda b=bad, s=shape: check_fields(parsed(b), s, PAY), message)


def test_a_hint_is_the_name_of_the_same_letters_or_the_closest():
    known = ["DBInstanceIdentifier", "DBInstanceClass", "Tags"]
    for name in known:
        for key in [name.lower(), name.upper(), name.title()]:
            assert spelled(key, iter(known)) == f"; did you mean {name}?"
    assert spelled("Tag", known) == "; did you mean Tags?"
    assert spelled("zzz", known) == spelled("Tags", []) == ""


def test_seconds_are_whole_numbers_in_range_or_numbers_known_later():
    node = called("wait(1)")
    for number in [1, 60, MAX_SECONDS]:
        check_seconds(node, "timeout", literal(number))
    for number in [0, -1, MAX_SECONDS + 1, 1.5, 1.0]:
        rejects(
            lambda n=number: check_seconds(node, "timeout", literal(n)),
            "timeout is whole seconds from 1 to 99,999,999",
        )
    for kind in [None, of(NUMBER)]:
        check_seconds(node, "timeout", expression("$x", type=kind))
    for kind, name in {STRING: "a string", ARRAY: "an array", NULL: "a null"}.items():
        rejects(
            lambda k=kind: check_seconds(node, "wait", expression("$x", type=of(k))),
            f"wait is a number of seconds, not {name}",
        )
    rejects(lambda: check_seconds(node, "wait", literal(True)), "not a boolean")


def test_a_role_is_text_or_a_value_known_later():
    node = called("task(r, role=x)")
    for value in [literal("arn"), expression("$x"), expression("$x", type=of(STRING))]:
        check_role(node, value)
    for value, name in [(literal(None), "a null"), (literal(1), "a number")]:
        rejects(lambda v=value: check_role(node, v), f"IAM role, not {name}")
    either = expression("$x", type=union(of(STRING), of(NULL)))
    rejects(lambda: check_role(node, either), "not a null | string")


def test_a_pattern_is_the_text_written_for_it():
    for pattern in [".sync", ".sync:2", ".waitForTaskToken", ""]:
        found, node = integration_pattern(called(f"f(a=1, pattern={pattern!r}, b=2)"))
        assert found == pattern
        assert isinstance(node, ast.Constant) and node.value == pattern
    assert integration_pattern(called("f(a=1)")) == ("", None)
    for other in ["x", "1", "None", "f'{x}'"]:
        rejects(
            lambda o=other: integration_pattern(called(f"f(pattern={o})")),
            "pattern is a literal string",
        )


def test_the_arguments_of_an_operation_are_its_pascal_case_keywords():
    given = {"TableName='t'": "'TableName': 't'", "Key=x": "'Key': x", "**d": "**d"}
    options = ["timeout=1", "heartbeat=1", "role=r", "retry=r", "pattern='.sync'"]
    for size in range(4):
        for picked in itertools.permutations(given, size):
            for option in ["", *options]:
                code = ", ".join([*picked, *([option] if option else [])])
                found = ast.unparse(operation_arguments(called(f"f({code})")))
                keys = "{" + ", ".join(given[p] for p in picked) + "}"
                assert found == ("d" if picked == ("**d",) else keys)
    rejects(lambda: operation_arguments(called("f(x)")), "by name, in PascalCase")
    rejects(lambda: operation_arguments(called("f(key=x)")), "key is neither")


def test_the_retry_of_a_call_is_what_is_written_for_it():
    for before, after in itertools.product(["", "a=1, "], ["", ", b=2"]):
        found = retry_option(called(f"f({before}retry=[r]{after})"))
        assert found is not None and ast.unparse(found) == "[r]"
    assert retry_option(called("f(x, timeout=1)")) is None


def test_the_text_of_a_value_is_what_string_gives_it():
    for value in SCALARS:
        given = testing.evaluate("$string($x)", {"x": value}, {})
        assert value_of(text(literal(value))) == given
        assert value_of(text(expression("$x")), x=value) == given
    caught = expression("$e", type=ERROR_OUTPUT)
    assert value_of(text(caught), e={"Error": "E", "Cause": "why"}) == "why"


def test_neighbouring_known_pieces_are_one():
    unknown_ = expression("$x", type=of(STRING))
    pieces = [literal("a"), literal(1), literal(True), literal("{% b"), unknown_]
    for size in range(4):
        for picked in itertools.product(pieces, repeat=size):
            found = collapsed(list(picked))
            whole = "".join(str(value_of(text(p), x="?")) for p in found)
            assert whole == "".join(str(value_of(text(p), x="?")) for p in picked)
            known = [known_text(p) is not None for p in found]
            assert not any(a and b for a, b in itertools.pairwise(known))


def test_names_are_listed_with_and_before_the_last():
    assert spoken(["a", "b", "c"]) == "a, b and c"
    for size in range(2, 5):
        for names in itertools.product(["a", "b.c", "$d"], repeat=size):
            rest, last = spoken(list(names)).split(" and ")
            assert [*rest.split(", "), last] == [*names]


def test_a_list_and_a_string_are_reversed():
    for size in range(4):
        for items in itertools.product(["a", "b", "é"], repeat=size):
            whole = "".join(items)
            if whole:
                string = reversed_value(expression("$x", type=of(STRING)), STRING)
                assert value_of(string, x=whole) == whole[::-1]
            found = reversed_value(expression("$x", type=of(ARRAY)), ARRAY)
            assert value_of(found, x=list(items)) == list(items)[::-1]


def test_the_keys_of_a_dict_are_a_list_of_any_length():
    for size in range(4):
        mapping = {f"k{i}": i for i in range(size)}
        found = keys_of(expression("$d", frozenset({"d"})))
        assert value_of(found, d=mapping) == list(mapping)
        assert found.variables == {"d"}


NUMBERS: list[int | float] = [0, 1, -1, 3, 2.5]


def test_a_bound_is_written_where_it_is_a_whole_number():
    for value, back in itertools.product(SCALARS, [False, True]):
        whole = value if type(value) is int else None
        assert written(Bound(literal(value), back)) == whole
        assert written(Bound(expression("$i"), back)) is None


def test_an_offset_counts_from_the_end_where_the_bound_does():
    for size, amount, back in itertools.product([0, 1, 5], [0, 1, 3], [False, True]):
        expected = size - amount if back else amount
        for total, moved in itertools.product(
            [literal(size), expression("$n")], [literal(amount), expression("$i")]
        ):
            found = offset(total, Bound(moved, back))
            assert value_of(found, n=size, i=amount) == expected


def test_a_signed_bound_reads_the_characters_python_reads():
    for start, back in itertools.product([1, 2, 3], [False, True]):
        for amount in [literal(start), expression("$i"), expression("$i + 0")]:
            found = signed(Bound(amount, back))
            taken = testing.evaluate(
                f"$substring('abcd', {found.code})", {"i": start}, {}
            )
            assert taken == "abcd"[-start if back else start :]


def test_a_written_number_keeps_its_sign():
    for value in NUMBERS:
        assert unit_of(f"{abs(value)}") == abs(value)
        assert unit_of(f"-{abs(value)}") == -abs(value)
    for other in ["x", "True", "-True", "'1'", "- -1", "+1", "1 + 1", "None"]:
        assert unit_of(other) is None


def unit_of(code: str) -> int | float | None:
    return written_unit(parsed(code))


def test_a_picture_writes_a_number_as_python_does():
    values = [0, 1, -1, 12, -345, 1234567, 0.5, -2.25, 1234.5]
    specs = [f"{comma}.{places}f" for comma in ["", ","] for places in [0, 1, 2, 5]]
    specs += [f"0{width}d" for width in [2, 3, 5, 9]] + ["d", "5d", "<05d"]
    for spec, value in itertools.product(specs, values):
        found = FORMAT_SPEC.fullmatch(spec)
        assert found is not None
        if spec.endswith("d") and type(value) is not int:
            continue
        given = testing.format_number(value, number_picture(found))
        # The width that $pad fills is not the picture's.
        plain = format(value, spec)
        if spec in {"5d", "<05d"}:
            plain = str(value)
        if spec == "<05d":
            assert found["align"]
        assert given == plain


def test_a_spec_is_the_text_written_for_it():
    for spec in ["", ":>10", ":,.2f", ":05d", ":x"]:
        node = parsed(f"f'{{x{spec}}}'")
        assert isinstance(node, ast.JoinedStr)
        held = node.values[0]
        assert isinstance(held, ast.FormattedValue)
        assert written_spec(held.format_spec) == (spec[1:] or None)
    assert written_spec(ast.JoinedStr([])) is None
    for spec in ["{w}", ">{w}", "{w}.2f"]:
        node = parsed(f"f'{{x:{spec}}}'")
        assert isinstance(node, ast.JoinedStr)
        held = node.values[0]
        assert isinstance(held, ast.FormattedValue)
        rejects(lambda s=held.format_spec: written_spec(s), "is written in the source")


def test_a_picture_writes_a_time_as_strftime_does():
    moments = ["2026-01-02T03:04:05Z", "2024-12-31T23:59:58Z", "1999-02-10T00:00:00Z"]
    pieces = [*(f"%{name}" for name in DIRECTIVES), "%%", "[", "]", "-", " at "]
    for one, other in itertools.product(pieces, repeat=2):
        template = one + other
        found = picture(string_node(template))
        for moment in moments:
            given = testing.evaluate(
                "$fromMillis($toMillis($s), $p)", {"s": moment, "p": found}, {}
            )
            assert given == datetime.fromisoformat(moment).strftime(template)


def test_a_directive_with_no_picture_is_named():
    for name in ["B", "U", "p", "é", *UNPICTURED]:
        message = f"not %{name}{UNPICTURED.get(name, '')};"
        rejects(lambda n=name: picture(string_node(f"%Y{'%' + n}")), message)
    rejects(lambda: picture(string_node("%Y%")), "not the % at the end")


def test_an_expression_a_method_is_called_on_reads_as_one():
    for code in ["x", "a + b", "f(x)", "f(x)[0]", "a - b if c else d", "x.f()"]:
        found = parsed(f"{parenthesized(parsed(code))}.m()")
        assert isinstance(found, ast.Call) and isinstance(found.func, ast.Attribute)
        assert ast.dump(found.func.value) == ast.dump(parsed(code))


def test_spans_are_added_and_taken_away():
    def length(span: Span) -> int:
        """A span whose units each name a number."""
        written_, units = span
        numbers = {"x": 3, "y": 5}
        later = sum(numbers[ast.unparse(node)] * millis for node, millis in units)
        return sum(count * millis for count, millis in written_) + later

    x, y = parsed("x"), parsed("y")
    spans: list[Span] = [((), ()), (((2, 1000),), ()), ((), ((x, 60_000),))]
    spans += [(((1, 1), (-3, 1000)), ((x, 1), (y, -1000)))]
    for first, second in itertools.product(spans, repeat=2):
        assert length(joined(first, second, 1)) == length(first) + length(second)
        assert length(joined(first, second, -1)) == length(first) - length(second)


def test_a_moment_is_moved_as_timedelta_moves_it():
    start = 1_789_479_786_735
    moment = expression("$m", frozenset({"m"}), type=of(NUMBER))
    units = list(TIMEDELTA_UNITS.items())
    counts = [-2, 0, 1, 90, 2**50]
    for (one, first), (other, second) in itertools.product(units, repeat=2):
        for a, b in itertools.product(counts, repeat=2):
            found = shifted(moment, ((a, first), (b, second)))
            total = a * first + b * second
            assert number_of(found, m=0) == float(total) or total == 0
            assert number_of(found, m=start) == float(start) + float(total)
            if total == 0:
                assert found is moment
            if max(abs(a), abs(b)) < 100:
                span = timedelta(**{one: a}) + timedelta(**{other: b})
                assert total == span / timedelta(milliseconds=1)
    assert shifted(moment, ()) is moment


def test_a_count_of_a_unit_is_its_milliseconds():
    for count, millis in itertools.product([1, 2, 90], [*TIMEDELTA_UNITS.values(), 7]):
        found = counted(count, millis)
        assert value_of(found) == count * millis
        # It stands beside + and - as one term.
        assert testing.evaluate(f"1 - {found.code}", {}, {}) == 1 - count * millis


def test_a_unit_is_multiplied_as_one_number():
    for millis, count in itertools.product([*TIMEDELTA_UNITS.values(), 7], [2, 0.1]):
        found = testing.evaluate(f"$n * {unit(millis).code}", {"n": count}, {})
        assert found == count * millis


@pytest.mark.parametrize(
    "combine, python",
    [(difference, operator.sub), (sum_of, operator.add)],
    ids=["difference", "sum_of"],
)
def test_a_sum_and_a_difference_are_what_python_gives(combine, python):
    for a, b in itertools.product(NUMBERS, repeat=2):
        lefts = [literal(a), expression("$a", type=of(NUMBER))]
        rights = [literal(b), expression("$b", type=of(NUMBER))]
        for left, right in itertools.product(lefts, rights):
            found = combine(left, right)
            assert value_of(found, a=a, b=b) == python(a, b)
        if type(a) is type(b) is int:
            assert combine(*(literal(n) for n in (a, b))).template == python(a, b)


def test_a_value_may_be_a_list_unless_its_type_says_otherwise():
    assert may_be_list(None) is True
    for one, other in itertools.product([ARRAY, STRING, NULL, OBJECT], repeat=2):
        assert may_be_list(union(of(one), of(other))) is (ARRAY in {one, other})


def test_an_unused_name_is_the_first_not_taken():
    names = ["v", "v_2", "v_3", "w"]
    for size in range(5):
        for picked in itertools.combinations(names, size):
            taken = set(picked)
            found = unused("v", taken)
            order = ["v", "v_2", "v_3", "v_4"]
            assert found == next(name for name in order if name not in taken)
            assert taken == set(picked)


def test_a_conjunction_holds_where_every_test_does():
    codes = ["$x > 1", "$x < 3", "$y = 1"]
    tests = [expression(code, type=of(BOOLEAN)) for code in codes]
    for size in range(1, 4):
        for picked in itertools.permutations(tests, size):
            found = conjunction(list(picked))
            for x, y in itertools.product(range(5), range(3)):
                each = [value_of(test, x=x, y=y) for test in picked]
                assert value_of(found, x=x, y=y) is all(each)


def test_a_name_is_read_as_it_is():
    for code, expected in {"x": True, "y": False, "x.a": False, "'x'": False}.items():
        assert named(parsed(code), "x") is expected


def test_a_function_takes_its_parameters_in_order():
    body = expression("$a - $b", frozenset({"a", "b"}))
    for parameters in itertools.permutations("ab"):
        found = function(list(parameters), body)
        called_ = testing.evaluate(f"({found.code})(5, 3)", {}, {})
        assert called_ == (2 if parameters == ("a", "b") else -2)
        assert found.variables == body.variables


def test_a_whole_number_is_one_python_takes_as_a_width():
    for value in [0, 1, 8, -1, 1.0, 2.5]:
        assert whole_number(literal(value)) is (type(value) is int and value >= 0)
    for other in [literal("1"), literal(True), expression("$n")]:
        assert whole_number(other) is True


def test_a_number_is_read_back_as_it_is_written():
    for value in SCALARS:
        number = value if type(value) in {int, float} else None
        assert written_number(literal(value)) == number
    assert written_number(expression("$n")) is None


def test_a_text_is_read_back_unless_it_opens_like_a_template():
    for value in SCALARS:
        plain = isinstance(value, str) and not value.startswith("{%")
        assert written_text(literal(value)) == (value if plain else None)
    assert written_text(expression("'a'")) is None


def test_a_known_text_is_what_string_gives():
    for value in SCALARS:
        found = known_text(literal(value))
        if value in {2.5, 2**53, "{% a %}"}:
            assert found is None
        else:
            assert found == testing.evaluate("$string($x)", {"x": value}, {})
    assert known_text(expression("$x")) is None
    assert known_text(literal(2**53 - 1)) == str(2**53 - 1)


INVOKE = "arn:aws:states:::lambda:invoke"
FUNCTION = "arn:aws:lambda:us-east-1:123456789012:function:charge"


@pytest.mark.parametrize(
    "resource, key, values",
    [
        (
            INVOKE,
            "FunctionName",
            ["charge", FUNCTION, f"{FUNCTION}:live", "123456789012:function:charge"],
        ),
        (
            "arn:aws:states:::dynamodb:putItem",
            "TableName",
            ["charge", "arn:aws:dynamodb:us-east-1:123456789012:table/charge"],
        ),
        (
            "arn:aws:states:::sns:publish",
            "TopicArn",
            ["arn:aws:sns:us-east-1:123456789012:charge"],
        ),
    ],
)
def test_a_task_is_named_after_what_it_acts_on(resource, key, values):
    sdk = resource.replace(":::", ":::aws-sdk:")
    names = [resource, sdk, f"{resource}.waitForTaskToken"]
    for partition in ["aws", "aws-cn", "aws-us-gov", "aws-eusc", "aws-iso-b"]:
        for name, value in itertools.product(names, values):
            there, written = (
                text.replace("arn:aws:", f"arn:{partition}:") for text in (name, value)
            )
            assert called_target(there, {key: written, "Other": 1}) == "charge"
    for name in names:
        for value in values:
            assert called_target(name, {key: value, "Other": 1}) == "charge"
        for value in ["{% $f %}", "${Function}", 1, None, expression("$f")]:
            assert called_target(name, {key: value}) is None
        for arguments in [{}, "{% $a %}", expression("$a"), None]:
            assert called_target(name, arguments) is None
    assert called_target("arn:aws:states:::sqs:sendMessage", {key: "charge"}) is None


def translator() -> Translator:
    """One that knows no variable, for what needs only the values it is given."""

    def compose(
        translator: Translator, call: ast.Call, kind: str
    ) -> tuple[dict[str, object], None]:
        raise AssertionError(kind)

    return Translator({}, {}, {}, {}, set(), compose, {})


def around() -> list[Translator]:
    """Ones for places where x and y are bound, inside other parts or not."""
    bindings = {name: expression(f"${name}", type=of(NUMBER)) for name in "xy"}
    outer = replace(translator(), bindings=bindings)
    item = {"y": of(STRING)}
    block = [("v", literal(1))]
    return [outer, outer.within(item), outer.beside(block)]


def but_for(one: Translator, other: Translator, *changed: str) -> bool:
    """Whether two are the same but for the attributes changed."""
    names = {field.name for field in fields_of(Translator)} - set(changed)
    return all(getattr(one, n) is getattr(other, n) for n in names)


def test_a_part_reads_the_names_it_binds_and_a_function_called_in_it_does_not():
    outer = replace(
        translator(),
        bindings={name: expression(f"${name}", type=of(NUMBER)) for name in "xy"},
    )
    for first, second in itertools.product([[], ["x"], ["z"], ["x", "z"]], repeat=2):
        given = outer.binding({name: literal(f"1{name}") for name in first})
        made = given.binding({name: literal(f"2{name}") for name in second})
        for name in "xyz":
            if name in second:
                assert made.bindings[name] == literal(f"2{name}")
            elif name in first:
                assert made.bindings[name] == literal(f"1{name}")
            else:
                assert made.bindings.get(name) == outer.bindings.get(name)
            passed = {"p": literal(3)}
            assert made.returned_value("f", passed, parsed("p")) == literal(3)
            if name in outer.bindings:
                read = made.returned_value("f", passed, parsed(name))
                assert read == outer.bindings[name]
            else:
                rejects(
                    functools.partial(made.returned_value, "f", passed, parsed(name)),
                    f"{name} is not assigned here",
                )
        assert but_for(made, given, "bindings", "hidden")


def test_a_comprehension_reads_its_variables_and_the_others_as_they_were():
    kinds = [of(STRING), None]
    for given, names, kind in itertools.product(
        around(), [["x"], ["z"], ["x", "z"], ["count"]], kinds
    ):
        given = replace(given, spellings={"count": "count_val"})
        before = dict(given.bindings)
        made = given.within(dict.fromkeys(names, kind))
        for name in names:
            read = made.expr(ast.Name(name))
            assert read.code == f"${given.spelling(name)}"
            assert (read.type, read.defined, read.total) == (kind, True, True)
            assert not read.variables
            assert unused(given.spelling(name), made.hides([])) != given.spelling(name)
        others = before.keys() - names
        assert {n: made.bindings[n] for n in others} == {n: before[n] for n in others}
        assert made.hides([]) >= given.hides([])
        assert given.bindings == before
        assert but_for(made, given, "bindings", "hidden", "inner")


def test_narrowing_changes_the_types_proven_and_nothing_else():
    for given, proven in itertools.product(
        around(), [{}, {"x": of(STRING)}, {"x": of(STRING), "y": of(NULL)}]
    ):
        before = dict(given.bindings)
        made = given.narrowed(proven)
        for name, read in before.items():
            kind = proven.get(name, read.type)
            assert made.bindings[name] == replace(read, type=kind)
        assert made.bindings.keys() == before.keys()
        assert given.bindings == before
        assert but_for(made, given, "bindings")


def test_the_code_of_a_block_hides_none_of_its_names():
    for given, names in itertools.product(around(), [[], ["v"], ["a", "b"]]):
        made = given.beside([(name, literal(1)) for name in names])
        assert made.hides([]) == given.hides([]) | set(names)
        assert but_for(made, given, "inner")


def test_conditions_narrow_the_ones_after_them_and_the_result():
    kind = union(of(STRING), of(NULL))
    known, null, both = {STRING}, {NULL}, {STRING, NULL}
    ifs = {"x is not None": known, "x is None": null, "x == 'a'": both}
    for codes in itertools.chain.from_iterable(
        itertools.product(ifs, repeat=size) for size in range(3)
    ):
        given = replace(translator(), bindings={"x": expression("$x", type=kind)})
        tests, inside = given.conditions([parsed(code) for code in codes])
        assert len(tests) == len(codes)
        assert all(test.boolean for test in tests)
        left = set.intersection(both, *(ifs[code] for code in codes))
        narrowed = inside.bindings["x"].type
        if left:
            assert narrowed is not None and narrowed.kinds == left
        assert given.bindings["x"].type == kind


def test_a_value_written_more_than_once_is_the_same_value_each_time():
    pool = [
        expression("$random()", type=of(NUMBER)),
        expression("$v", frozenset({"v"}), type=of(NUMBER)),
        expression("$x + 1", frozenset({"x"}), type=of(NUMBER)),
    ]
    for given, size, always in itertools.product(around(), range(3), [False, True]):
        for values in itertools.permutations(pool, size):
            reads = [value for value in pool if value not in values]
            bindings, once = given.once([*values], reads, always=always)
            bound = dict(bindings)
            assert len(bound) == len(bindings)
            assert not bound.keys() & given.hides(pool)
            for value, read in zip(values, once, strict=True):
                named = bound.get(read.code[1:])
                assert (named or read) == value
                assert (named is not None) == (always or value.volatile)
                assert not read.volatile
                assert read.type == value.type


# Expressions around a part, and how often each evaluates it.
AROUND = {
    "[{0}, 1]": Runs.ONCE,
    "-{0}['k'][0]": Runs.ONCE,
    "(1 if {0} else 2)": Runs.ONCE,
    "({0} if x else 1)": Runs.PERHAPS,
    "(1 if x else {0})": Runs.PERHAPS,
    "({0} and x)": Runs.ONCE,
    "(x or y or {0})": Runs.PERHAPS,
    "({0} < 1 < 2)": Runs.ONCE,
    "(1 < {0} < 2)": Runs.ONCE,
    "(1 < x < {0})": Runs.PERHAPS,
    "[y for y in {0}]": Runs.ONCE,
    "[{0} for y in x]": Runs.PER_ITEM,
    "[z for y in x for z in {0}]": Runs.PER_ITEM,
    "{{y: {0} for y in x}}": Runs.PER_ITEM,
    "any(y for y in x if {0})": Runs.PER_ITEM,
    "sorted({0}, key=lambda y: y)": Runs.ONCE,
    "sorted(x, key=lambda y: {0})": Runs.AGAIN,
    "same({0})": Runs.ONCE,
}


def calling_same(body: str = "p") -> Translator:
    """One where same(p) gives body."""
    return replace(
        translator(),
        names={"task": "sfnx.task", "aws": "sfnx.aws", "uuid": "uuid"},
        bindings={name: expression(f"${name}") for name in "xy"},
        is_function=lambda name: name == "same",
        returned=lambda call, bindings: (parsed(body), {"p": call.args[0]}),
    )


def test_a_call_that_makes_a_state_is_found_with_how_often_it_runs():
    given = calling_same()
    for outer, inner in itertools.product(AROUND, repeat=2):
        code = outer.format(inner.format("task('a', task('b'))"))
        (place,) = given.state_calls(parsed(code))
        assert ast.unparse(place.node) == "task('a', task('b'))"
        assert place.runs is max(AROUND[outer], AROUND[inner])
        assert not list(given.state_calls(parsed(outer.format(inner.format("len(x)")))))
        both = given.state_calls(parsed(f"[{code}, aws.sdk.s3.get_object()]"))
        assert [ast.unparse(p.node)[:4] for p in both] == ["task", "aws."]


def test_a_call_in_an_argument_is_found_where_the_parameter_is_read():
    written = {"n": parsed("[task('a')]"), "x": parsed("task('b')")}
    given = replace(calling_same(), arguments=written)
    for outer, runs in AROUND.items():
        (place,) = given.state_calls(parsed(outer.format("n")))
        assert ast.unparse(place.node) == "task('a')"
        assert place.runs is runs


def test_a_call_in_a_function_reads_the_arguments_it_is_given():
    values = {"x": False, "[1, x]": False, "str(uuid.uuid4())": True}
    for (value, changes), (outer, runs) in itertools.product(
        values.items(), AROUND.items()
    ):
        if "same" in outer:
            continue
        given = calling_same("[task(p), x]")
        node = called(f"same({value})")
        (place,) = given.called_state_calls(node, "same", Runs.ONCE)
        assert place.translator.bindings["p"] == given.expr(node.args[0])
        assert place.runs is (Runs.AGAIN if changes else Runs.ONCE)
        inside = calling_same(outer.format("task(p)"))
        (place,) = inside.called_state_calls(node, "same", Runs.ONCE)
        assert place.runs is max(runs, Runs.AGAIN if changes else Runs.ONCE)


def test_only_one_call_that_always_runs_once_can_make_a_state():
    node = called("aws.sdk.s3.get_object()")
    for runs, alone in itertools.product(Runs, [True, False]):
        check = functools.partial(StatePlace(calling_same(), node, runs).check, alone)
        if runs is Runs.PER_ITEM:
            rejects(check, "aws.sdk.s3.get_object() in a comprehension")
        elif runs is Runs.PERHAPS:
            rejects(check, "aws.sdk.s3.get_object() here would run whether or not")
        elif runs is Runs.AGAIN or not alone:
            rejects(check, "one task() or parallel() per line")
        else:
            check()


def test_a_function_that_makes_a_state_is_told_by_what_it_is():
    kinds = {
        "sfnx.task": ("Task", "task"),
        "sfnx.activity": ("Task", "activity"),
        "sfnx.aws.sdk.s3.get_object": ("Task", "f"),
        "sfnx.aws.optimized.sqs.send_message": ("Task", "f"),
        "sfnx.parallel": ("Parallel", "parallel"),
        "sfnx.inline_map": ("Map", "inline_map"),
        "sfnx.distributed_map": ("Map", "distributed_map"),
    }
    for target, (kind, function_name) in kinds.items():
        assert state_kind(target) == kind
        assert state_function(called("f()"), target) == function_name
    for target in ["", "task", "sfnx.wait", "sfnx.jsonata", "sfnx.context.get", "json"]:
        assert state_kind(target) is None
    for target in ["sfnx.aws.sdk.s3", "sfnx.aws.sdk.s3.errors.f", "sfnx.aws.x.s3.f"]:
        rejects(
            functools.partial(state_function, called("f()"), target),
            "call an operation of a service",
        )


def test_the_call_of_a_statement_reads_as_its_result():
    given = calling_same()
    for kind in [None, of(NUMBER), of(ARRAY)]:
        node = called("task('a')")
        made = StateCall(node, "a", {}, None, kind)
        assert replace(given, task=made).expr(node) == made.value
        assert made.value.code == "$states.result"
        assert (made.value.type, made.value.defined, made.value.total) == (
            kind,
            True,
            True,
        )
        rejects(
            functools.partial(replace(given, task=made).expr, parsed("task('a')")),
            "task() makes a Task state",
        )


def test_the_token_is_read_only_where_the_code_reads_it():
    reads = ["$states.context.Task.Token", "$states.context.Task"]
    others = ["$states.context", "$states.context.State.Name", '"Task"', "$Task.Token"]
    others += ['"$states.context.Task.Token"', "$states.input.context.Task"]
    for code in ["{0}", "[1, {0}]", '{{"a": {0}}}', "$string({0})", "$f({0} & $x)"]:
        for read in reads:
            assert reads_token(expression(code.format(read)))
        for other in others:
            assert not reads_token(expression(code.format(other)))


def test_a_slice_of_text_is_the_characters_python_reads():
    texts = ["", "a", "abcd", "日本😀e"]
    bounds = [None, 0, 1, 2, 3, 4, 6, -1, -2, -4, -6]
    kinds: list[Callable[[int, str], Expr]] = [
        lambda value, name: literal(value),
        lambda value, name: expression(f"${name}", type=of(NUMBER)),
    ]
    for (one, other), lower, upper in itertools.product(
        itertools.product(kinds, repeat=2), bounds, bounds
    ):
        ends = [
            None if value is None else Bound(kind(abs(value), name), value < 0)
            for value, kind, name in [(lower, one, "i"), (upper, other, "j")]
        ]
        code = translator().substring(expression("$s", type=of(STRING)), *ends)
        for value in texts:
            given = {"s": value, "i": abs(lower or 0), "j": abs(upper or 0)}
            assert value_of(code, **given) == value[lower:upper], (lower, upper)
    # A count of 0 back from the end is the end, where Python reads -0 as 0.
    for value, count in itertools.product(texts, [literal(0), expression("$i")]):
        s, end = expression("$s", type=of(STRING)), Bound(count, True)
        assert value_of(translator().substring(s, end, None), s=value, i=0) == ""
        assert value_of(translator().substring(s, None, end), s=value, i=0) == value


def test_a_value_needs_a_name_unless_it_is_a_variable():
    for code in ["$x", "$states", "$入力", "$x1"]:
        assert not translator().bind(expression(code))
        for around in ["({})", "{}.a", "{}[0]", "{} + 1", "$f({})", "-{}"]:
            assert translator().bind(expression(around.format(code)))
    assert all(translator().bind(literal(value)) for value in SCALARS)


def test_a_name_that_would_hide_what_is_read_is_refused_where_it_is_written():
    pair = parsed("(a, b)")
    assert isinstance(pair, ast.Tuple)
    names = dict(zip("ab", pair.elts, strict=True))
    for size in range(3):
        for reads in itertools.permutations(["a", "b", "c", "ab"], size):
            values = [expression(f"${name} + 1", frozenset({name})) for name in reads]
            hidden = [name for name in names if name in reads]
            if not hidden:
                translator().check_hiding(names, values)
                continue
            with pytest.raises(CompileError, match="would hide") as raised:
                translator().check_hiding(names, values)
            assert raised.value.message.startswith(f"{hidden[0]} is a variable")
            assert raised.value.column == names[hidden[0]].col_offset + 1


def test_a_comprehension_takes_one_for():
    for around in ["[{} {}]", "({} {})", "{{{}: 1 {}}}"]:
        for clauses in [["x in xs"], ["x in xs", "y in ys"], ["x in xs"] * 3]:
            fors = " ".join(f"for {clause}" for clause in clauses)
            node = parsed(around.format("x", fors))
            assert isinstance(node, (ast.ListComp, ast.GeneratorExp, ast.DictComp))
            if len(clauses) == 1:
                only = translator().one_for(node)
                assert ast.unparse(only).strip() == fors
                continue
            with pytest.raises(CompileError, match="takes one for") as raised:
                translator().one_for(node)
            assert raised.value.column == node.generators[1].target.col_offset + 1


def test_an_average_is_the_sum_of_a_list_over_its_own_length():
    lists = ["xs", "x['a']", "[1, 2]", "ys"]
    for one, other in itertools.product(lists, repeat=2):
        node = parsed(f"sum({one}) / len( {other} )")
        assert isinstance(node, ast.BinOp)
        assert translator().is_average(node) == (one == other)
    others = ["len(xs) / sum(xs)", "sum(xs, 1) / len(xs)", "max(xs) / len(xs)"]
    others += ["sum(xs) / 2", "1 / len(xs)", "m.sum(xs) / len(xs)", "sum() / len()"]
    others += ["sum(xs) / len(xs, k=1)", "sum(xs, start=1) / len(xs)", "a / b"]
    for code in others:
        node = parsed(code)
        assert isinstance(node, ast.BinOp)
        assert not translator().is_average(node), code


def test_an_import_that_is_missing_is_one_that_python_reads_the_function_with():
    for spelling in MODULE_IMPORTS:
        node = parsed(spelling)
        assert isinstance(node, ast.Attribute)
        with pytest.raises(CompileError, match="is not imported; write ") as raised:
            translator().check_module_import(node)
        scope: dict[str, object] = {}
        exec(raised.value.message.partition("; write ")[2], scope)
        # timedelta is imported by its own name, without its module.
        names = spelling.split(".")
        first, *rest = names if names[0] in scope else names[1:]
        assert callable(functools.reduce(getattr, rest, scope[first]))
    for other in ["json.other", "x.loads", "order.id", "a.json.loads"]:
        node = parsed(other)
        assert isinstance(node, ast.Attribute)
        translator().check_module_import(node)


def test_a_regular_expression_step_functions_misreads_is_refused_in_jsonata():
    for pattern, says in [
        ("/a/", None),
        ("/(?i)a/", None),
        ("/a/i", "/(?i)a/"),
        ("/a(?=b)/", "RE2"),
    ]:
        for form in ["jsonata('$contains($s, {})', s='a')", "jsonata('{}')"]:
            node = parsed(form.format(pattern))
            assert isinstance(node, ast.Call)
            if says is None:
                assert pattern in translator().jsonata(node).code
                continue
            with pytest.raises(CompileError) as raised:
                translator().jsonata(node)
            assert says in raised.value.message
            assert raised.value.column == node.col_offset + 1
