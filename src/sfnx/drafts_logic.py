"""What the passes rewrite: the states of a machine, a branch or a Map processor,
with what is known of them beside their fields."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from itertools import takewhile

from sfnx.asl_logic import scope_states, text_in
from sfnx.legality_logic import Reject
from sfnx.states_logic import (
    State,
    States,
    calls_out,
    changed_states,
    emitted,
    state_at,
    unreachable,
)

# The try bodies a state is in, outermost first, each as the very list of its
# except clauses.
type Tries = tuple[object, ...]
# The try bodies each state is in, as the translation records them; a pass that
# moves statements into a state narrows its own.
type Enclosing = Mapping[str, Tries]


@dataclass(frozen=True)
class Draft:
    """What the passes rewrite: the states of a machine, a branch or a Map
    processor, and what is known of them beside their fields. A pass gives
    a new one and leaves the one it is given as it is, the states in it
    included."""

    start: str
    states: States
    # The try bodies each state is in.
    enclosing: Enclosing = field(default_factory=dict)
    # The first rounds of loops already taken, kept while the passes run
    # again, so that a loop gives up its first round once however often they
    # run: the Choices each transition went past so in thread_first_rounds,
    # by the state that holds it and which of its parts does, counted as
    # holders_of gives them, and the Choices that take_in_choices took in a
    # Choice that leads back to itself, the first and the second by name.
    passed: Mapping[tuple[str, int], frozenset[str]] = field(default_factory=dict)
    taken_in: frozenset[tuple[str, str]] = frozenset()

    def definition(self) -> dict[str, object]:
        return {"StartAt": self.start, "States": self.states}

    def past(self, name: str, part: int) -> frozenset[str]:
        """The Choices a transition of the state went past so."""
        return self.passed.get((name, part), frozenset())


@dataclass(frozen=True)
class Refusal:
    """A check of sfnx.legality_logic that kept a pass from a move, and where."""

    where: str
    reason: Reject


def drafted(definition: State, enclosing: Enclosing) -> Draft:
    """A definition as the passes take it, whose states are in these try
    bodies."""
    return Draft(
        text_in(definition, "StartAt"), scope_states(definition), {**enclosing}
    )


def same_tries(first: Tries, second: Tries) -> bool:
    """Whether two states are in the same try bodies: the very same lists of
    clauses, which two try statements with like clauses do not share."""
    return len(first) == len(second) == len(shared_tries(first, second))


def shared_tries(first: Tries, second: Tries) -> Tries:
    """The try bodies, from the outermost, that two states are both in."""
    pairs = zip(first, second, strict=False)
    return tuple(mine for mine, _ in takewhile(lambda pair: pair[0] is pair[1], pairs))


def narrow(enclosing: Enclosing, states: States, into: str, source: str) -> Enclosing:
    """Where a pass moves statements of source into a state, the try bodies
    the state is in: those both are in, as a Catch whose try holds only one
    of them must not take a failure of the other's statements. A Task's, a
    Parallel's or a Map's own are those of its Catch, and stay."""
    if calls_out(state_at(states, into)):
        return enclosing
    shared = shared_tries(enclosing.get(into, ()), enclosing.get(source, ()))
    return {**enclosing, into: shared}


def without_unreachable(draft: Draft) -> Draft:
    """The states without those no transition leads to any more."""
    gone = set(unreachable(draft.definition()))
    states = {name: state for name, state in draft.states.items() if name not in gone}
    return replace(draft, states=states)


def changes_of(before: Draft, after: Draft) -> list[str]:
    """What a pass changed in a definition, written out: the start it moved,
    as a pass that folds or drops the first state does, then the states
    changed_states gives."""
    changes = changed_states(emitted(before.states), emitted(after.states))
    if after.start == before.start:
        return changes
    return [f"StartAt: {before.start} -> {after.start}", *changes]


def broken(
    move: str, number: int, found: list[str], before: Draft, after: Draft
) -> str:
    """What a failure says of a pass that made a read see another assignment:
    the pass, the round it ran in, the reads found and what it changed."""
    lines = [*found, "changed:", *changes_of(before, after)]
    return f"{move} in round {number}:\n" + "\n".join(lines)
