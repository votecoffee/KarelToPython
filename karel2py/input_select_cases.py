"""Find feasible outcomes of a checked SELECT with fixed labels."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SelectPath:
    arm: int | None
    choices: tuple = ()
    interval: tuple[int, int] | None = None


def select_paths(labels, *, choices=(), bounds=None, string_capacity=None):
    """Partition a selector domain by first matching case and residual ELSE ranges."""
    first_match = {}
    for arm, label in labels:
        first_match.setdefault(label, arm)
    if choices:
        for value in choices:
            yield SelectPath(first_match.get(value), (value,))
    elif bounds is not None:
        lower, upper = bounds
        matches = sorted((int(label), arm) for label, arm in first_match.items()
                         if lower <= label <= upper and int(label) == label)
        for value, arm in matches:
            if lower < value:
                yield SelectPath(None, interval=(lower, value - 1))
            yield SelectPath(arm, (value,))
            lower = value + 1
        if lower <= upper:
            yield SelectPath(None, interval=(lower, upper))
    else:
        for label, arm in first_match.items():
            if string_capacity is None or len(label) <= string_capacity:
                yield SelectPath(arm, (label,))
        # A finite label table generally leaves unmatched REAL or STRING values.
        yield SelectPath(None)
