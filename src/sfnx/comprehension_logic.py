"""What the comprehensions, and any() and all() of one, are in JSONata, given
what they iterate, their conditions and their results translated."""

import ast
from collections.abc import Mapping, Sequence
from dataclasses import replace

from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import (
    Expr,
    array,
    call,
    conditional,
    entry,
    expression,
    grouped,
    kept,
    literal,
    merged,
    spelling,
    uses,
)
from sfnx.jsontypes_logic import ARRAY, BOOLEAN, OBJECT, STRING, Type, article, of
from sfnx.translate_logic import (
    Around,
    Found,
    as_list,
    conjunction,
    function,
    hides,
    keys_of,
    known_kind,
    may_be_list,
    named,
    unused,
)

# The built-in functions that give a loop two variables, and would give a
# comprehension two.
UNPACKING = frozenset({"enumerate", "zip"})

# The dict comprehension that reads a dict entry by entry, the one place
# besides a for loop where d.items() gives two variables.
ITEMS_COMPREHENSION = "{k: v for k, v in d.items()}"

# What a message says of items() called on another type than a dict.
ITEMS_RULE = f"items() is a dict method: {ITEMS_COMPREHENSION}"
# The generator expression the messages of any() and all() write.
EVERY = 'x["ok"] for x in xs'


def unpacking(node: ast.expr) -> bool:
    """Whether an iterable is the enumerate() or zip() two variables come from.
    Each says where it is taken instead, which the message about unpacking
    would hide."""
    return unpacked(node) in UNPACKING


def told_by_iterable(name: str | CompileError, iterable: ast.expr) -> bool:
    """Whether what is wrong with the variable of a comprehension, where name is
    no name, is told by its iterable: the advice of enumerate() or zip() says
    what to count with, where the rule does not."""
    return isinstance(name, CompileError) and unpacking(iterable)


def unpacked(node: ast.expr) -> str | None:
    """What gives a loop its two variables: enumerate, zip or items (the dict
    method), or None for any other iterable."""
    if not isinstance(node, ast.Call):
        return None
    if isinstance(node.func, ast.Name) and node.func.id in UNPACKING:
        return node.func.id
    if isinstance(node.func, ast.Attribute) and node.func.attr == "items":
        return "items"
    return None


def one_for(
    node: ast.ListComp | ast.DictComp | ast.GeneratorExp,
) -> ast.comprehension | CompileError:
    """The one for of a comprehension that takes no more."""
    if len(node.generators) == 1:
        return node.generators[0]
    # A comprehension clause has no position of its own; its variable
    # is where the second for is written.
    second = node.generators[1].target if len(node.generators) > 1 else node
    return CompileError(
        "a comprehension takes one for; nest a for loop for more", second
    )


def variable_of(generator: ast.comprehension, rule: str) -> str | CompileError:
    """The one variable a for of a comprehension binds."""
    if isinstance(generator.target, ast.Name):
        return generator.target.id
    return CompileError(rule, generator.target)


ONE_VARIABLE = "a comprehension iterates one variable: [x for x in xs]"
ONE_OR_ITEMS = (
    "a dict comprehension iterates one variable, or the key and the "
    f"value of d.items(): {ITEMS_COMPREHENSION}"
)


def one_variable_of(name: str) -> str:
    """The rule of the one variable any() or all() iterates."""
    return f"{name}() iterates one variable: {name}({EVERY})"


def outermost(first: ast.expr | None, generator: ast.comprehension) -> ast.expr:
    """The list the first for of a whole comprehension iterates, given the one
    found before generator, if it is not the first."""
    return generator.iter if first is None else first


def as_it_is(
    node: ast.DictComp, written: ast.expr, names: tuple[ast.Name, ast.Name]
) -> bool:
    """Whether a dict comprehension gives each key and value of a dict
    unchanged, names being the two variables and written the value."""
    key, value = names
    return named(node.key, key.id) and named(written, value.id)


def starred_element(node: ast.ListComp) -> CompileError | None:
    """What is wrong with the element of a list comprehension."""
    if not isinstance(node.elt, ast.Starred):
        return None
    return CompileError(
        "unpacking with * in a comprehension is not supported; take the "
        "items in another for: [x for xs in xss for x in xs]",
        node.elt,
    )


def unpacked_entry(node: ast.DictComp) -> CompileError:
    """The error for {**d for d in ds}, which leaves the value out."""
    return CompileError(
        "unpacking with ** in a comprehension is not supported; "
        "merge in a loop: for d in ds: merged = {**merged, **d}",
        node,
    )


def item_type(source: Expr) -> Type | None:
    """The type of the items of a list."""
    return source.type.items if source.type else None


def value_type(source: Expr) -> Type | None:
    """The type of the values of a dict."""
    return source.type.values if source.type else None


def item_read(name: str, source: Expr) -> Expr:
    """An item of a list, held by a parameter of the JSONata function that goes
    through it."""
    return expression("$" + name, type=item_type(source))


def parameters_of(names: Mapping[str, Type | None], around: Around) -> dict[str, Expr]:
    """The variables of a comprehension as its conditions and its results read
    them. Each is the parameter of the JSONata function, not a Step
    Functions variable. Each holds an item, a key or a value of what is
    iterated, so reading it neither fails nor is undefined."""
    return {
        name: expression(
            "$" + spelling(name, around.spellings), type=kind, defined=True, total=True
        )
        for name, kind in names.items()
    }


def hidden_by(
    names: Mapping[str, ast.expr], values: Sequence[Expr]
) -> CompileError | None:
    """A comprehension variable that hides a variable the comprehension
    reads under another name, such as the list a for loop around it
    iterates."""
    read = uses([*values])
    for name, target in names.items():
        if name in read:
            return CompileError(
                f"{name} is a variable that this comprehension reads through "
                f"another name, which its own {name} would hide; choose "
                "another name for it",
                target,
            )
    return None


def iterated(
    node: ast.expr,
    source: Expr,
    subject: str,
    whole: bool,
    first: ast.expr | None,
) -> Found:
    """What a comprehension iterates: a list, or the keys of a dict. whole
    asks for a list even where the dict is empty, which $keys gives nothing
    for: $map and $filter of nothing give nothing, which the brackets
    around a comprehension turn into an empty list, while $reduce of
    nothing gives nothing in the place of its initial value. first is the
    list the first for of a comprehension iterates, when this is a later
    one: what it iterates comes from its items, whose type is declared
    there."""
    purpose = f"{subject} depends on what it iterates"
    if first is not None and source.type is None:
        return CompileError(
            f"{purpose}, so the type of {written_as(node)} must be known; "
            f"declare the type of the items of {written_as(first)} where it "
            "is assigned, such as list[dict[str, list]] or a list of a "
            "TypedDict class",
            node,
        )
    kind = known_kind(node, source, "list", purpose)
    if isinstance(kind, CompileError):
        return kind
    if kind == ARRAY:
        return source
    if kind == OBJECT and whole:
        return keys_of(source)
    if kind == OBJECT:
        return call("keys", [source], of(ARRAY, items=of(STRING)))
    return CompileError(
        f"{written_as(node)} is {article(kind)}; {subject} iterates "
        "lists and the keys of dicts",
        node,
    )


def filtered(source: Expr, spelled: str, tests: Sequence[Expr]) -> Expr:
    """The items of a list that the conditions keep, where there are any."""
    if not tests:
        return source
    kept = function([spelled], conjunction(tests))
    return call("filter", [source, kept], source.type)


def items_apart(value: Expr, kept: bool, item: Type | None) -> Expr:
    """What $filter gives as a list to go through, kept saying whether it is
    that: $map and $reduce would iterate the items of a single list $filter
    kept."""
    if kept and may_be_list(item):
        return expression(value.code + "[]", value.variables)
    return value


def flattened(
    source: Expr, spelled: str, tests: Sequence[Expr], inner: Expr, around: Around
) -> Expr:
    """[f(x, y) for x in xs if c for y in ys(x)] as $reduce over xs, which
    appends the comprehension of the fors after the first for each x the
    conditions keep, in order, as Python runs the inner for for each."""
    kept = filtered(source, spelled, tests)
    result = items_apart(kept, bool(tests), item_type(source))
    accumulator = unused("a", hides(around, [source, inner, *tests]) | {spelled})
    carried = expression("$" + accumulator, type=inner.type)
    body = call("append", [carried, inner], inner.type)
    reduced = call(
        "reduce", [result, function([accumulator, spelled], body), array([])], None
    )
    # $reduce of nothing, where the conditions keep nothing, is nothing.
    # $reduce and $append fail for no value (measured), so the whole fails
    # only where the list, a condition or the inner comprehension does.
    return expression(
        "$append([], " + reduced.code + ")",
        reduced.variables,
        type=inner.type,
        constructor=True,
        defined=True,
        total=source.total and all(t.total for t in tests) and inner.total,
    )


def mapped(
    source: Expr, spelled: str, tests: Sequence[Expr], element: Expr, itself: bool
) -> Expr:
    """[f(x) for x in xs if c] as $map and $filter over xs, or over the keys
    of a dict; itself says that the element is x as it is. JSONata returns a
    single value for a one-item result and nothing for an empty one, so the
    result is wrapped in a list. Brackets would merge a single result that is
    a list, so a result that may hold lists is kept as an array with [] and
    appended to an empty one."""
    item = item_type(source)
    result = filtered(source, spelled, tests)
    if itself:
        element = replace(element, type=item)
    else:
        each = items_apart(result, bool(tests), item)
        result = call("map", [each, function([spelled], element)], None)
    # $map and $filter fail only where the list, a condition or the
    # element does, and what wraps them is a list even of nothing.
    total = source.total and all(t.total for t in tests) and (element.total or itself)
    # The functions leave out their parameter; what the source reads stays,
    # even a variable of the same name. A list written out is a list already.
    if result.constructor:
        code, defined = result.code, result.defined
    else:
        merges = (bool(tests) or not itself) and may_be_list(element.type)
        code = as_list(result, merges, of(ARRAY)).code
        defined = True
    return expression(
        code,
        result.variables,
        type=of(ARRAY, items=element.type),
        constructor=True,
        defined=defined,
        total=total,
    )


def json_key(node: ast.expr, value: Expr) -> CompileError | None:
    """What is wrong with a key a dict comprehension writes into an object.
    JSON object keys are strings, and $string of an unknown type would write
    two Python keys as one, so a key of another type is rejected rather than
    converted: {x: x for x in [1, "1"]} has two entries in Python and
    would have one here."""
    if value.type is not None and value.type.kinds == {STRING}:
        return None
    text = written_as(node)
    subject = (
        f"the type of {text} is not known here"
        if value.type is None
        else f"{text} is {value.type.describe()}"
    )
    return CompileError(
        f"JSON object keys are strings, and {subject}; write str({text})", node
    )


def dict_entry(node: ast.expr, key: Expr, value: Expr, tests: Sequence[Expr]) -> Found:
    """The object of one item of a dict comprehension, whose key is written at
    node, or nothing for an item the conditions drop."""
    problem = json_key(node, key)
    if problem is not None:
        return problem
    body = entry(key, value)
    return kept(conjunction(tests), body) if tests else body


def dict_of(
    source: Expr,
    spelled: str,
    tests: Sequence[Expr],
    node: ast.expr,
    key: Expr,
    value: Expr,
) -> Found:
    """{f(x): g(x) for x in xs if c} as one pass over xs whose objects are
    merged: the function returns nothing for an item the condition drops,
    which $map leaves out, and $merge of nothing is {}. The condition, the
    key and the value are each evaluated once per item, in the order
    Python evaluates them, and a repeated key keeps the last value, as
    $merge gives a later object precedence."""
    body = dict_entry(node, key, value, tests)
    if isinstance(body, CompileError):
        return body
    return merged(call("map", [source, function([spelled], body)], None), value.type)


def items_variables(
    generator: ast.comprehension,
) -> tuple[ast.Name, ast.Name, ast.expr] | CompileError:
    """The two variables of `for k, v in d.items()`, and d."""
    names = generator.target.elts if isinstance(generator.target, ast.Tuple) else []
    match names:
        case [ast.Name() as key, ast.Name() as value]:
            pass
        case _:
            return CompileError(
                f"items() gives two variables: {ITEMS_COMPREHENSION}",
                generator.target,
            )
    if key.id == value.id:
        return CompileError(
            f"the two variables need different names: {ITEMS_COMPREHENSION}",
            value,
        )
    match generator.iter:
        case ast.Call(func=ast.Attribute(value=mapping), args=[], keywords=[]):
            return key, value, mapping
        case _:
            return CompileError(
                f"items() is written {ITEMS_COMPREHENSION}", generator.iter
            )


def dict_of_items(
    source: Expr,
    spelled: tuple[str, str],
    tests: Sequence[Expr],
    node: ast.expr,
    key: Expr,
    value: Expr,
    itself: bool,
) -> Found:
    """{k: v for k, v in d.items() if c} over the dict itself: $sift where
    the entries pass through as they are, as itself says, and $each where the
    key or the value is rewritten, both merged as the comprehension over a
    list is. spelled are the variables of the value and of the key, as $sift
    and $each take the value first and the key second."""
    values = value_type(source)
    if itself and not tests:
        # Every key of a JSON object is a string already, so the
        # comprehension is the dict, and a JSON value is a copy.
        return replace(source, type=source.type or of(OBJECT))
    if itself:
        kept_ones = function([*spelled], conjunction(tests))
        return merged(call("sift", [source, kept_ones], None), values)
    body = dict_entry(node, key, value, tests)
    if isinstance(body, CompileError):
        return body
    return merged(call("each", [source, function([*spelled], body)], None), value.type)


def quantified(
    name: str,
    source: Expr,
    spelled: str,
    tests: Sequence[Expr],
    element: Expr,
    around: Around,
) -> Expr:
    """any(xs) and all(xs) as $reduce over the items, whose function keeps
    the result once it is decided: any() stops at the first item that is
    true and all() at the first that is false. A generator expression
    writes its condition and its item into that function, so neither is
    evaluated for an item past the one that decided the result, as Python
    evaluates neither; a list comprehension written in the call builds the
    whole list first, as Python does. $reduce of an empty list gives the
    initial value, which is any()'s False and all()'s True."""
    # The item that decides the result is the one that differs from the
    # initial value: a true item for any(), a false one for all(). An item
    # a condition drops leaves the result as it is, which is that initial
    # value again.
    neutral = literal(name == "all")
    decided = literal(name != "all")
    element = grouped(element)
    if tests:
        element = grouped(
            conditional(conjunction(tests), element, neutral, of(BOOLEAN))
        )
    accumulator = unused("a", hides(around, [source, element, *tests]) | {spelled})
    carried = expression("$" + accumulator, type=of(BOOLEAN), boolean=True)
    then, otherwise = (element, decided) if name == "all" else (decided, element)
    body = conditional(carried, then, otherwise, of(BOOLEAN))
    reducer = function([accumulator, spelled], body)
    return call("reduce", [source, reducer, neutral], of(BOOLEAN), boolean=True)


def quantified_argument(node: ast.Call, name: str) -> ast.expr | CompileError:
    """What any() or all() is given."""
    if len(node.args) != 1:
        return CompileError(f"{name}() takes one argument: {name}({EVERY})", node)
    return node.args[0]
