"""What jsonata-python matches a regular expression with, as Step Functions
matches it."""

import re
from collections.abc import Callable, Iterator
from typing import NoReturn

import jsonata
from jsonata.regex_engine import CompiledPattern, RegexFlags

from sfnx.diagnostics import accepted
from sfnx.regex_logic import (
    EmptyMatch,
    Refused,
    apart,
    compiled,
    following,
    matches,
    replaced,
)


def engine(pattern: str, flags: RegexFlags) -> CompiledPattern:
    """The pattern of a regular expression. One that Step Functions refuses
    fails when it is matched, not when it is read."""
    found = compiled(pattern)
    if isinstance(found, Refused):
        return Failing(str(found))
    return Matching(accepted(found))


class Matching:
    """A pattern with the matches Step Functions finds in a text."""

    def __init__(self, pattern: re.Pattern[str]) -> None:
        self.pattern = pattern

    def matches(self, string: str, count: int = 0) -> list[re.Match[str]]:
        return read(matches(self.pattern, string, count))

    def search(self, string: str) -> re.Match[str] | None:
        return self.pattern.search(string)

    def finditer(self, string: str) -> Iterator[re.Match[str]]:
        match = self.search(string)
        while match:
            yield match
            match = read(following(self.pattern, string, match))

    def sub(
        self, repl: str | Callable[[re.Match[str]], str], string: str, count: int = 0
    ) -> str:
        found = self.matches(string, count)
        given = [m.expand(repl) if isinstance(repl, str) else repl(m) for m in found]
        return replaced(string, found, given)

    def split(self, string: str, maxsplit: int = 0) -> list[str]:
        return apart(string, self.matches(string, maxsplit))


def read[T](found: T | EmptyMatch) -> T:
    """What was matched, or the failure of the expression, raised."""
    if isinstance(found, EmptyMatch):
        raise jsonata.JException(str(found), found.position)
    return found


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
