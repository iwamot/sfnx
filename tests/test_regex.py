"""What sfnx.regex makes of a regular expression, against what Step Functions
gave (TestState; measured on 2026-12-29) and what RE2 says of its syntax."""

import itertools
import re

import jsonata
import pytest
from jsonata.regex_engine import RegexFlags

from sfnx import regex

# A pattern, a text, and the text with each match written as _, or None where
# Step Functions fails.
MEASURED = [
    (r"a(?=b)", "ab", None),
    (r"(a)\1", "aa", None),
    (r"(?<=a)b", "ab", None),
    (r"b\Z", "ab", None),
    (r"\h", "a b", None),
    (r"a++", "aab", None),
    (r"a$", "a\n", "a\n"),
    (r"a$", "a\r", "a\r"),
    (r"\s", "a\x0bb", "a\x0bb"),
    (r"\s", "a\x85b", "a\x85b"),
    (r"\s", "a\x0cb", "a_b"),
    (r"a\b", "a\xe9 b", "_\xe9 b"),
    (r"\d", "\uff112", "\uff11_"),
    (r"^b", "a\nb", "a\nb"),
    (r".", "\U0001f600", "_"),
    (r"b\z", "ab", "a_"),
    (r"\Aa", "ab", "_b"),
    (r"(?i)é", "\xc9", "_"),
    (r"(?i)k", "\u212a", "_"),
    (r"(?m)^b", "a\nb", "a\n_"),
    (r"(?m)a$", "a\nb", "_\nb"),
    (r"(?s)a.b", "a\nb", "_"),
    (r"\Q.\E", "a.b", "a_b"),
    (r"[^\s]", "a \u3000", "_ _"),
    (r"\S", "a \u3000", "_ _"),
    (r"\D", "a\uff111", "__1"),
    (r"\W", "\xe9_1-", "__1_"),
    (r"[\w-]", "\xe9_1-", "\xe9___"),
    (r"\v", "a\x0bb", "a_b"),
    (r"a{,2}", "aab", "aab"),
    (r"a{1,2}", "aab", "_b"),
    (r"a.b", "a\rb", "_"),
    (r"a.b", "a\u2028b", "_"),
    (r"a.b", "a\x85b", "_"),
    (r"(?P<x>b)", "abc", "a_c"),
    (r"a(?i:b)", "aBc", "_c"),
    (r"(?>a)b", "ab", None),
    (r"(?!b)a", "ab", None),
    (r"a$|b", "ab", "a_"),
    (r"\s$", "a\n", "a_"),
    (r"[$]", "a$", "a_"),
    (r"\$", "a$", "a_"),
    (r"(?x) a b", "ab", None),
    (r"a\B", "a\xe9", "a\xe9"),
    (r"\x61", "a1", "_1"),
    (r"\u0061", "a1", None),
    (r"\R", "a b", None),
    (r"a??b", "ab", "_"),
    (r"(?:a)+", "aa1", "_1"),
    (r"\\", "a\\b", "a_b"),
    (r"\t", "tab\t", "tab_"),
    (r"a*+b", "aab", None),
    (r"[\^]", "^a", "_a"),
    (r"(?#c)a", "ab", None),
    (r"\w+", "\xe91", "\xe9_"),
    (r"\_", "a_b", "a_b"),
    (r"[\b]", "a\x08b", None),
    (r"\12", "a\nb", "a_b"),
    (r"a{1001}", "a", None),
    (r"a{2}{3}", "aaaaaaa", None),
    (r"a**", "aa", None),
    (r"[\s\S]", "a\x0b\n", "___"),
    (r"[\D\s]", "a \uff11", "___"),
    (r"(?i)[k]", "\u212a", "_"),
    (r"(?i)\w", "\u017f", "_"),
    (r"(?i)[\w]", "\u017f", "_"),
    (r"a\E", "ab", None),
    (r"\e", "a", None),
    (r"\é", "\xe9", "_"),
    (r"[&&]", "a&b", "a_b"),
    (r"a{x}", "a{x}", "_"),
    (r"(?i)b|d", "aBcD", "a_c_"),
    (r"(?<x>a)(?<x>a)", "aa", None),
    (r"(?<x>a)\k<x>", "ab", None),
    (r"(?i-s:A)", "a", "_"),
    (r"a\.b", "a.b", "_"),
    (r"[a\-]", "a-b", "__b"),
    (r"a(?=b)|b", "ab", None),
    (r"\#", "a#b", "a_b"),
    (r"\x{e9}", "\xe9", "_"),
    (r"\xe9", "\xe9", "_"),
    (r"a{0}b?a", "a", "_"),
    (r"a+", "", ""),
]
# Patterns Step Functions takes, or may take, that are not read here.
UNREAD = [
    r"[[:alpha:]]",
    r"a(?i)b",
    r"\pL",
    r"[\p{L}]",
    r"\p{Lu}",
    r"\p{IsAlphabetic}",
    r"(?U)a+",
    r"(?m:^)b",
    r"b(?i)|d",
    r"^*a",
    r"a*\Q\E?",
]
# What is not in the syntax of RE2, or has no meaning there: Step Functions fails
# on each, or refuses the definition (TestState; measured on 2026-12-29).
REFUSED = [
    "[]",
    "[^]",
    "[]a",
    "[a",
    "[a\\",
    "[b-a]",
    "[]-[]",
    "[a--]",
    r"[a-\d]",
    r"[a-\]]",
    r"[\Qa\E]",
    r"[\z]",
    r"[\C]",
    r"[\1]",
    "[[:letter:]]",
    "[[:]a:]",
    "[[:]]",
    "[a[:b]:]+",
    r"\C",
    r"\x{110000}",
    r"[\x{110000}]",
    "a\\",
    "(a",
    "a)",
    ")a(",
    "(?:a",
    "*a",
    "a|*",
    "(+)",
    "(?i)*",
    "a{2,1}",
    "a{1,1001}",
    "(?<>a)",
    "(?P<é>a)",
    "(?-:a)",
]
# What a character or a range is in brackets.
MEMBERS = {
    "a": "a",
    "é": "é",
    "[": "[",
    "^": "^",
    "*": "*",
    "$": "$",
    "(?": "(?",
    "[:": "[:",
    "&&": "&",
    "||": "|",
    r"\]": "]",
    r"\-": "-",
    r"\x61": "a",
    r"\x{e9}": "é",
    r"\12": "\n",
    r"\t": "\t",
    "a-c": "abc",
    "+--": "+,-",
    r"\[-\]": "[\\]",
    r"\d": "0123456789",
    r"\s": "\t\n\f\r ",
}
NO_FLAGS = RegexFlags()
# What the classes are in RE2, which knows ASCII only.
ASCII_CLASSES = {
    "d": set("0123456789"),
    "s": set("\t\n\f\r "),
    "w": {c for c in map(chr, range(128)) if c.isalnum() or c == "_"},
}
CHARACTERS = [*map(chr, range(0x250)), "\u2028", "\u3000", "\uff11", "\U0001f600"]


@pytest.mark.parametrize(("pattern", "text", "given"), MEASURED)
def test_a_pattern_matches_what_it_does_in_step_functions(pattern, text, given):
    compiled = regex.engine(pattern, NO_FLAGS)
    if given is None:
        with pytest.raises(jsonata.JException):
            compiled.search(text)
    else:
        assert compiled.sub("_", text) == given


def test_a_pattern_out_of_the_syntax_fails_when_it_is_matched():
    for pattern in REFUSED:
        with pytest.raises(jsonata.JException):
            regex.engine(pattern, NO_FLAGS).search("a")


def test_brackets_hold_each_character_written_in_them_or_every_other():
    # A ] is a character where it comes first, and a - where it comes first or
    # last. After [:, only :] makes a name, and the colon may be the same.
    for first, last, negated in itertools.product(["", "]", "-"], ["", "-"], "^ "):
        for written in itertools.permutations(MEMBERS, 2):
            inside = f"{first}{''.join(written)}{last}"
            if inside.startswith("^") and negated == " ":
                continue
            if inside.endswith("[:"):
                continue
            held = {*first, *last, *"".join(MEMBERS[each] for each in written)}
            pattern = f"[{negated.strip()}{inside}]"
            compiled = regex.engine(f"{pattern}+", NO_FLAGS)
            others = {*map(chr, range(128)), "é", "ê"} - held
            matched, not_matched = (others, held) if negated == "^" else (held, others)
            assert compiled.sub("", "".join(matched)) == "", pattern
            text = "".join(not_matched)
            assert compiled.sub("", text) == text, pattern


def test_braces_are_a_count_only_where_a_count_is_in_them():
    for least, most in itertools.product(["", "0", "2", "02"], ["", "3"]):
        braces = f"{{{least},{most}}}"
        compiled = regex.engine(f"a{braces}", NO_FLAGS)
        if least in ("0", "2"):
            assert compiled.sub("", "aaa") == "", braces
        else:
            assert compiled.sub("", f"aaa{braces}") == "aa", braces


def test_what_is_written_after_a_pattern_changes_nothing():
    for pattern, i, m in itertools.product(["a", "^a", "a$"], *[[False, True]] * 2):
        flags = RegexFlags(case_insensitive=i, multiline=m)
        for text in ["a", "A", "b\na", "a\nb"]:
            plain = regex.engine(pattern, NO_FLAGS).search(text)
            flagged = regex.engine(pattern, flags).search(text)
            assert (flagged is None) == (plain is None), (pattern, flags, text)


def test_a_pattern_that_is_not_read_says_so_at_once():
    for pattern in UNREAD:
        with pytest.raises(regex.Unread) as raised:
            regex.engine(pattern, NO_FLAGS)
        assert f"/{pattern}/" in str(raised.value)


def test_a_refused_pattern_fails_however_it_is_matched():
    failing = regex.engine(r"(a)\1", NO_FLAGS)
    for match in [
        lambda: failing.search("aa"),
        lambda: failing.finditer("aa"),
        lambda: failing.sub("_", "aa"),
        lambda: failing.split("aa"),
    ]:
        with pytest.raises(jsonata.JException):
            match()


def test_a_class_and_its_opposite_share_out_the_characters_as_ascii():
    for name, members in ASCII_CLASSES.items():
        for in_brackets in (False, True):
            written = [
                regex.python_pattern(rf"[\{each}]" if in_brackets else rf"\{each}")
                for each in (name, name.upper())
            ]
            inside, outside = map(re.compile, written)
            for character in CHARACTERS:
                assert bool(inside.fullmatch(character)) == (character in members)
                assert bool(outside.fullmatch(character)) == (character not in members)


def test_a_character_is_named_by_its_code_in_every_way_of_writing_it():
    for code in range(1, 0o400):
        ways = [rf"\x{code:02x}", rf"\x{{{code:X}}}", "\\" + f"0{code:02o}"[-3:]]
        for way in ways if code < 0o100 else ways[:2]:
            assert regex.character(way) == chr(code), way


def test_the_pieces_of_a_pattern_that_means_the_same_in_re_are_its_own():
    atoms = ["a", "é", ".", "^", "[ab]", "[^a-c]", "(b)", "(?:b|c)", "|", r"\."]
    for parts in itertools.product(atoms, ["", "+", "*?", "{2}", "{1,}"], atoms):
        if parts[0] in "^|" and parts[1]:
            continue
        pattern = "".join(parts)
        assert regex.python_pattern(pattern) == pattern
        assert "".join(regex.translated(pattern)) == pattern


def test_a_problem_is_told_for_what_step_functions_reads_otherwise_or_fails_on():
    for i, m in itertools.product([False, True], repeat=2):
        flags = RegexFlags(case_insensitive=i, multiline=m)
        letters = "i" * i + "m" * m
        for pattern, _, given in MEASURED:
            told = regex.problem(pattern, flags)
            if given is None:
                assert told is not None and f"/{pattern}/" in told and "RE2" in told
            else:
                assert (told is None) == (not letters), pattern
                assert told is None or told.endswith(f": /(?{letters}){pattern}/")
        for pattern in REFUSED:
            told = regex.problem(pattern, flags)
            assert told is not None and f"/{pattern}/" in told and "RE2" in told
        for pattern in UNREAD:
            assert (regex.problem(pattern, flags) is None) == (not letters), pattern


def test_code_is_misread_where_its_first_regular_expression_with_a_problem_is():
    fine = ["/a/", "/[/]i/", "/a$/", r"/\p{L}/"]
    wrong = {"/a/i": "(?i)", "/b$/m": "(?m)", "/c/im": "(?im)", "/d(?=e)/": "RE2"}
    around = ["$contains($s, {})", "$replace($s, {}, '')", "[1/2/3, $match($s, {})]"]
    for form in around:
        for one, other in itertools.product([*fine, *wrong], repeat=2):
            code = f"{form.format(one)} & {form.format(other)}"
            told = regex.misread(code)
            says = next((wrong[each] for each in (one, other) if each in wrong), None)
            assert (told is None) == (says is None), code
            assert says is None or (told is not None and says in told), code
    # Not regular expressions: a string, a comment, a division, no JSONata.
    for code in ["'/a/i'", "$s /* /a/i */", "$i/2/i", "$x(", "/a/i $", "", "/* /a/i"]:
        assert regex.misread(code) is None, code
