"""Programs compiled with the sfnx command and run, whose statements read and
assign the same names in turn: a wrong definition of one still runs, and gives
another result. The values are Python's, written by hand."""

import json

import pytest

from sfnx.cli import main
from sfnx.testing import Call, Failure, run

SCOPES = """\
from sfnx import state_machine

rate = 5


def by_rate(x: int):
    return x * rate


def one_more(x: int):
    return x + 1


def clamped(x: int):
    if x > 2:
        return 2
    return x


@state_machine
def main(input):
    a: int = input["a"]
    b: int = input["b"]
    k: int = input["k"]
    xs: list[int] = input["xs"]

    def scaled(x: int):
        return x * a - b

    def moved(k: int):
        return scaled(k) + 1

    def added(x: int):
        return x + k

    def twice(k: int):
        return added(k) + added(1)

    nested = clamped(one_more(one_more(k)))
    return {
        "scaled": [scaled(k) for k in xs],
        "moved": {str(k): moved(k) for k in xs},
        "sorted": sorted(xs, key=lambda k: scaled(k)),
        "largest": max(xs, key=lambda a: moved(a)),
        "twice": [twice(y) for y in xs],
        "of itself": [scaled(scaled(k)), one_more(one_more(k))],
        "nested": nested,
        "of the module": [by_rate(b) for b in xs],
    }
"""
FIELDS = """\
from sfnx import state_machine


@state_machine
def main(input):
    n: int = input["n"]
    Comment = 0
    Condition = 0
    Next = 0
    if n > 1:
        a = n + 1
        Next = 1
    else:
        a = n
    if a > 2:
        Comment = a * 2
        Condition = a * 3
    return [a, Comment, Condition, Next]
"""
IN_TURN = """\
from sfnx import state_machine


@state_machine
def main(input):
    n: int = input["n"]
    m: int = input["m"]
    k = 0
    if m > 2:
        n, k = m + 1, n
    if n * n + k > 30:
        return [n, k, "over"]
    return [n, k]
"""
WIDENED = """\
from sfnx import state_machine


@state_machine
def main(input):
    xs: list[int] = input["xs"]
    acc = None  # state: Init
    for x in xs:  # state: Loop
        b = x * 2  # state: Body
        acc = b if acc is None else acc + b
    return acc
"""
ORDERS = """\
from sfnx import state_machine, task

INVOKE = "arn:aws:states:::lambda:invoke"


@state_machine
def main(input):
    text: str = input["share"]
    done: list[int] = []
    step = "none"
    try:
        step = "first"
        task(INVOKE, {"FunctionName": "first"})
        step = "second"
        task(INVOKE, {"FunctionName": "second", "Payload": int(text)})
        step = "last"
    except Exception as e:
        i = str(e)
        for i in range(3, 5):
            task(INVOKE, {"FunctionName": "undo", "Payload": i})
            done = done + [i]
        return [step, done]
    return [step, done]
"""


def calling(call: Call) -> object:
    if call.arguments == {"FunctionName": "second", "Payload": 2}:
        raise Failure("Declined", "why")
    return {}


@pytest.mark.parametrize(
    ("source", "given", "expected"),
    [
        (
            SCOPES,
            {"a": -1, "b": 4, "k": 10, "xs": [3, 1, 2]},
            {
                "scaled": [-7, -5, -6],
                "moved": {"3": -6, "1": -4, "2": -5},
                "sorted": [3, 2, 1],
                "largest": 1,
                "twice": [24, 22, 23],
                "of itself": [10, 12],
                "nested": 2,
                "of the module": [15, 5, 10],
            },
        ),
        # Variables that have the names of the fields of a state.
        (FIELDS, {"n": 1}, [1, 0, 0, 0]),
        (FIELDS, {"n": 4}, [5, 10, 15, 1]),
        # Two names assigned at once, each read in the test that follows.
        (IN_TURN, {"n": 1, "m": 2}, [1, 0]),
        (IN_TURN, {"n": 6, "m": 1}, [6, 0, "over"]),
        (IN_TURN, {"n": 5, "m": 4}, [5, 5]),
        (IN_TURN, {"n": 6, "m": 4}, [5, 6, "over"]),
        (WIDENED, {"xs": []}, None),
        (WIDENED, {"xs": [1, 2]}, 6),
        # What was assigned before each failure: the call's, and int()'s.
        (ORDERS, {"share": "1"}, ["last", []]),
        (ORDERS, {"share": "2"}, ["second", [3, 4]]),
        (ORDERS, {"share": "two"}, ["second", [3, 4]]),
    ],
)
def test_a_program_compiled_and_run_gives_what_python_gives(
    tmp_path, capsys, source, given, expected
):
    path = tmp_path / "app.py"
    path.write_text(source, "utf-8")
    assert main(["compile", str(path)]) == 0
    assert run(json.loads(capsys.readouterr().out), given, calling).output == expected


def test_a_state_named_in_the_source_has_its_name(tmp_path, capsys):
    path = tmp_path / "app.py"
    path.write_text(WIDENED, "utf-8")
    assert main(["compile", str(path)]) == 0
    states = json.loads(capsys.readouterr().out)["States"]
    assert states.keys() >= {"Init", "Loop", "Body"}


RUNS_ITSELF = """\
from sfnx import parallel, state_machine


@state_machine
def main(input):
    def again():
        return parallel(again)

    return parallel(again)
"""
NOT_ASSIGNED = """\
from datetime import datetime

from sfnx import state_machine


@state_machine
def main(input):
    start: str = input["start"]
    return (
        datetime.fromisoformat(end) - datetime.fromisoformat(start)
    ).total_seconds()
"""
NAMED_AS_THE_MODULE = """\
from sfnx import state_machine

rate = 5


def scaled(x):
    return x * rate


@state_machine
def main(input):
    return [scaled(2) for rate in input["xs"]]
"""


@pytest.mark.parametrize(
    ("source", "place", "problem"),
    [
        (RUNS_ITSELF, "7:25", "again() calls itself"),
        (NOT_ASSIGNED, "10:32", "end is not assigned"),
        (NAMED_AS_THE_MODULE, "12:13", "scaled() reads rate of the module"),
    ],
)
def test_a_program_that_cannot_be_compiled_is_refused_where_it_is_wrong(
    tmp_path, capsys, source, place, problem
):
    path = tmp_path / "app.py"
    path.write_text(source, "utf-8")
    assert main(["compile", str(path)]) == 1
    told = capsys.readouterr()
    assert told.out == ""
    assert told.err.startswith(f"{path}:{place}: {problem}")
