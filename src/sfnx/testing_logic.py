"""How sfnx.testing goes through a definition: which state comes next, what an
expression reads there, whether a retrier or a catcher takes an error, what a
field takes, and how a result is put together.

What fails a state comes back as the Failure, which the run raises."""

import calendar
import itertools
import json
import re
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from jsonata.utils import Utils

from sfnx.testing_jsonata_logic import is_json, is_number, repr_of, text_of

EXCEEDED = "The specified tolerated failure threshold was exceeded"
MAP_RUN = "arn:aws:states:us-east-1:123456789012:mapRun:machine"
QUERY_ERROR = "States.QueryEvaluationError"
# The most seconds a Task's timeouts take (measured).
MOST_SECONDS = 99_999_999
# The ends of a Resource whose Task has a token in the Context Object; a
# request-response Task has none (measured).
TOKENED = (".waitForTaskToken", ".sync", ".sync:2")
# The states that retry, whose context has State.RetryCount (measured in a Task
# and a Map).
RETRYING = ("Task", "Parallel", "Map")


class Failure(Exception):
    """An error and its cause: what a tasks function raises to fail its Task,
    and what reading the output of a failed execution raises."""

    __module__ = "sfnx.testing"

    def __init__(self, error: str, cause: str | None = ""):
        """cause is None for a Fail that has none, which a catcher reads as
        null (measured)."""
        super().__init__(error if cause is None else f"{error}: {cause}")
        self.error = error
        self.cause = cause


@dataclass(frozen=True)
class Call:
    """A Task called, or the ItemReader of a Map read: the state, its Resource
    as written, and its Arguments evaluated."""

    __module__ = "sfnx.testing"

    state: str
    resource: str
    arguments: object


@dataclass(frozen=True)
class Wait:
    """A Wait that ended: the state, and the Seconds or the Timestamp it
    evaluated, the other None."""

    __module__ = "sfnx.testing"

    state: str
    seconds: int | None
    timestamp: str | None


@dataclass(frozen=True)
class Started:
    """What the Context Object of an execution depends on."""

    input: object
    time: str


@dataclass(frozen=True)
class Ended:
    """A machine or a branch that ended, with its output."""

    output: object


@dataclass(frozen=True)
class Moved:
    """The state that comes next, the variables assigned on the way, and its
    input."""

    name: str
    assigned: dict[str, object]
    output: object


@dataclass(frozen=True)
class GivenUp:
    """The failure of a state no retrier takes, after so many retries."""

    failure: Failure
    retries: int


class Source(Enum):
    """Where the items of a Map come from."""

    READER = "ItemReader"
    ITEMS = "Items"
    INPUT = "input"


def functions_given[F](functions: Mapping[str, F] | None) -> dict[str, F]:
    """The JSONata functions a run replaces, by name."""
    return {} if functions is None else dict(functions)


def execution_text(
    states: tuple[str, ...],
    calls: tuple[Call, ...],
    output: object,
    error: str | None,
    cause: str | None,
) -> str:
    """An execution as its repr writes it."""
    ending = (
        f"output={repr_of(output)}"
        if error is None
        else f"error={error!r}, cause={cause!r}"
    )
    return f"Execution(states={states!r}, calls={repr_of(calls)}, {ending})"


def error_of(failure: Failure | None) -> tuple[str | None, str | None]:
    """The error and the cause of an execution, None for one that did not
    fail."""
    return (None, None) if failure is None else (failure.error, failure.cause)


def unanswered(state: str, resource: str) -> ValueError:
    """What a call says in a run given no tasks."""
    return ValueError(f"{state} calls {resource}, and run() was given no tasks")


def query_failure(cause: str) -> Failure:
    """The failure of a field for what an expression in it gives."""
    return Failure(QUERY_ERROR, cause)


def shown(value: object) -> str:
    """A value as a cause writes it."""
    try:
        return json.dumps(value, default=str)
    except (TypeError, ValueError, RecursionError):
        return f"a {type(value).__name__}"


def result_of(code: str, result: object) -> object:
    """What an expression gives, or its Failure: nothing defined, or a
    function, anywhere in the result, fails the field (measured), as does what
    is nested deeper than Python goes."""
    if result is None:
        return query_failure(f"{code} is undefined")
    try:
        value = Utils.convert_nulls(result)
    except RecursionError as exc:
        return query_failure(f"{code}: {exc}")
    if not is_json(value):
        return query_failure(f"{code} returned an unsupported result type")
    return value


def matches(errors: Container[object], error: str) -> bool:
    """States.Runtime is caught by nothing. States.ALL matches every other
    error. States.TaskFailed matches all but States.Timeout and
    States.QueryEvaluationError, so States.DataLimitExceeded from a result
    over the quota is matched."""
    if error == "States.Runtime":
        return False
    if error in errors or "States.ALL" in errors:
        return True
    return "States.TaskFailed" in errors and error not in (
        "States.Timeout",
        QUERY_ERROR,
    )


def first_matching(
    entries: Sequence[Mapping[str, object]], error: str
) -> int | None | KeyError:
    """Which retrier or catcher takes an error: the first that matches it."""
    for index, entry in enumerate(entries):
        errors = entry.get("ErrorEquals")
        if not isinstance(errors, (list, str, dict)):
            return KeyError("ErrorEquals")
        if matches(errors, error):
            return index
    return None


def retrying(
    retriers: Sequence[Mapping[str, object]], retries: Mapping[int, int], error: str
) -> dict[int, int] | None | KeyError | TypeError:
    """The attempts made for each retrier with the one an error calls for, or None
    where the state fails. Only the first retrier that matches counts it: once
    that one has no attempts left, the state fails even if a later one
    matches."""
    index = first_matching(retriers, error)
    if not isinstance(index, int):
        return index
    most = retriers[index].get("MaxAttempts", 3)
    if not isinstance(most, (int, float)):
        return TypeError(f"MaxAttempts is {shown(most)}, not a number")
    made = retries.get(index, 0)
    return None if made >= most else {**retries, index: made + 1}


def caught_by(
    catchers: Sequence[Mapping[str, object]], error: str
) -> Mapping[str, object] | None | KeyError:
    """The catcher that takes an error, or None."""
    index = first_matching(catchers, error)
    return catchers[index] if isinstance(index, int) else index


def context_object(
    started: Started, name: str, state: Mapping[str, object], retries: int
) -> dict[str, object]:
    """The Context Object in a state, with placeholder values. RedriveTime
    exists only in a redriven execution, State.RetryCount only in the states
    that retry, and Task.Token only in a .waitForTaskToken, .sync or .sync:2
    Task (measured). As time does not pass, every state is entered when the
    execution starts."""
    counted = {"RetryCount": retries} if state.get("Type") in RETRYING else {}
    resource = state.get("Resource")
    tokened = isinstance(resource, str) and resource.endswith(TOKENED)
    return {
        "Execution": {
            "Id": "arn:aws:states:us-east-1:123456789012:execution:machine:execution",
            "Input": started.input,
            "Name": "execution",
            "RoleArn": "arn:aws:iam::123456789012:role/machine",
            "StartTime": started.time,
            "RedriveCount": 0,
        },
        "StateMachine": {
            "Id": "arn:aws:states:us-east-1:123456789012:stateMachine:machine",
            "Name": "machine",
        },
        "State": {"EnteredTime": started.time, "Name": name, **counted},
        **({"Task": {"Token": "token"}} if tokened else {}),
    }


def frame_of(
    started: Started,
    name: str,
    state: Mapping[str, object],
    state_input: object,
    retries: int = 0,
) -> dict[str, object]:
    """What $states is in a state."""
    context = context_object(started, name, state, retries)
    return {"input": state_input, "context": context}


def with_field(frame: Mapping[str, object], field: str, given: object) -> dict:
    """What $states is with one more field: the result of a state, or the
    error a catcher takes."""
    return {**frame, field: given}


def assigning(
    variables: Mapping[str, object], assigned: Mapping[str, object]
) -> dict[str, object]:
    """The variables after a state that assigns some."""
    return {**variables, **assigned}


def attempts_made(retries: Mapping[int, int]) -> int:
    """How many times a state was retried, given the attempts made for each
    retrier."""
    return sum(retries.values())


def error_output(failure: Failure) -> dict[str, object]:
    """The output of a state a catcher takes the failure of, unless the
    catcher has its own."""
    return {"Error": failure.error, "Cause": failure.cause}


def fail_texts(state: Mapping[str, object]) -> dict[str, object]:
    """The fields a Fail evaluates."""
    cause = {"Cause": state["Cause"]} if "Cause" in state else {}
    return {"Error": state.get("Error", ""), **cause}


def text(field: str, given: object) -> str | Failure:
    """The Error or the Cause of a Fail, which fails with another error where
    an expression gives it anything but a string (TestState; measured)."""
    if not isinstance(given, str):
        return query_failure(f"{field} is {shown(given)}, not a string")
    return given


def failed_with(texts: Mapping[str, str]) -> Failure:
    """What a Fail fails with, given its texts."""
    return Failure(texts.get("Error", ""), texts.get("Cause"))


def condition(given: object) -> bool | Failure:
    """What the Condition of a Choice rule says."""
    if not isinstance(given, bool):
        return query_failure(f"{repr_of(given)} is not a boolean")
    return given


def otherwise(name: str, state: Mapping[str, object]) -> Failure | None:
    """The failure of a Choice no rule of which matches, None where it has a
    Default. It is not States.NoChoiceMatched, which is JSONPath mode's
    (measured)."""
    if "Default" in state:
        return None
    return Failure("States.Runtime", f"no rule of {name} matches")


def after(
    state: Mapping[str, object], assigned: dict[str, object], output: object
) -> Ended | Moved | KeyError:
    """Where a state that is no Choice leads."""
    if state.get("End"):
        return Ended(output)
    following = state.get("Next")
    if not isinstance(following, str):
        return KeyError("Next")
    return Moved(following, assigned, output)


def picked(fields: Mapping[str, object], keys: Sequence[str]) -> dict[str, object]:
    """The fields of these names there are, in the order of the names."""
    return {key: fields[key] for key in keys if key in fields}


def settling(fields: Mapping[str, object]) -> dict[str, object] | TypeError:
    """The fields of a state, a Choice rule or a catcher that say what it
    assigns and gives, in the order they are evaluated."""
    if not isinstance(fields.get("Assign", {}), dict):
        return TypeError(f"Assign is {shown(fields.get('Assign'))}, not an object")
    return picked(fields, ["Assign", "Output"])


def assign_and_output(
    evaluated: Mapping[str, object], default: object
) -> tuple[dict[str, object], object]:
    """What a state, a Choice rule or a catcher assigns and gives, with its
    Assign and its Output evaluated. Without an Output it gives the default."""
    assigned = evaluated.get("Assign")
    return (
        assigned if isinstance(assigned, dict) else {},
        evaluated.get("Output", default),
    )


def branch_input(evaluated: Mapping[str, object], state_input: object) -> object:
    """The input of every branch of a Parallel: its Arguments, when given
    (measured)."""
    return evaluated.get("Arguments", state_input)


def whole(field: str, given: object) -> int | Failure:
    """The whole number of 0 or more a field takes, which may be written as
    2.0; the state fails on anything else (measured)."""
    if (
        is_number(given)
        and given >= 0
        and (isinstance(given, int) or given.is_integer())
    ):
        return int(given)
    return query_failure(f"{field} is {shown(given)}, not a whole number of 0 or more")


def share(field: str, given: object) -> float | Failure:
    """The percentage a field takes, from 0 to 100, with a fraction or not;
    the state fails on anything else (TestState; measured)."""
    if is_number(given) and 0 <= given <= 100:
        return given
    return query_failure(f"{field} is {shown(given)}, not a number from 0 to 100")


def limited(field: str, given: object) -> Failure | None:
    """The failure of a Task for its TimeoutSeconds or its HeartbeatSeconds:
    for what is no such number of seconds, and for a timeout of 0, which has
    passed already (measured)."""
    seconds = whole(field, given)
    if isinstance(seconds, Failure):
        return seconds
    if seconds > MOST_SECONDS:
        return query_failure(f"{field} is {shown(seconds)}, more than {MOST_SECONDS}")
    if field == "TimeoutSeconds" and seconds == 0:
        return Failure("States.Timeout")
    return None


def waits_for(state: Mapping[str, object]) -> str:
    """The field that says what a Wait waits for."""
    return "Seconds" if "Seconds" in state else "Timestamp"


def wait_of(name: str, field: str, given: object) -> Wait | Failure:
    """The Wait of a state, given what its field evaluates to: it fails where
    Step Functions cannot read what it waits for (measured)."""
    if field == "Seconds":
        seconds = whole("Seconds", given)
        return seconds if isinstance(seconds, Failure) else Wait(name, seconds, None)
    if not isinstance(given, str) or not offset_date_time(given):
        return query_failure(
            f"Timestamp is {shown(given)}, not an ISO-8601 date and time with an offset"
        )
    return Wait(name, None, given)


# An ISO-8601 extended offset date-time, as a Wait reads its Timestamp: T or
# t, seconds and up to nine digits of their fraction optional, and Z, z or an
# offset of 18 hours at most (measured).
OFFSET_DATE_TIME = re.compile(
    r"([0-9]{4})-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
    r"[Tt](?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9](?:\.[0-9]{1,9})?)?"
    r"(?:[Zz]|[+-](?:(?:0[0-9]|1[0-7]):[0-5][0-9]|18:00))"
)


def offset_date_time(text: str) -> bool:
    """Whether the text is such a date-time, on a day its month has."""
    found = OFFSET_DATE_TIME.fullmatch(text)
    if found is None:
        return False
    year, month, day = (int(part) for part in found.groups())
    return day <= calendar.monthrange(year, month)[1]


def is_distributed(state: Mapping[str, object]) -> bool:
    """Whether the iterations of a Map are child executions, whose input is
    their only data. Without a ProcessorConfig it is inline."""
    processor = state.get("ItemProcessor")
    config = processor.get("ProcessorConfig") if isinstance(processor, dict) else None
    return isinstance(config, dict) and config.get("Mode") == "DISTRIBUTED"


def source_of(state: Mapping[str, object]) -> Source:
    """Where the items of a Map come from: its ItemReader, its Items, or
    without either, its input."""
    if "ItemReader" in state:
        return Source.READER
    return Source.ITEMS if "Items" in state else Source.INPUT


def map_items(
    items: object, distributed: bool, source: Source
) -> list[dict[str, object]] | Failure:
    """The Map.Item of each thing a Map runs over: its Index and Value, in an
    object of items its Key, and its Source, which a distributed Map gives
    items no ItemReader read. Only a distributed Map takes an object
    (TestState; measured)."""
    entries: list[dict[str, object]]
    if isinstance(items, dict) and distributed:
        entries = [{"Key": k, "Value": v} for k, v in items.items()]
    elif isinstance(items, list):
        entries = [{"Value": v} for v in items]
    else:
        taken = "an array or an object" if distributed else "an array"
        return query_failure(f"the items are {shown(items)}, not {taken}")
    stated = distributed and source is not Source.READER
    origin = {"Source": "STATE_DATA"} if stated else {}
    return [{"Index": i, **entry, **origin} for i, entry in enumerate(entries)]


def map_limits(state: Mapping[str, object]) -> dict[str, object]:
    """The fields of a Map that take a number, 0 where there is none."""
    fields = ("MaxConcurrency", "ToleratedFailureCount", "ToleratedFailurePercentage")
    return {field: state.get(field, 0) for field in fields}


def map_limit(field: str, given: object) -> float | Failure:
    """The number a field of a Map takes."""
    if field == "ToleratedFailurePercentage":
        return share(field, given)
    return whole(field, given)


def item_frame(
    frame: Mapping[str, object], item: Mapping[str, object]
) -> dict[str, object]:
    """What $states is where an ItemSelector reads an item."""
    context = frame.get("context")
    around = context if isinstance(context, dict) else {}
    return {**frame, "context": {**around, "Map": {"Item": item}}}


def unselected(item: Mapping[str, object]) -> object:
    """What an item of a Map.Item passes on without an ItemSelector: itself, or
    in an object of items its Key and Value (measured)."""
    if "Key" in item:
        return {"Key": item["Key"], "Value": item.get("Value")}
    return item.get("Value")


def singles(selected: Sequence[object]) -> list[tuple[object, int]]:
    """The input of each child of a Map without an ItemBatcher, with the
    number of items it takes."""
    return [(item, 1) for item in selected]


def batches(
    selected: Sequence[object], batcher: object
) -> list[tuple[object, int]] | Failure:
    """The input of each child of a Map with an ItemBatcher, with the number of
    items it takes: the items in order, as many as MaxItemsPerBatch in each
    but the last. Without it, or with 0, one batch takes them all (TestState;
    measured)."""
    fields = batcher if isinstance(batcher, dict) else {}
    size = whole("MaxItemsPerBatch", fields.get("MaxItemsPerBatch", 0))
    if isinstance(size, Failure):
        return size
    shared = picked(fields, ["BatchInput"])
    # A batch takes no more than all of them, however large the size is.
    most = min(size or len(selected), len(selected)) or 1
    return [
        ({"Items": list(batch), **shared}, len(batch))
        for batch in itertools.batched(selected, most)
    ]


def failed_items(
    inputs: Sequence[tuple[object, int]], outcomes: Sequence[object]
) -> int:
    """How many items failed: each that a failed child execution takes."""
    pairs = zip(inputs, outcomes, strict=False)
    return sum(taken for (_, taken), end in pairs if isinstance(end, Failure))


def map_results(outcomes: Sequence[object]) -> list[object]:
    """The results of the children of a Map, in which a failed one takes its
    place with its error."""
    return [
        {"Status": "FAILED", **error_output(end)} if isinstance(end, Failure) else end
        for end in outcomes
    ]


def exceeds(failed: int, total: int, count: float, percentage: float) -> bool:
    """Whether failed items fail a distributed Map: with no threshold set, any
    failure does, and otherwise exceeding one that is set does. A threshold of 0
    is not set, though the documentation does not say so. As many
    failures as the percentage allows do not exceed it (measured; TestState
    says that 3 of 5 exceed 60)."""
    if not failed:
        return False
    if not count and not percentage:
        return True
    return (bool(count) and failed > count) or over_share(failed, total, percentage)


def over_share(failed: int, total: int, percentage: float) -> bool:
    """Whether more items failed than a percentage allows, if one is set."""
    try:
        allowed = Fraction(str(percentage))
    except ValueError:
        return False
    return bool(allowed) and failed * 100 > allowed * total


def exceeded(failed: int, total: int, limits: Mapping[str, float]) -> Failure | None:
    """The failure of a Map whose thresholds do not tolerate the items that
    failed."""
    count = limits.get("ToleratedFailureCount", 0)
    percentage = limits.get("ToleratedFailurePercentage", 0)
    if not exceeds(failed, total, count, percentage):
        return None
    return Failure("States.ExceedToleratedFailureThreshold", EXCEEDED)


def writer_result(
    state: Mapping[str, object], results: list[object], writer: object
) -> object:
    """The result of a Map with a ResultWriter: where the results were written,
    or, where it has WriterConfig alone and writes nothing, the results as that
    formats them."""
    fields = writer if isinstance(writer, dict) else {}
    if "Resource" in fields:
        return written(state.get("Label", "map"), fields.get("Arguments"))
    config = fields.get("WriterConfig")
    how = config.get("Transformation") if isinstance(config, dict) else None
    return formatted(results, how)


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


def written(label: object, arguments: object) -> dict[str, object] | KeyError:
    """The result of a Map whose ResultWriter has a Resource: where Step
    Functions would write the results."""
    named = arguments if isinstance(arguments, dict) else {}
    for key in ("Bucket", "Prefix"):
        if key not in named:
            return KeyError(key)
    return {
        "MapRunArn": f"{MAP_RUN}/{text_of(label)}:run",
        "ResultWriterDetails": {
            "Bucket": named["Bucket"],
            "Key": f"{text_of(named['Prefix'])}/run/manifest.json",
        },
    }
