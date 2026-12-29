"""Compile the state machines of a Python file."""

import argparse
import contextlib
import sys
from collections.abc import Generator

from sfnx import __version__, placeholders
from sfnx.cli_logic import outputs
from sfnx.compiler import definitions
from sfnx.diagnostics import CompileError
from sfnx.source_service import read_source

INSTRUCTIONS = """\
To write an AWS Step Functions state machine, write it in Python with `sfnx` instead of writing Amazon States Language by hand. Mark the entry function with `@state_machine` (`from sfnx import aws, state_machine`): its parameter is the execution input and its return value the output. Call AWS with `aws.sdk.<service>.<operation>(...)` for an SDK integration or `aws.optimized.<service>.<operation>(...)` for an optimized one, the service as its integration ARN names it, the operation in snake_case and the API parameters in PascalCase, such as `aws.optimized.lambda_.invoke(FunctionName="charge", Payload=input)`, and use `if`, `for`, `while` and `try` for the flow. Annotate a value where its type decides the operator: `total: float = input["total"]`. Write a transform sfnx has no spelling for as `jsonata("<expression>", name=value)`. After each edit run `sfnx compile app.py`: exit 0 prints the definition on stdout, and exit 1 prints `app.py:<line>:<column>: <problem>; <what to write instead>` on stderr. A file with several state machines needs `sfnx compile app.py -o out/`, which writes `out/<function>.asl.json`.\
"""

EPILOG = """\
Examples:
  sfnx compile app.py            print the ASL of the only @state_machine
  sfnx compile app.py -o out/    write one <function>.asl.json per @state_machine
  sfnx compile app.py --source-locations
                                 end each state's Comment with the lines it comes from
  sfnx placeholders app.py       list the ${Name} placeholders and the states using each
  sfnx placeholders app.py --envsubst
                                 print them as envsubst takes them

Exit codes:
  0  success
  1  the source is not accepted; the message names the line and what to write instead
  2  the call is wrong or a file cannot be read or written
  3  internal error; report it with the source that caused it
"""


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="sfnx",
        description=(
            "sfnx - write Step Functions workflows as Python functions "
            "and compile them to Amazon States Language."
        ),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    root.add_argument(
        "--instructions",
        action="store_true",
        help="print the paragraph for an agent instruction file and exit",
    )
    sub = root.add_subparsers(dest="command", metavar="command")
    compile_parser = sub.add_parser(
        "compile", help="compile the @state_machine functions of a file to ASL"
    )
    compile_parser.add_argument(
        "source", help="Python file with @state_machine functions"
    )
    compile_parser.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        help="a .json file for a single machine, or a directory",
    )
    compile_parser.add_argument(
        "--source-locations",
        action="store_true",
        help="end each state's Comment with the lines of the source it comes from",
    )
    placeholders_parser = sub.add_parser(
        "placeholders",
        help="list the ${Name} placeholders the deployment fills in",
    )
    placeholders_parser.add_argument(
        "source", help="Python file with @state_machine functions"
    )
    placeholders_parser.add_argument(
        "--envsubst",
        action="store_true",
        help="print the names on one line as envsubst takes them",
    )
    return root


def main(argv: list[str] | None = None) -> int:
    root = parser()
    args = root.parse_args(argv)
    if not args.command and not args.instructions:
        root.print_help(sys.stderr)
        return 2
    try:
        if args.instructions:
            with printing():
                print(INSTRUCTIONS, flush=True)
            return 0
        if args.command == "placeholders":
            used = placeholders.placeholders(
                definitions(read_source(args.source), args.source, False)
            )
            render = placeholders.envsubst if args.envsubst else placeholders.table
            with printing():
                print(render(used), end="", flush=True)
            return 0
        found = definitions(
            read_source(args.source), args.source, args.source_locations
        )
        return write(args.source, found, args.output)
    except CompileError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except OSError as exc:
        located = f"{exc.filename}: {exc.strerror}" if exc.filename else str(exc)
        print(located, file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Internal error: {exc}", file=sys.stderr)
        return 3


def write(
    path: str, definitions: dict[str, dict[str, object]], output: str | None
) -> int:
    """Write the definitions of a source, to the standard output where no
    output is given."""
    for target, text in outputs(path, definitions, output):
        if target is None:
            with printing():
                sys.stdout.buffer.write(text)
                sys.stdout.flush()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.write_bytes(text)
            except OSError as exc:
                # A write, unlike the opening before it, does not name the file.
                exc.filename = exc.filename or str(target)
                raise
    return 0


@contextlib.contextmanager
def printing() -> Generator[None]:
    """Close the standard output where printing to it fails. What it could not
    take would fail again as Python ends, which then ends with a code of its
    own."""
    try:
        yield
    except OSError:
        with contextlib.suppress(OSError):
            sys.stdout.close()
        raise
