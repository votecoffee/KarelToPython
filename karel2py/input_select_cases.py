"""Find possible outcomes of a checked SELECT with bounded label choices."""

from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class SelectPath:
    arm: int | None
    choices: tuple = ()
    interval: tuple[int, int] | None = None
    excluded_strings: tuple[str, ...] = ()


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


def active_first_match_arms(labels, active, certain):
    arms = []
    for index in sorted(active):
        arm = labels[index][0]
        if not arms or arms[-1] != arm:
            arms.append(arm)
        if index in certain:
            return tuple(arms)
    return (*arms, None)


def integer_range_paths(labels, bounds, tick):
    """Sweep the clipped label endpoints without enumerating integer values."""
    lower, upper = bounds
    starts, ends = defaultdict(set), defaultdict(set)
    certain = set()
    for index, (_, values) in enumerate(labels):
        if isinstance(values, range):
            intervals = ((values.start, values.stop - 1),)
            singleton = values.stop - values.start == 1
        else:
            intervals = ((int(value), int(value)) for value in values
                         if lower <= value <= upper and int(value) == value)
            singleton = len(values) == 1
        if singleton:
            certain.add(index)
        for first, last in intervals:
            first, last = max(first, lower), min(last, upper)
            if first <= last:
                starts[first].add(index)
                ends[last + 1].add(index)

    active = set()
    previous = None
    first = lower
    points = {lower, upper + 1} | starts.keys() | ends.keys()
    for point in sorted(points)[:-1]:
        active.difference_update(ends.get(point, ()))
        active.update(starts.get(point, ()))
        if tick is not None:
            tick(1 + len(active))
        arms = active_first_match_arms(labels, active, certain)
        if previous is not None and arms != previous:
            for arm in previous:
                yield SelectPath(arm, interval=(first, point - 1))
            first = point
        previous = arms
    for arm in previous:
        yield SelectPath(arm, interval=(first, upper))


def select_paths(labels, *, choices=(), bounds=None, real_bounds=None, string_capacity=None,
                 excluded_strings=frozenset(), string_range=None, tick=None):
    """Partition the selector domain by possible first matches and ELSE ranges."""
    if bounds is not None and any(isinstance(values, range) for _, values in labels):
        yield from integer_range_paths(labels, bounds, tick)
        return
    first_matches = first_match_arms(labels)
    if choices:
        for value in choices:
            if value not in excluded_strings:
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
    elif real_bounds is not None:
        lower, upper = real_bounds
        for label, arms in first_matches.items():
            if lower <= label <= upper:
                for arm in arms:
                    yield SelectPath(arm)
        # A varying REAL range can include an unmatched value. Keep the
        # original range on that path, since excluding exact values can
        # fragment a floating-point interval.
        if lower != upper or lower not in first_matches:
            yield SelectPath(None)
    else:
        string_labels = []
        for label, arms in first_matches.items():
            if string_capacity is not None:
                if (len(label) > string_capacity or label in excluded_strings
                        or string_range is not None and not string_range[0] <= label <= string_range[1]):
                    continue
                string_labels.append(label)
            for arm in arms:
                yield SelectPath(arm, (label,))
        # A computed label may also miss a listed value. Those paths carry the
        # exact value above, so this remaining path only covers unlisted values.
        yield SelectPath(None, excluded_strings=tuple(string_labels))
