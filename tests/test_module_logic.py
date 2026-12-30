"""What is read from the source of a module, which gives each name what Python
would by running it."""

import ast

import pytest

from sfnx.jsontypes_logic import structure
from sfnx.module_logic import (
    Constant,
    Names,
    attributes,
    based_on,
    comment_tokens,
    comments,
    constants,
    data,
    given_values,
    held,
    holds,
    identifiers,
    imports,
    module,
    negative,
    qualified,
    requirement,
    state_names,
    target_of,
    typed,
    typed_dict,
    untypable,
    written_as_call,
)
from tests.tables import BOOL, DICT, NUM, TEXT, node, told


def statement(source: str) -> ast.stmt:
    """The node of a statement written in Python."""
    (tree,) = ast.parse(source).body
    return tree


def written(source: str) -> ast.ClassDef:
    """The node of a class written in Python."""
    tree = statement(source)
    assert isinstance(tree, ast.ClassDef)
    return tree


def bound(source: str) -> dict[str, Constant]:
    """What a source assigns at its top level."""
    return constants(ast.parse(source))


NAMES = {
    "TypedDict": "typing.TypedDict",
    "Extended": "typing_extensions.TypedDict",
    "NotRequired": "typing.NotRequired",
    "Required": "typing_extensions.Required",
    "typing": "typing",
    "te": "typing_extensions",
    "aws": "sfnx.aws",
}
RUN = (
    "which the compiler would have to run; a name outside the machine holds JSON "
    "data and exception classes"
)
FIELDS_ONLY = "a TypedDict declares its fields only, one per line: name: type"
DIRECTLY = (
    "a TypedDict does not inherit; derive it from TypedDict directly and declare "
    "every field on the class"
)
TOTAL_ONLY = "a TypedDict takes total=False here and no other argument"
RECURSIVE = (
    "recursive TypedDicts are not supported; a field names a TypedDict written "
    "above its class, not the class itself or one below"
)
AT_THE_END = "a state is named with # state: Name at the end of its line"
MODULE = """\
from typing import TypedDict

from sfnx import state_machine

LIMIT = 3


class P(TypedDict):
    x: int


# Pay for it.
@state_machine
def pay(input):
    _n = LIMIT  # state: Limit
    return _n
"""


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            MODULE,
            (
                "({'TypedDict': 'typing.TypedDict', 'state_machine': "
                "'sfnx.state_machine'}, ['P'], ['pay'], ['LIMIT'], ['LIMIT', "
                "'TypedDict', '_n', 'input', 'int', 'state_machine', 'x'], {'_n': 'n'}, "
                "{13: 'Pay for it.'}, ['P'], {15: 'Limit'}, {})"
            ),
        ),
        ("", "({}, [], [], [], [], {}, {}, [], {}, {})"),
        # What a function holds is its own.
        (
            "def f():\n    import json\n    class C: pass\n    x = 1\n",
            "({}, [], ['f'], [], ['x'], {}, {}, [], {}, {})",
        ),
        (
            "from sfnx import *",
            "<string>:1:1: import the names you use from sfnx instead of *",
        ),
        (
            "from typing import TypedDict\nP = TypedDict('P', {})",
            "<string>:2:1: write P as a class: class P(TypedDict):",
        ),
        ("x = 1  # State: A", f"<string>:1:8: {AT_THE_END}"),
    ],
)
def test_module(source, expected):
    assert parts(module(ast.parse(source), source)) == expected


def parts(found: object) -> str:
    """What is bound, each node and each type by the name it is bound to."""
    if isinstance(found, Exception):
        return str(found)
    given = vars(found)
    by_name = {"classes", "functions", "constants", "typed"}
    return str(
        tuple(
            list(value)
            if name in by_name
            else sorted(value)
            if name == "identifiers"
            else value
            for name, value in given.items()
        )
    )


POINT = "class P(TypedDict):\n    x: int\n"
POINT_TYPE = structure(("x", NUM))


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (POINT, {"P": POINT_TYPE}),
        ("class P(Extended):\n    x: int\n", {"P": POINT_TYPE}),
        ("class P(typing.TypedDict):\n    x: int\n", {"P": POINT_TYPE}),
        # One names those above it, whatever is between them.
        (
            f"{POINT}y = 1\nclass E(Exception): pass\nclass L(TypedDict):\n    p: P",
            {"P": POINT_TYPE, "L": structure(("p", POINT_TYPE))},
        ),
        ("class E(Exception): pass\nx = 1", {}),
        ("class P(dict):\n    x: int", {}),
        ("def f():\n    class P(TypedDict):\n        x: int", {}),
        ("", {}),
    ],
)
def test_typed(source, expected):
    assert typed(ast.parse(source), NAMES) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (f"class L(TypedDict):\n    p: P\n{POINT}", f"<string>:2:8: {RECURSIVE}"),
        (f"{POINT}class L(P):\n    y: int", f"<string>:3:1: {DIRECTLY}"),
        # Also of one below it.
        (f"class L(P): pass\n{POINT}", f"<string>:1:1: {DIRECTLY}"),
        (
            "P = TypedDict('P', {'x': int})",
            "<string>:1:1: write P as a class: class P(TypedDict):",
        ),
    ],
)
def test_typed_refuses(source, expected):
    assert str(typed(ast.parse(source), NAMES)) == expected


ABOVE = {"Above": POINT_TYPE}
PENDING = {"P", "Q"}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("class P(TypedDict): pass", structure()),
        (
            "class P(TypedDict):\n    'A point.'\n    x: int\n    pass\n    y: str",
            structure(("x", NUM), ("y", TEXT)),
        ),
        # A key that may be left out has the type it has when it is there.
        ("class P(TypedDict, total=False):\n    x: int", POINT_TYPE),
        ("class P(TypedDict, total=True):\n    x: int", POINT_TYPE),
        ("class P(TypedDict):\n    x: NotRequired[int]", POINT_TYPE),
        ("class P(TypedDict):\n    a: Above", structure(("a", POINT_TYPE))),
        (
            "class P(TypedDict):\n    b: bool\n    d: dict",
            structure(("b", BOOL), ("d", DICT)),
        ),
        # The last of a name is the one Python keeps.
        ("class P(TypedDict):\n    x: str\n    x: int", POINT_TYPE),
    ],
)
def test_typed_dict(source, expected):
    assert typed_dict(written(source), NAMES, ABOVE, PENDING) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("class P(TypedDict, Other):\n    x: int", f"<string>:1:1: {DIRECTLY}"),
        ("class P(TypedDict, total=x): pass", f"<string>:1:20: {TOTAL_ONLY}"),
        ("class P(TypedDict, total=0): pass", f"<string>:1:20: {TOTAL_ONLY}"),
        ("class P(TypedDict, closed=True): pass", f"<string>:1:20: {TOTAL_ONLY}"),
        ("class P(TypedDict, **more): pass", f"<string>:1:20: {TOTAL_ONLY}"),
        ("class P(TypedDict):\n    x: int = 1", f"<string>:2:5: {FIELDS_ONLY}"),
        ("class P(TypedDict):\n    x = 1", f"<string>:2:5: {FIELDS_ONLY}"),
        ("class P(TypedDict):\n    a.x: int", f"<string>:2:5: {FIELDS_ONLY}"),
        ("class P(TypedDict):\n    1", f"<string>:2:5: {FIELDS_ONLY}"),
        ("class P(TypedDict):\n    def f(s): pass", f"<string>:2:5: {FIELDS_ONLY}"),
        ("class P(TypedDict):\n    x: P", f"<string>:2:8: {RECURSIVE}"),
        ("class P(TypedDict):\n    x: list[Q]", f"<string>:2:13: {RECURSIVE}"),
        (
            "class P(TypedDict):\n    x: complex",
            (
                "<string>:2:8: annotate with float, str, bool, list, dict, None, list[X], "
                "dict[str, X], a union such as str | None, or a TypedDict class of "
                "this module"
            ),
        ),
    ],
)
def test_typed_dict_refuses(source, expected):
    assert str(typed_dict(written(source), NAMES, ABOVE, PENDING)) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("NotRequired[int]", "int"),
        ("Required[list[int]]", "list[int]"),
        ("typing.Required[str | None]", "str | None"),
        ("te.NotRequired[int]", "int"),
        ("int", "int"),
        ("list[int]", "list[int]"),
        ("NotRequired", "NotRequired"),
        ("Required.x[int]", "Required.x[int]"),
        ("Other[int]", "Other[int]"),
    ],
)
def test_requirement(code, expected):
    assert told(requirement(node(code), NAMES)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("P = TypedDict('P', {})", "P"),
        ("P: type = Extended('P', {})", "P"),
        ("P = typing.TypedDict('P', {})", "P"),
        ("P = Q = TypedDict('P', {})", None),
        ("a.P = TypedDict('P', {})", None),
        ("TypedDict('P', {})", None),
        ("P = TypedDict", None),
        ("P: type", None),
        ("P = dict('P', {})", None),
    ],
)
def test_written_as_call(source, expected):
    assert written_as_call(statement(source), NAMES) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("A = 1", {"A": ("1", None, {})}),
        ("A: int = 1", {"A": ("1", "int", {})}),
        # The last of a name, and what a value reads as it was on its line.
        (
            "A = 1\nB = A\nA = 2",
            {
                "A": (
                    "2",
                    None,
                    {"A": ("1", None, {}), "B": ("A", None, {"A": ("1", None, {})})},
                ),
                "B": ("A", None, {"A": ("1", None, {})}),
            },
        ),
        # What is not one name with a value.
        ("A: int", {}),
        ("A = B = 1", {}),
        ("A, B = 1, 2", {}),
        ("A.b = 1", {}),
        ("A.b: int = 1", {}),
        ("A += 1", {}),
        ("if x:\n    A = 1", {}),
        # What the compiler would have to run to know the value.
        ("A = 1\nA += 1", {"A": ("A += 1", None, {"A": ("1", None, {})})}),
        ("A = 1\nA = B = 2", {"A": ("A = B = 2", None, {"A": ("1", None, {})})}),
        (
            "A = 1\nA += 1\nA = 2",
            {"A": ("2", None, {"A": ("A += 1", None, {"A": ("1", None, {})})})},
        ),
        (
            "A = 1\nB = A\nA += 1",
            {
                "A": (
                    "A += 1",
                    None,
                    {"A": ("1", None, {}), "B": ("A", None, {"A": ("1", None, {})})},
                ),
                "B": ("A", None, {"A": ("1", None, {})}),
            },
        ),
    ],
)
def test_constants(source, expected):
    assert listed(constants(ast.parse(source))) == expected


def listed(found: dict[str, Constant]) -> dict[str, object]:
    """What names hold, with each node as its source."""
    return {
        name: (told(each.value), told(each.declared), listed(each.scope))
        for name, each in found.items()
    }


CONSTANTS = bound("A = 1\nB = A\nC = [A, f()]\nD = C\nA = 2\nE = E\nX = 9")


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("A", "2"),
        # A name keeps what it was on the line that reads it.
        ("B", "1"),
        ("E", "E"),
        ("Missing", "Missing"),
        ("A.b", "A.b"),
        ("[A]", "[A]"),
        ("f()", "f()"),
        ("C", f"<string>:1:1: C holds f(), {RUN}"),
    ],
)
def test_holds(code, expected):
    assert str(told(holds(node(code), CONSTANTS))) == expected


@pytest.mark.parametrize(
    ("code", "names", "expected"),
    [
        ("A", Names({}, set(), CONSTANTS), "2"),
        # A name the machine binds is its variable.
        ("A", Names({}, {"A"}, CONSTANTS), "A"),
        # A parameter holds its argument, which may be another.
        ("p", Names({"p": node("'x'")}, {"p"}, CONSTANTS), "'x'"),
        ("p", Names({"p": node("q"), "q": node("A")}, {"p", "q"}, CONSTANTS), "2"),
        ("p", Names({"p": node("v")}, {"p", "v"}, CONSTANTS), "v"),
        ("p", Names({"p": node("p")}, {"p"}, CONSTANTS), "p"),
        ("p", Names({"p": node("q"), "q": node("p")}, set(), CONSTANTS), "p"),
        (
            "p",
            Names({"p": node("C")}, set(), CONSTANTS),
            f"<string>:1:1: C holds f(), {RUN}",
        ),
        ("[p]", Names({"p": node("1")}, set(), CONSTANTS), "[p]"),
        ("Missing", Names({}, set(), CONSTANTS), "Missing"),
    ],
)
def test_held(code, names, expected):
    assert str(told(held(node(code), names))) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("1", "1"),
        ("-2.5", "-2.5"),
        ("[1, [True, None]]", "[1, [True, None]]"),
        ("{'k': {'l': -1}}", "{'k': {'l': -1}}"),
        ("[Timeout, a.Failed]", "[Timeout, a.Failed]"),
        ("(1, 2)", f"<string>:1:1: N holds (1, 2), {RUN}"),
        ("{'k': [1 + 1]}", f"<string>:1:1: N holds 1 + 1, {RUN}"),
        ("[-True]", f"<string>:1:1: N holds -True, {RUN}"),
        ("f'{x}'", f"<string>:1:1: N holds f'{{x}}', {RUN}"),
        ("[x for x in y]", f"<string>:1:1: N holds [x for x in y], {RUN}"),
        ("a[0]", f"<string>:1:1: N holds a[0], {RUN}"),
        # A number longer than Python writes in decimal.
        pytest.param(
            "[1 + 0x" + "f" * 4000 + "]",
            f"<string>:1:1: N holds this expression, {RUN}",
            id="long",
        ),
    ],
)
def test_data(code, expected):
    assert str(told(data("N", node(code), node("N")))) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("-1", True),
        ("-2.5", True),
        ("-0", True),
        ("- 3", True),
        ("1", False),
        ("+1", False),
        ("~1", False),
        ("--1", False),
        ("-True", False),
        ("-'a'", False),
        ("-x", False),
        ("not 1", False),
    ],
)
def test_negative(code, expected):
    assert negative(node(code)) is expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("# a\nx = '# b'  # c\n", "[((1, 0), '# a'), ((2, 11), '# c')]"),
        ("", "[]"),
        # What Python cannot read.
        ("# a\nx = (\n", "[]"),
        ("# a\n  x\n y\n", "[]"),
        ("# a\nx = '''\n", "[]"),
    ],
)
def test_comment_tokens(source, expected):
    assert places(comment_tokens(source)) == expected


def places(found: list) -> str:
    """Where each token starts and what it is."""
    return str([(token.start, token.string) for token in found])


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("# one\nx = 1\n", {2: "one"}),
        ("# one\n#two\n#  three \nx = 1\n", {4: "one\ntwo\n three "}),
        ("if x:\n    # in\n    y = 1\n", {3: "in"}),
        ("#\nx = 1\n", {2: ""}),
        # A blank line ends them, and one that is only spaces is blank.
        ("# one\n\nx = 1\n", {}),
        ("# one\n   \n# two\nx = 1\n", {4: "two"}),
        # Those of one line are not of the next.
        ("# one\nx = 1\ny = 2\n", {2: "one"}),
        ("x = 1  # at the end\ny = 2\n", {}),
        ("x = 1\n# last\n", {}),
        ("x = '''\n# text\n'''\ny = 2\n", {}),
        # Python does not end a line at a form feed.
        ("x = 'a\fb'\n# one\ny = 1\n", {3: "one"}),
        ("# one\nx = (\n", {}),
    ],
)
def test_comments(source, expected):
    assert comments(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("x = 1  # state: Charge\n", {1: "Charge"}),
        ("x = 1\ny = 2 # state:   Charge card \n", {2: "Charge card"}),
        ("x = 1  # state: 支払い #1\n", {1: "支払い #1"}),
        ("x = 1  # state: A\ny = 2  # state: B\n", {1: "A", 2: "B"}),
        ("x = '# state: A'\n", {}),
        # Comments of other words.
        ("x = 1  # statement: A\n", {}),
        ("x = 1  # the state: A\n", {}),
        ("x = 1  # state A\n", {}),
        ("", {}),
    ],
)
def test_state_names(source, expected):
    assert state_names(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("\nx = 1  #state: A\n", f"<string>:2:8: {AT_THE_END}"),
        ("x = 1  # State: A\n", f"<string>:1:8: {AT_THE_END}"),
        ("x = 1  # states: A\n", f"<string>:1:8: {AT_THE_END}"),
        ("x = 1  # state : A\n", f"<string>:1:8: {AT_THE_END}"),
        ("x = 1  # state:A\n", f"<string>:1:8: {AT_THE_END}"),
        # Characters, not bytes.
        ("x = '日'  # state:\n", f"<string>:1:10: {AT_THE_END}"),
        (
            "x = 1  # state: \n",
            "<string>:1:8: # state: needs a name after it, such as # state: ChargeCard",
        ),
        (
            "if x:\n    # state: A\n    y = 1\n",
            (
                "<string>:2:5: # state: names the statement on its own line; write it at "
                "the end of that line"
            ),
        ),
    ],
)
def test_state_names_refuses(source, expected):
    assert str(state_names(source)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("a = b", {"a", "b"}),
        (
            "def f(c, *d, e=g, **h):\n    i",
            {"c", "d", "e", "g", "h", "i"},
        ),
        ("lambda o: 1", {"o"}),
        ("try:\n    1\nexcept E as i:\n    2", {"E", "i"}),
        ("try:\n    1\nexcept:\n    2", set()),
        # An attribute, an argument's name and text are no names.
        ("j.k(l=m, n='p')", {"j", "m"}),
        ("", set()),
    ],
)
def test_identifiers(source, expected):
    assert identifiers(ast.parse(source)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import sfnx", {"sfnx": "sfnx"}),
        ("import sfnx.aws", {"sfnx": "sfnx"}),
        ("import sfnx.aws as a", {"a": "sfnx.aws"}),
        (
            "from sfnx import task as t, wait",
            {"t": "sfnx.task", "wait": "sfnx.wait"},
        ),
        ("from sfnx.aws import sdk as aws", {"aws": "sfnx.aws.sdk"}),
        # The last import of a name is the one Python keeps.
        ("from a import x\nfrom b import x", {"x": "b.x"}),
        # What is not imported by a name of its own.
        ("from . import helper", {}),
        ("from .shop import helper", {}),
        ("def f():\n    import json", {}),
        ("x = 1", {}),
    ],
)
def test_imports(source, expected):
    assert imports(ast.parse(source)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "import a\nfrom shop.errors import *",
            "<string>:2:1: import the names you use from shop.errors instead of *",
        )
    ],
)
def test_imports_refuses(source, expected):
    assert str(imports(ast.parse(source))) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [("aws.sdk", "sfnx.aws.sdk"), ("missing.sdk", ""), ("aws()", "")],
)
def test_target_of(code, expected):
    assert target_of(node(code), NAMES) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("aws", "sfnx.aws"),
        ("aws.sdk.sqs", "sfnx.aws.sdk.sqs"),
        ("missing", None),
        ("missing.sdk", None),
        ("aws()", None),
        ("aws().sdk", None),
        ("aws[0].sdk", None),
        ("'aws'", None),
    ],
)
def test_qualified(code, expected):
    assert qualified(node(code), NAMES) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("Lambda", ["Lambda"]),
        ("Lambda.ServiceException", ["Lambda", "ServiceException"]),
        ("a.b.c", ["a", "b", "c"]),
        ("f().a", []),
        ("a[0].b", []),
        ("'a'.b", []),
        ("1", []),
    ],
)
def test_attributes(code, expected):
    assert attributes(node(code)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("A += 1", {"A"}),
        ("A = B = 1", {"A", "B"}),
        ("A, (B, *C) = x", {"A", "B", "C"}),
        ("if x:\n    A = 1\nelse:\n    B = 1", {"A", "B"}),
        ("for A in x: pass", {"A"}),
        ("with x as A: pass", {"A"}),
        ("try: pass\nexcept E as A: pass", {"A"}),
        ("del A", {"A"}),
        ("f(A := 1)", {"A"}),
        ("A['k'][0] = 1", {"A"}),
        ("del A['k']", {"A"}),
        ("A.append(1)", {"A"}),
        ("A['k'].update(x)", {"A"}),
        ("f(A)", set()),
        ("f().g()", set()),
        ("A", set()),
        ("[A for A in x]", set()),
        ("def f():\n    A = 1", set()),
        ("class C:\n    A = 1", set()),
    ],
)
def test_given_values(source, expected):
    assert given_values(ast.parse(source).body[0]) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (node("a"), "a"),
        (node("a.b[0]['k'].c"), "a"),
        (node("f().a"), ""),
        (node("1"), ""),
    ],
)
def test_based_on(written, expected):
    assert based_on(written) == expected


DERIVED = ast.parse(f"{POINT}class Q(P):\n    y: int")
CALLED = ast.parse("P = TypedDict('P', {})")


@pytest.mark.parametrize(
    ("tree", "classes", "expected"),
    [
        (ast.parse(POINT), [], "None"),
        (ast.parse("class E(Exception): pass\nclass F(E): pass"), [], "None"),
        (
            CALLED,
            [],
            "<string>:1:1: write P as a class: class P(TypedDict):",
        ),
        (
            DERIVED,
            DERIVED.body[:1],
            (
                "<string>:3:1: a TypedDict does not inherit; derive it from TypedDict "
                "directly and declare every field on the class"
            ),
        ),
    ],
)
def test_untypable(tree, classes, expected):
    assert str(untypable(tree, NAMES, classes)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "\nN += 1",
            (
                "<string>:1:1: N gets its value from line 2, which the compiler would "
                "have to run; assign it once, as N = ..., outside the machine"
            ),
        ),
    ],
)
def test_data_of_a_statement(source, expected):
    assert str(data("N", ast.parse(source).body[0], node("N"))) == expected
