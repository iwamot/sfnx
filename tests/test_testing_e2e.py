"""Definitions run from end to end with sfnx.testing, in the main ways a test
of a workflow does, with what Step Functions gives for them."""

from sfnx.testing import Call, Failure, Wait, run

RESERVE = "arn:aws:states:::aws-sdk:dynamodb:updateItem"
CHARGE = "arn:aws:states:::lambda:invoke"
READ = "arn:aws:states:::s3:getObject"
# An order whose items are reserved one by one and paid for at once, and what
# is done where the payment fails.
ORDER = {
    "QueryLanguage": "JSONata",
    "StartAt": "check",
    "States": {
        "check": {
            "Type": "Choice",
            "Choices": [
                {
                    "Condition": "{% $count($states.input.items) > 0 %}",
                    "Assign": {"id": "{% $states.input.id %}"},
                    "Next": "reserve",
                }
            ],
            "Default": "empty",
        },
        "empty": {"Type": "Fail", "Error": "Empty", "Cause": "nothing to buy"},
        "reserve": {
            "Type": "Map",
            "Items": "{% $states.input.items %}",
            "ItemSelector": {
                "at": "{% $states.context.Map.Item.Index %}",
                "sku": "{% $states.context.Map.Item.Value.sku %}",
            },
            "ItemProcessor": {
                "StartAt": "take",
                "States": {
                    "take": {
                        "Type": "Task",
                        "Resource": RESERVE,
                        "Arguments": {"Key": "{% $id & '/' & $states.input.sku %}"},
                        "Output": "{% $states.result.price %}",
                        "End": True,
                    }
                },
            },
            "Assign": {"total": "{% $sum($states.result) %}"},
            "Next": "pause",
        },
        "pause": {"Type": "Wait", "Seconds": 5, "Next": "both"},
        "both": {
            "Type": "Parallel",
            "Arguments": {"total": "{% $total %}"},
            "Branches": [
                {
                    "StartAt": "charge",
                    "States": {
                        "charge": {
                            "Type": "Task",
                            "Resource": CHARGE,
                            "Arguments": "{% $states.input %}",
                            "Retry": [{"ErrorEquals": ["Busy"], "MaxAttempts": 2}],
                            "End": True,
                        }
                    },
                },
                {
                    "StartAt": "note",
                    "States": {
                        "note": {
                            "Type": "Pass",
                            "Output": "{% $formatNumber($total, '#,##0.00') %}",
                            "End": True,
                        }
                    },
                },
            ],
            "Catch": [
                {
                    "ErrorEquals": ["States.ALL"],
                    "Output": {"unpaid": "{% $states.errorOutput.Error %}"},
                    "Next": "done",
                }
            ],
            "Next": "done",
        },
        "done": {"Type": "Succeed"},
    },
}
# A distributed Map of the rows of a file, three at a time.
ROWS = {
    "QueryLanguage": "JSONata",
    "StartAt": "rows",
    "States": {
        "rows": {
            "Type": "Map",
            "Label": "rows",
            "ItemReader": {
                "Resource": READ,
                "Arguments": {"Bucket": "b", "Key": "{% $states.input.key %}"},
            },
            "ItemBatcher": {"MaxItemsPerBatch": 3, "BatchInput": {"dry": True}},
            "ItemProcessor": {
                "ProcessorConfig": {"Mode": "DISTRIBUTED", "ExecutionType": "EXPRESS"},
                "StartAt": "add",
                "States": {
                    "add": {
                        "Type": "Succeed",
                        "Output": "{% $sum($states.input.Items) %}",
                    }
                },
            },
            "End": True,
        }
    },
}
ITEMS = [{"sku": "a"}, {"sku": "b"}]


class Shop:
    """The services an order calls, whose payment is busy so many times."""

    def __init__(self, busy: int) -> None:
        self.busy = busy

    def __call__(self, call: Call) -> object:
        if call.resource == RESERVE:
            return {"price": 750}
        if self.busy:
            self.busy -= 1
            raise Failure("Busy", "again")
        return "paid"


def test_an_order_is_paid_for():
    waits: list[Wait] = []
    ran = run(ORDER, {"id": "o1", "items": ITEMS}, Shop(busy=1), on_wait=waits.append)
    assert ran.output == ["paid", "1,500.00"]
    assert ran.states == (
        *("check", "reserve", "take", "take", "pause", "both", "charge", "note"),
        "done",
    )
    assert ran.calls == (
        Call("take", RESERVE, {"Key": "o1/a"}),
        Call("take", RESERVE, {"Key": "o1/b"}),
        Call("charge", CHARGE, {"total": 1500}),
        Call("charge", CHARGE, {"total": 1500}),
    )
    assert waits == [Wait("pause", 5, None)]


def test_an_order_that_cannot_be_paid_for_is_caught():
    ran = run(ORDER, {"id": "o1", "items": ITEMS}, Shop(busy=3))
    assert ran.output == {"unpaid": "Busy"}


def test_an_order_of_nothing_fails():
    ran = run(ORDER, {"id": "o1", "items": []})
    assert (ran.error, ran.cause) == ("Empty", "nothing to buy")


def test_the_rows_of_a_file_are_added_in_batches():
    ran = run(ROWS, {"key": "k"}, lambda call: [1, 2, 3, 4])
    assert ran.output == [6, 4]
    assert ran.calls == (Call("rows", READ, {"Bucket": "b", "Key": "k"}),)


def test_a_function_is_replaced_for_one_run():
    machine = {
        "QueryLanguage": "JSONata",
        "StartAt": "id",
        "States": {"id": {"Type": "Succeed", "Output": "{% $uuid() %}"}},
    }
    assert run(machine, None, functions={"uuid": lambda: "u1"}).output == "u1"


def test_an_expression_calls_the_functions_as_step_functions_does():
    output = {
        "partition": "{% $partition([1, 2, 3, 4], 3) %}",
        "range": "{% $range(0, 10, 5) %}",
        "hash": "{% $hash('abc', 'MD5') %}",
        "parse": "{% $parse('{\"a\": null}') %}",
        "string": "{% $string({'a': 1.0, 'é': null}) %}",
        "round": "{% $formatNumber(0.125, '0.00') %}",
        "decode": "{% $decodeUrlComponent('a+b') %}",
        "base64": "{% $base64decode('YWJ') %}",
        "date": "{% $fromMillis(1510067557121, '[Y0001]-[M01]-[D01]') %}",
        "millis": "{% $toMillis('2017-11-07T15:07:54.972Z') %}",
        "context": "{% ['1', '2'].$number() %}",
        "each": "{% $map([1, 2], $string) %}",
        "sort": "{% $sort([3, 1, 2], function($a, $b) { $a < $b }) %}",
        "null": "{% $count(null) %}",
        "match": "{% $contains('Hello World', /W\\w+/) %}",
    }
    machine = {
        "QueryLanguage": "JSONata",
        "StartAt": "s",
        "States": {"s": {"Type": "Succeed", "Output": output}},
    }
    assert run(machine, None).output == {
        "partition": [[1, 2, 3], [4]],
        "range": [0, 5, 10],
        "hash": "900150983cd24fb0d6963f7d28e17f72",
        "parse": {"a": None},
        "string": '{"a":1,"é":null}',
        "round": "0.12",
        "decode": "a b",
        "base64": "ab",
        "date": "2017-11-07",
        "millis": 1510067274972,
        "context": [1, 2],
        "each": ["1", "2"],
        "sort": [3, 2, 1],
        "null": 1,
        "match": True,
    }
