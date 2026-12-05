"""Explore checked Boolean guards in source order."""

from dataclasses import dataclass

from .compiler_language import INTEGRAL_TYPES
from .input_task_segments import resolve_routine


INDEX_SCALAR_TYPES = (*INTEGRAL_TYPES, 'REAL', 'STRING', 'BOOLEAN')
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
    local_types: dict
    body: list


def guard_reads_call(guard, name):
    if isinstance(guard, GuardRead):
        return guard.source['kind'] == 'call' and guard.source['value'] == name
    return isinstance(guard, GuardLogic) and (
        guard_reads_call(guard.left, name) or guard_reads_call(guard.right, name))


def guard_index_names(indices, routines, pure_builtins, *, tick, max_depth, checked_routine=None, required=None):
    """Identify possible name reads and, when requested, unconditional reads."""
    names = {}
    pending = [(index, 0, True) for index in reversed(indices)]
    while pending:
        node, depth, always = pending.pop()
        tick()
        if depth >= max_depth:
            return None
        kind, value = node['kind'], node['value']
        if kind == 'name' and value not in routines:
            names.setdefault(value, node)
            if always and required is not None:
                required.add(value)
        elif kind in ('predefined', 'real_literal') or kind == 'literal' and type(value) in (int, str, bool):
            continue
        elif kind == 'call':
            if value in routines:
                if checked_routine is None or not checked_routine(node):
                    return None
            elif pure_builtins.get(value) != len(node['args']):
                return None
            pending.extend((child, depth + 1, always) for child in reversed(node['args']))
        elif kind == 'binary' and node.get('evaluation') == 'short-circuit':
            if required is None or value not in ('AND', 'OR'):
                return None
            left, right = node['args']
            pending.extend(((right, depth + 1, False), (left, depth + 1, always)))
        elif (kind == 'group' or kind == 'unary' and value in ('+', '-', 'NOT')
              or kind == 'binary' and (value in ('+', '-', '*', '/', 'DIV', 'MOD', 'AND', 'OR')
                                       or value in REVERSED_COMPARISONS)):
            pending.extend((child, depth + 1, always) for child in reversed(node['args']))
        else:
            return None
    return names


def _intersect_paths(left, right):
    # None means no paths contribute to this join.
    if left is None:
        return right
    return left if right is None else left & right


def _guard_index_block(body, available, reads, locals_, expression_names, tick, max_depth, depth=0):
    if depth >= max_depth:
        return None
    return_reads = None
    for statement in body:
        tick()
        kind, args = statement['kind'], statement['args']
        if kind not in ('assign', 'if', 'return'):
            return None
        expression = args[-1]
        if expression is None:
            return None
        required = set()
        names = expression_names(expression, required)
        if names is None or not names.keys() <= available:
            return None
        reads = reads | required
        if kind == 'return':
            return None, None, _intersect_paths(return_reads, reads)
        if kind == 'assign':
            destination = args[0]
            local = destination['value']
            if destination['kind'] != 'name' or local not in locals_:
                return None
            available = available | {local}
            continue

        then = _guard_index_block(statement['body'], available, reads, locals_, expression_names,
                                  tick, max_depth, depth + 1)
        alternate = _guard_index_block(statement['alternate'], available, reads, locals_, expression_names,
                                       tick, max_depth, depth + 1)
        if then is None or alternate is None:
            return None
        then_available, then_reads, then_returns = then
        else_available, else_reads, else_returns = alternate
        return_reads = _intersect_paths(return_reads, _intersect_paths(then_returns, else_returns))
        available = _intersect_paths(then_available, else_available)
        if available is None:
            return None, None, return_reads
        reads = _intersect_paths(then_reads, else_reads)
    return available, reads, return_reads


def guard_index_routine(call, plan, linked_plans, pure_builtins, active, check_routine, *, tick, max_depth):
    """Check a scalar routine and any routines called by it."""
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
    locals_ = {name: spec for name, spec in types.items() if name not in parameters}
    declared = target['constants'] | routine['constants']
    constants = {source: value for source, value in declared.items()
                 if source not in types and source not in target['types'] and type(value) in (int, float, str, bool)}
    active = (*active, key)

    def expression_names(expression, required):
        return guard_index_names(
            (expression,), target['routines'], pure_builtins, tick=tick, max_depth=max_depth,
            checked_routine=lambda nested: check_routine(nested, target, active), required=required)

    paths = _guard_index_block(body, parameters.keys() | constants.keys(), set(), locals_, expression_names,
                               tick, max_depth)
    if paths is None:
        return None
    falls_through, _, reads = paths
    if falls_through is not None or reads is None:
        return None
    for formal, mode, actual in zip(parameters, modes, call['args'], strict=True):
        if mode == 'reference':
            while actual['kind'] == 'group':
                actual = actual['args'][0]
            # The body must read this cell, and resolving the cell must have no effects.
            if actual['kind'] != 'name' or formal not in reads:
                return None
        elif mode != 'value':
            return None
    return GuardIndexRoutine(parameters, routine['result'], constants, locals_, body)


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
