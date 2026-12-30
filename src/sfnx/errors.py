"""ASL error names, with the errors of a service looked up in its model."""

import ast

from sfnx.diagnostics import accepted
from sfnx.diagnostics_logic import CompileError
from sfnx.errors_logic import (
    SdkError,
    caught,
    error_named,
    errors_of,
    raised,
    retriers,
    with_errors,
)
from sfnx.integrations_logic import ResourceError
from sfnx.integrations_service import sdk_error
from sfnx.module_logic import Module, Names


def spelled(found: str | SdkError) -> str:
    """The name of an error, as the model of its service gives it."""
    if isinstance(found, str):
        return found
    try:
        return sdk_error(found.service, found.name)
    except ResourceError as exc:
        raise CompileError(str(exc), found.node) from None


def error_name(node: ast.expr, context: Module) -> str:
    """The error name of an exception class."""
    return spelled(accepted(error_named(node, context)))


def raised_name(node: ast.expr, context: Module) -> str:
    """The error name for a raise."""
    return spelled(accepted(raised(node, context)))


def caught_names(types: list[ast.expr], context: Module) -> list[str]:
    """The ErrorEquals of an except clause."""
    return [spelled(found) for found in accepted(caught(types, context))]


def retry_field(
    node: ast.expr, context: Module, names: Names
) -> list[dict[str, object]]:
    """The Retry of a state, for its retry=."""
    found = accepted(retriers(node, context, names))
    return [with_errors(r, [spelled(e) for e in errors_of(r)]) for r in found]
