"""Capture FOR storage and check live aliases before evaluating bounds."""

from bisect import bisect_left

from .variable_archives import cells, ordinary


INTEGRAL_COUNTERS = (('INTEGER',), ('BYTE',), ('SHORT',))


def path_counter_root(spec):
    """Recognize a logical PATH root or a bank of PATH descriptors."""
    from . import runtime as rt

    return rt.collection_type(spec) and spec[0] == 'PATH' or rt.path_array_io_type(spec)


def data_counter_root(spec):
    """Recognize ordinary declared integral, ARRAY or STRUCTURE storage."""
    from . import runtime as rt

    return _ordinary_output_type(spec) and spec[0] in ('INTEGER', 'BYTE', 'SHORT', 'ARRAY', 'STRUCTURE')


def _ordinary_output_type(spec):
    from . import runtime as rt

    return (type(spec) is tuple and bool(spec) and spec[0] not in ('FILE', 'PATH', 'QUEUE_TYPE')
            and not rt.resource_array_type(spec) and rt.aggregate_write_type(spec))


def for_output_type(spec):
    """Check which writable formal types have a bounded storage proof."""
    from . import runtime as rt

    if type(spec) is not tuple or not spec:
        return False
    return rt.file_storage_type(spec) or path_counter_root(spec) or rt.queue_io_type(spec) or _ordinary_output_type(spec)


def _validate_collection(spec, value, line):
    from . import runtime as rt

    if spec[0] == 'ARRAY':
        rt.collection_array_source_value(spec, value, line, source_spec=spec)
    else:
        rt.collection_source_value(spec, value, line, source_spec=spec)


def _queue_overlaps(value, root_cells, line):
    """Check an existing queue backing window against protected physical cells."""
    from . import runtime as rt

    root_indexes = {}
    for storage, key in root_cells:
        if type(key) is int:
            root_indexes.setdefault(storage, []).append(key)
    for indexes in root_indexes.values():
        indexes.sort()

    pending = [value]
    while pending:
        item = pending.pop()
        if type(item) is rt.Array:
            pending.extend(item.values)
            continue
        # Distinct descriptors can share an empty list in host-supplied storage.
        if (id(item.entries), 'path_nodes') in root_cells:
            return True
        witness = rt._queue_buffer_witness(item.buffer, line)
        if witness is not None:
            _, _, storage, start, size, _ = witness
            indexes = root_indexes.get(storage, ())
            first = bisect_left(indexes, start)
            if first < len(indexes) and indexes[first] < start + size:
                return True
    return False


def path_for_reference(root, spec, target, line=None, *, state=None, writable_formals=(),
                       written_globals=(), before_selector=False):
    """Check an owned PATH counter or a leaf of its bank."""
    return _checked_reference(root, spec, target, line, state, writable_formals,
                              label='PATH FOR', path_root=True, written_globals=written_globals,
                              before_selector=before_selector)


def data_for_reference(root, spec, target, line=None, *, state=None, writable_formals=(),
                       written_globals=(), before_selector=False):
    """Check an owned data counter used by a parameterized routine."""
    return _checked_reference(root, spec, target, line, state, writable_formals,
                              label='Global FOR', path_root=False, written_globals=written_globals,
                              before_selector=before_selector)


def formal_for_reference(root, formal_spec, target, line=None, *, state, writable_formals=(),
                         written_globals=(), before_selector=False):
    """Check the actual caller storage and the current task's deferred callbacks."""
    from . import runtime as rt

    if not ordinary(root) or not rt.parameter_accepts(formal_spec, root.spec):
        raise rt.KarelRuntimeError('Formal FOR requires an ordinary matching argument reference', line)
    return _checked_reference(root, root.spec, target, line, state, writable_formals,
                              label='Formal FOR', path_root=path_counter_root(root.spec), ownership='argument',
                              written_globals=written_globals, before_selector=before_selector)


def imported_for_reference(root, spec, target, line=None, *, state, import_binding,
                           writable_formals=(), written_globals=(), before_selector=False):
    """Verify the linked owner of an imported counter before evaluating its bounds."""
    from . import runtime as rt

    local, owner, foreign = import_binding
    source = state.execution.variables.programs.get(owner.upper())
    error = f'Imported FOR requires linked variable {local} FROM {owner}'
    if source is None or state.values.get(local) is not root or foreign not in source.types or not ordinary(root):
        raise rt.KarelRuntimeError(error, line)
    origin = source.reference(foreign, line, global_only=True)
    if not ordinary(origin) or origin.spec != spec or origin.storage is not root.storage or origin.key != root.key:
        raise rt.KarelRuntimeError(error, line)
    return _checked_reference(root, spec, target, line, state, writable_formals,
                              label='Imported FOR', path_root=path_counter_root(spec), ownership='linked',
                              written_globals=written_globals, before_selector=before_selector)


def _check_callbacks(state, line, label):
    from . import runtime as rt

    current = state
    while current is not None:
        if any(handler['enabled'] for handler in current._handlers.values()):
            raise rt.KarelRuntimeError(f'{label} cannot verify an enabled condition handler in this task', line)
        current = current._budget_parent
    motion = state.execution.motion
    if motion is not None and motion.has_pending_callbacks(state):
        raise rt.KarelRuntimeError(f'{label} cannot verify pending motion callbacks in this task', line)


def _checked_reference(root, spec, target, line, state, writable_formals, *, label, path_root,
                       written_globals=(), ownership='owned', before_selector=False):
    from . import runtime as rt

    eligible = path_counter_root(spec) if path_root else data_counter_root(spec)
    valid_target = target is None if before_selector else ordinary(target) and target.spec in INTEGRAL_COUNTERS
    if not rt._pythonic() or not eligible or not ordinary(root) or root.spec != spec or not valid_target:
        raise rt.KarelRuntimeError(f'{label} requires {ownership} storage and an ordinary integral leaf', line)
    if before_selector or ownership != 'owned':
        _check_callbacks(state, line, label)
    root_value = root.raw()
    if path_root:
        _validate_collection(spec, root_value, line)
    elif spec[0] in ('ARRAY', 'STRUCTURE'):
        rt._aggregate_value(spec, root_value, line, allow_partial=True)

    claims = state.execution._timer_claims if state is not None else ()
    check_aliases = bool(writable_formals or written_globals)
    root_cells = set()
    # The early check protects selector effects before a target cell exists.
    found = before_selector

    def visit(schema, value, storage, key, *, ordinary_leaf=True):
        nonlocal found
        cell = (id(storage), key)
        if check_aliases:
            root_cells.add(cell)
        if ordinary_leaf and schema in INTEGRAL_COUNTERS:
            if schema == rt.INTEGER and cell in claims:
                raise rt.KarelRuntimeError(f'{label} root overlaps a connected timer', line)
            found = found or storage is target.storage and key == target.key and schema == target.spec
        elif value is rt.UNINITIALIZED or value is rt.UNKNOWN_BYTE:
            return
        elif schema[0] == 'PATH':
            if check_aliases:
                root_cells.update(((id(value), 'aggregate'), (id(value.nodes), 'path_nodes')))
            if schema[2] is not None:
                visit(schema[2], value.data, vars(value), 'data')
            for index, node in enumerate(value.nodes):
                visit(value.node_spec, node, value.nodes, index)
        elif schema[0] == 'ARRAY':
            values = value.values
            for index, child in enumerate(values):
                backing, member = values.location(index) if type(values) is rt._ArrayWindow else (values, index)
                visit(schema[2], child, backing, member, ordinary_leaf=ordinary_leaf)
        elif schema[0] == 'JOINTPOS' and check_aliases:
            root_cells.update((id(value.values), index) for index in range(len(value.values)))
        elif schema[0] in rt.RECORD_TYPES:
            ordinary_fields = ordinary_leaf and schema[0] not in ('CONFIG', *rt.ASSOCIATION_TYPES)
            if ordinary_fields or check_aliases:
                for name, field in rt.record_fields(schema):
                    visit(field, value.values[name], value.values, name, ordinary_leaf=ordinary_fields)

    visit(spec, root_value, root.storage, root.key)
    if not found:
        raise rt.KarelRuntimeError(f'{label} requires a matching integral cell in its current {ownership} root', line)
    writable_globals = tuple((name, state.reference(name, line, global_only=True)) for name in written_globals)
    for kind, outputs in (('parameter', writable_formals), ('global', writable_globals)):
        for name, output in outputs:
            if not ordinary(output) or not for_output_type(output.spec):
                raise rt.KarelRuntimeError(f'{label} writable {kind} {name} requires ordinary data, collection or FILE storage', line)
            if _storage_overlaps(output, root_cells, line):
                raise rt.KarelRuntimeError(f'{label} root overlaps writable {kind} {name}', line)
    return target


def _storage_overlaps(output, root_cells, line):
    from . import runtime as rt

    spec, value = output.spec, output.raw()
    queue_output = rt.queue_io_type(spec)
    if spec == ('FILE',):
        if type(value) is not rt.FileHandle:
            raise rt.KarelRuntimeError('FOR writable FILE requires an exact descriptor', line)
        return (id(output.storage), output.key) in root_cells
    if rt.file_storage_type(spec):
        rt._validate_resource_array_storage(value, spec, line)
    elif path_counter_root(spec) or queue_output:
        _validate_collection(spec, value, line)
        if queue_output and _queue_overlaps(value, root_cells, line):
            return True
    elif spec[0] in ('ARRAY', 'JOINTPOS', *rt.RECORD_TYPES):
        rt._aggregate_value(spec, value, line, allow_partial=True)
    else:
        return (id(output.storage), output.key) in root_cells
    return not root_cells.isdisjoint(cells(output))
