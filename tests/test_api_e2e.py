"""compile_source: every machine of a source by its function's name, or an
error that says where in the source it is."""

import pytest

from sfnx.compiler import CompileError, compile_source

SOURCE = """\
from sfnx import state_machine


@state_machine
def pay(input):
    return "paid"


@state_machine
def 返金(input):
    return input["日本 🧾"]{0}
"""


def test_every_machine_is_returned_under_its_name_in_the_order_written():
    compiled = compile_source(SOURCE.format(""))
    assert list(compiled) == ["pay", "返金"]
    assert compiled["pay"]["States"] == {
        "return": {"Type": "Succeed", "Output": "paid"}
    }


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("]", "app.py:11:25: unmatched ']'"),
        (" + frozenset(1)", "app.py:11:28: calling frozenset() is not supported"),
    ],
)
def test_an_error_names_the_character_an_editor_opens(written, expected):
    with pytest.raises(CompileError) as raised:
        compile_source(SOURCE.format(written), "app.py")
    assert str(raised.value).startswith(expected)
