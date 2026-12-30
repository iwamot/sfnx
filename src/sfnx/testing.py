"""Run a definition in JSONata mode locally, with each Task answered by a
function of the test's, so a test can follow where a workflow goes and what it
returns without AWS. The JSONata is evaluated with jsonata-python, with the
functions Step Functions adds and the behaviors docs/design.md records as
measured; docs/testing.md lists where a local run can still differ."""

import contextlib
import time
import uuid
from collections.abc import Callable, Generator, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime

import jsonata
from jsonata.functions import Functions

from sfnx import regex
from sfnx.regex_logic import Unread
from sfnx.syntax_logic import readable
from sfnx.testing_checks_logic import (
    InvalidDefinition,
    Reading,
    Unsupported,
    expression,
    misshapen,
    not_there,
    objects,
    rejected,
    unparsed,
    unread,
    unsupported,
)
from sfnx.testing_jsonata_logic import (
    CASTS,
    NO_NULL,
    NULL_AS_ITEM,
    FunctionText,
    MomentPicture,
    NumberPicture,
    at_most,
    base64_text,
    bindings,
    called_with,
    cast_argument,
    comparing,
    digest,
    leaves_first_out,
    listed,
    milliseconds,
    moment_of,
    moment_text,
    null_refused,
    number_formatted,
    numbers_between,
    order_of,
    parsed,
    partitioned,
    seed_of,
    seeded_number,
    string_of,
    uncast,
    url_component,
    with_context,
    with_nulls_read,
)
from sfnx.testing_logic import (
    Call,
    Ended,
    Failure,
    GivenUp,
    Moved,
    Source,
    Started,
    Wait,
    after,
    assign_and_output,
    assigning,
    attempts_made,
    batches,
    branch_input,
    caught_by,
    condition,
    error_of,
    error_output,
    exceeded,
    execution_text,
    fail_texts,
    failed_items,
    failed_with,
    frame_of,
    functions_given,
    is_distributed,
    item_frame,
    limited,
    map_items,
    map_limit,
    map_limits,
    map_results,
    otherwise,
    picked,
    query_failure,
    result_of,
    retrying,
    settling,
    singles,
    source_of,
    text,
    unanswered,
    unselected,
    wait_of,
    waits_for,
    with_field,
    writer_result,
)

Tasks = Callable[[Call], object]
Waits = Callable[[Wait], None]


def given[T](found: T | Exception) -> T:
    """What a judgement found, or the problem it gives in its place, raised."""
    if isinstance(found, Exception):
        raise found
    return found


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
        self.error, self.cause = error_of(failure)
        self._output = output

    @property
    def output(self) -> object:
        """The output of the execution, or the Failure it failed with raised,
        so that a test expecting an output shows the error it got instead."""
        if self.error is not None:
            raise Failure(self.error, self.cause)
        return self._output

    def __repr__(self) -> str:
        return execution_text(
            self.states, self.calls, self._output, self.error, self.cause
        )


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
            raise unanswered(state, resource)
        return self.tasks(made)

    def wait(self, ended: Wait) -> None:
        if self.waits is not None:
            self.waits(ended)

    def execution(
        self, output: object = None, failure: Failure | None = None
    ) -> Execution:
        return Execution(tuple(self.states), tuple(self.calls), output, failure)


REPLACED: ContextVar[dict[str, Callable[..., object]]] = ContextVar("replaced")


@contextlib.contextmanager
def replacing(functions: dict[str, Callable[..., object]]) -> Generator[None]:
    """The JSONata functions given in the place of those of their names, for
    what is evaluated inside."""
    token = REPLACED.set(functions)
    try:
        yield
    finally:
        REPLACED.reset(token)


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
    started = Started(execution_input, start_time)
    with replacing(functions_given(functions)):
        try:
            output = scope(definition, {}, execution_input, started, record)
        except Failure as failure:
            return record.execution(failure=failure)
    return record.execution(output)


def check(definition: Mapping[str, object]) -> None:
    """Raise Unsupported for a definition with a state that is not in JSONata
    mode, or with a state or a field run() does not interpret, and
    InvalidDefinition for one Step Functions rejects."""
    for problem in unsupported(definition):
        raise problem
    for problem in misshapen("the definition", definition):
        raise problem
    for found in rejected(definition):
        if not isinstance(found, Reading):
            raise found
        check_reading(found)


def check_reading(reading: Reading) -> None:
    """An expression parses, and reads the fields of $states there are."""
    try:
        tree = jsonata.Jsonata(readable(reading.code), regex.engine).ast
    except Unread as exc:
        raise unread(reading, exc) from exc
    except (jsonata.JException, IndexError) as exc:
        raise unparsed(reading, exc) from exc
    given(not_there(reading, tree))


def evaluate(code: str, variables: Mapping[str, object], states: object) -> object:
    """jsonata-python reads a Python None as undefined, so JSON null goes in as
    its null value, and an undefined result fails as it does in Step Functions."""
    expression = jsonata.Jsonata(readable(code), regex.engine)
    expression.set_output_convert_nulls(False)
    # Step Functions has no $eval, so its name is as any that is not defined.
    expression.assign("eval", None)
    for name, function in ADDED.items():
        expression.register_lambda(name, function)
    for name, function in DIFFERING.items():
        expression.register_function(name, Replaced(name, function))
    for name in [*NO_NULL, *NULL_AS_ITEM]:
        expression.register_function(name, NullRead(name))
    for name in CASTS:
        expression.register_function(name, Cast(name))
    for name, function in REPLACED.get({}).items():
        expression.register_lambda(name, function)
    try:
        result = expression.evaluate(None, given(bindings(variables, states)))
    except (jsonata.JException, RecursionError) as exc:
        raise query_failure(str(exc)) from exc
    return given(result_of(code, result))


def built_in(name: str) -> jsonata.Jsonata.JFunction:
    """The built-in function of a name in jsonata-python."""
    frame = jsonata.Jsonata.static_frame
    assert frame is not None
    found = frame.lookup(name)
    assert isinstance(found, jsonata.Jsonata.JFunction)
    return found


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
        self.built_in = built_in(name)
        signature = self.built_in.signature
        assert signature is not None and signature._regex is not None
        self.pattern = signature._regex
        self.symbol = signature.get_symbol
        self.implementation = function
        self.signature = signature
        self.function_name = self.built_in.function_name

    def validate(self, args: object, context: object) -> object:
        return args

    def get_number_of_args(self) -> int | None:
        return self.built_in.get_number_of_args()

    def call(self, input: object, args: object) -> object:
        written = listed(args)
        symbols = "".join(map(self.symbol, written))
        left_out = leaves_first_out(self.pattern, symbols)
        return self.implementation(*with_context(left_out, written, input))


class NullRead(jsonata.Jsonata.JFunction):
    """The built-in function of a name, with its signature, reading null as
    Step Functions does, as NO_NULL and NULL_AS_ITEM say, and sorting as
    called_with and order_of say."""

    def __init__(self, name: str) -> None:
        super().__init__(None, None)
        self.built_in = built_in(name)
        self.signature = self.built_in.signature
        self.function_name = self.built_in.function_name
        self.name = name

    def validate(self, args: object, context: object) -> object:
        # Before the signature is checked, which takes null for undefined where
        # it asks for an array.
        assert self.signature is not None and isinstance(args, list)
        return self.signature.validate(given(with_nulls_read(self.name, args)), context)

    def call(self, input: object, args: object) -> object:
        # The context the signature put in the place of an argument, or null
        # where a function such as $map calls this one.
        written = given(called_with(self.name, args))
        compare = comparing(self.name, written)
        if compare is None:
            return self.built_in.call(input, written)
        items, _, *others = written
        return self.built_in.call(input, [items, in_order(compare), *others])

    def get_number_of_args(self) -> int | None:
        return self.built_in.get_number_of_args()


def in_order(comparator: object) -> Callable[[object, object], int]:
    """The function of $sort as jsonata-python takes one."""
    compare = Functions.Comparator(comparator).compare
    return lambda later, earlier: order_of(compare(earlier, later))


class Cast(jsonata.Jsonata.JFunction):
    """The built-in function of a name, with its signature, failing as Step
    Functions does where jsonata-python raises a Python exception, as CASTS
    says: $number of a text that is not a number, and $toMillis of one that
    is not a timestamp or of null."""

    def __init__(self, name: str) -> None:
        super().__init__(None, None)
        self.built_in = built_in(name)
        self.signature = self.built_in.signature
        self.function_name = self.built_in.function_name
        self.name = name
        self.message, self.null_fails = CASTS[name]

    def call(self, input: object, args: Sequence[object] | None) -> object:
        given(null_refused(self.name, self.null_fails, args, input))
        try:
            return self.built_in.call(input, args)
        except ValueError as exc:
            raise uncast(self.message, cast_argument(args, input)) from exc

    def get_number_of_args(self) -> int | None:
        return self.built_in.get_number_of_args()


def parse(*args: object) -> object:
    """$parse, as parsed says."""
    return given(parsed(args))


def new_uuid(*args: object) -> str:
    """$uuid, which takes no argument (measured)."""
    given(at_most("uuid", args, 0))
    return str(uuid.uuid4())


def random_number(*args: object) -> float:
    """$random, from 0 up to 1, and with a seed as seeded_number says."""
    seed = given(seed_of(args))
    return Functions.random() if seed is None else given(seeded_number(seed))


def decode_url_component(*args: object) -> str | None:
    """$decodeUrlComponent, as url_component says."""
    return given(url_component(args))


def base64_decode(*args: object) -> str | None:
    """$base64decode, as base64_text says."""
    return given(base64_text(args))


def format_number(*args: object) -> str | None:
    """$formatNumber, as number_formatted says."""
    found = given(number_formatted(args))
    if isinstance(found, NumberPicture):
        return Functions.format_number(found.number, found.picture, found.options)
    return found


def string(*args: object) -> str | None:
    """$string, as string_of says."""
    found = given(string_of(args))
    if isinstance(found, FunctionText):
        return Functions.string(found.value, found.prettify)
    return found


def millis(*args: object) -> int:
    """$millis, which takes no argument."""
    given(at_most("millis", args, 0))
    return milliseconds(time.time_ns())


def now(*args: object) -> str | None:
    """$now(), of the time it is."""
    return moment_written(given(moment_text(datetime.now(UTC), args)))


def from_millis(*args: object) -> str | None:
    """$fromMillis, as moment_of says."""
    return moment_written(given(moment_of(args)))


def moment_written(found: str | MomentPicture | None) -> str | None:
    """A time as a text, which jsonata-python writes where it has a picture."""
    if isinstance(found, MomentPicture):
        return Functions.datetime_from_millis(
            found.millis, found.picture, found.timezone
        )
    return found


def hash_text(*args: object) -> str | None:
    """$hash, as digest says."""
    return given(digest(args))


def partition(*args: object) -> list | None:
    """$partition, as partitioned says."""
    return given(partitioned(args))


def range_numbers(*args: object) -> list[int] | int | None:
    """$range, as numbers_between says."""
    return given(numbers_between(args))


# The functions Step Functions adds to JSONata.
ADDED: dict[str, Callable[..., object]] = {
    "parse": parse,
    "uuid": new_uuid,
    "random": random_number,
    "range": range_numbers,
    "now": now,
    "millis": millis,
    "hash": hash_text,
    "partition": partition,
}
# The built-in functions whose Step Functions behavior differs from
# jsonata-python's, as Step Functions evaluates them.
DIFFERING: dict[str, Callable[..., object]] = {
    "fromMillis": from_millis,
    "decodeUrlComponent": decode_url_component,
    "base64decode": base64_decode,
    "formatNumber": format_number,
    "string": string,
}


def value(template: object, variables: Mapping[str, object], states: object) -> object:
    """A field with each expression in it evaluated."""
    if (code := expression(template)) is not None:
        return evaluate(code, variables, states)
    if isinstance(template, dict):
        return {k: value(v, variables, states) for k, v in template.items()}
    if isinstance(template, list):
        return [value(v, variables, states) for v in template]
    return template


def settled(
    fields: Mapping[str, object],
    variables: Mapping[str, object],
    frame: object,
    default: object,
) -> tuple[dict[str, object], object]:
    """The Assign and the Output of a state, a Choice rule or a catcher. Both
    read the variables from before it (measured), and without an Output the
    output is the default given."""
    evaluated = value(given(settling(fields)), variables, frame)
    assert isinstance(evaluated, dict)
    return assign_and_output(evaluated, default)


def scope(
    definition: Mapping[str, object],
    variables: Mapping[str, object],
    state_input: object,
    started: Started,
    record: Record,
) -> object:
    """The states of a machine or a Parallel branch. What a branch assigns is
    its own, so it reads the variables outside and changes none of them."""
    states, name = definition["States"], definition["StartAt"]
    assert isinstance(states, dict) and isinstance(name, str)
    for _ in range(10_000):
        record.states.append(name)
        step = run_state(states[name], name, variables, state_input, started, record)
        if isinstance(step, Ended):
            return step.output
        name, state_input = step.name, step.output
        variables = assigning(variables, step.assigned)
    raise AssertionError("the definition did not end within 10,000 states")


def run_state(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    state_input: object,
    started: Started,
    record: Record,
) -> Ended | Moved:
    """One state, and where it leads."""
    frame = frame_of(started, name, state, state_input)
    match state["Type"]:
        case "Succeed":
            _, output = settled(state, variables, frame, state_input)
            return Ended(output)
        case "Fail":
            raise failed_with(
                {
                    field: given(text(field, value(template, variables, frame)))
                    for field, template in fail_texts(state).items()
                }
            )
        case "Choice":
            return choose(state, name, variables, state_input, frame)
        case "Task" | "Parallel" | "Map":
            return act(state, name, variables, state_input, started, record)
        case "Wait":
            awaited = waits_for(state)
            until = value(state[awaited], variables, frame)
            record.wait(given(wait_of(name, awaited, until)))
    assigned, output = settled(state, variables, frame, state_input)
    return given(after(state, assigned, output))


def choose(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    state_input: object,
    frame: object,
) -> Moved:
    """A Choice. A rule that matches assigns and outputs by its own fields, and
    the Default by the state's; the other's do not apply (measured)."""
    rules = state["Choices"]
    assert isinstance(rules, list)
    for rule in rules:
        if given(condition(value(rule["Condition"], variables, frame))):
            return Moved(rule["Next"], *settled(rule, variables, frame, state_input))
    given(otherwise(name, state))
    target = state["Default"]
    assert isinstance(target, str)
    return Moved(target, *settled(state, variables, frame, state_input))


def act(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    state_input: object,
    started: Started,
    record: Record,
) -> Ended | Moved:
    """A Task, a Parallel or a Map, with its Retry and its Catch."""
    done = retried(state, name, variables, state_input, started, record)
    if not isinstance(done, GivenUp):
        assigned, output = done
        return given(after(state, assigned, output))
    catchers = objects(state.get("Catch"))
    catcher = given(caught_by(catchers, done.failure.error))
    if catcher is None:
        raise done.failure
    error = error_output(done.failure)
    frame = frame_of(started, name, state, state_input, done.retries)
    target = catcher["Next"]
    assert isinstance(target, str)
    return Moved(
        target,
        *settled(catcher, variables, with_field(frame, "errorOutput", error), error),
    )


def retried(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    state_input: object,
    started: Started,
    record: Record,
) -> tuple[dict[str, object], object] | GivenUp:
    """A Task, Parallel or Map with its Retry, counting the attempts of each
    retrier, which a Catch reads as State.RetryCount. A failure in Arguments,
    Assign or Output is retried too."""
    retriers = objects(state.get("Retry"))
    retries: dict[int, int] = {}
    while True:
        made = attempts_made(retries)
        frame = frame_of(started, name, state, state_input, made)
        try:
            return attempt(state, name, variables, frame, started, record)
        except Failure as failure:
            again = given(retrying(retriers, retries, failure.error))
            if again is None:
                return GivenUp(failure, made)
            retries = again


def attempt(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    frame: dict[str, object],
    started: Started,
    record: Record,
) -> tuple[dict[str, object], object]:
    """A Task, Parallel or Map once. Assign and Output both read the variables
    from before the state, and their errors are the state's to retry and
    catch."""
    match state["Type"]:
        case "Task":
            result = run_task(state, name, variables, frame, record)
        case "Parallel":
            result = run_parallel(state, variables, frame, started, record)
        case _:
            result = run_map(state, name, variables, frame, started, record)
    return settled(state, variables, with_field(frame, "result", result), result)


def run_task(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    frame: Mapping[str, object],
    record: Record,
) -> object:
    """The call of a Task, once its timeouts are read."""
    arguments = value(state.get("Arguments"), variables, frame)
    timeouts = picked(state, ["TimeoutSeconds", "HeartbeatSeconds"])
    for limit, template in timeouts.items():
        given(limited(limit, value(template, variables, frame)))
    return record.call(name, state["Resource"], arguments)


def run_parallel(
    state: Mapping[str, object],
    variables: Mapping[str, object],
    frame: Mapping[str, object],
    started: Started,
    record: Record,
) -> list[object]:
    """The branches of a Parallel, one after another."""
    branches = state["Branches"]
    assert isinstance(branches, list)
    evaluated = value(picked(state, ["Arguments"]), variables, frame)
    assert isinstance(evaluated, dict)
    taken = branch_input(evaluated, frame["input"])
    return [scope(branch, variables, taken, started, record) for branch in branches]


def run_map(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    frame: Mapping[str, object],
    started: Started,
    record: Record,
) -> object:
    """A Map. The iterations run one after another, in the order of the items,
    whatever MaxConcurrency says. A failed child execution takes its place in
    the result with its error and counts each of its items as failed; unless
    the thresholds tolerate them, the Map fails with
    States.ExceedToleratedFailureThreshold."""
    items = read_items(state, name, variables, frame, record)
    entries = given(map_items(items, is_distributed(state), source_of(state)))
    # Read before the items are selected, and with no failure too (TestState;
    # measured).
    limits = {
        limit: given(map_limit(limit, value(template, variables, frame)))
        for limit, template in map_limits(state).items()
    }
    selected = select_items(state, entries, variables, frame)
    inputs = batch_items(state, selected, variables, frame)
    outcomes = [
        run_child(state, child_input, variables, started, record)
        for child_input, _ in inputs
    ]
    given(exceeded(failed_items(inputs, outcomes), len(entries), limits))
    results = map_results(outcomes)
    if "ResultWriter" not in state:
        return results
    writer = value(state["ResultWriter"], variables, frame)
    return given(writer_result(state, results, writer))


def read_items(
    state: Mapping[str, object],
    name: str,
    variables: Mapping[str, object],
    frame: Mapping[str, object],
    record: Record,
) -> object:
    """What a Map runs over."""
    match source_of(state):
        case Source.READER:
            reader = value(state["ItemReader"], variables, frame)
            assert isinstance(reader, dict)
            return record.call(name, reader["Resource"], reader.get("Arguments"))
        case Source.ITEMS:
            return value(state["Items"], variables, frame)
        case Source.INPUT:
            return frame["input"]


def select_items(
    state: Mapping[str, object],
    entries: list[dict[str, object]],
    variables: Mapping[str, object],
    frame: Mapping[str, object],
) -> list[object]:
    """What each item passes on: what the ItemSelector selects from it, which
    Step Functions evaluates before an ItemBatcher batches the items
    (TestState; measured), or without one the item itself."""
    if "ItemSelector" not in state:
        return [unselected(entry) for entry in entries]
    selector = state["ItemSelector"]
    return [value(selector, variables, item_frame(frame, e)) for e in entries]


def batch_items(
    state: Mapping[str, object],
    selected: list[object],
    variables: Mapping[str, object],
    frame: Mapping[str, object],
) -> list[tuple[object, int]]:
    """The input of each child of a Map, with the number of items it takes."""
    if "ItemBatcher" not in state:
        return singles(selected)
    return given(batches(selected, value(state["ItemBatcher"], variables, frame)))


def run_child(
    state: Mapping[str, object],
    child_input: object,
    variables: Mapping[str, object],
    started: Started,
    record: Record,
) -> object:
    """What an iteration of a Map gives. An inline one reads the variables
    around it, and its failure is the Map's; a distributed one is a child
    execution whose input is its only data, and its failure is what it
    gives."""
    processor = state["ItemProcessor"]
    assert isinstance(processor, dict)
    if not is_distributed(state):
        return scope(processor, variables, child_input, started, record)
    child = Started(child_input, started.time)
    try:
        return scope(processor, {}, child_input, child, record)
    except Failure as failure:
        return failure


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
