import pytest

from sfnx.drafts_logic import Refusal
from sfnx.legality_logic import Reject
from sfnx.locations_logic import Origin, locations
from sfnx.pending_logic import Pending, Result
from sfnx.placing_logic import (
    also_assigning,
    base_of,
    called_state,
    choosing,
    described,
    ended_with,
    ends_with,
    fails_in_place,
    fields_assigning,
    folded_in,
    hands_on,
    in_result,
    line_named,
    location_of,
    named_by,
    origins_from,
    own_location,
    placed_state,
    reads_steadily,
    return_takes,
    starts_its_pass,
    still_after,
    takes,
    takes_pending,
    taking_all,
)
from tests.tables import FAILING, MISSING, ONE, M, N, S, js, line, lines

type State = dict[str, object]

SOURCE = "n = 1\nreturn n\nm = 2"
WHERE = locations(SOURCE, "pay.py")
FIRST, SECOND, THIRD = lines("n = 1\n[n + 1]\nm = 2")
AT_1 = 'sfnx-source: {"file": "pay.py", "spans": [{"at": "1:1-1:6"}]}'
AT_1_AND_3 = (
    'sfnx-source: {"file": "pay.py", "spans": [{"at": "1:1-1:6"}, {"at": "3:1-3:6"}]}'
)
AT_3 = 'sfnx-source: {"file": "pay.py", "spans": [{"at": "3:1-3:6"}]}'
SPELLINGS = {"_n": "n_2"}
RESULT = js("$states.result", "states", defined=True, total=True)
RANDOM = js("$random()", "random", defined=True)
NAME = js("$states.context.State.Name", "states", defined=True)
INPUT = js("$states.input", "states")
TASK: State = {"Type": "Task", "Assign": {"n": RESULT}}
TRIES: State = {**TASK, "Catch": [{"ErrorEquals": ["States.ALL"]}]}
RULE: State = {"Condition": N}
CHOICE: State = {"Type": "Choice", "Choices": [RULE]}
CALL: State = {"Type": "Task", "Resource": "r"}
NEW = {"_n": M}
ORIGINS = [Origin(THIRD)]
ANNOTATED = line("n: int = 1")
ADDS = line("n += 1")
APPENDS = line("xs.append(1)")
ESCAPES = Reject.HANDLER_TAKES_FAILURE
CALLED = Result(TASK, {"n": RESULT}, [Origin(FIRST)], "one")
TRIED = Result(TRIES, {"n": RESULT}, [Origin(FIRST)], None)
WAITING = Pending(
    {"m": js("$n + 1", "n")},
    "m",
    THIRD,
    (Origin(THIRD),),
    ("two",),
    folded={"m": js("$states.result + 1")},
)


@pytest.mark.parametrize(
    ("where", "origins", "expected"),
    [(WHERE, [Origin(FIRST)], AT_1), (None, [Origin(FIRST)], None)],
)
def test_location_of(where, origins, expected):
    assert location_of(where, origins) == expected


@pytest.mark.parametrize(
    ("naming", "statement", "expected"),
    [
        (("Start", FIRST), FIRST, "Start"),
        (("Start", FIRST), SECOND, None),
        # Another statement that is written the same.
        (("Start", FIRST), line("n = 1"), None),
        (None, FIRST, None),
        (("Start", FIRST), None, None),
    ],
)
def test_named_by(naming, statement, expected):
    assert named_by(naming, statement) == expected


@pytest.mark.parametrize(("named", "expected"), [("Start", "Start"), (None, "n")])
def test_base_of(named, expected):
    assert base_of("n", named) == expected


@pytest.mark.parametrize(
    ("origins", "current", "expected"),
    [
        ([Origin(SECOND)], FIRST, [Origin(SECOND)]),
        ([], FIRST, []),
        (None, FIRST, [Origin(FIRST)]),
        (None, None, []),
    ],
)
def test_origins_from(origins, current, expected):
    assert origins_from(origins, current) == expected


@pytest.mark.parametrize(
    ("state", "located", "named", "expected"),
    [
        (
            {"Type": "Pass", "Comment": "why"},
            AT_1,
            "Start",
            {"Type": "Pass", "Comment": f"why\n{AT_1}", "sfnx.name": "Start"},
        ),
        ({"Type": "Pass"}, AT_1, None, {"Type": "Pass", "Comment": AT_1}),
        ({"Type": "Pass"}, None, None, {"Type": "Pass"}),
    ],
)
def test_placed_state(state, located, named, expected):
    assert placed_state(state, located, named) == expected


@pytest.mark.parametrize(
    ("statement", "named", "expected"),
    [(THIRD, "Start", 3), (THIRD, None, None), (None, "Start", None)],
)
def test_line_named(statement, named, expected):
    assert line_named(statement, named) == expected


RETRIER: State = {"ErrorEquals": ["States.ALL"], "MaxAttempts": 2}
CATCHER: State = {"ErrorEquals": ["States.ALL"], "Next": "c"}


@pytest.mark.parametrize(
    ("retry", "catchers", "fields", "expected"),
    [
        (
            [RETRIER],
            [CATCHER],
            {"Assign": {"n": RESULT}},
            {
                "Type": "Task",
                "Resource": "r",
                "Retry": [RETRIER],
                "Catch": [CATCHER],
                "Assign": {"n": RESULT},
            },
        ),
        # retry=[] is an empty Retry, which overrides nothing.
        ([], [], {}, {"Type": "Task", "Resource": "r", "Retry": []}),
        (None, [], {}, {"Type": "Task", "Resource": "r"}),
    ],
)
def test_called_state(retry, catchers, fields, expected):
    assert called_state(CALL, retry, catchers, fields) == expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [({"_n": N, "m": M}, {"Assign": {"n_2": N, "m": M}}), ({}, {})],
)
def test_fields_assigning(values, expected):
    assert fields_assigning(values, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("result", "tails", "expected"),
    [
        (CALLED, [(TASK, "Next")], CALLED),
        (CALLED, [(TASK, "Next"), (RULE, "Next")], None),
        (CALLED, [(RULE, "Next")], None),
        (None, [(TASK, "Next")], None),
    ],
)
def test_still_after(result, tails, expected):
    assert still_after(result, tails) == expected


@pytest.mark.parametrize(
    ("tails", "opening", "expected"),
    [
        ([(TASK, "Next")], False, False),
        ([(TASK, "Next"), (CHOICE, "Default")], False, True),
        ([(RULE, "Next")], False, True),
        ([(CHOICE, "Default")], False, True),
        ([(RULE, "Next")], True, False),
        ([], False, False),
    ],
)
def test_choosing(tails, opening, expected):
    assert choosing(tails, opening) is expected


@pytest.mark.parametrize(
    ("container", "key", "values", "expected"),
    [
        (RULE, "Next", [FAILING], True),
        (CATCHER, "Next", [FAILING], True),
        (CHOICE, "Default", [FAILING], True),
        # The Assign of a Choice runs only where no rule matches.
        (CHOICE, "Next", [N], False),
        ({"Type": "Pass"}, "Next", [FAILING], True),
        ({"Type": "Wait"}, "Next", [FAILING], True),
        ({"Type": "Succeed"}, "Next", [N], False),
        (TASK, "Next", [FAILING], True),
        (TRIES, "Next", [N], True),
        (TRIES, "Next", [N, FAILING], Refusal("spread", ESCAPES)),
        (
            {"Type": "Task", "Retry": [{"ErrorEquals": ["States.ALL"]}]},
            "Next",
            [FAILING],
            Refusal("spread", ESCAPES),
        ),
        (
            {
                "Type": "Map",
                "Catch": [{"ErrorEquals": ["States.TaskFailed"], "Next": "c"}],
            },
            "Next",
            [FAILING],
            True,
        ),
        (
            {
                "Type": "Parallel",
                "Catch": [
                    {"ErrorEquals": ["States.QueryEvaluationError"], "Next": "c"}
                ],
            },
            "Next",
            [MISSING],
            Refusal("spread", ESCAPES),
        ),
        (TRIES, "Next", [], True),
    ],
)
def test_takes(container, key, values, expected):
    assert takes(container, key, values) == expected


@pytest.mark.parametrize(
    ("tails", "values", "expected"),
    [
        (
            [(RULE, "Next"), (CHOICE, "Default"), (TASK, "Next")],
            {"_n": M},
            [RULE, CHOICE, TASK],
        ),
        # A Choice both of whose ways lead here is asked once.
        ([(CATCHER, "Next"), (CATCHER, "Next")], {"n": M}, [CATCHER]),
        ([({"Type": "Succeed"}, "Next")], {"n": M}, None),
        ([(TRIES, "Next")], {"m": FAILING}, Refusal("spread", ESCAPES)),
        # What the state assigns already, or the value reads.
        ([(TASK, "Next")], {"n": M}, None),
        ([(TASK, "Next")], {"m": N}, None),
        ([(RULE, "Next")], {"m": js("$eval($s)", "s")}, None),
        (
            [(RULE, "Next")],
            {"m": NAME},
            Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES),
        ),
        # A Choice hands its input on, and a catcher the error.
        ([(RULE, "Next")], {"m": INPUT}, [RULE]),
        (
            [(CATCHER, "Next")],
            {"m": INPUT},
            Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES),
        ),
    ],
)
def test_taking_all(tails, values, expected):
    assert taking_all(tails, values, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("holder", "expected"),
    [
        (TASK, {"Type": "Task", "Assign": {"n": RESULT, "n_2": M}}),
        (RULE, {"Condition": N, "Assign": {"n_2": M}}),
    ],
)
def test_also_assigning(holder, expected):
    assert also_assigning(holder, NEW, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("holder", "remarks", "where", "expected"),
    [
        (
            {"Type": "Pass", "Comment": f"one\n{AT_1}"},
            ["two"],
            WHERE,
            {"Type": "Pass", "Comment": f"one\ntwo\n{AT_1_AND_3}"},
        ),
        (
            {"Type": "Pass", "Comment": "one"},
            ["two"],
            WHERE,
            {"Type": "Pass", "Comment": f"one\ntwo\n{AT_3}"},
        ),
        ({"Condition": N}, [], WHERE, {"Comment": AT_3, "Condition": N}),
        (
            {"Type": "Pass", "Comment": "one"},
            ["two"],
            None,
            {"Type": "Pass", "Comment": "one\ntwo"},
        ),
        # A line a person wrote, where no locations are kept.
        (
            {"Type": "Pass", "Comment": AT_1},
            ["two"],
            None,
            {"Type": "Pass", "Comment": f"{AT_1}\ntwo"},
        ),
        ({"Type": "Pass"}, [], None, {"Type": "Pass"}),
    ],
)
def test_described(holder, remarks, where, expected):
    assert described(holder, ORIGINS, remarks, where) == expected


@pytest.mark.parametrize(
    ("given", "expected"),
    [(["one", AT_1], True), ([AT_1, "one"], False), ([], False)],
)
def test_own_location(given, expected):
    assert own_location(given) is expected


@pytest.mark.parametrize(
    ("result", "pending", "opening", "expected"),
    [
        (CALLED, WAITING, False, True),
        # The state starts a loop, which is led back to.
        (CALLED, WAITING, True, False),
        (CALLED, Pending({"m": M, "s": S}, folded={"m": M}), False, False),
        (
            CALLED,
            Pending({"m": NAME}, folded={"m": NAME}),
            False,
            Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES),
        ),
        (
            CALLED,
            Pending({"m": INPUT}, folded={"m": INPUT}),
            False,
            Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES),
        ),
        (TRIED, WAITING, False, Refusal("fold", ESCAPES)),
        (TRIED, Pending({"m": M}, folded={"m": M}), False, True),
    ],
)
def test_takes_pending(result, pending, opening, expected):
    assert takes_pending(result, pending, opening) == expected


@pytest.mark.parametrize(
    ("where", "expected"),
    [
        (
            WHERE,
            (
                {
                    "Type": "Task",
                    "Comment": f"one\ntwo\n{AT_1_AND_3}",
                    "Assign": {"n": RESULT, "m": js("$states.result + 1")},
                },
                Result(
                    TASK,
                    {"n": RESULT, "m": js("$states.result + 1")},
                    [Origin(FIRST), Origin(THIRD)],
                    "one\ntwo",
                ),
            ),
        ),
        (
            None,
            (
                {
                    "Type": "Task",
                    "Comment": "one\ntwo",
                    "Assign": {"n": RESULT, "m": js("$states.result + 1")},
                },
                Result(
                    TASK,
                    {"n": RESULT, "m": js("$states.result + 1")},
                    [Origin(FIRST), Origin(THIRD)],
                    "one\ntwo",
                ),
            ),
        ),
    ],
)
def test_folded_in(where, expected):
    assert folded_in(CALLED, WAITING, SPELLINGS, where) == expected


@pytest.mark.parametrize(
    ("value", "folded", "result", "expected"),
    [
        (N, RESULT, CALLED, RESULT),
        (S, None, CALLED, S),
        (N, None, CALLED, None),
        (M, None, CALLED, None),
        # Another value each time.
        (RANDOM, None, CALLED, None),
        (S, None, None, None),
    ],
)
def test_in_result(value, folded, result, expected):
    assert in_result(value, folded, result, WAITING) == expected


@pytest.mark.parametrize(
    ("naming", "current", "expected"),
    [
        (("Start", FIRST), FIRST, True),
        (("Start", ANNOTATED), ANNOTATED, True),
        (("Start", ADDS), ADDS, True),
        (("Start", APPENDS), APPENDS, True),
        (("Start", SECOND), SECOND, False),
        (("Start", FIRST), THIRD, False),
        (None, FIRST, False),
        (("Start", FIRST), None, False),
    ],
)
def test_starts_its_pass(naming, current, expected):
    assert starts_its_pass(naming, current) is expected


@pytest.mark.parametrize(
    ("state", "value", "expected"),
    [
        (TASK, FAILING, True),
        (TRIES, N, True),
        (TRIES, FAILING, Refusal("end_with_result", ESCAPES)),
        (TASK, js("$eval($s)"), False),
        (TASK, NAME, Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES)),
        # The state after it has the result for its input.
        (TASK, INPUT, Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES)),
    ],
)
def test_ends_with(state, value, expected):
    assert ends_with(state, value) == expected


@pytest.mark.parametrize(
    ("value", "where", "expected"),
    [
        (
            js("$states.result + 1"),
            WHERE,
            {
                "Type": "Task",
                "Comment": f"one\nthree\n{AT_1_AND_3}",
                "Output": js("$states.result + 1"),
                "End": True,
            },
        ),
        (RESULT, None, {"Type": "Task", "Comment": "one\nthree", "End": True}),
    ],
)
def test_ended_with(value, where, expected):
    assert ended_with(CALLED, value, "three", ORIGINS, where) == expected


@pytest.mark.parametrize(
    ("code", "pending", "expected"),
    [
        ("$n + 1", {"n": FAILING}, True),
        ("1", {"n": ONE, "m": M}, True),
        ("$n_2", {"_n": MISSING}, True),
        (
            "1",
            {"n": FAILING},
            Refusal("return_pending", Reject.DROPS_FAILURE),
        ),
        (
            "$s ? $n : 1",
            {"n": FAILING},
            Refusal("return_pending", Reject.DROPS_FAILURE),
        ),
        # A list drops an item that is undefined.
        (
            "[$n]",
            {"n": MISSING},
            Refusal("return_pending", Reject.DROPS_FAILURE),
        ),
    ],
)
def test_fails_in_place(code, pending, expected):
    assert fails_in_place(code, pending, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("code", "pending", "expected"),
    [
        ("$n + 1", {"n": FAILING}, True),
        ("1", {}, True),
        ("1", {"n": FAILING}, Refusal("return_pending", Reject.DROPS_FAILURE)),
        # A value that changes on evaluation keeps its state, and so does one
        # that names the state it is read in.
        ("$n", {"n": RANDOM}, False),
        ("$n", {"n": NAME}, Refusal("holds_still", Reject.STATE_CONTEXT_CHANGES)),
        ("$n", {"n": js("$eval($s)")}, False),
        ("$n + $m", {"n": ONE, "m": INPUT}, True),
    ],
)
def test_return_takes(code, pending, expected):
    assert return_takes(code, pending, SPELLINGS) == expected


@pytest.mark.parametrize(
    ("read", "pending", "expected"),
    [
        (N, {"n": M, "s": FAILING}, True),
        (N, {"n": FAILING}, False),
        (N, {"n": RANDOM}, False),
        (N, {"n": MISSING}, False),
        (N, {}, True),
    ],
)
def test_reads_steadily(read, pending, expected):
    assert reads_steadily(read, pending) is expected


@pytest.mark.parametrize(
    ("holder", "expected"),
    [
        ({"Type": "Pass"}, True),
        ({"Type": "Wait"}, True),
        ({"Type": "Choice"}, True),
        ({"Type": "Task"}, False),
        ({"Type": "Parallel"}, False),
        ({"Type": "Map"}, False),
        (RULE, True),
        (CATCHER, False),
    ],
)
def test_hands_on(holder, expected):
    assert hands_on(holder) is expected
