"""The examples of examples/: each committed definition is what its source
compiles to, and each machine does what its docstring says when run with
stand-in Tasks. coding_agent is run in test_samples_e2e.py."""

import re
from collections.abc import Callable
from pathlib import Path

import pytest

from sfnx.cli_logic import document
from sfnx.compiler import compile_file, definitions
from sfnx.testing import Call, Execution, run

EXAMPLES = Path(__file__).parent.parent / "examples"
NAMES = sorted(path.stem for path in EXAMPLES.glob("*.py"))


@pytest.mark.parametrize("name", NAMES)
def test_the_committed_definition_is_current(name):
    """Each pass preserves what expressions read, and the result matches the file."""
    source = (EXAMPLES / f"{name}.py").read_text()
    (compiled,) = definitions(source, name, False, checking=True).values()
    expected = (EXAMPLES / f"{name}.asl.json").read_bytes()
    assert document(compiled) == expected, (
        f"regenerate it: uv run sfnx compile examples/{name}.py"
        f" -o examples/{name}.asl.json"
    )


def example(name: str, given: object, *answers: object) -> Execution:
    """A run of an example, each Task given the next answer: a value, or a
    function of the call."""
    (definition,) = compile_file(EXAMPLES / f"{name}.py").values()
    waiting = iter(answers)

    def answer(call: Call) -> object:
        found = next(waiting)
        return found(call) if callable(found) else found

    return run(definition, given, answer)


def called(execution: Execution) -> list[str]:
    """The API each call is of."""
    return [call.resource.rpartition(":::")[2] for call in execution.calls]


def payload(change: Callable[[dict[str, object]], object]) -> Callable[[Call], object]:
    """The answer of a function that gives what change makes of its payload."""

    def answer(call: Call) -> object:
        assert isinstance(call.arguments, dict)
        given = call.arguments["Payload"]
        assert isinstance(given, dict)
        return {"Payload": change(given)}

    return answer


def test_orders_reserves_every_item_then_charges():
    items = [{"sku": "a", "quantity": 2}, {"sku": "b", "quantity": 1}]
    order = {"id": "o1", "items": items}
    found = example("orders", order, {}, {}, {"Payload": {"total": 30}})
    assert found.output == {"order": "o1", "receipt": {"total": 30}}
    reserve = "aws-sdk:dynamodb:updateItem"
    assert called(found) == [reserve, reserve, "lambda:invoke"]
    assert found.calls[2].arguments == {"FunctionName": "charge", "Payload": order}


def test_poll_waits_for_the_job_and_returns_the_transcript():
    running = {"TranscriptionJob": {"TranscriptionJobStatus": "IN_PROGRESS"}}
    done = {
        "TranscriptionJob": {
            "TranscriptionJobStatus": "COMPLETED",
            "Transcript": {"TranscriptFileUri": "s3://transcripts/execution.json"},
        }
    }
    given = {"uri": "s3://audio/a.mp3"}
    found = example("poll", given, {}, running, running, done)
    assert found.output == {"transcript": "s3://transcripts/execution.json"}
    assert found.calls[0].arguments == {
        "TranscriptionJobName": "execution",
        "Media": {"MediaFileUri": "s3://audio/a.mp3"},
        "IdentifyLanguage": True,
    }
    assert found.calls[3].arguments == {"TranscriptionJobName": "execution"}


def test_approval_deploys_an_approved_release():
    decision = {"approved": True, "comment": "ship it"}
    found = example("approval", {"version": "1.2.0"}, decision, {"Payload": None})
    assert found.output == {"version": "1.2.0", "deployed": True, "reason": "ship it"}
    assert [call.arguments for call in found.calls] == [
        {
            "TopicArn": "arn:aws:sns:us-east-1:123456789012:approvals",
            "Message": {"release": "1.2.0", "token": "token"},
        },
        {"FunctionName": "deploy", "Payload": {"version": "1.2.0"}},
    ]


def test_fanout_resizes_every_photo_then_notifies_and_indexes():
    album = {"album": "trip", "photos": ["s3://raw/1.png", "s3://raw/2.png"]}
    resized = ["trip/0.jpg", "trip/1.jpg"]
    resize = payload(lambda given: given["target"])
    notice, entry = {"MessageId": "m1"}, {"Payload": {"entry": 7}}
    found = example("fanout", album, resize, resize, notice, entry)
    assert found.output == {
        "album": "trip",
        "photos": resized,
        "index": {"entry": 7},
        "notice": "m1",
    }
    index = found.calls[3].arguments
    assert isinstance(index, dict)
    assert index["Payload"] == {"album": "trip", "photos": resized}


def test_settle_totals_the_charges_per_currency():
    charges = [
        {"currency": "USD", "amount": 5},
        {"currency": "EUR", "amount": 2},
        {"currency": "USD", "amount": 7},
    ]
    found = example("settle", {"date": "2026-09-22"}, {"Payload": charges})
    assert found.output == {
        "date": "2026-09-22",
        "charges": 3,
        "totals": {"USD": 12, "EUR": 2},
    }


def test_hello_world_waits_runs_both_branches_and_counts_two_checkpoints():
    output = example("hello_world", {}).output
    assert isinstance(output, dict)
    assert re.fullmatch(
        r"This Hello World execution began on \d\d/\d\d\. The state machine ran for"
        r" \S+ seconds before the snapshot was taken, passing through 2"
        r" checkpoints, and has successfully completed\.",
        output["Summary"],
    )


def test_import_rows_reads_the_file_and_counts_what_the_children_did():
    rows = [{"id": "0", "name": "row 0"}, {"id": "1", "name": "row 1"}]
    load = payload(lambda given: {"imported": given["id"]})
    counts = {"ItemCounts": {"Succeeded": 2, "Failed": 0}}
    file = {"bucket": "imports", "key": "2026-10-01.csv"}
    found = example("import_rows", file, rows, load, load, counts)
    assert found.output == {
        "succeeded": 2,
        "failed": 0,
        "results": "results/run/manifest.json",
    }
    assert found.calls[0].arguments == {"Bucket": "imports", "Key": "2026-10-01.csv"}


def test_nightly_etl_counts_the_rows_of_the_day():
    header, count = ({"Data": [{"VarCharValue": text}]} for text in ("_col0", "42"))
    found = example(
        "nightly_etl",
        {"day": "2026-09-30"},
        {"JobRunState": "SUCCEEDED"},
        {"QueryExecution": {"QueryExecutionId": "q1"}},
        {"ResultSet": {"Rows": [header, count]}},
    )
    assert found.output == {"day": "2026-09-30", "rows": 42}
    assert found.calls[0].arguments == {
        "JobName": "nightly-etl",
        "Arguments": {"--day": "2026-09-30"},
    }
    assert found.calls[2].arguments == {"QueryExecutionId": "q1"}
