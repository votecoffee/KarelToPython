"""Bounded read-before-write discovery from checked generated Python contracts."""
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
import hashlib
from itertools import chain, groupby, islice, product, tee
import math
from pathlib import Path
import re

from .compiler_language import BUILTIN_SIGNATURES, CONSTANT_BUILTINS, INTEGRAL_TYPES, PREDEFINED_CONSTANTS
from .dynamic import (
    BYNAME_PATH, MAX_LEAVES, NAMED_GLOBAL_ROOT, UNKNOWN_CREATION_TYPE, creation_cost, creation_type,
    file_storage_cost, named_path_step, normalized_name, rename_names, rename_plan, renamed_key, root_member,
)
from .extended import (
    OUTPUT_PORTS, PORT_TYPES, PREDEFINED_FILE_NAMES, PROGRAM_ATTRIBUTES, PROGRAM_TEXT_ATTRIBUTES, PROGRAM_WRITABLE_ATTRIBUTES,
    ZERO_BASED_PORTS, ProgramAttributes, _parse_system_variable_path, path_conversion_layout, path_node_size, port_value,
)
from .file_io import (
    DEFAULT_FILE_ATTRIBUTE_VALUE, MAX_PATH_IO_FIELDS, OPEN_FILE_SIGNATURE,
    expand_read_breaks, path_io_field_count, path_io_indexes,
)
from .fileops import NAMED_FILE_SIGNATURES, check_name
from .input_contract import extract, InputContractError
from .input_file_output import EditableAggregateWrite, FileKey, MemoryOutputs, UnknownFileBytes, editable_binary_piece
from .input_guard_ranges import (
    GuardInterval, RoundTruncRange, guard_interval_bounds, intersect_guard_intervals, round_trunc_difference_range,
)
from .input_guards import (
    GuardComparison, GuardLogic, GuardPortProjection, GuardRead, GuardSampleQuery, INDEX_SCALAR_TYPES,
    REVERSED_COMPARISONS, SAMPLE_METADATA_ARITIES,
    affine_comparison_paths, comparison_paths, guard_index_names, guard_index_routine, guard_integer_index_key,
    guard_paths, guard_reads_call,
    guard_reads_port, guard_repeat_captures, real_pair_comparison_paths, round_trunc_comparison_paths,
    rounded_index_range, storage_projection,
)
from .input_model_transfers import evaluate_model_paths, evaluate_model_variables
from .input_position_values import (
    POSITION_CLEARED, POSITION_GETTERS, POSITION_MODIFIED, POSITION_SERVICES, POSITION_SETTERS,
    checked_position_facts, merge_positions, position_register_result,
)
from .input_named_task_values import collection_prefix_container, task_named_storage_addresses
from .input_task_segments import (
    BANK_TASK_CALLS, DATA_UNINIT_TYPES, FILE_TASK_QUERIES, NAMED_VARIABLE_CALLS, REGISTER_SERVICES,
    STRUCTURED_LOOPS, TASK_DATA_AGGREGATES, TASK_HANDOFF_STRUCTURES, TASK_ROUTINE_VALUES,
    TaskHandoff, TaskHandoffBranchWait, TaskHandoffCaseLabel, TaskHandoffForExit, TaskHandoffLoopTest,
    TaskHandoffReturn, TaskHandoffUsingExit, TaskLoopFrame, TaskPauseCapture, TaskUsingFrame,
    bank_call_plan, bank_task_plan, bind_condition_samples, bounded_child,
    checked_file_index_expression, checked_record_capture_rules,
    explicit_pause, file_selector_result, file_task_signature, file_task_storage,
    named_file_continuation_end, named_file_task_signature,
    path_task_signature, path_task_storage,
    queue_task_signature, queue_task_storage, staged_entry_rules,
    resolve_routine, split_condition_captures,
    scalar_task_operator,
    select_case_labels, selector_path_edit, selector_unpos, source_task_pause,
    structured_child, task_data_storage, task_handoff_window, task_pause_wait_target, task_pause_wait_window,
    task_resource_storage,
    task_scalar_operand,
    variable_task_signature,
)
from .input_teach_catalog import TEACH_CATALOG_SERVICES, TEACH_EDIT_SERVICES
from .input_teach_discovery import (
    TEACH_HANDLE_SERVICES, TEACH_POSITION_GETTERS, TEACH_POSITION_SECTIONS, TEACH_POSITION_SERVICES,
    TEACH_SCALAR_GETTERS, TEACH_SCALAR_SECTIONS, TEACH_SCALAR_SETTERS, TeachDiscovery, TeachFacts,
)
from .position_register_models import register_description
from .io_plan import ReadPlan, WriteItem, contract_read_plan, contract_write_item, contract_write_plan
from .input_queue_copy import copy_control_count, copy_queue_cases, summarize_queue_copies
from .queue_operations import (
    QUEUE_EDIT_INPUTS, QUEUE_ENTRY_NOT_FOUND, QUEUE_OK, QUEUE_SIGNATURES, QUEUE_VALUE_EDITS,
    plan_queue_copy, plan_queue_edit,
)
from .input_robot_tables import RobotTableFacts
from .input_select_cases import (
    RealLabelRange, SelectPath, affine_equality_coordinate, affine_select_paths, integer_affine_projection,
    mapped_select_paths, project_integer_labels, select_paths,
)
from .input_robot_transfers import inspect_robot_variable, transfer_robot_variable
from .input_robot_values import (
    CONFIG_TEXT_CONVERSIONS, GEOMETRY_FUNCTIONS, POSE_CONSTRUCTORS, ROBOT_CONVERSIONS, ROBOT_RANGE_QUERIES,
    ROBOT_SNAPSHOTS, RobotFactsUnavailable, capture_geometry_value, capture_unpos_value, check_robot_range,
    compare_pose_facts,
    construct_pose, constructor_schema, convert_config_text, convert_known_robot_value, convert_robot_coordinates,
    current_robot_facts,
    evaluate_robot_aggregate, evaluate_robot_assignment, unpos_output_facts,
)
from .inspection import (
    CATALOG_SCAN_LIMIT, catalog_key, catalog_type_matches, describe, effective_list_options,
    effective_program_list_options, merge_program_record, program_attribute_key, program_attribute_value,
    program_list_page, variable_list_page,
)
from .input_string_order import (
    STRING_ORDER_SIGNS, detach_string_comparisons, merge_string_orders, possible_string_orders, string_equality_proof,
    string_order_component,
)
from .input_string_ranges import (
    LAST_CHAR, OPPOSITE_STRING_ORDER, StringDomain, intersect_string_ranges, project_lesser_string_ranges,
    propagate_string_ranges, restrict_string_range, split_string_range, string_range_choices,
)
from .input_string_relations import (
    StringRelation, affected_string_peers, merge_string_relations, unequal_string_neighbors,
)
from .input_value_conversions import (
    BOUNDED_TEXT_BUILTINS, INTEGER_DOMAINS, MAX_SCALAR_CHOICES, MAX_SERVICE_CASES, SCALARS, UNKNOWN, Value as _Value,
    array_dimensions as _array_dimensions,
    array_prefix_addresses, array_prefix_values, bounded_operator_result, convert_value_facts, data_uninit_state, detached_facts,
    bounded_numeric_builtin_result, bounded_text_builtin_choices, editable_aggregate_fields, evaluated_scalar_builtin,
    integer_value_bounds, materialized_value, merge_position_bases, merge_scalar_choices, operand_cases,
    position_basis_paths, real_value_bounds,
    scalar_options, stored_value as _stored_value,
    variable_array_prefix_size, variable_transfer_policy, with_integer_storage_bounds,
)
from .schema_conversion import DATA_AGGREGATE_CONVERTERS, MODEL_CONVERSIONS, pythonic_schema_conversion
from .storage import collection_array_cost, list_spec, tuple_spec
from . import runtime as rt


DEFAULT_EMPTY_PATH = object()
INITIAL_BINDING = object()
MAYBE_ATTRIBUTE = object()
MISSING_PATH_RECORD = object()
MAX_STEPS = 100000
MAX_LOOP_ITERATIONS = 32
MAX_INPUTS = 2048
MAX_CALL_DEPTH = 32
MAX_FACTS = 32767
MAX_BYTES = 16 * 1024 * 1024
SCALAR_PURE = {name: len(BUILTIN_SIGNATURES[name][0]) for name in CONSTANT_BUILTINS}
PURE = set(SCALAR_PURE) | {'ATAN','LOG','LEN','VEC','POS','FRAME','INV',
        'MIRROR','DOT','CROSS','MAG','UNIT','NORMAL','APPROACH','ORIENT'}


class InputDiscoveryError(ValueError):
    pass


class _Limit(Exception):
    pass


class _ActivationUnknown(Exception):
    pass


class _TaskOrderUnknown(Exception):
    pass


@dataclass
class _DivergentTaskWaits(_TaskOrderUnknown):
    origin: dict | TaskHandoffReturn
    outcomes: list[tuple]


class _GuardPredicateUnmapped(_TaskOrderUnknown):
    """A checked scalar expression lacks a proof that partitions its truth values."""


@dataclass
class _GuardReadPending(Exception):
    key: str | int
    source: dict
    location: '_Location | None' = None


class _GuardReferencePending(_GuardReadPending):
    """The checked operand needs its address bound before its value is used."""


@dataclass(frozen=True)
class _GuardReference:
    key: str | int
    source: dict
    location: '_Location'

    @property
    def spec(self):
        return self.location.spec


@dataclass
class _GuardSplitPending(Exception):
    argument: '_GuardArgumentRange'


@dataclass(frozen=True)
class _PathRecordSlot:
    path: '_Location'
    position: int
    generation: int

    @property
    def key(self):
        return self.generation, self.position


@dataclass(frozen=True)
class _Location:
    kind: str
    owner: str
    root: object
    parts: tuple = ()
    spec: object = field(default=None, compare=False, hash=False)
    root_spec: object = field(default=None, compare=False, hash=False)
    path_slot: _PathRecordSlot | None = field(default=None, compare=False, hash=False)
    retains_path_record: bool = field(default=False, compare=False, hash=False)
    saved_binding: bool = field(default=False, compare=False, hash=False)
    creation_number: int = 0

    @property
    def named_data(self):
        return ((self.saved_binding or self.kind == 'created-variable') and self.root_spec[0] != 'PATH'
                and not _path_array_cell_type(self.root_spec))

    @property
    def key(self):
        identity = (self.root, self.creation_number) if self.creation_number else self.root
        return self.kind, self.owner, identity, self.parts

    @property
    def path(self):
        text = str(self.root)
        for kind, value in self.parts:
            text += ('.' + value if kind == 'field' else
                     '[group=' + (str(value) if value is not None else 'caller-default') + ']' if kind=='group'
                     else '[' + kind.replace('created-', 'source-created ') + ']' if kind in ('created-node', 'created-header')
                     else '[' + str(value) + ']')
        return text


def _known_missing(value):
    return value.uninitialized or any(fact.uninitialized for fact in (value.facts or {}).values())


@dataclass(frozen=True)
class _GuardIndexSource:
    location: _Location
    operation: str | None = None
    offset: int = 0
    direction: int = 1

    @property
    def integral_result(self):
        return self.operation is not None or self.location.spec[0] in INTEGRAL_TYPES

    @property
    def projection(self):
        return self.operation, self.direction, self.offset

    def transformed(self, direction, offset):
        return replace(self, direction=direction * self.direction, offset=direction * self.offset + offset)

    def result_interval(self, low, high):
        if self.operation is not None:
            convert = round if self.operation == 'ROUND' else math.trunc
            low, high = convert(low), convert(high)
        if self.direction == -1:
            low, high = -high, -low
        return low + self.offset, high + self.offset

    def argument_interval(self, low, high, *, invert_rounding=True):
        if self.integral_result:
            # Widened integers occupy only the whole-number points of a REAL interval.
            low, high = math.ceil(low), math.floor(high)
            if low > high:
                return None
        low, high = low - self.offset, high - self.offset
        if self.direction == -1:
            low, high = -high, -low
        if invert_rounding and self.operation is not None:
            low = rounded_index_range(self.operation, low)[0]
            high = rounded_index_range(self.operation, high)[1]
        return low, high


@dataclass(frozen=True)
class _GuardResultCases:
    location: _Location
    intervals: tuple[tuple[int | bool, GuardInterval], ...]

    def transformed(self, direction, offset):
        return replace(self, intervals=tuple((direction * index + offset, interval)
                                             for index, interval in self.intervals))

    def result_ranges(self, choices):
        """Return the mapped ranges only when every requested result is covered."""
        # Widened integer choices compare exactly with their REAL equivalents.
        keys = {(type(choice) is bool, choice) for choice in choices}
        pairs = tuple((value, interval) for value, interval in self.intervals
                      if (type(value) is bool, value) in keys)
        return pairs if {(type(value) is bool, value) for value, _ in pairs} == keys else None


@dataclass(frozen=True)
class _GuardArgumentRange:
    location: _Location
    intervals: tuple[GuardInterval, ...]


@dataclass(frozen=True)
class _GuardEvaluation:
    """Keep proven source ranges independently of staged read permission."""

    ranges: dict[tuple, _GuardArgumentRange]
    allow_pending_reads: bool = False
    deferred_references: bool = False


@dataclass(frozen=True)
class _GuardRoutinePaths:
    returned: _Value | None
    continues: bool
    condition: _GuardArgumentRange | None = None


def _path_conversion_needs_model(layout, node_count):
    return layout[1] == 'kinematic' or (layout[0] == 'kinematic' and node_count > 0)


@dataclass(eq=False, frozen=True)
class _Handler:
    plan: dict
    frames: tuple
    clauses: list
    captures: dict


@dataclass(frozen=True)
class _TaskForHeader:
    node: dict
    counter: _Location
    initializing: bool = True

    @property
    def operand(self):
        return self.node['args'][1 if self.initializing else 2]


@dataclass(frozen=True)
class _TaskRepeatCapture:
    terms: tuple[dict, ...]
    predicate: dict
    samples: 'tuple[_Value | _TaskQueueValue | _Location, ...]' = ()
    check_scalar: bool = False


@dataclass(frozen=True)
class _TaskNumericSelect:
    source: _Location | None
    projection: tuple[int, int] | None
    pending: tuple[SelectPath, ...] = ()
    real_integrality: bool | None = None
    compared_sources: frozenset[tuple] = frozenset()


@dataclass(frozen=True)
class _TaskSelect:
    node: dict
    selected: _Value
    category: str
    labels: tuple[tuple[int, dict], ...]
    index: int = 0
    match: int | None = None
    captured_labels: tuple[tuple[int, tuple | range | RealLabelRange], ...] | None = None
    source_capture: object | None = None
    pending_label: tuple[tuple[SelectPath, ...], _Location | None] | None = None
    numeric_range: _TaskNumericSelect | None = None


@dataclass(frozen=True)
class _SelectSnapshot:
    owner: str
    constant: object
    choices: tuple
    integer_bounds: tuple[int, int] | None
    string_exclusions: frozenset[str]
    string_range: tuple[str, str] | None
    real_bounds: GuardInterval | None


@dataclass(frozen=True)
class _TaskFixedSelect:
    node: dict
    scope: object
    labels: tuple[tuple[int, dict, object], ...]


@dataclass(frozen=True)
class _TaskExpression:
    node: dict
    consumer: '_TaskValueConsumer'
    values: tuple[_Value, ...] = ()
    result_cases: list | None = None


@dataclass(frozen=True)
class _TaskArguments:
    """Keep already evaluated arguments while a later argument suspends."""

    call: dict
    consumer: '_TaskValueConsumer | None'
    actuals: 'tuple[_Location | _Value | _TaskQueueValue, ...]' = ()
    result_cases: list | None = None
    # A bounded storage selector can suspend before producing a reference or value.
    checked_reference_selection: bool = False
    scalar_interface: bool = False
    ordinary_data_interface: bool = False
    detached_value_interface: bool = False
    detached_references: frozenset[int] = frozenset()


@dataclass(frozen=True)
class _TaskCallResults:
    values: 'list[_Value | _TaskQueueValue]' = field(default_factory=list)


@dataclass(frozen=True)
class _VariableSource:
    value: _Value
    array: tuple[_Location, '_Flow'] | None = None
    shaped_record: bool = False
    queue: '_TaskQueueValue | None' = None


@dataclass(frozen=True)
class _SharedNamedStorage:
    cells: frozenset
    aggregates: frozenset
    containers: frozenset
    paths: frozenset
    whole_paths: frozenset
    whole_depths: dict
    queues: frozenset

    @property
    def active(self):
        return bool(self.cells or self.whole_paths or self.queues)

    def whole_path_key(self, key):
        if key is None:
            return None
        depth = self.whole_depths.get(key[:3])
        return (*key[:3], key[3][:depth]) if depth is not None else None

    def whole_path_member(self, key):
        return self.whole_path_key(key) in self.whole_paths

    def shares_cell(self, key):
        return key in self.cells or key in self.queues or self.whole_path_member(key)


@dataclass(frozen=True)
class _TaskServiceCall:
    call: dict
    signature: tuple[tuple[str, str], ...]
    bank_inputs: int | None = None
    actuals: tuple[_Location | _Value | _VariableSource | FileKey, ...] = ()

    @property
    def transfers_variable_storage(self):
        index = len(self.actuals)
        return (self.call['value'] in NAMED_VARIABLE_CALLS and index < len(self.signature)
                and self.signature[index][1] == 'VARIABLE')

    @property
    def captures_variable_source(self):
        return self.call['value'] == 'SET_VAR' and self.transfers_variable_storage


@dataclass(frozen=True)
class _TaskAssignment:
    node: dict
    spec: list
    port: tuple[str, dict] | None = None


@dataclass(frozen=True)
class _TaskPortAccess:
    node: dict
    port: str
    index: dict
    consumer: '_TaskValueConsumer | None'
    value: _Value | None = None


@dataclass(frozen=True)
class _TaskPathAssignment:
    node: dict
    spec: list


@dataclass(frozen=True)
class _TaskQueueAssignment:
    node: dict


@dataclass(frozen=True)
class _TaskSelection:
    node: dict
    location: _Location
    selectors: tuple[dict, ...]
    consumer: '_TaskValueConsumer | _TaskCollectionValue'
    reading: bool = False
    assignment: '_Value | _TaskQueueValue | None' = None
    indices: 'tuple[_Value, ...]' = ()
    path_generation: int | None = None
    read_record_field: tuple[str, str] | None = None
    checked_file_receiver: bool = False

    @property
    def is_collection_assignment(self):
        consumer = self.consumer.consumer if isinstance(self.consumer, _TaskCollectionValue) else self.consumer
        return isinstance(consumer, (_TaskPathAssignment, _TaskQueueAssignment))

    @property
    def bounded_frame_count(self):
        standalone = self.is_collection_assignment or isinstance(
            self.consumer, (_TaskAssignment, _TaskPathQuery, _TaskQueueUninit),
        )
        standalone = standalone or self.captures_for_counter
        standalone = standalone or (self.reading and not isinstance(self.consumer, _TaskArrayLength))
        return 1 if standalone else 2

    @property
    def captures_for_counter(self):
        return isinstance(self.consumer, dict) and self.consumer['kind'] == 'for'


@dataclass(frozen=True)
class _TaskResultSelection:
    node: dict
    consumer: '_TaskValueConsumer'
    values: 'tuple[_Value | _TaskQueueValue | _Location, ...]' = ()


@dataclass(frozen=True)
class _TaskArrayLength:
    node: dict
    consumer: '_TaskValueConsumer'
    values: 'tuple[_Value | _TaskQueueValue | _Location, ...]' = ()


@dataclass(frozen=True)
class _TaskDataUninit:
    consumer: '_TaskValueConsumer'
    line: int | None


@dataclass(frozen=True)
class _TaskPathQuery:
    consumer: '_TaskValueConsumer'
    node_size: bool = False


@dataclass(frozen=True)
class _TaskCollectionValue:
    consumer: '_TaskValueConsumer'


@dataclass(frozen=True)
class _TaskFile:
    node: dict
    consumer: '_TaskValueConsumer | None' = None
    key: FileKey | None = None
    values: tuple[object, ...] = ()
    result_cases: list | None = None
    signature: tuple[tuple[str, str], ...] | None = None


@dataclass(frozen=True)
class _TaskFileTransfer:
    result_cases: list


@dataclass(frozen=True)
class _TaskWrite:
    node: dict
    items: tuple[WriteItem, ...]
    file_key: FileKey | None = None
    index: int = 0
    values: tuple[_Value, ...] = ()
    aggregate: rt._AggregateWriteValue | EditableAggregateWrite | None = None
    rendered_pieces: int = 0
    rendered_length: int = 0
    file_pieces: tuple[str | bytes | UnknownFileBytes, ...] = ()

    @property
    def capturing_ordinary_aggregate(self):
        if self.aggregate is not None or self.index >= len(self.items):
            return False
        capture = self.items[self.index].capture
        return capture.collection is None and capture.data_type in TASK_DATA_AGGREGATES


@dataclass(frozen=True)
class _TaskQueue:
    generation: int
    entries: tuple[tuple[int, object], ...] = ()
    sequence: int = 0
    buffer: tuple | None = None


@dataclass(frozen=True, eq=False)
class _QueueBranchOrigin:
    key: tuple


@dataclass(frozen=True, eq=False)
class _JoinedQueue:
    """A detached queue whose branches disagree on layout or initialization."""

    max_entries: int
    origin: _QueueBranchOrigin
    generation: int
    may_be_uninitialized: bool = False


def _detached_task_queue(queue):
    return isinstance(queue, _TaskQueue) and queue.buffer is None


def _queue_uninit_value(queue):
    if isinstance(queue, _JoinedQueue) and queue.may_be_uninitialized:
        return _Value(spec=['BOOLEAN'], scalar_choices=(False, True))
    if isinstance(queue, (_TaskQueue, _JoinedQueue)) or queue is None:
        return _Value(queue is None, spec=['BOOLEAN'])
    return _Value(spec=['BOOLEAN'])


def _task_queue_entry_bound(queue):
    if isinstance(queue, _JoinedQueue):
        return queue.max_entries
    return len(queue.entries) if queue is not None else 0


@dataclass(frozen=True)
class _TaskQueueEdit:
    entries: tuple[tuple[int, object], ...]
    sequence: int
    writes: tuple[tuple[_Location, object], ...]


@dataclass(frozen=True)
class _TaskQueueField:
    location: _Location
    snapshot: _TaskQueue
    index: int
    spec = ('INTEGER',)


@dataclass(frozen=True)
class _TaskReadField:
    location: _Location
    # Detached references carry runtime validators, including whole POSITION membership.
    target: rt.Reference | rt._PositionReadField
    alternatives: tuple[_Location, ...] = ()
    choice_operand: int | None = None

    @property
    def spec(self):
        return self.location.spec


@dataclass(frozen=True)
class _TaskQueueValue:
    spec: list
    cells: tuple[tuple[tuple, _TaskQueue | _JoinedQueue | None], ...]


@dataclass(frozen=True)
class _TaskQueueUninit:
    consumer: '_TaskValueConsumer'


@dataclass(frozen=True)
class _TaskRead:
    node: dict
    file_key: FileKey
    plan: ReadPlan
    index: int = 0
    leaves: tuple[_TaskReadField | _TaskQueueField, ...] = ()
    formats: tuple[object, ...] = ()
    fields: tuple[tuple[_TaskReadField | _TaskQueueField, tuple[int, ...]], ...] = ()
    field_offsets: tuple[int, ...] = (0,)


@dataclass(frozen=True)
class _TaskPathRead:
    operand: dict
    bounds: tuple[dict, ...]
    location: _Location | None = None
    values: tuple[_Value, ...] = ()


@dataclass(frozen=True)
class _TaskPathService:
    node: dict
    signature: tuple[tuple[str, str], ...]
    values: tuple[_Location | _Value, ...] = ()
    source_generation: int | None = None


@dataclass(frozen=True)
class _TaskCollectionWrite:
    operand: dict
    schema: list
    bounds: tuple[dict, ...]
    location: _Location | None = None
    generation: int | None = None
    values: tuple[_Value, ...] = ()
    snapshot: _Value | _TaskQueueValue | None = None


_TaskValueConsumer = (dict | _TaskSelect | _TaskFixedSelect | _TaskForHeader | TaskLoopFrame | _TaskExpression |
                      _TaskArguments | _TaskCallResults | _TaskAssignment | _TaskSelection | _TaskResultSelection |
                      _TaskArrayLength | _TaskWrite | _TaskRepeatCapture | TaskPauseCapture | _TaskServiceCall |
                      _TaskPortAccess |
                      _TaskCollectionWrite |
                      _TaskFile | _TaskRead | _TaskPathRead | _TaskPathService |
                      _TaskPathAssignment | _TaskPathQuery |
                      _TaskQueueAssignment | _TaskQueueUninit | _TaskDataUninit | TaskUsingFrame)


@dataclass(frozen=True)
class _TaskCheckedReturn:
    node: dict
    selected: bool


@dataclass(frozen=True)
class _TaskPredicateValue:
    consumer: _TaskValueConsumer
    value: _Value


@dataclass(frozen=True)
class _TaskRoutine:
    """Keep bindings alive until the invocation's blocks finish unwinding."""

    frame: dict
    consumer: _TaskValueConsumer | None = None
    result: _Value | _TaskQueueValue | None = None
    return_cases: list | None = None

    @property
    def returns_without_value(self):
        return self.consumer is None and self.return_cases is None and self.frame['result'] is None


@dataclass(frozen=True)
class _PausedTaskPath:
    flow: '_Flow'
    continuation: tuple[tuple[list, int] | TaskLoopFrame | TaskUsingFrame | _TaskRoutine | _TaskExpression | _TaskSelection |
                        _TaskRead | _TaskWrite | _TaskServiceCall | _TaskFile | _TaskPathService, ...] = ()


@dataclass(eq=False, frozen=True)
class _Suspension:
    blocks: tuple[tuple[list, int] | TaskLoopFrame | _TaskRoutine | _TaskSelect |
                  _TaskForHeader | _TaskExpression | _TaskArguments | _TaskSelection | _TaskWrite |
                  _TaskServiceCall | _TaskPortAccess | _TaskCollectionWrite | _TaskFile | _TaskRead |
                  _TaskPathRead | _TaskPathService |
                  TaskUsingFrame, ...]
    flow: '_Flow'
    path_outcomes: tuple[_PausedTaskPath, ...] = ()
    # Set when a synchronized handoff proves that the caller reached this pause.
    handoff_generation: int | None = None


@dataclass(frozen=True)
class _PathOrder:
    """Current record order and the identities kept by detached references."""

    nodes: tuple
    header: int | None = None
    detached: frozenset[int] = frozenset()
    generation: int = 0
    retired_slots: dict = field(default_factory=dict)
    previous_max_size: int = 0
    inserted: frozenset[int] = frozenset()
    header_generation: int = 0

    @property
    def header_origin(self):
        return 0 if self.header is None else -self.header

    def slot_generation(self, position):
        return self.header_generation if position == 0 else self.generation

    def retains_slot(self, slot):
        if slot.generation != self.slot_generation(slot.position):
            return slot.key in self.retired_slots
        # A successfully captured list position can be temporarily vacant.
        return 0 <= slot.position <= max(len(self.nodes), self.previous_max_size)

    def slot_origin(self, slot):
        if slot.generation != self.slot_generation(slot.position):
            return self.retired_slots.get(slot.key)
        if slot.position == 0:
            return self.header_origin
        return self.nodes[slot.position - 1] if 1 <= slot.position <= len(self.nodes) else None


@dataclass(frozen=True, eq=False)
class _JoinedPath:
    """Identify a PATH published from several branches at one handoff."""

    # An empty tuple means the joined state has an exact record order.
    lengths: tuple[int, ...] = ()


@dataclass
class _Flow:
    defined: set = field(default_factory=set)
    assigned: set = field(default_factory=set)
    maybe: set = field(default_factory=set)
    constants: dict = field(default_factory=dict)
    stopped: bool = False
    opaque: bool = False
    handlers: dict = field(default_factory=dict)
    requested_tasks: set = field(default_factory=set)
    paused_tasks: dict = field(default_factory=dict)
    task_order_unknown: bool = False
    path_shape_unknown: bool = False
    # Original node indexes are positive; source-created nodes use negative
    # identities. None marks a receiver with uncertain order.
    path_orders: dict = field(default_factory=dict)
    uninitialized: set = field(default_factory=set)
    changed_path_aggregates: set = field(default_factory=set)
    # True is a shaped record, False is the whole missing marker, None is an
    # overwritten record with no proof. Missing keys may use the saved layout.
    record_storage: dict = field(default_factory=dict)
    # Layouts of replaced descriptors still held by an evaluated operand.
    retired_paths: dict = field(default_factory=dict)
    # None for a key means predecessor flows disagree on its presence or number.
    variable_entries: dict = field(default_factory=dict)
    next_variable_entry: int | None = 1
    # Current names point to stable storage. None removes a name, while
    # UNKNOWN indicates that predecessor flows disagree.
    named_bindings: dict = field(default_factory=dict)
    creation_counts: dict = field(default_factory=dict)
    allocated_variable_units: int | None = 0
    program_attributes: dict = field(default_factory=dict)
    numeric_kinds: dict = field(default_factory=dict)
    port_simulation: dict = field(default_factory=dict)
    position_cells: dict = field(default_factory=dict)
    position_order_unknown: bool = False
    robot_tables: RobotTableFacts = field(default_factory=RobotTableFacts)
    teach: TeachFacts = field(default_factory=TeachFacts)
    scalar_choices: dict = field(default_factory=dict)
    task_queues: dict = field(default_factory=dict)
    task_file_outputs: MemoryOutputs | None = field(default_factory=MemoryOutputs)
    integer_bounds: dict = field(default_factory=dict)
    string_exclusions: dict = field(default_factory=dict)
    # Each pair records equality and the smaller capacity of its two STRING cells.
    string_relations: dict = field(default_factory=dict)
    string_ranges: dict = field(default_factory=dict)
    # Directed keys record <=, strengthened to < when the value is True.
    string_orders: dict = field(default_factory=dict)
    string_order_widths: dict = field(default_factory=dict)
    # After a label writes to the source, retain facts from before the write.
    select_sources: dict[object, _Location | _SelectSnapshot] = field(default_factory=dict)
    joined_paths: dict[tuple, _JoinedPath] = field(default_factory=dict)
    # Each matrix is stored once, at the NORMAL.X address of its POSITION.
    position_bases: dict = field(default_factory=dict)
    real_bounds: dict[tuple, GuardInterval] = field(default_factory=dict)

    def copy(self):
        return _Flow(self.defined.copy(),self.assigned.copy(),self.maybe.copy(),
                     self.constants.copy(),self.stopped,self.opaque,self.handlers.copy(),
                     self.requested_tasks.copy(),self.paused_tasks.copy(),self.task_order_unknown,
                     self.path_shape_unknown,self.path_orders.copy(),self.uninitialized.copy(),
                     self.changed_path_aggregates.copy(),self.record_storage.copy(),self.retired_paths.copy(),
                     self.variable_entries.copy(),self.next_variable_entry,
                     self.named_bindings.copy(),self.creation_counts.copy(),self.allocated_variable_units,
                     self.program_attributes.copy(),self.numeric_kinds.copy(),self.port_simulation.copy(),
                     self.position_cells.copy(),self.position_order_unknown,self.robot_tables.copy(),
                     self.teach.copy(), self.scalar_choices.copy(), self.task_queues.copy(), self.task_file_outputs,
                     self.integer_bounds.copy(), self.string_exclusions.copy(), self.string_relations.copy(),
                     self.string_ranges.copy(), self.string_orders.copy(), self.string_order_widths.copy(),
                     self.select_sources.copy(), self.joined_paths.copy(), self.position_bases.copy(),
                     self.real_bounds.copy())

    def take(self, other):
        self.handlers = other.handlers
        self.requested_tasks, self.paused_tasks = other.requested_tasks, other.paused_tasks
        self.task_order_unknown = other.task_order_unknown
        self.path_shape_unknown, self.path_orders = other.path_shape_unknown, other.path_orders
        self.joined_paths = other.joined_paths
        self.position_bases = other.position_bases
        self.real_bounds = other.real_bounds
        self.defined,self.assigned,self.maybe,self.constants = other.defined,other.assigned,other.maybe,other.constants
        self.stopped,self.opaque = other.stopped,other.opaque
        self.uninitialized = other.uninitialized
        self.changed_path_aggregates = other.changed_path_aggregates
        self.record_storage = other.record_storage
        self.retired_paths = other.retired_paths
        self.variable_entries, self.next_variable_entry = other.variable_entries, other.next_variable_entry
        self.named_bindings = other.named_bindings
        self.creation_counts = other.creation_counts
        self.allocated_variable_units = other.allocated_variable_units
        self.program_attributes = other.program_attributes
        self.numeric_kinds = other.numeric_kinds
        self.port_simulation = other.port_simulation
        self.position_cells = other.position_cells
        self.position_order_unknown = other.position_order_unknown
        self.robot_tables = other.robot_tables
        self.teach = other.teach
        self.scalar_choices = other.scalar_choices
        self.task_queues = other.task_queues
        self.task_file_outputs = other.task_file_outputs
        self.integer_bounds = other.integer_bounds
        self.string_exclusions = other.string_exclusions
        self.string_relations = other.string_relations
        self.string_ranges = other.string_ranges
        self.string_orders = other.string_orders
        self.string_order_widths = other.string_order_widths
        self.select_sources = other.select_sources


def _merge_string_exclusions(flows, constants, choices):
    merged = {}
    keys = set().union(*(flow.string_exclusions for flow in flows))
    for key in keys - constants.keys() - choices.keys():
        exclusions = set().union(*(flow.string_exclusions.get(key, ()) for flow in flows))
        for flow in flows:
            if key not in flow.defined:
                exclusions.clear()
                break
            value = flow.constants.get(key)
            if type(value) is str:
                exclusions.discard(value)
            elif flow.scalar_choices.get(key):
                exclusions.difference_update(flow.scalar_choices[key])
            else:
                exclusions.intersection_update(flow.string_exclusions.get(key, ()))
            if not exclusions:
                break
        if exclusions:
            merged[key] = frozenset(exclusions)
    return merged


def _merge_string_ranges(flows, constants, choices):
    merged = {}
    keys = set().union(*(flow.string_ranges for flow in flows))
    for key in keys - constants.keys() - choices.keys():
        limits = []
        for flow in flows:
            if key not in flow.defined:
                break
            constant = flow.constants.get(key)
            values = (constant,) if type(constant) is str else flow.scalar_choices.get(key, ())
            bounds = (min(values), max(values)) if values else flow.string_ranges.get(key)
            if bounds is None:
                break
            limits.append(bounds)
        else:
            merged[key] = min(lower for lower, _ in limits), max(upper for _, upper in limits)
    return merged


def _merge(flows):
    live = [flow for flow in flows if not flow.stopped]
    if not live:
        result=flows[0].copy();result.stopped=True;return result
    first=live[0]
    constants={key:value for key,value in first.constants.items()
               if all(key in other.constants and type(value) is type(other.constants[key]) and value==other.constants[key] for other in live[1:])}
    choices = {}
    for key in (first.constants.keys() | first.scalar_choices.keys()) - constants.keys():
        groups = []
        for flow in live:
            if key not in flow.defined:
                break
            value = flow.constants.get(key, UNKNOWN)
            if type(value) in (bool, int, str) or (type(value) is float and math.isfinite(value)):
                groups.append((value,))
            else:
                groups.append(flow.scalar_choices.get(key, ()))
        else:
            merged = merge_scalar_choices(groups)
            if len(merged) > 1:
                choices[key] = merged
    bounds = {}
    for key in set().union(*(flow.integer_bounds for flow in live)) - constants.keys():
        limits = []
        for flow in live:
            if key not in flow.defined:
                break
            constant = flow.constants.get(key)
            bound = (constant, constant) if type(constant) is int else flow.integer_bounds.get(key)
            if bound is None:
                break
            limits.append(bound)
        else:
            bounds[key] = (min(lower for lower, _ in limits), max(upper for _, upper in limits))
    real_bounds = {}
    for key in set().union(*(flow.real_bounds for flow in live)) - constants.keys():
        limits = []
        for flow in live:
            fact = _Value(flow.constants.get(key, UNKNOWN), key in flow.defined, ['REAL'],
                          scalar_choices=flow.scalar_choices.get(key, ()), real_bounds=flow.real_bounds.get(key))
            bound = real_value_bounds(fact)
            if bound is None:
                break
            limits.append(bound)
        else:
            span = (min(lower for lower, _ in limits), max(upper for _, upper in limits))
            restriction = first.real_bounds.get(key)
            if isinstance(restriction, RoundTruncRange) and all(
                    isinstance(window := flow.real_bounds.get(key), RoundTruncRange)
                    and window.difference == restriction.difference for flow in live[1:]):
                real_bounds[key] = RoundTruncRange(span, restriction.difference)
            else:
                real_bounds[key] = span
    handlers = {}
    for flow in live:
        for key, definitions in flow.handlers.items():
            handlers.setdefault(key, {}).update(dict.fromkeys(definitions))
    pauses = {}
    uncertain = any(flow.task_order_unknown for flow in live)
    for flow in live:
        for name, cursor in flow.paused_tasks.items():
            # None means the task is parked at entry. A branch that did
            # not launch it cannot share that pause.
            if any(branch.paused_tasks.get(name, UNKNOWN) is not cursor for branch in live):
                uncertain = True
            pauses[name] = cursor
    path_orders = {}
    for key in set().union(*(flow.path_orders for flow in live)):
        order = first.path_orders.get(key)
        path_orders[key] = order if all(flow.path_orders.get(key) == order for flow in live) else None
    record_storage = {}
    for key in set().union(*(flow.record_storage for flow in live)):
        state = first.record_storage.get(key)
        record_storage[key] = state if all(flow.record_storage.get(key) is state for flow in live) else None
    retired_paths = {key: order for key, order in first.retired_paths.items()
                     if all(other.retired_paths.get(key) == order for other in live[1:])}
    variable_entries = {}
    for key in set().union(*(flow.variable_entries for flow in live)):
        entry = first.variable_entries.get(key)
        variable_entries[key] = entry if all(flow.variable_entries.get(key) == entry for flow in live[1:]) else None
    next_entry = first.next_variable_entry
    if any(flow.next_variable_entry != next_entry for flow in live[1:]):
        next_entry = None
    names = {}
    for key in set().union(*(flow.named_bindings for flow in live)):
        binding = first.named_bindings.get(key, INITIAL_BINDING)
        for flow in live[1:]:
            other = flow.named_bindings.get(key, INITIAL_BINDING)
            if binding != other or isinstance(binding, _Location) and binding.spec != other.spec:
                binding = UNKNOWN
                break
        names[key] = binding
    creation_counts = {}
    for flow in live:
        for key, number in flow.creation_counts.items():
            creation_counts[key] = max(number, creation_counts.get(key, 0))
    units = first.allocated_variable_units
    if any(flow.allocated_variable_units != units for flow in live[1:]):
        units = None
    attributes = {}
    for key in set().union(*(flow.program_attributes for flow in live)):
        values = [flow.program_attributes.get(key) for flow in live]
        if all(value == values[0] for value in values[1:]):
            attributes[key] = values[0]
        elif any(value is None or value is MAYBE_ATTRIBUTE for value in values):
            attributes[key] = MAYBE_ATTRIBUTE
        else:
            attributes[key] = UNKNOWN
    numeric_kinds = {number: kind for number, kind in first.numeric_kinds.items()
                     if all(other.numeric_kinds.get(number) == kind for other in live[1:])}
    simulation = {}
    for key in set().union(*(flow.port_simulation for flow in live)):
        value = first.port_simulation.get(key)
        simulation[key] = value if all(other.port_simulation.get(key) is value for other in live[1:]) else UNKNOWN
    queues = {}
    for key, queue in first.task_queues.items():
        if not all(key in flow.task_queues and flow.task_queues[key] == queue for flow in live[1:]):
            continue
        # Equal summaries can hide different values written on two paths.
        if isinstance(queue, _TaskQueue) and any(flow.task_queues[key] is not queue for flow in live[1:]):
            queue = replace(queue)
        queues[key] = queue
    files = first.task_file_outputs
    if any(other.task_file_outputs != files for other in live[1:]):
        files = None
    relations = merge_string_relations(
        ((flow.string_relations, flow.constants, flow.defined) for flow in live), MAX_SERVICE_CASES,
    )
    orders = merge_string_orders(
        ((flow.string_orders, flow.string_relations, flow.constants, flow.defined) for flow in live), MAX_SERVICE_CASES,
    )
    # A checked cell's declared capacity is independent of which path observed it.
    widths = {key: max((flow.string_order_widths[key] for flow in live if key in flow.string_order_widths),
                       default=254)
              for key in set().union(*orders)}
    return _Flow(set.intersection(*(flow.defined for flow in live)),
                 set.intersection(*(flow.assigned for flow in live)),
                 set.union(*(flow.maybe for flow in live)),constants,False,any(flow.opaque for flow in live),
                 {key: tuple(definitions) for key, definitions in handlers.items()},
                 set.union(*(flow.requested_tasks for flow in live)),
                 pauses,uncertain,any(flow.path_shape_unknown for flow in live),path_orders,
                 set.intersection(*(flow.uninitialized for flow in live)),
                 set.union(*(flow.changed_path_aggregates for flow in live)), record_storage, retired_paths,
                 variable_entries, next_entry, names, creation_counts, units, attributes, numeric_kinds, simulation,
                 merge_positions([flow.position_cells for flow in live], _merged_value),
                 any(flow.position_order_unknown for flow in live),
                 RobotTableFacts.merge([flow.robot_tables for flow in live]),
                 TeachFacts.merge([flow.teach for flow in live], _merged_value), choices, queues, files, bounds,
                 _merge_string_exclusions(live, constants, choices), relations,
                 _merge_string_ranges(live, constants, choices), orders, widths,
                 {capture: source for capture, source in first.select_sources.items()
                  if all(flow.select_sources.get(capture) == source for flow in live[1:])},
                 {key: joined for key, joined in first.joined_paths.items()
                  if key in path_orders and all(flow.joined_paths.get(key) is joined
                                               and flow.path_orders.get(key) == path_orders[key] for flow in live)},
                 {key: bases for key in first.position_bases
                  if (bases := merge_position_bases(flow.position_bases.get(key) for flow in live)) is not None},
                 real_bounds)


def _path_record_identity(part):
    kind, index = part
    if kind in ('created-node', 'created-header'):
        return -index
    if kind == 'index' and index >= 0:
        return index
    return None


def _path_header_part(part):
    return part[0] == 'created-header' or part == ('index', 0)


def _path_array_cell_type(spec):
    if spec and spec[0] == 'ARRAY':
        _, terminal = _array_dimensions(spec)
        if terminal and terminal[0] == 'PATH':
            return terminal
    return None


def _array_value_schema(declared,source):
    """Retain checked constraints and inherit only known source dimensions."""
    if not source or source[0]!='ARRAY':return declared
    dimensions,terminal=_array_dimensions(source)
    expected,_=_array_dimensions(declared)
    if len(dimensions)!=len(expected) or any(a is not None and b is not None and a!=b for a,b in zip(expected,dimensions)):
        return None
    axes=iter(dimensions)
    def resolve(spec):
        shape=spec[1] if type(spec[1]) is list else [spec[1]]
        sizes=[]
        for wanted in shape:
            actual=next(axes);sizes.append(actual if wanted is None else wanted)
        element=spec[2]
        if element[0]=='ARRAY':element=resolve(element)
        elif element==['STRING',None] and terminal and terminal[0]=='STRING':element=terminal
        return ['ARRAY',sizes if type(spec[1]) is list else sizes[0],element,*spec[3:]]
    return resolve(declared)


def _merged_value(values,spec=None):
    first=values[0]
    constant=first.constant if all(item.constant is not UNKNOWN and type(item.constant) is type(first.constant) and item.constant==first.constant for item in values) else UNKNOWN
    schema=first.spec if all(item.spec==first.spec for item in values) else spec
    facts=None
    if first.facts is not None and all(item.facts is not None and item.spec==first.spec for item in values):
        facts={key:_merged_value([item.facts.get(key,_Value(complete=False)) for item in values]) for key in first.facts}
    path_records = None
    if first.path_records is not None and all(
        item.spec == first.spec and item.path_records is not None
        and len(item.path_records) == len(first.path_records) for item in values
    ):
        path_records = tuple(_merged_value(records) for records in zip(*(item.path_records for item in values)))
    choices = ()
    if constant is UNKNOWN and schema and schema[0] in ('INTEGER', 'REAL', 'BOOLEAN', 'STRING'):
        choices = merge_scalar_choices(scalar_options(item, real=schema[0] == 'REAL') for item in values)
    bounds = None
    if constant is UNKNOWN and any(item.integer_bounds is not None for item in values):
        limits = [integer_value_bounds(item) for item in values]
        if all(limit is not None for limit in limits):
            bounds = (min(lower for lower, _ in limits), max(upper for _, upper in limits))
    real_bounds = None
    if constant is UNKNOWN and schema == ['REAL']:
        limits = [real_value_bounds(item) for item in values]
        if all(limit is not None for limit in limits):
            real_bounds = (min(lower for lower, _ in limits), max(upper for _, upper in limits))
    return _Value(constant, all(item.complete for item in values), schema, facts, path_records,
                  uninitialized=all(item.uninitialized for item in values), scalar_choices=choices, integer_bounds=bounds,
                  position_bases=merge_position_bases(item.position_bases for item in values)
                  if schema == ['REAL'] else None, real_bounds=real_bounds)


class _Analyzer(TeachDiscovery):
    def __init__(self, plan, *, linked_plans=None, track_handlers=False, track_tasks=False,
                 saved_path_count=None, saved_bindings=None):
        self.plan = plan
        # A linked fallback can still supply approximate candidates.
        stable_context = linked_plans is None or track_handlers and track_tasks
        self.saved_path_count = saved_path_count if stable_context else None
        self.saved_bindings = saved_bindings if stable_context else None
        self.named_storage_revision = 0
        self.path_storage = {}
        self.binding_storage = {}
        self.steps = 0
        self.serial = 0
        self.inputs = {}
        self.unresolved = {}
        self.frames = []
        self.pending_references = []
        self.pending_path_values = []
        self.exits = []
        self.contexts = {}
        self.linked_plans = linked_plans
        self.task_roots = (plan['program'],)
        self.suspended_depth = 0
        self.checked_child_segment = False
        self.checked_entry_segment = False
        self.task_blocks = ()
        self.task_branch_depth = 0
        self.task_handoff_generation = 0
        self.task_named_storage = None
        self.entry_initial_queues = {}
        self.capture_values = {}
        self.track_handlers = track_handlers
        self.saw_handler = False
        self.activation_unknown = False
        self.scanning_handler = False
        self.repeat_depth = 0
        self.callback_depth = 0
        self.track_tasks = track_tasks
        self.task_numbers = tuple(linked_plans) if linked_plans is not None else ()
        self.segmentable = {}
        self.task_handoff = None
        self.open_guard = None
        self.required_input_observer = None
        self.private_record_owners = None
        plans = linked_plans if linked_plans is not None else {plan['program']: plan}
        self.imports = {
            name: {local: (owner.upper(), foreign) for local, owner, foreign in item.get('imports', [])}
            for name, item in plans.items()
        }

    @property
    def program(self):
        return self.plan['program']

    def tick(self, steps=1):
        self.steps += steps
        if self.steps>MAX_STEPS:raise _Limit('Analysis step limit reached')

    def lose_activation_order(self):
        if self.track_handlers:
            if self.saw_handler:
                raise _ActivationUnknown()
            self.activation_unknown = True

    def lose_task_order(self, flow):
        if self.track_tasks and flow.paused_tasks:
            raise _TaskOrderUnknown()
        flow.task_order_unknown = True
        flow.task_file_outputs = None
        flow.string_relations.clear()
        flow.string_orders.clear()
        flow.string_order_widths.clear()
        flow.select_sources.clear()

    def opaque(self, flow, *, activation=True, task_order=True):
        if activation:
            self.lose_activation_order()
        if task_order:
            self.lose_task_order(flow)
        flow.opaque=True;flow.defined.clear();flow.assigned.clear();flow.constants.clear()
        flow.scalar_choices.clear()
        flow.integer_bounds.clear()
        flow.real_bounds.clear()
        flow.string_exclusions.clear()
        flow.string_relations.clear()
        flow.string_orders.clear()
        flow.string_order_widths.clear()
        flow.string_ranges.clear()
        flow.task_queues.clear()
        flow.task_file_outputs = None
        flow.uninitialized.clear()
        flow.changed_path_aggregates.clear()
        flow.record_storage.clear()
        flow.position_bases.clear()
        flow.path_orders = dict.fromkeys(flow.path_orders)
        flow.joined_paths.clear()
        flow.retired_paths.clear()
        flow.variable_entries.clear()
        flow.next_variable_entry = None
        flow.named_bindings.clear()
        flow.creation_counts.clear()
        flow.allocated_variable_units = None
        flow.program_attributes.clear()
        flow.numeric_kinds.clear()
        flow.port_simulation.clear()
        flow.position_cells.clear()
        flow.position_order_unknown = True
        flow.robot_tables.invalidate_all()
        flow.teach = TeachFacts()

    def context(self, service, address):
        self.contexts.setdefault((service,str(address)),dict(service=service,address=address))

    def where(self, node):
        line=node.get('line',1);file=self.plan.get('filename','<input>');physical=line
        for span in self.plan.get('origins',[]):
            if span['expanded_start']<=line<=span['expanded_end']:
                file=span['file'];physical=span['source_start']+line-span['expanded_start'];break
        location=dict(file=file,line=physical,column=node.get('column',1),
                      routine=self.frames[-1]['name'] if self.frames else None,
                      python_lines=sorted({row['python_line'] for row in self.plan.get('source_map',[]) if row['karel_line']==line}))
        if self.linked_plans is not None:
            location['program']=self.program
        return location

    def unresolved_at(self, code, message, node):
        location=self.where(node);key=(code,message,location.get('program'),location['file'],location['line'],location['column'],location['routine'])
        self.unresolved.setdefault(key,dict(code=code,message=message,location=location))

    def global_slot(self, name, node, *, program=None, named_transfer=False):
        owner, root = program or self.program, name
        plan = self.plan if owner == self.program else (self.linked_plans or {}).get(owner, {})
        if plan.get('status') != 'available' or name not in plan['types']:
            return None
        if self.checked_child_segment and owner != self.task_roots[-1]:
            shared = self.shared_named_storage()
            key = ('variable', owner, root, ())
            # Named transfers check the shared region after descending the root.
            if key not in shared.cells and not (named_transfer and
                                                (key in shared.containers or key in shared.whole_paths
                                                 or key in shared.queues)):
                raise _TaskOrderUnknown()
        spec = plan['types'][name]
        visited = set()
        while root in self.imports.get(owner, {}):
            self.tick()
            key = owner, root
            if key in visited:
                self.unresolved_at('linked-variable', f'Cyclic imported variable linkage: {owner}.{root}', node)
                return None
            visited.add(key)
            owner, root = self.imports[owner][root]
            if self.linked_plans is None:
                self.unresolved_at('linked-variable', f'Imported variable owner has not been checked: {owner}.{root}', node)
                break
            target = self.linked_plans.get(owner, {})
            if target.get('status') != 'available' or target.get('types', {}).get(root) != spec:
                self.unresolved_at('linked-variable', f'Missing or incompatible imported variable: {owner}.{root}', node)
                return None
        return _Location('variable', owner, root, spec=spec, root_spec=spec)

    def slot(self, name, node, flow, *, capture_node=False):
        if not self.frames or name not in self.frames[-1]['slots']:
            return self.global_slot(name, node)
        loc = self.frames[-1]['slots'][name]
        # Forwarding a named reference passes the slot without reading it.
        return loc if capture_node else self.resolve_path_slot(loc, node, flow)

    def resolve_path_slot(self, loc, node, flow):
        slot = loc.path_slot
        if slot is None:
            return loc
        if not (flow.opaque or flow.path_shape_unknown or self.lost_path_reference(loc, flow)):
            order = flow.path_orders.get(slot.path.key)
            if order is None:
                return loc
            origin = order.slot_origin(slot)
            if origin is not None:
                kind = 'created-header' if slot.position == 0 else 'created-node'
                part = (kind, -origin) if origin < 0 else ('index', origin)
                return replace(loc, parts=(*slot.path.parts, part))
            if order.retains_slot(slot):
                self.unresolved_at('path-topology',
                                   f'Captured PATH slot is out of bounds: {slot.path.path}[{slot.position}]', node)
                return None
        self.unresolved_at('path-topology', 'Captured PATH reference has an unresolved origin: '+loc.path, node)
        return None

    def constant(self, name):
        if self.frames and name in self.frames[-1]['constants']:return self.frames[-1]['constants'][name]
        return self.plan['constants'].get(name,UNKNOWN)

    def record_fields(self, loc):
        spec = loc.spec
        if not spec:
            return None
        if spec[0] == 'STRUCTURE':
            return dict(spec[2])
        fields = self.plan.get('record_fields', {}).get(spec[0])
        if fields is None:
            fields = rt.DATA_RECORD_FIELDS.get(spec[0])
            if fields is not None:
                return {name: list_spec(schema) for name, schema in fields}
        return fields

    def path_node_schema(self, loc):
        node = loc.spec[1] or self.plan.get('default_path_node')
        if node is None and (loc.saved_binding or loc.kind == 'created-variable'):
            return list_spec(rt.PREDEFINED_STRUCTURES['STD_PTH_NODE'])
        return node

    def child(self, loc, kind, value, node):
        spec=loc.spec
        if spec and spec[0] == 'PATH':
            if value == 0 or kind == 'created-header':
                selected = spec[2]
            else:
                node_type = self.path_node_schema(loc)
                selected = node_type if kind == 'created-node' or 1 <= value <= 32767 else None
        elif kind=='field':
            selected=(self.record_fields(loc) or {}).get(value)
        else:
            selected=None
            if spec and spec[0]=='ARRAY':
                shape=spec[1] if type(spec[1]) is list else [spec[1]]
                if type(shape[0]) is int and 1<=value<=shape[0]:
                    remaining = shape[1:]
                    if remaining:
                        selected = ['ARRAY', remaining[0] if len(remaining) == 1 else remaining, spec[2]]
                    else:
                        selected = spec[2]
            elif spec and spec[0]=='JOINTPOS' and type(spec[1]) is int and 1<=value<=spec[1]:selected=['REAL']
        if selected is None:
            self.unresolved_at('selection','Unsupported or unbounded selected schema for '+loc.path,node)
            return None
        return replace(loc, parts=(*loc.parts, (kind, value)), spec=selected, path_slot=None)

    def path_io_locations(self, expr, flow, conditional, *, reading=False):
        """Resolve a bounded transfer's ordered records before publishing any writes."""
        while expr['kind'] == 'group':
            expr = expr['args'][0]
        if expr['kind'] != 'path_io_range':
            location = self.locate(expr, flow, conditional, path_io=True, reading=reading)
            records = self.path_transfer_records(location, expr, flow, conditional)
            if records is not None:
                if reading and not records:
                    self.unresolved_at('path-topology', 'PATH READ requires an existing header or node', expr)
                    return [None]
                return records
            self.retain_selected_path_storage(location, flow, conditional)
            return [location]
        receiver, first_arg, last_arg = expr['args']
        path = self.locate(receiver, flow, conditional)
        if flow.stopped and not flow.opaque:
            return []
        spec = path.spec if path is not None else None
        path_operand = spec is not None and spec[0] == 'PATH'
        generation = self.path_descriptor_generation(path, flow) if path_operand else None
        stable_shape = not (flow.opaque or flow.path_shape_unknown)
        with self.capture_operands():
            # WRITE holds the raw descriptor. READ holds a reference and
            # resolves its current descriptor after both bounds have run.
            if not reading and generation is not None:
                self.pending_path_values.append((path.key, generation))
            bounds = self.path_io_bounds(first_arg, last_arg, flow, conditional, argument_path_edits=path_operand)
        if bounds is None:
            return []
        first, last = bounds
        if not self.valid_path_range(spec, first, last, expr):
            return [None]

        current = self.path_descriptor_generation(path, flow)
        replaced = generation != current
        archived = self.retired_path_order(path, generation, flow, conditional) if replaced and not reading else None
        lost_shape = stable_shape and (flow.opaque or flow.path_shape_unknown)
        if current is None or lost_shape or (replaced and not reading and archived is None):
            self.unresolved_at('path-topology', 'PATH range descriptor is unresolved after bound evaluation: '+path.path, expr)
            return [None]
        count = len(archived.nodes) if archived is not None else self.known_path_count(path, flow, conditional)
        indexes = self.path_range_indexes(spec, 32767 if count is None else count, first, last, expr)
        if indexes is None:
            return [None]

        locations = []
        for index in indexes:
            location = (self.index_child(path, index, expr, flow) if archived is None
                        else self.retired_path_child(path, index, expr, flow, archived))
            if location is None:
                return [None]
            if replaced and self.variable_path_storage(location, flow, conditional, archived=archived) is not True:
                self.unresolved_at('path-topology', 'Selected PATH range storage is unresolved: '+location.path, expr)
                return [None]
            locations.append(location)
        for location in locations:
            self.retain_selected_path_storage(location, flow, conditional)
        return locations

    def path_io_bounds(self, first, last, flow, conditional, *, argument_path_edits=False):
        values = []
        for bound in (first, last):
            value = self.expr(bound, flow, conditional, argument_path_edits=argument_path_edits)
            if flow.stopped and not flow.opaque:
                return None
            values.append(value.constant)
        return tuple(values)

    def valid_path_range(self, spec, first, last, node):
        if (spec and spec[0] == 'PATH' and type(first) is int and type(last) is int
                and 0 <= first <= 32767 and 0 <= last <= 32767):
            return True
        self.unresolved_at('selection', 'PATH range requires known bounds and a declared PATH receiver', node)
        return False

    def path_range_indexes(self, spec, count, first, last, node):
        if count is None:
            self.unresolved_at('path-topology', 'PATH result has no proven node count', node)
            return None
        try:
            indexes = path_io_indexes(count, spec[2] is not None, (first, last))
            node_spec = tuple_spec(spec[1]) if spec[1] else rt.PREDEFINED_STRUCTURES['STD_PTH_NODE']
            header = tuple_spec(spec[2]) if spec[2] is not None else None
            fields = path_io_field_count(node_spec, header, indexes)
        except rt.KarelRuntimeError as error:
            self.unresolved_at('path-topology', str(error), node)
            return None
        if fields > MAX_PATH_IO_FIELDS:
            self.unresolved_at('selection', 'PATH range exceeds the bounded FILE transfer limit', node)
            return None
        return indexes

    def stable_path_context(self, loc, flow, conditional):
        return (self.saved_path_count is not None and loc is not None and loc.kind == 'variable'
                and not (flow.opaque or flow.path_shape_unknown or conditional))

    def definite_path_effect(self, flow, conditional):
        return not (flow.opaque or flow.path_shape_unknown or conditional or self.repeat_depth)

    def can_publish_path(self, loc, flow, conditional, *, argument_edit=False):
        if loc is None or not self.definite_path_effect(flow, conditional):
            return False
        if self.private_record_owners is not None:
            return loc.kind == 'local' and loc.owner in self.private_record_owners
        if self.checked_child_segment and loc.kind == 'variable' and loc.owner == self.task_roots[-1]:
            return True
        if not self.frames:
            return loc.kind in ('variable', 'created-variable')
        current = self.frames[-1]
        if ((loc.kind == 'local' and loc.owner == current['owner'])
                or current['borrowed_path_edits'] or argument_edit and current['argument_path_edits']):
            return True
        # A checked selector can hand one of its local PATH cells to a helper.
        return (argument_edit and loc.kind == 'local'
                and any(ref is not None and path_task_storage(ref.spec) and self.path_contains_reference(ref, loc)
                        for ref in current['references'])
                and self.task_predicate_call(self.task_blocks, file_only=True) is not None)

    @contextmanager
    def capture_operands(self):
        """Keep references and raw PATH descriptors alive during evaluation."""
        first = len(self.pending_references)
        first_path = len(self.pending_path_values)
        try:
            yield self.pending_references
        finally:
            del self.pending_references[first:]
            del self.pending_path_values[first_path:]

    @contextmanager
    def capture_task_path_operands(self, blocks):
        """Restore PATH captures held by suspended statements before an edit."""
        with self.capture_operands() as pending:
            for frame in blocks:
                if isinstance(frame, _TaskRead):
                    self.tick(len(frame.fields) + len(frame.leaves))
                    pending.extend(field.location for field, _ in frame.fields if isinstance(field, _TaskReadField))
                    pending.extend(field.location for field in frame.leaves if isinstance(field, _TaskReadField))
                elif isinstance(frame, _TaskPathService):
                    if frame.source_generation is not None:
                        self.pending_path_values.append((frame.values[0].key, frame.source_generation))
                    pending.extend(operand for operand, (passing, _) in zip(frame.values, frame.signature)
                                   if passing in ('r', 'o'))
                elif isinstance(frame, _TaskCollectionWrite) and frame.generation is not None:
                    self.pending_path_values.append((frame.location.key, frame.generation))
                elif isinstance(frame, _TaskSelection) and frame.path_generation is not None:
                    self.pending_path_values.append((frame.location.key, frame.path_generation))
            yield

    def active_path_borrows(self, path):
        depth = len(path.parts)
        for ref in self.pending_references:
            if ref is None or (len(ref.parts) > depth and self.path_contains_reference(path, ref)):
                yield ref
        for frame in self.task_blocks:
            self.tick()
            if isinstance(frame, TaskUsingFrame):
                captures = frame.bindings
            elif isinstance(frame, _TaskArguments):
                captures = frame.actuals
            elif isinstance(frame, _TaskSelection) and frame.location.retains_path_record:
                captures = (frame.location,)
            else:
                continue
            for ref in captures:
                self.tick()
                if isinstance(ref, _Location) and len(ref.parts) > depth and self.path_contains_reference(path, ref):
                    yield ref
        if self.frames and path.kind == 'local' and path.owner == self.frames[-1]['owner']:
            return
        for frame in self.frames:
            for ref in frame['references']:
                if ref is None or (len(ref.parts) > depth and self.path_contains_reference(path, ref)):
                    yield ref

    def node_edit_preserves_borrows(self, path, order, prefix, suffix, removed):
        borrows = tuple(self.active_path_borrows(path))
        if not borrows:
            return True
        depth = len(path.parts)
        stationary = set(prefix)
        shifted = set(suffix)
        for ref in borrows:
            if ref is None:
                return False
            slot = ref.path_slot
            if slot is not None:
                if not order.retains_slot(slot):
                    return False
                continue
            part = ref.parts[depth]
            origin = _path_record_identity(part)
            if _path_header_part(part) or origin in stationary or origin in order.detached:
                continue
            # Descendants and USING bindings retain the record through edits.
            if ((ref.retains_path_record or len(ref.parts) > depth + 1)
                    and origin is not None and (origin in shifted or origin == removed)):
                continue
            return False
        return True

    def replaced_path_borrows(self, path, flow, conditional, *, keep_header=False, complete_header=False,
                              argument_edit=False):
        """Validate borrowed records and retain the last contents of replaced slots."""
        if not self.can_publish_path(path, flow, conditional, argument_edit=argument_edit):
            return None
        order = flow.path_orders.get(path.key)
        detached = order.detached if order is not None else frozenset()
        retired_slots = order.retired_slots if order is not None else {}
        depth = len(path.parts)
        replaced = set()
        retiring = {}
        available_nodes = None
        for ref in self.active_path_borrows(path):
            if ref is None or (order is None and path.key in flow.path_orders):
                return None
            part = ref.parts[depth]
            slot = ref.path_slot
            if slot is not None:
                if slot.key in retired_slots or slot.position == 0 and keep_header:
                    continue
                if order is not None:
                    if not order.retains_slot(slot):
                        return None
                    origin = order.slot_origin(slot)
                    retiring[slot.key] = origin
                    if origin is not None:
                        replaced.add(origin)
                    continue
                origin = slot.position
                retiring[slot.key] = origin
            else:
                origin = _path_record_identity(part)
                if origin in detached:
                    continue
            if _path_header_part(part):
                header = order.header_origin if order is not None else 0
                if path.spec[2] is None or origin != header:
                    return None
                if keep_header:
                    # Replacing incomplete aggregate data can drop a nested
                    # container. A whole header still borrows its descriptor slot.
                    if len(ref.parts) > depth + 1 and not complete_header:
                        return None
                    continue
            else:
                if available_nodes is None:
                    if order is not None:
                        self.tick(len(order.nodes))
                        available_nodes = set(order.nodes)
                    else:
                        count = self.known_path_count(path, flow, conditional)
                        if count is None:
                            return None
                        available_nodes = range(1, count + 1)
                if origin not in available_nodes:
                    return None
            replaced.add(origin)
        if replaced:
            self.tick(len(detached) + len(replaced))
            detached = detached | replaced
        if retiring:
            self.tick(len(retired_slots) + len(retiring))
            retired_slots = retired_slots | retiring
        return detached, retired_slots

    def lost_path_reference(self, loc, flow):
        if not flow.path_orders or not loc.parts:
            return False
        dimensions, terminal = _array_dimensions(loc.root_spec)
        if not terminal or terminal[0] != 'PATH' or len(loc.parts) <= len(dimensions):
            return False
        path_key = (*loc.key[:3], loc.parts[:len(dimensions)])
        return None in flow.path_orders or (
            path_key in flow.path_orders
            and (flow.path_orders[path_key] is None or flow.opaque or flow.path_shape_unknown)
        )

    def path_descriptor_generation(self, loc, flow):
        order = flow.path_orders.get(loc.key)
        if order is not None:
            return order.header_generation
        return None if loc.key in flow.path_orders else 0

    def retain_path_descriptor(self, path, flow, conditional, history):
        generation = self.path_descriptor_generation(path, flow)
        key = path.key, generation
        if generation is None or key not in self.pending_path_values:
            return history
        order = flow.path_orders.get(path.key)
        if order is None:
            count = self.known_path_count(path, flow, conditional)
            if count is None:
                return history
            self.tick(count)
            order = _PathOrder(tuple(range(1, count + 1)))
        flow.retired_paths[key] = order
        detached, slots = history
        self.tick(len(detached) + len(order.nodes))
        detached = detached.union(order.nodes)
        if path.spec[2] is not None:
            detached |= {order.header_origin}
        return detached, slots

    def retired_path_order(self, loc, generation, flow, conditional):
        if (generation is not None and flow.path_orders.get(loc.key) is not None
                and self.definite_path_effect(flow, conditional)):
            return flow.retired_paths.get((loc.key, generation))
        return None

    def retired_path_child(self, loc, index, node, flow, order):
        """Select from the old descriptor, including writes through a retired slot."""
        if not 0 <= index <= len(order.nodes):
            self.unresolved_at('path-topology', f'PATH node {index} is outside the captured shape of {loc.path}', node)
            return None
        current = flow.path_orders[loc.key]
        key = order.slot_generation(index), index
        origin = current.retired_slots.get(key, order.header_origin if index == 0 else order.nodes[index - 1])
        if origin is None:
            self.unresolved_at('path-topology', f'Captured PATH slot is out of bounds: {loc.path}[{index}]', node)
            return None
        kind = 'created-header' if index == 0 else 'created-node'
        return self.child(loc, kind, -origin, node) if origin < 0 else self.child(loc, 'index', origin, node)

    def check_record_capture_path(self, path):
        if self.private_record_owners is not None:
            shared = self.shared_named_storage()
            if (path.kind not in ('local', 'variable')
                    or path.key in shared.paths or shared.whole_path_member(path.key)):
                raise _TaskOrderUnknown()

    def known_path_count(self, loc, flow, conditional):
        if loc is not None and self.private_record_owners is not None:
            self.check_record_capture_path(loc)
        if loc is None or flow.opaque or flow.path_shape_unknown or conditional or None in flow.path_orders:
            return None
        if loc.key in flow.path_orders:
            order = flow.path_orders[loc.key]
            return len(order.nodes) if order is not None else None
        if loc.kind == 'created-variable':
            return 0
        if self.fresh_local_path_bank(loc):
            return 0
        if not self.stable_path_context(loc, flow, conditional):
            return None
        count = self.saved_path_count(loc.owner, loc.root, loc.root_spec, loc.parts)
        if count is DEFAULT_EMPTY_PATH:
            return 0
        if count is not None:
            self.path_storage[loc.owner, loc.root] = loc.root_spec
        return count

    def path_length_value(self, loc, flow, conditional):
        count = self.known_path_count(loc, flow, conditional)
        if count is not None:
            return _Value(count, spec=['INTEGER'])
        if conditional or flow.opaque or flow.path_shape_unknown or flow.task_order_unknown or None in flow.path_orders:
            return None
        joined = flow.joined_paths.get(loc.key)
        if joined is not None and joined.lengths:
            lengths = joined.lengths
            choices = lengths if len(lengths) <= MAX_SCALAR_CHOICES else ()
            return _Value(spec=['INTEGER'], scalar_choices=choices, integer_bounds=(lengths[0], lengths[-1]))
        return None

    def fresh_local_path_bank(self, loc):
        return loc.kind == 'local' and any(
            frame['owner'] == loc.owner and loc.root in frame['fresh_path_banks'] for frame in self.frames
        )

    def index_child(self, loc, index, node, flow):
        if loc.spec[0] == 'PATH' and index >= 0:
            key = loc.key
            if None in flow.path_orders or key in flow.path_orders:
                order = flow.path_orders.get(key)
                if order is None or flow.opaque or flow.path_shape_unknown:
                    self.unresolved_at('path-topology', f'Saved origin of {loc.path}[{index}] is unresolved', node)
                    return None
                if index > len(order.nodes):
                    self.unresolved_at('path-topology', f'PATH node {index} is outside the modeled shape of {loc.path}', node)
                    return None
                if index == 0:
                    if order.header is not None:
                        return self.child(loc, 'created-header', order.header, node)
                else:
                    origin = order.nodes[index-1]
                    if origin < 0:
                        return self.child(loc, 'created-node', -origin, node)
                    index = origin
        return self.child(loc, 'index', index, node)

    def field_child(self, loc, field, node, flow):
        if loc.spec[0] == 'PATH':
            loc = self.index_child(loc, 0, node, flow)
        return self.child(loc, 'field', field, node) if loc is not None else None

    def retain_selected_path_storage(self, loc, flow, conditional):
        if not self.stable_path_context(loc, flow, conditional):
            return
        dimensions, root = _array_dimensions(loc.root_spec)
        if not root or root[0] != 'PATH' or len(loc.parts) <= len(dimensions):
            return
        prefix = loc.parts[:len(dimensions)]
        kind, index = loc.parts[len(dimensions)]
        if kind != 'index':
            return
        count = self.saved_path_count(loc.owner, loc.root, loc.root_spec, prefix)
        if type(count) is int and 0 <= index <= count:
            self.path_storage[loc.owner, loc.root] = loc.root_spec

    def path_transfer_records(self, loc, node, flow, conditional):
        """Expand a transfer using the proven current header and node layout."""
        if loc is None or flow.opaque or flow.path_shape_unknown or conditional:
            return None
        _, terminal = _array_dimensions(loc.spec)
        if not terminal or terminal[0] != 'PATH':
            return None
        records = []
        remaining = MAX_PATH_IO_FIELDS

        def expand(current):
            nonlocal remaining
            self.tick()
            spec = current.spec
            if spec[0] == 'ARRAY':
                size = spec[1][0] if type(spec[1]) is list else spec[1]
                return type(size) is int and all(
                    expand(self.child(current, 'index', index, node))
                    for index in range(1, size + 1)
                )
            count = self.known_path_count(current, flow, conditional)
            if count is None:
                return False
            for index in range(0 if spec[2] is not None else 1, count + 1):
                if remaining <= 0:
                    return False
                record = self.index_child(current, index, node, flow)
                leaves = self.leaves(record) if record is not None else None
                if leaves is None:
                    return False
                remaining -= len(leaves)
                if remaining < 0:
                    return False
                records.append(record)
            return True

        if not expand(loc):
            return None
        return records

    def borrow_path_record(self, path, index, record, flow, *, archived=None):
        order = archived if archived is not None else flow.path_orders.get(path.key)
        generation = order.slot_generation(index) if order is not None else 0
        slot = _PathRecordSlot(path, index, generation)
        if archived is not None:
            current = flow.path_orders[path.key]
            origin = _path_record_identity(record.parts[len(path.parts)])
            self.tick(len(current.retired_slots))
            slots = current.retired_slots | {slot.key: origin}
            flow.path_orders[path.key] = replace(current, retired_slots=slots)
        return replace(record, path_slot=slot)

    def named_container_present(self, loc, flow):
        if flow.opaque or flow.task_order_unknown:
            return None
        for end in range(len(loc.parts), -1, -1):
            key = (*loc.key[:3], loc.parts[:end])
            if key in flow.record_storage:
                return flow.record_storage[key]
        if loc.kind == 'created-variable':
            return True
        return self.saved_bindings.container_present(loc.owner, loc.root, loc.parts)

    def check_named_container(self, loc, node, flow):
        present = self.named_container_present(loc, flow)
        if present is True:
            return True
        self.unresolved_at('variable-storage', 'Named variable container is missing or unresolved: '+loc.path, node)
        if present is False:
            flow.stopped = True
        else:
            self.opaque(flow)
        return False

    def checked_task_selection(self, loc):
        # An unresolved cell can hide effects or prevent reaching the pause.
        if loc is None and self.checked_child_segment:
            raise _TaskOrderUnknown()
        return loc

    def allows_path_header_subscript(self, node, spec):
        if node.get('static_zero_subscript'):
            return True
        if spec[0] != 'PATH' or spec[2] is None:
            return False
        if node.get('shared_path_field'):
            return True
        return (self.plan.get('shared_path_record_index')
                and spec[2] == (spec[1] or self.plan.get('default_path_node')))

    def locate(self, expr, flow, conditional, *, path_io=False, capture_node=False,
               selector_path_edits=False, reading=False):
        if not isinstance(expr,dict):return None
        kind=expr.get('kind');args=expr.get('args',[])
        if 'token' in expr:return self.slot(expr['token'],expr,flow,capture_node=capture_node)
        if kind=='name':return self.slot(expr['value'],expr,flow,capture_node=capture_node)
        if kind == 'using_ref':
            return self.task_using_location(expr, flow, capture_node=capture_node)
        if kind=='group':
            return self.locate(args[0], flow, conditional, path_io=path_io, capture_node=capture_node,
                               selector_path_edits=selector_path_edits, reading=reading)
        if kind=='field':
            base=self.locate(args[0],flow,conditional)
            if base is not None and base.named_data and not self.check_named_container(base, expr, flow):
                return None
            selected = self.field_child(base, expr['value'], expr, flow) if base else None
            return self.checked_task_selection(selected)
        if kind=='index':
            base=args[0]
            if base.get('kind')=='name' and base['value'] in self.plan.get('port_types',{}):
                port = base['value']
                index = self.expr(args[1],flow,conditional).constant
                minimum = 0 if port in ZERO_BASED_PORTS else 1
                if type(index) is int and minimum <= index:
                    self.context('ports', port+'['+str(index)+']')
                    return _Location('port','',port,(('index',index),),[self.plan['port_types'][port]])
                self.unresolved_at('dynamic-address','Port index requires an explicit runtime mapping',expr);return None
            loc=self.locate(base,flow,conditional)
            saved_parents = []
            saved_revision = self.named_storage_revision
            # A plain scalar array's subscript does not hold an untracked PATH receiver.
            safe_selector = False
            if selector_path_edits and loc is not None and not loc.parts and loc.spec[0] == 'ARRAY':
                _, element = _array_dimensions(loc.spec)
                safe_selector = element[0] in SCALARS
            for position, argument in enumerate(args[1:], 1):
                if loc is not None and loc.named_data:
                    saved_parents.append(loc)
                path_base = loc is not None and loc.spec[0] == 'PATH'
                generation = self.path_descriptor_generation(loc, flow) if path_base else None
                stable_shape = path_base and not (flow.opaque or flow.path_shape_unknown)
                # Flattened indexes look up the PATH after all subscripts.
                # Aggregate transfers with a header lower to a separate PATH
                # operand: WRITE loads it, while READ passes a reference.
                separate_transfer = path_base and path_io and loc.spec[2] is not None
                captures_path = path_base and (not reading if separate_transfer else position == 1)
                with self.capture_operands():
                    if captures_path and generation is not None:
                        self.pending_path_values.append((loc.key, generation))
                    index=self.expr(argument,flow,conditional,argument_path_edits=safe_selector or path_base).constant
                archived = None
                current_generation = self.path_descriptor_generation(loc, flow) if path_base else None
                replaced = generation != current_generation
                if stable_shape and (flow.opaque or flow.path_shape_unknown):
                    self.unresolved_at('path-topology', 'PATH descriptor became unresolved during index evaluation: '+loc.path, expr)
                    loc = None
                elif replaced:
                    if captures_path:
                        archived = self.retired_path_order(loc, generation, flow, conditional)
                    if current_generation is None or (captures_path and archived is None):
                        self.unresolved_at('path-topology', 'PATH descriptor changed or became unresolved during index evaluation: '+loc.path, expr)
                        loc = None
                if type(index) is not int:
                    self.unresolved_at('dynamic-address','Index is not statically known for '+(loc.path if loc else '<computed>'),expr);loc=None
                elif loc:
                    header_allowed = position == len(args) - 1 and (
                        self.allows_path_header_subscript(expr, loc.spec) or path_io and self.plan.get('path_index_io')
                    )
                    if loc.spec[0] == 'PATH' and index == 0 and not header_allowed:
                        self.unresolved_at('selection', 'PATH header selection requires static zero or a shared record or field type', expr)
                        loc = None
                    else:
                        if archived is None:
                            selected = self.index_child(loc, index, expr, flow)
                        else:
                            selected = self.retired_path_child(loc, index, expr, flow, archived)
                        if replaced and selected is not None and self.variable_path_storage(
                                selected, flow, conditional, archived=archived) is not True:
                            self.unresolved_at('path-topology', 'Selected PATH record storage is unresolved: '+selected.path, expr)
                            selected = None
                        if (selected is not None and capture_node and position == len(args) - 1
                                and loc.spec[0] == 'PATH' and index >= 0):
                            selected = self.borrow_path_record(loc, index, selected, flow, archived=archived)
                        loc = selected
            if saved_parents and saved_revision != self.named_storage_revision:
                self.unresolved_at('variable-storage', 'Saved aggregate storage may change during index evaluation', expr)
                self.opaque(flow)
                return None
            if any(not self.check_named_container(parent, expr, flow) for parent in saved_parents):
                return None
            return self.checked_task_selection(loc)
        if kind in ('call','binary','unary','literal','real_literal','predefined'):
            self.expr(expr,flow,conditional)
        return None

    def leaves(self, loc):
        leaves=[]
        def visit(current):
            self.tick()
            spec=current.spec
            if not spec:return False
            if spec[0] in SCALARS:
                leaves.append(current)
                if len(leaves)>MAX_FACTS:raise _Limit('Analysis storage limit reached')
                return True
            if spec[0]=='ARRAY':
                shape=spec[1] if type(spec[1]) is list else [spec[1]]
                if type(shape[0]) is not int or not 1<=shape[0]<=MAX_FACTS:return False
                return all(visit(self.child(current,'index',index,{})) for index in range(1,shape[0]+1))
            if spec[0]=='JOINTPOS':
                return all(visit(self.child(current,'index',index,{})) for index in range(1,spec[1]+1))
            fields = self.record_fields(current)
            if fields is None:return False
            return all(visit(self.child(current,'field',name,{})) for name in fields)
        return leaves if visit(loc) else None

    def leaf_uninitialized(self, loc, flow):
        key = loc.key
        if (key in flow.defined or flow.opaque or flow.task_order_unknown or self.callback_depth
                or loc.spec == ['BYTE']):
            return False
        if key in flow.uninitialized:
            return True
        return key not in flow.maybe and (loc.kind in ('local', 'created-variable') or any(
            kind in ('created-node', 'created-header') for kind, _ in loc.parts
        ))

    def read(self, loc, node, flow, conditional, *, partial=False, path_io=False, raw_scalar=False):
        private = self.private_record_owners is not None
        if private:
            if (loc.kind not in ('variable', 'local') or loc.named_data or not task_data_storage(loc.spec)):
                raise _TaskOrderUnknown()
            if path_task_storage(loc.root_spec):
                self.task_private_path_using_binding(loc, node, flow)
        if self.lost_path_reference(loc, flow):
            self.unresolved_at('path-topology', 'Captured PATH reference has an unresolved origin: '+loc.path, node)
            return _Value(complete=False, spec=loc.spec)
        if partial and loc.spec and loc.spec[0] == 'PATH':
            count = self.known_path_count(loc, flow, conditional)
            if count is not None:
                if self.path_snapshot_fits(tuple_spec(loc.spec), count):
                    records = self.capture_path_copy(loc, range(1, count + 1), node, flow, conditional)
                    if records is not None:
                        return _Value(complete=all(record.complete for record in records),
                                      spec=loc.spec, path_records=tuple(records))
                else:
                    self.unresolved_at('limit', 'PATH value exceeds the scalar snapshot limit', node)
        if partial and _path_array_cell_type(loc.spec):
            return self.capture_path_array(loc, node, flow, conditional)
        if path_io:
            records = self.path_transfer_records(loc, node, flow, conditional)
            if records is not None:
                for record in records:
                    self.read(record, node, flow, conditional)
                return _Value(spec=loc.spec)
            self.retain_selected_path_storage(loc, flow, conditional)
        leaves=self.leaves(loc)
        if leaves is None:
            self.unresolved_at('schema','Resource or unsupported value read: '+loc.path,node)
            return _Value(complete=False,spec=loc.spec)
        keys={leaf.key for leaf in leaves}
        if private and any(self.shared_named_storage().shares_cell(key) for key in keys):
            raise _TaskOrderUnknown()
        missing=keys-flow.defined
        scalar = loc.spec and loc.spec[0] in SCALARS
        partial_copy = raw_scalar or partial and loc.spec and not scalar
        if missing:
            initial=missing-flow.assigned
            if any(kind in ('created-node', 'created-header') for kind, _ in loc.parts):
                if not partial_copy:
                    self.unresolved_at('derived-value', 'Source-created PATH data may be uninitialized: '+loc.path, node)
            elif not initial:
                if not partial_copy:self.unresolved_at('derived-value','Read follows a write whose complete value is not proven: '+loc.path,node)
            elif loc.kind == 'created-variable':
                if not partial_copy:
                    self.unresolved_at('derived-value', 'Source-created variable is read before initialization: '+loc.path, node)
            elif loc.kind=='local':
                if not partial_copy:self.unresolved_at('local-value','Fresh routine-local value is read before initialization: '+loc.path,node)
            else:
                uncertain=conditional or self.checked_child_segment or flow.opaque or bool(missing & flow.maybe)
                key=loc.key;certainty='conditional' if uncertain else 'required'
                if key not in self.inputs:
                    if len(self.inputs)>=MAX_INPUTS:raise _Limit('Analysis input limit reached')
                    spec=None if loc.spec==['NUMERIC'] else loc.spec
                    initial_certainty = certainty if self.required_input_observer is None else 'conditional'
                    self.inputs[key]=dict(kind=loc.kind,program=loc.owner or None,path=loc.path,type=spec,
                                          certainty=initial_certainty,locations=[],reason='Read before a definite source write')
                    if loc.kind=='variable':
                        self.inputs[key].update(program=loc.owner, root_path=str(loc.root),
                                                root_type=loc.root_spec, selectors=list(loc.parts))
                    elif loc.kind=='port':
                        self.inputs[key].update(port=loc.root,index=dict(loc.parts).get('index'))
                    elif loc.kind.endswith('_register') or loc.kind in TEACH_POSITION_SECTIONS or loc.kind in TEACH_SCALAR_SECTIONS:
                        self.inputs[key]['index']=loc.root
                        if loc.kind == 'position_register' or loc.kind in TEACH_POSITION_SECTIONS:
                            self.inputs[key]['group'] = dict(loc.parts).get('group')
                        if loc.spec==['NUMERIC']:self.inputs[key]['type_options']=[['INTEGER'],['REAL']]
                row=self.inputs[key]
                if certainty=='required':
                    if self.required_input_observer is None:
                        row['certainty']='required'
                    else:
                        self.required_input_observer.add(key)
                location=self.where(node)
                if location not in row['locations']:row['locations'].append(location)
        # Saved binding values remain editable inputs. Only their initial
        # availability participates in proving the receiver of a copy.
        initialized = flow.defined
        if loc.saved_binding and missing and not (flow.opaque or flow.task_order_unknown or self.callback_depth):
            supplied = {leaf.key for leaf in leaves if leaf.key in missing and leaf.key not in flow.maybe
                        and self.saved_bindings.leaf_initialized(leaf.owner, leaf.root, leaf.parts)}
            initialized = initialized | supplied
        # A scalar read has a value if execution continues. Aggregate copies can
        # preserve missing leaves, so they do not establish complete receivers.
        complete = keys <= initialized or bool(scalar and not raw_scalar)
        facts=None
        if loc.spec and loc.spec[0] not in SCALARS:
            facts = {
                leaf.parts[len(loc.parts):]: self.storage_read_fact(
                    leaf, flow, leaf.key in initialized,
                    uninitialized=self.leaf_uninitialized(leaf, flow),
                    include_basis=len(leaf.parts) - len(loc.parts) >= 2)
                for leaf in leaves
            }
        uninitialized = bool(scalar and raw_scalar and self.leaf_uninitialized(loc, flow))
        fact = self.storage_read_fact(loc, flow, complete, uninitialized=uninitialized)
        fact.facts = facts
        return fact

    def storage_read_fact(self, loc, flow, complete, *, uninitialized=False, include_basis=False):
        key = loc.key
        defined = key in flow.defined
        fact = _Value(flow.constants.get(key, UNKNOWN) if defined else UNKNOWN,
                      complete, loc.spec, uninitialized=uninitialized,
                      scalar_choices=flow.scalar_choices.get(key, ()) if defined else (),
                      integer_bounds=flow.integer_bounds.get(key) if defined else None,
                      position_bases=flow.position_bases.get(key) if include_basis and defined and complete else None,
                      real_bounds=flow.real_bounds.get(key) if defined else None)
        if (defined and complete and not uninitialized and loc.spec[0] == 'STRING'
                and (flow.string_relations or flow.string_orders or key in flow.string_ranges)):
            values, _, _, _ = self.task_string_constraints(loc, fact, flow)
            if values:
                self.set_string_fact_values(fact, values)
        return fact

    @staticmethod
    def set_string_fact_values(fact, values):
        fact.constant = values[0] if len(values) == 1 else UNKNOWN
        fact.scalar_choices = values if len(values) > 1 else ()

    def copy_requires_complete(self,target,source):
        self.tick()
        if not source or target==source:return False
        if target[0]=='ARRAY' and source[0]=='ARRAY':
            return self.copy_requires_complete(_array_dimensions(target)[1],_array_dimensions(source)[1])
        if target[0] in SCALARS or source[0] in SCALARS:return not (target[0] in SCALARS and source[0] in SCALARS)
        if target[0] in ('POSITION','XYZWPR','XYZWPREXT','JOINTPOS') or source[0] in ('POSITION','XYZWPR','XYZWPREXT','JOINTPOS'):return True
        fields=lambda spec:dict(spec[2]) if spec[0]=='STRUCTURE' else self.plan.get('record_fields',{}).get(spec[0])
        first,second=fields(target),fields(source)
        if first is None or second is None or first.keys()!=second.keys():return True
        return any(self.copy_requires_complete(spec,second[name]) for name,spec in first.items())

    def stored(self,loc,value,leaves,node):
        if (self.checked_child_segment and loc.spec[0] == 'STRING' and type(loc.spec[1]) is int
                and type(value.constant) is str and len(value.constant) > loc.spec[1]):
            value = self.checked_task_scalar(loc.spec, value, node)
        stored=_stored_value(loc.spec,value)
        if (self.private_record_owners is not None and loc.spec[0] in INTEGER_DOMAINS
                and (value.spec == ['REAL'] or type(value.constant) is float)
                and not (stored.complete or stored.uninitialized)):
            raise _TaskOrderUnknown()
        if not value.complete and self.copy_requires_complete(loc.spec,value.spec):
            self.unresolved_at('conversion-value','Converted value requires complete source data: '+loc.path,node)
            return _Value(complete=False,spec=loc.spec)
        if value.facts is None or loc.spec[0] in SCALARS or leaves is None:return stored
        facts={}
        for leaf in leaves:
            key=leaf.parts[len(loc.parts):]
            received = value.facts.get(key, _Value(complete=value.complete))
            fact = _stored_value(leaf.spec, received)
            if value.spec == loc.spec:
                fact.position_bases = received.position_bases
            else:
                fact.constant = UNKNOWN
                fact.scalar_choices = ()
                fact.integer_bounds = None
                fact.real_bounds = None
            facts[key]=fact
        return _Value(stored.constant,all(fact.complete for fact in facts.values()),loc.spec,facts)

    def update_record_storage(self, loc, value, flow, definite, shaped_record):
        """Forget overwritten shapes and publish current whole-record markers."""
        if flow.opaque or loc.spec[0] in SCALARS:
            return
        saved_data = loc.named_data
        if saved_data:
            self.named_storage_revision += 1
        shaped = definite and (value.complete or shaped_record and not saved_data)
        key = loc.key
        tracked = key in flow.record_storage
        self.tick(len(flow.record_storage))
        for prior in tuple(flow.record_storage):
            if prior[:3] != key[:3]:
                continue
            if prior[3][:len(loc.parts)] == loc.parts:
                del flow.record_storage[prior]
            elif not shaped and loc.parts[:len(prior[3])] == prior[3]:
                flow.record_storage[prior] = None
        if saved_data or (loc.spec[0] == 'STRUCTURE' and (tracked or shaped_record or value.whole_record_missing
                                                         or self.whole_path_record(loc))):
            state = True if shaped else False if definite and value.whole_record_missing else None
            flow.record_storage[key] = state
            if len(flow.record_storage) > MAX_FACTS:
                raise _Limit('Analysis storage limit reached')
            if state is True and flow.changed_path_aggregates:
                self.tick(len(flow.changed_path_aggregates))
                flow.changed_path_aggregates = {old for old in flow.changed_path_aggregates
                                                if old[:3] != key[:3] or old[3][:len(loc.parts)] != loc.parts}

    def check_record_capture_write(self, loc):
        if self.private_record_owners is not None:
            if (loc is None or loc.kind != 'local' or loc.owner not in self.private_record_owners
                    or not (task_data_storage(loc.root_spec) or path_task_storage(loc.root_spec))):
                raise _TaskOrderUnknown()

    def write(self, loc, value, flow, node, *, definite=True, track_path_storage=True, shaped_record=False):
        if self.private_record_owners is not None:
            self.check_record_capture_write(loc)
        if loc is None:
            flow.select_sources.clear()
            flow.path_shape_unknown = True
            self.unresolved_at('write-target','Writable target is not statically resolved',node);return
        if loc.kind in ('variable', 'created-variable') and flow.paused_tasks:
            paused = flow.paused_tasks.get(loc.owner)
            if paused is not None and paused.path_outcomes:
                self.lose_task_order(flow)
        if self.lost_path_reference(loc, flow):
            self.unresolved_at('path-topology', 'Captured PATH write has an unresolved origin: '+loc.path, node)
            self.opaque(flow)
            return
        leaves=self.leaves(loc)
        if leaves is None:
            self.unresolved_at('schema','Resource or unsupported write: '+loc.path,node)
            _, terminal = _array_dimensions(loc.spec)
            if terminal and terminal[0] == 'PATH':
                if loc.spec[0] == 'PATH':
                    flow.path_orders[loc.key] = None
                self.opaque(flow)
            return
        if (loc.named_data and loc.spec[0] not in SCALARS and not (definite and value.complete)
                and any(True for _ in self.active_path_borrows(loc))):
            self.unresolved_at('variable-storage', 'Named aggregate write may detach borrowed fields: '+loc.path, node)
            self.opaque(flow)
            return
        if flow.joined_paths:
            # A field write can break the branch relationship without moving a node.
            path_key = self.shared_named_storage().whole_path_key(loc.key)
            flow.joined_paths.pop(path_key, None)
        self.update_record_storage(loc, value, flow, definite, shaped_record)
        if loc.spec[0] not in SCALARS and track_path_storage and not (definite and (value.complete or shaped_record)):
            dimensions, terminal = _array_dimensions(loc.root_spec)
            if terminal and terminal[0] == 'PATH' and len(loc.parts) > len(dimensions):
                record = loc.parts[len(dimensions)]
                # Indexed PATH ARRAY nodes validate the entire record at lookup.
                parts = loc.parts[:len(dimensions) + 1] if dimensions and not _path_header_part(record) else loc.parts
                flow.changed_path_aggregates.add((*loc.key[:3], parts))
                if len(flow.changed_path_aggregates) > MAX_FACTS:
                    raise _Limit('Analysis storage limit reached')
        stored=self.stored(loc,value,leaves,node)
        if flow.string_relations or flow.string_orders or flow.select_sources:
            self.retire_scalar_facts(flow, {leaf.key for leaf in leaves})
        if flow.position_bases:
            for leaf in leaves:
                if (len(leaf.parts) >= 2 and leaf.parts[-2][0] == 'field'
                        and leaf.parts[-2][1] in rt.POSITION_READ_ONLY_FIELDS):
                    anchor = position_basis_paths(leaf.parts[:-2])[0]
                    flow.position_bases.pop((*leaf.key[:3], anchor), None)
        for leaf in leaves:
            key=leaf.key;flow.maybe.add(key);flow.constants.pop(key,None)
            flow.scalar_choices.pop(key, None)
            flow.integer_bounds.pop(key, None)
            flow.real_bounds.pop(key, None)
            flow.string_exclusions.pop(key, None)
            flow.string_ranges.pop(key, None)
            fact=stored.facts.get(leaf.parts[len(loc.parts):],_Value(complete=False)) if stored.facts is not None else stored
            if not fact.complete:flow.defined.discard(key)
            if definite or not fact.uninitialized:
                flow.uninitialized.discard(key)
            if definite:
                if not flow.opaque:flow.assigned.add(key)
                flow.defined.discard(key)
                if fact.complete and not flow.opaque:flow.defined.add(key)
                if fact.uninitialized and not flow.opaque:flow.uninitialized.add(key)
                if not flow.opaque:
                    if fact.constant is not UNKNOWN:
                        flow.constants[key] = fact.constant
                    elif fact.complete and fact.scalar_choices:
                        flow.scalar_choices[key] = fact.scalar_choices
                    if fact.complete and fact.integer_bounds is not None:
                        flow.integer_bounds[key] = fact.integer_bounds
                    if fact.complete and fact.real_bounds is not None:
                        flow.real_bounds[key] = fact.real_bounds
                    if fact.complete and fact.position_bases is not None:
                        flow.position_bases[key] = fact.position_bases
        if len(flow.maybe)>MAX_FACTS:raise _Limit('Analysis storage limit reached')

    def retire_scalar_facts(self, flow, written):
        for capture, source in tuple(flow.select_sources.items()):
            if isinstance(source, _Location) and source.key in written:
                key = source.key
                flow.select_sources[capture] = _SelectSnapshot(
                    source.owner, flow.constants.get(key, UNKNOWN), flow.scalar_choices.get(key, ()),
                    flow.integer_bounds.get(key), flow.string_exclusions.get(key, frozenset()),
                    flow.string_ranges.get(key), flow.real_bounds.get(key),
                )
        if flow.string_relations or flow.string_orders:
            self.detach_string_facts(flow, written)

    def detach_string_facts(self, flow, retired):
        # Sample the old component while it still contains the retiring cells.
        peers = affected_string_peers(retired, flow.string_relations, flow.string_orders)
        retained = []
        for key in sorted(peers & flow.defined, key=repr):
            self.tick()
            capacity = flow.string_order_widths.get(key, 254)
            choices = self.stored_string_choices(flow, key)
            fact = self.string_constraints_for_cell(key, capacity, choices, flow)
            if fact.choices != () and fact.bounds is not None:
                retained.append((key, fact, capacity))

        flow.string_relations, flow.string_orders = detach_string_comparisons(
            retired, peers & flow.defined, flow.string_relations, flow.string_orders,
            flow.string_order_widths, MAX_SERVICE_CASES,
        )
        self.prune_string_order_widths(flow)

        for key, fact, capacity in retained:
            if fact.choices:
                flow.constants.pop(key, None)
                flow.scalar_choices.pop(key, None)
                flow.string_ranges.pop(key, None)
                flow.string_exclusions.pop(key, None)
                if len(fact.choices) == 1:
                    flow.constants[key] = fact.choices[0]
                else:
                    flow.scalar_choices[key] = fact.choices
            else:
                if fact.bounds != ('', LAST_CHAR * capacity):
                    flow.string_ranges[key] = fact.bounds
                    if len(flow.string_ranges) > MAX_FACTS:
                        raise _Limit('Analysis storage limit reached')
                if fact.excluded:
                    self.refine_task_string_exclusions(flow, key, fact.excluded)

    def logical(self,node,left,flow,conditional,*,typed=True):
        """Follow the emitted Boolean branch; optional RHS effects never dominate."""
        skip=node['value']=='OR';spec=['BOOLEAN'] if typed else None
        if typed and type(left.constant) is bool:
            if left.constant==skip:return _Value(skip,left.complete,spec)
            right=self.expr(node['args'][1],flow,conditional)
            return _Value(right.constant if type(right.constant) is bool else UNKNOWN,left.complete and right.complete,spec)
        before=flow.copy();taken=flow.copy()
        right=self.expr(node['args'][1],taken,True)
        flow.take(_merge([before,taken]))
        constant=(skip if taken.stopped or type(right.constant) is bool and right.constant==skip else UNKNOWN) if typed else UNKNOWN
        complete=left.complete and (taken.stopped or right.complete) if typed else False
        return _Value(constant,complete,spec)

    def result_value(self,value,node,partial,*,path_io=False):
        if path_io:
            self.check_path_array_output(value, node)
        if not partial and value.spec and value.spec[0] not in SCALARS and not value.complete:
            self.unresolved_at('derived-value','Aggregate result consumed without proven complete data',node)
        return value

    def selects_routine_result(self, receiver):
        """Recognize selectors on detached results without probing live storage."""
        while receiver['kind'] in ('group', 'field', 'index'):
            receiver = receiver['args'][0]
        kind = receiver['kind']
        if kind == 'wait_sample':
            sample = receiver['value']
            return (isinstance(sample, (_TaskQueueValue, _Location))
                    or isinstance(sample, _Value) and sample.spec
                    and (sample.spec[0] in TASK_DATA_AGGREGATES or sample.path_records is not None))
        if kind == 'binary' and receiver['value'] == ':':
            return True
        if kind not in ('call', 'name'):
            return False
        name = receiver['value']
        if kind == 'name' and (name in self.plan['types'] or name in self.plan['constants']
                               or self.frames and (name in self.frames[-1]['slots']
                                                   or name in self.frames[-1]['constants'])):
            return False
        result = self.plan['routines'].get(name, {}).get('result')
        if kind == 'call' and name not in self.plan['routines']:
            result = POSITION_GETTERS.get(name) or TEACH_POSITION_GETTERS.get(name) or ROBOT_SNAPSHOTS.get(name)
            if name in POSE_CONSTRUCTORS:
                return True
        return bool(result and result[0] in (*rt.RECORD_TYPES, 'ARRAY', 'JOINTPOS', 'PATH', 'QUEUE_TYPE'))

    def select_result_member(self, value, kind, key, node):
        if value.spec is None:
            return _Value(complete=False)
        location = _Location('local', self.program, 'routine result', spec=value.spec)
        member = self.child(location, kind, key, node)
        if member is None:
            return _Value(complete=False)
        facts = value.facts or {}
        if member.spec[0] == 'PATH':
            return facts.get(member.parts, _Value(complete=False, spec=member.spec))
        if member.spec[0] in SCALARS:
            return facts.get(member.parts, _Value(complete=value.complete, spec=member.spec))
        selected = {path[1:]: fact for path, fact in facts.items() if path[:1] == member.parts}
        complete = all(fact.complete for fact in selected.values()) if selected else value.complete
        return _Value(complete=complete, spec=member.spec, facts=selected or None,
                      uninitialized=any(fact.uninitialized for fact in selected.values()))

    def select_result_record(self, value, index, node):
        if value.path_records is None:
            self.unresolved_at('path-topology', 'PATH result has no proven node count', node)
            return _Value(complete=False)
        has_header = value.spec[2] is not None
        count = len(value.path_records) - has_header
        try:
            path_io_indexes(count, has_header, (index, None))
        except rt.KarelRuntimeError as error:
            self.unresolved_at('path-topology', str(error), node)
            return _Value(complete=False)
        return value.path_records[index if has_header else index - 1]

    def routine_result_selection(self, node, flow, conditional, *, path_io=False):
        kind = node['kind']
        receiver, *arguments = node['args']
        value = self.expr(receiver, flow, conditional, partial=True)
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        if kind == 'field':
            if value.spec and value.spec[0] == 'PATH':
                value = self.select_result_record(value, 0, node)
            value = self.select_result_member(value, 'field', node['value'], node)
        else:
            indexes = []
            for argument in arguments:
                indexes.append(self.expr(argument, flow, conditional).constant)
                if flow.stopped and not flow.opaque:
                    return _Value(complete=False)
            for position, index in enumerate(indexes, 1):
                if type(index) is not int:
                    self.unresolved_at('dynamic-address', 'Routine result index is not statically known', node)
                    return _Value(complete=False)
                if value.spec and value.spec[0] == 'PATH':
                    header_allowed = position == len(arguments) and (
                        self.allows_path_header_subscript(node, value.spec) or path_io and self.plan.get('path_index_io')
                    )
                    if index == 0 and not header_allowed:
                        self.unresolved_at('selection', 'PATH header selection requires static zero or a shared record or field type', node)
                        return _Value(complete=False)
                    value = self.select_result_record(value, index, node)
                else:
                    value = self.select_result_member(value, 'index', index, node)
        return value

    def path_result_range(self, node, flow, conditional):
        receiver, first_arg, last_arg = node['args']
        value = self.expr(receiver, flow, conditional, partial=True)
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        bounds = self.path_io_bounds(first_arg, last_arg, flow, conditional,
                                     argument_path_edits=value.path_records is not None)
        if bounds is None or not self.valid_path_range(value.spec, *bounds, node):
            return _Value(complete=False)
        first, last = bounds
        has_header = value.spec[2] is not None
        count = len(value.path_records) - has_header if value.path_records is not None else None
        indexes = self.path_range_indexes(value.spec, count, first, last, node)
        if indexes is None:
            return _Value(complete=False)
        complete = all(value.path_records[index if has_header else index - 1].complete for index in indexes)
        if not complete:
            self.unresolved_at('derived-value', 'Selected PATH result range has unproven data', node)
        return _Value(complete=complete)

    def expr(self, node, flow, conditional=False, *, partial=False, path_io=False,
             statement_call=False, raw_scalar=False, argument_path_edits=False):
        self.tick()
        if not isinstance(node,dict):return _Value()
        kind=node.get('kind');args=node.get('args',[]);value=node.get('value')
        if kind=='literal':return _Value(value)
        if kind=='wait_sample':return value
        if kind=='real_literal':
            try:return _Value(float(value))
            except ValueError:return _Value()
        if kind=='predefined':return _Value(PREDEFINED_CONSTANTS.get(value,UNKNOWN))
        if kind=='name':
            loc=self.slot(value,node,flow)
            if loc:
                return self.read(loc, node, flow, conditional, partial=partial, path_io=path_io,
                                 raw_scalar=raw_scalar)
            constant=self.constant(value)
            if constant is not UNKNOWN:return _Value(constant)
            if value in self.plan['routines']:
                result = self.call(dict(node, kind='call', args=[]), flow, conditional, statement_call=statement_call,
                                   argument_path_edits=argument_path_edits)
                return self.result_value(result, node, partial, path_io=path_io)
        if kind == 'path_io_range':
            if self.selects_routine_result(args[0]):
                return self.path_result_range(node, flow, conditional)
            for location in self.path_io_locations(node, flow, conditional):
                if location is not None:
                    self.read(location, node, flow, conditional)
            return _Value(complete=False)
        if kind in ('system_pose', 'system_selection', 'field'):
            root, fields = self.robot_table_path(node)
            if root['kind'] in ('system_pose', 'system_selection'):
                return self.robot_table_expression(root, fields, node, flow, conditional)
        if kind in ('field','index'):
            if self.selects_routine_result(args[0]):
                selected = self.routine_result_selection(node, flow, conditional, path_io=path_io)
                if path_io:
                    self.check_path_array_output(selected, node)
                if selected.spec and not selected.complete and (not partial or selected.spec[0] in SCALARS):
                    self.unresolved_at('derived-value', 'Selected routine result has unproven data', node)
                return selected
            if kind == 'index' and not path_io and not raw_scalar and self.checked_entry_segment and len(self.task_roots) == 1:
                selection = self.plain_scalar_array_selection(node, flow)
                if selection is not None:
                    root, shape, operands = selection
                    with self.capture_operands():
                        indices = [self.expr(index, flow, conditional) for index in operands]
                    return self.read_array_choices(root, shape, indices, node, flow, conditional)
            loc=self.locate(node,flow,conditional,path_io=path_io)
            if loc:
                return self.read(loc, node, flow, conditional, partial=partial, path_io=path_io,
                                 raw_scalar=raw_scalar)
            self.unresolved_at('selection','Computed or dynamic data read is unresolved',node);return _Value(complete=False)
        if kind == 'group':
            return self.expr(args[0], flow, conditional, partial=partial, path_io=path_io,
                             statement_call=statement_call, raw_scalar=raw_scalar,
                             argument_path_edits=argument_path_edits)
        if kind == 'binary' and value in (':', '>=<'):
            return self.pose_constructor_call(node, flow, conditional)
        if kind in ('unary','binary'):
            if kind=='binary' and value in ('AND','OR'):
                left=self.expr(args[0],flow,conditional);evaluation=node.get('evaluation')
                if evaluation=='short-circuit' or evaluation is None and (type(left.constant) is bool or left.spec==['BOOLEAN']):
                    return self.logical(node,left,flow,conditional)
                if evaluation!='eager' and not (evaluation is None and (type(left.constant) is int or left.spec in (['INTEGER'],['BYTE'],['SHORT']))):
                    self.unresolved_at('operator-mode','AND/OR evaluation category is unresolved; retranslate the target',node)
                    return self.logical(node,left,flow,conditional,typed=False)
                values=[left,self.expr(args[1],flow,conditional)]
            else:values=[self.expr(item,flow,conditional) for item in args]
            known=[item.constant for item in values]
            if all(item is not UNKNOWN for item in known):
                try:
                    if any(type(item) is int and item.bit_length()>64 or type(item) is str and len(item)>254 for item in known):return _Value()
                    if kind=='binary' and value=='*' and any(type(item) is str for item in known):return _Value()
                    if kind=='unary':
                        if value=='NOT':result=not known[0] if type(known[0]) is bool else ~known[0]
                        else:result=-known[0] if value=='-' else +known[0]
                    else:
                        a,b=known
                        if value=='+':result=a+b
                        elif value=='-':result=a-b
                        elif value=='*':result=a*b
                        elif value=='/':result=a/b
                        elif value=='=':result=a==b
                        elif value=='<>':result=a!=b
                        elif value=='<':result=a<b
                        elif value=='<=':result=a<=b
                        elif value=='>':result=a>b
                        elif value=='>=':result=a>=b
                        elif value=='AND':result=(a and b) if type(a) is bool and type(b) is bool else a & b
                        elif value=='OR':result=(a or b) if type(a) is bool and type(b) is bool else a | b
                        elif value in ('DIV', 'MOD'):
                            with rt._numeric_scope('pythonic'):
                                result=rt.binary(value,a,b,node.get('line'))
                        else:return _Value()
                    if (type(result) in (bool,int,float,str) and (type(result) is not str or len(result)<=254)
                            and (type(result) is not int or result.bit_length()<=64)
                            and (type(result) is not float or math.isfinite(result))):return _Value(result)
                except (ArithmeticError,TypeError,ValueError,rt.KarelRuntimeError):pass
            else:
                bounded = bounded_operator_result(value, values)
                if bounded is not None:
                    return bounded
            return _Value(spec=['BOOLEAN'] if kind=='binary' and value in ('=','<>','<','<=','>','>=') else None)
        if kind == 'call':
            result = self.call(node, flow, conditional, statement_call=statement_call,
                               argument_path_edits=argument_path_edits)
            return self.result_value(result, node, partial, path_io=path_io)
        if self.linked_plans is not None and kind=='captured':
            name, spec = value
            captured = self.capture_values.get((self.program, name))
            if captured is not None:
                return _Value(captured.constant, captured.complete, spec, captured.facts)
            self.unresolved_at('condition-capture', 'EVAL source is unavailable; re-translate for capture discovery', node)
            return _Value(complete=False, spec=spec)
        if self.linked_plans is not None and kind=='motion_event':
            return _Value(spec=['BOOLEAN'])
        if kind == 'program_pause':
            self.expr(args[0], flow, conditional)
            self.context('tasks', None)
            self.unresolved_at('condition-source', 'Pause delivery depends on registered task execution', node)
            return _Value(spec=['BOOLEAN'])
        if self.linked_plans is not None and kind in ('event', 'semaphore', 'edge', 'error_condition', 'task_event'):
            for item in args:
                self.expr(item, flow, conditional)
            self.unresolved_at('condition-source', 'Runtime condition state requires review: '+kind, node)
            return _Value(spec=['BOOLEAN'])
        if kind == 'write_item':
            value, *formats = contract_write_item(node).operands
            result = self.expr(value, flow, conditional, path_io=True)
            for control in formats:
                self.expr(control, flow, conditional)
            return result
        if kind in ('read_item','eval'):
            values = [self.expr(item, flow, conditional) for item in args]
            return values[0] if values else _Value()
        if kind=='write_cr':return _Value()
        self.unresolved_at('expression','Expression form requires further analysis: '+str(kind),node)
        for item in args:
            if isinstance(item,dict):self.expr(item,flow,True)
        return _Value(complete=False)

    def scalar_call(self, node, flow, conditional):
        values=[]
        for item in node['args']:
            if flow.stopped and not flow.opaque:return _Value(complete=False)
            values.append(self.expr(item,flow,conditional))
        return self.scalar_builtin_result(node, values, complete=not flow.stopped)

    def scalar_builtin_result(self, node, values, *, complete=True):
        """Fold only bounded known scalars through the translator's pure helpers."""
        name = node['value']
        if len(values) != SCALAR_PURE[name]:
            self.unresolved_at('scalar-call','Invalid checked scalar builtin arity: '+name,node)
            return _Value(complete=False)
        complete=complete and all(value.complete for value in values)
        known=[value.constant for value in values]
        if not complete:
            return _Value(complete=False)
        has_unknown = any(value is UNKNOWN for value in known)
        if name == 'ABS' and has_unknown:
            return bounded_operator_result(name, values) or _Value()
        try:
            if has_unknown:
                numeric = bounded_numeric_builtin_result(name, values, node.get('line'))
                if numeric is not None:
                    return numeric
                choices = bounded_text_builtin_choices(name, tuple(scalar_options(value) for value in values),
                                                       node.get('line'))
            elif any(type(value) not in (bool, int, float, str)
                     or type(value) is int and value.bit_length() > 64
                     or type(value) is str and len(value) > 254 for value in known):
                return _Value()
            else:
                choices = (evaluated_scalar_builtin(name, known, node.get('line')),)
        except (rt.KarelRuntimeError, ArithmeticError, ValueError, TypeError) as error:
            self.unresolved_at('scalar-call', 'Checked scalar builtin cannot be evaluated: '+name+': '+str(error), node)
            return _Value(complete=False)
        if not choices:
            return _Value()
        first = choices[0]
        spec = ['STRING', 254] if type(first) is str else ['REAL'] if type(first) is float else ['INTEGER']
        if len(choices) == 1:
            return _Value(first, spec=spec)
        return _Value(spec=spec, scalar_choices=choices)

    def metadata_operand(self, target, flow, conditional):
        while target['kind'] == 'group':
            target = target['args'][0]
        kind = target['kind']
        if self.selects_routine_result(target):
            value = (self.routine_result_selection(target, flow, conditional)
                     if kind in ('field', 'index') else self.expr(target, flow, conditional, partial=True))
            return None, value
        if kind in ('name', 'field', 'index'):
            return self.locate(target, flow, conditional), None
        return None, self.expr(target, flow, conditional, partial=True)

    def data_metadata_call(self, node, flow, conditional):
        name = node['value']
        target, *arguments = node['args']
        loc, value = self.metadata_operand(target, flow, conditional)
        spec = loc.spec if loc is not None else value.spec if value is not None else None
        result = _Value(spec=['BOOLEAN'] if name == 'UNINIT' else ['INTEGER'])
        if flow.stopped and not flow.opaque:
            return result
        if name == 'ARRAY_LEN':
            dimension = self.expr(arguments[0], flow, conditional).constant if arguments else 1
            if spec and spec[0] == 'ARRAY' and not (flow.stopped and not flow.opaque):
                dimensions, _ = _array_dimensions(spec)
                if type(dimension) is int and 1 <= dimension <= len(dimensions):
                    size = dimensions[dimension - 1]
                    if type(size) is int:
                        result.constant = size
            return result
        # One abstract visit cannot determine the state at every loop or scan.
        if flow.opaque or flow.task_order_unknown or self.callback_depth or self.repeat_depth:
            return result
        if value is not None:
            if _known_missing(value):
                result.constant = True
            elif value.complete and value.spec:
                result.constant = False
        elif loc is not None and spec == ['QUEUE_TYPE']:
            return self.task_queue_uninit_value(loc, flow)
        elif (loc is not None and loc.kind in ('variable', 'local', 'created-variable') and spec[0] not in ('FILE', 'QUEUE_TYPE')
              and not self.lost_path_reference(loc, flow)):
            leaves = self.leaves(loc)
            if leaves is not None:
                if flow.record_storage.get(loc.key) is False or any(self.leaf_uninitialized(leaf, flow) for leaf in leaves):
                    result.constant = True
                elif all(leaf.key in flow.defined for leaf in leaves):
                    result.constant = False
        return result

    def path_metadata_call(self, node, flow, conditional):
        name = node['value']
        target, = node['args']
        loc, value = self.metadata_operand(target, flow, conditional)
        spec = loc.spec if loc is not None else value.spec if value is not None else None
        if flow.stopped and not flow.opaque:
            return _Value(complete=False, spec=['INTEGER'])
        if name == 'NODE_SIZE':
            node_type = node.get('node_data_type')
            if node_type is None and spec and spec[0] == 'PATH':
                node_type = spec[1] or self.plan.get('default_path_node') or rt.PREDEFINED_STRUCTURES['STD_PTH_NODE']
            if node_type is not None:
                try:
                    size = rt.integer(path_node_size(tuple_spec(node_type), node.get('line')), node.get('line'))
                except (rt.KarelRuntimeError, TypeError, ValueError, IndexError, RecursionError) as error:
                    self.unresolved_at('path-schema', 'NODE_SIZE cannot resolve the portable node layout: '+str(error), node)
                else:
                    return _Value(size, spec=['INTEGER'])
            else:
                self.unresolved_at('path-schema', 'NODE_SIZE requires a known NODEDATA schema', node)
        else:
            if value is not None and value.path_records is not None:
                count = len(value.path_records) - int(value.spec[2] is not None)
                return _Value(count, spec=['INTEGER'])
            if loc is not None and spec and spec[0] == 'PATH':
                length = self.path_length_value(loc, flow, conditional)
                if length is not None:
                    return length
            self.unresolved_at('path-topology', 'PATH_LEN requires a known current node count', node)
        return _Value(spec=['INTEGER'])

    def complete_path_record(self, value):
        """A successful capture has complete leaves, including supplied inputs."""
        if self.private_record_owners is not None:
            if not value.complete:
                raise _TaskOrderUnknown()
            return value
        facts = (
            {key: _Value(fact.constant, spec=fact.spec) for key, fact in value.facts.items()}
            if value.facts is not None else None
        )
        return _Value(spec=value.spec, facts=facts)

    def path_contains_reference(self, path, ref):
        return ref.key[:3] == path.key[:3] and ref.parts[:len(path.parts)] == path.parts

    def path_service_overlap(self, path, status, flow, conditional):
        """Check the receiver's live cells against an already captured status."""
        if path is None or path.spec[0] != 'PATH' or status is None:
            return None
        if not self.path_contains_reference(path, status):
            return False
        depth = len(path.parts)
        if len(status.parts) <= depth + 1 or not self.definite_path_effect(flow, conditional):
            return None
        part = status.parts[depth]
        if self.live_path_record(path, part, flow, conditional):
            if self.variable_path_storage(status, flow, conditional) is True:
                return True
        else:
            order = flow.path_orders.get(path.key)
            if order is not None:
                self.tick(len(order.retired_slots))
                origin = _path_record_identity(part)
                if origin in order.detached or origin in order.retired_slots.values():
                    return False
        return None

    def live_path_record(self, path, part, flow, conditional):
        origin = _path_record_identity(part)
        order = flow.path_orders.get(path.key)
        if order is not None:
            self.tick(len(order.nodes))
            return origin == order.header_origin if _path_header_part(part) else origin in order.nodes
        if _path_header_part(part):
            return path.spec[2] is not None and origin == 0
        count = self.known_path_count(path, flow, conditional)
        return count is not None and origin is not None and 1 <= origin <= count

    def path_seed_layout(self, path, seed, convert):
        if seed is None:
            return 'exact'
        target = self.path_node_schema(path)
        if not target or not seed.spec:
            return None
        target, source = tuple_spec(target), tuple_spec(seed.spec)
        if source == target:
            return 'exact'
        if convert is True:
            if rt.record_schema_kind(target, source) == 'structure':
                return 'structure'
            if rt.kinematic_record_kind(target, source) == 'structure':
                return 'kinematic'
            return 'rejected'
        return 'rejected' if convert is False else None

    def convert_path_seed(self, target, seed, node, flow, layout):
        # Continuing past the source capture requires every source field.
        seed = self.complete_path_record(seed)
        try:
            if layout == 'kinematic':
                operation = node['value']+' seed conversion'
                robot = self.selected_robot_for_discovery(operation, node, flow)
                raw = materialized_value(seed)
                if raw is UNKNOWN:
                    raise RobotFactsUnavailable(operation+' needs known source data at run time')
                converted = detached_facts(evaluate_robot_aggregate(
                    robot, 'kinematic_record', tuple_spec(target), raw, node.get('line'), self.tick,
                    operation=operation,
                ))
            else:
                converted = self.convert_path_record(target, seed, node)
        except RobotFactsUnavailable as error:
            self.unresolved_at('path-conversion', str(error), node)
            return None
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('path-conversion', str(error), node)
            flow.stopped = True
            return None
        if _known_missing(converted):
            self.unresolved_at('path-conversion', 'Converted PATH seed has an uninitialized field', node)
            flow.stopped = True
            return None
        return self.complete_path_record(converted)

    def path_edit(self, node, flow, conditional, *, task_segment=False):
        name = node['value']
        path_arg, *operands = node['args']
        path = self.locate(path_arg, flow, conditional)
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        known_receiver = (path is not None and path.spec[0] == 'PATH'
                          and self.path_descriptor_generation(path, flow) is not None)
        index = None
        if name != 'APPEND_NODE':
            index_arg, *operands = operands
            index = self.expr(index_arg, flow, conditional, argument_path_edits=known_receiver).constant
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        seed = None
        flags = []
        if len(operands) > 1:
            seed_arg, status_arg, *flags = operands
            seed = self.expr(seed_arg, flow, conditional, partial=True, argument_path_edits=known_receiver)
            if _known_missing(seed):
                self.unresolved_at('path-seed', 'PATH node seed requires all source fields initialized', seed_arg)
                flow.stopped = True
        else:
            status_arg = operands[-1]
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        with self.capture_operands() as pending:
            status = self.locate(status_arg, flow, conditional, selector_path_edits=known_receiver)
            if flow.stopped and not flow.opaque:
                return _Value(complete=False)
            pending.append(status)
            convert = self.expr(flags[0], flow, conditional, argument_path_edits=known_receiver).constant if flags else None
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)

        return self.apply_path_edit(node, path, index, seed, status, convert, flow, conditional and not task_segment)

    def apply_path_edit(self, node, path, index, seed, status, convert, flow, conditional):
        name = node['value']
        overlap = self.path_service_overlap(path, status, flow, conditional)
        if overlap is True:
            return self.reject_service_overlap(node, flow)
        count = self.known_path_count(path, flow, conditional) if path is not None and path.spec[0] == 'PATH' else None
        if count is not None and overlap is False and not self.repeat_depth:
            removing = name == 'DELETE_NODE'
            last = count if removing else count + 1
            if name == 'APPEND_NODE':
                index = last
            layout = self.path_seed_layout(path, seed, convert)
            if layout == 'rejected':
                self.write(status, _Value(3, spec=['INTEGER']), flow, node)
                return _Value()
            if layout is not None and type(index) is int and (removing or count < 32767):
                if not 1 <= index <= last:
                    self.write(status, _Value(2, spec=['INTEGER']), flow, node)
                    return _Value()
                self.tick(count + 1)
                order = flow.path_orders.get(path.key)
                if order is None:
                    order = _PathOrder(tuple(range(1, count + 1)))
                offset = index - 1
                prefix = order.nodes[:offset]
                shifted = order.nodes[index if removing else offset:]
                removed = order.nodes[offset] if removing else None
                if layout == 'kinematic':
                    if self.private_record_owners is not None:
                        raise _TaskOrderUnknown()
                    self.context('robot', None)
                if (self.can_publish_path(path, flow, conditional, argument_edit=True)
                        and self.node_edit_preserves_borrows(path, order, prefix, shifted, removed)):
                    detached = order.detached
                    inserted = order.inserted
                    if removing:
                        depth = len(path.parts)
                        if any(ref is not None and (ref.retains_path_record or len(ref.parts) > depth + 1)
                               and _path_record_identity(ref.parts[depth]) == removed
                               for ref in self.active_path_borrows(path)):
                            self.tick(len(detached))
                            detached = detached | {removed}
                        nodes = prefix + shifted
                        if removed in inserted and removed not in detached:
                            self.tick(len(inserted))
                            inserted = inserted - {removed}
                    else:
                        node_type = self.path_node_schema(path)
                        value = (_Value(complete=False, spec=node_type, uninitialized=True) if seed is None
                                 else self.convert_path_seed(node_type, seed, node, flow, layout))
                        if value is None:
                            if flow.stopped:
                                return _Value(complete=False)
                            return self.unknown_path_edit(path, status, node, flow)
                        self.serial += 1
                        nodes = prefix + (-self.serial,) + shifted
                        self.tick(len(inserted))
                        inserted = inserted | {-self.serial}
                        record = self.child(path, 'created-node', self.serial, node)
                        self.write(record, value, flow, node, track_path_storage=False, shaped_record=True)
                    flow.path_orders[path.key] = replace(
                        order, nodes=nodes, detached=detached,
                        previous_max_size=max(order.previous_max_size, count), inserted=inserted,
                    )
                    flow.joined_paths.pop(path.key, None)
                    self.write(status, _Value(0, spec=['INTEGER']), flow, node)
                    return _Value()

        return self.unknown_path_edit(path, status, node, flow)

    def unknown_path_edit(self, path, status, node, flow):
        flow.path_orders[path.key if path is not None else None] = None
        self.unresolved_at('path-topology', node['value']+' may change PATH topology or captured node references', node)
        self.opaque(flow)
        self.write(status, _Value(), flow, node)
        return _Value()

    def reject_service_overlap(self, node, flow, message='Service output/resource references must not overlap'):
        self.unresolved_at('service-output', message, node)
        flow.stopped = True
        return _Value(complete=False)

    def path_copy(self, node, flow, conditional):
        operands = []
        source_generation = None
        known_source = False
        with self.capture_operands() as pending:
            for index, argument in enumerate(node['args']):
                if flow.stopped and not flow.opaque:
                    return _Value(complete=False)
                if index == 0:
                    loc, value = self.metadata_operand(argument, flow, conditional)
                    operands.append(loc if loc is not None else value)
                    if loc is not None and loc.spec[0] == 'PATH':
                        source_generation = self.path_descriptor_generation(loc, flow)
                        if source_generation is not None:
                            self.pending_path_values.append((loc.key, source_generation))
                    known_source = source_generation is not None or value is not None and value.path_records is not None
                elif index in (3, 4):
                    loc = self.locate(argument, flow, conditional, selector_path_edits=index == 4 and known_source)
                    pending.append(loc)
                    operands.append(loc)
                else:
                    value = self.expr(argument, flow, conditional, argument_path_edits=known_source)
                    operands.append(value.constant)
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        return self.apply_path_copy(node, operands, source_generation, flow, conditional)

    def apply_path_copy(self, node, operands, source_generation, flow, conditional, *, staged=False):
        source, first, last, target, status, *flags = operands
        convert = flags[0] if flags else False
        overlap = self.path_service_overlap(target, status, flow, conditional)
        if overlap is True:
            return self.reject_service_overlap(node, flow)
        archived = None
        if (isinstance(source, _Location) and source.spec[0] == 'PATH'
                and source_generation != self.path_descriptor_generation(source, flow)):
            archived = self.retired_path_order(source, source_generation, flow, conditional)
            if archived is None:
                self.unresolved_at('path-topology', 'COPY_PATH source descriptor changed or became unresolved during argument evaluation', node)
                self.opaque(flow)
                return _Value()
        if (source is not None and source.spec and source.spec[0] == 'PATH'
                and overlap is False and self.definite_path_effect(flow, conditional)):
            source_type, target_type = tuple_spec(source.spec), tuple_spec(target.spec)
            if source_type == target_type:
                layout = ('exact', 'exact')
            elif type(convert) is bool:
                layout = path_conversion_layout(target_type, source_type, model=True) if convert else None
                if staged and layout and 'kinematic' in layout:
                    raise _TaskOrderUnknown()
            else:
                layout = ()
            if layout is None:
                self.write(status, _Value(3, spec=['INTEGER']), flow, node)
                return _Value()

            if isinstance(source, _Location):
                count = len(archived.nodes) if archived is not None else self.known_path_count(source, flow, conditional)
            else:
                count = (len(source.path_records) - (source.spec[2] is not None)
                         if source.path_records is not None else None)
            if layout and count is not None and type(first) is int and type(last) is int:
                if first == last == 0:
                    indexes = range(1, count + 1)
                elif 1 <= first <= count and 1 <= last <= count:
                    step = 1 if first <= last else -1
                    indexes = range(first, last + step, step)
                else:
                    self.write(status, _Value(2, spec=['INTEGER']), flow, node)
                    return _Value()
                if staged and not all(self.path_snapshot_fits(spec, len(indexes)) for spec in (source_type, target_type)):
                    raise _TaskOrderUnknown()
                history = self.replaced_path_borrows(target, flow, conditional, argument_edit=True)
                if history is not None:
                    argument_copy = not self.can_publish_path(target, flow, conditional)
                    captured = self.capture_path_copy(source, indexes, node, flow, conditional,
                                                      require_storage=staged or argument_copy, archived=archived)
                    if captured is not None and (target.spec[1] or self.plan.get('default_path_node')
                                                 or not len(indexes) or target.spec == source.spec):
                        snapshot = _Value(spec=source.spec, path_records=tuple(captured),
                                          complete=all(record.complete for record in captured))
                        try:
                            value, = self.convert_captured_paths(
                                target.spec, [snapshot], layout, len(indexes), node, flow,
                                operation='COPY_PATH conversion', allow_missing=False,
                            )
                        except RobotFactsUnavailable as error:
                            self.unresolved_at('path-conversion', str(error), node)
                        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
                            self.unresolved_at('path-conversion', str(error), node)
                            flow.stopped = True
                            return _Value(complete=False)
                        else:
                            history = self.retain_path_descriptor(target, flow, conditional, history)
                            self.publish_path_records(target, value.path_records, node, flow, history=history,
                                                      shaped_records=staged)
                            self.write(status, _Value(0, spec=['INTEGER']), flow, node)
                            return _Value()

        flow.path_orders[target.key if target is not None else None] = None
        self.unresolved_at('path-topology', 'COPY_PATH layout, bounds or destination effects require review', node)
        self.opaque(flow)
        self.write(status, _Value(), flow, node)
        return _Value()

    def path_array_cells(self, loc, node):
        self.tick()
        if loc.spec[0] == 'PATH':
            yield loc
            return
        size = loc.spec[1][0] if type(loc.spec[1]) is list else loc.spec[1]
        for index in range(1, size + 1):
            yield from self.path_array_cells(self.child(loc, 'index', index, node), node)

    def collection_prefix_owner(self, loc):
        container = collection_prefix_container(loc.root_spec, len(loc.parts))
        if container is None:
            return loc
        depth, spec = container
        return replace(loc, parts=loc.parts[:depth], spec=spec)

    def path_array_layout(self, loc, node, flow, conditional):
        """Check the snapshot budget, including the owner of a row or plane."""
        owner = self.collection_prefix_owner(loc)
        try:
            units = collection_array_cost(tuple_spec(owner.spec))
        except ValueError as error:
            self.unresolved_at('path-schema', 'PATH ARRAY snapshot requires a proven concrete shape: '+str(error), node)
            return None
        terminal = tuple_spec(_path_array_cell_type(loc.spec))
        width = rt.scalar_leaf_count(terminal[1] or rt.PREDEFINED_STRUCTURES['STD_PTH_NODE'])
        selected = []
        for cell in self.path_array_cells(owner, node):
            count = self.known_path_count(cell, flow, conditional)
            if count is None and owner is not loc:
                self.unresolved_at('path-topology', 'PATH ARRAY prefix has an unproven containing bank shape', node)
                return None
            if count is not None:
                units += count * width
                if units > MAX_FACTS:
                    self.unresolved_at('limit', 'PATH ARRAY value exceeds the scalar snapshot limit', node)
                    return None
            if cell.parts[:len(loc.parts)] == loc.parts:
                selected.append((cell, count))
        return selected

    def capture_path_array(self, loc, node, flow, conditional, *, require_storage=False):
        """Capture detached cells only after checking the snapshot budget."""
        selected = self.path_array_layout(loc, node, flow, conditional)
        if selected is None:
            return _Value(complete=False, spec=loc.spec)
        cells = {}
        for cell, count in selected:
            records = None
            if count is not None:
                records = self.capture_path_copy(cell, range(1, count + 1), node, flow, conditional,
                                                 require_storage=require_storage)
            cells[cell.parts[len(loc.parts):]] = _Value(
                complete=records is not None and all(record.complete for record in records),
                spec=cell.spec,
                path_records=tuple(records) if records is not None else None,
            )
        return _Value(complete=all(cell.complete for cell in cells.values()), spec=loc.spec, facts=cells)

    def check_path_array_output(self, value, node):
        if not _path_array_cell_type(value.spec):
            return
        if value.facts is None or any(cell.path_records is None for cell in value.facts.values()):
            self.unresolved_at('path-topology', 'PATH ARRAY result has unproven cell topology', node)
            return
        count = 0
        for cell in value.facts.values():
            for record in cell.path_records:
                count += rt.scalar_leaf_count(tuple_spec(record.spec), MAX_PATH_IO_FIELDS)
                if count > MAX_PATH_IO_FIELDS:
                    self.unresolved_at('selection', 'PATH ARRAY result exceeds the bounded FILE transfer limit', node)
                    return

    def convert_path_array_value(self, target, value, node, flow):
        resolved = _array_value_schema(target, value.spec)
        if resolved and _path_array_cell_type(value.spec):
            actual = tuple_spec(value.spec)
            if rt.collection_array_source_accepts(tuple_spec(target), actual):
                return replace(value, spec=resolved)
            layout = rt.path_array_conversion_layout(tuple_spec(resolved), actual)
            if layout is not None and value.facts and all(cell.path_records is not None for cell in value.facts.values()):
                return self.convert_path_array_cells(resolved, value, layout, node, flow)
        self.unresolved_at('path-schema', 'PATH ARRAY value requires compatible cell layouts and proven dimensions', node)
        self.opaque(flow)
        return _Value(complete=False, spec=target)

    def convert_path_array_cells(self, target, value, layout, node, flow):
        cell_type = _path_array_cell_type(target)
        has_header = cell_type[2] is not None
        count = sum(len(cell.path_records) - has_header for cell in value.facts.values())
        node_type = tuple_spec(cell_type[1]) if cell_type[1] else rt.PREDEFINED_STRUCTURES['STD_PTH_NODE']
        try:
            units = collection_array_cost(tuple_spec(target))
        except ValueError as error:
            self.unresolved_at('path-schema', str(error), node)
            self.opaque(flow)
            return _Value(complete=False, spec=target)
        if units + count * rt.scalar_leaf_count(node_type) > MAX_FACTS:
            self.unresolved_at('limit', 'PATH ARRAY conversion target exceeds the scalar snapshot limit', node)
            flow.stopped = True
            return _Value(complete=False, spec=target)
        if count and cell_type[1] is None and not self.plan.get('default_path_node'):
            self.unresolved_at('path-schema', 'Retranslate to include default NODEDATA for PATH ARRAY conversion', node)
            self.opaque(flow)
            return _Value(complete=False, spec=target)
        try:
            converted = self.convert_captured_paths(
                cell_type, value.facts.values(), layout, count, node, flow, operation='PATH ARRAY conversion',
            )
        except RobotFactsUnavailable as error:
            self.unresolved_at('path-conversion', str(error), node)
            self.opaque(flow)
            return _Value(complete=False, spec=target)
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('path-conversion', str(error), node)
            flow.stopped = True
            return _Value(complete=False, spec=target)
        cells = dict(zip(value.facts, converted, strict=True))
        return _Value(complete=all(cell.complete for cell in cells.values()), spec=target, facts=cells)

    def publish_private_path_array(self, target, value, node, flow, *, shaped_records=False):
        if not isinstance(value, _Value) or not value.facts or flow.opaque:
            return
        for cell in self.path_array_cells(target, node):
            captured = value.facts.get(cell.parts[len(target.parts):])
            if captured is not None and captured.path_records is not None:
                self.publish_path_records(cell, captured.path_records, node, flow, shaped_records=shaped_records)

    def path_array_assignment(self, target, value, node, flow, conditional):
        value = self.convert_path_array_value(target.spec, value, node, flow)
        if flow.stopped and not flow.opaque:
            return
        if not self.publish_path_array_value(target, value, node, flow, conditional):
            self.unresolved_at('path-topology', 'PATH ARRAY assignment source or destination effects require review', node)
            self.opaque(flow)

    def publish_path_array_value(self, target, value, node, flow, conditional, *, layout=None, shaped_records=False):
        if not value.facts or not self.can_publish_path(target, flow, conditional):
            return False
        if layout is None:
            layout = self.path_array_layout(target, node, flow, conditional)
        if layout is None:
            return False
        prepared = []
        for cell, count in layout:
            captured = value.facts.get(cell.parts[len(target.parts):])
            if count is None or captured is None or captured.path_records is None:
                return False
            records = captured.path_records
            complete_header = cell.spec[2] is not None and records[0].complete
            history = self.replaced_path_borrows(cell, flow, conditional, keep_header=True,
                                                 complete_header=complete_header)
            if history is None:
                return False
            prepared.append((cell, records, history))
        for cell, records, history in prepared:
            self.publish_path_records(cell, records, node, flow, keep_header=True, history=history,
                                      shaped_records=shaped_records)
        return True

    def convert_path_record(self, target, value, node):
        converted, unproven = convert_value_facts(target, value, tick=self.tick,
                                                  require_safe=self.private_record_owners is not None)
        if unproven:
            if self.private_record_owners is not None:
                raise _TaskOrderUnknown()
            self.unresolved_at('conversion-value', 'Converted PATH field requires complete source data', node)
        return converted

    def convert_path_records(self, target, value, node):
        self.tick(len(value.path_records))
        if target == value.spec:
            return value
        node_type = target[1] or self.plan.get('default_path_node')
        records = tuple(
            self.convert_path_record(target[2] if index == 0 and target[2] is not None else node_type, item, node)
            for index, item in enumerate(value.path_records)
        )
        return _Value(complete=all(item.complete for item in records), spec=target, path_records=records)

    def convert_captured_paths(self, target, snapshots, layout, count, node, flow, *, operation, allow_missing=True):
        if self.private_record_owners is not None and 'kinematic' in layout:
            raise _TaskOrderUnknown()
        if not _path_conversion_needs_model(layout, count):
            return [self.convert_path_records(target, value, node) for value in snapshots]
        try:
            robot = self.selected_robot_for_discovery(operation, node, flow)
        except RobotFactsUnavailable as error:
            raise RobotFactsUnavailable(operation+' requires robot model results. '+str(error)) from error
        return evaluate_model_paths(robot, target, snapshots, layout, node.get('line'), self.tick,
                                    operation=operation, allow_missing=allow_missing)

    def convert_path_value(self, target, value, node, flow):
        """Convert a captured private PATH before evaluating later operands."""
        if value.path_records is not None:
            if target == value.spec:
                return value
            target_type = tuple_spec(target)
            layout = path_conversion_layout(target_type, tuple_spec(value.spec), model=True)
            count = len(value.path_records) - int(value.spec[2] is not None)
            node_type = target[1] or self.plan.get('default_path_node')
            if layout:
                if not self.path_snapshot_fits(target_type, count):
                    self.unresolved_at('limit', 'PATH conversion target exceeds the scalar snapshot limit', node)
                    flow.stopped = True
                    return _Value(complete=False, spec=target)
                if node_type or not count:
                    try:
                        converted, = self.convert_captured_paths(
                            target, [value], layout, count, node, flow, operation='PATH conversion',
                        )
                        return converted
                    except RobotFactsUnavailable as error:
                        self.unresolved_at('path-conversion', str(error), node)
                    except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
                        self.unresolved_at('path-conversion', str(error), node)
                        flow.stopped = True
                        return _Value(complete=False, spec=target)
        self.unresolved_at('path-topology', 'Private PATH value or conversion requires review', node)
        self.opaque(flow)
        return _Value(complete=False, spec=target)

    def path_assignment(self, node, flow, conditional):
        target_arg, source_arg = node['args']
        value = self.expr(source_arg, flow, conditional, partial=True)
        if flow.stopped and not flow.opaque:
            return
        target_type = node['path_assignment_type']
        value = self.convert_path_value(target_type, value, source_arg, flow)
        if flow.stopped and not flow.opaque:
            return
        target = self.locate(target_arg, flow, conditional)
        if flow.stopped and not flow.opaque:
            return
        if value.path_records is not None and target is not None and target.spec == target_type:
            complete_header = target_type[2] is not None and value.path_records[0].complete
            history = self.replaced_path_borrows(target, flow, conditional, keep_header=True,
                                                 complete_header=complete_header)
            if history is not None:
                self.publish_path_records(target, value.path_records, node, flow,
                                          keep_header=True, history=history)
                return

        flow.path_orders[target.key if target is not None else None] = None
        self.unresolved_at('path-topology', 'PATH assignment source or destination effects require review', node)
        self.opaque(flow)

    def path_snapshot_fits(self, spec, count):
        node = spec[1] or rt.PREDEFINED_STRUCTURES['STD_PTH_NODE']
        header = rt.scalar_leaf_count(spec[2]) if spec[2] is not None else 0
        return header + count * rt.scalar_leaf_count(node) <= MAX_FACTS

    def capture_path_copy(self, source, indexes, node, flow, conditional, *, require_storage=False, archived=None):
        """Read the selected records and header before publishing any copy."""
        selected = (0, *indexes) if source.spec[2] is not None else indexes
        self.tick(len(selected))
        if isinstance(source, _Value):
            has_header = source.spec[2] is not None
            records = [source.path_records[index if has_header else index - 1] for index in selected]
            return records if not require_storage or all(record.complete for record in records) else None
        self.check_record_capture_path(source)
        values = []
        for index in selected:
            loc = (self.retired_path_child(source, index, node, flow, archived) if archived is not None
                   else self.index_child(source, index, node, flow))
            if loc is None:
                return None
            if (require_storage or archived is not None) and self.variable_path_storage(
                    loc, flow, conditional, archived=archived) is not True:
                return None
            values.append(self.read(loc, node, flow, conditional, partial=True))
        return values

    def publish_path_records(self, target, values, node, flow, *, keep_header=False, history=None, shaped_records=False):
        """Give replacement nodes new identities and write the selected header."""
        previous = flow.path_orders.get(target.key)
        header = previous.header if keep_header and previous is not None else None
        nodes = []
        for index, value in enumerate(values):
            if index == 0 and target.spec[2] is not None:
                if not keep_header:
                    self.serial += 1
                    header = self.serial
                part = ('index', 0) if header is None else ('created-header', header)
            else:
                self.serial += 1
                part = ('created-node', self.serial)
                nodes.append(-self.serial)
            self.write(self.child(target, *part, node), value, flow, node,
                       track_path_storage=False, shaped_record=shaped_records)
        self.serial += 1
        detached, retired_slots = history if history is not None else (frozenset(), {})
        header_generation = previous.header_generation if previous is not None else 0
        if not keep_header:
            header_generation = self.serial
        flow.path_orders[target.key] = _PathOrder(tuple(nodes), header, detached, self.serial, retired_slots,
                                                 header_generation=header_generation)
        flow.joined_paths.pop(target.key, None)

    def named_indexes_valid(self, spec, numbers, *, ending):
        """Use the runtime's ARRAY boundaries before following physical storage."""
        dims, terminal = _array_dimensions(spec)
        if terminal[0] == 'JOINTPOS':
            dims = (*dims, terminal[1])
        if any(index < 1 or type(size) is int and index > size for index, size in zip(numbers, dims)):
            return False
        schema = tuple_spec(spec)
        count = len(numbers)
        if spec[0] == 'PATH':
            return count == 1
        if rt.collection_array_node_type(schema, count) is not None or rt.joint_axis_access(schema, count):
            return True
        if ending and rt.array_prefix_type(schema, count) is not None:
            return True
        try:
            rt.indexed_type(schema, count)
        except rt.KarelRuntimeError:
            return False
        return True

    def named_binding(self, key, flow):
        if key in flow.named_bindings:
            return flow.named_bindings[key]
        if self.saved_bindings is not None:
            spec = self.saved_bindings.spec(*key)
            if spec is not None:
                return _Location('variable', *key, spec=spec, root_spec=spec, saved_binding=True)
        return INITIAL_BINDING

    def retain_named_bindings(self, bindings):
        for loc in bindings:
            if loc.saved_binding:
                self.binding_storage[loc.owner, loc.root] = loc.root_spec

    def named_root_binding(self, owner, selected, path, root, flow, *, reject_missing=False):
        if flow.opaque or flow.task_order_unknown:
            return None, len(root), False
        # Exact rows win over navigation inside a root. Declared globals have
        # already been checked. Selection follows the current spelling while
        # the location keeps the original context row or allocation identity.
        removed = False
        for key in dict.fromkeys(((selected, path), (owner, path), (selected, root), (owner, root))):
            loc = self.named_binding(key, flow)
            if loc is UNKNOWN:
                return None, len(root), False
            if loc is None:
                removed = True
            elif loc is not INITIAL_BINDING:
                self.retain_named_bindings((loc,))
                return loc, len(key[1]), False
        return None, len(root), removed or reject_missing and self.saved_bindings is not None

    def saved_system_location(self, owner, selected, path, flow):
        if self.saved_bindings is None or flow.opaque or flow.task_order_unknown:
            return None, 0
        loc, consumed, _ = self.named_root_binding(owner, selected, path, path, flow)
        if loc is not None:
            return loc, consumed
        key = self.saved_bindings.system_path({owner, selected, 'SYSTEM', '*SYSTEM*', ''}, path, tick=self.tick)
        if key is None:
            return None, 0
        loc = self.named_binding(key, flow)
        if not isinstance(loc, _Location):
            return None, 0
        self.retain_named_bindings((loc,))
        return loc, len(key[1])

    def named_variable_location(self, owner, path, node, flow, conditional, *,
                                capture_node=False, reject_missing=False, named_transfer=False):
        """Distinguish a rejected selection from an unproved root or storage layout."""
        if not all(type(value) is str and value.isascii() for value in (owner, path)):
            return None, False
        owner, path = owner.upper(), path.upper()
        selected = owner or self.program
        if path.startswith('$'):
            loc, consumed = self.saved_system_location(owner, selected, path, flow)
            if loc is None:
                return None, False
        else:
            root = NAMED_GLOBAL_ROOT.match(path)
            if root is None:
                if reject_missing:
                    loc, _, rejected = self.named_root_binding(owner, selected, path, path, flow, reject_missing=True)
                    return loc, rejected
                return None, False
            root_name = root[0]
            loc = self.global_slot(root_name, node, program=selected, named_transfer=named_transfer)
            consumed = root.end()
            if loc is None:
                plan = self.binding_plan(selected)
                if plan is not None and (plan.get('status') != 'available' or root_name in plan.get('types', {})):
                    return None, False
                loc, consumed, rejected = self.named_root_binding(owner, selected, path, root_name, flow,
                                                                  reject_missing=reject_missing)
                if loc is None:
                    return None, rejected
        rest = path[consumed:]
        while rest and loc:
            if loc.named_data:
                present = self.named_container_present(loc, flow)
                if present is not True:
                    return None, present is False
            step = named_path_step(rest)
            if step is None:
                return None, True
            kind, selector, consumed = step
            rest = rest[consumed:]
            if kind == 'field':
                record = loc.spec[2] if loc.spec[0] == 'PATH' else loc.spec
                if record is None:
                    return None, True
                try:
                    fields = dict(rt.record_fields(tuple_spec(record)))
                except rt.KarelRuntimeError:
                    return None, True
                if selector not in fields:
                    return None, True
                loc = self.field_child(loc, selector, node, flow)
            else:
                # Runtime treats adjacent brackets as one logical subscript.
                ending = not rest
                if not self.named_indexes_valid(loc.spec, selector, ending=ending):
                    return None, True
                for position, index in enumerate(selector, 1):
                    if loc is None:
                        return None, False
                    if loc.spec[0] == 'PATH':
                        shape_conditional = conditional and not (named_transfer and self.shared_saved_path(loc, flow))
                        count = self.known_path_count(loc, flow, shape_conditional) if index > 0 else None
                        if ((index == 0 and loc.spec[2] is None) or index > 32767
                                or count is not None and index > count):
                            return None, True
                    selected = self.index_child(loc, index, node, flow)
                    if (selected is not None and capture_node and ending and loc.spec[0] == 'PATH'
                            and position == len(selector)):
                        selected = self.borrow_path_record(loc, index, selected, flow)
                    loc = selected
        return loc, False

    def whole_path_record(self, loc):
        dimensions, path_spec = _array_dimensions(loc.root_spec)
        return bool(path_spec and path_spec[0] == 'PATH' and len(loc.parts) == len(dimensions) + 1)

    def variable_path_storage(self, loc, flow, conditional, *, named_lookup=False, archived=None, shared_layout=False):
        """Check the modeled containers required for a named PATH selection."""
        dimensions, path_spec = _array_dimensions(loc.root_spec)
        _, terminal = _array_dimensions(loc.spec)
        if not path_spec or path_spec[0] != 'PATH' or terminal[0] == 'PATH':
            return True
        depth = len(dimensions)
        whole_record = len(loc.parts) == depth + 1
        if (len(loc.parts) <= depth or flow.opaque or flow.path_shape_unknown
                or self.lost_path_reference(loc, flow)):
            return None
        path = replace(loc, parts=loc.parts[:depth], spec=path_spec, path_slot=None)
        part = loc.parts[depth]
        origin = _path_record_identity(part)
        order = flow.path_orders.get(path.key)
        inserted = False
        if order is not None and not _path_header_part(part):
            self.tick(len(order.nodes))
            if origin not in order.nodes and origin not in order.detached:
                self.tick(len(order.retired_slots))
                if origin not in order.retired_slots.values():
                    return None
            inserted = origin in (archived.inserted if archived is not None else order.inserted)
        bank_node = bool(dimensions) and not _path_header_part(part)
        record_key = (*loc.key[:3], loc.parts[:depth + 1])
        if record_key in flow.record_storage:
            current = flow.record_storage[record_key]
            if current is False:
                if bank_node:
                    return False if named_lookup else None
                return MISSING_PATH_RECORD if whole_record else False
            if current is True:
                return True
        aggregate = loc.spec[0] not in SCALARS
        changed = any((*loc.key[:3], loc.parts[:end]) in flow.changed_path_aggregates
                      for end in range(depth + 1, len(loc.parts) + aggregate))
        if changed:
            return None
        if loc.key in flow.defined and not bank_node:
            return True
        if record_key in flow.record_storage:
            return None
        if inserted:
            return True
        # Whole PATH copies can introduce missing aggregate containers. Known
        # initialized leaves prove a replacement record's complete shape.
        layout = archived if archived is not None else order
        if origin < 0 or origin == 0 and layout is not None and layout.generation:
            if whole_record:
                leaves = self.leaves(loc)
                if leaves and all(leaf.key in flow.defined for leaf in leaves):
                    return True
            return None
        if loc.kind == 'created-variable' and origin == 0:
            return True
        if loc.kind == 'local' and origin == 0 and (order is not None or self.fresh_local_path_bank(path)):
            return True
        shape_conditional = conditional and not (shared_layout and self.shared_saved_path(path, flow))
        if not self.stable_path_context(path, flow, shape_conditional):
            return None
        present = self.saved_path_count(loc.owner, loc.root, loc.root_spec, path.parts, record_index=origin,
                                        record_selectors=loc.parts[depth + 1:], require_value=aggregate,
                                        validate_record=bank_node, whole_record=whole_record)
        if present is DEFAULT_EMPTY_PATH:
            return True if origin == 0 else None
        if present is not None:
            self.path_storage[loc.owner, loc.root] = loc.root_spec
        if present is False and bank_node:
            if not named_lookup:
                return None
            # A direct write through an alias can repair the saved record.
            # A source-flow write is not enough to prove the entire record.
            record_prefix = loc.parts[:depth + 1]
            self.tick(len(flow.maybe))
            if any(key[:3] == loc.key[:3] and key[3][:depth + 1] == record_prefix for key in flow.maybe):
                return None
        return present

    def variable_transfer_status(self, value):
        if value.uninitialized:
            return 12311
        if value.complete:
            return 0
        members = value.path_records if value.path_records is not None else (value.facts or {}).values()
        return 12311 if any(self.variable_transfer_status(member) == 12311 for member in members) else UNKNOWN

    def variable_path_layout(self, target, source):
        target, source = tuple_spec(target), tuple_spec(source)
        if target == source:
            return 'exact', 'exact'
        if target[0] == source[0] == 'PATH':
            return path_conversion_layout(target, source, model=True)
        return rt.path_array_conversion_layout(target, source)

    @staticmethod
    def has_path_snapshot(value):
        return (value.path_records is not None
                or bool(value.facts and all(cell.path_records is not None for cell in value.facts.values())))

    def variable_path_source_known(self, source, node, flow, conditional):
        """Validate the source topology without adding unused payload inputs."""
        if source.spec[0] == 'PATH':
            count = self.known_path_count(source, flow, conditional)
            return count is not None and self.path_snapshot_fits(tuple_spec(source.spec), count)
        cells = self.path_array_layout(source, node, flow, conditional)
        return cells is not None and all(count is not None for _, count in cells)

    def write_variable_entry(self, entry, key, node, flow):
        """Publish the offline cache entry for a successful named operation."""
        number = None
        if not (flow.opaque or flow.task_order_unknown or self.callback_depth or self.repeat_depth):
            if key in flow.variable_entries:
                number = flow.variable_entries[key]
            elif flow.next_variable_entry is not None:
                number = flow.next_variable_entry
                self.tick()
                flow.variable_entries[key] = number
                if len(flow.variable_entries) > MAX_FACTS:
                    raise _Limit('Analysis storage limit reached')
                flow.next_variable_entry = number + 1
        if number is None:
            # A branch-dependent key could have just allocated another number.
            flow.next_variable_entry = None
        self.write(entry, _Value(number if number is not None else UNKNOWN, spec=['INTEGER']), flow, node)

    def publish_variable_result(self, entry, status, result, key, node, flow):
        self.write_variable_entry(entry, key, node, flow)
        value = result if isinstance(result, _Value) else _Value(result, spec=['INTEGER'])
        self.write(status, value, flow, node)

    def variable_queue_copy(self, target, source, entry, status, node, flow, *, entry_key):
        if source is None:
            return False
        try:
            captured = self.capture_named_queue(source, node, flow) if isinstance(source, _Location) else source
            if tuple_spec(target.spec) != tuple_spec(captured.spec):
                self.write(status, _Value(3, spec=['INTEGER']), flow, node)
                return True
            self.capture_named_queue(target, node, flow)
        except _TaskOrderUnknown:
            return False
        self.publish_task_queue_value(target, captured, flow)
        result = 0
        if any(queue is None for _, queue in captured.cells):
            result = 12311
        elif any(isinstance(queue, _JoinedQueue) and queue.may_be_uninitialized for _, queue in captured.cells):
            result = _Value(spec=['INTEGER'], scalar_choices=(0, 12311))
        self.publish_variable_result(entry, status, result, entry_key, node, flow)
        return True

    def variable_path_copy(self, target, value, entry, status, node, flow, conditional, *, layout, entry_key):
        """Follow a whole PATH or bank transfer using its captured data."""
        if not self.can_publish_path(target, flow, conditional):
            return False
        target_spec = tuple_spec(target.spec)
        conversion = layout if target_spec != tuple_spec(value.spec) else None
        if conversion is not None and 'kinematic' in conversion:
            self.context('robot', None)
            if self.saved_bindings is not None and self.saved_bindings.robot is None:
                self.write(status, _Value(3, spec=['INTEGER']), flow, node)
                return True

        if target.spec[0] == 'PATH':
            count = self.known_path_count(target, flow, conditional)
            if count is None or not self.path_snapshot_fits(target_spec, count):
                return False
            value = self.convert_path_value(target.spec, value, node, flow)
            if flow.stopped and not flow.opaque:
                return True
            if value.path_records is None:
                return False
            complete_header = target.spec[2] is not None and value.path_records[0].complete
            history = self.replaced_path_borrows(target, flow, conditional, keep_header=True,
                                                 complete_header=complete_header)
            if history is None:
                return False
            self.publish_path_records(target, value.path_records, node, flow, keep_header=True, history=history)
        else:
            layout = self.path_array_layout(target, node, flow, conditional)
            if layout is None or any(count is None for _, count in layout):
                return False
            if conversion is not None:
                value = self.convert_path_array_cells(target.spec, value, conversion, node, flow)
                if flow.stopped and not flow.opaque:
                    return True
            if not self.publish_path_array_value(target, value, node, flow, conditional, layout=layout):
                return False

        self.publish_variable_result(entry, status, self.variable_transfer_status(value), entry_key, node, flow)
        return True

    def ordinary_variable_output(self, loc, node, *, alias=False):
        if loc.kind not in ('variable', 'local', 'created-variable') or not loc.root_spec:
            return False
        current = replace(loc, parts=(), spec=loc.root_spec)
        for kind, key in loc.parts:
            if (current.spec[0] == 'CONFIG'
                    or current.spec[0] == 'POSITION' and key in rt.POSITION_READ_ONLY_FIELDS
                    or alias and current.spec[0] in rt.ASSOCIATION_TYPES):
                return False
            current = self.child(current, kind, key, node)
            if current is None:
                return False
        return True

    def variable_array_locations(self, loc, count, node):
        for address in array_prefix_addresses(loc.spec, count):
            self.tick()
            current = loc
            for kind, index in address:
                current = self.child(current, kind, index, node)
            yield current

    def variable_array_source(self, loc, count, node, flow, conditional):
        for cell in self.variable_array_locations(loc, count, node):
            yield self.read(cell, node, flow, conditional, partial=True, raw_scalar=True)

    def read_variable_data(self, loc, node, flow, conditional, storage=None):
        value = self.read(loc, node, flow, conditional, partial=True, raw_scalar=True)
        if storage is MISSING_PATH_RECORD or flow.record_storage.get(loc.key) is False:
            return _Value(complete=False, spec=loc.spec, uninitialized=True, whole_record_missing=True)
        return value

    def capture_variable_operand(self, expression, flow, conditional):
        while expression['kind'] == 'group':
            expression = expression['args'][0]
        kind = expression['kind']
        robot_value = kind == 'field' and self.robot_table_path(expression)[0]['kind'] == 'system_pose'
        if kind in ('name', 'field', 'index') and not robot_value and not self.selects_routine_result(expression):
            location = self.locate(expression, flow, conditional)
            if location is not None:
                return self.capture_variable_storage(location, expression, flow, conditional)
            if kind != 'name':
                self.unresolved_at('selection', 'Computed or dynamic data read is unresolved', expression)
                return _VariableSource(_Value(complete=False))
        value = self.expr(expression, flow, conditional, partial=True, raw_scalar=True)
        return self.variable_expression_source(value, expression)

    @staticmethod
    def variable_expression_source(value, expression):
        if isinstance(value, _TaskQueueValue):
            return _VariableSource(_Value(spec=value.spec), queue=value)
        while expression['kind'] == 'group':
            expression = expression['args'][0]
        if value.spec is None and expression['kind'] in ('literal', 'real_literal', 'unary', 'binary'):
            schemas = {bool: ['BOOLEAN'], int: ['INTEGER'], float: ['REAL'], str: ['STRING', 254]}
            value = replace(value, spec=schemas.get(type(value.constant)))
        return _VariableSource(value)

    def capture_variable_storage(self, location, expression, flow, conditional):
        if queue_task_storage(location.spec):
            snapshot = None
            if not (flow.opaque or flow.task_order_unknown):
                try:
                    snapshot = self.capture_named_queue(location, expression, flow)
                except _TaskOrderUnknown:
                    pass
            return _VariableSource(_Value(spec=location.spec), queue=snapshot)
        whole_record = self.whole_path_record(location)
        storage = self.variable_path_storage(location, flow, conditional)
        if storage is False:
            self.unresolved_at('path-topology', 'SET_VAR operand has missing PATH storage: '+location.path, expression)
            flow.stopped = True
            return _VariableSource(_Value(complete=False))
        if storage is None and (not whole_record or flow.record_storage.get(location.key) is False):
            self.unresolved_at('path-topology', 'SET_VAR operand requires proven PATH storage: '+location.path, expression)
            value = self.read(location, expression, flow, conditional, partial=True, raw_scalar=True)
            return _VariableSource(replace(value, spec=None))
        _, element = _array_dimensions(location.spec)
        if (location.spec[0] == 'ARRAY' and location.kind in ('variable', 'local', 'created-variable')
                and element[0] in (*SCALARS, *rt.RECORD_TYPES, 'JOINTPOS')):
            return _VariableSource(_Value(spec=location.spec), array=(location, flow.copy()))
        value = self.read_variable_data(location, expression, flow, conditional, storage)
        shaped = whole_record and storage is True or flow.record_storage.get(location.key) is True
        return _VariableSource(value, shaped_record=shaped)

    def clear_record_destination(self, loc, flow, conditional):
        """Give a cleared PATH slot a new record identity if old fields are still borrowed."""
        frames = (*self.frames, *(frame for handlers in flow.handlers.values()
                                 for handler in handlers for frame in handler.frames))
        references = (*self.pending_references, *(ref for frame in frames for ref in frame['references']))
        self.tick(len(references))
        if any(ref is None for ref in references):
            return None
        if not any(len(ref.parts) > len(loc.parts) and self.path_contains_reference(loc, ref) for ref in references):
            return loc
        if not self.whole_path_record(loc) or self.variable_path_storage(loc, flow, conditional) is not True:
            return None

        dimensions, path_spec = _array_dimensions(loc.root_spec)
        depth = len(dimensions)
        path = replace(loc, parts=loc.parts[:depth], spec=path_spec, path_slot=None)
        order = flow.path_orders.get(path.key)
        if order is None:
            count = self.known_path_count(path, flow, conditional)
            if count is None:
                return None
            self.tick(count)
            order = _PathOrder(tuple(range(1, count + 1)))
        old = _path_record_identity(loc.parts[depth])
        header = _path_header_part(loc.parts[depth])
        slot = loc.path_slot
        self.serial += 1
        replacement = -self.serial
        if slot is not None and slot.key in order.retired_slots:
            if order.retired_slots[slot.key] != old:
                return None
            self.tick(len(order.retired_slots))
            order = replace(order, retired_slots=order.retired_slots | {slot.key: replacement})
        elif header and old == order.header_origin:
            order = replace(order, header=self.serial)
        elif not header and old in order.nodes:
            self.tick(len(order.nodes))
            order = replace(order, nodes=tuple(replacement if item == old else item for item in order.nodes))
        else:
            return None
        self.tick(len(order.detached))
        flow.path_orders[path.key] = replace(order, detached=order.detached | {old})
        part = ('created-header' if header else 'created-node', self.serial)
        return replace(loc, parts=(*path.parts, part))

    def variable_data_copy(self, target, value, entry, status, policy, node, flow, conditional, *, entry_key,
                           prefix=None, source_array_storage=False, shaped_source_record=False):
        if policy == 'rejected':
            self.write(status, _Value(3, spec=['INTEGER']), flow, node)
            return
        modeled = policy == 'model'
        if modeled:
            self.context('robot', None)
            if self.saved_bindings is not None and self.saved_bindings.robot is None:
                self.write(status, _Value(3, spec=['INTEGER']), flow, node)
                return
        if prefix is None:
            pairs = ((target, value),)
        else:
            count, values = prefix
            pairs = zip(self.variable_array_locations(target, count, node), values, strict=True)
        if modeled:
            converted_batch = self.model_variable_data_copy(tuple(pairs), prefix is not None, entry, status, node, flow)
            if converted_batch is None:
                return
            prepared, result = converted_batch
        else:
            prepared = self.convert_variable_pairs(pairs, node, flow)
            if prepared is None:
                return
        if target.spec[0] == 'ARRAY' and not source_array_storage:
            _, terminal = _array_dimensions(target.root_spec)
            if terminal and terminal[0] == 'PATH' and any(not converted.complete for _, converted in prepared):
                self.unresolved_at('path-topology', 'Variable ARRAY source may replace PATH storage with a missing value', node)
                flow.next_variable_entry = None
                self.write(target, _Value(complete=False), flow, node, definite=False)
                self.write(entry, _Value(), flow, node, definite=False)
                self.write(status, _Value(), flow, node)
                return
        codes = []
        for destination, converted in prepared:
            if converted.whole_record_missing:
                destination = self.clear_record_destination(destination, flow, conditional)
                if destination is None:
                    self.unresolved_at('path-topology', 'Clearing a record may detach captured field references', node)
                    self.opaque(flow)
                    return
            self.write(destination, converted, flow, node, shaped_record=shaped_source_record)
            if not modeled:
                codes.append(self.variable_transfer_status(converted))
        if not modeled:
            result = 12311 if 12311 in codes else 0 if all(code == 0 for code in codes) else UNKNOWN
        self.publish_variable_result(entry, status, result, entry_key, node, flow)

    def convert_variable_pairs(self, pairs, node, flow):
        prepared = []
        try:
            for destination, source in pairs:
                if source.whole_record_missing:
                    # An admitted record conversion preserves the whole marker.
                    converted = _Value(complete=False, spec=destination.spec, uninitialized=True,
                                       whole_record_missing=True)
                else:
                    converted, unproven = convert_value_facts(destination.spec, source, tick=self.tick)
                    if unproven:
                        self.unresolved_at('conversion-value', 'Variable conversion requires complete source data', node)
                prepared.append((destination, converted))
        except rt.KarelRuntimeError as error:
            self.unresolved_at('variable-conversion', str(error), node)
            flow.stopped = True
            return None
        return prepared

    def model_variable_data_copy(self, pairs, prefix, entry, status, node, flow):
        operation = node['value']+' conversion'
        try:
            robot = self.selected_robot_for_discovery(operation, node, flow)
            values, result = evaluate_model_variables(
                robot, [(destination.spec, source) for destination, source in pairs], node.get('line'), self.tick,
                prefix=prefix, operation=operation,
            )
        except RobotFactsUnavailable as error:
            self.unresolved_at('variable-model', str(error), node)
            flow.next_variable_entry = None
            for destination, _ in pairs:
                self.write(destination, _Value(complete=False, spec=destination.spec), flow, node, definite=False)
            self.write(entry, _Value(), flow, node, definite=False)
            self.write(status, _Value(), flow, node)
            return None
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('variable-model', str(error), node)
            flow.stopped = True
            return None
        if result == 3:
            self.write(status, _Value(result, spec=['INTEGER']), flow, node)
            return None
        return [(pair[0], value) for pair, value in zip(pairs, values, strict=True)], result

    def variable_target_overlap(self, target, outputs, flow, conditional):
        """Compare captured scalar outputs with the receiver's live storage."""
        if target is None or any(output is None for output in outputs) or flow.opaque:
            return None
        dimensions, terminal = _array_dimensions(target.spec)
        depth = len(target.parts) + len(dimensions)
        unknown = False
        for output in outputs:
            if not self.path_contains_reference(target, output):
                continue
            if terminal[0] != 'PATH' or target.key == output.key:
                return True
            cell = replace(target, parts=output.parts[:depth], spec=terminal)
            overlap = self.path_service_overlap(cell, output, flow, conditional)
            if overlap is True:
                return True
            unknown |= overlap is None
        return None if unknown else False

    def can_lookup_robot_variable(self, owner, path, flow):
        if (not all(type(item) is str and item.isascii() for item in (owner, path))
                or owner.upper() not in ('', 'SYSTEM', '*SYSTEM*')
                or not path.upper().startswith(('$MNUFRAME', '$MNUTOOL', '$GROUP['))
                or flow.opaque or flow.task_order_unknown):
            return False
        owners = {owner.upper() or self.program, 'SYSTEM', '*SYSTEM*', ''}
        path = path.upper()
        # An explicit row or longer binding prefix outranks the robot endpoint.
        # The caller already tried resolution, so a remaining potential shadow
        # means the binding or its descendant storage could not be proven.
        if self.saved_bindings is not None and self.saved_bindings.system_path(owners, path, tick=self.tick) is not None:
            return False
        self.tick(len(flow.named_bindings))
        return not any(program in owners and root_member(path, root) and binding is not None
                       for (program, root), binding in flow.named_bindings.items())

    def robot_variable_transfer(self, owner, path, target, source, entry, status, node, flow):
        getting = node['value'] == 'GET_VAR'
        address = _parse_system_variable_path(path.upper())
        robot = None
        line = node.get('line')

        def model_robot():
            return self.selected_robot_for_discovery(node['value'], node, flow)

        try:
            if address is None:
                result, value = 1, None
            else:
                group = address[1]
                try:
                    robot = self.query_robot_group(node['value'], group, node, flow)
                except rt.KarelRuntimeError:
                    result, value = 1, None
                else:
                    result, value = transfer_robot_variable(
                        flow.robot_tables, robot, address, getting=getting,
                        target_spec=target.spec if getting else None, source=source,
                        model_robot=model_robot, line=line, tick=self.tick,
                    )
        except RobotFactsUnavailable as error:
            self.unresolved_at('robot-tables', str(error), node)
            if not getting:
                flow.robot_tables.invalidate_named(robot, address)
            flow.next_variable_entry = None
            self.write(entry, _Value(), flow, node, definite=False)
            if getting:
                self.write(target, _Value(complete=False, spec=target.spec), flow, node, definite=False)
            self.write(status, _Value(), flow, node)
            return
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('robot-tables', str(error), node)
            flow.stopped = True
            return

        if result in (0, 12311):
            if getting:
                self.write(target, value, flow, node)
            self.publish_variable_result(entry, status, result, (owner.upper() or self.program, path.upper()), node, flow)
        else:
            self.write(status, _Value(result, spec=['INTEGER']), flow, node)

    def variable_call(self, node, flow, conditional):
        name = node['value']
        args = node['args']
        with self.capture_operands() as pending:
            entry = self.locate(args[0], flow, conditional)
            pending.append(entry)
            if flow.stopped and not flow.opaque:
                return _Value(complete=False)
            owner = self.expr(args[1], flow, conditional, argument_path_edits=entry is not None)
            if flow.stopped and not flow.opaque:
                return _Value(complete=False)
            path = self.expr(args[2], flow, conditional, argument_path_edits=entry is not None)
            if flow.stopped and not flow.opaque:
                return _Value(complete=False)
            getting = name == 'GET_VAR'
            target = self.locate(args[3], flow, conditional, capture_node=True) if getting else None
            receiver = self.resolve_path_slot(target, args[3], flow) if target is not None else None
            target_storage = self.variable_path_storage(receiver, flow, conditional) if receiver is not None else None
            if target_storage is False:
                self.unresolved_at('path-topology', 'GET_VAR receiver has missing PATH storage: '+receiver.path, node)
                flow.stopped = True
                return _Value(complete=False)
            if getting:
                pending.append(target)
            source = None if getting else self.capture_variable_operand(args[3], flow, conditional)
            if flow.stopped and not flow.opaque:
                return _Value(complete=False)
            status = self.locate(args[4], flow, conditional,
                                 selector_path_edits=receiver is not None if getting else source.value.spec is not None)
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        return self.apply_captured_variable_transfer(
            node, flow, conditional, owner=owner, path=path, entry=entry, status=status,
            target=target, target_storage=target_storage, source=source,
        )

    def apply_captured_variable_transfer(self, node, flow, conditional, *, owner, path, entry, status,
                                         target, target_storage, source, staged=False):
        def transfer(case, branch, possible):
            program, name = case
            if staged and not all(type(text) is str and text.isascii() for text in case):
                raise _TaskOrderUnknown()
            result = self.apply_variable_transfer(
                node, branch, possible, owner=program, path=name, entry=entry, status=status,
                target=target, target_storage=target_storage, source=source,
            )
            if staged and (branch.opaque or branch.stopped or branch.task_order_unknown):
                raise _TaskOrderUnknown()
            return result

        cases = operand_cases((owner, path), (0, 1)) if self.teach_stable(flow) else ()
        if not cases:
            return transfer((owner.constant, path.constant), flow, conditional)
        self.apply_service_cases(flow, cases, lambda case, branch: transfer(case, branch, True), merge_queues=True)
        return _Value()

    def apply_variable_transfer(self, node, flow, conditional, *, owner, path, entry, status, target, target_storage, source):
        name, args = node['value'], node['args']
        getting = name == 'GET_VAR'
        value = source.value if source is not None else None
        captured_array = source.array if source is not None else None
        shaped_source_record = source.shaped_record if source is not None else False
        outputs = entry, status
        if entry is not None and status is not None and entry.key == status.key and not flow.opaque:
            return self.reject_service_overlap(node, flow)
        if target is not None and target.path_slot is not None:
            target = self.resolve_path_slot(target, node, flow)
            if target is None:
                target_storage = None
        # GET_VAR's receiver participates in the service output check,
        # before lookup. SET_VAR checks the named destination after lookup.
        overlap = self.variable_target_overlap(target, outputs, flow, conditional) if getting else None
        if overlap is True:
            return self.reject_service_overlap(node, flow)
        selected_owner = (owner.upper() or self.program) if type(owner) is str else None
        synchronized_transfer = self.checked_child_segment or self.track_tasks and selected_owner in flow.requested_tasks
        named, rejected = self.named_variable_location(
            owner, path, node, flow, conditional, named_transfer=synchronized_transfer,
        )
        if synchronized_transfer and not rejected:
            shared = self.shared_named_storage()
            if named is None or not (shared.shares_cell(named.key) or named.key in shared.aggregates):
                raise _TaskOrderUnknown()
        named_storage = (self.variable_path_storage(named, flow, conditional, named_lookup=True,
                                                     shared_layout=synchronized_transfer)
                         if named is not None else None)
        if (rejected or named_storage is False) and status is not None and not flow.opaque:
            self.write(status, _Value(1, spec=['INTEGER']), flow, node)
            return _Value()
        if (named is None and not rejected and self.can_lookup_robot_variable(owner, path, flow)
                and all(loc is not None and self.ordinary_variable_output(loc, node) for loc in outputs)
                and (not getting or overlap is False and target is not None
                     and target_storage is True and self.ordinary_variable_output(target, node))):
            self.robot_variable_transfer(owner, path, target, value, entry, status, node, flow)
            return _Value()
        destination = target if getting else named
        if not getting:
            overlap = self.variable_target_overlap(destination, outputs, flow, conditional)
            if overlap is True:
                return self.reject_service_overlap(node, flow, 'SET_VAR target overlaps entry/status')
        # The runtime uses the requested spelling, even for linked aliases
        # and equivalent PATH or ARRAY subscript spellings.
        entry_key = (owner.upper() or self.program, path.upper()) if named is not None else None
        source_spec = (named.spec if named is not None else None) if getting else value.spec
        if source_spec and destination is not None:
            target_spec = destination.spec
            if queue_task_storage(source_spec) and queue_task_storage(target_spec):
                queue_source = named if getting else source.queue
                if (overlap is False and not (flow.opaque or flow.task_order_unknown)
                        and (not conditional or self.checked_entry_segment or self.checked_child_segment)
                        and self.variable_queue_copy(destination, queue_source, entry, status, node, flow,
                                                     entry_key=entry_key)):
                    return _Value()
                self.unresolved_at('queue-topology', name+' queue source or receiver effects require review', node)
                self.opaque(flow)
                return _Value()
            source_path = source_spec[0] == 'PATH' or _path_array_cell_type(source_spec)
            target_path = target_spec[0] == 'PATH' or _path_array_cell_type(target_spec)
            ordinary = target_spec if source_path else source_spec
            if (source_path or target_path) and (
                    source_path and target_path or variable_transfer_policy(ordinary, ordinary) is not None):
                layout = self.variable_path_layout(target_spec, source_spec) if source_path and target_path else None
                if synchronized_transfer and layout is not None and 'kinematic' in layout:
                    raise _TaskOrderUnknown()
                if getting and layout is None:
                    captured = (self.variable_path_source_known(named, node, flow, conditional) if source_path
                                else named_storage in (True, MISSING_PATH_RECORD))
                else:
                    if getting:
                        value = self.read(named, node, flow, conditional, partial=True)
                    captured = not source_path or self.has_path_snapshot(value)
                if overlap is False and captured:
                    if layout is None:
                        self.write(status, _Value(3, spec=['INTEGER']), flow, node)
                        return _Value()
                    if self.variable_path_copy(destination, value, entry, status, node, flow, conditional,
                                               layout=layout, entry_key=entry_key):
                        return _Value()
                self.unresolved_at('path-topology', name+' PATH source or receiver effects require review', node)
                self.opaque(flow)
                return _Value()

        destination_storage = named_storage if not getting else target_storage
        if getting and target_storage in (True, MISSING_PATH_RECORD):
            destination_storage = self.variable_path_storage(target, flow, conditional)
        if (named is not None and destination is not None and source_spec and not flow.opaque
                and overlap is False and named_storage in (True, MISSING_PATH_RECORD)
                and destination_storage in (True, MISSING_PATH_RECORD)
                and self.ordinary_variable_output(destination, node)):
            policy = variable_transfer_policy(destination.spec, source_spec)
            if policy == 'model' and synchronized_transfer:
                raise _TaskOrderUnknown()
            if policy is not None:
                capture, captured_flow = (named, flow) if getting else captured_array or (None, None)
                count = (variable_array_prefix_size(destination.spec, source_spec, include_equal=policy == 'model')
                         if policy in ('data', 'model') else None)
                prefix = None
                if count is not None:
                    values = (self.variable_array_source(capture, count, args[3] if not getting else node,
                                                         captured_flow, conditional) if capture is not None
                              else array_prefix_values(value, count, tick=self.tick))
                    prefix = count, values
                elif capture is not None and policy != 'rejected':
                    value = self.read_variable_data(capture, args[3] if not getting else node, captured_flow,
                                                    conditional, named_storage if getting else None)
                source_array_storage = False
                if capture is not None:
                    _, source_root = _array_dimensions(capture.root_spec)
                    source_array_storage = source_root and source_root[0] == 'PATH'
                if getting:
                    shaped_source_record = (self.whole_path_record(named) and named_storage is True
                                            or flow.record_storage.get(named.key) is True)
                self.variable_data_copy(destination, value, entry, status, policy, node, flow, conditional,
                                        entry_key=entry_key, prefix=prefix,
                                        source_array_storage=source_array_storage,
                                        shaped_source_record=shaped_source_record)
                return _Value()

        # An unresolved named transfer may allocate a new entry on success.
        flow.next_variable_entry = None
        if captured_array is not None:
            capture, captured_flow = captured_array
            self.read(capture, args[3], captured_flow, conditional, partial=True, raw_scalar=True)
        complete = False
        if named is not None:
            if named_storage is None:
                self.unresolved_at('path-topology', name+' requires proven PATH storage for '+named.path, node)
            if getting:
                leaves = self.leaves(named)
                complete = leaves is not None and all(leaf.key in flow.defined for leaf in leaves)
                self.read(named, node, flow, conditional)
            else:
                self.write(named, _Value(complete=False), flow, node, definite=False)
        else:
            self.unresolved_at('variable-path', 'GET_VAR/SET_VAR requires a known static data path', node)
            if not getting:
                flow.path_shape_unknown = True
                if type(path) is not str or path.startswith('$'):
                    flow.robot_tables.invalidate_all()
                self.lose_task_order(flow)
        self.write(entry, _Value(), flow, node, definite=False)
        if getting:
            if target is not None and destination_storage is not True:
                self.unresolved_at('path-topology', 'GET_VAR requires proven PATH receiver storage for '+target.path, node)
            self.write(target, _Value(complete=complete), flow, node, definite=False)
        self.write(status, _Value(), flow, node)
        return _Value()

    def binding_plan(self, owner):
        return self.plan if owner == self.program else (self.linked_plans or {}).get(owner)

    def active_named_bindings(self, owner, flow, *, roots=()):
        paths = set(self.saved_bindings.paths(owner))
        paths.update(path for program, path in flow.named_bindings if program == owner)
        self.tick(len(paths) + len(flow.named_bindings))
        bindings = {}
        for path in paths:
            if roots and not any(root_member(path, root) for root in roots):
                continue
            loc = self.named_binding((owner, path), flow)
            if loc is UNKNOWN:
                return None
            if loc is not None and loc is not INITIAL_BINDING:
                bindings[path] = loc
        return bindings

    def creation_outcome(self, values, flow):
        owner, root, type_owner, text, group, inner, middle, outer, pool = values
        if (flow.opaque or flow.task_order_unknown or self.callback_depth or self.repeat_depth
                or any(type(name) is not str or not name.isascii() for name in (owner, root, type_owner))):
            return None
        owner = normalized_name(owner, self.program)
        root = normalized_name(root)
        type_owner = normalized_name(type_owner, self.program)
        if None in (owner, root, type_owner):
            return 2
        key = owner, root
        owner_plan = self.binding_plan(owner)
        if owner_plan is not None:
            if owner_plan.get('status') != 'available':
                return None
            if root in owner_plan.get('types', {}):
                return 3
        if self.saved_bindings is None:
            return None
        conflicts = self.active_named_bindings(owner, flow, roots=(root,))
        if conflicts is None:
            return None
        if conflicts:
            self.retain_named_bindings(conflicts.values())
            return 3
        if pool is UNKNOWN:
            return None
        if type(pool) is not int or pool not in (-1, 0):
            return 2
        if any(value is UNKNOWN for value in (text, group, inner, middle, outer)):
            return None
        type_plan = self.binding_plan(type_owner)
        aliases = type_plan.get('variable_types', {}) if type_plan and type_plan.get('status') == 'available' else None
        with rt._numeric_scope('pythonic'):
            try:
                schema = creation_type(text, group, (inner, middle, outer), aliases)
            except rt.KarelRuntimeError:
                return None
            if schema is UNKNOWN_CREATION_TYPE:
                return None
            if schema is None:
                return 5
            cost = creation_cost(schema)
        units = flow.allocated_variable_units
        if units is None or flow.handlers:
            return None
        reserved, bindings = self.saved_bindings.reservation()
        self.binding_storage.update(bindings)
        if reserved + units + cost > MAX_LEAVES:
            return 6
        flow.allocated_variable_units = units + cost
        number = flow.creation_counts.get(key, 0) + 1
        flow.creation_counts[key] = number
        spec = list_spec(schema)
        flow.named_bindings[key] = _Location('created-variable', *key, spec=spec, root_spec=spec,
                                              creation_number=number)
        if len(flow.named_bindings) > MAX_FACTS:
            raise _Limit('Analysis storage limit reached')
        return 0

    def create_variable(self, node, flow, conditional):
        args = node['args']
        with self.capture_operands() as pending:
            values = []
            for arg in args[:8]:
                values.append(self.expr(arg, flow, conditional).constant)
                if flow.stopped and not flow.opaque:
                    return _Value(complete=False)
            status = self.locate(args[8], flow, conditional, capture_node=True, selector_path_edits=True)
            if flow.stopped and not flow.opaque:
                return _Value(complete=False)
            pending.append(status)
            pool = self.expr(args[9], flow, conditional, argument_path_edits=status is not None).constant if len(args) == 10 else 0
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        status = self.resolve_path_slot(status, node, flow) if status is not None else None
        result = self.creation_outcome([*values, pool], flow) if status is not None else None
        if result is None:
            self.unresolved_at('variable-creation', 'CREATE_VAR name, schema, capacity or execution order requires review', node)
            self.opaque(flow)
        else:
            self.write(status, _Value(result, spec=['INTEGER']), flow, node)
        return _Value()

    def rename_outcome(self, operation, values, flow):
        if (flow.opaque or flow.task_order_unknown or self.callback_depth or self.repeat_depth
                or any(type(name) is not str or not name.isascii() for name in values)):
            return None
        names = rename_names(values, self.program)
        if None in names:
            return 2
        if self.saved_bindings is None:
            return None
        namespaces = {}
        if operation == 'RENAME_VAR':
            owner, old, new = names
            plan = self.binding_plan(owner)
            if plan is not None and plan.get('status') != 'available':
                return None
            namespaces[owner] = self.active_named_bindings(owner, flow, roots=(old, new))
        else:
            for owner in dict.fromkeys(names):
                namespaces[owner] = self.active_named_bindings(owner, flow)
        if any(bindings is None for bindings in namespaces.values()):
            return None
        status, changes = rename_plan(
            operation, names, namespaces.__getitem__,
            lambda owner: (self.binding_plan(owner) or {}).get('types', {}),
            lambda owner: self.binding_plan(owner) is not None,
        )
        for bindings in namespaces.values():
            self.retain_named_bindings(bindings.values())
        if not changes:
            return status
        if flow.handlers:
            return None
        for old, new in changes.items():
            flow.named_bindings[old] = None
            flow.named_bindings[new] = namespaces[old[0]][old[1]]
        if len(flow.named_bindings) > MAX_FACTS:
            raise _Limit('Analysis storage limit reached')
        self.rename_variable_entries(operation, names, flow)
        return status

    def rename_variable_entries(self, operation, names, flow):
        self.tick(len(flow.variable_entries))
        entries = {}
        for key, number in flow.variable_entries.items():
            moved = renamed_key(operation, names, key)
            if moved in entries and entries[moved] != number:
                number = None
                flow.next_variable_entry = None
            entries[moved] = number
        flow.variable_entries = entries

    def rename_variable(self, node, flow, conditional):
        args = node['args']
        values = []
        for arg in args[:-1]:
            values.append(self.expr(arg, flow, conditional).constant)
            if flow.stopped and not flow.opaque:
                return _Value(complete=False)
        status = self.locate(args[-1], flow, conditional, capture_node=True, selector_path_edits=True)
        if flow.stopped and not flow.opaque:
            return _Value(complete=False)
        status = self.resolve_path_slot(status, node, flow) if status is not None else None
        result = self.rename_outcome(node['value'], values, flow) if status is not None else None
        if result is None:
            self.unresolved_at('variable-rename', node['value']+' names, bindings or execution order require review', node)
            self.opaque(flow)
        else:
            self.write(status, _Value(result, spec=['INTEGER']), flow, node)
        return _Value()

    def catalog_rows(self, options, flow):
        """Collect visible metadata while preserving saved input provenance."""
        if self.saved_bindings is None:
            return None
        program, pattern, kind, _, _ = options
        programs = self.linked_plans if self.linked_plans is not None else {self.program: self.plan}
        initial = self.saved_bindings.namespace_paths()
        keys = set(flow.named_bindings)
        keys.update((owner, path) for owner, paths in initial.items() for path in paths)
        scan_limit = len(keys) + sum(1 + len(plan.get('types', {})) for plan in programs.values())
        if scan_limit > CATALOG_SCAN_LIMIT:
            return None
        self.tick(scan_limit)
        declared = {}
        for owner, plan in programs.items():
            if not fnmatchcase(owner, program):
                continue
            if plan.get('status') != 'available':
                return None
            declared.update({(owner, name): tuple_spec(spec) for name, spec in plan['types'].items()})
        rows = declared.copy()
        retained = []
        for owner, path in keys:
            key = catalog_key(self.program, owner, path)
            if key is None or key in declared or not fnmatchcase(key[0], program):
                continue
            loc = self.named_binding((owner, path), flow)
            if loc is UNKNOWN:
                return None
            if loc is INITIAL_BINDING or loc is None:
                continue
            spec = tuple_spec(loc.spec)
            previous = rows.setdefault(key, spec)
            if (kind and fnmatchcase(key[1], pattern)
                    and catalog_type_matches(previous, kind) != catalog_type_matches(spec, kind)):
                # Both a blank owner and the current owner can canonicalize to
                # the same root. Name changes may obscure their storage order.
                return None
            retained.append(loc)
        self.retain_named_bindings(retained)
        return sorted(rows.items()), program in programs

    def catalog_array_value(self, target, values):
        self.tick(len(values))
        element = target.spec[2]
        facts = {(('index', index),): _Value(value, spec=element)
                 for index, value in enumerate(values, 1)}
        return _Value(spec=target.spec, facts=facts)

    def catalog_buffer(self, loc):
        dims, leaf = _array_dimensions(loc.spec)
        if (len(dims) == 1 and type(dims[0]) is int and 1 <= dims[0] <= MAX_FACTS
                and leaf[0] == 'STRING' and type(leaf[1]) is int):
            return dims[0], leaf[1]
        return None

    def catalog_page_outputs(self, names, capacity, text):
        values = text + [''] * (capacity - len(text))
        return self.catalog_array_value(names, values), _Value(len(text), spec=['INTEGER']), _Value(0, spec=['INTEGER'])

    def variable_list_values(self, known, output, flow):
        owner, pattern, kind, skip, form = known
        if (not all(type(value) is str and value.isascii() for value in (owner, pattern))
                or not all(type(value) is int for value in (kind, skip, form))):
            return None
        options = effective_list_options(self.program, owner, pattern, kind, skip, form)
        if options is None:
            return (None, None, _Value(2, spec=['INTEGER']))
        names = output[0]
        buffer = self.catalog_buffer(names)
        if buffer is None:
            return None
        catalog = self.catalog_rows(options, flow)
        if catalog is None:
            return None
        rows, known_program = catalog
        capacity, width = buffer
        status, text = variable_list_page(rows, options, capacity, width, known_program=known_program)
        if status:
            return (None, None, _Value(status, spec=['INTEGER']))
        return self.catalog_page_outputs(names, capacity, text)

    def inspected_missing(self, loc, node, flow, conditional):
        """Inspect availability without turning the payload into an input."""
        self.tick()
        if self.lost_path_reference(loc, flow):
            return UNKNOWN
        if flow.record_storage.get(loc.key) is False:
            return True
        if loc.spec[0] == 'PATH':
            count = self.known_path_count(loc, flow, conditional)
            if count is None:
                return UNKNOWN
            records = range(0 if loc.spec[2] is not None else 1, count + 1)
            flags = (self.inspected_missing_child(self.index_child(loc, index, node, flow),
                                                  node, flow, conditional) for index in records)
        elif _path_array_cell_type(loc.spec):
            count = _array_dimensions(loc.spec)[0][0]
            if type(count) is not int or not 1 <= count <= MAX_FACTS:
                return UNKNOWN
            flags = (self.inspected_missing(self.child(loc, 'index', index, node), node, flow, conditional)
                     for index in range(1, count + 1))
        else:
            leaves = self.leaves(loc)
            if leaves is None:
                return UNKNOWN
            flags = (self.inspected_leaf_missing(leaf, flow) for leaf in leaves)
        uncertain = False
        for flag in flags:
            if flag is True:
                return True
            uncertain |= flag is UNKNOWN
        return UNKNOWN if uncertain else False

    def inspected_missing_child(self, loc, node, flow, conditional):
        if loc is None:
            return UNKNOWN
        storage = self.variable_path_storage(loc, flow, conditional)
        if storage is MISSING_PATH_RECORD:
            return True
        if storage is not True:
            return UNKNOWN
        return self.inspected_missing(loc, node, flow, conditional)

    def inspected_leaf_missing(self, loc, flow):
        if loc.key in flow.defined:
            return False
        if self.leaf_uninitialized(loc, flow):
            return True
        if loc.key not in flow.maybe:
            if loc.spec == ['BYTE']:
                if loc.kind in ('local', 'created-variable'):
                    return False
            elif loc.saved_binding:
                return not self.saved_bindings.leaf_initialized(loc.owner, loc.root, loc.parts)
        return UNKNOWN

    def variable_info_values(self, known, output, node, flow, conditional):
        owner, path = known
        if not all(type(value) is str and value.isascii() for value in (owner, path)):
            return None
        dims, dim_leaf = _array_dimensions(output[3].spec)
        if dims != [3] or dim_leaf != ['INTEGER']:
            return None
        loc, rejected = self.named_variable_location(owner, path, node, flow, conditional, reject_missing=True)
        if rejected:
            return (None,)*5 + (_Value(1, spec=['INTEGER']),)
        if loc is None:
            if self.can_lookup_robot_variable(owner, path, flow):
                return self.robot_variable_info(path, output, node, flow)
            return None
        storage = self.variable_path_storage(loc, flow, conditional, named_lookup=True)
        if storage is False:
            return (None,)*5 + (_Value(1, spec=['INTEGER']),)
        if storage is None:
            return None
        try:
            name, code, shape, length = describe(tuple_spec(loc.spec))
        except NotImplementedError:
            return (None,)*5 + (_Value(4, spec=['INTEGER']),)
        if any(type(size) is not int for size in shape) or type(length) is not int:
            return None
        missing = True if storage is MISSING_PATH_RECORD else self.inspected_missing(loc, node, flow, conditional)
        return self.variable_info_output(output, name, code, shape, length, missing)

    def robot_variable_info(self, path, output, node, flow):
        address = _parse_system_variable_path(path.upper())
        status, description = 1, None
        if address is not None:
            try:
                robot = self.query_robot_group('VAR_INFO', address[1], node, flow)
                status, description = inspect_robot_variable(flow.robot_tables, robot, address, node.get('line'), self.tick)
            except RobotFactsUnavailable as error:
                self.unresolved_at('robot-tables', str(error), node)
                for loc in output[:5]:
                    self.write(loc, _Value(complete=False, spec=loc.spec), flow, node, definite=False)
                status = UNKNOWN
            except rt.KarelRuntimeError:
                pass
        if description is not None:
            return self.variable_info_output(output, *description)
        return (None,) * 5 + (_Value(status, spec=['INTEGER']),)

    def variable_info_output(self, output, name, code, shape, length, missing):
        width = output[1].spec[1]
        text = name[:width] if type(width) is int else UNKNOWN
        return (_Value(missing, spec=['BOOLEAN']), _Value(text, spec=output[1].spec), _Value(code, spec=['INTEGER']),
                self.catalog_array_value(output[3], shape), _Value(length, spec=['INTEGER']),
                _Value(0, spec=['INTEGER']))

    def program_list_values(self, known, output, node, flow, conditional):
        pattern, kind, skip, form = known
        cursor = output[3] if len(output) == 4 else None
        offset = self.read(cursor, node, flow, conditional).constant if cursor is not None else 0
        if (type(pattern) is not str or not pattern.isascii()
                or not all(type(value) is int for value in (kind, skip, form, offset))):
            return None
        options = effective_program_list_options(pattern, kind, skip, form, offset)
        if options is None:
            return None, None, _Value(2, spec=['INTEGER'])
        buffer = self.catalog_buffer(output[0])
        if buffer is None or self.saved_bindings is None:
            return None
        owners = self.linked_plans if self.linked_plans is not None else (self.program,)
        bank = self.saved_bindings.teach_programs
        teach_entries = self.teach_listing_entries(bank, flow, options[0], kind) if bank is not None else ()
        if teach_entries is None:
            return None
        saved = self.saved_bindings.program_catalog()
        # The runtime scans all entries even when the pattern selects one.
        size = len(owners) * (2 if self.linked_plans is not None else 1) + len(saved) + 1
        teach_bound = self.teach_listing_bound(bank, flow) if bank is not None else 0
        if size + teach_bound > CATALOG_SCAN_LIMIT:
            return None
        self.tick(size + len(teach_entries))
        catalog = {(name, 'PC') for name in owners}
        catalog.update(saved)
        catalog.update(teach_entries)
        capacity, width = buffer
        status, text = program_list_page(catalog, options, capacity, width)
        if status:
            return None, None, _Value(status, spec=['INTEGER'])
        values = self.catalog_page_outputs(output[0], capacity, text)
        return values if cursor is None else (*values, _Value(offset+len(text), spec=['INTEGER']))

    def attached_initialization(self, plan, node, flow, conditional):
        if plan.get('status') != 'available':
            return UNKNOWN
        for root in plan['types']:
            location = self.global_slot(root, node, program=plan['program'])
            if location is None:
                continue
            if location.spec[0] == 'PATH':
                if self.known_path_count(location, flow, conditional):
                    return True
            else:
                leaves = self.leaves(location)
                if leaves is not None and any(leaf.key in flow.defined for leaf in leaves):
                    return True
        return UNKNOWN if plan['types'] else False

    def update_program_attribute(self, name, key, value, record, attached, teach_header, flow):
        if key not in PROGRAM_WRITABLE_ATTRIBUTES:
            return 2
        active_call = name == self.program or name in self.task_roots or any(
            frame['key'][0] == name for frame in self.frames
        )
        active = record.get('active', False) if record is not None else False
        if active_call or active is True:
            return 4
        if self.saved_bindings is None or name in flow.requested_tasks:
            return None
        if attached and self.saved_bindings.program_attributes is None:
            return None
        if value is not UNKNOWN:
            try:
                with rt._numeric_scope('pythonic'):
                    value = ProgramAttributes._value(key, value)
            except rt.KarelRuntimeError:
                return None
        if teach_header:
            if active is UNKNOWN:
                flow.teach.catalog.maybe_write_header(name, key, value)
            else:
                flow.teach.catalog.write_header(name, key, value)
        else:
            if active is UNKNOWN:
                previous = flow.program_attributes.get((name, key))
                value = MAYBE_ATTRIBUTE if previous is None or previous is MAYBE_ATTRIBUTE else UNKNOWN
            flow.program_attributes[name, key] = value
            if len(flow.program_attributes) > MAX_FACTS:
                raise _Limit('Analysis storage limit reached')
        return UNKNOWN if active is UNKNOWN else 0

    def program_metadata_values(self, operation, known, outputs, node, flow, conditional):
        writing = operation == 'SET_ATTR_PRG'
        payload = () if writing else (None, None)
        key = None
        if operation != 'LOAD_STATUS':
            selector = known[1]
            if type(selector) is not int:
                return None
            key = program_attribute_key(selector)
            if key is None:
                return (*payload, _Value(2, spec=['INTEGER']))

        name = known[0]
        if type(name) is not str or not name.isascii():
            return None
        name = name.upper()
        valid = re.fullmatch(r'[A-Z_][A-Z_0-9]{0,35}', name) is not None
        plan = self.binding_plan(name) if valid else None
        attached = plan is not None
        external = None
        record = None
        entry = None
        bank = getattr(self.saved_bindings, 'teach_programs', None)
        if valid and self.saved_bindings is not None:
            teach = None
            if bank is not None and not attached:
                entry = flow.teach.catalog.entry(bank, name)
                if entry is UNKNOWN:
                    return None
                if entry is not None:
                    teach = self.teach_inspection_metadata(bank, name, entry, flow)
            external = self.saved_bindings.program_attribute_record(name)
            record = merge_program_record(external, teach, attached=attached)
        known_context = self.saved_bindings is not None or not valid
        if operation == 'LOAD_STATUS':
            if attached:
                initialized = self.attached_initialization(plan, node, flow, conditional)
                return _Value(True, spec=['BOOLEAN']), _Value(initialized, spec=['BOOLEAN'])
            if known_context:
                loaded, initialized = (record.get('loaded', False), record.get('initialized', False)) if record is not None else (False, False)
                return _Value(loaded, spec=['BOOLEAN']), _Value(initialized, spec=['BOOLEAN'])
            return None

        if not attached and record is None:
            return (*payload, _Value(1, spec=['INTEGER'])) if known_context else None
        if writing:
            value = known[3] if key in PROGRAM_TEXT_ATTRIBUTES else known[2]
            teach_header = entry is not None and external is None
            status = self.update_program_attribute(name, key, value, record, attached, teach_header, flow)
            return (_Value(status, spec=['INTEGER']),) if status is not None else None
        if not known_context and key not in ('AT_PROG_NAME', 'AT_PROG_TYPE'):
            return None
        if attached and key == 'AT_COMMENT' and 'source_comment' not in plan and (
                record is None or key not in record['attributes']):
            return None
        comment = plan.get('source_comment') if attached else None
        value = program_attribute_value(name, key, record, attached=attached, comment=comment)
        updated = flow.program_attributes.get((name, key))
        if updated is None or updated is MAYBE_ATTRIBUTE:
            self.teach_header_input(entry, name, key, external, updated is MAYBE_ATTRIBUTE, node, flow, conditional)
        if updated is MAYBE_ATTRIBUTE:
            if value is None:
                target = outputs[1] if key in PROGRAM_TEXT_ATTRIBUTES else outputs[0]
                self.write(target, _Value(spec=target.spec), flow, node, definite=False)
                return None, None, _Value(spec=['INTEGER'])
            value = UNKNOWN
        elif updated is not None:
            value = updated
        if value is None:
            return None, None, _Value(3, spec=['INTEGER'])
        status = _Value(0, spec=['INTEGER'])
        if key in PROGRAM_TEXT_ATTRIBUTES:
            spec = outputs[1].spec
            value = value[:spec[1]] if type(value) is str and type(spec[1]) is int else UNKNOWN
            return None, _Value(value, spec=spec), status
        return _Value(value, spec=['INTEGER']), None, status

    def program_metadata_cases(self, operation, inputs):
        if operation == 'LOAD_STATUS':
            cases = operand_cases(inputs, (0,))
            return cases if all(type(case[0]) is str for case in cases) else ()
        cases = operand_cases(inputs, (0, 1))
        if not cases and inputs[1].constant is not UNKNOWN:
            return ()
        bases = cases or [[value.constant for value in inputs]]
        if any(type(case[0]) is not str for case in bases):
            return ()
        if operation == 'SET_ATTR_PRG':
            # Every read-only selector has the same effect as AT_PROG_TYPE.
            keys = (*sorted(PROGRAM_WRITABLE_ATTRIBUTES), 'AT_PROG_TYPE')
        else:
            keys = PROGRAM_ATTRIBUTES
        selectors = (0, *(PROGRAM_ATTRIBUTES[key] for key in keys))
        expanded = []
        for name, selector, *rest in bases:
            if selector is UNKNOWN:
                expanded.extend([name, item, *rest] for item in selectors)
            else:
                expanded.append([name, selector, *rest])
            if len(expanded) > MAX_SERVICE_CASES:
                return ()
        return expanded

    def program_metadata_case(self, operation, known, outputs, node, flow):
        values = self.program_metadata_values(operation, known, outputs, node, flow, True)
        if values is not None:
            for loc, value in zip(outputs, values):
                if value is not None:
                    self.write(loc, value, flow, node)
            return
        self.unresolved_at('program-catalog', operation+' has an unresolved program or header value', node)
        if operation == 'SET_ATTR_PRG':
            self.uncertain_program_attribute_write(known, outputs[-1], node, flow)
        else:
            self.uncertain_program_receive(operation, known, outputs, node, flow)

    def uncertain_program_attribute_write(self, known, status, node, flow):
        """An unresolved write to a known name can affect only its selected field."""
        name, selector = known[:2]
        key = program_attribute_key(selector) if type(selector) is int else None
        if (key in PROGRAM_WRITABLE_ATTRIBUTES and name.isascii()
                and re.fullmatch(r'[A-Z_][A-Z_0-9]{0,35}', name.upper())):
            name = name.upper()
            external = self.saved_bindings.program_attribute_record(name) if self.saved_bindings is not None else None
            attached = self.binding_plan(name) is not None
            if attached or external is not None:
                previous = flow.program_attributes.get((name, key))
                flow.program_attributes[name, key] = MAYBE_ATTRIBUTE if previous is None or previous is MAYBE_ATTRIBUTE else UNKNOWN
                if len(flow.program_attributes) > MAX_FACTS:
                    raise _Limit('Analysis storage limit reached')
            elif getattr(self.saved_bindings, 'teach_programs', None) is not None:
                flow.teach.catalog.maybe_write_header(name, key, UNKNOWN)
        self.bank_status(status, UNKNOWN, flow, node)

    def uncertain_program_receive(self, operation, known, outputs, node, flow):
        if operation == 'LOAD_STATUS':
            for loc in outputs:
                self.write(loc, _Value(spec=loc.spec), flow, node)
        elif operation == 'GET_ATTR_PRG':
            key = program_attribute_key(known[1]) if type(known[1]) is int else None
            receivers = (outputs[int(key in PROGRAM_TEXT_ATTRIBUTES)],) if key is not None else outputs[:-1]
            self.uncertain_bank_read(receivers, outputs[-1], flow, node)
        else:
            self.uncertain_bank_read(outputs[:2] + outputs[3:], outputs[2], flow, node)

    def service_operands(self, node, input_count, flow, conditional, *, trailing=0, complete_input=None,
                         unused_array_input=None):
        values = []
        with self.capture_operands() as pending:
            for index, arg in enumerate(node['args'][:input_count]):
                if index == unused_array_input:
                    value = self.capture_unused_service_array(arg, flow, conditional)
                else:
                    value = self.expr(arg, flow, conditional)
                if flow.stopped and not flow.opaque:
                    return None
                if index == complete_input and _known_missing(value):
                    self.unresolved_at('position-data', node['value']+' reads a known uninitialized position field', arg)
                    flow.stopped = True
                    return None
                values.append(value)
            output_end = len(node['args']) - trailing
            for arg in node['args'][input_count:output_end]:
                pending.append(self.locate(arg, flow, conditional, capture_node=True,
                                           selector_path_edits=bool(pending)))
                if flow.stopped and not flow.opaque:
                    return None
            for arg in node['args'][output_end:]:
                values.append(self.expr(arg, flow, conditional, argument_path_edits=all(loc is not None for loc in pending)))
                if flow.stopped and not flow.opaque:
                    return None
            outputs = [self.resolve_path_slot(loc, node, flow) if loc is not None else None for loc in pending]
        return values, outputs

    def address_service_cases(self, inputs, indices, flow, conditional, transfer, *, handle=False, result=False):
        """Use captured operands and refine only the selected slot for each case."""
        if not self.teach_stable(flow):
            return transfer(inputs, flow, conditional)
        constants = [item.constant for item in inputs]
        addressed = operand_cases(inputs, indices) or [constants]
        state = flow.teach
        tracked_numbers = ()
        if handle and state.handles is not None and not state.untracked_handles and len(state.handles) < MAX_SERVICE_CASES:
            # A dynamic number can select a tracked slot or fail to address any slot.
            tracked_numbers = (0, *state.handles)
        cases = []
        for original in addressed:
            first = original[0]
            numbers = tracked_numbers if first is UNKNOWN and tracked_numbers else (first,)
            for number in numbers:
                values = original if number is first else [number, *original[1:]]
                options = self.teach_resolved_handle_choices(number, flow) if handle and type(number) is int else ()
                if len(options) > 1:
                    cases.extend((values, (number, choice)) for choice in options)
                else:
                    cases.append((values, None))
                if len(cases) > MAX_SERVICE_CASES:
                    return transfer(inputs, flow, conditional)
        if len(cases) == 1 and cases[0][1] is None and cases[0][0] is constants:
            return transfer(inputs, flow, conditional)

        def evaluate(case, branch):
            values, selected = case
            resolved = list(inputs)
            for index in indices:
                if values[index] is not constants[index]:
                    resolved[index] = replace(inputs[index], constant=values[index], scalar_choices=())
            if selected is not None:
                number, choice = selected
                branch.teach.set_handle_choices(number, (choice,))
            return transfer(resolved, branch, True)

        return self.apply_service_cases(flow, cases, evaluate, merge_results=result)

    def apply_service_cases(self, flow, cases, evaluate, *, merge_results=False, merge_queues=False):
        """Apply alternative service outcomes without carrying unbounded snapshots."""
        combined = None
        values = []
        first = None
        for index, case in enumerate(cases):
            self.tick()
            branch = flow.copy()
            value = evaluate(case, branch)
            if merge_results:
                if index == 0:
                    first = value
                if not branch.stopped:
                    values.append(value)
            if combined is None:
                combined = branch
            else:
                joined = _merge([combined, branch])
                if merge_queues:
                    self.merge_task_branch_queues((combined, branch), joined)
                combined = joined
        flow.take(combined)
        if merge_results:
            return _merged_value(values) if values else first
        return None

    def service_outputs_overlap(self, outputs):
        return any(self.path_contains_reference(loc, old) or self.path_contains_reference(old, loc)
                   for index, loc in enumerate(outputs) for old in outputs[:index])

    def inspection_call(self, node, flow, conditional):
        operation = node['value']
        inputs = {'VAR_INFO': 2, 'VAR_LIST': 5, 'PROG_LIST': 4, 'LOAD_STATUS': 1,
                  'GET_ATTR_PRG': 2, 'SET_ATTR_PRG': 4}[operation]
        operands = self.service_operands(node, inputs, flow, conditional)
        if operands is None:
            return _Value(complete=False)
        inputs, outputs = operands
        known = [value.constant for value in inputs]
        values = None
        ordinary_outputs = False
        if not (flow.opaque or flow.task_order_unknown or self.repeat_depth or self.callback_depth or flow.handlers
                or any(loc is None for loc in outputs)):
            if self.service_outputs_overlap(outputs):
                return self.reject_service_overlap(node, flow)
            if operation == 'VAR_INFO':
                dims, leaf = _array_dimensions(outputs[3].spec)
                if None not in dims and (dims != [3] or leaf != ['INTEGER']):
                    return self.reject_service_overlap(node, flow, 'VAR_INFO dimensions require ARRAY[3] OF INTEGER')
            ordinary_outputs = all(self.ordinary_variable_output(loc, node) for loc in outputs)
            if ordinary_outputs:
                if operation == 'VAR_LIST':
                    values = self.variable_list_values(known, outputs, flow)
                elif operation == 'VAR_INFO':
                    values = self.variable_info_values(known, outputs, node, flow, conditional)
                elif operation == 'PROG_LIST':
                    values = self.program_list_values(known, outputs, node, flow, conditional)
                else:
                    cases = self.program_metadata_cases(operation, inputs)
                    if cases:
                        self.apply_service_cases(
                            flow, cases, lambda case, branch: self.program_metadata_case(operation, case, outputs, node, branch),
                        )
                        return _Value()
                    values = self.program_metadata_values(operation, known, outputs, node, flow, conditional)
        if values is None:
            code = 'variable-catalog' if operation in ('VAR_INFO', 'VAR_LIST') else 'program-catalog'
            self.unresolved_at(code, operation+' requires a known catalog, lookup and output storage', node)
            if ordinary_outputs and operation in ('LOAD_STATUS', 'GET_ATTR_PRG', 'PROG_LIST'):
                self.uncertain_program_receive(operation, known, outputs, node, flow)
            elif ordinary_outputs and operation == 'SET_ATTR_PRG' and type(known[0]) is str and type(known[1]) is int:
                self.uncertain_program_attribute_write(known, outputs[-1], node, flow)
            else:
                self.opaque(flow)
            return _Value(complete=False)
        for loc, value in zip(outputs, values):
            if value is not None:
                self.write(loc, value, flow, node)
        return _Value()

    def bank_call(self, node, flow, conditional):
        plan = bank_call_plan(node)
        if plan is None:
            self.unresolved_at('service-call', 'Bank operand roles are unavailable', node)
            self.opaque(flow)
            return _Value(complete=False)
        _, input_count = plan
        operands = self.service_operands(node, input_count, flow, conditional)
        if operands is None:
            return _Value(complete=False)
        inputs, outputs = operands
        return self.apply_bank_call(node, inputs, outputs, flow, conditional)

    def apply_bank_call(self, node, inputs, outputs, flow, conditional):
        operation = node['value']
        register = operation in REGISTER_SERVICES
        if all(loc is not None for loc in outputs) and not flow.opaque and self.service_outputs_overlap(outputs):
            return self.reject_service_overlap(node, flow)
        if not all(loc is not None and self.ordinary_variable_output(loc, node) for loc in outputs):
            self.unresolved_at('service-output', operation+' requires known ordinary output storage', node)
            self.opaque(flow)
            return _Value(complete=False)
        stable = self.teach_stable(flow)
        transfer = self.register_transfer if register else self.indirect_ports
        self.address_service_cases(
            inputs, (0,) if register else (0, 1), flow, conditional,
            lambda values, branch, possible: transfer(operation, values, outputs, node, branch, possible, stable),
        )
        return _Value()

    def bank_status(self, status, code, flow, node):
        self.write(status, _Value(code, spec=['INTEGER']), flow, node)

    def uncertain_bank_read(self, outputs, status, flow, node, *, code=UNKNOWN):
        for output in outputs:
            self.write(output, _Value(spec=output.spec), flow, node, definite=False)
        self.bank_status(status, code, flow, node)

    def invalidate_bank_constants(self, kind, flow):
        self.tick(len(flow.constants) + len(flow.scalar_choices) + len(flow.integer_bounds) + len(flow.real_bounds))
        flow.constants = {key: value for key, value in flow.constants.items() if key[0] != kind}
        flow.scalar_choices = {key: values for key, values in flow.scalar_choices.items() if key[0] != kind}
        flow.integer_bounds = {key: bounds for key, bounds in flow.integer_bounds.items() if key[0] != kind}
        flow.real_bounds = {key: bounds for key, bounds in flow.real_bounds.items() if key[0] != kind}

    def register_transfer(self, operation, inputs, outputs, node, flow, conditional, stable):
        service, kind = REGISTER_SERVICES[operation]
        numeric = service == 'numeric'
        location_kind = 'numeric_register' if numeric else 'string_register'
        number = inputs[0].constant
        reading = operation.startswith('GET_')
        *receivers, status = outputs
        adapter = getattr(self.saved_bindings, service, None)
        if type(number) is not int or adapter is None and number < 1:
            self.unresolved_at('dynamic-address', 'Register address requires an explicit runtime mapping', node)
            if not reading:
                self.invalidate_bank_constants(location_kind, flow)
                if numeric:
                    flow.numeric_kinds.clear()
            self.uncertain_bank_read(receivers, status, flow, node)
            return
        storage = [kind] if numeric else ['STRING', None if reading or adapter is None else adapter.capacity]
        if not reading:
            value = inputs[1].constant
            if value is not UNKNOWN and (numeric or adapter is not None):
                try:
                    with rt._numeric_scope('pythonic'):
                        value = rt.checked(tuple_spec(storage), value)
                except rt.KarelRuntimeError:
                    self.unresolved_at('register-value', operation+' cannot store the resolved value', node)
                    flow.stopped = True
                    return
            else:
                value = UNKNOWN
        if adapter is not None and not 1 <= number <= adapter.count:
            self.bank_status(status, rt.REGISTER_OUT_OF_RANGE, flow, node)
            return
        loc = _Location(location_kind, '', number, spec=storage)
        self.context(service, loc.path)
        if not reading:
            self.write(loc, _Value(value, spec=storage), flow, node)
            if numeric:
                flow.numeric_kinds[number] = kind
            self.bank_status(status, 0 if stable and adapter is not None else UNKNOWN, flow, node)
            return
        value = self.read(loc, node, flow, conditional)
        present = stable and adapter is not None and (loc.key in flow.defined or adapter.read(number)[0] == 0)
        if not present:
            self.uncertain_bank_read(receivers, status, flow, node)
            return
        if not numeric:
            target = receivers[0]
            text = value.constant[:target.spec[1]] if type(value.constant) is str and type(target.spec[1]) is int else UNKNOWN
            self.write(target, _Value(text, spec=target.spec), flow, node)
            self.bank_status(status, 0, flow, node)
            return
        stored_kind = flow.numeric_kinds.get(number)
        flag, integer, real = receivers
        is_real = stored_kind == 'REAL' if stored_kind is not None else UNKNOWN
        self.write(flag, _Value(is_real, spec=['BOOLEAN']), flow, node)
        if is_real is UNKNOWN:
            self.uncertain_bank_read((integer, real), status, flow, node, code=0)
        else:
            target = real if is_real else integer
            self.write(target, _Value(value.constant, spec=target.spec), flow, node)
            self.bank_status(status, 0, flow, node)

    def indirect_ports(self, operation, inputs, outputs, node, flow, conditional, stable):
        adapter = getattr(self.saved_bindings, 'ports', None)
        code, number = [value.constant for value in inputs[:2]]
        *receivers, status = outputs
        if adapter is None or not adapter.type_codes or type(code) is not int or type(number) is not int:
            self.context('ports', None)
            self.unresolved_at('dynamic-address', operation+' requires a known index and explicit port type-code mapping', node)
            if operation in ('SET_PORT_VAL', 'SET_PORT_SIM'):
                self.invalidate_bank_constants('port', flow)
            if operation in ('SET_PORT_SIM', 'CLR_PORT_SIM'):
                # An unknown selection can change the simulation state of any input.
                flow.port_simulation = {None: UNKNOWN}
            self.uncertain_bank_read(receivers, status, flow, node)
            return
        kind = adapter.type_codes.get(code)
        if not adapter.contains(kind, number):
            self.bank_status(status, 2, flow, node)
            return
        loc = _Location('port', '', kind, (('index', number),), [PORT_TYPES[kind]])
        self.context('ports', loc.path)
        address = kind, number
        default = UNKNOWN if None in flow.port_simulation else address in adapter.simulated
        simulated = flow.port_simulation.get(address, default) if stable else UNKNOWN
        if operation == 'CLR_PORT_SIM':
            flow.port_simulation[address] = False if stable else UNKNOWN
            self.bank_status(status, 0 if stable else UNKNOWN, flow, node)
        elif operation == 'GET_PORT_SIM':
            target = receivers[0]
            value = int(simulated) if target.spec == ['INTEGER'] and type(simulated) is bool else simulated
            self.write(target, _Value(value, spec=target.spec), flow, node)
            self.bank_status(status, 0 if stable else UNKNOWN, flow, node)
        elif operation == 'GET_PORT_VAL':
            self.read_indirect_port(loc, receivers[0], status, node, flow, conditional, stable,
                                    supplied=address in adapter.values)
        else:
            self.write_indirect_port(loc, address, inputs[2], status, operation == 'SET_PORT_SIM',
                                     simulated, node, flow, stable)

    def converted_port_value(self, value, spec):
        with rt._numeric_scope('pythonic'):
            converted = port_value(value, spec[0])
            if spec[0] == 'STRING' and spec[1] is None:
                return UNKNOWN
            return rt.checked(tuple_spec(spec), converted)

    def read_indirect_port(self, loc, output, status, node, flow, conditional, stable, *, supplied):
        value = self.read(loc, node, flow, conditional)
        if not stable or not (supplied or loc.key in flow.defined):
            self.uncertain_bank_read((output,), status, flow, node)
            return
        constant = value.constant
        if constant is UNKNOWN:
            source_kind, target_kind = loc.spec[0], output.spec[0]
            if target_kind not in ('STRING', 'REAL', source_kind) and source_kind != 'BOOLEAN':
                self.uncertain_bank_read((output,), status, flow, node)
                return
        else:
            try:
                constant = self.converted_port_value(constant, output.spec)
            except (ValueError, OverflowError, rt.KarelRuntimeError):
                self.bank_status(status, 3, flow, node)
                return
        self.write(output, _Value(constant, spec=output.spec), flow, node)
        self.bank_status(status, 0, flow, node)

    def write_indirect_port(self, loc, address, value, status, simulate, simulated, node, flow, stable):
        eligible = simulate or address[0] in OUTPUT_PORTS or simulated
        if eligible is False:
            self.bank_status(status, 4, flow, node)
            return
        constant = value.constant
        code = UNKNOWN
        if constant is not UNKNOWN:
            try:
                constant = self.converted_port_value(constant, loc.spec)
                if loc.spec == ['INTEGER'] and constant < 0:
                    raise ValueError('Group ports require nonnegative INTEGER values')
            except (ValueError, OverflowError, rt.KarelRuntimeError):
                self.bank_status(status, 3 if eligible is True else UNKNOWN, flow, node)
                return
            if eligible is True and stable:
                code = 0
        elif (eligible is True and stable and value.spec
              and (value.spec == ['BOOLEAN'] or loc.spec == ['REAL'] and value.spec[0] in ('REAL', 'INTEGER'))):
            code = 0
        self.write(loc, _Value(constant, spec=loc.spec), flow, node, definite=code == 0)
        if simulate:
            flow.port_simulation[address] = True if code == 0 or simulated is True else UNKNOWN
        self.bank_status(status, code, flow, node)

    def default_position_group(self, adapter):
        root = self.binding_plan(self.task_roots[-1])
        explicit = root.get('default_group') if root is not None else None
        if explicit is not None:
            return explicit
        robot = getattr(self.saved_bindings, 'robot', None)
        if robot is not None:
            return robot.active_group or 1
        return 1 if adapter is not None else None

    def position_register_call(self, node, flow, conditional):
        operation = node['value']
        target = POSITION_GETTERS.get(operation)
        setter = operation in POSITION_SETTERS
        clear = operation == 'CLR_POS_REG'
        argc = len(node['args'])
        if target or setter:
            count = 2 if setter else 1
            trailing = int(argc > count + 1)
            explicit = trailing != 0
        else:
            count = argc - (1 if clear else 3)
            trailing = 0
            explicit = count == 2
        operands = self.service_operands(node, count, flow, conditional, trailing=trailing,
                                         complete_input=1 if setter else None)
        if operands is None:
            return _Value(complete=False)
        inputs, outputs = operands
        if all(loc is not None for loc in outputs) and self.service_outputs_overlap(outputs):
            return self.reject_service_overlap(node, flow)
        if not all(loc is not None and self.ordinary_variable_output(loc, node) for loc in outputs):
            self.unresolved_at('service-output', operation+' requires known ordinary output storage', node)
            self.opaque(flow)
            return _Value(complete=False)

        value = self.address_service_cases(
            inputs, (0, len(inputs) - 1) if explicit else (0,), flow, conditional,
            lambda values, branch, possible: self.position_register_transfer(
                values, outputs, node, branch, possible, explicit=explicit,
            ), result=bool(target),
        )
        return value if target else _Value()

    def position_register_transfer(self, inputs, outputs, node, flow, conditional, *, explicit):
        operation = node['value']
        target = POSITION_GETTERS.get(operation)
        setter = operation in POSITION_SETTERS
        clear = operation == 'CLR_POS_REG'
        adapter = getattr(self.saved_bindings, 'positions', None)
        stable = self.teach_stable(flow)
        group = inputs[-1].constant if explicit else self.default_position_group(adapter)
        number = inputs[0].constant
        *receivers, status = outputs
        result = _Value(spec=list(target)) if target else _Value()
        if type(number) is not int or explicit and type(group) is not int or adapter is None and (
                number < 1 or group is not None and group < (0 if clear else 1)):
            self.unresolved_at('dynamic-address', 'Position register address requires a known number and group', node)
            if clear or setter:
                flow.position_cells.clear()
                flow.position_order_unknown = True
            self.uncertain_bank_read(receivers, status, flow, node, code=0 if target else UNKNOWN)
            return result
        address = group, number
        if adapter is not None and (not 1 <= number <= adapter.count
                                    or group not in adapter.groups and not (clear and group == 0)):
            if target:
                self.position_read_failed(operation, status, 2, node, flow, 'address is outside the configured bank')
            else:
                self.bank_status(status, 2, flow, node)
            return result
        loc = _Location('position_register', '', number, (('group', group),), result.spec)
        self.context('positions', None if clear and group == 0 else loc.path)
        if clear:
            self.clear_position(address, adapter, status, node, flow, stable)
        elif setter:
            self.set_position(operation, address, inputs[1], adapter, status, node, flow, stable)
        else:
            stored = flow.position_cells.get(address, UNKNOWN if flow.position_order_unknown else None) if stable else UNKNOWN
            initial = adapter.values.get(address) if adapter is not None and stored is None else None
            if target:
                return self.get_position(operation, loc, stored, initial, status, node, flow, conditional)
            self.inspect_position(stored, initial, receivers, status, node, flow, stable and adapter is not None)
        return result

    def clear_position(self, address, adapter, status, node, flow, stable):
        group, number = address
        if group == 0 and adapter is None:
            flow.position_cells.clear()
            flow.position_order_unknown = True
        else:
            groups = adapter.groups if group == 0 else (group,)
            self.tick(len(groups))
            for member in groups:
                flow.position_cells[member, number] = POSITION_CLEARED if stable and adapter is not None else UNKNOWN
        self.bank_status(status, 0 if stable and adapter is not None else UNKNOWN, flow, node)

    def set_position(self, operation, address, source, adapter, status, node, flow, stable):
        kind = source.spec[0] if source.spec else None
        if kind not in ('POSITION', 'XYZWPR', 'XYZWPREXT', 'JOINTPOS'):
            self.unresolved_at('position-data', operation+' requires a known source pose or joint schema', node)
            flow.position_cells[address] = UNKNOWN
            self.bank_status(status, UNKNOWN, flow, node)
            return
        cross_model = (kind == 'JOINTPOS') != (operation == 'SET_JPOS_REG')
        if cross_model:
            self.context('robot', None)
            if adapter is not None and self.saved_bindings.robot is None and stable:
                self.bank_status(status, 3, flow, node)
                return
            target = ['JOINTPOS', 9] if operation == 'SET_JPOS_REG' else ['XYZWPREXT']
            converted = self.position_model_value(operation, address[0], target, source, node, flow)
            if flow.stopped and not flow.opaque:
                return
            flow.position_cells[address] = (converted or _Value(spec=target)) if stable else UNKNOWN
            code = 0 if converted is not None and stable and adapter is not None else UNKNOWN
        else:
            flow.position_cells[address] = checked_position_facts(source) if stable else UNKNOWN
            code = 0 if stable and adapter is not None else UNKNOWN
        self.bank_status(status, code, flow, node)

    def position_model_value(self, operation, group, target, value, node, flow):
        try:
            selected = self.selected_robot_for_discovery(operation, node, flow, group=group)
            return convert_known_robot_value(selected, target, value, node.get('line'), self.tick, operation=operation)
        except RobotFactsUnavailable as error:
            self.unresolved_at('position-model', str(error), node)
        except (rt.KarelRuntimeError, TypeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('position-model', str(error), node)
            flow.stopped = True
        return None

    def inspect_position(self, stored, initial, receivers, status, node, flow, configured):
        if stored is POSITION_CLEARED:
            self.bank_status(status, 1, flow, node)
            return
        spec = tuple_spec(stored.spec) if isinstance(stored, _Value) and stored.spec else getattr(initial, 'spec', None)
        if configured and spec is not None:
            kind, axes = register_description(spec)
            for output, value in zip(receivers, (kind, axes)):
                self.write(output, _Value(value, spec=['INTEGER']), flow, node)
            self.bank_status(status, 0, flow, node)
            return
        present = configured and isinstance(stored, _Value)
        if present:
            for output in receivers:
                self.write(output, _Value(spec=['INTEGER']), flow, node)
            self.bank_status(status, 0, flow, node)
        else:
            self.uncertain_bank_read(receivers, status, flow, node)

    def position_read_failed(self, operation, status, code, node, flow, reason):
        self.bank_status(status, code, flow, node)
        self.unresolved_at('position-read', operation+' cannot return a value because the '+reason, node)
        flow.stopped = True

    def get_position(self, operation, loc, stored, initial, status, node, flow, conditional):
        result = _Value(spec=loc.spec)
        if stored is POSITION_CLEARED:
            self.position_read_failed(operation, status, 1, node, flow, 'source cleared the register')
            return result
        if not isinstance(stored, _Value) and stored is not POSITION_MODIFIED:
            self.read(loc, node, flow, conditional or stored is UNKNOWN, partial=True)
        spec = stored.spec if isinstance(stored, _Value) else initial.spec if initial is not None else None
        if spec and (spec[0] == 'JOINTPOS') != (loc.spec[0] == 'JOINTPOS'):
            self.context('robot', None)
            if (isinstance(stored, _Value) and self.saved_bindings is not None
                    and self.saved_bindings.positions is not None and self.saved_bindings.robot is None):
                self.position_read_failed(operation, status, 3, node, flow, 'stored representation requires a robot model')
                return result
            if isinstance(stored, _Value):
                converted = self.position_model_value(operation, loc.parts[0][1], loc.spec, stored, node, flow)
                if flow.stopped and not flow.opaque:
                    return result
                if converted is not None:
                    result = converted
            else:
                self.unresolved_at('position-model', operation+' needs the editable saved register value at run time', node)
        elif isinstance(stored, _Value) and spec:
            try:
                result = position_register_result(loc.spec, stored, tick=self.tick)
            except (rt.KarelRuntimeError, TypeError, ValueError) as error:
                self.unresolved_at('position-data', 'Position register conversion failed: '+str(error), node)
                flow.stopped = True
                return result
        self.bank_status(status, 0, flow, node)
        return result

    def teach_input(self, kind, program, number, spec, node, flow, conditional, *, group=None):
        parts = (('group', group),) if group is not None else ()
        loc = _Location(kind, program, number, parts, spec)
        self.read(loc, node, flow, conditional, partial=group is not None)

    @staticmethod
    def robot_table_path(node):
        fields = []
        while node['kind'] in ('field', 'group'):
            if node['kind'] == 'field':
                fields.append(node['value'])
            node = node['args'][0]
        return node, tuple(reversed(fields))

    def robot_table_selectors(self, root, flow, conditional):
        selectors = []
        for arg in root['args']:
            if flow.stopped and not flow.opaque:
                return UNKNOWN, UNKNOWN
            selectors.append(self.expr(arg, flow, conditional).constant)
        return selectors[0], selectors[1] if len(selectors) == 2 else None

    def robot_table_expression(self, root, fields, node, flow, conditional):
        operation = root['value']
        selection = root['kind'] == 'system_selection'
        group, number = self.robot_table_selectors(root, flow, conditional)
        if not flow.stopped or flow.opaque:
            try:
                robot = self.query_robot_group(operation, group, node, flow)
                return flow.robot_tables.read(robot, group, operation, number, fields,
                                              selection=selection, line=node.get('line'))
            except RobotFactsUnavailable as error:
                self.unresolved_at('robot-tables', str(error), node)
            except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
                self.unresolved_at('robot-tables', str(error), node)
                flow.stopped = True
        return _Value(complete=False, spec=['INTEGER'] if selection else ['POSITION'] if not fields else None)

    def robot_table_assignment(self, target, operand, node, flow, conditional):
        root, fields = self.robot_table_path(target)
        operation = root['value']
        selection = root['kind'] == 'system_selection'
        value = self.expr(operand, flow, conditional, partial=True)
        if flow.stopped and not flow.opaque:
            return
        source = materialized_value(value)
        line = node.get('line')
        if isinstance(source, rt.JointPosition):
            try:
                group = self.default_position_group(None)
                robot = self.query_robot_group(operation, group, node, flow)
                selected = flow.robot_tables.selected_robot(robot, group)
                source = evaluate_robot_assignment(selected, ('XYZWPREXT',), source, line, self.tick,
                                                   operation='JOINTPOS table write')
            except RobotFactsUnavailable as error:
                self.unresolved_at('robot-tables', str(error), node)
                source = UNKNOWN
            except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
                self.unresolved_at('robot-tables', str(error), node)
                flow.stopped = True
                return
        group, number = self.robot_table_selectors(root, flow, conditional)
        if flow.stopped and not flow.opaque:
            return
        try:
            try:
                robot = self.query_robot_group(operation, group, node, flow)
            except RobotFactsUnavailable:
                robot = None
            flow.robot_tables.write(robot, None if group is UNKNOWN else group, operation, number, fields,
                                    source, selection=selection, line=line)
        except RobotFactsUnavailable as error:
            self.unresolved_at('robot-tables', str(error), node)
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('robot-tables', str(error), node)
            flow.stopped = True

    def selected_robot_for_discovery(self, operation, node, flow, *, group=None):
        if group is None:
            group = self.default_position_group(None)
        robot = self.query_robot_group(operation, group, node, flow)
        return flow.robot_tables.selected_robot(robot, group)

    def query_robot_group(self, operation, group, node, flow):
        self.context('robot', None)
        if group is UNKNOWN or flow.opaque or flow.task_order_unknown or self.callback_depth or self.repeat_depth:
            raise RobotFactsUnavailable(operation+' depends on the group or execution order')
        root = getattr(self.saved_bindings, 'robot', None)
        if root is None:
            raise RobotFactsUnavailable(operation+' requires a saved robot context')
        return root.for_group(group, node.get('line'))

    def robot_snapshot_call(self, node, flow, conditional):
        operation = node['value']
        args = node['args']
        result = _Value(spec=list(ROBOT_SNAPSHOTS[operation]))
        with self.capture_operands() as pending:
            for arg in args[:2]:
                while arg['kind'] == 'group':
                    arg = arg['args'][0]
                if arg['kind'] == 'literal' and type(arg['value']) is int and arg['value'] == 0:
                    pending.append(None)
                else:
                    loc = self.locate(arg, flow, conditional, capture_node=True, selector_path_edits=bool(pending))
                    if loc is None:
                        self.unresolved_at('service-output', operation+' requires a known mask output or literal zero', arg)
                        self.opaque(flow)
                        return result
                    pending.append(loc)
                if flow.stopped and not flow.opaque:
                    return result
            group = (self.expr(args[2], flow, conditional, argument_path_edits=any(loc is not None for loc in pending)).constant
                     if len(args) == 3 else self.default_position_group(None))
            if flow.stopped and not flow.opaque:
                return result
            outputs = [self.resolve_path_slot(loc, node, flow) if loc is not None else None for loc in pending]
        active_outputs = [loc for loc in outputs if loc is not None]
        if self.service_outputs_overlap(active_outputs):
            return self.reject_service_overlap(node, flow)
        if not all(self.ordinary_variable_output(loc, node) for loc in active_outputs):
            self.unresolved_at('service-output', operation+' requires ordinary writable mask outputs', node)
            self.opaque(flow)
            return result
        masks = UNKNOWN, UNKNOWN
        try:
            robot = self.query_robot_group(operation, group, node, flow)
            result = current_robot_facts(robot, operation, node.get('line'),
                                         select=lambda: flow.robot_tables.selected_robot(robot, group))
            masks = robot.current.axis_limit_mask, robot.current.overtravel_mask
        except (RobotFactsUnavailable, rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('robot-state', str(error), node)
        for loc, mask in zip(outputs, masks):
            if loc is not None:
                self.write(loc, _Value(mask, spec=['INTEGER']), flow, node)
        return result

    def robot_range_call(self, node, flow, conditional):
        operation = node['value']
        framed = operation == 'CHECK_EPOS'
        status = None
        result = _Value(spec=['BOOLEAN']) if not framed else _Value()
        if framed:
            operands = self.service_operands(node, 3, flow, conditional, trailing=len(node['args']) - 4)
            if operands is None:
                return result
            inputs, (status,) = operands
            if status is None or not self.ordinary_variable_output(status, node):
                self.unresolved_at('service-output', operation+' requires a known ordinary status output', node)
                self.opaque(flow)
                return result
            group = inputs[3].constant if len(inputs) == 4 else self.default_position_group(None)
            values = inputs[:3]
        else:
            values = [self.expr(node['args'][0], flow, conditional)]
            group = self.default_position_group(None)
        if flow.stopped and not flow.opaque:
            return result
        answer = UNKNOWN
        try:
            robot = self.query_robot_group(operation, group, node, flow)
            answer = check_robot_range(robot, operation, values, node.get('line'),
                                       select=lambda: flow.robot_tables.selected_robot(robot, group), tick=self.tick)
        except (RobotFactsUnavailable, rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('robot-range', str(error), node)
        if framed:
            self.bank_status(status, 0 if answer is True else 1 if answer is False else UNKNOWN, flow, node)
        else:
            result.constant = answer
        return result

    def capture_unused_service_array(self, node, flow, conditional):
        """Evaluate an ARRAY's selector even when its cells cannot affect the model."""
        while node['kind'] == 'group':
            node = node['args'][0]
        if node['kind'] in ('name', 'field', 'index') and not self.selects_routine_result(node):
            location = self.locate(node, flow, conditional, reading=True)
            if location is not None:
                return _Value(spec=location.spec)
            if node['kind'] != 'name':
                return _Value(complete=False)
        return self.expr(node, flow, conditional)

    def checked_robot_service_outputs(self, outputs, node, flow):
        if all(loc is not None and self.ordinary_variable_output(loc, node) for loc in outputs):
            if self.service_outputs_overlap(outputs):
                self.reject_service_overlap(node, flow)
                return False
            return True
        self.unresolved_at('service-output', node['value']+' requires known ordinary writable outputs', node)
        self.opaque(flow)
        return False

    def robot_coordinate_call(self, node, flow, conditional):
        operation = node['value']
        group = self.default_position_group(None)
        unused = None
        if operation == 'POS2JOINT':
            root = getattr(self.saved_bindings, 'robot', None)
            if root is not None and not (flow.opaque or flow.task_order_unknown):
                try:
                    model = root.for_group(group).model
                except rt.KarelRuntimeError:
                    model = None
                if model is not None and model.external_axes == 0:
                    unused = 6
        operands = self.service_operands(node, ROBOT_CONVERSIONS[operation], flow, conditional,
                                         unused_array_input=unused)
        if operands is None:
            return _Value()
        inputs, outputs = operands
        if not self.checked_robot_service_outputs(outputs, node, flow):
            return _Value()
        try:
            robot = self.query_robot_group(operation, group, node, flow)
            values = convert_robot_coordinates(robot, operation, inputs, [loc.spec for loc in outputs],
                                                node.get('line'), self.tick)
        except RobotFactsUnavailable as error:
            self.unresolved_at('robot-conversion', str(error), node)
            # Every output is initialized when the procedure returns normally.
            values = [_Value(spec=loc.spec) for loc in outputs]
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('robot-conversion', str(error), node)
            flow.stopped = True
            return _Value()
        for loc, value in zip(outputs, values):
            self.write(loc, value, flow, node)
        return _Value()

    def config_text_call(self, node, flow, conditional):
        operation = node['value']
        grouped = operation == 'CNV_CNF_STRG' or len(node['args']) == 4
        operands = self.service_operands(node, 1, flow, conditional, trailing=int(len(node['args']) == 4))
        if operands is None:
            return _Value()
        inputs, outputs = operands
        if not self.checked_robot_service_outputs(outputs, node, flow):
            return _Value()
        group, formats = None, None
        if grouped:
            group = inputs[1].constant if len(inputs) == 2 else self.default_position_group(None) or 1
            self.context('config_text', None)
            formats = getattr(self.saved_bindings, 'config_text', None)
        try:
            if group is UNKNOWN or grouped and (formats is None or flow.opaque or flow.task_order_unknown):
                raise RobotFactsUnavailable(operation+' needs a known group and saved CONFIG text profile')
            values = convert_config_text(operation, inputs[0], [loc.spec for loc in outputs],
                                         node.get('line'), group=group, formats=formats)
        except RobotFactsUnavailable as error:
            self.unresolved_at('config-text', str(error), node)
            for position, loc in enumerate(outputs):
                definite = operation == 'CNV_CONF_STR' or position == 1
                self.write(loc, _Value(complete=definite, spec=loc.spec), flow, node, definite=definite)
            return _Value()
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('config-text', str(error), node)
            flow.stopped = True
            return _Value()
        for loc, value in zip(outputs, values):
            if value is not None:
                self.write(loc, value, flow, node)
        return _Value()

    def cartesian_assignment_value(self, target, value, node, flow):
        if value.spec is None:
            return _Value(spec=target)
        try:
            converted, unproven = convert_value_facts(target, value, tick=self.tick)
            if unproven:
                self.unresolved_at('conversion-value', 'Cartesian assignment requires complete source data', node)
            return converted
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('conversion-value', str(error), node)
            flow.stopped = True
            return _Value(spec=target)

    def geometry_value(self, conversion, target, value, node, flow, *, boundary):
        if conversion == 'cartesian':
            return self.cartesian_assignment_value(target, value, node, flow)
        kinds = {'kinematic': 'Kinematic', 'kinematic_array': 'Kinematic ARRAY',
                 'kinematic_record': 'Kinematic STRUCTURE'}
        operation = kinds[conversion]+' '+boundary
        group = self.default_position_group(None)
        try:
            robot = self.query_robot_group(operation, group, node, flow)
            if value.facts is not None:
                self.tick(len(value.facts))
            source = materialized_value(value, allow_missing=conversion != 'kinematic')
            if source is UNKNOWN:
                raise RobotFactsUnavailable(operation+' needs its source value at run time')
            selected = flow.robot_tables.selected_robot(robot, group)
            schema, line = tuple_spec(target), node.get('line')
            if conversion == 'kinematic':
                converted = evaluate_robot_assignment(selected, schema, source, line, self.tick, operation=operation)
            else:
                converted = evaluate_robot_aggregate(selected, conversion, schema, source, line, self.tick,
                                                      operation=operation)
            return detached_facts(converted)
        except RobotFactsUnavailable as error:
            self.unresolved_at('robot-conversion', str(error), node)
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('robot-conversion', str(error), node)
            flow.stopped = True
        spec = (_array_value_schema(target, value.spec) or target) if target[0] == 'ARRAY' else target
        return _Value(complete=conversion != 'kinematic_record', spec=spec)

    def geometry_operand_facts(self, operation, value, node, flow):
        joint = value.spec and value.spec[0] == 'JOINTPOS'
        if joint and self.private_record_owners is not None:
            raise _TaskOrderUnknown()
        line = node.get('line')
        try:
            if joint:
                selected = self.selected_robot_for_discovery(operation, node, flow)
                return convert_known_robot_value(selected, ['XYZWPREXT'], value, line, self.tick, operation=operation)
            if operation != 'UNPOS':
                return capture_geometry_value(value, operation, line)
            return value
        except RobotFactsUnavailable as error:
            self.unresolved_at('geometry', str(error), node)
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('geometry', str(error), node)
            flow.stopped = True
        return _Value(spec=['XYZWPREXT'] if joint else value.spec)

    def pose_constructor_call(self, node, flow, conditional):
        name = node['value']
        schema = node.get('geometry_result_type') or constructor_schema(name, len(node['args']))
        result = _Value(spec=['BOOLEAN'] if name == '>=<' else schema)
        inputs = []
        for index, operand in enumerate(node['args']):
            value = self.expr(operand, flow, conditional)
            if flow.stopped and not flow.opaque:
                return result
            if (name in GEOMETRY_FUNCTIONS or name in (':', '>=<')) and not (name == 'MIRROR' and index == 2):
                value = self.geometry_operand_facts(name, value, operand, flow)
                if flow.stopped and not flow.opaque:
                    return result
            inputs.append(value)
        try:
            line = node.get('line')
            if name == '>=<':
                self.context('pose_tolerance', None)
                if any(value.spec == ['XYZWPREXT'] for value in inputs):
                    self.context('external_tolerance', None)
                return compare_pose_facts(inputs, getattr(self.saved_bindings, 'pose_tolerance', None),
                                          getattr(self.saved_bindings, 'external_tolerance', None), line)
            return construct_pose(name, inputs, line, tick=self.tick) or result
        except RobotFactsUnavailable as error:
            self.unresolved_at('geometry', str(error), node)
            return result
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('geometry', str(error), node)
            flow.stopped = True
            return result

    def unpos_call(self, node, flow, conditional):
        source, *outputs = node['args']
        value = self.expr(source, flow, conditional)
        if flow.stopped and not flow.opaque:
            return _Value()
        value = self.geometry_operand_facts('UNPOS', value, source, flow)
        if flow.stopped and not flow.opaque:
            return _Value()
        line = node.get('line')
        try:
            captured = capture_unpos_value(value, line, with_axes=len(outputs) == 10, tick=self.tick)
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('geometry', str(error), source)
            flow.stopped = True
            return _Value()
        if captured is None and self.private_record_owners is not None:
            raise _TaskOrderUnknown()
        operands = self.service_operands(dict(node, args=outputs), 0, flow, conditional)
        if operands is None or not self.checked_robot_service_outputs(operands[1], node, flow):
            return _Value()
        locations = operands[1]
        if self.private_record_owners is not None:
            for location in locations:
                self.check_record_capture_write(location)
        try:
            values = (unpos_output_facts(captured, [loc.spec for loc in locations], line) if captured is not None
                      else [_Value(spec=loc.spec) for loc in locations])
        except (rt.KarelRuntimeError, ValueError, ArithmeticError) as error:
            self.unresolved_at('geometry', str(error), node)
            flow.stopped = True
            return _Value()
        for loc, output in zip(locations, values):
            self.write(loc, output, flow, node)
        return _Value()

    def call(self, node, flow, conditional, *, statement_call=False, argument_path_edits=False):
        name=node['value'];args=node['args']
        if name in self.plan['routines']:
            return self.routine(name, args, node, flow, conditional, statement_call=statement_call,
                                argument_path_edits=argument_path_edits)
        if name in ('PATH_LEN', 'NODE_SIZE'):
            return self.path_metadata_call(node, flow, conditional)
        if name in ('APPEND_NODE', 'INSERT_NODE', 'DELETE_NODE'):
            return self.path_edit(node, flow, conditional)
        if name == 'COPY_PATH':
            return self.path_copy(node, flow, conditional)
        if name in ('GET_VAR', 'SET_VAR'):
            return self.variable_call(node, flow, conditional)
        if name == 'CREATE_VAR':
            return self.create_variable(node, flow, conditional)
        if name in ('RENAME_VAR', 'RENAME_VARS'):
            return self.rename_variable(node, flow, conditional)
        if name in ('VAR_INFO', 'VAR_LIST', 'PROG_LIST', 'LOAD_STATUS', 'GET_ATTR_PRG', 'SET_ATTR_PRG'):
            return self.inspection_call(node, flow, conditional)
        if name in BANK_TASK_CALLS:
            return self.bank_call(node, flow, conditional)
        if name in POSITION_SERVICES:
            return self.position_register_call(node, flow, conditional)
        if name in TEACH_SCALAR_GETTERS or name in TEACH_SCALAR_SETTERS:
            return self.teach_scalar_call(node, flow, conditional)
        if name in TEACH_CATALOG_SERVICES:
            return self.teach_catalog_call(node, flow, conditional)
        if name in TEACH_EDIT_SERVICES:
            return self.teach_edit_call(node, flow, conditional)
        if name in TEACH_HANDLE_SERVICES:
            return self.teach_handle_call(node, flow, conditional)
        if name in TEACH_POSITION_SERVICES:
            return self.teach_position_call(node, flow, conditional)
        if name == 'AVL_POS_NUM':
            return self.teach_available_position(node, flow, conditional)
        if name in ROBOT_SNAPSHOTS:
            return self.robot_snapshot_call(node, flow, conditional)
        if name in ROBOT_RANGE_QUERIES:
            return self.robot_range_call(node, flow, conditional)
        if name in ROBOT_CONVERSIONS:
            return self.robot_coordinate_call(node, flow, conditional)
        if name in CONFIG_TEXT_CONVERSIONS:
            return self.config_text_call(node, flow, conditional)
        if name in POSE_CONSTRUCTORS:
            return self.pose_constructor_call(node, flow, conditional)
        if name == 'UNPOS':
            return self.unpos_call(node, flow, conditional)
        if name in ('UNINIT', 'ARRAY_LEN'):
            return self.data_metadata_call(node, flow, conditional)
        if name in SCALAR_PURE:return self.scalar_call(node,flow,conditional)
        if name in PURE:
            for item in args:self.expr(item,flow,conditional)
            return _Value()
        signature=node.get('signature')
        if name=='CNV_STR_INT':signature=[['i','STRING'],['o','INTEGER']]
        values=[];outputs=[]
        with self.capture_operands() as pending:
            for index,item in enumerate(args):
                mode=signature[index][0] if signature and index<len(signature) else 'i'
                if mode in ('o','m','r'):
                    loc=self.locate(item,flow,conditional)
                    pending.append(loc)
                    outputs.append((index,loc))
                    if mode=='r':
                        values.append(self.read(loc,item,flow,conditional) if loc else self.expr(item,flow,conditional))
                    else:
                        values.append(_Value())
                else:
                    values.append(self.expr(item,flow,conditional))
        known=[value.constant for value in values]
        if self.linked_plans is not None and name in ('RUN_TASK', 'CONT_TASK'):
            status = outputs[-1][1] if outputs else None
            parked = self.task_request(name, known, node, flow, status=status)
            for _, loc in outputs:
                self.write(loc, _Value(), flow, node, definite=parked)
            return _Value()
        self.unresolved_at('service','Service or external input effects require explicit review: '+name,node)
        self.opaque(flow)
        for _,loc in outputs:
            self.write(loc,_Value(),flow,node,definite=False)
        return _Value(complete=not signature)

    def task_target(self, operation, target, node):
        if type(target) is not str:
            self.unresolved_at('task-target', operation+' target is dynamic', node)
            return None
        name = target.upper()
        plan = self.linked_plans.get(name) if target.isascii() else None
        if plan is None or plan.get('status') != 'available':
            self.unresolved_at('task-target', operation+' target has no checked pinned body: '+name, node)
            return None
        if name in self.task_roots or self.suspended_depth + len(self.frames) + 1 >= MAX_CALL_DEPTH:
            self.unresolved_at('task-target', 'Recursive or deeply nested '+operation+' target: '+name, node)
            return None
        return plan

    def task_handoff_slot(self, node):
        name = node['value']
        frame = self.frames[-1] if self.frames else None
        if frame is not None and name in frame['slots']:
            loc = frame['slots'][name]
            if loc.kind not in ('variable', 'local') or loc.path_slot is not None or loc.retains_path_record:
                return None
            if loc.parts and (loc.named_data or not task_data_storage(loc.root_spec)):
                return None
            if loc.kind == 'variable' and loc.owner not in (self.program, self.task_roots[-1]):
                return None
        else:
            if name in self.imports.get(self.program, {}):
                return None
            loc = self.global_slot(name, node)
        return loc if loc is not None and loc.spec[0] in SCALARS else None

    def task_handoff_value(self, node, flow, assigned):
        kind, value = node['kind'], node['value']
        if kind == 'literal':
            return True, value
        if kind == 'real_literal':
            try:
                return True, float(value)
            except ValueError:
                return False, UNKNOWN
        if kind == 'predefined':
            return value in PREDEFINED_CONSTANTS, PREDEFINED_CONSTANTS.get(value, UNKNOWN)
        loc = self.task_handoff_slot(node)
        if loc is not None:
            previous = flow.constants.get(loc.key, UNKNOWN) if loc.key in flow.defined else UNKNOWN
            return True, assigned.get(loc.key, previous)
        if value in self.plan['types'] or self.frames and value in self.frames[-1]['slots']:
            return False, UNKNOWN
        value = self.constant(value)
        return value is not UNKNOWN, value

    def task_handoff_number(self, handoff, flow, status, *, parked_entry):
        selector = task_scalar_operand(handoff.selector)
        computed_preparation = handoff.computed_preparation
        computed = selector is None or computed_preparation
        if computed and not self.checked_entry_segment:
            return UNKNOWN
        # Preview the status write and straight-line assignments on a copy.
        projected = flow.copy() if computed else None
        assigned = {status.key: UNKNOWN} if status is not None else {}
        if projected is not None and status is not None:
            self.write(status, _Value(), projected, handoff.request)
        if computed_preparation:
            plan, frames, blocks = self.plan, self.frames, self.task_blocks
            if handoff.binding_depths:
                self.frames = frames.copy()
            try:
                try:
                    cases, numbers, branch_wait = self.task_handoff_prepared_cases(handoff, [(projected, set())])
                except _DivergentTaskWaits as divergence:
                    return self.task_handoff_initial_arm_number(handoff, divergence, blocks)
                if numbers is None and handoff.selector is None:
                    return UNKNOWN
                if numbers is None:
                    numbers = self.task_handoff_selector_numbers(handoff.selector, cases, private_reads=not parked_entry)
                if len(numbers) != 1:
                    return UNKNOWN
                number = next(iter(numbers))
                if branch_wait is not None:
                    handoff.branch_wait = replace(branch_wait, number=number)
                    handoff.waiter = branch_wait.waiter
                return number
            finally:
                self.plan, self.frames, self.task_blocks = plan, frames, blocks
        for step in handoff.preparation:
            self.tick()
            target, source = step['args']
            output = self.task_handoff_slot(target)
            safe, value = self.task_handoff_value(task_scalar_operand(source), flow, assigned)
            if output is None or not safe:
                return UNKNOWN
            if value is not UNKNOWN:
                try:
                    with rt._numeric_scope('pythonic'):
                        value = rt.checked(tuple_spec(output.spec), value)
                except rt.KarelRuntimeError:
                    return UNKNOWN
            assigned[output.key] = UNKNOWN if value is rt.UNINITIALIZED else value
            if projected is not None:
                fact = assigned[output.key]
                self.write(output, _Value(fact, complete=fact is not UNKNOWN, spec=output.spec), projected, target)
        if projected is not None:
            numbers = self.task_handoff_selector_numbers(handoff.selector, ((projected, set()),),
                                                         private_reads=not parked_entry)
            return next(iter(numbers)) if len(numbers) == 1 else UNKNOWN
        safe, number = self.task_handoff_value(selector, flow, assigned)
        return number if safe else UNKNOWN

    def task_handoff_initial_arm_position(self, block, divergence):
        if (not isinstance(block, tuple) or not isinstance(divergence.origin, dict)
                or any(not frames for _, _, frames in divergence.outcomes)):
            raise _TaskOrderUnknown()
        body, start = block
        for index in range(start, len(body)):
            self.tick()
            if body[index] is divergence.origin:
                return body, index + 1
        raise _TaskOrderUnknown()

    def task_handoff_initial_arm_number(self, handoff, divergence, blocks):
        # Pair the first waits only within the request's current statement list.
        position = self.task_handoff_initial_arm_position(blocks[-1], divergence)
        base = (*blocks[:-1], position)
        paths = []
        first_waiter = None
        for branch, required, frames in divergence.outcomes:
            waiter = TaskHandoffBranchWait(divergence.origin, frames).waiter
            if first_waiter is None:
                first_waiter = waiter
            self.task_blocks = (*base, *frames)
            paths.extend(self.task_handoff_wait_number_paths(waiter, [(branch, required)]))
            if len(paths) > MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
        numbers = {number for number, _, _ in paths}
        if len(numbers) != 1:
            return UNKNOWN
        number = next(iter(numbers))
        self.require_task_branch_inputs(set.intersection(*(required for _, _, required in paths)))
        handoff.arm_wait = divergence.origin, number
        handoff.waiter = first_waiter
        return number

    def task_handoff_selector_numbers(self, target, cases, *, private_reads):
        terms, selector = split_condition_captures(target, self.tick, capture_kind='wait_eval')
        if not terms:
            return self.computed_task_numbers(target, cases, private_reads=private_reads)
        return self.task_handoff_sampled_pause_numbers(selector, terms, cases, private_reads=private_reads)

    def task_handoff_sampled_pause_numbers(self, selector, terms, cases, *, private_reads):
        sampled = [((), branch, required) for branch, required in cases]
        paths = self.task_handoff_sampled_pause_paths(selector, terms, sampled, private_reads=private_reads)
        checked = self.task_handoff_bounded_paths(paths)
        self.require_task_branch_inputs(set.intersection(*(required for _, _, required in checked)))
        return {number for number, _, _ in checked}

    def task_handoff_prepared_cases(self, handoff, cases):
        if handoff.binding_depths:
            # The waiter may have a scope of its own with no preparation statements.
            scoped = zip(handoff.binding_depths, (*handoff.preparation, None), strict=True)
            groups = ((depth, [step for _, step in pending if step is not None])
                      for depth, pending in groupby(scoped, key=lambda item: item[0]))
        else:
            groups = ((len(self.frames), list(handoff.preparation)),)
        for depth, steps in groups:
            while len(self.frames) > depth:
                self.task_handoff_leave_routine(branch for branch, _ in cases)
            result = steps.pop() if steps and isinstance(steps[-1], TaskHandoffReturn) else None
            cases, branch_wait = self.task_handoff_preparation_window(steps, cases, handoff.check_branch_waits)
            if branch_wait is not None:
                break
            if result is None:
                continue
            consumer = result.destination
            if consumer is None:
                self.task_handoff_cleanup(result.cleanup, [branch for branch, _ in cases])
                continue
            paths = self.task_handoff_return_paths(result, cases)
            if isinstance(consumer, TaskPauseCapture):
                checked = self.task_handoff_bounded_paths(self.task_handoff_pause_capture_paths(consumer, paths))
                numbers = {number for number, _, _ in checked}
                return [(branch, required) for _, branch, required in checked], numbers, None
            if result.branch is not None:
                arms = self.task_handoff_result_branch_arms(result, paths)
                cases, branch_wait = self.task_handoff_branch_cases(result, arms, handoff.check_branch_waits)
                if branch_wait is not None:
                    break
                continue
            destination = self.task_handoff_destination(consumer['args'][0])
            stores = self.task_handoff_result_store_paths(destination, consumer, paths)
            cases = self.task_handoff_bounded_paths(stores)
        else:
            return cases, None, None
        target = task_pause_wait_target(branch_wait.waiter)
        active = self.task_blocks
        self.task_blocks = (*active, *branch_wait.continuation)
        try:
            numbers = self.task_handoff_selector_numbers(target, cases, private_reads=True)
        finally:
            self.task_blocks = active
        return cases, numbers, branch_wait

    def task_handoff_preparation_window(self, steps, cases, check_waits):
        if not check_waits:
            return self.task_handoff_preparation_cases(steps, cases), None
        for step in steps:
            if isinstance(step, dict) and step['kind'] in TASK_HANDOFF_STRUCTURES:
                self.tick()
                outcomes = self.task_handoff_nested_wait_paths(step, cases, depth=0)
                cases, branch_wait = self.task_handoff_wait_cases(step, outcomes)
                if branch_wait is not None:
                    return cases, branch_wait
            else:
                cases = self.task_handoff_preparation_cases((step,), cases)
        return cases, None

    def task_handoff_pop_scope(self, match):
        # Trim the projected stack. The executable stack stays intact until the
        # staged handoff reaches its checked wait.
        for offset, frame in enumerate(reversed(self.task_blocks), 1):
            self.tick()
            if match(frame):
                self.task_blocks = self.task_blocks[:-offset]
                return frame
        raise _TaskOrderUnknown()

    def task_handoff_leave_routine(self, flows):
        frame = self.frames.pop()
        self.task_handoff_pop_scope(lambda boundary: isinstance(boundary, _TaskRoutine) and boundary.frame is frame)
        for branch in flows:
            self.tick()
            self.clear_routine_storage(branch, frame['owner'])
        self.plan = self.task_frame_plan()

    def task_handoff_cleanup(self, steps, flows):
        for step in steps:
            if isinstance(step, TaskHandoffUsingExit):
                using = self.task_handoff_pop_scope(lambda frame: isinstance(frame, TaskUsingFrame)
                                                    and frame.owner == step.owner)
                for branch in flows:
                    self.tick()
                    for loc in using.bindings:
                        if path_task_storage(loc.root_spec):
                            self.task_private_path_using_binding(loc, using.node, branch)
                    self.close_task_using(branch, using)
            else:
                for branch in flows:
                    self.task_handoff_clear_counter(step, branch)

    def task_handoff_guard_indices(self, indices, *, allow_samples=False):
        return self.task_guard_indices(indices, allow_using=True, allow_samples=allow_samples)

    def task_handoff_bounded_paths(self, paths):
        cases = list(islice(paths, MAX_SERVICE_CASES + 1))
        if not cases or len(cases) > MAX_SERVICE_CASES:
            raise _TaskOrderUnknown()
        return cases

    def task_handoff_return_paths(self, result, cases):
        operand, = result.statement['args']
        expressions = (operand,)
        # Capture the result in the callee before evaluating the caller's
        # remaining operands. A parameter write can change their values.
        paths = self.task_handoff_expression_paths(
            expressions, self.task_handoff_guard_indices(expressions), cases,
        )
        captured = self.task_handoff_bounded_paths(paths)
        frame = self.frames[-1]
        checked = []
        for (value,), branch, observed in captured:
            self.checked_handoff_scalar(value)
            value = self.checked_task_scalar(frame['result'], value, result.statement, result=True)
            self.checked_handoff_scalar(value)
            checked.append(((value,), branch, observed))
        branches = [branch for _, branch, _ in checked]
        self.task_handoff_cleanup(result.cleanup, branches)
        self.task_handoff_leave_routine(branches)
        for node, previous in result.expressions:
            checked = self.task_handoff_bounded_paths(self.task_handoff_result_expression_paths(node, previous, checked))
        return checked

    def task_handoff_clear_counter(self, cleanup, flow):
        self.tick()
        counter = cleanup.counter
        # The captured cell must be safe to clear while the child runs.
        if (counter.kind not in ('local', 'variable') or counter.named_data or counter.path_slot is not None
                or counter.retains_path_record or not task_data_storage(counter.root_spec)
                or self.shared_named_storage().shares_cell(counter.key)):
            raise _TaskOrderUnknown()
        self.clear_task_counter(counter, cleanup.node, flow)

    def task_handoff_result_store_paths(self, destination, assignment, paths):
        for (value,), branch, observed in paths:
            self.checked_handoff_scalar(value)
            yield from self.task_handoff_store_paths(destination, value, assignment, branch, observed)

    def checked_handoff_scalar(self, value):
        if (not isinstance(value, _Value) or not value.complete or value.uninitialized
                or value.spec and value.spec[0] not in INDEX_SCALAR_TYPES):
            raise _TaskOrderUnknown()
        numeric_bounds = value.integer_bounds is not None or value.real_bounds is not None
        if type(value.constant) not in (int, float, str, bool) and not numeric_bounds:
            raise _TaskOrderUnknown()
        return value

    def task_handoff_pause_capture_paths(self, capture, paths):
        sampled = [((*capture.samples, self.checked_handoff_scalar(value)), branch, required)
                   for (value,), branch, required in paths]
        remaining = capture.terms[len(capture.samples) + 1:]
        yield from self.task_handoff_sampled_pause_paths(capture.selector, remaining, sampled, private_reads=True)

    def task_handoff_sampled_pause_paths(self, selector, terms, sampled, *, private_reads):
        # Model the eager captures in order before evaluating the live selector.
        for term in terms:
            paths = self.task_handoff_sample_paths(term, sampled, private_reads=private_reads)
            sampled = self.task_handoff_bounded_paths(paths)
        for samples, branch, required in sampled:
            expression = (bind_condition_samples(selector, samples, self.tick),)
            checked = self.task_handoff_guard_indices(expression, allow_samples=True)
            for (value,), outcome, observed in self.task_handoff_expression_paths(
                    expression, checked, [(branch, required)], private_reads=private_reads):
                if type(value.constant) is not int:
                    raise _TaskOrderUnknown()
                yield value.constant, outcome, observed

    def task_handoff_sample_paths(self, term, paths, *, private_reads):
        operand, = term['args']
        capture_type = term.get('capture_type')
        collection = term.get('capture_file') or term.get('capture_collection')
        _, cell = _array_dimensions(collection)
        collection_kind = (cell or (capture_type,))[0]
        if collection_kind not in ('PATH', 'QUEUE_TYPE', 'FILE'):
            collection_kind = None
        if collection and collection_kind is None:
            raise _TaskOrderUnknown()
        for samples, branch, required in paths:
            source = bind_condition_samples(operand, samples, self.tick)
            if collection_kind or capture_type in TASK_DATA_AGGREGATES:
                for value, outcome, observed in self.task_handoff_data_sample_paths(
                        source, branch, required, private_reads=private_reads, collection_kind=collection_kind):
                    if collection_kind == 'FILE':
                        self.checked_task_file_capture(collection or ['FILE'], value)
                    elif collection_kind:
                        if (not isinstance(value, (_Value, _TaskQueueValue)) or not value.spec
                                or value.spec[0] != capture_type):
                            raise _TaskOrderUnknown()
                        self.check_task_collection_capture(collection or value.spec, value)
                    elif self.checked_task_data_capture(value)[0] != capture_type:
                        raise _TaskOrderUnknown()
                    yield (*samples, value), outcome, observed
                continue
            expression = (source,)
            checked = self.task_handoff_guard_indices(expression, allow_samples=True)
            for (value,), outcome, observed in self.task_handoff_expression_paths(
                    expression, checked, [(branch, required)], private_reads=private_reads):
                yield (*samples, self.checked_handoff_scalar(value)), outcome, observed

    def task_handoff_data_sample_paths(self, source, flow, required, *, private_reads, collection_kind):
        while source['kind'] == 'group':
            source = source['args'][0]
        root, receivers = source, []
        while root['kind'] in ('field', 'index', 'group'):
            self.tick()
            receivers.append(root)
            root = root['args'][0]
        if root['kind'] == 'call':
            routine = self.plan['routines'].get(root['value'])
            # Select a PATH node in the collection evaluator, then sample its ordinary data.
            computes_path_node = collection_kind is None and routine and path_task_storage(routine['result'])
            computed = source if computes_path_node else root
            rules, scope = self.task_handoff_record_rules(computed, private_queues=collection_kind == 'QUEUE_TYPE')
            flow, required = flow.copy(), required.copy()
            value = self.task_handoff_record_value(computed, flow, required, rules, scope)
            if computed is source:
                yield value, flow, required
                return
            # The routine runs once before the selectors consume its result.
            source = dict(root, kind='wait_sample', value=value, args=[])
            for receiver in reversed(receivers):
                source = dict(receiver, args=[source, *receiver['args'][1:]])
        if source['kind'] == 'wait_sample':
            yield source['value'], flow, required
            return
        if source['kind'] not in ('name', 'field', 'index'):
            raise _TaskOrderUnknown()
        checked = self.task_handoff_guard_indices((source,), allow_samples=True)
        if checked is None:
            raise _TaskOrderUnknown()
        _, calls, projections = checked
        key = source['value'] if source['kind'] == 'name' else id(source)
        projection = projections.get(key)
        if projection is not None and projection[0]['kind'] == 'wait_sample':
            for value, branch, observed, _ in self.task_guard_sample_projection_paths(
                    projection, calls, projections, flow, required, private_reads=private_reads):
                yield value, branch, observed
            return
        storage = {'PATH': path_task_storage, 'QUEUE_TYPE': queue_task_storage, 'FILE': file_task_storage}.get(
            collection_kind, task_data_storage)
        for location, branch, observed, _ in self.task_guard_operand_locations(
                key, source, calls, projections, flow, required, private_reads=private_reads):
            if (location is None or location.kind not in ('local', 'variable') or location.named_data
                    or location.path_slot is not None or location.retains_path_record
                    or not storage(location.root_spec) or not storage(location.spec)
                    or collection_kind is None and location.spec[0] not in TASK_DATA_AGGREGATES
                    or branch.stopped or branch.opaque or branch.task_order_unknown):
                raise _TaskOrderUnknown()
            if collection_kind == 'FILE':
                if self.shared_named_storage().shares_cell(location.key):
                    raise _TaskOrderUnknown()
                yield location, branch, observed
                continue
            inputs = observed.copy()
            prior_owners, prior_observer = self.private_record_owners, self.required_input_observer
            if private_reads and prior_owners is None:
                self.private_record_owners = set()
            self.required_input_observer = inputs
            try:
                value = (self.capture_task_selected_collection(location, source, branch) if collection_kind
                         else self.read(location, source, branch, False, partial=True))
            finally:
                self.private_record_owners, self.required_input_observer = prior_owners, prior_observer
            yield value, branch, inputs

    def task_handoff_result_expression_paths(self, node, previous, cases):
        for value in previous:
            self.checked_handoff_scalar(value)
        for (value,), branch, observed in cases:
            samples = [
                dict(operand, kind='wait_sample', value=captured, args=[])
                for operand, captured in zip(node['args'], (*previous, value))
            ]
            expression = (dict(node, args=[*samples, *node['args'][len(samples):]]),)
            checked = self.task_handoff_guard_indices(expression, allow_samples=True)
            yield from self.task_handoff_expression_paths(expression, checked, [(branch, observed)])

    def task_handoff_preparation_cases(self, steps, cases, *, depth=0):
        if depth >= MAX_CALL_DEPTH:
            raise _TaskOrderUnknown()
        for step in steps:
            self.tick()
            if isinstance(step, (TaskHandoffForExit, TaskHandoffUsingExit)):
                self.task_handoff_cleanup((step,), [branch for branch, _ in cases])
                continue
            if isinstance(step, TaskHandoffLoopTest):
                paths = self.task_handoff_last_test_paths(step, cases)
            elif step['kind'] == 'assign':
                paths = self.task_handoff_assignment_paths(step, cases)
            elif step['kind'] == 'call':
                call, = step['args']
                paths = (self.task_handoff_file_seek_paths(call, cases) if call['value'] == 'SET_FILE_POS'
                         else self.task_handoff_queue_init_paths(call, cases))
            elif step['kind'] in ('if', 'select'):
                paths = self.task_handoff_branch_paths(step, cases, depth)
            elif step['kind'] == 'using':
                paths = ((branch, observed) for branch, observed, _ in
                         self.task_handoff_using_paths(step, cases, depth=depth, check_waits=False))
            elif step['kind'] in STRUCTURED_LOOPS:
                paths = ((branch, observed) for branch, observed, _ in
                         self.task_handoff_loop_paths(step, cases, depth=depth, check_waits=False))
            else:
                raise _TaskOrderUnknown()
            cases = self.task_handoff_bounded_paths(paths)
        return cases

    def task_handoff_destination(self, target):
        while target['kind'] == 'group':
            target = target['args'][0]
        if target['kind'] == 'name':
            location = self.task_handoff_slot(target)
            if location is not None:
                return target, location, None
        elif target['kind'] in ('field', 'index'):
            checked = self.task_handoff_guard_indices((target,))
            if checked is not None:
                return target, None, checked
        raise _TaskOrderUnknown()

    def task_handoff_destination_paths(self, destination, branch, required):
        target, direct, checked = destination
        if checked is None:
            paths = ((direct, branch, required, {}),)
        else:
            _, calls, projections = checked
            paths = self.task_guard_projected_paths(projections[id(target)], target, calls, projections,
                                                    branch, required, private_reads=True)
        shared = self.shared_named_storage()
        for location, selected, inputs, _ in paths:
            if (selected.stopped or selected.opaque or selected.task_order_unknown
                    or not location.spec or location.spec[0] not in SCALARS or shared.shares_cell(location.key)):
                raise _TaskOrderUnknown()
            yield location, selected, inputs

    def task_handoff_assignment_paths(self, step, cases):
        target, source = step['args']
        destination = self.task_handoff_destination(target)
        checked = self.task_handoff_guard_indices((source,))
        if checked is None:
            raise _TaskOrderUnknown()
        plan, calls, projections = checked
        for branch, required in cases:
            paths = self.task_guard_expression_paths((source,), plan, calls, projections, branch, required,
                                                     private_reads=True, keep_numeric_bounds=True)
            for (value,), candidate, observed, _ in paths:
                self.checked_handoff_scalar(value)
                # KAREL evaluates the source before the destination subscripts.
                yield from self.task_handoff_store_paths(destination, value, step, candidate, observed)

    def task_handoff_store_paths(self, destination, value, step, branch, required):
        for location, selected, inputs in self.task_handoff_destination_paths(destination, branch, required):
            stored = self.checked_task_scalar(location.spec, value, step)
            target_flow = selected.copy()
            self.write(location, stored, target_flow, step)
            yield target_flow, inputs

    def task_handoff_queue_init_paths(self, call, cases):
        if call['value'] != 'INIT_QUEUE' or queue_task_signature(self.plan, call) is None:
            raise _TaskOrderUnknown()
        target, = call['args']
        for location, selected, inputs in self.task_handoff_resource_paths(target, cases, 'QUEUE_TYPE'):
            outcome = selected.copy()
            self.apply_task_queue_call(call, (location,), outcome)
            yield outcome, inputs

    def task_handoff_file_seek_paths(self, call, cases):
        signature = file_task_signature(self.plan, call)
        if signature is None:
            raise _TaskOrderUnknown()
        target, offset, status = call['args']
        expressions = (offset,)
        checked = self.task_handoff_guard_indices(expressions)
        destination = self.task_handoff_destination(status)
        for location, selected, inputs in self.task_handoff_resource_paths(target, cases, 'FILE'):
            for (position,), candidate, observed in self.task_handoff_expression_paths(
                    expressions, checked, [(selected, inputs)]):
                if type(position.constant) is not int:
                    raise _TaskOrderUnknown()
                for output, branch, required in self.task_handoff_destination_paths(destination, candidate, observed):
                    if branch.task_file_outputs is None or output.spec != ['INTEGER']:
                        raise _TaskOrderUnknown()
                    outcome = branch.copy()
                    pending = _TaskFile(call, key=location.key, signature=signature, values=(position.constant, output))
                    self.apply_task_file_procedure(outcome, pending, branch.task_file_outputs)
                    yield outcome, required

    def task_handoff_resource_paths(self, target, cases, kind):
        while target['kind'] == 'group':
            target = target['args'][0]
        if target['kind'] not in ('name', 'index'):
            raise _TaskOrderUnknown()
        checked = self.task_handoff_guard_indices((target,))
        if checked is None:
            raise _TaskOrderUnknown()
        _, calls, projections = checked
        key = target['value'] if target['kind'] == 'name' else id(target)
        shared = self.shared_named_storage()
        storage = file_task_storage if kind == 'FILE' else queue_task_storage
        for branch, required in cases:
            for location, selected, inputs, _ in self.task_guard_operand_locations(
                    key, target, calls, projections, branch, required, private_reads=True):
                if (location is None or location.kind not in ('local', 'variable') or location.named_data
                        or location.spec != [kind] or not storage(location.root_spec) or shared.shares_cell(location.key)
                        or selected.stopped or selected.opaque or selected.task_order_unknown):
                    raise _TaskOrderUnknown()
                yield location, selected, inputs

    def task_handoff_expression_paths(self, expressions, checked, cases, *, private_reads=True,
                                      keep_numeric_bounds=True):
        if checked is None:
            raise _TaskOrderUnknown()
        plan, calls, projections = checked
        for branch, required in cases:
            paths = self.task_guard_expression_paths(
                expressions, plan, calls, projections, branch, required,
                keep_numeric_bounds=keep_numeric_bounds, private_reads=private_reads,
            )
            for values, candidate, observed, _ in paths:
                if (candidate.stopped or candidate.opaque or candidate.task_order_unknown
                        or any(not fact.complete or fact.uninitialized for fact in values)):
                    raise _TaskOrderUnknown()
                yield values, candidate, observed

    def task_handoff_result_branch_arms(self, result, paths):
        consumer = result.destination
        prefix = consumer.captured if isinstance(consumer, TaskHandoffCaseLabel) else ()
        for (value,), branch, required in paths:
            yield from self.task_handoff_branch_arms(result.branch, [(branch, required)], captured=(*prefix, value))

    def task_handoff_branch_cases(self, origin, arms, check_waits):
        if not check_waits:
            cases = (outcome for body, branch, observed in arms
                     for outcome in self.task_handoff_preparation_cases(body, [(branch, observed)], depth=1))
            return self.task_handoff_bounded_paths(cases), None
        outcomes = (outcome for body, branch, observed in arms
                    for outcome in self.task_handoff_arm_wait_paths(body, [(branch, observed)], depth=1))
        return self.task_handoff_wait_cases(origin, outcomes)

    def task_handoff_wait_cases(self, origin, paths):
        outcomes = self.task_handoff_bounded_paths(paths)
        continuation = outcomes[0][2]
        wait = TaskHandoffBranchWait(origin, continuation) if continuation else None
        for _, _, position in outcomes[1:]:
            other = TaskHandoffBranchWait(origin, position) if position else None
            if (wait is None and other is not None) or (wait is not None and not wait.same_site(other)):
                raise _DivergentTaskWaits(origin, outcomes)
        return [(branch, observed) for branch, observed, _ in outcomes], wait

    def task_handoff_arm_wait_paths(self, body, cases, *, depth, start=0):
        if depth >= MAX_CALL_DEPTH:
            raise _TaskOrderUnknown()
        for index in range(start, len(body)):
            position, step = index + 1, body[index]
            self.tick()
            if step['kind'] == 'wait':
                if task_pause_wait_target(step) is None:
                    raise _TaskOrderUnknown()
                for branch, observed in cases:
                    yield branch, observed, ((body, position),)
                return
            if step['kind'] in TASK_HANDOFF_STRUCTURES:
                outcomes = self.task_handoff_nested_wait_paths(step, cases, depth=depth)
                resumed = []
                for branch, observed, continuation in self.task_handoff_bounded_paths(outcomes):
                    if continuation:
                        yield branch, observed, ((body, position), *continuation)
                    else:
                        resumed.append((branch, observed))
                if not resumed:
                    return
                cases = resumed
            else:
                cases = self.task_handoff_preparation_cases((step,), cases, depth=depth)
        for branch, observed in cases:
            yield branch, observed, ()

    def task_handoff_nested_wait_paths(self, step, cases, *, depth):
        if step['kind'] == 'using':
            yield from self.task_handoff_using_paths(step, cases, depth=depth, check_waits=True)
        elif step['kind'] in STRUCTURED_LOOPS:
            yield from self.task_handoff_loop_paths(step, cases, depth=depth, check_waits=True)
        else:
            for body, branch, observed in self.task_handoff_branch_arms(step, cases):
                yield from self.task_handoff_arm_wait_paths(body, [(branch, observed)], depth=depth + 1)

    def task_handoff_using_paths(self, step, cases, *, depth, check_waits):
        owners = self.task_handoff.using_owners
        frame = self.new_task_using_frame(step, owner=owners.get(id(step)))
        owners[id(step)] = frame.owner
        active = self.task_blocks
        for using, branch, observed in self.task_handoff_using_bindings(frame, cases):
            self.task_blocks = (*active, using)
            try:
                if check_waits:
                    outcomes = self.task_handoff_bounded_paths(
                        self.task_handoff_arm_wait_paths(step['body'], [(branch, observed)], depth=depth + 1))
                else:
                    outcomes = [(candidate, inputs, ()) for candidate, inputs in self.task_handoff_preparation_cases(
                        step['body'], [(branch, observed)], depth=depth + 1)]
            finally:
                self.task_blocks = active
            for candidate, inputs, continuation in outcomes:
                if continuation:
                    yield candidate, inputs, (using, *continuation)
                else:
                    self.close_task_using(candidate, using)
                    yield candidate, inputs, ()

    def task_handoff_using_bindings(self, frame, cases):
        node = frame.node
        bindings = [(frame, flow, required) for flow, required in cases]
        for selector, (_, mode) in zip(node['args'], node['using_captures'], strict=True):
            if mode == 'storage_reference':
                paths = (path for using, flow, required in bindings
                         for path in self.task_handoff_using_reference_paths(selector, using, flow, required))
            elif mode == 'computed_value':
                paths = self.task_handoff_using_value_paths(selector, bindings)
            else:
                raise _TaskOrderUnknown()
            bindings = self.task_handoff_bounded_paths(paths)
        return [(replace(using, entered=True), branch, observed) for using, branch, observed in bindings]

    def task_handoff_using_value_paths(self, node, bindings):
        rules, scope = self.task_handoff_record_rules(node)
        for using, flow, required in bindings:
            branch, observed = flow.copy(), required.copy()
            value = self.task_handoff_record_value(node, branch, observed, rules, scope)
            blocks = [using]
            self.consume_task_value(blocks, branch, using, value)
            yield blocks[0], branch, observed

    def task_handoff_record_rules(self, node, *, private_queues=False):
        routine = self.frames[-1]['name'] if self.frames else None
        checked = checked_record_capture_rules(self.plan, self.linked_plans, node, self.tick, routine=routine,
                                               private_queues=private_queues)
        if checked is None:
            raise _TaskOrderUnknown()
        return checked

    def task_handoff_record_value(self, node, flow, observed, rules, scope):
        plan, frames, active = self.plan, self.frames, self.task_blocks
        prior_owners, observer = self.private_record_owners, self.required_input_observer
        blocks = list(active)
        stop_depth = len(blocks)
        results = _TaskCallResults()
        self.frames, self.task_blocks = frames.copy(), blocks
        self.private_record_owners, self.required_input_observer = set(), observed
        try:
            value = self.task_data_operand(node, flow, scope, blocks, results)
            if value is None:
                suspension = self.scheduled_segment(blocks, flow, rules, stop_depth=stop_depth)
                if suspension is not None or len(results.values) != 1:
                    raise _TaskOrderUnknown()
                value, = results.values
            if (flow.stopped or flow.opaque or flow.task_order_unknown
                    or not isinstance(value, (_Value, _TaskQueueValue))):
                raise _TaskOrderUnknown()
            return value
        finally:
            self.plan, self.frames, self.task_blocks = plan, frames, active
            self.private_record_owners, self.required_input_observer = prior_owners, observer

    def task_handoff_using_reference_paths(self, node, using, flow, required):
        root = node
        selectors = []
        while root['kind'] in ('field', 'index', 'group'):
            self.tick()
            if root['kind'] == 'index':
                selectors.append(root['args'][1:])
            root = root['args'][0]
        if root['kind'] not in ('name', 'using_ref'):
            raise _TaskOrderUnknown()
        expressions = tuple(chain.from_iterable(reversed(selectors)))
        if expressions:
            checked = self.task_handoff_guard_indices(expressions)
            paths = self.task_handoff_expression_paths(expressions, checked, [(flow, required)], keep_numeric_bounds=False)
        else:
            paths = (((), flow, required),)
        for values, branch, observed in paths:
            candidate = branch.copy()
            captured = self.task_handoff_using_reference(node, using, candidate, values)
            yield captured, candidate, observed

    def task_handoff_using_reference(self, node, using, flow, values):
        # Subscripts are already checked and cannot mutate storage. Use the same
        # reference selection and PATH rules as ordinary staged USING entry.
        samples = iter(values)
        blocks = [using]
        self.start_task_selection(blocks, flow, node, using)
        while len(blocks) > 1:
            selection = blocks[-1]
            if selection.selectors and selection.selectors[0]['kind'] == 'index':
                count = len(selection.selectors[0]['args']) - 1
                indices = tuple(islice(samples, count))
                if len(indices) != count:
                    raise _TaskOrderUnknown()
                selection = replace(selection, indices=indices)
                blocks[-1] = selection
            self.next_task_selection(blocks, flow, None, selection)
        captured, = blocks
        loc = captured.bindings[-1]
        if loc.path_slot is not None:
            raise _TaskOrderUnknown()
        if path_task_storage(loc.root_spec):
            self.task_private_path_using_binding(loc, node, flow)
        else:
            shared = self.shared_named_storage()
            if (not task_data_storage(loc.root_spec) or
                    any((*loc.key[:3], loc.parts[:depth]) in shared.aggregates
                        for depth in range(len(loc.parts) + 1))):
                raise _TaskOrderUnknown()
        return captured

    def task_handoff_branch_paths(self, step, cases, depth):
        for body, candidate, observed in self.task_handoff_branch_arms(step, cases):
            yield from self.task_handoff_preparation_cases(body, [(candidate, observed)], depth=depth + 1)

    def task_handoff_branch_arms(self, step, cases, *, captured=()):
        selecting = step['kind'] == 'select'
        labels = tuple(label for _, label in select_case_labels(step)) if selecting else ()
        expressions = (step['args'][0], *labels)[len(captured):]
        if expressions:
            paths = self.task_handoff_expression_paths(expressions, self.task_handoff_guard_indices(expressions), cases)
        else:
            paths = (((), branch, required) for branch, required in cases)
        for remaining, candidate, observed in paths:
            value, *label_values = (*captured, *remaining)
            if selecting:
                yield from self.task_handoff_select_arms(
                    step, value, labels, label_values, candidate, observed, captured=bool(captured))
            else:
                if type(value.constant) is not bool:
                    raise _TaskOrderUnknown()
                body = step['body'] if value.constant else step['alternate']
                yield body, candidate, observed

    def task_handoff_select_arms(self, step, value, labels, values, flow, observed, *, captured):
        checked = self.checked_task_select_labels(step, value, iter(values))
        location, projection = None, None
        fallback_arm = None
        paths = ((value, checked, flow),)
        if not captured:
            if value.constant is UNKNOWN:
                # All operands were just evaluated as read-only private expressions.
                location, projection = self.task_select_source_projection(step['args'][0], flow)
            selector_key = self.task_numeric_select_source_key(location, projection)
            indices, fallback_arm = self.task_distinct_select_label_indices(
                labels, checked, selector_key, lambda label: self.task_numeric_select_expression_key(label, flow))
            labels = tuple(labels[index] for index in indices)
            values = tuple(values[index] for index in indices)
            checked = tuple(checked[index] for index in indices)
            if value.constant is UNKNOWN:
                shared = self.task_shared_integer_select_paths(location, projection, labels, values, checked, flow)
                if shared is not None:
                    source_paths, default_arm = shared
                    if default_arm is None:
                        default_arm = fallback_arm
                    for path in source_paths:
                        arm = path.arm if path.arm is not None else default_arm
                        if arm is None and not step['has_else']:
                            raise _TaskOrderUnknown()
                        branch = flow.copy()
                        self.refine_task_select_value(branch, location, path)
                        body = step['alternate'] if arm is None else step['args'][1][arm][2]
                        yield body, branch, observed
                    return
            paths = self.task_handoff_select_value_paths(value, location, projection, labels, values, checked, flow)
        for selected, branch_labels, candidate in paths:
            arms = self.task_select_arms(step, branch_labels, ((selected, candidate, observed),),
                                         location=location, projection=projection, refine=not captured,
                                         fallback_arm=fallback_arm)
            for frames, branch, inputs in arms:
                (body, _), = frames
                yield body, branch, inputs

    def task_distinct_select_label_indices(self, labels, checked, selector_key, source_key):
        # Dispatch only the first comparison to each stable source. Operands
        # have already been evaluated, including those past a guaranteed match.
        distinct = []
        compared = set()
        for index, (label, (arm, _)) in enumerate(zip(labels, checked, strict=True)):
            self.tick()
            key = source_key(label)
            if key is not None:
                if key == selector_key:
                    return distinct, arm
                if key in compared:
                    continue
                compared.add(key)
            distinct.append(index)
        return distinct, None

    def task_shared_integer_select_paths(self, location, projection, labels, values, checked, flow):
        if location is None or location.spec[0] not in INTEGRAL_TYPES:
            return None
        selector_key = self.task_numeric_select_source_key(location, projection)
        if selector_key is None:
            return None
        fact = with_integer_storage_bounds(self.storage_read_fact(location, flow, True))
        return self.task_affine_integer_select_paths(
            fact, selector_key, labels, values, checked, lambda label: self.task_numeric_select_expression_key(label, flow))

    def task_affine_integer_select_paths(self, fact, selector_key, labels, values, checked, source_key):
        bounds = integer_value_bounds(fact)
        if bounds is None:
            return None
        selector_source, projection = selector_key

        def projections():
            for label, value, (arm, _) in zip(labels, values, checked, strict=True):
                if value.constant is not UNKNOWN:
                    yield arm, (0, value.constant)
                    continue
                key = source_key(label)
                if (key is None or key[0] != selector_source or value.spec is None
                        or value.spec[0] not in INTEGRAL_TYPES):
                    yield arm, None
                else:
                    yield arm, key[1]

        return affine_select_paths(projection, projections(), bounds=bounds,
                                   choices=scalar_options(fact), tick=self.tick)

    def task_handoff_select_value_paths(self, value, location, projection, labels, values, checked, flow):
        if value.constant is not UNKNOWN:
            for branch_labels, branch in self.task_handoff_select_label_paths(
                    value.constant, labels, values, checked, flow):
                yield value, branch_labels, branch
            return
        kind = self.task_select_kind(value)
        if kind in ('REAL', *INTEGRAL_TYPES) and any(label.constant is UNKNOWN for label in values):
            choices = self.bounded_task_select_choices(value, kind)
            if choices:
                paths = self.task_handoff_finite_select_paths(value, choices, location, projection,
                                                               labels, values, checked, flow)
                refined = tuple(islice(paths, MAX_SERVICE_CASES + 1))
                if len(refined) <= MAX_SERVICE_CASES:
                    yield from refined
                    return
        yield value, checked, flow

    def task_handoff_finite_select_paths(self, value, choices, location, projection, labels, values, checked, flow):
        for choice in choices:
            self.tick()
            selected = replace(value, constant=choice, scalar_choices=())
            branch = flow.copy()
            self.refine_task_select_value(branch, location, SelectPath(None, (choice,)), projection=projection)
            for branch_labels, candidate in self.task_handoff_select_label_paths(
                    choice, labels, values, checked, branch):
                yield selected, branch_labels, candidate

    def task_handoff_select_label_paths(self, selector, labels, values, checked, flow):
        if type(selector) not in (int, float):
            yield checked, flow
            return
        partitions = {}
        for index, (label, value, (arm, choices)) in enumerate(zip(labels, values, checked, strict=True)):
            if value.constant is not UNKNOWN:
                if selector in choices:
                    break
                continue
            source, projection = self.task_select_source_projection(label, flow)
            source_kind = source.spec[0] if source is not None else None
            value_kind = value.spec[0] if value.spec else None
            if not (source_kind in INTEGRAL_TYPES and value_kind in INTEGRAL_TYPES
                    or source_kind == value_kind == 'REAL'):
                yield checked, flow
                return
            paths = self.task_case_match_paths(value, label, selector=selector, category='NUMERIC', arm=arm)
            if projection is not None:
                paths = tuple(self.project_integer_select_path(path, *projection) for path in paths)
            partitions[index] = source, paths
        if not partitions:
            yield checked, flow
            return

        remaining = [flow]
        for index, (arm, choices) in enumerate(checked):
            if index not in partitions:
                if selector in choices:
                    for branch in remaining:
                        yield ((arm, (selector,)),), branch
                    return
                continue
            source, paths = partitions[index]
            misses = []
            for candidate in remaining:
                for path in paths:
                    self.tick()
                    branch = self.intersect_task_case_source(candidate, source, path)
                    if branch is None:
                        continue
                    if path.arm is not None:
                        yield ((arm, (selector,)),), branch
                    else:
                        misses.append(branch)
                        if len(misses) > MAX_SERVICE_CASES:
                            raise _TaskOrderUnknown()
            remaining = misses
            if not remaining:
                return
        for branch in remaining:
            yield (), branch

    def intersect_task_case_source(self, flow, source, path):
        # Several read-only labels can constrain the same cell.
        fact = self.storage_read_fact(source, flow, True)
        real = source.spec[0] == 'REAL'
        bounds = real_value_bounds(fact) if real else integer_value_bounds(fact)
        if bounds is None:
            raise _TaskOrderUnknown()
        lower, upper = bounds
        current_choices = scalar_options(fact, real=real)
        if path.choices:
            choices = tuple(item for item in path.choices
                            if lower <= item <= upper and (not current_choices or item in current_choices))
            if not choices:
                return None
            interval = None
        else:
            first, last = path.real_interval if real else path.interval
            lower, upper = max(lower, first), min(upper, last)
            choices = tuple(item for item in current_choices if lower <= item <= upper)
            if lower > upper or (current_choices and not choices):
                return None
            interval = lower, upper
        branch = flow.copy()
        self.refine_task_branch_value(branch, source, choices, interval)
        return branch

    def task_handoff_for_paths(self, node, cases, *, depth, check_waits):
        for counter, values, candidate, observed in self.task_handoff_for_bounds(node, cases):
            frame = TaskLoopFrame(node, counter=counter, values=values)
            yield from self.task_handoff_for_iterations(
                frame, [(candidate, observed)], depth=depth, check_waits=check_waits)

    def task_handoff_for_iterations(self, frame, cases, *, depth, check_waits):
        counter, node = frame.counter, frame.node
        if counter is None or frame.values is None:
            raise _TaskOrderUnknown()
        remaining = frame.values[frame.iterations:]
        for iterations, number in enumerate(remaining, frame.iterations + 1):
            self.tick(len(cases))
            for branch, _ in cases:
                self.write(counter, _Value(number, spec=counter.spec), branch, node)
            loop = replace(frame, iterations=iterations)
            cases = yield from self.task_handoff_loop_body_paths(loop, cases, depth=depth, check_waits=check_waits)
            if not cases:
                break
        for branch, required in cases:
            self.clear_task_counter(counter, node, branch)
            yield branch, required, ()

    def task_handoff_for_counters(self, node, cases):
        target = node['args'][0]
        destination = self.task_handoff_destination(target)
        guarded = node.get('for_guard') is not None
        for branch, required in cases:
            if guarded and not self.check_entry_for_guard(node, branch):
                raise _TaskOrderUnknown()
            for counter, selected, observed in self.task_handoff_destination_paths(destination, branch, required):
                if counter.spec[0] not in INTEGRAL_TYPES or (counter.parts and 'for_guard' not in node):
                    raise _TaskOrderUnknown()
                if guarded and not self.check_entry_for_guard(node, selected, selected=counter):
                    raise _TaskOrderUnknown()
                yield counter, selected, observed

    def task_handoff_for_bounds(self, node, cases):
        _, initial, final, _ = node['args']
        first = (initial,)
        last = (final,)
        first_plan = self.task_handoff_guard_indices(first)
        last_plan = self.task_handoff_guard_indices(last)
        try:
            # Resolve the counter reference before either bound and keep it through cleanup.
            for counter, selected, inputs in self.task_handoff_for_counters(node, cases):
                beginnings = self.task_handoff_expression_paths(first, first_plan, [(selected, inputs)])
                for (value,), candidate, observed in beginnings:
                    start = rt.for_bound(tuple_spec(counter.spec), value.constant, initial.get('line'))
                    initialized = candidate.copy()
                    self.write(counter, _Value(start, spec=counter.spec), initialized, node)
                    endings = self.task_handoff_expression_paths(last, last_plan, [(initialized, observed)])
                    for (bound,), branch, required in endings:
                        stop = rt.for_bound(tuple_spec(counter.spec), bound.constant, final.get('line'))
                        start, step, count = self.for_range_bounds(node, branch, counter, stop)
                        if count is None or count > MAX_LOOP_ITERATIONS:
                            raise _TaskOrderUnknown()
                        yield counter, range(start, start + step * count, step), branch.copy(), required
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None

    def task_handoff_loop_paths(self, node, cases, *, depth, check_waits):
        if node['kind'] == 'for':
            yield from self.task_handoff_for_paths(node, cases, depth=depth, check_waits=check_waits)
            return
        frame = TaskLoopFrame(node)
        if node['kind'] == 'repeat':
            frame = replace(frame, iterations=1)
            cases = yield from self.task_handoff_loop_body_paths(frame, cases, depth=depth, check_waits=check_waits)
        if cases:
            yield from self.task_handoff_loop_resume_paths(frame, cases, depth=depth, check_waits=check_waits)

    def task_handoff_loop_resume_paths(self, frame, cases, *, depth, check_waits):
        kind = frame.node['kind']
        if kind == 'for':
            yield from self.task_handoff_for_iterations(frame, cases, depth=depth, check_waits=check_waits)
        elif kind == 'repeat' and frame.iterations == 1 and frame.repeat_predicate is None:
            for test, paths in self.task_handoff_repeat_tests(frame.node['args'][0], cases):
                loop = replace(frame, repeat_predicate=test, staged_repeat_test=True)
                yield from self.task_handoff_loop_test_paths(loop, paths, depth=depth, check_waits=check_waits)
        else:
            yield from self.task_handoff_loop_test_paths(frame, cases, depth=depth, check_waits=check_waits)

    def task_handoff_loop_body_paths(self, loop, cases, *, depth, check_waits):
        body = loop.node['body']
        active = self.task_blocks
        self.task_blocks = (*active, loop)
        try:
            if not check_waits:
                return self.task_handoff_preparation_cases(body, cases, depth=depth + 1)
            outcomes = self.task_handoff_bounded_paths(self.task_handoff_arm_wait_paths(body, cases, depth=depth + 1))
        finally:
            self.task_blocks = active
        resumed = []
        for branch, observed, continuation in outcomes:
            if continuation:
                yield branch, observed, (loop, *continuation)
            else:
                resumed.append((branch, observed))
        return resumed

    def task_handoff_repeat_tests(self, predicate, cases):
        captures, live = split_condition_captures(predicate, self.tick)
        if not captures:
            yield predicate, cases
            return
        sampled = [((), branch, required) for branch, required in cases]
        # EVAL operands run after the first body, before the live Boolean test.
        for capture in captures:
            kind = capture.get('capture_type')
            if (kind not in INDEX_SCALAR_TYPES and kind not in TASK_DATA_AGGREGATES
                    and kind not in ('PATH', 'QUEUE_TYPE', 'FILE')):
                raise _TaskOrderUnknown()
            sampled = self.task_handoff_bounded_paths(
                self.task_handoff_sample_paths(capture, sampled, private_reads=True))
        for samples, branch, required in sampled:
            yield bind_condition_samples(live, samples, self.tick), [(branch, required)]

    def task_handoff_last_test_paths(self, step, cases):
        tests = (self.task_handoff_repeat_tests(step.predicate, cases) if step.capture_pending
                 else ((step.predicate, cases),))
        for predicate, paths in tests:
            expression = (predicate,)
            checked = self.task_handoff_guard_indices(expression, allow_samples=step.exit_value)
            for (value,), branch, required in self.task_handoff_expression_paths(expression, checked, paths):
                if value.constant is not step.exit_value:
                    raise _TaskOrderUnknown()
                yield branch, required

    def task_handoff_loop_test_paths(self, frame, cases, *, depth, check_waits):
        repeat = frame.node['kind'] == 'repeat'
        expression = (frame.repeat_predicate or frame.node['args'][0],)
        checked = self.task_handoff_guard_indices(expression, allow_samples=repeat)
        if checked is None:
            raise _TaskOrderUnknown()
        for iterations in range(frame.iterations, MAX_LOOP_ITERATIONS + 1):
            self.tick()
            continuing = []
            for (value,), candidate, observed in self.task_handoff_expression_paths(expression, checked, cases):
                if type(value.constant) is not bool:
                    raise _TaskOrderUnknown()
                if value.constant == repeat:
                    yield candidate, observed, ()
                else:
                    continuing.append((candidate, observed))
                    if len(continuing) > MAX_SERVICE_CASES:
                        raise _TaskOrderUnknown()
            if not continuing:
                return
            if iterations == MAX_LOOP_ITERATIONS:
                raise _TaskOrderUnknown()
            loop = replace(frame, iterations=iterations + 1)
            cases = yield from self.task_handoff_loop_body_paths(loop, continuing, depth=depth, check_waits=check_waits)
            if not cases:
                return

    def observe_current_task_wait(self, node, flow):
        if (not self.track_tasks or len(self.task_roots) != 1 or not flow.paused_tasks
                or flow.handlers or not self.teach_stable(flow)):
            return False
        target = task_pause_wait_target(node)
        if target is None:
            return False
        numbers = self.simple_pause_wait_numbers(target, flow)
        if not numbers and self.checked_entry_segment:
            numbers = self.computed_task_numbers(target, ((flow, set()),))
        if not numbers or not all(self.task_has_current_pause(number, flow) for number in numbers):
            return False
        self.unresolved_at('task-wait', 'The child pause depends on scheduler admission', node)
        return True

    def simple_pause_wait_numbers(self, target, flow):
        selector = task_scalar_operand(target)
        if selector is None:
            return ()
        safe, number = self.task_handoff_value(selector, flow, {})
        if not safe:
            return ()
        if number is not UNKNOWN:
            return (number,)
        loc = self.task_handoff_slot(selector)
        return flow.scalar_choices.get(loc.key, ()) if loc is not None and loc.key in flow.defined else ()

    def task_has_current_pause(self, number, flow):
        self.tick()
        if type(number) is not int or not 1 <= number <= len(self.task_numbers):
            return False
        cursor = flow.paused_tasks.get(self.task_numbers[number - 1], UNKNOWN)
        return cursor is None or isinstance(cursor, _Suspension) and cursor.handoff_generation is not None

    def computed_task_numbers(self, target, cases, *, private_reads=False, allow_samples=False):
        checked = self.task_handoff_guard_indices((target,), allow_samples=allow_samples)
        if checked is None:
            raise _TaskOrderUnknown()
        plan, calls, projections = checked
        common = None
        numbers = set()
        count = 0
        for flow, required in cases:
            paths = self.task_guard_expression_paths((target,), plan, calls, projections, flow.copy(), required,
                                                     private_reads=private_reads, keep_numeric_bounds=True)
            for (value,), branch, observed, _ in paths:
                count += 1
                if (count > MAX_SERVICE_CASES or branch.stopped or branch.opaque or branch.task_order_unknown
                        or not value.complete or value.uninitialized or type(value.constant) is not int):
                    raise _TaskOrderUnknown()
                numbers.add(value.constant)
                common = observed if common is None else common & observed
        if common is None:
            raise _TaskOrderUnknown()
        self.require_task_branch_inputs(common)
        return numbers

    def matching_task_handoff(self, node, name, flow, status, *, parked_entry=False):
        handoff = self.task_handoff
        if (handoff is None or handoff.request is not node or not self.teach_stable(flow) or flow.handlers
                or node['kind'] == 'call' and (status is None or status.path_slot is not None
                                               or status.kind not in ('variable', 'local', 'created-variable'))):
            return None
        shared = self.shared_named_storage()
        if status is not None and shared.shares_cell(status.key):
            return None
        simple_window = not (handoff.binding_depths or handoff.check_branch_waits)
        if shared.active and simple_window:
            for step in handoff.preparation:
                self.tick()
                if not isinstance(step, dict) or step['kind'] != 'assign':
                    continue
                target, source = step['args']
                operand = task_scalar_operand(source)
                for cell in (target, operand):
                    location = self.task_handoff_slot(cell) if cell is not None and cell['kind'] == 'name' else None
                    if location is not None and shared.shares_cell(location.key):
                        return None
        if handoff.waiter is None and not handoff.check_branch_waits:
            return handoff
        # The running child can change shared storage between wait samples.
        selector = task_scalar_operand(handoff.selector)
        if (shared.active and simple_window and not parked_entry
                and selector is not None and selector['kind'] == 'name'):
            location = self.task_handoff_slot(selector)
            if location is not None and shared.shares_cell(location.key):
                return None
        number = self.task_handoff_number(handoff, flow, status, parked_entry=parked_entry)
        if type(number) is int and 1 <= number <= len(self.task_numbers) and self.task_numbers[number - 1] == name:
            return handoff
        return None

    def task_request(self, operation, values, node, flow, *, status=None):
        plan = self.task_target(operation, values[0], node)
        if plan is None:
            self.opaque(flow)
            return False
        name = plan['program']
        if operation != 'RUN_TASK':
            handoff = self.matching_task_handoff(node, name, flow, status)
            return self.continue_task(operation, plan, node, flow, handoff=handoff)

        hint, pause, motion, mask = values[1:5]
        checked_request = (self.track_tasks and not flow.task_order_unknown and type(hint) is int and hint >= 0
                           and type(pause) is bool and motion is False and type(mask) is int and mask == 0)
        fresh = checked_request and name not in flow.requested_tasks
        parked_entry = fresh and pause and plan.get('entry_checkpoint') is True
        pending = self.task_handoff
        unwind = (TaskHandoffForExit, TaskHandoffLoopTest, TaskHandoffUsingExit)
        if (parked_entry and pending is not None and pending.request is node
                and (pending.binding_depths or pending.check_branch_waits
                     or any(isinstance(step, unwind) for step in pending.preparation))):
            # Let ordinary caller execution unwind frames or enter the branch.
            # The parked child cannot observe these intervening writes.
            pending.parked_at_entry = True
            handoff = None
        else:
            handoff = self.matching_task_handoff(node, name, flow, status, parked_entry=parked_entry)
        if self.checked_entry_segment and handoff is None and not parked_entry:
            raise _TaskOrderUnknown()
        flow.requested_tasks.add(name)
        if parked_entry:
            flow.paused_tasks[name] = None
            if handoff is not None and handoff.waiter is not None:
                handoff.reached = True
            self.unresolved_at('task-scheduling', 'Paused entry for '+name+' depends on scheduler admission', node)
            return True
        if name in flow.paused_tasks:
            return self.continue_task(operation, plan, node, flow, segment=checked_request, handoff=handoff)

        self.unresolved_at('task-scheduling', 'RUN_TASK timing, admission and shared effects require review: '+name, node)
        return self.start_task_body(plan, flow, segment=fresh and pause is False, handoff=handoff)

    def continue_task(self, operation, plan, node, flow, *, segment=True, handoff=None):
        name = plan['program']
        if name not in flow.paused_tasks or flow.task_order_unknown:
            self.unresolved_at('task-continuation', operation+' depends on a live suspended frame: '+name, node)
            self.opaque(flow)
            return False

        suspension = flow.paused_tasks.pop(name)
        point = 'a paused entry' if suspension is None else 'an explicit in-body pause'
        self.unresolved_at('task-continuation', operation+' may resume '+point+' after scheduler admission: '+name, node)
        return self.start_task_body(plan, flow, suspension, segment=segment, handoff=handoff)

    def bounded_task_segment(self, plan, segment=None):
        key = plan['program'], segment
        if key not in self.segmentable:
            self.segmentable[key] = bounded_child(
                plan, self.linked_plans, self.tick, segment=segment,
                predefined_files=getattr(self.saved_bindings, 'predefined_files', ()))
        return self.segmentable[key]

    def terminal_task_handoff(self, flow):
        # Entry cleanup may run before or during this last child slice.
        owners = flow.teach.handle_owners()
        return None not in owners and self.task_roots[-1] not in owners

    def synchronized_task_segment(self, plan, suspension, handoff, flow):
        if suspension is not None and len(suspension.blocks) != 1:
            return None
        start = suspension.blocks[0][1] if suspension is not None else 0
        end = len(plan['body'])
        for index in range(start, end):
            self.tick()
            if explicit_pause(plan['body'][index]):
                return (start, index + 1) if handoff.waiter is not None else None
        return (start, end) if handoff.waiter is None and self.terminal_task_handoff(flow) else None

    def start_task_body(self, plan, flow, suspension=None, *, segment, handoff):
        name = plan['program']
        synchronized = False
        rules = None
        nested = suspension is not None and (
            len(suspension.blocks) > 1 or any(path.continuation for path in suspension.path_outcomes))
        if segment and handoff is not None:
            target = None
            if suspension is None or not suspension.path_outcomes:
                target = self.synchronized_task_segment(plan, suspension, handoff, flow)
            synchronized = target is not None and self.bounded_task_segment(plan, target) is not None
            if not synchronized and (handoff.waiter is not None
                                     or suspension is not None and self.terminal_task_handoff(flow)):
                rules = structured_child(
                    plan, self.linked_plans, self.tick, predefined_files=getattr(self.saved_bindings, 'predefined_files', ()))
                synchronized = rules is not None
        named = self.shared_named_storage() if segment else None
        if synchronized or (segment and not nested and self.bounded_task_segment(plan) == 'scalar'
                            and not any(key[1] == name for key in chain(named.cells, named.whole_paths, named.queues))):
            caller = flow if synchronized else None
            cursor, child = self.scheduled_body(plan, segment=True, suspension=suspension, shared=caller, rules=rules)
            if synchronized:
                expected_pause = handoff.waiter is not None
                if (child.opaque or child.task_order_unknown
                        or rules is not None and (cursor is not None) != expected_pause):
                    raise _TaskOrderUnknown()
                self.task_handoff_generation += 1
                flow.teach = child.teach
                flow.program_attributes = child.program_attributes
                flow.task_file_outputs = child.task_file_outputs
                self.copy_task_registers(child, flow)
                self.copy_task_named_storage(child, flow)
                if cursor is None:
                    self.tick(len(flow.teach.handles or ()))
                    flow.teach.release_owner(name)
                    flow.stopped = child.stopped
                else:
                    handoff.reached = True
                    cursor = replace(cursor, handoff_generation=self.task_handoff_generation)
            if cursor is not None:
                flow.paused_tasks[name] = cursor
            return True
        if suspension is not None:
            # Revisit previous slices as well when the original cursor no
            # longer establishes which portion may run.
            raise _TaskOrderUnknown()
        self.opaque(flow)
        self.scheduled_body(plan, path_orders=flow.path_orders)
        return False

    def scheduled_body(self, plan, *, segment=False, suspension=None, path_orders=None, shared=None, rules=None):
        depth = self.suspended_depth + len(self.frames) + 1
        caller_plan, caller_roots, caller_depth = self.plan, self.task_roots, self.suspended_depth
        caller_frames, caller_exits, caller_values = self.frames, self.exits, self.capture_values
        caller_entry_segment, caller_checked_segment = self.checked_entry_segment, self.checked_child_segment
        caller_blocks = self.task_blocks
        self.checked_entry_segment = False
        self.checked_child_segment = rules is not None
        self.task_blocks = ()
        self.plan, self.task_roots, self.suspended_depth = plan, (*caller_roots, plan['program']), depth
        self.frames, self.exits, self.capture_values = [], [], {}
        try:
            if not segment:
                self.block(plan['body'], _Flow(task_order_unknown=True, path_orders=dict.fromkeys(path_orders or ())), True)
                return None, None
            child = suspension.flow.copy() if suspension is not None else _Flow()
            if shared is not None:
                if suspension is not None:
                    self.check_task_path_resume(suspension, shared)
                self.refresh_task_shared(child, shared, resumed=suspension is not None)
            blocks = list(suspension.blocks) if suspension is not None else [(plan['body'], 0)]
            self.task_blocks = blocks
            self.frames = [block.frame for block in blocks if isinstance(block, _TaskRoutine)]
            self.plan = self.task_frame_plan()
            if suspension is not None and suspension.path_outcomes and shared is not None:
                cursor = self.resume_task_paths(blocks, child, rules, suspension, shared)
                if cursor is not None:
                    return cursor, child
            cursor = self.scheduled_segment(blocks, child, rules)
            return cursor, child
        finally:
            self.plan, self.task_roots, self.suspended_depth = caller_plan, caller_roots, caller_depth
            self.frames, self.exits, self.capture_values = caller_frames, caller_exits, caller_values
            self.checked_entry_segment, self.checked_child_segment = caller_entry_segment, caller_checked_segment
            self.task_blocks = caller_blocks

    def check_task_path_resume(self, suspension, shared):
        # A replaced descriptor can leave an earlier operand pointing at a
        # detached record. Resume this layout only at a statement boundary.
        paths = self.shared_named_storage().whole_paths
        self.tick(len(paths))
        if any(self.task_shared_path_changed(key, suspension.flow, shared) for key in paths):
            captures = chain(suspension.blocks, *(item.continuation for item in suspension.path_outcomes))
            if any(not isinstance(frame, tuple) for frame in captures):
                raise _TaskOrderUnknown()

    def refresh_task_shared(self, child, shared, *, resumed, retained_paths=frozenset(), retained_queues=frozenset()):
        child.teach = shared.teach.copy()
        child.program_attributes = shared.program_attributes.copy()
        child.requested_tasks = shared.requested_tasks.copy()
        child.task_file_outputs = shared.task_file_outputs
        self.copy_task_registers(shared, child)
        named = self.shared_named_storage()
        if named.active:
            # The child can see parent writes only to the admitted cells.
            owner = self.task_roots[-1]
            self.tick(len(shared.maybe) + len(shared.path_orders) + len(shared.record_storage))
            changed_queues = shared.task_queues if named.queues else ()
            self.tick(len(changed_queues))
            changed = chain(shared.maybe, shared.path_orders, changed_queues,
                            (key for key in shared.record_storage if key not in named.containers))
            if (shared.path_shape_unknown or any(
                    key is not None and key[:2] == ('variable', owner) and not named.shares_cell(key)
                    for key in changed)):
                raise _TaskOrderUnknown()
            self.copy_task_named_storage(shared, child, retained_paths=retained_paths, retained_queues=retained_queues)
        if resumed:
            # Another task can change a live port during the pause. Booleans
            # already stored in the child's variables keep their own values.
            self.invalidate_bank_constants('port', child)
            child.port_simulation = {None: UNKNOWN}

    def shared_named_storage(self):
        if self.task_named_storage is None:
            addresses, regions, paths, whole, queue_cells = (
                task_named_storage_addresses(self.linked_plans or {}, self.tick, limit=MAX_FACTS)
                if self.track_tasks else ((), (), (), (), ())
            )
            cells = frozenset(('variable', *address) for address in addresses)
            aggregates = frozenset(('variable', *region) for region in regions)
            whole_paths = frozenset(('variable', *path) for path in whole)
            queues = frozenset(('variable', *key) for key in queue_cells)
            containers = frozenset((*key[:3], key[3][:depth]) for key in chain(cells, whole_paths, queues)
                                   for depth in range(len(key[3])))
            paths = frozenset(('variable', *path) for path in paths) - whole_paths
            depths = {key[:3]: len(key[3]) for key in whole_paths}
            self.task_named_storage = _SharedNamedStorage(cells, aggregates, containers, paths, whole_paths,
                                                           depths, queues)
        return self.task_named_storage

    def copy_task_named_storage(self, source, destination, *, retained_paths=frozenset(), retained_queues=frozenset()):
        shared = self.shared_named_storage()
        if not shared.active:
            return
        if shared.paths:
            self.check_task_named_path_layout(source, shared)
            self.check_task_named_path_layout(destination, shared)
        # A whole-record replacement can make a captured member address invalid.
        self.tick(len(shared.containers))
        containers = [key for key in shared.containers if not shared.whole_path_member(key)]
        for key in containers:
            if source.record_storage.get(key, True) is not True or destination.record_storage.get(key, True) is not True:
                raise _TaskOrderUnknown()
        if retained_paths:
            self.tick(len(shared.cells))
            shared = replace(shared, whole_paths=shared.whole_paths - retained_paths,
                             cells=frozenset(key for key in shared.cells
                                             if shared.whole_path_key(key) not in retained_paths))
        if retained_queues:
            shared = replace(shared, queues=shared.queues - retained_queues)
        if shared.whole_paths:
            self.copy_task_whole_paths(source, destination, shared)
        self.tick(len(shared.queues))
        for key in shared.queues:
            if key in source.task_queues:
                destination.task_queues[key] = source.task_queues[key]
            else:
                destination.task_queues.pop(key, None)
        for key in containers:
            if key in source.record_storage:
                destination.record_storage[key] = True
            else:
                destination.record_storage.pop(key, None)
        self.retire_scalar_facts(destination, shared.cells)
        self.copy_task_scalar_facts(source, destination, shared.shares_cell)
        self.tick(len(source.variable_entries))
        destination.variable_entries = source.variable_entries.copy()
        destination.next_variable_entry = source.next_variable_entry

    def copy_task_whole_paths(self, source, destination, shared):
        """Refresh layout, or just lengths when the record identities differ."""
        for flow in (source, destination):
            self.tick(len(shared.whole_paths) + len(flow.retired_paths))
            if (flow.path_shape_unknown or None in flow.path_orders
                    or any(shared.whole_path_member(key) for key, _ in flow.retired_paths)):
                raise _TaskOrderUnknown()
            for key in shared.whole_paths.intersection(flow.path_orders):
                order = flow.path_orders[key]
                if order is None:
                    joined = flow.joined_paths.get(key)
                    if joined is None or not joined.lengths:
                        raise _TaskOrderUnknown()
                    continue
                if order.detached or order.retired_slots:
                    raise _TaskOrderUnknown()
                self.tick(len(order.nodes))
        for key in shared.whole_paths:
            if self.task_shared_path_changed(key, source, destination):
                if any(True for _ in self.active_path_borrows(_Location(*key))):
                    raise _TaskOrderUnknown()
        # A shared PATH can have different physical record identities after a copy.
        comparisons = chain.from_iterable(chain(destination.string_relations, destination.string_orders))
        captured = (loc.key for loc in destination.select_sources.values() if isinstance(loc, _Location))
        self.retire_scalar_facts(destination, {key for key in chain(comparisons, captured)
                                               if shared.whole_path_member(key)})
        for key in shared.whole_paths:
            if key in source.path_orders:
                destination.path_orders[key] = source.path_orders[key]
            else:
                destination.path_orders.pop(key, None)
            if key in source.joined_paths:
                destination.joined_paths[key] = source.joined_paths[key]
            else:
                destination.joined_paths.pop(key, None)
        self.tick(len(source.record_storage) + len(destination.record_storage))
        destination.record_storage = {
            key: value for key, value in destination.record_storage.items() if not shared.whole_path_member(key)
        } | {key: value for key, value in source.record_storage.items() if shared.whole_path_member(key)}
        self.tick(len(source.changed_path_aggregates) + len(destination.changed_path_aggregates))
        destination.changed_path_aggregates = {
            key for key in destination.changed_path_aggregates if not shared.whole_path_member(key)
        } | {key for key in source.changed_path_aggregates if shared.whole_path_member(key)}

    @staticmethod
    def task_shared_path_changed(key, left, right):
        order = left.path_orders.get(key)
        # With only lengths, equality of the counts cannot establish identity.
        return (order != right.path_orders.get(key)
                or order is None and left.joined_paths.get(key) is not right.joined_paths.get(key))

    def shared_saved_path(self, location, flow):
        return (not (flow.opaque or flow.path_shape_unknown or flow.task_order_unknown)
                and (location.key in self.shared_named_storage().paths
                     or location.key in self.shared_named_storage().whole_paths)
                and location.key not in flow.path_orders and None not in flow.path_orders)

    def check_task_named_path_layout(self, flow, shared):
        """Copy saved record facts only while their physical positions are stable."""
        self.tick(len(shared.paths) + len(flow.maybe) + len(flow.changed_path_aggregates))
        if flow.path_shape_unknown or None in flow.path_orders or any(path in flow.path_orders for path in shared.paths):
            raise _TaskOrderUnknown()
        depths = {key[:3]: len(key[3]) for key in shared.paths}
        for key in chain((key for key in flow.maybe if key not in shared.cells), flow.changed_path_aggregates):
            depth = depths.get(key[:3])
            if depth is not None and (*key[:3], key[3][:depth]) in shared.paths:
                raise _TaskOrderUnknown()

    def copy_task_registers(self, source, destination):
        """Refresh shared bank facts while preserving task-local variables."""
        if not any(getattr(self.saved_bindings, bank, None) is not None for bank in ('numeric', 'strings')):
            return
        self.copy_task_scalar_facts(source, destination, lambda key: key[0] in ('numeric_register', 'string_register'))
        destination.numeric_kinds = source.numeric_kinds.copy()

    def copy_task_scalar_facts(self, source, destination, shared):
        for field in ('defined', 'assigned', 'maybe', 'uninitialized'):
            old, current = getattr(destination, field), getattr(source, field)
            self.tick(len(old) + len(current))
            setattr(destination, field, {key for key in old if not shared(key)} | {key for key in current if shared(key)})
        for field in ('constants', 'scalar_choices', 'integer_bounds', 'real_bounds', 'string_exclusions',
                      'string_ranges'):
            old, current = getattr(destination, field), getattr(source, field)
            self.tick(len(old) + len(current))
            setattr(destination, field, {key: value for key, value in old.items() if not shared(key)}
                    | {key: value for key, value in current.items() if shared(key)})
        # A shared scalar update must not combine two different bases.
        for key in source.position_bases.keys() | destination.position_bases.keys():
            covered = tuple(shared((*key[:3], part)) for part in position_basis_paths(key[3][:-2]))
            if all(covered) and key in source.position_bases:
                destination.position_bases[key] = source.position_bases[key]
            elif any(covered):
                destination.position_bases.pop(key, None)

    def discover_staged_entry(self, flow, rules):
        """Attempt a synchronous entry with checked collection operations."""
        plan = self.plan
        blocks = [(plan['body'], 0)]
        self.checked_entry_segment = True
        self.task_blocks = blocks
        try:
            suspension = self.scheduled_segment(blocks, flow, rules)
            return suspension is None and not (flow.opaque or flow.task_order_unknown)
        except (_TaskOrderUnknown, _ActivationUnknown, _Limit):
            return False
        finally:
            self.plan = plan
            self.frames.clear()
            self.task_blocks = ()
            self.checked_entry_segment = False

    def task_frame_plan(self):
        owner = self.frames[-1]['key'][0] if self.frames else self.task_roots[-1]
        return self.linked_plans[owner]

    def staged_handoff_steps(self, blocks, stop_depth):
        bindings = len(self.frames)
        returning = None
        cleanup = []
        consumed_frames = 0
        waiting = None
        for depth in range(len(blocks) - 1, stop_depth - 1, -1):
            self.tick()
            if consumed_frames:
                consumed_frames -= 1
                continue
            frame = blocks[depth]
            if waiting is not None:
                if frame is waiting:
                    yield depth, None, bindings, waiting.node
                return
            if isinstance(frame, _TaskRoutine):
                if frame.returns_without_value:
                    if cleanup:
                        yield depth, None, bindings, TaskHandoffReturn(returning, None, cleanup=tuple(cleanup))
                else:
                    result = self.staged_handoff_function_return(blocks, depth, stop_depth, frame, returning)
                    if result is None:
                        return
                    yield depth, None, bindings, replace(result, cleanup=tuple(cleanup))
                    consumed_frames = result.consumed_frames
                    if isinstance(result.destination, TaskPauseCapture):
                        waiting = result.destination
                bindings -= 1
                returning = None
                cleanup.clear()
                continue
            if isinstance(frame, TaskUsingFrame) and frame.entered:
                if any(not (task_data_storage(loc.root_spec)
                            or path_task_storage(loc.root_spec) and task_data_storage(loc.spec))
                       for loc in frame.bindings):
                    return
                exit_using = TaskHandoffUsingExit(frame.owner)
                if returning is not None:
                    cleanup.append(exit_using)
                else:
                    yield depth, None, bindings, exit_using
                continue
            if isinstance(frame, TaskLoopFrame):
                if returning is not None:
                    if frame.counter is not None:
                        cleanup.append(TaskHandoffForExit(frame.node, frame.counter))
                    continue
                if (frame.counter is not None and frame.values is not None
                        and frame.iterations == len(frame.values)):
                    yield depth, None, bindings, TaskHandoffForExit(frame.node, frame.counter)
                    continue
                if frame.iterations and frame.node['kind'] in ('while', 'repeat'):
                    repeat = frame.node['kind'] == 'repeat'
                    predicate = frame.repeat_predicate or frame.node['args'][0]
                    first_capture = repeat and frame.iterations == 1 and frame.repeat_predicate is None
                    yield depth, None, bindings, TaskHandoffLoopTest(predicate, repeat, first_capture)
                    continue
                return
            # Other pending operands and cleanup frames can still do work.
            if not isinstance(frame, tuple):
                return
            if returning is not None:
                continue
            body, index = frame
            for position in range(index, len(body)):
                step = body[position]
                if bindings and step['kind'] == 'return':
                    returning = step
                    break
                yield depth, position, bindings, step

    def staged_handoff_function_return(self, blocks, depth, stop_depth, frame, returning):
        consumer, spec = frame.consumer, frame.frame['result']
        if (returning is None or returning['args'] == [None] or frame.return_cases is not None
                or not spec or spec[0] not in INDEX_SCALAR_TYPES):
            return None
        expressions = []
        while isinstance(consumer, _TaskExpression):
            depth -= 1
            if depth < stop_depth:
                return None
            pending = blocks[depth]
            if (not isinstance(pending, _TaskExpression) or pending.node is not consumer.node
                    or pending.result_cases is not None or len(pending.values) >= len(pending.node['args'])):
                return None
            expressions.append((pending.node, pending.values))
            consumer = pending.consumer
        if isinstance(consumer, TaskPauseCapture):
            if depth - 1 < stop_depth or blocks[depth - 1] is not consumer:
                return None
            destination = consumer
        elif isinstance(consumer, _TaskAssignment) and consumer.port is None and consumer.spec[0] in INDEX_SCALAR_TYPES:
            destination = consumer.node
        elif isinstance(consumer, _TaskFixedSelect):
            destination = consumer.node
        elif isinstance(consumer, dict) and consumer['kind'] in ('if', 'select'):
            destination = consumer
        elif isinstance(consumer, _TaskSelect):
            labels = consumer.captured_labels
            if (depth - 1 < stop_depth or blocks[depth - 1] is not consumer
                    or consumer.selected.constant is UNKNOWN or labels is None or len(labels) != consumer.index):
                return None
            self.tick(len(labels))
            if any(isinstance(choices, RealLabelRange) or len(choices) != 1 for _, choices in labels):
                return None
            captured = (consumer.selected, *(_Value(choices[0]) for _, choices in labels))
            destination = TaskHandoffCaseLabel(consumer.node, captured)
        else:
            return None
        return TaskHandoffReturn(returning, destination, tuple(expressions))

    def staged_entry_at_end(self, blocks):
        # A tail procedure return only unwinds local bindings. Other frames can
        # still run caller statements, evaluate a result, or clean up a loop.
        for frame in reversed(blocks):
            self.tick()
            if isinstance(frame, tuple):
                body, index = frame
                if index != len(body):
                    return False
            elif not isinstance(frame, _TaskRoutine) or not frame.returns_without_value:
                return False
        return True

    def run_staged_entry_handoff(self, blocks, flow, body, index, *, stop_depth):
        node = body[index]
        if node['kind'] == 'call':
            call = node['args'][0]
            if call['kind'] == 'call' and call['value'] in self.plan['routines']:
                return False
        terminal_entry = index + 1 == len(body) and not stop_depth and self.staged_entry_at_end(blocks)
        preview, continuation = tee(self.staged_handoff_steps(blocks, stop_depth))
        following = ((step, bindings) for _, _, bindings, step in preview)
        handoff = task_handoff_window(node, following, terminal_entry=terminal_entry, tick=self.tick,
                                      binding_depth=len(self.frames), allow_branch_waits=True)
        if handoff is None:
            return False
        previous = self.task_handoff
        self.task_handoff = handoff
        try:
            self.statement(node, flow, False)
        finally:
            self.task_handoff = previous
        if flow.opaque or flow.task_order_unknown:
            raise _TaskOrderUnknown()
        if handoff.waiter is None or handoff.parked_at_entry:
            return True
        if not handoff.reached:
            raise _TaskOrderUnknown()
        computed_preparation = handoff.computed_preparation
        cases = None
        if computed_preparation:
            active_blocks = self.task_blocks
            self.task_handoff = handoff
            arm_position = None
            try:
                try:
                    cases, numbers, branch_wait = self.task_handoff_prepared_cases(handoff, [(flow.copy(), set())])
                except _DivergentTaskWaits as divergence:
                    if handoff.arm_wait is None or divergence.origin is not handoff.arm_wait[0]:
                        raise _TaskOrderUnknown()
                    arm_position = self.task_handoff_initial_arm_position(blocks[-1], divergence)
                    cases, waiters = self.task_handoff_join_followup_arms(
                        divergence.outcomes, (*blocks[:-1], arm_position), first_number=handoff.arm_wait[1])
            finally:
                self.task_blocks = active_blocks
                self.task_handoff = previous
            if arm_position is not None:
                blocks[-1] = arm_position
                return self.finish_staged_entry_handoff(blocks, flow, waiters, cases, stop_depth=stop_depth)
            if handoff.arm_wait is not None:
                raise _TaskOrderUnknown()
            expected = handoff.branch_wait
            if branch_wait is None:
                if expected is not None:
                    raise _TaskOrderUnknown()
            elif not branch_wait.same_site(expected) or numbers != {expected.number}:
                raise _TaskOrderUnknown()
            if numbers is not None and not all(
                    self.task_has_current_pause(number, branch) for branch, _ in cases for number in numbers):
                raise _TaskOrderUnknown()
            if branch_wait is not None:
                for depth, position, _, step in continuation:
                    if step is not branch_wait.origin:
                        continue
                    if position is None:
                        caller = depth - step.consumed_frames
                        if caller <= stop_depth or not isinstance(blocks[caller - 1], tuple):
                            raise _TaskOrderUnknown()
                        blocks[caller:] = branch_wait.continuation
                    else:
                        body, _ = blocks[depth]
                        blocks[depth:] = [(body, position + 1), *branch_wait.continuation]
                    return self.finish_staged_entry_handoff(blocks, flow, (branch_wait.waiter,), cases,
                                                            stop_depth=stop_depth)
                raise _TaskOrderUnknown()
        for depth, position, _, step in continuation:
            if step is handoff.waiter:
                self.tick()
                if position is None:
                    del blocks[depth:]
                else:
                    blocks[depth:] = [(blocks[depth][0], position + 1)]
                return self.finish_staged_entry_handoff(blocks, flow, (step,), cases, stop_depth=stop_depth)
            if not computed_preparation:
                self.statement(step, flow, False)
                if flow.opaque or flow.stopped or flow.task_order_unknown:
                    raise _TaskOrderUnknown()
        raise _TaskOrderUnknown()

    def finish_staged_entry_handoff(self, blocks, flow, waiters, cases, *, stop_depth):
        for waiter in waiters:
            self.unresolved_at('task-wait', 'The child pause depends on scheduler admission', waiter)
        if cases is not None:
            if len(cases) > 1 and len(blocks) > stop_depth and isinstance(blocks[-1], tuple):
                cases = self.task_handoff_followup_waits(blocks, cases, waiters[-1], stop_depth=stop_depth)
            self.require_task_branch_inputs(set.intersection(*(required for _, required in cases)))
            outcomes = [branch for branch, _ in cases]
            joined = _merge(outcomes)
            if joined.task_file_outputs is None:
                joined.task_file_outputs = self.join_task_file_outputs(outcomes)
            flow.take(joined)
        return True

    def task_handoff_followup_waits(self, blocks, cases, waiter, *, stop_depth):
        # Keep a cursor and the selector that chose it together until the last proven wait.
        while True:
            body, start = blocks[-1]
            if start == len(body) and len(blocks) > stop_depth + 1 and isinstance(blocks[-2], tuple):
                # A completed branch body can return to its enclosing statement list.
                self.tick()
                blocks.pop()
                continue
            depth = len(self.frames)
            following = ((body[index], depth) for index in range(start, len(body)))
            handoff = task_pause_wait_window(waiter, following, tick=self.tick, binding_depth=depth,
                                             allow_branch_waits=True)
            continuation = None
            if handoff is not None:
                try:
                    cases, waiters, continuation = self.task_handoff_followup_cases(blocks, cases, handoff, body, start)
                except _TaskOrderUnknown:
                    pass
            if continuation is not None:
                blocks[-1:] = continuation
            else:
                scope_start = self.task_handoff_followup_scope_start(blocks, stop_depth)
                if scope_start is None:
                    break
                try:
                    cases, waiters = self.task_handoff_finish_followup_scope(blocks, scope_start, cases, waiter)
                except _TaskOrderUnknown:
                    break
                del blocks[scope_start:]
            for waiter in waiters:
                self.unresolved_at('task-wait', 'The child pause depends on scheduler admission', waiter)
        return cases

    def task_handoff_followup_scope_start(self, blocks, stop_depth):
        for index in range(len(blocks) - 2, stop_depth, -1):
            self.tick()
            frame = blocks[index]
            if isinstance(frame, tuple):
                continue
            if isinstance(frame, (TaskLoopFrame, TaskUsingFrame)) and isinstance(blocks[index - 1], tuple):
                return index
            # A routine or pending operand can still have work after its body.
            break
        return None

    def task_handoff_finish_followup_scope(self, blocks, scope_start, cases, waiter):
        active, previous = self.task_blocks, self.task_handoff
        self.task_handoff = TaskHandoff(waiter)
        try:
            projected = [(branch.copy(), required.copy()) for branch, required in cases]
            base, frames = tuple(blocks[:scope_start]), tuple(blocks[scope_start:])
            # The common wait is already proved. Resume its tail and check any
            # further waits before committing scope exit on the original stack.
            tails = self.task_handoff_bounded_paths(self.task_handoff_followup_arm_tails(base, frames, projected))
            return self.task_handoff_join_followup_arms(tails, base)
        finally:
            self.task_blocks, self.task_handoff = active, previous

    def task_handoff_followup_cases(self, blocks, cases, handoff, body, start):
        active, previous = self.task_blocks, self.task_handoff
        self.task_handoff = handoff
        try:
            projected = [(branch.copy(), required.copy()) for branch, required in cases]
            try:
                projected, branch_wait = self.task_handoff_preparation_window(
                    handoff.preparation, projected, handoff.check_branch_waits)
            except _DivergentTaskWaits as divergence:
                position = self.task_handoff_followup_position(handoff, start, divergence.origin)
                continuation = ((body, position),)
                base = (*blocks[:-1], *continuation)
                completed, waiters = self.task_handoff_join_followup_arms(divergence.outcomes, base)
                return completed, waiters, continuation
            if branch_wait is None:
                waiter = handoff.waiter
                if waiter is None:
                    raise _TaskOrderUnknown()
                continuation = ((body, start + len(handoff.preparation) + 1),)
            else:
                waiter = branch_wait.waiter
                position = self.task_handoff_followup_position(handoff, start, branch_wait.origin)
                continuation = ((body, position), *branch_wait.continuation)
            self.task_blocks = (*blocks[:-1], *continuation)
            return self.task_handoff_proven_wait_cases(waiter, projected), (waiter,), continuation
        finally:
            self.task_blocks, self.task_handoff = active, previous

    def task_handoff_followup_position(self, handoff, start, origin):
        for position, step in enumerate(handoff.preparation, start + 1):
            self.tick()
            if step is origin:
                return position
        raise _TaskOrderUnknown()

    def task_handoff_wait_number_paths(self, waiter, cases):
        target = task_pause_wait_target(waiter)
        terms, selector = split_condition_captures(target, self.tick, capture_kind='wait_eval')
        sampled = [((), branch, required) for branch, required in cases]
        paths = self.task_handoff_sampled_pause_paths(selector, terms, sampled, private_reads=True)
        return self.task_handoff_bounded_paths(paths)

    def task_handoff_proven_wait_cases(self, waiter, cases, *, expected_number=None):
        checked = self.task_handoff_wait_number_paths(waiter, cases)
        if not all((expected_number is None or expected_number == number)
                   and self.task_has_current_pause(number, branch) for number, branch, _ in checked):
            raise _TaskOrderUnknown()
        return [(branch, required) for _, branch, required in checked]

    def task_handoff_join_followup_arms(self, outcomes, base, *, first_number=None):
        # Retain each arm's statement and cleanup frames until it rejoins the enclosing body.
        pending = [(*outcome, first_number) for outcome in reversed(outcomes)]
        completed, waiters = [], []
        while pending:
            self.tick()
            branch, required, frames, expected_number = pending.pop()
            if not frames:
                completed.append((branch, required))
                continue
            if not isinstance(frames[-1], tuple):
                raise _TaskOrderUnknown()
            body, position = frames[-1]
            waiter = body[position - 1]
            self.task_blocks = (*base, *frames)
            cases = self.task_handoff_proven_wait_cases(waiter, [(branch, required)], expected_number=expected_number)
            waiters.append(waiter)
            tails = self.task_handoff_bounded_paths(self.task_handoff_followup_arm_tails(base, frames, cases))
            if len(pending) + len(completed) + len(tails) > MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
            pending.extend((*tail, None) for tail in reversed(tails))
        return completed, waiters

    def task_handoff_followup_arm_tails(self, base, frames, cases):
        for index in range(len(frames) - 1, -1, -1):
            frame = frames[index]
            prefix = (*base, *frames[:index])
            self.task_blocks = (*prefix, frame)
            if isinstance(frame, tuple):
                body, start = frame
                outcomes = self.task_handoff_arm_wait_paths(body, cases, depth=index + 1, start=start)
            elif isinstance(frame, TaskUsingFrame) and frame.entered:
                self.task_handoff_cleanup((TaskHandoffUsingExit(frame.owner),), [branch for branch, _ in cases])
                continue
            elif isinstance(frame, TaskLoopFrame):
                self.task_blocks = prefix
                outcomes = self.task_handoff_loop_resume_paths(frame, cases, depth=index, check_waits=True)
            else:
                raise _TaskOrderUnknown()
            cases = []
            for branch, required, continuation in self.task_handoff_bounded_paths(outcomes):
                if continuation:
                    yield branch, required, (*frames[:index], *continuation)
                else:
                    cases.append((branch, required))
            if not cases:
                return
        for branch, required in cases:
            yield branch, required, ()

    def scheduled_segment(self, blocks, child, rules, *, stop_depth=0):
        while len(blocks) > stop_depth and not (child.stopped and not child.opaque):
            frame = blocks[-1]
            if isinstance(frame, _TaskRoutine):
                self.finish_task_routine(blocks, child)
                continue
            if isinstance(frame, _TaskCheckedReturn):
                blocks.pop()
                self.return_from_task_routine(blocks, child, frame.node, _Value(frame.selected, spec=['BOOLEAN']))
                continue
            if isinstance(frame, _TaskPredicateValue):
                blocks.pop()
                self.consume_task_value(blocks, child, frame.consumer, frame.value)
                continue
            scope = rules.routine_scope(self.plan, self.frames[-1]['name']) if rules and self.frames else rules
            if isinstance(frame, _TaskWrite):
                self.next_task_write_item(blocks, child, scope, frame)
                continue
            if isinstance(frame, _TaskRead):
                self.next_task_read_item(blocks, child, scope, frame)
                continue
            if isinstance(frame, (_TaskPathRead, _TaskCollectionWrite)):
                suspension = self.next_task_collection_transfer(
                    blocks, child, scope, frame, rules=rules, stop_depth=stop_depth,
                )
                if suspension is not None:
                    return suspension
                continue
            if isinstance(frame, _TaskPathService):
                suspension = self.next_task_path_service(
                    blocks, child, scope, frame, rules=rules, stop_depth=stop_depth,
                )
                if suspension is not None:
                    return suspension
                continue
            if isinstance(frame, _TaskFile):
                self.next_task_file(blocks, child, scope, frame)
                continue
            if isinstance(frame, _TaskFileTransfer):
                blocks.pop()
                self.collect_task_predicate_value(frame.result_cases, None, None, child)
                continue
            if isinstance(frame, _TaskSelection):
                result = self.next_task_selection(
                    blocks, child, scope, frame, rules=rules, stop_depth=stop_depth,
                )
                if result is not None:
                    return result
                continue
            if isinstance(frame, _TaskResultSelection):
                suspension = self.next_task_result_selection(
                    blocks, child, scope, frame, rules=rules, stop_depth=stop_depth,
                )
                if suspension is not None:
                    return suspension
                continue
            if isinstance(frame, _TaskArrayLength):
                suspension = self.next_task_array_length(
                    blocks, child, scope, frame, rules=rules, stop_depth=stop_depth,
                )
                if suspension is not None:
                    return suspension
                continue
            if isinstance(frame, _TaskArguments):
                self.next_task_argument(blocks, child, scope, frame)
                continue
            if isinstance(frame, _TaskServiceCall):
                result = self.next_task_service_call(blocks, child, rules, scope, frame)
                if result is not None:
                    return result
                continue
            if isinstance(frame, _TaskPortAccess):
                value = self.task_operand(frame.index, child, scope, blocks, frame)
                if value is not None:
                    self.consume_task_value(blocks, child, frame, value)
                continue
            if isinstance(frame, _TaskExpression):
                suspension = self.next_task_expression(blocks, child, rules, scope, frame)
                if suspension is not None:
                    return suspension
                continue
            if isinstance(frame, _TaskSelect):
                suspension = self.next_task_case(blocks, child, rules, scope, frame, at_boundary=stop_depth == 0)
                if suspension is not None:
                    return suspension
                continue
            if isinstance(frame, TaskPauseCapture):
                self.next_task_pause_capture(blocks, child, scope, frame)
                continue
            if isinstance(frame, _TaskRepeatCapture):
                self.next_task_repeat_capture(blocks, child, scope, frame)
                continue
            if isinstance(frame, _TaskForHeader):
                self.tick()
                value = self.task_operand(frame.operand, child, scope, blocks, frame)
                if value is not None:
                    self.capture_task_for_bound(blocks, child, frame, value)
                continue
            if isinstance(frame, TaskLoopFrame):
                self.next_task_iteration(blocks, child, scope, frame)
                continue
            if isinstance(frame, TaskUsingFrame):
                self.next_task_using(blocks, child, scope, frame)
                continue
            body, index = frame
            if index == len(body):
                blocks.pop()
                continue
            blocks[-1] = (body, index + 1)
            node = body[index]
            if explicit_pause(node):
                self.tick()
                return _Suspension(tuple(blocks), child.copy())
            checked_entry = self.checked_entry_segment and len(self.task_roots) == 1
            if checked_entry and self.run_staged_entry_handoff(blocks, child, body, index, stop_depth=stop_depth):
                continue
            if scope is not None and (checked_entry or self.checked_child_segment) and node['kind'] == 'if':
                guard = self.task_guard(node['args'][0], scope)
                if guard is not None:
                    suspension = self.run_task_guard(blocks, child, rules, node, guard)
                    if suspension is not None:
                        return suspension
                    continue
            if scope is not None and (checked_entry or self.checked_child_segment) and node['kind'] == 'return':
                operand = node['args'][0]
                call = None
                if (operand is not None and operand['kind'] != 'literal'
                        and self.frames and self.frames[-1]['result'] == ['BOOLEAN']):
                    call = self.task_predicate_call(blocks, file_only=True) or self.task_predicate_call(blocks)
                if call is not None:
                    guard = self.task_guard(operand, scope)
                    if guard is not None:
                        paths = guard_paths(guard, child, set(), self.task_guard_read, self.tick)
                        arms = (((_TaskCheckedReturn(node, value),), branch, required)
                                for value, branch, required in paths)
                        suspension = self.run_task_predicate_returns(blocks, child, rules, arms, *call)
                        if suspension is not None:
                            return suspension
                        continue
            if scope is not None and (checked_entry or self.checked_child_segment) and node['kind'] == 'assign':
                continuation = self.task_guard_assignment(blocks, scope, node)
                if continuation is not None:
                    suspension = self.run_task_guard_assignment(blocks, child, rules, node, *continuation)
                    if suspension is not None:
                        return suspension
                    continue
            if scope is not None and (checked_entry or self.checked_child_segment) and node['kind'] == 'select':
                call = self.task_predicate_call(blocks, file_only=True)
                guard = self.task_guard(node['args'][0], scope)
                port_select = guard_reads_port(guard) or (
                    guard is not None and any(guard_reads_port(self.task_guard(label, scope))
                                              for _, label in select_case_labels(node)))
                if port_select or call is None and guard is not None:
                    fixed = self.task_fixed_select(node, scope)
                    modeled_guard = self.checked_child_segment or guard_reads_call(guard, 'UNINIT')
                    if port_select or fixed is not None and modeled_guard:
                        suspension = self.run_task_guard_select(
                            blocks, child, rules, scope, node, guard, fixed=fixed, call=call)
                        if suspension is not None:
                            return suspension
                        continue
                if call is not None:
                    self.start_task_statement(blocks, child, scope, node, stage_select=True)
                    continue
                if self.checked_child_segment:
                    arms = self.task_child_wide_select_arms(node, scope, child)
                    if arms is not None and self.resumable_task_path(blocks):
                        suspension = self.run_task_paths_to_boundary(blocks, child, rules, arms)
                        if suspension is not None:
                            return suspension
                        continue
                selector = self.task_guard_scalar_reference(node['args'][0], scope, scalar_types=('STRING',))
                if selector is not None:
                    fixed = self.task_fixed_select(node, scope)
                    if fixed is not None:
                        suspension = self.run_task_string_select(blocks, child, rules, fixed, selector)
                        if suspension is not None:
                            return suspension
                        continue
                arms = self.task_string_reference_select(node, scope, selector, child)
                if arms is not None:
                    window = self.task_file_outcome_window(blocks)
                    suspension = self.run_task_outcomes(blocks, child, rules, window, arms)
                    if suspension is not None:
                        return suspension
                    continue
                if checked_entry:
                    self.start_task_statement(blocks, child, scope, node)
                    continue
            if scope is None or scope.statement(node):
                self.statement(node, child, not self.checked_entry_segment)
                continue
            self.start_task_statement(blocks, child, scope, node)
        return None

    def task_guard_literal(self, node, scope=None):
        while node['kind'] == 'group':
            node = node['args'][0]
        kind, value = node['kind'], node['value']
        if kind == 'literal':
            return value
        if kind == 'predefined':
            return PREDEFINED_CONSTANTS.get(value, UNKNOWN)
        if kind == 'name' and scope is not None and value not in scope.types:
            return self.constant(value)
        if kind == 'real_literal':
            return float(value)
        if kind == 'unary' and value in ('+', '-'):
            number = self.task_guard_literal(node['args'][0], scope)
            if type(number) in (int, float):
                return number if value == '+' else -number
        return UNKNOWN

    def task_guard_indices(self, indices, *, allow_using=False, port_scope=None, allow_samples=False):
        calls, projections = {}, {}

        def check_projection(node, max_depth):
            if node['kind'] == 'call':
                return check_sample_query(node, max_depth)
            port = port_scope.port_operand(node) if port_scope is not None else None
            if port is None:
                projection = storage_projection(node, self.tick, max_depth, subscript_reads,
                                                allow_using=allow_using, allow_samples=allow_samples)
                if projection is None:
                    return False
            else:
                name, index = port
                index_plan = subscript_reads(index, max_depth - 1)
                if index_plan is None:
                    return False
                index_key = guard_integer_index_key(index, self.tick, max_depth - 1)
                projection = GuardPortProjection(name, index, index_plan, index_key)
            projections[id(node)] = projection
            return True

        def check_sample_query(node, max_depth):
            if len(node['args']) not in SAMPLE_METADATA_ARITIES[node['value']]:
                return False
            receiver, *dimensions = node['args']
            projection = storage_projection(receiver, self.tick, max_depth - 1, subscript_reads,
                                            allow_samples=True)
            if projection is None or projection[0]['kind'] != 'wait_sample':
                return False
            dimension = None
            if dimensions:
                axis, = dimensions
                plan = subscript_reads(axis, max_depth - 1)
                if plan is None:
                    return False
                dimension = (axis, plan)
            projections[id(node)] = GuardSampleQuery(projection, dimension)
            return True

        def check_routine(call, plan, active):
            if self.suspended_depth + len(self.frames) + len(active) >= MAX_CALL_DEPTH:
                return None
            checked = guard_index_routine(
                call, plan, self.linked_plans, SCALAR_PURE, active, check_routine,
                tick=self.tick, max_depth=MAX_CALL_DEPTH)
            if checked is None:
                return None
            calls[id(call)] = checked
            return checked

        def reads_for(expressions, max_depth):
            short_circuits = set()
            reads = guard_index_names(
                expressions, self.plan['routines'], SCALAR_PURE, tick=self.tick, max_depth=max_depth,
                checked_routine=lambda call: check_routine(call, self.plan, ()),
                checked_projection=check_projection, short_circuits=short_circuits, allow_samples=allow_samples)
            return (reads, bool(short_circuits)) if reads is not None else None

        def subscript_reads(node, max_depth):
            return reads_for((node,), max_depth)

        operands = reads_for(indices, MAX_CALL_DEPTH)
        return (operands, calls, projections) if operands is not None else None

    def task_uninit_guard_operand(self, predicate, scope):
        while predicate['kind'] == 'group':
            predicate = predicate['args'][0]
        if (predicate['kind'] != 'call' or predicate['value'] != 'UNINIT'
                or 'UNINIT' in self.plan['routines'] or len(predicate['args']) != 1):
            return None
        operand = predicate['args'][0]
        while operand['kind'] == 'group':
            operand = operand['args'][0]
        if (scope.reference_schema(operand, staged=True) not in (['FILE'], ['QUEUE_TYPE'])
                or scope.predefined_file_alias(operand) is not None):
            return None
        if operand['kind'] == 'name':
            return operand
        if operand['kind'] != 'index':
            return None
        base = operand['args'][0]
        while base['kind'] == 'group':
            base = base['args'][0]
        if base['kind'] != 'name':
            return None
        return operand if self.task_guard_indices(operand['args'][1:]) is not None else None

    def task_guard_scalar_reference(self, source, scope, comparison=None, limit=None, *, scalar_types=None):
        while source['kind'] == 'group':
            source = source['args'][0]
        kind = source['kind']
        if kind not in ('name', 'field', 'index'):
            return None
        allowed = scalar_types or (('BOOLEAN',) if comparison is None else INTEGRAL_TYPES)
        port = scope.port_operand(source)
        if port is not None:
            if PORT_TYPES[port[0]] not in allowed:
                return None
            checked = self.task_guard_indices((source,), port_scope=scope)
            if checked is None:
                return None
            _, calls, projections = checked
            return GuardRead(source, comparison, limit, (projections[id(source)], calls, projections))
        spec = scope.reference_schema(source, staged=True)
        if not spec or spec[0] not in allowed:
            return None
        if kind == 'name':
            return GuardRead(source, comparison, limit)
        receiver = source
        while receiver['kind'] not in ('name', 'using_ref'):
            selector = receiver['kind']
            if selector not in ('field', 'index', 'group'):
                return None
            operand, *indices = receiver['args']
            receiver = operand
            if selector == 'group':
                continue
            expected = 'STRUCTURE' if selector == 'field' else 'ARRAY'
            schema = scope.reference_schema(receiver, staged=True)
            if not schema or schema[0] != expected:
                return None
            # A flattened index can continue from an ARRAY into one of its PATH values.
            if selector == 'index' and len(indices) > len(_array_dimensions(schema)[0]):
                return None
        alias = receiver['kind'] == 'using_ref'
        if alias and (not task_data_storage(receiver['value'][1])
                      or self.task_predicate_call(self.task_blocks, file_only=True) is None):
            return None
        checked = self.task_guard_indices((source,), allow_using=alias)
        if checked is None:
            return None
        _, calls, projections = checked
        return GuardRead(source, comparison, limit, (projections[id(source)], calls, projections))

    def task_guard(self, predicate, scope, depth=0):
        if depth >= MAX_CALL_DEPTH:
            return None
        self.tick()
        while predicate['kind'] == 'group':
            predicate = predicate['args'][0]
        kind, operator = predicate['kind'], predicate['value']
        if kind == 'unary' and operator == 'NOT':
            operand = self.task_guard(predicate['args'][0], scope, depth + 1)
            return GuardLogic(operator, operand) if operand is not None else None
        if kind == 'binary' and operator in ('AND', 'OR') and predicate.get('evaluation') == 'short-circuit':
            left, right = (self.task_guard(operand, scope, depth + 1) for operand in predicate['args'])
            return GuardLogic(operator, left, right) if left is not None and right is not None else None
        if kind == 'binary' and operator in REVERSED_COMPARISONS:
            left, right = predicate['args']
            candidates = ((left, right, operator), (right, left, REVERSED_COMPARISONS[operator]))
            for variable, constant, comparison in candidates:
                while variable['kind'] == 'group':
                    variable = variable['args'][0]
                limit = self.task_guard_literal(constant, scope)
                if type(limit) is bool and comparison in ('=', '<>'):
                    test = self.task_guard(variable, scope, depth + 1)
                    if test is not None:
                        return test if limit == (comparison == '=') else GuardLogic('NOT', test)
                elif type(limit) is str:
                    test = self.task_guard_scalar_reference(variable, scope, comparison, limit, scalar_types=('STRING',))
                    if test is not None:
                        return test
                elif (type(limit) is int and integer_value_bounds(_Value(limit)) is not None
                      or type(limit) is float and math.isfinite(limit)):
                    test = self.task_guard_scalar_reference(
                        variable, scope, comparison, limit, scalar_types=(*INTEGRAL_TYPES, 'REAL'))
                    if test is not None:
                        return test
            first = self.task_guard_scalar_reference(left, scope, scalar_types=INDEX_SCALAR_TYPES)
            second = self.task_guard_scalar_reference(right, scope, scalar_types=INDEX_SCALAR_TYPES)
            return GuardComparison(predicate, first, second) if first is not None and second is not None else None
        test = self.task_guard_scalar_reference(predicate, scope)
        if test is not None:
            return test
        if self.task_uninit_guard_operand(predicate, scope) is not None:
            return GuardRead(predicate)
        literal = self.task_guard_literal(predicate, scope)
        return literal if type(literal) is bool else None

    def task_uninit_guard_paths(self, operand, flow, required):
        while operand['kind'] == 'group':
            operand = operand['args'][0]
        if operand['kind'] == 'name':
            loc = self.task_select_location(operand, flow)
            if loc is None:
                raise _TaskOrderUnknown()
            locations = ((loc, flow, required),)
        else:
            base = operand['args'][0]
            while base['kind'] == 'group':
                base = base['args'][0]
            root = self.slot(base['value'], base, flow)
            if root is None:
                raise _TaskOrderUnknown()
            locations = self.task_guard_array_paths(root, operand, flow, required)
        for loc, candidate, observed in locations:
            if loc.spec == ['QUEUE_TYPE']:
                value = self.task_queue_uninit_value(loc, candidate, load_storage=True)
                for uninitialized in scalar_options(value):
                    yield uninitialized, candidate.copy(), observed
                continue
            outputs = candidate.task_file_outputs
            if loc.spec != ['FILE'] or outputs is None:
                raise _TaskOrderUnknown()
            for closed in scalar_options(outputs.uninit(loc.key)):
                branch = candidate.copy()
                branch.task_file_outputs = outputs.refine_uninit(loc.key, closed)
                yield closed, branch, observed

    def task_guard_named_constant(self, name):
        local_slots = self.frames[-1]['slots'] if self.frames else {}
        if name in local_slots or name in self.plan['types']:
            return None
        constant = self.constant(name)
        return _Value(constant) if type(constant) in (int, float, str, bool) else None

    def task_guard_scalar_paths(self, location, source, flow, required, *, keep_numeric_bounds=False):
        if location is None or location.spec[0] not in INDEX_SCALAR_TYPES:
            raise _TaskOrderUnknown()
        fact, observed = self.task_guard_scalar_fact(location, source, flow, required)
        if keep_numeric_bounds and not scalar_options(fact):
            fact = with_integer_storage_bounds(fact)
            bounds = integer_value_bounds(fact)
            if fact.real_bounds is not None and fact.constant is UNKNOWN:
                yield replace(fact, guard_index_source=_GuardIndexSource(location)), flow, observed
                return
            if bounds is not None and bounds[1] - bounds[0] >= MAX_SERVICE_CASES:
                yield replace(fact, guard_index_source=_GuardIndexSource(location)), flow, observed
                return
        if type(fact.constant) is float and math.isfinite(fact.constant):
            fact = replace(fact, scalar_choices=(fact.constant,))
        elif (location.spec == ['BOOLEAN'] and fact.constant is UNKNOWN and fact.complete
              and not fact.uninitialized and not fact.scalar_choices):
            fact = replace(fact, scalar_choices=(False, True))
        for value, in self.bounded_task_operand_cases((fact,)):
            branch = flow
            if fact.constant is UNKNOWN:
                branch = flow.copy()
                # Later operands can reach this cell through the same address or an alias.
                self.refine_task_branch_value(branch, location, (value,))
            yield _Value(value, spec=location.spec), branch, observed

    def task_guard_projected_paths(self, projection, source, calls, projections, flow, required, *,
                                   private_reads=False, staged_ranges=None):
        if isinstance(projection, GuardSampleQuery):
            raise _TaskOrderUnknown()
        if isinstance(projection, GuardPortProjection):
            addresses = self.task_guard_expression_paths(
                (projection.index,), projection.index_plan, calls, projections, flow, required,
                keep_numeric_bounds=projection.index_key is not None, private_reads=private_reads,
                staged_ranges=staged_ranges)
            paths = (
                (self.task_port_location(projection.port, number), branch, observed, ranges)
                for (value,), branch, observed, ranges in addresses
                for number, in self.bounded_task_operand_cases((value,))
            )
            checked = list(islice(paths, MAX_SERVICE_CASES + 1))
            if len(checked) > MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
            return checked
        root, selectors = projection
        if root['kind'] == 'using_ref':
            location = self.task_using_location(root, flow, capture_node=True)
            if location is None or location.kind not in ('local', 'variable'):
                raise _TaskOrderUnknown()
            if path_task_storage(location.root_spec):
                location = self.task_private_path_using_binding(location, source, flow)
            elif not task_data_storage(location.root_spec):
                raise _TaskOrderUnknown()
        else:
            location = self.task_select_location(root, flow)
        if location is None or location.named_data:
            raise _TaskOrderUnknown()
        paths = [(location, flow, required, staged_ranges or {})]
        for selector, operand in selectors:
            kind = selector['kind']
            expanded = []
            for parent, branch, observed, ranges in paths:
                self.tick()
                if kind == 'field' and parent.spec[0] in rt.RECORD_TYPES:
                    cell = self.child(parent, kind, operand, selector)
                    expanded.append((cell, branch, observed, ranges))
                elif kind == 'index' and parent.spec[0] in ('ARRAY', 'JOINTPOS'):
                    index, plan = operand
                    for (selected,), candidate, inputs, index_ranges in self.task_guard_expression_paths(
                            (index,), plan, calls, projections, branch, observed,
                            keep_numeric_bounds=True, private_reads=private_reads, staged_ranges=ranges):
                        value = selected.constant
                        if type(value) is int:
                            choices = ((self.child(parent, kind, value, selector), candidate, index_ranges),)
                        else:
                            shape = (self.array_selection_shape(parent, 1, allow_aggregate=True)
                                     if parent.spec[0] == 'ARRAY' else (parent.spec[1],))
                            if shape is None or type(shape[0]) is not int:
                                raise _TaskOrderUnknown()
                            choices = self.task_guard_index_choices(
                                parent, shape, (selected,), selector, candidate, index_ranges)
                        for cell, selected_flow, selected_ranges in choices:
                            expanded.append((cell, selected_flow, inputs, selected_ranges))
                            if len(expanded) > MAX_SERVICE_CASES:
                                raise _TaskOrderUnknown()
                else:
                    raise _TaskOrderUnknown()
            if any(cell is None for cell, _, _, _ in expanded):
                raise _TaskOrderUnknown()
            paths = expanded
        return paths

    def task_guard_operand_locations(self, key, source, calls, projections, flow, required, *,
                                     private_reads=False, staged_ranges=None):
        if key in projections:
            return self.task_guard_projected_paths(projections[key], source, calls, projections,
                                                    flow, required, private_reads=private_reads,
                                                    staged_ranges=staged_ranges)
        return ((self.task_select_location(source, flow), flow, required, staged_ranges or {}),)

    def task_guard_sample_projection_paths(self, projection, calls, projections, flow, required, *,
                                           private_reads, staged_ranges=None):
        root, selectors = projection
        sample = root['value']
        if isinstance(sample, _Location):
            self.checked_task_file_capture(sample.spec, sample)
        elif isinstance(sample, _TaskQueueValue):
            self.checked_task_queue_value(sample.spec, sample)
        elif path_task_storage(sample.spec):
            self.checked_task_path_value(sample.spec, sample)
        else:
            self.checked_task_data_capture(sample)
        paths = [(sample, flow, required, staged_ranges or {})]
        for selector, operand in selectors:
            kind = selector['kind']
            expanded = []
            for parent, branch, observed, ranges in paths:
                self.tick()
                if kind == 'field':
                    member = self.checked_task_result_member(parent, kind, operand, selector)
                    expanded.append((member, branch, observed, ranges))
                    continue
                index, plan = operand
                for (selected,), candidate, inputs, index_ranges in self.task_guard_expression_paths(
                        (index,), plan, calls, projections, branch, observed,
                        keep_numeric_bounds=True, private_reads=private_reads, staged_ranges=ranges):
                    for number, outcome, known in self.task_guard_subscript_cases(selected, candidate, index_ranges):
                        if type(number) is not int:
                            raise _TaskOrderUnknown()
                        member = self.checked_task_result_member(parent, kind, number, selector)
                        expanded.append((member, outcome, inputs, known))
                        if len(expanded) > MAX_SERVICE_CASES:
                            raise _TaskOrderUnknown()
            paths = expanded
        return paths

    def task_guard_read_paths(self, key, source, calls, projections, flow, required, *,
                              keep_numeric_bounds=False, private_reads=False, staged_ranges=None, captured=None):
        projection = projections.get(key)
        if captured is None and isinstance(projection, GuardSampleQuery):
            yield from self.task_guard_sample_query_paths(
                projection, source, calls, projections, flow, required,
                private_reads=private_reads, staged_ranges=staged_ranges)
            return
        if captured is None and isinstance(projection, tuple) and projection[0]['kind'] == 'wait_sample':
            for value, branch, observed, ranges in self.task_guard_sample_projection_paths(
                    projection, calls, projections, flow, required,
                    private_reads=private_reads, staged_ranges=staged_ranges):
                if value.spec[0] not in INDEX_SCALAR_TYPES or not value.complete or value.uninitialized:
                    raise _TaskOrderUnknown()
                yield value, branch, observed, ranges
            return
        if captured is None:
            paths = self.task_guard_operand_locations(
                key, source, calls, projections, flow, required, private_reads=private_reads, staged_ranges=staged_ranges)
        else:
            paths = ((captured, flow, required, staged_ranges or {}),)
        for location, branch, observed, ranges in paths:
            if location is None:
                constant = self.task_guard_named_constant(key)
                if constant is None:
                    raise _TaskOrderUnknown()
                yield constant, branch, observed, ranges
                continue
            if private_reads and self.shared_named_storage().shares_cell(location.key):
                raise _TaskOrderUnknown()
            for value, candidate, inputs in self.task_guard_scalar_paths(
                    location, source, branch, observed, keep_numeric_bounds=keep_numeric_bounds):
                known = ranges
                if isinstance(value.real_bounds, RoundTruncRange) and value.guard_index_source is not None:
                    key = location.key
                    active = self.intersect_guard_argument_ranges(
                        ranges.get(key), _GuardArgumentRange(location, (value.real_bounds,)))
                    if not active.intervals:
                        continue
                    known = ranges | {key: active}
                yield value, candidate, inputs, known

    def task_guard_sample_query_paths(self, query, source, calls, projections, flow, required, *,
                                      private_reads, staged_ranges):
        for value, branch, observed, ranges in self.task_guard_sample_projection_paths(
                query.projection, calls, projections, flow, required,
                private_reads=private_reads, staged_ranges=staged_ranges):
            name = source['value']
            if isinstance(value, _Location) and name != 'ARRAY_LEN':
                if (value.kind not in ('local', 'variable') or value.spec != ['FILE']
                        or name not in FILE_TASK_QUERIES and name != 'UNINIT'
                        or branch.task_file_outputs is None):
                    raise _TaskOrderUnknown()
                # An open memory endpoint is locked to this declared descriptor.
                result = self.checked_task_file_query(branch.task_file_outputs, value.key, name)
                yield result, branch, observed, ranges
            elif name in ('PATH_LEN', 'NODE_SIZE'):
                result = self.task_path_snapshot_query(value, node_size=name == 'NODE_SIZE')
                yield result, branch, observed, ranges
            elif name == 'UNINIT':
                result = (self.task_queue_snapshot_uninit(value) if isinstance(value, _TaskQueueValue)
                          else _Value(self.checked_data_uninit_state(value, source.get('line')), spec=['BOOLEAN']))
                yield result, branch, observed, ranges
            elif query.dimension is None:
                yield self.checked_task_array_length(value), branch, observed, ranges
            else:
                axis, plan = query.dimension
                for (selected,), candidate, inputs, index_ranges in self.task_guard_expression_paths(
                        (axis,), plan, calls, projections, branch, observed,
                        keep_numeric_bounds=True, private_reads=private_reads, staged_ranges=ranges):
                    for number, outcome, known in self.task_guard_subscript_cases(selected, candidate, index_ranges):
                        yield self.checked_task_array_length(value, _Value(number)), outcome, inputs, known

    def task_guard_capture_operand(self, key, source, calls, projections, flow, required, *,
                                   private_reads, staged_ranges):
        # Evaluating a reference argument consumes its subscripts at the call site.
        locations = self.task_guard_operand_locations(
            key, source, calls, projections, flow, required, private_reads=private_reads, staged_ranges=staged_ranges)
        for location, branch, observed, ranges in locations:
            if (location is None or location.kind not in ('local', 'variable') or location.named_data
                    or location.path_slot is not None or location.retains_path_record
                    or location.spec[0] not in INDEX_SCALAR_TYPES
                    or private_reads and self.shared_named_storage().shares_cell(location.key)):
                raise _TaskOrderUnknown()
            yield _GuardReference(key, source, location), branch, observed, ranges

    def task_guard_refine_bindings(self, bindings, flow, selected, staged_ranges):
        """Keep earlier scalar arguments consistent with a selected operand's source."""
        if selected is flow:
            return bindings, staged_ranges
        bounds, updates, ranges = {}, {}, {}
        for key, value in bindings.items():
            source = value.guard_index_source if isinstance(value, _Value) else None
            if source is None:
                continue
            self.tick()
            location = source.location
            origin = location.key
            if origin not in bounds:
                interval_of = real_value_bounds if location.spec == ['REAL'] else integer_value_bounds
                before = interval_of(self.storage_read_fact(location, flow, True))
                after = interval_of(self.storage_read_fact(location, selected, True))
                bounds[origin] = None
                if before is not None and after is not None and before != after:
                    interval = intersect_guard_intervals(before, after)
                    if interval is None:
                        return None
                    if interval != before:
                        active = self.intersect_guard_argument_ranges(
                            staged_ranges.get(origin), _GuardArgumentRange(location, (interval,)))
                        if not active.intervals:
                            return None
                        bounds[origin] = interval
                        ranges[origin] = active
            if bounds[origin] is not None:
                narrowed = self.refine_guard_argument_binding(value, bounds[origin])
                if narrowed is None:
                    return None
                updates[key] = narrowed
        return (bindings | updates, staged_ranges | ranges) if updates else (bindings, staged_ranges)

    def task_guard_bind_paths(self, key, operands, bindings, flow):
        for operand, branch, observed, ranges in operands:
            refined = self.task_guard_refine_bindings(bindings, flow, branch, ranges)
            if refined is not None:
                values, ranges = refined
                yield values | {key: operand}, branch, observed, ranges

    def task_guard_binding_paths(self, reads, calls, projections, flow, required, *,
                                 keep_numeric_bounds=False, private_reads=False):
        paths = [({}, flow, required, {})]
        for key, source in reads.items():
            expanded = []
            for bindings, branch, observed, ranges in paths:
                operands = self.task_guard_read_paths(
                    key, source, calls, projections, branch, observed,
                    keep_numeric_bounds=keep_numeric_bounds, private_reads=private_reads, staged_ranges=ranges)
                for path in self.task_guard_bind_paths(key, operands, bindings, branch):
                    expanded.append(path)
                    if len(expanded) > MAX_SERVICE_CASES:
                        raise _TaskOrderUnknown()
            paths = expanded
        return paths

    def task_guard_expression_paths(self, expressions, plan, calls, projections, flow, required, *,
                                    keep_numeric_bounds=False, private_reads=False, staged_ranges=None):
        reads, short_circuit = plan
        if not short_circuit and not staged_ranges:
            for bindings, branch, observed, ranges in self.task_guard_binding_paths(
                    reads, calls, projections, flow, required,
                    keep_numeric_bounds=keep_numeric_bounds, private_reads=private_reads):
                evaluation = _GuardEvaluation(ranges) if ranges else None
                values = tuple(self.task_guard_index_value(expr, bindings, calls, evaluation=evaluation)
                               for expr in expressions)
                yield values, branch, observed, ranges
            return

        pending = [({}, flow, required, staged_ranges or {})]
        completed = 0
        while pending:
            bindings, branch, observed, staged_ranges = pending.pop()
            try:
                evaluation = _GuardEvaluation(staged_ranges, allow_pending_reads=True)
                values = tuple(self.task_guard_index_value(expr, bindings, calls, evaluation=evaluation)
                               for expr in expressions)
            except _GuardReadPending as operand:
                # Replay with the next reached address or scalar value bound.
                key = operand.key
                if key not in reads:
                    raise _TaskOrderUnknown() from None
                if isinstance(operand, _GuardReferencePending):
                    operands = self.task_guard_capture_operand(
                        key, operand.source, calls, projections, branch, observed,
                        private_reads=private_reads, staged_ranges=staged_ranges)
                else:
                    operands = self.task_guard_read_paths(
                        key, operand.source, calls, projections, branch, observed,
                        keep_numeric_bounds=keep_numeric_bounds, private_reads=private_reads,
                        staged_ranges=staged_ranges, captured=operand.location)
                paths = self.task_guard_bind_paths(key, operands, bindings, branch)
            except _GuardSplitPending as split:
                paths = self.task_guard_split_paths(split.argument, bindings, branch, observed, staged_ranges)
            else:
                completed += 1
                yield values, branch, observed, staged_ranges
                continue
            remaining = MAX_SERVICE_CASES - completed - len(pending)
            next_paths = tuple(islice(paths, remaining + 1))
            if len(next_paths) > remaining:
                raise _TaskOrderUnknown()
            pending.extend(reversed(next_paths))

    def task_guard_split_paths(self, argument, bindings, flow, required, staged_ranges):
        location = argument.location
        previous = staged_ranges.get(location.key)
        argument = self.intersect_guard_argument_ranges(previous, argument)
        original = self.storage_read_fact(location, flow, True)
        related = {key: value for key, value in bindings.items()
                   if isinstance(value, _Value) and value.guard_index_source is not None
                   and value.guard_index_source.location.key == location.key}
        for interval in argument.intervals:
            branch = self.task_narrow_guard_index_source(location, interval, flow)
            if branch is None:
                continue
            narrowed = {key: self.refine_guard_argument_binding(value, interval) for key, value in related.items()}
            if any(value is None for value in narrowed.values()):
                continue
            fact = self.storage_read_fact(location, branch, True)
            active = _GuardArgumentRange(location, (interval,))
            if (active == previous and self.same_guard_scalar_fact(original, fact)
                    and all(self.same_guard_scalar_fact(related[key], value) for key, value in narrowed.items())):
                raise _TaskOrderUnknown()
            yield bindings | narrowed, branch, required, staged_ranges | {location.key: active}

    def task_guard_array_paths(self, root, node, flow, required, *, checked=None, captured=(), rank=None,
                               allow_retained_record=False):
        if rank is None:
            rank = len(node['args']) - 1
        indices = node['args'][1 + len(captured):1 + rank]
        shape = self.array_selection_shape(root, rank, allow_aggregate=True, allow_retained_record=allow_retained_record)
        if checked is None:
            checked = self.task_guard_indices(indices)
        if shape is None or checked is None:
            raise _TaskOrderUnknown()
        plan, calls, projections = checked
        try:
            count = 0
            paths = self.task_guard_expression_paths(
                indices, plan, calls, projections, flow.copy(), required, keep_numeric_bounds=True,
            )
            for indices_at_case, candidate, observed, ranges in paths:
                values = (*captured, *indices_at_case)
                for cell, branch, _ in self.task_guard_index_choices(root, shape, values, node, candidate, ranges):
                    count += 1
                    if count > MAX_SERVICE_CASES:
                        raise _TaskOrderUnknown()
                    yield cell, branch, observed
        except _TaskOrderUnknown:
            self.unresolved_at('dynamic-address', f'Computed index for {root.path} may fail or exceed analysis bounds', node)
            raise

    def task_guard_index_choices(self, root, shape, indices, node, flow, ranges):
        paths = [(root, flow, ranges)]
        for value, size in zip(indices, shape, strict=True):
            expanded = []
            for parent, branch, known in paths:
                for index, selected, active in self.task_guard_subscript_cases(value, branch, known):
                    self.tick()
                    if type(index) is not int or not 1 <= index <= size:
                        self.unresolved_at('dynamic-address', f'Possible indexes for {root.path} must fit 1..{size}', node)
                        raise _TaskOrderUnknown()
                    if len(expanded) == MAX_SERVICE_CASES:
                        self.unresolved_at('dynamic-address', f'Too many possible index combinations for {root.path}', node)
                        raise _TaskOrderUnknown()
                    cell = self.child(parent, 'index', index, node)
                    if cell is None:
                        raise _TaskOrderUnknown()
                    expanded.append((cell, selected, active))
            paths = expanded
        for cell, branch, known in paths:
            yield cell, branch.copy() if len(paths) > 1 else branch, known

    def task_guard_subscript_cases(self, value, flow, ranges):
        source = value.guard_index_source
        if value.constant is UNKNOWN and isinstance(source, _GuardResultCases):
            choices = scalar_options(value)
            pairs = source.result_ranges(choices) if choices else None
            if pairs is not None:
                for index, interval in pairs:
                    for branch, known in self.task_guard_index_source_paths(source.location, interval, flow, ranges):
                        yield index, branch, known
                return
        if value.constant is UNKNOWN and isinstance(source, _GuardIndexSource) and source.integral_result:
            # Derive this axis from the source bounds left by previous axes.
            location = source.location
            fact = self.storage_read_fact(location, flow, True)
            bounds = real_value_bounds(fact) if location.spec == ['REAL'] else integer_value_bounds(fact)
            if bounds is None:
                raise _TaskOrderUnknown()
            active = self.intersect_guard_argument_ranges(
                ranges.get(location.key), _GuardArgumentRange(location, (bounds,)))
            for window in active.intervals:
                narrowed = self.refine_guard_argument_binding(value, window)
                if narrowed is None:
                    continue
                known = ranges | {location.key: _GuardArgumentRange(location, (window,))}
                for index, in self.bounded_task_operand_cases((narrowed,)):
                    if type(index) is not int:
                        raise _TaskOrderUnknown()
                    interval = source.argument_interval(index, index)
                    if interval is not None:
                        for branch, selected in self.task_guard_index_source_paths(location, interval, flow, known):
                            yield index, branch, selected
            return
        for index, in self.bounded_task_operand_cases((value,)):
            yield index, flow, ranges

    def task_guard_index_source_paths(self, location, interval, flow, ranges):
        # Flow stores an enclosing span. Keep the exact selected windows for
        # later operands in this checked expression.
        key = location.key
        active = self.intersect_guard_argument_ranges(ranges.get(key), _GuardArgumentRange(location, (interval,)))
        for selected in active.intervals:
            branch = self.task_narrow_guard_index_source(location, selected, flow)
            if branch is not None:
                yield branch, ranges | {key: _GuardArgumentRange(location, (selected,))}

    def task_narrow_guard_index_source(self, location, interval, flow):
        self.tick()
        fact = self.storage_read_fact(location, flow, True)
        real = location.spec[0] == 'REAL'
        bounds = real_value_bounds(fact) if real else integer_value_bounds(fact)
        if bounds is None:
            raise _TaskOrderUnknown()
        known = fact.real_bounds if isinstance(fact.real_bounds, RoundTruncRange) else bounds
        interval = intersect_guard_intervals(known, interval)
        if interval is None:
            return None
        low, high = guard_interval_bounds(interval)
        if not real:
            low, high = math.ceil(low), math.floor(high)
        if low > high:
            return None
        options = scalar_options(fact, real=real)
        choices = tuple(value for value in options if low <= value <= high
                        and intersect_guard_intervals(interval, (value, value)) is not None)
        if options and not choices:
            return None
        branch = flow.copy()
        self.refine_task_branch_value(branch, location, choices, interval if real else (low, high))
        return branch

    def task_guard_index_value(self, node, names, calls, samples=None, *, evaluation=None, condition=None):
        self.tick()
        while node['kind'] == 'group':
            node = node['args'][0]
        kind, value = node['kind'], node['value']
        if (kind in ('name', 'field', 'index')
                or kind == 'call' and value in SAMPLE_METADATA_ARITIES and id(node) not in calls):
            key = value if kind == 'name' else id(node)
            binding = names.get(key)
            if binding is None:
                if evaluation is not None and evaluation.allow_pending_reads:
                    raise _GuardReadPending(key, node)
                raise _TaskOrderUnknown()
            if isinstance(binding, _GuardReference):
                raise _GuardReadPending(binding.key, binding.source, binding.location)
            return binding
        if kind == 'wait_sample':
            if not isinstance(value, _Value):
                raise _TaskOrderUnknown()
            # A captured value survives later writes to the cell it came from.
            return replace(value, guard_index_source=None) if value.guard_index_source is not None else value
        if kind == 'repeat_eval':
            if samples is None or id(node) not in samples:
                raise _TaskOrderUnknown()
            sampled = samples[id(node)]
            return replace(sampled, guard_index_source=None) if sampled.guard_index_source is not None else sampled
        if kind == 'binary' and node.get('evaluation') == 'short-circuit':
            left, right = node['args']
            first = self.task_guard_index_value(left, names, calls, samples, evaluation=evaluation,
                                                condition=condition)
            if type(first.constant) is not bool:
                raise _TaskOrderUnknown()
            if first.constant == (value == 'OR'):
                return first
            second = self.task_guard_index_value(right, names, calls, samples, evaluation=evaluation,
                                                 condition=condition)
            if type(second.constant) is not bool:
                raise _TaskOrderUnknown()
            return second
        if kind in ('unary', 'binary'):
            args = [self.task_guard_index_value(arg, names, calls, samples, evaluation=evaluation,
                                               condition=condition)
                    for arg in node['args']]
            result = self.checked_task_operator(node, args)
            if value in ('+', '-') and result.constant is UNKNOWN:
                if kind == 'binary':
                    correlated = self.task_guard_cancelling_result(
                        value, *args, evaluation=evaluation, condition=condition)
                    if correlated is not None:
                        return correlated
                if result.spec == ['INTEGER']:
                    return self.task_guard_affine_result(result, value, args)
            return result
        if kind == 'call':
            routine = calls.get(id(node))
            if routine is not None:
                return self.task_guard_index_call(node, names, calls, routine, samples, evaluation=evaluation,
                                                  condition=condition)
            args = []
            for index, arg in enumerate(node['args']):
                operand = self.task_guard_index_value(arg, names, calls, samples, evaluation=evaluation,
                                                      condition=condition)
                converted = self.checked_task_builtin_argument(node, index, operand)
                args.append(self.keep_guard_index_source(operand, converted))
            result = self.checked_task_builtin(node, args)
            if value in ('ROUND', 'TRUNC') and result.spec == ['INTEGER']:
                return self.keep_guard_index_source(args[0], result, rounding=value)
            return result
        if kind == 'real_literal':
            return _Value(float(value))
        return _Value(PREDEFINED_CONSTANTS.get(value, UNKNOWN) if kind == 'predefined' else value)

    @staticmethod
    def task_guard_affine_result(result, operator, operands):
        sign = -1 if operator == '-' else 1
        first = operands[0]
        if len(operands) == 1:
            source, direction, offset = first.guard_index_source, sign, 0
        else:
            second = operands[1]
            if first.guard_index_source is not None and type(second.constant) is int:
                source, direction, offset = first.guard_index_source, 1, sign * second.constant
            elif type(first.constant) is int:
                source, direction, offset = second.guard_index_source, sign, first.constant
            else:
                return result
        if source is not None and (isinstance(source, _GuardResultCases) or source.integral_result):
            return replace(result, guard_index_source=source.transformed(direction, offset))
        return result

    def task_guard_cancelling_result(self, operator, first, second, *, evaluation, condition):
        """Evaluate checked INTEGER projections whose varying terms cancel."""
        left, right = first.guard_index_source, second.guard_index_source
        sign = -1 if operator == '-' else 1
        if (not isinstance(left, _GuardIndexSource) or not isinstance(right, _GuardIndexSource)
                or left.location.key != right.location.key or left.direction != -sign * right.direction
                or not left.integral_result or not right.integral_result
                or not first.spec or first.spec[0] not in INTEGRAL_TYPES
                or not second.spec or second.spec[0] not in INTEGRAL_TYPES
                or integer_value_bounds(first) is None or integer_value_bounds(second) is None):
            return None
        offset = left.offset + sign * right.offset
        lower, upper = INTEGER_DOMAINS['INTEGER']
        if left.operation == right.operation:
            return _Value(offset, spec=['INTEGER']) if lower <= offset <= upper else None
        if {left.operation, right.operation} != {'ROUND', 'TRUNC'}:
            return None
        bounds = self.task_guard_projection_overlap(first, second)
        if bounds is None:
            return None
        active = _GuardArgumentRange(left.location, (bounds,))
        if evaluation is not None:
            active = self.intersect_guard_argument_ranges(evaluation.ranges.get(left.location.key), active)
        if condition is not None and condition.location.key == left.location.key:
            active = self.intersect_guard_argument_ranges(condition, active)
        direction = left.direction if left.operation == 'ROUND' else -left.direction
        cases = {}
        for difference in (-1, 0, 1):
            window = round_trunc_difference_range(bounds, difference)
            if window is None:
                continue
            for interval in active.intervals:
                selected = intersect_guard_intervals(interval, window)
                if selected is not None:
                    cases[offset + direction * difference, selected] = None
        choices = tuple(sorted({value for value, _ in cases}))
        if not choices or len(cases) > MAX_SERVICE_CASES or choices[0] < lower or choices[-1] > upper:
            return None
        if len(choices) == 1:
            return _Value(choices[0], spec=['INTEGER'])
        return _Value(spec=['INTEGER'], scalar_choices=choices, integer_bounds=(choices[0], choices[-1]),
                      guard_index_source=_GuardResultCases(left.location, tuple(cases)))

    def task_guard_index_call(self, node, names, calls, routine, samples, *, evaluation, condition):
        bindings = {name: _Value(value) for name, value in routine.constants.items()}
        for (formal, spec), mode, actual in zip(routine.parameters.items(), node['passing'], node['args'], strict=True):
            if formal in routine.optional_references:
                while actual['kind'] == 'group':
                    actual = actual['args'][0]
                key = actual['value'] if actual['kind'] == 'name' else id(actual)
                value = names.get(key)
                if value is None:
                    if evaluation is not None and evaluation.allow_pending_reads:
                        raise _GuardReferencePending(key, actual)
                    raise _TaskOrderUnknown()
            elif mode == 'value' and spec == ['BOOLEAN']:
                value = self.task_guard_boolean_value(actual, names, calls, condition, samples,
                                                      evaluation=evaluation)
            else:
                value = self.task_guard_index_value(actual, names, calls, samples, evaluation=evaluation,
                                                   condition=condition)
            if mode == 'reference':
                if not value.spec or not rt.parameter_accepts(tuple_spec(spec), tuple_spec(value.spec)):
                    raise _TaskOrderUnknown()
            else:
                converted = self.checked_task_scalar_argument(spec, value, actual)
                value = self.keep_guard_index_source(value, converted)
            bindings[formal] = value
        captured = {}
        if condition is not None or evaluation is not None:
            origins = {value.guard_index_source.location.key for value in bindings.values()
                       if isinstance(value, _Value) and value.guard_index_source is not None}
            if condition is not None and condition.location.key not in origins:
                condition = None
            if evaluation is not None:
                captured = {key: source for key, source in evaluation.ranges.items() if key in origins}
                if condition is None and len(captured) == 1:
                    condition = next(iter(captured.values()))
        # A captured reference can request its own value. A missing local
        # cannot request a read from the caller's expression.
        deferred = any(isinstance(value, _GuardReference) for value in bindings.values())
        scope = _GuardEvaluation(captured, deferred_references=deferred) if captured or deferred else None
        paths = self.task_guard_routine_body(routine.body, routine, bindings, calls, condition, evaluation=scope)
        if paths.continues or paths.returned is None:
            raise _TaskOrderUnknown()
        return paths.returned

    @staticmethod
    def keep_guard_index_source(value, converted, *, rounding='TRUNC'):
        source = value.guard_index_source
        if converted is value or source is None or not converted.complete or converted.uninitialized:
            return converted
        if value.spec == converted.spec:
            return replace(converted, guard_index_source=source)
        target = converted.spec[0]
        if value.spec and value.spec[0] in INTEGRAL_TYPES and target in ('REAL', *INTEGRAL_TYPES):
            return replace(converted, guard_index_source=source)
        if value.spec == ['REAL'] and target in INTEGRAL_TYPES:
            if isinstance(source, _GuardIndexSource) and not source.integral_result:
                source = replace(source, operation=rounding)
            return replace(converted, guard_index_source=source)
        return converted

    @staticmethod
    def refine_guard_argument_binding(value, interval):
        """Restrict a local copy using its relationship to the original argument."""
        source = value.guard_index_source
        real = value.spec == ['REAL']
        options = scalar_options(value, real=real)
        low, high = guard_interval_bounds(interval)
        if isinstance(source, _GuardResultCases):
            pairs = source.result_ranges(options)
            if not pairs:
                return value
            selected = {index for index, window in pairs if intersect_guard_intervals(interval, window) is not None}
            choices = tuple(option for option in options if option in selected)
            if not choices:
                return None
            low, high = min(choices), max(choices)
        else:
            bounds = real_value_bounds(value) if real else integer_value_bounds(value)
            if bounds is None:
                return value
            low, high = source.result_interval(low, high)
            low, high = max(bounds[0], low), min(bounds[1], high)
            if not real or source.integral_result:
                low, high = math.ceil(low), math.floor(high)
            if low > high:
                return None
            choices = tuple(option for option in options if low <= option <= high)
            if options and not choices:
                return None
        if value.constant is not UNKNOWN:
            return value
        if len(choices) == 1:
            return replace(value, constant=choices[0], scalar_choices=(), integer_bounds=None, real_bounds=None)
        if value.spec == ['BOOLEAN']:
            return replace(value, scalar_choices=choices)
        if real:
            # A singleton range at zero can still contain both signs.
            constant = float(low) if low == high and low != 0 else UNKNOWN
            return replace(value, constant=constant, scalar_choices=choices, real_bounds=(float(low), float(high)))
        constant = low if low == high else UNKNOWN
        return replace(value, constant=constant, scalar_choices=choices, integer_bounds=(low, high))

    def task_guard_routine_operand(self, node, bindings, calls, condition, samples=None, *, evaluation=None):
        if condition is not None:
            related = {name: value for name, value in bindings.items()
                       if isinstance(value, _Value) and value.guard_index_source is not None
                       and value.guard_index_source.location.key == condition.location.key}
            if related:
                values, slices = [], []
                for interval in condition.intervals:
                    self.tick()
                    narrowed = {name: self.refine_guard_argument_binding(value, interval)
                                for name, value in related.items()}
                    if all(value is not None for value in narrowed.values()):
                        active = _GuardArgumentRange(condition.location, (interval,))
                        values.append(self.task_guard_index_value(
                            node, bindings | narrowed, calls, samples, evaluation=evaluation, condition=active))
                        slices.append(active)
                if not values:
                    raise _TaskOrderUnknown()
                try:
                    return self.join_guard_scalar_facts(values, slices)
                except _TaskOrderUnknown:
                    # The existing widened evaluator can still handle some unmergeable results.
                    pass
        return self.task_guard_index_value(node, bindings, calls, samples, evaluation=evaluation,
                                          condition=condition)

    def task_guard_routine_body(self, body, routine, bindings, calls, condition=None, *, evaluation=None):
        returned = None
        for statement in body:
            self.tick()
            try:
                paths = self.task_guard_routine_statement(statement, routine, bindings, calls, condition, evaluation)
            except (_GuardReadPending, _GuardSplitPending) as pending:
                self.task_guard_replay_read(pending, condition, returned=returned)
            returned = self.join_guard_returns(returned, paths.returned)
            if not paths.continues:
                return _GuardRoutinePaths(returned, False)
            condition = paths.condition
        return _GuardRoutinePaths(returned, True, condition)

    def task_guard_routine_statement(self, statement, routine, bindings, calls, condition, evaluation):
        kind, args = statement['kind'], statement['args']
        if kind in STRUCTURED_LOOPS:
            return self.task_guard_routine_loop(statement, routine, bindings, calls, condition, evaluation)
        if kind == 'if':
            return self.task_guard_routine_if(statement, routine, bindings, calls, condition, evaluation)
        if kind == 'select':
            selector = args[0]
            test = selector
            while test['kind'] == 'group' or test['kind'] == 'unary' and test['value'] == 'NOT':
                test = test['args'][0]
            operand = self.task_guard_routine_operand
            if test['kind'] == 'binary' and (test.get('evaluation') == 'short-circuit'
                                            or test['value'] in REVERSED_COMPARISONS):
                operand = self.task_guard_boolean_value
            value = operand(selector, bindings, calls, condition, evaluation=evaluation)
            return self.task_guard_select(statement, value, routine, bindings, calls, condition, evaluation)
        local = args[0]['value'] if kind == 'assign' else None
        spec = routine.local_types[local] if local is not None else routine.result
        operand = self.task_guard_boolean_value if spec == ['BOOLEAN'] else self.task_guard_routine_operand
        value = operand(args[-1], bindings, calls, condition, evaluation=evaluation)
        converted = self.checked_task_scalar(spec, value, statement, result=kind == 'return')
        result = self.keep_guard_index_source(value, converted)
        if kind == 'return':
            return _GuardRoutinePaths(self.task_guard_return_condition(result, condition), False)
        bindings[local] = result
        return _GuardRoutinePaths(None, True, condition)

    def task_guard_boolean_value(self, node, bindings, calls, condition, samples=None, *, evaluation=None):
        try:
            outcomes = self.task_guard_test_conditions(node, bindings, calls, condition, samples,
                                                        evaluation=evaluation)
        except _GuardPredicateUnmapped:
            # Keep the ordinary scalar value when its truth-to-argument relation is unknown.
            return self.task_guard_routine_operand(node, bindings, calls, condition, samples,
                                                   evaluation=evaluation)
        values = tuple(_Value(flag, spec=['BOOLEAN']) for flag in outcomes)
        return self.join_guard_scalar_facts(values, tuple(outcomes.values()))

    def task_guard_routine_if(self, node, routine, bindings, calls, condition, evaluation):
        predicate, = node['args']
        outcomes = self.task_guard_test_conditions(predicate, bindings, calls, condition, evaluation=evaluation)
        bodies = tuple(node['body'] if selected else node['alternate'] for selected in outcomes)
        conditions = tuple(outcomes.values())
        if len(bodies) == 1:
            return self.task_guard_routine_body(bodies[0], routine, bindings, calls, conditions[0], evaluation=evaluation)
        return self.task_guard_join_branches(bodies, conditions, routine, bindings, calls, None, evaluation)

    def task_guard_test_conditions(self, predicate, bindings, calls, condition, samples=None, *, evaluation=None):
        def evaluate(node, active):
            return self.task_guard_routine_operand(node, bindings, calls, active, samples,
                                                   evaluation=evaluation)

        tests = self.task_guard_routine_test(predicate, evaluate, condition, evaluation)
        cases = tuple(islice(tests, MAX_SERVICE_CASES + 1))
        if not cases or len(cases) > MAX_SERVICE_CASES:
            raise _TaskOrderUnknown()
        outcomes = {}
        for selected, active in cases:
            outcomes.setdefault(selected, []).append(active)
        return {selected: self.union_guard_argument_ranges(ranges) for selected, ranges in outcomes.items()}

    def task_guard_routine_test(self, node, evaluate, condition, evaluation):
        self.tick()
        while node['kind'] == 'group':
            node = node['args'][0]
        kind, operator = node['kind'], node['value']
        if kind == 'unary' and operator == 'NOT':
            for selected, active in self.task_guard_routine_test(node['args'][0], evaluate, condition, evaluation):
                yield not selected, active
            return
        if kind == 'binary' and node.get('evaluation') == 'short-circuit':
            left, right = node['args']
            stop = operator == 'OR'
            cases = self.task_guard_routine_test(left, evaluate, condition, evaluation)
            skips_right = False
            if evaluation is not None and (evaluation.allow_pending_reads or evaluation.deferred_references):
                cases = tuple(islice(cases, MAX_SERVICE_CASES + 1))
                if len(cases) > MAX_SERVICE_CASES:
                    raise _TaskOrderUnknown()
                skips_right = any(selected == stop for selected, _ in cases)
            for selected, active in cases:
                if selected == stop:
                    yield selected, active
                else:
                    try:
                        yield from self.task_guard_routine_test(right, evaluate, active, evaluation)
                    except (_GuardReadPending, _GuardSplitPending):
                        # Partition the outer test before resuming anything reached only on its right.
                        if skips_right:
                            raise _GuardSplitPending(self.task_guard_disjoint_ranges(cases, stop)) from None
                        raise
            return
        if kind == 'binary' and operator in ('=', '<>'):
            left, right = node['args']
            for predicate, literal in ((left, right), (right, left)):
                limit = self.task_guard_literal(literal)
                if type(limit) is bool:
                    same = limit == (operator == '=')
                    for selected, active in self.task_guard_routine_test(predicate, evaluate, condition, evaluation):
                        yield selected == same, active
                    return

        result = evaluate(node, condition)
        if type(result.constant) is bool:
            yield result.constant, condition
            return
        source = result.guard_index_source
        if result.spec == ['BOOLEAN'] and isinstance(source, _GuardResultCases):
            pairs = source.result_ranges(scalar_options(result))
            if not pairs:
                raise _TaskOrderUnknown()
            yield from self.task_guard_condition_paths(source.location, pairs, condition, evaluation)
            return
        if kind != 'binary' or operator not in REVERSED_COMPARISONS:
            raise _GuardPredicateUnmapped()
        first, second = (evaluate(arg, condition) for arg in node['args'])
        if first.constant is UNKNOWN and second.constant is UNKNOWN:
            shared = self.task_guard_shared_comparison(operator, first, second)
            if shared is not None:
                location, ranges = shared
                yield from self.task_guard_condition_paths(location, ranges, condition, evaluation)
                return
        if second.guard_index_source is not None and type(first.constant) in (bool, int, float):
            first, second = second, first
            operator = REVERSED_COMPARISONS[operator]
        source = first.guard_index_source
        limit = second.constant
        if not second.complete or second.uninitialized:
            raise _TaskOrderUnknown()
        if (type(limit) is bool and operator in ('=', '<>') and first.spec == ['BOOLEAN']
                and isinstance(source, _GuardResultCases)):
            pairs = source.result_ranges(scalar_options(first))
            if not pairs:
                raise _TaskOrderUnknown()
            equal = operator == '='
            cases = (((flag is limit) == equal, interval) for flag, interval in pairs)
            yield from self.task_guard_condition_paths(source.location, cases, condition, evaluation)
            return
        if source is None or type(limit) not in (int, float) or not math.isfinite(limit):
            raise _GuardPredicateUnmapped()
        real = first.spec == ['REAL']
        bounds = real_value_bounds(first) if real else integer_value_bounds(first)
        if bounds is None:
            raise _TaskOrderUnknown()
        options = scalar_options(first, real=real)
        for selected, (low, high) in comparison_paths(bounds, operator, limit, real=real):
            choices = tuple(choice for choice in options if low <= choice <= high)
            if options and not choices:
                continue
            if isinstance(source, _GuardResultCases):
                pairs = source.result_ranges(choices)
                if not pairs:
                    raise _TaskOrderUnknown()
                intervals = tuple(interval for _, interval in pairs)
            else:
                interval = source.argument_interval(low, high)
                if interval is None:
                    continue
                intervals = (interval,)
            active = self.task_guard_comparison_range(source.location, intervals, condition, evaluation)
            if active is None or active.intervals:
                yield selected, active

    def task_guard_comparison_range(self, location, intervals, condition, evaluation):
        selected = _GuardArgumentRange(location, intervals)
        if evaluation is not None:
            captured = evaluation.ranges.get(location.key)
            selected = self.intersect_guard_argument_ranges(captured, selected)
            if not selected.intervals:
                return selected
            if selected == captured:
                # The saved constraint already establishes this outcome. Leave
                # the condition available for a later test on another source.
                return condition
        return self.intersect_guard_argument_ranges(condition, selected)

    def task_guard_condition_paths(self, location, cases, condition, evaluation):
        for selected, interval in cases:
            if interval is None:
                continue
            active = self.task_guard_comparison_range(location, (interval,), condition, evaluation)
            if active is None or active.intervals:
                yield selected, active

    def task_guard_disjoint_ranges(self, cases, stop):
        skipped = self.union_guard_argument_ranges([active for selected, active in cases if selected == stop])
        reached = self.union_guard_argument_ranges([active for selected, active in cases if selected != stop])
        combined = self.union_guard_argument_ranges((skipped, reached))
        if combined is None:
            raise _TaskOrderUnknown()
        for left, right in product(skipped.intervals, reached.intervals):
            self.tick()
            if intersect_guard_intervals(left, right) is not None:
                raise _TaskOrderUnknown()
        return combined

    def task_guard_replay_read(self, pending, condition, skipped=(), *, returned=None):
        """Partition the paths before replaying a read reached on only some of them."""
        if returned is not None:
            source = returned.guard_index_source
            if not isinstance(source, _GuardResultCases):
                raise _TaskOrderUnknown() from None
            completed = _GuardArgumentRange(source.location, tuple(interval for _, interval in source.intervals))
            skipped = (*skipped, completed)
        if not skipped:
            raise pending
        cases = [(False, active) for active in skipped]
        cases.append((True, condition))
        raise _GuardSplitPending(self.task_guard_disjoint_ranges(cases, False)) from None

    def task_guard_shared_comparison(self, operator, first, second):
        left, right = first.guard_index_source, second.guard_index_source
        if left is None or right is None or left.location.key != right.location.key:
            return None
        if (isinstance(left, _GuardIndexSource) and isinstance(right, _GuardIndexSource)
                and left.integral_result and right.integral_result and left.operation == right.operation):
            left_bounds, right_bounds = real_value_bounds(first), real_value_bounds(second)
            if left_bounds is None or right_bounds is None:
                return None
            cases = affine_comparison_paths(
                (math.ceil(left_bounds[0]), math.floor(left_bounds[1])),
                (math.ceil(right_bounds[0]), math.floor(right_bounds[1])),
                operator, (left.direction, left.offset), (right.direction, right.offset),
            )
            return left.location, ((selected, left.argument_interval(*interval)) for selected, interval in cases)
        if first.spec != ['BOOLEAN'] and second.spec != ['BOOLEAN']:
            left_cases = self.task_guard_finite_cases(first)
            right_cases = self.task_guard_finite_cases(second)
            if left_cases and right_cases:
                return left.location, self.task_guard_mapped_comparison_paths(operator, left_cases, right_cases)
        if (isinstance(left, _GuardIndexSource) and isinstance(right, _GuardIndexSource)
                and {left.operation, right.operation} == {'ROUND', 'TRUNC'}):
            bounds = self.task_guard_projection_overlap(first, second)
            if bounds is not None:
                return left.location, round_trunc_comparison_paths(bounds, operator, left.projection, right.projection)
        return None

    @staticmethod
    def task_guard_projection_overlap(first, second):
        left_bounds, right_bounds = real_value_bounds(first), real_value_bounds(second)
        left = first.guard_index_source.argument_interval(*left_bounds) if left_bounds is not None else None
        right = second.guard_index_source.argument_interval(*right_bounds) if right_bounds is not None else None
        return intersect_guard_intervals(left, right) if left is not None and right is not None else None

    @staticmethod
    def task_guard_finite_cases(fact):
        """Map bounded operand results back to intervals of their source."""
        source = fact.guard_index_source
        choices = scalar_options(fact, real=True)
        if isinstance(source, _GuardResultCases):
            return source.result_ranges(choices)
        if not isinstance(source, _GuardIndexSource) or not source.integral_result:
            return None
        if not choices:
            bounds = real_value_bounds(fact)
            if bounds is None:
                return None
            low, high = math.ceil(bounds[0]), math.floor(bounds[1])
            if low > high or high - low >= MAX_SERVICE_CASES:
                return None
            choices = range(low, high + 1)
        pairs = tuple((choice, source.argument_interval(choice, choice)) for choice in choices)
        return pairs if all(interval is not None for _, interval in pairs) else None

    def task_guard_mapped_comparison_paths(self, operator, left_cases, right_cases):
        for (left_value, left), (right_value, right) in product(left_cases, right_cases):
            self.tick()
            interval = intersect_guard_intervals(left, right)
            if interval is not None:
                selected, _ = next(comparison_paths((left_value, left_value), operator, right_value))
                yield selected, interval

    def task_guard_routine_loop(self, node, routine, bindings, calls, condition, evaluation):
        if node['kind'] == 'for':
            return self.task_guard_routine_for(node, routine, bindings, calls, condition, evaluation)
        repeat = node['kind'] == 'repeat'
        predicate, = node['args']
        exits, exit_conditions = [], []
        samples = None
        returned = None
        try:
            # The last test can exit just after the final permitted iteration.
            for iterations in range(MAX_LOOP_ITERATIONS + 1):
                self.tick()
                if repeat and iterations == 1:
                    samples = {}
                    for capture in guard_repeat_captures(predicate, self.tick):
                        operand, = capture['args']
                        value = self.task_guard_routine_operand(operand, bindings, calls, condition, samples,
                                                                evaluation=evaluation)
                        if not value.complete or value.uninitialized or value.constant is UNKNOWN:
                            raise _TaskOrderUnknown()
                        samples[id(capture)] = value
                if not repeat or iterations:
                    outcomes = self.task_guard_test_conditions(predicate, bindings, calls, condition, samples,
                                                               evaluation=evaluation)
                    if repeat in outcomes:
                        # Exited paths retain their local values while other paths iterate.
                        exits.append(bindings.copy())
                        exit_conditions.append(outcomes[repeat])
                    continues_on = not repeat
                    if continues_on not in outcomes:
                        break
                    condition = outcomes[continues_on]
                if iterations == MAX_LOOP_ITERATIONS:
                    raise _TaskOrderUnknown()
                paths = self.task_guard_routine_body(node['body'], routine, bindings, calls, condition,
                                                     evaluation=evaluation)
                returned = self.join_guard_returns(returned, paths.returned)
                if not paths.continues:
                    break
                condition = paths.condition
        except (_GuardReadPending, _GuardSplitPending) as pending:
            self.task_guard_replay_read(pending, condition, exit_conditions, returned=returned)
        return self.task_guard_join_continuations(bindings, exits, exit_conditions, returned)

    def task_guard_routine_for(self, node, routine, bindings, calls, condition, evaluation):
        counter, initial, final, direction = node['args']
        name = counter['value']
        spec = routine.local_types[name]
        step = 1 if direction == 'TO' else -1
        headers = []
        starts = tuple(self.task_guard_for_bound_cases(initial, spec, bindings, calls, condition, evaluation))
        for index, (start, active) in enumerate(starts):
            captured = bindings.copy()
            # The final bound reads the counter after the initial value has been stored.
            captured[name] = self.checked_task_scalar(spec, _Value(start), counter)
            try:
                for stop, selected in self.task_guard_for_bound_cases(final, spec, captured, calls, active, evaluation):
                    if len(headers) == MAX_SERVICE_CASES:
                        raise _TaskOrderUnknown()
                    headers.append((captured, range(start, stop + step, step), selected))
            except (_GuardReadPending, _GuardSplitPending) as pending:
                skipped = [other for position, (_, other) in enumerate(starts) if position != index]
                self.task_guard_replay_read(pending, active, skipped)

        returned = None
        exits, exit_conditions = [], []
        for index, (captured, sequence, active) in enumerate(headers):
            candidate = captured.copy()
            for iterations, value in enumerate(sequence):
                self.tick()
                if iterations == MAX_LOOP_ITERATIONS:
                    raise _TaskOrderUnknown()
                candidate[name] = self.checked_task_scalar(spec, _Value(value), counter)
                try:
                    paths = self.task_guard_routine_body(node['body'], routine, candidate, calls, active,
                                                         evaluation=evaluation)
                except (_GuardReadPending, _GuardSplitPending) as pending:
                    skipped = [other for position, (_, _, other) in enumerate(headers) if position != index]
                    self.task_guard_replay_read(pending, active, skipped, returned=returned)
                returned = self.join_guard_returns(returned, paths.returned)
                if not paths.continues:
                    break
                active = paths.condition
            else:
                del candidate[name]
                exits.append(candidate)
                exit_conditions.append(active)
        return self.task_guard_join_continuations(bindings, exits, exit_conditions, returned)

    def task_guard_for_bound_cases(self, node, spec, bindings, calls, condition, evaluation):
        fact = self.task_guard_routine_operand(node, bindings, calls, condition, evaluation=evaluation)
        source = fact.guard_index_source
        for choice, in self.bounded_task_operand_cases((fact,)):
            self.tick()
            if type(choice) is not int:
                raise _TaskOrderUnknown()
            active = condition
            if source is not None and fact.constant is UNKNOWN:
                if isinstance(source, _GuardResultCases):
                    pairs = source.result_ranges((choice,))
                    if not pairs:
                        raise _TaskOrderUnknown()
                    intervals = tuple(interval for _, interval in pairs)
                else:
                    interval = source.argument_interval(choice, choice)
                    if interval is None:
                        continue
                    intervals = (interval,)
                active = self.task_guard_comparison_range(source.location, intervals, condition, evaluation)
                if active is not None and not active.intervals:
                    continue
            try:
                bound = rt.for_bound(tuple(spec), choice, node.get('line'))
            except rt.KarelRuntimeError:
                raise _TaskOrderUnknown() from None
            yield bound, active

    def checked_task_select_labels(self, node, value, label_values):
        kind = self.task_select_kind(value)
        category = kind if kind in ('BOOLEAN', 'STRING') else 'NUMERIC'
        if value.constant is UNKNOWN:
            if kind != 'BOOLEAN' or not scalar_options(value):
                self.checked_handoff_scalar(value)
        else:
            self.checked_select_value(value.constant, category, node['args'][0])
        checked = []
        for arm, label in select_case_labels(node):
            fact = next(label_values)
            choices = self.checked_task_select_label_choices(fact, label, selected=value, category=category)
            checked.append((arm, choices))
        return tuple(checked)

    def checked_task_select_label_choices(self, fact, label, *, selected, category):
        if fact.constant is UNKNOWN and not scalar_options(fact):
            kind = self.task_select_kind(fact)
            if not (kind in INTEGRAL_TYPES and fact.integer_bounds is not None
                    or kind == 'REAL' and fact.real_bounds is not None):
                raise _TaskOrderUnknown()
        return self.task_select_label_choices(fact, label, selected=selected, category=category)

    def task_guard_select_source_key(self, expression, bindings):
        def integral_name(node):
            name = node['value']
            value = bindings.get(name)
            if value is not None and (type(value.constant) is int or value.spec and value.spec[0] in INTEGRAL_TYPES):
                return name
            return None

        while expression['kind'] == 'group':
            expression = expression['args'][0]
        if expression['kind'] == 'name':
            name = expression['value']
            value = bindings.get(name)
            if value is not None and (type(value.constant) in (int, float)
                                      or value.spec and value.spec[0] in ('REAL', *INTEGRAL_TYPES)):
                return name, (1, 0)
            return None
        projection = integer_affine_projection(expression, integral_name, self.tick)
        if projection is None:
            return None
        name, direction, offset = projection
        return name, (direction, offset)

    def task_guard_select(self, node, value, routine, bindings, calls, condition, evaluation):
        sources = tuple(label for _, label in select_case_labels(node))
        operand = (self.task_guard_boolean_value if self.task_select_kind(value) == 'BOOLEAN'
                   else self.task_guard_routine_operand)
        values = tuple(operand(label, bindings, calls, condition, evaluation=evaluation) for label in sources)
        # Check all labels before using first-match order to dispatch.
        checked = self.checked_task_select_labels(node, value, iter(values))
        alternate = node['alternate'] if node['has_else'] else None
        mapped = self.task_guard_mapped_select(value, values, checked)
        if mapped is None:
            mapped = self.task_guard_affine_select(value, values, checked)
        if mapped is not None:
            bodies = tuple(alternate if arm is None else node['args'][1][arm][2] for arm in mapped)
            return self.task_guard_join_branches(bodies, tuple(mapped.values()), routine, bindings, calls, condition,
                                                 evaluation)

        def source_key(source):
            return self.task_guard_select_source_key(source, bindings)

        selector_key = source_key(node['args'][0])
        indices, fallback = self.task_distinct_select_label_indices(sources, checked, selector_key, source_key)
        labels = tuple(checked[index] for index in indices)
        affine = None
        if selector_key is not None and value.spec and value.spec[0] in INTEGRAL_TYPES:
            fact = bindings[selector_key[0]]
            affine = self.task_affine_integer_select_paths(fact, selector_key, tuple(sources[index] for index in indices),
                                                           tuple(values[index] for index in indices), labels, source_key)
        if affine is None:
            paths = self.task_select_paths(node, value, labels, excluded_strings=frozenset())
        else:
            paths, default_arm = affine
            if default_arm is not None:
                fallback = default_arm
        arms = {}
        count = 0
        for path in paths:
            arm = path.arm if path.arm is not None else fallback
            group = arms.setdefault(arm, [])
            count += 1
            if count <= MAX_SERVICE_CASES:
                group.append(path)
        if not arms or len(arms) > MAX_SERVICE_CASES:
            raise _TaskOrderUnknown()
        bodies = tuple(alternate if arm is None else node['args'][1][arm][2] for arm in arms)
        if len(bodies) == 1 and bodies[0] is not None:
            return self.task_guard_routine_body(bodies[0], routine, bindings, calls, condition, evaluation=evaluation)
        conditions = (None,) * len(bodies)
        if count <= MAX_SERVICE_CASES:
            conditions = self.task_guard_select_conditions(value, bindings, selector_key, affine is not None, arms)
        return self.task_guard_join_branches(bodies, conditions, routine, bindings, calls, condition, evaluation)

    def task_guard_affine_select(self, selector, labels, checked):
        if all(label.constant is not UNKNOWN for label in labels):
            return None
        origin, bounds = None, None
        choices = None
        projections = []
        for fact in (selector, *labels):
            if fact.constant is not UNKNOWN:
                if type(fact.constant) not in (int, float):
                    return None
                projections.append((0, fact.constant))
                continue
            source = fact.guard_index_source
            if not isinstance(source, _GuardIndexSource) or not source.integral_result:
                return None
            if origin is None:
                origin = replace(source, direction=1, offset=0)
            if source.location.key != origin.location.key or source.operation != origin.operation:
                return None
            limits = real_value_bounds(fact)
            interval = source.argument_interval(*limits, invert_rounding=False) if limits is not None else None
            if interval is None:
                return None
            low, high = interval if bounds is None else (max(bounds[0], interval[0]), min(bounds[1], interval[1]))
            if low > high:
                return None
            bounds = low, high
            options = scalar_options(fact, real=True)
            if options:
                projected = {source.direction * (int(item) - source.offset) for item in options if int(item) == item}
                choices = projected if choices is None else choices & projected
            projections.append((source.direction, source.offset))
        finite = ()
        if choices is not None:
            finite = tuple(sorted(item for item in choices if bounds[0] <= item <= bounds[1]))
            if not finite:
                return None
        cases = ((arm, projection) for (arm, _), projection in zip(checked, projections[1:], strict=True))
        dispatched = affine_select_paths(projections[0], cases, bounds=bounds, choices=finite, tick=self.tick)
        if dispatched is None:
            return None
        paths, default_arm = dispatched
        arms = {}
        for path in islice(paths, MAX_SERVICE_CASES + 1):
            arm = path.arm if path.arm is not None else default_arm
            arms.setdefault(arm, []).extend(self.task_guard_case_source_ranges(path, origin, None))
        if not arms or sum(map(len, arms.values())) > MAX_SERVICE_CASES:
            return None
        return {arm: _GuardArgumentRange(origin.location, tuple(intervals)) for arm, intervals in arms.items()}

    def task_guard_mapped_select(self, selector, labels, checked):
        if all(label.constant is not UNKNOWN for label in labels):
            return None
        facts = (selector, *labels)
        sources = tuple(fact.guard_index_source for fact in facts if fact.constant is UNKNOWN)
        operations = {source.operation for source in sources if isinstance(source, _GuardIndexSource)}
        mixed_rounding = len(operations) > 1
        if not mixed_rounding and not any(isinstance(source, _GuardResultCases) for source in sources):
            return None
        location = None
        origin = None
        operands = []
        for fact in facts:
            if fact.constant is not UNKNOWN:
                operands.append(((fact.constant, None),))
                continue
            source = fact.guard_index_source
            if source is None or (location is not None and location.key != source.location.key):
                return None
            location = source.location
            pairs = None
            if mixed_rounding or isinstance(source, _GuardResultCases):
                pairs = self.task_guard_finite_cases(fact)
            if pairs is None and isinstance(source, _GuardIndexSource) and source.integral_result:
                if origin is None:
                    origin = replace(source, offset=0, direction=1)
                options = scalar_options(fact, real=True)
                bounds = real_value_bounds(fact)
                if bounds is None:
                    return None
                ranges = ((item, item) for item in options) if options else (bounds,)
                pairs = tuple((source.projection, interval) for low, high in ranges
                              if (interval := source.argument_interval(low, high)) is not None)
            if not pairs:
                return None
            operands.append(pairs)

        def compare(first, second, interval):
            return self.task_guard_affine_case_matches(first, second, interval, origin)

        cases = ((arm, pairs) for (arm, _), pairs in zip(checked, operands[1:], strict=True))
        paths = mapped_select_paths(operands[0], cases, limit=MAX_SERVICE_CASES, tick=self.tick,
                                    compare=compare if origin is not None else None)
        if not paths:
            return None
        arms = {}
        for arm, _, interval in paths:
            arms.setdefault(arm, {})[interval] = None
        return {arm: _GuardArgumentRange(location, tuple(intervals)) if None not in intervals else None
                for arm, intervals in arms.items()}

    @staticmethod
    def task_guard_affine_case_matches(first, second, bounds, origin):
        if not isinstance(first, tuple) and not isinstance(second, tuple):
            yield first == second, bounds
            return
        left_operation, left_sign, left_offset = first if isinstance(first, tuple) else (None, 0, first)
        right_operation, right_sign, right_offset = second if isinstance(second, tuple) else (None, 0, second)
        if left_sign and right_sign and left_operation != right_operation:
            if {left_operation, right_operation} != {'ROUND', 'TRUNC'}:
                raise _TaskOrderUnknown()
            yield from round_trunc_comparison_paths(bounds, '=', first, second)
            return
        operation = left_operation if left_sign else right_operation
        if operation != origin.operation:
            origin = replace(origin, operation=operation)
        coordinate = affine_equality_coordinate((left_sign, left_offset), (right_sign, right_offset))
        if type(coordinate) is bool:
            yield coordinate, bounds
            return
        first, last = bounds
        low, high = origin.result_interval(first, last)
        if not low <= coordinate <= high:
            yield False, bounds
            return
        low, high = origin.argument_interval(coordinate, coordinate)
        low, high = max(first, low), min(last, high)
        if low > high:
            yield False, bounds
            return
        yield True, (low, high)
        real = origin.location.spec == ['REAL']
        if first < low:
            yield False, (first, math.nextafter(low, -math.inf) if real else low - 1)
        if high < last:
            yield False, (math.nextafter(high, math.inf) if real else high + 1, last)

    def task_guard_select_conditions(self, value, bindings, selector_key, source_coordinates, arms):
        source = value.guard_index_source
        projection = None
        if selector_key is not None and (source_coordinates or source is None):
            name, projection = selector_key
            source = bindings[name].guard_index_source
            if source_coordinates:
                projection = None
        if source is None:
            return (None,) * len(arms)
        conditions = []
        for paths in arms.values():
            ranges = tuple(self.task_guard_case_source_ranges(path, source, projection) for path in paths)
            if any(group is None for group in ranges):
                conditions.append(None)
                continue
            intervals = tuple(dict.fromkeys(interval for group in ranges for interval in group))
            conditions.append(_GuardArgumentRange(source.location, intervals)
                              if len(intervals) <= MAX_SERVICE_CASES else None)
        return tuple(conditions)

    def task_guard_case_source_ranges(self, path, source, projection):
        if projection is not None:
            path = self.project_integer_select_path(path, *projection)
        if isinstance(source, _GuardResultCases):
            pairs = source.result_ranges(path.choices)
            return tuple(interval for _, interval in pairs) if pairs else None
        if path.choices:
            low, high = min(path.choices), max(path.choices)
        else:
            interval = path.interval or path.real_interval
            if interval is None:
                return None
            low, high = interval
        interval = source.argument_interval(low, high)
        return (interval,) if interval is not None else ()

    def task_guard_join_branches(self, bodies, conditions, routine, bindings, calls, incoming, evaluation):
        # These arms execute only checked expressions and write only local bindings.
        returned, continuing, local_conditions = None, [], []
        feasible = []
        for body, condition in zip(bodies, conditions, strict=True):
            if condition is not None and evaluation is not None:
                captured = evaluation.ranges.get(condition.location.key)
                condition = self.intersect_guard_argument_ranges(captured, condition)
                if not condition.intervals:
                    continue
            condition = self.intersect_guard_argument_ranges(incoming, condition)
            if condition is not None and not condition.intervals:
                continue
            feasible.append((body, condition))
        for index, (body, condition) in enumerate(feasible):
            if body is None:
                raise _TaskOrderUnknown()
            candidate = bindings.copy()
            try:
                paths = self.task_guard_routine_body(body, routine, candidate, calls, condition, evaluation=evaluation)
            except (_GuardReadPending, _GuardSplitPending) as pending:
                skipped = [other for position, (_, other) in enumerate(feasible) if position != index]
                self.task_guard_replay_read(pending, condition, skipped)
            returned = self.join_guard_returns(returned, paths.returned)
            if paths.continues:
                continuing.append(candidate)
                local_conditions.append(paths.condition)
        return self.task_guard_join_continuations(bindings, continuing, local_conditions, returned)

    def task_guard_join_continuations(self, bindings, continuing, local_conditions, returned):
        if not continuing:
            if returned is None:
                raise _TaskOrderUnknown()
            return _GuardRoutinePaths(returned, False)
        # Only locals available on every path can be read after the join.
        available = set(continuing[0]).intersection(*continuing[1:])
        joined = {name: self.join_guard_scalar_facts([candidate[name] for candidate in continuing], local_conditions)
                  for name in continuing[0] if name in available}
        bindings.clear()
        bindings.update(joined)
        condition = self.union_guard_argument_ranges(local_conditions)
        return _GuardRoutinePaths(returned, True, condition)

    def intersect_guard_argument_ranges(self, incoming, selected):
        if incoming is None:
            return selected
        if selected is None or incoming.location.key != selected.location.key:
            return incoming
        intervals = {}
        for first, second in product(incoming.intervals, selected.intervals):
            self.tick()
            interval = intersect_guard_intervals(first, second)
            if interval is not None:
                intervals[interval] = None
                if len(intervals) > MAX_SERVICE_CASES:
                    return incoming
        return _GuardArgumentRange(incoming.location, tuple(intervals))

    @staticmethod
    def union_guard_argument_ranges(conditions):
        first = conditions[0]
        if first is None or any(item is None or item.location.key != first.location.key for item in conditions):
            return None
        intervals = tuple(dict.fromkeys(interval for item in conditions for interval in item.intervals))
        return _GuardArgumentRange(first.location, intervals) if len(intervals) <= MAX_SERVICE_CASES else None

    def join_guard_returns(self, first, second):
        if first is None:
            return second
        if second is None:
            return first
        return self.join_guard_scalar_facts((first, second))

    def task_guard_return_condition(self, value, condition):
        if condition is None or value.guard_index_source is not None:
            return value
        source = self.task_guard_join_result_cases((value,), (condition,))
        return replace(value, guard_index_source=source) if source is not None else value

    @staticmethod
    def task_guard_join_result_cases(values, conditions):
        location = None
        intervals = {}
        if not conditions:
            conditions = (None,) * len(values)
        for value, condition in zip(values, conditions, strict=True):
            choices = scalar_options(value)
            if not choices or any(type(choice) not in (int, bool) for choice in choices):
                return None
            source = value.guard_index_source
            if isinstance(source, _GuardResultCases):
                related = source.location
                pairs = source.result_ranges(choices)
                if pairs is None:
                    return None
            elif condition is not None:
                related = condition.location
                pairs = product(choices, condition.intervals)
            else:
                return None
            if location is not None and related.key != location.key:
                return None
            location = related
            intervals.update(dict.fromkeys(pairs))
            if len(intervals) > MAX_SERVICE_CASES:
                return None
        return _GuardResultCases(location, tuple(intervals)) if intervals else None

    def join_guard_scalar_facts(self, values, conditions=()):
        first = values[0]
        if all(self.same_guard_scalar_fact(first, value) for value in values[1:]):
            return first
        # A literal comparison result may carry a Boolean value without an explicit schema.
        boolean = all(value.spec == ['BOOLEAN'] or not value.spec and type(value.constant) is bool
                      for value in values)
        spec = ['BOOLEAN'] if boolean else first.spec
        if not boolean:
            if not spec or spec[0] not in INTEGRAL_TYPES or any(value.spec != spec for value in values):
                raise _TaskOrderUnknown()
        choices = merge_scalar_choices(scalar_options(value) for value in values)
        expected = bool if boolean else int
        if not choices or any(type(choice) is not expected for choice in choices):
            raise _TaskOrderUnknown()
        source = first.guard_index_source
        if any(value.guard_index_source != source for value in values[1:]):
            source = None
        if source is None:
            source = self.task_guard_join_result_cases(values, conditions)
        if len(choices) == 1:
            return _Value(choices[0], spec=spec, guard_index_source=source)
        bounds = None if boolean else (min(choices), max(choices))
        return _Value(spec=spec, scalar_choices=choices, integer_bounds=bounds, guard_index_source=source)

    @staticmethod
    def same_guard_scalar_fact(left, right):
        if left is right:
            return True
        if left is None or left != right:
            return False
        left_values = (left.constant, *left.scalar_choices)
        right_values = (right.constant, *right.scalar_choices)
        for first, second in zip(left_values, right_values, strict=True):
            if type(first) is not type(second) or type(first) is float and first.hex() != second.hex():
                return False
        return True

    def task_guard_read(self, test, flow, required, addresses):
        # Resolve storage only for operands that short-circuit evaluation reaches.
        if isinstance(test, GuardComparison):
            yield from self.task_guard_pair_paths(test, flow, required, addresses)
            return
        if test.source['kind'] == 'call':
            for selected, branch, observed in self.task_uninit_guard_paths(test.source['args'][0], flow, required):
                yield selected, branch, observed, addresses
            return
        for location, fact, branch, observed in self.task_guard_reference_paths(
                test, flow, required, addresses=addresses):
            captured = test.capture_port_address(addresses, location)
            for selected, candidate, inputs in self.task_guard_scalar_test_paths(test, location, fact, branch, observed):
                yield selected, candidate, inputs, captured

    def task_guard_scalar_test_paths(self, test, location, fact, flow, required):
        if test.comparison is not None:
            if fact.spec[0] in INTEGRAL_TYPES:
                yield from self.task_guard_integer_paths(location, fact, test.comparison, test.limit, flow, required)
            elif fact.spec[0] == 'STRING':
                yield from self.task_guard_string_paths(location, fact, test.comparison, test.limit, flow, required)
            elif fact.real_bounds is not None and not scalar_options(fact, real=True):
                yield from self.task_guard_real_paths(location, fact, test.comparison, test.limit, flow, required)
            else:
                comparison = dict(kind='binary', value=test.comparison, line=test.source.get('line'))
                for choice in self.task_guard_finite_choices(fact):
                    result = self.checked_task_operator(comparison, (_Value(choice), _Value(test.limit)))
                    candidate = flow.copy()
                    self.refine_task_branch_value(candidate, location, (choice,))
                    yield result.constant, candidate, required
            return
        for selected in self.task_guard_boolean_choices(fact):
            candidate = flow.copy()
            self.refine_task_branch_value(candidate, location, (selected,))
            yield selected, candidate, required

    def task_guard_reference_paths(self, test, flow, required, *, addresses=None):
        captured = addresses.get(test.port_address_key) if addresses is not None else None
        if captured is not None:
            paths = ((captured, flow, required, {}),)
        elif test.projection is not None:
            projection, calls, projections = test.projection
            paths = self.task_guard_projected_paths(projection, test.source, calls, projections, flow, required)
        else:
            paths = ((self.task_select_location(test.source, flow), flow, required, {}),)
        for location, branch, observed, _ in paths:
            fact, inputs = self.task_guard_scalar_fact(location, test.source, branch, observed)
            yield location, fact, branch, inputs

    def task_guard_scalar_fact(self, loc, source, flow, required):
        if loc is None:
            raise _TaskOrderUnknown()
        observed = required.copy()
        prior = self.required_input_observer
        self.required_input_observer = observed
        try:
            fact = self.read(loc, source, flow, False)
        finally:
            self.required_input_observer = prior
        if loc.kind == 'port':
            fact = self.checked_task_port_value(loc, fact)
        return fact, observed

    @staticmethod
    def task_guard_boolean_choices(fact):
        if not fact.complete or fact.uninitialized or fact.spec != ['BOOLEAN']:
            raise _TaskOrderUnknown()
        choices = scalar_options(fact) or (True, False)
        if any(type(choice) is not bool for choice in choices):
            raise _TaskOrderUnknown()
        return choices

    def task_guard_finite_choices(self, fact):
        if fact.spec == ['BOOLEAN']:
            return self.task_guard_boolean_choices(fact)
        if not fact.complete or fact.uninitialized:
            raise _TaskOrderUnknown()
        choices = scalar_options(fact)
        if fact.spec[0] == 'REAL':
            if fact.constant is not UNKNOWN:
                choices = (fact.constant,)
            if any(type(choice) is not float or not math.isfinite(choice) for choice in choices):
                raise _TaskOrderUnknown()
        elif fact.spec[0] != 'STRING' or any(type(choice) is not str for choice in choices):
            raise _TaskOrderUnknown()
        if not choices:
            raise _TaskOrderUnknown()
        return choices

    @staticmethod
    def task_guard_string_capacity(fact):
        if not fact.complete or fact.uninitialized or not fact.spec or fact.spec[0] != 'STRING':
            raise _TaskOrderUnknown()
        capacity = fact.spec[1]
        return 254 if capacity is None else capacity

    def task_string_constraints(self, location, fact, flow):
        capacity = self.task_guard_string_capacity(fact)
        values = self.task_guard_finite_choices(fact) if scalar_options(fact) else None
        return self.string_constraints_for_cell(location.key, capacity, values, flow)

    def string_constraints_for_cell(self, key, capacity, values, flow):
        excluded, bounds = flow.string_exclusions.get(key, frozenset()), flow.string_ranges.get(key)
        if key in flow.defined and (flow.string_relations or flow.string_orders):
            group = string_equality_proof(flow.string_orders, flow.string_relations, flow.string_order_widths)
            peers, group_capacity = group(key)
            capacity = min(capacity, group_capacity)
            values, excluded, bounds = self.string_group_values(peers, flow, values)
            unequal = unequal_string_neighbors(peers, flow.string_relations)
            while unequal:
                neighbor_group, limit = group(unequal.pop())
                unequal.difference_update(neighbor_group)
                neighbor_values, neighbor_excluded, neighbor_bounds = self.string_group_values(neighbor_group, flow)
                possible, _ = self.restrict_string_facts(neighbor_values, neighbor_excluded, neighbor_bounds, limit)
                # Multiple possible neighbor values do not rule out any one value here.
                if possible is not None and len(possible) == 1:
                    excluded.add(possible[0])
            if any(lower in peers or upper in peers for lower, upper in flow.string_orders):
                bounds = self.task_ordered_string_bounds(key, StringDomain(values, excluded, capacity, bounds),
                                                         flow, group)
                if bounds is None:
                    return StringDomain((), excluded, capacity, None)
        values, bounds = self.restrict_string_facts(values, excluded, bounds, capacity)
        return StringDomain(values, excluded, capacity, bounds)

    def task_ordered_string_bounds(self, key, current, flow, group):
        edges = string_order_component(key, flow.string_orders, flow.string_relations)
        domains = {}
        for peer in edges:
            if peer == key:
                values, excluded, capacity, bounds = current
            else:
                peers, limit = group(peer)
                capacity = min(limit, flow.string_order_widths.get(peer, 254))
                values, excluded, bounds = self.string_group_values(peers, flow)
            values, bounds = self.restrict_string_facts(values, excluded, bounds, capacity)
            if values is not None:
                bounds = (values[0], values[-1]) if values else None
            domains[peer] = StringDomain(values, excluded, capacity, bounds)

        propagated = propagate_string_ranges(domains, edges)
        return propagated[key] if propagated is not None else None

    @staticmethod
    def restrict_string_facts(values, excluded, bounds, capacity):
        restricted = restrict_string_range(bounds, capacity, excluded)
        if restricted is None:
            return (), None
        lower, upper = restricted
        if values is not None:
            values = tuple(sorted(value for value in values
                                  if len(value) <= capacity and lower <= value <= upper and value not in excluded))
        elif bounds is not None or lower == upper:
            values = string_range_choices(restricted, capacity, excluded, MAX_SCALAR_CHOICES)
        return values, restricted

    @staticmethod
    def stored_string_choices(flow, key):
        constant = flow.constants.get(key, UNKNOWN)
        return (constant,) if type(constant) is str else flow.scalar_choices.get(key) or None

    def string_group_values(self, peers, flow, values=None):
        excluded = set()
        bounds = None
        for peer in peers & flow.defined:
            excluded.update(flow.string_exclusions.get(peer, ()))
            bounds = intersect_string_ranges(bounds, flow.string_ranges.get(peer))
            peer_values = self.stored_string_choices(flow, peer)
            if peer_values:
                values = peer_values if values is None else tuple(value for value in values if value in peer_values)
        return values, excluded, bounds

    def task_guard_string_paths(self, location, fact, operator, limit, flow, required):
        choices, excluded, capacity, bounds = self.task_string_constraints(location, fact, flow)
        if not limit.isascii():
            raise _TaskOrderUnknown()
        if choices is not None:
            for value in choices:
                branch = flow.copy()
                self.refine_task_branch_value(branch, location, (value,))
                yield rt.binary(operator, value, limit), branch, required
            return
        if operator not in ('=', '<>'):
            if self.leaf_uninitialized(location, flow):
                raise _TaskOrderUnknown()
            for matched, narrowed in split_string_range(bounds, operator, limit, capacity, excluded):
                branch = flow.copy()
                self.refine_task_string_range(branch, location, bounds, narrowed)
                yield matched, branch, required
            return
        equal = operator == '='
        if len(limit) > capacity or not bounds[0] <= limit <= bounds[1] or limit in excluded:
            yield not equal, flow.copy(), required
            return
        matched = flow.copy()
        self.refine_task_branch_value(matched, location, (limit,))
        yield equal, matched, required
        unmatched = flow.copy()
        self.refine_task_string_exclusions(unmatched, location.key, (limit,))
        yield not equal, unmatched, required

    def refine_task_string_range(self, flow, location, bounds, narrowed):
        if narrowed[0] == narrowed[1]:
            self.refine_task_branch_value(flow, location, (narrowed[0],))
        else:
            key = location.key
            flow.defined.add(key)
            flow.uninitialized.discard(key)
            if narrowed != bounds:
                flow.string_ranges[key] = narrowed
                if len(flow.string_ranges) > MAX_FACTS:
                    raise _Limit('Analysis storage limit reached')

    def task_guard_integer_paths(self, loc, fact, operator, limit, flow, required):
        known = scalar_options(fact)
        bounds = integer_value_bounds(fact)
        if bounds is None:
            raise _TaskOrderUnknown()
        if type(limit) is float and operator in ('=', '<>') and not limit.is_integer():
            yield operator == '<>', flow.copy(), required
            return
        for selected, interval in comparison_paths(bounds, operator, limit):
            lower, upper = interval
            choices = tuple(item for item in known if lower <= item <= upper)
            if known and not choices:
                continue
            branch = flow.copy()
            self.refine_task_branch_value(branch, loc, choices, interval)
            yield selected, branch, required

    def task_guard_real_paths(self, loc, fact, operator, limit, flow, required):
        bounds = real_value_bounds(fact)
        if bounds is None:
            raise _TaskOrderUnknown()
        for selected, interval in comparison_paths(bounds, operator, float(limit), real=True):
            if isinstance(fact.real_bounds, RoundTruncRange):
                interval = intersect_guard_intervals(interval, fact.real_bounds)
                if interval is None:
                    continue
            branch = flow.copy()
            self.refine_task_branch_value(branch, loc, (), interval)
            yield selected, branch, required

    def task_guard_pair_paths(self, test, flow, required, addresses):
        for left, left_fact, branch, observed in self.task_guard_reference_paths(
                test.left, flow, required, addresses=addresses):
            after_left = test.left.capture_port_address(addresses, left)
            for right, right_fact, candidate, inputs in self.task_guard_reference_paths(
                    test.right, branch, observed, addresses=after_left):
                if candidate is not branch:
                    # Right-hand addressing may have narrowed a value already read on the left.
                    left_value, inputs = self.task_guard_scalar_fact(left, test.left.source, candidate, inputs)
                else:
                    left_value = left_fact
                captured = test.right.capture_port_address(after_left, right)
                for selected, result, seen in self.task_guard_compare_locations(
                        test.source, left, left_value, right, right_fact, candidate, inputs):
                    yield selected, result, seen, captured

    def task_guard_compare_locations(self, source, left, left_value, right, right_fact, flow, required):
        operator = source['value']
        left_integral = left_value.spec[0] in INTEGRAL_TYPES
        right_integral = right_fact.spec[0] in INTEGRAL_TYPES
        if left != right and any(
                fact.real_bounds is not None and not scalar_options(fact, real=True)
                for fact in (left_value, right_fact)):
            yield from self.task_guard_ranged_numeric_pair_paths(
                operator, left, left_value, right, right_fact, flow, required,
            )
            return
        if left == right:
            if left_integral:
                if integer_value_bounds(left_value) is None:
                    raise _TaskOrderUnknown()
            elif left_value.spec[0] == 'STRING':
                self.task_guard_string_capacity(left_value)
            elif left_value.spec[0] != 'REAL' or real_value_bounds(left_value) is None:
                self.task_guard_finite_choices(left_value)
            yield operator in ('=', '<=', '>='), flow.copy(), required
        elif left_integral or right_integral:
            yield from self.task_guard_integer_pair_paths(
                operator, left, left_value, right, right_fact, flow, required)
        elif left_value.spec[0] == right_fact.spec[0] == 'STRING':
            if operator in ('=', '<>'):
                yield from self.task_guard_string_pair_paths(
                    operator, left, left_value, right, right_fact, flow, required)
            else:
                yield from self.task_guard_ordered_string_pairs(
                    operator, left, left_value, right, right_fact, flow, required)
        else:
            for first, second in product(self.task_guard_finite_choices(left_value),
                                         self.task_guard_finite_choices(right_fact)):
                result = self.checked_task_operator(source, (_Value(first), _Value(second)))
                case = flow.copy()
                self.refine_task_branch_value(case, left, (first,))
                self.refine_task_branch_value(case, right, (second,))
                yield result.constant, case, required

    def task_guard_ranged_numeric_pair_paths(self, operator, left, first, right, second, flow, required):
        first_bounds, second_bounds = real_value_bounds(first), real_value_bounds(second)
        if first_bounds is None or second_bounds is None:
            raise _TaskOrderUnknown()
        known = bounded_operator_result(operator, (first, second))
        if known is not None and type(known.constant) is bool:
            yield known.constant, flow.copy(), required
            return
        first_integral, second_integral = first.spec[0] in INTEGRAL_TYPES, second.spec[0] in INTEGRAL_TYPES
        first_choices = self.task_guard_integer_choices(first) if first_integral else scalar_options(first, real=True)
        second_choices = self.task_guard_integer_choices(second) if second_integral else scalar_options(second, real=True)
        if first_choices:
            left, right, first = right, left, second
            operator, second_choices = REVERSED_COMPARISONS[operator], first_choices
        if second_choices:
            # At least one operand is an editable REAL range without exact choices.
            for limit in second_choices:
                branch = flow.copy()
                self.refine_task_branch_value(branch, right, (limit,))
                yield from self.task_guard_real_paths(left, first, operator, limit, branch, required)
            return

        for selected, first_range, second_range in real_pair_comparison_paths(first_bounds, operator, second_bounds):
            if first_integral:
                first_range = (math.ceil(first_range[0]), math.floor(first_range[1]))
            if second_integral:
                second_range = (math.ceil(second_range[0]), math.floor(second_range[1]))
            if first_range[0] > first_range[1] or second_range[0] > second_range[1]:
                continue
            branch = flow.copy()
            self.refine_task_branch_value(branch, left, (), first_range)
            self.refine_task_branch_value(branch, right, (), second_range)
            yield selected, branch, required

    def task_guard_ordered_string_pairs(self, operator, left, left_fact, right, right_fact, flow, required):
        if self.leaf_uninitialized(left, flow) or self.leaf_uninitialized(right, flow):
            raise _TaskOrderUnknown()
        first = self.task_string_constraints(left, left_fact, flow)
        second = self.task_string_constraints(right, right_fact, flow)
        if first.choices == () or second.choices == ():
            return

        if first.choices is not None and (second.choices is None or len(first.choices) < len(second.choices)):
            left, right = right, left
            left_fact, right_fact = right_fact, left_fact
            first, second = second, first
            operator = REVERSED_COMPARISONS[operator]
        possible = possible_string_orders(left.key, right.key, flow.string_orders, flow.string_relations)
        capacity = min(first.capacity, second.capacity)
        for matched, comparison in ((True, operator), (False, OPPOSITE_STRING_ORDER[operator])):
            allowed = possible & STRING_ORDER_SIGNS[comparison]
            if not allowed:
                continue
            if allowed == {0}:
                for equal, branch, observed in self.task_guard_string_pair_paths(
                        '=', left, left_fact, right, right_fact, flow, required):
                    if equal:
                        yield matched, branch, observed
                continue

            strict = 0 not in allowed
            comparison = comparison[0] if strict else comparison
            if second.choices is not None:
                for candidate, observed in self.task_ordered_string_value_paths(
                        comparison, left, left_fact, right, second.choices, flow, required):
                    self.refine_task_string_order(candidate, left, right, comparison, capacity)
                    yield matched, candidate, observed
                continue

            if comparison in ('<', '<='):
                left_part, right_part = project_lesser_string_ranges(first, second, strict=strict)
            else:
                right_part, left_part = project_lesser_string_ranges(second, first, strict=strict)
            if left_part is None or right_part is None:
                continue
            branch = flow.copy()
            self.refine_task_string_range(branch, left, first.bounds, left_part)
            self.refine_task_string_range(branch, right, second.bounds, right_part)
            self.refine_task_string_order(branch, left, right, comparison, capacity)
            yield matched, branch, required

    def task_ordered_string_value_paths(self, comparison, left, left_fact, right, choices, flow, required):
        for limit in choices:
            branch = flow.copy()
            self.refine_task_branch_value(branch, right, (limit,))
            for holds, candidate, observed in self.task_guard_string_paths(
                    left, left_fact, comparison, limit, branch, required):
                if holds:
                    yield candidate, observed

    def refine_task_string_order(self, flow, left, right, comparison, capacity):
        lower, upper = (left.key, right.key) if comparison[0] == '<' else (right.key, left.key)
        strict = len(comparison) == 1
        pair = (lower, upper)
        flow.defined.update(pair)
        flow.uninitialized.difference_update(pair)
        if pair in flow.string_orders or len(flow.string_orders) < MAX_SERVICE_CASES:
            flow.string_orders[pair] = strict or flow.string_orders.get(pair, False)
            for location in (left, right):
                width = self.task_guard_string_capacity(_Value(spec=location.spec))
                key = location.key
                flow.string_order_widths[key] = max(width, flow.string_order_widths.get(key, 0))
        if strict:
            self.refine_task_string_relation(flow, frozenset(pair), StringRelation(False, capacity))

    @staticmethod
    def prune_string_order_widths(flow):
        keys = set().union(*flow.string_orders)
        flow.string_order_widths = {key: width for key, width in flow.string_order_widths.items() if key in keys}

    def task_guard_string_pair_paths(self, operator, left, left_fact, right, right_fact, flow, required):
        if self.leaf_uninitialized(left, flow) or self.leaf_uninitialized(right, flow):
            raise _TaskOrderUnknown()
        pair = frozenset((left.key, right.key))
        possible = possible_string_orders(left.key, right.key, flow.string_orders, flow.string_relations)
        if not possible:
            return
        known = True if possible == {0} else False if 0 not in possible else None
        capacity = min(self.task_guard_string_capacity(left_fact), self.task_guard_string_capacity(right_fact))
        right_choices = scalar_options(right_fact)
        if not right_choices:
            left, right = right, left
            left_fact, right_fact = right_fact, left_fact
            right_choices = scalar_options(right_fact)
        if not right_choices:
            for equal in (True, False) if known is None else (known,):
                branch = flow.copy()
                self.refine_task_string_relation(branch, pair, StringRelation(equal, capacity))
                yield equal == (operator == '='), branch, required
            return
        for limit in self.task_guard_finite_choices(right_fact):
            branch = flow.copy()
            self.refine_task_branch_value(branch, right, (limit,))
            for selected, candidate, inputs in self.task_guard_string_paths(
                    left, left_fact, operator, limit, branch, required):
                equal = selected == (operator == '=')
                if known is None or known == equal:
                    self.refine_task_string_relation(candidate, pair, StringRelation(equal, capacity))
                    yield selected, candidate, inputs

    @staticmethod
    def refine_task_string_relation(flow, pair, relation):
        flow.defined.update(pair)
        flow.uninitialized.difference_update(pair)
        previous = flow.string_relations.get(pair)
        if previous is None and len(flow.string_relations) >= MAX_SERVICE_CASES:
            return
        if previous is not None and previous.equal and relation.equal:
            relation = StringRelation(True, min(previous.capacity, relation.capacity))
        flow.string_relations[pair] = relation

    @staticmethod
    def task_guard_integer_choices(fact):
        bounds = integer_value_bounds(fact)
        if bounds is None:
            raise _TaskOrderUnknown()
        known = scalar_options(fact)
        if known:
            return known
        return range(bounds[0], bounds[1] + 1) if bounds[1] - bounds[0] < MAX_SERVICE_CASES else ()

    def task_guard_integer_pair_paths(self, operator, left, left_fact, right, right_fact, flow, required):
        left_integral = left_fact.spec[0] in INTEGRAL_TYPES
        right_integral = right_fact.spec[0] in INTEGRAL_TYPES
        if (not left_integral and left_fact.spec[0] != 'REAL'
                or not right_integral and right_fact.spec[0] != 'REAL'):
            raise _TaskOrderUnknown()
        left_choices = (self.task_guard_integer_choices(left_fact) if left_integral
                        else self.task_guard_finite_choices(left_fact))
        limits = (self.task_guard_integer_choices(right_fact) if right_integral
                  else self.task_guard_finite_choices(right_fact))
        if right_integral and left_choices and (not left_integral or not limits or len(left_choices) < len(limits)):
            left, right = right, left
            left_fact = right_fact
            limits = left_choices
            operator = REVERSED_COMPARISONS[operator]
        if not limits:
            raise _TaskOrderUnknown()
        for limit in limits:
            branch = flow.copy()
            self.refine_task_branch_value(branch, right, (limit,))
            yield from self.task_guard_integer_paths(left, left_fact, operator, limit, branch, required)

    def task_guard_assignment_target(self, target, scope):
        if scope.reference_schema(target, staged=True) != ['BOOLEAN']:
            return None
        selectors = []
        dynamic = False
        while target['kind'] in ('group', 'field', 'index'):
            parent, *indices = target['args']
            kind = target['kind']
            if kind != 'group':
                parent_spec = scope.reference_schema(parent, staged=True)
                if not parent_spec or parent_spec[0] != ('STRUCTURE' if kind == 'field' else 'ARRAY'):
                    return None
                for index in indices:
                    if type(self.task_fixed_select_label(index, scope)) is int:
                        continue
                    if self.task_guard_indices((index,)) is None:
                        return None
                    dynamic = True
                selectors.append(target)
            target = parent
        if target['kind'] != 'name' or target['value'] not in scope.types:
            return None
        # Use ordinary location lookup when every index is constant.
        return (target, tuple(reversed(selectors))) if dynamic else ()

    def task_guard_assignment(self, blocks, scope, node):
        target, source = node['args']
        selection = self.task_guard_assignment_target(target, scope)
        if selection is None:
            return None
        guard = self.task_guard(source, scope)
        port = guard_reads_port(guard)
        if not port and not guard_reads_call(guard, 'UNINIT'):
            return None
        call = self.task_predicate_call(blocks, file_only=True) if port else None
        window = self.task_file_outcome_window(blocks) if call is None else None
        return (guard, selection, call, window) if call is not None or window is not None else None

    def task_guard_assignment_locations(self, target, selection, flow, required):
        if not selection:
            return ((self.locate(target, flow, False), flow, required),)
        root, selectors = selection
        location = self.task_select_location(root, flow)
        if location is None or location.named_data:
            raise _TaskOrderUnknown()
        paths = [(location, flow, required)]
        for selector in selectors:
            next_paths = []
            for parent, candidate, observed in paths:
                self.tick()
                if selector['kind'] == 'field':
                    member = self.field_child(parent, selector['value'], selector, candidate)
                    if member is None:
                        raise _TaskOrderUnknown()
                    next_paths.append((member, candidate, observed))
                else:
                    next_paths.extend(self.task_guard_array_paths(parent, selector, candidate, observed))
                if len(next_paths) > MAX_SERVICE_CASES:
                    raise _TaskOrderUnknown()
            paths = next_paths
        return paths

    def run_task_guard_assignment(self, blocks, flow, rules, node, guard, selection, call, window):
        target = node['args'][0]

        def cases():
            for selected, branch, required in guard_paths(guard, flow, set(), self.task_guard_read, self.tick):
                # Evaluate the right-hand side before resolving its destination.
                for location, candidate, observed in self.task_guard_assignment_locations(
                        target, selection, branch.copy(), required):
                    if (location is None or location.spec != ['BOOLEAN'] or location.kind not in ('local', 'variable')
                            or location.path_slot is not None or location.retains_path_record):
                        raise _TaskOrderUnknown()
                    self.write(location, _Value(selected, spec=['BOOLEAN']), candidate, node)
                    yield (), candidate, observed

        if call is not None:
            return self.run_task_predicate_returns(blocks, flow, rules, cases(), *call)
        return self.run_task_outcomes(blocks, flow, rules, window, cases())

    @staticmethod
    def refine_task_string_exclusions(flow, key, values):
        flow.defined.add(key)
        flow.uninitialized.discard(key)
        excluded = flow.string_exclusions.get(key, frozenset())
        available = MAX_SERVICE_CASES - len(excluded)
        if available > 0:
            additional = sorted(set(values) - excluded)[:available]
            flow.string_exclusions[key] = excluded.union(additional)

    def refine_task_branch_value(self, flow, location, choices, interval=None):
        key = location.key
        flow.defined.add(key)
        flow.uninitialized.discard(key)
        flow.constants.pop(key, None)
        flow.scalar_choices.pop(key, None)
        flow.integer_bounds.pop(key, None)
        previous = flow.real_bounds.pop(key, None)
        flow.string_exclusions.pop(key, None)
        if len(choices) == 1:
            flow.constants[key] = choices[0]
        elif choices:
            flow.scalar_choices[key] = choices
        elif location.spec == ['REAL']:
            # A zero-width range can contain either sign of zero.
            if isinstance(previous, RoundTruncRange) and interval is not None:
                interval = intersect_guard_intervals(previous, interval) or interval
            flow.real_bounds[key] = interval
        elif interval[0] == interval[1]:
            flow.constants[key] = interval[0]
        else:
            flow.integer_bounds[key] = interval

    def require_task_branch_inputs(self, required):
        observer = self.required_input_observer
        if observer is None:
            for key in required:
                self.inputs[key]['certainty'] = 'required'
        else:
            observer.update(required)

    def run_task_guard(self, blocks, flow, rules, node, guard):
        paths = guard_paths(guard, flow, set(), self.task_guard_read, self.tick)

        def arms():
            for selected, branch, required in paths:
                body = node['body'] if selected else node['alternate']
                yield ((body, 0),), branch, required

        call = self.task_predicate_call(blocks, file_only=True)
        if call is None and self.frames and self.task_if_has_return(node):
            call = self.task_predicate_call(blocks)
        if call is not None:
            if (self.checked_child_segment and self.resumable_task_path(blocks)
                    and any(source_task_pause(body, 0, self.tick) for body in (node['body'], node['alternate']))):
                # Return collection runs each arm to completion. A pausing
                # arm must carry its operands and branch facts to the handoff.
                return self.run_task_outcomes(blocks, flow, rules, None, arms())
            return self.run_task_predicate_returns(blocks, flow, rules, arms(), *call)
        if guard_reads_call(guard, 'UNINIT') or self.checked_child_segment and guard_reads_port(guard):
            window = self.task_file_outcome_window(blocks)
            return self.run_task_outcomes(blocks, flow, rules, window, arms())
        if self.checked_child_segment and self.resumable_task_path(blocks):
            return self.run_task_outcomes(blocks, flow, rules, None, arms())
        self.run_task_branches(blocks, flow, rules, arms())
        return None

    def task_predicate_call(self, blocks, *, file_only=False):
        if not self.frames or not file_only and self.frames[-1]['result'] is None:
            return None
        if file_only:
            receiver = next((index for index, frame in enumerate(blocks)
                             if isinstance(frame, _TaskSelection) and frame.checked_file_receiver), None)
            if receiver is None:
                return None
            for index in range(len(blocks) - 2, 0, -1):
                selection = blocks[index]
                if isinstance(selection, _TaskSelect) and selection.captured_labels is not None:
                    # A label result must stay with its branch through the rest
                    # of SELECT and the enclosing FILE index routine's return.
                    call = self.task_predicate_call(blocks[:index], file_only=True)
                    if call is not None:
                        return call
                    break
        integral = integer_in_text = False
        for depth in range(len(blocks) - 2, 0, -1):
            invocation = blocks[depth]
            if not isinstance(invocation, _TaskRoutine):
                continue
            result = invocation.frame['result']
            if file_only and result is None and invocation.consumer is None:
                # A procedure can write the value used later by its enclosing selector.
                continue
            named_kind = (result[0] if result and (result[0] == 'STRING' or result[0] in INTEGRAL_TYPES)
                          and self.staged_named_variable_transfers() else None)
            if result is None or not (
                    result[0] in INTEGRAL_TYPES or result == ['BOOLEAN'] or named_kind == 'STRING'
                    or file_only and file_selector_result(result)):
                return None
            integral = integral or result[0] in INTEGRAL_TYPES
            destination = self.task_predicate_destination(blocks, depth, invocation.consumer, file_only=file_only,
                                                          named_kind=named_kind)
            if destination is None:
                return None
            base, consumer = destination
            integer_in_text = integer_in_text or named_kind is not None and any(
                isinstance(frame, _TaskExpression) and frame.node['kind'] == 'call'
                and frame.node['value'] in BOUNDED_TEXT_BUILTINS for frame in blocks[base:depth])
            if isinstance(consumer, dict) and consumer['kind'] == 'return':
                # A forwarding RETURN can unwind to a caller beyond this routine.
                continue
            if file_only and not base <= receiver < depth:
                # An inner FILE query or service can change facts used by the outer selector.
                continue
            if integral and not any(isinstance(frame, _TaskFile) for frame in blocks[base:depth]):
                text_destination = (isinstance(consumer, _TaskServiceCall)
                                    and consumer.call['value'] in NAMED_VARIABLE_CALLS
                                    or isinstance(consumer, _TaskAssignment) and consumer.spec[0] == 'STRING')
                if not (integer_in_text and text_destination):
                    return None
            return depth, base, consumer
        return None

    def task_predicate_destination(self, blocks, depth, consumer, *, file_only=False, named_kind=None):
        call_argument = file_receiver = index_arithmetic = checked_storage = False
        argument_mode = 'value'
        while isinstance(consumer, (_TaskExpression, _TaskArguments, _TaskSelection, _TaskFile,
                                    _TaskResultSelection, _TaskArrayLength)):
            depth -= 1
            if depth < 1:
                return None
            pending = blocks[depth]
            if isinstance(consumer, _TaskArguments):
                index = len(consumer.actuals)
                if (not isinstance(pending, _TaskArguments) or pending.call is not consumer.call
                        or index >= len(consumer.call['passing'])
                        or consumer.call['passing'][index] != argument_mode):
                    return None
                call_argument = True
                argument_mode = 'value'
            elif isinstance(consumer, _TaskSelection):
                if not isinstance(pending, _TaskSelection) or pending.node is not consumer.node:
                    return None
                selection_target = consumer.consumer
                if isinstance(selection_target, _TaskFile) and selection_target.key is None:
                    file_receiver = True
                else:
                    location = pending.location
                    queue_selection = queue_task_storage(location.root_spec) and isinstance(
                        selection_target, (_TaskQueueUninit, _TaskServiceCall, _TaskQueueAssignment,
                                           _TaskArguments, _TaskArrayLength, _TaskCollectionValue))
                    path_selection = path_task_storage(location.spec) and (
                        pending.reading or isinstance(
                            selection_target, (_TaskPathQuery, _TaskArguments, _TaskArrayLength,
                                               _TaskPathService, _TaskPathAssignment, _TaskCollectionValue,
                                               _TaskPathRead, _TaskRead, _TaskCollectionWrite, _TaskAssignment,
                                               TaskUsingFrame)))
                    file_selection = file_task_storage(location.spec) and isinstance(
                        selection_target, (_TaskArguments, _TaskArrayLength, _TaskServiceCall))
                    if (not file_only or location.path_slot is not None or location.retains_path_record
                            or not (task_data_storage(location.root_spec) or queue_selection
                                    or path_selection or file_selection)):
                        return None
                    checked_storage = True
                    if isinstance(selection_target, _TaskArguments) and not pending.reading:
                        # The subscript supplies an address to the next argument frame.
                        argument_mode = 'reference'
                    if isinstance(selection_target, (_TaskDataUninit, _TaskQueueUninit, _TaskPathQuery,
                                                     _TaskCollectionValue)):
                        # These captures finish with the storage selection and have no separate frame.
                        consumer = selection_target.consumer
                        continue
            elif isinstance(consumer, _TaskFile):
                if not isinstance(pending, _TaskFile) or pending.node is not consumer.node:
                    return None
                if file_only and consumer.consumer is None and consumer.node['kind'] == 'call':
                    # Complete a cursor service separately for each checked operand outcome.
                    file_receiver = True
            elif isinstance(consumer, (_TaskResultSelection, _TaskArrayLength)):
                if not file_only or type(pending) is not type(consumer) or pending.node is not consumer.node:
                    return None
            else:
                node = consumer.node
                if not isinstance(pending, _TaskExpression) or pending.node is not node:
                    return None
                kind, operator = node['kind'], node['value']
                negate = kind == 'unary' and operator == 'NOT'
                evaluation = node.get('evaluation')
                logical = (kind == 'binary' and operator in ('AND', 'OR')
                           and (evaluation == 'short-circuit' or file_only and evaluation == 'eager'))
                arithmetic = (kind == 'binary' and (operator in ('+', '-', '*', 'DIV', 'MOD')
                                                    or file_only and operator == '/')
                              or kind == 'unary' and operator in ('+', '-'))
                comparison = ((file_only or file_receiver) and kind == 'binary'
                              and operator in REVERSED_COMPARISONS)
                scalar_builtin = (kind == 'call' and operator not in self.plan['routines']
                                  and (file_only or named_kind is not None and
                                       (operator in BOUNDED_TEXT_BUILTINS or operator == 'ABS'))
                                  and SCALAR_PURE.get(operator) == len(node['args']))
                if not (kind == 'group' or negate or logical or arithmetic or comparison or scalar_builtin):
                    return None
                index_arithmetic = index_arithmetic or arithmetic
            consumer = consumer.consumer
        branch = isinstance(consumer, dict) and consumer['kind'] in ('if', 'select', 'return')
        selector_step = file_only and (
            branch or isinstance(consumer, dict) and consumer['kind'] == 'for'
            or isinstance(consumer, (TaskUsingFrame, TaskLoopFrame, _TaskForHeader, _TaskFixedSelect,
                                     _TaskAssignment, _TaskRepeatCapture, _TaskPathService,
                                     _TaskPathAssignment, _TaskPathQuery, _TaskServiceCall, _TaskQueueAssignment,
                                     _TaskPathRead, _TaskCollectionWrite, _TaskPortAccess))
            or isinstance(consumer, (_TaskRead, _TaskWrite)) and consumer.file_key is not None)
        named_string = (named_kind is not None and isinstance(consumer, _TaskServiceCall)
                        and consumer.call['value'] in NAMED_VARIABLE_CALLS
                        and len(consumer.actuals) in (1, 2))
        string_assignment = (named_kind is not None and isinstance(consumer, _TaskAssignment)
                             and consumer.spec[0] == 'STRING')
        forwarding_string = named_kind is not None and branch and consumer['kind'] == 'return'
        string_destination = named_string or string_assignment or forwarding_string
        if named_kind == 'STRING' and not (file_only or string_destination):
            return None
        if index_arithmetic and not (file_receiver or checked_storage or selector_step or string_destination):
            return None
        if consumer is None and (call_argument or file_receiver):
            return depth, None
        if named_string or selector_step or branch or isinstance(consumer, (_TaskAssignment, _TaskFixedSelect)):
            return depth, consumer
        return None

    def task_if_has_return(self, node):
        pending = [*node['body'], *node['alternate']]
        while pending:
            self.tick()
            statement = pending.pop()
            if statement['kind'] == 'return':
                return True
            if statement['kind'] == 'if':
                pending.extend(statement['body'])
                pending.extend(statement['alternate'])
        return False

    def run_task_predicate_returns(self, blocks, flow, rules, arms, depth, base, consumer):
        # Gather the return paths before entering the caller. Nested guards
        # contribute to the same set so their results stay distinct at a pause.
        invocation = blocks[depth]
        cases = invocation.return_cases
        prefix = None
        if cases is None:
            cases = []
            prefix = blocks.copy()
            prefix[depth] = replace(invocation, return_cases=cases)
        outcomes = self.run_task_branches(blocks, flow, rules, arms, stop_depth=depth, prefix=prefix)
        if len(outcomes) == 1:
            return None
        finished = sum(isinstance(block, _TaskRoutine) for block in blocks[depth:])
        del blocks[depth:]
        del self.frames[-finished:]
        self.plan = self.task_frame_plan()
        if prefix is None:
            return None
        if base < depth:
            return self.run_task_predicate_continuation(blocks, flow, rules, base, consumer, cases)
        return self.run_task_predicate_values(blocks, flow, rules, consumer, cases)

    def run_task_predicate_continuation(self, blocks, flow, rules, base, consumer, cases):
        # Complete the expression or call separately for each operand outcome.
        # Subsequent operands can contribute to the same collection.
        if len(cases) == 1:
            self.run_task_branches(blocks, flow, rules, cases)
            return None
        caller, *pending = blocks[base:]
        results = caller.result_cases
        if results is None:
            results = []
        frames = (replace(caller, result_cases=results), *pending)
        del blocks[base:]
        self.run_task_branches(blocks, flow, rules,
                               ((frames + steps, branch, required) for steps, branch, required in cases))
        if caller.result_cases is not None:
            return None
        return self.run_task_predicate_values(blocks, flow, rules, consumer, results)

    def run_task_predicate_values(self, blocks, flow, rules, consumer, cases):
        window = None
        if isinstance(consumer, _TaskServiceCall) and consumer.call['value'] in NAMED_VARIABLE_CALLS:
            # Finish the checked transfer within each returned operand's branch.
            service = blocks.pop()
            if not isinstance(service, _TaskServiceCall) or service.call is not consumer.call:
                raise _TaskOrderUnknown()
            cases = (((service, *frames), branch, required) for frames, branch, required in cases)
        elif consumer is None or isinstance(consumer, _TaskAssignment):
            window = self.task_file_outcome_window(blocks)
        return self.run_task_outcomes(blocks, flow, rules, window, cases)

    def run_task_branches(self, blocks, flow, rules, candidates, *, stop_depth=None, prefix=None, suspensions=None):
        arms = []
        for candidate in candidates:
            arms.append(candidate)
            if len(arms) > MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
        if len(arms) == 1 and suspensions is None:
            frames, branch, required = arms[0]
            self.require_task_branch_inputs(required)
            flow.take(branch)
            blocks.extend(frames)
            return (branch,)
        if not arms or self.task_branch_depth >= MAX_CALL_DEPTH:
            raise _TaskOrderUnknown()

        prefix = blocks if prefix is None else prefix
        base = prefix[:stop_depth] if suspensions is None else []
        caller_plan, caller_frames, caller_blocks = self.plan, self.frames, self.task_blocks
        caller_observer = self.required_input_observer
        outcomes, required = [], []
        self.task_branch_depth += 1
        try:
            for frames, branch, inputs in arms:
                fork = [*prefix, *frames]
                if suspensions is None:
                    self.plan = caller_plan
                    self.frames = caller_frames.copy()
                else:
                    self.frames = [frame.frame for frame in fork if isinstance(frame, _TaskRoutine)]
                    self.plan = self.task_frame_plan()
                self.task_blocks = fork
                self.required_input_observer = inputs.copy()
                result = self.scheduled_segment(fork, branch, rules, stop_depth=len(base))
                if branch.stopped or branch.opaque or branch.task_order_unknown:
                    raise _TaskOrderUnknown()
                if suspensions is None:
                    if result is not None or fork != base:
                        raise _TaskOrderUnknown()
                else:
                    if result is None and fork:
                        raise _TaskOrderUnknown()
                    suspensions.append(result)
                outcomes.append(branch)
                required.append(self.required_input_observer)
        finally:
            self.task_branch_depth -= 1
            self.plan, self.frames, self.task_blocks = caller_plan, caller_frames, caller_blocks
            self.required_input_observer = caller_observer

        statement_boundary = suspensions is not None and all(
            cursor is None or (
                not cursor.path_outcomes and len(cursor.blocks) == 1 and isinstance(cursor.blocks[0], tuple)
            )
            for cursor in suspensions
        )
        joined = self.merge_task_path_outcomes(outcomes) if statement_boundary else _merge(outcomes)
        self.merge_task_branch_queues(outcomes, joined, summarize_shared=statement_boundary)
        if joined.task_file_outputs is None:
            joined.task_file_outputs = self.join_task_file_outputs(outcomes)
        self.require_task_branch_inputs(set.intersection(*required))
        flow.take(joined)
        return tuple(outcomes)

    def join_task_file_outputs(self, outcomes):
        backend = getattr(self.saved_bindings, 'memory_files', None)
        outputs = outcomes[0].task_file_outputs
        for outcome in outcomes[1:]:
            if outputs is None or outcome.task_file_outputs is None:
                return None
            outputs = outputs.join(outcome.task_file_outputs, backend, tick=self.tick)
        return outputs

    def merge_task_path_outcomes(self, outcomes):
        """Join whole-PATH replacements at a synchronized statement boundary."""
        if any(flow.paused_tasks or flow.retired_paths or flow.path_shape_unknown for flow in outcomes):
            return _merge(outcomes)
        shared = self.shared_named_storage()
        replacements = {}
        summaries = {}
        node_maps = [{} for _ in outcomes]
        for key in sorted(shared.whole_paths, key=repr):
            self.tick(len(outcomes))
            orders = [flow.path_orders.get(key) for flow in outcomes]
            first = orders[0]
            if first is None or any(order is None for order in orders) or all(order == first for order in orders):
                continue
            if first.detached or first.retired_slots or first.previous_max_size or first.inserted:
                continue
            self.tick(sum(len(order.nodes) for order in orders))
            layout = replace(first, nodes=(), generation=0)
            if any(any(origin >= 0 for origin in order.nodes)
                   or replace(order, nodes=(), generation=0) != layout for order in orders):
                continue
            if (any(path == key for path, _ in self.pending_path_values)
                    or any(True for _ in self.active_path_borrows(_Location(*key)))):
                continue
            lengths = tuple(sorted({len(order.nodes) for order in orders}))
            if len(lengths) > 1:
                # Keep PATH_LEN usable while exact record lookup stays blocked.
                summaries[key] = _JoinedPath(lengths)
                continue
            generation = self.serial + len(first.nodes) + 1
            nodes = tuple(-serial for serial in range(self.serial + 1, generation))
            self.serial = generation
            replacements[key] = replace(first, nodes=nodes, generation=self.serial)
            summaries[key] = _JoinedPath()
            for mapping, order in zip(node_maps, orders, strict=True):
                for old, new in zip(order.nodes, nodes, strict=True):
                    mapping[(*key[:3], (*key[3], ('created-node', -old)))] = ('created-node', -new)
        # Only the joined state gets new identities. Suspended branches retain
        # their own facts until the next synchronized handoff.
        merge_inputs = outcomes
        if replacements:
            merge_inputs = [self.rebase_task_path_facts(flow, shared.whole_depths, mapping, replacements)
                            for flow, mapping in zip(outcomes, node_maps, strict=True)]
        joined = _merge(merge_inputs)
        joined.joined_paths.update(summaries)
        return joined

    def rebase_task_path_facts(self, flow, depths, mapping, orders):
        def remap(key):
            depth = depths.get(key[:3])
            if depth is not None and len(key[3]) > depth:
                parts = key[3]
                node = mapping.get((*key[:3], parts[:depth + 1]))
                if node is not None:
                    return (*key[:3], (*parts[:depth], node, *parts[depth + 1:]))
            return key

        result = flow.copy()
        result.path_orders.update(orders)
        comparisons = chain.from_iterable(chain(flow.string_relations, flow.string_orders))
        captured = (loc.key for loc in flow.select_sources.values() if isinstance(loc, _Location))
        self.retire_scalar_facts(result, {key for key in chain(comparisons, captured) if remap(key) != key})
        for field in ('defined', 'assigned', 'maybe', 'uninitialized', 'changed_path_aggregates'):
            keys = getattr(result, field)
            self.tick(len(keys))
            setattr(result, field, {remap(key) for key in keys})
        for field in ('constants', 'scalar_choices', 'integer_bounds', 'real_bounds', 'string_exclusions',
                      'string_ranges', 'record_storage', 'position_bases'):
            facts = getattr(result, field)
            self.tick(len(facts))
            setattr(result, field, {remap(key): fact for key, fact in facts.items()})
        return result

    def merge_task_branch_queues(self, outcomes, joined, *, summarize_shared=False):
        queues = [flow.task_queues for flow in outcomes]
        shared = self.shared_named_storage().queues if summarize_shared else ()
        for key in set().union(*queues) - joined.task_queues.keys():
            self.tick(len(queues))
            initial = self.entry_initial_queues.get(key, UNKNOWN)
            current = queues[0].get(key, initial)
            replaced = False
            for facts in queues[1:]:
                other = facts.get(key, initial)
                detached = (_detached_task_queue(current) and _detached_task_queue(other)
                            and current.generation != other.generation)
                current = self.join_task_branch_queue(current, other, detached=detached)
                if current is UNKNOWN:
                    break
                replaced |= detached
            if current is UNKNOWN and key in shared:
                states = [facts.get(key, initial) for facts in queues]
                if all(state is None or isinstance(state, _JoinedQueue) or _detached_task_queue(state)
                       for state in states):
                    may_be_uninitialized = any(
                        state is None or isinstance(state, _JoinedQueue) and state.may_be_uninitialized
                        for state in states
                    )
                    self.serial += 1
                    current = _JoinedQueue(max(_task_queue_entry_bound(state) for state in states),
                                           _QueueBranchOrigin(key), self.serial, may_be_uninitialized)
            elif replaced and isinstance(current, _TaskQueue):
                # Matching detached contents can survive a join. A live READ
                # captured before the replacements must see a different identity.
                self.serial += 1
                current = replace(current, generation=self.serial)
            # An uncertain state cannot be reloaded from the saved context.
            joined.task_queues[key] = current

    def join_task_branch_queue(self, first, last, *, detached=False):
        if first is last:
            return first
        if isinstance(first, _JoinedQueue) and isinstance(last, _JoinedQueue) and first.origin is last.origin:
            # Separate copies of the same paused snapshot agree on content, but
            # the joined copy must have its own identity.
            self.serial += 1
            return replace(first, generation=self.serial)
        if not isinstance(first, _TaskQueue) or not isinstance(last, _TaskQueue):
            return UNKNOWN
        if ((not detached and first.generation != last.generation) or first.sequence != last.sequence
                or first.buffer is not None and last.buffer not in (None, first.buffer)
                or len(first.entries) != len(last.entries)):
            return UNKNOWN
        self.tick(len(first.entries))
        entries = []
        for (entry, old), (other, new) in zip(first.entries, last.entries):
            if entry != other:
                return UNKNOWN
            entries.append((entry, old if old == new else UNKNOWN))
        return replace(first, entries=tuple(entries), buffer=first.buffer or last.buffer)

    def start_task_pause_capture(self, blocks, node, flow):
        target = task_pause_wait_target(node)
        if target is not None and self.checked_entry_segment and len(self.task_roots) == 1:
            terms, selector = split_condition_captures(target, self.tick, capture_kind='wait_eval')
            if terms:
                blocks.append(TaskPauseCapture(node, terms, selector))
                return True
        return self.observe_current_task_wait(node, flow)

    def next_task_pause_capture(self, blocks, flow, scope, capture):
        self.tick()
        index = len(capture.samples)
        aggregate_capture = not index and any(
            term.get('capture_type') in TASK_DATA_AGGREGATES or term.get('capture_type') in ('PATH', 'QUEUE_TYPE', 'FILE')
            for term in capture.terms)
        if index < len(capture.terms) and not aggregate_capture:
            operand, = capture.terms[index]['args']
            operand = bind_condition_samples(operand, capture.samples, self.tick)
            value = self.task_operand(operand, flow, scope, blocks, capture)
            if value is not None:
                self.consume_task_value(blocks, flow, capture, value)
            return
        if not self.track_tasks or flow.handlers or not self.teach_stable(flow):
            raise _TaskOrderUnknown()
        if aggregate_capture:
            numbers = self.task_handoff_sampled_pause_numbers(
                capture.selector, capture.terms, [(flow, set())], private_reads=True)
        else:
            selector = bind_condition_samples(capture.selector, capture.samples, self.tick)
            numbers = self.computed_task_numbers(selector, [(flow, set())], allow_samples=True)
        if not all(self.task_has_current_pause(number, flow) for number in numbers):
            raise _TaskOrderUnknown()
        self.unresolved_at('task-wait', 'The child pause depends on scheduler admission', capture.node)
        blocks.pop()

    def start_task_statement(self, blocks, flow, scope, node, *, stage_select=False):
        self.tick()
        kind, args = node['kind'], node['args']
        if kind == 'wait' and self.start_task_pause_capture(blocks, node, flow):
            return
        if kind == 'call':
            builtin = args[0]
            if self.private_record_owners is not None and selector_unpos(scope, builtin):
                self.unpos_call(builtin, flow, True)
                if flow.opaque or flow.stopped:
                    raise _TaskOrderUnknown()
                return
            if (self.checked_entry_segment and builtin['kind'] == 'call' and builtin['value'] == 'RUN_TASK'
                    and 'RUN_TASK' not in self.plan['routines']):
                self.statement(node, flow, False)
                return
            if self.staged_named_variable_transfers():
                signature = variable_task_signature(self.plan, builtin)
                if signature is not None:
                    blocks.append(_TaskServiceCall(builtin, signature))
                    return
            path_signature = path_task_signature(self.plan, builtin)
            if path_signature is not None and (builtin['value'] == 'COPY_PATH' or selector_path_edit(scope, builtin)):
                blocks.append(_TaskPathService(builtin, path_signature))
                return
            if builtin['kind'] == 'call' and scope.path_edit_call(builtin):
                with self.capture_task_path_operands(blocks):
                    self.path_edit(builtin, flow, True, task_segment=True)
                if flow.opaque or flow.stopped:
                    raise _TaskOrderUnknown()
                return
            queue_signature = queue_task_signature(self.plan, builtin)
            if queue_signature is not None:
                blocks.append(_TaskServiceCall(builtin, queue_signature))
                return
            bank_plan = bank_task_plan(self.plan, builtin)
            if bank_plan is not None:
                signature, input_count = bank_plan
                blocks.append(_TaskServiceCall(builtin, signature, bank_inputs=input_count))
                return
            handle_signature = file_task_signature(self.plan, builtin)
            if handle_signature is not None:
                self.start_task_file(blocks, flow, scope, builtin, signature=handle_signature)
                return
            file_signature = named_file_task_signature(self.plan, builtin)
            if file_signature is not None:
                blocks.append(_TaskServiceCall(builtin, file_signature))
                return
            call = scope.procedure_call(builtin)
            if call is None:
                raise _TaskOrderUnknown()
            self.start_task_arguments(blocks, call, None)
            return
        if kind == 'write_items':
            self.start_task_write(blocks, flow, node)
            return
        if kind == 'read' or (kind == 'file_cancel' and args[0] is None):
            alias = self.plan.get('default_write_file')
            if alias == 'OUTPUT':
                alias = 'INPUT'
            if alias is None:
                raise _TaskOrderUnknown()
            flow.task_file_outputs = self.capture_task_file(flow, alias, node)
            if kind == 'read':
                blocks.append(_TaskRead(node, alias, contract_read_plan(node)))
            else:
                blocks.append(_TaskFile(node, key=alias))
            return
        if kind in ('file_open', 'file_read', 'file_write', 'file_close', 'file_cancel') and args[0] is not None:
            self.start_task_file(blocks, flow, scope, node)
            return
        if kind == 'using':
            blocks.append(self.new_task_using_frame(node))
            return
        if kind in STRUCTURED_LOOPS and scope.loop(node):
            if kind == 'for':
                if self.checked_entry_segment and not self.check_entry_for_guard(node, flow):
                    return
                self.start_task_selection(blocks, flow, args[0], node)
            else:
                blocks.append(TaskLoopFrame(node))
            return
        consumer = node
        spec = None
        if kind == 'assign':
            spec = scope.reference_schema(args[0], staged=True)
            port = scope.port_operand(args[0])
            if port is not None:
                spec = [PORT_TYPES[port[0]]]
            if queue_task_storage(spec):
                self.start_task_collection_value(blocks, flow, scope, args[1], _TaskQueueAssignment(node))
                return
            if path_task_storage(spec):
                if node.get('path_array_conversion_type') is not None and self.private_record_owners is None:
                    raise _TaskOrderUnknown()
                self.start_task_collection_value(blocks, flow, scope, args[1], _TaskPathAssignment(node, spec))
                return
            if (not spec or spec[0] not in TASK_ROUTINE_VALUES
                    or spec[0] in TASK_DATA_AGGREGATES and node.get('data_assignment') is not True):
                raise _TaskOrderUnknown()
            consumer = _TaskAssignment(node, spec, port)
            operand = args[1]
        elif kind in ('if', 'select'):
            operand = args[0]
            if kind == 'select':
                while operand['kind'] == 'group':
                    operand = operand['args'][0]
                if not stage_select and self.checked_entry_segment and len(self.task_roots) == 1:
                    fixed = self.task_fixed_select(node, scope)
                    if fixed is not None:
                        consumer = fixed
        elif kind == 'return' and self.frames:
            operand = args[0]
            if operand is None:
                self.return_from_task_routine(blocks, flow, node, None)
                return
            spec = self.frames[-1]['result']
        else:
            raise _TaskOrderUnknown()
        if path_task_storage(spec) or queue_task_storage(spec):
            self.start_task_collection_value(blocks, flow, scope, operand, consumer)
            return
        if spec and spec[0] in TASK_DATA_AGGREGATES:
            if node.get('geometry_return') and not node.get('data_return'):
                raise _TaskOrderUnknown()
            value = self.task_data_operand(operand, flow, scope, blocks, consumer)
        else:
            value = self.task_operand(operand, flow, scope, blocks, consumer)
        if value is not None:
            self.consume_task_value(blocks, flow, consumer, value)

    def capture_task_file(self, flow, alias, node):
        self.context('predefined_files', alias)
        bindings = getattr(self.saved_bindings, 'predefined_files', ())
        outputs = flow.task_file_outputs
        if outputs is None or alias not in bindings:
            raise _TaskOrderUnknown()
        self.tick(len(outputs.handles) + len(outputs.sizes))
        try:
            captured = outputs.capture(alias, self.saved_bindings.memory_files, bindings[alias], node.get('line'),
                                       tick=self.tick)
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        if captured is None:
            raise _TaskOrderUnknown()
        return captured

    def start_task_file(self, blocks, flow, scope, node, consumer=None, *, signature=None):
        if node['kind'] == 'file_open':
            signature = OPEN_FILE_SIGNATURE
        if signature is not None and len(signature) != len(node['args']):
            raise _TaskOrderUnknown()
        selector = node['args'][0]
        while selector['kind'] == 'group':
            selector = selector['args'][0]
        alias = scope.predefined_file_alias(selector)
        file = _TaskFile(node, consumer, signature=signature)
        if alias is not None:
            if node['kind'] == 'file_open':
                raise _TaskOrderUnknown()
            flow.task_file_outputs = self.capture_task_file(flow, alias, node)
            blocks.append(replace(file, key=alias))
            return
        if consumer is not None and self.selects_routine_result(selector):
            blocks.append(file)
            self.start_task_file_operand(blocks, flow, scope, selector, file)
            return
        if scope.reference_schema(selector, staged=True) != ['FILE']:
            raise _TaskOrderUnknown()
        blocks.append(file)
        self.start_task_selection(blocks, flow, selector, file)

    def start_task_file_operand(self, blocks, flow, scope, operand, consumer):
        if self.selects_routine_result(operand):
            value = self.task_data_operand(operand, flow, scope, blocks, consumer)
            if value is not None:
                self.consume_task_value(blocks, flow, consumer, value)
            return
        alias = scope.predefined_file_alias(operand)
        if alias is not None:
            self.consume_task_value(blocks, flow, consumer,
                                    _Location('predefined-file', '', alias, spec=['FILE'], root_spec=['FILE']))
            return
        self.start_task_selection(blocks, flow, operand, consumer)

    def next_task_file(self, blocks, flow, scope, pending):
        self.tick()
        node, key = pending.node, pending.key
        kind, args = node['kind'], node['args']
        index = len(pending.values) + 1
        if pending.signature is not None and index < len(pending.signature):
            passing, _ = pending.signature[index]
            self.capture_task_service_operand(blocks, flow, scope, pending, args[index], passing)
            return

        outputs = flow.task_file_outputs
        needs_open = (kind in ('file_write', 'file_read', 'file_cancel') or kind == 'call'
                      and node['value'] in ('GET_FILE_POS', 'BYTES_LEFT', 'BYTES_AHEAD', 'SET_FILE_POS'))
        if outputs is not None and needs_open and key in outputs.descriptor_choices:
            states = outputs.open_descriptor_states(key, tick=self.tick)
            if not states:
                raise _TaskOrderUnknown()
            if len(states) == 1:
                flow.task_file_outputs = states[0]
            else:
                self.run_task_file_endpoint_choices(blocks, flow, scope, pending, states)
                return
        if kind in ('file_write', 'file_read'):
            operation = args[1]
            transfer = (_TaskWrite(operation, contract_write_plan(operation), file_key=key) if kind == 'file_write'
                        else _TaskRead(operation, key, contract_read_plan(operation)))
            blocks.pop()
            if pending.result_cases is not None:
                blocks.append(_TaskFileTransfer(pending.result_cases))
            blocks.append(transfer)
            return
        outputs = flow.task_file_outputs
        if outputs is None:
            raise _TaskOrderUnknown()
        blocks.pop()
        if kind == 'call':
            if pending.signature is not None:
                self.apply_task_file_procedure(flow, pending, outputs)
                self.finish_task_file(blocks, flow, pending)
                return
            result = self.checked_task_file_query(outputs, key, node['value'])
            self.finish_task_file(blocks, flow, pending, result)
            return
        if kind == 'file_cancel':
            # Checked memory transfers start after selectors and formats and run to completion
            # within the same slice. An idle cancellation preserves the cursor and leaves status zero.
            descriptor = outputs.descriptor(key)
            if descriptor is None or descriptor.closed:
                raise _TaskOrderUnknown()
            self.finish_task_file(blocks, flow, pending)
            return

        self.tick(len(outputs.handles) + len(outputs.sizes))
        if kind == 'file_open':
            mode, name = pending.values
            backend = getattr(self.saved_bindings, 'memory_files', None)
            try:
                outputs = outputs.open(key, backend, name, mode, node.get('line'), tick=self.tick)
            except rt.KarelRuntimeError:
                raise _TaskOrderUnknown() from None
        else:
            outputs = outputs.close(key)
        if outputs is None:
            raise _TaskOrderUnknown()
        flow.task_file_outputs = outputs
        self.finish_task_file(blocks, flow, pending)

    @staticmethod
    def checked_task_file_query(outputs, key, name):
        result = outputs.uninit(key) if name == 'UNINIT' else outputs.query(key, name)
        if result is None:
            raise _TaskOrderUnknown()
        return result

    def finish_task_file(self, blocks, flow, pending, value=None):
        if pending.result_cases is not None:
            self.collect_task_predicate_value(pending.result_cases, pending.consumer, value, flow)
        elif pending.consumer is not None:
            self.consume_task_value(blocks, flow, pending.consumer, value)

    def run_task_file_endpoint_choices(self, blocks, flow, scope, pending, states):
        results = _TaskCallResults() if pending.consumer is not None and pending.result_cases is None else None
        frame = replace(pending, consumer=results) if results is not None else pending
        blocks.pop()

        def arms():
            for outputs in states:
                branch = flow.copy()
                branch.task_file_outputs = outputs
                yield (frame,), branch, set()

        self.run_task_branches(blocks, flow, scope, arms())
        if results is not None:
            if len(results.values) != len(states):
                raise _TaskOrderUnknown()
            self.consume_task_value(blocks, flow, pending.consumer, _merged_value(results.values, ['INTEGER']))

    def apply_task_named_file(self, blocks, flow, rules, node, actuals):
        *operands, status = actuals
        name = node['value']
        if name in ('CHECK_NAME', 'COMPARE_FILE'):
            operands = [value.constant if isinstance(value, _Value) else value for value in operands]
        try:
            if name == 'CHECK_NAME':
                if type(operands[0]) is not str:
                    raise _TaskOrderUnknown()
                code = check_name(operands[0], node.get('line'))
            else:
                outputs = flow.task_file_outputs
                if outputs is None:
                    raise _TaskOrderUnknown()
                backend = getattr(self.saved_bindings, 'memory_files', None)
                if name == 'FILE_LIST':
                    return self.apply_task_file_list(blocks, rules, node, operands, status, flow, backend, outputs)
                elif name == 'COMPARE_FILE':
                    code = self.apply_task_file_comparison(node, operands, status, flow, backend, outputs)
                else:
                    return self.apply_task_file_management(blocks, rules, node, operands, status, flow, backend, outputs)
        except (rt.KarelRuntimeError, ValueError):
            raise _TaskOrderUnknown() from None
        self.write(status, code if isinstance(code, _Value) else _Value(code, spec=['INTEGER']), flow, node)

    def bounded_task_operand_cases(self, controls):
        alternatives, combinations = [], 1
        for value in controls:
            choices = scalar_options(value)
            if not choices:
                bounds = integer_value_bounds(value)
                if bounds is not None and bounds[1] - bounds[0] < MAX_SERVICE_CASES:
                    choices = range(bounds[0], bounds[1] + 1)
            combinations *= len(choices)
            if not choices or combinations > MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
            alternatives.append(choices)
        return product(*alternatives)

    def apply_task_file_management(self, blocks, rules, node, operands, status, flow, backend, outputs):
        outcomes = []
        for operands_case in self.bounded_task_operand_cases(operands):
            self.tick(len(outputs.handles) + len(outputs.sizes))
            planned = outputs.manage_cases(backend, node['value'], operands_case, tick=self.tick)
            if planned is None or len(outcomes) + len(planned) > MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
            outcomes.extend(planned)

        for _, _, dependencies in outcomes:
            for address in dependencies:
                self.context('files', address)

        def publish(case, branch):
            branch.task_file_outputs, code, _ = case
            self.write(status, code if isinstance(code, _Value) else _Value(code, spec=['INTEGER']), branch, node)

        if len(outcomes) == 1:
            publish(outcomes[0], flow)
            return None

        def cases():
            for outcome in outcomes:
                branch = flow.copy()
                publish(outcome, branch)
                yield (), branch, set()

        selector = self.task_predicate_call(blocks, file_only=True)
        if selector is not None:
            return self.run_task_predicate_returns(blocks, flow, rules, cases(), *selector)
        window = self.task_file_outcome_window(blocks)
        return self.run_task_outcomes(blocks, flow, rules, window, cases())

    def apply_task_file_list(self, blocks, rules, node, operands, status, flow, backend, outputs):
        *controls, names, count = operands
        if count.key == status.key:
            raise _TaskOrderUnknown()
        capacity, width = self.catalog_buffer(names)
        pages = {}
        for pattern, skip, form in self.bounded_task_operand_cases(controls):
            result = outputs.list_pages(backend, pattern, skip, form, capacity, ('STRING', width),
                                        tick=self.tick, line=node.get('line'))
            if result is None:
                raise _TaskOrderUnknown()
            for page, presence in result.items():
                pages[page] = pages.get(page, presence).intersect(presence)
            if len(pages) > MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
        self.context('files', None)

        def publish(page, branch):
            code, values = page
            if code == 0:
                self.write_task_array_prefix(names, values, branch, node)
                self.write(count, _Value(len(values), spec=['INTEGER']), branch, node)
            self.write(status, _Value(code, spec=['INTEGER']), branch, node)

        if len(pages) == 1:
            publish(next(iter(pages)), flow)
            return None
        def cases():
            for page, presence in pages.items():
                branch = flow.copy()
                branch.task_file_outputs = outputs.refine_namespace_presence(presence, tick=self.tick)
                publish(page, branch)
                yield (), branch, set()

        selector = self.task_predicate_call(blocks, file_only=True)
        if selector is not None:
            return self.run_task_predicate_returns(blocks, flow, rules, cases(), *selector)
        window = self.task_file_outcome_window(blocks)
        if window is None:
            self.apply_service_cases(flow, pages, publish)
            return None
        return self.run_task_outcomes(blocks, flow, rules, window, cases())

    def task_file_outcome_window(self, blocks):
        checked_entry = self.checked_entry_segment and len(self.task_roots) == 1
        if not (checked_entry or self.checked_child_segment) or not blocks or not isinstance(blocks[-1], tuple):
            return None
        body, index = blocks[-1]
        routine = self.plan['routines'][self.frames[-1]['name']] if self.frames else None
        end = named_file_continuation_end(self.plan, self.linked_plans, body, index, tick=self.tick, routine=routine)
        pause = self.checked_child_segment and end < len(body) and explicit_pause(body[end])
        return (end, pause) if end != index or pause else None

    def file_branch_pauses(self, cases):
        pauses = []
        for frames, branch, required in cases:
            if len(frames) != 1 or not isinstance(frames[0], tuple):
                pauses.append(None)
                continue
            (body, index), = frames
            for pause in range(index, len(body)):
                self.tick()
                if explicit_pause(body[pause]):
                    continuation = ((body, pause + 1),) if pause + 1 < len(body) else ()
                    pauses.append((((body[:pause], index),), branch, required, continuation))
                    break
            else:
                pauses.append(None)
        return pauses

    def run_task_outcomes(self, blocks, flow, rules, window, cases):
        cases = tuple(islice(cases, MAX_SERVICE_CASES + 1))
        if not cases or len(cases) > MAX_SERVICE_CASES:
            raise _TaskOrderUnknown()
        if len(cases) == 1:
            frames, branch, required = cases[0]
            self.require_task_branch_inputs(required)
            flow.take(branch)
            blocks.extend(frames)
            return None
        if self.checked_child_segment:
            if self.resumable_task_path(blocks) and self.task_paths_have_pause(blocks, cases):
                return self.run_task_paths_to_boundary(blocks, flow, rules, cases)
            pauses = self.file_branch_pauses(cases)
            if all(pauses):
                # Each prefix must reach its selected PAUSE without suspending sooner.
                prefixes = ((frames, branch, required) for frames, branch, required, _ in pauses)
                flows = self.run_task_branches(blocks, flow, rules, prefixes)
                outcomes = tuple(_PausedTaskPath(branch, continuation)
                                 for branch, (_, _, _, continuation) in zip(flows, pauses, strict=True))
                remaining = list(blocks)
                while remaining and isinstance(remaining[-1], tuple):
                    body, index = remaining[-1]
                    if index < len(body):
                        break
                    self.tick()
                    remaining.pop()
                self.tick()
                return _Suspension(tuple(remaining), flow.copy(), outcomes)
            if window is not None and window[1] and any(pauses):
                # Some arms pause inside their body. The others keep running
                # through the enclosing block to its common PAUSE.
                return self.run_task_paths_to_boundary(blocks, flow, rules, cases)
        if window is None:
            self.run_task_branches(blocks, flow, rules, cases)
            return None
        body, index = blocks[-1]
        end, pause = window
        # The arm runs on top of the stack before the common continuation.
        continuation = ((body[index:end], 0),)
        blocks[-1] = (body, end + 1 if pause else end)
        outcomes = self.run_task_branches(
            blocks, flow, rules, ((continuation + frames, branch, required) for frames, branch, required in cases))
        if pause:
            self.tick()
            return _Suspension(tuple(blocks), flow.copy(), tuple(_PausedTaskPath(branch) for branch in outcomes))
        return None

    def resumable_task_path(self, blocks):
        for block in blocks:
            if isinstance(block, (tuple, TaskLoopFrame, TaskUsingFrame, _TaskForHeader,
                                  _TaskWrite, _TaskServiceCall, _TaskPathService)):
                continue
            if (isinstance(block, (_TaskExpression, _TaskSelection, _TaskResultSelection, _TaskArrayLength,
                                   _TaskFile, _TaskArguments, _TaskSelect, _TaskRepeatCapture,
                                   _TaskPathRead, _TaskCollectionWrite))
                    and self.resumable_task_operand(block)):
                continue
            if isinstance(block, _TaskRead) and self.resumable_task_read(block):
                continue
            if isinstance(block, _TaskRoutine) and block.return_cases is None:
                result, consumer = block.frame['result'], block.consumer
                if result is None and consumer is None:
                    continue
                if result and self.resumable_task_operand(consumer, result_spec=result):
                    continue
            return False
        return True

    def resumable_task_read(self, read):
        # Composite validators can share mutable publication state.
        # Queue fields hold immutable snapshots checked at transfer time.
        self.tick(len(read.leaves) + len(read.fields))
        fields = chain(read.leaves, (field for field, _ in read.fields))
        return all(isinstance(field, _TaskQueueField)
                   or isinstance(field, _TaskReadField) and type(field.target) is rt.Reference for field in fields)

    @staticmethod
    def task_collection_bank_storage(spec):
        return bool(spec) and spec[0] == 'ARRAY' and (queue_task_storage(spec) or path_task_storage(spec))

    def task_read_selection_storage(self, location):
        return task_data_storage(location.root_spec) or self.task_collection_bank_storage(location.spec)

    def task_result_selection_consumer(self, selection):
        target = selection.consumer
        while isinstance(target, _TaskResultSelection):
            self.tick()
            target = target.consumer
        return target

    def resumable_task_operand(self, consumer, *, result_spec=None):
        result_kind = result_spec[0] if result_spec else None
        if isinstance(consumer, _TaskRepeatCapture):
            return self.resumable_task_repeat_capture(consumer, result_spec=result_spec)
        if (not isinstance(consumer, (_TaskForHeader, TaskLoopFrame))
                and (result_kind in SCALARS or result_kind is None and isinstance(consumer, (_TaskExpression, _TaskSelect)))
                and self.resumable_scalar_result(consumer)):
            return True
        while isinstance(consumer, _TaskExpression):
            self.tick()
            if consumer.result_cases is not None:
                return False
            consumer = consumer.consumer
        needs_value_operand = result_kind is not None and result_kind not in INTEGRAL_TYPES
        if isinstance(consumer, _TaskForHeader):
            return not needs_value_operand
        if isinstance(consumer, TaskLoopFrame):
            return consumer.node['kind'] in ('while', 'repeat') and result_kind in (None, 'BOOLEAN')
        if isinstance(consumer, _TaskAssignment):
            return bool(task_data_storage(result_spec) and self.task_checked_data_assignment(consumer))
        if isinstance(consumer, _TaskWrite) and result_kind in TASK_DATA_AGGREGATES:
            return (consumer.capturing_ordinary_aggregate and task_data_storage(result_spec)
                    and consumer.items[consumer.index].capture.data_type == result_kind)
        if isinstance(consumer, dict) and consumer['kind'] == 'return' and result_kind in TASK_DATA_AGGREGATES:
            return task_data_storage(result_spec)
        if isinstance(consumer, TaskUsingFrame):
            return bool(result_spec and ((result_kind == 'PATH' and result_spec[2] is not None)
                                        or result_kind in rt.RECORD_TYPES and task_data_storage(result_spec)))
        if isinstance(consumer, _TaskArguments):
            passing = consumer.call['passing']
            index = len(consumer.actuals)
            ordinary_result = (consumer.ordinary_data_interface and task_data_storage(result_spec)
                               and index < len(passing) and passing[index] == 'value')
            accepts_result = (result_kind is None or result_kind in SCALARS or ordinary_result
                              or consumer.detached_value_interface and file_selector_result(result_spec))
            return accepts_result and self.resumable_task_arguments(consumer)
        if isinstance(consumer, _TaskArrayLength):
            if not self.resumable_scalar_result(consumer.consumer):
                return False
            if not consumer.values:
                return (result_kind is None or self.task_collection_bank_storage(result_spec)
                        or result_kind == 'ARRAY' and task_data_storage(result_spec))
            spec = consumer.values[0].spec
            return not needs_value_operand and bool(spec) and spec[0] == 'ARRAY'
        if isinstance(consumer, _TaskResultSelection):
            target = self.task_result_selection_consumer(consumer)
            path_operand = target.signature[len(target.values)] if isinstance(target, _TaskPathService) else None
            data_argument = isinstance(target, _TaskArguments) and (
                target.detached_value_interface or (target.checked_reference_selection
                    and target.call['passing'][len(target.actuals)] == 'value'
                    and self.resumable_task_arguments(target))
            )
            data_assignment = isinstance(target, _TaskAssignment) and self.task_checked_data_assignment(target)
            data_write = isinstance(target, _TaskWrite) and target.capturing_ordinary_aggregate
            repeat_capture = isinstance(target, _TaskRepeatCapture) and self.resumable_task_repeat_capture(target)
            data_target = (isinstance(target, (_TaskArrayLength, _TaskDataUninit, TaskUsingFrame))
                           or path_operand == ('i', 'PATH_NODE') or data_argument or data_assignment
                           or data_write or repeat_capture or self.resumable_scalar_result(target))
            collection_target = (isinstance(target, (_TaskCollectionWrite, _TaskPathAssignment,
                                                     _TaskQueueAssignment, _TaskPathQuery, _TaskQueueUninit))
                                 or path_operand == ('i', 'PATH')
                                 or isinstance(target, _TaskServiceCall) and target.captures_variable_source)
            if not (collection_target or data_target):
                return False
            if consumer.node['kind'] == 'field':
                # The field has no remaining operands once its receiver arrives.
                return not consumer.values and (result_kind is None or result_kind == 'PATH'
                                                or result_kind in rt.RECORD_TYPES)
            if consumer.node['kind'] != 'index':
                return False
            if not consumer.values:
                return (result_kind is None or result_kind == 'PATH' or self.task_collection_bank_storage(result_spec)
                        or data_target and result_kind == 'ARRAY' and task_data_storage(result_spec))
            # The returned storage is already detached when its subscript runs.
            value = consumer.values[0]
            if needs_value_operand:
                return False
            if isinstance(value, _TaskQueueValue):
                return True
            if not isinstance(value, _Value):
                return False
            return ((path_task_storage(value.spec) and self.has_path_snapshot(value))
                    or data_target and bool(value.spec) and value.spec[0] == 'ARRAY' and task_data_storage(value.spec))
        if isinstance(consumer, _TaskSelection):
            if needs_value_operand:
                return False
            location, target = consumer.location, consumer.consumer
            whole_storage = (consumer.path_generation is None and location.path_slot is None
                             and not location.retains_path_record)
            if consumer.is_collection_assignment:
                return not consumer.reading and whole_storage and self.task_collection_bank_storage(location.spec)
            if isinstance(target, (_TaskPathQuery, _TaskQueueUninit)):
                return (not consumer.reading and whole_storage and self.task_collection_bank_storage(location.spec)
                        and self.resumable_scalar_result(target.consumer))
            if isinstance(target, _TaskArrayLength):
                return (consumer.reading and whole_storage and location.spec[0] == 'ARRAY'
                        and (task_data_storage(location.spec) or task_resource_storage(location.spec))
                        and self.resumable_task_operand(target))
            if (self.task_bounded_path_field_operand(consumer) or self.task_bounded_array_operand(consumer)
                    or self.task_bounded_repeat_resource_operand(consumer)):
                return True
            if self.task_bounded_path_record_operand(consumer):
                return not isinstance(target, _TaskArguments) or self.resumable_task_arguments(target)
            if consumer.reading:
                return False
            if isinstance(target, _TaskCollectionValue) and isinstance(target.consumer, _TaskArguments):
                target = target.consumer
            named_collection = isinstance(target, _TaskServiceCall) and target.transfers_variable_storage
            path_bank = (location.spec[0] == 'ARRAY' and path_task_storage(location.spec)
                         and consumer.path_generation is None
                         and (named_collection or isinstance(target, (_TaskArguments, _TaskPathService, _TaskRead,
                                                                       _TaskPathRead, _TaskCollectionWrite))))
            if (not isinstance(target, (_TaskArguments, _TaskServiceCall, _TaskFile, _TaskPathService,
                                        _TaskRead, _TaskPathRead, _TaskCollectionWrite))
                    or consumer.assignment is not None or location.path_slot is not None
                    or location.retains_path_record or path_task_storage(location.root_spec) and not path_bank):
                return False
            if isinstance(target, _TaskArguments):
                return ((file_task_storage(location.spec) or self.task_collection_bank_storage(location.spec))
                        and self.resumable_task_arguments(target))
            if isinstance(target, _TaskPathRead):
                return path_bank
            if isinstance(target, _TaskCollectionWrite):
                return consumer.path_generation is None and self.task_collection_bank_storage(location.spec)
            if isinstance(target, _TaskRead) and not self.task_read_selection_storage(location):
                return False
            consumer = target
        if isinstance(consumer, _TaskFile):
            if consumer.result_cases is not None:
                return False
            if consumer.signature is None:
                target = consumer.consumer
                # Query expressions can keep their evaluated scalar operands
                # while the receiver's remaining indexes run.
                return (not needs_value_operand and consumer.key is None
                        and (target is None or self.resumable_scalar_result(target)))
            signature = consumer.signature
            index = 0 if consumer.key is None else len(consumer.values) + 1
        elif isinstance(consumer, _TaskServiceCall):
            if consumer.captures_variable_source and (queue_task_storage(result_spec) or path_task_storage(result_spec)):
                return True
            signature, index = consumer.signature, len(consumer.actuals)
        elif isinstance(consumer, _TaskPathService):
            signature, index = consumer.signature, len(consumer.values)
        elif isinstance(consumer, _TaskRead):
            return not needs_value_operand and self.resumable_task_read(consumer)
        elif isinstance(consumer, _TaskCollectionWrite):
            if needs_value_operand:
                # A producer can suspend before its detached WRITE source is captured.
                return (consumer.location is None and consumer.snapshot is None
                        and (path_task_storage(consumer.schema) and path_task_storage(result_spec)
                             or queue_task_storage(consumer.schema) and queue_task_storage(result_spec)))
            return path_task_storage(consumer.schema) or queue_task_storage(consumer.schema)
        else:
            return not needs_value_operand and isinstance(consumer, (_TaskPathRead, _TaskWrite))
        if not needs_value_operand:
            return True
        if index >= len(signature):
            return False
        passing, kind = signature[index]
        if passing != 'i':
            return False
        if isinstance(consumer, _TaskPathService) and kind in ('PATH', 'PATH_NODE'):
            return result_kind == ('STRUCTURE' if kind == 'PATH_NODE' else 'PATH')
        # A scalar result can feed an expression before reaching the argument.
        return result_kind in ('STRING', 'BOOLEAN', 'REAL') and (kind in SCALARS or kind == 'PORT_VALUE')

    def resumable_scalar_result(self, consumer):
        while isinstance(consumer, _TaskExpression):
            self.tick()
            if consumer.result_cases is not None or any(
                    not isinstance(value, _Value) or not value.complete or value.uninitialized
                    or (value.spec[0] not in SCALARS if value.spec else type(value.constant) not in (bool, int, float, str))
                    for value in consumer.values):
                return False
            consumer = consumer.consumer
        if isinstance(consumer, _TaskForHeader):
            return True
        if isinstance(consumer, TaskLoopFrame):
            return consumer.node['kind'] in ('while', 'repeat')
        if isinstance(consumer, _TaskRepeatCapture):
            return self.resumable_task_repeat_capture(consumer, scalar=True)
        if isinstance(consumer, _TaskAssignment):
            return (consumer.port is None and consumer.spec[0] in SCALARS
                    and consumer.node['args'][0]['kind'] == 'name')
        if isinstance(consumer, _TaskWrite) and consumer.index < len(consumer.items):
            item = consumer.items[consumer.index]
            return (consumer.aggregate is None and not item.line_break and item.capture.collection is None
                    and item.capture.data_type in SCALARS)
        if isinstance(consumer, _TaskArguments):
            index = len(consumer.actuals)
            passing = consumer.call['passing']
            return (consumer.scalar_interface and index < len(passing) and passing[index] == 'value'
                    and self.resumable_task_arguments(consumer))
        if isinstance(consumer, _TaskSelection) and consumer.selectors:
            node = consumer.selectors[0]
            return (node['kind'] == 'index' and len(consumer.indices) < len(node['args']) - 1
                    and self.resumable_task_operand(consumer))
        if isinstance(consumer, _TaskSelect):
            # Keep the captured selector and previous matches while later
            # labels run. This path does not need to refine live storage.
            selected = consumer.selected
            if consumer.numeric_range is not None:
                return (consumer.numeric_range.source is None and not consumer.numeric_range.pending
                        and real_value_bounds(selected) is not None)
            return (consumer.source_capture is None and selected.complete and not selected.uninitialized
                    and type(selected.constant) in (bool, int, float, str))
        return isinstance(consumer, dict) and consumer['kind'] in ('if', 'select', 'return')

    def resumable_task_repeat_capture(self, capture, *, result_spec=None, scalar=False):
        index = len(capture.samples)
        if index >= len(capture.terms):
            return False
        term = capture.terms[index]
        kind = term.get('capture_type')
        scalar_only = scalar or capture.check_scalar
        collection = term.get('capture_collection')
        if term.get('capture_file'):
            if scalar_only or (result_spec and not file_task_storage(result_spec)):
                return False
        elif kind == 'PATH':
            if scalar_only or (result_spec and result_spec[0] != 'PATH'):
                return False
        elif collection:
            storage = queue_task_storage if queue_task_storage(collection) else path_task_storage
            if scalar_only or (result_spec and not storage(result_spec)):
                return False
        else:
            eligible = SCALARS if scalar_only else TASK_ROUTINE_VALUES
            if kind not in eligible:
                return False
            if result_spec and (not task_data_storage(result_spec)
                                or (result_spec[0] != kind and not (result_spec[0] in SCALARS and kind in SCALARS))):
                return False
        return all(self.resumable_task_repeat_sample(sample) for sample in capture.samples)

    def resumable_task_repeat_sample(self, sample):
        if isinstance(sample, _Location):
            # FILE captures keep a live descriptor address across the handoff.
            return (sample.kind in ('local', 'variable', 'predefined-file')
                    and not sample.named_data and file_task_storage(sample.spec))
        if isinstance(sample, _TaskQueueValue):
            return queue_task_storage(sample.spec)
        if not isinstance(sample, _Value):
            return False
        return (path_task_storage(sample.spec) and self.has_path_snapshot(sample)
                or sample.facts is not None and task_data_storage(sample.spec)
                or sample.complete and not sample.uninitialized and (not sample.spec or sample.spec[0] in SCALARS))

    def resumable_task_arguments(self, arguments):
        detached = arguments.detached_value_interface
        if (not (arguments.checked_reference_selection or arguments.scalar_interface or detached)
                or arguments.result_cases is not None
                or isinstance(arguments.consumer, _TaskCallResults)):
            return False
        resource_storage = (task_resource_storage if detached or arguments.checked_reference_selection
                            else file_task_storage)
        ordinary = arguments.checked_reference_selection and arguments.ordinary_data_interface
        for index, actual in enumerate(arguments.actuals):
            if isinstance(actual, _Location):
                if actual.kind not in ('local', 'variable', 'predefined-file') or actual.named_data or not actual.spec:
                    return False
                if actual.path_slot is not None:
                    # The list and position remain bound even while the slot
                    # is vacant. Check the record when the routine uses it.
                    if actual.spec[0] != 'STRUCTURE' or not path_task_storage(actual.root_spec):
                        return False
                elif actual.retains_path_record:
                    # A scalar field keeps a stable key even if its PATH
                    # record moves or the descriptor is replaced.
                    if actual.spec[0] not in SCALARS or not path_task_storage(actual.root_spec):
                        return False
                elif actual.spec[0] not in SCALARS and not (
                        resource_storage(actual.spec)
                        or ordinary and task_data_storage(actual.root_spec) and task_data_storage(actual.spec)):
                    return False
            elif isinstance(actual, _TaskQueueValue):
                if not detached:
                    return False
            elif not isinstance(actual, _Value) or not actual.spec:
                return False
            elif actual.spec[0] not in SCALARS:
                data_value = detached or (arguments.checked_reference_selection
                                          and arguments.call['passing'][index] == 'value')
                private_data = data_value and task_data_storage(actual.spec) and actual.facts is not None
                private_path = detached and path_task_storage(actual.spec) and self.has_path_snapshot(actual)
                if not (private_data or private_path):
                    return False
        return True

    def task_paths_have_pause(self, blocks, cases):
        seen = set()
        sources = chain.from_iterable(frames for frames, _, _ in cases)
        for frames, nested_only in ((sources, False), (blocks, True)):
            for frame in frames:
                if not isinstance(frame, tuple):
                    continue
                body, start = frame
                key = id(body), start, nested_only
                if key not in seen:
                    seen.add(key)
                    if source_task_pause(body, start, self.tick, nested_only=nested_only):
                        return True
        return False

    def run_task_paths_to_boundary(self, blocks, flow, rules, cases):
        # The alternatives can reach different source blocks, but they must
        # agree on whether this synchronized slice pauses or finishes.
        if not self.resumable_task_path(blocks):
            raise _TaskOrderUnknown()
        suspensions = []
        self.run_task_branches(blocks, flow, rules, cases, suspensions=suspensions)
        if all(cursor is None for cursor in suspensions):
            blocks.clear()
            return None
        if any(cursor is None for cursor in suspensions):
            raise _TaskOrderUnknown()
        outcomes = []
        for cursor in suspensions:
            for outcome in cursor.path_outcomes or (_PausedTaskPath(cursor.flow),):
                continuation = cursor.blocks + outcome.continuation
                if not self.resumable_task_path(continuation):
                    raise _TaskOrderUnknown()
                outcomes.append(_PausedTaskPath(outcome.flow, continuation))
                if len(outcomes) > MAX_SERVICE_CASES:
                    raise _TaskOrderUnknown()
        blocks.clear()
        return _Suspension((), flow.copy(), tuple(outcomes))

    def resume_task_paths(self, blocks, flow, rules, suspension, shared):
        window = self.task_file_outcome_window(blocks)
        if window is None and not any(outcome.continuation for outcome in suspension.path_outcomes):
            return None
        # A different slice can change the real files even when the resulting
        # abstract images compare equal to the earlier shared state.
        same_handoff = suspension.handoff_generation == self.task_handoff_generation
        unchanged_files = (same_handoff and shared.task_file_outputs is not None
                           and shared.task_file_outputs is suspension.flow.task_file_outputs)
        unchanged_paths = frozenset(
            key for key, joined in suspension.flow.joined_paths.items()
            if same_handoff and shared.joined_paths.get(key) is joined
            and not self.task_shared_path_changed(key, suspension.flow, shared)
        )
        unchanged_queues = set()
        copied_queues = {}
        keys = self.shared_named_storage().queues
        self.tick(len(keys))
        paused_queues = suspension.flow.task_queues
        for key in keys:
            queue = shared.task_queues.get(key)
            if isinstance(queue, _JoinedQueue):
                # An intervening task can replace the queue, but an admitted
                # detached summary keeps its origin until it is replaced.
                if queue is paused_queues.get(key):
                    unchanged_queues.add(key)
                else:
                    original = paused_queues.get(queue.origin.key)
                    if isinstance(original, _JoinedQueue) and original.origin is queue.origin:
                        copied_queues[key] = queue
            elif same_handoff and _detached_task_queue(queue) and queue is paused_queues.get(key):
                unchanged_queues.add(key)

        def cases():
            for outcome in suspension.path_outcomes:
                branch = outcome.flow.copy()
                # When the caller still has the original shared state, recover
                # the record identities and values for this particular branch.
                retained_paths = frozenset(key for key in unchanged_paths if branch.path_orders.get(key) is not None)
                retained_queues = frozenset(
                    key for key in unchanged_queues
                    if ((queue := branch.task_queues.get(key, UNKNOWN)) is None or _detached_task_queue(queue))
                    and queue is not shared.task_queues[key]
                )
                self.refresh_task_shared(branch, shared, resumed=True,
                                         retained_paths=retained_paths, retained_queues=retained_queues)
                self.tick(len(copied_queues))
                for key, copied in copied_queues.items():
                    # Recover the paused source, even if the caller has since
                    # replaced it. The copy has its own live entry identity.
                    original = outcome.flow.task_queues.get(copied.origin.key, UNKNOWN)
                    if original is None:
                        branch.task_queues[key] = None
                    elif _detached_task_queue(original):
                        branch.task_queues[key] = _TaskQueue(copied.generation, original.entries, original.sequence)
                if unchanged_files:
                    branch.task_file_outputs = outcome.flow.task_file_outputs
                yield outcome.continuation, branch, set()

        if not blocks:
            return self.run_task_paths_to_boundary(blocks, flow, rules, cases())
        return self.run_task_outcomes(blocks, flow, rules, window, cases())

    def apply_task_file_comparison(self, node, operands, status, flow, backend, outputs):
        left, right, handle, ascii_flag, count = operands
        if status.key == count.key:
            raise _TaskOrderUnknown()
        self.tick(len(outputs.handles) + len(outputs.sizes))
        result = outputs.compare(backend, left, right, handle, ascii_flag, node.get('line'), tick=self.tick)
        if result is None:
            raise _TaskOrderUnknown()
        flow.task_file_outputs, code, differences, dependencies = result
        for address in dependencies:
            self.context('files', address)
        if code == 0:
            self.write(count, _Value(differences, spec=['INTEGER']), flow, node)
        return code

    def apply_task_file_procedure(self, flow, pending, outputs):
        node, key, values = pending.node, pending.key, pending.values
        name, line = node['value'], node.get('line')
        if name == 'CLR_IO_STAT':
            # Checked memory operations leave IO_STATUS at zero.
            return
        if name == 'BYTES_AHEAD':
            available, status = values
            count = outputs.query(key, 'BYTES_LEFT')
            if available.key == status.key or count is None:
                raise _TaskOrderUnknown()
            self.write(available, count, flow, node)
            self.write(status, _Value(0, spec=['INTEGER']), flow, node)
            return

        self.tick(len(outputs.handles))
        try:
            if name == 'SET_FILE_ATR':
                attribute, *argument = values
                value = rt.integer(argument[0], line) if argument else DEFAULT_FILE_ATTRIBUTE_VALUE
                updated = outputs.set_attribute(key, rt.integer(attribute, line), value, line)
                if updated is None:
                    raise _TaskOrderUnknown()
                flow.task_file_outputs = updated
            else:
                position, status = values
                result = outputs.seek(key, rt.integer(position, line))
                if result is None:
                    raise _TaskOrderUnknown()
                flow.task_file_outputs, code = result
                self.write(status, _Value(code, spec=['INTEGER']), flow, node)
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None

    def start_task_write(self, blocks, flow, node):
        alias = self.plan.get('default_write_file')
        bindings = getattr(self.saved_bindings, 'predefined_files', None)
        if alias is None or bindings is None:
            raise _TaskOrderUnknown()
        if alias in bindings:
            flow.task_file_outputs = self.capture_task_file(flow, alias, node)
        else:
            alias = None
        blocks.append(_TaskWrite(node, contract_write_plan(node), file_key=alias))

    def next_task_read_item(self, blocks, flow, scope, read):
        self.tick()
        items = read.plan.destinations
        if read.index == len(items):
            self.finish_task_read(read, flow)
            blocks.pop()
            return
        item = items[read.index]
        target, formats = item.target, item.formats
        if not read.leaves:
            path_destinations = read.plan.path_destinations
            selected = None if path_destinations is None else read.index in path_destinations
            receiver, bounds = self.task_path_transfer_operands(scope, target, path_selected=selected)
            if bounds:
                pending = _TaskPathRead(target, bounds)
                blocks.append(pending)
                self.start_task_selection(blocks, flow, receiver, pending)
            else:
                self.start_task_selection(blocks, flow, receiver, read)
            return
        if len(read.formats) < len(formats):
            value = self.task_operand(formats[len(read.formats)], flow, scope, blocks, read)
            if value is not None:
                self.consume_task_value(blocks, flow, read, value)
            return
        line = read.node.get('line')
        try:
            fields = tuple((loc, rt.read_formats(tuple_spec(loc.spec), read.formats, line)) for loc in read.leaves)
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        captured = (*read.fields, *fields)
        offsets = (*read.field_offsets, len(captured)) if read.plan.line_breaks else read.field_offsets
        blocks[-1] = replace(read, index=read.index + 1, leaves=(), formats=(), fields=captured, field_offsets=offsets)

    def next_task_collection_transfer(self, blocks, flow, scope, pending, *, rules, stop_depth):
        self.tick()
        can_split = (bool(pending.bounds) and self.checked_child_segment and rules is not None
                     and self.resumable_task_path(blocks[:-1]))
        if can_split and pending.values and pending.values[-1].constant is UNKNOWN:
            return self.run_task_captured_index_cases(blocks, flow, rules, pending, stop_depth=stop_depth)
        if len(pending.values) < len(pending.bounds):
            operand = pending.bounds[len(pending.values)]
            if can_split:
                cases = self.checked_task_index_values(operand, flow)
                if cases:
                    return self.run_task_index_value_cases(blocks, flow, rules, pending, cases, stop_depth=stop_depth)
            value = self.task_operand(operand, flow, scope, blocks, pending)
            if value is not None:
                self.consume_task_value(blocks, flow, pending, value)
            return
        bounds = tuple(value.constant for value in pending.values)
        if isinstance(pending, _TaskCollectionWrite):
            self.finish_task_collection_write(blocks, flow, pending, bounds)
            return
        # READ uses the receiver's current descriptor after both bounds run.
        records = self.task_path_range_records(pending.location, pending.operand, bounds, flow)
        blocks.pop()
        self.capture_task_read_leaves(blocks, records, flow)

    def run_task_captured_index_cases(self, blocks, flow, rules, pending, *, stop_depth):
        # This operand has already run. Its old value cannot refine live storage.
        captured = replace(pending.values[-1], guard_index_source=None)
        prefix = replace(pending, values=pending.values[:-1])
        return self.run_task_index_value_cases(
            blocks, flow, rules, prefix, ((captured, flow, set(), {}),), stop_depth=stop_depth,
        )

    def run_task_index_value_cases(self, blocks, flow, rules, pending, values, *, stop_depth):
        cases = []
        for value, candidate, required, ranges in values:
            for index, branch, _ in self.task_guard_subscript_cases(value, candidate, ranges):
                self.tick()
                if type(index) is not int or len(cases) == MAX_SERVICE_CASES:
                    raise _TaskOrderUnknown()
                subscript = _Value(index, spec=['INTEGER'])
                if isinstance(pending, _TaskSelection):
                    selected = replace(pending, indices=(*pending.indices, subscript))
                else:
                    selected = replace(pending, values=(*pending.values, subscript))
                cases.append(((selected,), branch.copy(), required))
        if not cases:
            raise _TaskOrderUnknown()
        blocks.pop()
        return self.run_task_selection_continuations(blocks, flow, rules, cases, stop_depth=stop_depth)

    def new_task_using_frame(self, node, *, owner=None):
        captures = node.get('using_captures')
        if not captures or len(captures) != len(node['args']):
            raise _TaskOrderUnknown()
        if owner is None:
            self.serial += 1
            owner = '@USING:' + str(self.serial)
        return TaskUsingFrame(node, owner)

    def task_using_scopes(self):
        for frame in reversed(self.task_blocks):
            self.tick()
            if isinstance(frame, _TaskRoutine):
                break
            if isinstance(frame, TaskUsingFrame) and frame.entered:
                yield frame

    def task_using_location(self, node, flow, *, capture_node=False):
        name, spec = node['value'][:2]
        for frame in self.task_using_scopes():
            for (binding, _), loc in zip(frame.node['using_captures'], frame.bindings):
                self.tick()
                if binding == name and loc.spec == spec:
                    selected = loc if capture_node else self.resolve_path_slot(loc, node, flow)
                    return self.checked_task_selection(selected)
        return self.checked_task_selection(None)

    def close_task_using(self, flow, using):
        if any(loc.owner == using.owner for loc in using.bindings):
            self.clear_routine_storage(flow, using.owner)

    def next_task_using(self, blocks, flow, scope, using):
        self.tick()
        if using.entered:
            blocks.pop()
            self.close_task_using(flow, using)
            return
        index = len(using.bindings)
        if index == len(using.node['args']):
            blocks[-1] = replace(using, entered=True)
            blocks.append((using.node['body'], 0))
            return
        selector = using.node['args'][index]
        _, mode = using.node['using_captures'][index]
        if mode == 'storage_reference':
            self.start_task_selection(blocks, flow, selector, using)
        elif mode == 'computed_value':
            value = self.task_data_operand(selector, flow, scope, blocks, using)
            if value is not None:
                self.consume_task_value(blocks, flow, using, value)
        else:
            raise _TaskOrderUnknown()

    def capture_task_using_reference(self, loc, node, flow):
        if loc.spec[0] == 'PATH':
            if loc.spec[2] is None:
                raise _TaskOrderUnknown()
            self.checked_task_path_layout(loc, node, flow)
            loc = self.checked_task_selection(self.index_child(loc, 0, node, flow))
        if loc.spec[0] not in rt.RECORD_TYPES:
            raise _TaskOrderUnknown()
        self.task_data_schema(loc.spec)
        if path_task_storage(loc.root_spec) and loc.path_slot is None:
            return self.retain_task_path_record(loc, node, flow)
        return loc

    def task_private_path_using_binding(self, loc, node, flow):
        """Check that a captured ordinary record still belongs to a private PATH."""
        if (loc.kind not in ('local', 'variable') or not task_data_storage(loc.spec)
                or flow.task_order_unknown or not self.definite_path_effect(flow, False)):
            raise _TaskOrderUnknown()
        loc = self.resolve_path_slot(loc, node, flow)
        if loc is None or None in flow.path_orders or self.lost_path_reference(loc, flow):
            raise _TaskOrderUnknown()
        dimensions, spec = _array_dimensions(loc.root_spec)
        depth = len(dimensions)
        if len(loc.parts) <= depth:
            raise _TaskOrderUnknown()
        path = replace(loc, parts=loc.parts[:depth], spec=spec, path_slot=None, retains_path_record=False)
        shared = self.shared_named_storage()
        if (path.key in shared.paths or shared.whole_path_member(path.key)
                or not self.live_path_record(path, loc.parts[depth], flow, False)
                or self.variable_path_storage(loc, flow, False) is not True):
            raise _TaskOrderUnknown()
        return loc

    def remember_task_path_record(self, loc, node, flow, *, archived=None):
        dimensions, path_spec = _array_dimensions(loc.root_spec)
        depth = len(dimensions)
        path = replace(loc, parts=loc.parts[:depth], spec=path_spec)
        record = self.checked_task_selection(self.child(path, *loc.parts[depth], node))
        if self.variable_path_storage(record, flow, False, archived=archived) is not True:
            raise _TaskOrderUnknown()
        # Keep the shape proof after replacement or removal from the list.
        flow.record_storage[record.key] = True
        if len(flow.record_storage) > MAX_FACTS:
            raise _Limit('Analysis storage limit reached')

    def retain_task_path_record(self, loc, node, flow):
        self.remember_task_path_record(loc, node, flow)
        return replace(loc, path_slot=None, retains_path_record=True)

    def next_task_path_service(self, blocks, flow, scope, pending, *, rules, stop_depth):
        self.tick()
        node, operands = pending.node, pending.values
        index = len(operands)
        integer_input = ('i', 'INTEGER')
        captured_bound = (index > 0 and pending.signature[index - 1] == integer_input
                          and operands[-1].constant is UNKNOWN)
        next_bound = index < len(pending.signature) and pending.signature[index] == integer_input
        if ((captured_bound or next_bound) and self.checked_child_segment and rules is not None
                and self.resumable_task_path(blocks[:-1])):
            if captured_bound:
                return self.run_task_captured_index_cases(blocks, flow, rules, pending, stop_depth=stop_depth)
            cases = self.checked_task_index_values(node['args'][index], flow)
            if cases:
                return self.run_task_index_value_cases(blocks, flow, rules, pending, cases, stop_depth=stop_depth)
        if index < len(pending.signature):
            operand = node['args'][index]
            passing, kind = pending.signature[index]
            if (passing, kind) == ('i', 'PATH'):
                if self.selects_routine_result(operand):
                    self.start_task_collection_value(blocks, flow, scope, operand, pending)
                else:
                    self.start_task_selection(blocks, flow, operand, pending)
            elif kind == 'PATH_NODE':
                value = self.task_data_operand(operand, flow, scope, blocks, pending)
                if value is not None:
                    self.consume_task_value(blocks, flow, pending, value)
            else:
                self.capture_task_service_operand(blocks, flow, scope, pending, operand, passing)
            return
        blocks.pop()
        with self.capture_task_path_operands(blocks):
            if node['value'] == 'COPY_PATH':
                source, first, last, target, status, *flags = operands
                if type(first.constant) is not int or type(last.constant) is not int:
                    raise _TaskOrderUnknown()
                convert = flags[0].constant if flags else False
                self.check_record_capture_path_outputs(target, status)
                arguments = (source, first.constant, last.constant, target, status, convert)
                self.apply_path_copy(node, arguments, pending.source_generation, flow, False, staged=True)
            else:
                by_role = dict(zip(pending.signature, operands, strict=True))
                bound = by_role.get(('i', 'INTEGER'))
                flag = by_role.get(('i', 'BOOLEAN'))
                target, status = by_role['r', 'PATH'], by_role['o', 'INTEGER']
                convert = flag.constant if flag is not None else None
                self.check_record_capture_path_outputs(target, status)
                self.apply_path_edit(
                    node, target, bound.constant if bound is not None else None,
                    by_role.get(('i', 'PATH_NODE')), status, convert, flow, False,
                )
        if flow.opaque or flow.stopped:
            raise _TaskOrderUnknown()

    def check_record_capture_path_outputs(self, target, status):
        if self.private_record_owners is not None:
            self.check_record_capture_write(target)
            self.check_record_capture_write(status)

    def capture_task_read_leaves(self, blocks, records, flow, *, record_field=None):
        leaves = []
        line = blocks[-1].node.get('line')
        for loc in records:
            if (loc is None or not task_data_storage(loc.spec)
                    or self.variable_path_storage(loc, flow, False) is not True):
                raise _TaskOrderUnknown()
            self.retain_selected_path_storage(loc, flow, False)
            if loc.spec[0] not in SCALARS:
                self.task_data_schema(loc.spec, max_leaves=MAX_PATH_IO_FIELDS - len(leaves))
            selected = self.leaves(loc)
            if not selected or any(self.variable_path_storage(leaf, flow, False) is not True for leaf in selected):
                raise _TaskOrderUnknown()
            try:
                with rt._numeric_scope('pythonic'):
                    targets = self.task_read_targets(loc, line, record_field)
            except rt.KarelRuntimeError:
                raise _TaskOrderUnknown() from None
            if len(selected) != len(targets) or any(
                tuple_spec(leaf.spec) != target.spec for leaf, target in zip(selected, targets)
            ):
                raise _TaskOrderUnknown()
            leaves.extend(_TaskReadField(leaf, target) for leaf, target in zip(selected, targets))
        if not 1 <= len(leaves) <= MAX_PATH_IO_FIELDS:
            raise _TaskOrderUnknown()
        blocks[-1] = replace(blocks[-1], leaves=tuple(leaves))

    def capture_task_read_choices(self, blocks, cells, flow):
        loc, *alternatives = cells
        if not task_data_storage(loc.root_spec):
            raise _TaskOrderUnknown()
        # All candidates share a layout, so decode one instance of its fields.
        self.capture_task_read_leaves(blocks, (loc,), flow)
        if not alternatives:
            return
        read = blocks[-1]
        other_leaves = [self.leaves(candidate) for candidate in alternatives]
        if any(leaves is None or len(leaves) != len(read.leaves) for leaves in other_leaves):
            raise _TaskOrderUnknown()
        fields = tuple(replace(field, alternatives=tuple(locations), choice_operand=read.index)
                       for field, *locations in zip(read.leaves, *other_leaves, strict=True))
        blocks[-1] = replace(read, leaves=fields)

    def run_task_resource_read_choices(self, blocks, flow, scope, selection, cells, operands):
        # Collection layout can change the width of the entire transfer.
        # Keep earlier operands and decode the rest of the READ once per choice.
        depth = 2 if isinstance(selection.consumer, _TaskPathRead) else 1
        read_frames = tuple(blocks[-depth:])
        del blocks[-depth:]

        def arms():
            for cell, branch in self.task_index_choice_flows(cells, operands, flow):
                selected = replace(selection, location=cell, selectors=(), indices=())
                yield (*read_frames, selected), branch, set()

        self.run_task_branches(blocks, flow, scope, arms())

    def task_read_targets(self, loc, line, record_field):
        spec = tuple_spec(loc.spec)
        if record_field is not None:
            parent, name = record_field
            return [rt.field_reference(rt.Structure((parent,)), name, line)]
        target = rt.Reference(spec, {'value': rt.initial_value(spec)}, 'value')
        if spec[0] in SCALARS:
            return [target]
        return [field for field, _ in rt.capture_aggregate_read_target(target, (), line)]

    def finish_task_read(self, read, flow):
        outputs = flow.task_file_outputs
        if outputs is None:
            raise _TaskOrderUnknown()
        queue_groups = self.validate_task_read_fields(read, flow)
        backend = getattr(self.saved_bindings, 'memory_files', None)
        # Queue captures were checked against the abstract binding above. The decoder
        # only needs an ordinary INTEGER field for each entry.
        targets = [field.target if isinstance(field, _TaskReadField) else rt.Reference(rt.INTEGER, {}, 'value')
                   for field, _ in read.fields]
        formats = [controls for _, controls in read.fields]
        self.tick(len(read.plan.line_breaks))
        line_breaks = expand_read_breaks(read.plan.line_breaks, read.field_offsets)
        try:
            with rt._numeric_scope('pythonic'):
                prepared = outputs.read(read.file_key, backend, targets, formats, line_breaks,
                                        read.node.get('line'), tick=self.tick)
        except (rt.KarelRuntimeError, UnicodeError):
            raise _TaskOrderUnknown() from None
        if prepared is None:
            raise _TaskOrderUnknown()
        flow.task_file_outputs, values, saved_origins = prepared
        depends_on_saved = bool(saved_origins)
        for name in saved_origins:
            self.context('files', name)
        for key, (snapshot, offset) in queue_groups.items():
            entries = tuple(
                (entry_id, UNKNOWN if depends_on_saved else values[offset + index].constant)
                for index, (entry_id, _) in enumerate(snapshot.entries)
            )
            # READ updates the logical entries and releases the buffer binding.
            flow.task_queues[key] = replace(snapshot, entries=entries, buffer=None)
        self.publish_task_read_fields(read, values, flow, depends_on_saved)

    def publish_task_read_fields(self, read, values, flow, depends_on_saved):
        fields = []
        for (field, _), fact in zip(read.fields, values):
            if isinstance(field, _TaskReadField):
                # Bytes from saved input remain editable even after an overwrite.
                if depends_on_saved:
                    fact = replace(fact, constant=UNKNOWN, scalar_choices=(), integer_bounds=None, real_bounds=None)
                fields.append((field, replace(fact, spec=field.spec)))
        for operand, members in groupby(fields, key=lambda pair: pair[0].choice_operand):
            if operand is None:
                for field, fact in members:
                    self.write(field.location, fact, flow, read.node)
                continue
            choices, facts = zip(*members)
            branches = []
            for locations in zip(*((field.location, *field.alternatives) for field in choices), strict=True):
                branch = flow.copy()
                for loc, fact in zip(locations, facts, strict=True):
                    self.write(loc, fact, branch, read.node)
                branches.append(branch)
            flow.take(_merge(branches))

    def validate_task_read_fields(self, read, flow):
        groups = {}
        for offset, (field, _) in enumerate(read.fields):
            if isinstance(field, _TaskReadField):
                if any(self.variable_path_storage(loc, flow, False) is not True
                       for loc in (field.location, *field.alternatives)):
                    raise _TaskOrderUnknown()
            elif field.index == 0:
                key, snapshot = field.location.key, field.snapshot
                live = flow.task_queues.get(key)
                self.tick(len(snapshot.entries))
                # Equality of unknown values cannot prove that an intervening
                # operation preserved the runtime capture.
                if (key in groups or live != snapshot
                        or live is not snapshot and any(value is UNKNOWN for _, value in snapshot.entries)):
                    raise _TaskOrderUnknown()
                groups[key] = snapshot, offset
        return groups

    def next_task_write_item(self, blocks, flow, scope, write):
        self.tick()
        outputs, output = flow.task_file_outputs, None
        if write.file_key is not None:
            if outputs is None:
                raise _TaskOrderUnknown()
            output = outputs.descriptor(write.file_key)
            if output is None:
                raise _TaskOrderUnknown()
        items = write.items
        if write.index == len(items):
            if not 1 <= write.rendered_pieces <= 1024:
                raise _TaskOrderUnknown()
            if output is not None:
                self.tick(len(outputs.handles) + len(outputs.sizes))
                backend = getattr(self.saved_bindings, 'memory_files', None)
                try:
                    updated = outputs.write(write.file_key, backend, write.file_pieces, write.node.get('line'),
                                            tick=self.tick)
                except rt.KarelRuntimeError:
                    raise _TaskOrderUnknown() from None
                if updated is None:
                    raise _TaskOrderUnknown()
                flow.task_file_outputs = updated
            elif write.rendered_length > 254:
                raise _TaskOrderUnknown()
            blocks.pop()
            return

        item = items[write.index]
        if item.line_break:
            pieces = ('\n',)
        else:
            kind, collection = item.capture.data_type, item.capture.collection
            aggregate = kind in TASK_DATA_AGGREGATES or collection is not None
            if not aggregate and kind not in ('INTEGER', 'REAL', 'BYTE', 'SHORT', 'BOOLEAN', 'STRING'):
                raise _TaskOrderUnknown()
            operands = item.operands
            if aggregate and write.aggregate is None:
                if collection is not None:
                    self.start_task_collection_write(blocks, flow, scope, item)
                else:
                    value = self.task_data_operand(operands[0], flow, scope, blocks, write)
                    if value is not None:
                        self.consume_task_value(blocks, flow, write, value)
                return
            index = len(write.values) + int(aggregate)
            if index < len(operands):
                value = self.task_operand(operands[index], flow, scope, blocks, write)
                if value is not None:
                    self.consume_task_value(blocks, flow, write, value)
                return

            pieces = self.render_task_write_item(item, write, output)
        count = write.rendered_pieces + len(pieces)
        length = write.rendered_length + sum(map(len, pieces))
        # Validate the expanded batch after its last item. An oversized batch
        # still evaluates every later item without retaining more output bytes.
        retained = (*write.file_pieces, *pieces) if output is not None and count <= 1024 else ()
        blocks[-1] = replace(write, index=write.index + 1, values=(), aggregate=None,
                             rendered_pieces=count, rendered_length=length, file_pieces=retained)

    def next_task_service_call(self, blocks, flow, rules, scope, pending):
        self.tick()
        call, actuals = pending.call, pending.actuals
        named_file = call['value'] in NAMED_FILE_SIGNATURES
        named_variable = call['value'] in NAMED_VARIABLE_CALLS
        index = len(actuals)
        if index == len(pending.signature):
            blocks.pop()
            if named_file:
                return self.apply_task_named_file(blocks, flow, rules, call, actuals)
            if named_variable:
                self.apply_task_variable_transfer(call, actuals, flow)
                return
            count = pending.bank_inputs
            if count is None:
                self.apply_task_queue_call(call, actuals, flow)
            else:
                self.apply_bank_call(call, actuals[:count], actuals[count:], flow, False)
                if flow.opaque or flow.stopped:
                    raise _TaskOrderUnknown()
            return
        operand = call['args'][index]
        passing, kind = pending.signature[index]
        if pending.captures_variable_source:
            self.capture_task_variable_source(blocks, flow, scope, pending, operand)
        elif kind == 'FILE':
            alias = scope.predefined_file_alias(operand)
            if alias is None:
                self.start_task_selection(blocks, flow, operand, pending)
            else:
                flow.task_file_outputs = self.capture_task_file(flow, alias, operand)
                self.consume_task_value(blocks, flow, pending, alias)
        else:
            if passing != 'i' and pending.bank_inputs is None and not (named_file or named_variable):
                schema = scope.reference_schema(operand, staged=True)
                expected = 'ARRAY' if kind == 'INT_ARRAY' else kind
                if not schema or schema[0] != expected:
                    raise _TaskOrderUnknown()
            self.capture_task_service_operand(blocks, flow, scope, pending, operand, passing)

    def capture_task_service_operand(self, blocks, flow, scope, pending, operand, passing):
        if passing != 'i':
            self.start_task_selection(blocks, flow, operand, pending)
            return
        value = self.task_operand(operand, flow, scope, blocks, pending)
        if value is not None:
            self.consume_task_value(blocks, flow, pending, value)

    def capture_task_variable_source(self, blocks, flow, scope, pending, operand):
        reference = operand
        while reference['kind'] == 'group':
            reference = reference['args'][0]
        if scope.reference_schema(reference, staged=True) is not None:
            self.start_task_selection(blocks, flow, reference, pending)
            return
        if (scope.path_routine_call(reference) is not None or scope.queue_routine_call(reference) is not None
                or scope.data_routine_call(operand) is not None
                or reference['kind'] in ('index', 'field') and self.selects_routine_result(reference)):
            value = self.task_data_operand(operand, flow, scope, blocks, pending)
            if value is not None:
                self.consume_task_value(blocks, flow, pending, value)
            return
        self.capture_task_service_operand(blocks, flow, scope, pending, operand, 'i')

    def apply_task_variable_transfer(self, call, actuals, flow):
        entry, owner, path, operand, status = actuals
        getting = call['value'] == 'GET_VAR'
        self.apply_captured_variable_transfer(
            call, flow, False, owner=owner, path=path, entry=entry, status=status, staged=True,
            target=operand if getting else None, target_storage=True if getting else None,
            source=None if getting else operand,
        )

    def task_queue_array_capacity(self, loc):
        shape, member = _array_dimensions(loc.spec)
        if len(shape) != 1 or type(shape[0]) is not int or not 1 <= shape[0] <= MAX_FACTS or member != ['INTEGER']:
            raise _TaskOrderUnknown()
        return shape[0]

    def write_task_array_prefix(self, loc, values, flow, node):
        self.tick(len(values))
        for index, value in enumerate(values, 1):
            cell = self.child(loc, 'index', index, node)
            self.write(cell, _Value(value, spec=cell.spec), flow, node)

    @staticmethod
    def editable_queue_integer(value):
        return (value.constant is UNKNOWN and value.complete and not value.uninitialized
                and value.spec and value.spec[0] in INTEGRAL_TYPES)

    def task_queue_payload(self, value, line):
        return UNKNOWN if self.editable_queue_integer(value) else rt.integer(value.constant, line)

    def task_queue_edit_cases(self, name, operands, entries, capacity, line):
        payload = ()
        if name in QUEUE_VALUE_EDITS:
            value, *operands = operands
            payload = (self.task_queue_payload(value, line),)
        if not operands:
            return (payload,)

        selector, = operands
        choices = scalar_options(selector)
        if not choices and self.editable_queue_integer(selector):
            # Zero is the common miss case for edits. A full insert and an
            # edit on an empty queue do not depend on the selected ID.
            bounds = integer_value_bounds(selector)
            if bounds is None:
                raise _TaskOrderUnknown()
            lower, upper = bounds
            if not entries or (name == 'INSERT_QUEUE' and len(entries) == capacity):
                choices = (0,)
            elif lower == upper:
                choices = (lower,)
            else:
                self.tick(len(entries))
                if all(not lower <= entry <= upper for entry, _ in entries):
                    choices = (0,)
        if not choices:
            raise _TaskOrderUnknown()
        return tuple((*payload, rt.integer(choice, line)) for choice in choices)

    def task_queue_copy_options(self, value, line):
        choices = scalar_options(value)
        if not choices:
            bounds = integer_value_bounds(value)
            if bounds is not None and bounds[0] >= 0:
                return range(bounds[0], bounds[1] + 1)
        controls = sorted(rt.integer(item, line) for item in choices or (value.constant,))
        if controls[0] < 0:
            raise _TaskOrderUnknown()
        return controls

    def task_queue_edit_plans(self, name, actuals, previous, capacity, line):
        offset = QUEUE_EDIT_INPUTS[name]
        cases = self.task_queue_edit_cases(name, actuals[:offset], previous.entries, capacity, line)
        outputs = actuals[offset + 2:]
        if any(loc.spec != ['INTEGER'] for loc in outputs):
            raise _TaskOrderUnknown()

        plans = []
        for inputs in cases:
            remaining, next_id, writes = plan_queue_edit(
                name, previous.entries, previous.sequence, capacity, inputs, line, editable_payload=UNKNOWN,
            )
            self.tick(1 + len(remaining))
            checked = tuple((entry, value if value is UNKNOWN else rt.checked(rt.INTEGER, value, line))
                            for entry, value in remaining)
            prepared = tuple((outputs[index], value if value is UNKNOWN else rt.checked(rt.INTEGER, value, line))
                             for index, value in writes)
            plans.append(_TaskQueueEdit(checked, next_id, prepared))
        return plans

    def apply_task_queue_copy(self, node, actuals, previous, capacity, flow):
        queue, buffer, selector, skip, target, count, status = actuals
        if count.spec != ['INTEGER'] or status.spec != ['INTEGER']:
            raise _TaskOrderUnknown()
        line = node.get('line')
        output_capacity = self.task_queue_array_capacity(target)
        selectors = self.task_queue_copy_options(selector, line)
        skips = self.task_queue_copy_options(skip, line)
        entries = previous.entries
        selector_cases = copy_control_count(selectors)
        if isinstance(selectors, range):
            selector_cases = min(selector_cases, len(entries) + 1)
        skip_cases = 1 if isinstance(skips, range) else len(skips)
        self.tick(len(entries) + selector_cases * skip_cases)
        cases = copy_queue_cases(entries, selectors, skips)
        values = [item if item is UNKNOWN else rt.checked(rt.INTEGER, item, line) for _, item in entries]
        summary = None
        if len(cases) > MAX_SERVICE_CASES:
            self.tick(len(values) + len(cases))
            summary = summarize_queue_copies(values, cases, output_capacity)

        # The source ARRAY gets the same checked contents on every outcome.
        self.write_task_array_prefix(buffer, values + [0] * (capacity - len(values)), flow, node)
        flow.task_queues[queue.key] = replace(previous, buffer=buffer.key)
        if summary is not None:
            self.publish_task_queue_copy_summary(node, target, count, status, summary, flow)
            return

        def publish(controls, branch):
            copied, code = plan_queue_copy(entries, *controls, output_capacity)
            self.write_task_array_prefix(target, copied, branch, node)
            self.write(count, _Value(len(copied), spec=count.spec), branch, node)
            self.write(status, _Value(code, spec=status.spec), branch, node)

        if len(cases) == 1:
            publish(cases[0], flow)
        else:
            self.apply_service_cases(flow, cases, publish)

    def publish_task_queue_copy_summary(self, node, target, count, status, summary, flow):
        shortest, longest = summary.counts[0], summary.counts[-1]

        def publish(length, branch):
            self.write_task_array_prefix(target, summary.values[:length], branch, node)

        if shortest == longest:
            publish(longest, flow)
            length = _Value(shortest, spec=count.spec)
        else:
            # Joining the shortest and longest lengths distinguishes cells
            # that are always written from cells that may retain earlier data.
            self.apply_service_cases(flow, (shortest, longest), publish)
            choices = merge_scalar_choices((item,) for item in summary.counts)
            length = _Value(spec=count.spec, scalar_choices=choices)
        code = (_Value(spec=status.spec, scalar_choices=(QUEUE_OK, QUEUE_ENTRY_NOT_FOUND))
                if summary.may_miss else _Value(QUEUE_OK, spec=status.spec))
        self.write(count, length, flow, node)
        self.write(status, code, flow, node)

    def task_queue_join(self, previous, plans, buffer):
        first = plans[0]
        entries = first.entries
        if len(plans) > 1:
            ids = tuple(entry for entry, _ in entries)
            if any(plan.sequence != first.sequence or tuple(entry for entry, _ in plan.entries) != ids
                   for plan in plans[1:]):
                raise _TaskOrderUnknown()
            merged = []
            for first_entry, *alternatives in zip(*(plan.entries for plan in plans)):
                entry, value = first_entry
                if any(other[1] != value for other in alternatives):
                    value = UNKNOWN
                merged.append((entry, value))
            entries = tuple(merged)
        return replace(previous, entries=entries, sequence=first.sequence, buffer=buffer.key)

    def apply_task_queue_editable_modify(self, node, actuals, previous, capacity, flow):
        payload, selector, queue, buffer, status = actuals
        if status.spec != ['INTEGER']:
            raise _TaskOrderUnknown()
        line = node.get('line')
        bounds = integer_value_bounds(selector)
        if bounds is None:
            raise _TaskOrderUnknown()
        lower, upper = bounds
        self.tick(len(previous.entries) + capacity)
        value = self.task_queue_payload(payload, line)
        matches = sum(lower <= entry <= upper for entry, _ in previous.entries)
        can_miss = matches < upper - lower + 1
        if matches and value is not UNKNOWN:
            value = rt.checked(rt.INTEGER, value, line)

        replacement = _Value(value, spec=['INTEGER'])
        entries, backing = [], []
        for entry, old in previous.entries:
            if old is not UNKNOWN:
                old = rt.checked(rt.INTEGER, old, line)
            fact = _Value(old, spec=['INTEGER'])
            if lower <= entry <= upper:
                fact = _merged_value([fact, replacement]) if can_miss or matches > 1 else replacement
            entries.append((entry, fact.constant))
            backing.append(fact)
        backing.extend([_Value(0, spec=['INTEGER'])] * (capacity - len(backing)))
        if matches and can_miss:
            result = _Value(spec=status.spec, scalar_choices=(QUEUE_OK, QUEUE_ENTRY_NOT_FOUND))
        else:
            result = _Value(QUEUE_OK if matches else QUEUE_ENTRY_NOT_FOUND, spec=status.spec)

        for index, fact in enumerate(backing, 1):
            self.write(self.child(buffer, 'index', index, node), fact, flow, node)
        self.write(status, result, flow, node)
        flow.task_queues[queue.key] = replace(previous, entries=tuple(entries), buffer=buffer.key)

    def apply_task_queue_call(self, node, actuals, flow):
        name = node['value']
        offset = QUEUE_EDIT_INPUTS.get(name, 0)
        queue = actuals[offset]
        if flow.opaque or flow.stopped or queue.spec != ['QUEUE_TYPE']:
            raise _TaskOrderUnknown()
        if self.private_record_owners is not None and (
                name != 'INIT_QUEUE' or queue.kind != 'local' or queue.owner not in self.private_record_owners):
            raise _TaskOrderUnknown()
        if name == 'INIT_QUEUE':
            self.serial += 1
            flow.task_queues[queue.key] = _TaskQueue(self.serial)
            return

        locations = [loc for loc in actuals if isinstance(loc, _Location)]
        if self.service_outputs_overlap(locations):
            raise _TaskOrderUnknown()
        buffer = actuals[offset + 1]
        capacity = self.task_queue_array_capacity(buffer)
        previous = self.task_queue_state(queue, flow)
        if previous.buffer not in (None, buffer.key) or len(previous.entries) > capacity:
            raise _TaskOrderUnknown()

        try:
            with rt._numeric_scope('pythonic'):
                if name == 'COPY_QUEUE':
                    self.apply_task_queue_copy(node, actuals, previous, capacity, flow)
                    return
                if (name == 'MODIFY_QUEUE' and self.editable_queue_integer(actuals[1])
                        and not scalar_options(actuals[1])):
                    self.apply_task_queue_editable_modify(node, actuals, previous, capacity, flow)
                    return
                plans = self.task_queue_edit_plans(name, actuals, previous, capacity, node.get('line'))
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        joined = self.task_queue_join(previous, plans, buffer)

        def publish(plan, branch):
            values = [value for _, value in plan.entries]
            self.write_task_array_prefix(buffer, values + [0] * (capacity - len(values)), branch, node)
            for loc, value in plan.writes:
                self.write(loc, _Value(value, spec=loc.spec), branch, node)
            branch.task_queues[queue.key] = joined

        if len(plans) == 1:
            publish(plans[0], flow)
        else:
            self.apply_service_cases(flow, plans, publish)

    def task_path_transfer_operands(self, scope, operand, *, path_selected, legacy_indexed=True):
        if path_selected is False:
            return operand, ()
        while operand['kind'] == 'group':
            operand = operand['args'][0]
        receiver, bounds = operand, ()
        if operand['kind'] == 'path_io_range':
            receiver, *bounds = operand['args']
        elif (path_selected or legacy_indexed) and operand['kind'] == 'index':
            root, *indices = operand['args']
            if path_selected is None:
                shape, terminal = _array_dimensions(scope.reference_schema(root, staged=True))
                if not (terminal and terminal[0] == 'PATH' and terminal[2] is not None
                        and len(indices) == len(shape) + 1):
                    return receiver, bounds
            if indices:
                # A single dynamic PATH index may select the header. The emitter
                # captures the PATH receiver before evaluating that final index.
                bounds = (indices[-1],)
                receiver = dict(operand, args=[root, *indices[:-1]]) if len(indices) > 1 else root
        return receiver, tuple(bounds)

    def start_task_collection_write(self, blocks, flow, scope, item):
        operand = item.operands[0]
        schema = item.capture.collection
        receiver, bounds = self.task_path_transfer_operands(
            scope, operand, path_selected=item.capture.path_selected, legacy_indexed=schema[0] == 'PATH')
        pending = _TaskCollectionWrite(operand, schema, bounds)
        blocks.append(pending)
        if self.selects_routine_result(receiver):
            self.start_task_collection_value(blocks, flow, scope, receiver, pending)
        else:
            self.start_task_selection(blocks, flow, receiver, pending)

    def finish_task_collection_write(self, blocks, flow, pending, bounds):
        spec = tuple_spec(pending.schema)
        operand, location = pending.operand, pending.location
        write = blocks[-2]
        allow_editable = write.file_key is not None
        fields = []
        try:
            with rt._numeric_scope('pythonic'):
                if rt.queue_io_type(spec):
                    queues = ((queue for _, queue in pending.snapshot.cells) if pending.snapshot is not None
                              else (queue for _, queue in self.task_queue_cells(location, operand, flow)))
                    self.collect_task_queue_fields(queues, fields, allow_editable=allow_editable)
                elif pending.snapshot is not None:
                    for value in self.task_path_result_records(pending, bounds):
                        self.collect_task_path_write_fields(value, operand, fields, allow_editable=allow_editable)
                else:
                    records, archived = self.task_collection_path_records(pending, flow, bounds)
                    for loc in records:
                        if loc is None or self.variable_path_storage(loc, flow, False, archived=archived) is not True:
                            raise _TaskOrderUnknown()
                        self.retain_selected_path_storage(loc, flow, False)
                        value = self.read(loc, operand, flow, not self.checked_entry_segment)
                        self.collect_task_path_write_fields(value, operand, fields, allow_editable=allow_editable)
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        if flow.opaque or flow.stopped:
            raise _TaskOrderUnknown()
        blocks.pop()
        blocks[-1] = replace(write, aggregate=self.task_write_capture(spec, fields))

    def collect_task_path_write_fields(self, value, node, fields, *, allow_editable):
        schema = self.task_data_schema(value.spec, max_leaves=1024 - len(fields))
        fields.extend(self.capture_task_write_fields(value, schema, node.get('line'), allow_editable=allow_editable))

    def task_path_result_records(self, pending, bounds):
        value = pending.snapshot
        if not bounds:
            if value.path_records is not None:
                return value.path_records
            return tuple(record for cell in value.facts.values() for record in cell.path_records)
        if value.spec[0] != 'PATH' or any(type(bound) is not int for bound in bounds):
            raise _TaskOrderUnknown()
        has_header = value.spec[2] is not None
        count = len(value.path_records) - has_header
        first, *tail = bounds
        indexes = self.path_range_indexes(value.spec, count, first, tail[0] if tail else None, pending.operand)
        if indexes is None:
            raise _TaskOrderUnknown()
        return tuple(value.path_records[index if has_header else index - 1] for index in indexes)

    def task_collection_path_records(self, pending, flow, bounds):
        location, node = pending.location, pending.operand
        if not bounds:
            records = self.path_transfer_records(location, node, flow, False)
            if records is None:
                raise _TaskOrderUnknown()
            return records, None
        archived = None
        if pending.generation != self.path_descriptor_generation(location, flow):
            archived = self.retired_path_order(location, pending.generation, flow, False)
            if archived is None:
                raise _TaskOrderUnknown()
        return self.task_path_range_records(location, node, bounds, flow, archived=archived), archived

    def task_path_range_records(self, location, node, bounds, flow, *, archived=None):
        if any(type(value) is not int for value in bounds):
            raise _TaskOrderUnknown()
        first, *tail = bounds
        last = tail[0] if tail else None
        count = len(archived.nodes) if archived is not None else self.known_path_count(location, flow, False)
        indexes = self.path_range_indexes(location.spec, count, first, last, node)
        if indexes is None:
            raise _TaskOrderUnknown()
        if archived is not None:
            return [self.retired_path_child(location, index, node, flow, archived) for index in indexes]
        return [self.index_child(location, index, node, flow) for index in indexes]

    def task_queue_state(self, loc, flow, *, allow_uninitialized=False):
        if loc.key in flow.task_queues:
            queue = flow.task_queues[loc.key]
            if isinstance(queue, _TaskQueue) or queue is None and allow_uninitialized:
                return queue
            raise _TaskOrderUnknown()
        load = getattr(self.saved_bindings, 'queue_topology', None)
        linked_entry = self.checked_entry_segment and len(self.task_roots) == 1 and loc.owner in self.linked_plans
        if linked_entry and loc.key in self.entry_initial_queues:
            queue = self.entry_initial_queues[loc.key]
            flow.task_queues[loc.key] = queue
            return queue
        if loc.kind == 'local':
            topology = None
        elif loc.kind == 'variable' and load is not None and (
                loc.owner == self.task_roots[-1] or linked_entry or self.shared_task_queue(loc, flow)):
            topology = load(loc.owner, loc.root, loc.root_spec, loc.parts, tick=self.tick)
            if topology is not None:
                self.binding_storage[loc.owner, loc.root] = loc.root_spec
        else:
            raise _TaskOrderUnknown()
        if topology is None or not topology[0]:
            if allow_uninitialized:
                return None
            raise _TaskOrderUnknown()
        _, sequence, entry_ids = topology
        self.serial += 1
        queue = _TaskQueue(self.serial, tuple((entry_id, UNKNOWN) for entry_id in entry_ids), sequence)
        if linked_entry:
            self.entry_initial_queues[loc.key] = queue
        flow.task_queues[loc.key] = queue
        return queue

    def shared_task_queue(self, loc, flow):
        return (not (flow.opaque or flow.task_order_unknown) and self.track_tasks
                and (self.checked_child_segment or loc.owner in flow.requested_tasks)
                and loc.key in self.shared_named_storage().queues)

    def task_queue_uninit_value(self, loc, flow, *, load_storage=False):
        queue = flow.task_queues.get(loc.key, UNKNOWN)
        if queue is UNKNOWN and load_storage:
            queue = self.task_queue_state(loc, flow, allow_uninitialized=True)
        return _queue_uninit_value(queue)

    def task_queue_cells(self, loc, node, flow, *, allow_uninitialized=False, allow_joined=False):
        self.tick()
        if loc is None:
            raise _TaskOrderUnknown()
        if loc.spec[0] == 'ARRAY':
            size = loc.spec[1][0] if type(loc.spec[1]) is list else loc.spec[1]
            if type(size) is not int or not 1 <= size <= MAX_FACTS:
                raise _TaskOrderUnknown()
            for index in range(1, size + 1):
                yield from self.task_queue_cells(self.child(loc, 'index', index, node), node, flow,
                                                 allow_uninitialized=allow_uninitialized, allow_joined=allow_joined)
        else:
            if (loc.spec != ['QUEUE_TYPE'] or self.private_record_owners is not None
                    and self.shared_named_storage().shares_cell(loc.key)):
                raise _TaskOrderUnknown()
            queue = flow.task_queues.get(loc.key)
            if not allow_joined or not isinstance(queue, _JoinedQueue):
                queue = self.task_queue_state(loc, flow, allow_uninitialized=allow_uninitialized)
            self.tick(_task_queue_entry_bound(queue))
            yield loc, queue

    def collect_task_queue_fields(self, queues, fields, *, allow_editable):
        for queue in queues:
            if (not isinstance(queue, _TaskQueue) or len(fields) + len(queue.entries) > 1024
                    or not allow_editable and any(value is UNKNOWN for _, value in queue.entries)):
                raise _TaskOrderUnknown()
            fields.extend((('INTEGER',), value) for _, value in queue.entries)

    def capture_task_queue_read(self, loc, node, flow):
        fields = []
        for cell, queue in self.task_queue_cells(loc, node, flow):
            if len(fields) + len(queue.entries) > 1024:
                raise _TaskOrderUnknown()
            fields.extend(_TaskQueueField(cell, queue, index) for index in range(len(queue.entries)))
        if not fields:
            raise _TaskOrderUnknown()
        return tuple(fields)

    def capture_named_queue(self, loc, node, flow):
        owner = self.collection_prefix_owner(loc) if loc.spec[0] == 'ARRAY' else loc
        if owner.spec[0] == 'ARRAY':
            try:
                collection_array_cost(tuple_spec(owner.spec))
            except ValueError:
                raise _TaskOrderUnknown() from None
        captured = self.capture_task_queue_value(owner, node, flow)
        if owner is loc:
            return captured
        # Validate the whole bank, then rebase only the selected queue cells.
        prefix = loc.parts[len(owner.parts):]
        depth = len(prefix)
        self.tick(len(captured.cells))
        cells = tuple((parts[depth:], queue) for parts, queue in captured.cells if parts[:depth] == prefix)
        if not cells:
            raise _TaskOrderUnknown()
        return _TaskQueueValue(loc.spec, cells)

    def capture_task_queue_value(self, loc, node, flow):
        source = tuple_spec(loc.spec)
        if not queue_task_storage(loc.spec):
            raise _TaskOrderUnknown()
        cells, units = [], 0
        for cell, queue in self.task_queue_cells(loc, node, flow, allow_uninitialized=True, allow_joined=True):
            if isinstance(queue, _TaskQueue) and queue.buffer is not None:
                queue = replace(queue, buffer=None)
            cells.append((cell.parts[len(loc.parts):], queue))
            units += 1 + 2 * _task_queue_entry_bound(queue)
            if source[0] == 'ARRAY' and units > MAX_FACTS:
                raise _TaskOrderUnknown()
        return _TaskQueueValue(loc.spec, tuple(cells))

    def checked_task_queue_value(self, expected, value):
        if isinstance(value, _TaskQueueValue) and queue_task_storage(expected):
            if expected == value.spec or rt.collection_array_source_accepts(tuple_spec(expected), tuple_spec(value.spec)):
                return value
        raise _TaskOrderUnknown()

    def publish_task_queue_value(self, loc, value, flow):
        self.serial += 1
        self.tick(len(value.cells))
        for parts, queue in value.cells:
            key = (*loc.key[:3], loc.parts + parts)
            # Replacement changes the entry-list identity, including for an
            # equal or uninitialized value. The old buffer stays separate.
            if isinstance(queue, _JoinedQueue):
                flow.task_queues[key] = replace(queue, generation=self.serial)
            else:
                flow.task_queues[key] = None if queue is None else _TaskQueue(self.serial, queue.entries, queue.sequence)

    def capture_task_path_value(self, loc, node, flow):
        source = tuple_spec(loc.spec)
        if source[0] == 'PATH':
            count = self.known_path_count(loc, flow, False)
            if count is not None and self.path_snapshot_fits(source, count):
                records = self.capture_path_copy(loc, range(1, count + 1), node, flow, False, require_storage=True)
                if records is not None:
                    return _Value(complete=all(record.complete for record in records), spec=loc.spec,
                                  path_records=tuple(records))
        elif _path_array_cell_type(loc.spec):
            value = self.capture_path_array(loc, node, flow, False, require_storage=True)
            if value.facts and all(cell.path_records is not None for cell in value.facts.values()):
                return value
        raise _TaskOrderUnknown()

    def checked_task_path_value(self, expected, value):
        if expected[0] == 'PATH':
            if expected == value.spec and value.path_records is not None:
                return value
        elif (path_task_storage(value.spec) and value.facts
              and all(cell.path_records is not None for cell in value.facts.values())
              and rt.collection_array_source_accepts(tuple_spec(expected), tuple_spec(value.spec))):
            return value
        raise _TaskOrderUnknown()

    def checked_task_path_boundary(self, expected, value, node, flow):
        if self.private_record_owners is not None and path_task_storage(value.spec):
            if expected[0] == 'PATH' and expected != value.spec:
                value = self.convert_path_value(expected, value, node, flow)
            elif (expected[0] == 'ARRAY'
                  and not rt.collection_array_source_accepts(tuple_spec(expected), tuple_spec(value.spec))):
                value = self.convert_path_array_value(expected, value, node, flow)
            if flow.stopped or flow.opaque:
                raise _TaskOrderUnknown()
        return self.checked_task_path_value(expected, value)

    def capture_task_selected_collection(self, loc, node, flow):
        if queue_task_storage(loc.spec):
            return self.capture_task_queue_value(loc, node, flow)
        return self.capture_task_path_value(loc, node, flow)

    def start_task_collection_value(self, blocks, flow, scope, node, consumer):
        call = scope.path_routine_call(node) or scope.queue_routine_call(node)
        if call is not None:
            self.start_task_arguments(blocks, call, consumer)
        elif self.selects_routine_result(node):
            while node['kind'] == 'group':
                node = node['args'][0]
            if node['kind'] == 'wait_sample':
                self.consume_task_value(blocks, flow, consumer, node['value'])
            elif node['kind'] in ('field', 'index'):
                blocks.append(_TaskResultSelection(node, consumer))
            else:
                raise _TaskOrderUnknown()
        else:
            self.start_task_selection(blocks, flow, node, _TaskCollectionValue(consumer))

    def checked_task_path_layout(self, loc, node, flow):
        if loc.spec[0] == 'PATH':
            count = self.known_path_count(loc, flow, False)
            if count is None or not self.path_snapshot_fits(tuple_spec(loc.spec), count):
                raise _TaskOrderUnknown()
            layout = [(loc, count)]
        else:
            layout = self.path_array_layout(loc, node, flow, False)
        if layout is None:
            raise _TaskOrderUnknown()
        for cell, count in layout:
            if count is None:
                raise _TaskOrderUnknown()
            for index in range(0 if cell.spec[2] is not None else 1, count + 1):
                self.tick()
                record = self.index_child(cell, index, node, flow)
                if record is None or self.variable_path_storage(record, flow, False) is not True:
                    raise _TaskOrderUnknown()
        return layout

    def finish_task_path_assignment(self, blocks, flow, loc, selection):
        assignment = selection.consumer
        node, value = assignment.node, selection.assignment
        self.check_record_capture_write(loc)
        if not path_task_storage(loc.spec) or value is None:
            raise _TaskOrderUnknown()
        scalar = loc.spec[0] == 'PATH'
        if scalar:
            if loc.spec != value.spec:
                raise _TaskOrderUnknown()
        elif not rt.collection_array_source_accepts(tuple_spec(loc.spec), tuple_spec(value.spec)):
            raise _TaskOrderUnknown()
        layout = self.checked_task_path_layout(loc, node, flow)
        with self.capture_task_path_operands(blocks):
            if scalar:
                complete_header = loc.spec[2] is not None and value.path_records[0].complete
                history = self.replaced_path_borrows(loc, flow, False, keep_header=True, complete_header=complete_header)
                if history is None:
                    raise _TaskOrderUnknown()
                self.publish_path_records(loc, value.path_records, node, flow,
                                          keep_header=True, history=history, shaped_records=True)
            elif not self.publish_path_array_value(loc, value, node, flow, False, layout=layout, shaped_records=True):
                raise _TaskOrderUnknown()
        if flow.opaque or flow.stopped:
            raise _TaskOrderUnknown()

    def task_data_schema(self, schema, *, max_leaves=MAX_FACTS):
        if not schema or schema[0] not in TASK_DATA_AGGREGATES:
            raise _TaskOrderUnknown()
        spec = tuple_spec(schema)
        try:
            if rt._validate_data_schema(spec) > max_leaves:
                raise _TaskOrderUnknown()
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        return spec

    @staticmethod
    def task_write_capture(spec, fields):
        if any(value is UNKNOWN for _, value in fields):
            return EditableAggregateWrite(tuple(fields))
        return rt._AggregateWriteValue(spec, fields)

    def capture_task_write_fields(self, value, spec, line, *, allow_editable):
        raw = materialized_value(value)
        if raw is not UNKNOWN:
            return rt.capture_aggregate_write(spec, raw, line).fields
        if allow_editable:
            fields = editable_aggregate_fields(value, spec, line, tick=self.tick)
            if fields is not None:
                return fields
        raise _TaskOrderUnknown()

    def capture_task_write_aggregate(self, blocks, write, value):
        item = write.items[write.index]
        spec = self.task_data_schema(value.spec, max_leaves=1024)
        if spec[0] != item.capture.data_type:
            raise _TaskOrderUnknown()
        try:
            with rt._numeric_scope('pythonic'):
                fields = self.capture_task_write_fields(value, spec, item.source.get('line'),
                                                        allow_editable=write.file_key is not None)
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        blocks[-1] = replace(write, aggregate=self.task_write_capture(spec, fields))

    def render_task_write_item(self, item, write, output):
        line = item.source.get('line')
        try:
            with rt._numeric_scope('pythonic'):
                if write.aggregate is not None:
                    if any(slot.constant is UNKNOWN or slot.uninitialized for slot in write.values):
                        raise _TaskOrderUnknown()
                    formats = [slot.constant for slot in write.values]
                    if isinstance(write.aggregate, EditableAggregateWrite):
                        pieces = write.aggregate.render(output, formats, line)
                        if pieces is None:
                            raise _TaskOrderUnknown()
                        return pieces
                    return rt.format_aggregate_write(write.aggregate, formats, line, file=output)
                value, *controls = write.values
                if value.uninitialized or any(slot.constant is UNKNOWN or slot.uninitialized for slot in controls):
                    raise _TaskOrderUnknown()
                kind = item.capture.data_type
                formats = [slot.constant for slot in controls]
                if value.constant is UNKNOWN:
                    if value.complete and output is not None and output.binary:
                        checked = bool(value.spec and value.spec[0] == kind)
                        piece = editable_binary_piece(kind, formats, line, reverse=output.reverse,
                                                      checked=checked, value=value)
                        if piece is not None:
                            return (piece,)
                    raise _TaskOrderUnknown()
                return (rt.optional_file_piece(output, kind, value.constant, formats, line),)
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None

    def task_fixed_select_label(self, node, scope):
        self.tick()
        while node['kind'] == 'group':
            node = node['args'][0]
        literal = self.task_guard_literal(node, scope)
        if literal is not UNKNOWN or node['kind'] not in ('unary', 'binary'):
            return literal
        values = [self.task_fixed_select_label(item, scope) for item in node['args']]
        if any(value is UNKNOWN for value in values):
            return UNKNOWN
        operation = rt.unary if node['kind'] == 'unary' else rt.binary
        try:
            with rt._numeric_scope('pythonic'):
                return operation(node['value'], *values, node.get('line'))
        except rt.KarelRuntimeError:
            return UNKNOWN

    def task_fixed_select(self, node, scope):
        labels = []
        for arm, source in select_case_labels(node):
            value = self.task_fixed_select_label(source, scope)
            if type(value) not in (bool, int, float, str):
                return None
            labels.append((arm, source, value))
        return _TaskFixedSelect(node, scope, tuple(labels))

    @staticmethod
    def task_select_kind(value):
        if not value.complete or value.uninitialized:
            raise _TaskOrderUnknown()
        kind = {bool: 'BOOLEAN', int: 'INTEGER', float: 'REAL', str: 'STRING'}.get(type(value.constant))
        if kind is None:
            kind = value.spec[0] if value.spec else None
        if kind not in ('BOOLEAN', 'STRING', 'REAL', 'NUMERIC', *INTEGRAL_TYPES):
            raise _TaskOrderUnknown()
        return kind

    def task_select_paths(self, node, value, labels, *, excluded_strings, string_capacity=None, string_range=None):
        kind = self.task_select_kind(value)
        category = kind if kind in ('BOOLEAN', 'STRING') else 'NUMERIC'
        known = (value.constant,) if value.constant is not UNKNOWN else scalar_options(value)
        if known:
            choices = tuple(self.checked_select_value(item, category, node) for item in known)
            return select_paths(labels, choices=choices, excluded_strings=excluded_strings)
        if kind == 'BOOLEAN':
            return select_paths(labels, choices=(False, True))
        if kind == 'STRING':
            capacity = self.task_guard_string_capacity(value) if string_capacity is None else string_capacity
            if capacity == 0:
                return select_paths(labels, choices=('',), excluded_strings=excluded_strings)
            return select_paths(labels, string_capacity=capacity, excluded_strings=excluded_strings,
                                string_range=string_range)
        if kind in INTEGRAL_TYPES:
            bounds = integer_value_bounds(value)
            if bounds is None:
                raise _TaskOrderUnknown()
            return select_paths(labels, bounds=bounds, tick=self.tick)
        if kind == 'REAL':
            return select_paths(labels, real_bounds=real_value_bounds(value), tick=self.tick)
        return select_paths(labels)

    def task_guard_value_cases(self, guard, flow, consumer):
        paths = guard_paths(guard, flow, set(), self.task_guard_read, self.tick)
        for value, branch, required in paths:
            yield (_TaskPredicateValue(consumer, _Value(value, spec=['BOOLEAN'])),), branch, required

    def run_task_guard_select(self, blocks, flow, rules, scope, node, guard, *, fixed, call=None):
        if fixed is None:
            labels = ()
            if self.checked_child_segment and call is None:
                labels = tuple((arm, self.task_guard(label, scope)) for arm, label in select_case_labels(node))
            if labels and all(label is not None for _, label in labels):
                # Resolve read-only labels before planning an arm's pause continuation.
                arms = self.task_read_only_boolean_select_arms(node, guard, labels, flow)
            else:
                # Capture each selector value before running labels that may write storage.
                arms = self.task_guard_value_cases(guard, flow, node)
        else:
            labels = [(arm, (self.checked_select_value(label, 'BOOLEAN', source),))
                      for arm, source, label in fixed.labels]
            paths = guard_paths(guard, flow, set(), self.task_guard_read, self.tick)
            states = ((_Value(selected, spec=['BOOLEAN']), branch, required) for selected, branch, required in paths)
            arms = self.task_select_arms(node, labels, states)
        if call is not None:
            return self.run_task_predicate_returns(blocks, flow, rules, arms, *call)
        window = self.task_file_outcome_window(blocks)
        return self.run_task_outcomes(blocks, flow, rules, window, arms)

    def task_read_only_boolean_select_arms(self, node, guard, labels, flow):
        paths = guard_paths(guard, flow, set(), self.task_guard_read, self.tick)
        states = [
            (selected, (), branch, required)
            for selected, branch, required in islice(paths, MAX_SERVICE_CASES + 1)
        ]
        if len(states) > MAX_SERVICE_CASES:
            raise _TaskOrderUnknown()
        for arm, label in labels:
            expanded = []
            for selected, captured, branch, required in states:
                for value, candidate, observed in guard_paths(label, branch, required, self.task_guard_read, self.tick):
                    expanded.append((selected, (*captured, (arm, (value,))), candidate, observed))
                    if len(expanded) > MAX_SERVICE_CASES:
                        raise _TaskOrderUnknown()
            states = expanded
        for selected, captured, branch, required in states:
            states_at_case = ((_Value(selected, spec=['BOOLEAN']), branch, required),)
            yield from self.task_select_arms(node, captured, states_at_case)

    def run_task_string_select(self, blocks, flow, rules, selection, selector):
        def arms():
            labels = None
            for location, value, branch, required in self.task_guard_reference_paths(selector, flow, set()):
                if labels is None:
                    self.task_select_kind(value)
                    labels = [(arm, (self.checked_select_value(label, 'STRING', source),))
                              for arm, source, label in selection.labels]
                yield from self.task_select_arms(selection.node, labels, ((value, branch, required),),
                                                 location=location, refine=True)

        window = self.task_file_outcome_window(blocks)
        return self.run_task_outcomes(blocks, flow, rules, window, arms())

    def task_string_reference_select(self, node, scope, selector, flow):
        source = node['args'][0]
        literal = self.task_fixed_select_label(source, scope) if selector is None else UNKNOWN
        if selector is None and type(literal) is not str:
            return None

        labels = []
        for arm, label in select_case_labels(node):
            constant = self.task_fixed_select_label(label, scope)
            if type(constant) is str:
                labels.append((arm, label, constant))
            else:
                reference = self.task_guard_scalar_reference(label, scope, scalar_types=('STRING',))
                if reference is None:
                    return None
                labels.append((arm, label, reference))
        if not any(isinstance(label, GuardRead) for _, _, label in labels):
            return None

        # Capture each selector address before reading labels. Checked label
        # expressions are read-only, so later comparisons can narrow that cell.
        states = []
        paths = (self.task_guard_reference_paths(selector, flow, set()) if selector is not None else
                 ((None, _Value(literal), flow, set()),))
        for location, fact, branch, required in paths:
            values = scalar_options(fact)
            if values:
                for value in values:
                    selected = self.checked_select_value(value, 'STRING', source)
                    candidate = branch.copy()
                    if location is not None:
                        self.refine_task_branch_value(candidate, location, (selected,))
                    states.append((selected, candidate, required))
            else:
                self.task_guard_string_capacity(fact)
                if self.leaf_uninitialized(location, branch):
                    raise _TaskOrderUnknown()
                candidate = branch.copy()
                candidate.defined.add(location.key)
                states.append((location, candidate, required))
            if len(states) > MAX_SERVICE_CASES:
                return None
        return self.task_string_reference_arms(node, labels, states)

    def task_string_reference_arms(self, node, labels, states):
        arms = []
        for selected, branch, required in states:
            paths = [(None, branch, required)]
            for arm, source, label in labels:
                next_paths = []
                for match, candidate, observed in paths:
                    for case in self.task_string_label_paths(arm, source, label, selected, match, candidate, observed):
                        next_paths.append(case)
                        if len(arms) + len(next_paths) > MAX_SERVICE_CASES:
                            # Staged discovery can still use independent label choices.
                            return None
                paths = next_paths
            for match, candidate, observed in paths:
                if match is None and not node['has_else']:
                    raise _TaskOrderUnknown()
                body = node['alternate'] if match is None else node['args'][1][match][2]
                arms.append((((body, 0),), candidate, observed))
        return arms

    def task_string_label_paths(self, arm, source, label, selected, match, flow, required):
        self.tick()
        if type(label) is str:
            value = self.checked_select_value(label, 'STRING', source)
            paths = ((None, _Value(value), flow, required),)
        else:
            paths = self.task_guard_reference_paths(label, flow, required)
        for location, fact, branch, observed in paths:
            if location is not None:
                # A later operand must still be readable, even after the first match.
                self.task_guard_string_capacity(fact)
                if self.leaf_uninitialized(location, branch):
                    raise _TaskOrderUnknown()
            if match is not None:
                yield match, branch, observed
            else:
                for equal, candidate, inputs in self.task_string_case_matches(selected, location, fact, branch, observed):
                    yield (arm if equal else None), candidate, inputs

    def task_string_case_matches(self, selected, label, fact, flow, required):
        if type(selected) is str:
            if label is None:
                return ((selected == fact.constant, flow, required),)
            return self.task_guard_string_paths(label, fact, '=', selected, flow, required)
        if selected == label:
            return ((True, flow, required),)
        captured = self.storage_read_fact(selected, flow, True)
        if label is None:
            return self.task_guard_string_paths(selected, captured, '=', fact.constant, flow, required)
        return self.task_guard_string_pair_paths('=', selected, captured, label, fact, flow, required)

    def run_task_fixed_select(self, blocks, flow, selection, value):
        kind = self.task_select_kind(value)
        category = kind if kind in ('BOOLEAN', 'STRING') else 'NUMERIC'
        labels = [(arm, (self.checked_select_value(label, category, source),))
                  for arm, source, label in selection.labels]
        self.run_task_select_paths(blocks, flow, selection.scope, selection.node, value, labels, refine=True)

    def task_select_location(self, source, flow):
        while source['kind'] == 'group':
            source = source['args'][0]
        if source['kind'] != 'name':
            return None
        loc = self.slot(source['value'], source, flow)
        if (loc is None or loc.kind not in ('local', 'variable') or loc.path_slot is not None
                or loc.retains_path_record or not loc.spec):
            return None
        return loc

    def task_select_source_projection(self, source, flow):
        location = self.task_select_location(source, flow)
        if location is not None:
            return location, None
        computed = self.task_integer_select_projection(source, flow)
        if computed is None:
            return None, None
        location, direction, offset = computed
        return location, (direction, offset)

    def task_numeric_select_source_key(self, location, projection):
        if (location is None or location.spec[0] not in ('REAL', *INTEGRAL_TYPES)
                or location.named_data or self.shared_named_storage().shares_cell(location.key)):
            return None
        return location.key, projection or (1, 0)

    def task_numeric_select_expression_key(self, expression, flow):
        location, projection = self.task_select_source_projection(expression, flow)
        return self.task_numeric_select_source_key(location, projection)

    def task_child_wide_select_arms(self, node, scope, flow):
        location, _ = self.task_select_source_projection(node['args'][0], flow)
        if (location is None or location.spec[0] not in INTEGRAL_TYPES
                or self.shared_named_storage().shares_cell(location.key)):
            return None
        fact = with_integer_storage_bounds(self.storage_read_fact(location, flow, True))
        bounds = integer_value_bounds(fact)
        if (fact.constant is not UNKNOWN or fact.scalar_choices or bounds is None
                or bounds[1] - bounds[0] < MAX_SERVICE_CASES):
            return None
        for _, label in select_case_labels(node):
            if type(self.task_fixed_select_label(label, scope)) in (int, float):
                continue
            source, _ = self.task_select_source_projection(label, flow)
            if source is None or source.key != location.key:
                return None
        # Use the same checked operand evaluation and source partition as caller preparation.
        arms = self.task_handoff_branch_arms(node, ((flow, set()),))
        return ((((body, 0),), branch, required) for body, branch, required in arms)

    def refine_task_select_value(self, flow, location, path, *, projection=None):
        if location is None or location.spec[0] == 'NUMERIC':
            return
        if projection is not None:
            path = self.project_integer_select_path(path, *projection)
        if path.choices or path.interval is not None:
            choices = tuple(float(item) for item in path.choices) if location.spec == ['REAL'] else path.choices
            self.refine_task_branch_value(flow, location, choices, path.interval)
        elif location.spec == ['REAL'] and path.real_interval is not None:
            self.refine_task_branch_value(flow, location, (), path.real_interval)
        elif location.spec[0] == 'STRING' and path.excluded_strings:
            self.refine_task_string_exclusions(flow, location.key, path.excluded_strings)

    def refine_task_matching_label(self, flow, labels, path):
        if len(labels) != 1:
            return
        loc, projection = self.task_select_source_projection(labels[0], flow)
        if loc is None:
            return
        if loc.spec[0] == 'STRING' and path.choices and all(type(item) is str for item in path.choices):
            self.refine_task_branch_value(flow, loc, path.choices)
        elif loc.spec[0] in INTEGRAL_TYPES:
            if path.interval is not None:
                self.refine_task_select_value(flow, loc, path, projection=projection)
            elif path.choices and all(type(item) in (int, float) and int(item) == item for item in path.choices):
                match = replace(path, choices=tuple(map(int, path.choices)))
                self.refine_task_select_value(flow, loc, match, projection=projection)

    def run_task_select_paths(self, blocks, flow, scope, node, value, labels, *, refine, rules=None, retained_source=None):
        source = node['args'][0]
        projection = None
        snapshot = retained_source if isinstance(retained_source, _SelectSnapshot) else None
        location = retained_source if snapshot is None else None
        if snapshot is not None:
            # These facts belong to the captured value. The live cell may
            # already have been read or written again by later labels.
            refine = False
            value = replace(value, constant=snapshot.constant,
                            scalar_choices=snapshot.choices or value.scalar_choices,
                            integer_bounds=snapshot.integer_bounds or value.integer_bounds,
                            real_bounds=snapshot.real_bounds or value.real_bounds)
        if location is None and refine:
            location, projection = self.task_select_source_projection(source, flow)
        operand = self.task_uninit_guard_operand(source, scope) if refine else None
        if isinstance(retained_source, _Location):
            # Guards inside a label can narrow the captured value when its
            # source cell has remained unchanged.
            key = retained_source.key
            value = replace(value, constant=flow.constants.get(key, value.constant),
                            scalar_choices=flow.scalar_choices.get(key, value.scalar_choices),
                            integer_bounds=flow.integer_bounds.get(key, value.integer_bounds),
                            real_bounds=flow.real_bounds.get(key, value.real_bounds))
        states = ((value, flow, set()),)
        if operand is not None:
            # Read-only labels leave the descriptor and checked subscripts stable.
            states = ((_Value(closed, spec=['BOOLEAN']), branch, required)
                      for closed, branch, required in self.task_uninit_guard_paths(operand, flow, set()))

        fallback_arm = None
        if refine:
            sources = tuple(label for _, label in select_case_labels(node))
            selector_key = self.task_numeric_select_source_key(location, projection)
            indices, fallback_arm = self.task_distinct_select_label_indices(
                sources, labels, selector_key, lambda label: self.task_numeric_select_expression_key(label, flow))
            labels = tuple(labels[index] for index in indices)
        arms = self.task_select_arms(node, labels, states, location=location, refine=refine, snapshot=snapshot,
                                     projection=projection, fallback_arm=fallback_arm)
        call = self.task_predicate_call(blocks, file_only=True) if rules is not None else None
        if call is not None:
            return self.run_task_predicate_returns(blocks, flow, rules, arms, *call)
        self.run_task_branches(blocks, flow, scope, arms)
        return None

    def task_select_arms(self, node, labels, states, *, location=None, refine=False, snapshot=None, projection=None,
                         fallback_arm=None):
        cases = node['args'][1]
        for selected, candidate, required in states:
            excluded, capacity, bounds = frozenset(), None, None
            values = None
            if location is not None and location.spec[0] == 'STRING':
                values, excluded, capacity, bounds = self.task_string_constraints(location, selected, candidate)
            elif snapshot is not None and selected.spec and selected.spec[0] == 'STRING':
                capacity = self.task_guard_string_capacity(selected)
                excluded = snapshot.string_exclusions
                values, bounds = self.restrict_string_facts(scalar_options(selected) or None, excluded,
                                                            snapshot.string_range, capacity)
            if values == ():
                continue
            if values is not None:
                selected = replace(selected)
                self.set_string_fact_values(selected, values)
            for path in self.task_select_paths(node, selected, labels, excluded_strings=excluded,
                                               string_capacity=capacity, string_range=bounds):
                arm = path.arm if path.arm is not None else fallback_arm
                if arm is None and not node['has_else']:
                    raise _TaskOrderUnknown()
                branch = candidate.copy()
                self.refine_task_select_value(branch, location, path, projection=projection)
                if arm is None:
                    body = node['alternate']
                else:
                    _, selected_labels, body = cases[arm]
                    if refine and path.arm is not None:
                        self.refine_task_matching_label(branch, selected_labels, path)
                yield ((body, 0),), branch, required

    def start_task_branch(self, blocks, flow, node, value, *, source_cell=None):
        if flow.stopped or flow.opaque:
            raise _TaskOrderUnknown()
        if node['kind'] == 'if':
            if type(value.constant) is not bool:
                raise _TaskOrderUnknown()
            blocks.append((node['body'] if value.constant else node['alternate'], 0))
            return
        checked_select = (self.checked_entry_segment and len(self.task_roots) == 1
                          or self.checked_child_segment and self.task_predicate_call(blocks, file_only=True) is not None)
        kind = self.task_select_kind(value)
        category = kind if kind in ('BOOLEAN', 'STRING') else 'NUMERIC'
        known = (value.constant,) if value.constant is not UNKNOWN else scalar_options(value)
        numeric_range = None
        if not checked_select and value.constant is UNKNOWN:
            if not self.checked_child_segment:
                raise _TaskOrderUnknown()
            known = self.bounded_task_select_choices(value, kind)
            if known:
                value = replace(value, scalar_choices=known)
            else:
                if not (kind in INTEGRAL_TYPES and value.integer_bounds is not None
                        or kind == 'REAL' and real_value_bounds(value) is not None):
                    raise _TaskOrderUnknown()
                source, projection = self.task_select_source_projection(node['args'][0], flow)
                source_types = ('REAL',) if kind == 'REAL' else INTEGRAL_TYPES
                if source is not None and (source.spec[0] not in source_types
                                           or self.shared_named_storage().shares_cell(source.key)):
                    source, projection = None, None
                numeric_range = _TaskNumericSelect(source, projection)
        for item in known:
            self.checked_select_value(item, category, node)
        labels = tuple(select_case_labels(node))
        capture = None
        if value.constant is UNKNOWN and numeric_range is None:
            location = source_cell if source_cell is not None else self.task_select_location(node['args'][0], flow)
            # Bounded cases use the source before the first label. The other
            # checked SELECT path tracks source invalidation on checked writes.
            if location is not None and (not checked_select or all(
                    self.checked_task_file_index_expression(label) for _, label in labels)):
                capture = object()
                flow.select_sources[capture] = location
        blocks.append(_TaskSelect(node, value, category, labels, captured_labels=() if checked_select else None,
                                  source_capture=capture, numeric_range=numeric_range))

    @staticmethod
    def bounded_task_select_choices(value, kind):
        choices = scalar_options(value)
        if not choices and kind == 'BOOLEAN':
            choices = (False, True)
        if not choices and kind in INTEGRAL_TYPES:
            bounds = integer_value_bounds(value)
            if bounds is not None and bounds[1] - bounds[0] < MAX_SERVICE_CASES:
                choices = range(bounds[0], bounds[1] + 1)
        return tuple(choices) if len(choices) <= MAX_SERVICE_CASES else ()

    def task_select_labels_are_read_only(self, labels, scope):
        pending = [source for _, source in labels]
        while pending:
            self.tick()
            source = pending.pop()
            kind = source['kind']
            if kind in ('group', 'unary', 'binary', 'field', 'index'):
                pending.extend(source['args'])
            elif kind == 'name':
                if source['value'] not in scope.types and source['value'] not in scope.constants:
                    return False
            elif kind not in ('literal', 'predefined', 'real_literal'):
                return False
        return True

    def next_task_case(self, blocks, flow, rules, scope, selection, *, at_boundary):
        self.tick()
        ranges = selection.numeric_range
        if ranges is not None and ranges.pending:
            if not at_boundary:
                raise _TaskOrderUnknown()
            blocks.pop()
            return self.run_task_paths_to_boundary(
                blocks, flow, rules, self.task_numeric_select_cases(selection, flow))
        if (selection.pending_label is not None or ranges is None
                and selection.captured_labels is None and selection.selected.constant is UNKNOWN):
            if not at_boundary:
                raise _TaskOrderUnknown()
            return self.run_bounded_task_select(blocks, flow, rules, selection)
        if selection.index == len(selection.labels):
            node = selection.node
            blocks.pop()
            if selection.captured_labels is not None:
                refine = self.task_select_labels_are_read_only(selection.labels, scope)
                retained = flow.select_sources.pop(selection.source_capture, None)
                return self.run_task_select_paths(blocks, flow, scope, node, selection.selected,
                                                  selection.captured_labels, refine=refine, rules=rules,
                                                  retained_source=retained)
            elif selection.match is not None:
                blocks.append((node['args'][1][selection.match][2], 0))
            elif node['has_else']:
                blocks.append((node['alternate'], 0))
            else:
                raise _TaskOrderUnknown()
            return
        arm, label = selection.labels[selection.index]
        if ranges is not None and (ranges.source is not None or ranges.compared_sources) and (
                scope is None or not self.task_select_labels_are_read_only(((arm, label),), scope)):
            # A later label can write the selector source or any earlier label's source.
            selection = replace(selection, numeric_range=replace(ranges, source=None, projection=None,
                                                                 compared_sources=frozenset()))
            blocks[-1] = selection
        if scope is not None and selection.category == 'BOOLEAN':
            guard = self.task_guard(label, scope)
            if guard_reads_port(guard):
                cases = self.task_guard_value_cases(guard, flow, selection)
                call = self.task_predicate_call(blocks, file_only=True)
                if call is not None:
                    return self.run_task_predicate_returns(blocks, flow, rules, cases, *call)
                # A label advances the SELECT frame. Give each branch its own
                # pending frame, then continue at the common enclosing statement.
                blocks.pop()
                window = self.task_file_outcome_window(blocks)
                arms = (((selection, *steps), branch, required) for steps, branch, required in cases)
                return self.run_task_outcomes(blocks, flow, rules, window, arms)
        value = self.task_operand(label, flow, scope, blocks, selection)
        if value is not None:
            self.capture_task_case(blocks, flow, selection, value)

    def run_bounded_task_select(self, blocks, flow, rules, selection):
        pending_label = selection.pending_label
        projection = None
        if pending_label is None:
            source = flow.select_sources.pop(selection.source_capture, None)
            paths = (SelectPath(None, (item,)) for item in selection.selected.scalar_choices)
            if selection.source_capture is None and selection.category == 'NUMERIC':
                computed = self.task_integer_select_projection(selection.node['args'][0], flow)
                if computed is not None:
                    # Refine while the source is still live, before a label can write to it.
                    source, direction, offset = computed
                    projection = direction, offset
        else:
            paths, source = pending_label
        blocks.pop()

        def cases():
            for path in paths:
                branch = flow.copy()
                if isinstance(source, _Location) and source.spec[0] in ('STRING', 'BOOLEAN', 'REAL', *INTEGRAL_TYPES):
                    self.refine_task_select_value(branch, source, path, projection=projection)
                if pending_label is None:
                    selected = replace(selection.selected, constant=path.choices[0], scalar_choices=())
                    continued = replace(selection, selected=selected, source_capture=None)
                else:
                    continued = self.advance_task_case(selection, path.arm is not None)
                yield (continued,), branch, set()

        return self.run_task_paths_to_boundary(blocks, flow, rules, cases())

    def task_select_label_choices(self, value, source, *, selected, category):
        kind = self.task_select_kind(value)
        choices = (value.constant,) if value.constant is not UNKNOWN else scalar_options(value)
        if not choices and kind == 'BOOLEAN':
            choices = (False, True)
        if not choices and kind in INTEGRAL_TYPES:
            bounds = integer_value_bounds(value)
            if bounds is not None:
                if bounds[1] - bounds[0] < MAX_SERVICE_CASES:
                    choices = range(bounds[0], bounds[1] + 1)
                else:
                    selectors = (selected.constant,) if selected.constant is not UNKNOWN else scalar_options(selected)
                    limits = integer_value_bounds(selected)
                    if not selectors and limits is not None and limits[1] - limits[0] < MAX_SERVICE_CASES:
                        selectors = range(limits[0], limits[1] + 1)
                    if selectors:
                        choices = project_integer_labels(bounds, selectors)
                    elif limits is not None or real_value_bounds(selected) is not None:
                        self.tick()
                        self.checked_select_value(bounds[0], category, source)
                        self.checked_select_value(bounds[1], category, source)
                        return range(bounds[0], bounds[1] + 1)
        if not choices and kind == 'REAL' and real_value_bounds(selected) is not None:
            bounds = real_value_bounds(value)
            if bounds is not None:
                self.tick()
                for endpoint in bounds:
                    self.checked_select_value(endpoint, category, source)
                return (bounds[0],) if bounds[0] == bounds[1] else RealLabelRange(bounds)
        if not choices:
            raise _TaskOrderUnknown()
        self.tick(len(choices))
        return tuple(dict.fromkeys(self.checked_select_value(item, category, source) for item in choices))

    def capture_task_case(self, blocks, flow, selection, value):
        if flow.stopped or flow.opaque:
            raise _TaskOrderUnknown()
        index, label = selection.labels[selection.index]
        # Later labels still run after a match, before entering the selected arm.
        if selection.numeric_range is not None:
            self.capture_task_numeric_case(blocks, flow, selection, value, label, index)
            return
        if selection.captured_labels is not None:
            choices = self.task_select_label_choices(value, label, selected=selection.selected,
                                                     category=selection.category)
            captured = (*selection.captured_labels, (index, choices))
            blocks[-1] = replace(selection, index=selection.index + 1, captured_labels=captured)
            return
        if value.constant is UNKNOWN and self.checked_child_segment:
            paths = self.task_case_match_paths(value, label, selector=selection.selected.constant,
                                               category=selection.category, arm=index)
            if selection.match is None and any(path.arm != paths[0].arm for path in paths[1:]):
                # Capture before branching so later labels cannot re-evaluate this operand.
                paths, source = self.task_case_source_paths(label, paths, flow)
                blocks[-1] = replace(selection, pending_label=(paths, source))
                return
            matched = paths[0].arm is not None
        else:
            label_value = self.checked_select_value(value.constant, selection.category, label)
            matched = selection.selected.constant == label_value
        blocks[-1] = self.advance_task_case(selection, matched)

    def capture_task_numeric_case(self, blocks, flow, selection, value, label, arm):
        selected = selection.selected
        choices = self.checked_task_select_label_choices(value, label, selected=selected, category=selection.category)
        if selection.match is not None:
            blocks[-1] = self.advance_task_case(selection, False)
            return
        ranges = selection.numeric_range
        location, projection = self.task_select_source_projection(label, flow)
        key = self.task_numeric_select_source_key(location, projection)
        if key is not None:
            selector_key = self.task_numeric_select_source_key(ranges.source, ranges.projection)
            if key == selector_key or key in ranges.compared_sources:
                blocks[-1] = self.advance_task_case(selection, key == selector_key)
                return
            # A path with no match has missed every source compared so far.
            self.tick(len(ranges.compared_sources))
            selection = replace(selection, numeric_range=replace(ranges, compared_sources=ranges.compared_sources | {key}))
        paths = tuple(islice(self.task_numeric_case_paths(selection, value, label, arm, choices, flow),
                             MAX_SERVICE_CASES + 1))
        if not paths or len(paths) > MAX_SERVICE_CASES:
            raise _TaskOrderUnknown()
        if len(paths) == 1:
            blocks[-1] = self.apply_task_numeric_case_path(selection, paths[0], flow)
        else:
            blocks[-1] = replace(selection, numeric_range=replace(selection.numeric_range, pending=paths))

    def task_numeric_case_paths(self, selection, value, label, arm, choices, flow):
        ranges = selection.numeric_range
        labels = ((arm, choices),)
        fact = selection.selected
        if ranges.source is not None:
            fact = with_integer_storage_bounds(self.storage_read_fact(ranges.source, flow, True))
        if fact.spec[0] == 'REAL':
            bounds = real_value_bounds(fact)
            if bounds is None:
                raise _TaskOrderUnknown()
            yield from select_paths(labels, choices=scalar_options(fact, real=True), real_bounds=bounds,
                                    real_integrality=ranges.real_integrality, tick=self.tick)
            return
        shared = self.task_shared_integer_select_paths(ranges.source, ranges.projection, (label,), (value,), labels, flow)
        direction, offset = ranges.projection or (1, 0)
        # Convert paths from the common source back to the captured selector.
        forward = direction, -direction * offset
        if shared is None:
            domain = SelectPath(None, scalar_options(fact), integer_value_bounds(fact))
            if domain.interval is None:
                raise _TaskOrderUnknown()
            domain = self.project_integer_select_path(domain, *forward)
            yield from select_paths(labels, choices=domain.choices, bounds=domain.interval, tick=self.tick)
            return
        paths, default_arm = shared
        for path in paths:
            selected = self.project_integer_select_path(path, *forward)
            yield replace(selected, arm=selected.arm if selected.arm is not None else default_arm)

    def task_numeric_select_cases(self, selection, flow):
        for path in selection.numeric_range.pending:
            branch = flow.copy()
            continued = self.apply_task_numeric_case_path(selection, path, branch)
            yield (continued,), branch, set()

    def apply_task_numeric_case_path(self, selection, path, flow):
        ranges = selection.numeric_range
        self.refine_task_select_value(flow, ranges.source, path, projection=ranges.projection)
        constant = path.choices[0] if path.choices else UNKNOWN
        selected = replace(selection.selected, constant=constant, scalar_choices=(),
                            integer_bounds=path.interval, real_bounds=path.real_interval)
        continued = replace(selection, selected=selected,
                            numeric_range=replace(ranges, pending=(), real_integrality=path.real_integrality))
        return self.advance_task_case(continued, path.arm is not None)

    def task_case_match_paths(self, value, label, *, selector, category, arm):
        kind = self.task_select_kind(value)
        choices = self.bounded_task_select_choices(value, kind)
        bounds = None
        real_bounds = None
        if choices:
            self.tick(len(choices))
            choices = tuple(self.checked_select_value(item, category, label) for item in choices)
        elif (kind in INTEGRAL_TYPES and value.integer_bounds is not None
              and not value.scalar_choices):
            bounds = integer_value_bounds(value)
            if bounds is None:
                raise _TaskOrderUnknown()
            self.tick()
            for endpoint in bounds:
                self.checked_select_value(endpoint, category, label)
        elif kind == 'REAL' and (real_bounds := real_value_bounds(value)) is not None:
            self.tick()
            for endpoint in real_bounds:
                self.checked_select_value(endpoint, category, label)
        else:
            raise _TaskOrderUnknown()
        # Partition the label domain by equality to the already captured selector.
        return tuple(select_paths(((arm, (selector,)),), choices=choices, bounds=bounds, real_bounds=real_bounds))

    def task_case_source_paths(self, label, paths, flow):
        source = self.task_select_location(label, flow)
        if source is not None:
            return paths, source
        projection = self.task_integer_select_projection(label, flow)
        if projection is None:
            return tuple(SelectPath(arm) for arm in dict.fromkeys(path.arm for path in paths)), None
        source, direction, offset = projection
        return tuple(self.project_integer_select_path(path, direction, offset) for path in paths), source

    @staticmethod
    def project_integer_select_path(path, direction, offset):
        choices = tuple(direction * (value - offset) for value in path.choices)
        interval = None
        if path.interval is not None:
            interval = tuple(sorted(direction * (endpoint - offset) for endpoint in path.interval))
        return replace(path, choices=choices, interval=interval)

    def task_integer_select_projection(self, expression, flow):
        def integral_name(node):
            source = self.task_select_location(node, flow)
            return source if source is not None and source.spec[0] in INTEGRAL_TYPES else None

        return integer_affine_projection(expression, integral_name, self.tick)

    @staticmethod
    def advance_task_case(selection, matched):
        match = selection.match
        if match is None and matched:
            match = selection.labels[selection.index][0]
        return replace(selection, index=selection.index + 1, match=match, pending_label=None)

    def checked_select_value(self, value, category, node):
        try:
            with rt._numeric_scope('pythonic'):
                return rt.select_scalar(value, category, node.get('line'))
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None

    def task_operand(self, node, flow, scope, blocks, consumer):
        if node['kind'] == 'call' and node['value'] not in self.plan['routines']:
            name, args = node['value'], node['args']
            uninit_schema = (
                scope.reference_schema(args[0], staged=True, allow_result=True)
                if name == 'UNINIT' and len(args) == 1 else None
            )
            if uninit_schema == ['QUEUE_TYPE']:
                query = _TaskQueueUninit(consumer)
                if self.selects_routine_result(args[0]):
                    self.start_task_collection_value(blocks, flow, scope, args[0], query)
                else:
                    self.start_task_selection(blocks, flow, args[0], query)
                return None
            if uninit_schema and uninit_schema[0] in DATA_UNINIT_TYPES:
                target = args[0]
                while target['kind'] == 'group':
                    target = target['args'][0]
                query = _TaskDataUninit(consumer, node.get('line'))
                if target['kind'] in ('field', 'index') and self.selects_routine_result(target):
                    blocks.append(_TaskResultSelection(target, query))
                else:
                    self.start_task_selection(blocks, flow, target, query, reading=True)
                return None
            if name == 'UNINIT' and len(args) == 1:
                receiver = args[0]
                while receiver['kind'] in ('group', 'index'):
                    receiver = receiver['args'][0]
                if receiver['kind'] == 'wait_sample' and isinstance(receiver['value'], _Location):
                    self.start_task_file(blocks, flow, scope, node, consumer)
                    return None
                sampled_queue = receiver['kind'] == 'wait_sample' and isinstance(receiver['value'], _TaskQueueValue)
                if sampled_queue or scope.queue_routine_call(receiver) is not None:
                    self.start_task_collection_value(blocks, flow, scope, args[0], _TaskQueueUninit(consumer))
                    return None
            if name in FILE_TASK_QUERIES or uninit_schema == ['FILE']:
                if len(args) != 1:
                    raise _TaskOrderUnknown()
                self.start_task_file(blocks, flow, scope, node, consumer)
                return None
            if name in ('PATH_LEN', 'NODE_SIZE') and len(args) == 1:
                query = _TaskPathQuery(consumer, node_size=name == 'NODE_SIZE')
                if self.selects_routine_result(args[0]):
                    self.start_task_collection_value(blocks, flow, scope, args[0], query)
                else:
                    self.start_task_selection(blocks, flow, args[0], query)
                return None
        if node['kind'] == 'call' and node['value'] == 'ARRAY_LEN':
            if len(node['args']) not in (1, 2):
                raise _TaskOrderUnknown()
            blocks.append(_TaskArrayLength(node, consumer))
            return None
        if node['kind'] == 'call' and node['value'] in SCALAR_PURE:
            if len(node['args']) != SCALAR_PURE[node['value']]:
                raise _TaskOrderUnknown()
            blocks.append(_TaskExpression(node, consumer))
            return None
        call = scope.scalar_routine_call(node)
        if call is not None:
            self.start_task_arguments(blocks, call, consumer)
            return None
        if scalar_task_operator(node):
            blocks.append(_TaskExpression(node, consumer))
            return None
        if node['kind'] in ('index', 'field'):
            port = scope.port_operand(node)
            if port is not None:
                name, index = port
                blocks.append(_TaskPortAccess(node, name, index, consumer))
                return None
            if self.selects_routine_result(node):
                blocks.append(_TaskResultSelection(node, consumer))
                return None
            spec = scope.reference_schema(node, staged=True)
            if spec and spec[0] in SCALARS:
                self.start_task_selection(blocks, flow, node, consumer, reading=True)
                return None
        if node['kind'] == 'repeat_eval' or not scope.operand(node):
            raise _TaskOrderUnknown()
        if node['kind'] == 'name' and scope.types.get(node['value'], [None])[0] in SCALARS:
            loc = self.slot(node['value'], node, flow)
            if loc is not None:
                return self.read_task_scalar(loc, node, flow)
        return self.expr(node, flow, not self.checked_entry_segment)

    def task_port_location(self, port, number):
        banks = getattr(self.saved_bindings, 'ports', None)
        if banks is None or not banks.contains(port, number):
            raise _TaskOrderUnknown()
        location = _Location('port', '', port, (('index', number),), [PORT_TYPES[port]])
        self.context('ports', location.path)
        return location

    @staticmethod
    def checked_task_port_value(location, value):
        if location.spec == ['INTEGER']:
            bounds = integer_value_bounds(value)
            if bounds is None:
                raise _TaskOrderUnknown()
            # Group ports use nonnegative storage INTEGERs, which exclude MAXINT.
            narrowed = max(0, bounds[0]), min(bounds[1], INTEGER_DOMAINS['INTEGER'][1] - 1)
            if narrowed[0] > narrowed[1]:
                raise _TaskOrderUnknown()
            if narrowed != bounds:
                return replace(value, integer_bounds=narrowed)
        return value

    def finish_task_port_access(self, blocks, flow, access, index):
        port = access.port
        locations = [self.task_port_location(port, number)
                     for number, in self.bounded_task_operand_cases((index,))]
        self.tick(len(locations))
        spec = locations[0].spec
        if access.value is not None:
            value = access.value
            bounds = integer_value_bounds(value)
            if port not in OUTPUT_PORTS or not value.complete or (
                spec == ['INTEGER'] and (bounds is None or bounds[0] < 0)
            ):
                raise _TaskOrderUnknown()
            self.write_array_choices(locations, value, flow, access.node)
        blocks.pop()
        if access.consumer is not None:
            conditional = len(locations) > 1 or not self.checked_entry_segment
            values = [
                self.checked_task_port_value(location, self.read_task_scalar(
                    location, access.node, flow, conditional=conditional))
                for location in locations
            ]
            value = values[0] if len(values) == 1 else _merged_value(values, spec)
            self.consume_task_value(blocks, flow, access.consumer, value)

    def task_data_operand(self, node, flow, scope, blocks, consumer):
        while node['kind'] == 'group':
            node = node['args'][0]
        if node['kind'] == 'wait_sample' and isinstance(node['value'], (_TaskQueueValue, _Location)):
            return node['value']
        call = scope.path_routine_call(node) or scope.queue_routine_call(node) or scope.data_routine_call(node)
        if call is not None:
            if (self.checked_child_segment and isinstance(consumer, _TaskArguments)
                    and consumer.ordinary_data_interface and not consumer.checked_reference_selection
                    and task_data_storage(self.plan['routines'][call['value']]['result'])):
                # The ordinary result becomes a private argument before the next selector.
                consumer = replace(consumer, checked_reference_selection=True)
                blocks[-1] = consumer
            self.start_task_arguments(blocks, call, consumer)
            return None
        if node['kind'] in ('field', 'index') and self.selects_routine_result(node):
            selection = _TaskResultSelection(node, consumer)
            if (self.checked_child_segment and isinstance(consumer, _TaskArguments)
                    and not consumer.checked_reference_selection and not consumer.detached_value_interface):
                _, expected = self.plan['routines'][consumer.call['value']]['parameters'][len(consumer.actuals)]
                if self.task_selects_detached_result_storage(node, expected):
                    selection, arguments = self.stage_task_reference_selection(selection, consumer)
                    blocks[-1] = arguments
            blocks.append(selection)
            return None
        schema = scope.reference_schema(node, staged=True)
        if schema and schema[0] in TASK_DATA_AGGREGATES:
            self.start_task_selection(blocks, flow, node, consumer, reading=True)
            return None
        if scope.operand(node):
            return self.expr(node, flow, True, partial=not isinstance(consumer, _TaskWrite))
        raise _TaskOrderUnknown()

    def array_selection_shape(self, loc, rank, *, allow_aggregate=False, allow_retained_record=False):
        if (loc is None or loc.kind not in ('variable', 'local') or loc.named_data
                or loc.path_slot is not None or (loc.retains_path_record and not allow_retained_record)
                or not loc.spec or loc.spec[0] != 'ARRAY'):
            return None
        dimensions, member = _array_dimensions(loc.spec)
        if not 1 <= rank <= len(dimensions) or any(type(size) is not int for size in dimensions):
            return None
        if not allow_aggregate and (rank != len(dimensions) or member[0] not in SCALARS):
            return None
        return dimensions[:rank]

    def plain_scalar_array_selection(self, node, flow):
        while node['kind'] == 'group':
            node = node['args'][0]
        if node['kind'] != 'index':
            return None
        base, *operands = node['args']
        while base['kind'] == 'group':
            base = base['args'][0]
        if base['kind'] != 'name' or base['value'] in self.plan.get('port_types', {}):
            return None
        root = self.slot(base['value'], base, flow)
        shape = self.array_selection_shape(root, len(operands))
        if shape is not None:
            return root, shape, operands
        return None

    def array_choice_cells(self, loc, shape, indices, node):
        options, count = [], 1
        for value, size in zip(indices, shape):
            choices = scalar_options(value)
            if not choices:
                bounds = integer_value_bounds(value)
                if bounds is not None and 1 <= bounds[0] <= bounds[1] <= size:
                    choices = range(bounds[0], bounds[1] + 1)
            if not choices or not isinstance(choices, range) and any(
                    type(index) is not int or not 1 <= index <= size for index in choices):
                self.unresolved_at('dynamic-address', f'Possible indexes for {loc.path} must fit 1..{size}', node)
                return None
            count *= len(choices)
            if count > MAX_SERVICE_CASES:
                self.unresolved_at('dynamic-address', f'Too many possible index combinations for {loc.path}', node)
                return None
            options.append(choices)
        cells = []
        for indexes in product(*options):
            self.tick()
            cell = loc
            for index in indexes:
                cell = self.child(cell, 'index', index, node)
            cells.append(cell)
        return cells

    def read_array_choices(self, loc, shape, indices, node, flow, conditional, *, consumer=None):
        cells = self.array_choice_cells(loc, shape, indices, node)
        if cells is None:
            if consumer is not None:
                raise _TaskOrderUnknown()
            _, member = _array_dimensions(loc.spec)
            return _Value(complete=False, spec=member)
        values = []
        conditional = conditional or len(cells) > 1
        for cell in cells:
            if consumer is not None:
                if self.variable_path_storage(cell, flow, conditional) is not True:
                    raise _TaskOrderUnknown()
                values.append(self.read_task_selected_value(cell, node, flow, consumer, conditional))
            else:
                values.append(self.read(cell, node, flow, conditional))
        return values[0] if len(values) == 1 else _merged_value(values, cells[0].spec)

    def write_array_choices(self, cells, value, flow, node):
        if len(cells) == 1:
            self.write(cells[0], value, flow, node)
            return
        # Each path updates one cell and keeps all other cells' prior facts.
        branches = []
        for cell in cells:
            branch = flow.copy()
            self.write(cell, value, branch, node)
            branches.append(branch)
        flow.take(_merge(branches))

    def read_task_scalar(self, loc, node, flow, *, conditional=None):
        key = loc.key
        # BYTE has a distinct initial marker that scalar UNINIT cannot test.
        missing_byte = (loc.spec == ['BYTE'] and key not in flow.defined
                        and (key in flow.assigned or loc.kind == 'local' and key not in flow.maybe))
        if missing_byte or self.leaf_uninitialized(loc, flow):
            raise _TaskOrderUnknown()
        value = self.read(loc, node, flow, not self.checked_entry_segment if conditional is None else conditional)
        if loc.kind in ('variable', 'local'):
            value = with_integer_storage_bounds(value)
        return value

    def read_task_selected_value(self, loc, node, flow, consumer, conditional):
        if loc.spec[0] not in TASK_DATA_AGGREGATES:
            return self.read_task_scalar(loc, node, flow, conditional=conditional)
        writing = isinstance(consumer, _TaskWrite)
        self.task_data_schema(loc.spec, max_leaves=1024 if writing else MAX_FACTS)
        return self.read(loc, node, flow, conditional, partial=not writing)

    def staged_named_variable_transfers(self):
        if self.checked_child_segment:
            return self.shared_named_storage().active
        return self.checked_entry_segment and len(self.task_roots) == 1

    def checked_task_file_index_expression(self, node):
        routine = self.plan['routines'][self.frames[-1]['name']] if self.frames else None
        return checked_file_index_expression(
            self.plan, self.linked_plans, node, self.tick, routine=routine,
            named_variables=self.staged_named_variable_transfers(),
        )

    def start_task_selection(self, blocks, flow, node, consumer, *, reading=False, assignment=None):
        root, selectors = node, []
        while root['kind'] in ('field', 'index', 'group'):
            if root['kind'] != 'group':
                selectors.append(root)
            root = root['args'][0]
        forwarding = isinstance(consumer, (_TaskArguments, TaskUsingFrame)) and not reading and not selectors
        loc = self.locate(root, flow, True, capture_node=forwarding)
        if (loc is None or loc.kind not in ('variable', 'local', 'predefined-file') or loc.named_data
                or flow.stopped or flow.opaque):
            raise _TaskOrderUnknown()
        if loc.path_slot is not None and selectors:
            # A descendant selection loads the record from the slot first.
            loc = self.retain_task_path_record(loc, root, flow)
        _, root_type = _array_dimensions(loc.root_spec)
        capturing_counter = isinstance(consumer, dict) and consumer['kind'] == 'for'
        variable_data = (isinstance(consumer, _TaskServiceCall) and consumer.call['value'] in NAMED_VARIABLE_CALLS
                         and consumer.signature[len(consumer.actuals)][1] == 'VARIABLE')
        if (root_type and root_type[0] == 'PATH' and not reading and assignment is None
                and not (capturing_counter or variable_data)
                and not isinstance(consumer, (_TaskArguments, _TaskCollectionWrite, _TaskRead, _TaskPathRead,
                                              _TaskPathQuery, _TaskPathAssignment, _TaskPathService,
                                              _TaskCollectionValue,
                                              TaskUsingFrame))):
            raise _TaskOrderUnknown()
        checked_file_receiver = bool(
            selectors and isinstance(consumer, _TaskFile) and consumer.key is None
            and self.checked_task_file_index_expression(node)
        )
        selection = _TaskSelection(node, loc, tuple(reversed(selectors)), consumer,
                                   reading=reading, assignment=assignment, checked_file_receiver=checked_file_receiver)
        if (self.checked_child_segment and selectors and isinstance(consumer, _TaskArguments)
                and (self.task_bounded_path_record_operand(selection)
                     or not reading and self.task_collection_bank_storage(loc.spec)
                     or (consumer.ordinary_data_interface and not consumer.scalar_interface
                         and task_data_storage(loc.root_spec)
                         and any(selector['kind'] == 'index' for selector in selectors)))):
            # Earlier arguments must remain resumable while the index routine runs.
            selection, pending = self.stage_task_reference_selection(selection, consumer)
            blocks[-1] = pending
        blocks.append(selection)

    def next_task_selection(self, blocks, flow, scope, selection, *, rules=None, stop_depth=0):
        self.tick()
        if not selection.selectors:
            blocks.pop()
            self.finish_task_selection(blocks, flow, selection)
            return

        node, *tail = selection.selectors
        location = selection.location
        record_field = None
        if node['kind'] == 'field':
            kind = location.spec[0]
            if not tail and isinstance(selection.consumer, _TaskRead) and kind in ('CONFIG', *rt.ASSOCIATION_TYPES):
                record_field = kind, node['value']
            if kind == 'PATH' and self.known_path_count(location, flow, False) is None:
                raise _TaskOrderUnknown()
            location = self.checked_task_selection(self.field_child(location, node['value'], node, flow))
        else:
            operands = node['args'][1:]
            if location.spec[0] == 'PATH' and selection.path_generation is None:
                generation = self.path_descriptor_generation(location, flow)
                if generation is None:
                    raise _TaskOrderUnknown()
                selection = replace(selection, path_generation=generation)
                blocks[-1] = selection
            path_field_operand = self.checked_child_segment and self.task_bounded_path_field_operand(selection)
            repeat_resource_operand = self.checked_child_segment and self.task_bounded_repeat_resource_operand(selection)
            bounded_operand = self.checked_child_segment and (
                path_field_operand or repeat_resource_operand or self.task_bounded_reference_operand(selection)
            )
            frame_count = selection.bounded_frame_count
            first_frame = len(blocks) - frame_count
            split_selection = (bounded_operand and rules is not None and first_frame >= stop_depth
                               and (not tail or path_field_operand or repeat_resource_operand
                                    or location.spec[0] == 'ARRAY' and task_data_storage(location.spec)))
            if (split_selection and any(value.constant is UNKNOWN for value in selection.indices)
                    and self.resumable_task_path(blocks[:first_frame])):
                pending = blocks[-2] if frame_count == 2 else None
                plan = None
                if not stop_depth and not self.task_path_record_subscript(location, len(selection.indices)):
                    plan = self.checked_task_reference_indices(pending, selection, operands)
                if plan is not None:
                    checked, captured = plan
                    return self.run_task_reference_selection_paths(
                        blocks, flow, rules, selection, node, checked, captured,
                    )
                prefix = selection.indices[:-1]
                value = selection.indices[-1]
                staged, _ = self.stage_task_reference_selection(selection, pending)
                if (value.constant is UNKNOWN and integer_value_bounds(value) is not None
                        and all(type(index.constant) is int for index in prefix)
                        and self.resumable_task_operand(staged)):
                    # A helper may have written or paused before returning this
                    # value. Its captured range does not refine current storage.
                    captured = replace(value, guard_index_source=None)
                    return self.run_task_reference_index_value_paths(
                        blocks, flow, rules, selection, node, ((captured, flow.copy(), set(), {}),),
                        prefix=prefix, stop_depth=stop_depth,
                    )
            if len(selection.indices) < len(operands):
                operand = operands[len(selection.indices)]
                value = None
                if bounded_operand:
                    cases = self.checked_task_index_values(operand, flow)
                    if cases:
                        if len(cases) == 1 and type(cases[0][0].constant) is int:
                            (value, branch, required, _), = cases
                            self.require_task_branch_inputs(required)
                            flow.take(branch)
                        elif (split_selection
                              and all(type(index.constant) is int for index in selection.indices)
                              and self.resumable_task_path(blocks[:first_frame])):
                            return self.run_task_reference_index_value_paths(
                                blocks, flow, rules, selection, node, cases,
                                prefix=selection.indices, stop_depth=stop_depth,
                            )
                if value is None:
                    value = self.task_operand(operand, flow, scope, blocks, selection)
                if value is not None:
                    self.consume_task_value(blocks, flow, selection, value)
                return
            consumer = selection.consumer
            reading = selection.reading and not isinstance(consumer, (_TaskDataUninit, _TaskArrayLength))
            assigning = isinstance(consumer, _TaskAssignment) and selection.assignment is not None
            read_target = isinstance(consumer, (_TaskRead, _TaskPathRead))
            passing_reference = isinstance(consumer, _TaskArguments) and not selection.reading
            file_receiver = isinstance(consumer, _TaskFile) and consumer.key is None
            collection_query = isinstance(consumer, (_TaskPathQuery, _TaskQueueUninit))
            collection_value = isinstance(consumer, _TaskCollectionValue)
            allow_aggregate = (reading or read_target or passing_reference or file_receiver
                               or collection_query or collection_value)
            if self.checked_entry_segment and len(self.task_roots) == 1 and not tail and (allow_aggregate or assigning):
                shape = self.array_selection_shape(location, len(selection.indices), allow_aggregate=allow_aggregate)
                if shape is not None and any(value.constant is UNKNOWN for value in selection.indices):
                    blocks.pop()
                    if reading:
                        value = self.read_array_choices(location, shape, selection.indices, node, flow, False,
                                                        consumer=consumer)
                        if value.spec[0] in TASK_DATA_AGGREGATES:
                            self.checked_task_data_capture(value)
                        elif not value.complete:
                            raise _TaskOrderUnknown()
                        self.consume_task_value(blocks, flow, consumer, value)
                        return
                    cells = self.array_choice_cells(location, shape, selection.indices, node)
                    if cells is None or self.variable_path_storage(location, flow, False) is not True:
                        raise _TaskOrderUnknown()
                    if read_target:
                        target = cells[0].spec
                        if path_task_storage(target) or queue_task_storage(target):
                            self.run_task_resource_read_choices(blocks, flow, scope, selection, cells, operands)
                        elif isinstance(consumer, _TaskRead):
                            self.capture_task_read_choices(blocks, cells, flow)
                        else:
                            raise _TaskOrderUnknown()
                    elif passing_reference or file_receiver:
                        self.capture_task_reference_choices(blocks, flow, scope, consumer, cells, operands)
                    elif collection_query:
                        values = [self.task_selected_collection_query(cell, flow, consumer) for cell in cells]
                        self.consume_task_value(blocks, flow, consumer.consumer, _merged_value(values))
                    elif collection_value:
                        values = [self.capture_task_selected_collection(cell, selection.node, flow) for cell in cells]
                        value = self.merge_task_selected_values(values, cells[0].spec)
                        self.consume_task_value(blocks, flow, consumer.consumer, value)
                    else:
                        value = self.checked_task_scalar(cells[0].spec, selection.assignment, consumer.node)
                        self.write_array_choices(cells, value, flow, consumer.node)
                    return
            archived = None
            if (selection.path_generation is not None
                    and selection.path_generation != self.path_descriptor_generation(location, flow)):
                archived = self.retired_path_order(location, selection.path_generation, flow, False)
                if archived is None:
                    raise _TaskOrderUnknown()
            # A flat index list selects the PATH cell after all indices run.
            for position, value in enumerate(selection.indices, 1):
                index = value.constant
                if type(index) is not int:
                    raise _TaskOrderUnknown()
                if location.spec[0] == 'PATH':
                    borrow = (isinstance(selection.consumer, _TaskArguments) and not selection.reading
                              and position == len(selection.indices) and not tail)
                    location = self.select_task_path_record(location, index, node, flow, archived=archived, borrow=borrow)
                else:
                    location = self.index_child(location, index, node, flow)
                    if location is None:
                        raise _TaskOrderUnknown()
        if (tail and tail[0]['kind'] == 'index' and not location.retains_path_record
                and path_task_storage(location.root_spec) and not path_task_storage(location.spec)):
            location = self.retain_task_path_record(location, node, flow)
        blocks[-1] = replace(selection, location=location, selectors=tuple(tail), indices=(),
                             path_generation=None, read_record_field=record_field)

    @staticmethod
    def task_path_record_subscript(location, rank):
        dimensions, member = _array_dimensions(location.spec)
        return bool(member and member[0] == 'PATH' and rank == len(dimensions) + 1)

    @staticmethod
    def task_checked_data_assignment(assignment):
        return (assignment.port is None and assignment.spec[0] in TASK_DATA_AGGREGATES
                and assignment.node.get('data_assignment') is True and task_data_storage(assignment.spec))

    def task_checked_record_assignment(self, assignment):
        return assignment.spec[0] == 'STRUCTURE' and self.task_checked_data_assignment(assignment)

    def task_bounded_path_record_operand(self, selection):
        location, consumer = selection.location, selection.consumer
        if (not isinstance(consumer, (_TaskArguments, _TaskAssignment, _TaskPathService, TaskUsingFrame))
                or len(selection.selectors) != 1 or location.path_slot is not None or location.retains_path_record):
            return False
        index, = selection.selectors
        if index['kind'] != 'index' or not self.task_path_record_subscript(location, len(index['args']) - 1):
            return False
        if isinstance(consumer, _TaskAssignment):
            value = selection.assignment
            return self.task_checked_record_assignment(consumer) and (
                selection.reading or isinstance(value, _Value) and value.facts is not None
                and not value.whole_record_missing
            )
        if isinstance(consumer, _TaskPathService):
            return selection.reading and consumer.signature[len(consumer.values)] == ('i', 'PATH_NODE')
        if isinstance(consumer, TaskUsingFrame):
            return not selection.reading
        passing = 'value' if selection.reading else 'reference'
        return consumer.call['passing'][len(consumer.actuals)] == passing

    def task_bounded_array_operand(self, selection):
        if not selection.selectors:
            return False
        index, *tail = selection.selectors
        if index['kind'] != 'index':
            return False
        consumer, location = selection.consumer, selection.location
        using = isinstance(consumer, TaskUsingFrame)
        argument = isinstance(consumer, _TaskArguments) and consumer.ordinary_data_interface
        assignment = isinstance(consumer, _TaskAssignment) and self.task_checked_data_assignment(consumer)
        returning = selection.reading and isinstance(consumer, dict) and consumer['kind'] == 'return'
        writing = selection.reading and isinstance(consumer, _TaskWrite) and consumer.capturing_ordinary_aggregate
        capturing = (selection.reading and isinstance(consumer, _TaskRepeatCapture)
                     and self.resumable_task_repeat_capture(consumer))
        allow_aggregate = (using or bool(tail) or isinstance(consumer, _TaskDataUninit)
                           or assignment or returning or writing or capturing or (argument and not consumer.scalar_interface))
        rank = len(index['args']) - 1
        if self.array_selection_shape(location, rank, allow_aggregate=allow_aggregate) is None:
            return False
        if argument:
            return task_data_storage(location.spec) and self.resumable_task_arguments(consumer)
        if assignment or returning or writing or capturing:
            # Capture the data before subsequent operands run.
            value = selection.assignment
            return task_data_storage(location.spec) and (
                selection.reading or isinstance(value, _Value) and value.facts is not None
            )
        if selection.reading or isinstance(consumer, _TaskAssignment):
            return task_data_storage(location.spec) and self.resumable_task_data_access(selection)
        if selection.captures_for_counter or using and tail:
            # A fixed ordinary array can select a row or record before the final field is known.
            return task_data_storage(location.spec)
        if not using:
            return False
        dimensions, member = _array_dimensions(location.spec)
        return rank == len(dimensions) and ((member[0] == 'PATH' and member[2] is not None)
                                            or (member[0] in rt.RECORD_TYPES and task_data_storage(member)))

    def resumable_task_data_access(self, selection):
        consumer = selection.consumer
        if selection.reading:
            if isinstance(consumer, _TaskDataUninit):
                consumer = consumer.consumer
            return self.resumable_scalar_result(consumer)
        value = selection.assignment
        return (consumer.port is None and consumer.spec[0] in SCALARS
                and isinstance(value, _Value) and value.complete and not value.uninitialized)

    def task_bounded_path_field_operand(self, selection):
        location = selection.location
        if not selection.selectors or location.path_slot is not None:
            return False
        index, *tail = selection.selectors
        if index['kind'] != 'index':
            return False
        rank = len(index['args']) - 1
        kind = location.spec[0]
        if location.retains_path_record:
            # Ordinary ARRAY coordinates extend the captured record's key.
            if tail or self.array_selection_shape(location, rank, allow_retained_record=True) is None:
                return False
        else:
            if not path_task_storage(location.spec) or (kind == 'ARRAY' and selection.path_generation is not None):
                return False
            bank_rank = len(_array_dimensions(location.spec)[0])
            if not max(1, bank_rank) <= rank <= bank_rank + 1:
                return False
            fields = tail[:-1] if tail and tail[-1]['kind'] == 'index' else tail
            if not fields or any(field['kind'] != 'field' for field in fields):
                return False
        consumer = selection.consumer
        if selection.reading or isinstance(consumer, _TaskAssignment):
            return self.resumable_task_data_access(selection)
        if isinstance(consumer, _TaskPathService):
            return consumer.signature[len(consumer.values)] == ('o', 'INTEGER')
        if isinstance(consumer, TaskUsingFrame) or selection.captures_for_counter:
            return True
        return (isinstance(consumer, _TaskArguments) and consumer.scalar_interface
                and self.resumable_task_arguments(consumer))

    def task_bounded_repeat_resource_operand(self, selection):
        if selection.reading or not selection.selectors:
            return False
        node = selection.selectors[0]
        if node['kind'] != 'index':
            return False
        consumer, location = selection.consumer, selection.location
        collection = isinstance(consumer, _TaskCollectionValue)
        capture = consumer.consumer if collection else consumer
        if not isinstance(capture, _TaskRepeatCapture):
            return False
        resource = self.task_collection_bank_storage if collection else file_task_storage
        return (resource(location.spec)
                and self.array_selection_shape(location, len(node['args']) - 1, allow_aggregate=True) is not None
                and self.resumable_task_repeat_capture(capture))

    def task_bounded_reference_operand(self, selection):
        consumer = selection.consumer
        if isinstance(consumer, (_TaskPathQuery, _TaskQueueUninit, _TaskArrayLength)):
            return self.resumable_task_operand(selection)
        if self.task_bounded_path_record_operand(selection):
            return self.resumable_task_operand(selection)
        if self.task_bounded_array_operand(selection):
            return True
        if selection.reading:
            return False
        if isinstance(consumer, _TaskRead):
            return self.task_read_selection_storage(selection.location) and self.resumable_task_read(consumer)
        if isinstance(consumer, _TaskPathRead):
            spec = selection.location.spec
            return spec[0] == 'ARRAY' and path_task_storage(spec)
        if isinstance(consumer, _TaskPathService):
            passing, kind = consumer.signature[len(consumer.values)]
            spec = selection.location.spec
            if kind == 'PATH':
                return spec[0] == 'ARRAY' and path_task_storage(spec)
            return (passing, kind) == ('o', 'INTEGER') and spec[0] == 'ARRAY' and task_data_storage(spec)
        if selection.is_collection_assignment or isinstance(consumer, _TaskCollectionWrite):
            return self.task_collection_bank_storage(selection.location.spec)
        if isinstance(consumer, _TaskCollectionValue) and isinstance(consumer.consumer, _TaskArguments):
            return self.task_collection_bank_storage(selection.location.spec)
        if isinstance(consumer, _TaskFile):
            if consumer.key is None:
                return selection.checked_file_receiver or consumer.result_cases is None
            return (consumer.signature is not None and consumer.result_cases is None
                    and consumer.signature[len(consumer.values) + 1] == ('o', 'INTEGER'))
        if isinstance(consumer, _TaskServiceCall):
            name = consumer.call['value']
            passing, kind = consumer.signature[len(consumer.actuals)]
            if name in NAMED_FILE_SIGNATURES:
                return kind == 'FILE' or passing in ('o', 'r')
            spec = selection.location.spec
            if spec[0] != 'ARRAY':
                return False
            if name in QUEUE_SIGNATURES and passing in ('o', 'r'):
                return queue_task_storage(spec) if kind == 'QUEUE_TYPE' else task_data_storage(spec)
            if consumer.transfers_variable_storage and self.task_collection_bank_storage(spec):
                return True
            if name in NAMED_VARIABLE_CALLS or (consumer.bank_inputs is not None and passing == 'o'):
                return task_data_storage(spec)
        if isinstance(consumer, _TaskArguments):
            routine = self.plan['routines'][consumer.call['value']]
            _, spec = routine['parameters'][len(consumer.actuals)]
            return (rt.file_storage_type(tuple_spec(spec))
                    or (self.task_collection_bank_storage(selection.location.spec)
                        and (path_task_storage(spec) or queue_task_storage(spec))))
        return False

    def checked_task_index_values(self, operand, flow):
        """Evaluate a read-only operand with the live numeric and address facts."""
        if not (flow.integer_bounds or flow.real_bounds or flow.scalar_choices):
            return ()
        checked = self.task_guard_indices((operand,))
        if checked is None:
            return ()
        plan, calls, projections = checked
        if not plan[0]:
            return ()
        try:
            paths = self.task_guard_expression_paths(
                (operand,), plan, calls, projections, flow.copy(), set(), keep_numeric_bounds=True,
            )
            cases = []
            for (value,), branch, required, ranges in paths:
                if integer_value_bounds(value) is None or len(cases) == MAX_SERVICE_CASES:
                    return ()
                cases.append((value, branch, required, ranges))
        except (_TaskOrderUnknown, _GuardReadPending, _GuardSplitPending):
            return ()
        return cases

    def checked_task_reference_indices(self, pending, selection, operands):
        count = len(selection.indices)
        complete = count == len(operands)
        prefix = selection.indices[:-1]
        consumer = selection.consumer
        receiver = isinstance(consumer, _TaskFile) and consumer.key is None
        if (len(operands) > 1 and selection.indices[-1].constant is UNKNOWN
                and (not receiver or consumer.result_cases is None)
                and all(value.constant is not UNKNOWN for value in prefix)):
            if not complete:
                staged, pending = self.stage_task_reference_selection(selection, pending)
                frames = (staged,) if pending is None else (pending, staged)
                if not self.resumable_task_path(frames):
                    return None
            # Recheck only the index that just ran. Later indexes can change
            # its source, and earlier ones may already have had side effects.
            checked = self.task_guard_indices(operands[count - 1:count], allow_using=True)
            if checked is not None:
                return checked, prefix
        if complete and (not receiver or selection.checked_file_receiver):
            checked = self.task_guard_indices(operands, allow_using=True)
            if checked is not None:
                return checked, ()
        return None

    @staticmethod
    def stage_task_reference_selection(selection, pending):
        if pending is None:
            return selection, None
        if isinstance(selection.consumer, _TaskCollectionValue):
            # Keep the copy while advancing the pending argument or capture.
            captured = replace(selection.consumer, consumer=pending)
            return replace(selection, consumer=captured), pending
        if isinstance(pending, _TaskArguments):
            pending = replace(pending, checked_reference_selection=True)
        return replace(selection, consumer=pending), pending

    def run_task_reference_selection_paths(self, blocks, flow, rules, selection, node, checked, prefix):
        rank = len(selection.indices)
        retained_field = selection.location.retains_path_record and self.task_bounded_path_field_operand(selection)
        paths = self.task_guard_array_paths(
            selection.location, node, flow, set(), checked=checked, captured=prefix, rank=rank,
            allow_retained_record=retained_field,
        )
        return self.run_task_reference_selection_cases(blocks, flow, rules, selection, node, paths, rank, prefix)

    def run_task_reference_index_value_paths(self, blocks, flow, rules, selection, node, cases, *, prefix, stop_depth):
        rank = len(prefix) + 1
        root = selection.location
        if self.task_path_record_subscript(root, rank):
            # Direct subscripts keep their captured descriptor. A flat bank
            # subscript only loads the descriptor after every coordinate runs.
            pending = replace(selection, indices=prefix)
            return self.run_task_index_value_cases(blocks, flow, rules, pending, cases, stop_depth=stop_depth)
        retained_field = root.retains_path_record and self.task_bounded_path_field_operand(selection)
        shape = self.array_selection_shape(
            root, rank, allow_aggregate=True, allow_retained_record=retained_field,
        )
        if shape is None:
            raise _TaskOrderUnknown()
        paths = (
            (cell, branch, required)
            for value, candidate, required, ranges in cases
            for cell, branch, _ in self.task_guard_index_choices(root, shape, (*prefix, value), node, candidate, ranges)
        )
        return self.run_task_reference_selection_cases(
            blocks, flow, rules, selection, node, paths, rank, prefix, stop_depth=stop_depth,
        )

    def run_task_reference_selection_cases(self, blocks, flow, rules, selection, node, paths, rank, prefix, *, stop_depth=0):
        cases = []
        frame_count = selection.bounded_frame_count
        pending = blocks[-2] if frame_count == 2 else None
        selection, pending = self.stage_task_reference_selection(selection, pending)
        complete = rank == len(node['args']) - 1
        tail = selection.selectors[1:]
        for cell, branch, required in paths:
            if len(cases) == MAX_SERVICE_CASES:
                raise _TaskOrderUnknown()
            captured = [] if pending is None else [pending]
            if complete:
                bound = replace(selection, location=cell, selectors=tail, indices=())
                if tail or pending is None:
                    # Later selectors and standalone captures finish in the enclosing continuation.
                    captured.append(bound)
                else:
                    self.finish_task_selection(captured, branch, bound)
            else:
                # A flat index list selects storage only after all its
                # expressions have run. Retain the number, not a row reference.
                index = _Value(cell.parts[-1][1], spec=['INTEGER'])
                captured.append(replace(selection, indices=(*prefix, index)))
            cases.append((tuple(captured), branch, required))
        if not cases:
            raise _TaskOrderUnknown()
        # Keep the selected descriptor or output cell paired with its flow
        # before any remaining operands run.
        del blocks[-frame_count:]
        return self.run_task_selection_continuations(blocks, flow, rules, cases, stop_depth=stop_depth)

    def run_task_selection_continuations(self, blocks, flow, rules, cases, *, stop_depth):
        if len(cases) == 1:
            return self.run_task_outcomes(blocks, flow, rules, None, cases)
        if stop_depth:
            # The surrounding branch owns this continuation's stopping point.
            self.run_task_branches(blocks, flow, rules, cases, stop_depth=stop_depth)
            del blocks[stop_depth:]
            return None
        return self.run_task_paths_to_boundary(blocks, flow, rules, cases)

    def select_task_path_record(self, path, index, node, flow, *, archived, borrow):
        count = len(archived.nodes) if archived is not None else self.known_path_count(path, flow, False)
        minimum = 0 if path.spec[2] is not None and self.allows_path_header_subscript(node, path.spec) else 1
        if count is None or not minimum <= index <= count:
            raise _TaskOrderUnknown()
        record = (self.retired_path_child(path, index, node, flow, archived) if archived is not None
                  else self.index_child(path, index, node, flow))
        record = self.checked_task_selection(record)
        if borrow or archived is not None:
            self.remember_task_path_record(record, node, flow, archived=archived)
        if borrow:
            return self.borrow_path_record(path, index, record, flow, archived=archived)
        if archived is not None:
            return replace(record, retains_path_record=True)
        return record

    def task_data_uninitialized(self, loc, node, flow):
        if loc.spec[0] in SCALARS:
            if self.leaf_uninitialized(loc, flow):
                return True
            return False if loc.key in flow.defined else UNKNOWN
        if (loc.path_slot is not None
                or not (task_data_storage(loc.root_spec) or path_task_storage(loc.root_spec))
                or flow.opaque or flow.task_order_unknown):
            raise _TaskOrderUnknown()
        leaves = self.leaves(loc)
        if leaves is None:
            raise _TaskOrderUnknown()
        # Collect storage facts without registering a value read. Runtime UNINIT
        # also checks the validity of initialized fields, even in a partial record.
        facts = {
            leaf.parts[len(loc.parts):]: self.storage_read_fact(
                leaf, flow, leaf.key in flow.defined, uninitialized=self.leaf_uninitialized(leaf, flow))
            for leaf in leaves
        }
        return self.checked_data_uninit_state(_Value(spec=loc.spec, facts=facts), node.get('line'))

    def checked_data_uninit_state(self, value, line):
        try:
            result = data_uninit_state(value, line, tick=self.tick)
        except (rt.KarelRuntimeError, TypeError, ValueError):
            raise _TaskOrderUnknown() from None
        if result is UNKNOWN:
            raise _TaskOrderUnknown()
        return result

    def task_queue_snapshot_uninit(self, value):
        queue = self.checked_task_queue_value(['QUEUE_TYPE'], value)
        return _queue_uninit_value(queue.cells[0][1])

    def finish_task_selection(self, blocks, flow, selection):
        loc, consumer = selection.location, selection.consumer
        passing_slot = (isinstance(consumer, (_TaskArguments, TaskUsingFrame))
                        and not selection.reading and loc.path_slot is not None)
        if not passing_slot and self.variable_path_storage(loc, flow, False) is not True:
            raise _TaskOrderUnknown()
        if isinstance(consumer, _TaskDataUninit):
            missing = self.task_data_uninitialized(loc, selection.node, flow)
            self.consume_task_value(blocks, flow, consumer.consumer, _Value(missing, spec=['BOOLEAN']))
        elif selection.reading:
            if isinstance(consumer, _TaskArrayLength):
                if task_resource_storage(loc.spec):
                    self.checked_task_resource_schema(loc.spec)
                value = _Value(spec=loc.spec)
            else:
                value = self.read_task_selected_value(loc, selection.node, flow, consumer, not self.checked_entry_segment)
            if (isinstance(consumer, dict) and consumer['kind'] == 'select' and loc.spec[0] in SCALARS
                    and loc.path_slot is None and not loc.retains_path_record and not path_task_storage(loc.root_spec)):
                # Keep the cell selected by the original subscripts. A label
                # can change those subscripts before the CASE body is entered.
                self.start_task_branch(blocks, flow, consumer, value, source_cell=loc)
            else:
                self.consume_task_value(blocks, flow, consumer, value)
        elif isinstance(consumer, _TaskRepeatCapture):
            self.consume_task_value(blocks, flow, consumer, loc)
        elif isinstance(consumer, TaskUsingFrame):
            loc = self.capture_task_using_reference(loc, selection.node, flow)
            blocks[-1] = replace(consumer, bindings=(*consumer.bindings, loc))
        elif isinstance(consumer, _TaskServiceCall) and consumer.call['value'] in NAMED_FILE_SIGNATURES:
            _, kind = consumer.signature[len(consumer.actuals)]
            if kind == 'STRING_ARRAY':
                if self.catalog_buffer(loc) is None:
                    raise _TaskOrderUnknown()
            elif loc.spec != [kind]:
                raise _TaskOrderUnknown()
            self.consume_task_value(blocks, flow, consumer, loc.key if kind == 'FILE' else loc)
        elif isinstance(consumer, _TaskServiceCall) and consumer.call['value'] in NAMED_VARIABLE_CALLS:
            passing, kind = consumer.signature[len(consumer.actuals)]
            whole_path = (kind == 'VARIABLE' and path_task_storage(loc.spec) and path_task_storage(loc.root_spec)
                          and loc.path_slot is None and not loc.retains_path_record)
            queue = kind == 'VARIABLE' and queue_task_storage(loc.root_spec) and queue_task_storage(loc.spec)
            if (not (whole_path or queue or task_data_storage(loc.root_spec) and task_data_storage(loc.spec))
                    or not self.ordinary_variable_output(loc, selection.node, alias=passing == 'o')
                    or kind == 'INTEGER' and loc.spec != ['INTEGER']):
                raise _TaskOrderUnknown()
            actual = self.capture_variable_storage(loc, selection.node, flow, False) if passing == 'i' else loc
            if passing == 'i' and (whole_path and not self.has_path_snapshot(actual.value)
                                   or queue and actual.queue is None):
                raise _TaskOrderUnknown()
            blocks[-1] = replace(consumer, actuals=(*consumer.actuals, actual))
        elif isinstance(consumer, (_TaskArguments, _TaskServiceCall)):
            if isinstance(consumer, _TaskArguments):
                if path_task_storage(loc.root_spec):
                    if path_task_storage(loc.spec):
                        index = len(consumer.actuals)
                        _, expected = self.plan['routines'][consumer.call['value']]['parameters'][index]
                        if not path_task_storage(expected):
                            raise _TaskOrderUnknown()
                    elif not (loc.retains_path_record or passing_slot):
                        loc = self.retain_task_path_record(loc, selection.node, flow)
                if task_resource_storage(loc.spec):
                    self.checked_task_resource_schema(loc.spec)
            blocks[-1] = replace(consumer, actuals=(*consumer.actuals, loc))
        elif isinstance(consumer, _TaskPathService):
            passing, kind = consumer.signature[len(consumer.values)]
            if loc.spec[0] != kind:
                raise _TaskOrderUnknown()
            generation = consumer.source_generation
            if passing == 'i':
                generation = self.path_descriptor_generation(loc, flow)
                if generation is None:
                    raise _TaskOrderUnknown()
            blocks[-1] = replace(consumer, values=(*consumer.values, loc), source_generation=generation)
        elif isinstance(consumer, _TaskPathAssignment):
            self.finish_task_path_assignment(blocks, flow, loc, selection)
        elif isinstance(consumer, _TaskQueueAssignment):
            value = self.checked_task_queue_value(loc.spec, selection.assignment)
            self.capture_task_queue_value(loc, consumer.node, flow)
            self.publish_task_queue_value(loc, value, flow)
        elif isinstance(consumer, _TaskCollectionValue):
            value = self.capture_task_selected_collection(loc, selection.node, flow)
            self.consume_task_value(blocks, flow, consumer.consumer, value)
        elif isinstance(consumer, (_TaskPathQuery, _TaskQueueUninit)):
            value = self.task_selected_collection_query(loc, flow, consumer)
            self.consume_task_value(blocks, flow, consumer.consumer, value)
        elif isinstance(consumer, _TaskFile):
            if consumer.key is None and loc.spec == ['FILE']:
                self.consume_task_value(blocks, flow, consumer, loc)
            elif consumer.key is not None and loc.spec == ['INTEGER']:
                blocks[-1] = replace(consumer, values=(*consumer.values, loc))
            else:
                raise _TaskOrderUnknown()
        elif isinstance(consumer, _TaskRead):
            _, root = _array_dimensions(loc.root_spec)
            _, terminal = _array_dimensions(loc.spec)
            if terminal and terminal[0] == 'QUEUE_TYPE':
                leaves = self.capture_task_queue_read(loc, selection.node, flow)
                blocks[-1] = replace(consumer, leaves=leaves)
                return
            if root and root[0] == 'PATH':
                records = self.path_transfer_records(loc, selection.node, flow, False) if terminal[0] == 'PATH' else [loc]
            elif task_data_storage(loc.root_spec):
                records = [loc]
            else:
                raise _TaskOrderUnknown()
            if not records:
                raise _TaskOrderUnknown()
            self.capture_task_read_leaves(blocks, records, flow, record_field=selection.read_record_field)
        elif isinstance(consumer, _TaskPathRead):
            if loc.spec[0] != 'PATH':
                raise _TaskOrderUnknown()
            blocks[-1] = replace(consumer, location=loc)
        elif isinstance(consumer, _TaskCollectionWrite):
            expected, terminal = _array_dimensions(consumer.schema)
            actual, member = _array_dimensions(loc.spec)
            if (terminal != member or len(expected) != len(actual)
                    or any(size is not None and size != extent for size, extent in zip(expected, actual))):
                raise _TaskOrderUnknown()
            generation = self.path_descriptor_generation(loc, flow) if consumer.bounds else None
            if consumer.bounds and (loc.spec[0] != 'PATH' or generation is None):
                raise _TaskOrderUnknown()
            blocks[-1] = replace(consumer, location=loc, generation=generation)
        elif isinstance(consumer, _TaskAssignment):
            value = selection.assignment
            if consumer.spec[0] in TASK_DATA_AGGREGATES:
                conversion = consumer.node.get('data_assignment_conversion')
                if conversion and conversion[0] == 'receiver':
                    value = self.convert_task_data(conversion[0], loc.spec, value, consumer.node, conversion[2])
                if self.task_data_schema(loc.spec) != tuple_spec(value.spec):
                    raise _TaskOrderUnknown()
            else:
                value = self.checked_task_scalar(loc.spec, value, consumer.node)
            shaped_record = (self.task_checked_record_assignment(consumer) and self.whole_path_record(loc)
                             and value.facts is not None and not value.whole_record_missing)
            self.write(loc, value, flow, consumer.node, shaped_record=shaped_record)
        else:
            local_owner = self.frames[-1]['owner'] if self.frames else None
            owned = (('variable', self.program), ('local', local_owner))
            if loc.spec[0] not in INTEGRAL_TYPES:
                raise _TaskOrderUnknown()
            if self.checked_entry_segment and consumer['for_guard'] is not None:
                if not self.check_entry_for_guard(consumer, flow, selected=loc):
                    return
            elif (loc.kind, loc.owner) not in owned and not (
                    loc.kind == 'local' and any(scope.owner == loc.owner for scope in self.task_using_scopes())):
                raise _TaskOrderUnknown()
            if loc.retains_path_record:
                dimensions, path_spec = _array_dimensions(loc.root_spec)
                path = replace(loc, parts=loc.parts[:len(dimensions)], spec=path_spec)
                if self.path_service_overlap(path, loc, flow, False) is not True:
                    raise _TaskOrderUnknown()
                root = replace(loc, parts=(), spec=loc.root_spec)
                self.checked_task_path_layout(root, consumer, flow)
            blocks.append(_TaskForHeader(consumer, loc))

    def next_task_result_selection(self, blocks, flow, scope, selection, *, rules, stop_depth):
        self.tick()
        node, values = selection.node, selection.values
        operands = node['args']
        index = len(values)
        can_split = (self.checked_child_segment and rules is not None and values
                     and values[0].spec and values[0].spec[0] in ('ARRAY', 'PATH')
                     and self.resumable_task_operand(selection)
                     and self.resumable_task_path(blocks[:-1]))
        if can_split and index > 1 and values[-1].constant is UNKNOWN:
            return self.run_task_captured_index_cases(blocks, flow, rules, selection, stop_depth=stop_depth)
        if not values:
            value = self.task_data_operand(operands[0], flow, scope, blocks, selection)
        elif index < len(operands):
            if can_split:
                cases = self.checked_task_index_values(operands[index], flow)
                if cases:
                    return self.run_task_index_value_cases(blocks, flow, rules, selection, cases, stop_depth=stop_depth)
            value = self.task_operand(operands[index], flow, scope, blocks, selection)
        else:
            value = values[0]
            target = self.task_result_selection_consumer(selection)
            detached_reference = isinstance(target, _TaskArguments) and len(target.actuals) in target.detached_references
            if node['kind'] == 'field':
                if detached_reference and (not value.spec or value.spec[0] not in ('STRUCTURE', 'PATH')):
                    # Specialized fields can validate or update other fields on a write.
                    raise _TaskOrderUnknown()
                value = self.checked_task_result_member(value, 'field', node['value'], node)
            else:
                # Each flat subscript is evaluated before any bounds are checked.
                for subscript in values[1:]:
                    if type(subscript.constant) is not int:
                        raise _TaskOrderUnknown()
                    value = self.checked_task_result_member(value, 'index', subscript.constant, node)
            if value.spec[0] in SCALARS and value.uninitialized:
                if not (isinstance(selection.consumer, _TaskDataUninit)
                        or detached_reference and selection.consumer is target):
                    raise _TaskOrderUnknown()
            blocks.pop()
            self.consume_task_value(blocks, flow, selection.consumer, value)
            return
        if value is not None:
            self.consume_task_value(blocks, flow, selection, value)

    def checked_task_result_member(self, value, kind, selector, node):
        if isinstance(value, _Location):
            if kind != 'index' or value.spec[0] != 'ARRAY' or not rt.file_storage_type(tuple_spec(value.spec)):
                raise _TaskOrderUnknown()
            member = self.child(value, kind, selector, node)
            if member is None:
                raise _TaskOrderUnknown()
            return member
        if isinstance(value, _TaskQueueValue):
            if kind != 'index' or value.spec[0] != 'ARRAY':
                raise _TaskOrderUnknown()
            location = _Location('local', self.program, 'queue result', spec=value.spec)
            member = self.child(location, 'index', selector, node)
            if member is None:
                raise _TaskOrderUnknown()
            self.tick(len(value.cells))
            cells = tuple((parts[1:], queue) for parts, queue in value.cells if parts[:1] == member.parts)
            if not cells:
                raise _TaskOrderUnknown()
            return _TaskQueueValue(member.spec, cells)
        self.tick(len(value.facts or ()))
        if value.spec and value.spec[0] == 'PATH':
            if kind == 'index':
                if selector == 0 and not self.allows_path_header_subscript(node, value.spec):
                    raise _TaskOrderUnknown()
                result = self.select_result_record(value, selector, node)
            else:
                header = self.select_result_record(value, 0, node)
                result = self.select_result_member(header, kind, selector, node)
        else:
            result = self.select_result_member(value, kind, selector, node)
        if not result.spec or not (result.spec[0] in TASK_ROUTINE_VALUES or path_task_storage(result.spec)):
            raise _TaskOrderUnknown()
        return result

    def next_task_array_length(self, blocks, flow, scope, length, *, rules, stop_depth):
        self.tick()
        operands, values = length.node['args'], length.values
        if (values and len(operands) == 2 and self.checked_child_segment and rules is not None
                and self.resumable_task_operand(length) and self.resumable_task_path(blocks[:-1])):
            if len(values) == 1:
                cases = self.checked_task_index_values(operands[1], flow)
                if cases:
                    return self.run_task_index_value_cases(blocks, flow, rules, length, cases, stop_depth=stop_depth)
            elif values[1].constant is UNKNOWN:
                return self.run_task_captured_index_cases(blocks, flow, rules, length, stop_depth=stop_depth)
        if not values:
            array = operands[0]
            schema = scope.reference_schema(array, staged=True)
            if schema and schema[0] == 'ARRAY':
                self.start_task_selection(blocks, flow, array, length, reading=True)
                return
            value = self.task_data_operand(array, flow, scope, blocks, length)
        elif len(values) < len(operands):
            value = self.task_operand(operands[1], flow, scope, blocks, length)
        else:
            value = self.checked_task_array_length(*values)
            blocks.pop()
            self.consume_task_value(blocks, flow, length.consumer, value)
            return
        if value is not None:
            self.consume_task_value(blocks, flow, length, value)

    def checked_task_array_length(self, array, dimension=None):
        actual = array.spec
        spec = tuple_spec(actual) if task_resource_storage(actual) else self.task_data_schema(actual)
        if spec[0] != 'ARRAY':
            raise _TaskOrderUnknown()
        dimensions = rt.array_shape(spec) if dimension is None else rt.array_dimensions(spec)
        axis = 1 if dimension is None else dimension.constant
        if type(axis) is not int or not 1 <= axis <= len(dimensions):
            raise _TaskOrderUnknown()
        return _Value(dimensions[axis - 1], spec=['INTEGER'])

    def next_task_expression(self, blocks, flow, rules, scope, expression):
        self.tick()
        node, values = expression.node, expression.values
        kind, operator, operands = node['kind'], node['value'], node['args']
        if kind == 'binary' and operator in ('AND', 'OR'):
            evaluation = node.get('evaluation')
            if evaluation not in ('short-circuit', 'eager'):
                raise _TaskOrderUnknown()
            if values and evaluation == 'short-circuit':
                left = values[0].constant
                if type(left) is not bool:
                    raise _TaskOrderUnknown()
                if left == (operator == 'OR'):
                    self.finish_task_expression(blocks, flow, expression, values[0])
                    return
        if len(values) < len(operands):
            operand = operands[len(values)]
            checked = self.task_predicate_operand_guard(blocks, scope, expression, operand)
            if checked is not None:
                base, consumer, guard = checked
                paths = guard_paths(guard, flow, set(), self.task_guard_read, self.tick)
                cases = [((_TaskPredicateValue(expression, _Value(value, spec=['BOOLEAN'])),), branch, required)
                         for value, branch, required in islice(paths, MAX_SERVICE_CASES + 1)]
                call = self.task_predicate_call(blocks, file_only=True)
                if call is not None:
                    return self.run_task_predicate_returns(blocks, flow, rules, cases, *call)
                return self.run_task_predicate_continuation(blocks, flow, scope, base, consumer, cases)
            value = self.task_operand(operand, flow, scope, blocks, expression)
            if value is not None:
                self.consume_task_value(blocks, flow, expression, value)
            return
        if kind == 'call':
            value = self.checked_task_builtin(node, values)
        else:
            value = values[0] if kind == 'group' else self.checked_task_operator(node, values)
        self.finish_task_expression(blocks, flow, expression, value)

    def task_predicate_operand_guard(self, blocks, scope, expression, operand):
        node = expression.node
        if (scope is None or node['kind'] != 'binary' or node['value'] not in ('AND', 'OR')
                or node.get('evaluation') != 'short-circuit'):
            return None
        destination = self.task_predicate_destination(blocks, len(blocks), expression)
        if destination is None:
            return None
        base, consumer = destination
        if isinstance(consumer, dict) and consumer['kind'] == 'return':
            return None
        if blocks[base].result_cases is None:
            other = node['args'][1 - len(expression.values)]
            while other['kind'] == 'group' or other['kind'] == 'unary' and other['value'] == 'NOT':
                other = other['args'][0]
            if scope.scalar_routine_call(other) is None:
                return None
        guard = self.task_guard(operand, scope)
        return (base, consumer, guard) if guard is not None else None

    def finish_task_expression(self, blocks, flow, expression, value):
        blocks.pop()
        if expression.result_cases is not None:
            self.collect_task_predicate_value(expression.result_cases, expression.consumer, value, flow)
        else:
            self.consume_task_value(blocks, flow, expression.consumer, value)

    def checked_task_builtin(self, node, values):
        result = self.scalar_builtin_result(node, values)
        if not result.complete or result.constant is UNKNOWN and all(value.constant is not UNKNOWN for value in values):
            raise _TaskOrderUnknown()
        return result

    def checked_task_builtin_argument(self, node, index, value):
        if not value.complete or value.uninitialized or value.spec and value.spec[0] not in SCALARS:
            raise _TaskOrderUnknown()
        expected = BUILTIN_SIGNATURES[node['value']][0][index]
        # The compiler widens INTEGER operands to REAL before evaluating the next argument.
        if expected == 'REAL' and type(value.constant) is int:
            try:
                with rt._numeric_scope('pythonic'):
                    widened = rt.real(value.constant, node['args'][index].get('line'))
            except rt.KarelRuntimeError:
                raise _TaskOrderUnknown() from None
            return _Value(widened, spec=['REAL'])
        return value

    def capture_task_expression_value(self, blocks, expression, value):
        node = expression.node
        if node['kind'] == 'call':
            value = self.checked_task_builtin_argument(node, len(expression.values), value)
        pending = blocks[-1]
        if not isinstance(pending, _TaskExpression) or pending.node is not node:
            raise _TaskOrderUnknown()
        blocks[-1] = replace(pending, values=(*pending.values, value))

    def checked_task_operator(self, node, values):
        if any(value.uninitialized or value.spec and value.spec[0] not in SCALARS for value in values):
            raise _TaskOrderUnknown()
        operands = tuple(value.constant for value in values)
        if any(value is UNKNOWN for value in operands):
            return bounded_operator_result(node['value'], values) or _Value(
                complete=all(value.complete for value in values),
            )
        if any(type(value) not in (bool, int, float, str) for value in operands):
            raise _TaskOrderUnknown()
        operation = rt.unary if node['kind'] == 'unary' else rt.binary
        try:
            with rt._numeric_scope('pythonic'):
                result = operation(node['value'], *operands, node.get('line'))
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        if type(result) is str and len(result) > 254:
            raise _TaskOrderUnknown()
        return _Value(result)

    @staticmethod
    def task_path_node_size(schema):
        try:
            size = rt.integer(path_node_size(tuple_spec(schema or rt.PREDEFINED_STRUCTURES['STD_PTH_NODE'])))
        except (rt.KarelRuntimeError, TypeError, ValueError, IndexError, RecursionError):
            raise _TaskOrderUnknown() from None
        return _Value(size, spec=['INTEGER'])

    def task_selected_collection_query(self, loc, flow, query):
        if isinstance(query, _TaskPathQuery) and loc.spec[0] == 'PATH':
            if query.node_size:
                return self.task_path_node_size(self.path_node_schema(loc))
            length = self.path_length_value(loc, flow, False)
            if length is not None:
                return length
        elif isinstance(query, _TaskQueueUninit) and loc.spec == ['QUEUE_TYPE']:
            return self.task_queue_uninit_value(loc, flow, load_storage=True)
        raise _TaskOrderUnknown()

    def task_path_snapshot_query(self, value, *, node_size):
        if not value.spec or value.spec[0] != 'PATH' or value.path_records is None:
            raise _TaskOrderUnknown()
        if node_size:
            return self.task_path_node_size(value.spec[1])
        count = len(value.path_records) - int(value.spec[2] is not None)
        return _Value(count, spec=['INTEGER'])

    def task_index_choice_flows(self, cells, operands, flow):
        # A later computed index may change an earlier index variable.
        selectors = []
        for offset, index in enumerate(reversed(operands), 1):
            while index['kind'] == 'group':
                index = index['args'][0]
            if index['kind'] not in ('name', 'literal', 'predefined'):
                break
            selector = self.task_select_location(index, flow)
            if selector is not None and selector.spec[0] in INTEGRAL_TYPES:
                selectors.append((offset, selector))
        for cell in cells:
            branch = flow.copy()
            for offset, selector in reversed(selectors):
                self.refine_task_branch_value(branch, selector, (cell.parts[-offset][1],))
            yield cell, branch

    def capture_task_reference_choices(self, blocks, flow, scope, pending, cells, operands):
        receiver_spec = cells[0].spec
        argument = isinstance(pending, _TaskArguments)
        if argument:
            if task_resource_storage(receiver_spec):
                self.checked_task_resource_schema(receiver_spec)
            elif not task_data_storage(receiver_spec):
                raise _TaskOrderUnknown()
            spec = self.plan['routines'][pending.call['value']]['result']
        else:
            if receiver_spec != ['FILE']:
                raise _TaskOrderUnknown()
            spec = ['BOOLEAN'] if pending.node.get('value') == 'UNINIT' else ['INTEGER']

        def captured(cell, consumer):
            if argument:
                return replace(pending, actuals=(*pending.actuals, cell), consumer=consumer)
            return replace(pending, key=cell.key, consumer=consumer)

        if len(cells) == 1:
            blocks[-1] = captured(cells[0], pending.consumer)
            return
        if pending.consumer is not None and (not spec or not (
                task_data_storage(spec) or path_task_storage(spec) or queue_task_storage(spec))):
            raise _TaskOrderUnknown()
        results = _TaskCallResults() if pending.consumer is not None else None
        blocks.pop()
        arms = (((captured(cell, results),), branch, set())
                for cell, branch in self.task_index_choice_flows(cells, operands, flow))
        self.run_task_branches(blocks, flow, scope, arms)
        if results is not None:
            if len(results.values) != len(cells):
                raise _TaskOrderUnknown()
            value = self.merge_task_selected_values(results.values, spec)
            self.consume_task_value(blocks, flow, pending.consumer, value)

    def merge_task_selected_values(self, values, spec):
        concrete = values[0].spec
        if (spec[0] in TASK_DATA_AGGREGATES or task_resource_storage(spec)) and any(
                value.spec != concrete for value in values):
            raise _TaskOrderUnknown()
        if queue_task_storage(spec):
            if any(len(value.cells) != len(values[0].cells) for value in values):
                raise _TaskOrderUnknown()
            cells = []
            for entries in zip(*(value.cells for value in values), strict=True):
                parts, state = entries[0]
                for other_parts, other in entries[1:]:
                    if parts != other_parts:
                        raise _TaskOrderUnknown()
                    # Detached copies have no caller-owned queue generation or buffer.
                    state = self.join_task_branch_queue(state, other, detached=True)
                    if state is UNKNOWN:
                        raise _TaskOrderUnknown()
                cells.append((parts, state))
            return _TaskQueueValue(concrete, tuple(cells))
        if spec[0] in TASK_DATA_AGGREGATES:
            self.tick(sum(len(value.facts) for value in values))
        value = _merged_value(values, spec)
        return self.checked_task_path_value(spec, value) if path_task_storage(spec) else value

    def task_selects_detached_result_storage(self, operand, expected):
        # Routine ARRAY and PATH results own their selected storage.
        if operand['kind'] not in ('field', 'index') or not file_selector_result(expected):
            return False
        receiver = operand['args'][0]
        while receiver['kind'] in ('group', 'field', 'index'):
            self.tick()
            receiver = receiver['args'][0]
        if receiver['kind'] not in ('name', 'call') or not self.selects_routine_result(receiver):
            return False
        result = self.plan['routines'].get(receiver['value'], {}).get('result')
        return bool(result and result[0] in ('ARRAY', 'PATH') and file_selector_result(result))

    def start_task_arguments(self, blocks, call, consumer):
        routine = self.plan['routines'][call['value']]
        result = routine['result']
        # Keep the caller's interface available even while an argument
        # routine is running in another module.
        scalar_result = result is None or result[0] in SCALARS
        scalar_interface = scalar_result and all(spec[0] in SCALARS for _, spec in routine['parameters'])
        ordinary_data_interface = scalar_interface or (
            scalar_result and all(task_data_storage(spec) for _, spec in routine['parameters'])
        )
        detached_references = frozenset(
            index for index, ((_, spec), passing, operand) in enumerate(
                zip(routine['parameters'], call['passing'], call['args']))
            if passing == 'reference' and self.task_selects_detached_result_storage(operand, spec)
        )
        detached_value_interface = (
            (not scalar_interface or bool(detached_references)) and (result is None or file_selector_result(result))
            and all(passing == 'value' and file_selector_result(spec)
                    or passing == 'reference' and (
                        spec[0] in SCALARS or task_resource_storage(spec) or index in detached_references)
                    for index, ((_, spec), passing) in enumerate(zip(routine['parameters'], call['passing'])))
        )
        blocks.append(_TaskArguments(call, consumer, scalar_interface=scalar_interface,
                                     ordinary_data_interface=ordinary_data_interface,
                                     detached_value_interface=detached_value_interface,
                                     detached_references=detached_references))

    def next_task_argument(self, blocks, flow, scope, arguments):
        self.tick()
        call, actuals = arguments.call, arguments.actuals
        index = len(actuals)
        if index == len(call['args']):
            blocks.pop()
            references = [item for item in actuals if isinstance(item, _Location)]
            prepared = self.bind_routine(call['value'], call, actuals, references, flow,
                                         statement_call=arguments.consumer is None, staged=True,
                                         detached_references=arguments.detached_references)
            if prepared is None:
                raise _TaskOrderUnknown()
            self.plan, routine, frame = prepared
            self.frames.append(frame)
            invocation = _TaskRoutine(frame, arguments.consumer, return_cases=arguments.result_cases)
            blocks.extend((invocation, (routine['body'], 0)))
            return

        operand = call['args'][index]
        _, expected = self.plan['routines'][call['value']]['parameters'][index]
        if (str(index) in call.get('geometry_arguments', {})
                and str(index) not in call.get('data_arguments', {})):
            raise _TaskOrderUnknown()
        if index in arguments.detached_references:
            blocks.append(_TaskResultSelection(operand, arguments))
            return
        if (path_task_storage(expected) or queue_task_storage(expected)) and call['passing'][index] == 'value':
            self.start_task_collection_value(blocks, flow, scope, operand, arguments)
            return
        if call['passing'][index] == 'reference':
            if expected == ['FILE']:
                alias = scope.predefined_file_alias(operand)
                if alias is not None:
                    flow.task_file_outputs = self.capture_task_file(flow, alias, operand)
                    location = _Location('predefined-file', '', alias, spec=['FILE'], root_spec=['FILE'])
                    blocks[-1] = replace(arguments, actuals=(*actuals, location))
                    return
            schema = scope.reference_schema(operand, staged=True)
            if task_resource_storage(expected):
                if not task_resource_storage(schema):
                    raise _TaskOrderUnknown()
            elif not schema or schema[0] not in TASK_ROUTINE_VALUES or task_resource_storage(schema):
                raise _TaskOrderUnknown()
            self.start_task_selection(blocks, flow, operand, arguments)
            return
        if expected[0] in TASK_DATA_AGGREGATES:
            value = self.task_data_operand(operand, flow, scope, blocks, arguments)
        else:
            value = self.task_operand(operand, flow, scope, blocks, arguments)
        if value is not None:
            self.consume_task_value(blocks, flow, arguments, value)

    def capture_task_argument(self, blocks, arguments, value, flow):
        pending = blocks[-1]
        call = arguments.call
        if not isinstance(pending, _TaskArguments) or pending.call is not call:
            raise _TaskOrderUnknown()
        index = len(pending.actuals)
        _, spec = self.plan['routines'][call['value']]['parameters'][index]
        if index in pending.detached_references:
            # The result's selected storage has no caller alias. Keep its exact
            # schema and let frame entry check reference compatibility.
            if isinstance(value, _Value) and value.spec:
                if path_task_storage(value.spec):
                    self.checked_task_path_value(value.spec, value)
                elif value.spec[0] not in SCALARS:
                    self.checked_task_data_capture(value)
            elif not isinstance(value, _TaskQueueValue):
                raise _TaskOrderUnknown()
            checked = value
        elif queue_task_storage(spec):
            checked = self.checked_task_queue_value(spec, value)
        elif path_task_storage(spec):
            checked = self.checked_task_path_boundary(spec, value, call['args'][index], flow)
        elif spec[0] in TASK_DATA_AGGREGATES:
            conversion = call.get('data_arguments', {}).get(str(index))
            if conversion is not None:
                value = self.convert_task_data(conversion[0], spec, value, call['args'][index], conversion[1])
            checked = self.checked_task_data_value(spec, value)
        else:
            checked = self.checked_task_scalar_argument(spec, value, call['args'][index])
        blocks[-1] = replace(pending, actuals=(*pending.actuals, checked))

    def checked_task_scalar_argument(self, spec, value, node):
        if spec[0] == 'STRING':
            if type(value.constant) is str and len(value.constant) > 254:
                raise _TaskOrderUnknown()
            if spec[1] is None:
                spec = ['STRING', 254]
        return self.checked_task_scalar(spec, value, node)

    def return_from_task_routine(self, blocks, flow, node, value):
        spec = self.frames[-1]['result']
        if (value is None) != (spec is None) or flow.stopped or flow.opaque:
            raise _TaskOrderUnknown()
        # The return expression is evaluated and checked before loop cleanup.
        if spec is not None:
            if queue_task_storage(spec) or path_task_storage(spec):
                value = (self.checked_task_queue_value(spec, value) if queue_task_storage(spec)
                         else self.checked_task_path_boundary(spec, value, node, flow))
                if spec[0] == 'ARRAY':
                    resolved = _array_value_schema(spec, value.spec)
                    if resolved is None:
                        raise _TaskOrderUnknown()
                    value = replace(value, spec=resolved)
            elif spec[0] in TASK_DATA_AGGREGATES:
                conversion = node.get('data_return')
                if conversion is not None:
                    value = self.convert_task_data(conversion[0], spec, value, node, conversion[1])
                value = self.checked_task_data_value(spec, value, result=True)
            else:
                value = self.checked_task_scalar(spec, value, node, result=True)
        while not isinstance(blocks[-1], _TaskRoutine):
            self.tick()
            frame = blocks.pop()
            if isinstance(frame, TaskLoopFrame) and frame.counter is not None:
                self.clear_task_counter(frame.counter, frame.node, flow)
            elif isinstance(frame, TaskUsingFrame):
                self.close_task_using(flow, frame)
        blocks[-1] = replace(blocks[-1], result=value)

    def finish_task_routine(self, blocks, flow):
        boundary = blocks.pop()
        self.clear_routine_storage(flow, self.frames.pop()['owner'])
        self.plan = self.task_frame_plan()
        consumer, value = boundary.consumer, boundary.result
        if consumer is not None and value is None:
            raise _TaskOrderUnknown()
        if boundary.return_cases is not None:
            self.collect_task_predicate_value(boundary.return_cases, consumer, value, flow)
        elif consumer is not None:
            self.consume_task_value(blocks, flow, consumer, value)

    def collect_task_predicate_value(self, cases, consumer, value, flow):
        if self.required_input_observer is None or len(cases) >= MAX_SERVICE_CASES:
            raise _TaskOrderUnknown()
        frames = (_TaskPredicateValue(consumer, value),) if consumer is not None else ()
        cases.append((frames, flow.copy(), self.required_input_observer.copy()))

    def consume_task_value(self, blocks, flow, consumer, value):
        if flow.stopped or flow.opaque:
            raise _TaskOrderUnknown()
        if isinstance(consumer, _TaskDataUninit):
            missing = self.checked_data_uninit_state(value, consumer.line)
            self.consume_task_value(blocks, flow, consumer.consumer, _Value(missing, spec=['BOOLEAN']))
        elif isinstance(consumer, _TaskCallResults):
            consumer.values.append(value)
        elif isinstance(consumer, _TaskWrite):
            kind = consumer.items[consumer.index].capture.data_type
            if kind in TASK_DATA_AGGREGATES and consumer.aggregate is None:
                self.capture_task_write_aggregate(blocks, consumer, value)
            else:
                blocks[-1] = replace(consumer, values=(*consumer.values, value))
        elif isinstance(consumer, TaskUsingFrame):
            if not isinstance(value, _Value):
                raise _TaskOrderUnknown()
            if value.spec and value.spec[0] == 'PATH':
                self.checked_task_path_value(value.spec, value)
                value = self.select_result_record(value, 0, consumer.node)
            spec = self.checked_task_data_capture(value)
            if spec[0] not in rt.RECORD_TYPES:
                raise _TaskOrderUnknown()
            name, _ = consumer.node['using_captures'][len(consumer.bindings)]
            loc = _Location('local', consumer.owner, name, spec=value.spec, root_spec=value.spec)
            self.write(loc, value, flow, consumer.node, shaped_record=True)
            blocks[-1] = replace(consumer, bindings=(*consumer.bindings, loc))
        elif isinstance(consumer, TaskPauseCapture):
            sample = self.checked_handoff_scalar(value)
            blocks[-1] = replace(consumer, samples=(*consumer.samples, sample))
        elif isinstance(consumer, _TaskRepeatCapture):
            term = consumer.terms[len(consumer.samples)]
            if consumer.check_scalar:
                self.checked_handoff_scalar(value)
            if isinstance(value, _Location):
                self.checked_task_file_capture(term.get('capture_file', ['FILE']), value)
                if value.kind == 'predefined-file':
                    flow.task_file_outputs = self.capture_task_file(flow, value.root, term)
            elif term.get('capture_collection') is not None:
                self.check_task_collection_capture(term['capture_collection'], value)
            elif not isinstance(value, _Value):
                raise _TaskOrderUnknown()
            elif value.spec and value.spec[0] == 'PATH':
                self.checked_task_path_value(value.spec, value)
            elif value.spec and value.spec[0] in TASK_DATA_AGGREGATES:
                self.checked_task_data_capture(value)
            elif (not value.complete or value.uninitialized or value.spec and value.spec[0] not in SCALARS
                  or value.constant is not UNKNOWN and type(value.constant) not in (bool, int, float, str)):
                raise _TaskOrderUnknown()
            blocks[-1] = replace(consumer, samples=(*consumer.samples, value))
        elif isinstance(consumer, _TaskSelection):
            blocks[-1] = replace(consumer, indices=(*consumer.indices, value))
        elif isinstance(consumer, _TaskResultSelection):
            if not consumer.values:
                if isinstance(value, _TaskQueueValue):
                    self.checked_task_queue_value(value.spec, value)
                elif isinstance(value, _Location):
                    if not rt.file_storage_type(tuple_spec(value.spec)):
                        raise _TaskOrderUnknown()
                    self.checked_task_resource_schema(value.spec)
                elif path_task_storage(value.spec):
                    self.checked_task_path_value(value.spec, value)
                else:
                    self.checked_task_data_capture(value)
            blocks[-1] = replace(consumer, values=(*consumer.values, value))
        elif isinstance(consumer, _TaskArrayLength):
            blocks[-1] = replace(consumer, values=(*consumer.values, value))
        elif isinstance(consumer, _TaskCollectionWrite):
            if consumer.location is None and consumer.snapshot is None:
                snapshot = (self.checked_task_queue_value(consumer.schema, value) if queue_task_storage(consumer.schema)
                            else self.checked_task_path_value(consumer.schema, value))
                blocks[-1] = replace(consumer, snapshot=snapshot)
            else:
                blocks[-1] = replace(consumer, values=(*consumer.values, value))
        elif isinstance(consumer, _TaskFile) and consumer.key is None:
            if not isinstance(value, _Location) or value.spec != ['FILE']:
                raise _TaskOrderUnknown()
            key = value.root if value.kind == 'predefined-file' else value.key
            pending = blocks[-1]
            if not isinstance(pending, _TaskFile) or pending.node is not consumer.node:
                raise _TaskOrderUnknown()
            blocks[-1] = replace(pending, key=key)
        elif isinstance(consumer, _TaskPathRead):
            blocks[-1] = replace(consumer, values=(*consumer.values, value))
        elif isinstance(consumer, _TaskFile):
            blocks[-1] = replace(consumer, values=(*consumer.values, value.constant))
        elif isinstance(consumer, _TaskRead):
            blocks[-1] = replace(consumer, formats=(*consumer.formats, value.constant))
        elif isinstance(consumer, _TaskPathService):
            _, kind = consumer.signature[len(consumer.values)]
            if kind == 'PATH':
                if not value.spec or value.spec[0] != 'PATH':
                    raise _TaskOrderUnknown()
                value = self.checked_task_path_value(value.spec, value)
            elif kind == 'PATH_NODE':
                if not value.spec or value.spec[0] != 'STRUCTURE' or _known_missing(value):
                    raise _TaskOrderUnknown()
                self.checked_task_data_capture(value)
            elif kind == 'BOOLEAN' and type(value.constant) is not bool:
                raise _TaskOrderUnknown()
            blocks[-1] = replace(consumer, values=(*consumer.values, value))
        elif isinstance(consumer, _TaskPathQuery):
            result = self.task_path_snapshot_query(value, node_size=consumer.node_size)
            self.consume_task_value(blocks, flow, consumer.consumer, result)
        elif isinstance(consumer, _TaskPathAssignment):
            target, source = consumer.node['args']
            expected = (consumer.spec if consumer.spec[0] == 'PATH'
                        else consumer.node.get('path_array_conversion_type', value.spec))
            if not path_task_storage(expected):
                raise _TaskOrderUnknown()
            snapshot = self.checked_task_path_boundary(expected, value, source, flow)
            self.start_task_selection(blocks, flow, target, consumer, assignment=snapshot)
        elif isinstance(consumer, _TaskQueueAssignment):
            snapshot = self.checked_task_queue_value(value.spec, value)
            self.start_task_selection(blocks, flow, consumer.node['args'][0], consumer, assignment=snapshot)
        elif isinstance(consumer, _TaskQueueUninit):
            self.consume_task_value(blocks, flow, consumer.consumer, self.task_queue_snapshot_uninit(value))
        elif isinstance(consumer, _TaskServiceCall):
            if consumer.captures_variable_source:
                value = self.variable_expression_source(value, consumer.call['args'][len(consumer.actuals)])
                spec = value.value.spec
                if not (task_data_storage(spec) or value.queue is not None
                        or path_task_storage(spec) and self.has_path_snapshot(value.value)):
                    raise _TaskOrderUnknown()
            blocks[-1] = replace(consumer, actuals=(*consumer.actuals, value))
        elif isinstance(consumer, _TaskPortAccess):
            self.finish_task_port_access(blocks, flow, consumer, value)
        elif isinstance(consumer, _TaskArguments):
            self.capture_task_argument(blocks, consumer, value, flow)
        elif isinstance(consumer, _TaskExpression):
            self.capture_task_expression_value(blocks, consumer, value)
        elif isinstance(consumer, _TaskFixedSelect):
            self.run_task_fixed_select(blocks, flow, consumer, value)
        elif isinstance(consumer, _TaskSelect):
            self.capture_task_case(blocks, flow, consumer, value)
        elif isinstance(consumer, _TaskForHeader):
            self.capture_task_for_bound(blocks, flow, consumer, value)
        elif isinstance(consumer, TaskLoopFrame):
            self.finish_task_loop_test(blocks, flow, consumer, value)
        elif isinstance(consumer, _TaskAssignment):
            node, spec = consumer.node, consumer.spec
            if consumer.port is not None:
                value = self.checked_task_scalar(spec, value, node)
                name, index = consumer.port
                blocks.append(_TaskPortAccess(node, name, index, None, value))
                return
            if spec[0] in TASK_DATA_AGGREGATES:
                conversion = node.get('data_assignment_conversion')
                if conversion and conversion[0] != 'receiver':
                    value = self.convert_task_data(conversion[0], conversion[1], value, node, conversion[2])
                else:
                    self.checked_task_data_capture(value)
            elif value.uninitialized:
                raise _TaskOrderUnknown()
            elif type(value.constant) is float and rt.real_integral_kind(tuple(spec), ('REAL',)):
                try:
                    with rt._numeric_scope('pythonic'):
                        raw = rt.real_integral_value(tuple(spec), value.constant, node.get('line'))
                except rt.KarelRuntimeError:
                    raise _TaskOrderUnknown() from None
                value = _Value(raw, spec=['INTEGER'])
            self.start_task_selection(blocks, flow, node['args'][0], consumer, assignment=value)
        elif consumer['kind'] == 'return':
            self.return_from_task_routine(blocks, flow, consumer, value)
        else:
            self.start_task_branch(blocks, flow, consumer, value)

    def check_task_collection_capture(self, expected, value):
        if queue_task_storage(expected):
            self.checked_task_queue_value(expected, value)
        elif path_task_storage(expected) and isinstance(value, _Value):
            self.checked_task_path_value(expected, value)
        else:
            raise _TaskOrderUnknown()
        declared = tuple_spec(expected)
        if None not in rt.array_dimensions(declared) and tuple_spec(value.spec) != declared:
            raise _TaskOrderUnknown()

    def checked_task_file_capture(self, expected, value):
        if not isinstance(value, _Location) or not file_task_storage(value.spec):
            raise _TaskOrderUnknown()
        if not rt.parameter_accepts(tuple_spec(expected), tuple_spec(value.spec)):
            raise _TaskOrderUnknown()
        self.checked_task_resource_schema(value.spec)

    def checked_task_data_capture(self, value):
        source = self.task_data_schema(value.spec)
        if value.facts is None or value.whole_record_missing:
            raise _TaskOrderUnknown()
        return source

    def convert_task_data(self, conversion, target, value, node, declared_source):
        source = self.checked_task_data_capture(value)
        expected = tuple_spec(target)
        try:
            with rt._numeric_scope('pythonic'):
                declaration = tuple_spec(declared_source) if declared_source is not None else None
                if declaration is not None and not rt.parameter_accepts(declaration, source):
                    raise _TaskOrderUnknown()
                if conversion == 'receiver':
                    if expected == source:
                        return value
                    conversion = pythonic_schema_conversion(expected, source, array_conversion=rt.array_schema_compatible)
                converter = DATA_AGGREGATE_CONVERTERS.get(conversion)
                if converter is None:
                    raise _TaskOrderUnknown()
                if (self.private_record_owners is None and conversion == 'array_schema'
                        and rt.array_schema_compatible(expected, source)
                        and rt._array_conversion_spec(expected, source) == source):
                    return value
                self.tick(len(value.facts))
                captured = UNKNOWN
                if self.private_record_owners is None or not value.complete:
                    captured = materialized_value(value, allow_missing=True)
                if captured is UNKNOWN:
                    kind = pythonic_schema_conversion(expected, source, array_conversion=rt.array_schema_compatible)
                    if conversion != kind or (conversion == 'positional_array' and not value.complete):
                        raise _TaskOrderUnknown()
                    concrete = rt._array_conversion_spec(expected, source) if expected[0] == 'ARRAY' else expected
                    schema = list_spec(concrete)
                    self.task_data_schema(schema)
                    projected, unproven = convert_value_facts(schema, value, tick=self.tick, require_safe=True)
                    if unproven:
                        raise _TaskOrderUnknown()
                    return projected
                line = node.get('line')
                if conversion == 'record_schema':
                    converted = converter(expected, captured, line, source_spec=declaration)
                else:
                    converted = converter(expected, captured, line)
                return detached_facts(converted)
        except (rt.KarelRuntimeError, ArithmeticError, TypeError, ValueError):
            raise _TaskOrderUnknown() from None

    def checked_task_resource_schema(self, schema):
        spec = tuple_spec(schema)
        try:
            cost = file_storage_cost(spec) if rt.file_storage_type(spec) else (
                collection_array_cost(spec) if spec[0] == 'ARRAY' else 1)
            if cost is None:
                raise _TaskOrderUnknown()
        except (rt.KarelRuntimeError, ValueError):
            raise _TaskOrderUnknown() from None

    def checked_task_data_value(self, spec, value, *, result=False):
        source = self.checked_task_data_capture(value)
        expected = tuple_spec(spec)
        if not rt.parameter_accepts(expected, source):
            raise _TaskOrderUnknown()
        if result and expected[0] == 'ARRAY':
            # ARRAY results require matching nominal outer storage and exact elements.
            if (rt.array_identity(expected) != rt.array_identity(source)
                    or expected[2] not in (source[2], ('STRING', None))):
                raise _TaskOrderUnknown()
        return value

    def checked_task_scalar(self, spec, value, node, *, result=False):
        if value.uninitialized:
            raise _TaskOrderUnknown()
        if value.constant is UNKNOWN:
            stored = _stored_value(spec, value)
            if spec[0] in INTEGER_DOMAINS:
                if value.spec == ['REAL'] and not stored.complete:
                    raise _TaskOrderUnknown()
                if value.integer_bounds is not None and stored.integer_bounds is None:
                    raise _TaskOrderUnknown()
            return stored
        target, raw, line = tuple(spec), value.constant, node.get('line')
        try:
            with rt._numeric_scope('pythonic'):
                if type(raw) is float and rt.real_integral_kind(target, ('REAL',)):
                    raw = rt.real_integral_value(target, raw, line)
                raw = rt.checked(target, raw, line)
                if result:
                    rt.require(raw, line)
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        if raw is rt.UNINITIALIZED:
            return _Value(complete=False, spec=spec, uninitialized=True)
        return _Value(raw, spec=spec)

    def check_entry_for_guard(self, node, flow, *, selected=None):
        """Reproduce the two write checks for guarded data and PATH counter roots."""
        if 'for_guard' not in node:
            raise _TaskOrderUnknown()
        guard = node['for_guard']
        if guard is None:
            return True
        root = self.slot(guard['root'], node, flow)
        if root is None or root.kind not in ('variable', 'local') or root.named_data:
            raise _TaskOrderUnknown()
        schema = tuple_spec(root.spec)
        if rt.path_counter_root(schema):
            if selected is None or not selected.retains_path_record:
                self.checked_task_path_layout(root, node, flow)
        elif not rt.data_counter_root(schema):
            raise _TaskOrderUnknown()
        if selected is not None and (selected.key[:3] != root.key[:3]
                                     or selected.parts[:len(root.parts)] != root.parts):
            raise _TaskOrderUnknown()
        formals = guard['selector_formals'] if selected is None else guard['writable_formals']
        globals_ = guard['selector_globals'] if selected is None else guard['written_globals']
        destinations = [(name, self.slot(name, node, flow)) for name in formals]
        destinations.extend((name, self.global_slot(name, node)) for name in globals_)
        for name, location in destinations:
            if (location is None or location.kind not in ('variable', 'local') or location.named_data
                    or not rt.for_output_type(tuple_spec(location.spec))
                    or path_task_storage(location.spec) or queue_task_storage(location.spec)):
                raise _TaskOrderUnknown()
            shared = min(len(root.parts), len(location.parts))
            if root.key[:3] == location.key[:3] and root.parts[:shared] == location.parts[:shared]:
                self.unresolved_at('for-output-overlap', f'FOR counter root overlaps writable storage {name}', node)
                flow.stopped = True
                return False
        return True

    def capture_task_for_bound(self, blocks, flow, header, value):
        if flow.stopped or flow.opaque:
            raise _TaskOrderUnknown()
        node, counter = header.node, header.counter
        try:
            bound = rt.for_bound(tuple(counter.spec), value.constant, header.operand.get('line'))
        except rt.KarelRuntimeError:
            raise _TaskOrderUnknown() from None
        if header.initializing:
            initial = self.checked_task_scalar(counter.spec, value, node)
            self.write(counter, initial, flow, node)
            blocks[-1] = replace(header, initializing=False)
            return
        start, step, count = self.for_range_bounds(node, flow, counter, bound)
        if count is None:
            raise _TaskOrderUnknown()
        blocks[-1] = TaskLoopFrame(node, counter=counter, values=range(start, start + step * count, step))

    def next_task_iteration(self, blocks, flow, scope, loop):
        self.tick()
        node, iterations = loop.node, loop.iterations
        kind = node['kind']
        if kind == 'for':
            try:
                value = loop.values[iterations]
            except IndexError:
                self.clear_task_counter(loop.counter, node, flow)
                blocks.pop()
                return
            self.enter_task_loop_body(blocks, loop)
            value = self.checked_task_scalar(loop.counter.spec, _Value(value), node)
            self.write(loop.counter, value, flow, node)
            return
        if kind == 'repeat' and not iterations:
            self.enter_task_loop_body(blocks, loop)
            return

        predicate = node['args'][0]
        if kind == 'repeat' and iterations == 1 and loop.repeat_predicate is None:
            terms, live = split_condition_captures(predicate, self.tick)
            checked_selector = bool(terms and self.task_predicate_call(blocks, file_only=True) is not None)
            if not checked_selector and scope.operand(predicate):
                cached = self.sample_condition_inputs(predicate, flow, True, ('repeat_eval',))
                loop = replace(loop, repeat_predicate=cached)
                blocks[-1] = loop
            elif terms:
                # Even a sample the live test skips can fail during eager capture.
                blocks.append(_TaskRepeatCapture(terms, live, check_scalar=checked_selector))
                return
        predicate = loop.repeat_predicate or predicate
        if loop.repeat_predicate is not None and not loop.staged_repeat_test:
            value = self.expr(predicate, flow, True)
        else:
            value = self.task_operand(predicate, flow, scope, blocks, loop)
        if value is not None:
            self.finish_task_loop_test(blocks, flow, loop, value)

    def next_task_repeat_capture(self, blocks, flow, scope, capture):
        self.tick()
        index = len(capture.samples)
        if index == len(capture.terms):
            live = bind_condition_samples(capture.predicate, capture.samples, self.tick)
            blocks.pop()
            blocks[-1] = replace(blocks[-1], repeat_predicate=live, staged_repeat_test=True)
            return
        term = capture.terms[index]
        operand, = term['args']
        operand = bind_condition_samples(operand, capture.samples, self.tick)
        capture_type = term.get('capture_type')
        if capture_type == 'FILE' or term.get('capture_file'):
            self.start_task_file_operand(blocks, flow, scope, operand, capture)
            return
        if capture_type == 'PATH' or term.get('capture_collection'):
            self.start_task_collection_value(blocks, flow, scope, operand, capture)
            return
        if capture_type in TASK_DATA_AGGREGATES:
            value = self.task_data_operand(operand, flow, scope, blocks, capture)
        else:
            value = self.task_operand(operand, flow, scope, blocks, capture)
        if value is not None:
            self.consume_task_value(blocks, flow, capture, value)

    def finish_task_loop_test(self, blocks, flow, loop, value):
        if flow.stopped or flow.opaque or type(value.constant) is not bool:
            raise _TaskOrderUnknown()
        if value.constant == (loop.node['kind'] == 'repeat'):
            blocks.pop()
        else:
            self.enter_task_loop_body(blocks, loop)

    def enter_task_loop_body(self, blocks, loop):
        if loop.iterations == MAX_LOOP_ITERATIONS:
            raise _TaskOrderUnknown()
        blocks[-1] = replace(loop, iterations=loop.iterations + 1)
        blocks.append((loop.node['body'], 0))

    def clear_task_counter(self, counter, node, flow):
        spec = counter.spec
        self.write(counter, _Value(complete=False, spec=spec, uninitialized=spec != ['BYTE']), flow, node)

    def byname_gap(self, node, flow, message, *, rejected=False):
        self.unresolved_at('byname', message, node)
        if rejected:
            flow.stopped = True
        else:
            self.opaque(flow)

    def byname_reference(self, node, expected, flow, conditional):
        program_arg, path_arg, entry_arg = node['args']
        program = self.expr(program_arg, flow, conditional, argument_path_edits=True).constant
        if flow.stopped and not flow.opaque:
            return None
        path = self.expr(path_arg, flow, conditional, argument_path_edits=True).constant
        if flow.stopped and not flow.opaque:
            return None
        entry = self.locate(entry_arg, flow, conditional, selector_path_edits=True)
        if flow.stopped and not flow.opaque:
            return None
        if type(program) is not str or type(path) is not str or entry is None or flow.opaque:
            return self.byname_gap(node, flow, 'BYNAME requires a statically resolved name and entry output')
        owner = program.strip().upper() or self.task_roots[-1]
        path = path.upper()
        if not BYNAME_PATH.fullmatch(path):
            return self.byname_gap(node, flow, 'BYNAME requires an ordinary static variable path', rejected=True)
        target, rejected = self.named_variable_location(owner, path, node, flow, conditional, capture_node=True)
        if rejected:
            return self.byname_gap(node, flow, 'BYNAME variable selection is invalid: '+path, rejected=True)
        if target is None:
            return self.byname_gap(node, flow, 'BYNAME target needs proven named storage: '+owner+'.'+path)
        _, terminal = _array_dimensions(target.spec)
        if terminal[0] != 'PATH':
            try:
                rt._validate_data_schema(tuple_spec(target.spec))
            except rt.KarelRuntimeError:
                return self.byname_gap(node, flow, 'BYNAME requires proven data storage: '+path)
        if not self.ordinary_variable_output(target, node, alias=True):
            return self.byname_gap(node, flow, 'BYNAME requires ordinary writable storage: '+path, rejected=True)
        if not rt.parameter_accepts(tuple_spec(expected), tuple_spec(target.spec)):
            return self.byname_gap(node, flow, 'BYNAME variable type does not match the routine parameter: '+path,
                                   rejected=True)
        storage = self.variable_path_storage(target, flow, conditional, named_lookup=True)
        if storage not in (True, MISSING_PATH_RECORD):
            return self.byname_gap(node, flow, 'BYNAME target storage is unresolved: '+path, rejected=storage is False)
        overlap = self.variable_target_overlap(target, (entry,), flow, conditional)
        if overlap is True:
            return self.byname_gap(node, flow, 'BYNAME variable overlaps entry output: '+path, rejected=True)
        if overlap is None:
            return self.byname_gap(node, flow, 'BYNAME entry output overlap is unresolved: '+path)
        self.write_variable_entry(entry, (owner, path), node, flow)
        return target

    def prepare_routine(self, name, args, node, flow, conditional, *, statement_call=False, argument_path_edits=False):
        """Evaluate arguments and bind one routine frame before visiting its body."""
        routine=self.plan['routines'][name]
        modes=node.get('passing',[]);actual=[]
        conversions = node.get('geometry_arguments', {})
        references = []
        with self.capture_operands() as pending:
            start = len(pending)
            for index,item in enumerate(args):
                if flow.stopped and not flow.opaque:
                    return None
                conversion = conversions.get(str(index))
                mode = 'value' if conversion else modes[index] if index<len(modes) else 'unknown'
                # The plan keeps the BYNAME call expression. Its lowering
                # supplies an ordinary reference to the formal.
                byname = (item['kind'] == 'call' and item['value'] == 'BYNAME' and len(item['args']) == 3
                          and 'BYNAME' not in self.plan['routines'])
                if byname or mode == 'reference':
                    ref = (self.byname_reference(item, routine['parameters'][index][1], flow, conditional)
                           if byname else self.locate(item, flow, conditional, capture_node=True))
                    pending.append(ref)
                    references.append(ref)
                    actual.append(ref)
                elif mode=='value':
                    value = self.expr(item, flow, conditional, partial=True,
                                      argument_path_edits=len(pending) > start)
                    expected = routine['parameters'][index][1]
                    if not (flow.stopped and not flow.opaque):
                        if conversion:
                            value = self.geometry_value(conversion, expected, value, item, flow, boundary='argument')
                        elif expected[0] == 'PATH':
                            value = self.convert_path_value(expected, value, item, flow)
                        elif _path_array_cell_type(expected):
                            value = self.convert_path_array_value(expected, value, item, flow)
                    actual.append(value)
                else:
                    self.unresolved_at('argument','Routine passing mode is unresolved: '+name,node)
                    references.append(None)
                    actual.append(self.expr(item,flow,conditional))
        return self.bind_routine(name, node, actual, references, flow, statement_call=statement_call,
                                 argument_path_edits=argument_path_edits)

    def bind_routine(self, name, node, actual, references, flow, *, statement_call=False,
                     argument_path_edits=False, staged=False, detached_references=frozenset()):
        if flow.stopped and not flow.opaque:
            return None
        routine = self.plan['routines'][name]
        target_plan, target_routine = resolve_routine(self.plan, self.linked_plans, name, routine)
        routine_key = (target_plan['program'], name) if target_plan else None
        if (target_routine is None or any(frame['key'] == routine_key for frame in self.frames)
                or self.suspended_depth + len(self.frames) >= MAX_CALL_DEPTH):
            qualified = (routine['external'] or self.program) + '.' + name
            self.unresolved_at('routine', 'External or recursive routine effects are unresolved: '+qualified, node)
            for item in actual:
                if isinstance(item, _Location):
                    location = self.resolve_path_slot(item, node, flow)
                    if location is not None:
                        self.read(location, node, flow, True)
            self.opaque(flow);return None
        routine = target_routine
        self.serial+=1;owner='@'+name+':'+str(self.serial)
        if self.private_record_owners is not None:
            self.private_record_owners.add(owner)
        bindings=[]
        for index, ((formal, spec), item) in enumerate(zip(routine['parameters'], actual)):
            detached_reference = index in detached_references
            source=item.spec if isinstance(item,(_Value,_Location,_TaskQueueValue)) else None
            if ((isinstance(item, _Location) or detached_reference)
                    and spec[0] == 'STRING' and source and source[0] == 'STRING'
                    and spec[1] is not None and source[1] is not None and spec[1] != source[1]):
                self.unresolved_at('parameter-capacity','Concrete STRING capacity conflicts with routine constraint: '+name+'.'+formal,node)
                self.opaque(flow);return None
            if staged and task_resource_storage(spec):
                accepted = isinstance(item, (_Location, _TaskQueueValue)) or (
                    isinstance(item, _Value) and path_task_storage(spec))
                if (not accepted
                        or not rt.parameter_accepts(tuple_spec(spec), tuple_spec(source))):
                    raise _TaskOrderUnknown()
                resolved = source
            elif staged and spec[0] in TASK_DATA_AGGREGATES:
                # Reference constraints are checked on frame entry, after all operands finish.
                if not rt.parameter_accepts(tuple_spec(spec), self.task_data_schema(source)):
                    raise _TaskOrderUnknown()
                resolved = source
            elif detached_reference:
                if source is None or not rt.parameter_accepts(tuple_spec(spec), tuple_spec(source)):
                    raise _TaskOrderUnknown()
                resolved = source
            elif spec == ['STRING', None]:
                resolved = ['STRING', 254]
            else:
                resolved=_array_value_schema(spec,source) if spec[0]=='ARRAY' else spec
            if resolved is None:
                self.unresolved_at('parameter-shape','Concrete ARRAY shape conflicts with routine constraint: '+name+'.'+formal,node)
                self.opaque(flow);return None
            bindings.append((formal,spec,item,resolved))
        # Direct procedures can replace a PATH after operand capture.
        # A checked argument routine can edit the node list or use COPY_PATH
        # while earlier reference arguments remain tracked by the caller.
        caller = self.frames[-1] if self.frames else None
        procedure = statement_call and routine['result'] is None
        direct = procedure and (caller is None or caller['borrowed_path_edits'])
        argument_edits = (argument_path_edits or procedure) and (
            caller is None or caller['borrowed_path_edits'] or caller['argument_path_edits']
        )
        frame = dict(name=name, key=routine_key, owner=owner, result=routine['result'],
                     slots={key:_Location('local',owner,key,spec=spec,root_spec=spec)
                            for key,spec in routine['types'].items()},
                     constants=routine['constants'], borrowed_path_edits=direct,
                     argument_path_edits=argument_edits, references=tuple(references))
        formals = {formal for formal, _, _, _ in bindings}
        frame['fresh_path_banks'] = {
            key for key, slot in frame['slots'].items() if key not in formals and _path_array_cell_type(slot.spec)
        }
        for local in frame['slots'].values():
            if local.root not in formals and local.spec[0] == 'PATH':
                flow.path_orders[local.key] = _PathOrder(())
        for formal,spec,item,resolved in bindings:
            if isinstance(item,_Location):frame['slots'][formal]=item
            else:
                loc=_Location('local',owner,formal,spec=resolved,root_spec=resolved);frame['slots'][formal]=loc
                if resolved[0] == 'PATH':
                    if isinstance(item, _Value) and item.path_records is not None and not flow.opaque:
                        self.publish_path_records(loc, item.path_records, node, flow, shaped_records=staged)
                    else:
                        flow.path_orders[loc.key] = None
                elif _path_array_cell_type(resolved):
                    self.publish_private_path_array(loc, item, node, flow, shaped_records=staged)
                elif isinstance(item, _TaskQueueValue):
                    self.publish_task_queue_value(loc, item, flow)
                else:
                    self.write(loc,item or _Value(complete=False),flow,node)
        return target_plan, target_routine, frame

    def detach_scope_string_facts(self, flow, owner):
        retired = {key for pair in chain(flow.string_relations, flow.string_orders)
                   for key in pair if key[1] == owner}
        if retired:
            self.detach_string_facts(flow, retired)

    def clear_routine_storage(self, flow, owner):
        self.detach_scope_string_facts(flow, owner)
        for field_name in ('defined','assigned','maybe','uninitialized'):
            setattr(flow,field_name,{key for key in getattr(flow,field_name) if key[1]!=owner})
        flow.constants={key:value for key,value in flow.constants.items() if key[1]!=owner}
        flow.scalar_choices = {key: values for key, values in flow.scalar_choices.items() if key[1] != owner}
        flow.integer_bounds = {key: bounds for key, bounds in flow.integer_bounds.items() if key[1] != owner}
        flow.real_bounds = {key: bounds for key, bounds in flow.real_bounds.items() if key[1] != owner}
        flow.string_exclusions = {key: values for key, values in flow.string_exclusions.items() if key[1] != owner}
        flow.string_ranges = {key: bounds for key, bounds in flow.string_ranges.items() if key[1] != owner}
        flow.path_orders = {key: order for key, order in flow.path_orders.items() if key is None or key[1] != owner}
        flow.joined_paths = {key: joined for key, joined in flow.joined_paths.items() if key[1] != owner}
        flow.retired_paths = {key: order for key, order in flow.retired_paths.items() if key[0][1] != owner}
        flow.record_storage = {key: stored for key, stored in flow.record_storage.items() if key[1] != owner}
        flow.position_bases = {key: bases for key, bases in flow.position_bases.items() if key[1] != owner}
        flow.changed_path_aggregates = {key for key in flow.changed_path_aggregates if key[1] != owner}
        flow.task_queues = {key: queue for key, queue in flow.task_queues.items() if key[1] != owner}
        flow.select_sources = {capture: source for capture, source in flow.select_sources.items()
                               if source.owner != owner}

    def routine(self, name, args, node, flow, conditional, *, statement_call=False, argument_path_edits=False):
        external = bool(self.plan['routines'][name]['external'])
        prepared = self.prepare_routine(name, args, node, flow, conditional, statement_call=statement_call,
                                        argument_path_edits=argument_path_edits)
        if prepared is None:
            return _Value(complete=False)
        target_plan, routine, frame = prepared
        old_exits, self.exits = self.exits, []
        caller_plan, self.plan = self.plan, target_plan
        caller_handlers = flow.handlers if external else None
        if external:
            # A linked invocation borrows module globals, but gets a new
            # runtime state and its own condition registrations.
            flow.handlers = {}
        self.frames.append(frame)
        try:
            self.block(routine['body'],flow,conditional)
            exits=self.exits[:]
            if not flow.stopped and routine['result'] is None:exits.append((flow.copy(),_Value()))
        finally:
            self.frames.pop()
            self.exits = old_exits
            self.plan = caller_plan
            if caller_handlers is not None:
                flow.handlers = caller_handlers
        if not exits:
            flow.stopped=True;return _Value(complete=False)
        if len(exits) > 1:
            # Different exits may use different local cells to prove the same caller fact.
            for exited, _ in exits:
                self.detach_scope_string_facts(exited, frame['owner'])
        merged=_merge([item[0] for item in exits])
        if caller_handlers is not None:
            merged.handlers = caller_handlers
        self.clear_routine_storage(merged, frame['owner'])
        flow.take(merged)
        values=[item[1] for item in exits];result=routine['result']
        if result and result[0] != 'PATH' and not _path_array_cell_type(result):
            converted=[]
            for value in values:
                schema=_array_value_schema(result,value.spec) if result[0]=='ARRAY' else result
                if schema is None:
                    self.unresolved_at('result-shape','Concrete ARRAY shape conflicts with result constraint: '+name,node)
                    converted.append(_Value(complete=False,spec=result))
                else:
                    loc=_Location('local','@result',name,spec=schema)
                    converted.append(self.stored(loc,value,self.leaves(loc) if value.facts is not None else None,node))
            values=converted
        return _merged_value(values,result)

    def legacy_capture(self, value, kind):
        self.tick()
        if isinstance(value, dict):
            if value.get('kind') == kind:
                return value
            if value.get('kind') != 'motion':
                return self.legacy_capture(list(value.values()), kind)
        if isinstance(value, list):
            for item in value:
                captured = self.legacy_capture(item, kind)
                if captured is not None:
                    return captured
        return None

    def capture_gap(self, clause, flow, kind, code, message):
        missing = self.legacy_capture(clause, kind)
        if missing is not None:
            self.unresolved_at(code, message, missing)
            self.opaque(flow)

    def capture_callbacks(self, clauses, flow, conditional, *, motion=False):
        previous, self.capture_values = self.capture_values, {}
        try:
            for clause in clauses:
                if 'captures' in clause:
                    for name, operand in clause['captures']:
                        self.capture_values[self.program, name] = self.expr(operand, flow, conditional)
                else:
                    self.capture_gap(clause, flow, 'captured', 'condition-capture',
                                     'EVAL source is unavailable; re-translate for capture discovery')
                if motion:
                    if 'selectors' in clause:
                        for operand in clause['selectors']:
                            self.expr(operand, flow, conditional)
                    else:
                        self.capture_gap(clause, flow, 'motion_event', 'motion-selector',
                                         'Motion selector operands are unavailable; re-translate for capture discovery')
            return self.capture_values
        finally:
            self.capture_values = previous

    def scan_callbacks(self, clauses, captures, scan, *, motion=False):
        previous, self.capture_values = self.capture_values, captures
        self.callback_depth += 1
        try:
            # Later motion scans may see changes from other clauses. Analyze
            # each clause independently without borrowing mutable constants.
            for clause in clauses:
                active = scan.copy() if motion else scan
                matched = self.expr(clause['args'][0], active, True).constant
                if active.stopped:
                    if motion:
                        continue
                    break
                if matched is not False:
                    self.block(clause['body'], active.copy(), True)
                if matched is True and (not motion or clause.get('trigger') == 'UNTIL'):
                    break
        finally:
            self.callback_depth -= 1
            self.capture_values = previous

    def condition(self, node, flow, conditional):
        number, options = node['args']
        identifier = self.expr(number, flow, conditional).constant
        for _, option in options:
            self.expr(option, flow, conditional)
        clauses = node['body']
        captures = self.capture_callbacks(clauses, flow, conditional)
        if not self.track_handlers:
            self.unresolved_at('condition-scan', 'Condition activation order and scan effects require review', node)
            self.scan_callbacks(clauses, captures, _Flow(path_orders=dict.fromkeys(flow.path_orders)))
            return
        if (self.activation_unknown or self.scanning_handler or type(identifier) is not int
                or not 1 <= identifier <= 1000 or identifier in flow.handlers):
            raise _ActivationUnknown()
        self.saw_handler = True
        flow.handlers[identifier] = (_Handler(self.plan, tuple(self.frames), clauses, captures),)

    def condition_control(self, node, flow, conditional):
        action, number = node['args']
        identifier = self.expr(number, flow, conditional).constant
        if not self.track_handlers:
            if action == 'ENABLE':
                self.unresolved_at('condition-scan', 'Enabling a condition may run its callbacks at later checkpoints', node)
                self.opaque(flow)
            return
        if self.scanning_handler or type(identifier) is not int:
            self.lose_activation_order()
            return
        if action == 'PURGE':
            flow.handlers.pop(identifier, None)
            return
        if action != 'ENABLE' or identifier not in flow.handlers:
            return
        self.unresolved_at('condition-scan', 'Enabled condition may run at later checkpoints: '+str(identifier), node)
        caller_plan, caller_frames = self.plan, self.frames
        self.scanning_handler = True
        try:
            for definition in flow.handlers[identifier]:
                self.tick()
                self.plan, self.frames = definition.plan, list(definition.frames)
                scan = _Flow(defined=flow.defined.copy(), assigned=flow.assigned.copy(),
                             path_orders=dict.fromkeys(flow.path_orders))
                self.scan_callbacks(definition.clauses, definition.captures, scan)
        finally:
            self.scanning_handler = False
            self.plan, self.frames = caller_plan, caller_frames
        # The checkpoint may run later, so a handler write cannot become
        # a definite write in its caller's continuing flow.
        self.opaque(flow, activation=False)

    def motion(self, node, flow, conditional):
        args = node['args']
        self.context('motion', None)
        self.context('group_locks', None)
        if node['kind'] == 'motion':
            operation, operands, _, settings = args
            for _, group, value in settings:
                if group is not None:
                    self.expr(group, flow, conditional)
                self.expr(value, flow, conditional)
            for operand in operands:
                if operand['kind'] == 'motion_range':
                    for part in operand['args']:
                        self.expr(part, flow, conditional)
                else:
                    self.expr(operand, flow, conditional)
            if node['body']:
                clauses = node['body']
                captures = self.capture_callbacks(clauses, flow, conditional, motion=True)
                scan = _Flow(defined=flow.defined.copy(), assigned=flow.assigned.copy(),
                             path_orders=dict.fromkeys(flow.path_orders))
                self.scan_callbacks(clauses, captures, scan, motion=True)
            self.unresolved_at('motion-progress',
                               'Motion admission, progress and local callback effects require review: '+operation, node)
            self.opaque(flow)
        else:
            operands = (args[1] or ()) if node['kind'] == 'motion_control' else args[1:]
            for operand in operands:
                self.expr(operand, flow, conditional)
            self.unresolved_at('motion-control', 'Motion control depends on offline group state: '+args[0], node)

    def block(self, body, flow, conditional=False):
        exits_before_block = len(self.exits)
        skip_wait = None
        projected_through = -1
        for index, node in enumerate(body):
            if flow.stopped and not flow.opaque:
                break
            if index <= projected_through:
                continue
            if node is skip_wait:
                self.tick()
                self.unresolved_at('task-wait', 'The child pause depends on scheduler admission', node)
                skip_wait = None
                continue
            after_program_return = not self.frames and len(self.exits) > exits_before_block
            branch_conditional = conditional or after_program_return
            handoff = None
            if self.track_tasks and len(self.task_roots) == 1:
                terminal_entry = not self.frames and body is self.plan['body']
                following = ((body[position], 0) for position in range(index + 1, len(body)))
                handoff = task_handoff_window(node, following, terminal_entry=terminal_entry, tick=self.tick)
            guard = self.find_open_guard(body, index, flow)
            previous_handoff, previous_guard = self.task_handoff, self.open_guard
            self.task_handoff, self.open_guard = handoff, guard
            try:
                self.statement(node, flow, branch_conditional)
            finally:
                self.task_handoff, self.open_guard = previous_handoff, previous_guard
            if handoff is not None and handoff.reached:
                skip_wait = handoff.waiter
            if guard is not None and guard.projects:
                projected_through = guard.end
                self.project_open_guard(body[index + 1:projected_through + 1], guard, flow, branch_conditional)

    def project_open_guard(self, body, guard, flow, conditional):
        # Replay the assignments and guard from the captured outcomes.
        # OPEN and its input expressions were already analyzed in source order.
        prior_observer = self.required_input_observer
        common_required = None
        branches = []
        try:
            for _, branch in guard.cases:
                required = set()
                self.required_input_observer = required
                self.block(body, branch, conditional)
                common_required = required if common_required is None else common_required & required
                branches.append(branch)
        finally:
            self.required_input_observer = prior_observer
        flow.take(_merge(branches))
        if prior_observer is None:
            for key in common_required or ():
                self.inputs[key]['certainty'] = 'required'
        else:
            prior_observer.update(common_required or ())

    def sample_condition_inputs(self, node, flow, conditional, kinds):
        if not isinstance(node, dict):
            return node
        original = node.get('args', ())
        args = [self.sample_condition_inputs(arg, flow, conditional, kinds) for arg in original]
        kind = node.get('kind')
        if kind not in kinds:
            return dict(node, args=args) if any(a is not b for a, b in zip(args, original)) else node
        capture = kind in ('wait_eval', 'repeat_eval')
        value = self.expr(args[0], flow, conditional, partial=capture) if args else _Value()
        if kind == 'wait_edge':
            self.context('ports', None)
            self.unresolved_at('condition-source', 'Port transitions require offline samples', node)
            value = _Value(spec=['BOOLEAN'])
        elif kind == 'wait_pause':
            if args[0] is not None:
                self.context('tasks', None)
            self.unresolved_at('condition-source', 'Pause delivery depends on task execution', node)
            value = _Value(spec=['BOOLEAN'])
        elif kind in ('wait_error', 'wait_lifecycle'):
            if kind == 'wait_error':
                self.context('errors', None)
            self.unresolved_at('condition-source', 'WAIT notification delivery depends on task execution', node)
            value = _Value(spec=['BOOLEAN'])
        return dict(node, kind='wait_sample', value=value, args=[])

    def file_statement(self, node, flow, conditional):
        """Follow source operands without attempting to open or drive a FILE."""
        kind = node['kind']
        selector, *operands = node['args']
        if selector is not None:
            location = self.locate(selector, flow, conditional)
            if location is None and selector['kind'] == 'name':
                alias = selector['value']
                if alias in PREDEFINED_FILE_NAMES and alias not in self.plan['types']:
                    self.context('predefined_files', alias)
        if flow.stopped and not flow.opaque:
            return

        if kind in ('file_read', 'file_write'):
            self.statement(operands[0], flow, conditional)
            if flow.stopped and not flow.opaque:
                return
            self.unresolved_at('file-transport', 'FILE transfer depends on its open endpoint and transport', node)
            self.opaque(flow)
            return

        if kind == 'file_open':
            for operand in operands:
                self.expr(operand, flow, conditional)
                if flow.stopped and not flow.opaque:
                    return
        self.unresolved_at('file-state', 'FILE operation depends on its configured endpoint and runtime state', node)
        if self.linked_plans is not None:
            self.opaque(flow)

    def lose_unchecked_default_file(self, flow, *, reading=False):
        bindings = getattr(self.saved_bindings, 'predefined_files', ())
        alias = self.plan.get('default_write_file')
        if reading and alias == 'OUTPUT':
            alias = 'INPUT'
        if alias in bindings or alias is None and bindings:
            flow.task_file_outputs = None

    def read_statement(self, node, flow, conditional):
        """Capture PATH fields before later selectors or format controls can edit them."""
        destinations = []
        captured_path_fields = False
        with self.capture_operands() as pending:
            for item in contract_read_plan(node).destinations:
                if flow.stopped and not flow.opaque:
                    return
                for location in self.path_io_locations(item.target, flow, conditional, reading=True):
                    fields = self.path_read_fields(location, flow, conditional)
                    if fields is not None:
                        destinations.extend(fields)
                        pending.extend(fields)
                        captured_path_fields = True
                    else:
                        destinations.append(location)
                        pending.append(location)
                for control in item.formats:
                    if flow.stopped and not flow.opaque:
                        return
                    self.expr(control, flow, conditional, argument_path_edits=captured_path_fields)
        if flow.stopped and not flow.opaque:
            return
        self.unresolved_at('input-stream','READ requires explicitly supplied input data',node)
        if any(location is None for location in destinations):
            self.opaque(flow)
        for location in destinations:
            self.write(location, _Value(), flow, node, definite=False)

    def path_read_fields(self, location, flow, conditional):
        if location is None:
            return None
        dimensions, terminal = _array_dimensions(location.root_spec)
        if terminal and terminal[0] == 'PATH' and len(location.parts) > len(dimensions):
            if self.variable_path_storage(location, flow, conditional) is True:
                return self.leaves(location)
        return None

    def select_branch(self, node, flow, conditional):
        selector, clauses = node['args']
        selected = self.expr(selector, flow, conditional).constant
        cases = [([self.expr(label, flow, conditional).constant for label in labels], body)
                 for _, labels, body in clauses]
        if selected is UNKNOWN or any(value is UNKNOWN for values, _ in cases for value in values):
            return UNKNOWN, [body for _, body in cases] + ([node['alternate']] if node['has_else'] else [])
        default = node['alternate'] if node['has_else'] else None
        return next((body for values, body in cases if selected in values), default), ()

    def for_bounds(self, node, flow, conditional):
        counter, first, last, _ = node['args']
        loc = self.locate(counter, flow, conditional)
        initial = self.expr(first, flow, conditional)
        self.write(loc, initial, flow, node)
        final = self.expr(last, flow, conditional).constant
        return loc, *self.for_range_bounds(node, flow, loc, final)

    def for_range_bounds(self, node, flow, loc, final):
        # The emitted iterator reads the captured counter after final-bound effects.
        start = UNKNOWN
        if loc and not flow.stopped:
            if loc.key in flow.defined:
                start = flow.constants.get(loc.key, UNKNOWN)
            else:
                self.unresolved_at('for-start',
                                   'Captured counter is not proven initialized after final-bound evaluation: '+loc.path,
                                   node)
        step = -1 if node['args'][3] == 'DOWNTO' else 1
        count = max(0, (final - start) * step + 1) if type(start) is int and type(final) is int else None
        return start, step, count

    def statement(self, node, flow, conditional):
        self.tick();kind=node['kind'];args=node['args']
        if flow.task_order_unknown and flow.paused_tasks:
            self.lose_task_order(flow)
        if kind=='assign':
            if 'path_assignment_type' in node:
                self.path_assignment(node, flow, conditional)
                return
            value=self.expr(args[1],flow,conditional,partial=True)
            if flow.stopped and not flow.opaque:
                return
            geometry = node.get('geometry_assignment', ())
            if len(geometry) == 2:
                conversion, schema = geometry
                value = self.geometry_value(conversion, schema, value, node, flow, boundary='assignment')
                if flow.stopped and not flow.opaque:
                    return
            if 'path_array_conversion_type' in node:
                value = self.convert_path_array_value(node['path_array_conversion_type'], value, args[1], flow)
                if flow.stopped and not flow.opaque:
                    return
            if self.checked_entry_segment and len(self.task_roots) == 1 and not geometry:
                selection = self.plain_scalar_array_selection(args[0], flow)
                if selection is not None:
                    root, shape, operands = selection
                    with self.capture_operands():
                        indices = [self.expr(index, flow, conditional) for index in operands]
                    if not flow.stopped or flow.opaque:
                        cells = self.array_choice_cells(root, shape, indices, args[0])
                        if cells is not None:
                            self.write_array_choices(cells, value, flow, node)
                    return
            target = self.locate(args[0], flow, conditional)
            if flow.stopped and not flow.opaque:
                return
            if len(geometry) == 3 and target is not None:
                conversion = geometry[0]
                if conversion in MODEL_CONVERSIONS:
                    value = self.geometry_value(conversion, target.spec, value, node, flow, boundary='assignment')
                    if flow.stopped and not flow.opaque:
                        return
            if target is not None and _path_array_cell_type(target.spec):
                self.path_array_assignment(target, value, node, flow, conditional)
            else:
                self.write(target, value, flow, node)
            return
        if kind in ('system_selection_assign', 'system_pose_assign'):
            self.robot_table_assignment(*args, node, flow, conditional)
            return
        if kind == 'call':
            self.expr(args[0], flow, conditional, statement_call=True)
            return
        if kind in ('file_read', 'file_write', 'file_open', 'file_close', 'file_cancel'):
            self.file_statement(node, flow, conditional)
            return
        if kind == 'wait':
            if self.observe_current_task_wait(node, flow):
                return
            captured = self.sample_condition_inputs(args[0], flow, conditional, ('wait_eval',))
            predicate = self.sample_condition_inputs(captured, flow, conditional,
                                                ('wait_edge', 'wait_pause', 'wait_error', 'wait_lifecycle'))
            if predicate is not args[0]:
                self.expr(predicate, flow, conditional)
                self.unresolved_at('task-wait', 'Waiting and possible task effects require an execution order', node)
                self.opaque(flow)
                return
        if self.linked_plans is not None:
            if kind in ('motion', 'motion_action', 'motion_control'):
                self.motion(node, flow, conditional)
                return
            if kind == 'condition':
                self.condition(node, flow, conditional)
                return
            if kind == 'condition_control':
                self.condition_control(node, flow, conditional)
                return
            if kind == 'task_control' and len(args) > 1 and args[0] in ('CONTINUE', 'RESUME', 'UNPAUSE'):
                number = self.expr(args[1], flow, conditional).constant
                static = not flow.task_order_unknown and type(number) is int and 1 <= number <= len(self.task_numbers)
                target = self.task_numbers[number - 1] if static else None
                self.task_request(args[0]+' PROGRAM', [target], node, flow)
                return
            if kind in ('signal_event', 'signal_semaphore'):
                self.expr(args[0], flow, conditional)
                self.unresolved_at('task-signal', 'Signal delivery and consuming tasks require execution order', node)
                return
            if kind in ('wait', 'delay'):
                self.expr(args[0], flow, conditional)
                self.unresolved_at('task-wait', 'Waiting and possible task effects require an execution order', node)
                independent = kind == 'delay' or (args[0]['kind'] == 'event'
                               and args[0]['args'][0]['kind'] in ('literal', 'name'))
                if not (independent and flow.paused_tasks and not flow.task_order_unknown):
                    self.opaque(flow, activation=False, task_order=not independent)
                return
        if kind=='if':
            condition=self.expr(args[0],flow,conditional).constant
            if type(condition) is bool:
                self.block(node['body'] if condition else node['alternate'],flow,conditional);return
            left,right=flow.copy(),flow.copy()
            self.block(node['body'],left,True);self.block(node['alternate'],right,True)
            flow.take(_merge([left,right]));return
        if kind=='while':
            condition=self.expr(args[0],flow,conditional).constant
            if condition is False:return
            self.lose_activation_order()
            self.lose_task_order(flow)
            before=flow.copy();body=flow.copy();body.constants.clear()
            body.position_bases.clear()
            body.scalar_choices.clear()
            body.integer_bounds.clear()
            body.real_bounds.clear()
            body.string_exclusions.clear()
            body.string_ranges.clear()
            self.block(node['body'],body,True)
            if not body.stopped:self.expr(args[0],body,True)
            flow.take(_merge([before,body]));return
        if kind=='repeat':
            self.lose_activation_order()
            self.lose_task_order(flow)
            exits_before_body = len(self.exits)
            flow.constants.clear()
            flow.scalar_choices.clear()
            flow.position_bases.clear()
            flow.integer_bounds.clear()
            flow.real_bounds.clear()
            flow.string_exclusions.clear()
            flow.string_ranges.clear()
            self.repeat_depth += 1
            try:
                self.block(node['body'],flow,conditional)
                if not flow.stopped:
                    conditionally_reached = conditional or (not self.frames and len(self.exits) > exits_before_body)
                    predicate = self.sample_condition_inputs(args[0], flow, conditionally_reached, ('repeat_eval',))
                    self.expr(predicate, flow, conditionally_reached)
            finally:
                self.repeat_depth -= 1
            return
        if kind=='select':
            body, possible_bodies = self.select_branch(node, flow, conditional)
            if body is UNKNOWN:
                branches = [flow.copy() for _ in possible_bodies]
                for branch, possible in zip(branches, possible_bodies):
                    self.block(possible, branch, True)
                flow.take(_merge(branches))
            elif body is None:
                flow.stopped = True
            else:
                self.block(body, flow, conditional)
            return
        if kind=='for':
            exit_start=len(self.exits)
            loc, start, step, count = self.for_bounds(node, flow, conditional)
            if count is not None and count <= MAX_LOOP_ITERATIONS:
                for index in range(count):
                    if flow.stopped:break
                    self.write(loc,_Value(start+step*index),flow,node)
                    after_program_return = not self.frames and len(self.exits) > exit_start
                    self.block(node['body'], flow, conditional or after_program_return)
            else:
                self.lose_activation_order()
                self.lose_task_order(flow)
                before=flow.copy();body=flow.copy();body.constants.clear()
                body.position_bases.clear()
                body.scalar_choices.clear()
                body.integer_bounds.clear()
                body.real_bounds.clear()
                body.string_exclusions.clear()
                body.string_ranges.clear()
                self.block(node['body'],body,True);flow.take(_merge([before,body]))
            if loc:
                self.write(loc,_Value(complete=False),flow,node)
                for exited,_ in self.exits[exit_start:]:self.write(loc,_Value(complete=False),exited,node)
            return
        if kind=='return':
            value=self.expr(args[0],flow,conditional,partial=True) if args and args[0] is not None else _Value()
            result = self.frames[-1]['result'] if self.frames else None
            if result and not (flow.stopped and not flow.opaque):
                conversion = node.get('geometry_return')
                if conversion:
                    value = self.geometry_value(conversion, result, value, node, flow, boundary='return')
                elif result[0] == 'PATH':
                    value = self.convert_path_value(result, value, node, flow)
                elif _path_array_cell_type(result):
                    value = self.convert_path_array_value(result, value, node, flow)
            if not flow.stopped or flow.opaque:
                self.exits.append((flow.copy(),value))
            flow.stopped=True;return
        if kind=='write_items':
            self.lose_unchecked_default_file(flow)
            for argument in args:
                if flow.stopped and not flow.opaque:
                    return
                self.expr(argument,flow,conditional)
            return
        if kind=='read':
            self.lose_unchecked_default_file(flow, reading=True)
            self.read_statement(node, flow, conditional)
            return
        if kind=='abort' or kind=='task_control' and args[0] in ('ABORT','STOP') and len(args)==1:
            flow.stopped=True;return
        self.unresolved_at('statement','Control or resource statement requires further analysis: '+kind,node)
        self.opaque(flow)
        for argument in args:
            if isinstance(argument,dict):self.expr(argument,flow,True)
        self.block(node.get('body',[]),flow,True);self.block(node.get('alternate',[]),flow,True)


def analyze_plan(plan, target, *, linked_plans=None, saved_path_count=None, saved_bindings=None):
    track_handlers = track_tasks = linked_plans is not None
    # Restart from the checked entry when control uncertainty could hide
    # callbacks or child bodies that a precise pass had left dormant.
    while True:
        try:
            return _analyze_plan(plan, target, linked_plans=linked_plans,
                                 track_handlers=track_handlers, track_tasks=track_tasks,
                                 saved_path_count=saved_path_count, saved_bindings=saved_bindings)
        except _ActivationUnknown:
            track_handlers = False
        except _TaskOrderUnknown:
            track_tasks = False


def _analyze_plan(plan, target, *, linked_plans, track_handlers, track_tasks, saved_path_count, saved_bindings):
    options = dict(linked_plans=linked_plans, track_handlers=track_handlers, track_tasks=track_tasks,
                   saved_path_count=saved_path_count, saved_bindings=saved_bindings)
    analyzer = _Analyzer(plan, **options)
    modeled_entry = False
    if track_handlers and track_tasks and saved_bindings is not None and plan.get('status') == 'available':
        try:
            rules = staged_entry_rules(plan, linked_plans, analyzer.tick,
                                       memory_files=getattr(saved_bindings, 'memory_files', None) is not None,
                                       predefined_files=getattr(saved_bindings, 'predefined_files', ()),
                                       bank_services={bank for bank in ('numeric', 'strings', 'ports')
                                                      if getattr(saved_bindings, bank, None) is not None})
        except _Limit:
            rules = None
        if rules is not None:
            modeled_entry = analyzer.discover_staged_entry(_Flow(), rules)
        if not modeled_entry:
            # Discard speculative variable facts and keep verified FILE dependencies.
            file_context = {key: row for key, row in analyzer.contexts.items()
                            if row['service'] in ('files', 'predefined_files')}
            analyzer = _Analyzer(plan, **options)
            analyzer.contexts.update(file_context)
    modules = linked_plans.values() if linked_plans is not None else (plan,)
    for module in modules:
        if module.get('status') != 'available':
            analyzer.plan = module
            analyzer.unresolved_at('contract', module.get('reason', 'Analysis contract unavailable'), {})
    analyzer.plan = plan
    if plan.get('status') == 'available' and not modeled_entry:
        try:
            flow = _Flow()
            analyzer.block(plan['body'], flow)
            if flow.task_order_unknown and flow.paused_tasks:
                analyzer.lose_task_order(flow)
        except _Limit as error:
            analyzer.unresolved_at('limit', str(error), {})
    rows = sorted(analyzer.inputs.values(), key=lambda row: (row['kind'], row['program'] or '', row['path']))
    report = dict(schema='karel2py.inputs.v1', target=target, complete=not analyzer.unresolved,
                  inputs=rows, unresolved=list(analyzer.unresolved.values()),
                  context_requirements=list(analyzer.contexts.values()),
                  boundary=('Source-flow candidates from a checked generated contract only; '
                            'no target imports/execution, invented values, host callback guarantees or controller proof.'))
    if analyzer.path_storage:
        report['path_storage'] = [dict(program=owner, path=root, type=spec)
                                  for (owner, root), spec in sorted(analyzer.path_storage.items())]
    if analyzer.binding_storage:
        report['binding_storage'] = [dict(program=owner, path=root, type=spec)
                                     for (owner, root), spec in sorted(analyzer.binding_storage.items())]
    return report


def discover_inputs(python_source, *, filename='<python>'):
    """Return candidates and explicit gaps; never execute the selected Python."""
    return _discover_inputs(python_source, filename=filename)


def _discover_inputs(python_source, *, filename, saved_path_count=None, saved_bindings=None):
    raw=python_source.encode('utf-8') if type(python_source) is str else python_source
    if type(raw) is not bytes or len(raw)>MAX_BYTES:raise InputDiscoveryError('Python input requires at most 16 MiB')
    try:
        plan=extract(raw.decode('utf-8-sig'))
        target=dict(file=str(filename),sha256=hashlib.sha256(raw).hexdigest(),program=plan['program'])
        return analyze_plan(plan, target, saved_path_count=saved_path_count, saved_bindings=saved_bindings)
    except (InputContractError,UnicodeError,KeyError,IndexError,TypeError,ValueError,AttributeError,RecursionError) as error:
        raise InputDiscoveryError(str(error)) from error


def discover_file(path):
    with Path(path).open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    return discover_inputs(raw,filename=str(path))
