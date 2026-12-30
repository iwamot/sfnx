import ast

import pytest

from sfnx.statements_logic import (
    alone,
    appended_copy,
    as_assignment,
    assigned_as,
    augmented,
    branches,
    called_as,
    called_by_name,
    can_be_named,
    changed_copy,
    changing_call,
    comments_inside,
    conditional_assignment,
    flags,
    ids,
    if_chain,
    is_text,
    names_unpacked,
    naming_problem,
    new_value,
    not_compiled,
    only_target,
    several_assigned,
    unnamed,
    unreached,
    unsupported,
    values_unpacked,
    variable_declared,
)
from tests.tables import called, dumped, function, line, lines, node, told, written

NAMES = {"task": "sfnx.task", "wait": "sfnx.wait"}
PARAMETERS = ["event"]
ONE_VARIABLE = "assign one variable per statement: x = ..."

SENDING = ["send"]
HELD = ["flag"]
VALUE = node("v")
COMMENTS = {1: "one", 2: "two", 4: "four", 5: "five"}
IN_PLACE = (
    "<string>:1:1: a list or dict is not changed in place; assign the new value to a "
    "name"
)
INTO_NAMES = "<string>:1:4: unpack into variable names: a, b = ..."
ASYNC = written(
    ast.AsyncFunctionDef,
    "async def f():\n    async with a: pass\n    async for b in c: pass",
)
FLAGS = {"flag": [written(ast.Compare, "flag == 1")]}
OWN = written(ast.If, "if flag == 1: flag = 2")


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (
            line("assert a"),
            (
                "assert is not compiled; write the check as if not ...: raise "
                "OrderFailed(...)"
            ),
        ),
        (
            line("with a: pass"),
            (
                "with is not supported; Step Functions has nothing to open or close, so "
                "write the body without it"
            ),
        ),
        (
            line("match a:\n    case 1: pass"),
            "match is not supported; write if / elif / else",
        ),
        (
            line("global a"),
            (
                "global is not supported; return the value and assign it where the "
                "function is called"
            ),
        ),
        (
            line("nonlocal a"),
            (
                "nonlocal is not supported; return the value and assign it where the "
                "function is called"
            ),
        ),
        (
            line("import a"),
            (
                "import inside a state machine is not supported; import at the top of the "
                "module"
            ),
        ),
        (
            line("from a import b"),
            (
                "import inside a state machine is not supported; import at the top of the "
                "module"
            ),
        ),
        (
            line("del a"),
            (
                "del is not supported; stop reading the variable, or assign it another "
                "value"
            ),
        ),
        (
            line("class A: pass"),
            (
                "a class inside a state machine is not supported; define error classes at "
                "the top of the module"
            ),
        ),
        (line("async def f(): pass"), "async def is not supported; write def"),
        (
            line("try: pass\nexcept* E: pass"),
            "except* is not supported; write except",
        ),
        (
            line("type A = int"),
            "type aliases are not supported; annotate the values instead",
        ),
        (
            line("a + 1"),
            (
                "a value on a line of its own does nothing in a state machine; assign it "
                "or remove the line"
            ),
        ),
        (
            line("f(a)"),
            (
                "a value on a line of its own does nothing in a state machine; assign it "
                "or remove the line"
            ),
        ),
        (
            line("print(a)"),
            "print() has nothing to write to in a state machine; remove the line",
        ),
        (
            line("xs.pop()"),
            (
                "xs.pop() is not supported; a list or a dict is a value here, so build "
                "the new value and assign it to xs"
            ),
        ),
        (line("pass"), "Pass statements are not supported"),
    ],
)
def test_unsupported(statement, expected):
    assert unsupported(statement, PARAMETERS) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (ASYNC.body[0], "async with is not supported; write the body without it"),
        (ASYNC.body[1], "async for is not supported; write for"),
    ],
)
def test_unsupported_in_async(statement, expected):
    assert unsupported(statement, PARAMETERS) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            called("print('a')"),
            "print() has nothing to write to in a state machine; remove the line",
        ),
        (called("f()"), None),
        (called("xs.index(1)"), None),
        (
            called("xs.append(1)"),
            (
                "xs.append() is not supported; a list is a value here, so write xs = xs + "
                "[1]"
            ),
        ),
        (
            called("d.update(a=1)"),
            (
                "d.update() is not supported; a dict is a value here, so write d = {**d, "
                "'a': 1}"
            ),
        ),
        (
            called("d.pop('a')"),
            (
                "d.pop() is not supported; a list or a dict is a value here, so build "
                "the new value and assign it to d"
            ),
        ),
        (
            called("xs.remove(1)"),
            (
                "xs.remove() is not supported; a list is a value here, so build the new "
                "value and assign it to xs"
            ),
        ),
        (
            called("(a or b).append(1)"),
            (
                "(a or b).append() is not supported; a list is a value here, so write "
                "items = (a or b) + [1] and read items from then on"
            ),
        ),
        # What cannot be assigned: the execution input, and part of a value.
        (
            called("event.update(a=1)"),
            (
                "event.update() is not supported; a dict is a value here, so write data "
                "= {**event, 'a': 1} and read data from then on"
            ),
        ),
        (
            called("d['xs'].sort()"),
            (
                "d['xs'].sort() is not supported; a list is a value here, so write items "
                "= sorted(d['xs']) and read items from then on"
            ),
        ),
        (
            called("event.clear()"),
            (
                "event.clear() is not supported; a list or a dict is a value here, so "
                "build the new value, assign it to another name, such as data, and read "
                "that name from then on"
            ),
        ),
        (
            called("d['xs'].remove(1)"),
            (
                "d['xs'].remove() is not supported; a list is a value here, so build the "
                "new value, assign it to another name, such as items, and read that name "
                "from then on"
            ),
        ),
        (called("xs.copy()"), None),
        (called("xs.count(1)"), None),
        (called("f()(x)"), None),
    ],
)
def test_changing_call(call, expected):
    assert changing_call(call, PARAMETERS) == expected


@pytest.mark.parametrize(
    ("method", "call", "expected"),
    [
        ("append", called("xs.append(x)"), "xs + [x]"),
        ("append", called("xs.append()"), None),
        ("append", called("xs.append(*ys)"), None),
        ("append", called("xs.append(x, a=1)"), None),
        ("extend", called("xs.extend(ys)"), "xs + ys"),
        ("extend", called("xs.extend(*ys)"), None),
        ("extend", called("xs.extend(a if b else c)"), "xs + (a if b else c)"),
        ("insert", called("xs.insert(0, x)"), "xs[:0] + [x] + xs[0:]"),
        ("insert", called("xs.insert(i, x)"), "xs[:i] + [x] + xs[i:]"),
        # A position written twice may be another one the second time.
        ("insert", called("xs.insert(f(), x)"), None),
        ("insert", called("xs.insert(0)"), None),
        ("sort", called("xs.sort()"), "sorted(xs)"),
        (
            "sort",
            called("xs.sort(key=lambda x: x['a'], reverse=True)"),
            "sorted(xs, key=lambda x: x['a'], reverse=True)",
        ),
        ("sort", called("xs.sort(key=len)"), None),
        ("sort", called("xs.sort(reverse=r)"), None),
        ("sort", called("xs.sort(reverse=1)"), None),
        ("sort", called("xs.sort(**o)"), None),
        ("sort", called("xs.sort(f)"), None),
        ("reverse", called("xs.reverse()"), "list(reversed(xs))"),
        ("reverse", called("xs.reverse(1)"), None),
        ("remove", called("xs.remove(1)"), None),
        ("pop", called("xs.pop()"), None),
        ("clear", called("xs.clear()"), None),
        ("setdefault", called("xs.setdefault('a', 1)"), None),
        ("update", called("xs.update(a=1, b=x)"), "{**xs, 'a': 1, 'b': x}"),
        ("update", called("xs.update({'a': 1, 'b': x})"), "{**xs, 'a': 1, 'b': x}"),
        ("update", called("xs.update({a: 1})"), None),
        ("update", called("xs.update({1: 1})"), None),
        ("update", called("xs.update({**d})"), None),
        ("update", called("xs.update({})"), None),
        ("update", called("xs.update(d)"), None),
        ("update", called("xs.update()"), None),
        ("update", called("xs.update(**d)"), None),
        ("update", called("xs.update({'a': 1}, b=2)"), None),
        # Too deep to be written.
        ("append", called("xs.append(" + "-" * 5000 + "x)"), None),
        ("update", called("xs.update(a=" + "-" * 5000 + "x)"), None),
    ],
)
def test_new_value(method, call, expected):
    assert new_value(method, "xs", call) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (
            written(ast.If, "if a: pass\nelif b: pass\nelif c: pass\nelse:\n    x = 1"),
            (
                [
                    (
                        "if a:\n    pass\nelif b:\n    pass\nelif c:\n    pass\n"
                        "else:\n    x = 1"
                    ),
                    "if b:\n    pass\nelif c:\n    pass\nelse:\n    x = 1",
                    "if c:\n    pass\nelse:\n    x = 1",
                ],
                ["x = 1"],
            ),
        ),
        (written(ast.If, "if a: pass"), (["if a:\n    pass"], [])),
        # An if and more in the else is no elif.
        (
            written(ast.If, "if a: pass\nelse:\n    if b: pass\n    x = 1"),
            (
                ["if a:\n    pass\nelse:\n    if b:\n        pass\n    x = 1"],
                ["if b:\n    pass", "x = 1"],
            ),
        ),
    ],
)
def test_if_chain(code, expected):
    assert told(if_chain(code)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (line("'''Why.'''"), True),
        (line("b'a'"), False),
        (line("1"), False),
        (line("f'{a}'"), False),
        (line("a = 'b'"), False),
        (line("('a',)"), False),
        (line("'a'.upper()"), False),
        (line("return 'a'"), False),
    ],
)
def test_is_text(statement, expected):
    assert is_text(statement) is expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (line("task(ARN)"), True),
        (line("wait(1)"), True),
        (line("xs.append(1)"), True),
        (line("f(1)"), False),
        (line("a = 1"), True),
        (line("if a: pass"), True),
        (line("for a in b: pass"), True),
        (line("while a: pass"), True),
        (line("raise E"), True),
        (line("try: pass\nexcept E: pass"), False),
        (line("pass"), False),
        (line("def f(): pass"), False),
        (line("break"), False),
        (line("continue"), False),
        (line("global a"), False),
        (line("nonlocal a"), False),
        (line("import a"), False),
        (line("from a import b"), False),
    ],
)
def test_can_be_named(statement, expected):
    assert can_be_named(statement, NAMES) is expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (written(ast.Subscript, "d['k']"), ("d", "d", "{**d, 'k': v}")),
        (
            written(ast.Subscript, "d['a']['b']['c']"),
            ("d", "d", "{**d, 'a': {**d['a'], 'b': {**d['a']['b'], 'c': v}}}"),
        ),
    ],
)
def test_changed_copy(target, expected):
    assert told(changed_copy(target, VALUE, PARAMETERS)) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (written(ast.Subscript, "d[0]"), IN_PLACE),
        (written(ast.Subscript, "d[k]"), IN_PLACE),
        (written(ast.Subscript, "d[0]['a']"), IN_PLACE),
        (written(ast.Subscript, "d.a['b']"), IN_PLACE),
        (
            written(ast.Subscript, "event['a']"),
            (
                "<string>:1:1: event is the execution input; write the changed copy to "
                "another name: data = {**event, 'a': v}"
            ),
        ),
    ],
)
def test_changed_copy_refused(target, expected):
    assert str(changed_copy(target, VALUE, PARAMETERS)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (written(ast.Expr, "xs.append(x)"), ("xs", "xs", "xs + [x]")),
        (written(ast.Expr, "xs.append((x := 1))"), ("xs", "xs", "xs + [(x := 1)]")),
        (written(ast.Expr, "event.append(x)"), None),
        (written(ast.Expr, "xs.extend(ys)"), None),
    ],
)
def test_appended_copy(statement, expected):
    assert told(appended_copy(statement, PARAMETERS)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            written(ast.Subscript, "\nx[1]").value,
            (
                "Name(id='n', ctx=Store(), lineno=2, col_offset=0, end_lineno=2, "
                "end_col_offset=1)"
            ),
        )
    ],
)
def test_assigned_as(given, expected):
    assert dumped(assigned_as("n", given)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (written(ast.AugAssign, "x += 1"), ("x", "x + 1")),
        (written(ast.AugAssign, "x -= y * 2"), ("x", "x - y * 2")),
        (written(ast.AugAssign, "xs += [x]"), ("xs", "xs + [x]")),
        (written(ast.AugAssign, "d['a'] += 1"), ("d['a']", "d['a'] + 1")),
    ],
)
def test_augmented(statement, expected):
    assert told(augmented(statement)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [(written(ast.AugAssign, "a.b += 1"), f"<string>:1:1: {ONE_VARIABLE}")],
)
def test_augmented_refused(statement, expected):
    assert str(augmented(statement)) == expected


@pytest.mark.parametrize(
    ("given", "expected"), [(node("a.b"), f"<string>:1:1: {ONE_VARIABLE}")]
)
def test_several_assigned(given, expected):
    assert str(several_assigned(given)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (written(ast.Assign, "x = 1"), "x"),
        (written(ast.Assign, "a, b = 1, 2"), "(a, b)"),
    ],
)
def test_only_target(statement, expected):
    assert told(only_target(statement)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (written(ast.Assign, "x = y = 1"), f"<string>:1:5: {ONE_VARIABLE}"),
        (ast.Assign([], node("a")), f"<string>:1:1: {ONE_VARIABLE}"),
    ],
)
def test_only_target_refused(statement, expected):
    assert str(only_target(statement)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"), [(written(ast.AnnAssign, "x: int = 1"), "x")]
)
def test_variable_declared(statement, expected):
    assert told(variable_declared(statement)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (
            written(ast.AnnAssign, "d['a']: int = 1"),
            "<string>:1:1: declare one variable: name: type",
        )
    ],
)
def test_variable_declared_refused(statement, expected):
    assert str(variable_declared(statement)) == expected


@pytest.mark.parametrize(
    ("statement", "first", "expected"),
    [
        (line("x = 1"), 0, "None"),
        (
            lines("x = 1; y = 2")[1],
            0,
            (
                "<string>:1:8: # state: names the one statement of its line; put the "
                "statements on lines of their own"
            ),
        ),
        (
            line("pass"),
            0,
            (
                "<string>:1:1: this statement makes no state of its own to name; name a "
                "statement in it that does"
            ),
        ),
    ],
)
def test_naming_problem(statement, first, expected):
    assert str(naming_problem(statement, first, NAMES)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (
            line("x = 1"),
            "<string>:1:1: this statement makes no state of its own to name",
        )
    ],
)
def test_unnamed(statement, expected):
    assert str(unnamed(statement)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (
            line("x = 1"),
            (
                "<string>:1:1: this line is never reached; remove it or the return above "
                "it"
            ),
        )
    ],
)
def test_unreached(statement, expected):
    assert str(unreached(statement)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (
            line("event.append(x)"),
            (
                "<string>:1:1: event.append() is not supported; a list is a value here, "
                "so write items = event + [x] and read items from then on"
            ),
        )
    ],
)
def test_not_compiled(statement, expected):
    assert str(not_compiled(statement, PARAMETERS)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(node("f(1)"), "f"), (node("a.f(1)"), None), (node("f"), None)],
)
def test_called_by_name(value, expected):
    assert told(called_by_name(value)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (node("wait(1)"), "wait(1)"),
        (node("task(1)"), None),
        (node("wait"), None),
        (node("wait(1)[0]"), None),
    ],
)
def test_called_as(value, expected):
    assert told(called_as(value, "sfnx.wait", NAMES)) == expected


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (line("x = [\n    1,\n    2,\n]"), ["two", "four"]),
        (line("x = 1"), []),
    ],
)
def test_comments_inside(statement, expected):
    assert comments_inside(statement, COMMENTS) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (written(ast.Tuple, "a, b = c"), ["a", "b"]),
        (written(ast.Tuple, "a, = c"), ["a"]),
    ],
)
def test_names_unpacked(target, expected):
    assert told(names_unpacked(target)) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (
            written(ast.Tuple, "() = c"),
            "<string>:1:1: unpack into at least one name: a, b = ...",
        ),
        (written(ast.Tuple, "a, b[0] = c"), INTO_NAMES),
        (written(ast.Tuple, "a, *b = c"), INTO_NAMES),
        (written(ast.Tuple, "a, (b, c) = d"), INTO_NAMES),
        (written(ast.Tuple, "a, a = c"), "<string>:1:1: unpack into different names"),
    ],
)
def test_names_unpacked_refused(target, expected):
    assert str(names_unpacked(target)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (node("(1, x)"), ["1", "x"]),
        (node("[1, x]"), ["1", "x"]),
        (node("xs"), None),
        (node("'ab'"), None),
    ],
)
def test_values_unpacked(value, expected):
    assert told(values_unpacked(value, 2)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (node("(1,)"), "<string>:1:1: 2 names take 2 values"),
        (node("[1, 2, 3]"), "<string>:1:1: 2 names take 2 values"),
    ],
)
def test_values_unpacked_refused(value, expected):
    assert str(values_unpacked(value, 2)) == expected


@pytest.mark.parametrize(
    ("code", "held", "expected"),
    [
        (written(ast.If, "if a: x = 1\nelse: x = 2"), [], ("x", "1 if a else 2")),
        # The variable keeps what it holds on every path.
        (written(ast.If, "if a: x = 1"), ["x"], ("x", "1 if a else x")),
        (written(ast.If, "if a: x = 1"), [], None),
        (written(ast.If, "if a: x = 1\nelif b: x = 2"), [], None),
        (written(ast.If, "if a: x = 1\nelse: y = 2"), ["x", "y"], None),
        # A state is made on one path only.
        (written(ast.If, "if a: x = task(ARN)\nelse: x = 2"), [], None),
        (written(ast.If, "if a: x = [task(ARN)]\nelse: x = 2"), [], None),
        (written(ast.If, "if a: x = send(1)\nelse: x = 2"), [], None),
        (
            written(ast.If, "if a: x = len(ys)\nelse: x = 2"),
            [],
            ("x", "len(ys) if a else 2"),
        ),
        # flag is tested elsewhere, and each path knows what it is there.
        (written(ast.If, "if a: flag = True\nelse: flag = False"), [], None),
        (written(ast.If, "if a: flag = b\nelse: flag = 1"), [], None),
        (
            written(ast.If, "if a: flag = b\nelse: flag = c"),
            [],
            ("flag", "b if a else c"),
        ),
    ],
)
def test_as_assignment(code, held, expected):
    assert told(as_assignment(code, held, FLAGS, NAMES, SENDING)) == expected


@pytest.mark.parametrize(
    ("tests", "expected"),
    [
        # The one test of the flag is that of the if itself.
        ({"flag": [OWN.test]}, ("flag", "2 if flag == 1 else flag")),
        ({"flag": [OWN.test, node("flag == 1")]}, None),
    ],
)
def test_as_assignment_of_its_own_test(tests, expected):
    assert told(as_assignment(OWN, HELD, tests, NAMES, SENDING)) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (
            written(ast.If, "if a: x = 1\nelse: x += 2"),
            ("x", "1 if a else x + 2", True),
        ),
        (written(ast.If, "if a: x = 1"), ("x", "1 if a else x", False)),
        (
            written(ast.If, "if a: x = 1\nelif b: x = 2\nelse: x = 3"),
            ("x", "1 if a else 2 if b else 3", True),
        ),
        (
            written(ast.If, "if a: x = 1\nelif b: x = 2"),
            ("x", "1 if a else 2 if b else x", False),
        ),
        (written(ast.If, "if a: x = 1\nelif b: y = 2"), None),
        (written(ast.If, "if a: x = 1\nelif b: pass"), None),
        (written(ast.If, "if a: x = 1\nelse: y = 2"), None),
        (written(ast.If, "if a: x = 1\nelse: pass"), None),
        (written(ast.If, "if a: x = 1; y = 2"), None),
    ],
)
def test_conditional_assignment(code, expected):
    assert told(conditional_assignment(code)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (node("a"), ["a"]),
        (node("a if b else c if d else e"), ["a", "c", "e"]),
        (node("(a if b else c) if d else e"), ["a", "c", "e"]),
    ],
)
def test_branches(value, expected):
    assert told(branches(value)) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (
            function(
                "def f(a):\n    if a == 1: pass\n    x = None is not b\n"
                "    if a != 'x' and c is None: pass"
            ),
            {
                "a": ["a == 1", "a != 'x'"],
                "b": ["None is not b"],
                "c": ["c is None"],
            },
        ),
        (
            function(
                "def f(a):\n    return a < 1, 0 < a == 1, a == b, d.a == 1, a in 'x', a"
            ),
            {},
        ),
    ],
)
def test_flags(code, expected):
    assert told(flags(code)) == expected


@pytest.mark.parametrize(
    ("statements", "expected"),
    [
        (lines("x = 1"), ("x", "1")),
        (lines("x *= 2"), ("x", "x * 2")),
        (lines("x = y = 1"), None),
        (lines("x: int = 1"), None),
        (lines("a, b = c"), None),
        (lines("d['a'] = 1"), None),
        (lines("d['a'] += 1"), None),
        (lines("x = 1\ny = 2"), None),
        (lines("pass"), None),
        ([], None),
    ],
)
def test_alone(statements, expected):
    assert told(alone(statements)) == expected


@pytest.mark.parametrize(
    ("names", "expected"), [([ast.Name("a"), ast.Name("b")], ["a", "b"]), ([], [])]
)
def test_ids(names, expected):
    assert ids(names) == expected
