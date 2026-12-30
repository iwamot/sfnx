"""examples/coding_agent.py against the workflow it is written from: the
agentic coding workflow of aws-samples/sample-stepfunctions-agentcore-coding-agent
(state-machine/coding-workflow.asl.yaml at ab76ef3, MIT-0), kept as JSON in
tests/samples/. Run with the same stand-in Tasks, the two make the same calls
with the same arguments and end the same way."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from sfnx import testing
from sfnx.compiler import compile_file

ROOT = Path(__file__).parent.parent
SAMPLE = json.loads((ROOT / "tests/samples/coding_workflow.asl.json").read_text())
TERM = {
    "record_id": "r1",
    "verbatim": "migrane",
    "encoding_dictionary": "MedDRA",
    "encoding_dictionary_version": "v27.0",
    "source_study": "ONCO-2024-01",
}
MIGRAINE = {"dict_term": "Migraine", "dict_term_code": "10027599"}
MISS = {"blocked": False, "matched": False}
HIT = {"blocked": False, "matched": True, "candidate": MIGRAINE}
BROKEN = testing.Failure("ValidationError", "no code")


def reply(text: str) -> dict[str, object]:
    """What the harness answers with."""
    return {"Output": {"Message": {"Content": [{"Text": text}]}}}


def scored(score: float) -> dict[str, object]:
    """A candidate of the agent."""
    answer = {**MIGRAINE, "score": score, "rationale": "a misspelling"}
    return reply(f"Found: {json.dumps(answer)}")


def tasks_for(
    direct: object, harness: object, write_back: object
) -> Callable[[testing.Call], object]:
    """Answers by what is called: the direct lookup, the harness, and the write
    back, which gives back what it is given where it has no answer. A Failure
    given for one is raised."""

    def answer(call: testing.Call) -> object:
        arguments = call.arguments
        assert isinstance(arguments, dict)
        if call.resource.endswith("invokeHarness"):
            result = harness
        elif arguments["FunctionName"] == "${CheckDirectFunctionArn}":
            result = direct
        else:
            payload = arguments["Payload"]
            assert isinstance(payload, dict)
            failing = write_back is not None and payload["target_status"] != "open"
            result = write_back if failing else {"Payload": payload}
        if isinstance(result, testing.Failure):
            raise result
        return result

    return answer


def outcome(execution: testing.Execution) -> tuple[object, ...]:
    """How a run ends, and every call it makes with its arguments."""
    output = None if execution.error is not None else execution.output
    calls = [(call.resource, call.arguments) for call in execution.calls]
    return output, execution.error, execution.cause, calls


@pytest.mark.parametrize(
    ("direct", "harness", "write_back"),
    [
        pytest.param({"Payload": HIT}, None, None, id="matched"),
        pytest.param({"Payload": MISS}, scored(0.95), None, id="confident"),
        pytest.param({"Payload": MISS}, scored(0.8), None, id="unsure"),
        pytest.param({"Payload": MISS}, scored(0.5), None, id="doubtful"),
        pytest.param({"Payload": {**MISS, "blocked": True}}, None, None, id="blocked"),
        pytest.param(
            {"Payload": MISS}, reply('{"rationale": "x"}'), None, id="no score"
        ),
        pytest.param(
            {"Payload": MISS}, reply('{"score": 0.5}'), None, id="no rationale"
        ),
        pytest.param({"Payload": MISS}, reply("sorry"), None, id="no JSON"),
        pytest.param({"Payload": MISS}, reply("{not json}"), None, id="broken JSON"),
        pytest.param(BROKEN, None, None, id="lookup fails"),
        pytest.param({"Payload": MISS}, BROKEN, None, id="agent fails"),
        pytest.param({"Payload": HIT}, None, BROKEN, id="write back fails"),
    ],
)
def test_the_example_does_what_the_sample_does(direct, harness, write_back):
    """And with no more transitions, which Standard workflows bill."""
    (example,) = compile_file(ROOT / "examples/coding_agent.py").values()
    tasks = tasks_for(direct, harness, write_back)
    functions = {"uuid": lambda: "u"}
    actual = testing.run(example, TERM, tasks, functions=functions)
    reference = testing.run(SAMPLE, TERM, tasks, functions=functions)
    assert outcome(actual) == outcome(reference)
    assert len(actual.states) <= len(reference.states)
