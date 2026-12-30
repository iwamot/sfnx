"""Whether a pass may move, copy or drop what a state evaluates, so that
each execution evaluates the same expressions, with the same values of the
variables, under the same catchers and retriers, and before or after the same
calls, as it did before the pass, but for what docs/language.md lists as
differences. Each check gives the reason it refuses, a Reject, or None where
it finds nothing against the move; the passes still decide what to move and
how to write it.

A reason is one of two kinds. A proof is refused where a property the move
needs could not be shown, as that a failure still ends the execution. A
blanket refuses every expression of a kind, as every one that reads the
state's own input, whether or not the move changes what it reads; these are
the checks later work is to replace with proofs."""

import json
from dataclasses import dataclass, replace
from enum import Enum

from sfnx.asl_logic import dicts_in, processor_of, scope_states, text_in
from sfnx.errors_logic import EVERYTHING
from sfnx.expressions_logic import (
    ATOM,
    WRITTEN,
    Expr,
    code_of,
    literal,
    template_of,
    written,
)
from sfnx.syntax_logic import (
    Strictness,
    UndefinedPropagation,
    evaluations,
    facts,
    names_read,
    path_alone,
    propagation,
    reads_context,
    reads_own_context,
    reads_own_states,
    reads_state_name,
    reads_the_input,
    reads_the_name,
    sensitivity,
    strictness,
)

# The errors a catcher or a retrier matches when a state's Assign or Output
# fails.
EVALUATION_ERRORS = frozenset({EVERYTHING, "States.QueryEvaluationError"})

PROOF = "proof"
BLANKET = "blanket"


class Reject(Enum):
    """Why a check refuses a move: its kind, and what it could not show."""

    HANDLER_TAKES_FAILURE = (
        PROOF,
        (
            "a Catch or a retrier of the state would take a failure of the value, "
            "which would end the execution where it was"
        ),
    )
    UNRESOLVED_READ = (
        PROOF,
        (
            "a variable the value reads is assigned something that is no one "
            "expression to read in its place"
        ),
    )
    NAME_CAPTURE = (
        PROOF,
        (
            "an expression where the value would go binds a name it reads, or "
            "spells the variable in a string"
        ),
    )
    OTHER_HANDLERS = (
        PROOF,
        (
            "the state's catchers take a failure of the value where they are not "
            "those of the try bodies the value is in"
        ),
    )
    EXPOSES_PARTIAL_ASSIGN = (
        PROOF,
        (
            "a catcher's way reads a variable assigned before a value that may "
            "fail, which a failing Assign would leave unassigned"
        ),
    )
    DEPENDENCIES_UNKNOWN = (
        PROOF,
        (
            "what the value reads is not written out, as with $eval or a "
            "jsonata() expression that is not settled"
        ),
    )
    CHANGES_EVALUATION_COUNT = (
        PROOF,
        (
            "the value may give another value each time it is evaluated, as "
            "$random() does, and would be evaluated more often than its assignment"
        ),
    )
    CHANGES_EVALUATION_INSTANCE = (
        PROOF,
        (
            "the value reads the time, and would be read in more than one "
            "evaluation, which may each read another time"
        ),
    )
    DROPS_FAILURE = (
        PROOF,
        (
            "a value that may fail or be undefined would be evaluated where its "
            "failure may not end what it ended, as in a branch, or where "
            "undefined may pass through"
        ),
    )
    CROSSES_EFFECT = (
        PROOF,
        (
            "the value reads the time, and would be evaluated on the other side "
            "of a call or a wait"
        ),
    )
    STATE_CONTEXT_CHANGES = (
        BLANKET,
        "the value reads a part of $states that is the state's own",
    )
    STATE_NAME_READ = (
        BLANKET,
        "the value reads the State part of the context, which names the state",
    )
    NAME_READ = (
        PROOF,
        (
            "the value may read the name of the state, which the state that "
            "takes its place has otherwise"
        ),
    )
    READS_CONTEXT = (
        BLANKET,
        (
            "the value may read the context it is evaluated in, as $string() "
            "does, which a filter where it would go gives otherwise"
        ),
    )

    @property
    def kind(self) -> str:
        return self.value[0]


class Differs(Enum):
    """What of $states is not the same where a value would go as where it is:
    every part that is a state's own (its input, its result, its error
    output, and the parts of the context not every state shares), the parts
    of the context not every state shares, only the state's input, only the
    State part, which names
    the state, or only the name, where one state takes the place of another
    that does the same: each entry into either is an entry into it, when it
    was entered and how often it was retried alike, as both count from each
    entry (measured)."""

    STATES = "states"
    CONTEXT = "context"
    INPUT = "input"
    STATE = "state"
    NAME = "name"


def failure_escapes(state: dict[str, object], values: object) -> Reject | None:
    """Whether values may go in the Assign or the Output of a state and fail
    there as they would where they are: no catcher or retrier of the state
    takes a failure of an expression, as may_fold says, or nothing in them
    can fail or be undefined, as failsafe says."""
    if may_fold(state) or failsafe(values):
        return None
    return Reject.HANDLER_TAKES_FAILURE


def context_invariant(codes: list[str], differs: Differs) -> Reject | None:
    """Whether code reads the same of $states where a value would go as where
    it is, given what of $states differs between the two."""
    if differs is Differs.NAME:
        return Reject.NAME_READ if any(map(reads_the_name, codes)) else None
    if differs is Differs.STATE:
        return Reject.STATE_NAME_READ if any(map(reads_state_name, codes)) else None
    if differs is Differs.INPUT:
        reads = reads_the_input
    else:
        reads = reads_own_states if differs is Differs.STATES else reads_own_context
    return Reject.STATE_CONTEXT_CHANGES if any(map(reads, codes)) else None


def dependencies_known(codes: list[str]) -> Reject | None:
    """Whether what each code reads is written out, which the other checks
    need to judge it."""
    if any(sensitivity(code).dependencies_unknown for code in codes):
        return Reject.DEPENDENCIES_UNKNOWN
    return None


def failure_kept(code: str, values: dict[str, Expr]) -> Reject | None:
    """Whether code read in place of the assignments of values, by the names
    it reads them as, fails wherever one of them would have failed: each
    that may fail or be undefined is the code itself, whose undefined fails
    as the Assign would, or is never undefined and read every time the code
    is evaluated."""
    # Where two may fail, the other's failure may come first: allowed by
    # AD-FAILURE-ORDER.
    for name, value in values.items():
        if failsafe(value):
            continue
        if propagation(code, name) is UndefinedPropagation.PROPAGATES:
            continue
        if value.defined and strictness(code, name) is Strictness.ALWAYS:
            continue
        return Reject.DROPS_FAILURE
    return None


@dataclass(frozen=True)
class Field:
    """The code of a field a state evaluates: whether before the state's call
    or wait, or in a state that makes none, and whether the state may
    evaluate it more than once, as a retrier runs a state again and a Map's
    ItemSelector runs for each item."""

    code: str
    before_effect: bool
    repeated: bool = False


@dataclass(frozen=True)
class Read:
    """The code a value would be read in: whether no call or wait is shown to
    come between the value's assignment and it, false wherever that is not
    shown, and whether it may be evaluated more than once."""

    code: str
    same_interval: bool
    repeated: bool = False


# The fields of the states that call or wait, evaluated before the call or
# the wait; their other fields are evaluated after it. A Map evaluates its
# ItemSelector for each item.
BEFORE = {
    "Task": frozenset(
        {"Arguments", "Credentials", "TimeoutSeconds", "HeartbeatSeconds"}
    ),
    "Parallel": frozenset({"Arguments"}),
    "Map": frozenset({"Items", "MaxConcurrency", "ToleratedFailureCount"}),
    "Wait": frozenset({"Seconds", "Timestamp"}),
}
EACH_ITEM = {"Map": frozenset({"ItemSelector"})}
# The fields that hold no expression evaluated where the state is.
NOT_EVALUATED = frozenset(
    {"Type", "Comment", "Next", "End", "Default", "Retry", "Branches", "ItemProcessor"}
)


def fields_of(state: dict[str, object]) -> list[Field]:
    """The code of each expression a state evaluates, with where it is
    evaluated: a Choice's rules, a catcher's Assign and Output among them. A
    state with a retrier may evaluate any of them again."""
    kind = text_in(state, "Type")
    retried = kind in {"Task", "Parallel", "Map"} and "Retry" in state
    found = []
    for key, value in state.items():
        if key in NOT_EVALUATED:
            continue
        before_effect = kind not in BEFORE or key in BEFORE[kind]
        repeated = retried or key in EACH_ITEM.get(kind, frozenset())
        found += [
            Field(code, before_effect, repeated) for code in codes_of({key: value})
        ]
    return found


def evaluated_as_before(value: Expr, name: str, reads: list[Read]) -> Reject | None:
    """Whether a value that changes on evaluation, read in place of the
    variable of a name in reads, gives what the one evaluation of its
    assignment gave: one that may give another value each time is read at
    most once, and the time is read in one code, which one evaluation reads
    once however often it reads it (measured), with no call or wait between
    it and the assignment. What it reads that is not written out refuses. A
    code evaluated more than once may read neither."""
    found = value.sensitivity
    if not found.varies:
        return None
    if found.dependencies_unknown:
        return Reject.DEPENDENCIES_UNKNOWN
    reading = [r for r in reads if name in names_read(r.code)]
    if not reading:
        return None
    if any(r.repeated for r in reading):
        return (
            Reject.CHANGES_EVALUATION_COUNT
            if found.evaluation_count
            else Reject.CHANGES_EVALUATION_INSTANCE
        )
    if found.evaluation_count:
        counts = [evaluations(r.code, name).maximum for r in reading]
        if None in counts or sum(c or 0 for c in counts) > 1:
            return Reject.CHANGES_EVALUATION_COUNT
    # Read in another state between the same calls and waits: allowed by
    # AD-TIMING-WITHIN-EFFECT-INTERVAL.
    if found.evaluation_instance:
        if len(reading) > 1:
            return Reject.CHANGES_EVALUATION_INSTANCE
        if not all(r.same_interval for r in reading):
            return Reject.CROSSES_EFFECT
    return None


def evaluated_once(
    values: dict[str, Expr], codes: list[str], kept: set[str]
) -> Reject | None:
    """Whether values, read in place of their variables in codes evaluated
    right where their assignments are, with no call or wait between, give
    what the one evaluation of each assignment gave, as evaluated_as_before
    says: an assignment that stays, as those in kept do, is evaluated where
    it is as well. The callers read the values in the Assign or the Output
    that evaluates the assignment, or in a Choice, so the time read there is
    read between the same calls and waits."""
    reads = [Read(code, same_interval=True) for code in codes]
    for name, value in values.items():
        own = [Read(f"${name}", same_interval=True)] if name in kept else []
        reason = evaluated_as_before(value, name, reads + own)
        if reason is not None:
            return reason
    return None


def read_at_most_once(codes: list[str], name: str) -> Reject | None:
    """Whether the codes, each evaluated once, evaluate a read of the variable
    of a name at most once between them, as evaluations bounds it: a read in
    the function a comprehension runs for each item may be one of many."""
    counts = [evaluations(code, name).maximum for code in codes]
    if None in counts or sum(c or 0 for c in counts) > 1:
        return Reject.CHANGES_EVALUATION_COUNT
    return None


def resolve_reads(
    assign: dict[str, object], codes: list[str] | None
) -> dict[str, Expr] | Reject:
    """The values an Assign gives the variables code reads, each as the
    expression to read in its place, as assigned_value says; of every name
    it assigns without codes. Refused where one is no one expression."""
    reads = None if codes is None else {r for c in codes for r in names_read(c)}
    found = {
        n: assigned_value(v) for n, v in assign.items() if reads is None or n in reads
    }
    values = {n: v for n, v in found.items() if v is not None}
    if len(values) < len(found):
        return Reject.UNRESOLVED_READ
    return values


def captures(holder: dict[str, object], values: dict[str, Expr]) -> Reject | None:
    """Whether writing values in place of their variables in holder would
    change what they read, as reads_as says of each. A value that may read
    the context it is evaluated in, as reads_context says, is not written in
    at all, wherever the variable is read."""
    if any(reads_context(v.code) for v in values.values()):
        return Reject.READS_CONTEXT
    if all(reads_as(holder, n, v) for n, v in values.items()):
        return None
    return Reject.NAME_CAPTURE


def may_fold(state: dict[str, object]) -> bool:
    """Whether what follows a Task, a Parallel or a Map can go in its Assign
    or its Output: its failure there ends the execution, as the failure of a
    state after it would."""
    return not takes_evaluation(state, "Catch") and not retries_evaluation(state)


def retries_evaluation(state: dict[str, object]) -> bool:
    """Whether a retrier of a state takes a failure of its Assign or its
    Output, which would call the state again."""
    return takes_evaluation(state, "Retry")


def takes_evaluation(state: dict[str, object], field: str) -> bool:
    """Whether a catcher or a retrier of a state takes a failure of its
    Assign or its Output: only States.ALL and States.QueryEvaluationError
    do (measured)."""
    taken = [h.get("ErrorEquals") for h in dicts_in(state.get(field))]
    listed = [error for errors in taken if isinstance(errors, list) for error in errors]
    return any(error in listed for error in EVALUATION_ERRORS)


def failsafe(field: object) -> bool:
    """Whether nothing in a field fails or is undefined, so neither a Catch
    nor a retrier of the state that holds it has a failure of it to take: a
    value written out, and expressions that never are undefined and fail for
    no value. Where one reads a variable the state assigns as the expression
    the state assigns it, it fails only where the state's Assign fails."""
    if isinstance(field, Expr):
        return field.defined and field.total
    if isinstance(field, dict):
        return all(failsafe(v) for v in field.values())
    if isinstance(field, list):
        return all(failsafe(v) for v in field)
    return not (isinstance(field, str) and field.startswith("{%"))


def assigned_value(template: object) -> Expr | None:
    """What an Assign writes for a variable, as an expression to read in its
    place: an expression, or a value written out, whose JSON is JSONata too.
    An object or an array with expressions among its values is one where no
    value is ever undefined: JSONata leaves an undefined value out of the
    object or the array, where the template fails, and an expression that
    may fail fails alike in both. Other such templates are no one
    expression, and neither is a {% %} string outside an Expr nor an object or
    an array with a number JSON does not hold. An expression
    keeps what the field's Expr knows of it, as whether it may fail or be
    undefined; the names it reads are those of its code, $states and functions
    among them, and it binds as tightly as an atom only where it is a path
    alone, which is what may be written in place of a variable read more than
    once."""
    if isinstance(template, Expr) and (
        code_of(template) is not None
        or (
            isinstance(template.template, (dict, list))
            and not written(template.template)
            and template.defined
        )
    ):
        code = template.code
        precedence = ATOM if path_alone(code) else WRITTEN
        return replace(
            template, variables=frozenset(names_read(code)), precedence=precedence
        )
    template = template_of(template)
    if isinstance(template, (dict, list)):
        if not written(template):
            return None
        try:
            code = json.dumps(
                template, ensure_ascii=False, allow_nan=False, default=template_of
            )
        except ValueError:
            return None
        return Expr(code, template, defined=True, total=True)
    if template is None or (
        isinstance(template, (str, int, float)) and written(template)
    ):
        return literal(template)
    return None


def reads_as(state: dict[str, object], name: str, value: Expr) -> bool:
    """Whether a value can be written where a state reads the variable of a
    name: no expression in the state binds that name, or a name the value
    reads, which would take them over, no string in one spells the name, as
    the text of jsonata() may, which is not a read and stays as it is, and
    the parser reads each, as what one it cannot read binds is not known."""
    names = {name, *(read for read in names_read(value.code))}
    found = [facts(code) for code in codes_of(state)]
    return all(
        f is not None and name not in f.spelled and not f.bound & names for f in found
    )


def codes_of(state: dict[str, object]) -> list[str]:
    """The JSONata of the {% %} strings in a state, a part of one or a
    definition, past the Comments, which Step Functions does not evaluate
    (measured)."""
    return expressions_in(without_comments(state))


def without_comments(part: dict[str, object]) -> dict[str, object]:
    """A state, a part of one or a definition without its Comment, those of its
    parts and those of the states in it. What a variable or an argument named
    Comment holds is no Comment, and stays."""
    held = {key: value for key, value in part.items() if key != "Comment"}
    for key in ("Choices", "Catch", "Retry", "Branches"):
        if key in held:
            held[key] = [without_comments(one) for one in dicts_in(held[key])]
    if (processor := processor_of(held)) is not None:
        held["ItemProcessor"] = without_comments(processor)
    if "States" in held:
        held["States"] = {
            name: without_comments(state) for name, state in scope_states(held).items()
        }
    return held


def expressions_in(node: object) -> list[str]:
    """The JSONata of the {% %} strings in a value, whatever its keys are named:
    a variable, an argument or a key of a result may be named as a field of a
    state is."""
    node = template_of(node)
    if isinstance(node, dict):
        return [code for value in node.values() for code in expressions_in(value)]
    if isinstance(node, list):
        return [c for item in node for c in expressions_in(item)]
    if isinstance(node, str) and node.startswith("{%") and node.endswith("%}"):
        return [node[2:-2]]
    return []
