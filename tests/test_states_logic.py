import pytest

from sfnx.expressions_logic import Expr
from sfnx.states_logic import (
    assign_before,
    assigns,
    calls_out,
    catchers_of,
    changed_states,
    circles,
    commented,
    commented_with,
    emitted,
    emitted_definition,
    holders_of,
    joined_remarks,
    kind_of,
    leading,
    leads_by,
    leaves,
    led_to,
    links,
    loose_expressions,
    loose_in,
    machines_in,
    part_at,
    parts_of,
    parts_with_fields,
    reached,
    reached_without,
    redirect,
    rules_of,
    snapshot,
    state_at,
    strings,
    target_in,
    then,
    unreachable,
    variables_in,
    variables_read,
    ways_out,
    with_parts,
)
from tests.tables import READING, A, M, N, S, X

type State = dict[str, object]

DONE: State = {"Type": "Succeed"}
FAILED: State = {"Type": "Fail", "Error": "E"}
PASS: State = {"Type": "Pass", "Next": "b"}
ENDING: State = {"Type": "Pass", "End": True}
RULE: State = {"Condition": "{% $n > 1 %}", "Next": "b"}
OTHER: State = {"Condition": "{% $n > 2 %}", "Assign": {"n": 1}, "Next": "c"}
CHOICE: State = {"Type": "Choice", "Choices": [RULE, OTHER], "Default": "d"}
# A Choice without a Default fails where no rule matches.
CLOSED: State = {"Type": "Choice", "Choices": [RULE]}
CATCHER: State = {"ErrorEquals": ["States.ALL"], "Next": "c"}
TASK: State = {"Type": "Task", "Resource": "r", "Catch": [CATCHER], "Next": "b"}
LAST: State = {"Type": "Task", "Resource": "r", "Catch": [CATCHER], "End": True}
BRANCH: State = {"StartAt": "p", "States": {"p": DONE}}
PARALLEL: State = {"Type": "Parallel", "Branches": [BRANCH], "Next": "b"}
MAP: State = {"Type": "Map", "ItemProcessor": BRANCH, "Next": "b"}
# a -> b -> c -> b, and d by itself.
LOOP: dict[str, State] = {
    "a": PASS,
    "b": {"Type": "Pass", "Next": "c"},
    "c": PASS,
    "d": DONE,
}
VALUES: State = {"n": N}
SOURCE = 'sfnx-source: {"file": "m.py", "spans": [{"at": "1:1-1:2"}]}'
BOTH = 'sfnx-source: {"file": "m.py", "spans": [{"at": "1:1-1:2"}, {"at": "3:1-3:2"}]}'
LATER = 'sfnx-source: {"file": "m.py", "spans": [{"at": "3:1-3:2"}]}'


@pytest.mark.parametrize(
    ("name", "expected"),
    [("a", PASS), ("x", {}), (None, {}), (True, {}), (["a"], {})],
)
def test_state_at(name, expected):
    assert state_at(LOOP, name) == expected


@pytest.mark.parametrize(
    ("state", "expected"), [(PASS, "Pass"), (RULE, ""), ({"Type": 1}, "")]
)
def test_kind_of(state, expected):
    assert kind_of(state) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (TASK, True),
        (PARALLEL, True),
        (MAP, True),
        (PASS, False),
        (CHOICE, False),
        ({"Type": "Wait", "Seconds": 1, "End": True}, False),
        (DONE, False),
        (FAILED, False),
        (CATCHER, False),
    ],
)
def test_calls_out(state, expected):
    assert calls_out(state) is expected


@pytest.mark.parametrize(
    ("state", "expected"), [(CHOICE, [RULE, OTHER]), (TASK, []), ({"Choices": 1}, [])]
)
def test_rules_of(state, expected):
    assert rules_of(state) == expected


@pytest.mark.parametrize(
    ("state", "expected"), [(TASK, [CATCHER]), (CHOICE, []), ({"Catch": None}, [])]
)
def test_catchers_of(state, expected):
    assert catchers_of(state) == expected


@pytest.mark.parametrize(
    ("part", "key", "expected"),
    [
        (PASS, "Next", "b"),
        (CHOICE, "Default", "d"),
        (CHOICE, "Next", None),
        (ENDING, "Next", None),
        # An End is no name of a state.
        (ENDING, "End", None),
    ],
)
def test_target_in(part, key, expected):
    assert target_in(part, key) == expected


@pytest.mark.parametrize(
    ("part", "expected"),
    [(PASS, "Next"), (RULE, "Next"), (CHOICE, "Default"), (ENDING, "Default")],
)
def test_leads_by(part, expected):
    assert leads_by(part) == expected


@pytest.mark.parametrize(
    ("holder", "expected"),
    [
        (OTHER, {"n": 1}),
        (RULE, {}),
        # A variable may be named as a field of a state is.
        ({"Assign": {"Comment": N, "Next": 1}}, {"Comment": N, "Next": 1}),
        # The whole Assign may be one expression.
        ({"Assign": "{% $x %}"}, {}),
    ],
)
def test_assigns(holder, expected):
    assert assigns(holder) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ({"a": 1}, {"b": 2}, [("a", 1), ("b", 2)]),
        # What second assigns again is written where second writes it.
        ({"a": 1, "b": 2}, {"a": 3}, [("b", 2), ("a", 3)]),
        ({}, {"a": 1}, [("a", 1)]),
        ({"a": 1}, {}, [("a", 1)]),
    ],
)
def test_then(first, second, expected):
    assert list(then(first, second).items()) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (CHOICE, [CHOICE, RULE, OTHER]),
        (TASK, [TASK, CATCHER]),
        (PASS, [PASS]),
        (DONE, [DONE]),
    ],
)
def test_parts_of(state, expected):
    assert parts_of(state) == expected


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        (
            [CHOICE, OTHER, RULE],
            {"Type": "Choice", "Choices": [OTHER, RULE], "Default": "d"},
        ),
        (
            [TASK, {"ErrorEquals": ["E"], "Next": "d"}],
            {
                "Type": "Task",
                "Resource": "r",
                "Catch": [{"ErrorEquals": ["E"], "Next": "d"}],
                "Next": "b",
            },
        ),
        ([PASS], PASS),
        ([], {}),
    ],
)
def test_with_parts(parts, expected):
    assert with_parts(parts) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (CHOICE, [CHOICE, RULE, OTHER]),
        (TASK, [TASK, CATCHER]),
        (PARALLEL, [PARALLEL]),
        (ENDING, [ENDING]),
        # Neither has an Assign.
        (DONE, []),
        (FAILED, []),
    ],
)
def test_holders_of(state, expected):
    assert holders_of(state) == expected


@pytest.mark.parametrize(
    ("state", "part", "expected"),
    [
        (CHOICE, 0, CHOICE),
        (CHOICE, 2, OTHER),
        (CHOICE, 3, {}),
        (CHOICE, -1, {}),
        (TASK, 1, CATCHER),
        (DONE, 0, {}),
    ],
)
def test_part_at(state, part, expected):
    assert part_at(state, part) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            CHOICE,
            [(CHOICE, "Default", "d"), (RULE, "Next", "b"), (OTHER, "Next", "c")],
        ),
        (TASK, [(TASK, "Next", "b"), (CATCHER, "Next", "c")]),
        (LAST, [(CATCHER, "Next", "c")]),
        (ENDING, []),
        (DONE, []),
    ],
)
def test_links(state, expected):
    assert links(state) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (CHOICE, [(RULE, "b"), (OTHER, "c"), (CHOICE, "d")]),
        (CLOSED, [(RULE, "b"), (CLOSED, None)]),
        (TASK, [(TASK, "b"), (CATCHER, "c")]),
        (LAST, [(LAST, None), (CATCHER, "c")]),
        (PASS, [(PASS, "b")]),
        (ENDING, [(ENDING, None)]),
        (DONE, []),
        (FAILED, []),
    ],
)
def test_ways_out(state, expected):
    assert ways_out(state) == expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (LOOP, {"b": ["a", "c"], "c": ["b"]}),
        # Once for each transition.
        (
            {"a": {"Type": "Choice", "Choices": [RULE, RULE], "Default": "b"}},
            {"b": ["a", "a", "a"]},
        ),
        ({"a": DONE}, {}),
        ({}, {}),
    ],
)
def test_leading(states, expected):
    assert leading(states) == expected


@pytest.mark.parametrize(
    ("states", "starts", "expected"),
    [
        (LOOP, ["a"], {"a", "b", "c"}),
        (LOOP, ["c"], {"b", "c"}),
        (LOOP, ["c", "d"], {"b", "c", "d"}),
        (LOOP, [], set()),
        # Through the ways of a Choice and of a Catch.
        ({"a": CHOICE}, ["a"], {"a", "b", "c", "d"}),
        ({"a": LAST, "c": DONE}, ["a"], {"a", "c"}),
        # A state that is not there leads nowhere.
        (LOOP, ["x"], {"x"}),
    ],
)
def test_reached(states, starts, expected):
    assert reached(states, starts) == expected


@pytest.mark.parametrize(
    ("states", "start", "avoided", "expected"),
    [
        (LOOP, "a", "c", {"a", "b"}),
        (LOOP, "a", "b", {"a"}),
        (LOOP, "a", "d", {"a", "b", "c"}),
        ({"a": TASK, "b": DONE, "c": PASS}, "a", "c", {"a", "b"}),
        # By another way round it.
        ({"a": TASK, "b": DONE, "c": PASS}, "a", "b", {"a", "c"}),
        # Where one starts is not passed through.
        (LOOP, "b", "b", {"b", "c"}),
    ],
)
def test_reached_without(states, start, avoided, expected):
    assert reached_without(states, start, avoided) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        ({"StartAt": "a", "States": LOOP}, ["d"]),
        ({"StartAt": "d", "States": LOOP}, ["a", "b", "c"]),
        ({"StartAt": "x", "States": {"a": DONE}}, ["a"]),
        ({"States": {"a": DONE}}, ["a"]),
        (BRANCH, []),
    ],
)
def test_unreachable(definition, expected):
    assert unreachable(definition) == expected


@pytest.mark.parametrize(
    ("states", "start", "expected"),
    [
        ({"a": CHOICE, "b": {"Type": "Choice", "Default": "a"}}, "a", True),
        ({"a": {"Type": "Choice", "Default": "a"}}, "a", True),
        # Through two others.
        (
            {
                "a": {"Type": "Choice", "Default": "b"},
                "b": {"Type": "Choice", "Default": "c"},
                "c": {"Type": "Choice", "Choices": [], "Default": "a"},
            },
            "a",
            True,
        ),
        # A Pass on the way is no Choice.
        ({"a": CHOICE, "b": {"Type": "Pass", "Next": "a"}}, "a", False),
        # A circle the start is not on.
        (
            {
                "a": {"Type": "Choice", "Default": "b"},
                "b": {"Type": "Choice", "Default": "b"},
            },
            "a",
            False,
        ),
        ({"a": CLOSED, "b": DONE}, "a", False),
        ({}, "a", False),
    ],
)
def test_circles(states, start, expected):
    assert circles(states, start) is expected


@pytest.mark.parametrize(
    ("states", "renamed", "expected"),
    [
        (
            {"a": CHOICE, "t": TASK, "e": ENDING},
            {"b": "x", "c": "y", "d": "z"},
            {
                "a": {
                    "Type": "Choice",
                    "Choices": [
                        {"Condition": "{% $n > 1 %}", "Next": "x"},
                        {"Condition": "{% $n > 2 %}", "Assign": {"n": 1}, "Next": "y"},
                    ],
                    "Default": "z",
                },
                "t": {
                    "Type": "Task",
                    "Resource": "r",
                    "Catch": [{"ErrorEquals": ["States.ALL"], "Next": "y"}],
                    "Next": "x",
                },
                "e": ENDING,
            },
        ),
        (LOOP, {}, LOOP),
        # The states of a branch are its own.
        (
            {"a": PARALLEL},
            {"p": "x", "b": "y"},
            {"a": {"Type": "Parallel", "Branches": [BRANCH], "Next": "y"}},
        ),
    ],
)
def test_redirect(states, renamed, expected):
    assert redirect(states, renamed) == expected


@pytest.mark.parametrize(
    ("part", "renamed", "expected"),
    [
        (PASS, {"b": "x"}, {"Type": "Pass", "Next": "x"}),
        ({"Default": "b", "Choices": []}, {"b": "x"}, {"Default": "x", "Choices": []}),
        # Once: x is not renamed again.
        (PASS, {"b": "x", "x": "y"}, {"Type": "Pass", "Next": "x"}),
        (PASS, {"c": "x"}, PASS),
        # A variable named Next leads nowhere.
        (
            {"Assign": {"Next": "b"}, "Next": "b"},
            {"b": "x"},
            {"Assign": {"Next": "b"}, "Next": "x"},
        ),
        ({"Next": None}, {"b": "x"}, {"Next": None}),
    ],
)
def test_led_to(part, renamed, expected):
    assert led_to(part, renamed) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Pass", "Assign": {"x": N, "y": "{% $m + 1 %}"}}, {"n", "m"}),
        (CHOICE, {"n"}),
        ({"Type": "Task", "Arguments": {"a": [X, {"b": S}]}}, {"x", "s"}),
        # What is bound in the expression is no variable of the machine. What
        # Step Functions gives is read as one.
        ({"Output": "{% ($v := $n; $v + $states.input.a) %}"}, {"n", "states"}),
        ({"Type": "Parallel", "Branches": [{"States": {"p": {"Output": M}}}]}, {"m"}),
        # The Comment of a state is not evaluated; a variable or an argument
        # of that name is.
        ({"Type": "Pass", "Comment": "{% $n %}"}, set()),
        ({"Type": "Pass", "Assign": {"Comment": N}}, {"n"}),
        ({"Type": "Task", "Arguments": {"Comment": M}}, {"m"}),
        ({"Output": "$n"}, set()),
    ],
)
def test_variables_read(state, expected):
    assert variables_read(state) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"Comment": N, "a": [M, 1, "$x"]}, {"n", "m"}),
        (X, {"x"}),
        ("{% $s & $x %}", {"s", "x"}),
        (READING, {"n"}),
        (A, set()),
        (None, set()),
    ],
)
def test_variables_in(value, expected):
    assert variables_in(value) == expected


@pytest.mark.parametrize(
    ("remarks", "expected"),
    [
        (["one", "two"], "one\ntwo"),
        ([None, "two", ""], "two"),
        ([None], None),
        ([], None),
    ],
)
def test_joined_remarks(remarks, expected):
    assert joined_remarks(remarks) == expected


@pytest.mark.parametrize(
    ("state", "comment", "expected"),
    [
        (
            PASS,
            "Why",
            [("Type", "Pass"), ("Comment", "Why"), ("Next", "b")],
        ),
        (
            {"Next": "b", "Comment": "Old", "Type": "Pass"},
            "New",
            [("Type", "Pass"), ("Comment", "New"), ("Next", "b")],
        ),
        # A rule has no Type.
        ({"Next": "b"}, "Why", [("Comment", "Why"), ("Next", "b")]),
        ({"Comment": "Old", "Next": "b"}, None, [("Comment", "Old"), ("Next", "b")]),
        ({"Next": "b"}, "", [("Next", "b")]),
    ],
)
def test_commented(state, comment, expected):
    assert list(commented(state, comment).items()) == expected


@pytest.mark.parametrize(
    ("holder", "comment", "after", "expected"),
    [
        ({"Comment": "own"}, "other", False, {"Comment": "other\nown"}),
        ({"Comment": "own"}, "other", True, {"Comment": "own\nother"}),
        ({"Next": "b"}, "other", False, {"Next": "b", "Comment": "other"}),
        ({"Comment": "own"}, None, False, {"Comment": "own"}),
        ({"Next": "b"}, None, False, {"Next": "b"}),
        # One location line, last, holds the places of both.
        (
            {"Comment": f"own\n{LATER}"},
            f"other\n{SOURCE}",
            False,
            {"Comment": f"other\nown\n{BOTH}"},
        ),
    ],
)
def test_commented_with(holder, comment, after, expected):
    assert commented_with(holder, comment, after) == expected


@pytest.mark.parametrize(
    ("holder", "key", "expected"),
    [
        (PASS, "Next", [("Type", "Pass"), ("Assign", {"n": N}), ("Next", "b")]),
        (
            {"Assign": {"m": 1}, "Next": "b"},
            "Next",
            [("Assign", {"n": N}), ("Next", "b")],
        ),
        (
            {"Type": "Choice", "Choices": [], "Default": "d"},
            "Default",
            [("Type", "Choice"), ("Choices", []), ("Assign", {"n": N})]
            + [("Default", "d")],
        ),
    ],
)
def test_assign_before(holder, key, expected):
    assert list(assign_before(holder, key, VALUES).items()) == expected


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (BRANCH, [BRANCH]),
        (
            {"States": {"a": PARALLEL, "b": MAP}},
            [{"States": {"a": PARALLEL, "b": MAP}}, BRANCH, BRANCH],
        ),
        # A Map in a branch.
        (
            {"States": {"a": {"Branches": [{"States": {"m": MAP}}]}}},
            [
                {"States": {"a": {"Branches": [{"States": {"m": MAP}}]}}},
                {"States": {"m": MAP}},
                BRANCH,
            ],
        ),
        ({}, [{}]),
    ],
)
def test_machines_in(scope, expected):
    assert machines_in(scope) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"a": [1, {"b": None}], "c": "x"}, [1, None, "x"]),
        ({}, []),
        ([], []),
        (True, [True]),
    ],
)
def test_leaves(value, expected):
    assert leaves(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"a": ["x", {"b": N}], "c": 1}, ["x", "{% $n %}"]),
        (READING, ["{% $n %}"]),
        ("x", ["x"]),
        # A key is no text of the definition's.
        ({"key": None}, []),
        (True, []),
    ],
)
def test_strings(value, expected):
    assert strings(value) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        ({"a": N, "b": [READING, 1]}, {"a": "{% $n %}", "b": [["{% $n %}"], 1]}),
        (A, "a"),
        (None, None),
    ],
)
def test_snapshot(node, expected):
    assert snapshot(node) == expected


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        ({"a": N, "b": [READING, 1]}, {"a": "{% $n %}", "b": [["{% $n %}"], 1]}),
        ("{% $x %}", "{% $x %}"),
        (True, True),
    ],
)
def test_emitted(node, expected):
    assert emitted(node) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (
            {"StartAt": "a", "States": {"a": {"Type": "Succeed", "Output": N}}},
            {
                "StartAt": "a",
                "States": {"a": {"Type": "Succeed", "Output": "{% $n %}"}},
            },
        ),
        ({}, {}),
    ],
)
def test_emitted_definition(definition, expected):
    assert emitted_definition(definition) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        ({"States": {"a": {"Output": "{% $n %}"}}}, ["{% $n %}"]),
        ({"States": {"a": {"Output": N}}}, []),
        ({"Comment": "{% a %}", "States": {"a": {"Comment": "{% b %}"}}}, []),
        ({"States": {"a": {"Assign": {"Comment": "{% $n %}"}}}}, ["{% $n %}"]),
    ],
)
def test_loose_expressions(definition, expected):
    assert loose_expressions(definition) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"Comment": "{% $n %}", "a": ["{% $m %}", N]}, ["{% $n %}", "{% $m %}"]),
        # An Expr holds the templates in it.
        (READING, []),
        (["x", 1, None], []),
        # A text that only begins as an expression does.
        ("{% $n", ["{% $n"]),
    ],
)
def test_loose_in(value, expected):
    assert loose_in(value) == expected


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (
            {"a": DONE, "b": PASS, "c": DONE},
            {"a": DONE, "b": ENDING, "d": FAILED},
            [
                '- b: {"Type": "Pass", "Next": "b"}',
                '+ b: {"Type": "Pass", "End": true}',
                '- c: {"Type": "Succeed"}',
                '+ d: {"Type": "Fail", "Error": "E"}',
            ],
        ),
        ({"a": {"Comment": "名"}}, {}, ['- a: {"Comment": "名"}']),
        (LOOP, LOOP, []),
        # Where there are no states.
        (None, {"d": DONE}, ['+ d: {"Type": "Succeed"}']),
        ({"d": DONE}, [], ['- d: {"Type": "Succeed"}']),
        # An expression as its template, and what is no JSON as its text.
        (
            {"d": {"Output": Expr("$n", "{% $n %}")}},
            {},
            ['- d: {"Output": "{% $n %}"}'],
        ),
        ({"d": {1}}, {}, ['- d: "{1}"']),
    ],
)
def test_changed_states(before, after, expected):
    assert changed_states(before, after) == expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ({}, []),
        (
            {"a": CHOICE, "b": PASS},
            [
                (
                    CHOICE,
                    {"Type": "Choice", "Choices": [RULE, OTHER], "Default": "d"},
                ),
                (RULE, {"Condition": "{% $n > 1 %}", "Next": "b"}),
                (OTHER, {"Condition": "{% $n > 2 %}", "Assign": {"n": 1}, "Next": "c"}),
                (PASS, {"Type": "Pass", "Next": "b"}),
            ],
        ),
        (
            {"a": TASK},
            [
                (
                    TASK,
                    {"Type": "Task", "Resource": "r", "Catch": [CATCHER], "Next": "b"},
                ),
                (CATCHER, {"ErrorEquals": ["States.ALL"], "Next": "c"}),
            ],
        ),
    ],
)
def test_parts_with_fields(states, expected):
    assert parts_with_fields(states) == expected
