"""Bounded, read-only evaluation of offline robot data and geometry."""

from dataclasses import dataclass, replace
from itertools import product
import math
import sys

from . import runtime as rt
from .extended import mirror
from .input_value_conversions import (
    MAX_SCALAR_CHOICES, MAX_SERVICE_CASES, UNKNOWN, Value, checked_cartesian_facts, convert_value_facts,
    detached_facts, integer_value_bounds, materialized_geometry_cases, materialized_value,
    merge_geometry_results, real_value_bounds, scalar_options,
)
from .kinematics import SerialRobotModel
from .storage import tuple_spec


ROBOT_SNAPSHOTS = {'CURPOS': ('XYZWPREXT',), 'CURJPOS': ('JOINTPOS', 9)}
ROBOT_RANGE_QUERIES = {'IN_RANGE', 'J_IN_RANGE', 'CHECK_EPOS'}
ROBOT_CONVERSIONS = {'JOINT2POS': 4, 'POS2JOINT': 7}
CONFIG_TEXT_CONVERSIONS = {'CNV_STR_CONF', 'CNV_CONF_STR', 'CNV_CNF_STRG'}
GEOMETRY_FUNCTIONS = {'MIRROR', 'FRAME', 'INV'} | rt.POSITION_AXIS_FUNCTIONS.keys()
POSE_CONSTRUCTORS = {'POS', 'VEC'} | GEOMETRY_FUNCTIONS
MODEL_SAMPLE_LIMIT = 1024


class RobotFactsUnavailable(ValueError):
    """The saved state or known operands are insufficient for evaluation."""


def constructor_schema(name, arity):
    if name == 'VEC' or name in rt.POSITION_AXIS_FUNCTIONS:
        return ['VECTOR']
    if name in ('FRAME', 'INV', ':'):
        return None
    return ['XYZWPREXT' if name == 'MIRROR' or arity == 10 else 'XYZWPR']


def _constructor_component(fact, limit, line):
    if not fact.complete or fact.uninitialized:
        return None
    choices = (fact.constant,) if fact.constant is not UNKNOWN else scalar_options(fact)
    if not choices:
        integers = integer_value_bounds(fact)
        bounds = real_value_bounds(fact)
        if bounds is None:
            return Value(spec=['REAL']) if limit is None and fact.spec == ['REAL'] else None
        low, high = bounds
        if limit is not None and not -limit <= low <= high <= limit:
            return None
        if integers is None or integers[1] - integers[0] >= MAX_SCALAR_CHOICES:
            return Value(spec=['REAL'], real_bounds=bounds)
        choices = range(integers[0], integers[1] + 1)
    values = tuple(rt.real(choice, line) for choice in choices)
    if limit is not None and any(not -limit <= value <= limit for value in values):
        return None
    if len(values) == 1:
        return Value(values[0], spec=['REAL'])
    return Value(spec=['REAL'], scalar_choices=values)


def _construct_editable_pose(name, arguments, line, *, tick):
    schema = constructor_schema(name, len(arguments))
    expected = tuple_spec(schema)
    if name == 'VEC' and len(arguments) == 3:
        limits = tuple((field, None) for field, _ in rt.record_fields(expected))
        operands = arguments
        facts = {}
    elif name == 'POS' and len(arguments) in (7, 10):
        config = arguments[6]
        if config.spec != ['CONFIG'] or not config.complete or config.facts is None:
            return None
        converted, unproven = convert_value_facts(['CONFIG'], config, tick=tick, require_safe=True)
        if unproven or any(not fact.complete or fact.uninitialized for fact in converted.facts.values()):
            return None
        facts = {(('field', 'CONFIG_DATA'), *path): fact for path, fact in converted.facts.items()}
        operands = (*arguments[:6], *arguments[7:])
        limits = rt.POS_COMPONENT_LIMITS
        if len(arguments) == 10:
            limits += tuple((field, None) for field, _ in rt.record_fields(expected)[7:])
    else:
        return None

    for (field, limit), operand in zip(limits, operands, strict=True):
        tick()
        component = _constructor_component(operand, limit, line)
        if component is None:
            return None
        facts[(('field', field),)] = component
    return Value(spec=schema, facts=facts)


def _project_pose_axis(name, value, *, tick):
    pose = checked_cartesian_facts(value, tick=tick)
    if pose is None:
        return None
    if pose.spec != ['POSITION']:
        pose, unproven = convert_value_facts(['POSITION'], pose, tick=tick, require_safe=True)
        if unproven:
            return None
    column = rt.POSITION_READ_ONLY_FIELDS[rt.POSITION_AXIS_FUNCTIONS[name]]
    facts = {}
    for field, _ in rt.record_fields(('VECTOR',)):
        address = (('field', field),)
        facts[address] = replace(pose.facts[(('field', column), *address)], position_bases=None)
    return Value(spec=['VECTOR'], facts=facts)


def _evaluate_pose(name, operands, line):
    if name == 'MIRROR':
        return mirror(*operands, line=line)
    if name == ':':
        return rt.frame_transform(*operands, line=line)
    return rt.builtin(name, operands, line)


def _invert_editable_vector(value, line):
    if not value.complete or value.facts is None:
        return None
    facts = {}
    for field, _ in rt.record_fields(('VECTOR',)):
        address = (('field', field),)
        fact = value.facts.get(address)
        component = _constructor_component(fact, None, line) if fact is not None else None
        if component is None:
            return None
        facts[address] = _signed_coordinate(-1., component)
    return Value(spec=['VECTOR'], facts=facts)


def _evaluate_pose_cases(name, arguments, line, *, tick):
    options = []
    count = 1
    for value in arguments:
        cases = materialized_geometry_cases(value, limit=MAX_SERVICE_CASES // count, tick=tick)
        if not cases:
            return None
        count *= len(cases)
        options.append(cases)

    results = []
    try:
        for operands in product(*options):
            tick()
            results.append(detached_facts(_evaluate_pose(name, operands, line)))
    except (rt.KarelRuntimeError, ValueError, ArithmeticError):
        # A possible failing case cannot establish a checked result, but
        # successful cases can still reach subsequent source operations.
        return None
    return merge_geometry_results(results)


_IDENTITY_ROTATION = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))
_EXTERNAL_FIELDS = frozenset(('EXT1', 'EXT2', 'EXT3'))


def _translation_paths(spec):
    location = (('field', 'LOCATION'),) if spec[0] == 'POSITION' else ()
    return tuple(location + (('field', field),) for field in ('X', 'Y', 'Z'))


@dataclass(frozen=True)
class _FrameSample:
    raw: rt.Structure
    translation: tuple[Value, ...]
    config: dict
    axes: dict


def _prepare_frame_sample(value, line, *, tick):
    """Use neutral values for editable fields that do not affect rotation."""
    if not value.complete or value.facts is None or not value.spec:
        return None
    paths = _translation_paths(value.spec)
    if value.spec == ['VECTOR']:
        coordinates = tuple(
            _constructor_component(value.facts[path], None, line) if path in value.facts else None
            for path in paths
        )
        if any(fact is None for fact in coordinates):
            return None
        config, axes = {}, {}
    else:
        value = checked_cartesian_facts(value, tick=tick)
        if value is None:
            return None
        coordinates = tuple(value.facts[path] for path in paths)
        config = {path: fact for path, fact in value.facts.items() if path[0] == ('field', 'CONFIG_DATA')}
        axes = {path: fact for path, fact in value.facts.items() if path[0][1] in _EXTERNAL_FIELDS}

    sample = value.facts.copy()
    editable = dict(zip(paths, coordinates, strict=True)) | config | axes
    for path, fact in editable.items():
        if fact.constant is UNKNOWN:
            sample[path] = Value(False if fact.spec == ['BOOLEAN'] else 0, spec=fact.spec)
    raw = materialized_value(replace(value, facts=sample))
    return None if raw is UNKNOWN else _FrameSample(raw, coordinates, config, axes)


def _signed_coordinate(factor, fact):
    if fact.constant is not UNKNOWN:
        return Value(factor * fact.constant, spec=['REAL'])
    choices = tuple(factor * item for item in fact.scalar_choices)
    bounds = real_value_bounds(fact)
    if bounds is not None and factor < 0.:
        bounds = (-bounds[1], -bounds[0])
    return Value(spec=['REAL'], scalar_choices=choices, real_bounds=bounds)


def _affine_real_bounds(terms):
    """Enclose the rounded dot product and offset for up to four terms."""
    products = []
    for factor, fact in terms:
        bounds = real_value_bounds(fact)
        if bounds is None:
            return None
        products.append(sorted(factor * endpoint for endpoint in bounds))
    if any(not math.isfinite(endpoint) for pair in products for endpoint in pair):
        return None
    try:
        magnitude = math.fsum(max(abs(low), abs(high)) for low, high in products)
    except OverflowError:
        return None
    # Leave room for intermediate sums, including the compensation in newer Python sum().
    # Products are already rounded. Pad for the dot product and the separate offset addition.
    if magnitude > sys.float_info.max / 8:
        return None
    error = 8 * math.ulp(magnitude)
    lower = math.fsum(low for low, _ in products)
    upper = math.fsum(high for _, high in products)
    return (math.nextafter(lower - error, -math.inf), math.nextafter(upper + error, math.inf))


def _affine_translation_facts(rotation, offset, coordinates):
    """Check each editable output coordinate over every admitted input."""
    projected = []
    for row, bias in zip(rotation, offset, strict=True):
        terms = [(factor, fact) for factor, fact in zip(row, coordinates, strict=True)
                 if factor != 0. and fact.constant != 0.]
        if bias.constant != 0.:
            terms.append((1., bias))
        if all(fact.constant is not UNKNOWN for _, fact in terms):
            projected.append(None)
            continue
        if len(terms) == 1 and abs(terms[0][0]) == 1.:
            projected.append(_signed_coordinate(*terms[0]))
            continue
        bounds = _affine_real_bounds(terms)
        if bounds is None:
            return None
        projected.append(Value(spec=['REAL'], real_bounds=bounds))
    return projected


def _project_frame_sample(raw, translation, config, axes):
    result = detached_facts(raw)
    for path, fact in zip(_translation_paths(result.spec), translation, strict=True):
        if fact is not None:
            result.facts[path] = fact
    if result.spec != ['VECTOR']:
        result.facts.update(config)
    if result.spec == ['XYZWPREXT']:
        result.facts.update(axes)
    return result


def _inverse_editable_pose(value, line, *, tick):
    sample = _prepare_frame_sample(value, line, tick=tick)
    if sample is None:
        return None
    rotation, _, _ = rt._frame_parts(sample.raw, line)
    inverse = tuple(tuple(-item for item in column) for column in zip(*rotation, strict=True))
    zero_offset = (Value(0., spec=['REAL']),) * 3
    translation = _affine_translation_facts(inverse, zero_offset, sample.translation)
    if translation is None:
        return None
    result = _evaluate_pose('INV', (sample.raw,), line)
    return _project_frame_sample(result, translation, sample.config, sample.axes)


def _compose_editable_frames(arguments, line, *, tick):
    left, right = (_prepare_frame_sample(value, line, tick=tick) for value in arguments)
    if left is None or right is None:
        return None
    rotation = _IDENTITY_ROTATION if left.raw.spec == ('VECTOR',) else rt._frame_parts(left.raw, line)[0]
    translation = _affine_translation_facts(rotation, left.translation, right.translation)
    if translation is None:
        return None
    result = _evaluate_pose(':', (left.raw, right.raw), line)
    axes = right.axes if right.raw.spec == ('XYZWPREXT',) else left.axes
    return _project_frame_sample(result, translation, right.config, axes)


def _frame_with_editable_origin(arguments, values, line, *, tick):
    if len(arguments) not in (4, 5) or arguments[3].spec == ['CONFIG']:
        return None
    defining = (*values[:3], *values[4:])
    if any(item is UNKNOWN for item in defining):
        return None
    origin = _prepare_frame_sample(arguments[3], line, tick=tick)
    if origin is None:
        return None
    result = _evaluate_pose('FRAME', (*values[:3], origin.raw, *values[4:]), line)
    return _project_frame_sample(result, origin.translation, origin.config, origin.axes)


def construct_pose(name, arguments, line, *, tick):
    values = [materialized_value(value) for value in arguments]
    with rt._numeric_scope('pythonic'):
        if all(value is not UNKNOWN for value in values):
            return detached_facts(_evaluate_pose(name, values, line))
        if name in ('POS', 'VEC'):
            return _construct_editable_pose(name, arguments, line, tick=tick)
        if name in rt.POSITION_AXIS_FUNCTIONS and len(arguments) == 1:
            return _project_pose_axis(name, arguments[0], tick=tick)
        if name == 'INV' and len(arguments) == 1 and arguments[0].spec == ['VECTOR']:
            return _invert_editable_vector(arguments[0], line)
        result = _evaluate_pose_cases(name, arguments, line, tick=tick)
        if result is not None:
            return result
        if name == 'INV' and len(arguments) == 1:
            return _inverse_editable_pose(arguments[0], line, tick=tick)
        if name == ':' and len(arguments) == 2:
            return _compose_editable_frames(arguments, line, tick=tick)
        if name == 'FRAME':
            return _frame_with_editable_origin(arguments, values, line, tick=tick)
        return None


def capture_geometry_value(value, operation, line):
    """Apply the checked context-free operand capture before later operands run."""
    raw = materialized_value(value)
    if raw is UNKNOWN or not value.spec:
        return value
    with rt._numeric_scope('pythonic'):
        if operation == 'MIRROR':
            captured = rt.service_value(raw, line)
        elif value.spec[0] == 'VECTOR':
            captured = rt.vector_value(raw, line)
        elif value.spec[0] == 'CONFIG':
            captured = rt.positional_value(('CONFIG',), raw, line)
        else:
            captured = rt.frame_value(raw, line, expected=tuple_spec(value.spec))
    return detached_facts(captured)


def compare_pose_facts(values, tolerance, external_tolerance, line):
    operands = [materialized_value(value) for value in values]
    if tolerance is None:
        raise RobotFactsUnavailable('Pose comparison needs explicit host tolerances at run time')
    if any(value.spec == ['XYZWPREXT'] for value in values) and external_tolerance is None:
        raise RobotFactsUnavailable('Extended-pose comparison needs explicit external-axis tolerances')
    if any(value is UNKNOWN for value in operands):
        raise RobotFactsUnavailable('Pose comparison needs its source positions at run time')
    with rt._numeric_scope('pythonic'):
        answer = rt.positions_close(*operands, tolerance, line, external_tolerance=external_tolerance)
    return Value(answer, spec=['BOOLEAN'])


def unpos_output_fields(with_axes):
    return rt.record_fields(('XYZWPREXT',) if with_axes else ('XYZWPR',))


def capture_unpos_value(value, line, *, with_axes, tick):
    if not value.spec:
        return None
    if value.uninitialized or any(fact.uninitialized for fact in (value.facts or {}).values()):
        rt.require(rt.UNINITIALIZED, line)
    raw = materialized_value(value)
    if raw is not UNKNOWN:
        with rt._numeric_scope('pythonic'):
            return detached_facts(rt.unpos_source(raw, tuple_spec(value.spec), line, with_axes=with_axes))

    pose = checked_cartesian_facts(value, tick=tick)
    if pose is None:
        return None
    target = ['XYZWPREXT'] if with_axes else ['XYZWPR']
    if pose.spec == ['POSITION']:
        converted, unproven = convert_value_facts(target, pose, tick=tick, require_safe=True)
        return None if unproven else converted

    # UNPOS copies WPR angles as stored. The Cartesian assignment converter
    # canonicalizes them, so it is used only when unpacking a POSITION.
    facts = {}
    for field, schema in unpos_output_fields(with_axes):
        address = (('field', field),)
        if schema == ('CONFIG',):
            facts.update((path, fact) for path, fact in pose.facts.items() if path[:1] == address)
        else:
            facts[address] = pose.facts.get(address, Value(0., spec=['REAL']))
    return Value(spec=target, facts=facts)


def unpos_output_facts(value, specs, line):
    fields = unpos_output_fields(value.spec == ['XYZWPREXT'])
    if specs != [list(spec) for _, spec in fields]:
        raise rt.KarelRuntimeError('UNPOS requires exact writable output types', line)

    def component(field, schema):
        address = (('field', field),)
        if schema == ('CONFIG',):
            facts = {path[1:]: fact for path, fact in value.facts.items() if path[:1] == address}
            return Value(spec=['CONFIG'], facts=facts)
        return value.facts[address]
    return [component(field, schema) for field, schema in fields]


def current_robot_facts(robot, operation, line, *, select):
    if operation == 'CURPOS' and robot.current is not None and robot.current.position is None:
        if type(robot.model) is not SerialRobotModel:
            raise RobotFactsUnavailable('CURPOS requires a saved pose or the portable DH model')
        robot = select()
    with rt._numeric_scope('pythonic'):
        return detached_facts(robot.current_value(operation, line))


def check_robot_range(robot, operation, arguments, line, *, select, tick):
    values = [materialized_value(value) for value in arguments]
    if any(value is UNKNOWN for value in values):
        raise RobotFactsUnavailable(operation+' needs the source position at run time')
    point = values[0]
    with rt._numeric_scope('pythonic'):
        if operation != 'CHECK_EPOS' and isinstance(point, rt.JointPosition):
            return robot.in_range(point, operation, line)
        model = robot.model
        if type(model) is not SerialRobotModel:
            raise RobotFactsUnavailable(operation+' requires a saved portable DH model')
        if operation == 'CHECK_EPOS':
            frame, tool = (rt.frame_value(value, line) for value in values[1:])
            if isinstance(point, rt.JointPosition):
                # Use the same bounded forward conversion as the runtime. The
                # temporary context publishes only to local conversion outputs.
                point = rt.ExecutionContext(robot=robot)._forward_pose(point, frame, tool, None, line)
        else:
            robot = select()
            frame, tool = robot.frame(robot.active_frame), robot.tool(robot.active_tool)
        point = rt.frame_value(point, line)
        checked = 0

        def checkpoint():
            nonlocal checked
            checked += 1
            if checked > MODEL_SAMPLE_LIMIT:
                raise RobotFactsUnavailable(operation+' exceeded the discovery model-sample limit')
            tick(1 + model.axes)

        reference = robot.current.joints if robot.current is not None else None
        return model.reachable(point, frame, tool, reference=reference, check=checkpoint)


def _run_portable_model(robot, operation, evaluate, tick, sample_limit=None):
    if sample_limit is None:
        sample_limit = MODEL_SAMPLE_LIMIT
    if type(robot.model) is not SerialRobotModel:
        raise RobotFactsUnavailable(operation+' requires the portable DH model')
    samples = 0
    interrupted = None

    def checkpoint():
        nonlocal samples, interrupted
        samples += 1
        try:
            if samples > sample_limit:
                raise RobotFactsUnavailable(operation+' exceeded the discovery model-sample limit')
            tick(1 + robot.model.axes)
        except Exception as error:
            interrupted = error
            raise

    checkpoint()
    try:
        with rt._numeric_scope('pythonic'):
            return evaluate(rt.ExecutionContext(robot=robot), checkpoint)
    except rt.KarelRuntimeError as error:
        if interrupted is not None and error.__cause__ is interrupted:
            raise interrupted from None
        raise


def evaluate_robot_assignment(robot, target, value, line, tick, *, operation='Kinematic assignment', sample_limit=None):
    return _run_portable_model(
        robot, operation,
        lambda context, check: context.kinematic_assignment(
            None, target, value, line, group=robot.active_group, check=check,
        ),
        tick, MODEL_SAMPLE_LIMIT if sample_limit is None else sample_limit,
    )


def convert_known_robot_value(robot, target, value, line, tick, *, operation):
    source = materialized_value(value)
    if source is UNKNOWN:
        raise RobotFactsUnavailable(operation+' requires known position data at run time')
    converted = evaluate_robot_assignment(robot, tuple_spec(target), source, line, tick, operation=operation)
    return detached_facts(converted)


def _convert_model_leaf(context, expected, value, line, check):
    check()
    return context.kinematic_assignment(None, expected, value, line, group=context.robot.active_group, check=check)


def evaluate_robot_aggregate(robot, conversion, target, value, line, tick, *, operation):
    """Preflight the whole ARRAY or STRUCTURE and meter one private conversion."""
    def evaluate(context, check):
        if conversion == 'kinematic_array':
            source, result = rt.prepare_kinematic_array(target, value, line)
            leaf = rt.array_leaf_spec(result.spec)
            source_cells = rt._array_conversion_cells(source)
            result_cells = rt._array_conversion_cells(result)
            pending = ((output, index, leaf, storage[key])
                       for (storage, key), (output, index) in zip(source_cells, result_cells, strict=True))
        else:
            result, pending = rt.prepare_kinematic_record(target, value, line)
        for storage, key, expected, item in pending:
            storage[key] = _convert_model_leaf(context, expected, item, line, check)
        if conversion == 'kinematic_record':
            return rt._partial_aggregate_value(result.spec, result, line)
        return result

    return _run_portable_model(robot, operation, evaluate, tick, MODEL_SAMPLE_LIMIT)


def _reference(spec):
    expected = tuple_spec(spec)
    return rt.Reference(expected, {'value': rt.initial_value(expected)}, 'value')


def _output_facts(reference):
    raw = reference.raw()
    if isinstance(raw, (rt.Structure, rt.JointPosition, rt.Array)):
        return detached_facts(raw)
    return Value(raw, spec=list(reference.spec))


def convert_robot_coordinates(robot, operation, inputs, outputs, line, tick):
    def evaluate(context, check):
        values = []
        for index, value in enumerate(inputs):
            if operation == 'POS2JOINT' and index == 6 and robot.model.external_axes == 0:
                if not value.spec or value.spec[0] != 'ARRAY':
                    raise RobotFactsUnavailable('POS2JOINT needs a known external-axis ARRAY shape')
                # The portable model ignores the contents in this case.
                values.append(rt.Array(('ARRAY', 1, ('REAL',))))
                continue
            captured = materialized_value(value)
            if captured is UNKNOWN:
                raise RobotFactsUnavailable(operation+' needs its input data at run time')
            values.append(rt.service_value(captured, line))
        if operation == 'JOINT2POS':
            sizes = rt.array_dimensions(tuple_spec(outputs[2]))
            if len(sizes) != 1 or type(sizes[0]) is not int:
                raise RobotFactsUnavailable('JOINT2POS needs a known external-axis output width')
            if not 1 <= sizes[0] <= 3:
                raise rt.KarelRuntimeError('Portable DH forward output requires 1..3 external-axis slots', line)
        references = [_reference(spec) for spec in outputs]
        context.kinematics(operation, values + references, line, check=check)
        return [_output_facts(reference) for reference in references]

    return _run_portable_model(robot, operation, evaluate, tick, MODEL_SAMPLE_LIMIT)


def convert_config_text(operation, source, outputs, line, *, group=None, formats=None):
    value = materialized_value(source)
    if value is UNKNOWN:
        raise RobotFactsUnavailable(operation+' needs its input data at run time')
    with rt._numeric_scope('pythonic'):
        refs = [_reference(spec) for spec in outputs]
        if operation == 'CNV_CNF_STRG':
            # Supply the caller group explicitly, so invocation needs no program state.
            rt.ExecutionContext(config_text=formats).invoke(None, operation, [value, *refs, group], line)
        else:
            rt.config_text_conversion(operation, value, *refs, line=line, group=group, formats=formats)
        result = [_output_facts(reference) for reference in refs]
    if len(result) == 2 and result[-1].constant != 0:
        result[0] = None
    return result
