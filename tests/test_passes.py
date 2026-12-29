"""Each pass over a definition, and each function the passes are made of, over
small machines and graphs built at random or in full. A pass keeps what the
machine does: the local runner gives the same output and the same calls before
it and after it."""

import ast
import copy
import itertools
import json
from collections.abc import Iterable, Iterator
from dataclasses import replace

import pytest

from sfnx import compiler, testing
from sfnx.compiler import (
    NAMED_ASSIGNS,
    Draft,
    Pass,
    Refusal,
    Scope,
    Way,
    assign_before,
    assigned,
    assigned_on_the_way,
    assigns,
    both,
    changed_states,
    choice_ways,
    circles,
    commented,
    commented_with,
    decide,
    drop_dead_assignments,
    each_part,
    emitted,
    end_before_returns,
    ended_as_returned,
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
    leads_by,
    leaves,
    links,
    live_reads,
    loose_expressions,
    merge_choices,
    optimize,
    put_in_place,
    reached,
    reached_without,
    read_as_values,
    read_in_the_call,
    read_through,
    redirect,
    return_in_place_of_passes,
    same,
    same_states,
    scope_states,
    share_states,
    shared_comment,
    snapshot,
    split_comment,
    spread_passes,
    start_decided,
    strings,
    take_in_choices,
    template_code,
    then,
    thread_choices,
    thread_first_rounds,
    threaded,
    turned_test,
    unreachable,
    variables_read,
    way_past_choices,
    ways_out,
    with_choice_joined,
    with_choice_taken_in,
    with_default_merged,
    with_last_rule_turned,
    with_next_folded,
    with_pass_spread,
    with_way,
    without_dead,
    without_pass,
    without_unreachable,
    written_sum,
    written_test,
    written_value,
)
from sfnx.expressions import ADD, Expr, expression
from sfnx.graph import Graph
from sfnx.legality import Reject, expressions_in
from sfnx.locations import PREFIX
from sfnx.module import module
from sfnx.syntax import names_read
from tests.machines import INPUT, Picks, drafted, graphs, machine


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


def decide_start(draft: Draft) -> tuple[Draft, list[Refusal]]:
    """The start decided, as thread_choices goes on from it."""
    found = start_decided(draft.definition()) or draft.definition()
    start = found["StartAt"]
    assert isinstance(start, str)
    return replace(draft, start=start, states=scope_states(found)), []


PASSES: list[Pass] = [
    fold_constants,
    thread_choices,
    thread_first_rounds,
    drop_dead_assignments,
    fold_into_catching_tasks,
    fold_start,
    spread_passes,
    merge_choices,
    take_in_choices,
    share_states,
    return_in_place_of_passes,
    end_before_returns,
    decide_start,
]
NAMED = ["fold_constants", "thread_choices", "thread_first_rounds"]
NAMED += ["drop_dead_assignments", "fold_into_catching_tasks", "fold_start"]
NAMED += ["spread_passes", "merge_choices", "take_in_choices", "share_states"]
NAMED += ["return_in_place_of_passes", "end_before_returns", "decide_start"]


@pytest.mark.parametrize("move", PASSES, ids=NAMED)
def test_a_pass_keeps_what_a_machine_does(move):
    changed = 0
    for seed in range(400):
        definition = machine(seed)
        if move.__name__ == "decide_start":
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
        given = drafted(from_asl(definition))
        before = snapshot(given.definition())
        moved, _ = move(given)
        assert emitted(given.definition()) == before
        after = {**definition, **moved.definition()}
        assert loose_expressions(moved.definition()) == []
        after = emitted(after)
        assert isinstance(after, dict)
        changed += after != definition
        assert does(after) == does(definition), (seed, definition, after)
    assert changed > 5


@pytest.mark.parametrize(
    "move",
    [fold_constants, drop_dead_assignments, share_states, merge_choices],
    ids=["fold_constants", "drop_dead_assignments", "share_states", "merge_choices"],
)
def test_a_pass_takes_all_it_can_in_one_go(move):
    for seed in range(200):
        once, _ = move(drafted(from_asl(machine(seed))))
        again, _ = move(once)
        assert emitted(again.definition()) == emitted(once.definition())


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
        found = redirect(states, renamed)
        assert states == before
        for name, state in before.items():
            rule = state["Choices"]
            assert isinstance(rule, list)
            assert found[name] == {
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
                found = assign_before(holder, key, values)
                assert list(holder) == list(keys)
                order = list(found)
                assert order.index("Assign") == order.index(key) - 1
                assert [k for k in order if k != "Assign"] == list(keys)
                again: dict[str, object] = {"b": 2}
                other = assign_before(found, key, again)
                assert other["Assign"] is again and list(other) == order
                assert found["Assign"] is values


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
        shared, refusals = share_states(drafted({"StartAt": "start", "States": states}))
        assert ("other" in shared.states) == (code != "$a")
        assert bool(refusals) == (code != "$a")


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
        joined, _ = take_in_choices(drafted(from_asl(definition)))
        after = emitted({**definition, **joined.definition()})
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


# What the passes are made of: each gives a new state or a new Draft.


def test_a_change_is_made_to_each_part_of_a_state():
    for name, state in machine_states(range(60)):
        parts = [state, *state.get("Choices", []), *state.get("Catch", [])]
        before = copy.deepcopy(state)
        seen = []

        def mark(part: dict[str, object], i: int, seen: list = seen) -> dict:
            seen.append(i)
            return {**part, "seen": i}

        found = each_part(state, mark)
        assert state == before, name
        assert sorted(seen) == list(range(len(parts)))
        others = [*found.get("Choices", []), *found.get("Catch", [])]
        assert [p["seen"] for p in [found, *others]] == list(range(len(parts)))
        assert each_part(state, lambda part, _: part) == state


def test_a_transition_went_past_nothing_that_is_not_noted():
    draft = Draft("a", {}, passed={("a", 1): frozenset({"b"})})
    for name, i in itertools.product("ab", range(3)):
        assert draft.past(name, i) == ({"b"} if (name, i) == ("a", 1) else set())


def test_a_draft_is_written_out_as_its_start_and_its_states():
    for seed in range(20):
        read = machine(seed)
        found = drafted(read).definition()
        assert found == {"StartAt": read["StartAt"], "States": read["States"]}


def machine_states(seeds: Iterable[int]) -> Iterator[tuple[str, dict]]:
    for seed in seeds:
        states = machine(seed)["States"]
        assert isinstance(states, dict)
        yield from states.items()


def test_a_state_without_its_dead_assignments_does_the_same():
    dropped = 0
    for seed in range(150):
        definition = machine(seed)
        read = drafted(from_asl(definition))
        live = live_reads(read.states)
        states = {n: without_dead(state, live) for n, state in read.states.items()}
        after = emitted({**definition, "States": states})
        assert isinstance(after, dict)
        assert does(after) == does(definition)
        dropped += after != definition
        # What is left was read somewhere.
        used = {n for c in expressions_in(read.states) for n in names_read(c)}
        for state in states.values():
            for part in holders_of(state):
                assert "Assign" not in part or part["Assign"]
                assert assigns(part).keys() <= used
    assert dropped > 5


def test_what_a_named_assignment_assigns_is_not_dead():
    for named in [[], ["a"], ["b"], ["a", "b"]]:
        state: dict[str, object] = {"Type": "Pass", "Assign": {"a": 1, "b": 2}}
        state |= {"Next": "x", NAMED_ASSIGNS: named}
        found = without_dead(state, {"x": set()})
        assert list(assigns(found)) == named


def test_the_ways_to_a_pass_that_goes_lead_on():
    for seed in range(60):
        definition = drafted(machine(seed))
        for name in definition.states:
            # A Pass on every way to the state, whose comment it takes.
            added = replace(
                definition,
                start="gone" if definition.start == name else definition.start,
                states={
                    **redirect(definition.states, {name: "gone"}),
                    "gone": {"Type": "Pass", "Comment": "why", "Next": name},
                },
            )
            found = without_pass(added, "gone")
            assert found.start == definition.start
            assert found.states == {
                **definition.states,
                name: {**definition.states[name], "Comment": "why"},
            }


def test_a_comment_goes_with_the_pass_where_another_way_misses_it():
    for ways in itertools.product(["gone", "end"], repeat=2):
        states: dict[str, dict[str, object]] = {
            "test": {
                "Type": "Choice",
                "Choices": [{"Condition": "{% $a %}", "Next": ways[0]}],
                "Default": ways[1],
            },
            "gone": {"Type": "Pass", "Comment": "why", "Next": "end"},
            "end": {"Type": "Succeed"},
        }
        found = without_pass(Draft("test", states), "gone")
        assert ("Comment" in found.states["end"]) == (ways == ("gone", "gone"))


def test_two_choices_as_one_test_what_the_two_did():
    owns: list[dict[str, object]] = [{}, {"Assign": {"own": 1}}]
    tests = ["n > 0", "n > 1", "n = 2"]
    for one, other, own, later, size in itertools.product(
        tests, tests, owns, [{}, {"Assign": {"own": 2}}], [1, 2]
    ):
        given = {"Type": "Pass", "Assign": {"own": 0}, "Next": "first"}
        rule = {"Condition": f"{{% {INPUT}.{one} %}}", "Next": "yes"}
        inner = {"Condition": f"{{% {INPUT}.{other} %}}", **later, "Next": "no"}
        states = {
            "start": given,
            "first": {
                "Type": "Choice",
                "Choices": [rule] * size,
                **own,
                "Default": "second",
            },
            "second": {
                "Type": "Choice",
                "Choices": [inner],
                **later,
                "Default": "yes",
            },
            "yes": {"Type": "Succeed", "Output": ["yes", "{% $own %}"]},
            "no": {"Type": "Succeed", "Output": ["no", "{% $own %}"]},
        }
        definition = {"QueryLanguage": "JSONata", "StartAt": "start", "States": states}
        passed = {("second", 1): frozenset({"x"}), ("first", 1): frozenset({"y"})}
        draft = replace(drafted(definition), passed=passed)
        found = with_default_merged(draft, "first")
        assert "second" not in found.states
        assert does({**definition, **found.definition()}) == does(definition)
        # Each rule still went past what it did.
        assert found.passed["first", 1] == {"y"}
        assert found.passed["first", size + 1] == {"x"}


def test_each_way_into_a_pass_that_is_spread_holds_what_it_is_given():
    spread = 0
    for seed in range(100):
        given = drafted(machine(seed))
        for name, state in given.states.items():
            if state["Type"] != "Pass" or name == given.start:
                continue
            spread += 1
            held: dict[tuple[str, int], dict[str, object]] = {
                (owner, i): {"way": f"{owner}{i}"}
                for owner, source in given.states.items()
                for i, part in enumerate(holders_of(source))
                if name in (part.get("Next"), part.get("Default"))
            }
            found = with_pass_spread(given, name, held)
            assert found.states.keys() == given.states.keys() - {name}
            for owner, after in found.states.items():
                parts = zip(
                    holders_of(given.states[owner]), holders_of(after), strict=True
                )
                for i, (old, new) in enumerate(parts):
                    if (owner, i) in held:
                        key = "Next" if "Next" in old else "Default"
                        assert new[key] == state["Next"]
                        assert new["Assign"] == held[owner, i]
                    elif i:
                        assert new == old
    assert spread > 20


def test_a_state_that_returns_itself_does_what_the_two_did():
    task = {"Type": "Task", "Resource": "arn:aws:states:::lambda:invoke"}
    task |= {"Arguments": {"x": "{% " + INPUT + ".n %}"}}
    wait = {"Type": "Wait", "Seconds": 1}
    outputs = [1, "{% $a %}", {"k": "{% $a + 1 %}"}, "{% $b %}"]
    for first, output, assign in itertools.product(
        [task, wait], outputs, [{}, {"Assign": {"a": 5}}]
    ):
        state = {**first, **assign, "Next": "end"}
        states = {
            "start": {"Type": "Pass", "Assign": {"a": 1, "b": 2}, "Next": "it"},
            "it": state,
            "end": {"Type": "Succeed", "Comment": "why", "Output": output},
        }
        definition = {"QueryLanguage": "JSONata", "StartAt": "start", "States": states}
        read = drafted(from_asl(definition))
        found = ended_as_returned(read.states["it"], read.states["end"])
        assert isinstance(found, dict)
        assert found["End"] is True and "Next" not in found
        assert found["Comment"] == "why"
        whole = {"start": states["start"], "it": emitted(found)}
        after = {**definition, "States": whole}
        assert does(after) == does(definition)


def test_a_return_that_reads_its_state_is_not_moved():
    succeed = {"Type": "Succeed", "Output": "{% $states.context.State.Name %}"}
    for kind in ["Task", "Wait"]:
        read = from_asl(succeed)
        assert isinstance(read, dict)
        found = ended_as_returned({"Type": kind, "Next": "end"}, read)
        assert isinstance(found, Refusal)


def after_move(definition: dict, draft: Draft) -> dict:
    """The definition with the states of the draft, those left alone gone."""
    left = without_unreachable(draft)
    after = emitted({**definition, **left.definition()})
    assert isinstance(after, dict)
    return after


def test_a_state_folded_into_the_call_before_it_does_the_same():
    folded = 0
    for seed in range(400):
        definition = machine(seed)
        draft = drafted(from_asl(definition))
        led = leading(draft.states)
        for name, state in draft.states.items():
            moved = read_in_the_call(draft, name, led)
            if not isinstance(moved, dict):
                continue
            folded += 1
            assert state["Type"] == "Task" and "Catch" in state
            found = with_next_folded(draft, name, moved)
            assert does(after_move(definition, found)) == does(definition)
    assert folded > 5


def test_a_state_a_catch_does_not_hold_is_not_folded_into_the_call():
    clauses: list[list] = [[], []]
    for error, retried, same_try, value in itertools.product(
        ["States.ALL", "Declined"], [False, True], [False, True], [1, "{% $b.c %}"]
    ):
        task = {
            "Type": "Task",
            "Catch": [{"ErrorEquals": [error], "Next": "caught"}],
            "Next": "pass",
        }
        if retried:
            task["Retry"] = [{"ErrorEquals": ["States.ALL"]}]
        states = {
            "task": task,
            "pass": {"Type": "Pass", "Assign": {"a": value}, "Next": "end"},
            "caught": {"Type": "Succeed"},
            "end": {"Type": "Succeed"},
        }
        draft = replace(
            drafted(from_asl({"StartAt": "task", "States": states})),
            enclosing={
                "task": (clauses[0],),
                "pass": (clauses[0 if same_try else 1],),
            },
        )
        found = read_in_the_call(draft, "task", leading(draft.states))
        escapes = value != 1 and error == "States.ALL" and not same_try
        assert isinstance(found, Reject) == (escapes or retried)


def test_a_transition_past_the_choices_it_decides_does_the_same():
    past = 0
    for seed, first_rounds in itertools.product(range(300), [False, True]):
        definition = machine(seed)
        draft = drafted(from_asl(definition))
        arriving = known_values(draft.definition())
        for name, state in draft.states.items():
            parts = [*holders_of(state)[1:], state]
            for holder, key, known in exits(state, arriving[name]):
                i = (parts.index(holder) + 1) % len(parts)
                way, _ = way_past_choices(draft, name, i, known, first_rounds)
                found = with_way(draft, name, i, way)
                if way.target == holder[key] and not way.taken:
                    assert found.states == draft.states
                    continue
                past += 1
                assert holders_of(found.states[name])[i][key] == way.target
                assert does(after_move(definition, found)) == does(definition)
                # A first round is taken once, and noted only then.
                assert first_rounds or not found.passed
                again, _ = way_past_choices(found, name, i, known, first_rounds)
                if way.target == holder[key]:
                    assert not again.taken
    assert past > 20


def test_what_a_rule_assigns_is_assigned_on_the_way_as_it_would_be():
    values: list[object] = [1, "{% $x + 1 %}", "{% $y %}", "{% $states.input.x %}"]
    task = {"Type": "Task", "Catch": [{"ErrorEquals": ["States.ALL"], "Next": "c"}]}
    for value, own, owner, once in itertools.product(
        values, [{}, {"x": 5}, {"x": "{% $z %}"}], [None, task], [False, True]
    ):
        assign, current = from_asl({"a": value}), from_asl(own)
        assert isinstance(assign, dict) and isinstance(current, dict)
        found = assigned_on_the_way(owner, current, assign, once)
        if "states" in str(value) or (owner and value != 1):
            assert isinstance(found, Refusal)
        elif "$x" in str(value) and own:
            assert isinstance(found, dict) == once
        else:
            assert found is assign
        if isinstance(found, dict):
            before = {"x": 2, "y": 3, "z": 4}
            then_ = {**before, **testing.value(own, before, {})}
            assert testing.value(emitted(found), before, {}) == testing.value(
                {"a": value}, then_, {}
            )


def test_a_way_is_written_into_its_transition_alone():
    way = Way("end0", {"a": 9}, ("s0",), "why", frozenset({"s0"}))
    for seed in range(60):
        draft = drafted(machine(seed))
        for name, state in draft.states.items():
            for i, holder in enumerate(holders_of(state)):
                if leads_by(holder) not in holder:
                    continue
                found = with_way(draft, name, i, way)
                assert found.passed == {(name, i): {"s0"}}
                parts = holders_of(found.states[name])
                assert parts[i][leads_by(holder)] == "end0"
                assert assigns(parts[i]) == {**assigns(holder), "a": 9}
                assert parts[i]["Comment"] == "why"
                for j, old in enumerate(holders_of(state)):
                    assert j in (0, i) or parts[j] == old


def test_a_part_leads_on_by_the_key_it_has():
    assert leads_by({"Next": "x"}) == "Next"
    assert leads_by({"Choices": [], "Default": "x"}) == "Default"


def test_the_variables_read_are_those_of_every_expression():
    parts = {"$a": {"a"}, "$b + $c": {"b", "c"}, "1": set()}
    for one, other in itertools.product(parts, repeat=2):
        node = {"k": f"{{% {one} %}}", "l": [f"{{% {other} %}}", "$d"]}
        assert variables_read(node) == parts[one] | parts[other]


def test_the_states_left_are_those_a_path_leads_to():
    for states in graphs():
        for start in states:
            found = without_unreachable(Draft(start, states))
            assert found.start == start
            assert found.states.keys() == walks(states, start)


def test_each_transition_of_each_choice_is_a_way_once():
    for seed in range(60):
        states = drafted(machine(seed)).states
        found = list(choice_ways(states))
        assert len(set(found)) == len(found)
        assert {
            holders_of(states[name])[i][leads_by(holders_of(states[name])[i])]
            for name, i in found
        } == {
            target
            for state in states.values()
            if state["Type"] == "Choice"
            for _, _, target in links(state)
        }


def test_a_choice_joined_with_the_next_does_what_the_two_did():
    joined = taken_in = 0
    for seed in range(300):
        definition = machine(seed)
        draft = drafted(from_asl(definition))
        for name, i in choice_ways(draft.states):
            found = with_choice_joined(draft, name, i)
            if not isinstance(found, Draft):
                continue
            joined += 1
            assert does(after_move(definition, found)) == does(definition)
            # Taking the second in, as for a transition that is not turned.
            way = holders_of(draft.states[name])[i]
            target = way[leads_by(way)]
            assert isinstance(target, str)
            read = read_as_values(draft.states[target], assigns(way))
            assert not isinstance(read, Reject)
            whole = with_choice_taken_in(draft, name, i, *read)
            taken_in += 1
            assert does(after_move(definition, whole)) == does(definition)
            size = len(holders_of(draft.states[name])) + len(read[0])
            assert len(holders_of(whole.states[name])) == size
    assert joined > 20 and taken_in > 20


def test_what_the_two_went_past_is_what_each_way_out_did():
    states: dict[str, dict[str, object]] = {
        "one": {
            "Type": "Choice",
            "Choices": [
                {"Condition": "{% $a %}", "Next": "end"},
                {"Condition": "{% $b %}", "Next": "two"},
                {"Condition": "{% $c %}", "Next": "end"},
            ],
            "Default": "two",
        },
        "two": {
            "Type": "Choice",
            "Choices": [{"Condition": "{% $d %}", "Next": "end"}],
            "Default": "end",
        },
        "end": {"Type": "Succeed"},
    }
    passed = {(n, i): frozenset({f"{n}{i}"}) for n in ["one", "two"] for i in range(4)}
    draft = replace(
        drafted(from_asl({"StartAt": "one", "States": states})), passed=passed
    )
    expected = {
        2: [{"one0"}, {"one1"}, {"one2", "two1"}, {"one2", "two0"}, {"one3"}],
        0: [{"one0", "two0"}, {"one1"}, {"one2"}, {"one3"}, {"one0", "two1"}],
    }
    for i, sets in expected.items():
        found = with_choice_joined(draft, "one", i)
        assert isinstance(found, Draft)
        assert [found.past("one", j) for j in range(5)] == sets


def turning(rule: dict[str, object], first: dict[str, object], inner: str) -> dict:
    x = f"{INPUT}.n"
    return {
        "QueryLanguage": "JSONata",
        "StartAt": "one",
        "States": {
            "one": {
                "Type": "Choice",
                "Choices": [{"Condition": f"{{% {x} > 1 %}}", **rule, "Next": "two"}],
                **first,
                "Default": "no",
            },
            "two": {
                "Type": "Choice",
                "Choices": [{"Condition": f"{{% {inner} %}}", "Next": "yes"}],
                "Default": "maybe",
            },
            **{n: {"Type": "Succeed", "Output": n} for n in ["yes", "no", "maybe"]},
        },
    }


def test_a_last_rule_is_turned_where_its_exit_can_go_first():
    x = f"{INPUT}.n"
    for rule, first, inner in itertools.product(
        [{}, {"Comment": "why"}, {"Assign": {"a": 1}}],
        [{}, {"Assign": {"b": 1}}],
        [f"{x} > 2", f"{x} != 2"],
    ):
        definition = turning(rule, first, inner)
        draft = drafted(from_asl(definition))
        later = [f"{{% {inner} %}}"]
        assert turned_test(draft, "one", 0, later) is None
        found = turned_test(draft, "one", 1, later)
        # A bound on the same path is one comparison with the first already.
        turns = not rule and not first and "!=" in inner
        assert (found is not None) == turns
        if found is not None:
            for n in range(4):
                states = {"context": {"Execution": {"Input": {"n": n}}}}
                assert testing.value(emitted(found), {}, states) is (n <= 1)


def test_a_turned_rule_does_the_same():
    definition = turning({}, {}, f"{INPUT}.n != 2")
    draft = replace(
        drafted(from_asl(definition)),
        passed={("one", 0): frozenset({"x"}), ("one", 1): frozenset({"y"})},
    )
    found = with_last_rule_turned(draft, "one", f"{{% {INPUT}.n <= 1 %}}")
    assert does(after_move(definition, found)) == does(definition)
    assert (found.past("one", 0), found.past("one", 1)) == ({"y"}, {"x"})


@pytest.mark.parametrize("first_rounds", [False, True])
def test_transitions_go_past_every_choice_known_on_the_way(first_rounds):
    """The machine does the same, no state is left that nothing leads to, and
    there is nothing more to go past."""
    changed = 0
    for seed in range(200):
        definition = machine(seed)
        given = drafted(from_asl(definition))
        before = snapshot(given.definition())
        found, _ = threaded(given, first_rounds)
        assert emitted(given.definition()) == before
        after = emitted(found.definition())
        assert isinstance(after, dict)
        assert does({**definition, **after}) == does(definition), seed
        assert unreachable(after) == []
        assert emitted(threaded(found, first_rounds)[0].definition()) == after
        changed += after != emitted(given.definition())
    assert changed > 5


def test_an_optimized_machine_does_the_same_and_has_nothing_left_to_rewrite():
    changed = 0
    for seed in range(120):
        definition = machine(seed)
        given = from_asl(definition)
        assert isinstance(given, dict)
        before = snapshot(given)
        read = module(ast.parse(""), "")
        scope = Scope(Graph(), {}, read, set(), set(), set(), set(), set())
        scope.enclosing = dict.fromkeys(definition["States"], ())
        for scope.checking in [False, True]:
            found = optimize(given, scope)
            assert snapshot(given) == before
            after = emitted(found)
            assert isinstance(after, dict)
            assert does({**definition, **after}) == does(definition), seed
            assert unreachable(after) == []
            assert len(after["States"]) <= len(definition["States"])
            changed += after["States"] != definition["States"]
            if "again" in definition["States"]:
                # Each time a machine is optimized takes one round of a loop.
                continue
            scope.enclosing |= dict.fromkeys(after["States"], ())
            assert emitted(optimize(from_asl(after), scope)) == after, seed
    assert changed > 5
