"""Transitions past the Choices whose tests are decided by the values known along
them."""

import json
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TypeGuard

from sfnx.asl_logic import scope_states, text_in
from sfnx.drafts_logic import Draft, Refusal, narrow, without_unreachable
from sfnx.expressions_logic import code_of, template_of, written
from sfnx.legality_logic import (
    Differs,
    Reject,
    captures,
    context_invariant,
    evaluated_once,
    expressions_in,
    failure_escapes,
    resolve_reads,
)
from sfnx.locations_logic import joined_comments
from sfnx.states_logic import (
    NAMED,
    State,
    assigns,
    catchers_of,
    kind_of,
    leading,
    leads_by,
    part_at,
    parts_of,
    rules_of,
    state_at,
    target_in,
    then,
    variables_in,
    with_parts,
)
from sfnx.syntax_logic import constant
from sfnx.values_logic import read_through, written_sum

# A JSONata literal as the compiler writes one: a string in single or double
# quotes, a number, true, false or null.
LITERAL = r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null"""


# The tests a Choice rule makes of one variable that the compiler writes for
# `x is None`, `x is not None`, and `==`, `!=`, `<`, `<=`, `>` and `>=` of a
# literal.
IS_NONE = re.compile(r"\$not\(\$exists\(\$(\w+)\) and \$\1 != null\)")


IS_NOT_NONE = re.compile(r"\$exists\(\$(\w+)\) and \$\1 != null")


COMPARED = re.compile(rf"\$(\w+) (=|!=|<=|>=|<|>) ({LITERAL})")


# The value of each variable known where a transition is taken.
Known = dict[str, object]


def thread_choices(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """Each transition into a Choice whose tests are decided by values known
    along it, as the transition to where the Choice would send it: a flag that
    each path assigns a value written in the source, such as the stage a saga
    failed at, is tested where a hand-writer would have sent each path on to
    its own continuation. A Choice nothing leads to any more goes. The
    Assign of the rule or the Default the path takes goes in the transition
    that now skips it, where a failure ends the execution as it would in the
    Choice (a catcher's Assign does too; measured), and where its values
    read no part of `$states` that is the Choice's own, which is another
    state's there; the execution's input reads the same. A name that
    transition assigns, which they would read before it is assigned, they
    read as the expression the transition assigns, which only
    thread_first_rounds does, once for each Choice it goes past."""
    return threaded(draft, first_rounds=False)


def thread_first_rounds(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """What thread_choices does, and past a Choice whose Assign reads what the
    transition assigns, or that leads back to the Choice the transition is
    in, once, as in the first round of a loop whose first test it decides:
    taking each round in would run the loop as the file compiles, and never
    end for a loop that does not. The Draft notes the Choices each transition
    went past so."""
    return threaded(draft, first_rounds=True)


def threaded(draft: Draft, first_rounds: bool) -> tuple[Draft, list[Refusal]]:
    """What thread_choices does, and what thread_first_rounds does where
    first_rounds is set."""
    # A path sent past a Choice no longer joins the others there, so what is
    # known where it goes may grow: follow the values again until no
    # transition moves.
    refusals: list[Refusal] = []
    moved = True
    while moved:
        started = with_start_decided(draft)
        moved = started is not None
        draft = without_unreachable(started or draft)
        arriving = known_values(draft.definition())
        for name, state in draft.states.items():
            for part, known in arrivals_at_exits(state, arriving.get(name, {})):
                way, refused = way_past_choices(draft, name, part, known, first_rounds)
                refusals += refused
                moved = moved or goes_past(draft, name, part, way)
                draft = with_way(draft, name, part, way)
    return draft, refusals


def with_start_decided(draft: Draft) -> Draft | None:
    """The states without the Choice that starts them, as start_decided gives
    them; None where it stays."""
    decided = start_decided(draft.definition())
    if decided is None:
        return None
    # The Pass in the Choice's place went past none.
    passed = {
        way: past for way, past in draft.passed.items() if way != (draft.start, 0)
    }
    start, states = text_in(decided, "StartAt"), scope_states(decided)
    return replace(draft, start=start, states=states, passed=passed)


def arrivals_at_exits(state: State, known: Known) -> list[tuple[int, Known]]:
    """What is known when each transition out of a state is taken, by which of
    the state's parts holds it, in the order exits gives them."""
    return [
        (0 if holder is state else i, arriving)
        for i, (holder, key, arriving) in enumerate(exits(state, known), 1)
        if target_in(holder, key) is not None
    ]


@dataclass(frozen=True)
class Way:
    """Where a transition goes past the Choices decided along it."""

    target: str
    # What the ways it takes through them assign, and the Choices that do.
    taken: dict[str, object] = field(default_factory=dict)
    sources: tuple[str, ...] = ()
    comment: object = None
    # The Choices it went past as the first round of a loop.
    passed: frozenset[str] = frozenset()


def way_past_choices(
    draft: Draft, name: str, part: int, known: Known, first_rounds: bool
) -> tuple[Way, list[Refusal]]:
    """The way of a transition of a state, by which of its parts it is, past
    each Choice that what is known on it decides, as thread_choices says. A
    way that goes past none leads where the transition does and takes
    nothing."""
    holder = part_at(state_at(draft.states, name), part)
    start = text_in(holder, leads_by(holder))
    before = draft.past(name, part)
    way = Way(start, comment=holder.get("Comment"), passed=before)
    refusals: list[Refusal] = []
    seen: set[str] = set()
    while passable(state_at(draft.states, way.target)) and way.target not in seen:
        seen.add(way.target)
        decided = decide(state_at(draft.states, way.target), known)
        if decided is None:
            break
        following, rule = decided
        if not assigns(rule):
            way = replace(way, target=following)
            continue
        # A Task's, a Parallel's or a Map's own Assign has its Catch and its
        # retriers take a failure the Choice would not.
        owner = state_at(draft.states, name) if part == 0 else None
        current = then(assigns(holder), way.taken)
        # Choices that lead to each other would each be gone past again, round
        # after round, where the way into them changes on each.
        once = first_rounds and way.target not in way.passed
        assign = assigned_on_the_way(owner, current, assigns(rule), once)
        if not isinstance(assign, dict):
            refusals += [assign] if isinstance(assign, Refusal) else []
            break
        again = bool(variables_in(assigns(rule)) & current.keys())
        known = assigned(known, assign)
        way = Way(
            following,
            {**way.taken, **assign},
            (*way.sources, way.target),
            joined_comments(way.comment, rule.get("Comment")),
            way.passed | {way.target} if again else way.passed,
        )
    if way.target != start or not way.taken:
        return way, refusals
    # A rule that leads back to the Choice it is in, as a loop's Default does,
    # is taken as the first round, once.
    if not first_rounds or start in before:
        return Way(start, passed=way.passed), refusals
    return replace(way, passed=way.passed | {start}), refusals


def passable(state: State) -> bool:
    """Whether a transition may go past a state: a Choice that no `# state:`
    comment names."""
    return kind_of(state) == "Choice" and NAMED not in state


def goes_past(draft: Draft, name: str, part: int, way: Way) -> bool:
    """Whether a way leads elsewhere than the transition it is of, or assigns
    more than that."""
    holder = part_at(state_at(draft.states, name), part)
    return way.target != holder.get(leads_by(holder)) or bool(way.taken)


def assigned_on_the_way(
    owner: dict[str, object] | None,
    current: dict[str, object],
    assign: dict[str, object],
    once: bool,
) -> dict[str, object] | Refusal | None:
    """What a Choice's rule assigns as a transition into the Choice assigns it,
    where the transition assigns current and owner is the state whose own
    Assign that is. Refused where a check finds that it would not do the
    same, and None where it reads what the transition assigns, which is read
    in place only where once is set."""
    # An Assign that cannot fail has no failure the owner's Catch would take.
    reason = failure_escapes(owner, assign) if owner is not None else None
    reason = reason or context_invariant(expressions_in(assign), Differs.STATES)
    if reason is not None:
        return Refusal("thread_choices", reason)
    if not variables_in(assign) & current.keys():
        return assign
    if not once:
        return None
    read = read_into_transition(assign, current)
    return Refusal("read_into_transition", read) if isinstance(read, Reject) else read


def with_way(draft: Draft, name: str, part: int, way: Way) -> Draft:
    """The states with a transition of a state, by which of its parts it is,
    on the way given."""
    passed = draft.passed
    if way.passed != draft.past(name, part):
        passed = {**passed, (name, part): way.passed}

    enclosing = draft.enclosing
    for source in way.sources:
        enclosing = narrow(enclosing, draft.states, name, source)
    parts = [
        on_the_way(holder, way) if i == part else holder
        for i, holder in enumerate(parts_of(state_at(draft.states, name)))
    ]
    states = {**draft.states, name: with_parts(parts)}
    return replace(draft, states=states, enclosing=enclosing, passed=passed)


def on_the_way(holder: State, way: Way) -> State:
    """A part of a state whose transition goes the way given."""
    led = {**holder, leads_by(holder): way.target}
    if not way.taken:
        return led
    taken = {**led, "Assign": then(assigns(holder), way.taken)}
    return taken if way.comment is None else {**taken, "Comment": way.comment}


def read_into_transition(
    assign: dict[str, object], current: dict[str, object]
) -> dict[str, object] | Reject:
    """An Assign that reads what a transition assigns, as that transition's
    Assign reads it: each such name as the expression it is assigned, as
    way_assign reads them. Refused where one cannot be read so."""
    codes = expressions_in(assign)
    values = resolve_reads(current, codes)
    if isinstance(values, Reject):
        return values
    # What the values read of $states they read alike: the new Assign goes in
    # the transition's, which evaluates them now. What assign itself reads
    # of $states thread_choices has weighed.
    # The transition still evaluates what assign does not assign again.
    kept = set(values) - set(assign)
    reason = evaluated_once(values, codes, kept) or captures({"Assign": assign}, values)
    if reason is not None:
        return reason
    return {k: written_sum(read_through(v, values)) for k, v in assign.items()}


def known_values(definition: dict[str, object]) -> dict[str, Known]:
    """The variables known on arriving at each state: those every path to it
    assigns the same value written in the source, found by following the
    transitions until nothing changes."""
    states = scope_states(definition)
    start = text_in(definition, "StartAt")
    arriving: dict[str, Known] = {start: {}}
    pending = [start]
    while pending:
        name = pending.pop()
        for holder, key, known in exits(state_at(states, name), arriving[name]):
            target = target_in(holder, key)
            if target is None:
                continue
            both = known_on_both(arriving.get(target), known)
            if arriving.get(target) != both:
                arriving[target] = both
                pending.append(target)
    return arriving


def known_on_both(before: Known | None, known: Known) -> Known:
    """What is known on arriving at a state from one more way, where before is
    what was known on the ways followed until then, if any."""
    if before is None:
        return known
    return {k: v for k, v in before.items() if k in known and same(known[k], v)}


def exits(
    state: dict[str, object], known: Known
) -> list[tuple[dict[str, object], str, Known]]:
    """Each transition out of a state, with the values known when it is taken:
    what the state and the transition assign on top of what was known on
    arriving. A Task's own Assign does not happen when a Catch is taken."""
    others = [
        (holder, "Next", assigned(known, holder.get("Assign")))
        for holder in [*rules_of(state), *catchers_of(state)]
    ]
    own = assigned(known, state.get("Assign"))
    return [
        *others,
        *((state, key, own) for key in ("Next", "Default") if key in state),
    ]


def assigned(known: Known, assign: object) -> Known:
    """What is known after an Assign: a value written in the source is known,
    and any other value makes its variable unknown."""
    if not isinstance(assign, dict):
        return known
    result = dict(known)
    for name, leaf in assign.items():
        value = template_of(leaf)
        if written(value) and not isinstance(value, (dict, list)):
            result[name] = value
        else:
            result.pop(name, None)
    return result


def start_decided(definition: dict[str, object]) -> dict[str, object] | None:
    """The definition without the Choice that starts it, where nothing leads
    back to that and tests that read no variable decide it, as written_test
    says, such as fold_start leaves one that reads a value written in the
    source; None for any other. The Choice becomes a Pass under its name with
    the Assign of the rule it takes, or its own for its Default, leading where
    that goes, or, with nothing to assign, gives its place as the start to
    that. The start is a way into the
    Choice that assigns nothing: the Pass is entered as the Choice was, with
    the same input and name, and a test written out whole neither fails nor
    is undefined."""
    states = scope_states(definition)
    start = text_in(definition, "StartAt")
    choice = state_at(states, start)
    if not passable(choice) or start in leading(states):
        return None
    taken = rule_taken(choice)
    if taken is None:
        return None
    target = target_in(taken, "Default" if taken is choice else "Next")
    # Where the rule leads to a Choice, the start stays as it is: not for
    # its meaning, which the Pass would keep, but so that take_in_choices
    # can take that Choice's tests into it and the start tests both in one
    # state, where a Pass before the Choice would add one on every
    # execution. Where take_in_choices takes none, the decided Choice stays,
    # as before.
    if target is None or kind_of(state_at(states, target)) == "Choice":
        return None
    if not assigns(taken):
        # Nothing to assign: the definition starts where the Choice leads.
        return {**definition, "StartAt": target}
    decided: dict[str, object] = {"Type": "Pass"}
    comment = (
        choice.get("Comment")
        if taken is choice
        else joined_comments(choice.get("Comment"), taken.get("Comment"))
    )
    if comment is not None:
        decided["Comment"] = comment
    decided["Assign"] = assigns(taken)
    decided["Next"] = target
    return {**definition, "States": {**states, start: decided}}


def rule_taken(choice: State) -> State | None:
    """The rule a Choice takes, or the Choice itself for its Default, where no
    test before that reads a variable; None where one does."""
    for rule in rules_of(choice):
        value = written_test(rule.get("Condition"))
        if value is None:
            return None
        if value:
            return rule
    return choice


def written_test(condition: object) -> bool | None:
    """The value of a Condition that reads no variable: true or false written
    out, as `if False:` gives, or an expression constant says the value of.
    None for any other."""
    condition = template_of(condition)
    if isinstance(condition, bool):
        return condition
    code = code_of(condition)
    if code is None:
        return None
    found, value = constant(code)
    return value if found and isinstance(value, bool) else None


def decide(
    choice: dict[str, object], known: Known
) -> tuple[str, dict[str, object]] | None:
    """Where a Choice sends a path, and the rule it takes, or the Choice itself
    for its Default, when its tests are decided by what is known."""
    for rule in rules_of(choice):
        matched = test(rule.get("Condition"), known)
        if matched is None:
            return None
        if matched:
            return leading_on(rule, "Next")
    return leading_on(choice, "Default")


def leading_on(part: State, key: str) -> tuple[str, State] | None:
    """Where a part of a Choice leads, and the part, if it leads anywhere."""
    target = target_in(part, key)
    return None if target is None else (target, part)


def test(condition: object, known: Known) -> bool | None:
    """The result of a test of one known variable, or None for any other."""
    code = code_of(condition)
    if code is None:
        return None
    for pattern, negated in ((IS_NONE, True), (IS_NOT_NONE, False)):
        found = pattern.fullmatch(code)
        if found and found[1] in known:
            present = known[found[1]] is not None
            return not present if negated else present
    found = COMPARED.fullmatch(code)
    if found and found[1] in known:
        value, comparison, other = known[found[1]], found[2], json_literal(found[3])
        if isinstance(other, ValueError):
            return None
        if comparison in ("=", "!="):
            equal = same(value, other)
            return equal if comparison == "=" else not equal
        # JSONata orders strings by UTF-16 units where Python orders them by
        # code points, so only numbers are ordered here.
        if number(value) and number(other):
            return ORDERS[comparison](value, other)
    return None


def number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


ORDERS: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def json_literal(code: str) -> object | ValueError:
    """The value of a JSONata literal as the compiler writes one, or what keeps
    Python from reading it."""
    quoted = code.startswith("'")
    text = '"' + code[1:-1].replace('"', '\\"') + '"' if quoted else code
    try:
        return json.loads(text)
    except ValueError as exc:
        return exc


def same(first: object, second: object) -> bool:
    """Whether JSONata's = holds: the same type and value, so true is not 1."""
    return (
        type(first) is type(second)
        and first == second
        or (
            type(first) in {int, float}
            and type(second) in {int, float}
            and first == second
        )
    )
