"""The methods of the compiler's Scope that only read what they are given."""

import ast
import copy
import itertools

import pytest

from sfnx.compiler import Flow, Pending, Scope
from sfnx.diagnostics import CompileError
from sfnx.expressions import Expr, expression, literal
from sfnx.graph import Graph
from sfnx.jsontypes import NULL, NUMBER, of
from sfnx.locations import Origin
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


def test_pending_assignments_are_what_was_assigned_last_in_that_order():
    named, other = ast.parse("a = 1\nb = 2").body
    ways: list[tuple[str, ast.stmt, Expr | None]] = [
        ("a", named, literal("in the state")),
        ("a", other, None),
        ("b", named, None),
        ("b", other, literal("in the state")),
    ]
    for size in range(1, 5):
        for given in itertools.product(ways, repeat=size):
            pending = Pending(named=("Name", named))
            for number, (name, statement, elsewhere) in enumerate(given):
                before = copy.deepcopy(pending.values)
                added = pending.adding(
                    name,
                    literal(number),
                    statement,
                    Origin(statement, str(number)),
                    statement,
                    folded=elsewhere,
                    caught=elsewhere,
                )
                assert pending.values == before
                pending = added
            names = [name for name, _, _ in given]
            last = {name: at for at, name in enumerate(names)}
            in_order = sorted(last, key=lambda name: last[name])
            assert [*pending.values.items()] == [
                (name, literal(last[name])) for name in in_order
            ]
            assert pending.first == names[0]
            assert pending.node is given[0][1]
            assert [o.role for o in pending.origins] == [*map(str, range(size))]
            assert pending.own == {n for n, by, _ in given if by is named}
            # What a name took before is not left where the new value cannot go.
            for elsewhere in [pending.folded, pending.caught]:
                assert elsewhere.keys() == {n for n in last if given[last[n]][2]}


def test_assignments_wait_once_there_is_one():
    assert not Pending()
    assert not Pending(remarks=("why",), named=("Name", ast.Pass()))
    assert Pending({"a": literal(None)})


def test_a_transition_holds_what_runs_only_along_it_and_fails_as_it_would_after():
    safe = expression("$x", defined=True, total=True)
    failing = expression("$number($x)", defined=True)
    missing = expression("$x.k", total=True)
    handlers = [
        [],
        ["States.TaskFailed"],
        ["States.ALL"],
        ["States.QueryEvaluationError"],
    ]
    for size in range(3):
        for picked in itertools.product([safe, failing, missing], repeat=size):
            values = list(picked)
            cannot_fail = all(value is safe for value in values)
            for key in ["Next", "Default"]:
                assert scope().can_hold({}, key, values)
                assert scope().can_hold({"Type": "Pass"}, key, values)
                assert scope().can_hold({"Type": "Wait"}, key, values)
                assert not scope().can_hold({"Type": "Succeed"}, key, values)
                choice = scope().can_hold({"Type": "Choice"}, key, values)
                assert choice is (key == "Default")
            for kind, field, names in itertools.product(
                ["Task", "Parallel", "Map"], ["Catch", "Retry"], handlers
            ):
                state: dict[str, object] = {"Type": kind}
                if names:
                    state[field] = [{"ErrorEquals": names}]
                # A handler of these would take a failure of the values.
                takes = names in [["States.ALL"], ["States.QueryEvaluationError"]]
                held = scope().can_hold(state, "Next", values)
                assert held is (cannot_fail or not takes), (state, values)


def test_values_hold_still_unless_one_reads_its_state_or_what_is_not_known():
    still = [
        "1",
        "$x",
        "$now()",
        "$random()",
        "$states.context.Execution.Id",
        "$states.context.StateMachine.Name",
    ]
    moving = [
        "$states",
        "$states.context",
        "$states.context.State.Name",
        "$x & $states.context.State.EnteredTime",
        "$eval($x)",
        "$x +",
    ]
    for size in range(4):
        for codes in itertools.product([*still, *moving], repeat=size):
            found = scope().holds_still([expression(code) for code in codes])
            assert found is not any(code in moving for code in codes), codes
