import ast

import pytest

from sfnx.machines_logic import (
    input_read,
    is_machine,
    machine_options,
    machine_problem,
    machines,
    rename_states,
    renamed_inside,
    syntax_problem,
    unnamed_line,
    whole_definition,
    with_docstring,
    with_new_names,
    without_marks,
)
from sfnx.module_logic import Constant, Module
from tests.tables import DICT, N, function, js, node, told

type State = dict[str, object]

NAMES = {"state_machine": "sfnx.state_machine", "sfnx": "sfnx"}
LIMITS = {
    "LIMIT": Constant(node("300"), None, {}),
    "SAME": Constant(node("LIMIT"), None, {"LIMIT": Constant(node("60"), None, {})}),
    "COMPUTED": Constant(node("60 * 5"), None, {}),
}
CONTEXT = Module(NAMES, {}, {}, LIMITS, frozenset(), {}, {}, {}, {}, {})
SECONDS = "timeout is a positive number of seconds: @state_machine(timeout=300)"
ONE_PARAMETER = (
    "<string>:1:1: a state machine takes one parameter, its input: def pay(input):"
)
DONE: State = {"Type": "Succeed"}
STARTS: State = {"StartAt": "a"}
A_TO_B = {"a": "b"}
MARKED: State = {
    "StartAt": "a",
    "States": {"a": {"Type": "Succeed", "sfnx.name": "a"}},
}
PLAIN: State = {"StartAt": "a", "States": {"a": DONE}}
TOO_LONG = "v" * 81


@pytest.mark.parametrize(
    ("decorator", "expected"),
    [
        (node("state_machine"), {}),
        (node("state_machine()"), {}),
        (node("state_machine(timeout=300)"), {"TimeoutSeconds": 300}),
        (node("state_machine(timeout=LIMIT)"), {"TimeoutSeconds": 300}),
        # A name reassigned below is not what was read above.
        (node("state_machine(timeout=SAME)"), {"TimeoutSeconds": 60}),
    ],
)
def test_machine_options(decorator, expected):
    assert machine_options(decorator, CONTEXT) == expected


@pytest.mark.parametrize(
    ("decorator", "expected"),
    [
        (
            node("state_machine(300)"),
            "<string>:1:1: pass the timeout by keyword: @state_machine(timeout=300)",
        ),
        (
            node("state_machine(name='a')"),
            (
                "<string>:1:15: @state_machine takes only timeout; set the rest when you "
                "deploy"
            ),
        ),
        (
            node("state_machine(**options)"),
            (
                "<string>:1:15: @state_machine takes only timeout; set the rest when you "
                "deploy"
            ),
        ),
        (node("state_machine(timeout=0)"), f"<string>:1:23: {SECONDS}"),
        (node("state_machine(timeout=-1)"), f"<string>:1:23: {SECONDS}"),
        (node("state_machine(timeout=1.5)"), f"<string>:1:23: {SECONDS}"),
        (node("state_machine(timeout=True)"), f"<string>:1:23: {SECONDS}"),
        (node("state_machine(timeout='300')"), f"<string>:1:23: {SECONDS}"),
        (node("state_machine(timeout=other)"), f"<string>:1:23: {SECONDS}"),
        (
            node("state_machine(timeout=COMPUTED)"),
            (
                "<string>:1:23: COMPUTED holds 60 * 5, which the compiler would have to "
                "run; a name outside the machine holds JSON data and exception classes"
            ),
        ),
    ],
)
def test_machine_options_refused(decorator, expected):
    assert str(machine_options(decorator, CONTEXT)) == expected


@pytest.mark.parametrize(
    ("decorator", "expected"),
    [
        (node("state_machine"), True),
        (node("sfnx.state_machine"), True),
        (node("state_machine(timeout=1)"), True),
        (node("cache"), False),
        (node("other.state_machine"), False),
    ],
)
def test_is_machine(decorator, expected):
    assert is_machine(decorator, NAMES) is expected


@pytest.mark.parametrize(
    ("tree", "expected"),
    [
        (
            ast.parse(
                "@state_machine\ndef a(): pass\n"
                "@cache\ndef b(): pass\n"
                "async def c(): pass\n"
                "@state_machine(timeout=300)\ndef d(): pass\nx = 1"
            ),
            [
                ("@state_machine\ndef a():\n    pass", {}),
                (
                    "@state_machine(timeout=300)\ndef d():\n    pass",
                    {"TimeoutSeconds": 300},
                ),
            ],
        ),
    ],
)
def test_machines(tree, expected):
    assert told(machines(tree, CONTEXT)) == expected


@pytest.mark.parametrize(
    ("tree", "expected"),
    [
        (
            ast.parse("@state_machine\ndef a(): pass\n@state_machine\ndef a(): pass"),
            "<string>:4:1: another state machine is named a; give each its own name",
        ),
        (
            ast.parse("@state_machine\nasync def a(): pass"),
            (
                "<string>:2:1: a state machine is a plain function; write def instead of "
                "async def"
            ),
        ),
        (
            ast.parse("@cache\n@state_machine\ndef a(): pass"),
            "<string>:3:1: a state machine takes no other decorators; remove them",
        ),
        (
            ast.parse("@state_machine(timeout=0)\ndef a(): pass"),
            f"<string>:1:24: {SECONDS}",
        ),
        (
            ast.parse("def a(): pass"),
            (
                "<string>:1:1: no state machine here; mark the function with "
                "@state_machine (from sfnx import state_machine)"
            ),
        ),
        # One inside another function is no machine of the module.
        (
            ast.parse("if x:\n    @state_machine\n    def a(): pass"),
            (
                "<string>:1:1: no state machine here; mark the function with "
                "@state_machine (from sfnx import state_machine)"
            ),
        ),
    ],
)
def test_machines_refused(tree, expected):
    assert str(machines(tree, CONTEXT)) == expected


NESTED: State = {
    "StartAt": "x_2",
    "States": {
        "x_2": {
            "Type": "Choice",
            "Choices": [{"Condition": N, "Next": "x_4"}],
            "Default": "x_3",
        },
        "x_3": {
            "Type": "Parallel",
            "Branches": [{"StartAt": "f.y_2", "States": {"f.y_2": DONE}}],
            "Next": "x_4",
        },
        "x_4": {
            "Type": "Map",
            "ItemProcessor": {"StartAt": "g.y", "States": {"g.y": DONE}},
            "Catch": [{"ErrorEquals": ["States.ALL"], "Next": "x_2"}],
            "End": True,
        },
    },
}
RENAMED: State = {
    "StartAt": "x",
    "States": {
        "x": {
            "Type": "Choice",
            "Choices": [{"Condition": N, "Next": "x_3"}],
            "Default": "x_2",
        },
        "x_2": {
            "Type": "Parallel",
            "Branches": [{"StartAt": "f.y", "States": {"f.y": DONE}}],
            "Next": "x_3",
        },
        "x_3": {
            "Type": "Map",
            "ItemProcessor": {"StartAt": "g.y", "States": {"g.y": DONE}},
            "Catch": [{"ErrorEquals": ["States.ALL"], "Next": "x"}],
            "End": True,
        },
    },
}
TAKEN = {
    "x": ("", "x"),
    "x_2": ("", "x"),
    "x_3": ("", "x"),
    "f.y": ("f.", "y"),
    "f.y_2": ("f.", "y"),
    "x_4": ("", "x"),
    "g.y": ("g.", "y"),
}


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (NESTED, RENAMED),
        # A definition that reads the name of a state keeps every name.
        (
            {
                "StartAt": "x_2",
                "States": {
                    "x_2": {
                        "Type": "Succeed",
                        "Output": js("$states.context.State.Name"),
                    }
                },
            },
            {
                "StartAt": "x_2",
                "States": {
                    "x_2": {
                        "Type": "Succeed",
                        "Output": js("$states.context.State.Name"),
                    }
                },
            },
        ),
        (
            {
                "StartAt": "x_2",
                "States": {"x_2": {"Type": "Succeed", "Output": js("$eval($s)")}},
            },
            {
                "StartAt": "x_2",
                "States": {"x_2": {"Type": "Succeed", "Output": js("$eval($s)")}},
            },
        ),
    ],
)
def test_rename_states(definition, expected):
    assert rename_states(definition, TAKEN) == expected


@pytest.mark.parametrize(
    ("definition", "taken", "expected"),
    [
        (
            {"StartAt": "a", "States": {"a": DONE}},
            {"a": ("", TOO_LONG)},
            (
                f"state name {TOO_LONG} is longer than 80 characters; use a shorter "
                "variable or function name"
            ),
        )
    ],
)
def test_rename_states_refused(definition, taken, expected):
    assert str(rename_states(definition, taken)) == expected


@pytest.mark.parametrize(
    ("scope", "renamed", "expected"),
    [
        (NESTED, {"x_2": "x", "x_3": "x_2", "x_4": "x_3", "f.y_2": "f.y"}, RENAMED),
        (NESTED, {}, NESTED),
    ],
)
def test_with_new_names(scope, renamed, expected):
    assert with_new_names(scope, renamed) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {
                "Type": "Parallel",
                "Branches": [{"StartAt": "a", "States": {"a": DONE}}],
                "Next": "a",
            },
            {
                "Type": "Parallel",
                "Branches": [{"StartAt": "b", "States": {"b": DONE}}],
                "Next": "a",
            },
        ),
        (
            {"Type": "Map", "ItemProcessor": {"StartAt": "a", "States": {"a": DONE}}},
            {"Type": "Map", "ItemProcessor": {"StartAt": "b", "States": {"b": DONE}}},
        ),
        (DONE, DONE),
    ],
)
def test_renamed_inside(state, expected):
    assert renamed_inside(state, A_TO_B) == expected


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Parallel",
                        "Branches": [MARKED],
                        "sfnx.name": "a",
                    },
                    "b": {
                        "Type": "Map",
                        "ItemProcessor": MARKED,
                        "sfnx.named_assigns": ["n"],
                    },
                },
            },
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Parallel", "Branches": [PLAIN]},
                    "b": {"Type": "Map", "ItemProcessor": PLAIN},
                },
            },
        ),
        # A variable of such a name is none of the compiler's.
        (
            {
                "StartAt": "a",
                "States": {"a": {"Type": "Pass", "Assign": {"sfnx.name": 1}}},
            },
            {
                "StartAt": "a",
                "States": {"a": {"Type": "Pass", "Assign": {"sfnx.name": 1}}},
            },
        ),
    ],
)
def test_without_marks(scope, expected):
    assert without_marks(scope) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (function("def pay(): pass"), "None"),
        (function("def pay(input: dict): pass"), "None"),
        (function("def pay(a, b): pass"), ONE_PARAMETER),
        (function("def pay(a, /): pass"), ONE_PARAMETER),
        (function("def pay(*a): pass"), ONE_PARAMETER),
        (function("def pay(*, a): pass"), ONE_PARAMETER),
        (function("def pay(**a): pass"), ONE_PARAMETER),
        (function("def pay(a=1): pass"), ONE_PARAMETER),
    ],
)
def test_machine_problem(given, expected):
    assert str(machine_problem(given)) == expected


INPUT = "$states.context.Execution.Input"


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def pay(input: dict): pass"),
            {"input": js(INPUT, type=DICT, defined=True, total=True)},
        ),
        (function("def pay(x): pass"), {"x": js(INPUT, defined=True, total=True)}),
        (function("def pay(): pass"), {}),
    ],
)
def test_input_read(given, expected):
    assert input_read(given, CONTEXT) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def pay(input: Order): pass"),
            (
                "<string>:1:16: annotate with float, str, bool, list, dict, None, "
                "list[X], dict[str, X], a union such as str | None, or a TypedDict class "
                "of this module"
            ),
        )
    ],
)
def test_input_read_refused(given, expected):
    assert str(input_read(given, CONTEXT)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def pay():\n    '''Pay.\n\n    Then ship.\n    '''"),
            [("Comment", "Pay.\n\nThen ship."), ("StartAt", "a")],
        ),
        (function("def pay(): pass"), [("StartAt", "a")]),
        (function("def pay():\n    ''"), [("StartAt", "a")]),
    ],
)
def test_with_docstring(given, expected):
    assert list(with_docstring(STARTS, given).items()) == expected


@pytest.mark.parametrize(
    ("given", "options", "expected"),
    [
        (
            function("def pay():\n    '''Pay.'''"),
            {"TimeoutSeconds": 300},
            {
                "Comment": "Pay.",
                "QueryLanguage": "JSONata",
                "TimeoutSeconds": 300,
                "StartAt": "a",
                "States": {"a": DONE},
            },
        ),
        (
            function("def pay(): pass"),
            {},
            {"QueryLanguage": "JSONata", "StartAt": "a", "States": {"a": DONE}},
        ),
    ],
)
def test_whole_definition(given, options, expected):
    assert whole_definition(given, options, MARKED) == expected


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        (
            Module(
                {},
                {},
                {},
                {},
                frozenset(),
                {},
                {},
                {},
                {9: "b", 5: "a", 3: "c"},
                {3: 0},
            ),
            (
                "<string>:5:1: # state: names the state of a statement that starts on its "
                "line in a state machine, and no such statement starts here"
            ),
        ),
        (
            Module({}, {}, {}, {}, frozenset(), {}, {}, {}, {3: "c"}, {3: 0}),
            "None",
        ),
    ],
)
def test_unnamed_line(context, expected):
    assert str(unnamed_line(context)) == expected


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        (
            SyntaxError("invalid syntax", ("<unknown>", 3, 7, "x = = 1")),
            "pay.py:3:7: invalid syntax",
        ),
        # A source that holds a null byte has no line.
        (
            SyntaxError("source code string cannot contain null bytes"),
            "pay.py:1:1: source code string cannot contain null bytes",
        ),
    ],
)
def test_syntax_problem(problem, expected):
    assert str(syntax_problem(problem, "pay.py")) == expected
