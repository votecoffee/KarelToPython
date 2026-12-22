"""Classify child statements that can be followed to a task boundary."""

from dataclasses import dataclass, field
from itertools import chain, islice
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .input_discovery import _Location

from . import runtime as rt
from .compiler_language import CONSTANT_BUILTINS, DATA_RECORD_TYPES, INTEGRAL_TYPES, NUMERIC_REGISTER_SIGNATURES, RECORD_TYPES
from .extended import OUTPUT_PORTS, PREDEFINED_FILE_NAMES, signature_for
from .file_io import FILE_HANDLE_SIGNATURES
from .fileops import NAMED_FILE_SIGNATURES
from .input_robot_values import POSE_CONSTRUCTORS, unpos_output_fields
from .input_teach_discovery import TEACH_POSITION_GETTERS
from .input_value_conversions import SCALARS, Value, array_dimensions
from .schema_conversion import DATA_AGGREGATE_CONVERTERS
from .storage import list_spec, tuple_spec
from .queue_operations import QUEUE_SIGNATURES
from .io_plan import contract_read_plan, contract_write_plan
from .teach import TPE_NAMES


SHARED_TEACH_CALLS = TPE_NAMES | {'GET_ATTR_PRG', 'SET_ATTR_PRG', 'LOAD_STATUS'}
STRUCTURED_LOOPS = frozenset(('for', 'while', 'repeat'))
TASK_HANDOFF_STRUCTURES = STRUCTURED_LOOPS | {'if', 'select', 'using'}
SCALAR_BINARY_OPERATORS = frozenset(('+', '-', '*', '/', 'DIV', 'MOD', '=', '<>', '<', '<=', '>', '>=', 'AND', 'OR'))
DATA_UNINIT_TYPES = frozenset(('INTEGER', 'SHORT', 'BOOLEAN', 'REAL', 'STRING', 'JOINTPOS', *DATA_RECORD_TYPES))
TASK_DATA_AGGREGATES = frozenset(('ARRAY', 'JOINTPOS', *RECORD_TYPES))
TASK_ROUTINE_VALUES = frozenset(SCALARS) | TASK_DATA_AGGREGATES
NAMED_VARIABLE_CALLS = frozenset(('GET_VAR', 'SET_VAR'))
PATH_TASK_EDITS = frozenset(('APPEND_NODE', 'INSERT_NODE', 'DELETE_NODE'))
FILE_TASK_QUERIES = frozenset(('GET_FILE_POS', 'BYTES_LEFT', 'IO_STATUS'))
_FILE_RECEIVER_QUERIES = FILE_TASK_QUERIES | {'UNINIT'}
REGISTER_SERVICES = {
    'GET_REG': ('numeric', 'NUMERIC'), 'SET_INT_REG': ('numeric', 'INTEGER'), 'SET_REAL_REG': ('numeric', 'REAL'),
    'GET_STR_REG': ('strings', 'STRING'), 'SET_STR_REG': ('strings', 'STRING'),
}
BANK_TASK_CALLS = REGISTER_SERVICES.keys() | {
    'GET_PORT_VAL', 'SET_PORT_VAL', 'GET_PORT_SIM', 'SET_PORT_SIM', 'CLR_PORT_SIM',
}
_NAMED_FILE_CONTINUATION_LIMIT = 8
_FILE_RECEIVER_STATEMENTS = frozenset(('file_open', 'file_read', 'file_write', 'file_close', 'file_cancel'))
_NAMED_FILE_CONTINUATION_STEPS = STRUCTURED_LOOPS | _FILE_RECEIVER_STATEMENTS | {
    'assign', 'call', 'if', 'select', 'using', 'read', 'write_items',
}
_CONDITION_SAMPLE = object()


@dataclass(frozen=True)
class TaskPauseCapture:
    node: dict
    terms: tuple[dict, ...]
    selector: dict
    samples: tuple[Value, ...] = ()


@dataclass(frozen=True)
class TaskHandoffForExit:
    node: dict
    counter: object


@dataclass(frozen=True)
class TaskHandoffLoopTest:
    predicate: dict
    exit_value: bool
    capture_pending: bool = False


@dataclass(frozen=True)
class TaskHandoffUsingExit:
    owner: str


@dataclass(frozen=True)
class TaskHandoffCaseLabel:
    node: dict
    # SELECT operand followed by the CASE labels already evaluated.
    captured: tuple[Value, ...]


@dataclass(frozen=True)
class TaskHandoffReturn:
    statement: dict
    destination: dict | TaskHandoffCaseLabel | TaskPauseCapture | None
    expressions: tuple[tuple[dict, tuple[Value, ...]], ...] = ()
    cleanup: tuple[TaskHandoffForExit | TaskHandoffUsingExit, ...] = ()

    @property
    def branch(self):
        consumer = self.destination
        if isinstance(consumer, TaskHandoffCaseLabel):
            return consumer.node
        if isinstance(consumer, dict) and consumer['kind'] in ('if', 'select'):
            return consumer
        return None

    @property
    def consumed_frames(self):
        return len(self.expressions) + isinstance(self.destination, TaskHandoffCaseLabel)


@dataclass(frozen=True)
class TaskUsingFrame:
    node: dict
    owner: str
    bindings: 'tuple[_Location, ...]' = ()
    entered: bool = False


@dataclass(frozen=True)
class TaskLoopFrame:
    node: dict
    iterations: int = 0
    counter: '_Location | None' = None
    values: range | None = None
    repeat_predicate: dict | None = None
    staged_repeat_test: bool = False


@dataclass(frozen=True)
class TaskHandoffBranchWait:
    origin: dict | TaskHandoffReturn
    continuation: tuple[tuple[list, int] | TaskUsingFrame | TaskLoopFrame, ...]
    number: int | None = None

    @property
    def waiter(self):
        body, position = self.continuation[-1]
        return body[position - 1]

    def same_site(self, other):
        return (other is not None and self.origin is other.origin
                and len(self.continuation) == len(other.continuation)
                and all(self.same_frame(frame, other_frame)
                        for frame, other_frame in zip(self.continuation, other.continuation)))

    @staticmethod
    def same_frame(frame, other):
        if isinstance(frame, TaskUsingFrame):
            # Both projections reuse the owner of a copied record.
            return isinstance(other, TaskUsingFrame) and frame.node is other.node and frame.bindings == other.bindings
        if isinstance(frame, TaskLoopFrame):
            return isinstance(other, TaskLoopFrame) and frame.node is other.node and frame == other
        if isinstance(other, (TaskUsingFrame, TaskLoopFrame)):
            return False
        body, position = frame
        other_body, other_position = other
        return body is other_body and position == other_position


@dataclass
class TaskHandoff:
    request: dict
    waiter: dict | None = None
    preparation: tuple = ()
    selector: dict | None = None
    reached: bool = False
    # Scope depth at each preparation statement and at the final wait.
    binding_depths: tuple[int, ...] = ()
    parked_at_entry: bool = False
    check_branch_waits: bool = False
    branch_wait: TaskHandoffBranchWait | None = None
    # Distinct first waits can agree on one requested child.
    arm_wait: tuple[dict, int] | None = None
    using_owners: dict[int, str] = field(default_factory=dict)

    @property
    def computed_preparation(self):
        return bool(self.binding_depths) or any(
            not isinstance(step, dict) or step['kind'] != 'assign' or step['args'][0]['kind'] != 'name'
            or task_scalar_operand(step['args'][1]) is None for step in self.preparation)


def _ungroup(node):
    while node is not None and node['kind'] == 'group' and len(node['args']) == 1:
        node = node['args'][0]
    return node


def task_scalar_operand(node):
    """Unwrap expressions that read one scalar or contain a literal."""
    node = _ungroup(node)
    return node if node is not None and node['kind'] in ('name', 'literal', 'real_literal', 'predefined') else None


def task_pause_wait_target(node):
    if node['kind'] != 'wait' or len(node['args']) != 1:
        return None
    condition, = node['args']
    return condition['args'][0] if condition['kind'] == 'wait_pause' else None


def task_handoff_straight_line_step(node):
    kind, args = node['kind'], node['args']
    if kind == 'assign':
        return (not (node.get('geometry_assignment') or node.get('path_assignment_type'))
                and args[0]['kind'] in ('name', 'field', 'index', 'group'))
    if kind == 'call':
        call, = args
        return call['kind'] == 'call' and call['value'] in ('INIT_QUEUE', 'SET_FILE_POS')
    return False


def _has_branch_pause_wait(node, tick):
    pending = [node]
    while pending:
        node = pending.pop()
        tick()
        if node['kind'] in TASK_HANDOFF_STRUCTURES:
            pending.extend(child for body in _branches(node) for child in body)
        elif task_pause_wait_target(node) is not None:
            return True
    return False


def task_handoff_window(node, following, *, terminal_entry, tick, binding_depth=0, allow_branch_waits=False):
    """Find an enclosing pause wait after candidate caller preparation."""
    args = node['args']
    if node['kind'] == 'call' and args[0]['kind'] == 'call' and args[0]['value'] in ('RUN_TASK', 'CONT_TASK'):
        request = args[0]
    elif node['kind'] == 'task_control' and len(args) == 2 and args[0] in ('CONTINUE', 'RESUME', 'UNPAUSE'):
        request = node
    else:
        return None

    return task_pause_wait_window(request, following, terminal_entry=terminal_entry, tick=tick,
                                  binding_depth=binding_depth, allow_branch_waits=allow_branch_waits)


def task_pause_wait_window(request, following, *, terminal_entry=False, tick, binding_depth=0, allow_branch_waits=False):
    """Find a numbered pause wait through candidate preparation and nested blocks."""
    preparation, depths = [], []
    branch_window = None
    for step, depth in following:
        tick()
        synthetic = (TaskHandoffReturn, TaskHandoffForExit, TaskHandoffLoopTest, TaskHandoffUsingExit)
        kind = None if isinstance(step, synthetic) else step['kind']
        if kind == 'wait':
            selector = task_pause_wait_target(step)
            if selector is None:
                return branch_window
            scoped = (*depths, depth) if depth != binding_depth else ()
            return TaskHandoff(request, step, tuple(preparation), selector, binding_depths=scoped,
                               check_branch_waits=branch_window is not None)
        if kind in ('assign', 'call'):
            if not task_handoff_straight_line_step(step):
                return branch_window
        elif (kind is not None and kind not in ('if', 'select') and kind not in STRUCTURED_LOOPS
              and not (allow_branch_waits and kind == 'using')):
            return branch_window
        preparation.append(step)
        depths.append(depth)
        if allow_branch_waits:
            returns_value = isinstance(step, TaskHandoffReturn)
            branch = step.branch if returns_value else step if kind in TASK_HANDOFF_STRUCTURES else None
            if branch is not None and _has_branch_pause_wait(branch, tick):
                # A returned selector moves the wait to the caller's routine scope.
                wait_depth = depth - returns_value
                scoped = (*depths, wait_depth) if wait_depth != binding_depth else ()
                branch_window = TaskHandoff(request, preparation=tuple(preparation),
                                            binding_depths=scoped, check_branch_waits=True)
    return branch_window or (TaskHandoff(request) if terminal_entry and not preparation else None)


def explicit_pause(node):
    return node['kind'] == 'task_control' and node['args'] == ['PAUSE']


def _isolated(plan, linked_plans, tick):
    name = plan['program']
    if plan.get('imports') != []:
        return False
    for other in linked_plans.values():
        tick()
        imports, routines = other.get('imports'), other.get('routines')
        if (other.get('status') != 'available' or type(imports) is not list or type(routines) is not dict
                or any(owner.upper() == name for _, owner, _ in imports)
                or any((routine['external'] or '').upper() == name for routine in routines.values())):
            return False
    return True


def resolve_routine(plan, linked_plans, name, interface):
    """Resolve only an implementation with the pinned caller signature."""
    owner = interface['external']
    if not owner:
        return plan, interface
    target = (linked_plans or {}).get(owner.upper(), {})
    routine = target.get('routines', {}).get(name)
    if (target.get('status') != 'available' or routine is None or routine['external'] or
            routine['result'] != interface['result'] or
            [spec for _, spec in routine['parameters']] != [spec for _, spec in interface['parameters']]):
        return None, None
    return target, routine


def _direct_routine_call(plan, operand, *, procedure=False, results=TASK_ROUTINE_VALUES | {'PATH', 'QUEUE_TYPE'}):
    call = _ungroup(operand)
    routine = plan['routines'].get(call['value']) if call is not None and call['kind'] == 'call' else None
    if routine is None:
        return None
    result = routine['result']
    valid = result is None if procedure else result and result[0] in results
    return call if valid else None


def scalar_task_operator(node):
    kind, operator = node['kind'], node['value']
    return (kind == 'group' or kind == 'unary' and operator in ('+', '-', 'NOT')
            or kind == 'binary' and operator in SCALAR_BINARY_OPERATORS)


def select_case_labels(node):
    for index, (_, labels, _) in enumerate(node['args'][1]):
        for label in labels:
            yield index, label


def aggregate_task_write(node):
    return node['kind'] == 'write_items' and any(
        item.capture.data_type in TASK_DATA_AGGREGATES or item.capture.collection is not None
        for item in contract_write_plan(node))


def split_condition_captures(predicate, tick, *, capture_kind='repeat_eval'):
    """Split captures in evaluation order, including captures nested in others."""
    captures = []

    def split(node):
        if not isinstance(node, dict):
            return node
        tick()
        operands = [split(operand) for operand in node['args']]
        if node['kind'] == capture_kind:
            slot = len(captures)
            captures.append(dict(node, args=operands))
            return dict(node, kind=_CONDITION_SAMPLE, value=slot, args=[])
        if any(before is not after for before, after in zip(node['args'], operands)):
            return dict(node, args=operands)
        return node

    live = split(predicate)
    return tuple(captures), live


def bind_condition_samples(node, samples, tick):
    """Make a test or capture operand refer to its already sampled values."""
    if not isinstance(node, dict):
        return node
    tick()
    if node['kind'] is _CONDITION_SAMPLE:
        return dict(node, kind='wait_sample', value=samples[node['value']])
    operands = [bind_condition_samples(operand, samples, tick) for operand in node['args']]
    if any(before is not after for before, after in zip(node['args'], operands)):
        return dict(node, args=operands)
    return node


def task_data_storage(spec):
    """Check whether a task type contains only ordinary data."""
    if not spec:
        return False
    kind = spec[0]
    if kind == 'ARRAY':
        return task_data_storage(spec[2])
    if kind == 'STRUCTURE':
        return all(task_data_storage(field) for _, field in spec[2])
    return kind in TASK_ROUTINE_VALUES


def task_resource_storage(spec):
    _, terminal = array_dimensions(spec)
    return bool(terminal and terminal[0] in ('FILE', 'QUEUE_TYPE', 'PATH'))


def queue_task_storage(spec):
    return array_dimensions(spec)[1] == ['QUEUE_TYPE']


def file_task_storage(spec):
    return array_dimensions(spec)[1] == ['FILE']


def path_task_storage(spec):
    _, terminal = array_dimensions(spec)
    return bool(terminal and terminal[0] == 'PATH')


def file_selector_result(spec):
    return task_data_storage(spec) or path_task_storage(spec) or queue_task_storage(spec)


def _expression_routines(plan, expression, tick, *, procedure=False, accept_file_receiver=None):
    if expression is None:
        return
    tick()
    kind = expression['kind']
    builtin = (not procedure and kind == 'call' and expression['value'] not in plan['routines']
               and (expression['value'] in ('ARRAY_LEN', 'PATH_LEN', 'NODE_SIZE')
                    or expression['value'] in CONSTANT_BUILTINS or expression['value'] in _FILE_RECEIVER_QUERIES))
    if builtin or scalar_task_operator(expression) or kind in ('field', 'index', 'path_io_range', 'repeat_eval'):
        operands = expression['args']
        if (accept_file_receiver is not None and builtin and expression['value'] in _FILE_RECEIVER_QUERIES
                and len(operands) == 1 and accept_file_receiver(operands[0])):
            return
        for operand in operands:
            yield from _expression_routines(plan, operand, tick, procedure=procedure,
                                            accept_file_receiver=accept_file_receiver)
    else:
        call = _direct_routine_call(plan, expression, procedure=procedure)
        if call is not None:
            yield call
            for mode, operand in zip(call.get('passing', ()), call['args']):
                if mode in ('value', 'reference'):
                    yield from _expression_routines(plan, operand, tick, accept_file_receiver=accept_file_receiver)


def _task_service_signature(call, fallback=()):
    signature = call.get('signature', fallback)
    if len(signature) == len(call['args']):
        return tuple((passing, kind) for passing, kind in signature)
    return None


def queue_task_signature(plan, node):
    name = node.get('value')
    if node['kind'] == 'call' and name in QUEUE_SIGNATURES and name not in plan['routines']:
        signature = QUEUE_SIGNATURES[name]
        if signature == _task_service_signature(node):
            return signature
    return None


def path_task_signature(plan, node):
    name = node.get('value')
    if (node['kind'] != 'call' or name in plan['routines']
            or name != 'COPY_PATH' and name not in PATH_TASK_EDITS):
        return None
    count = len(node['args'])
    signature = signature_for(name, count)
    if name == 'COPY_PATH' and count == len(signature) - 1:
        # COPY_PATH contracts can include the omitted conversion flag.
        saved = tuple(tuple(role) for role in node.get('signature', signature))
        return signature[:-1] if saved in (signature, signature[:-1]) else None
    fallback = signature if name == 'COPY_PATH' else ()
    return signature if signature and signature == _task_service_signature(node, fallback) else None


def variable_task_signature(plan, node):
    name = node.get('value')
    if node['kind'] == 'call' and name in NAMED_VARIABLE_CALLS and name not in plan['routines']:
        checked = signature_for(name, len(node['args']))
        if checked == _task_service_signature(node):
            return checked
    return None


def file_task_signature(plan, node):
    name = node.get('value')
    if node['kind'] != 'call' or name not in FILE_HANDLE_SIGNATURES or name in plan['routines']:
        return None
    signature = FILE_HANDLE_SIGNATURES[name]
    if name == 'SET_FILE_ATR' and len(node['args']) == len(signature) - 1:
        # The earlier contract included the omitted value's role.
        saved = tuple(tuple(operand) for operand in node.get('signature', ()))
        return signature[:-1] if saved in (signature, signature[:-1]) else None
    return signature if signature == _task_service_signature(node) else None


def named_file_task_signature(plan, node):
    name = node.get('value')
    if node['kind'] == 'call' and name in NAMED_FILE_SIGNATURES and name not in plan['routines']:
        signature = NAMED_FILE_SIGNATURES[name]
        if signature == _task_service_signature(node):
            return signature
    return None


def bank_task_plan(plan, node):
    name = node.get('value')
    if node['kind'] == 'call' and name in BANK_TASK_CALLS and name not in plan['routines']:
        return bank_call_plan(node)
    return None


def bank_call_plan(call):
    # Earlier numeric register contracts did not include a signature.
    signature = _task_service_signature(call, NUMERIC_REGISTER_SIGNATURES.get(call['value'], ()))
    if not signature:
        return None
    roles = tuple(passing for passing, _ in signature)
    inputs = roles.count('i')
    if 0 < inputs < len(roles) and roles == ('i',) * inputs + ('o',) * (len(roles) - inputs):
        return signature, inputs
    return None


def _routine_calls(plan, node, tick, *, accept_file_receiver=None):
    def expression_calls(operand, *, procedure=False):
        return _expression_routines(plan, operand, tick, procedure=procedure, accept_file_receiver=accept_file_receiver)

    kind, args = node['kind'], node['args']
    if kind == 'call':
        call = args[0]
        file_procedure = file_task_signature(plan, call)
        if (file_procedure or queue_task_signature(plan, call) or bank_task_plan(plan, call)
                or named_file_task_signature(plan, call) or path_task_signature(plan, call)
                or variable_task_signature(plan, call)):
            operands = call['args']
            if (file_procedure and operands and accept_file_receiver is not None
                    and accept_file_receiver(operands[0])):
                operands = operands[1:]
            for operand in operands:
                yield from expression_calls(operand)
        else:
            yield from expression_calls(call, procedure=True)
    elif kind in _FILE_RECEIVER_STATEMENTS:
        if accept_file_receiver is None or not accept_file_receiver(args[0]):
            yield from expression_calls(args[0])
        if kind in ('file_read', 'file_write'):
            yield from _routine_calls(plan, args[1], tick, accept_file_receiver=accept_file_receiver)
        else:
            for operand in args[1:]:
                yield from expression_calls(operand)
    elif kind == 'write_items':
        for item in contract_write_plan(node):
            for operand in item.operands:
                yield from expression_calls(operand)
    elif kind == 'read':
        for item in contract_read_plan(node).destinations:
            for operand in (item.target, *item.formats):
                yield from expression_calls(operand)
    elif kind == 'select':
        yield from expression_calls(args[0])
        for _, label in select_case_labels(node):
            yield from expression_calls(label)
    elif kind in ('assign', 'for', 'using'):
        for operand in args[:3] if kind == 'for' else args:
            yield from expression_calls(operand)
    elif kind in ('if', 'return', 'while', 'repeat') and args:
        yield from expression_calls(args[0])


def _branches(node):
    if node['kind'] == 'if':
        return (node['body'], node['alternate'])
    if node['kind'] == 'select':
        return (*(body for _, _, body in node['args'][1]), node['alternate'])
    if node['kind'] in STRUCTURED_LOOPS or node['kind'] == 'using':
        return (node['body'],)
    return ()


def source_task_pause(body, start, tick, *, nested_only=False):
    """Look for an explicit PAUSE in this suffix and its structured bodies."""
    pending = [islice(body, start, None)]
    while pending:
        node = next(pending[-1], None)
        if node is None:
            pending.pop()
            continue
        tick()
        if explicit_pause(node):
            return not nested_only or len(pending) > 1
        branches = _branches(node)
        if branches:
            pending.append(chain.from_iterable(branches))
    return False


def _selector_routine_operands(scope, routine, tick, *, private_record=False):
    """Collect the operands of a selector routine that cannot suspend."""
    operands = []
    statements = list(routine['body'])
    while statements:
        tick()
        statement = statements.pop()
        kind, args = statement['kind'], statement['args']
        if private_record and kind not in ('assign', 'call', 'if', 'select', 'return') and kind not in STRUCTURED_LOOPS:
            return None
        if kind == 'assign':
            target, source = args
            port = scope.port_operand(target)
            if port is not None:
                if private_record or port[0] not in OUTPUT_PORTS:
                    return None
                operands.extend((arg, False) for arg in args)
                continue
            spec = scope.reference_schema(target, staged=True)
            if path_task_storage(spec) or queue_task_storage(spec):
                if private_record and not path_task_storage(spec):
                    return None
                source_spec = _selector_collection_value(scope, source)
                target_dims, target_cell = array_dimensions(spec)
                source_dims, source_cell = array_dimensions(source_spec)
                storage = _selector_storage_schema(scope, target)
                converts_path = private_record and (
                    'path_assignment_type' in statement or 'path_array_conversion_type' in statement)
                if (not (path_task_storage(storage) or queue_task_storage(storage))
                        or (target_cell != source_cell and not converts_path)
                        or len(target_dims) != len(source_dims)):
                    return None
                operands.extend((arg, False) for arg in args)
                continue
            if not spec or not task_data_storage(spec):
                return None
            if spec[0] in TASK_DATA_AGGREGATES:
                conversion = statement.get('data_assignment_conversion')
                if statement.get('data_assignment') is not True:
                    return None
                if conversion and conversion[0] != 'receiver' and not (
                        private_record and conversion[0] in DATA_AGGREGATE_CONVERTERS):
                    return None
            operands.extend((arg, False) for arg in args)
        elif kind == 'call':
            operands.append((args[0], True))
        elif kind in _FILE_RECEIVER_STATEMENTS:
            file_operands = _selector_file_statement_operands(scope, statement, tick)
            if file_operands is None:
                return None
            operands.extend((arg, False) for arg in file_operands)
        elif kind == 'using':
            captures = statement.get('using_captures')
            if not captures or len(captures) != len(args):
                return None
            for selector, (_, mode) in zip(args, captures, strict=True):
                if mode == 'computed_value':
                    continue
                if mode != 'storage_reference' or not _selector_using_reference(scope, selector):
                    return None
            operands.extend((arg, False) for arg in args)
        elif kind in ('if', 'select', 'while', 'repeat'):
            operands.append((args[0], False))
            if kind == 'select':
                operands.extend((label, False) for _, label in select_case_labels(statement))
        elif kind == 'for':
            counter = args[0]
            spec = scope.reference_schema(counter, staged=True)
            if not spec or spec[0] not in INTEGRAL_TYPES:
                return None
            operands.extend((arg, False) for arg in args[:3])
        elif kind == 'return':
            value, = args
            if (value is None) != (routine['result'] is None):
                return None
            if value is not None:
                operands.append((value, False))
        else:
            return None
        statements.extend(step for branch in _branches(statement) for step in branch)
    return operands


def _selector_storage_schema(scope, target, *, allow_result=False):
    while target['kind'] in ('field', 'index', 'group'):
        target = target['args'][0]
    if target['kind'] == 'using_ref':
        return scope.types.get(target['value'][2], target['value'][1])
    return scope.reference_schema(target, staged=True, allow_result=allow_result)


def _selector_collection_value(scope, operand):
    """Find the schema of collection storage, a helper result, or its selected cell."""
    spec = scope.reference_schema(operand, staged=True)
    if path_task_storage(spec) or queue_task_storage(spec):
        storage = _selector_storage_schema(scope, operand)
        return spec if path_task_storage(storage) or queue_task_storage(storage) else None
    node = _ungroup(operand)
    if node['kind'] == 'index':
        receiver, *indices = node['args']
        shape, element = array_dimensions(_selector_collection_value(scope, receiver))
        if len(indices) <= len(shape):
            remaining = shape[len(indices):]
            return ['ARRAY', remaining, element] if remaining else element
    elif node['kind'] == 'call':
        routine = scope.plan['routines'].get(node['value'])
        result = routine['result'] if routine is not None else None
        if path_task_storage(result) or queue_task_storage(result):
            return result
    return None


def _selector_uninit(scope, call):
    if call['value'] != 'UNINIT' or len(call['args']) != 1:
        return False
    target, = call['args']
    if _selector_collection_value(scope, target) == ['QUEUE_TYPE']:
        return True
    selected = _ungroup(target)
    allow_result = selected['kind'] in ('field', 'index')
    spec = scope.reference_schema(target, staged=True, allow_result=allow_result)
    storage = _selector_storage_schema(scope, target, allow_result=allow_result)
    return bool(spec and spec[0] in DATA_UNINIT_TYPES and storage
                and (task_data_storage(storage) or path_task_storage(storage)))


def _selector_using_reference(scope, selector):
    spec = scope.reference_schema(selector, staged=True)
    if spec and spec[0] == 'PATH':
        if not _selector_path_reference(scope, selector):
            return False
        spec = spec[2]
    return bool(spec and spec[0] in RECORD_TYPES and task_data_storage(spec))


def _selector_queue_reference(scope, target):
    return (scope.reference_schema(target, staged=True) == ['QUEUE_TYPE']
            and queue_task_storage(_selector_storage_schema(scope, target)))


def _selector_queue_call(scope, call):
    signature = queue_task_signature(scope.plan, call)
    if signature is None:
        return False
    for operand, (mode, kind) in zip(call['args'], signature, strict=True):
        if mode == 'i':
            continue
        if kind == 'QUEUE_TYPE' and _selector_queue_reference(scope, operand):
            continue
        storage = _selector_storage_schema(scope, operand)
        if not storage or not task_data_storage(storage):
            return False
        spec = scope.reference_schema(operand, staged=True)
        shape, member = array_dimensions(spec)
        if member != ['INTEGER'] or (len(shape), kind) not in ((0, 'INTEGER'), (1, 'INT_ARRAY')):
            return False
    return True


def _selector_file_reference(scope, operand):
    return (scope.reference_schema(operand, staged=True) == ['FILE']
            and file_task_storage(_selector_storage_schema(scope, operand)))


def _selector_file_query(scope, call):
    return (call['value'] in _FILE_RECEIVER_QUERIES and len(call['args']) == 1
            and _selector_file_reference(scope, call['args'][0]))


def _selector_file_procedure(scope, call):
    signature = file_task_signature(scope.plan, call)
    if signature is None:
        return False
    receiver, *operands = call['args']
    return _selector_file_reference(scope, receiver) and all(
        mode != 'o' or (
            scope.reference_schema(operand, staged=True) == ['INTEGER']
            and (storage := _selector_storage_schema(scope, operand)) is not None
            and task_data_storage(storage)
        )
        for operand, (mode, _) in zip(operands, signature[1:], strict=True)
    )


def _selector_named_file_procedure(scope, call):
    signature = named_file_task_signature(scope.plan, call)
    if signature is None:
        return False
    for operand, (mode, kind) in zip(call['args'], signature, strict=True):
        if kind == 'FILE':
            if not _selector_file_reference(scope, operand):
                return False
        elif mode in ('r', 'o'):
            storage = _selector_storage_schema(scope, operand)
            if not storage or not task_data_storage(storage):
                return False
            spec = scope.reference_schema(operand, staged=True)
            if kind == 'STRING_ARRAY':
                shape, member = array_dimensions(spec)
                if len(shape) != 1 or not member or member[0] != 'STRING':
                    return False
            elif spec != ['INTEGER']:
                return False
    return True


def _selector_bank_call(scope, call):
    plan = bank_task_plan(scope.plan, call)
    if plan is None:
        return False
    _, input_count = plan
    for output in call['args'][input_count:]:
        spec = scope.reference_schema(output, staged=True)
        storage = _selector_storage_schema(scope, output)
        if not (spec and spec[0] in SCALARS and storage and task_data_storage(storage)):
            return False
    return True


def _selector_file_statement_operands(scope, statement, tick):
    kind, args = statement['kind'], statement['args']
    receiver, *tail = args
    if receiver is None or not _selector_file_reference(scope, receiver):
        return None
    if kind not in ('file_read', 'file_write'):
        return args
    transfer, = tail
    operands = [receiver]
    if kind == 'file_read':
        plan = contract_read_plan(transfer)
        for _ in plan.line_breaks:
            tick()
        for item in plan.destinations:
            tick()
            if not _selector_file_read_target(scope, item.target):
                return None
            operands.extend((item.target, *item.formats))
        return operands
    for item in contract_write_plan(transfer):
        tick()
        if item.line_break:
            continue
        collection = item.capture.collection
        if collection is not None:
            if not (path_task_storage(collection) or queue_task_storage(collection)):
                return None
        elif item.capture.data_type not in TASK_ROUTINE_VALUES:
            return None
        operands.extend(item.operands)
    return operands


def _selector_file_read_target(scope, target):
    destination = _ungroup(target)
    if destination['kind'] == 'path_io_range':
        return _selector_path_reference(scope, destination['args'][0])
    spec = scope.reference_schema(target, staged=True)
    storage = _selector_storage_schema(scope, target)
    return bool(spec and storage and (
        task_data_storage(spec) and (task_data_storage(storage) or path_task_storage(storage))
        or path_task_storage(spec) and path_task_storage(storage)
        or queue_task_storage(spec) and queue_task_storage(storage)
    ))


def _selector_path_reference(scope, target):
    spec = scope.reference_schema(target, staged=True)
    return bool(spec and spec[0] == 'PATH' and path_task_storage(_selector_storage_schema(scope, target)))


def _selector_path_value(scope, operand):
    spec = _selector_collection_value(scope, operand)
    return bool(spec and spec[0] == 'PATH')


def _selector_path_query(scope, call):
    return (call['value'] in ('PATH_LEN', 'NODE_SIZE') and len(call['args']) == 1
            and _selector_path_value(scope, call['args'][0]))


def _selector_path_copy(scope, call):
    if call['value'] != 'COPY_PATH' or not path_task_signature(scope.plan, call):
        return False
    source, _, _, target, status, *_ = call['args']
    return (_selector_path_value(scope, source) and _selector_path_reference(scope, target)
            and scope.reference_schema(status, staged=True) == ['INTEGER'])


def selector_path_edit(scope, call):
    signature = path_task_signature(scope.plan, call)
    if not signature or call['value'] not in PATH_TASK_EDITS:
        return False
    status = signature.index(('o', 'INTEGER'))
    return (_selector_path_reference(scope, call['args'][0])
            and scope.reference_schema(call['args'][status], staged=True) == ['INTEGER'])


def _selector_variable_call(scope, call):
    signature = variable_task_signature(scope.plan, call)
    return bool(signature and all(
        task_data_storage(scope.reference_schema(argument, staged=True))
        and task_data_storage(_selector_storage_schema(scope, argument))
        for argument, (passing, _) in zip(call['args'], signature, strict=True) if passing == 'o'
    ))


def checked_file_index_expression(plan, linked_plans, expression, tick, *, routine=None, named_variables=False):
    entry = _SegmentRules(plan, tick, structured=True, routine=routine)
    return _checked_selector_expression(entry, linked_plans, expression, tick, named_variables=named_variables)


def selector_unpos(scope, call):
    if (call['kind'] != 'call' or call['value'] != 'UNPOS' or 'UNPOS' in scope.plan['routines']
            or len(call['args']) not in (8, 11)):
        return False
    outputs = call['args'][1:]
    return all(scope.reference_schema(arg, staged=True) == list(spec)
               for arg, (_, spec) in zip(outputs, unpos_output_fields(len(outputs) == 10), strict=True))


def checked_record_capture_rules(plan, linked_plans, expression, tick, *, routine=None, private_queues=False):
    rules = _SegmentRules(plan, tick, structured=True)
    scope = rules.routine_scope(plan, routine) if routine is not None else rules
    if _checked_selector_expression(scope, linked_plans, expression, tick, private_record=True,
                                    private_queues=private_queues):
        return rules, scope
    return None


def _checked_selector_expression(entry, linked_plans, expression, tick, *, named_variables=False, private_record=False,
                                 private_queues=False):
    def private_storage(spec):
        return task_data_storage(spec) or path_task_storage(spec) or private_queues and queue_task_storage(spec)

    pending = [(entry, expression, False, frozenset())]
    while pending:
        tick()
        scope, node, procedure, active = pending.pop()
        owner = scope.plan
        kind = node['kind']
        if not procedure:
            if kind in ('name', 'literal', 'real_literal', 'predefined'):
                if private_record and kind == 'name' and node['value'] in scope.types:
                    spec = scope.types[node['value']]
                    if not private_storage(spec):
                        return False
                continue
            if private_record and scope.port_operand(node) is not None:
                return False
            if private_record and kind == 'wait_sample':
                value = node['value']
                if private_queues and queue_task_storage(getattr(value, 'spec', None)):
                    continue
                if not isinstance(value, Value) or value.spec is not None and not task_data_storage(value.spec):
                    return False
                continue
            if kind == 'using_ref' and task_data_storage(node['value'][1]):
                continue
            capture_type = node.get('capture_type')
            repeat_capture = (kind == 'repeat_eval'
                              and (capture_type in SCALARS or private_record and capture_type in TASK_DATA_AGGREGATES)
                              and not node.get('capture_collection') and not node.get('capture_file'))
            path_range = not private_record and kind == 'path_io_range' and len(node['args']) == 3 and _selector_path_value(
                scope, node['args'][0],
            )
            pose_transform = private_record and kind == 'binary' and node['value'] == ':'
            if scalar_task_operator(node) or kind in ('index', 'field') or repeat_capture or path_range or pose_transform:
                pending.extend((scope, operand, False, active) for operand in node['args'])
                continue
        if kind != 'call':
            return False
        name = node['value']
        interface = owner['routines'].get(name)
        pending.extend((scope, operand, False, active) for operand in node['args'])
        if interface is None:
            if private_record:
                if procedure:
                    if not (selector_path_edit(scope, node) or _selector_path_copy(scope, node)
                            or selector_unpos(scope, node)
                            or private_queues and name == 'INIT_QUEUE' and _selector_queue_call(scope, node)):
                        return False
                elif name not in CONSTANT_BUILTINS and name not in POSE_CONSTRUCTORS and not _selector_path_query(scope, node):
                    return False
                continue
            if procedure:
                if not (_selector_queue_call(scope, node) or selector_path_edit(scope, node)
                        or _selector_path_copy(scope, node) or _selector_file_procedure(scope, node)
                        or _selector_named_file_procedure(scope, node) or _selector_bank_call(scope, node)
                        or named_variables and _selector_variable_call(scope, node)):
                    return False
            elif not (name in CONSTANT_BUILTINS or (name == 'ARRAY_LEN' and len(node['args']) in (1, 2))
                      or _selector_file_query(scope, node) or _selector_uninit(scope, node)
                      or _selector_path_query(scope, node)):
                return False
            continue
        target, routine = resolve_routine(owner, linked_plans, name, interface)
        if routine is None:
            return False
        result = routine['result']
        if procedure != (result is None) or result is not None and not file_selector_result(result):
            return False
        formals, passing = routine['parameters'], node.get('passing', ())
        if private_record and (procedure or any(
                not private_storage(spec) for spec in (result, *routine['types'].values()))):
            return False
        if len(formals) != len(passing) or any(
                not (file_selector_result(spec) or mode == 'reference' and file_task_storage(spec))
                for (_, spec), mode in zip(formals, passing, strict=True)):
            return False
        key = target['program'], name
        if key in active:
            return False
        target_scope = entry.routine_scope(target, name)
        operands = _selector_routine_operands(target_scope, routine, tick, private_record=private_record)
        if operands is None:
            return False
        pending.extend((target_scope, operand, is_procedure, active | {key}) for operand, is_procedure in operands)
    return True


def named_file_continuation_end(plan, linked_plans, body, start, *, tick, routine=None):
    """Keep a short sequence in the current block before a scheduling boundary."""
    scope = _SegmentRules(plan, tick, structured=True, routine=routine)

    def accept_file_receiver(operand):
        return (scope.reference_schema(operand, staged=True) == ['FILE']
                and checked_file_index_expression(plan, linked_plans, operand, tick, routine=routine))

    end = min(len(body), start + _NAMED_FILE_CONTINUATION_LIMIT)
    for index in range(start, end):
        node = body[index]
        if not _named_file_continuation_statement(plan, node, tick, accept_file_receiver):
            # An immediate checked branch can prove an unsupported arm unreachable.
            return index + 1 if index == start and node['kind'] in ('if', 'select') else index
    return end


def _named_file_continuation_statement(plan, node, tick, accept_file_receiver):
    pending = [node]
    while pending:
        tick()
        current = pending.pop()
        kind = current['kind']
        if kind not in _NAMED_FILE_CONTINUATION_STEPS:
            return False
        if kind == 'call':
            call = current['args'][0]
            if (call['value'] == 'FILE_LIST' or not (
                named_file_task_signature(plan, call) or file_task_signature(plan, call)
                or queue_task_signature(plan, call) or path_task_signature(plan, call)
            )):
                return False
        if any(_routine_calls(plan, current, tick, accept_file_receiver=accept_file_receiver)):
            return False
        pending.extend(step for branch in _branches(current) for step in branch)
    return True


def _storage_schema(types, node):
    while node['kind'] in ('group', 'field', 'index'):
        node = node['args'][0]
    return types.get(node['value']) if node['kind'] == 'name' else None


def structured_child(plan, linked_plans, tick, *, predefined_files=()):
    """Find an isolated child with a pause within or alongside structured flow."""
    pending = [(plan, iter(plan['body']), False)]
    found_control = found_pause = False
    visited_routines = set()
    while pending:
        owner, statements, nested = pending[-1]
        node = next(statements, None)
        if node is None:
            pending.pop()
            continue
        tick()
        pause = explicit_pause(node)
        found_pause = found_pause or pause
        found_control = (found_control or node['kind'] in STRUCTURED_LOOPS or node['kind'] == 'using'
                         or aggregate_task_write(node) or node.get('data_assignment') is True
                         or node['kind'] == 'assign'
                         and task_resource_storage(_storage_schema(owner['types'], node['args'][0]))
                         or node['kind'] == 'call' and (
                             queue_task_signature(owner, node['args'][0])
                             or bank_task_plan(owner, node['args'][0])
                             or file_task_signature(owner, node['args'][0])
                             or named_file_task_signature(owner, node['args'][0])
                             or path_task_signature(owner, node['args'][0])
                             or variable_task_signature(owner, node['args'][0]))
                         or node['kind'] in ('file_open', 'file_read', 'file_write', 'file_close', 'file_cancel', 'read')
                         or node['kind'] == 'write_items' and owner.get('default_write_file') in predefined_files)
        pending.extend((owner, iter(body), True) for body in _branches(node) if body)
        for call in _routine_calls(owner, node, tick):
            name = call['value']
            target, routine = resolve_routine(owner, linked_plans, name, owner['routines'][name])
            if routine is not None:
                found_control = True
                key = target['program'], name
                if key not in visited_routines:
                    visited_routines.add(key)
                    pending.append((target, iter(routine['body']), True))
        if (nested and pause) or (found_control and found_pause):
            return (_SegmentRules(plan, tick, structured=True, predefined_files=predefined_files)
                    if _isolated(plan, linked_plans, tick) else None)
    return None


class _SegmentRules:
    def __init__(self, plan, tick, *, structured=False, routine=None, predefined_files=()):
        self.plan = plan
        self.tick = tick
        self.structured = structured
        self.predefined_files = predefined_files
        self.types = plan['types'] if routine is None else plan['types'] | routine['types']
        self.constants = plan['constants'] if routine is None else plan['constants'] | routine['constants']
        self.routine_scopes = {}
        self.uses_teach = False
        self.uses_pose = False

    def routine_scope(self, plan, name):
        key = plan['program'], name
        if key not in self.routine_scopes:
            self.routine_scopes[key] = _SegmentRules(plan, self.tick, structured=True,
                                                     routine=plan['routines'][name],
                                                     predefined_files=self.predefined_files)
        return self.routine_scopes[key]

    def predefined_file_alias(self, node):
        node = _ungroup(node)
        if node['kind'] != 'name':
            return None
        name = node['value']
        if (name in PREDEFINED_FILE_NAMES and name not in self.types and name not in self.constants
                and name not in self.plan['routines']):
            return name
        return None

    def port_operand(self, node):
        if node['kind'] != 'index' or len(node['args']) != 2:
            return None
        receiver, subscript = node['args']
        if receiver['kind'] == 'name':
            name = receiver['value']
            if name not in self.types and name in self.plan.get('port_types', {}):
                return name, subscript
        return None

    def reference_schema(self, node, *, staged=False, allow_result=False):
        self.tick()
        kind = node['kind']
        if staged and kind == 'name' and self.predefined_file_alias(node) is not None:
            return ['FILE']
        if kind == 'name' and (not allow_result or node['value'] in self.types or node['value'] in self.constants):
            return self.types.get(node['value'])
        if staged and allow_result and kind in ('call', 'name'):
            routine = self.plan['routines'].get(node['value'])
            return routine['result'] if routine is not None else None
        if staged and kind == 'group':
            return self.reference_schema(node['args'][0], staged=True, allow_result=allow_result)
        if staged and kind == 'using_ref':
            return node['value'][1]
        if not self.structured or kind not in ('field', 'index'):
            return None
        receiver, *indices = node['args']
        schema = self.reference_schema(receiver, staged=staged, allow_result=allow_result)
        if schema is None:
            return None
        if schema[0] == 'PATH':
            if kind == 'field':
                return dict(schema[2][2]).get(node['value']) if schema[2] else None
            if len(indices) != 1 or not (staged or self.operand(indices[0])):
                return None
            return schema[2] if node.get('static_zero_subscript') else schema[1] or self.plan.get('default_path_node')
        if kind == 'field':
            if schema[0] == 'STRUCTURE':
                return dict(schema[2]).get(node['value'])
            if not staged:
                return None
            fields = self.plan.get('record_fields', {}).get(schema[0])
            if fields is not None:
                return fields.get(node['value'])
            fields = dict(rt.DATA_RECORD_FIELDS.get(schema[0], ()))
            return list_spec(fields.get(node['value']))
        dimensions, element = array_dimensions(schema)
        if staged and element[0] == 'JOINTPOS' and len(indices) == len(dimensions) + 1:
            return ['REAL']
        if schema[0] != 'ARRAY':
            return None
        if not indices or not staged and not all(self.operand(index) for index in indices):
            return None
        if len(indices) > len(dimensions):
            if element[0] == 'PATH' and len(indices) == len(dimensions) + 1:
                return element[2] if node.get('static_zero_subscript') else element[1] or self.plan.get('default_path_node')
            return None
        remaining = dimensions[len(indices):]
        return ['ARRAY', remaining, element] if remaining else element

    def operand(self, node):
        self.tick()
        kind = node['kind']
        if kind == 'name':
            variable = node['value']
            schema = self.types.get(variable)
            if schema is None:
                return variable in self.constants
            if schema[0] in ('CONFIG', 'VECTOR', 'POSITION', 'XYZWPR', 'XYZWPREXT', 'JOINTPOS'):
                self.uses_pose = True
                return True
            return schema[0] in SCALARS
        if kind in ('literal', 'real_literal', 'predefined', 'write_cr'):
            return True
        if kind == 'wait_sample':
            return isinstance(node['value'], Value)
        if kind == 'call':
            return self.call(node)
        if kind in ('field', 'index'):
            if self.path_storage(node):
                return False
            schema = self.reference_schema(node)
            if schema and schema[0] in SCALARS:
                return True
            self.uses_pose = True
        return kind in ('group', 'unary', 'binary', 'write_item', 'field', 'index', 'repeat_eval') and all(
            self.operand(arg) for arg in node['args'])

    def call(self, node):
        routine = node['value']
        if routine in self.plan['routines']:
            return False
        if routine in SHARED_TEACH_CALLS:
            self.uses_teach = True
        elif routine in POSE_CONSTRUCTORS or routine == 'CNV_STR_CONF':
            self.uses_pose = True
        elif routine != 'UNINIT':
            return False
        return all(self.operand(arg) for arg in node['args'])

    def procedure_call(self, node):
        return self.checked_routine_call(_direct_routine_call(self.plan, node, procedure=True))

    def storage_operand(self, node):
        kind, args = node['kind'], node['args']
        if kind == 'name':
            return node['value'] in self.types
        return (kind in ('group', 'field', 'index') and self.storage_operand(args[0])
                and all(self.operand(arg) for arg in args[1:]))

    def path_storage(self, node):
        return path_task_storage(_storage_schema(self.types, node))

    def path_edit_call(self, node):
        name = node['value']
        if name in self.plan['routines'] or name not in PATH_TASK_EDITS:
            return False
        args, signature = node['args'], node.get('signature', ())
        return len(args) == len(signature) and all(
            self.storage_operand(arg) or spec[0] == 'i' and self.operand(arg)
            for arg, spec in zip(args, signature)
        )

    def scalar_routine_call(self, operand):
        return self.checked_routine_call(_direct_routine_call(self.plan, operand, results=SCALARS))

    def data_routine_call(self, operand):
        return self.checked_routine_call(_direct_routine_call(self.plan, operand, results=TASK_DATA_AGGREGATES))

    def path_routine_call(self, operand):
        call = _direct_routine_call(self.plan, operand, results={'ARRAY', 'PATH'})
        if call is not None and path_task_storage(self.plan['routines'][call['value']]['result']):
            return self.checked_routine_call(call)
        return None

    def queue_routine_call(self, operand):
        call = _direct_routine_call(self.plan, operand, results={'ARRAY', 'QUEUE_TYPE'})
        if call is not None and queue_task_storage(self.plan['routines'][call['value']]['result']):
            return self.checked_routine_call(call)
        return None

    def checked_routine_call(self, call):
        if call is None:
            return None
        actuals = call['args']
        modes = call.get('passing', ())
        formals = self.plan['routines'][call['value']]['parameters']
        if len(actuals) != len(modes) or len(modes) != len(formals):
            return None
        for mode, (_, spec) in zip(modes, formals):
            _, terminal = array_dimensions(spec)
            if (mode not in ('value', 'reference')
                    or terminal == ['FILE'] and mode != 'reference'
                    or spec[0] not in TASK_ROUTINE_VALUES and not task_resource_storage(spec)):
                return None
        return call

    def branch(self, node):
        args = node['args']
        return self.operand(args[0]) and (
            node['kind'] == 'if' or all(self.operand(label) for _, label in select_case_labels(node)))

    def loop(self, node):
        if node['kind'] != 'for':
            return True
        schema = self.reference_schema(node['args'][0], staged=True)
        return bool(schema and schema[0] in INTEGRAL_TYPES)

    def statement(self, node):
        self.tick()
        kind, args = node['kind'], node['args']
        if kind == 'assign':
            target, value = args
            if node.get('data_assignment') is True:
                # A direct TP getter can record its input without materializing the pose.
                call = _ungroup(value)
                result = TEACH_POSITION_GETTERS.get(call['value']) if call['kind'] == 'call' else None
                return (target['kind'] == 'name' and result is not None
                        and self.types.get(target['value']) == list(result)
                        and 'data_assignment_conversion' not in node and self.call(call))
            if self.path_storage(target):
                return False
            if target['kind'] == 'name':
                return self.operand(target) and self.operand(value)
            schema = self.reference_schema(target)
            return bool(schema and schema[0] in SCALARS and self.operand(value))
        if kind == 'call':
            return args[0]['kind'] == 'call' and self.call(args[0])
        if kind in ('if', 'select'):
            return self.branch(node) and all(self.statement(row) for body in _branches(node) for row in body)
        if (aggregate_task_write(node)
                or kind == 'write_items' and self.plan.get('default_write_file') in self.predefined_files):
            return False
        return kind in ('write_items', 'signal_event') and all(self.operand(arg) for arg in args)


def _memory_file_operation(plan, node, predefined_files):
    kind = node['kind']
    if kind in ('file_open', 'file_read', 'file_write', 'file_close', 'file_cancel'):
        return True
    alias = plan.get('default_write_file')
    if kind == 'read' and alias == 'OUTPUT':
        alias = 'INPUT'
    if kind in ('read', 'write_items'):
        return alias in predefined_files
    name = node.get('value') if kind == 'call' else None
    if name is None or name in plan['routines']:
        return False
    return (
        name in FILE_TASK_QUERIES or file_task_signature(plan, node) is not None
        or named_file_task_signature(plan, node) is not None
    )


def staged_entry_rules(plan, linked_plans, tick, *, memory_files, predefined_files=(), bank_services=()):
    """Find reachable operations that use staged entry execution."""
    pending = [(plan, plan['body'])]
    visited_routines = set()
    while pending:
        owner, node = pending.pop()
        tick()
        if type(node) is list:
            pending.extend((owner, item) for item in reversed(node))
            continue
        if type(node) is not dict or 'kind' not in node:
            continue
        name = node.get('value') if node['kind'] == 'call' else None
        if (queue_task_signature(owner, node) or variable_task_signature(owner, node)
                or task_pause_wait_target(node) is not None
                or memory_files and _memory_file_operation(owner, node, predefined_files)
                or REGISTER_SERVICES.get(name, ('ports',))[0] in bank_services
                and bank_task_plan(owner, node)):
            return _SegmentRules(plan, tick, structured=True, predefined_files=predefined_files)
        pending.extend((owner, node[field]) for field in ('alternate', 'body', 'args') if node.get(field))
        if name in owner['routines']:
            target, routine = resolve_routine(owner, linked_plans, name, owner['routines'][name])
            if routine is not None:
                key = target['program'], name
                if key not in visited_routines:
                    visited_routines.add(key)
                    pending.append((target, routine['body']))
    return None


def bounded_child(plan, linked_plans, tick, *, segment=None, predefined_files=()):
    """Check an isolated child body or its requested execution segment."""
    if not _isolated(plan, linked_plans, tick):
        return None
    rules = _SegmentRules(plan, tick, predefined_files=predefined_files)
    body = plan['body'] if segment is None else plan['body'][slice(*segment)]
    if not all(rules.statement(node) or explicit_pause(node) for node in body):
        return None
    if rules.uses_teach:
        return 'teach'
    if not rules.uses_pose and (segment is not None or any(explicit_pause(node) for node in body)):
        return 'scalar'
    return None
