"""Run a definition in JSONata mode locally, with each Task answered by a
function of the test's, so a test can follow where a workflow goes and what it
returns without AWS. The JSONata is evaluated with jsonata-python, with the
functions Step Functions adds and the behaviors docs/design.md records as
measured; docs/testing.md lists where a local run can still differ."""

import base64
import binascii
import decimal
import hashlib
import itertools
import json
import re
import time
import urllib.parse
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fractions import Fraction
from typing import TypeGuard

import jsonata
from jsonata.functions import Functions
from jsonata.parser import Parser
from jsonata.utils import Utils

from sfnx import regex
from sfnx.syntax import readable

EXCEEDED = "The specified tolerated failure threshold was exceeded"
MAP_RUN = "arn:aws:states:us-east-1:123456789012:mapRun:machine"
# The most seconds a Task's timeouts take (measured).
MOST_SECONDS = 99_999_999
# The ends of a Resource whose Task has a token in the Context Object; a
# request-response Task has none (measured).
TOKENED = (".waitForTaskToken", ".sync", ".sync:2")


class Failure(Exception):
    """An error and its cause: what a tasks function raises to fail its Task,
    and what reading the output of a failed execution raises."""

    def __init__(self, error: str, cause: str | None = ""):
        """cause is None for a Fail that has none, which a catcher reads as
        null (measured)."""
        super().__init__(error if cause is None else f"{error}: {cause}")
        self.error = error
        self.cause = cause


class Unsupported(ValueError):
    """A definition, or a field of one, that run() does not interpret. It is
    raised before anything runs, so it does not depend on the path taken."""


class InvalidDefinition(ValueError):
    """A definition Step Functions rejects when it validates it, so that it
    never runs there. It is raised before anything runs."""


@dataclass(frozen=True)
class Call:
    """A Task called, or the ItemReader of a Map read: the state, its Resource
    as written, and its Arguments evaluated."""

    state: str
    resource: str
    arguments: object


Tasks = Callable[[Call], object]


@dataclass(frozen=True)
class Wait:
    """A Wait that ended: the state, and the Seconds or the Timestamp it
    evaluated, the other None."""

    state: str
    seconds: int | None
    timestamp: str | None


Waits = Callable[[Wait], None]


class Execution:
    """What a run did: the states entered and the calls made, in order, and
    the output or the error."""

    def __init__(
        self,
        states: tuple[str, ...],
        calls: tuple[Call, ...],
        output: object = None,
        failure: Failure | None = None,
    ):
        self.states = states
        self.calls = calls
        self.error = None if failure is None else failure.error
        self.cause = None if failure is None else failure.cause
        self._output = output

    @property
    def output(self) -> object:
        """The output of the execution, or the Failure it failed with raised,
        so that a test expecting an output shows the error it got instead."""
        if self.error is not None:
            raise Failure(self.error, self.cause)
        return self._output

    def __repr__(self) -> str:
        ending = (
            f"output={self._output!r}"
            if self.error is None
            else f"error={self.error!r}, cause={self.cause!r}"
        )
        return f"Execution(states={self.states!r}, calls={self.calls!r}, {ending})"


@dataclass
class Record:
    """The tasks and waits functions of a run, and what the run has entered
    and called."""

    tasks: Tasks | None
    waits: Waits | None = None
    states: list[str] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)

    def call(self, state: str, resource: object, arguments: object) -> object:
        assert isinstance(resource, str)
        made = Call(state, resource, arguments)
        self.calls.append(made)
        if self.tasks is None:
            raise ValueError(f"{state} calls {resource}, and run() was given no tasks")
        return self.tasks(made)


REPLACED: ContextVar[Mapping[str, Callable[..., object]]] = ContextVar("replaced")


def run(
    definition: Mapping[str, object],
    execution_input: object,
    tasks: Tasks | None = None,
    *,
    functions: Mapping[str, Callable[..., object]] | None = None,
    on_wait: Waits | None = None,
    start_time: str = "2026-01-01T00:00:00.000Z",
) -> Execution:
    """Run a definition with the execution input given. tasks is called with
    each Task and each ItemReader, and returns the result or raises Failure.
    functions replaces JSONata functions by name, such as now or uuid, for a
    result that would otherwise change on every run. on_wait is called with
    each Wait once it has read what it waits for, before its Assign and
    Output. start_time is the Context Object's Execution.StartTime and the
    State.EnteredTime of every state; it does not move now or millis."""
    check(definition)
    record = Record(tasks, on_wait)
    token = REPLACED.set(dict(functions or {}))
    try:
        output = scope(
            definition,
            {},
            execution_input,
            execution_context(execution_input, start_time),
            record,
        )
    except Failure as failure:
        return Execution(tuple(record.states), tuple(record.calls), failure=failure)
    finally:
        REPLACED.reset(token)
    return Execution(tuple(record.states), tuple(record.calls), output)


# The fields run() interprets, or can leave aside because time does not pass
# in a local run: a Wait returns at once, a Retry does not wait between
# attempts, and a timeout fires only when a tasks function raises
# States.Timeout.
COMMON = frozenset({"Type", "Comment", "QueryLanguage"})
ACTION = frozenset({"Assign", "Output", "Retry", "Catch", "Next", "End"})
FIELDS = {
    "Task": ACTION
    | {"Resource", "Arguments", "Credentials", "TimeoutSeconds", "HeartbeatSeconds"},
    "Parallel": ACTION | {"Branches", "Arguments"},
    "Map": ACTION
    | {
        "ItemProcessor",
        "Items",
        "ItemReader",
        "ItemSelector",
        "ItemBatcher",
        "ResultWriter",
        "MaxConcurrency",
        "ToleratedFailureCount",
        "ToleratedFailurePercentage",
        "Label",
    },
    "Pass": frozenset({"Assign", "Output", "Next", "End"}),
    "Wait": frozenset({"Seconds", "Timestamp", "Assign", "Output", "Next", "End"}),
    "Choice": frozenset({"Choices", "Default", "Assign", "Output"}),
    "Succeed": frozenset({"Output"}),
    "Fail": frozenset({"Error", "Cause"}),
}
MACHINE = frozenset(
    {"StartAt", "States", "Comment", "QueryLanguage", "TimeoutSeconds", "Version"}
)
BRANCH = frozenset({"StartAt", "States", "Comment"})
PROCESSOR = BRANCH | {"ProcessorConfig"}
RULE = frozenset({"Condition", "Next", "Assign", "Output", "Comment"})
CATCHER = frozenset({"ErrorEquals", "Next", "Assign", "Output", "Comment"})
RETRIER = frozenset(
    {
        "ErrorEquals",
        "MaxAttempts",
        "IntervalSeconds",
        "BackoffRate",
        "MaxDelaySeconds",
        "JitterStrategy",
        "Comment",
    }
)
READER = frozenset({"Resource", "Arguments", "ReaderConfig"})
WRITER = frozenset({"Resource", "Arguments", "WriterConfig"})
BATCHER = frozenset({"MaxItemsPerBatch", "MaxInputBytesPerBatch", "BatchInput"})


def check(definition: Mapping[str, object]) -> None:
    """Raise Unsupported for a definition with a state that is not in JSONata
    mode, or with a state or a field run() does not interpret, and
    InvalidDefinition for one Step Functions rejects."""
    check_fields("the definition", definition, MACHINE)
    language = definition.get("QueryLanguage", "JSONPath")
    assert isinstance(language, str)
    check_states(definition, language)
    check_valid(definition, frozenset())
    check_whole(definition)


def either_language(state: Mapping[str, object]) -> bool:
    """Whether a Succeed or a Fail does the same in JSONPath as in JSONata: it
    has no field one of them reads otherwise, such as OutputPath or
    CausePath, and its Error and Cause are text JSONata would not evaluate."""
    if state["Type"] not in {"Succeed", "Fail"}:
        return False
    if set(state) - {"Type", "Comment", "QueryLanguage", "Error", "Cause"}:
        return False
    return not any(
        str(state[key]).startswith("{%") for key in ("Error", "Cause") if key in state
    )


def check_language(name: str, state: Mapping[str, object], language: str) -> None:
    """A state that runs otherwise in JSONPath is in JSONata."""
    if "QueryLanguage" in state and state["QueryLanguage"] != "JSONata":
        raise Unsupported(
            f"{name}: QueryLanguage {state['QueryLanguage']} is not run by"
            " sfnx.testing, which runs JSONata only"
        )
    if state.get("QueryLanguage", language) != "JSONata":
        raise Unsupported(
            f"{name}: the state is in {language}, as the definition does not"
            " set QueryLanguage to JSONata; set it there or on the state, as"
            " sfnx.testing runs JSONata only"
        )


def check_states(machine: Mapping[str, object], language: str) -> None:
    """A state is in its own QueryLanguage, or else in the definition's, which
    is JSONPath when the definition does not set one; a state in a branch or
    a Map reads the definition's too, not the Parallel's or the Map's
    (measured)."""
    listed = machine["States"]
    assert isinstance(listed, dict)
    for name, state in listed.items():
        assert isinstance(state, dict)
        kind = state["Type"]
        if kind not in FIELDS:
            raise Unsupported(
                f"{name}: the state type {kind} is not run by sfnx.testing"
            )
        if not either_language(state):
            check_language(name, state, language)
        check_fields(name, state, COMMON | FIELDS[kind])
        for key, allowed in [("Retry", RETRIER), ("Catch", CATCHER), ("Choices", RULE)]:
            for entry in state.get(key, []):
                check_fields(f"{name}.{key}", entry, allowed)
        for key, allowed in [
            ("ItemReader", READER),
            ("ResultWriter", WRITER),
            ("ItemBatcher", BATCHER),
        ]:
            if key in state:
                if not isinstance(state[key], dict):
                    raise Unsupported(
                        f"{name}: {key} is run by sfnx.testing only written as an"
                        " object"
                    )
                check_fields(f"{name}.{key}", state[key], allowed)
        if kind == "Map":
            check_interpreted(name, state)
        for branch in state.get("Branches", []):
            check_fields(f"{name}.Branches", branch, BRANCH)
            check_states(branch, language)
        if "ItemProcessor" in state:
            check_fields(f"{name}.ItemProcessor", state["ItemProcessor"], PROCESSOR)
            check_states(state["ItemProcessor"], language)


def check_interpreted(name: str, state: Mapping[str, object]) -> None:
    """What the fields of a Map say together that run() does not interpret:
    Items beside an ItemReader, and a WriterConfig without a Resource whose
    result is not known here. The documentation shows neither JSON Lines as
    the output of a state nor what FLATTEN makes of a failed execution there,
    and NONE gives the metadata of executions, which a local run has none of."""
    if "ItemReader" in state and "Items" in state:
        raise Unsupported(f"{name}: Items is not run with an ItemReader")
    writer = state.get("ResultWriter")
    if not isinstance(writer, dict) or set(writer) != {"WriterConfig"}:
        return
    config = writer["WriterConfig"]
    if config not in [
        {"Transformation": how, "OutputType": "JSON"} for how in ("COMPACT", "FLATTEN")
    ]:
        raise Unsupported(
            f"{name}.ResultWriter: WriterConfig without a Resource is run by"
            " sfnx.testing only with a Transformation of COMPACT or FLATTEN and"
            " an OutputType of JSON"
        )
    if config["Transformation"] == "FLATTEN" and (
        "ToleratedFailureCount" in state or "ToleratedFailurePercentage" in state
    ):
        raise Unsupported(
            f"{name}.ResultWriter: FLATTEN without a Resource is not run by"
            " sfnx.testing in a Map that tolerates failures"
        )


def check_fields(
    where: str, found: Mapping[str, object], allowed: frozenset[str]
) -> None:
    for key in found:
        if key not in allowed:
            raise Unsupported(f"{where}: {key} is not run by sfnx.testing")


# The fields of $states in every expression. The result is there too in the
# Assign and Output of the states that make one, and the error in those of a
# catcher (ValidateStateMachineDefinition; measured).
STATES_FIELDS = frozenset({"input", "context"})
RESULT_STATES = frozenset({"Task", "Parallel", "Map"})
# The fields of a state whose expressions are not the state's own: a Comment
# holds none, and the others hold rules, catchers or states of their own.
NESTED = frozenset({"Comment", "Choices", "Catch", "Branches", "ItemProcessor"})


def check_whole(definition: Mapping[str, object]) -> None:
    """What Step Functions rejects across the whole definition, branches and
    Map processors included (measured): two states of one name, two Maps of
    one Label, and no state that ends anything, where a Succeed or a Fail in
    a branch counts."""
    names: set[str] = set()
    labels: set[object] = set()
    ends = False
    for name, state in every_state(definition):
        if name in names:
            raise InvalidDefinition(f"{name}: another state has this name")
        names.add(name)
        if "Label" in state:
            if state["Label"] in labels:
                raise InvalidDefinition(
                    f"{name}: another Map has the Label {state['Label']}"
                )
            labels.add(state["Label"])
        ends = ends or state.get("End") is True or state["Type"] in {"Succeed", "Fail"}
    if not ends:
        raise InvalidDefinition("States: no state ends the execution")


def every_state(
    machine: Mapping[str, object],
) -> Iterator[tuple[str, dict[str, object]]]:
    """Each state of a definition, and of its branches and Map processors."""
    states = machine["States"]
    assert isinstance(states, dict)
    for name, state in states.items():
        yield name, state
        for inner in [*state.get("Branches", []), state.get("ItemProcessor")]:
            if inner is not None:
                yield from every_state(inner)


def check_valid(machine: Mapping[str, object], outer: frozenset[str]) -> None:
    """What Step Functions rejects in a definition, in the states of the
    machine or of one branch: a transition to a state that is not among them,
    a state other than the first that no state goes to, an expression that
    does not parse or reads a field $states lacks there, and an Assign of a
    name in outer, the variables assigned on the way into the branch
    (measured)."""
    states = machine["States"]
    assert isinstance(states, dict)
    if machine["StartAt"] not in states:
        raise InvalidDefinition(f"StartAt: there is no state {machine['StartAt']}")
    for name, state in states.items():
        for target, _ in transitions(state):
            if target not in states:
                raise InvalidDefinition(f"{name}: there is no state {target} to go to")
    # Step Functions reports a state no state leads to, not one only states
    # that nothing leads to lead to (measured).
    entered = {target for state in states.values() for target, _ in transitions(state)}
    for name in states:
        if name != machine["StartAt"] and name not in entered:
            raise InvalidDefinition(f"{name}: no state goes to it")
    for name, state in states.items():
        read = STATES_FIELDS | ({"result"} if state["Type"] in RESULT_STATES else set())
        for key, template in state.items():
            if key not in NESTED:
                allowed = read if key in {"Assign", "Output"} else STATES_FIELDS
                check_expressions(f"{name}.{key}", template, allowed)
        for rule in state.get("Choices", []):
            for key, template in rule.items():
                if key != "Comment":
                    check_expressions(f"{name}.Choices", template, STATES_FIELDS)
        errors = STATES_FIELDS | {"errorOutput"}
        for catcher in state.get("Catch", []):
            for key, template in catcher.items():
                if key != "Comment":
                    check_expressions(f"{name}.Catch", template, errors)
        for assign in [state, *state.get("Choices", []), *state.get("Catch", [])]:
            for variable in assign.get("Assign", {}):
                if variable in outer:
                    raise InvalidDefinition(
                        f"{name}: {variable} is assigned on the way into this"
                        " branch, and a branch cannot assign it again"
                    )
        check_resources(name, state)
        if state["Type"] in {"Parallel", "Map"}:
            into = reaching(states, name)
            before = {
                variable
                for source in states.values()
                for target, assigned in transitions(source)
                if target in into
                for variable in assigned
            }
            branches = state.get("Branches") or [state["ItemProcessor"]]
            for branch in branches:
                check_valid(branch, outer | before)


def check_resources(name: str, state: Mapping[str, object]) -> None:
    """An ItemReader has a Resource, and a ResultWriter has Resource and
    Arguments, which say where to write the results, WriterConfig, which says
    how to format them, or all three (AWS documentation). Arguments name the
    Bucket and the Prefix, which Step Functions needs too (measured)."""
    reader = state.get("ItemReader")
    if isinstance(reader, dict) and "Resource" not in reader:
        raise InvalidDefinition(f"{name}.ItemReader: there is no Resource")
    writer = state.get("ResultWriter")
    if not isinstance(writer, dict):
        return
    if not writer or ("Resource" in writer) != ("Arguments" in writer):
        raise InvalidDefinition(
            f"{name}.ResultWriter: it needs Resource and Arguments,"
            " WriterConfig, or all three"
        )
    arguments = writer.get("Arguments")
    if isinstance(arguments, dict):
        for key in ("Bucket", "Prefix"):
            if key not in arguments:
                raise InvalidDefinition(
                    f"{name}.ResultWriter: there is no {key} in Arguments"
                )


def transitions(state: Mapping[str, object]) -> list[tuple[object, dict[str, object]]]:
    """Where a state goes next, each with the variables assigned on the way:
    the state's for its Next or its Default, and a Choice rule's or a
    catcher's own."""
    assign = state.get("Assign", {})
    assert isinstance(assign, dict)
    taken = [(state[key], assign) for key in ["Next", "Default"] if key in state]
    for key in ["Choices", "Catch"]:
        entries = state.get(key, [])
        assert isinstance(entries, list)
        taken += [(entry["Next"], entry.get("Assign", {})) for entry in entries]
    return taken


def reaching(states: Mapping[str, Mapping[str, object]], name: str) -> set[str]:
    """The state named and every state from which it can be reached."""
    found = {name}
    grown = True
    while grown:
        grown = False
        for source, state in states.items():
            if source not in found and any(
                target in found for target, _ in transitions(state)
            ):
                found.add(source)
                grown = True
    return found


def check_expressions(where: str, template: object, allowed: frozenset[str]) -> None:
    """Every expression in a field parses, and reads of $states only the
    fields in allowed. Step Functions looks at a path that starts at $states,
    not at one that reaches it another way, such as ($states).result
    (measured)."""
    if isinstance(template, dict):
        for value in template.values():
            check_expressions(where, value, allowed)
    elif isinstance(template, list):
        for value in template:
            check_expressions(where, value, allowed)
    elif (code := expression(template)) is not None:
        try:
            parsed = jsonata.Jsonata(readable(code), regex.engine).ast
        except regex.Unread as exc:
            raise Unsupported(f"{where}: {exc}") from exc
        except (jsonata.JException, IndexError) as exc:
            raise InvalidDefinition(
                f"{where}: {code.strip()} does not parse: {exc}"
            ) from exc
        for name in states_fields(parsed):
            if name not in allowed:
                raise InvalidDefinition(f"{where}: $states has no {name} here")


def states_fields(parsed: object) -> set[str]:
    """The fields of $states a parsed expression reads by name."""
    found: set[str] = set()
    pending = [parsed]
    while pending:
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(node)
            continue
        if not isinstance(node, Parser.Symbol):
            continue
        steps = node.steps if node.type == "path" else None
        if (
            steps
            and steps[0].type == "variable"
            and steps[0].value == "states"
            and len(steps) > 1
            and steps[1].type == "name"
        ):
            found.add(str(steps[1].value))
        pending.extend(v for k, v in vars(node).items() if k != "_outer_instance")
    return found


def expression(template: object) -> str | None:
    """The JSONata of a string written as {% ... %}."""
    if (
        isinstance(template, str)
        and template.startswith("{%")
        and template.endswith("%}")
    ):
        return template[2:-2]
    return None


def evaluate(code: str, variables: Mapping[str, object], states: object) -> object:
    """jsonata-python reads a Python None as undefined, so JSON null goes in as
    its null value, and an undefined result fails as it does in Step Functions."""
    expression = jsonata.Jsonata(readable(code), regex.engine)
    expression.set_output_convert_nulls(False)
    # Step Functions has no $eval, so its name is as any that is not defined.
    expression.assign("eval", None)
    # The functions Step Functions adds to JSONata.
    expression.register_lambda("parse", parse)
    expression.register_lambda("uuid", new_uuid)
    expression.register_lambda("random", random_number)
    expression.register_lambda("range", range_numbers)
    expression.register_lambda("now", now)
    expression.register_lambda("millis", millis)
    expression.register_lambda("hash", digest)
    expression.register_lambda("partition", partition)
    # The functions whose Step Functions behavior differs from jsonata-python's.
    for name, function in DIFFERING.items():
        expression.register_function(name, Replaced(name, function))
    for name in [*NO_NULL, *NULL_AS_ITEM]:
        expression.register_function(name, NullRead(name))
    for name in CASTS:
        expression.register_function(name, Cast(name))
    for name, function in REPLACED.get({}).items():
        expression.register_lambda(name, function)
    try:
        bindings = {k: nulls(v) for k, v in {**variables, "states": states}.items()}
        result = expression.evaluate(None, bindings)
    except jsonata.JException as exc:
        raise Failure("States.QueryEvaluationError", str(exc)) from exc
    if result is None:
        raise Failure("States.QueryEvaluationError", f"{code} is undefined")
    value = Utils.convert_nulls(result)
    if not is_json(value):
        # A function, anywhere in the result, fails the field (measured).
        raise Failure(
            "States.QueryEvaluationError",
            f"{code} returned an unsupported result type",
        )
    return value


class Replaced(jsonata.Jsonata.JFunction):
    """A function in the place of the built-in function of a name, which
    takes its first argument from the context where the built-in's
    signature leaves that place to it, as $string() reads each item in a
    filter, and checks its arguments itself, in the words of the errors
    Step Functions gives (measured). It keeps the built-in's signature to say
    how many arguments it takes, as $map and a partial application ask, but
    not to check them."""

    def __init__(self, name: str, function: Callable[..., object]) -> None:
        super().__init__(None, None)
        frame = jsonata.Jsonata.static_frame
        assert frame is not None
        built_in = frame.lookup(name)
        assert isinstance(built_in, jsonata.Jsonata.JFunction)
        signature = built_in.signature
        assert signature is not None and signature._regex is not None
        self.pattern = signature._regex
        self.symbol = signature.get_symbol
        self.implementation = function
        self.signature = signature
        self.function_name = built_in.function_name
        self.built_in = built_in

    def validate(self, args: object, context: object) -> object:
        return args

    def get_number_of_args(self) -> int:
        return self.built_in.get_number_of_args()

    def call(self, input: object, args: object) -> object:
        written = list(args) if isinstance(args, list) else []
        found = self.pattern.fullmatch("".join(map(self.symbol, written)))
        if found is not None and found.group(1) == "":
            written = [input, *written]
        return self.implementation(*written)


def is_json(value: object) -> bool:
    """Whether a value is JSON: what a field can hold."""
    if isinstance(value, dict):
        return all(is_json(v) for v in value.values())
    if isinstance(value, list):
        return all(is_json(v) for v in value)
    return value is None or isinstance(value, (str, int, float, bool))


# jsonata-python passes an undefined argument as None, JSON null as its null
# value, and leaves an omitted one out, so the functions below take what they
# are given and check it as Step Functions does: too many arguments or one of
# the wrong type fail with T0410, and undefined gives undefined unless a
# docstring says otherwise (measured).


def mismatch(name: str, position: int) -> jsonata.JException:
    return jsonata.JException(
        f'T0410: Argument {position} of function "{name}" does not match'
        " function signature"
    )


def at_most(name: str, args: tuple[object, ...], count: int) -> None:
    if len(args) > count:
        raise mismatch(name, count + 1)


# The built-in functions that fail on a text jsonata-python reads with
# Python, which raises ValueError, as Step Functions fails them (measured):
# the message, and whether null fails the signature, as it does for
# $toMillis, where jsonata-python raises TypeError.
CASTS = {
    "number": ("D3030: Unable to cast value to a number: {}", False),
    "toMillis": (
        (
            "D3110: The argument of the toMillis function must be an ISO 8601 "
            "formatted timestamp. Given {}"
        ),
        True,
    ),
}


# The built-in functions that fail on null, by the positions it fails in, where
# jsonata-python raises a Python exception (measured).
NO_NULL = {
    "abs": {1},
    "ceil": {1},
    "floor": {1},
    "round": {1, 2},
    "sqrt": {1},
    "power": {1, 2},
    "formatBase": {1, 2},
    "formatInteger": {1, 2},
    "parseInteger": {1, 2},
    "join": {2},
    "sift": {1},
}
# The built-in functions that read null in the place of an array as an array
# of null alone, where jsonata-python reads no items, by those positions, all
# of them where None (measured).
NULL_AS_ITEM: dict[str, set[int] | None] = {
    "count": {1},
    "reverse": {1},
    "shuffle": {1},
    "single": {1},
    "sort": {1},
    "map": {1},
    "filter": {1},
    "reduce": {1},
    "zip": None,
}


class NullRead(jsonata.Jsonata.JFunction):
    """The built-in function of a name, with its signature, reading null as
    Step Functions does, as NO_NULL and NULL_AS_ITEM say. $sort of items that
    are not all strings or all numbers fails without a function to compare
    them, unless there is one item (measured)."""

    def __init__(self, name: str) -> None:
        super().__init__(None, None)
        frame = jsonata.Jsonata.static_frame
        assert frame is not None
        built_in = frame.lookup(name)
        assert isinstance(built_in, jsonata.Jsonata.JFunction)
        self.built_in = built_in
        self.signature = built_in.signature
        self.function_name = built_in.function_name
        self.name = name

    def validate(self, args: object, context: object) -> object:
        # Before the signature is checked, which takes null for undefined where
        # it asks for an array.
        assert self.signature is not None and isinstance(args, list)
        return self.signature.validate(with_nulls_read(self.name, args), context)

    def call(self, input: object, args: object) -> object:
        # The context the signature put in the place of an argument, or null
        # where a function such as $map calls this one.
        written = with_nulls_read(self.name, args if isinstance(args, list) else [])
        if (
            self.name == "sort"
            and written[1:] in ([], [None])
            and not sortable(written[0])
        ):
            raise jsonata.JException(
                "D3070: The single argument form of the sort function can only be"
                " applied to an array of strings or an array of numbers"
            )
        if self.name == "sort" and written[1:] not in ([], [None]):
            written[1] = in_order(written[1])
        return self.built_in.call(input, written)

    def get_number_of_args(self) -> int:
        return self.built_in.get_number_of_args()


def in_order(comparator: object) -> Callable[[object, object], int]:
    """The function of $sort as jsonata-python takes one: Step Functions moves
    an item before an earlier one only where the function says so, and leaves
    the others in the order they came (measured), where jsonata-python turns
    around those the function orders neither way."""
    compare = Functions.Comparator(comparator).compare
    return lambda later, earlier: -1 if compare(earlier, later) > 0 else 0


def with_nulls_read(name: str, args: list) -> list:
    """The arguments of a built-in function with each null as Step Functions
    reads it there."""
    fails = NO_NULL.get(name, set())
    items = NULL_AS_ITEM.get(name, set())
    read = []
    for position, arg in enumerate(args, 1):
        if arg is Utils.NULL_VALUE and position in fails:
            raise mismatch(name, position)
        one = arg is Utils.NULL_VALUE and (items is None or position in items)
        read.append([arg] if one else arg)
    return read


def sortable(items: object) -> bool:
    """Whether $sort orders the items without a function to compare them."""
    return (
        not isinstance(items, list)
        or len(items) < 2
        or all(isinstance(item, str) for item in items)
        or all(is_number(item) for item in items)
    )


class Cast(jsonata.Jsonata.JFunction):
    """The built-in function of a name, with its signature, failing as Step
    Functions does where jsonata-python raises a Python exception, as CASTS
    says: $number of a text that is not a number, and $toMillis of one that
    is not a timestamp or of null."""

    def __init__(self, name: str) -> None:
        super().__init__(None, None)
        frame = jsonata.Jsonata.static_frame
        assert frame is not None
        built_in = frame.lookup(name)
        assert isinstance(built_in, jsonata.Jsonata.JFunction)
        self.built_in = built_in
        self.signature = built_in.signature
        self.function_name = built_in.function_name
        self.name = name

    def call(self, input: object, args: object) -> object:
        message, null_fails = CASTS[self.name]
        written = args[0] if isinstance(args, list) and args else input
        if null_fails and written is Utils.NULL_VALUE:
            raise mismatch(self.name, 1)
        if isinstance(args, list) and Utils.NULL_VALUE in args[1:]:
            raise mismatch(self.name, args.index(Utils.NULL_VALUE, 1) + 1)
        try:
            return self.built_in.call(input, args)
        except ValueError as exc:
            raise jsonata.JException(message.format(json_text(written, None))) from exc

    def get_number_of_args(self) -> int:
        return self.built_in.get_number_of_args()


def is_number(value: object) -> TypeGuard[int | float]:
    """A JSON number: an int or a float, not a boolean."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def parse(*args: object) -> object:
    """$parse as Python's json reads the text, which accepts NaN and rejects
    single quotes where Step Functions does the opposite. No text or undefined
    gives undefined, and anything but a string fails (measured)."""
    at_most("parse", args, 1)
    text = args[0] if args else None
    if text is None:
        return None
    if not isinstance(text, str):
        raise mismatch("parse", 1)
    try:
        return nulls(json.loads(text))
    except ValueError as exc:
        raise jsonata.JException(str(exc)) from exc


def new_uuid(*args: object) -> str:
    """$uuid, which takes no argument (measured)."""
    at_most("uuid", args, 0)
    return str(uuid.uuid4())


def random_number(*args: object) -> float:
    """$random, from 0 up to 1, and the same for the same seed. The number a
    seed gives comes from its SHA-256, not the one Step Functions gives. A seed
    that is not a number fails (measured)."""
    at_most("random", args, 1)
    seed = args[0] if args else None
    return Functions.random() if seed is None else seeded_number(seed)


def seeded_number(seed: object) -> float:
    """The number from 0 up to 1 that $random gives for a seed."""
    if not is_number(seed):
        raise mismatch("random", 1)
    bits = hashlib.sha256(repr(float(seed)).encode()).digest()[:7]
    return int.from_bytes(bits) / 2**56


def text_argument(name: str, args: tuple[object, ...]) -> str | None:
    """The one text a function takes: None for undefined, and a failure for
    anything but a string (measured)."""
    at_most(name, args, 1)
    text = args[0] if args else None
    if text is not None and not isinstance(text, str):
        raise mismatch(name, 1)
    return text


def decode_url_component(*args: object) -> str | None:
    """$decodeUrlComponent as Step Functions evaluates it: + is a space, a
    malformed escape such as %zz fails, and a broken UTF-8 sequence is U+FFFD
    (measured)."""
    text = text_argument("decodeUrlComponent", args)
    if text is None:
        return None
    if re.search(r"%(?![0-9A-Fa-f]{2})", text):
        raise jsonata.JException(
            f"Malformed URL passed to $decodeUrlComponent(): {text}"
        )
    return urllib.parse.unquote_plus(text)


def base64_decode(*args: object) -> str | None:
    """$base64decode as Step Functions evaluates it: text missing its padding
    is read, and a character outside the alphabet fails (measured)."""
    text = text_argument("base64decode", args)
    if text is None:
        return None
    padded = text + "=" * (-len(text) % 4)
    try:
        return base64.b64decode(padded, validate=True).decode()
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise jsonata.JException(str(exc)) from exc


# The pictures the compiler writes for a format spec: whole numbers, grouped
# or not, with the digits after the decimal point the spec asked for, and the
# zeros a whole number is filled to, with the sign inside them.
GENERATED_PICTURE = re.compile(
    r"(?P<grouped>#,##)?0(?:\.(?P<decimals>0+))?|(?P<zeros>0+);-0+"
)


def format_number(*args: object) -> str | None:
    """$formatNumber as Step Functions evaluates it: the number is rounded
    half to even on the decimal it is written as, so 0.125 to two places is
    0.12 and 2.675 is 2.68 (measured). jsonata-python rounds the binary value
    instead, giving 0.13 and 2.67, so the pictures the compiler writes are
    evaluated here and any other is left to it. An undefined number gives
    undefined (measured)."""
    at_most("formatNumber", args, 3)
    value = args[0] if args else None
    picture = args[1] if len(args) > 1 else None
    options = args[2] if len(args) > 2 else None
    if value is None:
        return None
    if not is_number(value):
        raise mismatch("formatNumber", 1)
    if not isinstance(picture, str):
        raise mismatch("formatNumber", 2)
    if options is not None and not isinstance(options, dict):
        raise mismatch("formatNumber", 3)
    found = GENERATED_PICTURE.fullmatch(picture)
    if found is None or options is not None:
        return Functions.format_number(value, picture, options)
    places = len(found["decimals"] or "")
    with decimal.localcontext() as context:
        # The widest decimal a double holds is 309 digits, and the picture
        # asks for its own after the point.
        context.prec = 309 + places + 1
        written = decimal.Decimal(repr(value)).quantize(
            decimal.Decimal(1).scaleb(-places), rounding=decimal.ROUND_HALF_EVEN
        )
    if not found["zeros"]:
        return f"{written:,f}" if found["grouped"] else f"{written:f}"
    # The sign is written before the zeros and counts inside the width.
    width = len(found["zeros"])
    digits = f"{abs(written):f}"
    if written < 0:
        return "-" + digits.rjust(width - 1, "0")
    return digits.rjust(width, "0")


def string(*args: object) -> str | None:
    """$string as Step Functions evaluates it: a string as it is, and any
    other JSON value as the JSON text Step Functions writes, which
    jsonata-python writes otherwise for numbers and escapes (measured). true
    as the second argument puts each member on a line of its own, indented by
    two spaces. A function is left to jsonata-python, which writes it as an
    empty string, as Step Functions does."""
    at_most("string", args, 2)
    value = args[0] if args else None
    prettify = args[1] if len(args) > 1 else None
    if prettify is not None and not isinstance(prettify, bool):
        raise mismatch("string", 2)
    if value is None or isinstance(value, str):
        return value
    if value is not Utils.NULL_VALUE and not isinstance(
        value, (dict, list, int, float)
    ):
        return Functions.string(value, prettify)
    return json_text(value, 0 if prettify else None)


# The characters Step Functions escapes in JSON text. Every other character,
# U+0001 and U+2028 among them, is written as it is (measured).
JSON_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def json_text(value: object, depth: int | None) -> str:
    """A value as Step Functions writes it in $string: without spaces, or,
    with a depth, each member on a line indented two spaces for each level it
    is nested. A function, as JSONata writes one, is an empty string."""
    if value is Utils.NULL_VALUE:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return number_text(value)
    if isinstance(value, str):
        return '"' + "".join(JSON_ESCAPES.get(c, c) for c in value) + '"'
    inner = None if depth is None else depth + 1
    if isinstance(value, dict):
        colon = ":" if depth is None else ": "
        members = [
            json_text(k, None) + colon + json_text(v, inner) for k, v in value.items()
        ]
        return enclosed("{", members, "}", depth)
    if isinstance(value, list):
        return enclosed("[", [json_text(item, inner) for item in value], "]", depth)
    return '""'


def enclosed(start: str, members: list[str], end: str, depth: int | None) -> str:
    if depth is None or not members:
        return start + ",".join(members) + end
    indent = "\n" + "  " * (depth + 1)
    return start + indent + ("," + indent).join(members) + "\n" + "  " * depth + end


def number_text(number: float) -> str:
    """A number as Step Functions writes it in $string (measured): a whole
    number below 1e21 in its digits, a larger one in exponent notation, and any
    other rounded down to 15 significant digits, without trailing zeros, in
    exponent notation from 1e-7 down and wherever the digits end before the
    decimal point (1.23456789012345e+15)."""
    if number == int(number):
        return str(int(number)) if abs(number) < 1e21 else repr(float(number))
    with decimal.localcontext() as context:
        context.prec = 15
        context.rounding = decimal.ROUND_FLOOR
        rounded = (+decimal.Decimal(repr(number))).normalize()
    return str(rounded).replace("E", "e")


# A timezone as JSONata writes one. Step Functions reads utc as UTC, where
# jsonata-python fails on it (measured), and so does this for any other text.
TIMEZONE = re.compile(r"[+-]\d{4}")


def timezone_of(value: object) -> str | None:
    return value if isinstance(value, str) and TIMEZONE.fullmatch(value) else None


def millis(*args: object) -> int:
    """$millis, which takes no argument."""
    at_most("millis", args, 0)
    return int(time.time() * 1000)


def now(*args: object) -> str:
    """$now(), of the time it is."""
    return moment_text(datetime.now(UTC), *args)


def moment_text(moment: datetime, *args: object) -> str:
    """What $now() gives at a moment in UTC: the time to the millisecond, as
    Step Functions gives it, or written with the picture string and timezone
    given, which jsonata-python formats the way Step Functions does
    (measured)."""
    at_most("now", args, 2)
    picture = args[0] if args else None
    if picture is not None and not isinstance(picture, str):
        raise mismatch("now", 1)
    if picture is None:
        return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    written = Functions.datetime_from_millis(
        int(moment.timestamp() * 1000),
        picture,
        timezone_of(args[1] if len(args) > 1 else None),
    )
    assert written is not None
    return written


def from_millis(*args: object) -> str | None:
    """$fromMillis, with the timezone read as Step Functions reads it. Millis
    that are not a number, text among them, give undefined (measured)."""
    at_most("fromMillis", args, 3)
    millis = args[0] if args else None
    picture = args[1] if len(args) > 1 else None
    if not is_number(millis):
        return None
    if picture is not None and not isinstance(picture, str):
        raise mismatch("fromMillis", 2)
    return Functions.datetime_from_millis(
        millis, picture, timezone_of(args[2] if len(args) > 2 else None)
    )


# The built-in functions whose Step Functions behavior differs from
# jsonata-python's, as Step Functions evaluates them.
DIFFERING: dict[str, Callable[..., object]] = {
    "fromMillis": from_millis,
    "decodeUrlComponent": decode_url_component,
    "base64decode": base64_decode,
    "formatNumber": format_number,
    "string": string,
}


# The algorithms $hash takes, spelled only this way (measured).
ALGORITHMS = {
    "MD5": "md5",
    "SHA-1": "sha1",
    "SHA-256": "sha256",
    "SHA-384": "sha384",
    "SHA-512": "sha512",
}


def digest(*args: object) -> str | None:
    """$hash: the hex digest of the UTF-8 text. Undefined text or no algorithm
    gives undefined; no argument, text that is not a string, and an undefined
    or unknown algorithm fail (measured)."""
    at_most("hash", args, 2)
    if not args:
        raise mismatch("hash", 1)
    text = args[0]
    if text is None:
        return None
    if not isinstance(text, str):
        raise mismatch("hash", 1)
    if len(args) == 1:
        return None
    algorithm = args[1]
    name = ALGORITHMS.get(algorithm) if isinstance(algorithm, str) else None
    if name is None:
        shown = "null" if algorithm is None else algorithm
        raise jsonata.JException(
            f"D3137: Hash algorithm '{shown}' must be one of"
            " SHA-1, SHA-384, SHA-256, SHA-512, MD5"
        )
    return hashlib.new(name, text.encode()).hexdigest()


def partition(*args: object) -> list | None:
    """$partition: batches of the size, a fraction cut to a whole number. No
    items, undefined items or a size of 0 give undefined, and no size or an
    undefined one makes the items one batch, even when there are none. Items
    that are not an array, a size that is not a number, and a size below 0
    fail (measured)."""
    at_most("partition", args, 2)
    items = args[0] if args else None
    if items is None:
        return None
    if not isinstance(items, list):
        raise jsonata.JException(
            'T0412: Argument 1 of function "partition" must be an array of undefined'
        )
    size = args[1] if len(args) > 1 else None
    if size is None:
        return [items]
    if not is_number(size):
        raise mismatch("partition", 2)
    if size < 0:
        raise jsonata.JException("D3137: Second argument must be zero or greater")
    whole = int(size)
    if whole == 0:
        return None
    batches = [items[i : i + whole] for i in range(0, len(items), whole)]
    return batches or None


def range_numbers(*args: object) -> list[int] | int | None:
    """$range: from first by step through last, included when reached, each
    cut to a whole number. Fewer than three arguments, an undefined one or a
    step of 0 give undefined, and one that is not a number fails. The numbers
    are a sequence, as a path gives: none is undefined and one is that number
    (measured)."""
    at_most("range", args, 3)
    if len(args) < 3 or any(value is None for value in args):
        return None
    bounds: list[int] = []
    for position, value in enumerate(args, 1):
        if not is_number(value):
            raise mismatch("range", position)
        bounds.append(int(value))
    first, last, step = bounds
    if step == 0:
        return None
    result = []
    value = first
    while (value <= last) if step > 0 else (value >= last):
        result.append(value)
        value += step
    if len(result) < 2:
        return result[0] if result else None
    return result


def nulls(data: object) -> object:
    if data is None:
        return Utils.NULL_VALUE
    if isinstance(data, dict):
        return {k: nulls(v) for k, v in data.items()}
    if isinstance(data, list):
        return [nulls(v) for v in data]
    return data


def value(template: object, variables: Mapping[str, object], states: object) -> object:
    if (code := expression(template)) is not None:
        return evaluate(code, variables, states)
    if isinstance(template, dict):
        return {k: value(v, variables, states) for k, v in template.items()}
    if isinstance(template, list):
        return [value(v, variables, states) for v in template]
    return template


def matches(errors: list[str], error: str) -> bool:
    """States.Runtime is caught by nothing. States.ALL matches every other
    error. States.TaskFailed matches all but States.Timeout and
    States.QueryEvaluationError, so States.DataLimitExceeded from a result
    over the quota is matched."""
    if error == "States.Runtime":
        return False
    if error in errors or "States.ALL" in errors:
        return True
    return "States.TaskFailed" in errors and error not in {
        "States.Timeout",
        "States.QueryEvaluationError",
    }


def execution_context(execution_input: object, start_time: str) -> dict[str, object]:
    """The Context Object of an execution, with placeholder values. RedriveTime
    exists only in a redriven execution."""
    return {
        "Execution": {
            "Id": "arn:aws:states:us-east-1:123456789012:execution:machine:execution",
            "Input": execution_input,
            "Name": "execution",
            "RoleArn": "arn:aws:iam::123456789012:role/machine",
            "StartTime": start_time,
            "RedriveCount": 0,
        },
        "StateMachine": {
            "Id": "arn:aws:states:us-east-1:123456789012:stateMachine:machine",
            "Name": "machine",
        },
    }


def entered(
    context: Mapping[str, object],
    name: str,
    state: Mapping[str, object],
    retries: int = 0,
) -> dict[str, object]:
    """The Context Object in a state. State.RetryCount exists only in the
    states that retry (measured in a Task and a Map), and Task.Token only in a
    .waitForTaskToken, .sync or .sync:2 Task (measured). As time does not
    pass, every state is entered when the execution starts."""
    execution = context["Execution"]
    assert isinstance(execution, dict)
    about: dict[str, object] = {"EnteredTime": execution["StartTime"], "Name": name}
    if state["Type"] in {"Task", "Parallel", "Map"}:
        about["RetryCount"] = retries
    entered = {**context, "State": about}
    resource = state.get("Resource")
    if isinstance(resource, str) and resource.endswith(TOKENED):
        entered["Task"] = {"Token": "token"}
    return entered


def scope(
    definition: Mapping[str, object],
    variables: dict[str, object],
    state_input: object,
    context: Mapping[str, object],
    record: Record,
) -> object:
    """The states of a machine or a Parallel branch. A branch gets a copy of
    the variables, so it reads the outside and assigns its own."""
    states = definition["States"]
    assert isinstance(states, dict)
    name = definition["StartAt"]
    assert isinstance(name, str)
    for _ in range(10_000):
        state = states[name]
        record.states.append(name)
        frame = {"input": state_input, "context": entered(context, name, state)}
        kind = state["Type"]
        if kind == "Succeed":
            return value(state.get("Output", state_input), variables, frame)
        if kind == "Fail":
            raise Failure(
                text("Error", value(state.get("Error", ""), variables, frame)),
                text("Cause", value(state["Cause"], variables, frame))
                if "Cause" in state
                else None,
            )
        if kind == "Choice":
            rule = next(
                (r for r in state["Choices"] if condition(r, variables, frame)),
                None,
            )
            if rule is None and "Default" not in state:
                # Not States.NoChoiceMatched, which is JSONPath mode's
                # (measured).
                raise Failure("States.Runtime", f"no rule of {name} matches")
            # A rule that matches assigns and outputs by its own fields, and
            # the Default by the state's; the other's do not apply (measured).
            taken = state if rule is None else rule
            assigned, state_input = settled(taken, variables, frame, state_input)
            variables.update(assigned)
            name = state["Default"] if rule is None else rule["Next"]
            continue
        if kind in {"Task", "Parallel", "Map"}:
            retries: list[int] = []
            try:
                assigned, output = retried(
                    state, name, variables, state_input, context, record, retries
                )
            except Failure as failure:
                catcher = next(
                    (
                        c
                        for c in state.get("Catch", [])
                        if matches(c["ErrorEquals"], failure.error)
                    ),
                    None,
                )
                if catcher is None:
                    raise
                error_output = {"Error": failure.error, "Cause": failure.cause}
                frame = {
                    "input": state_input,
                    "context": entered(context, name, state, sum(retries)),
                    "errorOutput": error_output,
                }
                assigned, state_input = settled(catcher, variables, frame, error_output)
                variables.update(assigned)
                name = catcher["Next"]
                continue
        else:
            if kind == "Wait":
                seconds, timestamp = waited(state, variables, frame)
                if record.waits is not None:
                    record.waits(Wait(name, seconds, timestamp))
            assigned, output = settled(state, variables, frame, state_input)
        variables.update(assigned)
        if state.get("End"):
            return output
        state_input = output
        name = state["Next"]
    raise AssertionError("the definition did not end within 10,000 states")


def condition(
    rule: Mapping[str, object], variables: Mapping[str, object], frame: object
) -> bool:
    test = value(rule["Condition"], variables, frame)
    if not isinstance(test, bool):
        raise Failure("States.QueryEvaluationError", f"{test!r} is not a boolean")
    return test


def text(field: str, given: object) -> str:
    """The Error or the Cause of a Fail, which fails with another error where
    an expression gives it anything but a string (TestState; measured)."""
    if not isinstance(given, str):
        raise Failure(
            "States.QueryEvaluationError",
            f"{field} is {json.dumps(given)}, not a string",
        )
    return given


def whole(field: str, given: object) -> int:
    """The whole number of 0 or more a field takes, which may be written as
    2.0; the state fails on anything else (measured)."""
    if not is_number(given) or not float(given).is_integer() or given < 0:
        raise Failure(
            "States.QueryEvaluationError",
            f"{field} is {json.dumps(given, default=str)}, not a whole number"
            " of 0 or more",
        )
    return int(given)


def limited(field: str, given: object) -> None:
    """The TimeoutSeconds or the HeartbeatSeconds of a Task, which fails on
    what is no such number of seconds, and on a timeout of 0, which has passed
    already (measured)."""
    seconds = whole(field, given)
    if seconds > MOST_SECONDS:
        raise Failure(
            "States.QueryEvaluationError",
            f"{field} is {seconds}, more than {MOST_SECONDS}",
        )
    if field == "TimeoutSeconds" and seconds == 0:
        raise Failure("States.Timeout")


def waited(
    state: Mapping[str, object], variables: Mapping[str, object], frame: object
) -> tuple[int | None, str | None]:
    """The Seconds or the Timestamp a Wait evaluates, the other None: it
    fails where Step Functions cannot read what it waits for (measured), and
    returns at once."""
    if "Seconds" in state:
        return whole("Seconds", value(state["Seconds"], variables, frame)), None
    timestamp = value(state["Timestamp"], variables, frame)
    if not isinstance(timestamp, str) or not offset_date_time(timestamp):
        raise Failure(
            "States.QueryEvaluationError",
            f"Timestamp is {json.dumps(timestamp)}, not an ISO-8601 date and"
            " time with an offset",
        )
    return None, timestamp


# An ISO-8601 extended offset date-time, as a Wait reads its Timestamp: T or
# t, seconds and up to nine digits of their fraction optional, and Z, z or an
# offset (measured).
OFFSET_DATE_TIME = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2})(?::(\d{2})(?:\.\d{1,9})?)?"
    r"(?:[Zz]|[+-]\d{2}:\d{2})"
)


def offset_date_time(text: str) -> bool:
    """Whether the text is such a date-time, on a day and at a time that
    exist."""
    found = OFFSET_DATE_TIME.fullmatch(text)
    if found is None:
        return False
    year, month, day, hour, minute, second = (int(v or 0) for v in found.groups())
    try:
        datetime(year, month, day, hour, minute, second, tzinfo=UTC)
    except ValueError:
        return False
    return True


def settled(
    fields: Mapping[str, object],
    variables: Mapping[str, object],
    frame: object,
    default: object,
) -> tuple[dict[str, object], object]:
    """The Assign and the Output of a state, a Choice rule or a catcher. Both
    read the variables from before it (measured), and without an Output the
    output is the default given."""
    assign = fields.get("Assign", {})
    assert isinstance(assign, dict)
    assigned = {k: value(v, variables, frame) for k, v in assign.items()}
    output = (
        value(fields["Output"], variables, frame) if "Output" in fields else default
    )
    return assigned, output


def retried(
    state: Mapping[str, object],
    name: str,
    variables: dict[str, object],
    state_input: object,
    context: Mapping[str, object],
    record: Record,
    retries: list[int],
) -> tuple[dict[str, object], object]:
    """A Task, Parallel or Map with its Retry, counting in retries the attempts
    of each retrier, which a Catch reads as State.RetryCount. A failure in
    Arguments, Assign or Output is retried too, and only the first retrier that
    matches counts it: once that one has no attempts left, the state fails even
    if a later one matches."""
    retriers = state.get("Retry", [])
    assert isinstance(retriers, list)
    retries[:] = [0] * len(retriers)
    while True:
        frame = {
            "input": state_input,
            "context": entered(context, name, state, sum(retries)),
        }
        try:
            return attempt(state, name, variables, frame, context, record)
        except Failure as failure:
            index = next(
                (
                    i
                    for i, retrier in enumerate(retriers)
                    if matches(retrier["ErrorEquals"], failure.error)
                ),
                None,
            )
            if index is None or retries[index] >= retriers[index].get("MaxAttempts", 3):
                raise
            retries[index] += 1


def attempt(
    state: Mapping[str, object],
    name: str,
    variables: dict[str, object],
    frame: dict[str, object],
    context: Mapping[str, object],
    record: Record,
) -> tuple[dict[str, object], object]:
    kind = state["Type"]
    if kind == "Task":
        arguments = value(state.get("Arguments"), variables, frame)
        for limit in ("TimeoutSeconds", "HeartbeatSeconds"):
            if limit in state:
                limited(limit, value(state[limit], variables, frame))
        result = record.call(name, state["Resource"], arguments)
    elif kind == "Parallel":
        branches = state["Branches"]
        assert isinstance(branches, list)
        # Arguments, when given, is the input of every branch (measured).
        branch_input = (
            value(state["Arguments"], variables, frame)
            if "Arguments" in state
            else frame["input"]
        )
        result = [
            scope(branch, dict(variables), branch_input, context, record)
            for branch in branches
        ]
    else:
        result = run_map(state, name, variables, frame, context, record)
    # Assign and Output both read the variables from before the state, and
    # their errors are the state's to retry and catch.
    return settled(state, variables, {**frame, "result": result}, result)


def run_map(
    state: Mapping[str, object],
    name: str,
    variables: dict[str, object],
    frame: Mapping[str, object],
    context: Mapping[str, object],
    record: Record,
) -> object:
    """A Map over Items, what its ItemReader reads, or without either, its
    input. Without a ProcessorConfig it is inline. Inline iterations read the
    variables around them; distributed ones are child executions whose input is
    their only data. The iterations run one after another, in the order of the
    items.

    An object of items passes each entry as {"Key": ..., "Value": ...}, whose
    fields Map.Item has too. A failed child execution takes its place in the
    result with its error and counts each of its items as failed; unless the
    thresholds tolerate them, the Map fails with
    States.ExceedToleratedFailureThreshold. With a ResultWriter, the result is
    where the results were written, or, where it has WriterConfig alone and
    writes nothing, the results as that formats them."""
    processor = state["ItemProcessor"]
    assert isinstance(processor, dict)
    config = processor.get("ProcessorConfig", {})
    assert isinstance(config, dict)
    distributed = config.get("Mode", "INLINE") == "DISTRIBUTED"
    if "ItemReader" in state:
        reader = value(state["ItemReader"], variables, frame)
        assert isinstance(reader, dict)
        items = record.call(name, reader["Resource"], reader.get("Arguments"))
    elif "Items" in state:
        items = value(state["Items"], variables, frame)
    else:
        items = frame["input"]
    source = "STATE_DATA" if distributed and "ItemReader" not in state else None
    entries = map_items(items, distributed, source)
    # Read before the items are selected, and with no failure too (TestState;
    # measured). The iterations run one at a time whatever MaxConcurrency says.
    whole("MaxConcurrency", value(state.get("MaxConcurrency", 0), variables, frame))
    count = whole(
        "ToleratedFailureCount",
        value(state.get("ToleratedFailureCount", 0), variables, frame),
    )
    percentage = share(
        "ToleratedFailurePercentage",
        value(state.get("ToleratedFailurePercentage", 0), variables, frame),
    )
    # What each item passes on: what the ItemSelector selects from it, which
    # Step Functions evaluates before an ItemBatcher batches the items
    # (TestState; measured), or without one the item itself.
    if "ItemSelector" in state:
        entered_context = frame["context"]
        assert isinstance(entered_context, dict)
        selected = [
            value(
                state["ItemSelector"],
                variables,
                {**frame, "context": {**entered_context, "Map": {"Item": entry}}},
            )
            for entry in entries
        ]
    else:
        selected = [unselected(entry) for entry in entries]
    # Each child's input, with the number of items it takes.
    if "ItemBatcher" in state:
        inputs = batches(selected, value(state["ItemBatcher"], variables, frame))
    else:
        inputs = [(child_input, 1) for child_input in selected]
    results = []
    failed = 0
    for child_input, taken in inputs:
        if distributed:
            execution = context["Execution"]
            assert isinstance(execution, dict)
            child_context = {
                **context,
                "Execution": {**execution, "Input": child_input},
            }
            try:
                results.append(scope(processor, {}, child_input, child_context, record))
            except Failure as failure:
                failed += taken
                results.append(
                    {"Status": "FAILED", "Error": failure.error, "Cause": failure.cause}
                )
        else:
            results.append(
                scope(processor, dict(variables), child_input, context, record)
            )
    if exceeds(failed, len(entries), count, percentage):
        raise Failure("States.ExceedToleratedFailureThreshold", EXCEEDED)
    if "ResultWriter" in state:
        writer = value(state["ResultWriter"], variables, frame)
        assert isinstance(writer, dict)
        if "Resource" not in writer:
            return formatted(results, writer["WriterConfig"]["Transformation"])
        return written(state.get("Label", "map"), writer)
    return results


def map_items(
    items: object, distributed: bool, source: str | None
) -> list[dict[str, object]]:
    """The Map.Item of each thing a Map runs over: its Index and Value, in an
    object of items its Key, and the Source, if one is given. Only a
    distributed Map takes an object (TestState; measured)."""
    entries: list[dict[str, object]]
    if isinstance(items, dict) and distributed:
        entries = [{"Key": k, "Value": v} for k, v in items.items()]
    elif isinstance(items, list):
        entries = [{"Value": v} for v in items]
    else:
        raise Failure(
            "States.QueryEvaluationError",
            f"the items are {json.dumps(items, default=str)}, not an array"
            + (" or an object" if distributed else ""),
        )
    origin = {} if source is None else {"Source": source}
    return [{"Index": i, **entry, **origin} for i, entry in enumerate(entries)]


def unselected(item: Mapping[str, object]) -> object:
    """What an item of a Map.Item passes on without an ItemSelector: itself, or
    in an object of items its Key and Value (measured)."""
    if "Key" in item:
        return {"Key": item["Key"], "Value": item["Value"]}
    return item["Value"]


def share(field: str, given: object) -> float:
    """The percentage a field takes, from 0 to 100, with a fraction or not;
    the state fails on anything else (TestState; measured)."""
    if not is_number(given) or not 0 <= given <= 100:
        raise Failure(
            "States.QueryEvaluationError",
            f"{field} is {json.dumps(given, default=str)}, not a number from 0 to 100",
        )
    return given


def batches(selected: list[object], batcher: object) -> list[tuple[object, int]]:
    """The input of each child of a Map with an ItemBatcher, with the number of
    items it takes: the items in order, as many as MaxItemsPerBatch in each
    but the last. Without it, or with 0, one batch takes them all (TestState;
    measured)."""
    assert isinstance(batcher, dict)
    size = whole("MaxItemsPerBatch", batcher.get("MaxItemsPerBatch", 0))
    shared = {k: v for k, v in batcher.items() if k == "BatchInput"}
    return [
        ({"Items": list(batch), **shared}, len(batch))
        for batch in itertools.batched(selected, size or len(selected) or 1)
    ]


def formatted(results: list[object], transformation: object) -> list[object]:
    """The results of a Map as a WriterConfig without a Resource gives them:
    as they are with COMPACT, and with FLATTEN the items of each list in its
    place (AWS documentation)."""
    if transformation == "COMPACT":
        return results
    return [
        item
        for result in results
        for item in (result if isinstance(result, list) else [result])
    ]


def written(label: object, writer: object) -> dict[str, object]:
    """The result of a Map whose ResultWriter has a Resource: where Step
    Functions would write the results."""
    assert isinstance(writer, dict)
    arguments = writer["Arguments"]
    return {
        "MapRunArn": f"{MAP_RUN}/{label}:run",
        "ResultWriterDetails": {
            "Bucket": arguments["Bucket"],
            "Key": f"{arguments['Prefix']}/run/manifest.json",
        },
    }


def exceeds(failed: int, total: int, count: int, percentage: float) -> bool:
    """Whether failed items fail a distributed Map: with no threshold set, any
    failure does, and otherwise exceeding one that is set does. A threshold of 0
    is not set, though the documentation does not say so. As many
    failures as the percentage allows do not exceed it (measured; TestState
    says that 3 of 5 exceed 60)."""
    if not failed:
        return False
    if not count and not percentage:
        return True
    return (
        bool(count)
        and failed > count
        or bool(percentage)
        and failed * 100 > Fraction(str(percentage)) * total
    )


__all__ = [
    "Call",
    "Execution",
    "Failure",
    "InvalidDefinition",
    "Tasks",
    "Unsupported",
    "Wait",
    "run",
]
