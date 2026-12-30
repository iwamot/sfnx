"""What the JSONata functions of Step Functions give in a local run, where
jsonata-python has no such function or gives something else, and how values go
into an expression and come out of it.

A function takes its arguments as an expression gives them, and what it cannot
take comes back as the exception that fails the expression, or as the one
Python gives for a number it cannot convert."""

import base64
import decimal
import hashlib
import json
import re
import sys
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TypeGuard

import jsonata
from jsonata.utils import Utils

# What comes back in the place of a result.
type Problem = (
    jsonata.JException | ArithmeticError | ValueError | RecursionError | MemoryError
)


@dataclass(frozen=True)
class NumberPicture:
    """A number and a picture $formatNumber of jsonata-python writes it with."""

    number: int | float
    picture: str
    options: dict | None


@dataclass(frozen=True)
class MomentPicture:
    """A time jsonata-python writes, with a picture and a timezone if given."""

    millis: int | float
    picture: str | None
    timezone: str | None


@dataclass(frozen=True)
class FunctionText:
    """A value that is no JSON, which $string of jsonata-python writes."""

    value: object
    prettify: bool | None


def is_number(value: object) -> TypeGuard[int | float]:
    """A JSON number: an int or a float, not a boolean."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def repr_of(value: object) -> str:
    """A value as Python writes it, or its type where Python does not write it,
    as a number of more digits than it writes."""
    try:
        return repr(value)
    except (ValueError, RecursionError):
        return f"a {type(value).__name__}"


def text_of(value: object) -> str:
    """A value as a message names it: text as it is, and any other as
    repr_of says."""
    return value if isinstance(value, str) else repr_of(value)


def is_json(value: object) -> bool:
    """Whether a value is JSON: what a field can hold. One nested deeper than
    Python goes is none."""
    try:
        if isinstance(value, dict):
            return all(is_json(v) for v in value.values())
        if isinstance(value, list):
            return all(is_json(v) for v in value)
    except RecursionError:
        return False
    return value is None or isinstance(value, (str, int, float, bool))


def nulls(data: object) -> object:
    """A value as jsonata-python takes it, which reads None as undefined, or
    the RecursionError of one nested deeper than Python goes."""

    def replaced(value: object) -> object:
        if value is None:
            return Utils.NULL_VALUE
        if isinstance(value, dict):
            return {k: replaced(v) for k, v in value.items()}
        if isinstance(value, list):
            return [replaced(v) for v in value]
        return value

    try:
        return replaced(data)
    except RecursionError as exc:
        return exc


def bindings(
    variables: Mapping[str, object], states: object
) -> dict[str, object] | RecursionError:
    """The variables an expression reads, $states among them, or the
    RecursionError of nulls for one of them."""
    found = {k: nulls(v) for k, v in {**variables, "states": states}.items()}
    for value in found.values():
        if isinstance(value, RecursionError):
            return value
    return found


# jsonata-python passes an undefined argument as None, JSON null as its null
# value, and leaves an omitted one out, so the functions below take what they
# are given and check it as Step Functions does: too many arguments or one of
# the wrong type fail with T0410, and undefined gives undefined unless a
# docstring says otherwise (measured).


def mismatch(name: str, position: int) -> jsonata.JException:
    """The failure of a function for the argument at a position."""
    return jsonata.JException(
        f'T0410: Argument {position} of function "{name}" does not match'
        " function signature"
    )


def at_most(name: str, args: Sequence[object], count: int) -> jsonata.JException | None:
    """The failure of a function given more arguments than it takes."""
    return mismatch(name, count + 1) if len(args) > count else None


def listed(args: object) -> list:
    """The arguments jsonata-python calls a function with, none where it gives
    no list."""
    return args if isinstance(args, list) else []


def argument(args: Sequence[object], position: int) -> object:
    """The argument at a position from 0, None where it is left out, as an
    undefined one is."""
    return args[position] if 0 <= position < len(args) else None


def whole_part(number: float) -> int | OverflowError | ValueError:
    """A number cut to a whole number, which an infinite one has not."""
    try:
        return int(number)
    except (OverflowError, ValueError) as exc:
        return exc


def with_context(
    left_out: bool, written: Sequence[object], context: object
) -> list[object]:
    """The arguments of a function called in the place of a built-in one, with
    the context first where the call leaves the first argument out."""
    return [context, *written] if left_out else [*written]


def leaves_first_out(signature: re.Pattern[str], symbols: str) -> bool:
    """Whether a call leaves its first argument to the context, by the
    signature of the built-in function and the symbols of the types written."""
    found = signature.fullmatch(symbols)
    return found is not None and found.groups()[:1] == ("",)


# The built-in functions that fail on a text jsonata-python reads with
# Python, which raises ValueError, as Step Functions fails them (measured):
# the message, which the text ends, and whether null fails the signature, as it does for
# $toMillis, where jsonata-python raises TypeError.
CASTS = {
    "number": ("D3030: Unable to cast value to a number: ", False),
    "toMillis": (
        (
            "D3110: The argument of the toMillis function must be an ISO 8601 "
            "formatted timestamp. Given "
        ),
        True,
    ),
}


def cast_argument(args: object, context: object) -> object:
    """What a function of CASTS casts: its first argument, or the context
    where there is none."""
    return args[0] if isinstance(args, list) and args else context


def null_refused(
    name: str, null_fails: bool, args: object, context: object
) -> jsonata.JException | None:
    """The failure of a function of CASTS for a null: as what it casts where
    null_fails says so, and as any argument after it."""
    if null_fails and cast_argument(args, context) is Utils.NULL_VALUE:
        return mismatch(name, 1)
    if isinstance(args, list) and Utils.NULL_VALUE in args[1:]:
        return mismatch(name, args.index(Utils.NULL_VALUE, 1) + 1)
    return None


def uncast(message: str, value: object) -> Problem:
    """The failure of a function of CASTS for a value it cannot read."""
    written = json_text(value, None)
    if not isinstance(written, str):
        return written
    return jsonata.JException(message + written)


# The built-in functions that fail on null, by the positions it fails in, where
# jsonata-python raises a Python exception (measured).
NO_NULL = {
    "abs": {1},
    "ceil": {1},
    "floor": {1},
    "round": {1, 2},
    "sqrt": {1},
    "power": {1, 2},
    "formatBase": {1, 2},
    "formatInteger": {1, 2},
    "parseInteger": {1, 2},
    "join": {2},
    "sift": {1},
}
# The built-in functions that read null in the place of an array as an array
# of null alone, where jsonata-python reads no items, by those positions, all
# of them where None (measured).
NULL_AS_ITEM: dict[str, set[int] | None] = {
    "count": {1},
    "reverse": {1},
    "shuffle": {1},
    "single": {1},
    "sort": {1},
    "map": {1},
    "filter": {1},
    "reduce": {1},
    "zip": None,
}


def with_nulls_read(name: str, args: list) -> list | jsonata.JException:
    """The arguments of a built-in function with each null as Step Functions
    reads it there."""
    fails = NO_NULL.get(name, set())
    items = NULL_AS_ITEM.get(name, set())
    read = []
    for position, arg in enumerate(args, 1):
        if arg is Utils.NULL_VALUE and position in fails:
            return mismatch(name, position)
        one = arg is Utils.NULL_VALUE and (items is None or position in items)
        read.append([arg] if one else arg)
    return read


def called_with(name: str, args: object) -> list | jsonata.JException:
    """What a built-in function is called with. $sort of items that are not
    all strings or all numbers fails without a function to compare them,
    unless there is one item (measured)."""
    read = with_nulls_read(name, listed(args))
    if isinstance(read, jsonata.JException) or name != "sort":
        return read
    if comparing(name, read) is None and not sortable(argument(read, 0)):
        return jsonata.JException(
            "D3070: The single argument form of the sort function can only be"
            " applied to an array of strings or an array of numbers"
        )
    return read


def comparing(name: str, args: list) -> object:
    """The function $sort compares its items with, None where it has none and
    for the other functions."""
    return None if name != "sort" or args[1:] in ([], [None]) else args[1]


def order_of(compared: int) -> int:
    """The order of two items as jsonata-python sorts by it, given what the
    function of $sort says of the earlier and the later one. Step Functions
    moves an item before an earlier one only where the function says so, and
    leaves the others in the order they came (measured), where jsonata-python
    turns around those the function orders neither way."""
    return -1 if compared > 0 else 0


def sortable(items: object) -> bool:
    """Whether $sort orders the items without a function to compare them."""
    return (
        not isinstance(items, list)
        or len(items) < 2
        or all(isinstance(item, str) for item in items)
        or all(is_number(item) for item in items)
    )


class Members(list[tuple[str, object]]):
    """The keys and the values of a JSON object in order, a repeated key among
    them."""


def not_taken(data: object) -> str | None:
    """What $parse finds wrong in what Python's json reads: a repeated key, or a
    number no double holds, as NaN and Infinity."""
    if isinstance(data, Members):
        keys = [key for key, _ in data]
        if len({*keys}) != len(keys):
            return "an object has a key twice"
        return next(filter(None, (not_taken(value) for _, value in data)), None)
    if isinstance(data, list):
        return next(filter(None, map(not_taken, data)), None)
    if isinstance(data, (int, float)) and not abs(data) <= sys.float_info.max:
        return "a number is past the range of a double"
    return None


def merged(data: object) -> object:
    """Data with each object as a dict."""
    if isinstance(data, Members):
        return {key: merged(value) for key, value in data}
    return [merged(value) for value in data] if isinstance(data, list) else data


def parsed(args: Sequence[object]) -> object:
    """$parse as Python's json reads the text, which rejects
    single quotes where Step Functions reads them. No text or undefined
    gives undefined, and anything but a string fails, as do a repeated key and a
    number past the range of a double (measured)."""
    text = text_argument("parse", args)
    if not isinstance(text, str):
        return text
    try:
        read = json.loads(text, object_pairs_hook=Members)
        reason = not_taken(read)
        return nulls(merged(read)) if reason is None else jsonata.JException(reason)
    except ValueError as exc:
        return jsonata.JException(str(exc))
    except RecursionError as exc:
        return exc


def seed_of(args: Sequence[object]) -> int | float | None | jsonata.JException:
    """The seed of $random, None without one. A seed that is not a number
    fails (measured)."""
    refused = at_most("random", args, 1)
    if refused is not None:
        return refused
    seed = argument(args, 0)
    return seed if seed is None or is_number(seed) else mismatch("random", 1)


def seeded_number(seed: float) -> float | OverflowError:
    """The number from 0 up to 1 that $random gives for a seed, the same for
    the same seed. It comes from the SHA-256 of the seed, and is not the one
    Step Functions gives."""
    try:
        written = repr(float(seed))
    except OverflowError as exc:
        return exc
    return int.from_bytes(hashlib.sha256(written.encode()).digest()[:7]) / 2**56


def text_argument(name: str, args: Sequence[object]) -> str | None | jsonata.JException:
    """The one text a function takes: None for undefined, and a failure for
    anything but a string (measured)."""
    refused = at_most(name, args, 1)
    if refused is not None:
        return refused
    text = argument(args, 0)
    return text if text is None or isinstance(text, str) else mismatch(name, 1)


def url_component(args: Sequence[object]) -> str | None | jsonata.JException:
    """$decodeUrlComponent as Step Functions evaluates it: + is a space, a
    malformed escape such as %zz fails, and a broken UTF-8 sequence is U+FFFD
    (measured)."""
    text = text_argument("decodeUrlComponent", args)
    if not isinstance(text, str):
        return text
    if re.search(r"%(?![0-9A-Fa-f]{2})", text):
        return jsonata.JException(
            f"Malformed URL passed to $decodeUrlComponent(): {text}"
        )
    return urllib.parse.unquote_plus(text)


def base64_text(args: Sequence[object]) -> str | None | jsonata.JException:
    """$base64decode as Step Functions evaluates it: text missing its padding
    is read, and a character outside the alphabet fails (measured)."""
    text = text_argument("base64decode", args)
    if not isinstance(text, str):
        return text
    padded = text + "=" * (-len(text) % 4)
    try:
        return base64.b64decode(padded, validate=True).decode()
    except ValueError as exc:
        return jsonata.JException(str(exc))


# The pictures the compiler writes for a format spec: whole numbers, grouped
# or not, with the digits after the decimal point the spec asked for, and the
# zeros a whole number is filled to, with the sign inside them.
GENERATED_PICTURE = re.compile(
    r"(?P<grouped>#,##)?0(?:\.(?P<decimals>0+))?|(?P<zeros>0+);-0+"
)


def number_formatted(args: Sequence[object]) -> str | None | NumberPicture | Problem:
    """$formatNumber as Step Functions evaluates it: the number is rounded
    half to even on the decimal it is written as, so 0.125 to two places is
    0.12 and 2.675 is 2.68 (measured). jsonata-python rounds the binary value
    instead, giving 0.13 and 2.67, so the pictures the compiler writes are
    evaluated here and any other is left to it. An undefined number gives
    undefined (measured)."""
    refused = at_most("formatNumber", args, 3)
    if refused is not None:
        return refused
    value, picture, options = (argument(args, i) for i in range(3))
    if value is None:
        return None
    if not is_number(value):
        return mismatch("formatNumber", 1)
    if not isinstance(picture, str):
        return mismatch("formatNumber", 2)
    if options is not None and not isinstance(options, dict):
        return mismatch("formatNumber", 3)
    found = GENERATED_PICTURE.fullmatch(picture)
    if found is None or options is not None:
        return NumberPicture(value, picture, options)
    written = rounded(value, len(found["decimals"] or ""))
    if not isinstance(written, decimal.Decimal):
        return written
    if found["zeros"]:
        return zero_filled(written, len(found["zeros"]))
    return f"{written:,f}" if found["grouped"] else f"{written:f}"


def rounded(
    value: float, places: int
) -> decimal.Decimal | decimal.InvalidOperation | ValueError:
    """A number to so many places after the point, rounded half to even."""
    # The widest decimal a double holds is 309 digits, and the picture asks for
    # its own after the point. JSONata reads -0.0 as 0.
    context = decimal.Context(prec=309 + places + 1, rounding=decimal.ROUND_HALF_EVEN)
    try:
        unit = decimal.Decimal(1).scaleb(-places, context)
        return decimal.Decimal(repr(value or 0)).quantize(unit, context=context)
    except (decimal.InvalidOperation, ValueError) as exc:
        return exc


def zero_filled(whole: decimal.Decimal, width: int) -> str | decimal.InvalidOperation:
    """A whole number with zeros before it up to the width. The sign is
    written before the zeros and counts inside the width, for a negative
    number rounded to 0 too."""
    try:
        whole.compare_signal(decimal.Decimal(0), decimal.Context())
    except decimal.InvalidOperation as exc:
        return exc
    digits = f"{whole:f}".removeprefix("-")
    if whole.is_signed():
        return "-" + digits.rjust(width - 1, "0")
    return digits.rjust(width, "0")


def string_of(args: Sequence[object]) -> str | None | FunctionText | Problem:
    """$string as Step Functions evaluates it: a string as it is, and any
    other JSON value as the JSON text Step Functions writes, which
    jsonata-python writes otherwise for numbers and escapes (measured). true
    as the second argument puts each member on a line of its own, indented by
    two spaces. A function is left to jsonata-python, which writes it as an
    empty string, as Step Functions does."""
    refused = at_most("string", args, 2)
    if refused is not None:
        return refused
    value, prettify = argument(args, 0), argument(args, 1)
    if prettify is not None and not isinstance(prettify, bool):
        return mismatch("string", 2)
    if value is None or isinstance(value, str):
        return value
    if value is not Utils.NULL_VALUE and not isinstance(
        value, (dict, list, int, float)
    ):
        return FunctionText(value, prettify)
    return json_text(value, 0 if prettify else None)


# The characters Step Functions escapes in JSON text. Every other character,
# U+0001 and U+2028 among them, is written as it is (measured).
JSON_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def json_text(value: object, depth: int | None) -> str | Problem:
    """A value as Step Functions writes it in $string: without spaces, or,
    with a depth, each member on a line indented two spaces for each level it
    is nested. A function, as JSONata writes one, is an empty string. One
    nested deeper than Python goes gives its RecursionError."""
    try:
        if value is Utils.NULL_VALUE:
            return "null"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)):
            return number_text(value)
        if isinstance(value, str):
            return '"' + "".join(JSON_ESCAPES.get(c, c) for c in value) + '"'
        inner = None if depth is None else depth + 1
        if isinstance(value, dict):
            colon = ":" if depth is None else ": "
            members = [
                joined([json_text(k, None), json_text(v, inner)], colon)
                for k, v in value.items()
            ]
            return enclosed("{", members, "}", depth)
        if isinstance(value, list):
            return enclosed("[", [json_text(item, inner) for item in value], "]", depth)
    except RecursionError as exc:
        return exc
    return '""'


def joined(parts: Sequence[str | Problem], between: str) -> str | Problem:
    """The texts in one, or the first problem in the place of a text."""
    for part in parts:
        if not isinstance(part, str):
            return part
    return between.join(str(part) for part in parts)


def enclosed(
    start: str,
    members: Sequence[str | Problem],
    end: str,
    depth: int | None,
) -> str | Problem:
    """The members of an object or an array between its brackets, on lines of
    their own where depth says how deep it is nested."""
    apart = depth is not None and bool(members)
    indent = "\n" + "  " * ((depth or 0) + 1) if apart else ""
    inside = joined(members, "," + indent)
    if not isinstance(inside, str):
        return inside
    before_end = "\n" + "  " * (depth or 0) if apart else ""
    return start + indent + inside + before_end + end


def number_text(number: float) -> str | OverflowError | ValueError:
    """A number as Step Functions writes it in $string (measured): a whole
    number below 1e21 in its digits, a larger one in exponent notation, and any
    other rounded down to 15 significant digits, without trailing zeros, in
    exponent notation from 1e-7 down and wherever the digits end before the
    decimal point (1.23456789012345e+15)."""
    whole = whole_part(number)
    if not isinstance(whole, int):
        return whole
    if number == whole and abs(number) < 1e21:
        return str(whole)
    if number == whole:
        try:
            return repr(float(number))
        except OverflowError as exc:
            return exc
    context = decimal.Context(prec=15, rounding=decimal.ROUND_FLOOR)
    rounded = context.plus(decimal.Decimal(repr(number))).normalize(context)
    return str(rounded).replace("E", "e")


# A timezone as JSONata writes one. Step Functions reads utc as UTC, where
# jsonata-python fails on it (measured), and so does this for any other text.
TIMEZONE = re.compile(r"[+-]\d{4}")


def timezone_of(value: object) -> str | None:
    """The timezone an argument names, None for UTC."""
    return value if isinstance(value, str) and TIMEZONE.fullmatch(value) else None


def milliseconds(nanoseconds: int) -> int:
    """A time in whole milliseconds, as $millis gives it."""
    return nanoseconds // 1_000_000


def moment_text(
    moment: datetime, args: Sequence[object]
) -> str | MomentPicture | jsonata.JException:
    """What $now() gives at a moment in UTC: the time to the millisecond, as
    Step Functions gives it, or written with the picture string and timezone
    given, which jsonata-python formats the way Step Functions does
    (measured)."""
    refused = at_most("now", args, 2)
    if refused is not None:
        return refused
    picture = argument(args, 0)
    if picture is None:
        return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if not isinstance(picture, str):
        return mismatch("now", 1)
    millis = int(moment.timestamp() * 1000)
    return MomentPicture(millis, picture, timezone_of(argument(args, 1)))


def moment_of(args: Sequence[object]) -> None | MomentPicture | jsonata.JException:
    """What $fromMillis writes, with the timezone read as Step Functions reads
    it. Millis that are not a number, text among them, give undefined
    (measured)."""
    refused = at_most("fromMillis", args, 3)
    if refused is not None:
        return refused
    millis, picture = argument(args, 0), argument(args, 1)
    if not is_number(millis):
        return None
    if picture is not None and not isinstance(picture, str):
        return mismatch("fromMillis", 2)
    return MomentPicture(millis, picture, timezone_of(argument(args, 2)))


# The algorithms $hash takes, spelled only this way (measured).
ALGORITHMS = {
    "MD5": "md5",
    "SHA-1": "sha1",
    "SHA-256": "sha256",
    "SHA-384": "sha384",
    "SHA-512": "sha512",
}


def digest(args: Sequence[object]) -> str | None | Problem:
    """$hash: the hex digest of the UTF-8 text. Undefined text or no algorithm
    gives undefined; no argument, text that is not a string, and an undefined
    or unknown algorithm fail (measured)."""
    refused = at_most("hash", args, 2)
    if refused is not None:
        return refused
    if not args:
        return mismatch("hash", 1)
    text = args[0]
    if text is None:
        return None
    if not isinstance(text, str):
        return mismatch("hash", 1)
    if len(args) == 1:
        return None
    algorithm = args[1]
    name = ALGORITHMS.get(algorithm) if isinstance(algorithm, str) else None
    if name is None:
        shown = "null" if algorithm is None else text_of(algorithm)
        return jsonata.JException(
            f"D3137: Hash algorithm '{shown}' must be one of"
            " SHA-1, SHA-384, SHA-256, SHA-512, MD5"
        )
    try:
        return hashlib.new(name, text.encode()).hexdigest()
    except UnicodeEncodeError as exc:
        return exc


def partitioned(args: Sequence[object]) -> list | None | Problem:
    """$partition: batches of the size, a fraction cut to a whole number. No
    items, undefined items or a size of 0 give undefined, and no size or an
    undefined one makes the items one batch, even when there are none. Items
    that are not an array, a size that is not a number, and a size below 0
    fail (measured)."""
    refused = at_most("partition", args, 2)
    if refused is not None:
        return refused
    items, size = argument(args, 0), argument(args, 1)
    if items is None:
        return None
    if not isinstance(items, list):
        return jsonata.JException(
            'T0412: Argument 1 of function "partition" must be an array of undefined'
        )
    if size is None:
        return [items]
    if not is_number(size):
        return mismatch("partition", 2)
    if size < 0:
        return jsonata.JException("D3137: Second argument must be zero or greater")
    whole = whole_part(size)
    if not isinstance(whole, int):
        return whole
    if whole == 0:
        return None
    batches = [items[i : i + whole] for i in range(0, len(items), whole)]
    return batches or None


def numbers_between(args: Sequence[object]) -> list[int] | int | None | Problem:
    """$range: from first by step through last, included when reached, each
    cut to a whole number. Fewer than three arguments, an undefined one or a
    step of 0 give undefined, and one that is not a number fails. The numbers
    are a sequence, as a path gives: none is undefined and one is that number
    (measured)."""
    refused = at_most("range", args, 3)
    if refused is not None:
        return refused
    if len(args) < 3 or any(value is None for value in args):
        return None
    bounds: list[int] = []
    for position, value in enumerate(args, 1):
        if not is_number(value):
            return mismatch("range", position)
        bound = whole_part(value)
        if not isinstance(bound, int):
            return bound
        bounds.append(bound)
    first, last, step = bounds
    if step == 0:
        return None
    try:
        result = [*range(first, last + (1 if step > 0 else -1), step)]
    except (MemoryError, OverflowError) as exc:
        return exc
    if len(result) < 2:
        return result[0] if result else None
    return result
