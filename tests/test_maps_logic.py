import pytest

from sfnx.expressions_logic import WRITTEN, Expr
from sfnx.jsontypes_logic import ARRAY, NULL, NUMBER, STRING, Type, of
from sfnx.maps_logic import (
    DISTRIBUTED_OPTIONS,
    INLINE_OPTIONS,
    CountOption,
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
    marked,
    marked_name,
    may_be_a_dict,
    option_key,
    options_of,
    parallel_of,
    parallel_result,
    parameters_of,
    placed,
    placed_in,
    placed_text,
    read_elsewhere,
    reads_at_start,
    writer_problem,
    written_items,
)
from sfnx.module_logic import Module
from tests.tables import (
    BOOL,
    DICT,
    LIST,
    NUM,
    NUMS,
    ONE,
    TEXT,
    D,
    L,
    N,
    S,
    X,
    called,
    function,
    js,
    node,
    told,
)

type State = dict[str, object]

AT = node("x")
CONTEXT = Module({}, {}, {}, {}, frozenset(), {}, {}, {}, {}, {})
VALUE = js("$states.context.Map.Item.Value")
INDEX = js("$states.context.Map.Item.Index")
CHILD = "$states.context.Execution.Input"
NAMED = {"b": S}
MARK = "__sfnx_item3_"
ITEM = js(f"${MARK}x", f"{MARK}x")
DONE: State = {"Type": "Succeed"}
PROCESSOR: State = {"StartAt": "a", "States": {"a": DONE}}
S3_PUT = "arn:aws:states:::s3:putObject"
LIST_OR_TEXT = Type(frozenset({ARRAY, STRING}), items=NUM)
NUMBER_OR_TEXT = Type(frozenset({NUMBER, STRING}))
NUMBER_OR_NONE = js("$n", type=Type(frozenset({NUMBER, NULL})))
PAIR = function("def f(x, i): pass")
KINDS = [TEXT, NUM]
SOURCE: State = {"Items": L}
INPUTS: State = {"ItemSelector": {"x": VALUE}}
MAX_2: State = {"MaxConcurrency": 2}
EXECUTION = '<string>:1:1: execution_type is "STANDARD" or "EXPRESS"'
ALL_THREE = (
    "<string>:1:1: result sets Resource and Arguments, WriterConfig, or all three"
)
TAKES_ITEMS = (
    "<string>:1:1: distributed_map takes the function, and the items unless source= "
    "reads them: distributed_map(charge, orders)"
)
EITHER = (
    "<string>:1:1: give the items either as the second argument or as source=, not "
    "both or neither"
)
LABEL = (
    "<string>:1:1: label is 1 to 40 characters without spaces, ? * < > { } [ ] : ; , "
    '\\ | ^ ~ $ # % & ` or "'
)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (node("'orders'"), "orders"),
        (node(repr("v" * 40)), "v" * 40),
        (node("'注文-1_a.b'"), "注文-1_a.b"),
        (node("'(a)/b=c+d!@'"), "(a)/b=c+d!@"),
    ],
)
def test_label(given, expected):
    assert label(given) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (node("''"), LABEL),
        (node(repr("v" * 41)), LABEL),
        (node("'a '"), LABEL),
        (node("'a?'"), LABEL),
        (node("'a*'"), LABEL),
        (node("'a<'"), LABEL),
        (node("'a>'"), LABEL),
        (node("'a{'"), LABEL),
        (node("'a}'"), LABEL),
        (node("'a['"), LABEL),
        (node("'a]'"), LABEL),
        (node("'a:'"), LABEL),
        (node("'a;'"), LABEL),
        (node("'a,'"), LABEL),
        (node("'a\\\\'"), LABEL),
        (node("'a|'"), LABEL),
        (node("'a^'"), LABEL),
        (node("'a~'"), LABEL),
        (node("'a$'"), LABEL),
        (node("'a#'"), LABEL),
        (node("'a%'"), LABEL),
        (node("'a&'"), LABEL),
        (node("'a`'"), LABEL),
        (node("'a\"'"), LABEL),
        (node("'a\\n'"), LABEL),
        (node("'a\\t'"), LABEL),
        (node("'a\\x7f'"), LABEL),
        (node("'a\\x9f'"), LABEL),
        (node("'a\\u3000'"), LABEL),
        (node("name"), "<string>:1:1: label is a literal string"),
        (node("1"), "<string>:1:1: label is a literal string"),
        (node("f'{name}'"), "<string>:1:1: label is a literal string"),
        (node("'a\\x01'"), LABEL),
    ],
)
def test_label_refused(given, expected):
    assert str(label(given)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (node("{'a': 1, 'b': x}"), [("a", "1"), ("b", "x")]),
        (node("{}"), []),
    ],
)
def test_entries_written(given, expected):
    assert told(entries_written(given, "args")) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            node("options"),
            "<string>:1:1: args is a dict written here: args={...}",
        ),
        (
            node("dict(a=1)"),
            "<string>:1:1: args is a dict written here: args={...}",
        ),
    ],
)
def test_entries_written_refused(given, expected):
    assert str(entries_written(given, "args")) == expected


@pytest.mark.parametrize(
    ("key", "name", "expected"),
    [
        (node("'anything'"), "args", "anything"),
        (node("'ReaderConfig'"), "source", "ReaderConfig"),
        (node("'MaxInputBytesPerBatch'"), "batch", "MaxInputBytesPerBatch"),
        (node("'WriterConfig'"), "result", "WriterConfig"),
        (
            node("'ItemsPath'"),
            "source",
            "<string>:1:1: source takes Arguments, ReaderConfig, Resource",
        ),
        (
            node("'BatchInput'"),
            "batch",
            "<string>:1:1: batch takes MaxInputBytesPerBatch, MaxItemsPerBatch",
        ),
        (
            node("'Bucket'"),
            "result",
            "<string>:1:1: result takes Arguments, Resource, WriterConfig",
        ),
        (node("a"), "args", "<string>:1:1: the keys of args are strings"),
        (node("1"), "args", "<string>:1:1: the keys of args are strings"),
        # {**d}, which has no key to point at.
        (None, "args", "<string>:1:1: the keys of args are strings"),
    ],
)
def test_option_key(key, name, expected):
    assert str(option_key(key, name, AT)) == expected


@pytest.mark.parametrize(
    ("entries", "name", "expected"),
    [
        (["ReaderConfig"], "source", "<string>:1:1: source needs Resource"),
        (["Resource"], "source", "None"),
        ([], "batch", "None"),
        ([], "args", "None"),
    ],
)
def test_entries_problem(entries, name, expected):
    assert str(entries_problem(entries, AT, name)) == expected


@pytest.mark.parametrize(
    ("writer", "expected"),
    [
        (
            {
                "Resource": S3_PUT,
                "Arguments": Expr(
                    "{'Bucket': 'b', 'Prefix': 'p'}", {"Bucket": "b", "Prefix": "p"}
                ),
            },
            "None",
        ),
        ({"WriterConfig": {"OutputType": "JSONL"}}, "None"),
        # Whatever the expression gives.
        ({"Resource": S3_PUT, "Arguments": D}, "None"),
        ({}, ALL_THREE),
        ({"Resource": S3_PUT}, ALL_THREE),
        ({"Arguments": D, "WriterConfig": {}}, ALL_THREE),
        (
            {"Resource": S3_PUT, "Arguments": Expr("{'Bucket': 'b'}", {"Bucket": "b"})},
            "<string>:1:1: the Arguments of result need Prefix",
        ),
        (
            {"Resource": S3_PUT, "Arguments": Expr("{}", {})},
            "<string>:1:1: the Arguments of result need Bucket, Prefix",
        ),
    ],
)
def test_writer_problem(writer, expected):
    assert str(writer_problem(writer, AT)) == expected


@pytest.mark.parametrize(
    ("call", "sourced", "expected"),
    [
        (called("distributed_map(f, xs)"), False, "xs"),
        (called("distributed_map(f, source={})"), True, None),
    ],
)
def test_written_items(call, sourced, expected):
    assert told(written_items(call, sourced)) == expected


@pytest.mark.parametrize(
    ("call", "sourced", "expected"),
    [
        (called("distributed_map()"), False, TAKES_ITEMS),
        (called("distributed_map(f, xs, 1)"), False, TAKES_ITEMS),
        (called("distributed_map(f)"), False, EITHER),
        (called("distributed_map(f, xs, source={})"), True, EITHER),
    ],
)
def test_written_items_refused(call, sourced, expected):
    assert str(written_items(call, sourced)) == expected


@pytest.mark.parametrize(
    ("name", "items", "expected"),
    [
        ("inline_map", js("$xs", type=NUMS), NUM),
        ("inline_map", L, None),
        ("inline_map", X, None),
        # A dict gives its values, whose types are not followed.
        ("distributed_map", D, None),
        ("inline_map", js("$x", type=LIST_OR_TEXT), NUM),
        ("parallel", L, None),
    ],
)
def test_item_type_of(name, items, expected):
    assert item_type_of(name, items, AT) == expected


@pytest.mark.parametrize(
    ("name", "items", "expected"),
    [
        (
            "inline_map",
            D,
            "<string>:1:1: x is an object; inline_map takes a list",
        ),
        (
            "distributed_map",
            S,
            "<string>:1:1: x is a string; distributed_map takes a list or a dict",
        ),
    ],
)
def test_item_type_of_refused(name, items, expected):
    assert str(item_type_of(name, items, AT)) == expected


@pytest.mark.parametrize(
    ("items", "expected"), [(D, True), (X, True), (L, False), (S, False)]
)
def test_may_be_a_dict(items, expected):
    assert may_be_a_dict(items) is expected


@pytest.mark.parametrize(
    ("parameters", "batched", "expected"),
    [
        (
            ["order", "rate"],
            False,
            {
                "order": js(f"{CHILD}.order", type=NUM, defined=True, total=True),
                "rate": js(f"{CHILD}.rate", defined=True, total=True),
            },
        ),
        (
            ["orders", "rate"],
            True,
            {
                "orders": js(f"{CHILD}.Items", type=NUMS),
                "rate": js(f"{CHILD}.BatchInput.rate"),
            },
        ),
        # A name JSONata does not take as it is.
        (
            ["注文"],
            False,
            {"注文": js(f"{CHILD}.`注文`", type=NUM, defined=True, total=True)},
        ),
        ([], False, {}),
    ],
)
def test_child_reads(parameters, batched, expected):
    assert child_reads(parameters, NUM, batched) == expected


@pytest.mark.parametrize(
    ("sizes", "expected"),
    [
        ({"MaxItemsPerBatch": Expr("10", 10)}, "None"),
        ({"MaxInputBytesPerBatch": Expr("262144", 262144)}, "None"),
        ({"MaxItemsPerBatch": Expr("300000", 300000)}, "None"),
        ({"MaxItemsPerBatch": N, "MaxInputBytesPerBatch": X}, "None"),
        (
            {},
            (
                "<string>:1:1: batch sets MaxItemsPerBatch, MaxInputBytesPerBatch or "
                "both"
            ),
        ),
        (
            {"MaxInputBytesPerBatch": Expr("262145", 262145)},
            "<string>:1:1: MaxInputBytesPerBatch is at most 262144",
        ),
        (
            {"MaxItemsPerBatch": Expr("-1", -1)},
            "<string>:1:1: MaxItemsPerBatch is a whole number from 0 or more",
        ),
        (
            {"MaxItemsPerBatch": N, "MaxInputBytesPerBatch": S},
            "<string>:1:1: MaxInputBytesPerBatch is a number, not a string",
        ),
    ],
)
def test_batch_problem(sizes, expected):
    assert str(batch_problem(sizes, AT)) == expected


WHOLE = "<string>:1:1: n is a whole number from 0 or more"
PERCENTAGE = "<string>:1:1: n is a number from 0 to 100"


@pytest.mark.parametrize(
    ("value", "high", "expected"),
    [
        (Expr("0", 0), None, "None"),
        (Expr("1000", 1000), None, "None"),
        (Expr("-1", -1), None, WHOLE),
        (Expr("1.5", 1.5), None, WHOLE),
        (Expr("0", 0), 100, "None"),
        (Expr("12.5", 12.5), 100, "None"),
        (Expr("100", 100), 100, "None"),
        (Expr("100.5", 100.5), 100, PERCENTAGE),
        (Expr("-1", -1), 100, PERCENTAGE),
        (N, 100, "None"),
        (X, None, "None"),
        (
            Expr("true", True, type=BOOL),
            None,
            "<string>:1:1: n is a number, not a boolean",
        ),
        (S, None, "<string>:1:1: n is a number, not a string"),
        (NUMBER_OR_NONE, None, "<string>:1:1: n is a number, not a null | number"),
        (L, None, "<string>:1:1: n is a number, not an array"),
    ],
)
def test_count_problem(value, high, expected):
    assert str(count_problem("n", value, high, AT)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (None, "STANDARD"),
        (node("'STANDARD'"), "STANDARD"),
        (node("'EXPRESS'"), "EXPRESS"),
        (node("'express'"), EXECUTION),
        (node("kind"), EXECUTION),
    ],
)
def test_execution_type_of(given, expected):
    assert str(execution_type_of(given)) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        # A Task reads the item it is entered with in the fields of AT_START.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Task",
                        "Arguments": {"x": ITEM},
                        "Assign": {"y": ITEM},
                        "Output": ITEM,
                        "Catch": [{"Output": ITEM}],
                    }
                },
            },
            True,
        ),
        (
            {
                "StartAt": "a",
                "States": {"a": {"Type": "Choice", "Choices": [{"Condition": ITEM}]}},
            },
            True,
        ),
        ({"StartAt": "a", "States": {"a": {"Type": "Map", "Items": ITEM}}}, True),
        ({"StartAt": "a", "States": {"a": {"Type": "Wait", "Seconds": ITEM}}}, False),
        # A state after it, whose input is another.
        (
            {
                "StartAt": "a",
                "States": {"a": DONE, "b": {"Type": "Succeed", "Output": ITEM}},
            },
            False,
        ),
        # A Parallel passes its input to each branch.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Parallel",
                        "Branches": [
                            {
                                "StartAt": "b",
                                "States": {"b": {"Type": "Succeed", "Output": ITEM}},
                            }
                        ],
                    }
                },
            },
            True,
        ),
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Parallel",
                        "Branches": [
                            PROCESSOR,
                            {
                                "StartAt": "b",
                                "States": {
                                    "b": {"Type": "Pass", "Next": "c"},
                                    "c": {"Type": "Succeed", "Output": ITEM},
                                },
                            },
                        ],
                    }
                },
            },
            False,
        ),
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Map",
                        "ItemProcessor": {
                            "StartAt": "b",
                            "States": {"b": {"Type": "Succeed", "Output": ITEM}},
                        },
                    }
                },
            },
            False,
        ),
        (PROCESSOR, True),
        ({}, True),
        (
            {"StartAt": "a", "States": {"a": {"Type": "Task", "TimeoutSeconds": ITEM}}},
            False,
        ),
        (
            {"StartAt": "a", "States": {"a": {"Type": "Map", "ItemSelector": ITEM}}},
            False,
        ),
    ],
)
def test_reads_at_start(definition, expected):
    assert reads_at_start(definition, MARK) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            {
                "Type": "Task",
                "Arguments": 1,
                "Assign": 2,
                "Output": 3,
                "Catch": 4,
                "Retry": 5,
            },
            ["Task", 5],
        ),
        ({"Choices": 1, "Items": 2, "Branches": 3, "MaxConcurrency": 4}, [4]),
    ],
)
def test_read_elsewhere(state, expected):
    assert read_elsewhere(state) == expected


@pytest.mark.parametrize(("serial", "expected"), [(3, "__sfnx_item3_")])
def test_mark_of(serial, expected):
    assert mark_of(serial) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (ITEM, True),
        ({"a": [1, f"{{% $f(${MARK}x) %}}"]}, True),
        ({"a": [js("$__sfnx_item31_x"), N]}, False),
        (MARK, False),
        ({}, False),
    ],
)
def test_marked(value, expected):
    assert marked(value, MARK) is expected


@pytest.mark.parametrize(("name", "expected"), [("x", "__sfnx_item3_x")])
def test_marked_name(name, expected):
    assert marked_name(MARK, name) == expected


@pytest.mark.parametrize(
    ("processor", "expected"),
    [
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Succeed", "Output": js(f"${MARK}x + $n", "x n")}
                },
            },
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Succeed",
                        "Output": js("$states.input.x + $n", "states n", WRITTEN),
                    }
                },
            },
        )
    ],
)
def test_placed(processor, expected):
    assert placed(processor, MARK) == expected


@pytest.mark.parametrize(
    ("leaf", "expected"),
    [
        (ITEM, js("$states.input.x", "states")),
        (N, N),
        (ONE, ONE),
        (1, 1),
        (None, None),
        ([ITEM, 1], [js("$states.input.x", "states"), 1]),
        ({"a": ITEM}, {"a": js("$states.input.x", "states")}),
        (f"{{% ${MARK}x %}}", "{% $states.input.x %}"),
    ],
)
def test_placed_in(leaf, expected):
    assert placed_in(leaf, MARK) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            f"$f(${MARK}x, ${MARK}order_2) & $n",
            "$f($states.input.x, $states.input.order_2) & $n",
        ),
        (f"${MARK}注文", "$states.input.`注文`"),
        ("$n", "$n"),
        ("$__sfnx_item31_x", "$__sfnx_item31_x"),
    ],
)
def test_placed_text(given, expected):
    assert placed_text(given, MARK) == expected


@pytest.mark.parametrize(
    ("call", "allowed", "expected"),
    [
        (
            called("inline_map(f, xs, max_concurrency=2, retry=[r])"),
            INLINE_OPTIONS,
            {"max_concurrency": "2", "retry": "[r]"},
        ),
        (
            called("distributed_map(f, source={}, label='a')"),
            DISTRIBUTED_OPTIONS,
            {"source": "{}", "label": "'a'"},
        ),
        (called("inline_map(f, xs)"), INLINE_OPTIONS, {}),
    ],
)
def test_options_of(call, allowed, expected):
    assert told(options_of(call, allowed)) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            called("inline_map(f, xs, label='a')"),
            "<string>:1:19: this map takes max_concurrency, retry=",
        ),
        (
            called("inline_map(f, xs, **options)"),
            "<string>:1:19: this map takes max_concurrency, retry=",
        ),
    ],
)
def test_options_of_refused(call, expected):
    assert str(options_of(call, INLINE_OPTIONS)) == expected


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (
            {
                "tolerated_failure_percentage": AT,
                "tolerated_failure_count": AT,
                "retry": AT,
                "max_concurrency": AT,
            },
            [
                CountOption("max_concurrency", "MaxConcurrency", None, AT),
                CountOption(
                    "tolerated_failure_count", "ToleratedFailureCount", None, AT
                ),
                CountOption(
                    "tolerated_failure_percentage",
                    "ToleratedFailurePercentage",
                    100,
                    AT,
                ),
            ],
        ),
        ({}, []),
    ],
)
def test_counts_written(found, expected):
    assert counts_written(found) == expected


INLINE = (
    "<string>:1:1: inline_map takes the function and the items: inline_map(charge, "
    "orders)"
)


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("inline_map(f, xs)"), "None"),
        (called("inline_map(f)"), INLINE),
        (called("inline_map(f, xs, 2)"), INLINE),
    ],
)
def test_inline_problem(call, expected):
    assert str(inline_problem(call)) == expected


ITEM_AND_INDEX = (
    "<string>:1:1: the function of inline_map takes the item, and its index if "
    "needed: def charge(order, index):"
)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (function("def f(x): pass"), "None"),
        (function("def f(x, i): pass"), "None"),
        (function("def f(): pass"), ITEM_AND_INDEX),
        (function("def f(x, i, y): pass"), ITEM_AND_INDEX),
    ],
)
def test_inline_function_problem(given, expected):
    assert str(inline_function_problem(given)) == expected


@pytest.mark.parametrize(
    ("given", "item_type", "expected"),
    [
        (function("def f(x, i): pass"), TEXT, [TEXT, NUM]),
        (function("def f(x: dict): pass"), None, [DICT]),
        (function("def f(x): pass"), None, [None]),
    ],
)
def test_inline_types(given, item_type, expected):
    assert inline_types(given, item_type, CONTEXT) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            function("def f(x: Order): pass"),
            (
                "<string>:1:10: annotate with float, str, bool, list, dict, None, "
                "list[X], dict[str, X], a union such as str | None, or a TypedDict class "
                "of this module"
            ),
        )
    ],
)
def test_inline_types_refused(given, expected):
    assert str(inline_types(given, None, CONTEXT)) == expected


@pytest.mark.parametrize(
    ("given", "counts", "expected"),
    [
        (
            function("def f(order, i): pass"),
            {"MaxConcurrency": 2},
            {
                "Type": "Map",
                "Items": L,
                "ItemSelector": {"order": VALUE, "i": INDEX},
                "MaxConcurrency": 2,
                "ItemProcessor": {
                    "ProcessorConfig": {"Mode": "INLINE"},
                    "StartAt": "a",
                    "States": {"a": DONE},
                },
            },
        ),
        (
            function("def f(order): pass"),
            {},
            {
                "Type": "Map",
                "Items": L,
                "ItemSelector": {"order": VALUE},
                "ItemProcessor": {
                    "ProcessorConfig": {"Mode": "INLINE"},
                    "StartAt": "a",
                    "States": {"a": DONE},
                },
            },
        ),
    ],
)
def test_inline_state(given, counts, expected):
    assert inline_state(given, L, counts, PROCESSOR) == expected


@pytest.mark.parametrize(
    ("mark", "expected"),
    [
        (
            None,
            {
                "x": js("$states.input.x", type=TEXT, defined=True, total=True),
                "i": js("$states.input.i", type=NUM, defined=True, total=True),
            },
        ),
        (
            MARK,
            {
                "x": js("$__sfnx_item3_x", type=TEXT, defined=True, total=True),
                "i": js("$__sfnx_item3_i", type=NUM, defined=True, total=True),
            },
        ),
    ],
)
def test_inline_reads(mark, expected):
    assert inline_reads(PAIR, KINDS, mark) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [(function("def f(x, i): pass"), ["x", "i"]), (function("def f(): pass"), [])],
)
def test_parameters_of(given, expected):
    assert parameters_of(given) == expected


ITEM_FIRST = (
    "<string>:1:1: the function of distributed_map takes the item first and then "
    'exactly the names in args=: def charge(order, rate): with args={"rate": rate}'
)


@pytest.mark.parametrize(
    ("given", "arguments", "expected"),
    [
        (function("def f(x): pass"), None, "None"),
        (function("def f(x, a, b): pass"), ["b", "a"], "None"),
        (function("def f(x, a): pass"), None, ITEM_FIRST),
        (function("def f(x): pass"), ["a"], ITEM_FIRST),
        (function("def f(x): pass"), ["x"], ITEM_FIRST),
        (function("def f(): pass"), None, ITEM_FIRST),
    ],
)
def test_distributed_function_problem(given, arguments, expected):
    assert str(distributed_function_problem(given, arguments)) == expected


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        (
            {"orders"},
            (
                "<string>:1:1: another distributed_map is labeled orders; give each its "
                "own label"
            ),
        ),
        ({"order"}, "None"),
    ],
)
def test_label_taken(labels, expected):
    assert str(label_taken("orders", labels, AT)) == expected


@pytest.mark.parametrize(
    ("arguments", "sizes", "items", "expected"),
    [
        (None, None, L, {"ItemSelector": {"a": VALUE}}),
        (NAMED, None, L, {"ItemSelector": {"a": VALUE, "b": S}}),
        (None, {"MaxItemsPerBatch": N}, L, {"ItemBatcher": {"MaxItemsPerBatch": N}}),
        (
            NAMED,
            {"MaxItemsPerBatch": N},
            L,
            {"ItemBatcher": {"MaxItemsPerBatch": N, "BatchInput": {"b": S}}},
        ),
        # A batch of the entries of a dict takes their values.
        (
            None,
            {"MaxItemsPerBatch": N},
            D,
            {"ItemBatcher": {"MaxItemsPerBatch": N}, "ItemSelector": VALUE},
        ),
        (
            {},
            {"MaxItemsPerBatch": N},
            None,
            {"ItemBatcher": {"MaxItemsPerBatch": N}},
        ),
    ],
)
def test_distributed_inputs(arguments, sizes, items, expected):
    assert distributed_inputs("a", arguments, sizes, items) == expected


@pytest.mark.parametrize(
    ("items", "reader", "expected"),
    [
        (L, None, {"Items": L}),
        (None, {"Resource": S}, {"ItemReader": {"Resource": S}}),
    ],
)
def test_distributed_source(items, reader, expected):
    assert distributed_source(items, reader) == expected


@pytest.mark.parametrize(
    ("name", "writer", "expected"),
    [
        (
            "orders",
            {"WriterConfig": D},
            {
                "Type": "Map",
                "Label": "orders",
                "Items": L,
                "ItemSelector": {"x": VALUE},
                "MaxConcurrency": 2,
                "ItemProcessor": {
                    "ProcessorConfig": {
                        "Mode": "DISTRIBUTED",
                        "ExecutionType": "EXPRESS",
                    },
                    "StartAt": "a",
                    "States": {"a": DONE},
                },
                "ResultWriter": {"WriterConfig": D},
            },
        ),
        (
            None,
            None,
            {
                "Type": "Map",
                "Items": L,
                "ItemSelector": {"x": VALUE},
                "MaxConcurrency": 2,
                "ItemProcessor": {
                    "ProcessorConfig": {
                        "Mode": "DISTRIBUTED",
                        "ExecutionType": "EXPRESS",
                    },
                    "StartAt": "a",
                    "States": {"a": DONE},
                },
            },
        ),
    ],
)
def test_distributed_state(name, writer, expected):
    made = distributed_state(name, SOURCE, INPUTS, MAX_2, "EXPRESS", PROCESSOR, writer)
    assert made == expected


@pytest.mark.parametrize(
    ("returned", "written_elsewhere", "expected"),
    [
        ([NUM], False, NUMS),
        ([NUM, TEXT], False, of(ARRAY, items=NUMBER_OR_TEXT)),
        ([None], False, LIST),
        ([], False, LIST),
        ([NUM], True, None),
    ],
)
def test_map_result(returned, written_elsewhere, expected):
    assert map_result(returned, written_elsewhere) == expected


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (called("parallel(f, g, retry=[r])"), "None"),
        (
            called("parallel()"),
            (
                "<string>:1:1: parallel takes the functions to run: parallel(email, "
                "audit)"
            ),
        ),
        (
            called("parallel(f, max_concurrency=1)"),
            "<string>:1:13: parallel takes only retry=",
        ),
        (called("parallel(f, **o)"), "<string>:1:13: parallel takes only retry="),
    ],
)
def test_branches_problem(call, expected):
    assert str(branches_problem(call)) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (function("def f(): pass"), "None"),
        (
            function("def f(x): pass"),
            (
                "<string>:1:1: a branch takes no parameters; f reads the variables around "
                "it instead"
            ),
        ),
    ],
)
def test_branch_function_problem(given, expected):
    assert str(branch_function_problem(given)) == expected


@pytest.mark.parametrize(
    ("branches", "expected"),
    [([PROCESSOR], {"Type": "Parallel", "Branches": [PROCESSOR]})],
)
def test_parallel_of(branches, expected):
    assert parallel_of(branches) == expected


@pytest.mark.parametrize(
    ("returned", "expected"),
    [
        (
            [[NUM], [TEXT, NUM]],
            Type(
                frozenset({ARRAY}),
                NUMBER_OR_TEXT,
                positions=(NUM, NUMBER_OR_TEXT),
            ),
        ),
        (
            [[NUM], []],
            Type(frozenset({ARRAY}), NUM, positions=(NUM, None)),
        ),
        (
            [[NUM], [None]],
            Type(frozenset({ARRAY}), None, positions=(NUM, None)),
        ),
    ],
)
def test_parallel_result(returned, expected):
    assert parallel_result(returned) == expected
