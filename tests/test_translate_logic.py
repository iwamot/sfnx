"""The JSONata of the operators, the tests and the subscripts of Python, and
the messages about what has none. What JSONata gives for each is that of its
documentation: / of no whole number, % with the sign of the dividend, a test
that reads a list by its items, and $substring with a length."""

import ast

import pytest

from sfnx.expressions_logic import (
    ADD,
    AND,
    COMPARE,
    CONDITIONAL,
    MULTIPLY,
    OR,
    UNARY,
    Expr,
)
from sfnx.jsontypes_logic import (
    ARRAY,
    CONTEXT,
    ERROR_OUTPUT,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    Type,
    of,
    structure,
)
from sfnx.translate_logic import (
    CONTEXT_OBJECT,
    Around,
    Bound,
    Compared,
    Runs,
    addition,
    argument_read,
    arguments_past,
    arithmetic,
    arithmetic_symbol,
    as_fstring,
    as_list,
    average_of,
    backwards,
    beside,
    bound_at,
    bound_names,
    bound_written,
    cast,
    characters_between,
    check_tested,
    chosen,
    class_name_of,
    compared_with,
    comparison,
    conjunction,
    constant_text,
    container,
    context_field,
    datetimes_compared,
    declared_as,
    defaultless,
    difference,
    direct_call,
    equality,
    error_name,
    formatting,
    function,
    has_items,
    hides,
    including,
    is_context,
    item_at,
    items_between,
    junction,
    key_read,
    keys_of,
    known_kind,
    known_text,
    listed_as_written,
    longer,
    machine_bindings,
    mapping,
    may_be_list,
    membership,
    named,
    named_argument,
    narrowing,
    negation,
    numbers,
    numeric,
    object_key,
    of_kind,
    offset,
    once,
    ordering,
    parameter,
    parts_of,
    proven_after,
    reads_arguments,
    retyped,
    reversed_value,
    runs_given,
    several,
    signed,
    signed_number,
    size_between,
    sliced_kind,
    sum_of,
    there,
    truth,
    unassigned,
    unknown,
    unnamed,
    unpacked_dict,
    unread,
    unsupported,
    unused,
    whole_number,
    written,
    written_in,
    written_key,
    written_kind,
    written_literal,
    written_number,
    written_test,
    written_text,
)
from sfnx.translate_logic import chain as chained
from sfnx.translate_logic import tested as narrowed
from sfnx.translate_logic import text as text_of
from tests.tables import (
    BOOL,
    DICT,
    EITHER,
    EMPTY,
    FAILING,
    HALF,
    LIST,
    MINUS,
    MISSING,
    NO,
    NONE,
    NOTHING,
    NUM,
    NUMS,
    ONE,
    ONES,
    PICKED,
    SUM,
    TEXT,
    TEXTS,
    TWO,
    YES,
    A,
    B,
    D,
    L,
    M,
    N,
    S,
    T,
    X,
    js,
    node,
    text,
    told,
)

HERE = Around({})
EXECUTION = structure(
    ("Id", TEXT),
    ("Input", None),
    ("Name", TEXT),
    ("RoleArn", TEXT),
    ("StartTime", TEXT),
    ("RedriveCount", NUM),
    ("RedriveTime", TEXT),
)
NODE = ast.Name("x", lineno=1, col_offset=0)
OTHER = node("y")
ZERO = Expr("0", 0, type=NUM, defined=True, total=True)
THREE = Expr("3", 3, type=NUM, defined=True, total=True)
# Lists of numbers and of strings, a list that may be None, and what may be a
# list or a number.
XS = js("$xs", "xs", type=NUMS, defined=True, total=True)
WORDS = js("$ws", "ws", type=TEXTS, defined=True, total=True)
NULLABLE = Type(frozenset({ARRAY, NULL}))
P = js("$p", "p", type=NULLABLE, defined=True, total=True)
E = js("$e", "e", type=EITHER, defined=True, total=True)
# A number that may be None, and a caught error.
MAYBE = Type(frozenset({NUMBER, NULL}))
O = js("$o", "o", type=MAYBE, defined=True, total=True)
CAUGHT = js("$err", "err", type=ERROR_OUTPUT, defined=True, total=True)
RANDOM = js("$random()", type=NUM, defined=True, total=True)
BOUND = js("$v", type=NUM, defined=True, total=True)
JSONATA = {"jsonata": "sfnx.jsonata", "context": "sfnx.context", "sfnx": "sfnx"}
# A position that a function takes from the context.
LAST = js("$length() - 1", "", ADD, NUM)


def sliced(code: str) -> ast.expr:
    """The slice of a subscript written in Python."""
    tree = node(code)
    assert isinstance(tree, ast.Subscript)
    return tree.slice


PASSED: dict[str, ast.expr] = {"xs": node("xs[1:]"), "n": node("xs")}

ARGUMENT = ast.Name("a")


@pytest.mark.parametrize(
    ("expression", "runs", "expected"),
    [
        (node("1"), Runs.PERHAPS, ([], (), frozenset(), Runs.ONCE)),
        (
            node("f(a, k=b)"),
            Runs.ONCE,
            (["f", "a", "k=b"], (), frozenset(), Runs.ONCE),
        ),
        (
            node("a if c else b"),
            Runs.ONCE,
            (["c"], ["a", "b"], frozenset(), Runs.PERHAPS),
        ),
        (
            node("a if c else b"),
            Runs.PER_ITEM,
            (["c"], ["a", "b"], frozenset(), Runs.PER_ITEM),
        ),
        (
            node("a and b and c"),
            Runs.ONCE,
            (["a"], ["b", "c"], frozenset(), Runs.PERHAPS),
        ),
        # The third is compared where the first two are in order.
        (
            node("a < b < c"),
            Runs.AGAIN,
            (["a", "b"], ["c"], frozenset(), Runs.PERHAPS),
        ),
        (
            node("[f(x, y) for x in xs if x > 1 for y in x if y]"),
            Runs.ONCE,
            (
                ["xs"],
                ["x > 1", "f(x, y)", " for y in x if y"],
                frozenset({"x", "y"}),
                Runs.PER_ITEM,
            ),
        ),
        (
            node("{k: v for k, v in d.items()}"),
            Runs.ONCE,
            (["d.items()"], ["k", "v"], frozenset({"k", "v"}), Runs.PER_ITEM),
        ),
        (
            node("lambda a: a.b"),
            Runs.ONCE,
            ([], ["a.b"], frozenset({"a"}), Runs.AGAIN),
        ),
        (
            node("lambda a: a"),
            Runs.PERHAPS,
            ([], ["a"], frozenset({"a"}), Runs.PERHAPS),
        ),
    ],
)
def test_parts_of(expression, runs, expected):
    assert told(parts_of(expression, runs)) == expected


@pytest.mark.parametrize(
    ("names", "bindings", "hidden", "expected"),
    [
        ([], {"x": ONE}, {}, {}),
        (["x", "y"], {"x": ONE}, {}, {"x": ONE, "y": None}),
        # A name bound around one of the same name keeps what is outside both.
        (["x"], {"x": TWO}, {"x": ONE, "z": None}, {"x": ONE, "z": None}),
    ],
)
def test_bound_names(names, bindings, hidden, expected):
    assert bound_names(names, bindings, hidden) == expected


@pytest.mark.parametrize(
    ("name", "bindings", "arguments", "expected"),
    [
        ("x", {}, {"x": ARGUMENT}, ARGUMENT),
        # A variable hides the argument of its name.
        ("x", {"x": N}, {"x": ARGUMENT}, None),
        ("y", {"x": N}, {"x": ARGUMENT}, None),
        ("x", {}, {}, None),
    ],
)
def test_argument_read(name, bindings, arguments, expected):
    assert argument_read(name, bindings, arguments) is expected


@pytest.mark.parametrize(
    ("bindings", "hidden", "expected"),
    [
        ({"x": ONE}, {}, {"x": ONE}),
        ({"x": TWO, "y": A, "z": B}, {"x": ONE, "y": None}, {"x": ONE, "z": B}),
    ],
)
def test_machine_bindings(bindings, hidden, expected):
    assert machine_bindings(bindings, hidden) == expected


@pytest.mark.parametrize(
    ("call", "inlining", "expected"),
    [
        (node("f(1)"), (), "f"),
        (node("f(1)"), ("g",), "f"),
        # A function that calls itself.
        (node("f(1)"), ("g", "f"), None),
        (node("a.f()"), (), None),
        (node("f()()"), (), None),
    ],
)
def test_written_in(call, inlining, expected):
    assert written_in(call, inlining) == expected


@pytest.mark.parametrize(
    ("given", "returned", "expected"),
    [
        ([], [Runs.ONCE], True),
        ([], [Runs.ONCE, Runs.PERHAPS], True),
        ([], [Runs.PERHAPS, Runs.ONCE], False),
        ([], [], False),
        ([Runs.ONCE], [Runs.ONCE], False),
    ],
)
def test_reads_arguments(given, returned, expected):
    assert reads_arguments(given, returned) is expected


@pytest.mark.parametrize(
    ("runs", "arguments", "expected"),
    [
        (Runs.ONCE, [], Runs.ONCE),
        (Runs.ONCE, [N, SUM], Runs.ONCE),
        (Runs.PERHAPS, [N], Runs.PERHAPS),
        (Runs.ONCE, [N, RANDOM], Runs.AGAIN),
        (Runs.PER_ITEM, [RANDOM], Runs.AGAIN),
    ],
)
def test_runs_given(runs, arguments, expected):
    assert runs_given(runs, arguments) is expected


@pytest.mark.parametrize(
    ("value", "declared", "typed", "expected"),
    [
        (N, None, {}, N),
        (X, node("str"), {}, js("$x", "x", type=TEXT, defined=True, total=True)),
        (
            X,
            node("Order"),
            {"Order": DICT},
            js("$x", "x", type=DICT, defined=True, total=True),
        ),
        # What is declared stands for what is known.
        (N, node("str"), {}, js("$n", "n", type=TEXT, defined=True, total=True)),
    ],
)
def test_declared_as(value, declared, typed, expected):
    assert declared_as(value, declared, typed) == expected


@pytest.mark.parametrize(
    ("typed", "declared", "expected"),
    [
        (
            {},
            node("list[Order]"),
            (
                "<string>:1:6: annotate with float, str, bool, list, dict, None, list[X],"
                " dict[str, X], a union such as str | None, or a TypedDict class of this"
                " module"
            ),
        )
    ],
)
def test_declared_as_no_type(typed, declared, expected):
    assert str(declared_as(X, declared, typed)) == expected


@pytest.mark.parametrize(
    ("around", "reads", "expected"),
    [
        (HERE, [], set()),
        (Around({}, ("a", "b")), [], {"a", "b"}),
        (
            Around({"count": "count_val"}, ("a",)),
            [js("$count_val + $sum($xs)", "count xs"), N],
            {"a", "count_val", "sum", "xs", "n"},
        ),
        # A name an expression written by hand reads.
        (HERE, [js("$入力.a & $x1")], {"入力", "x1"}),
    ],
)
def test_hides(around, reads, expected):
    assert hides(around, reads) == expected


@pytest.mark.parametrize(
    ("around", "base", "reads", "expected"),
    [
        (HERE, "i", [N], "i"),
        (HERE, "n", [N], "n_2"),
        (Around({}, ("n_2",)), "n", [N], "n_3"),
    ],
)
def test_parameter(around, base, reads, expected):
    assert parameter(around, base, reads) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (N, False),
        (js("$入力"), False),
        (js("$x.a"), True),
        (js("$x[0]"), True),
        (js("($x)"), True),
        (js("$"), True),
        (SUM, True),
        (ONE, True),
    ],
)
def test_unnamed(value, expected):
    assert unnamed(value) is expected


@pytest.mark.parametrize(
    ("expression", "names", "expected"),
    [
        (node("context"), JSONATA, True),
        (node("sfnx.context"), JSONATA, True),
        (node("context"), {}, False),
        (node("jsonata"), JSONATA, False),
        (node("context['State']"), JSONATA, False),
    ],
)
def test_is_context(expression, names, expected):
    assert is_context(expression, names) is expected


@pytest.mark.parametrize(
    ("around", "names", "expected"),
    [
        (
            Around({"_x": "x"}, ("a",)),
            ["b", "c"],
            Around({"_x": "x"}, ("a", "b", "c")),
        ),
        (HERE, [], HERE),
    ],
)
def test_including(around, names, expected):
    assert including(around, names) == expected


@pytest.mark.parametrize(
    ("around", "bindings", "expected"),
    [
        (
            Around({"_x": "x"}, ("a",)),
            [("v", ONE), ("w", TWO)],
            Around({"_x": "x"}, ("a", "v", "w")),
        )
    ],
)
def test_beside(around, bindings, expected):
    assert beside(around, bindings) == expected


@pytest.mark.parametrize(
    ("around", "values", "reads", "always", "expected"),
    [
        (HERE, [], [], True, ([], [])),
        (HERE, [N, SUM], [], False, ([], [N, SUM])),
        # What changes is evaluated once.
        (HERE, [N, RANDOM], [], False, ([("v", RANDOM)], [N, BOUND])),
        (
            HERE,
            [RANDOM, RANDOM],
            [],
            False,
            (
                [("v", RANDOM), ("v_2", RANDOM)],
                [BOUND, js("$v_2", type=NUM, defined=True, total=True)],
            ),
        ),
        # Reading what failed where it was bound fails no more.
        (
            HERE,
            [FAILING],
            [],
            True,
            (
                [("v", FAILING)],
                [js("$v", "s", type=NUM, defined=True, total=True)],
            ),
        ),
        (
            HERE,
            [T, MISSING],
            [],
            True,
            (
                [("v", T), ("v_2", MISSING)],
                [
                    js("$v", "t", type=BOOL, boolean=True, defined=True, total=True),
                    js("$v_2", "o", total=True),
                ],
            ),
        ),
        # The variable hides nothing that is read.
        (
            Around({}, ("v_2",)),
            [RANDOM],
            [js("$v", "v")],
            False,
            (
                [("v_3", RANDOM)],
                [js("$v_3", type=NUM, defined=True, total=True)],
            ),
        ),
    ],
)
def test_once(around, values, reads, always, expected):
    assert once(around, values, reads, always=always) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1, ONE),
        (2.5, HALF),
        (True, YES),
        (None, NONE),
        ("a", A),
        (
            2**70,
            Expr("1180591620717411303424", 2**70, type=NUM, defined=True, total=True),
        ),
    ],
)
def test_written_literal(value, expected):
    assert written_literal(value, NODE) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            float("inf"),
            "<string>:1:1: JSON numbers are finite; write a smaller number",
        ),
        (10**400, "<string>:1:1: JSON numbers are finite; write a smaller number"),
        (
            b"a",
            (
                "<string>:1:1: only JSON values are supported: numbers, strings, True,"
                " False and None"
            ),
        ),
        (
            1j,
            (
                "<string>:1:1: only JSON values are supported: numbers, strings, True,"
                " False and None"
            ),
        ),
        (
            ...,
            (
                "<string>:1:1: only JSON values are supported: numbers, strings, True,"
                " False and None"
            ),
        ),
    ],
)
def test_written_literal_of_what_json_has_not(value, expected):
    assert str(written_literal(value, NODE)) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("'a'"), "a"),
        (node("''"), ""),
        (node("1"), None),
        (node("b'a'"), None),
        (node("f'a'"), None),
        (NODE, None),
        (None, None),
    ],
)
def test_constant_text(expression, expected):
    assert constant_text(expression) == expected


@pytest.mark.parametrize(
    ("expired", "partial", "expected"),
    [
        ([], [], "None"),
        (["y"], ["y"], "None"),
        (
            ["x"],
            ["x"],
            (
                "<string>:1:1: x is the loop variable and ends with the loop; assign it to"
                " another variable inside the loop"
            ),
        ),
        (
            [],
            ["x"],
            (
                "<string>:1:1: x is not assigned on every path to here; assign it before"
                " the if, loop or try, or on every path"
            ),
        ),
    ],
)
def test_unread(expired, partial, expected):
    assert str(unread(NODE, expired, partial)) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("xs", (("n", "xs"),)),
        ("n", (("xs", "xs[1:]"),)),
        ("m", (("xs", "xs[1:]"), ("n", "xs"))),
    ],
)
def test_arguments_past(name, expected):
    assert told(tuple(arguments_past(PASSED, name).items())) == expected


@pytest.mark.parametrize(
    ("isolated", "local", "expected"),
    [
        (
            None,
            [],
            "<string>:1:1: x is not assigned here; assign it before this line",
        ),
        (
            "charge",
            ["x"],
            "<string>:1:1: x is not assigned here; assign it before this line",
        ),
        (
            "charge",
            ["y"],
            (
                "<string>:1:1: x is outside charge, which distributed_map runs as a child"
                ' execution that cannot read it; pass it with args={"x": x}'
            ),
        ),
    ],
)
def test_unassigned(isolated, local, expected):
    assert str(unassigned(NODE, isolated, local)) == expected


@pytest.mark.parametrize(
    ("expression", "bound", "expected"),
    [
        (node("type(e).__name__"), [], "type(e)"),
        (node("type(e).__name__"), ["e"], "type(e)"),
        # The module has a type of its own.
        (node("type(e).__name__"), ["type"], None),
        (node("type(e).name"), [], None),
        (node("e.__name__"), [], None),
        (node("a.type(e).__name__"), [], None),
        (node("f(e).__name__"), [], None),
        (node("type(e)"), [], None),
    ],
)
def test_class_name_of(expression, bound, expected):
    assert told(class_name_of(expression, bound)) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("(a, b)"), "<string>:1:1: JSON has no tuples; write a list: [a, b]"),
        (
            node("{x for x in xs}"),
            (
                "<string>:1:1: JSON has lists only; write a list comprehension:"
                " [x for x in xs]"
            ),
        ),
        (
            node("(x for x in xs)"),
            (
                "<string>:1:1: JSON has lists only; write a list comprehension:"
                " [x for x in xs]"
            ),
        ),
        (
            node("a.b"),
            '<string>:1:1: attributes are not supported; read a key with x["key"]',
        ),
        (
            node("lambda: 1"),
            (
                "<string>:1:1: lambda is not supported; define the function with def for"
                " parallel() or a map, or write the expression where it is used"
            ),
        ),
        (
            node("(x := 1)"),
            (
                "<string>:1:2: assignment expressions are not supported; assign the value"
                " on a line of its own first"
            ),
        ),
        (node("{a, b}"), "<string>:1:1: JSON has lists only; write a list: [a, b]"),
        (
            ast.Starred(ast.Name("a")),
            "<string>:1:1: unpacking with * is not supported; write the items out",
        ),
        # Python has these from 3.14 on.
        (
            type("TemplateStr", (ast.expr,), {})(),
            (
                "<string>:1:1: t-strings are not supported; write an f-string:"
                ' f"order {id}"'
            ),
        ),
        (
            ast.Await(ast.Name("a")),
            "<string>:1:1: await is not supported; call task() on a line of its own",
        ),
        (
            node("(yield)"),
            "<string>:1:2: yield is not supported; return a list",
        ),
        (
            node("(yield from a)"),
            "<string>:1:2: yield from is not supported; return a list",
        ),
        # Any other.
        (ast.Slice(), "<string>:1:1: Slice expressions are not supported"),
    ],
)
def test_unsupported(expression, expected):
    assert str(unsupported(expression)) == expected


@pytest.mark.parametrize(
    ("value", "expected"), [(N, NUMBER), (NONE, NULL), (XS, ARRAY)]
)
def test_known_kind(value, expected):
    assert known_kind(NODE, value, "list", "why") == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            X,
            (
                "<string>:1:1: why, so the type of x must be known; annotate it where it"
                " is assigned: x: list = ..."
            ),
        ),
        (
            js("$states.context.Execution.Input"),
            (
                "<string>:1:1: why, so the type of x must be known; annotate the"
                " parameter: def ...(x: list)"
            ),
        ),
        (
            O,
            (
                "<string>:1:1: x may be null | number; narrow it first with"
                " isinstance(x, ...) or x is not None"
            ),
        ),
    ],
)
def test_known_kind_of_what_has_none(value, expected):
    assert str(known_kind(NODE, value, "list", "why")) == expected


@pytest.mark.parametrize(("value", "expected"), [(S, S), (X, X)])
def test_of_kind(value, expected):
    assert of_kind(NODE, value, STRING, "the rule") == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (N, "<string>:1:1: x is a number; the rule"),
        (L, "<string>:1:1: x is an array; the rule"),
        (
            js("$x", type=Type(frozenset({STRING, NULL}))),
            (
                "<string>:1:1: x may be null | string; narrow it first with"
                " isinstance(x, ...) or x is not None"
            ),
        ),
    ],
)
def test_of_kind_of_another(value, expected):
    assert str(of_kind(NODE, value, STRING, "the rule")) == expected


@pytest.mark.parametrize(("value", "expected"), [(N, N), (X, X)])
def test_numeric(value, expected):
    assert numeric(NODE, value, "-") == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            S,
            (
                "<string>:1:1: x is a string, and - takes numbers; convert it with"
                " float(x)"
            ),
        ),
        (
            T,
            (
                "<string>:1:1: x is a boolean, and - takes numbers; convert it with"
                " float(x)"
            ),
        ),
        (
            O,
            (
                "<string>:1:1: x may be null | number; narrow it first with"
                " isinstance(x, ...) or x is not None"
            ),
        ),
    ],
)
def test_numeric_of_another(value, expected):
    assert str(numeric(NODE, value, "-")) == expected


@pytest.mark.parametrize(("value", "expected"), [(XS, XS), (L, L), (X, X)])
def test_numbers(value, expected):
    assert numbers(NODE, value, "sum") == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            WORDS,
            (
                "<string>:1:1: the items of x are string; sum() takes numbers here, as"
                " JSONata's $sum does"
            ),
        ),
        (
            js("$x", type=of(ARRAY, items=MAYBE)),
            (
                "<string>:1:1: the items of x are null | number; sum() takes numbers here,"
                " as JSONata's $sum does"
            ),
        ),
        (N, "<string>:1:1: x is a number; sum() takes a list of numbers"),
        (
            P,
            (
                "<string>:1:1: x may be array | null; narrow it first with"
                " isinstance(x, ...) or x is not None"
            ),
        ),
    ],
)
def test_numbers_of_what_holds_others(value, expected):
    assert str(numbers(NODE, value, "sum")) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (X, "None"),
        (L, "None"),
        # It may be the list it is taken for.
        (E, "None"),
        (S, "<string>:1:1: x is a string; the rule"),
        (O, "<string>:1:1: x is a null | number; the rule"),
    ],
)
def test_container(value, expected):
    assert str(container(NODE, value, ARRAY, "the rule")) == expected


@pytest.mark.parametrize(("value", "expected"), [(D, D), (X, X)])
def test_unpacked_dict(value, expected):
    assert unpacked_dict(NODE, value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (L, "<string>:1:1: x is an array; ** unpacks dicts"),
        (
            js("$x", type=Type(frozenset({OBJECT, NULL}))),
            (
                "<string>:1:1: x may be null | object; narrow it first with"
                " isinstance(x, ...) or x is not None"
            ),
        ),
    ],
)
def test_unpacked_dict_of_another(value, expected):
    assert str(unpacked_dict(NODE, value)) == expected


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        (
            [],
            Expr(
                "{}",
                {},
                type=Type(frozenset({OBJECT}), fields=()),
                defined=True,
                total=True,
            ),
        ),
        # A key written again keeps its place and takes the later value.
        (
            [("a", N), ("b", ONE), ("a", TWO)],
            Expr(
                "{'a': 2, 'b': 1}",
                {"a": 2, "b": 1},
                type=Type(
                    frozenset({OBJECT}), values=NUM, fields=(("a", NUM), ("b", NUM))
                ),
                defined=True,
                total=True,
            ),
        ),
        # A JSON value is a copy already.
        ([(None, D)], D),
        ([(None, X)], js("$x", "x", type=DICT, defined=True, total=True)),
        # $merge gives a later object precedence.
        ([(None, D), (None, X)], js("$merge([$d, $x])", "d x", type=DICT)),
        (
            [("a", N), ("b", ONE), (None, D), ("a", TWO)],
            js("$merge([{'a': $n, 'b': 1}, $d, {'a': 2}])", "n d", type=DICT),
        ),
        ([("a", ONE), (None, D)], js("$merge([{'a': 1}, $d])", "d", type=DICT)),
    ],
)
def test_mapping(entries, expected):
    assert mapping(entries) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [([], js("[]")), ([L, SUM, ONES], js("[$l, $n + $m, [1]]", "l n m"))],
)
def test_listed_as_written(values, expected):
    assert listed_as_written(values) == expected


@pytest.mark.parametrize(("key", "expected"), [(node("'a'"), "a"), (node("''"), "")])
def test_object_key(key, expected):
    assert object_key(key) == expected


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (
            node("1"),
            "<string>:1:1: JSON object keys are strings; write the key in quotes",
        ),
        (
            NODE,
            "<string>:1:1: JSON object keys are strings; write the key in quotes",
        ),
    ],
)
def test_object_key_of_no_text(key, expected):
    assert str(object_key(key)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (X, "None"),
        (L, "None"),
        (P, "None"),
        (O, "None"),
        (
            E,
            (
                "<string>:1:1: x may be array | number, and a list is tested by whether it"
                " has items, any other value by $boolean: test isinstance(x, list) first,"
                " or compare what the test asks"
            ),
        ),
    ],
)
def test_check_tested(value, expected):
    assert str(check_tested(NODE, value)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            L,
            js(
                "$count($l) > 0",
                "l",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            FAILING,
            js(
                "$count($number($s)) > 0",
                "s",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
            ),
        ),
        (EMPTY, NO),
    ],
)
def test_has_items(value, expected):
    assert has_items(value) == expected


# $boolean of a list is that of its items, and of any other value what Python
# takes it for.
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (T, T),
        (
            N,
            js(
                "$boolean($n)",
                "n",
                type=BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            MISSING,
            js("$boolean($o.a)", "o", type=BOOL, boolean=True, total=True),
        ),
        (
            L,
            js(
                "$count($l) > 0",
                "l",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            P,
            js(
                "$p != null and $count($p) > 0",
                "p",
                AND,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            js("$o.a", "o", type=NULLABLE, total=True),
            js(
                "($v := $o.a; $v != null and $count($v) > 0)",
                "o",
                type=BOOL,
                boolean=True,
                total=True,
            ),
        ),
    ],
)
def test_truth(value, expected):
    assert truth(NODE, value, HERE) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            E,
            (
                "<string>:1:1: x may be array | number, and a list is tested by whether it"
                " has items, any other value by $boolean: test isinstance(x, list) first,"
                " or compare what the test asks"
            ),
        )
    ],
)
def test_truth_of_a_list_or_another(value, expected):
    assert str(truth(NODE, value, HERE)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (N, N),
        (X, X),
        (
            L,
            js(
                "$count($l) > 0",
                "l",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            P,
            js(
                "$p != null and $count($p) > 0",
                "p",
                AND,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_cast(value, expected):
    assert cast(NODE, value, HERE) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            E,
            (
                "<string>:1:1: x may be array | number, and a list is tested by whether it"
                " has items, any other value by $boolean: test isinstance(x, list) first,"
                " or compare what the test asks"
            ),
        )
    ],
)
def test_cast_of_a_list_or_another(value, expected):
    assert str(cast(NODE, value, HERE)) == expected


@pytest.mark.parametrize(
    ("expression", "names", "expected"),
    [
        (node("jsonata('$x > 1')"), JSONATA, True),
        (node("sfnx.jsonata('$x')"), JSONATA, True),
        (node("jsonata('$x')"), {}, False),
        (node("not jsonata('$x')"), JSONATA, False),
        (node("jsonata"), JSONATA, False),
        (node("len(s)"), JSONATA, False),
    ],
)
def test_written_test(expression, names, expected):
    assert written_test(expression, names) is expected


@pytest.mark.parametrize(
    ("expression", "value", "expected"),
    [
        (
            NODE,
            N,
            js("$not($n)", "n", type=BOOL, boolean=True, defined=True, total=True),
        ),
        (
            NODE,
            L,
            js(
                "$count($l) = 0",
                "l",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            NODE,
            P,
            js(
                "$not($p != null and $count($p) > 0)",
                "p",
                type=BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (NODE, YES, NO),
        # What jsonata() is given is the test as it is written.
        (
            node("jsonata('$e')"),
            E,
            js("$not($e)", "e", type=BOOL, boolean=True, defined=True, total=True),
        ),
    ],
)
def test_negation(expression, value, expected):
    assert negation(expression, value, JSONATA, HERE) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            E,
            (
                "<string>:1:1: x may be array | number, and a list is tested by whether it"
                " has items, any other value by $boolean: test isinstance(x, list) first,"
                " or compare what the test asks"
            ),
        )
    ],
)
def test_negation_of_a_list_or_another(value, expected):
    assert str(negation(NODE, value, JSONATA, HERE)) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("-1"), MINUS),
        (node("-0"), ZERO),
        (
            node("-0.5"),
            Expr("-0.5", -0.5, frozenset(), UNARY, NUM, defined=True, total=True),
        ),
        (node("-x"), None),
        (node("--1"), None),
        (node("-True"), None),
        (node("-'a'"), None),
    ],
)
def test_signed_number(expression, expected):
    assert signed_number(expression) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("+x"), "<string>:1:1: remove the unary +; write x"),
        (
            node("~x"),
            (
                "<string>:1:1: JSONata has no bitwise operators; compute it in a Lambda"
                " task"
            ),
        ),
        (
            node("-1e999"),
            "<string>:1:1: JSON numbers are finite; write a smaller number",
        ),
    ],
)
def test_signed_number_of_what_is_none(expression, expected):
    assert str(signed_number(expression)) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("a - b"), "-"),
        (node("a * b"), "*"),
        (node("a / b"), "/"),
        (node("a % b"), "%"),
        (node("a // b"), "//"),
        (node("a ** b"), "**"),
        (node("'a' * b"), "*"),
    ],
)
def test_arithmetic_symbol(expression, expected):
    assert arithmetic_symbol(expression) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (
            node("a | b"),
            (
                "<string>:1:1: JSONata has no bitwise or matrix operators; compute it in a"
                " Lambda task"
            ),
        ),
        (
            node("a @ b"),
            (
                "<string>:1:1: JSONata has no bitwise or matrix operators; compute it in a"
                " Lambda task"
            ),
        ),
        (
            node("'%s!' % x"),
            (
                "<string>:1:1: old-style % formatting is not supported; write an f-string:"
                " f'{x}!'"
            ),
        ),
    ],
)
def test_arithmetic_symbol_of_what_is_none(expression, expected):
    assert str(arithmetic_symbol(expression)) == expected


@pytest.mark.parametrize(
    ("found", "expected"), [([], []), ([None, 0, "", X], [False, True, True, True])]
)
def test_there(found, expected):
    assert there(found) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("sum(xs) / len(xs)"), "xs"),
        (node("sum(x['a']) / len( x['a'] )"), "x['a']"),
        (node("sum(xs) / len(ys)"), None),
        (node("sum(xs) // len(xs)"), None),
        (node("len(xs) / sum(xs)"), None),
        (node("max(xs) / len(xs)"), None),
        (node("sum(xs) / 2"), None),
        (node("1 / len(xs)"), None),
        (node("m.sum(xs) / len(xs)"), None),
        (node("sum(xs) / m.len(xs)"), None),
        (node("sum(xs, 1) / len(xs)"), None),
        (node("sum(xs) / len(xs, 1)"), None),
        (node("sum(xs, start=1) / len(xs)"), None),
        (node("sum(xs) / len(xs, k=1)"), None),
        (node("sum() / len()"), None),
    ],
)
def test_average_of(expression, expected):
    assert told(average_of(expression)) == expected


@pytest.mark.parametrize(
    ("symbol", "left", "right", "expected"),
    [
        ("-", N, M, js("$n - $m", "n m", ADD, NUM, defined=True)),
        ("*", N, SUM, js("$n * ($n + $m)", "n m", MULTIPLY, NUM, defined=True)),
        ("**", N, SUM, js("$power($n, $n + $m)", "n m", type=NUM, defined=True)),
        ("/", N, M, js("$n / $m", "n m", MULTIPLY, NUM, defined=True)),
        # Nothing keeps a zero out, as in Python.
        ("/", N, ZERO, js("$n / 0", "n", MULTIPLY, NUM, defined=True)),
        ("/", THREE, TWO, js("3 / 2", "", MULTIPLY, NUM, defined=True)),
        ("//", N, M, js("$floor($n / $m)", "n m", type=NUM, defined=True)),
        # Python's remainder has the sign of the divisor.
        (
            "%",
            N,
            M,
            js("$n - $m * $floor($n / $m)", "n m", ADD, NUM, defined=True),
        ),
        (
            "%",
            SUM,
            SUM,
            js(
                "$n + $m - ($n + $m) * $floor(($n + $m) / ($n + $m))",
                "n m",
                ADD,
                NUM,
                defined=True,
            ),
        ),
        (
            "%",
            RANDOM,
            N,
            js(
                "($v := $random(); $v - $n * $floor($v / $n))",
                "n",
                type=NUM,
                defined=True,
            ),
        ),
        # Whole numbers written in the source are worked out, rounded down.
        ("-", ONE, TWO, MINUS),
        ("//", MINUS, TWO, MINUS),
        ("//", THREE, TWO, ONE),
        ("%", MINUS, THREE, TWO),
        ("%", THREE, MINUS, ZERO),
        ("//", THREE, ZERO, js("$floor(3 / 0)", type=NUM, defined=True)),
        ("//", HALF, TWO, js("$floor(2.5 / 2)", type=NUM, defined=True)),
        ("%", THREE, HALF, js("3 - 2.5 * $floor(3 / 2.5)", "", ADD, NUM, defined=True)),
        (
            "//",
            Expr("9007199254740993", 2**53 + 1, type=NUM, defined=True, total=True),
            TWO,
            js("$floor(9007199254740993 / 2)", type=NUM, defined=True),
        ),
    ],
)
def test_arithmetic(symbol, left, right, expected):
    assert arithmetic(symbol, left, right, HERE) == expected


@pytest.mark.parametrize(
    ("expression", "left", "right", "expected"),
    [
        (node("x + y"), N, M, js("$n + $m", "n m", ADD, NUM, defined=True)),
        (node("x + y"), S, A, js("$s & 'a'", "s", ADD, TEXT, defined=True, total=True)),
        (
            node("x + y"),
            XS,
            WORDS,
            js(
                "$append($xs, $ws)",
                "xs ws",
                type=of(ARRAY, items=Type(frozenset({NUMBER, STRING}))),
                defined=True,
                total=True,
            ),
        ),
        # One known type tells the other.
        (node("x + y"), X, N, js("$x + $n", "x n", ADD, NUM, defined=True)),
        (
            node("x + y"),
            S,
            X,
            js("$s & $x", "s x", ADD, TEXT, defined=True, total=True),
        ),
        (
            node("x + y"),
            XS,
            X,
            js("$append($xs, $x)", "xs x", type=LIST, defined=True, total=True),
        ),
    ],
)
def test_addition(expression, left, right, expected):
    assert addition(expression, left, right) == expected


@pytest.mark.parametrize(
    ("expression", "left", "right", "expected"),
    [
        (
            node("x + y"),
            X,
            X,
            (
                "<string>:1:1: + adds numbers, joins strings or lists, so the type of x"
                " must be known; annotate it where it is assigned: x: float = ..."
            ),
        ),
        # A literal beside it suggests the type.
        (
            node("x['a'] + (y or [])"),
            X,
            X,
            (
                "<string>:1:1: + adds numbers, joins strings or lists, so the type of"
                " x['a'] must be known; assign it to an annotated variable first:"
                " value: list = x['a']"
            ),
        ),
        (
            node("(x if y else '') + (y or [])"),
            X,
            X,
            (
                "<string>:1:2: + adds numbers, joins strings or lists, so the type of"
                " x if y else '' must be known; assign it to an annotated variable first:"
                " value: str = x if y else ''"
            ),
        ),
        (
            node("x + y"),
            N,
            O,
            (
                "<string>:1:5: y may be null | number; narrow it first with"
                " isinstance(y, ...) or y is not None"
            ),
        ),
        (
            node("x + y"),
            S,
            N,
            (
                "<string>:1:1: + cannot join number and string; convert one side with"
                " str(...) or float(...)"
            ),
        ),
        (
            node("x + y"),
            D,
            X,
            "<string>:1:1: + takes numbers, strings or lists, not an object",
        ),
        (
            node("x + y"),
            T,
            T,
            "<string>:1:1: + takes numbers, strings or lists, not a boolean",
        ),
    ],
)
def test_addition_of_what_has_none(expression, left, right, expected):
    assert str(addition(expression, left, right)) == expected


@pytest.mark.parametrize(
    ("bindings", "types", "expected"),
    [
        ({"n": N, "x": X}, {}, {"n": N, "x": X}),
        (
            {"n": N, "x": X},
            {"x": TEXT, "y": NUM},
            {"n": N, "x": js("$x", "x", type=TEXT, defined=True, total=True)},
        ),
    ],
)
def test_retyped(bindings, types, expected):
    assert retyped(bindings, types) == expected


@pytest.mark.parametrize(
    ("proven", "operator", "expected"),
    [
        (({"x": NUM}, {"x": NOTHING}), ast.And(), {"x": NUM}),
        (({"x": NUM}, {"x": NOTHING}), ast.Or(), {"x": NOTHING}),
    ],
)
def test_proven_after(proven, operator, expected):
    assert proven_after(operator, proven) == expected


@pytest.mark.parametrize(
    ("test", "bindings", "expected"),
    [
        (node("x is None"), {"x": O}, ({"x": NOTHING}, {"x": NUM})),
        (node("x is not None"), {"x": O}, ({"x": NUM}, {"x": NOTHING})),
        (node("not x is None"), {"x": O}, ({"x": NUM}, {"x": NOTHING})),
        (node("isinstance(x, int)"), {"x": O}, ({"x": NUM}, {"x": NOTHING})),
        # Of an unknown type, nothing is known where the test does not hold.
        (node("isinstance(x, str)"), {"x": X}, ({"x": TEXT}, {})),
        (node("x is not None"), {"x": X}, ({}, {"x": NOTHING})),
        # and proves what each of its tests does where it holds, and or where
        # it does not.
        (
            node("x is not None and isinstance(x, list)"),
            {"x": js("$x", type=Type(frozenset({ARRAY, NUMBER, NULL})))},
            ({"x": LIST}, {}),
        ),
        (
            node("x is None or isinstance(x, list)"),
            {"x": js("$x", type=Type(frozenset({ARRAY, NUMBER, NULL})))},
            ({}, {"x": NUM}),
        ),
        (node("x == 1"), {"x": O}, ({}, {})),
        (node("y is None"), {"x": O}, ({}, {})),
        (node("x['a'] is None"), {"x": O}, ({}, {})),
    ],
)
def test_narrowing(test, bindings, expected):
    assert narrowing(test, bindings) == expected


# and and or read a missing operand as false.
@pytest.mark.parametrize(
    ("expression", "values", "expected"),
    [
        (
            node("x and y"),
            [N, S],
            js(
                "$n and $s",
                "n s",
                AND,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            node("x or y or x"),
            [MISSING, T, SUM],
            js(
                "$o.a or $t or $n + $m", "o t n m", OR, BOOL, boolean=True, defined=True
            ),
        ),
        (
            node("x and y"),
            [L, T],
            js(
                "$count($l) > 0 and $t",
                "l t",
                AND,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            node("x and y"),
            [js("$n or $m", "n m", OR, BOOL, True), T],
            js("($n or $m) and $t", "n m t", AND, BOOL, boolean=True, defined=True),
        ),
        # What jsonata() is given is the test as it is written.
        (
            node("jsonata('$e') and y"),
            [E, T],
            js(
                "$e and $t",
                "e t",
                AND,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (node("x and y"), [], YES),
        (node("x or y"), [], NO),
    ],
)
def test_junction(expression, values, expected):
    assert junction(expression, values, JSONATA, HERE) == expected


@pytest.mark.parametrize(
    ("expression", "values", "expected"),
    [
        (
            node("y and x"),
            [T, E],
            (
                "<string>:1:7: x may be array | number, and a list is tested by whether it"
                " has items, any other value by $boolean: test isinstance(x, list) first,"
                " or compare what the test asks"
            ),
        )
    ],
)
def test_junction_of_a_list_or_another(expression, values, expected):
    assert str(junction(expression, values, JSONATA, HERE)) == expected


@pytest.mark.parametrize(
    ("expression", "values", "expected"),
    [
        # Tests alone are a test.
        (
            node("x or y"),
            [T, YES],
            js(
                "$t or true",
                "t",
                OR,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            node("x or y"),
            [S, N],
            js(
                "$s ? $s : $n",
                "s n",
                CONDITIONAL,
                Type(frozenset({STRING, NUMBER})),
                defined=True,
                total=True,
            ),
        ),
        (
            node("x and y"),
            [S, X],
            js("$s ? $x : $s", "s x", CONDITIONAL, defined=True, total=True),
        ),
        (
            node("x or y"),
            [MISSING, N],
            js("$o.a ? $o.a : $n", "o n", CONDITIONAL, total=True),
        ),
        # A value longer than a path is written once.
        (
            node("x or y"),
            [SUM, N],
            js("($v := ($n + $m); $v ? $v : $n)", "n m", type=NUM, defined=True),
        ),
        (
            node("x or y or x"),
            [N, M, S],
            js(
                "$n ? $n : $m ? $m : $s",
                "n m s",
                CONDITIONAL,
                Type(frozenset({STRING, NUMBER})),
                defined=True,
                total=True,
            ),
        ),
        # or never gives None.
        (
            node("x or y"),
            [P, ONES],
            js(
                "$p != null and $count($p) > 0 ? $p : [1]",
                "p",
                CONDITIONAL,
                LIST,
                defined=True,
                total=True,
            ),
        ),
        (
            node("x or y"),
            [js("$z", "z", type=NOTHING, defined=True, total=True), N],
            js("$z ? $z : $n", "z n", CONDITIONAL, NUM, defined=True, total=True),
        ),
        (
            node("x and y"),
            [O, S],
            js(
                "$o ? $s : $o",
                "o s",
                CONDITIONAL,
                Type(frozenset({STRING, NUMBER, NULL})),
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_chosen(expression, values, expected):
    assert chosen(expression, values, JSONATA, HERE) == expected


@pytest.mark.parametrize(
    ("expression", "values", "expected"),
    [
        (
            node("x or y"),
            [E, N],
            (
                "<string>:1:1: x may be array | number, and a list is tested by whether it"
                " has items, any other value by $boolean: test isinstance(x, list) first,"
                " or compare what the test asks"
            ),
        )
    ],
)
def test_chosen_of_a_list_or_another(expression, values, expected):
    assert str(chosen(expression, values, JSONATA, HERE)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (N, False),
        (js("$states.context.Execution.Input"), False),
        (js("$入力.名前"), False),
        (js("$x[0]"), True),
        (js("$x.`a b`"), True),
        (SUM, True),
        (ONE, True),
    ],
)
def test_longer(value, expected):
    assert longer(value) is expected


@pytest.mark.parametrize(
    ("expression", "moments", "expected"),
    [
        (node("a < b"), [False, False], "None"),
        (node("a in b"), [False, False], "None"),
        (node("a == b != c < d <= e > f >= g"), [True] * 7, "None"),
        (
            node("a is b"),
            [True, True],
            "<string>:1:1: datetimes are compared with ==, !=, <, <=, > and >=",
        ),
        (
            node("a < b in c"),
            [True, True, False],
            "<string>:1:1: datetimes are compared with ==, !=, <, <=, > and >=",
        ),
        (
            node("a < b"),
            [True, False],
            (
                "<string>:1:5: b is not a datetime; a datetime is compared only with"
                " another"
            ),
        ),
        (
            node("a < b < c"),
            [False, True, False],
            (
                "<string>:1:1: a is not a datetime; a datetime is compared only with"
                " another"
            ),
        ),
    ],
)
def test_datetimes_compared(expression, moments, expected):
    assert str(datetimes_compared(expression, moments)) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("d.get('a')"), ("d", "'a'")),
        (node("x['k'].get(a)"), ("x['k']", "a")),
        (node("d.get('a', 1)"), None),
        (node("d.get()"), None),
        (node("d.get('a', default=1)"), None),
        (node("d.pop('a')"), None),
        (node("get('a')"), None),
        (node("d"), None),
    ],
)
def test_defaultless(expression, expected):
    assert told(defaultless(expression)) == expected


# = of nothing and of null with another value are both false.
@pytest.mark.parametrize(
    ("one", "other", "expected"),
    [
        (Compared(NODE, X, MISSING), A, MISSING),
        (Compared(NODE, X, MISSING), ONE, MISSING),
        (Compared(NODE, X, MISSING), HALF, MISSING),
        (Compared(NODE, X, MISSING), YES, MISSING),
        (Compared(NODE, X, MISSING), NONE, X),
        (Compared(NODE, X, MISSING), N, X),
        (Compared(NODE, X, MISSING), ONES, X),
        (Compared(NODE, X), A, X),
    ],
)
def test_compared_with(one, other, expected):
    assert compared_with(one, other) == expected


@pytest.mark.parametrize(
    ("operators", "operands", "expected"),
    [
        ([], [Compared(NODE, N)], YES),
        (
            [ast.Lt()],
            [Compared(NODE, N), Compared(OTHER, M)],
            js("$n < $m", "n m", COMPARE, BOOL, boolean=True, defined=True),
        ),
        (
            [ast.Lt(), ast.LtE()],
            [Compared(NODE, ONE), Compared(OTHER, N), Compared(NODE, M)],
            js("1 < $n and $n <= $m", "n m", AND, BOOL, boolean=True, defined=True),
        ),
        # A value that changes is the same one on both of its sides.
        (
            [ast.Lt(), ast.Lt()],
            [Compared(NODE, N), Compared(OTHER, RANDOM), Compared(NODE, M)],
            js(
                "($v := $random(); $n < $v and $v < $m)",
                "n m",
                type=BOOL,
                boolean=True,
                defined=True,
            ),
        ),
        (
            [ast.Eq(), ast.Lt(), ast.Lt()],
            [
                Compared(NODE, N),
                Compared(OTHER, M),
                Compared(OTHER, RANDOM),
                Compared(NODE, ONE),
            ],
            js(
                "$n = $m and ($v := $random(); $m < $v and $v < 1)",
                "n m",
                AND,
                BOOL,
                boolean=True,
                defined=True,
            ),
        ),
        # The last one is written once.
        (
            [ast.Lt()],
            [Compared(NODE, N), Compared(OTHER, RANDOM)],
            js("$n < $random()", "n", COMPARE, BOOL, boolean=True, defined=True),
        ),
        # An operator with no operand after it.
        ([ast.Lt()], [Compared(NODE, N)], YES),
    ],
)
def test_chain(operators, operands, expected):
    assert chained(operators, operands, HERE) == expected


@pytest.mark.parametrize(
    ("operators", "operands", "expected"),
    [
        (
            [ast.Lt(), ast.Lt()],
            [Compared(NODE, N), Compared(NODE, M), Compared(OTHER, L)],
            "<string>:1:1: y is an array; JSONata orders only numbers and strings",
        ),
        (
            [ast.Lt(), ast.Lt()],
            [Compared(NODE, N), Compared(NODE, RANDOM), Compared(OTHER, L)],
            "<string>:1:1: y is an array; JSONata orders only numbers and strings",
        ),
    ],
)
def test_chain_of_what_has_no_order(operators, operands, expected):
    assert str(chained(operators, operands, HERE)) == expected


@pytest.mark.parametrize(
    ("operator", "one", "other", "expected"),
    [
        (
            ast.Eq(),
            Compared(NODE, N),
            Compared(OTHER, S),
            js(
                "$n = $s",
                "n s",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            ast.GtE(),
            Compared(NODE, N),
            Compared(OTHER, M),
            js("$n >= $m", "n m", COMPARE, BOOL, boolean=True, defined=True),
        ),
        (
            ast.In(),
            Compared(NODE, N),
            Compared(OTHER, L),
            js(
                "$n in $l",
                "n l",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            ast.NotIn(),
            Compared(NODE, N),
            Compared(OTHER, L),
            js(
                "$not($n in $l)",
                "n l",
                type=BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            ast.Is(),
            Compared(NODE, X),
            Compared(node("None"), NONE),
            js(
                "$x = null",
                "x",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        # A missing value is neither None nor not None.
        (
            ast.IsNot(),
            Compared(NODE, MISSING),
            Compared(node("None"), NONE),
            js("$o.a != null", "o", COMPARE, BOOL, boolean=True, total=True),
        ),
        (
            ast.Is(),
            Compared(NODE, X, MISSING),
            Compared(node("True"), YES),
            js("$o.a = true", "o", COMPARE, BOOL, boolean=True, total=True),
        ),
        # != is false for a missing value, which is not False.
        (
            ast.IsNot(),
            Compared(NODE, X),
            Compared(node("False"), NO),
            js(
                "$not($x = false)",
                "x",
                type=BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_comparison(operator, one, other, expected):
    assert comparison(operator, one, other) == expected


@pytest.mark.parametrize(
    ("operator", "one", "other", "expected"),
    [
        (
            ast.Is(),
            Compared(NODE, N),
            Compared(OTHER, M),
            (
                "<string>:1:1: is compares with None, True or False only; compare values"
                " with =="
            ),
        ),
        (
            ast.IsNot(),
            Compared(NODE, N),
            Compared(node("1"), ONE),
            (
                "<string>:1:1: is compares with None, True or False only; compare values"
                " with =="
            ),
        ),
        (
            ast.NotIn(),
            Compared(NODE, N),
            Compared(OTHER, M),
            "<string>:1:1: y is a number; in looks into lists, dicts and strings",
        ),
    ],
)
def test_comparison_of_what_has_none(operator, one, other, expected):
    assert str(comparison(operator, one, other)) == expected


@pytest.mark.parametrize(
    ("operator", "one", "other", "expected"),
    [
        (
            ast.Lt(),
            Compared(NODE, N),
            Compared(OTHER, SUM),
            js("$n < $n + $m", "n m", COMPARE, BOOL, boolean=True, defined=True),
        ),
        (
            ast.LtE(),
            Compared(NODE, S),
            Compared(OTHER, A),
            js("$s <= 'a'", "s", COMPARE, BOOL, boolean=True, defined=True),
        ),
        (
            ast.Gt(),
            Compared(NODE, X),
            Compared(OTHER, N),
            js("$x > $n", "x n", COMPARE, BOOL, boolean=True, defined=True),
        ),
        (
            ast.GtE(),
            Compared(NODE, X),
            Compared(OTHER, X),
            js("$x >= $x", "x", COMPARE, BOOL, boolean=True, defined=True),
        ),
        # A key that is missing is null, which has no order.
        (
            ast.Lt(),
            Compared(NODE, X, MISSING),
            Compared(OTHER, ONE),
            js("$x < 1", "x", COMPARE, BOOL, boolean=True, defined=True),
        ),
    ],
)
def test_ordering(operator, one, other, expected):
    assert ordering(operator, one, other) == expected


@pytest.mark.parametrize(
    ("one", "other", "expected"),
    [
        (
            Compared(NODE, N),
            Compared(OTHER, S),
            (
                "<string>:1:1: a number and a string cannot be ordered; convert one side"
                " with str(...) or float(...)"
            ),
        ),
        (
            Compared(NODE, X),
            Compared(OTHER, NONE),
            "<string>:1:1: y is a null; JSONata orders only numbers and strings",
        ),
        (
            Compared(NODE, T),
            Compared(OTHER, N),
            "<string>:1:1: x is a boolean; JSONata orders only numbers and strings",
        ),
        (
            Compared(NODE, N),
            Compared(OTHER, O),
            (
                "<string>:1:1: y may be null | number; narrow it first with"
                " isinstance(y, ...) or y is not None"
            ),
        ),
    ],
)
def test_ordering_of_what_has_none(one, other, expected):
    assert str(ordering(ast.Lt(), one, other)) == expected


# = and != are both false where an operand is missing.
@pytest.mark.parametrize(
    ("operator", "one", "other", "expected"),
    [
        (
            ast.Eq(),
            Compared(NODE, MISSING),
            Compared(OTHER, N),
            js(
                "$o.a = $n",
                "o n",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            ast.Eq(),
            Compared(NODE, X, MISSING),
            Compared(OTHER, A),
            js(
                "$o.a = 'a'",
                "o",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            ast.Eq(),
            Compared(NODE, A),
            Compared(OTHER, X, MISSING),
            js(
                "'a' = $o.a",
                "o",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        # None is what get() gives for a missing key, which is not 'a'.
        (
            ast.NotEq(),
            Compared(NODE, X, MISSING),
            Compared(OTHER, A),
            js(
                "$x != 'a'",
                "x",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (ast.Eq(), Compared(NODE, ONE), Compared(OTHER, ONE), YES),
    ],
)
def test_equality(operator, one, other, expected):
    assert equality(operator, one, other) == expected


@pytest.mark.parametrize(
    ("left_node", "left", "right", "expected"),
    [
        (
            NODE,
            N,
            L,
            js(
                "$n in $l",
                "n l",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            NODE,
            S,
            D,
            js(
                "$exists($lookup($d, $s))",
                "d s",
                type=BOOL,
                boolean=True,
                defined=True,
            ),
        ),
        (
            node("'a'"),
            A,
            D,
            js(
                "$exists($d.a)",
                "d",
                type=BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        # A string written in the source asks for a key where nothing is known.
        (
            node("'a'"),
            A,
            X,
            js(
                "$exists($x.a)",
                "x",
                type=BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
        (
            node("'a'"),
            A,
            S,
            js("$contains($s, 'a')", "s", type=BOOL, boolean=True, defined=True),
        ),
        (
            node("'a'"),
            A,
            L,
            js(
                "'a' in $l",
                "l",
                COMPARE,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_membership(left_node, left, right, expected):
    assert membership(left_node, left, OTHER, right) == expected


@pytest.mark.parametrize(
    ("right", "expected"),
    [
        (N, "<string>:1:1: y is a number; in looks into lists, dicts and strings"),
        (
            X,
            (
                "<string>:1:1: in depends on the container, so the type of y must be"
                " known; annotate it where it is assigned: y: list = ..."
            ),
        ),
        (
            P,
            (
                "<string>:1:1: y may be array | null; narrow it first with"
                " isinstance(y, ...) or y is not None"
            ),
        ),
    ],
)
def test_membership_in_what_holds_nothing(right, expected):
    assert str(membership(NODE, N, OTHER, right)) == expected


# The fields of the Context Object are those of the Step Functions guide.
@pytest.mark.parametrize(
    ("parent", "name", "token_readable", "expected"),
    [
        (CONTEXT, "Execution", False, "None"),
        (CONTEXT.field("Execution"), "RedriveCount", False, "None"),
        (CONTEXT, "Task", True, "None"),
        (CONTEXT.field("Task"), "Token", False, "None"),
        (
            CONTEXT,
            "Task",
            False,
            (
                "<string>:1:1: the task token exists only in the arguments of a"
                " .waitForTaskToken, .sync or .sync:2 task"
            ),
        ),
        (
            CONTEXT,
            "Map",
            True,
            (
                "<string>:1:1: Map.Item is readable only where a Map selects its items;"
                " the function a map calls receives the item and its index"
            ),
        ),
        (
            CONTEXT,
            "StateMachines",
            False,
            (
                "<string>:1:1: the Context Object has no StateMachines here; did you mean"
                " StateMachine? (it has Execution, State, StateMachine, Task, Map)"
            ),
        ),
        (
            CONTEXT.field("StateMachine"),
            "Token",
            False,
            "<string>:1:1: the Context Object has no Token here (it has Id, Name)",
        ),
        (
            DICT,
            "a",
            False,
            "<string>:1:1: the Context Object has no a here (it has )",
        ),
    ],
)
def test_context_field(parent, name, token_readable, expected):
    assert str(context_field(NODE, parent, name, token_readable)) == expected


@pytest.mark.parametrize(
    ("value", "name", "expected"),
    [
        (X, "a", js("$x.a", "x", total=True)),
        (D, "a", js("$d.a", "d", total=True)),
        (
            CONTEXT_OBJECT,
            "Execution",
            js("$states.context.Execution", type=EXECUTION),
        ),
    ],
)
def test_key_read(value, name, expected):
    assert key_read(value, NODE, name, False) == expected


@pytest.mark.parametrize(
    ("value", "name", "expected"),
    [
        (
            CONTEXT_OBJECT,
            "Task",
            (
                "<string>:1:1: the task token exists only in the arguments of a"
                " .waitForTaskToken, .sync or .sync:2 task"
            ),
        )
    ],
)
def test_key_read_of_what_is_not_there(value, name, expected):
    assert str(key_read(value, NODE, name, False)) == expected


@pytest.mark.parametrize(
    ("expression", "value", "expected"),
    [
        (node("x['a']"), D, js("$d.a", "d", total=True)),
        (node("x['a']"), X, js("$x.a", "x", total=True)),
        # It may be the dict it is taken for.
        (
            node("x['a']"),
            js("$x", "x", type=Type(frozenset({OBJECT, NULL})), total=True),
            js("$x.a", "x", total=True),
        ),
    ],
)
def test_written_key(expression, value, expected):
    assert written_key(expression, value, "a", False) == expected


@pytest.mark.parametrize(
    ("expression", "value", "expected"),
    [
        (node("x['a']"), L, "<string>:1:1: x is an array; string keys look into dicts"),
        (node("x['a']"), S, "<string>:1:1: x is a string; string keys look into dicts"),
        (
            node("x['a']"),
            js("$states.context.StateMachine", type=CONTEXT.field("StateMachine")),
            "<string>:1:3: the Context Object has no a here (it has Id, Name)",
        ),
    ],
)
def test_written_key_of_what_has_none(expression, value, expected):
    assert str(written_key(expression, value, "a", False)) == expected


@pytest.mark.parametrize(
    ("expression", "value", "position", "expected"),
    [
        (
            node("x[y]"),
            js("$d", "d", type=of(OBJECT, values=NUM)),
            S,
            js("$lookup($d, $s)", "d s", type=NUM),
        ),
        (node("x[y]"), X, S, js("$lookup($x, $s)", "x s")),
        # JSONata counts a negative position from the end, as Python does.
        (node("x[y]"), XS, N, js("$xs[$n]", "xs n", type=NUM)),
        (node("x[y]"), XS, MINUS, js("$xs[-1]", "xs", type=NUM)),
        (node("x[y]"), X, N, js("$x[$n]", "x n")),
        (node("x[y]"), S, N, js("$substring($s, $n, 1)", "s n", type=TEXT)),
        # Of an unknown position, the container says what it is.
        (node("x[y]"), D, X, js("$lookup($d, $x)", "d x")),
        (node("x[y]"), XS, X, js("$xs[$x]", "xs x", type=NUM)),
        (node("x[y]"), S, X, js("$substring($s, $x, 1)", "s x", type=TEXT)),
        # Inside the brackets, the context is the item.
        (
            node("x[y]"),
            XS,
            LAST,
            js(
                "($v := ($length() - 1); $xs[$v])",
                "xs",
                type=NUM,
            ),
        ),
        (
            node("x[y]"),
            js("$append($xs, [9])", "xs", type=NUMS),
            LAST,
            js(
                "($v := $append($xs, [9]); $v_2 := ($length() - 1); $v[$v_2])",
                "xs",
                type=NUM,
            ),
        ),
    ],
)
def test_item_at(expression, value, position, expected):
    assert item_at(expression, value, position, HERE) == expected


@pytest.mark.parametrize(
    ("expression", "value", "position", "expected"),
    [
        (
            node("x[y]"),
            L,
            S,
            "<string>:1:1: x is an array; string keys look into dicts",
        ),
        (
            node("x[y]"),
            D,
            N,
            "<string>:1:1: x is an object; positions look into lists and strings",
        ),
        (
            node("x[y]"),
            N,
            X,
            "<string>:1:1: x is a number; positions look into lists and strings",
        ),
        (
            node("x[y]"),
            L,
            T,
            "<string>:1:3: y is a boolean; keys are strings and positions are numbers",
        ),
        (
            node("x[y]"),
            L,
            O,
            (
                "<string>:1:3: y may be null | number; narrow it first with"
                " isinstance(y, ...) or y is not None"
            ),
        ),
        (
            node("x[y]"),
            X,
            X,
            (
                "<string>:1:1: a variable key depends on the container, so the type of x"
                " must be known; annotate it where it is assigned: x: list = ..."
            ),
        ),
    ],
)
def test_item_at_of_what_has_none(expression, value, position, expected):
    assert str(item_at(expression, value, position, HERE)) == expected


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (sliced("x[::-1]"), True),
        (sliced("x[1::-1]"), False),
        (sliced("x[:2:-1]"), False),
        (sliced("x[::1]"), False),
        (sliced("x[:]"), False),
    ],
)
def test_backwards(key, expected):
    assert backwards(key) is expected


@pytest.mark.parametrize(
    ("value", "key", "expected"),
    [
        (L, sliced("x[1:]"), ARRAY),
        (S, sliced("x[:]"), STRING),
        (S, sliced("x[::-1]"), STRING),
    ],
)
def test_sliced_kind(value, key, expected):
    assert sliced_kind(NODE, value, key) == expected


@pytest.mark.parametrize(
    ("value", "key", "expected"),
    [
        (
            D,
            sliced("x[1:]"),
            "<string>:1:1: x is an object; slices take lists and strings",
        ),
        (
            X,
            sliced("x[1:]"),
            (
                "<string>:1:1: a slice depends on the type, so the type of x must be"
                " known; annotate it where it is assigned: x: list = ..."
            ),
        ),
        (
            L,
            sliced("x[::2]"),
            (
                "<string>:1:5: a slice takes no step other than xs[::-1]; loop with"
                " range() over the positions you need: for i in range(0, len(xs), 2):"
                " x = xs[i]"
            ),
        ),
        (
            L,
            sliced("x[1::-1]"),
            (
                "<string>:1:6: a slice takes no step other than xs[::-1]; loop with"
                " range() over the positions you need: for i in range(0, len(xs), 2):"
                " x = xs[i]"
            ),
        ),
    ],
)
def test_sliced_kind_of_what_has_none(value, key, expected):
    assert str(sliced_kind(NODE, value, key)) == expected


@pytest.mark.parametrize(
    ("bound", "expected"),
    [
        (node("1"), ("1", False)),
        (node("-1"), ("1", True)),
        (node("-(n + 1)"), ("n + 1", True)),
        (node("n - 1"), ("n - 1", False)),
        (node("--1"), ("-1", True)),
        (node("not n"), ("not n", False)),
    ],
)
def test_bound_written(bound, expected):
    assert told(bound_written(bound)) == expected


@pytest.mark.parametrize(
    ("value", "lower", "upper", "around", "expected"),
    [
        (XS, None, None, HERE, XS),
        (XS, Bound(ZERO, False), None, HERE, XS),
        (
            XS,
            Bound(ONE, False),
            None,
            HERE,
            js(
                "[$filter($xs, function($v, $i) { $i >= 1 })]",
                "xs",
                type=NUMS,
                constructor=True,
            ),
        ),
        # A 0 counted back from the end is the end.
        (
            XS,
            Bound(ZERO, True),
            None,
            HERE,
            js(
                "[$filter($xs, function($v, $i) { $i >= $count($xs) })]",
                "xs",
                type=NUMS,
                constructor=True,
            ),
        ),
        (
            XS,
            None,
            Bound(ONE, True),
            HERE,
            js(
                "[$filter($xs, function($v, $i) { $i < $count($xs) - 1 })]",
                "xs",
                type=NUMS,
                constructor=True,
            ),
        ),
        # Brackets would merge a single list; no name is hidden.
        (
            L,
            Bound(js("$i", "i", type=NUM), False),
            Bound(N, False),
            Around({}, ("v",)),
            js(
                "$append([], $filter($l, function($v_2, $i_2)"
                " { $i_2 >= $i and $i_2 < $n })[])",
                "l i n",
                type=LIST,
                constructor=True,
            ),
        ),
    ],
)
def test_items_between(value, lower, upper, around, expected):
    assert items_between(value, lower, upper, around) == expected


@pytest.mark.parametrize(
    ("holds_lists", "expected"),
    [
        (False, js("[$f($x)]", "x", type=LIST, constructor=True)),
        (True, js("$append([], $f($x)[])", "x", type=LIST, constructor=True)),
    ],
)
def test_as_list(holds_lists, expected):
    assert as_list(js("$f($x)", "x"), holds_lists, LIST) == expected


# $substring takes a start, negative from the end, and a length. A start back
# past the beginning is the beginning, so no more than the characters before
# the end are taken.
@pytest.mark.parametrize(
    ("lower", "upper", "expected"),
    [
        (None, None, S),
        (Bound(ONE, False), None, js("$substring($s, 1, $length($s))", "s", type=TEXT)),
        (None, Bound(TWO, False), js("$substring($s, 0, 2)", "s", type=TEXT)),
        (
            Bound(ONE, False),
            Bound(THREE, False),
            js("$substring($s, 1, 2)", "s", type=TEXT),
        ),
        (
            Bound(N, False),
            Bound(M, False),
            js("$substring($s, $n, $m - $n)", "s n m", type=TEXT),
        ),
        (
            None,
            Bound(ONE, True),
            js("$substring($s, 0, $length($s) - 1)", "s", type=TEXT),
        ),
        (
            Bound(ONE, False),
            Bound(ONE, True),
            js("$substring($s, 1, $length($s) - 2)", "s", type=TEXT),
        ),
        (Bound(TWO, True), None, js("$substring($s, -2, 2)", "s", type=TEXT)),
        (Bound(N, True), None, js("$substring($s, -$n, $n)", "s n", type=TEXT)),
        (
            Bound(THREE, True),
            Bound(ONE, True),
            js("$substring($s, -3, $min([2, $length($s) - 1]))", "s", type=TEXT),
        ),
        (
            Bound(ONE, True),
            Bound(THREE, True),
            js("$substring($s, -1, -2)", "s", type=TEXT),
        ),
        (
            Bound(THREE, True),
            Bound(TWO, False),
            js("$substring($s, -3, $min([5 - $length($s), 2]))", "s", type=TEXT),
        ),
    ],
)
def test_characters_between(lower, upper, expected):
    assert characters_between(S, lower, upper) == expected


@pytest.mark.parametrize(("call", "expected"), [(node("type(e)"), "e")])
def test_named_argument(call, expected):
    assert told(named_argument(call)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (node("type()"), "<string>:1:1: type() takes one argument: type(e).__name__"),
        (
            node("type(a, b)"),
            "<string>:1:1: type() takes one argument: type(e).__name__",
        ),
        (
            node("type(a, k=1)"),
            "<string>:1:1: type() takes one argument: type(e).__name__",
        ),
    ],
)
def test_named_argument_of_another_number(call, expected):
    assert str(named_argument(call)) == expected


@pytest.mark.parametrize(
    ("caught", "expected"),
    [(CAUGHT, js("$err.Error", "err", type=TEXT, total=True))],
)
def test_error_name(caught, expected):
    assert error_name(NODE, caught) == expected


@pytest.mark.parametrize(
    ("caught", "expected"),
    [
        (
            D,
            (
                "<string>:1:1: type(x).__name__ reads the name of a caught error here:"
                " except Exception as e: ... type(e).__name__"
            ),
        )
    ],
)
def test_error_name_of_another(caught, expected):
    assert str(error_name(NODE, caught)) == expected


@pytest.mark.parametrize(
    ("expression", "parameter", "expected"),
    [
        (
            NODE,
            True,
            (
                "why, so the type of x must be known; annotate the parameter:"
                " def ...(x: list)"
            ),
        ),
        (
            NODE,
            False,
            (
                "why, so the type of x must be known; annotate it where it is assigned:"
                " x: list = ..."
            ),
        ),
        (
            node("x['k']"),
            False,
            (
                "why, so the type of x['k'] must be known; assign it to an annotated"
                " variable first: value: list = x['k']"
            ),
        ),
    ],
)
def test_unknown(expression, parameter, expected):
    assert unknown(expression, "list", "why", parameter) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("x or []"), "list"),
        (node("x or [y for y in x]"), "list"),
        (node("x if y else ''"), "str"),
        (node("f'{x}' if y else z"), "str"),
        # The first one that suggests any.
        (node("x or '' or []"), "str"),
        (node("[] if '' else x"), "list"),
        (node("x or 1"), None),
        (node("x if [] else y"), None),
        (node("[]"), None),
        (NODE, None),
    ],
)
def test_written_kind(expression, expected):
    assert written_kind(expression) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "charge",
            (
                "charge() runs its body here, as states; call it on its own line, assign"
                " its result or return it: result = charge(...). A function whose body is"
                " one return of a value is called inside an expression"
            ),
        )
    ],
)
def test_direct_call(name, expected):
    assert direct_call(name) == expected


@pytest.mark.parametrize(
    ("expression", "declared", "expected"),
    [
        (
            node("x['k']"),
            MAYBE,
            (
                "x['k'] may be null | number; narrow it first with"
                " isinstance(x['k'], ...) or x['k'] is not None"
            ),
        )
    ],
)
def test_several(expression, declared, expected):
    assert several(expression, declared) == expected


@pytest.mark.parametrize(
    ("template", "values", "expected"),
    [
        ("", [], "f''"),
        ("%s", [NODE], "f'{x}'"),
        ("a %s-%d%i", [NODE, OTHER, node("x + 1")], "f'a {x}-{y}{x + 1}'"),
        ("100%%", [], "f'100%'"),
        ("%%s %s", [NODE], "f'%s {x}'"),
        # Braces of the text are written twice.
        ("{%s}", [NODE], "f'{{{x}}}'"),
        # Conversions an f-string writes in another way.
        ("%.2f", [NODE], None),
        ("%5s", [NODE], None),
        ("%r", [NODE], None),
        ("%(a)s", [NODE], None),
        ("50%", [], None),
        # Another number of values.
        ("%s", [], None),
        ("%s", [NODE, OTHER], None),
        ("a", [NODE], None),
    ],
)
def test_as_fstring(template, values, expected):
    assert as_fstring(template, values) == expected


@pytest.mark.parametrize(
    ("template", "right", "expected"),
    [
        (
            "%s",
            NODE,
            "old-style % formatting is not supported; write an f-string: f'{x}'",
        ),
        (
            "%s-%s",
            node("(x, y)"),
            "old-style % formatting is not supported; write an f-string: f'{x}-{y}'",
        ),
        (
            "%.2f",
            NODE,
            (
                "old-style % formatting is not supported; write an f-string, such as"
                ' f"{n} items"'
            ),
        ),
    ],
)
def test_formatting(template, right, expected):
    assert formatting(template, right) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (node("isinstance(x, str)"), ("x", frozenset({STRING}))),
        (node("isinstance(x, float)"), ("x", frozenset({NUMBER}))),
        (
            node("isinstance(x, (int, bool, list, dict))"),
            ("x", frozenset({NUMBER, "boolean", ARRAY, OBJECT})),
        ),
        (node("x is None"), ("x", frozenset({NULL}))),
        (node("x is not None"), ("x", frozenset({NULL}))),
        (node("isinstance(x['k'], str)"), (None, frozenset())),
        (node("isinstance()"), (None, frozenset())),
        (node("isinstance(x)"), (None, frozenset())),
        (node("isinstance(x, tuple)"), (None, frozenset())),
        (node("isinstance(x, (str, tuple))"), (None, frozenset())),
        (node("isinstance(x, m.C)"), (None, frozenset())),
        (node("f(x, str)"), (None, frozenset())),
        (node("m.isinstance(x, str)"), (None, frozenset())),
        (node("x == None"), (None, frozenset())),
        (node("x is True"), (None, frozenset())),
        (node("x is y"), (None, frozenset())),
        (node("x['k'] is None"), (None, frozenset())),
        (node("x is None is None"), (None, frozenset())),
        (NODE, (None, frozenset())),
    ],
)
def test_tested(expression, expected):
    assert narrowed(expression) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (N, js("$string($n)", "n", type=TEXT, defined=True, total=True)),
        # Python gives the message of an error.
        (CAUGHT, js("$err.Cause", "err", type=TEXT, total=True)),
        (A, A),
        (ONE, text("1", "'1'")),
        (YES, text("true", "'true'")),
        (HALF, js("$string(2.5)", type=TEXT, defined=True, total=True)),
    ],
)
def test_text(value, expected):
    assert text_of(value) == expected


@pytest.mark.parametrize(
    ("value", "kind", "expected"),
    [
        (XS, ARRAY, js("$reverse($xs)", "xs", type=NUMS, defined=True)),
        (S, STRING, js("$join($reverse($split($s, '')), '')", "s", type=TEXT)),
    ],
)
def test_reversed_value(value, kind, expected):
    assert reversed_value(value, kind) == expected


# $keys gives one key as itself, and none as nothing.
@pytest.mark.parametrize(
    ("mapping", "expected"),
    [
        (
            D,
            js(
                "[$keys($d)]",
                "d",
                type=TEXTS,
                constructor=True,
                defined=True,
                total=True,
            ),
        ),
        (
            FAILING,
            js(
                "[$keys($number($s))]",
                "s",
                type=TEXTS,
                constructor=True,
                defined=True,
            ),
        ),
    ],
)
def test_keys_of(mapping, expected):
    assert keys_of(mapping) == expected


@pytest.mark.parametrize(
    ("bound", "expected"),
    [
        (Bound(TWO, False), 2),
        (Bound(TWO, True), 2),
        (Bound(HALF, False), None),
        (Bound(YES, False), None),
        (Bound(N, False), None),
    ],
)
def test_written(bound, expected):
    assert written(bound) == expected


@pytest.mark.parametrize(
    ("size", "bound", "expected"),
    [
        (N, Bound(TWO, False), TWO),
        (N, Bound(TWO, True), js("$n - 2", "n", ADD, NUM, defined=True)),
    ],
)
def test_offset(size, bound, expected):
    assert offset(size, bound) == expected


@pytest.mark.parametrize(
    ("bound", "expected"),
    [
        (Bound(N, False), N),
        (Bound(ONE, True), MINUS),
        (Bound(N, True), js("-$n", "n", UNARY, NUM)),
        (Bound(SUM, True), js("-($n + $m)", "n m", UNARY, NUM)),
    ],
)
def test_signed(bound, expected):
    assert signed(bound) == expected


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (ONE, TWO, MINUS),
        (N, ZERO, N),
        (ZERO, N, js("0 - $n", "n", ADD, NUM, defined=True)),
        (N, SUM, js("$n - ($n + $m)", "n m", ADD, NUM, defined=True)),
        (HALF, TWO, js("2.5 - 2", "", ADD, NUM, defined=True)),
    ],
)
def test_difference(left, right, expected):
    assert difference(left, right) == expected


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (ONE, TWO, THREE),
        (N, ZERO, N),
        (ZERO, N, N),
        (N, SUM, js("$n + ($n + $m)", "n m", ADD, NUM, defined=True)),
        (HALF, TWO, js("2.5 + 2", "", ADD, NUM, defined=True)),
    ],
)
def test_sum_of(left, right, expected):
    assert sum_of(left, right) == expected


@pytest.mark.parametrize(
    ("kind", "expected"), [(None, True), (LIST, True), (EITHER, True), (NUM, False)]
)
def test_may_be_list(kind, expected):
    assert may_be_list(kind) is expected


@pytest.mark.parametrize(
    ("taken", "expected"),
    [
        (set(), "v"),
        ({"w", "v_2"}, "v"),
        ({"v"}, "v_2"),
        ({"v", "v_2", "v_3"}, "v_4"),
    ],
)
def test_unused(taken, expected):
    assert unused("v", taken) == expected


@pytest.mark.parametrize(
    ("tests", "expected"),
    [
        ([], YES),
        ([N], N),
        (
            [T, PICKED, T],
            js(
                "$t and ($t ? $n : $m) and $t",
                "t n m",
                AND,
                BOOL,
                boolean=True,
                defined=True,
                total=True,
            ),
        ),
    ],
)
def test_conjunction(tests, expected):
    assert conjunction(tests) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [(NODE, True), (OTHER, False), (node("x.a"), False), (node("'x'"), False)],
)
def test_named(expression, expected):
    assert named(expression, "x") is expected


@pytest.mark.parametrize(
    ("parameters", "expected"),
    [
        (["a"], js("function($a) { $n + $m }", "n m")),
        (["b", "a"], js("function($b, $a) { $n + $m }", "n m")),
    ],
)
def test_function(parameters, expected):
    assert function(parameters, SUM) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (ZERO, True),
        (TWO, True),
        (MINUS, False),
        (HALF, False),
        # Not known here.
        (N, True),
        (A, True),
        (YES, True),
    ],
)
def test_whole_number(value, expected):
    assert whole_number(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(MINUS, -1), (HALF, 2.5), (YES, None), (A, None), (NONE, None), (N, None)],
)
def test_written_number(value, expected):
    assert written_number(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (A, "a"),
        (text("", "''"), ""),
        (ONE, None),
        (N, None),
        (js("'{% 1'"), None),
    ],
)
def test_written_text(value, expected):
    assert written_text(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (A, "a"),
        (ONE, "1"),
        (MINUS, "-1"),
        (YES, "true"),
        (NO, "false"),
        (NONE, "null"),
        # A double holds the whole numbers below 2**53 one by one.
        (
            Expr("9007199254740991", 2**53 - 1, type=NUM),
            "9007199254740991",
        ),
        (Expr("9007199254740992", 2**53, type=NUM), None),
        (HALF, None),
        (ONES, None),
        (N, None),
    ],
)
def test_known_text(value, expected):
    assert known_text(value) == expected


@pytest.mark.parametrize(
    ("amount", "back", "expected"),
    [
        (ONE, False, Bound(ONE, False)),
        (ONE, True, Bound(ONE, True)),
        (N, True, Bound(N, True)),
        # -0 is 0, the start.
        (ZERO, True, Bound(ZERO, False)),
        (ZERO, False, Bound(ZERO, False)),
    ],
)
def test_bound_at(amount, back, expected):
    assert bound_at(amount, back) == expected


@pytest.mark.parametrize(
    ("start", "upper", "expected"),
    [
        (Bound(ONE, False), None, "$length($s)"),
        (Bound(ONE, True), None, "1"),
        (Bound(ONE, False), Bound(THREE, False), "2"),
        (Bound(ONE, False), Bound(ONE, True), "$length($s) - 2"),
        (Bound(THREE, True), Bound(ONE, True), "$min([2, $length($s) - 1])"),
        (Bound(ONE, True), Bound(THREE, True), "-2"),
        (Bound(THREE, True), Bound(TWO, False), "$min([5 - $length($s), 2])"),
    ],
)
def test_size_between(start, upper, expected):
    length = js("$length($s)", "s", type=NUM, defined=True)
    assert size_between(length, start, upper).code == expected
