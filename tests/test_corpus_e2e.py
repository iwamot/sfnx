"""The corpus of tests/corpus.py compiled and run: each case gives what it says
it does, here and, where it says so, in CPython."""

import re
from pathlib import Path

import pytest

from tests import corpus
from tests.corpus import CASES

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
