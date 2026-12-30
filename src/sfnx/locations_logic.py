"""Where in the source each state comes from, as a line ending its Comment."""

import ast
import json
import tokenize
from dataclasses import dataclass

from sfnx.diagnostics_logic import characters, line_of

PREFIX = "sfnx-source: "

# A span as a location line has it: where it is, and the role it names if any.
type Span = dict[str, str]


@dataclass(frozen=True)
class Origin:
    """A piece of source a state comes from: a whole statement, or only the
    header of a compound one (`if ...:`, `for ...:`, `def ...:`). A state the
    source does not spell, such as a loop's counter, names its role."""

    node: ast.stmt
    role: str | None = None
    header: bool = False


@dataclass(frozen=True)
class Locations:
    """The lines of the source being compiled, and the file name it goes by."""

    lines: tuple[str, ...]
    filename: str


def locations(source: str, filename: str) -> Locations:
    return Locations(tuple(source.split("\n")), filename)


def location_line(where: Locations, origins: list[Origin]) -> str:
    """`sfnx-source: ` and a JSON object: the file, and each span as
    `line:column-line:column`, counted from 1 in characters, the end
    exclusive."""
    return line_with(where.filename, spans(where, origins))


def line_with(file: str, found: list[Span]) -> str:
    """A location line that names a file and spans of it."""
    return PREFIX + json.dumps({"file": file, "spans": found}, ensure_ascii=False)


def spans(where: Locations, origins: list[Origin]) -> list[Span]:
    """Each origin once, as a location line has it."""
    return [
        {"at": span(where, origin)}
        | ({} if origin.role is None else {"role": origin.role})
        for origin in dict.fromkeys(origins)
    ]


def extended(where: Locations, line: str | None, origins: list[Origin]) -> str:
    """A location line with the spans of origins added after its own."""
    added = spans(where, origins)
    file, found = read_line(line or "") or (where.filename, [])
    return line_with(file, with_new(found, added))


def with_new(found: list[Span], added: list[Span]) -> list[Span]:
    """Spans and those added after them that are not among them yet."""
    return found + [s for s in added if s not in found]


def read_line(line: str) -> tuple[str, list[Span]] | None:
    """The file and the spans of a location line, or None for another text."""
    if not line.startswith(PREFIX):
        return None
    try:
        found = json.loads(line.removeprefix(PREFIX))
    except (ValueError, RecursionError):
        return None
    if not isinstance(found, dict):
        return None
    file, listed = found.get("file"), found.get("spans")
    if not isinstance(file, str) or not isinstance(listed, list):
        return None
    read = [one for one in map(read_span, listed) if one is not None]
    return (file, read) if len(read) == len(listed) else None


def read_span(value: object) -> Span | None:
    """A span of a location line, an object of texts that says where it is, or
    None for another value."""
    if not isinstance(value, dict) or "at" not in value:
        return None
    read = {
        key: each
        for key, each in value.items()
        if isinstance(key, str) and isinstance(each, str)
    }
    return read if len(read) == len(value) else None


def split_comment(comment: object) -> tuple[str | None, str | None]:
    """A Comment's own text, and the location line that ends it, if any."""
    if not isinstance(comment, str):
        return None, None
    before, _, last = comment.rpartition("\n")
    if read_line(last) is None:
        return comment, None
    return before or None, last


def shared_comment(first: object, second: object) -> str | None:
    """The Comment of a state that takes the place of another with the same
    text: that text once, and one location line holding the spans of both."""
    return joined_comments(first, split_comment(second)[1])


def joined_comments(first: object, second: object) -> str | None:
    """The Comment of a state that takes the place of two: the text of each,
    and one location line holding the spans of both."""
    parts = [split_comment(first), split_comment(second)]
    texts = [own for own, _ in parts if own]
    lines = [found for _, line in parts if (found := read_line(line or ""))]
    if lines:
        located: list[Span] = []
        for _, found in lines:
            located = with_new(located, found)
        texts.append(line_with(lines[0][0], located))
    return "\n".join(texts) or None


def span(where: Locations, origin: Origin) -> str:
    """The span of an origin: `line:column-line:column`."""
    node = origin.node
    lines = list(where.lines)
    start = characters(line_of(lines, node.lineno), node.col_offset + 1)
    end = colon(lines, node.lineno) if origin.header else None
    if end is None:
        end_line = node.lineno if node.end_lineno is None else node.end_lineno
        offset = node.end_col_offset or 0
        end = end_line, characters(line_of(lines, end_line), offset + 1)
    return f"{node.lineno}:{start}-{end[0]}:{end[1]}"


def colon(lines: list[str], first: int) -> tuple[int, int] | None:
    """The line and the character column right after the colon that ends
    the header of a compound statement starting on a line: the first one
    outside brackets, as those of a slice, a dict or an annotation are
    inside them. None where the lines have none."""
    rest = iter([line + "\n" for line in lines[max(first - 1, 0) :]])
    depth = 0
    try:
        for token in tokenize.generate_tokens(lambda: next(rest, "")):
            if token.type != tokenize.OP:
                continue
            if token.string == ":" and not depth:
                return first + token.end[0] - 1, token.end[1] + 1
            depth += (token.string in "([{") - (token.string in ")]}")
    except (SyntaxError, UnicodeError, tokenize.TokenError):
        return None
    return None
