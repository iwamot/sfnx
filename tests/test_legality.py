"""What each check of a move says: whether the move is refused, and why, over
the states, the values and the codes that differ in what the check asks."""

import copy
import itertools
import logging

from sfnx.expressions import expression, literal
from sfnx.legality import (
    BLANKET,
    PROOF,
    Differs,
    Field,
    Read,
    Reject,
    assigned_value,
    captures,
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
    refused,
    resolve_reads,
    retries_evaluation,
    takes_evaluation,
)
from sfnx.testing import evaluate

INPUT = "$states.context.Execution.Input"
SAFE = expression("$exists($a)", defined=True, total=True)
UNDEFINED = expression("$a.b", total=True)
FAILING = expression("$a + 1", defined=True)
RANDOM = expression("$random()", defined=True, total=True)
NOW = expression("$now()", defined=True, total=True)
UNKNOWN = expression("$eval('1')")
# Handlers, with whether they take a failure of an expression: only States.ALL
# and States.QueryEvaluationError do (measured).
HANDLERS = {
    (): False,
    ("Declined",): False,
    ("States.TaskFailed", "States.Timeout"): False,
    ("States.ALL",): True,
    ("Declined", "States.QueryEvaluationError"): True,
}


def handled(field: str, errors: tuple[str, ...]) -> dict[str, object]:
    return {field: [{"ErrorEquals": [error]} for error in errors]} if errors else {}


def test_a_handler_takes_a_failure_of_an_expression_by_its_name():
    for (catch, one), (retry, two) in itertools.product(HANDLERS.items(), repeat=2):
        state = {**handled("Catch", catch), **handled("Retry", retry)}
        assert takes_evaluation(state, "Catch") == one
        assert takes_evaluation(state, "Retry") == two


def test_a_retrier_that_takes_a_failure_of_an_expression_evaluates_again():
    for (catch, _), (retry, takes) in itertools.product(HANDLERS.items(), repeat=2):
        state = {**handled("Catch", catch), **handled("Retry", retry)}
        assert retries_evaluation(state) == takes


def test_what_follows_folds_where_no_handler_takes_its_failure():
    for (catch, one), (retry, two) in itertools.product(HANDLERS.items(), repeat=2):
        state = {**handled("Catch", catch), **handled("Retry", retry)}
        assert may_fold(state) == (not one and not two)


# Fields, with whether nothing in them can fail or be undefined.
FIELDS = [
    (SAFE, True),
    (UNDEFINED, False),
    (FAILING, False),
    (literal("a"), True),
    ("text", True),
    (1, True),
    (None, True),
    ("{% $x %}", False),
]


def test_a_field_is_failsafe_where_everything_in_it_is():
    for (one, first), (other, second) in itertools.product(FIELDS, repeat=2):
        assert failsafe(one) == first
        for held in [[one, other], {"a": one, "b": [other]}]:
            assert failsafe(held) == (first and second)


def test_a_failure_escapes_where_nothing_takes_it_or_there_is_none():
    for (errors, takes), field, (value, safe) in itertools.product(
        HANDLERS.items(), ["Catch", "Retry"], FIELDS
    ):
        reason = failure_escapes(handled(field, errors), value)
        assert reason is (Reject.HANDLER_TAKES_FAILURE if takes and not safe else None)


# Codes, with what of $states they read that is not the same: where every
# part of the state's own differs, where the context's do, where only the
# State part does, and where only the name does.
READS = {
    f"{INPUT}.a": (False, False, False, False),
    "$states.input.a": (True, False, False, False),
    "$states.context.Task.Token": (True, True, False, False),
    "$states.context.State.EnteredTime": (True, True, True, False),
    "$states.context.State.RetryCount": (True, True, True, False),
    "$states.context.State.Name": (True, True, True, True),
    "$states.context.State": (True, True, True, True),
    "$states.context": (True, True, True, True),
}


def test_code_reads_the_same_where_nothing_it_reads_differs():
    reasons = {
        Differs.STATES: Reject.STATE_CONTEXT_CHANGES,
        Differs.CONTEXT: Reject.STATE_CONTEXT_CHANGES,
        Differs.STATE: Reject.STATE_NAME_READ,
        Differs.NAME: Reject.NAME_READ,
    }
    for (one, first), (other, second) in itertools.product(READS.items(), repeat=2):
        for position, (differs, reason) in enumerate(reasons.items()):
            read = first[position] or second[position]
            assert context_invariant([one, other], differs) is (
                reason if read else None
            )
    assert all(context_invariant([], differs) is None for differs in Differs)


def test_what_reads_what_is_written_out():
    known = ["$a + 1", "$random()", "$now()", "'$eval'"]
    unknown = ["$eval('1')", "$map($x, $eval)", "$a +"]
    for one, other in itertools.product([*known, *unknown], repeat=2):
        reason = dependencies_known([one, other])
        assert (reason is None) == (one in known and other in known)
        assert reason in {None, Reject.DEPENDENCIES_UNKNOWN}


# Codes, with how a value read for $x in them fails: as the code itself where
# undefined passes through, and where the code reads it every time.
KEEPING = {
    "$x": (True, True),
    "$x + 1": (True, True),
    "$string($x)": (False, True),
    "[$x]": (False, True),
    "$x = 1": (False, True),
    "$c ? $x : 1": (False, False),
    "$c and $x": (False, False),
    "1": (False, False),
}


def test_a_failure_is_kept_where_the_code_fails_with_the_value():
    values = {SAFE: (True, True), FAILING: (False, True), UNDEFINED: (False, False)}
    for (code, (passes, always)), (value, (safe, defined)) in itertools.product(
        KEEPING.items(), values.items()
    ):
        kept = safe or passes or (defined and always)
        assert failure_kept(code, {"x": value}) is (
            None if kept else Reject.DROPS_FAILURE
        )
        # One value that is dropped refuses, whichever it is.
        for other in [{"y": SAFE, "x": value}, {"x": value, "y": SAFE}]:
            assert (failure_kept(code, other) is None) == kept


def test_each_field_is_before_or_after_the_effect_of_its_state():
    evaluated = {
        "Task": (["Arguments", "TimeoutSeconds"], ["Assign", "Output", "Catch"]),
        "Parallel": (["Arguments"], ["Assign", "Output", "Catch"]),
        "Map": (["Items", "MaxConcurrency"], ["ItemSelector", "Assign", "Output"]),
        "Wait": (["Seconds"], ["Assign", "Output"]),
        "Pass": (["Assign", "Output"], []),
        "Choice": (["Choices", "Assign"], []),
        "Fail": (["Error", "Cause"], []),
    }
    silent = {"Comment": "{% 1 %}", "Next": "{% 2 %}", "Branches": ["{% 3 %}"]}
    for kind, (before, after) in evaluated.items():
        for retry in [{}, {"Retry": []}]:
            state = {
                "Type": kind,
                **silent,
                **{key: [{"k": "{% $" + key + " %}"}] for key in [*before, *after]},
                **retry,
            }
            given = copy.deepcopy(state)
            again = "Retry" in retry and kind in {"Task", "Parallel", "Map"}
            assert fields_of(state) == [
                Field(f" ${key} ", key in before, again or key == "ItemSelector")
                for key in [*before, *after]
            ]
            assert state == given


# Codes, with how often they may read $x, at most.
COUNTS: dict[str, float] = {
    "$y": 0,
    "'$x'": 0,
    "$x + 1": 1,
    "$c ? $x : 1": 1,
    "[$x, $x]": 2,
    "$map($r, function($i) { $x })": float("inf"),
}


def test_a_variable_is_read_at_most_once_by_all_the_codes_together():
    for (one, first), (other, second) in itertools.product(COUNTS.items(), repeat=2):
        reason = read_at_most_once([one, other], "x")
        assert reason is (
            None if first + second <= 1 else Reject.CHANGES_EVALUATION_COUNT
        )
    assert read_at_most_once([], "x") is None


def test_a_value_that_changes_is_read_where_it_gives_what_it_gave():
    """A random value: in one evaluation in all. The time: in one code, which
    reads one time however often it does, right where it was read."""
    reads = [
        Read(code, near, again)
        for code, near, again in itertools.product(COUNTS, [True, False], [False, True])
    ]
    for one, other in itertools.product(reads, repeat=2):
        given = [one, other]
        reading = [r for r in given if r.code not in {"$y", "'$x'"}]
        again = any(r.repeated for r in reading)
        for steady in [SAFE, FAILING, UNDEFINED]:
            assert evaluated_as_before(steady, "x", given) is None
        assert evaluated_as_before(UNKNOWN, "x", given) is Reject.DEPENDENCIES_UNKNOWN
        once = not again and sum(COUNTS[r.code] for r in reading) <= 1
        assert evaluated_as_before(RANDOM, "x", given) is (
            None if once else Reject.CHANGES_EVALUATION_COUNT
        )
        found = evaluated_as_before(NOW, "x", given)
        if again or len(reading) > 1:
            assert found is Reject.CHANGES_EVALUATION_INSTANCE
        elif all(r.same_interval for r in reading):
            assert found is None
        else:
            assert found is Reject.CROSSES_EFFECT


def test_a_kept_assignment_evaluates_its_value_once_more():
    for (code, most), kept in itertools.product(COUNTS.items(), [set(), {"x"}, {"y"}]):
        reads = most > 0
        stays = "x" in kept
        assert evaluated_once({"x": SAFE}, [code], kept) is None
        found = evaluated_once({"x": RANDOM}, [code], kept)
        assert found is (None if most + stays <= 1 else Reject.CHANGES_EVALUATION_COUNT)
        found = evaluated_once({"x": NOW}, [code], kept)
        assert found is (
            Reject.CHANGES_EVALUATION_INSTANCE if reads and stays else None
        )
        # The reason is that of the first value that has one.
        found = evaluated_once({"z": SAFE, "x": UNKNOWN}, [code], kept)
        assert found is Reject.DEPENDENCIES_UNKNOWN


def test_what_an_assign_writes_is_the_expression_to_read_in_its_place():
    bindings = {"a": [1, {"k": "é"}], "b": 2}
    scalars: list[object] = [0, -1, 1.5, "", "it's", "{x", None, True]
    for one, other in itertools.product(scalars, repeat=2):
        for value in [one, [one, other], {"a": one, "b": [other]}]:
            found = assigned_value(value)
            assert found is not None
            assert evaluate(found.code, {}, {}) == value
            assert (found.defined, found.total) == (True, True)
    for code, names in {
        "$a[0]": {"a"},
        "$a": {"a"},
        "$count($b)": {"count", "b"},
    }.items():
        for defined, total in itertools.product([True, False], repeat=2):
            value = expression(code, frozenset({"z"}), defined=defined, total=total)
            found = assigned_value(value)
            assert found is not None
            assert evaluate(found.code, bindings, {}) == evaluate(code, bindings, {})
            assert (found.defined, found.total) == (defined, total)
            assert found.variables == names
            # The template of it says less, and one with others is no one
            # expression.
            assert assigned_value([value, 1]) is None
            assert assigned_value({"a": {"b": value.template}}) is None


def test_the_values_code_reads_are_those_of_the_names_it_reads():
    assign: dict[str, object] = {"a": SAFE, "b": 1, "c": {"k": FAILING}}
    given = copy.deepcopy(assign)
    codes = {"$a": {"a"}, "$b": {"b"}, "$c": {"c"}, "'$a'": set(), "$z": set()}
    for one, other in itertools.product(codes, repeat=2):
        reads = codes[one] | codes[other]
        found = resolve_reads(assign, [one, other], "here")
        assert (found is None) == ("c" in reads)
        assert found is None or found.keys() == reads
    assert resolve_reads(assign, None, "here") is None
    everything = resolve_reads({"a": SAFE, "b": 1}, None, "here")
    assert everything is not None and everything.keys() == {"a", "b"}
    assert assign == given


# Codes that read $a, with whether a value that reads $x means there what it
# means where $a is assigned.
HOLDERS = {
    "$a + 1": True,
    "[$a, $y]": True,
    "$map($r, function($i) { $a + $i })": True,
    "function($x) { $a + $x }": False,
    "($x := 2; $a)": False,
    "($a := 2; $a)": False,
    "'$a' & $a": False,
    "'$x' & $a": True,
    "$a +": False,
}


def test_a_value_reads_the_same_where_no_code_takes_its_names():
    value = expression("$x + 1", frozenset({"x"}))
    for (one, first), (other, second) in itertools.product(HOLDERS.items(), repeat=2):
        holder = {
            "Output": "{% " + one + " %}",
            "Assign": {"b": ["{% " + other + " %}"]},
        }
        assert reads_as(holder, "a", value) == (first and second)
        # A Comment is no code.
        assert reads_as({"Comment": holder["Output"]}, "a", value)


def test_a_value_that_reads_the_context_or_loses_a_name_is_captured():
    value = expression("$x + 1", frozenset({"x"}))
    context = expression("$exists($string()) ? 1 : 0")
    for code, same in HOLDERS.items():
        holder: dict[str, object] = {"Output": "{% " + code + " %}"}
        assert captures(holder, {"a": value}) is (None if same else Reject.NAME_CAPTURE)
        for values in [{"a": context}, {"a": value, "b": context}]:
            assert captures(holder, values) is Reject.READS_CONTEXT
        assert captures(holder, {}) is None


def test_every_expression_in_a_state_is_found_but_none_in_its_comment():
    codes = [" $a ", "$b", ""]
    for one, other in itertools.product(codes, repeat=2):
        first, second = "{%" + one + "%}", "{%" + other + "%}"
        for state, found in [
            ({"Output": first, "Comment": second}, [one]),
            ({"Assign": {"x": [first, 1, {"k": second}]}}, [one, other]),
            ([first, "text", None, "{% open", second], [one, other]),
            ({"Output": expression(one)}, [f" {one} "]),
        ]:
            assert expressions_in(state) == found


def test_a_refusal_is_noted_with_its_kind(caplog):
    caplog.set_level(logging.DEBUG, "sfnx.legality")
    assert not refused(None, "nowhere")
    assert caplog.text == ""
    for reason in Reject:
        assert reason.kind in {PROOF, BLANKET}
        assert refused(reason, "here")
        assert f"here: {reason.name} ({reason.kind})" in caplog.text
