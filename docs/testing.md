# Testing

`sfnx.testing` runs a definition on your machine, with each Task answered by a function of your test. A test then checks where the workflow goes, which calls it makes with which arguments, and what it returns or fails with, without AWS credentials or a deployment. It runs definitions in JSONata mode: the ones sfnx compiles, and ones written by hand or by another tool that keep to the states and fields listed in [What runs](#what-runs).

What happens inside a Task is up to the function you give; a run checks the definition, not the services it calls. [Where a local run differs](#where-a-local-run-differs) lists what can come out otherwise in Step Functions.

## Setup

The runner evaluates JSONata with [jsonata-python](https://github.com/rayokota/jsonata-python), which comes with sfnx. Add sfnx where the tests run, with a test runner such as pytest:

```bash
uv add --dev sfnx pytest
```

## A test

This test starts where the [README](../README.md) leaves off: its example saved as `app.py` in the project's root. The workflow, the same as [examples/orders.py](../examples/orders.py), reserves every item of an order in DynamoDB and then charges for it through Lambda:

```python
from sfnx.compiler import compile_file
from sfnx.testing import Call, Failure, run

(ORDERS,) = compile_file("app.py").values()
ORDER = {"id": "o1", "items": [{"sku": "a", "quantity": 2}, {"sku": "b", "quantity": 1}]}
UPDATE = "arn:aws:states:::aws-sdk:dynamodb:updateItem"
INVOKE = "arn:aws:states:::lambda:invoke"


def stock(*out: str):
    """DynamoDB with the SKUs given out of stock, and a charge of 30."""

    def tasks(call: Call) -> object:
        assert isinstance(call.arguments, dict)
        if call.resource == UPDATE:
            if call.arguments["Key"]["sku"]["S"] in out:
                raise Failure("DynamoDb.ConditionalCheckFailedException", "declined")
            return {}
        assert call.resource == INVOKE
        return {"Payload": {"total": 30}}

    return tasks


def test_an_order_in_stock_is_charged():
    execution = run(ORDERS, ORDER, stock())
    assert execution.output == {"order": "o1", "receipt": {"total": 30}}
    assert [call.resource for call in execution.calls] == [UPDATE, UPDATE, INVOKE]


def test_an_item_out_of_stock_fails_the_order_before_charging():
    execution = run(ORDERS, ORDER, stock("b"))
    assert (execution.error, execution.cause) == ("OutOfStock", "b is out of stock")
    assert INVOKE not in [call.resource for call in execution.calls]
```

With the workflow at `app.py` in the project's root, save the test as `tests/test_orders.py` and run it from there:

```bash
uv run pytest
```

Compiling in the test keeps it in step with the source. A definition from elsewhere is a dict too: `json.loads(Path("machine.asl.json").read_text())`.

## The API

```python
run(definition, execution_input, tasks=None, *, functions=None, on_wait=None, start_time="2026-01-01T00:00:00.000Z") -> Execution
```

- **`definition`**: the definition as a dict. `${Name}` placeholders stay as written, and the tasks function sees them in `Resource` and `Arguments`.
- **`execution_input`**: the input of the execution, as `StartExecution` would take it once parsed.
- **`tasks`**: a function called with a `Call` for each Task, and for each Map that reads its items through an `ItemReader`. It returns the result of the Task (for the `ItemReader`, the items read), or raises `Failure(error, cause)` to fail it, which the definition's Retry and Catch then handle. A Task that times out is `Failure("States.Timeout")`, as a local run never times one out ([Where a local run differs](#where-a-local-run-differs)). Any other exception it raises ends the run and reaches the test as it is. A definition that calls something while `tasks` is `None` raises `ValueError`.
- **`functions`**: JSONata functions replaced by name, without the `$`, for results that change on every run: `functions={"uuid": lambda: "u1", "now": lambda picture=None: "2026-01-01T00:00:00.000Z"}`. The replacements hold for that run only.
- **`on_wait`**: a function called with a `Wait` for each Wait state, in branches and iterations too, once it has read what it waits for and before its `Assign` and `Output`. Nothing waits: the run goes on at once. A Wait that cannot read its `Seconds` or `Timestamp` fails without a call. Any exception the function raises ends the run and reaches the test as it is. With `functions`, it can move a clock on at each wait, as `wait(0)` too, so a test sees which reads of the time come after it.
- **`start_time`**: the time the execution starts, as Step Functions writes it, such as `"2026-03-31T15:30:00.000Z"`. It is the Context Object's `Execution.StartTime`, and the `State.EnteredTime` of every state, as time does not pass. It is taken as it is, unchecked: an expression that reads a value that is not such a time as a time may fail, with no promise of which error. It does not move `$now()` or `$millis()`, which read the clock of the machine running the test unless `functions` replaces them, so a test that reads both replaces them too, with times that agree.

A `Call` has `state` (the name of the state), `resource` (its `Resource` as written) and `arguments` (its `Arguments` evaluated, or `None` without any). A `Wait` has `state`, and `seconds` (a whole number) or `timestamp` (the text), as evaluated, the other `None`. Tell calls apart by `resource` and `arguments` rather than by `state`: sfnx derives state names from the source, so editing the source, or a minor release, can rename them ([compatibility.md](compatibility.md)).

An `Execution` has:

- **`output`**: what the execution returned. Reading it on a failed execution raises the `Failure`, so a test that expects an output shows the error it got instead.
- **`error`** and **`cause`**: the error of a failed execution, `None` on success.
- **`states`**: the names of the states entered, in order, including those in branches and iterations.
- **`calls`**: every `Call` made, in order, one per attempt when a Retry runs a Task again.

`Unsupported`, a `ValueError`, is raised before anything runs when a state is not in JSONata mode, or the definition has a state or a field the runner does not interpret. Its message names the state and the field. A state is in JSONata mode when it sets `QueryLanguage` to JSONata, or the definition does and the state does not set it; a definition that leaves `QueryLanguage` out is in JSONPath mode, so without it every state, those in branches and Maps included, needs its own. A state in JSONPath mode is rejected this way, apart from a Succeed with no field but `Comment` and a Fail whose `Error` and `Cause`, if any, are text that does not start with `{%`: those do the same in either mode, so they run.

`InvalidDefinition`, a `ValueError`, is raised before anything runs for a definition Step Functions rejects when it validates it: a `StartAt`, `Next`, `Default` or catcher `Next` that names no state in its branch, an expression that does not parse (`{% (1 %}`), a read of a field `$states` does not have there (`$states.result` is there in the `Assign` and `Output` of a Task, a Parallel and a Map, and `$states.errorOutput` in those of a catcher), a Parallel branch or a Map processor that assigns a variable assigned on the way into the state, an `ItemReader` without a `Resource`, and a `ResultWriter` that does not have `Resource` and `Arguments`, `WriterConfig`, or all three, or whose `Arguments`, written as an object, lack `Bucket` or `Prefix`. Across the whole definition, branches and Map processors included, it is raised for a state no state of its branch goes to other than its `StartAt` (states that only go to each other or to themselves are not reported, as Step Functions does not report them), for two states of one name or two Maps of one `Label`, and for a definition in which no state ends anything: an `End`, a Succeed or a Fail anywhere, in a branch too, is enough. It is raised too where a part that says how the states lead on is missing or of the wrong kind, such as a state without a `Type`, a Choice rule or a catcher without a `Next`, or a `Catch` that is not a list. Its message names the state and the field.

## What runs

Every state type, with the fields it has in JSONata mode:

- **`Assign` and `Output`** on every state that has them, on a Choice rule and on a catcher. Both read the variables from before the state, and a Choice rule that matches assigns and outputs by its own fields, the `Default` by the Choice's, as in Step Functions.
- **`Arguments`** on a Task and a Parallel, whose branches each get it as their input, and **`Retry` and `Catch`** on a Task, a Parallel and a Map.
- **On a Map, inline or distributed**: `Items`, `ItemReader`, `ItemSelector`, `ItemBatcher`, `ResultWriter`, `Label` and the tolerated failures. `Items` with an `ItemReader` raises `Unsupported`, and so does a `WriterConfig` without a `Resource` unless its `OutputType` is `JSON` and its `Transformation` is `COMPACT`, or `FLATTEN` on a Map without tolerated failures.
- **The rest**: `Choices` and `Default` on a Choice, `Seconds` and `Timestamp` on a Wait, `Error` and `Cause` on a Fail, and `Next` and `End`.

`MaxConcurrency`, `TimeoutSeconds` and `HeartbeatSeconds` are evaluated, and fail the state where Step Functions does not take what they give, but change nothing else. `Comment`, `Credentials`, and the timing fields of a retrier are read and have nothing to do in a local run. A field outside these raises `Unsupported`, the fields of JSONPath mode (`Parameters`, `ResultPath`, `InputPath`, ...) among them.

The Context Object has the fields it has in Step Functions, with `Execution.Input` the input given and placeholder values that do not change within a run and, but for `start_time`, are the same on every run (see [where a local run differs](#where-a-local-run-differs)):

| Field | Value |
|---|---|
| `Execution.Id` | `arn:aws:states:us-east-1:123456789012:execution:machine:execution` |
| `Execution.Name` | `execution` |
| `Execution.RoleArn` | `arn:aws:iam::123456789012:role/machine` |
| `Execution.StartTime`, `State.EnteredTime` | `start_time`, by default `2026-01-01T00:00:00.000Z` |
| `Execution.RedriveCount` | `0` |
| `StateMachine.Id` | `arn:aws:states:us-east-1:123456789012:stateMachine:machine` |
| `StateMachine.Name` | `machine` |
| `Task.Token` | `token`, in a `.waitForTaskToken`, `.sync` or `.sync:2` Task only |

## Where a local run differs

- **Time does not pass.** A Wait returns at once, a Retry does not wait between attempts, and `TimeoutSeconds` and `HeartbeatSeconds` never fire on their own, but for a `TimeoutSeconds` of 0, which has passed already; a tasks function raises `Failure("States.Timeout")` to take that path.
- **Some Context Object fields are not Step Functions'.** A child execution of a distributed Map reads the parent's `Execution.Id`, `Execution.Name` and `StateMachine.Id`, where in Step Functions it has its own, and `Execution.RedriveCount` is `0`, where an Express execution has none (measured). `Map.Item` has no `Source` when an `ItemReader` read the items.
- **One thing at a time.** The branches of a Parallel and the iterations of a Map run one after another, in order, whatever `MaxConcurrency` says, so `calls` has that order.
- **Items come from the tasks function.** An `ItemReader` is a call, and its `ReaderConfig` (such as `MaxItems`) is not applied to what the function returns. An `ItemBatcher` cuts batches by `MaxItemsPerBatch` only; `MaxInputBytesPerBatch` is not measured. A `ResultWriter` writes nothing, and with a `Resource` the Map's result is a placeholder `MapRunArn` with the key of the manifest Step Functions would write.
- **The JSONata is jsonata-python's.** The functions Step Functions adds (`$parse`, `$uuid`, `$hash`, `$partition`, ...) are there, and so are the behaviors [design.md](design.md#jsonata-in-step-functions) records as measured where jsonata-python differs, such as `$decodeUrlComponent` reading `+` as a space, a regular expression being read as RE2 reads it (one with `\p{L}` or `[[:alpha:]]`, which Step Functions takes, raises `Unsupported`), `$string` writing JSON text with the numbers and escapes Step Functions writes, `$formatNumber` rounding half to even for the pictures sfnx writes (other pictures round as jsonata-python does), and `$number` of a text that is not a number, and `$toMillis` of one that is not a timestamp or of null, failing with `States.QueryEvaluationError`, as does null given to a function of numbers such as `$abs`. Some measured differences remain: `$substring` counts a negative start in code points where Step Functions counts UTF-16 units; `$sort` may reorder items its function calls equal, which Step Functions keeps in order; `$parse` rejects single quotes, which Step Functions reads; `$random(seed)` gives the same number for the same seed, but not the number Step Functions gives; `$filter` that keeps one item that is an array gives it here as a one-item array, where Step Functions gives the array itself, so `$map` and `$reduce` there iterate its items unless a `[]` follows, as sfnx writes it; `$string` writes the least double as `5e-324` here and as `4.9e-324` in Step Functions; some built-in functions passed directly to `$map` give another result or fail otherwise than in Step Functions, which passes them the index and the array as further arguments where they take some: `$map(xs, $toMillis)` gives the times here and fails there, `$map([1.25, 2.5], $round)` gives `[1, 2]` here and `[1, 2.5]` there, and `$map(xs, $fromMillis)` gives the times here and fails there; with others, such as `$map(xs, $substring)`, a Python exception such as `TypeError` comes out of `run()` where Step Functions fails the state, so a test cannot check the definition's Catch for that failure here; a function written around the call, `$map(xs, function($v) { $toMillis($v) })`, gives the same in both. Others may remain.
- **Dividing by zero raises `ZeroDivisionError`.** jsonata-python divides as Python does, so a run stops with Python's exception where Step Functions gives `"Infinity"`, `"-Infinity"` or `"NaN"` for `/` and `//`, and fails `%` with `States.QueryEvaluationError`.
- **Error names, not messages.** An expression that fails gives `States.QueryEvaluationError`, as in Step Functions, but its cause is jsonata-python's text, not Step Functions'.
- **No quotas.** The size of payloads and the number of history events are not checked, so `States.DataLimitExceeded` never occurs on its own.

A test that passes locally shows the control flow of the definition against the answers you gave. To check what Step Functions itself computes, run the definition there; [verification.md](verification.md) describes how sfnx measures its own output that way.

## What is public

`run`, `Call`, `Execution`, `Wait`, `Failure`, `Unsupported`, `InvalidDefinition` and `Tasks` (the type of a tasks function) are the API, and `sfnx.testing.__all__` lists them; [compatibility.md](compatibility.md) says what a release can change of them. The module's other names are its own and change without notice.
