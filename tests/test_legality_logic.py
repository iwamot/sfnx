"""What each check of a move says: whether the move is refused, and why. Which
handlers take the failure of an expression, and what one evaluation of an
expression reads once, was measured."""

import pytest

from sfnx.expressions_logic import WRITTEN, Expr
from sfnx.legality_logic import (
    BLANKET,
    PROOF,
    Differs,
    Field,
    Read,
    Reject,
    assigned_value,
    captures,
    codes_of,
    context_invariant,
    dependencies_known,
    evaluated_as_before,
    evaluated_once,
    expressions_in,
    failsafe,
    failure_escapes,
    failure_kept,
    fields_of,
    may_fold,
    read_at_most_once,
    reads_as,
    resolve_reads,
    retries_evaluation,
    takes_evaluation,
    without_comments,
)
from tests.tables import FAILING, NONE, NUM, ONE, SUM, B, N, X, js

# Values that fail or are undefined, that change on evaluation, and one whose
# reads are not written out.
UNDEFINED = js("$o.a", "o", total=True)
RANDOM = js("$random()", "random", defined=True, total=True)
NOW = js("$now()", "now", defined=True, total=True)
BOTH = js("$random() & $now()", "random now", defined=True, total=True)
UNKNOWN = js("$eval('1')", "eval", defined=True, total=True)
ALL = [{"ErrorEquals": ["States.ALL"]}]
QUERY = [
    {"ErrorEquals": ["Declined"]},
    {"ErrorEquals": ["States.QueryEvaluationError"]},
]
DECLINED = [{"ErrorEquals": ["Declined", "States.TaskFailed", "States.Timeout"]}]


@pytest.mark.parametrize(
    ("reason", "expected"),
    [(Reject.DROPS_FAILURE, PROOF), (Reject.READS_CONTEXT, BLANKET)],
)
def test_reject_kind(reason, expected):
    assert reason.kind == expected


@pytest.mark.parametrize(
    ("state", "values", "expected"),
    [
        ({}, FAILING, None),
        ({"Catch": DECLINED, "Retry": DECLINED}, FAILING, None),
        ({"Catch": ALL}, FAILING, Reject.HANDLER_TAKES_FAILURE),
        ({"Retry": QUERY}, {"a": UNDEFINED}, Reject.HANDLER_TAKES_FAILURE),
        # Nothing in it can fail.
        ({"Catch": ALL}, {"a": N, "b": 1}, None),
    ],
)
def test_failure_escapes(state, values, expected):
    assert failure_escapes(state, values) is expected


@pytest.mark.parametrize(
    ("codes", "differs", "expected"),
    [
        ([], Differs.STATES, None),
        (["$x", "$states.context.Execution.Input.a"], Differs.STATES, None),
        (["$x", "$states.input.a"], Differs.STATES, Reject.STATE_CONTEXT_CHANGES),
        (["$states.input.a"], Differs.CONTEXT, None),
        (["$states.context.Task.Token"], Differs.CONTEXT, Reject.STATE_CONTEXT_CHANGES),
        (["$states.context.Task.Token", "$states.result"], Differs.INPUT, None),
        (["$x", "$states.input.a"], Differs.INPUT, Reject.STATE_CONTEXT_CHANGES),
        (["$states.input.a", "$states.context.Task.Token"], Differs.STATE, None),
        (["$states.context.State.EnteredTime"], Differs.STATE, Reject.STATE_NAME_READ),
        (["$states.context.State.RetryCount"], Differs.NAME, None),
        (["$states.context.State.Name"], Differs.NAME, Reject.NAME_READ),
        (["$states.context"], Differs.NAME, Reject.NAME_READ),
    ],
)
def test_context_invariant(codes, differs, expected):
    assert context_invariant(codes, differs) is expected


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ([], None),
        (["$a + 1", "$random()", "$now()", "'$eval'"], None),
        (["$a", "$eval('1')"], Reject.DEPENDENCIES_UNKNOWN),
        (["$map($x, $eval)"], Reject.DEPENDENCIES_UNKNOWN),
        (["$a +"], Reject.DEPENDENCIES_UNKNOWN),
    ],
)
def test_dependencies_known(codes, expected):
    assert dependencies_known(codes) is expected


@pytest.mark.parametrize(
    ("code", "values", "expected"),
    [
        # Undefined passes through the code, and fails as the Assign would.
        ("$x", {"x": UNDEFINED}, None),
        ("$x + 1", {"x": UNDEFINED}, None),
        ("$string($x)", {"x": UNDEFINED}, Reject.DROPS_FAILURE),
        ("[$x]", {"x": UNDEFINED}, Reject.DROPS_FAILURE),
        # What is never undefined fails wherever it is evaluated.
        ("$string($x)", {"x": FAILING}, None),
        ("$c ? $x : 1", {"x": FAILING}, Reject.DROPS_FAILURE),
        ("$c and $x", {"x": FAILING}, Reject.DROPS_FAILURE),
        ("1", {"x": FAILING}, Reject.DROPS_FAILURE),
        # What cannot fail may be dropped.
        ("1", {"x": N}, None),
        ("$c ? $x : 1", {"x": N}, None),
        # One of them is enough, whichever it is.
        ("$x + 1", {"x": FAILING, "y": FAILING}, Reject.DROPS_FAILURE),
        ("$x + 1", {"y": FAILING, "x": FAILING}, Reject.DROPS_FAILURE),
        ("$x + $y", {"x": FAILING, "y": UNDEFINED}, None),
        ("1", {}, None),
    ],
)
def test_failure_kept(code, values, expected):
    assert failure_kept(code, values) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        # A Task evaluates what it calls with, then what it gives.
        (
            {
                "Type": "Task",
                "Resource": "arn:x",
                "Comment": "{% 1 %}",
                "Arguments": {"a": ["{%$a%}"], "b": 1},
                "TimeoutSeconds": "{%$b%}",
                "Assign": {"c": "{%$c%}"},
                "Output": "{%$d%}",
                "Catch": [{"Next": "x", "Output": "{%$e%}", "Comment": "{%$f%}"}],
                "Next": "y",
            },
            [
                Field("$a", True),
                Field("$b", True),
                Field("$c", False),
                Field("$d", False),
                Field("$e", False),
            ],
        ),
        # A retrier runs it again.
        (
            {"Type": "Task", "Arguments": "{%$a%}", "Output": "{%$b%}", "Retry": []},
            [Field("$a", True, True), Field("$b", False, True)],
        ),
        (
            {
                "Type": "Map",
                "Items": "{%$a%}",
                "MaxConcurrency": "{%$b%}",
                "ItemSelector": {"k": "{%$c%}"},
                "ItemProcessor": {"States": {"s": {"Output": "{%$d%}"}}},
                "Output": "{%$e%}",
            },
            [
                Field("$a", True),
                Field("$b", True),
                Field("$c", False, True),
                Field("$e", False),
            ],
        ),
        (
            {
                "Type": "Parallel",
                "Arguments": "{%$a%}",
                "Branches": [{"States": {"s": {"Output": "{%$b%}"}}}],
                "Output": "{%$c%}",
            },
            [Field("$a", True), Field("$c", False)],
        ),
        (
            {"Type": "Wait", "Seconds": "{%$a%}", "Assign": {"b": "{%$b%}"}},
            [Field("$a", True), Field("$b", False)],
        ),
        # A state that neither calls nor waits has nothing to be after.
        (
            {
                "Type": "Choice",
                "Choices": [{"Condition": "{%$a%}", "Next": "x", "Output": "{%$b%}"}],
                "Default": "y",
                "Assign": {"c": "{%$c%}"},
            },
            [Field("$a", True), Field("$b", True), Field("$c", True)],
        ),
        (
            {"Type": "Fail", "Error": "{%$a%}", "Cause": "why", "Retry": []},
            [Field("$a", True)],
        ),
        ({"Type": "Succeed", "Output": N}, [Field(" $n ", True)]),
        ({}, []),
    ],
)
def test_fields_of(state, expected):
    assert fields_of(state) == expected


@pytest.mark.parametrize(
    ("value", "reads", "expected"),
    [
        # What gives the same each time may be read anywhere.
        (FAILING, [Read("[$x, $x]", False, True)], None),
        (UNKNOWN, [], Reject.DEPENDENCIES_UNKNOWN),
        # A random value is read once in all.
        (RANDOM, [], None),
        (RANDOM, [Read("$y", True, True), Read("'$x'", True, True)], None),
        (RANDOM, [Read("$x", True)], None),
        (RANDOM, [Read("$x", False)], None),
        (RANDOM, [Read("$c ? $x : 1", True)], None),
        (RANDOM, [Read("[$x, $x]", True)], Reject.CHANGES_EVALUATION_COUNT),
        (RANDOM, [Read("$r.($x)", True)], Reject.CHANGES_EVALUATION_COUNT),
        (RANDOM, [Read("$x", True), Read("$x", True)], Reject.CHANGES_EVALUATION_COUNT),
        (RANDOM, [Read("$x", True, True)], Reject.CHANGES_EVALUATION_COUNT),
        # The time is read once by one evaluation, however often it reads it.
        (NOW, [Read("[$x, $x]", True)], None),
        (NOW, [Read("$r.($x)", True)], None),
        (NOW, [Read("$x", True), Read("$y", False)], None),
        (NOW, [Read("$x", True), Read("$x", True)], Reject.CHANGES_EVALUATION_INSTANCE),
        (NOW, [Read("$x", True, True)], Reject.CHANGES_EVALUATION_INSTANCE),
        (NOW, [Read("$x", False)], Reject.CROSSES_EFFECT),
        # Both at once.
        (BOTH, [Read("$x", True)], None),
        (BOTH, [Read("$x", False)], Reject.CROSSES_EFFECT),
        (BOTH, [Read("[$x, $x]", True)], Reject.CHANGES_EVALUATION_COUNT),
        (BOTH, [Read("$x", True, True)], Reject.CHANGES_EVALUATION_COUNT),
    ],
)
def test_evaluated_as_before(value, reads, expected):
    assert evaluated_as_before(value, "x", reads) is expected


@pytest.mark.parametrize(
    ("values", "codes", "kept", "expected"),
    [
        ({"x": RANDOM}, ["$x"], set(), None),
        ({"x": RANDOM}, ["$x", "$x"], set(), Reject.CHANGES_EVALUATION_COUNT),
        # An assignment that stays evaluates the value once more.
        ({"x": RANDOM}, ["$x"], {"x"}, Reject.CHANGES_EVALUATION_COUNT),
        ({"x": RANDOM}, ["$x"], {"y"}, None),
        ({"x": RANDOM}, ["$y"], {"x"}, None),
        ({"x": NOW}, ["$x & $x"], set(), None),
        ({"x": NOW}, ["$x"], {"x"}, Reject.CHANGES_EVALUATION_INSTANCE),
        ({"x": N}, ["$x", "$x"], {"x"}, None),
        # The reason is that of the first value that has one.
        (
            {"y": N, "x": NOW, "z": UNKNOWN},
            ["$x", "$x"],
            set(),
            Reject.CHANGES_EVALUATION_INSTANCE,
        ),
        ({}, ["$x"], set(), None),
    ],
)
def test_evaluated_once(values, codes, kept, expected):
    assert evaluated_once(values, codes, kept) is expected


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ([], None),
        (["$y", "'$x'"], None),
        (["$y", "$x + 1"], None),
        (["$c ? $x : 1"], None),
        (["[$x, $x]"], Reject.CHANGES_EVALUATION_COUNT),
        (["$x", "$x"], Reject.CHANGES_EVALUATION_COUNT),
        (["$map($r, function($i) { $x })"], Reject.CHANGES_EVALUATION_COUNT),
    ],
)
def test_read_at_most_once(codes, expected):
    assert read_at_most_once(codes, "x") is expected


@pytest.mark.parametrize(
    ("assign", "codes", "expected"),
    [
        ({"a": 1, "b": N}, ["$a + $c"], {"a": ONE}),
        ({"a": 1, "b": "b"}, ["$a", "$b"], {"a": ONE, "b": B}),
        ({"a": 1}, ["'$a'"], {}),
        ({"a": 1, "b": None}, None, {"a": ONE, "b": NONE}),
        # One with expressions inside is no one expression.
        ({"a": 1, "b": {"k": "{% $c %}"}}, ["$a"], {"a": ONE}),
        ({"a": 1, "b": {"k": "{% $c %}"}}, ["$b"], Reject.UNRESOLVED_READ),
        ({"a": 1, "b": {"k": "{% $c %}"}}, None, Reject.UNRESOLVED_READ),
    ],
)
def test_resolve_reads(assign, codes, expected):
    assert resolve_reads(assign, codes) == expected


@pytest.mark.parametrize(
    ("holder", "values", "expected"),
    [
        ({"Output": "{% $a + 1 %}"}, {"a": SUM}, None),
        ({"Output": "{% ($n := 1; $a) %}"}, {"a": SUM}, Reject.NAME_CAPTURE),
        ({"Output": "{% ($n := 1; $a) %}"}, {"a": X, "b": N}, Reject.NAME_CAPTURE),
        ({"Output": "{% ($n := 1; $a) %}"}, {}, None),
        # A value that may read the context, wherever it would go.
        ({"Output": "{% $a %}"}, {"a": js("$string()")}, Reject.READS_CONTEXT),
        ({}, {"a": X, "b": js("$string()")}, Reject.READS_CONTEXT),
    ],
)
def test_captures(holder, values, expected):
    assert captures(holder, values) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({}, True),
        ({"Catch": DECLINED, "Retry": DECLINED}, True),
        ({"Catch": ALL}, False),
        ({"Retry": QUERY}, False),
    ],
)
def test_may_fold(state, expected):
    assert may_fold(state) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [({"Catch": ALL}, False), ({"Retry": DECLINED}, False), ({"Retry": ALL}, True)],
)
def test_retries_evaluation(state, expected):
    assert retries_evaluation(state) is expected


# Only States.ALL and States.QueryEvaluationError do (measured).
@pytest.mark.parametrize(
    ("state", "field", "expected"),
    [
        ({"Catch": ALL}, "Catch", True),
        ({"Catch": QUERY}, "Catch", True),
        ({"Retry": ALL}, "Retry", True),
        ({"Catch": DECLINED}, "Catch", False),
        ({"Catch": ALL}, "Retry", False),
        ({"Catch": []}, "Catch", False),
        ({}, "Catch", False),
        # What is no list of names.
        ({"Catch": [{"ErrorEquals": "States.ALL"}, {}]}, "Catch", False),
    ],
)
def test_takes_evaluation(state, field, expected):
    assert takes_evaluation(state, field) is expected


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        (N, True),
        (UNDEFINED, False),
        (FAILING, False),
        ("text", True),
        (1, True),
        (None, True),
        ("{% $x %}", False),
        ([N, "a", {"k": ONE}], True),
        ([N, {"k": [FAILING]}], False),
        ({"a": 1, "b": "{% $x %}"}, False),
        ([], True),
    ],
)
def test_failsafe(field, expected):
    assert failsafe(field) is expected


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        (1, ONE),
        ("b", B),
        (None, NONE),
        # The JSON of a value written out is JSONata.
        (
            [1, {"k": "é"}],
            Expr('[1, {"k": "é"}]', [1, {"k": "é"}], defined=True, total=True),
        ),
        ({"k": ONE}, Expr('{"k": 1}', {"k": ONE}, defined=True, total=True)),
        # An expression reads what its code does, and is a path or may be one
        # that binds loosely.
        (N, N),
        (
            js("$n.a", "n", WRITTEN, NUM),
            js("$n.a", "n", type=NUM),
        ),
        (
            js("$count($n)", "n", type=NUM, defined=True),
            js("$count($n)", "n count", WRITTEN, NUM, defined=True),
        ),
        # An array with an expression inside, where none is undefined.
        (
            Expr("[$n]", ["{% $n %}"], frozenset({"n"}), defined=True),
            Expr("[$n]", ["{% $n %}"], frozenset({"n"}), WRITTEN, defined=True),
        ),
        (Expr("[$n]", ["{% $n %}"], frozenset({"n"})), None),
        (["{% $n %}"], None),
        ({"a": {"b": N}}, None),
        # A number JSON does not hold.
        ([float("nan")], None),
        pytest.param([1, 10**5000], None, id="long"),
        ("{% $n %}", None),
    ],
)
def test_assigned_value(template, expected):
    assert assigned_value(template) == expected


# $n + $m in the place of $a.
@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Output": "{% $a + 1 %}"}, True),
        ({"Output": "{% $map($r, function($i) { $a + $i }) %}"}, True),
        ({"Output": "text"}, True),
        # A name the value reads, or the variable's own, is bound.
        ({"Output": "{% function($n) { $a + $n } %}"}, False),
        ({"Output": "{% ($m := 2; $a) %}"}, False),
        ({"Output": "{% ($a := 2; $a) %}"}, False),
        ({"Assign": {"b": ["{% $a %}", "{% ($m := 2; $a) %}"]}}, False),
        # A string spells the variable.
        ({"Output": "{% '$a' & $a %}"}, False),
        ({"Output": "{% '$n' & $a %}"}, True),
        # The parser cannot read it.
        ({"Output": "{% $a + %}"}, False),
        ({"Comment": "{% $a + %}"}, True),
    ],
)
def test_reads_as(state, expected):
    assert reads_as(state, "a", SUM) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Output": "{%$a%}", "Comment": "{%$b%}"}, ["$a"]),
        ({"Assign": {"Comment": "{%$a%}"}}, ["$a"]),
        ({}, []),
    ],
)
def test_codes_of(state, expected):
    assert codes_of(state) == expected


@pytest.mark.parametrize(
    ("part", "expected"),
    [
        (
            {
                "Comment": "c",
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Task",
                        "Comment": "c",
                        "Catch": [{"Comment": "c", "Next": "b"}],
                        "Retry": [{"Comment": "c", "MaxAttempts": 1}],
                    },
                    "b": {
                        "Type": "Choice",
                        "Choices": [{"Comment": "c", "Next": "c"}],
                        "Default": "d",
                    },
                    "Comment": {
                        "Type": "Parallel",
                        "Branches": [
                            {"Comment": "c", "States": {"x": {"Comment": "c"}}}
                        ],
                    },
                    "d": {
                        "Type": "Map",
                        "ItemProcessor": {
                            "Comment": "c",
                            "States": {"y": {"Comment": "c"}},
                        },
                    },
                },
            },
            {
                "StartAt": "a",
                "States": {
                    "a": {
                        "Type": "Task",
                        "Catch": [{"Next": "b"}],
                        "Retry": [{"MaxAttempts": 1}],
                    },
                    "b": {
                        "Type": "Choice",
                        "Choices": [{"Next": "c"}],
                        "Default": "d",
                    },
                    "Comment": {
                        "Type": "Parallel",
                        "Branches": [{"States": {"x": {}}}],
                    },
                    "d": {"Type": "Map", "ItemProcessor": {"States": {"y": {}}}},
                },
            },
        ),
        # A variable or an argument of that name.
        (
            {"Assign": {"Comment": 1}, "Arguments": {"Comment": 1}},
            {"Assign": {"Comment": 1}, "Arguments": {"Comment": 1}},
        ),
    ],
)
def test_without_comments(part, expected):
    assert without_comments(part) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("{% $a %}", [" $a "]),
        ("{%%}", [""]),
        ({"Comment": ["{%$a%}", 1, {"k": "{%$b%}"}], "x": None}, ["$a", "$b"]),
        (N, [" $n "]),
        (Expr("[$n]", ["{% $n %}"]), [" $n "]),
        # Not one that both opens and closes.
        (["text", "{% $a", "$a %}", "a {% $a %}"], []),
    ],
)
def test_expressions_in(value, expected):
    assert expressions_in(value) == expected
