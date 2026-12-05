"""Explore checked Boolean guards in source order."""

from dataclasses import dataclass


REVERSED_COMPARISONS = {'<': '>', '<=': '>=', '>': '<', '>=': '<=', '=': '=', '<>': '<>'}


@dataclass(frozen=True)
class GuardRead:
    source: dict
    comparison: str | None = None
    limit: int | None = None


@dataclass(frozen=True)
class GuardLogic:
    operator: str
    left: object
    right: object = None


def guard_reads_call(guard, name):
    if isinstance(guard, GuardRead):
        return guard.source['kind'] == 'call' and guard.source['value'] == name
    return isinstance(guard, GuardLogic) and (
        guard_reads_call(guard.left, name) or guard_reads_call(guard.right, name))


def guard_index_names(indices, routines, pure_builtins, *, tick, max_depth):
    """Identify name reads in a side-effect-free array subscript."""
    names = {}
    pending = [(index, 0) for index in reversed(indices)]
    while pending:
        node, depth = pending.pop()
        tick()
        if depth >= max_depth:
            return None
        kind, value = node['kind'], node['value']
        if kind == 'name' and value not in routines:
            names.setdefault(value, node)
        elif kind in ('predefined', 'real_literal') or kind == 'literal' and type(value) in (int, str):
            continue
        elif (kind == 'group' or kind == 'unary' and value in ('+', '-', 'NOT')
              or kind == 'binary' and value in ('+', '-', '*', '/', 'DIV', 'MOD', 'AND', 'OR')
              and node.get('evaluation') != 'short-circuit'
              or kind == 'call' and value not in routines and pure_builtins.get(value) == len(node['args'])):
            pending.extend((child, depth + 1) for child in reversed(node['args']))
        else:
            return None
    return names


def comparison_paths(bounds, operator, limit):
    """Yield feasible truth values and corresponding inclusive integer intervals."""
    lower, upper = bounds
    if operator in ('=', '<>'):
        equal = operator == '='
        intervals = ((equal, limit, limit), (not equal, lower, limit - 1), (not equal, limit + 1, upper))
    elif operator in ('<', '<='):
        last = limit - (operator == '<')
        intervals = ((True, lower, last), (False, last + 1, upper))
    else:
        first = limit + (operator == '>')
        intervals = ((True, first, upper), (False, lower, first - 1))
    for selected, lo, hi in intervals:
        lo, hi = max(lo, lower), min(hi, upper)
        if lo <= hi:
            yield selected, (lo, hi)


def guard_paths(guard, flow, required, read, tick):
    """Yield each feasible path and the inputs its evaluated operands read."""
    tick()
    if isinstance(guard, GuardRead):
        yield from read(guard, flow, required)
    elif type(guard) is bool:
        yield guard, flow, required
    elif guard.operator == 'NOT':
        for selected, branch, inputs in guard_paths(guard.left, flow, required, read, tick):
            yield not selected, branch, inputs
    else:
        skip_rhs = guard.operator == 'OR'
        for selected, branch, inputs in guard_paths(guard.left, flow, required, read, tick):
            if selected == skip_rhs:
                yield selected, branch, inputs
            else:
                yield from guard_paths(guard.right, branch, inputs, read, tick)
