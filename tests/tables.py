"""What the rows of the tests of the translation are written with: expressions
as they are given and expected, and the nodes of Python code."""

import ast
from dataclasses import fields, is_dataclass

from sfnx.expressions_logic import ADD, ATOM, CONDITIONAL, UNARY, WRITTEN, Expr
from sfnx.jsontypes_logic import (
    ARRAY,
    BOOLEAN,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    of,
)

NUM = of(NUMBER)
TEXT = of(STRING)
BOOL = of(BOOLEAN)
NOTHING = of(NULL)
LIST = of(ARRAY)
DICT = of(OBJECT)
NUMS = of(ARRAY, items=of(NUMBER))
TEXTS = of(ARRAY, items=of(STRING))
EITHER = Type(frozenset({ARRAY, NUMBER}))


def js(
    code: str,
    variables: str = "",
    precedence: int = ATOM,
    type: Type | None = None,
    boolean: bool = False,
    constructor: bool = False,
    defined: bool = False,
    total: bool = False,
) -> Expr:
    """An expression whose template is its code."""
    return Expr(
        code,
        "{% " + code + " %}",
        frozenset(variables.split()),
        precedence,
        type,
        boolean,
        constructor,
        defined,
        total,
    )


# Variables, each of a type of its own.
N = js("$n", "n", type=NUM, defined=True, total=True)
M = js("$m", "m", type=NUM, defined=True, total=True)
S = js("$s", "s", type=TEXT, defined=True, total=True)
T = js("$t", "t", type=BOOL, boolean=True, defined=True, total=True)
L = js("$l", "l", type=LIST, defined=True, total=True)
D = js("$d", "d", type=DICT, defined=True, total=True)
X = js("$x", "x", defined=True, total=True)
# What may be undefined, what may fail, and what binds loosely.
MISSING = js("$o.a", "o", total=True)
FAILING = js("$number($s)", "s", type=NUM, defined=True)
SUM = js("$n + $m", "n m", ADD, NUM, defined=True)
PICKED = js("$t ? $n : $m", "t n m", CONDITIONAL, NUM, defined=True, total=True)
BY_HAND = js("$x ? 1", "x", WRITTEN)
# Values written in the source.
ONE = Expr("1", 1, type=NUM, defined=True, total=True)
TWO = Expr("2", 2, type=NUM, defined=True, total=True)
THREE = Expr("3", 3, type=NUM, defined=True, total=True)
MINUS = Expr("-1", -1, precedence=UNARY, type=NUM, defined=True, total=True)
HALF = Expr("2.5", 2.5, type=NUM, defined=True, total=True)
A = Expr("'a'", "a", type=TEXT, defined=True, total=True)
B = Expr("'b'", "b", type=TEXT, defined=True, total=True)
YES = Expr("true", True, type=BOOL, boolean=True, defined=True, total=True)
NO = Expr("false", False, type=BOOL, boolean=True, defined=True, total=True)
NONE = Expr("null", None, type=NOTHING, defined=True, total=True)
EMPTY = Expr("[]", [], type=LIST, constructor=True, defined=True, total=True)
ONES = Expr("[1]", [1], type=LIST, constructor=True, defined=True, total=True)
READING = Expr(
    "[$n]",
    ["{% $n %}"],
    frozenset({"n"}),
    type=LIST,
    constructor=True,
    defined=True,
    total=True,
)


def text(value: str, code: str) -> Expr:
    """A text written in the source."""
    return Expr(code, value, type=TEXT, defined=True, total=True)


def node(code: str) -> ast.expr:
    """The node of an expression written in Python."""
    return ast.parse(code, mode="eval").body


def called(code: str) -> ast.Call:
    """The node of a call written in Python."""
    tree = node(code)
    assert isinstance(tree, ast.Call)
    return tree


def line(code: str) -> ast.stmt:
    """The node of a statement written in Python, at the start of its lines."""
    [statement] = ast.parse(code).body
    return statement


def written[T: ast.AST](kind: type[T], code: str) -> T:
    """The first node of a kind in Python code."""
    return next(each for each in ast.walk(ast.parse(code)) if isinstance(each, kind))


def lines(code: str) -> list[ast.stmt]:
    """The nodes of statements written in Python."""
    return ast.parse(code).body


def function(code: str) -> ast.FunctionDef:
    """The node of a function written in Python."""
    statement = line(code)
    assert isinstance(statement, ast.FunctionDef)
    return statement


def first_for(code: str) -> ast.comprehension:
    """The first for of a comprehension written in Python."""
    tree = node(code)
    assert isinstance(tree, (ast.ListComp, ast.DictComp, ast.GeneratorExp))
    return tree.generators[0]


def dumped(found: ast.AST) -> str:
    """A node as its class and its fields, and where it is written."""
    return ast.dump(found, include_attributes=True)


def told(found: object) -> object:
    """What a function gives, with each node of it as its source, as a node is
    equal to itself alone, and an object that holds nodes as its fields."""
    if isinstance(found, ast.AST):
        return ast.unparse(found)
    if isinstance(found, tuple):
        return tuple(told(each) for each in found)
    if isinstance(found, list):
        return [told(each) for each in found]
    if isinstance(found, dict):
        return {name: told(each) for name, each in found.items()}
    if is_dataclass(found):
        return tuple(told(getattr(found, each.name)) for each in fields(found))
    return found
