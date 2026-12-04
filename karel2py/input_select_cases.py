"""Find possible outcomes of a checked SELECT with bounded label choices."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SelectPath:
    arm: int | None
    choices: tuple = ()
    interval: tuple[int, int] | None = None


def project_integer_labels(bounds, selectors):
    """Represent every match to a finite selector set plus one common miss."""
    lower, upper = bounds
    matches = {int(item) for item in selectors
               if type(item) in (int, float) and lower <= item <= upper and int(item) == item}
    if len(matches) == upper - lower + 1:
        return tuple(sorted(matches))
    miss = lower
    while miss in matches:
        miss += 1
    return (*sorted(matches), miss)


def first_match_arms(labels):
    """Track possible first matches without expanding every combination of labels."""
    possible = {}
    guaranteed = set()
    for arm, choices in labels:
        for label in choices:
            if label not in guaranteed:
                arms = possible.setdefault(label, [])
                if not arms or arms[-1] != arm:
                    arms.append(arm)
        if len(choices) == 1:
            guaranteed.add(choices[0])
    for label, arms in possible.items():
        if label not in guaranteed:
            arms.append(None)
    return possible


def select_paths(labels, *, choices=(), bounds=None, string_capacity=None):
    """Partition the selector domain by possible first matches and ELSE ranges."""
    first_matches = first_match_arms(labels)
    if choices:
        for value in choices:
            for arm in first_matches.get(value, (None,)):
                yield SelectPath(arm, (value,))
    elif bounds is not None:
        lower, upper = bounds
        matches = sorted((int(label), arms) for label, arms in first_matches.items()
                         if lower <= label <= upper and int(label) == label)
        for value, arms in matches:
            if lower < value:
                yield SelectPath(None, interval=(lower, value - 1))
            for arm in arms:
                yield SelectPath(arm, (value,))
            lower = value + 1
        if lower <= upper:
            yield SelectPath(None, interval=(lower, upper))
    else:
        for label, arms in first_matches.items():
            if string_capacity is None or len(label) <= string_capacity:
                for arm in arms:
                    yield SelectPath(arm, (label,))
        # A finite label table generally leaves unmatched REAL or STRING values.
        yield SelectPath(None)
