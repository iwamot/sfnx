"""What is read on the ways through the states of a definition, and the
assignments nothing reads."""

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import replace

from sfnx.drafts_logic import Draft, Refusal
from sfnx.legality_logic import EVALUATION_ERRORS, codes_of
from sfnx.states_logic import (
    NAMED_ASSIGNS,
    State,
    States,
    assigns,
    catchers_of,
    commented_with,
    kind_of,
    leading,
    parts_of,
    reached_without,
    redirect,
    state_at,
    target_in,
    variables_read,
    ways_out,
    with_parts,
)
from sfnx.syntax_logic import sensitivity

# The variables read on a way from each state.
type Live = Mapping[str, AbstractSet[str]]


def live_reads(states: States) -> dict[str, set[str]]:
    """The variables read on a way from each state, before a state on it
    assigns them again: what the state's own expressions read, and what is
    read after each way out that the way does not assign."""
    reads = {name: variables_read(state) for name, state in states.items()}
    live = {name: set(found) for name, found in reads.items()}
    preceding = leading(states)
    # Start at the end of the emitted states, where straight-line code's
    # reads are known first. Only predecessors of a changed state need
    # another visit, including the ways back around a loop.
    pending = list(states)
    queued = set(states)
    while pending:
        name = pending.pop()
        queued.remove(name)
        found = {*reads[name]}
        for holder, target in ways_out(states[name]):
            found.update(read_from(live, target) - assigns(holder).keys())
        if found != live[name]:
            live[name] = found
            for before in preceding.get(name, []):
                if before not in queued:
                    pending.append(before)
                    queued.add(before)
    return live


def read_from(live: Live, target: str | None) -> AbstractSet[str]:
    """What is read on a way from a state, nothing where a way out ends."""
    return live.get(target, frozenset()) if target is not None else frozenset()


def takes_failure(catcher: State) -> bool:
    """Whether a catcher takes a failure of an expression of its state: one
    for States.ALL or States.QueryEvaluationError does (measured)."""
    errors = catcher.get("ErrorEquals")
    return isinstance(errors, list) and any(e in errors for e in EVALUATION_ERRORS)


def excepted(state: State, live: Live) -> set[str]:
    """What the ways on from a state's catchers for a failure of an
    expression read of what the state assigns: inside a try, a statement
    after the state may go in its Assign or its Output, and the except
    clause then sees what the state assigned before it failed, as Python's
    does."""
    return {
        name
        for catcher in catchers_of(state)
        if takes_failure(catcher)
        for name in read_from(live, target_in(catcher, "Next"))
        if name not in assigns(catcher)
    }


def caught_reads(state: State, live: Live) -> set[str]:
    """The variables read on a way on from the catchers of a state that take
    a failure of its Assign (those for States.ALL or
    States.QueryEvaluationError; measured) before the way assigns them
    again: in the catchers' own Assign and Output, and after them. A
    catcher's own Assign hides nothing read after it, as what it assigns may
    be the value from before the state, which Python's except clause does
    not see. A catcher for other errors never runs after a failing Assign,
    so what it reads is not read after one."""
    return {
        name
        for catcher in catchers_of(state)
        if takes_failure(catcher)
        for name in read_on_the_way(catcher, live)
    }


def read_on_the_way(catcher: State, live: Live) -> set[str]:
    """The variables a catcher reads itself, and those read on a way on from
    it."""
    own = {k: v for k, v in catcher.items() if k != "Next"}
    return {*variables_read(own), *read_from(live, target_in(catcher, "Next"))}


def read_after(state: State, holder: State, live: Live) -> set[str]:
    """What is read on the way out of a state that holder's Assign runs on,
    before it is assigned again: a Choice's own Assign runs on its Default,
    and what the state's catchers read of what its own Assign assigns counts
    for it, as excepted says."""
    own = holder is state
    key = "Default" if own and kind_of(state) == "Choice" else "Next"
    found = {*read_from(live, target_in(holder, key))}
    return found | excepted(state, live) if own else found


def drop_dead_assignments(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """Each assignment that no state reads before the variable is assigned
    again or the execution, the branch or the processor ends, as a
    hand-writer assigns only what is read: a missing key its value reads
    fails nowhere then, which the table of differences lists. A Pass left
    with nothing to do goes, each way to it leading on to its Next. Its
    comment goes on to that Next where every way there passes through the
    Pass, and goes with the Pass otherwise, as on the Next it would also
    describe the ways that never run the assignment it is about. Every
    expression of a state, those of its branches or its processor included,
    reads the variables it names; a definition that calls $eval, which reads
    variables by names not written out, keeps every assignment. One whose
    expression another value reads in its place goes too, as a hand-writer
    writes no variable nothing reads, though the value read in place may not
    fail where the assignment would, as a comprehension gives [] for a
    missing key. A Task's, a Parallel's or a Map's own assignment that an
    except clause reads stays, as excepted says, even where nothing after
    the state reads it, and so does what a named assignment itself assigns
    in its Pass."""
    codes = codes_of(draft.definition())
    if any(sensitivity(c).dependencies_unknown for c in codes):
        return draft, []
    while True:
        live = live_reads(draft.states)
        states = {n: without_dead(state, live) for n, state in draft.states.items()}
        idle = idle_pass(states)
        if idle is not None:
            draft = without_pass(replace(draft, states=states), idle)
        elif states == draft.states:
            return draft, []
        else:
            draft = replace(draft, states=states)


def idle_pass(states: States) -> str | None:
    """The first Pass that does nothing but go on to another state."""
    return next(
        (
            name
            for name, state in states.items()
            if kind_of(state) == "Pass"
            and not set(state) - {"Type", "Comment", "Next"}
            and state.get("Next", name) != name
        ),
        None,
    )


def without_dead(state: State, live: Live) -> State:
    """The state without the assignments drop_dead_assignments drops from it,
    where live is what is read on a way from each state."""
    # A named assignment's Pass keeps what that assignment assigns, which is
    # what the name names.
    named = state.get(NAMED_ASSIGNS)
    kept = {*excepted(state, live), *(named if isinstance(named, list) else [])}
    own, *others = parts_of(state)
    left = [assigning_read(part, live, frozenset()) for part in others]
    return with_parts([assigning_read(own, live, kept), *left])


def assigning_read(part: State, live: Live, kept: AbstractSet[str]) -> State:
    """A part of a state that assigns only what is read after its transition,
    and what is kept in any case."""
    if "Assign" not in part:
        return part
    target = part.get("Next", part.get("Default"))
    read = kept | read_from(live, target if isinstance(target, str) else None)
    # Allowed by AD-DEAD-FAILURE.
    assign = {k: v for k, v in assigns(part).items() if k in read}
    if assign:
        return {**part, "Assign": assign}
    return {k: v for k, v in part.items() if k != "Assign"}


def without_pass(draft: Draft, name: str) -> Draft:
    """The states without a Pass that does nothing, each way to it leading on
    to its Next, which takes its comment where every way there passes
    through the Pass."""
    dropped = state_at(draft.states, name)
    following = target_in(dropped, "Next")
    if following is None:
        return draft
    states = {n: state for n, state in draft.states.items() if n != name}
    if draft.start == name or following not in reached_without(
        draft.states, draft.start, name
    ):
        after = state_at(states, following)
        states[following] = commented_with(after, dropped.get("Comment"))
    return replace(
        draft,
        start=following if draft.start == name else draft.start,
        states=redirect(states, {name: following}),
    )
