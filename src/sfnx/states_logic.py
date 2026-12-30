"""The states of a definition: the parts of one, what each part assigns, and how
they lead to one another. What is no state, or leads to none, reads as one that
holds nothing."""

import copy
import json
from collections.abc import Iterable, Mapping, Sequence

from sfnx.asl_logic import branches_of, dicts_in, processor_of, scope_states, text_in
from sfnx.expressions_logic import Expr, code_of, template_of
from sfnx.legality_logic import codes_of, expressions_in, without_comments
from sfnx.locations_logic import joined_comments
from sfnx.syntax_logic import names_read

# A state, or a part of one: a rule of a Choice or a catcher.
type State = dict[str, object]
type States = dict[str, State]

# The field that marks a state a `# state:` comment names, which the passes
# keep as it is under that name, and which the definition does not show.
NAMED = "sfnx.name"
# The variables the named assignment itself assigns in its Pass, which stay
# there though nothing reads them, as the name names that assignment; what
# other statements add to the Pass goes as it would anywhere.
NAMED_ASSIGNS = "sfnx.named_assigns"
# The states that call something, which may have a Catch and a Retry.
CALLING = frozenset({"Task", "Parallel", "Map"})


def state_at(states: States, name: object) -> State:
    """The state of a name, or an empty one where no state has it."""
    return states.get(name, {}) if isinstance(name, str) else {}


def kind_of(state: State) -> str:
    """The Type of a state, or an empty text for a part of one."""
    return text_in(state, "Type")


def calls_out(state: State) -> bool:
    """Whether a state is a Task, a Parallel or a Map."""
    return kind_of(state) in CALLING


def rules_of(state: State) -> list[State]:
    """The rules of a Choice, none for another state."""
    return dicts_in(state.get("Choices"))


def catchers_of(state: State) -> list[State]:
    """The catchers of a state, none for one without a Catch."""
    return dicts_in(state.get("Catch"))


def target_in(part: State, key: str) -> str | None:
    """The state a transition of a part of a state leads to, if it has one."""
    target = part.get(key)
    return target if isinstance(target, str) else None


def leads_by(part: State) -> str:
    """The key of the transition of a part of a state."""
    return "Next" if "Next" in part else "Default"


def assigns(holder: State) -> dict[str, object]:
    """What a state or a rule assigns."""
    assign = holder.get("Assign")
    return assign if isinstance(assign, dict) else {}


def then(first: dict[str, object], second: dict[str, object]) -> dict[str, object]:
    """The assignments of first and then of second in one Assign, each where
    it is last written: a name second assigns again goes after the rest of
    first, as Python evaluates the later assignment later and a hand-writer
    writes the keys in the order of the source."""
    return {**{k: v for k, v in first.items() if k not in second}, **second}


def parts_of(state: State) -> list[State]:
    """The state and the parts of it that hold a transition of their own, a
    Choice's rules and the catchers, counted as holders_of gives them: the
    state is the first."""
    return [state, *rules_of(state), *catchers_of(state)]


def parts_with_fields(states: States) -> list[tuple[State, State]]:
    """Each part of each state, as parts_of gives them, with a copy of the
    fields it has."""
    return [(part, {**part}) for state in states.values() for part in parts_of(state)]


def with_parts(parts: Sequence[State]) -> State:
    """The state whose parts, as parts_of gives them, are these."""
    if not parts:
        return {}
    state, *others = parts
    rules = len(rules_of(state))
    given = {"Choices": others[:rules], "Catch": others[rules:]}
    return {key: given[key] if key in given else state[key] for key in state}


def holders_of(state: State) -> list[State]:
    """The parts of a state whose Assign runs on a way out of it: a Choice's
    rules and its own, which its Default applies, and a Task's, a Wait's, a
    Parallel's or a Map's own and its catchers'. A Succeed and a Fail have
    none."""
    kind = kind_of(state)
    if kind in {"Succeed", "Fail"}:
        return []
    return [state, *(rules_of(state) if kind == "Choice" else catchers_of(state))]


def part_at(state: State, part: int) -> State:
    """The part of a state that is counted so, or an empty one where the state
    has none such."""
    holders = holders_of(state)
    return holders[part] if 0 <= part < len(holders) else {}


def links(state: State) -> list[tuple[State, str, str]]:
    """Each transition out of a state, as the part that holds it, its key and
    the state it leads to: the state's Next, a Choice's rules and Default,
    and each catcher's Next."""
    return [
        (holder, key, target)
        for holder in parts_of(state)
        for key in ("Next", "Default")
        if (target := target_in(holder, key)) is not None
    ]


def ways_out(state: State) -> list[tuple[State, str | None]]:
    """Each way out of a state, as the part whose Assign runs on it and the
    state it leads to, or None where it ends: a Choice's rules, and its own
    Assign for its Default; any other state's own Assign for its Next or its
    End, and each catcher's for its Next. A Succeed and a Fail end."""
    kind = kind_of(state)
    if kind in {"Succeed", "Fail"}:
        return []
    if kind == "Choice":
        rules = [(rule, target_in(rule, "Next")) for rule in rules_of(state)]
        return [*rules, (state, target_in(state, "Default"))]
    catchers = [(c, target_in(c, "Next")) for c in catchers_of(state)]
    return [(state, target_in(state, "Next")), *catchers]


def leading(states: States) -> dict[str, list[str]]:
    """The states each state is led to from, once for each transition."""
    found: dict[str, list[str]] = {}
    for name, state in states.items():
        for _, _, target in links(state):
            found.setdefault(target, []).append(name)
    return found


def reached(states: States, starts: Iterable[str]) -> set[str]:
    """The states the transitions lead to from the starts, the starts
    included."""
    found = set(starts)
    pending = list(found)
    while pending:
        for _, _, target in links(state_at(states, pending.pop())):
            if target not in found:
                found.add(target)
                pending.append(target)
    return found


def reached_without(states: States, start: str, avoided: str) -> set[str]:
    """The states the transitions lead to from start without passing through
    avoided, start included."""
    found = {start}
    pending = [start]
    while pending:
        for _, _, target in links(state_at(states, pending.pop())):
            if target != avoided and target not in found:
                found.add(target)
                pending.append(target)
    return found


def unreachable(definition: State) -> list[str]:
    """The states no transition leads to from the start."""
    states = scope_states(definition)
    reachable = reached(states, [text_in(definition, "StartAt")])
    return [name for name in states if name not in reachable]


def circles(states: States, start: str) -> bool:
    """Whether a Choice leads back to itself through Choices alone."""
    seen: set[str] = set()
    pending = [start]
    while pending:
        for _, target in ways_out(state_at(states, pending.pop())):
            if target == start:
                return True
            if target is None or target in seen:
                continue
            if kind_of(state_at(states, target)) == "Choice":
                seen.add(target)
                pending.append(target)
    return False


def redirect(states: States, renamed: Mapping[str, str]) -> States:
    """Each transition to a state renamed leads to the state it is renamed
    to."""
    return {
        name: with_parts([led_to(part, renamed) for part in parts_of(state)])
        for name, state in states.items()
    }


def led_to(part: State, renamed: Mapping[str, str]) -> State:
    """A part of a state whose own transitions lead to the states renamed says."""
    return {
        key: renamed.get(value, value)
        if key in {"Next", "Default"} and isinstance(value, str)
        else value
        for key, value in part.items()
    }


def variables_read(state: State) -> set[str]:
    """The variables the expressions of a state, or of a part of one, read."""
    return {name for code in codes_of(state) for name in names_read(code)}


def variables_in(value: object) -> set[str]:
    """The variables the expressions of a value read, such as those of all
    that a state assigns."""
    return {name for code in expressions_in(value) for name in names_read(code)}


def joined_remarks(remarks: Iterable[str | None]) -> str | None:
    """The comments of a state, one a line, without those there are none of."""
    return "\n".join(remark for remark in remarks if remark) or None


def commented(state: State, comment: str | None) -> State:
    """The state, or Choice rule, with its Comment first after any Type, where
    a person puts it. As it is where there is no comment."""
    if not comment:
        return {**state}
    kind = {key: state[key] for key in ("Type",) if key in state}
    rest = {key: v for key, v in state.items() if key not in {"Type", "Comment"}}
    return {**kind, "Comment": comment, **rest}


def commented_with(holder: State, comment: object, after: bool = False) -> State:
    """A rule with another comment joined to its own, before it or after."""
    own = holder.get("Comment")
    joined = joined_comments(own, comment) if after else joined_comments(comment, own)
    if joined is None:
        return holder
    return {**holder, "Comment": joined}


def assign_before(holder: State, key: str, values: dict[str, object]) -> State:
    """A state or a rule with values as its Assign: where it has none, just
    before the transition of key, as the fields are written where they come
    from the source."""
    if "Assign" in holder:
        return {**holder, "Assign": values}
    written_out: State = {}
    for field_key, value in holder.items():
        if field_key == key:
            written_out["Assign"] = values
        written_out[field_key] = value
    return written_out


def machines_in(scope: State) -> list[State]:
    """A definition, and each branch and Map processor in it, however deep."""
    inner = [
        found
        for state in scope_states(scope).values()
        for held in [*branches_of(state), processor_of(state)]
        if held is not None
        for found in machines_in(held)
    ]
    return [scope, *inner]


def leaves(value: object) -> list[object]:
    """The scalars of a value written out."""
    if isinstance(value, dict):
        return [leaf for v in value.values() for leaf in leaves(v)]
    if isinstance(value, list):
        return [leaf for v in value for leaf in leaves(v)]
    return [value]


def strings(value: object) -> list[str]:
    """The texts of a part of a definition, those of its expressions too."""
    value = template_of(value)
    if isinstance(value, dict):
        return [text for item in value.values() for text in strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in strings(item)]
    return [value] if isinstance(value, str) else []


def snapshot(node: object) -> object:
    """An independent copy of the emitted ASL, including containers inside
    expression templates, without copying compiler analysis and types."""
    return copy.deepcopy(emitted(node))


def emitted(node: object) -> object:
    """A definition as JSON: each Expr in a field as its template."""
    if isinstance(node, dict):
        return {k: emitted(v) for k, v in node.items()}
    if isinstance(node, list):
        return [emitted(v) for v in node]
    return template_of(node)


def emitted_definition(definition: State) -> State:
    """A definition as JSON."""
    return {key: emitted(value) for key, value in definition.items()}


def loose_expressions(definition: State) -> list[str]:
    """The {% %} strings of a definition outside an Expr and a Comment, which
    the passes do not read: the compiler writes each expression as an Expr."""
    return loose_in(without_comments(definition))


def loose_in(value: object) -> list[str]:
    """The {% %} strings of a value outside an Expr."""
    if isinstance(value, Expr):
        return []
    if isinstance(value, dict):
        return [text for item in value.values() for text in loose_in(item)]
    if isinstance(value, list):
        return [text for item in value for text in loose_in(item)]
    return [] if code_of(value) is None else [str(value)]


def changed_states(before: object, after: object) -> list[str]:
    """The states that differ between two States fields, each as a line: -
    and the state as it was for one that went, + and the state as it is for
    one that came, and both for one that changed, in the order of before,
    then of the states that came."""
    was = before if isinstance(before, dict) else {}
    now = after if isinstance(after, dict) else {}
    return [
        f"{sign} {name}: "
        + json.dumps(emitted(held[name]), ensure_ascii=False, default=str)
        for name in dict.fromkeys([*was, *now])
        if was.get(name) != now.get(name)
        for sign, held in (("-", was), ("+", now))
        if held.get(name) is not None
    ]
