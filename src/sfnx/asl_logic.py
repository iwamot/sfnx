"""The parts of a definition in Amazon States Language: its states, and the
branches and the Map processors that hold states of their own."""


def scope_states(scope: dict[str, object]) -> dict[str, dict[str, object]]:
    """The states of a definition, a branch or a Map processor, by name."""
    states = scope.get("States")
    if not isinstance(states, dict):
        return {}
    return {name: state for name, state in states.items() if isinstance(state, dict)}


def branches_of(state: dict[str, object]) -> list[dict[str, object]]:
    """The branches of a Parallel, none for another state."""
    return dicts_in(state.get("Branches"))


def processor_of(state: dict[str, object]) -> dict[str, object] | None:
    """The processor of a Map, or None for another state."""
    processor = state.get("ItemProcessor")
    return processor if isinstance(processor, dict) else None


def dicts_in(value: object) -> list[dict[str, object]]:
    """The objects a list holds, as the rules of a Choice or the catchers of a
    Task, none where it is no list."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def text_in(holder: dict[str, object], key: str) -> str:
    """The text a field holds, such as the Type or the Next of a state, or an
    empty one where it holds none."""
    value = holder.get(key)
    return value if isinstance(value, str) else ""
