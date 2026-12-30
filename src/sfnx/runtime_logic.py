"""What the names a workflow imports work out when its module runs as Python."""

from collections.abc import Mapping, Sequence


def private(name: str) -> bool:
    """Whether an attribute is one that a protocol of Python looks for, as copy
    and pickle do, rather than a service, an operation or an error."""
    return name.startswith("_")


def dotted(before: str, name: str) -> str:
    """An operation as it is written after aws."""
    return f"{before}.{name}"


def only_there(call: str) -> str:
    """What a call that Step Functions alone can run says."""
    return f"{call} runs in Step Functions"


def written_call(function: str, argument: str) -> str:
    """A call as it is written, for a message."""
    return f"{function}({argument!r})"


def given(items: Sequence[object], parameters: int) -> list[tuple[object, ...]]:
    """What the function of an inline_map is called with for each item: the
    item, and its index too where the function takes two parameters."""
    if parameters == 2:
        return [(item, index) for index, item in enumerate(items)]
    return [(item,) for item in items]


def named(args: Mapping[str, object] | None) -> dict[str, object]:
    """The arguments a distributed_map gives its function by name."""
    return {} if args is None else dict(args)


def each(
    items: Sequence[object] | Mapping[str, object], batch: Mapping[str, object] | None
) -> list[object] | ValueError:
    """What the function of a distributed_map is called with in turn: each
    item, each value of a dict, or each list of up to MaxItemsPerBatch of them,
    all of them in one where batch gives no such limit."""
    values = [*items.values()] if isinstance(items, Mapping) else [*items]
    if batch is None:
        return values
    most = batch.get("MaxItemsPerBatch", 0)
    if not isinstance(most, int) or isinstance(most, bool) or most < 0:
        return ValueError("MaxItemsPerBatch is a whole number, such as 10")
    size = most or len(values) or 1
    return [values[start : start + size] for start in range(0, len(values), size)]
