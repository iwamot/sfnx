"""The names of the states of a machine."""

from collections.abc import Collection, Mapping
from collections.abc import Set as AbstractSet

MAX_NAME = 80


def ends_the_scope(state: dict[str, object]) -> bool:
    """Whether nothing follows a state by its Next: it ends the machine or its
    branch, or, like a Choice, links its transitions itself."""
    return state.get("Type") in ("Succeed", "Fail", "Choice") or bool(state.get("End"))


def tails_of(state: dict[str, object]) -> list[tuple[dict[str, object], str]]:
    """The places of a new state that wait for the name of the state after it,
    each a part of the state and the field to write the name in."""
    return [] if ends_the_scope(state) else [(state, "Next")]


def reached(start: str | None, tails: Collection[object]) -> bool:
    """Whether control reaches the current point of a scope: nothing is written
    yet, or something waits for the next state."""
    return start is None or bool(tails)


def lines_with(
    prefix: str, base: str, line: int | None, written: Mapping[str, int]
) -> dict[str, int]:
    """written, with the line of the comment that names a state, if one does,
    where the name is not in it yet."""
    return {**written} if line is None else {prefix + base: line, **written}


def name_of(
    prefix: str,
    base: str,
    line: int | None,
    names: AbstractSet[str],
    written: Mapping[str, int],
) -> str | ValueError:
    """The name a new state takes. line: base is the name a `# state:` comment
    on that line gives the state, taken as it is, or with a serial where the
    same comment, as written holds each with its line, named a state before.
    A name the writer chose keeps its words, so a serial past the limit is
    refused rather than shortened."""
    if line is None:
        return serial_name(prefix, base, names)
    name = prefix + base
    if name in names:
        if written.get(name) != line:
            return ValueError(
                f"the state name {name} is taken already; name it otherwise"
            )
        name = numbered(name, free_serial(name, names))
    if len(name) > MAX_NAME:
        return ValueError(
            f"state name {name} is longer than {MAX_NAME} characters; "
            "use a shorter name"
        )
    return name


def prefix_of(function: str) -> str:
    """What the names of the states of a function run by parallel() or a map
    start with."""
    return f"{function}."


def serial_name(prefix: str, base: str, names: AbstractSet[str]) -> str | ValueError:
    """The name for a state of a base: prefix and base, or with the least
    serial from 2 that no name in names has, as serial_of finds it."""
    found = serial_of(prefix, base, names, {})
    return found if isinstance(found, ValueError) else numbered(*found)


def serial_of(
    prefix: str, base: str, names: AbstractSet[str], serials: Mapping[str, int]
) -> tuple[str, int] | ValueError:
    """The stem and the serial of the name for a state of a base. A base of an
    action and what it calls, `putItem orders`, which no variable name can be
    as it holds a space, gives way to the action alone where the name would be
    too long. serials holds the serial of each stem to search from, 1 for one
    it does not hold: where names only grow, the last one found."""
    name = ""
    for stem in dict.fromkeys([prefix + base, prefix + base.split(" ", 1)[0]]):
        serial = free_serial(stem, names, serials.get(stem, 1))
        name = numbered(stem, serial)
        if len(name) <= MAX_NAME:
            return stem, serial
    return ValueError(
        f"state name {name} is longer than {MAX_NAME} characters; "
        "use a shorter variable or function name"
    )


def free_serial(stem: str, names: AbstractSet[str], start: int = 1) -> int:
    """The least serial from start whose name is not among names."""
    serial = start
    while numbered(stem, serial) in names:
        serial += 1
    return serial


def numbered(stem: str, serial: int) -> str:
    """The name of a stem and a serial, which the first goes without."""
    return stem if serial == 1 else f"{stem}_{serial}"


def renaming(
    taken: Mapping[str, tuple[str, str]], kept: AbstractSet[str]
) -> dict[str, str] | ValueError:
    """The new name of each state kept whose name changes when the names are
    taken again, in the order they were taken, for the kept states alone:
    the names they would have had had the others never taken one. The new
    names are all different, and none changes where no state is gone."""
    names: set[str] = set()
    # Only kept names are added here. Every skipped serial stays occupied,
    # so later searches of the same stem can resume where the last stopped.
    serials: dict[str, int] = {}
    found: dict[str, str] = {}
    for name, (prefix, base) in taken.items():
        if name not in kept:
            continue
        new = serial_of(prefix, base, names, serials)
        if isinstance(new, ValueError):
            return new
        stem, serials[stem] = new
        renamed = numbered(*new)
        names.add(renamed)
        if renamed != name:
            found[name] = renamed
    return found
