"""The text of a source file, from its bytes."""

from importlib.util import decode_source

from sfnx.diagnostics_logic import CompileError


def decoded(data: bytes, filename: str) -> str | CompileError:
    """The bytes of a source file as text, or the error Python would give for
    them."""
    advice = (
        "save the file as UTF-8, or declare its encoding: # -*- coding: latin-1 -*-"
    )
    try:
        return decode_source(data)
    except SyntaxError as exc:
        return CompileError(f"{exc.msg}; {advice}", filename=filename)
    except UnicodeDecodeError as exc:
        before = data[: exc.start].replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        return CompileError(
            f"the bytes are not {exc.encoding}: {exc.reason}; {advice}",
            line=before.count(b"\n") + 1,
            filename=filename,
        )
    except (LookupError, UnicodeError) as exc:
        # A codec of Python's that is no encoding of a text, such as hex.
        return CompileError(f"{exc}; {advice}", filename=filename)
