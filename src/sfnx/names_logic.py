"""The names a state machine uses: those a function makes its own, and those the
definition gives in their place."""

import ast
import copy
from collections.abc import Collection, Container, Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from sfnx.diagnostics_logic import CompileError
from sfnx.functions_logic import Renamer, assigned_names, local_names
from sfnx.module_logic import Constant
from sfnx.statements_logic import flags

# How long the name of a Step Functions variable may be.
MAX_VARIABLE = 80


@dataclass(frozen=True)
class Outline:
    """What the source says of the names of a function."""

    # The names local to it, as Python makes them, its parameters included.
    locals: frozenset[str]
    parameters: frozenset[str]
    # The variables its body assigns.
    assigned: frozenset[str]
    # Every name written in it.
    written: frozenset[str]
    # The comparisons of a variable with a value written in the source, by
    # variable.
    flags: Mapping[str, list[ast.Compare]]

    @property
    def own(self) -> frozenset[str]:
        """The names it binds itself, its parameters apart."""
        return self.locals - self.parameters


def outline(function: ast.FunctionDef) -> Outline | CompileError:
    """What the source says of the names of a function."""
    names = local_names(function)
    if isinstance(names, CompileError):
        return names
    return Outline(
        frozenset(names),
        frozenset(parameter.arg for parameter in function.args.args),
        frozenset(assigned_names(function.body)),
        frozenset(names_written(function)),
        flags(function),
    )


def names_written(node: ast.AST) -> set[str]:
    """Every name written in a part of the source."""
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def free_name(base: str, used: Sequence[Container[str]]) -> str:
    """base, or base numbered past the names used, in any of the groups."""
    name = base
    serial = 1
    while any(name in group for group in used):
        serial += 1
        name = f"{base}_{serial}"
    return name


def free_names(names: Iterable[str], used: Sequence[Collection[str]]) -> dict[str, str]:
    """A name for each of names: itself, unless it is used or another of them
    takes it."""
    taken = set[str]().union(*used)
    renaming: dict[str, str] = {}
    for name in sorted(names):
        renaming[name] = free_name(name, [taken])
        taken.add(renaming[name])
    return renaming


def with_own_names(
    function: ast.FunctionDef,
    kept: Collection[str],
    outside: AbstractSet[str],
    used: Sequence[Collection[str]],
) -> ast.FunctionDef | CompileError:
    """A function run by parallel() or a map, with each name local to it that is
    assigned outside renamed past those used, but those in kept."""
    names = local_names(function)
    if isinstance(names, CompileError):
        return names
    clashing = (names - {*kept}) & outside
    if not clashing:
        return function
    renaming = free_names(clashing, [outside, names_written(function), *used])
    return Renamer(renaming).visit(copy.deepcopy(function))


def variable_problem(name: str, spelled: str, node: ast.AST) -> CompileError | None:
    """What is wrong with a name longer than Step Functions takes, as written or
    as spelled in the definition; spellings() renames the others it would not
    accept."""
    if len(spelled) <= MAX_VARIABLE:
        return None
    if spelled != name:
        return CompileError(
            f"{name} is written {spelled} in the definition, and Step Functions "
            f"variable names are at most {MAX_VARIABLE} characters; use a "
            "shorter name",
            node,
        )
    return CompileError(
        f"Step Functions variable names are at most {MAX_VARIABLE} characters; "
        "use a shorter name",
        node,
    )


def fresh_name(
    base: str, used: Sequence[Container[str]], node: ast.AST
) -> str | CompileError:
    """A variable the definition needs of its own, named after what it holds,
    past the names used. The callers build base on the spelling of the Python
    name, as `_x_index` for `_x` would start with `_`, and name nothing after a
    function the generated expressions call, which it would hide."""
    name = free_name(base, used)
    if len(name) > MAX_VARIABLE:
        return CompileError(
            f"the definition needs a variable {name} here, and Step Functions "
            f"variable names are at most {MAX_VARIABLE} characters; use a "
            "shorter name",
            node,
        )
    return name


def claim_problem(
    name: str,
    spelled: str,
    node: ast.AST,
    functions: Container[str],
    parameters: Container[str],
    outer: Container[str],
) -> CompileError | None:
    """What keeps a scope from assigning a name: it is the input or a function,
    no valid Step Functions variable, or a variable of an enclosing scope."""
    if name in functions:
        return CompileError(
            f"{name} is a function here; give the variable another name", node
        )
    if name in parameters:
        return CompileError(
            f"{name} is the execution input; assign the new value to another "
            "name, such as data",
            node,
        )
    problem = variable_problem(name, spelled, node)
    if problem is None and name in outer:
        # Only a parameter of a distributed map keeps its name, as args=
        # names it.
        return CompileError(
            f"{name} is assigned outside this function too, and Step Functions "
            "keeps the variables of a branch apart from the machine's; use "
            "another name here and in args=",
            node,
        )
    return problem


def loop_variable_problem(
    target: ast.Name, spelled: str, parameters: Container[str]
) -> CompileError | None:
    """What is wrong with the variable of a list or dict loop, which is an
    expression, not a Step Functions variable, so only its name is checked."""
    if target.id in parameters:
        return CompileError(
            f"{target.id} is the execution input; name the loop variable otherwise",
            target,
        )
    return variable_problem(target.id, spelled, target)


def change_problem(
    held: ast.Name, node: ast.AST, own: Container[str], parameters: Container[str]
) -> CompileError | None:
    """What keeps a change from assigning a name again: only one local to the
    function takes it, as Python makes the names it assigns and its loop
    variables, not a parameter of it nor a variable around it, whose new value
    would not reach where the name comes from."""
    if held.id in parameters:
        return CompileError(
            f"{held.id} is a parameter here, and its changed copy would not "
            "reach the caller; build the new value in another name and "
            "return it",
            node,
        )
    if held.id in own:
        return None
    return CompileError(
        f"{held.id} is a variable around this function, which the function "
        "cannot change; return the new value and assign it where the "
        "function's result is read",
        node,
    )


def definition_problem(
    node: ast.FunctionDef,
    variables: Container[str],
    before_loops: Iterable[Container[str]],
) -> CompileError | None:
    """What keeps a function from being defined where the variables are bound,
    and each loop around it had the functions of before_loops defined."""
    if node.name in variables:
        return CompileError(
            f"{node.name} is a variable here; give the function another name", node
        )
    if any(node.name in functions for functions in before_loops):
        # Python runs the new definition from the next iteration on, and
        # after the loop; a state machine compiles each call once.
        return CompileError(
            f"{node.name} is defined before the loop too; give the function "
            "in the loop another name",
            node,
        )
    return None


def constants_read(
    constants: Mapping[str, Constant],
    assigned: Container[str],
    parameters: Container[str],
) -> dict[str, Constant]:
    """What the module assigns outside the machine and a scope reads: what the
    scope does not assign itself, as Python reads a global."""
    return {
        name: found
        for name, found in constants.items()
        if name not in assigned and name not in parameters
    }


def names_in_any(*groups: Iterable[str]) -> set[str]:
    """The names in any of some groups."""
    return set[str]().union(*groups)
