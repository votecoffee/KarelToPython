"""Authored captured INTEGER counter storage and conservative root write proofs."""
import json
import unittest

from karel2py import translate, translate_project, runtime as rt
from karel2py.lexer import TranslationError
from tests.legacy_numeric_support import translate as legacy_translate
from tests.test_extended_services import compile_program


UNKNOWN={'uninitialized':True}
SCHEMA='''TYPE row_t=STRUCTURE count:INTEGER other:INTEGER ENDSTRUCTURE
nested_t=STRUCTURE row:row_t ENDSTRUCTURE'''
DECL='box,other_box:row_t nested:nested_t rows:ARRAY[2] OF row_t counters:ARRAY[3] OF INTEGER grid:ARRAY[2,2] OF INTEGER slot,n,total,calls,visits,result,status:INTEGER flag:BOOLEAN number:REAL'


def program(body,*,labelled=False,decl=DECL,prefix=SCHEMA,**options):
    return compile_program(('unused:: ' if labelled else '')+body,decl=decl,prefix=prefix,**options)


def execute(body,**options):return program(body,**options)[0].run()


class ReferenceForStorageTests(unittest.TestCase):
    def parity(self,body,**options):
        outcomes=[]
        for labelled in (False,True):
            p,_=program(body,labelled=labelled,**options);outcomes.append((p.run(),p._state.steps))
        self.assertEqual(outcomes[0],outcomes[1])
        return outcomes[0][0]

    def test_structure_field_initializes_and_clears_only_the_selected_leaf(self):
        values=self.parity('box.other=9 total=0 FOR box.count=1 TO 3 DO total=total+box.count ENDFOR')
        self.assertEqual((values['TOTAL'],values['BOX']),(6,{'COUNT':UNKNOWN,'OTHER':9}))

    def test_nested_record_field_counter_keeps_ordinary_storage(self):
        values=self.parity('total=0 FOR nested.row.count=1 TO 3 DO total=total+nested.row.count ENDFOR')
        self.assertEqual((values['TOTAL'],values['NESTED']['ROW']['COUNT']),(6,UNKNOWN))

    def test_array_element_counter_preserves_unrelated_elements(self):
        values=self.parity('counters[2]=99 total=0 FOR counters[1]=1 TO 3 DO total=total+counters[1] ENDFOR')
        self.assertEqual((values['TOTAL'],values['COUNTERS']),(6,[UNKNOWN,99,UNKNOWN]))

    def test_multidimensional_counter_uses_one_selected_cell(self):
        values=self.parity('grid[2,2]=99 total=0 FOR grid[1,2]=1 TO 3 DO total=total+grid[1,2] ENDFOR')
        self.assertEqual(values['TOTAL'],6);self.assertEqual(values['GRID'],[[UNKNOWN,UNKNOWN],[UNKNOWN,99]])

    def test_indexed_structure_field_is_a_scalar_counter(self):
        values=self.parity('rows[2].other=99 total=0 FOR rows[1].count=1 TO 3 DO total=total+rows[1].count ENDFOR')
        self.assertEqual((values['TOTAL'],values['ROWS'][0]['COUNT'],values['ROWS'][1]['OTHER']),(6,UNKNOWN,99))

    def test_array_index_changes_do_not_retarget_iteration_or_cleanup(self):
        values=self.parity('slot=1 counters[2]=99 total=0 FOR counters[slot]=1 TO 3 DO slot=2 total=total+counters[1] ENDFOR')
        self.assertEqual((values['TOTAL'],values['SLOT'],values['COUNTERS']),(6,2,[UNKNOWN,99,UNKNOWN]))

    def test_counter_selector_function_runs_once_per_loop_entry(self):
        routine='ROUTINE pick:INTEGER BEGIN calls=calls+1 RETURN slot END pick'
        values=self.parity('calls=0 slot=1 total=0 FOR counters[pick()]=1 TO 3 DO slot=2 total=total+counters[1] ENDFOR',routines=routine)
        self.assertEqual((values['CALLS'],values['TOTAL']),(1,6))

    def test_capture_happens_before_initial_expression_changes_the_index(self):
        routine='ROUTINE start_value:INTEGER BEGIN slot=2 RETURN 1 END start_value'
        values=self.parity('slot=1 counters[2]=99 total=0 FOR counters[slot]=start_value() TO 2 DO total=total+counters[1] ENDFOR',routines=routine)
        self.assertEqual((values['TOTAL'],values['COUNTERS']),(3,[UNKNOWN,99,UNKNOWN]))

    def test_final_expression_observes_the_initialized_captured_counter(self):
        routine='ROUTINE finish_value:INTEGER BEGIN result=counters[1] slot=2 RETURN 2 END finish_value'
        values=self.parity('slot=1 total=0 FOR counters[slot]=1 TO finish_value() DO total=total+counters[1] ENDFOR',routines=routine)
        self.assertEqual((values['TOTAL'],values['RESULT'],values['SLOT']),(3,1,2))

    def test_final_expression_can_update_captured_counter_before_start_capture(self):
        routine='ROUTINE finish_value:INTEGER BEGIN box.count=2 RETURN 3 END finish_value'
        values=self.parity('total=0 FOR box.count=1 TO finish_value() DO total=total+box.count ENDFOR',routines=routine)
        self.assertEqual(values['TOTAL'],5)

    def test_empty_range_clears_field_without_touching_sibling(self):
        values=self.parity('box.other=9 total=0 FOR box.count=3 TO 1 DO total=99 ENDFOR')
        self.assertEqual((values['TOTAL'],values['BOX']),(0,{'COUNT':UNKNOWN,'OTHER':9}))

    def test_descending_field_counter_is_inclusive(self):
        self.assertEqual(self.parity('total=0 FOR box.count=3 DOWNTO 1 DO total=total+box.count ENDFOR')['TOTAL'],6)

    def test_using_bare_field_keeps_global_same_named_variable_untouched(self):
        values=self.parity('count=99 total=0 USING box DO FOR count=1 TO 3 DO total=total+count ENDFOR ENDUSING',decl=DECL+' count:INTEGER')
        self.assertEqual((values['COUNT'],values['TOTAL'],values['BOX']['COUNT']),(99,6,UNKNOWN))

    def test_using_indexed_record_keeps_both_captures_when_indices_change(self):
        values=self.parity('slot=1 total=0 USING rows[slot] DO FOR count=1 TO 3 DO slot=2 total=total+count ENDFOR ENDUSING')
        self.assertEqual((values['TOTAL'],values['ROWS'][0]['COUNT'],values['ROWS'][1]['COUNT']),(6,UNKNOWN,UNKNOWN))

    def test_nested_using_counter_uses_innermost_selected_record(self):
        values=self.parity('total=0 USING box DO USING other_box DO FOR count=1 TO 2 DO total=total+count ENDFOR ENDUSING ENDUSING')
        self.assertEqual((values['TOTAL'],values['BOX']['COUNT'],values['OTHER_BOX']['COUNT']),(3,UNKNOWN,UNKNOWN))

    def test_independent_root_counters_can_nest(self):
        values=self.parity('total=0 FOR box.count=1 TO 2 DO FOR counters[1]=1 TO 2 DO total=total+box.count+counters[1] ENDFOR ENDFOR')
        self.assertEqual((values['TOTAL'],values['BOX']['COUNT'],values['COUNTERS'][0]),(12,UNKNOWN,UNKNOWN))

    def test_fresh_local_record_counter_in_parameterized_routine(self):
        routine='ROUTINE work(limit_value:INTEGER):INTEGER VAR local_box:row_t result_value:INTEGER BEGIN result_value=0 FOR local_box.count=1 TO limit_value DO result_value=result_value+local_box.count ENDFOR RETURN result_value END work'
        values=self.parity('result=work(3)',routines=routine)
        self.assertEqual(values['RESULT'],6)


class ReferenceForGuardTests(unittest.TestCase):
    def reject(self,body,code='E_FOR_COUNTER',**options):
        for labelled in (False,True):
            with self.subTest(labelled=labelled),self.assertRaises(TranslationError) as caught:program(body,labelled=labelled,**options)
            self.assertEqual(caught.exception.code,code,str(caught.exception))

    def test_writing_the_counter_leaf_is_blocked(self):self.reject('FOR box.count=1 TO 2 DO box.count=9 ENDFOR')

    def test_writing_a_sibling_field_is_conservatively_blocked(self):self.reject('FOR box.count=1 TO 2 DO box.other=9 ENDFOR')

    def test_writing_a_different_array_element_is_conservatively_blocked(self):self.reject('FOR counters[1]=1 TO 2 DO counters[2]=9 ENDFOR')

    def test_whole_root_replacement_is_blocked(self):self.reject('FOR box.count=1 TO 2 DO box=other_box ENDFOR')

    def test_same_root_nested_counters_are_blocked_even_when_disjoint(self):
        self.reject('FOR box.count=1 TO 2 DO FOR box.other=1 TO 2 DO ENDFOR ENDFOR')
        self.reject('FOR counters[1]=1 TO 2 DO FOR counters[2]=1 TO 2 DO ENDFOR ENDFOR')

    def test_direct_and_transitive_routine_global_writes_are_blocked(self):
        routines='ROUTINE change BEGIN box.other=9 END change\nROUTINE relay BEGIN change END relay'
        self.reject('FOR box.count=1 TO 2 DO relay ENDFOR',routines=routines)

    def test_routine_for_initialization_is_counted_as_a_root_write(self):
        self.reject('FOR box.count=1 TO 2 DO change ENDFOR',routines='ROUTINE change BEGIN FOR box.other=1 TO 2 DO ENDFOR END change')

    def test_writable_counter_and_sibling_formal_aliases_are_blocked(self):
        routine='ROUTINE change(value:INTEGER) BEGIN value=9 END change'
        self.reject('FOR box.count=1 TO 2 DO change(box.count) ENDFOR',routines=routine)
        self.reject('FOR box.count=1 TO 2 DO change(box.other) ENDFOR',routines=routine)

    def test_writable_root_record_argument_is_blocked(self):
        self.reject('FOR box.count=1 TO 2 DO change(box) ENDFOR',routines='ROUTINE change(value:row_t) BEGIN value.other=9 END change')

    def test_readonly_scalar_reference_is_usable(self):
        routine='ROUTINE observe(value:INTEGER) BEGIN total=total+value END observe'
        self.assertEqual(execute('total=0 FOR box.count=1 TO 2 DO observe(box.count) ENDFOR',routines=routine)['TOTAL'],3)

    def test_grouped_record_argument_is_an_independent_writable_copy(self):
        routine='ROUTINE change(value:row_t) BEGIN value.other=9 END change'
        values=execute('box.other=7 FOR box.count=1 TO 2 DO change((box)) ENDFOR',routines=routine)
        self.assertEqual(values['BOX'],{'COUNT':UNKNOWN,'OTHER':7})

    def test_read_output_to_sibling_field_is_blocked(self):self.reject('FOR box.count=1 TO 2 DO READ(box.other) ENDFOR')

    def test_ordinary_service_output_to_sibling_is_blocked(self):self.reject('FOR box.count=1 TO 2 DO GET_VAR(n,\'T\',\'VALUE\',box.other,status) ENDFOR')

    def test_conversion_output_through_using_alias_cannot_mutate_root(self):self.reject("USING box DO FOR count=1 TO 2 DO CNV_STR_INT('9',other) ENDFOR ENDUSING")

    def test_numeric_register_output_through_using_alias_cannot_mutate_root(self):self.reject('USING box DO FOR count=1 TO 2 DO GET_REG(1,flag,other,number,status) ENDFOR ENDUSING')

    def test_indirect_set_var_is_still_blocked_during_active_counter(self):self.reject("FOR box.count=1 TO 2 DO SET_VAR(n,'T','ANY',9,status) ENDFOR")

    def test_handler_direct_sibling_write_is_blocked(self):self.reject('CONDITION[1]: WHEN TRUE DO box.other=9 ENDCONDITION FOR box.count=1 TO 2 DO ENDFOR',cooperative=True)

    def test_handler_transitive_sibling_write_is_blocked(self):self.reject('CONDITION[1]: WHEN TRUE DO change ENDCONDITION FOR box.count=1 TO 2 DO ENDFOR',routines='ROUTINE change BEGIN box.other=9 END change',cooperative=True)

    def test_connected_timer_on_sibling_field_blocks_counter_root(self):self.reject('CONNECT TIMER TO box.other FOR box.count=1 TO 2 DO ENDFOR',cooperative=True)

    def test_selector_function_cannot_modify_an_outer_active_counter_root(self):
        self.reject('FOR box.count=1 TO 2 DO FOR counters[pick()]=1 TO 2 DO ENDFOR ENDFOR',routines='ROUTINE pick:INTEGER BEGIN box.other=9 RETURN 1 END pick')

    def test_unknown_external_global_write_effects_are_conservatively_blocked(self):
        self.reject('FOR box.count=1 TO 2 DO external_work ENDFOR',routines='ROUTINE external_work FROM LIB')
        self.reject('FOR box.count=1 TO 2 DO relay ENDFOR',routines='ROUTINE external_work FROM LIB\nROUTINE relay BEGIN external_work END relay')

    def test_handler_unknown_external_effects_are_blocked_for_aggregate_root(self):self.reject('CONDITION[1]: WHEN TRUE DO external_work ENDCONDITION FOR box.count=1 TO 2 DO ENDFOR',routines='ROUTINE external_work FROM LIB',cooperative=True)

    def test_fresh_local_aggregate_counter_is_isolated_from_no_argument_external(self):
        calls=[];context=rt.ExecutionContext(externals={('LIB','EXTERNAL_WORK'):lambda:calls.append(1)})
        routines='ROUTINE external_work FROM LIB\nROUTINE work VAR local_box:row_t BEGIN FOR local_box.count=1 TO 2 DO external_work ENDFOR END work'
        execute('work',routines=routines,context=context)
        self.assertEqual(calls,[1,1])

    def test_imported_counter_rejects_transitive_global_write_to_its_root(self):
        self.reject('work(1)', decl='box FROM LIB:row_t',
                    routines=('ROUTINE touch BEGIN box.other=7 END touch '
                              'ROUTINE work(value:INTEGER) BEGIN FOR box.count=1 TO 2 DO touch ENDFOR END work'))

    def test_imported_counter_rejects_opaque_calls_from_the_loop(self):
        self.reject('work(1)', decl='box FROM LIB:row_t',
                    routines=('ROUTINE opaque FROM LIB '
                              'ROUTINE work(value:INTEGER) BEGIN FOR box.count=1 TO 2 DO opaque ENDFOR END work'))

    def test_strict_mode_still_rejects_parameterized_global_counters(self):
        with self.assertRaises(TranslationError) as error:
            legacy_translate('PROGRAM T VAR n:INTEGER ROUTINE work(v:INTEGER) '
                             'BEGIN FOR n=1 TO v DO ENDFOR END work BEGIN work(2) END T')
        self.assertEqual(error.exception.code, 'E_FOR_COUNTER')

    def test_nonintegral_counter_types_remain_rejected(self):
        for declaration in ('values:ARRAY[2] OF BOOLEAN','values:ARRAY[2] OF REAL'):
            self.reject('FOR values[1]=1 TO 2 DO ENDFOR',decl=declaration)

    def test_config_domain_fields_and_descriptor_roots_are_blocked(self):
        self.reject('FOR cfg.cfg_turn_no1=1 TO 2 DO ENDFOR',decl='cfg:CONFIG')
        self.reject('FOR track=1 TO 2 DO ENDFOR',decl='track:QUEUE_TYPE')

    def test_position_orientation_descendants_remain_readonly(self):self.reject('FOR point.normal.x=1 TO 2 DO ENDFOR','E_POSITION_READ_ONLY',decl='point:POSITION')

    def test_port_resource_and_constant_counter_destinations_are_rejected(self):
        self.reject('FOR GOUT[1]=1 TO 2 DO ENDFOR')
        self.reject('FOR limit_value=1 TO 2 DO ENDFOR',prefix=SCHEMA+'\nCONST limit_value=2')

    def test_legacy_field_and_array_counter_syntax_remains_rejected(self):
        for selector in ('box.count','counters[1]'):
            with self.assertRaises(TranslationError):legacy_translate('PROGRAM T '+SCHEMA+' VAR '+DECL+' BEGIN FOR '+selector+'=1 TO 2 DO ENDFOR END T')


class OwnedGlobalDataForTests(unittest.TestCase):
    def test_read_only_parameter_observes_the_aliased_scalar_counter(self):
        values = execute(
            'n=17 total=0 work(n,3)',
            routines=('ROUTINE work(view:INTEGER; last:INTEGER) BEGIN '
                      'FOR n=1 TO last DO total=total+view ENDFOR END work'),
        )
        self.assertEqual((values['TOTAL'], values['N']), (6, UNKNOWN))

    def test_disjoint_record_and_array_formals_can_receive_using_counter_values(self):
        p, translated = program(
            'box.other=9 work(other_box,counters)',
            routines=('ROUTINE store(v:INTEGER; out:INTEGER) BEGIN out=v END store '
                      'ROUTINE work(output:row_t; values:ARRAY[*] OF INTEGER) BEGIN '
                      'USING box DO FOR count=1 TO 3 DO '
                      'store(count,output.other) values[count]=count ENDFOR ENDUSING END work'),
        )
        values = p.run()
        self.assertEqual(values['OTHER_BOX']['OTHER'], 3)
        self.assertEqual(values['COUNTERS'], [1, 2, 3])
        self.assertEqual(values['BOX'], {'COUNT': UNKNOWN, 'OTHER': 9})
        row, = translated.report['reference_for_counters']
        self.assertEqual(row['disjoint_writable_formals'], ['OUTPUT', 'VALUES'])
        self.assertEqual(row['root_ownership'], 'owned_declared_storage')

    def test_short_array_counter_retains_cell_at_pause_and_clears_on_goto(self):
        p, _ = program(
            'slot=1 short_values[2]=8 total=0 work(result)',
            decl=DECL+' short_values:ARRAY[2] OF SHORT',
            routines=('ROUTINE work(out:INTEGER) BEGIN '
                      'FOR short_values[slot]=3 DOWNTO 1 DO total=total+short_values[1] '
                      'IF slot=1 THEN slot=2 PAUSE ENDIF '
                      'IF short_values[1]=2 THEN GOTO done ENDIF ENDFOR '
                      'done:: out=total END work'),
            cooperative=True,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual(p.snapshot()['SHORT_VALUES'], [3, 8])
        p.resume()
        values = p.snapshot()
        self.assertEqual((values['RESULT'], values['SHORT_VALUES']), (5, [UNKNOWN, 8]))

    def test_byte_counter_allows_alias_writes_before_loop_and_after_cleanup(self):
        values = execute(
            'work(counter)',
            decl=DECL+' counter:BYTE',
            routines=('ROUTINE work(v:BYTE) BEGIN v=21 total=0 '
                      'FOR counter=1 TO 3 DO total=total+v ENDFOR v=total END work'),
        )
        self.assertEqual((values['COUNTER'], values['TOTAL']), (6, 6))

    def test_borrowed_formal_row_cannot_write_another_row_in_protected_array(self):
        for actual, overlaps in (('grid[2]', False), ("BYNAME('','GRID[2]',result)", True)):
            with self.subTest(actual=actual):
                p, _ = program(
                    'grid[1,1]=17 grid[2,2]=9 visits=0 work('+actual+')',
                    routines=('ROUTINE first_value:INTEGER BEGIN visits=1 RETURN 1 END first_value '
                              'ROUTINE work(v:ARRAY[*] OF INTEGER) BEGIN '
                              'FOR grid[1,1]=first_value() TO 2 DO v[2]=2 ENDFOR END work'),
                )
                if overlaps:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Global FOR root overlaps writable parameter V'):
                        p.run()
                    state = p.snapshot()
                    self.assertEqual((state['VISITS'], state['GRID'][0][0]), (0, 17))
                else:
                    state = p.run()
                    self.assertEqual((state['VISITS'], state['GRID'][0][0]), (1, UNKNOWN))
                self.assertEqual(state['GRID'][1][1], 9)

    def test_output_through_using_formal_and_helper_rejects_before_initial_bound(self):
        p, _ = program(
            'box.count=17 box.other=9 visits=0 work(box)',
            routines=('ROUTINE first_value:INTEGER BEGIN visits=1 RETURN 1 END first_value '
                      'ROUTINE put(v:INTEGER) BEGIN v=8 END put '
                      'ROUTINE work(v:row_t) BEGIN USING v DO '
                      'FOR box.count=first_value() TO 2 DO put(other) ENDFOR ENDUSING END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'Global FOR root overlaps writable parameter V'):
            p.run()
        state = p.snapshot()
        self.assertEqual((state['VISITS'], state['BOX']), (0, {'COUNT': 17, 'OTHER': 9}))

    def test_queue_formal_checks_existing_backing_row_before_bound(self):
        for backing, overlaps in (('buffers[2]', False), ('grid[2]', True)):
            with self.subTest(backing=backing):
                p, _ = program(
                    'grid[1,1]=17 visits=0 INIT_QUEUE(queue) '
                    'APPEND_QUEUE(9,queue,'+backing+',n,status) work(queue)',
                    decl=DECL+' queue:QUEUE_TYPE buffers:ARRAY[2,2] OF INTEGER',
                    routines=('ROUTINE first_value:INTEGER BEGIN visits=1 RETURN 1 END first_value '
                              'ROUTINE work(q:QUEUE_TYPE) BEGIN '
                              'FOR grid[1,1]=first_value() TO 2 DO INIT_QUEUE(q) ENDFOR END work'),
                )
                if overlaps:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Global FOR root overlaps writable parameter Q'):
                        p.run()
                    state = p.snapshot()
                    self.assertEqual((state['VISITS'], state['GRID'][0][0], state['QUEUE']['entries']),
                                     (0, 17, [[1, 9]]))
                else:
                    state = p.run()
                    self.assertEqual((state['VISITS'], state['GRID'][0][0], state['QUEUE']['entries']),
                                     (1, UNKNOWN, []))

    def test_live_timer_on_a_formal_sibling_rejects_until_disconnected(self):
        routines = ('ROUTINE first_value:INTEGER BEGIN visits=1 RETURN 1 END first_value '
                    'ROUTINE work(v:INTEGER) BEGIN CONNECT TIMER TO v '
                    'IF flag THEN DISCONNECT TIMER v ENDIF '
                    'FOR box.count=first_value() TO 2 DO ENDFOR END work')
        for disconnect in (False, True):
            with self.subTest(disconnect=disconnect):
                p, _ = program('box.count=17 box.other=9 visits=0 flag='+str(disconnect).upper()
                               +' work(box.other)', routines=routines, clock_us=lambda: 0)
                if disconnect:
                    state = p.run()
                    self.assertEqual((state['VISITS'], state['BOX']['COUNT']), (1, UNKNOWN))
                else:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Global FOR root overlaps a connected timer'):
                        p.run()
                    state = p.snapshot()
                    self.assertEqual((state['VISITS'], state['BOX']['COUNT']), (0, 17))
                self.assertFalse(p._state.execution._timer_claims)

    def test_owned_data_counter_accepts_a_disjoint_bound_output(self):
        p, translated = program(
            'work(result)',
            routines=('ROUTINE limit(v:INTEGER):INTEGER BEGIN v=9 RETURN 2 END limit '
                      'ROUTINE work(v:INTEGER) BEGIN FOR n=1 TO limit(v) DO total=n ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual((values['RESULT'], values['TOTAL'], values['N']), (9, 2, UNKNOWN))
        self.assertEqual(translated.report['reference_for_counters'][0]['disjoint_writable_formals'], ['V'])

    def test_owned_counter_still_blocks_deferred_and_unproved_bound_writes(self):
        for routines in (
            'ROUTINE work(v:INTEGER) BEGIN CONDITION[1]: WHEN EVENT[1] DO v=9 ENDCONDITION '
            'FOR n=1 TO 2 DO ENDFOR END work',
            'ROUTINE opaque:INTEGER FROM LIB '
            'ROUTINE limit(v:INTEGER):INTEGER BEGIN v=9 RETURN opaque() END limit '
            'ROUTINE work(v:INTEGER) BEGIN FOR n=1 TO limit(v) DO ENDFOR END work',
        ):
            with self.subTest(routines=routines), self.assertRaises(TranslationError) as error:
                program('work(result)', routines=routines)
            self.assertEqual(error.exception.code, 'E_FOR_COUNTER')

    def test_opaque_calls_and_deferred_opaque_actions_protect_the_global_scalar(self):
        for body in ('FOR n=1 TO v DO opaque ENDFOR',
                     'CONDITION[1]: WHEN EVENT[1] DO opaque ENDCONDITION FOR n=1 TO v DO ENDFOR'):
            with self.subTest(body=body), self.assertRaises(TranslationError) as error:
                program('work(2)', cooperative=True,
                        routines='ROUTINE opaque FROM LIB ROUTINE work(v:INTEGER) BEGIN '+body+' END work')
            self.assertEqual(error.exception.code, 'E_FOR_COUNTER')

    def test_retained_handler_and_motion_action_protect_a_later_routine_counter(self):
        for action in ('CONDITION[1]: WHEN EVENT[1] DO v=7 ENDCONDITION',
                       'MOVE AWAY 1 NOWAIT, WHEN TRUE DO v=7 ENDMOVE'):
            with self.subTest(action=action), self.assertRaises(TranslationError) as error:
                program('retain(box.other) work(2)', cooperative=True,
                        routines=('ROUTINE retain(v:INTEGER) BEGIN '+action+' END retain '
                                  'ROUTINE work(last:INTEGER) BEGIN FOR box.count=1 TO last DO ENDFOR END work'))
            self.assertEqual(error.exception.code, 'E_FOR_COUNTER')
            self.assertIn('retained writable', str(error.exception))


class ImportedDataForTests(unittest.TestCase):
    def test_parameterized_routine_can_clear_an_imported_narrow_counter(self):
        sources = {
            'main': ('PROGRAM MAIN VAR codes FROM LIB:ARRAY[2] OF BYTE result:INTEGER '
                     'ROUTINE work(last:INTEGER; output:INTEGER) BEGIN '
                     'FOR codes[2]=254 TO last DO output=output+codes[2] ENDFOR END work '
                     'BEGIN codes[1]=9 codes[2]=17 result=0 work(255,result) END MAIN'),
            'lib': 'PROGRAM LIB VAR codes:ARRAY[2] OF BYTE BEGIN END LIB',
        }
        project = translate_project(sources)
        row, = project.translations['MAIN'].report['reference_for_counters']
        self.assertEqual(row['root_ownership'], 'linked_import')
        self.assertEqual(row['imported_from'], {'program': 'LIB', 'variable': 'CODES'})
        self.assertEqual(row['disjoint_writable_formals'], ['OUTPUT'])
        observed = project.instantiate().run('MAIN')
        self.assertEqual(observed['MAIN']['values']['RESULT'], 509)
        self.assertEqual(observed['LIB']['values']['CODES'], [9, {'unknown_byte': True}])

    def test_preexisting_top_level_imported_scalar_keeps_its_bound_order(self):
        sources = {
            'main': ('PROGRAM MAIN VAR n FROM LIB:INTEGER total:INTEGER '
                     'ROUTINE last:INTEGER BEGIN n=2 RETURN 3 END last '
                     'BEGIN total=0 FOR n=1 TO last() DO total=total+n ENDFOR END MAIN'),
            'lib': 'PROGRAM LIB VAR n:INTEGER BEGIN END LIB',
        }
        observed = translate_project(sources).instantiate().run('MAIN')
        self.assertEqual(observed['MAIN']['values']['TOTAL'], 5)
        self.assertEqual(observed['LIB']['values']['N'], UNKNOWN)

    def test_imported_final_bound_tracks_named_file_service_effect(self):
        sources = {
            'main': ('PROGRAM MAIN VAR n FROM LIB:INTEGER log_file FROM LIB:FILE total:INTEGER '
                     'ROUTINE finish:INTEGER BEGIN CLR_IO_STAT(log_file) RETURN 2 END finish '
                     'ROUTINE work(seed:INTEGER) BEGIN '
                     'FOR n=seed TO finish() DO total=total+n ENDFOR END work '
                     'BEGIN total=0 work(1) END MAIN'),
            'lib': 'PROGRAM LIB VAR n:INTEGER log_file:FILE BEGIN END LIB',
        }
        linked = translate_project(sources)
        row, = linked.translations['MAIN'].report['reference_for_counters']
        self.assertEqual(row['disjoint_writable_globals'], ['LOG_FILE', 'TOTAL'])
        project = linked.instantiate()
        handle = project.programs['LIB']._state.reference('LOG_FILE').raw()
        handle.status = 4
        observed = project.run('MAIN')
        self.assertEqual((observed['MAIN']['values']['TOTAL'], observed['LIB']['values']['N']), (3, UNKNOWN))
        self.assertEqual(handle.status, 0)

    def test_imported_final_bound_can_disconnect_independent_caller_timer(self):
        sources = {
            'main': ('PROGRAM MAIN VAR n FROM LIB:INTEGER elapsed,total:INTEGER '
                     'ROUTINE stop_tick(v:INTEGER) BEGIN DISCONNECT TIMER v END stop_tick '
                     'ROUTINE limit(v:INTEGER):INTEGER BEGIN stop_tick(v) RETURN 2 END limit '
                     'ROUTINE work(timer_value:INTEGER) BEGIN '
                     'FOR n=1 TO limit(timer_value) DO total=total+n ENDFOR END work '
                     'BEGIN CONNECT TIMER TO elapsed total=0 work(elapsed) END MAIN'),
            'lib': 'PROGRAM LIB VAR n:INTEGER BEGIN END LIB',
        }
        project = translate_project(sources).instantiate(options={'clock_us': lambda: 0})
        observed = project.run('MAIN')
        self.assertEqual(observed['MAIN']['state'], 'completed')
        self.assertEqual((observed['MAIN']['values']['ELAPSED'], observed['MAIN']['values']['TOTAL']), (0, 3))
        self.assertEqual(observed['LIB']['values']['N'], UNKNOWN)
        self.assertEqual(project.context._timer_claims, {})

    def test_imported_record_counter_keeps_its_owner_at_runtime(self):
        sources = {
            'main': (f'PROGRAM MAIN {SCHEMA} VAR box FROM LIB:row_t total:INTEGER '
                     'ROUTINE apply(view:row_t; output:INTEGER) BEGIN '
                     'USING box DO FOR count=1 TO view.other DO output=output+view.count '
                     'ENDFOR ENDUSING END apply '
                     'BEGIN box.other=3 total=0 apply(box,total) END MAIN'),
            'lib': f'PROGRAM LIB {SCHEMA} VAR box:row_t BEGIN END LIB',
        }
        observed = translate_project(sources).instantiate().run('MAIN')
        self.assertEqual(observed['MAIN']['values']['TOTAL'], 6)
        self.assertEqual(observed['LIB']['values']['BOX'], {'COUNT': UNKNOWN, 'OTHER': 3})


class FormalForStorageTests(unittest.TestCase):
    def test_reference_counter_and_separate_output_update_caller_storage(self):
        p, translated = program(
            'n=17 result=0 work(n,result)',
            routines=('ROUTINE accumulate(view:INTEGER; output:INTEGER) BEGIN output=output+view END accumulate '
                      'ROUTINE work(counter:INTEGER; output:INTEGER) BEGIN '
                      'FOR counter=1 TO 3 DO accumulate(counter,output) ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual((values['N'], values['RESULT']), (UNKNOWN, 6))
        row, = translated.report['reference_for_counters']
        self.assertEqual(row['root_ownership'], 'formal_argument_storage')
        self.assertEqual(row['disjoint_writable_formals'], ['OUTPUT'])

    def test_named_global_write_checks_real_slot_even_when_shadowed_in_the_loop_routine(self):
        routines = ('ROUTINE step BEGIN n=n+1 END step '
                    'ROUTINE work(v:INTEGER) VAR n:INTEGER BEGIN '
                    'n=4 FOR v=1 TO 3 DO step ENDFOR END work')
        for actual, aliases in (('n', True), ('slot', False)):
            with self.subTest(actual=actual):
                p, translated = program('n=17 slot=9 work('+actual+')', routines=routines)
                row, = translated.report['reference_for_counters']
                self.assertEqual(row['disjoint_writable_globals'], ['N'])
                if aliases:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Formal FOR root overlaps writable global N'):
                        p.run()
                    self.assertEqual((p.snapshot()['N'], p.snapshot()['SLOT']), (17, 9))
                else:
                    values = p.run()
                    self.assertEqual((values['N'], values['SLOT']), (20, UNKNOWN))

    def test_second_formal_writable_sibling_alias_in_record_blocks_before_bound(self):
        p, _ = program(
            'box.count=17 box.other=8 work(box,box.other)',
            routines=('ROUTINE work(value:row_t; output:INTEGER) BEGIN '
                      'FOR value.count=1 TO 3 DO output=value.count ENDFOR END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'Formal FOR root overlaps writable parameter OUTPUT'):
            p.run()
        self.assertEqual(p.snapshot()['BOX'], {'COUNT': 17, 'OTHER': 8})

    def test_borrowed_array_cells_pause_and_stop_with_their_original_storage(self):
        p, _ = program(
            'counters[1]=19 counters[2]=8 work(counters)',
            routines=('ROUTINE work(items:ARRAY[*] OF INTEGER) BEGIN '
                      'FOR items[1]=1 TO 3 DO PAUSE ENDFOR END work'),
            cooperative=True,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual(p.snapshot()['COUNTERS'], [1, 8, UNKNOWN])
        p.stop()
        self.assertEqual(p.snapshot()['COUNTERS'], [UNKNOWN, 8, UNKNOWN])

    def test_live_timer_claim_on_sibling_of_a_borrowed_root_is_rejected(self):
        p, _ = program(
            'box.count=17 box.other=9 wrapper(box,box.other)',
            routines=('ROUTINE iterate(v:row_t) BEGIN FOR v.count=1 TO 2 DO ENDFOR END iterate '
                      'ROUTINE wrapper(v:row_t; sibling:INTEGER) BEGIN '
                      'CONNECT TIMER TO sibling iterate(v) END wrapper'),
            clock_us=lambda: 0,
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'Formal FOR root overlaps a connected timer'):
            p.run()
        self.assertEqual(p.snapshot()['BOX']['COUNT'], 17)
        self.assertFalse(p._state.execution._timer_claims)

    def test_enabled_condition_blocks_entry_but_disabled_one_can_remain_defined(self):
        setup = ('n=17 CONDITION[1]: WHEN EVENT[1] DO n=42 ENDCONDITION '
                 'ENABLE CONDITION[1] ')
        routines = 'ROUTINE work(v:INTEGER) BEGIN FOR v=1 TO 2 DO ENDFOR END work'
        for control, enabled in (('', True), ('DISABLE CONDITION[1] ', False)):
            with self.subTest(enabled=enabled):
                p, _ = program(setup+control+'work(n)', routines=routines, cooperative=True)
                if enabled:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Formal FOR cannot verify an enabled condition handler'):
                        p.run()
                    self.assertEqual(p.snapshot()['N'], 17)
                else:
                    self.assertEqual(p.run()['N'], UNKNOWN)

    def test_external_indirect_and_deferred_effects_in_called_helpers_block_translation(self):
        for helper in (
            'ROUTINE effect FROM LIB',
            "ROUTINE effect BEGIN SET_VAR(n,'','N',7,status) END effect",
            'ROUTINE effect BEGIN ENABLE CONDITION[1] END effect',
            'ROUTINE effect BEGIN MOVE AWAY 1 NOWAIT, WHEN TRUE DO n=7 ENDMOVE END effect',
        ):
            with self.subTest(helper=helper), self.assertRaises(TranslationError) as error:
                program('work(n)', cooperative=True,
                        routines=helper+' ROUTINE work(v:INTEGER) BEGIN FOR v=1 TO 2 DO effect ENDFOR END work')
            self.assertEqual(error.exception.code, 'E_FOR_COUNTER')
            self.assertIn('cannot prove external, indirect or deferred writes disjoint', str(error.exception))

    def test_global_bound_write_is_checked_against_the_actual_formal(self):
        for argument, aliases in (('n', True), ('slot', False)):
            with self.subTest(argument=argument):
                p, translated = program(
                    f'n=17 slot=18 total=0 work({argument})',
                    routines=('ROUTINE limit:INTEGER BEGIN n=9 RETURN 2 END limit '
                              'ROUTINE work(v:INTEGER) BEGIN '
                              'FOR v=1 TO limit() DO total=total+v ENDFOR END work'),
                )
                self.assertEqual(translated.report['reference_for_counters'][0]['disjoint_writable_globals'], ['N', 'TOTAL'])
                if aliases:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Formal FOR root overlaps writable global N'):
                        p.run()
                    self.assertEqual((p.snapshot()['N'], p.snapshot()['TOTAL']), (17, 0))
                else:
                    values = p.run()
                    self.assertEqual((values['N'], values['TOTAL'], values['SLOT']), (9, 3, UNKNOWN))

    def test_bound_failure_keeps_disjoint_output_and_cleans_only_an_initialized_counter(self):
        for labelled in (False, True):
            for final_failure in (False, True):
                with self.subTest(labelled=labelled, final_failure=final_failure):
                    first, last = ('1', 'fail(out)') if final_failure else ('fail(out)', '2')
                    label = 'unused:: ' if labelled else ''
                    p, _ = program(
                        'n=17 result=0 work(n,result)',
                        routines=('ROUTINE fail(v:INTEGER):INTEGER BEGIN v=7 RETURN limit_value END fail '
                                  'ROUTINE work(v:INTEGER; out:INTEGER) BEGIN '
                                  +label+f'FOR v={first} TO {last} DO ENDFOR END work'),
                        decl=DECL+' limit_value:INTEGER',
                    )
                    with self.assertRaises(rt.KarelRuntimeError):
                        p.run()
                    values = p.snapshot()
                    self.assertEqual(values['RESULT'], 7)
                    self.assertEqual(values['N'], UNKNOWN if final_failure else 17)

    def test_final_bound_pause_retains_the_initialized_counter_and_output(self):
        p, _ = program(
            'n=17 result=0 total=0 work(n,result)',
            routines=('ROUTINE finish(v:INTEGER):INTEGER BEGIN v=5 PAUSE RETURN 2 END finish '
                      'ROUTINE work(v:INTEGER; output:INTEGER) BEGIN '
                      'FOR v=1 TO finish(output) DO total=total+v ENDFOR END work'),
            cooperative=True,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual((p.snapshot()['N'], p.snapshot()['RESULT']), (1, 5))
        p.resume()
        values = p.snapshot()
        self.assertEqual((values['N'], values['RESULT'], values['TOTAL']), (UNKNOWN, 5, 3))

    def test_formal_array_selector_checks_named_global_before_call(self):
        for output in ('n', 'counters[2]'):
            with self.subTest(output=output):
                p, translated = program('n=0 visits=0 counters[1]=17 counters[2]=18 work(counters)', routines=(
                    f'ROUTINE pick:INTEGER BEGIN visits=visits+1 {output}=9 RETURN 1 END pick '
                    'ROUTINE work(v:ARRAY[*] OF INTEGER) BEGIN FOR v[pick()]=1 TO 2 DO ENDFOR END work'
                ))
                row, = translated.report['reference_for_counters']
                expected = 'N' if output == 'n' else 'COUNTERS'
                self.assertEqual(row['selector_writable_globals'], [expected, 'VISITS'])
                if output == 'n':
                    values = p.run()
                    self.assertEqual((values['N'], values['VISITS'], values['COUNTERS'][:2]), (9, 1, [UNKNOWN, 18]))
                else:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Formal FOR root overlaps writable global COUNTERS'):
                        p.run()
                    values = p.snapshot()
                    self.assertEqual((values['N'], values['VISITS'], values['COUNTERS'][:2]), (0, 0, [17, 18]))

    def test_formal_counter_selector_can_read_index_using_borrowed_file(self):
        files = rt.MemoryFiles({'input': b'2\n'})
        p, translated = program(
            "counters[1]=17 counters[2]=23 total=0 OPEN FILE stream('RO','input') "
            'work(counters,stream) CLOSE FILE stream',
            decl=DECL+' stream:FILE',
            routines=('ROUTINE pick(v:FILE):INTEGER VAR idx,code:INTEGER BEGIN '
                      'SET_FILE_POS(v,0,code) READ v(idx) RETURN idx END pick '
                      'ROUTINE work(items:ARRAY[*] OF INTEGER; input:FILE) BEGIN '
                      'FOR items[pick(input)]=1 TO 2 DO total=total+items[2] ENDFOR END work'),
            context=rt.ExecutionContext(files=files),
        )
        values = p.run()
        self.assertEqual((values['TOTAL'], values['COUNTERS'][:2]), (3, [17, UNKNOWN]))
        self.assertEqual((values['STREAM']['position'], values['STREAM']['open']), (1, False))
        row, = translated.report['reference_for_counters']
        self.assertEqual(row['selector_writable_formals'], ['INPUT'])

    def test_formal_counter_selector_can_run_transitive_scoped_timer(self):
        routines = ('ROUTINE tick(v:INTEGER) BEGIN CONNECT TIMER TO v END tick '
                    'ROUTINE pick(v:INTEGER):INTEGER BEGIN tick(v) visits=visits+1 RETURN 1 END pick '
                    'ROUTINE work(items:ARRAY[*] OF INTEGER; output:INTEGER) BEGIN '
                    'FOR items[pick(output)]=1 TO 2 DO ENDFOR END work')
        for actual in ('result', 'counters[2]'):
            with self.subTest(actual=actual):
                p, translated = program(f'counters[1]=17 counters[2]=9 visits=0 work(counters,{actual})',
                                        routines=routines, clock_us=lambda: 0)
                row, = translated.report['reference_for_counters']
                self.assertEqual(row['selector_writable_formals'], ['OUTPUT'])
                if actual == 'result':
                    values = p.run()
                    self.assertEqual((values['RESULT'], values['VISITS'], values['COUNTERS'][:2]),
                                     (0, 1, [UNKNOWN, 9]))
                else:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'Formal FOR root overlaps writable parameter OUTPUT'):
                        p.run()
                    values = p.snapshot()
                    self.assertEqual((values['RESULT'], values['VISITS'], values['COUNTERS'][:2]),
                                     (UNKNOWN, 0, [17, 9]))
                self.assertEqual(p._state.execution._timer_claims, {})

    def test_dispatcher_resumes_selector_once_before_initializing_counter(self):
        p, translated = program(
            'counters[1]=17 counters[2]=18 result=0 visits=0 total=0 work(counters,result)',
            routines=('ROUTINE pick(out:INTEGER):INTEGER BEGIN out=7 visits=visits+1 PAUSE RETURN 2 END pick '
                      'ROUTINE work(v:ARRAY[*] OF INTEGER; output:INTEGER) BEGIN '
                      'unused:: FOR v[pick(output)]=1 TO 2 DO total=total+v[2] ENDFOR END work'),
            cooperative=True,
        )
        row, = translated.report['reference_for_counters']
        self.assertEqual(row['selector_writable_formals'], ['OUTPUT'])
        self.assertEqual(row['selector_writable_globals'], ['VISITS'])
        with self.assertRaises(rt.KarelPause):
            p.run()
        values = p.snapshot()
        self.assertEqual((values['RESULT'], values['VISITS'], values['TOTAL'], values['COUNTERS'][:2]),
                         (7, 1, 0, [17, 18]))
        p.resume()
        values = p.snapshot()
        self.assertEqual((values['RESULT'], values['VISITS'], values['TOTAL'], values['COUNTERS'][:2]),
                         (7, 1, 3, [17, UNKNOWN]))


class ReferenceForLifetimeTests(unittest.TestCase):
    def test_bad_selector_does_not_initialize_or_clear_any_cell(self):
        p,_=program('counters[1]=9 slot=4 FOR counters[slot]=1 TO 2 DO ENDFOR')
        with self.assertRaises(rt.KarelRuntimeError):p.run()
        self.assertEqual(p.snapshot()['COUNTERS'],[9,UNKNOWN,UNKNOWN])

    def test_initial_failure_preserves_captured_leaf_and_sibling(self):
        for labelled in (False,True):
            p,_=program('box.count=9 box.other=7 FOR box.count=n TO 2 DO ENDFOR',labelled=labelled)
            with self.assertRaises(rt.KarelRuntimeError):p.run()
            self.assertEqual(p.snapshot()['BOX'],{'COUNT':9,'OTHER':7})

    def test_final_failure_clears_only_initialized_captured_leaf(self):
        for labelled in (False,True):
            p,_=program('box.other=7 FOR box.count=1 TO n DO ENDFOR',labelled=labelled)
            with self.assertRaises(rt.KarelRuntimeError):p.run()
            self.assertEqual(p.snapshot()['BOX'],{'COUNT':UNKNOWN,'OTHER':7})

    def test_goto_exit_clears_original_element_after_index_changes(self):
        values=execute('slot=1 counters[2]=99 FOR counters[slot]=1 TO 3 DO slot=2 GOTO done ENDFOR done:: flag=UNINIT(counters[1])')
        self.assertEqual((values['FLAG'],values['COUNTERS']),(True,[UNKNOWN,99,UNKNOWN]))

    def test_same_loop_goto_retains_one_capture_and_current_leaf(self):
        routine='ROUTINE pick:INTEGER BEGIN calls=calls+1 RETURN slot END pick'
        values=execute('calls=0 slot=1 total=0 visits=0 FOR counters[pick()]=1 TO 2 DO again:: total=total+counters[1] slot=2 visits=visits+1 IF visits=1 THEN GOTO again ENDIF ENDFOR',routines=routine)
        self.assertEqual((values['CALLS'],values['TOTAL'],values['VISITS']),(1,4,3))

    def test_nested_exit_clears_inner_leaf_and_preserves_outer_record_counter(self):
        values=execute('total=0 FOR box.count=1 TO 2 DO FOR counters[1]=1 TO 2 DO total=total+box.count GOTO after_inner ENDFOR after_inner:: flag=UNINIT(counters[1]) ENDFOR')
        self.assertEqual((values['TOTAL'],values['FLAG'],values['BOX']['COUNT']),(3,True,UNKNOWN))

    def test_return_of_scalar_captures_value_before_leaf_cleanup(self):
        routines='ROUTINE work:INTEGER BEGIN FOR box.count=1 TO 2 DO RETURN box.count ENDFOR RETURN 9 END work'
        values=execute('result=work()',routines=routines)
        self.assertEqual((values['RESULT'],values['BOX']['COUNT']),(1,UNKNOWN))

    def test_returned_record_snapshot_retains_value_after_local_counter_cleanup(self):
        routine='ROUTINE make:row_t VAR local_box:row_t BEGIN local_box.other=9 FOR local_box.count=1 TO 2 DO suffix:: RETURN local_box ENDFOR RETURN local_box END make'
        values=execute('other_box=make()',routines=routine)
        self.assertEqual(values['OTHER_BOX'],{'COUNT':1,'OTHER':9})

    def test_abort_clears_leaf_and_preserves_sibling_effects(self):
        p,_=program('box.other=9 FOR box.count=1 TO 2 DO suffix:: ABORT ENDFOR')
        with self.assertRaises(rt.KarelAbort):p.run()
        self.assertEqual(p.snapshot()['BOX'],{'COUNT':UNKNOWN,'OTHER':9})

    def test_body_error_and_callback_failure_clear_selected_leaf(self):
        for body,options in (('n=1 DIV 0',{}),('WRITE(box.count)',{'write':lambda request:(_ for _ in ()).throw(RuntimeError('authored failure'))})):
            p,_=program('box.other=9 FOR box.count=1 TO 2 DO suffix:: '+body+' ENDFOR',**options)
            with self.assertRaises(rt.KarelRuntimeError):p.run()
            self.assertEqual(p.snapshot()['BOX'],{'COUNT':UNKNOWN,'OTHER':9})

    def test_budget_failure_clears_captured_leaf(self):
        p,_=program('box.other=9 FOR box.count=1 TO 2 DO suffix:: GOTO suffix ENDFOR')
        with self.assertRaisesRegex(rt.KarelRuntimeError,'step budget'):p.run(max_steps=12)
        self.assertEqual(p.snapshot()['BOX'],{'COUNT':UNKNOWN,'OTHER':9})

    def test_pause_resume_preserves_reference_when_index_has_changed(self):
        p,_=program('slot=1 counters[2]=99 total=0 FOR counters[slot]=1 TO 2 DO total=total+counters[1] slot=2 IF counters[1]=1 THEN PAUSE ENDIF ENDFOR',cooperative=True)
        with self.assertRaises(rt.KarelPause):p.run()
        self.assertEqual(p.snapshot()['COUNTERS'],[1,99,UNKNOWN])
        values=p.resume();self.assertEqual((values['TOTAL'],values['COUNTERS']),(3,[UNKNOWN,99,UNKNOWN]))

    def test_stopping_paused_dispatcher_clears_original_element(self):
        p,_=program('slot=1 counters[2]=99 FOR counters[slot]=1 TO 2 DO suffix:: slot=2 PAUSE ENDFOR',cooperative=True)
        with self.assertRaises(rt.KarelPause):p.run()
        p.stop();self.assertEqual(p.snapshot()['COUNTERS'],[UNKNOWN,99,UNKNOWN])

    def test_stop_during_initial_bound_preserves_previous_leaf(self):
        routine='ROUTINE start_value:INTEGER BEGIN PAUSE RETURN 1 END start_value'
        p,_=program('box.count=9 FOR box.count=start_value() TO 2 DO suffix:: ENDFOR',routines=routine,cooperative=True)
        with self.assertRaises(rt.KarelPause):p.run()
        p.stop();self.assertEqual(p.snapshot()['BOX']['COUNT'],9)

    def test_stop_during_final_bound_clears_initialized_leaf(self):
        routine='ROUTINE finish_value:INTEGER BEGIN PAUSE RETURN 2 END finish_value'
        p,_=program('box.other=9 FOR box.count=1 TO finish_value() DO suffix:: ENDFOR',routines=routine,cooperative=True)
        with self.assertRaises(rt.KarelPause):p.run()
        p.stop();self.assertEqual(p.snapshot()['BOX'],{'COUNT':UNKNOWN,'OTHER':9})

    def test_values_can_be_serialized_without_captured_reference_or_iterator(self):
        p,_=program('box.other=9 FOR box.count=1 TO 2 DO PAUSE ENDFOR',cooperative=True)
        with self.assertRaises(rt.KarelPause):p.run()
        config=json.loads(json.dumps(p._state.execution.to_config()))
        self.assertTrue(any(row['path']=='BOX' and row['value']['COUNT']==1 for row in config['variables']))
        self.assertNotIn('iterator',json.dumps(config).lower());p.stop()


class ReferenceForReportsTests(unittest.TestCase):
    def test_selector_report_records_root_capture_and_cleanup(self):
        _,translation=program('slot=1 FOR counters[slot]=1 TO 2 DO ENDFOR')
        rows=translation.report['reference_for_counters'];self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['selector'],rows[0]['root'],rows[0]['kind']),('COUNTERS[SLOT]','COUNTERS','index'))
        self.assertTrue(rows[0]['captured_once']);self.assertEqual(rows[0]['cleanup'],'selected_scalar')

    def test_dispatcher_report_keeps_complete_counter_selector(self):
        _,translation=program('FOR rows[1].count=1 TO 2 DO suffix:: ENDFOR')
        graph=translation.report['control_flow']['program']
        self.assertEqual(graph['for_scopes'][0]['counter'],'ROWS[1].COUNT')

    def test_using_report_names_original_root_and_counter_field(self):
        _,translation=program('USING rows[1] DO FOR count=1 TO 2 DO ENDFOR ENDUSING')
        row=translation.report['reference_for_counters'][0]
        self.assertEqual((row['root'],row['selector']),('ROWS','ROWS[1].COUNT'))

    def test_selector_call_is_not_duplicated_by_report_type_inference(self):
        _,translation=program('FOR counters[pick()]=1 TO 2 DO ENDFOR',routines='ROUTINE pick:INTEGER BEGIN RETURN 1 END pick')
        self.assertEqual(translation.python_source.count('self._routine_PICK('),1)
        self.assertEqual(len(translation.report['reference_for_counters']),1)


if __name__=='__main__':unittest.main()
