"""The JSONata of an f-string: its pieces joined, and the fields of the format
spec of Python that $pad and $formatNumber write."""

import ast
import sys

import pytest

from sfnx.expressions_logic import ADD
from sfnx.format_logic import (
    Spec,
    collapsed,
    digits,
    field_text,
    formatted_value,
    number_picture,
    pieces_joined,
    read_spec,
    spec_of,
    spec_value,
    unformatted,
)
from sfnx.jsontypes_logic import NULL, STRING, Type
from tests.tables import (
    HALF,
    NONE,
    ONE,
    SUM,
    TEXT,
    YES,
    A,
    B,
    N,
    S,
    T,
    X,
    js,
    node,
    text,
)


def field(code: str) -> ast.FormattedValue:
    """The one field of an f-string written in Python."""
    tree = node(code)
    assert isinstance(tree, ast.JoinedStr)
    [found] = tree.values
    assert isinstance(found, ast.FormattedValue)
    return found


FIELD = field("f'{x:9}'")


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (field("f'{x}'"), None),
        (field("f'{x:}'"), None),
        (field("f'{x:>10}'"), ">10"),
        (field("f'{x:%Y-%m}'"), "%Y-%m"),
        (ast.FormattedValue(ast.Name("x"), -1), None),
    ],
)
def test_spec_of(written, expected):
    assert spec_of(written) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            field("f'{x!r}'"),
            "<string>:1:3: conversions such as !r and = are not supported; write {x}",
        ),
        (
            field("f'{x!s:>3}'"),
            "<string>:1:3: conversions such as !r and = are not supported; write {x}",
        ),
        # A width that is read when it runs.
        (
            field("f'{x:{w}}'"),
            (
                "<string>:1:5: the width of a format spec is written in the source:"
                ' f"{s:>10}", f"{total:,.2f}" or f"{n:05d}"'
            ),
        ),
        (
            field("f'{x:>{w}}'"),
            (
                "<string>:1:5: the width of a format spec is written in the source:"
                ' f"{s:>10}", f"{total:,.2f}" or f"{n:05d}"'
            ),
        ),
    ],
)
def test_spec_of_what_is_none(written, expected):
    assert str(spec_of(written)) == expected


@pytest.mark.parametrize(
    ("datetime", "expected"),
    [
        (
            False,
            (
                "<string>:1:5: a format spec here is a width or the digits of a number, and"
                " Python gives this one to the value itself"
            ),
        ),
        (
            True,
            (
                "<string>:1:5: a format spec here is a width or the digits of a number, and"
                " Python gives this one to the value itself; write the datetime with"
                ' strftime: datetime.now().strftime("%Y-%m-%d")'
            ),
        ),
    ],
)
def test_unformatted(datetime, expected):
    assert str(unformatted(FIELD, datetime)) == expected


@pytest.mark.parametrize(
    ("value", "spec", "expected"),
    [
        (S, None, S),
        (N, None, js("$string($n)", "n", type=TEXT, defined=True, total=True)),
        # A value that may be None is written with $string, which gives null.
        (
            js("$x", "x", type=Type(frozenset({STRING, NULL}))),
            None,
            js("$string($x)", "x", type=TEXT),
        ),
        (YES, None, text("true", "'true'")),
        (S, "9", js("$pad($s, 9)", "s", type=TEXT, defined=True)),
    ],
)
def test_field_text(value, spec, expected):
    assert field_text(FIELD, value, spec) == expected


@pytest.mark.parametrize(
    ("pieces", "expected"),
    [
        ([], text("", "''")),
        ([S], S),
        ([A, ONE, B], text("a1b", "'a1b'")),
        (
            [A, S, B, YES],
            js("'a' & $s & 'btrue'", "s", ADD, TEXT, defined=True, total=True),
        ),
        (
            [S, SUM],
            js("$s & ($n + $m)", "s n m", ADD, TEXT, defined=True),
        ),
    ],
)
def test_pieces_joined(pieces, expected):
    assert pieces_joined(pieces) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("5", Spec(width=5)),
        (">10", Spec(align=">", width=10)),
        ("*<6", Spec("*", "<", width=6)),
        ("<<6", Spec("<", "<", width=6)),
        ("><6", Spec(">", "<", width=6)),
        (".2f", Spec(places=2)),
        (".0f", Spec(places=0)),
        (",.0f", Spec(grouping=True, places=0)),
        ("日>9,.1f", Spec("日", ">", width=9, grouping=True, places=1)),
        ("d", Spec(whole=True)),
        ("5d", Spec(width=5, whole=True)),
        ("05d", Spec(zero=True, width=5, whole=True)),
        ("0d", Spec(zero=True, whole=True)),
        ("<05d", Spec(align="<", zero=True, width=5, whole=True)),
        ("0>05d", Spec("0", ">", zero=True, width=5, whole=True)),
        # Python counts no further.
        ("9223372036854775807", Spec(width=sys.maxsize)),
        (">09223372036854775807d", Spec(None, ">", True, sys.maxsize, whole=True)),
        # A picture is in a definition, of 1 MB at most.
        (".1048576f", Spec(places=1_048_576)),
        ("01048576d", Spec(zero=True, width=1_048_576, whole=True)),
        # Not a spec at all, or one that is not supported.
        ("", None),
        ("<", None),
        ("*<", None),
        ("0", None),
        ("05", None),
        (">05", None),
        ("05.2f", None),
        ("^5", None),
        ("=5d", None),
        ("+d", None),
        (" 5", None),
        ("5.2", None),
        (".f", None),
        ("f", None),
        (",", None),
        (",d", None),
        ("08,d", None),
        ("_d", None),
        ("5s", None),
        ("x", None),
        (".1%", None),
        ("%Y", None),
        ("\n<5", None),
        ("\u0663", None),
        ("9223372036854775808", None),
        (".1048577f", None),
        ("01048577d", None),
    ],
)
def test_read_spec(written, expected):
    assert read_spec(written) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("0", 0),
        ("007", 7),
        ("123456", 123456),
        ("9223372036854775807", sys.maxsize),
        (None, None),
        ("", None),
        ("-1", None),
        ("1.5", None),
        ("1e3", None),
        (" 1", None),
        # Python reads no number of more than 4300 digits.
        ("9" * 5000, sys.maxsize + 1),
    ],
)
def test_digits(written, expected):
    assert digits(written) == expected


# Python fills a string on the right and a number on the left, and so does
# $pad for a positive width and for a negative one.
@pytest.mark.parametrize(
    ("value", "spec", "expected"),
    [
        (S, "9", js("$pad($s, 9)", "s", type=TEXT, defined=True)),
        (S, "<9", js("$pad($s, 9)", "s", type=TEXT, defined=True)),
        (S, ">9", js("$pad($s, -9)", "s", type=TEXT, defined=True)),
        (S, "*>9", js("$pad($s, -9, '*')", "s", type=TEXT, defined=True)),
        (N, ".2f", js("$formatNumber($n, '0.00')", "n", type=TEXT, defined=True)),
        (
            N,
            "9.2f",
            js("$pad($formatNumber($n, '0.00'), -9)", "n", type=TEXT, defined=True),
        ),
        (
            N,
            "<9d",
            js("$pad($formatNumber($n, '0'), 9)", "n", type=TEXT, defined=True),
        ),
        # The 0 puts the sign before the zeros, and is a fill beside a side.
        (
            N,
            "03d",
            js("$formatNumber($n, '000;-00')", "n", type=TEXT, defined=True),
        ),
        (
            N,
            "<03d",
            js("$pad($formatNumber($n, '0'), 3, '0')", "n", type=TEXT, defined=True),
        ),
        (
            N,
            "*>03d",
            js("$pad($formatNumber($n, '0'), -3, '*')", "n", type=TEXT, defined=True),
        ),
    ],
)
def test_formatted_value(value, spec, expected):
    assert formatted_value(value, FIELD, spec) == expected


@pytest.mark.parametrize(
    ("value", "spec", "expected"),
    [
        (
            S,
            "^9",
            (
                "<string>:1:5: a format spec here is a width, with a fill and < or > before"
                " it, the digits of a number, or d for a whole one:"
                ' f"{s:>10}", f"{total:,.2f}" or f"{n:05d}"'
            ),
        ),
        (
            N,
            "9",
            (
                "<string>:1:4: x is a number, and a width pads a string here; write a"
                " number with .2f or d, or build the text from it"
            ),
        ),
    ],
)
def test_formatted_value_of_what_has_none(value, spec, expected):
    assert str(formatted_value(value, FIELD, spec)) == expected


@pytest.mark.parametrize(
    ("value", "spec", "expected"),
    [
        (S, Spec(width=9), S),
        (
            N,
            Spec(width=9, places=1),
            js("$formatNumber($n, '0.0')", "n", type=TEXT, defined=True),
        ),
        (
            N,
            Spec(whole=True),
            js("$formatNumber($n, '0')", "n", type=TEXT, defined=True),
        ),
    ],
)
def test_spec_value(value, spec, expected):
    assert spec_value(value, FIELD, spec) == expected


@pytest.mark.parametrize(
    ("value", "spec", "expected"),
    [
        (
            X,
            Spec(width=9),
            (
                "<string>:1:4: a width pads a string, so the type of x must be known;"
                " annotate it where it is assigned: x: str = ..."
            ),
        ),
        (
            T,
            Spec(width=9),
            (
                "<string>:1:4: x is a boolean, and a width pads a string here; write a"
                " number with .2f or d, or build the text from it"
            ),
        ),
        (
            X,
            Spec(places=1),
            (
                "<string>:1:4: the digits format a number, so the type of x must be known;"
                " annotate it where it is assigned: x: float = ..."
            ),
        ),
        (
            S,
            Spec(places=1),
            "<string>:1:4: x is a string, and the digits format a number here",
        ),
        (
            S,
            Spec(whole=True),
            "<string>:1:4: x is a string, and d writes a whole number here",
        ),
    ],
)
def test_spec_value_of_another_type(value, spec, expected):
    assert str(spec_value(value, FIELD, spec)) == expected


# A picture of JSONata has a 0 for a digit that is always there, a # for one
# that may be, and the picture of a negative number after a ;.
@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (Spec(places=0), "0"),
        (Spec(places=2), "0.00"),
        (Spec(grouping=True, places=0), "#,##0"),
        (Spec(grouping=True, places=3), "#,##0.000"),
        (Spec(whole=True), "0"),
        (Spec(width=5, whole=True), "0"),
        (Spec(zero=True, whole=True), "0"),
        (Spec(zero=True, width=1, whole=True), "0"),
        (Spec(zero=True, width=2, whole=True), "00;-0"),
        (Spec(zero=True, width=5, whole=True), "00000;-0000"),
        # $pad fills this one.
        (Spec(align=">", zero=True, width=5, whole=True), "0"),
        (Spec(width=5), "0"),
        (Spec(places=-1), "0"),
        (Spec(places=10**30), "0." + "0" * 1_048_576),
        (
            Spec(zero=True, width=10**30, whole=True),
            "0" * 1_048_576 + ";-" + "0" * 1_048_575,
        ),
    ],
)
def test_number_picture(spec, expected):
    assert number_picture(spec) == expected


@pytest.mark.parametrize(
    ("pieces", "expected"),
    [
        ([], []),
        ([S, S], [S, S]),
        ([ONE], [ONE]),
        ([A, ONE, YES, NONE], [text("a1truenull", "'a1truenull'")]),
        ([A, B, S, A, B], [text("ab", "'ab'"), S, text("ab", "'ab'")]),
        # Python and JSONata write a fraction each in its own way.
        ([A, HALF, B], [A, HALF, B]),
        # Neither text opens a template, and both together do.
        (
            [text("{", "'{'"), text("% 1", "'% 1'")],
            [js("'{% 1'", type=TEXT, defined=True, total=True)],
        ),
    ],
)
def test_collapsed(pieces, expected):
    assert collapsed(pieces) == expected
