"""Values read in place of the variables a state before assigns them, and the
code written for that."""

import itertools
import json
import re
from collections.abc import Mapping
from dataclasses import replace

from sfnx.expressions_logic import (
    ADD,
    ATOM,
    WRITTEN,
    Expr,
    array,
    binary,
    code_of,
    expression,
    literal,
    obj,
    operand,
    template_of,
    written,
)
from sfnx.jsontypes_logic import NUMBER, of
from sfnx.legality_logic import assigned_value
from sfnx.syntax_logic import (
    Place,
    atomic,
    builds,
    lone_variable,
    looser_than_and,
    names_read,
    path_alone,
    reads_of,
    stronger_numeric_test,
)


def read_through(
    template: object,
    values: dict[str, Expr],
    around: Expr | None = None,
) -> object:
    """A template that reads each variable as the value a state before it
    assigns, as the Assign of that state evaluates it: a value read once, or
    a path, in its place, and a longer one read more than once bound to the
    variable's name first, so that it is written and evaluated once, as a
    hand-writer binds it. Where a value put in place or another bound one
    reads such a name, which it means from before the state, each is put in
    place instead. The expression it writes is an Expr, whose properties
    are composed from the field's and the values', as composed says; a part
    of an object or an array reads what the whole around it reads."""
    leaf = template
    template = template_of(leaf)
    around = leaf if isinstance(leaf, Expr) else around
    if isinstance(template, dict):
        return {k: read_through(v, values, around) for k, v in template.items()}
    if isinstance(template, list):
        return [read_through(v, values, around) for v in template]
    code = code_of(template)
    if code is None:
        return leaf
    reads = {name: spelled_in(code, name) for name in values}
    bound = bound_first(values, reads)
    placed = {n: v for n, v in values.items() if n not in bound and reads[n]}
    if not bound and len(placed) == 1 and lone_variable(code) == next(iter(placed)):
        return in_place_of(leaf, next(iter(placed.values())))
    if placed:
        # All at once: a value put in place may read the name of another from
        # before the state, which is not to be put in place again.
        code = put_in_place(
            code,
            {n: v.code for n, v in placed.items()},
            {n: operand(v, ATOM) for n, v in placed.items()},
        )
    if bound:
        bindings = "".join(f"${n} := {values[n].code}; " for n in bound)
        code = f"({bindings}{code})"
    return composed(
        leaf, code, [v for n, v in values.items() if reads[n]], around=around
    )


def bound_first(values: Mapping[str, Expr], reads: Mapping[str, int]) -> list[str]:
    """The variables bound to their values before the code that reads them, given
    how often it reads each: those bound_once says, or none where a value put in
    place or another bound one reads such a name."""
    bound = [
        name
        for name, value in values.items()
        if reads.get(name, 0) > 1 and bound_once(name, value, reads[name])
    ]
    hidden = any(
        reads.get(name) and value.variables & (set(bound) - {name})
        for name, value in values.items()
    )
    return [] if hidden else bound


def spelled_in(code: str, name: str) -> int:
    """How often code writes the variable of a name."""
    return len(re.findall(rf"\${re.escape(name)}(?!\w)", code))


def put_in_place(code: str, values: Mapping[str, str], alone: Mapping[str, str]) -> str:
    """Code that reads each variable of values as its value, all at once, as
    a value put in place may read the name of another from before the state,
    and each as alone writes it: an array a value builds, where the array
    written around the variable holds its items, in place of that array, as
    [$xs] is the list $xs, and an array or an object a value builds as it is
    where the variable is an operand alone. Code the parser cannot read stays
    as it is: the passes write a value in place only where it can, as captures
    says."""
    parts: list[str] = []
    last = 0
    for start, end, name, place in reads_of(code, values) or []:
        value = values[name]
        if place is Place.ITEM and builds(value) and value.startswith("["):
            text = value
        elif place is Place.ITEM:
            text = f"[{alone[name]}]"
        elif place is Place.OPERAND and builds(value):
            text = value
        else:
            text = alone[name]
        parts += [code[last:start], text]
        last = end
    return "".join(parts) + code[last:]


def shorter(first: Expr, second: Expr) -> bool:
    """Whether one value is written in fewer characters than another."""
    sizes = [len(json.dumps(v.template, default=str)) for v in (first, second)]
    return sizes[0] < sizes[1]


def bound_in(value: Expr, bindings: dict[str, Expr]) -> Expr:
    """A value that reads variables bound at its start to the expressions
    they take: one expression, ($name := ...; value), whose own properties
    are composed with theirs."""
    names = "".join(f"${n} := {v.code}; " for n, v in bindings.items())
    return composed(value, f"({names}{value.code})", list(bindings.values()))


def bound_once(name: str, value: Expr, reads: int) -> bool:
    """Whether a value read reads times is bound to its name first rather
    than written at each read: one the binding makes shorter, as a
    hand-writer binds a long value and spells a path out again. A value
    written in the source stays in place, where a later pass reads it as a
    constant. One that changes on evaluation is not read more than once
    here: the passes refuse that before."""
    if written(value.template):
        return False
    placed = reads * len(operand(value, ATOM))
    binding = len(f"(${name} := {value.code}; )") + reads * len(f"${name}")
    return binding < placed


def composed(
    leaf: object,
    code: str,
    values: list[Expr],
    shape: object = None,
    around: Expr | None = None,
) -> Expr:
    """The Expr of code written from a field's expression, leaf, with values
    read in place of variables it reads. The field's expression was judged
    with variables, which are never undefined and fail for nothing, in their
    place, so the code is never undefined where the field's expression is
    not and no value is, and fails for no value where the field's
    expression fails for none and each value is never undefined and fails
    for none.
    A field that holds a template, whose properties are not known, gives
    the code none of them. Where the field is written as an object or an
    array with expressions among its values, shape is that template. The
    code reads, of each variable, the assignments the field's expression
    read, or, for a part of an object or an array, what the whole around it
    read, and those each value read. So too it fails where a value that may
    fail or be undefined fails, and where the field's expression does, unless
    that is never undefined and fails for no value."""
    precedence = ATOM if path_alone(code) else WRITTEN
    read = frozenset(names_read(code))
    failing = [v.fails for v in values if not (v.defined and v.total)]
    if not isinstance(leaf, Expr):
        found = expression(code, read, precedence)
        outer = around.reads if around is not None else frozenset()
        carried = outer.union(*(v.reads for v in values))
        found = replace(
            found,
            reads=frozenset(pair for pair in carried if pair[0] in read),
            fails=frozenset().union(
                around.fails if around is not None else frozenset(), *failing
            ),
        )
    else:
        found = expression(
            code,
            read,
            precedence,
            leaf.type,
            leaf.boolean,
            defined=leaf.defined and all(v.defined for v in values),
            total=leaf.total and all(v.total and v.defined for v in values),
        )
        carried = leaf.reads.union(*(v.reads for v in values))
        found = replace(
            found,
            reads=frozenset(pair for pair in carried if pair[0] in read),
            defines=leaf.defines,
            excepts=leaf.excepts,
            fails=frozenset().union(
                frozenset() if leaf.defined and leaf.total else leaf.fails, *failing
            ),
        )
    return found if shape is None else replace(found, template=shape)


def in_place_of(leaf: object, value: object) -> object:
    """A value written whole where a field read only a variable: the value,
    as the assignment the field is the value of, if any, which fails where
    the value fails."""
    if not isinstance(value, Expr):
        return value
    if not isinstance(leaf, Expr):
        return replace(value, defines=None)
    return replace(value, defines=leaf.defines, excepts=leaf.excepts)


def as_expr(leaf: object) -> Expr:
    """A field as an Expr: the Expr it holds, or its template as an
    expression whose properties are not known."""
    if isinstance(leaf, Expr):
        return leaf
    return assigned_value(leaf) or expression(template_code(leaf))


def template_code(template: object) -> str:
    """The JSONata of an Assign value: an expression as it is, and a value
    written out as the JSON it is, with the expressions in it."""
    template = template_of(template)
    if isinstance(template, dict):
        pairs = (f"{json.dumps(k)}: {template_code(v)}" for k, v in template.items())
        return "{" + ", ".join(pairs) + "}"
    if isinstance(template, list):
        return "[" + ", ".join(template_code(v) for v in template) + "]"
    code = code_of(template)
    return json.dumps(template, default=str) if code is None else code


def grouped(code: str) -> str:
    """Code to read in place of a variable: as it is where it reads as one
    operand, and in parentheses otherwise."""
    if atomic(code):
        return code
    return f"({code})"


def both(first: object, second: object, *, first_follows: bool = False) -> object:
    """The test of two Condition templates, the first before the second, each
    in parentheses where it has an operator that binds looser than `and`. A
    Condition written as true or false, as `if False:` is, decides without
    the second where it is first, as `and` evaluates no more once one side
    is false, and is written into the test where it is second, after the
    first, which may fail.
    Where first_follows is set, the first test is also the fallback rule
    after the copied rules. Same-path numeric bounds can then keep the
    stronger test: undefined still fails the Choice, either here or in
    that fallback, before any way is taken."""
    if isinstance(template_of(first), bool):
        return second if template_of(first) else False
    codes = [template_code(first), template_code(second)]
    tests = [f"({code})" if looser_than_and(code) else code for code in codes]
    parts = [c for c in (first, second) if isinstance(c, Expr)]
    code = (stronger_numeric_test(*tests) if first_follows else None) or " and ".join(
        tests
    )
    found = composed(None, code, [])
    return replace(
        found,
        reads=frozenset().union(*(c.reads for c in parts)),
        fails=frozenset().union(*(c.fails for c in parts)),
    )


def written_value(template: object) -> Expr:
    """A value written out in the source as the expression the translation
    writes for it, to read in place of the variable it is assigned. What is
    no JSON value reads as its text."""
    if isinstance(template, Expr):
        return template
    if isinstance(template, list):
        return array([written_value(item) for item in template])
    if isinstance(template, dict):
        return obj([(k, written_value(v)) for k, v in template.items()])
    if template is None or isinstance(template, (str, int, float)):
        return literal(template)
    return literal(str(template))


def both_reads(mine: object, theirs: object) -> object:
    """A state that takes the place of another of the same fields, or a part of
    it: each of its expressions reads, on the ways the other led, what the
    other's read, so it has the reads of both."""
    if isinstance(mine, Expr) and isinstance(theirs, Expr):
        return replace(mine, reads=mine.reads | theirs.reads)
    if isinstance(mine, dict) and isinstance(theirs, dict):
        return {key: both_reads(value, theirs.get(key)) for key, value in mine.items()}
    if isinstance(mine, list) and isinstance(theirs, list):
        paired = itertools.zip_longest(mine, theirs[: len(mine)])
        return [both_reads(one, other) for one, other in paired]
    return mine


# An expression that is only an operation on two integers written out, as
# reading a value written in the source into `$n + 1` gives.
SUM = re.compile(r"\{% (-?\d+) ([-+*]) (-?\d+) %\}")


def written_sum(template: object) -> object:
    """A template that is only a sum, difference or product of integers
    written out, as the value, as fold writes one in the source: 1 for
    0 + 1. Anything else stays as it is."""
    text = template_of(template)
    found = SUM.fullmatch(text) if isinstance(text, str) else None
    if found is None:
        return template
    left, right = literal(int(found[1])), literal(int(found[3]))
    return in_place_of(template, binary(left, found[2], right, ADD, of(NUMBER)))
