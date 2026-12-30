"""The Wait a call of wait() makes."""

import ast
import calendar
import re
from typing import Literal

from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import Expr, written_scalar
from sfnx.jsontypes_logic import NUMBER, STRING, article

MAX_WAIT = 99_999_999


# RFC 3339 with an uppercase T and Z, up to nine digits of a fraction and no leap
# second, as Wait requires (TestState; measured).
TIMESTAMP = re.compile(
    r"([0-9]{4})-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
    r"T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]{1,9})?Z"
)


def is_timestamp(text: str) -> bool:
    """Whether a text is such a timestamp, on a day its month has."""
    found = TIMESTAMP.fullmatch(text)
    if found is None:
        return False
    year, month, day = (int(found[group]) for group in (1, 2, 3))
    return day <= calendar.monthrange(year, month)[1]


def waiting(
    node: ast.Call,
) -> tuple[Literal["Seconds", "Timestamp"], ast.expr] | CompileError:
    """The field of a Wait that a call of wait() sets, and what is written for
    it."""
    if len(node.args) == 1 and not node.keywords:
        return "Seconds", node.args[0]
    if not node.args and [k.arg for k in node.keywords] == ["until"]:
        return "Timestamp", node.keywords[0].value
    return CompileError(
        'wait takes seconds or until=: wait(10) or wait(until=input["resumeAt"])',
        node,
    )


def wait_for(field: str, value: Expr) -> dict[str, object]:
    """The Wait with a value in one of its fields."""
    return {"Type": "Wait", field: value}


def seconds_problem(value: Expr, node: ast.expr) -> CompileError | None:
    """What is wrong with the seconds of a Wait, which are a whole number it
    takes, or an expression that may give a number."""
    seconds = value.template
    if isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
        if not (isinstance(seconds, int) and 0 <= seconds <= MAX_WAIT):
            return CompileError(
                f"Wait takes whole seconds from 0 to {MAX_WAIT:,}: wait(10)", node
            )
    elif value.type is not None and value.type.kinds != {NUMBER}:
        return CompileError(
            f"{written_as(node)} is {article(value.type.describe())}; "
            "wait takes seconds, or a timestamp as until=",
            node,
        )
    return None


def timestamp_problem(value: Expr, node: ast.expr) -> CompileError | None:
    """What is wrong with the timestamp of a Wait, which is one it takes where
    the source writes it out, or an expression that may give a string."""
    text = node.value if isinstance(node, ast.Constant) else written_scalar(value)
    if isinstance(text, str):
        # The deployment fills in the text of a placeholder.
        if "${" not in text and not is_timestamp(text):
            return CompileError(
                "Wait timestamps are dates and times that exist, in UTC with T and Z: "
                'wait(until="2026-09-13T01:59:00Z")',
                node,
            )
    elif value.type is not None and value.type.kinds != {STRING}:
        return CompileError(
            f"{written_as(node)} is {article(value.type.describe())}; "
            "until takes a timestamp string",
            node,
        )
    return None
