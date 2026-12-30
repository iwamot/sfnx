"""What a module binds at its top level: imports, classes and values."""

import ast
import io
import re
import tokenize
from collections.abc import Collection, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from sfnx.diagnostics_logic import CompileError, written_as
from sfnx.expressions_logic import spellings
from sfnx.jsontypes_logic import AnnotationError, Type, annotation, structure

# What a name outside the machine may hold, along with the minus sign of a
# negative number. The compiler reads the module without running it, so the
# value is data written out, not a computation.
DATA = (ast.Constant, ast.List, ast.Dict, ast.Name, ast.Attribute)

TYPED_DICT = frozenset({"typing.TypedDict", "typing_extensions.TypedDict"})
# The qualifiers of a field that say whether its key may be left out, which
# is read with `in` or .get(); the value keeps the type inside them.
REQUIREMENT = frozenset(
    {
        "typing.NotRequired",
        "typing.Required",
        "typing_extensions.NotRequired",
        "typing_extensions.Required",
    }
)
ON_THE_CLASS = "derive it from TypedDict directly and declare every field on the class"


@dataclass(frozen=True)
class Constant:
    """A name assigned at the top level: the value written there, which the
    compiler writes in wherever the name is read, or the statement below
    that gives it another, which it would have to run, its annotation, and the
    names the module had assigned by that line, which is what the names
    inside the value read."""

    value: ast.expr | ast.stmt
    declared: ast.expr | None
    scope: dict[str, "Constant"]


@dataclass(frozen=True)
class Module:
    """names maps imported local names to what they import (sfnx.wait);
    classes and functions hold what the module defines at its top level,
    constants what it assigns there, identifiers every name it binds or reads,
    spellings the Step Functions variable of each name that cannot be one as it
    is, comments the comment lines right above a line of code, by that
    line, and state_names the name a `# state:` comment at the end of a line
    gives the state of the statement that starts there, by that line, with
    named the column of the statement on each such line that took it, filled
    in as they compile."""

    names: dict[str, str]
    classes: dict[str, ast.ClassDef]
    functions: dict[str, ast.FunctionDef]
    constants: dict[str, Constant]
    identifiers: frozenset[str]
    spellings: dict[str, str]
    comments: dict[int, str]
    typed: dict[str, Type]
    state_names: dict[int, str]
    named: dict[int, int]


def module(tree: ast.Module, source: str) -> Module | CompileError:
    """What a module binds, given its source and the tree of it."""
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    names = identifiers(tree)
    imported = imports(tree)
    if isinstance(imported, CompileError):
        return imported
    types = typed(tree, imported)
    if isinstance(types, CompileError):
        return types
    states = state_names(source)
    if isinstance(states, CompileError):
        return states
    return Module(
        imported,
        classes,
        functions,
        constants(tree),
        names,
        spellings(names),
        comments(source),
        types,
        states,
        {},
    )


def typed(tree: ast.Module, names: dict[str, str]) -> dict[str, Type] | CompileError:
    """The TypedDict classes the module defines, as the object types their
    fields declare, read without running the module. A class names the ones
    written above it, so they are read in order; one that names itself or one
    below it would need a type that refers to another, which the types here
    do not, and is rejected."""
    classes = [
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and any(qualified(base, names) in TYPED_DICT for base in node.bases)
    ]
    problem = untypable(tree, names, classes)
    if problem is not None:
        return problem
    pending = {node.name for node in classes}
    found: dict[str, Type] = {}
    for node in classes:
        declared = typed_dict(node, names, found, pending)
        if isinstance(declared, CompileError):
            return declared
        found[node.name] = declared
        pending.discard(node.name)
    return found


def untypable(
    tree: ast.Module, names: dict[str, str], classes: Collection[ast.ClassDef]
) -> CompileError | None:
    """What is wrong with a module that writes a TypedDict otherwise than as one
    of the classes: as a call, or as a class that derives from one of them."""
    typed_names = {node.name for node in classes}
    for node in tree.body:
        functional = written_as_call(node, names)
        if functional is not None:
            return CompileError(
                f"write {functional} as a class: class {functional}(TypedDict):",
                node,
            )
        if (
            isinstance(node, ast.ClassDef)
            and node not in classes
            and any(isinstance(b, ast.Name) and b.id in typed_names for b in node.bases)
        ):
            return CompileError(f"a TypedDict does not inherit; {ON_THE_CLASS}", node)
    return None


def typed_dict(
    node: ast.ClassDef, names: dict[str, str], above: dict[str, Type], pending: set[str]
) -> Type | CompileError:
    """One TypedDict class as the object type of its fields, which may name
    the classes above it. A field's NotRequired or Required says whether the
    key may be left out, which is what `in` and .get() read; the value has
    the type inside it either way."""
    if len(node.bases) != 1:
        return CompileError(f"a TypedDict does not inherit; {ON_THE_CLASS}", node)
    for keyword in node.keywords:
        if keyword.arg != "total" or not (
            isinstance(keyword.value, ast.Constant)
            and isinstance(keyword.value.value, bool)
        ):
            return CompileError(
                "a TypedDict takes total=False here and no other argument", keyword
            )
    # A name declared twice has its last type, as Python gives it.
    fields: dict[str, Type | None] = {}
    for statement in node.body:
        if isinstance(statement, ast.Pass) or (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        ):
            continue
        if (
            not isinstance(statement, ast.AnnAssign)
            or not isinstance(statement.target, ast.Name)
            or statement.value is not None
        ):
            return CompileError(
                "a TypedDict declares its fields only, one per line: name: type",
                statement,
            )
        declared = requirement(statement.annotation, names)
        recursive = next(
            (
                n
                for n in ast.walk(declared)
                if isinstance(n, ast.Name) and n.id in pending
            ),
            None,
        )
        if recursive is not None:
            return CompileError(
                "recursive TypedDicts are not supported; a field names a TypedDict "
                "written above its class, not the class itself or one below",
                recursive,
            )
        kind = annotation(declared, above)
        if isinstance(kind, AnnotationError):
            return CompileError(str(kind), kind.node)
        fields[statement.target.id] = kind
    return structure(*fields.items())


def requirement(node: ast.expr, names: dict[str, str]) -> ast.expr:
    """The type inside NotRequired[T] or Required[T], or the annotation as
    it is."""
    if isinstance(node, ast.Subscript) and qualified(node.value, names) in REQUIREMENT:
        return node.slice
    return node


def written_as_call(node: ast.stmt, names: dict[str, str]) -> str | None:
    """The name a top-level assignment binds to TypedDict("Name", {...}),
    the form the compiler does not read."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target: ast.expr = node.targets[0]
        value = node.value
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        target = node.target
        value = node.value
    else:
        return None
    if (
        isinstance(target, ast.Name)
        and isinstance(value, ast.Call)
        and qualified(value.func, names) in TYPED_DICT
    ):
        return target.id
    return None


def constants(tree: ast.Module) -> dict[str, Constant]:
    """The names the module assigns at its top level, to what is written for
    them and to the names the module had assigned by that line. A name
    assigned twice holds what the last assignment writes, and the names a
    value reads hold what they held where the value was written, as they do
    when Python runs the module: `B = {"n": A}` keeps the A of that line
    whatever a line below assigns A. A name that any other statement gives
    another value holds that statement, which the compiler does not run."""
    found: dict[str, Constant] = {}
    for node in tree.body:
        above = dict(found)
        given = given_values(node) & found.keys()
        found |= {name: Constant(node, None, above) for name in given}
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                found[target.id] = Constant(node.value, None, above)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            found[node.target.id] = Constant(node.value, node.annotation, above)
    return found


def given_values(node: ast.stmt) -> set[str]:
    """The names a statement at the top level of the module assigns, or whose
    value it changes in place: A += 1, A["k"] = v and A.append(v) too."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return set()
    parts = list(ast.walk(node))
    own = {
        id(name)
        for part in parts
        if isinstance(part, ast.comprehension)
        for name in ast.walk(part.target)
    }
    names: set[str] = set()
    for part in parts:
        if isinstance(part, ast.ExceptHandler) and part.name:
            names.add(part.name)
        elif isinstance(part, ast.Expr) and isinstance(part.value, ast.Call):
            called = part.value.func
            names |= {based_on(called)} if isinstance(called, ast.Attribute) else set()
        elif (
            isinstance(part, (ast.Name, ast.Subscript, ast.Attribute))
            and not isinstance(part.ctx, ast.Load)
            and id(part) not in own
        ):
            names.add(based_on(part))
    return names - {""}


def based_on(node: ast.expr) -> str:
    """The name a value is read from through attributes and subscripts, or an
    empty text where it is read from none."""
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


@dataclass(frozen=True)
class Names:
    """What the names in a scope hold for the places that take what is
    written out: the argument written for each parameter of the functions
    being called directly, the names the machine binds, and what the module
    assigns outside it."""

    arguments: Mapping[str, ast.expr]
    bound: AbstractSet[str]
    constants: Mapping[str, Constant]


def held(node: ast.expr, names: Names) -> ast.expr | CompileError:
    """The value a name assigned outside the machine holds, for the places
    that take what is written out, such as a resource ARN. A name the
    machine binds is itself, so its variable is read there instead. A
    parameter of a function called directly holds the argument written for
    it."""
    passed: set[str] = set()
    while (
        isinstance(node, ast.Name)
        and node.id in names.arguments
        and node.id not in passed
    ):
        passed.add(node.id)
        node = names.arguments[node.id]
    if isinstance(node, ast.Name) and node.id in names.bound:
        return node
    return holds(node, names.constants)


def holds(node: ast.expr, constants: Mapping[str, Constant]) -> ast.expr | CompileError:
    """What a name outside the machine holds, followed as far as one name is
    assigned another. Anything else is the node itself. Each step reads the
    next name in the scope of the line it was written on, so a name reassigned
    below is not what was read above; that scope holds only lines before it,
    which is what ends the walk."""
    while isinstance(node, ast.Name) and node.id in constants:
        found = constants[node.id]
        value = data(node.id, found.value, node)
        if isinstance(value, CompileError):
            return value
        node, constants = value, found.scope
    return node


def data(
    name: str, value: ast.expr | ast.stmt, node: ast.expr
) -> ast.expr | CompileError:
    """The value written for a name outside the machine, which the compiler
    reads as data: it does not run the module."""
    if isinstance(value, ast.stmt):
        return CompileError(
            f"{name} gets its value from line {value.lineno}, which the compiler "
            f"would have to run; assign it once, as {name} = ..., outside the machine",
            node,
        )
    computed = next(
        (
            found
            for found in ast.walk(value)
            if isinstance(found, ast.expr)
            and not isinstance(found, DATA)
            and not negative(found)
        ),
        None,
    )
    if computed is not None:
        return CompileError(
            f"{name} holds {written_as(computed)}, which the compiler would have to "
            "run; a name outside the machine holds JSON data and exception classes",
            node,
        )
    return value


def negative(node: ast.expr) -> bool:
    """Whether a node is a negative number. JSON writes the minus sign as part
    of the number, and Python parses it as a minus in front of one, which is
    the value written out and not a computation."""
    return (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, (int, float))
        and not isinstance(node.operand.value, bool)
    )


def comment_tokens(source: str) -> list[tokenize.TokenInfo]:
    """The comments of a source, none where Python cannot read it."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (SyntaxError, UnicodeError, tokenize.TokenError):
        return []
    return [token for token in tokens if token.type == tokenize.COMMENT]


def comments(source: str) -> dict[int, str]:
    """The lines of comments with nothing else on them that come right above a
    line of code, joined, by the number of that line. A blank line ends them."""
    texts: dict[int, str] = {}
    for token in comment_tokens(source):
        if token.line.lstrip().startswith("#"):
            text = token.string[1:]
            texts[token.start[0]] = text.removeprefix(" ")
    found: dict[int, str] = {}
    block: list[str] = []
    # Lines as Python counts them, which a form feed does not end.
    for number, line in enumerate(source.split("\n"), start=1):
        if number in texts:
            block.append(texts[number])
        elif line.strip():
            if block:
                found[number] = "\n".join(block)
            block = []
        else:
            block = []
    return found


# A comment that names a state: `# state: Name` at the end of the line of a
# statement. What reads like one but is not spelled so is rejected, so that a
# misspelled name is not taken for an ordinary comment.
STATE_NAME = re.compile(r"# state: (.*)")
LOOKS_LIKE_STATE_NAME = re.compile(r"#\s*states?\s*:", re.IGNORECASE)


def state_names(source: str) -> dict[int, str] | CompileError:
    """The names `# state:` comments give, by the line they end."""
    found: dict[int, str] = {}
    for token in comment_tokens(source):
        line, column = token.start
        if not LOOKS_LIKE_STATE_NAME.match(token.string):
            continue
        written = STATE_NAME.fullmatch(token.string)
        if written is None:
            return CompileError(
                "a state is named with # state: Name at the end of its line",
                line=line,
                column=column + 1,
            )
        if not token.line[:column].strip():
            return CompileError(
                "# state: names the statement on its own line; write it at the "
                "end of that line",
                line=line,
                column=column + 1,
            )
        name = written.group(1).strip()
        if not name:
            return CompileError(
                "# state: needs a name after it, such as # state: ChargeCard",
                line=line,
                column=column + 1,
            )
        found[line] = name
    return found


def identifiers(tree: ast.Module) -> frozenset[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return frozenset(names)


def imports(tree: ast.Module) -> dict[str, str] | CompileError:
    """Local names bound by module-level imports, to the names they import."""
    names: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.partition(".")[0]
                names[local] = alias.name if alias.asname else local
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                if alias.name == "*":
                    return CompileError(
                        f"import the names you use from {node.module} instead of *",
                        node,
                    )
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return names


def target_of(node: ast.expr, names: dict[str, str]) -> str:
    """The imported name an expression refers to, or an empty text where it
    refers to none."""
    return qualified(node, names) or ""


def qualified(node: ast.expr, names: dict[str, str]) -> str | None:
    """The imported name an expression refers to, such as sfnx.state_machine."""
    path = attributes(node)
    base = names.get(path[0]) if path else None
    return ".".join([base, *path[1:]]) if base else None


def attributes(node: ast.expr) -> list[str]:
    """The names in a dotted reference such as Lambda.ServiceException, none
    where it is not one."""
    path: list[str] = []
    while isinstance(node, ast.Attribute):
        path.append(node.attr)
        node = node.value
    return [node.id, *reversed(path)] if isinstance(node, ast.Name) else []
