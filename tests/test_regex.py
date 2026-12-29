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
# A pattern that can match nothing, a text, and its matches there, or None where
# Step Functions fails to find them.
REPEATED = [
    ("a*", "ab", None),
    ("a*", "ba", None),
    ("a*", "", [""]),
    ("b*", "ab", None),
    ("(a|b)*", "ab", ["ab"]),
    ("(a|b)*", "", [""]),
    ("|a", "ab", None),
    ("a?", "b", None),
    ("a?", "aab", None),
    ("(?:)", "ab", None),
    ("^", "ab", None),
    ("^", "", [""]),
    ("$", "ab", [""]),
    (r"\b", "b", None),
    ("b*$", "abb", ["bb"]),
    ("a*(X|$)", "aXa", ["aX", "a"]),
    ("a|$", "ab", None),
    ("b|$", "ab", ["b"]),
    ("b|$", "aba", None),
    ("^a", "aa", ["a"]),
    (r"\ba", "aab", ["a"]),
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


@pytest.mark.parametrize(("pattern", "text", "given"), REPEATED)
def test_the_matches_in_a_text_are_those_step_functions_finds(pattern, text, given):
    compiled = regex.engine(pattern, NO_FLAGS)
    # Whether there is a match at all is told even where finding all fails.
    assert compiled.search(text) is not None
    if given is None:
        for match in [
            lambda: list(compiled.finditer(text)),
            lambda: compiled.sub("_", text),
            lambda: compiled.split(text),
        ]:
            with pytest.raises(jsonata.JException):
                match()
    else:
        assert [match[0] for match in compiled.finditer(text)] == given


def test_matches_and_what_is_apart_from_them_make_up_the_text():
    patterns = ["a", "b+", "(a)(b)?", "a|$", "$", "b*$", "(a|b|c)*", "c"]
    for pattern in patterns:
        compiled = re.compile(pattern)
        for size in range(5):
            for text in map("".join, itertools.product("abc", repeat=size)):
                try:
                    found = list(regex.matches(compiled, text))
                except jsonata.JException:
                    assert compiled.fullmatch("") is not None
                    continue
                between = regex.apart(text, found)
                assert len(between) == len(found) + 1
                pieces = itertools.zip_longest(between, (m[0] for m in found))
                assert "".join(p for pair in pieces for p in pair if p) == text
                if compiled.fullmatch("") is None:
                    spans = [match.span() for match in compiled.finditer(text)]
                    assert [match.span() for match in found] == spans


def test_a_replacement_reads_the_groups_and_a_count_leaves_the_rest():
    compiled = regex.engine("(a)|(b)", NO_FLAGS)
    assert compiled.sub(r"[\1\2]", "cab") == "c[a][b]"
    assert compiled.sub(lambda match: match[0].upper(), "cab") == "cAB"
    assert compiled.sub("_", "cab", 1) == "c_b"
    # What a group matched is not among the parts.
    assert compiled.split("cacbc") == ["c", "c", "c"]
    assert compiled.split("cacbc", 1) == ["c", "cbc"]


def test_no_match_is_looked_for_beyond_the_one_after_those_asked_for():
    # An a at a time, and then nothing, which fails.
    for size, count in itertools.product(range(1, 5), range(6)):
        compiled = regex.engine("a|$", NO_FLAGS)
        text = "a" * size + "b"
        given = "_" * count + text[count:]
        if 0 < count < size:
            assert compiled.sub("_", text, count) == given
            assert compiled.split(text, count) == [""] * count + [text[count:]]
        else:
            for match in [
                lambda c=compiled, t=text, n=count: c.sub("_", t, n),
                lambda c=compiled, t=text, n=count: c.split(t, n),
            ]:
                with pytest.raises(jsonata.JException):
                    match()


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


# What may be in brackets, each with the characters it holds, by the syntax of
# RE2: a [ in them opens nothing, a hyphen after a range is itself.
HELD = {
    "a": {"a"},
    "é": {"é"},
    "\U0001f600": {"\U0001f600"},
    "[": {"["},
    "[a": {"[", "a"},
    "a^": {"a", "^"},
    ".*$|(": {".", "*", "$", "|", "("},
    r"\]": {"]"},
    r"\\": {"\\"},
    r"\^": {"^"},
    r"\n": {"\n"},
    r"\x{1F600}": {"\U0001f600"},
    "a-c": {"a", "b", "c"},
    "a-c-e": {"a", "b", "c", "-", "e"},
    r"\x61-\x63": {"a", "b", "c"},
    **{rf"\{name}": members for name, members in ASCII_CLASSES.items()},
    **{
        rf"\{name.upper()}": {*CHARACTERS} - members
        for name, members in ASCII_CLASSES.items()
    },
}


def test_brackets_end_at_the_first_closing_one_that_is_no_character():
    """What is before them and after them is not theirs, a ] included."""
    for (first, one), (second, other), negated, before, after in itertools.product(
        [("", set()), ("]", {"]"}), ("-", {"-"})],
        HELD.items(),
        ["", "^"],
        ["", "[a]", "é"],
        ["", "]", "a]", "[b]", "+"],
    ):
        inside = f"{negated}{first}{second}"
        pattern = f"{before}[{inside}]{after}"
        start = len(before) + 1
        written, end = regex.brackets(pattern, start)
        assert pattern[end:] == after, pattern
        compiled = re.compile(written)
        held = one | other
        for character in CHARACTERS:
            matched = compiled.fullmatch(character) is not None
            assert matched == ((character in held) == (not negated)), pattern


def test_brackets_that_are_never_closed_or_hold_no_member_are_refused():
    names = ["alnum", "alpha", "ascii", "blank", "cntrl", "digit", "graph", "lower"]
    names += ["print", "punct", "space", "upper", "word", "xdigit"]
    for before, negated in itertools.product(["", "a", "]"], ["", "^"]):
        opened = f"{before}[{negated}"
        for inside in ["", "]", "a", "[a", "a-", r"\]", "\\", "[:alpha:]"[:-1]]:
            with pytest.raises(regex.Refused):
                regex.brackets(opened + inside, len(before) + 1)
        for inside in ["c-a", r"\q", r"a-\w", "[:none:]", "[:Alpha:]", "[::]"]:
            with pytest.raises(regex.Refused):
                regex.brackets(f"{opened}{inside}]", len(before) + 1)
        # RE2 has these, and they are not read here.
        for inside in [r"\pN", r"\P{Greek}", *(f"[:{name}:]" for name in names)]:
            with pytest.raises(regex.Unread):
                regex.brackets(f"{opened}{inside}]", len(before) + 1)
            with pytest.raises(regex.Unread):
                regex.brackets(
                    f"{opened}{inside.replace('[:', '[:^')}]", len(before) + 1
                )


def test_the_match_after_the_last_asked_for_is_looked_for_and_not_given():
    for size, count in itertools.product(range(5), range(6)):
        found = [*re.finditer("a", "a" * size)]
        left = iter(found)
        given = regex.first(left, count)
        assert given == (found[:count] if count else found)
        # All of them are looked for where count is 0.
        assert [*left] == (found[count + 1 :] if count else [])


def test_a_failing_pattern_says_why():
    for reason in ["", "/é(?=a)/: (?=a is not in it"]:
        with pytest.raises(jsonata.JException) as raised:
            regex.Failing(reason).fail()
        assert reason in str(raised.value)
