"""The corpus run locally, and the judgments the AWS runner shares with it."""

import itertools
import json
import re
from pathlib import Path

import pytest

from tests import corpus
from tests.corpus import CASES, Condition, Error, Failed, Result, Value


def test_ids_are_unique():
    ids = [case.id for case in CASES]
    assert len(ids) == len(set(ids))


def test_ids_fit_in_the_name_of_a_state_machine():
    """tests/aws_corpus.py names a machine sfnx-corpus-<run>-<id>, with a run
    of 8 characters, and Step Functions takes at most 80."""
    assert max(len(case.id) for case in CASES) <= 80 - len("sfnx-corpus-12345678-")


def test_every_category_has_a_case():
    assert {case.category for case in CASES} == {
        "truth",
        "numbers",
        "join",
        "unpack",
        "lists",
        "dicts",
        "quantifiers",
        "missing",
        "encoding",
        "times",
        "volatile",
        "catch",
        "retry",
        "choice",
    }


BACKED = [case for case in CASES if case.backs]
DESIGN = (Path(__file__).parent.parent / "docs" / "design.md").read_text()


@pytest.mark.parametrize("case", BACKED, ids=[case.id for case in BACKED])
def test_the_design_names_a_case_where_it_states_what_the_case_backs(case):
    """The phrase occurs once, and the first citation after it, in the same
    paragraph, names the case."""
    assert DESIGN.count(case.backs) == 1
    rest = DESIGN[DESIGN.index(case.backs) :].split("\n")[0]
    citation = re.search(r"corpus: ([^)]*)\)", rest)
    assert citation is not None
    assert f"`{case.id}`" in citation[1]


def test_the_design_names_only_cases_that_back_it():
    named = {
        name
        for names in re.findall(r"corpus: ([^)]*)\)", DESIGN)
        for name in re.findall(r"`([^`]*)`", names)
    }
    assert named == {case.id for case in BACKED}


SHAPED = [case for case in CASES if case.states]


@pytest.mark.parametrize("case", SHAPED, ids=[case.id for case in SHAPED])
def test_the_definition_has_the_states_the_case_relies_on(case):
    assert corpus.state_types(corpus.compiled(case)) == case.states


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_the_local_run_gives_what_the_case_expects(case):
    verdict = corpus.judge_locally(case, corpus.run_locally(case))
    assert verdict.passed, verdict.detail


PYTHON = [case for case in CASES if case.python]


@pytest.mark.parametrize("case", PYTHON, ids=[case.id for case in PYTHON])
def test_cpython_agrees_where_the_case_says_so(case):
    verdict = corpus.judge(case.expected, corpus.in_python(case))
    assert verdict.passed, verdict.detail


def test_the_conditions_of_the_cases_exist():
    for case in CASES:
        if case.on_aws is not None:
            assert case.on_aws.name in corpus.CONDITIONS


NUMBERS: list[object] = [-0.1, 0, 0.25, 0.49, 0.5, 0.999, 1]
OTHERS: list[object] = [True, False, None, "0.2", "false", "ab", [], [0.5], {}]


def test_a_condition_holds_for_the_values_its_name_says():
    """Each number of a list of them, and values of every other type."""
    held = {name: [] for name in corpus.CONDITIONS}
    pairs: list[object] = [
        list(pair) for pair in itertools.product([*NUMBERS, False], repeat=2)
    ]
    for name, condition in corpus.CONDITIONS.items():
        held[name] = [v for v in [*NUMBERS, *OTHERS, *pairs] if condition(v)]
    below = [0, 0.25, 0.49, 0.5, 0.999]
    assert held == {
        "a number in [0, 0.5)": [0, 0.25, 0.49],
        "a number in [0, 1)": below,
        "false": [False],
        "two numbers in [0, 1)": [
            p
            for p in pairs
            if isinstance(p, list)
            and all(v in below for v in p if v is not False)
            and not any(v is False for v in p)
        ],
        "two equal numbers in [0, 1)": [[v, v] for v in below],
    }


VALUES: list[object] = [None, True, False, 0, 1, 1.0, "1", "", [], [1], [True]]
VALUES += [{}, {"a": 1}, {"a": True}, {"b": 1}]


def test_values_are_the_same_where_their_json_is():
    for left, right in itertools.product(VALUES, repeat=2):
        texts = [json.dumps(v).replace("1.0", "1") for v in (left, right)]
        assert corpus.same(left, right) is (texts[0] == texts[1])


def test_an_outcome_passes_where_it_is_what_the_case_expects():
    expected = {
        Value(1): [Result(1)],
        Value(None): [Result(None)],
        Error("E"): [Failed("E"), Failed("E", "c")],
        Condition("false"): [Result(False)],
    }
    outcomes = [Result(v) for v in (1, True, None, False, 0)]
    outcomes += [Failed("E"), Failed("E", "c"), Failed("F")]
    for (expectation, passing), outcome in itertools.product(
        expected.items(), outcomes
    ):
        verdict = corpus.judge(expectation, outcome)
        assert verdict.passed is any(repr(outcome) == repr(p) for p in passing)
        # A verdict that does not pass says what came instead.
        assert bool(verdict.detail) is not verdict.passed
        came = outcome.error if isinstance(outcome, Failed) else None
        assert verdict.passed or (came or json.dumps(outcome.value)) in verdict.detail


def test_a_right_value_passes_only_from_the_right_number_of_calls():
    for case in [case for case in CASES if case.random]:
        for value, calls in itertools.product([True, False], range(4)):
            right = case.expected
            outcome = Failed("Other")
            if value:
                outcome = (
                    Failed(right.error)
                    if isinstance(right, Error)
                    else Result(getattr(right, "value", None))
                )
            verdict = corpus.judge_locally(case, corpus.LocalRun(outcome, calls))
            assert verdict.passed is (value and calls == case.calls)


def test_a_status_is_whether_a_verdict_passed():
    assert corpus.status_of(corpus.Verdict(True)) == "passed"
    assert corpus.status_of(corpus.Verdict(False, "x")) == "mismatch"


def test_the_cases_selected_are_those_named_in_their_order():
    ids = ["truth-zero", "volatile-modulo-once"]
    categories = ["volatile", "truth"]
    for some, more in itertools.product(
        [[], ids[:1], ids[1:], ids], [[], categories[:1], categories]
    ):
        found = corpus.select(iter(CASES), some, more)
        wanted = [c for c in CASES if c.id in some or c.category in more]
        assert found == (wanted if some or more else list(CASES))
        with pytest.raises(ValueError, match="no such case or category: nope"):
            corpus.select(CASES, [*some, "nope"], more)
        with pytest.raises(ValueError, match="no such case or category: truth-zero"):
            corpus.select(CASES, some, [*more, "truth-zero"])


TYPES = ["Pass", "Succeed", "Map", "Parallel", "Task"]


def states_of(types: tuple[str, ...]) -> dict[str, object]:
    return {"States": {f"s{i}": {"Type": kind} for i, kind in enumerate(types)}}


def test_the_types_of_the_states_are_in_the_order_written():
    for size in range(4):
        for types in itertools.product(TYPES, repeat=size):
            assert corpus.state_types(states_of(types)) == types


def test_only_one_state_that_holds_no_other_runs_in_test_state():
    for size in range(1, 3):
        for types in itertools.product(TYPES, repeat=size):
            alone = types in {("Pass",), ("Succeed",), ("Task",)}
            expected = "test-state" if alone else "execution"
            assert corpus.route_of(states_of(types)) == expected


def test_the_outcome_of_a_response_is_its_output_or_its_error():
    for value in VALUES:
        response = {"status": "SUCCEEDED", "output": json.dumps(value)}
        assert corpus.outcome_of(response) == Result(value)
    for status, error, cause in itertools.product(
        ["FAILED", "TIMED_OUT"], [None, "E"], [None, "why"]
    ):
        response = {"status": status}
        response |= {"error": error} if error else {}
        response |= {"cause": cause} if cause else {}
        assert corpus.outcome_of(response) == Failed(error or status, cause or "")
