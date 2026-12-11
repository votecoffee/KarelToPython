"""Reserve named task storage from bounded address expressions in linked plans."""

from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import product

from . import runtime as rt
from .compiler_language import BUILTIN_SIGNATURES, INTEGRAL_TYPES
from .dynamic import NAMED_GLOBAL_ROOT, named_path_step
from .input_task_segments import _ungroup, resolve_routine, variable_task_signature
from .input_value_conversions import (
    BOUNDED_INTEGER_BINARY, BOUNDED_INTEGER_UNARY, BOUNDED_TEXT_BUILTINS, MAX_SERVICE_CASES, SCALARS,
    bounded_operator_choices, bounded_text_builtin_choices,
    merge_scalar_choices, ordinary_scalar_addresses,
)
from .storage import collection_array_cost, tuple_spec


@dataclass(frozen=True)
class _OperandCell:
    program: str
    routine: str | None
    name: str | None  # A routine result has no variable name.


@dataclass(frozen=True)
class _OperandRoutine:
    result: _OperandCell | None
    parameters: tuple[_OperandCell | None, ...]


@dataclass(frozen=True)
class _ScalarOperation:
    name: str
    arguments: tuple


_ADDRESS_OPERAND_TYPES = frozenset((*INTEGRAL_TYPES, 'STRING'))


def _name_text(value):
    return type(value) is str and value.isascii() and len(value) <= 254


def _operand_literal(value):
    return _name_text(value) or type(value) is int and value.bit_length() <= 64


def _operand_bindings(program, routine, types, constants):
    bindings = {name: _OperandCell(program, routine, name)
                for name, spec in types.items() if spec[0] in _ADDRESS_OPERAND_TYPES}
    bindings.update({name: value for name, value in constants.items()
                     if name not in types and _operand_literal(value)})
    return bindings


def _operand_routines(plan, linked_plans, tick):
    routines = dict.fromkeys(plan['routines'])
    for name, interface in plan['routines'].items():
        tick()
        result = interface['result']
        if not (result and result[0] in _ADDRESS_OPERAND_TYPES
                or any(spec[0] in _ADDRESS_OPERAND_TYPES for _, spec in interface['parameters'])):
            continue
        owner, definition = resolve_routine(plan, linked_plans, name, interface)
        if definition is None:
            continue
        program = owner['program']
        result_cell = _OperandCell(program, name, None) if result and result[0] in _ADDRESS_OPERAND_TYPES else None
        parameters = tuple(_OperandCell(program, name, formal) if spec[0] in _ADDRESS_OPERAND_TYPES else None
                           for formal, spec in definition['parameters'])
        routines[name] = _OperandRoutine(result_cell, parameters)
    return routines


def _operand_routine(call, routines):
    routine = routines.get(call['value'])
    if routine is not None and len(call['args']) == len(routine.parameters):
        return routine
    return None


def _operand_expression(operand, bindings, routines, tick):
    operand = _ungroup(operand)
    tick()
    kind, value = operand['kind'], operand['value']
    if kind == 'name':
        return bindings.get(value)
    if kind == 'literal' and _operand_literal(value):
        return value
    if kind == 'call':
        if value in routines:
            routine = _operand_routine(operand, routines)
            return routine.result if routine is not None else None
        if value not in BOUNDED_TEXT_BUILTINS and value != 'ABS':
            return None
        if len(operand['args']) != len(BUILTIN_SIGNATURES[value][0]):
            return None
    elif not (kind == 'binary' and value in BOUNDED_INTEGER_BINARY
              or kind == 'unary' and value in BOUNDED_INTEGER_UNARY):
        return None
    arguments = tuple(_operand_expression(arg, bindings, routines, tick) for arg in operand['args'])
    if all(argument is not None for argument in arguments):
        return _ScalarOperation(value, arguments)
    return None


def _expression_cells(expression):
    if isinstance(expression, _OperandCell):
        yield expression
    elif isinstance(expression, _ScalarOperation):
        for operand in expression.arguments:
            yield from _expression_cells(operand)


def _operand_choices(expression, cells, tick):
    tick()
    if isinstance(expression, _OperandCell):
        return cells.get(expression, ())
    if type(expression) in (int, str):
        return (expression,)
    if isinstance(expression, _ScalarOperation):
        arguments = tuple(_operand_choices(arg, cells, tick) for arg in expression.arguments)
        try:
            if expression.name in BOUNDED_TEXT_BUILTINS:
                return bounded_text_builtin_choices(expression.name, arguments)
            return bounded_operator_choices(expression.name, arguments)
        except (rt.KarelRuntimeError, ArithmeticError, ValueError, TypeError):
            return ()
    return ()


def _operand_candidates(assignments, transfers, tick):
    """Find bounded address candidates without evaluating control flow or calls."""
    needed = {cell for _, owner, path in transfers for operand in (owner, path)
              for cell in _expression_cells(operand)}
    if not needed:
        return {}
    definitions = defaultdict(list)
    for index, (target, _) in enumerate(assignments):
        definitions[target].append(index)
    # Only solve expressions that can contribute to a named service argument.
    reachable = set()
    dependents = defaultdict(set)
    while needed:
        target = needed.pop()
        for index in definitions.pop(target, ()):
            reachable.add(index)
            for cell in _expression_cells(assignments[index][1]):
                tick()
                dependents[cell].add(index)
                needed.add(cell)
    cells = {}
    pending = deque(sorted(reachable))
    queued = set(pending)
    while pending:
        index = pending.popleft()
        queued.remove(index)
        target, expression = assignments[index]
        previous = cells.get(target)
        if previous == ():
            continue  # The possible values exceeded the scalar choice budget.
        choices = _operand_choices(expression, cells, tick)
        if not choices:
            continue
        combined = merge_scalar_choices((previous, choices)) if previous else choices
        if combined != previous:
            cells[target] = combined
            for dependent in sorted(dependents[target] - queued):
                pending.append(dependent)
                queued.add(dependent)
    return cells


def _collect_expressions(plan, body, bindings, routines, result, assignments, transfers, tick):
    def expression(node):
        return _operand_expression(node, bindings, routines, tick)

    def bind(cell, operand):
        if cell is not None and (source := expression(operand)) is not None:
            assignments.append((cell, source))

    pending = list(body)
    while pending:
        node = pending.pop()
        tick()
        if type(node) is list:
            pending.extend(node)
            continue
        if type(node) is not dict or 'kind' not in node:
            continue
        kind, args = node['kind'], node['args']
        if kind == 'assign' and args[0]['kind'] == 'name':
            cell = bindings.get(args[0]['value'])
            if isinstance(cell, _OperandCell):
                bind(cell, args[1])
        elif kind == 'return' and args:
            bind(result, args[0])
        elif kind == 'call' and 'value' in node:
            if variable_task_signature(plan, node):
                owner, path = map(expression, args[1:3])
                if owner is not None and path is not None:
                    transfers.append((plan['program'], owner, path))
            routine = _operand_routine(node, routines)
            if routine is not None:
                for formal, actual in zip(routine.parameters, args):
                    bind(formal, actual)
        pending.extend(node[field] for field in ('args', 'body', 'alternate') if node.get(field))


def _candidate_expressions(linked_plans, tick):
    assignments, transfers = [], []
    for plan in linked_plans.values():
        if plan.get('status') != 'available':
            continue
        program = plan['program']
        globals_ = _operand_bindings(program, None, plan['types'], plan['constants'])
        routines = _operand_routines(plan, linked_plans, tick)
        _collect_expressions(plan, plan['body'], globals_, routines, None, assignments, transfers, tick)
        for name, routine in plan['routines'].items():
            if routine['external']:
                continue
            local_types = routine['types'] | dict(routine['parameters'])
            constants = routine['constants']
            shadowed = local_types.keys() | constants.keys()
            bindings = {name: cell for name, cell in globals_.items() if name not in shadowed}
            bindings.update(_operand_bindings(program, name, local_types, constants))
            checked = routines.get(name)
            result = checked.result if checked is not None else None
            _collect_expressions(plan, routine['body'], bindings, routines, result,
                                        assignments, transfers, tick)
    return _operand_candidates(assignments, transfers, tick), transfers


def _task_named_data_selection(spec, rest, tick):
    """Resolve ordinary data and saved PATH record positions from their schema."""
    if spec is None:
        return None
    spec = tuple_spec(spec)
    root_path = rt.array_leaf_spec(spec)[0] == 'PATH'
    parts = []
    path_cell = None
    while rest and spec:
        tick()
        step = named_path_step(rest)
        if step is None:
            return None
        kind, selector, consumed = step
        rest = rest[consumed:]
        if kind == 'field':
            if spec[0] == 'PATH':
                if not root_path or path_cell is not None:
                    return None
                path_cell = tuple(parts)
                parts.append(('index', 0))
                spec = spec[2]
            if spec is None or spec[0] != 'STRUCTURE':
                return None
            spec = dict(spec[2]).get(selector)
            parts.append(('field', selector))
            continue
        if spec[0] not in ('ARRAY', 'PATH'):
            return None
        dimensions = rt.array_dimensions(spec)
        count = len(selector)
        if any(type(size) is not int or not 1 <= index <= size for index, size in zip(selector, dimensions)):
            return None
        indexes = tuple(('index', index) for index in selector)
        if (spec[0] == 'PATH' and count == 1 or rt.collection_array_node_type(spec, count) is not None):
            record = selector[-1]
            if not root_path or path_cell is not None or not 0 <= record <= 32767:
                return None
            path_cell = (*parts, *indexes[:-1])
            path = rt.array_leaf_spec(spec)
            spec = path[2] if record == 0 else path[1] or rt.PREDEFINED_STRUCTURES['STD_PTH_NODE']
        else:
            try:
                prefix = rt.array_prefix_type(spec, count) if not rest else None
                spec = prefix or rt.indexed_type(spec, count)
            except rt.KarelRuntimeError:
                return None
        parts.extend(indexes)
    return (tuple(parts), spec, path_cell) if spec else None


def collection_prefix_container(spec, depth):
    """Locate the ARRAY component that owns an incomplete flat subscript."""
    start = 0
    while spec and spec[0] == 'ARRAY' and start < depth:
        shape = spec[1]
        rank = len(shape) if type(shape) in (list, tuple) else 1
        if start < depth < start + rank:
            return start, spec
        start += rank
        spec = spec[2]
    return None


def _collection_array_offsets(spec, tick, limit):
    try:
        units = collection_array_cost(spec)
    except ValueError:
        return None
    if units > limit:
        return None
    dimensions = rt.array_dimensions(spec)
    offsets = []
    for indexes in product(*(range(1, size + 1) for size in dimensions)):
        tick()
        offsets.append(tuple(('index', index) for index in indexes))
    return offsets


def task_named_storage_addresses(linked_plans, tick, *, limit):
    """Return shared scalars, aggregate views, PATH records, and collection cells."""
    imported = {name: {local for local, _, _ in plan.get('imports', ())}
                for name, plan in linked_plans.items()}
    cells, transfers = _candidate_expressions(linked_plans, tick)
    selections = {}
    for caller, owner_expr, path_expr in transfers:
        owners, names = (_operand_choices(expression, cells, tick) for expression in (owner_expr, path_expr))
        if len(owners) * len(names) > MAX_SERVICE_CASES:
            continue
        for owner, name in product(owners, names):
            tick()
            if not (_name_text(owner) and _name_text(name)):
                continue
            program, name = owner.upper() or caller, name.upper()
            root = NAMED_GLOBAL_ROOT.match(name)
            if root is None or program not in imported or root[0] in imported[program]:
                continue
            target = linked_plans[program]
            spec = target.get('types', {}).get(root[0]) if target.get('status') == 'available' else None
            selection = _task_named_data_selection(spec, name[root.end():], tick)
            if selection is not None:
                parts, selected, path_cell = selection
                container = (collection_prefix_container(tuple_spec(spec), len(parts))
                             if rt.collection_array_type(selected) else None)
                selections[program, root[0], parts] = selected, path_cell, container

    cells = {key for key, (spec, _, _) in selections.items() if spec[0] in SCALARS}
    whole_paths = {key for key, (spec, _, _) in selections.items() if spec[0] == 'PATH'}
    queues = {key for key, (spec, _, _) in selections.items() if spec[0] == 'QUEUE_TYPE'}
    if len(cells) + len(whole_paths) + len(queues) > limit:
        return frozenset(), frozenset(), frozenset(), frozenset(), frozenset()
    paths = {(*key[:2], path_cell) for key, (spec, path_cell, _) in selections.items()
             if spec[0] in SCALARS and path_cell is not None}
    aggregates = set()
    for (program, root, parts), (spec, path_cell, container) in selections.items():
        if spec[0] not in ('ARRAY', 'STRUCTURE'):
            continue
        if spec[0] == 'ARRAY' and rt.collection_array_type(spec):
            # A collection prefix is bounded by the contents of its containing bank.
            depth, storage = container if container is not None else (len(parts), spec)
            offsets = _collection_array_offsets(storage, tick, limit)
            if offsets is not None:
                members = {(program, root, parts[:depth] + offset) for offset in offsets}
                collection = whole_paths if rt.array_leaf_spec(spec)[0] == 'PATH' else queues
                used = len(cells) + len(whole_paths) + len(queues)
                if used + len(members - collection) <= limit:
                    collection.update(members)
                    aggregates.add((program, root, parts))
            continue
        footprint = ordinary_scalar_addresses(spec, limit=limit, tick=tick)
        if footprint is None:
            continue
        members = {(program, root, parts + address) for address in footprint}
        if len(cells) + len(whole_paths) + len(queues) + len(members - cells) <= limit:
            cells.update(members)
            aggregates.add((program, root, parts))
            if path_cell is not None:
                paths.add((program, root, path_cell))
    return frozenset(cells), frozenset(aggregates), frozenset(paths), frozenset(whole_paths), frozenset(queues)
