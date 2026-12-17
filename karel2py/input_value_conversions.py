"""Bounded storage and record conversion facts for generated input discovery."""

from dataclasses import dataclass, replace
from itertools import islice, product
import math
import sys

from . import runtime as rt
from .extended import _variable_compatible
from .input_guard_ranges import GuardInterval, guard_interval_bounds
from .record_schemas import _record_pair
from .storage import list_spec, tuple_spec


UNKNOWN = object()
SCALARS = {'INTEGER', 'BYTE', 'SHORT', 'REAL', 'BOOLEAN', 'STRING', 'NUMERIC'}
MAX_SCALAR_CHOICES = 8
MAX_SERVICE_CASES = 24
BOUNDED_INTEGER_UNARY = frozenset(('+', '-', 'NOT'))
BOUNDED_INTEGER_BINARY = frozenset(('+', '-', '*', 'DIV', 'MOD', 'AND', 'OR'))
INTEGER_COMPARISONS = frozenset(('=', '<>', '<', '<=', '>', '>='))
BOUNDED_TEXT_BUILTINS = frozenset(('SUB_STR', 'STR_LEN', 'INDEX', 'CHR', 'ORD'))
MONOTONE_NUMERIC_BUILTINS = frozenset(('SQRT', 'LN', 'EXP', 'ROUND', 'TRUNC'))
BOUNDED_NUMERIC_BUILTINS = MONOTONE_NUMERIC_BUILTINS | frozenset(rt.UNARY_TRIG_FUNCTIONS)
INTEGER_DOMAINS = {'BYTE': (0, 255), 'SHORT': (-32768, 32766), 'INTEGER': (-2147483648, 2147483647)}


@dataclass
class Value:
    constant: object = UNKNOWN
    complete: bool = True
    spec: object = None
    facts: object = None
    path_records: tuple | None = None
    uninitialized: bool = False  # Positive proof, separate from incomplete knowledge.
    whole_record_missing: bool = False
    scalar_choices: tuple = ()
    integer_bounds: tuple[int, int] | None = None
    position_bases: tuple | None = None  # Empty means a validated but variable basis.
    real_bounds: GuardInterval | None = None
    guard_index_source: object | None = None  # Transient proof for checked, read-only selectors.


def scalar_options(value, *, real=False):
    """Return finite literal alternatives only when every path supplies a value."""
    if not value.complete or value.uninitialized:
        return ()
    item = value.constant
    if type(item) in (bool, int, str) or (real and type(item) is float and math.isfinite(item)):
        return (item,)
    return value.scalar_choices


def merge_scalar_choices(groups):
    choices = {}
    for group in groups:
        if not group:
            return ()
        for value in group:
            choices[type(value), value] = value
            if len(choices) > MAX_SCALAR_CHOICES:
                return ()
    return tuple(choices.values())


def bounded_string_concat(left, right):
    """Keep finite STRING results only when every combination is valid."""
    if not left or not right or len(left) * len(right) > MAX_SERVICE_CASES:
        return ()
    if any(type(value) is not str or not value.isascii() for value in (*left, *right)):
        return ()
    if max(map(len, left)) + max(map(len, right)) > 254:
        return ()
    return merge_scalar_choices((first + second,) for first, second in product(left, right))


def evaluated_scalar_builtin(name, arguments, line=None):
    with rt._numeric_scope('pythonic'):
        result = rt.builtin(name, arguments, line)
    if type(result) not in (int, float, str) or type(result) is float and not math.isfinite(result):
        raise ValueError('Expected a finite scalar result')
    return result


def bounded_text_builtin_choices(name, operands, line=None):
    """Use the same runtime function for each bounded combination of inputs."""
    if name not in BOUNDED_TEXT_BUILTINS or not 1 <= math.prod(map(len, operands)) <= MAX_SERVICE_CASES:
        return ()
    return merge_scalar_choices((evaluated_scalar_builtin(name, choice, line),) for choice in product(*operands))


def integer_value_bounds(value):
    if not value.complete or value.uninitialized:
        return None
    if type(value.constant) is int:
        bounds = (value.constant, value.constant)
    elif value.constant is UNKNOWN and value.spec and value.spec[0] in INTEGER_DOMAINS:
        choices = value.scalar_choices
        if choices:
            if any(type(item) is not int for item in choices):
                return None
            bounds = (min(choices), max(choices))
        else:
            bounds = value.integer_bounds or INTEGER_DOMAINS[value.spec[0]]
    else:
        return None
    lower, upper = INTEGER_DOMAINS['INTEGER']
    return bounds if lower <= bounds[0] <= bounds[1] <= upper else None


def with_integer_storage_bounds(value):
    """Supply declared bounds for a checked read of integral storage."""
    if (not value.complete or value.uninitialized or value.constant is not UNKNOWN
            or value.scalar_choices or value.integer_bounds is not None
            or not value.spec or value.spec[0] not in INTEGER_DOMAINS):
        return value
    kind = value.spec[0]
    lower, upper = INTEGER_DOMAINS[kind]
    if kind == 'INTEGER':
        upper -= 1  # MAXINT is valid in expressions but reserved in INTEGER storage.
    return replace(value, integer_bounds=(lower, upper))


def real_value_bounds(value):
    """Return the finite range of a REAL or of an exactly widenable integer."""
    if not value.complete or value.uninitialized:
        return None
    integers = integer_value_bounds(value)
    if integers is not None:
        return tuple(map(float, integers))
    if type(value.constant) is float:
        bounds = (value.constant, value.constant)
    elif value.constant is UNKNOWN and value.spec == ['REAL']:
        choices = value.scalar_choices
        if choices and all(type(item) is float and math.isfinite(item) for item in choices):
            bounds = (min(choices), max(choices))
        else:
            bounds = guard_interval_bounds(value.real_bounds) if value.real_bounds is not None else None
    else:
        return None
    if bounds is not None and all(math.isfinite(item) for item in bounds):
        return bounds
    return None


def bounded_numeric_builtin_result(name, values, line=None):
    """Check finite arguments or a supported monotone function's input range."""
    if name not in BOUNDED_NUMERIC_BUILTINS or len(values) != 1:
        return None
    argument, = values
    choices = scalar_options(argument, real=True)
    if not choices and name in rt.UNARY_TRIG_FUNCTIONS:
        limits = integer_value_bounds(argument)
        if limits is not None and limits[1] - limits[0] < MAX_SERVICE_CASES:
            choices = range(limits[0], limits[1] + 1)
    if choices and all(type(item) in (int, float) for item in choices):
        results = [Value(evaluated_scalar_builtin(name, (item,), line)) for item in choices]
        schema = rt.INTEGER if name in ('ROUND', 'TRUNC') else rt.REAL
        return _merged_known_field(schema, results)
    if name not in MONOTONE_NUMERIC_BUILTINS:
        return None
    limits = real_value_bounds(argument)
    if limits is None:
        return None
    low, high = (evaluated_scalar_builtin(name, (item,), line) for item in limits)
    if name in ('ROUND', 'TRUNC'):
        if low == high:
            return Value(low, spec=['INTEGER'])
        return Value(spec=['INTEGER'], integer_bounds=(low, high))
    if name in ('LN', 'EXP'):
        # Allow libm rounding near the endpoints and leave overflow unresolved.
        if name == 'EXP' and limits[1] >= math.nextafter(math.log(sys.float_info.max), -math.inf):
            return None
        low -= 4 * math.ulp(low)
        high += 4 * math.ulp(high)
        if name == 'EXP':
            low = max(0., low)
        if not math.isfinite(high):
            return None
    return Value(spec=['REAL'], real_bounds=(low, high))


def _real_integral_storage_facts(spec, value):
    """Project Pythonic truncation only when all results fit initialized storage."""
    bounds = real_value_bounds(value)
    if bounds is None:
        return None
    low, high = map(math.trunc, bounds)
    minimum, maximum = INTEGER_DOMAINS[spec[0]]
    if spec == ['INTEGER']:
        maximum -= 1  # MAXINT is reserved in INTEGER cells.
    if not minimum <= low <= high <= maximum:
        return None
    if low == high:
        return Value(low, spec=spec)
    choices = tuple(dict.fromkeys(map(math.trunc, value.scalar_choices)))
    return Value(spec=spec, scalar_choices=choices, integer_bounds=(low, high))


def _bounded_comparison_result(operator, values, *, real):
    bounds = real_value_bounds if real else integer_value_bounds
    limits = [bounds(value) for value in values]
    if None in limits:
        return None
    (left_low, left_high), (right_low, right_high) = limits
    if operator in ('>', '>='):
        left_low, left_high, right_low, right_high = right_low, right_high, left_low, left_high
        operator = '<' if operator == '>' else '<='
    if operator == '<':
        always, never = left_high < right_low, left_low >= right_high
    elif operator == '<=':
        always, never = left_high <= right_low, left_low > right_high
    else:
        always = left_low == left_high == right_low == right_high
        never = left_high < right_low or right_high < left_low
        if operator == '<>':
            always, never = never, always
    return Value(always, spec=['BOOLEAN']) if always or never else None


def _real_operator_bounds(operator, values):
    """Apply a Pythonic numeric operation at the extrema of its input ranges."""
    limits = [real_value_bounds(value) for value in values]
    if None in limits:
        return None
    low, high = limits[0]
    if len(limits) == 1:
        if operator == '+':
            bounds = (low, high)
        elif operator == '-':
            bounds = (-high, -low)
        else:  # ABS
            bounds = (0. if low <= 0. <= high else min(abs(low), abs(high)), max(abs(low), abs(high)))
    else:
        right_low, right_high = limits[1]
        if operator == '/' and right_low <= 0. <= right_high:
            return None
        try:
            with rt._numeric_scope('pythonic'):
                corners = [rt.binary(operator, *pair) for pair in product(*limits)]
        except rt.KarelRuntimeError:
            return None
        bounds = (min(corners), max(corners))
    return Value(spec=['REAL'], real_bounds=bounds)


def _integer_operator_bounds(operator, values):
    """Retain safe intervals when exact integer choices are unavailable."""
    limits = [integer_value_bounds(value) for value in values]
    if any(limit is None for limit in limits):
        return None
    lo, hi = limits[0]
    if len(limits) == 1:
        if operator == '-':
            lo, hi = -hi, -lo
        elif operator == 'ABS':
            lo, hi = 0 if lo <= 0 <= hi else min(abs(lo), abs(hi)), max(abs(lo), abs(hi))
        elif operator != '+':
            return None
    else:
        other_lo, other_hi = limits[1]
        if operator == 'MOD' and other_lo == other_hi and other_lo != 0:
            lo, hi = (0, other_hi - 1) if other_lo > 0 else (other_lo + 1, 0)
        elif operator == 'AND':
            masks = [lower for lower, upper in limits if 0 <= lower == upper]
            if not masks:
                return None
            lo, hi = 0, min(masks)
        elif operator == '+':
            lo, hi = lo + other_lo, hi + other_hi
        elif operator == '-':
            lo, hi = lo - other_hi, hi - other_lo
        else:
            return None
    lower, upper = INTEGER_DOMAINS['INTEGER']
    if lo < lower or hi > upper:
        return None
    if lo == hi:
        return Value(lo, spec=['INTEGER'])
    return Value(spec=['INTEGER'], integer_bounds=(lo, hi))


def bounded_operator_choices(operator, operands):
    """Fold finite concatenation or INTEGER choices using Pythonic runtime operations."""
    arity = len(operands)
    if operator == '+' and arity == 2:
        strings = bounded_string_concat(*operands)
        if strings:
            return strings
    if not ((arity == 1 and (operator in BOUNDED_INTEGER_UNARY or operator == 'ABS'))
            or (arity == 2 and (operator in BOUNDED_INTEGER_BINARY or operator in INTEGER_COMPARISONS))):
        return ()
    if not 1 <= math.prod(map(len, operands)) <= MAX_SERVICE_CASES:
        return ()
    if any(type(value) is not int for options in operands for value in options):
        return ()
    operation = rt.unary if arity == 1 else rt.binary
    with rt._numeric_scope('pythonic'):
        if operator == 'ABS':
            results = merge_scalar_choices((rt.builtin(operator, case),) for case in product(*operands))
        else:
            results = merge_scalar_choices((operation(operator, *case),) for case in product(*operands))
    # MAXINT is reserved in INTEGER cells. Only carry storable exact choices.
    return () if INTEGER_DOMAINS['INTEGER'][1] in results else results


def bounded_operator_result(operator, values):
    """Evaluate supported finite scalar alternatives in either discovery path."""
    try:
        choices = bounded_operator_choices(operator, tuple(scalar_options(value) for value in values))
    except rt.KarelRuntimeError:
        return None
    if choices:
        integer = type(choices[0]) is int
        spec = ['BOOLEAN'] if type(choices[0]) is bool else ['INTEGER'] if integer else ['STRING', 254]
        if len(choices) == 1:
            return Value(choices[0], spec=spec)
        bounds = (min(choices), max(choices)) if integer else None
        return Value(spec=spec, scalar_choices=choices, integer_bounds=bounds)
    real = any(value.spec == ['REAL'] or type(value.constant) is float for value in values)
    if operator in INTEGER_COMPARISONS:
        return _bounded_comparison_result(operator, values, real=real)
    if (real or operator == '/') and operator in ('+', '-', '*', '/', 'ABS'):
        return _real_operator_bounds(operator, values)
    if operator in ('MOD', 'AND', '+', '-', 'ABS'):
        return _integer_operator_bounds(operator, values)
    return None


def operand_cases(values, indices):
    """Expand only bounded input operands, leaving other facts unknown."""
    from itertools import product

    constants = [value.constant for value in values]
    choices = [scalar_options(values[index]) or (constants[index],) for index in indices]
    if not any(len(options) > 1 for options in choices):
        return ()
    if math.prod(map(len, choices)) > MAX_SERVICE_CASES:
        return ()
    cases = []
    for options in product(*choices):
        case = constants.copy()
        for index, option in zip(indices, options):
            case[index] = option
        cases.append(case)
    return cases


def array_dimensions(spec):
    dimensions = []
    while spec and spec[0] == 'ARRAY':
        dimensions.extend(spec[1] if type(spec[1]) is list else [spec[1]])
        spec = spec[2]
    return dimensions, spec


def stored_value(spec, value):
    """Availability and schema facts after storage."""
    constant, complete = value.constant, value.complete
    uninitialized = value.uninitialized and spec == value.spec
    if spec == ['REAL'] and type(constant) is int:
        constant = float(constant) if constant.bit_length() <= 64 else UNKNOWN
    if spec and spec[0] == 'STRING' and type(constant) is str:
        capacity = spec[1] if len(spec) > 1 else None
        if type(capacity) is not int or len(constant) > capacity:
            constant = UNKNOWN
    elif spec and spec[0] in INTEGER_DOMAINS and (type(constant) is float or value.spec == ['REAL']):
        if spec == ['SHORT'] and type(constant) is float and math.isfinite(constant) and math.trunc(constant) == 32767:
            return Value(complete=False, spec=spec, uninitialized=True)
        return _real_integral_storage_facts(spec, value) or Value(complete=False, spec=spec)
    if spec == ['SHORT'] and constant == 32767:
        complete, uninitialized = False, True
    bounds = value.integer_bounds
    domain = INTEGER_DOMAINS.get(spec[0]) if spec else None
    if bounds is not None and domain is not None:
        lower, upper = domain
        if spec == ['INTEGER']:
            upper -= 1  # MAXINT is a valid expression but reserved in INTEGER cells.
        if not lower <= bounds[0] <= bounds[1] <= upper:
            bounds = None
    else:
        bounds = None
    if spec == ['SHORT'] and value.constant is UNKNOWN and value.spec not in (['SHORT'], ['BYTE']) and bounds is None:
        complete = False
    if spec and spec[0] == 'ARRAY' and value.spec and value.spec[0] == 'ARRAY':
        _, target = array_dimensions(spec)
        _, source = array_dimensions(value.spec)
        if target == ['SHORT'] and source != target:
            complete = False
    choices = ()
    if value.scalar_choices and value.spec and spec:
        if spec == ['REAL']:
            if value.spec == spec and all(type(item) is float and math.isfinite(item) for item in value.scalar_choices):
                choices = value.scalar_choices
            elif value.spec[0] in INTEGER_DOMAINS and all(
                type(item) is int and -2147483648 <= item <= 2147483647 for item in value.scalar_choices
            ):
                choices = tuple(float(item) for item in value.scalar_choices)
        elif value.spec[0] == spec[0]:
            if spec[0] in ('INTEGER', 'BOOLEAN'):
                choices = value.scalar_choices
            elif spec[0] == 'STRING' and type(spec[1]) is int and all(
                type(item) is str and len(item) <= spec[1] for item in value.scalar_choices
            ):
                choices = value.scalar_choices
    real_bounds = real_value_bounds(value) if spec == ['REAL'] and constant is UNKNOWN else None
    return Value(constant, complete, spec, uninitialized=uninitialized, scalar_choices=choices,
                 integer_bounds=bounds if complete and not uninitialized else None, real_bounds=real_bounds)


def _indices(shape):
    for coordinates in product(*(range(1, size + 1) for size in shape)):
        yield tuple(('index', index) for index in coordinates)


def _children(spec):
    """Yield relative logical addresses and runtime slots of a concrete value."""
    if spec[0] in rt.RECORD_TYPES:
        for name, field in rt.record_fields(spec):
            yield (('field', name),), name, field
    elif spec[0] == 'JOINTPOS':
        for index in range(spec[1]):
            yield (('index', index + 1),), index, ('REAL',)
    elif spec[0] == 'ARRAY':
        for index, address in enumerate(_indices(rt.array_shape(spec))):
            yield address, index, spec[2]


def _leaf_specs(spec, path):
    if spec[0] in SCALARS:
        yield path, spec
        return
    for parts, _, child in _children(spec):
        yield from _leaf_specs(child, path + parts)


def ordinary_scalar_addresses(spec, *, limit, tick):
    """Enumerate a bounded storage region of user records, arrays and scalars."""
    schema = tuple_spec(spec)
    pending = [schema]
    while pending:
        tick()
        current = pending.pop()
        kind = current[0]
        if kind == 'ARRAY':
            pending.append(current[2])
        elif kind == 'STRUCTURE':
            pending.extend(field for _, field in rt.record_fields(current))
        elif kind not in SCALARS:
            return None
    try:
        count = rt.scalar_leaf_count(schema, limit=limit)
    except rt.KarelRuntimeError:
        return None
    if not 0 < count <= limit:
        return None
    tick(count)
    return tuple(address for address, _ in _leaf_specs(schema, ()))


def _ordinary_write_schema(spec):
    kind = spec[0]
    if kind == 'ARRAY':
        return _ordinary_write_schema(spec[2])
    if kind == 'STRUCTURE':
        return all(_ordinary_write_schema(field) for _, field in rt.record_fields(spec))
    return kind in ('BYTE', 'SHORT', 'BOOLEAN', 'INTEGER', 'REAL', 'STRING', 'VECTOR', 'JOINTPOS')


def editable_aggregate_fields(value, spec, line, *, tick):
    """Capture initialized leaves in the runtime's aggregate field order."""
    if (not value.complete or value.whole_record_missing or value.facts is None
            or not _ordinary_write_schema(spec)):
        return None
    fields = []
    for address, schema in _leaf_specs(spec, ()):
        tick()
        fact = value.facts.get(address)
        if (fact is None or not fact.complete or fact.uninitialized or fact.spec is None
                or tuple_spec(fact.spec) != schema):
            return None
        item = fact.constant
        if item is not UNKNOWN:
            if schema[0] == 'STRING' and len(rt.ascii_string(item, line)) > schema[1]:
                raise rt.KarelRuntimeError('Aggregate value STRING exceeds its declared capacity', line)
            item = rt.require(rt.checked(schema, item, line), line)
        fields.append((schema, item))
    return tuple(fields)


def _materialize(spec, path, fact_at):
    if spec[0] in SCALARS:
        fact = fact_at(path, spec)
        if fact.uninitialized:
            return rt.UNINITIALIZED
        return fact.constant if fact.complete else UNKNOWN
    values = []
    for parts, slot, child in _children(spec):
        member = _materialize(child, path + parts, fact_at)
        if member is UNKNOWN:
            return UNKNOWN
        values.append((slot, member))
    result = rt.initial_value(spec)
    for slot, member in values:
        result.values[slot] = member
    return result


def position_basis_paths(path):
    """Stable scalar addresses of the read-only POSITION basis, in column order."""
    return tuple(path + (('field', name), ('field', axis))
                 for name in rt.POSITION_READ_ONLY_FIELDS for axis in ('X', 'Y', 'Z'))


def merge_position_bases(groups):
    groups = tuple(groups)
    if any(group is None for group in groups):
        return None
    if any(not group for group in groups):
        return ()
    cases = tuple(dict.fromkeys(basis for group in groups for basis in group))
    return cases if len(cases) <= MAX_SERVICE_CASES else ()


def _const_facts(spec, path, value, output):
    if spec[0] in SCALARS:
        missing = value is rt.UNINITIALIZED
        exact = not missing and value is not rt.UNKNOWN_BYTE
        output[path] = Value(value if exact else UNKNOWN, exact, list(spec), uninitialized=missing)
        return
    for parts, slot, child in _children(spec):
        _const_facts(child, path + parts, value.values[slot], output)
    if spec == ('POSITION',):
        addresses = position_basis_paths(path)
        basis = tuple(output[address].constant for address in addresses)
        if all(type(item) is float and math.isfinite(item) for item in basis):
            try:
                rt._position_rotation(value)
            except rt.KarelRuntimeError:
                return
            output[addresses[0]].position_bases = (basis,)


def materialized_value(value, *, allow_missing=False):
    """Create a detached value from known facts, optionally preserving missing data."""
    if not value.complete and not allow_missing:
        return UNKNOWN
    if value.spec is None or value.spec[0] in SCALARS:
        return rt.UNINITIALIZED if allow_missing and value.uninitialized else value.constant
    if value.facts is None:
        return UNKNOWN
    spec = tuple_spec(value.spec)

    def fact_at(path, schema):
        return value.facts.get(path, Value(complete=False, spec=list(schema)))

    return _materialize(spec, (), fact_at)


def detached_facts(value):
    """Capture a checked aggregate as independent scalar analysis facts."""
    facts = {}
    _const_facts(value.spec, (), value, facts)
    return Value(complete=all(fact.complete for fact in facts.values()), spec=list_spec(value.spec), facts=facts)


def data_uninit_state(value, line=None, *, tick):
    """Check UNINIT on captured data without requiring editable leaves to be exact."""
    spec = tuple_spec(value.spec)
    if not spec:
        return UNKNOWN
    if spec[0] in SCALARS and spec[0] != 'BYTE':
        return True if value.uninitialized else False if value.complete else UNKNOWN
    if spec[0] not in (*rt.DATA_RECORD_TYPES, 'JOINTPOS') or value.facts is None:
        return UNKNOWN
    if spec[0] == 'JOINTPOS':
        axes = [value.facts.get(parts) for parts, _, _ in _children(spec)]
        tick(len(axes))
        if any(axis is not None and axis.uninitialized for axis in axes):
            return True
        return False if all(axis is not None and axis.complete for axis in axes) else UNKNOWN

    def query(schema, address, *, config_turn=False):
        tick()
        if schema[0] in SCALARS:
            fact = value.facts.get(address)
            if fact is None or tuple_spec(fact.spec) != schema:
                return UNKNOWN
            if fact.uninitialized:
                return True
            if not fact.complete or (config_turn and _config_turn_bounds(fact) is None):
                return UNKNOWN
            if fact.constant is not UNKNOWN:
                rt.require(rt.checked(schema, fact.constant, line), line)
            return False
        states = [
            query(child, address + parts, config_turn=schema == ('CONFIG',) and child == rt.INTEGER)
            for parts, _, child in _children(schema)
        ]
        return UNKNOWN if UNKNOWN in states else any(states)

    with rt._numeric_scope('pythonic'):
        return query(spec, ())


def _bounded_scalar_samples(fact, limit):
    if not fact.complete or fact.uninitialized:
        return ()
    options = scalar_options(fact, real=True)
    if not options:
        if fact.spec == ['BOOLEAN']:
            options = (False, True)
        else:
            bounds = integer_value_bounds(fact)
            if bounds is not None and bounds[1] - bounds[0] < limit:
                options = range(bounds[0], bounds[1] + 1)
    return tuple(options) if len(options) <= limit else ()


def materialized_geometry_cases(value, *, limit, tick):
    """Enumerate bounded complete operands, keeping each known basis together."""
    if not value.complete or value.uninitialized:
        return ()
    known = materialized_value(value)
    if known is not UNKNOWN:
        return (known,)
    if value.facts is None:
        return _bounded_scalar_samples(value, limit)
    spec = tuple_spec(value.spec)
    if spec not in (('VECTOR',), ('CONFIG',), ('POSITION',), ('XYZWPR',), ('XYZWPREXT',)):
        return ()

    groups = []
    basis_paths = ()
    if spec == ('POSITION',):
        addresses = position_basis_paths(())
        anchor = value.facts.get(addresses[0])
        if anchor is not None and anchor.position_bases:
            basis_paths = addresses
            groups.append((basis_paths, anchor.position_bases))

    count = math.prod(len(samples) for _, samples in groups)
    fixed = {}
    for address, schema in _leaf_specs(spec, ()):
        fact = value.facts.get(address)
        if fact is None or not fact.complete or fact.uninitialized:
            return ()
        if address in basis_paths:
            continue
        samples = _bounded_scalar_samples(fact, limit // count)
        if not samples:
            return ()
        if len(samples) == 1:
            fixed[address] = samples[0]
        else:
            count *= len(samples)
            groups.append(((address,), tuple((item,) for item in samples)))
    if count > limit:
        return ()

    values = []
    for sample in product(*(samples for _, samples in groups)):
        tick(len(value.facts))
        selected = fixed.copy()
        for (addresses, _), fields in zip(groups, sample, strict=True):
            selected.update(zip(addresses, fields, strict=True))
        values.append(_materialize(spec, (), lambda address, schema: Value(selected[address], spec=list(schema))))
    return tuple(values)


def _merged_known_field(schema, facts):
    facts = tuple(facts)
    values = tuple(fact.constant for fact in facts)
    choices = merge_scalar_choices((value,) for value in values)
    bases = merge_position_bases(fact.position_bases for fact in facts) if schema == rt.REAL else None
    if len(choices) == 1:
        return Value(choices[0], spec=list(schema), position_bases=bases)
    bounds = (min(values), max(values)) if schema[0] in INTEGER_DOMAINS else None
    real_bounds = (min(values), max(values)) if schema == rt.REAL else None
    return Value(spec=list(schema), scalar_choices=choices, integer_bounds=bounds,
                 position_bases=bases, real_bounds=real_bounds)


def merge_geometry_results(results):
    """Retain common fields and finite alternatives from checked geometry outcomes."""
    spec = results[0].spec
    if any(result.spec != spec for result in results[1:]):
        return None
    facts = {
        address: _merged_known_field(schema, (result.facts[address] for result in results))
        for address, schema in _leaf_specs(tuple_spec(spec), ())
    }
    return Value(spec=spec, facts=facts)


def _cast_scalar(expected, actual, source):
    schema = list(expected)
    if source.uninitialized:
        return Value(complete=False, spec=schema, uninitialized=True)
    if not source.complete or source.constant is UNKNOWN:
        return stored_value(schema, Value(complete=source.complete, spec=list(actual),
                                          integer_bounds=source.integer_bounds, real_bounds=source.real_bounds))
    value = rt.checked(actual, source.constant)
    if expected != actual:
        if rt.real_integral_kind(expected, actual):
            value = rt.real_integral_value(expected, value)
        value = rt.checked(expected, value)
    if value is rt.UNINITIALIZED:
        return Value(complete=False, spec=schema, uninitialized=True)
    return Value(value, spec=schema)


def _proven_scalar_cast(expected, actual, source, *, tick):
    """Convert a field only when the captured facts rule out a failing cast."""
    if expected == actual:
        return replace(source, spec=list(expected))
    if source.uninitialized:
        return _cast_scalar(expected, actual, source)
    if not source.complete:
        return None
    if source.constant is not UNKNOWN:
        return _cast_scalar(expected, actual, source)

    spec = list(expected)
    if actual == rt.REAL and expected[0] in INTEGER_DOMAINS:
        return _real_integral_storage_facts(spec, source)
    choices = scalar_options(source)
    if choices:
        tick(len(choices))
        converted = [_cast_scalar(expected, actual, replace(source, constant=choice)) for choice in choices]
        if any(fact.uninitialized for fact in converted):
            return None
        values = merge_scalar_choices((fact.constant,) for fact in converted)
        if len(values) == 1:
            return converted[0]
        bounds = None
        if expected[0] in INTEGER_DOMAINS:
            integers = [fact.constant for fact in converted]
            bounds = min(integers), max(integers)
        return Value(spec=spec, scalar_choices=values, integer_bounds=bounds)

    if expected[0] == actual[0] == 'STRING':
        # Initialized STRING storage is ASCII. A capacity change can truncate it.
        return Value(spec=spec)
    if actual[0] in INTEGER_DOMAINS and (expected[0] in INTEGER_DOMAINS or expected == rt.REAL):
        bounds = integer_value_bounds(source)
    else:
        return None
    if bounds is None:
        return None
    low, high = bounds
    if actual == ('INTEGER',) and source.integer_bounds is None:
        high = min(high, INTEGER_DOMAINS['INTEGER'][1] - 1)  # Stored INTEGER excludes MAXINT.
    try:
        endpoints = [_cast_scalar(expected, actual, replace(source, constant=item)) for item in (low, high)]
    except rt.KarelRuntimeError:
        return None
    if any(item.uninitialized for item in endpoints):
        return None
    if endpoints[0].constant == endpoints[1].constant:
        return endpoints[0]
    limits = tuple(item.constant for item in endpoints)
    if expected[0] in INTEGER_DOMAINS:
        return Value(spec=spec, integer_bounds=limits)
    return Value(spec=spec, real_bounds=limits)


def variable_transfer_policy(target, source):
    """Classify checked ordinary transfers without querying contextual services."""
    expected, actual = tuple_spec(target), tuple_spec(source)
    try:
        rt._validate_data_schema(expected)
        rt._validate_data_schema(actual)
    except rt.KarelRuntimeError:
        return None
    arrays = expected[0] == actual[0] == 'ARRAY'
    if arrays and len(rt.array_dimensions(expected)) != len(rt.array_dimensions(actual)):
        return 'rejected'
    first, second = (rt.array_leaf_spec(expected), rt.array_leaf_spec(actual)) if arrays else (expected, actual)
    with rt._numeric_scope('pythonic'):
        if (_variable_compatible(first, second, numeric=True) or rt.config_word_kind(first, second)
                or rt.positional_conversion_kind(first, second) or rt.record_schema_kind(first, second)):
            return 'data'
        if (rt.kinematic_record_kind(first, second)
                or rt.kinematic_array_kind(('ARRAY', 1, first), ('ARRAY', 1, second))):
            return 'model'
    return 'rejected'


def variable_array_prefix_size(target, source, *, include_equal=False):
    """Return the transferred element count for differing concrete extents."""
    if target[0] != 'ARRAY' or source[0] != 'ARRAY':
        return None
    target_shape, _ = array_dimensions(target)
    source_shape, _ = array_dimensions(source)
    if target_shape == source_shape and not include_equal:
        return None
    return min(math.prod(target_shape), math.prod(source_shape))


def array_prefix_addresses(spec, count):
    shape, _ = array_dimensions(spec)
    return islice(_indices(shape), count)


def array_prefix_values(value, count, *, tick):
    """Project a detached value onto its leading row-major elements."""
    _, element = array_dimensions(value.spec)
    facts = value.facts or {}
    element_spec = tuple_spec(element)
    for address in array_prefix_addresses(value.spec, count):
        tick()
        if element[0] in SCALARS:
            yield facts.get(address, Value(complete=value.complete, spec=element))
        else:
            members = {}
            for path, schema in _leaf_specs(element_spec, address):
                tick()
                members[path[len(address):]] = facts.get(path, Value(complete=value.complete, spec=list(schema)))
            yield Value(complete=all(fact.complete for fact in members.values()), spec=element, facts=members)


def _config_turn_bounds(fact):
    bounds = integer_value_bounds(fact)
    return bounds if bounds is not None and -8 <= bounds[0] <= bounds[1] <= 7 else None


def _pose_orientation_specs(spec, path):
    fields = rt.POSITION_READ_ONLY_FIELDS if spec == ('POSITION',) else ('W', 'P', 'R')
    for name, schema in rt.record_fields(spec):
        if name in fields:
            yield from _leaf_specs(schema, path + (('field', name),))


def _project_pose_samples(expected, path, poses, output, *, tick):
    orientation = tuple(_pose_orientation_specs(expected, path))
    converted = []
    for pose in poses:
        tick(len(orientation))
        facts = {}
        _const_facts(expected, path, rt.convert_position(expected, pose), facts)
        converted.append(facts)
    output.update(converted[0])
    for address, schema in orientation:
        output[address] = _merged_known_field(schema, (facts[address] for facts in converted))


def _project_pose_without_orientation(expected, path, pose, output):
    """Use the sample only for fields unaffected by the source orientation."""
    _const_facts(expected, path, rt.convert_position(expected, pose), output)
    for address, schema in _pose_orientation_specs(expected, path):
        output[address] = Value(spec=list(schema))
    if expected == ('POSITION',):
        output[position_basis_paths(path)[0]].position_bases = ()


def _convert_pose_angle_cases(expected, path, pose, editable_angles, output, *, tick):
    count = math.prod(map(len, editable_angles.values()))
    if not 0 < count <= MAX_SERVICE_CASES:
        # Any finite set of Euler angles produces a valid rotation.
        _project_pose_without_orientation(expected, path, pose, output)
        return

    names = [address[-1][1] for address in editable_angles]

    def poses():
        for case in product(*editable_angles.values()):
            pose.values.update(zip(names, case))
            yield pose

    _project_pose_samples(expected, path, poses(), output, tick=tick)


def _set_position_basis(pose, basis):
    components = iter(basis)
    for name in rt.POSITION_READ_ONLY_FIELDS:
        pose.values[name].values.update(zip(('X', 'Y', 'Z'), components))


def _convert_position_basis_cases(expected, path, pose, bases, output, *, tick):
    if not bases:
        _project_pose_without_orientation(expected, path, pose, output)
        return

    def poses():
        for basis in bases:
            _set_position_basis(pose, basis)
            yield pose

    _project_pose_samples(expected, path, poses(), output, tick=tick)


def _validate_projected_position(path, output, *, tick):
    if any(not output[address].complete or output[address].uninitialized
           for address, _ in _leaf_specs(('POSITION',), path)):
        return False
    addresses = position_basis_paths(path)
    choices = [scalar_options(output[address], real=True) for address in addresses]
    if not 0 < math.prod(map(len, choices)) <= MAX_SERVICE_CASES:
        return False
    if any(type(item) is not float or not math.isfinite(item) for options in choices for item in options):
        return False

    # Validate every possible basis. XYZ and CONFIG were checked by the
    # field projection and can still contain editable values.
    pose = rt.Structure(('POSITION',))
    bases = []
    for basis in product(*choices):
        tick(len(addresses))
        _set_position_basis(pose, basis)
        rt._position_rotation(pose)
        bases.append(basis)
    anchor = addresses[0]
    output[anchor] = replace(output[anchor], position_bases=tuple(bases))
    return True


def _project_cartesian_facts(expected, actual, path, fact_at, output, *, tick):
    """Convert initialized poses while retaining independent output facts."""
    def location(spec):
        prefix = path + ((('field', 'LOCATION'),) if spec == ('POSITION',) else ())
        return tuple(prefix + (('field', axis),) for axis in ('X', 'Y', 'Z'))

    addresses = location(actual)
    external_axes = (
        tuple(path + (('field', axis),) for axis in ('EXT1', 'EXT2', 'EXT3'))
        if actual == ('XYZWPREXT',) else ()
    )
    independent = {
        address: fact_at(address, rt.REAL) for address in (*addresses, *external_axes)
    }
    config_root = path + (('field', 'CONFIG_DATA'),)
    config_addresses = []
    for address, schema in _leaf_specs(('CONFIG',), config_root):
        fact = fact_at(address, schema)
        if schema == rt.INTEGER and _config_turn_bounds(fact) is None:
            return False
        independent[address] = fact
        config_addresses.append(address)

    bases = None
    basis_sample = {}
    editable_angles = {}
    if actual == ('POSITION',):
        components = position_basis_paths(path)
        if any(fact_at(address, rt.REAL).constant is UNKNOWN for address in components):
            bases = fact_at(components[0], rt.REAL).position_bases
            if bases is not None:
                identity = (1., 0., 0., 0., 1., 0., 0., 0., 1.)
                basis_sample = dict(zip(components, bases[0] if bases else identity))
    else:
        for address, schema in _pose_orientation_specs(actual, path):
            fact = fact_at(address, schema)
            if fact.constant is UNKNOWN:
                choices = scalar_options(fact, real=True)
                editable_angles[address] = choices if all(
                    type(item) is float and math.isfinite(item) for item in choices
                ) else ()

    def for_validation(address, schema):
        if address in basis_sample:
            return Value(basis_sample[address], spec=['REAL'])
        if address in editable_angles:
            return Value(0., spec=['REAL'])
        fact = independent.get(address)
        if fact is None:
            return fact_at(address, schema)
        # The runtime forwards XYZ and CONFIG and discards the source external axes.
        if fact.constant is UNKNOWN:
            return Value(False if schema == rt.BOOLEAN else 0, spec=list(schema))
        return fact

    known = _materialize(actual, path, for_validation)
    if known is UNKNOWN:
        return False
    if editable_angles:
        _convert_pose_angle_cases(expected, path, known, editable_angles, output, tick=tick)
    elif bases is not None:
        _convert_position_basis_cases(expected, path, known, bases, output, tick=tick)
    else:
        _const_facts(expected, path, rt.convert_position(expected, known), output)
    for origin, target in zip((*addresses, *config_addresses), (*location(expected), *config_addresses)):
        if independent[origin].constant is UNKNOWN:
            output[target] = independent[origin]
    return True


def checked_cartesian_facts(value, *, tick):
    """Require the same complete data and valid basis as runtime frame capture."""
    if value.spec not in (['POSITION'], ['XYZWPR'], ['XYZWPREXT']) or not value.complete or value.facts is None:
        return None
    spec = tuple_spec(value.spec)
    facts = value.facts
    with rt._numeric_scope('pythonic'):
        for address, schema in _leaf_specs(spec, ()):
            fact = facts.get(address)
            if fact is None or not fact.complete or fact.uninitialized:
                return None
            choices = (fact.constant,) if fact.constant is not UNKNOWN else scalar_options(fact)
            tick(len(choices))
            for item in choices:
                rt.require(rt.checked(schema, item))
        _, unproven = convert_value_facts(value.spec, value, tick=tick, require_safe=True)
        if unproven:
            return None
        if spec == ('POSITION',) and facts[position_basis_paths(())[0]].position_bases is None:
            facts = facts.copy()
            if not _validate_projected_position((), facts, tick=tick):
                return None
    return replace(value, facts=facts)


def _decode_config_facts(source, path, output, *, tick):
    bounds = integer_value_bounds(source)
    if bounds is None or not 0 <= bounds[0] <= bounds[1] <= 65535:
        return False
    words = scalar_options(source)
    for name, schema, shift, mask in rt._config_word_fields():
        if words:
            bits = {word >> shift & mask for word in words}
        else:
            lo, hi = (value >> shift for value in bounds)
            # At most one cycle of this field is needed, even for a wide word range.
            bits = {value & mask for value in range(lo, min(hi, lo + mask) + 1)}
        tick(len(bits))
        values = tuple(rt._decode_config_word_field(schema, item) for item in sorted(bits))
        address = path + (('field', name),)
        if len(values) == 1:
            output[address] = Value(values[0], spec=list(schema))
        else:
            limits = (min(values), max(values)) if schema == rt.INTEGER else None
            choices = values if len(values) <= MAX_SCALAR_CHOICES else ()
            output[address] = Value(spec=list(schema), scalar_choices=choices, integer_bounds=limits)
    return True


def _encode_config_facts(expected, path, fact_at, output, *, tick):
    """Bound each independent contribution to an initialized CONFIG word."""
    parts = []
    for name, schema, shift, mask in rt._config_word_fields():
        fact = fact_at(path + (('field', name),), schema)
        choices = scalar_options(fact)
        if schema == rt.INTEGER:
            bounds = _config_turn_bounds(fact)
            if bounds is None:
                return False
            values = choices or range(bounds[0], bounds[1] + 1)
        else:
            values = choices or (False, True)
        tick(len(values))
        parts.append(tuple((value & mask) << shift for value in values))

    low = sum(min(items) for items in parts)
    high = sum(max(items) for items in parts)
    # The SHORT maximum is a missing marker in receiving storage.
    if high > INTEGER_DOMAINS[expected[0]][1]:
        return False
    if low == high:
        output[path] = Value(low, spec=list(expected))
        return True
    choices = ()
    size = math.prod(map(len, parts))
    if size <= MAX_SCALAR_CHOICES:
        tick(size)
        choices = tuple(sorted(sum(items) for items in product(*parts)))
    output[path] = Value(spec=list(expected), scalar_choices=choices, integer_bounds=(low, high))
    return True


def convert_value_facts(target, value, *, tick, require_safe=False):
    """Convert detached data, retaining proof for independent fields."""
    if target == value.spec and not require_safe:
        return value, False
    output = {}
    source_facts = {(): value} if value.spec[0] in SCALARS else value.facts or {}
    unproven = False

    def fact_at(path, schema):
        return source_facts.get(path, Value(complete=value.complete, spec=list(schema)))

    def cast(expected, actual, path):
        nonlocal unproven
        source = fact_at(path, actual)
        if require_safe:
            fact = _proven_scalar_cast(expected, actual, source, tick=tick)
            if fact is not None:
                return fact
            unproven = True
        fact = _cast_scalar(expected, actual, source)
        if expected == actual and fact.complete:
            fact.position_bases = source.position_bases
        return fact

    def check_config_turn(turn):
        nonlocal unproven
        if not turn.uninitialized and _config_turn_bounds(turn) is None:
            unproven = True

    def copy_exact(spec, path):
        if spec[0] in SCALARS:
            tick()
            output[path] = cast(spec, spec, path)
            return
        for part, _, child in _children(spec):
            address = path + part
            if require_safe and spec == ('CONFIG',) and child == rt.INTEGER:
                check_config_turn(fact_at(address, child))
            copy_exact(child, address)

    def project_record(expected, actual, path):
        nonlocal unproven
        fields = dict(rt.record_fields(actual))
        targets = dict(rt.record_fields(expected))
        if fields.keys() != targets.keys():
            raise rt.KarelRuntimeError('Record conversion requires matching fields')
        for name, target_field in targets.items():
            address = path + (('field', name),)
            source_field = fields[name]
            if actual == ('CONFIG',) and source_field == rt.INTEGER:
                check_config_turn(fact_at(address, source_field))
            project(target_field, source_field, address)
            if expected == ('CONFIG',) and target_field == rt.INTEGER:
                check_config_turn(output[address])

        if expected == ('POSITION',):
            unproven |= not _validate_projected_position(path, output, tick=tick)
        elif actual == ('POSITION',):
            # An ordinary record exposes writable basis components.
            anchor = position_basis_paths(path)[0]
            output[anchor] = replace(output[anchor], position_bases=None)

    def project(expected, actual, path):
        tick()
        if expected == actual:
            copy_exact(expected, path)
        elif expected[0] == actual[0] == 'STRUCTURE' or (require_safe and _record_pair(expected, actual)):
            project_record(expected, actual, path)
        elif expected[0] == actual[0] == 'ARRAY':
            target_leaf, source_leaf = rt.array_leaf_spec(expected), rt.array_leaf_spec(actual)
            for address in _indices(rt.array_dimensions(expected)):
                project(target_leaf, source_leaf, path + address)
        elif expected[0] in SCALARS and actual[0] in SCALARS:
            output[path] = cast(expected, actual, path)
        else:
            convert_component(expected, actual, path)

    def convert_component(expected, actual, path):
        nonlocal unproven
        positional = rt.positional_conversion_kind(expected, actual)
        word = rt.config_word_kind(expected, actual)
        leaves = [fact_at(address, schema) for address, schema in _leaf_specs(actual, path)]
        available = all(fact.complete for fact in leaves)
        missing = any(fact.uninitialized for fact in leaves)
        if positional == 'joint_width':
            known = _materialize(actual, path, fact_at)
            if known is not UNKNOWN:
                _const_facts(expected, path, rt.convert_joint_width(expected, known), output)
                return
            for fact in leaves:
                if fact.uninitialized:
                    rt.require(rt.UNINITIALIZED)
            discarded = leaves[expected[1]:]
            if any(fact.complete and fact.constant is not UNKNOWN and fact.constant != 0. for fact in discarded):
                raise rt.KarelRuntimeError('Joint width narrowing requires zero discarded axes')
            unproven |= not available or (require_safe and any(fact.constant is UNKNOWN for fact in discarded))
            for axis in range(expected[1]):
                fact = leaves[axis] if axis < len(leaves) else Value(
                    0. if available else UNKNOWN, available, ['REAL'],
                )
                output[path + (('index', axis + 1),)] = fact
            return

        known = _materialize(actual, path, fact_at)
        if known is not UNKNOWN:
            if word:
                converted = rt._config_word_data(expected, actual, known)
            elif positional == 'cartesian':
                converted = rt.convert_position(expected, known)
            else:
                converted = rt.convert_record_schema(expected, known, source_spec=actual)
            _const_facts(expected, path, converted, output)
            return

        if require_safe and available and not missing:
            if positional == 'cartesian' and _project_cartesian_facts(expected, actual, path, fact_at, output, tick=tick):
                return
            if word == 'decode' and _decode_config_facts(leaves[0], path, output, tick=tick):
                return
            if word == 'encode' and _encode_config_facts(expected, path, fact_at, output, tick=tick):
                return
        # Unknown data can still prove compatible fields elsewhere in the record.
        requires_complete = positional == 'cartesian' or expected == ('POSITION',)
        unproven |= require_safe or (requires_complete and not available)
        for address, schema in _leaf_specs(expected, path):
            # CONFIG data casts preserve missing input, and an encoded SHORT
            # can introduce the missing sentinel even with complete input.
            complete = available and not (word and expected == ('SHORT',))
            output[address] = Value(complete=complete, spec=list(schema), uninitialized=bool(word and missing))

    with rt._numeric_scope('pythonic'):
        project(tuple_spec(target), tuple_spec(value.spec), ())
    if target == value.spec:
        return value, unproven
    if target[0] in SCALARS:
        return output[()], unproven
    return Value(complete=all(fact.complete for fact in output.values()), spec=target, facts=output), unproven
