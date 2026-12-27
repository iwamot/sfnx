"""What the functions of the sfnx command say and leave when a file, the
standard output or botocore's data fails them."""

import contextlib
import errno
import json
import shutil
from pathlib import Path

import pytest
from botocore.exceptions import DataNotFoundError
from botocore.session import Session
from footfault import Failure, Patch, Result, check, run

from sfnx import integrations_service
from sfnx.cli import main, write

DENIED = Failure(PermissionError(errno.EACCES, "Permission denied", "the file"))
FULL = Failure(OSError(errno.ENOSPC, "No space left on device", "the file"))
BROKEN_PIPE = Failure(BrokenPipeError(errno.EPIPE, "Broken pipe"))
# print writes the end of what it prints, which is empty here, on its own.
NOT_PRINTED = Failure(BROKEN_PIPE.effect, when=lambda text: text != "")
NO_DATA = Failure(DataNotFoundError(data_path="dynamodb/service-2"))
MESSAGES = {
    DENIED: "the file: Permission denied\n",
    FULL: "the file: No space left on device\n",
    BROKEN_PIPE: "[Errno 32] Broken pipe\n",
    NOT_PRINTED: "[Errno 32] Broken pipe\n",
}


class Bytes:
    """The bytes a program writes to its standard output."""

    def __init__(self) -> None:
        self.written = b""

    def write(self, data: bytes) -> int:
        self.written += data
        return len(data)


class Output:
    """A standard output or error, whose buffer takes bytes as a terminal's
    does."""

    def __init__(self) -> None:
        self.text = ""
        self.buffer = Bytes()

    def write(self, text: str) -> int:
        self.text += text
        return len(text)

    def flush(self) -> None:
        pass


@pytest.mark.parametrize(
    "option, names",
    [
        (None, [None]),
        ("out/pay.json", ["pay.json"]),
        ("out/deep", ["pay.asl.json", "refund.asl.json"]),
    ],
)
def test_write_returns_0_only_with_every_definition_written_whole(
    option, names, tmp_path
):
    machines: dict[str, dict[str, object]] = {
        name: {"StartAt": name, "Comment": "日本語"} for name in ("pay", "refund")
    }
    given = dict(list(machines.items())[: len(names)])
    whole = dict(zip(names, given.values(), strict=True))
    out, stdout = tmp_path / "out", Output()
    path = None if option is None else str(tmp_path / option)
    patches = (
        [Patch(stdout.buffer.write, failures=[BROKEN_PIPE])]
        if option is None
        else [
            Patch(Path.mkdir, failures=[DENIED]),
            Patch(Path.write_bytes, failures=[FULL, DENIED]),
        ]
    )

    def left() -> dict[str | None, object]:
        files = [p for p in out.rglob("*") if p.is_file()]
        held: dict[str | None, bytes] = {p.name: p.read_bytes() for p in files}
        if stdout.buffer.written:
            held[None] = stdout.buffer.written
        return {name: json.loads(data) for name, data in held.items()}

    def zero_means_every_definition_is_there(result: Result) -> None:
        if not result.failures():
            assert result.return_value == 0
            assert left() == whole

    def a_failure_comes_out_as_it_is(result: Result) -> None:
        for failure in result.failures()[:1]:
            assert result.raised is failure.effect

    def what_was_written_before_is_whole(result: Result) -> None:
        for name, definition in left().items():
            assert definition == whole[name]

    with contextlib.redirect_stdout(stdout):
        check(
            run(
                write,
                args=["app.py", given, path],
                patches=patches,
                reset=[stdout, lambda: shutil.rmtree(out, True)],
            ),
            zero_means_every_definition_is_there,
            a_failure_comes_out_as_it_is,
            what_was_written_before_is_whole,
        )


SOURCE = """\
from sfnx import aws, state_machine


@state_machine
def pay(input):
    return aws.sdk.dynamodb.get_item(TableName="${Table}", Key=input)
"""


def forget_the_models() -> None:
    for cached in [
        integrations_service.integration,
        integrations_service.session,
        integrations_service.services,
        integrations_service.service_ids,
    ]:
        cached.cache_clear()


@pytest.mark.parametrize(
    "command", [["compile"], ["compile", "-o", "out"], ["placeholders"]]
)
def test_main_tells_what_failed_by_its_exit_code_and_its_message(
    command, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    Path("app.py").write_text(SOURCE)
    stdout, stderr = Output(), Output()
    # Each command prints its answer in its own way, or writes it to a file.
    answers = {
        "compile": Patch(stdout.buffer.write, failures=[BROKEN_PIPE]),
        "placeholders": Patch(stdout.write, failures=[NOT_PRINTED]),
        "-o": Patch(Path.write_bytes, failures=[FULL]),
    }

    def zero_means_nothing_failed(result: Result[int]) -> None:
        assert (result.return_value == 0) == (not result.failures())
        assert (result.return_value == 0) == (stderr.text == "")

    def a_file_that_fails_is_2_and_is_named(result: Result[int]) -> None:
        for failure in result.failures():
            if failure in MESSAGES:
                assert result.return_value == 2
                assert stderr.text == MESSAGES[failure]

    def data_that_cannot_be_read_is_3_and_no_fault_of_the_source(
        result: Result[int],
    ) -> None:
        if NO_DATA in result.failures():
            assert result.return_value == 3
            assert stderr.text.startswith("Internal error: ")
            assert "dynamodb/service-2" in stderr.text

    def nothing_is_printed_of_a_run_that_failed(result: Result[int]) -> None:
        if result.failures():
            assert stdout.text + stdout.buffer.written.decode() == ""

    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        check(
            run(
                main,
                args=[[command[0], "app.py", *command[1:]]],
                patches=[
                    Patch(Path.read_bytes, failures=[DENIED]),
                    Patch(Session.get_service_model, failures=[NO_DATA]),
                    answers["-o" if "-o" in command else command[0]],
                ],
                reset=[
                    stdout,
                    stderr,
                    forget_the_models,
                    lambda: shutil.rmtree(tmp_path / "out", True),
                ],
            ),
            zero_means_nothing_failed,
            a_file_that_fails_is_2_and_is_named,
            data_that_cannot_be_read_is_3_and_no_fault_of_the_source,
            nothing_is_printed_of_a_run_that_failed,
        )
