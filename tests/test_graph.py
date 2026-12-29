"""The names states get: each used once, within the 80 characters Step
Functions allows, and given as if only the states that remain had been made."""

import itertools
from collections.abc import Iterator

import pytest

from sfnx.graph import MAX_NAME, Graph, renaming, serial_name, serialed
from tests.machines import Picks

LONG = "send " + "a" * 80
BASES = ["x", "x_2", "return", "入力", "send", LONG, "send " + "a" * 73, "v" * 80]


def test_a_name_is_free_and_has_the_least_serial():
    """The name is the base with its prefix, or that with a serial from 2, and
    every name with a lower one is taken."""
    for prefix, base in itertools.product(["", "f.", "入力."], BASES):
        # What a base too long for its serial gives way to.
        stems = [prefix + base, prefix + base.split(" ")[0]]
        near = [name for stem in stems for name in (stem, f"{stem}_2", f"{stem}_4")]
        for taken in itertools.product([False, True], repeat=len(near)):
            names = set(itertools.compress(near, taken))
            before = set(names)
            try:
                name = serial_name(prefix, base, names)
            except ValueError as exc:
                # Only a variable or a function named too long has no name.
                assert "use a shorter" in str(exc)
                assert " " not in base or len(stems[1]) + 2 > MAX_NAME
                assert len(stems[0]) + 2 > MAX_NAME
                continue
            assert names == before
            assert name not in names
            assert len(name) <= MAX_NAME
            stem, _, serial = name.rpartition("_")
            if name not in stems:
                assert stem in stems
                assert int(serial) >= 2
                lower = [f"{stem}_{n}" for n in range(2, int(serial))]
                assert names >= {stem, *lower}
            if not name.startswith(stems[0]):
                full = [f"{stems[0]}_{n}" for n in range(2, 9)]
                free = next(n for n in [stems[0], *full] if n not in names)
                assert len(free) > MAX_NAME


def test_a_name_too_long_is_refused():
    for prefix, base in [("", "v" * 81), ("f" * 80 + ".", "x"), ("f" * 80, "a b")]:
        with pytest.raises(ValueError, match="longer than 80 characters; use a short"):
            serial_name(prefix, base, set())


def test_the_first_free_serial_is_found_from_any_lower_one():
    """A search resumed from the serial the last one ended at gives the name
    a search from the beginning gives, where names only grow."""
    for prefix, base in itertools.product(["", "f."], ["x", "x_2", "send a", LONG]):
        stem = prefix + base
        for kept in itertools.product([False, True], repeat=5):
            numbered = [stem, *(f"{stem}_{n}" for n in range(2, 6))]
            names = set(itertools.compress(numbered, kept))
            free = next(n for n in [*numbered, f"{stem}_6"] if n not in names)
            assert serialed(prefix, base, names) == free
            for start in range(1, [*numbered, free].index(free) + 2):
                serials = {stem: start}
                assert serialed(prefix, base, names, serials) == free
                assert free == (
                    stem if serials[stem] == 1 else f"{stem}_{serials[stem]}"
                )


# Bases that are cut to one action share its serials.
SHARED = [(LONG, True), ("send " + "b" * 80, True), ("send", False), ("send_2", True)]


def named(prefix: str, base: str, names: set[str]) -> str:
    """The name for a base among names taken, as the docstrings of graph say:
    the first free one within 80 characters, of the base or, where a serial
    makes that too long, of the action it starts with."""
    for stem in dict.fromkeys([prefix + base, prefix + base.split(" ")[0]]):
        serials = (f"{stem}_{n}" for n in itertools.count(2))
        free = next(n for n in itertools.chain([stem], serials) if n not in names)
        if len(free) <= 80:
            return free
    raise AssertionError("no base here is an action too long to name")


PREFIXES = ["", "f.", "f", "g.", "入力."]
STARTS = ["x", "X", "x_2", "x_3", "fx", "f.x", "return", LONG]


def operations() -> Iterator[list[tuple[str, str, bool]]]:
    """States named one after another, each with whether it is kept: every way
    a few are, and many whose names meet."""
    few = list(itertools.product(["", "f."], ["x", "x_2", "send"], [False, True]))
    for size in range(4):
        yield from map(list, itertools.product(few, repeat=size))
    yield [("", "send " + "a" * 73, i not in {0, 2}) for i in range(12)]
    yield [("", base, keep) for base, keep in SHARED]
    yield [("", base, True) for base, _ in SHARED]
    for seed in range(500):
        pick = Picks(seed)
        yield [
            (pick.choice(PREFIXES), pick.choice(STARTS), pick.random() < 0.5)
            for _ in range(pick.randint(4, 100))
        ]


def test_renaming_gives_the_names_the_kept_states_have_without_the_others():
    for given in operations():
        renaming_holds(given)


def renaming_holds(operations: list[tuple[str, str, bool]]) -> None:
    taken: dict[str, tuple[str, str]] = {}
    kept: set[str] = set()
    for prefix, base, keep in operations:
        name = named(prefix, base, set(taken))
        taken[name] = (prefix, base)
        if keep:
            kept.add(name)
    fresh: set[str] = set()
    expected = {}
    for old, (prefix, base) in taken.items():
        if old in kept:
            new = named(prefix, base, fresh)
            fresh.add(new)
            if new != old:
                expected[old] = new
    given_taken, given_kept = dict(taken), set(kept)
    assert renaming(taken, kept) == expected
    assert (taken, kept) == (given_taken, given_kept)
    assert renaming(taken, set(taken)) == {}


ENDING = ["Succeed", "Fail", "Choice"]


def test_control_reaches_the_end_of_a_graph_unless_its_last_state_ends_it():
    kinds = [*ENDING, "Pass", "Task", "Wait", "Parallel", "Map"]
    assert Graph().reachable
    for before, kind, ends in itertools.product(["Pass", "Task"], kinds, [False, True]):
        graph = Graph()
        graph.add("one", {"Type": before})
        assert graph.reachable
        graph.add("two", {"Type": kind, **({"End": True} if ends else {})})
        assert graph.reachable == (kind not in ENDING and not ends)


def test_a_graph_names_a_state_among_the_names_it_shares():
    for prefix, base, taken in itertools.product(["", "f."], BASES[:5], range(3)):
        names: set[str] = set()
        for _ in range(taken):
            names.add(serial_name(prefix, base, names))
        before = set(names)
        assert Graph(prefix, names).name(base) == serial_name(prefix, base, names)
        # Only a state added takes the name.
        assert names == before


def test_the_definition_starts_at_the_first_state_and_has_each_in_order():
    for size in range(1, 5):
        for bases in itertools.product(["x", "y"], repeat=size):
            graph = Graph("f.")
            states = [{"Type": "Pass", "Output": i} for i in range(size)]
            names = [graph.add(*each) for each in zip(bases, states, strict=True)]
            following = [{"Next": name} for name in names[1:]]
            expected = [
                {"Type": "Pass", "Output": i, **after}
                for i, after in enumerate([*following, {}])
            ]
            definition = graph.definition()
            assert definition == {
                "StartAt": names[0],
                "States": dict(zip(names, expected, strict=True)),
            }
            assert [*definition["States"]] == names
