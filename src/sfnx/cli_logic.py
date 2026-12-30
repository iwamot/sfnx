"""What the sfnx command writes for the definitions of a source, and where."""

import json
from enum import Enum
from pathlib import Path

from sfnx.diagnostics_logic import CompileError
from sfnx.placeholders_logic import envsubst, table


class Asked(Enum):
    """What the command is asked to do."""

    HELP = "help"
    INSTRUCTIONS = "instructions"
    PLACEHOLDERS = "placeholders"
    COMPILE = "compile"


def asked(command: str | None, instructions: bool) -> Asked:
    """What the arguments of the command ask for."""
    if instructions:
        return Asked.INSTRUCTIONS
    if not command:
        return Asked.HELP
    return Asked.PLACEHOLDERS if command == "placeholders" else Asked.COMPILE


def shown(used: dict[str, list[str]], as_envsubst: bool) -> str:
    """The placeholders of a source as the command prints them."""
    return envsubst(used) if as_envsubst else table(used)


def outputs(
    source: str, definitions: dict[str, dict[str, object]], output: str | None
) -> list[tuple[Path | None, bytes]] | ValueError:
    """Each file to write with its text, for what -o gives: one .json file, a
    directory with a file for each definition, or None, the standard output,
    where it gives nothing."""
    if output is not None and not output.lower().endswith(".json"):
        return [
            (Path(output) / f"{name}.asl.json", document(definition))
            for name, definition in definitions.items()
        ]
    if len(definitions) != 1:
        return ValueError(
            f"{source} defines {len(definitions)} state machines "
            f"({', '.join(definitions)}); pass -o out/ to write one file each"
        )
    (definition,) = definitions.values()
    return [(None if output is None else Path(output), document(definition))]


def document(definition: dict[str, object]) -> bytes:
    """A definition as UTF-8 JSON, with its text as written rather than
    escaped, except for half of a surrogate pair, which UTF-8 has no bytes
    for."""
    text = json.dumps(definition, indent=2, ensure_ascii=False) + "\n"
    return text.encode(errors="backslashreplace")


def unwritten(failed: OSError, target: Path) -> OSError:
    """What a failed write says: a write, unlike the opening before it, does
    not name the file."""
    return OSError(failed.errno, failed.strerror, failed.filename or str(target))


def failure(failed: Exception) -> tuple[str, int]:
    """What the command prints for what stopped it, and its exit code: 1 for a
    source to correct, 2 for what it was given or could not read or write, and
    3 for a bug of its own."""
    if isinstance(failed, CompileError):
        return str(failed), 1
    if isinstance(failed, OSError):
        located = f"{failed.filename}: {failed.strerror}"
        return located if failed.filename else str(failed), 2
    if isinstance(failed, ValueError):
        return str(failed), 2
    return f"Internal error: {failed}", 3
