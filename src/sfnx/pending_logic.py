"""The assignments that wait for a state, and what may take them."""

import ast
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from sfnx.expressions_logic import Expr, spelling
from sfnx.locations_logic import Origin
from sfnx.loops_logic import Tails
from sfnx.states_logic import NAMED_ASSIGNS, State, commented, joined_remarks
from sfnx.syntax_logic import Strictness, strictness


@dataclass
class Result:
    """A Task, Parallel or Map just added: the state, the value each variable
    its Assign gives the result takes, where in the source the state comes
    from, and its own comment. A return right after it can be its Output."""

    state: dict[str, object]
    values: dict[str, Expr]
    origins: list[Origin]
    remark: str | None


@dataclass(frozen=True)
class Pending:
    """The assignments that wait to share one Pass, in the order their values
    are evaluated."""

    values: Mapping[str, Expr] = field(default_factory=dict)
    # The name assigned first, which names their Pass: a name assigned again
    # moves to where it is written now.
    first: str | None = None
    node: ast.AST | None = None
    origins: tuple[Origin, ...] = ()
    # The comments above them, for the Pass they share.
    remarks: tuple[str, ...] = ()
    # The name a `# state:` comment gives their Pass and the statement it is
    # written on, which starts the Pass, and the names that statement assigns.
    named: tuple[str, ast.stmt] | None = None
    own: frozenset[str] = frozenset()
    # The values as the Assign of the Task, Parallel or Map just added reads
    # them, for those that can go in it.
    folded: Mapping[str, Expr] = field(default_factory=dict)
    # The values as the Assign of the catchers that lead to an except clause
    # reads them, with the error as $states.errorOutput.
    caught: Mapping[str, Expr] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.values)

    @property
    def movable(self) -> bool:
        """Whether there are any, and no `# state:` comment names their Pass, so
        that a state that ends the path may take their place."""
        return bool(self.values) and self.named is None

    @property
    def there(self) -> Mapping[str, Expr]:
        """The values as the last state or rule on every path reads them: right
        after an except clause, the catchers assign the error, so the
        assignments read it as the error output they assign."""
        return self.caught if self.caught.keys() == self.values.keys() else self.values

    @property
    def base(self) -> str:
        """What their Pass is named after. One that only moves a loop on is
        named after that, as its counter already names the Pass that starts
        the loop."""
        stepping = all(origin.role == "loop step" for origin in self.origins)
        return "next" if stepping or self.first is None else self.first

    def comment_before(self, remark: str | None) -> str | None:
        """The comment of a state that takes their place, with remark its own."""
        return joined_remarks([*self.remarks, remark])

    def origins_before(self, origins: Iterable[Origin]) -> list[Origin]:
        """Where a state that takes their place comes from, with origins where
        it is written."""
        return [*self.origins, *origins]

    def remarked(self, remark: str | None) -> "Pending":
        """These with the comment above another, if there is one."""
        if remark is None:
            return self
        return replace(self, remarks=(*self.remarks, remark))

    def adding(
        self,
        name: str,
        value: Expr,
        node: ast.AST,
        origin: Origin,
        statement: ast.stmt | None,
        folded: Expr | None = None,
        caught: Expr | None = None,
    ) -> "Pending":
        """These and one more, which statement assigns: name takes value,
        which reads as folded in the state just added and as caught in the
        catchers, None where it cannot go there. A name assigned again is
        evaluated where it is written now, and what it took before goes."""

        owns = self.named is not None and self.named[1] is statement
        return replace(
            self,
            values=with_value(self.values, name, value),
            first=self.first if self.values else name,
            node=self.node or node,
            origins=(*self.origins, origin),
            own=self.own | {name} if owns else self.own,
            folded=with_value(self.folded, name, folded),
            caught=with_value(self.caught, name, caught),
        )


def parameters_pending(reads: Mapping[str, Expr], function: ast.FunctionDef) -> Pending:
    """The parameters of a function as assignments its first state makes."""
    origin = Origin(function, "parameters", header=True)
    first = next(iter(reads), None)
    return Pending(reads, first, function, (origin,))


def with_value(
    values: Mapping[str, Expr], name: str, given: Expr | None
) -> dict[str, Expr]:
    """Some values with that of a name last, or without it where none is given."""
    others = {n: v for n, v in values.items() if n != name}
    return others if given is None else {**others, name: given}


def ending(value: Expr) -> dict[str, object]:
    """The fields with which a Task, a Parallel or a Map ends a machine that
    returns value. Its output is its result unless the return makes something
    of it."""
    if value.code == "$states.result":
        return {"End": True}
    return {"Output": value, "End": True}


def succeeding(value: Expr) -> dict[str, object]:
    """The Succeed that ends a machine that returns value."""
    return {"Type": "Succeed", "Output": value}


def pending_pass(pending: Pending, spellings: Mapping[str, str]) -> dict[str, object]:
    """The Pass that the assignments share. One a comment names keeps note of
    those of the statement it is on."""
    state: dict[str, object] = {
        "Type": "Pass",
        "Assign": spelled_values(pending.values, spellings),
    }
    if pending.named is not None:
        state[NAMED_ASSIGNS] = sorted(spelling(name, spellings) for name in pending.own)
    return commented(state, joined_remarks(pending.remarks))


def spelled_values(
    values: Mapping[str, Expr], spellings: Mapping[str, str]
) -> dict[str, Expr]:
    """Some values by the Step Functions variables of their names."""
    return {spelling(name, spellings): value for name, value in values.items()}


def always_the_same(value: Expr) -> bool:
    """Whether a value neither fails, is undefined nor changes on evaluation."""
    return value.defined and value.total and not value.volatile


def right_after(state: State, tails: Tails) -> bool:
    """Whether control is at the end of the state, and nowhere else."""
    return len(tails) == 1 and tails[0][0] is state and tails[0][1] == "Next"


def replaceable(first: Expr, value: Expr, spelled: str) -> bool:
    """Whether a pending first value of a name can give way to the new value
    in node in the same state: it changes on no evaluation and is never
    undefined, and it either cannot fail, leaving nothing to evaluate, or the
    new value evaluates it every time."""
    return (
        not first.volatile
        and first.defined
        and (first.total or strictness(value.code, spelled) is Strictness.ALWAYS)
    )


def gives_way(first: Expr, value: Expr, spelled: str, others: list[Expr]) -> bool:
    """Whether a pending first value of a name can go as the name takes a new
    value in the same state, whose Assign then still fails where the first
    value fails. The new value evaluates it every time, as the test of
    `v = a if test(v) else v` does, and it never gives undefined, which a test
    reads without failing where the first Assign would fail; it can neither
    fail nor be undefined, such as one written in the source, so there is
    nothing to evaluate; or another of the pending names, others, holds it
    whole."""
    return replaceable(first, value, spelled) or kept(first, others)


def kept(first: Expr, others: list[Expr]) -> bool:
    """Whether a pending first value of a name that the new value replaces
    is still evaluated, as another name in the same Assign takes it whole,
    as n1 does in n0, n1 = n1, n0: the Assign then fails where the first
    value fails or is undefined, as Python fails evaluating it. One that
    changes on evaluation would be evaluated once there, where the two
    assignments read it apart."""
    return not first.volatile and any(o.code == first.code for o in others)
