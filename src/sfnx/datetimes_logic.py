"""What the datetimes and timedeltas of Python are in JSONata: the milliseconds
since the epoch, and the timestamps written from them."""

import ast
import datetime as dt
import itertools

from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import (
    ADD,
    ATOM,
    MULTIPLY,
    Expr,
    binary,
    call,
    expression,
    literal,
)
from sfnx.jsontypes_logic import NUMBER, STRING, of
from sfnx.module_logic import qualified, target_of
from sfnx.syntax_logic import EXACT
from sfnx.translate_logic import constant_text, difference, sum_of

# The calls that make a datetime, a value JSON does not have: str() and an
# f-string write one as the timestamp text it holds, .timestamp() as the
# seconds since the epoch, and wait(until=) waits for the moment itself.
NOW = "datetime.datetime.now"
FROM_ISO = "datetime.datetime.fromisoformat"
FROM_TIMESTAMP = "datetime.datetime.fromtimestamp"
DATETIMES = (NOW, FROM_ISO, FROM_TIMESTAMP)

# A span of time added to a datetime or taken from one. The units are those
# timedelta takes to the millisecond: microseconds is left out, as Step
# Functions keeps time to the millisecond.
TIMEDELTA = "datetime.timedelta"
# How a hand-writer spells the milliseconds in one of each unit of timedelta,
# so the unit shows: a day is 24 * 60 * 60 * 1000.
UNIT_SPELLINGS = {
    604_800_000: "7 * 24 * 60 * 60 * 1000",
    86_400_000: "24 * 60 * 60 * 1000",
    3_600_000: "60 * 60 * 1000",
    60_000: "60 * 1000",
    1000: "1000",
}
# The units of timedelta, and the milliseconds in one of each.
TIMEDELTA_UNITS = {
    "weeks": 604_800_000,
    "days": 86_400_000,
    "hours": 3_600_000,
    "minutes": 60_000,
    "seconds": 1000,
    "milliseconds": 1,
}
TIMEDELTA_WRITTEN = "timedelta(hours=1)"
# How far timedeltas move a datetime: the units written in the source, each as
# a signed count and the milliseconds in one of it, and each unit given a value
# only known when it runs, with the signed milliseconds in one of it.
Terms = tuple[tuple[int, int], ...]
Span = tuple[Terms, tuple[tuple[ast.expr, int], ...]]
NO_SPAN: Span = ((), ())

# The strftime directives that have a picture component writing the same
# value, measured against CPython on Step Functions. The rest are left out:
# the locale names and the week numbers are spelled differently, and the three
# below differ in what they hold.
DIRECTIVES = {
    "Y": "[Y0001]",
    "y": "[Y01]",
    "m": "[M01]",
    "d": "[D01]",
    "H": "[H01]",
    "M": "[m01]",
    "S": "[s01]",
    "j": "[d001]",
}
# Why a directive that looks close enough is left out anyway.
UNPICTURED = {
    "f": ", which is microseconds where Step Functions keeps time to the millisecond",
    "z": ", whose offset is empty in Python for a datetime with no time zone",
    "Z": ", whose name is empty in Python for a datetime with no time zone",
}
STRFTIME_WRITTEN = 'datetime.now().strftime("%Y-%m-%d")'

# Calls whose value is an object that JSON holds as text, so they are written
# in str() or an f-string, the datetimes also in .timestamp(): how many
# arguments the call takes, how it is written and what it returns in Python.
STRINGIFIED = {
    "uuid.uuid4": (0, "uuid.uuid4()", "a UUID object"),
    NOW: (0, "datetime.now()", "a datetime object"),
    FROM_ISO: (1, "datetime.fromisoformat(text)", "a datetime object"),
    FROM_TIMESTAMP: (1, "datetime.fromtimestamp(seconds)", "a datetime object"),
}


# The call that makes a datetime, and the span that the timedeltas around it
# move it.
type Moment = tuple[ast.Call, Span]


def datetime_moment(
    node: ast.expr, names: dict[str, str], defined: bool
) -> Moment | CompileError | None:
    """The call a datetime expression is made by and the span the
    timedeltas around it move it, or None where the expression is not a
    datetime. defined says whether a function of the module is named
    timedelta."""
    if isinstance(node, ast.Call):
        arity = arity_of(node, names)
        if arity is None or len(node.args) != arity or node.keywords:
            return None
        return node, NO_SPAN
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, (ast.Add, ast.Sub)):
        return None
    moment = datetime_moment(node.left, names, defined)
    if isinstance(moment, CompileError):
        return moment
    span = timedelta_span(node.right, names, defined)
    if isinstance(span, CompileError):
        return span
    if moment is None and isinstance(node.op, ast.Add):
        # timedelta + datetime names the same moment as datetime + timedelta.
        moment = datetime_moment(node.right, names, defined)
        if isinstance(moment, CompileError):
            return moment
        span = timedelta_span(node.left, names, defined)
        if isinstance(span, CompileError):
            return span
    if moment is None or span is None:
        return None
    made, shift = moment
    return made, joined(shift, span, 1 if isinstance(node.op, ast.Add) else -1)


def arity_of(node: ast.Call, names: dict[str, str]) -> int | None:
    """How many arguments a call that makes a datetime takes, or None where it
    makes none."""
    target = target_of(node.func, names)
    return STRINGIFIED[target][0] if target in DATETIMES else None


def timedelta_span(
    node: ast.expr, names: dict[str, str], defined: bool
) -> Span | CompileError | None:
    """The span a timedelta() call names, or None where the expression is
    not one. defined says whether a function of the module is named
    timedelta. A unit given a value not written in the source is kept to be
    multiplied when it runs."""
    if not isinstance(node, ast.Call):
        return None
    if target_of(node.func, names) != TIMEDELTA:
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "timedelta"
            and node.func.id not in names
            and not defined
        ):
            return CompileError(
                "timedelta is not imported; write from datetime import timedelta",
                node.func,
            )
        return None
    if node.args:
        return CompileError(
            f"timedelta takes its units by name here: {TIMEDELTA_WRITTEN}", node
        )
    units: dict[str, int | float] = {}
    given: list[tuple[ast.expr, int]] = []
    for keyword in node.keywords:
        if keyword.arg == "microseconds":
            return CompileError(
                "Step Functions keeps time to the millisecond, so timedelta "
                "takes no microseconds here",
                keyword.value,
            )
        if keyword.arg not in TIMEDELTA_UNITS:
            return CompileError(
                f"timedelta takes {spoken(list(TIMEDELTA_UNITS))} here: "
                f"{TIMEDELTA_WRITTEN}",
                keyword.value if keyword.arg else node,
            )
        written = written_unit(keyword.value)
        if written is None:
            given.append((keyword.value, TIMEDELTA_UNITS[keyword.arg]))
        else:
            units[keyword.arg] = written
    terms = terms_of(node, units)
    return terms if isinstance(terms, CompileError) else (terms, tuple(given))


def terms_of(node: ast.Call, units: dict[str, int | float]) -> Terms | CompileError:
    """The units of a timedelta() call that are written in the source. Whole
    numbers are kept apart, so the expression shows each unit as a count of it;
    where one is a fraction, they are added up here into one number of
    milliseconds, which a double holds exactly."""
    try:
        span = dt.timedelta(**{n: units[n] for n in TIMEDELTA_UNITS if n in units})
    except (OverflowError, ValueError):
        return CompileError(
            f"{written_as(node)} is longer than a timedelta holds", node
        )
    microseconds = span // dt.timedelta(microseconds=1)
    if microseconds % 1000:
        return CompileError(
            f"Step Functions keeps time to the millisecond, and "
            f"{written_as(node)} is a fraction of one",
            node,
        )
    total = microseconds // 1000
    terms = tuple(
        (count, TIMEDELTA_UNITS[unit])
        for unit, count in units.items()
        if type(count) is int and count and unit in TIMEDELTA_UNITS
    )
    exact = all(abs(n * millis) <= EXACT for n, millis in terms)
    whole = all(type(count) is int for count in units.values())
    if whole and exact and sum(n * m for n, m in terms) == total:
        return terms
    return ((1 if total > 0 else -1, abs(total)),) if total else ()


def takes_time(
    node: ast.expr, names: dict[str, str], defined: bool
) -> bool | CompileError:
    """Whether an expression makes a timedelta: a timedelta() call, or one
    datetime taken from another."""
    if isinstance(node, ast.Call):
        return target_of(node.func, names) == TIMEDELTA
    between = moments_between(node, names, defined)
    return between if isinstance(between, CompileError) else between is not None


def timedelta_attribute(node: ast.Attribute) -> CompileError:
    """The error for an attribute of a timedelta."""
    return CompileError(
        "a timedelta is seconds through total_seconds() here: "
        f"{parenthesized(node.value)}.total_seconds()",
        node,
    )


def datetime_value(node: ast.BinOp) -> CompileError:
    """The error for a datetime read as a value."""
    return CompileError(
        f"{written_as(node)} is a datetime object, not JSON; write "
        "str(dt), dt.timestamp() or wait(until=dt)",
        node,
    )


def datetime_argument(
    made: ast.Call, names: dict[str, str]
) -> tuple[ast.expr, str, str] | None:
    """What the call that makes a datetime is given, with the type it must be
    of and what a message says of another; None for a call given nothing."""
    target = target_of(made.func, names)
    if not made.args:
        return None
    if target == FROM_ISO:
        rule = "datetime.fromisoformat() reads a timestamp string"
        return made.args[0], STRING, rule
    if target == FROM_TIMESTAMP:
        return made.args[0], NUMBER, "datetime.fromtimestamp()"
    return None


def epoch_millis(target: str, value: Expr | None) -> Expr:
    """A datetime as the milliseconds since the epoch that $fromMillis
    takes: $millis() for now, $toMillis of a timestamp, or the seconds
    given, times 1000. value is the argument of the call, which now takes
    none of."""
    if value is None:
        return call("millis", [], of(NUMBER))
    if target == FROM_ISO:
        return call("toMillis", [value], of(NUMBER))
    return binary(value, "*", literal(1000), MULTIPLY, of(NUMBER))


def moved(moment: Expr, units: list[tuple[Expr, int]], written: Terms) -> Expr:
    """A moment moved by a span: each unit given a value that is only
    known when it runs, times the milliseconds in the unit, and then the
    units written in the source, as shifted writes them."""
    for value, millis in units:
        if abs(millis) != 1:
            value = binary(value, "*", unit(abs(millis)), MULTIPLY, of(NUMBER))
        moment = sum_of(moment, value) if millis > 0 else difference(moment, value)
    return shifted(moment, written)


def timestamp_text(
    target: str, shift: Span, millis: Expr, picture: Expr | None
) -> Expr:
    """A datetime as the text it is written as: $now() for the moment itself,
    $fromMillis of the milliseconds for any other. Both take the picture
    strftime() gives, and write the timestamp without one."""
    written = [picture] if picture is not None else []
    if shift == NO_SPAN and target == NOW:
        return call("now", written, of(STRING))
    return call("fromMillis", [millis, *written], of(STRING))


def seconds_of(millis: Expr) -> Expr:
    """Milliseconds as seconds."""
    return binary(millis, "/", literal(1000), MULTIPLY, of(NUMBER))


def written_seconds(span: Span) -> Expr | None:
    """The seconds of a span whose units are all written in the source, or
    None where one is only known when it runs."""
    terms, given = span
    if given:
        return None
    seconds, rest = divmod(sum(n * millis for n, millis in terms), 1000)
    # Past the whole numbers a double holds exactly, it holds no fraction.
    if rest == 0 or abs(seconds) > EXACT:
        return literal(seconds)
    return literal((seconds * 1000 + rest) / 1000)


def total_seconds_usage(node: ast.Call) -> CompileError:
    """The error for total_seconds() of what is no span."""
    return CompileError(
        "total_seconds() is written (dt - dt2).total_seconds() or "
        f"{TIMEDELTA_WRITTEN}.total_seconds()",
        node,
    )


def timestamp_usage(node: ast.Call) -> CompileError:
    """The error for timestamp() of what is no datetime."""
    return CompileError(
        "timestamp() is written datetime.fromisoformat(text).timestamp()", node
    )


def made_datetime(node: ast.expr, names: dict[str, str]) -> CompileError | None:
    """What is wrong with the call timestamp() is of: one that makes a datetime
    of other arguments than it takes."""
    if not isinstance(node, ast.Call):
        return None
    arity = arity_of(node, names)
    if arity is None or (len(node.args) == arity and not node.keywords):
        return None
    _, written, _ = STRINGIFIED[target_of(node.func, names)]
    return CompileError(f"write {written}", node)


def strftime_picture(node: ast.Call) -> str | CompileError:
    """The picture string for the format of a strftime() call."""
    if len(node.args) != 1 or node.keywords:
        return strftime_usage(node)
    template = constant_text(node.args[0])
    if template is None:
        return CompileError(
            "the format of strftime() is a literal string, as the picture "
            f"string it becomes is built here: {STRFTIME_WRITTEN}",
            node.args[0],
        )
    return picture(template, node.args[0])


def strftime_usage(node: ast.Call) -> CompileError:
    return CompileError(f"strftime() is written {STRFTIME_WRITTEN}", node)


def picture(template: str, node: ast.expr) -> str | CompileError:
    """The picture string that writes what a strftime format writes. The text
    between the directives is literal, where the picture syntax reads [ and ]
    as the ends of a component, so each is written twice."""
    written = []
    position = 0
    while position < len(template):
        character = template[position]
        if character != "%":
            written.append({"[": "[[", "]": "]]"}.get(character, character))
            position += 1
            continue
        directive = template[position + 1 : position + 2]
        position += 2
        if directive == "%":
            written.append("%")
        elif directive in DIRECTIVES:
            written.append(DIRECTIVES[directive])
        else:
            named = f"%{directive}" if directive else "the % at the end"
            return CompileError(
                f"strftime() takes {spoken(['%' + d for d in DIRECTIVES] + ['%%'])} "
                f"here, not {named}{UNPICTURED.get(directive, '')}; jsonata() "
                "reaches the picture strings $fromMillis takes",
                node,
            )
    return "".join(written)


def parenthesized(node: ast.expr) -> str:
    """An expression as it is written, in parentheses where a method called on
    it would otherwise read as a method of its last operand."""
    written = written_as(node)
    return written if isinstance(node, ast.Call) else f"({written})"


def joined(first: Span, second: Span, sign: int) -> Span:
    """Two spans added, or the second taken from the first."""
    written, units = second
    moved = tuple((node, sign * millis) for node, millis in units)
    counted = tuple((sign * n, millis) for n, millis in written)
    return first[0] + counted, first[1] + moved


def shifted(moment: Expr, terms: Terms) -> Expr:
    """A moment moved by units written in the source, each as its count times
    the milliseconds in one, or the milliseconds alone for a count of one, as
    a hand-writer shows the unit. Several are added up in parentheses before
    the moment is moved, once, as the milliseconds they add up to would move
    it; where a product or a partial sum is past what a double holds exactly,
    or the units add up to nothing, the sum goes in as one number. A span that
    runs backwards is subtracted rather than added as a negative number, so
    the expression reads as the time it names, and a span of nothing leaves
    the moment as it is."""
    terms = tuple((n, millis) for n, millis in terms if n)
    total = sum(n * millis for n, millis in terms)
    if not total:
        return moment
    if len(terms) > 1 and exactly_added(terms):
        # The moment moves once, by the sum, in either direction.
        return sum_of(moment, added_up(terms))
    if exactly_added(terms):
        value = counted(abs(terms[0][0]), terms[0][1])
    else:
        value = literal(abs(total))
    return sum_of(moment, value) if total > 0 else difference(moment, value)


def exactly_added(terms: Terms) -> bool:
    """Whether a double holds each product of a count and its unit exactly, and
    each sum of them from the first on."""
    products = [n * millis for n, millis in terms]
    sums = itertools.accumulate(products)
    return all(abs(number) <= EXACT for number in [*products, *sums])


def added_up(terms: Terms) -> Expr:
    """Several counts of units added up in parentheses."""
    pieces = [
        f"{'+' if n > 0 else '-'} {counted(abs(n), millis).code}" for n, millis in terms
    ]
    # The first has its sign right before it, and none where it is added.
    code = " ".join(pieces).removeprefix("+ ")
    code = code.replace("- ", "-", 1) if code.startswith("- ") else code
    return expression(f"({code})", type=of(NUMBER), defined=True, total=True)


def counted(count: int, millis: int) -> Expr:
    """A count of a unit of timedelta, as its milliseconds spelled out:
    4 * 24 * 60 * 60 * 1000 for four days, which whole numbers multiplied
    from the left keep exact."""
    spelled = UNIT_SPELLINGS.get(millis, str(millis))
    if millis == 1:
        code = str(count)
    else:
        code = spelled if count == 1 else f"{count} * {spelled}"
    precedence = MULTIPLY if "*" in code else ATOM
    return expression(
        code, type=of(NUMBER), precedence=precedence, defined=True, total=True
    )


def unit(millis: int) -> Expr:
    """The milliseconds in one unit of timedelta, which a value only known
    when it runs is multiplied by: worked out first, in parentheses, so the
    value is multiplied once, as by the number."""
    spelled = UNIT_SPELLINGS.get(millis, str(millis))
    if "*" not in spelled:
        return literal(millis)
    return expression(f"({spelled})", type=of(NUMBER), defined=True, total=True)


def written_unit(node: ast.expr) -> int | float | None:
    """The number a unit of timedelta is given, where it is written in the
    source, or None where it is any other value."""
    sign = 1
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node, sign = node.operand, -1
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        return sign * node.value
    return None


def spoken(names: list[str]) -> str:
    """Names as a sentence lists them: a, b and c."""
    before = ", ".join(names[:-1])
    return " and ".join([*([before] if before else []), *names[-1:]])


def no_arguments(node: ast.Call, usage: CompileError) -> CompileError | None:
    """usage where a method that takes no arguments is given any."""
    return usage if node.args or node.keywords else None


def moments_between(
    node: ast.expr, names: dict[str, str], defined: bool
) -> tuple[Moment, Moment] | CompileError | None:
    """The later and the earlier datetime of dt - dt2, or None for another
    expression."""
    sides = sides_of(node)
    if sides is None:
        return None
    later = datetime_moment(sides[0], names, defined)
    if later is None or isinstance(later, CompileError):
        return later
    earlier = datetime_moment(sides[1], names, defined)
    if earlier is None or isinstance(earlier, CompileError):
        return earlier
    return later, earlier


def sides_of(node: ast.expr) -> tuple[ast.expr, ast.expr] | None:
    """What a subtraction takes from what, or None for another expression."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
        return node.left, node.right
    return None


def seconds_between(later: Expr, earlier: Expr) -> Expr:
    """The seconds between two datetimes, each given as milliseconds."""
    return seconds_of(binary(later, "-", earlier, ADD, of(NUMBER)))


def is_seconds(node: ast.expr, names: dict[str, str]) -> bool:
    """Whether a datetime is written as the seconds since the epoch."""
    return isinstance(node, ast.Call) and qualified(node.func, names) == FROM_TIMESTAMP
