"""Source ranges shared by checked guards and CASE dispatch."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class RoundTruncRange:
    """An inclusive span restricted by ROUND(x) minus TRUNC(x)."""

    bounds: tuple[float, float]
    difference: int


GuardInterval = tuple[int | float, int | float] | RoundTruncRange


def guard_interval_bounds(interval):
    return interval.bounds if isinstance(interval, RoundTruncRange) else interval


def rounded_index_range(operation, index):
    """Return the finite REAL interval mapped to this Pythonic integer."""
    if operation == 'ROUND':
        lower, upper = index - .5, index + .5
        if index % 2:
            return math.nextafter(lower, math.inf), math.nextafter(upper, -math.inf)
        return lower, upper
    # TRUNC and implicit REAL narrowing discard the fraction toward zero.
    lower = float(index) if index > 0 else math.nextafter(index - 1., math.inf)
    upper = float(index) if index < 0 else math.nextafter(index + 1., -math.inf)
    return lower, upper


def round_trunc_cell(truncated, rounded):
    round_low, round_high = rounded_index_range('ROUND', rounded)
    trunc_low, trunc_high = rounded_index_range('TRUNC', truncated)
    return max(round_low, trunc_low), min(round_high, trunc_high)


def round_trunc_difference_range(bounds, difference):
    """Clip to points where ROUND minus TRUNC has one particular result."""
    lower, upper = bounds
    if difference < 0:
        upper = min(upper, math.nextafter(-0.5, -math.inf))
    elif difference > 0:
        lower = max(lower, math.nextafter(0.5, math.inf))
    if lower > upper:
        return None

    def nearest(point, step):
        part = math.trunc(point)
        # The sign restriction leaves one eligible region in each truncation cell.
        for value in (part, part + step):
            low, high = round_trunc_cell(value, value + difference)
            low, high = max(lower, low), min(upper, high)
            if low <= high:
                return low if step == 1 else high
        return None

    first, last = nearest(lower, 1), nearest(upper, -1)
    if first is None or last is None:
        return None
    if math.trunc(first) == math.trunc(last):
        return first, last
    return RoundTruncRange((first, last), difference)


def intersect_guard_intervals(first, second):
    """Intersect two constraints, treating None operands as unrestricted."""
    if first is None or second is None:
        return second if first is None else first
    left, right = guard_interval_bounds(first), guard_interval_bounds(second)
    lower, upper = max(left[0], right[0]), min(left[1], right[1])
    if lower > upper:
        return None
    if isinstance(first, RoundTruncRange):
        if isinstance(second, RoundTruncRange) and first.difference != second.difference:
            return None
        return round_trunc_difference_range((lower, upper), first.difference)
    if isinstance(second, RoundTruncRange):
        return round_trunc_difference_range((lower, upper), second.difference)
    return lower, upper
