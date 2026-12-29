"""What the functions of the sfnx command say and leave when a file, the
standard output or botocore's data fails them."""

import contextlib
import errno
import json
import shutil
from pathlib import Path

import pytest
from botocore.exceptions import DataNotFoundError
from botocore.loaders import Loader
from footfault import Failure, Patch, Result, check, run

from sfnx import integrations_service
from sfnx.cli import main, printing, write

DENIED = Failure(PermissionError(errno.EACCES, "Permission denied", "the file"))


def no_space(*_: object) -> None:
    """What a write to a file that is open raises, which does not name it."""
    raise OSError(errno.ENOSPC, "No space left on device")


FULL = Failure(no_space)
BROKEN_PIPE = Failure(BrokenPipeError(errno.EPIPE, "Broken pipe"))
NO_DATA = Failure(DataNotFoundError(data_path="dynamodb/service-2"))
ERRNO = {DENIED: errno.EACCES, FULL: errno.ENOSPC, BROKEN_PIPE: errno.EPIPE}
MESSAGES = {
    DENIED: "the file: Permission denied\n",
    FULL: "out/pay.asl.json: No space left on device\n",
    BROKEN_PIPE: "[Errno 32] Broken pipe\n",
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
    does. What it is given is printed once it is flushed."""

    def __init__(self) -> None:
        self.text = ""
        self.buffer = Bytes()
        self.printed = b""
        self.closed = False

    def write(self, text: str) -> int:
        self.text += text
        return len(text)

    def flush(self) -> None:
        self.printed = self.text.encode() + self.buffer.written

    def close(self) -> None:
        self.closed = True


def test_an_output_that_fails_is_closed_so_that_it_does_not_fail_again():
    stdout = Output()

    def shown() -> None:
        with printing():
            print("text", flush=True)

    def what_failed_comes_out(result: Result[None]) -> None:
        if result.failures():
            assert isinstance(result.raised, OSError)
            assert result.raised.errno == ERRNO[result.failures()[0]]
        else:
            assert stdout.printed == b"text\n"

    def it_is_closed_where_it_failed(result: Result[None]) -> None:
        assert len(result.calls(to=stdout.close)) == bool(result.failures())

    with contextlib.redirect_stdout(stdout):
        check(
            run(
                shown,
                patches=[
                    Patch(stdout.flush, failures=[BROKEN_PIPE, FULL]),
                    # Closing it tries to print what is left once more.
                    Patch(stdout.close, failures=[BROKEN_PIPE]),
                ],
                reset=[stdout],
            ),
            what_failed_comes_out,
            it_is_closed_where_it_failed,
        )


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
        [
            Patch(stdout.buffer.write, failures=[BROKEN_PIPE]),
            Patch(stdout.flush, failures=[BROKEN_PIPE, FULL]),
        ]
        if option is None
        else [
            Patch(Path.mkdir, failures=[DENIED]),
            Patch(Path.write_bytes, failures=[FULL, DENIED]),
        ]
    )

    def left() -> dict[str | None, object]:
        files = [p for p in out.rglob("*") if p.is_file()]
        held: dict[str | None, bytes] = {p.name: p.read_bytes() for p in files}
        if stdout.printed:
            held[None] = stdout.printed
        return {name: json.loads(data) for name, data in held.items()}

    def zero_means_every_definition_is_there(result: Result) -> None:
        if not result.failures():
            assert result.return_value == 0
            assert left() == whole

    def a_failure_comes_out_with_the_file_it_is_of(result: Result) -> None:
        for call in result.failed_calls()[:1]:
            named = "the file" if call.failure == DENIED else None
            if call.failure == FULL and call.function == Path.write_bytes:
                named = str(call.args[0])
            assert isinstance(result.raised, OSError)
            told = (result.raised.errno, result.raised.filename)
            assert told == (ERRNO[call.failure], named)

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
            a_failure_comes_out_with_the_file_it_is_of,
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
        integrations_service.loader,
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
    # Compiling takes nothing from the user's AWS configuration.
    monkeypatch.setenv("AWS_PROFILE", "no such profile")
    Path("app.py").write_text(SOURCE)
    stdout, stderr = Output(), Output()
    # Each command prints its answer in its own way, or writes it to a file.
    answers = {
        "compile": Patch(stdout.flush, failures=[BROKEN_PIPE]),
        "placeholders": Patch(stdout.flush, failures=[BROKEN_PIPE]),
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
            assert stdout.printed == b""

    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        check(
            run(
                main,
                args=[[command[0], "app.py", *command[1:]]],
                patches=[
                    Patch(Path.read_bytes, failures=[DENIED]),
                    Patch(Loader.load_service_model, failures=[NO_DATA]),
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
