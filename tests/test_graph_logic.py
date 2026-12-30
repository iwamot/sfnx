import pytest

from sfnx.graph_logic import (
    ends_the_scope,
    free_serial,
    lines_with,
    name_of,
    numbered,
    prefix_of,
    reached,
    renaming,
    serial_name,
    serial_of,
    tails_of,
)

# Step Functions takes a state name of at most 80 characters.
LONGEST = "v" * 80
TOO_LONG = "v" * 81
# An action and what it calls, too long together.
LONG_ACTION = "send " + "a" * 80
WAITING: dict[str, object] = {"Type": "Wait", "Seconds": 1}
NO_SERIALS: dict[str, int] = {}
KEPT = {"a"}
TAKEN = {
    "x": ("", "x"),
    "x_2": ("", "x"),
    "f.x": ("f.", "x"),
    "x_3": ("", "x"),
    "send": ("", LONG_ACTION),
    "send_2": ("", "send"),
}


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"Type": "Succeed"}, True),
        ({"Type": "Fail"}, True),
        # Its rules and its Default lead on.
        ({"Type": "Choice"}, True),
        ({"Type": "Task", "End": True}, True),
        ({"Type": "Task", "End": False}, False),
        ({"Type": "Pass"}, False),
        ({"Type": "Wait"}, False),
        ({"Type": "Parallel"}, False),
        ({"Type": "Map"}, False),
        ({}, False),
    ],
)
def test_ends_the_scope(state, expected):
    assert ends_the_scope(state) is expected


@pytest.mark.parametrize(
    ("state", "expected"), [(WAITING, [(WAITING, "Next")]), ({"Type": "Succeed"}, [])]
)
def test_tails_of(state, expected):
    assert tails_of(state) == expected


@pytest.mark.parametrize(
    ("start", "tails", "expected"),
    [
        (None, [], True),
        ("a", [(WAITING, "Next")], True),
        ("a", [], False),
    ],
)
def test_reached(start, tails, expected):
    assert reached(start, tails) is expected


@pytest.mark.parametrize(
    ("line", "written", "expected"),
    [
        (3, {"a": 1}, {"a": 1, "f.x": 3}),
        (None, {"a": 1}, {"a": 1}),
        # The line that gave the name first.
        (3, {"f.x": 1}, {"f.x": 1}),
    ],
)
def test_lines_with(line, written, expected):
    assert lines_with("f.", "x", line, written) == expected


@pytest.mark.parametrize(
    ("prefix", "base", "line", "names", "written", "expected"),
    [
        ("", "Charge the card", 3, set(), {}, "Charge the card"),
        ("f.", "Charge", 3, {"Charge"}, {"Charge": 3}, "f.Charge"),
        # The same comment again, in a function called twice.
        ("", "Charge", 3, {"Charge", "Charge_2"}, {"Charge": 3}, "Charge_3"),
        # A name the source does not give.
        ("", "x", None, {"x"}, {"x": 3}, "x_2"),
        ("", LONGEST, 3, set(), {}, LONGEST),
    ],
)
def test_name_of(prefix, base, line, names, written, expected):
    assert name_of(prefix, base, line, names, written) == expected


@pytest.mark.parametrize(
    ("base", "line", "names", "written", "expected"),
    [
        (
            "Charge",
            7,
            {"Charge"},
            {"Charge": 3},
            "the state name Charge is taken already; name it otherwise",
        ),
        (
            "x",
            7,
            {"x"},
            {},
            "the state name x is taken already; name it otherwise",
        ),
        (
            TOO_LONG,
            3,
            set(),
            {},
            f"state name {TOO_LONG} is longer than 80 characters; use a shorter name",
        ),
        # With its serial.
        (
            LONGEST,
            3,
            {LONGEST},
            {LONGEST: 3},
            f"state name {LONGEST}_2 is longer than 80 characters; use a shorter name",
        ),
        (
            TOO_LONG,
            None,
            set(),
            {},
            (
                f"state name {TOO_LONG} is longer than 80 characters; use a shorter "
                "variable or function name"
            ),
        ),
    ],
)
def test_name_of_refused(base, line, names, written, expected):
    assert str(name_of("", base, line, names, written)) == expected


@pytest.mark.parametrize(("function", "expected"), [("email", "email.")])
def test_prefix_of(function, expected):
    assert prefix_of(function) == expected


@pytest.mark.parametrize(
    ("prefix", "base", "names", "expected"),
    [
        ("", "x", set(), "x"),
        ("f.", "x", {"x"}, "f.x"),
        ("", "x", {"x", "x_2", "x_4"}, "x_3"),
        ("", "x_2", {"x", "x_2"}, "x_2_2"),
        ("", LONGEST, set(), LONGEST),
        # The action alone, where the whole would be too long.
        ("", LONG_ACTION, {"send"}, "send_2"),
        ("", "send " + "a" * 75, set(), "send " + "a" * 75),
        ("", "send " + "a" * 75, {"send " + "a" * 75}, "send"),
        ("", "send " + "a" * 73, {"send " + "a" * 73}, "send " + "a" * 73 + "_2"),
    ],
)
def test_serial_name(prefix, base, names, expected):
    assert serial_name(prefix, base, names) == expected


@pytest.mark.parametrize(
    ("prefix", "base", "names", "serials", "expected"),
    [
        ("f.", "x", {"f.x"}, {}, ("f.x", 2)),
        # From the serial found last.
        ("", "x", {"x", "x_2", "x_3"}, {"x": 3}, ("x", 4)),
        ("", "x", {"x"}, {"y": 3}, ("x", 2)),
        ("", LONG_ACTION, {"send"}, {"send": 2}, ("send", 2)),
    ],
)
def test_serial_of(prefix, base, names, serials, expected):
    assert serial_of(prefix, base, names, serials) == expected


@pytest.mark.parametrize(
    ("prefix", "base", "names", "expected"),
    [
        (
            "",
            TOO_LONG,
            set(),
            (
                f"state name {TOO_LONG} is longer than 80 characters; use a shorter "
                "variable or function name"
            ),
        ),
        (
            "",
            LONGEST,
            {LONGEST},
            (
                f"state name {LONGEST}_2 is longer than 80 characters; use a shorter "
                "variable or function name"
            ),
        ),
        # The function is too long for the action alone too.
        (
            LONGEST + ".",
            "send a",
            set(),
            (
                f"state name {LONGEST}.send is longer than 80 characters; use a shorter "
                "variable or function name"
            ),
        ),
    ],
)
def test_serial_of_refused(prefix, base, names, expected):
    assert str(serial_of(prefix, base, names, NO_SERIALS)) == expected


@pytest.mark.parametrize(
    ("names", "start", "expected"),
    [
        (set(), 1, 1),
        ({"x"}, 1, 2),
        ({"x", "x_2", "x_4"}, 1, 3),
        ({"x", "x_2", "x_4"}, 4, 5),
        ({"x_2"}, 1, 1),
    ],
)
def test_free_serial(names, start, expected):
    assert free_serial("x", names, start) == expected


@pytest.mark.parametrize(("serial", "expected"), [(1, "x"), (2, "x_2"), (10, "x_10")])
def test_numbered(serial, expected):
    assert numbered("x", serial) == expected


@pytest.mark.parametrize(
    ("taken", "kept", "expected"),
    [
        (TAKEN, set(TAKEN), {}),
        (TAKEN, {"x_2", "x_3", "f.x"}, {"x_2": "x", "x_3": "x_2"}),
        (TAKEN, {"x", "x_3"}, {"x_3": "x_2"}),
        (TAKEN, {"send_2"}, {"send_2": "send"}),
        # A name that takes the one another gave up.
        (
            {"x": ("", "x"), "x_2": ("", "x_2"), "x_3": ("", "x")},
            {"x_2", "x_3"},
            {"x_3": "x"},
        ),
        (
            {"x": ("", "x"), "x_2": ("", "x"), "x_2_2": ("", "x_2")},
            {"x_2", "x_2_2"},
            {"x_2": "x", "x_2_2": "x_2"},
        ),
        (TAKEN, set(), {}),
    ],
)
def test_renaming(taken, kept, expected):
    assert renaming(taken, kept) == expected


@pytest.mark.parametrize(
    ("taken", "expected"),
    [
        (
            {"a": ("", TOO_LONG)},
            (
                f"state name {TOO_LONG} is longer than 80 characters; use a shorter "
                "variable or function name"
            ),
        )
    ],
)
def test_renaming_refused(taken, expected):
    assert str(renaming(taken, KEPT)) == expected
