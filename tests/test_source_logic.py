"""The text of a source, from the bytes of its file."""

import ast
import itertools

import pytest

from sfnx.diagnostics import CompileError
from sfnx.source_logic import decoded

ENCODINGS = ["utf-8", "latin-1", "ascii", "utf-8-sig"]


def test_a_source_is_read_in_the_encoding_it_declares():
    texts = ["", "x = 1", "x = 'é'", "x = '日本語'"]
    for encoding, text, end in itertools.product(ENCODINGS, texts, ["\n", "\r\n"]):
        declares = encoding in {"latin-1", "ascii"}
        first = f"# -*- coding: {encoding} -*-" if declares else "# text"
        source = f"{first}{end}{text}{end}"
        try:
            data = source.encode(encoding)
        except UnicodeEncodeError:
            continue
        assert decoded(data, "app.py") == source.replace("\r\n", "\n")


def test_bytes_that_are_not_the_text_they_declare_are_refused_on_their_line():
    advice = "; save the file as UTF-8, or declare its encoding: "
    for before, encoding in itertools.product(range(2, 6), ["utf-8", "ascii"]):
        lines = [f"# coding: {encoding}", *["x = 1"] * (before - 1), 'y = "']
        data = "\n".join(lines).encode() + b'\xff"\n'
        with pytest.raises(CompileError) as raised:
            decoded(data, "app.py")
        assert raised.value.line == before + 1
        assert str(raised.value).startswith(
            f"app.py:{before + 1}:1: the bytes are not {encoding}: "
        )
        assert advice in str(raised.value)
        # Python takes no such file either.
        with pytest.raises(SyntaxError):
            ast.parse(data)


@pytest.mark.parametrize("data", [b"\xff", b"# coding: none-such\nx = 1\n"])
def test_an_encoding_that_cannot_be_told_is_refused_on_the_first_line(data):
    with pytest.raises(CompileError, match="^app.py:1:1: .*; save the file as UTF-8"):
        decoded(data, "app.py")
