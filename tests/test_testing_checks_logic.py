"""What a local run refuses in a definition before anything runs: what it does
not interpret, and what Step Functions rejects, as the Amazon States Language
says it and as ValidateStateMachineDefinition and CreateStateMachine gave it
(measured)."""

import jsonata
import pytest

from sfnx.testing_checks_logic import (
    InvalidDefinition,
    Reading,
    Unsupported,
    among,
    assign_of,
    assigned_again,
    assigned_before,
    either_language,
    ends_execution,
    every_state,
    expression,
    expressions_in,
    fields_not_run,
    formatting_not_run,
    invalid,
    invalid_whole,
    machines_in,
    misled,
    misshapen,
    not_interpreted,
    not_there,
    object_not_run,
    objects,
    other_language,
    reaching,
    readings,
    rejected,
    resources_missing,
    state_misshapen,
    state_not_run,
    states_fields,
    states_not_run,
    states_of,
    transitions,
    unparsed,
    unread,
    unsupported,
    writer_incomplete,
)

LAMBDA = "arn:aws:states:::lambda:invoke"
PUT = "arn:aws:states:::s3:putObject"
DONE = {"Type": "Succeed"}
PASS = {"Type": "Pass", "End": True}
TASK = {"Type": "Task", "Resource": LAMBDA, "End": True}
# The fields of $states an expression may read: in any field, in what follows
# a result, and in a catcher.
ANY = frozenset({"input", "context"})
RESULT = frozenset({"input", "context", "result"})
CAUGHT = frozenset({"input", "context", "errorOutput"})
ASSIGNED_AGAIN = (
    "b: x is assigned on the way into this branch, and a branch cannot assign it again"
)
IN_JSONPATH = (
    "the state is in JSONPath, as the definition does not set QueryLanguage to"
    " JSONata; set it there or on the state, as sfnx.testing runs JSONata only"
)
FORMAT_ONLY = (
    "WriterConfig without a Resource is run by sfnx.testing only with a"
    " Transformation of COMPACT or FLATTEN and an OutputType of JSON"
)
FLATTEN_TOLERATES = (
    "FLATTEN without a Resource is not run by sfnx.testing in a Map that"
    " tolerates failures"
)
WRITER_NEEDS = "it needs Resource and Arguments, WriterConfig, or all three"


def machine(start: str, **states: dict) -> dict:
    return {"StartAt": start, "States": states}


def pass_to(target: str, **fields: object) -> dict:
    return {"Type": "Pass", "Next": target, **fields}


def choice(default: str, *rules: dict, **fields: object) -> dict:
    return {"Type": "Choice", "Choices": [*rules], "Default": default, **fields}


def catching(**fields: object) -> dict:
    return {"ErrorEquals": ["States.ALL"], **fields}


def mapping(processor: object, **fields: object) -> dict:
    return {"Type": "Map", "ItemProcessor": processor, "End": True, **fields}


# A branch that assigns x, and a Parallel of it.
ASSIGNS = machine("b", b={"Type": "Pass", "Assign": {"x": 2}, "End": True})
FAN = {"Type": "Parallel", "Branches": [ASSIGNS], "End": True}
FAN_ON = {"Type": "Parallel", "Branches": [ASSIGNS]}
X = {"x": 1}


def tree(code: str) -> object:
    """An expression as jsonata-python parses it."""
    return jsonata.Jsonata(code).ast


# Nested deeper than Python goes, as it is in itself.
CYCLE: list[object] = []
CYCLE.append(CYCLE)
# A number of more digits than Python writes.
HUGE = 10**5000


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        ([{"a": 1}, "b", None, {}], [{"a": 1}, {}]),
        ([], []),
        (None, []),
        ({"a": 1}, []),
        ("ab", []),
    ],
)
def test_objects(found, expected):
    assert objects(found) == expected


@pytest.mark.parametrize(
    ("machine", "expected"),
    [
        ({"States": {"a": DONE, "b": PASS}}, {"a": DONE, "b": PASS}),
        ({"States": {"a": DONE, "b": None}}, {"a": DONE}),
        ({"States": [DONE]}, {}),
        ({}, {}),
    ],
)
def test_states_of(machine, expected):
    assert states_of(machine) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (DONE, []),
        (
            {"Type": "Parallel", "Branches": [machine("a"), machine("b"), 1]},
            [machine("a"), machine("b")],
        ),
        (mapping(machine("a")), [machine("a")]),
        (mapping(None), []),
    ],
)
def test_machines_in(state, expected):
    assert machines_in(state) == expected


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"Assign": {"x": 1}}, {"x": 1}),
        ({}, {}),
        ({"Assign": "{% $x %}"}, {}),
    ],
)
def test_assign_of(fields, expected):
    assert assign_of(fields) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        ({"QueryLanguage": "JSONata", **machine("a", a=PASS)}, []),
        # Every field a machine may have.
        (
            {
                "Comment": "c",
                "QueryLanguage": "JSONata",
                "TimeoutSeconds": 60,
                "Version": "1.0",
                **machine("a", a=PASS),
            },
            [],
        ),
        # Without a QueryLanguage a definition is in JSONPath.
        (machine("a", a=PASS), [Unsupported(f"a: {IN_JSONPATH}")]),
        (
            {"QueryLanguage": "JSONPath", **machine("a", a=PASS)},
            [Unsupported(f"a: {IN_JSONPATH}")],
        ),
        (
            {
                "QueryLanguage": "JSONata",
                "Extra": 1,
                **machine("a", a={**PASS, "Result": {}}),
            },
            [
                Unsupported("the definition: Extra is not run by sfnx.testing"),
                Unsupported("a: Result is not run by sfnx.testing"),
            ],
        ),
    ],
)
def test_unsupported(definition, expected):
    assert repr(unsupported(definition)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Succeed"}, True),
        ({"Type": "Succeed", "Comment": "c", "QueryLanguage": "JSONPath"}, True),
        ({"Type": "Fail"}, True),
        ({"Type": "Fail", "Error": "E", "Cause": "why"}, True),
        # JSONata evaluates what JSONPath takes as text.
        ({"Type": "Fail", "Error": "{% $e %}"}, False),
        ({"Type": "Fail", "Error": "E", "Cause": "{% 'a' %}"}, False),
        ({"Type": "Fail", "Cause": "a {% b %}"}, True),
        # A field of one language only.
        ({"Type": "Succeed", "Output": 1}, False),
        ({"Type": "Succeed", "OutputPath": "$.a"}, False),
        ({"Type": "Succeed", "InputPath": "$"}, False),
        ({"Type": "Fail", "CausePath": "$.a"}, False),
        # A Pass gives its input in both, but is not told apart.
        ({"Type": "Pass"}, False),
        ({}, False),
        ({"Type": "Fail", "Error": HUGE}, True),
    ],
)
def test_either_language(state, expected):
    assert either_language(state) is expected


@pytest.mark.parametrize(
    ("name", "state", "language", "expected"),
    [
        ("s", {}, "JSONata", []),
        ("s", {"QueryLanguage": "JSONata"}, "JSONPath", []),
        ("s", {"QueryLanguage": "JSONata"}, "JSONata", []),
        ("s", {}, "JSONPath", [Unsupported(f"s: {IN_JSONPATH}")]),
        # The state's own goes before the definition's.
        (
            "s",
            {"QueryLanguage": "JSONPath"},
            "JSONata",
            [
                Unsupported(
                    "s: QueryLanguage JSONPath is not run by sfnx.testing, which runs"
                    " JSONata only"
                )
            ],
        ),
        (
            "s",
            {"QueryLanguage": None},
            "JSONata",
            [
                Unsupported(
                    "s: QueryLanguage None is not run by sfnx.testing, which runs"
                    " JSONata only"
                )
            ],
        ),
        (
            "s",
            {},
            [HUGE],
            [
                Unsupported(
                    "s: the state is in a list, as the definition does not set"
                    " QueryLanguage to JSONata; set it there or on the state, as"
                    " sfnx.testing runs JSONata only"
                )
            ],
        ),
        (
            "s",
            {"QueryLanguage": HUGE},
            "JSONata",
            [
                Unsupported(
                    "s: QueryLanguage a int is not run by sfnx.testing, which runs"
                    " JSONata only"
                )
            ],
        ),
    ],
)
def test_other_language(name, state, language, expected):
    assert repr(other_language(name, state, language)) == repr(expected)


@pytest.mark.parametrize(
    ("machine", "language", "expected"),
    [
        (machine("a", a=PASS, b=TASK), "JSONata", []),
        (
            machine("a", a={**PASS, "Result": 1}, b=PASS, c={**TASK, "Parameters": {}}),
            "JSONata",
            [
                Unsupported("a: Result is not run by sfnx.testing"),
                Unsupported("c: Parameters is not run by sfnx.testing"),
            ],
        ),
        (
            machine("a", a=PASS, b=DONE),
            "JSONPath",
            [Unsupported(f"a: {IN_JSONPATH}")],
        ),
        # A state without a Type is no question of what is run.
        (machine("a", a={"Result": 1}), "JSONata", []),
        ({}, "JSONata", []),
    ],
)
def test_states_not_run(machine, language, expected):
    assert repr(states_not_run(machine, language)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "language", "expected"),
    [
        # Every field of each type in JSONata, but those of the parts below.
        (
            {
                "Type": "Task",
                "Comment": "c",
                "QueryLanguage": "JSONata",
                "Resource": LAMBDA,
                "Arguments": {},
                "Credentials": {},
                "TimeoutSeconds": 1,
                "HeartbeatSeconds": 1,
                "Assign": {},
                "Output": 1,
                "Retry": [
                    {
                        "ErrorEquals": ["A"],
                        "MaxAttempts": 1,
                        "IntervalSeconds": 1,
                        "BackoffRate": 2,
                        "MaxDelaySeconds": 3,
                        "JitterStrategy": "FULL",
                        "Comment": "c",
                    }
                ],
                "Catch": [
                    {
                        "ErrorEquals": ["A"],
                        "Next": "a",
                        "Assign": {},
                        "Output": 1,
                        "Comment": "c",
                    }
                ],
                "Next": "a",
                "End": True,
            },
            "JSONPath",
            [],
        ),
        (
            {
                "Type": "Parallel",
                "Arguments": {},
                "Branches": [{**machine("a", a=PASS), "Comment": "c"}],
                "Retry": [],
                "Catch": [],
                "Assign": {},
                "Output": 1,
                "Next": "a",
                "End": True,
            },
            "JSONata",
            [],
        ),
        (
            {
                "Type": "Map",
                "Items": [],
                "ItemSelector": {},
                "ItemBatcher": {
                    "MaxItemsPerBatch": 1,
                    "MaxInputBytesPerBatch": 1,
                    "BatchInput": {},
                },
                "ItemProcessor": {
                    **machine("a", a=PASS),
                    "ProcessorConfig": {},
                    "Comment": "c",
                },
                "ResultWriter": {"Resource": PUT, "Arguments": {}, "WriterConfig": {}},
                "MaxConcurrency": 1,
                "ToleratedFailureCount": 1,
                "ToleratedFailurePercentage": 1,
                "Label": "L",
                "Retry": [],
                "Catch": [],
                "Assign": {},
                "Output": 1,
                "Next": "a",
                "End": True,
            },
            "JSONata",
            [],
        ),
        (
            {
                "Type": "Map",
                "ItemReader": {"Resource": "r", "Arguments": {}, "ReaderConfig": {}},
            },
            "JSONata",
            [],
        ),
        (
            {"Type": "Pass", "Assign": {}, "Output": 1, "Next": "a", "End": True},
            "JSONata",
            [],
        ),
        (
            {
                "Type": "Wait",
                "Seconds": 1,
                "Timestamp": "t",
                "Assign": {},
                "Output": 1,
                "Next": "a",
                "End": True,
            },
            "JSONata",
            [],
        ),
        (
            {
                "Type": "Choice",
                "Choices": [
                    {
                        "Condition": True,
                        "Next": "a",
                        "Assign": {},
                        "Output": 1,
                        "Comment": "c",
                    }
                ],
                "Default": "a",
                "Assign": {},
                "Output": 1,
            },
            "JSONata",
            [],
        ),
        ({"Type": "Succeed", "Output": 1}, "JSONata", []),
        ({"Type": "Fail", "Error": "E", "Cause": "why"}, "JSONata", []),
        # These do the same in JSONPath.
        ({"Type": "Succeed"}, "JSONPath", []),
        ({"Type": "Fail", "Error": "E"}, "JSONPath", []),
    ],
)
def test_state_not_run_of_what_is_run(state, language, expected):
    assert state_not_run("s", state, language) == expected


@pytest.mark.parametrize(
    ("state", "language", "expected"),
    [
        (
            {"Type": "Activity", "Extra": 1},
            "JSONata",
            [Unsupported("s: the state type Activity is not run by sfnx.testing")],
        ),
        (
            {"Type": ["Pass"]},
            "JSONata",
            [Unsupported("s: the state type ['Pass'] is not run by sfnx.testing")],
        ),
        (PASS, "JSONPath", [Unsupported(f"s: {IN_JSONPATH}")]),
        (
            {"Type": "Succeed", "OutputPath": "$.a"},
            "JSONPath",
            [
                Unsupported(f"s: {IN_JSONPATH}"),
                Unsupported("s: OutputPath is not run by sfnx.testing"),
            ],
        ),
        # A field of another type.
        (
            {**PASS, "Seconds": 1, "Retry": []},
            "JSONata",
            [
                Unsupported("s: Seconds is not run by sfnx.testing"),
                Unsupported("s: Retry is not run by sfnx.testing"),
            ],
        ),
        (
            {**TASK, "Retry": [{"ErrorEquals": ["A"], "Seconds": 1}]},
            "JSONata",
            [Unsupported("s.Retry: Seconds is not run by sfnx.testing")],
        ),
        (
            {**TASK, "Catch": [catching(Next="a"), catching(ResultPath="$")]},
            "JSONata",
            [Unsupported("s.Catch: ResultPath is not run by sfnx.testing")],
        ),
        (
            choice("a", {"Variable": "$.a", "BooleanEquals": True, "Next": "s"}),
            "JSONata",
            [
                Unsupported("s.Choices: Variable is not run by sfnx.testing"),
                Unsupported("s.Choices: BooleanEquals is not run by sfnx.testing"),
            ],
        ),
        (
            mapping(machine("a"), ItemReader={"Parameters": {}}, ItemBatcher={"X": 1}),
            "JSONata",
            [
                Unsupported("s.ItemReader: Parameters is not run by sfnx.testing"),
                Unsupported("s.ItemBatcher: X is not run by sfnx.testing"),
            ],
        ),
        (
            mapping(machine("a"), ItemReader={}, Items=[]),
            "JSONata",
            [Unsupported("s: Items is not run with an ItemReader")],
        ),
        # A state in a branch reads the definition's language, not the
        # Parallel's.
        (
            {
                **FAN,
                "QueryLanguage": "JSONata",
                "Branches": [{**machine("a", a=PASS), "QueryLanguage": "JSONata"}],
            },
            "JSONPath",
            [
                Unsupported("s.Branches: QueryLanguage is not run by sfnx.testing"),
                Unsupported(f"a: {IN_JSONPATH}"),
            ],
        ),
        (
            mapping({**machine("a", a={**PASS, "ResultPath": "$"}), "Extra": 1}),
            "JSONata",
            [
                Unsupported("s.ItemProcessor: Extra is not run by sfnx.testing"),
                Unsupported("a: ResultPath is not run by sfnx.testing"),
            ],
        ),
        (
            {"Type": HUGE},
            "JSONata",
            [Unsupported("s: the state type a int is not run by sfnx.testing")],
        ),
    ],
)
def test_state_not_run(state, language, expected):
    assert repr(state_not_run("s", state, language)) == repr(expected)


@pytest.mark.parametrize(
    ("name", "key", "found", "allowed", "expected"),
    [
        ("m", "ItemReader", {"Resource": "r"}, frozenset({"Resource"}), []),
        (
            "m",
            "ItemReader",
            {"Resource": "r", "Bucket": "b"},
            frozenset({"Resource"}),
            [Unsupported("m.ItemReader: Bucket is not run by sfnx.testing")],
        ),
        # An expression may give any of the fields.
        (
            "m",
            "ItemBatcher",
            "{% $states.input %}",
            frozenset(),
            [
                Unsupported(
                    "m: ItemBatcher is run by sfnx.testing only written as an object"
                )
            ],
        ),
        (
            "m",
            "ResultWriter",
            None,
            frozenset(),
            [
                Unsupported(
                    "m: ResultWriter is run by sfnx.testing only written as an object"
                )
            ],
        ),
    ],
)
def test_object_not_run(name, key, found, allowed, expected):
    assert repr(object_not_run(name, key, found, allowed)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({}, []),
        ({"Items": [1]}, []),
        ({"ItemReader": {}}, []),
        (
            {"Items": [1], "ItemReader": {}},
            [Unsupported("m: Items is not run with an ItemReader")],
        ),
        (
            {
                "ResultWriter": {
                    "WriterConfig": {"Transformation": "COMPACT", "OutputType": "JSON"}
                },
                "ToleratedFailureCount": 1,
            },
            [],
        ),
        (
            {
                "ResultWriter": {
                    "WriterConfig": {"Transformation": "FLATTEN", "OutputType": "JSON"}
                }
            },
            [],
        ),
        # What FLATTEN makes of a failed execution is not documented.
        (
            {
                "ResultWriter": {
                    "WriterConfig": {"Transformation": "FLATTEN", "OutputType": "JSON"}
                },
                "ToleratedFailureCount": 1,
            },
            [Unsupported(f"m.ResultWriter: {FLATTEN_TOLERATES}")],
        ),
        (
            {
                "ResultWriter": {
                    "WriterConfig": {"Transformation": "FLATTEN", "OutputType": "JSON"}
                },
                "ToleratedFailurePercentage": 0,
            },
            [Unsupported(f"m.ResultWriter: {FLATTEN_TOLERATES}")],
        ),
        # Nor is what JSON Lines or the metadata of executions become.
        (
            {
                "ResultWriter": {
                    "WriterConfig": {"Transformation": "COMPACT", "OutputType": "JSONL"}
                }
            },
            [Unsupported(f"m.ResultWriter: {FORMAT_ONLY}")],
        ),
        (
            {
                "ResultWriter": {
                    "WriterConfig": {"Transformation": "NONE", "OutputType": "JSON"}
                }
            },
            [Unsupported(f"m.ResultWriter: {FORMAT_ONLY}")],
        ),
        (
            {"ResultWriter": {"WriterConfig": {"Transformation": "COMPACT"}}},
            [Unsupported(f"m.ResultWriter: {FORMAT_ONLY}")],
        ),
        (
            {"ResultWriter": {"WriterConfig": "{% $x %}"}},
            [Unsupported(f"m.ResultWriter: {FORMAT_ONLY}")],
        ),
        # Where the results are written, the result says where, however they
        # are formatted.
        (
            {
                "ResultWriter": {
                    "Resource": PUT,
                    "Arguments": {},
                    "WriterConfig": {"Transformation": "NONE", "OutputType": "JSONL"},
                }
            },
            [],
        ),
        ({"ResultWriter": "{% $x %}"}, []),
    ],
)
def test_not_interpreted(state, expected):
    assert repr(not_interpreted("m", state)) == repr(expected)


@pytest.mark.parametrize(
    ("where", "found", "allowed", "expected"),
    [
        ("s", {}, frozenset(), []),
        ("s", {"Type": 1, "Next": 2}, frozenset({"Type", "Next", "End"}), []),
        (
            "s.Catch",
            {"InputPath": None, "Next": 1, "é": 2},
            frozenset({"Next"}),
            [
                Unsupported("s.Catch: InputPath is not run by sfnx.testing"),
                Unsupported("s.Catch: é is not run by sfnx.testing"),
            ],
        ),
    ],
)
def test_fields_not_run(where, found, allowed, expected):
    assert repr(fields_not_run(where, found, allowed)) == repr(expected)


@pytest.mark.parametrize(
    ("where", "machine", "expected"),
    [
        ("the definition", machine("a", a=DONE), []),
        ("s.Branches", None, [InvalidDefinition("s.Branches: it is not an object")]),
        (
            "the definition",
            {},
            [
                InvalidDefinition("the definition: there is no StartAt"),
                InvalidDefinition("the definition: States is not an object"),
            ],
        ),
        (
            "the definition",
            {"StartAt": "a", "States": [DONE]},
            [InvalidDefinition("the definition: States is not an object")],
        ),
        (
            "the definition",
            {"States": {"a": {}, "b": 1}},
            [
                InvalidDefinition("the definition: there is no StartAt"),
                InvalidDefinition("a: there is no Type"),
                InvalidDefinition("b: the state is not an object"),
            ],
        ),
    ],
)
def test_misshapen(where, machine, expected):
    assert repr(misshapen(where, machine)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (PASS, []),
        (FAN, []),
        (mapping(machine("a", a=DONE)), []),
        ({**TASK, "Retry": [], "Catch": [catching(Next="a")]}, []),
        ("Pass", [InvalidDefinition("s: the state is not an object")]),
        ({"End": True}, [InvalidDefinition("s: there is no Type")]),
        (
            {**TASK, "Retry": {}, "Catch": [catching(Next="a"), 1]},
            [
                InvalidDefinition("s: Retry is not a list of objects"),
                InvalidDefinition("s: Catch is not a list of objects"),
            ],
        ),
        (
            {"Type": "Choice", "Choices": None},
            [InvalidDefinition("s: Choices is not a list of objects")],
        ),
        ({"Type": "Parallel"}, [InvalidDefinition("s: there are no Branches")]),
        (
            {"Type": "Parallel", "Branches": []},
            [InvalidDefinition("s: there are no Branches")],
        ),
        (
            {"Type": "Parallel", "Branches": ["a"]},
            [InvalidDefinition("s: Branches is not a list of objects")],
        ),
        ({"Type": "Map"}, [InvalidDefinition("s: there is no ItemProcessor")]),
        (
            {**PASS, "Assign": "{% $x %}"},
            [InvalidDefinition("s: Assign is not an object")],
        ),
        (
            choice("a", {"Condition": True, "Next": "a"}, {"Condition": True}),
            [InvalidDefinition("s.Choices: there is no Next")],
        ),
        (
            {**TASK, "Catch": [catching()]},
            [InvalidDefinition("s.Catch: there is no Next")],
        ),
        # The machines in it are looked at in the same way.
        (
            {"Type": "Parallel", "Branches": [{"States": {"a": {}}}, machine("b")]},
            [
                InvalidDefinition("s.Branches: there is no StartAt"),
                InvalidDefinition("a: there is no Type"),
            ],
        ),
        (mapping(None), [InvalidDefinition("s.ItemProcessor: it is not an object")]),
    ],
)
def test_state_misshapen(state, expected):
    assert repr(state_misshapen("s", state)) == repr(expected)


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (machine("a", a=DONE), []),
        # What is wrong in one machine comes before what the whole shows.
        (
            machine("a", a=pass_to("a"), b=pass_to("a")),
            [
                InvalidDefinition("b: no state goes to it"),
                InvalidDefinition("States: no state ends the execution"),
            ],
        ),
    ],
)
def test_rejected(definition, expected):
    assert repr(rejected(definition)) == repr(expected)


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (
            machine("a", a={**DONE, "Output": "{% $x %}"}),
            [Reading("a.Output", " $x ", ANY)],
        ),
    ],
)
def test_rejected_gives_the_expressions_to_parse(definition, expected):
    assert rejected(definition) == expected


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (machine("a", a=PASS), []),
        (machine("a", a={"Type": "Fail"}), []),
        (machine("a", a=pass_to("b"), b=DONE), []),
        (
            machine("a", a=pass_to("a")),
            [InvalidDefinition("States: no state ends the execution")],
        ),
        # An End anywhere is enough.
        (machine("p", p={**FAN_ON, "Next": "p"}), []),
        (machine("m", m=mapping(machine("a", a=pass_to("a")))), []),
        # Every state has a name of its own, in branches and Maps too.
        (
            machine("p", p={**FAN_ON, "Next": "b"}, b=DONE),
            [InvalidDefinition("b: another state has this name")],
        ),
        (
            machine("p", p={**FAN, "Branches": [ASSIGNS, ASSIGNS]}),
            [InvalidDefinition("b: another state has this name")],
        ),
        (
            machine("a", a=mapping(machine("a", a=DONE))),
            [InvalidDefinition("a: another state has this name")],
        ),
        # And every Map a Label of its own, which may be the name of a state.
        (machine("L", L=mapping(machine("a", a=DONE), Label="L")), []),
        (
            machine(
                "m",
                m=mapping(machine("a", a=DONE), Label="L"),
                n=mapping(machine("b", b=DONE), Label="L"),
            ),
            [InvalidDefinition("n: another Map has the Label L")],
        ),
        (
            machine(
                "m",
                m=mapping(machine("n", n=mapping({}, Label="L")), Label="L"),
                n=mapping({}, Label="M"),
            ),
            [
                InvalidDefinition("n: another Map has the Label L"),
                InvalidDefinition("n: another state has this name"),
            ],
        ),
        (
            machine(
                "m",
                m=mapping(machine("a", a=DONE), Label=HUGE),
                n=mapping(machine("b", b=DONE), Label=HUGE),
            ),
            [InvalidDefinition("n: another Map has the Label a int")],
        ),
    ],
)
def test_invalid_whole(definition, expected):
    assert repr(invalid_whole(definition)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (PASS, True),
        ({"Type": "Succeed"}, True),
        ({"Type": "Fail"}, True),
        (pass_to("a"), False),
        ({"Type": "Pass", "End": False}, False),
        ({"Type": "Pass", "End": "true"}, False),
    ],
)
def test_ends_execution(state, expected):
    assert ends_execution(state) is expected


@pytest.mark.parametrize(
    ("machine", "expected"),
    [
        ({}, []),
        (machine("a", a=PASS, b=DONE), [("a", PASS), ("b", DONE)]),
        # What is in a state comes after it, before the next one.
        (
            machine(
                "p",
                p={"Branches": [machine("a", a=DONE), machine("b", b=PASS)]},
                q={"ItemProcessor": machine("c", c=DONE)},
            ),
            [
                ("p", {"Branches": [machine("a", a=DONE), machine("b", b=PASS)]}),
                ("a", DONE),
                ("b", PASS),
                ("q", {"ItemProcessor": machine("c", c=DONE)}),
                ("c", DONE),
            ],
        ),
        (
            machine("p", p={"ItemProcessor": machine("q", q={"Branches": [ASSIGNS]})}),
            [
                ("p", {"ItemProcessor": machine("q", q={"Branches": [ASSIGNS]})}),
                ("q", {"Branches": [ASSIGNS]}),
                ("b", {"Type": "Pass", "Assign": {"x": 2}, "End": True}),
            ],
        ),
    ],
)
def test_every_state(machine, expected):
    assert every_state(machine) == expected


@pytest.mark.parametrize(
    ("machine", "outer", "expected"),
    [
        (machine("a", a=pass_to("b"), b=DONE), frozenset(), []),
        (
            machine("zz", a=PASS),
            frozenset(),
            [
                InvalidDefinition("StartAt: there is no state zz"),
                InvalidDefinition("a: no state goes to it"),
            ],
        ),
        (
            machine("m", m=mapping({}, ItemReader={}, ResultWriter={})),
            frozenset(),
            [
                InvalidDefinition("m.ItemReader: there is no Resource"),
                InvalidDefinition(f"m.ResultWriter: {WRITER_NEEDS}"),
                InvalidDefinition("StartAt: there is no state None"),
            ],
        ),
        # A branch or a Map goes to its own states only.
        (
            machine("a", a=pass_to("m"), m=mapping(machine("b", b=pass_to("a")))),
            frozenset(),
            [InvalidDefinition("b: there is no state a to go to")],
        ),
        # x is assigned on some way into the Parallel around b.
        (
            machine("a", a=pass_to("p", Assign=X), p=FAN),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (
            machine("a", a=pass_to("p", Assign=X), p=mapping(ASSIGNS)),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (
            machine("c", c=choice("p", {"Next": "p", "Assign": X}), p=FAN),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (
            machine(
                "t",
                t={**TASK, "Next": "p", "Catch": [catching(Next="p", Assign=X)]},
                p=FAN,
            ),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        # In a loop, by a state after it or by the Parallel itself.
        (
            machine(
                "p",
                p={**FAN_ON, "Next": "a"},
                a=pass_to("c", Assign=X),
                c=choice("s", {"Next": "p"}),
                s=DONE,
            ),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (
            machine(
                "p",
                p={**FAN_ON, "Assign": X, "Next": "c"},
                c=choice("s", {"Next": "p"}),
                s=DONE,
            ),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        # Outside a branch around the branch, and in that branch.
        (
            machine(
                "a",
                a=pass_to("p", Assign=X),
                p={**FAN, "Branches": [machine("q", q=FAN)]},
            ),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (
            machine(
                "p",
                p={
                    **FAN,
                    "Branches": [machine("a", a=pass_to("q", Assign=X), q=FAN)],
                },
            ),
            frozenset(),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (ASSIGNS, frozenset({"x", "y"}), [InvalidDefinition(ASSIGNED_AGAIN)]),
        (ASSIGNS, frozenset({"y"}), []),
        # What is assigned after the Parallel, or by it on the way out, or on
        # a way that does not lead to it, is not assigned before.
        (
            machine("p", p={**FAN_ON, "Next": "a"}, a={**PASS, "Assign": X}),
            frozenset(),
            [],
        ),
        (machine("p", p={**FAN, "Assign": X}), frozenset(), []),
        (
            machine("p", p={**FAN, "Catch": [catching(Assign=X, Next="s")]}, s=DONE),
            frozenset(),
            [],
        ),
        (
            machine(
                "t",
                t={**TASK, "Assign": X, "Next": "s", "Catch": [catching(Next="p")]},
                s=DONE,
                p=FAN,
            ),
            frozenset(),
            [],
        ),
        (
            machine("c", c=choice("p", {"Next": "s", "Assign": X}), s=DONE, p=FAN),
            frozenset(),
            [],
        ),
        (
            machine("c", c=choice("s", {"Next": "p"}, Assign=X), s=DONE, p=FAN),
            frozenset(),
            [],
        ),
        # Two branches may each assign it.
        (
            machine(
                "p",
                p={
                    **FAN,
                    "Branches": [
                        ASSIGNS,
                        machine("c", c={**PASS, "Assign": X}),
                    ],
                },
            ),
            frozenset(),
            [],
        ),
    ],
)
def test_invalid(machine, outer, expected):
    assert repr(invalid(machine, outer)) == repr(expected)


@pytest.mark.parametrize(
    ("machine", "outer", "expected"),
    [
        (
            machine(
                "m",
                m=mapping(
                    machine("a", a={**PASS, "Output": "{% $y %}"}),
                    Output=["{% $z %}"],
                ),
            ),
            frozenset(),
            [Reading("m.Output", " $z ", RESULT), Reading("a.Output", " $y ", ANY)],
        ),
    ],
)
def test_invalid_gives_the_expressions_to_parse(machine, outer, expected):
    assert invalid(machine, outer) == expected


@pytest.mark.parametrize(
    ("start", "states", "expected"),
    [
        ("a", {"a": pass_to("b"), "b": DONE}, []),
        (None, {}, [InvalidDefinition("StartAt: there is no state None")]),
        (
            ["a"],
            {"a": DONE},
            [
                InvalidDefinition("StartAt: there is no state ['a']"),
                InvalidDefinition("a: no state goes to it"),
            ],
        ),
        (
            "a",
            {"a": pass_to("zz")},
            [InvalidDefinition("a: there is no state zz to go to")],
        ),
        (
            "a",
            {"a": choice("zz", {"Next": "a"}, {"Next": "yy"})},
            [
                InvalidDefinition("a: there is no state zz to go to"),
                InvalidDefinition("a: there is no state yy to go to"),
            ],
        ),
        (
            "t",
            {"t": {**TASK, "Catch": [catching(Next="zz")]}},
            [InvalidDefinition("t: there is no state zz to go to")],
        ),
        (
            "a",
            {"a": {"Next": None}},
            [InvalidDefinition("a: there is no state None to go to")],
        ),
        # A state only a rule, a Default or a catcher goes to is gone to.
        ("a", {"a": choice("c", {"Next": "b"}), "b": DONE, "c": DONE}, []),
        ("t", {"t": {**TASK, "Catch": [catching(Next="a")]}, "a": DONE}, []),
        # A state no state goes to, however far what it goes to leads.
        ("a", {"a": PASS, "b": DONE}, [InvalidDefinition("b: no state goes to it")]),
        (
            "a",
            {"a": PASS, "b": pass_to("a")},
            [InvalidDefinition("b: no state goes to it")],
        ),
        (
            "a",
            {"a": PASS, "b": pass_to("c"), "c": DONE},
            [InvalidDefinition("b: no state goes to it")],
        ),
        # States that only each other or themselves go to are not reported.
        ("a", {"a": PASS, "b": pass_to("c"), "c": pass_to("b")}, []),
        ("a", {"a": PASS, "z": pass_to("z")}, []),
        (
            [HUGE],
            {"a": {"Next": HUGE}},
            [
                InvalidDefinition("StartAt: there is no state a list"),
                InvalidDefinition("a: there is no state a int to go to"),
                InvalidDefinition("a: no state goes to it"),
            ],
        ),
    ],
)
def test_misled(start, states, expected):
    assert repr(misled(start, states)) == repr(expected)


@pytest.mark.parametrize(
    ("target", "names", "expected"),
    [
        ("a", {"a": 1}, True),
        ("A", {"a": 1}, False),
        (None, {"a": 1}, False),
        (["a"], {"a": 1}, False),
    ],
)
def test_among(target, names, expected):
    assert among(target, names) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (PASS, []),
        # A state that makes a result has it in its Assign and its Output.
        (
            {
                **TASK,
                "Arguments": {"a": "{% 1 %}"},
                "TimeoutSeconds": "{% 2 %}",
                "Assign": {"x": "{% 3 %}"},
                "Output": "{% 4 %}",
            },
            [
                Reading("s.Arguments", " 1 ", ANY),
                Reading("s.TimeoutSeconds", " 2 ", ANY),
                Reading("s.Assign", " 3 ", RESULT),
                Reading("s.Output", " 4 ", RESULT),
            ],
        ),
        (
            {"Type": "Parallel", "Output": "{% 1 %}"},
            [Reading("s.Output", " 1 ", RESULT)],
        ),
        (
            {"Type": "Map", "Items": "{% 1 %}", "Assign": {"x": "{% 2 %}"}},
            [Reading("s.Items", " 1 ", ANY), Reading("s.Assign", " 2 ", RESULT)],
        ),
        (
            {"Type": "Pass", "Assign": {"Comment": "{% 1 %}"}, "Output": "{% 2 %}"},
            [Reading("s.Assign", " 1 ", ANY), Reading("s.Output", " 2 ", ANY)],
        ),
        (
            {"Type": "Wait", "Seconds": "{% 1 %}", "Output": "{% 2 %}"},
            [Reading("s.Seconds", " 1 ", ANY), Reading("s.Output", " 2 ", ANY)],
        ),
        ({"Type": "Fail", "Cause": "{% 1 %}"}, [Reading("s.Cause", " 1 ", ANY)]),
        (
            {
                "Type": "Choice",
                "Choices": [
                    {"Condition": "{% 1 %}", "Output": "{% 2 %}", "Comment": "{% 3 %}"}
                ],
                "Output": "{% 4 %}",
            },
            [
                Reading("s.Output", " 4 ", ANY),
                Reading("s.Choices", " 1 ", ANY),
                Reading("s.Choices", " 2 ", ANY),
            ],
        ),
        # A catcher has the error, and no result.
        (
            {
                **TASK,
                "Catch": [
                    {
                        "Assign": {"e": "{% 1 %}"},
                        "Output": ["{% 2 %}"],
                        "Comment": "{% 3 %}",
                    }
                ],
            },
            [Reading("s.Catch", " 1 ", CAUGHT), Reading("s.Catch", " 2 ", CAUGHT)],
        ),
        # What is in a Comment is text, and what is in a branch or a Map is
        # read with its own states.
        ({**PASS, "Comment": "{% (1 %}"}, []),
        (
            {"Type": "Parallel", "Branches": [machine("a", a={"Output": "{% 1 %}"})]},
            [],
        ),
        (mapping(machine("a", a={"Output": "{% 1 %}"})), []),
    ],
)
def test_readings(state, expected):
    assert readings("s", state) == expected


@pytest.mark.parametrize(
    ("name", "state", "outer", "expected"),
    [
        ("b", {"Assign": {"x": 1}}, frozenset(), []),
        ("b", {"Assign": {"x": 1}}, frozenset({"y"}), []),
        ("b", {}, frozenset({"x"}), []),
        (
            "b",
            {"Assign": {"x": 1, "y": 2}},
            frozenset({"x"}),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (
            "b",
            {"Choices": [{"Assign": {"y": 1}}, {"Assign": {"x": 1}}]},
            frozenset({"x"}),
            [InvalidDefinition(ASSIGNED_AGAIN)],
        ),
        (
            "b",
            {"Assign": {"x": 1}, "Catch": [{"Assign": {"x": 1}}]},
            frozenset({"x"}),
            [InvalidDefinition(ASSIGNED_AGAIN), InvalidDefinition(ASSIGNED_AGAIN)],
        ),
    ],
)
def test_assigned_again(name, state, outer, expected):
    assert repr(assigned_again(name, state, outer)) == repr(expected)


@pytest.mark.parametrize(
    ("states", "name", "expected"),
    [
        ({"a": pass_to("b", Assign={"x": 1, "y": 2}), "b": DONE}, "b", {"x", "y"}),
        # A state's own is assigned after it, unless it leads back to it.
        ({"a": {**PASS, "Assign": {"x": 1}}}, "a", set()),
        ({"a": pass_to("a", Assign={"x": 1})}, "a", {"x"}),
        (
            {
                "a": pass_to("b", Assign={"x": 1}),
                "b": pass_to("c", Assign={"y": 1}),
                "c": pass_to("d", Assign={"z": 1}),
                "d": DONE,
            },
            "c",
            {"x", "y"},
        ),
        # Only the way that leads there counts.
        (
            {
                "c": choice("b", {"Next": "a", "Assign": {"x": 1}}, Assign={"y": 1}),
                "a": DONE,
                "b": DONE,
            },
            "a",
            {"x"},
        ),
        (
            {
                "c": choice("b", {"Next": "a", "Assign": {"x": 1}}, Assign={"y": 1}),
                "a": DONE,
                "b": DONE,
            },
            "b",
            {"y"},
        ),
        ({"a": DONE}, "a", set()),
    ],
)
def test_assigned_before(states, name, expected):
    assert assigned_before(states, name) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({}, []),
        ({"ItemReader": {"Resource": "arn:aws:states:::s3:getObject"}}, []),
        (
            {"ItemReader": {"Arguments": {}, "ReaderConfig": {"InputType": "JSON"}}},
            [InvalidDefinition("m.ItemReader: there is no Resource")],
        ),
        ({"ItemReader": "{% $x %}"}, []),
        # The sets of fields the documentation lets a ResultWriter have.
        (
            {
                "ResultWriter": {
                    "Resource": PUT,
                    "Arguments": {"Bucket": "b", "Prefix": "p"},
                }
            },
            [],
        ),
        ({"ResultWriter": {"WriterConfig": {}}}, []),
        (
            {
                "ResultWriter": {
                    "Resource": PUT,
                    "Arguments": {"Bucket": "b", "Prefix": "p"},
                    "WriterConfig": {},
                }
            },
            [],
        ),
        (
            {"ResultWriter": {}},
            [InvalidDefinition(f"m.ResultWriter: {WRITER_NEEDS}")],
        ),
        (
            {"ResultWriter": {"Resource": PUT, "WriterConfig": {}}},
            [InvalidDefinition(f"m.ResultWriter: {WRITER_NEEDS}")],
        ),
        (
            {"ResultWriter": {"Arguments": {"Bucket": "b", "Prefix": "p"}}},
            [InvalidDefinition(f"m.ResultWriter: {WRITER_NEEDS}")],
        ),
        (
            {"ResultWriter": {"Resource": PUT, "Arguments": {"Bucket": "b"}}},
            [InvalidDefinition("m.ResultWriter: there is no Prefix in Arguments")],
        ),
        (
            {"ResultWriter": {"Resource": PUT, "Arguments": {}}},
            [
                InvalidDefinition("m.ResultWriter: there is no Bucket in Arguments"),
                InvalidDefinition("m.ResultWriter: there is no Prefix in Arguments"),
            ],
        ),
        # What an expression gives is not known before the run.
        ({"ResultWriter": {"Resource": PUT, "Arguments": "{% $x %}"}}, []),
        ({"ResultWriter": "{% $x %}"}, []),
    ],
)
def test_resources_missing(state, expected):
    assert repr(resources_missing("m", state)) == repr(expected)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (PASS, []),
        (pass_to("a"), [("a", {})]),
        (pass_to("a", Assign={"x": 1}), [("a", {"x": 1})]),
        # A rule that matches assigns its own, and the Default the state's.
        (
            choice(
                "b", {"Next": "c", "Assign": {"y": 2}}, {"Next": "d"}, Assign={"x": 1}
            ),
            [("b", {"x": 1}), ("c", {"y": 2}), ("d", {})],
        ),
        (
            {
                "Next": "a",
                "Assign": {"x": 1},
                "Catch": [{"Next": "e", "Assign": {"z": 3}}, {"Assign": {"w": 4}}],
            },
            [("a", {"x": 1}), ("e", {"z": 3})],
        ),
        ({"Next": None}, [(None, {})]),
    ],
)
def test_transitions(state, expected):
    assert transitions(state) == expected


@pytest.mark.parametrize(
    ("states", "name", "expected"),
    [
        ({"a": DONE}, "a", {"a"}),
        ({"a": pass_to("b"), "b": DONE}, "a", {"a"}),
        (
            {"a": pass_to("b"), "b": pass_to("c"), "c": pass_to("d"), "d": DONE},
            "c",
            {"a", "b", "c"},
        ),
        # A cycle, and a state beside it.
        (
            {"a": pass_to("b"), "b": pass_to("a"), "c": pass_to("d"), "d": DONE},
            "b",
            {"a", "b"},
        ),
        ({"c": choice("a", {"Next": "b"}), "a": DONE, "b": DONE}, "b", {"b", "c"}),
        ({"t": {**TASK, "Catch": [{"Next": "a"}]}, "a": DONE}, "a", {"a", "t"}),
        ({}, "a", {"a"}),
    ],
)
def test_reaching(states, name, expected):
    assert reaching(states, name) == expected


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{% $x %}", " $x "),
        ("{%$x%}", "$x"),
        ("{%%}", ""),
        ("{%\n1\n%}", "\n1\n"),
        ("{% '{% a %}' %}", " '{% a %}' "),
        # The signs are the first and the last of the text.
        (" {% $x %}", None),
        ("{% $x %} ", None),
        ("{% $x", None),
        ("$x %}", None),
        ("", None),
        (1, None),
        (None, None),
        (["{% $x %}"], None),
    ],
)
def test_expression(template, expected):
    assert expression(template) == expected


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{% $x %}", [Reading("s.Output", " $x ", ANY)]),
        ("$x", []),
        (1, []),
        (
            {"a": ["{% 1 %}", {"b": "{% 2 %}"}, "c"], "{% 3 %}": "{% 4 %}"},
            [
                Reading("s.Output", " 1 ", ANY),
                Reading("s.Output", " 2 ", ANY),
                Reading("s.Output", " 4 ", ANY),
            ],
        ),
        ([], []),
        (
            CYCLE,
            [Unsupported("s.Output: it is nested too deep for sfnx.testing")],
        ),
    ],
)
def test_expressions_in(template, expected):
    assert repr(expressions_in("s.Output", template, ANY)) == repr(expected)


@pytest.mark.parametrize(
    ("reading", "problem", "expected"),
    [
        (
            Reading("a.Output", " /x/ ", ANY),
            ValueError("no \\p{L}"),
            Unsupported("a.Output: no \\p{L}"),
        ),
    ],
)
def test_unread(reading, problem, expected):
    assert repr(unread(reading, problem)) == repr(expected)


@pytest.mark.parametrize(
    ("reading", "problem", "expected"),
    [
        (
            Reading("a.Output", " (1 ", ANY),
            ValueError("no )"),
            InvalidDefinition("a.Output: (1 does not parse: no )"),
        ),
    ],
)
def test_unparsed(reading, problem, expected):
    assert repr(unparsed(reading, problem)) == repr(expected)


@pytest.mark.parametrize(
    ("reading", "parsed", "expected"),
    [
        (Reading("a.Output", "", ANY), tree("$states.input.x"), None),
        (Reading("a.Output", "", RESULT), tree("$states.result"), None),
        (
            Reading("a.Output", "", ANY),
            tree("$states.result"),
            InvalidDefinition("a.Output: $states has no result here"),
        ),
        (
            Reading("a.Catch", "", CAUGHT),
            tree("$states.result"),
            InvalidDefinition("a.Catch: $states has no result here"),
        ),
        # The first in the order of the alphabet, of those that are not there.
        (
            Reading("a.Output", "", ANY),
            tree("[$states.zoo, $states.input, $states.foo]"),
            InvalidDefinition("a.Output: $states has no foo here"),
        ),
    ],
)
def test_not_there(reading, parsed, expected):
    assert repr(not_there(reading, parsed)) == repr(expected)


@pytest.mark.parametrize(
    ("parsed", "expected"),
    [
        (tree("$states.result"), {"result"}),
        (tree("$states.result.x[0]"), {"result"}),
        (tree("$states.result[0]"), {"result"}),
        (tree("$states.`result`"), {"result"}),
        (tree("$states.input & $states.context.State.Name"), {"input", "context"}),
        # Wherever it is read.
        (tree("$count([$states.result])"), {"result"}),
        (tree("$map([1], function($v) { $states.result })"), {"result"}),
        (tree("{'k': $states.result}"), {"result"}),
        (tree("1 + $states.result"), {"result"}),
        (tree("($states.result; 1)"), {"result"}),
        (tree("$x[$states.result = 1]"), {"result"}),
        (tree("$states.input ? $states.result : 1"), {"input", "result"}),
        # A path that names no field of $states itself.
        (tree("$states"), set()),
        (tree("($states).result"), set()),
        (tree("$states.input.result"), {"input"}),
        (tree("$states.input.x.$states.qux"), {"input"}),
        (tree("$x.result"), set()),
        (tree("'$states.result'"), set()),
        (tree("[$states, 1]"), set()),
        (tree("$states.*"), set()),
        (None, set()),
    ],
)
def test_states_fields(parsed, expected):
    assert states_fields(parsed) == expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({}, []),
        ({"ResultWriter": "{% $x %}"}, []),
        ({"ResultWriter": {"Resource": PUT, "WriterConfig": {}}}, []),
        (
            {"ResultWriter": {"WriterConfig": "{% $x %}"}},
            [Unsupported(f"m.ResultWriter: {FORMAT_ONLY}")],
        ),
        (
            {"ResultWriter": {"WriterConfig": {"Transformation": "COMPACT"}}},
            [Unsupported(f"m.ResultWriter: {FORMAT_ONLY}")],
        ),
    ],
)
def test_formatting_not_run(state, expected):
    assert repr(formatting_not_run("m", state)) == repr(expected)


@pytest.mark.parametrize(
    ("writer", "expected"),
    [
        ({"Resource": PUT, "Arguments": {"Bucket": "b", "Prefix": "p"}}, []),
        ({"Resource": PUT, "Arguments": "{% $x %}"}, []),
        ({"Resource": PUT}, [InvalidDefinition(f"m.ResultWriter: {WRITER_NEEDS}")]),
        ({}, [InvalidDefinition(f"m.ResultWriter: {WRITER_NEEDS}")]),
        (
            {"Resource": PUT, "Arguments": {"Prefix": "p"}},
            [InvalidDefinition("m.ResultWriter: there is no Bucket in Arguments")],
        ),
    ],
)
def test_writer_incomplete(writer, expected):
    assert repr(writer_incomplete("m", writer)) == repr(expected)
