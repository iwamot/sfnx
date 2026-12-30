"""Python expressions to JSONata: the order their parts are translated in, and
the variables bound where each part appears."""

import ast
import dataclasses
from collections.abc import Callable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from sfnx.calls_logic import (
    DICT_METHODS,
    MATH_FUNCTIONS,
    Calls,
    batched,
    bound_before,
    call_of,
    called_name,
    calls,
    coded,
    comparator,
    compared_items,
    consumed,
    converted,
    default_of,
    dict_arguments,
    dict_rule,
    dumped,
    dumps_argument,
    extreme_key,
    hashed,
    in_order,
    inlined_again,
    is_instance,
    is_uuid,
    jsonata_name,
    jsonata_text,
    jsonata_value,
    key_function,
    largest_first,
    listed,
    loads_argument,
    looked_up,
    makes_list,
    math_call,
    not_json,
    of_numbers,
    only_argument,
    or_default,
    range_list,
    range_of,
    range_shape,
    read_by_hand,
    reads_string,
    sort_options,
    string_arguments,
    string_method,
    string_rule,
    time_now,
    unimported_export,
    unquoted,
    unquoted_argument,
    unsupported_builtin,
    unsupported_method,
    values_of,
)
from sfnx.comprehension_logic import (
    ITEMS_RULE,
    ONE_OR_ITEMS,
    ONE_VARIABLE,
    as_it_is,
    dict_of,
    dict_of_items,
    flattened,
    hidden_by,
    item_read,
    item_type,
    items_variables,
    iterated,
    mapped,
    one_for,
    one_variable_of,
    outermost,
    parameters_of,
    quantified,
    quantified_argument,
    starred_element,
    unpacked,
    unpacked_entry,
    unpacking,
    value_type,
    variable_of,
)
from sfnx.datetimes_logic import (
    Moment,
    Span,
    datetime_argument,
    datetime_moment,
    datetime_value,
    epoch_millis,
    is_seconds,
    made_datetime,
    moved,
    no_arguments,
    seconds_between,
    seconds_of,
    sides_of,
    strftime_picture,
    strftime_usage,
    takes_time,
    timedelta_attribute,
    timedelta_span,
    timestamp_text,
    timestamp_usage,
    total_seconds_usage,
    written_seconds,
)
from sfnx.diagnostics import accepted
from sfnx.diagnostics_logic import CompileError
from sfnx.expressions_logic import (
    Expr,
    array,
    block,
    call,
    conditional,
    index,
    literal,
    negate,
    spelling,
)
from sfnx.format_logic import field_text, pieces_joined, spec_of, unformatted
from sfnx.integrations_logic import Integration, ResourceError
from sfnx.integrations_service import integration, operation_resource
from sfnx.jsontypes_logic import ARRAY, NUMBER, OBJECT, STRING, Type, of, union
from sfnx.module_logic import Constant, Names, data, held, target_of
from sfnx.tasks_logic import (
    TOKENED,
    Makes,
    StateCall,
    activity_called,
    activity_shape,
    composed_state,
    composing,
    ended_with,
    integration_pattern,
    maker,
    misplaced,
    missing_arguments,
    missing_token,
    operation_arguments,
    operation_named,
    operation_options,
    option_name,
    options_given,
    options_problem,
    resource_text,
    second_argument,
    state_here,
    state_kind,
    task_shape,
    task_state,
)
from sfnx.translate_logic import (
    CONTEXT_OBJECT,
    Around,
    Bound,
    Compared,
    Proven,
    Runs,
    addition,
    arguments_past,
    arithmetic,
    arithmetic_symbol,
    average_of,
    backwards,
    beside,
    bound_at,
    bound_names,
    bound_written,
    cast,
    chain,
    characters_between,
    chosen,
    class_name_of,
    constant_text,
    datetimes_compared,
    declared_as,
    defaultless,
    error_name,
    including,
    is_context,
    item_at,
    items_between,
    junction,
    key_read,
    keys_of,
    machine_bindings,
    mapping,
    named,
    named_argument,
    narrowing,
    negation,
    numbers,
    numeric,
    object_key,
    of_kind,
    once,
    parameter,
    parts_of,
    proven_after,
    reads_arguments,
    retyped,
    reversed_value,
    runs_given,
    signed_number,
    sliced_kind,
    there,
    truth,
    unassigned,
    unpacked_dict,
    unread,
    unsupported,
    written_in,
    written_key,
    written_literal,
    written_test,
)

# Builds the state of a call whose functions compile to scopes of their own,
# parallel() and the maps, giving its fields and the type of its result. The
# Translator is the one that translates the arguments of the call.
type Compose = Callable[
    ["Translator", ast.Call, str], tuple[dict[str, object], Type | None]
]
# Finds what a call of a function gives, given the variables bound where the call
# is written: the value its body returns and the argument for each parameter.
type Returned = Callable[
    [ast.Call, Mapping[str, Expr]], tuple[ast.expr, dict[str, ast.expr]]
]


@dataclass(frozen=True, eq=False)
class Translator:
    """Translate expressions against the variables bound where they appear.

    A part of an expression that binds more variables is translated by a
    Translator of its own, made from the one around it.
    """

    bindings: dict[str, Expr]
    # What each imported name imports, so a call to sfnx.wait can be told apart.
    names: dict[str, str]
    spellings: dict[str, str]
    # What the module assigns outside the machine, less the names this scope
    # assigns, which are its own as they are in Python.
    constants: dict[str, Constant]
    # Variables assigned on some paths to here only.
    partial: set[str]
    compose: Compose
    # The TypedDict classes of the module, which an annotation may name.
    typed: Mapping[str, Type]
    # Whether a name is a function defined for parallel() or a map.
    is_function: Callable[[str], bool] = lambda name: False
    # The value a function whose body only returns one returns, called inside an
    # expression where the variables given are bound, and the argument written
    # for each parameter.
    returned: Returned = lambda call, bindings: (call, {})
    # The parameters of the functions being called directly, each with the
    # argument written for it, for the places that take what is written.
    arguments: dict[str, ast.expr] = dataclasses.field(default_factory=dict)
    # Loop variables of loops that have ended.
    expired: set[str] = dataclasses.field(default_factory=set)
    # The function of a distributed_map being compiled, which reads nothing
    # from outside its parameters, and the names it assigns.
    isolated: str | None = None
    local: AbstractSet[str] = frozenset()
    # The call of the statement that makes a state, which reads as its result.
    # No other call can make one.
    task: StateCall | None = None
    # Whether these are the arguments of a task that can read the task token.
    token_readable: bool = False
    # The names JSONata binds around here, the parameters of comprehensions and
    # the variables of blocks. They are read as themselves, so nothing else may
    # take them.
    inner: tuple[str, ...] = ()
    # The functions whose value is being written in, innermost last.
    inlining: tuple[str, ...] = ()
    # The names a part of the expression around here binds, each with what the
    # machine binds it to, if anything, which is what a function called here
    # reads under that name.
    hidden: Mapping[str, Expr | None] = dataclasses.field(default_factory=dict)

    @property
    def around(self) -> Around:
        return Around(self.spellings, self.inner)

    @property
    def written_names(self) -> Names:
        """What the names here hold, for held."""
        return Names(self.arguments, self.bindings.keys(), self.constants)

    def outside(self, node: ast.Name) -> Expr:
        """A name assigned outside the machine, read as the value written
        there: the compiler writes that value in where the name is used, so
        the name itself reaches neither the definition nor Step Functions."""
        found = self.constants[node.id]
        # The value is written outside the machine, where the variables of the
        # machine are not in scope, as they are not when Python runs the
        # module, and where the names it reads are those assigned above it.
        module = replace(self, bindings={}, constants=found.scope)
        value = module.expr(accepted(data(node.id, found.value, node)))
        return accepted(declared_as(value, found.declared, self.typed))

    def holds(self, node: ast.expr) -> ast.expr:
        """The value a name assigned outside the machine holds, as held says."""
        return accepted(held(node, self.written_names))

    def statement_value(self, node: ast.expr) -> tuple[Expr, StateCall | None]:
        """The value of an assignment, a return or an expression statement,
        with the task() it calls, if any."""
        places = list(self.state_calls(node))
        if not places:
            return self.expr(node), None
        first, *others = places
        first.check(alone=True)
        for other in others:
            other.check(alone=False)
        call = first.translator.state_call(first.node)
        return replace(self, task=call).expr(node), call

    def state_calls(
        self, node: ast.AST, runs: Runs = Runs.ONCE
    ) -> "Iterator[StatePlace]":
        """The calls in an expression that make a state, in the functions
        written into it too, in order. runs is how often the expression runs.
        What the arguments of such a call hold is left to its translation."""
        if isinstance(node, ast.Name):
            if node.id in self.arguments and node.id not in self.bindings:
                given = self.arguments[node.id]
                yield from self.past(node.id).state_calls(given, runs)
            return
        if isinstance(node, ast.Call):
            if state_kind(target_of(node.func, self.names)) is not None:
                yield StatePlace(self, node, runs)
                return
            name = written_in(node, self.inlining)
            if name is not None and self.is_function(name):
                yield from self.called_state_calls(node, name, runs)
                return
        parts = parts_of(node, runs)
        for part in parts.first:
            yield from self.state_calls(part, runs)
        inside = self.binding(dict.fromkeys(parts.names, literal(None)))
        for part in parts.rest:
            yield from inside.state_calls(part, parts.more)

    def called_state_calls(
        self, node: ast.Call, name: str, runs: Runs
    ) -> "Iterator[StatePlace]":
        """The calls that make a state in the arguments of a function called in
        an expression, and in the value it returns."""
        returned, written = self.returned(node, self.bindings)
        given = [p for value in written.values() for p in self.state_calls(value, runs)]
        yield from given
        unread = self.calling(name, dict.fromkeys(written, literal(None)))
        places = list(unread.state_calls(returned, runs))
        if reads_arguments([p.runs for p in given], [p.runs for p in places]):
            passed = {name: self.expr(value) for name, value in written.items()}
            runs = runs_given(runs, [*passed.values()])
            places = self.calling(name, passed).state_calls(returned, runs)
        yield from places

    def binding(self, names: Mapping[str, Expr]) -> "Translator":
        """The one for a part that binds names of its own."""
        return replace(
            self,
            bindings={**self.bindings, **names},
            hidden=bound_names(names, self.bindings, self.hidden),
        )

    def within(self, names: Mapping[str, Type | None]) -> "Translator":
        """The one for the conditions and the results of a comprehension over
        the variables of names."""
        parameters = parameters_of(names, self.around)
        spelled = [spelling(name, self.spellings) for name in names]
        around = including(self.around, spelled)
        return replace(self.binding(parameters), inner=around.inner)

    def beside(self, bindings: Sequence[tuple[str, Expr]]) -> "Translator":
        """The one for the code of a block, after its bindings."""
        return replace(self, inner=beside(self.around, bindings).inner)

    def narrowed(self, types: Proven) -> "Translator":
        """The one for a part where a test proved the variables of these
        types."""
        return replace(self, bindings=retyped(self.bindings, types))

    def past(self, name: str) -> "Translator":
        """The one for the argument written for a parameter."""
        return replace(self, arguments=arguments_past(self.arguments, name))

    def expr(self, node: ast.expr) -> Expr:
        match node:
            case ast.Constant():
                return accepted(written_literal(node.value, node))
            case ast.Name():
                return self.name(node)
            case ast.Attribute():
                return self.attribute(node)
            case ast.List():
                return array([self.expr(item) for item in node.elts])
            case ast.Dict():
                return self.mapping(node)
            case ast.Subscript():
                return self.subscript(node)
            case ast.UnaryOp():
                return self.unary(node)
            case ast.BinOp():
                return self.arithmetic(node)
            case ast.BoolOp():
                values = self.operands(node, Translator.expr)
                return accepted(chosen(node, values, self.names, self.around))
            case ast.Compare():
                return self.compare(node)
            case ast.IfExp():
                return self.choice(node)
            case ast.Call():
                return self.call(node)
            case ast.ListComp():
                return self.comprehension(node)
            case ast.DictComp():
                return self.dict_comprehension(node)
            case ast.JoinedStr():
                return self.formatted(node)
            case _:
                raise unsupported(node)

    def name(self, node: ast.Name) -> Expr:
        if node.id in self.bindings:
            return self.bindings[node.id]
        if node.id in self.arguments:
            # An argument that is not a value where the call is written
            # is not one where the function reads it either.
            return self.past(node.id).expr(self.arguments[node.id])
        if is_context(node, self.names):
            return CONTEXT_OBJECT
        self.check_import(node)
        accepted(unread(node, self.expired, self.partial))
        # A name the machine does not assign is read outside it, as
        # Python reads a global.
        if node.id in self.constants:
            return self.outside(node)
        raise unassigned(node, self.isolated, self.local)

    def attribute(self, node: ast.Attribute) -> Expr:
        if is_context(node, self.names):
            return CONTEXT_OBJECT
        classed = class_name_of(node, self.bindings)
        if classed is not None:
            caught = accepted(named_argument(classed))
            return accepted(error_name(caught, self.expr(caught)))
        if accepted(takes_time(node.value, self.names, self.defines_timedelta)):
            raise timedelta_attribute(node)
        if isinstance(node.value, ast.Call):
            # A call sfnx cannot compile is what to rewrite: its result has no
            # key to read in place of the attribute either.
            self.expr(node.value)
        raise unsupported(node)

    def choice(self, node: ast.IfExp) -> Expr:
        test = self.condition(node.test, cast_by_reader=True)
        when, unless = narrowing(node.test, self.bindings)
        then = self.narrowed(when).expr(node.body)
        otherwise = self.narrowed(unless).expr(node.orelse)
        return conditional(test, then, otherwise, union(then.type, otherwise.type))

    def comprehension(self, node: ast.ListComp) -> Expr:
        accepted(starred_element(node))
        return self.flattened(node.generators, node.elt)

    def flattened(
        self,
        generators: Sequence[ast.comprehension],
        elt: ast.expr,
        first: ast.expr | None = None,
    ) -> Expr:
        """[f(x, y) for x in xs if c for y in ys(x)]: the first for over the
        comprehension of the fors after it. first is the list the first for
        of the whole iterates."""
        generator, rest = generators[0], generators[1:]
        name = self.comprehended(generator, ONE_VARIABLE)
        source = self.iterated(generator.iter, whole=bool(rest), first=first)
        tests, inside = self.within({name: item_type(source)}).conditions(generator.ifs)
        inner = (
            inside.flattened(rest, elt, outermost(first, generator))
            if rest
            else inside.expr(elt)
        )
        accepted(hidden_by({name: generator.target}, [inner, *tests]))
        spelled = spelling(name, self.spellings)
        if rest:
            return flattened(source, spelled, tests, inner, self.around)
        return mapped(source, spelled, tests, inner, itself=named(elt, name))

    def comprehended(self, generator: ast.comprehension, rule: str) -> str:
        """The variable a for of a comprehension binds."""
        name = variable_of(generator, rule)
        if isinstance(name, CompileError) and unpacking(generator.iter):
            # Raise the advice of enumerate() or zip(), which says what to
            # count with, rather than the rule.
            self.expr(generator.iter)
        return accepted(name)

    def conditions(self, ifs: list[ast.expr]) -> tuple[list[Expr], "Translator"]:
        """The if conditions of a comprehension, each narrowing the ones after
        it and the result, as they do in an if statement, and the one for the
        result."""
        tests = []
        here = self
        for test in ifs:
            tests.append(here.condition(test))
            when, _ = narrowing(test, here.bindings)
            here = here.narrowed(when)
        return tests, here

    def dict_comprehension(self, node: ast.DictComp) -> Expr:
        # {**d for d in ds} leaves the value out.
        if node.value is None:
            raise unpacked_entry(node)
        generator = accepted(one_for(node))
        if unpacked(generator.iter) == "items":
            return self.items_comprehension(node, node.value, generator)
        name = self.comprehended(generator, ONE_OR_ITEMS)
        source = self.iterated(generator.iter)
        entries = self.within({name: item_type(source)})
        tests, inside = entries.conditions(generator.ifs)
        key = inside.expr(node.key)
        value = inside.expr(node.value)
        accepted(hidden_by({name: generator.target}, [key, value, *tests]))
        spelled = spelling(name, self.spellings)
        return accepted(dict_of(source, spelled, tests, node.key, key, value))

    def items_comprehension(
        self, node: ast.DictComp, written: ast.expr, generator: ast.comprehension
    ) -> Expr:
        """{k: v for k, v in d.items() if c} over the dict itself."""
        first, second, mapping = accepted(items_variables(generator))
        source = self.operand(mapping, OBJECT, ITEMS_RULE)
        entries = self.within({first.id: of(STRING), second.id: value_type(source)})
        tests, inside = entries.conditions(generator.ifs)
        key = inside.expr(node.key)
        value = inside.expr(written)
        accepted(hidden_by({first.id: first, second.id: second}, [key, value, *tests]))
        spelled = (
            spelling(second.id, self.spellings),
            spelling(first.id, self.spellings),
        )
        itself = as_it_is(node, written, (first, second))
        return accepted(
            dict_of_items(source, spelled, tests, node.key, key, value, itself)
        )

    def quantified(self, node: ast.Call, name: str) -> Expr:
        """any(xs) and all(xs), of a list or of a generator expression."""
        argument = accepted(quantified_argument(node, name))
        if not isinstance(argument, ast.GeneratorExp):
            source = self.iterated(argument, call_of(name), whole=True)
            spelled = parameter(self.around, "x", [source])
            item = item_read(spelled, source)
            element = accepted(truth(argument, item, self.around))
            return quantified(name, source, spelled, [], element, self.around)
        generator = accepted(one_for(argument))
        variable = self.comprehended(generator, one_variable_of(name))
        source = self.iterated(generator.iter, call_of(name), whole=True)
        entries = self.within({variable: item_type(source)})
        tests, inside = entries.conditions(generator.ifs)
        value = inside.expr(argument.elt)
        element = accepted(truth(argument.elt, value, inside.around))
        accepted(hidden_by({variable: generator.target}, [element, *tests]))
        spelled = spelling(variable, self.spellings)
        return quantified(name, source, spelled, tests, element, self.around)

    def iterated(
        self,
        node: ast.expr,
        subject: str = "a comprehension",
        *,
        whole: bool = False,
        first: ast.expr | None = None,
    ) -> Expr:
        """What a comprehension iterates, as iterated of comprehension_logic
        says."""
        return accepted(iterated(node, self.expr(node), subject, whole, first))

    def formatted(self, node: ast.JoinedStr) -> Expr:
        """An f-string."""
        pieces = []
        for value in node.values:
            if isinstance(value, ast.FormattedValue):
                pieces.append(self.formatted_value(value))
            else:
                pieces.append(self.expr(value))
        return pieces_joined(pieces)

    def formatted_value(self, node: ast.FormattedValue) -> Expr:
        """A value in an f-string."""
        spec = accepted(spec_of(node))
        spelled = self.stringified(node.value)
        if spelled is None:
            return accepted(field_text(node, self.expr(node.value), spec))
        if spec is not None:
            raise unformatted(node, datetime=not is_uuid(node.value, self.names))
        return spelled

    def condition(self, node: ast.expr, cast_by_reader: bool = False) -> Expr:
        """A JSON boolean for if, while and the tests inside expressions.
        Comparisons and their and / or / not are used as they are. A value
        that may be missing is read as it is, as a hand-writer reads it: =,
        != and in are false for it, and and or read it as false, and a test
        that gives nothing, such as $boolean or < of it, fails a Choice's
        Condition (measured). cast_by_reader: the test of a conditional,
        which JSONata casts as $boolean does, so a value that is no list is
        written as it is."""
        if isinstance(node, ast.BoolOp):
            values = self.operands(node, Translator.logical)
            return accepted(junction(node, values, self.names, self.around))
        value = self.expr(node)
        if written_test(node, self.names):
            return value
        if cast_by_reader:
            return accepted(cast(node, value, self.around))
        return accepted(truth(node, value, self.around))

    def logical(self, node: ast.expr) -> Expr:
        """An operand of and, or and not, which JSONata casts with $boolean."""
        if isinstance(node, ast.BoolOp):
            return self.condition(node)
        return self.expr(node)

    def mapping(self, node: ast.Dict) -> Expr:
        """A dict literal."""
        entries: list[tuple[str | None, Expr]] = []
        for key, value in zip(node.keys, node.values, strict=True):
            if key is None:
                entries.append((None, accepted(unpacked_dict(value, self.expr(value)))))
            else:
                entries.append((accepted(object_key(key)), self.expr(value)))
        return mapping(entries)

    def numeric(self, node: ast.expr, operator: str) -> Expr:
        return accepted(numeric(node, self.expr(node), operator))

    def operand(self, node: ast.expr, kind: str, rule: str) -> Expr:
        """A value that must be of one kind when its type is known."""
        return accepted(of_kind(node, self.expr(node), kind, rule))

    def unary(self, node: ast.UnaryOp) -> Expr:
        if isinstance(node.op, ast.Not):
            value = self.logical(node.operand)
            return accepted(negation(node.operand, value, self.names, self.around))
        number = accepted(signed_number(node))
        return negate(self.numeric(node.operand, "-")) if number is None else number

    def arithmetic(self, node: ast.BinOp) -> Expr:
        if accepted(datetime_moment(node, self.names, self.defines_timedelta)):
            raise datetime_value(node)
        if isinstance(node.op, ast.Add):
            left, right = self.expr(node.left), self.expr(node.right)
            return accepted(addition(node, left, right))
        symbol = accepted(arithmetic_symbol(node))
        averaged = average_of(node)
        if averaged is not None:
            return call("average", [self.numbers(averaged, "sum")], of(NUMBER))
        left = self.numeric(node.left, symbol)
        right = self.numeric(node.right, symbol)
        return arithmetic(symbol, left, right, self.around)

    def operands(
        self, node: ast.BoolOp, translate: Callable[["Translator", ast.expr], Expr]
    ) -> list[Expr]:
        """The operands of and / or, each narrowed by the ones before it."""
        values = []
        here = self
        for operand in node.values:
            values.append(translate(here, operand))
            proven = proven_after(node.op, narrowing(operand, here.bindings))
            here = here.narrowed(proven)
        return values

    def compare(self, node: ast.Compare) -> Expr:
        operands = [node.left, *node.comparators]
        moments = [
            accepted(datetime_moment(operand, self.names, self.defines_timedelta))
            for operand in operands
        ]
        accepted(datetimes_compared(node, there(moments)))
        compared = [
            self.compared(operand) if moment is None else self.moment(operand, moment)
            for operand, moment in zip(operands, moments, strict=True)
        ]
        return accepted(chain(node.ops, compared, self.around))

    def compared(self, node: ast.expr) -> Compared:
        """An operand of a comparison."""
        value = self.expr(node)
        looked_up = defaultless(node)
        if looked_up is None:
            return Compared(node, value)
        mapping = self.operand(looked_up[0], OBJECT, DICT_METHODS["get"])
        return Compared(node, value, self.got(mapping, looked_up[1]))

    def moment(self, node: ast.expr, moment: Moment) -> Compared:
        """A datetime in a comparison, as the milliseconds since the epoch,
        which order the moments as Python orders them."""
        return Compared(node, self.datetime_millis(moment))

    def subscript(self, node: ast.Subscript) -> Expr:
        value = self.expr(node.value)
        if isinstance(node.slice, ast.Slice):
            return self.slice(node.value, value, node.slice)
        name = constant_text(node.slice)
        if name is not None:
            return accepted(written_key(node, value, name, self.token_readable))
        position = self.expr(node.slice)
        return accepted(item_at(node, value, position, self.around))

    def slice(self, node: ast.expr, value: Expr, key: ast.Slice) -> Expr:
        """xs[a:b] and s[a:b]."""
        kind = accepted(sliced_kind(node, value, key))
        if backwards(key):
            return reversed_value(value, kind)
        lower = self.bound(key.lower)
        upper = self.bound(key.upper)
        if kind == STRING:
            return characters_between(value, lower, upper)
        return items_between(value, lower, upper, self.around)

    def bound(self, node: ast.expr | None) -> Bound | None:
        """A slice bound, a number."""
        if node is None:
            return None
        written, back = bound_written(node)
        return bound_at(self.numeric(written, "a slice"), back)

    def call(self, node: ast.Call) -> Expr:
        target = called_name(node, self.names)
        kind = state_kind(target)
        if kind is not None:
            if self.task is not None and node is self.task.node:
                return self.task.value
            raise state_here(node, target, kind)
        accepted(not_json(node, target))
        match calls(node, target), node.func:
            case Calls.NAME, ast.Name() as function:
                return self.named_call(node, function)
            case Calls.JSONATA, _:
                return self.jsonata(node)
            case Calls.LOADS, _:
                text = accepted(loads_argument(node))
                read = self.operand(text, STRING, "json.loads() reads a string")
                return call("parse", [read], None)
            case Calls.DUMPS, _:
                written, indented = accepted(dumps_argument(node))
                return accepted(dumped(node, self.expr(written), indented))
            case Calls.MATH, _:
                accepted(math_call(node, target))
                numbers = [self.numeric(a, call_of(target)) for a in node.args]
                return call(MATH_FUNCTIONS[target], numbers, of(NUMBER))
            case Calls.UNQUOTE, _:
                text = accepted(unquoted_argument(node, target))
                value = self.operand(text, STRING, reads_string(target))
                return unquoted(value, target)
            case Calls.TIME, _:
                return accepted(time_now(node))
            case Calls.HEXDIGEST, ast.Attribute(value=made):
                algorithm, text = accepted(hashed(node, made, self.names))
                value = self.operand(text, STRING, "encode() is a string method")
                return call("hash", [value, literal(algorithm)], of(STRING))
            case Calls.DECODE, ast.Attribute(value=made):
                function, text, rule = accepted(coded(node, made, self.names))
                return call(function, [self.operand(text, STRING, rule)], of(STRING))
            case Calls.TIMESTAMP, ast.Attribute(value=made):
                return self.timestamp(node, made)
            case Calls.TOTAL_SECONDS, ast.Attribute(value=made):
                return self.total_seconds(node, made)
            case Calls.STRFTIME, ast.Attribute(value=made):
                return self.strftime(node, made)
            case Calls.STRING_METHOD, ast.Attribute(value=receiver, attr=name):
                return self.string_method(node, name, receiver)
            case Calls.DICT_METHOD, ast.Attribute(value=receiver, attr=name):
                return self.dict_method(node, name, receiver)
            case _:
                raise unsupported_method(node, target)

    def named_call(self, node: ast.Call, function: ast.Name) -> Expr:
        """A call of a name that no import gives."""
        self.check_import(function)
        name = function.id
        # A function of the module or the machine is called under its own name,
        # which hides a built-in of that name, as it does in Python.
        if self.is_function(name):
            return self.inlined(node, name)
        node = consumed(node, name)
        accepted(unsupported_builtin(node, name))
        match name:
            case "sorted":
                return self.ordered(node)
            case "max" | "min" if node.keywords:
                return self.extreme(node, name)
            case "str":
                spelled = self.stringified(node.args[0])
                return self.converted(node, name) if spelled is None else spelled
            case "isinstance":
                return accepted(is_instance(self.expr(node.args[0]), node.args[1]))
            case "sum" | "max" | "min" if only_argument(node) is not None:
                return call(name, [self.numbers(node.args[0], name)], of(NUMBER))
            case "abs" | "round" | "max" | "min":
                values = [self.numeric(a, call_of(name)) for a in node.args]
                return of_numbers(name, values)
            case "all" | "any":
                return self.quantified(node, name)
            case "range":
                return range_list(*self.range_arguments(node))
            case "reversed":
                listed = self.listed(node.args[0], name)
                return call("reverse", [listed], listed.type)
            case "list":
                return self.listed(node.args[0], name)
            case _:
                return self.converted(node, name)

    def converted(self, node: ast.Call, name: str) -> Expr:
        """A built-in function of the one value it is given."""
        value = self.expr(node.args[0])
        return accepted(converted(name, node.args[0], value, self.around))

    def stringified(self, node: ast.expr) -> Expr | None:
        """uuid.uuid4() or a datetime in str() or an f-string, as the text it
        holds: $uuid(), $now(), or $fromMillis of the moment."""
        if is_uuid(node, self.names):
            return call("uuid", [], of(STRING))
        return self.datetime_string(node)

    @property
    def defines_timedelta(self) -> bool:
        """Whether timedelta is a function defined here."""
        return self.is_function("timedelta")

    def datetime_string(
        self, node: ast.expr, picture: Expr | None = None
    ) -> Expr | None:
        """A datetime expression as the text it is written as, which is what
        str(), an f-string, wait(until=) and strftime() take, or None where
        the expression is not a datetime."""
        moment = accepted(datetime_moment(node, self.names, self.defines_timedelta))
        if moment is None:
            return None
        made, shift = moment
        target = target_of(made.func, self.names)
        return timestamp_text(target, shift, self.datetime_millis(moment), picture)

    def strftime(self, node: ast.Call, made: ast.expr) -> Expr:
        """dt.strftime(format) as the datetime written with the picture string
        that writes what the format writes."""
        picture = accepted(strftime_picture(node))
        written = self.datetime_string(made, literal(picture))
        return accepted(strftime_usage(node) if written is None else written)

    def millis_of(self, node: ast.expr) -> Expr | None:
        """An expression as the milliseconds since the epoch, or None where it is
        no datetime."""
        moment = accepted(datetime_moment(node, self.names, self.defines_timedelta))
        return None if moment is None else self.datetime_millis(moment)

    def datetime_millis(self, moment: Moment) -> Expr:
        """A datetime as the milliseconds since the epoch, moved by the
        timedeltas written around it."""
        made, shift = moment
        target = target_of(made.func, self.names)
        return self.shifted(epoch_millis(target, self.datetime_given(made)), shift)

    def datetime_given(self, made: ast.Call) -> Expr | None:
        """What the call that makes a datetime is given, if anything."""
        given = datetime_argument(made, self.names)
        return None if given is None else self.asked(*given)

    def shifted(self, moment: Expr, span: Span) -> Expr:
        """A moment moved by a span."""
        written, given = span
        units = [(self.numeric(node, "timedelta()"), millis) for node, millis in given]
        return moved(moment, units, written)

    def total_seconds(self, node: ast.Call, span: ast.expr) -> Expr:
        """A timedelta's .total_seconds(): the seconds a timedelta() call
        spans, a number where its units are written in the source, or the
        milliseconds between two datetimes divided."""
        accepted(no_arguments(node, total_seconds_usage(node)))
        named = accepted(timedelta_span(span, self.names, self.defines_timedelta))
        if named is not None:
            seconds = written_seconds(named)
            if seconds is not None:
                return seconds
            return seconds_of(self.shifted(literal(0), named))
        sides = sides_of(span)
        if sides is None:
            raise total_seconds_usage(node)
        # What is wrong inside one datetime is said before that the other is none.
        later, earlier = (self.millis_of(side) for side in sides)
        if later is None or earlier is None:
            raise total_seconds_usage(node)
        return seconds_between(later, earlier)

    def timestamp(self, node: ast.Call, made: ast.expr) -> Expr:
        """A datetime's .timestamp(), the seconds since the epoch: the
        milliseconds JSONata counts divided, or the seconds fromtimestamp was
        given."""
        accepted(no_arguments(node, timestamp_usage(node)))
        accepted(made_datetime(made, self.names))
        moment = accepted(datetime_moment(made, self.names, self.defines_timedelta))
        if moment is None:
            raise timestamp_usage(node)
        if is_seconds(made, self.names):
            return self.numeric(moment[0].args[0], "datetime.fromtimestamp()")
        return seconds_of(self.datetime_millis(moment))

    def range_arguments(self, node: ast.Call) -> tuple[Expr, Expr, int]:
        """The start, stop and step of range()."""
        accepted(range_shape(node))
        values = [self.numeric(argument, "range") for argument in node.args]
        return accepted(range_of(node, values))

    def ordered(self, node: ast.Call) -> Expr:
        """sorted(x), and sorted(x, key=lambda item: ...), which becomes the
        comparison $sort takes. reverse= turns either around."""
        key, descending = accepted(sort_options(node))
        listed = self.listed(node.args[0], "sorted")
        if key is None:
            return accepted(in_order(node.args[0], listed, descending))
        comparator = self.comparator(listed, key, "sorted", descending)
        return call("sort", [listed, comparator], listed.type)

    def extreme(self, node: ast.Call, name: str) -> Expr:
        """max(xs, key=lambda item: ...), max(a, b, key=...) and min(...).
        $max and $min take numbers only and no comparison of their own, so the
        items are ordered by the key, from the end asked for, and the first
        taken, which is the first of those with the same key, as in Python."""
        key = accepted(extreme_key(node, name))
        items = only_argument(node)
        if items is not None:
            listed = self.listed(items, name)
        else:
            listed = array([self.expr(argument) for argument in node.args])
        comparator = self.comparator(listed, key, name, descending=largest_first(name))
        ordered = call("sort", [listed, comparator], listed.type)
        return index(ordered, literal(0))

    def comparator(
        self, source: Expr, key: ast.expr, name: str, descending: bool
    ) -> Expr:
        """The function $sort takes, from a key=lambda."""
        variable, body = accepted(key_function(key, name))
        spelled = spelling(variable, self.spellings)
        read = self.binding({variable: item_read(spelled, source)}).expr(body)
        first, second = compared_items(source, body, read, self.around)
        keys = (
            self.key_of(first, variable, source, body),
            self.key_of(second, variable, source, body),
        )
        return accepted(comparator((first, second), keys, body, name, descending))

    def key_of(self, item: str, variable: str, source: Expr, body: ast.expr) -> Expr:
        """The key of one item that $sort compares."""
        inside = self.binding({variable: item_read(item, source)})
        around = including(self.around, [item])
        return replace(inside, inner=around.inner).expr(body)

    def jsonata(self, node: ast.Call) -> Expr:
        """jsonata(expression, name=value). A name assigned a string outside
        the machine holds the expression, so one written once can be used in
        several places."""
        written = only_argument(node)
        given = None if written is None else self.holds(written)
        text = accepted(jsonata_text(node, given))
        values: list[tuple[str, Expr]] = []
        for keyword in node.keywords:
            name = accepted(jsonata_name(keyword))
            value = self.expr(keyword.value)
            bound = [name for name, _ in values]
            accepted(bound_before(keyword, value, bound, self.spellings))
            values.append((name, value))
        bound = [name for name, _ in values]
        reads = read_by_hand(text, bound, self.bindings.keys(), self.around)
        return jsonata_value(text, values, reads)

    def numbers(self, node: ast.expr, name: str) -> Expr:
        """The list sum(), max() or min() takes."""
        return accepted(numbers(node, self.expr(node), name))

    def inlined(self, node: ast.Call, name: str) -> Expr:
        """A function whose body only returns a value, called inside an
        expression: that value, written where it is called, with each parameter
        reading the value written for it. One that changes on evaluation is
        bound first in a block, so the body reads the one value Python passes
        it."""
        if name in self.inlining:
            raise inlined_again(node, name)
        returned, written = self.returned(node, self.bindings)
        passed = {parameter: self.expr(value) for parameter, value in written.items()}
        value = self.calling(name, passed).expr(returned)
        # The variables of the block hide nothing the body reads.
        bindings, bound = once(self.around, [*passed.values()], [value])
        if not bindings:
            return value
        read = dict(zip(passed, bound, strict=True))
        inside = self.beside(bindings).calling(name, read)
        return block(bindings, inside.expr(returned))

    def calling(self, name: str, passed: dict[str, Expr]) -> "Translator":
        """The one for what a function returns, which reads its parameters and
        the variables of the machine, not those bound around the call."""
        function = replace(
            self,
            bindings=machine_bindings(self.bindings, self.hidden),
            hidden={},
            inlining=(*self.inlining, name),
        )
        return function.binding(passed)

    def string_method(self, node: ast.Call, name: str, receiver: ast.expr) -> Expr:
        """A method of str. Of the JSON types only strings have these methods,
        so a receiver of unknown type needs no annotation."""
        text = self.operand(receiver, STRING, string_rule(name))
        asked = accepted(string_arguments(node, name))
        arguments = [
            self.asked(argument, kind, rule)
            for argument, (kind, rule) in zip(node.args, asked, strict=True)
        ]
        return accepted(string_method(node, name, text, arguments, self.around))

    def asked(self, node: ast.expr, kind: str | None, rule: str) -> Expr:
        """An argument of a method, of the type it is asked to be."""
        match kind:
            case None:
                return self.expr(node)
            case "number":
                return self.numeric(node, rule)
            case _:
                return self.operand(node, kind, rule)

    def dict_method(self, node: ast.Call, name: str, receiver: ast.expr) -> Expr:
        """d.keys(), d.values() and d.get(). Of the JSON types only dicts have
        these methods, so a receiver of unknown type needs no annotation."""
        mapping = self.operand(receiver, OBJECT, dict_rule(name))
        accepted(dict_arguments(node, name))
        match name:
            case "keys":
                return keys_of(mapping)
            case "values":
                return values_of(mapping)
            case _:
                value = self.got(mapping, node.args[0])
                default = self.expr(default_of(node))
                return or_default(value, default, self.around)

    def got(self, mapping: Expr, key: ast.expr) -> Expr:
        """The value d.get() reads, undefined where the key is missing."""
        name = constant_text(key)
        if name is not None:
            return accepted(key_read(mapping, key, name, self.token_readable))
        return looked_up(mapping, self.operand(key, STRING, "keys are strings"))

    def listed(self, node: ast.expr, name: str) -> Expr:
        """list(x), and the lists that set(), zip() and itertools.batched()
        make."""
        match makes_list(node, self.names), node:
            case "set", ast.Call(args=[item, *_]):
                items = self.listed(item, "set")
                return call("distinct", [items], items.type)
            case "zip", ast.Call(args=lists):
                values = [self.operand(a, ARRAY, "zip() takes lists") for a in lists]
                return call("zip", values, of(ARRAY, items=of(ARRAY)))
            case "batched", ast.Call(args=[item, count, *_]):
                items = self.operand(item, ARRAY, "itertools.batched() takes a list")
                size = self.numeric(count, "the size of itertools.batched()")
                return accepted(batched(count, items, size))
            case _:
                return accepted(listed(node, self.expr(node), name))

    def check_import(self, node: ast.Name) -> None:
        """A name sfnx exports, used without importing it and not defined here."""
        accepted(unimported_export(node, self.names, self.is_function(node.id)))

    def state_call(self, node: ast.Call) -> StateCall:
        """The state a call makes, whose arguments make none of their own."""
        target = target_of(node.func, self.names)
        match maker(target):
            case Makes.TASK:
                return self.task_call(node)
            case Makes.ACTIVITY:
                return self.activity_call(node)
            case Makes.OPERATION:
                return self.operation_call(node, target)
            case Makes.FUNCTIONS:
                function = composing(target)
                state, result = self.compose(self, node, function)
                return composed_state(node, function, state, result)

    def task_call(self, node: ast.Call) -> StateCall:
        """task(resource, arguments, timeout=, heartbeat=, role=)."""
        accepted(task_shape(node))
        resource, called = self.resource(node.args[0])
        written = second_argument(node)
        return self.task_state(node, resource, called, written, node.keywords)

    def activity_call(self, node: ast.Call) -> StateCall:
        """activity(resource, input, timeout=, heartbeat=, retry=): a Task that
        waits for a worker of the activity to send back its result."""
        accepted(activity_shape(node))
        resource, named = self.resource(node.args[0])
        called = accepted(activity_called(node, named))
        written = second_argument(node)
        return self.task_state(node, resource, called, written, node.keywords)

    def operation_call(self, node: ast.Call, target: str) -> StateCall:
        """aws.sdk.<service>.<operation>(...) and aws.optimized.<service>.
        <operation>(...): a Task calling the operation, whose keyword arguments
        in PascalCase are its Arguments."""
        operation = accepted(operation_named(node, target))
        suffix, pattern = accepted(integration_pattern(node))
        try:
            resource = ended_with(operation_resource(*operation), suffix)
        except ResourceError as exc:
            raise CompileError(str(exc), node.func) from None
        # The operation's own ARN is valid, so only the pattern can fail.
        called = integrated(resource, node.func if pattern is None else pattern)
        written = accepted(operation_arguments(node))
        return self.task_state(node, resource, called, written, operation_options(node))

    def resource(self, node: ast.expr) -> tuple[str, Integration]:
        """The resource ARN of a task() or an activity(), written literally or
        as a name assigned outside the machine."""
        written = self.holds(node)
        resource = accepted(resource_text(written))
        return resource, integrated(resource, written)

    def task_state(
        self,
        node: ast.Call,
        resource: str,
        called: Integration,
        written: ast.expr | None,
        keywords: Sequence[ast.keyword],
    ) -> StateCall:
        """The Task of a call, given the arguments and the options written for
        it."""
        inside = replace(self, token_readable=called.pattern in TOKENED)
        arguments = None if written is None else inside.expr(written)
        accepted(missing_arguments(node, called, written))
        accepted(missing_token(node, called, arguments))
        options: dict[str, Expr] = {}
        for keyword in options_given(keywords):
            name = accepted(option_name(keyword, called))
            options[name] = self.expr(keyword.value)
        accepted(options_problem(node, options))
        return task_state(node, resource, called, arguments, options)


def integrated(resource: str, node: ast.expr) -> Integration:
    """The integration a resource ARN, written at node, names."""
    try:
        return integration(resource)
    except ResourceError as exc:
        raise CompileError(str(exc), node) from exc


@dataclass(frozen=True)
class StatePlace:
    """A call that makes a state, in the expression of a statement:
    the Translator for that part of it, and how often the part runs."""

    translator: Translator
    node: ast.Call
    runs: Runs

    def check(self, alone: bool) -> None:
        """Refuse a call that no state can be made of. alone: as misplaced
        says."""
        target = target_of(self.node.func, self.translator.names)
        accepted(misplaced(self.node, target, self.runs, alone))
