"""Explore checked Boolean guards in source order."""

from dataclasses import dataclass

from .compiler_language import INTEGRAL_TYPES
from .input_task_segments import resolve_routine


INDEX_SCALAR_TYPES = (*INTEGRAL_TYPES, 'REAL', 'STRING')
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


@dataclass(frozen=True)
class GuardIndexRoutine:
    parameters: dict
    result: list
    constants: dict
    assignments: tuple[tuple[str, list, dict], ...]
    returned: dict


def guard_reads_call(guard, name):
    if isinstance(guard, GuardRead):
        return guard.source['kind'] == 'call' and guard.source['value'] == name
    return isinstance(guard, GuardLogic) and (
        guard_reads_call(guard.left, name) or guard_reads_call(guard.right, name))


def guard_index_names(indices, routines, pure_builtins, *, tick, max_depth, checked_routine=None):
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
        elif kind == 'call':
            if value in routines:
                if checked_routine is None or not checked_routine(node):
                    return None
            elif pure_builtins.get(value) != len(node['args']):
                return None
            pending.extend((child, depth + 1) for child in reversed(node['args']))
        elif (kind == 'group' or kind == 'unary' and value in ('+', '-', 'NOT')
              or kind == 'binary' and value in ('+', '-', '*', '/', 'DIV', 'MOD', 'AND', 'OR')
              and node.get('evaluation') != 'short-circuit'):
            pending.extend((child, depth + 1) for child in reversed(node['args']))
        else:
            return None
    return names


def guard_index_routine(call, plan, linked_plans, pure_builtins, active, check_routine, *, tick, max_depth):
    """Check a straight-line scalar routine and any routines called by it."""
    name = call['value']
    target, routine = resolve_routine(plan, linked_plans, name, plan['routines'][name])
    if routine is None or not routine['result'] or routine['result'][0] not in INDEX_SCALAR_TYPES:
        return None
    key = target['program'], name
    if key in active:
        return None
    parameters = dict(routine['parameters'])
    types = routine['types']
    if any(spec[0] not in INDEX_SCALAR_TYPES for spec in types.values()):
        return None
    modes = call.get('passing', ())
    if len(call['args']) != len(modes) or len(modes) != len(parameters):
        return None
    body = routine['body']
    if not body or body[-1]['kind'] != 'return' or body[-1]['args'][0] is None:
        return None

    declared = target['constants'] | routine['constants']
    constants = {source: value for source, value in declared.items()
                 if source not in types and source not in target['types'] and type(value) in (int, float, str)}
    available = parameters.keys() | constants.keys()
    active = (*active, key)
    assignments = []
    reads = set()
    for index, statement in enumerate(body):
        tick()
        is_return = index == len(body) - 1
        if is_return:
            expression = statement['args'][0]
        else:
            if statement['kind'] != 'assign':
                return None
            destination, expression = statement['args']
            local = destination['value']
            if destination['kind'] != 'name' or local not in types or local in parameters:
                return None
            assignments.append((local, types[local], statement))
        names = guard_index_names(
            (expression,), target['routines'], pure_builtins, tick=tick, max_depth=max_depth,
            checked_routine=lambda nested: check_routine(nested, target, active))
        if names is None or not names.keys() <= available:
            return None
        reads.update(names)
        if not is_return:
            available.add(local)

    for formal, mode, actual in zip(parameters, modes, call['args'], strict=True):
        if mode == 'reference':
            while actual['kind'] == 'group':
                actual = actual['args'][0]
            # The body must read this cell, and resolving the cell must have no effects.
            if actual['kind'] != 'name' or formal not in reads:
                return None
        elif mode != 'value':
            return None
    constants = {source: constants[source] for source in reads if source in constants}
    return GuardIndexRoutine(parameters, routine['result'], constants, tuple(assignments), body[-1])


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
