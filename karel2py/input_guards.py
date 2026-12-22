"""Explore checked Boolean guards in source order."""

from dataclasses import dataclass
import math

from .compiler_language import INTEGRAL_TYPES
from .input_guard_ranges import round_trunc_cell, round_trunc_difference_range, rounded_index_range
from .input_task_segments import FILE_TASK_QUERIES, resolve_routine, select_case_labels


INDEX_SCALAR_TYPES = (*INTEGRAL_TYPES, 'REAL', 'STRING', 'BOOLEAN')
SAMPLE_METADATA_ARITIES = {
    'UNINIT': (1,), 'ARRAY_LEN': (1, 2), 'PATH_LEN': (1,), 'NODE_SIZE': (1,),
    **dict.fromkeys(FILE_TASK_QUERIES, (1,)),
}
REVERSED_COMPARISONS = {'<': '>', '<=': '>=', '>': '<', '>=': '<=', '=': '=', '<>': '<>'}
NEGATED_COMPARISONS = {'<': '>=', '<=': '>', '>': '<=', '>=': '<', '=': '<>', '<>': '='}


@dataclass(frozen=True)
class GuardRead:
    source: dict
    comparison: str | None = None
    limit: int | float | str | None = None
    projection: tuple | None = None

    @property
    def port_address_key(self):
        projection = self.projection[0] if self.projection is not None else None
        if isinstance(projection, GuardPortProjection) and projection.index_key is not None:
            return projection.port, projection.index_key
        return None

    def capture_port_address(self, addresses, location):
        key = self.port_address_key
        return addresses if key is None or key in addresses else addresses | {key: location}


@dataclass(frozen=True)
class GuardPortProjection:
    port: str
    index: dict
    index_plan: tuple
    index_key: tuple | None


@dataclass(frozen=True)
class GuardSampleQuery:
    projection: tuple
    dimension: tuple | None


@dataclass(frozen=True)
class GuardComparison:
    source: dict
    left: GuardRead
    right: GuardRead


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
    optional_references: frozenset[str]


def guard_reads(guard, matches):
    if isinstance(guard, GuardRead):
        return matches(guard)
    if isinstance(guard, (GuardLogic, GuardComparison)):
        return guard_reads(guard.left, matches) or guard_reads(guard.right, matches)
    return False


def guard_reads_call(guard, name):
    return guard_reads(guard, lambda operand: operand.source['kind'] == 'call' and operand.source['value'] == name)


def guard_reads_port(guard):
    return guard_reads(guard, lambda operand: operand.projection is not None
                       and isinstance(operand.projection[0], GuardPortProjection))


def guard_integer_index_key(node, tick, depth):
    """Identify read-only index expressions supported by integer range evaluation."""
    tick()
    if depth <= 0:
        return None
    kind, value = node['kind'], node['value']
    if kind == 'group':
        return guard_integer_index_key(node['args'][0], tick, depth - 1)
    if kind == 'binary':
        if node.get('evaluation') == 'short-circuit' or value not in ('+', '-', 'MOD', 'AND'):
            return None
    elif kind == 'unary':
        if value not in ('+', '-'):
            return None
    elif kind == 'literal':
        if type(value) is not int:
            return None
    elif kind not in ('name', 'predefined', 'field', 'index'):
        return None
    children = tuple(guard_integer_index_key(child, tick, depth - 1) for child in node['args'])
    return (kind, value, children) if None not in children else None


def storage_projection(node, tick, max_depth, subscript_reads, *, allow_using=False, allow_samples=False):
    # Keep the subscript expressions so their checks run only on reached paths.
    selectors = []
    while max_depth > 0:
        tick()
        max_depth -= 1
        kind = node['kind']
        if (kind == 'name' or allow_using and kind == 'using_ref'
                or allow_samples and kind == 'wait_sample'):
            return node, tuple(reversed(selectors))
        if kind == 'field':
            selectors.append((node, node['value']))
        elif kind == 'index':
            for index in reversed(node['args'][1:]):
                reads = subscript_reads(index, max_depth)
                if reads is None:
                    return None
                selectors.append((node, (index, reads)))
        elif kind != 'group':
            return None
        node = node['args'][0]
    return None


def guard_index_names(indices, routines, pure_builtins, *, tick, max_depth, checked_routine=None,
                      checked_projection=None, required=None, repeat_condition=False, short_circuits=None,
                      allow_samples=False):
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
        elif (kind in ('field', 'index')
              or kind == 'call' and allow_samples and value in SAMPLE_METADATA_ARITIES and value not in routines):
            if checked_projection is None or not checked_projection(node, max_depth - depth):
                return None
            names[id(node)] = node
            if always and required is not None:
                required.add(id(node))
        elif kind in ('predefined', 'real_literal') or kind == 'literal' and type(value) in (int, str, bool):
            continue
        elif kind == 'call':
            if value in routines:
                routine = checked_routine(node) if checked_routine is not None else None
                if routine is None:
                    return None
                if short_circuits is not None and routine.optional_references:
                    short_circuits.add(id(node))
                arguments = tuple(zip(routine.parameters, node['args'], strict=True))
                pending.extend((child, depth + 1, always and name not in routine.optional_references)
                               for name, child in reversed(arguments))
            else:
                if pure_builtins.get(value) != len(node['args']):
                    return None
                pending.extend((child, depth + 1, always) for child in reversed(node['args']))
        elif kind == 'wait_sample' and allow_samples:
            continue
        elif kind == 'repeat_eval' and repeat_condition:
            if node.get('capture_type') not in INDEX_SCALAR_TYPES:
                return None
            operand, = node['args']
            # Each capture runs before short-circuiting in the live test.
            pending.append((operand, depth + 1, True))
        elif kind == 'binary' and node.get('evaluation') == 'short-circuit':
            if (required is None and short_circuits is None) or value not in ('AND', 'OR'):
                return None
            if short_circuits is not None:
                short_circuits.add(id(node))
            left, right = node['args']
            pending.extend(((right, depth + 1, False), (left, depth + 1, always)))
        elif (kind == 'group' or kind == 'unary' and value in ('+', '-', 'NOT')
              or kind == 'binary' and (value in ('+', '-', '*', '/', 'DIV', 'MOD', 'AND', 'OR')
                                       or value in REVERSED_COMPARISONS)):
            pending.extend((child, depth + 1, always) for child in reversed(node['args']))
        else:
            return None
    return names


def guard_repeat_captures(node, tick):
    # Preserve source node identities for checked routine calls inside captures.
    tick()
    for child in node['args']:
        yield from guard_repeat_captures(child, tick)
    if node['kind'] == 'repeat_eval':
        yield node


def _intersect_paths(left, right):
    # None means no paths contribute to this join.
    if left is None:
        return right
    return left if right is None else left & right


def _guard_expression_reads(expressions, available, reads, expression_names, *, repeat_condition=False):
    required = set()
    for expression in expressions:
        if expression is None:
            return None
        names = expression_names(expression, required, repeat_condition=repeat_condition)
        if names is None or not names.keys() <= available:
            return None
    return reads | required


def _guard_index_block(body, available, reads, locals_, expression_names, tick, max_depth, depth=0):
    if depth >= max_depth:
        return None
    return_reads = None
    for statement in body:
        tick()
        kind, args = statement['kind'], statement['args']
        if kind == 'for':
            counter, initial, final, direction = args
            if counter['kind'] != 'name' or direction not in ('TO', 'DOWNTO'):
                return None
            name = counter['value']
            spec = locals_.get(name)
            if not spec or spec[0] not in INTEGRAL_TYPES:
                return None
            reads = _guard_expression_reads((initial,), available, reads, expression_names)
            if reads is None:
                return None
            # The final bound sees the initialized counter, even for an empty range.
            available = available | {name}
            reads = _guard_expression_reads((final,), available, reads, expression_names)
            if reads is None:
                return None
            writable = {local: spec for local, spec in locals_.items() if local != name}
            paths = _guard_index_block(statement['body'], available, reads, writable, expression_names,
                                       tick, max_depth, depth + 1)
            if paths is None:
                return None
            body_available, _, body_returns = paths
            return_reads = _intersect_paths(return_reads, body_returns)
            # The body can be skipped, and runtime clears the counter on exit.
            available = _intersect_paths(available, body_available) - {name}
            continue
        if kind == 'repeat':
            paths = _guard_index_block(statement['body'], available, reads, locals_, expression_names,
                                       tick, max_depth, depth + 1)
            if paths is None:
                return None
            available, reads, body_returns = paths
            return_reads = _intersect_paths(return_reads, body_returns)
            if available is None:
                return None, None, return_reads
            # A continuing path reaches the UNTIL test after at least one body.
            reads = _guard_expression_reads(args, available, reads, expression_names, repeat_condition=True)
            if reads is None:
                return None
            continue
        if kind not in ('assign', 'if', 'select', 'while', 'return'):
            return None
        if kind == 'select':
            expressions = (args[0], *(label for _, label in select_case_labels(statement)))
        else:
            expressions = (args[-1],)
        reads = _guard_expression_reads(expressions, available, reads, expression_names)
        if reads is None:
            return None
        if kind == 'return':
            return None, None, _intersect_paths(return_reads, reads)
        if kind == 'assign':
            destination = args[0]
            local = destination['value']
            if destination['kind'] != 'name' or local not in locals_:
                return None
            available = available | {local}
            continue

        if kind == 'if':
            branches = (statement['body'], statement['alternate'])
        elif kind == 'while':
            # The first test can exit before any assignment in the body.
            branches = (statement['body'], ())
        else:
            branches = tuple(arm for _, _, arm in args[1])
            if statement['has_else']:
                branches += (statement['alternate'],)
            # With no ELSE, an unmatched selector fails during concrete evaluation.
        joined_available = joined_reads = None
        for branch in branches:
            paths = _guard_index_block(branch, available, reads, locals_, expression_names,
                                       tick, max_depth, depth + 1)
            if paths is None:
                return None
            branch_available, branch_reads, branch_returns = paths
            return_reads = _intersect_paths(return_reads, branch_returns)
            joined_available = _intersect_paths(joined_available, branch_available)
            joined_reads = _intersect_paths(joined_reads, branch_reads)
        if joined_available is None:
            return None, None, return_reads
        available, reads = joined_available, joined_reads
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

    def expression_names(expression, required, *, repeat_condition):
        return guard_index_names(
            (expression,), target['routines'], pure_builtins, tick=tick, max_depth=max_depth,
            checked_routine=lambda nested: check_routine(nested, target, active), required=required,
            repeat_condition=repeat_condition)

    paths = _guard_index_block(body, parameters.keys() | constants.keys(), set(), locals_, expression_names,
                               tick, max_depth)
    if paths is None:
        return None
    falls_through, _, reads = paths
    if falls_through is not None or reads is None:
        return None
    optional_references = set()
    for formal, mode, actual in zip(parameters, modes, call['args'], strict=True):
        if mode == 'reference':
            while actual['kind'] == 'group':
                actual = actual['args'][0]
            if actual['kind'] not in ('name', 'field', 'index'):
                return None
            if formal not in reads:
                optional_references.add(formal)
        elif mode != 'value':
            return None
    return GuardIndexRoutine(parameters, routine['result'], constants, locals_, body, frozenset(optional_references))


def comparison_paths(bounds, operator, limit, *, real=False):
    """Yield feasible truth values and inclusive numeric intervals."""
    if not real and type(limit) is float:
        # Pythonic REAL represents every KAREL INTEGER exactly.
        if operator in ('=', '<>') and not limit.is_integer():
            yield operator == '<>', bounds
            return
        limit = math.ceil(limit) if operator in ('<', '>=') else math.floor(limit)
    lower, upper = bounds
    before = math.nextafter(limit, -math.inf) if real else limit - 1
    after = math.nextafter(limit, math.inf) if real else limit + 1
    if operator in ('=', '<>'):
        equal = operator == '='
        intervals = ((equal, limit, limit), (not equal, lower, before), (not equal, after, upper))
    elif operator in ('<', '<='):
        intervals = ((True, lower, before), (False, limit, upper)) if operator == '<' else (
            (True, lower, limit), (False, after, upper))
    else:
        intervals = ((True, after, upper), (False, lower, limit)) if operator == '>' else (
            (True, limit, upper), (False, lower, before))
    for selected, lo, hi in intervals:
        lo, hi = max(lo, lower), min(hi, upper)
        if lo <= hi:
            yield selected, (lo, hi)


def affine_comparison_paths(left, right, operator, left_projection, right_projection):
    """Partition the left value when both integers use the same source."""
    left_sign, left_offset = left_projection
    right_sign, right_offset = right_projection
    if left_sign == right_sign:
        delta = left_offset - right_offset
        bounds = max(left[0], right[0] + delta), min(left[1], right[1] + delta)
        if bounds[0] <= bounds[1]:
            selected, _ = next(comparison_paths((left_offset, left_offset), operator, right_offset))
            yield selected, bounds
        return

    # With opposite signs the right value is the sum of the offsets minus the left.
    total = left_offset + right_offset
    low, high = max(left[0], total - right[1]), min(left[1], total - right[0])
    if low > high:
        return
    for selected, (lower, upper) in comparison_paths((2 * low, 2 * high), operator, total):
        low, high = (lower + 1) // 2, upper // 2
        if low <= high:
            yield selected, (low, high)


def real_pair_comparison_paths(left, operator, right):
    """Enclose each value separately after a comparison between two ranges."""
    if right[0] == right[1]:
        for selected, part in comparison_paths(left, operator, right[0], real=True):
            yield selected, part, right
        return
    if left[0] == left[1]:
        for selected, part in comparison_paths(right, REVERSED_COMPARISONS[operator], left[0], real=True):
            yield selected, left, part
        return

    def ordered_range(bounds, comparison, other):
        limit = other[1] if comparison in ('<', '<=') else other[0]
        return next((part for matches, part in comparison_paths(bounds, comparison, limit, real=True)
                     if matches), None)

    for selected, comparison in ((True, operator), (False, NEGATED_COMPARISONS[operator])):
        if comparison == '=':
            low, high = max(left[0], right[0]), min(left[1], right[1])
            if low <= high:
                yield selected, (low, high), (low, high)
        elif comparison == '<>':
            if left[0] != left[1] or right[0] != right[1] or left[0] != right[0]:
                yield selected, left, right
        else:
            first = ordered_range(left, comparison, right)
            second = ordered_range(right, REVERSED_COMPARISONS[comparison], left)
            if first is not None and second is not None:
                yield selected, first, second


def _round_trunc_sum_interval(total):
    """Invert ROUND(x) + TRUNC(x) at one integer sum."""
    truncated = total // 2 if total >= 0 else -(-total // 2)
    return round_trunc_cell(truncated, total - truncated)


def round_trunc_comparison_paths(bounds, operator, left, right):
    """Compare offsets or reflections of ROUND and TRUNC of the same REAL."""
    left_operation, left_sign, left_offset = left
    _, right_sign, right_offset = right
    lower, upper = bounds
    offset = right_offset - left_offset
    if left_sign != right_sign:
        # Reflections compare the monotone integer sum to a fixed threshold.
        comparison = operator if left_sign == 1 else REVERSED_COMPARISONS[operator]
        sums = (round(lower) + math.trunc(lower), round(upper) + math.trunc(upper))
        for selected, (first, last) in comparison_paths(sums, comparison, left_sign * offset):
            low = max(lower, _round_trunc_sum_interval(first)[0])
            high = min(upper, _round_trunc_sum_interval(last)[1])
            if low <= high:
                yield selected, (low, high)
        return

    # Both operations give zero through the half-unit ties around zero.
    # Outside that interval, their difference is at most one toward the argument's sign.
    direction = left_sign if left_operation == 'ROUND' else -left_sign
    comparison = operator if direction == 1 else REVERSED_COMPARISONS[operator]
    negative = (lower, min(upper, math.nextafter(-0.5, -math.inf)))
    zero = (max(lower, -0.5), min(upper, 0.5))
    positive = (max(lower, math.nextafter(0.5, math.inf)), upper)
    for interval, differences in ((negative, (-1, 0)), (zero, (0, 0)), (positive, (0, 1))):
        if interval[0] > interval[1]:
            continue
        cases = tuple(comparison_paths(differences, comparison, direction * offset))
        if all(selected == cases[0][0] for selected, _ in cases):
            yield cases[0][0], interval
            continue
        for selected, (first, last) in cases:
            for difference in range(first, last + 1):
                feasible = round_trunc_difference_range(interval, difference)
                if feasible is not None:
                    yield selected, feasible


def guard_paths(guard, flow, required, read, tick):
    """Yield each feasible path and the inputs its evaluated operands read."""
    # Keep checked address captures inside one read-only guard. Branch code
    # can write a subscript or its port and must evaluate the next guard anew.
    for selected, branch, inputs, _ in _guard_paths(guard, flow, required, {}, read, tick):
        yield selected, branch, inputs


def _guard_paths(guard, flow, required, addresses, read, tick):
    tick()
    if isinstance(guard, (GuardRead, GuardComparison)):
        yield from read(guard, flow, required, addresses)
    elif type(guard) is bool:
        yield guard, flow, required, addresses
    elif guard.operator == 'NOT':
        for selected, branch, inputs, captured in _guard_paths(guard.left, flow, required, addresses, read, tick):
            yield not selected, branch, inputs, captured
    else:
        skip_rhs = guard.operator == 'OR'
        for selected, branch, inputs, captured in _guard_paths(guard.left, flow, required, addresses, read, tick):
            if selected == skip_rhs:
                yield selected, branch, inputs, captured
            else:
                yield from _guard_paths(guard.right, branch, inputs, captured, read, tick)
