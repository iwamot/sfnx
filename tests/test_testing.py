"""What each function of sfnx.testing gives, against Python's own reading of
the same text and numbers, and against what Step Functions gave (measured)."""

import ast
import base64
import copy
import hashlib
import itertools
import json
import math
import re
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Context, Decimal
from itertools import combinations

import jsonata
import pytest
from jsonata.utils import Utils

from sfnx import testing

LAMBDA = "arn:aws:states:::lambda:invoke"
NULL = Utils.NULL_VALUE
FRAME = {"input": {"v": 1, "l": [1, "a"]}, "context": {}}


def machine(state: dict) -> dict:
    return {"QueryLanguage": "JSONata", "StartAt": "s", "States": {"s": state}}


def rejects(function: Callable[..., object], *args: object) -> str:
    with pytest.raises(jsonata.JException) as raised:
        function(*args)
    return str(raised.value)


# JSON values, none a part of another by accident.
SCALARS: list[object] = [None, True, False, 0, -1, 1.5, "", "a", "{% x", "x %}"]
NESTED: list[object] = [
    [],
    {},
    [[]],
    [None, [1, {"k": [None]}]],
    {"a": {"b": None, "c": [False]}, "": ""},
]


def test_an_execution_shows_what_it_did_and_its_output_or_its_error():
    calls = [testing.Call("s", LAMBDA, value) for value in SCALARS]
    failures = [None, testing.Failure("E", "why"), testing.Failure("E", "")]
    for size, failure, output in itertools.product(range(3), failures, SCALARS):
        states = ("s", "t")[:size]
        made = tuple(calls[:size])
        shown = repr(testing.Execution(states, made, output, failure))
        assert repr(states) in shown
        assert repr(made) in shown
        assert (f"output={output!r}" in shown) is (failure is None)
        ended = "" if failure is None else f"error='E', cause={failure.cause!r}"
        assert ended in shown
        assert ("error=" in shown) is (failure is not None)


def test_json_is_told_from_what_holds_a_function():
    for value, function in itertools.product([*SCALARS, *NESTED], [len, set(), b""]):
        assert testing.is_json(value)
        for holding in [function, [value, function], {"a": value, "b": [function]}]:
            assert not testing.is_json(holding)


def test_a_boolean_is_no_number():
    for value in [*SCALARS, *NESTED]:
        assert testing.is_number(value) == (json.dumps(value)[0] in "-0123456789")


def test_null_goes_in_as_a_value_and_everything_else_as_it_is():
    for value in [*SCALARS, *NESTED]:
        given = copy.deepcopy(value)
        found = testing.nulls(value)
        assert "None" not in repr(found)
        assert Utils.convert_nulls(found) == value
        assert value == given


def test_an_expression_is_what_is_inside_the_signs():
    for code in ["", " ", " $x ", "$x", "%", "{% a %}", "\n1\n"]:
        assert testing.expression("{%" + code + "%}") == code
        for around in ["a", " ", "{", "%"]:
            assert testing.expression(around + "{%" + code + "%}") is None
            assert testing.expression("{%" + code + "%}" + around) is None
    for value in [*SCALARS, *NESTED]:
        assert testing.expression(value) is None


def test_evaluate_gives_json_as_python_reads_the_same_text():
    """A literal of JSON is one of JSONata, and a variable holds any value."""
    for value in [*SCALARS, *NESTED]:
        assert testing.evaluate(json.dumps(value), {}, FRAME) == value
        states = {"input": {"v": value}}
        assert testing.evaluate("$states.input", {}, states) == {"v": value}
        if value != []:
            assert testing.evaluate("$v", {"v": value}, FRAME) == value


# What Step Functions gives for the functions it adds and those that differ
# from jsonata-python's, where JSONata itself says what they are given: the
# context, an item of $map, or a partial application (measured).
CONTEXT = {
    "['1', '2'].$number()": [1, 2],
    "$map(['1', '2'], $number)": [1, 2],
    "($f := $number(?); $f('5'))": 5,
    "$number('0x1F')": 31,
    "$number(true)": 1,
    "$toMillis('2026-01-01T00:00:00.123+09:00')": 1767193200123,
    "['2026-01-01T00:00:00Z'].$toMillis()": 1767225600000,
    "($f := $toMillis(?); $f('2026-01-01T00:00:00Z'))": 1767225600000,
    "$map([1, 2], $string)": ["1", "2"],
    "$filter([1, 0], $string)": [1, 0],
    "$map(['a%20b'], $decodeUrlComponent)": "a b",
    "$map(['YQ=='], $base64decode)": "a",
    "($f := $string(?); $f(5))": "5",
    "$string([$uppercase, 1])": '["",1]',
    "$exists($string()) ? 1 : 0": 0,
    "[{'foo': 1}, {'n': 'b'}][($exists($string()) ? 1 : 0)]": {"n": "b"},
    "['ab', 'cd'][$substring(1, 1) = 'b']": "ab",
    "[1767225600000].$fromMillis()": "2026-01-01T00:00:00.000Z",
    "$range(1, 9, 9)": 1,
    "[$range(1, 9, 9)]": [1],
    "[$range(3, 0, 1)]": [],
    "$exists($range(3, 0, 1))": False,
    "$exists($parse($match('abc', /x/)[0].match))": False,
}
# What fails there, with a part of the cause.
FAILING = {
    "$eval('1')": "non-function",
    "$eval": "is undefined",
    "$nothing": "is undefined",
    "$states.none": "is undefined",
    "function($v) { $v }": "unsupported result type",
    "[$uppercase]": "unsupported result type",
    "{'a': $uppercase}": "unsupported result type",
    "$number('a')": 'D3030: Unable to cast value to a number: "a"',
    "$number('')": 'D3030: Unable to cast value to a number: ""',
    "$number('0xzz')": 'D3030: Unable to cast value to a number: "0xzz"',
    "['a'].$number()": 'D3030: Unable to cast value to a number: "a"',
    "$number(null)": "does not match",
    "$number({})": "does not match",
    "$number(1, 2)": "does not match",
    "$toMillis('invalid')": "D3110: The argument of the toMillis function",
    "$toMillis('2026-13-45T00:00:00Z')": 'Given "2026-13-45T00:00:00Z"',
    "['invalid'].$toMillis()": 'Given "invalid"',
    "$toMillis(null)": 'Argument 1 of function "toMillis"',
    "$toMillis(1)": "does not match",
    "$map([0.125], $formatNumber)": 'Argument 2 of function "formatNumber"',
    '1 < "a"': (
        "The values 1 and a either side of operator < must be of the same data type"
    ),
    '$merge([{"a": 1}, [{"b": 2}]])': "must be an array of o",
    "$base64decode('!!')": "",
}


def test_evaluate_calls_the_functions_as_step_functions_does():
    for code, expected in CONTEXT.items():
        assert testing.evaluate(code, {}, FRAME) == expected, code


def test_what_evaluate_cannot_give_is_a_query_evaluation_error():
    for code, cause in FAILING.items():
        with pytest.raises(testing.Failure) as failure:
            testing.evaluate(code, {}, FRAME)
        assert failure.value.error == "States.QueryEvaluationError"
        assert cause in str(failure.value.cause), code


# What the built-in functions make of null, in Step Functions (measured), and
# None where they fail the state. The null may be written, read from the input
# or bound to a variable.
READ_WITH_NULL: dict[str, object] = {
    "$abs(NULL)": None,
    "$ceil(NULL)": None,
    "$floor(NULL)": None,
    "$sqrt(NULL)": None,
    "$round(NULL)": None,
    "$round(1.5, NULL)": None,
    "$power(NULL, 1)": None,
    "$power(1, NULL)": None,
    "$formatBase(NULL)": None,
    "$formatBase(1, NULL)": None,
    "$formatInteger(NULL, 'a')": None,
    "$formatInteger(1, NULL)": None,
    "$parseInteger(NULL, 'a')": None,
    "$parseInteger('a', NULL)": None,
    "$join(['a', 'b'], NULL)": None,
    "$sift(NULL, function($v) { true })": None,
    "$toMillis('2026-01-01T00:00:00Z', NULL)": None,
    "$millis(NULL)": None,
    "$sort([1, NULL])": None,
    "$sort(['a', NULL])": None,
    "$sort([NULL, NULL])": None,
    "[NULL].$abs()": None,
    "$map([NULL], $abs)": None,
    "NULL ~> $abs": None,
    "$count(NULL)": 1,
    "$count([NULL])": 1,
    "$reverse(NULL)": [None],
    "$shuffle(NULL)": [None],
    "$sort(NULL)": [None],
    "$sort([NULL])": [None],
    "$zip(NULL)": [[None]],
    "$zip([1], NULL)": [[1, None]],
    "$zip(NULL, [1])": [[None, 1]],
    "$map(NULL, function($v) { 1 })": 1,
    "$map(NULL, $count)": 1,
}


def test_a_built_in_function_reads_null_as_step_functions_does():
    nulls = ["null", "$states.input.x", "($v := null; $v)", "$parse('null')"]
    states = {"input": {"x": None}}
    for (code, expected), null in itertools.product(READ_WITH_NULL.items(), nulls):
        code = code.replace("NULL", null)
        if expected is None:
            with pytest.raises(testing.Failure) as failure:
                testing.evaluate(code, {}, states)
            assert failure.value.error == "States.QueryEvaluationError", code
        else:
            assert testing.evaluate(code, {}, states) == expected, code
    # The one item, null, is what these give back.
    for function, null in itertools.product(["$single", "$filter", "$reduce"], nulls):
        code = f"{function}({null}, function($a, $b) {{ true }})"
        assert testing.evaluate(code, {}, states) is None, code


def test_the_first_null_a_function_fails_on_is_named_and_the_rest_is_kept():
    names = [*testing.NO_NULL, *testing.NULL_AS_ITEM]
    for name, size in itertools.product(names, range(4)):
        for given in itertools.product([NULL, None, 0, [NULL]], repeat=size):
            args = list(given)
            try:
                read = testing.with_nulls_read(name, args)
            except jsonata.JException as exc:
                # What comes before the null it names is no reason to fail.
                named = re.search(r"Argument (\d) of function", str(exc))
                assert named is not None
                position = int(named.group(1))
                assert given[position - 1] is NULL
                testing.with_nulls_read(name, args[: position - 1])
                continue
            assert args == list(given)
            for before, after in zip(given, read, strict=True):
                assert after is before or (before is NULL and after == [NULL])


def test_items_are_sorted_without_a_function_where_all_are_strings_or_numbers():
    pool = [1, 2.5, 0, "a", "", True, NULL, [1], {"a": 1}]
    kinds = {int: "number", float: "number", str: "string"}
    for size in range(4):
        for items in itertools.product(pool, repeat=size):
            sortable = testing.sortable(list(items))
            alike = {kinds.get(type(item), "other") for item in items}
            assert sortable == (size < 2 or alike in ({"number"}, {"string"}))
            if sortable and size > 1:
                code = "$sort($states.input)"
                given = testing.evaluate(code, {}, {"input": list(items)})
                assert given == sorted(items)
            elif size > 1:
                with pytest.raises(testing.Failure):
                    testing.evaluate(
                        "$sort($v)", {"v": Utils.convert_nulls(list(items))}, FRAME
                    )
    for alone in [1, "a", NULL, {}]:
        assert testing.sortable(alone)


def test_a_template_is_evaluated_wherever_an_expression_is_in_it():
    for value, depth in itertools.product([*SCALARS, *NESTED], range(3)):
        template: object = "{% $states.input.v %}"
        expected: object = value
        for _ in range(depth):
            template = {"a": [template, "{%"], "b": 1}
            expected = {"a": [expected, "{%"], "b": 1}
        given = copy.deepcopy(template)
        states = {"input": {"v": value}}
        if value != []:
            assert testing.value(template, {}, states) == expected
        assert testing.value(value, {}, states) == value
        assert template == given


# Arguments no function here takes: each fails the signature, naming the
# place of the argument. None is undefined.
WRONG = [NULL, True, [1], {"a": 1}]


def test_parse_reads_text_as_python_reads_json():
    for value, indent in itertools.product([*SCALARS, *NESTED], [None, 2]):
        found = testing.parse(json.dumps(value, indent=indent))
        assert Utils.convert_nulls(found) == value
    assert testing.parse() is None
    assert testing.parse(None) is None
    for text in ["", "{", "a", "[1,]", "1 2"]:
        rejects(testing.parse, text)
    for wrong in [*WRONG, 123]:
        assert 'Argument 1 of function "parse"' in rejects(testing.parse, wrong)
        assert 'Argument 2 of function "parse"' in rejects(testing.parse, "1", wrong)


TEXTS = ["", "a", "a+b c", "日本 a", "é%2B", "%", "/?&=#", "\n\x00", "😀", "Y" * 7]


def test_an_encoded_component_decodes_to_its_text():
    decode = testing.decode_url_component
    for text in TEXTS:
        assert decode(urllib.parse.quote(text, safe="")) == text
        assert decode(urllib.parse.quote_plus(text)) == text
    # Half of a UTF-8 sequence (measured).
    assert decode("%E6") == "\ufffd"
    for text, broken in itertools.product(["", "a", "%20"], ["%", "%z", "%zz", "%2"]):
        assert "Malformed URL" in rejects(decode, text + broken)
    assert decode() is decode(None) is None
    for wrong in [*WRONG, 1]:
        assert "Argument 1 of" in rejects(decode, wrong)
        assert "Argument 2 of" in rejects(decode, "a", wrong)


def test_encoded_bytes_decode_to_their_text_with_and_without_padding():
    decode = testing.base64_decode
    for text in TEXTS:
        encoded = base64.b64encode(text.encode()).decode()
        assert decode(encoded) == text
        assert decode(encoded.rstrip("=")) == text
        for bad in ["!", " ", "-", "_"]:
            rejects(decode, encoded[:1] + bad + encoded[1:])
    # Bytes that are no UTF-8, and a length no bytes encode to.
    rejects(decode, base64.b64encode(b"\xff").decode())
    rejects(decode, "YWJjZ")
    assert decode() is decode(None) is None
    for wrong in [*WRONG, 123]:
        assert "Argument 1 of" in rejects(decode, wrong)
        assert "Argument 2 of" in rejects(decode, "a", wrong)


def test_a_digest_is_that_of_the_text_in_utf_8():
    algorithms = {
        "MD5": hashlib.md5,
        "SHA-1": hashlib.sha1,
        "SHA-256": hashlib.sha256,
        "SHA-384": hashlib.sha384,
        "SHA-512": hashlib.sha512,
    }
    for text, (name, algorithm) in itertools.product(TEXTS, algorithms.items()):
        assert testing.digest(text, name) == algorithm(text.encode()).hexdigest()
        for other in [name.lower(), name.replace("-", "_"), name + " ", ""]:
            if other not in algorithms:
                message = rejects(testing.digest, text, other)
                assert f"Hash algorithm '{other}' must be one of" in message
        assert testing.digest(None, name) is None
        assert testing.digest(text) is None
        for wrong in [*WRONG, 123]:
            assert "Argument 1 of" in rejects(testing.digest, wrong, name)
            assert "Argument 3 of" in rejects(testing.digest, text, name, wrong)
        assert "algorithm 'null'" in rejects(testing.digest, text, None)
    assert "Argument 1 of" in rejects(testing.digest)


def test_a_sort_moves_an_item_only_where_its_function_says_so():
    for size in range(5):
        for keys in itertools.product([0, 1, 2], repeat=size):
            items = [{"k": key, "at": at} for at, key in enumerate(keys)]
            for sign, reverse in [(">", False), ("<", True)]:
                code = f"[$sort($v, function($a, $b) {{ $a.k {sign} $b.k }})]"
                found = testing.evaluate(code, {"v": items}, {})
                expected = sorted(items, key=lambda i: i["k"], reverse=reverse)
                assert found == expected


def test_batches_are_the_items_in_order_all_full_but_the_last():
    for length, size in itertools.product(range(7), [1, 1.9, 2, 2.6, 3, 5, 9]):
        items = [{"n": n} for n in range(length)]
        given = copy.deepcopy(items)
        batches = testing.partition(items, size)
        assert items == given
        if not items:
            assert batches is None
            continue
        assert batches is not None
        assert [item for batch in batches for item in batch] == items
        assert all(len(batch) == math.floor(size) for batch in batches[:-1])
        assert 0 < len(batches[-1]) <= size
    for items in [[], [1, 2, 3]]:
        assert testing.partition(items) == testing.partition(items, None) == [items]
        assert testing.partition(items, 0) is testing.partition(items, 0.5) is None
        assert "zero or greater" in rejects(testing.partition, items, -1)
        for wrong in [*WRONG, "2"]:
            assert "Argument 2 of" in rejects(testing.partition, items, wrong)
            assert "Argument 3 of" in rejects(testing.partition, items, 2, wrong)
    assert testing.partition() is testing.partition(None, 2) is None
    for wrong in [NULL, True, "a", {}, 1]:
        assert 'Argument 1 of function "partition"' in rejects(
            testing.partition, wrong, 2
        )


def test_a_range_is_the_whole_numbers_from_first_to_last_by_step():
    """Python's range, with the last included and each bound cut to a whole
    number, as one value where it is one and undefined where there is none."""
    bounds = [-3, -1.5, 0, 1.4, 2.5, 5.6]
    for first, last, step in itertools.product(bounds, bounds, [-2, -1, 1, 2.2, 9]):
        start, stop, by = int(first), int(last), int(step)
        numbers = list(range(start, stop + (1 if by > 0 else -1), by))
        found = testing.range_numbers(first, last, step)
        if len(numbers) > 1:
            assert found == numbers
        else:
            assert found == (numbers[0] if numbers else None)
        assert testing.range_numbers(first, last, 0.49) is None
        for place in range(3):
            args: list[object] = [first, last, step]
            args[place] = None
            assert testing.range_numbers(*args) is None
            for wrong in [*WRONG, "a"]:
                args[place] = wrong
                message = rejects(testing.range_numbers, *args)
                assert f'Argument {place + 1} of function "range"' in message
        assert "Argument 4 of" in rejects(testing.range_numbers, first, last, step, 1)
    for few in [(), (1,), (1, 5)]:
        assert testing.range_numbers(*few) is None


NUMBERS = [0, 1, 2.5, 3.5, 0.125, 2.675, 7, 12, 999.995, 1234.5, 1234.5678, 123456]
NUMBERS += [1e21, 1e-9, 1.7976931348623157e308, 5e-324, 0.5, 0.05]


def test_a_formatted_number_is_the_decimal_rounded_half_to_even():
    """Read back without its commas, the text is the number as written,
    rounded; the picture says how many digits follow the point."""
    exact = Context(prec=400)
    for number, sign, places, grouped in itertools.product(
        NUMBERS, [1, -1], range(4), [False, True]
    ):
        value = sign * number
        point = "." + "0" * places if places else ""
        text = testing.format_number(value, ("#,##0" if grouped else "0") + point)
        assert text is not None
        whole, _, decimals = text.lstrip("-").partition(".")
        assert len(decimals) == places
        assert re.fullmatch(r"\d{1,3}(,\d{3})*" if grouped else r"\d+", whole)
        assert whole == "0" or whole[0] != "0"
        rounded = Decimal(repr(value)).quantize(
            Decimal(1).scaleb(-places), ROUND_HALF_EVEN, exact
        )
        assert Decimal(text.replace(",", "")) == rounded


def test_a_filled_number_has_its_sign_inside_the_width():
    for value, sign, width in itertools.product(NUMBERS[:12], [1, -1], range(2, 9)):
        number = sign * value
        picture = "0" * width + ";-" + "0" * (width - 1)
        text = testing.format_number(number, picture)
        assert text is not None
        assert int(text) == round(Decimal(repr(number)))
        assert re.fullmatch(r"-?\d+", text)
        assert len(text) == max(width, len(str(int(text))))


def test_what_is_no_number_or_picture_is_undefined_or_refused():
    format_number = testing.format_number
    # A picture the compiler does not write is left to jsonata-python.
    assert format_number(-12, "00000") == "-00012"
    assert format_number() is format_number(None, "0") is None
    for wrong in [*WRONG, "a"]:
        assert "Argument 1 of" in rejects(format_number, wrong, "0")
        assert "Argument 4 of" in rejects(format_number, 1, "0", None, wrong)
    for wrong in [*WRONG, 2, None]:
        assert "Argument 2 of" in rejects(format_number, 1, wrong)
    for wrong in [NULL, True, "x"]:
        assert "Argument 3 of" in rejects(format_number, 1, "0", wrong)


def test_a_number_is_written_as_step_functions_writes_it():
    """Read back, it is the number to 15 significant digits rounded down, or
    exactly where it is whole."""
    for number, sign, power in itertools.product(
        [1.0, 0.1, 2 / 3, 1234567890123456.7, 100.0000000000001, 1.5, 9007199254740993],
        [1, -1],
        [-30, -8, -7, -6, -1, 0, 5, 20, 21, 200],
    ):
        value = sign * number * 10.0**power if power else sign * number
        text = testing.number_text(value)
        assert re.fullmatch(r"-?\d(\d*|(\d*\.\d*[1-9]))(e[+-]\d+)?", text), text
        if value == int(value):
            assert float(text) == float(value)
            assert ("e" in text) == (abs(value) >= 1e21)
        else:
            down = Context(prec=15, rounding=ROUND_FLOOR)
            assert Decimal(text) == down.create_decimal(repr(value))


# Measured: what the text of a number is where the rules are easy to misread.
WRITTEN_NUMBERS = {
    1.0: "1",
    1.5e16: "15000000000000000",
    1.5e21: "1.5e+21",
    1.7976931348623157e308: "1.7976931348623157e+308",
    0.6666666666666666: "0.666666666666666",
    -0.6666666666666666: "-0.666666666666667",
    1234567890123456.7: "1.23456789012345e+15",
    123456789012345.5: "123456789012345",
    100.0000000000001: "1e+2",
    0.0000015: "0.0000015",
    0.00000015: "1.5e-7",
    0.1 + 0.2: "0.3",
}
# Measured: the quote, the backslash and these are escaped, and nothing else.
ESCAPED = ['"', "\\", "\b", "\f", "\n", "\r", "\t"]
AS_IT_IS = ["\x01", "\x7f", "\u2028", "/", "é", "😀", "'", "<"]


def test_a_number_is_written_as_measured():
    assert {n: testing.number_text(n) for n in WRITTEN_NUMBERS} == WRITTEN_NUMBERS


def test_json_text_reads_back_as_the_value_whatever_the_depth():
    values = [*SCALARS, *NESTED, *ESCAPED, *AS_IT_IS, {'k"\x01': [ESCAPED, AS_IT_IS]}]
    for value, depth in itertools.product(values, [None, 0, 1, 3]):
        text = testing.json_text(testing.nulls(value), depth)
        assert json.loads(text, strict=False) == value
        if depth is None:
            assert text == json.dumps(
                value, ensure_ascii=False, separators=(",", ":")
            ) or any(c in text for c in AS_IT_IS)
        elif isinstance(value, (list, dict)):
            lines = text.split("\n")
            shown = json.dumps(value, ensure_ascii=False, indent=2).split("\n")
            indent = "  " * depth
            assert lines[1:] == [indent + line for line in shown[1:]] or "\x01" in text
    for character in ESCAPED:
        assert testing.json_text(character, None) == json.dumps(character)
    for character in AS_IT_IS:
        assert testing.json_text(character, None) == f'"{character}"'


def test_string_is_the_text_itself_or_the_json_of_anything_else():
    for text, prettify in itertools.product(TEXTS, [None, True, False]):
        assert testing.string(text, prettify) == text
    for plain in [0, True, 1.5, None, [], {"a": [None]}]:
        value = testing.nulls(plain)
        compact = testing.string(value)
        assert compact == testing.string(value, None) == testing.string(value, False)
        assert compact is not None
        assert json.loads(compact) == plain
        assert " " not in compact
        pretty = testing.string(value, True)
        assert pretty is not None
        assert json.loads(pretty) == json.loads(compact)
        assert ("\n" in pretty) == (plain == {"a": [None]})
    assert testing.string() is testing.string(None) is None
    for wrong in [NULL, 1, "true", []]:
        assert "Argument 2 of" in rejects(testing.string, 1, wrong)
        assert "Argument 3 of" in rejects(testing.string, 1, True, wrong)


def test_a_timezone_is_a_sign_and_four_digits():
    for sign, digits in itertools.product(["+", "-"], ["0000", "0900", "1130"]):
        assert testing.timezone_of(sign + digits) == sign + digits
    for other in ["utc", "UTC", "Z", "+09:00", "0900", "+900", "+09000", "", *WRONG]:
        assert testing.timezone_of(other) is None


def test_millis_are_the_time_they_count_in_the_timezone_given():
    from_millis = testing.from_millis
    day = 86_400_000
    for days, hours, zone in itertools.product([0, 1, 20_454], range(0, 24, 5), "+-"):
        millis = days * day + hours * 3_600_000
        iso = from_millis(millis)
        assert iso is not None
        assert iso.endswith(f"T{hours:02}:00:00.000Z")
        moved = (hours + (9 if zone == "+" else -9)) % 24
        assert from_millis(millis, "[H01]:[m01]", f"{zone}0900") == f"{moved:02}:00"
        for unread in ["utc", None, NULL, "09:00"]:
            assert from_millis(millis, "[H01]", unread) == f"{hours:02}"
    assert from_millis(1767225600000) == "2026-01-01T00:00:00.000Z"
    for other in [*WRONG, None, "a"]:
        assert from_millis(other) is None
    assert from_millis() is None
    for wrong in [*WRONG, 1]:
        assert "Argument 2 of" in rejects(from_millis, 0, wrong)
        assert "Argument 4 of" in rejects(from_millis, 0, "[H]", "+0900", wrong)


def test_now_is_the_moment_written_as_from_millis_writes_it():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for days, hours, thousandths in itertools.product(
        [0, 58, 364], [0, 9, 23], [0, 7, 999]
    ):
        moment = start + timedelta(days=days, hours=hours, milliseconds=thousandths)
        count = round(moment.timestamp() * 1000)
        assert testing.moment_text(moment) == testing.from_millis(count)
        assert testing.moment_text(moment, None) == testing.from_millis(count)
        for args in [["[H01]:[m01]"], ["[D]", "+0900"], ["[H01]", "utc"]]:
            found = testing.moment_text(moment, *args)
            assert found == testing.from_millis(count, *args)
    for wrong in [*WRONG, 1]:
        assert "Argument 1 of" in rejects(testing.moment_text, start, wrong)
        assert "Argument 3 of" in rejects(testing.moment_text, start, "[H]", "", wrong)


def test_a_seed_gives_one_number_from_0_to_1():
    seeds = [0, 77, -1, 1.5, 1e300, 5e-324]
    numbers = [testing.seeded_number(seed) for seed in seeds]
    assert [testing.random_number(seed) for seed in seeds] == numbers
    assert len(set(numbers)) == len(seeds)
    assert all(0 <= number < 1 for number in numbers)
    assert testing.seeded_number(77.0) == testing.seeded_number(77)
    for wrong in [*WRONG, "seed"]:
        assert "Argument 1 of" in rejects(testing.seeded_number, wrong)
        assert "Argument 2 of" in rejects(testing.random_number, 77, wrong)


# Names an ErrorEquals may list. A name is compared as it is written, so
# States.All is not States.ALL.
LISTED = [
    "States.ALL",
    "States.TaskFailed",
    "States.Timeout",
    "States.Runtime",
    "States.DataLimitExceeded",
    "Oops",
    "States.All",
]
# Errors a state may fail with, beside whether States.TaskFailed catches it.
# States.Runtime is left out: nothing catches it.
RAISED = [
    ("Oops", True),
    ("States.TaskFailed", True),
    ("States.DataLimitExceeded", True),
    ("States.timeout", True),
    ("States.Timeout", False),
    ("States.QueryEvaluationError", False),
]


def test_an_error_is_caught_by_its_name_or_a_wildcard_that_covers_it():
    for size in range(len(LISTED) + 1):
        for picked in combinations(LISTED, size):
            errors = list(picked)
            for error, task_failed_catches in RAISED:
                expected = (
                    error in picked
                    or "States.ALL" in picked
                    or ("States.TaskFailed" in picked and task_failed_catches)
                )
                assert testing.matches(errors, error) is expected, (errors, error)
            assert testing.matches(errors, "States.Runtime") is False, errors
            assert errors == list(picked)


# Each was a distributed Map run in Step Functions: failed items, all of them,
# the count and the percentage tolerated, and whether the Map failed.
EXCEEDED = [
    (1, 3, 0, 0, True),
    (1, 3, 1, 100, False),
    (3, 3, 1, 100, True),
    (3, 3, 3, 100, False),
    (1, 3, 0, 100, False),
    (1, 3, 100_000, 34, False),
    (1, 3, 100_000, 33, True),
    (1, 4, 100_000, 25, False),
    (1, 4, 100_000, 24, True),
    (1, 3, 0, 50, False),
    (3, 3, 0, 50, True),
    (1, 3, 5, 0, False),
    (3, 3, 5, 0, False),
    (2, 3, 1, 90, True),
    (2, 3, 5, 50, True),
    (2, 5, 1, 100, True),
    (2, 5, 2, 100, False),
    (2, 5, 100_000, 34, True),
    (2, 5, 100_000, 39, True),
    (2, 5, 100_000, 40, False),
]


# The fewest failures, among none, 1, 2, 3 and 5 of five items, that TestState
# failed a Map for, by its count and percentage; for 60, where it fails 3 and an
# execution does not, what the execution gave.
FEWEST = {
    (1, 0): 2,
    (2, 0): 3,
    (0, 20): 2,
    (0, 33.3): 2,
    (0, 39.9): 2,
    (0, 40): 3,
    (0, 40.1): 3,
    (0, 0.5): 1,
    (0, 100): None,
    (0, 60): 5,
    (1, 20): 2,
    (1, 60): 2,
    (1, 100): 2,
    (3, 0): 5,
    (3, 20): 2,
    (3, 60): 5,
    (3, 100): 5,
}


def test_failures_exceed_a_threshold_as_step_functions_finds():
    for (count, percentage), fewest in FEWEST.items():
        for failed in [0, 1, 2, 3, 5]:
            fails = fewest is not None and failed >= fewest
            assert testing.exceeds(failed, 5, count, percentage) is fails


def test_failures_that_are_just_the_percentage_are_tolerated():
    """An execution let 3 of 5 through at 60, 2 of 5 at 40, 3 of 10 at 30 and
    1 of 3 at 33.4, and failed 1 of 3 at 33.3."""
    assert testing.exceeds(1, 3, 0, 33.3) is True
    assert testing.exceeds(1, 3, 0, 33.4) is False
    for total in range(1, 400):
        for failed in range(1, total + 1):
            tenths, rest = divmod(1000 * failed, total)
            if not rest:
                assert testing.exceeds(failed, total, 0, tenths / 10) is False
                assert testing.exceeds(failed, total, 0, tenths / 10 - 0.05) is True


def test_failures_exceed_what_a_map_tolerates():
    """More failures, fewer items or a lower threshold never save a Map."""
    for *given, fails in EXCEEDED:
        assert testing.exceeds(*given) is fails
    totals, limits = range(1, 6), [0, 1, 2, 5, 40, 50, 100]
    for total, count, percentage in itertools.product(totals, limits, limits):
        found = [
            testing.exceeds(failed, total, count, percentage)
            for failed in range(total + 1)
        ]
        assert found[0] is False
        assert found == sorted(found)
        first = found.index(True) if True in found else total + 1
        if not count and not percentage:
            assert first == 1
        if count:
            assert first <= count + 1
        if percentage:
            assert first * 100 > percentage * total or first == total + 1 or count
            assert (total + 1) * 100 > percentage * total


# What a Wait reads, measured with TestState: the parts of a timestamp, each
# with what may be written there.
DATES = {"2016-12-05": True, "2016-02-29": True, "2016-02-30": False, "16-12-05": False}
DATES |= {"2016-13-05": False, "20161205": False}
SEPARATORS = {"T": True, "t": True, " ": False, "": False}
CLOCKS = {"21:29:29": True, "21:29": True, "00:00:00.123456789": True, "21": False}
CLOCKS |= {"25:29:29": False, "21:60:29": False, "21:29:29.": False}
CLOCKS |= {"21:29:29.1234567890": False}
OFFSETS = {"Z": True, "z": True, "+09:00": True, "-11:30": True, "": False}
OFFSETS |= {"+0900": False, "+09": False, " Z": False, "Z\n": False}


def test_a_date_time_needs_a_day_and_a_time_that_exist_and_an_offset():
    for parts in itertools.product(
        DATES.items(), SEPARATORS.items(), CLOCKS.items(), OFFSETS.items()
    ):
        text = "".join(part for part, _ in parts)
        assert testing.offset_date_time(text) == all(good for _, good in parts), text


def test_a_wait_reads_whole_seconds_or_a_date_time_and_fails_on_the_rest():
    seconds: list[object] = [0, 0.0, 3, 100_000_000]
    refused: list[object] = [*NESTED, None, True, "", "3", -1, 1.5]
    timestamp = "2016-12-05T21:29:29Z"
    read = "{% $states.input.v %}"

    def waited(field: str, value: object, written: object) -> object:
        try:
            return testing.waited({field: written}, {}, {"input": {"v": value}})
        except testing.Failure as failure:
            return failure.error

    for value in seconds:
        for written in [value, read]:
            assert waited("Seconds", value, written) == (value, None)
    assert waited("Timestamp", timestamp, read) == (None, timestamp)
    error = "States.QueryEvaluationError"
    for value in refused:
        assert waited("Seconds", value, value) == error
        assert waited("Timestamp", value, value) == error
    assert waited("Seconds", timestamp, read) == error
    assert waited("Timestamp", 1480973369, read) == error


# What a Task's timeouts take of whole numbers, in an Express execution
# (measured): a timeout of 0 has passed already.
LIMITS = {
    0: None,
    1: None,
    99_999_999: None,
    100_000_000: "States.QueryEvaluationError",
}
TIMED_OUT = {("TimeoutSeconds", 0): "States.Timeout"}


def test_a_task_takes_as_many_seconds_as_step_functions_does():
    for field in ["TimeoutSeconds", "HeartbeatSeconds"]:
        state = {"Type": "Task", "Resource": LAMBDA, "End": True}
        state[field] = "{% $states.input.v %}"
        for seconds, error in LIMITS.items():
            error = TIMED_OUT.get((field, seconds), error)
            for given in [seconds, float(seconds)]:
                ran = testing.run(machine(state), {"v": given}, lambda call: "done")
                assert ran.error == error, (field, given)
                assert len(ran.calls) == (error is None), (field, given)


def test_a_field_takes_whole_numbers_of_0_or_more_only():
    """As TestState reads MaxItemsPerBatch and ToleratedFailureCount."""
    for number in range(4):
        for given in [number, float(number)]:
            read = testing.whole("Field", given)
            assert (read, type(read)) == (number, int)
    for given in [*NESTED, None, True, False, "", "2", -1, -1.0, 0.5, 1.5]:
        with pytest.raises(testing.Failure, match="^States.Query.*Field is") as failure:
            testing.whole("Field", given)
        assert failure.value.error == "States.QueryEvaluationError"


def test_a_percentage_is_a_number_from_0_to_100():
    for given in [0, 0.0, 0.5, 1.5, 33.3, 99.9, 100]:
        assert testing.share("Field", given) == given
    for given in [*NESTED, None, True, "", "2", -1, -0.1, 100.1, 101]:
        with pytest.raises(testing.Failure, match="Field is") as failure:
            testing.share("Field", given)
        assert failure.value.error == "States.QueryEvaluationError"


ITEMS: list[object] = [None, 0, "a", [], [1, None], {}, {"Key": 1}, {"Value": [2]}]


def test_a_map_runs_over_each_item_in_order_with_what_map_item_has():
    """As TestState gives $states.context.Map.Item."""
    assert testing.map_items({"a": 1, "b": 2}, True, "STATE_DATA") == [
        {"Index": 0, "Key": "a", "Value": 1, "Source": "STATE_DATA"},
        {"Index": 1, "Key": "b", "Value": 2, "Source": "STATE_DATA"},
    ]
    for size, source in itertools.product(range(4), [None, "STATE_DATA"]):
        for items in itertools.product(ITEMS, repeat=size):
            origin = {} if source is None else {"Source": source}
            listed = [{"Index": i, "Value": v, **origin} for i, v in enumerate(items)]
            for distributed in [False, True]:
                assert testing.map_items(list(items), distributed, source) == listed
            keys = "xyz"[:size]
            keyed = dict(zip(keys, items, strict=True))
            found = testing.map_items(keyed, True, source)
            assert found == [
                {**item, "Key": key} for item, key in zip(listed, keys, strict=True)
            ]
    refused = [*itertools.product([None, 5, "x", True], [False, True]), ({}, False)]
    for items, distributed in refused:
        with pytest.raises(testing.Failure) as failure:
            testing.map_items(items, distributed, None)
        assert failure.value.error == "States.QueryEvaluationError"


def test_an_item_no_selector_changes_is_passed_on_as_it_is():
    for value, source in itertools.product(ITEMS, [{}, {"Source": "STATE_DATA"}]):
        item = {"Index": 1, "Value": value, **source}
        assert testing.unselected(item) == value
        assert testing.unselected({**item, "Key": "a"}) == {"Key": "a", "Value": value}


# What TestState gave the children of a Map over five items, by its
# ItemBatcher.
BATCHES: list[tuple[dict[str, object], list[object]]] = [
    ({"MaxItemsPerBatch": 0}, [{"Items": [1, 2, 3, 4, 5]}]),
    ({"MaxItemsPerBatch": 1000}, [{"Items": [1, 2, 3, 4, 5]}]),
    ({"MaxInputBytesPerBatch": 1000}, [{"Items": [1, 2, 3, 4, 5]}]),
    ({"MaxItemsPerBatch": 3}, [{"Items": [1, 2, 3]}, {"Items": [4, 5]}]),
    (
        {"MaxItemsPerBatch": 2.0, "BatchInput": {"k": 2}},
        [
            {"BatchInput": {"k": 2}, "Items": [1, 2]},
            {"BatchInput": {"k": 2}, "Items": [3, 4]},
            {"BatchInput": {"k": 2}, "Items": [5]},
        ],
    ),
]


def test_batches_hold_every_item_once_in_order_and_are_full_but_the_last():
    for batcher, inputs in BATCHES:
        assert [b for b, _ in testing.batches([1, 2, 3, 4, 5], batcher)] == inputs
    assert testing.batches([], {"MaxItemsPerBatch": 2, "BatchInput": 1}) == []
    shares: list[dict[str, object]] = [{}, {"BatchInput": None}, {"BatchInput": {}}]
    for length, size, shared in itertools.product(range(7), range(1, 8), shares):
        items: list[object] = [[i] for i in range(length)]
        made = testing.batches(items, {"MaxItemsPerBatch": size, **shared})
        held = []
        for child, taken in made:
            assert isinstance(child, dict)
            batch = child.pop("Items")
            assert child == shared
            assert taken == len(batch) > 0
            held.append(batch)
        assert [item for batch in held for item in batch] == items
        assert all(len(batch) == size for batch in held[:-1])
        assert all(len(batch) <= size for batch in held)
    for size in [-1, 1.5, "2", None, True, [2]]:
        with pytest.raises(testing.Failure, match="MaxItemsPerBatch is"):
            testing.batches([1, 2], {"MaxItemsPerBatch": size})


def test_a_result_writer_gives_where_the_results_are():
    for label, bucket, prefix in itertools.product(["map", "x"], ["b", "c"], ["", "p"]):
        writer = {"Resource": "r", "Arguments": {"Bucket": bucket, "Prefix": prefix}}
        result = testing.written(label, writer)
        run = result.pop("MapRunArn")
        assert isinstance(run, str)
        assert run.split(":")[5] == "mapRun"
        assert run.split("/")[1].split(":")[0] == label
        key = f"{prefix}/run/manifest.json"
        assert result == {"ResultWriterDetails": {"Bucket": bucket, "Key": key}}


def test_flattened_results_have_the_items_of_each_list_in_its_place():
    orders = [{"order_id": str(number)} for number in range(4)]
    listed: list[object] = [orders[:2], orders[2:]]
    assert testing.formatted(listed, "COMPACT") == listed
    assert testing.formatted(listed, "FLATTEN") == orders
    for size in range(4):
        for results in itertools.product(ITEMS, repeat=size):
            given = copy.deepcopy(list(results))
            assert testing.formatted(list(results), "COMPACT") == given
            left = testing.formatted(list(results), "FLATTEN")
            for result in results:
                for item in result if isinstance(result, list) else [result]:
                    assert left.pop(0) == item
            assert left == []
            assert list(results) == given


# The sets of fields the documentation of ResultWriter lets it have.
SAVED = {"Resource", "Arguments"}
WRITER_FIELDS = [SAVED, {"WriterConfig"}, {*SAVED, "WriterConfig"}]


def written_with(fields: tuple[str, ...], config: object = None) -> dict:
    """A ResultWriter that has the fields."""
    whole = {
        "Resource": "arn:aws:states:::s3:putObject",
        "Arguments": {"Bucket": "b", "Prefix": "p"},
        "WriterConfig": config,
    }
    return {field: whole[field] for field in fields}


def test_a_result_writer_has_the_fields_the_documentation_lets_it_have():
    names = ["Resource", "Arguments", "WriterConfig"]
    for size in range(4):
        for fields in combinations(names, size):
            state = {"ResultWriter": written_with(fields)}
            if set(fields) in WRITER_FIELDS:
                testing.check_resources("m", state)
            else:
                with pytest.raises(testing.InvalidDefinition, match="m.ResultWriter: "):
                    testing.check_resources("m", state)
    for size in range(3):
        for keys in combinations(["Bucket", "Prefix"], size):
            arguments = dict.fromkeys(keys, "{% $x %}")
            writer = {**written_with(("Resource",)), "Arguments": arguments}
            if size == 2:
                testing.check_resources("m", {"ResultWriter": writer})
            else:
                with pytest.raises(testing.InvalidDefinition, match="in Arguments"):
                    testing.check_resources("m", {"ResultWriter": writer})
    # What an expression gives is not known before the run.
    writer = {**written_with(("Resource",)), "Arguments": "{% $x %}"}
    testing.check_resources("m", {"ResultWriter": writer})


def test_an_item_reader_has_a_resource():
    for arguments in [{}, {"Arguments": {}}, {"ReaderConfig": {"InputType": "JSON"}}]:
        reader = {"Resource": "arn:aws:states:::s3:getObject", **arguments}
        testing.check_resources("m", {"ItemReader": reader})
        with pytest.raises(testing.InvalidDefinition, match="there is no Resource"):
            testing.check_resources("m", {"ItemReader": arguments})
    testing.check_resources("m", {})


def test_a_result_is_formatted_only_where_what_it_becomes_is_documented():
    transformations = ["NONE", "COMPACT", "FLATTEN", "{% $x %}", None]
    types = ["JSON", "JSONL", "{% $x %}", None]
    tolerances = [{}, {"ToleratedFailureCount": 1}, {"ToleratedFailurePercentage": 5}]
    fields = [tuple(sorted(allowed)) for allowed in WRITER_FIELDS]
    for how, kind, tolerance, held in itertools.product(
        transformations, types, tolerances, fields
    ):
        named = {"Transformation": how, "OutputType": kind}
        config = {key: value for key, value in named.items() if value is not None}
        state = {"ResultWriter": written_with(held, config), **tolerance}
        known = (how, kind) == ("COMPACT", "JSON") or (
            (how, kind) == ("FLATTEN", "JSON") and not tolerance
        )
        # Where the results are written, the result says where, however they
        # are formatted.
        if known or "Resource" in held:
            testing.check_interpreted("m", state)
        else:
            with pytest.raises(testing.Unsupported, match="m.ResultWriter: "):
                testing.check_interpreted("m", state)


def test_items_come_from_one_place():
    reader = {"Resource": "arn:aws:states:::s3:listObjectsV2"}
    for state in [{}, {"Items": [1]}, {"ItemReader": reader}]:
        testing.check_interpreted("m", state)
    with pytest.raises(testing.Unsupported, match="m: Items is not run with an Item"):
        testing.check_interpreted("m", {"Items": [1], "ItemReader": reader})


def test_a_map_gives_what_its_result_writer_says():
    items = [[1, 2], 3, [], [[4]]]
    for how, fields in itertools.product(["COMPACT", "FLATTEN"], WRITER_FIELDS):
        config = {"Transformation": how, "OutputType": "JSON"}
        writer = written_with(tuple(sorted(fields)), config)
        state = {**labelled("L", "x"), "Items": items, "ResultWriter": writer}
        output = testing.run(machine(ends(state)), None).output
        if "Resource" in fields:
            assert isinstance(output, dict)
            assert output["ResultWriterDetails"]["Bucket"] == "b"
        else:
            assert output == (items if how == "COMPACT" else [1, 2, 3, [4]])


def test_a_condition_is_a_boolean_or_a_failure():
    for value in [*SCALARS, *NESTED]:
        for written in [value, "{% $v %}"]:
            rule = {"Condition": written}
            if value is True or value is False:
                assert testing.condition(rule, {"v": value}, FRAME) is value
            else:
                with pytest.raises(testing.Failure) as failure:
                    testing.condition(rule, {"v": value}, FRAME)
                assert failure.value.error == "States.QueryEvaluationError"


# What a field takes of what an expression gives it, in Step Functions; the
# state fails on the rest (TestState; measured).
TAKEN: dict[tuple[str, str], Callable[[object], bool]] = {
    ("Fail", "Error"): lambda value: isinstance(value, str),
    ("Fail", "Cause"): lambda value: isinstance(value, str),
    ("Map", "MaxConcurrency"): lambda value: type(value) in (int, float),
    ("Task", "HeartbeatSeconds"): lambda value: type(value) in (int, float),
}


def test_a_state_fails_on_what_a_field_does_not_take():
    processor = {"StartAt": "p", "States": {"p": {"Type": "Pass", "End": True}}}
    fields: dict[str, dict[str, object]] = {
        "Fail": {"Error": "Failed", "Cause": "why"},
        "Map": {"Items": [1], "ItemProcessor": processor, "End": True},
        "Task": {"Resource": LAMBDA, "End": True, "Output": [1]},
    }
    values: list[object] = [*SCALARS, *NESTED, 0, 2.0, 7, -1, "2"]
    for ((kind, field), takes), given in itertools.product(TAKEN.items(), values):
        state = {"Type": kind, **fields[kind], field: "{% $states.input.v %}"}
        ran = testing.run(machine(state), {"v": given}, lambda call: None)
        said = (kind, field, given)
        if not takes(given) or given in (-1, 1.5):
            assert ran.error == "States.QueryEvaluationError", said
        elif kind != "Fail":
            assert ran.output == [1], said
        else:
            expected = {**fields[kind], field: given}
            assert {"Error": ran.error, "Cause": ran.cause} == expected, said


def test_a_catcher_reads_the_cause_of_a_fail_or_null():
    for written, cause in [({}, None), ({"Cause": ""}, ""), ({"Cause": "why"}, "why")]:
        fail = {"Type": "Fail", "Error": "Failed", **written}
        assert testing.run(machine(fail), {}).cause == cause
        branch = {"StartAt": "f", "States": {"f": fail}}
        catcher = {"ErrorEquals": ["Failed"], "Next": "done"}
        state = {"Type": "Parallel", "Branches": [branch], "End": True}
        definition = machine({**state, "Catch": [catcher]})
        definition["States"]["done"] = {"Type": "Succeed"}
        assert testing.run(definition, {}).output == {"Error": "Failed", "Cause": cause}


def test_a_choice_no_rule_of_which_matches_fails_past_every_catcher():
    choice = {"Type": "Choice", "Choices": [{"Condition": False, "Next": "done"}]}
    branch = {"StartAt": "c", "States": {"c": choice, "done": {"Type": "Succeed"}}}
    catcher = {"ErrorEquals": ["States.ALL"], "Next": "caught"}
    state = {"Type": "Parallel", "Branches": [branch], "End": True}
    definition = machine({**state, "Catch": [catcher]})
    definition["States"]["caught"] = {"Type": "Succeed"}
    assert testing.run(definition, {}).error == "States.Runtime"


def test_assign_and_output_read_the_variables_from_before():
    variables = {"x": 1, "y": 2}
    codes = ["{% $x %}", "{% $y %}", "{% $x + $y %}", 5]
    values = [1, 2, 3, 5]
    given = dict(variables)
    for (first, one), (second, two), (output, three) in itertools.product(
        list(zip(codes, values, strict=False)), repeat=3
    ):
        fields = {"Assign": {"x": first, "y": second}, "Output": output}
        for keys in itertools.chain.from_iterable(
            combinations(fields, size) for size in range(3)
        ):
            assigned, found = testing.settled(
                {key: fields[key] for key in keys}, variables, FRAME, "default"
            )
            assert assigned == ({"x": one, "y": two} if "Assign" in keys else {})
            assert found == (three if "Output" in keys else "default")
            assert variables == given


def test_the_context_object_holds_the_input_and_the_start_time():
    """Its values are the placeholders docs/testing.md lists."""
    for given, start in itertools.product([*SCALARS, *NESTED], ["then", "now"]):
        assert testing.execution_context(given, start) == {
            "Execution": {
                "Id": "arn:aws:states:us-east-1:123456789012:execution:"
                "machine:execution",
                "Input": given,
                "Name": "execution",
                "RoleArn": "arn:aws:iam::123456789012:role/machine",
                "StartTime": start,
                "RedriveCount": 0,
            },
            "StateMachine": {
                "Id": "arn:aws:states:us-east-1:123456789012:stateMachine:machine",
                "Name": "machine",
            },
        }


def test_a_state_adds_its_name_its_retries_and_a_token_where_it_has_one():
    """A callback Task and a .sync one have a token; a request-response one
    has none (measured)."""
    context = {"Execution": {"StartTime": "then"}, "StateMachine": {"Name": "m"}}
    given = copy.deepcopy(context)
    resource = "arn:aws:states:::states:startExecution"
    kinds = ["Task", "Parallel", "Map", "Pass", "Wait", "Choice", "Succeed", "Fail"]
    for kind, name, retries in itertools.product(kinds, ["s", "é"], [0, 2]):
        for suffix in ["", ".sync", ".sync:2", ".waitForTaskToken"]:
            state = {"Type": kind}
            if kind == "Task":
                state["Resource"] = resource + suffix
            found = testing.entered(context, name, state, retries)
            counts = {"RetryCount": retries} if kind in kinds[:3] else {}
            assert found == {
                **context,
                "State": {"EnteredTime": "then", "Name": name, **counts},
                **({"Task": {"Token": "token"}} if kind == "Task" and suffix else {}),
            }
            assert context == given


def test_a_state_goes_where_it_says_with_what_is_assigned_on_the_way():
    own, rule, catcher = {"x": 1}, {"y": 2}, {"z": 3}
    ways = {
        "Next": ("a", [("a", own)]),
        "Default": ("b", [("b", own)]),
        "Choices": ([{"Next": "c", "Assign": rule}, {"Next": "d"}], None),
        "Catch": ([{"Next": "e", "Assign": catcher}], None),
    }
    expected = {
        "Next": [("a", own)],
        "Default": [("b", own)],
        "Choices": [("c", rule), ("d", {})],
        "Catch": [("e", catcher)],
    }
    for size in range(len(ways) + 1):
        for keys in combinations(ways, size):
            state = {"Assign": own, **{key: ways[key][0] for key in keys}}
            found = testing.transitions(state)
            assert found == [way for key in keys for way in expected[key]]


def test_what_reaches_a_state_is_every_state_with_a_path_to_it():
    names = "abcd"
    paths = [(one, other) for one in names for other in names if one != other]
    for picked in itertools.chain.from_iterable(
        combinations(paths, size) for size in range(5)
    ):
        states: dict[str, dict[str, object]] = {
            name: {"Choices": [{"Next": to} for at, to in picked if at == name]}
            for name in names
        }
        # A path of four states has three steps.
        expected = {
            start
            for start in names
            for path in itertools.permutations(names, 4)
            for end in range(4)
            if path[0] == start
            and path[end] == "a"
            and all(step in picked for step in itertools.pairwise(path[: end + 1]))
        }
        assert testing.reaching(states, "a") == expected


def test_every_state_is_found_once_however_deep():
    done = {"Type": "Succeed"}
    for branches, deep in itertools.product(range(3), range(4)):
        inner: dict[str, object] = {"StartAt": "x", "States": {"x": done}}
        names = ["x"]
        for level in range(deep):
            others = [
                {"StartAt": f"b{level}{i}", "States": {f"b{level}{i}": done}}
                for i in range(branches)
            ]
            holding = (
                {"Type": "Parallel", "Branches": [inner, *others]}
                if level % 2
                else {"Type": "Map", "ItemProcessor": inner}
            )
            names = [f"n{level}", *names]
            names += [f"b{level}{i}" for i in range(branches if level % 2 else 0)]
            inner = {"StartAt": f"n{level}", "States": {f"n{level}": holding}}
        assert [name for name, _ in testing.every_state(inner)] == names


def test_the_fields_of_states_are_those_a_path_names_first():
    """Step Functions looks at a path that starts at $states (measured)."""
    fields = ["input", "result", "context", "errorOutput", "foo"]
    wrapped = ["{}", "[{}]", "$count([{}])", "$map([1], function($v) {{ {} }})"]
    wrapped += ["{{'k': {}}}", "1 + {}", "({}; 1)", "$x[{} = 1]"]
    for size in range(3):
        for picked in itertools.permutations(fields, size):
            for shape in wrapped:
                read = [f"$states.{f}.x[0]" for f in picked] or ["1"]
                read = [r.replace("states.foo", "states.`foo`") for r in read]
                code = " & ".join(shape.format(r) for r in read)
                assert testing.states_fields(jsonata.Jsonata(code).ast) == set(picked)
    for other in ["$states", "'$states.result'", "$x.result", "($states).result"]:
        assert testing.states_fields(jsonata.Jsonata(other).ast) == set()


# What ValidateStateMachineDefinition rejects and accepts (measured).
TASK = {"Type": "Task", "Resource": LAMBDA, "Arguments": {"FunctionName": "f"}}
DONE = {"Type": "Succeed"}


def states(start: str, **named: dict) -> dict:
    return {"QueryLanguage": "JSONata", "StartAt": start, "States": named}


def assigning(name: str = "b") -> dict:
    """A branch that assigns x."""
    state = {"Type": "Pass", "Assign": {"x": 2}, "End": True}
    return {"StartAt": name, "States": {name: state}}


def fan(**fields: object) -> dict:
    return {"Type": "Parallel", "Branches": [assigning()], **fields}


def pass_to(target: str, **fields: object) -> dict:
    return {"Type": "Pass", "Next": target, **fields}


def assigns_x(target: str) -> dict:
    return pass_to(target, Assign={"x": 1})


def ends(state: dict) -> dict:
    return {**state, "End": True}


def choice(rule: dict, default: str, **fields: object) -> dict:
    return {
        "Type": "Choice",
        "Choices": [{"Condition": "{% true %}", **rule}],
        "Default": default,
        **fields,
    }


PASS = {"Type": "Pass"}


def processing(**named: dict) -> dict:
    """A Map whose processor has these states, starting at the first."""
    processor = {"StartAt": next(iter(named)), "States": named}
    return ends({"Type": "Map", "Items": [1], "ItemProcessor": processor})


def labelled(label: str, name: str) -> dict:
    """A distributed Map of a Label, whose processor has one state."""
    processor = {
        "ProcessorConfig": {"Mode": "DISTRIBUTED", "ExecutionType": "STANDARD"},
        "StartAt": name,
        "States": {name: DONE},
    }
    return {"Type": "Map", "Items": [1], "Label": label, "ItemProcessor": processor}


def output(code: object, state: dict | None = None) -> dict:
    return states("a", a=ends({**(state or {"Type": "Pass"}), "Output": code}))


def caught(**fields: object) -> dict:
    catcher = {"ErrorEquals": ["States.ALL"], "Next": "s", **fields}
    return states("t", t=ends({**TASK, "Catch": [catcher]}), s=DONE)


def mapped(mode: str) -> dict:
    processor = {"ProcessorConfig": {"Mode": mode}, **assigning()}
    return states(
        "a",
        a=assigns_x("p"),
        p=ends({"Type": "Map", "Items": [1], "ItemProcessor": processor}),
    )


# What Step Functions rejects, each with the message.
REJECTED: list[tuple[dict, str]] = [
    (output("{% (1 %}"), r"a.Output: \(1 does not parse"),
    (output("{% 1e400 %}"), "a.Output: 1e400 does not parse"),
    (output("{% 1 /* c %}"), r"a.Output: 1 /\* c does not parse"),
    (output({"k": ["{% (1 %}"]}), "a.Output: .* does not parse"),
    (
        states("a", a=ends({"Type": "Pass", "Assign": {"Comment": "{% (1 %}"}})),
        "a.Assign: .* does not parse",
    ),
    (states("zz", a=ends({"Type": "Pass"})), "StartAt: there is no state zz"),
    (states("a", a=pass_to("zz")), "a: there is no state zz to go to"),
    (
        states("a", a=choice({"Next": "a"}, "zz")),
        "a: there is no state zz to go to",
    ),
    (caught(Next="zz"), "t: there is no state zz to go to"),
    (output("{% $states.result %}"), r"a.Output: \$states has no result here"),
    (output("{% $states.result.x %}"), r"\$states has no result"),
    (output("{% $states.result[0] %}"), r"\$states has no result"),
    (output("{% $states.`result` %}"), r"\$states has no result"),
    (output("{% $count([$states.result]) %}"), r"\$states has no result"),
    (output("{% $states.foo %}"), r"\$states has no foo"),
    (output("{% $states.result %}", {"Type": "Wait", "Seconds": 0}), "result"),
    (
        states("a", a={**DONE, "Output": "{% $states.result %}"}),
        r"a.Output: \$states has no result",
    ),
    (
        states("a", a=ends({"Type": "Pass", "Assign": {"v": "{% $states.result %}"}})),
        r"a.Assign: \$states has no result",
    ),
    (
        states(
            "a",
            a=choice({"Next": "s", "Output": "{% $states.result %}"}, "s"),
            s=DONE,
        ),
        r"a.Choices: \$states has no result",
    ),
    (
        states("t", t=ends({**TASK, "Arguments": "{% $states.result %}"})),
        r"t.Arguments: \$states has no result",
    ),
    (
        output("{% $states.errorOutput %}", TASK),
        r"a.Output: \$states has no errorOutput",
    ),
    (
        states("a", a={"Type": "Fail", "Cause": "{% $states.errorOutput %}"}),
        r"a.Cause: \$states has no errorOutput",
    ),
    (caught(Output="{% $states.result %}"), r"t.Catch: \$states has no result"),
    (
        states("a", a=assigns_x("p"), p=ends(fan())),
        "b: x is assigned on the way into this branch",
    ),
    (
        states("c", c=choice({"Next": "p", "Assign": {"x": 1}}, "p"), p=ends(fan())),
        "b: x is assigned",
    ),
    (
        states(
            "c",
            c=choice({"Next": "a"}, "p"),
            a=assigns_x("p"),
            p=ends(fan()),
        ),
        "b: x is assigned",
    ),
    (
        states(
            "p",
            p=fan(Next="a"),
            a=assigns_x("c"),
            c=choice({"Next": "p"}, "s"),
            s=DONE,
        ),
        "b: x is assigned",
    ),
    (
        states(
            "p",
            p=fan(Assign={"x": 1}, Next="c"),
            c=choice({"Next": "p"}, "s"),
            s=DONE,
        ),
        "b: x is assigned",
    ),
    (
        states(
            "q",
            q=pass_to("p", Assign={"x": 1}),
            p=ends(fan()),
        ),
        "b: x is assigned",
    ),
    (
        states(
            "t",
            t={
                **TASK,
                "Next": "p",
                "Catch": [
                    {"ErrorEquals": ["States.ALL"], "Assign": {"x": 1}, "Next": "p"}
                ],
            },
            p=ends(fan()),
        ),
        "b: x is assigned",
    ),
    (
        states(
            "a",
            a=assigns_x("p"),
            p=ends(
                {
                    "Type": "Parallel",
                    "Branches": [{"StartAt": "q", "States": {"q": ends(fan())}}],
                }
            ),
        ),
        "b: x is assigned",
    ),
    (
        states(
            "p",
            p=ends(
                {
                    "Type": "Parallel",
                    "Branches": [
                        {
                            "StartAt": "a",
                            "States": {"a": assigns_x("q"), "q": ends(fan())},
                        }
                    ],
                }
            ),
        ),
        "b: x is assigned",
    ),
    (mapped("INLINE"), "b: x is assigned"),
    (mapped("DISTRIBUTED"), "b: x is assigned"),
    # A state no state goes to, however far what it goes to leads.
    (states("a", a=ends(PASS), b=DONE), "b: no state goes to it"),
    (states("a", a=ends(PASS), b=pass_to("a")), "b: no state goes to it"),
    (states("a", a=ends(PASS), b=pass_to("c"), c=DONE), "b: no state goes to it"),
    (states("a", a=processing(x=DONE, y=DONE)), "y: no state goes to it"),
    # No state ends anything.
    (states("a", a=pass_to("a")), "States: no state ends the execution"),
    (
        states("a", a=choice({"Next": "b"}, "a"), b=pass_to("a")),
        "States: no state ends the execution",
    ),
    # A name or a Label used twice, in branches and Maps too.
    (
        states("p", p={**fan(), "Next": "b"}, b=DONE),
        "b: another state has this name",
    ),
    (
        states(
            "p",
            p=ends({"Type": "Parallel", "Branches": [assigning(), assigning()]}),
        ),
        "b: another state has this name",
    ),
    (states("a", a=processing(a=DONE)), "a: another state has this name"),
    (
        states("m", m={**labelled("L", "x"), "Next": "n"}, n=ends(labelled("L", "y"))),
        "n: another Map has the Label L",
    ),
]


def inside(definition: dict, shape: str) -> dict:
    """The same states in a branch, or in the processor of a Map."""
    held = {key: definition[key] for key in ("StartAt", "States")}
    if shape == "branch":
        other = {"StartAt": "beside", "States": {"beside": DONE}}
        holder: dict[str, object] = {"Type": "Parallel", "Branches": [other, held]}
    else:
        holder = {"Type": "Map", "Items": [], "ItemProcessor": held}
    return states("outer", outer=ends(holder))


@pytest.mark.parametrize("shape", ["alone", "branch", "processor"])
def test_what_step_functions_rejects_is_rejected_wherever_it_is(shape):
    for definition, message in REJECTED:
        given = copy.deepcopy(definition)
        if shape != "alone":
            if "no state ends" in message:
                continue
            definition = inside(definition, shape)
        with pytest.raises(testing.InvalidDefinition, match=message):
            testing.check(definition)
        assert shape != "alone" or definition == given


# What Step Functions accepts, each easy to take for one it rejects.
ACCEPTED: list[dict] = [
    *[
        states("a", a=ends({"Type": "Pass", "Comment": "{% (1 %}"})),
        states("a", a=choice({"Next": "s", "Comment": "{% (1 %}"}, "s"), s=DONE),
        caught(Comment="{% (1 %}"),
        output("{% '$states.result' %}"),
        output("{% $states.input.result %}"),
        output("{% ($states).result %}"),
        output("{% $states.input.x.$states.qux %}"),
        output("{% [$states, $states.input, $states.context] %}"),
        output("{% $states.result %}", TASK),
        output("{% $map([1], function($v) { $states.result }) %}", TASK),
        states("t", t=ends({**TASK, "Assign": {"v": "{% $states.result %}"}})),
        output("{% $states.result %}", fan()),
        caught(Output="{% [$states.errorOutput.Cause, $states.input] %}"),
        caught(Assign={"e": "{% $states.errorOutput %}"}),
        states("p", p=fan(Next="a"), a=ends({"Type": "Pass", "Assign": {"x": 1}})),
        states("p", p=ends(fan(Assign={"x": 1}))),
        states(
            "p",
            p=ends(
                fan(
                    Catch=[
                        {"ErrorEquals": ["States.ALL"], "Assign": {"x": 1}, "Next": "s"}
                    ]
                )
            ),
            s=DONE,
        ),
        states(
            "t",
            t={
                **TASK,
                "Assign": {"x": 1},
                "Next": "s",
                "Catch": [{"ErrorEquals": ["States.ALL"], "Next": "p"}],
            },
            s=DONE,
            p=ends(fan()),
        ),
        states(
            "c",
            c=choice({"Next": "s", "Assign": {"x": 1}}, "p"),
            s=DONE,
            p=ends(fan()),
        ),
        states(
            "c",
            c=choice({"Next": "p"}, "s", Assign={"x": 1}),
            s=DONE,
            p=ends(fan()),
        ),
        states(
            "t",
            t={
                **TASK,
                "Next": "p",
                "Catch": [
                    {"ErrorEquals": ["States.ALL"], "Assign": {"x": 1}, "Next": "s"}
                ],
            },
            s=DONE,
            p=ends(fan()),
        ),
        states(
            "p",
            p={
                "Type": "Parallel",
                "Branches": [{"StartAt": "q", "States": {"q": ends(fan())}}],
                "Next": "a",
            },
            a=ends({"Type": "Pass", "Assign": {"x": 1}}),
        ),
        states(
            "p",
            p=ends({"Type": "Parallel", "Branches": [assigning("b"), assigning("c")]}),
        ),
        # States that only states nothing goes to go to, or that go to
        # themselves, are not reported.
        states("a", a=ends(PASS), b=pass_to("c"), c=pass_to("b")),
        states("a", a=ends(PASS), z=pass_to("z")),
        # A state only a catcher or a Default goes to.
        states("a", a=choice({"Next": "b"}, "c"), b=DONE, c=DONE),
        # A Label may be a state's name.
        states("L", L=ends(labelled("L", "x"))),
    ],
    # The end may be in a branch, and a branch needs none of its own.
    *[
        # The end may be in a branch, and a branch needs none of its own.
        states(
            "p",
            p={**fan(), "Next": "q"},
            q=choice({"Next": "q"}, "p"),
        ),
        states("a", a=processing(x=pass_to("x"))),
    ],
]


@pytest.mark.parametrize("shape", ["alone", "branch", "processor"])
def test_what_step_functions_accepts_is_accepted_wherever_it_is(shape):
    for definition in ACCEPTED:
        given = copy.deepcopy(definition)
        testing.check(definition if shape == "alone" else inside(definition, shape))
        assert definition == given


# What the runner does not interpret, each with the message.
UNSUPPORTED: list[tuple[dict, str]] = [
    (
        {"StartAt": "s", "States": {"s": {"Type": "Pass", "End": True}}},
        "s: the state is in JSONPath, as the definition does not set QueryLanguage",
    ),
    (
        {
            "QueryLanguage": "JSONPath",
            "StartAt": "s",
            "States": {"s": {"Type": "Pass", "End": True}},
        },
        "s: the state is in JSONPath",
    ),
    (
        {
            "StartAt": "m",
            "States": {
                "m": {
                    "Type": "Map",
                    "QueryLanguage": "JSONata",
                    "Items": [1],
                    "ItemProcessor": {
                        "StartAt": "p",
                        "States": {"p": {"Type": "Pass", "End": True}},
                    },
                    "End": True,
                }
            },
        },
        "p: the state is in JSONPath",
    ),
    (
        machine({"Type": "Pass", "QueryLanguage": "JSONPath", "End": True}),
        "s: QueryLanguage JSONPath is not run",
    ),
    (machine({"Type": "Activity"}), "s: the state type Activity is not run"),
    (
        machine({"Type": "Pass", "Result": {}, "End": True}),
        "s: Result is not run",
    ),
    (
        machine({"Type": "Task", "Resource": LAMBDA, "Parameters": {}}),
        "s: Parameters is not run",
    ),
    (
        {**machine({"Type": "Succeed"}), "Extra": 1},
        "the definition: Extra is not run",
    ),
    (
        machine(
            {
                "Type": "Task",
                "Resource": LAMBDA,
                "Catch": [{"ErrorEquals": ["A"], "Next": "s", "ResultPath": "$"}],
                "End": True,
            }
        ),
        "s.Catch: ResultPath is not run",
    ),
    (
        machine(
            {
                "Type": "Choice",
                "Choices": [{"Variable": "$.a", "BooleanEquals": True, "Next": "s"}],
            }
        ),
        "s.Choices: Variable is not run",
    ),
    (
        machine(
            {
                "Type": "Parallel",
                "Branches": [
                    {
                        "StartAt": "t",
                        "States": {
                            "t": {"Type": "Pass", "Parameters": {}, "End": True}
                        },
                    }
                ],
                "End": True,
            }
        ),
        "t: Parameters is not run",
    ),
    (
        machine(
            {
                "Type": "Map",
                "Items": [],
                "ItemProcessor": {
                    "StartAt": "t",
                    "States": {"t": {"Type": "Succeed"}},
                    "Extra": 1,
                },
                "End": True,
            }
        ),
        "s.ItemProcessor: Extra is not run",
    ),
    (
        machine(
            {
                "Type": "Map",
                "Items": [],
                "ItemBatcher": {"MaxItemsPerBatch": 1, "Extra": 1},
                "ItemProcessor": {
                    "ProcessorConfig": {"Mode": "DISTRIBUTED"},
                    "StartAt": "t",
                    "States": {"t": {"Type": "Succeed"}},
                },
                "End": True,
            }
        ),
        "s.ItemBatcher: Extra is not run",
    ),
    *[
        (
            machine(
                {
                    "Type": "Map",
                    field: "{% $states.input %}",
                    "ItemProcessor": {
                        "StartAt": "t",
                        "States": {"t": {"Type": "Succeed"}},
                    },
                    "End": True,
                }
            ),
            f"s: {field} is run by sfnx.testing only written as an object",
        )
        for field in ["ItemReader", "ItemBatcher", "ResultWriter"]
    ],
]


def test_what_the_runner_does_not_interpret_is_unsupported():
    for definition, message in UNSUPPORTED:
        with pytest.raises(testing.Unsupported, match=message):
            testing.check(definition)


def test_a_state_is_in_its_own_language_or_the_definition_s():
    """A Succeed or a Fail with no field JSONPath reads otherwise does the
    same in both, so it runs in either."""
    same = [
        {"Type": "Succeed"},
        {"Type": "Succeed", "Comment": "done"},
        {"Type": "Fail"},
        {"Type": "Fail", "Error": "Failed", "Cause": "no"},
    ]
    other = [
        {"Type": "Pass", "End": True},
        {"Type": "Succeed", "Output": 1},
        {"Type": "Fail", "Error": "Failed", "Cause": "{% 'no' %}"},
    ]
    languages = [{}, {"QueryLanguage": "JSONata"}, {"QueryLanguage": "JSONPath"}]
    for state, whole, own in itertools.product([*same, *other], languages, languages):
        definition = {**whole, "StartAt": "e", "States": {"e": {**state, **own}}}
        for nested in [False, True]:
            if nested:
                holder = {
                    "Type": "Parallel",
                    "QueryLanguage": "JSONata",
                    "Branches": [{k: definition[k] for k in ("StartAt", "States")}],
                    "End": True,
                }
                definition = {**whole, "StartAt": "p", "States": {"p": holder}}
            found = own.get("QueryLanguage", whole.get("QueryLanguage"))
            if state in same or found == "JSONata":
                testing.check(definition)
            else:
                with pytest.raises(testing.Unsupported, match="^e: .*JSONPath"):
                    testing.check(definition)
    for end in [
        {"Type": "Succeed", "OutputPath": "$.a"},
        {"Type": "Fail", "CausePath": "$.a"},
    ]:
        with pytest.raises(testing.Unsupported, match="e: the state is in JSONPath"):
            testing.check({"StartAt": "e", "States": {"e": end}})


def test_a_run_is_shown_with_what_it_did_and_how_it_ended():
    call = testing.Call("t", LAMBDA, {"FunctionName": "f"})
    for names, calls in itertools.product([(), ("a", "b")], [(), (call,)]):
        for value in [*SCALARS, *NESTED]:
            shown = repr(testing.Execution(names, calls, value))
            known = {"Execution": testing.Execution, "Call": testing.Call}
            again = Reader(known).visit(ast.parse(shown, mode="eval").body)
            assert isinstance(again, testing.Execution)
            assert (again.states, again.calls, again.output) == (names, calls, value)
        failed = testing.Execution(names, calls, failure=testing.Failure("E", "why"))
        shown = repr(failed)
        assert repr(names) in shown and repr(calls) in shown
        assert "error='E', cause='why'" in shown and "output" not in shown


class Reader(ast.NodeVisitor):
    """What a repr of calls and of literals stands for."""

    def __init__(self, known: dict[str, Callable[..., object]]) -> None:
        self.known = known

    def visit_Call(self, node: ast.Call) -> object:
        assert isinstance(node.func, ast.Name) and not node.args
        given = {str(k.arg): self.visit(k.value) for k in node.keywords}
        return self.known[node.func.id](**given)

    def visit_Tuple(self, node: ast.Tuple) -> object:
        return tuple(self.visit(item) for item in node.elts)

    def generic_visit(self, node: ast.AST) -> object:
        assert isinstance(node, ast.expr)
        return ast.literal_eval(node)


def test_a_mismatch_names_the_function_and_the_place_of_the_argument():
    for name, position in itertools.product(["string", "hash"], [1, 2, 3]):
        said = str(testing.mismatch(name, position))
        assert "T0410" in said
        assert f'Argument {position} of function "{name}"' in said


def test_the_first_argument_past_the_last_place_is_refused():
    for args, count in itertools.product([(), (1,), (None, 2), (1, 2, 3)], range(4)):
        if len(args) <= count:
            testing.at_most("f", args, count)
        else:
            said = rejects(testing.at_most, "f", args, count)
            assert f"Argument {count + 1} of" in said


def test_a_function_of_one_text_takes_a_string_or_nothing():
    assert testing.text_argument("f", ()) is None
    for value in [*SCALARS, *NESTED, NULL]:
        if value is None or isinstance(value, str):
            assert testing.text_argument("f", (value,)) == value
        else:
            assert "Argument 1 of" in rejects(testing.text_argument, "f", (value,))
        assert "Argument 2 of" in rejects(testing.text_argument, "f", ("a", value))


# How many arguments each function JSONata has takes, by its documentation.
TAKES = {
    **dict.fromkeys(["decodeUrlComponent", "base64decode", "number"], 1),
    **dict.fromkeys(["abs", "ceil", "floor", "sqrt"], 1),
    **dict.fromkeys(["count", "reverse", "shuffle"], 1),
    **dict.fromkeys(["string", "toMillis", "round", "power", "formatBase"], 2),
    **dict.fromkeys(["formatInteger", "parseInteger", "join", "sift"], 2),
    **dict.fromkeys(["single", "sort", "map", "filter"], 2),
    **dict.fromkeys(["fromMillis", "formatNumber", "reduce"], 3),
}


@pytest.mark.parametrize(
    "names, build",
    [
        (testing.DIFFERING, lambda name: testing.Replaced(name, len)),
        ([*testing.NO_NULL, *testing.NULL_AS_ITEM], testing.NullRead),
        (testing.CASTS, testing.Cast),
    ],
    ids=["Replaced", "NullRead", "Cast"],
)
def test_a_function_in_the_place_of_a_built_in_takes_as_many_arguments(names, build):
    for name in names:
        if name != "zip":  # It takes any number.
            assert build(name).get_number_of_args() == TAKES[name], name


def test_a_replaced_function_is_given_the_arguments_as_they_are_written():
    """It checks them itself, those the built-in's signature refuses too."""
    for name in testing.DIFFERING:
        function = testing.Replaced(name, len)
        for args in [[], [NULL], [None], [[], {}, 1, "a"]]:
            given = list(args)
            assert function.validate(args, "context") is args
            assert args == given


def test_null_is_read_before_a_signature_takes_it_for_undefined():
    numbers = ["abs", "ceil", "floor", "sqrt"]
    for name in numbers:
        function = testing.NullRead(name)
        assert function.validate([4], 9) == [4]
        # A first argument left out is the context.
        assert function.validate([], 9) == [9]
        said = rejects(function.validate, [NULL], 9)
        assert f'Argument 1 of function "{name}"' in said
        rejects(function.validate, ["a"], 9)
    for name in ["count", "reverse", "shuffle", "zip"]:
        function = testing.NullRead(name)
        assert function.validate([NULL], 9) == [[NULL]]
        for items in [[], [1, "a"], [NULL]]:
            assert function.validate([items], 9) == [items]


def test_the_members_of_json_are_enclosed_as_python_indents_them():
    for start, end, size in itertools.product("[{", "]}", range(4)):
        if (start, end) not in {("[", "]"), ("{", "}")}:
            continue
        value: object = list(range(size))
        members = [str(i) for i in range(size)]
        if start == "{":
            value = {str(i): i for i in range(size)}
            members = [f'"{i}": {i}' for i in range(size)]
        flat = testing.enclosed(start, members, end, None)
        assert json.loads(flat) == value and "\n" not in flat
        for depth in range(3):
            # The same value, as deep as depth says, in arrays around it.
            held, around = value, testing.enclosed(start, members, end, depth)
            for level in reversed(range(depth)):
                held, around = [held], testing.enclosed("[", [around], "]", level)
            assert around == json.dumps(held, indent=2)


def test_a_succeed_or_a_fail_with_nothing_to_evaluate_is_in_either_language():
    plain = {"Comment": "c", "Error": "E", "Cause": "why", "QueryLanguage": "JSONPath"}
    read = {"Output": 1, "OutputPath": "$.a", "CausePath": "$.a", "Cause": "{% 'a' %}"}
    read |= {"Error": "{% 'a' %}", "InputPath": "$"}
    for kind in testing.FIELDS:
        for size in range(len(plain) + 1):
            for keys in combinations(plain, size):
                state = {"Type": kind, **{key: plain[key] for key in keys}}
                same = kind in {"Succeed", "Fail"}
                assert testing.either_language(state) == same
                for key, value in read.items():
                    assert not testing.either_language({**state, key: value})


def test_a_language_is_the_state_s_own_before_the_definition_s():
    for own, whole in itertools.product([None, "JSONata", "JSONPath"], repeat=2):
        if whole is None:
            continue
        state = {"Type": "Pass"} if own is None else {"QueryLanguage": own}
        if (own or whole) == "JSONata":
            testing.check_language("s", state, whole)
            continue
        with pytest.raises(testing.Unsupported, match="^s: .*JSONPath"):
            testing.check_language("s", state, whole)


def test_the_states_of_every_machine_are_checked_for_what_is_not_run():
    for definition, message in UNSUPPORTED:
        language = definition.get("QueryLanguage", "JSONPath")
        if message.startswith("the definition"):
            testing.check_states(definition, language)
            continue
        with pytest.raises(testing.Unsupported, match=message):
            testing.check_states(definition, language)
    for definition, shape in itertools.product(ACCEPTED, ["alone", "branch", "map"]):
        held = definition if shape == "alone" else inside(definition, shape)
        testing.check_states(held, "JSONata")
        kinds = {state["Type"] for _, state in testing.every_state(held)}
        if kinds & {"Task", "Pass", "Choice", "Parallel", "Map"}:
            with pytest.raises(testing.Unsupported, match="is in JSONPath"):
                testing.check_states(held, "JSONPath")


def test_a_name_and_a_label_are_used_once_in_the_whole_definition():
    names = itertools.product("ab", "bc", "bcd")
    for (one, other, deep), first, second in itertools.product(names, "LM", "LN"):
        definition = states(
            one,
            **{one: {**labelled(first, other), "Next": "last"}},
            last=ends(labelled(second, deep)),
        )
        given = copy.deepcopy(definition)
        repeated = one == other or deep in {one, other}
        if not repeated and first != second:
            testing.check_whole(definition)
        else:
            with pytest.raises(testing.InvalidDefinition) as raised:
                testing.check_whole(definition)
            said = str(raised.value)
            assert (repeated and said.endswith(": another state has this name")) or (
                first == second and said == f"last: another Map has the Label {first}"
            )
        assert definition == given


def test_one_state_that_ends_anywhere_ends_a_definition():
    endings = [DONE, {"Type": "Fail"}, ends(PASS), pass_to("x")]
    for end, shape in itertools.product(endings, ["alone", "branch", "processor"]):
        held: dict[str, object] = {"StartAt": "x", "States": {"x": end}}
        if shape == "branch":
            held = states("p", p={"Type": "Parallel", "Branches": [held], "Next": "p"})
        elif shape == "processor":
            held = states("m", m={"Type": "Map", "ItemProcessor": held, "Next": "m"})
        if end is endings[-1]:
            with pytest.raises(testing.InvalidDefinition, match="no state ends"):
                testing.check_whole(held)
        else:
            testing.check_whole(held)


def test_a_variable_assigned_on_the_way_in_is_assigned_nowhere_in_a_machine():
    rule = {"Next": "s", "Assign": {"x": 1}}
    machines = [
        states("a", a=assigns_x("s"), s=DONE),
        states("c", c=choice(rule, "s"), s=DONE),
        caught(Assign={"x": 1}),
        states("p", p=ends(fan())),
    ]
    for definition in machines:
        for outer in [frozenset(), frozenset({"y"})]:
            testing.check_valid(definition, outer)
        for outer in [frozenset({"x"}), frozenset({"x", "y"})]:
            with pytest.raises(testing.InvalidDefinition, match="x is assigned on"):
                testing.check_valid(definition, outer)


def test_a_machine_is_valid_apart_from_what_only_the_whole_shows():
    whole = ["no state ends", "another state", "another Map"]
    for definition, message in REJECTED:
        if any(said in message for said in whole):
            testing.check_valid(definition, frozenset())
            continue
        with pytest.raises(testing.InvalidDefinition, match=message):
            testing.check_valid(definition, frozenset())
    for definition in ACCEPTED:
        testing.check_valid(definition, frozenset())


def test_an_expression_reads_only_the_fields_allowed_wherever_it_is():
    fields = ["input", "context", "result"]
    around = [
        lambda value: value,
        lambda value: ["a", value],
        lambda value: {"k": {"l": [value]}},
    ]
    for size in range(3):
        for read, wrap in itertools.product(combinations(fields, size), around):
            code = " & ".join(f"$states.{name}.a" for name in read) or "1"
            template = wrap("{% " + code + " %}")
            for allowed in map(frozenset, [[], ["input"], ["input", "result"], fields]):
                if set(read) <= allowed:
                    testing.check_expressions("s.Output", template, allowed)
                    continue
                with pytest.raises(testing.InvalidDefinition) as raised:
                    testing.check_expressions("s.Output", template, allowed)
                named = re.fullmatch(
                    r"s\.Output: \$states has no (\w+) here", str(raised.value)
                )
                assert named is not None and named.group(1) in set(read) - allowed
            broken = wrap("{% (" + code + " %}")
            with pytest.raises(testing.InvalidDefinition, match="does not parse"):
                testing.check_expressions("s.Output", broken, frozenset(fields))
            # Text without the signs is no expression.
            testing.check_expressions("s.Output", wrap(code + " ("), frozenset())


def test_a_regular_expression_is_read_as_step_functions_reads_it():
    def output(code: str) -> testing.Execution:
        state = {"Type": "Succeed", "Output": f"{{% {code} %}}"}
        return testing.run(machine(state), {})

    assert output("$contains('ABC', /abc/i)").output is False
    # It fails when it is matched only.
    refused = "$contains('ab', /a(?=b)/)"
    assert output(refused).error == "States.QueryEvaluationError"
    assert output(f"false ? {refused} : 1").output == 1
    # One that is not read says so before anything runs.
    with pytest.raises(testing.Unsupported):
        output("false ? $contains('é', /\\p{L}/) : 1")


def test_a_timeout_is_a_whole_number_of_seconds_step_functions_takes():
    taken = [0, 1, 60, 99_999_998, 99_999_999]
    refused = [100_000_000, 1e8, 1e300, 0.5, 99_999_998.5, -1, -1.0, None, True, False]
    refused += ["", "1", "あ", *NESTED]
    for field in ["TimeoutSeconds", "HeartbeatSeconds"]:
        for seconds in taken:
            for given in [seconds, float(seconds)]:
                if (field, seconds) in TIMED_OUT:
                    # It has passed already.
                    with pytest.raises(testing.Failure) as failure:
                        testing.limited(field, given)
                    assert failure.value.error == "States.Timeout"
                else:
                    assert testing.limited(field, given) is None
        for given in refused:
            before = copy.deepcopy(given)
            with pytest.raises(testing.Failure) as failure:
                testing.limited(field, given)
            assert failure.value.error == "States.QueryEvaluationError"
            assert str(failure.value.cause).startswith(f"{field} is ")
            assert given == before


def test_an_error_or_a_cause_is_a_string():
    for field in ["Error", "Cause"]:
        for given in ["", "a", "入力", "{% x"]:
            assert testing.text(field, given) == given
        for given in [None, True, 0, 1.5, *NESTED]:
            with pytest.raises(testing.Failure) as failure:
                testing.text(field, given)
            assert failure.value.error == "States.QueryEvaluationError"
            assert (
                failure.value.cause == f"{field} is {json.dumps(given)}, not a string"
            )


def test_the_first_field_that_is_not_run_is_named_with_its_place():
    allowed = frozenset({"Type", "Next"})
    for size in range(4):
        for keys in itertools.permutations(["Type", "Next", "InputPath", "é"], size):
            found = dict.fromkeys(keys)
            others = [key for key in keys if key not in allowed]
            if not others:
                assert testing.check_fields("s", found, allowed) is None
                continue
            with pytest.raises(testing.Unsupported) as raised:
                testing.check_fields("s", found, allowed)
            assert str(raised.value) == f"s: {others[0]} is not run by sfnx.testing"


def test_the_output_of_a_failed_execution_is_its_failure():
    for error, cause in itertools.product(["E", "States.Timeout"], ["", "why", "理由"]):
        failed = testing.Execution((), (), failure=testing.Failure(error, cause))
        with pytest.raises(testing.Failure) as failure:
            _ = failed.output
        assert (failure.value.error, failure.value.cause) == (error, cause)


# A call that leaves the first argument to the context, and one that writes it.
LEFT_OUT: dict[str, tuple[list[object], list[object]]] = {
    "string": ([], ["a"]),
    "decodeUrlComponent": ([], ["a"]),
    "base64decode": ([], ["YQ=="]),
    "formatNumber": (["0"], [1, "0"]),
    "fromMillis": (["[Y]"], [1, "[Y]"]),
}


def test_a_replaced_function_is_called_with_the_context_where_it_is_left_out():
    assert LEFT_OUT.keys() == testing.DIFFERING.keys()
    for (name, (left, written)), context in itertools.product(
        LEFT_OUT.items(), ["context", 5, NULL, None]
    ):
        function = testing.Replaced(name, lambda *given: given)
        # What the built-in's signature refuses is the function's to refuse.
        wrong: list[object] = [[], {}, 1, "a"]
        for args, first in [(left, (context,)), (written, ()), (wrong, ())]:
            before = copy.deepcopy(args)
            assert function.call(context, args) == (*first, *before), name
            assert args == before


def test_a_function_that_fails_on_null_fails_at_the_place_of_the_null():
    """Every position it fails in, as measured, whatever is beside it."""
    for name, positions in testing.NO_NULL.items():
        function = testing.NullRead(name)
        for position in positions:
            args: list[object] = [1] * TAKES[name]
            args[position - 1] = NULL
            said = rejects(function.call, "context", args)
            assert f'Argument {position} of function "{name}"' in said


def test_null_is_one_item_to_a_function_of_an_array():
    items: list[object] = [[], [1], [NULL], [1, "a", NULL]]
    for given in [NULL, *items]:
        array = [NULL] if given is NULL else given
        assert isinstance(array, list)
        before = list(array)
        assert testing.NullRead("count").call(None, [given]) == len(array)
        assert testing.NullRead("reverse").call(None, [given]) == array[::-1]
        zipped = testing.NullRead("zip").call(None, [given, [1, 2]])
        assert zipped == [list(pair) for pair in zip(array, [1, 2], strict=False)]
        assert array == before


def test_only_strings_alone_or_numbers_alone_are_sorted_without_a_function():
    values: list[object] = [2, 1.5, "b", "a", NULL, True]
    function = testing.NullRead("sort")
    for size in range(4):
        for items in itertools.product(values, repeat=size):
            kinds = {testing.is_number(v) or type(v) for v in items}
            for rest in [[], [None]]:
                given = [list(items), *rest]
                if size < 2:
                    assert function.call(None, given) == [*items]
                elif kinds in ({True}, {str}):
                    assert function.call(None, given) == sorted(items)
                else:
                    assert "D3070" in rejects(function.call, None, given)


def test_a_later_item_goes_before_an_earlier_one_only_where_the_function_says():
    said = {
        "$a > $b": lambda a, b: a > b,
        "$a < $b": lambda a, b: a < b,
        "true": lambda a, b: True,
        "false": lambda a, b: False,
    }
    for code, says in said.items():
        compare = testing.in_order(
            jsonata.Jsonata(f"function($a, $b) {{ {code} }}").evaluate(None)
        )
        for earlier, later in itertools.product([1, 2, 3], repeat=2):
            assert (compare(later, earlier) < 0) == says(earlier, later)
            assert compare(later, earlier) <= 0


def test_a_text_that_is_no_number_or_time_fails_and_is_named():
    number, time = testing.Cast("number"), testing.Cast("toMillis")
    texts = {"0": 0, "-1.5": -1.5, "1e3": 1000, "0x1F": 31}
    for text, value in texts.items():
        assert number.call("a", [text]) == value
    for text in ["a", "", " ", "0xzz", "1,5", "é", 'q"']:
        written = json.dumps(text, ensure_ascii=False)
        said = rejects(number.call, None, [text])
        assert f"D3030: Unable to cast value to a number: {written}" in said
        assert f"Given {written}" in rejects(time.call, None, [text])
    for days in [0, 1, 20_454]:
        moment = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(days=days)
        written = moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        assert time.call(None, [written]) == days * 86_400_000
    assert 'Argument 1 of function "toMillis"' in rejects(time.call, None, [NULL])
    assert 'Argument 2 of function "toMillis"' in rejects(time.call, None, ["a", NULL])
