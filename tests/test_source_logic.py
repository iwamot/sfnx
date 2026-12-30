"""The text of a source, from the bytes of its file, as PEP 263 and Python read
it."""

import pytest

from sfnx.diagnostics_logic import CompileError
from sfnx.source_logic import decoded

ADVICE = "save the file as UTF-8, or declare its encoding: # -*- coding: latin-1 -*-"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"", ""),
        # UTF-8 unless the source says otherwise, with a byte order mark or not.
        ("x = '日本語'\n".encode(), "x = '日本語'\n"),
        (b"\xef\xbb\xbfx = 1\n", "x = 1\n"),
        # The encoding is declared in the first line or the second.
        (
            b"# -*- coding: latin-1 -*-\nx = '\xe9'",
            "# -*- coding: latin-1 -*-\nx = 'é'",
        ),
        (
            b"#!/bin/python\n# coding: latin-1\n#\xe9",
            "#!/bin/python\n# coding: latin-1\n#é",
        ),
        (
            b"# vim: set fileencoding=cp932 :\n#\x82\xa0",
            "# vim: set fileencoding=cp932 :\n#あ",
        ),
        # Every end of a line is a newline.
        (b"x = 1\r\ny = 2\rz = 3\n", "x = 1\ny = 2\nz = 3\n"),
    ],
)
def test_decoded(data, expected):
    assert decoded(data, "app.py") == expected


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # Bytes that are not the text they declare, on their line.
        (
            b'x = 1\ny = 2\nz = "\xff"\n',
            CompileError(
                f"the bytes are not utf-8: invalid start byte; {ADVICE}",
                line=3,
                filename="app.py",
            ),
        ),
        (
            b"# coding: ascii\nx = 1\n#\xe9\n",
            CompileError(
                f"the bytes are not ascii: ordinal not in range(128); {ADVICE}",
                line=3,
                filename="app.py",
            ),
        ),
        (
            b"x = 1\r\n\n#\r#\xff\n",
            CompileError(
                f"the bytes are not utf-8: invalid start byte; {ADVICE}",
                line=4,
                filename="app.py",
            ),
        ),
        # In the lines where the encoding is looked for, Python tells no line.
        (
            b"\xff",
            CompileError(
                f"invalid or missing encoding declaration; {ADVICE}", filename="app.py"
            ),
        ),
        (
            b"# coding: none-such\nx = 1\n",
            CompileError(f"unknown encoding: none-such; {ADVICE}", filename="app.py"),
        ),
        (
            b"\xef\xbb\xbf# coding: latin-1\n",
            CompileError(f"encoding problem: utf-8; {ADVICE}", filename="app.py"),
        ),
        # An encoding of bytes, not of text.
        (
            b"# coding: hex\n",
            CompileError(
                "'hex' is not a text encoding; use codecs.decode() to handle"
                f" arbitrary codecs; {ADVICE}",
                filename="app.py",
            ),
        ),
    ],
)
def test_decoded_of_what_is_no_text(data, expected):
    assert repr(decoded(data, "app.py")) == repr(expected)
