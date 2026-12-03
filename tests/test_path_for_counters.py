"""Authored owned PATH/bank counters, retained aliases and stable node captures."""
from copy import deepcopy
import unittest
from karel2py import runtime as rt,translate_project
from karel2py.lexer import TranslationError
from tests.test_extended_services import compile_program

PREFIX='TYPE child_t=STRUCTURE value:INTEGER ENDSTRUCTURE data_t=STRUCTURE count:INTEGER other:INTEGER small:BYTE narrow:SHORT values:ARRAY[2]OF INTEGER child:child_t ENDSTRUCTURE route_t=PATH NODEDATA=data_t PATHHEADER=data_t'
DECL='source,other:route_t bank:ARRAY[2]OF route_t total,visits,slot,status,result,limit:INTEGER flag:BOOLEAN'
SEED='source.count=17 source.other=9 other.count=88 slot=1 visits=0 '
U={'uninitialized':True}
B={'unknown_byte':True}
def build(body,*,seed=True,labelled=False,decl=DECL,prefix=PREFIX,**options):return compile_program((SEED if seed else '')+('unused:: ' if labelled else '')+body,decl=decl,prefix=prefix,**options)
def raw(p,name='SOURCE'):return p._state.values[name]
def count(p):return raw(p).data.values['COUNT']
def node(p,index=0):return raw(p).nodes[index]
def reject(body,**options):
    with unittest.TestCase().assertRaises(TranslationError) as caught:build(body,**options)
    return caught.exception.code

class PathForStorageTests(unittest.TestCase):
    def test_header_counter_cleans_only_selected_leaf(self):
        p,_=build('total=0 FOR source.count=1 TO 3 DO total=total+source.count ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['COUNT'],v['SOURCE']['data']['OTHER']),(6,U,9))
    def test_node_counter_keeps_header_and_siblings(self):
        p,_=build('APPEND_NODE(source,status) source[1].other=9 total=0 FOR source[1].count=1 TO 3 DO total=total+source[1].count ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['COUNT'],v['SOURCE']['nodes'][0]['COUNT']),(6,17,U));self.assertEqual(v['SOURCE']['nodes'][0]['OTHER'],9)
    def test_header_array_leaf_counter(self):
        p,_=build('source.values[2]=99 total=0 FOR source.values[1]=1 TO 3 DO total=total+source.values[1] ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['VALUES']),(6,[U,99]))
    def test_nested_node_record_counter(self):
        p,_=build('APPEND_NODE(source,status) total=0 FOR source[1].child.value=1 TO 3 DO total=total+source[1].child.value ENDFOR');self.assertEqual(p.run()['TOTAL'],6)
    def test_path_bank_header_counter(self):
        p,_=build('bank[1].count=99 total=0 FOR bank[2].count=1 TO 3 DO total=total+bank[2].count ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],[r['data']['COUNT'] for r in v['BANK']]),(6,[99,U]))
    def test_path_bank_node_counter(self):
        p,_=build('APPEND_NODE(bank[2],status) total=0 FOR bank[2][1].count=1 TO 3 DO total=total+bank[2][1].count ENDFOR');self.assertEqual(p.run()['TOTAL'],6)
    def test_combined_bank_node_indexes(self):
        p,_=build('APPEND_NODE(bank[2],status) total=0 FOR bank[2,1].count=1 TO 3 DO total=total+bank[2,1].count ENDFOR');self.assertEqual(p.run()['TOTAL'],6)
    def test_named_inner_bank_counter(self):
        p,_=build('total=0 FOR bank[2,2].count=1 TO 3 DO total=total+bank[2,2].count ENDFOR',prefix=PREFIX+' TYPE row_t=ARRAY[2]OF route_t',decl=DECL.replace('bank:ARRAY[2]OF route_t','bank:ARRAY[2]OF row_t'));self.assertEqual(p.run()['TOTAL'],6)
    def test_three_dimensional_bank_counter(self):
        p,_=build('total=0 FOR bank[2,2,2].count=1 TO 3 DO total=total+bank[2,2,2].count ENDFOR',decl=DECL.replace('bank:ARRAY[2]OF route_t','bank:ARRAY[2,2,2]OF route_t'));self.assertEqual(p.run()['TOTAL'],6)
    def test_header_using_counter(self):
        p,_=build('total=0 USING source DO FOR count=1 TO 3 DO total=total+count ENDFOR ENDUSING');self.assertEqual(p.run()['TOTAL'],6)
    def test_node_using_counter(self):
        p,_=build('APPEND_NODE(source,status) total=0 USING source[1] DO FOR count=1 TO 3 DO total=total+count ENDFOR ENDUSING');self.assertEqual(p.run()['TOTAL'],6)
    def test_fresh_local_path_in_parameterized_routine(self):
        p,_=build('result=work(3)',routines='ROUTINE work(last:INTEGER):INTEGER VAR local_path:route_t n:INTEGER BEGIN n=0 FOR local_path.count=1 TO last DO n=n+local_path.count ENDFOR RETURN n END work');self.assertEqual(p.run()['RESULT'],6)
    def test_fresh_local_bank_in_parameterized_routine(self):
        p,_=build('result=work(3)',routines='ROUTINE work(last:INTEGER):INTEGER VAR local_bank:ARRAY[2]OF route_t n:INTEGER BEGIN n=0 FOR local_bank[2].count=1 TO last DO n=n+local_bank[2].count ENDFOR RETURN n END work');self.assertEqual(p.run()['RESULT'],6)
    def test_independent_path_roots_can_nest(self):
        p,_=build('total=0 FOR source.count=1 TO 2 DO FOR other.count=1 TO 2 DO total=total+source.count+other.count ENDFOR ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['COUNT'],v['OTHER']['data']['COUNT']),(12,U,U))
    def test_byte_header_endpoints_and_marker(self):
        p,_=build('total=0 FOR source.small=254 TO 255 DO total=total+source.small ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['SMALL']),(509,B))
    def test_byte_node_descends_to_zero(self):
        p,_=build('APPEND_NODE(source,status) total=0 FOR source[1].small=1 DOWNTO 0 DO total=total+source[1].small ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['nodes'][0]['SMALL']),(1,B))
    def test_short_header_includes_upper_endpoint(self):
        p,_=build('total=0 FOR source.narrow=32766 TO 32766 DO total=total+source.narrow ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['NARROW']),(32766,U))
    def test_short_node_includes_negative_endpoint(self):
        p,_=build('APPEND_NODE(source,status) total=0 FOR source[1].narrow=-32768 TO -32768 DO total=total+source[1].narrow ENDFOR');self.assertEqual(p.run()['TOTAL'],-32768)
    def test_zero_iteration_still_cleans_scalar(self):
        p,_=build('total=0 FOR source.count=3 TO 1 DO total=99 ENDFOR');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['COUNT']),(0,U))
    def test_descending_integer_is_inclusive(self):
        p,_=build('total=0 FOR source.count=3 DOWNTO 1 DO total=total+source.count ENDFOR');self.assertEqual(p.run()['TOTAL'],6)
    def test_readonly_scalar_routine_can_observe_counter(self):
        p,_=build('total=0 FOR source.count=1 TO 3 DO observe(source.count) ENDFOR',routines='ROUTINE observe(v:INTEGER) BEGIN total=total+v END observe');self.assertEqual(p.run()['TOTAL'],6)
    def test_readonly_path_routine_can_observe_root(self):
        p,_=build('total=0 FOR source.count=1 TO 3 DO observe(source) ENDFOR',routines='ROUTINE observe(v:route_t) BEGIN total=total+v.count END observe');self.assertEqual(p.run()['TOTAL'],6)
    def test_grouped_path_argument_is_independent_during_loop(self):
        p,_=build('total=0 FOR source.count=1 TO 3 DO change((source)) total=total+source.count ENDFOR',routines='ROUTINE change(v:route_t) BEGIN v.count=99 END change');self.assertEqual(p.run()['TOTAL'],6)
    def test_narrow_promotion_passes_private_scalar_value(self):
        p,_=build('total=0 FOR source.small=1 TO 3 DO change(source.small) total=total+source.small ENDFOR',routines='ROUTINE change(v:INTEGER) BEGIN v=99 END change');self.assertEqual(p.run()['TOTAL'],6)
    def test_saved_context_roundtrip_contains_counter_missing_marker(self):
        p,_=build('FOR source.count=1 TO 2 DO ENDFOR');p.run();saved=p._state.execution.to_config();self.assertEqual(rt.ExecutionContext.from_config(saved).to_config(),saved)
    def test_report_marks_owned_path_root(self):
        _,r=build('FOR source.count=1 TO 2 DO ENDFOR');row=r.report['reference_for_counters'][0];self.assertTrue(row['path_counter']);self.assertEqual(row['root'],'SOURCE');self.assertEqual(row['root_type_spec'][0],'PATH')

class PathForCaptureLifetimeTests(unittest.TestCase):
    def test_bank_selector_evaluates_once(self):
        p,_=build('total=0 FOR bank[pick()].count=1 TO 3 DO slot=2 total=total+bank[1].count ENDFOR',routines='ROUTINE pick:INTEGER BEGIN visits=visits+1 RETURN slot END pick');v=p.run();self.assertEqual((v['TOTAL'],v['VISITS']),(6,1))
    def test_node_selector_evaluates_once(self):
        p,_=build('APPEND_NODE(source,status) APPEND_NODE(source,status) total=0 FOR source[pick()].count=1 TO 3 DO slot=2 total=total+source[1].count ENDFOR',routines='ROUTINE pick:INTEGER BEGIN visits=visits+1 RETURN slot END pick');v=p.run();self.assertEqual((v['TOTAL'],v['VISITS']),(6,1))
    def test_initial_effect_cannot_retarget_capture(self):
        p,_=build('total=0 FOR bank[slot].count=start_value() TO 3 DO total=total+bank[1].count ENDFOR',routines='ROUTINE start_value:INTEGER BEGIN slot=2 RETURN 1 END start_value');self.assertEqual(p.run()['TOTAL'],6)
    def test_final_effect_observes_initialized_counter(self):
        p,_=build('total=0 FOR source.count=1 TO finish() DO total=total+source.count ENDFOR',routines='ROUTINE finish:INTEGER BEGIN result=source.count RETURN 3 END finish');v=p.run();self.assertEqual((v['TOTAL'],v['RESULT']),(6,1))
    def test_final_effect_can_change_start_before_range_capture(self):
        p,_=build('total=0 FOR source.count=1 TO finish() DO total=total+source.count ENDFOR',routines='ROUTINE finish:INTEGER BEGIN source.count=2 RETURN 3 END finish');self.assertEqual(p.run()['TOTAL'],5)
    def test_final_node_deletion_retains_counter_and_using_capture(self):
        p,_=build('APPEND_NODE(source,status) total=0 USING source[1] DO FOR count=1 TO finish() DO total=total+count ENDFOR ENDUSING',routines='ROUTINE finish:INTEGER BEGIN DELETE_NODE(source,1,status) RETURN 3 END finish');v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['nodes']),(6,[]))
    def test_initial_failure_keeps_previous_counter(self):
        p,_=build('FOR source.count=limit TO 3 DO ENDFOR')
        with self.assertRaises(rt.KarelRuntimeError):p.run()
        self.assertEqual(count(p),17)
    def test_final_failure_cleans_initialized_counter(self):
        p,_=build('FOR source.count=1 TO limit DO ENDFOR')
        with self.assertRaises(rt.KarelRuntimeError):p.run()
        self.assertIs(count(p),rt.UNINITIALIZED)
    def test_bad_narrow_initial_keeps_previous_value(self):
        p,_=build('source.small=7 FOR source.small=256 TO 255 DO ENDFOR')
        with self.assertRaises(rt.KarelRuntimeError):p.run()
        self.assertEqual(raw(p).data.values['SMALL'],7)
    def test_bad_narrow_final_cleans_selected_leaf(self):
        p,_=build('FOR source.small=1 TO 256 DO ENDFOR')
        with self.assertRaises(rt.KarelRuntimeError):p.run()
        self.assertIs(raw(p).data.values['SMALL'],rt.UNKNOWN_BYTE)
    def test_pause_resume_keeps_iteration_and_reference(self):
        p,_=build('total=0 FOR source.count=1 TO 3 DO total=total+source.count IF source.count=1 THEN PAUSE ENDIF ENDFOR')
        with self.assertRaises(rt.KarelPause):p.run()
        self.assertEqual(count(p),1);p.resume();self.assertEqual(p.snapshot()['TOTAL'],6);self.assertIs(count(p),rt.UNINITIALIZED)
    def test_stop_cleans_active_counter(self):
        p,_=build('FOR source.count=1 TO 3 DO PAUSE ENDFOR')
        with self.assertRaises(rt.KarelPause):p.run()
        p.stop();self.assertIs(count(p),rt.UNINITIALIZED);self.assertEqual(raw(p).data.values['OTHER'],9)
    def test_abort_cleans_counter(self):
        p,_=build('FOR source.count=1 TO 3 DO ABORT ENDFOR')
        with self.assertRaises(rt.KarelAbort):p.run()
        self.assertIs(count(p),rt.UNINITIALIZED)
    def test_body_failure_cleans_counter(self):
        p,_=build('FOR source.count=1 TO 3 DO result=1/0 ENDFOR')
        with self.assertRaises(rt.KarelRuntimeError):p.run()
        self.assertIs(count(p),rt.UNINITIALIZED)
    def test_routine_return_cleans_fresh_local_counter(self):
        p,_=build('result=work()',routines='ROUTINE work:INTEGER VAR local_path:route_t BEGIN FOR local_path.count=1 TO 3 DO RETURN local_path.count ENDFOR RETURN 0 END work');self.assertEqual(p.run()['RESULT'],1);self.assertEqual(p._state.local_frames,[])
    def test_jump_out_cleans_counter(self):
        p,_=build('FOR source.count=1 TO 3 DO GO TO after ENDFOR after:: flag=UNINIT(source.count)');self.assertTrue(p.run()['FLAG'])
    def test_same_loop_jumps_do_not_repeat_bounds(self):
        p,_=build('total=0 FOR source.count=1 TO finish() DO total=total+source.count GO TO tail unused_body:: result=99 tail:: visits=visits+1 ENDFOR',routines='ROUTINE finish:INTEGER BEGIN visits=visits+10 RETURN 3 END finish');v=p.run();self.assertEqual((v['TOTAL'],v['VISITS'],v['RESULT']),(6,13,U))
    def test_labelled_and_structured_parity(self):
        values=[build('total=0 FOR source.count=1 TO 3 DO total=total+source.count ENDFOR',labelled=labelled)[0].run() for labelled in (False,True)];self.assertEqual(values[0],values[1])

class PathForProofTests(unittest.TestCase):
    def test_direct_counter_write_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO source.count=9 ENDFOR'),'E_FOR_COUNTER')
    def test_sibling_header_write_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO source.other=9 ENDFOR'),'E_FOR_COUNTER')
    def test_node_mutation_rejects_for_header_counter(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO APPEND_NODE(source,status) ENDFOR'),'E_FOR_COUNTER')
    def test_node_deletion_rejects_for_node_counter(self):self.assertEqual(reject('FOR source[1].count=1 TO 2 DO DELETE_NODE(source,1,status) ENDFOR'),'E_FOR_COUNTER')
    def test_bank_other_cell_write_rejects(self):self.assertEqual(reject('FOR bank[1].count=1 TO 2 DO bank[2].other=9 ENDFOR'),'E_FOR_COUNTER')
    def test_whole_path_assignment_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO source=other ENDFOR'),'E_FOR_COUNTER')
    def test_whole_bank_assignment_rejects(self):self.assertEqual(reject('FOR bank[1].count=1 TO 2 DO bank=bank ENDFOR'),'E_FOR_COUNTER')
    def test_same_root_nested_counter_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO FOR source.other=1 TO 2 DO ENDFOR ENDFOR'),'E_FOR_COUNTER')
    def test_read_into_sibling_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO READ(source.other) ENDFOR'),'E_FOR_COUNTER')
    def test_scalar_conversion_output_rejects(self):self.assertEqual(reject("FOR source.count=1 TO 2 DO CNV_STR_INT('9',source.other) ENDFOR"),'E_FOR_COUNTER')
    def test_indirect_variable_write_rejects(self):self.assertEqual(reject("FOR source.count=1 TO 2 DO SET_VAR(result,'','SOURCE.OTHER',9,status) ENDFOR"),'E_FOR_COUNTER')
    def test_mutable_scalar_argument_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO change(source.other) ENDFOR',routines='ROUTINE change(v:INTEGER) BEGIN v=9 END change'),'E_FOR_COUNTER')
    def test_mutable_path_argument_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO change(source) ENDFOR',routines='ROUTINE change(v:route_t) BEGIN v.other=9 END change'),'E_FOR_COUNTER')
    def test_transitive_global_root_write_rejects(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO relay ENDFOR',routines='ROUTINE change BEGIN source.other=9 END change ROUTINE relay BEGIN change END relay'),'E_FOR_COUNTER')
    def test_unknown_external_effects_reject_for_global_path(self):self.assertEqual(reject('FOR source.count=1 TO 2 DO opaque ENDFOR',routines='ROUTINE opaque FROM LIB'),'E_FOR_COUNTER')
    def test_borrowed_path_bank_formal_captures_a_node_counter(self):
        p, _ = build(
            'APPEND_NODE(bank[2],status) bank[2,1].other=8 work(bank)',
            routines=('ROUTINE work(v:ARRAY[*] OF route_t) BEGIN total=0 '
                      'FOR v[2,1].count=1 TO 3 DO total=total+v[2,1].count ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual(values['TOTAL'], 6)
        self.assertEqual(values['BANK'][1]['nodes'][0]['COUNT'], U)
        self.assertEqual(values['BANK'][1]['nodes'][0]['OTHER'], 8)
    def test_imported_root_requires_live_linkage_before_initial_assignment(self):
        p, _ = build('source.count=17 FOR source.count=1 TO 2 DO ENDFOR',
                     decl='source FROM LIB:route_t', seed=False)
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'Imported FOR requires linked variable SOURCE FROM LIB'):
            p.run()
        self.assertEqual(p.snapshot()['SOURCE']['data']['COUNT'], 17)
    def test_direct_computed_root_rejects(self):self.assertEqual(reject('FOR make().count=1 TO 2 DO ENDFOR',routines='ROUTINE make:route_t BEGIN RETURN source END make'),'E_SYNTAX')
    def test_real_counter_rejects(self):self.assertEqual(reject('FOR source.value=1 TO 2 DO ENDFOR',prefix='TYPE h=STRUCTURE value:REAL ENDSTRUCTURE route_t=PATH PATHHEADER=h',seed=False),'E_FOR_COUNTER')
    def test_config_domain_counter_rejects(self):self.assertEqual(reject('FOR source.cfg.cfg_turn_no1=1 TO 2 DO ENDFOR',prefix='TYPE h=STRUCTURE cfg:CONFIG ENDSTRUCTURE route_t=PATH PATHHEADER=h',seed=False),'E_FOR_COUNTER')
    def test_connected_timer_root_rejects(self):self.assertEqual(reject('CONNECT TIMER TO source.other FOR source.count=1 TO 2 DO ENDFOR',cooperative=True),'E_FOR_COUNTER')
    def test_direct_handler_root_write_rejects(self):self.assertEqual(reject('CONDITION[1]: WHEN EVENT[1] DO source.other=9 ENDCONDITION FOR source.count=1 TO 2 DO ENDFOR',cooperative=True),'E_FOR_COUNTER')
    def test_named_using_header_root_is_protected(self):self.assertEqual(reject('USING source DO FOR count=1 TO 2 DO other=9 ENDFOR ENDUSING'),'E_FOR_COUNTER')

class ImportedPathForTests(unittest.TestCase):
    def test_import_chain_retains_counter_through_pause_then_clears_it_on_jump(self):
        sources = {
            'main': (f'PROGRAM MAIN {PREFIX} VAR source FROM MID:route_t total:INTEGER '
                     'BEGIN source.count=17 source.other=8 total=0 '
                     'FOR source.count=1 TO 3 DO total=total+source.count '
                     'IF source.count=1 THEN PAUSE ENDIF '
                     'IF source.count=2 THEN GOTO done ENDIF ENDFOR done:: END MAIN'),
            'mid': f'PROGRAM MID {PREFIX} VAR source FROM LIB:route_t BEGIN END MID',
            'lib': f'PROGRAM LIB {PREFIX} VAR source:route_t BEGIN END LIB',
        }
        project = translate_project(sources)
        row, = project.translations['MAIN'].report['reference_for_counters']
        self.assertEqual(row['imported_from'], {'program': 'MID', 'variable': 'SOURCE'})
        instance = project.instantiate()
        paused = instance.run('MAIN')
        self.assertEqual(paused['MAIN']['state'], 'paused')
        self.assertEqual(paused['LIB']['values']['SOURCE']['data']['COUNT'], 1)
        instance.scheduler.continue_task('MAIN')
        finished = instance.scheduler.run()
        self.assertEqual(finished['MAIN']['values']['TOTAL'], 3)
        for module in ('MAIN', 'MID', 'LIB'):
            state = finished[module]['values']['SOURCE']['data']
            self.assertEqual((state['COUNT'], state['OTHER']), (U, 8))

    def test_imported_path_rejects_a_formal_alias_to_its_sibling_field(self):
        sources = {
            'main': (f'PROGRAM MAIN {PREFIX} VAR source FROM LIB:route_t '
                     'ROUTINE work(v:INTEGER) BEGIN '
                     'FOR source.count=1 TO 3 DO v=source.count ENDFOR END work '
                     'BEGIN source.count=17 source.other=8 work(source.other) END MAIN'),
            'lib': f'PROGRAM LIB {PREFIX} VAR source:route_t BEGIN END LIB',
        }
        instance = translate_project(sources).instantiate()
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'Imported FOR root overlaps writable parameter V'):
            instance.run('MAIN')
        values = instance.programs['LIB'].snapshot()['SOURCE']['data']
        self.assertEqual((values['COUNT'], values['OTHER']), (17, 8))

    def test_imported_root_rejects_a_queue_backed_by_its_header_array(self):
        sources = {
            'main': (f'PROGRAM MAIN {PREFIX} VAR source FROM LIB:route_t queue:QUEUE_TYPE n,status:INTEGER '
                     'BEGIN source.count=17 INIT_QUEUE(queue) APPEND_QUEUE(9,queue,source.values,n,status) '
                     'FOR source.count=1 TO 2 DO INIT_QUEUE(queue) ENDFOR END MAIN'),
            'lib': f'PROGRAM LIB {PREFIX} VAR source:route_t BEGIN END LIB',
        }
        instance = translate_project(sources).instantiate()
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'Imported FOR root overlaps writable global QUEUE'):
            instance.run('MAIN')
        owner = instance.programs['LIB'].snapshot()['SOURCE']['data']
        self.assertEqual((owner['COUNT'], owner['VALUES']), (17, [9, 0]))
        self.assertEqual(instance.programs['MAIN'].snapshot()['QUEUE']['entries'], [[1, 9]])

    def test_imported_root_rejects_a_mismatched_reference_even_when_its_schema_matches(self):
        sources = {
            'main': (f'PROGRAM MAIN {PREFIX} VAR source FROM LIB:route_t other:route_t '
                     'BEGIN FOR source.count=1 TO 2 DO ENDFOR END MAIN'),
            'lib': f'PROGRAM LIB {PREFIX} VAR source:route_t BEGIN END LIB',
        }
        instance = translate_project(sources).instantiate()
        state = instance.programs['MAIN']._state
        state.values['SOURCE'] = state.reference('OTHER')
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'Imported FOR requires linked variable SOURCE FROM LIB'):
            instance.run('MAIN')
        self.assertEqual(instance.programs['LIB'].snapshot()['SOURCE']['data']['COUNT'], U)


class OwnedPathInParameterizedRoutineTests(unittest.TestCase):
    def test_owned_global_counter_and_read_only_formal_may_share_the_path(self):
        p, translation = build(
            'source.other=3 work(source)',
            routines=('ROUTINE work(view:route_t) BEGIN total=0 '
                      'FOR source.count=1 TO view.other DO total=total+view.count ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual((values['TOTAL'], values['SOURCE']['data']['COUNT']), (6, U))
        self.assertIn('owned global PATH FOR with read-only parameters', translation.report['features'])

    def test_nested_node_counter_in_owned_bank_survives_a_pause(self):
        p, _ = build(
            'APPEND_NODE(bank[2],status) work(2)',
            routines=('ROUTINE work(last:INTEGER) BEGIN total=0 '
                      'FOR bank[2,1].small=1 TO last DO '
                      'total=total+bank[2][1].small '
                      'IF bank[2,1].small=1 THEN PAUSE ENDIF ENDFOR END work'),
            cooperative=True,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual(p.snapshot()['BANK'][1]['nodes'][0]['SMALL'], 1)
        p.resume()
        values = p.snapshot()
        self.assertEqual((values['TOTAL'], values['BANK'][1]['nodes'][0]['SMALL']), (3, B))

    def test_label_exit_clears_the_owned_header_counter(self):
        p, _ = build(
            'work(source.other) result=total',
            routines=('ROUTINE work(last:INTEGER) BEGIN '
                      'USING source DO FOR count=1 TO last DO total=count GO TO done ENDFOR '
                      'ENDUSING done:: flag=UNINIT(source.count) END work'),
        )
        values = p.run()
        self.assertEqual((values['FLAG'], values['RESULT'], values['SOURCE']['data']['OTHER']), (True, 1, 9))

    def test_formal_alias_can_write_before_the_loop_and_after_cleanup(self):
        p, translation = build(
            'work(source.count)',
            routines=('ROUTINE store(n:INTEGER) BEGIN n=total END store '
                      'ROUTINE work(v:INTEGER) BEGIN v=100 total=0 '
                      'FOR source.count=1 TO 3 DO total=total+v ENDFOR store(v) END work'),
        )
        values = p.run()
        self.assertEqual((values['TOTAL'], values['SOURCE']['data']['COUNT']), (6, 6))
        self.assertIn('owned global PATH FOR with parameter writes outside the loop',
                      translation.report['features'])

    def test_file_input_to_a_parameter_after_the_loop_is_allowed(self):
        p, _ = build(
            'work(source.count)',
            decl=DECL+' stream:FILE',
            context=rt.ExecutionContext(files=rt.MemoryFiles({'data': b'\x2a\x00'})),
            routines=('ROUTINE work(v:INTEGER) BEGIN total=0 '
                      'FOR source.count=1 TO 3 DO total=total+v ENDFOR '
                      "OPEN FILE stream('RB','data') READ stream(v::2) CLOSE FILE stream END work"),
        )
        values = p.run()
        self.assertEqual((values['TOTAL'], values['SOURCE']['data']['COUNT']), (6, 42))

    def test_parameter_write_after_a_labeled_loop_exit_sees_the_counter_cleared(self):
        p, _ = build(
            'work(source.count)',
            routines=('ROUTINE work(v:INTEGER) BEGIN '
                      'FOR source.count=1 TO 2 DO GO TO done ENDFOR '
                      'done:: flag=UNINIT(v) v=42 END work'),
        )
        values = p.run()
        self.assertEqual((values['FLAG'], values['SOURCE']['data']['COUNT']), (True, 42))

    def test_unrelated_deferred_handler_keeps_the_output_parameter_usable(self):
        p, _ = build(
            'work(result)',
            routines=('ROUTINE work(v:INTEGER) BEGIN '
                      'CONDITION[1]: WHEN EVENT[1] DO status=7 ENDCONDITION '
                      'FOR source.count=1 TO 2 DO ENDFOR v=42 END work'),
        )
        values = p.run()
        self.assertEqual((values['RESULT'], values['SOURCE']['data']['COUNT']), (42, U))

    def test_disjoint_integral_parameters_accept_direct_helper_and_file_writes(self):
        cases = (
            ('', 'v=7', 7),
            ('ROUTINE write_value(n:INTEGER) BEGIN n=7 END write_value ', 'write_value(v)', 7),
            ('', "OPEN FILE stream('RB','input') READ stream(v::2) CLOSE FILE stream", 42),
        )
        for prefix, body, expected in cases:
            with self.subTest(body=body):
                routines = (prefix+'ROUTINE work(v:INTEGER) BEGIN '
                            'FOR source.count=1 TO 2 DO '+body+' ENDFOR END work')
                context = rt.ExecutionContext(files=rt.MemoryFiles({'input': b'\x2a\x00'}))
                p, translation = build('work(result)', decl=DECL+' stream:FILE',
                                       routines=routines, context=context)
                values = p.run()
                self.assertEqual((values['RESULT'], values['SOURCE']['data']['COUNT']), (expected, U))
                use = translation.report['reference_for_counters'][0]
                self.assertEqual(use['disjoint_writable_formals'], ['V'])

    def test_parameter_alias_to_sibling_header_field_rejects_before_bound(self):
        p, _ = build('work(source.other)', routines=(
            'ROUTINE first_value:INTEGER BEGIN visits=1 RETURN 1 END first_value '
            'ROUTINE work(v:INTEGER) BEGIN '
            'FOR source.count=first_value() TO 2 DO v=7 ENDFOR END work'
        ))
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
            p.run()
        values = p.snapshot()
        self.assertEqual((values['VISITS'], values['SOURCE']['data']['COUNT'],
                          values['SOURCE']['data']['OTHER']), (0, 17, 9))

    def test_parameter_alias_to_another_path_array_cell_rejects(self):
        p, _ = build('APPEND_NODE(bank[2],status) bank[2,1].other=8 work(bank[2,1].other)',
                     routines=('ROUTINE work(v:INTEGER) BEGIN '
                               'FOR bank[1].count=1 TO 3 DO v=7 ENDFOR END work'))
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
            p.run()
        values = p.snapshot()
        self.assertEqual(values['BANK'][0]['data']['COUNT'], U)
        self.assertEqual(values['BANK'][1]['nodes'][0]['OTHER'], 8)

    def test_two_disjoint_narrow_formals_survive_pause_and_label_exit(self):
        p, _ = build(
            'work(other.small,other.narrow)',
            routines=('ROUTINE work(b:BYTE; s:SHORT) BEGIN b=0 s=0 '
                      'FOR source.count=1 TO 3 DO b=b+1 s=s+source.count '
                      'IF source.count=1 THEN PAUSE ENDIF '
                      'IF source.count=2 THEN GO TO done ENDIF ENDFOR done:: END work'),
            cooperative=True,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual(p.snapshot()['OTHER']['data']['SMALL'], 1)
        p.resume()
        values = p.snapshot()
        self.assertEqual((values['OTHER']['data']['SMALL'], values['OTHER']['data']['NARROW']), (2, 3))
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)

    def test_disjoint_real_boolean_and_string_outputs_can_be_updated_inside_for(self):
        p, _ = build(
            'number=0.0 bit_value=FALSE text_value=\'\' work(number,bit_value,text_value)',
            decl=DECL+' number:REAL bit_value:BOOLEAN text_value:STRING[6]',
            routines=("ROUTINE work(r:REAL; f:BOOLEAN; t:STRING) BEGIN "
                      "FOR source.count=1 TO 3 DO r=r+0.5 f=NOT f t=t+'x' ENDFOR END work"),
        )
        values = p.run()
        self.assertEqual((values['NUMBER'], values['BIT_VALUE'], values['TEXT_VALUE']), (1.5, True, 'xxx'))
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)

    def test_disjoint_arrays_records_and_joints_can_be_written_inside_for(self):
        p, translation = build(
            'work(numbers,detail,axes)',
            decl=DECL+' numbers:ARRAY[3] OF INTEGER detail:child_t axes:JOINTPOS2',
            routines=('ROUTINE work(a:ARRAY[*] OF INTEGER; d:child_t; j:JOINTPOS2) BEGIN '
                      'FOR source.count=1 TO 3 DO a[source.count]=source.count '
                      'd.value=source.count j[2]=source.count ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual(values['NUMBERS'], [1, 2, 3])
        self.assertEqual(values['DETAIL'], {'VALUE': 3})
        self.assertEqual(values['AXES']['axes'][1], 3.0)
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)
        use = translation.report['reference_for_counters'][0]
        self.assertEqual(use['disjoint_writable_formals'], ['A', 'D', 'J'])

    def test_disjoint_path_outputs_can_copy_and_append_inside_for(self):
        p, translation = build(
            'APPEND_NODE(source,status) source[1].count=99 work(other,copy)',
            decl=DECL+' copy:route_t',
            routines=('ROUTINE work(v:route_t; destination:route_t) BEGIN '
                      'FOR source.count=1 TO 3 DO APPEND_NODE(v,status) '
                      'v[PATH_LEN(v)].count=source.count '
                      'COPY_PATH(source,0,0,destination,status) ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual([node['COUNT'] for node in values['OTHER']['nodes']], [1, 2, 3])
        self.assertEqual(values['COPY']['nodes'][0]['COUNT'], 99)
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)
        use = translation.report['reference_for_counters'][0]
        self.assertEqual(use['disjoint_writable_formals'], ['DESTINATION', 'V'])

    def test_disjoint_open_path_bank_accepts_writes_across_pause(self):
        p, _ = build(
            'work(bank)',
            routines=('ROUTINE work(v:ARRAY[*] OF route_t) BEGIN '
                      'FOR source.count=1 TO 2 DO APPEND_NODE(v[source.count],status) '
                      'v[source.count,1].other=source.count '
                      'IF source.count=1 THEN PAUSE ENDIF ENDFOR END work'),
            cooperative=True,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual(p.snapshot()['BANK'][0]['nodes'][0]['OTHER'], 1)
        p.resume()
        values = p.snapshot()
        self.assertEqual([path['nodes'][0]['OTHER'] for path in values['BANK']], [1, 2])
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)

    def test_writable_path_and_bank_aliases_reject_before_initial_bound(self):
        for formal, call, counter, destination in (
            ('v:route_t', 'work(source)', 'source.count', 'v'),
            ('v:route_t', 'work(bank[2])', 'bank[1].count', 'v'),
            ('v:ARRAY[*] OF route_t', 'work(bank)', 'bank[1].count', 'v[2]'),
        ):
            with self.subTest(call=call, formal=formal):
                p, _ = build(
                    call,
                    routines=('ROUTINE begin_value:INTEGER BEGIN visits=1 RETURN 1 END begin_value '
                              f'ROUTINE work({formal}) BEGIN '
                              f'FOR {counter}=begin_value() TO 2 DO '
                              f'APPEND_NODE({destination},status) ENDFOR END work'),
                )
                with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
                    p.run()
                self.assertEqual((p.snapshot()['VISITS'], count(p)), (0, 17))
                self.assertEqual(p.snapshot()['BANK'][1]['nodes'], [])

    def test_distinct_path_descriptors_sharing_empty_node_storage_reject(self):
        p, _ = build(
            'work(other)',
            routines=('ROUTINE work(v:route_t) BEGIN FOR source.count=1 TO 2 DO '
                      'APPEND_NODE(v,status) ENDFOR END work'),
        )
        raw(p, 'OTHER').nodes = raw(p).nodes
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
            p.run()
        self.assertEqual((count(p), raw(p).nodes), (17, []))

    def test_borrowed_nested_record_within_path_rejects_before_initial_bound(self):
        p, _ = build(
            'work(source.child)',
            routines=('ROUTINE begin_value:INTEGER BEGIN visits=1 RETURN 1 END begin_value '
                      'ROUTINE work(v:child_t) BEGIN '
                      'FOR source.count=begin_value() TO 2 DO v.value=7 ENDFOR END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
            p.run()
        self.assertEqual((p.snapshot()['VISITS'], count(p)), (0, 17))

    def test_separate_record_argument_with_nested_shared_storage_is_rejected(self):
        p, _ = build(
            'work(box)',
            decl=DECL+' box:box_t', prefix=PREFIX+' TYPE box_t=STRUCTURE detail:child_t ENDSTRUCTURE',
            routines=('ROUTINE work(v:box_t) BEGIN '
                      'FOR source.count=1 TO 2 DO v.detail.value=7 ENDFOR END work'),
        )
        # Model a host-supplied record wrapper sharing one of this PATH's children.
        raw(p, 'BOX').values['DETAIL'] = raw(p).data.values['CHILD']
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
            p.run()
        self.assertEqual(count(p), 17)

    def test_scalar_axis_output_alias_inside_path_is_rejected(self):
        p, _ = build(
            'work(source.joints[2])',
            prefix=PREFIX.replace('child:child_t ENDSTRUCTURE', 'child:child_t joints:JOINTPOS2 ENDSTRUCTURE'),
            routines=('ROUTINE work(v:REAL) BEGIN '
                      'FOR source.count=1 TO 2 DO v=7.0 ENDFOR END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
            p.run()
        self.assertEqual(count(p), 17)

    def test_separate_joint_argument_sharing_path_axes_is_rejected(self):
        p, _ = build(
            'work(axes)',
            decl=DECL+' axes:JOINTPOS2',
            prefix=PREFIX.replace('child:child_t ENDSTRUCTURE', 'child:child_t joints:JOINTPOS2 ENDSTRUCTURE'),
            routines=('ROUTINE work(v:JOINTPOS2) BEGIN '
                      'FOR source.count=1 TO 2 DO v[1]=7.0 ENDFOR END work'),
        )
        raw(p, 'AXES').values = raw(p).data.values['JOINTS'].values
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
            p.run()
        self.assertEqual(count(p), 17)

    def test_disjoint_queue_and_backing_formals_remain_live_across_pause(self):
        p, translation = build(
            'INIT_QUEUE(queue) APPEND_QUEUE(9,queue,entries,result,status) work(queue,entries)',
            decl=DECL+' queue:QUEUE_TYPE entries:ARRAY[4] OF INTEGER',
            routines=('ROUTINE work(q:QUEUE_TYPE; backing:ARRAY[*] OF INTEGER) BEGIN '
                      'FOR source.count=1 TO 3 DO APPEND_QUEUE(source.count,q,backing,result,status) '
                      'IF source.count=1 THEN PAUSE ENDIF ENDFOR END work'),
            cooperative=True,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual(p.snapshot()['ENTRIES'], [9, 1, 0, 0])
        p.resume()
        values = p.snapshot()
        self.assertEqual(values['QUEUE']['entries'], [[1, 9], [2, 1], [3, 2], [4, 3]])
        self.assertEqual(values['ENTRIES'], [9, 1, 2, 3])
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)
        self.assertEqual(translation.report['reference_for_counters'][0]['disjoint_writable_formals'],
                         ['BACKING', 'Q'])

    def test_open_queue_bank_preserves_private_and_borrowed_row_arguments(self):
        p, _ = build(
            "total=0 work(queues[1]) work(BYNAME('','QUEUES[2]',result))",
            decl=DECL+' queues:ARRAY[2,3] OF QUEUE_TYPE',
            routines=('ROUTINE work(q:ARRAY[*] OF QUEUE_TYPE) BEGIN '
                      'FOR source.count=1 TO 3 DO INIT_QUEUE(q[source.count]) '
                      'total=total+1 ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual(values['TOTAL'], 6)
        self.assertEqual([[cell['initialized'] for cell in row] for row in values['QUEUES']],
                         [[False, False, False], [True, True, True]])

    def test_file_read_into_disjoint_queue_keeps_backing_values(self):
        p, _ = build(
            'INIT_QUEUE(queue) APPEND_QUEUE(9,queue,entries,result,status) work(queue)',
            decl=DECL+' queue:QUEUE_TYPE entries:ARRAY[2] OF INTEGER stream:FILE',
            context=rt.ExecutionContext(files=rt.MemoryFiles({'input': b' 12 34'})),
            routines=("ROUTINE work(q:QUEUE_TYPE) BEGIN OPEN FILE stream('RO','input') "
                      "FOR source.count=1 TO 2 DO READ stream(q::3) ENDFOR "
                      "CLOSE FILE stream END work"),
        )
        values = p.run()
        self.assertEqual(values['QUEUE']['entries'], [[1, 34]])
        self.assertEqual(values['ENTRIES'], [9, 0])
        self.assertIsNone(raw(p, 'QUEUE').buffer)
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)

    def test_queue_already_backed_by_a_path_array_field_rejects_before_bound(self):
        p, _ = build(
            'INIT_QUEUE(queue) APPEND_QUEUE(9,queue,source.values,result,status) work(queue)',
            decl=DECL+' queue:QUEUE_TYPE',
            routines=('ROUTINE begin_value:INTEGER BEGIN visits=1 RETURN 1 END begin_value '
                      'ROUTINE work(q:QUEUE_TYPE) BEGIN FOR source.count=begin_value() TO 2 DO '
                      'INIT_QUEUE(q) ENDFOR END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter Q'):
            p.run()
        values = p.snapshot()
        self.assertEqual((values['VISITS'], count(p), values['SOURCE']['data']['VALUES']), (0, 17, [9, 0]))
        self.assertEqual(values['QUEUE']['entries'], [[1, 9]])

    def test_queue_bank_cell_backed_by_a_path_array_row_rejects(self):
        p, _ = build(
            'INIT_QUEUE(queues[2]) APPEND_QUEUE(9,queues[2],source.values[2],result,status) work(queues)',
            decl=DECL+' queues:ARRAY[2] OF QUEUE_TYPE',
            prefix=PREFIX.replace('values:ARRAY[2]OF INTEGER', 'values:ARRAY[2,2]OF INTEGER'),
            routines=('ROUTINE work(q:ARRAY[*] OF QUEUE_TYPE) BEGIN '
                      'FOR source.count=1 TO 2 DO INIT_QUEUE(q[source.count]) ENDFOR END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter Q'):
            p.run()
        values = p.snapshot()
        self.assertFalse(values['QUEUES'][0]['initialized'])
        self.assertEqual(values['QUEUES'][1]['entries'], [[1, 9]])
        self.assertEqual((count(p), values['SOURCE']['data']['VALUES'][1]), (17, [9, 0]))

    def test_unbound_queue_cannot_borrow_protected_backing_through_a_formal(self):
        p, _ = build(
            'INIT_QUEUE(queue) work(queue,source.values)',
            decl=DECL+' queue:QUEUE_TYPE',
            routines=('ROUTINE work(q:QUEUE_TYPE; backing:ARRAY[*] OF INTEGER) BEGIN '
                      'FOR source.count=1 TO 2 DO APPEND_QUEUE(source.count,q,backing,result,status) '
                      'ENDFOR END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter BACKING'):
            p.run()
        self.assertEqual((count(p), p.snapshot()['QUEUE']['entries']), (17, []))

    def test_queue_and_path_sharing_empty_entries_storage_reject(self):
        p, _ = build(
            'work(queue)',
            decl=DECL+' queue:QUEUE_TYPE entries:ARRAY[4] OF INTEGER',
            routines=('ROUTINE work(q:QUEUE_TYPE) BEGIN '
                      'FOR source.count=1 TO 2 DO APPEND_QUEUE(source.count,q,entries,result,status) '
                      'ENDFOR END work'),
        )
        queue = raw(p, 'QUEUE')
        queue.initialized = True
        queue.entries = raw(p).nodes
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter Q'):
            p.run()
        self.assertEqual((count(p), raw(p).nodes), (17, []))

    def test_disjoint_file_row_can_write_through_forwarded_descriptor(self):
        files = rt.MemoryFiles()
        p, translated = build(
            "OPEN FILE items[2,1]('WO','out') work(items[2]) CLOSE FILE items[2,1]",
            decl=DECL+' items:ARRAY[2,2] OF FILE',
            routines=('ROUTINE emit(v:FILE; value:INTEGER) BEGIN WRITE v(value) END emit '
                      'ROUTINE work(out:ARRAY[*] OF FILE) BEGIN '
                      'FOR source.count=1 TO 2 DO emit(out[1],source.count) ENDFOR END work'),
            context=rt.ExecutionContext(files=files),
        )
        selected = raw(p, 'ITEMS').values[2]
        values = p.run()
        self.assertEqual(files.snapshot(), {'out': b' 1 2'})
        self.assertEqual(values['SOURCE']['data']['COUNT'], U)
        self.assertIs(raw(p, 'ITEMS').values[2], selected)
        self.assertIsNone(raw(p, 'ITEMS').values[0].name)
        row, = translated.report['reference_for_counters']
        self.assertEqual(row['disjoint_writable_formals'], ['OUT'])
        self.assertEqual(translated.report['routine_effects']['EMIT']['potential_parameter_writes'], ['V'])

    def test_malformed_writable_file_bank_fails_before_either_bound(self):
        files = rt.MemoryFiles()
        p, _ = build(
            'work(items)',
            decl=DECL+' items:ARRAY[2] OF FILE',
            routines=('ROUTINE start_value:INTEGER BEGIN visits=1 RETURN 1 END start_value '
                      'ROUTINE work(out:ARRAY[*] OF FILE) BEGIN '
                      "FOR source.count=start_value() TO 2 DO OPEN FILE out[1]('WO','out') "
                      'CLOSE FILE out[1] ENDFOR END work'),
            context=rt.ExecutionContext(files=files),
        )
        descriptors = raw(p, 'ITEMS').values
        descriptors[1] = descriptors[0]
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'cells must own distinct resources'):
            p.run()
        self.assertEqual((count(p), p.snapshot()['VISITS'], files.snapshot()), (17, 0, {}))

    def test_disjoint_body_timer_retains_its_claim_across_pause(self):
        routines = ('ROUTINE work(v:INTEGER) BEGIN '
                    'FOR source.count=1 TO 1 DO CONNECT TIMER TO v PAUSE '
                    'DISCONNECT TIMER v ENDFOR END work')
        for action in ('resume', 'stop', 'alias'):
            with self.subTest(action=action):
                clock = {'us': 0}
                actual = 'source.other' if action == 'alias' else 'result'
                p, translated = build(f'work({actual})', routines=routines, cooperative=True,
                                      clock_us=lambda: clock['us'])
                claims = p._state.execution._timer_claims
                row, = translated.report['reference_for_counters']
                self.assertEqual(row['disjoint_writable_formals'], ['V'])
                if action == 'alias':
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
                        p.run()
                    self.assertEqual((count(p), p.snapshot()['SOURCE']['data']['OTHER']), (17, 9))
                else:
                    with self.assertRaises(rt.KarelPause):
                        p.run()
                    self.assertEqual((count(p), p.snapshot()['RESULT'], len(claims)), (1, 0, 1))
                    clock['us'] = 7000
                    if action == 'resume':
                        p.resume()
                    else:
                        p.stop()
                    elapsed = 7 if action == 'resume' else 0
                    self.assertEqual((count(p), p.snapshot()['RESULT']), (rt.UNINITIALIZED, elapsed))
                self.assertEqual(claims, {})

    def test_bounds_can_write_a_disjoint_parameter_in_source_order(self):
        p, translated = build(
            'total=0 work(result)',
            routines=('ROUTINE first_value(out:INTEGER):INTEGER BEGIN out=4 RETURN 1 END first_value '
                      'ROUTINE last_value(out:INTEGER):INTEGER BEGIN '
                      'out=out*10+source.count RETURN 3 END last_value '
                      'ROUTINE work(v:INTEGER) BEGIN '
                      'FOR source.count=first_value(v) TO last_value(v) DO '
                      'total=total+source.count ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual((values['RESULT'], values['TOTAL'], values['SOURCE']['data']['COUNT']), (41, 6, U))
        self.assertIn('FOR bounds with checked disjoint outputs', translated.report['features'])
        self.assertEqual(translated.report['reference_for_counters'][0]['disjoint_writable_formals'], ['V'])

    def test_final_bound_parameter_alias_stops_before_initial_bound_effects(self):
        p, _ = build(
            'result=0 work(result,source.other)',
            routines=('ROUTINE first_value(n:INTEGER):INTEGER BEGIN n=4 RETURN 1 END first_value '
                      'ROUTINE finish(n:INTEGER):INTEGER BEGIN n=7 RETURN 2 END finish '
                      'ROUTINE work(start_out:INTEGER; finish_out:INTEGER) BEGIN '
                      'FOR source.count=first_value(start_out) TO finish(finish_out) DO ENDFOR END work'),
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter FINISH_OUT'):
            p.run()
        values = p.snapshot()
        self.assertEqual((values['RESULT'], values['SOURCE']['data']['COUNT'],
                          values['SOURCE']['data']['OTHER']), (0, 17, 9))

    def test_disjoint_path_output_from_nested_bound_keeps_the_protected_path(self):
        p, _ = build(
            'work(other)',
            routines=('ROUTINE append_value(path_out:route_t):INTEGER BEGIN '
                      'APPEND_NODE(path_out,status) path_out[1].count=93 RETURN 2 END append_value '
                      'ROUTINE plan(path_out:route_t):INTEGER BEGIN RETURN append_value(path_out) END plan '
                      'ROUTINE work(out:route_t) BEGIN '
                      'FOR source.count=1 TO plan(out) DO total=source.count ENDFOR END work'),
        )
        values = p.run()
        self.assertEqual(values['OTHER']['nodes'][0]['COUNT'], 93)
        self.assertEqual(values['SOURCE']['nodes'], [])
        self.assertEqual((values['TOTAL'], values['SOURCE']['data']['COUNT']), (2, U))

    def test_queue_bound_output_checks_its_existing_backing_array(self):
        for backing, aliases in (('entries', False), ('source.values', True)):
            with self.subTest(backing=backing):
                p, _ = build(
                    'INIT_QUEUE(queue) APPEND_QUEUE(9,queue,'+backing+',result,status) work(queue)',
                    decl=DECL+' queue:QUEUE_TYPE entries:ARRAY[2] OF INTEGER',
                    routines=('ROUTINE prepare_queue(q:QUEUE_TYPE):INTEGER BEGIN INIT_QUEUE(q) '
                              'RETURN 2 END prepare_queue ROUTINE work(v:QUEUE_TYPE) BEGIN '
                              'FOR source.count=1 TO prepare_queue(v) DO ENDFOR END work'),
                )
                if aliases:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
                        p.run()
                    values = p.snapshot()
                    self.assertEqual((values['SOURCE']['data']['COUNT'], values['QUEUE']['entries']),
                                     (17, [[1, 9]]))
                else:
                    values = p.run()
                    self.assertEqual((values['SOURCE']['data']['COUNT'], values['QUEUE']['entries']), (U, []))
                    self.assertEqual(values['ENTRIES'], [9, 0])

    def test_selector_checks_both_output_kinds_before_mutating_owned_path(self):
        routines = ('ROUTINE pick(v:INTEGER):INTEGER BEGIN v=7 visits=visits+1 RETURN 1 END pick '
                    'ROUTINE work(v:INTEGER) BEGIN FOR bank[pick(v)].count=1 TO 2 DO '
                    'total=total+bank[1].count ENDFOR END work')
        for argument in ('result', 'bank[2].other'):
            with self.subTest(argument=argument):
                p, translated = build(f'bank[1].count=17 bank[2].other=9 total=0 result=0 work({argument})',
                                      routines=routines)
                row, = translated.report['reference_for_counters']
                self.assertEqual(row['selector_writable_formals'], ['V'])
                self.assertEqual(row['selector_writable_globals'], ['VISITS'])
                if argument == 'result':
                    values = p.run()
                    self.assertEqual((values['RESULT'], values['VISITS'], values['TOTAL']), (7, 1, 3))
                    self.assertEqual(values['BANK'][0]['data']['COUNT'], U)
                else:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter V'):
                        p.run()
                    values = p.snapshot()
                    self.assertEqual((values['RESULT'], values['VISITS'], values['TOTAL']), (0, 0, 0))
                    self.assertEqual(values['BANK'][0]['data']['COUNT'], 17)
                self.assertEqual(values['BANK'][1]['data']['OTHER'], 9)

    def test_bound_alias_is_checked_after_disjoint_selector_and_before_initial_value(self):
        p, _ = build('bank[1].count=17 bank[2].other=9 work(result,bank[2].other)', routines=(
            'ROUTINE pick(v:INTEGER):INTEGER BEGIN v=7 RETURN 1 END pick '
            'ROUTINE first_value:INTEGER BEGIN visits=visits+1 RETURN 1 END first_value '
            'ROUTINE last_value(v:INTEGER):INTEGER BEGIN v=4 RETURN 2 END last_value '
            'ROUTINE work(selected:INTEGER; bound:INTEGER) BEGIN '
            'FOR bank[pick(selected)].count=first_value() TO last_value(bound) DO ENDFOR END work'
        ))
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps writable parameter BOUND'):
            p.run()
        values = p.snapshot()
        self.assertEqual((values['RESULT'], values['VISITS']), (7, 0))
        self.assertEqual((values['BANK'][0]['data']['COUNT'], values['BANK'][1]['data']['OTHER']), (17, 9))

    def test_parameter_writes_that_can_run_during_the_loop_are_rejected(self):
        cases = (
            ('', 'CONDITION[1]: WHEN EVENT[1] DO v=7 ENDCONDITION'),
            ('', 'CONDITION[1]: WHEN EVENT[1] DO CONNECT TIMER TO v ENDCONDITION'),
            ('', 'MOVE AWAY 1 NOWAIT, WHEN TRUE DO v=7 ENDMOVE'),
            ('ROUTINE register_write(n:INTEGER) BEGIN '
             'CONDITION[1]: WHEN EVENT[1] DO n=7 ENDCONDITION END register_write '
             'ROUTINE relay(m:INTEGER) BEGIN register_write(m) END relay ', 'relay(v)'),
            ('ROUTINE opaque(n:INTEGER) FROM LIB ', 'opaque(v)'),
        )
        for prefix, setup in cases:
            with self.subTest(setup=setup):
                with self.assertRaises(TranslationError) as error:
                    build('work(total)', routines=(
                        prefix+'ROUTINE work(v:INTEGER) BEGIN '
                        +setup+' FOR source.count=1 TO 2 DO ENDFOR END work'
                    ))
                self.assertEqual(error.exception.code, 'E_FOR_COUNTER')
                self.assertIn('may alias writable parameters: V', str(error.exception))

    def test_output_effect_is_still_visible_to_an_enclosing_counter(self):
        self.assertEqual(reject(
            'FOR other.count=1 TO 2 DO work(other.other) ENDFOR',
            routines=('ROUTINE work(v:INTEGER) BEGIN '
                      'FOR source.count=1 TO 3 DO ENDFOR v=42 END work'),
        ), 'E_FOR_COUNTER')

    def test_retained_alias_still_blocks_owned_root_with_read_only_parameters(self):
        self.assertEqual(reject('retain(source.other) work(2)', routines=(
            'ROUTINE retain(n:INTEGER) BEGIN CONDITION[1]: WHEN EVENT[1] DO n=7 ENDCONDITION END retain '
            'ROUTINE work(last:INTEGER) BEGIN FOR source.count=1 TO last DO ENDFOR END work'
        )), 'E_FOR_COUNTER')

    def test_unknown_external_effects_still_block_owned_root_with_read_only_parameters(self):
        self.assertEqual(reject('work(2)', routines=(
            'ROUTINE unknown FROM LIB ROUTINE work(last:INTEGER) BEGIN '
            'FOR source.count=1 TO last DO unknown ENDFOR END work'
        )), 'E_FOR_COUNTER')

    def test_linked_routine_can_count_its_own_global_path_with_read_only_parameter(self):
        sources = {
            'main': 'PROGRAM MAIN VAR result:INTEGER ROUTINE count_to(last:INTEGER):INTEGER FROM LIB '
                    'BEGIN result=count_to(3) END MAIN',
            'lib': f'PROGRAM LIB {PREFIX} VAR source:route_t total:INTEGER '
                   'ROUTINE count_to(last:INTEGER):INTEGER BEGIN total=0 '
                   'FOR source.count=1 TO last DO total=total+source.count ENDFOR RETURN total '
                   'END count_to BEGIN END LIB',
        }
        project = translate_project(sources).instantiate()
        result = project.run('MAIN')
        self.assertEqual(result['MAIN']['values']['RESULT'], 6)
        self.assertEqual(result['LIB']['values']['SOURCE']['data']['COUNT'], U)


class PathForTimerLifetimeTests(unittest.TestCase):
    def test_same_frame_can_connect_and_disconnect_the_counter_alias_outside_for(self):
        p, _ = build(
            'work(source.count)',
            routines=('ROUTINE work(v:INTEGER) BEGIN '
                      'CONNECT TIMER TO v DISCONNECT TIMER v total=0 '
                      'FOR source.count=1 TO 3 DO total=total+v ENDFOR '
                      'flag=UNINIT(v) CONNECT TIMER TO v v=total DISCONNECT TIMER v END work'),
            clock_us=lambda: 0,
        )
        values = p.run()
        self.assertEqual((values['FLAG'], values['TOTAL'], values['SOURCE']['data']['COUNT']), (True, 6, 6))
        self.assertEqual(p._state.execution._timer_claims, {})

    def test_conditional_disconnect_checks_the_actual_path_before_the_bound(self):
        routines = ('ROUTINE begin_value:INTEGER BEGIN visits=1 RETURN 1 END begin_value '
                    'ROUTINE work(v:INTEGER) BEGIN CONNECT TIMER TO v '
                    'IF flag THEN DISCONNECT TIMER v ENDIF '
                    'FOR source.count=begin_value() TO 2 DO ENDFOR END work')
        for disconnect in (True, False):
            with self.subTest(disconnect=disconnect):
                p, _ = build(f'flag={str(disconnect).upper()} work(source.other)',
                             routines=routines, clock_us=lambda: 0)
                if disconnect:
                    values = p.run()
                    self.assertEqual((values['VISITS'], values['SOURCE']['data']['COUNT']), (1, U))
                else:
                    with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps a connected timer'):
                        p.run()
                    values = p.snapshot()
                    self.assertEqual((values['VISITS'], values['SOURCE']['data']['COUNT']), (0, 17))
                self.assertEqual(p._state.execution._timer_claims, {})

    def test_resumed_routine_can_disconnect_before_entering_its_for(self):
        p, _ = build(
            'work(source.count)',
            routines=('ROUTINE work(v:INTEGER) BEGIN CONNECT TIMER TO v PAUSE '
                      'DISCONNECT TIMER v total=0 '
                      'FOR source.count=1 TO 3 DO total=total+v ENDFOR END work'),
            cooperative=True,
            clock_us=lambda: 0,
        )
        with self.assertRaises(rt.KarelPause):
            p.run()
        self.assertEqual(len(p._state.execution._timer_claims), 1)
        p.resume()
        values = p.snapshot()
        self.assertEqual((values['TOTAL'], values['SOURCE']['data']['COUNT']), (6, U))
        self.assertEqual(p._state.execution._timer_claims, {})

    def test_same_frame_can_keep_a_timer_on_independent_storage(self):
        p, _ = build(
            'work(other.count)',
            routines=('ROUTINE work(v:INTEGER) BEGIN CONNECT TIMER TO v total=0 '
                      'FOR source.count=1 TO 3 DO total=total+source.count ENDFOR '
                      'DISCONNECT TIMER v END work'),
            clock_us=lambda: 0,
        )
        values = p.run()
        self.assertEqual((values['TOTAL'], values['SOURCE']['data']['COUNT']), (6, U))
        self.assertEqual(values['OTHER']['data']['COUNT'], 88)
        self.assertEqual(p._state.execution._timer_claims, {})

    def test_returned_helper_timer_can_use_a_parameter_aliasing_the_counter(self):
        p, _ = build(
            'work(source.count)',
            routines=('ROUTINE sample(n:INTEGER) BEGIN CONNECT TIMER TO n END sample '
                      'ROUTINE relay(n:INTEGER) BEGIN sample(n) END relay '
                      'ROUTINE work(v:INTEGER) BEGIN relay(v) total=0 '
                      'FOR source.count=1 TO 3 DO total=total+v ENDFOR v=total END work'),
            clock_us=lambda: 0,
        )
        values = p.run()
        self.assertEqual((values['TOTAL'], values['SOURCE']['data']['COUNT']), (6, 6))
        self.assertEqual(p._state.execution._timer_claims, {})

    def test_live_caller_timer_on_a_sibling_field_blocks_for_before_the_bound(self):
        p, _ = build(
            'with_timer(source.other)',
            routines=('ROUTINE begin_value:INTEGER BEGIN visits=1 RETURN 1 END begin_value '
                      'ROUTINE iterate(last:INTEGER) BEGIN '
                      'FOR source.count=begin_value() TO last DO ENDFOR END iterate '
                      'ROUTINE with_timer(v:INTEGER) BEGIN CONNECT TIMER TO v iterate(3) END with_timer'),
            clock_us=lambda: 0,
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps a connected timer'):
            p.run()
        values = p.snapshot()
        self.assertEqual((values['VISITS'], values['SOURCE']['data']['COUNT']), (0, 17))
        self.assertEqual(p._state.execution._timer_claims, {})

    def test_live_timer_on_an_unrelated_path_does_not_block_the_loop(self):
        p, _ = build(
            'with_timer(other.count)',
            routines=('ROUTINE iterate(last:INTEGER) BEGIN total=0 '
                      'FOR source.count=1 TO last DO total=total+source.count ENDFOR END iterate '
                      'ROUTINE with_timer(v:INTEGER) BEGIN CONNECT TIMER TO v iterate(3) END with_timer'),
            clock_us=lambda: 0,
        )
        values = p.run()
        self.assertEqual((values['TOTAL'], values['OTHER']['data']['COUNT']), (6, 88))
        self.assertEqual(p._state.execution._timer_claims, {})

    def test_live_timer_on_another_cell_of_the_same_path_array_blocks_for(self):
        p, _ = build(
            'APPEND_NODE(bank[1],status) with_timer(bank[2].other)',
            routines=('ROUTINE iterate(last:INTEGER) BEGIN '
                      'FOR bank[1,1].small=1 TO last DO ENDFOR END iterate '
                      'ROUTINE with_timer(v:INTEGER) BEGIN CONNECT TIMER TO v iterate(3) END with_timer'),
            clock_us=lambda: 0,
        )
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps a connected timer'):
            p.run()
        self.assertEqual(p.snapshot()['BANK'][0]['nodes'][0]['SMALL'], B)
        self.assertEqual(p._state.execution._timer_claims, {})

    def test_foreign_linked_frame_alias_uses_the_same_context_claims(self):
        sources = {
            'main': f'PROGRAM MAIN {PREFIX} VAR source FROM LIB:route_t '
                    'ROUTINE iterate(last:INTEGER) FROM LIB '
                    'ROUTINE with_timer(v:INTEGER) BEGIN CONNECT TIMER TO v iterate(3) END with_timer '
                    'BEGIN with_timer(source.other) END MAIN',
            'lib': f'PROGRAM LIB {PREFIX} VAR source:route_t '
                   'ROUTINE iterate(last:INTEGER) BEGIN '
                   'FOR source.count=1 TO last DO ENDFOR END iterate BEGIN END LIB',
        }
        project = translate_project(sources).instantiate()
        with self.assertRaisesRegex(rt.KarelRuntimeError, 'PATH FOR root overlaps a connected timer'):
            project.run('MAIN')
        self.assertEqual(project.context._timer_claims, {})


class PathForRetainedAliasTests(unittest.TestCase):
    RETAIN='ROUTINE retain(v:route_t) BEGIN CONDITION[1]: WHEN EVENT[1] DO v.other=42 ENDCONDITION END retain'
    def test_retained_writable_root_alias_rejects(self):self.assertEqual(reject('retain(source) FOR source.count=1 TO 2 DO ENDFOR',routines=self.RETAIN),'E_FOR_COUNTER')
    def test_retained_writable_scalar_alias_rejects(self):self.assertEqual(reject('retain(source.other) FOR source.count=1 TO 2 DO ENDFOR',routines='ROUTINE retain(v:INTEGER) BEGIN CONDITION[1]: WHEN EVENT[1] DO v=42 ENDCONDITION END retain'),'E_FOR_COUNTER')
    def test_transitive_retained_alias_rejects(self):self.assertEqual(reject('relay(source) FOR source.count=1 TO 2 DO ENDFOR',routines=self.RETAIN+' ROUTINE relay(v:route_t) BEGIN retain(v) END relay'),'E_FOR_COUNTER')
    def test_unknown_retained_byname_alias_rejects(self):self.assertEqual(reject("retain(BYNAME('','SOURCE',status)) FOR source.count=1 TO 2 DO ENDFOR",routines=self.RETAIN),'E_FOR_COUNTER')
    def test_retained_writable_formal_rejects_fresh_local_root(self):self.assertEqual(reject('work',routines=self.RETAIN+' ROUTINE work VAR local_path:route_t BEGIN retain(local_path) FOR local_path.count=1 TO 2 DO ENDFOR END work'),'E_FOR_COUNTER')
    def test_readonly_retained_scalar_alias_is_allowed(self):
        routine='ROUTINE retain(v:INTEGER) BEGIN CONDITION[1]: WHEN EVENT[1] DO result=v ENDCONDITION END retain'
        p,_=build('retain(source.other) total=0 FOR source.count=1 TO 2 DO total=total+source.count ENDFOR ENABLE CONDITION[1] SIGNAL EVENT[1]',routines=routine);v=p.run();self.assertEqual((v['TOTAL'],v['RESULT']),(3,9))
    def test_readonly_retained_path_alias_is_allowed(self):
        routine='ROUTINE retain(v:route_t) BEGIN CONDITION[1]: WHEN EVENT[1] DO result=v.other ENDCONDITION END retain'
        p,_=build('retain(source) total=0 FOR source.count=1 TO 2 DO total=total+source.count ENDFOR ENABLE CONDITION[1] SIGNAL EVENT[1]',routines=routine);v=p.run();self.assertEqual((v['TOTAL'],v['RESULT']),(3,9))
    def test_grouped_retained_path_is_private(self):
        p,_=build('retain((source)) total=0 FOR source.count=1 TO 2 DO total=total+source.count ENDFOR ENABLE CONDITION[1] SIGNAL EVENT[1]',routines=self.RETAIN);v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['OTHER']),(3,9))
    def test_promoted_retained_scalar_is_private(self):
        routine='ROUTINE retain(v:REAL) BEGIN CONDITION[1]: WHEN EVENT[1] DO v=42 ENDCONDITION END retain'
        p,_=build('source.small=1 retain(source.small) total=0 FOR source.count=1 TO 2 DO total=total+source.count ENDFOR ENABLE CONDITION[1] SIGNAL EVENT[1]',routines=routine);v=p.run();self.assertEqual((v['TOTAL'],v['SOURCE']['data']['SMALL']),(3,1))
    def test_frame_scoped_timer_does_not_leave_a_retained_alias(self):
        routine='ROUTINE work(v:route_t) BEGIN CONNECT TIMER TO v.other END work'
        p,_=build('work(source) total=0 FOR source.count=1 TO 2 DO total=total+source.count ENDFOR',routines=routine,clock_us=lambda:0);self.assertEqual(p.run()['TOTAL'],3);self.assertEqual(p._state._timers,{})
    def test_unknown_byname_does_not_claim_fresh_local_storage(self):
        routine=self.RETAIN+' ROUTINE work VAR local_path:route_t BEGIN total=0 FOR local_path.count=1 TO 2 DO total=total+local_path.count ENDFOR END work'
        p,_=build("retain(BYNAME('','SOURCE',status)) work",routines=routine);self.assertEqual(p.run()['TOTAL'],3)

class PathForValidationTests(unittest.TestCase):
    def test_bad_root_data_rejects_before_initial_effect(self):
        p,_=build('FOR source.count=start_value() TO 2 DO ENDFOR',seed=False,routines='ROUTINE start_value:INTEGER BEGIN visits=1 RETURN 1 END start_value');raw(p).data.values['COUNT']=17;raw(p).data.values['OTHER']='bad';p._state.values['VISITS']=0
        with self.assertRaises(rt.KarelRuntimeError):p.run()
        self.assertEqual((count(p),p.snapshot()['VISITS']),(17,0))
    def test_shared_owned_node_cells_reject(self):
        p,_=build('FOR source.count=1 TO 2 DO ENDFOR',seed=False);raw(p).append();raw(p).nodes*=2
        with self.assertRaises(rt.KarelRuntimeError):p.run()
    def test_shared_bank_path_cells_reject(self):
        p,_=build('FOR bank[1].count=1 TO 2 DO ENDFOR',seed=False);raw(p,'BANK').values[1]=raw(p,'BANK').values[0]
        with self.assertRaises(rt.KarelRuntimeError):p.run()
    def test_snapshot_budget_is_retained(self):
        p,_=build('FOR source.count=1 TO 2 DO ENDFOR',seed=False);raw(p).append();raw(p).nodes=[deepcopy(node(p)) for _ in range(5000)]
        with self.assertRaisesRegex(rt.KarelRuntimeError,'32767'):p.run()
    def test_root_schema_substitution_rejects(self):
        p,_=build('FOR source.count=1 TO 2 DO ENDFOR',seed=False);raw(p).spec=('PATH',None,None)
        with self.assertRaises(rt.KarelRuntimeError):p.run()
    def test_helper_rejects_unrelated_scalar(self):
        p,_=build('',seed=False);root=p._state.reference('SOURCE');target=p._state.reference('TOTAL')
        with rt._numeric_scope('pythonic'),self.assertRaises(rt.KarelRuntimeError):rt.path_for_reference(root,root.spec,target)
    def test_helper_rejects_forged_leaf_domain(self):
        p,_=build('',seed=False);root=p._state.reference('SOURCE');target=rt.Reference(('BYTE',),raw(p).data.values,'COUNT')
        with rt._numeric_scope('pythonic'),self.assertRaises(rt.KarelRuntimeError):rt.path_for_reference(root,root.spec,target)
    def test_helper_does_not_treat_descriptor_as_scalar(self):
        p,_=build('',seed=False);root=p._state.reference('SOURCE');target=rt.Reference(('INTEGER',),p._state.values,'SOURCE')
        with rt._numeric_scope('pythonic'),self.assertRaises(rt.KarelRuntimeError):rt.path_for_reference(root,root.spec,target)
    def test_readonly_scalar_reference_rejects(self):
        p,_=build('',seed=False);root=p._state.reference('SOURCE');target=rt.ReadOnlyFieldReference(('INTEGER',),raw(p).data.values,'COUNT')
        with rt._numeric_scope('pythonic'),self.assertRaises(rt.KarelRuntimeError):rt.path_for_reference(root,root.spec,target)
    def test_legacy_runtime_scope_rejects(self):
        p,_=build('',seed=False);root=p._state.reference('SOURCE');target=rt.Reference(('INTEGER',),raw(p).data.values,'COUNT')
        with rt._numeric_scope('strict'),self.assertRaises(rt.KarelRuntimeError):rt.path_for_reference(root,root.spec,target)
    def test_policy_records_alias_and_bound_guards(self):
        _,r=build('FOR source.count=1 TO 2 DO ENDFOR');policy=r.report['path_for_policy'];self.assertIn('retained writable',policy['proof']);self.assertIn('32767',policy['bounds']);self.assertFalse(policy['controller_validated'])

class StablePathNodeUsingTests(unittest.TestCase):
    def test_delete_selected_node_does_not_retarget_using(self):
        p,_=build('APPEND_NODE(source,status) APPEND_NODE(source,status) source[1].count=11 source[2].count=22 USING source[1] DO DELETE_NODE(source,1,status) count=42 result=count ENDUSING');v=p.run();self.assertEqual((v['RESULT'],v['SOURCE']['nodes'][0]['COUNT']),(42,22))
    def test_deleting_an_earlier_node_keeps_selected_node(self):
        p,_=build('APPEND_NODE(source,status) APPEND_NODE(source,status) source[2].count=22 USING source[2] DO DELETE_NODE(source,1,status) result=count ENDUSING');self.assertEqual(p.run()['RESULT'],22)
    def test_whole_path_copy_detaches_old_selected_node(self):
        p,_=build('APPEND_NODE(source,status) APPEND_NODE(other,status) source[1].count=11 other[1].count=22 USING source[1] DO source=copy_other() result=count ENDUSING',routines='ROUTINE copy_other:route_t BEGIN RETURN other END copy_other');v=p.run();self.assertEqual((v['RESULT'],v['SOURCE']['nodes'][0]['COUNT']),(11,22))
    def test_bank_combined_node_selector_is_stable(self):
        p,_=build('APPEND_NODE(bank[2],status) bank[2][1].count=17 USING bank[2,1] DO DELETE_NODE(bank[2],1,status) result=count ENDUSING');self.assertEqual(p.run()['RESULT'],17)
    def test_retained_handler_keeps_deleted_node(self):
        p,_=build('APPEND_NODE(source,status) source[1].count=17 USING source[1] DO CONDITION[1]: WHEN EVENT[1] DO count=42 result=count ENDCONDITION ENDUSING DELETE_NODE(source,1,status) ENABLE CONDITION[1] SIGNAL EVENT[1]');v=p.run();self.assertEqual((v['RESULT'],v['SOURCE']['nodes']),(42,[]))
    def test_pause_keeps_old_node_after_host_removal(self):
        p,_=build('APPEND_NODE(source,status) source[1].count=17 USING source[1] DO PAUSE result=count ENDUSING')
        with self.assertRaises(rt.KarelPause):p.run()
        raw(p).nodes.clear();p.resume();self.assertEqual(p.snapshot()['RESULT'],17)
    def test_detached_counter_at_entry_cannot_claim_current_root(self):
        p,_=build('APPEND_NODE(source,status) USING source[1] DO DELETE_NODE(source,1,status) FOR count=1 TO 2 DO ENDFOR ENDUSING')
        with self.assertRaisesRegex(rt.KarelRuntimeError,'current owned root'):p.run()
    def test_node_capture_metadata_is_explicit(self):
        _,r=build('APPEND_NODE(source,status) USING source[1] DO count=17 ENDUSING');self.assertTrue(r.report['using_scopes'][0]['selector_captures'][0]['path_node'])

class PathForLinkedTests(unittest.TestCase):
    def test_linked_routine_can_count_owned_global_path(self):
        sources={'main':'PROGRAM MAIN VAR result:INTEGER ROUTINE work:INTEGER FROM LIB BEGIN result=work() END MAIN','lib':f'PROGRAM LIB {PREFIX} VAR source:route_t total:INTEGER ROUTINE work:INTEGER BEGIN total=0 FOR source.count=1 TO 3 DO total=total+source.count ENDFOR RETURN total END work BEGIN END LIB'}
        project=translate_project(sources).instantiate();self.assertEqual(project.run('MAIN')['MAIN']['values']['RESULT'],6)
    def test_linked_routine_can_count_fresh_local_path_with_parameter(self):
        sources={'main':'PROGRAM MAIN VAR result:INTEGER ROUTINE work(last:INTEGER):INTEGER FROM LIB BEGIN result=work(3) END MAIN','lib':f'PROGRAM LIB {PREFIX} ROUTINE work(last:INTEGER):INTEGER VAR source:route_t total:INTEGER BEGIN total=0 FOR source.count=1 TO last DO total=total+source.count ENDFOR RETURN total END work BEGIN END LIB'}
        project=translate_project(sources).instantiate();self.assertEqual(project.run('MAIN')['MAIN']['values']['RESULT'],6)
    def test_local_counter_isolated_from_unreferenced_external_globals(self):
        calls=[];context=rt.ExecutionContext(externals={('LIB','OPAQUE'):lambda:calls.append(1)})
        p,_=build('work',context=context,routines='ROUTINE opaque FROM LIB ROUTINE work VAR source:route_t BEGIN FOR source.count=1 TO 2 DO opaque ENDFOR END work');p.run();self.assertEqual(calls,[1,1])

if __name__=='__main__':unittest.main()
