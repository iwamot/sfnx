"""What the README and the guides of docs/ show, run as a reader would run it."""

import re
from pathlib import Path

from sfnx.cli import main
from sfnx.compiler import compile_source
from sfnx.testing import Call, Failure, run

ROOT = Path(__file__).parent.parent


def test_the_readme_shows_the_example_and_its_whole_definition(capsys):
    """The whole definition is one JSON block, and the excerpt above it is
    a piece of that definition, so neither can drift from the compiler."""
    readme = (ROOT / "README.md").read_text()
    example = ROOT / "examples" / "orders.py"
    assert f"```python\n{example.read_text()}```" in readme
    assert main(["compile", str(example)]) == 0
    definition = capsys.readouterr().out
    blocks = re.findall(r"```json\n(.*?)```", readme, re.DOTALL)
    assert definition in blocks
    assert all(block in definition for block in blocks)


def test_the_deployment_guide_shows_what_the_compiler_writes(capsys, monkeypatch):
    monkeypatch.chdir(ROOT)
    guide = (ROOT / "docs" / "deployment.md").read_text()
    assert main(["compile", "examples/orders.py", "--source-locations"]) == 0
    written = capsys.readouterr().out
    shown = re.findall(r"^ *\"Comment\": \"sfnx-source: .*$", guide, re.MULTILINE)
    assert shown
    assert all(line.strip() in written for line in shown)


def test_the_test_the_testing_guide_shows_passes(monkeypatch, tmp_path):
    """The test docs/testing.md shows passes as written, next to the workflow
    of the README saved as app.py."""
    (tmp_path / "app.py").write_text((ROOT / "examples" / "orders.py").read_text())
    monkeypatch.chdir(tmp_path)
    guide = (ROOT / "docs" / "testing.md").read_text()
    (code,) = re.findall(
        r"^```python\n(from sfnx.*?)^```", guide, re.DOTALL | re.MULTILINE
    )
    namespace: dict[str, object] = {}
    exec(code, namespace)
    tests = [f for name, f in namespace.items() if name.startswith("test_")]
    assert len(tests) == 2
    for test in tests:
        assert callable(test)
        test()


def test_the_lambda_retry_the_reference_shows():
    """The retrier docs/language.md writes for lambda:invoke takes each error
    the Step Functions documentation retries."""
    guide = (ROOT / "docs" / "language.md").read_text()
    block = next(
        found
        for found in re.findall(r"```python\n(.*?)```", guide, re.DOTALL)
        if "aws.optimized.lambda_.errors" in found
    )
    (definition,) = compile_source(
        f"from sfnx import aws, state_machine\n\n{block}\n@state_machine\n"
        "def pay(input):\n"
        '    return aws.optimized.lambda_.invoke(FunctionName="f", retry=RETRIES)\n'
    ).values()
    errors = iter(
        [
            "Lambda.ClientExecutionTimeoutException",
            "Lambda.ServiceException",
            "Lambda.AWSLambdaException",
            "Lambda.SdkClientException",
        ]
    )

    def invoke(call: Call) -> object:
        for error in errors:
            raise Failure(error)
        return {"StatusCode": 200}

    execution = run(definition, {}, invoke)
    assert execution.output == {"StatusCode": 200}
    assert len(execution.calls) == 5
