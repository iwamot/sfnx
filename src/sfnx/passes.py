"""The passes that rewrite the states of a definition, run in turn."""

import itertools
import logging
from typing import Protocol

from sfnx.asl_logic import scope_states
from sfnx.checking_logic import misread, note_reads
from sfnx.choices_logic import merge_choices, take_in_choices
from sfnx.dataflow_logic import drop_dead_assignments
from sfnx.drafts_logic import Draft, Enclosing, Refusal, broken, changes_of, drafted
from sfnx.endings_logic import (
    end_before_returns,
    return_in_place_of_passes,
    share_states,
)
from sfnx.folding_logic import (
    fold_constants,
    fold_into_catching_tasks,
    fold_start,
    spread_passes,
)
from sfnx.legality_logic import Reject
from sfnx.states_logic import State, emitted, loose_expressions, snapshot
from sfnx.threading_logic import thread_choices, thread_first_rounds


class Pass(Protocol):
    """A function from the states to the states rewritten, and each move a check
    refused."""

    __name__: str

    def __call__(self, draft: Draft, /) -> tuple[Draft, list[Refusal]]: ...


# The passes of a round, in the order they run.
ROUND: list[Pass] = [
    fold_constants,
    thread_choices,
    drop_dead_assignments,
    fold_into_catching_tasks,
    fold_start,
    spread_passes,
    thread_first_rounds,
    merge_choices,
    take_in_choices,
    share_states,
    return_in_place_of_passes,
    end_before_returns,
]


def optimize(definition: State, enclosing: Enclosing, checking: bool) -> State:
    """The states of a machine, a branch or a Map processor, rewritten by
    each pass in turn until a round of them changes nothing: one pass can
    open the way for one that ran before it, as a Choice taken in another
    leaves a start Pass that fold_start can now fold. Each pass takes what it
    can in one go, and the first round of a loop is taken once, so the
    rounds end. Where the compile checks the passes, the assignments each
    expression reads are noted first, so that misread can tell where a pass
    made one read another, and the reads are checked after each pass. Each
    state is in the try bodies enclosing gives, which narrow and
    fold_into_catching_tasks read."""
    assert not loose_expressions(definition)
    assert scope_states(definition).keys() <= enclosing.keys()
    draft = drafted(note_reads(definition) if checking else definition, enclosing)
    for number in itertools.count(1):
        before = snapshot(draft.definition())
        draft = run_round(draft, ROUND, number, checking)
        # Only the emitted definition decides whether another round is
        # needed; expression types and provenance do not appear in ASL.
        if emitted(draft.definition()) == before:
            break
    return draft.definition()


def run_round(draft: Draft, passes: list[Pass], number: int, checking: bool) -> Draft:
    """One round of passes over a definition, each run as traced runs it.
    Where the compile checks the passes, the reads misread finds fail the
    compile right after the pass that made them, which the failure names
    with the round and the states the pass changed: a later pass may move
    the read, or write it again without its note, which misread does not
    judge. Otherwise nothing more is done."""
    for move in passes:
        before, draft = draft, traced(move, draft)
        found = misread(draft.definition()) if checking else []
        if found:
            raise AssertionError(broken(move.__name__, number, found, before, draft))
    return draft


# Each pass's changes to a definition, at DEBUG, for whoever follows how the
# passes reach a definition: logging.getLogger("sfnx.passes").
PASSES = logging.getLogger("sfnx.passes")


# Each refusal, at DEBUG, for whoever follows why a pass left a state where it
# is: logging.getLogger("sfnx.legality").
LEGALITY = logging.getLogger("sfnx.legality")


def refused(reason: Reject | None, where: str) -> bool:
    """Whether a check of sfnx.legality_logic refused, noting its reason where DEBUG
    is on."""
    if reason is None:
        return False
    LEGALITY.debug("%s: %s (%s)", where, reason.name, reason.kind)
    return True


def traced(move: Pass, draft: Draft) -> Draft:
    """Run a pass over a definition, logging the states it changed where
    DEBUG is on for sfnx.passes, after the start it moved, as a pass that
    folds or drops the first state does. Otherwise nothing is compared, so
    the passes run as they would without it."""
    moved, refusals = move(draft)
    for refusal in refusals:
        refused(refusal.reason, refusal.where)
    if PASSES.isEnabledFor(logging.DEBUG):
        changes = changes_of(draft, moved)
        if changes:
            PASSES.debug("%s\n%s", move.__name__, "\n".join(changes))
    return moved


def permitted[T](found: T | Refusal) -> T | None:
    """What a check permits, or None where it refused, noting its reason where
    DEBUG is on."""
    if not isinstance(found, Refusal):
        return found
    refused(found.reason, found.where)
    return None
