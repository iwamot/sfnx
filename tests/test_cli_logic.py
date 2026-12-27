"""What the CLI writes for the definitions of a source, and where."""

import itertools
import json
from pathlib import Path

import pytest

from sfnx.cli_logic import document, outputs

TEXTS = ["", "a", "日本語 é 🧾", 'a "b" \\ \n\t\x01\u2028', "{% $x %}", "\ud7ff"]
LEAVES = [None, True, 0, -1.5, 1e300, [], {}, *TEXTS]


def test_each_definition_is_written_once_where_the_option_says():
    machines: list[dict[str, dict[str, object]]] = [
        {name: {"StartAt": name} for name in names}
        for names in [["a"], ["a", "b"], ["b", "a", "c"]]
    ]
    places = {None: None, "x.json": Path("x.json"), "o/X.JSON": Path("o/X.JSON")}
    for found, (option, place) in itertools.product(machines, places.items()):
        if len(found) == 1:
            assert outputs("app.py", found, option) == [(place, document(found["a"]))]
            continue
        with pytest.raises(ValueError) as raised:
            outputs("app.py", found, option)
        assert str(raised.value) == (
            f"app.py defines {len(found)} state machines ({', '.join(found)}); "
            "pass -o out/ to write one file each"
        )
    for found, option in itertools.product(machines, ["out", "out/", "a/b", "x.json/"]):
        assert outputs("app.py", found, option) == [
            (Path(option) / f"{name}.asl.json", document(definition))
            for name, definition in found.items()
        ]


def test_a_document_is_the_definition_as_json_with_its_text_as_written():
    for key, one, other in itertools.product(TEXTS, LEAVES, LEAVES):
        definition = {"States": {key: {"b": one, "a": [other, {"c": one}]}}}
        written = document(definition)
        text = written.decode()
        assert json.loads(text) == definition
        # The keys stay in their order, which a reader follows.
        assert list(json.loads(text)["States"][key]) == ["b", "a"]
        assert text.endswith("}\n") and not text.endswith("\n\n")
        for held in (key, one, other):
            if isinstance(held, str) and held.isprintable() and '"' not in held:
                assert f'"{held}"' in text
        # Each member is on a line of its own, for a diff to show.
        assert text.count("\n") == json.dumps(definition, indent=2).count("\n") + 1
