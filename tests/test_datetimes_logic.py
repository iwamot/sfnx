"""The JSONata of the datetimes and the timedeltas of Python: the milliseconds
$millis and $toMillis give, and the text of $now and $fromMillis, with the
pictures of the XPath specification for the directives of strftime."""

import pytest

from sfnx.datetimes_logic import (
    FROM_ISO,
    FROM_TIMESTAMP,
    NOW,
    added_up,
    arity_of,
    counted,
    datetime_argument,
    datetime_moment,
    datetime_value,
    epoch_millis,
    exactly_added,
    is_seconds,
    joined,
    made_datetime,
    moments_between,
    moved,
    no_arguments,
    parenthesized,
    picture,
    seconds_between,
    seconds_of,
    shifted,
    sides_of,
    spoken,
    strftime_picture,
    strftime_usage,
    takes_time,
    terms_of,
    timedelta_attribute,
    timedelta_span,
    timestamp_text,
    timestamp_usage,
    total_seconds_usage,
    unit,
    written_seconds,
    written_unit,
)
from sfnx.diagnostics_logic import CompileError
from sfnx.expressions_logic import ADD, MULTIPLY, Expr
from tests.tables import NUM, ONE, SUM, TEXT, M, N, S, called, js, node, text, told

IMPORTED = {
    "datetime": "datetime.datetime",
    "timedelta": "datetime.timedelta",
    "uuid": "uuid",
}
# The milliseconds in a unit.
WEEK = 604_800_000
DAY = 86_400_000
HOUR = 3_600_000
MINUTE = 60_000
SPAN = called("timedelta(x)")
HERE = node("x")
USAGE = CompileError("the usage")
THOUSAND = Expr("1000", 1000, type=NUM, defined=True, total=True)


@pytest.mark.parametrize(
    ("written", "defined", "expected"),
    [
        (node("datetime.now()"), False, ("datetime.now()", ((), ()))),
        (
            node("datetime.fromisoformat(s)"),
            False,
            ("datetime.fromisoformat(s)", ((), ())),
        ),
        (
            node("datetime.fromtimestamp(n) + timedelta(seconds=2)"),
            False,
            ("datetime.fromtimestamp(n)", (((2, 1000),), ())),
        ),
        # The two in the other order name the same moment.
        (
            node("timedelta(hours=1) + datetime.now()"),
            False,
            ("datetime.now()", (((1, HOUR),), ())),
        ),
        (
            node("datetime.now() - timedelta(minutes=n)"),
            False,
            ("datetime.now()", ((), (("n", -MINUTE),))),
        ),
        (
            node("datetime.now() - timedelta(days=1, hours=n) + timedelta(weeks=1)"),
            False,
            ("datetime.now()", (((-1, DAY), (1, WEEK)), (("n", -HOUR),))),
        ),
        (
            node("timedelta(days=1) + (timedelta(days=n) + datetime.now())"),
            False,
            ("datetime.now()", (((1, DAY),), (("n", DAY),))),
        ),
        (node("datetime.now() + timedelta()"), False, ("datetime.now()", ((), ()))),
        # Another value than a datetime.
        (node("n"), False, None),
        (node("s + a"), False, None),
        (node("timedelta(days=1)"), False, None),
        (node("datetime.now"), False, None),
        (node("datetime(2026, 1, 1)"), False, None),
        (node("datetime.now(1)"), False, None),
        (node("datetime.fromtimestamp()"), False, None),
        (node("datetime.fromisoformat(date_string=s)"), False, None),
        (node("datetime.now() + n"), False, None),
        (node("datetime.now() * 2"), False, None),
        # Python takes no datetime from a timedelta.
        (node("timedelta(days=1) - datetime.now()"), False, None),
    ],
)
def test_datetime_moment(written, defined, expected):
    assert told(datetime_moment(written, IMPORTED, defined)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("datetime.now() + timedelta(1)"),
            "<string>:1:18: timedelta takes its units by name here: timedelta(hours=1)",
        ),
        (
            node("timedelta(1) + datetime.now()"),
            "<string>:1:1: timedelta takes its units by name here: timedelta(hours=1)",
        ),
        (
            node("datetime.now() + timedelta(1) + timedelta(days=1)"),
            "<string>:1:18: timedelta takes its units by name here: timedelta(hours=1)",
        ),
        (
            node("timedelta(days=1) + (datetime.now() + timedelta(1))"),
            "<string>:1:39: timedelta takes its units by name here: timedelta(hours=1)",
        ),
    ],
)
def test_datetime_moment_of_a_span_that_is_none(written, expected):
    assert str(datetime_moment(written, IMPORTED, False)) == expected


@pytest.mark.parametrize(
    ("written", "names", "expected"),
    [
        (node("datetime.now()"), IMPORTED, 0),
        (node("datetime.fromisoformat()"), IMPORTED, 1),
        (node("datetime.fromtimestamp(a, b, k=c)"), IMPORTED, 1),
        (node("datetime.now()"), {}, None),
        (node("datetime.datetime.now()"), {"datetime": "datetime"}, 0),
        (node("datetime(2026, 1, 1)"), IMPORTED, None),
        (node("datetime.utcnow()"), IMPORTED, None),
        (node("uuid.uuid4()"), IMPORTED, None),
        (node("f(1)"), IMPORTED, None),
    ],
)
def test_arity_of(written, names, expected):
    assert arity_of(written, names) == expected


@pytest.mark.parametrize(
    ("written", "names", "defined", "expected"),
    [
        (node("timedelta()"), IMPORTED, False, ((), ())),
        (
            node(
                "timedelta(weeks=1, days=2, hours=-3, minutes=4, seconds=5, milliseconds=6)"
            ),
            IMPORTED,
            False,
            (
                (
                    (1, WEEK),
                    (2, DAY),
                    (-3, HOUR),
                    (4, MINUTE),
                    (5, 1000),
                    (6, 1),
                ),
                (),
            ),
        ),
        # A unit that is known when it runs is multiplied there.
        (
            node("timedelta(hours=n, days=2, weeks=i + 1)"),
            IMPORTED,
            False,
            (((2, DAY),), (("n", HOUR), ("i + 1", WEEK))),
        ),
        (node("n"), IMPORTED, False, None),
        (node("f(days=1)"), IMPORTED, False, None),
        (node("datetime.now()"), IMPORTED, False, None),
        # A function of the module.
        (node("timedelta(days=1)"), {}, True, None),
        (node("timedelta(days=1)"), {"timedelta": "mine.timedelta"}, False, None),
    ],
)
def test_timedelta_span(written, names, defined, expected):
    assert told(timedelta_span(written, names, defined)) == expected


@pytest.mark.parametrize(
    ("written", "names", "expected"),
    [
        (
            node("timedelta(days=1)"),
            {},
            (
                "<string>:1:1: timedelta is not imported; write from datetime import"
                " timedelta"
            ),
        ),
        (
            node("timedelta(1)"),
            IMPORTED,
            "<string>:1:1: timedelta takes its units by name here: timedelta(hours=1)",
        ),
        (
            node("timedelta(microseconds=1)"),
            IMPORTED,
            (
                "<string>:1:24: Step Functions keeps time to the millisecond, so"
                " timedelta takes no microseconds here"
            ),
        ),
        (
            node("timedelta(years=1)"),
            IMPORTED,
            (
                "<string>:1:17: timedelta takes weeks, days, hours, minutes, seconds and"
                " milliseconds here: timedelta(hours=1)"
            ),
        ),
        (
            node("timedelta(**d)"),
            IMPORTED,
            (
                "<string>:1:1: timedelta takes weeks, days, hours, minutes, seconds and"
                " milliseconds here: timedelta(hours=1)"
            ),
        ),
        (
            node("timedelta(days=1000000000)"),
            IMPORTED,
            "<string>:1:1: timedelta(days=1000000000) is longer than a timedelta holds",
        ),
    ],
)
def test_timedelta_span_of_what_is_none(written, names, expected):
    assert str(timedelta_span(written, names, False)) == expected


# A timedelta holds up to 999999999 days, to the microsecond.
@pytest.mark.parametrize(
    ("units", "expected"),
    [
        ({}, ()),
        ({"hours": 1}, ((1, HOUR),)),
        ({"days": 1, "hours": -2}, ((1, DAY), (-2, HOUR))),
        ({"hours": 0, "days": 2}, ((2, DAY),)),
        # With a fraction, they are added up here.
        ({"hours": 1.5}, ((1, 5_400_000),)),
        ({"hours": -1.5, "minutes": 1}, ((-1, 5_340_000),)),
        ({"seconds": 0.001}, ((1, 1),)),
        ({"hours": 0.5, "minutes": -30}, ()),
        ({"days": 1.0}, ((1, DAY),)),
        # So they are where one is past the whole numbers a double holds.
        ({"days": 999_999_999}, ((1, 86_399_999_913_600_000),)),
        (
            {"milliseconds": 2**53 + 1, "seconds": -1},
            ((1, 9_007_199_254_739_993),),
        ),
    ],
)
def test_terms_of(units, expected):
    assert terms_of(SPAN, units) == expected


@pytest.mark.parametrize(
    ("units", "expected"),
    [
        (
            {"milliseconds": 0.5},
            (
                "<string>:1:1: Step Functions keeps time to the millisecond, and"
                " timedelta(x) is a fraction of one"
            ),
        ),
        (
            {"days": 10**9},
            "<string>:1:1: timedelta(x) is longer than a timedelta holds",
        ),
        (
            {"days": float("inf")},
            "<string>:1:1: timedelta(x) is longer than a timedelta holds",
        ),
        (
            {"days": float("nan")},
            "<string>:1:1: timedelta(x) is longer than a timedelta holds",
        ),
    ],
)
def test_terms_of_what_no_moment_moves_by(units, expected):
    assert str(terms_of(SPAN, units)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("timedelta(days=1)"), True),
        (node("timedelta(1)"), True),
        (node("datetime.now() - datetime.fromisoformat(s)"), True),
        (node("datetime.now()"), False),
        (node("datetime.now() - timedelta(days=1)"), False),
        (node("n - i"), False),
        (node("n"), False),
    ],
)
def test_takes_time(written, expected):
    assert takes_time(written, IMPORTED, False) is expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("datetime.now() - (datetime.now() + timedelta(1))"),
            "<string>:1:36: timedelta takes its units by name here: timedelta(hours=1)",
        )
    ],
)
def test_takes_time_of_a_span_that_is_none(written, expected):
    assert str(takes_time(written, IMPORTED, False)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("timedelta(days=1).days"),
            (
                "<string>:1:1: a timedelta is seconds through total_seconds() here:"
                " timedelta(days=1).total_seconds()"
            ),
        ),
        (
            node("(a - b).seconds"),
            (
                "<string>:1:1: a timedelta is seconds through total_seconds() here:"
                " (a - b).total_seconds()"
            ),
        ),
    ],
)
def test_timedelta_attribute(written, expected):
    assert str(timedelta_attribute(written)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("datetime.now() - timedelta(days=1)"),
            (
                "<string>:1:1: datetime.now() - timedelta(days=1) is a datetime object,"
                " not JSON; write str(dt), dt.timestamp() or wait(until=dt)"
            ),
        )
    ],
)
def test_datetime_value(written, expected):
    assert str(datetime_value(written)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("datetime.now()"), None),
        (
            node("datetime.fromisoformat(s)"),
            ("s", "string", "datetime.fromisoformat() reads a timestamp string"),
        ),
        (
            node("datetime.fromtimestamp(n + 1)"),
            ("n + 1", "number", "datetime.fromtimestamp()"),
        ),
        (node("f(n)"), None),
    ],
)
def test_datetime_argument(written, expected):
    assert told(datetime_argument(written, IMPORTED)) == expected


@pytest.mark.parametrize(
    ("target", "value", "expected"),
    [
        (NOW, None, js("$millis()", type=NUM, defined=True, total=True)),
        (FROM_ISO, S, js("$toMillis($s)", "s", type=NUM, defined=True)),
        (FROM_TIMESTAMP, N, js("$n * 1000", "n", MULTIPLY, NUM, defined=True)),
        (
            FROM_TIMESTAMP,
            SUM,
            js("($n + $m) * 1000", "n m", MULTIPLY, NUM, defined=True),
        ),
        (FROM_TIMESTAMP, ONE, THOUSAND),
    ],
)
def test_epoch_millis(target, value, expected):
    assert epoch_millis(target, value) == expected


@pytest.mark.parametrize(
    ("units", "written", "expected"),
    [
        ([], (), M),
        (
            [(N, MINUTE)],
            (),
            js("$m + $n * (60 * 1000)", "m n", ADD, NUM, defined=True),
        ),
        ([(N, -1000)], (), js("$m - $n * 1000", "m n", ADD, NUM, defined=True)),
        ([(N, 1)], (), js("$m + $n", "m n", ADD, NUM, defined=True)),
        ([(SUM, -1)], (), js("$m - ($n + $m)", "m n", ADD, NUM, defined=True)),
        # The units that are read come before those written.
        (
            [(N, 1), (SUM, -DAY)],
            ((2, 1000),),
            js(
                "$m + $n - ($n + $m) * (24 * 60 * 60 * 1000) + 2 * 1000",
                "m n",
                ADD,
                NUM,
                defined=True,
            ),
        ),
    ],
)
def test_moved(units, written, expected):
    assert moved(M, units, written) == expected


@pytest.mark.parametrize(
    ("target", "shift", "picture", "expected"),
    [
        (NOW, ((), ()), None, js("$now()", type=TEXT, defined=True, total=True)),
        (
            NOW,
            ((), ()),
            text("[Y0001]", "'[Y0001]'"),
            js("$now('[Y0001]')", type=TEXT),
        ),
        # $now is moved as the milliseconds it is.
        (NOW, (((1, 1000),), ()), None, js("$fromMillis($m)", "m", type=TEXT)),
        (NOW, ((), ((node("n"), 1),)), None, js("$fromMillis($m)", "m", type=TEXT)),
        (FROM_ISO, ((), ()), None, js("$fromMillis($m)", "m", type=TEXT)),
        (
            FROM_TIMESTAMP,
            ((), ()),
            text("[Y0001]", "'[Y0001]'"),
            js("$fromMillis($m, '[Y0001]')", "m", type=TEXT),
        ),
    ],
)
def test_timestamp_text(target, shift, picture, expected):
    assert timestamp_text(target, shift, M, picture) == expected


@pytest.mark.parametrize(
    ("millis", "expected"),
    [
        (M, js("$m / 1000", "m", MULTIPLY, NUM, defined=True)),
        (SUM, js("($n + $m) / 1000", "n m", MULTIPLY, NUM, defined=True)),
    ],
)
def test_seconds_of(millis, expected):
    assert seconds_of(millis) == expected


@pytest.mark.parametrize(
    ("span", "expected"),
    [
        (((), ()), Expr("0", 0, type=NUM, defined=True, total=True)),
        ((((90, MINUTE),), ()), Expr("5400", 5400, type=NUM, defined=True, total=True)),
        ((((1, 1),), ()), Expr("0.001", 0.001, type=NUM, defined=True, total=True)),
        (
            (((-1, 1000), (-500, 1)), ()),
            Expr("-1.5", -1.5, frozenset(), 70, NUM, defined=True, total=True),
        ),
        # A double holds no fraction of a number so large.
        (
            (((2**60, 1000), (1, 1)), ()),
            Expr("1152921504606846976", 2**60, type=NUM, defined=True, total=True),
        ),
        (((), ((node("n"), 1000),)), None),
        ((((1, 1),), ((node("n"), 1),)), None),
    ],
)
def test_written_seconds(span, expected):
    assert written_seconds(span) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("x.total_seconds()"),
            (
                "<string>:1:1: total_seconds() is written (dt - dt2).total_seconds() or"
                " timedelta(hours=1).total_seconds()"
            ),
        )
    ],
)
def test_total_seconds_usage(written, expected):
    assert str(total_seconds_usage(written)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("x.timestamp()"),
            (
                "<string>:1:1: timestamp() is written"
                " datetime.fromisoformat(text).timestamp()"
            ),
        )
    ],
)
def test_timestamp_usage(written, expected):
    assert str(timestamp_usage(written)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("datetime.now()"), "None"),
        (node("datetime.fromisoformat(s)"), "None"),
        (node("f()"), "None"),
        (node("s"), "None"),
        (node("uuid.uuid4(1)"), "None"),
        (node("datetime.now(1)"), "<string>:1:1: write datetime.now()"),
        (node("datetime.now(tz=UTC)"), "<string>:1:1: write datetime.now()"),
        (
            node("datetime.fromisoformat()"),
            "<string>:1:1: write datetime.fromisoformat(text)",
        ),
        (
            node("datetime.fromtimestamp(n, UTC)"),
            "<string>:1:1: write datetime.fromtimestamp(seconds)",
        ),
        (
            node("datetime.fromtimestamp(timestamp=n)"),
            "<string>:1:1: write datetime.fromtimestamp(seconds)",
        ),
    ],
)
def test_made_datetime(written, expected):
    assert str(made_datetime(written, IMPORTED)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [(node("x.strftime('%Y-%m')"), "[Y0001]-[M01]"), (node("x.strftime('')"), "")],
)
def test_strftime_picture(written, expected):
    assert strftime_picture(written) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("x.strftime()"),
            '<string>:1:1: strftime() is written datetime.now().strftime("%Y-%m-%d")',
        ),
        (
            node("x.strftime('%Y', '%m')"),
            '<string>:1:1: strftime() is written datetime.now().strftime("%Y-%m-%d")',
        ),
        (
            node("x.strftime('%Y', format='%Y')"),
            '<string>:1:1: strftime() is written datetime.now().strftime("%Y-%m-%d")',
        ),
        (
            node("x.strftime(s)"),
            (
                "<string>:1:12: the format of strftime() is a literal string, as the"
                " picture string it becomes is built here:"
                ' datetime.now().strftime("%Y-%m-%d")'
            ),
        ),
        (
            node("x.strftime(1)"),
            (
                "<string>:1:12: the format of strftime() is a literal string, as the"
                " picture string it becomes is built here:"
                ' datetime.now().strftime("%Y-%m-%d")'
            ),
        ),
        (
            node("x.strftime('%B')"),
            (
                "<string>:1:12: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not %B; jsonata() reaches the picture strings $fromMillis takes"
            ),
        ),
    ],
)
def test_strftime_picture_of_what_is_no_format(written, expected):
    assert str(strftime_picture(written)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("x.strftime()"),
            '<string>:1:1: strftime() is written datetime.now().strftime("%Y-%m-%d")',
        )
    ],
)
def test_strftime_usage(written, expected):
    assert str(strftime_usage(written)) == expected


# Python fills all of these with zeros, the day of a year to three digits and,
# from 3.14 on, a year to four.
@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("", ""),
        ("%Y", "[Y0001]"),
        ("%y", "[Y01]"),
        ("%m", "[M01]"),
        ("%d", "[D01]"),
        ("%H", "[H01]"),
        ("%M", "[m01]"),
        ("%S", "[s01]"),
        ("%j", "[d001]"),
        ("%%", "%"),
        ("%%Y", "%Y"),
        ("%%%Y", "%[Y0001]"),
        ("%Y-%m-%dT%H:%M:%SZ", "[Y0001]-[M01]-[D01]T[H01]:[m01]:[s01]Z"),
        # [ and ] are around a component of a picture, and written twice are
        # themselves.
        ("[Y] at", "[[Y]] at"),
        ("日 'a' \\\n{", "日 'a' \\\n{"),
    ],
)
def test_picture(template, expected):
    assert picture(template, HERE) == expected


# Directives that have no picture here, and what is no directive.
@pytest.mark.parametrize(
    ("template", "expected"),
    [
        (
            "%Y %U",
            (
                "<string>:1:1: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not %U; jsonata() reaches the picture strings $fromMillis takes"
            ),
        ),
        (
            "%f",
            (
                "<string>:1:1: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not %f, which is microseconds where Step Functions keeps time to"
                " the millisecond; jsonata() reaches the picture strings $fromMillis takes"
            ),
        ),
        (
            "%z",
            (
                "<string>:1:1: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not %z, whose offset is empty in Python for a datetime with no"
                " time zone; jsonata() reaches the picture strings $fromMillis takes"
            ),
        ),
        (
            "%Z",
            (
                "<string>:1:1: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not %Z, whose name is empty in Python for a datetime with no"
                " time zone; jsonata() reaches the picture strings $fromMillis takes"
            ),
        ),
        (
            "%:z",
            (
                "<string>:1:1: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not %:; jsonata() reaches the picture strings $fromMillis takes"
            ),
        ),
        (
            "%-d",
            (
                "<string>:1:1: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not %-; jsonata() reaches the picture strings $fromMillis takes"
            ),
        ),
        (
            "%Y%",
            (
                "<string>:1:1: strftime() takes %Y, %y, %m, %d, %H, %M, %S, %j and %%"
                " here, not the % at the end; jsonata() reaches the picture strings"
                " $fromMillis takes"
            ),
        ),
    ],
)
def test_picture_of_a_directive_that_has_none(template, expected):
    assert str(picture(template, HERE)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("f(x)"), "f(x)"),
        (node("a + b"), "(a + b)"),
        (node("a - b if c else d"), "(a - b if c else d)"),
        (node("x"), "(x)"),
    ],
)
def test_parenthesized(written, expected):
    assert parenthesized(written) == expected


@pytest.mark.parametrize(
    ("first", "second", "sign", "expected"),
    [
        (((), ()), ((), ()), 1, ((), ())),
        (
            (((2, 1000),), (("n", 1),)),
            (((1, 1), (-3, DAY)), (("i", HOUR), ("n", -1))),
            1,
            (((2, 1000), (1, 1), (-3, DAY)), (("n", 1), ("i", HOUR), ("n", -1))),
        ),
        (
            (((2, 1000),), (("n", 1),)),
            (((1, 1), (-3, DAY)), (("i", HOUR), ("n", -1))),
            -1,
            (((2, 1000), (-1, 1), (3, DAY)), (("n", 1), ("i", -HOUR), ("n", 1))),
        ),
    ],
)
def test_joined(first, second, sign, expected):
    assert joined(first, second, sign) == expected


@pytest.mark.parametrize(
    ("terms", "expected"),
    [
        ((), M),
        (((0, DAY),), M),
        # They add up to nothing.
        (((1, 1000), (-1000, 1)), M),
        (
            ((1, HOUR),),
            js("$m + 60 * 60 * 1000", "m", ADD, NUM, defined=True),
        ),
        (((-4, DAY),), js("$m - 4 * 24 * 60 * 60 * 1000", "m", ADD, NUM, defined=True)),
        (((5, 1),), js("$m + 5", "m", ADD, NUM, defined=True)),
        (
            ((9, HOUR), (-1, DAY)),
            js(
                "$m + (9 * 60 * 60 * 1000 - 24 * 60 * 60 * 1000)",
                "m",
                ADD,
                NUM,
                defined=True,
            ),
        ),
        (
            ((-1, 1000), (0, DAY), (2, 1)),
            js("$m + (-1000 + 2)", "m", ADD, NUM, defined=True),
        ),
        # Past the whole numbers a double holds, the sum is one number.
        (
            ((2**53 + 1, 1),),
            js("$m + 9007199254740993", "m", ADD, NUM, defined=True),
        ),
        (
            ((-(2**53), 1), (-2, 1)),
            js("$m - 9007199254740994", "m", ADD, NUM, defined=True),
        ),
        (
            ((2**53, 1), (2, 1), (-4, 1)),
            js("$m + 9007199254740990", "m", ADD, NUM, defined=True),
        ),
    ],
)
def test_shifted(terms, expected):
    assert shifted(M, terms) == expected


@pytest.mark.parametrize(
    ("count", "millis", "expected"),
    [
        (
            1,
            WEEK,
            js("7 * 24 * 60 * 60 * 1000", "", MULTIPLY, NUM, defined=True, total=True),
        ),
        (
            2,
            DAY,
            js("2 * 24 * 60 * 60 * 1000", "", MULTIPLY, NUM, defined=True, total=True),
        ),
        (
            3,
            HOUR,
            js("3 * 60 * 60 * 1000", "", MULTIPLY, NUM, defined=True, total=True),
        ),
        (90, MINUTE, js("90 * 60 * 1000", "", MULTIPLY, NUM, defined=True, total=True)),
        (1, 1000, js("1000", type=NUM, defined=True, total=True)),
        (5, 1, js("5", type=NUM, defined=True, total=True)),
        # What fractions of units add up to.
        (1, 5400, js("5400", type=NUM, defined=True, total=True)),
        (2, 7, js("2 * 7", "", MULTIPLY, NUM, defined=True, total=True)),
    ],
)
def test_counted(count, millis, expected):
    assert counted(count, millis) == expected


@pytest.mark.parametrize(
    ("millis", "expected"),
    [
        (DAY, js("(24 * 60 * 60 * 1000)", type=NUM, defined=True, total=True)),
        (MINUTE, js("(60 * 1000)", type=NUM, defined=True, total=True)),
        (1000, THOUSAND),
        (7, Expr("7", 7, type=NUM, defined=True, total=True)),
    ],
)
def test_unit(millis, expected):
    assert unit(millis) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("0"), 0),
        (node("3"), 3),
        (node("-3"), -3),
        (node("2.5"), 2.5),
        (node("-2.5"), -2.5),
        (node("x"), None),
        (node("-x"), None),
        (node("True"), None),
        (node("'1'"), None),
        (node("None"), None),
        (node("+1"), None),
        (node("--1"), None),
        (node("1 + 1"), None),
    ],
)
def test_written_unit(written, expected):
    assert written_unit(written) == expected


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        ([], ""),
        (["a"], "a"),
        (["a", "b"], "a and b"),
        (["a", "b", "c"], "a, b and c"),
    ],
)
def test_spoken(names, expected):
    assert spoken(names) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("x.m()"), "None"),
        (node("x.m(1)"), "<string>:1:1: the usage"),
        (node("x.m(*a)"), "<string>:1:1: the usage"),
        (node("x.m(k=1)"), "<string>:1:1: the usage"),
        (node("x.m(**k)"), "<string>:1:1: the usage"),
    ],
)
def test_no_arguments(written, expected):
    assert str(no_arguments(written, USAGE)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("datetime.now() - (datetime.fromisoformat(s) - timedelta(days=1))"),
            (
                ("datetime.now()", ((), ())),
                ("datetime.fromisoformat(s)", (((-1, DAY),), ())),
            ),
        ),
        (node("datetime.now() + datetime.now()"), None),
        (node("datetime.now() - n"), None),
        (node("n - datetime.now()"), None),
        (node("datetime.now() - timedelta(days=1)"), None),
        (node("n"), None),
    ],
)
def test_moments_between(written, expected):
    assert told(moments_between(written, IMPORTED, False)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (
            node("(datetime.now() + timedelta(1)) - datetime.now()"),
            "<string>:1:19: timedelta takes its units by name here: timedelta(hours=1)",
        ),
        (
            node("datetime.now() - (datetime.now() + timedelta(1))"),
            "<string>:1:36: timedelta takes its units by name here: timedelta(hours=1)",
        ),
    ],
)
def test_moments_between_of_a_span_that_is_none(written, expected):
    assert str(moments_between(written, IMPORTED, False)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("a - b"), ("a", "b")),
        # The last operator is the one that takes from what is before it.
        (node("a - b - c"), ("a - b", "c")),
        (node("a - (b - c)"), ("a", "b - c")),
        (node("a + b"), None),
        (node("-a"), None),
        (node("f(a - b)"), None),
        (node("a"), None),
    ],
)
def test_sides_of(written, expected):
    assert told(sides_of(written)) == expected


@pytest.mark.parametrize(
    ("later", "earlier", "expected"),
    [
        (N, M, js("($n - $m) / 1000", "n m", MULTIPLY, NUM, defined=True)),
        (
            SUM,
            SUM,
            js("($n + $m - ($n + $m)) / 1000", "n m", MULTIPLY, NUM, defined=True),
        ),
    ],
)
def test_seconds_between(later, earlier, expected):
    assert seconds_between(later, earlier) == expected


@pytest.mark.parametrize(
    ("written", "names", "expected"),
    [
        (node("datetime.fromtimestamp(n)"), IMPORTED, True),
        (node("datetime.fromtimestamp(n)"), {}, False),
        (node("datetime.now()"), IMPORTED, False),
        (node("datetime.fromtimestamp(n) + timedelta(days=1)"), IMPORTED, False),
        (node("n"), IMPORTED, False),
    ],
)
def test_is_seconds(written, names, expected):
    assert is_seconds(written, names) is expected


@pytest.mark.parametrize(
    ("terms", "expected"),
    [
        ((), True),
        (((2**53, 1),), True),
        (((2**53 + 1, 1),), False),
        (((-(2**53) - 1, 1),), False),
        (((2**53, 1), (2, 1), (-4, 1)), False),
        (((2**53, 1), (-4, 1), (2, 1)), True),
        (((104249991, DAY), (1, DAY)), False),
    ],
)
def test_exactly_added(terms, expected):
    assert exactly_added(terms) is expected


@pytest.mark.parametrize(
    ("terms", "expected"),
    [
        (((1, HOUR), (2, 1)), "(60 * 60 * 1000 + 2)"),
        (((-1, 1000), (2, 1)), "(-1000 + 2)"),
        (((1, 1000), (-2, 1), (-3, 1)), "(1000 - 2 - 3)"),
    ],
)
def test_added_up(terms, expected):
    assert added_up(terms) == js(expected, type=NUM, defined=True, total=True)
