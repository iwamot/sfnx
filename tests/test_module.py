"""What each function of sfnx.module reads from the source of a module, against
what Python gives when it runs the same module."""

import ast
import io
import itertools
import tokenize
import types
import typing

import pytest

from sfnx.diagnostics import CompileError
from sfnx.jsontypes import BOOLEAN, NUMBER, OBJECT, STRING, Type, of
from sfnx.module import (
    Constant,
    comments,
    constants,
    data,
    holds,
    identifiers,
    imports,
    module,
    negative,
    qualified,
    requirement,
    state_names,
    typed,
    typed_dict,
    written_as_call,
)

IMPORTS = {
    "import sfnx": {"sfnx": "sfnx"},
    "import sfnx.aws": {"sfnx": "sfnx"},
    "import sfnx.aws as a": {"a": "sfnx.aws"},
    "from sfnx import aws": {"aws": "sfnx.aws"},
    "from sfnx import task as t, wait": {"t": "sfnx.task", "wait": "sfnx.wait"},
    "from sfnx.aws import sdk as aws": {"aws": "sfnx.aws.sdk"},
    "from . import helper": {},
    "def f():\n    import json": {},
}


def expr(code: str) -> ast.expr:
    return ast.parse(code, mode="eval").body


def test_an_import_binds_the_names_python_binds():
    for one, other in itertools.product(IMPORTS, repeat=2):
        assert imports(ast.parse(f"{one}\n{other}\n")) == IMPORTS[one] | IMPORTS[other]
        with pytest.raises(CompileError, match="names you use from sfnx instead of"):
            imports(ast.parse(f"{one}\nfrom sfnx import *\n{other}\n"))


def test_a_dotted_name_is_what_its_start_imports():
    names = {"aws": "sfnx.aws", "s": "sfnx"}
    for start, rest in itertools.product(["aws", "s", "x"], ["", ".a", ".a.b"]):
        found = qualified(expr(start + rest), names)
        assert found == (names[start] + rest if start in names else None)
        for other in [f"{start}()", f"{start}{rest}[0]", f"f({start}).a"]:
            assert qualified(expr(other), names) is None


def test_an_identifier_is_any_name_bound_or_read():
    sources = {
        "a = b": {"a", "b"},
        "def f(c, *d, e=g):\n    h": {"c", "d", "e", "g", "h"},
        "try:\n    1\nexcept E as i:\n    2": {"E", "i"},
        "j.k(l=m)": {"j", "m"},
        "'n'": set(),
        "lambda o: 1": {"o"},
    }
    for one, other in itertools.product(sources, repeat=2):
        found = identifiers(ast.parse(f"{one}\n{other}\n"))
        assert found == sources[one] | sources[other]


# Values JSON has, each a value written out, and what is computed in place.
WRITTEN = ["1", "-2.5", "'a'", "None", "[1, [True]]", "{'k': {'l': -1}}"]
COMPUTED = [
    "(1, 2)",
    "f()",
    "1 + 1",
    "-True",
    "not 1",
    "[x for x in y]",
    "f'{x}'",
    "+1",
    "-x",
]


def test_only_a_minus_before_a_number_is_a_negative_number():
    for code in ["-1", "-2.5", "-0", "- 3"]:
        assert negative(expr(code))
    for code in ["1", "-True", "--1", "+1", "~1", "-x", "-'a'", "not 1"]:
        assert not negative(expr(code))


def test_a_name_outside_the_machine_holds_only_what_is_written_out():
    node = expr("N")
    for value in WRITTEN:
        tree = expr(value)
        assert data("N", tree, node) is tree
    for computed, around in itertools.product(
        COMPUTED, ["{}", "[1, {}]", "{{'k': {}}}"]
    ):
        with pytest.raises(CompileError, match="N holds .*would have to run") as raised:
            data("N", expr(around.format(computed)), node)
        assert (raised.value.line, raised.value.column) == (1, 1)


ASSIGNED = ["A = 1", "A = 2", "B: int = 3", "B = A", "C = [A, B]", "C: list", "A.b = 4"]
ASSIGNED += ["A = B = 5", "if A:\n    B = 6", "A, B = 7, 8"]


def test_constants_are_the_last_values_written_with_what_was_in_scope():
    for lines in itertools.product(ASSIGNED, repeat=3):
        found = constants(ast.parse("\n".join(lines)))
        expected: dict[str, tuple[str, str | None, list[str]]] = {}
        for line in lines:
            target, _, value = line.partition(" = ")
            name, _, declared = target.partition(": ")
            if name in {"A", "B", "C"} and value and " = " not in value:
                expected[name] = (value, declared or None, list(expected))
        assert {
            name: (
                ast.unparse(c.value),
                c.declared and ast.unparse(c.declared),
                list(c.scope),
            )
            for name, c in found.items()
        } == expected


def constant(value: str, scope: dict[str, Constant]) -> Constant:
    return Constant(expr(value), None, scope)


def test_a_name_holds_what_it_held_on_the_line_that_reads_it():
    for first, second in itertools.product(WRITTEN, repeat=2):
        above = {"A": constant(first, {})}
        named = {**above, "B": constant("A", above), "C": constant(second, above)}
        # A is assigned again below the line of B.
        below = {**named, "A": constant(second, named), "D": constant("B", named)}
        for name, value in {"A": second, "B": first, "C": second, "D": first}.items():
            assert ast.unparse(holds(expr(name), below)) == ast.unparse(expr(value))
        for other in ["x", "A.b", "[A]", "1"]:
            node = expr(other)
            assert holds(node, below) is node
    with pytest.raises(CompileError, match="A holds f\\(\\)"):
        holds(expr("B"), {"B": constant("A", {"A": constant("f()", {})})})


LINES = ["# one", "#two", "    # three ", "", "   ", "x = 1", "y = 2  # not above", "#"]


def test_a_comment_is_of_the_line_of_code_right_below_it():
    for lines in itertools.product(LINES, repeat=4):
        lines = ["if 1:\n    # in\n    z = 0", *(line.strip() for line in lines)]
        source = "\n".join(lines) + "\n"
        found = comments(source)
        numbered = source.splitlines()
        assert 3 in found and found[3] == "in"
        for number, line in enumerate(numbered, 1):
            above = list(
                itertools.takewhile(
                    lambda text: text.lstrip().startswith("#"),
                    reversed(numbered[: number - 1]),
                )
            )
            code = line.strip() and not line.lstrip().startswith("#")
            texts = [text.strip()[1:].removeprefix(" ") for text in reversed(above)]
            assert found.get(number) == ("\n".join(texts) if code and above else None)
    assert comments('x = """\n# in a string\n"""\ny = 2\n') == {}


def test_a_state_is_named_at_the_end_of_the_line_of_its_statement():
    names = ["Charge", "Charge card", "支払い", "a#b", "  A "]
    for one, other in itertools.product(names, repeat=2):
        source = f"x = 1  # state: {one}\n# above\ny = '# state: no'\nz = 2 # state: {other}\n"
        assert state_names(source) == {1: one.strip(), 4: other.strip()}
    wrong = ["#state: A", "# State: A", "# states: A", "# state : A", "# state:A"]
    for comment, start in itertools.product(wrong, ["", "x = 1  "]):
        with pytest.raises(
            CompileError, match="a state is named with # state: N"
        ) as at:
            state_names(f"\n{start}{comment}\n")
        assert (at.value.line, at.value.column) == (2, len(start) + 1)
    with pytest.raises(CompileError, match="names the statement on its own line"):
        state_names("# state: A\nx = 1\n")
    with pytest.raises(CompileError, match="needs a name after it"):
        state_names("x = 1  # state: \n")
    for ordinary in ["# statement: A", "# the state: A", "# state", "# state A"]:
        assert state_names(f"x = 1  {ordinary}\n") == {}


NAMES = {
    "TypedDict": "typing.TypedDict",
    "Extended": "typing_extensions.TypedDict",
    "NotRequired": "typing.NotRequired",
    "Required": "typing.Required",
    "typing": "typing",
}


def test_what_is_inside_not_required_is_the_type():
    for wrapper in ["NotRequired", "Required", "typing.NotRequired", "typing.Required"]:
        for inner in ["int", "list[int]", "str | None"]:
            found = requirement(expr(f"{wrapper}[{inner}]"), NAMES)
            assert ast.unparse(found) == inner
    for other in ["int", "list[int]", "NotRequired", "Other[int]", "Required.x[int]"]:
        node = expr(other)
        assert requirement(node, NAMES) is node


def test_a_typed_dict_written_as_a_call_is_named():
    for call in ["TypedDict", "Extended", "typing.TypedDict"]:
        for line in [f"P = {call}('P', {{}})", f"P: type = {call}('P', {{}})"]:
            assert written_as_call(ast.parse(line).body[0], NAMES) == "P"
        for line in [f"P = Q = {call}('P', {{}})", f"{call}('P', {{}})", f"P = {call}"]:
            assert written_as_call(ast.parse(line).body[0], NAMES) is None
        line = f"a.P = {call}('P', {{}})"
        assert written_as_call(ast.parse(line).body[0], NAMES) is None
    assert written_as_call(ast.parse("P = dict('P', {})").body[0], NAMES) is None


KINDS = {"int": NUMBER, "str": STRING, "bool": BOOLEAN, "float": NUMBER}


def declared(source: str) -> ast.ClassDef:
    (node,) = ast.parse(source).body
    assert isinstance(node, ast.ClassDef)
    return node


def test_a_typed_dict_is_an_object_of_the_fields_python_declares():
    above = {"Above": of(OBJECT)}
    wrappers = ["{}", "NotRequired[{}]", "typing.Required[{}]"]
    for total, one, other, wrapper in itertools.product(
        ["", ", total=False", ", total=True"], KINDS, [*KINDS, "Above"], wrappers
    ):
        source = (
            f'class P(TypedDict{total}):\n    """A point."""\n'
            f"    x: {wrapper.format(one)}\n    y: {other}\n    pass\n"
        )
        found = typed_dict(declared(source), NAMES, above, {"P"})
        scope: dict[str, object] = {
            "TypedDict": typing.TypedDict,
            "NotRequired": typing.NotRequired,
            "typing": typing,
            "Above": dict,
        }
        exec(compile(source, "module", "exec"), scope)
        assert found.kinds == {OBJECT}
        assert found.fields is not None
        assert list(dict(found.fields)) == list(typing.get_type_hints(scope["P"]))
        assert found.field("x") == of(KINDS[one])
        assert found.field("y") == (
            of(OBJECT) if other == "Above" else of(KINDS[other])
        )


def test_a_typed_dict_the_types_here_do_not_hold_is_refused():
    refused = {
        "class P(TypedDict, Other):\n    x: int": "does not inherit",
        "class P(TypedDict, total=x):\n    x: int": "total=False here and no other",
        "class P(TypedDict, closed=True):\n    x: int": "total=False here and no other",
        "class P(TypedDict):\n    x: int = 1": "declares its fields only",
        "class P(TypedDict):\n    x = 1": "declares its fields only",
        "class P(TypedDict):\n    def f(self): pass": "declares its fields only",
        "class P(TypedDict):\n    x: P": "recursive TypedDicts are not supported",
        "class P(TypedDict):\n    x: list[Q]": "recursive TypedDicts are not supported",
        "class P(TypedDict):\n    x: complex": "annotate with",
    }
    for source, message in refused.items():
        with pytest.raises(CompileError, match=message):
            typed_dict(declared(source), NAMES, {}, {"P", "Q"})


def test_the_typed_dicts_of_a_module_name_the_ones_above_them():
    point = "class P(TypedDict):\n    x: int\n"
    line = "class L({}):\n    a: P\n    b: list[P]\n"
    for base in ["TypedDict", "Extended", "typing.TypedDict"]:
        for other in ["", "class E(Exception): pass\n", "P2 = 1\n"]:
            found = typed(ast.parse(point + other + line.format(base)), NAMES)
            assert list(found) == ["P", "L"]
            assert found["L"].field("a") == found["P"]
            items = found["L"].field("b")
            assert items is not None and items.items == found["P"]
            with pytest.raises(CompileError, match="recursive TypedDicts"):
                typed(ast.parse(line.format(base) + other + point), NAMES)
    with pytest.raises(CompileError, match="a TypedDict does not inherit"):
        typed(ast.parse(point + "class L(P):\n    y: int\n"), NAMES)
    with pytest.raises(
        CompileError, match=r"write P as a class: class P\(TypedDict\):"
    ):
        typed(ast.parse("P = TypedDict('P', {'x': int})"), NAMES)
    assert typed(ast.parse("class E(Exception): pass\nx = 1"), NAMES) == {}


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


def test_a_module_holds_what_is_at_its_top_level():
    given = MODULE
    found = module(ast.parse(given), given)
    scope = types.ModuleType("scope")
    exec(compile(given, "module", "exec"), vars(scope))
    top = {n: v for n, v in vars(scope).items() if not n.startswith("__")}
    assert {*found.names, *found.classes, *found.functions, *found.constants} == set(
        top
    )
    assert list(found.classes) == list(found.typed) == ["P"]
    assert list(found.functions) == ["pay"]
    assert ast.literal_eval(found.constants["LIMIT"].value) == top["LIMIT"]
    assert found.typed["P"] == Type(
        frozenset({OBJECT}), fields=(("x", of(NUMBER)),), values=found.typed["P"].values
    )
    spelled = {
        token.string
        for token in tokenize.generate_tokens(io.StringIO(given).readline)
        if token.type == tokenize.NAME
    }
    assert found.identifiers <= spelled
    assert {"LIMIT", "input", "_n"} <= found.identifiers
    assert found.spellings == {"_n": "n"}
    assert found.comments == {13: "Pay for it."}
    assert found.state_names == {15: "Limit"}
    assert found.named == {}
