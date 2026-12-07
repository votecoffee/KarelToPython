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
    left_min, left_max = left.bounds
    right_min, right_max = right.bounds
    upper = previous_ascii_string(right_max, left.capacity) if strict else right_max
    lower = next_ascii_string(left_min, right.capacity) if strict else left_min
    if upper is None or lower is None:
        return None, None
    left_part = restrict_string_range((left_min, min(left_max, upper)), left.capacity, left.excluded)
    right_part = restrict_string_range((max(right_min, lower), right_max), right.capacity, right.excluded)
    return left_part, right_part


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
