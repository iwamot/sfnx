"""What the sfnx command writes for the definitions of a source, and where."""

import json
from pathlib import Path


def outputs(
    source: str, definitions: dict[str, dict[str, object]], output: str | None
) -> list[tuple[Path | None, bytes]]:
    """Each file to write with its text, for what -o gives: one .json file, a
    directory with a file for each definition, or None, the standard output,
    where it gives nothing."""
    if output is not None and not output.lower().endswith(".json"):
        return [
            (Path(output) / f"{name}.asl.json", document(definition))
            for name, definition in definitions.items()
        ]
    if len(definitions) != 1:
        raise ValueError(
            f"{source} defines {len(definitions)} state machines "
            f"({', '.join(definitions)}); pass -o out/ to write one file each"
        )
    (definition,) = definitions.values()
    return [(None if output is None else Path(output), document(definition))]


def document(definition: dict[str, object]) -> bytes:
    """A definition as UTF-8 JSON, with its text as written rather than
    escaped."""
    return (json.dumps(definition, indent=2, ensure_ascii=False) + "\n").encode()
