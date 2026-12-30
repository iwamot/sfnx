"""Reading a source file."""

from pathlib import Path

from sfnx.diagnostics import accepted
from sfnx.source_logic import decoded


def read_source(path: str | Path) -> str:
    """A source file as text, as decoded says."""
    return accepted(decoded(Path(path).read_bytes(), str(path)))
