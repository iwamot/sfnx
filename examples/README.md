# Examples

Each example is one machine in one file, with the definition it compiles to next to it. `tests/test_examples_e2e.py` and `tests/test_samples_e2e.py` check that each definition is current and run each machine through [`sfnx.testing`](../docs/testing.md) with stand-in Tasks; how the AWS services behave when the Tasks run is not checked.

| Example | Pattern | What it shows |
|---|---|---|
| [orders.py](orders.py) → [orders.asl.json](orders.asl.json) | reserve every item of an order, then charge | `for`, `try` / `except`, `raise`, `retry=`, `@state_machine(timeout=)` |
| [poll.py](poll.py) → [poll.asl.json](poll.asl.json) | start a job and poll until it finishes | `while`, `wait()`, `context["Execution"]["Name"]`, names assigned outside the machine |
| [approval.py](approval.py) → [approval.asl.json](approval.asl.json) | wait for a person's decision | `pattern=".waitForTaskToken"`, `context["Task"]["Token"]`, `timeout=`, `except Timeout`, a `TypedDict` for the result |
| [fanout.py](fanout.py) → [fanout.asl.json](fanout.asl.json) | process every item a few at a time, then do two things at once | `inline_map` with `f(item, index)`, `parallel`, nested functions reading the machine's variables |
| [settle.py](settle.py) → [settle.asl.json](settle.asl.json) | total the charges of a day per currency | `jsonata()` for an expression written out, its result typed by an annotation, `if not` on a list |
| [hello_world.py](hello_world.py) → [hello_world.asl.json](hello_world.asl.json) | the Hello World template of the Step Functions console | `wait()`, `parallel` under `except QueryEvaluationError`, `context["State"]`, `error = "..."` for an error name with spaces |
| [coding_agent.py](coding_agent.py) → [coding_agent.asl.json](coding_agent.asl.json) | code a term by lookup or with an AgentCore harness, then write it back ([aws-samples/sample-stepfunctions-agentcore-coding-agent](https://github.com/aws-samples/sample-stepfunctions-agentcore-coding-agent)) | `invokeHarness`, a reply parsed in the statement of its call so the Catch takes it, a request dict passed with `**`, `except Exception as e` with `type(e).__name__`, retriers shared by several tasks |
| [import_rows.py](import_rows.py) → [import_rows.asl.json](import_rows.asl.json) | import every row of a CSV file in S3 as a child execution, tolerating a few failed rows; the machine is a Standard workflow, as a distributed map needs | `distributed_map(source=)`, a CSV `ItemReader`, Express children, `ResultWriter`, tolerated failures, `DescribeMapRun` |
| [nightly_etl.py](nightly_etl.py) → [nightly_etl.asl.json](nightly_etl.asl.json) | run a Glue job, count what it wrote with Athena, and post to Slack when the job fails for good | Glue and Athena `.sync`, an HTTP Task with an EventBridge connection, `retry=` and `except` around a `.sync` Task |

The buckets, functions, topics and other resources the examples name stand for those of the account a machine is deployed to.

To compile one:

```bash
uvx sfnx compile examples/poll.py
```
