"""Check FOR counter storage and effects in the enclosing source scope."""
from dataclasses import dataclass

from . import runtime as rt
from .compiler_language import INTEGRAL_TYPES
from .syntax import Expr, Routine


@dataclass(frozen=True)
class ForCounterBinding:
    root: str
    schema: tuple
    path_root: bool
    owned_data_root: bool
    formal_root: bool
    import_binding: tuple[str, str, str] | None
    private: bool
    writable_formals: tuple[str, ...]
    written_globals: tuple[str, ...]
    selector_formals: tuple[str, ...]
    selector_globals: tuple[str, ...]


class LoopAnalysis:
    """Check counter ownership before lowering its selector and bounds."""

    def check_for_counter(self, statement):
        counter = statement.args[0]
        token = counter.token if isinstance(counter, Expr) else counter
        root = self.protection_root(counter)
        private = root in self.private_using_roots
        routine = self.current_routine
        declared_local = routine is not None and any(item.value == root for item, _ in routine.declarations)
        local_owner = routine.name if declared_local else None

        if (local_owner, root) in self.retained_timer_alias_roots:
            self.error('E_FOR_COUNTER', 'Counter root may be retained by a handler that can borrow it for a timer', token)
        if private and root in self.escaped_private_using_roots:
            self.error('E_FOR_COUNTER', 'Private USING counter root may have escaped through a potentially retained writable routine alias', token)
        counter_types = self.types | (routine.local_types if routine else {}) | self.private_using_roots
        if root not in counter_types or root in self.visible_constants():
            self.error('E_FOR_COUNTER', 'FOR counter requires declared writable integral scalar storage', token)
        schema = counter_types[root]
        pythonic = self.mode == 'pythonic'
        path_root = pythonic and rt.path_counter_root(schema)
        formals = {parameter.value: spec for parameter, spec in routine.parameters} if routine else {}
        formal_root = pythonic and root in formals
        parameterized_outer = bool(formals) and not private and not declared_local
        import_binding = None
        if pythonic and (path_root or parameterized_outer) and not (formal_root or private or declared_local):
            import_binding = next((row for row in self.program.imported_variables if row[0] == root), None)
        shared_root = formal_root or import_binding is not None
        owned_data_root = pythonic and parameterized_outer and not shared_root and rt.data_counter_root(schema)
        if (path_root or owned_data_root) and not shared_root:
            kind = 'PATH' if path_root else 'Global'
            if (local_owner, root) in self.retained_for_roots or local_owner is None and self.unknown_retained_for_alias:
                self.error('E_FOR_COUNTER', f'{kind} counter root may have a retained writable routine or dynamic alias', token)
        if self.cooperative and not shared_root and self.implicit_counter_write(root, opaque_global=owned_data_root):
            self.error('E_FOR_COUNTER', 'Condition action or connected timer may modify this FOR counter root', token)

        writes = ((), (), (), ())
        if shared_root:
            label = 'Formal FOR' if formal_root else 'Imported FOR'
            if not (path_root or rt.data_counter_root(schema)):
                self.error('E_FOR_COUNTER', f'{label} requires integral data or PATH storage', token)
            scope = routine if routine is not None else Routine(self.program.name, token, None, [])
            writes = self._check_shared_for_effects(
                statement, scope, root, formals, token, label=label, formal_root=formal_root,
            )
        elif parameterized_outer:
            if not (path_root or owned_data_root) or root not in self.types or root in formals:
                self.error('E_FOR_COUNTER', 'Parameterized routines require a fresh local FOR counter or an owned global root', token)
            writes = self._check_owned_for_formals(statement, routine, formals, token, path_root)
        if root in self.active_counters:
            self.error('E_FOR_COUNTER', 'Nested loops cannot reuse an active FOR counter root', token)

        if self.mode == 'pythonic':
            if (schema[0] in ('FILE', 'QUEUE_TYPE') or rt.resource_array_type(schema) and not path_root
                    or self.is_value_only_subfield(counter)):
                self.error('E_FOR_COUNTER', 'FOR counters require ordinary integral leaves outside FILE/queue roots and CONFIG domains', token)
            if self.is_position_read_only_access(counter):
                self.error('E_POSITION_READ_ONLY', 'FOR counter storage is read-only', token)
        elif schema[0] != 'INTEGER':
            self.error('E_FOR_COUNTER', 'FOR counter must be an INTEGER variable', token)
        return ForCounterBinding(root, schema, path_root, owned_data_root, formal_root, import_binding, private,
                                 *writes)

    def _check_shared_for_effects(self, statement, scope, root, formals, token, *, label, formal_root):
        if self.has_unproved_shared_for_effect(statement):
            self.error('E_FOR_COUNTER', f'{label} cannot prove external, indirect or deferred writes disjoint', token)
        selector = self.routine_effects_in(scope, statement.args[0])
        bounds = self.routine_effects_in(scope, statement.args[1:3])
        body = self.routine_effects_in(scope, statement.body)
        root_writes = body.parameter_writes if formal_root else body.global_writes
        if root in root_writes:
            self.error('E_FOR_COUNTER', f'{label} body may write the counter root', token)
        if selector.timer_parameter_writes or bounds.timer_parameter_writes or body.timer_parameter_writes:
            self.error('E_FOR_COUNTER', f'{label} cannot change timer claims through parameters', token)
        writable_formals = bounds.parameter_writes | body.parameter_writes
        written_globals = bounds.global_writes | body.global_writes
        all_formals = selector.parameter_writes | writable_formals
        all_globals = selector.global_writes | written_globals
        if (any(not rt.for_output_type(formals[name]) for name in all_formals)
                or any(not rt.for_output_type(self.types[name]) for name in all_globals)):
            self.error('E_FOR_COUNTER', f'{label} cannot validate writable output storage', token)
        if selector.parameter_writes or selector.global_writes:
            self.features.add('FOR selectors with checked disjoint outputs')
        if bounds.parameter_writes or bounds.global_writes:
            self.features.add('FOR bounds with checked disjoint outputs')
        storage = 'formal' if formal_root else 'imported'
        self.features.add(f'FOR counter through checked {storage} storage')
        return (tuple(sorted(writable_formals)), tuple(sorted(written_globals)),
                tuple(sorted(selector.parameter_writes)), tuple(sorted(selector.global_writes)))

    def _check_owned_for_formals(self, statement, routine, formals, token, path_root):
        storage = 'PATH' if path_root else 'data'
        label = f'owned global {storage} FOR'
        if not routine.parameter_writes:
            self.features.add(label + ' with read-only parameters')
            return (), (), (), ()
        selector = self.routine_effects_in(routine, statement.args[0])
        bounds = self.routine_effects_in(routine, statement.args[1:3])
        body = self.routine_effects_in(routine, statement.body)
        writable_formals = bounds.parameter_writes | body.parameter_writes
        selector_formals = selector.parameter_writes
        checked_formals = writable_formals | selector_formals
        blocked = selector.timer_parameter_writes | bounds.timer_parameter_writes | body.timer_parameter_writes
        blocked.update(self.deferred_parameter_writes.get(routine.name, ()))
        blocked.update(name for name in checked_formals if not rt.for_output_type(formals[name]))
        if blocked:
            names = ', '.join(sorted(blocked))
            self.error('E_FOR_COUNTER', f'Owned global {storage} FOR may alias writable parameters: {names}', token)
        selector_globals = ()
        if selector_formals:
            if (self.has_unproved_shared_for_effect(statement.args[0])
                    or any(not rt.for_output_type(self.types[name]) for name in selector.global_writes)):
                self.error('E_FOR_COUNTER', f'Owned global {storage} FOR cannot prove selector effects disjoint', token)
            selector_globals = tuple(sorted(selector.global_writes))
            self.features.add('FOR selectors with checked disjoint outputs')
        if bounds.parameter_writes:
            if self.has_unproved_shared_for_effect(statement.args[1:3]):
                self.error('E_FOR_COUNTER', f'Owned global {storage} FOR cannot prove bound effects disjoint', token)
            self.features.add('FOR bounds with checked disjoint outputs')
        if not checked_formals:
            self.features.add(label + ' with parameter writes outside the loop')
            return (), (), (), ()
        output_types = [formals[name] for name in checked_formals]
        has_path_output = any(rt.path_counter_root(spec) for spec in output_types)
        has_queue_output = any(rt.queue_io_type(spec) for spec in output_types)
        if has_path_output:
            self.features.add(label + ' with checked disjoint PATH parameters')
        if has_queue_output:
            self.features.add(label + ' with checked disjoint queue parameters')
        if not (has_path_output or has_queue_output):
            self.features.add(label + ' with checked disjoint data parameters')
        return tuple(sorted(writable_formals)), (), tuple(sorted(selector_formals)), selector_globals

    def check_for_reference_schema(self, spec, token):
        if spec[0] not in INTEGRAL_TYPES:
            self.error('E_FOR_COUNTER', 'FOR counter requires an INTEGER, BYTE or SHORT scalar reference', token)

    def check_for_bound_effects(self, initial: Expr, final: Expr, token):
        if self.mode == 'strict' and (self.has_routine_call(initial) or self.has_routine_call(final)):
            self.error('E_EVALUATION_ORDER', 'FOR bounds with routine calls are blocked', token)

    def has_fresh_active_counters(self):
        local_roots = set(self.private_using_roots)
        if self.current_routine:
            local_roots.update(token.value for token, _ in self.current_routine.declarations)
        return self.active_counters <= local_roots

    def named_active_counters(self):
        return self.active_counters - self.private_using_roots.keys()
