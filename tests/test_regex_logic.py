"""The pattern of Python's re that matches what a regular expression does in Step
Functions, and what is said of one that has none. What Step Functions takes is
the syntax of RE2; the rest was measured, and tests/test_regex_e2e.py has the
texts it was measured with."""

import re
from collections.abc import Sequence

import pytest
from jsonata.regex_engine import RegexFlags

from sfnx.regex_logic import (
    EmptyMatch,
    Refused,
    Unread,
    apart,
    brackets,
    character,
    compiled,
    expressions_in,
    following,
    in_order,
    matches,
    misread,
    problem,
    python_pattern,
    replaced,
)

PLAIN = RegexFlags()
IGNORED = RegexFlags(case_insensitive=True)
BOTH = RegexFlags(case_insensitive=True, multiline=True)


def spans(found: object) -> object:
    """Where the matches are, or where the empty one that fails is, as a match is
    equal to itself alone."""
    if isinstance(found, EmptyMatch):
        return f"fails at {found.position}"
    if isinstance(found, re.Match):
        return found.span()
    return [match.span() for match in found] if isinstance(found, list) else found


def found_in(pattern: str, text: str) -> Sequence[re.Match[str]]:
    """The matches of a pattern of re in a text."""
    return list(re.finditer(pattern, text))


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("a", re.compile("a")),
        ("a$", re.compile(r"a\Z")),
        ("(?i)é", re.compile("(?i)é")),
    ],
)
def test_compiled(pattern, expected):
    assert compiled(pattern) == expected


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("a(?=b)", "Refused('/a(?=b)/: (?=b is not in it')"),
        ("a(?i)b", "Unread('/a(?i)b/: (?i) is not supported here')"),
        # RE2 repeats an anchor, and re does not.
        ("^*a", "Unread('/^*a/: nothing to repeat at position 1')"),
    ],
)
def test_compiled_not_read(pattern, expected):
    assert repr(compiled(pattern)) == expected


@pytest.mark.parametrize(
    ("pattern", "text", "count", "expected"),
    [
        (re.compile("b"), "abab", 0, [(1, 2), (3, 4)]),
        (re.compile("b"), "abab", 1, [(1, 2)]),
        (re.compile("b"), "abab", 9, [(1, 2), (3, 4)]),
        (re.compile("b"), "a", 0, []),
        (re.compile("b"), "", 0, []),
        # None is looked for after one that reaches the end.
        (re.compile("(a|b)*"), "ab", 0, [(0, 2)]),
        (re.compile(r"b*\Z"), "abb", 0, [(1, 3)]),
        (re.compile(r"\Z"), "ab", 0, [(2, 2)]),
        (re.compile("a*"), "", 0, [(0, 0)]),
        # An empty one after another fails.
        (re.compile("a*"), "ab", 0, "fails at 1"),
        (re.compile("a*"), "ba", 0, "fails at 0"),
        (re.compile(r"a|\Z"), "ab", 0, "fails at 1"),
        # The one after those asked for is looked for too.
        (re.compile(r"a|\Z"), "aab", 1, [(0, 1)]),
        (re.compile(r"a|\Z"), "aab", 2, "fails at 2"),
    ],
)
def test_matches(pattern, text, count, expected):
    assert spans(matches(pattern, text, count)) == expected


@pytest.mark.parametrize(
    ("pattern", "text", "last", "expected"),
    [
        (re.compile("b"), "abab", None, (1, 2)),
        (re.compile("b"), "abab", re.compile("b").search("ab"), (3, 4)),
        (re.compile("b"), "aba", re.compile("b").search("ab"), None),
        (re.compile("a*"), "ba", None, (0, 0)),
        (re.compile("a*"), "aab", re.compile("a*").search("aa"), "fails at 2"),
        (re.compile("a*"), "aa", re.compile("a*").search("aa"), None),
        # What is before the last one is still there for an anchor.
        (re.compile("^a"), "aa", re.compile("a").search("a"), None),
        (re.compile("a"), "", None, None),
    ],
)
def test_following(pattern, text, last, expected):
    assert spans(following(pattern, text, last)) == expected


@pytest.mark.parametrize(
    ("text", "found", "given", "expected"),
    [
        ("cabac", found_in("a", "cabac"), ["1", "2"], "c1b2c"),
        ("ab", found_in("ab", "ab"), [""], ""),
        ("ab", found_in("x", "ab"), [], "ab"),
        ("", found_in("$", ""), ["-"], "-"),
        # Too few or too many of them.
        ("aba", found_in("a", "aba"), ["1"], "1b"),
        ("aba", found_in("a", "aba"), ["1", "2", "3"], "1b2"),
    ],
)
def test_replaced(text, found, given, expected):
    assert replaced(text, found, given) == expected


@pytest.mark.parametrize(
    ("text", "found", "expected"),
    [
        ("cabac", found_in("a", "cabac"), ["c", "b", "c"]),
        ("aa", found_in("a", "aa"), ["", "", ""]),
        ("ab", found_in("x", "ab"), ["ab"]),
        ("", found_in("x", ""), [""]),
        # What a group matched is not among them.
        ("cab", found_in("(a)(b)", "cab"), ["c", ""]),
    ],
)
def test_apart(text, found, expected):
    assert apart(text, found) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (
            "$match($s, /a/i) & $replace($s, /b$/, '') & /c/im",
            [("a", IGNORED), ("b$", PLAIN), ("c", BOTH)],
        ),
        ("/[/]/", [("[/]", PLAIN)]),
        (r"/a\/b/", [(r"a\/b", PLAIN)]),
        # A string, a comment and a division.
        ("'/a/' & $i/2/3 /* /b/ */", []),
        # What the parser cannot read.
        ("/a/ $", []),
        ("$x(", []),
        ("/a", []),
        ("", []),
    ],
)
def test_expressions_in(code, expected):
    assert expressions_in(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("$contains($s, /a/)", None),
        ("'/a/i'", None),
        (
            "$contains($s, /a/) and $contains($s, /b/i) or $contains($s, /c/m)",
            "Step Functions ignores the i after /b/; write it inside: /(?i)b/",
        ),
        ("/a/i $", None),
    ],
)
def test_misread(code, expected):
    assert misread(code) == expected


@pytest.mark.parametrize(
    ("pattern", "flags", "expected"),
    [
        ("a", PLAIN, None),
        (
            "a",
            IGNORED,
            "Step Functions ignores the i after /a/; write it inside: /(?i)a/",
        ),
        (
            "a",
            RegexFlags(multiline=True),
            "Step Functions ignores the m after /a/; write it inside: /(?m)a/",
        ),
        (
            "a",
            BOTH,
            "Step Functions ignores the im after /a/; write it inside: /(?im)a/",
        ),
        # What it fails on comes first.
        (
            "a(?=b)",
            IGNORED,
            (
                "Step Functions fails when it matches /a(?=b)/, as it takes the syntax of RE2"
                " and (?=b is not in it; write the expression without that"
            ),
        ),
        # What Step Functions takes and this package does not is no problem there.
        (r"\pL", PLAIN, None),
        (
            r"\pL",
            IGNORED,
            r"Step Functions ignores the i after /\pL/; write it inside: /(?i)\pL/",
        ),
    ],
)
def test_problem(pattern, flags, expected):
    assert problem(pattern, flags) == expected


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("", ""),
        # What is the same in both.
        ("aé.|^", "aé.|^"),
        ("(a|b)*c+?d?", "(a|b)*c+?d?"),
        ("a{2}b{1,}c{0,3}?", "a{2}b{1,}c{0,3}?"),
        ("(?:a)(?i:b)(?i-s:c)", "(?:a)(?i:b)(?i-s:c)"),
        ("(?is)a", "(?is)a"),
        # $ is the end of the text alone, unless m is on.
        ("a$", r"a\Z"),
        ("(?m)a$", "(?m)a$"),
        (r"\Aa\z", r"\Aa\Z"),
        # A word, a digit and a space are of ASCII.
        (r"\ba\B", r"(?a:\b)a(?a:(?!\b))"),
        (r"\d", "[0-9]"),
        (r"\D", r"[\x00-/:-\U0010ffff]"),
        (r"\s", r"[\t\n\f\r ]"),
        (r"\S", r"[\x00-\x08\x0b\x0e-\x1f!-\U0010ffff]"),
        (r"\w+", "[0-9A-Za-z_]+"),
        (r"\W", r"[\x00-/:-@\[-\^`{-\U0010ffff]"),
        (r"\Qa.b\Ec", r"a\.bc"),
        (r"\Q(*", r"\(\*"),
        # A character by its code, or after a backslash.
        (r"\x61\x{e9}\12\.\_\é", "aé\\\n\\._é"),
        (r"\v", "\\\x0b"),
        # Braces with no count in them are characters.
        ("a{,2}", r"a\{,2}"),
        ("a{x}", r"a\{x}"),
        ("a{02}", r"a\{02}"),
        ("{", r"\{"),
        # The name of a group is read by nothing.
        ("(?P<x>a)(?<y>b)(?<1z>c)", "(a)(b)(c)"),
        (r"[^\]a-c]d]", r"[^\]a-c]d]"),
        ("[]a]", r"[\]a]"),
    ],
)
def test_python_pattern(pattern, expected):
    assert python_pattern(pattern) == expected


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        # What looks around, or gives nothing back.
        ("a(?=b)", Refused("(?=b is not in it")),
        ("(?!b)", Refused("(?!b is not in it")),
        ("(?<=a)b", Refused("(?<= is not in it")),
        ("(?>a)", Refused("(?>a is not in it")),
        ("(?#c)", Refused("(?#c is not in it")),
        ("(?<>a)", Refused("(?<> is not in it")),
        ("(?P<é>a)", Refused("(?P< is not in it")),
        ("a++", Refused("+ is not in it there")),
        # What refers to a group.
        (r"(a)\1", Refused(r"\1 is not in it")),
        (r"(?<x>a)\k<x>", Refused(r"\k is not in it")),
        ("(?<x>a)(?<x>b)", Refused("the group x is there twice")),
        # Escapes that are not in RE2.
        (r"a\Z", Refused(r"\Z is not in it")),
        (r"\h", Refused(r"\h is not in it")),
        (r"\u0061", Refused(r"\u is not in it")),
        (r"a\E", Refused(r"\E is not in it")),
        (r"\x{110000}", Refused(r"\x{110000} is not in it")),
        ("a\\", Refused("a \\ is not in it at the end")),
        ("(?x)a", Refused("(?x) is not in it")),
        ("(?-:a)", Refused("(?-: is not in it")),
        # A repeat of nothing, of a repeat, or out of order.
        ("*a", Refused("* is not in it there")),
        ("a|*", Refused("* is not in it there")),
        ("(+)", Refused("+ is not in it there")),
        ("(?i)*", Refused("* is not in it there")),
        ("a**", Refused("* is not in it there")),
        ("a{2}{3}", Refused("{3} is not in it there")),
        ("a{2,1}", Refused("{2,1} is not in it there")),
        ("a{1001}", Refused("{1001} is not in it there")),
        # Parentheses and brackets that have no other.
        ("(a", Refused("a ( is not in it without a ) after it")),
        ("(?:a", Refused("a ( is not in it without a ) after it")),
        ("(?<x>a", Refused("a ( is not in it without a ) after it")),
        ("a)", Refused("a ) is not in it without a ( before it")),
        (")a(", Refused("a ) is not in it without a ( before it")),
        ("[a", Refused("a [ is not in it without a ] after it")),
    ],
)
def test_python_pattern_refused(pattern, expected):
    assert repr(python_pattern(pattern)) == repr(expected)


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        (r"\pL", Unread(r"\p is not supported")),
        (r"\P{Greek}", Unread(r"\P is not supported")),
        (r"[\p{L}]", Unread(r"\p is not supported")),
        ("[[:alpha:]]", Unread("[:alpha:] is not supported")),
        (r"a*\Q\E?", Unread(r"\Q\E is not supported")),
        # A letter that is on for a part, or that re does not have.
        ("a(?i)b", Unread("(?i) is not supported here")),
        ("(?-s)a", Unread("(?-s) is not supported here")),
        ("(?U)a+", Unread("(?U) is not supported here")),
        ("(?m:^)b", Unread("(?m: is not supported here")),
    ],
)
def test_python_pattern_unread(pattern, expected):
    assert repr(python_pattern(pattern)) == repr(expected)


@pytest.mark.parametrize(
    ("least", "most", "expected"),
    [
        ("0", "0", True),
        ("2", "3", True),
        ("3", "2", False),
        ("9", "10", True),
        ("10", "9", False),
        ("0", "1000", True),
        ("0", "1001", False),
        ("1000", "1000", True),
        # More digits than Python turns into a number.
        ("1", "9" * 5000, False),
        ("9" * 5000, "1", False),
        ("", "1", False),
        ("0", "", False),
        ("-1", "1", False),
        ("0", "1.0", False),
    ],
)
def test_in_order(least, most, expected):
    assert in_order(least, most) == expected


@pytest.mark.parametrize(
    ("pattern", "start", "expected"),
    [
        ("[ab]c", 1, ("[ab]", 4)),
        ("x[^a]]", 2, ("[^a]", 5)),
        # A ] that comes first and a hyphen at an end are characters.
        ("[]a]", 1, (r"[\]a]", 4)),
        ("[^]]", 1, (r"[^\]]", 4)),
        ("[-a]", 1, (r"[\-a]", 4)),
        ("[a-]", 1, (r"[a\-]", 4)),
        ("[a-c-e]", 1, (r"[a-c\-e]", 7)),
        (r"[\x61-\x{63}]", 1, ("[a-c]", 13)),
        # What is something else outside of them.
        ("[.*$|(^]", 1, (r"[\.\*\$\|\(\^]", 8)),
        ("[[a]", 1, (r"[\[a]", 4)),
        ("[&&]", 1, (r"[\&\&]", 4)),
        (r"[\]\\]", 1, (r"[\]\\]", 6)),
        (r"[\w\D]", 1, (r"[0-9A-Za-z_\x00-/:-\U0010ffff]", 6)),
        # [: opens a name only where :] follows.
        ("[[:a]", 1, (r"[\[:a]", 5)),
        # A place that is not in the pattern.
        ("ab]", -1, ("[ab]", 3)),
    ],
)
def test_brackets(pattern, start, expected):
    assert brackets(pattern, start) == expected


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("[", Refused("a [ is not in it without a ] after it")),
        ("[]", Refused("a [ is not in it without a ] after it")),
        ("[^]", Refused("a [ is not in it without a ] after it")),
        ("[a\\", Refused("a [ is not in it without a ] after it")),
        ("[b-a]", Refused("the range b-a is not in it")),
        (r"[a-\d]", Refused(r"\d is not in it")),
        (r"[\z]", Refused(r"\z is not in it")),
        # A backspace is no character here.
        (r"[\b]", Refused(r"\b is not in it")),
        (r"[\1]", Refused(r"\1 is not in it")),
        ("[[:letter:]]", Refused("[:letter:] is not in it")),
        ("[[:Alpha:]]", Refused("[:Alpha:] is not in it")),
        ("[[:]]", Refused("[:] is not in it")),
        ("[[:]", Refused("[:] is not in it")),
        ("[[:]a:]", Refused("[:]a:] is not in it")),
        ("[[:^digit:]]", Unread("[:^digit:] is not supported")),
        ("[[:xdigit:]]", Unread("[:xdigit:] is not supported")),
        (r"[a\pN]", Unread(r"\p is not supported")),
    ],
)
def test_brackets_not_read(pattern, expected):
    assert repr(brackets(pattern, 1)) == repr(expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a", "a"),
        ("", ""),
        ("\\", "\\"),
        (r"\.", "."),
        (r"\_", "_"),
        (r"\é", "é"),
        (r"\\", "\\"),
        (r"\n", "\n"),
        (r"\a", "\a"),
        (r"\x61", "a"),
        (r"\x{1F600}", "😀"),
        (r"\x{10ffff}", "\U0010ffff"),
        (r"\0", "\0"),
        (r"\012", "\n"),
        (r"\101", "A"),
    ],
)
def test_character(text, expected):
    assert character(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (r"\q", Refused(r"\q is not in it")),
        (r"\8", Refused(r"\8 is not in it")),
        (r"\1", Refused(r"\1 is not in it")),
        (r"\x", Refused(r"\x is not in it")),
        (r"\x{110000}", Refused(r"\x{110000} is not in it")),
        (r"\xzz", Refused(r"\xzz is not in it")),
        (r"\x{}", Refused(r"\x{} is not in it")),
        (r"\08", Refused(r"\08 is not in it")),
    ],
)
def test_character_refused(text, expected):
    assert repr(character(text)) == repr(expected)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (EmptyMatch(2), ("the regular expression matches nothing", 2)),
    ],
)
def test_empty_match(given, expected):
    assert (str(given), given.position) == expected
