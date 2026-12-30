"""Programs whose expressions are compiled and run, to give what Python gives:
the operators, functions and methods the random programs of
test_differential_e2e.py leave out. The values are Python's, written by hand."""

import pytest

from sfnx.compiler import compile_source
from sfnx.testing import run

NUMBERS = """\
import math

from sfnx import state_machine


@state_machine
def main(input):
    n: int = input["n"]
    i: int = input["i"]
    x: float = input["x"]
    v: list[int] = input["v"]
    return {
        "arithmetic": [n / 2, i / 2, n // 2, i // 2, n % 3, i % 3, x % 2, n**2, 2**i],
        "nested": [n - (i - 1), n - i - 1, -(n - i), (n + i) * 2, n / (i + 1), -(n**2)],
        "moved": [abs(i), round(x), round(x + 1), round(n / 3, 2), int(x), int(-x)],
        "read": [int("12"), float("2.5"), int(str(n)) + 1],
        "list": [sum(v), max(v), min(v), sum(v) / len(v), sum(y * 2 for y in v)],
        "several": [max(n, i), min(n, i, 1), max(v, key=lambda y: -y)],
        "math": [math.floor(-x), math.ceil(x), math.sqrt(n + 2), math.floor(n)],
        "chained": [i < n < 9, n == 7 != i, i < 0 < i, n in v, n not in v],
        "none": [input.get("z") is None, input.get("n") is not None],
    }
"""
LISTS = """\
import itertools

from sfnx import state_machine


@state_machine
def main(input):
    i: int = input["i"]
    k: int = input["k"]
    v: list[int] = input["v"]
    one: list[int] = input["one"]
    none: list[int] = input["none"]
    names: list[str] = input["names"]
    w: list[list[int]] = input["w"]
    return {
        "item": [v[1], v[-1], v[i], names[0], w[0], w[-1]],
        "slice": [v[1:], v[:2], v[-2:], v[:-1], v[1:3], v[-k:], v[3:1], one[:], none[1:]],
        "reversed": [v[::-1], one[::-1], none[::-1], list(reversed(v))],
        "sorted": [sorted(v), sorted(v, reverse=True), sorted(names), sorted(one)],
        "by key": [
            sorted(v, key=lambda y: -y),
            sorted(w, key=lambda y: len(y)),
            sorted(w, key=lambda y: len(y), reverse=True),
            sorted(names, key=lambda y: y.lower()),
        ],
        "range": [
            list(range(3)),
            list(range(1, 2)),
            list(range(5, 0, -2)),
            list(range(len(none))),
        ],
        "made": [
            list(names[0]),
            list(set(one)),
            sorted(list(set(v))),
            list(zip(v, names)),
            list(itertools.batched(v, 3)),
        ],
        "join": [v + one, none + none, [v] + [none], w + [one]],
        "flat": [y for x in w for y in x if y > 1],
        "nested": [[y] for y in one],
        "tests": [any(y > 2 for y in v), all(y > 2 for y in v), any(none), all(none)],
    }
"""
TEXTS = """\
from sfnx import state_machine


@state_machine
def main(input):
    s: str = input["s"]
    t: str = input["t"]
    n: int = input["n"]
    x: float = input["x"]
    names: list[str] = input["names"]
    none: list[str] = input["none"]
    return {
        "case": [s.lower(), s.upper()],
        "spaces": [s.strip(), s.split(), s.split(" ")],
        "split": [t.split("."), t.split("-"), "a--b".split("--")],
        "replace": [t.replace(".", "$1"), t.replace("b", "x", 1), t.replace("z", "")],
        "pad": [t.ljust(9), t.rjust(9, "*"), t.ljust(2), t.rjust(n + 3)],
        "affix": [t.startswith("a."), t.endswith(".b"), t.startswith(""), t.endswith("x")],
        "join": [", ".join(names), "-".join(none), "-".join([s.strip(), t]), t.join("xy")],
        "read": [t[0], t[-1], t[1:3], t[:-1], t[-3:], t[::-1], t[n:]],
        "held": ["b.b" in t, "z" not in t, len(t), len("日本")],
        "f-string": [
            f"{t}-{n}!",
            f"{{{n}}}",
            f"{t:7}|",
            f"{t:*>7}|{t:-<6}",
            f"{x:.2f}",
            f"{x * 1000:,.1f}",
            f"{x:9.1f}|",
            f"{n:05d}",
            f"{n:4d}|",
        ],
        "string": [str(n), str(t), str(n) + t],
    }
"""
DICTS = """\
import json

from sfnx import state_machine


@state_machine
def main(input):
    d: dict[str, int] = input["d"]
    one: dict[str, int] = input["one"]
    none: dict[str, int] = input["none"]
    names: list[str] = input["names"]
    text: str = input["text"]
    return {
        "read": [d["a"], d[names[0]], d.get("a"), d.get("z"), d.get("z", 9)],
        "keys": [list(d.keys()), list(one), list(none.keys()), sorted(d)],
        "values": [list(d.values()), list(one.values()), list(none.values())],
        "merged": [{**d, "a": 5}, {"a": 5, **d}, {**none, **one}],
        "made": [
            {name: len(name) for name in names},
            {k + "!": v * 2 for k, v in d.items() if v > 0},
            {k: v for k, v in none.items()},
        ],
        "held": ["a" in d, "z" in d, len(d), len(none)],
        "either": [none or one, one and d, d.get("z") or 3],
        "json": [json.dumps(d), json.dumps(names), json.dumps(one, indent=2)],
        "loaded": json.loads(text),
    }
"""
TIMES_AND_BYTES = """\
import base64
import hashlib
from datetime import datetime, timedelta
from urllib.parse import unquote, unquote_plus

from sfnx import state_machine


@state_machine
def main(input):
    at: str = input["at"]
    n: int = input["n"]
    s: str = input["s"]
    quoted: str = input["quoted"]
    encoded: str = input["encoded"]
    return {
        "written": [
            datetime.fromisoformat(at).strftime("%Y-%m-%dT%H:%M:%SZ"),
            datetime.fromisoformat(at).strftime("day %j, %y [%d]"),
            (datetime.fromisoformat(at) + timedelta(days=1)).strftime("%m/%d"),
            (datetime.fromisoformat(at) - timedelta(hours=n)).strftime("%d %H"),
        ],
        "seconds": [
            datetime.fromtimestamp(n).timestamp(),
            datetime.fromisoformat(at).timestamp(),
            timedelta(days=1, minutes=n).total_seconds(),
            (datetime.fromtimestamp(n) - datetime.fromtimestamp(5)).total_seconds(),
        ],
        "ordered": [
            datetime.fromtimestamp(n) < datetime.now(),
            datetime.fromtimestamp(n) >= datetime.fromtimestamp(5),
        ],
        "hashes": [
            hashlib.md5(s.encode()).hexdigest(),
            hashlib.sha1(s.encode()).hexdigest(),
            hashlib.sha256(s.encode()).hexdigest(),
            hashlib.sha384(s.encode()).hexdigest(),
            hashlib.sha512(s.encode()).hexdigest(),
        ],
        "base64": [
            base64.b64encode(s.encode()).decode(),
            base64.b64decode(encoded).decode(),
        ],
        "unquoted": [unquote(quoted), unquote_plus(quoted)],
    }
"""


@pytest.mark.parametrize(
    ("source", "given", "expected"),
    [
        pytest.param(
            NUMBERS,
            {"n": 7, "i": -3, "x": 2.5, "v": [3, 1, 2]},
            {
                "arithmetic": [3.5, -1.5, 3, -2, 1, 0, 0.5, 49, 0.125],
                "nested": [11, 9, -10, 8, -3.5, -49],
                "moved": [3, 2, 4, 2.33, 2, -2],
                "read": [12, 2.5, 8],
                "list": [6, 3, 1, 2, 12],
                "several": [7, -3, 1],
                "math": [-3, 3, 3, 7],
                "chained": [True, True, False, False, True],
                "none": [True, True],
            },
            id="numbers",
        ),
        pytest.param(
            LISTS,
            {
                "i": -2,
                "k": 2,
                "v": [3, 1, 2, 1],
                "one": [5],
                "none": [],
                "names": ["b", "C", "a"],
                "w": [[1, 2], [], [3]],
            },
            {
                "item": [1, 1, 2, "b", [1, 2], [3]],
                "slice": [
                    [1, 2, 1],
                    [3, 1],
                    [2, 1],
                    [3, 1, 2],
                    [1, 2],
                    [2, 1],
                    [],
                    [5],
                    [],
                ],
                "reversed": [[1, 2, 1, 3], [5], [], [1, 2, 1, 3]],
                "sorted": [[1, 1, 2, 3], [3, 2, 1, 1], ["C", "a", "b"], [5]],
                "by key": [
                    [3, 2, 1, 1],
                    [[], [3], [1, 2]],
                    [[1, 2], [3], []],
                    ["a", "b", "C"],
                ],
                "range": [[0, 1, 2], [1], [5, 3, 1], []],
                "made": [
                    ["b"],
                    [5],
                    [1, 2, 3],
                    [[3, "b"], [1, "C"], [2, "a"]],
                    [[3, 1, 2], [1]],
                ],
                "join": [
                    [3, 1, 2, 1, 5],
                    [],
                    [[3, 1, 2, 1], []],
                    [[1, 2], [], [3], [5]],
                ],
                "flat": [2, 3],
                "nested": [[5]],
                "tests": [True, False, False, True],
            },
            id="lists",
        ),
        pytest.param(
            TEXTS,
            {
                "s": " Ab  c ",
                "t": "a.b.b",
                "n": 3,
                "x": 2.5,
                "names": ["x", "y"],
                "none": [],
            },
            {
                "case": [" ab  c ", " AB  C "],
                "spaces": ["Ab  c", ["Ab", "c"], ["", "Ab", "", "c", ""]],
                "split": [["a", "b", "b"], ["a.b.b"], ["a", "b"]],
                "replace": ["a$1b$1b", "a.x.b", "a.b.b"],
                "pad": ["a.b.b    ", "****a.b.b", "a.b.b", " a.b.b"],
                "affix": [True, True, True, False],
                "join": ["x, y", "", "Ab  c-a.b.b", "xa.b.by"],
                "read": ["a", "b", ".b", "a.b.", "b.b", "b.b.a", ".b"],
                "held": [True, True, 5, 2],
                "f-string": [
                    "a.b.b-3!",
                    "{3}",
                    "a.b.b  |",
                    "**a.b.b|a.b.b-",
                    "2.50",
                    "2,500.0",
                    "      2.5|",
                    "00003",
                    "   3|",
                ],
                "string": ["3", "a.b.b", "3a.b.b"],
            },
            id="texts",
        ),
        pytest.param(
            DICTS,
            {
                "d": {"b": 2, "a": 0},
                "one": {"k": 1},
                "none": {},
                "names": ["b", "ab"],
                "text": '{"a": [1, null, "é"], "b": {"c": true}}',
            },
            {
                "read": [0, 2, 0, None, 9],
                "keys": [["b", "a"], ["k"], [], ["a", "b"]],
                "values": [[2, 0], [1], []],
                "merged": [{"b": 2, "a": 5}, {"a": 0, "b": 2}, {"k": 1}],
                "made": [{"b": 1, "ab": 2}, {"b!": 4}, {}],
                "held": [True, False, 2, 0],
                "either": [{"k": 1}, {"b": 2, "a": 0}, 3],
                # Without the spaces Python puts after a comma and a colon.
                "json": ['{"b":2,"a":0}', '["b","ab"]', '{\n  "k": 1\n}'],
                "loaded": {"a": [1, None, "é"], "b": {"c": True}},
            },
            id="dicts",
        ),
        pytest.param(
            TIMES_AND_BYTES,
            {
                "at": "2024-02-29T01:02:03Z",
                "n": 2,
                "s": "abc",
                "quoted": "a%20b+c",
                "encoded": "5pel",
            },
            {
                "written": [
                    "2024-02-29T01:02:03Z",
                    "day 060, 24 [29]",
                    "03/01",
                    "28 23",
                ],
                "seconds": [2, 1709168523, 86520, -3],
                "ordered": [True, False],
                # The digests of "abc" in RFC 1321, RFC 3174 and FIPS 180-4.
                "hashes": [
                    "900150983cd24fb0d6963f7d28e17f72",
                    "a9993e364706816aba3e25717850c26c9cd0d89d",
                    "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
                    (
                        "cb00753f45a35e8bb5a03d699ac65007272c32ab0eded163"
                        "1a8b605a43ff5bed8086072ba1e7cc2358baeca134c825a7"
                    ),
                    (
                        "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea2"
                        "0a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd"
                        "454d4423643ce80e2a9ac94fa54ca49f"
                    ),
                ],
                "base64": ["YWJj", "日"],
                "unquoted": ["a b+c", "a b c"],
            },
            id="times and bytes",
        ),
    ],
)
def test_a_program_gives_what_python_gives(source, given, expected):
    (definition,) = compile_source(source).values()
    assert run(definition, given).output == expected
