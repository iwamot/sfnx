"""The Map a call of inline_map() or distributed_map() makes."""

import ast
import re
from collections.abc import Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from sfnx.asl_logic import branches_of, scope_states
from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import Expr, expression, template_of
from sfnx.expressions_logic import field as step
from sfnx.functions_logic import annotate
from sfnx.jsontypes_logic import ARRAY, NUMBER, OBJECT, Type, article, of
from sfnx.loops_logic import joined
from sfnx.module_logic import Module
from sfnx.states_logic import State, emitted, strings
from sfnx.values_logic import composed, template_code

MAX_BATCH_BYTES = 262_144


# The options of the maps that are numbers, with the field each sets and the
# highest it takes: 100 for a percentage, None for a count, which has no limit.
COUNTS = {
    "max_concurrency": ("MaxConcurrency", None),
    "tolerated_failure_count": ("ToleratedFailureCount", None),
    "tolerated_failure_percentage": ("ToleratedFailurePercentage", 100),
}


LABEL_FORBIDDEN = set(' ?*<>{}[]:;,\\|^~$#%&`"')


def label(node: ast.expr) -> str | CompileError:
    """A Map Run label: at most 40 characters, without whitespace, wildcards,
    brackets, special or control characters."""
    if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
        return CompileError("label is a literal string", node)
    text = node.value
    if (
        not text
        or len(text) > 40
        or any(
            c in LABEL_FORBIDDEN or c.isspace() or ord(c) < 32 or 127 <= ord(c) <= 159
            for c in text
        )
    ):
        return CompileError(
            "label is 1 to 40 characters without spaces, ? * < > { } [ ] : ; , "
            '\\ | ^ ~ $ # % & ` or "',
            node,
        )
    return text


@dataclass(frozen=True)
class DictOption:
    """An option of a map that is a dict written in the call and passed through
    as ASL: the keys it takes, where they are given, and those it needs."""

    allowed: frozenset[str] | None = None
    required: frozenset[str] = frozenset()


DICT_OPTIONS = {
    "args": DictOption(),
    "source": DictOption(
        frozenset({"Resource", "ReaderConfig", "Arguments"}), frozenset({"Resource"})
    ),
    "batch": DictOption(frozenset({"MaxItemsPerBatch", "MaxInputBytesPerBatch"})),
    "result": DictOption(frozenset({"Resource", "Arguments", "WriterConfig"})),
}


def entries_written(
    node: ast.expr, name: str
) -> list[tuple[str | CompileError, ast.expr]] | CompileError:
    """The entries of a dict option as it is written in the call, each as its key,
    or what is wrong with that, and its value."""
    if not isinstance(node, ast.Dict):
        return CompileError(f"{name} is a dict written here: {name}={{...}}", node)
    return [
        (option_key(key, name, value), value)
        for key, value in zip(node.keys, node.values, strict=False)
    ]


def option_key(key: ast.expr | None, name: str, value: ast.expr) -> str | CompileError:
    """A key of a dict option: a string, one of those the option takes."""
    if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
        return CompileError(f"the keys of {name} are strings", key or value)
    allowed = DICT_OPTIONS.get(name, DictOption()).allowed
    if allowed is not None and key.value not in allowed:
        return CompileError(f"{name} takes {', '.join(sorted(allowed))}", key)
    return key.value


def entries_problem(
    entries: Collection[str], node: ast.expr, name: str
) -> CompileError | None:
    """What a dict option lacks of the keys it needs."""
    missing = DICT_OPTIONS.get(name, DictOption()).required - set(entries)
    if missing:
        return CompileError(f"{name} needs {', '.join(sorted(missing))}", node)
    return None


def writer_problem(writer: Mapping[str, object], node: ast.expr) -> CompileError | None:
    """What is wrong with a ResultWriter: it has Resource and Arguments, which
    say where to write the results, WriterConfig, which says how to format them,
    or all three (AWS documentation). Arguments written as a dict name the
    Bucket and the Prefix, which Step Functions needs too (measured)."""
    if not writer or ("Resource" in writer) != ("Arguments" in writer):
        return CompileError(
            "result sets Resource and Arguments, WriterConfig, or all three", node
        )
    arguments = writer.get("Arguments")
    if isinstance(arguments, Expr) and isinstance(arguments.template, dict):
        missing = {"Bucket", "Prefix"} - arguments.template.keys()
        if missing:
            return CompileError(
                f"the Arguments of result need {', '.join(sorted(missing))}", node
            )
    return None


def written_items(node: ast.Call, sourced: bool) -> ast.expr | CompileError | None:
    """The items distributed_map is given as its second argument, or None
    where its source= reads them, which sourced says it has."""
    if not 1 <= len(node.args) <= 2:
        return CompileError(
            "distributed_map takes the function, and the items unless "
            "source= reads them: distributed_map(charge, orders)",
            node,
        )
    items = node.args[1] if len(node.args) == 2 else None
    if (items is not None) == sourced:
        return CompileError(
            "give the items either as the second argument or as source=, "
            "not both or neither",
            node,
        )
    return items


# What each map runs over, and how a message says it.
MAPPED = {
    "inline_map": (frozenset({ARRAY}), "a list"),
    "distributed_map": (frozenset({ARRAY, OBJECT}), "a list or a dict"),
}


def item_type_of(name: str, items: Expr, node: ast.expr) -> Type | CompileError | None:
    """The type of each of the items a map is given, as far as it is known;
    items that cannot be what the map called name runs over are refused."""
    if items.type is None:
        return None
    takes, said = MAPPED.get(name, MAPPED["inline_map"])
    if not takes & items.type.kinds:
        return CompileError(
            f"{written_as(node)} is {article(items.type.describe())}; "
            f"{name} takes {said}",
            node,
        )
    return items.type.items


def may_be_a_dict(items: Expr) -> bool:
    """Whether the items a distributed map is given may be a dict at run time.
    A batch holds each entry of one as its Key and Value where no ItemSelector
    takes the value (measured), and the function is given the values."""
    return items.type is None or OBJECT in items.type.kinds


def child_reads(
    parameters: Sequence[str], item_type: Type | None, batched: bool
) -> dict[str, Expr]:
    """What each parameter of the function of a distributed map reads in the
    input of a child execution: the item, or the items of a batch, and then
    the arguments every child gets, which a batch holds apart."""
    read = expression("$states.context.Execution.Input")
    if not parameters:
        return {}
    first, *others = parameters
    if batched:
        items = replace(step(read, "Items"), type=of(ARRAY, items=item_type))
        shared = step(read, "BatchInput")
        return {first: items, **{name: step(shared, name) for name in others}}
    # A field of the ItemSelector that is undefined fails the Map (measured on
    # an inline map, whose ItemSelector is the same field), so each child's
    # input holds every parameter.
    given = {
        name: replace(step(read, name), defined=True, total=True) for name in parameters
    }
    return {**given, first: replace(given[first], type=item_type)}


def batch_problem(sizes: Mapping[str, Expr], node: ast.expr) -> CompileError | None:
    """What is wrong with the size of a batch, which is limited by its items, by
    its bytes or by both, each a whole number, and the bytes by 256 KiB."""
    if not sizes:
        return CompileError(
            "batch sets MaxItemsPerBatch, MaxInputBytesPerBatch or both", node
        )
    for name, value in sizes.items():
        problem = count_problem(name, value, None, node)
        if problem is not None:
            return problem
        size = value.template
        if (
            name == "MaxInputBytesPerBatch"
            and isinstance(size, int)
            and size > MAX_BATCH_BYTES
        ):
            return CompileError(f"{name} is at most {MAX_BATCH_BYTES}", node)
    return None


def count_problem(
    name: str, value: Expr, high: int | None, node: ast.expr
) -> CompileError | None:
    """What is wrong with a count, which is a whole number, and a percentage any
    number up to high, or either is an expression that may give a number."""
    count = value.template
    if isinstance(count, (int, float)) and not isinstance(count, bool):
        if high is None:
            if not (isinstance(count, int) and count >= 0):
                return CompileError(f"{name} is a whole number from 0 or more", node)
        elif not 0 <= count <= high:
            return CompileError(f"{name} is a number from 0 to {high}", node)
    elif value.type is not None and value.type.kinds != {NUMBER}:
        return CompileError(
            f"{name} is a number, not {article(value.type.describe())}", node
        )
    return None


def execution_type_of(node: ast.expr | None) -> str | CompileError:
    """The type of the child executions, STANDARD unless one is written."""
    if node is None:
        return "STANDARD"
    for kind in ("STANDARD", "EXPRESS"):
        if isinstance(node, ast.Constant) and node.value == kind:
            return kind
    return CompileError('execution_type is "STANDARD" or "EXPRESS"', node)


# The fields of a first state that read $states.input as its input: measured
# for a Task and its catchers, and documented for a Choice's rules and a
# Map's Items. A branch's first state reads the Parallel's input.
AT_START = frozenset({"Arguments", "Assign", "Output", "Catch", "Choices", "Items"})


def reads_at_start(definition: dict[str, object], mark: str) -> bool:
    """Whether every marked read is in a field of the first state that reads
    the processor's input, or in the first state of a branch of a Parallel
    that is first, whose input is the same."""
    start = definition.get("StartAt")
    return not any(
        marked(part, mark)
        for name, state in scope_states(definition).items()
        for part in (read_elsewhere(state) if name == start else [state])
    ) and all(
        reads_at_start(branch, mark)
        for branch in branches_of(scope_states(definition).get(str(start), {}))
    )


def read_elsewhere(state: State) -> list[object]:
    """The fields of a first state that do not read $states.input as its input,
    but for its branches, whose own first states do."""
    return [v for k, v in state.items() if k not in AT_START | {"Branches"}]


def mark_of(serial: int) -> str:
    """The mark of the reads of one map, which start with it."""
    return f"__sfnx_item{serial}_"


def marked(value: object, mark: str) -> bool:
    """Whether a part of a definition reads a parameter marked with mark."""
    return any(f"${mark}" in text for text in strings(value))


def marked_name(mark: str, name: str) -> str:
    """The variable a parameter is read as while it is marked."""
    return f"{mark}{name}"


def placed(processor: dict[str, object], mark: str) -> dict[str, object]:
    """The processor with each marked read of a parameter as $states.input
    reads it."""
    return {key: placed_in(value, mark) for key, value in processor.items()}


def placed_in(leaf: object, mark: str) -> object:
    """A part of a processor with each marked read of a parameter as
    $states.input reads it."""
    item = template_of(leaf)
    rewritten: object
    if isinstance(item, str):
        rewritten = placed_text(item, mark)
    elif isinstance(item, dict):
        rewritten = {k: placed_in(v, mark) for k, v in item.items()}
    elif isinstance(item, list):
        rewritten = [placed_in(v, mark) for v in item]
    else:
        return leaf
    if not isinstance(leaf, Expr):
        return rewritten
    plain = emitted(rewritten)
    if plain == item:
        return leaf
    # A marked read is the processor's input, which may lack the key.
    code = template_code(plain)
    return composed(leaf, code, [expression("$states.input")], plain)


def placed_text(text: str, mark: str) -> str:
    """A text with each marked read of a parameter as $states.input reads it."""
    # The names of the parameters are every second piece.
    pieces = re.split(rf"\${re.escape(mark)}(\w+)", text)
    return "".join(
        step(expression("$states.input"), piece).code if i % 2 else piece
        for i, piece in enumerate(pieces)
    )


INLINE_OPTIONS = frozenset({"max_concurrency", "retry"})
DISTRIBUTED_OPTIONS = frozenset(
    {
        "source",
        "args",
        "batch",
        "result",
        "max_concurrency",
        "tolerated_failure_count",
        "tolerated_failure_percentage",
        "label",
        "execution_type",
        "retry",
    }
)


def options_of(
    node: ast.Call, allowed: AbstractSet[str]
) -> dict[str, ast.expr] | CompileError:
    """What a map's call writes for each option, which are those allowed."""
    found: dict[str, ast.expr] = {}
    for keyword in node.keywords:
        if keyword.arg is None or keyword.arg not in allowed:
            return CompileError(
                f"this map takes {', '.join(sorted(allowed))}=", keyword
            )
        found[keyword.arg] = keyword.value
    return found


@dataclass(frozen=True)
class CountOption:
    """An option of a map that is a number: the field of the Map it sets, the
    highest it takes, and what is written for it."""

    name: str
    field: str
    high: int | None
    node: ast.expr


def counts_written(found: Mapping[str, ast.expr]) -> list[CountOption]:
    """The numbers among the options of a map's call."""
    return [
        CountOption(name, field, high, found[name])
        for name, (field, high) in COUNTS.items()
        if name in found
    ]


def inline_problem(node: ast.Call) -> CompileError | None:
    """What is wrong with the arguments of inline_map()."""
    if len(node.args) == 2:
        return None
    return CompileError(
        "inline_map takes the function and the items: inline_map(charge, orders)",
        node,
    )


def inline_function_problem(function: ast.FunctionDef) -> CompileError | None:
    """What is wrong with the parameters of the function of inline_map()."""
    if 1 <= len(function.args.args) <= 2:
        return None
    return CompileError(
        "the function of inline_map takes the item, and its index if "
        "needed: def charge(order, index):",
        function,
    )


def inline_types(
    function: ast.FunctionDef, item_type: Type | None, context: Module
) -> list[Type | None] | CompileError:
    """The type of the item and of its index, for each parameter the function of
    an inline map has: the one it declares, or the one known."""
    kinds: list[Type | None] = []
    for parameter, kind in zip(
        function.args.args, [item_type, of(NUMBER)], strict=False
    ):
        declared = annotate(parameter.annotation, context)
        if isinstance(declared, CompileError):
            return declared
        kinds.append(declared or kind)
    return kinds


def inline_state(
    function: ast.FunctionDef,
    items: Expr,
    counts: Mapping[str, object],
    processor: Mapping[str, object],
) -> State:
    """The Map of inline_map(), whose ItemSelector passes the item and its index
    by the names of the function's parameters."""
    sources = ["$states.context.Map.Item.Value", "$states.context.Map.Item.Index"]
    selector = {
        parameter.arg: expression(source)
        for parameter, source in zip(function.args.args, sources, strict=False)
    }
    return {
        "Type": "Map",
        "Items": items,
        "ItemSelector": selector,
        **counts,
        "ItemProcessor": {"ProcessorConfig": {"Mode": "INLINE"}, **processor},
    }


def inline_reads(
    function: ast.FunctionDef,
    types: Sequence[Type | None],
    mark: str | None,
) -> dict[str, Expr]:
    """What each parameter of the function of an inline map reads, from
    $states.input, or as the variable that marks it with mark."""
    reads: dict[str, Expr] = {}
    for parameter, kind in zip(function.args.args, types, strict=False):
        name = parameter.arg
        read = step(expression("$states.input"), name)
        if mark is not None:
            read = expression(f"${marked_name(mark, name)}")
        # The ItemSelector gives each parameter the item or its index, which
        # an array always holds, so reading one is never undefined.
        reads[name] = replace(read, type=kind, defined=True, total=True)
    return reads


def parameters_of(function: ast.FunctionDef) -> list[str]:
    """The names of the parameters of a function."""
    return [parameter.arg for parameter in function.args.args]


def distributed_function_problem(
    function: ast.FunctionDef, arguments: Collection[str] | None
) -> CompileError | None:
    """What is wrong with the parameters of the function of distributed_map(),
    where arguments are the names args= gives, if it is written."""
    parameters = parameters_of(function)
    if parameters and set(parameters[1:]) == set(arguments or ()):
        return None
    return CompileError(
        "the function of distributed_map takes the item first and then "
        "exactly the names in args=: def charge(order, rate): with "
        'args={"rate": rate}',
        function,
    )


def label_taken(
    text: str, labels: Collection[str], node: ast.expr
) -> CompileError | None:
    """Whether another distributed map of the machine has a label."""
    if text not in labels:
        return None
    return CompileError(
        f"another distributed_map is labeled {text}; give each its own label", node
    )


def distributed_inputs(
    first: str,
    arguments: Mapping[str, Expr] | None,
    sizes: Mapping[str, Expr] | None,
    items: Expr | None,
) -> State:
    """The fields of a distributed map that give each child execution its input:
    the ItemSelector, with the item under the name of the first parameter, or
    the ItemBatcher where sizes limit a batch. A batch of the entries of a dict
    takes their values."""
    value = expression("$states.context.Map.Item.Value")
    if sizes is None:
        return {"ItemSelector": {first: value, **(arguments or {})}}
    shared = {"BatchInput": {**arguments}} if arguments else {}
    batcher: State = {"ItemBatcher": {**sizes, **shared}}
    if items is None or not may_be_a_dict(items):
        return batcher
    return {**batcher, "ItemSelector": value}


def distributed_source(items: Expr | None, reader: Mapping[str, Expr] | None) -> State:
    """The fields of a distributed map that say what it runs over: the items
    written, or what its ItemReader reads."""
    return {"ItemReader": reader} if items is None else {"Items": items}


def distributed_state(
    label: str | None,
    source: Mapping[str, object],
    inputs: Mapping[str, object],
    counts: Mapping[str, object],
    execution_type: str,
    processor: Mapping[str, object],
    writer: Mapping[str, Expr] | None,
) -> State:
    """The Map of distributed_map()."""
    config = {"Mode": "DISTRIBUTED", "ExecutionType": execution_type}
    return {
        "Type": "Map",
        **({} if label is None else {"Label": label}),
        **source,
        **inputs,
        **counts,
        "ItemProcessor": {"ProcessorConfig": config, **processor},
        **({} if writer is None else {"ResultWriter": writer}),
    }


def map_result(
    returned: Sequence[Type | None], written_elsewhere: bool = False
) -> Type | None:
    """The type of what a map gives, from what its function returns: a list, or
    nothing known where a ResultWriter writes the results elsewhere."""
    return None if written_elsewhere else of(ARRAY, items=joined(returned))


def branches_problem(node: ast.Call) -> CompileError | None:
    """What is wrong with the arguments of parallel()."""
    if not node.args:
        return CompileError(
            "parallel takes the functions to run: parallel(email, audit)", node
        )
    for keyword in node.keywords:
        if keyword.arg != "retry":
            return CompileError("parallel takes only retry=", keyword)
    return None


def branch_function_problem(function: ast.FunctionDef) -> CompileError | None:
    """What is wrong with the parameters of a function parallel() runs."""
    if not function.args.args:
        return None
    return CompileError(
        f"a branch takes no parameters; {function.name} reads the "
        "variables around it instead",
        function,
    )


def parallel_of(branches: Sequence[Mapping[str, object]]) -> State:
    """The Parallel that runs some branches."""
    return {"Type": "Parallel", "Branches": [*branches]}


def parallel_result(returned: Sequence[Sequence[Type | None]]) -> Type:
    """The type of what parallel() gives, from what each branch returns: the
    result holds each branch's result at its place."""
    every = [kind for branch in returned for kind in branch]
    places = tuple(joined(branch) for branch in returned)
    return Type(frozenset({ARRAY}), joined(every), positions=places)
