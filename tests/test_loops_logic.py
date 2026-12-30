import ast

import pytest

from sfnx.diagnostics_logic import CompileError
from sfnx.expressions_logic import ADD, COMPARE, Expr
from sfnx.jsontypes_logic import ARRAY, BOOLEAN, NUMBER, OBJECT, STRING, Type, of
from sfnx.locations_logic import Origin
from sfnx.loops_logic import (
    Counting,
    Flow,
    Loop,
    after_branches,
    bound_on_both,
    choice_of,
    counted_items,
    counter_problem,
    else_problem,
    ended,
    endless,
    first_added,
    functions_before,
    got_further,
    headers,
    items_rule,
    iterated_kind,
    joined,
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
    with_types,
    without_names,
)
from tests.tables import (
    BOOL,
    DICT,
    LIST,
    NUM,
    NUMS,
    TEXT,
    THREE,
    D,
    M,
    N,
    S,
    X,
    function,
    js,
    line,
    lines,
    node,
    told,
    written,
)

type State = dict[str, object]

A: State = {"Type": "Pass"}
B: State = {"Type": "Wait"}
F = function("def f(): pass")
G = function("def g(): pass")
XS = js("$xs", "xs", type=NUMS, defined=True, total=True)
I = js("$i", "i", type=NUM, defined=True, total=True)
FLAG = js("$x", "x", type=BOOL, boolean=True, defined=True, total=True)
RANDOM = js("$random()", "random", type=NUM, defined=True)
TEXT_OR_NUMBER = Type(frozenset({STRING, NUMBER}))

HERE = Flow({"n": N, "s": S}, {"n": NUM}, [(A, "Next")], {"f": F}, {"p"})

OTHERWISE = [(B, "Default")]
LEFT = Loop({}, frozenset(), [HERE], [])
OVER = Flow({"s": S}, {}, [(B, "Default")], {}, set())
LOOP = Loop({"a": NUM, "b": NUM})
HEAD: dict[str, Type | None] = {"a": NUM, "b": NUM}
NEEDED: dict[str, Type | None] = {"a": NUM, "b": TEXT, "c": NUM}
BOUND = {"x": FLAG, "n": N}
ASSIGNED = {"n"}
STARTED = ["b", "n"]
DEFINED = ["f"]
PAIR = ["a", "b"]
FOREVER = written(ast.While, "while True: pass")
ITEMS = node("xs")
SPELLINGS = {"_x": "x_2"}
NOTHING_READ: dict[str, Expr] = {}
COUNT = js("$count($xs)", "xs", type=NUM, defined=True, total=True)
ITEM = js("$xs[$i]", "xs i", type=NUM)
SMALLER = js("$i < $n", "i n", COMPARE, BOOL, True, defined=True)
LARGER = js("$i > $n", "i n", COMPARE, BOOL, True, defined=True)
TWO_LISTS = (
    "zip() takes two lists in a loop: for a, b in zip(xs, ys); for more, count with "
    "range: for i in range(len(xs))"
)
FROM_0 = (
    "enumerate() counts from 0; add the start to i in the body: for i, item in "
    "enumerate(items)"
)
NO_ELSE = (
    "<string>:3:5: loops with else are not supported; set a flag before break and "
    "test it after the loop"
)


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        ({"s", "x"}, Flow({"n": N}, {"n": NUM}, [(A, "Next")], {"f": F}, {"p"})),
        ([], HERE),
    ],
)
def test_without_names(names, expected):
    assert without_names(HERE, names) == expected


@pytest.mark.parametrize(
    ("bindings", "types", "expected"),
    [
        (
            {"n": N, "x": X},
            {"x": NUM, "y": NUM},
            {"n": N, "x": js("$x", "x", type=NUM, defined=True, total=True)},
        ),
        ({"n": N}, {"n": None}, {"n": js("$n", "n", defined=True, total=True)}),
        ({}, {"n": NUM}, {}),
    ],
)
def test_with_types(bindings, types, expected):
    assert with_types(bindings, types) == expected


@pytest.mark.parametrize(
    ("proven", "expected"),
    [
        (
            {"s": NUM},
            Flow(
                {"n": N, "s": js("$s", "s", type=NUM, defined=True, total=True)},
                {"n": NUM},
                [(B, "Default")],
                {"f": F},
                {"p"},
            ),
        ),
        (
            {},
            Flow({"n": N, "s": S}, {"n": NUM}, [(B, "Default")], {"f": F}, {"p"}),
        ),
    ],
)
def test_narrowed_flow(proven, expected):
    assert narrowed_flow(HERE, proven, OTHERWISE) == expected


@pytest.mark.parametrize(
    ("before", "more", "expected"),
    [({"a": NUM, "b": NUM}, {"b": TEXT}, {"a": NUM, "b": TEXT}), ({}, {}, {})],
)
def test_with_proven(before, more, expected):
    assert with_proven(before, more) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (
            FLAG,
            js("$x", "x", type=NUM, defined=True, total=True),
            js(
                "$x",
                "x",
                type=Type(frozenset({BOOLEAN, NUMBER})),
                defined=True,
                total=True,
            ),
        ),
        (FLAG, FLAG, FLAG),
        # Unknown on one path is unknown after them.
        (FLAG, js("$x", "x"), js("$x", "x", defined=True, total=True)),
    ],
)
def test_bound_on_both(first, second, expected):
    assert bound_on_both(first, second) == expected


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (
            [
                Flow(
                    {"n": N, "a": N, "x": XS},
                    {"n": NUM, "a": NUM},
                    [(A, "Next")],
                    {"f": F, "g": G},
                    {"p"},
                ),
                Flow(
                    {"n": js("$n", "n", type=TEXT, defined=True, total=True), "x": M},
                    {"n": TEXT},
                    [(B, "Next"), (B, "Default")],
                    {"f": F, "g": F, "h": G},
                    {"q"},
                ),
            ],
            Flow(
                {"n": js("$n", "n", type=TEXT_OR_NUMBER, defined=True, total=True)},
                {"n": TEXT_OR_NUMBER, "a": NUM},
                [(A, "Next"), (B, "Next"), (B, "Default")],
                {"f": F},
                {"p", "q", "a", "x", "g", "h"},
            ),
        ),
        ([HERE], HERE),
        ([], Flow({}, {}, [], {}, set())),
    ],
)
def test_after_branches(paths, expected):
    assert after_branches(paths) == expected


@pytest.mark.parametrize(
    ("bindings", "functions", "expected"),
    [
        (
            {"n": N, "a": js("$a", "a")},
            ["f"],
            Loop({"n": NUM, "a": None}, frozenset("f")),
        ),
        ({}, [], Loop({})),
    ],
)
def test_loop_from(bindings, functions, expected):
    assert loop_from(bindings, functions) == expected


@pytest.mark.parametrize(
    ("loops", "expected"),
    [
        ([Loop({}, frozenset("f")), Loop({}, frozenset("fg"))], [{"f"}, {"f", "g"}]),
        ([], []),
    ],
)
def test_functions_before(loops, expected):
    assert functions_before(loops) == expected


@pytest.mark.parametrize(
    ("loops", "expected"),
    [
        (
            [Loop({}, branched={"t", "u"}), Loop({}, branched={"t", "名"})],
            {"t", "u", "名"},
        ),
        # A loop without a branch keeps nothing from use.
        ([Loop({"n": NUM}, frozenset("f"))], set()),
        ([], set()),
    ],
)
def test_names_branched(loops, expected):
    assert names_branched(loops) == expected


@pytest.mark.parametrize(
    ("statement", "expected"), [(line("break"), [HERE]), (line("continue"), [])]
)
def test_leaving(statement, expected):
    assert leaving(LEFT, statement) == expected


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (
            ["s"],
            [
                Flow({}, {}, [(B, "Default")], {}, set()),
                Flow({"n": N}, {"n": NUM}, [(A, "Next")], {"f": F}, {"p"}),
            ],
        ),
    ],
)
def test_past_loop(names, expected):
    assert past_loop(LEFT, OVER, names) == expected


@pytest.mark.parametrize(
    ("attempts", "expected"),
    [
        (7, {"a": NUM, "b": TEXT, "c": NUM}),
        # The types that still change are unknown.
        (8, {"a": NUM, "b": None, "c": None}),
    ],
)
def test_widening(attempts, expected):
    assert widening(NEEDED, HEAD, attempts) == expected


NEEDED: dict[str, Type | None] = {"a": NUM, "b": TEXT, "c": NUM}


@pytest.mark.parametrize(
    ("needed", "expected"),
    [
        ({"a": NUM}, True),
        ({"a": NUM, "b": TEXT}, False),
        ({"a": None}, False),
        ({"c": NUM}, False),
        ({"c": None}, False),
        ({}, True),
    ],
)
def test_settled(needed, expected):
    assert settled(needed, LOOP) is expected


@pytest.mark.parametrize(
    ("flows", "expected"),
    [
        (
            [
                Flow({"a": S, "c": S}, {}, [], {}, set()),
                Flow({"b": N}, {}, [], {}, set()),
            ],
            {"a": TEXT_OR_NUMBER, "b": NUM},
        ),
        ([Flow({"a": js("$a", "a")}, {}, [], {}, set())], {"a": None, "b": NUM}),
        ([], {"a": NUM, "b": NUM}),
    ],
)
def test_needed_types(flows, expected):
    assert needed_types(LOOP, flows) == expected


@pytest.mark.parametrize(
    ("assigned", "widened", "expected"),
    [
        (
            {"x"},
            {"n": None},
            {
                "x": js("$x", "x", type=BOOL, defined=True, total=True),
                "n": js("$n", "n", defined=True, total=True),
            },
        ),
        (set(), {}, {"x": FLAG, "n": N}),
    ],
)
def test_tried_with(assigned, widened, expected):
    assert tried_with(BOUND, assigned, widened) == expected


@pytest.mark.parametrize(
    ("bindings", "assigned", "widened", "expected"),
    [
        ({"a", "b"}, {"b", "c"}, {}, {"b": None}),
        ({"a"}, {"c"}, {}, None),
        ({"a", "b"}, {"b"}, {"b": NUM}, None),
    ],
)
def test_relaxed(bindings, assigned, widened, expected):
    assert relaxed(bindings, assigned, widened) == expected


FIRST = CompileError("first", lines("a\nbc; d")[1])
AFTER = CompileError("after", lines("a\nbc; d")[2])
BEFORE = CompileError("before", lines("a\nbc; d")[0])


@pytest.mark.parametrize(
    ("second", "expected"),
    [
        (AFTER, "<string>:2:5: after"),
        (BEFORE, "<string>:2:1: first"),
        # On the same place the first names the types that were known.
        (CompileError("again", lines("a\nbc")[1]), "<string>:2:1: first"),
    ],
)
def test_nearer(second, expected):
    assert str(nearer(second, FIRST)) == expected


@pytest.mark.parametrize(
    ("second", "expected"), [(AFTER, True), (BEFORE, False), (FIRST, False)]
)
def test_got_further(second, expected):
    assert got_further(second, FIRST) is expected


@pytest.mark.parametrize(
    ("expected"), ["items() is a dict method: for k, v in d.items()"]
)
def test_items_rule(expected):
    assert items_rule() == expected


@pytest.mark.parametrize(
    ("loop", "expected"),
    [
        (
            written(ast.For, "for i, x in enumerate(xs): pass"),
            ("enumerate", "i", "x", ["xs"]),
        ),
        (
            written(ast.For, "for a, b in zip(xs, f(ys)): pass"),
            ("zip", "a", "b", ["xs", "f(ys)"]),
        ),
        (
            written(ast.For, "for k, v in d['a'].items(): pass"),
            ("items", "k", "v", ["d['a']"]),
        ),
        (written(ast.For, "for x in xs: pass"), None),
        (written(ast.For, "for a, b in xs: pass"), None),
        (written(ast.For, "for i in range(3): pass"), None),
    ],
)
def test_pair_loop(loop, expected):
    assert told(pair_loop(loop, ASSIGNED)) == expected


@pytest.mark.parametrize(
    ("loop", "expected"),
    [
        (
            written(ast.For, "for x in enumerate(xs): pass"),
            (
                "<string>:1:5: enumerate() gives two variables: for i, item in "
                "enumerate(items)"
            ),
        ),
        (
            written(ast.For, "for a, b, c in zip(xs, ys): pass"),
            "<string>:1:5: zip() gives two variables: for a, b in zip(xs, ys)",
        ),
        (
            written(ast.For, "for k, d.v in d.items(): pass"),
            "<string>:1:5: items() gives two variables: for k, v in d.items()",
        ),
        (
            written(ast.For, "for [k, v] in d.items(): pass"),
            "<string>:1:5: items() gives two variables: for k, v in d.items()",
        ),
        (
            written(ast.For, "for a, a in zip(xs, ys): pass"),
            (
                "<string>:1:8: the two loop variables need different names: for a, b in "
                "zip(xs, ys)"
            ),
        ),
        (
            written(ast.For, "for k, v in d.items(1): pass"),
            "<string>:1:13: items() is written for k, v in d.items()",
        ),
        (
            written(ast.For, "for k, v in d.items(a=1): pass"),
            "<string>:1:13: items() is written for k, v in d.items()",
        ),
        (
            written(ast.For, "for a, b in zip(xs, ys, zs): pass"),
            f"<string>:1:13: {TWO_LISTS}",
        ),
        (
            written(ast.For, "for a, b in zip(xs, ys, strict=True): pass"),
            f"<string>:1:13: {TWO_LISTS}",
        ),
        (
            written(ast.For, "for i, x in enumerate(xs, 1): pass"),
            f"<string>:1:13: {FROM_0}",
        ),
        (
            written(ast.For, "for i, x in enumerate(xs, start=1): pass"),
            f"<string>:1:13: {FROM_0}",
        ),
        (
            written(ast.For, "for n, x in enumerate(xs): pass"),
            (
                "<string>:1:5: n is the index of enumerate and cannot be assigned; copy "
                "it: j = n"
            ),
        ),
    ],
)
def test_pair_loop_refused(loop, expected):
    assert str(pair_loop(loop, ASSIGNED)) == expected


@pytest.mark.parametrize(
    ("types", "expected"),
    [
        ([], None),
        ([NUM], NUM),
        ([NUM, TEXT], TEXT_OR_NUMBER),
        ([NUM, None, TEXT], None),
    ],
)
def test_joined(types, expected):
    assert joined(types) == expected


FOR = written(ast.For, "for x in xs: pass")


@pytest.mark.parametrize(
    ("loop", "expected"), [(FOR, Origin(FOR, "loop start", header=True))]
)
def test_starting(loop, expected):
    assert starting(loop) == expected


@pytest.mark.parametrize(
    ("given", "expected"), [(F, Origin(F, "end of function", header=True))]
)
def test_ended(given, expected):
    assert ended(given) == expected


@pytest.mark.parametrize(
    ("loop", "expected"),
    [
        (FOR, "None"),
        (written(ast.For, "for x in xs: pass\nelse:\n    y = 1"), NO_ELSE),
        (written(ast.While, "while x: pass\nelse:\n    y = 1"), NO_ELSE),
    ],
)
def test_else_problem(loop, expected):
    assert str(else_problem(loop)) == expected


@pytest.mark.parametrize(
    ("statement", "loops", "around", "expected"),
    [
        (line("break"), 1, 0, "None"),
        (line("break"), 0, 0, "<string>:1:1: break is only for loops"),
        # The loop is around the call of the function.
        (line("continue"), 1, 1, "<string>:1:1: continue is only for loops"),
    ],
)
def test_leaving_problem(statement, loops, around, expected):
    assert str(leaving_problem(statement, loops, around)) == expected


@pytest.mark.parametrize(
    ("loop", "expected"),
    [
        (written(ast.While, "while True: pass"), True),
        (written(ast.While, "while 1: pass"), False),
        (written(ast.While, "while x: pass"), False),
        (written(ast.While, "while not False: pass"), False),
    ],
)
def test_endless(loop, expected):
    assert endless(loop) is expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (["b", "n", "c", "d"], "c"),
        (
            ["b", "n"],
            (
                "<string>:1:1: this loop does nothing and never ends; give it a body or "
                "remove it"
            ),
        ),
    ],
)
def test_first_added(states, expected):
    assert str(first_added(states, STARTED, FOREVER)) == expected


@pytest.mark.parametrize(
    ("body", "over", "expected"),
    [
        (
            lines("a = 1\nn = 2\ni = 3\ndef f(): pass\ndef g(): pass"),
            ["i"],
            {"a", "g"},
        ),
        (lines("a = 1\ni = 3"), [], {"a", "i"}),
        (lines("n = 1"), [], set()),
    ],
)
def test_on_some_paths(body, over, expected):
    assert on_some_paths(body, STARTED, DEFINED, over) == expected


@pytest.mark.parametrize(("loop", "expected"), [(FOR, "x")])
def test_loop_target(loop, expected):
    assert told(loop_target(loop)) == expected


@pytest.mark.parametrize(
    ("loop", "expected"),
    [
        (
            written(ast.For, "for a, b in xs: pass"),
            (
                "<string>:1:5: loop over one variable: for item in items (unpack inside "
                "the loop)"
            ),
        )
    ],
)
def test_loop_target_refused(loop, expected):
    assert str(loop_target(loop)) == expected


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (written(ast.Name, "i"), "None"),
        (
            written(ast.Name, "n"),
            "<string>:1:1: n counts the loop; assign the new value to another name",
        ),
    ],
)
def test_counter_problem(target, expected):
    assert str(counter_problem(target, ASSIGNED)) == expected


@pytest.mark.parametrize(
    ("items", "expected"), [(XS, ARRAY), (js("$d", "d", type=DICT), OBJECT)]
)
def test_iterated_kind(items, expected):
    assert iterated_kind(ITEMS, items) == expected


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        (
            S,
            (
                "<string>:1:1: xs is a string; for iterates lists, the keys of dicts and "
                "range()"
            ),
        ),
        (
            N,
            (
                "<string>:1:1: xs is a number; for iterates lists, the keys of dicts and "
                "range()"
            ),
        ),
        (
            X,
            (
                "<string>:1:1: for depends on what it iterates, so the type of xs must be "
                "known; annotate it where it is assigned: xs: list = ..."
            ),
        ),
    ],
)
def test_iterated_kind_refused(items, expected):
    assert str(iterated_kind(ITEMS, items)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (N, True),
        (js("$m", "m"), False),
        (RANDOM, True),
        (js("$count($n)", "count n"), True),
        (THREE, False),
    ],
)
def test_kept_apart(value, expected):
    assert kept_apart(value, ASSIGNED) is expected


@pytest.mark.parametrize(("name", "expected"), [("x", "x_index"), ("_x", "x_2_index")])
def test_named_after(name, expected):
    assert named_after(name, "index", SPELLINGS) == expected


KEYS = js("$keys($d)", "d", type=of(ARRAY, items=TEXT), total=True)


@pytest.mark.parametrize(
    ("items", "kind", "expected"), [(XS, ARRAY, XS), (D, OBJECT, KEYS)]
)
def test_listed(items, kind, expected):
    assert listed(items, kind) == expected


@pytest.mark.parametrize(
    ("counting", "expected"),
    [
        (Counting(NOTHING_READ, "i", I, N, 1), SMALLER),
        (Counting(NOTHING_READ, "i", I, N, 2), SMALLER),
        (Counting(NOTHING_READ, "i", I, N, -1), LARGER),
    ],
)
def test_goes_on(counting, expected):
    assert counting.goes_on == expected


@pytest.mark.parametrize(
    ("counting", "expected"),
    [
        (
            Counting(NOTHING_READ, "i", I, N, 1),
            js("$i + 1", "i", ADD, NUM, defined=True),
        ),
        (
            Counting(NOTHING_READ, "i", I, N, -2),
            js("$i + -2", "i", ADD, NUM, defined=True),
        ),
    ],
)
def test_moved_on(counting, expected):
    assert counting.moved_on == expected


@pytest.mark.parametrize(
    ("counting", "expected"),
    [
        (Counting({"i": I, "x": X}, "i", I, N), {"x"}),
        (Counting({"i": I}, "i", I, N), set()),
    ],
)
def test_expressions(counting, expected):
    assert counting.expressions == expected


@pytest.mark.parametrize(("items", "expected"), [(XS, COUNT)])
def test_counted_items(items, expected):
    assert counted_items(items) == expected


@pytest.mark.parametrize(
    ("items", "expected"), [(XS, Counting({"x": ITEM}, "x_index", I, COUNT))]
)
def test_over_list(items, expected):
    assert over_list("x", items, "x_index", I) == expected


@pytest.mark.parametrize(
    ("items", "expected"), [(XS, Counting({"i": I, "x": ITEM}, "i", I, COUNT))]
)
def test_over_enumerate(items, expected):
    assert over_enumerate("i", "x", items, I) == expected


@pytest.mark.parametrize(
    ("lists", "expected"),
    [
        (
            [XS, js("$ys", "ys", type=LIST, defined=True, total=True)],
            Counting(
                {"a": ITEM, "b": js("$ys[$i]", "ys i")},
                "a_index",
                I,
                js("$min([$count($xs), $count($ys)])", "xs ys", type=NUM),
            ),
        )
    ],
)
def test_over_zip(lists, expected):
    assert over_zip(PAIR, lists, "a_index", I) == expected


@pytest.mark.parametrize(
    ("mapping", "expected"),
    [
        (
            D,
            Counting(
                {
                    "k": js("$keys($d)[$i]", "d i", type=TEXT),
                    "v": js("$lookup($d, $keys($d)[$i])", "d i"),
                },
                "k_index",
                I,
                js("$count($keys($d))", "d", type=NUM, defined=True, total=True),
            ),
        ),
        (
            js("$m", "m", type=of(OBJECT, values=NUM), defined=True, total=True),
            Counting(
                {
                    "k": js("$keys($m)[$i]", "m i", type=TEXT),
                    "v": js("$lookup($m, $keys($m)[$i])", "m i", type=NUM),
                },
                "k_index",
                I,
                js("$count($keys($m))", "m", type=NUM, defined=True, total=True),
            ),
        ),
    ],
)
def test_over_items(mapping, expected):
    assert over_items("k", "v", mapping, "k_index", I) == expected


@pytest.mark.parametrize(
    ("step", "expected"), [(-1, Counting({"i": I}, "i", I, N, -1))]
)
def test_over_range(step, expected):
    assert over_range("i", I, N, step) == expected


@pytest.mark.parametrize(
    ("condition", "expected"),
    [(FLAG, {"Condition": FLAG}), (True, {"Condition": True})],
)
def test_rule_testing(condition, expected):
    assert rule_testing(condition) == expected


@pytest.mark.parametrize(
    ("rules", "expected"),
    [([{"Condition": X}], {"Type": "Choice", "Choices": [{"Condition": X}]})],
)
def test_choice_of(rules, expected):
    assert choice_of(rules) == expected


@pytest.mark.parametrize(
    ("nodes", "expected"),
    [([FOR, F], [Origin(FOR, None, header=True), Origin(F, None, header=True)])],
)
def test_headers(nodes, expected):
    assert headers(nodes) == expected


@pytest.mark.parametrize(
    ("paths", "expected"), [([HERE, Flow({}, {}, [], {}, set())], [HERE]), ([], [])]
)
def test_open_ways(paths, expected):
    assert open_ways(paths) == expected
