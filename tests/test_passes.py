"""Each pass over a definition, and each function the passes are made of, over
small machines and graphs built at random or in full. A pass keeps what the
machine does: the local runner gives the same output and the same calls before
it and after it."""

import copy
import itertools
import json
from collections.abc import Callable

import pytest

from sfnx import compiler, testing
from sfnx.compiler import (
    Rounds,
    assign_before,
    assigned,
    assigns,
    both,
    changed_states,
    circles,
    commented,
    commented_with,
    decide,
    drop_dead_assignments,
    emitted,
    end_before_returns,
    exits,
    fold_constants,
    fold_into_catching_tasks,
    fold_start,
    from_asl,
    grouped,
    holders_of,
    joined_comments,
    json_literal,
    known_values,
    leading,
    leaves,
    links,
    loose_expressions,
    merge_choices,
    put_in_place,
    reached,
    reached_without,
    read_through,
    redirect,
    return_in_place_of_passes,
    same,
    same_states,
    share_states,
    shared_comment,
    split_comment,
    spread_passes,
    start_decided,
    strings,
    take_in_choices,
    template_code,
    then,
    thread_choices,
    unreachable,
    ways_out,
    written_sum,
    written_test,
    written_value,
)
from sfnx.expressions import ADD, Expr, expression
from sfnx.locations import PREFIX
from tests.machines import INPUT, Picks, graphs, machine


def tasks(call: testing.Call) -> object:
    arguments = call.arguments
    assert isinstance(arguments, dict)
    if arguments["x"] == 2:
        raise testing.Failure("Declined")
    return arguments["x"]


def does(definition: dict) -> list[tuple[object, ...]]:
    """What the machine gives and calls for some inputs."""
    found = []
    for n in [0, 1, 2, 3]:
        run = testing.run(definition, {"n": n}, tasks)
        arguments = [call.arguments for call in run.calls]
        found.append((run.error, None if run.error else run.output, arguments))
    return found


def tried(states: dict) -> dict[str, tuple]:
    """No state is in a try."""
    return dict.fromkeys(states, ())


def decide_start(definition: dict[str, object]) -> None:
    """The start decided, as thread_choices goes on from it."""
    definition.update(start_decided(definition) or {})


PASSES: list[Callable[[dict], object]] = [
    fold_constants,
    thread_choices,
    lambda d: thread_choices(d, Rounds(), tried(d["States"])),
    drop_dead_assignments,
    lambda d: fold_into_catching_tasks(d, tried(d["States"])),
    fold_start,
    spread_passes,
    merge_choices,
    lambda d: take_in_choices(d, Rounds()),
    share_states,
    return_in_place_of_passes,
    end_before_returns,
    decide_start,
]
NAMED = ["fold_constants", "thread_choices", "thread_choices_in_rounds"]
NAMED += ["drop_dead_assignments", "fold_into_catching_tasks", "fold_start"]
NAMED += ["spread_passes", "merge_choices", "take_in_choices", "share_states"]
NAMED += ["return_in_place_of_passes", "end_before_returns", "decide_start"]


@pytest.mark.parametrize("move", PASSES, ids=NAMED)
def test_a_pass_keeps_what_a_machine_does(move):
    changed = 0
    for seed in range(400):
        definition = machine(seed)
        if move is decide_start:
            # It decides the Choice that starts a machine, whose variables
            # the start of another has assigned.
            definition["States"].pop("start", None)
            pick = Picks(seed)
            test = pick.choice(["1 = 1", "2 < 1", "$count([1]) = 1", INPUT + ".n > 1"])
            definition["StartAt"] = "test"
            definition["States"] = {
                "test": {
                    "Type": "Choice",
                    "Choices": [
                        {
                            "Condition": "{% " + test + " %}",
                            "Assign": {"a": 1},
                            "Next": "end",
                        }
                    ],
                    "Assign": {"a": 2},
                    "Default": "end",
                },
                "end": {"Type": "Succeed", "Output": "{% $a %}"},
            }
        read = from_asl(definition)
        assert isinstance(read, dict)
        move(read)
        after = emitted(read)
        assert isinstance(after, dict)
        changed += after != definition
        assert does(after) == does(definition), (seed, definition, after)
        # What is left is written with the variables it reads in place, and
        # the pass finds nothing more in a definition it left as it was.
        assert loose_expressions(read) == []
    assert changed > 5


@pytest.mark.parametrize(
    "move",
    [fold_constants, drop_dead_assignments, share_states, merge_choices],
    ids=["fold_constants", "drop_dead_assignments", "share_states", "merge_choices"],
)
def test_a_pass_takes_all_it_can_in_one_go(move):
    for seed in range(200):
        read = from_asl(machine(seed))
        assert isinstance(read, dict)
        move(read)
        once = copy.deepcopy(emitted(read))
        move(read)
        assert emitted(read) == once


def steps(states: dict[str, dict]) -> set[tuple[str, str]]:
    return {
        (name, target)
        for name, state in states.items()
        for target in [state["Choices"][0]["Next"], state["Default"]]
    }


def walks(states: dict[str, dict], start: str, without: str = "") -> set[str]:
    """The states on a path of at most three states."""
    ways = steps(states)
    found = {start}
    for size in [2, 3]:
        for path in itertools.permutations(states, size):
            taken = all(pair in ways for pair in itertools.pairwise(path))
            if path[0] == start and without not in path[1:] and taken:
                found |= set(path)
    return found


def test_the_links_of_a_state_are_every_next_and_default():
    parts = {"Next": "a", "Default": "b"}
    for state_keys, rules, catchers in itertools.product(
        [[], ["Next"], ["Default"], ["Next", "Default"]], range(3), range(3)
    ):
        choices = [{"Condition": True, "Next": f"r{i}"} for i in range(rules)]
        catches = [{"ErrorEquals": [], "Next": f"c{i}"} for i in range(catchers)]
        state: dict[str, object] = {key: parts[key] for key in state_keys}
        state |= {"Choices": choices, "Catch": catches}
        found = links(state)
        assert [(key, target) for _, key, target in found] == [
            *((key, parts[key]) for key in state_keys),
            *(("Next", part["Next"]) for part in [*choices, *catches]),
        ]
        assert all(holder[key] == target for holder, key, target in found)
        assert [id(h) for h, *_ in found[len(state_keys) :]] == [
            id(part) for part in [*choices, *catches]
        ]


def test_each_state_is_led_to_once_for_each_transition():
    for states in graphs():
        found = leading(states)
        for name in states:
            expected = [
                source
                for source, state in states.items()
                for target in [state["Default"], state["Choices"][0]["Next"]]
                if target == name
            ]
            assert found.get(name, []) == expected


def test_the_states_reached_are_those_on_a_path():
    for states in graphs():
        for start, other in itertools.product(states, repeat=2):
            both_ = walks(states, start) | walks(states, other)
            assert reached(states, [start, other]) == both_
            assert reached(states, []) == set()


def test_the_states_reached_without_one_are_those_on_a_path_past_it():
    for states in graphs():
        for start, avoided in itertools.permutations(states, 2):
            expected = walks(states, start, avoided)
            assert reached_without(states, start, avoided) == expected


def test_the_unreachable_states_are_those_on_no_path():
    for states in graphs():
        for start in states:
            expected = [name for name in states if name not in walks(states, start)]
            assert unreachable({"StartAt": start, "States": states}) == expected


def test_a_choice_circles_where_a_path_leads_back_to_it():
    for states in graphs():
        for start in states:
            ways = steps(states)
            back = any((name, start) in ways for name in walks(states, start))
            assert circles(states, start) == back


def test_every_transition_to_a_renamed_state_is_redirected():
    for states, renamed in itertools.product(
        itertools.islice(graphs(), 0, None, 7), [{}, {"x": "y"}, {"y": "x", "z": "y"}]
    ):
        before = copy.deepcopy(states)
        redirect(states, renamed)
        for name, state in before.items():
            rule = state["Choices"]
            assert isinstance(rule, list)
            assert states[name] == {
                **state,
                "Choices": [{**rule[0], "Next": renamed.get(*[rule[0]["Next"]] * 2)}],
                "Default": renamed.get(*[state["Default"]] * 2),
            }


def test_the_ways_out_are_the_parts_whose_assign_runs_there():
    rule = {"Condition": True, "Next": "r"}
    catcher = {"ErrorEquals": [], "Next": "c"}
    choice = {"Type": "Choice", "Choices": [rule], "Default": "d"}
    assert ways_out(choice) == [(rule, "r"), (choice, "d")]
    del choice["Default"]
    assert ways_out(choice) == [(rule, "r"), (choice, None)]
    for kind, after in itertools.product(["Task", "Parallel", "Map"], ["n", None]):
        state: dict[str, object] = {"Type": kind, "Catch": [catcher]}
        state |= {"Next": after} if after else {"End": True}
        assert ways_out(state) == [(state, after), (catcher, "c")]
    for kind in ["Succeed", "Fail"]:
        assert ways_out({"Type": kind}) == []


def test_the_holders_of_a_state_are_the_parts_that_may_assign():
    rule, catcher = {"Next": "r"}, {"Next": "c"}
    for kind in ["Pass", "Wait", "Task", "Parallel", "Map"]:
        state = {"Type": kind, "Catch": [catcher]}
        assert holders_of(state) == [state, catcher]
        assert holders_of({"Type": kind}) == [{"Type": kind}]
    choice = {"Type": "Choice", "Choices": [rule, rule]}
    assert holders_of(choice) == [choice, rule, rule]
    assert holders_of({"Type": "Succeed"}) == holders_of({"Type": "Fail"}) == []


SCALARS: list[object] = [
    None,
    True,
    False,
    0,
    1,
    -1,
    2.5,
    "",
    "a",
    'it\'s "x"',
    "\n\\é",
]


def test_what_a_part_assigns_is_its_assign_or_nothing():
    for assign in [{}, {"a": 1}, {"a": 1, "b": "{% $a %}"}]:
        assert assigns({"Assign": assign, "Next": "x"}) is assign
    assert assigns({"Next": "x"}) == {}


def test_a_value_is_known_where_the_last_assign_writes_a_scalar():
    values = [*SCALARS, [1], {}, "{% $x %}", expression("$x")]
    for one, other in itertools.product(values, repeat=2):
        known: dict[str, object] = {"a": 7, "b": 8}
        given = dict(known)
        found = assigned(known, {"a": one, "c": other})
        expected = {"b": 8}
        for name, value in {"a": one, "c": other}.items():
            if value in values[: len(SCALARS)]:
                expected[name] = value
        assert found == expected
        assert assigned(known, None) == known == given


def test_what_is_known_is_what_every_path_assigns_alike():
    for states in itertools.islice(graphs(), 0, None, 5):
        for left, right in itertools.product([1, 2, "{% $a %}"], repeat=2):
            states["x"]["Assign"] = {"a": left}
            states["y"]["Choices"][0]["Assign"] = {"a": right}
            found = known_values({"StartAt": "x", "States": states})
            for name in found:
                arriving = set()
                if name == "x":
                    arriving.add(None)
                arriving |= arrivals(states, name)
                values = {v for v in arriving if v is not None}
                if None in arriving or len(values) != 1 or "{% $a %}" in values:
                    assert "a" not in found[name] or len(values) == 1
                else:
                    assert found[name] == {"a": values.pop()}


def arrivals(states: dict, name: str) -> set[object]:
    """What a holds on each path of up to six transitions into a state, None
    where nothing assigned it."""
    found = set()
    pending: list[tuple[str, object, int]] = [("x", None, 0)]
    while pending:
        at, held, length = pending.pop()
        if at == name and length:
            found.add(held)
        if length < 6:
            rule = states[at]["Choices"][0]
            on_rule = rule.get("Assign", {}).get("a", held)
            on_default = states[at].get("Assign", {}).get("a", held)
            pending.append((rule["Next"], on_rule, length + 1))
            pending.append((states[at]["Default"], on_default, length + 1))
    return found


LITERALS = {
    "'a'": "a",
    "'say \"x\"'": 'say "x"',
    '"it\'s"': "it's",
    "'\\n\\\\é'": "\n\\é",
    "1": 1,
    "-2.5": -2.5,
    "1e3": 1000.0,
    "true": True,
    "false": False,
    "null": None,
}


def test_a_literal_is_the_value_jsonata_gives_it():
    for code, value in LITERALS.items():
        assert json_literal(code) == value
        assert testing.evaluate(code, {}, {}) == value


def test_two_values_are_the_same_where_jsonata_says_they_are_equal():
    for one, other in itertools.product([*SCALARS, 1.0, "1"], repeat=2):
        assert same(one, other) == testing.evaluate(
            "$a = $b", {"a": one, "b": other}, {}
        )


COMPARED = [f"$x {o} {v}" for o in ("=", "!=", "<", "<=", ">", ">=") for v in LITERALS]
NONE = ["$not($exists($x) and $x != null)", "$exists($x) and $x != null"]


def test_a_test_of_a_known_value_is_what_jsonata_gives():
    values = [None, True, 0, 1, 2.5, "a", "it's"]
    for code, value in itertools.product([*COMPARED, *NONE], values):
        for condition in ["{% " + code + " %}", expression(code)]:
            found = compiler.test(condition, {"x": value})
            try:
                given = testing.evaluate(code, {"x": value}, {})
            except testing.Failure:
                given = None
            # One it does not decide is left to the Choice; one it does is
            # what the Choice would find.
            assert found is None or found is given
            if code in NONE or " = " in code or "!=" in code:
                assert found is given
            assert compiler.test(condition, {"y": value}) is None
    for other in ["$x", "$x > $y", "$x > 1 and $x < 2", "$f($x) = 1"]:
        assert compiler.test("{% " + other + " %}", {"x": 1, "y": 1}) is None
    assert compiler.test(True, {"x": 1}) is None


def test_a_choice_is_decided_by_its_first_test_that_holds():
    rules = {"$x = 1": 1, "$x = 2": 2, "$x > 0": None, "$y = 1": "unknown"}
    for codes, value in itertools.product(itertools.permutations(rules, 2), [0, 1, 2]):
        choice = {
            "Choices": [
                {"Condition": "{% " + code + " %}", "Next": code} for code in codes
            ],
            "Default": "default",
        }
        found = decide(choice, {"x": value})
        expected: object = ("default", choice)
        for code, rule in zip(codes, choice["Choices"], strict=True):
            if code == "$y = 1":
                expected = None
                break
            if {"$x = 1": value == 1, "$x = 2": value == 2, "$x > 0": value > 0}[code]:
                expected = (code, rule)
                break
        assert found == expected


def test_each_exit_knows_what_is_assigned_on_its_way():
    rule = {"Next": "r", "Assign": {"a": 1}}
    plain = {"Next": "p"}
    for kind, key in [("Choice", "Choices"), ("Task", "Catch")]:
        own = "Default" if kind == "Choice" else "Next"
        state = {"Type": kind, key: [rule, plain], "Assign": {"a": 2}, own: "o"}
        found = {
            holder[k]: known for holder, k, known in exits(state, {"a": 0, "b": 0})
        }
        assert found == {
            "r": {"a": 1, "b": 0},
            "p": {"a": 0, "b": 0},
            "o": {"a": 2, "b": 0},
        }


def test_a_written_test_is_its_value():
    codes = {"1 = 1": True, "2 < 1": False, "true and false": False, "1": None}
    codes |= {"$x = 1": None, "$random() < 2": None, "'a' = 'a'": None}
    for code, value in codes.items():
        for around in [str, expression]:
            written = "{% " + code + " %}" if around is str else around(code)
            found = written_test(written)
            assert found is value or (code == "'a' = 'a'" and found in {None, True})
    assert written_test(True) is True
    assert written_test(False) is False
    assert written_test("text") is None


def test_later_assignments_come_later():
    keys = ["a", "b", "c"]
    for one, other in itertools.product(
        [p for n in range(4) for p in itertools.permutations(keys, n)], repeat=2
    ):
        first, second = dict.fromkeys(one, 1), dict.fromkeys(other, 2)
        found = then(first, second)
        assert found == first | second
        assert list(found) == [*(k for k in one if k not in other), *other]


def test_the_scalars_of_a_value_are_found_in_order():
    for one, other in itertools.product(SCALARS, repeat=2):
        assert leaves(one) == [one]
        assert leaves([one, {"k": [other], "l": {}}]) == [one, other]


def test_the_texts_of_a_value_are_found_in_order():
    for one, other in itertools.product(SCALARS, repeat=2):
        texts = [value for value in (one, other) if isinstance(value, str)]
        assert list(strings([one, {"$k": [other]}])) == texts
    assert list(strings(expression("$x"))) == ["{% $x %}"]


def test_the_code_of_a_template_gives_what_the_template_does():
    parts = [*SCALARS, "{% $x %}", expression("$x + 1")]
    for one, other in itertools.product(parts, repeat=2):
        for template in [one, [one, other], {"k": one, 'a "b"': [other]}]:
            plain = emitted(template)
            code = template_code(template)
            expected = testing.value(plain, {"x": 1}, {})
            assert testing.evaluate(code, {"x": 1}, {}) == expected


def test_a_value_written_out_reads_as_the_value():
    for one, other in itertools.product(SCALARS, repeat=2):
        for template in [one, [one, other], {"k": one, "l": [[other]]}]:
            found = written_value(template)
            assert testing.evaluate(found.code, {}, {}) == template
            assert found.template == template
    value = expression("$x")
    assert written_value(value) is value


ONE = ["$x", "$f($x)", "$x.a", "($x)", "'a'", "$count($x)", "($v := 1; $v)"]
ONE += ["('(' & $a)"]
SEVERAL = ["$x + 1", "$x ? 1 : 2", "-1", "($a) + ($b)", "$x = 1 and $y"]


def test_code_is_grouped_where_it_is_more_than_one_operand():
    for code in ONE:
        assert grouped(code) == code
    for code in SEVERAL:
        assert grouped(code) == f"({code})"


def test_two_tests_hold_where_both_do():
    codes = ["$x > 1", "$x < 3", "$y = 1", "$x > 2 or $y = 1", "$x > 0 ? true : false"]
    templates = [*("{% " + code + " %}" for code in codes), True, False]
    bindings = [{"x": x, "y": y} for x in range(5) for y in range(3)]
    for (one, other), follows in itertools.product(
        itertools.product(templates, repeat=2), [False, True]
    ):
        found = emitted(both(one, other, first_follows=follows))
        for variables in bindings:
            first, second, whole = (
                testing.value(t, variables, {}) for t in (one, other, found)
            )
            assert whole is (first and second)


def test_a_sum_of_whole_numbers_is_written_as_its_value():
    whole = [0, 1, -1, 12]
    for a, b in itertools.product(whole, repeat=2):
        for name, value in {"+": a + b, "-": a - b, "*": a * b}.items():
            text = "{% " + f"{a} {name} {b}" + " %}"
            assert emitted(written_sum(text)) == value
            assert emitted(written_sum(expression(text[3:-3]))) == value
    for other in ["{% $x + 1 %}", "{% 1 + 1 + 1 %}", "{% 1 / 1 %}", "1 + 1", 2, [1]]:
        assert written_sum(other) is other


def test_values_are_read_in_place_all_at_once():
    """Each reads the variables from before the state, so a is not read again
    in what is put in the place of b."""
    before = {"a": 2, "b": 5, "l": [1, 2]}
    values = {
        "a": expression("$b + 1", frozenset({"b"}), ADD),
        "b": expression("$a", frozenset({"a"})),
        "l": expression("[$a, $b]", frozenset({"a", "b"})),
    }
    after = {"a": 6, "b": 2, "l": [2, 5]}
    templates = ["{% $a %}", "{% $a + $b %}", "{% $a * $a - $b %}", "{% [$l] %}"]
    templates += ["{% $count($l) + $a + $a %}", "{% $c & $a %}", 3]
    for one, other in itertools.product(templates, repeat=2):
        for template in [one, [one, {"k": other}]]:
            for given in [template, from_asl(template)]:
                found = emitted(read_through(given, values))
                assert testing.value(found, {**before, "c": "x"}, {}) == testing.value(
                    template, {**after, "c": "x"}, {}
                )


def test_code_put_in_place_gives_what_the_variables_gave():
    values = {"x": "$y + 1", "l": "[$y, 2]"}
    bindings = {"y": 3}
    read = {**bindings, "x": 4, "l": [3, 2]}
    for code in ["$x", "$x * 2", "[$l]", "$count($l)", "[$x, 1]", "$l[0]", "$x & '$x'"]:
        found = put_in_place(code, values, lambda name: f"({values[name]})")
        assert testing.evaluate(found, bindings, {}) == testing.evaluate(code, read, {})


def test_an_assign_goes_right_before_the_transition():
    fields = {"Type": "Pass", "Comment": "c", "Next": "x", "End": True}
    for keys in itertools.permutations(fields, 3):
        for key in ["Next", "End"]:
            if key in keys:
                holder: dict[str, object] = {k: fields[k] for k in keys}
                values: dict[str, object] = {"a": 1}
                assign_before(holder, key, values)
                order = list(holder)
                assert order.index("Assign") == order.index(key) - 1
                assert [k for k in order if k != "Assign"] == list(keys)
                again: dict[str, object] = {"b": 2}
                assign_before(holder, key, again)
                assert holder["Assign"] is again and list(holder) == order


def located(*spans: str) -> str:
    return PREFIX + json.dumps({"path": "app.py", "spans": list(spans)})


COMMENTS = [None, "one", "two\nlines", located("1"), "one\n" + located("2", "1"), ""]


def test_a_comment_is_split_into_its_text_and_its_location():
    for comment in COMMENTS:
        text, line = split_comment(comment)
        assert (line is not None) == (PREFIX in (comment or ""))
        assert "\n".join(part for part in (text, line) if part) == (comment or "")


def test_joined_comments_keep_each_text_and_each_span_once():
    for first, second in itertools.product(COMMENTS, repeat=2):
        found = joined_comments(first, second)
        texts, spans = [], []
        for comment in [first, second]:
            for line in (comment or "").split("\n"):
                if line.startswith(PREFIX):
                    new = json.loads(line.removeprefix(PREFIX))["spans"]
                    spans += [span for span in new if span not in spans]
                elif line:
                    texts.append(line)
        lines = [*texts, *([located(*spans)] if spans else [])]
        assert found == ("\n".join(lines) or None)


def test_a_rule_takes_another_comment_before_or_after_its_own():
    for own, other in itertools.product([None, "own"], [None, "other"]):
        rule: dict[str, object] = {"Next": "x"} | ({"Comment": own} if own else {})
        given = dict(rule)
        for after in [False, True]:
            order = [own, other] if after else [other, own]
            joined = "\n".join(text for text in order if text)
            expected = {**rule, "Comment": joined} if other else rule
            assert commented_with(rule, other, after) == expected
        assert rule == given


def test_a_comment_goes_right_after_the_type():
    for keys in itertools.permutations(["Type", "Comment", "Next"]):
        for size in range(4):
            state: dict[str, object] = dict.fromkeys(keys[:size], "x")
            others = [key for key in keys[:size] if key == "Next"]
            found = commented(state, "new")
            assert found is state
            kind = ["Type"] if "Type" in keys[:size] else []
            assert list(state) == [*kind, "Comment", *others]
            assert state["Comment"] == "new"


def test_a_state_that_is_another_s_equal_is_that_state():
    bodies = [
        {"Type": "Succeed", "Output": 1},
        {"Output": 1, "Type": "Succeed"},
        {"Type": "Succeed", "Output": 2},
        {"Type": "Succeed", "Output": 1, "Comment": "c"},
    ]
    for picked in itertools.product(range(len(bodies)), repeat=3):
        states = {f"s{i}": copy.deepcopy(bodies[at]) for i, at in enumerate(picked)}
        # The first two are equal.
        kinds = [0 if at == 1 else at for at in picked]
        expected = {
            f"s{i}": f"s{kinds.index(kind)}"
            for i, kind in enumerate(kinds)
            if kinds.index(kind) < i
        }
        given = copy.deepcopy(states)
        assert same_states(states) == expected
        assert states == given


def test_states_that_read_their_name_are_not_shared():
    for code, same_name in itertools.product(
        ["$states.context.State.Name", "$a"], [False, True]
    ):
        states: dict[str, object] = {
            name: {"Type": "Succeed", "Output": "{% " + code + " %}"}
            for name in ["one", "other"]
        }
        states["start"] = {
            "Type": "Choice",
            "Choices": [{"Condition": "{% $b %}", "Next": "one"}],
            "Default": "one" if same_name else "other",
        }
        definition: dict[str, object] = {"StartAt": "start", "States": states}
        share_states(definition)
        assert ("other" in states) == (code != "$a")


def test_a_shared_state_has_its_text_once_and_the_spans_of_both():
    for text, spans, others in itertools.product(
        [None, "one", "two\nlines"], [["1"], ["1", "2"]], [["1"], ["3", "2"]]
    ):
        first, second = (
            "\n".join([*([text] if text else []), located(*held)])
            for held in (spans, others)
        )
        joined = [*spans, *(span for span in others if span not in spans)]
        expected = [*([text] if text else []), located(*joined)]
        assert shared_comment(first, second) == "\n".join(expected)
        assert shared_comment(text, text) == text


def test_the_changed_states_are_those_that_differ_come_or_go():
    bodies: list[object] = [None, {"Type": "Pass"}, {"Type": "Succeed"}]
    for before, after in itertools.product(
        itertools.product(bodies, repeat=2), repeat=2
    ):
        one = {n: b for n, b in zip("ab", before, strict=True) if b}
        other = {n: b for n, b in zip("ab", after, strict=True) if b}
        found = " ".join(changed_states(one, other))
        for name in "ab":
            assert (f"{name}:" in found or f"{name} " in f"{found} ") == (
                one.get(name) != other.get(name)
            )


def test_a_definition_reads_in_and_is_written_out_as_it_was():
    for seed in range(100):
        definition = machine(seed)
        given = copy.deepcopy(definition)
        read = from_asl(definition)
        assert emitted(read) == definition == given


def test_what_is_read_in_holds_no_text_of_an_expression():
    for seed in range(50):
        definition = machine(seed)
        read = from_asl(definition)
        assert loose_expressions(read) == []
        text = json.dumps(definition)
        assert len(loose_expressions(definition)) == text.count("{%")


def test_emitted_writes_each_expression_as_its_template():
    for code in ["$a", "$a + 1"]:
        value: Expr = expression(code)
        held = {"x": [value, 1], "y": {"z": value}}
        text = "{% " + code + " %}"
        assert emitted(held) == {"x": [text, 1], "y": {"z": text}}


def test_a_choice_taken_in_goes_where_the_two_went():
    """A Choice whose rule or Default leads to another, for inputs with each
    of x, y and stop there or not: the same way, or the same error."""
    tests = ["x > 0", "x > 1", "y > 0", "x < 2", "stop = true"]
    inputs = [
        {k: v for k, v in {"x": x, "y": y, "stop": s}.items() if v is not None}
        for x, y, s in itertools.product([None, 0, 1, 2], [None, 0, 1], [None, True])
    ]
    fields: list[dict[str, object]] = [{}, {"Assign": {"n": 1}}, {"Comment": "why"}]
    for (outer, inner), to_rule, own, again in itertools.product(
        itertools.permutations(tests, 2), [True, False], fields, ["yes", "inner"]
    ):
        ways = ("inner", "no") if to_rule else ("yes", "inner")
        if again == "inner" and inner != "y > 0":
            continue
        states = {
            "test": {
                "Type": "Choice",
                "Choices": [
                    {"Condition": f"{{% {INPUT}.{outer} %}}", **own, "Next": ways[0]}
                ],
                "Default": ways[1],
            },
            "inner": {
                "Type": "Choice",
                "Choices": [{"Condition": f"{{% {INPUT}.{inner} %}}", "Next": again}],
                "Default": "no",
            },
            "yes": {"Type": "Succeed", "Output": "yes"},
            "no": {"Type": "Succeed", "Output": "no"},
        }
        if "yes" not in (*ways, again):
            del states["yes"]
        definition = {"QueryLanguage": "JSONata", "StartAt": "test", "States": states}
        read = from_asl(definition)
        assert isinstance(read, dict)
        take_in_choices(read, Rounds())
        after = emitted(read)
        assert isinstance(after, dict)
        for given in inputs:
            # One that turns in the second Choice for good is not run.
            if again == "inner" and given.get("y", 0) > 0:
                continue
            before = testing.run(definition, given)
            # Joined with the first test, one that is undefined reads as
            # false, where it fails a Choice whose whole test it is.
            if before.error is not None and before.states[-1] == "inner":
                continue
            found = testing.run(after, given)
            assert found.error == before.error, (states, after, given)
            if before.error is None:
                assert found.output == before.output, (states, after, given)
