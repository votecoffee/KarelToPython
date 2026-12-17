"""Find possible outcomes of a checked SELECT with bounded label choices."""

from collections import defaultdict
from dataclasses import dataclass, replace
import math

from .input_guard_ranges import guard_interval_bounds, intersect_guard_intervals


@dataclass(frozen=True)
class SelectPath:
    arm: int | None
    choices: tuple = ()
    interval: tuple[int, int] | None = None
    excluded_strings: tuple[str, ...] = ()
    real_interval: tuple[float, float] | None = None
    real_integrality: bool | None = None


@dataclass(frozen=True)
class RealLabelRange:
    bounds: tuple[float, float]


def integer_affine_projection(expression, resolve_name, tick):
    """Find one integral source plus literal additions and subtractions."""
    pending = [(expression, 1)]
    source = None
    direction, offset = 1, 0
    while pending:
        tick()
        node, sign = pending.pop()
        kind, value = node['kind'], node['value']
        if kind == 'group':
            pending.append((node['args'][0], sign))
        elif kind == 'unary' and value in ('+', '-'):
            pending.append((node['args'][0], sign if value == '+' else -sign))
        elif kind == 'binary' and value in ('+', '-'):
            left, right = node['args']
            pending.extend(((left, sign), (right, sign if value == '+' else -sign)))
        elif kind == 'literal' and type(value) is int:
            offset += sign * value
        elif kind == 'name' and source is None:
            source = resolve_name(node)
            if source is None:
                return None
            direction = sign
        else:
            return None
    return (source, direction, offset) if source is not None else None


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


def project_real_labels(bounds, selectors):
    """Represent every match to a finite selector set plus one common miss."""
    lower, upper = bounds
    matches = {item for item in selectors if lower <= item <= upper}
    miss = lower
    while miss in matches:
        miss = math.nextafter(miss, math.inf)
    choices = tuple(sorted(matches))
    return (*choices, miss) if miss <= upper else choices


def affine_equality_coordinate(left, right):
    """Compare integer projections or numeric constants at a shared integer point.

    A varying projection has an integer offset; a constant may be fractional.
    Return a Boolean when the equality holds at every or no point.
    """
    direction, offset = left
    label_direction, label_offset = right
    difference = direction - label_direction
    if difference == 0:
        return offset == label_offset
    if int(label_offset) != label_offset or int(offset) != offset:
        return False
    point, remainder = divmod(int(label_offset) - int(offset), difference)
    return point if remainder == 0 else False


def affine_select_paths(selector, labels, *, bounds, choices=(), tick):
    """Solve ordered label equalities in the shared integer coordinates."""
    equalities = []
    shared_label = False
    default_arm = None
    for arm, projection in labels:
        tick()
        if projection is None:
            return None
        shared_label |= projection[0] != 0
        coordinate = affine_equality_coordinate(selector, projection)
        if coordinate is True:
            default_arm = arm
            break
        if coordinate is not False:
            equalities.append((arm, (coordinate,)))
    if not shared_label:
        return None
    return select_paths(equalities, choices=choices, bounds=bounds, tick=tick), default_arm


def mapped_select_paths(selector, labels, *, limit, tick, compare=None):
    """Dispatch values with shared source intervals and optional interval comparisons."""
    paths = dict.fromkeys((None, value, interval) for value, interval in selector)
    for arm, cases in labels:
        continued = {}
        for match, value, active in paths:
            if match is not None:
                continued[match, value, active] = None
                continue
            for label, interval in cases:
                tick()
                overlap = intersect_guard_intervals(active, interval)
                if overlap is None and active is not None and interval is not None:
                    continue
                matches = (((value == label, overlap),) if compare is None
                           else compare(value, label, guard_interval_bounds(overlap)))
                for selected, covered in matches:
                    if compare is not None and overlap is not None:
                        covered = intersect_guard_intervals(overlap, covered)
                        if covered is None:
                            continue
                    first = arm if selected else None
                    continued[first, value, covered] = None
                    if len(continued) > limit:
                        return None
        if len(continued) > limit:
            return None
        paths = continued
    return tuple(paths)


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


def numeric_range_paths(labels, bounds, tick, *, real=False):
    """Sweep the clipped label endpoints without enumerating the selector domain."""
    def advance(value, step):
        return math.nextafter(value, math.inf if step > 0 else -math.inf) if real else value + step

    def path(arm, first, last):
        if real:
            return SelectPath(arm, real_interval=(first, last))
        return SelectPath(arm, interval=(first, last))

    lower, upper = bounds
    starts, ends = defaultdict(set), defaultdict(set)
    certain = set()
    for index, (_, values) in enumerate(labels):
        if isinstance(values, RealLabelRange):
            first, last = values.bounds
            singleton = first == last
            intervals = ((first, last),) if real else ((math.ceil(first), math.floor(last)),)
        elif isinstance(values, range):
            intervals = ((values.start, values.stop - 1),)
            singleton = values.stop - values.start == 1
        else:
            if real:
                intervals = ((float(value), float(value)) for value in values if lower <= value <= upper)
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
                ends[advance(last, 1)].add(index)

    active = set()
    previous = None
    first = lower
    points = {lower, advance(upper, 1)} | starts.keys() | ends.keys()
    for point in sorted(points)[:-1]:
        active.difference_update(ends.get(point, ()))
        active.update(starts.get(point, ()))
        if tick is not None:
            tick(1 + len(active))
        arms = active_first_match_arms(labels, active, certain)
        if previous is not None and arms != previous:
            for arm in previous:
                yield path(arm, first, advance(point, -1))
            first = point
        previous = arms
    for arm in previous:
        yield path(arm, first, upper)


def integral_real_paths(labels, bounds, tick):
    """A span split by an INTEGER label contains exactly representable integers."""
    first, last = math.ceil(bounds[0]), math.floor(bounds[1])
    if first <= last:
        for path in numeric_range_paths(labels, (first, last), tick):
            lower, upper = path.interval
            yield SelectPath(path.arm, real_interval=(float(lower), float(upper)), real_integrality=True)


def fractional_real_paths(labels, bounds, tick):
    # At magnitude 2**52 and above, every representable float is an integer.
    limit = math.nextafter(2.0**52, 0.0)
    for path in numeric_range_paths(labels, bounds, tick, real=True):
        lower, upper = path.real_interval
        lower, upper = float(max(lower, -limit)), float(min(upper, limit))
        if lower.is_integer():
            lower = math.nextafter(lower, math.inf)
        if upper.is_integer():
            upper = math.nextafter(upper, -math.inf)
        if lower <= upper:
            yield replace(path, real_interval=(lower, upper), real_integrality=False)


def real_range_paths(labels, bounds, tick, integrality):
    if integrality is True:
        yield from integral_real_paths(labels, bounds, tick)
        return
    dense_labels = tuple((arm, values) for arm, values in labels if not isinstance(values, range))
    if integrality is False:
        yield from fractional_real_paths(dense_labels, bounds, tick)
        return
    integer_labels = tuple(values for _, values in labels if isinstance(values, range))
    if not integer_labels:
        yield from numeric_range_paths(dense_labels, bounds, tick, real=True)
        return

    # Only split the span where an INTEGER interval could supply a match.
    lower, upper = bounds
    first = max(math.ceil(lower), min(values.start for values in integer_labels))
    last = min(math.floor(upper), max(values.stop - 1 for values in integer_labels))
    if first > last:
        yield from numeric_range_paths(dense_labels, bounds, tick, real=True)
        return
    first, last = float(first), float(last)
    if lower < first:
        yield from numeric_range_paths(dense_labels, (lower, math.nextafter(first, -math.inf)), tick, real=True)
    yield from integral_real_paths(labels, (first, last), tick)
    yield from fractional_real_paths(dense_labels, (first, last), tick)
    if last < upper:
        yield from numeric_range_paths(dense_labels, (math.nextafter(last, math.inf), upper), tick, real=True)


def select_paths(labels, *, choices=(), bounds=None, real_bounds=None, string_capacity=None,
                 real_integrality=None, excluded_strings=frozenset(), string_range=None, tick=None):
    """Partition the selector domain by possible first matches and ELSE ranges."""
    if choices:
        projected = []
        for arm, values in labels:
            if isinstance(values, RealLabelRange):
                values = project_real_labels(values.bounds, choices)
            elif isinstance(values, range):
                values = project_integer_labels((values.start, values.stop - 1), choices)
            projected.append((arm, values))
        first_matches = first_match_arms(projected)
        for value in choices:
            if (value not in excluded_strings
                    and (real_integrality is None or float(value).is_integer() == real_integrality)):
                for arm in first_matches.get(value, (None,)):
                    yield SelectPath(arm, (value,), real_integrality=real_integrality)
        return
    if real_bounds is not None:
        yield from real_range_paths(labels, real_bounds, tick, real_integrality)
        return
    if bounds is not None and any(isinstance(values, (range, RealLabelRange)) for _, values in labels):
        yield from numeric_range_paths(labels, bounds, tick)
        return
    first_matches = first_match_arms(labels)
    if bounds is not None:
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
