"""What the JSONata functions of a local run give, as the documentation of
JSONata and of Step Functions says it and as Step Functions gave it
(measured)."""

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

import jsonata
import pytest
from jsonata.utils import Utils

from sfnx.testing_jsonata_logic import (
    FunctionText,
    Members,
    MomentPicture,
    NumberPicture,
    argument,
    at_most,
    base64_text,
    bindings,
    called_with,
    cast_argument,
    comparing,
    digest,
    enclosed,
    is_json,
    is_number,
    joined,
    json_text,
    leaves_first_out,
    listed,
    merged,
    milliseconds,
    mismatch,
    moment_of,
    moment_text,
    not_taken,
    null_refused,
    nulls,
    number_formatted,
    number_text,
    numbers_between,
    order_of,
    parsed,
    partitioned,
    repr_of,
    rounded,
    seed_of,
    seeded_number,
    sortable,
    string_of,
    text_argument,
    text_of,
    timezone_of,
    uncast,
    url_component,
    whole_part,
    with_context,
    with_nulls_read,
    zero_filled,
)

NULL = Utils.NULL_VALUE
UPPERCASE = jsonata.Jsonata("$uppercase").evaluate(None)
INFINITE = float("inf")
NOT_A_NUMBER = float("nan")
NOON = datetime(2026, 9, 15, 13, 36, 42, 245678, tzinfo=UTC)
# The signatures of $string, $formatNumber and $fromMillis as jsonata-python
# matches the types of the arguments with them.
STRING = re.compile(r"^([asnblfom]?)([bm]?)$")
FORMAT_NUMBER = re.compile(r"^([nm]?)([sm])([om]?)$")
FROM_MILLIS = re.compile(r"^([nm]?)([sm]?)([sm]?)$")


def refused(position: int, name: str) -> str:
    """What a function says of an argument it does not take."""
    return (
        f'JSonataException T0410: Argument {position} of function "{name}" does not'
        " match function signature"
    )


# Nested deeper than Python goes, as it is in itself.
CYCLE: list[object] = []
CYCLE.append(CYCLE)
# A number of more digits than Python writes.
HUGE = 10**5000


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, True),
        (-1.5, True),
        (True, False),
        (False, False),
        (None, False),
        ("1", False),
        ([1], False),
        (NULL, False),
    ],
)
def test_is_number(value, expected):
    assert is_number(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "None"),
        ("a'", '"a\'"'),
        ([1, "é"], "[1, 'é']"),
        ([HUGE], "a list"),
        ({"a": [HUGE]}, "a dict"),
        (CYCLE, "[[...]]"),
    ],
)
def test_repr_of(value, expected):
    assert repr_of(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a'", "a'"),
        ("", ""),
        (None, "None"),
        (["a"], "['a']"),
        (1.5, "1.5"),
        ([HUGE], "a list"),
    ],
)
def test_text_of(value, expected):
    assert text_of(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, True),
        (False, True),
        (0, True),
        (1.5, True),
        ("", True),
        ([], True),
        ({}, True),
        ({"a": [None, {"b": 1}]}, True),
        (UPPERCASE, False),
        ([1, UPPERCASE], False),
        ({"a": {"b": UPPERCASE}}, False),
        (b"a", False),
        ((1,), False),
        (CYCLE, False),
        ({"a": CYCLE}, False),
    ],
)
def test_is_json(value, expected):
    assert is_json(value) is expected


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (None, NULL),
        (0, 0),
        ("", ""),
        ([], []),
        ([None, [1, {"k": [None]}]], [NULL, [1, {"k": [NULL]}]]),
        ({"a": {"b": None}, "": False}, {"a": {"b": NULL}, "": False}),
        (CYCLE, RecursionError("maximum recursion depth exceeded")),
    ],
)
def test_nulls(data, expected):
    assert repr(nulls(data)) == repr(expected)


@pytest.mark.parametrize(
    ("variables", "states", "expected"),
    [
        ({}, {"input": None}, {"states": {"input": NULL}}),
        (
            {"x": None, "y": [1]},
            {"input": 1},
            {"x": NULL, "y": [1], "states": {"input": 1}},
        ),
        # $states is the run's, whatever is assigned.
        ({"states": 1}, {"input": 2}, {"states": {"input": 2}}),
        ({"x": CYCLE}, 1, RecursionError("maximum recursion depth exceeded")),
    ],
)
def test_bindings(variables, states, expected):
    assert repr(bindings(variables, states)) == repr(expected)


@pytest.mark.parametrize(
    ("name", "position", "expected"),
    [
        (
            "string",
            1,
            (
                'JSonataException T0410: Argument 1 of function "string" does not match'
                " function signature"
            ),
        ),
        (
            "hash",
            3,
            (
                'JSonataException T0410: Argument 3 of function "hash" does not match'
                " function signature"
            ),
        ),
    ],
)
def test_mismatch(name, position, expected):
    assert str(mismatch(name, position)) == expected


@pytest.mark.parametrize(
    ("name", "args", "count", "expected"),
    [
        ("uuid", (), 0, "None"),
        ("hash", ("a", "MD5"), 2, "None"),
        ("hash", ("a",), 2, "None"),
        # The first past the last place is named, an undefined one too.
        (
            "uuid",
            (None,),
            0,
            refused(1, "uuid"),
        ),
        (
            "hash",
            (1, 2, 3, 4),
            2,
            refused(3, "hash"),
        ),
    ],
)
def test_at_most(name, args, count, expected):
    assert str(at_most(name, args, count)) == expected


@pytest.mark.parametrize(
    ("args", "expected"), [([], []), ([1, None], [1, None]), (None, []), ("ab", [])]
)
def test_listed(args, expected):
    assert listed(args) == expected


@pytest.mark.parametrize(
    ("args", "position", "expected"),
    [
        (("a", "b"), 0, "a"),
        (("a", "b"), 1, "b"),
        (("a", "b"), 2, None),
        ((), 0, None),
        ((None,), 0, None),
        (("a",), -1, None),
    ],
)
def test_argument(args, position, expected):
    assert argument(args, position) == expected


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (3, "3"),
        # Cut toward zero.
        (2.9, "2"),
        (-1.5, "-1"),
        (INFINITE, "OverflowError('cannot convert float infinity to integer')"),
        (NOT_A_NUMBER, "ValueError('cannot convert float NaN to integer')"),
    ],
)
def test_whole_part(number, expected):
    assert repr(whole_part(number)) == expected


@pytest.mark.parametrize(
    ("left_out", "written", "context", "expected"),
    [
        (True, [], "c", ["c"]),
        (True, ["0"], None, [None, "0"]),
        (False, [], "c", []),
        (False, [1, "0"], "c", [1, "0"]),
    ],
)
def test_with_context(left_out, written, context, expected):
    assert with_context(left_out, written, context) == expected


@pytest.mark.parametrize(
    ("signature", "symbols", "expected"),
    [
        (STRING, "", True),
        (STRING, "s", False),
        # An argument that is undefined is written.
        (STRING, "m", False),
        (STRING, "nb", False),
        # $formatNumber('0') in a filter leaves the number out.
        (FORMAT_NUMBER, "s", True),
        (FORMAT_NUMBER, "so", True),
        (FORMAT_NUMBER, "ns", False),
        (FROM_MILLIS, "", True),
        (FROM_MILLIS, "ss", True),
        (FROM_MILLIS, "nss", False),
        # What the signature refuses leaves nothing out.
        (FORMAT_NUMBER, "", False),
        (STRING, "sss", False),
    ],
)
def test_leaves_first_out(signature, symbols, expected):
    assert leaves_first_out(signature, symbols) is expected


@pytest.mark.parametrize(
    ("args", "context", "expected"),
    [
        (["5"], "c", "5"),
        ([None], "c", None),
        ([NULL, 1], "c", NULL),
        ([], "c", "c"),
        (None, "c", "c"),
    ],
)
def test_cast_argument(args, context, expected):
    assert cast_argument(args, context) == expected


@pytest.mark.parametrize(
    ("name", "null_fails", "args", "context", "expected"),
    [
        ("number", False, ["1"], "c", "None"),
        ("number", False, [NULL], "c", "None"),
        ("number", False, None, NULL, "None"),
        ("toMillis", True, ["1"], NULL, "None"),
        ("toMillis", True, [None], NULL, "None"),
        (
            "toMillis",
            True,
            [NULL],
            "c",
            refused(1, "toMillis"),
        ),
        # The context is what a call without an argument casts.
        (
            "toMillis",
            True,
            [],
            NULL,
            refused(1, "toMillis"),
        ),
        (
            "toMillis",
            True,
            ["2026-01-01T00:00:00Z", NULL],
            "c",
            refused(2, "toMillis"),
        ),
        (
            "number",
            False,
            [NULL, 1, NULL],
            "c",
            refused(3, "number"),
        ),
    ],
)
def test_null_refused(name, null_fails, args, context, expected):
    assert str(null_refused(name, null_fails, args, context)) == expected


@pytest.mark.parametrize(
    ("message", "value", "expected"),
    [
        ("D3030: Not a number: ", "a", 'JSonataException D3030: Not a number: "a"'),
        ("Given ", 'é"', 'JSonataException Given "é\\""'),
        ("Given ", "", 'JSonataException Given ""'),
        ("Given ", INFINITE, "cannot convert float infinity to integer"),
        ("Given ", CYCLE, "maximum recursion depth exceeded"),
    ],
)
def test_uncast(message, value, expected):
    assert str(uncast(message, value)) == expected


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        # An array of null alone, for a function of an array.
        ("count", [NULL], [[NULL]]),
        ("reverse", [NULL], [[NULL]]),
        ("shuffle", [NULL], [[NULL]]),
        ("single", [NULL, UPPERCASE], [[NULL], UPPERCASE]),
        ("sort", [NULL], [[NULL]]),
        ("map", [NULL, UPPERCASE], [[NULL], UPPERCASE]),
        ("filter", [NULL, UPPERCASE], [[NULL], UPPERCASE]),
        ("reduce", [NULL, UPPERCASE, NULL], [[NULL], UPPERCASE, NULL]),
        ("zip", [[1], NULL, NULL], [[1], [NULL], [NULL]]),
        ("count", [[NULL]], [[NULL]]),
        # Undefined is no null.
        ("count", [None], [None]),
        ("abs", [None], [None]),
        ("abs", [-1], [-1]),
        ("join", [NULL, ","], [NULL, ","]),
        ("sift", [{}, NULL], [{}, NULL]),
        ("uppercase", [NULL], [NULL]),
        ("zip", [], []),
    ],
)
def test_with_nulls_read(name, args, expected):
    assert with_nulls_read(name, args) == expected


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        ("abs", [NULL], 'Argument 1 of function "abs"'),
        ("ceil", [NULL], 'Argument 1 of function "ceil"'),
        ("floor", [NULL], 'Argument 1 of function "floor"'),
        ("sqrt", [NULL], 'Argument 1 of function "sqrt"'),
        ("round", [NULL], 'Argument 1 of function "round"'),
        ("round", [1.5, NULL], 'Argument 2 of function "round"'),
        ("power", [NULL, NULL], 'Argument 1 of function "power"'),
        ("power", [1, NULL], 'Argument 2 of function "power"'),
        ("formatBase", [NULL], 'Argument 1 of function "formatBase"'),
        ("formatBase", [1, NULL], 'Argument 2 of function "formatBase"'),
        ("formatInteger", [NULL, "a"], 'Argument 1 of function "formatInteger"'),
        ("formatInteger", [1, NULL], 'Argument 2 of function "formatInteger"'),
        ("parseInteger", [NULL, "a"], 'Argument 1 of function "parseInteger"'),
        ("parseInteger", ["a", NULL], 'Argument 2 of function "parseInteger"'),
        ("join", [["a"], NULL], 'Argument 2 of function "join"'),
        ("sift", [NULL, UPPERCASE], 'Argument 1 of function "sift"'),
    ],
)
def test_with_nulls_read_of_a_null_that_fails(name, args, expected):
    assert expected in str(with_nulls_read(name, args))


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        ("count", [NULL], [[NULL]]),
        ("count", None, []),
        ("sort", [["b", "a"]], [["b", "a"]]),
        ("sort", [[NULL]], [[NULL]]),
        ("sort", [NULL], [[NULL]]),
        ("sort", [["a", 1], UPPERCASE], [["a", 1], UPPERCASE]),
        ("sort", [], []),
        # The other functions take items of any kind.
        ("reverse", [["a", 1]], [["a", 1]]),
    ],
)
def test_called_with(name, args, expected):
    assert called_with(name, args) == expected


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        (
            "abs",
            [NULL],
            refused(1, "abs"),
        ),
        (
            "sort",
            [["a", 1]],
            (
                "JSonataException D3070: The single argument form of the sort function"
                " can only be applied to an array of strings or an array of numbers"
            ),
        ),
        (
            "sort",
            [[NULL, NULL], None],
            (
                "JSonataException D3070: The single argument form of the sort function"
                " can only be applied to an array of strings or an array of numbers"
            ),
        ),
    ],
)
def test_called_with_what_fails(name, args, expected):
    assert str(called_with(name, args)) == expected


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        ("sort", [[1], UPPERCASE], UPPERCASE),
        ("sort", [[1]], None),
        ("sort", [[1], None], None),
        ("sort", [], None),
        # A comparator that is no function is one all the same.
        ("sort", [[1], NULL], NULL),
        ("map", [[1], UPPERCASE], None),
    ],
)
def test_comparing(name, args, expected):
    assert comparing(name, args) == expected


@pytest.mark.parametrize(("compared", "expected"), [(1, -1), (0, 0), (-1, 0)])
def test_order_of(compared, expected):
    assert order_of(compared) == expected


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ([], True),
        ([NULL], True),
        ([{}], True),
        ([2, 1.5], True),
        (["b", ""], True),
        (["b", 1], False),
        ([True, False], False),
        ([1, True], False),
        ([NULL, NULL], False),
        ([[1], [2]], False),
        # A value that is no array is one item.
        ("ab", True),
        (NULL, True),
        (None, True),
    ],
)
def test_sortable(items, expected):
    assert sortable(items) is expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), None),
        ((None,), None),
        (("1",), 1),
        ((' {"a": [null, "\\u00e9"]} ',), {"a": [NULL, "é"]}),
        (("null",), NULL),
        (('""',), ""),
    ],
)
def test_parsed(args, expected):
    assert parsed(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("",), "JSonataException Expecting value: line 1 column 1 (char 0)"),
        (("a",), "JSonataException Expecting value: line 1 column 1 (char 0)"),
        (("1 2",), "JSonataException Extra data: line 1 column 3 (char 2)"),
        (
            ("{'a': 1}",),
            (
                "JSonataException Expecting property name enclosed in double quotes:"
                " line 1 column 2 (char 1)"
            ),
        ),
        (('{"a": 1, "a": 2}',), "JSonataException an object has a key twice"),
        (("[1e400]",), "JSonataException a number is past the range of a double"),
        (("NaN",), "JSonataException a number is past the range of a double"),
        (
            (123,),
            refused(1, "parse"),
        ),
        (
            (NULL,),
            refused(1, "parse"),
        ),
        (
            ("1", None),
            refused(2, "parse"),
        ),
    ],
)
def test_parsed_of_what_is_no_json(args, expected):
    assert str(parsed(args)) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [(("[" * 1_000_000,), RecursionError), (("[",), jsonata.JException)],
)
def test_parsed_of_text_nested_too_deep(args, expected):
    assert type(parsed(args)) is expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), "None"),
        ((None,), "None"),
        ((77,), "77"),
        ((-1.5,), "-1.5"),
        (
            ("seed",),
            refused(1, "random"),
        ),
        (
            (True,),
            refused(1, "random"),
        ),
        (
            (NULL,),
            refused(1, "random"),
        ),
        (
            (77, 1),
            refused(2, "random"),
        ),
    ],
)
def test_seed_of(args, expected):
    assert str(seed_of(args)) == expected


# The first 56 bits `printf 77.0 | sha256sum` writes, after the point.
@pytest.mark.parametrize(
    ("seed", "expected"),
    [
        (77, float.fromhex("0x0.d0436c33cdcd6ep0")),
        (77.0, float.fromhex("0x0.d0436c33cdcd6ep0")),
        (-1.5, float.fromhex("0x0.37c2b212b94e53p0")),
        (0, float.fromhex("0x0.8aed642bf5118bp0")),
    ],
)
def test_seeded_number(seed, expected):
    assert seeded_number(seed) == expected


@pytest.mark.parametrize(
    ("seed", "expected"),
    [(10**400, "OverflowError('int too large to convert to float')")],
)
def test_seeded_number_of_a_seed_no_double_holds(seed, expected):
    assert repr(seeded_number(seed)) == expected


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        ("parse", (), "None"),
        ("parse", (None,), "None"),
        ("parse", ("a",), "a"),
        ("parse", ("",), ""),
        (
            "parse",
            (1,),
            refused(1, "parse"),
        ),
        (
            "base64decode",
            (NULL,),
            refused(1, "base64decode"),
        ),
        (
            "parse",
            (1, 2),
            refused(2, "parse"),
        ),
    ],
)
def test_text_argument(name, args, expected):
    assert str(text_argument(name, args)) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), None),
        ((None,), None),
        (("",), ""),
        (("%3Fx%3Dtest",), "?x=test"),
        (("a%20b",), "a b"),
        (("a+b%2Bc",), "a b+c"),
        (("%D1%88%F0%9F%98%80",), "ш😀"),
        (("%c3%a9%25",), "é%"),
        # The first byte of a UTF-8 sequence alone.
        (("%E6",), "\ufffd"),
    ],
)
def test_url_component(args, expected):
    assert url_component(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            ("a%zz",),
            "JSonataException Malformed URL passed to $decodeUrlComponent(): a%zz",
        ),
        (("%",), "JSonataException Malformed URL passed to $decodeUrlComponent(): %"),
        (
            ("%20%2",),
            "JSonataException Malformed URL passed to $decodeUrlComponent(): %20%2",
        ),
        (
            (1,),
            refused(1, "decodeUrlComponent"),
        ),
        (
            ("a", "b"),
            refused(2, "decodeUrlComponent"),
        ),
    ],
)
def test_url_component_of_what_fails(args, expected):
    assert str(url_component(args)) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), None),
        ((None,), None),
        (("",), ""),
        (("bXl1c2VyOm15cGFzcw==",), "myuser:mypass"),
        (("8J+YgA==",), "😀"),
        # Without the padding.
        (("YWJ",), "ab"),
        (("YQ",), "a"),
    ],
)
def test_base64_text(args, expected):
    assert base64_text(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("!!",), "JSonataException Only base64 data is allowed"),
        # The alphabet of URLs, and white space, are outside it.
        (("YW-_",), "JSonataException Only base64 data is allowed"),
        (("YW Jj",), "JSonataException Only base64 data is allowed"),
        # A length no bytes encode to, and bytes that are no UTF-8.
        (("YWJjZ",), "JSonataException "),
        (("/w==",), "JSonataException 'utf-8' codec can't decode byte 0xff"),
        (
            (123,),
            'JSonataException T0410: Argument 1 of function "base64decode" does not',
        ),
        (
            ("YQ==", 1),
            'JSonataException T0410: Argument 2 of function "base64decode" does not',
        ),
    ],
)
def test_base64_text_of_what_fails(args, expected):
    assert str(base64_text(args)).startswith(expected)


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), None),
        ((None, "0"), None),
        ((1234, "0"), "1234"),
        ((12, "0.00"), "12.00"),
        # Half to even, on the decimal the number is written as.
        ((0.125, "0.00"), "0.12"),
        ((2.5, "0"), "2"),
        ((3.5, "0"), "4"),
        ((2.675, "0.00"), "2.68"),
        ((-2.675, "0.00"), "-2.68"),
        ((999.995, "0.00"), "1000.00"),
        ((1e-9, "0.00"), "0.00"),
        # Grouped by thousands.
        ((1234.5, "#,##0"), "1,234"),
        ((-1234567.891, "#,##0.00"), "-1,234,567.89"),
        ((999, "#,##0"), "999"),
        # Past the digits a double holds.
        ((1e21, "0"), "1000000000000000000000"),
        ((1e21, "#,##0.0"), "1,000,000,000,000,000,000,000.0"),
        # Filled with zeros, the sign inside the width.
        ((12, "00000;-0000"), "00012"),
        ((-12, "00000;-0000"), "-0012"),
        ((-123456, "00000;-0000"), "-123456"),
        ((0, "00;-0"), "00"),
        # What is below 0 takes the sub-picture of negative numbers, and what
        # is not takes the first one.
        ((-0.4, "00000;-0000"), "-0000"),
        ((-0.4, "0"), "-0"),
        ((-0.0, "00000;-0000"), "00000"),
        ((-0.0, "0"), "0"),
        ((-0.0, "0.00"), "0.00"),
        # Any other picture, and one with options, is jsonata-python's.
        ((-12, "00000"), NumberPicture(-12, "00000", None)),
        ((0.5, "0%"), NumberPicture(0.5, "0%", None)),
        ((1.5, "0,0", {"a": "b"}), NumberPicture(1.5, "0,0", {"a": "b"})),
        ((1.5, "0", {}), NumberPicture(1.5, "0", {})),
    ],
)
def test_number_formatted(args, expected):
    assert number_formatted(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            ("a", "0"),
            refused(1, "formatNumber"),
        ),
        (
            (True, "0"),
            refused(1, "formatNumber"),
        ),
        (
            (1,),
            refused(2, "formatNumber"),
        ),
        (
            (1, 2),
            refused(2, "formatNumber"),
        ),
        (
            (1, "0", "x"),
            refused(3, "formatNumber"),
        ),
        (
            (1, "0", NULL),
            refused(3, "formatNumber"),
        ),
        (
            (1, "0", None, None),
            refused(4, "formatNumber"),
        ),
        ((INFINITE, "0"), "[<class 'decimal.InvalidOperation'>]"),
    ],
)
def test_number_formatted_of_what_fails(args, expected):
    assert str(number_formatted(args)) == expected


@pytest.mark.parametrize(
    ("value", "places", "expected"),
    [
        (0.125, 2, Decimal("0.12")),
        (0.375, 2, Decimal("0.38")),
        (2.675, 2, Decimal("2.68")),
        (-2.5, 0, Decimal(-2)),
        (7, 3, Decimal("7.000")),
        (-0.4, 0, Decimal("-0")),
        (-0.0, 0, Decimal(0)),
        (5e-324, 1, Decimal("0.0")),
        # The widest number there is, to two places.
        (1e308, 2, Decimal("1" + "0" * 308 + ".00")),
        (INFINITE, 0, InvalidOperation([InvalidOperation])),
    ],
)
def test_rounded(value, places, expected):
    assert repr(rounded(value, places)) == repr(expected)


@pytest.mark.parametrize(
    ("whole", "width", "expected"),
    [
        (Decimal(12), 5, "00012"),
        (Decimal(-12), 5, "-0012"),
        (Decimal(12), 2, "12"),
        (Decimal(-12), 2, "-12"),
        (Decimal(0), 3, "000"),
        (Decimal("-0"), 3, "-00"),
        (Decimal("1E+3"), 6, "001000"),
        (Decimal("nan"), 3, "[<class 'decimal.InvalidOperation'>]"),
    ],
)
def test_zero_filled(whole, width, expected):
    assert str(zero_filled(whole, width)) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), None),
        ((None,), None),
        # A string is itself, prettified or not.
        (('a"\n',), 'a"\n'),
        (("a", True), "a"),
        ((5,), "5"),
        ((True,), "true"),
        ((NULL,), "null"),
        (([1, {"a": 1.0}],), '[1,{"a":1}]'),
        (([1], None), "[1]"),
        (([1], False), "[1]"),
        (([1], True), "[\n  1\n]"),
        ((UPPERCASE, None), FunctionText(UPPERCASE, None)),
        ((UPPERCASE, True), FunctionText(UPPERCASE, True)),
    ],
)
def test_string_of(args, expected):
    assert string_of(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            (1, 1),
            refused(2, "string"),
        ),
        (
            ("a", NULL),
            refused(2, "string"),
        ),
        (
            (1, True, None),
            refused(3, "string"),
        ),
        ((INFINITE,), "cannot convert float infinity to integer"),
        (([NOT_A_NUMBER],), "cannot convert float NaN to integer"),
        ((CYCLE,), "maximum recursion depth exceeded"),
        (({"a": CYCLE}, True), "maximum recursion depth exceeded"),
    ],
)
def test_string_of_what_fails(args, expected):
    assert str(string_of(args)) == expected


@pytest.mark.parametrize(
    ("value", "depth", "expected"),
    [
        (NULL, None, "null"),
        (True, None, "true"),
        (False, 0, "false"),
        (1.0, None, "1"),
        ("", None, '""'),
        # The quote, the backslash and these are escaped, and nothing else.
        ('"\\\b\f\n\r\t', None, '"\\"\\\\\\b\\f\\n\\r\\t"'),
        ("\x01\x7f\u2028/é😀'<", None, '"\x01\x7f\u2028/é😀\'<"'),
        ([], None, "[]"),
        ({}, None, "{}"),
        ([], 0, "[]"),
        ({}, 1, "{}"),
        ([1, "a", [NULL]], None, '[1,"a",[null]]'),
        ({'k"': {"b": [1, 2]}, "": 0}, None, '{"k\\"":{"b":[1,2]},"":0}'),
        (
            {"a": [1, {}], "b": {"c": "d"}},
            0,
            '{\n  "a": [\n    1,\n    {}\n  ],\n  "b": {\n    "c": "d"\n  }\n}',
        ),
        ([1], 2, "[\n      1\n    ]"),
        # A function is an empty string.
        (UPPERCASE, None, '""'),
        ([UPPERCASE, 1], None, '["",1]'),
    ],
)
def test_json_text(value, depth, expected):
    assert json_text(value, depth) == expected


@pytest.mark.parametrize(
    ("value", "depth", "expected"),
    [
        (INFINITE, None, "OverflowError('cannot convert float infinity to integer')"),
        (
            {"a": [1, NOT_A_NUMBER]},
            0,
            "ValueError('cannot convert float NaN to integer')",
        ),
        (CYCLE, None, "RecursionError('maximum recursion depth exceeded')"),
    ],
)
def test_json_text_of_what_is_no_number_of_json(value, depth, expected):
    assert repr(json_text(value, depth)) == expected


@pytest.mark.parametrize(
    ("parts", "between", "expected"),
    [
        ([], ",", "''"),
        (["a"], ",", "'a'"),
        (["a", "", "b"], ", ", "'a, , b'"),
        (["a", ValueError("one"), OverflowError("two")], ",", "ValueError('one')"),
    ],
)
def test_joined(parts, between, expected):
    assert repr(joined(parts, between)) == expected


@pytest.mark.parametrize(
    ("start", "members", "end", "depth", "expected"),
    [
        ("[", [], "]", None, "[]"),
        ("[", [], "]", 0, "[]"),
        ("[", ["1", "2"], "]", None, "[1,2]"),
        ("[", ["1", "2"], "]", 0, "[\n  1,\n  2\n]"),
        ("{", ['"a": 1'], "}", 2, '{\n      "a": 1\n    }'),
    ],
)
def test_enclosed(start, members, end, depth, expected):
    assert enclosed(start, members, end, depth) == expected


@pytest.mark.parametrize(
    ("start", "members", "end", "depth", "expected"),
    [("[", ["1", ValueError("no")], "]", 0, "ValueError('no')")],
)
def test_enclosed_of_what_has_no_text(start, members, end, depth, expected):
    assert repr(enclosed(start, members, end, depth)) == expected


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (0, "0"),
        (-0.0, "0"),
        (1.0, "1"),
        (-7, "-7"),
        (1.5e16, "15000000000000000"),
        (1e20, "100000000000000000000"),
        # From 1e21 on, in exponent notation.
        (1e21, "1e+21"),
        (10**21, "1e+21"),
        (-1.5e21, "-1.5e+21"),
        (1.7976931348623157e308, "1.7976931348623157e+308"),
        # Rounded down to 15 digits, a negative number away from 0.
        (0.5, "0.5"),
        (0.1 + 0.2, "0.3"),
        (0.6666666666666666, "0.666666666666666"),
        (-0.6666666666666666, "-0.666666666666667"),
        (1234567890123456.7, "1.23456789012345e+15"),
        (123456789012345.5, "123456789012345"),
        (100.0000000000001, "1e+2"),
        (0.0000015, "0.0000015"),
        (0.00000015, "1.5e-7"),
        (1.5e-200, "1.5e-200"),
    ],
)
def test_number_text(number, expected):
    assert number_text(number) == expected


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (INFINITE, "OverflowError('cannot convert float infinity to integer')"),
        (NOT_A_NUMBER, "ValueError('cannot convert float NaN to integer')"),
        (10**400, "OverflowError('int too large to convert to float')"),
    ],
)
def test_number_text_of_what_is_no_double(number, expected):
    assert repr(number_text(number)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("+0900", "+0900"),
        ("-1130", "-1130"),
        ("+0000", "+0000"),
        ("utc", None),
        ("Z", None),
        ("+09:00", None),
        ("0900", None),
        ("+900", None),
        ("+09000", None),
        ("", None),
        (None, None),
        (900, None),
    ],
)
def test_timezone_of(value, expected):
    assert timezone_of(value) == expected


@pytest.mark.parametrize(
    ("nanoseconds", "expected"),
    [(1_502_700_297_574_999_999, 1_502_700_297_574), (999_999, 0), (1_000_000, 1)],
)
def test_milliseconds(nanoseconds, expected):
    assert milliseconds(nanoseconds) == expected


@pytest.mark.parametrize(
    ("moment", "args", "expected"),
    [
        (NOON, (), "2026-09-15T13:36:42.245Z"),
        (NOON, (None,), "2026-09-15T13:36:42.245Z"),
        (datetime(2026, 1, 1, tzinfo=UTC), (), "2026-01-01T00:00:00.000Z"),
        (NOON, ("[Y]",), MomentPicture(1789479402245, "[Y]", None)),
        (NOON, ("[H01]", "+0900"), MomentPicture(1789479402245, "[H01]", "+0900")),
        (NOON, ("[H01]", "utc"), MomentPicture(1789479402245, "[H01]", None)),
    ],
)
def test_moment_text(moment, args, expected):
    assert moment_text(moment, args) == expected


@pytest.mark.parametrize(
    ("moment", "args", "expected"),
    [
        (
            NOON,
            (1,),
            refused(1, "now"),
        ),
        (
            NOON,
            (NULL,),
            refused(1, "now"),
        ),
        (
            NOON,
            ("[Y]", "utc", 1),
            refused(3, "now"),
        ),
    ],
)
def test_moment_text_of_what_fails(moment, args, expected):
    assert str(moment_text(moment, args)) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), None),
        ((None,), None),
        # Text is no number of milliseconds, and gives nothing.
        (("a",), None),
        ((True,), None),
        ((NULL, 1), None),
        ((1510067557121,), MomentPicture(1510067557121, None, None)),
        ((1.6, "[Y]"), MomentPicture(1.6, "[Y]", None)),
        ((0, "[H01] [z]", "-0500"), MomentPicture(0, "[H01] [z]", "-0500")),
        ((0, None, "utc"), MomentPicture(0, None, None)),
    ],
)
def test_moment_of(args, expected):
    assert moment_of(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            (0, 1),
            refused(2, "fromMillis"),
        ),
        (
            (0, "[Y]", "utc", 1),
            refused(4, "fromMillis"),
        ),
    ],
)
def test_moment_of_what_fails(args, expected):
    assert str(moment_of(args)) == expected


# The digests of "abc" are those of the examples of RFC 1321 and FIPS 180.
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("abc", "MD5"), "900150983cd24fb0d6963f7d28e17f72"),
        (("abc", "SHA-1"), "a9993e364706816aba3e25717850c26c9cd0d89d"),
        (
            ("abc", "SHA-256"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        ),
        (
            ("abc", "SHA-384"),
            (
                "cb00753f45a35e8bb5a03d699ac65007272c32ab0eded163"
                "1a8b605a43ff5bed8086072ba1e7cc2358baeca134c825a7"
            ),
        ),
        (
            ("abc", "SHA-512"),
            (
                "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
                "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"
            ),
        ),
        (("", "MD5"), "d41d8cd98f00b204e9800998ecf8427e"),
        # The bytes of the text are those of UTF-8.
        (("日本 a", "SHA-1"), "0d40912fb436e3ee47731079895015fca0bf7a15"),
        ((None, "MD5"), None),
        ((None, "none"), None),
        (("abc",), None),
    ],
)
def test_digest(args, expected):
    assert digest(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            (),
            refused(1, "hash"),
        ),
        (
            (1, "MD5"),
            refused(1, "hash"),
        ),
        (
            ("a", "MD5", 1),
            refused(3, "hash"),
        ),
        (
            ("a", "sha-256"),
            (
                "JSonataException D3137: Hash algorithm 'sha-256' must be one of"
                " SHA-1, SHA-384, SHA-256, SHA-512, MD5"
            ),
        ),
        (
            ("a", "SHA256"),
            (
                "JSonataException D3137: Hash algorithm 'SHA256' must be one of"
                " SHA-1, SHA-384, SHA-256, SHA-512, MD5"
            ),
        ),
        (
            ("a", None),
            (
                "JSonataException D3137: Hash algorithm 'null' must be one of"
                " SHA-1, SHA-384, SHA-256, SHA-512, MD5"
            ),
        ),
        (
            ("a", 1),
            (
                "JSonataException D3137: Hash algorithm '1' must be one of"
                " SHA-1, SHA-384, SHA-256, SHA-512, MD5"
            ),
        ),
        (
            ("\ud83e", "MD5"),
            (
                "'utf-8' codec can't encode character '\\ud83e' in position 0:"
                " surrogates not allowed"
            ),
        ),
        (
            ("a", HUGE),
            (
                "JSonataException D3137: Hash algorithm 'a int' must be one of"
                " SHA-1, SHA-384, SHA-256, SHA-512, MD5"
            ),
        ),
    ],
)
def test_digest_of_what_fails(args, expected):
    assert str(digest(args)) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (([1, 2, 3, 4], 2), [[1, 2], [3, 4]]),
        # The last is what is left.
        (([1, 2, 3, 4], 3), [[1, 2, 3], [4]]),
        (([1, 2], 9), [[1, 2]]),
        (([1], 1), [[1]]),
        # A fraction is cut off.
        (([1, 2], 1.9), [[1], [2]]),
        (([1, 2], 0.5), None),
        (([1, 2], 0), None),
        (([], 2), None),
        # One batch without a size, even of nothing.
        (([1, 2],), [[1, 2]]),
        (([], None), [[]]),
        ((), None),
        ((None, 2), None),
    ],
)
def test_partitioned(args, expected):
    assert partitioned(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            ("a", 2),
            (
                'JSonataException T0412: Argument 1 of function "partition" must be an'
                " array of undefined"
            ),
        ),
        (
            (NULL, 2),
            (
                'JSonataException T0412: Argument 1 of function "partition" must be an'
                " array of undefined"
            ),
        ),
        (
            ([1], "2"),
            refused(2, "partition"),
        ),
        (
            ([1], True),
            refused(2, "partition"),
        ),
        (
            ([1], -1),
            "JSonataException D3137: Second argument must be zero or greater",
        ),
        (
            ([1], 2, 3),
            refused(3, "partition"),
        ),
        (([1], INFINITE), "cannot convert float infinity to integer"),
    ],
)
def test_partitioned_of_what_fails(args, expected):
    assert str(partitioned(args)) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        # The last is there when a step reaches it.
        ((0, 10, 2), [0, 2, 4, 6, 8, 10]),
        ((0, 9, 2), [0, 2, 4, 6, 8]),
        ((3, 1, -1), [3, 2, 1]),
        # Cut to whole numbers toward zero.
        ((-1.5, 2.5, 1), [-1, 0, 1, 2]),
        ((0, 3, 1.9), [0, 1, 2, 3]),
        # One number is itself, and none is nothing.
        ((1, 9, 9), 1),
        ((4, 4, 1), 4),
        ((3, 0, 1), None),
        ((0, 3, -1), None),
        ((0, 3, 0), None),
        ((0, 3, 0.5), None),
        ((), None),
        ((0, 3), None),
        ((None, 3, 1), None),
        ((0, 3, None), None),
    ],
)
def test_numbers_between(args, expected):
    assert numbers_between(args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            ("a", 3, 1),
            refused(1, "range"),
        ),
        (
            (0, NULL, 1),
            refused(2, "range"),
        ),
        (
            (0, 3, True),
            refused(3, "range"),
        ),
        (
            (0, 3, 1, 1),
            refused(4, "range"),
        ),
        ((0, INFINITE, 1), "cannot convert float infinity to integer"),
        ((0, 1e300, 1), "Python int too large to convert to C ssize_t"),
    ],
)
def test_numbers_between_of_what_fails(args, expected):
    assert str(numbers_between(args)) == expected


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (Members([("a", 1), ("b", [None, True, "x"])]), None),
        (Members([("a", 1), ("a", 1)]), "an object has a key twice"),
        (
            [Members([("b", Members([("a", 1), ("a", 2)]))])],
            "an object has a key twice",
        ),
        (1.7976931348623157e308, None),
        (float("inf"), "a number is past the range of a double"),
        ([float("-inf")], "a number is past the range of a double"),
        (Members([("a", float("nan"))]), "a number is past the range of a double"),
        (10**400, "a number is past the range of a double"),
        ([], None),
    ],
)
def test_not_taken(data, expected):
    assert not_taken(data) == expected


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (
            Members([("a", Members([])), ("b", [Members([("c", 1)])])]),
            {"a": {}, "b": [{"c": 1}]},
        ),
        ([1, None], [1, None]),
        ("x", "x"),
    ],
)
def test_merged(data, expected):
    assert merged(data) == expected
