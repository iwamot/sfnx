"""The methods of the compiler's Scope that only read what they are given."""

import ast
import copy
import itertools

import pytest

from sfnx.compiler import Flow, Scope
from sfnx.diagnostics import CompileError
from sfnx.expressions import expression
from sfnx.graph import Graph
from sfnx.jsontypes import NULL, NUMBER, of
from sfnx.module import module


def scope() -> Scope:
    """One of an empty function, which has compiled nothing yet."""
    read = module(ast.parse(""), "")
    return Scope(Graph(), {}, read, set(), set(), set(), set(), set())


def test_a_loop_with_else_is_refused_where_its_else_is():
    for head, extra in itertools.product(["for x in xs", "while x"], ["", "y = 2\n"]):
        for otherwise in [False, True]:
            code = f"{head}:\n    y = 1\n    {extra}"
            code += "\nelse:\n    y = 3\n" if otherwise else ""
            loop = ast.parse(code).body[0]
            assert isinstance(loop, (ast.For, ast.While))
            if not otherwise:
                scope().no_else(loop)
                continue
            with pytest.raises(CompileError, match="loops with else") as raised:
                scope().no_else(loop)
            assert code.splitlines()[raised.value.line - 1].strip() == "y = 3"


def test_a_flow_is_narrowed_in_the_types_proven_and_in_nothing_else():
    names = ["a", "b", "c"]
    wide = of(NULL)
    for size in range(len(names) + 1):
        for picked in itertools.combinations(names, size):
            proven = {name: of(NUMBER) for name in picked}
            start = Flow(
                {name: expression(f"${name}", type=wide) for name in names},
                {"a": wide},
                [({}, "Next")],
                {},
                {"b"},
            )
            given = copy.deepcopy(start)
            tails: list[tuple[dict[str, object], str]] = [({}, "Default")]
            found = scope().narrow_flow(start, proven, tails)
            for name in names:
                assert found.bindings[name].code == f"${name}"
                assert found.bindings[name].type == proven.get(name, wide)
            assert found.tails is tails
            assert found.declared == start.declared
            assert found.partial == start.partial
            # What the branch does next is not seen by the flow it left.
            found.bindings.clear()
            found.declared.clear()
            found.functions["f"] = ast.parse("def f(): pass").body[0]
            found.partial.clear()
            assert start == given
