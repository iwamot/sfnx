"""The ${Name} placeholders of compiled definitions, which a deployment fills
in, and the states that use each one."""

import json
import re

# A name as envsubst reads one, since envsubst is what fills a definition in
# when no CDK or SAM deployment does.
PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def placeholders(definitions: dict[str, dict[str, object]]) -> dict[str, list[str]]:
    """Each placeholder name, in name order, with the states that use it in
    the order they appear. A state is named alone when there is one
    definition, and as machine.state when there are several, so that two
    machines with a state of the same name read apart. A placeholder written
    outside every state, as in the Comment of the definition, is listed with
    the machine's name in place of a state's."""
    several = len(definitions) > 1
    found: dict[str, list[str]] = {}
    for machine, definition in definitions.items():
        for name in names(without_states(definition)):
            add(found, name, machine)
        for state, body in states(definition):
            where = f"{machine}.{state}" if several else state
            for name in names(body):
                add(found, name, where)
    return {name: found[name] for name in sorted(found)}


def states(container: dict[str, object]) -> list[tuple[str, object]]:
    """Every state of container and of the states nested in it, in the order
    they are written, each with what it holds other than those states: a
    Map's ProcessorConfig is the Map's, and the states its ItemProcessor
    holds are their own."""
    out: list[tuple[str, object]] = []
    held = container["States"]
    assert isinstance(held, dict)
    for name, body in held.items():
        own = dict(body)
        inner = []
        # A Parallel holds its states in Branches and a Map in its
        # ItemProcessor, which also holds the Map's own ProcessorConfig.
        if "Branches" in body:
            inner = body["Branches"]
            own["Branches"] = [without_states(b) for b in inner]
        if "ItemProcessor" in body:
            inner = [body["ItemProcessor"]]
            own["ItemProcessor"] = without_states(body["ItemProcessor"])
        out.append((name, own))
        for nested in inner:
            out.extend(states(nested))
    return out


def without_states(container: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in container.items() if k != "States"}


def names(value: object) -> list[str]:
    """The placeholder names value holds anywhere, in the order they appear,
    each once."""
    return list(
        dict.fromkeys(PLACEHOLDER.findall(json.dumps(value, ensure_ascii=False)))
    )


def add(found: dict[str, list[str]], name: str, where: str) -> None:
    users = found.setdefault(name, [])
    if where not in users:
        users.append(where)


def table(found: dict[str, list[str]]) -> str:
    """One line per placeholder: its name, then the states that use it."""
    width = max((len(name) for name in found), default=0)
    return "".join(
        f"{name:<{width}}  {', '.join(users)}\n" for name, users in found.items()
    )


def envsubst(found: dict[str, list[str]]) -> str:
    """The names as envsubst takes them, so that it fills in these and leaves
    every other $ alone."""
    return " ".join(f"${{{name}}}" for name in found) + "\n"
