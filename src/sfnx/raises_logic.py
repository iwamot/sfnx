"""The errors a state machine raises and catches."""

import ast
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from sfnx.diagnostics_logic import CompileError
from sfnx.errors_logic import EVERYTHING
from sfnx.expressions_logic import Expr, expression, spelling
from sfnx.jsontypes_logic import STRING
from sfnx.locations_logic import Origin
from sfnx.loops_logic import Flow, Tails
from sfnx.translate_logic import text


@dataclass
class Handler:
    """An except clause. Each Catch that leads to it adds the flow from the
    state that failed."""

    node: ast.ExceptHandler
    errors: list[str]
    variable: str | None
    flows: list[Flow] = field(default_factory=list)

    @property
    def bound(self) -> list[str]:
        """The name it binds the error to, if any."""
        return [] if self.variable is None else [self.variable]


@dataclass(frozen=True)
class Raised:
    """The Cause of a Fail, and where in the source it comes from, if that is not
    the raise alone."""

    cause: Expr | None
    origins: list[Origin] | None


def error_and_message(
    exception: ast.expr,
) -> tuple[ast.expr, ast.expr | None] | CompileError:
    """The class a raise names, and the message it gives it, if any."""
    if not isinstance(exception, ast.Call):
        return exception, None
    if len(exception.args) > 1 or exception.keywords:
        return CompileError('pass one message: raise OrderFailed("...")', exception)
    return exception.func, exception.args[0] if exception.args else None


def caught_around(errors: list[str], tries: Sequence[list[Handler]]) -> bool:
    """Whether a clause of the try statements around an except clause may
    catch, in Python, what that clause raises again, one of errors."""
    return any(
        EVERYTHING in (*errors, *handler.errors) or set(errors) & set(handler.errors)
        for handlers in tries
        for handler in handlers
    )


def catcher_of(error: str, tries: Sequence[list[Handler]]) -> Handler | None:
    """The except clause a raise of the error goes to, as Python picks it:
    the innermost try first, and its clauses in order."""
    for handlers in reversed(tries):
        for handler in handlers:
            if error in handler.errors or handler.errors == [EVERYTHING]:
                return handler
    return None


def handlers_reached(tries: Sequence[list[Handler]]) -> list[Handler]:
    """The except clauses a state that fails may lead to, in the order they are
    tried: those of the innermost try first. One for Exception matches
    everything, so nothing follows it."""
    handlers = [handler for one in reversed(tries) for handler in one]
    everything = [i for i, h in enumerate(handlers) if h.errors == [EVERYTHING]]
    return handlers[: everything[0] + 1] if everything else handlers


def catcher_to(handler: Handler, spellings: Mapping[str, str]) -> dict[str, object]:
    """The Catch that leads to an except clause, which assigns the error to the
    variable of the clause, if it has one."""
    catcher: dict[str, object] = {"ErrorEquals": handler.errors}
    if handler.variable:
        # The error output is always there in a catcher.
        error = expression("$states.errorOutput", defined=True, total=True)
        catcher["Assign"] = {spelling(handler.variable, spellings): error}
    return catcher


def types_caught(clause: ast.ExceptHandler) -> list[ast.expr] | CompileError:
    """The classes an except clause names."""
    if clause.type is None:
        return CompileError("name what to catch: except Exception", clause)
    return clause.type.elts if isinstance(clause.type, ast.Tuple) else [clause.type]


def raised_from(found: Raised | None, cause: Expr | None) -> Raised:
    """What a Fail is made of: what was found to take the place of the pending
    assignments, or where nothing was, the cause as the raise reads it."""
    return Raised(cause, None) if found is None else found


def failing(error: str, cause: Expr | None) -> dict[str, object]:
    """The Fail a raise ends with. One without a Cause gives a catcher null for
    it, where Python's message is empty, and one whose Cause is no string fails
    with States.QueryEvaluationError in the place of the error (measured)."""
    if cause is None:
        return {"Type": "Fail", "Error": error, "Cause": ""}
    written = cause if is_known_text(cause) else text(cause)
    return {"Type": "Fail", "Error": error, "Cause": written}


def failing_again(caught_error: str) -> dict[str, object]:
    """The Fail that raises again the error a variable holds."""
    return {
        "Type": "Fail",
        "Error": expression(f"${caught_error}.Error"),
        "Cause": expression(f"${caught_error}.Cause"),
    }


def error_output(
    error: str, message: ast.expr | None, known_text: bool, node: ast.Raise
) -> ast.Dict:
    """What a catcher would assign for a raise, as an expression: its Error, and
    its Cause as a string, which known_text tells the message is."""
    if message is None:
        cause: ast.expr = ast.copy_location(ast.Constant(""), node)
    elif known_text:
        cause = message
    else:
        function = ast.copy_location(ast.Name("str", ast.Load()), node)
        cause = ast.copy_location(ast.Call(function, [message], []), node)
    error_key, cause_key, name = (
        ast.copy_location(ast.Constant(value), node)
        for value in ("Error", "Cause", error)
    )
    return ast.copy_location(ast.Dict([error_key, cause_key], [name, cause]), node)


def at_catchers(tails: Tails) -> bool:
    """Whether control is at nothing but the catchers that lead to a clause."""
    return bool(tails) and all("ErrorEquals" in container for container, _ in tails)


def reraises(statements: list[ast.stmt]) -> bool:
    """Whether an except clause raises what it caught anywhere in its body."""
    for statement in statements:
        if isinstance(statement, ast.Raise) and statement.exc is None:
            return True
        for child in ast.iter_child_nodes(statement):
            if isinstance(child, ast.stmt) and reraises([child]):
                return True
    return False


def all_handlers(tries: Iterable[Iterable[Handler]]) -> list[Handler]:
    """The except clauses of some try statements, outermost first."""
    return [handler for handlers in tries for handler in handlers]


def flows_counted(tries: Iterable[Iterable[Handler]]) -> list[int]:
    """How many ways lead to each except clause of some try statements."""
    return [len(handler.flows) for handler in all_handlers(tries)]


def without_finally(node: ast.Try) -> CompileError | None:
    """What is wrong with a try that has a finally."""
    if not node.finalbody:
        return None
    return CompileError(
        "finally is not supported; run the cleanup after the try and in each except",
        node.finalbody[0],
    )


def everything_before(
    node: ast.Try, clause: ast.ExceptHandler, errors: list[str]
) -> CompileError | None:
    """What is wrong with an except clause that catches everything, one of errors,
    before others."""
    if errors != [EVERYTHING] or node.handlers[-1:] == [clause]:
        return None
    return CompileError(
        "except Exception catches every error, so the clauses after "
        "it never run; move it last",
        clause,
    )


def nothing_reported(node: ast.Try, before: int, after: int) -> CompileError | None:
    """What is wrong with a try whose body adds nothing that reports an error to
    except, where before and after count what did."""
    if before != after:
        return None
    return CompileError(
        "nothing in this try reports an error to except; only task(), "
        "parallel(), the maps and a raise it catches do",
        node,
    )


def raised_again(
    handling: Sequence[Handler], tries: Sequence[list[Handler]], node: ast.Raise
) -> str | CompileError:
    """The variable that holds the error a bare raise raises again, in the
    innermost of the except clauses handling, inside the try statements of
    tries."""
    # A clause that raises what it caught has a variable for it.
    variable = handling[-1].variable if handling else None
    if variable is None:
        return CompileError('name the error to raise: raise OrderFailed("...")', node)
    if caught_around(handling[-1].errors, tries):
        return CompileError(
            "raise ends the execution with a Fail state, which the "
            "except around it does not catch; handle the error in "
            "this clause instead",
            node,
        )
    return variable


def error_held(handling: Sequence[Handler], tails: Tails) -> str | None:
    """The name the innermost of the except clauses handling binds the error to,
    while control is still at the catchers that lead to it."""
    return handling[-1].variable if handling and at_catchers(tails) else None


def is_known_text(value: Expr | None) -> bool:
    """Whether a value is there and is a string for sure."""
    if value is None or value.type is None:
        return False
    return value.type.kinds == {STRING}
