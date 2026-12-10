"""Plan queue content changes before the caller publishes to storage."""

_QUEUE = ('r', 'QUEUE_TYPE')
_BUFFER = ('r', 'INT_ARRAY')
_INPUT = ('i', 'INTEGER')
_OUTPUT = ('o', 'INTEGER')

QUEUE_SIGNATURES = {
    'INIT_QUEUE': (_QUEUE,),
    'APPEND_QUEUE': (_INPUT, _QUEUE, _BUFFER, _OUTPUT, _OUTPUT),
    'INSERT_QUEUE': (_INPUT, _INPUT, _QUEUE, _BUFFER, _OUTPUT),
    'DELETE_QUEUE': (_INPUT, _QUEUE, _BUFFER, _OUTPUT),
    'MODIFY_QUEUE': (_INPUT, _INPUT, _QUEUE, _BUFFER, _OUTPUT),
    'GET_QUEUE': (_QUEUE, _BUFFER, _OUTPUT, _OUTPUT, _OUTPUT),
    'COPY_QUEUE': (_QUEUE, _BUFFER, _INPUT, _INPUT, _BUFFER, _OUTPUT, _OUTPUT),
}
QUEUE_EDIT_INPUTS = {
    name: signature.index(_QUEUE)
    for name, signature in QUEUE_SIGNATURES.items()
    if name not in ('INIT_QUEUE', 'COPY_QUEUE')
}


QUEUE_VALUE_EDITS = frozenset(('APPEND_QUEUE', 'INSERT_QUEUE', 'MODIFY_QUEUE'))

QUEUE_OK = 0
QUEUE_ENTRY_NOT_FOUND = 1


def _entry_index(entries, entry_id):
    return next((index for index, (number, _) in enumerate(entries) if number == entry_id), None)


def plan_queue_edit(name, snapshot, sequence, capacity, inputs, line=None, *, editable_payload=None):
    """Return entries, sequence, and writes relative to the output arguments."""
    from . import runtime as rt

    def payload():
        value = inputs[0]
        if editable_payload is not None and value is editable_payload:
            return value
        return rt.integer(value, line)

    entries = list(snapshot)
    outputs = []
    status = QUEUE_OK
    if name in ('APPEND_QUEUE', 'INSERT_QUEUE'):
        if len(entries) >= capacity:
            status = 2
        else:
            index = len(entries) if name == 'APPEND_QUEUE' else _entry_index(entries, inputs[1])
            if index is None:
                status = QUEUE_ENTRY_NOT_FOUND
            else:
                sequence = rt.checked(('INTEGER',), sequence + 1, line)
                entries.insert(index, (sequence, payload()))
                if name == 'APPEND_QUEUE':
                    outputs.append((0, sequence))
    elif name == 'GET_QUEUE':
        if entries:
            entry_id, value = entries.pop(0)
            outputs.extend(((0, value), (1, entry_id)))
        else:
            status = 61002
    else:
        entry_id = inputs[0] if name == 'DELETE_QUEUE' else inputs[1]
        index = _entry_index(entries, entry_id)
        if index is None:
            status = QUEUE_ENTRY_NOT_FOUND
        elif name == 'DELETE_QUEUE':
            del entries[index]
        else:
            entries[index] = (entry_id, payload())
    outputs.append((-1, status))
    return tuple(entries), sequence, outputs


def plan_queue_copy(entries, entry_id, skip, capacity):
    """Return the prefix to write and the status for a validated copy request."""
    first = 0 if entry_id == 0 else _entry_index(entries, entry_id)
    if first is None:
        return (), QUEUE_ENTRY_NOT_FOUND
    start = first + skip
    return tuple(value for _, value in entries[start:start + capacity]), QUEUE_OK
