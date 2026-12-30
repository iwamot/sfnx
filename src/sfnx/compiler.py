"""Compile @state_machine functions to Amazon States Language."""

import ast
import functools
import itertools
from collections.abc import Callable, Collection, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from sfnx.diagnostics import accepted
from sfnx.diagnostics_logic import CompileError
from sfnx.errors import caught_names, raised_name, retry_field
from sfnx.expressions_logic import Expr, literal, spelling
from sfnx.functions_logic import (
    annotate,
    called_directly,
    called_function,
    calls_state,
    changed_names,
    is_range,
    local_names,
    makes_states,
    passed_function,
    replaced_names,
)
from sfnx.graph import Graph
from sfnx.graph_logic import prefix_of
from sfnx.inlining_logic import (
    Expansion,
    Passed,
    expansion_of,
    given_back,
    inlined,
    loops_around,
    names_inside,
    names_running,
    nothing_at,
    renaming_of,
    returning_nothing,
    value_returned,
    written_arguments,
)
from sfnx.jsontypes_logic import ERROR_OUTPUT, NUMBER, OBJECT, Type, of
from sfnx.locations_logic import Locations, Origin, locations
from sfnx.loops_logic import (
    Counting,
    Flow,
    Loop,
    PairLoop,
    after_branches,
    choice_of,
    counter_problem,
    else_problem,
    ended,
    endless,
    first_added,
    functions_before,
    headers,
    items_rule,
    iterated_kind,
    kept_apart,
    leaving,
    leaving_problem,
    listed,
    loop_from,
    loop_target,
    named_after,
    names_branched,
    narrowed_flow,
    nearer,
    needed_types,
    on_some_paths,
    open_ways,
    over_enumerate,
    over_items,
    over_list,
    over_range,
    over_zip,
    pair_loop,
    past_loop,
    relaxed,
    rule_testing,
    settled,
    starting,
    tried_with,
    widening,
    with_proven,
    without_names,
)
from sfnx.machines_logic import (
    input_read,
    machine_problem,
    machines,
    rename_states,
    syntax_problem,
    unnamed_line,
    whole_definition,
    with_docstring,
)
from sfnx.maps_logic import (
    DISTRIBUTED_OPTIONS,
    INLINE_OPTIONS,
    batch_problem,
    branch_function_problem,
    branches_problem,
    child_reads,
    count_problem,
    counts_written,
    distributed_function_problem,
    distributed_inputs,
    distributed_source,
    distributed_state,
    entries_problem,
    entries_written,
    execution_type_of,
    inline_function_problem,
    inline_problem,
    inline_reads,
    inline_state,
    inline_types,
    item_type_of,
    label,
    label_taken,
    map_result,
    mark_of,
    options_of,
    parallel_of,
    parallel_result,
    parameters_of,
    placed,
    reads_at_start,
    writer_problem,
    written_items,
)
from sfnx.module_logic import Module, module
from sfnx.names_logic import (
    Outline,
    change_problem,
    claim_problem,
    constants_read,
    definition_problem,
    fresh_name,
    loop_variable_problem,
    names_in_any,
    outline,
    variable_problem,
    with_own_names,
)
from sfnx.passes import optimize, permitted
from sfnx.pending_logic import (
    Pending,
    Result,
    ending,
    parameters_pending,
    pending_pass,
    succeeding,
)
from sfnx.placing_logic import (
    also_assigning,
    base_of,
    called_state,
    choosing,
    described,
    ended_with,
    ends_with,
    fails_in_place,
    fields_assigning,
    folded_in,
    in_result,
    line_named,
    location_of,
    named_by,
    origins_from,
    placed_state,
    reads_steadily,
    starts_its_pass,
    still_after,
    takes_pending,
    taking_all,
)
from sfnx.raises_logic import (
    Handler,
    Raised,
    all_handlers,
    catcher_of,
    catcher_to,
    error_and_message,
    error_held,
    error_output,
    everything_before,
    failing,
    failing_again,
    flows_counted,
    handlers_reached,
    is_known_text,
    nothing_reported,
    raised_again,
    raised_from,
    reraises,
    types_caught,
    without_finally,
)
from sfnx.reading_logic import (
    all_held,
    all_replaced_by,
    any_changes,
    assigned_expressions,
    bound_inside,
    bound_reads,
    by_name,
    changing_marks,
    held_on_every_path,
    items_at,
    keeps_its_value,
    known_boolean,
    known_type,
    makes_state_in,
    markers,
    overlaid,
    past_reading,
    read_around,
    reads_among,
    reads_any,
    reads_once,
    replaced_by,
    starts_over,
    still,
    to_read,
    touches,
    typed_as,
    typed_from,
    variable_of,
    with_error,
    with_long_bound,
    without,
)
from sfnx.source_service import read_source
from sfnx.statements_logic import (
    Change,
    appended_copy,
    as_assignment,
    assigned_as,
    augmented,
    called_as,
    called_by_name,
    changed_copy,
    comments_inside,
    ids,
    if_chain,
    is_text,
    names_unpacked,
    naming_problem,
    not_compiled,
    only_target,
    several_assigned,
    unnamed,
    unreached,
    values_unpacked,
    variable_declared,
)
from sfnx.states_logic import (
    State,
    emitted_definition,
    joined_remarks,
    parts_with_fields,
)
from sfnx.tasks_logic import StateCall
from sfnx.translate import Translator
from sfnx.translate_logic import narrowing
from sfnx.waits_logic import seconds_problem, timestamp_problem, wait_for, waiting

# A parameter of an inline map's function, read where it may be read from
# $states.input, until the processor shows whether each read is. Each map
# marks its own, as a map inside it reads its parameters too.
MARKS = itertools.count()

# What a loop attempt gives: the loop, and the types its head needs.
type Attempt = tuple[Loop, dict[str, Type | None]]


def rewrite(held: State, fields: State) -> None:
    """Give a state that waits for its transition other fields, where it is: what
    holds it links it later."""
    held.clear()
    held.update(fields)


@dataclass
class Checkpoint:
    """Everything a loop attempt can change, to try it again with wider types."""

    states: set[str]
    # Each part of each state, with its fields at the checkpoint: an attempt
    # links the parts that wait for the next state, and gives them assignments.
    parts: list[tuple[State, State]]
    start: str | None
    flow: Flow
    pending: Pending
    # What a `# state:` comment names the statement being compiled.
    naming: tuple[str, ast.stmt] | None
    remark: str | None
    opening: bool
    # The state a return can end with.
    result: Result | None
    hidden: set[str]
    names: set[str]
    labels: set[str]
    returns: int
    catches: list[int]


class Scope:
    """Compile the body of one function into a graph."""

    def __init__(
        self,
        graph: Graph,
        bindings: dict[str, Expr],
        module: Module,
        parameters: set[str],
        taken: set[str],
        hidden: set[str],
        assigned: set[str],
        outer: set[str],
    ):
        self.graph = graph
        self.bindings = bindings
        self.module = module
        self.parameters = parameters
        # The names local to the function this scope compiles, as Python
        # makes them, and those of them that are its parameters.
        self.own_locals: Collection[str] = set()
        self.own_parameters: Collection[str] = set()
        self.partial: set[str] = set()
        self.translator = Translator(
            bindings,
            module.names,
            module.spellings,
            constants_read(module.constants, assigned, parameters),
            self.partial,
            self.compose,
            module.typed,
            lambda name: name in self.defined,
            self.returned_expression,
        )
        # Functions defined in the body, for parallel() to run.
        self.functions: dict[str, ast.FunctionDef] = {}
        # What this scope assigns, and what enclosing scopes do: Step Functions
        # lets no Parallel branch or Map assign a variable its outside assigns.
        self.assigned = assigned
        self.outer = outer
        # The types of what the scope returns, for the result of a parallel().
        self.returns: list[Type | None] = []
        # The type an annotation declared for a variable holds for its later
        # assignments too, unless their values have a type of their own.
        self.declared: dict[str, Type] = {}
        # A declaration without a value, name: type, is the type of each later
        # assignment of the name, as if written on it.
        self.announced: dict[str, Type] = {}
        # Independent assignments wait here to share one Pass.
        self.pending = Pending()
        # The comment of the statement being compiled, for the first state it
        # adds.
        self.remark: str | None = None
        # The name a `# state:` comment gives the statement being compiled,
        # until the state it makes takes it.
        self.naming: tuple[str, ast.stmt] | None = None
        # The body of a while True leads back to the first state it adds, so
        # until it adds one, what it assigns cannot go in a state before it.
        self.opening = False
        # The Task, Parallel or Map just added, until another state or a flush
        # follows it; while it lasts, control is right after it.
        self.result: Result | None = None
        self.loops: list[Loop] = []
        # The function this scope compiles and those around it that parallel()
        # or a map runs.
        self.running: list[ast.FunctionDef] = []
        # The functions called directly whose bodies are being compiled here,
        # innermost last.
        self.expansions: list[Expansion] = []
        # Names the bodies of functions called directly assigned here, which a
        # later call may use again.
        self.expanded: set[str] = set()
        # The variables the branches and Map processors here assign, those
        # inside them too.
        self.branched: set[str] = set()
        # The comparisons of a variable with a value written in the source,
        # the tests a Choice decided by known values can drop, by variable.
        self.flags: Mapping[str, list[ast.Compare]] = {}
        # Names in the source, and the variables loops and handlers added for
        # themselves, shared by every scope of the machine.
        self.taken = taken
        self.hidden = hidden
        # Map Run labels, unique across the machine.
        self.labels: set[str] = set()
        # The except clauses of the try statements around the current point,
        # outermost first, and the clauses being compiled, for a bare raise.
        self.tries: list[list[Handler]] = []
        # The try bodies each state is in, innermost last, for what a Task's
        # Catch may take of the state after it.
        self.enclosing: dict[str, tuple[list[Handler], ...]] = {}
        # States added that can report errors to except, counted.
        self.catchable = 0
        self.handling: list[Handler] = []
        # The statement being compiled, and, with --source-locations, the
        # source each state's Comment points into.
        self.current: ast.stmt | None = None
        self.locations: Locations | None = None
        # Whether the passes rewrite the states it builds, as they do but for
        # the tests that compare a definition before and after them.
        self.optimizing = True
        # Whether a read the passes made see another assignment fails the
        # compile, for the tests.
        self.checking = False

    def outlined(self, names: Outline) -> None:
        """Take what the source says of the names of the function."""
        self.flags = names.flags
        self.own_locals = names.locals
        self.own_parameters = names.parameters

    @property
    def spellings(self) -> Mapping[str, str]:
        return self.module.spellings

    @property
    def defined(self) -> Mapping[str, ast.FunctionDef]:
        """The functions defined here and in the module, by name."""
        return {**self.module.functions, **self.functions}

    def variable(self, name: str, type: Type | None, boolean: bool = False) -> Expr:
        """A variable as read, as variable_of says."""
        return variable_of(name, self.spellings, type, boolean)

    # States

    def add(
        self,
        base: str,
        state: State,
        node: ast.AST,
        origins: Sequence[Origin] | None = None,
    ) -> str:
        """A state of the statement being compiled, unless origins says where
        else in the source it comes from: one that takes the comment of the
        statement, and the name a `# state:` comment gives."""
        remark, self.remark = self.remark, None
        named = self.take_name()
        whole = placed_state(state, remark, None)
        written = origins_from(origins, self.current)
        return self.insert(base, whole, node, written, named)

    def named_here(self, node: ast.stmt) -> bool:
        """Whether a `# state:` comment names the state node makes, which it
        then makes even where it would leave its work to another state."""
        return named_by(self.naming, node) is not None

    def take_name(self) -> str | None:
        """The name of the first state the named statement adds."""
        name = named_by(self.naming, self.current)
        if name is not None:
            self.naming = None
        return name

    def here(self) -> Origin:
        assert self.current is not None
        return Origin(self.current)

    def insert(
        self,
        base: str,
        state: State,
        node: ast.AST | None,
        origins: Sequence[Origin],
        named: str | None = None,
    ) -> str:
        """Add a state where control is, named after base, or named, the name a
        `# state:` comment gives, and give the name it has."""
        self.result = None
        self.opening = False
        whole = placed_state(state, location_of(self.locations, origins), named)
        try:
            added = self.graph.add(base_of(base, named), whole, line_named(node, named))
        except ValueError as exc:
            raise CompileError(str(exc), node) from exc
        self.enclosing[added] = tuple(self.tries)
        return added

    def add_call(self, base: str, call: StateCall, fields: State, node: ast.AST) -> str:
        """A Task, a Parallel or a Map, with a Catch for every except clause
        around it, innermost first."""
        self.catchable += 1
        retry = None
        if call.retry is not None:
            retry = retry_field(call.retry, self.module, self.translator.written_names)
        catchers = [self.catching(h) for h in handlers_reached(self.tries)]
        return self.add(base, called_state(call.state, retry, catchers, fields), node)

    def catching(self, handler: Handler) -> State:
        """A catcher that leads to an except clause, with the flow that comes to
        the clause there. The state's own Assign does not happen when it
        fails."""
        catcher = catcher_to(handler, self.spellings)
        handler.flows.append(replace(self.save(), tails=[(catcher, "Next")]))
        return catcher

    def following(self) -> Result | None:
        """The Task, Parallel or Map just added, as still_after says."""
        return still_after(self.result, self.graph.tails)

    # Assignments that wait for a state

    def flush(self) -> None:
        """Put the pending assignments in a state: the Task, Parallel or Map
        just added, the last state on every path to here, or a Pass."""
        holding = self.holding_pending()
        self.result = None
        pending, self.pending = self.pending, Pending()
        if not pending:
            return
        if pending.named is not None:
            # A named assignment keeps a Pass of its own.
            self.insert_pending(pending, pending.named[0])
        elif holding is not None:
            self.result = self.fold(holding, pending)
        elif not self.spread(pending):
            self.insert_pending(pending, None)

    def insert_pending(self, pending: Pending, named: str | None) -> None:
        """The Pass the pending assignments share."""
        state = pending_pass(pending, self.spellings)
        self.insert(pending.base, state, pending.node, pending.origins, named)

    def fold(self, result: Result, pending: Pending) -> Result:
        """Assignments right after a Task, a Parallel or a Map in its Assign,
        where control still is right after it."""
        fields, found = folded_in(result, pending, self.spellings, self.locations)
        rewrite(result.state, fields)
        return found

    def spread(self, pending: Pending) -> bool:
        """Assignments where paths join, each in the Assign of the last state
        or Choice rule on every path, instead of a Pass after them, as a
        hand-writer copies an assignment into each branch. Only where each can
        take them, as taking_all says."""
        if not choosing(self.graph.tails, self.opening):
            return False
        values = pending.there
        holders = permitted(taking_all(self.graph.tails, values, self.spellings))
        if holders is None:
            return False
        for holder in holders:
            whole = also_assigning(holder, values, self.spellings)
            rewrite(
                holder,
                described(whole, pending.origins, pending.remarks, self.locations),
            )
        return True

    def holding_pending(self) -> Result | None:
        """The Task, the Parallel or the Map just added, where it takes the
        pending assignments in its Assign when they are flushed."""
        result = self.following()
        if result is None:
            return None
        if not permitted(takes_pending(result, self.pending, self.opening)):
            return None
        return result

    def defer(
        self,
        name: str,
        value: Expr,
        node: ast.AST,
        origin: Origin,
        folded: Expr | None = None,
        caught: Expr | None = None,
    ) -> None:
        """A value for the Pass the pending assignments share, and where in the
        source it comes from. An assignment that reads what the Task, the
        Parallel or the Map just added assigns gives how it reads in the
        state's own Assign as folded, and one right after an except clause how
        it reads in the catchers as caught. What an earlier assignment of the
        name put there goes, as the new value replaces it: a, b = b, a would
        read a's new value in place of the one the state assigned."""
        if starts_its_pass(self.naming, self.current):
            self.flush()
            self.pending = Pending(named=self.naming)
            self.naming = None
        folded = in_result(value, folded, self.following(), self.pending)
        self.pending = self.pending.adding(
            name, value, node, origin, self.current, folded, caught
        )

    def hold_remark(self) -> None:
        """The comment of an assignment waits for the Pass it will share."""
        self.pending = self.pending.remarked(self.remark)
        self.remark = None

    def take_pending(self, origins: Sequence[Origin]) -> list[Origin]:
        """Clear the pending assignments for a state that ends the path in
        their place, which carries their comments and where they come from,
        before origins, its own."""
        pending, self.pending = self.pending, Pending()
        self.remark = pending.comment_before(self.remark)
        return pending.origins_before(origins)

    def materialize(
        self, statements: Sequence[ast.stmt], node: ast.stmt, role: str
    ) -> None:
        """Assign to variables the names bound to expressions, such as a map's
        item or a list loop's variable, that the statements assign again. A path
        that does not assign them would read the expression after the others
        join it, or after a loop leads back, instead of the value.

        They share a Pass with what is pending, a map's parameters, without
        reading it: an expression here reads variables of the enclosing scope,
        and the names this scope assigns are not among them."""
        origin = Origin(node, role, header=True)
        for name, bound in assigned_expressions(
            statements, self.bindings, self.parameters, self.spellings
        ).items():
            self.defer(name, bound, node, origin)
            self.bindings[name] = self.variable(name, bound.type)

    # Statements

    def block(self, statements: Sequence[ast.stmt]) -> None:
        for statement in statements:
            if not self.graph.reachable:
                raise unreached(statement)
            self.statement(statement)

    def statement(self, node: ast.stmt) -> None:
        """A statement, whose comment goes to the first state it adds; a
        compound statement that adds none first leaves it to its body."""
        own = self.module.comments.get(node.lineno)
        self.remark = joined_remarks([self.remark, own])
        name = self.name_given(node)
        if is_text(node):
            # A docstring or a string used as a comment adds no state, so the
            # comment waits for the statement after it, such as the first of
            # the body of a function called directly.
            return
        if name is not None:
            self.naming = (name, node)
        with self.compiling(node):
            self.compile_statement(node)
            if self.named_here(node):
                raise unnamed(node)

    def name_given(self, node: ast.stmt) -> str | None:
        """The name a `# state:` comment gives the state a statement makes."""
        name = self.module.state_names.get(node.lineno)
        if name is None:
            return None
        # A function called directly compiles the same statement again;
        # another statement on the line would take the name too.
        first = self.module.named.setdefault(node.lineno, node.col_offset)
        accepted(naming_problem(node, first, self.module.names))
        return name

    @contextmanager
    def compiling(self, node: ast.stmt) -> Generator[None]:
        """While a statement is compiled, it is the one states come from."""
        enclosing, self.current = self.current, node
        try:
            yield
        finally:
            self.remark = None
            self.current = enclosing

    def compile_statement(self, node: ast.stmt) -> None:
        called = called_directly(node, self.function_names())
        if called is not None:
            self.expand(node, called)
        else:
            self.one_statement(node)

    @functools.singledispatchmethod
    def one_statement(self, node: ast.stmt) -> None:
        """A statement that is no call of a function here, by its kind."""
        raise not_compiled(node, self.parameters)

    @one_statement.register
    def nothing(self, node: ast.Pass) -> None:
        """pass adds no state."""

    @one_statement.register
    def give(self, node: ast.Return) -> None:
        if self.expansions:
            self.give_back(node)
        elif node.value is None:
            self.end_without_value(node, [self.here()])
        elif self.named_here(node) or not self.end_before(
            node.value, node, [self.here()]
        ):
            self.finish(*self.translator.statement_value(node.value), node)

    @one_statement.register
    def assign_one(self, node: ast.Assign) -> None:
        self.assign(accepted(only_target(node)), node.value, None)

    @one_statement.register
    def assign_annotated(self, node: ast.AnnAssign) -> None:
        if node.value is None:
            self.declare(node)
        else:
            self.assign(node.target, node.value, node.annotation)

    @one_statement.register
    def decide_or_assign(self, node: ast.If) -> None:
        conditional = None if self.named_here(node) else self.as_conditional(node)
        if conditional is None:
            self.branch(node)
        else:
            self.assign(*conditional, None)

    @one_statement.register
    def evaluate(self, node: ast.Expr) -> None:
        """A call on a line of its own: one that makes a state or changes a
        list."""
        waited = called_as(node.value, "sfnx.wait", self.module.names)
        if waited is not None:
            self.wait(waited)
            return
        if calls_state(node.value, self.module.names):
            _, call = self.translator.statement_value(node.value)
            assert call is not None
            self.take_result(call.name, call, {}, node)
            return
        change = appended_copy(node, self.parameters)
        if change is not None:
            self.change(change, node)
            return
        called = called_by_name(node.value)
        if called is not None:
            self.translator.check_import(called)
        raise not_compiled(node, self.parameters)

    @one_statement.register
    def augment(self, node: ast.AugAssign) -> None:
        self.assign(*accepted(augmented(node)), None)

    def as_conditional(self, node: ast.If) -> tuple[ast.Name, ast.expr] | None:
        """An if as the assignment as_assignment gives, with the comments of
        its branches."""
        found = as_assignment(
            node,
            held_on_every_path(self.bindings, self.partial),
            self.flags,
            self.module.names,
            self.function_names(),
        )
        if found is not None:
            inside = comments_inside(node, self.module.comments)
            self.remark = joined_remarks([self.remark, *inside])
        return found

    def function_names(self) -> set[str]:
        """The names of the functions defined here or in the module, on every
        path or on some."""
        return names_in_any(self.functions, self.module.functions, self.partial)

    @one_statement.register
    def define(self, node: ast.FunctionDef) -> None:
        before = functions_before(self.loops)
        accepted(definition_problem(node, self.bindings, before))
        self.functions[node.name] = node

    def wait(self, node: ast.Call) -> None:
        self.flush()
        field_name, written = accepted(waiting(node))
        if field_name == "Seconds":
            value = self.seconds(written)
        else:
            value = self.timestamp(written)
        self.add("wait", wait_for(field_name, value), node)

    def seconds(self, node: ast.expr) -> Expr:
        """The seconds of a Wait."""
        value = self.translator.expr(node)
        accepted(seconds_problem(value, node))
        return value

    def timestamp(self, node: ast.expr) -> Expr:
        """The moment a Wait ends at. A datetime is written as the timestamp text
        Timestamp takes."""
        value = self.translator.datetime_string(node)
        if value is None:
            value = self.translator.expr(node)
        accepted(timestamp_problem(value, node))
        return value

    # Functions called directly

    def expand(self, node: ast.stmt, call: ast.Call) -> None:
        """A function called directly: its body compiled here, where each
        parameter reads the argument written for it and each name the body
        assigns is renamed if this scope uses it. Each return gives the
        statement the value the call would, and the paths join after it."""
        function = self.callee(call, self.bindings)
        written = self.written_arguments(function, call)
        body = inlined(function, written, self.renaming(function))
        self.assigned |= body.assigned
        self.expanded |= body.assigned
        frame = expansion_of(function, node, call, len(self.loops), body)
        with self.passing(body.names):
            for passed in body.passed:
                self.pass_argument(passed)
            # The arguments are the caller's: one may call the function too.
            with self.inside(frame):
                self.block(body.body)
                if self.graph.reachable:
                    self.give_back(returning_nothing(node))
        self.join(frame.returns)
        if frame.joins:
            self.result = None
        self.forget(body.names)

    @contextmanager
    def passing(self, names: Collection[str]) -> Generator[None]:
        """While a function called directly is compiled, its parameters, among
        names, read the arguments written for them."""
        try:
            yield
        finally:
            for name in names:
                self.translator.arguments.pop(name, None)

    @contextmanager
    def inside(self, frame: Expansion) -> Generator[None]:
        """While the body of a function called directly is compiled."""
        self.expansions.append(frame)
        try:
            yield
        finally:
            self.expansions.pop()

    @contextmanager
    def outside(self) -> Generator[Expansion]:
        """While what a function called directly gives back is compiled where it
        is called."""
        frame = self.expansions.pop()
        try:
            yield frame
        finally:
            self.expansions.append(frame)

    def forget(self, names: Collection[str]) -> None:
        """The variables of a function called directly end with its body."""
        for name in names:
            self.bindings.pop(name, None)
            self.declared.pop(name, None)
            self.partial.discard(name)

    def returned_expression(
        self, call: ast.Call, bindings: Mapping[str, Expr]
    ) -> tuple[ast.expr, dict[str, ast.expr]]:
        """For a call inside an expression, the value a function whose body is
        one return of a value returns, and the argument written for each
        parameter. bindings are the variables bound where the call is
        written, those of comprehensions and calls around it included."""
        function = self.callee(call, bindings)
        value = accepted(value_returned(function, call))
        return value, self.written_arguments(function, call)

    def callee(self, call: ast.Call, bindings: Mapping[str, Expr]) -> ast.FunctionDef:
        """The function a direct call runs, where the variables of bindings
        are bound, as called_function finds it."""
        return accepted(
            called_function(
                call,
                self.functions,
                self.module.functions,
                self.partial,
                names_running(self.expansions),
                names_in_any(bindings, self.assigned),
            )
        )

    def written_arguments(
        self, function: ast.FunctionDef, call: ast.Call
    ) -> dict[str, ast.expr]:
        """The argument written for each parameter, as written_arguments of
        inlining_logic finds it."""
        names = self.module.names
        return accepted(written_arguments(function, call, names, self.defined))

    def renaming(self, function: ast.FunctionDef) -> dict[str, str]:
        """A name for each name local to a function called directly: its own,
        unless this scope or a call around this one uses it, or the definition
        gives it to another name."""
        return renaming_of(
            accepted(local_names(function)),
            self.assigned,
            self.expanded,
            self.expansions,
            [
                self.bindings,
                self.outer,
                self.hidden,
                self.spellings.values(),
                names_branched(self.loops),
            ],
        )

    def pass_argument(self, passed: Passed) -> None:
        """A parameter reads the argument written for it. A value is read where
        the body reads it, as the same expression, except one that changes on
        evaluation, which a variable keeps from the call. What is not a value,
        such as a Retry, is read only where the body takes what is written; an
        argument the body never reads has to be a value, as Python evaluates it
        at the call."""
        name = passed.name
        self.translator.arguments[name] = passed.written
        try:
            value = self.translator.expr(passed.written)
        except CompileError:
            if passed.read:
                return
            raise
        declared = accepted(annotate(passed.parameter.annotation, self.module))
        if value.volatile:
            self.defer(name, value, passed.written, self.here())
            value = self.variable(name, value.type)
        self.bindings[name] = typed_as(value, declared)

    def give_back(self, node: ast.Return) -> None:
        """A return in a function called directly: the statement that called
        it, with the value in place of the call, then on to after the call."""
        with self.outside() as frame:
            statement = given_back(frame, node, self.module.names, self.defined)
            if statement is not None:
                self.compile_statement(statement)
        if not self.graph.reachable:
            return
        if frame.goes_on:
            # A return right after a Task leaves it the call's last state,
            # unless another return joins it.
            if self.pending:
                self.flush()
            frame.returns.append(self.leave_here())

    # Assignments

    def claim(self, name: str, node: ast.AST) -> None:
        """A name the scope assigns, which claim_problem finds nothing wrong
        with."""
        spelled = spelling(name, self.spellings)
        accepted(
            claim_problem(
                name, spelled, node, self.functions, self.parameters, self.outer
            )
        )

    def change(self, change: Change, node: ast.AST) -> None:
        """A list or a dict changed in place, as the variable that holds it
        assigned again, as change_problem allows."""
        own, parameters = self.names_here()
        accepted(change_problem(change.held, node, own, parameters))
        self.assign(change.target, change.value, None)

    def names_here(self) -> tuple[Collection[str], Collection[str]]:
        """The names local to the function being compiled, and its parameters."""
        return names_inside(self.expansions, self.own_locals, self.own_parameters)

    def declare(self, node: ast.AnnAssign) -> None:
        """name: type without a value declares the type the name's later
        assignments hold, as for a, b = ..., which takes no annotation."""
        target = accepted(variable_declared(node))
        self.claim(target.id, target)
        declared = accepted(annotate(node.annotation, self.module))
        assert declared is not None
        self.announced[target.id] = declared

    def assign(
        self, target: ast.expr, value: ast.expr, annotation: ast.expr | None
    ) -> None:
        match target:
            case ast.Name():
                self.assign_name(target, value, annotation)
            case ast.Tuple():
                self.unpack(target, value)
            case ast.Subscript():
                change = accepted(changed_copy(target, value, self.parameters))
                self.change(change, target)
            case _:
                raise several_assigned(target)

    def assign_name(
        self, target: ast.Name, value_node: ast.expr, annotation: ast.expr | None
    ) -> None:
        """x = ...: the result of a state in the state's own Assign, and any
        other value in the Pass the pending assignments share."""
        name = target.id
        self.claim(name, target)
        declared = accepted(annotate(annotation, self.module, self.announced.get(name)))
        value, call = self.translator.statement_value(value_node)
        known = known_type(declared, value, self.declared.get(name))
        bound = self.bindings.get(name)
        if keeps_its_value(name, value_node, bound, self.spellings):
            self.bind(name, known, known_boolean(bound), declared)
        elif call is not None:
            # A Catch leaves with the declarations from before, as the
            # assignment did not happen.
            self.take_result(name, call, {name: value}, target)
            self.bind(name, known, False, declared)
            self.partial.discard(name)
        else:
            self.assign_value(target, value_node, value)
            self.bind(name, known, value.boolean, declared)
            self.partial.discard(name)

    def bind(
        self,
        name: str,
        known: Type | None,
        boolean: bool = False,
        declared: Type | None = None,
    ) -> None:
        """A name reads as the variable it is assigned from here on."""
        if declared is not None:
            self.declared[name] = declared
        self.bindings[name] = self.variable(name, known, boolean)

    def take_result(
        self, base: str, call: StateCall, values: dict[str, Expr], node: ast.AST
    ) -> None:
        """The state of a call, whose own Assign takes its result."""
        self.flush()
        remark = self.remark
        fields = fields_assigning(values, self.spellings)
        added = self.add_call(base, call, fields, node)
        self.result = Result(self.graph.states[added], values, [self.here()], remark)

    def assign_value(self, target: ast.Name, node: ast.expr, value: Expr) -> None:
        """A value that makes no state, for the Pass the pending assignments
        share. Assign evaluates every expression with the values from before
        the state, so a name assigned again has a state of its own unless its
        first value gives way."""
        name = target.id
        if not replaced_by(self.pending.values, name, value, self.spellings):
            self.flush()
        reads = reads_among(value, self.pending.values)
        value = self.read_past(node, value, reads)
        if reads_among(value, self.pending.values):
            self.flush()
            reads = []
        folded = self.read_in_result(node, reads)
        caught = self.read_in_catchers(node, reads)
        self.defer(name, value, target, self.here(), folded, caught)
        self.hold_remark()

    def unpack(self, target: ast.Tuple, value_node: ast.expr) -> None:
        """a, b = ...: each name takes one element, all in one state. With a
        tuple of values, `a, b = b, a` swaps, as Assign reads the old values."""
        elements = accepted(names_unpacked(target))
        for element in elements:
            self.claim(element.id, element)
        names = ids(elements)
        written = accepted(values_unpacked(value_node, len(names)))
        if written is None:
            values = self.unpack_whole(target, names, value_node)
        else:
            values = self.unpack_each(target, names, written)
        for name, value in values.items():
            declared = self.announced.get(name)
            self.bind(name, known_type(declared, value, self.declared.get(name)))
            self.partial.discard(name)

    def unpack_whole(
        self, target: ast.Tuple, names: list[str], node: ast.expr
    ) -> dict[str, Expr]:
        """Names that take the items of one value. A value that would give other
        items when it is evaluated again is kept by the state before them, as
        every name reads it again."""
        whole, call = self.translator.statement_value(node)
        if call is not None:
            values = items_at(whole, names)
            self.take_result(names[0], call, values, target)
            return values
        if whole.volatile:
            base = named_after(names[0], "items", self.spellings)
            whole = self.keep(base, whole, target, self.here(), whole.type)
        values = items_at(whole, names)
        self.defer_apart(target, values)
        return values

    def unpack_each(
        self, target: ast.Tuple, names: list[str], written: list[ast.expr]
    ) -> dict[str, Expr]:
        """Names that take a value each."""
        values = [self.translator.expr(node) for node in written]
        shared = self.read_pending(names, written, values)
        if shared is None:
            found = by_name(names, values)
            self.defer_apart(target, found)
        else:
            found = by_name(names, shared)
            self.defer_all(target, found)
        return found

    def defer_apart(self, target: ast.Tuple, values: dict[str, Expr]) -> None:
        """Values of names assigned together, for a state after that of the
        pending assignments where one reads or assigns what those do."""
        if touches(values, self.pending.values):
            self.flush()
        self.defer_all(target, values)

    def defer_all(self, target: ast.Tuple, values: dict[str, Expr]) -> None:
        """Values of names assigned together, for one state."""
        for name, value in values.items():
            self.defer(name, value, target, self.here())
        self.hold_remark()

    def keep(
        self,
        base: str,
        value: Expr,
        node: ast.AST,
        origin: Origin,
        kind: Type | None,
    ) -> Expr:
        """A value kept in a variable of its own, named after base, which is
        read in its place."""
        if reads_among(value, self.pending.values):
            self.flush()
        name = self.fresh(base, node)
        self.defer(name, value, node, origin)
        return self.variable(name, kind)

    def fresh(self, base: str, node: ast.AST) -> str:
        """A variable of the loop's or the handler's own, as fresh_name says."""
        used = [
            self.taken,
            self.hidden,
            self.bindings,
            self.spellings.values(),
            names_branched(self.loops),
        ]
        name = accepted(fresh_name(base, used, node))
        self.hidden.add(name)
        return name

    # Values that read what is pending

    def read_past(self, node: ast.expr, value: Expr, reads: list[str]) -> Expr:
        """A value that reads pending assignments, those in reads, as one that
        reads their expressions instead, as a hand-writer spells a path out
        again, for the state they share. The value as it is, for a state after
        theirs, where they cannot be read so, as to_read and past_reading
        say."""
        values = to_read(self.pending.values, reads)
        if values is None:
            return value
        whole = self.read_as(node, values)
        spelled = self.binding_long(
            whole, value, values, lambda placed: self.read_as(node, placed)
        )
        return past_reading(spelled, value, self.pending.values)

    def read_in_result(self, node: ast.expr, reads: list[str]) -> Expr | None:
        """A value as the Assign of the Task, Parallel or Map just added reads
        it, with the pending assignments in reads as that Assign reads them.
        None where it cannot go there."""
        result = self.following()
        values = all_held(self.pending.folded, reads)
        if result is None or values is None:
            return None

        def reading(placed: Mapping[str, Expr]) -> Expr | None:
            return self.read_result(overlaid(result.values, placed), node)

        whole = reading(values)
        plain = reading({})
        if whole is None or plain is None:
            return whole
        return self.binding_long(whole, plain, values, reading)

    def read_in_catchers(self, node: ast.expr, reads: list[str]) -> Expr | None:
        """A value as the Assign of the catchers that lead to the except clause
        reads it, with the pending assignments in reads as that Assign reads
        them. None where it cannot go there."""
        error = error_held(self.handling, self.graph.tails)
        held = all_held(self.pending.caught, reads)
        if error is None or held is None:
            return None
        return self.read_as(node, with_error(error, held))

    def binding_long(
        self,
        whole: Expr,
        plain: Expr,
        values: Mapping[str, Expr],
        reading: Callable[[Mapping[str, Expr]], Expr | None],
    ) -> Expr:
        """whole, a value with those it reads written at each read, or that
        with the long ones bound at its start where it is shorter so. plain
        reads each by its name, and reading gives the value with some of them
        written at each read, None where it cannot."""
        bound = bound_reads(plain, values, self.spellings)
        if not bound:
            return whole
        placed = without(values, bound)
        partly = reading(placed) if placed else plain
        if partly is None:
            return whole
        return with_long_bound(whole, partly, bound, self.spellings)

    def read_pending(
        self, names: list[str], nodes: list[ast.expr], values: list[Expr]
    ) -> list[Expr] | None:
        """The values of a, b = x, y read as a single assignment reads them, so
        that they share the pending assignments' state: each value reads a
        pending one as its expression, all of them before any name is
        assigned, and a name assigned again replaces a first value it may
        replace. None where they cannot, and need a state of their own."""
        pending = self.pending.values
        read = []
        for node, value in zip(nodes, values, strict=True):
            reads = reads_among(value, pending)
            if reads:
                held = to_read(pending, reads)
                if held is None:
                    return None
                value = self.read_as(node, held)
                if reads_among(value, pending):
                    return None
            read.append(value)
        if not all_replaced_by(pending, names, values, read, self.spellings):
            return None
        return read

    def read_by_name(self, node: ast.expr, pending: Mapping[str, Expr]) -> bool:
        """Whether a value reads a pending variable where no expression can
        take its place, as the text of jsonata() reads a variable by its
        name. A pending expression that reads its own name, as that of
        `n = n + 1` does, reads the value from before, which the state that
        ends the path in their place reads too, as none of them is assigned."""
        return bool(reads_among(self.read_as(node, markers(pending)), pending))

    def read_result(self, values: Mapping[str, Expr], node: ast.expr) -> Expr | None:
        """A value as the Assign or the Output of the state just added reads
        it: the variables the state assigns as what they take, values, and the
        others as they were before it. None for one that may read a value that
        changes on evaluation more than once, as reads_once says."""
        value = self.read_with(values, node)
        marks = changing_marks(values)
        if marks:
            marked = self.read_with(overlaid(values, marks), node)
            if not permitted(reads_once(marked, marks)):
                return None
        return value

    def read_as(self, node: ast.expr, values: Mapping[str, Expr]) -> Expr:
        """A value that makes no state, with the variables in values read as
        the expressions they take, each with the type it was bound with."""
        read = self.read_result(values, node)
        assert read is not None
        return read

    def read_with(self, values: Mapping[str, Expr], node: ast.expr) -> Expr:
        """A value that makes no state, with the variables in values read as
        the expressions they take, and the others as they are."""
        with self.bound_to(values):
            value, _ = self.translator.statement_value(node)
        return value

    @contextmanager
    def bound_to(self, values: Mapping[str, Expr]) -> Generator[None]:
        """While a value is translated again, the variables in values read as
        the expressions they take."""
        before = dict(self.bindings)
        try:
            self.bindings.update(typed_from(values, before))
            self.reread_arguments(values, before)
            yield
        finally:
            self.bindings.clear()
            self.bindings.update(before)

    def reread_arguments(
        self, values: Collection[str], before: Mapping[str, Expr]
    ) -> None:
        """A parameter of a function called directly reads the argument as it
        was translated at the call, so one whose argument reads a variable that
        now reads as another expression is translated again, outer calls
        first, as its value is where the body reads it."""
        changed = set(values)
        for name, argument in self.translator.arguments.items():
            if reads_any(argument, changed):
                read = {name: self.translator.expr(argument)}
                self.bindings.update(typed_from(read, before))
                changed.add(name)

    # Returns

    def end_without_value(self, node: ast.stmt, origins: Sequence[Origin]) -> None:
        """A return without a value, written or where a body ends, which
        return None is: the state before it ends the machine or the branch
        when it can, and a Succeed does otherwise."""
        if not self.end_before(nothing_at(node), node, origins):
            self.finish(literal(None), None, node, origins)

    def end_before(
        self, value: ast.expr, node: ast.AST, origins: Sequence[Origin]
    ) -> bool:
        """End the path before a return of a value without a state of the
        return's own that reads variables, where return_pending or
        end_with_result can."""
        if self.return_pending(value, node, origins):
            return True
        return self.end_with_result(value, origins)

    def return_pending(
        self, value_node: ast.expr, node: ast.AST, origins: Sequence[Origin]
    ) -> bool:
        """A return right after assignments that wait for a Pass, with no Task,
        Parallel or Map before them to hold them, as a Succeed whose Output
        reads each as its expression, as a hand-writer returns what they
        compute: nothing reads them after the return, so the Pass goes.
        Python evaluates each even when the return does not read it, so they
        fail where Python's would, as fails_in_place says. A value that changes
        on evaluation, or that reads the state it is in, keeps the Pass. After
        a Task, a Parallel or a Map that can hold them, the return is left to
        end_with_result, which ends on that state; after one that cannot, as
        a Catch would take their failure, the Succeed reads them as well."""
        if not self.pending.movable:
            return False
        if self.holding_pending() is not None:
            return False
        if makes_state_in(value_node, self.module.names):
            return False
        pending = self.pending.values
        code = self.read_with({}, value_node).code
        if not permitted(fails_in_place(code, pending, self.spellings)):
            return False
        values = list(pending.values())
        if any_changes(values):
            return False
        if not permitted(still(values, hands_on=True)):
            return False
        value = self.read_as(value_node, pending)
        if self.read_by_name(value_node, pending):
            return False
        self.finish(value, None, node, self.take_pending(origins))
        return True

    def end_with_result(self, value_node: ast.expr, origins: Sequence[Origin]) -> bool:
        """A return right after a Task, a Parallel or a Map, or right after the
        assignments that went in its Assign, as the state's Output and End,
        where a person ends a machine or a branch. The Output reads the
        variables the state assigns as what they take, and the other variables
        from before the state, as the return does. origins are where the
        return is written."""
        if makes_state_in(value_node, self.module.names):
            return False
        # Assignments waiting for a state may go in this one's Assign first.
        if self.pending:
            self.flush()
        result = self.following()
        if result is None:
            return False
        value = self.read_result(result.values, value_node)
        if value is None:
            return False
        if not permitted(ends_with(result.state, value)):
            return False
        self.graph.tails = []
        self.result = None
        self.returns.append(value.type)
        remark, self.remark = self.remark, None
        rewrite(
            result.state, ended_with(result, value, remark, origins, self.locations)
        )
        return True

    def finish(
        self,
        value: Expr,
        call: StateCall | None,
        node: ast.AST,
        origins: Sequence[Origin] | None = None,
    ) -> None:
        self.flush()
        self.returns.append(value.type)
        if call is None:
            self.add("return", succeeding(value), node, origins)
        else:
            # A Task at the end ends the machine itself; its output is the
            # result unless the return makes something of it.
            self.add_call("return", call, ending(value), node)

    # Functions run by parallel() and the maps

    def compose(
        self, translator: Translator, node: ast.Call, function: str
    ) -> tuple[State, Type | None]:
        match function:
            case "parallel":
                return self.parallel_state(node)
            case "inline_map":
                return self.inline_map_state(translator, node)
            case _:
                return self.distributed_map_state(translator, node)

    def resolve(self, node: ast.expr, call: str) -> tuple[ast.FunctionDef, bool]:
        """A function passed to parallel() or a map, as passed_function finds
        it."""
        return accepted(
            passed_function(
                node,
                call,
                self.functions,
                self.module.functions,
                self.partial,
                self.running,
            )
        )

    def own_names(
        self, function: ast.FunctionDef, kept: Collection[str] = ()
    ) -> ast.FunctionDef:
        """A function run by parallel() or a map, with each name local to it
        that this scope or one around it assigns renamed, but those in kept.
        Step Functions rejects a branch that assigns a variable of the
        machine's, where Python keeps the two apart, so the branch takes a
        name of its own, numbered as a loop's counter is."""
        used = [self.taken, self.spellings.values()]
        return accepted(with_own_names(function, kept, self.outside_names(), used))

    def outside_names(self) -> set[str]:
        """The variables a function run by parallel() or a map cannot assign:
        those assigned here, or around here."""
        return names_in_any(self.outer, self.assigned, self.hidden)

    def child(
        self,
        function: ast.FunctionDef,
        local: bool,
        bindings: dict[str, Expr],
        parameters: set[str],
    ) -> "Scope":
        """A scope for a function run by parallel() or a map: its states are
        named after it and it cannot assign what this scope assigns."""
        names = accepted(outline(function))
        scope = Scope(
            Graph(
                prefix_of(function.name),
                self.graph.names,
                self.graph.taken,
                self.graph.written,
            ),
            bound_inside(bindings, names.own, local),
            self.module,
            parameters,
            names_in_any(self.taken, names.written),
            self.hidden,
            set(names.assigned),
            self.outside_names(),
        )
        scope.running = [*self.running, function]
        scope.labels = self.labels
        scope.locations = self.locations
        scope.optimizing = self.optimizing
        scope.checking = self.checking
        scope.outlined(names)
        if local:
            scope.read_around(self, names.own)
        return scope

    def read_around(self, around: "Scope", own: Collection[str]) -> None:
        """A function defined in another scope reads that scope, except for the
        names it binds itself, own, which Python makes local to it from its
        first line."""
        self.functions = dict(around.functions)
        self.declared = without(around.declared, own)
        self.partial.update(around.partial.difference(own))
        self.translator.expired.update(around.translator.expired.difference(own))

    def run_child(
        self, scope: "Scope", function: ast.FunctionDef
    ) -> tuple[State, list[Type | None]]:
        """The states of a function, and the types of what its returns give."""
        scope.materialize(function.body, function, "parameters")
        states = with_docstring(scope.run(function), function)
        inside = scope.assigned | scope.branched
        self.branched |= inside
        for loop in self.loops:
            loop.branched |= inside
        return states, scope.returns

    def run(self, function: ast.FunctionDef) -> State:
        """The states of the function this scope compiles."""
        self.block(function.body)
        if self.graph.reachable:
            self.end_without_value(function, [ended(function)])
        definition = self.graph.definition()
        if not self.optimizing:
            return definition
        return optimize(definition, self.enclosing, self.checking)

    def parallel_state(self, node: ast.Call) -> tuple[State, Type | None]:
        """The branches of parallel(): each function's body as a scope of its
        own that reads the variables here, with states named after it."""
        accepted(branches_problem(node))
        branches = []
        returned = []
        for argument in node.args:
            function, local = self.resolve(argument, "parallel")
            function = self.own_names(function)
            accepted(branch_function_problem(function))
            scope = self.child(function, local, *self.read_here(local))
            branch, kinds = self.run_child(scope, function)
            branches.append(branch)
            returned.append(kinds)
        return parallel_of(branches), parallel_result(returned)

    def read_here(self, local: bool) -> tuple[dict[str, Expr], set[str]]:
        """What a function run by parallel() or a map reads of the variables here,
        as read_around of reading_logic says."""
        return read_around(self.bindings, self.parameters, local)

    def counts(self, translator: Translator, found: dict[str, ast.expr]) -> State:
        """The fields of a Map for the counts among the options of its call."""
        fields: State = {}
        for count in counts_written(found):
            value = translator.expr(count.node)
            accepted(count_problem(count.name, value, count.high, count.node))
            fields[count.field] = value
        return fields

    def inline_map_state(
        self, translator: Translator, node: ast.Call
    ) -> tuple[State, Type | None]:
        """inline_map(f, items): f takes the item, and its index if it has a
        second parameter. The ItemSelector passes them by parameter name."""
        accepted(inline_problem(node))
        found = accepted(options_of(node, INLINE_OPTIONS))
        function, local = self.resolve(node.args[0], "inline_map")
        function = self.own_names(function)
        accepted(inline_function_problem(function))
        items = translator.expr(node.args[1])
        item_type = accepted(item_type_of("inline_map", items, node.args[1]))
        types = accepted(inline_types(function, item_type, self.module))
        processor, returned = self.inline_processor(function, local, types)
        counts = self.counts(translator, found)
        state = inline_state(function, items, counts, processor)
        return state, map_result(returned)

    def inline_processor(
        self, function: ast.FunctionDef, local: bool, types: list[Type | None]
    ) -> tuple[State, list[Type | None]]:
        """The ItemProcessor of an inline map, which reads each parameter from
        $states.input. A function that makes no states reads it there. One
        that does reads it there too when each read is in its first state,
        whose input is still the item (measured), or in the first state of a
        branch of a Parallel that is, which a first run with the reads marked
        shows; otherwise its first state binds the parameters to variables, as
        a Task or a nested Parallel or Map replaces $states.input."""
        mark = mark_of(next(MARKS))
        if not makes_states(function, self.module.names, self.defined):
            return self.reading_input(function, local, types, None)
        shared = [self.graph.names, self.labels, self.hidden]
        before = [set(names) for names in shared]
        processor, returned = self.reading_input(function, local, types, mark)
        if reads_at_start(processor, mark):
            return placed(processor, mark), returned
        for names, kept in zip(shared, before, strict=True):
            names.clear()
            names.update(kept)
        return self.binding_input(function, local, types)

    def reading_input(
        self,
        function: ast.FunctionDef,
        local: bool,
        types: list[Type | None],
        mark: str | None,
    ) -> tuple[State, list[Type | None]]:
        """The ItemProcessor of an inline map whose function reads each parameter
        from $states.input, marked with mark where one is given."""
        bindings, inputs = self.read_here(local)
        bindings.update(inline_reads(function, types, mark))
        scope = self.child(function, local, bindings, inputs)
        for parameter in function.args.args:
            self.check_variable(parameter.arg, parameter)
        return self.run_child(scope, function)

    def binding_input(
        self, function: ast.FunctionDef, local: bool, types: list[Type | None]
    ) -> tuple[State, list[Type | None]]:
        """The ItemProcessor of an inline map whose first state binds each
        parameter of its function to a variable."""
        parameters = function.args.args
        bindings, inputs = self.read_here(local)
        for parameter, kind in zip(parameters, types, strict=True):
            bindings[parameter.arg] = self.variable(parameter.arg, kind)
        scope = self.child(function, local, bindings, inputs)
        for parameter in parameters:
            scope.claim(parameter.arg, parameter)
        reads = inline_reads(function, [None for _ in types], None)
        scope.pending = parameters_pending(reads, function)
        # What the first state binds is the function's to assign.
        scope.assigned |= reads.keys()
        return self.run_child(scope, function)

    def distributed_map_state(
        self, translator: Translator, node: ast.Call
    ) -> tuple[State, Type | None]:
        """distributed_map(f, items or source=, args=, batch=, ...): each item
        runs as a child execution, whose input is what the ItemSelector (or
        the ItemBatcher) builds. The function reads its parameters from that
        input and nothing from outside."""
        found = accepted(options_of(node, DISTRIBUTED_OPTIONS))
        items_node = accepted(written_items(node, "source" in found))
        function, _ = self.resolve(node.args[0], "distributed_map")
        # The parameters are the names in args=.
        parameters = parameters_of(function)
        function = self.own_names(function, parameters)
        arguments = self.dict_option(translator, found.get("args"), "args")
        accepted(distributed_function_problem(function, arguments))
        labelled = self.label_of(translator, found.get("label"))
        reader = self.dict_option(translator, found.get("source"), "source")
        items, item_type = self.items_read(translator, items_node, "distributed_map")
        sizes = self.dict_option(translator, found.get("batch"), "batch")
        if sizes is not None:
            accepted(batch_problem(sizes, found["batch"]))
        inputs = distributed_inputs(parameters[0], arguments, sizes, items)
        bindings = child_reads(parameters, item_type, sizes is not None)
        self.declare_parameters(function, bindings)
        counts = self.counts(translator, found)
        execution_type = accepted(execution_type_of(found.get("execution_type")))
        processor, returned = self.isolated_processor(function, bindings)
        writer = self.dict_option(translator, found.get("result"), "result")
        if writer is not None:
            accepted(writer_problem(writer, found["result"]))
        state = distributed_state(
            labelled,
            distributed_source(items, reader),
            inputs,
            counts,
            execution_type,
            processor,
            writer,
        )
        return state, map_result(returned, writer is not None)

    def items_read(
        self, translator: Translator, node: ast.expr | None, call: str
    ) -> tuple[Expr | None, Type | None]:
        """The items a map runs over, where the call writes them, and the type of
        each."""
        if node is None:
            return None, None
        items = translator.expr(node)
        return items, accepted(item_type_of(call, items, node))

    def declare_parameters(
        self, function: ast.FunctionDef, bindings: dict[str, Expr]
    ) -> None:
        """Give what the parameters of a distributed map's function read the types
        they declare."""
        for parameter in function.args.args:
            self.check_variable(parameter.arg, parameter)
            declared = accepted(annotate(parameter.annotation, self.module))
            bindings[parameter.arg] = typed_as(bindings[parameter.arg], declared)

    def isolated_processor(
        self, function: ast.FunctionDef, bindings: dict[str, Expr]
    ) -> tuple[State, list[Type | None]]:
        """The ItemProcessor of a distributed map, whose function reads nothing
        from outside its parameters."""
        scope = self.child(function, False, bindings, set())
        scope.translator = replace(
            scope.translator, isolated=function.name, local=frozenset(scope.assigned)
        )
        return self.run_child(scope, function)

    def label_of(self, translator: Translator, node: ast.expr | None) -> str | None:
        """The label of a distributed map, which no other of the machine has."""
        if node is None:
            return None
        text = accepted(label(translator.holds(node)))
        accepted(label_taken(text, self.labels, node))
        self.labels.add(text)
        return text

    def dict_option(
        self, translator: Translator, node: ast.expr | None, name: str
    ) -> dict[str, Expr] | None:
        """A dict written out in the call, passed through as ASL, as
        entries_written and entries_problem allow."""
        if node is None:
            return None
        written = translator.holds(node)
        entries = {
            accepted(key): translator.expr(value)
            for key, value in accepted(entries_written(written, name))
        }
        accepted(entries_problem(entries, written, name))
        return entries

    def check_variable(self, name: str, node: ast.AST) -> None:
        """A name that variable_problem finds nothing wrong with."""
        accepted(variable_problem(name, spelling(name, self.spellings), node))

    # Errors

    @one_statement.register
    def fail(self, node: ast.Raise) -> None:
        """raise as Fail: the class names the Error, the message is the Cause."""
        if node.exc is None:
            self.fail_again(node)
            return
        # A Fail has no chained cause, so `from ...` changes nothing in ASL.
        exception, message = accepted(error_and_message(node.exc))
        error = raised_name(self.translator.holds(exception), self.module)
        handler = catcher_of(error, self.tries)
        if handler is not None:
            self.divert(handler, error, message, node)
            return
        cause = self.message(message)
        found = raised_from(self.raise_pending(message), cause)
        self.flush()
        self.add("raise", failing(error, found.cause), node, found.origins)

    def message(self, node: ast.expr | None) -> Expr | None:
        """The message of a raise, if it gives one."""
        if node is None:
            return None
        return self.translator.expr(node)

    def fail_again(self, node: ast.Raise) -> None:
        """A bare raise, which raises what was caught again. The Catch assigned
        the error under the variable's spelling."""
        variable = accepted(raised_again(self.handling, self.tries, node))
        self.flush()
        self.add("raise", failing_again(spelling(variable, self.spellings)), node)

    def raise_pending(self, message: ast.expr | None) -> Raised | None:
        """A raise right after assignments that wait for a Pass as a Fail
        alone: nothing reads them after it, so the Pass goes, and so do they
        where they would go in the Assign of a Task, a Parallel or a Map right
        before them. The message reads them as their expressions, where each
        it reads neither fails, is undefined nor changes on evaluation, as a
        Cause that fails or reads another value would not be the one written.
        None where the Pass stays."""
        if not self.pending.movable:
            return None
        if message is None:
            return Raised(None, self.take_pending([self.here()]))
        pending = self.pending.values
        if not reads_steadily(self.read_with({}, message), pending):
            return None
        cause = self.read_as(message, pending)
        if self.read_by_name(message, pending):
            return None
        return Raised(cause, self.take_pending([self.here()]))

    def divert(
        self, handler: Handler, error: str, message: ast.expr | None, node: ast.Raise
    ) -> None:
        """A raise the except clause around it catches, as a way into the
        clause instead of a Fail, which no Catch takes. The clause's variable
        holds what a catcher would assign, the Error and the Cause, which is
        an ordinary assignment, so it goes in the Choice rule or the state
        before it where it can."""
        self.catchable += 1
        if handler.variable is not None:
            known = is_known_text(self.message(message))
            output = error_output(error, message, known, node)
            self.assign(assigned_as(handler.variable, node), output, None)
        self.flush()
        handler.flows.append(self.leave_here())

    @one_statement.register
    def attempt(self, node: ast.Try) -> None:
        """try as a Catch on each Task in its body. An except clause runs from
        wherever a Task failed, with the variables bound there."""
        accepted(without_finally(node))
        handlers = [self.handler(node, clause) for clause in node.handlers]
        self.flush()
        catchable = self.catchable
        with self.catching_with(handlers):
            self.block(node.body)
            self.flush()
        accepted(nothing_reported(node, catchable, self.catchable))
        # else runs after the body, outside the reach of the except clauses.
        self.block(node.orelse)
        self.flush()
        ends = [self.save()]
        for handler in handlers:
            # An inner except Exception may catch everything first.
            if handler.flows:
                ends.append(self.handle(handler))
        self.join(ends)

    @contextmanager
    def catching_with(self, handlers: list[Handler]) -> Generator[None]:
        """While the body of a try is compiled, whose except clauses these are."""
        self.tries.append(handlers)
        try:
            yield
        finally:
            self.tries.pop()

    @contextmanager
    def handling_with(self, handler: Handler) -> Generator[None]:
        """While the body of an except clause is compiled."""
        self.handling.append(handler)
        try:
            yield
        finally:
            self.handling.pop()

    def handler(self, node: ast.Try, clause: ast.ExceptHandler) -> Handler:
        """An except clause, with the variable that holds the error: its own, or
        one added where the clause raises what it caught."""
        types = [self.translator.holds(t) for t in accepted(types_caught(clause))]
        errors = caught_names(types, self.module)
        accepted(everything_before(node, clause, errors))
        return Handler(clause, errors, self.error_variable(clause))

    def error_variable(self, clause: ast.ExceptHandler) -> str | None:
        """The variable that holds the error of an except clause, if it needs
        one."""
        if clause.name is not None:
            self.claim(clause.name, clause)
            return clause.name
        if reraises(clause.body):
            return self.fresh("caught", clause)
        return None

    def handle(self, handler: Handler) -> Flow:
        """The body of an except clause, from every way into it. Python unbinds
        the name of the error at its end."""
        self.join(handler.flows)
        if handler.variable is not None:
            self.bind(handler.variable, ERROR_OUTPUT)
            self.partial.discard(handler.variable)
        with self.handling_with(handler):
            self.block(handler.node.body)
            self.flush()
        return without_names(self.save(), handler.bound)

    # Branches

    def branch(self, node: ast.If) -> None:
        """if / elif / else as one Choice: a rule per test, and Default for the
        else branch or for what follows the if."""
        self.flush()
        chain, otherwise = if_chain(node)
        rules: list[State] = []
        proven: list[dict[str, Type]] = []
        # A later rule is only tested when the earlier ones did not hold.
        failed: dict[str, Type] = {}
        for one in chain:
            narrowed = self.translator.narrowed(failed)
            rules.append(rule_testing(narrowed.condition(one.test)))
            when, unless = narrowing(one.test, narrowed.bindings)
            proven.append(with_proven(failed, when))
            failed = with_proven(failed, unless)
        added = self.add("if", choice_of(rules), node, headers(chain))
        start = self.save()
        ends = [
            self.follow(narrowed_flow(start, types, [(rule, "Next")]), one.body)
            for one, rule, types in zip(chain, rules, proven, strict=True)
        ]
        last = narrowed_flow(start, failed, [(self.graph.states[added], "Default")])
        self.join([*ends, self.follow(last, otherwise)])

    def follow(self, start: Flow, body: list[ast.stmt]) -> Flow:
        """A branch of a Choice, entered from start."""
        self.restore(start)
        self.block(body)
        self.flush()
        return self.save()

    def save(self) -> Flow:
        """Where control is here."""
        return Flow(
            dict(self.bindings),
            dict(self.declared),
            list(self.graph.tails),
            dict(self.functions),
            set(self.partial),
        )

    def leave_here(self) -> Flow:
        """Where control is here, from where it goes on elsewhere."""
        left = self.save()
        self.graph.tails = []
        return left

    def restore(self, path: Flow) -> None:
        self.bindings.clear()
        self.bindings.update(path.bindings)
        self.declared = dict(path.declared)
        self.graph.tails = list(path.tails)
        self.functions = dict(path.functions)
        # The translator shares the set, so it is changed in place.
        self.partial.clear()
        self.partial.update(path.partial)

    def join(self, paths: Sequence[Flow]) -> None:
        """Continue after branches, as after_branches says."""
        going_on = open_ways(paths)
        if going_on:
            self.restore(after_branches(going_on))
        else:
            self.graph.tails = []

    # Loops

    def checkpoint(self) -> Checkpoint:
        return Checkpoint(
            set(self.graph.states),
            parts_with_fields(self.graph.states),
            self.graph.start,
            self.save(),
            self.pending,
            self.naming,
            self.remark,
            self.opening,
            self.result,
            set(self.hidden),
            set(self.graph.names),
            set(self.labels),
            len(self.returns),
            flows_counted(self.tries),
        )

    def rollback(self, saved: Checkpoint) -> None:
        for name in self.graph.states.keys() - saved.states:
            del self.graph.states[name]
        for part, fields in saved.parts:
            rewrite(part, fields)
        self.graph.names.intersection_update(saved.names)
        self.labels.intersection_update(saved.labels)
        self.hidden.intersection_update(saved.hidden)
        del self.returns[saved.returns :]
        self.restore(saved.flow)
        self.graph.start = saved.start
        self.pending = saved.pending
        self.naming = saved.naming
        self.remark = saved.remark
        self.opening = saved.opening
        self.result = saved.result
        handlers = all_handlers(self.tries)
        for handler, flows in zip(handlers, saved.catches, strict=True):
            del handler.flows[flows:]

    def settle(self, attempt: Callable[[], Attempt], body: list[ast.stmt]) -> None:
        """Compile a loop until the types at its head hold for every way back
        to it. An attempt returns the loop and the types its head needs; wider
        ones are tried again from the same point. When a first attempt fails,
        the variables the body assigns are tried once more with no known type:
        `acc = None` before a loop that adds to acc is only null at first.
        A type that grows on every way back, as x = [x] nests a list deeper
        each time, becomes unknown after a few attempts."""
        assigned = changed_names(body)
        widened: dict[str, Type | None] = {}
        first: CompileError | None = None
        attempts = 0
        while True:
            saved = self.checkpoint()
            self.bindings.update(tried_with(self.bindings, assigned, widened))
            try:
                loop, needed = attempt()
            except CompileError as exc:
                if first is not None:
                    # The relaxed attempt failed too.
                    raise nearer(exc, first) from None
                again = relaxed(self.bindings, assigned, widened)
                if again is None:
                    raise
                self.rollback(saved)
                first, widened = exc, again
                continue
            if settled(needed, loop):
                return
            self.rollback(saved)
            attempts += 1
            widened = widening(needed, loop.head, attempts)

    @contextmanager
    def looping(self) -> Generator[Loop]:
        """While a loop that starts at the current point, with the types there,
        is compiled up to the end of its body."""
        loop = loop_from(self.bindings, self.functions)
        self.loops.append(loop)
        try:
            yield loop
        finally:
            self.loops.pop()

    def back(self, loop: Loop, flows: list[Flow], head: str) -> dict[str, Type | None]:
        """Link the flows that return to the head of a loop, and give the types
        the head needs for them."""
        for flow in flows:
            for container, key in flow.tails:
                container[key] = head
        return needed_types(loop, flows)

    @one_statement.register
    def leave(self, node: ast.Break | ast.Continue) -> None:
        around = loops_around(self.expansions)
        accepted(leaving_problem(node, len(self.loops), around))
        self.flush()
        leaving(self.loops[-1], node).append(self.leave_here())

    @one_statement.register
    def while_loop(self, node: ast.While) -> None:
        """while as a Choice that the body leads back to. while True has no
        Choice: the body leads back to its first state."""
        accepted(else_problem(node))
        self.flush()

        def attempt() -> Attempt:
            with self.looping() as loop:
                head, exits = self.endless(node) if endless(node) else self.tested(node)
            needed = self.back(loop, [self.save(), *loop.continues], head)
            self.join([*exits, *loop.breaks])
            self.partial.update(on_some_paths(node.body, self.bindings, self.functions))
            return loop, needed

        self.settle(attempt, node.body)

    def endless(self, node: ast.While) -> tuple[str, list[Flow]]:
        """The body of a while True: the state it leads back to, and no way out
        but a break."""
        before = set(self.graph.states)
        self.opening = True
        self.block(node.body)
        self.flush()
        return accepted(first_added(self.graph.states, before, node)), []

    def tested(self, node: ast.While) -> tuple[str, list[Flow]]:
        """The Choice and the body of a while: the state the body leads back to,
        and the way out."""
        rule = rule_testing(self.translator.condition(node.test))
        when, unless = narrowing(node.test, self.translator.bindings)
        start = self.save()
        head = self.add("while", choice_of([rule]), node, headers([node]))
        self.follow(narrowed_flow(start, when, [(rule, "Next")]), node.body)
        over = [(self.graph.states[head], "Default")]
        return head, [narrowed_flow(start, unless, over)]

    @one_statement.register
    def for_loop(self, node: ast.For) -> None:
        """for over a list, the keys of a dict, or a range, as a counter the
        body leads back to through its increment. Two variables come from
        enumerate(), zip() or d.items()."""
        accepted(else_problem(node))
        assigned = changed_names(node.body)
        pair = accepted(pair_loop(node, assigned))
        if pair is not None:
            self.settle(self.pair_attempt(node, pair), node.body)
            return
        target = accepted(loop_target(node))
        if is_range(node):
            self.claim(target.id, target)
            accepted(counter_problem(target, assigned))
            self.settle(self.range_attempt(node, target.id, assigned), node.body)
        else:
            self.loop_variable(target)
            self.settle(self.list_attempt(node, target.id), node.body)

    def loop_variable(self, target: ast.Name) -> None:
        """The variable of a list or dict loop, as loop_variable_problem says."""
        spelled = spelling(target.id, self.spellings)
        accepted(loop_variable_problem(target, spelled, self.parameters))

    def list_attempt(self, node: ast.For, target: str) -> Callable[[], Attempt]:
        """for x in xs, or for k in d."""
        items, kind = self.iterated(node.iter)

        def attempt() -> Attempt:
            source = listed(self.kept(items, target, node.iter, node), kind)
            counter = self.fresh(named_after(target, "index", self.spellings), node)
            index = self.count_from(counter, literal(0), node)
            return self.counted(node, over_list(target, source, counter, index))

        return attempt

    def range_attempt(
        self, node: ast.For, target: str, assigned: set[str]
    ) -> Callable[[], Attempt]:
        """for i in range(...), whose variable counts."""
        assert isinstance(node.iter, ast.Call)
        start, stop, step = self.translator.range_arguments(node.iter)

        def attempt() -> Attempt:
            if reads_among(start, self.pending.values):
                self.flush()
            limit = stop
            # The loop assigns its variable too, so a stop that reads it is
            # kept from before the first assignment.
            if kept_apart(stop, {*assigned, target}):
                base = named_after(target, "stop", self.spellings)
                limit = self.keep(base, stop, node, starting(node), of(NUMBER))
            index = self.count_with(target, start, node)
            return self.counted(node, over_range(target, index, limit, step))

        return attempt

    def pair_attempt(self, node: ast.For, pair: PairLoop) -> Callable[[], Attempt]:
        """for i, item in enumerate(items), for a, b in zip(xs, ys) and
        for k, v in d.items(): one counter, and each variable an expression of
        it, as the variable of a list loop is. The i of enumerate is the counter
        itself, so the body cannot assign it."""
        if pair.form == "enumerate":
            self.claim(pair.first.id, pair.first)
        else:
            self.loop_variable(pair.first)
        self.loop_variable(pair.second)
        match pair.form:
            case "items":
                return self.items_attempt(node, pair)
            case "zip":
                return self.zip_attempt(node, pair)
            case _:
                return self.enumerate_attempt(node, pair)

    def enumerate_attempt(self, node: ast.For, pair: PairLoop) -> Callable[[], Attempt]:
        """for i, item in enumerate(items)."""
        first, second = pair.first.id, pair.second.id
        items, kind = self.iterated(pair.sources[0])

        def attempt() -> Attempt:
            source = listed(self.kept(items, second, pair.sources[0], node), kind)
            index = self.count_with(first, literal(0), node)
            return self.counted(node, over_enumerate(first, second, source, index))

        return attempt

    def zip_attempt(self, node: ast.For, pair: PairLoop) -> Callable[[], Attempt]:
        """for a, b in zip(xs, ys)."""
        names = pair.first.id, pair.second.id
        lists = [self.iterated(source) for source in pair.sources]

        def attempt() -> Attempt:
            sources = [
                listed(self.kept(items, name, source, node), kind)
                for name, source, (items, kind) in zip(
                    names, pair.sources, lists, strict=True
                )
            ]
            base = named_after(names[0], "index", self.spellings)
            counter = self.fresh(base, node)
            index = self.count_from(counter, literal(0), node)
            return self.counted(node, over_zip(names, sources, counter, index))

        return attempt

    def items_attempt(self, node: ast.For, pair: PairLoop) -> Callable[[], Attempt]:
        """for k, v in d.items()."""
        key, value = pair.first.id, pair.second.id
        mapping = self.translator.operand(pair.sources[0], OBJECT, items_rule())

        def attempt() -> Attempt:
            source = self.kept(mapping, key, pair.sources[0], node)
            counter = self.fresh(named_after(key, "index", self.spellings), node)
            index = self.count_from(counter, literal(0), node)
            return self.counted(node, over_items(key, value, source, counter, index))

        return attempt

    def iterated(self, node: ast.expr) -> tuple[Expr, str]:
        """What a loop iterates: a list, or a dict for its keys."""
        items = self.translator.expr(node)
        return items, accepted(iterated_kind(node, items))

    def kept(self, items: Expr, target: str, source: ast.expr, node: ast.For) -> Expr:
        """What a loop iterates, which source is written as, kept in a variable of
        the loop's own where kept_apart says."""
        if not kept_apart(items, replaced_names(source, node.body)):
            return items
        base = named_after(target, "items", self.spellings)
        return self.keep(base, items, node, starting(node), items.type)

    def count_from(self, counter: str, start: Expr, node: ast.For) -> Expr:
        """The counter of a loop, assigned its first value before it. One that is
        the program's own name may have a value pending: the start takes its
        place where starts_over says."""
        if not starts_over(self.pending.values, counter, start, self.spellings):
            self.flush()
        self.defer(counter, start, node, starting(node))
        return self.variable(counter, of(NUMBER))

    def count_with(self, name: str, start: Expr, node: ast.For) -> Expr:
        """A variable of the program that counts a loop from its first value."""
        self.bindings[name] = self.count_from(name, start, node)
        self.partial.discard(name)
        return self.bindings[name]

    def counted(self, node: ast.For, counting: Counting) -> Attempt:
        """The loop shared by lists, dicts and ranges: a Choice on the counter,
        the body with the loop variables bound to what they read, and the
        increment."""
        self.flush()
        start = self.save()
        rule = rule_testing(counting.goes_on)
        with self.looping() as loop:
            head = self.add("for", choice_of([rule]), node, headers([node]))
            self.restore(replace(start, tails=[(rule, "Next")]))
            self.bindings.update(counting.targets)
            self.materialize(node.body, node, "loop variables")
            self.block(node.body)
        needed = self.back(loop, [self.moved_on(node, loop, counting)], head)
        # A counter counts past its last value, and keeps no value from before
        # an empty range, so the loop variables all end with the loop.
        over = replace(start, tails=[(self.graph.states[head], "Default")])
        self.join(past_loop(loop, over, counting.targets))
        self.translator.expired.update(counting.targets)
        self.partial.update(
            on_some_paths(node.body, self.bindings, self.functions, counting.targets)
        )
        return loop, needed

    def moved_on(self, node: ast.For, loop: Loop, counting: Counting) -> Flow:
        """The end of the body of a loop, once the counter moves on."""
        if loop.continues:
            # continue goes to the increment, so it gets a state of its own.
            self.flush()
            self.join([self.save(), *loop.continues])
        if self.graph.reachable:
            # Only the loop assigns its counter, so the increment joins
            # whatever the body left pending, and after a Task it reads
            # nothing the Task assigns.
            step = Origin(node, "loop step", header=True)
            self.defer(counting.counter, counting.moved_on, node, step)
            self.flush()
        return without_names(self.save(), counting.expressions)


def compile_machine(
    function: ast.FunctionDef,
    options: dict[str, object],
    context: Module,
    locations: Locations | None,
    optimizing: bool = True,
    checking: bool = False,
) -> dict[str, object]:
    """The definition of a state machine."""
    accepted(machine_problem(function))
    bindings = accepted(input_read(function, context))
    names = accepted(outline(function))
    graph = Graph()
    scope = Scope(
        graph,
        bindings,
        context,
        set(bindings),
        set(names.written),
        set(),
        set(names.assigned),
        set(),
    )
    scope.locations = locations
    scope.optimizing = optimizing
    scope.checking = checking
    scope.outlined(names)
    definition = accepted(
        rename_states(emitted_definition(scope.run(function)), graph.taken)
    )
    return whole_definition(function, options, definition)


# The Python API, which docs/api.md describes: the compiler as the CLI runs
# it, on text or on a file, and the error it raises.
__all__ = ["CompileError", "compile_file", "compile_source"]


def compile_source(
    source: str, filename: str = "<string>"
) -> dict[str, dict[str, object]]:
    """Every state machine in a module, keyed by function name. The source is
    parsed, never imported or run; filename names it in diagnostics."""
    return definitions(source, filename, located=False)


def compile_file(path: str | Path) -> dict[str, dict[str, object]]:
    """A source file, decoded as Python decodes it: UTF-8 unless the file
    declares its encoding. Python rejects a file it cannot decode as a syntax
    error, and so does the compiler."""
    return compile_source(read_source(path), str(path))


def definitions(
    source: str,
    filename: str,
    located: bool,
    optimizing: bool = True,
    checking: bool = False,
) -> dict[str, dict[str, object]]:
    """The state machines of a module, each state's Comment ending with the
    lines of the file it comes from when located is set, as the CLI's
    --source-locations asks. Without optimizing, the passes leave the states
    as the statements build them, for the tests that compare the two; with
    checking, a read the passes made see another assignment than the one
    it read before them fails the compile, as misread says."""
    where = locations(source, filename) if located else None
    try:
        tree = ast.parse(source, filename)
        context = accepted(module(tree, source))
        compiled = {
            function.name: compile_machine(
                function, options, context, where, optimizing, checking
            )
            for function, options in accepted(machines(tree, context))
        }
        accepted(unnamed_line(context))
        return compiled
    except SyntaxError as exc:
        raise syntax_problem(exc, filename) from exc
    except CompileError as exc:
        raise exc.located(source, filename) from None
