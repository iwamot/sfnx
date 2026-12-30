"""How the compiler stops at what a source gets wrong."""


def accepted[T](found: T | ValueError) -> T:
    """What a judgement found, or the problem it gives in its place, raised."""
    if isinstance(found, ValueError):
        raise found
    return found
