"""Capture owned FOR storage and check live aliases before evaluating bounds."""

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

    return path_counter_root(spec) or rt.queue_io_type(spec) or _ordinary_output_type(spec)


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


def path_for_reference(root, spec, target, line=None, *, state=None, writable_formals=()):
    """Check an owned PATH counter or a leaf of its bank."""
    return _owned_reference(root, spec, target, line, state, writable_formals, path_root=True)


def data_for_reference(root, spec, target, line=None, *, state=None, writable_formals=()):
    """Check an owned data counter used by a parameterized routine."""
    return _owned_reference(root, spec, target, line, state, writable_formals, path_root=False)


def _owned_reference(root, spec, target, line, state, writable_formals, *, path_root):
    from . import runtime as rt

    label = 'PATH FOR' if path_root else 'Global FOR'
    eligible = path_counter_root(spec) if path_root else data_counter_root(spec)
    if (not rt._pythonic() or not eligible or not ordinary(root) or root.spec != spec
            or not ordinary(target) or target.spec not in INTEGRAL_COUNTERS):
        raise rt.KarelRuntimeError(f'{label} requires owned storage and an ordinary integral leaf', line)
    root_value = root.raw()
    if path_root:
        _validate_collection(spec, root_value, line)
    elif spec[0] in ('ARRAY', 'STRUCTURE'):
        rt._aggregate_value(spec, root_value, line, allow_partial=True)

    claims = state.execution._timer_claims if state is not None else ()
    root_cells = set()
    found = False

    def visit(schema, value, storage, key, *, ordinary_leaf=True):
        nonlocal found
        cell = (id(storage), key)
        if writable_formals:
            root_cells.add(cell)
        if ordinary_leaf and schema in INTEGRAL_COUNTERS:
            if schema == rt.INTEGER and cell in claims:
                raise rt.KarelRuntimeError(f'{label} root overlaps a connected timer', line)
            found = found or storage is target.storage and key == target.key and schema == target.spec
        elif value is rt.UNINITIALIZED or value is rt.UNKNOWN_BYTE:
            return
        elif schema[0] == 'PATH':
            if writable_formals:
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
        elif schema[0] == 'JOINTPOS' and writable_formals:
            root_cells.update((id(value.values), index) for index in range(len(value.values)))
        elif schema[0] in rt.RECORD_TYPES:
            ordinary_fields = ordinary_leaf and schema[0] not in ('CONFIG', *rt.ASSOCIATION_TYPES)
            if ordinary_fields or writable_formals:
                for name, field in rt.record_fields(schema):
                    visit(field, value.values[name], value.values, name, ordinary_leaf=ordinary_fields)

    visit(spec, root_value, root.storage, root.key)
    if not found:
        raise rt.KarelRuntimeError(f'{label} requires a matching integral cell in its current owned root', line)
    for name, formal in writable_formals:
        if not ordinary(formal) or not for_output_type(formal.spec):
            raise rt.KarelRuntimeError(f'{label} writable parameter {name} requires ordinary data or collection storage', line)
        queue_output = rt.queue_io_type(formal.spec)
        queue_overlap = False
        if path_counter_root(formal.spec) or queue_output:
            value = formal.raw()
            _validate_collection(formal.spec, value, line)
            queue_overlap = queue_output and _queue_overlaps(value, root_cells, line)
            touched = cells(formal)
        elif formal.spec[0] in ('ARRAY', 'JOINTPOS', *rt.RECORD_TYPES):
            rt._aggregate_value(formal.spec, formal.raw(), line, allow_partial=True)
            touched = cells(formal)
        else:
            touched = ((id(formal.storage), formal.key),)
        if queue_overlap or not root_cells.isdisjoint(touched):
            raise rt.KarelRuntimeError(f'{label} root overlaps writable parameter {name}', line)
    return target
