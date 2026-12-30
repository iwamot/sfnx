"""What sfnx.testing refuses in a definition before anything runs: what it does
not interpret, and what Step Functions rejects."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from jsonata.parser import Parser

from sfnx.testing_jsonata_logic import text_of


class Unsupported(ValueError):
    """A definition, or a field of one, that run() does not interpret. It is
    raised before anything runs, so it does not depend on the path taken."""

    __module__ = "sfnx.testing"


class InvalidDefinition(ValueError):
    """A definition Step Functions rejects when it validates it, so that it
    never runs there. It is raised before anything runs."""

    __module__ = "sfnx.testing"


@dataclass(frozen=True)
class Reading:
    """An expression of a definition, where it is, and the fields of $states
    there are to read there."""

    where: str
    code: str
    allowed: frozenset[str]


# The fields run() interprets, or can leave aside because time does not pass
# in a local run: a Wait returns at once, a Retry does not wait between
# attempts, and a timeout fires only when a tasks function raises
# States.Timeout.
COMMON = frozenset({"Type", "Comment", "QueryLanguage"})
ACTION = frozenset({"Assign", "Output", "Retry", "Catch", "Next", "End"})
FIELDS = {
    "Task": ACTION
    | {"Resource", "Arguments", "Credentials", "TimeoutSeconds", "HeartbeatSeconds"},
    "Parallel": ACTION | {"Branches", "Arguments"},
    "Map": ACTION
    | {
        "ItemProcessor",
        "Items",
        "ItemReader",
        "ItemSelector",
        "ItemBatcher",
        "ResultWriter",
        "MaxConcurrency",
        "ToleratedFailureCount",
        "ToleratedFailurePercentage",
        "Label",
    },
    "Pass": frozenset({"Assign", "Output", "Next", "End"}),
    "Wait": frozenset({"Seconds", "Timestamp", "Assign", "Output", "Next", "End"}),
    "Choice": frozenset({"Choices", "Default", "Assign", "Output"}),
    "Succeed": frozenset({"Output"}),
    "Fail": frozenset({"Error", "Cause"}),
}
MACHINE = frozenset(
    {"StartAt", "States", "Comment", "QueryLanguage", "TimeoutSeconds", "Version"}
)
BRANCH = frozenset({"StartAt", "States", "Comment"})
PROCESSOR = BRANCH | {"ProcessorConfig"}
RULE = frozenset({"Condition", "Next", "Assign", "Output", "Comment"})
CATCHER = frozenset({"ErrorEquals", "Next", "Assign", "Output", "Comment"})
RETRIER = frozenset(
    {
        "ErrorEquals",
        "MaxAttempts",
        "IntervalSeconds",
        "BackoffRate",
        "MaxDelaySeconds",
        "JitterStrategy",
        "Comment",
    }
)
READER = frozenset({"Resource", "Arguments", "ReaderConfig"})
WRITER = frozenset({"Resource", "Arguments", "WriterConfig"})
BATCHER = frozenset({"MaxItemsPerBatch", "MaxInputBytesPerBatch", "BatchInput"})
# The fields that hold a list of objects, with the fields each may have.
LISTS = {"Retry": RETRIER, "Catch": CATCHER, "Choices": RULE}
# The fields of a Map that run() takes only written as an object.
OBJECTS = {"ItemReader": READER, "ResultWriter": WRITER, "ItemBatcher": BATCHER}


def objects(found: object) -> list[dict[str, object]]:
    """The objects in a list, none where it is no list."""
    return [e for e in found if isinstance(e, dict)] if isinstance(found, list) else []


def states_of(machine: Mapping[str, object]) -> dict[str, dict[str, object]]:
    """The states of a machine, a branch or a Map processor."""
    listed = machine.get("States")
    if not isinstance(listed, dict):
        return {}
    return {name: state for name, state in listed.items() if isinstance(state, dict)}


def machines_in(state: Mapping[str, object]) -> list[dict[str, object]]:
    """The branches of a Parallel, or the processor of a Map."""
    return [*objects(state.get("Branches")), *objects([state.get("ItemProcessor")])]


def assign_of(fields: Mapping[str, object]) -> dict[str, object]:
    """What a state, a Choice rule or a catcher assigns."""
    assign = fields.get("Assign")
    return assign if isinstance(assign, dict) else {}


def unsupported(definition: Mapping[str, object]) -> list[Unsupported]:
    """The states of a definition that are not in JSONata mode, and the states
    and the fields run() does not interpret."""
    language = definition.get("QueryLanguage", "JSONPath")
    return [
        *fields_not_run("the definition", definition, MACHINE),
        *states_not_run(definition, language),
    ]


def either_language(state: Mapping[str, object]) -> bool:
    """Whether a Succeed or a Fail does the same in JSONPath as in JSONata: it
    has no field one of them reads otherwise, such as OutputPath or
    CausePath, and its Error and Cause are text JSONata would not evaluate."""
    if state.get("Type") not in ("Succeed", "Fail"):
        return False
    if set(state) - {"Type", "Comment", "QueryLanguage", "Error", "Cause"}:
        return False
    return not any(
        text_of(state.get(key)).startswith("{%") for key in ("Error", "Cause")
    )


def other_language(
    name: str, state: Mapping[str, object], language: object
) -> list[Unsupported]:
    """A state that is not in JSONata, given the definition's language."""
    if "QueryLanguage" in state and state["QueryLanguage"] != "JSONata":
        return [
            Unsupported(
                f"{name}: QueryLanguage {text_of(state['QueryLanguage'])} is not run"
                " by sfnx.testing, which runs JSONata only"
            )
        ]
    if state.get("QueryLanguage", language) != "JSONata":
        return [
            Unsupported(
                f"{name}: the state is in {text_of(language)}, as the definition does not"
                " set QueryLanguage to JSONata; set it there or on the state, as"
                " sfnx.testing runs JSONata only"
            )
        ]
    return []


def states_not_run(
    machine: Mapping[str, object], language: object
) -> list[Unsupported]:
    """What run() does not interpret in the states of a machine. A state is in
    its own QueryLanguage, or else in the definition's, which is JSONPath when
    the definition does not set one; a state in a branch or a Map reads the
    definition's too, not the Parallel's or the Map's (measured)."""
    return [
        problem
        for name, state in states_of(machine).items()
        if "Type" in state
        for problem in state_not_run(name, state, language)
    ]


def state_not_run(
    name: str, state: Mapping[str, object], language: object
) -> list[Unsupported]:
    """What run() does not interpret in a state and the machines in it."""
    kind = state.get("Type")
    if not isinstance(kind, str) or kind not in FIELDS:
        return [
            Unsupported(
                f"{name}: the state type {text_of(kind)} is not run by sfnx.testing"
            )
        ]
    return [
        *([] if either_language(state) else other_language(name, state, language)),
        *fields_not_run(name, state, COMMON | FIELDS[kind]),
        *[
            problem
            for key, allowed in LISTS.items()
            for entry in objects(state.get(key))
            for problem in fields_not_run(f"{name}.{key}", entry, allowed)
        ],
        *[
            problem
            for key, allowed in OBJECTS.items()
            if key in state
            for problem in object_not_run(name, key, state[key], allowed)
        ],
        *(not_interpreted(name, state) if kind == "Map" else []),
        *[
            problem
            for branch in objects(state.get("Branches"))
            for problem in [
                *fields_not_run(f"{name}.Branches", branch, BRANCH),
                *states_not_run(branch, language),
            ]
        ],
        *[
            problem
            for processor in objects([state.get("ItemProcessor")])
            for problem in [
                *fields_not_run(f"{name}.ItemProcessor", processor, PROCESSOR),
                *states_not_run(processor, language),
            ]
        ],
    ]


def object_not_run(
    name: str, key: str, found: object, allowed: frozenset[str]
) -> list[Unsupported]:
    """What run() does not interpret in a field of a Map that is an object."""
    if not isinstance(found, dict):
        return [
            Unsupported(
                f"{name}: {key} is run by sfnx.testing only written as an object"
            )
        ]
    return fields_not_run(f"{name}.{key}", found, allowed)


def not_interpreted(name: str, state: Mapping[str, object]) -> list[Unsupported]:
    """What the fields of a Map say together that run() does not interpret:
    Items beside an ItemReader, and a WriterConfig without a Resource whose
    result is not known here. The documentation shows neither JSON Lines as
    the output of a state nor what FLATTEN makes of a failed execution there,
    and NONE gives the metadata of executions, which a local run has none of."""
    both = "ItemReader" in state and "Items" in state
    return [
        *(
            [Unsupported(f"{name}: Items is not run with an ItemReader")]
            if both
            else []
        ),
        *formatting_not_run(name, state),
    ]


def formatting_not_run(name: str, state: Mapping[str, object]) -> list[Unsupported]:
    """What run() does not interpret of the WriterConfig of a Map whose
    ResultWriter has nothing else."""
    writer = state.get("ResultWriter")
    if not isinstance(writer, dict) or set(writer) != {"WriterConfig"}:
        return []
    found = []
    config = writer["WriterConfig"]
    compact, flatten = (
        {"Transformation": how, "OutputType": "JSON"} for how in ("COMPACT", "FLATTEN")
    )
    if config not in (compact, flatten):
        found.append(
            Unsupported(
                f"{name}.ResultWriter: WriterConfig without a Resource is run by"
                " sfnx.testing only with a Transformation of COMPACT or FLATTEN and"
                " an OutputType of JSON"
            )
        )
    tolerates = (
        "ToleratedFailureCount" in state or "ToleratedFailurePercentage" in state
    )
    if config == flatten and tolerates:
        found.append(
            Unsupported(
                f"{name}.ResultWriter: FLATTEN without a Resource is not run by"
                " sfnx.testing in a Map that tolerates failures"
            )
        )
    return found


def fields_not_run(
    where: str, found: Mapping[str, object], allowed: frozenset[str]
) -> list[Unsupported]:
    """The fields that are not among those allowed."""
    return [
        Unsupported(f"{where}: {key} is not run by sfnx.testing")
        for key in found
        if key not in allowed
    ]


def misshapen(where: str, machine: object) -> list[InvalidDefinition]:
    """What a machine lacks, or writes as another kind of value, so that where
    its states lead cannot be read."""
    if not isinstance(machine, dict):
        return [InvalidDefinition(f"{where}: it is not an object")]
    found = []
    if "StartAt" not in machine:
        found.append(InvalidDefinition(f"{where}: there is no StartAt"))
    listed = machine.get("States")
    if not isinstance(listed, dict):
        return [*found, InvalidDefinition(f"{where}: States is not an object")]
    return [
        *found,
        *[
            problem
            for name, state in listed.items()
            for problem in state_misshapen(name, state)
        ],
    ]


def state_misshapen(name: str, state: object) -> list[InvalidDefinition]:
    """What a state lacks, or writes as another kind of value, as misshapen
    says, and the machines in it."""
    if not isinstance(state, dict):
        return [InvalidDefinition(f"{name}: the state is not an object")]
    found = []
    if "Type" not in state:
        found.append(InvalidDefinition(f"{name}: there is no Type"))
    for key in [*LISTS, "Branches"]:
        listed = state.get(key, [])
        if not isinstance(listed, list) or len(objects(listed)) < len(listed):
            found.append(InvalidDefinition(f"{name}: {key} is not a list of objects"))
    if state.get("Type") == "Parallel" and not state.get("Branches"):
        found.append(InvalidDefinition(f"{name}: there are no Branches"))
    if state.get("Type") == "Map" and "ItemProcessor" not in state:
        found.append(InvalidDefinition(f"{name}: there is no ItemProcessor"))
    if not isinstance(state.get("Assign", {}), dict):
        found.append(InvalidDefinition(f"{name}: Assign is not an object"))
    found += [
        InvalidDefinition(f"{name}.{key}: there is no Next")
        for key in ("Choices", "Catch")
        for entry in objects(state.get(key))
        if "Next" not in entry
    ]
    inner = [("Branches", branch) for branch in objects(state.get("Branches"))]
    if "ItemProcessor" in state:
        inner.append(("ItemProcessor", state["ItemProcessor"]))
    return [
        *found,
        *[
            problem
            for key, machine in inner
            for problem in misshapen(f"{name}.{key}", machine)
        ],
    ]


# The fields of $states in every expression. The result is there too in the
# Assign and Output of the states that make one, and the error in those of a
# catcher (ValidateStateMachineDefinition; measured).
STATES_FIELDS = frozenset({"input", "context"})
RESULT_STATES = ("Task", "Parallel", "Map")
# The fields of a state whose expressions are not the state's own: a Comment
# holds none, and the others hold rules, catchers or states of their own.
NESTED = frozenset({"Comment", "Choices", "Catch", "Branches", "ItemProcessor"})


def rejected(
    definition: Mapping[str, object],
) -> list[InvalidDefinition | Unsupported | Reading]:
    """What Step Functions rejects in a definition, in order, with each
    expression where it is looked at."""
    return [*invalid(definition, frozenset()), *invalid_whole(definition)]


def invalid_whole(definition: Mapping[str, object]) -> list[InvalidDefinition]:
    """What Step Functions rejects across the whole definition, branches and
    Map processors included (measured): two states of one name, two Maps of
    one Label, and no state that ends anything, where a Succeed or a Fail in
    a branch counts."""
    found = []
    names: set[str] = set()
    labels: list[object] = []
    states = every_state(definition)
    for name, state in states:
        if name in names:
            found.append(InvalidDefinition(f"{name}: another state has this name"))
        names.add(name)
        if "Label" in state and state["Label"] in labels:
            found.append(
                InvalidDefinition(
                    f"{name}: another Map has the Label {text_of(state['Label'])}"
                )
            )
        if "Label" in state:
            labels.append(state["Label"])
    if not any(ends_execution(state) for _, state in states):
        found.append(InvalidDefinition("States: no state ends the execution"))
    return found


def ends_execution(state: Mapping[str, object]) -> bool:
    """Whether a state ends its machine or its branch."""
    return state.get("End") is True or state.get("Type") in ("Succeed", "Fail")


def every_state(
    machine: Mapping[str, object],
) -> list[tuple[str, dict[str, object]]]:
    """Each state of a definition, and of its branches and Map processors."""
    return [
        found
        for name, state in states_of(machine).items()
        for found in [
            (name, state),
            *(inside for inner in machines_in(state) for inside in every_state(inner)),
        ]
    ]


def invalid(
    machine: Mapping[str, object], outer: frozenset[str]
) -> list[InvalidDefinition | Unsupported | Reading]:
    """What Step Functions rejects in a definition, in the states of the
    machine or of one branch: a transition to a state that is not among them,
    a state other than the first that no state goes to, an expression that
    does not parse or reads a field $states lacks there, and an Assign of a
    name in outer, the variables assigned on the way into the branch
    (measured)."""
    states = states_of(machine)
    return [
        *misled(machine.get("StartAt"), states),
        *[
            problem
            for name, state in states.items()
            for problem in [
                *readings(name, state),
                *assigned_again(name, state, outer),
                *resources_missing(name, state),
                *(
                    inside
                    for inner in machines_in(state)
                    for inside in invalid(inner, outer | assigned_before(states, name))
                ),
            ]
        ],
    ]


def misled(
    start: object, states: Mapping[str, Mapping[str, object]]
) -> list[InvalidDefinition]:
    """The places a machine goes to that are no state of it, and the states no
    state goes to. Step Functions reports a state no state leads to, not one
    only states that nothing leads to lead to (measured)."""
    ways = [
        (name, to) for name, state in states.items() for to, _ in transitions(state)
    ]
    found = []
    if not among(start, states):
        found.append(InvalidDefinition(f"StartAt: there is no state {text_of(start)}"))
    found += [
        InvalidDefinition(f"{name}: there is no state {text_of(target)} to go to")
        for name, target in ways
        if not among(target, states)
    ]
    entered = {to for to in [start, *(to for _, to in ways)] if isinstance(to, str)}
    found += [
        InvalidDefinition(f"{name}: no state goes to it")
        for name in states
        if name not in entered
    ]
    return found


def among(target: object, names: Collection[str]) -> bool:
    """Whether what a transition names is one of the states."""
    return isinstance(target, str) and target in names


def readings(name: str, state: Mapping[str, object]) -> list[Unsupported | Reading]:
    """The expressions of a state, of its Choice rules and of its catchers, as
    expressions_in finds them."""
    made = {"result"} if state.get("Type") in RESULT_STATES else set()
    errors = STATES_FIELDS | {"errorOutput"}
    return [
        *[
            reading
            for key, template in state.items()
            if key not in NESTED
            for reading in expressions_in(
                f"{name}.{key}",
                template,
                STATES_FIELDS | (made if key in ("Assign", "Output") else set()),
            )
        ],
        *[
            reading
            for part, allowed in [("Choices", STATES_FIELDS), ("Catch", errors)]
            for entry in objects(state.get(part))
            for key, template in entry.items()
            if key != "Comment"
            for reading in expressions_in(f"{name}.{part}", template, allowed)
        ],
    ]


def assigned_again(
    name: str, state: Mapping[str, object], outer: frozenset[str]
) -> list[InvalidDefinition]:
    """The variables of outer that a state assigns, itself, in a Choice rule or
    in a catcher."""
    parts = [state, *objects(state.get("Choices")), *objects(state.get("Catch"))]
    return [
        InvalidDefinition(
            f"{name}: {variable} is assigned on the way into this"
            " branch, and a branch cannot assign it again"
        )
        for part in parts
        for variable in assign_of(part)
        if variable in outer
    ]


def assigned_before(
    states: Mapping[str, Mapping[str, object]], name: str
) -> frozenset[str]:
    """The variables assigned on some way into a state."""
    into = reaching(states, name)
    return frozenset(
        variable
        for source in states.values()
        for target, assigned in transitions(source)
        if among(target, into)
        for variable in assigned
    )


def resources_missing(
    name: str, state: Mapping[str, object]
) -> list[InvalidDefinition]:
    """An ItemReader has a Resource, and a ResultWriter has Resource and
    Arguments, which say where to write the results, WriterConfig, which says
    how to format them, or all three (AWS documentation). Arguments name the
    Bucket and the Prefix, which Step Functions needs too (measured)."""
    reader, writer = state.get("ItemReader"), state.get("ResultWriter")
    lacking = isinstance(reader, dict) and "Resource" not in reader
    return [
        *(
            [InvalidDefinition(f"{name}.ItemReader: there is no Resource")]
            if lacking
            else []
        ),
        *(writer_incomplete(name, writer) if isinstance(writer, dict) else []),
    ]


def writer_incomplete(
    name: str, writer: Mapping[str, object]
) -> list[InvalidDefinition]:
    """What a ResultWriter lacks, as resources_missing says."""
    found = []
    if not writer or ("Resource" in writer) != ("Arguments" in writer):
        found.append(
            InvalidDefinition(
                f"{name}.ResultWriter: it needs Resource and Arguments,"
                " WriterConfig, or all three"
            )
        )
    arguments = writer.get("Arguments")
    if isinstance(arguments, dict):
        found += [
            InvalidDefinition(f"{name}.ResultWriter: there is no {key} in Arguments")
            for key in ("Bucket", "Prefix")
            if key not in arguments
        ]
    return found


def transitions(state: Mapping[str, object]) -> list[tuple[object, dict[str, object]]]:
    """Where a state goes next, each with the variables assigned on the way:
    the state's for its Next or its Default, and a Choice rule's or a
    catcher's own."""
    entries = [*objects(state.get("Choices")), *objects(state.get("Catch"))]
    return [
        *(
            (state[key], assign_of(state))
            for key in ("Next", "Default")
            if key in state
        ),
        *((entry["Next"], assign_of(entry)) for entry in entries if "Next" in entry),
    ]


def reaching(states: Mapping[str, Mapping[str, object]], name: str) -> set[str]:
    """The state named and every state from which it can be reached."""
    found = {name}
    grown = True
    while grown:
        more = {
            source
            for source, state in states.items()
            if any(among(target, found) for target, _ in transitions(state))
        } - found
        found |= more
        grown = bool(more)
    return found


def expression(template: object) -> str | None:
    """The JSONata of a string written as {% ... %}."""
    if (
        isinstance(template, str)
        and template.startswith("{%")
        and template.endswith("%}")
    ):
        return template[2:-2]
    return None


def expressions_in(
    where: str, template: object, allowed: frozenset[str]
) -> list[Unsupported | Reading]:
    """Every expression in a field, or what is wrong with one nested deeper than
    Python goes."""

    def codes(value: object) -> list[str]:
        if isinstance(value, dict):
            return [code for each in value.values() for code in codes(each)]
        if isinstance(value, list):
            return [code for each in value for code in codes(each)]
        code = expression(value)
        return [] if code is None else [code]

    try:
        return [Reading(where, code, allowed) for code in codes(template)]
    except RecursionError:
        return [Unsupported(f"{where}: it is nested too deep for sfnx.testing")]


def unread(reading: Reading, problem: Exception) -> Unsupported:
    """A regular expression of Step Functions that is not read here."""
    return Unsupported(f"{reading.where}: {problem}")


def unparsed(reading: Reading, problem: Exception) -> InvalidDefinition:
    """An expression that does not parse."""
    return InvalidDefinition(
        f"{reading.where}: {reading.code.strip()} does not parse: {problem}"
    )


def not_there(reading: Reading, parsed: object) -> InvalidDefinition | None:
    """The first field an expression, parsed, reads that $states does not have
    where it is. Step Functions looks at a path that starts at $states, not at
    one that reaches it another way, such as ($states).result (measured)."""
    missing = sorted(states_fields(parsed) - reading.allowed)
    if not missing:
        return None
    return InvalidDefinition(f"{reading.where}: $states has no {missing[0]} here")


def states_fields(parsed: object) -> set[str]:
    """The fields of $states a parsed expression reads by name."""
    found: set[str] = set()
    pending = [parsed]
    while pending:
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(node)
            continue
        if not isinstance(node, Parser.Symbol):
            continue
        steps = node.steps if node.type == "path" else None
        if (
            steps
            and steps[0].type == "variable"
            and steps[0].value == "states"
            and len(steps) > 1
            and steps[1].type == "name"
        ):
            found.add(str(steps[1].value))
        pending.extend(v for k, v in vars(node).items() if k != "_outer_instance")
    return found
