"""Regular expressions as sfnx.testing runs a definition with them, against what
Step Functions gave for each (TestState; measured on 2026-12-29)."""

import pytest

from sfnx.testing import run

# A pattern, a text, and the text with each match written as _.
MEASURED = [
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
    (r"a$|b", "ab", "a_"),
    (r"\s$", "a\n", "a_"),
    (r"[$]", "a$", "a_"),
    (r"\$", "a$", "a_"),
    (r"a\B", "a\xe9", "a\xe9"),
    (r"\x61", "a1", "_1"),
    (r"a??b", "ab", "_"),
    (r"(?:a)+", "aa1", "_1"),
    (r"\\", "a\\b", "a_b"),
    (r"\t", "tab\t", "tab_"),
    (r"[\^]", "^a", "_a"),
    (r"\w+", "\xe91", "\xe9_"),
    (r"\_", "a_b", "a_b"),
    (r"\12", "a\nb", "a_b"),
    (r"[\s\S]", "a\x0b\n", "___"),
    (r"[\D\s]", "a \uff11", "___"),
    (r"(?i)[k]", "\u212a", "_"),
    (r"(?i)\w", "\u017f", "_"),
    (r"(?i)[\w]", "\u017f", "_"),
    (r"\é", "\xe9", "_"),
    (r"[&&]", "a&b", "a_b"),
    (r"a{x}", "a{x}", "_"),
    (r"(?i)b|d", "aBcD", "a_c_"),
    (r"(?i-s:A)", "a", "_"),
    (r"a\.b", "a.b", "_"),
    (r"[a\-]", "a-b", "__b"),
    (r"\#", "a#b", "a_b"),
    (r"\x{e9}", "\xe9", "_"),
    (r"\xe9", "\xe9", "_"),
    (r"a{0}b?a", "a", "_"),
    (r"a+", "", ""),
]
# A pattern, and a text it fails with.
FAILING = [
    (r"a(?=b)", "ab"),
    (r"(a)\1", "aa"),
    (r"(?<=a)b", "ab"),
    (r"b\Z", "ab"),
    (r"\h", "a b"),
    (r"a++", "aab"),
    (r"(?>a)b", "ab"),
    (r"(?!b)a", "ab"),
    (r"(?x) a b", "ab"),
    (r"\u0061", "a1"),
    (r"\R", "a b"),
    (r"a*+b", "aab"),
    (r"(?#c)a", "ab"),
    (r"[\b]", "a\x08b"),
    (r"a{1001}", "a"),
    (r"a{2}{3}", "aaaaaaa"),
    (r"a**", "aa"),
    (r"a\E", "ab"),
    (r"\e", "a"),
    (r"(?<x>a)(?<x>a)", "aa"),
    (r"(?<x>a)\k<x>", "ab"),
    (r"a(?=b)|b", "ab"),
]
# A pattern that can match nothing, a text, and its matches there.
REPEATED = [
    ("a*", "", [""]),
    ("(a|b)*", "ab", ["ab"]),
    ("(a|b)*", "", [""]),
    ("^", "", [""]),
    ("$", "ab", [""]),
    ("b*$", "abb", ["bb"]),
    ("a*(X|$)", "aXa", ["aX", "a"]),
    ("b|$", "ab", ["b"]),
    ("^a", "aa", ["a"]),
    (r"\ba", "aab", ["a"]),
]
# A pattern, and a text where an empty match after another fails.
EMPTY = [
    ("a*", "ab"),
    ("a*", "ba"),
    ("b*", "ab"),
    ("|a", "ab"),
    ("a?", "b"),
    ("a?", "aab"),
    ("(?:)", "ab"),
    ("^", "ab"),
    (r"\b", "b"),
    ("a|$", "ab"),
    ("b|$", "aba"),
]


def machine(code: str) -> dict[str, object]:
    """A definition that gives what an expression does."""
    states = {"s": {"Type": "Succeed", "Output": "{% " + code + " %}"}}
    return {"QueryLanguage": "JSONata", "StartAt": "s", "States": states}


@pytest.mark.parametrize(("pattern", "text", "given"), MEASURED)
def test_a_pattern_matches_what_it_does_in_step_functions(pattern, text, given):
    ran = run(machine(f"$replace($states.input, /{pattern}/, '_')"), text)
    assert ran.output == given


@pytest.mark.parametrize(("pattern", "text", "given"), REPEATED)
def test_the_matches_in_a_text_are_those_step_functions_finds(pattern, text, given):
    ran = run(machine(f"[$match($states.input, /{pattern}/).match]"), text)
    assert ran.output == given


@pytest.mark.parametrize(("pattern", "text"), [*FAILING, *EMPTY])
def test_a_pattern_fails_where_it_does_in_step_functions(pattern, text):
    ran = run(machine(f"$match($states.input, /{pattern}/)"), text)
    assert ran.error == "States.QueryEvaluationError"
