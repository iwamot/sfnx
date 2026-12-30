"""The JSONata of the functions and the methods of Python, and what is said of
those that have none. What each function of JSONata takes and gives is that of
its documentation and of the functions Step Functions adds."""

import ast

import pytest

from sfnx.calls_logic import (
    Calls,
    argument_written,
    batched,
    bound_before,
    call_of,
    called_name,
    calls,
    coded,
    comparator,
    compared_affix,
    compared_items,
    consumed,
    converted,
    default_of,
    dict_arguments,
    dict_rule,
    dumped,
    dumps_argument,
    encoded_text,
    extreme_key,
    hashed,
    in_order,
    inlined_again,
    is_instance,
    is_uuid,
    joined_items,
    jsonata_name,
    jsonata_text,
    jsonata_value,
    key_function,
    largest_first,
    length,
    listed,
    loads_argument,
    looked_up,
    makes_list,
    math_call,
    not_json,
    of_numbers,
    only_argument,
    or_default,
    padded,
    range_list,
    range_of,
    range_shape,
    read_by_hand,
    reads_string,
    replaced,
    settled,
    sort_options,
    split_at,
    string_arguments,
    string_method,
    string_rule,
    time_now,
    truncated,
    unimported,
    unimported_export,
    unquoted,
    unquoted_argument,
    unsupported_builtin,
    unsupported_method,
    values_of,
    words_of,
)
from sfnx.expressions_logic import (
    ADD,
    COMPARE,
    CONDITIONAL,
    MULTIPLY,
    WRITTEN,
    Expr,
)
from sfnx.jsontypes_logic import ARRAY, NULL, NUMBER, OBJECT, STRING, Type, of
from sfnx.translate_logic import Around
from tests.tables import (
    BOOL,
    HALF,
    LIST,
    MINUS,
    MISSING,
    NONE,
    NUM,
    NUMS,
    ONE,
    PICKED,
    SUM,
    TEXT,
    TEXTS,
    TWO,
    YES,
    A,
    B,
    D,
    L,
    M,
    N,
    S,
    X,
    called,
    js,
    node,
    text,
    told,
)

HERE = Around({})
NODE = ast.Name("x", lineno=1, col_offset=0)
IMPORTED = {
    "json": "json",
    "j": "json",
    "math": "math",
    "random": "random",
    "time": "time",
    "uuid": "uuid",
    "base64": "base64",
    "hashlib": "hashlib",
    "itertools": "itertools",
    "datetime": "datetime.datetime",
    "timedelta": "datetime.timedelta",
    "unquote": "urllib.parse.unquote",
    "unquote_plus": "urllib.parse.unquote_plus",
    "jsonata": "sfnx.jsonata",
    "context": "sfnx.context",
    "wait": "sfnx.wait",
}
ZERO = Expr("0", 0, type=NUM, defined=True, total=True)
NOTHING = text("", "''")
XS = js("$xs", "xs", type=NUMS, defined=True, total=True)
WORDS = js("$ws", "ws", type=TEXTS, defined=True, total=True)
COUNTS = js("$d", "d", type=of(OBJECT, values=NUM), defined=True, total=True)
P = js("$p", "p", type=Type(frozenset({ARRAY, NULL})), defined=True, total=True)
RANDOM = js("$random()", type=NUM, defined=True, total=True)
CALL = called("f(s)")
CALLED_WITH_NONE = called("f()")
REPLACE = called("s.replace(old, new, count)")
RANGE = called("range(1, 2, step)")
KEYWORD = called("f(z=x)").keywords[0]
# The names jsonata() binds, and a variable of the definition.
BOUND_BY_CALL = {"a", "b"}
VARIABLES = {"t"}
# The two items a function of $sort is called with.
ITEMS = ("a", "b")
# The methods a message lists.
SUPPORTED = (
    "write the operation with operators, supported functions or jsonata(), or compute"
    " it in a Lambda task (the methods sfnx compiles are split, replace, lower, upper,"
    " join, startswith, endswith, ljust, rjust and strip of strings and keys, values"
    " and get of dicts)"
)


# a and b are bound for the text, and t is a variable of the definition.
@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("1 + 1", True),
        ("$a + $b", True),
        ("$uppercase($a)", True),
        ("$uppercase ($a)", True),
        ("$a.b ~> $uppercase", True),
        ("$map([$a], $string)", True),
        ("$replace($a, /-|:|\\s/, '')", True),
        # A parameter and a name bound in the text.
        ("$map([$a], function($v) { $v + $a })", True),
        ("($v := $a; $v + 1)", True),
        ("($v := $a & 'x'; $v)", True),
        # Under the name of a variable, it may be read before it is bound.
        ("$map([$a], function($t) { $t + $a })", False),
        ("($t := 1; $t)", False),
        ("$sum($xs)", False),
        ("$c", False),
        ("$states.input", False),
        # What changes, called or passed on.
        ("$uuid()", False),
        ("$now()", False),
        ("$millis() + $a", False),
        ("$random()", False),
        ("$shuffle([1, 2])", False),
        ("$eval($a)", False),
        ("($f := $millis; $f())", False),
        # A $ in a text or in a regular expression.
        ("'$5' & $a", False),
        ("'costs $' & $a", False),
        ("'$x' & $a", False),
        ("/^a$/i($a)", False),
        # The context and the input of the expression.
        ("$ + 1", False),
        ("$$.a", False),
    ],
)
def test_settled(written, expected):
    assert settled(written, BOUND_BY_CALL, VARIABLES) is expected


@pytest.mark.parametrize(("name", "expected"), [("max", "max()")])
def test_call_of(name, expected):
    assert call_of(name) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("json.loads", "loads() reads a string"),
        ("urllib.parse.unquote", "unquote() reads a string"),
    ],
)
def test_reads_string(target, expected):
    assert reads_string(target) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("lower", "lower() is a string method: s.lower()"),
        ("title", "title() is a string method: s.title()"),
    ],
)
def test_string_rule(name, expected):
    assert string_rule(name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("get", "get() is a dict method: d.get(key) or d.get(key, default)"),
        ("pop", "pop() is a dict method: d.pop()"),
    ],
)
def test_dict_rule(name, expected):
    assert dict_rule(name) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [(node("f(a)"), "a"), (node("f()"), None), (node("f(a, b)"), None)],
)
def test_only_argument(call, expected):
    assert told(only_argument(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [(node("d.get('a')"), "None"), (node("d.get('a', b)"), "b")],
)
def test_default_of(call, expected):
    assert told(default_of(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (node("json.loads(s)"), "json.loads"),
        (node("j.dumps(x)"), "json.dumps"),
        (node("datetime.now()"), "datetime.datetime.now"),
        (node("unquote(s)"), "urllib.parse.unquote"),
        (node("jsonata('$x')"), "sfnx.jsonata"),
        # A method of the Context Object is one of a dict.
        (node("context.execution.get('a')"), ""),
        (node("s.upper()"), ""),
        (node("len(v)"), ""),
        (node("f()()"), ""),
        (node("(a or b).c()"), ""),
    ],
)
def test_called_name(call, expected):
    assert called_name(call, IMPORTED) == expected


@pytest.mark.parametrize(
    ("call", "target", "expected"),
    [
        (node("jsonata('1')"), "sfnx.jsonata", Calls.JSONATA),
        (node("json.loads(s)"), "json.loads", Calls.LOADS),
        (node("json.dumps(s)"), "json.dumps", Calls.DUMPS),
        (node("math.floor(n)"), "math.floor", Calls.MATH),
        (node("math.ceil(n)"), "math.ceil", Calls.MATH),
        (node("math.sqrt(n)"), "math.sqrt", Calls.MATH),
        (node("random.random()"), "random.random", Calls.MATH),
        (node("unquote(s)"), "urllib.parse.unquote", Calls.UNQUOTE),
        (node("unquote_plus(s)"), "urllib.parse.unquote_plus", Calls.UNQUOTE),
        (node("time.time()"), "time.time", Calls.TIME),
        (node("f(s).hexdigest()"), "", Calls.HEXDIGEST),
        (node("f(s).decode()"), "", Calls.DECODE),
        (node("f(s).timestamp()"), "", Calls.TIMESTAMP),
        (node("f(s).total_seconds()"), "", Calls.TOTAL_SECONDS),
        (node("f(s).strftime('%Y')"), "", Calls.STRFTIME),
        (node("s.upper()"), "", Calls.STRING_METHOD),
        (node("'-'.join(x)"), "", Calls.STRING_METHOD),
        (node("d.get('a')"), "", Calls.DICT_METHOD),
        (node("d.keys()"), "", Calls.DICT_METHOD),
        (node("len(v)"), "", Calls.NAME),
        (node("upper()"), "", Calls.NAME),
        # A function of a module named as a method is none.
        (node("math.split(n)"), "math.split", Calls.OTHER),
        (node("os.get(n)"), "os.get", Calls.OTHER),
        (node("s.title()"), "", Calls.OTHER),
        (node("f()()"), "", Calls.OTHER),
    ],
)
def test_calls(call, target, expected):
    assert calls(call, target) is expected


@pytest.mark.parametrize(
    ("call", "target", "expected"),
    [
        (node("s.upper()"), "", "None"),
        (node("jsonata('1')"), "sfnx.jsonata", "None"),
        (node("json.loads(s)"), "json.loads", "None"),
        (
            node("wait(5)"),
            "sfnx.wait",
            (
                "<string>:1:1: wait() makes a state and has no value; call it on its own"
                " line"
            ),
        ),
        (
            node("uuid.uuid4()"),
            "uuid.uuid4",
            (
                "<string>:1:1: uuid.uuid4() is a UUID object, not JSON; write"
                " str(uuid.uuid4())"
            ),
        ),
        (
            node("uuid.uuid4(1)"),
            "uuid.uuid4",
            "<string>:1:1: uuid.uuid4() takes no arguments here: str(uuid.uuid4())",
        ),
        (
            node("datetime.now()"),
            "datetime.datetime.now",
            (
                "<string>:1:1: datetime.now() is a datetime object, not JSON; write"
                " str(datetime.now()) or datetime.now().timestamp()"
            ),
        ),
        (
            node("datetime.fromtimestamp(timestamp=n)"),
            "datetime.datetime.fromtimestamp",
            (
                "<string>:1:1: datetime.fromtimestamp(seconds) takes one argument here:"
                " str(datetime.fromtimestamp(seconds))"
            ),
        ),
        (
            node("timedelta(days=1)"),
            "datetime.timedelta",
            (
                "<string>:1:1: timedelta(days=1) is a timedelta object, not JSON; add it"
                " to a datetime or take it from one, or write"
                " timedelta(hours=1).total_seconds()"
            ),
        ),
        (
            node("hashlib.md5(s)"),
            "hashlib.md5",
            (
                "<string>:1:1: hashlib.md5() is a hash object, not JSON; write"
                " hashlib.md5(s.encode()).hexdigest()"
            ),
        ),
        (
            node("base64.b64encode(s)"),
            "base64.b64encode",
            (
                "<string>:1:1: base64.b64encode() is bytes, not JSON; write"
                " base64.b64encode(s.encode()).decode()"
            ),
        ),
        (
            node("itertools.batched(v, 2)"),
            "itertools.batched",
            (
                "<string>:1:1: itertools.batched() is a list here only as"
                " list(itertools.batched(items, n))"
            ),
        ),
        (
            node("datetime.now(1)"),
            "datetime.datetime.now",
            "<string>:1:1: datetime.now() takes no arguments here: str(datetime.now())",
        ),
        (
            node("base64.b64decode(s)"),
            "base64.b64decode",
            (
                "<string>:1:1: base64.b64decode() is bytes, not JSON; write"
                " base64.b64decode(s).decode()"
            ),
        ),
    ],
)
def test_not_json(call, target, expected):
    assert str(not_json(call, target)) == expected


@pytest.mark.parametrize(
    ("function", "expected"),
    [
        (
            node("json.loads"),
            "<string>:1:1: json is not imported; write import json",
        ),
        (
            node("base64.b64encode"),
            "<string>:1:1: base64 is not imported; write import base64",
        ),
        (
            node("urllib.parse.unquote"),
            "<string>:1:1: urllib.parse is not imported; write import urllib.parse",
        ),
        (
            node("uuid.uuid4"),
            "<string>:1:1: uuid is not imported; write import uuid",
        ),
        (
            node("time.time"),
            "<string>:1:1: time is not imported; write import time",
        ),
        (
            node("datetime.now"),
            (
                "<string>:1:1: datetime is not imported; write from datetime import"
                " datetime"
            ),
        ),
        (
            node("datetime.timedelta"),
            (
                "<string>:1:1: datetime is not imported; write from datetime import"
                " timedelta"
            ),
        ),
        (
            node("itertools.batched"),
            "<string>:1:1: itertools is not imported; write import itertools",
        ),
        (
            node("hashlib.sha256"),
            "<string>:1:1: hashlib is not imported; write import hashlib",
        ),
        (
            node("math.floor"),
            "<string>:1:1: math is not imported; write import math",
        ),
        (
            node("random.random"),
            "<string>:1:1: random is not imported; write import random",
        ),
        (node("x.json.loads"), "None"),
        (node("json.load"), "None"),
        (node("loads"), "None"),
        (node("s.upper"), "None"),
        (node("json"), "None"),
        (node("f().loads"), "None"),
    ],
)
def test_unimported(function, expected):
    assert str(unimported(function)) == expected


@pytest.mark.parametrize(
    ("name", "names", "defined", "expected"),
    [
        (
            node("task"),
            {},
            False,
            "<string>:1:1: task is not imported; write from sfnx import task",
        ),
        (node("task"), {"task": "sfnx.task"}, False, "None"),
        (node("task"), {}, True, "None"),
        (node("charge"), {}, False, "None"),
    ],
)
def test_unimported_export(name, names, defined, expected):
    assert str(unimported_export(name, names, defined)) == expected


@pytest.mark.parametrize(
    ("call", "target", "expected"),
    [
        (
            node("json.loads(s)"),
            "",
            "<string>:1:1: json is not imported; write import json",
        ),
        (
            node("d.items()"),
            "",
            (
                "<string>:1:1: items() gives two variables: for k, v in d.items() or"
                " {k: v for k, v in d.items()}"
            ),
        ),
        (
            node("x.append(1)"),
            "",
            (
                "<string>:1:1: x.append() is not supported; it gives no value; assign the"
                " new list to a name: xs = xs + [x]"
            ),
        ),
        (
            node("x.extend(y)"),
            "",
            (
                "<string>:1:1: x.extend() is not supported; a list is a value here, so"
                " write xs = xs + ys"
            ),
        ),
        (
            node("x.insert(0, 1)"),
            "",
            (
                "<string>:1:1: x.insert() is not supported; a list is a value here, so"
                " write xs = xs[:i] + [x] + xs[i:]"
            ),
        ),
        (
            node("s.format(n)"),
            "",
            (
                "<string>:1:1: s.format() is not supported; write an f-string, such as"
                ' f"{n} items"'
            ),
        ),
        (
            node("math.pow(n, 2)"),
            "",
            "<string>:1:1: math.pow() is not supported; write x ** y",
        ),
        # Under the name it is imported as.
        (
            node("pow_(n, 2)"),
            "math.pow",
            "<string>:1:1: pow_() is not supported; write x ** y",
        ),
        (
            node("os.path.basename(p)"),
            "",
            (
                '<string>:1:1: os.path.basename() is not supported; write path.split("/")'
                "[-1]"
            ),
        ),
        (
            node("s.title()"),
            "",
            f"<string>:1:1: s.title() is not supported; {SUPPORTED}",
        ),
        (
            node("os.items()"),
            "os.items",
            f"<string>:1:1: os.items() is not supported; {SUPPORTED}",
        ),
        (
            node("f()()"),
            "",
            f"<string>:1:1: f()() is not supported; {SUPPORTED}",
        ),
    ],
)
def test_unsupported_method(call, target, expected):
    assert str(unsupported_method(call, target)) == expected


@pytest.mark.parametrize(
    ("call", "name", "expected"),
    [
        (node("len(x)"), "len", "None"),
        (node("reversed(x)"), "reversed", "None"),
        (node("list(x)"), "list", "None"),
        (node("abs(x)"), "abs", "None"),
        (node("sum(x)"), "sum", "None"),
        (node("round(x)"), "round", "None"),
        (node("round(x, 2)"), "round", "None"),
        (node("max(x)"), "max", "None"),
        (node("min(x, y, z)"), "min", "None"),
        (node("isinstance(x, str)"), "isinstance", "None"),
        # What each of these is given is judged with its own arguments.
        (node("sorted(a, b, k=1)"), "sorted", "None"),
        (node("max(k=1)"), "max", "None"),
        (node("any()"), "any", "None"),
        (node("all(a, b)"), "all", "None"),
        (node("range()"), "range", "None"),
        (
            node("len(x, k=1)"),
            "len",
            "<string>:1:1: len() takes no keyword arguments here",
        ),
        (
            node("print(x, end='')"),
            "print",
            "<string>:1:1: print() takes no keyword arguments here",
        ),
        (node("len()"), "len", "<string>:1:1: len() takes one argument: len(x)"),
        (node("int(x, 2)"), "int", "<string>:1:1: int() takes one argument: int(x)"),
        (
            node("float()"),
            "float",
            "<string>:1:1: float() takes one argument: float(x)",
        ),
        (node("str()"), "str", "<string>:1:1: str() takes one argument: str(x)"),
        (node("bool()"), "bool", "<string>:1:1: bool() takes one argument: bool(x)"),
        (
            node("reversed()"),
            "reversed",
            "<string>:1:1: reversed() takes one argument: reversed(xs)",
        ),
        (node("list()"), "list", "<string>:1:1: list() takes one argument: list(d)"),
        (
            node("isinstance(x)"),
            "isinstance",
            "<string>:1:1: isinstance takes a value and a class",
        ),
        (node("abs(x, y)"), "abs", "<string>:1:1: abs() is written abs(x)"),
        (node("sum(x, 1)"), "sum", "<string>:1:1: sum() is written sum(xs)"),
        (
            node("round(x, 1, 2)"),
            "round",
            "<string>:1:1: round() is written round(x) or round(x, digits)",
        ),
        (
            node("max()"),
            "max",
            "<string>:1:1: max() is written max(xs) or max(a, b, ...)",
        ),
        (
            node("min()"),
            "min",
            "<string>:1:1: min() is written min(xs) or min(a, b, ...)",
        ),
        (
            node("enumerate(x)"),
            "enumerate",
            (
                "<string>:1:1: enumerate() is only for a for loop: for i, item in"
                " enumerate(items)"
            ),
        ),
        (
            node("zip(a, b)"),
            "zip",
            (
                "<string>:1:1: zip() is a list here only as list(zip(a, b)), or a loop:"
                " for a, b in zip(xs, ys)"
            ),
        ),
        (
            node("set(x)"),
            "set",
            (
                "<string>:1:1: JSON has lists only; keep each item once with"
                " list(set(items))"
            ),
        ),
        (
            node("dict(x)"),
            "dict",
            (
                "<string>:1:1: dict() does not convert here; declare the type instead:"
                " x: dict = ..."
            ),
        ),
        (
            node("map(f, x)"),
            "map",
            (
                "<string>:1:1: map() is not supported; write a comprehension:"
                " [str(x) for x in xs]"
            ),
        ),
        (
            node("filter(f, x)"),
            "filter",
            (
                "<string>:1:1: filter() is not supported; write a comprehension:"
                " [x for x in xs if x]"
            ),
        ),
        (
            node("print(x)"),
            "print",
            (
                "<string>:1:1: calling print() is not supported; write it with operators"
                " or jsonata(), or compute it in a Lambda task"
            ),
        ),
    ],
)
def test_unsupported_builtin(call, name, expected):
    assert str(unsupported_builtin(call, name)) == expected


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("float", S, js("$number($s)", "s", type=NUM, defined=True)),
        (
            "int",
            S,
            js(
                "($v := $number($s); $v < 0 ? $ceil($v) : $floor($v))",
                "s",
                type=NUM,
                defined=True,
            ),
        ),
        ("str", N, js("$string($n)", "n", type=TEXT, defined=True, total=True)),
        (
            "bool",
            N,
            js(
                "$boolean($n)",
                "n",
                type=BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        ("len", L, js("$count($l)", "l", type=NUM, defined=True, total=True)),
    ],
)
def test_converted(name, value, expected):
    assert converted(name, NODE, value, HERE) == expected


# $floor takes -1.5 to -2, and $ceil 1.5 to 2.
@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (
            N,
            js(
                "$n < 0 ? $ceil($n) : $floor($n)",
                "n",
                CONDITIONAL,
                NUM,
                defined=True,
            ),
        ),
        (
            RANDOM,
            js(
                "($v := $random(); $v < 0 ? $ceil($v) : $floor($v))",
                type=NUM,
                defined=True,
            ),
        ),
    ],
)
def test_truncated(number, expected):
    assert truncated(number, HERE) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (L, js("$count($l)", "l", type=NUM, defined=True, total=True)),
        (S, js("$length($s)", "s", type=NUM, defined=True)),
        (D, js("$count($keys($d))", "d", type=NUM, defined=True, total=True)),
    ],
)
def test_length(value, expected):
    assert length(NODE, value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            N,
            "<string>:1:1: x is a number; len takes lists, strings and dicts",
        ),
        (
            X,
            (
                "<string>:1:1: len depends on the type, so the type of x must be known;"
                " annotate it where it is assigned: x: list = ..."
            ),
        ),
        (
            P,
            (
                "<string>:1:1: x may be array | null; narrow it first with"
                " isinstance(x, ...) or x is not None"
            ),
        ),
    ],
)
def test_length_of_what_has_none(value, expected):
    assert str(length(NODE, value)) == expected


@pytest.mark.parametrize(
    ("classes", "expected"),
    [
        (
            node("str"),
            js(
                "$type($x) = 'string'",
                "x",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            node("(list, dict, bool)"),
            js(
                "$type($x) in ['array', 'object', 'boolean']",
                "x",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        # JSON has one type of numbers.
        (
            node("(int, float)"),
            js(
                "$type($x) = 'number'",
                "x",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_is_instance(classes, expected):
    assert is_instance(X, classes) == expected


@pytest.mark.parametrize(
    ("classes", "expected"),
    [
        (
            node("tuple"),
            (
                "<string>:1:1: isinstance takes str, float, int, bool, list, dict or a"
                " tuple of them; test None with `is None`"
            ),
        ),
        (
            node("(str, None)"),
            (
                "<string>:1:7: isinstance takes str, float, int, bool, list, dict or a"
                " tuple of them; test None with `is None`"
            ),
        ),
        (
            node("str | int"),
            (
                "<string>:1:1: isinstance takes str, float, int, bool, list, dict or a"
                " tuple of them; test None with `is None`"
            ),
        ),
        (
            node("m.str"),
            (
                "<string>:1:1: isinstance takes str, float, int, bool, list, dict or a"
                " tuple of them; test None with `is None`"
            ),
        ),
        (
            node("[str]"),
            (
                "<string>:1:1: isinstance takes str, float, int, bool, list, dict or a"
                " tuple of them; test None with `is None`"
            ),
        ),
        (
            node("type(None)"),
            (
                "<string>:1:1: isinstance takes str, float, int, bool, list, dict or a"
                " tuple of them; test None with `is None`"
            ),
        ),
    ],
)
def test_is_instance_of_no_type_of_json(classes, expected):
    assert str(is_instance(X, classes)) == expected


# $max and $min take one list, and $round, as round(), takes a half to even.
@pytest.mark.parametrize(
    ("name", "values", "expected"),
    [
        ("abs", [N], js("$abs($n)", "n", type=NUM, defined=True)),
        ("round", [N, TWO], js("$round($n, 2)", "n", type=NUM, defined=True)),
        ("max", [N, SUM], js("$max([$n, $n + $m])", "n m", type=NUM)),
        ("min", [N, M, ONE], js("$min([$n, $m, 1])", "n m", type=NUM)),
    ],
)
def test_of_numbers(name, values, expected):
    assert of_numbers(name, values) == expected


@pytest.mark.parametrize(
    ("call", "target", "expected"),
    [
        (node("f(n)"), "math.floor", "None"),
        (node("f()"), "random.random", "None"),
        (
            node("f()"),
            "math.floor",
            "<string>:1:1: math.floor() takes one number: math.floor(x)",
        ),
        (
            node("f(1, 2)"),
            "math.sqrt",
            "<string>:1:1: math.sqrt() takes one number: math.sqrt(x)",
        ),
        (
            node("f(n, k=1)"),
            "math.ceil",
            "<string>:1:1: math.ceil() takes one number: math.ceil(x)",
        ),
        (
            node("f(1)"),
            "random.random",
            "<string>:1:1: random.random() takes no arguments",
        ),
        (
            node("f(k=1)"),
            "random.random",
            "<string>:1:1: random.random() takes no arguments",
        ),
    ],
)
def test_math_call(call, target, expected):
    assert str(math_call(call, target)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            node("time.time()"),
            js("$millis() / 1000", "", MULTIPLY, NUM, defined=True),
        )
    ],
)
def test_time_now(call, expected):
    assert time_now(call) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (node("time.time(1)"), "<string>:1:1: time.time() takes no arguments"),
        (node("time.time(k=1)"), "<string>:1:1: time.time() takes no arguments"),
    ],
)
def test_time_now_of_arguments(call, expected):
    assert str(time_now(call)) == expected


@pytest.mark.parametrize(("call", "expected"), [(node("f(s)"), "s")])
def test_unquoted_argument(call, expected):
    assert told(unquoted_argument(call, "urllib.parse.unquote")) == expected


@pytest.mark.parametrize(
    ("call", "target", "expected"),
    [
        (
            node("f()"),
            "urllib.parse.unquote",
            "<string>:1:1: unquote() takes one string: unquote(s)",
        ),
        (
            node("f(s, 1)"),
            "urllib.parse.unquote_plus",
            "<string>:1:1: unquote_plus() takes one string: unquote_plus(s)",
        ),
        (
            node("f(string=s)"),
            "urllib.parse.unquote",
            "<string>:1:1: unquote() takes one string: unquote(s)",
        ),
    ],
)
def test_unquoted_argument_of_another_number(call, target, expected):
    assert str(unquoted_argument(call, target)) == expected


# $decodeUrlComponent of Step Functions reads a + as a space.
@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (
            "urllib.parse.unquote_plus",
            js("$decodeUrlComponent($s)", "s", type=TEXT),
        ),
        (
            "urllib.parse.unquote",
            js("$decodeUrlComponent($replace($s, '+', '%2B'))", "s", type=TEXT),
        ),
    ],
)
def test_unquoted(target, expected):
    assert unquoted(S, target) == expected


@pytest.mark.parametrize(("call", "expected"), [(node("f(s)"), "s")])
def test_loads_argument(call, expected):
    assert told(loads_argument(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            node("f()"),
            "<string>:1:1: json.loads() takes one string: json.loads(s)",
        ),
        (
            node("f(s, s)"),
            "<string>:1:1: json.loads() takes one string: json.loads(s)",
        ),
        (
            node("f(s, k=1)"),
            "<string>:1:1: json.loads() takes one string: json.loads(s)",
        ),
    ],
)
def test_loads_argument_of_another_number(call, expected):
    assert str(loads_argument(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [(node("f(x)"), ("x", False)), (node("f(x, indent=2)"), ("x", True))],
)
def test_dumps_argument(call, expected):
    assert told(dumps_argument(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            node("f()"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
        (
            node("f(x, 2)"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
        (
            node("f(x, indent=4)"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
        (
            node("f(x, sort_keys=True)"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
        (
            node("f(x, indent=2, sort_keys=True)"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
        (
            node("f(**d)"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
        (
            node("f(x, indent=n)"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
        (
            node("f(obj=x)"),
            (
                "<string>:1:1: json.dumps() takes one value: json.dumps(x) or"
                " json.dumps(x, indent=2)"
            ),
        ),
    ],
)
def test_dumps_argument_of_others(call, expected):
    assert str(dumps_argument(call)) == expected


# $string gives a string as it is, with no quotes around it.
@pytest.mark.parametrize(
    ("value", "indented", "expected"),
    [
        (D, False, js("$string($d)", "d", type=TEXT, defined=True, total=True)),
        (D, True, js("$string($d, true)", "d", type=TEXT, defined=True, total=True)),
        (
            S,
            False,
            js(
                "$replace($string({'v': $s}), /^\\{\"v\":|\\}$/, '')",
                "s",
                type=TEXT,
            ),
        ),
        (
            X,
            False,
            js(
                "$replace($string({'v': $x}), /^\\{\"v\":|\\}$/, '')",
                "x",
                type=TEXT,
            ),
        ),
    ],
)
def test_dumped(value, indented, expected):
    assert dumped(CALL, value, indented) == expected


@pytest.mark.parametrize(
    ("value", "indented", "expected"),
    [
        (
            S,
            True,
            (
                "<string>:1:1: json.dumps(x, indent=2) needs x known not to be a string,"
                " such as x: dict"
            ),
        ),
        (
            X,
            True,
            (
                "<string>:1:1: json.dumps(x, indent=2) needs x known not to be a string,"
                " such as x: dict"
            ),
        ),
    ],
)
def test_dumped_of_a_string_with_an_indent(value, indented, expected):
    assert str(dumped(CALL, value, indented)) == expected


@pytest.mark.parametrize(
    ("call", "name", "expected"),
    [
        (node("s.lower()"), "lower", []),
        (node("s.upper()"), "upper", []),
        (node("s.strip()"), "strip", []),
        (node("s.split()"), "split", []),
        (node("s.split(a)"), "split", [(STRING, "split() splits at a string")]),
        (
            node("s.replace(a, b)"),
            "replace",
            [
                (STRING, "replace() replaces strings"),
                (STRING, "replace() replaces strings"),
            ],
        ),
        (
            node("s.replace(a, b, 1)"),
            "replace",
            [
                (STRING, "replace() replaces strings"),
                (STRING, "replace() replaces strings"),
                (NUMBER, "the count of replace()"),
            ],
        ),
        (node("s.join(xs)"), "join", [(None, "")]),
        (
            node("s.startswith(a)"),
            "startswith",
            [(STRING, "startswith() compares with a string")],
        ),
        (
            node("s.endswith(a)"),
            "endswith",
            [(STRING, "endswith() compares with a string")],
        ),
        (node("s.ljust(5)"), "ljust", [(NUMBER, "the width of ljust()")]),
        (
            node("s.ljust(5, a)"),
            "ljust",
            [
                (NUMBER, "the width of ljust()"),
                (STRING, "ljust() fills with a string"),
            ],
        ),
        (node("s.rjust(5)"), "rjust", [(NUMBER, "the width of rjust()")]),
        (
            node("s.rjust(5, a)"),
            "rjust",
            [
                (NUMBER, "the width of rjust()"),
                (STRING, "rjust() fills with a string"),
            ],
        ),
    ],
)
def test_string_arguments(call, name, expected):
    assert string_arguments(call, name) == expected


@pytest.mark.parametrize(
    ("call", "name", "expected"),
    [
        (node("s.lower(1)"), "lower", "<string>:1:1: lower() is written s.lower()"),
        (
            node("s.strip('x')"),
            "strip",
            "<string>:1:1: strip() is written s.strip()",
        ),
        (
            node("s.join()"),
            "join",
            "<string>:1:1: join() is written sep.join(items)",
        ),
        (
            node("s.endswith(a, 1)"),
            "endswith",
            "<string>:1:1: endswith() is written s.endswith(suffix)",
        ),
        (
            node("s.replace(a)"),
            "replace",
            (
                "<string>:1:1: replace() is written s.replace(old, new) or"
                " s.replace(old, new, count)"
            ),
        ),
        (
            node("s.split(a, 1)"),
            "split",
            (
                "<string>:1:12: split() takes no maximum; split it all and read the parts"
                " you need: s.split(sep)[0]"
            ),
        ),
        (
            node("s.split(a, maxsplit=1)"),
            "split",
            (
                "<string>:1:1: split() takes no keyword arguments here: s.split(sep) or"
                " s.split()"
            ),
        ),
        (node("s.title()"), "title", "<string>:1:1: title() is written s.title()"),
        (
            node("s.title(k=1)"),
            "title",
            "<string>:1:1: title() takes no keyword arguments here: s.title()",
        ),
    ],
)
def test_string_arguments_of_others(call, name, expected):
    assert str(string_arguments(call, name)) == expected


@pytest.mark.parametrize(
    ("call", "position", "expected"),
    [
        (node("f(a, b)"), 0, "a"),
        (node("f(a, b)"), 1, "b"),
        (node("f(a, b)"), 2, "f(a, b)"),
        (node("f(a, b)"), -1, "f(a, b)"),
    ],
)
def test_argument_written(call, position, expected):
    assert told(argument_written(call, position)) == expected


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("lower", [], js("$lowercase($s)", "s", type=TEXT, defined=True)),
        ("upper", [], js("$uppercase($s)", "s", type=TEXT, defined=True)),
        # $trim makes one space of the whitespace inside too.
        ("strip", [], js("$replace($s, /^\\s+|\\s+$/, '')", "s", type=TEXT)),
        (
            "split",
            [],
            js(
                "$trim($s) = '' ? [] : $split($trim($s), ' ')",
                "s",
                CONDITIONAL,
                TEXTS,
            ),
        ),
        ("split", [A], js("$split($s, 'a')", "s", type=TEXTS)),
        ("replace", [A, B], js("$replace($s, 'a', 'b')", "s", type=TEXT)),
        ("replace", [A, B, TWO], js("$replace($s, 'a', 'b', 2)", "s", type=TEXT)),
        ("ljust", [TWO], js("$pad($s, 2)", "s", type=TEXT, defined=True)),
        ("rjust", [TWO, A], js("$pad($s, -2, 'a')", "s", type=TEXT, defined=True)),
        (
            "startswith",
            [A],
            js("$substring($s, 0, 1) = 'a'", "s", COMPARE, BOOL, boolean=True),
        ),
        (
            "endswith",
            [A],
            js("$substring($s, -1, 1) = 'a'", "s", COMPARE, BOOL, boolean=True),
        ),
        ("join", [WORDS], js("$join($ws, $s)", "ws s", type=TEXT, defined=True)),
    ],
)
def test_string_method(name, arguments, expected):
    assert string_method(CALL, name, S, arguments, HERE) == expected


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("upper", [A], "<string>:1:1: upper() is written s.upper()"),
        ("join", [], "<string>:1:1: join() is written sep.join(items)"),
        (
            "split",
            [A, ONE],
            "<string>:1:1: split() is written s.split(sep) or s.split()",
        ),
        ("title", [], "<string>:1:1: title() is written s.title()"),
        # What is wrong with an argument is said where it is written.
        (
            "join",
            [N],
            "<string>:1:3: s is a number; join() takes a list of strings",
        ),
    ],
)
def test_string_method_of_others(name, arguments, expected):
    assert str(string_method(CALL, name, S, arguments, HERE)) == expected


# $split of a text with nothing in it gives one part with nothing in it, and
# split() no part.
@pytest.mark.parametrize(
    ("value", "around", "expected"),
    [
        (
            S,
            HERE,
            js(
                "$trim($s) = '' ? [] : $split($trim($s), ' ')",
                "s",
                CONDITIONAL,
                TEXTS,
            ),
        ),
        # What may change is read once, under a name nothing around it has.
        (
            js("$uuid()", type=TEXT, defined=True, total=True),
            Around({}, ("v",)),
            js(
                "($v_2 := $trim($uuid()); $v_2 = '' ? [] : $split($v_2, ' '))",
                type=TEXTS,
            ),
        ),
    ],
)
def test_words_of(value, around, expected):
    assert words_of(value, around) == expected


@pytest.mark.parametrize(
    ("separator", "expected"),
    [
        (A, js("$split($s, 'a')", "s", type=TEXTS)),
        (X, js("$split($s, $x)", "s x", type=TEXTS)),
    ],
)
def test_split_at(separator, expected):
    assert split_at(NODE, S, separator) == expected


@pytest.mark.parametrize(
    ("separator", "expected"),
    [
        (
            NOTHING,
            (
                "<string>:1:1: split() splits at one character or more; list(s) reads the"
                " text as its characters"
            ),
        )
    ],
)
def test_split_at_nothing(separator, expected):
    assert str(split_at(NODE, S, separator)) == expected


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ([S, A, NOTHING], js("$replace($s, 'a', '')", "s", type=TEXT)),
        ([S, X, B], js("$replace($s, $x, 'b')", "s x", type=TEXT)),
        ([S, A, B, ZERO], js("$replace($s, 'a', 'b', 0)", "s", type=TEXT)),
        ([S, A, B, N], js("$replace($s, 'a', 'b', $n)", "s n", type=TEXT)),
        # A $1 stands for a group after a regular expression alone.
        (
            [S, text(".", "'.'"), text("$1", "'$1'")],
            js("$replace($s, '.', '$1')", "s", type=TEXT),
        ),
    ],
)
def test_replaced(arguments, expected):
    assert replaced(REPLACE, arguments) == expected


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (
            [S, NOTHING, B],
            (
                "<string>:1:11: replace() replaces one character or more; Step Functions"
                " fails on an empty pattern"
            ),
        ),
        (
            [S, A, B, MINUS],
            (
                "<string>:1:21: the count of replace() is a whole number of 0 or more;"
                " leave it out to replace every occurrence"
            ),
        ),
        (
            [S, A, B, HALF],
            (
                "<string>:1:21: the count of replace() is a whole number of 0 or more;"
                " leave it out to replace every occurrence"
            ),
        ),
    ],
)
def test_replaced_of_what_has_none(arguments, expected):
    assert str(replaced(REPLACE, arguments)) == expected


# $pad fills on the left for a width below 0, which leaves a text of Python as
# it is.
@pytest.mark.parametrize(
    ("name", "width", "fill", "expected"),
    [
        ("ljust", TWO, [], js("$pad($s, 2)", "s", type=TEXT, defined=True)),
        ("ljust", ZERO, [], js("$pad($s, 0)", "s", type=TEXT, defined=True)),
        ("rjust", TWO, [], js("$pad($s, -2)", "s", type=TEXT, defined=True)),
        ("ljust", TWO, [A], js("$pad($s, 2, 'a')", "s", type=TEXT, defined=True)),
        ("ljust", TWO, [X], js("$pad($s, 2, $x)", "s x", type=TEXT, defined=True)),
        ("ljust", N, [], js("$pad($s, $max([$n, 0]))", "s n", type=TEXT)),
        ("rjust", N, [A], js("$pad($s, -$max([$n, 0]), 'a')", "s n", type=TEXT)),
        (
            "ljust",
            TWO,
            [text("😀", "'😀'")],
            js("$pad($s, 2, '😀')", "s", type=TEXT, defined=True),
        ),
        ("rjust", ZERO, [], js("$pad($s, 0)", "s", type=TEXT, defined=True)),
    ],
)
def test_padded(name, width, fill, expected):
    assert padded(CALL, name, S, width, fill) == expected


@pytest.mark.parametrize(
    ("width", "fill", "expected"),
    [
        (
            HALF,
            [],
            "<string>:1:3: the width of ljust() is a whole number of 0 or more",
        ),
        (
            MINUS,
            [],
            "<string>:1:3: the width of ljust() is a whole number of 0 or more",
        ),
        (
            TWO,
            [text("ab", "'ab'")],
            "<string>:1:1: ljust() fills with one character",
        ),
        (TWO, [NOTHING], "<string>:1:1: ljust() fills with one character"),
    ],
)
def test_padded_of_what_has_none(width, fill, expected):
    assert str(padded(CALL, "ljust", S, width, fill)) == expected


@pytest.mark.parametrize(
    ("affix", "name", "expected"),
    [
        (
            text("日😀", "'日😀'"),
            "startswith",
            js("$substring($s, 0, 2) = '日😀'", "s", COMPARE, BOOL, boolean=True),
        ),
        (
            text("日😀", "'日😀'"),
            "endswith",
            js("$substring($s, -2, 2) = '日😀'", "s", COMPARE, BOOL, boolean=True),
        ),
        (
            NOTHING,
            "endswith",
            js("$substring($s, 0, 0) = ''", "s", COMPARE, BOOL, boolean=True),
        ),
        (
            X,
            "startswith",
            js(
                "$substring($s, 0, $length($x)) = $x",
                "s x",
                COMPARE,
                BOOL,
                boolean=True,
            ),
        ),
        (
            X,
            "endswith",
            js(
                "$substring($s, $length($s) - $length($x), $length($x)) = $x",
                "s x",
                COMPARE,
                BOOL,
                boolean=True,
            ),
        ),
        # The deployment writes another text for a placeholder.
        (
            text("${A}", "'${A}'"),
            "startswith",
            js(
                "$substring($s, 0, $length('${A}')) = '${A}'",
                "s",
                COMPARE,
                BOOL,
                boolean=True,
            ),
        ),
        (
            js("'{% a'", type=TEXT, defined=True, total=True),
            "startswith",
            js(
                "$substring($s, 0, $length('{% a')) = '{% a'",
                "s",
                COMPARE,
                BOOL,
                boolean=True,
            ),
        ),
    ],
)
def test_compared_affix(affix, name, expected):
    assert compared_affix(S, affix, name) == expected


# $join gives a string as it is, where Python joins its characters.
@pytest.mark.parametrize(
    ("items", "expected"),
    [
        (WORDS, js("$join($ws, 'a')", "ws", type=TEXT, defined=True)),
        (X, js("$join($x, 'a')", "x", type=TEXT, defined=True)),
        (S, js("$join($split($s, ''), 'a')", "s", type=TEXT)),
        (
            js("$x", "x", type=Type(frozenset({ARRAY, STRING}))),
            js("$join($x, 'a')", "x", type=TEXT),
        ),
    ],
)
def test_joined_items(items, expected):
    assert joined_items(NODE, items, A) == expected


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        (N, "<string>:1:1: x is a number; join() takes a list of strings"),
        (P, "<string>:1:1: x is an array | null; join() takes a list of strings"),
    ],
)
def test_joined_items_of_another(items, expected):
    assert str(joined_items(NODE, items, A)) == expected


@pytest.mark.parametrize(
    ("call", "name", "expected"),
    [
        (node("d.keys()"), "keys", "None"),
        (node("d.values()"), "values", "None"),
        (node("d.get(a)"), "get", "None"),
        (node("d.get(a, b)"), "get", "None"),
        (node("d.keys(a)"), "keys", "<string>:1:1: keys() is written d.keys()"),
        (
            node("d.values(k=1)"),
            "values",
            "<string>:1:1: values() is written d.values()",
        ),
        (
            node("d.get()"),
            "get",
            "<string>:1:1: get() is written d.get(key) or d.get(key, default)",
        ),
        (
            node("d.get(a, b, c)"),
            "get",
            "<string>:1:1: get() is written d.get(key) or d.get(key, default)",
        ),
        (
            node("d.get(a, default=b)"),
            "get",
            "<string>:1:1: get() is written d.get(key) or d.get(key, default)",
        ),
        (node("d.pop(a)"), "pop", "<string>:1:1: pop() is written d.pop()"),
    ],
)
def test_dict_arguments(call, name, expected):
    assert str(dict_arguments(call, name)) == expected


@pytest.mark.parametrize(
    ("mapping", "expected"),
    [
        (
            COUNTS,
            js(
                "[$each($d, function($v) { $v })]",
                "d",
                type=NUMS,
                constructor=True,
            ),
        ),
        # Brackets would merge a single list.
        (
            D,
            js(
                "$append([], $each($d, function($v) { $v })[])",
                "d",
                type=LIST,
                constructor=True,
            ),
        ),
        (
            X,
            js(
                "$append([], $each($x, function($v) { $v })[])",
                "x",
                type=LIST,
                constructor=True,
            ),
        ),
    ],
)
def test_values_of(mapping, expected):
    assert values_of(mapping) == expected


@pytest.mark.parametrize(
    ("value", "default", "expected"),
    [
        (
            js("$d.a", "d", type=NUM, total=True),
            NONE,
            js(
                "$exists($d.a) ? $d.a : null",
                "d",
                CONDITIONAL,
                Type(frozenset({NUMBER, NULL})),
                defined=True,
                total=True,
            ),
        ),
        (
            js("$lookup($d, $s)", "d s"),
            js("$v", "v", defined=True, total=True),
            js(
                "($v_2 := $lookup($d, $s); $exists($v_2) ? $v_2 : $v)",
                "d s v",
                defined=True,
            ),
        ),
        (
            MISSING,
            MISSING,
            js("$exists($o.a) ? $o.a : $o.a", "o", CONDITIONAL, total=True),
        ),
    ],
)
def test_or_default(value, default, expected):
    assert or_default(value, default, HERE) == expected


@pytest.mark.parametrize(
    ("mapping", "expected"),
    [
        (COUNTS, js("$lookup($d, $s)", "d s", type=NUM)),
        (X, js("$lookup($x, $s)", "x s")),
    ],
)
def test_looked_up(mapping, expected):
    assert looked_up(mapping, S) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            D,
            js(
                "[$keys($d)]",
                "d",
                type=TEXTS,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        (S, js("$split($s, '')", "s", type=TEXTS)),
        (XS, XS),
    ],
)
def test_listed(value, expected):
    assert listed(NODE, value, "list") == expected


@pytest.mark.parametrize(
    ("value", "name", "expected"),
    [
        (
            N,
            "set",
            "<string>:1:1: x is a number; set() takes a dict, a list or a string",
        ),
        (
            X,
            "list",
            (
                "<string>:1:1: list() depends on the type, so the type of x must be"
                " known; annotate it where it is assigned: x: dict = ..."
            ),
        ),
    ],
)
def test_listed_of_what_is_none(value, name, expected):
    assert str(listed(NODE, value, name)) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("set(v)"), "set"),
        (node("zip(a, b)"), "zip"),
        (node("zip(a, b, c)"), "zip"),
        (node("itertools.batched(v, 2)"), "batched"),
        (node("set()"), None),
        (node("zip(a)"), None),
        (node("zip(a, b, strict=True)"), None),
        (node("itertools.batched(v)"), None),
        (node("batched(v, 2)"), None),
        (node("a.set(v)"), None),
        (node("sorted(v)"), None),
        (node("v"), None),
        (node("set(v, k=1)"), None),
    ],
)
def test_makes_list(expression, expected):
    assert makes_list(expression, IMPORTED) == expected


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (
            TWO,
            js(
                "[$partition($xs, 2)]",
                "xs",
                type=of(ARRAY, items=NUMS),
                constructor=True,
            ),
        ),
        (
            N,
            js(
                "[$partition($xs, $n)]",
                "xs n",
                type=of(ARRAY, items=NUMS),
                constructor=True,
            ),
        ),
    ],
)
def test_batched(size, expected):
    assert batched(NODE, XS, size) == expected


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (
            ZERO,
            (
                "<string>:1:1: the size of itertools.batched() is a whole number of 1 or"
                " more, such as 10"
            ),
        ),
        (
            HALF,
            (
                "<string>:1:1: the size of itertools.batched() is a whole number of 1 or"
                " more, such as 10"
            ),
        ),
        (
            MINUS,
            (
                "<string>:1:1: the size of itertools.batched() is a whole number of 1 or"
                " more, such as 10"
            ),
        ),
    ],
)
def test_batched_by_what_is_no_size(size, expected):
    assert str(batched(NODE, XS, size)) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("s.encode()"), "s"),
        (node("(s + a).encode()"), "s + a"),
        # Any other encoding writes other bytes.
        (node("s.encode('latin-1')"), None),
        (node("s.encode(encoding='utf-8')"), None),
        (node("s.decode()"), None),
        (node("encode()"), None),
        (node("s"), None),
    ],
)
def test_encoded_text(expression, expected):
    assert told(encoded_text(expression)) == expected


# $hash takes the name of the algorithm.
@pytest.mark.parametrize(
    ("digest", "expected"),
    [
        (node("hashlib.md5(s.encode())"), ("MD5", "s")),
        (node("hashlib.sha1(s.encode())"), ("SHA-1", "s")),
        (node("hashlib.sha256((s + a).encode())"), ("SHA-256", "s + a")),
        (node("hashlib.sha384(s.encode())"), ("SHA-384", "s")),
        (node("hashlib.sha512(s.encode())"), ("SHA-512", "s")),
    ],
)
def test_hashed(digest, expected):
    assert told(hashed(CALLED_WITH_NONE, digest, IMPORTED)) == expected


@pytest.mark.parametrize(
    ("call", "digest", "names", "expected"),
    [
        (
            node("f()"),
            node("hashlib.md5(s.encode())"),
            {},
            "<string>:1:1: hashlib is not imported; write import hashlib",
        ),
        (
            node("f(1)"),
            node("hashlib.md5(s.encode())"),
            IMPORTED,
            (
                "<string>:1:1: hexdigest() is written"
                " hashlib.sha256(s.encode()).hexdigest()"
            ),
        ),
        (
            node("f()"),
            node("s"),
            IMPORTED,
            (
                "<string>:1:1: hexdigest() is written"
                " hashlib.sha256(s.encode()).hexdigest()"
            ),
        ),
        (
            node("f()"),
            node("hashlib.md5(s)"),
            IMPORTED,
            (
                "<string>:1:1: hexdigest() is written"
                " hashlib.sha256(s.encode()).hexdigest()"
            ),
        ),
        (
            node("f()"),
            node("hashlib.md5()"),
            IMPORTED,
            (
                "<string>:1:1: hexdigest() is written"
                " hashlib.sha256(s.encode()).hexdigest()"
            ),
        ),
        (
            node("f()"),
            node("hashlib.md5(s.encode(), usedforsecurity=False)"),
            IMPORTED,
            (
                "<string>:1:1: hexdigest() is written"
                " hashlib.sha256(s.encode()).hexdigest()"
            ),
        ),
        (
            node("f()"),
            node("hashlib.blake2b(s.encode())"),
            IMPORTED,
            (
                "<string>:1:1: hexdigest() is written"
                " hashlib.sha256(s.encode()).hexdigest()"
            ),
        ),
        (
            node("f()"),
            node("hashlib.md5(s.encode('latin-1'))"),
            IMPORTED,
            (
                "<string>:1:1: hexdigest() is written"
                " hashlib.sha256(s.encode()).hexdigest()"
            ),
        ),
    ],
)
def test_hashed_of_others(call, digest, names, expected):
    assert str(hashed(call, digest, names)) == expected


@pytest.mark.parametrize(
    ("made", "expected"),
    [
        (
            node("base64.b64encode((s + a).encode())"),
            ("base64encode", "s + a", "encode() is a string method"),
        ),
        (
            node("base64.b64decode(s)"),
            (
                "base64decode",
                "s",
                "b64decode() reads a string: base64.b64decode(s).decode()",
            ),
        ),
    ],
)
def test_coded(made, expected):
    assert told(coded(CALLED_WITH_NONE, made, IMPORTED)) == expected


@pytest.mark.parametrize(
    ("call", "made", "names", "expected"),
    [
        (
            node("f()"),
            node("base64.b64decode(s)"),
            {},
            "<string>:1:1: base64 is not imported; write import base64",
        ),
        (
            node("f('ascii')"),
            node("base64.b64decode(s)"),
            IMPORTED,
            (
                "<string>:1:1: decode() is written base64.b64encode(s.encode()).decode()"
                " or base64.b64decode(s).decode()"
            ),
        ),
        (
            node("f()"),
            node("s"),
            IMPORTED,
            (
                "<string>:1:1: decode() is written base64.b64encode(s.encode()).decode()"
                " or base64.b64decode(s).decode()"
            ),
        ),
        (
            node("f()"),
            node("g(s)"),
            IMPORTED,
            (
                "<string>:1:1: decode() is written base64.b64encode(s.encode()).decode()"
                " or base64.b64decode(s).decode()"
            ),
        ),
        (
            node("f()"),
            node("base64.b64decode()"),
            IMPORTED,
            (
                "<string>:1:1: decode() is written base64.b64encode(s.encode()).decode()"
                " or base64.b64decode(s).decode()"
            ),
        ),
        (
            node("f()"),
            node("base64.b64decode(s, validate=True)"),
            IMPORTED,
            (
                "<string>:1:1: decode() is written base64.b64encode(s.encode()).decode()"
                " or base64.b64decode(s).decode()"
            ),
        ),
        (
            node("f()"),
            node("base64.b64encode(s)"),
            IMPORTED,
            (
                "<string>:1:1: b64encode() is written"
                " base64.b64encode(s.encode()).decode()"
            ),
        ),
    ],
)
def test_coded_of_others(call, made, names, expected):
    assert str(coded(call, made, names)) == expected


@pytest.mark.parametrize(
    ("expression", "names", "expected"),
    [
        (node("uuid.uuid4()"), IMPORTED, True),
        (node("uuid.uuid4()"), {}, False),
        (node("uuid.uuid4(1)"), IMPORTED, False),
        (node("uuid.uuid4(k=1)"), IMPORTED, False),
        (node("uuid.uuid1()"), IMPORTED, False),
        (node("uuid.uuid4"), IMPORTED, False),
    ],
)
def test_is_uuid(expression, names, expected):
    assert is_uuid(expression, names) is expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (node("range(1)"), "None"),
        (node("range(1, 2)"), "None"),
        (node("range(1, 2, 3)"), "None"),
        (
            node("range()"),
            (
                "<string>:1:1: range takes a stop, or a start, a stop and a step:"
                " range(10)"
            ),
        ),
        (
            node("range(1, 2, 3, 4)"),
            (
                "<string>:1:1: range takes a stop, or a start, a stop and a step:"
                " range(10)"
            ),
        ),
        (
            node("range(1, step=2)"),
            (
                "<string>:1:1: range takes a stop, or a start, a stop and a step:"
                " range(10)"
            ),
        ),
    ],
)
def test_range_shape(call, expected):
    assert str(range_shape(call)) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([N], (ZERO, N, 1)),
        ([N, M], (N, M, 1)),
        ([N, M, TWO], (N, M, 2)),
        ([N, M, MINUS], (N, M, -1)),
    ],
)
def test_range_of(values, expected):
    assert range_of(RANGE, values) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (
            [ONE, TWO, ZERO],
            (
                "<string>:1:13: the step of range is a nonzero whole number, such as 2 or"
                " -1"
            ),
        ),
        (
            [ONE, TWO, HALF],
            (
                "<string>:1:13: the step of range is a nonzero whole number, such as 2 or"
                " -1"
            ),
        ),
        (
            [ONE, TWO, YES],
            (
                "<string>:1:13: the step of range is a nonzero whole number, such as 2 or"
                " -1"
            ),
        ),
        (
            [ONE, TWO, N],
            (
                "<string>:1:13: the step of range is a nonzero whole number, such as 2 or"
                " -1"
            ),
        ),
        (
            [],
            (
                "<string>:1:13: the step of range is a nonzero whole number, such as 2 or"
                " -1"
            ),
        ),
        (
            [ONE, TWO, A],
            (
                "<string>:1:13: the step of range is a nonzero whole number, such as 2 or"
                " -1"
            ),
        ),
    ],
)
def test_range_of_no_step(values, expected):
    assert str(range_of(RANGE, values)) == expected


# [a..b] and $range hold their last number, where range() stops before it.
@pytest.mark.parametrize(
    ("start", "stop", "step", "expected"),
    [
        (
            ZERO,
            Expr("10", 10, type=NUM),
            1,
            js("[0..9]", type=NUMS, constructor=True),
        ),
        (ZERO, N, 1, js("[0..$n - 1]", "n", type=NUMS, constructor=True)),
        (
            PICKED,
            N,
            1,
            js("[($t ? $n : $m)..$n - 1]", "t n m", type=NUMS, constructor=True),
        ),
        (
            ZERO,
            N,
            2,
            js("[$range(0, $n - 1, 2)]", "n", type=NUMS, constructor=True),
        ),
        (
            N,
            ZERO,
            -1,
            js("[$range($n, 1, -1)]", "n", type=NUMS, constructor=True),
        ),
        (
            ZERO,
            N,
            -3,
            js("[$range(0, $n + 1, -3)]", "n", type=NUMS, constructor=True),
        ),
        # No number is from 0 to one below it.
        (ZERO, ZERO, 1, js("[0..-1]", type=NUMS, constructor=True)),
        (
            ZERO,
            SUM,
            1,
            js("[0..$n + $m - 1]", "n m", type=NUMS, constructor=True),
        ),
    ],
)
def test_range_list(start, stop, step, expected):
    assert range_list(start, stop, step) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (node("sorted(v)"), (None, False)),
        (node("sorted(v, reverse=True)"), (None, True)),
        (node("sorted(v, reverse=False)"), (None, False)),
        (node("sorted(v, key=k)"), ("k", False)),
        (node("sorted(v, reverse=True, key=k)"), ("k", True)),
    ],
)
def test_sort_options(call, expected):
    assert told(sort_options(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            node("sorted()"),
            "<string>:1:1: sorted() takes one argument: sorted(xs)",
        ),
        (
            node("sorted(v, k)"),
            "<string>:1:1: sorted() takes one argument: sorted(xs)",
        ),
        (
            node("sorted(v, reverse=t)"),
            (
                "<string>:1:19: sorted() takes key= and reverse=True or reverse=False:"
                ' sorted(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("sorted(v, reverse=1)"),
            (
                "<string>:1:19: sorted() takes key= and reverse=True or reverse=False:"
                ' sorted(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("sorted(v, **k)"),
            (
                "<string>:1:13: sorted() takes key= and reverse=True or reverse=False:"
                ' sorted(xs, key=lambda x: x["price"])'
            ),
        ),
    ],
)
def test_sort_options_of_others(call, expected):
    assert str(sort_options(call)) == expected


@pytest.mark.parametrize(
    ("value", "descending", "expected"),
    [
        (XS, False, js("$sort($xs)", "xs", type=NUMS)),
        (WORDS, True, js("$reverse($sort($ws))", "ws", type=TEXTS)),
        (X, False, js("$sort($x)", "x")),
        (L, False, js("$sort($l)", "l", type=LIST)),
    ],
)
def test_in_order(value, descending, expected):
    assert in_order(NODE, value, descending) == expected


# $sort orders numbers alone or strings alone.
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            js("$x", type=of(ARRAY, items=BOOL)),
            (
                "<string>:1:1: the items of x are boolean; sorted() orders numbers or"
                " strings, as JSONata's $sort does"
            ),
        ),
        (
            js("$x", type=of(ARRAY, items=Type(frozenset({NUMBER, STRING})))),
            (
                "<string>:1:1: the items of x are number | string; sorted() orders numbers"
                " or strings, as JSONata's $sort does"
            ),
        ),
    ],
)
def test_in_order_of_others(value, expected):
    assert str(in_order(NODE, value, False)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [(node("max(v, key=k)"), "k"), (node("max(a, b, key=k)"), "k")],
)
def test_extreme_key(call, expected):
    assert told(extreme_key(call, "max")) == expected


@pytest.mark.parametrize(
    ("call", "name", "expected"),
    [
        (
            node("max(key=k)"),
            "max",
            "<string>:1:1: max() is written max(xs) or max(a, b, ...)",
        ),
        (
            node("min(v, default=1)"),
            "min",
            '<string>:1:1: min() takes key=: min(xs, key=lambda x: x["price"])',
        ),
        (
            node("max(v, key=k, default=1)"),
            "max",
            '<string>:1:1: max() takes key=: max(xs, key=lambda x: x["price"])',
        ),
        (
            node("max(v, **k)"),
            "max",
            '<string>:1:1: max() takes key=: max(xs, key=lambda x: x["price"])',
        ),
        (
            node("max(v)"),
            "max",
            '<string>:1:1: max() takes key=: max(xs, key=lambda x: x["price"])',
        ),
    ],
)
def test_extreme_key_of_others(call, name, expected):
    assert str(extreme_key(call, name)) == expected


@pytest.mark.parametrize(("name", "expected"), [("max", True), ("min", False)])
def test_largest_first(name, expected):
    assert largest_first(name) is expected


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (node("lambda y: y"), ("y", "y")),
        (node("lambda item: item['a'] + n"), ("item", "item['a'] + n")),
    ],
)
def test_key_function(key, expected):
    assert told(key_function(key, "sorted")) == expected


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (
            node("len"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda: 1"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda y, z: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda y=1: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda y, *z: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda y, **z: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda y, /: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda *, y: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda *y: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("lambda **y: y"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
        (
            node("f(1)"),
            (
                "<string>:1:1: the key of max() is a lambda of one item:"
                ' max(xs, key=lambda x: x["price"])'
            ),
        ),
    ],
)
def test_key_function_of_others(key, expected):
    assert str(key_function(key, "max")) == expected


@pytest.mark.parametrize(
    ("source", "body", "read", "around", "expected"),
    [
        (XS, node("y"), js("$y"), HERE, ("a", "b")),
        # What the list, the key and the code around them read.
        (js("$a", "a"), node("y"), js("$y"), HERE, ("a_2", "b")),
        (XS, node("y + b"), js("$y"), HERE, ("a", "b_2")),
        (XS, node("y"), js("$y + $a", "a"), HERE, ("a_2", "b")),
        (
            XS,
            node("y + _a"),
            js("$y"),
            Around({"_a": "a"}, ("b", "b_2")),
            ("a_2", "b_3"),
        ),
    ],
)
def test_compared_items(source, body, read, around, expected):
    assert compared_items(source, body, read, around) == expected


# $sort puts the second item first where its function gives true.
@pytest.mark.parametrize(
    ("keys", "descending", "expected"),
    [
        (
            (js("$a.p", type=NUM), js("$b.p", type=NUM)),
            False,
            js("function($a, $b) { $a.p > $b.p }"),
        ),
        (
            (js("$a.p + $n", "n", ADD), js("$b.p + $n", "n", ADD)),
            True,
            js("function($a, $b) { $a.p + $n < $b.p + $n }", "n"),
        ),
    ],
)
def test_comparator(keys, descending, expected):
    assert comparator(ITEMS, keys, NODE, "sorted", descending) == expected


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        (
            (L, L),
            (
                "<string>:1:1: the key of max() is array; JSONata orders numbers and"
                " strings"
            ),
        ),
        (
            (
                js("$a", type=Type(frozenset({NUMBER, NULL}))),
                js("$b", type=Type(frozenset({NUMBER, NULL}))),
            ),
            (
                "<string>:1:1: the key of max() is null | number; JSONata orders numbers"
                " and strings"
            ),
        ),
    ],
)
def test_comparator_of_what_has_no_order(keys, expected):
    assert str(comparator(ITEMS, keys, NODE, "max", False)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (node("'$x > 1'"), "$x > 1"),
        (node("''"), ""),
        (node("'$sum($v[a > 1])'"), "$sum($v[a > 1])"),
        (node("'$contains($s, /(?i)a/)'"), "$contains($s, /(?i)a/)"),
        # What the parser cannot read is left to Step Functions.
        (node("'a ! b'"), "a ! b"),
        (
            node("'$states.context.Execution.Input'"),
            "$states.context.Execution.Input",
        ),
    ],
)
def test_jsonata_text(given, expected):
    assert jsonata_text(CALL, given) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            None,
            (
                "<string>:1:1: jsonata() takes the expression as a string written in the"
                " source, or a name assigned one outside the machine:"
                " jsonata(\"$pad($s, -5, '0')\", s=code)"
            ),
        ),
        (
            node("f'a'"),
            (
                "<string>:1:1: jsonata() takes the expression as a string written in the"
                " source, or a name assigned one outside the machine:"
                " jsonata(\"$pad($s, -5, '0')\", s=code)"
            ),
        ),
        (
            node("'$$.a'"),
            (
                "<string>:1:1: jsonata() reads $$ where Step Functions gives it nothing to"
                " read, which it rejects: pass the value by name and read its variable,"
                ' as jsonata("$v.a", v=value)'
            ),
        ),
        (
            node("'a.b'"),
            (
                "<string>:1:1: jsonata() reads a where Step Functions gives it nothing to"
                " read, which it rejects: pass the value by name and read its variable,"
                ' as jsonata("$v.a", v=value)'
            ),
        ),
        # Step Functions ignores an i after a regular expression.
        (
            node("'$contains($s, /a/i)'"),
            (
                "<string>:1:1: Step Functions ignores the i after /a/; write it inside:"
                " /(?i)a/"
            ),
        ),
        (
            node("'$contains($s, /a(?=b)/)'"),
            (
                "<string>:1:1: Step Functions fails when it matches /a(?=b)/, as it takes"
                " the syntax of RE2 and (?=b is not in it; write the expression without"
                " that"
            ),
        ),
        (
            node("x"),
            (
                "<string>:1:1: jsonata() takes the expression as a string written in the"
                " source, or a name assigned one outside the machine:"
                " jsonata(\"$pad($s, -5, '0')\", s=code)"
            ),
        ),
        (
            node("1"),
            (
                "<string>:1:1: jsonata() takes the expression as a string written in the"
                " source, or a name assigned one outside the machine:"
                " jsonata(\"$pad($s, -5, '0')\", s=code)"
            ),
        ),
        (
            node("b'a'"),
            (
                "<string>:1:1: jsonata() takes the expression as a string written in the"
                " source, or a name assigned one outside the machine:"
                " jsonata(\"$pad($s, -5, '0')\", s=code)"
            ),
        ),
        (
            node("'$'"),
            (
                "<string>:1:1: jsonata() reads $ where Step Functions gives it nothing to"
                " read, which it rejects: pass the value by name and read its variable,"
                ' as jsonata("$v.a", v=value)'
            ),
        ),
        (
            node("'[a]'"),
            (
                "<string>:1:1: jsonata() reads a where Step Functions gives it nothing to"
                " read, which it rejects: pass the value by name and read its variable,"
                ' as jsonata("$v.a", v=value)'
            ),
        ),
        (
            node("'/a(?<=a)/'"),
            (
                "<string>:1:1: Step Functions fails when it matches /a(?<=a)/, as it takes"
                " the syntax of RE2 and (?<= is not in it; write the expression without"
                " that"
            ),
        ),
    ],
)
def test_jsonata_text_of_what_is_none(given, expected):
    assert str(jsonata_text(CALL, given)) == expected


@pytest.mark.parametrize(
    ("keyword", "expected"),
    [(called("f(s=n)").keywords[0], "s"), (called("f(日本=n)").keywords[0], "日本")],
)
def test_jsonata_name(keyword, expected):
    assert jsonata_name(keyword) == expected


@pytest.mark.parametrize(
    ("keyword", "expected"),
    [
        (
            called("f(sum=n)").keywords[0],
            "<string>:1:3: sum would hide $sum in the expression; choose another name",
        ),
        (
            called("f(partition=n)").keywords[0],
            (
                "<string>:1:3: partition would hide $partition in the expression; choose"
                " another name"
            ),
        ),
        (
            called("f(states=n)").keywords[0],
            (
                "<string>:1:3: states would hide $states in the expression; choose another"
                " name"
            ),
        ),
        (
            called("f(**d)").keywords[0],
            (
                "<string>:1:5: jsonata() takes each value by its name:"
                " jsonata(\"$pad($s, -5, '0')\", s=code)"
            ),
        ),
    ],
)
def test_jsonata_name_of_none(keyword, expected):
    assert str(jsonata_name(keyword)) == expected


@pytest.mark.parametrize(
    ("value", "bound", "spellings", "expected"),
    [
        (N, [], {}, "None"),
        (N, ["m"], {}, "None"),
        (
            SUM,
            ["x", "m", "n"],
            {},
            (
                "<string>:1:5: z reads m, which jsonata() binds before it; give the value"
                " to bind another name"
            ),
        ),
        # Under the name of the definition.
        (N, ["n"], {"n": "n_val"}, "None"),
        (
            N,
            ["n_val"],
            {"n": "n_val"},
            (
                "<string>:1:5: z reads n_val, which jsonata() binds before it; give the"
                " value to bind another name"
            ),
        ),
    ],
)
def test_bound_before(value, bound, spellings, expected):
    assert str(bound_before(KEYWORD, value, bound, spellings)) == expected


@pytest.mark.parametrize(
    ("written", "bound", "variables", "around", "expected"),
    [
        ("1", [], {"n"}, HERE, frozenset()),
        ("$n + $d.a", [], {"n", "d"}, HERE, frozenset({"n", "d"})),
        ("$n + $x", ["x"], {"n"}, HERE, frozenset({"n"})),
        ("$x + 1", ["x"], {"x"}, HERE, frozenset()),
        # What a comprehension around it binds is no variable.
        ("$n + $i", [], {"n"}, Around({}, ("i",)), frozenset({"n"})),
        # A variable that is renamed is read under its new name alone.
        (
            "$count_val + $count($n)",
            [],
            {"count", "n"},
            Around({"count": "count_val"}),
            frozenset({"count", "n"}),
        ),
        (
            "$count($n)",
            [],
            {"count", "n"},
            Around({"count": "count_val"}),
            frozenset({"n"}),
        ),
        ("$日本", [], set(), HERE, frozenset({"日本"})),
        # The functions count as variables where the text is not settled.
        ("$sum($n)", [], {"n"}, HERE, frozenset({"n", "sum"})),
    ],
)
def test_read_by_hand(written, bound, variables, around, expected):
    assert read_by_hand(written, bound, variables, around) == expected


@pytest.mark.parametrize(
    ("written", "values", "reads", "expected"),
    [
        ("$n or 1", [], frozenset({"n"}), js("$n or 1", "n", WRITTEN)),
        (
            "$v & $w & $q",
            [("v", N), ("w", SUM)],
            frozenset({"q"}),
            js("($v := $n; $w := ($n + $m); $v & $w & $q)", "n m q"),
        ),
    ],
)
def test_jsonata_value(written, values, reads, expected):
    assert jsonata_value(written, values, reads) == expected


@pytest.mark.parametrize(
    ("call", "name", "expected"),
    [
        (node("sum(x for x in xs if x)"), "sum", "sum([x for x in xs if x])"),
        (node("max(x for x in xs)"), "max", "max([x for x in xs])"),
        (node("min(x for x in xs)"), "min", "min([x for x in xs])"),
        (node("list(x for x in xs)"), "list", "list([x for x in xs])"),
        (
            node("sorted((x for x in xs), key=k)"),
            "sorted",
            "sorted([x for x in xs], key=k)",
        ),
        (node("sum(xs)"), "sum", "sum(xs)"),
        (node("sum()"), "sum", "sum()"),
        (node("max((x for x in xs), 1)"), "max", "max((x for x in xs), 1)"),
        # any() and all() stop at the item that decides them.
        (node("any(x for x in xs)"), "any", "any((x for x in xs))"),
    ],
)
def test_consumed(call, name, expected):
    assert told(consumed(call, name)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            node("fact(n - 1)"),
            (
                "<string>:1:1: fact() calls itself, and its body would be written here"
                " without end; write the repetition as a loop"
            ),
        )
    ],
)
def test_inlined_again(call, expected):
    assert str(inlined_again(call, "fact")) == expected
