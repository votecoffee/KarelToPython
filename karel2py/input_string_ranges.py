"""Closed intervals in Pythonic ASCII STRING order."""

from typing import NamedTuple


FIRST_CHAR = '\x00'
LAST_CHAR = '\x7f'


OPPOSITE_STRING_ORDER = {'<': '>=', '<=': '>', '>': '<=', '>=': '<'}


class StringDomain(NamedTuple):
    choices: tuple[str, ...] | None
    excluded: set[str] | frozenset[str]
    capacity: int
    bounds: tuple[str, str] | None


def next_ascii_string(value, capacity):
    """Return the first representable string strictly greater than value."""
    if len(value) < capacity:
        return value + FIRST_CHAR
    prefix = value[:capacity]
    for index in range(len(prefix) - 1, -1, -1):
        if prefix[index] != LAST_CHAR:
            return prefix[:index] + chr(ord(prefix[index]) + 1)
    return None


def previous_ascii_string(value, capacity):
    """Return the last representable string strictly less than value."""
    if len(value) > capacity:
        return value[:capacity]
    if not value:
        return None
    if value[-1] == FIRST_CHAR:
        return value[:-1]
    return value[:-1] + chr(ord(value[-1]) - 1) + LAST_CHAR * (capacity - len(value))


def intersect_string_ranges(first, second):
    if first is None:
        return second
    if second is None:
        return first
    return max(first[0], second[0]), min(first[1], second[1])


def restrict_string_range(bounds, capacity, excluded):
    """Clip endpoints to representable values and remove excluded endpoints."""
    if bounds is None:
        bounds = '', LAST_CHAR * capacity
    lower, upper = bounds
    if len(lower) > capacity:
        lower = next_ascii_string(lower, capacity)
    upper = upper[:capacity]
    while lower in excluded:
        lower = next_ascii_string(lower, capacity)
    while upper in excluded:
        upper = previous_ascii_string(upper, capacity)
    if lower is None or upper is None or lower > upper:
        return None
    return lower, upper


def split_string_range(bounds, operator, limit, capacity, excluded):
    """Yield the feasible true and false ranges of an ordered comparison."""
    lower, upper = bounds
    strict_lower = operator in ('<', '>=')
    before = previous_ascii_string(limit, capacity) if strict_lower else limit
    after = limit if strict_lower else next_ascii_string(limit, capacity)
    lower_matches = operator in ('<', '<=')
    if before is not None:
        part = restrict_string_range((lower, min(upper, before)), capacity, excluded)
        if part is not None:
            yield lower_matches, part
    if after is not None:
        part = restrict_string_range((max(lower, after), upper), capacity, excluded)
        if part is not None:
            yield not lower_matches, part


def string_range_choices(bounds, capacity, excluded, limit):
    """Enumerate a small interval or return None when it exceeds the limit."""
    lower, upper = bounds
    values = []
    while lower is not None and lower <= upper:
        if lower not in excluded:
            if len(values) == limit:
                return None
            values.append(lower)
        lower = next_ascii_string(lower, capacity)
    return tuple(values)


def project_lesser_string_ranges(left, right, *, strict):
    """Project a less-than comparison onto both nonempty operand domains."""
    left_part = apply_string_order_bounds(left.bounds, left.capacity, (), ((right.bounds[1], strict),))
    right_part = apply_string_order_bounds(right.bounds, right.capacity, ((left.bounds[0], strict),), ())
    if left_part is None or right_part is None:
        return None, None
    return (restrict_string_range(left_part, left.capacity, left.excluded),
            restrict_string_range(right_part, right.capacity, right.excluded))


def apply_string_order_bounds(bounds, capacity, lower_limits, upper_limits):
    """Project proven predecessor minima and successor maxima onto a cell."""
    lower, upper = bounds if bounds is not None else ('', LAST_CHAR * capacity)
    for value, strict in lower_limits:
        limit = next_ascii_string(value, capacity) if strict else value
        if limit is None:
            return None
        lower = max(lower, limit)
    for value, strict in upper_limits:
        limit = previous_ascii_string(value, capacity) if strict else value
        if limit is None:
            return None
        upper = min(upper, limit)
    return lower, upper


def propagate_string_ranges(domains, edges):
    """Narrow each operand domain along the directed STRING order edges."""
    current = {key: domain.bounds for key, domain in domains.items()}
    if any(bounds is None for bounds in current.values()):
        return None

    def choice_bounds(domain, bounds):
        if bounds is None or domain.choices is None:
            return bounds
        lower, upper = bounds
        values = [value for value in domain.choices if lower <= value <= upper]
        return (values[0], values[-1]) if values else None

    # A pass per cell covers simple paths and caps work on contradictory cycles.
    for _ in domains:
        changed = False
        for lower, successors in edges.items():
            for upper, strict in successors.items():
                left = domains[lower]._replace(bounds=current[lower])
                right = domains[upper]._replace(bounds=current[upper])
                left_part, right_part = project_lesser_string_ranges(left, right, strict=strict)
                left_part = choice_bounds(left, left_part)
                right_part = choice_bounds(right, right_part)
                if left_part is None or right_part is None:
                    return None
                if left_part != current[lower] or right_part != current[upper]:
                    current[lower], current[upper] = left_part, right_part
                    changed = True
        if not changed:
            break
    return current
