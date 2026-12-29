"""The regular expressions of Step Functions, read by Python's re.

Step Functions takes the syntax of RE2, and ignores the i and m written after a
regular expression (measured on 2026-12-29)."""

import itertools
import re
from collections.abc import Callable, Iterator, Sequence
from typing import NoReturn

import jsonata
from jsonata.parser import Parser
from jsonata.regex_engine import CompiledPattern, RegexFlags

from sfnx.syntax import readable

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


def engine(pattern: str, flags: RegexFlags) -> CompiledPattern:
    """What jsonata-python matches a regular expression with. One that Step
    Functions refuses fails when it is matched, not when it is read."""
    try:
        return Matching(re.compile(python_pattern(pattern)))
    except Refused as exc:
        return Failing(f"/{pattern}/: {exc}")
    except (Unread, re.error) as exc:
        raise Unread(f"/{pattern}/: {exc}") from exc


class Matching:
    """A pattern with the matches Step Functions finds in a text."""

    def __init__(self, compiled: re.Pattern[str]) -> None:
        self.compiled = compiled

    def search(self, string: str) -> re.Match[str] | None:
        return self.compiled.search(string)

    def finditer(self, string: str) -> Iterator[re.Match[str]]:
        return matches(self.compiled, string)

    def sub(
        self, repl: str | Callable[[re.Match[str]], str], string: str, count: int = 0
    ) -> str:
        found = first(matches(self.compiled, string), count)
        given = [m.expand(repl) if isinstance(repl, str) else repl(m) for m in found]
        pairs = zip(apart(string, found), [*given, ""], strict=True)
        return "".join(piece for pair in pairs for piece in pair)

    def split(self, string: str, maxsplit: int = 0) -> list[str]:
        return apart(string, first(matches(self.compiled, string), maxsplit))


def matches(compiled: re.Pattern[str], text: str) -> Iterator[re.Match[str]]:
    """The matches in a text. None is looked for after one that reaches the end
    of the text, and an empty one after another fails."""
    at = 0
    match = compiled.search(text)
    while match:
        yield match
        at = match.end()
        match = compiled.search(text, at) if at < len(text) else None
        if match and not match[0]:
            raise jsonata.JException("the regular expression matches nothing", at)


def first(found: Iterator[re.Match[str]], count: int) -> list[re.Match[str]]:
    """As many matches as count, or every one where it is 0. The one after them
    is looked for too, and may fail."""
    if not count:
        return list(found)
    return list(itertools.islice(found, count + 1))[:count]


def apart(text: str, found: Sequence[re.Match[str]]) -> list[str]:
    """What is before, between and after the matches in a text."""
    starts = [0, *(match.end() for match in found)]
    ends = [*(match.start() for match in found), len(text)]
    return [text[start:end] for start, end in zip(starts, ends, strict=True)]


class Failing:
    """A pattern that fails the expression as soon as it is matched."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def fail(self) -> NoReturn:
        raise jsonata.JException(self.reason, -1)

    def search(self, string: str) -> NoReturn:
        self.fail()

    def finditer(self, string: str) -> NoReturn:
        self.fail()

    def sub(self, repl: object, string: str, count: int = 0) -> NoReturn:
        self.fail()

    def split(self, string: str, maxsplit: int = 0) -> NoReturn:
        self.fail()


def misread(code: str) -> str | None:
    """What is wrong with the first regular expression in JSONata that Step
    Functions fails on or reads otherwise than it is written, and what to write
    instead. None where there is none, or where the code cannot be read."""
    found: list[tuple[str, RegexFlags]] = []

    def noted(pattern: str, flags: RegexFlags) -> CompiledPattern:
        found.append((pattern, flags))
        return re.compile("")

    try:
        Parser().parse(readable(code), noted)
    except (jsonata.JException, IndexError):
        return None
    problems = (problem(pattern, flags) for pattern, flags in found)
    return next((told for told in problems if told is not None), None)


def problem(pattern: str, flags: RegexFlags) -> str | None:
    """What is wrong with a regular expression in Step Functions, and what to
    write instead, or None where it is read as it is written."""
    try:
        python_pattern(pattern)
    except Refused as exc:
        return (
            f"Step Functions fails when it matches /{pattern}/, as it takes the "
            f"syntax of RE2 and {exc}; write the expression without that"
        )
    except Unread:
        pass
    letters = "i" * flags.case_insensitive + "m" * flags.multiline
    if letters:
        return (
            f"Step Functions ignores the {letters} after /{pattern}/; write "
            f"it inside: /(?{letters}){pattern}/"
        )
    return None


def python_pattern(pattern: str) -> str:
    """The pattern of re that matches what a pattern does in Step Functions."""
    return "".join(translated(pattern))


def translated(pattern: str) -> Iterator[str]:
    """The pieces of a pattern, as re writes them."""
    # Whether what is before a token is there to be repeated, and not a repeat.
    multiline = repeatable = False
    names: set[str] = set()
    opened = at = 0
    while token := TOKEN.match(pattern, at):
        text, at = token[0], token.end()
        if token["quoted"] is not None:
            if not token["quoted"]:
                raise Unread(f"{text} is not supported")
            yield re.escape(token["quoted"])
        elif token["anchor"]:
            yield ANCHORS[token["anchor"]]
        elif token["class"]:
            yield f"[{CLASSES[token['class']]}]"
        elif token["property"]:
            raise Unread(f"{text} is not supported")
        elif token["escape"]:
            yield re.escape(character(text))
        elif token["named"]:
            if token["name"] in names:
                raise Refused(f"the group {token['name']} is there twice")
            names.add(token["name"])
            opened += 1
            # Nothing reads the name, and re does not take one such as 1x.
            yield "("
        elif token["flags"]:
            on, off = token["on"], token["off"] or ""
            if set(on + off) - set("imsU"):
                raise Refused(f"{text} is not in it")
            if token["end"] == ")" and token.start() == 0 and not off and "U" not in on:
                multiline = "m" in on
            elif token["end"] == ")" or set(on + off) & set("mU"):
                raise Unread(f"{text} is not supported here")
            else:
                opened += 1
            yield text
        elif token["extension"]:
            raise Refused(f"{pattern[token.start() :][:4]} is not in it")
        elif token["repeat"]:
            least, most = token["least"] or 0, token["most"] or token["least"] or 0
            if not repeatable or not int(least) <= int(most) <= MOST_REPEATS:
                raise Refused(f"{text} is not in it there")
            yield text
        elif text == "[":
            written, at = brackets(pattern, at)
            yield written
        elif text == "\\":
            raise Refused("a \\ is not in it at the end")
        elif text == "$" and not multiline:
            yield "\\Z"
        else:
            opened += {"(": 1, ")": -1}.get(text, 0)
            if opened < 0:
                raise Refused("a ) is not in it without a ( before it")
            # What is no repeat is the character itself, as in {,2}.
            yield "\\{" if text == "{" else text
        opens = token["named"] or token["flags"] or text in ("(", "|")
        repeatable = not opens and token["repeat"] is None
    if opened:
        raise Refused("a ( is not in it without a ) after it")


def brackets(pattern: str, start: int) -> tuple[str, int]:
    """The class of characters in the brackets that open before start, as re
    writes it, and where the pattern goes on after them. A ] that comes first
    is a character of the class."""
    negated = pattern.startswith("^", start)
    at = first = start + negated
    written = ["[^" if negated else "["]
    while at == first or not pattern.startswith("]", at):
        member = MEMBER.match(pattern, at)
        if member is None:
            raise Refused("a [ is not in it without a ] after it")
        text, at = member[0], member.end()
        if member["posix"] is not None:
            if member["posix"][1:-1].removeprefix("^") not in NAMES:
                raise Refused(f"{text} is not in it")
            raise Unread(f"{text} is not supported")
        if member["property"]:
            raise Unread(f"{text} is not supported")
        if member["class"]:
            written.append(CLASSES[member["class"]])
            continue
        ends = [character(end) for end in member.group("low", "high") if end]
        if ends != sorted(ends):
            raise Refused(f"the range {text} is not in it")
        # re warns of what may become an operation on sets, such as &&.
        written.append("-".join(map(re.escape, ends)))
    return "".join([*written, "]"]), at + 1


def character(text: str) -> str:
    """The character that text is, or names after a backslash: by its code, as
    \\x{e9}, \\xe9, \\0 and \\12 do, or by itself where it is neither an ASCII
    letter nor a digit."""
    if not text.startswith("\\"):
        return text
    name = text[1:]
    if name in CONTROLS:
        return CONTROLS[name]
    if len(name) == 1 and name != "0" and name.isascii() and name.isalnum():
        raise Refused(f"{text} is not in it")
    if name[0] not in "x01234567":
        return name
    code = int(name[1:].strip("{}"), 16) if name[0] == "x" else int(name, 8)
    if code > LAST_CODE_POINT:
        raise Refused(f"{text} is not in it")
    return chr(code)
