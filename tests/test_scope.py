"""What the compiler's Scope decides from what it is given."""

import ast
import copy
import itertools
import json

import pytest

from sfnx.compiler import (
    MAX_WIDENING,
    Flow,
    Pending,
    Scope,
    after_branches,
    gives_way,
    got_further,
    shorter,
    widening,
)
from sfnx.diagnostics import CompileError
from sfnx.expressions import Expr, expression, literal
from sfnx.graph import Graph
from sfnx.jsontypes import BOOLEAN, NULL, NUMBER, STRING, Type, of
from sfnx.locations import PREFIX, Locations, Origin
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


def function(code: str) -> ast.FunctionDef:
    [node] = ast.parse(code).body
    assert isinstance(node, ast.FunctionDef)
    return node


def test_after_branches_is_what_holds_on_every_one_that_gets_there():
    bound = [
        None,
        expression("$a", type=of(NUMBER)),
        expression("$a", type=of(NULL), boolean=True),
        expression("$a", boolean=True),
        expression("$b", type=of(NUMBER)),
    ]
    defined = [None, function("def f(): pass"), function("def f(): return 1")]
    declared = [None, of(NUMBER), of(STRING)]
    ways = [*itertools.product(bound, defined, declared)]
    alone = [(way,) for way in ways]
    for picked in [*alone, *itertools.product(ways, repeat=2)]:
        paths = [
            Flow(
                {"a": variable} if variable else {},
                {"a": kind} if kind else {},
                [({"nth": nth}, "Next"), ({"nth": nth}, "Default")],
                {"f": node} if node else {},
                {f"before {nth}"},
            )
            for nth, (variable, node, kind) in enumerate(picked)
        ]
        before = copy.deepcopy([(p.bindings, p.tails, p.partial) for p in paths])
        found = after_branches(paths)
        assert [(p.bindings, p.tails, p.partial) for p in paths] == before

        variables = [variable for variable, _, _ in picked]
        partly = {f"before {nth}" for nth in range(len(paths))}
        if len({v and v.code for v in variables}) == 1 and variables[0]:
            kept = found.bindings["a"]
            assert kept.code == variables[0].code
            assert kept.boolean == all(v and v.boolean for v in variables)
            kinds = [v.type.kinds if v and v.type else None for v in variables]
            assert (kept.type.kinds if kept.type else None) == (
                None if None in kinds else {k for each in kinds for k in each or ()}
            )
        else:
            assert not found.bindings
            partly |= {"a"} if any(variables) else set()
        nodes = [node for _, node, _ in picked]
        if nodes[0] and all(node is nodes[0] for node in nodes):
            assert found.functions["f"] is nodes[0]
        else:
            assert not found.functions
            partly |= {"f"} if any(nodes) else set()
        assert found.partial == partly
        said = [kind for _, _, kind in picked if kind]
        assert {n: t.kinds for n, t in found.declared.items()} == (
            {"a": {k for kind in said for k in kind.kinds}} if said else {}
        )
        assert found.tails == [tail for path in paths for tail in path.tails]


def test_a_first_value_goes_where_the_state_still_fails_as_it_would():
    sure = literal("written")
    failing = expression("$number($x)", defined=True)
    missing = expression("$x.k", total=True)
    changing = expression("$random()", defined=True, total=True)
    reads = expression("$v + 1")
    passes_by = expression("$c ? $v : 1")
    apart = expression("2")
    for value, others in itertools.product(
        [reads, passes_by, apart], [[], [apart], [failing, missing], [changing]]
    ):
        assert gives_way(sure, value, "v", others)
        # The new value evaluates it, or another name takes it whole.
        assert gives_way(failing, value, "v", others) is (
            value is reads or failing in others
        )
        # What reads an undefined one may not fail.
        assert gives_way(missing, value, "v", others) is (missing in others)
        assert not gives_way(changing, value, "v", others)


def test_a_loop_is_tried_with_the_types_it_needs_until_they_keep_changing():
    kinds: list[Type | None] = [None, of(NUMBER), of(STRING)]
    for of_a, of_b, head_a, head_b in itertools.product(kinds, repeat=4):
        needed, head = {"a": of_a, "b": of_b}, {"a": head_a, "b": head_b, "c": None}
        for attempts in [1, MAX_WIDENING - 1]:
            assert widening(needed, head, attempts) == needed
        for attempts in [MAX_WIDENING, MAX_WIDENING + 1]:
            found = widening(needed, head, attempts)
            assert found.keys() == needed.keys()
            for name, kind in found.items():
                assert kind is None or kind == needed[name] == head[name]
                assert kind == needed[name] or needed[name] != head[name]


def test_only_one_of_two_attempts_got_further_unless_both_stopped_at_one_place():
    places = [*itertools.product([1, 2, 10], repeat=2)]
    errors = [CompileError("wrong", line=line, column=at) for line, at in places]
    for nth, first in enumerate(errors):
        for later, second in enumerate(errors):
            assert got_further(second, first) is (later > nth)


def test_a_pass_is_named_after_the_first_name_unless_it_only_moves_a_loop_on():
    node = ast.Pass()
    for size in range(1, 5):
        for roles in itertools.product(["value", "loop step"], repeat=size):
            pending = Pending()
            for nth, role in enumerate(roles):
                origin = Origin(node, role)
                pending = pending.adding(f"n{nth}", literal(nth), node, origin, None)
            assert pending.base == ("n0" if "value" in roles else "next")


def test_long_values_are_bound_only_where_that_makes_the_whole_shorter():
    values = {
        "a": expression("$sum($filter($xs, function($x) { $x > 10 }))"),
        "b": expression("$join($map($xs, $string), ', and then ')"),
        "c": expression("$k"),
    }

    def reading(names: tuple[str, ...], placed: dict[str, Expr]) -> Expr:
        codes = [f"({placed[n].code})" if n in placed else f"${n}" for n in names]
        return expression(" & ".join(["$z", *codes]))

    for size in range(5):
        for names in itertools.product(values, repeat=size):
            plain, whole = reading(names, {}), reading(names, values)
            found = scope().binding_long(
                whole, plain, values, lambda placed, names=names: reading(names, placed)
            )
            again = {n for n in names if n != "c" and names.count(n) > 1}
            assert {n for n in values if f"${n} := " in found.code} == again
            assert shorter(found, whole) is bool(again)
            for name in again:
                assert found.code.count(values[name].code) == 1
            # Where the others cannot be written in place, nothing is bound.
            if again and again != set(values):
                kept = scope().binding_long(whole, plain, values, lambda _: None)
                assert kept is whole


def test_pending_assignments_are_there_from_the_first_to_the_last():
    """Neither a comment nor a name of their Pass is an assignment, and one
    that takes the place of another leaves some."""
    node = ast.parse("a = 1").body[0]
    for remarks, named in itertools.product([(), ("why",)], [None, ("Name", node)]):
        pending = Pending(remarks=remarks, named=named)
        assert not pending
        for name in ["a", "a", "b"]:
            pending = pending.adding(name, literal(None), node, Origin(node), node)
            assert pending


def test_the_options_of_a_call_are_the_ones_it_takes_as_written():
    names = ["retry", "label", "batch"]
    for size, allowed_size in itertools.product(range(4), repeat=2):
        for given, allowed in itertools.product(
            itertools.permutations(names, size),
            itertools.combinations(names, allowed_size),
        ):
            written = ", ".join(f"{name}={name}_value" for name in given)
            node = ast.parse(f"m(f, xs, {written})", mode="eval").body
            assert isinstance(node, ast.Call)
            unknown = [k for k in node.keywords if k.arg not in allowed]
            if not unknown:
                found = scope().options(node, {*allowed})
                assert [*found.items()] == [(k.arg, k.value) for k in node.keywords]
                continue
            with pytest.raises(CompileError, match="this map takes ") as raised:
                scope().options(node, {*allowed})
            assert raised.value.column == unknown[0].col_offset + 1
    # What ** unpacks names no option here.
    node = ast.parse("m(f, xs, **given)", mode="eval").body
    assert isinstance(node, ast.Call)
    with pytest.raises(CompileError, match="this map takes "):
        scope().options(node, {*names})


def test_the_counts_of_a_map_are_the_numbers_step_functions_takes():
    """A limit of concurrency and a tolerated count are whole numbers from 0
    on, and a tolerated percentage is a number from 0 to 100."""
    fields = {
        "max_concurrency": "MaxConcurrency",
        "tolerated_failure_count": "ToleratedFailureCount",
        "tolerated_failure_percentage": "ToleratedFailurePercentage",
    }
    whole = {"0": True, "1": True, "101": True, "-1": False, "2.5": False}
    percentage = {"0": True, "2.5": True, "100": True, "-1": False, "100.5": False}
    either = {"n": True, "n + 1": True, "unknown": True}
    either |= dict.fromkeys(["None", "True", "'5'", "s", "t", "maybe", "[1]"], False)
    given = scope()
    kinds: dict[str, Type | None] = {
        "n": of(NUMBER),
        "s": of(STRING),
        "t": of(BOOLEAN),
        "maybe": Type(frozenset({NUMBER, NULL})),
        "unknown": None,
    }
    given.bindings.update(
        {name: expression(f"${name}", type=kind) for name, kind in kinds.items()}
    )
    taken: dict[str, list[ast.expr]] = {}
    for name in fields:
        own = percentage if name.endswith("percentage") else whole
        taken[name] = []
        for code, valid in {**own, **either}.items():
            node = ast.parse(code, mode="eval").body
            if valid:
                taken[name].append(node)
                continue
            with pytest.raises(CompileError, match=f"{name} is a .*number"):
                given.counts(given.translator, {name: node})
    other = ast.parse("[]", mode="eval").body
    for size in range(len(fields) + 1):
        for names in itertools.combinations(fields, size):
            for nodes in itertools.product(*(taken[name] for name in names)):
                found = {"retry": other, **dict(zip(names, nodes, strict=True))}
                assert given.counts(given.translator, found) == {
                    fields[name]: given.translator.expr(node)
                    for name, node in zip(names, nodes, strict=True)
                }


def test_a_state_is_located_at_each_statement_it_comes_from_where_that_is_kept():
    source = "a = '日😀'; b = 2\nif a:\n    c = [\n        3,\n    ]"
    first, second, branch = ast.parse(source).body
    assert isinstance(branch, ast.If)
    places = {
        Origin(first): {"at": "1:1-1:9"},
        Origin(second): {"at": "1:11-1:16"},
        Origin(branch, header=True): {"at": "2:1-2:6"},
        Origin(branch, "loop step", header=True): {
            "at": "2:1-2:6",
            "role": "loop step",
        },
        Origin(branch.body[0]): {"at": "3:5-5:6"},
    }
    kept = scope()
    kept.locations = Locations(source, "日/app.py")
    for size in range(1, 4):
        for origins in itertools.product(places, repeat=size):
            assert scope().located([*origins]) is None
            line = kept.located([*origins])
            assert line is not None and line.startswith(PREFIX) and "\n" not in line
            assert json.loads(line.removeprefix(PREFIX)) == {
                "file": "日/app.py",
                "spans": [places[origin] for origin in dict.fromkeys(origins)],
            }


def test_what_holds_assignments_keeps_its_comment_and_ends_with_one_source_line():
    source = "a = 1\nb = 2\nc = 3"
    origins = [Origin(node) for node in ast.parse(source).body]
    kept = scope()
    kept.locations = Locations(source, "app.py")
    some = [
        [*picked]
        for size in range(3)
        for picked in itertools.permutations(origins, size)
    ]
    written = [None, "", "why", "why\n\nand how", f"about {PREFIX}"]
    remarks = [[], ["# a"], ["a", "b\nc"]]
    rest = {"Next": "Done", "Assign": {"a": 1}}
    for given, before, added in itertools.product([None, kept], some, some):
        for comment, noted in itertools.product(written, remarks):
            where = kept.located([*before]) if given and before else None
            own = [text for text in (comment, where) if text is not None]
            holder: dict[str, object] = {"Type": "Pass", **copy.deepcopy(rest)}
            if own:
                holder["Comment"] = "\n".join(own)
            start = copy.deepcopy(holder)
            (given or scope()).describe(holder, [*added], [*noted])
            assert {k: v for k, v in holder.items() if k != "Comment"} == {
                k: v for k, v in start.items() if k != "Comment"
            }
            lines = [*([] if comment is None else [comment]), *noted]
            if given is None:
                assert holder.get("Comment") == ("\n".join(lines) if lines else None)
                continue
            assert holder["Comment"] == "\n".join(
                [*lines, kept.locations.line([*before, *added])]
            )
