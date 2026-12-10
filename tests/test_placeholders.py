from sfnx.cli import main
from sfnx.placeholders import envsubst, placeholders, table


def machine(states: dict[str, object], **top: object) -> dict[str, object]:
    return {"StartAt": next(iter(states)), "States": states, **top}


def task(resource: str, **fields: object) -> dict[str, object]:
    return {"Type": "Task", "Resource": resource, "End": True, **fields}


LAMBDA = "arn:aws:states:::lambda:invoke"


def test_each_name_with_the_states_that_use_it():
    found = placeholders(
        {
            "pay": machine(
                {
                    # A resource ARN, and a string argument.
                    "charge": task("${ChargeArn}"),
                    "notify": task(LAMBDA, Arguments={"FunctionName": "${Notify}"}),
                    # The same name again, and two names in one string.
                    "receipt": task(
                        LAMBDA,
                        Arguments={"FunctionName": "${Notify}", "Payload": "${A}-${B}"},
                    ),
                    # A placeholder inside a JSONata expression is one too.
                    "total": {
                        "Type": "Pass",
                        "Output": "{% $states.input.total & '${Currency}' %}",
                        "End": True,
                    },
                }
            )
        }
    )
    assert found == {
        "A": ["receipt"],
        "B": ["receipt"],
        "ChargeArn": ["charge"],
        "Currency": ["total"],
        "Notify": ["notify", "receipt"],
    }


def test_text_that_is_not_a_placeholder():
    found = placeholders(
        {
            "pay": machine(
                {
                    "a": {"Type": "Pass", "Output": "{% $count + 1 %}", "End": True},
                    "b": {
                        "Type": "Pass",
                        "Output": "${} ${1st} $ {Name} $Name",
                        "End": True,
                    },
                }
            )
        }
    )
    assert found == {}


def test_a_nested_state_is_named_rather_than_the_state_holding_it():
    inner = machine({"fetch": task("${FetchArn}")})
    found = placeholders(
        {
            "pay": machine(
                {
                    "both": {
                        "Type": "Parallel",
                        "Branches": [inner, inner],
                        "End": True,
                    },
                    "each": {
                        "Type": "Map",
                        "Items": "${ItemsKey}",
                        "ItemProcessor": {
                            "ProcessorConfig": {"Mode": "${Mode}"},
                            **machine({"store": task("${StoreArn}")}),
                        },
                        "End": True,
                    },
                }
            )
        }
    )
    assert found == {
        "FetchArn": ["fetch"],
        # What a Map holds beside its states is the Map's own.
        "ItemsKey": ["each"],
        "Mode": ["each"],
        "StoreArn": ["store"],
    }


def test_several_machines_name_the_machine_too():
    found = placeholders(
        {
            "pay": machine({"go": task("${Arn}")}, Comment="uses ${Table}"),
            "refund": machine({"go": task("${Arn}")}),
        }
    )
    # A placeholder outside every state is listed with its machine's name.
    assert found == {"Arn": ["pay.go", "refund.go"], "Table": ["pay"]}


def test_table_and_envsubst():
    found = {"ChargeArn": ["charge"], "Notify": ["notify", "receipt"]}
    assert table(found) == "ChargeArn  charge\nNotify     notify, receipt\n"
    assert envsubst(found) == "${ChargeArn} ${Notify}\n"
    # With none, the table is empty and envsubst is given nothing to fill in.
    assert table({}) == ""
    assert envsubst({}) == "\n"


SOURCE = """\
from sfnx import aws, state_machine


@state_machine
def pay(input):
    aws.optimized.lambda_.invoke(FunctionName="${ChargeFunctionArn}", Payload=input)
    return aws.sdk.dynamodb.get_item(TableName="${Table}", Key=input)
"""


def test_cli_lists_the_placeholders_of_a_source(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text(SOURCE)
    assert main(["placeholders", str(source)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == ["ChargeFunctionArn", "Table"]
    assert main(["placeholders", "--envsubst", str(source)]) == 0
    assert capsys.readouterr().out == "${ChargeFunctionArn} ${Table}\n"


def test_cli_rejects_a_source_as_compile_does(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text("x = 1\n")
    assert main(["placeholders", str(source)]) == 1
    assert capsys.readouterr().err.startswith(f"{source}:1:1: no state machine here")
