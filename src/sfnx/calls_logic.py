"""What the calls of an expression are in JSONata, given their arguments
translated: the functions and the methods of Python that have a function
there, and what to write in place of the others."""

import ast
import re
from collections.abc import Collection, Container, Mapping, Sequence
from dataclasses import replace
from enum import Enum

from sfnx.comprehension_logic import ITEMS_COMPREHENSION
from sfnx.datetimes_logic import (
    DATETIMES,
    STRINGIFIED,
    TIMEDELTA,
    TIMEDELTA_WRITTEN,
    seconds_of,
    spoken,
)
from sfnx.diagnostics_logic import CompileError, source_of, written_as
from sfnx.expressions_logic import (
    ADD,
    ATOM,
    COMPARE,
    WRITTEN,
    Expr,
    array,
    binary,
    block,
    call,
    conditional,
    expression,
    literal,
    negate,
    obj,
    operand,
    spelling,
    string,
    uses,
)
from sfnx.jsontypes_logic import (
    ARRAY,
    BOOLEAN,
    NUMBER,
    OBJECT,
    STRING,
    article,
    of,
    union,
)
from sfnx.module_logic import qualified, target_of
from sfnx.regex_logic import misread
from sfnx.syntax_logic import unsupported_reference
from sfnx.translate_logic import (
    CLASSES,
    EXPORTS,
    VARIABLE,
    Around,
    Found,
    as_list,
    constant_text,
    difference,
    function,
    hides,
    keys_of,
    known_kind,
    listed_as_written,
    longer,
    may_be_list,
    once,
    sum_of,
    text,
    truth,
    unnamed,
    unused,
    whole_number,
    written_number,
    written_text,
)

# The whitespace at both ends of a string, which str.strip() removes. $trim
# removes it too, but also makes every run of whitespace inside the text one
# space, which strip() does not.
OUTER_WHITESPACE = expression(r"/^\s+|\s+$/")
# What $string writes around a value it is given as the one member of {"v": x}.
WRAPPER = expression(r'/^\{"v":|\}$/')

# Every function of JSONata 2.0.6 and those Step Functions adds, which a value
# bound for jsonata() would hide.
JSONATA_FUNCTIONS = frozenset(
    [
        "string",
        "length",
        "substring",
        "substringBefore",
        "substringAfter",
        "uppercase",
        "lowercase",
        "trim",
        "pad",
        "contains",
        "split",
        "join",
        "match",
        "replace",
        "eval",
        "base64encode",
        "base64decode",
        "encodeUrlComponent",
        "encodeUrl",
        "decodeUrlComponent",
        "decodeUrl",
        "formatNumber",
        "formatBase",
        "formatInteger",
        "parseInteger",
        "number",
        "abs",
        "floor",
        "ceil",
        "round",
        "power",
        "sqrt",
        "random",
        "sum",
        "max",
        "min",
        "average",
        "boolean",
        "not",
        "exists",
        "count",
        "append",
        "sort",
        "reverse",
        "shuffle",
        "distinct",
        "zip",
        "keys",
        "lookup",
        "spread",
        "merge",
        "sift",
        "each",
        "error",
        "assert",
        "type",
        "now",
        "millis",
        "fromMillis",
        "toMillis",
        "map",
        "filter",
        "single",
        "reduce",
        "partition",
        "range",
        "hash",
        "uuid",
        "parse",
    ]
)

# The functions that give another value each time they are evaluated, and
# $eval, whose text is not known.
UNSETTLED = frozenset(["random", "shuffle", "uuid", "now", "millis", "eval"])


def settled(written: str, bound: set[str], variables: set[str]) -> bool:
    """Whether JSONata written by hand reads no variable of the definition,
    so that it reads only the names jsonata() binds for it: every $name in
    it calls a function, is a function that does not change, or is bound by
    the call or inside the text, under a name no variable has, as a lambda's
    parameter or a block's := does. Anything else, a $ in a string or a
    regular expression among them, counts the names the text spells as
    variables it reads, the safe side."""
    if re.search(r"\$(?![^\W\d])", written):
        return False
    inside = set(re.findall(r"\$(\w+)\s*:=", written)) | {
        name
        for parameters in re.findall(r"function\s*\(([^)]*)\)", written)
        for name in re.findall(r"\$(\w+)", parameters)
    }
    for found in re.finditer(r"\$([^\W\d]\w*)(\s*\()?", written):
        name = found[1]
        if name in UNSETTLED or name == "states":
            return False
        if found[2] or name in JSONATA_FUNCTIONS or name in bound:
            continue
        if name not in inside or name in variables:
            return False
    return True


# How the built-in functions for numbers are written.
NUMBER_FUNCTIONS = {
    "abs": "abs(x)",
    "round": "round(x) or round(x, digits)",
    "sum": "sum(xs)",
    "max": "max(xs) or max(a, b, ...)",
    "min": "min(xs) or min(a, b, ...)",
}

# Functions of math and random and the JSONata function of each.
MATH_FUNCTIONS = {
    "math.floor": "floor",
    "math.ceil": "ceil",
    "math.sqrt": "sqrt",
    "random.random": "random",
}

# The hashlib functions whose hexdigest() is $hash, and the name of each
# algorithm there.
HASHES = {
    "hashlib.md5": "MD5",
    "hashlib.sha1": "SHA-1",
    "hashlib.sha256": "SHA-256",
    "hashlib.sha384": "SHA-384",
    "hashlib.sha512": "SHA-512",
}

# The base64 functions, whose text is read out with .decode(), the JSONata
# function of each, and how each is written.
BASE64 = {
    "base64.b64encode": "base64encode",
    "base64.b64decode": "base64decode",
}
BASE64_WRITTEN = {
    "base64.b64encode": "base64.b64encode(s.encode()).decode()",
    "base64.b64decode": "base64.b64decode(s).decode()",
}
BASE64_ANY = " or ".join(BASE64_WRITTEN.values())

# urllib.parse.unquote and unquote_plus, both $decodeUrlComponent: Step
# Functions reads + as a space, which is what unquote_plus does, so unquote
# escapes the + first to keep it.
UNQUOTE = "urllib.parse.unquote"
UNQUOTE_PLUS = "urllib.parse.unquote_plus"

# The standard library functions sfnx compiles, by how a call to one reads
# without its import, and the import to write.
MODULE_IMPORTS = {
    **dict.fromkeys(("json.loads", "json.dumps"), "import json"),
    **dict.fromkeys(BASE64, "import base64"),
    **dict.fromkeys((UNQUOTE, UNQUOTE_PLUS), "import urllib.parse"),
    "uuid.uuid4": "import uuid",
    "time.time": "import time",
    **dict.fromkeys(
        ("datetime.now", "datetime.fromisoformat", "datetime.fromtimestamp"),
        "from datetime import datetime",
    ),
    "datetime.timedelta": "from datetime import timedelta",
    "itertools.batched": "import itertools",
    **dict.fromkeys(HASHES, "import hashlib"),
    **{target: f"import {target.partition('.')[0]}" for target in MATH_FUNCTIONS},
}

# The methods of str that compile to a JSONata function, and how each is written.
STRING_METHODS = {
    "split": "s.split(sep) or s.split()",
    "replace": "s.replace(old, new) or s.replace(old, new, count)",
    "lower": "s.lower()",
    "upper": "s.upper()",
    "join": "sep.join(items)",
    "startswith": "s.startswith(prefix)",
    "endswith": "s.endswith(suffix)",
    "ljust": "s.ljust(width) or s.ljust(width, fill)",
    "rjust": "s.rjust(width) or s.rjust(width, fill)",
    "strip": "s.strip()",
}

# The methods of dict that compile to a JSONata function, and how each is written.
DICT_METHODS = {
    "keys": "d.keys()",
    "values": "d.values()",
    "get": "d.get(key) or d.get(key, default)",
}

# The module functions sfnx does not compile that have one spelling here, by
# how a call to one reads, and what to write instead.
MODULE_REWRITES = {
    "math.pow": "write x ** y",
    "os.path.basename": 'write path.split("/")[-1]',
}

# The methods sfnx does not compile that have one spelling here, by the name of
# the method, and what to write instead.
METHOD_REWRITES = {
    "format": 'write an f-string, such as f"{n} items"',
    "append": "it gives no value; assign the new list to a name: xs = xs + [x]",
    "extend": "a list is a value here, so write xs = xs + ys",
    "insert": "a list is a value here, so write xs = xs[:i] + [x] + xs[i:]",
}

# The built-in functions sfnx does not compile that have one spelling here, by
# name, and what to write instead.
BUILTIN_REWRITES = {
    "map": "write a comprehension: [str(x) for x in xs]",
    "filter": "write a comprehension: [x for x in xs if x]",
}

# The built-in functions that read every item of a generator expression given
# to them, so sum(x for x in xs) means what sum([x for x in xs]) means.
CONSUMERS = frozenset({"sum", "max", "min", "sorted", "list"})

# The built-in functions that convert the one value they are given.
CONVERSIONS_OF_ONE = frozenset({"len", "float", "int", "str", "bool"})


def call_of(name: str) -> str:
    """A function as a message names it."""
    return f"{name}()"


def reads_string(target: str) -> str:
    """What a message says of a function of a module given no string."""
    return f"{target.rpartition('.')[2]}() reads a string"


def string_rule(name: str) -> str:
    """What a message says of a method of str called on another type."""
    return f"{name}() is a string method: {STRING_METHODS.get(name, f's.{name}()')}"


def dict_rule(name: str) -> str:
    """What a message says of a method of dict called on another type."""
    return f"{name}() is a dict method: {DICT_METHODS.get(name, f'd.{name}()')}"


def only_argument(node: ast.Call) -> ast.expr | None:
    """The argument of a call given one, or None."""
    return node.args[0] if len(node.args) == 1 else None


def default_of(node: ast.Call) -> ast.expr:
    """The default of a d.get(), which is None where it gives none."""
    if len(node.args) == 2:
        return node.args[1]
    return ast.copy_location(ast.Constant(None), node)


def called_name(node: ast.Call, names: dict[str, str]) -> str:
    """What a call calls, as the module imports it, or an empty text. A method
    of the Context Object is one of a dict."""
    target = target_of(node.func, names)
    return "" if target.startswith("sfnx.context.") else target


class Calls(Enum):
    """What of Python a call is, each translated in its own way."""

    JSONATA = "jsonata"
    LOADS = "json.loads"
    DUMPS = "json.dumps"
    MATH = "math"
    UNQUOTE = "unquote"
    TIME = "time.time"
    HEXDIGEST = "hexdigest"
    DECODE = "decode"
    TIMESTAMP = "timestamp"
    TOTAL_SECONDS = "total_seconds"
    STRFTIME = "strftime"
    STRING_METHOD = "string method"
    DICT_METHOD = "dict method"
    NAME = "name"
    OTHER = "other"


TARGETS = {
    "sfnx.jsonata": Calls.JSONATA,
    "json.loads": Calls.LOADS,
    "json.dumps": Calls.DUMPS,
    **dict.fromkeys(MATH_FUNCTIONS, Calls.MATH),
    UNQUOTE: Calls.UNQUOTE,
    UNQUOTE_PLUS: Calls.UNQUOTE,
    "time.time": Calls.TIME,
}
# The methods of what JSON does not hold, read together with what they are of.
METHODS = {
    "hexdigest": Calls.HEXDIGEST,
    "decode": Calls.DECODE,
    "timestamp": Calls.TIMESTAMP,
    "total_seconds": Calls.TOTAL_SECONDS,
    "strftime": Calls.STRFTIME,
}


def calls(node: ast.Call, target: str) -> Calls:
    """What a call of target is."""
    if target in TARGETS:
        return TARGETS[target]
    if isinstance(node.func, ast.Name):
        return Calls.NAME
    if not isinstance(node.func, ast.Attribute):
        return Calls.OTHER
    if node.func.attr in METHODS:
        return METHODS[node.func.attr]
    if not target and node.func.attr in STRING_METHODS:
        return Calls.STRING_METHOD
    if not target and node.func.attr in DICT_METHODS:
        return Calls.DICT_METHOD
    return Calls.OTHER


def not_json(node: ast.Call, target: str) -> CompileError | None:
    """What is wrong with a call as a value, where it makes what JSON does not
    hold, or None."""
    called = written_as(node.func)
    if target.startswith("sfnx.") and target != "sfnx.jsonata":
        return CompileError(
            f"{called}() makes a state and has no value; call it on its own line",
            node,
        )
    if target in STRINGIFIED:
        arity, spelled, returned = STRINGIFIED[target]
        if len(node.args) != arity or node.keywords:
            takes = "one argument" if arity else "no arguments"
            return CompileError(f"{spelled} takes {takes} here: str({spelled})", node)
        written = f"str({spelled})"
        if target in DATETIMES:
            written += f" or {spelled}.timestamp()"
        return CompileError(f"{spelled} is {returned}, not JSON; write {written}", node)
    if target == TIMEDELTA:
        return CompileError(
            f"{written_as(node)} is a timedelta object, not JSON; add it to "
            "a datetime or take it from one, or write "
            f"{TIMEDELTA_WRITTEN}.total_seconds()",
            node,
        )
    if target in HASHES:
        return CompileError(
            f"{called}() is a hash object, not JSON; write "
            f"{called}(s.encode()).hexdigest()",
            node,
        )
    if target in BASE64:
        return CompileError(
            f"{called}() is bytes, not JSON; write {BASE64_WRITTEN[target]}", node
        )
    if target == "itertools.batched":
        return CompileError(
            "itertools.batched() is a list here only as "
            "list(itertools.batched(items, n))",
            node,
        )
    return None


def unimported(node: ast.expr) -> CompileError | None:
    """What is wrong with a standard library function called without importing
    its module, or None for another call."""
    spelled = written_as(node)
    if not isinstance(node, ast.Attribute) or spelled not in MODULE_IMPORTS:
        return None
    module = written_as(node.value)
    return CompileError(
        f"{module} is not imported; write {MODULE_IMPORTS[spelled]}", node
    )


def unimported_export(
    node: ast.Name, names: Container[str], defined: bool
) -> CompileError | None:
    """What is wrong with a name sfnx exports, used without importing it and
    not defined here."""
    if node.id not in EXPORTS or node.id in names or defined:
        return None
    return CompileError(
        f"{node.id} is not imported; write from sfnx import {node.id}", node
    )


def unsupported_method(node: ast.Call, target: str) -> CompileError:
    """The error for a call of a method or of a function of a module that
    has no function in JSONata."""
    func = node.func
    if not target:
        problem = unimported(func)
        if problem is not None:
            return problem
        if isinstance(func, ast.Attribute) and func.attr == "items":
            # d.items() gives a loop or a dict comprehension its two variables
            # and is nothing else.
            return CompileError(
                "items() gives two variables: for k, v in d.items() or "
                f"{ITEMS_COMPREHENSION}",
                node,
            )
    advice = MODULE_REWRITES.get(target or written_as(func))
    if advice is None and isinstance(func, ast.Attribute):
        advice = METHOD_REWRITES.get(func.attr)
    if advice is not None:
        return CompileError(f"{written_as(func)}() is not supported; {advice}", func)
    return CompileError(
        f"{written_as(func)}() is not supported; write the operation "
        "with operators, supported functions or jsonata(), or compute it "
        "in a Lambda task (the methods sfnx compiles are "
        f"{spoken(list(STRING_METHODS))} of strings and "
        f"{spoken(list(DICT_METHODS))} of dicts)",
        func,
    )


# What a built-in function given another number of arguments says to write.
ONE_ARGUMENT = {
    "reversed": "reversed() takes one argument: reversed(xs)",
    "list": "list() takes one argument: list(d)",
    **{
        name: f"{name}() takes one argument: {name}(x)"
        for name in sorted(CONVERSIONS_OF_ONE)
    },
}
# What the built-in functions that give no JSON where they are called say.
NO_VALUE = {
    "enumerate": (
        "enumerate() is only for a for loop: for i, item in enumerate(items)"
    ),
    "zip": (
        "zip() is a list here only as list(zip(a, b)), or a loop: "
        "for a, b in zip(xs, ys)"
    ),
    "set": "JSON has lists only; keep each item once with list(set(items))",
    "dict": ("dict() does not convert here; declare the type instead: x: dict = ..."),
}
BUILTINS = frozenset(
    {*ONE_ARGUMENT, *NUMBER_FUNCTIONS, "isinstance", "all", "any", "range", "sorted"}
)


def unsupported_builtin(node: ast.Call, name: str) -> CompileError | None:
    """What is wrong with the call of a built-in function, by its name and how
    many arguments it is given, or None where it has a function in JSONata.
    sorted(), and max() and min() by a key, say what is wrong with theirs."""
    if name == "sorted" or (name in {"max", "min"} and node.keywords):
        return None
    if node.keywords:
        return CompileError(f"{name}() takes no keyword arguments here", node)
    count = len(node.args)
    if name in ONE_ARGUMENT and count != 1:
        return CompileError(ONE_ARGUMENT[name], node)
    if name == "isinstance" and count != 2:
        return CompileError("isinstance takes a value and a class", node)
    most = {"abs": 1, "sum": 1, "round": 2}
    if name in NUMBER_FUNCTIONS and not 1 <= count <= most.get(name, count):
        return CompileError(f"{name}() is written {NUMBER_FUNCTIONS[name]}", node)
    if name in NO_VALUE:
        return CompileError(NO_VALUE[name], node)
    if name in BUILTIN_REWRITES:
        return CompileError(
            f"{name}() is not supported; {BUILTIN_REWRITES[name]}", node
        )
    if name not in BUILTINS:
        return CompileError(
            f"calling {name}() is not supported; write it with operators or "
            "jsonata(), or compute it in a Lambda task",
            node,
        )
    return None


def converted(name: str, node: ast.expr, value: Expr, around: Around) -> Found:
    """float(x), int(x), str(x), bool(x) and len(x)."""
    match name:
        case "float":
            return call("number", [value], of(NUMBER))
        case "int":
            return truncated(call("number", [value], of(NUMBER)), around)
        case "str":
            return text(value)
        case "bool":
            return truth(node, value, around)
        case _:
            return length(node, value)


def truncated(number: Expr, around: Around) -> Expr:
    """int(x): towards zero, as Python truncates. $floor alone takes -1.5
    to -2 and $ceil 1.5 to 2, so the sign chooses between them, and the
    number is bound to a name because the test reads it three times."""
    numeric = of(NUMBER)
    bindings, (value,) = once(around, [number], always=unnamed(number))
    negative = binary(value, "<", literal(0), COMPARE, of(BOOLEAN), True)
    towards_zero = conditional(
        negative,
        call("ceil", [value], numeric),
        call("floor", [value], numeric),
        numeric,
    )
    return block(bindings, towards_zero)


def length(node: ast.expr, value: Expr) -> Found:
    """len(x)."""
    kind = known_kind(node, value, "list", "len depends on the type")
    if isinstance(kind, CompileError):
        return kind
    number = of(NUMBER)
    if kind == ARRAY:
        return call("count", [value], number)
    if kind == STRING:
        return call("length", [value], number)
    if kind == OBJECT:
        return call("count", [call("keys", [value], of(ARRAY))], number)
    return CompileError(
        f"{written_as(node)} is {article(kind)}; len takes lists, strings and dicts",
        node,
    )


def is_instance(value: Expr, classes: ast.expr) -> Found:
    """isinstance(x, C) and isinstance(x, (C, D)) by $type."""
    items = classes.elts if isinstance(classes, ast.Tuple) else [classes]
    kinds: list[str] = []
    for item in items:
        if not (isinstance(item, ast.Name) and item.id in CLASSES):
            return CompileError(
                "isinstance takes str, float, int, bool, list, dict "
                "or a tuple of them; test None with `is None`",
                item,
            )
        kinds.append(CLASSES[item.id])
    boolean = of(BOOLEAN)
    kind = call("type", [value], of(STRING))
    choices = [literal(name) for name in dict.fromkeys(kinds)]
    if len(choices) == 1:
        return binary(kind, "=", choices[0], COMPARE, boolean, True)
    return binary(kind, "in", array(choices), COMPARE, boolean, True)


def of_numbers(name: str, values: Sequence[Expr]) -> Expr:
    """abs(x), round(x), round(x, digits), max(a, b) and min(a, b)."""
    arguments = [listed_as_written(values)] if name in {"max", "min"} else [*values]
    return call(name, arguments, of(NUMBER))


def math_call(node: ast.Call, target: str) -> CompileError | None:
    """What is wrong with the arguments of a function of MATH_FUNCTIONS."""
    if target == "random.random":
        if not node.args and not node.keywords:
            return None
        return CompileError("random.random() takes no arguments", node)
    if len(node.args) == 1 and not node.keywords:
        return None
    return CompileError(f"{target}() takes one number: {target}(x)", node)


def time_now(node: ast.Call) -> Found:
    """time.time()."""
    if node.args or node.keywords:
        return CompileError("time.time() takes no arguments", node)
    return seconds_of(call("millis", [], of(NUMBER)))


def unquoted_argument(node: ast.Call, target: str) -> ast.expr | CompileError:
    """The string unquote() or unquote_plus() is given."""
    name = target.rpartition(".")[2]
    if len(node.args) != 1 or node.keywords:
        return CompileError(f"{name}() takes one string: {name}(s)", node)
    return node.args[0]


def unquoted(value: Expr, target: str) -> Expr:
    """urllib.parse.unquote(s) and unquote_plus(s)."""
    if target == UNQUOTE:
        value = call("replace", [value, literal("+"), literal("%2B")], of(STRING))
    return call("decodeUrlComponent", [value], of(STRING))


def loads_argument(node: ast.Call) -> ast.expr | CompileError:
    """The string json.loads() is given."""
    if node.keywords or len(node.args) != 1:
        return CompileError("json.loads() takes one string: json.loads(s)", node)
    return node.args[0]


def dumps_argument(node: ast.Call) -> tuple[ast.expr, bool] | CompileError:
    """The value json.dumps() is given, and whether with indent=2."""
    match node:
        case ast.Call(args=[value], keywords=[]):
            return value, False
        case ast.Call(args=[value], keywords=[ast.keyword(arg="indent", value=indent)]):
            if source_of(indent) == "2":
                return value, True
    return CompileError(
        "json.dumps() takes one value: json.dumps(x) or json.dumps(x, indent=2)", node
    )


def dumped(node: ast.Call, value: Expr, indented: bool) -> Found:
    """json.dumps(x) as $string, which writes JSON text without the spaces
    Python puts after , and :, and indent=2 as $string(x, true), which
    writes what Python does. $string gives a string back as it is, so a
    value that may be one is written inside an object and cut out of its
    text with the quotes Python writes. It is cut out with $replace, as
    Step Functions' $substring miscounts past a character outside the
    Basic Multilingual Plane, such as an emoji."""
    text = of(STRING)
    if value.type is not None and STRING not in value.type.kinds:
        return call("string", [value, *([literal(True)] if indented else [])], text)
    if indented:
        return CompileError(
            "json.dumps(x, indent=2) needs x known not to be a string, such as x: dict",
            node,
        )
    written = call("string", [obj([("v", value)])], text)
    return call("replace", [written, WRAPPER, literal("")], text)


# An argument of a method: the type it must be of where that is known, None for
# any, and what a message says of it.
type Asked = tuple[str | None, str]


def string_arguments(node: ast.Call, name: str) -> list[Asked] | CompileError:
    """What each argument of a method of str is asked to be."""
    usage = STRING_METHODS.get(name, f"s.{name}()")
    if node.keywords:
        return CompileError(f"{name}() takes no keyword arguments here: {usage}", node)
    padding: list[Asked] = [
        (NUMBER, f"the width of {name}()"),
        (STRING, f"{name}() fills with a string"),
    ]
    asked: dict[tuple[str, int], list[Asked]] = {
        ("ljust", 1): padding[:1],
        ("ljust", 2): padding,
        ("rjust", 1): padding[:1],
        ("rjust", 2): padding,
        ("lower", 0): [],
        ("upper", 0): [],
        ("strip", 0): [],
        ("split", 0): [],
        ("split", 1): [(STRING, "split() splits at a string")],
        ("replace", 2): [(STRING, "replace() replaces strings")] * 2,
        ("replace", 3): [
            *[(STRING, "replace() replaces strings")] * 2,
            (NUMBER, "the count of replace()"),
        ],
        ("join", 1): [(None, "")],
        ("startswith", 1): [(STRING, "startswith() compares with a string")],
        ("endswith", 1): [(STRING, "endswith() compares with a string")],
    }
    found = asked.get((name, len(node.args)))
    if found is not None:
        return found
    if name == "split" and len(node.args) == 2:
        return CompileError(
            "split() takes no maximum; split it all and read the parts you need: "
            "s.split(sep)[0]",
            argument_written(node, 1),
        )
    return CompileError(f"{name}() is written {usage}", node)


def argument_written(node: ast.Call, position: int) -> ast.expr:
    """An argument of a call, or the call where it has none there, for a
    message to point at."""
    return node.args[position] if 0 <= position < len(node.args) else node


def string_method(
    node: ast.Call, name: str, receiver: Expr, arguments: Sequence[Expr], around: Around
) -> Found:
    """A method of str as the JSONata function for it, its arguments those
    string_arguments asks for."""
    text = of(STRING)
    match name, arguments:
        case (("lower" | "upper"), []):
            return call(f"{name}case", [receiver], text)
        case "strip", []:
            return call("replace", [receiver, OUTER_WHITESPACE, literal("")], text)
        case "split", []:
            return words_of(receiver, around)
        case "split", [separator]:
            return split_at(argument_written(node, 0), receiver, separator)
        case "replace", [old, new, *count]:
            return replaced(node, [receiver, old, new, *count])
        case (("ljust" | "rjust"), [width, *fill]):
            return padded(node, name, receiver, width, fill)
        case (("startswith" | "endswith"), [affix]):
            return compared_affix(receiver, affix, name)
        case "join", [items]:
            return joined_items(argument_written(node, 0), items, receiver)
        case _:
            usage = STRING_METHODS.get(name, f"s.{name}()")
            return CompileError(f"{name}() is written {usage}", node)


def words_of(value: Expr, around: Around) -> Expr:
    """s.split(), at runs of whitespace: $trim makes each run one space and
    removes the runs at both ends. Blank text trims to "", which $split reads
    as one empty part, where Python gives no parts at all."""
    strings = of(ARRAY, items=of(STRING))
    bindings, (trimmed,) = once(around, [call("trim", [value], of(STRING))])
    blank = binary(trimmed, "=", literal(""), COMPARE, of(BOOLEAN), True)
    parts = call("split", [trimmed, literal(" ")], strings)
    return block(bindings, conditional(blank, array([]), parts, strings))


def split_at(node: ast.expr, value: Expr, separator: Expr) -> Found:
    """s.split(sep)."""
    if written_text(separator) == "":
        return CompileError(
            "split() splits at one character or more; list(s) reads the "
            "text as its characters",
            node,
        )
    return call("split", [value, separator], of(ARRAY, items=of(STRING)))


def replaced(node: ast.Call, arguments: list[Expr]) -> Found:
    """s.replace(old, new) and s.replace(old, new, count), of s and them."""
    if any(written_text(old) == "" for old in arguments[1:2]):
        # Python writes new between every character and at both ends.
        return CompileError(
            "replace() replaces one character or more; Step Functions "
            "fails on an empty pattern",
            argument_written(node, 0),
        )
    if not all(whole_number(count) for count in arguments[3:]):
        # $replace fails below 0, where Python replaces every
        # occurrence, and takes 2.5 as 2, where Python raises.
        return CompileError(
            "the count of replace() is a whole number of 0 or more; "
            "leave it out to replace every occurrence",
            argument_written(node, 2),
        )
    return call("replace", arguments, of(STRING))


def padded(
    node: ast.Call, name: str, value: Expr, width: Expr, fill: Sequence[Expr]
) -> Found:
    """s.ljust(width), s.rjust(width) and with a character to fill with."""
    if not whole_number(width):
        # $pad takes 6.5 as 6, where Python raises.
        return CompileError(
            f"the width of {name}() is a whole number of 0 or more",
            argument_written(node, 0),
        )
    if written_number(width) is None:
        # $pad fills on the other side for a width below 0, where
        # Python leaves the text as it is.
        width = call("max", [array([width, literal(0)])], of(NUMBER))
    if name == "rjust":
        # $pad fills on the left for a negative width.
        number = width.template
        width = literal(-number) if type(number) is int else negate(width)
    written = written_text(fill[0]) if fill else None
    if written is not None and len(written) != 1:
        # $pad repeats a fill of several characters; Python raises.
        return CompileError(
            f"{name}() fills with one character", argument_written(node, 1)
        )
    return call("pad", [value, width, *fill], of(STRING))


def compared_affix(text: Expr, affix: Expr, name: str) -> Expr:
    """s.startswith(p) and s.endswith(p): the part of s as long as p,
    compared with p. A string holding a ${Name} placeholder is measured
    where it runs, since the deployment writes another text in its place."""
    template = affix.template
    spelled = (
        template
        if isinstance(template, str)
        and affix.code == string(template)
        and "${" not in template
        else None
    )
    size = (
        literal(len(spelled))
        if spelled is not None
        else call("length", [affix], of(NUMBER))
    )
    if name == "startswith":
        start = literal(0)
    elif spelled is not None:
        start = literal(-len(spelled))
    else:
        start = difference(call("length", [text], of(NUMBER)), size)
    part = call("substring", [text, start, size], of(STRING))
    return binary(part, "=", affix, COMPARE, of(BOOLEAN), True)


def joined_items(node: ast.expr, items: Expr, separator: Expr) -> Found:
    """sep.join(items). A value known to be a string joins its characters, as
    written; one that may be a list is joined as $join takes it, which
    returns a string as it is."""
    if items.type is not None and not items.type.kinds <= {ARRAY, STRING}:
        return CompileError(
            f"{written_as(node)} is {article(items.type.describe())}; "
            "join() takes a list of strings",
            node,
        )
    if items.type is not None and items.type.kinds == {STRING}:
        items = call("split", [items, literal("")], of(ARRAY))
    return call("join", [items, separator], of(STRING))


def dict_arguments(node: ast.Call, name: str) -> CompileError | None:
    """What is wrong with the arguments of a method of dict."""
    counts = {1, 2} if name == "get" else {0}
    if len(node.args) in counts and not node.keywords:
        return None
    usage = DICT_METHODS.get(name, f"d.{name}()")
    return CompileError(f"{name}() is written {usage}", node)


def values_of(mapping: Expr) -> Expr:
    """d.values()."""
    values = mapping.type.values if mapping.type else None
    each = call("each", [mapping, expression("function($v) { $v }")], None)
    return as_list(each, may_be_list(values), of(ARRAY, items=values))


def or_default(value: Expr, default: Expr, around: Around) -> Expr:
    """d.get(key, default) as the value when the key exists, and otherwise
    the default, or null without one."""
    # The value is written twice: tested, then read; one longer than a
    # path is bound first.
    bindings, (value,) = once(around, [value], [default], always=longer(value))
    present = call("exists", [value], of(BOOLEAN), boolean=True)
    chosen = conditional(present, value, default, union(value.type, default.type))
    # Where the key is missing, the default: never undefined unless it is.
    return replace(block(bindings, chosen), defined=default.defined)


def looked_up(mapping: Expr, key: Expr) -> Expr:
    """The value of a key that is read when it runs."""
    values = mapping.type.values if mapping.type else None
    return call("lookup", [mapping, key], values)


def listed(node: ast.expr, value: Expr, name: str) -> Found:
    """list(x): the keys of a dict, the characters of a string, or a list
    as it is, a JSON value being a copy already."""
    kind = known_kind(node, value, "dict", f"{name}() depends on the type")
    if isinstance(kind, CompileError):
        return kind
    if kind == OBJECT:
        return keys_of(value)
    if kind == STRING:
        return call("split", [value, literal("")], of(ARRAY, items=of(STRING)))
    if kind == ARRAY:
        return value
    return CompileError(
        f"{written_as(node)} is {article(kind)}; {name}() takes a dict, a list or a "
        "string",
        node,
    )


def makes_list(node: ast.expr, names: dict[str, str]) -> str | None:
    """The function whose set or iterator list() takes as a list in JSON:
    set(x), zip(a, b) and itertools.batched(xs, n); None for another
    expression."""
    if not isinstance(node, ast.Call) or node.keywords:
        return None
    function = node.func.id if isinstance(node.func, ast.Name) else None
    if function == "set" and len(node.args) == 1:
        return "set"
    if function == "zip" and len(node.args) >= 2:
        return "zip"
    target = qualified(node.func, names)
    if target == "itertools.batched" and len(node.args) == 2:
        return "batched"
    return None


def batched(node: ast.expr, items: Expr, size: Expr) -> Found:
    """itertools.batched(xs, n) as $partition, n written at node."""
    written = written_number(size)
    if written is not None and not (type(written) is int and written >= 1):
        # $partition makes no batches at all for 0 and batches of one
        # for 1.5, where Python raises, and fails for a negative size.
        # A size read at run time is not known here.
        return CompileError(
            "the size of itertools.batched() is a whole number of 1 or "
            "more, such as 10",
            node,
        )
    # $partition returns nothing for no items; brackets make that [].
    batches = call("partition", [items, size], None)
    return as_list(batches, False, of(ARRAY, items=items.type))


def encoded_text(node: ast.expr) -> ast.expr | None:
    """The text of s.encode(), or None for another expression."""
    match node:
        case ast.Call(
            func=ast.Attribute(value=text, attr="encode"), args=[], keywords=[]
        ):
            return text
        case _:
            return None


def hashed(
    node: ast.Call, digest: ast.expr, names: dict[str, str]
) -> tuple[str, ast.expr] | CompileError:
    """The algorithm and the text of hashlib.sha256(s.encode()).hexdigest() and
    the other algorithms, digest being what hexdigest() is of."""
    usage = CompileError(
        "hexdigest() is written hashlib.sha256(s.encode()).hexdigest()", node
    )
    if not isinstance(digest, ast.Call) or node.args or node.keywords:
        return usage
    target = target_of(digest.func, names)
    if not target and written_as(digest.func) in MODULE_IMPORTS:
        return CompileError(
            "hashlib is not imported; write import hashlib", digest.func
        )
    text = encoded_text(digest.args[0]) if len(digest.args) == 1 else None
    if target not in HASHES or digest.keywords or text is None:
        return usage
    return HASHES[target], text


def coded(
    node: ast.Call, made: ast.expr, names: dict[str, str]
) -> tuple[str, ast.expr, str] | CompileError:
    """The JSONata function, the text and what a message says of the text of
    base64.b64encode(s.encode()).decode() and base64.b64decode(s).decode(),
    made being what decode() is of: bytes are not JSON, so the text is encoded
    and decoded in the same expression."""
    usage = CompileError(f"decode() is written {BASE64_ANY}", node)
    if not isinstance(made, ast.Call) or node.args or node.keywords:
        return usage
    target = target_of(made.func, names)
    if not target and written_as(made.func) in MODULE_IMPORTS:
        return CompileError("base64 is not imported; write import base64", made.func)
    if target not in BASE64 or made.keywords or len(made.args) != 1:
        return usage
    written = BASE64_WRITTEN[target]
    if target == "base64.b64decode":
        rule = f"b64decode() reads a string: {written}"
        return BASE64[target], made.args[0], rule
    text = encoded_text(made.args[0])
    if text is None:
        return CompileError(f"b64encode() is written {written}", made)
    return BASE64[target], text, "encode() is a string method"


def is_uuid(node: ast.expr, names: dict[str, str]) -> bool:
    """Whether an expression is uuid.uuid4()."""
    return (
        isinstance(node, ast.Call)
        and qualified(node.func, names) == "uuid.uuid4"
        and not node.args
        and not node.keywords
    )


def range_shape(node: ast.Call) -> CompileError | None:
    """What is wrong with the arguments of range()."""
    if 1 <= len(node.args) <= 3 and not node.keywords:
        return None
    return CompileError(
        "range takes a stop, or a start, a stop and a step: range(10)", node
    )


def range_of(
    node: ast.Call, values: Sequence[Expr]
) -> tuple[Expr, Expr, int] | CompileError:
    """The start, stop and step of range(), whose step is a whole number
    written in the source."""
    match values:
        case [stop]:
            return literal(0), stop, 1
        case [start, stop]:
            return start, stop, 1
        case [start, stop, step] if type(step.template) is int and step.template:
            return start, stop, step.template
        case _:
            return CompileError(
                "the step of range is a nonzero whole number, such as 2 or -1",
                argument_written(node, 2),
            )


def range_list(start: Expr, stop: Expr, step: int) -> Expr:
    """range() as a value: [a..b] for a step of 1, and $range, which
    includes its end and returns one number as itself, for any other."""
    one = literal(1)
    end = difference(stop, one) if step > 0 else sum_of(stop, one)
    if step == 1:
        code = f"[{operand(start, ADD)}..{operand(end, ADD)}]"
    else:
        code = f"[{call('range', [start, end, literal(step)], None).code}]"
    return expression(
        code,
        uses([start, stop]),
        type=of(ARRAY, items=of(NUMBER)),
        constructor=True,
    )


def sort_options(node: ast.Call) -> tuple[ast.expr | None, bool] | CompileError:
    """The key= of sorted(), if any, and whether reverse=True."""
    if len(node.args) != 1:
        return CompileError("sorted() takes one argument: sorted(xs)", node)
    descending = False
    key = None
    for keyword in node.keywords:
        if keyword.arg == "key":
            key = keyword.value
        elif (
            keyword.arg == "reverse"
            and isinstance(keyword.value, ast.Constant)
            and isinstance(keyword.value.value, bool)
        ):
            descending = keyword.value.value
        else:
            return CompileError(
                "sorted() takes key= and reverse=True or reverse=False: "
                'sorted(xs, key=lambda x: x["price"])',
                keyword.value,
            )
    return key, descending


def in_order(node: ast.expr, listed: Expr, descending: bool) -> Found:
    """sorted(x), of numbers or strings, which are what JSONata's $sort
    orders without a function."""
    items = listed.type.items if listed.type else None
    if items is not None and items.kind not in {NUMBER, STRING}:
        return CompileError(
            f"the items of {written_as(node)} are {items.describe()}; "
            "sorted() orders numbers or strings, as JSONata's $sort does",
            node,
        )
    ordered = call("sort", [listed], listed.type)
    return call("reverse", [ordered], listed.type) if descending else ordered


def extreme_key(node: ast.Call, name: str) -> ast.expr | CompileError:
    """The key= of max() or min()."""
    if not node.args:
        return CompileError(f"{name}() is written {NUMBER_FUNCTIONS.get(name)}", node)
    if len(node.keywords) != 1 or node.keywords[0].arg != "key":
        return CompileError(
            f'{name}() takes key=: {name}(xs, key=lambda x: x["price"])', node
        )
    return node.keywords[0].value


def largest_first(name: str) -> bool:
    """Whether the first of the items in order is the largest: max() takes that
    one, and min() the smallest."""
    return name == "max"


def key_function(key: ast.expr, name: str) -> tuple[str, ast.expr] | CompileError:
    """The parameter and the value of a key=lambda."""
    match key:
        case ast.Lambda(
            args=ast.arguments(
                posonlyargs=[],
                args=[ast.arg(arg=parameter)],
                vararg=None,
                kwonlyargs=[],
                kwarg=None,
                defaults=[],
            ),
            body=body,
        ):
            return parameter, body
        case _:
            usage = f'{name}(xs, key=lambda x: x["price"])'
            return CompileError(
                f"the key of {name}() is a lambda of one item: {usage}", key
            )


def compared_items(
    source: Expr, body: ast.expr, read: Expr, around: Around
) -> tuple[str, str]:
    """The names of the two items $sort compares, given the key read of one.
    They are the function's own, hiding neither what the list reads nor
    what the key reads under a name of its own, in a function it calls too."""
    taken = (
        hides(around, [source])
        | {spelling(name, around.spellings) for name in read.variables}
        | {
            spelling(name.id, around.spellings)
            for name in ast.walk(body)
            if isinstance(name, ast.Name)
        }
    )
    first = unused("a", taken)
    return first, unused("b", taken | {first})


def comparator(
    items: tuple[str, str],
    keys: tuple[Expr, Expr],
    body: ast.expr,
    name: str,
    descending: bool,
) -> Found:
    """The function $sort takes, from a key=lambda: the key of one item
    against the key of the other. Python orders by the key and leaves items
    with the same key in order, which $sort does too, so reverse= turns the
    comparison around rather than the result."""
    one, other = keys
    if one.type is not None and one.type.kind not in {NUMBER, STRING}:
        return CompileError(
            f"the key of {name}() is {one.type.describe()}; JSONata orders "
            "numbers and strings",
            body,
        )
    symbol = "<" if descending else ">"
    return function([*items], binary(one, symbol, other, COMPARE, of(BOOLEAN), True))


JSONATA_USAGE = "jsonata(\"$pad($s, -5, '0')\", s=code)"


def jsonata_text(node: ast.Call, given: ast.expr | None) -> str | CompileError:
    """The expression of a jsonata() call, given what is written for its
    argument, if it has one."""
    text = constant_text(given)
    if text is None:
        return CompileError(
            "jsonata() takes the expression as a string written in the "
            f"source, or a name assigned one outside the machine: {JSONATA_USAGE}",
            node,
        )
    reference = unsupported_reference(text)
    if reference is not None:
        return CompileError(
            f"jsonata() reads {reference} where Step Functions gives it "
            "nothing to read, which it rejects: pass the value by name and "
            'read its variable, as jsonata("$v.a", v=value)',
            node,
        )
    problem = misread(text)
    return text if problem is None else CompileError(problem, node)


def jsonata_name(keyword: ast.keyword) -> str | CompileError:
    """The name a value of jsonata() is bound to."""
    name = keyword.arg
    if name is None:
        return CompileError(
            f"jsonata() takes each value by its name: {JSONATA_USAGE}", keyword.value
        )
    if name == "states" or name in JSONATA_FUNCTIONS:
        return CompileError(
            f"{name} would hide ${name} in the expression; choose another name",
            keyword,
        )
    return name


def bound_before(
    keyword: ast.keyword,
    value: Expr,
    bound: Sequence[str],
    spellings: Mapping[str, str],
) -> CompileError | None:
    """What is wrong with a value of jsonata() that reads a name bound before
    it: the block binds in order, and Python would give it the variable of that
    name."""
    read = {spelling(name, spellings) for name in value.variables}
    earlier = [name for name in bound if name in read]
    if not earlier:
        return None
    return CompileError(
        f"{keyword.arg} reads {earlier[0]}, which jsonata() binds before it; "
        "give the value to bind another name",
        keyword.value,
    )


def read_by_hand(
    text: str, bound: Sequence[str], variables: Collection[str], around: Around
) -> frozenset[str]:
    """The variables an expression written by hand reads: every $name in
    it that neither the call nor a function around it binds, under the
    Python name written that way. A name the definition renames is not
    among them: where the variable count is written $count_val, $count is
    the JSONata function. variables are those of the machine."""
    if settled(
        text, set(bound), {spelling(name, around.spellings) for name in variables}
    ):
        return frozenset()
    python = {spelled: name for name, spelled in around.spellings.items()}
    found = set(VARIABLE.findall(text)) - set(bound) - set(around.inner)
    return frozenset(
        python.get(name, name)
        for name in found
        if name in python or name not in around.spellings
    )


def jsonata_value(
    text: str, values: Sequence[tuple[str, Expr]], reads: frozenset[str]
) -> Expr:
    """jsonata(expression, name=value): the expression as it is written, in
    a block that binds each value to the variable of its name first, since
    a Python variable does not always keep its name in the definition."""
    if not values:
        return expression(text, reads, precedence=WRITTEN)
    bindings = "".join(f"${name} := {operand(v, ATOM)}; " for name, v in values)
    return expression(f"({bindings}{text})", uses([v for _, v in values]) | reads)


def consumed(node: ast.Call, name: str) -> ast.Call:
    """A call of name, with sum(x for x in xs), max(...), min(...), sorted(...)
    and list(...) of a generator expression, as the same call of the list
    comprehension: the function reads every item, so the value is the same and
    the ASL is the comprehension's. A generator anywhere else is not a JSON
    value and stays rejected."""
    if name not in CONSUMERS or len(node.args) != 1:
        return node
    generator = node.args[0]
    if not isinstance(generator, ast.GeneratorExp):
        return node
    listed = ast.ListComp(elt=generator.elt, generators=generator.generators)
    ast.copy_location(listed, generator)
    call = ast.Call(func=node.func, args=[listed], keywords=node.keywords)
    return ast.copy_location(call, node)


def inlined_again(node: ast.Call, name: str) -> CompileError:
    """The error for a function whose value calls the function itself."""
    return CompileError(
        f"{name}() calls itself, and its body would be written here "
        "without end; write the repetition as a loop",
        node,
    )
