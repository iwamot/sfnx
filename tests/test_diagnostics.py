"""The place an error names: the character an editor opens, whatever the
characters before it take in UTF-8."""

import ast
import itertools

from sfnx.diagnostics import CompileError, characters

# Characters of one to four bytes, one that combines with the one before it, a
# tab, and what editors but not Python end a line at.
PIECES = ["a", "é", "日", "🧾", "e\u0301", "\t", "\u2028", ""]
FILES = ["app.py", "<string>", 'a "b".py', "dir/日本語.py", ""]


def test_a_column_of_bytes_is_read_as_the_character_it_belongs_to():
    for pieces in itertools.product(PIECES, repeat=4):
        line = "".join(pieces)
        column = 1
        for position, character in enumerate(line, 1):
            for _ in character.encode():
                assert characters(line, column) == position, (line, column)
                column += 1
        assert characters(line, column) == len(line) + 1


def test_an_error_names_the_character_its_node_starts_at():
    for before, inside, filename in itertools.product(PIECES, PIECES, FILES):
        source = f"x = 1\ny = ['{before}', name, '{inside}']\n"
        node = next(
            n for n in ast.walk(ast.parse(source)) if getattr(n, "id", "") == "name"
        )
        found = CompileError("no such name", node).located(source, filename)
        assert (found.filename, found.line) == (filename, 2)
        line = source.split("\n")[1]
        assert line[found.column - 1 :].startswith("name, ")
        assert found.message == "no such name"
        assert str(found) == f"{filename}:2:{found.column}: no such name"
        # A column of characters already, as Python gives for a syntax error,
        # stays as it is.
        given = CompileError("no", line=2, column=found.column)
        assert (
            str(given.located(source, filename)) == f"{filename}:2:{found.column}: no"
        )
        # Read again, the place is the same.
        assert str(found.located(source, filename)) == str(found)


def test_an_error_without_a_place_is_at_the_start():
    for message in ["no state machine here", "", "日本: 語"]:
        error = CompileError(message)
        assert str(error) == f"<string>:1:1: {message}"
        assert isinstance(error, ValueError)
