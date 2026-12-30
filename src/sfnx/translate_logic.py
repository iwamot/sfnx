"""What the operators, tests and subscripts of Python are in JSONata, given
their operands translated, and what the messages about them say."""

import ast
import difflib
import re
from collections.abc import Collection, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import IntEnum

from sfnx.diagnostics_logic import CompileError, source_of, written_as
from sfnx.expressions_logic import (
    ADD,
    AND,
    COMPARE,
    MULTIPLY,
    OR,
    Expr,
    array,
    binary,
    block,
    call,
    conditional,
    expression,
    field,
    index,
    json_number,
    literal,
    negate,
    obj,
    spelling,
    uses,
)
from sfnx.jsontypes_logic import (
    ARRAY,
    BOOLEAN,
    CONTEXT,
    CONTEXT_OBJECTS,
    ERROR_OUTPUT,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    AnnotationError,
    Type,
    annotation,
    article,
    exclude,
    of,
    restrict,
    union,
)
from sfnx.module_logic import qualified
from sfnx.syntax_logic import EXACT, reads_context

COMPARISONS: dict[type[ast.cmpop], str] = {
    ast.Eq: "=",
    ast.NotEq: "!=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
}

# isinstance classes and the $type() name of each.
CLASSES = {
    "str": STRING,
    "float": NUMBER,
    "int": NUMBER,
    "bool": BOOLEAN,
    "list": ARRAY,
    "dict": OBJECT,
}

# What to write instead of the expressions the language leaves out, by node.
EXPRESSIONS = {
    "Attribute": 'attributes are not supported; read a key with x["key"]',
    "Lambda": "lambda is not supported; define the function with def for parallel() "
    "or a map, or write the expression where it is used",
    "NamedExpr": "assignment expressions are not supported; assign the value on a "
    "line of its own first",
    "Set": "JSON has lists only; write a list: [a, b]",
    "Starred": "unpacking with * is not supported; write the items out",
    "TemplateStr": 't-strings are not supported; write an f-string: f"order {id}"',
    "Await": "await is not supported; call task() on a line of its own",
    "Yield": "yield is not supported; return a list",
    "YieldFrom": "yield from is not supported; return a list",
}

# The names sfnx exports that a workflow calls or reads, so that one used
# without an import is told apart from an unknown name.
EXPORTS = frozenset(
    {
        "activity",
        "context",
        "task",
        "wait",
        "parallel",
        "inline_map",
        "distributed_map",
        "jsonata",
    }
)

# A variable as JSONata writes one, a function among them. An expression
# written by hand names variables the program never declared, so what a piece
# of code reads is found in the code itself. A name is spelled as Python and
# Step Functions both spell one, which is a Unicode identifier and not ASCII
# alone.
VARIABLE = re.compile(r"\$([^\W\d]\w*)")
SIMPLE_PATH = re.compile(r"\$[^\W\d]\w*(?:\.[^\W\d]\w*)*")

# What an operand becomes, or what is wrong with it.
type Found = Expr | CompileError


class Runs(IntEnum):
    """How often a statement evaluates a part of its expression, by how much
    keeps a call there from making a state."""

    ONCE = 0
    AGAIN = 1
    PERHAPS = 2
    PER_ITEM = 3


COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


@dataclass(frozen=True)
class Parts:
    """The parts of an expression that may hold calls of their own: first run
    as often as the expression does, and rest as often as more says, in a
    part that binds names."""

    first: Sequence[ast.AST]
    rest: Sequence[ast.AST] = ()
    names: frozenset[str] = frozenset()
    more: Runs = Runs.ONCE


def parts_of(node: ast.AST, runs: Runs) -> Parts:
    """The parts of an expression that runs as often as runs says."""
    if isinstance(node, ast.IfExp):
        perhaps = max(runs, Runs.PERHAPS)
        return Parts([node.test], [node.body, node.orelse], more=perhaps)
    if isinstance(node, ast.BoolOp):
        return Parts(node.values[:1], node.values[1:], more=max(runs, Runs.PERHAPS))
    if isinstance(node, ast.Compare):
        # a < b < c evaluates c only when a < b holds.
        first = [node.left, *node.comparators[:1]]
        return Parts(first, node.comparators[1:], more=max(runs, Runs.PERHAPS))
    if isinstance(node, COMPREHENSIONS):
        outer = node.generators[:1]
        inner = [part for part in ast.iter_child_nodes(node) if part not in outer]
        targets = [n for g in node.generators for n in ast.walk(g.target)]
        return Parts(
            [generator.iter for generator in outer],
            [*(test for generator in outer for test in generator.ifs), *inner],
            frozenset(n.id for n in targets if isinstance(n, ast.Name)),
            Runs.PER_ITEM,
        )
    if isinstance(node, ast.Lambda):
        # The key of sorted(), written for each of the two items compared.
        names = {n.arg for n in ast.walk(node.args) if isinstance(n, ast.arg)}
        return Parts([], [node.body], frozenset(names), max(runs, Runs.AGAIN))
    return Parts([*ast.iter_child_nodes(node)])


@dataclass(frozen=True)
class Around:
    """The names around a piece of code: the Step Functions variable of each
    Python name that cannot be one as it is, and what the comprehensions and
    the blocks around it bind."""

    spellings: Mapping[str, str]
    inner: tuple[str, ...] = ()


def bound_names(
    names: Collection[str],
    bindings: Mapping[str, Expr],
    hidden: Mapping[str, Expr | None],
) -> dict[str, Expr | None]:
    """The names that parts of an expression bind, each with what the machine
    binds it to, once a part inside them binds names too."""
    return {**{name: bindings.get(name) for name in names}, **hidden}


def argument_read(
    name: str, bindings: Mapping[str, Expr], arguments: Mapping[str, ast.expr]
) -> ast.expr | None:
    """The argument a name stands for in a function called in an expression, or
    None for any other name, a variable of the same name included."""
    return None if name in bindings else arguments.get(name)


def machine_bindings(
    bindings: Mapping[str, Expr], hidden: Mapping[str, Expr | None]
) -> dict[str, Expr]:
    """What the machine binds the names to, without what the parts of the
    expression bind."""
    names = {**bindings, **hidden}
    return {name: value for name, value in names.items() if value is not None}


def written_in(node: ast.Call, inlining: Container[str]) -> str | None:
    """The function whose value a call would be, if it is one, unless the value
    is of a function being written in already."""
    if isinstance(node.func, ast.Name) and node.func.id not in inlining:
        return node.func.id
    return None


def reads_arguments(given: Sequence[Runs], returned: Sequence[Runs]) -> bool:
    """Whether the first call that makes a state of an expression is in the
    value a function returns, where it reads the arguments of the function,
    given how often each such call in the arguments and in the value runs."""
    return not given and bool(returned) and returned[0] is Runs.ONCE


def runs_given(runs: Runs, arguments: Sequence[Expr]) -> Runs:
    """How often the value a function returns runs, given its arguments."""
    # The value is written in a block that binds an argument that changes, which
    # a state cannot read.
    return Runs.AGAIN if any(argument.volatile for argument in arguments) else runs


def declared_as(
    value: Expr, declared: ast.expr | None, typed: Mapping[str, Type]
) -> Found:
    """A value of the type its annotation declares, if it has one."""
    if declared is None:
        return value
    kind = annotation(declared, typed)
    if isinstance(kind, AnnotationError):
        return CompileError(str(kind), kind.node)
    return replace(value, type=kind)


# The Context Object, as sfnx.context reads it.
CONTEXT_OBJECT = expression("$states.context", type=CONTEXT)


def hides(around: Around, reads: Sequence[Expr]) -> set[str]:
    """The names a parameter or a block's variable would hide: the
    variables of reads, any other name their code reads, and what the
    comprehensions and blocks around it bind."""
    return (
        {spelling(name, around.spellings) for read in reads for name in read.variables}
        | {name for read in reads for name in VARIABLE.findall(read.code)}
        | set(around.inner)
    )


def parameter(around: Around, base: str, reads: Sequence[Expr]) -> str:
    """A name for a JSONata function parameter that hides nothing the
    function reads."""
    return unused(base, hides(around, reads))


def unnamed(value: Expr) -> bool:
    """Whether code that reads a value more than once needs a name for it.
    One that is already a variable has one."""
    return VARIABLE.fullmatch(value.code) is None


def is_context(node: ast.expr, names: dict[str, str]) -> bool:
    """Whether an expression names the Context Object, as sfnx exports it."""
    return qualified(node, names) == "sfnx.context"


def including(around: Around, names: Iterable[str]) -> Around:
    """The names around code where JSONata binds more of them, as it spells
    them."""
    return replace(around, inner=(*around.inner, *names))


def beside(around: Around, bindings: Sequence[tuple[str, Expr]]) -> Around:
    """The names around the code of a block, after its bindings."""
    return including(around, (name for name, _ in bindings))


def once(
    around: Around,
    values: Sequence[Expr],
    reads: Sequence[Expr] = (),
    *,
    always: bool = False,
) -> tuple[list[tuple[str, Expr]], list[Expr]]:
    """values that the code being built writes more than once. One that
    may change when it is evaluated again, as $random() does, is bound to
    a variable at the start of a block, which block() then puts around the
    code: `($v := $random(); $v - 3 * $floor($v / 3))`. always binds every
    value, for code that reads one several times and would be long or hard
    to follow written out. Gives the bindings and the values, with the
    variable in the place of each value bound. The variable hides nothing
    the block reads: the values, reads, and what the comprehensions and
    blocks around it bind."""
    taken = hides(around, [*values, *reads])
    bindings: list[tuple[str, Expr]] = []
    arguments: list[Expr] = []
    for value in values:
        if not (always or value.volatile):
            arguments.append(value)
            continue
        name = unused("v", taken)
        taken.add(name)
        bindings.append((name, value))
        # Reading the variable reads the value bound, which block()
        # counts where it may fail.
        arguments.append(
            expression(
                "$" + name,
                value.variables,
                type=value.type,
                boolean=value.boolean,
                defined=value.defined,
                total=True,
            )
        )
    return bindings, arguments


def written_literal(value: object, node: ast.expr) -> Found:
    """A constant written in the source, at node, as a JSON scalar."""
    if isinstance(value, (int, float)) and not json_number(value):
        return CompileError("JSON numbers are finite; write a smaller number", node)
    if value is None or isinstance(value, (bool, int, float, str)):
        return literal(value)
    return CompileError(
        "only JSON values are supported: numbers, strings, True, False and None",
        node,
    )


def constant_text(node: ast.AST | None) -> str | None:
    """The text a node writes as a string, or None for any other node."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def unread(
    node: ast.Name, expired: Container[str], partial: Container[str]
) -> CompileError | None:
    """What is wrong with reading a name that holds nothing here, though the
    machine assigns it somewhere."""
    if node.id in expired:
        return CompileError(
            f"{node.id} is the loop variable and ends with the loop; "
            "assign it to another variable inside the loop",
            node,
        )
    if node.id in partial:
        return CompileError(
            f"{node.id} is not assigned on every path to here; assign it "
            "before the if, loop or try, or on every path",
            node,
        )
    return None


def arguments_past(arguments: Mapping[str, ast.expr], name: str) -> dict[str, ast.expr]:
    """The arguments that the one written for a parameter may read: those of the
    others, as its own name in it is a variable where the call is written."""
    return {other: value for other, value in arguments.items() if other != name}


def unassigned(
    node: ast.Name, isolated: str | None, local: Container[str]
) -> CompileError:
    """The error for a name that nothing assigns before it is read: isolated is
    the function of a distributed_map being compiled, if any, and local the
    names it assigns."""
    if isolated is not None and node.id not in local:
        return CompileError(
            f"{node.id} is outside {isolated}, which distributed_map runs "
            "as a child execution that cannot read it; pass it with "
            f'args={{"{node.id}": {node.id}}}',
            node,
        )
    return CompileError(
        f"{node.id} is not assigned here; assign it before this line", node
    )


def class_name_of(node: ast.expr, bound: Container[str]) -> ast.Call | None:
    """The type(e) call of type(e).__name__, or None for another expression."""
    if (
        isinstance(node, ast.Attribute)
        and node.attr == "__name__"
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "type"
        and "type" not in bound
    ):
        return node.value
    return None


def unsupported(node: ast.expr) -> CompileError:
    """The error for an expression the language leaves out."""
    if isinstance(node, ast.Tuple):
        return CompileError("JSON has no tuples; write a list: [a, b]", node)
    if isinstance(node, (ast.SetComp, ast.GeneratorExp)):
        return CompileError(
            "JSON has lists only; write a list comprehension: [x for x in xs]",
            node,
        )
    name = type(node).__name__
    return CompileError(
        EXPRESSIONS.get(name, f"{name} expressions are not supported"), node
    )


def known_kind(
    node: ast.expr, value: Expr, hint: str, purpose: str
) -> str | CompileError:
    """The one type an operation depends on."""
    if value.type is None:
        parameter = value.code == "$states.context.Execution.Input"
        return CompileError(unknown(node, hint, purpose, parameter), node)
    if value.type.kind is None:
        return CompileError(several(node, value.type), node)
    return value.type.kind


def of_kind(node: ast.expr, value: Expr, kind: str, rule: str) -> Found:
    """A value that must be of one kind when its type is known."""
    if value.type is None or value.type.kinds == {kind}:
        return value
    if value.type.kind is None:
        return CompileError(several(node, value.type), node)
    return CompileError(
        f"{written_as(node)} is {article(value.type.kind)}; {rule}", node
    )


def numeric(node: ast.expr, value: Expr, operator: str) -> Found:
    """An operand that must be a number when its type is known."""
    if value.type is None or value.type.kinds == {NUMBER}:
        return value
    if value.type.kind is None:
        return CompileError(several(node, value.type), node)
    return CompileError(
        f"{written_as(node)} is {article(value.type.kind)}, and {operator} takes "
        f"numbers; convert it with float({written_as(node)})",
        node,
    )


def numbers(node: ast.expr, value: Expr, name: str) -> Found:
    """The list sum(), max() or min() takes: JSONata's functions take numbers
    only, so a list known to hold anything else is rejected."""
    listed = of_kind(node, value, ARRAY, f"{name}() takes a list of numbers")
    items = value.type.items if value.type else None
    if isinstance(listed, CompileError) or items is None or items.kinds == {NUMBER}:
        return listed
    return CompileError(
        f"the items of {written_as(node)} are {items.describe()}; {name}() "
        f"takes numbers here, as JSONata's ${name} does",
        node,
    )


def container(node: ast.expr, value: Expr, kind: str, rule: str) -> CompileError | None:
    """What is wrong with a value that a key or a position looks into."""
    if value.type is None or kind in value.type.kinds:
        return None
    return CompileError(
        f"{written_as(node)} is {article(value.type.describe())}; {rule}", node
    )


def unpacked_dict(node: ast.expr, value: Expr) -> Found:
    """A dict ** unpacks: a value known to be anything else is rejected,
    and one of unknown type is merged as it is, as a hand-writer writes
    $merge([$x, ...]) of what is meant to be an object."""
    if value.type is None or value.type.kinds == {OBJECT}:
        return value
    if value.type.kind is None:
        return CompileError(several(node, value.type), node)
    return CompileError(
        f"{written_as(node)} is {article(value.type.kind)}; ** unpacks dicts",
        node,
    )


def mapping(entries: Sequence[tuple[str | None, Expr]]) -> Expr:
    """A dict literal, given its keys in order, None for a dict ** unpacks.
    With ** it is $merge of the unpacked dicts and the runs of keys between
    them, where a later key wins."""
    parts: list[Expr] = []
    # A key written again keeps its place and takes the later value, as in
    # Python; JSONata fails for an object with a key twice.
    run: dict[str, Expr] = {}
    for key, value in entries:
        if key is not None:
            run[key] = value
            continue
        if run:
            parts.append(obj([*run.items()]))
            run = {}
        parts.append(value)
    if not parts:
        return obj([*run.items()])
    if run:
        parts.append(obj([*run.items()]))
    elif len(parts) == 1:
        # A JSON value is a copy already.
        return replace(parts[0], type=parts[0].type or of(OBJECT))
    return call("merge", [listed_as_written(parts)], of(OBJECT))


def listed_as_written(values: Sequence[Expr]) -> Expr:
    """The array of values a function takes as its one argument, each one an
    item of it that JSONata does not have to keep apart."""
    code = "[" + ", ".join(value.code for value in values) + "]"
    return expression(code, uses([*values]))


def object_key(key: ast.expr) -> str | CompileError:
    """A key of a dict literal."""
    text = constant_text(key)
    if text is None:
        return CompileError(
            "JSON object keys are strings; write the key in quotes", key
        )
    return text


def check_tested(node: ast.expr, value: Expr) -> CompileError | None:
    """A list is tested by counting it and any other value by $boolean, so
    a value whose type may be a list or another type besides None has no
    one test without testing the type at run time."""
    if value.type is None:
        return None
    kinds = value.type.kinds
    if ARRAY not in kinds or kinds <= {ARRAY, NULL}:
        return None
    spelled = written_as(node)
    return CompileError(
        f"{spelled} may be {value.type.describe()}, and a list is tested "
        "by whether it has items, any other value by $boolean: test "
        f"isinstance({spelled}, list) first, or compare what the test asks",
        node,
    )


def has_items(value: Expr) -> Expr:
    """An array is truthy when it holds anything, whatever the items are.
    $count() gives a number, which > compares with 0 without failing."""
    count = call("count", [value], of(NUMBER))
    counted = binary(count, ">", literal(0), COMPARE, of(BOOLEAN), True)
    return replace(counted, total=value.total)


def truth(node: ast.expr, value: Expr, around: Around) -> Found:
    """A JSON boolean for a test of a whole value: a list is counted, as
    what a test of a list asks is whether it has items, a list or None is
    a list that is there and has items, and any other value, an unknown
    type included, is read by $boolean, which is what such a test means.
    The type is never tested at run time to choose between them, so a
    value that may be a list or another type besides None is rejected."""
    if value.boolean:
        return value
    problem = check_tested(node, value)
    if problem is not None:
        return problem
    if value.type is not None and value.type.kind == ARRAY:
        return has_items(value)
    if value.type is not None and value.type.kinds == {ARRAY, NULL}:
        bindings, (bound,) = once(around, [value], always=unnamed(value))
        there = binary(bound, "!=", literal(None), COMPARE, of(BOOLEAN), True)
        test = binary(there, "and", has_items(bound), AND, of(BOOLEAN), True)
        return block(bindings, test)
    return call("boolean", [value], of(BOOLEAN), boolean=True)


def cast(node: ast.expr, value: Expr, around: Around) -> Found:
    """An operand of JSONata's and, or and $not, which cast it as $boolean
    does, so it is written as it is; a list is counted, as truth() counts
    it."""
    problem = check_tested(node, value)
    if problem is not None:
        return problem
    if value.type is not None and ARRAY in value.type.kinds:
        return truth(node, value, around)
    return value


def written_test(node: ast.expr, names: dict[str, str]) -> bool:
    """Whether a test reads a jsonata() call, whose expression is the test
    as written, as a hand-writer writes a JSONata test into a Condition:
    nothing is added to read a missing value or Python's truth, and an
    expression that gives no boolean fails in Step Functions, which the
    writer fixes. The value itself stays what it is, so the passes do
    not take it for a boolean where they merge tests."""
    return isinstance(node, ast.Call) and qualified(node.func, names) == "sfnx.jsonata"


def negation(
    node: ast.expr, value: Expr, names: dict[str, str], around: Around
) -> Found:
    """not of an operand."""
    boolean = of(BOOLEAN)
    if written_test(node, names):
        return call("not", [value], boolean, boolean=True)
    if value.type and value.type.kind == ARRAY:
        count = call("count", [value], of(NUMBER))
        return binary(count, "=", literal(0), COMPARE, boolean, True)
    tested = cast(node, value, around)
    if isinstance(tested, CompileError):
        return tested
    return call("not", [tested], boolean, boolean=True)


def signed_number(node: ast.UnaryOp) -> Found | None:
    """A number written with a minus sign, or the error for an operator other
    than the minus; None for the minus of any other value."""
    operand = node.operand
    if isinstance(node.op, ast.UAdd):
        return CompileError(f"remove the unary +; write {written_as(operand)}", node)
    if not isinstance(node.op, ast.USub):
        return CompileError(
            "JSONata has no bitwise operators; compute it in a Lambda task", node
        )
    if (
        isinstance(operand, ast.Constant)
        and isinstance(operand.value, (int, float))
        and not isinstance(operand.value, bool)
    ):
        return written_literal(-operand.value, node)
    return None


ARITHMETIC: dict[type[ast.operator], str] = {
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.Mod: "%",
    ast.FloorDiv: "//",
    ast.Pow: "**",
}


def arithmetic_symbol(node: ast.BinOp) -> str | CompileError:
    """The operator of arithmetic other than +."""
    symbol = ARITHMETIC.get(type(node.op))
    if symbol is None:
        return CompileError(
            "JSONata has no bitwise or matrix operators; compute it in a Lambda task",
            node,
        )
    template = constant_text(node.left)
    if symbol == "%" and template is not None:
        # A string on the left is formatting, not the remainder, and the
        # message about numbers would send the writer to convert it.
        return CompileError(formatting(template, node.right), node)
    return symbol


def there(found: Sequence[object | None]) -> list[bool]:
    """Which of the values are not None."""
    return [value is not None for value in found]


def average_of(node: ast.BinOp) -> ast.expr | None:
    """The list of sum(xs) / len(xs), which is $average, or None for another
    operation."""
    left, right = node.left, node.right
    if (
        isinstance(node.op, ast.Div)
        and isinstance(left, ast.Call)
        and isinstance(right, ast.Call)
        and isinstance(left.func, ast.Name)
        and isinstance(right.func, ast.Name)
        and left.func.id == "sum"
        and right.func.id == "len"
        and len(left.args) == 1
        and len(right.args) == 1
        and not left.keywords
        and not right.keywords
        and source_of(left.args[0]) == source_of(right.args[0]) is not None
    ):
        return left.args[0]
    return None


def arithmetic(symbol: str, left: Expr, right: Expr, around: Around) -> Expr:
    """Two numbers put together with an operator of ARITHMETIC."""
    number = of(NUMBER)
    if symbol == "-":
        return binary(left, "-", right, ADD, number)
    if symbol == "*":
        return binary(left, "*", right, MULTIPLY, number)
    if symbol == "**":
        return call("power", [left, right], number)
    a, b = written_number(left), written_number(right)
    if (
        symbol in {"//", "%"}
        and type(a) is int
        and type(b) is int
        and b != 0
        and max(abs(a), abs(b)) <= EXACT
    ):
        # Integers a double holds exactly give Python's quotient and
        # remainder, as a hand-writer writes 1 for 3 // 2.
        return literal(a // b if symbol == "//" else a % b)
    # A divisor of zero is the writer's to keep out, as in Python, so
    # nothing tests for it: Step Functions gives "Infinity", "-Infinity"
    # or "NaN" for / and //, and fails % in place (measured).
    if symbol != "%":
        quotient = binary(left, "/", right, MULTIPLY, number)
        return call("floor", [quotient], number) if symbol == "//" else quotient
    # Python's % takes the sign of the divisor; JSONata's takes the dividend's.
    # Both sides are written twice.
    bindings, (left, right) = once(around, [left, right])
    quotient = call("floor", [binary(left, "/", right, MULTIPLY, number)], number)
    product = binary(right, "*", quotient, MULTIPLY, number)
    return block(bindings, binary(left, "-", product, ADD, number))


def addition(node: ast.BinOp, left: Expr, right: Expr) -> Found:
    """a + b of two numbers, two strings or two lists."""
    kinds: set[str] = set()
    for operand, value in ((node.left, left), (node.right, right)):
        if value.type is None:
            continue
        if value.type.kind is None:
            return CompileError(several(operand, value.type), operand)
        kinds.add(value.type.kind)
    if not kinds:
        hint = written_kind(node.left) or written_kind(node.right) or "float"
        return CompileError(
            unknown(node.left, hint, "+ adds numbers, joins strings or lists"),
            node.left,
        )
    if len(kinds) > 1:
        return CompileError(
            f"+ cannot join {' and '.join(sorted(kinds))}; convert one side "
            "with str(...) or float(...)",
            node,
        )
    if kinds == {NUMBER}:
        return binary(left, "+", right, ADD, of(NUMBER))
    if kinds == {STRING}:
        return binary(left, "&", right, ADD, of(STRING))
    if kinds == {ARRAY}:
        joined = union(left.type, right.type)
        items = joined.items if joined else None
        return call("append", [left, right], of(ARRAY, items=items))
    return CompileError(
        f"+ takes numbers, strings or lists, not {article(''.join(kinds))}", node
    )


# The types a test proves for variables, by name.
type Proven = dict[str, Type]


def retyped(bindings: dict[str, Expr], types: Proven) -> dict[str, Expr]:
    """What the variables hold where a test proved the types."""
    proven = {
        name: replace(bindings[name], type=kind)
        for name, kind in types.items()
        if name in bindings
    }
    return {**bindings, **proven}


def proven_after(operator: ast.boolop, proven: tuple[Proven, Proven]) -> Proven:
    """What the operands of and, or or, after one know of it: the right side
    of `x is not None and x > 0` only runs when x is not None."""
    when, unless = proven
    return when if isinstance(operator, ast.And) else unless


def narrowing(node: ast.expr, bindings: dict[str, Expr]) -> tuple[Proven, Proven]:
    """The types a test proves for variables when it holds and when it
    does not."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        when, unless = narrowing(node.operand, bindings)
        return unless, when
    if isinstance(node, ast.BoolOp):
        proven: Proven = {}
        for operand in node.values:
            found = narrowing(operand, retyped(bindings, proven))
            proven = {**proven, **proven_after(node.op, found)}
        return (proven, {}) if isinstance(node.op, ast.And) else ({}, proven)
    subject, kinds = tested(node)
    if subject is None or subject not in bindings:
        return {}, {}
    declared = bindings[subject].type
    when = {subject: restrict(declared, kinds)}
    unless = {} if declared is None else {subject: exclude(declared, kinds)}
    if isinstance(node, ast.Compare) and isinstance(node.ops[0], ast.IsNot):
        return unless, when
    return when, unless


def junction(
    node: ast.BoolOp, values: Sequence[Expr], names: dict[str, str], around: Around
) -> Found:
    """and and or as a test, of their operands."""
    either = isinstance(node.op, ast.Or)
    operator, precedence = ("or", OR) if either else ("and", AND)
    result: Expr | None = None
    for operand, value in zip(node.values, values, strict=False):
        test = value if written_test(operand, names) else cast(operand, value, around)
        if isinstance(test, CompileError):
            return test
        result = (
            test
            if result is None
            else binary(result, operator, test, precedence, of(BOOLEAN), True)
        )
    # and and or read a missing operand as false (measured), so they
    # give a boolean. Of nothing, or is false and and is true.
    return literal(not either) if result is None else replace(result, defined=True)


def chosen(
    node: ast.BoolOp, values: Sequence[Expr], names: dict[str, str], around: Around
) -> Found:
    """and and or as a value: `a or b` is a when a is truthy and b otherwise,
    which writes a twice."""
    if all(v.boolean for v in values):
        return junction(node, values, names, around)
    either = isinstance(node.op, ast.Or)
    result = values[-1]
    pairs = list(zip(node.values, values, strict=False))
    for operand, value in reversed(pairs[:-1]):
        given = value.type
        if either and given and NULL in given.kinds:
            # null is falsy, so or never gives it: x or [] is a list.
            given = exclude(given, frozenset({NULL})) if given.kind != NULL else None
            kind = union(given, result.type) if given else result.type
        else:
            kind = union(given, result.type)
        # A conditional casts its test as $boolean does, so the value is
        # its own test, written twice where it is a path, as a
        # hand-writer writes `a ? a : b`, and bound first where longer.
        bindings, (value,) = once(around, [value], [result], always=longer(value))
        test = cast(operand, value, beside(around, bindings))
        if isinstance(test, CompileError):
            return test
        then, otherwise = (value, result) if either else (result, value)
        result = block(bindings, conditional(test, then, otherwise, kind))
    return result


def longer(value: Expr) -> bool:
    """Whether a value is more than a path of plain names from a variable, so
    that code which reads it twice binds it first."""
    return SIMPLE_PATH.fullmatch(value.code) is None


def datetimes_compared(
    node: ast.Compare, moments: Sequence[bool]
) -> CompileError | None:
    """What is wrong with a comparison, where moments says of each operand
    whether it is a datetime. A datetime is not a JSON value to compare with
    anything else."""
    if not any(moments):
        return None
    if not all(isinstance(op, tuple(COMPARISONS)) for op in node.ops):
        return CompileError("datetimes are compared with ==, !=, <, <=, > and >=", node)
    for operand, moment in zip([node.left, *node.comparators], moments, strict=False):
        if not moment:
            return CompileError(
                f"{written_as(operand)} is not a datetime; a datetime is compared "
                "only with another",
                operand,
            )
    return None


@dataclass(frozen=True)
class Compared:
    """An operand of a comparison: its value and, where it is d.get(key)
    with no default, the key as it is read, undefined where it is missing."""

    node: ast.expr
    value: Expr
    read: Expr | None = None


def defaultless(node: ast.expr) -> tuple[ast.expr, ast.expr] | None:
    """The dict and the key of d.get(key) with no default, or None."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and len(node.args) == 1
        and not node.keywords
    ):
        return node.func.value, node.args[0]
    return None


def compared_with(one: Compared, other: Expr) -> Expr:
    """The value of an operand, or its key as it is read where it is compared
    with = to a value written in the source other than None: = is false for a
    missing key as it is for the null get() gives there (measured), so testing
    for the key first changes nothing, and a hand-writer does not."""
    template = other.template
    if (
        one.read is not None
        and isinstance(template, (bool, int, float, str))
        and not (isinstance(template, str) and template.startswith("{%"))
    ):
        return one.read
    return one.value


def chain(
    operators: Sequence[ast.cmpop], operands: Sequence[Compared], around: Around
) -> Found:
    """The comparisons of the operands, each with the next by the operator
    between them, joined with and. a < b < c is a < b and b < c, which writes b
    twice, so a b that changes on evaluation is bound first, in a block that
    holds the comparisons from b on: a < b and ($v := c; b < $v and $v < d)."""
    tests: list[Expr] = []
    for position, operator in enumerate(operators):
        if position + 1 >= len(operands):
            break
        left, right = operands[position], operands[position + 1]
        if right.value.volatile and position < len(operators) - 1:
            reads = [left.value, *(operand.value for operand in operands[1:])]
            bindings, (bound,) = once(around, [right.value], reads)
            rest = chain(
                operators[position:],
                [
                    left,
                    replace(right, value=bound, read=None),
                    *operands[position + 2 :],
                ],
                beside(around, bindings),
            )
            if isinstance(rest, CompileError):
                return rest
            tests.append(block(bindings, rest))
            break
        test = comparison(operator, left, right)
        if isinstance(test, CompileError):
            return test
        tests.append(test)
    return conjunction(tests)


def comparison(operator: ast.cmpop, one: Compared, other: Compared) -> Found:
    """One comparison of two operands."""
    left_node, left, right_node, right = one.node, one.value, other.node, other.value
    boolean = of(BOOLEAN)
    if isinstance(operator, (ast.Eq, ast.NotEq)):
        return equality(operator, one, other)
    if isinstance(operator, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
        return ordering(operator, one, other)
    if isinstance(operator, (ast.In, ast.NotIn)):
        test = membership(left_node, left, right_node, right)
        if isinstance(operator, ast.In) or isinstance(test, CompileError):
            return test
        return call("not", [test], boolean, boolean=True)
    if isinstance(right_node, ast.Constant) and isinstance(right_node.value, bool):
        # = compares a boolean only with a boolean, as is does: 0 = false is
        # false. A missing value makes = false, so is not negates it rather
        # than use !=, which is false for a missing value too.
        test = binary(compared_with(one, right), "=", right, COMPARE, boolean, True)
        if isinstance(operator, ast.IsNot):
            return call("not", [test], boolean, boolean=True)
        return test
    if not (isinstance(right_node, ast.Constant) and right_node.value is None):
        return CompileError(
            "is compares with None, True or False only; compare values with ==",
            right_node,
        )
    # = and != are false for a missing value (measured), so a missing
    # value is neither None nor not None.
    symbol = "!=" if isinstance(operator, ast.IsNot) else "="
    return binary(left, symbol, literal(None), COMPARE, boolean, True)


def ordering(operator: ast.cmpop, one: Compared, other: Compared) -> Found:
    """<, <=, > and >= of two numbers or two strings."""
    kinds: set[str] = set()
    for operand in (one, other):
        declared = operand.value.type
        if declared is None:
            continue
        if declared.kind is None:
            return CompileError(several(operand.node, declared), operand.node)
        if declared.kind not in {NUMBER, STRING}:
            return CompileError(
                f"{written_as(operand.node)} is {article(declared.kind)}; "
                "JSONata orders only numbers and strings",
                operand.node,
            )
        kinds.add(declared.kind)
    if len(kinds) > 1:
        return CompileError(
            "a number and a string cannot be ordered; convert one side "
            "with str(...) or float(...)",
            one.node,
        )
    symbol = COMPARISONS.get(type(operator), "<")
    return binary(one.value, symbol, other.value, COMPARE, of(BOOLEAN), True)


def equality(operator: ast.cmpop, one: Compared, other: Compared) -> Expr:
    """a == b and a != b: JSONata's = and !=, which are false where an
    operand is missing (measured), so the result is always a boolean."""
    left, right = one.value, other.value
    if isinstance(operator, ast.Eq):
        left = compared_with(one, right)
        right = compared_with(other, left)
    symbol = "=" if isinstance(operator, ast.Eq) else "!="
    test = binary(left, symbol, right, COMPARE, of(BOOLEAN), True)
    return replace(test, defined=True)


def membership(
    left_node: ast.expr, left: Expr, right_node: ast.expr, right: Expr
) -> Found:
    """left in right."""
    boolean = of(BOOLEAN)
    key = constant_text(left_node)
    # A literal string asks for a key, as a literal string subscript does,
    # so `"coupon" in input` needs no annotation.
    kind = (
        OBJECT
        if key is not None and right.type is None
        else known_kind(right_node, right, "list", "in depends on the container")
    )
    if isinstance(kind, CompileError):
        return kind
    if kind == ARRAY:
        return binary(left, "in", right, COMPARE, boolean, True)
    if kind == OBJECT:
        member = (
            call("lookup", [right, left], None) if key is None else field(right, key)
        )
        return call("exists", [member], boolean, boolean=True)
    if kind == STRING:
        return call("contains", [right, left], boolean, boolean=True)
    return CompileError(
        f"{written_as(right_node)} is {article(kind)}; in looks into lists, dicts "
        "and strings",
        right_node,
    )


def context_field(
    key: ast.expr, parent: Type, name: str, token_readable: bool
) -> CompileError | None:
    """What is wrong with reading a key of the Context Object here."""
    known = [k for k, _ in parent.fields or ()]
    if name not in known:
        close = difflib.get_close_matches(name, known, n=1)
        hint = f"; did you mean {close[0]}?" if close else ""
        return CompileError(
            f"the Context Object has no {name} here{hint} (it has {', '.join(known)})",
            key,
        )
    if parent == CONTEXT and name == "Map":
        return CompileError(
            "Map.Item is readable only where a Map selects its items; "
            "the function a map calls receives the item and its index",
            key,
        )
    if parent == CONTEXT and name == "Task" and not token_readable:
        return CompileError(
            "the task token exists only in the arguments of a "
            ".waitForTaskToken, .sync or .sync:2 task",
            key,
        )
    return None


def key_read(value: Expr, node: ast.expr, name: str, token_readable: bool) -> Found:
    """value[name] of a key written in the source, at node."""
    if value.type is not None and value.type in CONTEXT_OBJECTS:
        problem = context_field(node, value.type, name, token_readable)
        if problem is not None:
            return problem
    return field(value, name)


STRING_KEYS = "string keys look into dicts"


def written_key(
    node: ast.Subscript, value: Expr, name: str, token_readable: bool
) -> Found:
    """d["name"]."""
    problem = container(node.value, value, OBJECT, STRING_KEYS)
    return problem or key_read(value, node.slice, name, token_readable)


def item_at(node: ast.Subscript, value: Expr, position: Expr, around: Around) -> Found:
    """value[position], a key or a position that is read when it runs, or a
    number written in the source."""
    key = node.slice
    values = value.type.values if value.type else None
    key_kind = None if position.type is None else known_kind(key, position, "str", "")
    if isinstance(key_kind, CompileError):
        return key_kind
    looked_up = call("lookup", [value, position], values)
    if key_kind == STRING:
        return container(node.value, value, OBJECT, STRING_KEYS) or looked_up
    if key_kind is None:
        kind = known_kind(
            node.value, value, "list", "a variable key depends on the container"
        )
        if isinstance(kind, CompileError):
            return kind
        if kind == OBJECT:
            return looked_up
    elif key_kind != NUMBER:
        return CompileError(
            f"{written_as(key)} is {article(key_kind)}; "
            "keys are strings and positions are numbers",
            key,
        )
    if value.type is not None and value.type.kinds == {STRING}:
        return call("substring", [value, position, literal(1)], of(STRING))
    problem = container(
        node.value, value, ARRAY, "positions look into lists and strings"
    )
    if problem is not None:
        return problem
    if not reads_context(position.code):
        return index(value, position)
    # A position that may read the context would read each item inside
    # the filter, so it is bound before it, and a list that is more than
    # a variable before the position, as Python evaluates the list first.
    first = [value] if unnamed(value) else []
    bindings, bound = once(around, [*first, position], always=True)
    return block(bindings, index(bound[0] if first else value, bound[-1]))


@dataclass(frozen=True)
class Bound:
    """A slice bound: amount is a position from the start, or with back, the
    count back from the end that a minus sign in the source wrote."""

    amount: Expr
    back: bool


def backwards(key: ast.Slice) -> bool:
    """Whether a slice is [::-1]."""
    return (
        key.lower is None
        and key.upper is None
        and key.step is not None
        and source_of(key.step) == "-1"
    )


def sliced_kind(node: ast.expr, value: Expr, key: ast.Slice) -> str | CompileError:
    """The type of what a slice is taken of."""
    kind = known_kind(node, value, "list", "a slice depends on the type")
    if isinstance(kind, CompileError):
        return kind
    if kind not in {ARRAY, STRING}:
        return CompileError(
            f"{written_as(node)} is {article(kind)}; slices take lists and strings",
            node,
        )
    if key.step is not None and not backwards(key):
        return CompileError(
            "a slice takes no step other than xs[::-1]; loop with range() over "
            "the positions you need: for i in range(0, len(xs), 2): x = xs[i]",
            key.step,
        )
    return kind


def bound_written(node: ast.expr) -> tuple[ast.expr, bool]:
    """The number a slice bound is written with, and whether a minus sign
    written before it counts it back from the end."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return node.operand, True
    return node, False


def bound_at(amount: Expr, back: bool) -> Bound:
    """A slice bound of an amount, which back says is counted from the end. A 0
    written out is the start with a minus sign too, as -0 is 0."""
    return Bound(amount, back and amount.template != 0)


def items_between(
    value: Expr, lower: Bound | None, upper: Bound | None, around: Around
) -> Expr:
    """xs[a:b]. A bound written with a minus sign counts back from the end;
    any other bound is a position from the start."""
    size = call("count", [value], of(NUMBER))
    reads = [value, *(b.amount for b in (lower, upper) if b)]
    position = parameter(around, "i", reads)
    at = expression("$" + position, type=of(NUMBER))
    tests = []
    if lower is not None and (lower.back or written(lower) != 0):
        start = offset(size, lower)
        tests.append(binary(at, ">=", start, COMPARE, of(BOOLEAN), True))
    if upper is not None:
        end = offset(size, upper)
        tests.append(binary(at, "<", end, COMPARE, of(BOOLEAN), True))
    if not tests:
        # A JSON value is a copy already.
        return value
    test = conjunction(tests)
    item = value.type.items if value.type else None
    predicate = function([parameter(around, "v", [value, test]), position], test)
    found = call("filter", [value, predicate], value.type)
    return as_list(found, may_be_list(item), of(ARRAY, items=item))


def as_list(value: Expr, holds_lists: bool, type: Type) -> Expr:
    """What a function of JSONata gives as a list: one item as itself and none as
    nothing, which brackets turn into a list. Brackets would merge a single
    result that is a list, so one that may hold lists is kept as an array with
    [] and appended to an empty one."""
    code = f"$append([], {value.code}[])" if holds_lists else f"[{value.code}]"
    return expression(code, value.variables, type=type, constructor=True)


def characters_between(text: Expr, lower: Bound | None, upper: Bound | None) -> Expr:
    """s[a:b] as $substring, which counts a negative start from the end,
    with its length always given: without one, Step Functions fails at
    most starts on text with characters outside the Basic Multilingual
    Plane."""
    if lower is None and upper is None:
        return text
    start = lower or Bound(literal(0), back=False)
    size = size_between(call("length", [text], of(NUMBER)), start, upper)
    return call("substring", [text, signed(start), size], of(STRING))


def size_between(length: Expr, start: Bound, upper: Bound | None) -> Expr:
    """How many characters $substring takes for s[a:b] of a text of a length."""
    if upper is None:
        return start.amount if start.back else length
    if not start.back:
        return (
            difference(length, sum_of(upper.amount, start.amount))
            if upper.back
            else difference(upper.amount, start.amount)
        )
    # $substring starts a count back past the beginning at the beginning and
    # still takes the whole size, where Python takes only the characters
    # before the end: s[-a:-b] holds a - b characters, s[-a:b] those between a
    # from the end and b, and either holds no more than the characters before
    # its end.
    size = (
        difference(start.amount, upper.amount)
        if upper.back
        else difference(sum_of(upper.amount, start.amount), length)
    )
    if type(size.template) is int and size.template <= 0:
        return size
    before = difference(length, upper.amount) if upper.back else upper.amount
    return call("min", [array([size, before])], of(NUMBER))


def named_argument(node: ast.Call) -> ast.expr | CompileError:
    """The error whose name type(e).__name__ reads."""
    if len(node.args) != 1 or node.keywords:
        return CompileError("type() takes one argument: type(e).__name__", node)
    return node.args[0]


def error_name(node: ast.expr, caught: Expr) -> Found:
    """type(e).__name__ of a caught error: the Error of its error output,
    which is the name Python gives its class, or the name the class
    declares with error = "..."."""
    if caught.type != ERROR_OUTPUT:
        return CompileError(
            "type(x).__name__ reads the name of a caught error here: "
            "except Exception as e: ... type(e).__name__",
            node,
        )
    return field(caught, "Error")


def unknown(node: ast.expr, hint: str, purpose: str, parameter: bool = False) -> str:
    text = written_as(node)
    if parameter:
        return (
            f"{purpose}, so the type of {text} must be known; annotate the "
            f"parameter: def ...({text}: {hint})"
        )
    if isinstance(node, ast.Name):
        return (
            f"{purpose}, so the type of {text} must be known; annotate it where "
            f"it is assigned: {text}: {hint} = ..."
        )
    return (
        f"{purpose}, so the type of {text} must be known; assign it to an "
        f"annotated variable first: value: {hint} = {text}"
    )


def written_kind(node: ast.expr) -> str | None:
    """The annotation a list or a string written in the source suggests for
    an operand of + that may be it: list for x or [], str for x if c else "".
    A number is not looked for, as float is the default."""
    if isinstance(node, ast.BoolOp):
        choices = node.values
    elif isinstance(node, ast.IfExp):
        choices = [node.body, node.orelse]
    else:
        return None
    for choice in choices:
        if isinstance(choice, (ast.List, ast.ListComp)):
            return "list"
        if isinstance(choice, ast.JoinedStr) or (
            isinstance(choice, ast.Constant) and isinstance(choice.value, str)
        ):
            return "str"
    return None


def direct_call(name: str) -> str:
    """The message for calling a function of the module inside an
    expression."""
    return (
        f"{name}() runs its body here, as states; call it on its own line, "
        f"assign its result or return it: result = {name}(...). A function "
        "whose body is one return of a value is called inside an expression"
    )


def several(node: ast.expr, declared: Type) -> str:
    text = written_as(node)
    return (
        f"{text} may be {declared.describe()}; narrow it first with "
        f"isinstance({text}, ...) or {text} is not None"
    )


def as_fstring(template: str, values: list[ast.expr]) -> str | None:
    """The f-string that writes what template % values writes, or None when a
    conversion has no spelling as {x}, or the conversions and the values do not
    match in number."""
    pieces: list[ast.expr] = []
    plain = ""
    taken = 0
    index = 0
    while index < len(template):
        if template[index] != "%":
            plain += template[index]
            index += 1
            continue
        conversion = template[index + 1 : index + 2]
        index += 2
        if conversion == "%":
            plain += "%"
            continue
        if conversion not in CONVERSIONS or taken == len(values):
            return None
        if plain:
            pieces.append(ast.Constant(plain))
            plain = ""
        pieces.append(ast.FormattedValue(values[taken], conversion=-1))
        taken += 1
    if taken != len(values):
        return None
    if plain:
        pieces.append(ast.Constant(plain))
    return written_as(ast.JoinedStr(pieces))


# The conversions of % formatting that an f-string writes as a plain {x}. For
# the rest the message gives an example of an f-string rather than write one.
CONVERSIONS = frozenset({"s", "d", "i"})


def formatting(template: str, right: ast.expr) -> str:
    """The message for "..." % values: the f-string that writes the same text,
    or an example of one when the conversions have no spelling here."""
    values = right.elts if isinstance(right, ast.Tuple) else [right]
    written = as_fstring(template, values)
    advice = (
        f"write an f-string: {written}"
        if written
        else 'write an f-string, such as f"{n} items"'
    )
    return f"old-style % formatting is not supported; {advice}"


def tested(node: ast.expr) -> tuple[str | None, frozenset[str]]:
    """The variable a narrowing test looks at, and the types it tests for:
    isinstance(x, str), x is None and x is not None. An isinstance() that is
    not written so, or names what is no class of a JSON value, tests nothing."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "isinstance"
        and len(node.args) == 2
        and isinstance(node.args[0], ast.Name)
    ):
        classes = node.args[1]
        items = classes.elts if isinstance(classes, ast.Tuple) else [classes]
        kinds = [CLASSES.get(i.id) for i in items if isinstance(i, ast.Name)]
        known = frozenset(kind for kind in kinds if kind is not None)
        if len(kinds) == len(items) and None not in kinds:
            return node.args[0].id, known
        return None, frozenset()
    if (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], (ast.Is, ast.IsNot))
        and isinstance(node.left, ast.Name)
        and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value is None
    ):
        return node.left.id, frozenset({NULL})
    return None, frozenset()


def text(value: Expr) -> Expr:
    """str(x), and what an f-string or a raise makes of a value: the message
    of a caught exception, the text a value known here is written as, or the
    value through $string."""
    if value.type == ERROR_OUTPUT:
        return field(value, "Cause")
    written = known_text(value)
    if written is not None:
        return literal(written)
    return call("string", [value], of(STRING))


def reversed_value(value: Expr, kind: str) -> Expr:
    """xs[::-1] and s[::-1]: the list, or the characters of the string, in
    reverse order."""
    if kind == ARRAY:
        return call("reverse", [value], value.type)
    characters = call("split", [value, literal("")], None)
    reverse = call("reverse", [characters], None)
    return call("join", [reverse, literal("")], of(STRING))


def keys_of(mapping: Expr) -> Expr:
    """The keys of a dict as a list: $keys returns one key as itself and none
    as nothing, which brackets turn into a list."""
    keys = call("keys", [mapping], None)
    return expression(
        f"[{keys.code}]",
        keys.variables,
        type=of(ARRAY, items=of(STRING)),
        constructor=True,
        defined=True,
        total=keys.total,
    )


def written(bound: Bound) -> int | None:
    """The whole number a bound's amount is written as in the source."""
    template = bound.amount.template
    return template if type(template) is int else None


def offset(size: Expr, bound: Bound) -> Expr:
    """A bound as a position from the start."""
    return difference(size, bound.amount) if bound.back else bound.amount


def signed(bound: Bound) -> Expr:
    """A bound as $substring reads a start, negative when it counts back."""
    if not bound.back:
        return bound.amount
    number = written(bound)
    return literal(-number) if number is not None else negate(bound.amount)


def difference(left: Expr, right: Expr) -> Expr:
    """left - right, computed when both are numbers written in the source."""
    first, second = left.template, right.template
    if type(first) is int and type(second) is int:
        return literal(first - second)
    if type(second) is int and second == 0:
        return left
    return binary(left, "-", right, ADD, of(NUMBER))


def sum_of(left: Expr, right: Expr) -> Expr:
    """left + right, computed when both are numbers written in the source."""
    first, second = left.template, right.template
    if type(first) is int and type(second) is int:
        return literal(first + second)
    if type(second) is int and second == 0:
        return left
    if type(first) is int and first == 0:
        return right
    return binary(left, "+", right, ADD, of(NUMBER))


def may_be_list(kind: Type | None) -> bool:
    return kind is None or ARRAY in kind.kinds


def unused(base: str, taken: set[str]) -> str:
    """base, or base numbered past the names in taken."""
    name = base
    serial = 1
    while name in taken:
        serial += 1
        name = f"{base}_{serial}"
    return name


def conjunction(tests: Sequence[Expr]) -> Expr:
    """Tests as one, true where every one holds: [x for x in xs if a if b]
    keeps the items where both do."""
    if not tests:
        return literal(True)
    test = tests[0]
    for more in tests[1:]:
        test = binary(test, "and", more, AND, of(BOOLEAN), True)
    return test


def named(node: ast.expr, name: str) -> bool:
    """Whether an expression is that name read as it is."""
    return isinstance(node, ast.Name) and node.id == name


def function(parameters: list[str], body: Expr) -> Expr:
    """The function $filter, $map, $sift, $each and $sort take, of one
    parameter or of two."""
    spelled = ", ".join("$" + parameter for parameter in parameters)
    return expression(
        f"function({spelled}) {{ {body.code} }}",
        body.variables,
    )


def whole_number(value: Expr) -> bool:
    """Whether a count or a width written in the source is one Python takes: a
    whole number of 0 or more. One read at run time is not known here."""
    written = written_number(value)
    return written is None or (type(written) is int and written >= 0)


def written_number(value: Expr) -> int | float | None:
    """The number a value is written as in the source, if it is written as
    one. A literal keeps the JSON itself as its template."""
    template = value.template
    return template if type(template) is int or type(template) is float else None


def written_text(value: Expr) -> str | None:
    """The text a value is written as in the source, if it is written as one.
    A literal keeps the text itself as its template, except for one that opens
    or closes like a `{% %}` template, which is written as an expression."""
    template = value.template
    if type(template) is not str or template.startswith("{%"):
        return None
    return template


def known_text(value: Expr) -> str | None:
    """The text a value becomes where the value is known while the file
    compiles, so that the text itself stands in the definition rather than a
    call that always writes it. A float is left to $string, which writes one
    as JavaScript does rather than as Python does, and so is an integer past
    2^53, whose double is not the number in the source."""
    written = written_text(value)
    if written is not None:
        return written
    template = value.template
    if type(template) is bool:
        return "true" if template else "false"
    if template is None:
        return "null"
    number = written_number(value)
    if type(number) is int and abs(number) < 2**53:
        return str(number)
    return None
