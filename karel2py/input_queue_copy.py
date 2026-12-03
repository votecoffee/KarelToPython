"""Summarize possible COPY_QUEUE starts and the destination prefix they write."""

from dataclasses import dataclass

from .input_value_conversions import UNKNOWN


@dataclass(frozen=True)
class QueueCopySummary:
    values: tuple[object, ...]
    counts: tuple[int, ...]
    may_miss: bool


def copy_control_count(values):
    return values.stop - values.start if isinstance(values, range) else len(values)


def copy_queue_cases(entries, selectors, skips):
    """Reduce finite controls or contiguous ranges to absolute starts and one miss."""
    if copy_control_count(selectors) == copy_control_count(skips) == 1:
        return ((selectors[0], skips[0]),)
    stop = len(entries)
    positions = {entry_id: index for index, (entry_id, _) in enumerate(entries)}
    positions[0] = 0
    if isinstance(selectors, range):
        reachable = [first for selector, first in positions.items() if selector in selectors]
        missing = None
        if len(reachable) < copy_control_count(selectors):
            missing = selectors.start
            while missing in positions:
                missing += 1
    else:
        reachable = [positions[selector] for selector in selectors if selector in positions]
        missing = next((selector for selector in selectors if selector not in positions), None)
    firsts = sorted(set(reachable))
    if isinstance(skips, range):
        # Consecutive skips form spans. Enumerate each merged span once
        # rather than visiting the selector/skip cross product.
        starts = []
        last = -1
        for first in firsts:
            begin = min(first + skips.start, stop)
            end = min(first + skips.stop - 1, stop)
            starts.extend(range(max(begin, last + 1), end + 1))
            last = end
    else:
        starts = sorted({min(first + skip, stop) for first in firsts for skip in skips})
    cases = tuple((0, start) for start in starts)
    return cases if missing is None else (*cases, (missing, skips[0]))


def summarize_queue_copies(values, cases, capacity):
    """Join a nonempty set of normalized starts without copying per start."""
    starts = [start for selector, start in cases if selector == 0]
    miss = len(starts) < len(cases)
    stop = len(values)
    counts = {min(capacity, stop - start) for start in starts}
    if miss:
        counts.add(0)
    # Run ends prove a constant across all sources for a destination cell.
    # The span may include gaps between possible starts, which can only
    # discard constants, never infer a value that a possible copy disagrees with.
    run_ends = [stop] * stop
    for index in range(stop - 2, -1, -1):
        run_ends[index] = run_ends[index + 1] if values[index] == values[index + 1] else index + 1
    copied = []
    last = len(starts) - 1
    for offset in range(max(counts)):
        while starts[last] + offset >= stop:
            last -= 1
        lo = starts[0] + offset
        hi = starts[last] + offset
        copied.append(values[lo] if hi < run_ends[lo] else UNKNOWN)
    return QueueCopySummary(tuple(copied), tuple(sorted(counts)), miss)
