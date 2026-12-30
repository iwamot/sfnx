import pytest

from sfnx import threading_logic
from sfnx.drafts_logic import Draft, Refusal
from sfnx.expressions_logic import ADD, WRITTEN
from sfnx.legality_logic import Reject
from sfnx.threading_logic import (
    Way,
    arrivals_at_exits,
    assigned,
    assigned_on_the_way,
    decide,
    exits,
    goes_past,
    json_literal,
    known_on_both,
    known_values,
    leading_on,
    number,
    on_the_way,
    passable,
    read_into_transition,
    rule_taken,
    same,
    start_decided,
    thread_choices,
    thread_first_rounds,
    threaded,
    way_past_choices,
    with_start_decided,
    with_way,
    written_test,
)
from tests.tables import FAILING, NUM, ONE, TWO, M, N, S, X, js, text

type State = dict[str, object]

DONE: State = {"Type": "Succeed"}
READS_N: State = {"Type": "Succeed", "Output": N}
CATCHER: State = {"ErrorEquals": ["States.ALL"], "Next": "c"}
RESULT = js("$states.result", "states", defined=True, total=True)
RANDOM = js("$random()", "random", type=NUM, defined=True)
PLUS = js("$n + 1", "n", ADD, NUM, defined=True)
CLAUSE: list[str] = ["clause"]
NONE_REFUSED: list[Refusal] = []

IS_2 = {"Condition": js("$n = 2", "n"), "Next": "x"}
FLAG: State = {"Type": "Choice", "Choices": [IS_2], "Default": "y"}
# n = 1, then while n < 3: the way to the body adds 1 to n.
COUNTING: State = {
    "Type": "Choice",
    "Choices": [
        {"Condition": js("$n < 3", "n"), "Assign": {"n": PLUS}, "Next": "body"}
    ],
    "Default": "end",
}


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (FLAG, True),
        ({**FLAG, "sfnx.name": "check"}, False),
        (DONE, False),
    ],
)
def test_passable(state, expected):
    assert passable(state) is expected


@pytest.mark.parametrize(
    ("known", "assign", "expected"),
    [
        (
            {"a": 1, "b": 2},
            {"b": "x", "c": None, "d": text("y", "'y'")},
            {"a": 1, "b": "x", "c": None, "d": "y"},
        ),
        # An expression, and a list, which is compared with no literal.
        ({"a": 1, "b": 2, "c": 3}, {"a": N, "b": [1], "c": "{% $x %}"}, {}),
        ({"a": 1}, {}, {"a": 1}),
        ({"a": 1}, None, {"a": 1}),
        ({"a": 1}, "{% $x %}", {"a": 1}),
    ],
)
def test_assigned(known, assign, expected):
    assert assigned(known, assign) == expected


@pytest.mark.parametrize(
    ("before", "known", "expected"),
    [
        (None, {"a": 1}, {"a": 1}),
        ({"a": 1, "b": 2, "c": 3}, {"a": 1, "b": 3}, {"a": 1}),
        ({"a": 1}, {"a": True}, {}),
        ({"a": 1}, {"a": 1.0}, {"a": 1}),
        ({}, {"a": 1}, {}),
    ],
)
def test_known_on_both(before, known, expected):
    assert known_on_both(before, known) == expected


KNOWN: dict[str, object] = {"a": 0, "z": 9}
RULE: State = {"Condition": X, "Assign": {"a": 1}, "Next": "b"}
CHOICE: State = {
    "Type": "Choice",
    "Choices": [RULE],
    "Assign": {"a": 2},
    "Default": "c",
}
TASK: State = {
    "Type": "Task",
    "Assign": {"a": RESULT},
    "Catch": [CATCHER],
    "Next": "b",
}


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            CHOICE,
            [(RULE, "Next", {"a": 1, "z": 9}), (CHOICE, "Default", {"a": 2, "z": 9})],
        ),
        # A Task that fails assigns nothing.
        (TASK, [(CATCHER, "Next", {"a": 0, "z": 9}), (TASK, "Next", {"z": 9})]),
        ({"Type": "Pass", "End": True}, []),
    ],
)
def test_exits(state, expected):
    assert exits(state, KNOWN) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (CHOICE, [(1, {"a": 1, "z": 9}), (0, {"a": 2, "z": 9})]),
        (TASK, [(1, {"a": 0, "z": 9}), (0, {"z": 9})]),
        ({"Type": "Choice", "Choices": [{}], "Default": "c"}, [(0, {"a": 0, "z": 9})]),
        (DONE, []),
    ],
)
def test_arrivals_at_exits(state, expected):
    assert arrivals_at_exits(state, KNOWN) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        # Each way to d assigns a alike, and b not.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Choice",
                        "Choices": [{"Assign": {"a": 1, "b": 1}, "Next": "d"}],
                        "Assign": {"a": 1, "b": 2},
                        "Default": "d",
                    },
                    "d": DONE,
                    "gone": DONE,
                },
            },
            {"a": {}, "d": {"a": 1}},
        ),
        # Around a loop what the body changes is not known.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Pass", "Assign": {"n": 0, "k": 5}, "Next": "b"},
                    "b": {"Type": "Pass", "Assign": {"n": PLUS}, "Next": "b"},
                },
            },
            {"a": {}, "b": {"k": 5}},
        ),
        # A catcher's way knows what the Task was entered with.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {"Type": "Pass", "Assign": {"a": "try"}, "Next": "t"},
                    "t": TASK,
                    "c": DONE,
                },
            },
            {"a": {}, "t": {"a": "try"}, "b": {}, "c": {"a": "try"}},
        ),
        # A way out that leads nowhere.
        (
            {"StartAt": "a", "States": {"a": {"Type": "Choice", "Choices": [{}]}}},
            {"a": {}},
        ),
    ],
)
def test_known_values(definition, expected):
    assert known_values(definition) == expected


@pytest.mark.parametrize(
    ("condition", "known", "expected"),
    [
        (js("$x = 2"), {"x": 2}, True),
        ("{% $x = 2 %}", {"x": 3}, False),
        ("{% $x != 'a' %}", {"x": "b"}, True),
        ("{% $x != 'a' %}", {"x": "a"}, False),
        ("{% $x = true %}", {"x": 1}, False),
        ("{% $x = null %}", {"x": None}, True),
        ("{% $x < 3 %}", {"x": 2}, True),
        ("{% $x <= 2 %}", {"x": 2}, True),
        ("{% $x > 2 %}", {"x": 2}, False),
        ("{% $x >= -1.5 %}", {"x": -1.5}, True),
        # JSONata orders texts as Python does not.
        ("{% $x < 'b' %}", {"x": "a"}, None),
        # An order of two kinds fails.
        ("{% $x < 3 %}", {"x": "a"}, None),
        ("{% $x < 3 %}", {"x": True}, None),
        # x is None, x is not None
        ("{% $not($exists($x) and $x != null) %}", {"x": None}, True),
        ("{% $not($exists($x) and $x != null) %}", {"x": 0}, False),
        ("{% $exists($x) and $x != null %}", {"x": None}, False),
        ("{% $exists($x) and $x != null %}", {"x": False}, True),
        ("{% $exists($x) and $y != null %}", {"x": 1, "y": 1}, None),
        # Not known, not such a test, and a text JSON cannot read.
        ("{% $x = 2 %}", {}, None),
        ("{% $exists($x) and $x != null %}", {}, None),
        ("{% $x + 1 = 2 %}", {"x": 1}, None),
        ("{% $x = '\\q' %}", {"x": "q"}, None),
        (True, {}, None),
        ("{% $x > 1 and $x < 2 %}", {"x": 1}, None),
        ("{% $x > $y %}", {"x": 1, "y": 1}, None),
        ("{% $f($x) = 1 %}", {"x": 1}, None),
    ],
)
def test_test(condition, known, expected):
    assert threading_logic.test(condition, known) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1, True), (-1.5, True), (True, False), ("1", False), (None, False)],
)
def test_number(value, expected):
    assert number(value) is expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("'a'", "a"),
        ("'say \"x\"'", 'say "x"'),
        ('"it\'s"', "it's"),
        ("'\\n\\\\é'", "\n\\é"),
        ("''", ""),
        ("1", 1),
        ("-2.5", -2.5),
        ("1e3", 1000.0),
        ("true", True),
        ("null", None),
    ],
)
def test_json_literal(code, expected):
    assert json_literal(code) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [("'\\q'", "Invalid \\escape: line 1 column 2 (char 1)")],
)
def test_json_literal_refused(code, expected):
    assert str(json_literal(code)) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (1, 1, True),
        (1, 1.0, True),
        (1, True, False),
        (0, False, False),
        ("1", 1, False),
        (None, None, True),
        (None, False, False),
        ("a", "b", False),
    ],
)
def test_same(first, second, expected):
    assert same(first, second) is expected


@pytest.mark.parametrize(
    ("known", "expected"),
    [
        ({"n": 2}, ("x", IS_2)),
        ({"n": 1}, ("y", FLAG)),
        ({}, None),
    ],
)
def test_decide(known, expected):
    assert decide(FLAG, known) == expected


@pytest.mark.parametrize(
    ("choice", "known", "expected"),
    [
        # An earlier rule that is not decided may be the one taken.
        (
            {"Choices": [{"Condition": X, "Next": "a"}, IS_2], "Default": "y"},
            {"n": 2},
            None,
        ),
        # A Choice without a Default fails.
        ({"Choices": [IS_2]}, {"n": 1}, None),
        ({"Choices": [{"Condition": js("$n = 2")}]}, {"n": 2}, None),
    ],
)
def test_decide_nothing(choice, known, expected):
    assert decide(choice, known) == expected


@pytest.mark.parametrize(
    ("part", "key", "expected"),
    [
        (IS_2, "Next", ("x", IS_2)),
        (FLAG, "Default", ("y", FLAG)),
        (FLAG, "Next", None),
    ],
)
def test_leading_on(part, key, expected):
    assert leading_on(part, key) == expected


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        (True, True),
        (False, False),
        ("{% 1 = 1 %}", True),
        ("{% 1 > 2 %}", False),
        ("{% $x %}", None),
        ("{% 1 %}", None),
        ("true", None),
        (None, None),
        ("{% $random() < 2 %}", None),
        ("{% $x = 1 %}", None),
    ],
)
def test_written_test(condition, expected):
    assert written_test(condition) is expected


NEVER: State = {"Condition": False, "Next": "x"}
ALWAYS: State = {"Condition": "{% 1 = 1 %}", "Assign": {"n": 1}, "Next": "y"}
DEFAULT: State = {"Type": "Choice", "Choices": [NEVER], "Default": "z"}


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        ({"Type": "Choice", "Choices": [NEVER, ALWAYS], "Default": "z"}, ALWAYS),
        (DEFAULT, DEFAULT),
        ({"Type": "Choice", "Choices": [IS_2, ALWAYS], "Default": "z"}, None),
    ],
)
def test_rule_taken(choice, expected):
    assert rule_taken(choice) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (
            {"StartAt": "a", "States": {"a": DEFAULT, "z": DONE}},
            {"StartAt": "z", "States": {"a": DEFAULT, "z": DONE}},
        ),
        # What the rule assigns goes in a Pass.
        (
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Choice",
                        "Comment": "one",
                        "Choices": [NEVER, {**ALWAYS, "Comment": "two"}],
                        "Default": "z",
                    },
                    "y": DONE,
                },
            },
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Pass",
                        "Comment": "one\ntwo",
                        "Assign": {"n": 1},
                        "Next": "y",
                    },
                    "y": DONE,
                },
            },
        ),
        (
            {
                "StartAt": "a",
                "States": {"a": {**DEFAULT, "Comment": "one", "Assign": {"n": 2}}},
            },
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Pass",
                        "Comment": "one",
                        "Assign": {"n": 2},
                        "Next": "z",
                    }
                },
            },
        ),
        (
            {"StartAt": "a", "States": {"a": {**DEFAULT, "Assign": {"n": 2}}}},
            {
                "StartAt": "a",
                "States": {"a": {"Type": "Pass", "Assign": {"n": 2}, "Next": "z"}},
            },
        ),
        # Not decided, named, led back to, on to a Choice, and no Choice.
        ({"StartAt": "a", "States": {"a": FLAG}}, None),
        ({"StartAt": "a", "States": {"a": {**DEFAULT, "sfnx.name": "n"}}}, None),
        (
            {"StartAt": "a", "States": {"a": DEFAULT, "z": {"Next": "a"}}},
            None,
        ),
        ({"StartAt": "a", "States": {"a": DEFAULT, "z": FLAG}}, None),
        (
            {"StartAt": "a", "States": {"a": {"Type": "Choice", "Choices": [NEVER]}}},
            None,
        ),
        ({"StartAt": "a", "States": {"a": DONE}}, None),
    ],
)
def test_start_decided(definition, expected):
    assert start_decided(definition) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            Draft(
                "a",
                {"a": {**DEFAULT, "Assign": {"n": 2}}, "z": DONE},
                {"a": (CLAUSE,)},
                {("a", 0): frozenset({"p"}), ("b", 0): frozenset({"p"})},
            ),
            Draft(
                "a",
                {"a": {"Type": "Pass", "Assign": {"n": 2}, "Next": "z"}, "z": DONE},
                {"a": (CLAUSE,)},
                {("b", 0): frozenset({"p"})},
            ),
        ),
        (Draft("a", {"a": DONE}), None),
    ],
)
def test_with_start_decided(draft, expected):
    assert with_start_decided(draft) == expected


@pytest.mark.parametrize(
    ("assign", "current", "expected"),
    [
        # 1 + 1 with the 1 the way assigns is written as 2.
        ({"n": PLUS, "m": S}, {"n": ONE}, {"n": TWO, "m": S}),
        ({"m": PLUS}, {"n": M}, {"m": js("$m + 1", "m", WRITTEN, NUM, defined=True)}),
        # Evaluated in the way's own Assign and once more.
        ({"m": N}, {"n": RANDOM}, Reject.CHANGES_EVALUATION_COUNT),
        (
            {"n": N},
            {"n": RANDOM},
            {"n": js("$random()", "random", WRITTEN, NUM, defined=True)},
        ),
        ({"m": N}, {"n": ["{% $x %}"]}, Reject.UNRESOLVED_READ),
        ({"m": js("$n & '$n'", "n")}, {"n": M}, Reject.NAME_CAPTURE),
        (
            {"n": js("$n.k", "n")},
            {"n": js("$states.errorOutput")},
            {"n": js("$states.errorOutput.k", "states")},
        ),
        ({"n": js("[$n, $n]", "n")}, {"n": RANDOM}, Reject.CHANGES_EVALUATION_COUNT),
    ],
)
def test_read_into_transition(assign, current, expected):
    assert read_into_transition(assign, current) == expected


@pytest.mark.parametrize(
    ("owner", "current", "assign", "once", "expected"),
    [
        (None, {"m": 1}, {"n": PLUS}, False, {"n": PLUS}),
        # What the way assigns is read in place only once.
        (None, {"n": ONE}, {"n": PLUS}, False, None),
        (None, {"n": ONE}, {"n": PLUS}, True, {"n": TWO}),
        (
            None,
            {"n": RANDOM},
            {"m": N},
            True,
            Refusal("read_into_transition", Reject.CHANGES_EVALUATION_COUNT),
        ),
        # The Catch of the Task would take a failure of the Assign.
        (
            TASK,
            {},
            {"m": FAILING},
            False,
            Refusal("thread_choices", Reject.HANDLER_TAKES_FAILURE),
        ),
        (TASK, {}, {"m": S}, False, {"m": S}),
        ({"Type": "Task", "Next": "b"}, {}, {"m": FAILING}, False, {"m": FAILING}),
        (
            None,
            {},
            {"m": js("$states.input")},
            True,
            Refusal("thread_choices", Reject.STATE_CONTEXT_CHANGES),
        ),
    ],
)
def test_assigned_on_the_way(owner, current, assign, once, expected):
    assert assigned_on_the_way(owner, current, assign, once) == expected


STAGE: State = {
    "Type": "Choice",
    "Choices": [{**IS_2, "Assign": {"k": 1}, "Comment": "two"}],
    "Default": "y",
}


@pytest.mark.parametrize(
    ("draft", "part", "known", "first_rounds", "expected"),
    [
        (
            Draft("a", {"a": {"Type": "Wait", "Next": "b"}, "b": FLAG}),
            0,
            {"n": 2},
            False,
            (Way("x"), []),
        ),
        # Through two Choices, with what the first assigns and says.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Wait", "Comment": "one", "Next": "b"},
                    "b": STAGE,
                    "x": {
                        "Type": "Choice",
                        "Choices": [{"Condition": js("$k = 1"), "Next": "z"}],
                        "Default": "y",
                    },
                },
            ),
            0,
            {"n": 2},
            False,
            (Way("z", {"k": 1}, ("b",), "one\ntwo"), []),
        ),
        # Nothing known, nothing passed.
        (
            Draft("a", {"a": {"Type": "Wait", "Next": "b"}, "b": FLAG}),
            0,
            {},
            False,
            (Way("b"), []),
        ),
        (
            Draft("a", {"a": {"Type": "Wait", "Next": "b"}, "b": DONE}),
            0,
            {"n": 2},
            True,
            (Way("b"), []),
        ),
        # The Catch of a Task takes what the rule's Assign fails with.
        (
            Draft(
                "a",
                {
                    "a": TASK,
                    "b": {**STAGE, "Choices": [{**IS_2, "Assign": {"k": FAILING}}]},
                },
            ),
            0,
            {"n": 2},
            False,
            (
                Way("b"),
                [Refusal("thread_choices", Reject.HANDLER_TAKES_FAILURE)],
            ),
        ),
        # The first round of a loop, taken once.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Pass", "Assign": {"n": ONE}, "Next": "b"},
                    "b": COUNTING,
                },
            ),
            0,
            {"n": 1},
            False,
            (Way("b"), []),
        ),
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Pass", "Assign": {"n": ONE}, "Next": "b"},
                    "b": COUNTING,
                },
            ),
            0,
            {"n": 1},
            True,
            (Way("body", {"n": TWO}, ("b",), None, frozenset({"b"})), []),
        ),
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Pass", "Assign": {"n": ONE}, "Next": "b"},
                    "b": COUNTING,
                },
                passed={("a", 0): frozenset({"b"})},
            ),
            0,
            {"n": 1},
            True,
            (Way("b", passed=frozenset({"b"})), []),
        ),
        # A rule that leads back to its own Choice is the first round too.
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Pass", "Next": "b"},
                    "b": {
                        "Type": "Choice",
                        "Choices": [
                            {
                                "Condition": js("$n = 1"),
                                "Assign": {"n": ONE},
                                "Next": "b",
                            }
                        ],
                        "Default": "y",
                    },
                },
            ),
            0,
            {"n": 1},
            True,
            (Way("b", {"n": ONE}, ("b",), None, frozenset({"b"})), []),
        ),
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Pass", "Next": "b"},
                    "b": {
                        "Type": "Choice",
                        "Choices": [
                            {
                                "Condition": js("$n = 1"),
                                "Assign": {"n": ONE},
                                "Next": "b",
                            }
                        ],
                        "Default": "y",
                    },
                },
            ),
            0,
            {"n": 1},
            False,
            (Way("b"), []),
        ),
    ],
)
def test_way_past_choices(draft, part, known, first_rounds, expected):
    assert way_past_choices(draft, "a", part, known, first_rounds) == expected


CHOOSING = Draft("a", {"a": CHOICE})


@pytest.mark.parametrize(
    ("part", "way", "expected"),
    [
        (0, Way("c"), False),
        (0, Way("d"), True),
        (0, Way("c", {"n": 1}), True),
        (1, Way("b"), False),
        (1, Way("c"), True),
    ],
)
def test_goes_past(part, way, expected):
    assert goes_past(CHOOSING, "a", part, way) is expected


@pytest.mark.parametrize(
    ("holder", "way", "expected"),
    [
        (
            {"Assign": {"a": 1}, "Next": "b"},
            Way("d", {"a": 2, "n": 3}, comment="why"),
            {"Assign": {"a": 2, "n": 3}, "Next": "d", "Comment": "why"},
        ),
        (
            {"Choices": [], "Default": "b"},
            Way("d", {"n": 3}),
            {"Choices": [], "Default": "d", "Assign": {"n": 3}},
        ),
        ({"Next": "b"}, Way("d", comment="why"), {"Next": "d"}),
    ],
)
def test_on_the_way(holder, way, expected):
    assert on_the_way(holder, way) == expected


@pytest.mark.parametrize(
    ("draft", "part", "way", "expected"),
    [
        (
            Draft("a", {"a": CHOICE}, {"a": (CLAUSE,), "b": (CLAUSE,), "x": ()}),
            1,
            Way("d", {"n": 3}, ("b", "x"), None, frozenset({"b"})),
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [
                            {"Condition": X, "Assign": {"a": 1, "n": 3}, "Next": "d"}
                        ],
                        "Assign": {"a": 2},
                        "Default": "c",
                    }
                },
                {"a": (), "b": (CLAUSE,), "x": ()},
                {("a", 1): frozenset({"b"})},
            ),
        ),
        (Draft("a", {"a": CHOICE}), 1, Way("b"), Draft("a", {"a": CHOICE})),
    ],
)
def test_with_way(draft, part, way, expected):
    assert with_way(draft, "a", part, way) == expected


# A flag each path assigns, tested where they join.
FLAGGED = Draft(
    "a",
    {
        "a": {
            "Type": "Choice",
            "Choices": [{"Condition": X, "Assign": {"n": 2}, "Next": "b"}],
            "Assign": {"n": 1},
            "Default": "b",
        },
        "b": FLAG,
        "x": DONE,
        "y": READS_N,
    },
)
LOOP = Draft(
    "a",
    {
        "a": {"Type": "Pass", "Assign": {"n": ONE}, "Next": "b"},
        "b": COUNTING,
        "body": {"Type": "Wait", "Seconds": N, "Next": "b"},
        "end": DONE,
    },
)
FIRST_ROUND = Draft(
    "a",
    {
        "a": {"Type": "Pass", "Assign": {"n": TWO}, "Next": "body"},
        "b": COUNTING,
        "body": {"Type": "Wait", "Seconds": N, "Next": "b"},
        "end": DONE,
    },
    {"a": ()},
    {("a", 0): frozenset({"b"})},
)


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (
            FLAGGED,
            Draft(
                "a",
                {
                    "a": {
                        "Type": "Choice",
                        "Choices": [{"Condition": X, "Assign": {"n": 2}, "Next": "x"}],
                        "Assign": {"n": 1},
                        "Default": "y",
                    },
                    "x": DONE,
                    "y": READS_N,
                },
            ),
        ),
        # The test at the start.
        (
            Draft("a", {"a": DEFAULT, "x": DONE, "z": READS_N}),
            Draft("z", {"z": READS_N}),
        ),
        (LOOP, LOOP),
    ],
)
def test_thread_choices(draft, expected):
    assert thread_choices(draft) == (expected, NONE_REFUSED)


@pytest.mark.parametrize(("draft", "expected"), [(LOOP, FIRST_ROUND)])
def test_thread_first_rounds(draft, expected):
    assert thread_first_rounds(draft) == (expected, NONE_REFUSED)


@pytest.mark.parametrize(
    ("draft", "first_rounds", "expected"),
    [
        (LOOP, False, (LOOP, [])),
        (LOOP, True, (FIRST_ROUND, [])),
        (
            Draft(
                "a",
                {
                    "a": {"Type": "Pass", "Assign": {"n": 2}, "Next": "b"},
                    "b": {
                        **STAGE,
                        "Choices": [{**IS_2, "Assign": {"k": js("$states.input")}}],
                    },
                    "x": DONE,
                    "y": DONE,
                },
            ),
            False,
            (
                Draft(
                    "a",
                    {
                        "a": {"Type": "Pass", "Assign": {"n": 2}, "Next": "b"},
                        "b": {
                            **STAGE,
                            "Choices": [{**IS_2, "Assign": {"k": js("$states.input")}}],
                        },
                        "x": DONE,
                        "y": DONE,
                    },
                ),
                [Refusal("thread_choices", Reject.STATE_CONTEXT_CHANGES)],
            ),
        ),
    ],
)
def test_threaded(draft, first_rounds, expected):
    assert threaded(draft, first_rounds) == expected
