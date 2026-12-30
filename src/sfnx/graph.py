"""The states of one scope, named and linked in the order they are emitted."""

from dataclasses import dataclass, field

from sfnx.diagnostics import accepted
from sfnx.graph_logic import lines_with, name_of, reached, tails_of


@dataclass(eq=False)
class Graph:
    """A machine, a Parallel branch or a Map processor.

    Names come from the source (`amount`, `return`, `if`) and repeat as
    `amount_2`; a child scope prefixes the function that makes it (`email.return`).
    Step Functions wants names unique across the whole definition, branches
    and Map processors included, so every graph of a machine shares names.
    Transitions that wait for the next state are kept as (container, key) pairs,
    so a Choice rule and a Next field are linked the same way.
    """

    prefix: str = ""
    names: set[str] = field(default_factory=set)
    # Each name taken, in the order taken, with the prefix and the base it
    # was taken for, which renaming takes again for the states that remain.
    taken: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Each name a `# state:` comment gives, with the line it is written
    # on: a function called directly writes its states once per call,
    # and the same comment names each with a serial.
    written: dict[str, int] = field(default_factory=dict)
    states: dict[str, dict[str, object]] = field(default_factory=dict)
    start: str | None = None
    tails: list[tuple[dict[str, object], str]] = field(default_factory=list)

    def add(self, base: str, state: dict[str, object], line: int | None = None) -> str:
        """Add a state where control currently is. It continues with Next unless
        it ends the scope or, like a Choice, links its transitions itself.
        line: as name_of says."""
        name = accepted(name_of(self.prefix, base, line, self.names, self.written))
        self.written.update(lines_with(self.prefix, base, line, self.written))
        for container, key in self.tails:
            container[key] = name
        if self.start is None:
            self.start = name
        self.states[name] = state
        self.names.add(name)
        # A name taken again after its first state was undone is taken now.
        self.taken.pop(name, None)
        self.taken[name] = (self.prefix, base)
        self.tails = tails_of(state)
        return name

    @property
    def reachable(self) -> bool:
        """Whether control reaches the current point."""
        return reached(self.start, self.tails)

    def definition(self) -> dict[str, object]:
        return {"StartAt": self.start, "States": self.states}
