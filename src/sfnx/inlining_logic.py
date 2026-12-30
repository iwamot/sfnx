"""A function called directly, whose body is compiled in place of the call."""

import ast
import copy
from collections.abc import Collection, Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field

from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.functions_logic import (
    assigned_names,
    given_arguments,
    makes_state,
    only_return,
    renamed,
)
from sfnx.loops_logic import Flow
from sfnx.module_logic import qualified
from sfnx.names_logic import free_names
from sfnx.translate_logic import direct_call


@dataclass
class Expansion:
    """A function called directly, whose body is being compiled in place of
    the call: the statement that calls it, the call, the loops open around the
    call, which its break and continue cannot leave, and the flows its returns
    leave with."""

    name: str
    statement: ast.stmt
    call: ast.Call
    depth: int
    names: frozenset[str]
    parameters: frozenset[str]
    returns: list[Flow] = field(default_factory=list)

    @property
    def joins(self) -> bool:
        """Whether several of its returns go on after the call."""
        return len(self.returns) > 1

    @property
    def goes_on(self) -> bool:
        """Whether the statement goes on to the one after it: a return of the
        call ends where the call does."""
        return not isinstance(self.statement, ast.Return)


@dataclass(frozen=True)
class Passed:
    """An argument of a function called directly, under the name its parameter
    takes here, and whether the body reads it."""

    name: str
    written: ast.expr
    parameter: ast.arg
    read: bool


@dataclass(frozen=True)
class Inlined:
    """The body of a function called directly, each name local to it under the
    name it takes here."""

    body: list[ast.stmt]
    names: frozenset[str]
    assigned: frozenset[str]
    passed: list[Passed]


def inlined(
    function: ast.FunctionDef,
    written: Mapping[str, ast.expr],
    renaming: Mapping[str, str],
) -> Inlined:
    """The body of a function called directly with what the call writes for each
    parameter, each name local to it renamed."""
    body = renamed(function.body, {**renaming})
    read = {
        node.id
        for node in ast.walk(ast.Module(body, []))
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    given = [(p, renaming.get(p.arg, p.arg)) for p in function.args.args]
    return Inlined(
        body,
        frozenset(renaming.values()),
        frozenset(renaming.get(n, n) for n in assigned_names(function.body)),
        [
            Passed(name, written[parameter.arg], parameter, name in read)
            for parameter, name in given
            if parameter.arg in written
        ],
    )


def expansion_of(
    function: ast.FunctionDef,
    statement: ast.stmt,
    call: ast.Call,
    depth: int,
    body: Inlined,
) -> Expansion:
    """The function a statement calls as its body starts, in depth loops."""
    parameters = frozenset(passed.name for passed in body.passed)
    return Expansion(function.name, statement, call, depth, body.names, parameters)


def renaming_of(
    names: Iterable[str],
    assigned: AbstractSet[str],
    expanded: AbstractSet[str],
    frames: Iterable[Expansion],
    used: Sequence[Collection[str]],
) -> dict[str, str]:
    """A name for each name local to a function called directly: its own, unless
    it is used, a call around this one uses it, or the scope assigns it other
    than in the body of a function called before, as expanded has them."""
    around = [frame.names for frame in frames]
    return free_names(names, [assigned - expanded, *around, *used])


def names_running(frames: Iterable[Expansion]) -> list[str]:
    """The functions called directly whose bodies are being compiled."""
    return [frame.name for frame in frames]


def names_inside(
    frames: Sequence[Expansion], own: Collection[str], parameters: Collection[str]
) -> tuple[Collection[str], Collection[str]]:
    """The names local to the function being compiled and its parameters: those
    of the innermost function called directly, or own and parameters, those of
    the function the scope compiles."""
    return (frames[-1].names, frames[-1].parameters) if frames else (own, parameters)


def loops_around(frames: Sequence[Expansion]) -> int:
    """How many of the open loops are around the innermost function called
    directly, which its break and continue cannot leave."""
    return frames[-1].depth if frames else 0


def value_returned(
    function: ast.FunctionDef, call: ast.Call
) -> ast.expr | CompileError:
    """The value a function called inside an expression returns, whose body is
    one return of a value. A body of anything else makes states, which an
    expression cannot hold."""
    value = only_return(function)
    return CompileError(direct_call(function.name), call) if value is None else value


def adds_states(
    node: ast.AST, names: dict[str, str], functions: Mapping[str, ast.FunctionDef]
) -> bool:
    """Whether a node is a call whose value comes from states it adds, where names
    are what the module imports: one that makes a state, or one of the functions.
    A wait() adds one and has no value."""
    return isinstance(node, ast.Call) and (
        makes_state(qualified(node.func, names))
        or (isinstance(node.func, ast.Name) and node.func.id in functions)
    )


def returns_only(node: ast.Call, functions: Mapping[str, ast.FunctionDef]) -> bool:
    """Whether a call is of a function whose body is one return of a value, which
    is written into the expression it is called in."""
    function = functions.get(node.func.id) if isinstance(node.func, ast.Name) else None
    return function is not None and only_return(function) is not None


def written_arguments(
    function: ast.FunctionDef,
    call: ast.Call,
    names: dict[str, str],
    functions: Mapping[str, ast.FunctionDef],
) -> dict[str, ast.expr] | CompileError:
    """The argument written for each parameter of a function called directly, or
    its default, none of which adds states."""
    written = given_arguments(function, call)
    if isinstance(written, CompileError):
        return written
    for argument in written.values():
        for made in ast.walk(argument):
            if (
                isinstance(made, ast.Call)
                and adds_states(made, names, functions)
                and not returns_only(made, functions)
            ):
                return CompileError(
                    f"{function.name}() takes values; call {written_as(made.func)}() "
                    "on a line of its own first and pass its result",
                    made,
                )
    return written


def given_back(
    frame: Expansion,
    node: ast.Return,
    names: dict[str, str],
    functions: Mapping[str, ast.FunctionDef],
) -> ast.stmt | None:
    """The statement that called a function, with the value a return in it gives
    in place of the call, where names are what the module imports. A call on a
    line of its own evaluates only a call that adds states, a wait() among them,
    so there is none for any other value."""
    value = node.value or ast.copy_location(ast.Constant(None), node)
    statement = copy.deepcopy(frame.statement, {id(frame.call): value})
    ast.copy_location(statement, node)
    if not isinstance(statement, ast.Expr):
        return statement
    while isinstance(statement.value, ast.Subscript):
        statement.value = statement.value.value
    made = statement.value
    waits = isinstance(made, ast.Call) and qualified(made.func, names) == "sfnx.wait"
    return statement if waits or adds_states(made, names, functions) else None


def nothing_at(node: ast.AST) -> ast.expr:
    """None, as a return without a value or the end of a body gives."""
    return ast.copy_location(ast.Constant(None), node)


def returning_nothing(node: ast.stmt) -> ast.Return:
    """The return a function called directly makes where its body ends."""
    return ast.copy_location(ast.Return(None), node)
