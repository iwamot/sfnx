"""What each function that writes JSONata writes: evaluated, it is the value
Python computes from the same operands, and what is said of it (its type,
that it is never undefined, that it never fails) holds."""

import copy
import itertools
import json
import math
import operator
import re
from typing import cast

import jsonata
import pytest

from sfnx.expressions import (
    ADD,
    ATOM,
    COMPARE,
    CONDITIONAL,
    Expr,
    array,
    binary,
    block,
    call,
    code_of,
    conditional,
    element,
    entry,
    expression,
    field,
    fold,
    grouped,
    index,
    joined_text,
    kept,
    literal,
    makes_placeholder,
    merged,
    negate,
    obj,
    operand,
    spelling,
    spellings,
    string,
    template_of,
    uses,
    variable,
    written,
    written_scalar,
)
from sfnx.jsontypes import (
    ARRAY,
    BOOLEAN,
    CONTEXT,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    of,
)
from sfnx.syntax import Sensitivity
from sfnx.testing import Failure, evaluate, execution_context

VALUES: dict[str, object] = {
    "n": 3,
    "f": 2.5,
    "s": "é b",
    "t": True,
    "z": None,
    "l": [1, "a", None],
    "m": [[1], [2, 3]],
    "o": {"k": 1, "a b": [2], "true": 0},
}
KINDS = {
    "n": NUMBER,
    "f": NUMBER,
    "s": STRING,
    "t": BOOLEAN,
    "z": NULL,
    "l": ARRAY,
    "m": ARRAY,
    "o": OBJECT,
}
# Texts JSONata, JSON or a deployment could take for more than text.
TEXTS = ["", "a", "it's", 'say "x"', 'it\'s "x"', "\n\\é", "${A}", "a$", "{X}", "$n"]
TEXTS += ["{% 1 %}", "{% 1", "1 %}", "\\u0041", "`", "/*", "😀"]
SCALARS: list[object] = [*TEXTS, 0, 1, -1, 2.5, -0.5, 10**15, True, False, None]
UNDEFINED = object()
FAILS = object()


def gives(code: str) -> object:
    """What the code evaluates to, a failure told from undefined."""
    try:
        return evaluate(code, VALUES, {})
    except Failure as failure:
        return UNDEFINED if str(failure.cause).endswith("is undefined") else FAILS


def filled(template: object) -> object:
    """What a template gives: each expression in it evaluated."""
    if isinstance(template, dict):
        return {key: filled(value) for key, value in template.items()}
    if isinstance(template, list):
        return [filled(value) for value in template]
    if isinstance(template, str) and template.startswith("{%"):
        assert template.endswith("%}")
        return gives(template[2:-2])
    return template


def kind_of(value: object) -> str:
    for kind, types in {
        BOOLEAN: bool,
        NUMBER: (int, float),
        STRING: str,
        ARRAY: list,
        OBJECT: dict,
    }.items():
        if isinstance(value, types):
            return kind
    return NULL


def true_of(value: Expr) -> object:
    """What a value gives, after checking all that is said of it."""
    found = gives(value.code)
    assert filled(value.template) == found or found is UNDEFINED
    assert not (value.defined and found is UNDEFINED), value.code
    assert not (value.total and found is FAILS), value.code
    if found is not UNDEFINED and found is not FAILS:
        assert value.type is None or kind_of(found) in value.type.kinds
        assert not value.boolean or isinstance(found, bool)
    return found


def read(name: str) -> Expr:
    return variable(name, {}, of(KINDS[name]))


OPERANDS = [
    *map(read, VALUES),
    *map(literal, ["a", "it's", 2, -1, 1.5, True, False, None]),
    # Bound as loosely as they can be, undefined, and one that fails.
    binary(read("n"), "+", read("f"), ADD, of(NUMBER)),
    conditional(read("t"), read("n"), read("s"), None),
    expression("$t ? $n : $s", frozenset({"t", "n", "s"}), CONDITIONAL),
    field(read("o"), "missing"),
    expression("$n + 'a'", frozenset({"n"})),
]
KNOWN = OPERANDS[:-2]


def test_an_expression_is_its_code_in_the_signs_of_a_template():
    for code in ["$x", "1 + 2", "'{% %}'"]:
        value = expression(code, frozenset({"x"}))
        assert value.code == code
        assert value.template == "{% " + code + " %}"
        assert (value.defined, value.total, value.boolean) == (False, False, False)


def test_what_changes_is_volatile():
    for call_, volatile in {"$random()": True, "$uuid": True, "'$now'": False}.items():
        for around in ["{}", "[{}, 1]", "$map($l, function($v) {{ {} }})"]:
            assert expression(around.format(call_)).volatile is volatile


def test_a_literal_is_the_value_and_is_no_template():
    for value in SCALARS:
        found = literal(value)
        assert true_of(found) == value
        assert type(true_of(found)) is type(value)
        assert (found.defined, found.total) == (True, True)
        assert found.boolean == isinstance(value, bool)
        # Step Functions evaluates a string that opens or closes as one.
        if isinstance(value, str) and ("{%" in value or "%}" in value):
            assert str(found.template).startswith("{% ")
        else:
            assert found.template == value
    for infinite in [math.inf, -math.inf, math.nan]:
        with pytest.raises(ValueError, match="no infinite numbers"):
            literal(infinite)


def test_a_string_literal_is_the_text():
    for one, other in itertools.product(TEXTS, repeat=2):
        code = string(one + other)
        assert jsonata.Jsonata(code).evaluate(None) == one + other
        assert (code[0] == '"') == ("'" in one + other)


def test_a_variable_reads_the_spelling_of_its_name():
    for name, spelled in itertools.product(["n", "f"], [{}, {"n": "s", "f": "o"}]):
        found = variable(name, spelled)
        assert true_of(found) == VALUES[spelled.get(name, name)]
        assert found.variables == {name}
        assert (found.defined, found.total) == (True, True)


def test_a_name_without_a_spelling_is_its_own():
    for name in ["a", "b"]:
        assert spelling(name, {"a": "c"}) == {"a": "c"}.get(name, name)


def test_spellings_are_names_step_functions_takes_each_for_one_name():
    names = ["_", "__", "_1", "_x", "x", "count", "count_val", "_count", "states"]
    for size in range(5):
        for picked in itertools.combinations(names, size):
            found = spellings(frozenset(picked))
            everything = [found.get(name, name) for name in picked]
            assert len(set(everything)) == len(picked)
            # Every name that cannot be a variable is spelled otherwise, and
            # no other is.
            assert found.keys() == {
                n for n in picked if n[0] == "_" or n in {"count", "states"}
            }
            for name in everything:
                assert re.fullmatch(r"[a-z]\w*", name)
                assert name not in {"count", "states"}
    assert spellings(frozenset({"_x", "_1", "_", "count"})) == {
        "_": "value",
        "_1": "value_1",
        "_x": "x",
        "count": "count_val",
    }


def test_the_variables_of_values_are_those_of_each():
    for one, other in itertools.product(OPERANDS, repeat=2):
        assert uses([one, other]) == one.variables | other.variables
    assert uses([]) == frozenset()


def expected(values: list[object], built: object) -> object:
    """What an array or an object of the values gives as a field of a state."""
    return FAILS if FAILS in values else built


def test_an_array_holds_each_value_as_one_item():
    """The template, which Step Functions evaluates item by item, and the code
    give the same."""
    for size in range(3):
        for items in itertools.product(KNOWN, repeat=size):
            found = array(list(items))
            values = [gives(item.code) for item in items]
            assert gives(found.code) == values
            assert filled(found.template) == values
            assert (found.defined, found.total) == (
                all(item.defined for item in items),
                all(item.total for item in items),
            )
            assert found.type is not None
            assert found.type.kinds == {ARRAY}
            assert found.type.empty == (not items)


def test_an_element_is_one_item_whatever_it_is():
    for item in KNOWN:
        for untyped in [item, expression(item.code, item.variables, item.precedence)]:
            code = f"[{element(untyped)}]"
            assert gives(code) == [gives(item.code)], code
    for inner in itertools.product(KNOWN, repeat=2):
        built = array(list(inner))
        assert gives(f"[{element(built)}]") == [gives(built.code)]


def test_an_object_holds_each_value_under_its_key():
    for one, other in itertools.product(KNOWN, repeat=2):
        for first, second in itertools.permutations(["k", "it's", 'a "b"', "é"], 2):
            found = obj([(first, one), (second, other)])
            values = {first: gives(one.code), second: gives(other.code)}
            assert gives(found.code) == values
            assert filled(found.template) == values
            assert found.type is not None
            assert found.type.field(first) == one.type
            assert found.type.field("missing") is None
    assert gives(obj([]).code) == {}


def test_an_operand_binds_as_tightly_as_it_is_asked_to():
    for value, power in itertools.product(OPERANDS, range(ATOM + 1)):
        code = operand(value, power)
        assert code in {value.code, f"({value.code})"}
        if power == ATOM and value.precedence < ATOM:
            assert code == f"({value.code})"
        assert (code == value.code) == (value.precedence >= power)
    assert gives(f"2 * {operand(OPERANDS[-5], ATOM)}") == 11


# Functions, with what they give in Python for the value of one argument.
ONE_ARGUMENT = {
    "count": lambda v: 0 if v is UNDEFINED else len(v) if isinstance(v, list) else 1,
    "exists": lambda v: v is not UNDEFINED,
    "type": lambda v: v if v is UNDEFINED else kind_of(v),
    "length": lambda v: len(v) if isinstance(v, str) else UNDEFINED,
    "not": lambda v: v if v is UNDEFINED else not v,
    "string": lambda v: v if v is UNDEFINED or isinstance(v, str) else None,
    "uppercase": lambda v: v.upper() if isinstance(v, str) else UNDEFINED,
}


def test_a_call_gives_what_the_function_does():
    lists = [array([literal(1), literal("a")]), array([read("n")]), array([])]
    for (name, python), argument in itertools.product(
        ONE_ARGUMENT.items(), [*OPERANDS[:-1], *lists]
    ):
        value = gives(argument.code)
        if (name, value) == ("count", None):
            # jsonata-python counts null as nothing; the compiler counts only
            # what is typed as a list or an object.
            continue
        found = true_of(call(name, [argument], None))
        computed = python(value)
        if found is FAILS:
            assert name in {"length", "uppercase"} and computed is UNDEFINED
        elif computed is not None:
            assert found == computed, (name, argument.code)
        else:
            assert isinstance(found, str)
    # A call of nothing, and one of a value that fails.
    for name in ["random", "uuid", "now", "millis"]:
        found = call(name, [], None)
        assert (found.defined, found.total) == (True, True)
        assert gives(found.code) not in {UNDEFINED, FAILS}
    assert true_of(call("exists", [OPERANDS[-1]], None)) is FAILS


def test_a_call_on_what_is_written_out_is_its_value():
    for text in TEXTS:
        found = call("length", [literal(text)], of(NUMBER))
        # A placeholder is measured where it runs, and so is a string written
        # as an expression.
        if "${" in text or "{%" in text or "%}" in text:
            assert isinstance(found.template, str)
        else:
            assert found.template == len(text)
        assert true_of(found) == len(text)
    for one, other in itertools.product([[], [1], ["a", [2]]], repeat=2):
        first, second = (
            array(
                [array([literal(2)]) if isinstance(v, list) else literal(v) for v in x]
            )
            for x in (one, other)
        )
        found = call("append", [first, second], of(ARRAY))
        assert found.template == one + other
        assert true_of(found) == one + other
        assert call("count", [first], of(NUMBER)).template == len(one)
    for value in [True, False]:
        assert call("not", [literal(value)], of(BOOLEAN)).template is (not value)


def test_append_is_undefined_only_of_two_values_that_may_be():
    missing = OPERANDS[-2]
    for one, other in itertools.product([*KNOWN, missing], repeat=2):
        found = call("append", [one, other], None)
        assert found.defined == (one.defined or other.defined)
        assert (true_of(found) is UNDEFINED) == (one is other is missing)


def test_a_field_s_template_is_the_expression_s_or_the_value():
    for value in OPERANDS:
        assert template_of(value) == value.template
    for value in SCALARS:
        assert template_of(value) == value


def test_the_code_of_a_field_is_that_of_the_one_expression_it_holds():
    for value in OPERANDS:
        code = value.code if isinstance(value.template, str) else None
        if value.template in {"a", "it's"}:
            code = None
        assert code_of(value) == code_of(value.template) == code
        assert code_of([value]) is code_of({"k": value}) is None


def test_a_field_is_written_out_where_no_expression_is_in_it():
    for value in OPERANDS:
        out = not str(value.template).startswith("{%")
        for held in [value, value.template, [1, value], {"a": 1, "b": [value]}]:
            assert written(held) == out


OPERATORS = {
    "=": (operator.eq, COMPARE),
    "!=": (operator.ne, COMPARE),
    "<": (operator.lt, COMPARE),
    "<=": (operator.le, COMPARE),
    ">": (operator.gt, COMPARE),
    ">=": (operator.ge, COMPARE),
    "+": (operator.add, ADD),
    "-": (operator.sub, ADD),
    "&": (operator.add, ADD),
}


def test_an_operation_gives_what_python_computes_however_it_is_nested():
    """Each operand is an operation of its own, on the left and on the right,
    where JSONata reads them from the left."""
    numbers = [read("n"), read("f"), literal(2), literal(-1)]
    arithmetic = ["+", "-"]
    for a, one, b, other, c in itertools.product(
        numbers, arithmetic, numbers, [n for n in OPERATORS if n != "&"], numbers
    ):
        first, power = OPERATORS[one]
        second, strength = OPERATORS[other]
        inner = binary(a, one, b, power, of(NUMBER))
        x, y, z = (float(str(gives(v.code))) for v in (a, b, c))
        kind = of(NUMBER) if other in arithmetic else of(BOOLEAN)
        left = binary(inner, other, c, strength, kind)
        assert true_of(left) == second(first(x, y), z)
        right = binary(c, other, inner, strength, kind)
        assert true_of(right) == second(z, first(x, y))
        assert right.variables == inner.variables | c.variables


def test_text_is_joined_in_order():
    for texts in itertools.product(["a", "it's", "\n\\", "a$", "{X}"], repeat=3):
        for place in range(4):
            values = [*map(literal, texts)]
            values.insert(place, read("s"))
            joined = values[0]
            for value in values[1:]:
                joined = binary(joined, "&", value, ADD, of(STRING))
            assert true_of(joined) == "".join(str(gives(v.code)) for v in values)
            assert (joined.defined, joined.total) == (True, True)


def test_a_fold_is_the_value_python_computes_or_none():
    whole = [0, 1, -1, 7, 2**53 - 1, 2**53, 2**53 + 1]
    for a, b, name in itertools.product(whole, whole, [*OPERATORS, "*", "/"]):
        found = fold(literal(a), name, literal(b))
        python = operator.mul if name == "*" else OPERATORS.get(name, (None,))[0]
        value = python(a, b) if python and name != "&" else None
        limit = max(map(abs, [a, b, value or 0]))
        if value is None or limit > 2**53:
            assert found is None
        elif found is None:
            assert limit >= 2**53 - 1
        else:
            assert found.template == value
            assert type(found.template) is type(value)
    for a, b in itertools.product(TEXTS, repeat=2):
        plain = not any(mark in a + b for mark in ("${", "{%", "%}"))
        if plain:
            for name, python in [("=", operator.eq), ("!=", operator.ne)]:
                found = fold(literal(a), name, literal(b))
                assert found is not None and found.template is python(a, b)
            found = fold(literal(a), "&", literal(b))
            assert found is not None and found.template == a + b
        assert fold(literal(a), "<", literal(b)) is None
    # Neither is a number: a boolean, a fraction, and what is not written out.
    for a, b in itertools.product([True, 2.5, None, "a"], [1, True]):
        assert fold(literal(a), "+", literal(b)) is None
    assert fold(read("n"), "+", literal(1)) is None


def test_text_joined_after_text_is_one_text():
    for a, b in itertools.product(TEXTS, repeat=2):
        left = expression(f"$s & {string(a)}")
        found = joined_text(left, "&", literal(b))
        if (a.endswith("$") and b.startswith("{")) or "{%" in b or "%}" in b:
            assert found is None
        else:
            assert found == f"$s & {string(a + b)}"
    for left, name, right in [
        (read("s"), "&", literal("b")),
        (expression("$s & $n"), "&", literal("b")),
        (expression("($s & 'a')"), "&", literal("b")),
        (expression('$s & "a"'), "&", literal("b")),
        (expression("$s & 'a'"), "=", literal("b")),
        (expression("$s & 'a'"), "&", literal(1)),
        (expression("$s & 'a'"), "&", read("s")),
        (expression("$s & ("), "&", literal("b")),
    ]:
        assert joined_text(left, name, right) is None


def test_two_texts_make_a_placeholder_neither_starts():
    start = re.compile(r"\$\{")
    for a, b in itertools.product([*TEXTS, "$", "{", "$$", "x$ "], repeat=2):
        apart = len(start.findall(a)) + len(start.findall(b))
        assert makes_placeholder(a, b) == (len(start.findall(a + b)) > apart)


def test_a_written_scalar_is_an_integer_or_a_text():
    for value in SCALARS:
        template = str(value)
        known = type(value) is int or (
            isinstance(value, str) and "{%" not in template and "%}" not in template
        )
        assert written_scalar(literal(value)) == (value if known else None)
    for value in [read("n"), array([literal(1)]), obj([])]:
        assert written_scalar(value) is None


TESTS = [*map(literal, [True, False]), read("t"), OPERANDS[-3], OPERANDS[-4]]
TESTS.append(binary(read("n"), ">", literal(5), COMPARE, of(BOOLEAN), True))


def test_a_conditional_gives_the_branch_its_test_picks():
    for test, then, otherwise in itertools.product(TESTS, KNOWN, KNOWN):
        found = conditional(test, then, otherwise, None)
        picked = then if gives(test.code) else otherwise
        assert true_of(found) == gives(picked.code)
        assert found.variables == uses([test, then, otherwise])


def test_a_grouped_value_is_itself_in_a_branch():
    for value, other in itertools.product(KNOWN, repeat=2):
        found = grouped(value)
        assert gives(f"$z ? 1 : {found.code}") == gives(value.code)
        assert gives(f"{found.code} ? 1 : {grouped(other).code}") == (
            1 if gives(value.code) else gives(other.code)
        ) or isinstance(gives(value.code), (list, dict))
        assert found.precedence > CONDITIONAL


def test_a_value_is_kept_where_its_test_holds():
    for test, value in itertools.product(TESTS, KNOWN):
        found = gives(kept(test, value).code)
        assert found == (gives(value.code) if gives(test.code) else UNDEFINED)


def test_an_entry_is_the_value_under_its_computed_key():
    keys = [
        read("s"),
        literal("it's"),
        conditional(read("t"), read("s"), read("s"), None),
    ]
    for key, value in itertools.product(keys, KNOWN):
        assert true_of(entry(key, value)) == {gives(key.code): gives(value.code)}


def test_merged_objects_keep_the_later_value_of_a_key():
    objects = [{}, {"a": 1}, {"a": 2, "b": 3}, {"b": None}]
    for size in range(4):
        for picked in itertools.product(objects, repeat=size):
            whole: dict[str, object] = {}
            for one in picked:
                whole |= one
            sequence = expression("(" + json.dumps(list(picked)) + ")[true]")
            assert gives(merged(sequence, None).code) == whole


def test_a_block_binds_each_value_in_order_before_its_body():
    assert block([], OPERANDS[0]) is OPERANDS[0]
    for one, other, body in itertools.product(KNOWN, KNOWN, ["a", "b"]):
        names = {"a": gives(one.code), "b": gives(other.code)}
        found = block([("a", one), ("b", other)], expression(f"${body}"))
        assert gives(found.code) == names[body]
        assert found.variables == one.variables | other.variables
        # The second reads the first.
        chained = block([("a", one), ("b", expression("$a"))], expression("$b"))
        assert gives(chained.code) == gives(one.code)


def test_a_negated_number_is_its_opposite():
    whole = [literal(n) for n in [0, 1, -1, 2**53, 2.5, -2.5]]
    for value in [*whole, read("n"), read("f"), OPERANDS[-5]]:
        number = gives(value.code)
        assert isinstance(number, (int, float))
        for found in [negate(value), negate(negate(value))]:
            assert gives(found.code) in {number, -number}
        assert gives(negate(value).code) == -number
        assert gives(negate(negate(value)).code) == number


def test_a_field_is_the_value_under_the_key():
    keys = ["k", "a b", "true", "missing", "é", "1", "it's", "a`b", "and", ""]
    held = {key: position for position, key in enumerate(keys) if key != "missing"}
    objects = [expression(json.dumps(held)), expression(f"$t ? {json.dumps(held)} : 1")]
    objects[1] = expression(objects[1].code, precedence=CONDITIONAL)
    for value, key in itertools.product(objects, keys):
        assert gives(field(value, key).code) == held.get(key, UNDEFINED)
    typed = Type(frozenset({OBJECT}), fields=(("k", of(NUMBER)),))
    assert field(expression("$o", type=typed), "k").type == of(NUMBER)
    assert field(expression("$o", type=typed), "x").type is None


def test_a_field_of_the_context_is_never_undefined_where_every_state_reads_it_alike():
    # The Context Object as an Express and a redriven Standard execution have
    # it, in two states each.
    express = execution_context({"k": 1}, "then")
    standard = execution_context(None, "then")
    about = {name: dict(cast(dict, value)) for name, value in express.items()}
    del about["Execution"]["RedriveCount"]
    redriven = {**cast(dict, standard["Execution"]), "RedriveTime": "later"}
    executions = [about, {**standard, "Execution": redriven}]
    # Each state is entered at a time of its own.
    contexts = [
        [
            {**held, "State": {"Name": "a", "EnteredTime": "then"}},
            {**held, "State": {"Name": "b", "EnteredTime": "later", "RetryCount": 0}},
        ]
        for held in executions
    ]
    root = expression("$states.context", type=CONTEXT)
    for part, held in CONTEXT.fields or ():
        for key, _ in (held.fields if held else None) or ():
            found = field(field(root, part), key)
            alike = all(
                key in one.get(part, {}) and one[part].get(key) == other[part].get(key)
                for one, other in contexts
            )
            assert found.defined == alike
            assert not alike or found.total
            # Only of the Context Object itself.
            named = field(expression(f"${part}", type=held), key)
            assert not named.defined


def test_an_index_counts_from_either_end():
    for name, place in itertools.product(["l", "m"], range(-4, 4)):
        items = VALUES[name]
        assert isinstance(items, list)
        inside = -len(items) <= place < len(items)
        for position in [literal(place), expression(f"$n + {place - 3}")]:
            found = index(read(name), position)
            assert gives(found.code) == (items[place] if inside else UNDEFINED)
    for first, second in itertools.product(range(2), repeat=2):
        found = index(index(read("m"), literal(first)), literal(second))
        rows = [[1], [2, 3]]
        there = second < len(rows[first])
        assert gives(found.code) == (rows[first][second] if there else UNDEFINED)
    places = (of(NUMBER), of(STRING))
    typed = expression("$l", type=Type(frozenset({ARRAY}), positions=places))
    for place in range(-3, 3):
        known = places[place] if -2 <= place < 2 else None
        assert index(typed, literal(place)).type == known


def test_no_builder_changes_what_it_is_given():
    items = [read("l"), literal(1)]
    given = copy.deepcopy(items)
    array(items)
    obj([("a", items[0])])
    uses(items)
    assert items == given


def test_what_moving_an_expression_must_keep_is_what_its_calls_ask():
    """A random value changes with each call of it, the time with each
    evaluation, and code the parser cannot read may do either."""
    asked = {
        "$x": Sensitivity(False, False, False),
        "'$random()'": Sensitivity(False, False, False),
        "$random()": Sensitivity(True, False, False),
        "$now()": Sensitivity(False, True, False),
        "$millis() & $uuid()": Sensitivity(True, True, False),
        "$eval('1')": Sensitivity(False, False, True),
    }
    for (code, needs), around in itertools.product(asked.items(), ["{}", "[{}, 1]"]):
        for told in [False, True]:
            # What else is known of the expression says nothing of that.
            value = expression(around.format(code), defined=told, total=told)
            assert value.sensitivity == needs, code
    assert expression("$x +").sensitivity.dependencies_unknown
