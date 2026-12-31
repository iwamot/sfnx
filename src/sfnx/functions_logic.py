"""The functions a state machine calls and passes on, and the names they use."""

import ast
import copy
import symtable
from collections.abc import Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet

from sfnx.comprehension_logic import unpacked
from sfnx.diagnostics_logic import CompileError, source_of, written_as
from sfnx.jsontypes_logic import AnnotationError, Type, annotation
from sfnx.module_logic import Module, qualified

# The functions whose calls are states of their own.
STATE_CALLS = ("task", "activity", "parallel", "inline_map", "distributed_map")

# What to write instead of the statements that name variables outside a function,
# by node.
OUTER_NAMES = {
    "Global": "global is not supported; return the value and assign it where the "
    "function is called",
    "Nonlocal": "nonlocal is not supported; return the value and assign it where "
    "the function is called",
}


def makes_state(target: str | None) -> bool:
    """Whether a call of target makes a state: task(), activity(), parallel(),
    a map, or an operation of aws.sdk or aws.optimized."""
    if target is None:
        return False
    segments = target.split(".")
    if segments[:2] == ["sfnx", "aws"]:
        # Everything called there is an operation but an error class, which
        # the translation of the call tells apart from a misspelled one.
        return not (len(segments) == 6 and segments[4] == "errors")
    return target in {f"sfnx.{name}" for name in STATE_CALLS}


def calls_state(node: ast.AST, names: dict[str, str]) -> bool:
    """Whether a node is a call that makes a state, wait() included, where
    names are what the module imports."""
    if not isinstance(node, ast.Call):
        return False
    target = qualified(node.func, names)
    return makes_state(target) or target == "sfnx.wait"


def called_directly(node: ast.stmt, functions: Collection[str]) -> ast.Call | None:
    """The call of one of functions that a statement makes on its own,
    assigns or returns, read through subscripts: f(...), x = f(...)["k"],
    return f(...)."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        value: ast.expr | None = node.value
    elif isinstance(node, (ast.AnnAssign, ast.Return, ast.Expr)):
        value = node.value
    else:
        return None
    while isinstance(value, ast.Subscript):
        value = value.value
    if (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id in functions
    ):
        return value
    return None


def called_function(
    call: ast.Call,
    here: Mapping[str, ast.FunctionDef],
    module: Mapping[str, ast.FunctionDef],
    partial: Collection[str],
    running: Collection[str],
    variables: AbstractSet[str],
) -> ast.FunctionDef | CompileError:
    """The function a direct call runs, defined here or in the module, if its
    body can be compiled in place of the call: not one defined on some paths
    only, in partial, nor one of those running, nor one of the module that
    reads there what variables holds here."""
    name = written_as(call.func)
    if name in partial and name not in here:
        return on_some_paths(name, call)
    function = here.get(name) or module.get(name)
    if function is None:
        return undefined(name, call)
    if name in running:
        return calls_itself(name, call)
    problem = plain_problem(function, call)
    if problem is not None or name in here:
        return problem or function
    # A function of the module reads the module's names, not the
    # variables here.
    reads = module_reads(function)
    if isinstance(reads, CompileError):
        return reads
    clashing = reads & variables
    if clashing:
        read = min(clashing)
        return CompileError(
            f"{name}() reads {read} of the module, and {read} is a "
            "variable here too; rename the variable",
            call,
        )
    return function


def on_some_paths(name: str, node: ast.expr) -> CompileError:
    """The error for a function defined on some paths only."""
    return CompileError(
        f"{name} is not defined the same way on every path to here; "
        "define the function once, before the if, loop or try",
        node,
    )


def undefined(name: str, node: ast.expr) -> CompileError:
    """The error for a name that is no function where one is needed."""
    return CompileError(
        f"{name} is not a function defined here; define it with def {name}(...):",
        node,
    )


def calls_itself(name: str, node: ast.expr) -> CompileError:
    """The error for a function whose body calls the function, or has parallel()
    or a map run it."""
    return CompileError(
        f"{name}() calls itself, and its body would be written here "
        "without end; write the repetition as a loop",
        node,
    )


def among(function: ast.FunctionDef, others: Collection[ast.FunctionDef]) -> bool:
    """Whether a function is one of some others, or a copy of one, which is
    where in the source that is."""
    place = (function.lineno, function.col_offset)
    return any(place == (other.lineno, other.col_offset) for other in others)


def passed_function(
    node: ast.expr,
    call: str,
    here: Mapping[str, ast.FunctionDef],
    module: Mapping[str, ast.FunctionDef],
    partial: Collection[str],
    running: Collection[ast.FunctionDef],
) -> tuple[ast.FunctionDef, bool] | CompileError:
    """A function passed to call, which is parallel() or a map, and whether it
    is defined in the body, where it reads the variables around it. partial
    holds the names defined on some paths only, and running the functions that
    parallel() or a map runs around the call."""
    if not isinstance(node, ast.Name):
        return CompileError(f"pass the function by name: {call}(charge, ...)", node)
    local = node.id in here
    if node.id in partial and not local:
        return on_some_paths(node.id, node)
    function = here.get(node.id) or module.get(node.id)
    if function is None:
        return undefined(node.id, node)
    if among(function, running):
        return calls_itself(node.id, node)
    if function.decorator_list:
        return CompileError(
            f"a function for {call} takes no decorators; remove them", function
        )
    arguments = function.args
    if (
        arguments.posonlyargs
        or arguments.vararg
        or arguments.kwonlyargs
        or arguments.kwarg
        or arguments.defaults
    ):
        return CompileError(
            f"a function for {call} takes plain parameters only", function
        )
    return function, local


def makes_states(
    function: ast.FunctionDef,
    names: dict[str, str],
    functions: Mapping[str, ast.FunctionDef],
    seen: frozenset[str] = frozenset(),
) -> bool:
    """Whether a function makes a state anywhere, with a Task, parallel() or a
    map, or calls directly a function that does."""
    calls = [node for node in ast.walk(function) if isinstance(node, ast.Call)]
    if any(makes_state(qualified(call.func, names)) for call in calls):
        return True
    called = {written_as(call.func) for call in calls} & functions.keys() - seen
    return any(
        makes_states(functions[name], names, functions, seen | {name})
        for name in called
    )


def with_names[Node: ast.AST](node: Node, renaming: Mapping[str, str]) -> Node:
    """A copy of a part of a program with each name renamed as renaming says,
    where it is read, assigned, or bound by a parameter or an except clause. The
    annotation of a parameter is read outside the function, so it stays."""
    copied = copy.deepcopy(node)
    parts = list(ast.walk(copied))
    annotations = {
        id(each)
        for part in parts
        if isinstance(part, ast.arg) and part.annotation is not None
        for each in ast.walk(part.annotation)
    }
    for part in parts:
        match part:
            case ast.Name(id=name) if id(part) not in annotations:
                part.id = renaming.get(name, name)
            case ast.arg(arg=name):
                part.arg = renaming.get(name, name)
            case ast.ExceptHandler(name=str(name)):
                part.name = renaming.get(name, name)
    return copied


def renamed(statements: list[ast.stmt], renaming: Mapping[str, str]) -> list[ast.stmt]:
    """A copy of statements with each name renamed as renaming says."""
    return [with_names(statement, renaming) for statement in statements]


def local_names(function: ast.FunctionDef) -> set[str] | CompileError:
    """The names Python makes local to a function, its parameters and the
    variables of its comprehensions included."""
    scope = names_of(function)
    if isinstance(scope, CompileError):
        return scope
    return {s.get_name() for s in scope.get_symbols() if s.is_local()}


def names_of(function: ast.FunctionDef) -> symtable.SymbolTable | CompileError:
    """The names of a function as Python reads them, or what keeps Python from
    it, such as a nonlocal of a name that no function around it has."""
    written = source_of(function)
    if written is None:
        return CompileError(
            f"{function.name} is nested deeper than Python reads; split it", function
        )
    try:
        table = symtable.symtable(written, "<function>", "exec")
    except SyntaxError as exc:
        return unread(function, exc.msg)
    return function_in([table], function.name) or table


def unread(function: ast.FunctionDef, problem: str) -> CompileError:
    """What is wrong with a function whose names Python does not read, for a
    problem: a global or nonlocal statement in it, which are not supported."""
    outside = [
        node
        for node in ast.walk(function)
        if isinstance(node, (ast.Global, ast.Nonlocal))
    ]
    if not outside:
        return CompileError(problem, function)
    first = min(outside, key=lambda node: (node.lineno, node.col_offset))
    return CompileError(OUTER_NAMES[type(first).__name__], first)


def function_in(
    scopes: Sequence[symtable.SymbolTable], name: str
) -> symtable.SymbolTable | None:
    """The outermost function of a name in some scopes, past those Python makes
    for its type parameters and its annotations."""
    while scopes:
        for scope in scopes:
            if isinstance(scope, symtable.Function) and scope.get_name() == name:
                return scope
        scopes = [inner for scope in scopes for inner in scope.get_children()]
    return None


def only_return(function: ast.FunctionDef) -> ast.expr | None:
    """The value a function returns where its body, past a docstring, is one
    return of a value, or None where the body is anything else."""
    body = (
        function.body[1:] if ast.get_docstring(function) is not None else function.body
    )
    if len(body) == 1 and isinstance(body[0], ast.Return):
        return body[0].value
    return None


def plain_problem(function: ast.FunctionDef, call: ast.Call) -> CompileError | None:
    """What keeps the body of a function called directly from being compiled in
    place of the call: only one with plain parameters, no decorators and no
    function inside it is."""
    name = function.name
    if function.decorator_list:
        return CompileError(
            f"{name}() has decorators, and a function called directly takes "
            "none; remove them",
            call,
        )
    arguments = function.args
    if (
        arguments.posonlyargs
        or arguments.vararg
        or arguments.kwonlyargs
        or arguments.kwarg
    ):
        return CompileError(
            f"a function called directly takes plain parameters, with or "
            f"without defaults; {name} has others",
            function,
        )
    for node in ast.walk(function):
        if node is not function and isinstance(node, ast.FunctionDef):
            return CompileError(
                f"{node.name} is defined inside {name}, which is called "
                f"directly; define it outside {name}",
                node,
            )
    return None


def given_arguments(
    function: ast.FunctionDef, call: ast.Call
) -> dict[str, ast.expr] | CompileError:
    """What a call gives each parameter of a function of plain parameters, as
    Python matches them: by position, by keyword, or by default."""
    name = function.name
    parameters = [p.arg for p in function.args.args]
    if len(call.args) > len(parameters):
        return CompileError(
            f"{name}() takes {len(parameters)} arguments",
            call.args[len(parameters)],
        )
    written = dict(zip(parameters, call.args, strict=False))
    for keyword in call.keywords:
        if keyword.arg is None or keyword.arg not in parameters:
            return CompileError(
                f"{name}() has no parameter "
                f"{'to unpack into' if keyword.arg is None else keyword.arg}",
                keyword,
            )
        if keyword.arg in written:
            return CompileError(f"{keyword.arg} is given twice to {name}()", keyword)
        written[keyword.arg] = keyword.value
    # The defaults are those of the last parameters.
    defaults = zip(parameters[::-1], function.args.defaults[::-1], strict=False)
    for parameter, default in [*defaults][::-1]:
        written.setdefault(parameter, default)
    for parameter in parameters:
        if parameter not in written:
            return CompileError(f"{name}() needs {parameter}", call)
    return written


def module_reads(function: ast.FunctionDef) -> set[str] | CompileError:
    """The names a function of the module may read from it, in its body or in
    the defaults of its parameters."""
    # The defaults are read outside the function, so none of its own names is
    # one of theirs.
    written = ast.Return(ast.List(function.args.defaults, ast.Load()))
    given = ast.FunctionDef(
        name="given",
        args=ast.arguments(
            posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]
        ),
        body=[written],
        decorator_list=[],
        type_params=[],
    )
    placed = ast.copy_location(given, function)
    body, defaults = global_names(function), global_names(placed)
    if isinstance(body, CompileError):
        return body
    return defaults if isinstance(defaults, CompileError) else body | defaults


def global_names(function: ast.FunctionDef) -> set[str] | CompileError:
    """The names a function and its lambdas and comprehensions read from the
    module."""
    scope = names_of(function)
    return scope if isinstance(scope, CompileError) else globals_in(scope)


def globals_in(scope: symtable.SymbolTable) -> set[str]:
    """The names a function, and what is inside it, reads from the module."""
    names = {s.get_name() for s in scope.get_symbols() if s.is_global()}
    return names.union(*(globals_in(inner) for inner in scope.get_children()))


def is_range(node: ast.For) -> bool:
    """Whether a loop is over a range()."""
    return (
        isinstance(node.iter, ast.Call)
        and isinstance(node.iter.func, ast.Name)
        and node.iter.func.id == "range"
    )


def assigned_names(statements: Sequence[ast.stmt]) -> set[str]:
    """The variables a block assigns: assignments, range loop variables and
    except names, but not the variables of list loops (expressions) or of the
    functions it defines."""
    return set[str]().union(*(own_names(s) for s in statements_in(statements)))


def statements_in(statements: Sequence[ast.stmt]) -> list[ast.stmt]:
    """The statements of a block and those in its branches, loops and handlers,
    but not those of the functions and the classes it defines."""
    found: list[ast.stmt] = []
    for statement in statements:
        found.append(statement)
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for node in ast.iter_child_nodes(statement):
            if isinstance(node, ast.stmt):
                found += statements_in([node])
            elif isinstance(node, ast.ExceptHandler):
                found += statements_in(node.body)
    return found


def own_names(statement: ast.stmt) -> set[str]:
    """What a statement assigns, as assigned_names says, without what the
    statements in it assign."""
    if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return set()
    children = list(ast.iter_child_nodes(statement))
    if isinstance(statement, ast.For) and not is_range(statement):
        children = [statement.iter]
        if unpacked(statement.iter) == "enumerate" and isinstance(
            statement.target, ast.Tuple
        ):
            # The i of enumerate is the counter, a variable of its own.
            children = [*statement.target.elts[:1], statement.iter]
    names = set()
    for node in children:
        if isinstance(node, ast.ExceptHandler):
            names |= {node.name} if node.name else set()
        elif not isinstance(node, ast.stmt):
            names |= stored(node)
    return names


def path_of(node: ast.expr) -> tuple[str, ...]:
    """The name and the keys written as strings of d["a"]["b"], or nothing for
    any other expression."""
    keys: list[str] = []
    while (
        isinstance(node, ast.Subscript)
        and isinstance(node.slice, ast.Constant)
        and isinstance(node.slice.value, str)
    ):
        keys.append(node.slice.value)
        node = node.value
    return (node.id, *reversed(keys)) if isinstance(node, ast.Name) else ()


def key_assigned(statement: ast.stmt) -> tuple[str, ...]:
    """The path of the key d["k"] = v or d["k"] += v assigns, or nothing for any
    other statement."""
    if isinstance(statement, ast.Assign):
        target = statement.targets[0] if len(statement.targets) == 1 else None
    else:
        target = statement.target if isinstance(statement, ast.AugAssign) else None
    return path_of(target) if isinstance(target, ast.Subscript) else ()


def changed_names(statements: Sequence[ast.stmt]) -> set[str]:
    """The variables a block gives another value: those it assigns, and those
    whose list or dict it changes in place, as d["k"] = v and xs.append(x) do."""
    names = assigned_names(statements)
    for statement in statements_in(statements):
        added = appending(statement)
        names |= {added[0].id} if added is not None else set()
        names |= {*key_assigned(statement)[:1]}
    return names


def replaced_names(source: ast.expr, statements: Sequence[ast.stmt]) -> set[str]:
    """The variables a block gives another value, but for the one a loop reads
    its items of where the block only changes them in place: the loop goes on
    over the list or the dict as it becomes, as in Python."""
    changed = changed_names(statements)
    path = path_of(source)
    kept = path and not any(replaces(s, path) for s in statements_in(statements))
    return changed - {*path[:1]} if kept else changed


def replaces(statement: ast.stmt, path: tuple[str, ...]) -> bool:
    """Whether a statement gives a variable, or a key in it, another list or dict
    than the one it holds. xs += ys and d |= e change the one it holds, and no
    statement replaces what no path leads to."""
    if not path:
        return False
    if isinstance(statement, ast.AugAssign) and path_of(statement.target) == path:
        return False
    key = key_assigned(statement)
    return path[0] in own_names(statement) or (bool(key) and path[: len(key)] == key)


def appending(node: ast.stmt | None) -> tuple[ast.Name, ast.expr] | None:
    """The list and the item of xs.append(x) on a line of its own."""
    if not isinstance(node, ast.Expr):
        return None
    call = node.value
    if (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "append"
        and isinstance(call.func.value, ast.Name)
        and len(call.args) == 1
        and not isinstance(call.args[0], ast.Starred)
        and not call.keywords
    ):
        return call.func.value, call.args[0]
    return None


def stored(node: ast.AST) -> set[str]:
    """The names an expression assigns, without the variables of its
    comprehensions, which are the comprehension's own."""
    if isinstance(node, ast.Name):
        return {node.id} if isinstance(node.ctx, ast.Store) else set()
    children = ast.iter_child_nodes(node)
    if isinstance(node, ast.comprehension):
        children = iter([node.iter, *node.ifs])
    return set().union(*(stored(child) for child in children))


def defined_functions(statements: Sequence[ast.stmt]) -> set[str]:
    """The functions a block defines, in its branches, loops and handlers too,
    but not inside the functions it defines."""
    names = set()
    for statement in statements:
        if isinstance(statement, ast.FunctionDef):
            names.add(statement.name)
            continue
        for child in ast.iter_child_nodes(statement):
            if isinstance(child, ast.stmt):
                names |= defined_functions([child])
            elif isinstance(child, ast.ExceptHandler):
                names |= defined_functions(child.body)
    return names


def annotate(
    node: ast.expr | None, context: Module, announced: Type | None = None
) -> Type | CompileError | None:
    """The type an annotation declares, or where there is none the one announced
    for the name before, if any."""
    if node is None:
        return announced
    declared = annotation(node, context.typed)
    if isinstance(declared, AnnotationError):
        return CompileError(str(declared), declared.node)
    return declared
