"""What the names a workflow imports do as Python when a function they are given
fails."""

from collections.abc import Callable

from footfault import Failure, Patch, Result, check, run

import sfnx

ITEMS = ["a", "b", "c"]
FAILURES = [Failure(ValueError("declined")), Failure(KeyError("a bug"))]


class Given:
    """The function a workflow gives, which says what it was called with."""

    def __init__(self) -> None:
        self.called: list[object] = []

    def work(self, item: object) -> object:
        self.called.append(item)
        return [item]


def promises(given: Given) -> list[Callable[[Result], None]]:
    def each_item_is_worked_on_or_the_failure_comes_out(result: Result) -> None:
        if result.failures():
            assert result.raised is result.failures()[0].effect
        else:
            assert result.return_value == [[item] for item in ITEMS]

    def nothing_is_called_after_a_failure(result: Result) -> None:
        # A call that fails does not reach the function.
        assert given.called == ITEMS[: len(result.calls()) - len(result.failures())]
        assert not result.failures() or result.calls()[-1].failure

    return [
        each_item_is_worked_on_or_the_failure_comes_out,
        nothing_is_called_after_a_failure,
    ]


def test_a_branch_that_fails_fails_the_parallel():
    given = Given()
    branches = [lambda item=item: given.work(item) for item in ITEMS]
    patches = [Patch(given.work, failures=FAILURES)]
    check(
        run(sfnx.parallel, args=branches, patches=patches, reset=[given]),
        *promises(given),
    )


def test_an_item_that_fails_fails_the_inline_map():
    given = Given()
    patches = [Patch(given.work, failures=FAILURES)]
    check(
        run(
            sfnx.inline_map,
            args=lambda: [given.work, ITEMS],
            patches=patches,
            reset=[given],
        ),
        *promises(given),
    )


def test_an_item_that_fails_fails_the_distributed_map():
    given = Given()
    patches = [Patch(given.work, failures=FAILURES)]
    check(
        run(
            sfnx.distributed_map,
            args=lambda: [given.work, ITEMS],
            patches=patches,
            reset=[given],
        ),
        *promises(given),
    )
