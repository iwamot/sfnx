"""Choices that lead straight to another Choice, joined with it."""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace

from sfnx.asl_logic import text_in
from sfnx.drafts_logic import Draft, Refusal, narrow, without_unreachable
from sfnx.expressions_logic import Expr, code_of, expression, template_of
from sfnx.legality_logic import (
    Differs,
    Reject,
    captures,
    codes_of,
    context_invariant,
    evaluated_once,
    expressions_in,
)
from sfnx.locations_logic import joined_comments
from sfnx.states_logic import (
    NAMED,
    State,
    States,
    assigns,
    circles,
    commented_with,
    holders_of,
    kind_of,
    leading,
    leads_by,
    part_at,
    parts_of,
    rules_of,
    state_at,
    target_in,
    then,
    variables_read,
    with_parts,
)
from sfnx.syntax_logic import (
    lone_variable,
    names_read,
    opposite_numeric_test,
    stronger_numeric_test,
)
from sfnx.values_logic import (
    as_expr,
    both,
    composed,
    grouped,
    in_place_of,
    put_in_place,
    template_code,
)


def merge_choices(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """A Choice whose Default leads to a Choice that nothing else leads to, as
    one Choice with the rules of both, the first's before the second's, as a
    hand-writer lists the tests of `if a: ... ` and a following `if b: ...`.
    The first's own Assign runs on its Default, so it goes in each rule of the
    second too. Only where the second reads nothing the first's own Assign
    assigns, which it would read before it is assigned."""
    # Merging transfers the second Choice's outgoing transitions to the
    # first. Every remaining state keeps the same number of incoming
    # transitions, so the counts stay valid throughout this pass.
    incoming = {name: len(owners) for name, owners in leading(draft.states).items()}
    merged = True
    while merged:
        merged = False
        for name in draft.states:
            if default_merges(draft.states, name, incoming):
                draft = with_default_merged(draft, name)
                merged = True
                break
    return draft, []


def joinable(state: State) -> bool:
    """Whether a state is a Choice that another may take in: one that no
    `# state:` comment names."""
    return kind_of(state) == "Choice" and NAMED not in state


def default_merges(states: States, name: str, incoming: Mapping[str, int]) -> bool:
    """Whether a state is a Choice whose Default leads to another that merges into
    it, as merge_choices says, where incoming counts the transitions to each
    state."""
    first = state_at(states, name)
    second = target_in(first, "Default")
    return (
        kind_of(first) == "Choice"
        and second is not None
        and second != name
        and joinable(state_at(states, second))
        and incoming.get(second) == 1
        and not assigns(first).keys() & variables_read(state_at(states, second))
    )


def with_default_merged(draft: Draft, name: str) -> Draft:
    """The states with a Choice and the Choice its Default leads to as one."""
    first = state_at(draft.states, name)
    target = target_in(first, "Default")
    if target is None:
        return draft
    second = state_at(draft.states, target)
    rules, later = rules_of(first), rules_of(second)
    own = assigns(first)
    if own:
        later = [
            commented_with(
                {**rule, "Assign": then(own, assigns(rule))}, first.get("Comment")
            )
            for rule in later
        ]
    both_ = {**first, "Choices": [*rules, *later], "Default": second.get("Default")}
    if assign := then(own, assigns(second)):
        both_["Assign"] = assign
    whole = commented_with(both_, second.get("Comment"), after=True)
    left = {n: state for n, state in draft.states.items() if n != target}
    # The second's rules went past what they did before.
    passed = {
        (name, len(rules) + i): draft.passed[target, i]
        for i in range(1, len(later) + 1)
        if (target, i) in draft.passed
    }
    return replace(
        draft,
        states={**left, name: whole},
        enclosing=narrow(draft.enclosing, draft.states, name, target),
        passed={**draft.passed, **passed},
    )


def take_in_choices(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """A transition of a Choice that leads straight to another Choice takes in
    that one's tests, as a hand-writer lists the tests of `if a:` and the `if
    b:` right inside it, or right after it, in one Choice: a rule `c` becomes
    a rule `c and b` for each rule `b` of the second, in its order, and a
    rule `c` to the second's Default; a Default takes the second's rules after
    the first's own. The second's tests and Assign read what the transition
    assigns as the expressions it assigns them, which the first evaluates
    with the same variables and input as its Assign, and the transition's
    Assign goes on each way out, so a value that fails still fails the
    Choice. JSONata's `and` evaluates no more once one side is false
    (measured), so a test reached only through `c` is not evaluated
    otherwise. Not where such an expression gives another value each time
    it is evaluated, where the second reads the state it is in, binds a
    name it would read, or spells one in a string, as the text of jsonata()
    may, which is not a read and stays as it is. The second stays for the
    other ways into it."""
    refusals: list[Refusal] = []
    taken = True
    while taken:
        taken = False
        for name, part in choice_ways(draft.states):
            found = with_choice_joined(draft, name, part)
            if isinstance(found, Reject):
                refusals.append(Refusal("take_in_choices", found))
            elif found is not None:
                draft = found
                taken = True
                break
    return without_unreachable(draft), refusals


def choice_ways(states: States) -> list[tuple[str, int]]:
    """Each transition of each Choice, by the Choice and which of its parts it
    is: its rules in their order, then its Default, which is the Choice's
    own."""
    return [
        (name, part)
        for name, state in states.items()
        if kind_of(state) == "Choice"
        for part in [*range(1, len(holders_of(state))), 0]
    ]


def with_choice_joined(draft: Draft, name: str, part: int) -> Draft | Reject | None:
    """The states with a transition of a Choice, by which of its parts it is,
    joined with the Choice it leads to, as take_in_choices says: turned where
    turned_test gives a test for that, and with the second's ways out taken
    in otherwise. Refused where a check finds that the second's tests cannot
    be read there, and None where it leads to no Choice to take in."""
    way = part_at(state_at(draft.states, name), part)
    target = target_in(way, leads_by(way))
    if target is None or target == name:
        return None
    second = state_at(draft.states, target)
    if not joinable(second):
        return None
    # A Choice that leads back to itself through Choices alone would be taken
    # in again each time, as a loop unrolled without end, so it is taken in
    # once into each Choice.
    if (name, target) in draft.taken_in:
        return None
    read = read_as_values(second, assigns(way))
    if isinstance(read, Reject):
        return read
    tests = [rule.get("Condition") for rule in read.rules]
    turned = turned_test(draft, name, part, tests)
    if turned is not None:
        return with_last_rule_turned(draft, name, turned)
    return with_choice_taken_in(draft, name, part, read)


def turned_test(
    draft: Draft, name: str, part: int, later: list[object]
) -> object | None:
    """The opposite of the test of a Choice's last rule that leads to another
    Choice, whose tests are later, where the exit is to be put before the
    continuation: a last rule `a > 0` into another Choice, with an exit on
    Default, becomes `a <= 0` to that exit and continues on Default. Taking
    in that Default needs no copy of `a > 0` in every later rule. Same-path
    bounds already collapse to one comparison. Assign, Output and rule
    comments keep their own route. None for any other."""
    first = state_at(draft.states, name)
    rule = part_at(first, part)
    exit_, target = target_in(first, "Default"), target_in(rule, "Next")
    if (
        part == 0
        or part != len(holders_of(first)) - 1
        or not rule.keys() <= {"Condition", "Next"}
        or first.get("Assign")
        or "Output" in first
        or exit_ is None
        or kind_of(state_at(draft.states, exit_)) == "Choice"
        or target is None
        or circles(draft.states, target)
    ):
        return None
    code = code_of(rule.get("Condition"))
    if code is None:
        return None
    opposite = opposite_numeric_test(code)
    if opposite is None or all(
        stronger_numeric_test(code, template_code(test)) is not None for test in later
    ):
        return None
    return composed(rule.get("Condition"), opposite, [])


def with_last_rule_turned(draft: Draft, name: str, condition: object) -> Draft:
    """The states with the last rule of a Choice testing condition, its Next
    and the Choice's Default in each other's place."""
    first = state_at(draft.states, name)
    own, *others = holders_of(first) or [first]
    last = len(others)
    rule = others[-1] if others else {}
    turned = {**rule, "Condition": condition, "Next": own.get("Default")}
    parts = [{**own, "Default": rule.get("Next")}, *others[:-1], turned]
    passed = {
        **draft.passed,
        (name, last): draft.past(name, 0),
        (name, 0): draft.past(name, last),
    }
    states = {**draft.states, name: with_parts(parts)}
    return replace(draft, states=states, passed=passed)


@dataclass(frozen=True)
class Taken:
    """The rules, the Default and the own Assign of a Choice, as a transition
    that leads to it reads them."""

    rules: list[State]
    default: str
    own: dict[str, object]


def with_choice_taken_in(draft: Draft, name: str, part: int, taken: Taken) -> Draft:
    """The states with what a transition of a Choice reads of the Choice it
    leads to, as read_as_values gives it, in the place of the transition."""
    first = state_at(draft.states, name)
    way = part_at(first, part)
    target = text_in(way, leads_by(way))
    rules = rules_of(first)
    comment = state_at(draft.states, target).get("Comment")
    values = assigns(way)
    # Each way out describes the transition it takes the place of, whose
    # Assign it takes, as merge_choices does.
    if part:
        described = joined_comments(way.get("Comment"), comment)
    else:
        described = way.get("Comment") if values else None
    ways = [
        commented_with({**rule, "Assign": then(values, assigns(rule))}, described)
        for rule in taken.rules
    ]
    rest = commented_with(
        {**way, leads_by(way): taken.default, "Assign": then(values, taken.own)},
        comment,
        after=True,
    )
    if part:
        tested = [both_tested(way, rule) for rule in ways]
        whole = {**first, "Choices": [*rules[: part - 1], *tested, rest, *rules[part:]]}
    else:
        whole = {**rest, "Choices": [*rules, *ways]}
    past = past_when_taken_in(draft, name, part, len(rules), target, len(ways))
    circling = {(name, target)} if circles(draft.states, target) else set()
    return replace(
        draft,
        states={**draft.states, name: written_out(whole)},
        enclosing=narrow(draft.enclosing, draft.states, name, target),
        passed={**draft.passed, **{(name, i): p for i, p in enumerate(past)}},
        taken_in=draft.taken_in | circling,
    )


def past_when_taken_in(
    draft: Draft, name: str, part: int, rules: int, target: str, ways: int
) -> list[frozenset[str]]:
    """What each part of a Choice went past once a transition of it is written as
    the ways out of the Choice it leads to, given how many rules each has. A way
    out went past what the transition it takes the place of went past, and what
    the second's own went past."""
    before = draft.past(name, part)
    own = [draft.past(name, i) for i in range(rules + 1)]
    last = before | draft.past(target, 0)
    taken = [before | draft.past(target, i) for i in range(1, ways + 1)]
    if part:
        return [*own[:part], *taken, last, *own[part + 1 :]]
    return [last, *own[1:], *taken]


def both_tested(way: State, rule: State) -> State:
    """A rule of the Choice a rule leads to, which tests what both do."""
    first, second = way.get("Condition"), rule.get("Condition")
    return {**rule, "Condition": both(first, second, first_follows=True)}


def written_out(state: State) -> State:
    """A state without the Assigns of its parts that assign nothing."""
    return with_parts(
        [
            {k: v for k, v in part.items() if k != "Assign" or v}
            for part in parts_of(state)
        ]
    )


def read_as_values(choice: State, values: dict[str, object]) -> Taken | Reject:
    """A Choice's rules, Default and own Assign, reading the variables values
    assigns as the expressions they take. Refused where that is not how the
    Choice would read them."""
    codes = codes_of(choice)
    reads = {read for code in codes for read in names_read(code)}
    used = {n: template_code(v) for n, v in values.items() if n in reads}
    reason = (
        context_invariant(codes, Differs.STATE)
        or evaluated_on_each_way(choice, values, used)
        or captures(choice, {n: expression(code) for n, code in used.items()})
    )
    if reason is not None:
        return reason
    read = {n: Assigned(values[n], code) for n, code in used.items()}
    own = {name: replaced(value, read) for name, value in assigns(choice).items()}
    rules = [replaced_in_rule(rule, read) for rule in rules_of(choice)]
    return Taken(rules, text_in(choice, "Default"), own)


@dataclass(frozen=True)
class Assigned:
    """What a transition assigns a variable, and its code."""

    value: object
    code: str


def replaced_in_rule(rule: State, read: Mapping[str, Assigned]) -> State:
    """A rule that reads each variable as what it is assigned, its Comment as it
    is and its Condition as an expression still."""
    return {
        key: value if key == "Comment" else replaced(value, read, key == "Condition")
        for key, value in rule.items()
    }


def replaced(
    leaf: object,
    read: Mapping[str, Assigned],
    test: bool = False,
    around: Expr | None = None,
) -> object:
    """A value that reads each variable as what it is assigned: a variable
    alone as the value as written, but for a test, which stays an
    expression. A part of an object or an array reads what the whole around
    it reads."""
    item = template_of(leaf)
    around = leaf if isinstance(leaf, Expr) else around
    if isinstance(item, dict):
        return {k: replaced(v, read, False, around) for k, v in item.items()}
    if isinstance(item, list):
        return [replaced(v, read, False, around) for v in item]
    code = code_of(item)
    if code is None or not read:
        return leaf
    whole = lone_variable(code)
    if whole is not None and whole in read and not test:
        return in_place_of(leaf, read[whole].value)
    codes = {name: assigned.code for name, assigned in read.items()}
    values = [as_expr(assigned.value) for assigned in read.values()]
    return composed(leaf, with_values(code, codes), values, around=around)


def with_values(code: str, used: Mapping[str, str]) -> str:
    """Code that reads each variable as its value. A value read more than once
    is bound once in a block, as a hand-writer binds a long one, where what is
    bound so hides no name that a value reads, bound or put in its place."""
    pattern = re.compile(r"\$(" + "|".join(map(re.escape, used)) + r")(?!\w)")
    counts = Counter(found[1] for found in pattern.finditer(code))
    alone = {name: grouped(value) for name, value in used.items()}
    once = [name for name in used if counts[name] > 1]
    read = {
        n for name, value in used.items() if counts[name] for n in names_read(value)
    }
    if not once or read & set(once):
        return put_in_place(code, used, alone)
    inline = {name: value for name, value in used.items() if counts[name] == 1}
    bindings = "".join(f"${name} := {used[name]}; " for name in once)
    return "(" + bindings + put_in_place(code, inline, alone) + ")"


def evaluated_on_each_way(
    choice: dict[str, object], values: dict[str, object], used: dict[str, str]
) -> Reject | None:
    """Whether the values a transition assigns, read in place of their
    variables in a Choice it leads to, are evaluated as often as the
    transition evaluated them, as evaluated_once says, on each way out: a
    rule's tests up to its own, then the rest of the rule, whose Assign goes
    on the way with the transition's, or every test, then the Choice's own
    Assign, on the Default. A variable the transition assigns no value counts
    for nothing."""
    read = {n: as_expr(values[n]) for n in used if n in values}
    rules = rules_of(choice)
    tests = [expressions_in(rule.get("Condition")) for rule in rules]
    rests = [{k: v for k, v in rule.items() if k != "Condition"} for rule in rules]
    ways = [(tests[: i + 1], rest) for i, rest in enumerate(rests)]
    ways.append((tests, {"Assign": assigns(choice)}))
    for tested, rest in ways:
        codes = [code for test in tested for code in test] + codes_of(rest)
        reason = evaluated_once(read, codes, set(read) - set(assigns(rest)))
        if reason is not None:
            return reason
    return None
