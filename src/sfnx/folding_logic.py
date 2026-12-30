"""Assignments folded into the states around them, and expressions into the values
they give."""

from collections.abc import Mapping
from dataclasses import replace

from sfnx.asl_logic import scope_states, text_in
from sfnx.checking_logic import UNREAD
from sfnx.dataflow_logic import caught_reads, live_reads, read_after
from sfnx.drafts_logic import Draft, Refusal, narrow, same_tries
from sfnx.expressions_logic import Expr, code_of, written
from sfnx.legality_logic import (
    Differs,
    Read,
    Reject,
    captures,
    codes_of,
    context_invariant,
    evaluated_as_before,
    evaluated_once,
    expressions_in,
    failsafe,
    failure_escapes,
    fields_of,
    resolve_reads,
    retries_evaluation,
    takes_evaluation,
)
from sfnx.states_logic import (
    State,
    States,
    assign_before,
    assigns,
    calls_out,
    commented_with,
    holders_of,
    kind_of,
    leading,
    leads_by,
    leaves,
    parts_of,
    state_at,
    target_in,
    then,
    with_parts,
)
from sfnx.syntax_logic import constant, mentions, sensitivity
from sfnx.values_logic import read_through, written_sum, written_value


def fold_into_catching_tasks(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """The Pass or the Succeed right after a Task, a Parallel or a Map with a
    Catch, in the state's Assign or as its Output, as a hand-writer assigns
    and returns in the state whose failures the Catch takes: a failure of the
    Assign or the Output of each of the three is caught (measured), and
    inside a try, Python's except takes a failure of those statements too,
    which the separate state lets end the execution. Only the state leads to
    it, it is in the same try bodies as the state, whose Catch is theirs, or
    the Catch takes no failure of an expression, which then ends the
    execution in the state as it would after it, and the state retries
    nothing on `States.ALL` or `States.QueryEvaluationError`, which would
    run it again. A statement after the try, which only the state leads to
    when every except clause ends, is not in the try's reach, unless nothing
    in it can fail, as failsafe says, which gives the Catch nothing to take;
    a catcher of the state may lead to such a Succeed too, which stays for
    the catcher.

    A failure in the Assign loses all of it, the state's result included,
    where Python keeps what was assigned before the failing statement, so no
    way on from a catcher may read a variable assigned before a statement
    that may fail, unless nothing in the Pass or the Succeed can fail, so a
    failure of the Assign is the state's own, as in Python.
    It reads the variables the state assigns as the expressions the state
    assigns them, but for one that changes on evaluation, which the state's
    Assign evaluates already, and nothing else of `$states` than the context
    the two share."""
    # This takes away UD-PASS-NOT-CATCHABLE where it can.
    refusals: list[Refusal] = []
    folded = True
    while folded:
        folded = False
        led = leading(draft.states)
        for name in draft.states:
            moved = read_in_the_call(draft, name, led)
            if isinstance(moved, Reject):
                refusals.append(Refusal("fold_into_catching_tasks", moved))
            elif moved is not None:
                draft = with_next_folded(draft, name, moved)
                folded = True
                break
    return draft, refusals


def read_in_the_call(
    draft: Draft, name: str, led: dict[str, list[str]]
) -> dict[str, object] | Reject | None:
    """The Pass or the Succeed after a Task, a Parallel or a Map as the state
    itself evaluates it, where it goes in the state as
    fold_into_catching_tasks says. Refused where a check finds that it does
    not, and None where the states are not such."""
    task = state_at(draft.states, name)
    after = target_in(task, "Next")
    if (
        after is None
        or not calls_out(task)
        or "Catch" not in task
        or "Output" in task
        or set(led.get(after, [])) != {name}
    ):
        return None
    following = state_at(draft.states, after)
    safe = failsafe({k: v for k, v in following.items() if k in {"Assign", "Output"}})
    if (
        not safe
        and takes_evaluation(task, "Catch")
        and not same_tries(
            draft.enclosing.get(after, ()), draft.enclosing.get(name, ())
        )
    ):
        return Reject.OTHER_HANDLERS
    if retries_evaluation(task):
        return Reject.HANDLER_TAKES_FAILURE
    kind = kind_of(following)
    # A catcher that leads there too still needs the state; a Succeed stays
    # for it, where a Pass would have to be written twice.
    if led[after].count(name) > 1 and kind != "Succeed":
        return None
    # What the state takes in: assignments, or what the machine returns.
    fields = (kind, set(following) - {"Type", "Comment"})
    if fields not in (("Pass", {"Assign", "Next"}), ("Succeed", {"Output"})):
        return None
    moved = read_after_a_call(task, following)
    if isinstance(moved, Reject):
        return moved
    exposed = assigned_before_failures(assigns(task), following)
    if not safe and caught_reads(task, live_reads(draft.states)) & exposed:
        return Reject.EXPOSES_PARTIAL_ASSIGN
    return moved


def with_next_folded(draft: Draft, name: str, moved: dict[str, object]) -> Draft:
    """The states with what the Pass or the Succeed after a state does in the
    state, as moved has it. The one after stays where a catcher of the state
    leads there too."""
    task = state_at(draft.states, name)
    after = target_in(task, "Next")
    if kind_of(moved) == "Pass":
        values = then(assigns(task), assigns(moved))
        whole = {**assign_before(task, "Next", values), "Next": moved.get("Next")}
    else:
        rest = {key: value for key, value in task.items() if key != "Next"}
        whole = {**rest, "Output": moved.get("Output"), "End": True}
    whole = commented_with(whole, moved.get("Comment"), after=True)
    states = {**draft.states, name: whole}
    left = leading(states)
    return replace(
        draft, states={n: s for n, s in states.items() if n != after or n in left}
    )


def read_after_a_call(
    task: dict[str, object], following: dict[str, object]
) -> dict[str, object] | Reject:
    """The Pass or the Succeed after a Task, a Parallel or a Map as the state
    itself would evaluate it, with what the state assigns read as the
    expressions it assigns."""
    codes = codes_of({k: v for k, v in following.items() if k != "Next"})
    if (reason := context_invariant(codes, Differs.STATES)) is not None:
        return reason
    values = resolve_reads(assigns(task), codes)
    if isinstance(values, Reject):
        return values
    # The state's Assign still evaluates what the Pass does not assign again.
    kept = set(values) - set(assigns(following))
    reason = captures(following, values) or evaluated_once(values, codes, kept)
    if reason is not None:
        return reason
    return read_in(following, values)


def assigned_before_failures(
    own: dict[str, object], following: dict[str, object]
) -> set[str]:
    """The variables Python has assigned when a statement that may fail
    fails: the state's own assignments and the Pass's, in the order they are
    written, before each that holds an expression, and all of them before a
    return that does. A value written in the source does not fail."""
    written_out = [*own.items(), *assigns(following).items()]
    if "Output" in following:
        written_out.append(("", following["Output"]))
    seen: set[str] = set()
    exposed: set[str] = set()
    for name, value in written_out:
        if not written(value):
            exposed |= seen
        seen.add(name)
    return exposed


def fold_start(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """The Pass that starts a machine, a branch or a Map processor, in the
    state after it, as a hand-writer assigns what the input gives in the first
    state: that state reads each value as its expression, and its Assign
    assigns it, reading what the Pass would, as nothing between them changes.
    Only where the state after it is a Choice, whose Assign runs on every
    path out of it, a Task whose failure there ends the execution, or a
    Wait, which has no Catch, and only the Pass leads there. A value the
    input lacks then fails after the Task runs or the wait is over, where
    Python fails before calling it or waiting, as a hand-writer spends no
    state to check the input first; the Task or the Wait fails before it
    runs where it reads the value. A Task with a Catch or a retrier that
    takes such a failure, a Parallel or a Map takes them where none can fail
    or be undefined, so that none fails after the state has run, where a
    Catch would take it or the branches or the processor would have run
    for nothing, a catcher's Assign holding them where one takes the
    state's failure. The branches or the processor run before that Assign,
    so they read only values written in the source, which read the same in a
    child execution of a distributed map, whose context is its own. A
    Succeed takes them in its Output, and a Fail in its Error and Cause,
    where none can fail or be undefined, as nothing reads what they do not;
    one follows the Pass where a Choice the Pass decides was skipped, or
    where the first round of a loop that thread_choices took in the way in
    leaves it. It runs after fold_into_catching_tasks, as the
    catchers assign these values too, where that would count them among what
    Python assigned before a statement that may fail. The Pass is the start
    state as it is when the pass runs, whatever the passes before put in it,
    where nothing leads back to it, as a loop would."""
    found = start_values(draft.definition())
    if not isinstance(found, tuple):
        return draft, [] if found is None else [Refusal("fold_start", found)]
    values, kept = found
    opening = state_at(draft.states, draft.start)
    following = text_in(opening, "Next")
    read = read_in(state_at(draft.states, following), values)
    parts = [
        assigning(
            part, {k: v for k, v in assigns(opening).items() if i in kept[k]}, opening
        )
        for i, part in enumerate(parts_of(read))
    ]
    states = {n: state for n, state in draft.states.items() if n != draft.start}
    states[following] = with_parts(parts)
    enclosing = narrow(draft.enclosing, draft.states, following, draft.start)
    return replace(draft, start=following, states=states, enclosing=enclosing), []


def read_in(state: State, values: dict[str, Expr]) -> State:
    """A state that reads each variable as its value, its Comment as it is."""
    return {
        key: value if key == "Comment" else read_through(value, values)
        for key, value in state.items()
    }


def assigning(part: State, taken: dict[str, object], opening: State) -> State:
    """A part of a state that also assigns what it takes of the Pass before it,
    opening. Each part describes the assignments, as the Pass would."""
    if not (taken or assigns(part)):
        return part
    whole = {**part, "Assign": then(taken, assigns(part))}
    return commented_with(whole, opening.get("Comment"))


def may_hold(state: State, values: list[Expr]) -> bool | Reject:
    """Whether the state after the Pass that starts a definition can take what the
    Pass assigns, whose failures end the execution as they do there. A Succeed or
    a Fail has no Assign: what it does not read ends with it, which is the Pass's
    Python meaning only where no value can fail. A Task with a Catch or a retrier
    for such a failure, a Parallel or a Map evaluates its Assign after it has run,
    where only a value that cannot fail fails nowhere else than Python's, neither
    a Catch nor a retrier has a failure to take, and no branch or processor runs
    for nothing. A value the input lacks fails after the call or the wait: allowed
    by AD-DEFERRED-FAILURE."""
    kind = kind_of(state)
    if kind == "Task":
        return failure_escapes(state, values) or True
    return kind in {"Choice", "Wait"} or (kind != "Pass" and failsafe(values))


def kept_by(
    states: States, state: State, values: Mapping[str, Expr]
) -> dict[str, list[int]]:
    """Which of the parts holders_of gives of one of the states assign each value.
    One that changes on evaluation goes only where it is read after: it would
    otherwise be evaluated in a holder's Assign as well as where it is read, and
    the time would be read after the call or the wait."""
    live = live_reads(states)
    return {
        name: [
            i
            for i, holder in enumerate(holders_of(state))
            if not value.volatile or name in read_after(state, holder, live)
        ]
        for name, value in values.items()
    }


def start_values(
    definition: dict[str, object],
) -> tuple[dict[str, Expr], dict[str, list[int]]] | Reject | None:
    """What the Pass that starts a definition assigns, where the state after
    it can take it as fold_start says: each value as the expression to read in
    place of its variable, and which of the parts holders_of gives assign it.
    Refused where a check of sfnx.legality_logic finds that the state cannot, and
    None where the start is no such Pass, or the states do not allow it."""
    states = scope_states(definition)
    start = text_in(definition, "StartAt")
    opening = state_at(states, start)
    if not only_assigns(opening) or start in leading(states):
        return None
    assign = assigns(opening)
    if not assign or not all(
        isinstance(v, Expr) or written(v) for v in assign.values()
    ):
        return None
    values = {name: written_value(v) for name, v in assign.items()}
    # A value that reads what is not written out, or the State of the
    # context, which names the state it is read in, keeps the Pass.
    if any(v.sensitivity.dependencies_unknown for v in values.values()):
        return None
    reason = context_invariant([v.code for v in values.values()], Differs.CONTEXT)
    if reason is not None:
        return reason
    following = text_in(opening, "Next")
    state = state_at(states, following)
    kept = kept_by(states, state, values)
    holding = may_hold(state, [*values.values()])
    if holding is not True:
        return holding or None
    inner = {k: v for k, v in state.items() if k in {"Branches", "ItemProcessor"}}
    if any(
        mentions(code, name)
        for name, value in values.items()
        if not written(value.template)
        for code in codes_of(inner)
    ):
        return None
    if any(name != start for name in leading(states).get(following, [])):
        return None
    if (reason := captures(state, values)) is not None:
        return reason
    # The Pass is right before the state, so the state's fields before its
    # call or wait have none between them and the Pass.
    reads = [Read(f.code, f.before_effect, f.repeated) for f in fields_of(state)]
    for name, value in values.items():
        # Each holder that takes it evaluates it on its way out, the Choice's
        # where the Choice is, and the others' after the call or the wait.
        asked = kind_of(state) == "Choice"
        taking = [Read(f"${name}", asked) for _ in kept[name]]
        reason = evaluated_as_before(value, name, reads + taking)
        if reason is not None:
            return reason
    return values, kept


def spread_passes(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """A Pass every way into which can hold its assignments, in the Assign of
    each of them, as a hand-writer copies an assignment into each branch: the
    first statement of a loop's body, which the way in and the way back both
    lead to, is assigned on each instead of in a state of its own, which each
    round of the loop would pass through. A way can hold them where its
    Assign runs only on that way and a failure there ends the execution, as
    the Pass's would: a Pass, a Wait, a Choice rule, a Choice's own Assign for
    its Default, a catcher, and a Task, a Parallel or a Map whose failure
    there no Catch or retrier takes, or where none of them can fail, as
    failsafe says. The values read what the way assigns as the expressions it
    assigns them. Where the Pass assigns a name the way assigns too, the
    way's value goes, as nothing reads it after the Pass, unless the Pass
    reads it and it may be undefined, which could pass through a test such
    as $type() where the way's Assign would fail. The time and a random value go
    too: each copy is on its own way, so a run evaluates one of them once,
    as it would the Pass, and a way's Assign runs where the Pass would, a
    Task's, a Parallel's, a Map's and a Wait's when it ends (measured); the
    syntax tree says which values read them, a jsonata() expression's
    included. Values that read $states, other than the context the two
    share, or $eval, which reads variables by the names in its text, or that
    spell a name the way assigns in a string, keep the Pass, and so do those
    that read what the way assigns where that reads a value that changes on
    evaluation."""
    refusals: list[Refusal] = []
    spread = True
    while spread:
        spread = False
        for name in draft.states:
            held = ways_holding(draft, name)
            if isinstance(held, dict):
                draft = with_pass_spread(draft, name, held)
                spread = True
                break
            refusals += [Refusal("spread_passes", reason) for reason in held]
    return draft, refusals


def only_assigns(state: State) -> bool:
    """Whether a state is a Pass that does nothing but assign and lead on."""
    return kind_of(state) == "Pass" and not (
        set(state) - {"Type", "Comment", "Assign", "Next"}
    )


def ways_holding(
    draft: Draft, name: str
) -> dict[tuple[str, int], dict[str, object]] | list[Reject]:
    """The Assign of each way into a Pass with the Pass's assignments in it, by
    the state the way is out of and which of its parts it is, where every way
    can hold them as spread_passes says. Otherwise what the checks refused,
    nothing where the state is no such Pass, or leads to itself, as the body
    of a while True that is one Pass does: it stays, as the way it leads
    along."""
    state = state_at(draft.states, name)
    if not only_assigns(state) or "Assign" not in state or name == draft.start:
        return []
    if state.get("Next") == name:
        return []
    assign = assigns(state)
    codes = expressions_in(assign)
    if any(sensitivity(c).dependencies_unknown for c in codes):
        return []
    if (reason := context_invariant(codes, Differs.STATES)) is not None:
        return [reason]
    merged = {
        (owner_name, i): way_assign(holder, owner, assign, codes)
        for owner_name, owner in draft.states.items()
        for i, holder in enumerate(holders_of(owner))
        if name in (holder.get("Next"), holder.get("Default"))
    }
    held = {way: m for way, m in merged.items() if isinstance(m, dict)}
    if held and len(held) == len(merged):
        return held
    return [m for m in merged.values() if isinstance(m, Reject)]


def with_pass_spread(
    draft: Draft, name: str, held: Mapping[tuple[str, int], dict[str, object]]
) -> Draft:
    """The states without a Pass, each way into it, by its state and which of
    the state's parts it is, with the Assign held gives it."""
    gone = state_at(draft.states, name)
    states = {n: state for n, state in draft.states.items() if n != name}
    enclosing = draft.enclosing
    for owner in dict.fromkeys(owner for owner, _ in held):
        parts = enumerate(parts_of(state_at(states, owner)))
        states[owner] = with_parts(
            [led_past(part, gone, held.get((owner, i))) for i, part in parts]
        )
        enclosing = narrow(enclosing, draft.states, owner, name)
    return replace(draft, states=states, enclosing=enclosing)


def led_past(part: State, gone: State, values: dict[str, object] | None) -> State:
    """A part of a state whose way goes past a Pass that is gone, assigning the
    values, or as it is where it has none to take."""
    if values is None:
        return part
    key = leads_by(part)
    led = {**assign_before(part, key, values), key: gone.get("Next")}
    return commented_with(led, gone.get("Comment"), after=True)


def way_assign(
    holder: dict[str, object],
    owner: dict[str, object],
    assign: dict[str, object],
    codes: list[str],
) -> dict[str, object] | Reject | None:
    """The Assign of a way into a Pass with the Pass's assignments in it, as
    spread_passes says. Refused where a check finds that the way cannot hold
    them, and None where a value it assigns again may be undefined."""
    # Only a Pass, a Wait, a Choice, a Task, a Parallel or a Map has a Next;
    # of them, only the last three may have a Catch or a retrier.
    if holder is owner and calls_out(owner):
        reason = failure_escapes(owner, assign)
        if reason is not None:
            return reason
    own = assigns(holder)
    read = resolve_reads(own, codes)
    if isinstance(read, Reject):
        return read
    # A name both assign drops the way's value, which the Pass's new value
    # evaluates in its place where it reads it: one that may be undefined
    # could pass there through a test such as $type() where the way's
    # Assign would fail.
    if any(n in assign and not v.defined for n, v in read.items()):
        return None
    # The way still evaluates what the Pass does not assign again. What its
    # values read of $states they read alike, as the Pass's assignments go
    # in the way's own Assign, which evaluates them now; what the Pass reads
    # of $states spread_passes has weighed. A string that spells a name, or a
    # binding of one, keeps the Pass.
    kept = set(read) - set(assign)
    reason = evaluated_once(read, codes, kept) or captures({"Assign": assign}, read)
    if reason is not None:
        return reason
    moved = {k: written_sum(read_through(v, read)) for k, v in assign.items()}
    return then(own, moved)


# What a value fold_constants writes out may be, where any will do.
ANY_KIND = (object,)
# The fields it leaves as they are: the parts it folds in turn, and a Condition.
NOT_FOLDED = frozenset(
    {"Type", "Next", "Default", "End", "Choices", "Catch", "Retry", "Condition"}
)


def fold_constants(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """Each expression that reads no variable and gives the same value
    wherever it is evaluated, as constant says, as the value written out, as
    a hand-writer writes 0 for (2 - 2) * -1: where values written in the
    source are read in place of variables, what is left is such an
    expression. A Condition is left to thread_choices, which decides a test
    from the values known along each way, a loop's first round only; the
    Error and Cause of a Fail take only a string."""
    states = {
        name: with_parts([folded_part(part) for part in parts_of(state)])
        for name, state in draft.states.items()
    }
    return replace(draft, states=states), []


def folded_part(part: State) -> State:
    """A part of a state with the value each of its fields gives written out, a
    Condition and the parts that fold on their own left as they are."""
    return {key: folded_field(key, value) for key, value in part.items()}


def folded_field(key: str, value: object) -> object:
    """A field of a state, by its key, with what it gives written out."""
    if key in UNREAD or key in NOT_FOLDED:
        return value
    if key == "Assign" and isinstance(value, dict):
        return {k: folded_whole(v, ANY_KIND) for k, v in value.items()}
    return folded_whole(value, (str,) if key in {"Error", "Cause"} else ANY_KIND)


def folded_whole(leaf: object, kinds: tuple[type, ...]) -> object:
    """The whole of a field, or of a variable's assignment, with what it gives
    written out, which keeps what the check knows of the assignment it makes."""
    value = folded(leaf, kinds)
    if value is leaf or not isinstance(leaf, Expr) or isinstance(value, Expr):
        return value
    return replace(written_value(value), defines=leaf.defines, excepts=leaf.excepts)


def folded(leaf: object, kinds: tuple[type, ...]) -> object:
    """A value with each expression in it that gives the same wherever it is
    evaluated as what it gives, written out, where that is of these kinds; one
    inside an object or an array is of any."""
    if isinstance(leaf, Expr) and isinstance(leaf.template, (dict, list)):
        return replace(leaf, template=folded(leaf.template, ANY_KIND))
    if isinstance(leaf, dict):
        return {k: folded(v, ANY_KIND) for k, v in leaf.items()}
    if isinstance(leaf, list):
        return [folded(v, ANY_KIND) for v in leaf]
    code = code_of(leaf)
    if code is None:
        return leaf
    found, value = constant(code)
    if not found or not isinstance(value, kinds) or reads_as_expression(value):
        return leaf
    return value


def reads_as_expression(value: object) -> bool:
    """Whether a value written out holds a string that opens or closes like a
    template, which would be read as one."""
    return any(
        isinstance(v, str) and (v.startswith("{%") or v.endswith("%}"))
        for v in leaves(value)
    )
