"""The regular expressions of Step Functions, read by Python's re.

Step Functions takes the syntax of RE2, and ignores the i and m written after a
regular expression (measured on 2026-12-29)."""

import itertools
import re
from collections.abc import Sequence
from itertools import pairwise

from jsonata.parser import Parser
from jsonata.regex_engine import CompiledPattern, RegexFlags

from sfnx.syntax_logic import UNREADABLE, readable

# What a class of characters is, inside the brackets of another.
CLASSES = {
    "d": "0-9",
    "D": "\\x00-/:-\\U0010ffff",
    "s": "\\t\\n\\f\\r ",
    "S": "\\x00-\\x08\\x0b\\x0e-\\x1f!-\\U0010ffff",
    "w": "0-9A-Za-z_",
    "W": "\\x00-/:-@\\[-\\^`{-\\U0010ffff",
}
# The names a class may have in brackets of its own, as in [[:alpha:]].
NAMES = frozenset(
    [
        "alnum",
        "alpha",
        "ascii",
        "blank",
        "cntrl",
        "digit",
        "graph",
        "lower",
        "print",
        "punct",
        "space",
        "upper",
        "word",
        "xdigit",
    ]
)
# The escapes that are not of a class, outside brackets.
ANCHORS = {"A": "\\A", "z": "\\Z", "b": "(?a:\\b)", "B": "(?a:(?!\\b))"}
CONTROLS = {"a": "\a", "f": "\f", "t": "\t", "n": "\n", "r": "\r", "v": "\v"}
LAST_CODE_POINT = 0x10FFFF
MOST_REPEATS = 1000
# The ways to write a character that are the same inside brackets and outside.
ESCAPE = (
    r"\\(?:x\{[0-9A-Fa-f]+\}|x[0-9A-Fa-f]{2}|0[0-7]{0,2}|[1-7][0-7]{1,2}|[^dDsSwWpP])"
)
# A number with a zero before it is no count, and the braces are characters.
COUNT = r"0|[1-9][0-9]*"
TOKEN = re.compile(
    r"\\Q(?P<quoted>.*?)(?:\\E|\Z)"
    r"|\\(?P<anchor>[AzbB])"
    r"|\\(?P<class>[dDsSwW])"
    r"|\\(?P<property>[pP])"
    rf"|(?P<escape>{ESCAPE})"
    r"|(?P<named>\(\?P?<(?P<name>[0-9A-Za-z_]+)>)"
    r"|(?P<flags>\(\?(?P<on>[A-Za-z]*)(?:-(?P<off>[A-Za-z]+))?(?P<end>[:)]))"
    r"|(?P<extension>\(\?)"
    rf"|(?P<repeat>(?:[*+?]|\{{(?P<least>{COUNT})(?:,(?P<most>{COUNT})?)?\}})\??)"
    r"|(?P<other>.)",
    re.DOTALL,
)
# What is in brackets: a class, or a character and, after a hyphen that is not
# the last of the brackets, the last one of a range. The colon of [:] is both the
# first and the last of a name.
MEMBER = re.compile(
    r"\[(?P<posix>:(?:.*?:)?)\]"
    r"|\\(?P<class>[dDsSwW])"
    r"|\\(?P<property>[pP])"
    rf"|(?P<low>{ESCAPE}|[^\\])(?:-(?P<high>\\[dDsSwWpP]|{ESCAPE}|[^\\\]]))?",
    re.DOTALL,
)


class Refused(ValueError):
    """A regular expression Step Functions fails on."""


class Unread(ValueError):
    """A regular expression Step Functions takes and this module does not."""


class EmptyMatch(ValueError):
    """An empty match after another, which fails the expression."""

    def __init__(self, position: int) -> None:
        super().__init__("the regular expression matches nothing")
        self.position = position


def compiled(pattern: str) -> re.Pattern[str] | Refused | Unread:
    """A regular expression as Python's re matches what Step Functions does
    with it, or why it does not."""
    written = python_pattern(pattern)
    if isinstance(written, Refused):
        return Refused(f"/{pattern}/: {written}")
    if isinstance(written, Unread):
        return Unread(f"/{pattern}/: {written}")
    try:
        return re.compile(written)
    except (re.error, OverflowError, RecursionError) as exc:
        return Unread(f"/{pattern}/: {exc}")


def matches(
    found: re.Pattern[str], text: str, count: int = 0
) -> list[re.Match[str]] | EmptyMatch:
    """The matches in a text, as many as count, or every one where it is 0.
    None is looked for after one that reaches the end of the text, and an empty
    one after another fails, the one after the last of count too."""
    listed: list[re.Match[str]] = []
    match = following(found, text, None)
    while match and not 0 < count < len(listed):
        if isinstance(match, EmptyMatch):
            return match
        listed.append(match)
        match = following(found, text, match)
    return listed[:count] if count > 0 else listed


def following(
    found: re.Pattern[str], text: str, last: re.Match[str] | None
) -> re.Match[str] | EmptyMatch | None:
    """The match in a text after the last one, or the first."""
    if last is None:
        return found.search(text)
    at = last.end()
    match = found.search(text, at) if at < len(text) else None
    return EmptyMatch(at) if match and not match[0] else match


def replaced(text: str, found: Sequence[re.Match[str]], given: Sequence[str]) -> str:
    """A text with what is given in the place of each match."""
    pieces = apart(text, found)
    return "".join(
        piece
        for pair in itertools.zip_longest(pieces, given[: len(found)], fillvalue="")
        for piece in pair
    )


def apart(text: str, found: Sequence[re.Match[str]]) -> list[str]:
    """What is before, between and after the matches in a text."""
    places = [0, *(at for match in found for at in match.span()), len(text)]
    return [text[start:end] for start, end in list(pairwise(places))[::2]]


def misread(code: str) -> str | None:
    """What is wrong with the first regular expression in JSONata that Step
    Functions fails on or reads otherwise than it is written, and what to write
    instead. None where there is none, or where the code cannot be read."""
    problems = (problem(pattern, flags) for pattern, flags in expressions_in(code))
    return next((told for told in problems if told is not None), None)


def expressions_in(code: str) -> list[tuple[str, RegexFlags]]:
    """Each regular expression in JSONata, in order, with what is written after
    it. None of them where the code cannot be read."""
    found: list[tuple[str, RegexFlags]] = []

    def noted(pattern: str, flags: RegexFlags) -> CompiledPattern:
        found.append((pattern, flags))
        return re.compile("")

    try:
        Parser().parse(readable(code), noted)
    except UNREADABLE:
        return []
    return found


def problem(pattern: str, flags: RegexFlags) -> str | None:
    """What is wrong with a regular expression in Step Functions, and what to
    write instead, or None where it is read as it is written."""
    written = python_pattern(pattern)
    if isinstance(written, Refused):
        return (
            f"Step Functions fails when it matches /{pattern}/, as it takes the "
            f"syntax of RE2 and {written}; write the expression without that"
        )
    letters = "i" * flags.case_insensitive + "m" * flags.multiline
    if letters:
        return (
            f"Step Functions ignores the {letters} after /{pattern}/; write "
            f"it inside: /(?{letters}){pattern}/"
        )
    return None


def python_pattern(pattern: str) -> str | Refused | Unread:
    """The pattern of re that matches what a pattern does in Step Functions."""
    pieces: list[str] = []
    # Whether what is before a token is there to be repeated, and not a repeat.
    multiline = repeatable = False
    names: set[str] = set()
    opened = at = 0
    while token := TOKEN.match(pattern, at):
        text, at = token[0], token.end()
        if token["quoted"] is not None:
            if not token["quoted"]:
                return Unread(f"{text} is not supported")
            pieces.append(re.escape(token["quoted"]))
        elif token["anchor"]:
            pieces.append(ANCHORS[token["anchor"]])
        elif token["class"]:
            pieces.append(f"[{CLASSES[token['class']]}]")
        elif token["property"]:
            return Unread(f"{text} is not supported")
        elif token["escape"]:
            named = character(text)
            if isinstance(named, Refused):
                return named
            pieces.append(re.escape(named))
        elif token["named"]:
            if token["name"] in names:
                return Refused(f"the group {token['name']} is there twice")
            names.add(token["name"])
            opened += 1
            # Nothing reads the name, and re does not take one such as 1x.
            pieces.append("(")
        elif token["flags"]:
            on, off = token["on"], token["off"] or ""
            if set(on + off) - set("imsU"):
                return Refused(f"{text} is not in it")
            if token["end"] == ")" and token.start() == 0 and not off and "U" not in on:
                multiline = "m" in on
            elif token["end"] == ")" or set(on + off) & set("mU"):
                return Unread(f"{text} is not supported here")
            else:
                opened += 1
            pieces.append(text)
        elif token["extension"]:
            return Refused(f"{pattern[token.start() :][:4]} is not in it")
        elif token["repeat"]:
            least = token["least"] or "0"
            most = token["most"] or least
            if not repeatable or not in_order(least, most):
                return Refused(f"{text} is not in it there")
            pieces.append(text)
        elif text == "[":
            read = brackets(pattern, at)
            if not isinstance(read, tuple):
                return read
            pieces.append(read[0])
            at = read[1]
        elif text == "\\":
            return Refused("a \\ is not in it at the end")
        elif text == "$" and not multiline:
            pieces.append("\\Z")
        else:
            opened += {"(": 1, ")": -1}.get(text, 0)
            if opened < 0:
                return Refused("a ) is not in it without a ( before it")
            # What is no repeat is the character itself, as in {,2}.
            pieces.append("\\{" if text == "{" else text)
        opens = token["named"] or token["flags"] or text in ("(", "|")
        repeatable = not opens and token["repeat"] is None
    if opened:
        return Refused("a ( is not in it without a ) after it")
    return "".join(pieces)


def in_order(least: str, most: str) -> bool:
    """Whether the counts of a repeat, written in digits, are in order and
    within what Step Functions repeats."""
    if not (least.isdecimal() and most.isdecimal()):
        return False
    if len(most) > len(str(MOST_REPEATS)) or len(least) > len(most):
        return False
    return int(least) <= int(most) <= MOST_REPEATS


def brackets(pattern: str, start: int) -> tuple[str, int] | Refused | Unread:
    """The class of characters in the brackets that open before start, as re
    writes it, and where the pattern goes on after them. A ] that comes first
    is a character of the class."""
    start = min(max(start, 0), len(pattern))
    negated = pattern.startswith("^", start)
    at = first = start + negated
    written = ["[^" if negated else "["]
    while at == first or not pattern.startswith("]", at):
        member = MEMBER.match(pattern, at)
        if member is None:
            return Refused("a [ is not in it without a ] after it")
        text, at = member[0], member.end()
        if member["posix"] is not None:
            if member["posix"][1:-1].removeprefix("^") not in NAMES:
                return Refused(f"{text} is not in it")
            return Unread(f"{text} is not supported")
        if member["property"]:
            return Unread(f"{text} is not supported")
        if member["class"]:
            written.append(CLASSES[member["class"]])
            continue
        ends = []
        for end in member.group("low", "high"):
            named = character(end or "")
            if isinstance(named, Refused):
                return named
            ends += [named] if named else []
        if ends != sorted(ends):
            return Refused(f"the range {text} is not in it")
        # re warns of what may become an operation on sets, such as &&.
        written.append("-".join(map(re.escape, ends)))
    return "".join([*written, "]"]), at + 1


def character(text: str) -> str | Refused:
    """The character that text is, or names after a backslash: by its code, as
    \\x{e9}, \\xe9, \\0 and \\12 do, or by itself where it is neither an ASCII
    letter nor a digit."""
    name = text.removeprefix("\\")
    if name in ("", text):
        return text
    if name in CONTROLS:
        return CONTROLS[name]
    if len(name) == 1 and name != "0" and name.isascii() and name.isalnum():
        return Refused(f"{text} is not in it")
    if name[0] not in "x01234567":
        return name
    digits, base = (name[1:].strip("{}"), 16) if name[0] == "x" else (name, 8)
    code = LAST_CODE_POINT + 1
    if re.fullmatch("[0-7]+" if base == 8 else "[0-9A-Fa-f]+", digits):
        code = int(digits, base)
    if code > LAST_CODE_POINT:
        return Refused(f"{text} is not in it")
    return chr(code)
