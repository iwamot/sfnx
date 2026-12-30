"""The statements of a state machine: what each does, and what to write instead of
one that is not compiled."""

import ast
from collections.abc import Collection, Container, Iterable, Mapping
from typing import NamedTuple

from sfnx.diagnostics_logic import CompileError, source_of, written_as
from sfnx.functions_logic import OUTER_NAMES, appending, calls_state
from sfnx.module_logic import qualified

# Statements that make no state of their own, so a name on them would name
# none: the states their bodies make are named in the body.
UNNAMED_STATEMENTS = (
    ast.Try,
    ast.Pass,
    ast.FunctionDef,
    ast.Break,
    ast.Continue,
    ast.Global,
    ast.Nonlocal,
    ast.Import,
    ast.ImportFrom,
)


# What to write instead of the statements the language leaves out, by node.
STATEMENTS = {
    "Assert": "assert is not compiled; write the check as "
    "if not ...: raise OrderFailed(...)",
    "With": "with is not supported; Step Functions has nothing to open or close, "
    "so write the body without it",
    "AsyncWith": "async with is not supported; write the body without it",
    "AsyncFor": "async for is not supported; write for",
    "Match": "match is not supported; write if / elif / else",
    **OUTER_NAMES,
    "Import": "import inside a state machine is not supported; import at the top "
    "of the module",
    "ImportFrom": "import inside a state machine is not supported; import at the "
    "top of the module",
    "Delete": "del is not supported; stop reading the variable, or assign it "
    "another value",
    "ClassDef": "a class inside a state machine is not supported; define error "
    "classes at the top of the module",
    "AsyncFunctionDef": "async def is not supported; write def",
    "TryStar": "except* is not supported; write except",
    "TypeAlias": "type aliases are not supported; annotate the values instead",
    "Expr": "a value on a line of its own does nothing in a state machine; assign "
    "it or remove the line",
}


# The methods that change a list or a dict in place, by the values that have
# them.
LIST_CHANGES = frozenset({"append", "extend", "insert", "remove", "sort", "reverse"})


DICT_CHANGES = frozenset({"update", "setdefault", "popitem"})


BOTH_CHANGES = frozenset({"pop", "clear"})


def unsupported(node: ast.stmt, parameters: Iterable[str]) -> str:
    """What to write instead of a statement that is not compiled."""
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        advice = changing_call(node.value, parameters)
        if advice is not None:
            return advice
    name = type(node).__name__
    return STATEMENTS.get(name, f"{name} statements are not supported")


def changing_call(call: ast.Call, parameters: Iterable[str]) -> str | None:
    """What to write for a call on a line of its own that changes a list or a
    dict in place, or for print(); None for any other call. The rewrite names
    the receiver only where it is a name, and for the execution input, which
    cannot be assigned, a name of its own: the new value is then read there."""
    if isinstance(call.func, ast.Name) and call.func.id == "print":
        return "print() has nothing to write to in a state machine; remove the line"
    if not isinstance(call.func, ast.Attribute):
        return None
    method = call.func.attr
    if method in LIST_CHANGES:
        kind = "a list"
    elif method in DICT_CHANGES:
        kind = "a dict"
    elif method in BOTH_CHANGES:
        kind = "a list or a dict"
    else:
        return None
    receiver = call.func.value
    # In parentheses where a method called on it needs them.
    held = written_as(call.func).removesuffix(f".{method}")
    shown = f"{held}.{method}() is not supported; {kind} is a value here, so"
    value = new_value(method, held, call)
    if isinstance(receiver, ast.Name) and receiver.id not in parameters:
        if value is None:
            return f"{shown} build the new value and assign it to {held}"
        return f"{shown} write {held} = {value}"
    name = "items" if kind == "a list" else "data"
    if value is None:
        return (
            f"{shown} build the new value, assign it to another name, such as "
            f"{name}, and read that name from then on"
        )
    return f"{shown} write {name} = {value} and read {name} from then on"


def new_value(method: str, held: str, call: ast.Call) -> str | None:
    """The value a change in place leaves, written as a new one, where one
    spelling writes it."""
    args = [text for a in call.args if (text := source_of(a)) is not None]
    options = [text for k in call.keywords if (text := source_of(k)) is not None]
    keywords = [k for k in call.keywords if k.arg is not None]
    if len(args) < len(call.args) or len(options) < len(call.keywords):
        return None
    if len(keywords) < len(options) or any(
        isinstance(a, ast.Starred) for a in call.args
    ):
        return None
    if method == "append" and len(args) == 1 and not keywords:
        return f"{held} + [{args[0]}]"
    if method == "extend" and len(args) == 1 and not keywords:
        return written_as(ast.BinOp(ast.Name(held), ast.Add(), call.args[0]))
    if (
        method == "insert"
        and len(args) == 2
        and not keywords
        and isinstance(call.args[0], (ast.Constant, ast.Name))
    ):
        # The position is written twice, so only one that reads the same
        # each time.
        i, x = args
        return f"{held}[:{i}] + [{x}] + {held}[{i}:]"
    if (
        method == "sort"
        and not args
        and all(
            (k.arg == "key" and isinstance(k.value, ast.Lambda))
            or (
                k.arg == "reverse"
                and isinstance(k.value, ast.Constant)
                and isinstance(k.value.value, bool)
            )
            for k in keywords
        )
    ):
        # sorted() takes a lambda for key= and True or False for reverse=.
        return f"sorted({', '.join([held, *options])})"
    if method == "reverse" and not args and not keywords:
        return f"list(reversed({held}))"
    if method == "update" and not args and keywords:
        entries = ", ".join(f"{k.arg!r}: {written_as(k.value)}" for k in keywords)
        return f"{{**{held}, {entries}}}"
    if method == "update" and len(args) == 1 and not keywords:
        given = call.args[0]
        if (
            isinstance(given, ast.Dict)
            and given.keys
            and all(
                isinstance(k, ast.Constant) and isinstance(k.value, str)
                for k in given.keys
            )
        ):
            return f"{{**{held}, {args[0][1:-1]}}}"
    return None


def if_chain(node: ast.If) -> tuple[list[ast.If], list[ast.stmt]]:
    """An if and its elifs, and the statements of the else."""
    chain = [node]
    while len(chain[-1].orelse) == 1 and isinstance(chain[-1].orelse[0], ast.If):
        chain.append(chain[-1].orelse[0])
    return chain, chain[-1].orelse


def is_text(node: ast.stmt) -> bool:
    """Whether a statement is a docstring or a string used as a comment."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def can_be_named(node: ast.stmt, names: dict[str, str]) -> bool:
    """Whether a statement may make a state of its own, which a `# state:`
    comment names."""
    if isinstance(node, ast.Expr):
        return calls_state(node.value, names) or appending(node) is not None
    return not isinstance(node, UNNAMED_STATEMENTS)


class Change(NamedTuple):
    """A variable a statement changes, as it is read there and as it is assigned
    again, and the value it takes."""

    held: ast.Name
    target: ast.Name
    value: ast.expr


def changed_copy(
    target: ast.Subscript, value: ast.expr, parameters: Container[str]
) -> Change | CompileError:
    """d["k"] = v as d assigned again, as d = {**d, "k": v}, through every key
    written as a string: d["a"]["b"] = v is d = {**d, "a": {**d["a"], "b":
    v}}. Not the execution input, one of parameters."""
    whole = value
    held: ast.expr = target
    while (
        isinstance(held, ast.Subscript)
        and isinstance(held.slice, ast.Constant)
        and isinstance(held.slice.value, str)
    ):
        whole = ast.Dict([None, held.slice], [held.value, whole])
        held = held.value
    if whole is value or not isinstance(held, ast.Name):
        return CompileError(
            "a list or dict is not changed in place; assign the new value to a name",
            target,
        )
    if held.id in parameters:
        return CompileError(
            f"{held.id} is the execution input; write the changed copy to "
            f"another name: data = {written_as(whole)}",
            target,
        )
    return Change(held, assigned_as(held.id, held), ast.copy_location(whole, target))


def appended_copy(node: ast.Expr, parameters: Container[str]) -> Change | None:
    """xs.append(x) on a line of its own as xs assigned again, as xs = xs + [x],
    or None for any other line, and where xs is the execution input, one of
    parameters."""
    found = appending(node)
    if found is None or found[0].id in parameters:
        return None
    held, added = found
    reading = ast.copy_location(ast.Name(held.id, ast.Load()), held)
    item = ast.copy_location(ast.List([added], ast.Load()), added)
    value = ast.copy_location(ast.BinOp(reading, ast.Add(), item), node.value)
    return Change(held, assigned_as(held.id, held), value)


def assigned_as(name: str, node: ast.AST) -> ast.Name:
    """A name as an assignment of it writes it, where node is."""
    return ast.copy_location(ast.Name(name, ast.Store()), node)


def augmented(node: ast.AugAssign) -> tuple[ast.expr, ast.expr] | CompileError:
    """x += v as what x = x + v assigns and the value, a list's included: xs +=
    [x] assigns xs the list with x appended."""
    if isinstance(node.target, ast.Subscript):
        return node.target, ast.BinOp(node.target, node.op, node.value)
    if not isinstance(node.target, ast.Name):
        return several_assigned(node.target)
    name = node.target.id
    reading = ast.copy_location(ast.Name(name, ast.Load()), node.target)
    value = ast.copy_location(ast.BinOp(reading, node.op, node.value), node)
    return assigned_as(name, node.target), value


def several_assigned(node: ast.expr) -> CompileError:
    """The error for an assignment to anything but one variable."""
    return CompileError("assign one variable per statement: x = ...", node)


def only_target(node: ast.Assign) -> ast.expr | CompileError:
    """What a statement assigns, which is one: x = y = ... assigns two."""
    if len(node.targets) != 1:
        return several_assigned(node.targets[-1] if node.targets else node.value)
    return node.targets[0]


def variable_declared(node: ast.AnnAssign) -> ast.Name | CompileError:
    """The variable name: type declares."""
    if not isinstance(node.target, ast.Name):
        return CompileError("declare one variable: name: type", node.target)
    return node.target


def naming_problem(
    node: ast.stmt, first: int, names: dict[str, str]
) -> CompileError | None:
    """What keeps a `# state:` comment from naming a statement, where first is the
    column of the first statement on the line that would take the name and
    names are what the module imports."""
    if first != node.col_offset:
        return CompileError(
            "# state: names the one statement of its line; put the "
            "statements on lines of their own",
            node,
        )
    if not can_be_named(node, names):
        return CompileError(
            "this statement makes no state of its own to name; name a "
            "statement in it that does",
            node,
        )
    return None


def unnamed(node: ast.stmt) -> CompileError:
    """The error for a `# state:` comment on a statement that made no state."""
    return CompileError("this statement makes no state of its own to name", node)


def unreached(node: ast.stmt) -> CompileError:
    """The error for a statement control never comes to."""
    return CompileError(
        "this line is never reached; remove it or the return above it", node
    )


def not_compiled(node: ast.stmt, parameters: Iterable[str]) -> CompileError:
    """The error for a statement that is not compiled."""
    return CompileError(unsupported(node, parameters), node)


def called_by_name(node: ast.expr) -> ast.Name | None:
    """The function a call names, if it is a call of a plain name."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func
    return None


def called_as(node: ast.expr, target: str, names: dict[str, str]) -> ast.Call | None:
    """The call a value is, where it calls target, such as sfnx.wait."""
    if isinstance(node, ast.Call) and qualified(node.func, names) == target:
        return node
    return None


def comments_inside(node: ast.stmt, comments: Mapping[int, str]) -> list[str]:
    """The comments on the lines of a statement after its first."""
    last = node.end_lineno or node.lineno
    return [comments[n] for n in range(node.lineno + 1, last + 1) if n in comments]


def names_unpacked(target: ast.Tuple) -> list[ast.Name] | CompileError:
    """The names a, b = ... gives a value each."""
    if not target.elts:
        return CompileError("unpack into at least one name: a, b = ...", target)
    names = []
    for element in target.elts:
        if not isinstance(element, ast.Name):
            return CompileError("unpack into variable names: a, b = ...", element)
        names.append(element)
    if len({name.id for name in names}) != len(names):
        return CompileError("unpack into different names", target)
    return names


def values_unpacked(
    value: ast.expr, count: int
) -> list[ast.expr] | CompileError | None:
    """The values written for count names to unpack, or None where one value
    gives them all."""
    if not isinstance(value, (ast.Tuple, ast.List)):
        return None
    if len(value.elts) != count:
        return CompileError(f"{count} names take {count} values", value)
    return value.elts


def as_assignment(
    node: ast.If,
    held: Collection[str],
    tests: Mapping[str, list[ast.Compare]],
    names: dict[str, str],
    functions: Collection[str],
) -> tuple[ast.Name, ast.expr] | None:
    """An if whose every branch assigns one variable and does nothing else, as
    that assignment of a conditional expression, which a hand-writer writes in
    the Assign of the state before instead of a Choice: `v = a if test else
    v`, or the else branch's value. Where there is no else, the variable must
    be one of held, which hold a value on every path already, and no value may
    call what makes a state or one of functions. A flag keeps its Choice where
    a branch gives it a value written in the source and the function tests it
    elsewhere, as tests has it by variable: that value is known on the path,
    which the other test is decided by."""
    found = conditional_assignment(node)
    if found is None:
        return None
    target, value, complete = found
    if not complete and target.id not in held:
        return None
    own = {id(n) for n in ast.walk(node.test)}
    tested = any(id(test) not in own for test in tests.get(target.id, []))
    if tested and any(isinstance(b, ast.Constant) for b in branches(value)):
        return None
    for made in ast.walk(value):
        if calls_state(made, names) or (
            isinstance(made, ast.Call)
            and isinstance(made.func, ast.Name)
            and made.func.id in functions
        ):
            return None
    return target, value


def conditional_assignment(node: ast.If) -> tuple[ast.Name, ast.expr, bool] | None:
    """The variable an if assigns in each branch and nothing else, the
    conditional expression that gives its value, and whether every branch
    assigns it, so that an if without else keeps the value it had."""
    assigned = alone(node.body)
    if assigned is None:
        return None
    target, then = assigned
    otherwise: ast.expr
    if not node.orelse:
        otherwise = ast.copy_location(ast.Name(target.id, ast.Load()), target)
        complete = False
    elif len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
        inner = conditional_assignment(node.orelse[0])
        if inner is None or inner[0].id != target.id:
            return None
        _, otherwise, complete = inner
    else:
        other = alone(node.orelse)
        if other is None or other[0].id != target.id:
            return None
        otherwise = other[1]
        complete = True
    value = ast.IfExp(node.test, then, otherwise)
    return target, ast.copy_location(value, node), complete


def branches(value: ast.expr) -> list[ast.expr]:
    """The values a conditional expression chooses among, nested ones included."""
    if isinstance(value, ast.IfExp):
        return [*branches(value.body), *branches(value.orelse)]
    return [value]


def flags(function: ast.FunctionDef) -> dict[str, list[ast.Compare]]:
    """The comparisons in a function of a variable with a value written in the
    source, by ==, !=, is or is not, on either side, by variable."""
    found: dict[str, list[ast.Compare]] = {}
    for node in ast.walk(function):
        if not (
            isinstance(node, ast.Compare)
            and len(node.ops) == 1
            and isinstance(node.ops[0], (ast.Eq, ast.NotEq, ast.Is, ast.IsNot))
        ):
            continue
        sides = [node.left, node.comparators[0]]
        if any(isinstance(side, ast.Constant) for side in sides):
            for side in sides:
                if isinstance(side, ast.Name):
                    found.setdefault(side.id, []).append(node)
    return found


def alone(statements: list[ast.stmt]) -> tuple[ast.Name, ast.expr] | None:
    """The variable and the value of a block that is one assignment, x += v
    giving x + v."""
    if len(statements) != 1:
        return None
    statement = statements[0]
    if (
        isinstance(statement, ast.Assign)
        and len(statement.targets) == 1
        and isinstance(statement.targets[0], ast.Name)
    ):
        return statement.targets[0], statement.value
    if isinstance(statement, ast.AugAssign) and isinstance(statement.target, ast.Name):
        target = statement.target
        reading = ast.copy_location(ast.Name(target.id, ast.Load()), target)
        value = ast.BinOp(reading, statement.op, statement.value)
        return target, ast.copy_location(value, statement)
    return None


def ids(names: Iterable[ast.Name]) -> list[str]:
    """What some names spell."""
    return [name.id for name in names]
