"""Which state takes what follows it, and how a state that takes more reads."""

import ast
from collections.abc import Mapping, Sequence

from sfnx.drafts_logic import Refusal
from sfnx.expressions_logic import Expr, spelling
from sfnx.functions_logic import appending
from sfnx.legality_logic import failure_escapes, failure_kept
from sfnx.locations_logic import PREFIX, Locations, Origin, extended, location_line
from sfnx.loops_logic import Tails
from sfnx.pending_logic import (
    Pending,
    Result,
    always_the_same,
    ending,
    right_after,
    spelled_values,
)
from sfnx.reading_logic import any_changes, still
from sfnx.states_logic import (
    NAMED,
    State,
    assigns,
    calls_out,
    commented,
    joined_remarks,
    kind_of,
    then,
)


def location_of(where: Locations | None, origins: Sequence[Origin]) -> str | None:
    """Where a state comes from, for its comment, where locations are kept."""
    return None if where is None else location_line(where, [*origins])


def named_by(naming: tuple[str, ast.stmt] | None, node: ast.stmt | None) -> str | None:
    """The name a `# state:` comment gives the state a statement makes, where
    naming is the comment's name and the statement it is on."""
    return naming[0] if naming is not None and naming[1] is node else None


def base_of(base: str, named: str | None) -> str:
    """What a state is named after: what a `# state:` comment says, or base."""
    return base if named is None else named


def origins_from(
    origins: Sequence[Origin] | None, current: ast.stmt | None
) -> list[Origin]:
    """Where a state comes from: the statement being compiled, if there is one,
    unless origins says where else."""
    if origins is not None:
        return [*origins]
    return [] if current is None else [Origin(current)]


def placed_state(state: State, located: str | None, named: str | None) -> State:
    """A state as it goes among the others: with where it comes from in its
    Comment, and with the name a `# state:` comment gives it, if one does,
    which it keeps through the passes, as NAMED marks it."""
    own = state.get("Comment")
    comment = joined_remarks([own if isinstance(own, str) else None, located])
    found = commented(state, comment)
    return found if named is None else {**found, NAMED: named}


def line_named(node: ast.AST | None, named: str | None) -> int | None:
    """The line of a `# state:` comment that names a state, if one does."""
    return None if named is None else getattr(node, "lineno", None)


def called_state(
    state: Mapping[str, object],
    retry: Sequence[Mapping[str, object]] | None,
    catchers: Sequence[State],
    fields: Mapping[str, object],
) -> State:
    """The state of a call with its Retry, its Catch and the fields it takes from
    where the call is written."""
    handling: State = {}
    if retry is not None:
        handling["Retry"] = [*retry]
    if catchers:
        handling["Catch"] = [*catchers]
    return {**state, **handling, **fields}


def fields_assigning(values: Mapping[str, Expr], spellings: Mapping[str, str]) -> State:
    """The fields with which a state assigns some values, none for no value."""
    return {"Assign": spelled_values(values, spellings)} if values else {}


def still_after(result: Result | None, tails: Tails) -> Result | None:
    """The Task, Parallel or Map just added, while control is right after
    it: a branch or a loop moves control without adding a state."""
    if result is None or not right_after(result.state, tails):
        return None
    return result


def choosing(tails: Tails, opening: bool) -> bool:
    """Whether control comes here along several paths, or along one that a
    Choice or a catcher takes, such as after a function called directly
    that returns from a loop: the Assign of each can hold what follows. The
    first state of a while True, which opening says is still to come, is led
    back to, so nothing before it can hold what it does."""
    if opening or not tails:
        return False
    container, key = tails[0]
    return len(tails) > 1 or "Type" not in container or key == "Default"


def takes(container: State, key: str, values: Sequence[Expr]) -> bool | Refusal:
    """Whether the Assign of what a transition belongs to runs only on the
    way along it: a Choice rule, a catcher, a Choice's own Assign for its
    Default, and a Pass, a Wait or a state that may take what follows it,
    as any state may take values that cannot fail, as failsafe says."""
    if "Type" not in container:
        return True
    if calls_out(container):
        reason = failure_escapes(container, [*values])
        return True if reason is None else Refusal("spread", reason)
    kind = kind_of(container)
    return key == "Default" if kind == "Choice" else kind in {"Pass", "Wait"}


def hands_on(holder: State) -> bool:
    """Whether the state after a state, a Choice rule or a catcher has the input
    the holder reads: a Task, a Parallel or a Map gives its result in its place,
    and a catcher the error."""
    return kind_of(holder) not in {"Task", "Parallel", "Map"} and (
        "ErrorEquals" not in holder
    )


def taking_all(
    tails: Tails, values: Mapping[str, Expr], spellings: Mapping[str, str]
) -> list[State] | Refusal | None:
    """The last state or Choice rule on every path to here, once each, where
    each can take the assignments and they read there what they would read
    after it: none reads or assigns a name that Assign assigns. None where one
    cannot, or what a check refused."""
    given = [*values.values()]
    names = spelled_values(values, spellings).keys()
    reads = {spelling(v, spellings) for value in given for v in value.variables}
    for container, key in tails:
        taken = takes(container, key, given)
        if taken is not True:
            return taken or None
        if (names | reads) & assigns(container).keys():
            return None
        unchanged = still(given, hands_on(container))
        if unchanged is not True:
            return unchanged or None
    return [*{id(container): container for container, _ in tails}.values()]


def also_assigning(
    holder: State, values: Mapping[str, Expr], spellings: Mapping[str, str]
) -> State:
    """A state or a rule that assigns some values after its own."""
    return {**holder, "Assign": assigns(holder) | spelled_values(values, spellings)}


def described(
    holder: State,
    origins: Sequence[Origin],
    remarks: Sequence[str],
    where: Locations | None,
) -> State:
    """A state or a rule with the comments and the source of the assignments it
    takes added to its own."""
    own = str(holder.get("Comment", ""))
    lines = own.split("\n") if "Comment" in holder else []
    located = lines[-1:] if where is not None and own_location(lines) else []
    text = [*(lines[:-1] if located else lines), *remarks]
    if where is not None:
        text.append(extended(where, located[0] if located else None, [*origins]))
    return commented(holder, "\n".join(text) if text else None)


def own_location(lines: Sequence[str]) -> bool:
    """Whether the lines of a comment end with one that says where in the source
    the state comes from."""
    return bool(lines) and lines[-1].startswith(PREFIX)


def takes_pending(result: Result, pending: Pending, opening: bool) -> bool | Refusal:
    """Whether the Task, the Parallel or the Map just added takes the
    pending assignments in its Assign when they are flushed."""
    folded = [*pending.folded.values()]
    if opening or pending.folded.keys() != pending.values.keys():
        return False
    reason = failure_escapes(result.state, folded)
    if reason is not None:
        return Refusal("fold", reason)
    return still(folded, hands_on(result.state))


def folded_in(
    result: Result,
    pending: Pending,
    spellings: Mapping[str, str],
    where: Locations | None,
) -> tuple[State, Result]:
    """The fields of a Task, a Parallel or a Map with the assignments right after
    it in its Assign, and what is known of the state then: control still is
    right after it."""
    remark = joined_remarks([result.remark, *pending.remarks])
    origins = [*result.origins, *pending.origins]
    assign = then(assigns(result.state), {**spelled_values(pending.folded, spellings)})
    whole = commented(
        {**result.state, "Assign": assign},
        joined_remarks([remark, location_of(where, origins)]),
    )
    values = {**result.values, **pending.folded}
    return whole, Result(result.state, values, origins, remark)


def in_result(
    value: Expr, folded: Expr | None, result: Result | None, pending: Pending
) -> Expr | None:
    """A value as the Assign of the Task, Parallel or Map just added reads it,
    where folded is how it reads what the state assigns, if it does. A value
    that reads nothing pending and nothing the state assigns reads the same
    there. None where it cannot go there."""
    if folded is not None or result is None or value.volatile:
        return folded
    changed = pending.values.keys() | result.values.keys()
    return None if value.variables & changed else value


def starts_its_pass(
    naming: tuple[str, ast.stmt] | None, current: ast.stmt | None
) -> bool:
    """Whether the statement being compiled is an assignment that a `# state:`
    comment names, which starts the Pass it names."""
    assigning = isinstance(current, (ast.Assign, ast.AnnAssign, ast.AugAssign))
    return named_by(naming, current) is not None and (
        assigning or appending(current) is not None
    )


def ends_with(state: State, value: Expr) -> bool | Refusal:
    """Whether a Task, a Parallel or a Map can end with a value as its Output:
    one that reads there what it reads after the state, and whose failure
    neither a Catch nor a retrier takes."""
    unchanged = still([value], hands_on(state))
    if unchanged is not True:
        return unchanged
    reason = failure_escapes(state, value)
    return True if reason is None else Refusal("end_with_result", reason)


def ended_with(
    result: Result,
    value: Expr,
    remark: str | None,
    origins: Sequence[Origin],
    where: Locations | None,
) -> State:
    """A Task, a Parallel or a Map that ends a path in place of a return of the
    value, where remark is the comment of the return and origins where it is
    written."""
    located = location_of(where, [*result.origins, *origins])
    comment = joined_remarks([result.remark, remark, located])
    whole = commented(result.state, comment)
    kept = {key: field for key, field in whole.items() if key != "Assign"}
    return {**kept, **ending(value)}


def fails_in_place(
    code: str, pending: Mapping[str, Expr], spellings: Mapping[str, str]
) -> bool | Refusal:
    """Whether a return that reads the pending values as their expressions,
    in the place of the assignments, fails where Python does, which
    evaluates each even when the return does not read it: each neither
    fails nor is undefined, the return is that variable itself, whose
    Output fails where the Pass would, or the return reads each one that
    may fail every time it is evaluated, and each is never undefined,
    which a list or a dict would drop without failing. Where two may
    fail, the Output may fail on another of them first, as its message
    then says, which a hand-writer would not spend a state to keep. code is
    the return as it reads each by its name."""
    reason = failure_kept(code, spelled_values(pending, spellings))
    return True if reason is None else Refusal("return_pending", reason)


def return_takes(
    code: str, pending: Mapping[str, Expr], spellings: Mapping[str, str]
) -> bool | Refusal:
    """Whether a return may read the pending values as their expressions, in the
    place of the assignments: they fail where Python's would, as fails_in_place
    says, none changes on evaluation, and each reads the same there."""
    placed = fails_in_place(code, pending, spellings)
    if placed is not True:
        return placed
    values = list(pending.values())
    return not any_changes(values) and still(values, hands_on=True)


def reads_steadily(read: Expr, pending: Mapping[str, Expr]) -> bool:
    """Whether each pending value a message reads neither fails, is undefined nor
    changes on evaluation."""
    return all(
        always_the_same(value)
        for name, value in pending.items()
        if name in read.variables
    )
