"""The state machines of a module, and their definitions once they are built."""

import ast
from collections.abc import Mapping

from sfnx.asl_logic import branches_of, processor_of, scope_states, text_in
from sfnx.diagnostics_logic import CompileError
from sfnx.expressions_logic import Expr, expression
from sfnx.functions_logic import annotate
from sfnx.graph_logic import renaming
from sfnx.legality_logic import codes_of
from sfnx.module_logic import Module, holds, qualified
from sfnx.states_logic import NAMED, NAMED_ASSIGNS, State, machines_in, redirect
from sfnx.syntax_logic import reads_the_name, sensitivity


def machine_options(
    decorator: ast.expr, context: Module
) -> dict[str, object] | CompileError:
    """The TimeoutSeconds of a @state_machine decorator."""
    if not isinstance(decorator, ast.Call):
        return {}
    if decorator.args:
        return CompileError(
            "pass the timeout by keyword: @state_machine(timeout=300)", decorator
        )
    options: dict[str, object] = {}
    for keyword in decorator.keywords:
        if keyword.arg != "timeout":
            return CompileError(
                "@state_machine takes only timeout; set the rest when you deploy",
                keyword,
            )
        value = holds(keyword.value, context.constants)
        if isinstance(value, CompileError):
            return value
        if not (
            isinstance(value, ast.Constant)
            and type(value.value) is int
            and value.value > 0
        ):
            return CompileError(
                "timeout is a positive number of seconds: @state_machine(timeout=300)",
                value,
            )
        options["TimeoutSeconds"] = value.value
    return options


def is_machine(decorator: ast.expr, names: dict[str, str]) -> bool:
    """Whether a decorator marks a state machine."""
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    return qualified(target, names) == "sfnx.state_machine"


def machines(
    tree: ast.Module, context: Module
) -> list[tuple[ast.FunctionDef, dict[str, object]]] | CompileError:
    """Each function of a module that is a state machine, with the options its
    decorator gives."""
    found: list[tuple[ast.FunctionDef, dict[str, object]]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        marked = [d for d in node.decorator_list if is_machine(d, context.names)]
        if not marked:
            continue
        if any(function.name == node.name for function, _ in found):
            # Python keeps the last definition, which would drop the other.
            return CompileError(
                f"another state machine is named {node.name}; give each its own name",
                node,
            )
        if isinstance(node, ast.AsyncFunctionDef):
            return CompileError(
                "a state machine is a plain function; write def instead of async def",
                node,
            )
        if len(node.decorator_list) > 1:
            return CompileError(
                "a state machine takes no other decorators; remove them", node
            )
        options = machine_options(marked[0], context)
        if isinstance(options, CompileError):
            return options
        found.append((node, options))
    if not found:
        return CompileError(
            "no state machine here; mark the function with @state_machine "
            "(from sfnx import state_machine)",
            tree,
        )
    return found


def rename_states(
    definition: State, taken: Mapping[str, tuple[str, str]]
) -> State | ValueError:
    """The states that remain, in the machine and in each branch and Map
    processor, named again in the order their names were taken, as renaming
    says, so a state the passes took out leaves no gap in the serials. A
    definition that reads the name of a state, as the context's State may,
    or $eval, which may build one from text, keeps every name."""
    codes = codes_of(definition)
    if any(reads_the_name(c) or sensitivity(c).dependencies_unknown for c in codes):
        return definition
    kept = {name for scope in machines_in(definition) for name in scope_states(scope)}
    renamed = renaming(taken, kept)
    if isinstance(renamed, ValueError):
        return renamed
    return with_new_names(definition, renamed)


def with_new_names(scope: State, renamed: Mapping[str, str]) -> State:
    """A definition with states renamed, those of each branch and Map processor
    in it too."""
    start = text_in(scope, "StartAt")
    return {
        **scope,
        "StartAt": renamed.get(start, start),
        "States": {
            renamed.get(name, name): renamed_inside(state, renamed)
            for name, state in redirect(scope_states(scope), renamed).items()
        },
    }


def renamed_inside(state: State, renamed: Mapping[str, str]) -> State:
    """A state with the states of its branches or its Map processor renamed."""
    inner: State = {}
    if branches := branches_of(state):
        inner["Branches"] = [with_new_names(branch, renamed) for branch in branches]
    if (processor := processor_of(state)) is not None:
        inner["ItemProcessor"] = with_new_names(processor, renamed)
    return {**state, **inner}


def without_marks(scope: State) -> State:
    """A definition without what the compiler notes on its states for the
    passes, those of each branch and Map processor in it too."""
    states: dict[str, object] = {}
    for name, state in scope_states(scope).items():
        kept = {k: v for k, v in state.items() if k not in {NAMED, NAMED_ASSIGNS}}
        if branches := branches_of(state):
            kept["Branches"] = [without_marks(branch) for branch in branches]
        if (processor := processor_of(state)) is not None:
            kept["ItemProcessor"] = without_marks(processor)
        states[name] = kept
    return {**scope, "States": states}


def machine_problem(function: ast.FunctionDef) -> CompileError | None:
    """What is wrong with the parameters of a state machine."""
    arguments = function.args
    if (
        arguments.posonlyargs
        or arguments.vararg
        or arguments.kwonlyargs
        or arguments.kwarg
        or arguments.defaults
        or len(arguments.args) > 1
    ):
        return CompileError(
            "a state machine takes one parameter, its input: def pay(input):",
            function,
        )
    return None


def input_read(
    function: ast.FunctionDef, context: Module
) -> dict[str, Expr] | CompileError:
    """What the parameter of a state machine reads, if it has one. The execution
    input reads the same from every state, while $states.input becomes the
    result after a Task, Parallel or Map."""
    read: dict[str, Expr] = {}
    for parameter in function.args.args:
        declared = annotate(parameter.annotation, context)
        if isinstance(declared, CompileError):
            return declared
        # The input is there in every state, and reading it fails for nothing.
        read[parameter.arg] = expression(
            "$states.context.Execution.Input", type=declared, defined=True, total=True
        )
    return read


def with_docstring(definition: State, function: ast.FunctionDef) -> State:
    """The definition of a function with its docstring as the Comment."""
    docstring = ast.get_docstring(function)
    return {"Comment": docstring, **definition} if docstring else definition


def whole_definition(
    function: ast.FunctionDef, options: Mapping[str, object], definition: State
) -> State:
    """The definition of a state machine as it is given out."""
    states = {"QueryLanguage": "JSONata", **options, **without_marks(definition)}
    return with_docstring(states, function)


def unnamed_line(context: Module) -> CompileError | None:
    """What is wrong with a `# state:` comment that named no statement, where
    context has noted those that did."""
    unnamed = sorted(context.state_names.keys() - context.named)
    if not unnamed:
        return None
    return CompileError(
        "# state: names the state of a statement that starts on its "
        "line in a state machine, and no such statement starts here",
        line=unnamed[0],
    )


def syntax_problem(problem: SyntaxError, filename: str) -> CompileError:
    """What Python says is wrong with a source, which counts the column of a
    syntax error in characters already."""
    return CompileError(
        problem.msg,
        line=problem.lineno or 1,
        column=problem.offset or 1,
        filename=filename,
    )
