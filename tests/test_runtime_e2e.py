"""A workflow module run as Python: its functions are called like any other."""

from sfnx import distributed_map, inline_map, parallel, state_machine, wait


@state_machine(timeout=300)
def total(input):
    def add(prices, rate):
        return sum(prices) * rate

    def line(item, index):
        return [index, item]

    wait(60)
    [lines, sums] = parallel(
        lambda: inline_map(line, input["prices"]),
        lambda: distributed_map(
            add, input["prices"], args={"rate": 2}, batch={"MaxItemsPerBatch": 2}
        ),
    )
    return {"lines": lines, "total": sum(sums)}


def test_a_workflow_runs_as_python():
    assert total({"prices": [1, 2, 3]}) == {
        "lines": [[0, 1], [1, 2], [2, 3]],
        "total": 12,
    }
