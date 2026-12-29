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
# The escapes that are not of a class, outside brackets.
ANCHORS = {"A": "\\A", "z": "\\Z", "b": "(?a:\\b)", "B": "(?a:(?!\\b))"}
CONTROLS = "aftnrv"
MOST_REPEATS = 1000
TOKEN = re.compile(
    r"\\Q(?P<quoted>.*?)(?:\\E|\Z)"
    r"|\\(?P<code>x\{[0-9A-Fa-f]+\}|x[0-9A-Fa-f]{2}|0[0-7]{0,2}|[1-7][0-7]{1,2})"
    r"|\\(?P<property>[pPC])"
    r"|\\(?P<escaped>.)"
    r"|(?P<named>\(\?P?<(?P<name>\w+)>)"
    r"|(?P<flags>\(\?(?P<on>[A-Za-z]*)(?:-(?P<off>[A-Za-z]+))?(?P<end>[:)]))"
    r"|(?P<extension>\(\?)"
    r"|(?P<repeat>(?:[*+?]|\{(?P<least>\d+)(?:,(?P<most>\d*))?\})\??)"
    r"|(?P<posix>\[:)"
    r"|(?P<other>.)",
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
    in_class = multiline = repeated = False
    names: set[str] = set()
    for token in TOKEN.finditer(pattern):
        text = token[0]
        if token["quoted"] is not None:
            yield re.escape(token["quoted"])
        elif token["code"] is not None:
            yield re.escape(chr(code_point(token["code"])))
        elif token["property"]:
            raise Unread(f"{text} is not supported")
        elif token["escaped"]:
            yield escaped(token["escaped"], in_class)
        elif in_class:
            if token["posix"]:
                raise Unread("[: is not supported")
            in_class = not text.endswith("]")
            # re warns of what may become an operation on sets.
            yield re.sub(r"[\[&|~]", r"\\\g<0>", text)
        elif token["named"]:
            if token["name"] in names:
                raise Refused(f"the group {token['name']} is there twice")
            names.add(token["name"])
            yield f"(?P<{token['name']}>"
        elif token["flags"]:
            on, off = token["on"], token["off"] or ""
            if set(on + off) - set("imsU"):
                raise Refused(f"{text} is not in it")
            if token["end"] == ")" and token.start() == 0 and not off and "U" not in on:
                multiline = "m" in on
            elif token["end"] == ")" or set(on + off) & set("mU"):
                raise Unread(f"{text} is not supported here")
            yield text
        elif token["extension"]:
            raise Refused(f"{pattern[token.start() :][:4]} is not in it")
        elif token["repeat"]:
            counts = [int(count) for count in (token["least"], token["most"]) if count]
            if repeated or any(count > MOST_REPEATS for count in counts):
                raise Refused(f"{text} is not in it there")
            yield text
        elif text == "$" and not multiline:
            yield "\\Z"
        else:
            in_class = text == "[" or token["posix"] is not None
            # What is no repeat is the character itself, as in {,2}.
            yield "\\{" if text == "{" else text
        repeated = token["repeat"] is not None and not in_class


def code_point(code: str) -> int:
    """The character \\x{e9}, \\xe9, \\0 or \\12 names."""
    if code.startswith("x"):
        return int(code[1:].strip("{}"), 16)
    return int(code, 8)


def escaped(character: str, in_class: bool) -> str:
    """A backslash and a character, which is the character itself where it is
    neither an ASCII letter nor a digit."""
    if character in CLASSES:
        return CLASSES[character] if in_class else f"[{CLASSES[character]}]"
    if character in CONTROLS:
        return f"\\{character}"
    if character in ANCHORS and not in_class:
        return ANCHORS[character]
    if character.isascii() and character.isalnum():
        raise Refused(f"\\{character} is not in it")
    return re.escape(character)
