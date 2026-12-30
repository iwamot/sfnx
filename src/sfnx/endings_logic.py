"""States that do the same as one, and what a state returns in the state before
it."""

import json
from dataclasses import replace

from sfnx.drafts_logic import Draft, Refusal, narrow
from sfnx.folding_logic import only_assigns
from sfnx.legality_logic import (
    Differs,
    Read,
    Reject,
    captures,
    codes_of,
    context_invariant,
    dependencies_known,
    evaluated_as_before,
    evaluated_once,
    expressions_in,
    failure_escapes,
    failure_kept,
    resolve_reads,
    takes_evaluation,
)
from sfnx.locations_logic import joined_comments, shared_comment, split_comment
from sfnx.states_logic import (
    NAMED,
    State,
    States,
    assigns,
    calls_out,
    commented_with,
    emitted,
    kind_of,
    leading,
    redirect,
    state_at,
    target_in,
)
from sfnx.syntax_logic import names_read
from sfnx.values_logic import as_expr, both_reads, read_through


def share_states(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """States that do the same and go the same way are one state, as a
    hand-writer ends every path that returns the same at one Succeed and runs
    a clean-up the paths share once. A state behaves as its fields, its input,
    the variables and the context say, so one reached from either path does
    what each did; only the context's State names the state it is read in,
    and a state that reads it keeps its own. Sharing what two states lead to
    can make them the same, so this repeats until nothing more is shared.
    States are compared without the location line --source-locations adds,
    whose spans the one kept takes, so the option changes no state."""
    refusals: list[Refusal] = []
    while True:
        named = {n: named_by_context(state) for n, state in draft.states.items()}
        refusals += [Refusal("share_states", r) for r in named.values() if r]
        alike = {n: s for n, s in draft.states.items() if named[n] is None}
        shared = same_states(alike)
        if not shared:
            return draft, refusals
        draft = with_states_shared(draft, shared)


def named_by_context(state: State) -> Reject | None:
    """Whether a state reads its own name in the context."""
    return context_invariant(codes_of(state), Differs.NAME)


def with_states_shared(draft: Draft, shared: dict[str, str]) -> Draft:
    """The states without those shared gives, each way to one leading to the
    state it gives for it, which is then in the try bodies both are in."""
    states, enclosing = {**draft.states}, draft.enclosing
    for name, kept in shared.items():
        states[kept] = shared_state(state_at(states, kept), state_at(states, name))
        enclosing = narrow(enclosing, states, kept, name)
    left = {name: state for name, state in states.items() if name not in shared}
    return replace(
        draft,
        start=shared.get(draft.start, draft.start),
        states=redirect(left, shared),
        enclosing=enclosing,
    )


def shared_state(one: State, other: State) -> State:
    """A state that stands for another that does the same, with the reads and
    the lines of both."""
    both = {key: both_reads(value, other.get(key)) for key, value in one.items()}
    comment = shared_comment(one.get("Comment"), other.get("Comment"))
    return both if comment is None else {**both, "Comment": comment}


def ends_as_it_returns(
    state: dict[str, object], output: object, codes: list[str]
) -> Reject | None:
    """Whether a Task, a Parallel or a Map may end with the Output of a
    return: only where a failure of its Output ends the
    execution, as the Succeed's would, and where the return reads nothing
    of $states, which is the Succeed's own there, nor $eval, which a
    jsonata() expression may read in ways not known here. The Output is
    evaluated once, as the Succeed's was, after the same calls and waits.
    The Output reads what the state assigns as read_assigned says. A
    return in which nothing can fail or be undefined goes in after a Catch
    or a retrier too: a variable the state assigns reads the expression its
    Assign evaluates alike, so the Output fails only where the Assign does,
    which the Catch or the retrier takes as it would without the Output."""
    return (
        failure_escapes(state, output)
        or dependencies_known(codes)
        or context_invariant(codes, Differs.STATES)
    )


def read_assigned(
    state: dict[str, object], output: object, codes: list[str]
) -> object | Reject:
    """An Output with what the state assigns read as the expressions it
    assigns, as the Output is evaluated with the values from before the
    state. Refused where one cannot be read so: a value that is no one
    expression, one that reads the time, a random value or $eval, which the
    Output would evaluate again, or a name the Output binds itself. The
    state's Assign stays, as Python evaluates what the return does not
    read, and drop_dead_assignments keeps an assignment whose expression
    the Output reads in its place, so a value that fails or is undefined
    fails in the Assign, where Python fails, even where the Output would
    drop it."""
    values = resolve_reads(assigns(state), codes)
    if isinstance(values, Reject):
        return values
    # What the state's own Assign reads of $states the Output reads alike,
    # and the Assign stays.
    kept = set(values)
    reason = evaluated_once(values, codes, kept) or captures({"Output": output}, values)
    if reason is not None:
        return reason
    return read_through(output, values)


def return_in_place_of_passes(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """A Pass that goes on to a Succeed, as a Succeed whose Output reads what
    the Pass assigns as the expressions it assigns them, as a hand-writer
    returns what they compute: nothing reads them after the return. The
    Succeed stays for the other ways to it, and goes when none is left.
    Python evaluates each assignment even where the return does not read
    it, so each that may fail or be undefined is one the Output reads every
    time it is evaluated, as always_read says, and is never undefined, which
    a list or a dict would drop without failing; the Output that is that
    variable alone fails where the Pass would. Not where a value changes on
    evaluation, reads the context of the state it is in, or cannot be read
    in place, as reads_as says, nor where the Output reads the State of the
    context, which names the state it is read in. After a Task, a Parallel
    or a Map whose Catch takes a failure of an expression, the Pass is left
    to fold_into_catching_tasks, which weighs what the except clause reads
    of what the Pass assigns. The Succeed keeps its name where only the Pass
    leads to it."""
    refusals: list[Refusal] = []
    changed = True
    while changed:
        changed = False
        led = leading(draft.states)
        for name in draft.states:
            found = with_pass_returned(draft, name, led)
            if isinstance(found, Reject):
                refusals.append(Refusal("return_in_place_of_passes", found))
            elif found is not None:
                draft = found
                changed = True
                break
    return draft, refusals


def with_pass_returned(
    draft: Draft, name: str, led: dict[str, list[str]]
) -> Draft | Reject | None:
    """The states with a Pass and the Succeed after it as one Succeed, as
    return_in_place_of_passes says, where led gives the states each is led to
    from. Refused where a check finds that it would not do the same, and None
    where the states are not such."""
    state = state_at(draft.states, name)
    after = target_in(state, "Next")
    if after is None or after == name or not only_assigns(state):
        return None
    ending = state_at(draft.states, after)
    callers = [state_at(draft.states, owner) for owner in led.get(name, [])]
    if kind_of(ending) != "Succeed" or any(
        calls_out(caller) and takes_evaluation(caller, "Catch") for caller in callers
    ):
        return None
    alone = led.get(after) == [name]
    # A named Succeed is not copied into the Pass's place for one way
    # in, though the Pass may go into it where it is the only way.
    if NAMED in ending and not alone:
        return None
    succeed = returned(state, ending)
    if isinstance(succeed, Reject):
        return succeed
    if not alone:
        return replace(draft, states={**draft.states, name: succeed})
    states = {n: s for n, s in draft.states.items() if n != name}
    return replace(
        draft,
        start=after if draft.start == name else draft.start,
        states=redirect({**states, after: succeed}, {name: after}),
    )


def returned(
    state: dict[str, object], ending: dict[str, object]
) -> dict[str, object] | Reject:
    """The Succeed that does what a Pass and the Succeed after it do, as
    return_in_place_of_passes says."""
    output = ending.get("Output")
    code = as_expr(output).code
    reason = context_invariant([code], Differs.STATE)
    if reason is not None:
        return reason
    values = resolve_reads(assigns(state), None)
    if isinstance(values, Reject):
        return values
    # The Output is evaluated where the Pass would be, with no call or wait
    # between them.
    reads = [Read(c, same_interval=True) for c in expressions_in(output)]
    for name, value in values.items():
        reason = evaluated_as_before(value, name, reads)
        if reason is not None:
            return reason
    used = {n: v for n, v in values.items() if n in names_read(code)}
    reason = (
        context_invariant([v.code for v in values.values()], Differs.CONTEXT)
        or failure_kept(code, values)
        or captures(ending, used)
    )
    if reason is not None:
        return reason
    return succeed_for_both(state, ending, read_through(output, used))


def succeed_for_both(state: State, ending: State, output: object) -> State:
    """The Succeed with an Output that takes the place of a Pass and the Succeed
    after it, whose name it keeps where a `# state:` comment gives one."""
    comment = joined_comments(state.get("Comment"), ending.get("Comment"))
    return {
        "Type": "Succeed",
        **({} if comment is None else {"Comment": comment}),
        "Output": output,
        **({NAMED: ending[NAMED]} if NAMED in ending else {}),
    }


def end_before_returns(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """A Task, a Parallel or a Map that goes on to a Succeed ends the machine
    or the branch itself, with the Succeed's Output as its own, as it does
    when the return follows it alone. The Succeed stays for the other ways
    to it, such as a catcher or a Choice's Default after a try or an if, and
    goes when none is left. An Output written in the source has no
    expression, so it cannot fail where the Succeed would not; one with
    expressions goes as ends_as_it_returns says. A Wait takes any Output
    so, as it evaluates it when the wait is over (measured), where the
    Succeed would, and has no Catch, unless the Output reads the State of
    the context, which names the state it is read in. It reads what the
    Wait assigns as the expressions the Wait assigns, as it would read it
    from before the Wait, and keeps the Succeed where one cannot be read so,
    as read_assigned says."""
    refusals: list[Refusal] = []
    states: States = {}
    for name, state in draft.states.items():
        ended = with_return(draft.states, state)
        if isinstance(ended, Refusal):
            refusals.append(ended)
        states[name] = state if isinstance(ended, Refusal) else ended
    left = without_unused_returns(states, draft.start)
    return replace(draft, states=left), refusals


def without_unused_returns(states: States, start: str) -> States:
    """The states without each Succeed no transition leads to any more."""
    led = leading(states)
    return {
        name: state
        for name, state in states.items()
        if kind_of(state) != "Succeed" or name in led or name == start
    }


def with_return(states: States, state: State) -> State | Refusal:
    """A state that goes on to a Succeed, as it ends with what that returns, or
    as it is where it does not go on to one or has an Output of its own."""
    succeed = state_at(states, state.get("Next"))
    ends = calls_out(state) or kind_of(state) == "Wait"
    returns = kind_of(succeed) == "Succeed" and NAMED not in succeed
    if not (ends and returns) or "Output" in state:
        return state
    return ended_as_returned(state, succeed)


def ended_as_returned(
    state: dict[str, object], succeed: dict[str, object]
) -> dict[str, object] | Refusal:
    """The state that ends with what the Succeed after it returns, as
    end_before_returns says."""
    output = succeed.get("Output")
    codes = expressions_in(output)
    waits = kind_of(state) == "Wait"
    if waits or codes:
        reason = (
            context_invariant(codes, Differs.STATE)
            if waits
            else ends_as_it_returns(state, output, codes)
        )
        if reason is not None:
            return Refusal("end_before_returns", reason)
        output = read_assigned(state, output, codes)
        if isinstance(output, Reject):
            return Refusal("read_assigned", output)
    rest = {key: value for key, value in state.items() if key != "Next"}
    ending = {**rest, "Output": output, "End": True}
    return commented_with(ending, succeed.get("Comment"), after=True)


def same_states(states: dict[str, dict[str, object]]) -> dict[str, str]:
    """Each state that is the same as one before it, and that one, past the
    line that says where each comes from. The states are those that do not
    read their own name."""
    kept: dict[str, str] = {}
    shared: dict[str, str] = {}
    for name, state in states.items():
        key = without_location(state)
        if key not in kept:
            kept[key] = name
            continue
        shared[name] = kept[key]
    return shared


def without_location(state: State) -> str:
    """A state written out, past the line that says where it comes from."""
    own, _ = split_comment(state.get("Comment"))
    return json.dumps(emitted({**state, "Comment": own}), sort_keys=True, default=str)
