"""The bytes the CLI writes for a definition."""

import itertools
import json

from sfnx.cli import document

TEXTS = ["", "a", "日本語 é 🧾", 'a "b" \\ \n\t\x01\u2028', "{% $x %}", "\ud7ff"]
LEAVES = [None, True, 0, -1.5, 1e300, [], {}, *TEXTS]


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
