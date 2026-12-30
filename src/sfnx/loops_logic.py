"""Loops and branches: where control is after them, and what holds at the head of
a loop."""

import ast
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import reduce
from typing import NamedTuple

from sfnx.comprehension_logic import unpacked
from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import (
    ADD,
    COMPARE,
    Expr,
    array,
    binary,
    call,
    literal,
    spelling,
)
from sfnx.expressions_logic import index as item_of
from sfnx.functions_logic import assigned_names, defined_functions
from sfnx.jsontypes_logic import (
    ARRAY,
    BOOLEAN,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    article,
    of,
    union,
)
from sfnx.locations_logic import Origin
from sfnx.states_logic import State
from sfnx.translate_logic import known_kind

# The transitions that wait for the next state, each as the part of a state that
# holds it and its key.
type Tails = Sequence[tuple[State, str]]

# How often a loop is compiled again with wider types before a type that keeps
# changing is taken as unknown.
MAX_WIDENING = 8


@dataclass(frozen=True)
class Flow:
    """Where control is at the end of a branch: the variables bound on the way,
    those bound on some paths to it only, the functions defined on it, and the
    transitions waiting for the next state."""

    bindings: Mapping[str, Expr]
    declared: Mapping[str, Type]
    tails: Tails
    functions: Mapping[str, ast.FunctionDef]
    partial: Collection[str]


def without_names(flow: Flow, names: Collection[str]) -> Flow:
    """Where control is once some variables have ended."""
    bindings = {name: b for name, b in flow.bindings.items() if name not in names}
    return replace(flow, bindings=bindings)


def with_types(
    bindings: Mapping[str, Expr], types: Mapping[str, Type | None]
) -> dict[str, Expr]:
    """What the variables are bound to, those of types with the type given."""
    return {
        name: replace(bound, type=types[name]) if name in types else bound
        for name, bound in bindings.items()
    }


def narrowed_flow(start: Flow, proven: Mapping[str, Type | None], tails: Tails) -> Flow:
    """Where control is on a way that goes on from start by tails, where the
    variables of proven have the types it gives."""
    return Flow(
        with_types(start.bindings, proven),
        {**start.declared},
        tails,
        {**start.functions},
        {*start.partial},
    )


def with_proven(
    before: Mapping[str, Type], more: Mapping[str, Type]
) -> dict[str, Type]:
    """What tests before prove the types of variables to be, and one more."""
    return {**before, **more}


def bound_on_both(first: Expr, second: Expr) -> Expr:
    """What a variable is bound to after two branches that bind it to the same
    code, with the types of both."""
    return replace(
        first,
        type=union(first.type, second.type),
        boolean=first.boolean and second.boolean,
    )


def after_branches(paths: Sequence[Flow]) -> Flow:
    """Where control is after the branches that reach there. A
    variable is bound if every branch binds it to the same code, with the types
    of all of them; the variables of two list loops read different expressions
    under one name. A declaration belongs to the name, as the types of the
    branches that declare it. A function is defined if every branch defines
    the same one. What only some branches bind or define is partial."""
    first = paths[0] if paths else Flow({}, {}, [], {}, set())
    bindings = {
        name: reduce(bound_on_both, [path.bindings[name] for path in paths])
        for name, bound in sorted(first.bindings.items())
        if all(
            name in path.bindings and path.bindings[name].code == bound.code
            for path in paths
        )
    }
    kinds = {
        name: joined([p.declared[name] for p in paths if name in p.declared])
        for name in sorted(set[str]().union(*(p.declared for p in paths)))
    }
    declared = {name: kind for name, kind in kinds.items() if kind is not None}
    functions = {
        name: function
        for name, function in first.functions.items()
        if all(path.functions.get(name) is function for path in paths)
    }
    return Flow(
        bindings,
        declared,
        [tail for path in paths for tail in path.tails],
        functions,
        set[str]().union(*(p.partial for p in paths))
        | set[str]().union(*(p.bindings for p in paths)) - bindings.keys()
        | set[str]().union(*(p.functions for p in paths)) - functions.keys(),
    )


@dataclass
class Loop:
    """A loop being compiled: the types at its head, the functions defined
    before it, the flows that leave its body early through break and continue,
    and the variables that the branches and Map processors in it assign."""

    head: dict[str, Type | None]
    functions: frozenset[str] = frozenset()
    breaks: list[Flow] = field(default_factory=list)
    continues: list[Flow] = field(default_factory=list)
    branched: set[str] = field(default_factory=set)


def loop_from(bindings: Mapping[str, Expr], functions: Iterable[str]) -> Loop:
    """A loop that starts where some variables are bound and some functions are
    defined."""
    return Loop({n: b.type for n, b in bindings.items()}, frozenset(functions))


def functions_before(loops: Iterable[Loop]) -> list[frozenset[str]]:
    """The functions defined before each of some loops."""
    return [loop.functions for loop in loops]


def names_branched(loops: Iterable[Loop]) -> set[str]:
    """The variables that a branch or a Map processor in one of some loops
    assigns. The loop leads back to it, so nothing in the loop outside it may
    assign them: Step Functions rejects a branch that assigns a variable of the
    machine's."""
    return set[str]().union(*(loop.branched for loop in loops))


def leaving(loop: Loop, node: ast.Break | ast.Continue) -> list[Flow]:
    """The flows that leave the body of a loop as node does."""
    return loop.breaks if isinstance(node, ast.Break) else loop.continues


def past_loop(loop: Loop, over: Flow, names: Collection[str]) -> list[Flow]:
    """The ways out of a loop, by its end, over, and by break, without the names
    that end with it."""
    return [without_names(flow, names) for flow in [over, *loop.breaks]]


def widening(
    needed: dict[str, Type | None], head: dict[str, Type | None], attempts: int
) -> dict[str, Type | None]:
    """The types the head of a loop is tried with next: those the ways back to
    it need. After a few attempts, a type that still changes is unknown."""
    if attempts < MAX_WIDENING:
        return needed
    return {name: t if t == head.get(name) else None for name, t in needed.items()}


def settled(needed: Mapping[str, Type | None], loop: "Loop") -> bool:
    """Whether the types at the head of a loop hold for every way back to it."""
    return all(name in loop.head and t == loop.head[name] for name, t in needed.items())


def needed_types(loop: "Loop", flows: Sequence[Flow]) -> dict[str, Type | None]:
    """The types the head of a loop needs for the flows that return to it."""
    needed = {**loop.head}
    for flow in flows:
        for name, declared in needed.items():
            if name in flow.bindings:
                needed[name] = union(declared, flow.bindings[name].type)
    return needed


def tried_with(
    bindings: Mapping[str, Expr],
    assigned: Collection[str],
    widened: Mapping[str, Type | None],
) -> dict[str, Expr]:
    """What the variables are bound to at the head of a loop whose body assigns
    some, with the types of widened. A way back to the head may bring another
    value than a boolean, so what the body assigns is not one for sure there. A
    range variable is bound inside the attempt, always a number."""
    typed = with_types(bindings, widened)
    return {
        name: replace(bound, boolean=False) if name in assigned else bound
        for name, bound in typed.items()
    }


def relaxed(
    bindings: Collection[str],
    assigned: Collection[str],
    widened: Mapping[str, Type | None],
) -> dict[str, Type | None] | None:
    """The types a loop is tried with once more after its first attempt failed:
    none known for the variables its body assigns. None where that changes
    nothing, or the types were widened already."""
    if widened:
        return None
    return dict.fromkeys(sorted(set(assigned) & set(bindings))) or None


def nearer(second: CompileError, first: CompileError) -> CompileError:
    """The error to give of a loop whose two attempts both failed."""
    return second if got_further(second, first) else first


def got_further(second: CompileError, first: CompileError) -> bool:
    """Whether a second attempt at a loop, with no types known, met the line
    that is wrong: one after where the first attempt stopped. On the same
    place, the first names the types that were known."""
    return (second.line, second.column) > (first.line, first.column)


# How a loop over two variables is written, by what gives them.
UNPACKED = {
    "enumerate": "for i, item in enumerate(items)",
    "zip": "for a, b in zip(xs, ys)",
    "items": "for k, v in d.items()",
}


class PairLoop(NamedTuple):
    """A loop of two variables: over enumerate(sources[0]), over zip() of two
    sources, or over sources[0].items()."""

    form: str
    first: ast.Name
    second: ast.Name
    sources: list[ast.expr]


def items_rule() -> str:
    """What the error says of items() of what is no dict."""
    return f"items() is a dict method: {UNPACKED['items']}"


def pair_loop(
    node: ast.For, assigned: Collection[str]
) -> PairLoop | CompileError | None:
    """A for over enumerate(), zip() or d.items() as it is written, where
    assigned are the names its body assigns, or None for any other."""
    form = unpacked(node.iter)
    if form is None or not isinstance(node.iter, ast.Call):
        return None
    example = UNPACKED[form]
    names = node.target.elts if isinstance(node.target, ast.Tuple) else []
    variables = [name for name in names if isinstance(name, ast.Name)]
    if len(names) != 2 or len(variables) != 2:
        return CompileError(f"{form}() gives two variables: {example}", node.target)
    first, second = variables
    if first.id == second.id:
        return CompileError(
            f"the two loop variables need different names: {example}", second
        )
    arguments = node.iter.args
    keywords = node.iter.keywords
    if isinstance(node.iter.func, ast.Attribute):
        if arguments or keywords:
            return CompileError(f"items() is written {example}", node.iter)
        return PairLoop(form, first, second, [node.iter.func.value])
    if form == "zip":
        if len(arguments) != 2 or keywords:
            return CompileError(
                f"zip() takes two lists in a loop: {example}; for more, count "
                "with range: for i in range(len(xs))",
                node.iter,
            )
        return PairLoop(form, first, second, arguments)
    if len(arguments) != 1 or keywords:
        return CompileError(
            f"enumerate() counts from 0; add the start to {first.id} in "
            f"the body: {example}",
            node.iter,
        )
    if first.id in assigned:
        return CompileError(
            f"{first.id} is the index of enumerate and cannot be assigned; "
            f"copy it: j = {first.id}",
            first,
        )
    return PairLoop(form, first, second, arguments)


def joined(types: Sequence[Type | None]) -> Type | None:
    """What may come from any of several places; unknown from none, as a
    function whose every path raises returns nothing."""
    if not types:
        return None
    result = types[0]
    for kind in types[1:]:
        result = union(result, kind)
    return result


def starting(loop: ast.For) -> Origin:
    """What a for loop assigns before its first iteration."""
    return Origin(loop, "loop start", header=True)


def ended(function: ast.FunctionDef) -> Origin:
    """The return a function makes where its body ends."""
    return Origin(function, "end of function", header=True)


def else_problem(node: ast.For | ast.While) -> CompileError | None:
    """What is wrong with a loop that has an else."""
    if not node.orelse:
        return None
    return CompileError(
        "loops with else are not supported; set a flag before break "
        "and test it after the loop",
        node.orelse[0],
    )


def leaving_problem(
    node: ast.Break | ast.Continue, loops: int, around: int
) -> CompileError | None:
    """What keeps break or continue from leaving a loop, where loops are open and
    around of them are around the call of the function it is in."""
    if loops > around:
        return None
    word = "break" if isinstance(node, ast.Break) else "continue"
    return CompileError(f"{word} is only for loops", node)


def endless(node: ast.While) -> bool:
    """Whether a loop is a while True, which has no test."""
    return isinstance(node.test, ast.Constant) and node.test.value is True


def first_added(
    states: Iterable[str], before: Collection[str], node: ast.While
) -> str | CompileError:
    """The first state the body of a while True adds, which it leads back to."""
    added = next((name for name in states if name not in before), None)
    if added is None:
        return CompileError(
            "this loop does nothing and never ends; give it a body or remove it", node
        )
    return added


def on_some_paths(
    body: Sequence[ast.stmt],
    variables: Collection[str],
    functions: Collection[str],
    ended: Collection[str] = (),
) -> set[str]:
    """What only the body of a loop assigns or defines, which may be unassigned
    after no iteration, where variables and functions are bound after it and the
    loop variables of ended are not."""
    return (assigned_names(body) - {*variables} - {*ended}) | (
        defined_functions(body) - {*functions}
    )


def loop_target(node: ast.For) -> ast.Name | CompileError:
    """The one variable of a loop."""
    if not isinstance(node.target, ast.Name):
        return CompileError(
            "loop over one variable: for item in items (unpack inside the loop)",
            node.target,
        )
    return node.target


def counter_problem(target: ast.Name, assigned: Collection[str]) -> CompileError | None:
    """What is wrong with the variable of a range loop, whose body assigns some
    names: it counts the loop."""
    if target.id not in assigned:
        return None
    return CompileError(
        f"{target.id} counts the loop; assign the new value to another name", target
    )


def iterated_kind(node: ast.expr, items: Expr) -> str | CompileError:
    """What a loop iterates: a list, or a dict for its keys."""
    kind = known_kind(node, items, "list", "for depends on what it iterates")
    if isinstance(kind, CompileError) or kind in {ARRAY, OBJECT}:
        return kind
    return CompileError(
        f"{written_as(node)} is {article(kind)}; for iterates lists, "
        "the keys of dicts and range()",
        node,
    )


def kept_apart(value: Expr, assigned: Collection[str]) -> bool:
    """Whether what a loop iterates, or counts to, is kept in a variable of the
    loop's own: the body changes it, or evaluating it again would give another
    value, and the loop keeps the one it started with, as Python does."""
    return value.volatile or not value.variables.isdisjoint(assigned)


def named_after(name: str, holds: str, spellings: Mapping[str, str]) -> str:
    """The base of the name of a variable a loop adds: that of the variable it
    is for, and what it holds."""
    return f"{spelling(name, spellings)}_{holds}"


def listed(items: Expr, kind: str) -> Expr:
    """The list a loop counts over: the items, or the keys of a dict."""
    if kind == OBJECT:
        return call("keys", [items], of(ARRAY, items=of(STRING)))
    return items


@dataclass(frozen=True)
class Counting:
    """How a loop over a list, a dict or a range goes on: what each of its
    variables reads, the counter and how it is read, and where it stops."""

    targets: Mapping[str, Expr]
    counter: str
    index: Expr
    limit: Expr
    step: int = 1

    @property
    def goes_on(self) -> Expr:
        """Whether there is a next iteration."""
        comparison = ">" if self.step < 0 else "<"
        return binary(self.index, comparison, self.limit, COMPARE, of(BOOLEAN), True)

    @property
    def moved_on(self) -> Expr:
        """The counter of the next iteration."""
        return binary(self.index, "+", literal(self.step), ADD, of(NUMBER))

    @property
    def expressions(self) -> set[str]:
        """The loop variables that are expressions of the counter."""
        return self.targets.keys() - {self.counter}


def counted_items(items: Expr) -> Expr:
    """How many items a list has."""
    return call("count", [items], of(NUMBER))


def over_list(name: str, items: Expr, counter: str, index: Expr) -> Counting:
    """for x in xs, which reads each item at the counter."""
    return Counting({name: item_of(items, index)}, counter, index, counted_items(items))


def over_enumerate(first: str, second: str, items: Expr, index: Expr) -> Counting:
    """for i, x in enumerate(xs), whose i is the counter."""
    targets = {first: index, second: item_of(items, index)}
    return Counting(targets, first, index, counted_items(items))


def over_zip(
    names: Sequence[str], lists: Sequence[Expr], counter: str, index: Expr
) -> Counting:
    """for a, b in zip(xs, ys), which ends with the shorter list."""
    targets = {
        name: item_of(one, index) for name, one in zip(names, lists, strict=False)
    }
    counts = array([counted_items(one) for one in lists])
    return Counting(targets, counter, index, call("min", [counts], of(NUMBER)))


def over_items(
    key: str, value: str, mapping: Expr, counter: str, index: Expr
) -> Counting:
    """for k, v in d.items(): the keys counted as a dict loop counts them, and v
    read under the key."""
    keys = listed(mapping, OBJECT)
    each = item_of(keys, index)
    values = mapping.type.values if mapping.type else None
    targets = {key: each, value: call("lookup", [mapping, each], values)}
    return Counting(targets, counter, index, counted_items(keys))


def over_range(name: str, index: Expr, stop: Expr, step: int) -> Counting:
    """for i in range(...), whose i is the counter."""
    return Counting({name: index}, name, index, stop, step)


def rule_testing(condition: object) -> State:
    """A rule of a Choice that takes a condition."""
    return {"Condition": condition}


def choice_of(rules: Sequence[State]) -> State:
    """The Choice that tries some rules in turn."""
    return {"Type": "Choice", "Choices": [*rules]}


def headers(nodes: Iterable[ast.stmt]) -> list[Origin]:
    """The headers of some compound statements, as where a state comes from."""
    return [Origin(node, header=True) for node in nodes]


def open_ways(paths: Iterable[Flow]) -> list[Flow]:
    """The branches that go on to what follows them."""
    return [path for path in paths if path.tails]
