"""Values that read variables whose assignments have not run yet, as the
expressions those assign."""

import ast
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace

from sfnx.drafts_logic import Refusal
from sfnx.expressions_logic import Expr, expression, index, literal, spelling
from sfnx.expressions_logic import variable as variable_read
from sfnx.functions_logic import changed_names, makes_state
from sfnx.jsontypes_logic import ERROR_OUTPUT, Type
from sfnx.legality_logic import (
    Differs,
    context_invariant,
    expressions_in,
    read_at_most_once,
)
from sfnx.module_logic import qualified
from sfnx.names_logic import names_written
from sfnx.pending_logic import gives_way, replaceable
from sfnx.syntax_logic import Strictness, strictness
from sfnx.values_logic import bound_in, bound_once, shorter, spelled_in

# The error, as the Assign of a catcher reads it.
ERROR_READ = expression("$states.errorOutput", type=ERROR_OUTPUT)


def makes_state_in(node: ast.expr, names: dict[str, str]) -> bool:
    """Whether a value calls what makes a state, where names are what the module
    imports: translating it again would name its states again."""
    return any(
        isinstance(part, ast.Call) and makes_state(qualified(part.func, names))
        for part in ast.walk(node)
    )


def variable_of(
    name: str, spellings: Mapping[str, str], type: Type | None, boolean: bool = False
) -> Expr:
    """A variable as read, which holds a boolean for sure where every value
    assigned it that reaches the read is one."""
    return replace(variable_read(name, spellings, type), boolean=boolean)


def typed_as(value: Expr, declared: Type | None) -> Expr:
    """A value of the type declared for it, or of its own where none is."""
    return value if declared is None else replace(value, type=declared)


def known_type(declared: Type | None, value: Expr, before: Type | None) -> Type | None:
    """The type a variable has once it takes a value: the one declared with the
    assignment, that of the value, or the one declared for the name before."""
    return declared or value.type or before


def keeps_its_value(
    name: str, node: ast.expr, bound: Expr | None, spellings: Mapping[str, str]
) -> bool:
    """Whether a variable is assigned its own value: reading a variable neither
    fails nor is undefined, so nothing is left to do. A name bound to an
    expression, such as the parameter of a function called directly, becomes a
    variable as any assignment makes it one."""
    return (
        isinstance(node, ast.Name)
        and node.id == name
        and bound is not None
        and bound.code == variable_read(name, spellings).code
    )


def reads_among(value: Expr, values: Collection[str]) -> list[str]:
    """The variables of some that a value reads, in order."""
    return sorted(name for name in values if name in value.variables)


def any_changes(values: Collection[Expr]) -> bool:
    """Whether any of some values changes on evaluation."""
    return any(value.volatile for value in values)


def to_read(values: Mapping[str, Expr], reads: Sequence[str]) -> dict[str, Expr] | None:
    """Those of some values that are read, to read in place of their variables:
    None where nothing is read, or where one changes on evaluation, as it would
    give another value there."""
    read = {name: values[name] for name in reads if name in values}
    return None if not read or any_changes(read.values()) else read


def all_held(
    values: Mapping[str, Expr], reads: Sequence[str]
) -> dict[str, Expr] | None:
    """Those of some values that are read, or None where one is not among them."""
    read = {name: values[name] for name in reads if name in values}
    return read if len(read) == len(set(reads)) else None


def past_reading(spelled: Expr, value: Expr, pending: Collection[str]) -> Expr:
    """A value with those it reads written in it, or the value as it is where
    jsonata() still reads one by its name, which no expression replaces."""
    return value if reads_among(spelled, pending) else spelled


def touches(values: Mapping[str, Expr], pending: Collection[str]) -> bool:
    """Whether values assigned together read or assign what is pending."""
    reads = (name for value in values.values() for name in value.variables)
    return not {*values, *reads}.isdisjoint(pending)


def bound_inside(
    bindings: Mapping[str, Expr], own: Collection[str], local: bool
) -> dict[str, Expr]:
    """What a function run by parallel() or a map finds bound, where own are the
    names it binds itself: those shadow the ones around a function defined in
    the scope that runs it, which local says."""
    return without(bindings, own) if local else {**bindings}


def read_around(
    bindings: Mapping[str, Expr], parameters: Collection[str], local: bool
) -> tuple[dict[str, Expr], set[str]]:
    """What a function run by parallel() or a map reads of the variables of the
    scope that runs it, and the input among them: all where it is defined in
    it, which local says, and nothing where the module defines it."""
    return ({**bindings}, {*parameters}) if local else ({}, set())


def assigned_expressions(
    statements: Sequence[ast.stmt],
    bindings: Mapping[str, Expr],
    parameters: Collection[str],
    spellings: Mapping[str, str],
) -> dict[str, Expr]:
    """The names bound to expressions that some statements give another value,
    with what each is bound to, in order. The parameters are not assigned."""
    names = sorted(changed_names(statements) & bindings.keys() - {*parameters})
    return {
        name: bindings[name]
        for name in names
        if bindings[name] != variable_of(name, spellings, bindings[name].type)
    }


def without[T](values: Mapping[str, T], names: Collection[str]) -> dict[str, T]:
    """Some values but for those of the names."""
    return {name: value for name, value in values.items() if name not in names}


def bound_reads(
    value: Expr | None, values: Mapping[str, Expr], spellings: Mapping[str, str]
) -> dict[str, Expr]:
    """The values read more than once in a value and longer than a binding,
    by their variables: bound to their names at the start of the value, as a
    hand-writer binds a long value, rather than written at each read. Only
    where the value reads each of them on every evaluation, so the binding
    evaluates nothing the value would not; where something before the first
    read fails too, the cause names the bound one first (AD-FAILURE-ORDER).
    None are where there is no value that reads them by name."""
    if value is None:
        return {}
    counts = {n: spelled_in(value.code, spelling(n, spellings)) for n in values}
    return {
        name: first
        for name, first in values.items()
        if counts[name] > 1
        and strictness(value.code, spelling(name, spellings)) is Strictness.ALWAYS
        and bound_once(spelling(name, spellings), first, counts[name])
    }


def with_long_bound(
    whole: Expr,
    partly: Expr | None,
    bound: Mapping[str, Expr],
    spellings: Mapping[str, str],
) -> Expr:
    """whole, a value with those it reads written at each read, or partly, the
    value that reads those of bound by their names, with them bound at its
    start, where there is such a value and it is shorter."""
    if partly is None:
        return whole
    bindings = {spelling(name, spellings): value for name, value in bound.items()}
    binding = bound_in(partly, bindings)
    return binding if shorter(binding, whole) else whole


def replaced_by(
    pending: Mapping[str, Expr],
    name: str,
    value: Expr,
    spellings: Mapping[str, str],
) -> bool:
    """Whether the pending value of a name, if there is one, gives way to a new
    one, as gives_way says, so that the new one shares the state."""
    first = pending.get(name)
    others = [other for held, other in pending.items() if held != name]
    return first is None or gives_way(first, value, spelling(name, spellings), others)


def all_replaced_by(
    pending: Mapping[str, Expr],
    names: Sequence[str],
    values: Sequence[Expr],
    read: Sequence[Expr],
    spellings: Mapping[str, str],
) -> bool:
    """Whether the pending value of each name a, b = x, y assigns gives way to its
    new one, where read are the new values as they read the pending ones."""
    together = [*zip(names, values, read, strict=False)]
    return all(
        first is None
        or gives_way(
            first,
            value,
            spelling(name, spellings),
            [other for held, _, other in together if held != name],
        )
        for name, value, _ in together
        for first in [pending.get(name)]
    )


def starts_over(
    pending: Mapping[str, Expr],
    name: str,
    value: Expr,
    spellings: Mapping[str, str],
) -> bool:
    """Whether the pending value of a name, if there is one, can go as a loop
    assigns the name its first value: a value that may fail keeps a state of
    its own, as Python evaluates it first."""
    first = pending.get(name)
    return first is None or replaceable(first, value, spelling(name, spellings))


def items_at(whole: Expr, names: Iterable[str]) -> dict[str, Expr]:
    """The item a value gives each of names to unpack it, read from it again."""
    return {name: index(whole, literal(i)) for i, name in enumerate(names)}


def held_on_every_path(bindings: Iterable[str], partial: Collection[str]) -> set[str]:
    """The variables that hold a value on every path to here, where partial are
    those only some paths assign."""
    return {name for name in bindings if name not in partial}


def by_name(names: Iterable[str], values: Iterable[Expr]) -> dict[str, Expr]:
    """The value each of names takes."""
    return dict(zip(names, values, strict=False))


def known_boolean(bound: Expr | None) -> bool:
    """Whether a variable is known to hold a boolean, where it is bound."""
    return bound is not None and bound.boolean


def overlaid(values: Mapping[str, Expr], more: Mapping[str, Expr]) -> dict[str, Expr]:
    """What some variables are read as, those of more in place of what values
    has for them."""
    return {**values, **more}


def with_error(name: str, values: Mapping[str, Expr]) -> dict[str, Expr]:
    """What a value reads in the Assign of the catchers that lead to an except
    clause: its error by name, and some values."""
    return {name: ERROR_READ, **values}


def still(values: Sequence[Expr], hands_on: bool) -> bool | Refusal:
    """Whether values read the same in the Assign or the Output of the
    state that holds them as in a state after it, where hands_on says whether
    the state after it has the same input. The State part of the
    context names the state it is read in, and what $eval, or code the
    parser cannot read, reads is not known. The time and a random value
    are read when the Assign runs: for a Task, a Parallel, a Map or a
    Wait, when it ends (measured), and for a Choice rule, a catcher or a
    Pass, where it is, both after what comes before them, as Python reads
    them."""
    if any(value.sensitivity.dependencies_unknown for value in values):
        return False
    reason = context_invariant([value.code for value in values], Differs.CONTEXT)
    if reason is None and not hands_on:
        reason = context_invariant([value.code for value in values], Differs.INPUT)
    return True if reason is None else Refusal("holds_still", reason)


def markers(pending: Mapping[str, Expr]) -> dict[str, Expr]:
    """A name of its own in the place of each pending value, by variable."""
    return {
        name: expression(f"$sfnx_pending_{i}_", type=value.type)
        for i, (name, value) in enumerate(pending.items())
    }


def changing_marks(values: Mapping[str, Expr]) -> dict[str, Expr]:
    """Each of some values that changes on evaluation as a name of its own, which
    is counted where it lands, by variable."""
    changing = [name for name, value in values.items() if value.volatile]
    return {
        name: replace(
            values[name], code=f"$sfnx_read_{i}_", template=f"{{% $sfnx_read_{i}_ %}}"
        )
        for i, name in enumerate(changing)
    }


def reads_once(marked: Expr, marks: Mapping[str, Expr]) -> bool | Refusal:
    """Whether a value reads each mark once at most, as most_reads bounds it: each
    reading would evaluate the value again, where Python reads the one value the
    variable holds. A read in the function of a comprehension is one for each
    item."""
    codes = expressions_in(marked.template)
    reasons = [read_at_most_once(codes, mark.code[1:]) for mark in marks.values()]
    return next((Refusal("read_result", r) for r in reasons if r is not None), True)


def typed_from(
    values: Mapping[str, Expr], before: Mapping[str, Expr]
) -> dict[str, Expr]:
    """What some variables read as, each with the type it was bound with, which
    a declaration can give."""
    return {
        name: replace(value, type=before[name].type if name in before else value.type)
        for name, value in values.items()
    }


def reads_any(argument: ast.expr, names: Collection[str]) -> bool:
    """Whether an argument as it is written reads any of some variables."""
    return not names_written(argument).isdisjoint(names)
