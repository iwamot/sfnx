import ast
import symtable

import pytest

from sfnx.functions_logic import (
    among,
    annotate,
    appending,
    assigned_names,
    called_directly,
    called_function,
    calls_itself,
    calls_state,
    changed_names,
    defined_functions,
    function_in,
    given_arguments,
    global_names,
    globals_in,
    is_range,
    key_assigned,
    local_names,
    makes_state,
    makes_states,
    module_reads,
    names_of,
    on_some_paths,
    only_return,
    own_names,
    passed_function,
    path_of,
    plain_problem,
    renamed,
    replaced_names,
    replaces,
    statements_in,
    stored,
    undefined,
    unread,
    with_names,
)
from sfnx.jsontypes_logic import NUMBER, STRING, of
from sfnx.module_logic import Module
from tests.tables import called, function, line, lines, node, told

NAMES = {
    "task": "sfnx.task",
    "wait": "sfnx.wait",
    "parallel": "sfnx.parallel",
    "aws": "sfnx.aws",
    "sfnx": "sfnx",
}
ITSELF = (
    "calls itself, and its body would be written here without end; write the "
    "repetition as a loop"
)
GLOBAL = (
    "global is not supported; return the value and assign it where the function is "
    "called"
)
NONLOCAL = (
    "nonlocal is not supported; return the value and assign it where the function is "
    "called"
)

SENDING = ["send"]
PARTIAL = ["other"]
NONE_RUN: list[ast.FunctionDef] = []
RENAMING = {"a": "n", "b": "m"}
INDENTED = called("g(f)").args[0]
PLAIN_ONLY = "<string>:1:1: a function for parallel takes plain parameters only"

SEND = function("def send(x, note='hi'):\n    return x")
LATE = function("\n\ndef late():\n    return 1")
READS = function("def reads(x):\n    return x * RATE + LIMIT")
DECORATED = function("@cache\ndef kept():\n    return 1")


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("sfnx.task", True),
        ("sfnx.activity", True),
        ("sfnx.parallel", True),
        ("sfnx.inline_map", True),
        ("sfnx.distributed_map", True),
        ("sfnx.wait", False),
        ("sfnx.context", False),
        ("sfnx.aws.sdk.s3.get_object", True),
        ("sfnx.aws.optimized.sqs.send_message", True),
        # An error class of a service is raised by an operation, and calls none.
        ("sfnx.aws.sdk.s3.errors.NoSuchKeyException", False),
        ("task", False),
        ("json.loads", False),
        (None, False),
        ("sfnx.aws.sdk.errors.start_job", True),
    ],
)
def test_makes_state(target, expected):
    assert makes_state(target) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (node("task(ARN)"), True),
        (node("sfnx.task(ARN)"), True),
        (node("aws.sdk.s3.get_object(Bucket='b')"), True),
        (node("wait(1)"), True),
        (node("task"), False),
        (node("len(xs)"), False),
        # The call is inside.
        (node("task(ARN)['a']"), False),
    ],
)
def test_calls_state(value, expected):
    assert calls_state(value, NAMES) is expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (line("send(1)"), "send(1)"),
        (line("x = send(1)"), "send(1)"),
        (line("x = send(1)['a'][0]"), "send(1)"),
        (line("x: int = send(1)"), "send(1)"),
        (line("x: int"), None),
        (line("a, b = send(1)"), "send(1)"),
        (line("a = b = send(1)"), None),
        (line("x += send(1)"), None),
        (line("x = send(1) + 1"), None),
        (line("x = send(1).a"), None),
        (line("x = other(1)"), None),
        (line("x = m.send(1)"), None),
        (line("if send(1): pass"), None),
        (line("return send(1)"), "send(1)"),
        (line("d['k'] = send(1)"), "send(1)"),
        (line("send(1)(2)"), None),
        (line("send"), None),
        (line("return"), None),
        (line("x = [send(1)]"), None),
    ],
)
def test_called_directly(statement, expected):
    assert told(called_directly(statement, SENDING)) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (function("def f():\n    return send(1)['a']"), "send(1)"),
        (function("def f():\n    return"), None),
    ],
)
def test_called_directly_returned(code, expected):
    assert told(called_directly(code.body[0], SENDING)) == expected


OUTER = function("def outer():\n    y = 1\n    global y")
HERE = {"send": SEND, "twice": LATE}
MODULE = {"reads": READS, "kept": DECORATED, "twice": SEND, "outer": OUTER}


@pytest.mark.parametrize(
    ("call", "partial", "running", "variables", "expected"),
    [
        (called("send(1)"), [], [], set(), "def send(x, note='hi'):\n    return x"),
        # One defined here hides one of the module.
        (called("twice()"), [], [], set(), "def late():\n    return 1"),
        # Defined again on some paths, as it was here before.
        (
            called("send(1)"),
            ["send"],
            [],
            {"x"},
            "def send(x, note='hi'):\n    return x",
        ),
        (
            called("reads(1)"),
            [],
            [],
            {"x", "rate"},
            "def reads(x):\n    return x * RATE + LIMIT",
        ),
    ],
)
def test_called_function(call, partial, running, variables, expected):
    found = called_function(call, HERE, MODULE, partial, running, variables)
    assert told(found) == expected


@pytest.mark.parametrize(
    ("call", "partial", "running", "variables", "expected"),
    [
        (
            called("other(1)"),
            ["other"],
            [],
            set(),
            (
                "<string>:1:1: other is not defined the same way on every path to here; "
                "define the function once, before the if, loop or try"
            ),
        ),
        (
            called("nowhere(1)"),
            [],
            [],
            set(),
            (
                "<string>:1:1: nowhere is not a function defined here; define it with "
                "def nowhere(...):"
            ),
        ),
        (called("send(1)"), [], ["send"], set(), f"<string>:1:1: send() {ITSELF}"),
        (
            called("kept()"),
            [],
            [],
            set(),
            (
                "<string>:1:1: kept() has decorators, and a function called directly "
                "takes none; remove them"
            ),
        ),
        (
            called("outer()"),
            [],
            [],
            set(),
            f"<string>:3:5: {GLOBAL}",
        ),
        # The first of the names both have.
        (
            called("reads(1)"),
            [],
            [],
            {"RATE", "LIMIT"},
            (
                "<string>:1:1: reads() reads LIMIT of the module, and LIMIT is a "
                "variable here too; rename the variable"
            ),
        ),
    ],
)
def test_called_function_refused(call, partial, running, variables, expected):
    found = called_function(call, HERE, MODULE, partial, running, variables)
    assert str(found) == expected


@pytest.mark.parametrize(
    ("expected"),
    [
        (
            "<string>:1:3: f is not defined the same way on every path to here; define "
            "the function once, before the if, loop or try"
        )
    ],
)
def test_on_some_paths(expected):
    assert str(on_some_paths("f", INDENTED)) == expected


@pytest.mark.parametrize(
    ("expected"),
    ["<string>:1:3: f is not a function defined here; define it with def f(...):"],
)
def test_undefined(expected):
    assert str(undefined("f", INDENTED)) == expected


@pytest.mark.parametrize(("expected"), [f"<string>:1:3: f() {ITSELF}"])
def test_calls_itself(expected):
    assert str(calls_itself("f", INDENTED)) == expected


@pytest.mark.parametrize(
    ("given", "others", "expected"),
    [
        (SEND, [LATE, SEND], True),
        # A copy of it, whose names are changed.
        (SEND, [function("def other():\n    pass")], True),
        (SEND, [LATE], False),
        (SEND, [], False),
    ],
)
def test_among(given, others, expected):
    assert among(given, others) is expected


PLAIN = function("\n\n\ndef plain(a, b):\n    return a")
PASSED = {"plain": PLAIN, "late": LATE}
DEFAULTS = {"plain": LATE, "send": SEND, "kept": DECORATED}


@pytest.mark.parametrize(
    ("given", "partial", "expected"),
    [
        (node("plain"), [], ("def plain(a, b):\n    return a", True)),
        # Defined here, whatever another path defines.
        (node("late"), ["late"], ("def late():\n    return 1", True)),
    ],
)
def test_passed_function(given, partial, expected):
    found = passed_function(given, "parallel", PASSED, DEFAULTS, partial, NONE_RUN)
    assert told(found) == expected


@pytest.mark.parametrize(
    ("given", "module", "running", "expected"),
    [
        (
            node("lambda: 1"),
            {},
            [],
            "<string>:1:1: pass the function by name: parallel(charge, ...)",
        ),
        (
            node("other"),
            {},
            [],
            (
                "<string>:1:1: other is not defined the same way on every path to here; "
                "define the function once, before the if, loop or try"
            ),
        ),
        (
            node("nowhere"),
            {},
            [],
            (
                "<string>:1:1: nowhere is not a function defined here; define it with "
                "def nowhere(...):"
            ),
        ),
        # It runs around the call already.
        (node("late"), {}, [PLAIN, LATE], f"<string>:1:1: late() {ITSELF}"),
        (
            node("f"),
            {"f": DECORATED},
            [],
            "<string>:2:1: a function for parallel takes no decorators; remove them",
        ),
        (node("f"), {"f": SEND}, [], PLAIN_ONLY),
        (node("f"), {"f": function("def f(a, /): pass")}, [], PLAIN_ONLY),
        (node("f"), {"f": function("def f(*a): pass")}, [], PLAIN_ONLY),
        (node("f"), {"f": function("def f(*, a): pass")}, [], PLAIN_ONLY),
        (node("f"), {"f": function("def f(**a): pass")}, [], PLAIN_ONLY),
    ],
)
def test_passed_function_refused(given, module, running, expected):
    found = passed_function(given, "parallel", PASSED, module, PARTIAL, running)
    assert str(found) == expected


CALLERS = {
    "plain": PLAIN,
    "calls": function("def calls():\n    x = task(ARN)\n    return x"),
    "through": function("def through():\n    return calls()"),
    "round": function("def round():\n    return around()"),
    "around": function("def around():\n    return round()"),
}


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (function("def f():\n    return task(ARN)"), True),
        (function("def f():\n    if a:\n        return [parallel(g)]"), True),
        (function("def f():\n    return through()"), True),
        (function("def f():\n    return plain(1, 2)"), False),
        (function("def f():\n    return unknown()"), False),
        # Two functions that call each other.
        (function("def f():\n    return round()"), False),
        # wait() has no result; the call is none of a state with one.
        (function("def f():\n    wait(1)"), False),
    ],
)
def test_makes_states(given, expected):
    assert makes_states(given, NAMES, CALLERS) is expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (called("a(b.a, c)"), "n(m.a, c)"),
        (
            function("def a(a: a, *b: int) -> str:\n    return a + b"),
            "def a(n: a, *m: int) -> str:\n    return n + m",
        ),
        # The annotation of a variable is read in the function.
        (line("a: b = 1"), "n: m = 1"),
        (line("import a"), "import a"),
        (line("x = 'a'"), "x = 'a'"),
        (
            line("try:\n    pass\nexcept a as b:\n    raise b"),
            "try:\n    pass\nexcept n as m:\n    raise m",
        ),
    ],
)
def test_with_names(given, expected):
    assert ast.unparse(with_names(given, RENAMING)) == expected


@pytest.mark.parametrize(
    ("statements", "expected"),
    [
        (
            lines(
                "a = b + a.b\ntry:\n    a += 1\nexcept E as a:\n    c = a\n"
                "ys = [a for a in b]\nf = lambda a: a"
            ),
            [
                "n = m + n.b",
                "try:\n    n += 1\nexcept E as n:\n    c = n",
                "ys = [n for n in m]",
                "f = lambda n: n",
            ],
        ),
        # Two that change places, and a keyword, which is no name read.
        (lines("f(a=a)\na, m = m, a"), ["f(a=n)", "n, m = (m, n)"]),
        (
            lines("try:\n    pass\nexcept E:\n    a = 1"),
            ["try:\n    pass\nexcept E:\n    n = 1"],
        ),
        ([], []),
    ],
)
def test_renamed(statements, expected):
    assert told(renamed(statements, RENAMING)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function(
                "def f(x, *xs):\n    y = 1\n    for z in x: pass\n"
                "    zs = [w for w in x]\n    print(RATE)\n"
                "    try: pass\n    except E as e: pass"
            ),
            {"x", "xs", "y", "z", "zs", "w", "e"},
        ),
        (function("def f():\n    pass"), set()),
        (function("def f():\n    global y"), set()),
    ],
)
def test_local_names(given, expected):
    assert local_names(given) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (function("def f():\n    y = 1\n    global y"), f"<string>:3:5: {GLOBAL}"),
        (
            function("@cache\ndef f(x):\n    from os import *"),
            "<string>:2:1: import * only allowed at module level",
        ),
    ],
)
def test_local_names_refused(given, expected):
    assert str(local_names(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def f(x):\n    return x"),
            "<Function SymbolTable for f in <function>>",
        ),
        # Python makes a scope of its own for type parameters and annotations.
        (
            function("def f[T](x: T) -> T:\n    return x"),
            "<Function SymbolTable for f in <function>>",
        ),
    ],
)
def test_names_of(given, expected):
    assert repr(names_of(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def f():\n    def g():\n        nonlocal y"),
            f"<string>:3:9: {NONLOCAL}",
        ),
        (
            function("def f():\n    return " + "-" * 5000 + "x"),
            "<string>:1:1: f is nested deeper than Python reads; split it",
        ),
    ],
)
def test_names_of_refused(given, expected):
    assert str(names_of(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        # The first of two, wherever the walk of the tree finds them.
        (
            function("def f():\n    if a:\n        global x\n    nonlocal y"),
            f"<string>:3:9: {GLOBAL}",
        ),
        (function("def f():\n    nonlocal y; global x"), f"<string>:2:5: {NONLOCAL}"),
        (function("def f():\n    pass"), "<string>:1:1: what Python says"),
    ],
)
def test_unread(given, expected):
    assert str(unread(given, "what Python says")) == expected


SCOPES = symtable.symtable(
    "def f[T](x: int):\n    def g(): pass\n    return x\nclass C: pass",
    "<test>",
    "exec",
)
NOTHING_READ = symtable.symtable("def f():\n    pass", "<test>", "exec")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("f", "<Function SymbolTable for f in <test>>"),
        ("g", "<Function SymbolTable for g in <test>>"),
        # A class is no function.
        ("C", "None"),
        ("h", "None"),
    ],
)
def test_function_in(name, expected):
    assert repr(function_in(SCOPES.get_children(), name)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (function("def f():\n    return x + 1"), "x + 1"),
        (function("def f():\n    '''Why.'''\n    return x"), "x"),
        (function("def f():\n    return"), None),
        (function("def f():\n    '''Why.'''"), None),
        (function("def f():\n    y = x\n    return y"), None),
        (function("def f():\n    pass"), None),
    ],
)
def test_only_return(given, expected):
    assert told(only_return(given)) == expected


CALL = called("f()")
ONLY_PLAIN = (
    "a function called directly takes plain parameters, with or without defaults; f "
    "has others"
)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (function("def f(a, b=1):\n    return [g(x) for x in a]"), "None"),
        (
            function("\n@cache\ndef f(): pass"),
            (
                "<string>:1:1: f() has decorators, and a function called directly takes "
                "none; remove them"
            ),
        ),
        (function("\ndef f(a, /): pass"), f"<string>:2:1: {ONLY_PLAIN}"),
        (function("\ndef f(*a): pass"), f"<string>:2:1: {ONLY_PLAIN}"),
        (function("\ndef f(*, a): pass"), f"<string>:2:1: {ONLY_PLAIN}"),
        (function("\ndef f(**a): pass"), f"<string>:2:1: {ONLY_PLAIN}"),
        (
            function("def f():\n    if a:\n        def g(): pass"),
            (
                "<string>:3:9: g is defined inside f, which is called directly; define "
                "it outside f"
            ),
        ),
    ],
)
def test_plain_problem(given, expected):
    assert str(plain_problem(given, CALL)) == expected


TAKES = function("def f(a, b, c=3, d=4): pass")


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("f(1, 2)"), {"a": "1", "b": "2", "c": "3", "d": "4"}),
        (called("f(1, 2, 5)"), {"a": "1", "b": "2", "c": "5", "d": "4"}),
        (called("f(1, d=x, b=y)"), {"a": "1", "d": "x", "b": "y", "c": "3"}),
    ],
)
def test_given_arguments(call, expected):
    assert told(given_arguments(TAKES, call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("f(1, 2, 3, 4, 5)"), "<string>:1:15: f() takes 4 arguments"),
        (called("f(1, 2, x=5)"), "<string>:1:9: f() has no parameter x"),
        (
            called("f(1, **x)"),
            "<string>:1:6: f() has no parameter to unpack into",
        ),
        (called("f(1, 2, a=5)"), "<string>:1:9: a is given twice to f()"),
        (called("f(1)"), "<string>:1:1: f() needs b"),
        (called("f(b=1)"), "<string>:1:1: f() needs a"),
    ],
)
def test_given_arguments_refused(call, expected):
    assert str(given_arguments(TAKES, call)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        # A default is read outside the function, whatever its names are.
        (
            function("def f(x=x, y=RATE):\n    z = LIMIT\n    return x + z"),
            {"x", "RATE", "LIMIT"},
        ),
        (function("def f(x, y=1):\n    return x + y"), set()),
    ],
)
def test_module_reads(given, expected):
    assert module_reads(given) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def f():\n    y = 1\n    global y"),
            f"<string>:3:5: {GLOBAL}",
        ),
        (
            function("def f(x=" + "-" * 5000 + "y):\n    pass"),
            "<string>:1:1: f is nested deeper than Python reads; split it",
        ),
    ],
)
def test_module_reads_refused(given, expected):
    assert str(module_reads(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function(
                "def f(x):\n    y = RATE\n"
                "    return sorted([z * a for z in x], key=lambda v: v + b + y)"
            ),
            {"RATE", "sorted", "a", "b"},
        ),
        (function("def f(x):\n    return x"), set()),
        # What a function inside reads of the one around it is not the module's.
        (function("def f(x):\n    def g(): return x + c\n    return g()"), {"c"}),
    ],
)
def test_global_names(given, expected):
    assert global_names(given) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def f():\n    y = 1\n    global y"),
            f"<string>:3:5: {GLOBAL}",
        )
    ],
)
def test_global_names_refused(given, expected):
    assert str(global_names(given)) == expected


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (
            symtable.symtable(
                "def f(x):\n    return [a for _ in x] + b", "<test>", "exec"
            ).get_children()[-1],
            {"a", "b"},
        ),
        (NOTHING_READ.get_children()[-1], set()),
    ],
)
def test_globals_in(scope, expected):
    assert globals_in(scope) == expected


@pytest.mark.parametrize(
    ("loop", "expected"),
    [
        (line("for i in range(3): pass"), True),
        (line("for i in range: pass"), False),
        (line("for i in xs: pass"), False),
        (line("for i in m.range(3): pass"), False),
        (line("for i in enumerate(xs): pass"), False),
    ],
)
def test_is_range(loop, expected):
    assert is_range(loop) is expected


@pytest.mark.parametrize(
    ("statements", "expected"),
    [
        (lines("a = 1\nb: int = 2\nc += 3\n[d, (e, *g)] = xs"), {*"abcdeg"}),
        # What changes a list or a dict in place assigns no name.
        (lines("a['b'] = c\nd.e = 1\nxs.append(1)"), set()),
        (lines("a = [b for b in c]\nd = (e := f)"), {"a", "d", "e"}),
        (
            lines("if a:\n    b = 1\nelif c:\n    d = 1\nelse:\n    e = 1"),
            {"b", "d", "e"},
        ),
        (
            lines("while (a := f()):\n    b = 1\nelse:\n    c = 1"),
            {"a", "b", "c"},
        ),
        # The variable of a range is counted; that of a list is an expression.
        (lines("for i in range(3):\n    a = i\nelse:\n    b = 1"), {"i", "a", "b"}),
        (lines("for x in xs:\n    a = x\nelse:\n    b = 1"), {"a", "b"}),
        (lines("for i, x in enumerate(xs):\n    a = x"), {"i", "a"}),
        (lines("for p in enumerate(xs):\n    a = p"), {"a"}),
        (
            lines(
                "try:\n    a = 1\nexcept E as b:\n    c = 1\nexcept F:\n    d = 1\n"
                "else:\n    e = 1\nfinally:\n    g = 1"
            ),
            {*"abcdeg"},
        ),
        (lines("for () in enumerate(xs): pass"), set()),
        (lines("with f() as a:\n    b = 1"), {"a", "b"}),
        (
            lines(
                "def f():\n    a = 1\nasync def g():\n    b = 1\nclass C:\n    c = 1"
            ),
            set(),
        ),
        ([], set()),
    ],
)
def test_assigned_names(statements, expected):
    assert assigned_names(statements) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (node("a + b"), set()),
        (node("[(a := 1), b, {'c': (d := 2)}]"), {"a", "d"}),
        # := in a comprehension assigns outside it.
        (node("[(a := b) for b in (c := d) if (e := b)]"), {"a", "c", "e"}),
        (node("{b: a for a, b in c}"), set()),
    ],
)
def test_stored(given, expected):
    assert stored(given) == expected


@pytest.mark.parametrize(
    ("statements", "expected"),
    [
        (lines("def f():\n    def g(): pass\nx = 1"), {"f"}),
        (
            lines(
                "if a:\n    def f(): pass\nelse:\n    def g(): pass\n"
                "for x in xs:\n    def h(): pass\n"
                "try:\n    def i(): pass\nexcept E:\n    def j(): pass"
            ),
            {"f", "g", "h", "i", "j"},
        ),
        ([], set()),
    ],
)
def test_defined_functions(statements, expected):
    assert defined_functions(statements) == expected


CONTEXT = Module({}, {}, {}, {}, frozenset(), {}, {}, {"Order": of("dict")}, {}, {})


@pytest.mark.parametrize(
    ("given", "announced", "expected"),
    [
        (node("int"), None, of(NUMBER)),
        (node("int"), of(STRING), of(NUMBER)),
        (node("Order"), None, of("dict")),
        (None, of(STRING), of(STRING)),
        (None, None, None),
    ],
)
def test_annotate(given, announced, expected):
    assert annotate(given, CONTEXT, announced) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            node("list[Other]"),
            (
                "<string>:1:6: annotate with float, str, bool, list, dict, None, list[X], "
                "dict[str, X], a union such as str | None, or a TypedDict class of this "
                "module"
            ),
        )
    ],
)
def test_annotate_refused(given, expected):
    assert str(annotate(given, CONTEXT)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (line("xs.append(x + 1)"), ("xs", "x + 1")),
        (line("xs.append()"), None),
        (line("xs.append(1, 2)"), None),
        (line("xs.append(*ys)"), None),
        (line("xs.append(1, a=2)"), None),
        (line("xs.extend(ys)"), None),
        (line("a.xs.append(1)"), None),
        (line("append(1)"), None),
        (line("y = xs.append(1)"), None),
        (line("xs"), None),
        (None, None),
    ],
)
def test_appending(statement, expected):
    assert told(appending(statement)) == expected


@pytest.mark.parametrize(
    ("statements", "expected"),
    [
        (lines("a = 1\nb()"), ["a = 1", "b()"]),
        (
            lines("if a:\n    b\nelse:\n    while c:\n        d"),
            [
                "if a:\n    b\nelse:\n    while c:\n        d",
                "b",
                "while c:\n    d",
                "d",
            ],
        ),
        (
            lines("try:\n    a\nexcept E:\n    b\nfinally:\n    c"),
            ["try:\n    a\nexcept E:\n    b\nfinally:\n    c", "a", "b", "c"],
        ),
        (
            lines("def f():\n    a\nclass C:\n    b"),
            ["def f():\n    a", "class C:\n    b"],
        ),
        ([], []),
    ],
)
def test_statements_in(statements, expected):
    assert told(statements_in(statements)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (line("a = b"), {"a"}),
        (line("if (a := b):\n    c = 1"), {"a"}),
        (line("for i in range(3):\n    a = 1"), {"i"}),
        (line("for x in xs:\n    a = 1"), set()),
        (line("for i, x in enumerate(xs):\n    a = 1"), {"i"}),
        (line("try:\n    a = 1\nexcept E as b:\n    c = 1"), {"b"}),
        (line("def f():\n    a = 1"), set()),
        (line("xs.append(1)"), set()),
    ],
)
def test_own_names(statement, expected):
    assert own_names(statement) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("d"), ("d",)),
        (node("d['a']['b']"), ("d", "a", "b")),
        (node("d[k]"), ()),
        (node("d['a'][0]"), ()),
        (node("d.a"), ()),
        (node("f()['a']"), ()),
        (node("sorted(d)"), ()),
    ],
)
def test_path_of(written, expected):
    assert path_of(written) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (line("d['a'] = 1"), ("d", "a")),
        (line("d['a']['b'] += 1"), ("d", "a", "b")),
        (line("d[k] = 1"), ()),
        (line("d = 1"), ()),
        (line("d += 1"), ()),
        (line("d['a'] = d['b'] = 1"), ()),
        (line("f(d['a'])"), ()),
    ],
)
def test_key_assigned(statement, expected):
    assert key_assigned(statement) == expected


@pytest.mark.parametrize(
    ("statements", "expected"),
    [
        (
            lines("a = 1\nif c:\n    b['k'] = 2\nelse:\n    xs.append(3)"),
            {"a", "b", "xs"},
        ),
        (lines("d['a']['b'] += 1"), {"d"}),
        (lines("def f():\n    xs.append(1)"), set()),
        (lines("f(xs)\nxs.count(1)"), set()),
        ([], set()),
    ],
)
def test_changed_names(statements, expected):
    assert changed_names(statements) == expected


# In Python, a loop over a list goes on over what the body adds to it, and one
# over a value worked out from the list, or over a list the name no longer holds,
# does not.
@pytest.mark.parametrize(
    ("source", "statements", "expected"),
    [
        (node("xs"), lines("xs.append(1)\nn = 1"), {"n"}),
        (node("xs"), lines("xs += [1]"), set()),
        (node("xs"), lines("xs = xs + [1]"), {"xs"}),
        (node("xs"), lines("xs.append(1)\nif a:\n    xs = []"), {"xs"}),
        (node("sorted(xs)"), lines("xs.append(1)"), {"xs"}),
        (node("range(len(xs))"), lines("xs.append(1)"), {"xs"}),
        (node("d"), lines("d['a'] = 1"), set()),
        (node("d['a']"), lines("d['b'] = 1"), set()),
        (node("d['a']"), lines("d['a'] = 1"), {"d"}),
        (node("d['a']['b']"), lines("d['a'] = 1"), {"d"}),
        (node("d['a']"), lines("d['a'] += [1]"), set()),
        (node("d['a']"), lines("d = {}"), {"d"}),
    ],
)
def test_replaced_names(source, statements, expected):
    assert replaced_names(source, statements) == expected


@pytest.mark.parametrize(
    ("statement", "path", "expected"),
    [
        (line("xs = 1"), ("xs",), True),
        (line("xs += [1]"), ("xs",), False),
        (line("xs.append(1)"), ("xs",), False),
        (line("ys = 1"), ("xs",), False),
        (line("d['a'] = 1"), ("d",), False),
        (line("d['a'] = 1"), ("d", "a"), True),
        (line("d['a'] = 1"), ("d", "a", "b"), True),
        (line("d['a']['b'] = 1"), ("d", "a"), False),
        (line("d['a'] += [1]"), ("d", "a"), False),
        (line("d['a'] |= {}"), ("d", "a", "b"), True),
        (line("d |= {}"), ("d", "a"), True),
        (line("xs = 1"), (), False),
        (line("xs += [1]"), (), False),
    ],
)
def test_replaces(statement, path, expected):
    assert replaces(statement, path) is expected
