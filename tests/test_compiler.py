"""Each function beside the Scope class that reads Python source or judges what
a pass may do. Source is written from small parts, and what is written in its
place runs in Python as the source does."""

import ast
import copy
import functools
import itertools
import json
import logging
import re
from collections.abc import Callable
from dataclasses import replace

import pytest

from sfnx import testing
from sfnx.compiler import (
    INITIAL,
    MAX_WAIT,
    NAMED_ASSIGNS,
    STATE_CALLS,
    UNKNOWN,
    UNPACKED,
    Draft,
    Handler,
    Pending,
    Reaching,
    Refusal,
    after,
    alone,
    always_the_same,
    annotate,
    appending,
    as_assignment,
    as_expr,
    assigned_before_failures,
    assigned_names,
    assigns,
    at_catchers,
    both_reads,
    bound_in,
    bound_once,
    branches,
    called_directly,
    called_function,
    calls_state,
    can_be_named,
    catcher_of,
    catcher_to,
    caught_around,
    caught_reads,
    changed_copy,
    changes_of,
    changing_call,
    check_batch,
    check_count,
    check_plain,
    check_seconds,
    check_timestamp,
    check_writer,
    child_reads,
    composed,
    conditional_assignment,
    defined_functions,
    definitions,
    each_expression,
    each_scope,
    emitted,
    ended,
    ending,
    ends_as_it_returns,
    error_and_message,
    error_output,
    evaluated_on_each_way,
    excepted,
    execution_type_of,
    failing,
    failing_again,
    flags,
    from_asl,
    given_arguments,
    global_names,
    handlers_reached,
    if_chain,
    in_place_of,
    is_machine,
    is_range,
    is_text,
    item_type_of,
    joined,
    joined_remarks,
    kept,
    label,
    literal_dict,
    local_names,
    machine_options,
    machines,
    machines_in,
    makes_state,
    makes_states,
    marked,
    marking,
    may_be_a_dict,
    miscaught,
    misread,
    module_reads,
    names_unpacked,
    narrow,
    new_value,
    note_reads,
    number,
    only_return,
    pair_loop,
    passed_function,
    pending_pass,
    placed,
    reaching,
    reaching_of,
    read_after,
    read_after_a_call,
    read_as_values,
    read_assigned,
    read_into_transition,
    reads_at_start,
    refused,
    rename_states,
    renamed,
    replaceable,
    reraises,
    returned,
    right_after,
    run_round,
    same_tries,
    scope_states,
    shorter,
    snapshot,
    start_values,
    starting,
    stored,
    traced,
    types_caught,
    unsupported,
    values_unpacked,
    waiting,
    way_assign,
    written_items,
)
from sfnx.diagnostics import CompileError
from sfnx.errors import EVERYTHING
from sfnx.expressions import Expr, expression, literal, template_of
from sfnx.jsontypes import ARRAY, BOOLEAN, NULL, NUMBER, OBJECT, STRING, of, union
from sfnx.legality import BLANKET, PROOF, Reject, expressions_in
from sfnx.module import module
from sfnx.translate import Translator
from tests.machines import INPUT, drafted, machine


def parsed(code: str) -> ast.expr:
    return ast.parse(code, mode="eval").body


def called(code: str) -> ast.Call:
    node = parsed(code)
    assert isinstance(node, ast.Call)
    return node


def function(code: str) -> ast.FunctionDef:
    node = ast.parse(code).body[0]
    assert isinstance(node, ast.FunctionDef)
    return node


def body(*lines: str) -> list[ast.stmt]:
    return ast.parse("\n".join(lines)).body


def ran(code: str, **names: object) -> dict[str, object]:
    """The names some Python leaves, from its own copy of those given."""
    held = copy.deepcopy(names)
    exec(code, held)
    del held["__builtins__"]
    return held


def rejects(call: Callable[[], object], text: str) -> None:
    with pytest.raises(CompileError, match=re.escape(text)):
        call()


# Reading the source.


def test_a_timeout_is_a_positive_whole_number_of_seconds():
    source = "LIMIT = 300\nNAME = 'x'\nZERO = 0"
    context = module(ast.parse(source), source)
    for code, seconds in {"300": 300, "1": 1, "LIMIT": 300}.items():
        found = machine_options(parsed(f"state_machine(timeout={code})"), context)
        assert found == {"TimeoutSeconds": seconds}
    for code in ["state_machine", "state_machine()"]:
        assert machine_options(parsed(code), context) == {}
    for code in ["0", "-1", "1.5", "True", "'1'", "NAME", "ZERO", "OTHER", "1 + 1"]:
        rejects(
            lambda c=code: machine_options(parsed(f"m(timeout={c})"), context),
            "timeout is a positive number of seconds",
        )
    rejects(lambda: machine_options(parsed("m(300)"), context), "by keyword")
    rejects(lambda: machine_options(parsed("m(name='x')"), context), "only timeout")
    rejects(lambda: machine_options(parsed("m(**x)"), context), "only timeout")


def test_a_machine_is_what_the_imported_name_marks():
    imported = {"state_machine": "sfnx.state_machine", "sfnx": "sfnx"}
    marks = ["state_machine", "sfnx.state_machine"]
    for code in ["state_machine", "sfnx.state_machine", "other", "sfnx.task", "a[0]"]:
        for called_ in ["", "()", "(timeout=1)"]:
            assert is_machine(parsed(code + called_), imported) is (code in marks)
            assert is_machine(parsed(code + called_), {}) is False


def test_the_machines_of_a_module_are_its_marked_functions_in_order():
    first = "from sfnx import state_machine\n"
    parts = {
        "@state_machine\ndef a(): pass": ("a", {}),
        "@state_machine(timeout=5)\ndef b(): pass": ("b", {"TimeoutSeconds": 5}),
        "def c(): pass": None,
        "@other\ndef d(): pass": None,
        "class E: pass": None,
    }
    for size in range(1, 4):
        for picked in itertools.permutations(parts, size):
            source = first + "\n".join(picked)
            tree = ast.parse(source)
            expected = [parts[part] for part in picked if parts[part]]
            if not expected:
                rejects(lambda t=tree, s=source: machines(t, module(t, s)), "no state")
                continue
            found = machines(tree, module(tree, source))
            assert [(node.name, options) for node, options in found] == expected


@pytest.mark.parametrize(
    "source, message",
    [
        ("@state_machine\nasync def a(): pass", "write def instead of async def"),
        ("@other\n@state_machine\ndef a(): pass", "takes no other decorators"),
        ("@state_machine\ndef a(): pass\n" * 2, "another state machine is named a"),
    ],
)
def test_a_machine_that_is_no_plain_function_is_rejected(source, message):
    source = "from sfnx import state_machine\n" + source
    tree = ast.parse(source)
    rejects(lambda: machines(tree, module(tree, source)), message)


def test_an_append_of_one_item_gives_its_list_and_its_item():
    for held, item in itertools.product(["xs", "ys"], ["1", "f(x)", "[1]"]):
        found = appending(body(f"{held}.append({item})")[0])
        assert found is not None
        assert [ast.unparse(node) for node in found] == [held, item]
    others = ["xs.append()", "xs.append(1, 2)", "xs.append(*y)", "xs.append(x=1)"]
    others += [
        "xs.extend(y)",
        "xs['k'].append(1)",
        "append(1)",
        "x = xs.append(1)",
        "x",
    ]
    for code in others:
        assert appending(body(code)[0]) is None
    assert appending(None) is None


LISTS = {"xs": [3, 1, 2], "ys": [5], "i": 1, "x": 9}
CHANGES = ["xs.append(x)", "xs.append([x])", "xs.extend(ys)", "xs.extend([])"]
CHANGES += [f"xs.insert({at}, x)" for at in ["0", "1", "i", "7"]]
CHANGES += ["xs.sort()", "xs.sort(reverse=True)", "xs.sort(key=lambda v: -v)"]
CHANGES += ["xs.sort(key=lambda v: -v, reverse=True)", "xs.reverse()"]
DICTS = {"d": {"a": 1, "b": 2}, "x": 9}
DICT_CHANGES = ["d.update(a=x)", "d.update(c=1, a=2)", "d.update({'a': x})"]
DICT_CHANGES += ["d.update({'c c': 1, 'a': 2})"]
UNWRITTEN = ["xs.append(*ys)", "xs.append()", "xs.insert(f(), x)", "xs.sort(key=k)"]
UNWRITTEN += ["xs.sort(reverse=r)", "xs.remove(1)", "xs.pop()", "d.pop('a')"]
UNWRITTEN += ["d.update(e)", "d.update({})", "d.update({k: 1})", "d.update({**e})"]
UNWRITTEN += ["d.update(**e)", "d.update()", "d.clear()", "xs.reverse(1)"]
UNWRITTEN += ["d.setdefault('a', 1)", "d.update({'a': 1}, b=2)"]


def test_a_new_value_is_what_the_change_in_place_leaves():
    for names, codes in [(LISTS, CHANGES), (DICTS, DICT_CHANGES)]:
        for code in codes:
            call = called(code)
            assert isinstance(call.func, ast.Attribute)
            held = ast.unparse(call.func.value)
            found = new_value(call.func.attr, held, call)
            assert ran(code, **names) == ran(f"{held} = {found}", **names)
    for code in UNWRITTEN:
        call = called(code)
        assert isinstance(call.func, ast.Attribute)
        assert new_value(call.func.attr, "xs", call) is None


def test_a_change_in_place_is_answered_with_the_line_to_write():
    for code in [*CHANGES, *DICT_CHANGES, *UNWRITTEN]:
        call = called(code)
        assert isinstance(call.func, ast.Attribute)
        held, method = code[: code.index(".")], call.func.attr
        value = new_value(method, held, call)
        for parameters in [set(), {held}]:
            found = changing_call(call, parameters)
            assert found is not None
            assert found.startswith(f"{held}.{method}() is not supported; ")
            # The input cannot be assigned, so its new value has another name.
            assert (f"write {held} = " in found) is (bool(value) and not parameters)
            assert value is None or f" = {value}" in found
            assert ("from then on" in found) is bool(parameters)
    assert "remove the line" in (changing_call(called("print(x)"), []) or "")
    for code in ["f(x)", "xs.count(1)", "xs.copy()", "f()(x)"]:
        assert changing_call(called(code), []) is None


def test_a_statement_that_is_not_compiled_is_answered_with_what_to_write():
    for code, answer in {
        "assert x": "if not ...: raise",
        "with x: pass": "write the body without it",
        "match x:\n    case 1: pass": "write if / elif / else",
        "global x": "return the value",
        "import x": "at the top of the module",
        "from x import y": "at the top of the module",
        "del x": "assign it another value",
        "class A: pass": "at the top of the module",
        "async def f(): pass": "write def",
        "try: pass\nexcept* E: pass": "write except",
        "type A = int": "annotate the values",
        "x + 1": "assign it or remove the line",
        "f(x)": "assign it or remove the line",
        "print(x)": "remove the line",
        "xs.append(1)": "write xs = xs + [1]",
        "xs.pop()": "assign it to xs",
    }.items():
        assert answer in unsupported(body(code)[0], [])
    # The input cannot be assigned.
    assert "write items = xs + [1]" in unsupported(body("xs.append(1)")[0], ["xs"])
    # One of a later Python has no answer of its own.
    later = type("Later", (ast.stmt,), {})
    assert unsupported(later(), []) == "Later statements are not supported"


def test_a_label_is_short_and_of_plain_characters():
    for text in ["a", "a-b_c.d", "é", "x" * 40, "(a)", "a=b/c@d!'"]:
        assert label(parsed(repr(text))) == text
    refused = [f"a{c}b" for c in ' ?*<>{}[]:;,\\|^~$#%&`"\t\n\x01\x7f\x9f\u3000']
    for text in ["", "x" * 41, *refused]:
        rejects(lambda t=text: label(parsed(repr(t))), "label is 1 to 40 characters")
    for code in ["x", "1", "f'{x}'"]:
        rejects(lambda c=code: label(parsed(c)), "label is a literal string")


def test_a_distributed_map_is_given_its_items_in_one_of_two_places():
    for size, sourced in itertools.product(range(4), [False, True]):
        code = f"m({', '.join(['f', 'xs', 'ys'][:size])})"
        if size not in {1, 2}:
            rejects(lambda c=code, s=sourced: written_items(called(c), s), "takes the")
        elif (size == 2) is sourced:
            rejects(lambda c=code, s=sourced: written_items(called(c), s), "either as")
        else:
            items = written_items(called(code), sourced)
            assert (items and ast.unparse(items)) == (None if sourced else "xs")


def test_a_dict_of_an_option_is_passed_on_with_the_keys_it_takes_and_needs():
    keys = ["A", "B", "C"]
    values = {"1": 1, "'x'": "x", "n": "{% $n %}", "[n, 2]": ["{% $n %}", 2]}

    def compose(
        translator: Translator, call: ast.Call, kind: str
    ) -> tuple[dict[str, object], None]:
        raise AssertionError(kind)

    bindings = {"n": expression("$n", frozenset({"n"}))}
    translator = Translator(bindings, {}, {}, {}, set(), compose, {})
    assert literal_dict(translator, None, "source", {"A"}, {"A"}) == {}
    limits = [None, set(), {"A"}, {"A", "B"}]
    for size in range(4):
        for names, (code, value) in itertools.product(
            itertools.permutations(keys, size), values.items()
        ):
            node = parsed("{" + ", ".join(f"'{name}': {code}" for name in names) + "}")
            for allowed, required in itertools.product(limits, limits):

                def made(node=node, allowed=allowed, required=required):
                    return literal_dict(translator, node, "source", allowed, required)

                if allowed is not None and not allowed >= set(names):
                    rejects(made, f"source takes {', '.join(sorted(allowed))}")
                elif not set(names) >= (required or set()):
                    missing = sorted((required or set()) - set(names))
                    rejects(made, f"source needs {', '.join(missing)}")
                else:
                    found = {key: template_of(leaf) for key, leaf in made().items()}
                    assert list(found) == list(names)
                    assert found == dict.fromkeys(names, value)
    for code in ["n", "[1]", "dict(A=1)", "None"]:
        rejects(
            lambda c=code: literal_dict(translator, parsed(c), "source", None, None),
            "source is a dict written here: source={...}",
        )
    for code in ["{1: 2}", "{n: 1}", "{**n}", "{'A': 1, f'B': 2}"]:
        rejects(
            lambda c=code: literal_dict(translator, parsed(c), "source", None, None),
            "the keys of source are strings",
        )


def test_a_result_writer_has_the_fields_the_documentation_lets_it_have():
    node = parsed("x")
    names = ["Resource", "Arguments", "WriterConfig"]
    saved = {"Resource", "Arguments"}
    takes = [saved, {"WriterConfig"}, {*saved, "WriterConfig"}]
    needed = ["Bucket", "Prefix"]
    for size, count in itertools.product(range(4), range(3)):
        for fields, keys in itertools.product(
            itertools.combinations(names, size), itertools.combinations(needed, count)
        ):
            written = dict.fromkeys(keys, "{% $x %}")
            for template in [written, "{% $x %}"]:
                arguments = replace(expression("$x"), template=template)
                writer = dict.fromkeys(fields, arguments)

                def check(writer: dict[str, object] = writer) -> None:
                    check_writer(writer, node)

                missing = sorted(set(needed) - set(keys))
                if set(fields) not in takes:
                    rejects(check, "result sets Resource and Arguments, WriterConfig,")
                elif "Arguments" in fields and template is written and missing:
                    rejects(check, f"Arguments of result need {', '.join(missing)}")
                else:
                    check()


def test_items_are_refused_only_where_no_value_of_their_type_is_run_over():
    node = parsed("order['lines']")
    numbers = of(ARRAY, items=of(NUMBER))
    for name, runs_over in {
        "inline_map": {ARRAY},
        "distributed_map": {ARRAY, OBJECT},
    }.items():
        assert item_type_of(name, expression("$x"), node) is None
        for one, other in itertools.product(
            [numbers, of(ARRAY), of(OBJECT), of(STRING), of(NULL)], repeat=2
        ):
            kind = union(one, other)
            assert kind is not None
            items = expression("$x", type=kind)
            if kind.kinds & runs_over:
                assert item_type_of(name, items, node) == kind.items
            else:
                rejects(
                    lambda n=name, i=items: item_type_of(n, i, node),
                    "order['lines'] is ",
                )
    assert item_type_of("inline_map", expression("$x", type=numbers), node) == of(
        NUMBER
    )


def test_items_may_be_a_dict_unless_their_type_has_none():
    assert may_be_a_dict(expression("$x"))
    for one, other in itertools.product(
        [of(ARRAY), of(OBJECT), of(STRING), of(NULL)], repeat=2
    ):
        kind = union(one, other)
        assert may_be_a_dict(expression("$x", type=kind)) is (
            of(OBJECT) in (one, other)
        )


def test_a_child_execution_reads_each_parameter_where_its_input_holds_it():
    values: dict[str, object] = {"order": {"id": 1}, "rate": 0.5, "Items": "x"}
    for size, batched in itertools.product(range(1, 4), [False, True]):
        for names in itertools.permutations(values, size):
            first, *others = names
            shared = {name: values[name] for name in others}
            held = [values[first], values[first]] if batched else values[first]
            given = (
                {"Items": held, "BatchInput": shared}
                if batched
                else {first: held, **shared}
            )
            states = {"context": {"Execution": {"Input": given}}}
            found = child_reads(list(names), of(OBJECT), batched)
            assert {
                name: testing.evaluate(read.code, {}, states)
                for name, read in found.items()
            } == {first: held, **shared}
            assert found[first].type == (
                of(ARRAY, items=of(OBJECT)) if batched else of(OBJECT)
            )
            # Only what the ItemSelector gives is known to be there.
            for read in found.values():
                assert (read.defined and read.total) is not batched


def test_a_count_is_a_whole_number_and_a_percentage_any_up_to_a_hundred():
    node = parsed("x")
    # As Step Functions says of each in ValidateStateMachineDefinition.
    for value, is_count, is_percentage in [
        (0, True, True),
        (1, True, True),
        (100, True, True),
        (101, True, False),
        (-1, False, False),
        (1.0, False, True),
        (33.3, False, True),
        (100.0, False, True),
        (100.5, False, False),
        (-0.5, False, False),
    ]:
        for high, taken, said in [
            (None, is_count, "n is a whole number from 0 or more"),
            (100, is_percentage, "n is a number from 0 to 100"),
        ]:

            def check(value: float = value, high: int | None = high) -> None:
                check_count("n", literal(value), high, node)

            if taken:
                check()
            else:
                rejects(check, said)
    for high in (None, 100):
        for kind in [None, of(NUMBER)]:
            check_count("n", expression("$x", type=kind), high, node)
        for value in [literal(True), literal("1"), expression("$x", type=of(ARRAY))]:
            rejects(
                lambda v=value, h=high: check_count("n", v, h, node),
                "n is a number, not ",
            )


def test_a_batch_has_a_size_and_each_is_a_whole_number():
    node = parsed("x")
    sizes = ["MaxItemsPerBatch", "MaxInputBytesPerBatch"]
    taken = [
        literal(0),
        literal(262144),
        expression("$x"),
        expression("$x", of(NUMBER)),
    ]
    refused = [
        literal(-1),
        literal(2.0),
        literal(1.5),
        literal("2"),
        literal(None),
        literal(True),
    ]
    for size in sizes:
        for value in taken:
            check_batch({size: value}, node)
        for value in refused:
            rejects(lambda s=size, v=value: check_batch({s: v}, node), f"{size} is a ")
    for values in itertools.product([*taken, *refused], repeat=2):
        batcher = dict(zip(sizes, values, strict=True))
        wrong = [size for size, value in batcher.items() if value in refused]
        if wrong:
            rejects(lambda b=batcher: check_batch(b, node), f"{wrong[0]} is a ")
        else:
            check_batch(batcher, node)
    over = literal(262145)
    check_batch({"MaxItemsPerBatch": over}, node)
    rejects(lambda: check_batch({"MaxInputBytesPerBatch": over}, node), "at most 2621")
    rejects(lambda: check_batch({}, node), "batch sets MaxItemsPerBatch, MaxInput")


def test_a_child_execution_is_standard_unless_a_type_is_written():
    assert execution_type_of(None) == "STANDARD"
    for kind in ["STANDARD", "EXPRESS"]:
        assert execution_type_of(parsed(repr(kind))) == kind
    for code in ["'standard'", "''", "1", "None", "STANDARD", "f'EXPRESS'"]:
        rejects(lambda c=code: execution_type_of(parsed(c)), '"STANDARD" or "EXPRESS"')


def test_a_wait_takes_seconds_or_a_timestamp_and_nothing_with_it():
    places = [[], ["10"], ["10", "20"]]
    names = [[], ["until=t"], ["seconds=1"], ["until=t", "seconds=1"], ["**d"]]
    takes = {"wait(10)": ("Seconds", "10"), "wait(until=t)": ("Timestamp", "t")}
    for given, named in itertools.product(places, names):
        code = f"wait({', '.join([*given, *named])})"
        if code in takes:
            field, written = waiting(called(code))
            assert (field, ast.unparse(written)) == takes[code]
        else:
            rejects(lambda c=code: waiting(called(c)), "wait takes seconds or until=")


def test_the_seconds_of_a_wait_are_whole_and_within_what_it_takes():
    node = parsed("order['delay']")
    for value in [0, 1, MAX_WAIT]:
        check_seconds(literal(value), node)
    for value in [-1, 0.5, 10.0, MAX_WAIT + 1]:
        rejects(lambda v=value: check_seconds(literal(v), node), "whole seconds")
    for kind in [None, of(NUMBER)]:
        check_seconds(expression("$x", type=kind), node)
    for value in [literal(True), literal("10"), expression("$x", type=of(BOOLEAN))]:
        rejects(lambda v=value: check_seconds(v, node), "order['delay'] is ")


def test_a_timestamp_written_in_the_source_is_in_utc():
    dates, times = ["2026-09-13", "2026-9-13"], ["01:59:00", "01:59:00.5", "01:59"]
    for date, between, time, zone in itertools.product(
        dates, "Tt ", times, ["Z", "z", "", "+09:00"]
    ):
        moment = f"{date}{between}{time}{zone}"
        good = date == dates[0] and time in times[:2] and between + zone == "TZ"
        # In the call, or outside it under a name.
        for node in [parsed(repr(moment)), parsed("WHEN")]:
            if good:
                check_timestamp(literal(moment), node)
            else:
                rejects(
                    lambda n=node, m=moment: check_timestamp(literal(m), n),
                    "UTC with T and Z",
                )
    # What a deployment fills in is not known yet.
    for text in ["${When}", "${Date}T01:59:00Z", "2026-09-13T${Time}"]:
        for node in [parsed(repr(text)), parsed("WHEN")]:
            check_timestamp(literal(text), node)
    # A text written in the call is no expression, whatever it looks like.
    template = "{% $now() %}"
    rejects(
        lambda: check_timestamp(literal(template), parsed(repr(template))),
        "UTC with T and Z",
    )
    node = parsed("order['at']")
    for kind in [None, of(STRING)]:
        check_timestamp(expression("$x", type=kind), node)
    for value in [literal(10), expression("$x", type=of(ARRAY))]:
        rejects(lambda v=value: check_timestamp(v, node), "order['at'] is ")


def test_a_raise_names_a_class_and_may_give_it_one_message():
    for name in ["Failed", "errors.Failed", "aws.sdk.s3.errors.NoSuchKey"]:
        for arguments, expected in {
            "": None,
            "()": None,
            "('no')": "'no'",
            "(f(x))": "f(x)",
        }.items():
            error, message = error_and_message(parsed(name + arguments))
            assert ast.unparse(error) == name
            assert (message and ast.unparse(message)) == expected
        for arguments in ["(1, 2)", "(message='no')", "('no', code=1)", "(**d)"]:
            rejects(
                lambda c=name + arguments: error_and_message(parsed(c)), "one message"
            )


def test_an_error_raised_again_is_caught_where_a_clause_around_may_take_it():
    happens = {"A", "B", "neither"}
    clauses = [["A"], ["B"], ["A", "B"], [EVERYTHING]]

    def takes(errors: list[str]) -> set[str]:
        return happens if errors == [EVERYTHING] else set(errors)

    for errors, size in itertools.product(clauses, range(3)):
        for around in itertools.product(clauses, repeat=size):
            handlers = [Handler(ast.ExceptHandler(), each, None) for each in around]
            caught = any(takes(errors) & takes(each) for each in around)
            # In one try or in one around another.
            assert caught_around(errors, [handlers]) is caught
            assert caught_around(errors, [[each] for each in handlers]) is caught


TRIES = [
    [Handler(ast.ExceptHandler(), errors, None) for errors in clauses]
    for clauses in ([], [["A"]], [["B"], ["A", "B"]], [["B"], [EVERYTHING]])
]


def test_a_raise_goes_to_the_clause_that_takes_it_in_python():
    kinds = {name: type(name, (Exception,), {}) for name in ("A", "B", "C")}

    def taken(error: str, tries: list[list[Handler]]) -> object:
        """The clause the raise goes to as Python runs it, by its place."""
        code = [f"raise {error}"]
        for depth, handlers in enumerate(tries[::-1]):
            if handlers:
                code = ["try:", *(f"  {line}" for line in code)]
            for place, handler in enumerate(handlers):
                types = "Exception" if handler.errors == [EVERYTHING] else None
                types = types or f"({', '.join(handler.errors)},)"
                code += [f"except {types}:", f"  taken = {(depth, place)}"]
        code = ["try:", *(f"  {line}" for line in code), "except Exception: pass"]
        return ran("\n".join(code), taken=None, **kinds)["taken"]

    for size in range(3):
        for tries in itertools.product(TRIES, repeat=size):
            places = {
                (depth, place): handler
                for depth, handlers in enumerate(tries[::-1])
                for place, handler in enumerate(handlers)
            }
            for error in kinds:
                found = catcher_of(error, [*tries])
                assert found is places.get(taken(error, [*tries]))


def test_the_clauses_reached_are_all_that_some_error_goes_to():
    for size in range(4):
        for tries in itertools.product(TRIES, repeat=size):
            reached = list(handlers_reached([*tries]))
            inner_first = [handler for handlers in tries[::-1] for handler in handlers]
            assert reached == inner_first[: len(reached)]
            # All of them, or up to the first that takes every error.
            everything = [handler.errors == [EVERYTHING] for handler in reached]
            assert True not in everything[:-1]
            assert len(reached) == len(inner_first) or everything[-1]
            for error in ("A", "B", "C"):
                found = catcher_of(error, [*tries])
                assert found is None or any(found is handler for handler in reached)


def test_a_catch_assigns_the_error_where_its_clause_names_it():
    for errors, variable in itertools.product(
        (["A"], ["A", "B"], [EVERYTHING]), (None, "exc")
    ):
        handler = Handler(ast.ExceptHandler(), errors, variable)
        catcher = catcher_to(handler, str.upper)
        given = emitted(catcher)
        assigned = {"EXC": "{% $states.errorOutput %}"}
        expected = {"ErrorEquals": errors}
        assert given == (expected | {"Assign": assigned} if variable else expected)


def test_a_clause_names_one_class_or_several():
    for written, names in {
        "A": ["A"],
        "(A,)": ["A"],
        "(A, m.B)": ["A", "m.B"],
        "m.B": ["m.B"],
    }.items():
        (statement,) = body("try:", "    pass", f"except {written}:", "    pass")
        assert isinstance(statement, ast.Try)
        assert [ast.unparse(t) for t in types_caught(statement.handlers[0])] == names
    (bare,) = body("try:", "    pass", "except:", "    pass")
    assert isinstance(bare, ast.Try)
    rejects(lambda: types_caught(bare.handlers[0]), "name what to catch")


def test_a_fail_has_a_cause_that_is_a_string():
    assert failing("E", None) == {"Type": "Fail", "Error": "E", "Cause": ""}
    values = {"'no'": "no", "$n": "3", "$s": "yes", "[1, 2]": "[1,2]", "null": "null"}
    names = {"n": 3, "s": "yes"}
    kinds = {
        "'no'": of(STRING),
        "$s": of(STRING),
        "$n": of(NUMBER),
        "[1, 2]": of(ARRAY),
    }
    for code, shown in values.items():
        for known in (kinds.get(code), None):
            state = failing("E", expression(code, type=known, defined=True))
            assert (state["Type"], state["Error"]) == ("Fail", "E")
            cause = state["Cause"]
            assert isinstance(cause, Expr)
            assert testing.evaluate(cause.code, names, {}) == shown


def test_an_error_raised_again_is_the_one_its_variable_holds():
    held = {"Error": "E", "Cause": "why"}
    state = failing_again("exc")
    assert state["Type"] == "Fail"
    for key, value in held.items():
        read = state[key]
        assert isinstance(read, Expr)
        assert testing.evaluate(read.code, {"exc": held}, {}) == value


def test_what_a_raise_gives_its_clause_is_the_error_and_its_message_as_text():
    raising = ast.parse("\n\nraise E(f(3))").body[0]
    assert isinstance(raising, ast.Raise)
    for message, known, cause in [
        (None, False, ""),
        ("'no'", True, "no"),
        ("n", False, "3"),
        ("s", True, "yes"),
    ]:
        node = None if message is None else parsed(message)
        output = error_output("E", node, known, raising)
        code = f"output = {ast.unparse(output)}"
        given = {"Error": "E", "Cause": cause}
        assert ran(code, n=3, s="yes")["output"] == given
        # A mistake in it is told on the line of the raise, or in the message.
        assert output.lineno == raising.lineno


def test_a_state_that_ends_a_machine_has_an_output_where_it_is_not_its_result():
    for code in ("$states.result", "$states.result.a", "1", "$a"):
        value = expression(code)
        fields = {"End": True} | ({} if code == "$states.result" else {"Output": value})
        assert ending(value) == fields


def test_the_pass_of_assignments_holds_them_in_order_under_their_comments():
    statement = body("x = 1")[0]
    values = [("b", literal(1)), ("a", literal(2))]
    remarks = ["first", "second"]
    for size, count, named in itertools.product(range(3), range(3), (False, True)):
        pending = Pending(
            values=dict(values[:size]),
            remarks=tuple(remarks[:count]),
            named=("Named", statement) if named else None,
            own=frozenset(name for name, _ in values[:size]),
        )
        state = pending_pass(pending, str.upper)
        assert list(state)[:1] == ["Type"] and state["Type"] == "Pass"
        given = state["Assign"]
        assert isinstance(given, dict)
        assert [*given.items()] == [(name.upper(), v) for name, v in values[:size]]
        assert state.get("Comment") == ("\n".join(remarks[:count]) or None)
        own = sorted(name.upper() for name, _ in values[:size]) if named else None
        assert state.get(NAMED_ASSIGNS) == own


def test_a_value_is_sure_where_it_gives_the_same_each_time():
    for defined, total, volatile in itertools.product((False, True), repeat=3):
        code = "$random()" if volatile else "$a"
        value = expression(code, defined=defined, total=total)
        assert value.volatile is volatile
        assert always_the_same(value) is (defined and total and not volatile)


def test_control_is_right_after_a_state_where_it_alone_leads_on():
    first, second = {"Type": "Task"}, {"Type": "Task"}
    catcher = {"ErrorEquals": ["A"]}
    ways = [(first, "Next"), (first, "Default"), (second, "Next"), (catcher, "Next")]
    for size in range(4):
        for tails in itertools.product(ways, repeat=size):
            # The other state is equal to it, and is not it.
            alone = len(tails) == 1 and tails[0] is ways[0]
            assert right_after(first, [*tails]) is alone
            caught = size > 0 and all(tail is ways[3] for tail in tails)
            assert at_catchers([*tails]) is caught


def test_an_if_is_tested_in_turn_with_its_elifs():
    for count, otherwise in itertools.product(
        range(1, 4), ([], ["w = 0"], ["w = 0", "if z: w = 1"], ["if z: w = 1", "w = 0"])
    ):
        lines = []
        for i in range(count):
            lines += [f"{'elif' if i else 'if'} t{i}:", f"    w = {i}"]
        if otherwise:
            lines += ["else:", *(f"    {line}" for line in otherwise)]
        (node,) = body(*lines)
        assert isinstance(node, ast.If)
        chain, last = if_chain(node)
        assert [ast.unparse(one.test) for one in chain] == [
            f"t{i}" for i in range(count)
        ]
        written = [ast.unparse(ast.parse(line)) for line in otherwise]
        assert [ast.unparse(statement) for statement in last] == written


def test_a_state_is_made_by_the_calls_that_are_states():
    for name in STATE_CALLS:
        assert makes_state(f"sfnx.{name}") is True
        assert makes_state(name) is False
    makes = ["sfnx.aws.sdk.s3.get_object", "sfnx.aws.optimized.sns.publish"]
    makes += ["sfnx.aws.sdk.errors.x"]
    for target in makes:
        assert makes_state(target) is True
    for target in ["sfnx.wait", "sfnx.aws.sdk.s3.errors.NoSuchKey", "json.loads", None]:
        assert makes_state(target) is False


def test_a_function_makes_states_where_one_it_calls_does():
    names = {"task": "sfnx.task"}
    calls = ["pass", "a()", "b()", "c()"]
    for a, b, c in itertools.product([*calls, "x = [task('r')]"], calls, calls):
        functions = {
            name: function(f"def {name}():\n    {line}")
            for name, line in zip("abc", [a, b, c], strict=True)
        }
        calls_of = dict(zip("abc", [a, b, c], strict=True))
        for start in "abc":
            reached = {start}
            for _ in "abc":
                reached |= {calls_of[n][0] for n in reached if calls_of[n][1:] == "()"}
            expected = "a" in reached and "task" in a
            assert makes_states(functions[start], names, functions) is expected


BRANCHES = ["r = 1", "r = 2", "r += 1", "q = 3", "r = 1; q = 2", "pass"]


def test_an_if_that_assigns_one_name_is_one_value():
    """Every if, elif and else of these bodies: where it is one assignment,
    the value assigned alone leaves what the statement leaves."""
    shapes = ["if a:\n    {}", "if a:\n    {}\nelse:\n    {}"]
    shapes += ["if a:\n    {}\nelif b:\n    {}"]
    shapes += ["if a:\n    {}\nelif b:\n    {}\nelse:\n    {}"]
    for shape in shapes:
        for picked in itertools.product(BRANCHES, repeat=shape.count("{}")):
            code = shape.format(*picked)
            node = body(code)[0]
            assert isinstance(node, ast.If)
            found = conditional_assignment(node)
            targets = {part[0] for part in picked}
            single = not any(";" in p or p == "pass" for p in picked)
            assert (found is not None) is (single and len(targets) == 1)
            if found is None:
                continue
            target, value, complete = found
            assert complete is ("else:" in code)
            line = f"{target.id} = {ast.unparse(value)}"
            for a, b in itertools.product([True, False], repeat=2):
                names = {"a": a, "b": b, "r": 5, "q": 7}
                assert ran(line, **names) == ran(code, **names)


def test_a_block_is_alone_where_it_is_one_assignment():
    for code, expected in {
        "x = 1": ("x", "1"),
        "x += y": ("x", "x + y"),
        "x *= y - 1": ("x", "x * (y - 1)"),
        "x = y = 1": None,
        "x, y = z": None,
        "x['k'] = 1": None,
        "x['k'] += 1": None,
        "x: int = 1": None,
        "f()": None,
        "x = 1\ny = 2": None,
    }.items():
        found = alone(body(code))
        assert (found and (found[0].id, ast.unparse(found[1]))) == expected
    assert alone([]) is None


def test_the_branches_of_a_value_are_all_it_may_be():
    def choice(depth: int) -> list[tuple[str, list[str]]]:
        found = [("1", ["1"]), ("f(x)", ["f(x)"])]
        if depth:
            for (one, a), (other, b) in itertools.product(choice(depth - 1), repeat=2):
                found.append((f"(({one}) if c else ({other}))", [*a, *b]))
        return found

    for code, expected in choice(2):
        assert [ast.unparse(node) for node in branches(parsed(code))] == expected


def test_the_flags_of_a_function_are_compared_with_values():
    values = ["1", "None", "'a'", "y", "f()"]
    for operator_, value in itertools.product(["==", "!=", "is", "<", "in"], values):
        for code in [f"x {operator_} {value}", f"{value} {operator_} x"]:
            node = function(f"def f():\n    while {code}:\n        return x == 1 == y")
            found = flags(node)
            single = operator_ in {"==", "!=", "is"} and value in values[:3]
            assert {name: len(tests) for name, tests in found.items()} == (
                {"x": 1} if single else {}
            )
            assert all(ast.unparse(test) == code for test in found.get("x", []))


BLOCKS = {
    "a = b": {"a"},
    "a, (b, c) = d": {"a", "b", "c"},
    "a += 1": {"a"},
    "a: int = 1": {"a"},
    "a['k'] = b": set(),
    "for a in b: c = 1": {"c"},
    "for a in range(3): c = 1": {"a", "c"},
    "for a, b in enumerate(d): c = 1": {"a", "c"},
    "for a, b in zip(c, d): pass": set(),
    "for a in b: pass\nelse: c = 1": {"c"},
    "try: a = 1\nexcept E as b: c = 1\nelse: d = 1\nfinally: a = 2": {*"abcd"},
    "while a: b = 1": {"b"},
    "if a: b = 1\nelif c: d = 1\nelse: a = 1": {"a", "b", "d"},
    "a = [b for b in c]": {"a"},
    "def a(): b = 1": set(),
    "class A: b = 1": set(),
    "a = lambda b: b": {"a"},
}


def test_a_block_assigns_what_each_of_its_statements_does():
    for one, other in itertools.product(BLOCKS, repeat=2):
        expected = BLOCKS[one] | BLOCKS[other]
        assert assigned_names(body(one, other)) == expected
        nested = "if x:\n" + "\n".join("    " + line for line in one.split("\n"))
        assert assigned_names(body(nested, other)) == expected


def test_an_expression_stores_the_names_python_leaves():
    for target in ["a", "a, b", "[a, (b, c)]", "a, *b", "x['k'], a", "x.y"]:
        node = body(f"{target} = v")[0]
        names = {n for n in "abc" if n in target}
        assert stored(node) == names
    for code in ["[a for a in x]", "{a: b for a, b in x}", "a + b", "lambda a: a"]:
        assert stored(parsed(code)) == set()
    assert stored(parsed("[b for a in x if (c := a)]")) == {"c"}


def test_a_range_loop_calls_range():
    codes = {"range(3)": True, "range(a, b)": True, "range": False, "xs": False}
    codes |= {"x.range(3)": False, "enumerate(xs)": False}
    for code, expected in codes.items():
        node = body(f"for i in {code}: pass")[0]
        assert isinstance(node, ast.For)
        assert is_range(node) is expected


def test_a_block_defines_functions_at_any_depth_but_in_functions():
    wraps = ["{}", "if x:\n{}", "for x in y:\n{}", "try:\n    pass\nexcept E:\n{}"]
    wraps += ["while x:\n    pass\nelse:\n{}"]
    for outer, inner in itertools.product(wraps, repeat=2):
        for held in [{"f"}, set()]:
            code = "def f():\n    def g(): pass" if held else "class C: pass"
            for wrap in [inner, outer]:
                if wrap != "{}":
                    code = "\n".join("    " + line for line in code.split("\n"))
                code = wrap.format(code)
            assert defined_functions(body(code, "def h(): pass")) == {*held, "h"}


def test_a_clause_raises_again_at_any_depth():
    wraps = [
        "{}",
        "if x:\n    {}",
        "for x in y:\n    {}",
        "if x:\n    pass\nelse:\n    {}",
    ]
    for wrap in wraps:
        for line, expected in [("raise", True), ("raise e", False), ("pass", False)]:
            assert reraises(body("x = 1", wrap.format(line))) is expected
    assert reraises([]) is False


def test_a_function_called_directly_is_plain_or_refused_where_it_is_not():
    call = ast.parse("\n" * 20 + "f()").body[0]
    assert isinstance(call, ast.Expr) and isinstance(call.value, ast.Call)
    plain = ["", "a", "a, b=1"]
    parameters = [*plain, "a, /", "*a", "*, a", "a, *, b=1", "**a"]
    holds = {"x = 1": 0, "g = lambda: 1": 0, "def g(): pass": 1}
    holds |= {"if a:\n        def g(): pass": 2}
    for mark, given, (line, depth) in itertools.product(
        ["", "@d\n"], parameters, holds.items()
    ):
        node = function(f"{mark}def f({given}):\n    {line}")
        if not mark and given in plain and not depth:
            check_plain(node, call.value)
            continue
        with pytest.raises(CompileError) as refusal:
            check_plain(node, call.value)
        said = refusal.value.message, refusal.value.line
        if mark:
            assert said == (said[0], 21) and "f() has decorators" in said[0]
        elif given not in plain:
            assert said == (said[0], 1) and "f has others" in said[0]
        else:
            assert said == (said[0], 1 + depth) and "outside f" in said[0]


def test_a_call_gives_each_parameter_what_python_gives_it():
    given = ["1", "2", "3"]
    named = ["a=4", "b=5", "c=6", "d=7"]
    for parameters in ["", "a", "a, b", "a, b=8", "a=9, b=8", "a, b=8, c=9"]:
        source = f"def f({parameters}): return locals()"
        for places, size in itertools.product(range(4), range(3)):
            for names in itertools.permutations(named, size):
                call = f"f({', '.join([*given[:places], *names])})"
                try:
                    expected = ran(f"{source}\nr = {call}")["r"]
                except TypeError:
                    with pytest.raises(CompileError):
                        given_arguments(function(source), called(call))
                    continue
                found = given_arguments(function(source), called(call))
                assert {n: ast.literal_eval(v) for n, v in found.items()} == expected
    # What a dict holds is known only when the machine runs.
    rejects(
        lambda: given_arguments(function("def f(a): pass"), called("f(**d)")),
        "no parameter to unpack into",
    )


def test_a_function_reads_from_its_module_what_it_cannot_run_without():
    defaults = ["1", "k", "k + m", "[k, {'x': m}]", "[i + k for i in [1]]"]
    defaults += ["[[i, j] for i in [k] for j in [i]]", "[i for i in [1]] + [m]"]
    bodies = ["return a", "return a + g", "a = b; return a", "return (lambda: g)()"]
    bodies += ["return [g + i for i in [h]]", "g = 1; return g"]
    for default, line in itertools.product(defaults, bodies):
        source = f"def f(a, b={default}): {line}"
        names = module_reads(function(source))
        module_names = dict.fromkeys(names, 1)
        ran(f"{source}\nf(1)", **module_names)
        for name in names:
            without = {n: v for n, v in module_names.items() if n != name}
            with pytest.raises(NameError):
                ran(f"{source}\nf(1)", **without)


def test_the_names_of_a_function_are_told_apart_as_python_does():
    source = (
        "def f(a, *b, c=0, **d):\n"
        "    global g\n    g = 1\n    h = a + k\n"
        "    for i in m: pass\n"
        "    [j + n for j in h]\n"
        "    q = lambda r: r + s\n"
        "    def t(u): return u + v + h\n"
    )
    node = function(source)
    found: dict[str, object] = {}
    exec(source, found)
    built = found["f"]
    code = built.__code__
    assert local_names(node) == set(code.co_varnames) | set(code.co_cellvars)
    assert global_names(node) == {"g", "k", "m", "n", "s", "v"}


def test_a_function_called_in_an_expression_reads_no_variable_of_its_caller():
    """scaled reads the module's rate, which a variable of that name bound
    around the call would take the place of, whatever binds it."""
    places = [
        "[scaled(2) for {0} in xs]",
        "{{str({0}): scaled(2) for {0} in xs}}",
        "[scaled(2) for a in xs for {0} in xs]",
        "sorted(xs, key=lambda {0}: scaled({0}))",
        "any(scaled({0}) > 1 for {0} in xs)",
        "[passing(2)]",
        "[passing(x) for x in xs]",
    ]
    for place, name, optimizing in itertools.product(
        places, ["rate", "other"], [False, True]
    ):
        lines = [
            "from sfnx import state_machine",
            "rate = 5",
            "def scaled(x):",
            "    return x * rate",
            f"def passing({name}):",
            f"    return scaled({name}) + 1",
            "@state_machine",
            "def main(input):",
            '    xs: list[int] = input["xs"]',
            f"    return {place.format(name)}",
        ]
        source = "\n".join(lines)
        if name == "rate":
            with pytest.raises(CompileError, match="reads rate of the module"):
                definitions(source, "app.py", False, optimizing)
        else:
            definition = definitions(source, "app.py", False, optimizing)["main"]
            assert "rate" not in json.dumps(emitted(definition))


def test_a_function_is_only_a_return_past_its_docstring():
    for before, line in itertools.product(["", "    'text'\n"], ["return x + 1"]):
        found = only_return(function(f"def f():\n{before}    {line}\n"))
        assert found is not None and ast.unparse(found) == "x + 1"
        for more in ["    y = 1\n", "    1\n"]:
            assert (
                only_return(function(f"def f():\n{before}{more}    {line}\n")) is None
            )
    for line in ["return", "pass", "x = 1", "'text'"]:
        assert only_return(function(f"def f():\n    {line}\n")) is None


def test_an_argument_can_call_the_function_it_is_given_to():
    functions = {
        "one": "    return x",
        "added": "    return x + 1",
        "kept": "    y = x\n    return y",
        "clamped": "    if x > 2:\n        return 2\n    return x",
    }
    values = [name for name, body in functions.items() if body.startswith("    return")]
    lines = [f"def {name}(x: int):\n{body}" for name, body in functions.items()]
    helpers = "\n".join(lines)
    for outer, inner, innermost, form, optimizing in itertools.product(
        functions,
        values,
        [*values, None],
        ["    y = {}\n    return y", "    return {}"],
        [False, True],
    ):
        innermost_call = "k" if innermost is None else f"{innermost}(k)"
        called = f"{outer}({inner}({innermost_call}))"
        source = (
            f"from sfnx import state_machine\n{helpers}\n@state_machine\n"
            f'def main(input):\n    k: int = input["k"]\n{form.format(called)}\n'
        )
        definition = emitted(definitions(source, "app.py", False, optimizing)["main"])
        assert isinstance(definition, dict)
        for k in [1, 5]:
            names: dict[str, object] = {"k": k}
            exec(f"{helpers}\nexpected = {called}", names)
            assert testing.run(definition, {"k": k}).output == names["expected"]


def test_a_loop_compiled_again_for_wider_types_keeps_the_names_written():
    """acc is only null before the loop. A body that assigns it another type is
    compiled again, and so is one that fails with acc as null."""
    loops = {
        "for i in range(3)": "i",
        "for x in xs": "x",
        "for i, x in enumerate(xs)": "x",
        "while xs[0] > 0": "xs[0]",
    }
    bodies = ["None", "{0}", "{0} if acc is None else acc + {0}"]
    for (loop, value), body, first, own, inside, optimizing in itertools.product(
        loops.items(), bodies, *[[True, False]] * 4
    ):
        lines = [
            "from sfnx import state_machine",
            "@state_machine",
            "def main(input):",
            '    xs: list[int] = input["xs"]',
            "    acc = None" + "  # state: Init" * first,
            f"    {loop}:" + "  # state: Loop" * own,
            f"        b = {value}" + "  # state: Body" * inside,
            f"        acc = {body.format(value)}",
            "    return acc",
        ]
        source = "\n".join(lines)
        definition = definitions(source, "app.py", False, optimizing)["main"]
        names = {"Init": first, "Loop": own, "Body": inside}
        written = {name for name, on in names.items() if on}
        assert scope_states(definition).keys() & names.keys() == written


def test_a_function_called_in_an_expression_reads_the_variables_of_the_machine():
    """a and b are the names a comparison of items is written with, and k is
    bound again around the calls."""
    helpers = [
        "def scaled(x: int):",
        "    return x * a - b",
        "def moved(k: int):",
        "    return scaled(k) + 1",
        "def added(x: int):",
        "    return x + k",
        "def twice(k: int):",
        "    return added(k) + added(1)",
    ]
    places = [
        "[{0}(y) for y in xs]",
        "[{0}(k) for k in xs]",
        "{{str(k): {0}(1) for k in xs}}",
        "any({0}(k) > 5 for k in xs)",
        "sorted(xs, key=lambda k: {0}(k))",
        "sorted(xs, key=lambda y: {0}(y), reverse=True)",
        "max(xs, key=lambda a: {0}(a))",
        "[{0}({0}(k))]",
    ]
    given: dict[str, object] = {"xs": [3, 1, 2], "a": -1, "b": 4, "k": 10}
    for place, name, optimizing in itertools.product(
        places, ["scaled", "moved", "added", "twice"], [False, True]
    ):
        body = [f'    {n}: int = input["{n}"]' for n in "abk"]
        body += ['    xs: list[int] = input["xs"]', *(f"    {h}" for h in helpers)]
        body += [f"    return {place.format(name)}"]
        main = "\n".join(["def main(input):", *body])
        source = f"from sfnx import state_machine\n@state_machine\n{main}"
        names: dict[str, object] = {"given": given}
        exec(f"{main}\nexpected = main(given)", names)
        try:
            definition = emitted(definitions(source, "a.py", False, optimizing)["main"])
        except CompileError as exc:
            # A comprehension over k cannot read the k of the machine.
            assert "choose another name" in str(exc)
            assert "for k in" in place and name in {"added", "twice"}
            continue
        assert isinstance(definition, dict)
        assert testing.run(definition, given).output == names["expected"]


def test_a_loop_after_except_starts_where_it_says_whatever_its_variable_held():
    loops = {
        "for i in range(3, 5):": [3, 4],
        "for i in range(n, 0, -1):": [2, 1],
        "for i, y in enumerate([4, 5]):": [0, 1],
    }
    for (loop, expected), held, optimizing in itertools.product(
        loops.items(), ["i = 7", "i = n", "i = str(e)", "pass"], [False, True]
    ):
        source = f"""\
from sfnx import state_machine, task
ARN = "arn:aws:states:::lambda:invoke"
@state_machine
def main(input):
    n: int = input["n"]
    try:
        task(ARN, {{"FunctionName": "fails"}})
    except Exception as e:
        {held}
        {loop}
            task(ARN, {{"FunctionName": "called", "Payload": i}})
"""
        payloads: list[object] = []

        def tasks(made: testing.Call, payloads=payloads) -> object:
            arguments = made.arguments
            assert isinstance(arguments, dict)
            if arguments["FunctionName"] == "fails":
                raise testing.Failure("Failed", "why")
            payloads.append(arguments["Payload"])
            return None

        definition = emitted(definitions(source, "a.py", False, optimizing)["main"])
        assert isinstance(definition, dict)
        testing.run(definition, {"n": 2}, tasks)
        assert payloads == expected, (loop, held)


def test_renamed_statements_do_the_same_under_the_new_names():
    code = "y = x + 1\nz = [x * y for x in [1, 2]]\ntry:\n    q = y / 0\n"
    code += "except ZeroDivisionError as e:\n    x = str(e)\nf = (lambda x: x + y)(3)"
    statements = body(code)
    for renaming in [
        {},
        {"x": "x_2"},
        {"x": "a", "y": "b", "e": "c"},
        {"x": "y", "y": "x"},
    ]:
        found = "\n".join(map(ast.unparse, renamed(statements, renaming)))
        given = {renaming.get("x", "x"): 5}
        expected = {renaming.get(n, n): v for n, v in ran(code, x=5).items()}
        assert ran(found, **given) == expected
        assert "\n".join(map(ast.unparse, statements)) == "\n".join(
            map(ast.unparse, body(code))
        )


def test_joined_types_are_every_type_a_value_may_have():
    kinds = [of(STRING), of(NUMBER), None]
    assert joined([]) is None
    for size in range(1, 4):
        for picked in itertools.product(kinds, repeat=size):
            found = joined(list(picked))
            if None in picked:
                assert found is None
            else:
                assert found is not None
                assert found.kinds == {k for p in picked if p for k in p.kinds}


def test_an_annotation_is_read_with_the_types_of_the_module():
    source = "from typing import TypedDict\nclass Order(TypedDict):\n    id: str\n"
    context = module(ast.parse(source), source)
    assert annotate(None, context) is None
    assert annotate(parsed("float"), context) == of(NUMBER)
    order = annotate(parsed("Order"), context)
    assert order is not None and order.field("id") == of(STRING)
    for code in ["Other", "set", "tuple[int]"]:
        with pytest.raises(CompileError) as raised:
            annotate(parsed(code), context)
        assert raised.value.line == 1


def test_an_origin_the_source_does_not_spell_names_its_role():
    loop = body("for x in y: pass")[0]
    assert isinstance(loop, ast.For)
    node = function("def f(): pass")
    for origin, role, source in [
        (starting(loop), "loop start", loop),
        (ended(node), "end of function", node),
    ]:
        assert (origin.node, origin.role, origin.header) == (source, role, True)


# What a pass may move.

DIVIDED = expression("10 / $d", frozenset({"d"}))
RANDOM = expression("$random()", defined=True)
VARIABLE = expression("$x", frozenset({"x"}), defined=True, total=True)


def test_a_first_value_gives_way_where_nothing_of_it_is_lost():
    """What the new value reads of it every time, sometimes and never."""
    sure = Expr("10 / $d", "{% 10 / $d %}", defined=True)
    for code, always in {"$v + 1": True, "$c ? $v : 1": False, "2": False}.items():
        value = expression(code)
        assert replaceable(literal(1), value, "v") is True
        assert replaceable(VARIABLE, value, "v") is True
        assert replaceable(sure, value, "v") is always
        assert replaceable(DIVIDED, value, "v") is False
        assert replaceable(RANDOM, value, "v") is False


def test_a_first_value_is_kept_where_another_name_takes_it_whole():
    others = [literal(1), DIVIDED, VARIABLE, RANDOM]
    for first in others:
        for size in range(3):
            for picked in itertools.combinations(others, size):
                found = kept(first, list(picked))
                assert found is (first in picked and first is not RANDOM)


def test_what_python_assigned_before_a_failure_is_exposed():
    values = {"1": 1, "read": "{% $z %}"}
    for picked in itertools.product(values, repeat=4):
        own = {"a": values[picked[0]], "b": values[picked[1]]}
        following = {"Assign": {"c": values[picked[2]]}, "Output": values[picked[3]]}
        may_fail = [i for i, name in enumerate(picked) if name == "read"]
        expected = set("abc"[: may_fail[-1]]) if may_fail else set()
        assert assigned_before_failures(own, following) == expected
    assert assigned_before_failures({"a": 1}, {"Assign": {"b": 1}}) == set()


CLAUSES: list[list[Handler]] = [[], [], []]


def test_states_are_in_the_same_tries_where_the_clauses_are_the_same_lists():
    stacks = [
        picked for size in range(3) for picked in itertools.permutations(range(3), size)
    ]
    for one, other in itertools.product(stacks, repeat=2):
        first = tuple(CLAUSES[i] for i in one)
        second = tuple(CLAUSES[i] for i in other)
        assert same_tries(first, second) is (one == other)


def test_a_state_stays_in_the_tries_it_shares_with_what_it_takes():
    stacks = [
        picked for size in range(4) for picked in itertools.permutations(range(3), size)
    ]
    for one, other in itertools.product(stacks, repeat=2):
        for kind in ["Pass", "Choice", "Task", "Map"]:
            enclosing = {
                "into": tuple(CLAUSES[i] for i in one),
                "source": tuple(CLAUSES[i] for i in other),
            }
            before = dict(enclosing)
            found = narrow(enclosing, {"into": {"Type": kind}}, "into", "source")
            assert enclosing == before
            shared = 0
            while one[: shared + 1] == other[: shared + 1] and shared < len(one):
                shared += 1
            expected = one if kind in {"Task", "Map"} else one[:shared]
            assert same_tries(found["into"], tuple(CLAUSES[i] for i in expected))
            assert same_tries(found["source"], enclosing["source"])


CATCHERS = [
    {"ErrorEquals": [error], "Assign": {"a": value}, "Next": after_}
    for error, value, after_ in itertools.product(
        ["States.ALL", "States.QueryEvaluationError", "Declined"],
        [1, "{% $p %}"],
        ["x", "y"],
    )
]
LIVE = {"x": {"a", "b"}, "y": {"c"}}


def test_what_a_failure_leads_to_reads_is_seen_past_what_it_assigns():
    for picked in itertools.combinations(CATCHERS, 2):
        state: dict[str, object] = {"Type": "Task", "Catch": list(picked)}
        taken = [c for c in picked if c["ErrorEquals"] != ["Declined"]]
        after_ = set().union(*(LIVE[str(c["Next"])] for c in taken))
        assert excepted(state, LIVE) == after_ - {"a"}
        own = {"p"} if any(c["Assign"] == {"a": "{% $p %}"} for c in taken) else set()
        assert caught_reads(state, LIVE) == after_ | own
        for target, reads in LIVE.items():
            state["Next"] = target
            assert read_after(state, state, LIVE) == reads | (after_ - {"a"})
            for catcher in picked:
                found = read_after(state, catcher, LIVE)
                assert found == LIVE[str(catcher["Next"])]
    assert (
        excepted({"Type": "Task"}, LIVE)
        == caught_reads({"Type": "Task"}, LIVE)
        == set()
    )
    choice: dict[str, object] = {"Type": "Choice", "Default": "x"}
    assert read_after(choice, choice, LIVE) == LIVE["x"]


# Values read in place.


def test_a_value_is_shorter_where_its_text_is():
    values = [literal(1), literal("a long text"), expression("$x"), expression("$xy")]
    for one, other in itertools.product(values, repeat=2):
        sizes = [len(json.dumps(value.template)) for value in (one, other)]
        assert shorter(one, other) is (sizes[0] < sizes[1])


def test_a_value_binds_what_it_reads_first():
    x, y = expression("$p + 1", frozenset("p")), expression("$p * 2", frozenset("p"))
    for bindings in [{"x": x}, {"x": x, "y": y}, {"y": y, "x": x}]:
        codes = [f"${name} - 1" for name in bindings] + [
            " + ".join(f"${n}" for n in bindings)
        ]
        for code in codes:
            value = expression(code, frozenset(bindings))
            found = bound_in(value, bindings)
            held = {
                n: testing.evaluate(v.code, {"p": 5}, {}) for n, v in bindings.items()
            }
            assert testing.evaluate(found.code, {"p": 5}, {}) == testing.evaluate(
                code, held, {}
            )
            assert found.variables == {"p"}


def test_a_value_is_bound_once_where_that_is_shorter():
    long = expression("$states.context.Execution.Input.orders")
    for value, reads in itertools.product(
        [long, expression("$a"), literal("x" * 50)], range(1, 6)
    ):
        found = bound_once("v", value, reads)
        text = len(value.code)
        bound = len(f"($v := {value.code}; )") + 2 * reads
        assert found is (value.code.startswith("$") and bound < text * reads)


def test_composed_code_is_sure_only_where_every_part_is():
    flags_ = list(itertools.product([False, True], repeat=2))
    for (leaf_defined, leaf_total), (defined, total) in itertools.product(
        flags_, repeat=2
    ):
        failing = frozenset({frozenset({("q", 1)})})
        own = frozenset({frozenset({("w", 2)})})
        leaf = Expr(
            "$x",
            "{% $x %}",
            frozenset("x"),
            type=of(STRING),
            boolean=True,
            defined=leaf_defined,
            total=leaf_total,
            reads=frozenset({("x", 3), ("y", 9)}),
            defines=4,
            excepts=frozenset({("s", 0)}),
            fails=own,
        )
        value = Expr(
            "$y",
            "{% $y %}",
            frozenset("y"),
            defined=defined,
            total=total,
            reads=frozenset({("y", 5)}),
            fails=failing,
        )
        found = composed(leaf, "$y", [value])
        assert (found.code, found.type, found.boolean) == ("$y", of(STRING), True)
        assert found.defined is (leaf_defined and defined)
        assert found.total is (leaf_total and total and defined)
        # Only what the code still reads is noted.
        assert found.reads == {("y", 5), ("y", 9)}
        assert (found.defines, found.excepts) == (4, {("s", 0)})
        sure, leaf_sure = defined and total, leaf_defined and leaf_total
        assert found.fails == (set() if sure else failing) | (
            set() if leaf_sure else own
        )
        plain = composed("{% $x %}", "$y", [value], ["{% $y %}"], leaf)
        assert (plain.defined, plain.total, plain.type) == (False, False, None)
        assert plain.template == ["{% $y %}"]
        assert plain.reads == found.reads


def test_a_value_takes_the_place_of_a_field_as_its_assignment():
    leaf = Expr("$x", "{% $x %}", defines=4, excepts=frozenset({("s", 0)}))
    value = Expr("$y + 1", "{% $y + 1 %}", defines=7)
    found = in_place_of(leaf, value)
    assert isinstance(found, Expr)
    assert (found.code, found.defines, found.excepts) == ("$y + 1", 4, leaf.excepts)
    found = in_place_of("{% $x %}", value)
    assert isinstance(found, Expr) and found.defines is None
    for plain in [1, "a", None, [1]]:
        assert in_place_of(leaf, plain) is plain


def test_a_field_as_an_expression_gives_what_the_field_holds():
    for field in [1, "a", None, [1, "{% $x %}"], {"k": "{% $x + 1 %}"}]:
        found = as_expr(field)
        assert testing.evaluate(found.code, {"x": 2}, {}) == testing.value(
            field, {"x": 2}, {}
        )
    assert as_expr(VARIABLE) is VARIABLE


def test_a_number_is_no_boolean():
    for value in [0, 1.5, -1, True, False, None, "1"]:
        assert number(value) is (type(value) in {int, float})


def test_two_values_of_one_field_read_what_both_read():
    sets = [frozenset(), frozenset({("a", 1)}), frozenset({("a", 2), ("b", 1)})]
    for one, other in itertools.product(sets, repeat=2):
        mine = Expr("$a", "{% $a %}", reads=one)
        theirs = Expr("$a", "{% $a %}", reads=other)
        found = both_reads(mine, theirs)
        assert isinstance(found, Expr) and found.reads == one | other
        assert mine.reads == one and theirs.reads == other
        assert both_reads(mine, 1) is mine
        assert both_reads(1, theirs) == 1
        state = {"Assign": {"x": mine, "y": [1, mine]}, "Next": "n"}
        before = copy.deepcopy(state)
        whole = both_reads(
            state, {"Assign": {"x": theirs, "y": [1, theirs]}, "Next": "n"}
        )
        both_ = replace(mine, reads=one | other)
        assert whole == {"Assign": {"x": both_, "y": [1, both_]}, "Next": "n"}
        assert state == before


# One Assign after another, as (values, what then reads them).
NUMBERS = ["1", "$p", "$p + 1", "$q * $p"]
FIRST = [{"a": code} for code in NUMBERS]
FIRST += [{"a": one, "b": other} for one, other in itertools.product(NUMBERS, repeat=2)]
SECOND = [{"a": "$a + 1"}, {"c": "$a - $b"}, {"b": "$a"}, {"a": "$b", "b": "$a"}]
SECOND += [{"c": "7"}, {"p": "$a", "a": "$p"}, {"c": "$a * $a + $p"}]
HELD: dict[str, object] = {"p": 3, "q": 5, "a": 100, "b": 200, "c": 300}


def template(assign: dict[str, str]) -> dict[str, object]:
    found = {
        name: int(code) if code.isdigit() else f"{{% {code} %}}"
        for name, code in assign.items()
    }
    read = from_asl(found)
    assert isinstance(read, dict)
    return read


def assigning(assign: object, held: dict[str, object]) -> dict[str, object]:
    """What the variables hold after an Assign, which reads them from before."""
    found = testing.value(emitted(assign), held, {})
    assert isinstance(found, dict)
    return {**held, **found}


def test_an_assign_read_into_a_transition_gives_what_the_two_gave():
    for first, second in itertools.product(FIRST, SECOND):
        current, assign = template(first), template(second)
        found = read_into_transition(assign, current)
        assert isinstance(found, dict) and list(found) == list(assign)
        each = assigning(assign, assigning(current, HELD))
        assert assigning({**current, **found}, HELD) == each


def test_a_way_with_the_assignments_of_a_pass_gives_what_the_two_gave():
    for first, second in itertools.product(FIRST, SECOND):
        current, assign = template(first), template(second)
        each = assigning(assign, assigning(current, HELD))
        for holder in [{"Type": "Pass", "Assign": current, "Next": "p"}]:
            codes = expressions_in(assign)
            found = way_assign(holder, holder, assign, codes)
            # A value assigned again and read by the Pass may be undefined
            # there without failing, so the way does not hold the Pass.
            if found is not None:
                assert not isinstance(found, Reject)
                assert assigning(found, HELD) == each
            assert holder["Assign"] is current
        taken = way_assign({"Next": "p"}, {"Type": "Pass"}, assign, codes)
        assert emitted(taken) == emitted(assign)


def test_a_return_that_reads_what_a_state_assigns_gives_what_it_gave():
    for first in FIRST:
        assign = template(first)
        for code in ["$a", "$a + $b", "[$a, $p]", "$p", "$a * $a"]:
            output = from_asl(f"{{% {code} %}}")
            state: dict[str, object] = {"Type": "Task", "Assign": assign}
            codes = expressions_in({"Output": output})
            expected = testing.evaluate(code, assigning(assign, HELD), {})
            assert ends_as_it_returns(state, output, codes) is None
            found = read_assigned(state, output, codes)
            assert not isinstance(found, Reject)
            assert testing.value(emitted(found), HELD, {}) == expected


def test_a_return_that_cannot_be_read_in_a_state_stays_out():
    random_ = {"Type": "Task", "Assign": template({"a": "$random()"})}
    plain = {"Type": "Task", "Assign": template({"a": "$p"})}
    for state, code, reason in [
        (random_, "$a", Reject.CHANGES_EVALUATION_COUNT),
        (plain, "($p := 1; $a + $p)", Reject.NAME_CAPTURE),
    ]:
        output = from_asl(f"{{% {code} %}}")
        codes = expressions_in({"Output": output})
        assert read_assigned(state, output, codes) is reason
    # The state's own $states is not the return's, and its Catch would take
    # a failure of the return.
    caught = {**plain, "Catch": [{"ErrorEquals": ["States.ALL"], "Next": "x"}]}
    for state, code, reason in [
        (plain, "$states.input", Reject.STATE_CONTEXT_CHANGES),
        (plain, "$eval('1')", Reject.DEPENDENCIES_UNKNOWN),
        (caught, "1/$a", Reject.HANDLER_TAKES_FAILURE),
    ]:
        output = from_asl(f"{{% {code} %}}")
        assert ends_as_it_returns(state, output, [code]) is reason


@pytest.mark.parametrize(
    "way, then, taken",
    [
        # Nothing reads the way's value once the Pass assigns t again.
        ("10 / $d", "5", {"t": 5}),
        # The new value evaluates the way's in its place.
        ("$random()", "$t + 1", {"t": "{% ($random()) + 1 %}"}),
        # Read twice, it would be drawn twice.
        ("$random()", "[$t, $t]", Reject.CHANGES_EVALUATION_COUNT),
        # Undefined, it would pass through $type() where the way fails.
        ("$states.context.Execution.Input.t", "$type($t)", None),
        # A string that spells the name keeps the Pass.
        ("$random()", "$t & '$t'", Reject.NAME_CAPTURE),
    ],
)
def test_a_way_evaluates_a_value_as_often_as_before(way, then, taken):
    value = expression(way, defined="$states" not in way)
    holder = {"Type": "Pass", "Assign": {"t": value}, "Next": "p"}
    assign = template({"t": then})
    found = way_assign(holder, holder, assign, expressions_in(assign))
    assert emitted(found) == taken


def test_a_way_whose_failure_is_caught_holds_only_what_cannot_fail():
    for kind, errors in itertools.product(
        ["Task", "Parallel", "Map"], ["States.ALL", "Declined"]
    ):
        holder: dict[str, object] = {"Type": kind, "Next": "p"}
        holder["Catch"] = [{"ErrorEquals": [errors], "Next": "x"}]
        assign = template({"t": "10 / $d"})
        found = way_assign(holder, holder, assign, expressions_in(assign))
        if errors == "States.ALL":
            assert found is Reject.HANDLER_TAKES_FAILURE
        else:
            assert emitted(found) == emitted(assign)
        assert way_assign(holder, holder, {"t": 1}, []) == {"t": 1}


@pytest.mark.parametrize("part", ["$states.result", "$states.errorOutput"])
def test_a_way_reads_its_own_part_of_states(part):
    assign, current = template({"m": "$t.n"}), template({"t": part})
    owner: dict[str, object] = {"Type": "Pass"}
    holder: dict[str, object] = {"Assign": current, "Next": "p"}
    found = way_assign(holder, owner, assign, expressions_in(assign))
    assert emitted(found) == {"t": f"{{% {part} %}}", "m": f"{{% {part}.n %}}"}


@pytest.mark.parametrize("part", ["$states.result", "$states.errorOutput"])
def test_a_transition_reads_its_own_part_of_states(part):
    found = read_into_transition(template({"n": "$r.n"}), template({"r": part}))
    assert emitted(found) == {"n": f"{{% {part}.n %}}"}


def test_a_transition_reads_a_random_value_once():
    drawn = template({"n": "$random()"})
    found = read_into_transition(template({"n": "$n + 1"}), drawn)
    assert emitted(found) == {"n": "{% ($random()) + 1 %}"}
    for assign, reason in [
        ({"m": "$n + 1"}, Reject.CHANGES_EVALUATION_COUNT),
        ({"n": "[$n, $n]"}, Reject.CHANGES_EVALUATION_COUNT),
        ({"n": "'$n' & $n"}, Reject.NAME_CAPTURE),
    ]:
        assert read_into_transition(template(assign), drawn) is reason


def test_a_choice_that_reads_values_in_place_goes_where_it_went():
    tests = ["$a > 3", "$a = $b", "$p < $a", "$b > 0 and $a > 0", "$q = 5"]
    for first, (one, other) in itertools.product(
        FIRST, itertools.permutations(tests, 2)
    ):
        values = template(first)
        choice = {
            "Type": "Choice",
            "Choices": [
                {
                    "Condition": f"{{% {one} %}}",
                    "Assign": {"c": "{% $a %}"},
                    "Next": "x",
                },
                {"Condition": f"{{% {other} %}}", "Next": "y"},
            ],
            "Assign": {"c": "{% $b + 1 %}"},
            "Default": "z",
        }
        held = assigning(values, HELD)
        found = read_as_values(from_asl(choice), values)
        assert isinstance(found, tuple)
        rules, default, own = found
        assert default == "z"
        for rule, given in zip(rules, choice["Choices"], strict=True):
            for key in given.keys() - {"Next"}:
                assert testing.value(emitted(rule[key]), HELD, {}) == testing.value(
                    given[key], held, {}
                )
        assert testing.value(emitted(own), HELD, {}) == {"c": held["b"] + 1}


@pytest.mark.parametrize(
    "condition, values, reason",
    [
        # What names its state, changes on evaluation, or binds a name read.
        (
            "$states.context.State.Name = 'x' and $a",
            {"a": "$x"},
            Reject.STATE_NAME_READ,
        ),
        ("$a > 1", {"a": "$random()"}, Reject.CHANGES_EVALUATION_COUNT),
        ("($a := 1; $a > $b)", {"a": "$x", "b": "$y"}, Reject.NAME_CAPTURE),
    ],
)
def test_a_choice_that_would_read_a_value_otherwise_is_left(condition, values, reason):
    rule = {"Condition": f"{{% {condition} %}}", "Next": "n"}
    rule |= {"Assign": {"c": "{% $a %}"}}
    choice = from_asl({"Type": "Choice", "Choices": [rule], "Default": "d"})
    assert isinstance(choice, dict)
    assert read_as_values(choice, template(values)) is reason


def test_a_random_value_goes_in_a_choice_that_reads_it_once_on_each_way():
    """The rule assigns a and may read it in its test or its Assign; the
    Default may assign it again."""
    values = template({"a": "$random()"})
    used = {"a": "$random()"}
    for in_test, in_assign, rule_again, own_again in itertools.product(
        [False, True], repeat=4
    ):
        rule: dict[str, object] = {
            "Condition": f"{{% {'$a' if in_test else '$i'} > 1 %}}"
        }
        read = "$a + 1" if in_assign else "1"
        rule["Assign"] = template({"a" if rule_again else "c": read})
        choice: dict[str, object] = {
            "Type": "Choice",
            "Choices": [rule],
            "Default": "d",
        }
        if own_again:
            choice["Assign"] = {"a": 1}
        # Each way evaluates it once, itself or in the transition's Assign,
        # which keeps it where the way does not assign it again.
        on_rule = in_test + in_assign + (not rule_again)
        on_default = in_test + (not own_again)
        reason = evaluated_on_each_way(choice, values, used)
        assert (reason is None) is (on_rule <= 1 and on_default <= 1)


CALLING = ["$a", "$a + $b", "$a * $a", "$p", "7", "[$a, $q]"]


def test_what_follows_a_call_reads_in_it_as_it_read_after_it():
    for first, one, kind in itertools.product(FIRST, CALLING, ["Pass", "Succeed"]):
        task: dict[str, object] = {"Type": "Task", "Assign": template(first)}
        fields = {
            "Pass": {"Comment": "$a", "Assign": template({"c": one}), "Next": "n"},
            "Succeed": {"Output": template({"c": one})["c"]},
        }
        following: dict[str, object] = {"Type": kind, **fields[kind]}
        found = read_after_a_call(task, following)
        assert isinstance(found, dict) and list(found) == list(following)
        held = assigning(template(first), HELD)
        for key, given in following.items():
            if key in {"Assign", "Output"}:
                assert testing.value(emitted(found[key]), HELD, {}) == testing.value(
                    emitted(given), held, {}
                )
            else:
                assert found[key] == given


@pytest.mark.parametrize(
    "assigned, code, reason",
    [
        ("1", "$states.input", Reject.STATE_CONTEXT_CHANGES),
        ("$q + 1", "($q := 2; $a + $q)", Reject.NAME_CAPTURE),
        # The state's Assign evaluates it as well.
        ("$random()", "$a", Reject.CHANGES_EVALUATION_COUNT),
    ],
)
def test_what_would_read_otherwise_in_a_call_stays_after_it(assigned, code, reason):
    task: dict[str, object] = {"Type": "Task", "Assign": template({"a": assigned})}
    following = from_asl({"Type": "Succeed", "Output": f"{{% {code} %}}"})
    assert isinstance(following, dict)
    assert read_after_a_call(task, following) is reason


def test_a_pass_and_the_return_after_it_give_what_the_one_return_gives():
    for first, one in itertools.product(FIRST, CALLING):
        state: dict[str, object] = {"Type": "Pass", "Assign": template(first)}
        ending = from_asl({"Type": "Succeed", "Output": f"{{% {one} %}}"})
        assert isinstance(ending, dict)
        found = returned(state, ending)
        # A value that may be undefined is one the return fails with, not one
        # it does not read, or an array leaves out.
        if any(
            code != "1" and (f"${name}" not in one or one.startswith("["))
            for name, code in first.items()
        ):
            assert found is Reject.DROPS_FAILURE
            continue
        assert isinstance(found, dict)
        assert list(found) == ["Type", "Output"]
        held = assigning(template(first), HELD)
        assert testing.value(emitted(found["Output"]), HELD, {}) == testing.value(
            emitted(ending["Output"]), held, {}
        )


def test_a_return_in_place_of_a_pass_has_the_comments_of_both():
    for one, other in itertools.product([None, "one"], [None, "other"]):
        state: dict[str, object] = {"Type": "Pass", "Assign": {"a": 1}, "Comment": one}
        ending: dict[str, object] = {"Type": "Succeed", "Output": 2, "Comment": other}
        found = returned(state, ending)
        assert isinstance(found, dict)
        text = "\n".join(part for part in [one, other] if part)
        assert found.get("Comment") == (text or None)
        assert ("Comment" in found) == bool(text)


@pytest.mark.parametrize(
    "assigned, code, reason",
    [
        ("1", "$states.context.State.Name", Reject.STATE_NAME_READ),
        ("$states.context.State.EnteredTime", "$a", Reject.STATE_CONTEXT_CHANGES),
        ("$random()", "[$a, $a]", Reject.CHANGES_EVALUATION_COUNT),
        ("1", "$a & '$a'", Reject.NAME_CAPTURE),
        ("1 / $d", "$p ? $a : 1", Reject.DROPS_FAILURE),
    ],
)
def test_a_return_that_would_give_otherwise_stays_after_its_pass(
    assigned, code, reason
):
    state: dict[str, object] = {"Type": "Pass", "Assign": template({"a": assigned})}
    ending = from_asl({"Type": "Succeed", "Output": f"{{% {code} %}}"})
    assert isinstance(ending, dict)
    assert returned(state, ending) is reason


def starting_with(
    assign: dict[str, object], second: dict[str, object], **others: dict[str, object]
) -> dict[str, object]:
    """A machine whose first state is a Pass that assigns assign, then second."""
    states = {
        "start": {"Type": "Pass", "Assign": assign, "Next": "second"},
        "second": second,
        **others,
    }
    read = from_asl({"StartAt": "start", "States": states})
    assert isinstance(read, dict)
    return read


def test_the_values_of_a_start_go_where_the_next_state_can_assign_them():
    end: dict[str, object] = {"Type": "Succeed", "Output": 1}
    written: dict[str, object] = {"a": 1, "b": "text"}
    failing: dict[str, object] = {"a": f"{{% {INPUT}.n %}}"}
    caught = {"Catch": [{"ErrorEquals": ["States.ALL"], "Next": "end"}]}
    rule = {"Condition": True, "Next": "end"}
    # Each state, with the parts of it that assign, and what a value that may
    # fail gives: the parts too, a refusal, or nothing said.
    seconds: list[tuple[dict[str, object], int, object]] = [
        ({"Type": "Choice", "Choices": [rule, rule], "Default": "end"}, 3, tuple),
        ({"Type": "Wait", "Seconds": 1, "Next": "end"}, 1, tuple),
        ({"Type": "Task", "Next": "end"}, 1, tuple),
        ({"Type": "Task", "Next": "end", **caught}, 2, Reject.HANDLER_TAKES_FAILURE),
        ({"Type": "Parallel", "Branches": [], "Next": "end"}, 1, None),
        ({"Type": "Map", "ItemProcessor": {}, "Next": "end", **caught}, 2, None),
        (end, 0, None),
        ({"Type": "Fail", "Error": "x"}, 0, None),
    ]
    for (second, parts, otherwise), assign in itertools.product(
        seconds, [written, failing]
    ):
        definition = starting_with(assign, second, end=end)
        before = snapshot(definition)
        found = start_values(definition)
        assert snapshot(definition) == before
        if assign is failing and otherwise is not tuple:
            assert found is otherwise
            continue
        assert isinstance(found, tuple)
        values, kept = found
        assert list(values) == list(kept) == list(assign)
        assert all(held == list(range(parts)) for held in kept.values())
        for name, value in values.items():
            states = {"context": {"Execution": {"Input": {"n": 4}}}}
            given = testing.value(emitted(assign[name]), {}, states)
            assert testing.evaluate(value.code, {}, states) == given


def test_a_start_that_is_led_back_to_or_shares_its_next_state_stays():
    wait: dict[str, object] = {"Type": "Wait", "Seconds": 1, "Next": "end"}
    end: dict[str, object] = {"Type": "Succeed", "Output": 1}
    again: dict[str, object] = {"Type": "Wait", "Seconds": 1, "Next": "start"}
    other: dict[str, object] = {"Type": "Wait", "Seconds": 1, "Next": "second"}
    for definition in [
        starting_with({"a": 1}, again),
        starting_with({"a": 1}, wait, end=end, other=other),
        starting_with({}, wait, end=end),
        starting_with({"a": "{% $eval('1') %}"}, wait, end=end),
        {"StartAt": "end", "States": {"end": end}},
    ]:
        assert start_values(definition) is None


@pytest.mark.parametrize(
    "value, seconds, reason",
    [
        ("$states.context.State.Name", "1", Reject.STATE_CONTEXT_CHANGES),
        ("1", "($a := 2; $a)", Reject.NAME_CAPTURE),
        ("$random()", "$a + $a", Reject.CHANGES_EVALUATION_COUNT),
    ],
)
def test_a_start_whose_values_would_be_others_stays(value, seconds, reason):
    wait: dict[str, object] = {"Type": "Wait", "Seconds": f"{{% {seconds} %}}"}
    wait["Next"] = "end"
    end: dict[str, object] = {"Type": "Succeed", "Output": 1}
    definition = starting_with({"a": f"{{% {value} %}}"}, wait, end=end)
    assert start_values(definition) is reason


# The reads the passes are checked by.


def test_the_reads_noted_are_those_of_the_assignments_on_a_path():
    """Each path of a machine from its start, with the assignment each
    variable last had on it."""
    for seed in range(120):
        given = from_asl(machine(seed))
        assert isinstance(given, dict)
        read = note_reads(given)
        states = read["States"]
        assert isinstance(states, dict)
        entry = reaching(read)
        seen: dict[str, set[tuple[str, int]]] = {}
        pending = [("start", dict.fromkeys("abcn", INITIAL))]
        taken = set()
        while pending:
            name, held = pending.pop()
            key = (name, tuple(held.items()))
            if key in taken:
                continue
            taken.add(key)
            seen.setdefault(name, set()).update(held.items())
            state = states[name]
            ways = [*state.get("Choices", []), *state.get("Catch", []), state]
            for way in ways:
                target = way.get("Next") or way.get("Default")
                if target:
                    made = {k: v.defines for k, v in way.get("Assign", {}).items()}
                    pending.append((target, {**held, **made}))
        assert entry.keys() == seen.keys()
        for name, pairs in seen.items():
            for variable in "abcn":
                reach = {n for v, n in pairs if v == variable}
                assert reaching_of(entry[name], variable) == reach
        assert misread(read) == []


def test_an_expression_is_noted_with_what_reaches_it():
    for seed in range(60):
        given = from_asl(machine(seed))
        assert isinstance(given, dict)
        before = copy.deepcopy(given)
        read = note_reads(given)
        assert given == before
        assert emitted(read) == emitted(given)
        entry = reaching(read)
        for name, state in scope_states(read).items():

            def noted(value: Expr, at: Reaching = entry[name]) -> Expr:
                for variable in value.variables:
                    pairs = {n for v, n in value.reads if v == variable}
                    assert pairs == reaching_of(at, variable)
                return value

            each_expression(state, noted)


def test_an_assignment_without_its_number_is_unknown():
    for value in [1, expression("$x"), Expr("$x", "{% $x %}", defines=3)]:
        states = {
            "a": {"Type": "Pass", "Assign": {"v": value}, "Next": "b"},
            "b": {"Type": "Succeed"},
        }
        found = reaching({"StartAt": "a", "States": states})
        given = value.defines if isinstance(value, Expr) else None
        assert found["b"] == {"v": {UNKNOWN if given is None else given}}
        assert found["a"] == {}
        assert reaching_of(found["b"], "w") == {INITIAL}


def test_a_change_is_made_to_each_expression_of_the_scope():
    x = expression("$x")
    whole = replace_template(x, {"k": [x, 1]})
    node = {
        "Comment": x,
        "Branches": [x],
        "ItemProcessor": {"a": x},
        "Assign": {"v": whole, "w": [x, "t"]},
    }
    found = each_expression(
        node, lambda value: replace_template(value, value.template, 7)
    )
    assert isinstance(found, dict)
    for name in ["Comment", "Branches", "ItemProcessor"]:
        assert found[name] is node[name]
    changed = found["Assign"]
    assert changed["v"].defines == changed["w"][0].defines == 7
    assert changed["v"].template["k"][0].defines == 7
    assert x.defines is None


def replace_template(value: Expr, held: object, defines: int | None = None) -> Expr:
    return Expr(value.code, held, value.variables, defines=defines)


def joining(first: object, then: object) -> dict:
    """a = first, then b = then in a Task whose Catch leads to a return of a,
    then a return of b, as the statements build them."""
    states = {
        "a": {"Type": "Pass", "Assign": {"a": first}, "Next": "b"},
        "b": {
            "Type": "Task",
            "Assign": {"b": then},
            "Catch": [{"ErrorEquals": ["States.ALL"], "Next": "caught"}],
            "Next": "r",
        },
        "caught": {"Type": "Succeed", "Output": "{% $a %}"},
        "r": {"Type": "Succeed", "Output": "{% $b %}"},
    }
    read = from_asl({"StartAt": "a", "States": states})
    assert isinstance(read, dict)
    return note_reads(read)


def join_the_task(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """A wrong pass: a is assigned in the Task, whose own values read it from
    before the state, as does the except clause where one of them fails."""
    states = dict(draft.states)
    joined = {**assigns(states.pop("a")), **assigns(states["b"])}
    states["b"] = {**states["b"], "Assign": joined}
    return replace(draft, start="b", states=states), []


VALUES = ["{% $a %}", "{% 1 / $z %}", "{% $a / $z %}", 1]


def test_a_pass_that_moves_an_assignment_past_a_read_is_reported():
    for first, then in itertools.product([1, "{% $z %}"], VALUES):
        definition = joining(first, then)
        assert misread(definition) == []
        joined, _ = join_the_task(drafted(definition))
        found = misread(joined.definition())
        read = "$a" in str(then)
        assert (
            any(line.startswith("b: $") and "reads a of [0]" in line for line in found)
            is read
        )
        # Where the value fails, Python has assigned a.
        fails = then != 1
        assert (
            any("the except clause reads a of [0]" in line for line in found) is fails
        )


def test_the_except_clause_is_compared_where_a_value_may_fail():
    """a held assignment 1 where the value fails in Python, and the state is
    entered with another or the same."""
    noted = frozenset({frozenset({("a", 1)})})
    for entered, errors, sure in itertools.product(
        [0, 1, UNKNOWN], ["States.ALL", "Declined"], [False, True]
    ):
        value = Expr("$v", "{% $v %}", defined=sure, total=sure, fails=noted)
        for assigns_, excepts in [({}, False), ({"a": True}, True)]:
            state = {
                "Type": "Task",
                "Assign": {"b": value},
                "Catch": [
                    {
                        "ErrorEquals": [errors],
                        "Assign": {
                            name: Expr("2", 2, defines=9, excepts=frozenset({("s", 0)}))
                            for name in assigns_
                        },
                        "Next": "x",
                    }
                ],
            }
            found = miscaught("s", state, {"a": frozenset({entered})}, {"x": {"a"}})
            wrong = entered == 0 and errors == "States.ALL" and not sure and not excepts
            assert bool(found) is wrong


def test_a_value_is_after_the_failures_noted_on_it():
    noted = [("s", 0), ("s", 1), ("t", 0)]
    for size in range(4):
        for picked in itertools.combinations(noted, size):
            value = Expr("1", 1, excepts=frozenset(picked))
            assert [c for c in noted if after(value, c)] == list(picked)


def nothing(draft: Draft) -> tuple[Draft, list[Refusal]]:
    return draft, []


def test_a_checked_round_names_the_pass_that_misreads():
    for passes in itertools.product([nothing, join_the_task], repeat=1):
        for before, behind in itertools.product(range(2), repeat=2):
            line = [nothing] * before + list(passes) + [nothing] * behind
            draft = drafted(joining(1, "{% $a %}"))
            if passes == (nothing,):
                assert run_round(draft, line, 3, True) == draft
                continue
            with pytest.raises(AssertionError) as failure:
                run_round(draft, line, 3, True)
            lines = str(failure.value).splitlines()
            assert lines[0] == "join_the_task in round 3:"
            assert "changed:" in lines and "StartAt: a -> b" in lines
            assert run_round(draft, line, 3, False).start == "b"


def test_the_changes_of_a_pass_are_the_start_then_the_states():
    one, other = {"Type": "Pass"}, {"Type": "Succeed"}
    for start, end in itertools.product("ab", repeat=2):
        for state in [one, other]:
            found = changes_of(Draft(start, {"a": one}), Draft(end, {"a": state}))
            moved = [f"StartAt: {start} -> {end}"] if start != end else []
            assert found[: len(moved)] == moved
            assert len(found) == len(moved) + (0 if state is one else 2)


@pytest.mark.parametrize("move, logged", [(nothing, False), (join_the_task, True)])
def test_a_pass_is_logged_at_debug_where_it_changes_a_definition(caplog, move, logged):
    for level in [logging.INFO, logging.DEBUG]:
        caplog.clear()
        with caplog.at_level(level, logger="sfnx.passes"):
            found = traced(move, drafted(joining(1, "{% $a %}")))
        assert found.start == ("b" if logged else "a")
        shown = logged and level == logging.DEBUG
        assert [r.getMessage().split("\n")[0] for r in caplog.records] == (
            ["join_the_task"] if shown else []
        )


def test_a_refusal_is_noted_with_its_kind(caplog):
    caplog.set_level(logging.DEBUG, "sfnx.legality")
    assert not refused(None, "nowhere")
    assert caplog.text == ""
    for reason in Reject:
        assert reason.kind in {PROOF, BLANKET}
        assert refused(reason, "here")
        assert f"here: {reason.name} ({reason.kind})" in caplog.text


# Scopes in scopes.


def nested(depth: int, names: list[str]) -> dict[str, object]:
    """A scope of one state, with a scope in each of its branches and its
    processor, depth deep; names takes the name of each."""
    name = f"s{len(names)}"
    names.append(name)
    state: dict[str, object] = {"Type": "Pass"}
    if depth:
        state["Branches"] = [nested(depth - 1, names), nested(depth - 1, names)]
        state["ItemProcessor"] = nested(depth - 1, names)
    return {"StartAt": name, "States": {name: state}}


def test_every_scope_is_found_at_any_depth():
    for depth in range(4):
        names: list[str] = []
        whole = nested(depth, names)
        found = list(machines_in(whole))
        assert found[0] is whole
        assert [scope["StartAt"] for scope in found] == names


def test_a_change_is_made_to_every_scope_at_any_depth():
    for depth in range(4):
        names: list[str] = []
        whole = nested(depth, names)
        before = copy.deepcopy(whole)
        found = each_scope(whole, lambda scope: {**scope, "seen": scope["StartAt"]})
        assert whole == before
        assert [scope.pop("seen") for scope in machines_in(found)] == names
        assert found == whole


def test_the_states_of_a_scope_are_its_own():
    scope = nested(1, [])
    assert scope_states(scope) is scope["States"]


def test_the_states_that_remain_close_the_gaps_of_their_serials():
    """x, x_2 and x_3 were taken in this order; the passes left some."""
    taken = dict.fromkeys(["x", "x_2", "x_3"], ("x", ""))
    for size in range(1, 4):
        for left in itertools.combinations(taken, size):
            for reads in ["1", "$states.context.State.Name", "$eval('1')"]:
                states = {
                    name: {"Type": "Pass", "Next": after_}
                    for name, after_ in itertools.pairwise([*left, "end"])
                }
                states["end"] = {"Type": "Succeed", "Output": f"{{% {reads} %}}"}
                definition: dict[str, object] = {"StartAt": left[0], "States": states}
                before = copy.deepcopy(definition)
                found = rename_states(definition, taken)
                assert definition == before
                new = list(taken)[:size] if reads == "1" else list(left)
                assert found["StartAt"] == new[0]
                assert list(scope_states(found)) == [*new, "end"]
                order = [s["Next"] for s in list(scope_states(found).values())[:-1]]
                assert order == [*new[1:], "end"]


def test_each_map_marks_its_own_reads():
    marks = [marking() for _ in range(5)]
    assert len(set(marks)) == 5
    for one, other in itertools.product(marks, repeat=2):
        for value in [f"{{% ${one}item %}}", [{"k": f"{{% 1 + ${one}x %}}"}]]:
            assert marked(value, other) is (one == other)
            assert marked(expression(f"${one}item"), other) is (one == other)
        assert marked(f"{one}item", one) is False


START_FIELDS = ["Arguments", "Assign", "Output", "Catch", "Choices", "Items"]


def test_a_mark_is_read_at_the_start_only_in_the_fields_that_read_the_input():
    mark = marking()
    read = f"{{% ${mark}item %}}"
    for field in [*START_FIELDS, "Seconds", "TimeoutSeconds", "ItemSelector"]:
        for at in ["first", "later"]:
            states: dict[str, dict[str, object]] = {"first": {}, "later": {}}
            states[at][field] = {"k": [read]}
            scope: dict[str, object] = {"StartAt": "first", "States": states}
            good = at == "first" and field in START_FIELDS
            assert reads_at_start(scope, mark) is good
            assert reads_at_start(scope, marking()) is True
            # A branch of a first Parallel reads the same input.
            for outer in ["first", "later"]:
                around: dict[str, dict[str, object]] = {"first": {}, "later": {}}
                around[outer]["Branches"] = [
                    {"StartAt": "q", "States": {"q": {}}},
                    scope,
                ]
                whole: dict[str, object] = {"StartAt": "first", "States": around}
                assert reads_at_start(whole, mark) is (good and outer == "first")


def test_a_marked_read_placed_reads_the_input():
    mark = marking()
    item = {"id": 4, "a b": 5}
    held = {f"{mark}item": item, f"{mark}n": 2, "x": 3}
    codes = [f"${mark}item.id", f"${mark}n + $x", f"${mark}n * ${mark}n", "$x"]
    for one, other in itertools.product(codes, repeat=2):
        value = {"A": f"{{% {one} %}}", "B": [f"{{% {other} %}}", 1, "text"]}
        states = {"input": {"item": item, "n": 2}}
        expected = testing.value(value, held, {})
        for given in [value, from_asl(value)]:
            found = placed(given, mark)
            assert marked(found, mark) is False
            assert testing.value(emitted(found), {"x": 3}, states) == expected


def test_the_comments_of_a_state_are_those_there_are_in_order():
    for remarks in itertools.product([None, "", "one", "two\nlines"], repeat=3):
        found = joined_remarks(remarks)
        assert (found or "").splitlines() == [
            line for remark in remarks for line in (remark or "").splitlines()
        ]
        assert found != ""


STATE_NAMES = {"task": "sfnx.task", "wait": "sfnx.wait", "s": "sfnx", "json": "json"}
# Values, and whether evaluating each itself makes a state.
CALLS = {
    "task('r')": True,
    "s.parallel(f)": True,
    "wait(3)": True,
    "s.wait(3)": True,
    "json.loads(x)": False,
    "f(task)": False,
    "[task('r')]": False,
    "task": False,
    "'task()'": False,
}


def test_a_call_makes_a_state_by_what_its_name_was_imported_as():
    for code, makes in CALLS.items():
        assert calls_state(parsed(code), STATE_NAMES) is makes
        # Without the imports, the names are the program's own.
        assert calls_state(parsed(code), {}) is False


def test_a_comment_may_name_any_statement_but_those_that_leave_nothing_to_name():
    for code, makes in CALLS.items():
        assert can_be_named(body(code)[0], STATE_NAMES) is makes
        # A value that is kept has an assignment or an end to name.
        for held in ("x = {}", "return {}", "if {}: pass", "while {}: pass"):
            assert can_be_named(body(held.format(code))[0], STATE_NAMES)
    assert can_be_named(body("xs.append(1)")[0], STATE_NAMES)
    for code in ("pass", "import os", "global x", "def g(): return 1", "xs.pop()"):
        assert not can_be_named(body(code)[0], STATE_NAMES)
    # What a try makes is made by the statements in it.
    assert not can_be_named(body("try: x = 1\nexcept E: pass")[0], STATE_NAMES)


def test_only_a_string_on_a_line_of_its_own_is_text():
    for text in ("'a'", '"""a\nb"""', "''"):
        assert is_text(body(text)[0])
        for other in (f"x = {text}", f"({text},)", f"{text}.upper()", f"return {text}"):
            assert not is_text(body(other)[0])
    for other in ("1", "None", "b'a'", "f'a'", "x"):
        assert not is_text(body(other)[0])


def test_a_function_is_called_directly_where_its_value_is_the_statements():
    for name, taken in itertools.product("fg", ["", "[0]", "['k'][0]"]):
        call = f"{name}(1)"
        for shape in ("{}", "x = {}", "x: int = {}", "return {}", "d['k'] = {}"):
            found = called_directly(body(shape.format(call + taken))[0], {"f", "h"})
            if name == "g":
                assert found is None
            else:
                assert found is not None
                assert ast.unparse(found) == call
        for shape in ("x = y = {}", "x += {}", "x = [{}]", "x = -{}", "if {}: pass"):
            assert called_directly(body(shape.format(call + taken))[0], {"f"}) is None
    for code in ("f", "f[0]", "a.f(1)", "x: int", "return", "x = f", "f(1)(2)"):
        assert called_directly(body(code)[0], {"f"}) is None


def test_a_direct_call_runs_the_function_defined_nearest():
    mine, theirs = function("def f(x): return 1"), function("def f(x): return 2")
    for here, partial, running in itertools.product(
        [{}, {"f": mine}], [set(), {"f"}, {"g"}], [[], ["f"], ["g", "f"], ["g"]]
    ):
        find = functools.partial(
            called_function,
            called("f(1)"),
            here,
            {"f": theirs},
            partial,
            running,
            {"x"},
        )
        # One defined on some paths only is found once it is defined here.
        if "f" in partial and not here:
            rejects(find, "every path")
        elif "f" in running:
            rejects(find, "calls itself")
        else:
            assert find() is (mine if here else theirs)


def test_a_function_of_the_module_reads_no_name_that_is_a_variable_here():
    for read, variables in itertools.product(["rate", "x", "1"], [set(), {"rate"}]):
        read_by = function(f"def f(x): return x + {read}")
        given = [called("f(1)"), {}, {"f": read_by}, set(), [], variables]
        find = functools.partial(called_function, *given)
        if read in variables:
            rejects(find, "reads rate of the module")
        else:
            assert find() is read_by
        # One defined here reads the variables here, as it means to.
        given[1:3] = [{"f": read_by}, {}]
        assert called_function(*given) is read_by


def test_a_function_is_passed_by_name_and_says_where_it_is_from():
    mine, theirs = function("def f(x): return 1"), function("def f(x): return 2")
    for here, around, partial in itertools.product(
        [{}, {"f": mine}], [{}, {"f": theirs}], [set(), {"f"}, {"g"}]
    ):
        find = functools.partial(
            passed_function, parsed("f"), "parallel", here, around, partial
        )
        if here:
            assert find() == (mine, True)
        elif "f" in partial:
            rejects(find, "every path")
        elif around:
            assert find() == (theirs, False)
        else:
            rejects(find, "not a function defined here")
        for other in ("f(1)", "lambda x: x", "m.f", "'f'"):
            node = parsed(other)
            rejects(
                functools.partial(
                    passed_function, node, "parallel", here, around, partial
                ),
                "parallel(charge, ...)",
            )


def test_a_passed_function_has_plain_parameters_and_no_decorator():
    ways = {
        "def f(): pass": None,
        "def f(x, y: int): pass": None,
        "def f(x, /): pass": "plain parameters",
        "def f(*xs): pass": "plain parameters",
        "def f(*, x): pass": "plain parameters",
        "def f(**xs): pass": "plain parameters",
        "def f(x=1): pass": "plain parameters",
        "@cache\ndef f(x): pass": "no decorators",
    }
    for (code, reason), local in itertools.product(ways.items(), [True, False]):
        read = function(code)
        here, around = ({"f": read}, {}) if local else ({}, {"f": read})
        find = functools.partial(
            passed_function, parsed("f"), "inline_map", here, around, set()
        )
        if reason is None:
            assert find() == (read, local)
        else:
            rejects(find, reason)


def test_a_key_is_changed_as_a_copy_holds_it_in_python():
    held = {"a": {"b": {"c": 1}, "d": 2}, "b": {"a": {}, "b": {}}, "c": 3}
    for depth in range(1, 4):
        for keys in itertools.product("abc", repeat=depth):
            code = "".join(f"[{key!r}]" for key in keys)
            statement = body(f"d{code} = 7")[0]
            assert isinstance(statement, ast.Assign)
            [target] = statement.targets
            assert isinstance(target, ast.Subscript)
            name, whole = changed_copy(target, statement.value)
            assert name.id == "d"
            try:
                expected = ran(f"d{code} = 7", d=held)
            except (KeyError, TypeError):
                continue
            assert ran(f"d = {ast.unparse(whole)}", d=held) == expected


def test_only_keys_written_as_strings_under_a_name_are_changed():
    for code in ("d[0]", "d[k]", "d['a'][0]", "d[0]['a']", "f()['a']", "d.x['a']"):
        target = parsed(code)
        assert isinstance(target, ast.Subscript)
        rejects(
            functools.partial(changed_copy, target, parsed("1")),
            "not changed in place",
        )


def test_names_are_unpacked_in_order_and_each_once():
    for size in range(4):
        for parts in itertools.product(["a", "b", "c", "d[0]", "*e"], repeat=size):
            target = parsed(f"({''.join(part + ',' for part in parts)})")
            assert isinstance(target, ast.Tuple)
            find = functools.partial(names_unpacked, target)
            if not parts:
                rejects(find, "at least one name")
            elif {"d[0]", "*e"} & {*parts}:
                rejects(find, "variable names")
            elif len({*parts}) < size:
                rejects(find, "different names")
            else:
                assert [name.id for name in find()] == [*parts]


def test_values_are_unpacked_one_a_name_or_from_one_value():
    for size, count in itertools.product(range(4), range(1, 4)):
        items = "".join(f"{at}," for at in range(size))
        for code in (f"({items})", f"[{items}]"):
            find = functools.partial(values_unpacked, parsed(code), count)
            if size == count:
                found = find()
                assert found is not None
                assert [ast.unparse(value) for value in found] == [
                    str(at) for at in range(size)
                ]
            else:
                rejects(find, f"{count} names take {count} values")
        for one in ("xs", "f(1, 2)", "{1, 2}", "(1, 2)[0]"):
            assert values_unpacked(parsed(one), count) is None


def loop(target: str, over: str) -> ast.For:
    node = body(f"for {target} in {over}: pass")[0]
    assert isinstance(node, ast.For)
    return node


# What gives a loop two variables, as it is written with what it reads, and
# the ways it is not written.
PAIRS = {
    "enumerate": (
        {"enumerate(xs)": ["xs"], "enumerate(f(1))": ["f(1)"]},
        ["enumerate()", "enumerate(xs, 1)", "enumerate(xs, start=1)"],
    ),
    "zip": (
        {"zip(xs, ys)": ["xs", "ys"], "zip(xs, xs)": ["xs", "xs"]},
        ["zip()", "zip(xs)", "zip(xs, ys, zs)", "zip(xs, ys, strict=True)"],
    ),
    "items": (
        {"d.items()": ["d"], "d['k'].items()": ["d['k']"]},
        ["d.items(1)", "d.items(x=1)"],
    ),
}


def test_a_loop_of_two_variables_is_read_as_it_is_written():
    assert PAIRS.keys() == UNPACKED.keys()
    for form, (right, wrong) in PAIRS.items():
        for target in ("a, b", "(b, a)", "_, a"):
            first, second = target.strip("()").split(", ")
            for over, sources in right.items():
                for assigned in (set(), {second}, {"c"}):
                    found = pair_loop(loop(target, over), assigned)
                    assert found.form == form
                    assert (found.first.id, found.second.id) == (first, second)
                    assert [ast.unparse(source) for source in found.sources] == sources
            for over in wrong:
                # The advice shows how it is written.
                find = functools.partial(pair_loop, loop(target, over), set())
                rejects(find, UNPACKED[form])
        for over in (*right, *wrong):
            for target in ("a", "a, b, c", "a, b[0]", "a, (b, c)", "a, *b"):
                find = functools.partial(pair_loop, loop(target, over), set())
                rejects(find, f"{form}() gives two variables")
            find = functools.partial(pair_loop, loop("a, a", over), set())
            rejects(find, "different names")


def test_only_the_index_of_enumerate_cannot_be_assigned_in_the_loop():
    for form, (right, _) in PAIRS.items():
        for over in right:
            find = functools.partial(pair_loop, loop("a, b", over), {"a"})
            if form == "enumerate":
                rejects(find, "a is the index of enumerate")
            else:
                assert find().first.id == "a"


def as_assigned(
    code: str, held: set[str], tests: dict[str, list[ast.Compare]]
) -> tuple[ast.Name, ast.expr] | None:
    node = body(code)[0]
    assert isinstance(node, ast.If)
    before = ast.dump(node)
    found = as_assignment(node, held, tests, STATE_NAMES, {"f", "g"})
    assert ast.dump(node) == before
    return found


def test_an_if_becomes_an_assignment_where_its_name_has_a_value_on_every_path():
    for test, given in itertools.product([True, False], [0, 5]):
        for code, needs in {
            "if a:\n    r = 1": True,
            "if a:\n    r = 1\nelse:\n    r = 2": False,
            "if a:\n    r = 1\nelif r:\n    r = 2": True,
            "if a:\n    r = 1\nelif r:\n    r = 2\nelse:\n    r = 3": False,
        }.items():
            found = as_assigned(code, {"r"}, {})
            assert found is not None
            name, value = found
            assert ran(f"{name.id} = {ast.unparse(value)}", a=test, r=given) == ran(
                code, a=test, r=given
            )
            # Held or not, another variable makes no difference.
            for held in (set(), {"a"}):
                assert (as_assigned(code, held, {}) is None) is needs


def test_an_if_that_calls_a_state_or_a_function_stays_one():
    values = {**CALLS, "[task('r')]": True, "f(task)": True, "f(1)": True}
    values |= {"[g(x)]": True, "h(1)": False, "x.f(1)": False, "f": False}
    for value, calls in values.items():
        for code in (
            f"if a:\n    r = {value}\nelse:\n    r = x",
            f"if a:\n    r = x\nelse:\n    r = {value}",
            f"if {value}:\n    r = x\nelse:\n    r = y",
        ):
            assert (as_assigned(code, set(), {}) is None) is calls


def test_a_flag_tested_elsewhere_stays_an_if_where_a_branch_writes_its_value():
    [elsewhere] = flags(function("def m():\n    if r == 1: pass"))["r"]
    for one, two in itertools.product(["1", "None", "x", "[1]"], repeat=2):
        code = f"if r == 0:\n    r = {one}\nelse:\n    r = {two}"
        written = bool({one, two} & {"1", "None"})
        for tests in ({}, {"q": [elsewhere]}):
            assert as_assigned(code, set(), tests) is not None
        assert (as_assigned(code, set(), {"r": [elsewhere]}) is None) is written
        # Its own test is not one elsewhere.
        node = body(code)[0]
        assert isinstance(node, ast.If)
        assert isinstance(node.test, ast.Compare)
        own = {"r": [node.test]}
        assert as_assignment(node, set(), own, STATE_NAMES, set()) is not None
