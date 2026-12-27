"""The text of a source file, from its bytes."""

from importlib.util import decode_source

from sfnx.diagnostics import CompileError


def decoded(data: bytes, filename: str) -> str:
    """The bytes of a source file as text, or the error Python would give for
    them."""
    advice = (
        "save the file as UTF-8, or declare its encoding: # -*- coding: latin-1 -*-"
    )
    try:
        return decode_source(data)
    except SyntaxError as exc:
        raise CompileError(f"{exc.msg}; {advice}", filename=filename) from None
    except UnicodeDecodeError as exc:
        raise CompileError(
            f"the bytes are not {exc.encoding}: {exc.reason}; {advice}",
            line=data.count(b"\n", 0, exc.start) + 1,
            filename=filename,
        ) from None
