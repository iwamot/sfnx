"""Whether each expression reads, after the passes, the assignments Python's
statements had it read, for the compiles that check the passes."""

import itertools
from collections.abc import Collection, Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import replace

from sfnx.asl_logic import scope_states, text_in
from sfnx.dataflow_logic import Live, live_reads, read_on_the_way, takes_failure
from sfnx.expressions_logic import Expr
from sfnx.legality_logic import assigned_value
from sfnx.states_logic import (
    State,
    States,
    assigns,
    catchers_of,
    holders_of,
    parts_of,
    reached,
    state_at,
    target_in,
    ways_out,
    with_parts,
)
from sfnx.syntax_logic import names_read

# The assignment a variable holds where a scope starts, which no Assign of
# the scope made, and one whose Assign value a pass wrote without its number.
INITIAL = 0
UNKNOWN = -1

# The assignments that may give each variable its value, by their numbers.
type Reaching = dict[str, frozenset[int]]
# A catcher, by its state and its place among the catchers of that.
type Catcher = tuple[str, int]
# The catchers whose way reaches each part of a state, by the state and which
# of its parts it is.
type CaughtWays = Mapping[tuple[str, int], AbstractSet[Catcher]]

# The fields of a state whose expressions are not evaluated with its own: a
# comment, and the scopes that a Parallel's branches and a Map's processor are.
UNREAD = frozenset({"Comment", "Branches", "ItemProcessor"})


def note_reads(definition: State) -> State:
    """A definition with each Assign value numbered as the assignment it makes,
    and with noted on each expression, of each variable it reads, the assignments
    that reach it where it is evaluated: the Python meaning of the read, as
    the states are built, one statement or two to a state. A value written
    out becomes an Expr, which is written out as it was."""
    states = numbered(scope_states(definition))
    entry = reaching({**definition, "States": states})
    noted = {
        name: state_at_entry(state, entry[name]) if name in entry else state
        for name, state in states.items()
    }
    return {**definition, "States": noted}


def caught_ways(states: States) -> dict[tuple[str, int], set[Catcher]]:
    """The catchers whose way reaches each part of each state, a catcher's own
    part included."""
    ways: dict[tuple[str, int], set[Catcher]] = {}
    for name, state in states.items():
        for index, catcher in enumerate(catchers_of(state)):
            ways.setdefault((name, index + 1), set()).add((name, index))
            following = target_in(catcher, "Next")
            for led in reached(states, [] if following is None else [following]):
                for i, _ in enumerate(holders_of(state_at(states, led))):
                    ways.setdefault((led, i), set()).add((name, index))
    return ways


def numbered(states: States) -> States:
    """The states with each Assign value numbered as the assignment it makes,
    from the one after INITIAL, the rules and the catchers of a state before
    the state itself, and with the catchers whose way it is on."""
    ways = caught_ways(states)
    first = INITIAL + 1
    found: States = {}
    for name, state in states.items():
        own, *others = parts_of(state)
        parts: list[State] = []
        for i, part in [*enumerate(others, 1), (0, own)]:
            excepts = ways.get((name, i), frozenset())
            parts.append(assigning_numbered(part, first, excepts))
            first += len(assigns(part))
        found[name] = with_parts([parts[-1], *parts[:-1]])
    return found


def assigning_numbered(part: State, first: int, excepts: AbstractSet[Catcher]) -> State:
    """A part of a state whose Assign values take the numbers from first on,
    one each, and the catchers whose way the part is on."""
    if "Assign" not in part:
        return part
    values = {
        key: value if isinstance(value, Expr) else assigned_value(value)
        for key, value in assigns(part).items()
    }
    known = {key: value for key, value in values.items() if value is not None}
    noted = {
        key: replace(value, defines=number, excepts=frozenset(excepts))
        for (key, value), number in zip(known.items(), itertools.count(first))
    }
    return {**part, "Assign": {**assigns(part), **noted}}


def state_at_entry(state: State, at: Reaching) -> State:
    """A state with noted on each Expr of its own, past the scopes that a
    Parallel's branches and a Map's processor are, the assignments that reach
    what it reads where at reaches it."""
    return {k: v if k in UNREAD else read_at(v, at) for k, v in state.items()}


def read_at(node: object, at: Reaching) -> object:
    """A value with noted on each Expr in it, those inside an object or an array
    one holds included, the assignments that reach what it reads where at
    reaches it."""
    if isinstance(node, Expr):
        held = node.template
        pairs = ((n, d) for n in names_read(node.code) for d in reaching_of(at, n))
        seen = frozenset((n, d) for n, numbers in at.items() for d in numbers)
        return replace(
            node,
            template=read_at(held, at) if isinstance(held, (dict, list)) else held,
            reads=frozenset(pairs),
            fails=frozenset({seen}),
        )
    if isinstance(node, dict):
        return {k: read_at(v, at) for k, v in node.items()}
    if isinstance(node, list):
        return [read_at(v, at) for v in node]
    return node


def reaching(definition: State) -> dict[str, Reaching]:
    """For each state reached, the assignments that may give each variable
    its value where the state is entered, by their numbers: INITIAL where no
    Assign of the scope did, UNKNOWN for a value without its number. An
    Assign is evaluated with the values from before the state, and on a
    catcher's way the state's own Assign assigns nothing (measured)."""
    states = scope_states(definition)
    start = text_in(definition, "StartAt")
    entry: dict[str, Reaching] = {start: {}}
    work = [start]
    while work:
        name = work.pop()
        for holder, target in ways_out(state_at(states, name)):
            if target is None:
                continue
            merged = reaching_both(
                entry.get(target), {**entry[name], **assigned_numbers(holder)}
            )
            if merged != entry.get(target):
                entry[target] = merged
                work.append(target)
    return entry


def assigned_numbers(holder: State) -> Reaching:
    """The assignment each variable a part of a state assigns holds after it."""
    numbers = {
        key: value.defines if isinstance(value, Expr) else None
        for key, value in assigns(holder).items()
    }
    return {
        key: frozenset({UNKNOWN if number is None else number})
        for key, number in numbers.items()
    }


def reaching_both(before: Reaching | None, out: Reaching) -> Reaching:
    """What reaches a state on one more way, where before is what reached it on
    the ways followed until then, if any."""
    if before is None:
        return out
    names = before.keys() | out.keys()
    return {n: reaching_of(before, n) | reaching_of(out, n) for n in names}


def reaching_of(at: Reaching, name: str) -> frozenset[int]:
    """The assignments that may give a variable its value."""
    return at.get(name, frozenset({INITIAL}))


def expressions_of(state: State) -> list[Expr]:
    """Each Expr of a state's own, past the scopes that a Parallel's branches
    and a Map's processor are."""
    return [
        found
        for key, value in state.items()
        if key not in UNREAD
        for found in expressions_within(value)
    ]


def expressions_within(node: object) -> list[Expr]:
    """Each Expr in a value, those inside an object or an array one holds before
    it."""
    if isinstance(node, Expr):
        held = node.template
        inner = expressions_within(held) if isinstance(held, (dict, list)) else []
        return [*inner, node]
    if isinstance(node, dict):
        return [found for v in node.values() for found in expressions_within(v)]
    if isinstance(node, list):
        return [found for v in node for found in expressions_within(v)]
    return []


def misread(definition: State) -> list[str]:
    """Each read of a variable that an assignment reaches that note_reads did
    not note for it: where a pass moved an expression, or an assignment,
    so that the variable holds another value there than Python's, and each
    read on a catcher's way that miscaught finds. A read or an assignment
    the passes wrote without its note is not judged."""
    states = scope_states(definition)
    entry = reaching(definition)
    entered = [
        (name, state, entry[name]) for name, state in states.items() if name in entry
    ]
    live = live_reads(states)
    return [
        *(
            f"{name}: {wrong}"
            for name, state, at in entered
            for value in expressions_of(state)
            for wrong in wrong_reads(value, at)
        ),
        *(
            wrong
            for name, state, at in entered
            for wrong in miscaught(name, state, at, live)
        ),
    ]


def wrong_reads(value: Expr, at: Reaching) -> list[str]:
    """Each variable an expression reads of an assignment it does not note."""
    return [
        f"{value.code} reads {name} of {wrong}"
        for name, numbers in by_name(value.reads).items()
        if (wrong := unnoted(at, name, numbers))
    ]


def by_name(pairs: Iterable[tuple[str, int]]) -> dict[str, set[int]]:
    """The assignments noted for each variable."""
    noted: dict[str, set[int]] = {}
    for name, number in pairs:
        noted.setdefault(name, set()).add(number)
    return noted


def unnoted(at: Reaching, name: str, numbers: AbstractSet[int]) -> list[int]:
    """The assignments that reach a variable and are not among those noted, in
    order. One without its number is not judged."""
    return sorted(reaching_of(at, name) - numbers - {UNKNOWN})


def after(value: Expr, catcher: Catcher) -> bool:
    """Whether Python evaluates value after a failure the catcher takes: the
    catcher's way reached it before the passes ran, in the except clause or
    after the try."""
    return catcher in value.excepts


def may_fail(values: Collection[object]) -> list[Expr]:
    """The expressions among some values that may fail or be undefined."""
    found = [value for value in values if isinstance(value, Expr)]
    return [value for value in found if not (value.defined and value.total)]


def miscaught(name: str, state: State, at: Reaching, live: Live) -> list[str]:
    """Each variable the way from a catcher for a failing expression reads
    that holds another value there than Python holds at a place it fails at
    where an expression of the state's Assign or Output fails: the state's
    Assign assigns nothing when it fails (measured), so the catcher's way
    reads the values from before the state, and the catcher's own, where
    Python's except clause reads what the statements before the failing one
    assigned. What the catcher assigns that Python assigns after the failure
    too, as the except clause does, is not compared."""
    failing = may_fail([*assigns(state).values(), state.get("Output")])
    return [
        f"{name}: the except clause reads {read} of {wrong} where {value.code} fails"
        for index, catcher in enumerate(catchers_of(state))
        if takes_failure(catcher)
        for value in failing
        for seen in value.fails
        for read in sorted(judged_reads(catcher, (name, index), live))
        if (
            wrong := unnoted(
                {**at, **assigned_numbers(catcher)},
                read,
                by_name(seen).get(read, {INITIAL}),
            )
        )
    ]


def judged_reads(catcher: State, place: Catcher, live: Live) -> set[str]:
    """What the way from a catcher reads, without what the catcher assigns
    that Python assigns after the failure too."""
    clause = {
        key
        for key, assigned in assigns(catcher).items()
        if isinstance(assigned, Expr) and after(assigned, place)
    }
    return read_on_the_way(catcher, live) - clause
