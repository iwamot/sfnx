"""What an f-string is in JSONata: its pieces joined, and the format specs of
its fields."""

import ast
import re
import sys
from dataclasses import dataclass

from sfnx.datetimes_logic import STRFTIME_WRITTEN
from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import ADD, Expr, binary, call, literal
from sfnx.jsontypes_logic import NUMBER, STRING, article, of
from sfnx.translate_logic import Found, constant_text, known_kind, known_text, text

# The format specs of an f-string: a width, with an alignment and the
# character to fill with before it, and the digits after the decimal point a
# number is written with, or d for a whole number. $pad fills on the right for
# a positive width and on the left for a negative one, which is what < and >
# ask for. The 0 before a width fills a whole number to that width with the
# sign inside it, which is the picture's own business, and Python lets an
# alignment written out override it.
FORMAT_SPEC = re.compile(
    r"(?:(?P<fill>[^\n])?(?P<align>[<>]))?"
    r"(?P<zero>0)?"
    r"(?P<width>[1-9][0-9]*)?"
    r"(?:(?P<grouping>,)?\.(?P<precision>[0-9]+)f|(?P<whole>d))?"
)
SPEC_WRITTEN = 'f"{s:>10}", f"{total:,.2f}" or f"{n:05d}"'


def spec_of(field: ast.FormattedValue) -> str | CompileError | None:
    """The format spec of an f-string field as it is written, or None where
    the field has none. One holding a field of its own is rejected: the width
    is read where the file compiles, not where it runs."""
    if field.conversion != -1:
        return CompileError(
            "conversions such as !r and = are not supported; write {x}", field
        )
    spec = field.format_spec
    pieces = spec.values if isinstance(spec, ast.JoinedStr) else []
    if spec is None or not pieces:
        return None
    text = constant_text(pieces[0])
    if len(pieces) == 1 and text is not None:
        return text
    return CompileError(
        f"the width of a format spec is written in the source: {SPEC_WRITTEN}", spec
    )


def unformatted(field: ast.FormattedValue, datetime: bool) -> CompileError:
    """The error for a format spec of a value that JSON holds as text: Python
    gives the spec to the value itself, and a datetime reads it as a strftime
    format rather than a width."""
    advice = (
        f"; write the datetime with strftime: {STRFTIME_WRITTEN}" if datetime else ""
    )
    return CompileError(
        "a format spec here is a width or the digits of a "
        "number, and Python gives this one to the value "
        f"itself{advice}",
        field.format_spec,
    )


def field_text(field: ast.FormattedValue, value: Expr, spec: str | None) -> Found:
    """A value in an f-string: as its spec says, or through $string unless it is
    known to be a string."""
    if spec is not None:
        return formatted_value(value, field, spec)
    if value.type is not None and value.type.kinds == {STRING}:
        return value
    return text(value)


def pieces_joined(pieces: list[Expr]) -> Expr:
    """An f-string as its pieces joined with &. A value known while the file
    compiles becomes the text itself, which joins the text beside it."""
    result, *rest = collapsed(pieces) or [literal("")]
    for piece in rest:
        result = binary(result, "&", piece, ADD, of(STRING))
    return result


@dataclass(frozen=True)
class Spec:
    """A format spec: the character to fill with and the side to push the text
    to where they are written, whether a 0 is written before the width, the
    width, and how a number is written: with places digits after the decimal
    point, grouped by thousands or not, or whole."""

    fill: str | None = None
    align: str | None = None
    zero: bool = False
    width: int | None = None
    grouping: bool = False
    places: int | None = None
    whole: bool = False


# The longest text a spec asks for: Python counts no further, and a picture
# longer than the 1 MB a definition can be is in no definition.
LONGEST = sys.maxsize
LONGEST_PICTURE = 1024 * 1024


def read_spec(text: str) -> Spec | None:
    """A format spec as it is written, or None for one that is no width, no
    digits of a number and no whole number, or longer than there is text."""
    found = FORMAT_SPEC.fullmatch(text)
    if found is None:
        return None
    width, places = digits(found["width"]), digits(found["precision"])
    spec = Spec(
        found["fill"],
        found["align"],
        found["zero"] is not None,
        width,
        found["grouping"] is not None,
        places,
        found["whole"] is not None,
    )
    pictured = width if spec.zero and not spec.align else places
    if (
        (width is None and places is None and not spec.whole)
        # The 0 before a width fills a whole number to it; for a string Python
        # reads the 0 as the fill, which is written out as a fill instead.
        or (spec.zero and not spec.whole)
        or (width or 0) > LONGEST
        or (pictured or 0) > LONGEST_PICTURE
    ):
        return None
    return spec


def digits(text: str | None) -> int | None:
    """The number written with decimal digits, or one past the longest text for
    a number of more digits than that has."""
    if text is None or not text.isdecimal():
        return None
    return int(text) if len(text) <= len(str(LONGEST)) else LONGEST + 1


def formatted_value(part: Expr, node: ast.FormattedValue, text: str) -> Found:
    """A value with a format spec: the digits after the decimal point, or
    d, are the picture $formatNumber takes, and the width is $pad,
    negative where the text is pushed to the right, as it is for a number
    by default."""
    spec = read_spec(text)
    if spec is None:
        return CompileError(
            "a format spec here is a width, with a fill and < or > before "
            "it, the digits of a number, or d for a whole one: "
            f"{SPEC_WRITTEN}",
            node.format_spec,
        )
    written = spec_value(part, node, spec)
    # A whole number zero-padded by its picture is at its width already.
    if (
        isinstance(written, CompileError)
        or not spec.width
        or (spec.zero and not spec.align)
    ):
        return written
    # Python fills a string on the right and a number on the left.
    number = spec.places is not None or spec.whole
    right = spec.align == ">" or (spec.align is None and number)
    width = literal(-spec.width if right else spec.width)
    # The 0 is the fill where a side is written and no other fill is.
    fills = spec.fill or ("0" if spec.zero else None)
    fill = [literal(fills)] if fills else []
    return call("pad", [written, width, *fill], of(STRING))


def spec_value(part: Expr, node: ast.FormattedValue, spec: Spec) -> Found:
    """The text a format spec fills to its width: a number written with
    the digits the spec asks for, or the string itself."""
    if spec.places is None and not spec.whole:
        kind = known_kind(node.value, part, "str", "a width pads a string")
        if isinstance(kind, CompileError):
            return kind
        if kind == STRING:
            return part
        return CompileError(
            f"{written_as(node.value)} is {article(kind)}, and a width "
            "pads a string here; write a number with .2f or d, or "
            "build the text from it",
            node.value,
        )
    rule = "d writes a whole number" if spec.whole else "the digits format a number"
    kind = known_kind(node.value, part, "float", rule)
    if isinstance(kind, CompileError):
        return kind
    if kind != NUMBER:
        return CompileError(
            f"{written_as(node.value)} is {article(kind)}, and {rule} here",
            node.value,
        )
    return call("formatNumber", [part, literal(number_picture(spec))], of(STRING))


def number_picture(spec: Spec) -> str:
    """The picture $formatNumber writes a number with: the digits after the
    decimal point the spec asks for, or, for a whole number filled with zeros
    to its width, that width with the sign inside it, which is a picture of
    its own after the ; for a negative number."""
    if not spec.whole:
        picture = "#,##0" if spec.grouping else "0"
        places = min(spec.places or 0, LONGEST_PICTURE)
        return picture + "." + "0" * places if places > 0 else picture
    size = min(spec.width or 0, LONGEST_PICTURE)
    if not spec.zero or spec.align or size < 2:
        return "0"
    return "0" * size + ";-" + "0" * (size - 1)


def collapsed(pieces: list[Expr]) -> list[Expr]:
    """The pieces of an f-string with neighbouring ones whose text is known
    written as one string, as they would be written by hand."""
    result: list[Expr] = []
    for piece in pieces:
        known = known_text(piece)
        before = known_text(result[-1]) if result else None
        if known is None or before is None:
            result.append(piece)
            continue
        result[-1] = literal(before + known)
    return result
