import pytest

from sfnx.expressions_logic import Expr
from sfnx.jsontypes_logic import NUMBER, of
from sfnx.waits_logic import (
    is_timestamp,
    seconds_problem,
    timestamp_problem,
    wait_for,
    waiting,
)
from tests.tables import (
    HALF,
    MINUS,
    ONE,
    YES,
    D,
    N,
    S,
    T,
    X,
    called,
    js,
    node,
    text,
    told,
)

SHAPE = (
    "<string>:1:1: wait takes seconds or until=: wait(10) or "
    'wait(until=input["resumeAt"])'
)
WHOLE = "<string>:1:1: Wait takes whole seconds from 0 to 99,999,999: wait(10)"
STAMP = (
    "<string>:1:1: Wait timestamps are dates and times that exist, in UTC with T and Z: "
    'wait(until="2026-09-13T01:59:00Z")'
)


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("wait(10)"), ("Seconds", "10")),
        (called("wait(n + 1)"), ("Seconds", "n + 1")),
        (called("wait(until=at)"), ("Timestamp", "at")),
    ],
)
def test_waiting(call, expected):
    assert told(waiting(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("wait()"), SHAPE),
        (called("wait(1, 2)"), SHAPE),
        (called("wait(1, until=at)"), SHAPE),
        (called("wait(seconds=1)"), SHAPE),
        (called("wait(until=at, until2=at)"), SHAPE),
        (called("wait(**given)"), SHAPE),
    ],
)
def test_waiting_refused(call, expected):
    assert str(waiting(call)) == expected


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("Seconds", N, {"Type": "Wait", "Seconds": N}),
        ("Timestamp", S, {"Type": "Wait", "Timestamp": S}),
    ],
)
def test_wait_for(field, value, expected):
    assert wait_for(field, value) == expected


@pytest.mark.parametrize(
    ("value", "written", "expected"),
    [
        (ONE, node("1"), "None"),
        (Expr("0", 0, type=of(NUMBER)), node("0"), "None"),
        # A Wait takes at most 99,999,999 seconds.
        (Expr("99999999", 99_999_999), node("99999999"), "None"),
        (Expr("100000000", 100_000_000), node("100000000"), WHOLE),
        (MINUS, node("-1"), WHOLE),
        (HALF, node("2.5"), WHOLE),
        (Expr("10.0", 10.0), node("10.0"), WHOLE),
        # An expression is taken unless it is known to be no number.
        (N, node("n"), "None"),
        (X, node("x"), "None"),
        (
            S,
            node("s"),
            "<string>:1:1: s is a string; wait takes seconds, or a timestamp as until=",
        ),
        (
            T,
            node("t"),
            (
                "<string>:1:1: t is a boolean; wait takes seconds, or a timestamp as "
                "until="
            ),
        ),
        # Python counts True as 1; Step Functions does not.
        (
            YES,
            node("True"),
            (
                "<string>:1:1: True is a boolean; wait takes seconds, or a timestamp as "
                "until="
            ),
        ),
        (
            text("${Delay}", "'${Delay}'"),
            node("'${Delay}'"),
            (
                "<string>:1:1: '${Delay}' is a string; wait takes seconds, or a "
                "timestamp as until="
            ),
        ),
    ],
)
def test_seconds_problem(value, written, expected):
    assert str(seconds_problem(value, written)) == expected


@pytest.mark.parametrize(
    ("value", "written", "expected"),
    [
        (X, node("'2026-09-13T01:59:00Z'"), "None"),
        (X, node("'2026-09-13T01:59:00.123Z'"), "None"),
        # RFC 3339 allows these, and Step Functions does not.
        (X, node("'2026-09-13t01:59:00z'"), STAMP),
        (X, node("'2026-09-13T01:59:00+09:00'"), STAMP),
        (X, node("'2026-09-13 01:59:00Z'"), STAMP),
        # No date and time of RFC 3339.
        (X, node("'2026-09-13'"), STAMP),
        (X, node("'2026-09-13T01:59Z'"), STAMP),
        (X, node("'2026-09-13T01:59:00Z '"), STAMP),
        (X, node("''"), STAMP),
        (X, node("'2026-02-30T01:59:00Z'"), STAMP),
        # The deployment fills in a placeholder.
        (X, node("'${ResumeAt}'"), "None"),
        # The text of a name the source gives once.
        (text("tomorrow", "'tomorrow'"), node("WHEN"), STAMP),
        (text("2026-09-13T01:59:00Z", "'2026-09-13T01:59:00Z'"), node("WHEN"), "None"),
        (S, node("s"), "None"),
        (X, node("x"), "None"),
        (
            js("$n + 1", "n", type=of(NUMBER)),
            node("n + 1"),
            "<string>:1:1: n + 1 is a number; until takes a timestamp string",
        ),
        (
            ONE,
            node("1"),
            "<string>:1:1: 1 is a number; until takes a timestamp string",
        ),
        (
            D,
            node("d"),
            "<string>:1:1: d is an object; until takes a timestamp string",
        ),
    ],
)
def test_timestamp_problem(value, written, expected):
    assert str(timestamp_problem(value, written)) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("2026-09-13T01:59:00Z", True),
        ("2026-09-13T01:59:00.123456789Z", True),
        ("2028-02-29T00:00:00Z", True),
        ("2026-12-31T23:59:59Z", True),
        ("0000-01-01T00:00:00Z", True),
        # A leap second, which RFC 3339 allows and Step Functions does not.
        ("2016-12-31T23:59:60Z", False),
        ("2026-09-13T01:59:00.1234567890Z", False),
        ("2026-02-29T00:00:00Z", False),
        ("2026-04-31T00:00:00Z", False),
        ("2026-13-01T00:00:00Z", False),
        ("2026-00-01T00:00:00Z", False),
        ("2026-01-00T00:00:00Z", False),
        ("2026-01-01T24:00:00Z", False),
        ("2026-01-01T00:60:00Z", False),
        ("2026-01-01T00:00:61Z", False),
        ("2026-01-01T00:00:00.Z", False),
        ("2026-01-01T00:00:00Z\n", False),
        ("２０２６-01-01T00:00:00Z", False),
        ("", False),
    ],
)
def test_is_timestamp(written, expected):
    assert is_timestamp(written) is expected
