"""The spans of the source and the location line --source-locations writes."""

import ast
import itertools
import json
from pathlib import Path

import pytest

from sfnx.locations import PREFIX, Locations, Origin
from tests.corpus import CASES

ROOT = Path(__file__).parent.parent
EXAMPLES = sorted((ROOT / "examples").glob("*.py"))

SOURCE = '''\
from sfnx import inline_map, parallel, state_machine, task

LAMBDA = "arn:aws:states:::lambda:invoke"


class Declined(Exception):
    pass


@state_machine
def pay(input):
    """Charge each order."""
    # 合計と件数 🧾
    total = 0
    count = 0
    note = "注文 🧾"
    orders: list = input["orders"]
    for order in orders:
        if order["amount"] > 100:
            total = total + order["amount"]
        elif order["amount"] < 0:
            break
        count = count + 1
    while total > 1000:
        total = total - 1000
    try:
        receipt = task(LAMBDA, {"FunctionName": "charge", "Payload": total})
    except Declined:
        raise Declined("declined")

    def email():
        return {"to": input["email"], "note": note}

    def audit():
        task(LAMBDA, {"FunctionName": "audit"})

    sent, _ = parallel(email, audit)
    return {"total": total, "count": count, "receipt": receipt, "sent": sent}


def ship(order: dict, index: int) -> None:
    """Ship one order."""
    task(LAMBDA, {"FunctionName": "ship", "Payload": order})


@state_machine
def fan(input):
    inline_map(ship, input["orders"])
'''


def text(source: str, at: str) -> str:
    """The source a span covers, lines joined with newlines."""
    lines = source.split("\n")
    first, last = at.split("-")
    start_line, start = map(int, first.split(":"))
    end_line, end = map(int, last.split(":"))
    if start_line == end_line:
        return lines[start_line - 1][start - 1 : end - 1]
    middle = lines[start_line : end_line - 1]
    return "\n".join(
        [lines[start_line - 1][start - 1 :], *middle, lines[end_line - 1][: end - 1]]
    )


HEADERS = """\
def f(a: dict[str, int] = {"a": 1}, *, b=[1, 2][0:1]) -> list[int]:
    for row in rows[1:]:
        if (
            row["n"] > 0
            and row == {"a": 1}
        ):
            x = "日本語 🧾"; y = 2
        elif row["é"][1:2] == "a:b":  # not this : one
            while f"{x:>3}": pass
        else:
            pass
"""
PROGRAMS = [
    pytest.param("app.py", SOURCE, id="fixture"),
    *(pytest.param(p.name, p.read_text(), id=p.stem) for p in EXAMPLES),
    *(pytest.param(c.id, c.source, id=c.id) for c in CASES),
]
COMPOUND = ast.For | ast.While | ast.If | ast.FunctionDef


def statements(source: str) -> list[ast.stmt]:
    return [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.stmt)]


@pytest.mark.parametrize(
    "filename, source", [pytest.param("app.py", HEADERS, id="headers"), *PROGRAMS]
)
def test_a_span_covers_the_statement_or_its_header_alone(filename, source):
    locations = Locations(source, filename)
    for node in statements(source):
        whole = text(source, locations.span(Origin(node)))
        assert whole == ast.get_source_segment(source, node)
        if isinstance(node, COMPOUND):
            header = text(source, locations.span(Origin(node, header=True)))
            assert header.endswith(":")
            # With a body of its own, the header is the statement but for its
            # body, so the colon is the one that ends it. A decorator is no
            # part of the span.
            (alone,) = ast.parse(header.removeprefix("el") + " pass").body
            assert isinstance(alone, COMPOUND)
            alone.body = node.body
            for field in ("orelse", "decorator_list"):
                if hasattr(node, field):
                    setattr(alone, field, getattr(node, field))
            assert ast.dump(alone) == ast.dump(node)


def test_a_header_ends_at_the_first_colon_outside_brackets_and_text():
    heads = ["if", "while", "for x in", "def f(a={'k': 1}, *b: int) ->"]
    tests = ["y", "y[1:2]", "{'日': 1}", "(\n  y[:]\n)", "'a:b'", "f'{y:>3}'"]
    tests += ["(z := y)", "(lambda: y)()", "y \\\n  [::2]", "'''a:\n:b'''"]
    for head, test, space, after in itertools.product(
        heads, tests, ["", " "], [" pass", " y = {1: 2}  # not: this", "\n    pass"]
    ):
        header = f"{head} {test}{space}:"
        ast.parse(header + after)
        # Lines before it, of which one could end a header too.
        for before in ["", "try: pass\nfinally: pass\n"]:
            first = before.count("\n") + 1
            source = before + header + after
            line, column = Locations(source, "app.py").colon(first)
            assert text(source, f"{first}:1-{line}:{column}") == header


@pytest.mark.parametrize("filename", ["app.py", 'a "b".py', "a\nb.py", "dir/日本語.py"])
def test_a_location_line_names_the_file_and_each_origin_once(filename):
    locations = Locations(HEADERS, filename)
    first, loop, test, *_ = [n for n in statements(HEADERS) if isinstance(n, COMPOUND)]
    origins = [
        Origin(first),
        Origin(loop, header=True),
        Origin(loop, "loop step", header=True),
        Origin(test),
    ]
    for picked in itertools.product(origins, repeat=3):
        written = locations.line(list(picked))
        assert "\n" not in written
        assert written.startswith(PREFIX)
        found = json.loads(written.removeprefix(PREFIX))
        assert found["file"] == filename
        once = list(dict.fromkeys(picked))
        assert [s["at"] for s in found["spans"]] == [locations.span(o) for o in once]
        assert [s.get("role") for s in found["spans"]] == [o.role for o in once]
        # Added to a line one by one, they give the line of them all.
        line = None
        for origin in picked:
            line = locations.extended(line, [origin])
        assert line == written
