"""What reading a source file gives when the file cannot be read or does not hold
Python text."""

import errno
from pathlib import Path

from footfault import Failure, Patch, Result, check, run

from sfnx.diagnostics import CompileError
from sfnx.source_service import read_source

SOURCE = "x = 1\n"
UNREAD = [
    FileNotFoundError(errno.ENOENT, "No such file or directory", "app.py"),
    PermissionError(errno.EACCES, "Permission denied", "app.py"),
    IsADirectoryError(errno.EISDIR, "Is a directory", "app.py"),
]


def test_a_source_is_its_text_or_the_error_python_would_give(tmp_path):
    path = tmp_path / "app.py"
    path.write_text(SOURCE)
    # What a file that does not hold text holds, with the place and the start
    # of the message for it.
    held = {
        b"\xff": "1:1: invalid or missing encoding declaration; save the file as UTF-8",
        b'x = 1\ny = "\xff"\n': (
            "2:1: the bytes are not utf-8: invalid start byte; save the file as UTF-8"
        ),
        b"# coding: ascii\n\n\n# \xe3\x81\x82\n": "4:1: the bytes are not ascii: ",
        b"# coding: none-such\n": "1:1: unknown encoding: none-such; save the file",
    }
    not_text = {Failure(data, label=repr(data)): at for data, at in held.items()}

    def a_file_that_is_read_is_its_text(result: Result) -> None:
        if not result.failures():
            assert result.return_value == SOURCE

    def an_error_of_the_file_comes_out_as_it_is(result: Result) -> None:
        for failure in result.failures():
            if failure not in not_text:
                assert result.raised is failure.effect

    def a_file_that_is_not_text_is_named_with_the_line(
        result: Result,
    ) -> None:
        for failure in result.failures():
            if failure in not_text:
                assert isinstance(result.raised, CompileError)
                assert result.raised.filename == str(path)
                assert str(result.raised).startswith(f"{path}:{not_text[failure]}")

    failures = [*map(Failure, UNREAD), *not_text]
    runs = check(
        run(
            read_source,
            args=[path],
            patches=[Patch(Path.read_bytes, failures=failures)],
        ),
        a_file_that_is_read_is_its_text,
        an_error_of_the_file_comes_out_as_it_is,
        a_file_that_is_not_text_is_named_with_the_line,
    )
    assert runs == 1 + len(failures)
