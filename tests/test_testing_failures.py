"""What a local run gives when a Task fails, or a function of the test's
raises."""

import pytest
from footfault import Failure, Patch, Result, check, run

from sfnx import testing
from sfnx.testing import (
    EXCEEDED,
    Call,
    Execution,
    Record,
    Wait,
    attempt,
    entered,
    execution_context,
    retried,
    run_map,
    scope,
)

LAMBDA = "arn:aws:states:::lambda:invoke"
Ran = Result[Execution]
CAUGHT = {
    "error": "{% $states.errorOutput.Error %}",
    "cause": "{% $states.errorOutput.Cause %}",
    "retries": "{% $states.context.State.RetryCount %}",
}


def calling(name: str, **fields: object) -> dict[str, object]:
    return {
        "Type": "Task",
        "Resource": LAMBDA,
        "Arguments": {"name": name, "retry": "{% $states.context.State.RetryCount %}"},
        **fields,
    }


# "tried" retries Busy twice and catches the rest, "each" makes a call in each
# of its branches and is run again as a whole, once, and "last" has nothing to
# take a failure.
DEFINITION = {
    "QueryLanguage": "JSONata",
    "StartAt": "tried",
    "States": {
        "tried": calling(
            "tried",
            Retry=[
                {"ErrorEquals": ["Busy", "Never"], "MaxAttempts": 2},
                {"ErrorEquals": ["Busy"], "MaxAttempts": 9},
            ],
            Catch=[
                {"ErrorEquals": ["Other"], "Next": "last"},
                {"ErrorEquals": ["States.ALL"], "Output": CAUGHT, "Next": "caught"},
            ],
            Next="each",
        ),
        "caught": {"Type": "Succeed"},
        "each": {
            "Type": "Parallel",
            "Branches": [
                {"StartAt": name, "States": {name: calling(name, End=True)}}
                for name in ("left", "right")
            ],
            "Retry": [{"ErrorEquals": ["States.TaskFailed"], "MaxAttempts": 1}],
            "Next": "pause",
        },
        "pause": {"Type": "Wait", "Seconds": 3, "Next": "last"},
        "last": calling(
            "last",
            Output={
                "branches": "{% $states.input %}",
                "result": "{% $states.result %}",
                "at": "{% $now() %}",
            },
            End=True,
        ),
    },
}
WHOLE = {"branches": ["left", "right"], "result": "last", "at": "then"}
NOW = {
    "QueryLanguage": "JSONata",
    "StartAt": "s",
    "States": {"s": {"Type": "Succeed", "Output": "{% $now() %}"}},
}


class Given:
    """The functions a test gives to run."""

    def tasks(self, call: Call) -> object:
        assert isinstance(call.arguments, dict)
        return call.arguments["name"]

    def waited(self, wait: Wait) -> None:
        assert wait == Wait("pause", 3, None)

    def now(self) -> str:
        return "then"


def test_a_failed_task_is_retried_caught_or_ends_the_run():
    given = Given()
    busy = testing.Failure("Busy", "try later")
    late = testing.Failure("States.Timeout", "too late")
    fatal = testing.Failure("States.Runtime", "no one catches it")
    failures = [Failure(e) for e in (busy, late, fatal, KeyError("a bug"))]

    def failed(result: Ran, state: str) -> list[testing.Failure]:
        """The failures of the calls a state made."""
        return [
            call.failure.effect
            for call in result.failed_calls(to=given.tasks)
            if call.args[0].state == state
            and isinstance(call.failure.effect, testing.Failure)
        ]

    def made(result: Ran, state: str) -> list[Call]:
        calls = [call.args[0] for call in result.calls(to=given.tasks)]
        return [call for call in calls if call.state == state]

    def a_run_in_which_nothing_fails_for_good_gives_its_output(result: Ran) -> None:
        ended = result.return_value
        if not result.failures():
            assert isinstance(ended, Execution)
            assert ended.output == WHOLE
        if result.failures() == [failures[0]] and not failed(result, "last"):
            assert isinstance(ended, Execution)
            assert ended.output == WHOLE

    def every_call_is_recorded_failed_or_not(result: Ran) -> None:
        ended = result.return_value
        if isinstance(ended, Execution):
            calls = [call.args[0] for call in result.calls(to=given.tasks)]
            assert list(ended.calls) == calls

    def a_call_made_again_tells_how_often_its_state_was_retried(result: Ran) -> None:
        for retries, call in enumerate(made(result, "tried")):
            assert call.arguments == {"name": "tried", "retry": retries}

    def a_state_is_tried_again_as_often_as_its_first_retrier_says(
        result: Ran,
    ) -> None:
        errors = [failure.error for failure in failed(result, "tried")]
        assert len(made(result, "tried")) <= 3
        if set(errors) == {"Busy"} and len(errors) < 3:
            assert len(made(result, "tried")) == len(errors) + 1

    def what_the_retries_leave_is_caught_with_its_cause(result: Ran) -> None:
        errors = failed(result, "tried")
        ended = result.return_value
        if errors and errors[-1] is late:
            assert isinstance(ended, Execution)
            assert ended.states == ("tried", "caught")
            assert ended.output == {
                "error": "States.Timeout",
                "cause": "too late",
                "retries": len(errors) - 1,
            }
        if errors == [busy, busy, busy]:
            assert isinstance(ended, Execution)
            assert ended.output == {
                "error": "Busy",
                "cause": "try later",
                "retries": 2,
            }

    def a_parallel_is_run_again_with_every_branch(result: Ran) -> None:
        in_branches = failed(result, "left") + failed(result, "right")
        if in_branches == [busy]:
            assert len(made(result, "left")) == 2
            assert made(result, "right")
        # States.TaskFailed does not match States.Timeout.
        if in_branches == [late]:
            assert len(made(result, "left")) == 1

    def an_error_nothing_takes_ends_the_run(result: Ran) -> None:
        ended = result.return_value
        for failure in failed(result, "last") + [
            e
            for state in ("tried", "left")
            for e in failed(result, state)
            if e is fatal
        ]:
            assert isinstance(ended, Execution)
            assert (ended.error, ended.cause) == (failure.error, failure.cause)
            try:
                _ = ended.output
            except testing.Failure as raised:
                assert (raised.error, raised.cause) == (failure.error, failure.cause)
            else:
                raise AssertionError("the output of a failed run is not its error")

    def what_is_no_failure_of_a_task_reaches_the_test(result: Ran) -> None:
        for failure in result.failures():
            if not isinstance(failure.effect, testing.Failure):
                assert result.raised is failure.effect

    def the_functions_are_replaced_for_the_run_only(result: Ran) -> None:
        assert testing.run(NOW, {}).output != "then"

    check(
        run(
            testing.run,
            args=lambda: [DEFINITION, {}, given.tasks],
            kwargs={
                # Each function is looked up when it is called, as run puts
                # another in its place by then.
                "functions": {"now": lambda: given.now()},
                "on_wait": lambda wait: given.waited(wait),
            },
            patches=[
                Patch(given.tasks, failures=failures),
                Patch(given.waited, failures=[Failure(LookupError("the wait"))]),
                Patch(given.now, failures=[Failure(IndexError("the clock"))]),
            ],
        ),
        a_run_in_which_nothing_fails_for_good_gives_its_output,
        every_call_is_recorded_failed_or_not,
        a_call_made_again_tells_how_often_its_state_was_retried,
        a_state_is_tried_again_as_often_as_its_first_retrier_says,
        what_the_retries_leave_is_caught_with_its_cause,
        a_parallel_is_run_again_with_every_branch,
        an_error_nothing_takes_ends_the_run,
        what_is_no_failure_of_a_task_reaches_the_test,
        the_functions_are_replaced_for_the_run_only,
    )


BUSY = testing.Failure("Busy", "try later")
LATE = testing.Failure("States.Timeout", "too late")
BUG = KeyError("a bug")
CONTEXT = execution_context({}, "then")
FRAME = {"input": {}, "context": entered(CONTEXT, "s", {"Type": "Task"})}


def recording(given: Given) -> Record:
    """A record of the calls answered by the tasks of given, looked up at each
    call."""
    return Record(lambda call: given.tasks(call))


def the_call_s_own_failure_comes_out(result: Result) -> None:
    if result.failures():
        assert result.raised is result.failures()[-1].effect


def test_a_call_is_recorded_whether_it_fails_or_not():
    given = Given()
    record = recording(given)
    call = Call("s", LAMBDA, {"name": "s"})

    def it_is_recorded_once(result: Result) -> None:
        assert record.calls == [call]
        assert (result.return_value == "s") == (not result.failures())

    check(
        run(
            record.call,
            args=[call.state, call.resource, call.arguments],
            patches=[Patch(given.tasks, failures=[Failure(BUSY), Failure(BUG)])],
            reset=[record],
        ),
        it_is_recorded_once,
        the_call_s_own_failure_comes_out,
    )


def test_a_task_tried_once_gives_its_result_or_its_failure():
    given = Given()
    record = recording(given)
    variables: dict[str, object] = {"x": 0}
    state = calling(
        "s", Assign={"x": "{% $x + 1 %}"}, Output="{% [$x, $states.result] %}"
    )

    def it_is_called_once(result: Result) -> None:
        assert len(record.calls) == 1

    def what_it_assigns_is_given_and_not_yet_assigned(result: Result) -> None:
        assert variables == {"x": 0}
        if not result.failures():
            assert result.return_value == ({"x": 1}, [0, "s"])

    check(
        run(
            attempt,
            args=[state, "s", variables, FRAME, CONTEXT, record],
            patches=[Patch(given.tasks, failures=[Failure(BUSY), Failure(BUG)])],
            reset=[record, variables],
        ),
        it_is_called_once,
        what_it_assigns_is_given_and_not_yet_assigned,
        the_call_s_own_failure_comes_out,
    )


def test_a_state_is_retried_by_the_first_retrier_that_takes_its_error():
    """Each retrier counts its own, and the counts are what a Catch reads."""
    given = Given()
    record = recording(given)
    retries: list[int] = []
    allowed = {BUSY: 2, LATE: 1}
    state = calling(
        "s",
        Retry=[
            {"ErrorEquals": ["Busy"], "MaxAttempts": 2},
            {"ErrorEquals": ["States.Timeout"], "MaxAttempts": 1},
            {"ErrorEquals": ["States.ALL"], "MaxAttempts": 9},
        ],
    )

    def each_retrier_counts_what_it_took(result: Result) -> None:
        errors = [failure.effect for failure in result.failures()]
        given_up = result.raised is not None and result.raised is not BUG
        for index, (error, most) in enumerate(allowed.items()):
            took = errors.count(error) - (given_up and errors[-1] is error)
            assert retries[index] == took <= most
        assert retries[2] == 0

    def it_fails_only_with_an_error_that_used_its_attempts_up(result: Result) -> None:
        errors = [failure.effect for failure in result.failures()]
        used_up = any(errors.count(e) > most for e, most in allowed.items())
        assert (result.raised is not None) == (used_up or BUG in errors)
        assert result.raised is None or result.raised is errors[-1]

    def each_call_tells_the_retries_before_it(result: Result) -> None:
        told = [call.arguments["retry"] for call in record.calls]
        assert told == list(range(len(told)))

    check(
        run(
            retried,
            args=[state, "s", {}, {}, CONTEXT, record, retries],
            patches=[
                Patch(
                    given.tasks, failures=[Failure(BUSY), Failure(LATE), Failure(BUG)]
                )
            ],
            reset=[record, retries],
        ),
        each_retrier_counts_what_it_took,
        it_fails_only_with_an_error_that_used_its_attempts_up,
        each_call_tells_the_retries_before_it,
    )


def test_the_states_of_a_scope_end_with_an_output_or_the_failure_none_takes():
    given = Given()
    record = recording(given)
    variables: dict[str, object] = {"x": 0}
    definition = {
        "StartAt": "first",
        "States": {
            "first": calling(
                "first",
                Assign={"x": 1},
                Catch=[
                    {
                        "ErrorEquals": ["Busy"],
                        "Assign": {"x": 2},
                        "Output": "{% $states.errorOutput %}",
                        "Next": "second",
                    }
                ],
                Next="second",
            ),
            "second": calling(
                "second", Output="{% [$x, $states.input, $states.result] %}", End=True
            ),
        },
    }
    caught = {"Error": "Busy", "Cause": "try later"}

    def failed(state: str, result: Result) -> list[object]:
        return [
            call.failure.effect
            for call in result.failed_calls()
            if call.args[0].state == state
        ]

    def a_failure_a_catcher_takes_goes_its_way(result: Result) -> None:
        taken = failed("first", result) == [BUSY]
        if result.raised is None:
            expected = [2, caught, "second"] if taken else [1, "first", "second"]
            assert result.return_value == expected

    def a_failure_none_takes_comes_out(result: Result) -> None:
        errors = [e for e in failed("first", result) if e is not BUSY]
        errors += failed("second", result)
        assert result.raised is (errors[0] if errors else None)

    def the_states_entered_are_those_that_were_called(result: Result) -> None:
        assert record.states == [call.state for call in record.calls]

    check(
        run(
            scope,
            args=[definition, variables, {}, CONTEXT, record],
            patches=[
                Patch(
                    given.tasks, failures=[Failure(BUSY), Failure(LATE), Failure(BUG)]
                )
            ],
            reset=[record, variables],
        ),
        a_failure_a_catcher_takes_goes_its_way,
        a_failure_none_takes_comes_out,
        the_states_entered_are_those_that_were_called,
    )


@pytest.mark.parametrize("tolerated", [None, 0, 1, 3])
def test_a_map_has_every_item_in_its_place_or_fails(tolerated):
    """None is an inline Map, which tolerates no failure."""
    given = Given()
    record = recording(given)
    items = ["a", "b", "c"]
    variables: dict[str, object] = {}
    processor: dict[str, object] = {
        "StartAt": "each",
        "States": {
            "each": {
                "Type": "Task",
                "Resource": LAMBDA,
                "Arguments": {"name": "{% $states.input %}"},
                "End": True,
            }
        },
    }
    state: dict[str, object] = {"Type": "Map", "ItemProcessor": processor}
    if tolerated is not None:
        processor["ProcessorConfig"] = {"Mode": "DISTRIBUTED"}
        state["ToleratedFailureCount"] = tolerated

    def failed(result: Result) -> dict[str, testing.Failure]:
        """The items whose Task failed, each with its failure."""
        return {
            call.args[0].arguments["name"]: call.failure.effect
            for call in result.failed_calls()
        }

    def a_result_is_each_item_s_own(result: Result) -> None:
        errors = failed(result)
        if result.raised is None:
            assert result.return_value == [
                {"Status": "FAILED", "Error": e.error, "Cause": e.cause}
                if (e := errors.get(item))
                else item
                for item in items
            ]

    def it_fails_where_more_items_fail_than_it_tolerates(result: Result) -> None:
        exceeded = testing.Failure("States.ExceedToleratedFailureThreshold", EXCEEDED)
        error = BUSY if tolerated is None else exceeded
        fails = len(failed(result)) > (tolerated or 0)
        raised = result.raised and (result.raised.error, result.raised.cause)
        assert raised == ((error.error, error.cause) if fails else None)

    def only_an_inline_map_stops_at_a_failure(result: Result) -> None:
        called = [call.arguments["name"] for call in record.calls]
        stopped = tolerated is None and result.raised is not None
        assert called == (
            items[: items.index(*failed(result)) + 1] if stopped else items
        )

    check(
        run(
            run_map,
            args=[state, "m", variables, {**FRAME, "input": items}, CONTEXT, record],
            patches=[Patch(given.tasks, failures=[Failure(BUSY)])],
            reset=[record],
        ),
        a_result_is_each_item_s_own,
        it_fails_where_more_items_fail_than_it_tolerates,
        only_an_inline_map_stops_at_a_failure,
    )
