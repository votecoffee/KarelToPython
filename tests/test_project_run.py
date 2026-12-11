"""Trusted generated-module pins, typed linking and saved project replay."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from karel2py import runner, translate
from karel2py.project_input_discovery import discover_project_document
from karel2py.project_run import create_project_document, inspect_project_modules


ROOT = Path(__file__).resolve().parents[1]
MISSING = {'uninitialized': True}


class SavedProjectTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.document = self.folder / 'session.run.json'

    def module(self, program, body='', declarations='VAR n,s:INTEGER', routines='', *, cooperative=True):
        source = f'PROGRAM {program} {declarations} {routines} BEGIN {body} END {program}'
        path = self.folder / (program.lower() + '.py')
        path.write_bytes(translate(source, cooperative=cooperative).python_source.encode())
        return path

    def create(self, *modules, **options):
        return create_project_document(modules, self.document, entry='main', **options)

    def cli(self, module, *arguments):
        return subprocess.run([sys.executable, '-m', module, *map(str, arguments)], cwd=ROOT,
                              capture_output=True, text=True, timeout=60)

    def test_prepare_without_execution_and_replay_imports_with_fresh_context(self):
        main = self.module('MAIN', 'n=add(4) WRITE(n,CR)', declarations='VAR n FROM LIB:INTEGER',
                           routines='ROUTINE add(x:INTEGER):INTEGER FROM LIB')
        lib = self.module('LIB', routines='ROUTINE add(x:INTEGER):INTEGER BEGIN n=n+x RETURN n END add')
        context = {'variables': [{'program': 'LIB', 'path': 'N', 'type': 'INTEGER', 'value': 3}]}
        with patch('builtins.exec', side_effect=AssertionError('target executed during preparation')):
            prepared = self.create(main, lib, context=context)
        self.assertEqual(prepared['target']['modules'], [
            {'path': path.name, 'program': name, 'sha256': sha256(path.read_bytes()).hexdigest()}
            for path, name in ((main, 'MAIN'), (lib, 'LIB'))])
        self.assertIsNone(prepared['results'])
        for _ in range(2):
            document = runner.run_document(self.document)
            self.assertEqual(document['inputs']['context'], context)
            result = document['results']
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(result['programs']['MAIN']['values']['N'], 7)
            self.assertEqual(result['programs']['LIB']['values']['N'], 7)
            self.assertIn('7', result['text_output'])

    def test_linked_templates_distinguish_owners_and_support_selected_edits(self):
        main = self.module('MAIN', 's=n+read_n() copied=values',
                           'VAR n,s:INTEGER values,copied:ARRAY[2] OF INTEGER',
                           'ROUTINE read_n:INTEGER FROM LIB')
        lib = self.module('LIB', routines='ROUTINE read_n:INTEGER BEGIN RETURN n END read_n')
        context = {'variables': [dict(program='LIB', path='N', type='INTEGER', value=11)]}
        with patch('builtins.exec', side_effect=AssertionError('target executed during preparation')):
            created = self.create(lib, main, context=context, discover=True)
        template = created['inputs']['template']
        self.assertEqual(template['target'], created['target'])
        self.assertEqual(template['discovery']['target'], created['target'])
        self.assertEqual({(row['program'], row['path']): row['status'] for row in template['bindings']},
                         {('MAIN', 'N'): 'missing', ('MAIN', 'VALUES'): 'missing', ('LIB', 'N'): 'supplied'})
        self.assertEqual(context['variables'], [dict(program='LIB', path='N', type='INTEGER', value=11)])

        revision = self.document.read_bytes()
        for owner, value in [('MAIN', '4'), ('LIB', '3')]:
            _, revision = runner.save_input_value(
                self.document, ('variable', owner, 'N'), 'INTEGER', value, expected=revision)
        _, revision = runner.save_input_structure(
            self.document, ('variable', 'MAIN', 'VALUES'), [5, 6], expected=revision)
        with self.assertRaisesRegex(ValueError, 'no longer in the discovery report'):
            runner.save_input_value(self.document, ('variable', 'OTHER', 'N'), 'INTEGER', '9', expected=revision)
        self.assertEqual(self.document.read_bytes(), revision)
        run = runner.run_document(self.document, expected=revision)
        self.assertEqual(run['results']['status'], 'completed')
        main_values = run['results']['programs']['MAIN']['values']
        self.assertEqual((main_values['N'], main_values['S'], main_values['COPIED']), (4, 7, [5, 6]))
        self.assertEqual(run['results']['programs']['LIB']['values']['N'], 3)
        saved, _ = runner.save_input_value(
            self.document, ('variable', 'LIB', 'N'), 'INTEGER', '17', expected=self.document.read_bytes())
        self.assertEqual(saved['results'], run['results'])
        self.assertEqual(saved['inputs']['template']['target'], run['target'])

    def test_linked_whole_path_discover_edit_and_refresh_resolve_imported_owner(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'header_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t PATHHEADER=header_t')
        main = self.module('MAIN', 'route[1].amount=18 show_route(route)',
                           types+' VAR route FROM LIB:route_t',
                           'ROUTINE show_route(value:route_t) FROM LIB')
        lib = self.module('LIB', declarations=types+' VAR route:route_t',
                          routines='ROUTINE show_route(value:route_t) BEGIN WRITE(value,CR) END show_route')
        schema = ['PATH', ['STRUCTURE', 'NODE_T', [['AMOUNT', ['INTEGER']]]],
                  ['STRUCTURE', 'HEADER_T', [['TOTAL', ['INTEGER']]]]]
        seed = dict(program='lib', path='route', type=schema,
                    value=dict(nodes=[{'AMOUNT': MISSING}], data={'TOTAL': MISSING}))
        with patch('builtins.exec', side_effect=AssertionError('discovery executed pinned Python')):
            prepared = self.create(main, lib, context={'variables': [seed]}, discover=True)
            inspected = discover_project_document(self.document)

        report = prepared['inputs']['template']['discovery']
        self.assertEqual(inspected['inputs'], report['inputs'])
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['path_storage'], [dict(program='LIB', path='ROUTE', type=schema)])
        candidate, = inspected['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'ROUTE[0]'))
        self.assertEqual(candidate['locations'][0]['routine'], 'SHOW_ROUTE')

        _, revision = runner.save_input_structure(self.document, ('variable', 'LIB', 'ROUTE[0]'),
                                                  {'TOTAL': 12}, expected=self.document.read_bytes())
        revised = self.folder/'revised.run.json'
        refreshed = runner.refresh_project_document(self.document, revised, [main, lib], expected=revision)
        binding, = refreshed['inputs']['template']['bindings']
        self.assertEqual(binding['status'], 'supplied')
        self.assertEqual(self.document.read_bytes(), revision)
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12 18\n')

    def test_linked_whole_path_bank_read_preserves_shape_without_value_candidates(self):
        main = self.module('MAIN', 'READ INPUT(routes) CLOSE FILE INPUT',
                           'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE '
                           'VAR routes:ARRAY[2] OF PATH NODEDATA=row_t')
        spec = ['ARRAY', 2, ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]]
        seed = dict(program='MAIN', path='ROUTES', type=spec,
                    value=[dict(nodes=[{'VALUE': MISSING}], data=None), dict(nodes=[], data=None)])
        context = dict(variables=[seed, dict(program='MAIN', path='UNUSED', type='INTEGER', value=9)],
                       files={'data': {'hex': '1f000000'}}, predefined_files={'INPUT': dict(name='data', mode='RB')})
        prepared = self.create(main, context=context, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertEqual(report['inputs'], [])
        self.assertEqual(report['path_storage'], [dict(program='MAIN', path='ROUTES', type=spec)])
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['context_requirements'],
                         [{'service': 'predefined_files', 'address': 'INPUT'},
                          {'service': 'files', 'address': 'data'}])

        revised = self.folder/'revised.run.json'
        refreshed = runner.refresh_project_document(self.document, revised, [main])
        self.assertEqual(refreshed['inputs']['context']['variables'], [seed])
        self.assertEqual([row['path'] for row in refreshed['inputs']['template']['refresh']['variables']], ['UNUSED'])
        outputs = runner.run_document(revised)['results']
        self.assertEqual(outputs['status'], 'completed', outputs['error'])
        values = outputs['programs']['MAIN']['values']['ROUTES']
        self.assertEqual(values, [dict(nodes=[{'VALUE': 31}], data=None), dict(nodes=[], data=None)])

    def test_linked_refresh_retains_owner_storage_used_only_for_path_count(self):
        types = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE '
        main = self.module('MAIN', 'IF get_count()=1 THEN WRITE(19) ELSE WRITE(0) ENDIF',
                           routines='ROUTINE get_count:INTEGER FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR route:PATH NODEDATA=row_t',
                          routines='ROUTINE get_count:INTEGER BEGIN RETURN PATH_LEN(route) END get_count')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]
        seed = dict(program='LIB', path='ROUTE', type=spec, value=dict(nodes=[{'VALUE': MISSING}], data=None))
        self.create(main, lib, context={'variables': [seed]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])['inputs']
        report = prepared['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['inputs'], [])
        self.assertEqual(prepared['context']['variables'], [seed])
        self.assertEqual(report['path_storage'], [dict(program='LIB', path='ROUTE', type=spec)])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'].strip(), '19')

    def test_linked_borrowed_path_bank_cell_can_grow_without_saved_seed(self):
        types = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN', 'grow(routes[2]) WRITE(PATH_LEN(routes[1]),routes,CR)',
                           types+'VAR routes FROM LIB:ARRAY[2] OF route_t',
                           'ROUTINE grow(v:route_t) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE grow(v:route_t) VAR s:INTEGER '
                                   'BEGIN APPEND_NODE(v,s) v[PATH_LEN(v)].value=31 END grow')
        self.create(main, lib)
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])['inputs']
        report = prepared['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        self.assertNotIn('path_storage', report)
        self.assertNotIn('variables', prepared['context'])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 0 31\n')
        values = result['programs']['LIB']['values']['ROUTES']
        self.assertEqual([cell['nodes'] for cell in values], [[], [{'VALUE': 31}]])

    def test_linked_fresh_path_bank_prepares_and_preserves_edited_header(self):
        types = ('TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE '
                 'header_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=header_t ')
        main = self.module('MAIN', 'grow(routes[2]) WRITE(routes[2],CR)',
                           types+'VAR routes FROM LIB:ARRAY[2] OF route_t',
                           'ROUTINE grow(v:route_t) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE grow(v:route_t) VAR s:INTEGER '
                                   'BEGIN APPEND_NODE(v,s) v[1].value=v.total+1 END grow')
        prepared = self.create(main, lib, discover=True)['inputs']
        root, = prepared['context']['variables']
        self.assertEqual((root['program'], root['path']), ('LIB', 'ROUTES'))
        self.assertEqual([cell['nodes'] for cell in root['value']], [[], []])
        row = next(row for row in prepared['template']['bindings'] if row['path'] == 'ROUTES[2][0]')
        self.assertEqual(row['status'], 'missing')
        _, revision = runner.save_input_structure(self.document, ('variable', 'LIB', row['path']),
                                                  {'TOTAL': 31}, expected=self.document.read_bytes())
        revised = self.folder/'revised.run.json'
        refreshed = runner.refresh_project_document(self.document, revised, [main, lib], expected=revision)
        self.assertEqual(refreshed['inputs']['context']['variables'][0]['value'],
                         [{'data': {'TOTAL': MISSING}, 'nodes': []}, {'data': {'TOTAL': 31}, 'nodes': []}])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 31 32\n')

    def test_imported_counter_bounds_update_separate_global_and_formal_outputs(self):
        types = ('TYPE row_t=STRUCTURE count:INTEGER other:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t')
        lib = self.module('LIB', declarations=types+' VAR route:route_t')
        main = self.module(
            'MAIN', 'route.count=17 route.other=9 first_result=0 final_result=0 total=0 '
                    'work(final_result) WRITE(total,first_result,final_result,CR)',
            types+' VAR route FROM LIB:route_t first_result,final_result,total:INTEGER',
            'ROUTINE first_value:INTEGER BEGIN first_result=4 RETURN 1 END first_value '
            'ROUTINE last_value(out:INTEGER):INTEGER BEGIN out=route.count+9 RETURN 3 END last_value '
            'ROUTINE work(out:INTEGER) BEGIN '
            'FOR route.count=first_value() TO last_value(out) DO '
            'total=total+route.count ENDFOR END work',
        )
        self.create(main, lib, discover=True)
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 6 4 10\n')
        owner = result['programs']['LIB']['values']['ROUTE']['data']
        self.assertEqual(owner, {'COUNT': MISSING, 'OTHER': 9})

    def test_imported_bank_counter_replays_disjoint_selector_outputs(self):
        types = ('TYPE row_t=STRUCTURE count:INTEGER other:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t')
        lib = self.module('LIB', declarations=types+' VAR routes:ARRAY[2] OF route_t')
        main = self.module(
            'MAIN', 'routes[1].count=17 routes[2].count=23 decision=0 visits=0 total=0 '
                    'work(decision) WRITE(total,decision,visits,CR)',
            types+' VAR routes FROM LIB:ARRAY[2] OF route_t decision,visits,total:INTEGER',
            'ROUTINE pick(v:INTEGER):INTEGER BEGIN v=7 visits=visits+1 RETURN 2 END pick '
            'ROUTINE work(out:INTEGER) BEGIN '
            'FOR routes[pick(out)].count=1 TO 2 DO '
            'total=total+routes[2].count ENDFOR END work',
        )
        prepared = self.create(main, lib, discover=True)
        self.assertTrue(prepared['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'].splitlines(), [' 3 7 1'])
        owner = result['programs']['LIB']['values']['ROUTES']
        self.assertEqual([cell['data']['COUNT'] for cell in owner], [17, MISSING])

    def test_linked_entry_tracks_binary_file_counter_and_rejects_overlapping_read(self):
        lib = self.module('LIB', declarations='VAR numbers:ARRAY[2] OF INTEGER outputs:ARRAY[2,2] OF FILE')
        seed_file = ("OPEN FILE reader('WB','seed') WRITE reader(2,41,42) CLOSE FILE reader ")
        routines = ('ROUTINE pick(stream:FILE; selector_out:INTEGER):INTEGER VAR slot:INTEGER BEGIN '
                    'selector_out=9 READ stream(slot) RETURN slot END pick '
                    'ROUTINE work(stream:FILE; row:ARRAY[*] OF FILE; reading,marker:INTEGER) BEGIN '
                    'FOR numbers[pick(stream,marker)]=1 TO 2 DO READ stream(reading) WRITE row[1](numbers[2]) '
                    'ENDFOR END work')
        declarations = ('VAR numbers FROM LIB:ARRAY[2] OF INTEGER outputs FROM LIB:ARRAY[2,2] OF FILE '
                        'reader:FILE separate,bias,result,decision:INTEGER')
        for mode in ('written', 'selector_overlap', 'body_overlap', 'editable'):
            with self.subTest(mode=mode):
                actual = 'numbers[1]' if mode == 'body_overlap' else 'separate'
                marker = 'numbers[1]' if mode == 'selector_overlap' else 'decision'
                main = self.module(
                    'MAIN', 'numbers[1]=17 numbers[2]=23 '+('' if mode == 'editable' else seed_file)+
                            "OPEN FILE reader('RB','seed') OPEN FILE outputs[2,1]('WB','result') "
                            f'work(reader,outputs[2],{actual},{marker}) result=separate+bias '
                            'CLOSE FILE outputs[2,1] CLOSE FILE reader',
                    declarations, routines,
                )
                files = {'seed': {'hex': '02000000290000002a000000'}} if mode == 'editable' else {}
                document = self.folder / (mode+'.run.json')
                prepared = create_project_document(
                    [main, lib], document, entry='MAIN', context={'files': files}, discover=True,
                )
                report = prepared['inputs']['template']['discovery']
                if mode == 'editable':
                    self.assertFalse(report['complete'])
                    self.assertIn({'service': 'files', 'address': 'seed'}, report['context_requirements'])
                    self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
                    continue
                if mode in ('selector_overlap', 'body_overlap'):
                    self.assertFalse(report['complete'])
                    self.assertEqual([row['code'] for row in report['unresolved']], ['for-output-overlap'])
                    self.assertEqual(report['inputs'], [])
                    results = runner.run_document(document)['results']
                    output = 'MARKER' if mode == 'selector_overlap' else 'READING'
                    self.assertIn(f'Imported FOR root overlaps writable parameter {output}', results['error']['message'])
                    self.assertEqual(results['programs']['LIB']['values']['NUMBERS'], [17, 23])
                    cursor = 0 if mode == 'selector_overlap' else 4
                    self.assertEqual(results['programs']['MAIN']['values']['READER']['position'], cursor)
                    continue
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                                 [('MAIN', 'BIAS', 'required')])
                runner.save_input_value(document, ('variable', 'MAIN', 'BIAS'), 'INTEGER', '10',
                                        expected=document.read_bytes())
                results = runner.run_document(document)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 52)
                self.assertEqual(results['programs']['LIB']['values']['NUMBERS'], [17, MISSING])
                self.assertEqual(results['context']['files']['result'], {'hex': '0100000002000000'})

    def test_linked_entry_discovers_scalar_inputs_after_reading_editable_file(self):
        main = self.module('MAIN', "OPEN FILE reader('RB','seed') READ reader(n) CLOSE FILE reader result=n+bias",
                           'VAR reader:FILE n,result,bias:INTEGER')
        prepared = self.create(main, discover=True, context={'files': {'seed': {'hex': '2a000000'}}})
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('BIAS', 'required')])

    def test_linked_file_read_keeps_noncontiguous_selector_choices(self):
        for binary in (True, False):
            write_mode, read_mode = ('WB', 'RB') if binary else ('WO', 'RO')
            delimiter = '' if binary else ',CR'
            main = self.module(
                'MAIN', f"OPEN FILE stream('{write_mode}','out') "
                        f'IF choose THEN WRITE stream(1{delimiter}) ELSE WRITE stream(3{delimiter}) ENDIF '
                        f"CLOSE FILE stream OPEN FILE stream('{read_mode}','out') "
                        f'READ stream(slot{delimiter}) CLOSE FILE stream '
                        'items[1]=10 items[3]=30 '
                        'SELECT slot OF CASE(1): result=items[slot]+low CASE(3): result=items[slot]+high ENDSELECT',
                'VAR stream:FILE choose:BOOLEAN items:ARRAY[3] OF INTEGER slot,result,low,high:INTEGER',
            )
            for choose, expected in ((True, 11), (False, 32)):
                with self.subTest(binary=binary, choose=choose):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='LOW', type='INTEGER', value=1),
                        dict(program='MAIN', path='HIGH', type='INTEGER', value=2),
                    ])
                    doc = self.folder / f'file-selector-{binary}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_selector_keeps_guards_on_editable_bytes_through_copy(self):
        main = self.module(
            'MAIN', "OPEN FILE source('RB','seed') READ source(supplied) CLOSE FILE source "
                    "OPEN FILE stream('WB','out') "
                    'IF (supplied>=1) AND (supplied<=2) THEN WRITE stream(supplied) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream COPY_FILE('out','copy',FALSE,FALSE,status) "
                    "OPEN FILE stream('RB','copy') READ stream(slot) CLOSE FILE stream "
                    'items[1]=10 items[2]=20 '
                    'SELECT slot OF CASE(1): result=items[slot]+low CASE(2): result=items[slot]+high ENDSELECT',
            'VAR stream,source:FILE items:ARRAY[2] OF INTEGER supplied,slot,status,result,low,high:INTEGER',
        )
        for raw, expected_slot, expected in (('01000000', 1, 11), ('02000000', 2, 22), ('63000000', 1, 11)):
            with self.subTest(raw=raw):
                context = dict(files={'seed': {'hex': raw}}, variables=[
                    dict(program='MAIN', path='LOW', type='INTEGER', value=1),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=2),
                ])
                doc = self.folder / f'guarded-file-selector-{raw}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIGH', 'conditional'), ('LOW', 'conditional')])
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['RESULT']), (expected_slot, expected))

    def test_linked_array_reads_visit_only_reachable_file_selector_cells(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'result=items[slot]+bias',
            'VAR stream:FILE choose:BOOLEAN items:ARRAY[3] OF INTEGER slot,result,bias:INTEGER',
        )
        for choose, expected in ((True, 11), (False, 31)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='ITEMS', type=['ARRAY', 3, ['INTEGER']], value=[10, MISSING, 30]),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / f'direct-array-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required'),
                                  ('ITEMS[1]', 'conditional'), ('ITEMS[3]', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_array_writes_keep_old_values_conditional(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'items[slot]=41 result=items[1]+items[3]',
            'VAR stream:FILE choose:BOOLEAN items:ARRAY[3] OF INTEGER slot,result:INTEGER',
        )
        for choose, expected in ((True, 71), (False, 51)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='ITEMS', type=['ARRAY', 3, ['INTEGER']], value=[10, MISSING, 30]),
                ])
                doc = self.folder / f'direct-array-write-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('ITEMS[1]', 'conditional'), ('ITEMS[3]', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_staged_multidimensional_array_write_retains_prior_values(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RB','seed') READ stream(supplied) CLOSE FILE stream "
                    "OPEN FILE stream('WB','selector') "
                    'IF (supplied>=1) AND (supplied<=2) THEN WRITE stream(supplied) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(row) CLOSE FILE stream "
                    'trace=0 matrix[2,3]=17 matrix[row,observe(trace)]=prepare(trace) '
                    'SELECT matrix[2,3] OF CASE(17): result=low CASE(41): result=high ENDSELECT',
            'VAR stream:FILE matrix:ARRAY[2,3] OF INTEGER supplied,row,trace,result,low,high:INTEGER',
            'ROUTINE prepare(v:INTEGER):INTEGER FROM LIB ROUTINE observe(v:INTEGER):INTEGER FROM LIB',
        )
        library = self.module(
            'LIB', '', '',
            'ROUTINE prepare(v:INTEGER):INTEGER BEGIN v=5 RETURN(41) END prepare '
            'ROUTINE observe(v:INTEGER):INTEGER BEGIN IF v=5 THEN RETURN(3) ELSE RETURN(2) ENDIF END observe',
        )
        for raw, expected_row, expected in (('02000000', 2, 30), ('63000000', 1, 20)):
            with self.subTest(raw=raw):
                context = dict(files={'seed': {'hex': raw}}, variables=[
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'staged-array-write-{raw}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIGH', 'conditional'), ('LOW', 'conditional')])
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['ROW'], values['TRACE'], values['RESULT']), (expected_row, 5, expected))

    def test_linked_array_write_stays_partial_if_any_selector_can_be_out_of_range(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(0) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'items[slot]=41 result=items[1]',
            'VAR stream:FILE choose:BOOLEAN items:ARRAY[1] OF INTEGER slot,result:INTEGER',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertIn('dynamic-address', [item['code'] for item in report['unresolved']])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('CHOOSE', 'required'), ('ITEMS[1]', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_read_into_bounded_array_cells_preserves_field_order(self):
        for binary in (True, False):
            write_mode, read_mode = ('WB', 'RB') if binary else ('WO', 'RO')
            delimiter = '' if binary else ',CR'
            main = self.module(
                'MAIN', "OPEN FILE stream('WB','selector') "
                        'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                        "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                        f"OPEN FILE source('{write_mode}','values') "
                        f'WRITE source(27{delimiter},41{delimiter},73{delimiter}) CLOSE FILE source '
                        f"OPEN FILE source('{read_mode}','values') "
                        f'READ source(items[slot]{delimiter},items[slot]{delimiter},tail{delimiter}) '
                        'pos=GET_FILE_POS(source) CLOSE FILE source '
                        'IF pos=12 THEN result=items[1]+items[3]+tail ELSE result=unexpected ENDIF',
                'VAR stream,source:FILE choose:BOOLEAN items:ARRAY[3] OF INTEGER slot,tail,pos,result,unexpected:INTEGER',
            )
            for choose, expected in ((True, 144), (False, 124)):
                with self.subTest(read_mode=read_mode, choose=choose):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='ITEMS', type=['ARRAY', 3, ['INTEGER']], value=[10, MISSING, 30]),
                    ])
                    doc = self.folder / f'bounded-read-target-{read_mode}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required'), ('ITEMS[1]', 'conditional'), ('ITEMS[3]', 'conditional')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    self.assertEqual((values['TAIL'], values['POS'], values['RESULT']), (73, 12, expected))

    def test_linked_read_captures_bounded_multidimensional_destination_before_format(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RB','seed') READ stream(supplied) CLOSE FILE stream "
                    "OPEN FILE stream('WB','selector') "
                    'IF (supplied>=1) AND (supplied<=2) THEN WRITE stream(supplied) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(row) CLOSE FILE stream "
                    'trace=0 matrix[2,3]=17 '
                    "OPEN FILE stream('WB','values') WRITE stream(41::2,73::2) CLOSE FILE stream "
                    "OPEN FILE stream('RB','values') READ stream(matrix[row,observe(trace)]::width(row),tail::2) "
                    'pos=GET_FILE_POS(stream) CLOSE FILE stream '
                    'SELECT matrix[2,3] OF CASE(17): result=low CASE(41): result=high ENDSELECT',
            'VAR stream:FILE matrix:ARRAY[2,3] OF INTEGER supplied,row,trace,tail,pos,result,low,high:INTEGER',
            'ROUTINE observe(v:INTEGER):INTEGER FROM LIB ROUTINE width(r:INTEGER):INTEGER FROM LIB',
        )
        library = self.module(
            'LIB', '', '',
            'ROUTINE observe(v:INTEGER):INTEGER BEGIN v=5 RETURN(3) END observe '
            'ROUTINE width(r:INTEGER):INTEGER BEGIN r=1 RETURN(2) END width',
        )
        for raw, expected in (('02000000', 30), ('63000000', 20)):
            with self.subTest(raw=raw):
                context = dict(files={'seed': {'hex': raw}}, variables=[
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'formatted-bounded-read-target-{raw}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIGH', 'conditional'), ('LOW', 'conditional')])
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['ROW'], values['TRACE'], values['TAIL'], values['POS'], values['RESULT']),
                                 (1, 5, 73, 4, expected))

    def test_linked_read_uses_same_captures_at_entry_in_loop_and_after_pause(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        read = 'READ stream(rows[slot]::width(),CR,tail)'
        for placement in ('entry', 'loop', 'paused-format'):
            with self.subTest(placement=placement):
                statement = f'FOR sweep=1 TO 1 DO {read} ENDFOR' if placement == 'loop' else read
                pause = ' PAUSE' if placement == 'paused-format' else ''
                program = self.module(
                    'CHILD', "slot=1 rows[2,1]=97 rows[2,2]=101 OPEN FILE stream('RO','data') "
                             f'{statement} observed=rows[1,1]+rows[1,2]+tail '
                             'pos=GET_FILE_POS(stream) CLOSE FILE stream',
                    'VAR stream:FILE rows:ARRAY[2,2] OF INTEGER slot,sweep,tail,observed,pos:INTEGER',
                    f'ROUTINE width:INTEGER BEGIN slot=2{pause} RETURN 2 END width',
                )
                modules = [main, program] if pause else [program]
                target = self.folder / f'shared-read-{placement}.run.json'
                doc = create_project_document(modules, target, entry='MAIN' if pause else 'CHILD', discover=True,
                                              context={'files': {'data': '1941\n73\n'}})
                report = doc['inputs']['template']['discovery']
                self.assertEqual(report['inputs'], [])
                expected = ['task-scheduling', 'task-wait', 'task-continuation'] if pause else []
                self.assertEqual([row['code'] for row in report['unresolved']], expected)
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'data'}])
                results = runner.run_document(target)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['CHILD']['values']
                self.assertEqual(values['ROWS'], [[19, 41], [97, 101]])
                self.assertEqual((values['SLOT'], values['TAIL'], values['OBSERVED'], values['POS']),
                                 (2, 73, 133, 7))

    def test_linked_write_uses_same_captures_at_entry_in_loop_and_after_pause(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        write = 'WRITE stream(rows[slot]::width(),CR,rows[slot,1]::3)'
        for placement in ('entry', 'loop', 'paused-format'):
            with self.subTest(placement=placement):
                statement = write if placement == 'entry' else f'FOR sweep=1 TO 1 DO {write} ENDFOR'
                pause = ' PAUSE' if placement == 'paused-format' else ''
                program = self.module(
                    'CHILD', 'slot=1 rows[1,1]=19 rows[1,2]=41 rows[2,1]=73 '
                             f"OPEN FILE stream('WO','data') {statement} "
                             "pos=GET_FILE_POS(stream) CLOSE FILE stream OPEN FILE stream('RO','data') "
                             'READ stream(first::3,second::3,CR,tail::3) CLOSE FILE stream '
                             'IF (first=19) AND (second=41) AND (tail=73) THEN result=first+second+tail '
                             'ELSE result=unreachable ENDIF',
                    'VAR stream:FILE rows:ARRAY[2,2] OF INTEGER '
                    'slot,sweep,first,second,tail,result,pos,unreachable:INTEGER',
                    f'ROUTINE width:INTEGER BEGIN slot=2 rows[1,1]=101{pause} RETURN 3 END width',
                )
                target = self.folder / f'shared-write-{placement}.run.json'
                doc = create_project_document([main, program] if pause else [program], target,
                                              entry='MAIN' if pause else 'CHILD', discover=True,
                                              context={'files': {}})
                report = doc['inputs']['template']['discovery']
                self.assertEqual(report['inputs'], [])
                expected = ['task-scheduling', 'task-wait', 'task-continuation'] if pause else []
                self.assertEqual([row['code'] for row in report['unresolved']], expected)
                results = runner.run_document(target)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['CHILD']['values']
                self.assertEqual((values['FIRST'], values['SECOND'], values['TAIL'], values['RESULT'], values['POS']),
                                 (19, 41, 73, 133, 10))
                self.assertEqual(results['context']['files']['data'], {'hex': b' 19 41\n 73'.hex()})

    def test_linked_pending_io_keeps_captures_through_format_branch_pauses(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        for operation, mode, transfer, widths, data in (
            ('read', 'RB', 'READ stream(rows[slot]::(1+width())-1,tail::1)', (2, 1), {'hex': '1300290049'}),
            ('write', 'WO', 'WRITE stream(rows[slot]::(1+width())-1,CR,rows[slot,1]::3)', (4, 3), None),
        ):
            child = self.module(
                'CHILD', 'slot=1 rows[1,1]=19 rows[1,2]=41 rows[2,1]=73 rows[2,2]=97 '
                         f"OPEN FILE stream('{mode}','data') {transfer} "
                         'pos=GET_FILE_POS(stream) CLOSE FILE stream',
                'VAR stream:FILE rows:ARRAY[2,2] OF INTEGER slot,pos,tail:INTEGER wide:BOOLEAN',
                'ROUTINE width:INTEGER BEGIN '
                f'IF wide THEN slot=2 PAUSE RETURN {widths[0]} '
                f'ELSE slot=2 rows[1,1]=101 PAUSE RETURN {widths[1]} ENDIF END width',
            )
            for wide in (True, False):
                with self.subTest(operation=operation, wide=wide):
                    context = {'files': {'data': data} if data else {},
                               'variables': [dict(program='CHILD', path='WIDE', type='BOOLEAN', value=wide)]}
                    target = self.folder / f'{operation}-format-branch-{wide}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual([row['path'] for row in report['inputs']], ['WIDE'])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual(values['SLOT'], 2)
                    if operation == 'read':
                        self.assertEqual(values['ROWS'], [[19, 41 if wide else 0], [73, 97]])
                        self.assertEqual((values['TAIL'], values['POS']), (73, 5) if wide else (41, 3))
                    else:
                        expected = b'  19  41\n 73' if wide else b' 19 41\n 73'
                        self.assertEqual(result['context']['files']['data'], {'hex': expected.hex()})
                        self.assertEqual(values['POS'], len(expected))

    def test_linked_pending_io_keeps_a_failed_format_branch_unpublished(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "reached=0 OPEN FILE stream('WO','data') WRITE stream('prefix',17::width(),later())",
            'VAR stream:FILE good:BOOLEAN reached:INTEGER',
            'ROUTINE width:INTEGER BEGIN IF good THEN PAUSE RETURN 3 ELSE PAUSE RETURN 255 ENDIF END width '
            'ROUTINE later:INTEGER BEGIN reached=1 RETURN 42 END later',
        )
        doc = self.create(main, child, discover=True, context={
            'files': {}, 'variables': [dict(program='CHILD', path='GOOD', type='BOOLEAN', value=False)],
        })
        report = doc['inputs']['template']['discovery']
        self.assertIn('file-transport', [row['code'] for row in report['unresolved']])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'failed')
        self.assertIn('WRITE width', outcome['error']['message'])
        self.assertEqual(outcome['programs']['CHILD']['values']['REACHED'], 0)
        self.assertEqual(outcome['context']['files']['data'], {'hex': ''})

    def test_linked_read_into_array_stays_partial_if_any_destination_can_be_out_of_range(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(0) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    "OPEN FILE stream('WB','values') WRITE stream(27,41) CLOSE FILE stream "
                    "OPEN FILE stream('RB','values') READ stream(head,items[slot]) CLOSE FILE stream "
                    'result=head+items[1]',
            'VAR stream:FILE choose:BOOLEAN items:ARRAY[1] OF INTEGER slot,head,result:INTEGER',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertIn('dynamic-address', [item['code'] for item in report['unresolved']])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 68)

    def test_linked_read_repeated_bounded_array_rows_preserves_operand_order(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(row) CLOSE FILE stream "
                    "OPEN FILE stream('WB','data') WRITE stream(17,19,41,42,73) CLOSE FILE stream "
                    "OPEN FILE stream('RB','data') READ stream(matrix[row],matrix[row],tail) "
                    'pos=GET_FILE_POS(stream) CLOSE FILE stream '
                    'IF pos=20 THEN result=matrix[1,1]+matrix[1,2]+matrix[3,1]+matrix[3,2]+tail '
                    'ELSE result=unexpected ENDIF',
            'VAR stream:FILE choose:BOOLEAN matrix:ARRAY[3,2] OF INTEGER row,tail,pos,result,unexpected:INTEGER',
        )
        for choose, expected in ((True, 217), (False, 177)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='MATRIX', type=['ARRAY', [3, 2], ['INTEGER']],
                         value=[[10, 11], [MISSING, MISSING], [30, 31]]),
                ])
                doc = self.folder / f'bounded-read-rows-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('MATRIX[1][1]', 'conditional'), ('MATRIX[1][2]', 'conditional'),
                                  ('MATRIX[3][1]', 'conditional'), ('MATRIX[3][2]', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['MATRIX'][values['ROW'] - 1], [41, 42])
                self.assertEqual((values['TAIL'], values['POS'], values['RESULT']), (73, 20, expected))

    def test_linked_text_read_into_bounded_structure_elements_preserves_prior_values(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RB','seed') READ stream(supplied) CLOSE FILE stream "
                    "OPEN FILE stream('WB','selector') "
                    'IF (supplied>=1) AND (supplied<=2) THEN WRITE stream(supplied) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(col) CLOSE FILE stream "
                    'cells[1,2].x=17 cells[1,2].y=19 '
                    "OPEN FILE source('WO','values') WRITE source(41,' ',73,CR,29,CR) CLOSE FILE source "
                    "OPEN FILE source('RO','values') READ source(cells[1,col],CR,tail,CR) CLOSE FILE source "
                    'SELECT cells[1,2].x OF CASE(17): result=low+tail CASE(41): result=high+tail ENDSELECT',
            'TYPE point_t=STRUCTURE x:INTEGER y:INTEGER ENDSTRUCTURE '
            'VAR stream,source:FILE cells:ARRAY[2,2] OF point_t supplied,col,tail,result,low,high:INTEGER',
        )
        for raw, expected in (('02000000', 59), ('63000000', 49)):
            with self.subTest(raw=raw):
                context = dict(files={'seed': {'hex': raw}}, variables=[
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-read-records-{raw}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIGH', 'conditional'), ('LOW', 'conditional')])
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['CELLS'][0][values['COL'] - 1], {'X': 41, 'Y': 73})
                self.assertEqual((values['TAIL'], values['RESULT']), (29, expected))

    def test_linked_binary_read_validates_every_position_in_a_bounded_row(self):
        first = '1.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0,11.0,12.0,13.0,-8,1,2,TRUE,FALSE,TRUE,FALSE'
        second = '0.0,1.0,0.0,-1.0,0.0,0.0,0.0,0.0,1.0,21.0,22.0,23.0,7,0,-8,FALSE,TRUE,FALSE,TRUE'
        invalid = second.replace('0.0,0.0,1.0,21.0', '0.0,0.0,-1.0,21.0')
        for may_fail in (False, True):
            write_second = (f'IF corrupt THEN WRITE stream({invalid}) ELSE WRITE stream({second}) ENDIF '
                            if may_fail else f'WRITE stream({second}) ')
            main = self.module(
                'MAIN', "OPEN FILE stream('WB','selector') "
                        'IF choose THEN WRITE stream(1) ELSE WRITE stream(2) ENDIF '
                        "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(row) CLOSE FILE stream "
                        'bank[2,1].config_data.cfg_turn_no1=2 bank[2,2].location.x=95.0 head=77 tail=88 '
                        f"OPEN FILE stream('WB','data') WRITE stream(11) WRITE stream({first}) "
                        + write_second + "WRITE stream(55::2) CLOSE FILE stream OPEN FILE stream('RB','data') "
                        'READ stream(head,bank[row],tail::2) pos=GET_FILE_POS(stream) CLOSE FILE stream '
                        'SELECT bank[2,1].config_data.cfg_turn_no1 OF CASE(2): result=low CASE(-8): result=high ENDSELECT',
                'VAR stream:FILE choose,corrupt:BOOLEAN bank:ARRAY[2,2] OF POSITION '
                'row,head,tail,pos,result,low,high:INTEGER',
            )
            cases = ((False, False, 30), (False, True, None)) if may_fail else ((True, False, 20), (False, False, 30))
            for choose, corrupt, expected in cases:
                with self.subTest(may_fail=may_fail, choose=choose, corrupt=corrupt):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path=path, type=schema, value=value)
                        for path, schema, value in [('CHOOSE', 'BOOLEAN', choose), ('CORRUPT', 'BOOLEAN', corrupt),
                                                    ('LOW', 'INTEGER', 20), ('HIGH', 'INTEGER', 30)]
                    ])
                    doc = self.folder / f'bounded-position-row-{may_fail}-{choose}-{corrupt}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertEqual(report['complete'], not may_fail, [item['code'] for item in report['unresolved']])
                    if not may_fail:
                        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                         [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                    results = runner.run_document(doc)['results']
                    values = results['programs']['MAIN']['values']
                    if corrupt:
                        self.assertEqual(results['status'], 'failed')
                        self.assertIn('right-handed orientation', results['error']['message'])
                        self.assertEqual((values['HEAD'], values['TAIL'], values['STREAM']['position']), (77, 88, 0))
                        self.assertEqual(values['BANK'][1][0]['CONFIG_DATA']['CFG_TURN_NO1'], 2)
                        self.assertEqual(values['BANK'][1][1]['LOCATION']['X'], 95.0)
                    else:
                        self.assertEqual(results['status'], 'completed', results['error'])
                        self.assertEqual((values['HEAD'], values['TAIL'], values['POS'], values['RESULT']), (11, 55, 134, expected))
                        selected = values['BANK'][values['ROW'] - 1]
                        self.assertEqual((selected[0]['LOCATION']['X'], selected[1]['LOCATION']['X']), (11.0, 21.0))
                        self.assertEqual((selected[0]['NORMAL']['X'], selected[1]['NORMAL']['Y']), (1.0, 1.0))

    def test_linked_bounded_config_read_requires_proven_turn_bounds_for_editable_bytes(self):
        for guarded in (True, False):
            turn = ('IF (editable>=-8) AND (editable<=7) THEN WRITE stream(editable) ELSE WRITE stream(0) ENDIF '
                    if guarded else 'WRITE stream(editable) ')
            main = self.module(
                'MAIN', "OPEN FILE stream('WB','selector') "
                        'IF choose THEN WRITE stream(1) ELSE WRITE stream(2) ENDIF '
                        "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                        'configs[1].cfg_turn_no1=2 configs[2].cfg_turn_no1=3 first=77 last=88 '
                        "OPEN FILE stream('WB','data') WRITE stream(11) " + turn +
                        'WRITE stream(0,0,FALSE,TRUE,FALSE,TRUE,41) '
                        "CLOSE FILE stream OPEN FILE stream('RB','data') READ stream(first,configs[slot],last) "
                        'pos=GET_FILE_POS(stream) CLOSE FILE stream',
                'VAR stream:FILE choose:BOOLEAN configs:ARRAY[2] OF CONFIG slot,editable,first,last,pos:INTEGER',
            )
            for editable in (-8, 7, 8):
                with self.subTest(guarded=guarded, editable=editable):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
                        dict(program='MAIN', path='EDITABLE', type='INTEGER', value=editable),
                    ])
                    doc = self.folder / f'bounded-config-{guarded}-{editable}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertEqual(report['complete'], guarded, [item['code'] for item in report['unresolved']])
                    results = runner.run_document(doc)['results']
                    values = results['programs']['MAIN']['values']
                    if not guarded and editable == 8:
                        self.assertEqual(results['status'], 'failed')
                        self.assertIn('CONFIG turn numbers', results['error']['message'])
                        self.assertEqual((values['FIRST'], values['LAST'], values['STREAM']['position']), (77, 88, 0))
                        self.assertEqual(values['CONFIGS'][1]['CFG_TURN_NO1'], 3)
                    else:
                        self.assertEqual(results['status'], 'completed', results['error'])
                        self.assertEqual((values['FIRST'], values['LAST'], values['POS']), (11, 41, 24))
                        self.assertEqual(values['CONFIGS'][1]['CFG_TURN_NO1'], 0 if editable == 8 else editable)

    def test_linked_bounded_reference_is_captured_before_later_argument_updates_index(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'update(items[slot],amount(slot),bias) result=items[1]+items[3]',
            'VAR stream:FILE choose:BOOLEAN items:ARRAY[3] OF INTEGER slot,bias,result:INTEGER',
            'ROUTINE update(cell,base,extra:INTEGER) FROM LIB ROUTINE amount(i:INTEGER):INTEGER FROM LIB',
        )
        library = self.module(
            'LIB', '', '',
            'ROUTINE update(cell,base,extra:INTEGER) BEGIN cell=base+extra END update '
            'ROUTINE amount(i:INTEGER):INTEGER VAR n:INTEGER '
            'BEGIN IF i=1 THEN n=41 ELSE n=71 ENDIF i=2 RETURN(n) END amount',
        )
        for choose, expected in ((True, 72), (False, 82)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                    dict(program='MAIN', path='ITEMS', type=['ARRAY', 3, ['INTEGER']], value=[10, MISSING, 30]),
                ])
                doc = self.folder / f'bounded-procedure-reference-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required'),
                                  ('ITEMS[1]', 'conditional'), ('ITEMS[3]', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['ITEMS'][1], values['RESULT']), (2, MISSING, expected))

    def test_linked_bounded_function_reference_preserves_aliases_result_and_file_effects(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    'IF far_column THEN WRITE stream(2) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(row,col) CLOSE FILE stream "
                    "OPEN FILE stream('WB','out') n=mutate(items[row,col],items[row,col],row,stream) CLOSE FILE stream "
                    "OPEN FILE stream('RB','out') READ stream(decoded) CLOSE FILE stream "
                    'SELECT decoded OF CASE(41): result=low+n CASE(73): result=high+n ENDSELECT',
            'VAR stream:FILE choose,far_column:BOOLEAN items:ARRAY[3,2] OF INTEGER row,col,n,decoded,result,low,high:INTEGER',
            'ROUTINE mutate(a,b,idx:INTEGER; dest:FILE):INTEGER FROM LIB',
        )
        library = self.module(
            'LIB', '', '',
            'ROUTINE mutate(a,b,idx:INTEGER; dest:FILE):INTEGER '
            'BEGIN IF idx=1 THEN a=41 ELSE a=73 ENDIF WRITE dest(b) RETURN(b) END mutate',
        )
        for choose, far_column, answer, expected in ((True, True, 41, 46), (False, False, 73, 80)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FAR_COLUMN', type='BOOLEAN', value=far_column),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=5),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=7),
                ])
                doc = self.folder / f'bounded-function-reference-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FAR_COLUMN', 'required'),
                                  ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['ITEMS'][values['ROW'] - 1][values['COL'] - 1], answer)
                self.assertEqual((values['N'], values['DECODED'], values['RESULT']), (answer, answer, expected))

    def test_linked_bounded_record_references_merge_detached_results(self):
        types = 'TYPE packet_t=STRUCTURE code:INTEGER amount:INTEGER tag:INTEGER spare:INTEGER ENDSTRUCTURE '
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'bank[1].tag=110 bank[3].tag=310 received=mutate(bank[slot],bank[slot],slot) '
                    'SELECT received.code OF CASE(41): result=received.amount+low '
                    'CASE(73): result=received.amount+high ENDSELECT',
            types+'VAR stream:FILE choose:BOOLEAN bank:ARRAY[3] OF packet_t received:packet_t slot,result,low,high:INTEGER',
            'ROUTINE mutate(a,b:packet_t; idx:INTEGER):packet_t FROM LIB',
        )
        library = self.module(
            'LIB', '', types,
            'ROUTINE mutate(a,b:packet_t; idx:INTEGER):packet_t '
            'BEGIN IF idx=1 THEN a.code=41 ELSE a.code=73 ENDIF a.amount=5 RETURN(b) END mutate',
        )
        for choose, code, tag, expected in ((True, 41, 110, 25), (False, 73, 310, 35)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-record-result-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BANK[1]', 'conditional'), ('BANK[3]', 'conditional'),
                                  ('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['RECEIVED'], {'CODE': code, 'AMOUNT': 5, 'TAG': tag, 'SPARE': MISSING})
                self.assertEqual(values['BANK'][values['SLOT']-1], values['RECEIVED'])
                self.assertEqual(values['RESULT'], expected)

    def test_linked_bounded_flat_array_row_is_a_private_argument(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'matrix[1,1]=17 matrix[3,1]=31 snapshot(matrix[slot],seen) '
                    'IF (matrix[1,1]=17) AND (matrix[3,1]=31) THEN '
                    'SELECT seen OF CASE(18): result=low CASE(32): result=high ENDSELECT '
                    'ELSE result=unexpected ENDIF',
            'VAR stream:FILE choose:BOOLEAN matrix:ARRAY[3,2] OF INTEGER slot,seen,result,low,high,unexpected:INTEGER',
            'ROUTINE snapshot(v:ARRAY[2] OF INTEGER; n:INTEGER) FROM LIB',
        )
        library = self.module('LIB', '', '',
                              'ROUTINE snapshot(v:ARRAY[2] OF INTEGER; n:INTEGER) BEGIN n=v[1]+1 v[1]=99 END snapshot')
        for choose, seen, expected in ((True, 18, 20), (False, 32, 30)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-private-row-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional'),
                                  ('MATRIX[1]', 'conditional'), ('MATRIX[3]', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['MATRIX'][0][0], values['MATRIX'][2][0], values['SEEN'], values['RESULT']),
                                 (17, 31, seen, expected))

    def test_linked_bounded_named_array_reference_preserves_return_shape(self):
        types = 'TYPE row_t=ARRAY[2] OF INTEGER '
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(2) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'table[1,1]=17 table[2,1]=31 received=mutate_row(table[slot]) '
                    'SELECT received[1] OF CASE(17): result=received[2]+low CASE(31): result=received[2]+high ENDSELECT',
            types+'VAR stream:FILE choose:BOOLEAN table:ARRAY[2] OF row_t received:row_t slot,result,low,high:INTEGER',
            'ROUTINE mutate_row(v:row_t):row_t FROM LIB',
        )
        library = self.module('LIB', '', types, 'ROUTINE mutate_row(v:row_t):row_t BEGIN v[2]=41 RETURN(v) END mutate_row')
        for choose, first, expected in ((True, 17, 61), (False, 31, 71)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-named-array-result-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['TABLE'][values['SLOT'] - 1], values['RECEIVED'], values['RESULT']),
                                 ([first, 41], [first, 41], expected))

    def test_linked_guarded_index_reads_a_scalar_for_binary_write(self):
        main = self.module(
            'MAIN', "OPEN FILE source('RB','seed') READ source(supplied) CLOSE FILE source "
                    "OPEN FILE stream('WB','selector') "
                    'IF (supplied>=1) AND (supplied<=2) THEN WRITE stream(supplied) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    "items[1]=41 items[2]=73 OPEN FILE stream('WB','values') WRITE stream(items[slot]) "
                    "CLOSE FILE stream OPEN FILE stream('RB','values') READ stream(n) CLOSE FILE stream "
                    'SELECT n OF CASE(41): result=low CASE(73): result=high ENDSELECT',
            'VAR source,stream:FILE items:ARRAY[2] OF INTEGER supplied,slot,n,result,low,high:INTEGER',
        )
        for raw, answer, expected in (('02000000', 73, 27), ('63000000', 41, 15)):
            with self.subTest(raw=raw):
                context = dict(files={'seed': {'hex': raw}}, variables=[
                    dict(program='MAIN', path='LOW', type='INTEGER', value=15),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=27),
                ])
                doc = self.folder / f'file-array-write-{raw}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIGH', 'conditional'), ('LOW', 'conditional')])
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['N'], values['RESULT']), (answer, expected))

    def test_linked_file_selectors_read_flat_multidimensional_array_cells(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose_row THEN WRITE stream(1) ELSE WRITE stream(2) ENDIF '
                    'IF choose_column THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(row,col) CLOSE FILE stream "
                    'result=matrix[row,col]',
            'VAR stream:FILE choose_row,choose_column:BOOLEAN matrix:ARRAY[2,3] OF INTEGER row,col,result:INTEGER',
        )
        context = dict(files={}, variables=[
            dict(program='MAIN', path='CHOOSE_ROW', type='BOOLEAN', value=False),
            dict(program='MAIN', path='CHOOSE_COLUMN', type='BOOLEAN', value=True),
            dict(program='MAIN', path='MATRIX', type=['ARRAY', [2, 3], ['INTEGER']],
                 value=[[11, MISSING, 13], [21, MISSING, 23]]),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('CHOOSE_COLUMN', 'required'), ('CHOOSE_ROW', 'required'),
                          ('MATRIX[1][1]', 'conditional'), ('MATRIX[1][3]', 'conditional'),
                          ('MATRIX[2][1]', 'conditional'), ('MATRIX[2][3]', 'conditional')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 21)

    def test_linked_array_read_stays_partial_if_any_file_selector_can_be_out_of_range(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','selector') "
                    'IF choose THEN WRITE stream(0) ELSE WRITE stream(1) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','selector') READ stream(slot) CLOSE FILE stream "
                    'items[1]=17 result=items[slot]',
            'VAR stream:FILE choose:BOOLEAN items:ARRAY[1] OF INTEGER slot,result:INTEGER',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertIn('dynamic-address', [item['code'] for item in report['unresolved']])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 17)

    def test_linked_file_selector_does_not_use_seed_bytes_as_fixed_choices(self):
        main = self.module(
            'MAIN', "OPEN FILE source('RB','seed') READ source(slot) CLOSE FILE source "
                    'SELECT slot OF CASE(1): result=17 CASE(2): result=29 ENDSELECT',
            'VAR source:FILE slot,result:INTEGER',
        )
        prepared = self.create(main, discover=True, context=dict(files={'seed': {'hex': '01000000'}}))
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 17)

    def test_linked_text_file_selects_named_destinations_from_a_read(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WO','routes') "
                    "IF choose THEN WRITE stream('left',CR) ELSE WRITE stream('right',CR) ENDIF "
                    "CLOSE FILE stream OPEN FILE stream('RO','routes') READ stream(target,CR) CLOSE FILE stream "
                    "SELECT target OF CASE('left'): OPEN FILE stream('WB',target) WRITE stream(low) CLOSE FILE stream "
                    "CASE('right'): OPEN FILE stream('WB',target) WRITE stream(high) CLOSE FILE stream ENDSELECT",
            'VAR stream:FILE choose:BOOLEAN target:STRING[5] low,high:INTEGER',
        )
        for choose, name, data in ((True, 'left', '01000000'), (False, 'right', '02000000')):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=1),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=2),
                ])
                doc = self.folder / f'named-file-selector-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                names = results['context']['files']
                self.assertEqual(set(names), {name, 'routes'})
                self.assertEqual(names[name], {'hex': data})

    def test_linked_partial_binary_overwrite_invalidates_selector_facts(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','out') "
                    'IF (supplied>=1) AND (supplied<=2) THEN WRITE stream(supplied) ELSE WRITE stream(1) ENDIF '
                    'SET_FILE_POS(stream,0,status) WRITE stream(3::1) SET_FILE_POS(stream,0,status) '
                    'READ stream(slot) CLOSE FILE stream SELECT slot OF CASE(1): result=17 CASE(2): result=29 ENDSELECT',
            'VAR stream:FILE supplied,slot,status,result:INTEGER',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=2)])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'failed')
        self.assertIn('No match in CASE', results['error']['message'])

    def test_linked_binary_write_keeps_neighboring_bytes_and_recovers_overwritten_field(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','out') WRITE stream(77,editable,41) pos=GET_FILE_POS(stream) "
                    'SET_FILE_POS(stream,0,s) READ stream(first) SET_FILE_POS(stream,8,s) READ stream(last) '
                    'SET_FILE_POS(stream,4,s) WRITE stream(9) SET_FILE_POS(stream,4,s) READ stream(repaired) '
                    'CLOSE FILE stream IF (first=77) AND (last=41) AND (pos=12) AND (repaired=9) THEN '
                    'result=last+bias ELSE result=unused ENDIF',
            'VAR stream:FILE editable,bias,unused,first,last,pos,repaired,s,result:INTEGER',
        )
        prepared = self.create(main, discover=True, context={'files': {}})
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('EDITABLE', 'required')])
        _, revision = runner.save_input_value(self.document, ('variable', 'MAIN', 'EDITABLE'),
                                              'INTEGER', '42', expected=self.document.read_bytes())
        runner.save_input_value(self.document, ('variable', 'MAIN', 'BIAS'), 'INTEGER', '1', expected=revision)
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['FIRST'], values['LAST'], values['REPAIRED'], values['POS'], values['RESULT']),
                         (77, 41, 9, 12, 42))
        self.assertEqual(results['context']['files'], {'out': {'hex': '4d0000000900000029000000'}})

    def test_linked_branch_file_join_keeps_binary_neighbors_and_accepts_overwrite(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','out') SELECT choose OF "
                    'CASE(TRUE): WRITE stream(77,supplied,41) CASE(FALSE): WRITE stream(77,29,41) ENDSELECT '
                    "end_pos=GET_FILE_POS(stream) CLOSE FILE stream COPY_FILE('out','mirror',FALSE,FALSE,status) "
                    "OPEN FILE mirror('RB','mirror') READ mirror(first,middle,last) CLOSE FILE mirror "
                    "OPEN FILE stream('UDB','out') "
                    'SET_FILE_POS(stream,4,status) WRITE stream(9) SET_FILE_POS(stream,4,status) READ stream(repaired) '
                    'CLOSE FILE stream '
                    'IF (first=77) AND (last=41) AND (end_pos=12) AND (repaired=9) AND (NOT UNINIT(middle)) THEN '
                    'result=middle+bias ELSE result=unused ENDIF',
            'VAR stream,mirror:FILE choose:BOOLEAN supplied,first,middle,last,end_pos,repaired,status,result,bias,unused:INTEGER',
        )
        for choose, expected in ((True, 18), (False, 30)):
            with self.subTest(choose=choose):
                raw_inputs = [('CHOOSE', 'BOOLEAN', choose), ('SUPPLIED', 'INTEGER', 17), ('BIAS', 'INTEGER', 1)]
                context = dict(files={}, variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                                    for path, kind, value in raw_inputs])
                doc = self.folder / (str(choose)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required'), ('SUPPLIED', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)
                mirror = '4d0000001100000029000000' if choose else '4d0000001d00000029000000'
                self.assertEqual(results['context']['files'],
                                 {'out': {'hex': '4d0000000900000029000000'}, 'mirror': {'hex': mirror}})

    def test_linked_branch_file_join_checks_text_versions_and_common_cursor(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WO','out') IF choose THEN WRITE stream('14 7',CR) "
                    "ELSE WRITE stream('29 7',CR) ENDIF CLOSE FILE stream PRINT_FILE('out',FALSE,status) OPEN FILE stream('RO','out') "
                    'READ stream(first,last,CR) pos=GET_FILE_POS(stream) CLOSE FILE stream '
                    'IF (last=7) AND (pos=5) AND (NOT UNINIT(first)) THEN result=first+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN first,last,pos,status,result,bias,unused:INTEGER',
        )
        for choose, expected in ((True, 15), (False, 30)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / (str(choose)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['LAST'], values['POS'], values['STATUS']),
                                 (expected, 7, 5, 0))

    def test_linked_branch_file_join_preserves_prefix_when_sizes_differ(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','out') IF choose THEN WRITE stream(77,41) ELSE WRITE stream(77) "
                    "ENDIF CLOSE FILE stream OPEN FILE stream('RB','out') READ stream(first) "
                    'pos=GET_FILE_POS(stream) CLOSE FILE stream '
                    'IF (first=77) AND (pos=4) THEN result=first+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN first,pos,result,bias,unused:INTEGER',
        )
        for choose, data in ((True, '4d00000029000000'), (False, '4d000000')):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / (str(choose)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 78)
                self.assertEqual(results['context']['files'], {'out': {'hex': data}})

    def test_linked_file_join_follows_two_saved_origins_through_rename_print_and_read(self):
        main = self.module(
            'MAIN', "IF choose THEN COPY_FILE('left','stage',FALSE,FALSE,s) "
                    "ELSE RENAME_FILE('right','stage',FALSE,s) ENDIF "
                    "RENAME_FILE('stage','view',FALSE,s) PRINT_FILE('view',FALSE,printed) "
                    "OPEN FILE log_file('W','report') COMPARE_FILE('view','view',log_file,FALSE,same,s) CLOSE FILE log_file "
                    "OPEN FILE stream('RO','view') READ stream(n,CR) pos=GET_FILE_POS(stream) CLOSE FILE stream "
                    'IF (s=0) AND (same=0) AND (printed=0) THEN '
                    'SELECT pos OF CASE(3): result=n+low CASE(4): result=n+high ENDSELECT '
                    'ELSE result=unexpected ENDIF',
            'VAR stream,log_file:FILE choose:BOOLEAN s,printed,same,n,pos,result,low,high,unexpected:INTEGER',
        )
        for choose, text, position, expected in ((True, '17\n', 3, 18), (False, '290\n', 4, 292)):
            with self.subTest(choose=choose):
                context = dict(files={'left': '17\n', 'right': '290\n'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=1),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=2),
                ])
                doc = self.folder / f'merged-file-origins-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                self.assertCountEqual(report['context_requirements'],
                                      [{'service': 'files', 'address': name} for name in ('left', 'right')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['POS'], values['SAME']), (expected, position, 0))
                self.assertEqual(results['text_output'], text)
                files = results['context']['files']
                self.assertEqual(files['view']['hex'], text.encode('ascii').hex())
                self.assertNotIn('stage', files)
                self.assertEqual('right' in files, choose)

    def test_linked_file_join_appends_to_saved_and_replaced_images_at_their_ends(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE builder('WB','payload') WRITE builder(41,29) CLOSE FILE builder ENDIF "
                    "OPEN FILE stream('APB','payload') WRITE stream(7) end_pos=GET_FILE_POS(stream) "
                    'SET_FILE_POS(stream,0,s) READ stream(n) CLOSE FILE stream '
                    'IF n<0 THEN result=negative ELSE '
                    'SELECT end_pos OF CASE(8): result=n+low CASE(12): result=n+high ENDSELECT ENDIF',
            'VAR builder,stream:FILE choose:BOOLEAN end_pos,s,n,result,low,high,negative:INTEGER',
        )
        for choose, position, expected, contents in (
                (True, 12, 43, '290000001d00000007000000'), (False, 8, 20, '1300000007000000')):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '13000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=1),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=2),
                ])
                doc = self.folder / f'merged-file-append-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'),
                                  ('LOW', 'conditional'), ('NEGATIVE', 'conditional')])
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'payload'}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['END_POS']), (expected, position))
                self.assertEqual(results['context']['files'], {'payload': {'hex': contents}})

    def test_linked_file_join_validates_each_same_size_saved_origin_separately(self):
        main = self.module(
            'MAIN', "IF choose THEN COPY_FILE('left','view',FALSE,FALSE,s) "
                    "ELSE COPY_FILE('right','view',FALSE,FALSE,s) ENDIF "
                    "n=77 OPEN FILE stream('RO','view') READ stream(n,CR) CLOSE FILE stream",
            'VAR stream:FILE choose:BOOLEAN s,n:INTEGER',
        )
        for choose, expected in ((True, 17), (False, 77)):
            with self.subTest(choose=choose):
                context = dict(files={'left': '17\n', 'right': 'xx\n'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'malformed-file-origin-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed' if choose else 'failed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['N'], expected)

    def test_linked_text_reads_follow_each_image_and_cursor_to_eof(self):
        for left, right, guard in (('7  41', '12 41', 'pos=6'), ('7 41', '123 41', 'ahead=4')):
            main = self.module(
                'MAIN', f"OPEN FILE stream('WO','out') IF choose THEN WRITE stream('{left}',CR) "
                        f"ELSE WRITE stream('{right}',CR) ENDIF CLOSE FILE stream OPEN FILE stream('RO','out') "
                        'READ stream(first) BYTES_AHEAD(stream,ahead,status) READ stream(last,CR) '
                        'pos=GET_FILE_POS(stream) SET_FILE_POS(stream,-1,status) left_at_end=BYTES_LEFT(stream) '
                        'CLOSE FILE stream '
                        f'IF (last=41) AND (left_at_end=0) AND (status=0) AND ({guard}) '
                        'THEN result=first+bias ELSE result=unused ENDIF',
                'VAR stream:FILE choose:BOOLEAN first,last,pos,ahead,left_at_end,status,result,bias,unused:INTEGER',
            )
            for choose, data in ((True, left), (False, right)):
                with self.subTest(left=left, right=right, choose=choose):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                    ])
                    doc = self.folder / f'text-{len(left)}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('BIAS', 'required'), ('CHOOSE', 'required')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    first = data.split()[0]
                    self.assertEqual((values['RESULT'], values['LAST'], values['POS'], values['AHEAD'],
                                      values['LEFT_AT_END'], values['STATUS']),
                                     (int(first) + 1, 41, len(data) + 1, len(data) + 1 - len(first), 0, 0))

    def test_linked_binary_reads_keep_multiple_offsets_for_one_image(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','out') WRITE stream(7,41,41) "
                    'IF choose THEN SET_FILE_POS(stream,0,status) ELSE SET_FILE_POS(stream,4,status) ENDIF '
                    'IF reset_cursor THEN SET_FILE_POS(stream,0,status) ENDIF READ stream(first) READ stream(last) '
                    'SET_FILE_POS(stream,0,status) READ stream(restarted) CLOSE FILE stream '
                    'IF (last=41) AND (restarted=7) THEN result=first+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose,reset_cursor:BOOLEAN first,last,restarted,status,result,bias,unused:INTEGER',
        )
        for choose, reset, expected in ((True, False, 8), (False, False, 42), (False, True, 8)):
            with self.subTest(choose=choose, reset=reset):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='RESET_CURSOR', type='BOOLEAN', value=reset),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / f'offsets-{choose}-{reset}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required'), ('RESET_CURSOR', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_branch_seeks_remain_paired_with_their_binary_images(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','out') "
                    'IF choose THEN WRITE stream(99,41) SET_FILE_POS(stream,4,status) '
                    'ELSE WRITE stream(41) SET_FILE_POS(stream,0,status) ENDIF '
                    'READ stream(last) ahead=BYTES_LEFT(stream) CLOSE FILE stream '
                    'IF (last=41) AND (ahead=0) THEN result=last+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN last,ahead,status,result,bias,unused:INTEGER',
        )
        context = dict(files={}, variables=[
            dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=True),
            dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('CHOOSE', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 42)

    def test_linked_read_requires_every_retained_cursor_to_have_enough_bytes(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','out') WRITE stream(7) "
                    'IF choose THEN SET_FILE_POS(stream,-1,status) ELSE SET_FILE_POS(stream,0,status) ENDIF '
                    'READ stream(value) CLOSE FILE stream',
            'VAR stream:FILE choose:BOOLEAN value,status:INTEGER',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['VALUE'], 7)

    def test_linked_update_writes_at_each_branch_cursor_and_keeps_neighbor_bytes(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('WB','out') WRITE stream(7,41,61) "
                    "CLOSE FILE stream OPEN FILE stream('UDB','out') SET_FILE_POS(stream,4,status) "
                    "ELSE OPEN FILE stream('WB','out') WRITE stream(41,61) "
                    "CLOSE FILE stream OPEN FILE stream('UDB','out') SET_FILE_POS(stream,0,status) ENDIF "
                    'WRITE stream(supplied) BYTES_AHEAD(stream,ahead,status) READ stream(last) CLOSE FILE stream '
                    'IF (last=61) AND (ahead=4) AND (status=0) THEN result=last+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN ahead,last,status,result,bias,unused,supplied:INTEGER',
        )
        for choose, expected in ((True, '07000000120000003d000000'), (False, '120000003d000000')):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=18),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / f'update-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required'), ('SUPPLIED', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 62)
                self.assertEqual(results['context']['files'], {'out': {'hex': expected}})

    def test_linked_append_uses_each_known_end_despite_absolute_seek(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','out') IF choose THEN WRITE stream(7) ELSE WRITE stream(7,41) ENDIF "
                    "CLOSE FILE stream OPEN FILE stream('APB','out') "
                    'SET_FILE_POS(stream,0,status) WRITE stream(9) end_pos=GET_FILE_POS(stream) '
                    'ahead=BYTES_LEFT(stream) SET_FILE_POS(stream,0,status) READ stream(first) CLOSE FILE stream '
                    'IF (first=7) AND (ahead=0) THEN result=first+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN end_pos,ahead,first,status,result,bias,unused:INTEGER',
        )
        for choose, end, expected in ((True, 8, '0700000009000000'), (False, 12, '070000002900000009000000')):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / f'append-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['END_POS'], values['AHEAD']), (8, end, 0))
                self.assertEqual(results['context']['files'], {'out': {'hex': expected}})

    def test_linked_update_stays_partial_if_any_branch_cannot_fit(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','out') WRITE stream(7) CLOSE FILE stream "
                    "OPEN FILE stream('UDB','out') "
                    'IF choose THEN SET_FILE_POS(stream,-1,status) ELSE SET_FILE_POS(stream,0,status) ENDIF '
                    'WRITE stream(41) CLOSE FILE stream',
            'VAR stream:FILE choose:BOOLEAN status:INTEGER',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['context']['files'], {'out': {'hex': '29000000'}})

    def test_linked_compare_writes_report_at_each_branch_cursor(self):
        main = self.module(
            'MAIN', "OPEN FILE source('WB','a') WRITE source(7) CLOSE FILE source "
                    "OPEN FILE source('WB','b') WRITE source(9) CLOSE FILE source "
                    "OPEN FILE output_file('RW','out') IF choose THEN WRITE output_file('AA') "
                    "ELSE WRITE output_file('BBBB') ENDIF "
                    "COMPARE_FILE('a','b',output_file,FALSE,diff,status) ahead=BYTES_LEFT(output_file) "
                    'CLOSE FILE output_file '
                    'IF (diff=1) AND (status=0) AND (ahead=0) THEN result=diff+bias ELSE result=unused ENDIF',
            'VAR source,output_file:FILE choose:BOOLEAN diff,status,ahead,result,bias,unused:INTEGER',
        )
        for choose, prefix in ((True, b'AA'), (False, b'BBBB')):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / f'compare-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 2)
                data = bytes.fromhex(results['context']['files']['out']['hex'])
                self.assertTrue(data.startswith(prefix))
                self.assertEqual(json.loads(data[len(prefix):])['first_difference'], 1)

    def test_linked_bounded_comparison_at_alternative_offsets_allows_later_overwrite(self):
        pad = 'X' * 160
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','report') IF choose THEN WRITE stream('AA') "
                    "ELSE WRITE stream('AAAA') ENDIF "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'SET_FILE_POS(stream,0,status) READ stream(head::2) '
                    f"WRITE stream('{pad}') SET_FILE_POS(stream,-1,status) end_pos=GET_FILE_POS(stream) "
                    'CLOSE FILE stream '
                    "IF (head='AA') AND (end_pos=162) THEN result=diff+bias ELSE result=unused ENDIF",
            'VAR stream:FILE choose:BOOLEAN head:STRING[2] diff,status,end_pos,result,bias,unused:INTEGER',
        )
        context = dict(files={'a': 'x', 'b': 'y'}, variables=[
            dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
            dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('CHOOSE', 'required')])
        self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': name} for name in ('a', 'b')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 2)
        self.assertEqual(bytes.fromhex(results['context']['files']['report']['hex']), ('AA' + pad).encode('ascii'))

    def test_linked_bounded_append_preserves_prefix_and_end_across_branches(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RW','report') WRITE stream('TAG!') "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) before_close=BYTES_LEFT(stream) "
                    "CLOSE FILE stream OPEN FILE stream('AP','report') on_open=BYTES_LEFT(stream) "
                    'SET_FILE_POS(stream,0,status) '
                    "IF choose THEN WRITE stream('ABC',CR) ELSE WRITE stream('YZ',CR) ENDIF "
                    'BYTES_AHEAD(stream,ahead,status) end_pos=GET_FILE_POS(stream) CLOSE FILE stream '
                    "OPEN FILE stream('RB','report') READ stream(head::4) "
                    'SET_FILE_POS(stream,-1,status) after_seek=BYTES_LEFT(stream) CLOSE FILE stream '
                    "IF (before_close=0) AND (on_open=0) AND (ahead=0) AND (after_seek=0) AND (head='TAG!') "
                    'THEN result=diff+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN head:STRING[4] '
            'diff,status,end_pos,before_close,on_open,ahead,after_seek,result,bias,unused:INTEGER',
        )
        for choose, data, suffix, expected in ((True, 'x', b'ABC\n', 3), (False, 'y', b'YZ\n', 4)):
            with self.subTest(choose=choose):
                context = dict(files={'a': 'x', 'b': data}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=3),
                ])
                doc = self.folder / f'bounded-append-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required')])
                self.assertEqual(report['context_requirements'],
                                 [{'service': 'files', 'address': name} for name in ('a', 'b')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                file_bytes = bytes.fromhex(results['context']['files']['report']['hex'])
                self.assertEqual((values['RESULT'], values['END_POS'], values['AHEAD']), (expected, len(file_bytes), 0))
                self.assertTrue(file_bytes.startswith(b'TAG!'))
                self.assertTrue(file_bytes.endswith(suffix))
                self.assertEqual(json.loads(file_bytes[4:-len(suffix)])['first_difference'], expected - 3)

    def test_linked_bounded_eof_seek_allows_binary_write_and_another_report(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','report') WRITE stream('XYZ') "
                    "COMPARE_FILE('a','b',stream,FALSE,first_diff,status) "
                    'SET_FILE_POS(stream,-1,status) WRITE stream(supplied) after_write=BYTES_LEFT(stream) '
                    "COMPARE_FILE('a','b',stream,FALSE,second_diff,status) after_report=BYTES_LEFT(stream) "
                    'SET_FILE_POS(stream,0,status) READ stream(head::3) CLOSE FILE stream '
                    "IF (after_write=0) AND (after_report=0) AND (head='XYZ') "
                    'THEN result=first_diff+second_diff+bias ELSE result=unused ENDIF',
            'VAR stream:FILE head:STRING[3] '
            'first_diff,second_diff,status,after_write,after_report,result,bias,unused,supplied:INTEGER',
        )
        context = dict(files={'a': 'x', 'b': 'y'}, variables=[
            dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=42),
            dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('SUPPLIED', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 3)
        file_bytes = bytes.fromhex(results['context']['files']['report']['hex'])
        first, second = file_bytes.split(b'*\0\0\0')
        self.assertTrue(first.startswith(b'XYZ'))
        self.assertEqual(first[3:], second)
        self.assertEqual(json.loads(second)['first_difference'], 1)

    def test_linked_bounded_cursor_join_keeps_absolute_and_eof_writes(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','report') WRITE stream('TAG') "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'IF choose THEN SET_FILE_POS(stream,-1,status) ELSE SET_FILE_POS(stream,0,status) ENDIF '
                    "WRITE stream('X') WRITE stream('Y') remaining=BYTES_LEFT(stream) "
                    'pos=GET_FILE_POS(stream) SET_FILE_POS(stream,2,status) READ stream(neighbor::1) '
                    'CLOSE FILE stream '
                    "IF neighbor='G' THEN "
                    'IF remaining=0 THEN result=at_end ELSE result=at_start ENDIF ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN neighbor:STRING[1] '
            'diff,status,remaining,pos,result,at_end,at_start,unused:INTEGER',
        )
        for choose, expected in ((True, 12), (False, 24)):
            with self.subTest(choose=choose):
                context = dict(files={'a': 'x', 'b': 'y'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='AT_END', type='INTEGER', value=12),
                    dict(program='MAIN', path='AT_START', type='INTEGER', value=24),
                ])
                doc = self.folder / f'mixed-write-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('AT_END', 'conditional'), ('AT_START', 'conditional'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                data = bytes.fromhex(results['context']['files']['report']['hex'])
                self.assertEqual((values['RESULT'], values['NEIGHBOR']), (expected, 'G'))
                self.assertEqual(values['POS'], len(data) if choose else 2)
                self.assertEqual(values['REMAINING'], len(data) - values['POS'])
                self.assertTrue(data.startswith(b'TAG{' if choose else b'XYG{'))
                if choose:
                    self.assertTrue(data.endswith(b'XY'))

    def test_linked_comparison_keeps_mixed_cursor_destinations_for_later_write(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','report') WRITE stream('TAG') "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'IF choose THEN SET_FILE_POS(stream,-1,status) ELSE SET_FILE_POS(stream,0,status) ENDIF '
                    "COMPARE_FILE('a','a',stream,FALSE,equal,status) WRITE stream('Q') CLOSE FILE stream "
                    'IF (equal=0) AND (status=0) THEN result=diff+bias ELSE result=unused ENDIF',
            'VAR stream:FILE choose:BOOLEAN diff,equal,status,result,bias,unused:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'a': 'x', 'b': 'y'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=2),
                ])
                doc = self.folder / f'mixed-compare-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 3)
                data = bytes.fromhex(results['context']['files']['report']['hex'])
                self.assertTrue(data.startswith(b'TAG{' if choose else b'{'))
                record_start = data.find(b'\n') + 1 if choose else 0
                record_end = data.index(b'\n', record_start) + 1
                self.assertEqual(json.loads(data[record_start:record_end])['first_difference'], 0)
                self.assertEqual(data[record_end:record_end + 1], b'Q')

    def test_linked_mixed_cursor_update_stays_partial_when_eof_cannot_fit(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RWB','report') WRITE stream('TAG') "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) CLOSE FILE stream "
                    "OPEN FILE stream('UDB','report') "
                    'IF choose THEN SET_FILE_POS(stream,-1,status) ELSE SET_FILE_POS(stream,0,status) ENDIF '
                    "WRITE stream('X') CLOSE FILE stream",
            'VAR stream:FILE choose:BOOLEAN diff,status:INTEGER',
        )
        context = dict(files={'a': 'x', 'b': 'y'}, variables=[
            dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertTrue(bytes.fromhex(results['context']['files']['report']['hex']).startswith(b'XAG'))

    def test_linked_interior_comparison_bounds_follow_in_place_writes_and_queries(self):
        pad = 'Z' * 240
        main = self.module(
            'MAIN', f"OPEN FILE stream('WB','report') WRITE stream('{pad}') CLOSE FILE stream "
                    "OPEN FILE stream('UDB','report') COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'first_pos=GET_FILE_POS(stream) BYTES_AHEAD(stream,ahead,status) '
                    "COMPARE_FILE('a','a',stream,FALSE,equal,status) WRITE stream(supplied) "
                    'last_pos=GET_FILE_POS(stream) SET_FILE_POS(stream,239,status) READ stream(last::1) '
                    'CLOSE FILE stream '
                    "IF (first_pos>=91) AND (first_pos<=104) AND (ahead>=136) AND (ahead<=149) AND (equal=0) "
                    'AND (last_pos>=180) AND (last_pos<=210) THEN '
                    "IF last='Z' THEN result=diff+bias ELSE result=unused ENDIF ELSE result=unused ENDIF",
            'VAR stream:FILE last:STRING[1] '
            'diff,status,first_pos,ahead,equal,last_pos,result,supplied,bias,unused:INTEGER',
        )
        for data, expected in (('x', 3), ('y', 4)):
            with self.subTest(data=data):
                context = dict(files={'a': 'x', 'b': data}, variables=[
                    dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=42),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=3),
                ])
                doc = self.folder / f'interior-compare-{data}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('SUPPLIED', 'required')])
                self.assertEqual(report['context_requirements'],
                                 [{'service': 'files', 'address': name} for name in ('a', 'b')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['RESULT'], expected)
                raw = bytes.fromhex(results['context']['files']['report']['hex'])
                first = values['FIRST_POS']
                last = values['LAST_POS']
                self.assertEqual(json.loads(raw[:first])['first_difference'], expected - 3)
                self.assertEqual(json.loads(raw[first:last - 4])['first_difference'], 0)
                self.assertEqual(raw[last - 4:last], b'*\0\0\0')
                self.assertEqual(raw[last:], b'Z' * (240 - last))

    def test_linked_interior_comparison_does_not_assume_worst_case_write_fits(self):
        main = self.module(
            'MAIN', f"OPEN FILE stream('WB','report') WRITE stream('{'Z' * 105}') CLOSE FILE stream "
                    "OPEN FILE stream('UDB','report') COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'WRITE stream(42) pos=GET_FILE_POS(stream) CLOSE FILE stream',
            'VAR stream:FILE diff,status,pos:INTEGER',
        )
        prepared = self.create(main, discover=True, context=dict(files={'a': 'x', 'b': 'y'}))
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        end = results['programs']['MAIN']['values']['POS']
        data = bytes.fromhex(results['context']['files']['report']['hex'])
        self.assertEqual(data[end - 4:end], b'*\0\0\0')
        self.assertEqual(len(data), 105)

    def test_linked_interior_comparison_can_read_and_write_the_untouched_suffix(self):
        main = self.module(
            'MAIN', f"OPEN FILE stream('WB','report') WRITE stream('{'Z' * 140}') CLOSE FILE stream "
                    "OPEN FILE stream('UDB','report') COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'READ stream(head::1) READ stream(pair::2) '
                    "WRITE stream('M') READ stream(tail::1) CLOSE FILE stream "
                    "IF (head='Z') AND (pair='ZZ') AND (tail='Z') THEN result=diff+bias ELSE result=unused ENDIF",
            'VAR stream:FILE diff,status,result,bias,unused:INTEGER head,tail:STRING[1] pair:STRING[2]',
        )
        for data, expected in (('x', 3), ('y', 4)):
            with self.subTest(data=data):
                context = dict(files={'a': 'x', 'b': data}, variables=[
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=3),
                ])
                doc = self.folder / f'interior-read-{data}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('BIAS', 'required')])
                self.assertEqual(report['context_requirements'],
                                 [{'service': 'files', 'address': name} for name in ('a', 'b')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['HEAD'], values['PAIR'], values['TAIL']),
                                 (expected, 'Z', 'ZZ', 'Z'))
                raw = bytes.fromhex(results['context']['files']['report']['hex'])
                end = raw.index(b'\n') + 1
                self.assertEqual(raw[end:], b'ZZZM' + b'Z' * (136 - end))

    def test_linked_interior_comparison_text_read_converges_at_record_boundary(self):
        main = self.module(
            'MAIN', f"OPEN FILE stream('WO','report') WRITE stream('{'Z' * 112}',CR,'41',CR) CLOSE FILE stream "
                    "OPEN FILE stream('UD','report') COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'READ stream(head::1,CR) pos=GET_FILE_POS(stream) READ stream(n,CR) '
                    'left=BYTES_LEFT(stream) CLOSE FILE stream '
                    "IF (head='Z') AND (pos=113) AND (n=41) AND (left=0) "
                    'THEN result=n+bias ELSE result=unused ENDIF',
            'VAR stream:FILE diff,status,pos,n,left,result,bias,unused:INTEGER head:STRING[1]',
        )
        context = dict(files={'a': 'x', 'b': 'y'}, variables=[
            dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('BIAS', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['RESULT'], values['POS'], values['LEFT']), (42, 113, 0))

    def test_linked_interior_comparison_read_fails_discovery_if_any_cursor_could_cross_eof(self):
        main = self.module(
            'MAIN', f"OPEN FILE stream('WB','report') WRITE stream('{'Z' * 105}') CLOSE FILE stream "
                    "OPEN FILE stream('UDB','report') COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                    'READ stream(chars::2) CLOSE FILE stream',
            'VAR stream:FILE diff,status:INTEGER chars:STRING[2]',
        )
        prepared = self.create(main, discover=True, context=dict(files={'a': 'x', 'b': 'y'}))
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['CHARS'], 'ZZ')

    def test_linked_interior_comparison_does_not_recover_untracked_suffix_bytes(self):
        main = self.module(
            'MAIN', f"OPEN FILE stream('RWB','report') WRITE stream('{'Z' * 140}') "
                    'SET_FILE_POS(stream,100,status) WRITE stream(supplied) SET_FILE_POS(stream,0,status) '
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) READ stream(head::1) CLOSE FILE stream",
            'VAR stream:FILE diff,status,supplied:INTEGER head:STRING[1]',
        )
        context = dict(files={'a': 'x', 'b': 'y'}, variables=[
            dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=42),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['HEAD'], 'Z')

    def test_linked_absolute_seek_cannot_use_variable_cursor_suffix(self):
        main = self.module(
            'MAIN', f"OPEN FILE stream('RWB','report') WRITE stream('{'Z' * 140}') SET_FILE_POS(stream,0,status) "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) SET_FILE_POS(stream,95,status) "
                    'READ stream(head::1) CLOSE FILE stream',
            'VAR stream:FILE diff,status:INTEGER head:STRING[1]',
        )
        prepared = self.create(main, discover=True, context=dict(files={'a': 'x', 'b': 'y'}))
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['HEAD'], 'Z')

    def test_linked_text_reads_use_verified_records_before_untracked_ascii_tail(self):
        for attributes, pad, terminator in (
            ('', '', b'\n'),
            ('SET_FILE_ATR(stream,ATR_EOL,124) ', 'Z' * 240, b'|'),
        ):
            main = self.module(
                'MAIN', attributes + "OPEN FILE stream('RW','report') "
                        f"WRITE stream('17',CR,'39',CR,'{pad}') "
                        "SET_FILE_POS(stream,6,status) COMPARE_FILE('a','b',stream,FALSE,diff,status) "
                        'SET_FILE_POS(stream,0,status) READ stream(first,CR) READ stream(second,CR) '
                        'pos=GET_FILE_POS(stream) left=BYTES_LEFT(stream) CLOSE FILE stream '
                        'IF (first=17) AND (second=39) AND (pos=6) AND (left>=91) '
                        'THEN result=first+second+diff+bias ELSE result=unused ENDIF',
                'VAR stream:FILE first,second,status,diff,pos,left,result,bias,unused:INTEGER',
            )
            for tail, result in (('x', 57), ('y', 58)):
                with self.subTest(terminator=terminator, tail=tail):
                    context = dict(files={'a': 'x', 'b': tail}, variables=[
                        dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                    ])
                    doc = self.folder / f'record-prefix-{terminator.hex()}-{tail}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('BIAS', 'required')])
                    self.assertEqual(report['context_requirements'],
                                     [{'service': 'files', 'address': name} for name in ('a', 'b')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    self.assertEqual((values['RESULT'], values['POS']), (result, 6))
                    data = bytes.fromhex(results['context']['files']['report']['hex'])
                    self.assertTrue(data.startswith(terminator.join((b'17', b'39', b''))))
                    self.assertEqual(json.loads(data[6:data.index(terminator, 6)])['first_difference'], result - 57)

    def test_linked_text_prefix_cannot_hide_possible_non_ascii_tail(self):
        main = self.module(
            'MAIN', "OPEN FILE writer('WO','report') WRITE writer('57',CR) CLOSE FILE writer "
                    "OPEN FILE binary_file('RWB','report') SET_FILE_POS(binary_file,-1,status) "
                    "WRITE binary_file(supplied) CLOSE FILE binary_file OPEN FILE reader('RO','report') "
                    'READ reader(n,CR) CLOSE FILE reader',
            'VAR writer,binary_file,reader:FILE status,supplied,n:INTEGER',
        )
        for supplied, expected in ((42, 'completed'), (200, 'failed')):
            with self.subTest(supplied=supplied):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied),
                ])
                doc = self.folder / f'ascii-tail-{supplied}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertTrue(report['unresolved'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], expected, results['error'])
                if expected == 'completed':
                    self.assertEqual(results['programs']['MAIN']['values']['N'], 57)
                else:
                    self.assertIn('requires ASCII data', results['error']['message'])

    def test_linked_text_read_needs_a_complete_record_for_every_target(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RW','report') WRITE stream('57',CR) "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) SET_FILE_POS(stream,0,status) "
                    'READ stream(first,CR,second,CR) CLOSE FILE stream',
            'VAR stream:FILE diff,status,first,second:INTEGER',
        )
        prepared = self.create(main, discover=True, context=dict(files={'a': 'x', 'b': 'y'}))
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertTrue(report['unresolved'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'failed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['FIRST'], MISSING)

    def test_linked_text_prefix_reads_delimited_tokens_and_fixed_fields(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('RW','report') WRITE stream('17 ABC') "
                    "COMPARE_FILE('a','b',stream,FALSE,diff,status) SET_FILE_POS(stream,0,status) "
                    'READ stream(n,label::4) pos=GET_FILE_POS(stream) CLOSE FILE stream '
                    "IF (n=17) AND (label=' ABC') AND (pos=6) THEN result=n+bias ELSE result=unused ENDIF",
            'VAR stream:FILE n,diff,status,pos,result,bias,unused:INTEGER label:STRING[4]',
        )
        context = dict(files={'a': 'x', 'b': 'y'}, variables=[
            dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('BIAS', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['RESULT'], values['LABEL'], values['POS']), (18, ' ABC', 6))

    def test_linked_text_prefix_does_not_end_a_number_at_unknown_bytes(self):
        main = self.module(
            'MAIN', "OPEN FILE writer('WO','report') WRITE writer('17') CLOSE FILE writer "
                    "OPEN FILE writer('AB','report') WRITE writer(supplied::2) CLOSE FILE writer "
                    "OPEN FILE reader('RO','report') READ reader(n) CLOSE FILE reader",
            'VAR writer,reader:FILE n:INTEGER supplied:STRING[2]',
        )
        for supplied, expected in (('  ', 17), ('34', 1734)):
            with self.subTest(supplied=supplied):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='SUPPLIED', type=['STRING', 2], value=supplied),
                ])
                doc = self.folder / f'numeric-prefix-{expected}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertTrue(report['unresolved'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['N'], expected)

    def test_linked_text_prefix_distinguishes_a_cr_delimiter_from_a_consumed_cr(self):
        for control, complete, expected_pos in (('', True, 2), (',CR', False, 4)):
            main = self.module(
                'MAIN', "SET_FILE_ATR(writer,ATR_EOL,13) OPEN FILE writer('WO','report') "
                        "WRITE writer('17',CR) CLOSE FILE writer OPEN FILE writer('AB','report') "
                        "WRITE writer(supplied::2) CLOSE FILE writer OPEN FILE reader('RO','report') "
                        f'READ reader(n{control}) pos=GET_FILE_POS(reader) CLOSE FILE reader',
                'VAR writer,reader:FILE n,pos:INTEGER supplied:STRING[2]',
            )
            with self.subTest(control=control):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='SUPPLIED', type=['STRING', 2], value='\nX'),
                ])
                doc = self.folder / f'cr-prefix-{complete}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertEqual(report['complete'], complete, report['unresolved'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['N'], values['POS']), (17, expected_pos))

    def test_linked_text_prefix_distinguishes_fixed_width_quotes_from_an_escape(self):
        for width, separator, complete, expected in ((4, '', True, 'A'),
                                                     (0, "WRITE writer(' ') ", True, 'A'),
                                                     (0, '', False, "A'B")):
            main = self.module(
                'MAIN', "OPEN FILE writer('WO','report') WRITE writer('A'::0::2) "
                        f'{separator}CLOSE FILE writer '
                        "OPEN FILE writer('AB','report') WRITE writer(supplied::3) CLOSE FILE writer "
                        f"OPEN FILE reader('RO','report') READ reader(label::{width}::2) CLOSE FILE reader",
                'VAR writer,reader:FILE supplied,label:STRING[8]',
            )
            with self.subTest(width=width, separator=bool(separator)):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='SUPPLIED', type=['STRING', 8], value="'B'"),
                ])
                doc = self.folder / f'quote-prefix-{width}-{bool(separator)}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertEqual(report['complete'], complete, report['unresolved'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['LABEL'], expected)

    def test_linked_branch_file_join_does_not_hide_maybe_uninitialized_short(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','out') IF choose THEN WRITE stream(7::2) "
                    "ELSE WRITE stream(32767::2) ENDIF CLOSE FILE stream "
                    "OPEN FILE stream('RB','out') READ stream(value) CLOSE FILE stream",
            'VAR stream:FILE choose:BOOLEAN value:SHORT',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)])
        prepared = self.create(main, discover=True, context=context)
        self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['VALUE'], MISSING)

    def test_linked_binary_write_shadows_saved_bytes_when_value_is_editable(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('UDB','out') SET_FILE_POS(stream,4,s) WRITE stream(editable) "
                    'SET_FILE_POS(stream,4,s) READ stream(changed) CLOSE FILE stream '
                    'IF changed=9 THEN result=original ELSE result=updated ENDIF',
            'VAR stream:FILE editable,changed,s,result,original,updated:INTEGER',
        )
        context = dict(files={'out': {'hex': '4d0000000900000029000000'}},
                       variables=[dict(program='MAIN', path='EDITABLE', type='INTEGER', value=20),
                                  dict(program='MAIN', path='UPDATED', type='INTEGER', value=99)])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('EDITABLE', 'required'), ('ORIGINAL', 'conditional'), ('UPDATED', 'conditional')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 99)

    def test_linked_binary_read_keeps_matched_field_editable_through_copy_and_array_input(self):
        main = self.module(
            'MAIN', "SET_FILE_ATR(source,ATR_REVERSE) OPEN FILE source('WB','packet') "
                    "WRITE source(11,editable,41) CLOSE FILE source COPY_FILE('packet','mirror',FALSE,FALSE,s) "
                    "SET_FILE_ATR(reader,ATR_REVERSE) OPEN FILE reader('RB','mirror') READ reader(items) "
                    'pos=GET_FILE_POS(reader) CLOSE FILE reader '
                    'IF (items[1]=11) AND (items[3]=41) AND (pos=12) AND (NOT UNINIT(items[2])) THEN '
                    'result=items[2]+bias ELSE result=unused ENDIF',
            'VAR source,reader:FILE items:ARRAY[3] OF INTEGER editable,bias,unused,s,pos,result:INTEGER',
        )
        prepared = self.create(main, discover=True, context={'files': {}})
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('EDITABLE', 'required')])
        _, revision = runner.save_input_value(self.document, ('variable', 'MAIN', 'EDITABLE'),
                                              'INTEGER', '21', expected=self.document.read_bytes())
        runner.save_input_value(self.document, ('variable', 'MAIN', 'BIAS'), 'INTEGER', '1', expected=revision)
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['ITEMS'], values['POS'], values['RESULT']), ([11, 21, 41], 12, 22))
        packet = {'hex': '0000000b0000001500000029'}
        self.assertEqual(results['context']['files'], {'mirror': packet, 'packet': packet})

    def test_linked_binary_read_requires_whole_matching_field_and_checked_writer_type(self):
        for case, writer_setup, expression, overwrite, declaration in (
            ('byte_order', 'SET_FILE_ATR(source,ATR_REVERSE) ', 'editable', '', 'middle:INTEGER'),
            ('clipped', '', 'editable', 'SET_FILE_POS(source,5,s) WRITE source(0::1) ', 'middle:INTEGER'),
            ('type', '', 'editable', '', 'middle:REAL'),
            ('unchecked', '', 'editable+1', '', 'middle:INTEGER'),
        ):
            with self.subTest(case=case):
                main = self.module(
                    'MAIN', writer_setup+"OPEN FILE source('RWB','packet') "
                            f'WRITE source(11,{expression},41) '+overwrite+
                            "CLOSE FILE source OPEN FILE reader('RB','packet') READ reader(first,middle,last) "
                            'CLOSE FILE reader result=first+last',
                    'VAR source,reader:FILE editable,s,first,last,result:INTEGER '+declaration,
                )
                editable = 2147483646 if case == 'unchecked' else 21
                context = dict(files={}, variables=[dict(program='MAIN', path='EDITABLE',
                                                         type='INTEGER', value=editable)])
                document = self.folder / (case+'.run.json')
                prepared = create_project_document([main], document, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                if case == 'unchecked':
                    results = runner.run_document(document)['results']
                    self.assertEqual(results['status'], 'failed')
                    self.assertIn('MAXINT', results['error']['message'])
                    values = results['programs']['MAIN']['values']
                    self.assertEqual((values['FIRST'], values['MIDDLE'], values['LAST']), (MISSING, MISSING, MISSING))
                    self.assertEqual(values['READER']['position'], 0)

    def test_linked_editable_binary_read_keeps_config_turn_guard_and_atomic_batch(self):
        main = self.module(
            'MAIN', "config_value.cfg_turn_no1=2 OPEN FILE stream('WB','packet') "
                    "WRITE stream(11,editable,41) CLOSE FILE stream OPEN FILE stream('RB','packet') "
                    'READ stream(first,config_value.cfg_turn_no1,last) CLOSE FILE stream',
            'VAR stream:FILE config_value:CONFIG editable,first,last:INTEGER',
        )
        context = dict(files={}, variables=[dict(program='MAIN', path='EDITABLE', type='INTEGER', value=8)])
        prepared = self.create(main, context=context, discover=True)
        self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'failed')
        self.assertIn('CONFIG turn numbers', results['error']['message'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['FIRST'], values['CONFIG_VALUE']['CFG_TURN_NO1'], values['LAST']),
                         (MISSING, 2, MISSING))
        self.assertEqual(values['STREAM']['position'], 0)

    def test_linked_binary_write_does_not_prove_narrowing_or_missing_byte(self):
        for case, statement, context in (
            ('narrow', 'WRITE stream(editable::1)',
             {'files': {}, 'variables': [dict(program='MAIN', path='EDITABLE', type='INTEGER', value=200)]}),
            ('byte', 'write_missing(stream)', {'files': {}}),
        ):
            with self.subTest(case=case):
                main = self.module(
                    'MAIN', "OPEN FILE stream('WB','out') "+statement+' CLOSE FILE stream',
                    'VAR stream:FILE editable:INTEGER',
                    'ROUTINE write_missing(v:FILE) VAR missing:BYTE BEGIN WRITE v(missing) END write_missing',
                )
                document = self.folder / (case+'.run.json')
                prepared = create_project_document([main], document, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                results = runner.run_document(document)['results']
                self.assertEqual(results['status'], 'failed')
                expected = 'cannot represent supplied value' if case == 'narrow' else 'BYTE contents are unknown'
                self.assertIn(expected, results['error']['message'])
                self.assertEqual(results['context']['files'], {'out': {'hex': ''}})

    def test_linked_binary_aggregate_write_keeps_checked_record_and_array_order(self):
        types = 'TYPE packet_t=STRUCTURE head:INTEGER slots:ARRAY[2] OF INTEGER label:STRING[4] ENDSTRUCTURE '
        main = self.module(
            'MAIN', "packet.head=11 packet.slots[1]=supplied packet.slots[2]=41 packet.label=tag "
                    "OPEN FILE stream('WB','out') WRITE stream(packet) CLOSE FILE stream "
                    "OPEN FILE stream('RB','out') READ stream(copied) pos=GET_FILE_POS(stream) CLOSE FILE stream "
                    'IF (copied.head=11) AND (copied.slots[2]=41) AND (pos=16) AND (NOT UNINIT(copied.slots[1])) '
                    'THEN result=copied.slots[1]+bias ELSE result=unused ENDIF',
            types+'VAR stream:FILE packet,copied:packet_t supplied,bias,result,pos,unused:INTEGER tag:STRING[8]',
        )
        context = dict(files={}, variables=[
            dict(program='MAIN', path=path, type=schema, value=value)
            for path, schema, value in [('SUPPLIED', 'INTEGER', 21), ('BIAS', 'INTEGER', 1), ('TAG', ['STRING', 8], 'XY')]
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('SUPPLIED', 'required'), ('TAG', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['POS'], values['RESULT']), (16, 22))
        self.assertEqual(values['COPIED'], {'HEAD': 11, 'SLOTS': [21, 41], 'LABEL': 'XY\0\0'})
        self.assertEqual(results['context']['files'], {'out': {'hex': '0b000000150000002900000058590000'}})

    def test_linked_binary_path_and_queue_write_reuses_initialized_editable_fields(self):
        types = 'TYPE row_t=STRUCTURE mark:INTEGER amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        declarations = (types+'VAR stream:FILE route,receiver:route_t source_queue,receiver_queue:QUEUE_TYPE '
                        'data,other:ARRAY[2] OF INTEGER supplied,result,bias,unused,entry,status,read_value:INTEGER')
        main = self.module(
            'MAIN', 'APPEND_NODE(route,status) APPEND_NODE(receiver,status) '
                    'route[1].mark=11 route[1].amount=supplied INIT_QUEUE(source_queue) INIT_QUEUE(receiver_queue) '
                    'APPEND_QUEUE(0,source_queue,data,entry,status) APPEND_QUEUE(0,receiver_queue,other,entry,status) '
                    "OPEN FILE stream('RB','seed') READ stream(source_queue) CLOSE FILE stream "
                    "OPEN FILE stream('WB','out') WRITE stream(route,source_queue) CLOSE FILE stream "
                    "OPEN FILE stream('RB','out') READ stream(receiver,receiver_queue) CLOSE FILE stream "
                    'GET_QUEUE(receiver_queue,other,read_value,entry,status) '
                    'IF (receiver[1].mark=11) AND (entry=1) AND (NOT UNINIT(receiver[1].amount)) '
                    'THEN result=read_value+bias ELSE result=unused ENDIF',
            declarations,
        )
        context = dict(files={'seed': {'hex': '1d000000'}}, variables=[
            dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=21),
            dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
        ])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('SUPPLIED', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['RESULT'], values['ENTRY'], values['READ_VALUE']), (30, 1, 29))
        self.assertEqual(values['RECEIVER']['nodes'], [{'MARK': 11, 'AMOUNT': 21}])
        self.assertEqual(results['context']['files']['out'], {'hex': '0b000000150000001d000000'})

    def test_linked_binary_aggregate_rejects_missing_and_unbounded_editable_fields(self):
        for case, body, declarations, context, error in (
            ('missing', 'items[1]=11 WRITE stream(items)',
             'items:ARRAY[2] OF INTEGER', {'files': {}}, 'uninitialized'),
            ('real', 'items[1]=11 items[2]=supplied WRITE stream(items)',
             'items:ARRAY[2] OF REAL supplied:REAL',
             {'files': {}, 'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=1e100)]},
             'cannot represent supplied value'),
        ):
            with self.subTest(case=case):
                main = self.module('MAIN', "OPEN FILE stream('WB','out') "+body+' CLOSE FILE stream',
                                   'VAR stream:FILE '+declarations)
                doc = self.folder / (case+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'failed')
                self.assertIn(error, results['error']['message'])
                self.assertEqual(results['context']['files'], {'out': {'hex': ''}})

    def test_linked_queue_edits_keep_editable_payloads_and_known_ids_without_files(self):
        main = self.module(
            'MAIN', 'build_queue(queue,backing,tail,first_id,status) INSERT_QUEUE(head,first_id,queue,backing,status) '
                    'MODIFY_QUEUE(replacement,first_id,queue,backing,status) APPEND_QUEUE(41,queue,backing,new_id,status) '
                    'COPY_QUEUE(queue,backing,0,0,copied,copied_count,status) GET_QUEUE(queue,backing,item,item_id,status) '
                    'IF (item_id=2) AND (first_id=1) AND (new_id=3) AND (copied_count=3) AND (status=0) '
                    'AND (NOT UNINIT(backing[1])) THEN result=item+bias ELSE result=unused ENDIF',
            'VAR queue FROM LIB:QUEUE_TYPE backing,copied:ARRAY[3] OF INTEGER '
            'tail,head,replacement,first_id,new_id,item,item_id,copied_count,status,bias,result,unused:INTEGER',
            'ROUTINE build_queue(q:QUEUE_TYPE; buffer:ARRAY[*] OF INTEGER; v,key,status:INTEGER) FROM LIB',
        )
        lib = self.module(
            'LIB', declarations='VAR queue:QUEUE_TYPE',
            routines=('ROUTINE build_queue(q:QUEUE_TYPE; buffer:ARRAY[*] OF INTEGER; v,key,status:INTEGER) '
                      'BEGIN INIT_QUEUE(q) APPEND_QUEUE(v,q,buffer,key,status) END build_queue'),
        )
        context = dict(variables=[dict(program='MAIN', path=path, type='INTEGER', value=value)
                                  for path, value in [('TAIL', 7), ('HEAD', 19), ('REPLACEMENT', 29), ('BIAS', 1)]])
        prepared = self.create(main, lib, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('BIAS', 'required'), ('HEAD', 'required'), ('REPLACEMENT', 'required'), ('TAIL', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['RESULT'], values['BACKING'], values['COPIED']), (20, [29, 41, 0], [19, 29, 41]))
        self.assertEqual(results['programs']['LIB']['values']['QUEUE']['entries'], [[1, 29], [3, 41]])

    def test_linked_full_queue_does_not_invent_an_entry_id_for_editable_payload(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(17,queue,backing,entry,status) attempted=61 '
                    'APPEND_QUEUE(supplied,queue,backing,attempted,status) append_status=status '
                    'INSERT_QUEUE(supplied,selector,queue,backing,status) '
                    'IF (status=2) AND (append_status=2) AND (attempted=61) AND (backing[1]=17) '
                    'THEN result=22 ELSE result=unused ENDIF',
            'VAR queue:QUEUE_TYPE backing:ARRAY[1] OF INTEGER '
            'supplied,selector,entry,status,append_status,attempted,result,unused:INTEGER',
        )
        context = dict(variables=[dict(program='MAIN', path=path, type='INTEGER', value=value)
                                  for path, value in [('SUPPLIED', 99), ('SELECTOR', 1)]])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('SELECTOR', 'required'), ('SUPPLIED', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['RESULT'], values['ATTEMPTED'], values['STATUS']), (22, 61, 2))
        self.assertEqual(values['QUEUE']['entries'], [[1, 17]])

    def test_linked_modify_queue_joins_editable_entry_selection(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(7,queue,backing,entry,status) '
                    'MODIFY_QUEUE(supplied,selector,queue,backing,status) '
                    'IF status=0 THEN result=changed ELSE result=missing ENDIF',
            'VAR queue:QUEUE_TYPE backing:ARRAY[2] OF INTEGER supplied,selector,entry,status,result,changed,missing:INTEGER',
        )
        for selector, expected in ((1, 17), (2, 91)):
            with self.subTest(selector=selector):
                context = dict(variables=[dict(program='MAIN', path=path, type='INTEGER', value=value)
                                          for path, value in [('SUPPLIED', 73), ('SELECTOR', selector),
                                                              ('CHANGED', 17), ('MISSING', 91)]])
                doc = self.folder / (str(selector)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHANGED', 'conditional'), ('MISSING', 'conditional'),
                                  ('SELECTOR', 'required'), ('SUPPLIED', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['RESULT'], expected)
                self.assertEqual(values['QUEUE']['entries'], [[1, 73 if selector == 1 else 7]])

    def test_linked_editable_modify_retains_facts_for_large_queues(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) step=0 FOR step=1 TO 30 DO '
                    'APPEND_QUEUE(step,queue,backing,entry,status) ENDFOR '
                    'MODIFY_QUEUE(17,selector,queue,backing,status) '
                    'IF (backing[17]=17) AND (backing[31]=0) THEN '
                    'IF status=0 THEN result=hit ELSE result=miss ENDIF ELSE result=unused ENDIF',
            'VAR queue:QUEUE_TYPE backing:ARRAY[31] OF INTEGER '
            'step,entry,status,selector,result,hit,miss,unused:INTEGER',
        )
        for selector, expected in ((1, 17), (17, 17), (999, 91)):
            with self.subTest(selector=selector):
                context = dict(variables=[dict(program='MAIN', path=path, type='INTEGER', value=value)
                                          for path, value in [('SELECTOR', selector), ('HIT', 17), ('MISS', 91)]])
                doc = self.folder / (str(selector)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIT', 'conditional'), ('MISS', 'conditional'), ('SELECTOR', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                rows = [17 if index == selector else index for index in range(1, 31)]
                self.assertEqual(values['RESULT'], expected)
                self.assertEqual(values['QUEUE']['entries'], [[index, value] for index, value in enumerate(rows, 1)])
                self.assertEqual(values['BACKING'], rows + [0])

    def test_linked_editable_modify_validates_replacement_only_when_reachable(self):
        for seed in (False, True):
            with self.subTest(seed=seed):
                append = 'APPEND_QUEUE(17,queue,backing,entry,status) ' if seed else ''
                main = self.module(
                    'MAIN', 'INIT_QUEUE(queue) ' + append + 'MODIFY_QUEUE(MAXINT,selector,queue,backing,status) '
                            'IF status=0 THEN GET_QUEUE(queue,backing,result,entry,status) ENDIF',
                    'VAR queue:QUEUE_TYPE backing:ARRAY[2] OF INTEGER entry,status,selector,result:INTEGER',
                )
                context = dict(variables=[dict(program='MAIN', path='SELECTOR', type='INTEGER', value=1)])
                doc = self.folder / (str(seed)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertEqual(prepared['inputs']['template']['discovery']['complete'], not seed)
                results = runner.run_document(doc)['results']
                if seed:
                    self.assertEqual(results['status'], 'failed')
                    self.assertIn('MAXINT', results['error']['message'])
                else:
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual(results['programs']['MAIN']['values']['STATUS'], 1)

    def test_linked_copy_queue_joins_finite_selectors_and_preserves_uncopied_cells(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(10,queue,backing,entry,status) '
                    'APPEND_QUEUE(20,queue,backing,entry,status) APPEND_QUEUE(30,queue,backing,entry,status) '
                    'copied[1]=101 copied[2]=102 copied[3]=103 '
                    'IF from_head THEN selector=0 ELSE selector=entry ENDIF '
                    'IF skip_first THEN skip=1 ELSE skip=0 ENDIF '
                    'COPY_QUEUE(queue,backing,selector,skip,copied,count,status) '
                    'IF (status=0) AND (NOT UNINIT(copied[1])) AND (NOT UNINIT(copied[3])) '
                    'THEN result=count+bias ELSE result=unused ENDIF',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[3] OF INTEGER '
            'entry,status,selector,skip,count,result,bias,unused:INTEGER from_head,skip_first:BOOLEAN',
        )
        for from_head, skip_first, count, copied in (
            (True, False, 3, [10, 20, 30]), (True, True, 2, [20, 30, 103]),
            (False, False, 1, [30, 102, 103]), (False, True, 0, [101, 102, 103]),
        ):
            with self.subTest(from_head=from_head, skip_first=skip_first):
                context = dict(variables=[dict(program='MAIN', path=path, type=schema, value=value)
                                          for path, schema, value in [('FROM_HEAD', 'BOOLEAN', from_head),
                                                                      ('SKIP_FIRST', 'BOOLEAN', skip_first),
                                                                      ('BIAS', 'INTEGER', 1)]])
                doc = self.folder / (f'{int(from_head)}-{int(skip_first)}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('FROM_HEAD', 'required'), ('SKIP_FIRST', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['RESULT'], values['COPIED']), (count, count + 1, copied))
                self.assertEqual(values['QUEUE']['entries'], [[1, 10], [2, 20], [3, 30]])

    def test_linked_queue_copy_follows_editable_byte_controls(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(10,queue,backing,entry,status) '
                    'APPEND_QUEUE(20,queue,backing,entry,status) APPEND_QUEUE(30,queue,backing,entry,status) '
                    'copied[1]=101 copied[2]=102 copied[3]=103 '
                    'COPY_QUEUE(queue,backing,selector,skip,copied,count,status) '
                    'IF UNINIT(copied[3]) THEN result=unused ELSE result=copied[3] ENDIF '
                    'IF status=0 THEN result=result+hit ELSE result=result+miss ENDIF',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[3] OF INTEGER '
            'entry,status,count,result,unused,hit,miss:INTEGER selector,skip:BYTE',
        )
        for selector, skip, count, status, copied in (
            (0, 0, 3, 0, [10, 20, 30]),
            (2, 0, 2, 0, [20, 30, 103]),
            (3, 255, 0, 0, [101, 102, 103]),
            (255, 255, 0, 1, [101, 102, 103]),
        ):
            with self.subTest(selector=selector, skip=skip):
                context = dict(variables=[dict(program='MAIN', path=path, type=schema, value=value)
                                          for path, schema, value in [('SELECTOR', 'BYTE', selector),
                                                                      ('SKIP', 'BYTE', skip),
                                                                      ('HIT', 'INTEGER', 100),
                                                                      ('MISS', 'INTEGER', 200)]])
                doc = self.folder / (f'{selector}-{skip}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIT', 'conditional'), ('MISS', 'conditional'),
                                  ('SELECTOR', 'required'), ('SKIP', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['STATUS'], values['COPIED']), (count, status, copied))
                self.assertEqual(values['RESULT'], copied[-1] + (100 if status == 0 else 200))

    def test_linked_large_copy_distinguishes_guaranteed_and_optional_writes(self):
        main = self.module(
            'MAIN', 'COPY_QUEUE(queue,backing,0,skip,copied,count,status) '
                    'IF status=0 THEN result=copied[25]+copied[30] ELSE result=unused ENDIF',
            'VAR queue:QUEUE_TYPE backing:ARRAY[280] OF INTEGER copied:ARRAY[30] OF INTEGER '
            'skip:BYTE count,status,result,unused:INTEGER',
        )
        initial = dict(initialized=True, sequence=280, entries=[[entry, entry] for entry in range(1, 281)])
        for skip, count, expected in ((0, 30, 55), (255, 25, 377)):
            with self.subTest(skip=skip):
                context = dict(variables=[
                    dict(program='MAIN', path='QUEUE', type='QUEUE_TYPE', value=initial),
                    dict(program='MAIN', path='SKIP', type='BYTE', value=skip),
                    dict(program='MAIN', path='COPIED', type=['ARRAY', 30, ['INTEGER']], value=[0] * 29 + [97]),
                ])
                doc = self.folder / (str(skip)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('COPIED[30]', 'conditional'), ('SKIP', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['STATUS'], values['RESULT']), (count, 0, expected))
                self.assertEqual(values['QUEUE']['entries'], initial['entries'])

    def test_linked_large_copy_retains_equal_payloads_and_untouched_tail(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) step=0 FOR step=1 TO 30 DO '
                    'APPEND_QUEUE(7,queue,backing,entry,status) ENDFOR '
                    'copied[1]=7 copied[31]=90 '
                    'COPY_QUEUE(queue,backing,selector,skip,copied,count,status) '
                    'IF (copied[1]=7) AND (copied[31]=90) THEN '
                    'IF status=0 THEN result=hit ELSE result=miss ENDIF ELSE result=unused ENDIF',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[31] OF INTEGER step,entry,count,status,result,hit,miss,unused:INTEGER '
            'selector,skip:BYTE',
        )
        for selector, skip, count, status, result in ((1, 0, 30, 0, 10), (30, 255, 0, 0, 10), (255, 0, 0, 1, 20)):
            with self.subTest(selector=selector, skip=skip):
                context = dict(variables=[dict(program='MAIN', path=path, type=schema, value=value)
                                          for path, schema, value in [('SELECTOR', 'BYTE', selector),
                                                                      ('SKIP', 'BYTE', skip),
                                                                      ('HIT', 'INTEGER', 10),
                                                                      ('MISS', 'INTEGER', 20)]])
                doc = self.folder / (f'{selector}-{skip}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIT', 'conditional'), ('MISS', 'conditional'),
                                  ('SELECTOR', 'required'), ('SKIP', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['STATUS'], values['RESULT']), (count, status, result))
                self.assertEqual((values['COPIED'][0], values['COPIED'][-1]), (7, 90))

    def test_linked_queue_narrow_edits_cannot_select_ids_above_type_limit(self):
        lib = self.module('LIB', declarations='VAR queue:QUEUE_TYPE')
        for kind, limit in (('BYTE', 255), ('SHORT', 32766)):
            with self.subTest(kind=kind):
                unreachable = limit + 1
                main = self.module(
                    'MAIN', 'INSERT_QUEUE(19,selector,queue,backing,ins) MODIFY_QUEUE(29,selector,queue,backing,changed) '
                            'DELETE_QUEUE(selector,queue,backing,removed) '
                            'IF (ins=1) AND (changed=1) AND (removed=1) THEN '
                            'GET_QUEUE(queue,backing,val,key,status) ELSE val=unused ENDIF '
                            f'IF (key={unreachable}) AND (status=0) THEN result=val ELSE result=unused ENDIF '
                            'APPEND_QUEUE(57,queue,backing,next_id,status)',
                    f'VAR queue FROM LIB:QUEUE_TYPE backing:ARRAY[2] OF INTEGER selector:{kind} '
                    'ins,changed,removed,val,key,next_id,status,result,unused:INTEGER',
                )
                initial = dict(initialized=True, sequence=unreachable, entries=[[unreachable, 43]])
                context = dict(variables=[dict(program='LIB', path='QUEUE', type='QUEUE_TYPE', value=initial),
                                          dict(program='MAIN', path='SELECTOR', type=kind, value=limit)])
                doc = self.folder / (kind+'.run.json')
                prepared = create_project_document([main, lib], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('SELECTOR', 'required')])
                self.assertEqual(report['binding_storage'],
                                 [dict(program='LIB', path='QUEUE', type=['QUEUE_TYPE'])])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['INS'], values['CHANGED'], values['REMOVED'], values['RESULT']), (1, 1, 1, 43))
                self.assertEqual(values['NEXT_ID'], unreachable + 1)
                queue = results['programs']['LIB']['values']['QUEUE']
                self.assertEqual(queue['entries'], [[unreachable + 1, 57]])

    def test_linked_copy_uses_signed_mod_bounds_after_routine_and_branch(self):
        main = self.module(
            'MAIN', 'skip=normalize(raw) IF use_zero THEN skip=0 ENDIF '
                    'copied[1]=99 COPY_QUEUE(queue,backing,0,skip,copied,count,status) '
                    'IF status=0 THEN result=copied[1] ELSE result=unused ENDIF',
            'VAR queue FROM LIB:QUEUE_TYPE backing:ARRAY[30] OF INTEGER copied:ARRAY[2] OF INTEGER '
            'raw,skip,count,status,result,unused:INTEGER use_zero:BOOLEAN',
            'ROUTINE normalize(signed:INTEGER):INTEGER FROM LIB',
        )
        lib = self.module(
            'LIB', declarations='VAR queue:QUEUE_TYPE',
            routines='ROUTINE normalize(signed:INTEGER):INTEGER BEGIN RETURN (signed MOD (MAXINT-1))+1 END normalize',
        )
        initial = dict(initialized=True, sequence=30, entries=[[i, i] for i in range(1, 31)])
        for raw, use_zero, count, result in ((-2147483646, False, 2, 2), (-1, False, 0, 99), (-1, True, 2, 1)):
            with self.subTest(raw=raw, use_zero=use_zero):
                context = dict(variables=[
                    dict(program='LIB', path='QUEUE', type='QUEUE_TYPE', value=initial),
                    dict(program='MAIN', path='RAW', type='INTEGER', value=raw),
                    dict(program='MAIN', path='USE_ZERO', type='BOOLEAN', value=use_zero),
                ])
                doc = self.folder / (f'{raw}-{use_zero}.run.json')
                prepared = create_project_document([main, lib], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('RAW', 'required'), ('USE_ZERO', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['STATUS'], values['RESULT']), (count, 0, result))

    def test_linked_queue_controls_use_mask_bounds_and_short_abs(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) step=0 FOR step=1 TO 8 DO '
                    'APPEND_QUEUE(step,queue,backing,entry,status) ENDFOR '
                    'selector=(raw AND 7)+1 MODIFY_QUEUE(99,selector,queue,backing,edit_status) '
                    'copied[1]=57 COPY_QUEUE(queue,backing,selector,ABS(delta),copied,count,status) '
                    'IF (edit_status=0) AND (status=0) THEN result=copied[1] ELSE result=unused ENDIF',
            'VAR queue:QUEUE_TYPE backing:ARRAY[8] OF INTEGER copied:ARRAY[4] OF INTEGER '
            'raw,step,selector,entry,count,status,edit_status,result,unused:INTEGER delta:SHORT',
        )
        for raw, delta, count, result in ((-1, -1, 0, 57), (0, 0, 4, 99), (0, -32768, 0, 57)):
            with self.subTest(raw=raw, delta=delta):
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in [('RAW', 'INTEGER', raw), ('DELTA', 'SHORT', delta)]])
                doc = self.folder / (f'{raw}-{delta}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('DELTA', 'required'), ('RAW', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['STATUS'], values['EDIT_STATUS'], values['RESULT']),
                                 (count, 0, 0, result))
                self.assertEqual(values['QUEUE']['entries'][(raw & 7)][1], 99)

    def test_linked_queue_copy_drops_overwritten_or_unsafe_bounds(self):
        cases = (
            ('skip=raw MOD 20 skip=raw', -1, 'must be nonnegative'),
            ('skip=raw MOD (-20)', -1, 'must be nonnegative'),
            ('skip=ABS(raw)', -2147483648, 'INTEGER overflow'),
            ('skip=(raw MOD MAXINT)+1', -1, 'MAXINT'),
        )
        for index, (body, raw_value, message) in enumerate(cases):
            with self.subTest(body=body):
                main = self.module(
                    'MAIN', 'INIT_QUEUE(queue) ' + body + ' COPY_QUEUE(queue,backing,0,skip,copied,count,status)',
                    'VAR queue:QUEUE_TYPE backing,copied:ARRAY[1] OF INTEGER raw,skip,count,status:INTEGER',
                )
                context = dict(variables=[dict(program='MAIN', path='RAW', type='INTEGER', value=raw_value)])
                doc = self.folder / (str(index)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'failed')
                self.assertIn(message, results['error']['message'])

    def test_linked_integer_guard_follows_conditional_copy_in_routine(self):
        main = self.module(
            'MAIN', 'maybe_copy(queue,backing,copied,skip,count,tag,status) '
                    'COPY_QUEUE(queue,backing,0,0,head,n,status) result=copied[1]+head[1]+tag',
            'VAR queue FROM LIB:QUEUE_TYPE backing,copied:ARRAY[2] OF INTEGER head:ARRAY[1] OF INTEGER '
            'skip,count,tag,status,n,result:INTEGER',
            'ROUTINE maybe_copy(q:QUEUE_TYPE; b,a:ARRAY[*] OF INTEGER; skip,n,tag,s:INTEGER) FROM LIB',
        )
        lib = self.module(
            'LIB', declarations='VAR queue:QUEUE_TYPE positive,negative,common:INTEGER',
            routines=('ROUTINE maybe_copy(q:QUEUE_TYPE; b,a:ARRAY[*] OF INTEGER; skip,n,tag,s:INTEGER) '
                      'BEGIN IF skip>=0 THEN COPY_QUEUE(q,b,0,skip,a,n,s) tag=positive+common '
                      'ELSE n=0 tag=negative+common ENDIF END maybe_copy'),
        )
        queue = dict(initialized=True, sequence=2, entries=[[1, 10], [2, 20]])
        for skip, count, result in ((-1, 0, 115), (0, 2, 26), (3, 0, 106)):
            with self.subTest(skip=skip):
                context = dict(variables=[
                    dict(program='LIB', path='QUEUE', type='QUEUE_TYPE', value=queue),
                    dict(program='LIB', path='POSITIVE', type='INTEGER', value=1),
                    dict(program='LIB', path='NEGATIVE', type='INTEGER', value=10),
                    dict(program='LIB', path='COMMON', type='INTEGER', value=5),
                    dict(program='MAIN', path='SKIP', type='INTEGER', value=skip),
                    dict(program='MAIN', path='COPIED', type=['ARRAY', 2, ['INTEGER']], value=[90, 91]),
                ])
                doc = self.folder / (str(skip)+'.run.json')
                prepared = create_project_document([main, lib], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                                 [('LIB', 'COMMON', 'required'), ('LIB', 'NEGATIVE', 'conditional'),
                                  ('LIB', 'POSITIVE', 'conditional'), ('MAIN', 'COPIED[1]', 'conditional'),
                                  ('MAIN', 'SKIP', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['STATUS'], values['RESULT']), (count, 0, result))
                self.assertEqual(results['programs']['LIB']['values']['QUEUE']['entries'], queue['entries'])

    def test_linked_compound_guard_uses_both_bounds_and_short_circuits_inputs(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(7,queue,backing,entry,status) '
                    'APPEND_QUEUE(11,queue,backing,entry,status) '
                    'IF enabled AND (selector>=0) AND (skip>=0) THEN '
                    'COPY_QUEUE(queue,backing,selector,skip,copied,count,status) result=count+bias '
                    'ELSE result=fallback ENDIF',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[2] OF INTEGER enabled:BOOLEAN '
            'selector,skip,entry,status,count,result,bias,fallback:INTEGER',
        )
        for enabled, selector, skip, result in (
            (False, None, None, 90), (True, -1, None, 90),
            (True, 0, -1, 90), (True, 0, 1, 4),
        ):
            with self.subTest(enabled=enabled, selector=selector, skip=skip):
                variables = [('ENABLED', 'BOOLEAN', enabled), ('BIAS', 'INTEGER', 3),
                             ('FALLBACK', 'INTEGER', 90)]
                if selector is not None:
                    variables.append(('SELECTOR', 'INTEGER', selector))
                if skip is not None:
                    variables.append(('SKIP', 'INTEGER', skip))
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in variables])
                doc = self.folder / (f'{selector}-{skip}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'conditional'), ('ENABLED', 'required'), ('FALLBACK', 'conditional'),
                                  ('SELECTOR', 'conditional'), ('SKIP', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['RESULT'], result)
                if result == 4:
                    self.assertEqual((values['COUNT'], values['COPIED'][0]), (1, 11))

    def test_linked_negated_disjunction_retains_separate_copy_paths(self):
        main = self.module(
            'MAIN', 'copied[1]=90 '
                    'IF (NOT ((selector<>0) OR (skip<0))) OR ((selector>0) AND (skip=0)) THEN '
                    'COPY_QUEUE(queue,backing,selector,skip,copied,count,status) result=copied[1]+shared '
                    'ELSE result=shared count=0 ENDIF '
                    'COPY_QUEUE(queue,backing,0,0,head,head_count,status)',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[2] OF INTEGER head:ARRAY[1] OF INTEGER '
            'selector,skip,count,status,head_count,shared,result:INTEGER',
        )
        queue = dict(initialized=True, sequence=2, entries=[[1, 7], [2, 11]])
        for selector, skip, count, result in ((-1, None, 0, 5), (0, 1, 1, 16), (2, 0, 1, 16), (2, 2, 0, 5)):
            with self.subTest(selector=selector, skip=skip):
                variables = [('QUEUE', 'QUEUE_TYPE', queue), ('SELECTOR', 'INTEGER', selector),
                             ('SHARED', 'INTEGER', 5)]
                if skip is not None:
                    variables.append(('SKIP', 'INTEGER', skip))
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in variables])
                doc = self.folder / (f'{selector}-{skip}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('SELECTOR', 'required'), ('SHARED', 'required'), ('SKIP', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['RESULT'], values['HEAD']), (count, result, [7]))
                self.assertEqual(values['QUEUE']['entries'], queue['entries'])

    def test_linked_guard_refines_array_cells_passed_by_reference(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(7,queue,backing,entry,status) '
                    'check(queue,backing,copied,controls[1],controls[2],count,status)',
            'VAR queue:QUEUE_TYPE backing,copied,controls:ARRAY[2] OF INTEGER entry,count,status:INTEGER',
            'ROUTINE check(q:QUEUE_TYPE; b,a:ARRAY[*] OF INTEGER; selector,skip,n,s:INTEGER) FROM LIB',
        )
        lib = self.module(
            'LIB', routines=('ROUTINE check(q:QUEUE_TYPE; b,a:ARRAY[*] OF INTEGER; selector,skip,n,s:INTEGER) '
                             'BEGIN IF (selector>=0) AND (skip>=0) THEN COPY_QUEUE(q,b,selector,skip,a,n,s) '
                             'ELSE n=0 ENDIF END check'),
        )
        context = dict(variables=[dict(program='MAIN', path='CONTROLS', type=['ARRAY', 2, ['INTEGER']], value=[1, 0])])
        prepared = self.create(main, lib, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('CONTROLS[1]', 'required'), ('CONTROLS[2]', 'conditional')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        values = results['programs']['MAIN']['values']
        self.assertEqual((values['COUNT'], values['COPIED'][0]), (1, 7))

    def test_linked_integer_guard_clamps_signed_value_before_copy(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(7,queue,backing,entry,status) '
                    'IF zero>skip THEN skip=0 ENDIF '
                    'copied[1]=90 COPY_QUEUE(queue,backing,0,skip,copied,count,status) '
                    'IF skip<0 THEN result=unused ELSE result=copied[1] ENDIF',
            'CONST zero=0 VAR queue:QUEUE_TYPE backing,copied:ARRAY[1] OF INTEGER '
            'skip,entry,count,status,result,unused:INTEGER',
        )
        for skip, count, result in ((-10, 1, 7), (2, 0, 90)):
            with self.subTest(skip=skip):
                context = dict(variables=[dict(program='MAIN', path='SKIP', type='INTEGER', value=skip)])
                doc = self.folder / (str(skip)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('SKIP', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['COUNT'], values['STATUS'], values['RESULT']), (count, 0, result))

    def test_linked_integer_guard_does_not_reuse_uncertain_saved_queue_state(self):
        cases = (
            ('DELETE_QUEUE(1,queue,backing,status)', 'backing', 'completed', 1),
            ('COPY_QUEUE(queue,backing,0,0,copied,count,status)', 'other', 'failed', None),
        )
        for index, (guarded, source, outcome, expected) in enumerate(cases):
            with self.subTest(guarded=guarded):
                main = self.module(
                    'MAIN', f'IF choose>0 THEN {guarded} ENDIF '
                            f'COPY_QUEUE(queue,{source},0,0,copied,count,status)',
                    'VAR queue:QUEUE_TYPE backing,other,copied:ARRAY[2] OF INTEGER choose,count,status:INTEGER',
                )
                queue = dict(initialized=True, sequence=2, entries=[[1, 10], [2, 20]])
                context = dict(variables=[dict(program='MAIN', path='QUEUE', type='QUEUE_TYPE', value=queue),
                                          dict(program='MAIN', path='CHOOSE', type='INTEGER', value=1)])
                doc = self.folder / (str(index)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], outcome)
                if expected is not None:
                    self.assertEqual(results['programs']['MAIN']['values']['COUNT'], expected)
                else:
                    self.assertIn('original backing ARRAY', results['error']['message'])

    def test_linked_fixed_select_refines_copy_ids_and_preserves_first_match(self):
        main = self.module(
            'MAIN', 'SELECT selector OF '
                    'CASE(0,2.0): COPY_QUEUE(queue,backing,selector,0,copied,count,status) result=copied[1]+bias '
                    'CASE(1+1): result=shadowed CASE(1.5): result=fractional ELSE: result=fallback ENDSELECT '
                    'COPY_QUEUE(queue,backing,0,0,head,n,status)',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[2] OF INTEGER head:ARRAY[1] OF INTEGER '
            'selector,count,status,n,result,bias,shadowed,fractional,fallback:INTEGER',
        )
        queue = dict(initialized=True, sequence=2, entries=[[1, 7], [2, 11]])
        for selector, expected in ((0, 10), (2, 14), (-1, 90), (3, 90)):
            with self.subTest(selector=selector):
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in [('QUEUE', 'QUEUE_TYPE', queue),
                                                                      ('SELECTOR', 'INTEGER', selector),
                                                                      ('BIAS', 'INTEGER', 3),
                                                                      ('FALLBACK', 'INTEGER', 90)]])
                doc = self.folder / (str(selector)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'conditional'), ('FALLBACK', 'conditional'), ('SELECTOR', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['HEAD'], values['STATUS']), (expected, [7], 0))

    def test_linked_fixed_select_exhaustive_boolean_result_writes_file(self):
        main = self.module(
            'MAIN', "visits=0 OPEN FILE stream('WB','out') SELECT choose() OF "
                    'CASE(TRUE): WRITE stream(high) CASE(FALSE): WRITE stream(low) ENDSELECT CLOSE FILE stream',
            'VAR stream:FILE low,high,visits:INTEGER ready:BOOLEAN',
            'ROUTINE choose:BOOLEAN BEGIN visits=visits+1 RETURN ready END choose',
        )
        for ready, expected in ((True, '1d000000'), (False, '07000000')):
            with self.subTest(ready=ready):
                context = dict(files={}, variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                                    for path, kind, value in [('READY', 'BOOLEAN', ready),
                                                                                ('HIGH', 'INTEGER', 29),
                                                                                ('LOW', 'INTEGER', 7)]])
                doc = self.folder / (str(ready)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('HIGH', 'conditional'), ('LOW', 'conditional'), ('READY', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['context']['files'], {'out': {'hex': expected}})
                self.assertEqual(results['programs']['MAIN']['values']['VISITS'], 1)

    def test_linked_fixed_select_filters_string_labels_by_capacity(self):
        main = self.module(
            'MAIN', "INIT_QUEUE(queue) APPEND_QUEUE(7,queue,backing,entry,status) SELECT choice OF "
                    "CASE('GO'): COPY_QUEUE(queue,backing,0,0,copied,count,status) result=copied[1]+bias "
                    "CASE('GONE'): result=impossible ELSE: result=fallback ENDSELECT",
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[1] OF INTEGER choice:STRING[2] '
            'entry,status,count,result,bias,impossible,fallback:INTEGER',
        )
        for choice, result in (('GO', 17), ('go', 90)):
            with self.subTest(choice=choice):
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in [('CHOICE', ['STRING', 2], choice),
                                                                      ('BIAS', 'INTEGER', 10), ('FALLBACK', 'INTEGER', 90)]])
                doc = self.folder / ('choice-'+str(result)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'conditional'), ('CHOICE', 'required'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], result)

    def test_linked_fixed_select_accepts_finite_real_labels_and_keeps_real_storage(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','out') SELECT measurement OF "
                    "CASE(2,3.5): WRITE stream(measurement) CLOSE FILE stream "
                    "ELSE: WRITE stream(-1.0) CLOSE FILE stream ENDSELECT",
            'VAR stream:FILE measurement:REAL',
        )
        for measurement, expected in ((2.0, '00000040'), (3.5, '00006040'), (7.0, '000080bf')):
            with self.subTest(measurement=measurement):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='MEASUREMENT', type='REAL', value=measurement),
                ])
                doc = self.folder / (str(measurement)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('MEASUREMENT', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['context']['files'], {'out': {'hex': expected}})

    def test_linked_fixed_select_without_else_keeps_unmatched_selector_open(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) SELECT selector OF '
                    'CASE(0): COPY_QUEUE(queue,backing,0,0,copied,count,status) ENDSELECT',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[1] OF INTEGER selector,count,status:INTEGER',
        )
        context = dict(variables=[dict(program='MAIN', path='SELECTOR', type='INTEGER', value=1)])
        prepared = self.create(main, discover=True, context=context)
        self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'failed')
        self.assertIn('No match in CASE', results['error']['message'])

    def test_linked_dynamic_select_captures_selector_before_label_side_effects(self):
        main = self.module(
            'MAIN', 'trace=0 SELECT selector OF '
                    'CASE(first_label()): COPY_QUEUE(queue,backing,selector,0,copied,count,status) result=copied[1] '
                    'CASE(later_label()): COPY_QUEUE(queue,backing,2,0,copied,count,status) result=copied[1] '
                    'ELSE: result=fallback ENDSELECT',
            'VAR queue:QUEUE_TYPE backing:ARRAY[3] OF INTEGER copied:ARRAY[1] OF INTEGER '
            'selector,trace,stamp,captured,status,count,result,fallback:INTEGER',
            ('ROUTINE first_label:INTEGER BEGIN selector=2 trace=trace*10+1 RETURN 1 END first_label '
             'ROUTINE later_label:INTEGER BEGIN selector=3 trace=trace*10+2 captured=stamp RETURN 2 END later_label'),
        )
        queue = dict(initialized=True, sequence=3, entries=[[1, 7], [2, 11], [3, 19]])
        for selector, expected in ((1, 19), (2, 11), (0, 90)):
            with self.subTest(selector=selector):
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in [('QUEUE', 'QUEUE_TYPE', queue),
                                                                      ('SELECTOR', 'INTEGER', selector),
                                                                      ('STAMP', 'INTEGER', 40),
                                                                      ('FALLBACK', 'INTEGER', 90)]])
                doc = self.folder / (str(selector)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('FALLBACK', 'conditional'), ('SELECTOR', 'required'), ('STAMP', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['SELECTOR'], values['TRACE'], values['CAPTURED']),
                                 (expected, 3, 12, 40))

    def test_linked_dynamic_select_partitions_bounded_integer_label_choices(self):
        main = self.module(
            'MAIN', 'early=raw MOD 3 SELECT selector OF '
                    'CASE(early): COPY_QUEUE(queue,backing,selector,0,copied,count,status) result=count+bias '
                    'CASE(1): COPY_QUEUE(queue,backing,selector,0,copied,count,status) result=count+20 '
                    'ELSE: result=90 ENDSELECT',
            'VAR queue:QUEUE_TYPE backing:ARRAY[2] OF INTEGER copied:ARRAY[2] OF INTEGER '
            'raw,early,selector,count,status,result,bias:INTEGER',
        )
        queue = dict(initialized=True, sequence=2, entries=[[1, 7], [2, 11]])
        for raw, selector, expected in ((0, 0, 12), (0, 1, 22), (1, 1, 12), (-1, 2, 11), (2, -1, 90)):
            with self.subTest(raw=raw, selector=selector):
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in [('QUEUE', 'QUEUE_TYPE', queue),
                                                                      ('SELECTOR', 'INTEGER', selector),
                                                                      ('RAW', 'INTEGER', raw),
                                                                      ('BIAS', 'INTEGER', 10)]])
                doc = self.folder / (f'{raw}-{selector}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'conditional'), ('RAW', 'required'), ('SELECTOR', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_dynamic_select_with_boolean_label_writes_first_matching_file_case(self):
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','out') SELECT ready OF CASE(preferred): WRITE stream(first) "
                    'CASE(TRUE,FALSE): WRITE stream(second) ENDSELECT CLOSE FILE stream',
            'VAR stream:FILE ready,preferred:BOOLEAN first,second:INTEGER',
        )
        for ready, preferred, expected in ((True, True, '1d000000'), (True, False, '07000000')):
            with self.subTest(ready=ready, preferred=preferred):
                variables = [('READY', 'BOOLEAN', ready), ('PREFERRED', 'BOOLEAN', preferred),
                             ('FIRST', 'INTEGER', 29), ('SECOND', 'INTEGER', 7)]
                context = dict(files={}, variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                                    for path, kind, value in variables])
                doc = self.folder / (str(preferred)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('FIRST', 'conditional'), ('PREFERRED', 'required'),
                                  ('READY', 'required'), ('SECOND', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['context']['files'], {'out': {'hex': expected}})

    def test_linked_dynamic_select_projects_unbounded_label_onto_known_selector(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(7,queue,backing,entry,status) '
                    'SELECT 1 OF CASE(label): COPY_QUEUE(queue,backing,0,0,copied,count,status) result=copied[1] '
                    'CASE(1): result=fallback ENDSELECT',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[1] OF INTEGER label,entry,status,count,result,fallback:INTEGER',
        )
        for label, result in ((1, 7), (-2147483648, 90)):
            with self.subTest(label=label):
                context = dict(variables=[dict(program='MAIN', path=path, type='INTEGER', value=value)
                                          for path, value in [('LABEL', label), ('FALLBACK', 90)]])
                doc = self.folder / (str(label)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('FALLBACK', 'conditional'), ('LABEL', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], result)

    def test_linked_dynamic_select_follows_wide_signed_selector_and_label(self):
        main = self.module(
            'MAIN', 'SELECT selector OF '
                    'CASE(choice): COPY_QUEUE(queue,backing,0,0,copied,count,status) result=count+bias '
                    'CASE(0.0): COPY_QUEUE(queue,backing,2,0,copied,count,status) result=copied[1] '
                    'ELSE: result=fallback ENDSELECT COPY_QUEUE(queue,backing,0,0,head,n,status)',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[2] OF INTEGER head:ARRAY[1] OF INTEGER '
            'choice,selector,count,status,result,bias,fallback,n:INTEGER',
        )
        queue = dict(initialized=True, sequence=2, entries=[[1, 7], [2, 11]])
        for selector, choice, expected in ((0, 0, 12), (0, -1, 11), (-2147483648, -2147483648, 12),
                                           (2147483646, -1, 91)):
            with self.subTest(selector=selector, choice=choice):
                variables = [('QUEUE', 'QUEUE_TYPE', queue), ('SELECTOR', 'INTEGER', selector),
                             ('CHOICE', 'INTEGER', choice), ('BIAS', 'INTEGER', 10), ('FALLBACK', 'INTEGER', 91)]
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in variables])
                doc = self.folder / (f'{selector}-{choice}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'conditional'), ('CHOICE', 'required'), ('FALLBACK', 'conditional'),
                                  ('SELECTOR', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['HEAD']), (expected, [7]))
                self.assertEqual(values['QUEUE']['entries'], queue['entries'])

    def test_linked_dynamic_select_refines_wide_matching_label_for_queue_copy(self):
        main = self.module(
            'MAIN', 'selector=raw MOD MAXINT SELECT selector OF '
                    'CASE(choice): COPY_QUEUE(queue,backing,choice,0,copied,count,status) result=count '
                    'CASE(0): result=20 ELSE: result=90 ENDSELECT',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[2] OF INTEGER '
            'raw,choice,selector,count,status,result:INTEGER',
        )
        queue = dict(initialized=True, sequence=2, entries=[[1, 7], [2, 11]])
        for raw, choice, result in ((1, 1, 2), (-1, 2147483646, 0), (0, -1, 20), (2, -2, 90)):
            with self.subTest(raw=raw, choice=choice):
                context = dict(variables=[dict(program='MAIN', path=path, type=kind, value=value)
                                          for path, kind, value in [('QUEUE', 'QUEUE_TYPE', queue),
                                                                      ('RAW', 'INTEGER', raw),
                                                                      ('CHOICE', 'INTEGER', choice)]])
                doc = self.folder / (f'{raw}-{choice}.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOICE', 'required'), ('RAW', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], result)

    def test_linked_dynamic_select_keeps_unbounded_real_label_partial(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) SELECT selector OF '
                    'CASE(choice): COPY_QUEUE(queue,backing,0,0,copied,count,status) ELSE: count=1 ENDSELECT',
            'VAR queue:QUEUE_TYPE backing,copied:ARRAY[1] OF INTEGER selector,count,status:INTEGER choice:REAL',
        )
        context = dict(variables=[dict(program='MAIN', path='SELECTOR', type='INTEGER', value=1),
                                  dict(program='MAIN', path='CHOICE', type='REAL', value=1.0)])
        prepared = self.create(main, discover=True, context=context)
        self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['COUNT'], 0)

    def test_linked_queue_copy_requires_nonnegative_controls(self):
        for control in ('selector', 'skip'):
            with self.subTest(control=control):
                operands = 'selector,0' if control == 'selector' else '0,skip'
                main = self.module(
                    'MAIN', 'INIT_QUEUE(queue) '
                            f'COPY_QUEUE(queue,backing,{operands},copied,count,status)',
                    'VAR queue:QUEUE_TYPE backing,copied:ARRAY[1] OF INTEGER selector,skip,count,status:INTEGER',
                )
                context = dict(variables=[dict(program='MAIN', path=control.upper(), type='INTEGER', value=-1)])
                doc = self.folder / (control+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'failed')
                self.assertIn('must be nonnegative', results['error']['message'])

    def test_linked_queue_selection_with_diverging_entry_ids_stays_partial(self):
        main = self.module(
            'MAIN', 'INIT_QUEUE(queue) APPEND_QUEUE(10,queue,backing,first,status) '
                    'APPEND_QUEUE(20,queue,backing,last,status) '
                    'IF remove_first THEN selector=first ELSE selector=last ENDIF '
                    'DELETE_QUEUE(selector,queue,backing,status)',
            'VAR queue:QUEUE_TYPE backing:ARRAY[2] OF INTEGER first,last,status,selector:INTEGER remove_first:BOOLEAN',
        )
        for remove_first, remaining in ((True, [2, 20]), (False, [1, 10])):
            with self.subTest(remove_first=remove_first):
                context = dict(variables=[dict(program='MAIN', path='REMOVE_FIRST', type='BOOLEAN', value=remove_first)])
                doc = self.folder / (str(remove_first)+'.run.json')
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['QUEUE']['entries'], [remaining])

    def test_linked_entry_discovers_file_work_reached_through_imported_function(self):
        main = self.module(
            'MAIN', 'IF TRUE THEN result=process(streams[2])+bias ENDIF',
            'VAR streams FROM LIB:ARRAY[2,2] OF FILE bias,result:INTEGER',
            'ROUTINE process(row:ARRAY[*] OF FILE):INTEGER FROM LIB',
        )
        lib = self.module(
            'LIB', declarations='VAR streams:ARRAY[2,2] OF FILE',
            routines=("ROUTINE exchange(stream:FILE; value:INTEGER) BEGIN OPEN FILE stream('WB','result') "
                      "WRITE stream(41) CLOSE FILE stream OPEN FILE stream('RB','result') READ stream(value) "
                      'CLOSE FILE stream END exchange ROUTINE process(row:ARRAY[*] OF FILE):INTEGER '
                      'VAR n:INTEGER BEGIN exchange(row[1],n) RETURN n END process'),
        )
        prepared = self.create(main, lib, context={'files': {}}, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('MAIN', 'BIAS', 'required')])
        runner.save_input_value(self.document, ('variable', 'MAIN', 'BIAS'), 'INTEGER', '1',
                                expected=self.document.read_bytes())
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 42)
        self.assertEqual(results['context']['files'], {'result': {'hex': '29000000'}})
        streams = results['programs']['LIB']['values']['STREAMS']
        self.assertEqual((streams[0][0]['file'], streams[1][0]['position']), (None, 4))

    def test_linked_bounded_file_row_reference_keeps_descriptors_after_index_changes(self):
        main = self.module(
            'MAIN', "OPEN FILE selector('WB','choice') "
                    'IF choose THEN WRITE selector(1) ELSE WRITE selector(3) ENDIF '
                    "CLOSE FILE selector OPEN FILE selector('RB','choice') READ selector(row) CLOSE FILE selector "
                    "OPEN FILE bank[1,1]('RWB','a1') WRITE bank[1,1](11) SET_FILE_POS(bank[1,1],0,status) "
                    "OPEN FILE bank[1,2]('RWB','a2') WRITE bank[1,2](12) SET_FILE_POS(bank[1,2],0,status) "
                    "OPEN FILE bank[3,1]('RWB','c1') WRITE bank[3,1](31) SET_FILE_POS(bank[3,1],0,status) "
                    "OPEN FILE bank[3,2]('RWB','c2') WRITE bank[3,2](32) SET_FILE_POS(bank[3,2],0,status) "
                    'n=combine(bank[row],retarget(row)) '
                    'SELECT n OF CASE(24): result=low CASE(64): result=high ENDSELECT',
            'VAR selector:FILE bank:ARRAY[3,2] OF FILE choose:BOOLEAN row,status,n,result,low,high:INTEGER',
            'ROUTINE combine(files:ARRAY[*] OF FILE; bias:INTEGER):INTEGER FROM LIB '
            'ROUTINE retarget(r:INTEGER):INTEGER FROM LIB',
        )
        library = self.module(
            'LIB', '', '',
            'ROUTINE combine(files:ARRAY[*] OF FILE; bias:INTEGER):INTEGER VAR a,b:INTEGER '
            'BEGIN READ files[1](a) READ files[2](b) RETURN(a+b+bias) END combine '
            'ROUTINE retarget(r:INTEGER):INTEGER BEGIN r=2 RETURN(1) END retarget',
        )
        for choose, number, expected in ((True, 24, 90), (False, 64, 91)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=90),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=91),
                ])
                doc = self.folder / f'bounded-file-row-reference-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['ROW'], values['N'], values['RESULT']), (2, number, expected))
                self.assertEqual([cell['position'] for cell in values['BANK'][0]], [4, 4] if choose else [0, 0])
                self.assertEqual([cell['position'] for cell in values['BANK'][2]], [0, 0] if choose else [4, 4])

    def test_linked_direct_bounded_file_operations_keep_cursor_choices(self):
        main = self.module(
            'MAIN', "OPEN FILE selector('WB','choice') "
                    'IF choose THEN WRITE selector(1) ELSE WRITE selector(3) ENDIF '
                    "CLOSE FILE selector OPEN FILE selector('RB','choice') READ selector(slot) CLOSE FILE selector "
                    "OPEN FILE bank[1]('RWB','left') WRITE bank[1](11,12,13) SET_FILE_POS(bank[1],0,status) "
                    "OPEN FILE bank[3]('RWB','right') WRITE bank[3](21,22,23) SET_FILE_POS(bank[3],0,status) "
                    'remaining=BYTES_LEFT(bank[slot]) READ bank[slot](picked) pos=GET_FILE_POS(bank[1]) '
                    'SELECT pos OF CASE(0): extra=at_start CASE(4): extra=after_read ENDSELECT '
                    'READ bank[1](next_left) WRITE bank[slot](44) '
                    'IF remaining=12 THEN result=picked+next_left+extra ELSE result=unexpected ENDIF',
            'VAR selector:FILE bank:ARRAY[3] OF FILE choose:BOOLEAN '
            'slot,status,remaining,picked,pos,extra,at_start,after_read,next_left,result,unexpected:INTEGER',
        )
        for choose, picked, cursor, expected in ((True, 11, 4, 24), (False, 21, 0, 34)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='AT_START', type='INTEGER', value=2),
                    dict(program='MAIN', path='AFTER_READ', type='INTEGER', value=1),
                ])
                doc = self.folder / f'bounded-direct-file-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('AFTER_READ', 'conditional'), ('AT_START', 'conditional'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['PICKED'], values['POS'], values['RESULT']), (picked, cursor, expected))
                self.assertEqual(results['context']['files']['left']['hex'],
                                 '0b0000000c0000002c000000' if choose else '0b0000000c0000000d000000')
                self.assertEqual(results['context']['files']['right']['hex'],
                                 '150000001600000017000000' if choose else '150000002c00000017000000')

    def test_linked_bounded_path_bank_reference_and_length_keep_selected_storage(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t row_t=ARRAY[2] OF route_t ')
        main = self.module(
            'MAIN', "OPEN FILE selector('WB','choice') "
                    'IF choose THEN WRITE selector(1) ELSE WRITE selector(3) ENDIF '
                    "CLOSE FILE selector OPEN FILE selector('RB','choice') READ selector(slot) CLOSE FILE selector "
                    'APPEND_NODE(bank[1,2],status) bank[1,2,1].amount=10 '
                    'APPEND_NODE(bank[3,2],status) bank[3,2,1].amount=30 '
                    'APPEND_NODE(bank[3,2],status) bank[3,2,2].amount=33 '
                    'n=PATH_LEN(bank[slot,2]) paint(bank[slot],retarget(slot)) '
                    'IF PATH_LEN(bank[3,2])=2 THEN SELECT n OF CASE(1): result=low CASE(2): result=high ENDSELECT '
                    'ELSE result=unexpected ENDIF',
            types+'VAR selector:FILE choose:BOOLEAN bank:ARRAY[3] OF row_t slot,status,n,result,low,high,unexpected:INTEGER',
            'ROUTINE paint(v:row_t; amount:INTEGER) FROM LIB ROUTINE retarget(r:INTEGER):INTEGER FROM LIB',
        )
        library = self.module('LIB', '', types,
                              'ROUTINE paint(v:row_t; amount:INTEGER) BEGIN v[2,1].amount=amount END paint '
                              'ROUTINE retarget(r:INTEGER):INTEGER BEGIN r=2 RETURN(41) END retarget')
        for choose, n, expected in ((True, 1, 20), (False, 2, 30)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-path-bank-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['N'], values['RESULT']), (2, n, expected))
                self.assertEqual([node['AMOUNT'] for node in values['BANK'][0][1]['nodes']], [41] if choose else [10])
                self.assertEqual([node['AMOUNT'] for node in values['BANK'][2][1]['nodes']], [30, 33] if choose else [41, 33])

    def test_linked_bounded_queue_reference_and_uninit_preserve_compatible_topology(self):
        types = 'TYPE row_t=ARRAY[2] OF INTEGER '
        main = self.module(
            'MAIN', "OPEN FILE selector('WB','choice') "
                    'IF choose THEN WRITE selector(1) ELSE WRITE selector(3) ENDIF '
                    "CLOSE FILE selector OPEN FILE selector('RB','choice') READ selector(slot) CLOSE FILE selector "
                    'INIT_QUEUE(bank[1]) INIT_QUEUE(bank[3]) INIT_QUEUE(probe[1]) '
                    'APPEND_QUEUE(10,bank[1],buffer[1],key,status) APPEND_QUEUE(30,bank[3],buffer[3],key,status) '
                    'missing=UNINIT(probe[slot]) edit(bank[slot],buffer[slot],retarget(slot)) '
                    'COPY_QUEUE(bank[1],buffer[1],0,0,copied,count,status) '
                    'IF (count=1) AND (status=0) THEN '
                    'SELECT missing OF CASE(FALSE): result=low CASE(TRUE): result=high ENDSELECT '
                    'ELSE result=unexpected ENDIF',
            types+'VAR selector:FILE choose,missing:BOOLEAN bank,probe:ARRAY[3] OF QUEUE_TYPE '
            'buffer:ARRAY[3] OF row_t copied:row_t slot,key,status,count,result,low,high,unexpected:INTEGER',
            'ROUTINE edit(q:QUEUE_TYPE; b:row_t; v:INTEGER) FROM LIB ROUTINE retarget(r:INTEGER):INTEGER FROM LIB',
        )
        library = self.module('LIB', '', types,
                              'ROUTINE edit(q:QUEUE_TYPE; b:row_t; v:INTEGER) VAR st:INTEGER '
                              'BEGIN MODIFY_QUEUE(v,1,q,b,st) END edit '
                              'ROUTINE retarget(r:INTEGER):INTEGER BEGIN r=2 RETURN(41) END retarget')
        for choose, expected in ((True, 20), (False, 30)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-queue-reference-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['MISSING'], values['COUNT'], values['RESULT']),
                                 (2, not choose, 1, expected))
                self.assertEqual(values['BANK'][0]['entries'], [[1, 41 if choose else 10]])
                self.assertEqual(values['BANK'][2]['entries'], [[1, 30 if choose else 41]])

    def test_linked_bounded_path_bank_return_keeps_shape_and_detached_node_values(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t row_t=ARRAY[2] OF route_t ')
        main = self.module(
            'MAIN', "OPEN FILE selector('WB','choice') "
                    'IF choose THEN WRITE selector(1) ELSE WRITE selector(3) ENDIF '
                    "CLOSE FILE selector OPEN FILE selector('RB','choice') READ selector(slot) CLOSE FILE selector "
                    'APPEND_NODE(bank[1,2],status) bank[1,2,1].amount=16 '
                    'APPEND_NODE(bank[3,2],status) bank[3,2,1].amount=30 '
                    'received=adjust(bank[slot],retarget(slot)) bank[1,2,1].amount=94 '
                    'IF (PATH_LEN(received[1])=0) AND (PATH_LEN(received[2])=1) THEN '
                    'SELECT received[2,1].amount OF CASE(17): result=low CASE(31): result=high ENDSELECT '
                    'ELSE result=unexpected ENDIF',
            types+'VAR selector:FILE choose:BOOLEAN bank:ARRAY[3] OF row_t received:row_t '
            'slot,status,result,low,high,unexpected:INTEGER',
            'ROUTINE adjust(v:row_t; delta:INTEGER):row_t FROM LIB ROUTINE retarget(r:INTEGER):INTEGER FROM LIB',
        )
        library = self.module('LIB', '', types,
                              'ROUTINE adjust(v:row_t; delta:INTEGER):row_t '
                              'BEGIN v[2,1].amount=v[2,1].amount+delta RETURN(v) END adjust '
                              'ROUTINE retarget(r:INTEGER):INTEGER BEGIN r=2 RETURN(1) END retarget')
        for choose, amount, expected in ((True, 17, 20), (False, 31, 30)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-path-return-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['RESULT']), (2, expected))
                self.assertEqual(values['BANK'][0][1]['nodes'], [{'AMOUNT': 94}])
                self.assertEqual(values['RECEIVED'][1]['nodes'], [{'AMOUNT': amount}])

    def test_linked_bounded_queue_bank_returns_join_only_matching_entry_history(self):
        types = 'TYPE qrow_t=ARRAY[2] OF QUEUE_TYPE '
        library = self.module('LIB', '', types,
                              'ROUTINE keep(v:qrow_t; aux:INTEGER):qrow_t BEGIN RETURN(v) END keep '
                              'ROUTINE retarget(r:INTEGER):INTEGER BEGIN r=2 RETURN(1) END retarget')
        for mode in ('reference', 'private', 'different-sequence'):
            argument = '(bank[slot])' if mode == 'private' else 'bank[slot]'
            extra = ('APPEND_QUEUE(53,bank[3,1],last_buf,key,status) DELETE_QUEUE(3,bank[3,1],last_buf,status) '
                     if mode == 'different-sequence' else '')
            main = self.module(
                'MAIN', "OPEN FILE selector('WB','choice') "
                        'IF choose THEN WRITE selector(1) ELSE WRITE selector(3) ENDIF '
                        "CLOSE FILE selector OPEN FILE selector('RB','choice') READ selector(slot) CLOSE FILE selector "
                        'INIT_QUEUE(bank[1,1]) INIT_QUEUE(bank[3,1]) '
                        'APPEND_QUEUE(17,bank[1,1],first_buf,key,status) APPEND_QUEUE(19,bank[1,1],first_buf,key,status) '
                        'APPEND_QUEUE(17,bank[3,1],last_buf,key,status) APPEND_QUEUE(31,bank[3,1],last_buf,key,status) '
                        + extra + f'received=keep({argument},retarget(slot)) '
                        'GET_QUEUE(received[1],out_buf,item,entry,status) '
                        'APPEND_QUEUE(41,received[1],out_buf,next_id,status) '
                        'missing=UNINIT(received[2]) result=item+bias',
                types+'VAR selector:FILE choose,missing:BOOLEAN bank:ARRAY[3] OF qrow_t received:qrow_t '
                'first_buf,last_buf,out_buf:ARRAY[3] OF INTEGER slot,key,status,item,entry,next_id,result,bias:INTEGER',
                'ROUTINE keep(v:qrow_t; aux:INTEGER):qrow_t FROM LIB ROUTINE retarget(r:INTEGER):INTEGER FROM LIB',
            )
            for choose in (True, False):
                with self.subTest(mode=mode, choose=choose):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='BIAS', type='INTEGER', value=5),
                    ])
                    doc = self.folder / f'bounded-queue-return-{mode}-{choose}.run.json'
                    prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertEqual(report['complete'], mode != 'different-sequence',
                                     [item['code'] for item in report['unresolved']])
                    if report['complete']:
                        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                         [('BIAS', 'required'), ('CHOOSE', 'required')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    next_id = 4 if mode == 'different-sequence' and not choose else 3
                    self.assertEqual((values['SLOT'], values['ENTRY'], values['NEXT_ID'], values['MISSING'], values['RESULT']),
                                     (2, 1, next_id, True, 22))
                    self.assertEqual(values['RECEIVED'][0]['entries'], [[2, 19 if choose else 31], [next_id, 41]])
                    self.assertEqual(values['BANK'][0][0]['entries'], [[1, 17], [2, 19]])
                    self.assertEqual(values['BANK'][2][0]['entries'], [[1, 17], [2, 31]])

    def test_linked_bounded_path_range_read_keeps_receiver_and_per_choice_cursor(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE total:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t PATHHEADER=head_t ')
        main = self.module(
            'MAIN', "OPEN FILE stream('WB','choice') "
                    'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                    "CLOSE FILE stream OPEN FILE stream('RB','choice') READ stream(slot) CLOSE FILE stream "
                    'bank[1].total=90 bank[3].total=93 '
                    'APPEND_NODE(bank[1],status) APPEND_NODE(bank[3],status) APPEND_NODE(bank[3],status) '
                    'bank[1,1].amount=10 bank[3,1].amount=30 bank[3,2].amount=31 '
                    "OPEN FILE stream('RWB','data') WRITE stream(7,11,22,33,44) SET_FILE_POS(stream,0,status) "
                    'READ stream(head,bank[slot,retarget(slot)..0],tail) pos=GET_FILE_POS(stream) '
                    'SELECT pos OF CASE(16): result=tail+low CASE(20): result=tail+high ENDSELECT',
            types+'VAR stream:FILE choose:BOOLEAN bank:ARRAY[3] OF route_t slot,status,head,tail,pos,result,low,high:INTEGER',
            'ROUTINE retarget(i:INTEGER):INTEGER FROM LIB',
        )
        library = self.module('LIB', '', '',
                              'ROUTINE retarget(i:INTEGER):INTEGER VAR n:INTEGER '
                              'BEGIN IF i=1 THEN n=1 ELSE n=2 ENDIF i=2 RETURN(n) END retarget')
        for choose, pos, tail, expected in ((True, 16, 33, 53), (False, 20, 44, 74)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                ])
                doc = self.folder / f'bounded-path-read-{choose}.run.json'
                prepared = create_project_document([main, library], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['HEAD'], values['TAIL'], values['POS'], values['RESULT']),
                                 (2, 7, tail, pos, expected))
                selected = values['BANK'][0 if choose else 2]
                self.assertEqual(selected['data'], {'TOTAL': 22 if choose else 33})
                self.assertEqual([entry['AMOUNT'] for entry in selected['nodes']], [11] if choose else [22, 11])

    def test_linked_bounded_queue_read_validates_the_whole_batch_for_each_layout(self):
        for truncated in (False, True):
            payload = '7,17,19' if truncated else '7,17,19,41'
            main = self.module(
                'MAIN', "OPEN FILE stream('WB','choice') "
                        'IF choose THEN WRITE stream(1) ELSE WRITE stream(3) ENDIF '
                        "CLOSE FILE stream OPEN FILE stream('RB','choice') READ stream(slot) CLOSE FILE stream "
                        'INIT_QUEUE(bank[1]) INIT_QUEUE(bank[3]) head=77 tail=88 '
                        'APPEND_QUEUE(10,bank[1],first_buf,key,status) APPEND_QUEUE(30,bank[3],last_buf,key,status) '
                        'APPEND_QUEUE(31,bank[3],last_buf,key,status) '
                        f"OPEN FILE stream('RWB','data') WRITE stream({payload}) SET_FILE_POS(stream,0,status) "
                        'READ stream(head,bank[slot],tail) pos=GET_FILE_POS(stream) '
                        'COPY_QUEUE(bank[1],first_buf,0,0,copy,count,status) '
                        'IF count=1 THEN SELECT pos OF CASE(12): result=tail+low CASE(16): result=tail+high ENDSELECT '
                        'ELSE result=unexpected ENDIF',
                'VAR stream:FILE choose:BOOLEAN bank:ARRAY[3] OF QUEUE_TYPE first_buf,last_buf,copy:ARRAY[2] OF INTEGER '
                'slot,key,status,head,tail,pos,count,result,low,high,unexpected:INTEGER',
            )
            for choose in (True, False):
                with self.subTest(truncated=truncated, choose=choose):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='LOW', type='INTEGER', value=20),
                        dict(program='MAIN', path='HIGH', type='INTEGER', value=30),
                    ])
                    doc = self.folder / f'bounded-queue-read-{truncated}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertEqual(report['complete'], not truncated, [item['code'] for item in report['unresolved']])
                    if not truncated:
                        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                         [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                    results = runner.run_document(doc)['results']
                    values = results['programs']['MAIN']['values']
                    if truncated and not choose:
                        self.assertEqual(results['status'], 'failed')
                        self.assertEqual((values['HEAD'], values['TAIL'], values['STREAM']['position']), (77, 88, 0))
                        self.assertEqual(values['BANK'][0]['entries'], [[1, 10]])
                        self.assertEqual(values['BANK'][2]['entries'], [[1, 30], [2, 31]])
                    else:
                        self.assertEqual(results['status'], 'completed', results['error'])
                        self.assertEqual((values['HEAD'], values['TAIL'], values['POS'], values['COUNT'], values['RESULT']),
                                         (7, 19, 12, 1, 39) if choose else (7, 41, 16, 1, 71))
                        self.assertEqual(values['BANK'][0]['entries'], [[1, 17 if choose else 10]])
                        self.assertEqual(values['BANK'][2]['entries'], [[1, 30], [2, 31]] if choose else [[1, 17], [2, 19]])

    def test_linked_alternative_open_handles_preserve_unrelated_file_operations(self):
        main = self.module(
            'MAIN', "OPEN FILE selector('WB','choice') "
                    'IF choose THEN WRITE selector(1) ELSE WRITE selector(3) ENDIF '
                    "CLOSE FILE selector OPEN FILE selector('RB','choice') READ selector(slot) CLOSE FILE selector "
                    "OPEN FILE bank[slot]('RB','seed') missing=UNINIT(bank[1]) "
                    "OPEN FILE stable('RWB','steady') WRITE stable(41) SET_FILE_POS(stable,0,status) "
                    "READ stable(n) CLOSE FILE stable COPY_FILE('steady','copied',FALSE,FALSE,status) "
                    'SELECT missing OF CASE(FALSE): result=n+low CASE(TRUE): result=n+high ENDSELECT',
            'VAR selector,stable:FILE bank:ARRAY[3] OF FILE choose,missing:BOOLEAN '
            'slot,n,status,result,low,high:INTEGER',
        )
        for choose, expected in ((True, 46), (False, 48)):
            with self.subTest(choose=choose):
                context = dict(files={'seed': {'hex': '17000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=5),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=7),
                ])
                doc = self.folder / f'alternative-open-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['MISSING'], values['N'], values['STATUS'], values['RESULT']),
                                 (not choose, 41, 0, expected))
                self.assertEqual(results['context']['files']['copied']['hex'], '29000000')

    def test_linked_close_reconciles_different_file_names_with_equal_attributes(self):
        for close_in_branch in (True, False):
            close_action = 'CLOSE FILE stream ' if close_in_branch else ''
            after_branch = '' if close_in_branch else 'CLOSE FILE stream '
            main = self.module(
                'MAIN', f"IF choose THEN OPEN FILE stream('RB','left') {close_action}"
                        f"ELSE OPEN FILE stream('RB','right') {close_action}ENDIF " + after_branch +
                        "missing=UNINIT(stream) OPEN FILE stream('RB','payload') READ stream(n) CLOSE FILE stream "
                        'IF missing THEN result=n+bias ELSE result=unexpected ENDIF',
                'VAR stream:FILE choose,missing:BOOLEAN n,result,bias,unexpected:INTEGER',
            )
            for choose in (True, False):
                with self.subTest(close_in_branch=close_in_branch, choose=choose):
                    context = dict(files={name: {'hex': '29000000'} for name in ('left', 'right', 'payload')}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                    ])
                    doc = self.folder / f'closed-descriptor-{close_in_branch}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('BIAS', 'required'), ('CHOOSE', 'required')])
                    self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'payload'}])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    self.assertEqual((values['MISSING'], values['N'], values['RESULT']), (True, 41, 42))

    def test_linked_file_delete_follows_the_selected_open_endpoint(self):
        for name in ('left', 'le*'):
            main = self.module(
                'MAIN', "IF choose THEN OPEN FILE stream('RB','left') ELSE OPEN FILE stream('RB','right') ENDIF "
                        f"DELETE_FILE('{name}',FALSE,status) READ stream(n) pos=GET_FILE_POS(stream) CLOSE FILE stream "
                        'SELECT status OF CASE(3): result=n+held CASE(0): result=n+freed ENDSELECT',
                'VAR stream:FILE choose:BOOLEAN status,n,pos,result,held,freed:INTEGER',
            )
            for choose, expected in ((True, 3), (False, 0)):
                with self.subTest(name=name, choose=choose):
                    context = dict(files={'left': {'hex': '0b000000'}, 'right': {'hex': '15000000'}}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='HELD', type='INTEGER', value=1),
                        dict(program='MAIN', path='FREED', type='INTEGER', value=2),
                    ])
                    doc = self.folder / f'possible-file-lock-{name == "left"}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required'), ('FREED', 'conditional'), ('HELD', 'conditional')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    self.assertEqual((values['STATUS'], values['POS'], values['RESULT']),
                                     (expected, 4, 12 if choose else 23))
                    self.assertEqual('left' in results['context']['files'], choose)

    def test_linked_wildcard_copy_checks_disjoint_source_and_destination_locks(self):
        main = self.module(
            'MAIN', "IF lock_source THEN OPEN FILE a('RO','src/a.dat') ELSE OPEN FILE a('RO','idle/a') ENDIF "
                    "IF lock_target THEN OPEN FILE b('RO','out/b.dat') ELSE OPEN FILE b('RO','idle/b') ENDIF "
                    "COPY_FILE('src/*.dat','out/*.dat',TRUE,FALSE,status) CLOSE FILE a CLOSE FILE b "
                    "IF status=0 THEN OPEN FILE f('RO','out/a.dat') READ f(result) CLOSE FILE f "
                    'ELSE IF status=3 THEN result=blocked ELSE result=unexpected ENDIF ENDIF',
            'VAR a,b,f:FILE lock_source,lock_target:BOOLEAN status,result,blocked,unexpected:INTEGER',
        )
        for lock_source, lock_target in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(lock_source=lock_source, lock_target=lock_target):
                busy = lock_source or lock_target
                context = dict(files={'src/a.dat': '11', 'src/b.dat': '21', 'out/b.dat': '19',
                                      'idle/a': '1', 'idle/b': '2'}, variables=[
                    dict(program='MAIN', path='LOCK_SOURCE', type='BOOLEAN', value=lock_source),
                    dict(program='MAIN', path='LOCK_TARGET', type='BOOLEAN', value=lock_target),
                    dict(program='MAIN', path='BLOCKED', type='INTEGER', value=77),
                ])
                doc = self.folder / f'disjoint-file-locks-{lock_source}-{lock_target}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BLOCKED', 'conditional'), ('LOCK_SOURCE', 'required'), ('LOCK_TARGET', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['STATUS'], values['RESULT']), (3, 77) if busy else (0, 11))
                files = results['context']['files']
                self.assertEqual('out/a.dat' in files, not busy)
                self.assertEqual(files['out/b.dat']['hex'], ('19' if busy else '21').encode('ascii').hex())

    def test_linked_file_flag_assignment_preserves_short_circuit_and_copied_value(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('RB','payload') ENDIF "
                    'ready=(UNINIT(stream)=FALSE) AND enabled saved=ready '
                    'SELECT saved OF CASE(TRUE): READ stream(result) CLOSE FILE stream '
                    'CASE(FALSE): result=fallback ENDSELECT',
            'VAR stream:FILE choose,enabled,ready,saved:BOOLEAN result,fallback:INTEGER',
        )
        for choose, enabled, expected in ((True, True, 41), (True, False, 17), (False, None, 17)):
            with self.subTest(choose=choose, enabled=enabled):
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                if enabled is not None:
                    variables.append(dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled))
                context = dict(files={'payload': {'hex': '29000000'}}, variables=variables)
                doc = self.folder / f'file-flag-{choose}-{enabled}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('ENABLED', 'conditional'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['SAVED'], values['RESULT']), (bool(enabled), expected))

    def test_linked_file_flag_assignment_preserves_fixed_boolean_array_cells(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('RB','payload') ENDIF "
                    'flags[1+1]=NOT UNINIT(stream) ready=flags[2] '
                    'IF ready THEN READ stream(result) CLOSE FILE stream ELSE result=fallback ENDIF',
            'VAR stream:FILE flags:ARRAY[2] OF BOOLEAN choose,ready:BOOLEAN result,fallback:INTEGER',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'file-flag-cell-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['FLAGS'][1], values['READY'], values['RESULT']), (choose, choose, expected))

    def test_linked_file_flag_splits_independent_boolean_array_destinations(self):
        main = self.module(
            'MAIN', "IF open_it THEN OPEN FILE stream('RB','payload') ENDIF "
                    'IF left_cell THEN slot=0 ELSE slot=1 ENDIF '
                    'flags[slot+1,2-slot]=(NOT UNINIT(stream)) AND enabled '
                    'IF flags[slot+1,2-slot] THEN READ stream(result) CLOSE FILE stream ELSE result=fallback ENDIF',
            'VAR stream:FILE flags:ARRAY[2,2] OF BOOLEAN open_it,left_cell,enabled:BOOLEAN '
            'slot,result,fallback:INTEGER',
        )
        for open_it, enabled in ((True, True), (True, False), (False, None)):
            for left_cell in (True, False):
                with self.subTest(open_it=open_it, enabled=enabled, left_cell=left_cell):
                    variables = [
                        dict(program='MAIN', path='OPEN_IT', type='BOOLEAN', value=open_it),
                        dict(program='MAIN', path='LEFT_CELL', type='BOOLEAN', value=left_cell),
                        dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                    ]
                    if enabled is not None:
                        variables.append(dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled))
                    doc = self.folder / f'dynamic-file-flag-{open_it}-{enabled}-{left_cell}.run.json'
                    prepared = create_project_document(
                        [main], doc, entry='MAIN', context=dict(files={'payload': {'hex': '29000000'}},
                                                               variables=variables), discover=True,
                    )
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('ENABLED', 'conditional'), ('FALLBACK', 'conditional'),
                                      ('LEFT_CELL', 'required'), ('OPEN_IT', 'required')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    row, column = (0, 1) if left_cell else (1, 0)
                    self.assertEqual(values['FLAGS'][row][column], bool(enabled))
                    self.assertEqual(values['FLAGS'][1-row][1-column], MISSING)
                    self.assertEqual(values['RESULT'], 41 if enabled else 17)

    def test_linked_saved_file_flag_does_not_reopen_a_closed_descriptor(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('RB','payload') ENDIF ready=NOT UNINIT(stream) "
                    'result=17 IF ready THEN CLOSE FILE stream ENDIF IF ready THEN READ stream(result) ENDIF',
            'VAR stream:FILE choose,ready:BOOLEAN result:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'stale-file-flag-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'failed' if choose else 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 17)

    def test_linked_move_file_uses_the_selected_lock_on_a_logical_name(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE f('RO','rd:jobs/a.KL') ELSE OPEN FILE f('RO','idle') ENDIF "
                    "MOVE_FILE('RD:jobs/*.kl',status) CLOSE FILE f "
                    "SELECT status OF CASE(0): PRINT_FILE('FR:jobs/a.KL',FALSE,printed) "
                    "CASE(3): PRINT_FILE('rd:jobs/a.KL',FALSE,printed) ENDSELECT",
            'VAR f:FILE choose:BOOLEAN status,printed:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'rd:jobs/a.KL': '41', 'idle': '0'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'move-file-lock-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['STATUS'], values['PRINTED']), (3 if choose else 0, 0))
                self.assertEqual(results['text_output'], '41')
                self.assertEqual('FR:jobs/a.KL' in results['context']['files'], not choose)

    def test_linked_print_file_checks_open_and_closed_descriptor_choices(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE f('RO','view') ENDIF PRINT_FILE('view',FALSE,status) "
                    'SELECT status OF CASE(0): result=visible CASE(3): CLOSE FILE f result=held ENDSELECT',
            'VAR f:FILE choose:BOOLEAN status,result,visible,held:INTEGER',
        )
        for choose, expected in ((True, 17), (False, 41)):
            with self.subTest(choose=choose):
                context = dict(files={'view': '41'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='VISIBLE', type='INTEGER', value=41),
                    dict(program='MAIN', path='HELD', type='INTEGER', value=17),
                ])
                doc = self.folder / f'print-file-lock-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['STATUS'], values['RESULT']), (3 if choose else 0, expected))
                self.assertEqual(results['text_output'], '' if choose else '41')

    def test_linked_file_locks_exclude_duplicate_endpoint_owners(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE a('RO','left') OPEN FILE b('RO','right') "
                    "ELSE OPEN FILE a('RO','right') OPEN FILE b('RO','left') ENDIF "
                    "DELETE_FILE('left',FALSE,status) READ a(first) READ b(second) CLOSE FILE a CLOSE FILE b "
                    'IF status=3 THEN result=first*10+second ELSE result=unexpected ENDIF',
            'VAR a,b:FILE choose:BOOLEAN status,first,second,result,unexpected:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'left': '11', 'right': '21'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'overlapping-file-locks-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['STATUS'], values['RESULT']), (3, 131 if choose else 221))
                self.assertIn('left', results['context']['files'])

    def test_linked_exact_file_lock_follows_a_cycle_of_competing_handles(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE a('RO','f1') OPEN FILE b('RO','f2') OPEN FILE c('RO','f3') "
                    "OPEN FILE d('RO','f4') ELSE OPEN FILE a('RO','f2') OPEN FILE b('RO','f3') "
                    "OPEN FILE c('RO','f4') OPEN FILE d('RO','f1') ENDIF "
                    "DELETE_FILE('f1',FALSE,status) CLOSE FILE a CLOSE FILE b CLOSE FILE c CLOSE FILE d "
                    'IF status=3 THEN result=held ELSE result=unexpected ENDIF',
            'VAR a,b,c,d:FILE choose:BOOLEAN status,result,held,unexpected:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={f'f{number}': str(number) for number in range(1, 5)}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='HELD', type='INTEGER', value=89),
                ])
                doc = self.folder / f'file-lock-cycle-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HELD', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['STATUS'], values['RESULT']), (3, 89))
                self.assertIn('f1', results['context']['files'])

    def test_linked_wildcard_copy_tracks_busy_and_free_overlapping_endpoints(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE a('RO','src/a.dat') OPEN FILE b('RO','middle') "
                    "ELSE OPEN FILE a('RO','middle') OPEN FILE b('RO','idle') ENDIF "
                    "COPY_FILE('src/*.dat','out/*.dat',FALSE,FALSE,status) CLOSE FILE a CLOSE FILE b "
                    "SELECT status OF CASE(0): OPEN FILE f('RO','out/a.dat') READ f(result) CLOSE FILE f "
                    'CASE(3): result=held ENDSELECT',
            'VAR a,b,f:FILE choose:BOOLEAN status,result,held:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'src/a.dat': '41', 'middle': '29', 'idle': '17'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='HELD', type='INTEGER', value=77),
                ])
                doc = self.folder / f'file-lock-copy-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HELD', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['STATUS'], values['RESULT']), (3, 77) if choose else (0, 41))
                self.assertEqual('out/a.dat' in results['context']['files'], not choose)

    def test_linked_file_lock_is_definite_across_modes_on_the_same_endpoint(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE f('RB','payload') ELSE OPEN FILE f('RWB','payload') ENDIF "
                    "DELETE_FILE('payload',FALSE,status) READ f(n) pos=GET_FILE_POS(f) CLOSE FILE f "
                    'IF status=3 THEN result=n+bias ELSE result=unexpected ENDIF',
            'VAR f:FILE choose:BOOLEAN status,n,pos,result,bias,unexpected:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='BIAS', type='INTEGER', value=1),
                ])
                doc = self.folder / f'file-lock-fixed-name-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('BIAS', 'required'), ('CHOOSE', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['STATUS'], values['RESULT'], values['POS']), (3, 42, 4))

    def test_linked_alternative_endpoints_keep_written_bytes_and_cursors_together(self):
        main = self.module(
            'MAIN', "OPEN FILE seed('WB','left') WRITE seed(11,12) CLOSE FILE seed "
                    "OPEN FILE seed('WB','right') WRITE seed(21,22,23) CLOSE FILE seed "
                    "IF choose THEN OPEN FILE stream('RWB','left') ELSE OPEN FILE stream('RWB','right') ENDIF "
                    'READ stream(head) WRITE stream(41) remaining=BYTES_LEFT(stream) '
                    'SET_FILE_POS(stream,4,status) READ stream(updated) pos=GET_FILE_POS(stream) CLOSE FILE stream '
                    'IF (updated=41) AND (pos=8) AND (status=0) THEN '
                    'SELECT remaining OF CASE(0): result=head+low CASE(4): result=head+high ENDSELECT '
                    'ELSE result=unexpected ENDIF',
            'VAR seed,stream:FILE choose:BOOLEAN head,remaining,status,updated,pos,result,low,high,unexpected:INTEGER',
        )
        for choose, head, remaining, expected in ((True, 11, 0, 16), (False, 21, 4, 28)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=5),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=7),
                ])
                doc = self.folder / f'alternative-image-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['HEAD'], values['UPDATED'], values['REMAINING'], values['POS'], values['RESULT']),
                                 (head, 41, remaining, 8, expected))
                self.assertEqual(results['context']['files']['left']['hex'],
                                 '0b00000029000000' if choose else '0b0000000c000000')
                self.assertEqual(results['context']['files']['right']['hex'],
                                 '150000001600000017000000' if choose else '150000002900000017000000')

    def test_linked_file_uninit_guard_preserves_open_endpoints_and_short_circuits(self):
        main = self.module(
            'MAIN', "IF choose THEN IF route THEN OPEN FILE stream('RB','left') "
                    "ELSE OPEN FILE stream('RB','right') ENDIF ENDIF "
                    'IF (UNINIT(stream)=FALSE) AND enabled THEN READ stream(result) '
                    'ELSE result=fallback ENDIF '
                    'IF NOT UNINIT(stream) THEN pos=GET_FILE_POS(stream) CLOSE FILE stream ELSE pos=0 ENDIF',
            'VAR stream:FILE choose,route,enabled:BOOLEAN result,fallback,pos:INTEGER',
        )
        for choose, route, enabled, expected, position in (
                (True, True, True, 11, 4), (True, False, True, 21, 4),
                (True, False, False, 31, 0), (False, None, None, 31, 0)):
            with self.subTest(choose=choose, route=route, enabled=enabled):
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=31)]
                if choose:
                    variables.extend((dict(program='MAIN', path='ROUTE', type='BOOLEAN', value=route),
                                      dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled)))
                context = dict(files={'left': {'hex': '0b000000'}, 'right': {'hex': '15000000'}}, variables=variables)
                doc = self.folder / f'file-guard-{choose}-{route}-{enabled}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('ENABLED', 'conditional'),
                                  ('FALLBACK', 'conditional'), ('ROUTE', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['POS']), (expected, position))

    def test_linked_select_file_uninit_preserves_closed_format_for_reopen(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('RB','binary') "
                    'ELSE SET_FILE_ATR(stream,ATR_EOL,124) ENDIF '
                    'SELECT UNINIT(stream) OF CASE(FALSE): READ stream(result) '
                    "CASE(TRUE): OPEN FILE stream('RO','text') READ stream(result,CR) ENDSELECT "
                    'pos=GET_FILE_POS(stream) CLOSE FILE stream',
            'VAR stream:FILE choose:BOOLEAN result,pos:INTEGER',
        )
        for choose, expected, position in ((True, 41, 4), (False, 7, 2)):
            with self.subTest(choose=choose):
                context = dict(files={'binary': {'hex': '29000000'}, 'text': '7|'}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'select-file-guard-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual(report['context_requirements'],
                                 [{'service': 'files', 'address': 'binary'}, {'service': 'files', 'address': 'text'}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['POS']), (expected, position))

    def test_linked_file_uninit_guard_narrows_bounded_array_selector(self):
        for guard in ('IF NOT UNINIT(bank[idx]) THEN READ bank[idx](result) ELSE result=fallback ENDIF',
                      'SELECT UNINIT(bank[idx]) OF CASE(FALSE): READ bank[idx](result) '
                      'CASE(TRUE): result=fallback ENDSELECT'):
            main = self.module(
                'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN idx=1 ELSE idx=3 ENDIF "
                        + guard + ' CLOSE FILE bank[1]',
                'VAR bank:ARRAY[3] OF FILE choose:BOOLEAN idx,result,fallback:INTEGER',
            )
            for choose, expected in ((True, 41), (False, 71)):
                with self.subTest(guard=guard, choose=choose):
                    context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='FALLBACK', type='INTEGER', value=71),
                    ])
                    doc = self.folder / f'file-bank-{guard.split()[0]}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guards_keep_repeated_computed_subscripts_consistent(self):
        for selector, unreachable in (('slot+1', 3), ('3-slot', 1)):
            cell = f'bank[slot,{selector}]'
            read = f'IF slot=2 THEN result=unreachable ELSE READ {cell}(result) ENDIF'
            for guard in (f'IF NOT UNINIT({cell}) THEN {read} ELSE result=fallback ENDIF',
                          f'SELECT UNINIT({cell}) OF CASE(FALSE): {read} CASE(TRUE): result=fallback ENDSELECT'):
                main = self.module(
                    'MAIN', f"OPEN FILE bank[1,2]('RB','payload') OPEN FILE bank[1,{unreachable}]('RB','unused') "
                            'IF choose THEN slot=1 ELSE slot=2 ENDIF '
                            + guard + f' CLOSE FILE bank[1,2] CLOSE FILE bank[1,{unreachable}]',
                    'VAR bank:ARRAY[2,3] OF FILE choose:BOOLEAN slot,result,fallback,unreachable:INTEGER',
                )
                for choose, expected in ((True, 41), (False, 17)):
                    with self.subTest(selector=selector, guard=guard.split()[0], choose=choose):
                        context = dict(files={'payload': {'hex': '29000000'}, 'unused': {'hex': '63000000'}},
                                       variables=[
                                           dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                                           dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                                       ])
                        doc = self.folder / f'file-guard-{unreachable}-{guard.split()[0]}-{choose}.run.json'
                        prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                        report = prepared['inputs']['template']['discovery']
                        self.assertTrue(report['complete'], report['unresolved'])
                        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                         [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                        results = runner.run_document(doc)['results']
                        self.assertEqual(results['status'], 'completed', results['error'])
                        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_checks_computed_indices_jointly_in_if_and_select(self):
        cell = 'bank[slot+1,2*(slot+1)]'
        read = f'IF slot<>0 THEN result=unexpected ELSE READ {cell}(result) ENDIF'
        for guard in (f'IF NOT UNINIT({cell}) THEN {read} ELSE result=fallback ENDIF',
                      f'SELECT UNINIT({cell}) OF CASE(FALSE): {read} CASE(TRUE): result=fallback ENDSELECT'):
            main = self.module(
                'MAIN', "OPEN FILE bank[1,2]('RB','payload') OPEN FILE bank[1,4]('RB','unused') "
                        'slot=pick MOD 6 ' + guard + ' CLOSE FILE bank[1,2] CLOSE FILE bank[1,4]',
                'VAR bank:ARRAY[6,12] OF FILE pick,slot,result,fallback,unexpected:INTEGER',
            )
            for pick, expected in ((6, 41), (3, 17), (-6, 41), (-2, 17)):
                with self.subTest(branch=guard.split()[0], pick=pick):
                    context = dict(files={'payload': {'hex': '29000000'}, 'unused': {'hex': '63000000'}},
                                   variables=[
                                       dict(program='MAIN', path='PICK', type='INTEGER', value=pick),
                                       dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                                   ])
                    doc = self.folder / f'computed-file-{guard.split()[0]}-{pick}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('FALLBACK', 'conditional'), ('PICK', 'required')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_computed_file_guard_leaves_reachable_invalid_integer_operation_partial(self):
        for protected in (False, True):
            guard = 'NOT UNINIT(bank[1 DIV divisor])'
            if protected:
                guard = '(divisor<>0) AND ' + guard
            main = self.module(
                'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN divisor=1 ELSE divisor=0 ENDIF "
                        f'IF {guard} THEN READ bank[1](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
                'VAR bank:ARRAY[1] OF FILE choose:BOOLEAN divisor,result,fallback:INTEGER',
            )
            for choose in (True, False):
                with self.subTest(protected=protected, choose=choose):
                    context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                    ])
                    doc = self.folder / f'computed-file-divide-{protected}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertEqual(report['complete'], protected, report['unresolved'])
                    if not protected:
                        self.assertIn('dynamic-address', {entry['code'] for entry in report['unresolved']})
                    results = runner.run_document(doc)['results']
                    if protected or choose:
                        self.assertEqual(results['status'], 'completed', results['error'])
                        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 41 if choose else 17)
                    else:
                        self.assertEqual(results['status'], 'failed')
                        self.assertIn('Division by zero', results['error']['message'])

    def test_linked_file_guard_select_keeps_short_circuit_and_later_file_read(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('RB','payload') ENDIF "
                    'SELECT (UNINIT(stream)=FALSE) AND enabled OF '
                    'CASE(TRUE): ready=TRUE ELSE: ready=FALSE ENDSELECT '
                    'IF ready THEN READ stream(result) CLOSE FILE stream ELSE result=fallback ENDIF',
            'VAR stream:FILE choose,enabled,ready:BOOLEAN result,fallback:INTEGER',
        )
        for choose, enabled, expected in ((True, True, 41), (True, False, 17), (False, None, 17)):
            with self.subTest(choose=choose, enabled=enabled):
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                if enabled is not None:
                    variables.append(dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled))
                context = dict(files={'payload': {'hex': '29000000'}}, variables=variables)
                doc = self.folder / f'file-select-continuation-{choose}-{enabled}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('ENABLED', 'conditional'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['READY'], values['RESULT']), (bool(enabled), expected))

    def test_linked_file_guard_uses_pure_builtin_indexes_with_pythonic_rounding(self):
        cell = 'bank[ABS(slot),ROUND((2*slot+7)/2.0)]'
        main = self.module(
            'MAIN', "OPEN FILE bank[1,2]('RB','payload') OPEN FILE bank[1,3]('RB','unused') "
                    'IF choose THEN slot=-1 ELSE slot=1 ENDIF '
                    f'SELECT UNINIT({cell}) OF CASE(FALSE): '
                    f'IF slot=-1 THEN READ {cell}(result) ELSE result=unexpected ENDIF '
                    'ELSE: result=fallback ENDSELECT CLOSE FILE bank[1,2] CLOSE FILE bank[1,3]',
            'VAR bank:ARRAY[1,4] OF FILE choose:BOOLEAN slot,result,fallback,unexpected:INTEGER',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}, 'unused': {'hex': '63000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'builtin-file-select-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_keeps_reachable_builtin_domain_error_partial(self):
        for guarded in (False, True):
            guard = 'NOT UNINIT(bank[TRUNC(SQRT(argument))])'
            if guarded:
                guard = '(argument>=0) AND ' + guard
            main = self.module(
                'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN argument=1 ELSE argument=-1 ENDIF "
                        f'IF {guard} THEN READ bank[1](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
                'VAR bank:ARRAY[1] OF FILE choose:BOOLEAN argument,result,fallback:INTEGER',
            )
            context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
                dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
            ])
            doc = self.folder / f'builtin-file-domain-{guarded}.run.json'
            prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
            report = prepared['inputs']['template']['discovery']
            self.assertEqual(report['complete'], guarded, report['unresolved'])
            results = runner.run_document(doc)['results']
            if guarded:
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 17)
            else:
                self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
                self.assertEqual(results['status'], 'failed')
                self.assertIn('SQRT argument must not be negative', results['error']['message'])

    def test_linked_file_guard_tracks_local_single_return_index_with_reference_argument(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=0 ELSE slot=1 ENDIF "
                    'SELECT UNINIT(bank[cell_for(slot)]) OF '
                    'CASE(FALSE): READ bank[cell_for(slot+0)](result) ELSE: result=fallback ENDSELECT '
                    'CLOSE FILE bank[1]',
            'VAR bank:ARRAY[3] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE cell_for(arg:INTEGER):INTEGER CONST shift=1 '
            'BEGIN RETURN (2*ABS(arg))+shift END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'routine-file-selector-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_mutating_selector_keeps_unproven_subscript_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=0 ELSE slot=2 ENDIF "
                    'IF NOT UNINIT(bank[advance(slot)]) THEN READ bank[slot](result) ELSE result=fallback ENDIF',
            'VAR bank:ARRAY[2] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE advance(arg:INTEGER):INTEGER BEGIN arg=arg+1 RETURN arg END advance',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'mutating-file-selector-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('CHOOSE', {row['path'] for row in report['inputs']})
                results = runner.run_document(doc)['results']
                values = results['programs']['MAIN']['values']
                self.assertEqual(values['SLOT'], 1 if choose else 3)
                if choose:
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual(values['RESULT'], 41)
                else:
                    self.assertEqual(results['status'], 'failed')

    def test_linked_file_guard_tracks_typed_locals_and_nested_helper(self):
        routines = (
            'ROUTINE magnitude(arg:INTEGER):INTEGER BEGIN RETURN 2*ABS(arg) END magnitude '
            'ROUTINE cell_for(arg:INTEGER):INTEGER VAR computed:REAL index_value:INTEGER '
            'BEGIN computed=magnitude(arg) computed=computed+1.5 '
            'index_value=TRUNC(computed) RETURN index_value END cell_for'
        )
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=0 ELSE slot=1 ENDIF "
                    'SELECT UNINIT(bank[cell_for(slot)]) OF CASE(FALSE): READ bank[cell_for(slot)](result) '
                    'ELSE: result=fallback ENDSELECT CLOSE FILE bank[1]',
            'VAR bank:ARRAY[3] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            routines,
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'composed-file-selector-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['RESULT']), (0 if choose else 1, expected))

    def test_linked_file_guard_does_not_treat_mutating_nested_routine_as_pure(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=0 ELSE slot=2 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(slot)]) THEN READ bank[slot](result) ELSE result=fallback ENDIF',
            'VAR bank:ARRAY[2] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE advance(arg:INTEGER):INTEGER BEGIN arg=arg+1 RETURN arg END advance '
            'ROUTINE cell_for(arg:INTEGER):INTEGER VAR selected:INTEGER '
            'BEGIN selected=advance(arg) RETURN selected END cell_for',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'nested-mutating-file-selector-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('CHOOSE', {row['path'] for row in report['inputs']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed' if choose else 'failed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['SLOT'], 1 if choose else 3)

    def test_linked_file_guard_tracks_short_circuit_and_early_return_in_selector(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=2 ELSE slot=0 ENDIF "
                    'SELECT UNINIT(bank[cell_for(slot)]) OF CASE(FALSE): READ bank[cell_for(slot)](result) '
                    'ELSE: result=fallback ENDSELECT CLOSE FILE bank[1]',
            'VAR bank:ARRAY[2] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE cell_for(arg:INTEGER):INTEGER VAR eligible:BOOLEAN '
            'BEGIN eligible=(arg<>0) AND ((4 DIV arg)>1) '
            'IF eligible THEN RETURN 1 ENDIF RETURN 2 END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'conditional-file-selector-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_keeps_conditionally_read_reference_optional(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF NOT UNINIT(bank[cell_for(skip,optional_value)]) THEN READ bank[1](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[2] OF FILE skip:BOOLEAN optional_value,result,fallback:INTEGER',
            'ROUTINE cell_for(omit:BOOLEAN; candidate:INTEGER):INTEGER '
            'BEGIN IF omit OR (candidate>5) THEN RETURN 1 ENDIF RETURN 2 END cell_for',
        )
        context = dict(files={'payload': {'hex': '29000000'}}, variables=[
            dict(program='MAIN', path='SKIP', type='BOOLEAN', value=True),
            dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
        ])
        doc = self.folder / 'conditionally-read-file-selector-reference.run.json'
        report = create_project_document([main], doc, entry='MAIN', context=context,
                                         discover=True)['inputs']['template']['discovery']
        levels = {row['path']: row['certainty'] for row in report['inputs']}
        self.assertEqual(levels['OPTIONAL_VALUE'], 'conditional', levels)
        result = runner.run_document(doc)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_guard_tracks_first_matching_case_in_selector_helper(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=1 ELSE slot=3 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(slot)]) THEN READ bank[cell_for(slot)](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[3] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE cell_for(arg:INTEGER):INTEGER VAR selected:INTEGER '
            'BEGIN SELECT arg OF CASE(1,2): selected=1 CASE(arg DIV 1): selected=2 '
            'ELSE: selected=3 ENDSELECT RETURN selected END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'helper-select-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_checks_labels_after_first_matching_case_in_helper(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN denom=1 ELSE denom=0 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(denom)]) THEN READ bank[1](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[2] OF FILE choose:BOOLEAN denom,result,fallback:INTEGER',
            'ROUTINE cell_for(arg:INTEGER):INTEGER '
            'BEGIN SELECT 1 OF CASE(1): RETURN 1 CASE(4 DIV arg): RETURN 2 '
            'ELSE: RETURN 2 ENDSELECT END cell_for',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'late-helper-label-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed' if choose else 'failed', result['error'])
                if choose:
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertIn('Division by zero', result['error']['message'])

    def test_linked_file_guard_tracks_zero_and_full_budget_while_in_helper(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=0 ELSE slot=32 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(slot)]) THEN READ bank[cell_for(slot)](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[3] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE cell_for(arg:INTEGER):INTEGER VAR remaining,selected:INTEGER '
            'BEGIN remaining=arg selected=1 WHILE remaining>0 DO '
            'selected=3 remaining=remaining-1 ENDWHILE RETURN selected END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'while-helper-selector-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_exceeding_helper_loop_budget_stays_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN count=32 ELSE count=33 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(count)]) THEN READ bank[1](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[1] OF FILE choose:BOOLEAN count,result,fallback:INTEGER',
            'ROUTINE cell_for(arg:INTEGER):INTEGER VAR remaining:INTEGER '
            'BEGIN remaining=arg WHILE remaining>0 DO remaining=remaining-1 ENDWHILE '
            'RETURN remaining+1 END cell_for',
        )
        context = dict(files={'payload': {'hex': '29000000'}}, variables=[
            dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
            dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
        ])
        doc = self.folder / 'while-helper-over-budget.run.json'
        report = create_project_document([main], doc, entry='MAIN', context=context,
                                         discover=True)['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        result = runner.run_document(doc)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_guard_counts_inclusive_for_after_initializing_local(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=31 ELSE slot=-1 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(slot)]) THEN READ bank[cell_for(slot)](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[3] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE cell_for(n:INTEGER):INTEGER VAR counter,selected:INTEGER '
            'BEGIN selected=3 counter=1 '
            'FOR counter=counter+1 TO counter+n DO IF counter=33 THEN selected=1 ENDIF ENDFOR '
            'counter=1 RETURN selected+counter-1 END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'for-helper-selector-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_for_helper_keeps_budget_and_cleared_locals_partial(self):
        cases = (
            ('INTEGER', 'FOR i=1 TO n DO ENDFOR RETURN 1', 'completed', None),
            ('INTEGER', 'i=1 FOR i=2 TO i-1 DO ENDFOR RETURN i', 'failed', 'uninitialized'),
            ('SHORT', 'FOR i=32766 TO 32767 DO RETURN 1 ENDFOR RETURN 1', 'failed', 'SHORT FOR bounds'),
            ('INTEGER', 'i=1 WHILE n>0 DO j=i FOR i=1 TO 1 DO ENDFOR n_local=n_local+1 '
                        'IF n_local=2 THEN RETURN 1 ENDIF ENDWHILE RETURN 1', 'failed', 'uninitialized'),
        )
        for index, (counter_type, body, status, error) in enumerate(cases):
            with self.subTest(index=index):
                main = self.module(
                    'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=32 ELSE slot=33 ENDIF "
                            'IF NOT UNINIT(bank[cell_for(slot)]) THEN READ bank[1](result) '
                            'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
                    'VAR bank:ARRAY[1] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
                    f'ROUTINE cell_for(n:INTEGER):INTEGER VAR i:{counter_type} j,n_local:INTEGER '
                    f'BEGIN j=n n_local=0 {body} END cell_for',
                )
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'for-helper-partial-{index}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], status, result['error'])
                if error is None:
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertIn(error, result['error']['message'])

    def test_linked_file_guard_samples_nested_repeat_captures_once_per_activation(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=0 ELSE slot=2 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(slot)]) THEN READ bank[cell_for(slot)](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[3] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE next_value(x:INTEGER):INTEGER BEGIN RETURN x+1 END next_value '
            'ROUTINE cell_for(n:INTEGER):INTEGER VAR phase,count,base:INTEGER BEGIN '
            'base=n count=0 FOR phase=1 TO 2 DO count=phase+base '
            'REPEAT count=count+1 UNTIL count>=next_value(EVAL(next_value(EVAL(count)))) '
            'ENDFOR RETURN count-4 END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'repeat-sample-activation-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_keeps_eager_capture_failure_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN slot=2 ELSE slot=0 ENDIF "
                    'IF NOT UNINIT(bank[cell_for(slot)]) THEN READ bank[1](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[1] OF FILE choose:BOOLEAN slot,result,fallback:INTEGER',
            'ROUTINE cell_for(n:INTEGER):INTEGER VAR done:BOOLEAN BEGIN '
            'REPEAT done=TRUE UNTIL done OR (EVAL(8 DIV n)=4) RETURN 1 END cell_for',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'repeat-eager-sample-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                result = runner.run_document(doc)['results']
                if choose:
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('Division by zero', result['error']['message'])

    def test_linked_file_guard_correlates_fixed_array_and_field_operands(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1,1]('RB','payload') "
                    'IF choose THEN route_data[1].slots[1,2]=1 ELSE route_data[1].slots[1,2]=2 ENDIF '
                    'IF NOT UNINIT(bank[2*route_data[1].slots[1,(2)]-route_data[1].slots[1,2],'
                    'cell_for(route_data[1].slots[1,2])]) THEN READ bank[1,1](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1,1]',
            'TYPE route_t=STRUCTURE slots:ARRAY[2,2] OF INTEGER spare:INTEGER ENDSTRUCTURE '
            'VAR route_data:ARRAY[2] OF route_t bank:ARRAY[2,2] OF FILE choose:BOOLEAN result,fallback:INTEGER',
            'ROUTINE cell_for(n:INTEGER):INTEGER BEGIN RETURN n END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'fixed-leaf-selection-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_keeps_invalid_fixed_leaf_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF NOT UNINIT(bank[slot_for(routes[3].cell)]) THEN READ bank[1](result) ENDIF '
                    'CLOSE FILE bank[1]',
            'TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE '
            'VAR routes:ARRAY[2] OF route_t bank:ARRAY[1] OF FILE result:INTEGER',
            'ROUTINE slot_for(cell:INTEGER):INTEGER BEGIN RETURN cell END slot_for',
        )
        context = dict(files={'payload': {'hex': '29000000'}})
        doc = self.folder / 'fixed-leaf-invalid.run.json'
        report = create_project_document([main], doc, entry='MAIN', context=context,
                                         discover=True)['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertIn('selection', [row['code'] for row in report['unresolved']])
        result = runner.run_document(doc)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('Array index 3 outside 1..2', result['error']['message'])

    def test_linked_file_guard_correlates_cells_selected_by_constant_expressions(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1,1]('RB','payload') "
                    'IF choose THEN routes[row_id].slots[1,col_id]=1 ELSE routes[row_id].slots[1,col_id]=2 ENDIF '
                    'IF NOT UNINIT(bank[2*routes[row_id+0].slots[1,ABS(-col_id)]-'
                    'routes[1].slots[1,ROUND(1.5)],cell_for(routes[row_id].slots[1,col_id])]) '
                    'THEN READ bank[1,1](result) ELSE result=fallback ENDIF CLOSE FILE bank[1,1]',
            'CONST row_id=1 col_id=2 '
            'TYPE route_t=STRUCTURE slots:ARRAY[2,2] OF INTEGER spare:INTEGER ENDSTRUCTURE '
            'VAR routes:ARRAY[2] OF route_t bank:ARRAY[2,2] OF FILE choose:BOOLEAN result,fallback:INTEGER',
            'ROUTINE cell_for(n:INTEGER):INTEGER BEGIN RETURN n END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'constant-leaf-selection-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_checks_constant_expression_only_when_reached(self):
        for skip in (True, False):
            with self.subTest(skip=skip):
                main = self.module(
                    'MAIN', f"OPEN FILE bank[1]('RB','payload') skip_bad={'TRUE' if skip else 'FALSE'} "
                            'IF skip_bad OR NOT UNINIT(bank[cell_for(routes[1 DIV divisor].cell)]) '
                            'THEN READ bank[1](result) ENDIF CLOSE FILE bank[1]',
                    'CONST divisor=0 TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE '
                    'VAR routes:ARRAY[2] OF route_t bank:ARRAY[1] OF FILE skip_bad:BOOLEAN result:INTEGER',
                    'ROUTINE cell_for(n:INTEGER):INTEGER BEGIN RETURN n END cell_for',
                )
                context = dict(files={'payload': {'hex': '29000000'}})
                doc = self.folder / f'constant-leaf-reachable-{skip}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertEqual(report['complete'], skip, report['unresolved'])
                result = runner.run_document(doc)['results']
                if skip:
                    self.assertEqual(report['inputs'], [])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('Division by zero', result['error']['message'])

    def test_linked_file_guard_correlates_bounded_nested_operand_cells(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1,1]('RB','payload') "
                    'mapping[1]=2 mapping[2]=1 routes[1].cell=2 routes[2].cell=1 '
                    'IF choose THEN row_id=1 ELSE row_id=2 ENDIF '
                    'IF NOT UNINIT(bank[2*row_id-row_id, '
                    '2*routes[mapping[row_id]].cell-cell_for(routes[mapping[cell_for(row_id+0)]].cell)]) '
                    'THEN READ bank[1,1](result) ELSE result=fallback ENDIF CLOSE FILE bank[1,1]',
            'TYPE route_t=STRUCTURE cell:INTEGER spare:INTEGER ENDSTRUCTURE '
            'VAR routes:ARRAY[2] OF route_t mapping:ARRAY[2] OF INTEGER bank:ARRAY[2,2] OF FILE '
            'choose:BOOLEAN row_id,result,fallback:INTEGER',
            'ROUTINE cell_for(n:INTEGER):INTEGER BEGIN RETURN n END cell_for',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'nested-operand-selection-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_keeps_out_of_range_operand_choices_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') routes[1].cell=1 "
                    'IF choose THEN row_id=1 ELSE row_id=3 ENDIF '
                    'IF NOT UNINIT(bank[cell_for(routes[row_id].cell)]) THEN READ bank[1](result) ENDIF '
                    'CLOSE FILE bank[1]',
            'TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE '
            'VAR routes:ARRAY[2] OF route_t bank:ARRAY[1] OF FILE choose:BOOLEAN row_id,result:INTEGER',
            'ROUTINE cell_for(n:INTEGER):INTEGER BEGIN RETURN n END cell_for',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'operand-choice-invalid-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                result = runner.run_document(doc)['results']
                if choose:
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('Array index 3 outside 1..2', result['error']['message'])

    def test_linked_file_guard_bounds_nested_operand_branches_across_dimensions(self):
        for width, height, complete in ((4, 6, True), (5, 5, False)):
            with self.subTest(width=width):
                main = self.module(
                    'MAIN', "OPEN FILE bank[1]('RB','payload') "
                            f'FOR i=1 TO {width} DO FOR j=1 TO {height} DO routes[i,j]=1 ENDFOR ENDFOR '
                            f'row_id=(row_input MOD {width})+1 col_id=(col_input MOD {height})+1 '
                            'IF NOT UNINIT(bank[cell_for(routes[row_id,col_id])]) '
                            'THEN READ bank[1](result) ENDIF CLOSE FILE bank[1]',
                    f'VAR routes:ARRAY[{width},{height}] OF INTEGER bank:ARRAY[1] OF FILE '
                    'i,j,row_id,col_id,row_input,col_input,result:INTEGER',
                    'ROUTINE cell_for(n:INTEGER):INTEGER BEGIN RETURN n END cell_for',
                )
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='ROW_INPUT', type='INTEGER', value=0),
                    dict(program='MAIN', path='COL_INPUT', type='INTEGER', value=0),
                ])
                doc = self.folder / f'operand-choice-limit-{width}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertEqual(report['complete'], complete, report['unresolved'])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_guard_discovers_only_reached_short_circuit_operands(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF NOT UNINIT(bank[cell_for(skip_extra OR checks[2])]) THEN READ bank[1](result) '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[3] OF FILE checks:ARRAY[2] OF BOOLEAN skip_extra:BOOLEAN result,fallback:INTEGER',
            'ROUTINE cell_for(ok:BOOLEAN):INTEGER BEGIN IF ok THEN RETURN 1 ELSE RETURN 3 ENDIF END cell_for',
        )
        for skip_extra, other, expected in ((True, False, 41), (False, False, 17), (False, True, 41)):
            with self.subTest(skip_extra=skip_extra, other=other):
                variables = [
                    dict(program='MAIN', path='SKIP_EXTRA', type='BOOLEAN', value=skip_extra),
                    dict(program='MAIN', path='CHECKS', type=['ARRAY', 2, ['BOOLEAN']],
                         value=[{'uninitialized': True}, other]),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ]
                context = dict(files={'payload': {'hex': '29000000'}}, variables=variables)
                doc = self.folder / f'file-selector-short-circuit-{skip_extra}-{other}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHECKS[2]', 'conditional'), ('FALLBACK', 'conditional'),
                                  ('SKIP_EXTRA', 'required')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_skips_unreached_invalid_short_circuit_address(self):
        for skip in (True, False):
            with self.subTest(skip=skip):
                main = self.module(
                    'MAIN', "OPEN FILE bank[1]('RB','payload') routes[1].cell=1 bad_index=3 "
                            f"skip_bad={'TRUE' if skip else 'FALSE'} "
                            'IF NOT UNINIT(bank[routes[cell_for(skip_bad OR checks[bad_index])].cell]) '
                            'THEN READ bank[1](result) ENDIF CLOSE FILE bank[1]',
                    'TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE '
                    'VAR routes:ARRAY[2] OF route_t bank:ARRAY[1] OF FILE checks:ARRAY[2] OF BOOLEAN '
                    'skip_bad:BOOLEAN bad_index,result:INTEGER',
                    'ROUTINE cell_for(ok:BOOLEAN):INTEGER BEGIN IF ok THEN RETURN 1 ELSE RETURN 2 ENDIF END cell_for',
                )
                context = dict(files={'payload': {'hex': '29000000'}})
                doc = self.folder / f'nested-short-circuit-address-{skip}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertEqual(report['complete'], skip, report['unresolved'])
                result = runner.run_document(doc)['results']
                if skip:
                    self.assertEqual(report['inputs'], [])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('Array index 3 outside 1..2', result['error']['message'])

    def test_linked_file_guard_counts_only_reached_short_circuit_cases(self):
        for width, complete in ((23, True), (24, False)):
            with self.subTest(width=width):
                main = self.module(
                    'MAIN', "OPEN FILE bank[1]('RB','payload') "
                            f'FOR i=1 TO {width} DO checks[i]=FALSE ENDFOR row_id=(row_input MOD {width})+1 '
                            'IF NOT UNINIT(bank[cell_for(ready OR checks[row_id])]) THEN READ bank[1](result) '
                            'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
                    f'VAR checks:ARRAY[{width}] OF BOOLEAN bank:ARRAY[3] OF FILE ready:BOOLEAN '
                    'i,row_id,row_input,result,fallback:INTEGER',
                    'ROUTINE cell_for(ok:BOOLEAN):INTEGER BEGIN IF ok THEN RETURN 1 ELSE RETURN 3 ENDIF END cell_for',
                )
                variables = [dict(program='MAIN', path='READY', type='BOOLEAN', value=False),
                             dict(program='MAIN', path='ROW_INPUT', type='INTEGER', value=0),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                context = dict(files={'payload': {'hex': '29000000'}}, variables=variables)
                doc = self.folder / f'file-selector-short-circuit-budget-{width}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertEqual(report['complete'], complete, report['unresolved'])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 17)

    def test_linked_file_guard_refines_projected_boolean_and_integer_cells(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN row_id=1 ELSE row_id=2 ENDIF "
                    'IF (prefs[row_id].enabled<>FALSE) AND (1<=prefs[row_id].slot_id) '
                    'AND (prefs[row_id].slot_id<=2) AND NOT UNINIT(bank[prefs[row_id].slot_id]) '
                    'THEN READ bank[prefs[row_id].slot_id](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE enabled:BOOLEAN slot_id:INTEGER unused:INTEGER ENDSTRUCTURE '
            'VAR prefs:ARRAY[2] OF pref_t bank:ARRAY[2] OF FILE choose:BOOLEAN row_id,result,fallback:INTEGER',
        )
        for choose, enabled, slot_id, expected in ((True, True, 1, 41), (False, True, 2, 17),
                                                   (True, False, None, 17), (False, True, 9, 17)):
            with self.subTest(choose=choose, enabled=enabled, slot_id=slot_id):
                missing = {'uninitialized': True}
                record = {'ENABLED': enabled, 'SLOT_ID': slot_id if slot_id is not None else missing,
                          'UNUSED': missing}
                unused = {'ENABLED': missing, 'SLOT_ID': missing, 'UNUSED': missing}
                records = [record, unused] if choose else [unused, record]
                schema = ['STRUCTURE', 'PREF_T', [['ENABLED', ['BOOLEAN']], ['SLOT_ID', ['INTEGER']],
                                                   ['UNUSED', ['INTEGER']]]]
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='PREFS', type=['ARRAY', 2, schema], value=records),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                context = dict(files={'payload': {'hex': '29000000'}}, variables=variables)
                doc = self.folder / f'projected-file-guard-{choose}-{enabled}-{slot_id}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'), ('PREFS[1].ENABLED', 'conditional'),
                    ('PREFS[1].SLOT_ID', 'conditional'), ('PREFS[2].ENABLED', 'conditional'),
                    ('PREFS[2].SLOT_ID', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_checks_projected_boolean_address_only_when_reached(self):
        for skip in (True, False):
            with self.subTest(skip=skip):
                main = self.module(
                    'MAIN', f"OPEN FILE bank[1]('RB','payload') skip_bad={'TRUE' if skip else 'FALSE'} "
                            'IF skip_bad OR (prefs[3].enabled AND NOT UNINIT(bank[1])) '
                            'THEN READ bank[1](result) ENDIF CLOSE FILE bank[1]',
                    'TYPE pref_t=STRUCTURE enabled:BOOLEAN ENDSTRUCTURE '
                    'VAR prefs:ARRAY[2] OF pref_t bank:ARRAY[1] OF FILE skip_bad:BOOLEAN result:INTEGER',
                )
                context = dict(files={'payload': {'hex': '29000000'}})
                doc = self.folder / f'projected-guard-boolean-address-{skip}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertEqual(report['complete'], skip, report['unresolved'])
                result = runner.run_document(doc)['results']
                if skip:
                    self.assertEqual(report['inputs'], [])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('Array index 3 outside 1..2', result['error']['message'])

    def test_linked_file_guard_compares_boolean_and_integer_cells(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') policy[1].enabled=TRUE policy[2].enabled=TRUE "
                    'policy[1].min_slot=1 policy[1].max_slot=2 policy[2].min_slot=1 policy[2].max_slot=2 '
                    'IF choose THEN row_id=1 ELSE row_id=2 ENDIF '
                    'IF (prefs[row_id].enabled=policy[row_id].enabled) AND '
                    '(policy[row_id].min_slot<=prefs[row_id].slot_id) AND '
                    '(prefs[row_id].slot_id<=policy[row_id].max_slot) AND NOT UNINIT(bank[prefs[row_id].slot_id]) '
                    'THEN READ bank[prefs[row_id].slot_id](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE enabled:BOOLEAN slot_id:INTEGER ENDSTRUCTURE '
            'TYPE policy_t=STRUCTURE enabled:BOOLEAN min_slot:INTEGER max_slot:INTEGER ENDSTRUCTURE '
            'VAR prefs:ARRAY[2] OF pref_t policy:ARRAY[2] OF policy_t bank:ARRAY[2] OF FILE '
            'choose:BOOLEAN row_id,result,fallback:INTEGER',
        )
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['ENABLED', ['BOOLEAN']], ['SLOT_ID', ['INTEGER']]]]]
        for choose, enabled, slot_id, expected in ((True, True, 1, 41), (False, True, 2, 17),
                                                   (True, False, None, 17), (False, True, -2, 17)):
            with self.subTest(choose=choose, enabled=enabled, slot_id=slot_id):
                missing = {'uninitialized': True}
                active = {'ENABLED': enabled, 'SLOT_ID': missing if slot_id is None else slot_id}
                inactive = {'ENABLED': missing, 'SLOT_ID': missing}
                records = [active, inactive] if choose else [inactive, active]
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='PREFS', type=schema, value=records),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'cell-comparison-{choose}-{enabled}-{slot_id}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'), ('PREFS[1].ENABLED', 'conditional'),
                    ('PREFS[1].SLOT_ID', 'conditional'), ('PREFS[2].ENABLED', 'conditional'),
                    ('PREFS[2].SLOT_ID', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_reuses_left_cell_value_in_right_address(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','first') OPEN FILE bank[2]('RB','second') "
                    'limits[1]=2 limits[2]=3 IF choose THEN slot_id=1 ELSE slot_id=2 ENDIF '
                    'IF (slot_id<limits[slot_id]) AND NOT UNINIT(bank[slot_id]) '
                    'THEN READ bank[slot_id](result) ELSE result=fallback ENDIF '
                    'CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR limits:ARRAY[2] OF INTEGER bank:ARRAY[2] OF FILE choose:BOOLEAN slot_id,result,fallback:INTEGER',
        )
        files = {'first': {'hex': '29000000'}, 'second': {'hex': '2a000000'}}
        for choose, expected in ((True, 41), (False, 42)):
            with self.subTest(choose=choose):
                context = dict(files=files, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)])
                doc = self.folder / f'cell-comparison-shared-address-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', context=context,
                                                 discover=True)['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_compares_aliases_without_enumerating_their_value(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF choose THEN row_id=1 ELSE row_id=2 ENDIF '
                    'IF (routes[row_id]=routes[1+row_id-1]) AND NOT UNINIT(bank[1]) '
                    'THEN READ bank[1](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR routes:ARRAY[2] OF INTEGER bank:ARRAY[1] OF FILE '
            'choose:BOOLEAN row_id,result,fallback:INTEGER',
        )
        context = dict(files={'payload': {'hex': '29000000'}}, variables=[
            dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
            dict(program='MAIN', path='ROUTES', type=['ARRAY', 2, ['INTEGER']], value=[-993, 1934567]),
        ])
        doc = self.folder / 'cell-comparison-alias.run.json'
        report = create_project_document([main], doc, entry='MAIN', context=context,
                                         discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('CHOOSE', 'required'), ('ROUTES[1]', 'conditional'), ('ROUTES[2]', 'conditional')])
        result = runner.run_document(doc)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_guard_compares_bounded_string_fields(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') policy.tag='STOP' "
                    "IF choose THEN prefs[1].tag='RUN' ELSE prefs[1].tag='STOP' ENDIF "
                    "IF ('RUN'>=prefs[1].tag) AND (prefs[1].tag<>policy.tag) "
                    'AND NOT UNINIT(bank[STR_LEN(prefs[1].tag)-2]) '
                    'THEN READ bank[STR_LEN(prefs[1].tag)-2](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs:ARRAY[2] OF pref_t policy:pref_t bank:ARRAY[2] OF FILE choose:BOOLEAN result,fallback:INTEGER',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'string-file-guard-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_narrows_integer_cells_with_real_bounds(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') policy.low=0.5 policy.high=1.5 "
                    'IF (policy.low<policy.high) AND (policy.high>1) AND (prefs[1].slot_id>=policy.low) '
                    'AND (policy.high>prefs[1].slot_id) AND (prefs[1].slot_id<>policy.high) '
                    'AND NOT UNINIT(bank[prefs[1].slot_id]) '
                    'THEN READ bank[prefs[1].slot_id](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE slot_id:INTEGER ENDSTRUCTURE '
            'TYPE policy_t=STRUCTURE low:REAL high:REAL ENDSTRUCTURE '
            'VAR prefs:ARRAY[1] OF pref_t policy:policy_t bank:ARRAY[1] OF FILE result,fallback:INTEGER',
        )
        schema = ['ARRAY', 1, ['STRUCTURE', 'PREF_T', [['SLOT_ID', ['INTEGER']]]]]
        for slot_id, expected in ((1, 41), (0, 17), (2, 17)):
            with self.subTest(slot_id=slot_id):
                variables = [dict(program='MAIN', path='PREFS', type=schema, value=[{'SLOT_ID': slot_id}]),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'real-bound-file-guard-{slot_id}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('FALLBACK', 'conditional'), ('PREFS[1].SLOT_ID', 'required')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_guard_matches_editable_strings_without_revisiting_excluded_value(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') policy.tag='RUN' "
                    'IF choose THEN row_id=1 ELSE row_id=2 ENDIF '
                    'IF (policy.tag=prefs[row_id].tag) AND NOT UNINIT(bank[STR_LEN(prefs[row_id].tag)-2]) '
                    'THEN READ bank[STR_LEN(prefs[row_id].tag)-2](result) ELSE '
                    "IF prefs[row_id].tag='RUN' THEN result=impossible ELSE result=fallback ENDIF "
                    'ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs:ARRAY[2] OF pref_t policy:pref_t bank:ARRAY[1] OF FILE '
            'choose:BOOLEAN row_id,result,fallback,impossible:INTEGER',
        )
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        for choose, tag, expected in ((True, 'RUN', 41), (False, 'RUN', 41), (True, 'X', 17)):
            with self.subTest(choose=choose, tag=tag):
                active, unused = {'TAG': tag}, {'TAG': {'uninitialized': True}}
                records = [active, unused] if choose else [unused, active]
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='PREFS', type=schema, value=records),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'editable-string-guard-{choose}-{tag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'),
                    ('PREFS[1].TAG', 'conditional'), ('PREFS[2].TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_fixed_select_combines_projected_string_guards_and_labels(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF choose THEN row_id=1 ELSE row_id=2 ENDIF '
                    "IF (prefs[row_id].tag<>'RUN') AND NOT UNINIT(bank[1]) THEN "
                    'SELECT prefs[row_id].tag OF '
                    "CASE('RUN'): result=impossible "
                    "CASE('STOP'): result=STR_LEN(prefs[row_id].tag) "
                    "ELSE: IF prefs[row_id].tag='STOP' THEN result=impossible ELSE result=fallback ENDIF "
                    'ENDSELECT '
                    'ELSE READ bank[STR_LEN(prefs[row_id].tag)-2](result) ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs:ARRAY[2] OF pref_t bank:ARRAY[1] OF FILE '
            'choose:BOOLEAN row_id,result,fallback,impossible:INTEGER',
        )
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        examples = ((True, 'RUN', 41), (False, 'STOP', 4), (True, 'X', 17))
        for choose, tag, expected in examples:
            with self.subTest(choose=choose, tag=tag):
                active, unused = {'TAG': tag}, {'TAG': {'uninitialized': True}}
                records = [active, unused] if choose else [unused, active]
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='PREFS', type=schema, value=records),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'projected-string-select-{choose}-{tag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'),
                    ('PREFS[1].TAG', 'conditional'), ('PREFS[2].TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_dynamic_select_narrows_string_label_and_preserves_possible_miss(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF choose THEN tag_label='RUN' ELSE tag_label='STOP' ENDIF "
                    'SELECT tag OF CASE(tag_label): '
                    "IF (tag='RUN') AND NOT UNINIT(bank[STR_LEN(tag_label)-2]) "
                    'THEN READ bank[STR_LEN(tag_label)-2](result) ELSE result=23 ENDIF '
                    "ELSE: IF tag='RUN' THEN result=possible_miss ELSE result=fallback ENDIF "
                    'ENDSELECT CLOSE FILE bank[1]',
            'VAR tag,tag_label:STRING[4] bank:ARRAY[1] OF FILE choose:BOOLEAN '
            'result,possible_miss,fallback:INTEGER',
        )
        examples = ((True, 'RUN', 41), (False, 'RUN', 73), (False, 'STOP', 23), (True, 'X', 17))
        for choose, tag, expected in examples:
            with self.subTest(choose=choose, tag=tag):
                variables = [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag),
                             dict(program='MAIN', path='POSSIBLE_MISS', type='INTEGER', value=73),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'computed-string-select-{choose}-{tag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'), ('POSSIBLE_MISS', 'conditional'),
                    ('TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_select_compares_editable_string_labels_against_known_selector(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "SELECT 'R'+'UN' OF CASE(short_tag): result=impossible "
                    'CASE(tag_label): READ bank[STR_LEN(tag_label)-2](result) '
                    'CASE(tag_label): result=impossible '
                    "CASE('RUN'): IF tag_label='RUN' THEN result=impossible ELSE result=fallback ENDIF "
                    'ENDSELECT CLOSE FILE bank[1]',
            'VAR short_tag:STRING[1] tag_label:STRING[4] bank:ARRAY[1] OF FILE '
            'result,fallback,impossible:INTEGER',
        )
        for label, expected in (('RUN', 41), ('STOP', 17), ('', 17)):
            with self.subTest(label=label):
                variables = [dict(program='MAIN', path='SHORT_TAG', type=['STRING', 1], value='R'),
                             dict(program='MAIN', path='TAG_LABEL', type=['STRING', 4], value=label),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'editable-case-label-{label}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('SHORT_TAG', 'required'), ('TAG_LABEL', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_select_checks_late_string_reference_even_after_literal_match(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') row_id=2 "
                    "SELECT 'RUN' OF CASE('RUN'): READ bank[1](result) "
                    'CASE(tags[row_id]): result=unexpected ENDSELECT',
            'VAR tags:ARRAY[1] OF STRING[4] bank:ARRAY[1] OF FILE row_id,result,unexpected:INTEGER',
        )
        context = dict(files={'payload': {'hex': '29000000'}},
                       variables=[dict(program='MAIN', path='TAGS', type=['ARRAY', 1, ['STRING', 4]], value=['RUN'])])
        prepared = self.create(main, discover=True, context=context)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'], report)
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('array index 2 outside 1..1', result['error']['message'].lower())

    def test_linked_select_matches_editable_string_selector_with_its_own_cell(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') row_id=1 "
                    'SELECT tags[1] OF CASE(tags[row_id]): READ bank[1](result) '
                    'ELSE: result=impossible ENDSELECT CLOSE FILE bank[1]',
            'VAR tags:ARRAY[1] OF STRING[4] bank:ARRAY[1] OF FILE row_id,result,impossible:INTEGER',
        )
        for tag in ('', 'STOP'):
            with self.subTest(tag=tag):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 1, ['STRING', 4]], value=[tag])]
                doc = self.folder / f'aliased-case-label-{tag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('TAGS[1]', 'required')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_select_keeps_independent_string_label_analysis_over_correlation_budget(self):
        choices = ' '.join(f"IF choices[{i}] THEN label_{i}='RUN' ELSE label_{i}='ALT' ENDIF"
                           for i in range(1, 6))
        cases = ' '.join(f'CASE(label_{i}): READ bank[STR_LEN(tag)-2](result) result=result+{i}'
                         for i in range(1, 6))
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    f'{choices} SELECT tag OF {cases} ELSE: result=fallback ENDSELECT '
                    'CLOSE FILE bank[1]',
            'VAR tag,label_1,label_2,label_3,label_4,label_5:STRING[4] choices:ARRAY[5] OF BOOLEAN '
            'bank:ARRAY[1] OF FILE result,fallback:INTEGER',
        )
        for tag, expected in (('RUN', 43), ('ALT', 42), ('X', 17)):
            with self.subTest(tag=tag):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                             dict(program='MAIN', path='CHOICES', type=['ARRAY', 5, ['BOOLEAN']],
                                  value=[False, True, False, False, True])]
                doc = self.folder / f'independent-string-cases-{tag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    *((f'CHOICES[{i}]', 'required') for i in range(1, 6)),
                    ('FALLBACK', 'conditional'), ('TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_select_reuses_editable_string_relation_in_both_arms(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') SELECT prefs.left_tag OF "
                    'CASE(prefs.right_tag): IF choose THEN offset=1 ELSE offset=2 ENDIF '
                    'IF prefs.right_tag<>prefs.left_tag THEN result=impossible '
                    'ELSE READ bank[1](result) result=result+offset ENDIF '
                    'CASE(prefs.right_tag): result=impossible '
                    'ELSE: IF prefs.right_tag=prefs.left_tag THEN result=impossible ELSE result=fallback ENDIF '
                    'ENDSELECT CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE left_tag:STRING[4] right_tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs:pref_t bank:ARRAY[1] OF FILE choose:BOOLEAN result,offset,fallback,impossible:INTEGER',
        )
        schema = ['STRUCTURE', 'PREF_T', [['LEFT_TAG', ['STRING', 4]], ['RIGHT_TAG', ['STRING', 4]]]]
        for left, right, choose, expected in (('RUN', 'RUN', True, 42), ('', '', False, 43), ('RUN', 'STOP', True, 17)):
            with self.subTest(left=left, right=right, choose=choose):
                variables = [dict(program='MAIN', path='PREFS', type=schema,
                                  value={'LEFT_TAG': left, 'RIGHT_TAG': right}),
                             dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'paired-string-select-{left}-{right}-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'conditional'), ('FALLBACK', 'conditional'),
                    ('PREFS.LEFT_TAG', 'required'), ('PREFS.RIGHT_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_forgets_relation_after_possible_aliased_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF prefs.left_tag=prefs.right_tag THEN '
                    'IF change_tag THEN replace_tag(prefs.right_tag,replacement) ENDIF '
                    'IF (prefs.right_tag<>prefs.left_tag) AND NOT UNINIT(bank[1]) THEN '
                    'READ bank[1](result) result=result+after_write ELSE result=unchanged ENDIF '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE left_tag:STRING[4] right_tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs:pref_t bank:ARRAY[1] OF FILE change_tag:BOOLEAN replacement:STRING[4] '
            'result,after_write,unchanged,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        schema = ['STRUCTURE', 'PREF_T', [['LEFT_TAG', ['STRING', 4]], ['RIGHT_TAG', ['STRING', 4]]]]
        cases = (('RUN', True, 'X', 42), ('RUN', False, 'X', 23), ('RUN', True, 'RUN', 23),
                 ('STOP', True, 'X', 17))
        for right, change, replacement, expected in cases:
            with self.subTest(right=right, change=change, replacement=replacement):
                variables = [dict(program='MAIN', path='PREFS', type=schema,
                                  value={'LEFT_TAG': 'RUN', 'RIGHT_TAG': right}),
                             dict(program='MAIN', path='CHANGE_TAG', type='BOOLEAN', value=change),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 4], value=replacement),
                             dict(program='MAIN', path='AFTER_WRITE', type='INTEGER', value=1),
                             dict(program='MAIN', path='UNCHANGED', type='INTEGER', value=23),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'paired-string-write-{right}-{change}-{replacement}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('AFTER_WRITE', 'conditional'), ('CHANGE_TAG', 'conditional'), ('FALLBACK', 'conditional'),
                    ('PREFS.LEFT_TAG', 'required'), ('PREFS.RIGHT_TAG', 'required'), ('REPLACEMENT', 'conditional'),
                    ('UNCHANGED', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_uses_transitive_value_in_copied_record(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (prefs[1].tag=prefs[2].tag) AND (prefs[2].tag=prefs[3].tag) "
                    "AND ((prefs[1].tag='RUN') OR (prefs[1].tag='ALT')) AND NOT UNINIT(bank[1]) THEN "
                    'snapshot=prefs[3] READ bank[STR_LEN(snapshot.tag)-2](result) ELSE result=fallback ENDIF '
                    'CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs:ARRAY[3] OF pref_t snapshot:pref_t bank:ARRAY[1] OF FILE result,fallback:INTEGER',
        )
        schema = ['ARRAY', 3, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        cases = ((('RUN', 'RUN', 'RUN'), 41), (('ALT', 'ALT', 'ALT'), 41),
                 (('RUN', 'RUN', 'STOP'), 17), (('STOP', 'STOP', 'STOP'), 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='MAIN', path='PREFS', type=schema, value=[{'TAG': tag} for tag in tags]),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('string-chain-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('PREFS[1].TAG', 'required'), ('PREFS[2].TAG', 'required'),
                    ('PREFS[3].TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_shares_capacity_and_exclusions_with_fixed_select(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (wide_tag=narrow_tag) AND (narrow_tag<>'X') THEN "
                    "SELECT wide_tag OF CASE('X','RUN'): result=impossible "
                    "CASE('Z'): READ bank[STR_LEN(wide_tag)](result) ELSE: result=fallback ENDSELECT "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR wide_tag:STRING[4] narrow_tag:STRING[1] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        for wide, narrow, expected in (('Z', 'Z', 41), ('X', 'X', 17), ('RUN', 'R', 17), ('', '', 17)):
            with self.subTest(wide=wide, narrow=narrow):
                variables = [dict(program='MAIN', path='WIDE_TAG', type=['STRING', 4], value=wide),
                             dict(program='MAIN', path='NARROW_TAG', type=['STRING', 1], value=narrow),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'string-pair-capacity-{wide}-{narrow}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('NARROW_TAG', 'required'), ('WIDE_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_does_not_infer_new_donor_value_after_alias_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF (tags[1]=tags[2]) AND (tags[1]='RUN') THEN "
                    "replace_tag(tags[1],'STOP') IF tags[2]='RUN' THEN READ bank[1](result) "
                    'result=result+adjustment ELSE result=fallback ENDIF ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[2] OF STRING[4] bank:ARRAY[1] OF FILE result,adjustment,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        for tags, expected in ((['RUN', 'RUN'], 42), (['RUN', 'STOP'], 17)):
            with self.subTest(tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 2, ['STRING', 4]], value=tags),
                             dict(program='MAIN', path='ADJUSTMENT', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('string-pair-alias-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('ADJUSTMENT', 'conditional'), ('FALLBACK', 'conditional'),
                    ('TAGS[1]', 'required'), ('TAGS[2]', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_uses_inequality_between_equal_groups(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (tags[1]=tags[2]) AND (tags[2]<>tags[3]) AND (tags[3]=tags[4]) THEN '
                    'SELECT tags[1] OF CASE(tags[4]): result=impossible '
                    'ELSE: IF tags[4]=tags[1] THEN result=impossible ELSE READ bank[1](result) ENDIF '
                    'ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[4] OF STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        cases = ((['RUN', 'RUN', 'STOP', 'STOP'], 41), (['X', 'X', 'X', 'X'], 17),
                 (['X', 'Z', 'Z', 'Z'], 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 4, ['STRING', 4]], value=tags),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('unequal-groups-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('TAGS[1]', 'required'), ('TAGS[2]', 'required'),
                    ('TAGS[3]', 'conditional'), ('TAGS[4]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_keeps_equality_possible_after_two_inequalities(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (tags[1]<>tags[2]) AND (tags[2]<>tags[3]) THEN '
                    'SELECT tags[1] OF CASE(tags[3]): READ bank[1](result) result=result+adjustment '
                    'ELSE: result=fallback ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[3] OF STRING[4] bank:ARRAY[1] OF FILE result,fallback,adjustment:INTEGER',
        )
        for tags, expected in ((['RUN', 'STOP', 'RUN'], 42), (['RUN', 'STOP', 'X'], 17)):
            with self.subTest(tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 3, ['STRING', 4]], value=tags),
                             dict(program='MAIN', path='ADJUSTMENT', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('independent-inequalities-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('ADJUSTMENT', 'conditional'), ('FALLBACK', 'conditional'), ('TAGS[1]', 'required'),
                    ('TAGS[2]', 'required'), ('TAGS[3]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_forgets_later_value_exclusion_after_alias_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF (tags[1]<>tags[2]) AND (tags[2]='STOP') THEN "
                    "replace_tag(tags[2],'RUN') SELECT tags[1] OF CASE('RUN'): READ bank[1](result) "
                    'result=result+adjustment ELSE: result=fallback ENDSELECT '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[2] OF STRING[4] bank:ARRAY[1] OF FILE result,adjustment,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        for tags, expected in ((['RUN', 'STOP'], 42), (['STOP', 'STOP'], 17)):
            with self.subTest(tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 2, ['STRING', 4]], value=tags),
                             dict(program='MAIN', path='ADJUSTMENT', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('inequality-alias-write-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('ADJUSTMENT', 'conditional'), ('FALLBACK', 'conditional'),
                    ('TAGS[1]', 'required'), ('TAGS[2]', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_merges_different_equality_proofs_and_capacities(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF choose THEN '
                    'IF (prefs.alpha=prefs.narrow_peer) AND (prefs.narrow_peer=prefs.omega) THEN '
                    "offset=1 ELSE prefs.alpha='X' prefs.omega='X' offset=2 ENDIF "
                    'ELSE '
                    'IF (prefs.alpha=prefs.wide_peer) AND (prefs.wide_peer=prefs.omega) THEN '
                    "offset=3 ELSE prefs.alpha='RUN' prefs.omega='RUN' offset=4 ENDIF ENDIF "
                    'SELECT prefs.alpha OF CASE(prefs.omega): '
                    "IF prefs.omega='HUGE' THEN result=impossible ELSE "
                    "IF prefs.omega='RUN' THEN READ bank[STR_LEN(prefs.alpha)-2](result) "
                    'result=result+offset+bonus ELSE result=fallback ENDIF ENDIF '
                    'ELSE: result=impossible ENDSELECT CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE alpha:STRING[4] narrow_peer:STRING[1] wide_peer:STRING[3] omega:STRING[4] '
            'ENDSTRUCTURE VAR prefs:pref_t bank:ARRAY[1] OF FILE choose:BOOLEAN '
            'offset,result,bonus,fallback,impossible:INTEGER',
        )
        schema = ['STRUCTURE', 'PREF_T', [['ALPHA', ['STRING', 4]], ['NARROW_PEER', ['STRING', 1]],
                                          ['WIDE_PEER', ['STRING', 3]], ['OMEGA', ['STRING', 4]]]]
        cases = ((True, ('X', 'X', 'RUN', 'X'), 17), (False, ('RUN', 'X', 'RUN', 'RUN'), 45),
                 (False, ('ALT', 'X', 'RUN', 'X'), 46))
        for choose, tags, expected in cases:
            with self.subTest(choose=choose, tags=tags):
                variables = [dict(program='MAIN', path='PREFS', type=schema,
                                  value=dict(zip(('ALPHA', 'NARROW_PEER', 'WIDE_PEER', 'OMEGA'), tags, strict=True))),
                             dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='BONUS', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('merged-equality-' + str(choose) + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('BONUS', 'conditional'), ('CHOOSE', 'required'), ('FALLBACK', 'conditional'),
                    ('PREFS.ALPHA', 'required'), ('PREFS.NARROW_PEER', 'conditional'),
                    ('PREFS.OMEGA', 'conditional'), ('PREFS.WIDE_PEER', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_drops_equality_when_predecessor_proves_inequality(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF choose THEN IF (tags[1]=tags[2]) AND (tags[2]=tags[3]) THEN offset=1 '
                    "ELSE tags[1]='RUN' tags[3]='RUN' offset=2 ENDIF "
                    "ELSE tags[1]='RUN' tags[3]='STOP' offset=3 ENDIF "
                    'SELECT tags[1] OF CASE(tags[3]): READ bank[1](result) result=result+offset '
                    'ELSE: result=fallback ENDSELECT CLOSE FILE bank[1]',
            'VAR tags:ARRAY[3] OF STRING[4] bank:ARRAY[1] OF FILE choose:BOOLEAN result,offset,fallback:INTEGER',
        )
        for choose, expected in ((True, 42), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 3, ['STRING', 4]],
                                  value=['RUN', 'RUN', 'RUN']),
                             dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'conflicting-equality-{choose}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'), ('TAGS[1]', 'conditional'),
                    ('TAGS[2]', 'conditional'), ('TAGS[3]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_guard_filters_labels_of_an_equal_field(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (prefs.left_tag=prefs.right_tag) AND ('M'<=prefs.left_tag) AND (prefs.left_tag<'P') THEN "
                    "SELECT prefs.right_tag OF CASE('L','P'): result=impossible "
                    "CASE('M','N'): READ bank[STR_LEN(prefs.right_tag)](result) "
                    'ELSE: result=fallback ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE left_tag:STRING[4] right_tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs:pref_t bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        schema = ['STRUCTURE', 'PREF_T', [['LEFT_TAG', ['STRING', 4]], ['RIGHT_TAG', ['STRING', 4]]]]
        cases = (('M', 'M', 41), ('N', 'N', 41), ('P', 'P', 17), ('MM', 'MM', 17), ('N', 'M', 17))
        for left, right, expected in cases:
            with self.subTest(left=left, right=right):
                variables = [dict(program='MAIN', path='PREFS', type=schema,
                                  value={'LEFT_TAG': left, 'RIGHT_TAG': right}),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'ordered-string-select-{left}-{right}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('PREFS.LEFT_TAG', 'required'), ('PREFS.RIGHT_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_guard_enumerates_short_interval_for_exhaustive_select(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF (tag>='AA') AND (tag<'CA') THEN "
                    "SELECT tag OF CASE('B'): READ bank[STR_LEN(tag)](result) "
                    "CASE('C'): result=23 ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]",
            'VAR tag:STRING[1] bank:ARRAY[1] OF FILE result,fallback:INTEGER',
        )
        for tag, expected in (('A', 17), ('B', 41), ('C', 23), ('D', 17), ('', 17)):
            with self.subTest(tag=tag):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 1], value=tag),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'short-string-interval-{tag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_guard_forgets_old_range_after_aliased_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF tag>'M' THEN "
                    "IF change_tag THEN replace_tag(tag,replacement) ENDIF "
                    "SELECT tag OF CASE('A'): READ bank[STR_LEN(tag)](result) result=result+adjustment "
                    'ELSE: result=fallback ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tag:STRING[4] bank:ARRAY[1] OF FILE change_tag:BOOLEAN replacement:STRING[4] '
            'result,adjustment,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        for tag, change, expected in (('N', True, 42), ('N', False, 17), ('A', True, 17)):
            with self.subTest(tag=tag, change=change):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag),
                             dict(program='MAIN', path='CHANGE_TAG', type='BOOLEAN', value=change),
                             dict(program='MAIN', path='ADJUSTMENT', type='INTEGER', value=1),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 4], value='A'),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'ordered-string-aliased-write-{tag}-{change}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('ADJUSTMENT', 'conditional'), ('CHANGE_TAG', 'conditional'),
                    ('FALLBACK', 'conditional'), ('REPLACEMENT', 'conditional'), ('TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_guard_correlates_a_finite_cell_with_the_result(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF choose THEN limit_tag='A' ELSE limit_tag='C' ENDIF "
                    "IF (limit_tag<tag) AND (tag<='C') AND NOT UNINIT(bank[1]) THEN "
                    "IF limit_tag<>'A' THEN result=impossible ELSE "
                    "SELECT tag OF CASE('B','C'): READ bank[STR_LEN(tag)](result) ENDSELECT ENDIF "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tag,limit_tag:STRING[1] bank:ARRAY[1] OF FILE choose:BOOLEAN result,fallback,impossible:INTEGER',
        )
        for choose, tag, expected in ((True, 'B', 41), (True, 'C', 41), (False, 'C', 17), (True, 'D', 17)):
            with self.subTest(choose=choose, tag=tag):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 1], value=tag),
                             dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'finite-ordered-cell-{choose}-{tag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'), ('TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_guard_filters_both_ranges_and_a_computed_case(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (left_tag>='M') AND (right_tag<='P') AND (left_tag<right_tag) THEN "
                    "IF right_tag='M' THEN result=impossible ELSE "
                    'SELECT left_tag OF CASE(right_tag): result=impossible ELSE: '
                    "SELECT left_tag OF CASE('P','Q'): result=impossible CASE('N'): READ bank[STR_LEN(left_tag)](result) "
                    'ELSE: result=fallback ENDSELECT ENDSELECT ENDIF ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag:STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        cases = (('N', 'P', 41), ('N', 'O', 41), ('P', 'P', 17), ('M', 'N', 17), ('L', 'P', 17))
        for left, right, expected in cases:
            with self.subTest(left=left, right=right):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'projected-ordered-pair-{left}-{right}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'), ('RIGHT_TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_guard_uses_disjoint_ranges_to_skip_an_arm(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF (left_tag<='A') AND (right_tag>='C') THEN "
                    'IF left_tag>right_tag THEN result=impossible ELSE READ bank[1](result) ENDIF '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag:STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        for left, right, expected in (('A', 'CAT', 41), ('AB', 'CAT', 17), ('A', 'B', 17)):
            with self.subTest(left=left, right=right):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'disjoint-ordered-pair-{left}-{right}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'), ('RIGHT_TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_joins_distinct_strict_and_nonstrict_proofs(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF choose THEN IF (tags[1]=tags[2]) AND (tags[2]<tags[4]) THEN offset=1 '
                    "ELSE tags[1]='A' tags[4]='B' offset=2 ENDIF "
                    'ELSE IF (tags[1]=tags[3]) AND (tags[3]<=tags[4]) THEN offset=3 '
                    "ELSE tags[1]='A' tags[4]='A' offset=4 ENDIF ENDIF "
                    'IF tags[1]>tags[4] THEN result=impossible ELSE '
                    'SELECT tags[1] OF CASE(tags[4]): result=equal_value+offset '
                    'ELSE: READ bank[1](result) result=result+offset ENDSELECT ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[4] OF STRING[4] bank:ARRAY[1] OF FILE choose:BOOLEAN '
            'result,offset,equal_value,impossible:INTEGER',
        )
        cases = ((True, ['RUN', 'RUN', '', 'STOP'], 42), (False, ['RUN', '', 'RUN', 'RUN'], 20),
                 (False, ['STOP', '', 'STOP', 'RUN'], 21), (False, ['A', '', 'A', 'Z'], 44))
        for choose, tags, expected in cases:
            with self.subTest(choose=choose, tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 4, ['STRING', 4]], value=tags),
                             dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='EQUAL_VALUE', type='INTEGER', value=17)]
                doc = self.folder / f'joined-order-{choose}-{"-".join(tags)}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('EQUAL_VALUE', 'conditional'), ('TAGS[1]', 'required'),
                    ('TAGS[2]', 'conditional'), ('TAGS[3]', 'conditional'), ('TAGS[4]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_derives_equality_from_opposite_inclusive_checks(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (left_tag<=right_tag) AND (right_tag<=left_tag) THEN '
                    'SELECT left_tag OF CASE(right_tag): READ bank[1](result) '
                    'ELSE: result=impossible ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag:STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        for left, right, expected in (('RUN', 'RUN', 41), ('RUN', 'STOP', 17), ('STOP', 'RUN', 17)):
            with self.subTest(left=left, right=right):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'opposite-inclusive-order-{left}-{right}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'), ('RIGHT_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_cycle_shares_capacity_and_exclusions(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (left_tag<=bridge_tag) AND (bridge_tag<=right_tag) AND (right_tag<=left_tag) '
                    "AND (bridge_tag<>'X') THEN "
                    "SELECT right_tag OF CASE('X','AA'): result=impossible "
                    "CASE('Z'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag:STRING[4] bridge_tag:STRING[1] '
            'bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        for left, bridge, right, expected in (
            ('Z', 'Z', 'Z', 41), ('X', 'X', 'X', 17), ('A', 'A', 'AA', 17), ('', '', '', 17),
        ):
            with self.subTest(left=left, bridge=bridge, right=right):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='BRIDGE_TAG', type=['STRING', 1], value=bridge),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'order-cycle-{left}-{bridge}-{right}.run.json'
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']},
                                 {'LEFT_TAG', 'BRIDGE_TAG', 'RIGHT_TAG', 'FALLBACK'})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_one_way_chain_does_not_share_capacity_or_exclusions(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (left_tag<=bridge_tag) AND (bridge_tag<=right_tag) AND (bridge_tag<>'X') THEN "
                    "SELECT right_tag OF CASE('AA','X'): READ bank[1](result) result=result+bonus "
                    'ELSE: result=fallback ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag:STRING[4] bridge_tag:STRING[1] '
            'bank:ARRAY[1] OF FILE result,fallback,bonus:INTEGER',
        )
        for right, expected in (('AA', 42), ('X', 42), ('A', 17)):
            with self.subTest(right=right):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value='A'),
                             dict(program='MAIN', path='BRIDGE_TAG', type=['STRING', 1], value='A'),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                             dict(program='MAIN', path='BONUS', type='INTEGER', value=1)]
                doc = self.folder / f'one-way-order-{right}.run.json'
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']},
                                 {'LEFT_TAG', 'BRIDGE_TAG', 'RIGHT_TAG', 'FALLBACK', 'BONUS'})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_routine_return_retains_caller_equality(self):
        signature = 'ROUTINE accepts(seed:STRING[1]; left_tag,right_tag:STRING[4]):BOOLEAN'
        implementation = (
            signature + ' VAR local_tag:STRING[1] BEGIN local_tag=seed '
            "IF (left_tag=local_tag) AND (local_tag=right_tag) AND (local_tag<>'X') "
            'THEN RETURN TRUE ELSE RETURN FALSE ENDIF END accepts'
        )
        body = (
            "OPEN FILE bank[1]('RB','payload') IF accepts(seed,left_tag,right_tag) THEN "
            "SELECT right_tag OF CASE('X','AA'): result=impossible "
            "CASE('Z'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT "
            'ELSE result=fallback ENDIF CLOSE FILE bank[1] result=result+1'
        )
        declarations = ('VAR seed:STRING[1] left_tag,right_tag:STRING[4] '
                        'bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER')
        library = self.module('LIB', declarations='', routines=implementation)
        for linked in (False, True):
            main = self.module('MAIN', body, declarations, signature + ' FROM LIB' if linked else implementation)
            modules = [main, library] if linked else [main]
            for seed, left, right, expected in (('Z', 'Z', 'Z', 42), ('X', 'X', 'X', 18), ('A', 'A', 'AA', 18)):
                with self.subTest(linked=linked, seed=seed, left=left, right=right):
                    variables = [dict(program='MAIN', path='SEED', type=['STRING', 1], value=seed),
                                 dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                                 dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                                 dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                    doc = self.folder / f'predicate-{linked}-{seed}-{left}-{right}.run.json'
                    saved = create_project_document(
                        modules, doc, entry='MAIN', discover=True,
                        context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                    )
                    report = saved['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({(row['program'], row['path']) for row in report['inputs']},
                                     {('MAIN', name) for name in ('FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED')})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_routine_assignment_and_select_keep_return_facts(self):
        signature = 'ROUTINE accepts(seed:STRING[1]; left_tag,right_tag:STRING[4]; slot:INTEGER):BOOLEAN'
        implementation = (
            signature + ' VAR local_tag:STRING[1] BEGIN local_tag=seed slot=2 '
            "IF (left_tag=local_tag) AND (local_tag=right_tag) AND (local_tag<>'X') "
            'THEN RETURN TRUE ELSE RETURN FALSE ENDIF END accepts'
        )
        open_bank = "OPEN FILE bank[1]('RB','payload') slot=1 "
        read_branch = (
            "SELECT right_tag OF CASE('X','AA'): result=impossible "
            "CASE('Z'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT "
        )
        declarations = ('VAR seed:STRING[1] left_tag,right_tag:STRING[4] flags:ARRAY[2] OF BOOLEAN slot:INTEGER '
                        'bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER')
        library = self.module('LIB', declarations='', routines=implementation)
        for selected in (False, True):
            if selected:
                selection = ('SELECT accepts(seed,left_tag,right_tag,slot) OF CASE(TRUE): ' + read_branch
                             + 'CASE(FALSE): result=fallback ENDSELECT ')
                routines = implementation
            else:
                selection = ('flags[slot]=accepts(seed,left_tag,right_tag,slot) IF flags[2] THEN ' + read_branch
                             + 'ELSE result=fallback ENDIF ')
                routines = signature + ' FROM LIB'
            main = self.module('MAIN', open_bank + selection + 'CLOSE FILE bank[1] result=result+1',
                               declarations, routines)
            modules = [main] if selected else [main, library]
            for seed, left, right, expected in (('Z', 'Z', 'Z', 42), ('X', 'X', 'X', 18), ('A', 'A', 'AA', 18)):
                with self.subTest(selected=selected, seed=seed, left=left, right=right):
                    variables = [dict(program='MAIN', path='SEED', type=['STRING', 1], value=seed),
                                 dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                                 dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                                 dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                    doc = self.folder / f'stored-predicate-{selected}-{seed}-{left}-{right}.run.json'
                    report = create_project_document(
                        modules, doc, entry='MAIN', discover=True,
                        context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']},
                                     {'FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)
                    if not selected:
                        self.assertIs(result['programs']['MAIN']['values']['FLAGS'][1], expected == 42)

    def test_linked_string_routine_early_and_expression_returns(self):
        signature = 'ROUTINE accepts(seed:STRING[1]; left_tag,right_tag:STRING[4]):BOOLEAN'
        prefix = signature + ' VAR local_tag:STRING[1] BEGIN local_tag=seed '
        early = ("IF left_tag<>local_tag THEN RETURN FALSE ENDIF "
                 "IF local_tag<>right_tag THEN RETURN FALSE ENDIF RETURN local_tag<>'X' ")
        nested = ('IF left_tag=local_tag THEN '
                  "IF local_tag=right_tag THEN RETURN local_tag<>'X' ENDIF ENDIF RETURN FALSE ")
        expression = "RETURN (left_tag=local_tag) AND (local_tag=right_tag) AND (local_tag<>'X') "
        declarations = ('VAR seed:STRING[1] left_tag,right_tag:STRING[4] accepted:BOOLEAN '
                        'bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER')
        action = ("SELECT right_tag OF CASE('AA','X'): result=impossible "
                  "CASE('Z'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT ")
        library = self.module('LIB', declarations='', routines=prefix + nested + 'END accepts')
        variants = (
            ('early', prefix + early + 'END accepts', 'accepted=accepts(seed,left_tag,right_tag) IF accepted THEN '
             + action + 'ELSE result=fallback ENDIF ', []),
            ('nested', signature + ' FROM LIB', 'IF accepts(seed,left_tag,right_tag) THEN '
             + action + 'ELSE result=fallback ENDIF ', [library]),
            ('expression', prefix + expression + 'END accepts', 'SELECT accepts(seed,left_tag,right_tag) OF '
             'CASE(TRUE): ' + action + 'CASE(FALSE): result=fallback ENDSELECT ', []),
        )
        cases = (('Z', 'Z', 'Z', 41), ('X', 'X', 'X', 17), ('A', 'A', 'AA', 17), ('Z', 'A', 'Z', 17))
        for kind, routine, dispatch, linked in variants:
            body = "OPEN FILE bank[1]('RB','payload') " + dispatch + 'CLOSE FILE bank[1]'
            main = self.module('MAIN', body, declarations, routine)
            for seed, left, right, expected in cases:
                with self.subTest(kind=kind, seed=seed, left=left, right=right):
                    variables = [dict(program='MAIN', path='SEED', type=['STRING', 1], value=seed),
                                 dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                                 dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                                 dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                    doc = self.folder / f'{kind}-{seed}-{left}-{right}.run.json'
                    report = create_project_document(
                        [main, *linked], doc, entry='MAIN', discover=True,
                        context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']},
                                     {'FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_routine_wrappers_preserve_short_circuit_returns(self):
        declarations = ('VAR seed:STRING[1] left_tag,right_tag:STRING[4] switch:BOOLEAN accepted:BOOLEAN '
                        'bank:ARRAY[1] OF FILE result,fallback,impossible,visits:INTEGER')
        parameters = '(seed:STRING[1]; left_tag,right_tag:STRING[4]'
        routines = (
            'ROUTINE matches' + parameters + '):BOOLEAN VAR local_tag:STRING[1] BEGIN local_tag=seed '
            "RETURN (left_tag=local_tag) AND (local_tag=right_tag) AND (local_tag<>'X') END matches "
            'ROUTINE test_switch(setting:BOOLEAN; calls:INTEGER):BOOLEAN '
            'BEGIN calls=calls+1 RETURN setting END test_switch '
            'ROUTINE forward' + parameters + '):BOOLEAN BEGIN RETURN (matches(seed,left_tag,right_tag)) END forward '
        )
        for inverse in (False, True):
            predicate = 'NOT forward(seed,left_tag,right_tag) OR' if inverse else 'forward(seed,left_tag,right_tag) AND'
            wrappers = (routines + 'ROUTINE choose_payload' + parameters + '; setting:BOOLEAN; calls:INTEGER):BOOLEAN '
                        'BEGIN RETURN ' + predicate + ' test_switch(setting,calls) END choose_payload')
            test = 'NOT accepted' if inverse else 'accepted'
            body = ("OPEN FILE bank[1]('RB','payload') visits=0 "
                    'accepted=choose_payload(seed,left_tag,right_tag,switch,visits) IF ' + test + ' THEN '
                    "SELECT right_tag OF CASE('X','AA'): result=impossible "
                    "CASE('Z'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]')
            main = self.module('MAIN', body, declarations, wrappers)
            cases = (('Z', 'Z', 'Z', True), ('Z', 'Z', 'Z', False), ('X', 'X', 'X', True), ('A', 'A', 'AA', False))
            for seed, left, right, setting in cases:
                with self.subTest(inverse=inverse, seed=seed, left=left, right=right, setting=setting):
                    variables = [dict(program='MAIN', path='SEED', type=['STRING', 1], value=seed),
                                 dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                                 dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                                 dict(program='MAIN', path='SWITCH', type='BOOLEAN', value=setting),
                                 dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                    doc = self.folder / f'wrapped-{inverse}-{seed}-{left}-{right}-{setting}.run.json'
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True,
                        context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']},
                                     {'FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED', 'SWITCH'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual(values['VISITS'], int(seed == 'Z'))
                    self.assertEqual(values['RESULT'], 41 if seed == 'Z' and setting != inverse else 17)

    def test_linked_string_routine_calls_in_caller_short_circuit_expressions(self):
        declarations = ('VAR seed:STRING[1] left_tag,right_tag:STRING[4] enabled:BOOLEAN '
                        'bank:ARRAY[1] OF FILE result,fallback,impossible,matches_calls,gate_calls:INTEGER')
        routines = (
            'ROUTINE matches(seed:STRING[1]; left_tag,right_tag:STRING[4]; calls:INTEGER):BOOLEAN '
            'VAR local_tag:STRING[1] BEGIN calls=calls+1 local_tag=seed '
            "RETURN (left_tag=local_tag) AND (local_tag=right_tag) AND (local_tag<>'X') END matches "
            'ROUTINE gate(flag_value:BOOLEAN; calls:INTEGER):BOOLEAN '
            'BEGIN calls=calls+1 RETURN flag_value END gate'
        )
        call = 'matches(seed,left_tag,right_tag,matches_calls)'
        variants = (
            ('left-flag', 'enabled AND ' + call),
            ('right-flag', call + ' AND enabled'),
            ('paired', call + ' AND gate(enabled,gate_calls)'),
        )
        cases = (('Z', 'Z', 'Z', True), ('Z', 'Z', 'Z', False), ('X', 'X', 'X', True), ('A', 'A', 'AA', False))
        for kind, condition in variants:
            body = ("OPEN FILE bank[1]('RB','payload') matches_calls=0 gate_calls=0 "
                    'IF (' + condition + ') THEN '
                    "SELECT right_tag OF CASE('X','AA'): result=impossible "
                    "CASE('Z'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]')
            main = self.module('MAIN', body, declarations, routines)
            for seed, left, right, enabled in cases:
                with self.subTest(kind=kind, seed=seed, left=left, right=right, enabled=enabled):
                    variables = [dict(program='MAIN', path='SEED', type=['STRING', 1], value=seed),
                                 dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                                 dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                                 dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled),
                                 dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                    doc = self.folder / f'caller-{kind}-{seed}-{left}-{right}-{enabled}.run.json'
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True,
                        context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']},
                                     {'ENABLED', 'FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual(values['MATCHES_CALLS'], int(kind != 'left-flag' or enabled))
                    self.assertEqual(values['GATE_CALLS'], int(kind == 'paired' and seed == 'Z'))
                    self.assertEqual(values['RESULT'], 41 if seed == 'Z' and enabled else 17)

    def test_linked_string_routine_results_as_arguments_keep_call_order_and_facts(self):
        declarations = ('VAR seed:STRING[1] left_tag,right_tag:STRING[4] enabled:BOOLEAN '
                        'bank:ARRAY[1] OF FILE result,fallback,impossible,call_order:INTEGER')
        payload = (
            "SELECT right_tag OF CASE('X','AA'): result=impossible "
            "CASE('Z'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT "
        )
        routines = (
            'ROUTINE matches(seed:STRING[1]; left_tag,right_tag:STRING[4]; sequence:INTEGER):BOOLEAN '
            'VAR local_tag:STRING[1] BEGIN sequence=sequence*10+2 local_tag=seed '
            "RETURN (left_tag=local_tag) AND (local_tag=right_tag) AND (local_tag<>'X') END matches "
            'ROUTINE step_call(sequence:INTEGER; digit:INTEGER):INTEGER '
            'BEGIN sequence=sequence*10+digit RETURN sequence END step_call '
            'ROUTINE copied_flag(flag_value:BOOLEAN; sequence:INTEGER):BOOLEAN '
            'BEGIN sequence=sequence*10+3 RETURN flag_value END copied_flag '
            'ROUTINE both(first_flag,second_flag:BOOLEAN):BOOLEAN '
            'BEGIN RETURN first_flag AND second_flag END both '
            'ROUTINE load_payload(before_code:INTEGER; flag_value:BOOLEAN; after_code:INTEGER) '
            'BEGIN IF flag_value AND (before_code=1) AND (after_code=123) THEN ' + payload
            + 'ELSE result=fallback ENDIF END load_payload'
        )
        call = 'matches(seed,left_tag,right_tag,call_order)'
        variants = (
            ('procedure', 'load_payload(step_call(call_order,1),' + call + ',step_call(call_order,3)) '),
            ('function', 'IF both(' + call + ',copied_flag(enabled,call_order)) THEN ' + payload
             + 'ELSE result=fallback ENDIF '),
        )
        cases = (('Z', 'Z', 'Z', True), ('Z', 'Z', 'Z', False), ('X', 'X', 'X', True), ('A', 'A', 'AA', False))
        for kind, dispatch in variants:
            main = self.module('MAIN', "OPEN FILE bank[1]('RB','payload') call_order=0 " + dispatch + 'CLOSE FILE bank[1]',
                               declarations, routines)
            for seed, left, right, enabled in cases:
                with self.subTest(kind=kind, seed=seed, left=left, right=right, enabled=enabled):
                    variables = [dict(program='MAIN', path='SEED', type=['STRING', 1], value=seed),
                                 dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                                 dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                                 dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled),
                                 dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                    doc = self.folder / f'argument-{kind}-{seed}-{left}-{right}-{enabled}.run.json'
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True,
                        context=dict(files={'payload': {'hex': '29000000'}}, variables=variables),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    inputs = {'FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED'}
                    if kind == 'function':
                        inputs.add('ENABLED')
                    self.assertEqual({row['path'] for row in report['inputs']}, inputs)
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual(values['CALL_ORDER'], 123 if kind == 'procedure' else 23)
                    self.assertEqual(values['RESULT'], 41 if seed == 'Z' and (enabled or kind == 'procedure') else 17)

    def test_linked_file_indexes_use_predicate_arguments_for_read_and_uninit(self):
        declarations = 'VAR tag:STRING[4] bank:ARRAY[2] OF FILE visits,result:INTEGER'
        routines = (
            "ROUTINE matches(value:STRING[4]):BOOLEAN BEGIN RETURN value='A' END matches "
            'ROUTINE slot_for(flag_value:BOOLEAN; count:INTEGER):INTEGER '
            'BEGIN count=count+1 IF flag_value THEN RETURN 1 ELSE RETURN 2 ENDIF END slot_for'
        )
        selector = 'bank[slot_for(matches(tag),visits)]'
        variants = (
            ('read', "OPEN FILE bank[2]('RB','other') READ " + selector + '(result) CLOSE FILE bank[2]', 73),
            ('uninit', 'IF NOT UNINIT(' + selector + ') THEN READ bank[1](result) ELSE result=17 ENDIF', 17),
        )
        for kind, action, fallback in variants:
            main = self.module('MAIN', "visits=0 OPEN FILE bank[1]('RB','payload') " + action + ' CLOSE FILE bank[1]',
                               declarations, routines)
            for tag, expected in (('A', 41), ('Z', fallback)):
                with self.subTest(kind=kind, tag=tag):
                    variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)]
                    doc = self.folder / f'file-routine-{kind}-{tag}.run.json'
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True,
                        context=dict(files={'payload': {'hex': '29000000'}, 'other': {'hex': '49000000'}},
                                     variables=variables),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual(values['RESULT'], expected)
                    self.assertEqual(values['VISITS'], 1)

    def test_linked_file_indexes_keep_multidimensional_order_before_write(self):
        declarations = 'VAR row_tag,col_tag:STRING[4] bank:ARRAY[2,2] OF FILE visits,row_no,col_no:INTEGER'
        routine = (
            'ROUTINE offset_for(tag:STRING[4]; digit:INTEGER):INTEGER '
            "BEGIN visits=visits*10+digit IF tag='A' THEN RETURN 0 ELSE RETURN 1 ENDIF END offset_for"
        )
        selector = 'bank[1+offset_for(row_tag,1),1+offset_for(col_tag,2)]'
        cells = (('A', 'A', 'aa', 'bank[1,1]'), ('A', 'B', 'ab', 'bank[1,2]'),
                 ('B', 'A', 'ba', 'bank[2,1]'), ('B', 'B', 'bb', 'bank[2,2]'))
        fixed_open = ' '.join(f"OPEN FILE {address}('WB','{name}')" for _, _, name, address in cells)
        fixed_close = ' '.join(f'CLOSE FILE {address}' for _, _, _, address in cells)
        variants = (
            ('open', f"OPEN FILE {selector}('WB','out') "
             "IF row_tag='A' THEN row_no=1 ELSE row_no=2 ENDIF "
             "IF col_tag='A' THEN col_no=1 ELSE col_no=2 ENDIF "
             'WRITE bank[row_no,col_no](41) CLOSE FILE bank[row_no,col_no]'),
            ('write', f'{fixed_open} WRITE {selector}(41) {fixed_close}'),
            ('recomputed', f"OPEN FILE {selector}('WB','out') "
             'WRITE bank[1+offset_for(row_tag,3),1+offset_for(col_tag,4)](41) '
             'CLOSE FILE bank[1+offset_for(row_tag,5),1+offset_for(col_tag,6)]'),
        )
        for kind, body in variants:
            main = self.module('MAIN', 'visits=0 ' + body, declarations, routine)
            for row, col, filename, _ in cells:
                with self.subTest(kind=kind, row=row, col=col):
                    variables = [dict(program='MAIN', path=name, type=['STRING', 4], value=value)
                                 for name, value in (('ROW_TAG', row), ('COL_TAG', col))]
                    doc = self.folder / f'file-index-{kind}-{row}-{col}.run.json'
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True,
                        context=dict(variables=variables, files={'out': {'hex': ''}}),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({entry['path'] for entry in report['inputs']}, {'ROW_TAG', 'COL_TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    visits = 123456 if kind == 'recomputed' else 12
                    self.assertEqual(result['programs']['MAIN']['values']['VISITS'], visits)
                    files = result['context']['files']
                    if kind != 'write':
                        self.assertEqual(files['out']['hex'], '29000000')
                    else:
                        self.assertEqual(files, {name: {'hex': '29000000' if name == filename else ''}
                                                 for name in ('out', 'aa', 'ab', 'ba', 'bb')})

    def test_linked_file_indexes_recompute_a_pinned_routine_for_each_operation(self):
        declaration = 'ROUTINE slot_for(value:STRING[4]; count:INTEGER):INTEGER'
        library = self.module(
            'LIB', routines=declaration + " BEGIN count=count+1 IF value='A' THEN RETURN 1 ELSE RETURN 2 ENDIF END slot_for",
        )
        receiver = 'bank[slot_for(tag,visits)]'
        main = self.module(
            'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            'VAR tag:STRING[4] bank:ARRAY[2] OF FILE result,visits:INTEGER',
            declaration + ' FROM LIB',
        )
        for tag in ('A', 'Z'):
            with self.subTest(tag=tag):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)]
                doc = self.folder / f'linked-recomputed-{tag}.run.json'
                report = create_project_document(
                    [main, library], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '29000000'}}),
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['RESULT'], 41)
                self.assertEqual(values['VISITS'], 3)

    def test_linked_file_queries_keep_recomputed_descriptor_and_cursor_in_a_routine(self):
        declarations = ('VAR tag:STRING[4] bank:ARRAY[2] OF FILE visits,result,remaining,position_after,status:INTEGER '
                        'ready:BOOLEAN')
        slot = ("ROUTINE slot_for(value:STRING[4]; count:INTEGER):INTEGER BEGIN count=count+1 "
                "IF value='A' THEN RETURN 1 ELSE RETURN 2 ENDIF END slot_for ")
        receiver = 'bank[slot_for(tag,visits)]'
        operations = (
            f"visits=0 OPEN FILE {receiver}('RB','payload') result=17 ready=NOT UNINIT({receiver}) "
            f'IF ready AND (BYTES_LEFT({receiver})>=4) THEN READ {receiver}(result) ENDIF '
            f'remaining=BYTES_LEFT({receiver}) position_after=GET_FILE_POS({receiver}) '
            f'status=IO_STATUS({receiver}) CLOSE FILE {receiver}'
        )
        signature = ('ROUTINE read_progress(bank:ARRAY[2] OF FILE; tag:STRING[4]; '
                     'visits,result,remaining,position_after,status:INTEGER; ready:BOOLEAN)')
        library = self.module('LIB', routines=slot + signature + ' BEGIN ' + operations + ' END read_progress')
        for external in (False, True):
            if external:
                main = self.module(
                    'MAIN', 'read_progress(bank,tag,visits,result,remaining,position_after,status,ready)',
                    declarations, signature + ' FROM LIB',
                )
                modules = [main, library]
            else:
                main = self.module('MAIN', operations, declarations, slot)
                modules = [main]
            for tag in ('A', 'Z'):
                with self.subTest(external=external, tag=tag):
                    doc = self.folder / f'query-progress-{external}-{tag}.run.json'
                    variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)]
                    report = create_project_document(
                        modules, doc, entry='MAIN', discover=True,
                        context=dict(variables=variables, files={'payload': {'hex': '2900000049000000'}}),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    for key, value in dict(RESULT=41, VISITS=8, REMAINING=4, POSITION_AFTER=4, STATUS=0, READY=True).items():
                        self.assertEqual(values[key], value, key)

    def test_linked_file_cursor_procedures_recompute_receiver(self):
        signature = 'ROUTINE slot_for(value:STRING[4]; count:INTEGER):INTEGER'
        slot = (signature + " BEGIN count=count+1 "
                "IF value='A' THEN RETURN 1 ELSE RETURN 2 ENDIF END slot_for")
        receiver = 'bank[slot_for(tag,visits)]'
        declarations = ('VAR tag:STRING[4] bank:ARRAY[2] OF FILE result,visits,seek_status,ahead,'
                        'ahead_status,bad_status,position_after,io_code:INTEGER')
        cursor = (
            f"visits=0 OPEN FILE {receiver}('RB','payload') "
            f'SET_FILE_POS({receiver},4,seek_status) BYTES_AHEAD({receiver},ahead,ahead_status) '
            f'SET_FILE_POS({receiver},99,bad_status) position_after=GET_FILE_POS({receiver}) '
            f'READ {receiver}(result) CLR_IO_STAT({receiver}) io_code=IO_STATUS({receiver}) '
            f'CLOSE FILE {receiver}'
        )
        attributes = (
            f"visits=0 SET_FILE_ATR({receiver},ATR_REVERSE) OPEN FILE {receiver}('RB','reversed') "
            f'READ {receiver}(result) CLOSE FILE {receiver}'
        )
        library = self.module('LIB', routines=slot)
        for label, source, expected in (
            ('cursor', cursor, dict(RESULT=73, VISITS=9, SEEK_STATUS=0, AHEAD=4,
                                    AHEAD_STATUS=0, BAD_STATUS=2, POSITION_AFTER=4, IO_CODE=0)),
            ('attribute', attributes, dict(RESULT=41, VISITS=4)),
        ):
            main = self.module('MAIN', source, declarations, signature + ' FROM LIB')
            for tag in ('A', 'Z'):
                with self.subTest(label=label, tag=tag):
                    doc = self.folder / f'file-procedures-{label}-{tag}.run.json'
                    variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)]
                    files = {'payload': {'hex': '2900000049000000'}, 'reversed': {'hex': '00000029'}}
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=dict(variables=variables, files=files),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_uses_borrowed_file_services(self):
        signature = 'ROUTINE slot_for(early:BOOLEAN; watched:ARRAY[*] OF FILE; visits:INTEGER):INTEGER'
        pick = 'ROUTINE pick(early:BOOLEAN):INTEGER BEGIN IF early THEN RETURN 1 ENDIF RETURN 2 END pick '
        receiver = 'bank[slot_for(early,watch[1],visits)]'
        main = self.module(
            'MAIN', "OPEN FILE watch[1,1]('WB','probe-a') WRITE watch[1,1](1,2) CLOSE FILE watch[1,1] "
                    "OPEN FILE watch[1,2]('WB','probe-z') WRITE watch[1,2](3,4) CLOSE FILE watch[1,2] "
                    "OPEN FILE watch[1,1]('RB','probe-a') OPEN FILE watch[1,2]('RB','probe-z') "
                    "OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    f'SET_FILE_POS(watch[1,2],4,s) visits=0 SET_FILE_POS({receiver},4,s) '
                    f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) '
                    'CLOSE FILE bank[1] CLOSE FILE bank[2] CLOSE FILE watch[1,1] CLOSE FILE watch[1,2]',
            'VAR early:BOOLEAN watch:ARRAY[1,3] OF FILE bank:ARRAY[2] OF FILE visits,s,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        cases = (
            ('cursor-query', pick, '',
             'IF IO_STATUS(watched[pick(early)])<>0 THEN RETURN 0 ENDIF '
             'RETURN GET_FILE_POS(watched[pick(early)+0]) DIV 4+1'),
            ('available-bytes', pick, 'VAR slot,n,s:INTEGER',
             'slot=pick(early) BYTES_AHEAD(watched[slot],n,s) '
             'IF s<>0 THEN RETURN 0 ENDIF IF n<>BYTES_LEFT(watched[slot]) THEN RETURN 0 ENDIF RETURN (8-n) DIV 4+1'),
            ('recomputed-bytes', pick, 'VAR n,s:INTEGER',
             'BYTES_AHEAD(watched[pick(early)],n,s) '
             'IF (s<>0) OR (n<>BYTES_LEFT(watched[pick(early)])) THEN RETURN 0 ENDIF RETURN (8-n) DIV 4+1'),
            ('initialization', pick, '',
             'IF ARRAY_LEN(watched)<>3 THEN RETURN 0 ENDIF IF UNINIT(watched[pick(early)+1]) THEN RETURN 2 ENDIF RETURN 1'),
            ('forwarded-capture', pick + ' ROUTINE probe_cursor(h:FILE; unused:INTEGER):INTEGER '
             'BEGIN RETURN GET_FILE_POS(h) END probe_cursor '
             'ROUTINE retarget(slot:INTEGER):INTEGER BEGIN slot=3 RETURN 0 END retarget',
             'VAR slot,n:INTEGER',
             'slot=pick(early) n=probe_cursor(watched[slot],retarget(slot)) IF slot<>3 THEN RETURN 0 ENDIF RETURN n DIV 4+1'),
            ('cursor-services', pick + ' ROUTINE requested(slot:INTEGER):INTEGER '
             'BEGIN IF slot=1 THEN RETURN 4 ENDIF RETURN -1 END requested',
             'VAR slot,s:INTEGER',
             'slot=pick(early) SET_FILE_POS(watched[slot],requested(slot),s) IF s<>0 THEN RETURN 0 ENDIF '
             'SET_FILE_POS(watched[slot],99,s) IF s<>2 THEN RETURN 0 ENDIF '
             'CLR_IO_STAT(watched[slot]) '
             'IF (GET_FILE_POS(watched[slot])<>4*slot) OR (IO_STATUS(watched[slot])<>0) THEN RETURN 0 ENDIF RETURN slot'),
        )
        for case, helpers, locals_, body in cases:
            library = self.module(
                'LIB', routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for early, expected in ((True, 73), (False, 97)):
                with self.subTest(case=case, early=early):
                    doc = self.folder / f'file-selector-services-{case}-{early}.run.json'
                    files = {'data-a': {'hex': '2900000049000000'}, 'data-z': {'hex': '5300000061000000'}}
                    variables = [] if case == 'recomputed-bytes' else [
                        dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early),
                    ]
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=dict(files=files, variables=variables),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [(row['code'], row['location']['column'])
                                                        for row in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('EARLY', 'required')])
                    if case == 'recomputed-bytes':
                        runner.save_input_value(doc, ('variable', 'MAIN', 'EARLY'), 'BOOLEAN', json.dumps(early),
                                                expected=doc.read_bytes())
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['VISITS'], values['POSITION_AFTER'], values['RESULT']), (3, 4, expected))

    def test_linked_file_index_sets_attribute_before_open(self):
        signature = 'ROUTINE configure(handles:ARRAY[*] OF FILE; early:BOOLEAN; slot_id:INTEGER):INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[configure(bank,early,slot)]('RB','payload') "
                    'READ bank[slot](result) CLOSE FILE bank[slot]',
            'VAR bank:ARRAY[2] OF FILE early:BOOLEAN slot,result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' BEGIN slot_id=1 IF NOT early THEN slot_id=2 ENDIF '
                                        'SET_FILE_ATR(handles[slot_id],ATR_REVERSE) RETURN slot_id END configure',
        )
        for early, slot in ((True, 1), (False, 2)):
            with self.subTest(early=early):
                target = self.folder / f'file-selector-attribute-{early}.run.json'
                doc = create_project_document(
                    [main, library], target, entry='MAIN', discover=True, context=dict(
                        files={'payload': {'hex': '00000029'}},
                        variables=[dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early)],
                    ),
                )
                report = doc['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('EARLY', 'required')])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['RESULT']), (slot, 41))

    def test_linked_file_index_leaves_closed_cursor_query_partial(self):
        signature = 'ROUTINE slot_for(probe:FILE):INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for(probe)]('RB','payload') CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE probe:FILE', signature + ' FROM LIB',
        )
        library = self.module('LIB', routines=signature + ' BEGIN RETURN GET_FILE_POS(probe)+1 END slot_for')
        doc = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('not open', result['error']['message'].lower())

    def test_linked_file_index_transfers_through_memory_files(self):
        signature = 'ROUTINE slot_for(early:BOOLEAN; probe:FILE; visits:INTEGER):INTEGER'
        pick = 'ROUTINE pick(early:BOOLEAN):INTEGER BEGIN IF early THEN RETURN 1 ENDIF RETURN 2 END pick '
        receiver = 'bank[slot_for(early,probe,visits)]'
        main = self.module(
            'MAIN', "visits=0 OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    f'SET_FILE_POS({receiver},4,s) position_after=GET_FILE_POS({receiver}) READ {receiver}(result) '
                    'probe_closed=UNINIT(probe) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR early,probe_closed:BOOLEAN probe:FILE bank:ARRAY[2] OF FILE visits,s,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, storage, body in (
            ('local-binary', 'VAR stream:FILE chosen:INTEGER',
             "OPEN FILE stream('WB','selection') WRITE stream(pick(early)) CLOSE FILE stream "
             "OPEN FILE stream('RB','selection') READ stream(chosen) CLOSE FILE stream RETURN chosen"),
            ('borrowed-text', 'VAR chosen:INTEGER',
             "OPEN FILE probe('WO','selection') WRITE probe(pick(early)::2,CR) CLOSE FILE probe "
             "OPEN FILE probe('RO','selection') READ probe(chosen::2,CR) CLOSE FILE probe RETURN chosen"),
            ('borrowed-record', 'VAR sent,captured:choice_t',
             "sent.cell=pick(early) sent.marker=71 OPEN FILE probe('WB','selection') "
             "WRITE probe(sent) CLOSE FILE probe OPEN FILE probe('RB','selection') "
             'READ probe(captured) CLOSE FILE probe IF captured.marker<>71 THEN RETURN 0 ENDIF RETURN captured.cell'),
            ('computed-read-target', 'VAR values:ARRAY[2] OF INTEGER',
             "OPEN FILE probe('WB','selection') WRITE probe(pick(early)) CLOSE FILE probe "
             "OPEN FILE probe('RB','selection') CANCEL FILE probe READ probe(values[pick(early)]) CLOSE FILE probe "
             'RETURN values[pick(early)]'),
            ('path-transfer', 'VAR sent,captured:route_t row:choice_t code:INTEGER',
             'row.cell=pick(early) row.marker=71 APPEND_NODE(sent,row,code) APPEND_NODE(captured,code) '
             "OPEN FILE probe('WB','selection') WRITE probe(sent) CLOSE FILE probe "
             "OPEN FILE probe('RB','selection') READ probe(captured) CLOSE FILE probe "
             'IF captured[1].marker<>71 THEN RETURN 0 ENDIF RETURN captured[1].cell'),
            ('queue-transfer', 'VAR sent,captured:QUEUE_TYPE input_buf,output_buf:ARRAY[1] OF INTEGER '
             'key,code,chosen:INTEGER',
             'INIT_QUEUE(sent) INIT_QUEUE(captured) APPEND_QUEUE(pick(early),sent,input_buf,key,code) '
             "APPEND_QUEUE(0,captured,output_buf,key,code) OPEN FILE probe('WB','selection') WRITE probe(sent) "
             "CLOSE FILE probe OPEN FILE probe('RB','selection') READ probe(captured) CLOSE FILE probe "
             'GET_QUEUE(captured,output_buf,chosen,key,code) IF code<>0 THEN RETURN 0 ENDIF RETURN chosen'),
            ('reversed-path-range', 'VAR sent,captured:tagged_t code:INTEGER',
             'sent.tag=71 APPEND_NODE(sent,code) APPEND_NODE(sent,code) '
             'sent[1].cell=1 sent[1].marker=41 sent[2].cell=2 sent[2].marker=83 '
             'APPEND_NODE(captured,code) APPEND_NODE(captured,code) '
             "OPEN FILE probe('WB','selection') WRITE probe(sent[PATH_LEN(sent)..0]) CLOSE FILE probe "
             "OPEN FILE probe('RB','selection') READ probe(captured[2..0]) CLOSE FILE probe "
             'IF (captured.tag<>71) OR (captured[2].marker<>83) THEN RETURN 0 ENDIF RETURN captured[pick(early)].cell'),
            ('captured-path-range', 'VAR rows,received:ARRAY[2] OF tagged_t code,slot,trace,place,read_trace:INTEGER',
             'rows[1].tag=51 rows[2].tag=51 APPEND_NODE(rows[1],code) APPEND_NODE(rows[2],code) '
             'rows[1,1].cell=1 rows[1,1].marker=11 rows[2,1].cell=2 rows[2,1].marker=21 '
             'APPEND_NODE(received[1],code) slot=pick(early) trace=0 place=1 read_trace=0 '
             "OPEN FILE probe('WB','selection') WRITE probe(rows[slot,lower_bound(slot,trace)..upper_bound(trace)]) "
             "CLOSE FILE probe OPEN FILE probe('RB','selection') "
             'READ probe(received[place,lower_bound(place,read_trace)..upper_bound(read_trace)]) CLOSE FILE probe '
             'IF (trace<>12) OR (slot<>3) OR (read_trace<>12) OR (place<>3) OR (received[1].tag<>51) '
             'THEN RETURN 0 ENDIF RETURN received[1,1].cell'),
            ('private-path-range', 'VAR sent,captured:route_t code:INTEGER',
             'APPEND_NODE(sent,code) APPEND_NODE(captured,code) '
             'sent[1].cell=pick(early) sent[1].marker=11 '
             "OPEN FILE probe('WB','selection') WRITE probe(changed((sent))[1..1]) CLOSE FILE probe "
             "OPEN FILE probe('RB','selection') READ probe(captured[1..1]) CLOSE FILE probe "
             'IF (sent[1].marker<>11) OR (captured[1].marker<>71) THEN RETURN 0 ENDIF RETURN captured[1].cell'),
            ('path-field-transfer', 'VAR captured:route_t code:INTEGER',
             'APPEND_NODE(captured,code) captured[1].marker=71 '
             "OPEN FILE probe('WB','selection') WRITE probe(pick(early)) CLOSE FILE probe "
             "OPEN FILE probe('RB','selection') READ probe(captured[1].cell) CLOSE FILE probe "
             'IF captured[1].marker<>71 THEN RETURN 0 ENDIF RETURN captured[1].cell'),
        ):
            library = self.module(
                'LIB', declarations='TYPE choice_t=STRUCTURE cell:INTEGER marker:INTEGER ENDSTRUCTURE '
                                    'header_t=STRUCTURE tag:INTEGER ENDSTRUCTURE '
                                    'route_t=PATH NODEDATA=choice_t tagged_t=PATH NODEDATA=choice_t PATHHEADER=header_t',
                routines=pick + ' ROUTINE lower_bound(slot,trace:INTEGER):INTEGER '
                                'BEGIN slot=3 trace=trace*10+1 RETURN 1 END lower_bound '
                                'ROUTINE upper_bound(trace:INTEGER):INTEGER '
                                'BEGIN trace=trace*10+2 RETURN 0 END upper_bound '
                                'ROUTINE changed(v:route_t):route_t BEGIN v[1].marker=71 RETURN v END changed '
                                f'{signature} {storage} BEGIN visits=visits+1 {body} END slot_for',
            )
            for early, expected in ((True, 73), (False, 97)):
                with self.subTest(case=case, early=early):
                    target = self.folder / f'file-selector-transfer-{case}-{early}.run.json'
                    files = {'data-a': {'hex': '2900000049000000'}, 'data-z': {'hex': '5300000061000000'}}
                    variables = [] if case == 'computed-read-target' else [
                        dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early),
                    ]
                    doc = create_project_document(
                        [main, library], target, entry='MAIN', discover=True, context=dict(files=files, variables=variables),
                    )
                    report = doc['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [row['code'] for row in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('EARLY', 'required')])
                    if case == 'computed-read-target':
                        runner.save_input_value(target, ('variable', 'MAIN', 'EARLY'), 'BOOLEAN', json.dumps(early),
                                                expected=target.read_bytes())
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['VISITS'], values['POSITION_AFTER'], values['RESULT']), (3, 4, expected))
                    self.assertTrue(values['PROBE_CLOSED'])

    def test_linked_file_index_advances_callers_cursor(self):
        signature = 'ROUTINE slot_for(probe:FILE):INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE probe('RWB','selection') WRITE probe(2,71) SET_FILE_POS(probe,0,s) "
                    "OPEN FILE bank[2]('RB','payload') READ bank[slot_for(probe)](result) "
                    'position_after=GET_FILE_POS(probe) READ probe(tail) CLOSE FILE probe CLOSE FILE bank[2]',
            'VAR probe:FILE bank:ARRAY[2] OF FILE s,result,position_after,tail:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' VAR slot:INTEGER BEGIN READ probe(slot) RETURN slot END slot_for',
        )
        doc = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        report = doc['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['RESULT'], values['POSITION_AFTER'], values['TAIL']), (41, 4, 71))

    def test_linked_file_index_leaves_missing_helper_endpoint_partial(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for()]('RB','payload') CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + " VAR probe:FILE BEGIN OPEN FILE probe('RB','missing') "
                                        'CLOSE FILE probe RETURN 1 END slot_for',
        )
        doc = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('file does not exist', result['error']['message'].lower())

    def test_linked_file_index_leaves_invalid_path_transfer_range_partial(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for()]('RB','payload') CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations='TYPE node_t=STRUCTURE cell:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t',
            routines=signature + ' VAR probe:FILE route:route_t code:INTEGER '
                                 "BEGIN APPEND_NODE(route,code) OPEN FILE probe('WB','selection') "
                                 'WRITE probe(route[1..2]) CLOSE FILE probe RETURN 1 END slot_for',
        )
        doc = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('range is outside the existing nodes', result['error']['message'].lower())

    def test_linked_file_index_uses_path_record_bindings(self):
        signature = 'ROUTINE slot_for(early:BOOLEAN; visits:INTEGER):INTEGER'
        pick = 'ROUTINE pick(early:BOOLEAN):INTEGER BEGIN IF early THEN RETURN 1 ENDIF RETURN 2 END pick '
        receiver = 'bank[slot_for(early,visits)]'
        main = self.module(
            'MAIN', "visits=0 OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    f'SET_FILE_POS({receiver},4,s) position_after=GET_FILE_POS({receiver}) READ {receiver}(result) '
                    'CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR early:BOOLEAN bank:ARRAY[2] OF FILE visits,s,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        types = ('TYPE node_t=STRUCTURE cell:INTEGER marker:INTEGER axes:VECTOR ENDSTRUCTURE '
                 'header_t=STRUCTURE tag:INTEGER tally:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t PATHHEADER=header_t')
        for case, helpers, storage, body in (
            ('header-alias', '', 'VAR rows:ARRAY[2] OF route_t',
             'USING rows[pick(early)+0] DO IF NOT UNINIT(tag) THEN RETURN 0 ENDIF tag=pick(early) ENDUSING '
             'RETURN rows[pick(early)].tag'),
            ('record-uninit', '', 'VAR route:route_t code:INTEGER',
             'APPEND_NODE(route,code) IF NOT UNINIT(route[1].axes) THEN RETURN 0 ENDIF route[1].cell=pick(early) '
             'route[1].axes.x=1 route[1].axes.y=2 '
             'USING route[1] DO IF NOT UNINIT(axes) THEN RETURN 0 ENDIF axes.z=3 ENDUSING '
             'IF UNINIT(route[1].axes) THEN RETURN 0 ENDIF RETURN route[1].cell'),
            ('detached-node', '', 'VAR route:route_t code:INTEGER',
             'APPEND_NODE(route,code) route[1].cell=pick(early) route[1].marker=71 '
             'USING route[1] DO DELETE_NODE(route,1,code) APPEND_NODE(route,code) route[1].cell=9 '
             'IF UNINIT(cell) OR NOT UNINIT(axes) OR (marker<>71) THEN RETURN 0 ENDIF RETURN cell ENDUSING RETURN 0'),
            ('replaced-header', '', 'VAR route,other:route_t code:INTEGER',
             'route.tag=pick(early) route.tally=71 other.tag=9 other.tally=11 '
             'USING route DO COPY_PATH(other,0,0,route,code) '
             'IF (code<>0) OR (route.tag<>9) OR (tally<>71) THEN RETURN 0 ENDIF RETURN tag ENDUSING RETURN 0'),
            ('private-header', 'ROUTINE build(arg:INTEGER):route_t VAR out_path:route_t '
             'BEGIN out_path.tag=arg out_path.tally=71 RETURN out_path END build ',
             'VAR answer:INTEGER',
             'USING build(pick(early)) DO IF UNINIT(tag) THEN RETURN 0 ENDIF answer=tag '
             'IF tally<>71 THEN RETURN 0 ENDIF ENDUSING RETURN answer'),
            ('header-loop', '', 'VAR route:route_t answer:INTEGER',
             'answer=0 USING route DO FOR tally=1 TO pick(early) DO answer=answer+1 ENDFOR '
             'IF NOT UNINIT(tally) THEN RETURN 0 ENDIF ENDUSING RETURN answer'),
            ('node-loop', '', 'VAR route:route_t code,answer:INTEGER',
             'APPEND_NODE(route,code) answer=0 FOR route[1].cell=1 TO pick(early) DO '
             'answer=answer+1 ENDFOR IF NOT UNINIT(route[1].cell) THEN RETURN 0 ENDIF RETURN answer'),
        ):
            library = self.module(
                'LIB', declarations=types,
                routines=f'{pick} {helpers} {signature} {storage} BEGIN visits=visits+1 {body} END slot_for',
            )
            for early, expected in ((True, 73), (False, 97)):
                with self.subTest(case=case, early=early):
                    target = self.folder / f'file-selector-record-{case}-{early}.run.json'
                    files = {'data-a': {'hex': '2900000049000000'}, 'data-z': {'hex': '5300000061000000'}}
                    variables = [] if case == 'header-alias' else [
                        dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early),
                    ]
                    doc = create_project_document(
                        [main, library], target, entry='MAIN', discover=True, context=dict(files=files, variables=variables),
                    )
                    report = doc['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [row['code'] for row in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('EARLY', 'required')])
                    if case == 'header-alias':
                        runner.save_input_value(target, ('variable', 'MAIN', 'EARLY'), 'BOOLEAN', json.dumps(early),
                                                expected=target.read_bytes())
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['VISITS'], values['POSITION_AFTER'], values['RESULT']), (3, 4, expected))

    def test_linked_file_index_leaves_invalid_path_using_partial(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for()]('RB','payload') CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations='TYPE node_t=STRUCTURE cell:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t',
            routines=signature + ' VAR route:route_t code:INTEGER BEGIN APPEND_NODE(route,code) '
                                 'USING route[2] DO cell=1 ENDUSING RETURN 1 END slot_for',
        )
        doc = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('node index out of range', result['error']['message'].lower())

    def test_linked_queue_call_resumes_inside_arithmetic_without_recapturing_operands(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', 'slot=1 bias=1 outbox[1,1]=71 outbox[1,2]=73 outbox[2,1]=83 outbox[2,2]=89 '
                     'INIT_QUEUE(pending[1]) INIT_QUEUE(pending[2]) '
                     'APPEND_QUEUE(19,pending[1],backing[1],id,s) APPEND_QUEUE(41,pending[1],backing[1],id,s) '
                     'APPEND_QUEUE(97,pending[2],backing[2],id,s) '
                     'COPY_QUEUE(pending[slot],backing[slot],0,(bias+choose_skip())-1,outbox[slot],n,s) '
                     'IF (s=0) AND ((first AND (n=2)) OR ((NOT first) AND (n=1))) THEN result=outbox[2,1] '
                     'ELSE result=unreachable ENDIF',
            'VAR pending:ARRAY[2] OF QUEUE_TYPE backing,outbox:ARRAY[2,2] OF INTEGER '
            'slot,bias,id,n,s,result,unreachable:INTEGER first:BOOLEAN',
            'ROUTINE choose_skip:INTEGER BEGIN slot=2 bias=7 '
            'IF first THEN PAUSE RETURN 0 ELSE PAUSE RETURN 1 ENDIF END choose_skip',
        )
        for first, expected in ((True, (19, 41, 2)), (False, (41, 89, 1))):
            with self.subTest(first=first):
                target = self.folder / f'paused-copy-{first}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['OUTBOX'][0], [71, 73])
                self.assertEqual((*values['OUTBOX'][1], values['N']), expected)
                self.assertEqual((values['SLOT'], values['BIAS'], values['RESULT'], values['S']),
                                 (2, 7, expected[0], 0))

    def test_linked_queue_output_subscript_keeps_captured_sources_across_pause(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        for alternate in (0, 2):
            with self.subTest(alternate=alternate):
                child = self.module(
                    'CHILD', 'slot=1 outbox[1]=71 outbox[2]=73 '
                             'INIT_QUEUE(pending[1]) INIT_QUEUE(pending[2]) '
                             'APPEND_QUEUE(19,pending[1],backing[1],id,s) APPEND_QUEUE(41,pending[2],backing[2],id,s) '
                             'GET_QUEUE(pending[slot],backing[slot],outbox[1+target_offset()],id,s) '
                             'GET_QUEUE(pending[2],backing[2],other,id,s)',
                    'VAR pending:ARRAY[2] OF QUEUE_TYPE backing:ARRAY[2,1] OF INTEGER '
                    'outbox:ARRAY[2] OF INTEGER slot,id,s,other:INTEGER right:BOOLEAN',
                    'ROUTINE target_offset:INTEGER BEGIN slot=2 '
                    f'IF right THEN PAUSE RETURN 1 ELSE PAUSE RETURN {alternate} ENDIF END target_offset',
                )
                target = self.folder / f'paused-queue-output-{alternate}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='RIGHT', type='BOOLEAN', value=False)],
                })
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if alternate == 0:
                    self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual([row['path'] for row in report['inputs']], ['RIGHT'])
                else:
                    self.assertIn('dynamic-address', codes)
                result = runner.run_document(target)['results']
                values = result['programs']['CHILD']['values']
                if alternate == 0:
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual((values['OUTBOX'], values['OTHER']), ([19, 73], 41))
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertEqual((values['OUTBOX'], values['BACKING']), ([71, 73], [[19], [41]]))

    def test_linked_bank_call_captures_inputs_before_outputs_in_a_loop(self):
        main = self.module(
            'MAIN', 'slot=1 statuses[1]=55 FOR i=1 TO 1 DO '
                    'SET_PORT_VAL(20,slot,setting(),statuses[slot]) GET_PORT_VAL(20,1,got,s) ENDFOR '
                    'IF got AND (statuses[2]=0) THEN result=7 ELSE result=unreachable ENDIF',
            'VAR slot,i,s,result,unreachable:INTEGER statuses:ARRAY[2] OF INTEGER got:BOOLEAN',
            'ROUTINE setting:BOOLEAN BEGIN slot=2 RETURN TRUE END setting',
        )
        doc = self.create(main, discover=True, context={
            'ports': {'counts': {'DOUT': 2}, 'type_codes': {'20': 'DOUT'},
                      'values': {'DOUT': {'1': False, '2': False}}},
        })
        report = doc['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['inputs'], [])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['MAIN']['values']
        self.assertEqual((values['SLOT'], values['STATUSES'], values['GOT'], values['RESULT']), (2, [55, 0], True, 7))

    def test_linked_registers_share_updates_across_a_paused_bank_argument(self):
        main = self.module(
            'MAIN', "SET_INT_REG(1,11,s) SET_INT_REG(2,22,s) SET_STR_REG(1,'start',s) "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    'GET_REG(1,real_kind,n,r,s) GET_STR_REG(1,text,s) '
                    "SET_INT_REG(1,13,s) SET_REAL_REG(2,23.5,s) SET_STR_REG(1,'final',s) CONT_TASK('CHILD',s)",
            'VAR n,s:INTEGER r:REAL real_kind:BOOLEAN text:STRING[8]',
        )
        child = self.module(
            'CHILD', 'after=97 r=9.5 GET_REG(1,real_kind,before,r,s) GET_STR_REG(1,began,s) '
                     "SET_INT_REG(1,before+1,s) SET_STR_REG(1,'parked',s) "
                     'GET_REG(slot_for(),real_kind,after,r,s) GET_STR_REG(1,ended,s) '
                     'IF wide AND NOT real_kind AND (after=13) THEN result=after '
                     'ELSE IF (NOT wide) AND real_kind AND (r=23.5) AND (after=97) THEN result=TRUNC(r) '
                     'ELSE result=unreachable ENDIF ENDIF',
            'VAR wide,real_kind:BOOLEAN before,after,s,result,unreachable:INTEGER '
            'began,ended:STRING[8] r:REAL',
            'ROUTINE slot_for:INTEGER BEGIN IF wide THEN PAUSE RETURN 1 ELSE PAUSE RETURN 2 ENDIF END slot_for',
        )
        for wide, expected in ((True, 13), (False, 23)):
            with self.subTest(wide=wide):
                target = self.folder / f'bank-argument-{wide}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'numeric': {'count': 2, 'values': {}},
                    'strings': {'count': 1, 'capacity': 8, 'values': {}},
                    'variables': [dict(program='CHILD', path='WIDE', type='BOOLEAN', value=wide)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([(row['program'], row['path']) for row in report['inputs']], [('CHILD', 'WIDE')])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['MAIN']['values']
                self.assertEqual((values['N'], values['TEXT']), (12, 'parked'))
                values = outcome['programs']['CHILD']['values']
                self.assertEqual((values['BEFORE'], values['BEGAN'], values['ENDED'], values['RESULT']),
                                 (11, 'start', 'final', expected))
                self.assertEqual((values['AFTER'], values['R'], values['REAL_KIND']),
                                 (13, 9.5, False) if wide else (97, 23.5, True))

    def test_linked_typed_bank_values_resume_across_branch_pauses(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', 'slot=1 statuses[1]=55 '
                     'SET_STR_REG(slot,word(),statuses[slot]) '
                     'SET_REAL_REG(1,10.0+delta(),s) '
                     'SET_PORT_VAL(20,1,NOT inverted(),s) '
                     'GET_STR_REG(1,text,s) GET_REG(1,real_kind,integer_value,real_value,s) '
                     'GET_PORT_VAL(20,1,enabled,s) '
                     'IF (statuses[2]=0) AND real_kind AND (s=0) THEN result=7 ELSE result=unreachable ENDIF',
            'VAR slot,s,result,unreachable,integer_value:INTEGER statuses:ARRAY[2] OF INTEGER '
            'choose,real_kind,enabled:BOOLEAN real_value:REAL text:STRING[8]',
            "ROUTINE word:STRING[8] BEGIN slot=2 IF choose THEN PAUSE RETURN 'alpha' "
            "ELSE PAUSE RETURN 'beta' ENDIF END word "
            'ROUTINE delta:REAL BEGIN IF choose THEN PAUSE RETURN 2.5 ELSE PAUSE RETURN 3.5 ENDIF END delta '
            'ROUTINE inverted:BOOLEAN BEGIN IF choose THEN PAUSE RETURN FALSE '
            'ELSE PAUSE RETURN TRUE ENDIF END inverted',
        )
        for choose, expected in ((True, ('alpha', 12.5, True)), (False, ('beta', 13.5, False))):
            with self.subTest(choose=choose):
                target = self.folder / f'paused-typed-banks-{choose}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'numeric': {'count': 1, 'values': {}},
                    'strings': {'count': 2, 'capacity': 8, 'values': {'2': 'keep'}},
                    'ports': {'counts': {'DOUT': 1}, 'type_codes': {'20': 'DOUT'},
                              'values': {'DOUT': {'1': False}}},
                    'variables': [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['CHILD']['values']
                self.assertEqual((values['STATUSES'], values['REAL_KIND'], values['RESULT']), ([55, 0], True, 7))
                self.assertEqual((values['TEXT'], values['REAL_VALUE'], values['ENABLED']), expected)
                self.assertEqual(outcome['context']['strings']['values']['2'], 'keep')

    def test_linked_named_scalars_and_entry_numbers_follow_synchronized_task_handoffs(self):
        main = self.module(
            'MAIN', "payload=11 mailbox=4 GET_VAR(initial_entry,'','payload',observed,s) "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "first=mailbox GET_VAR(report_entry,'CHILD','counter',reported,s) "
                    "SET_VAR(updated_entry,'CHILD','counter',19,s) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "second=mailbox GET_VAR(final_entry,'MAIN','mailbox',final_value,s) "
                    "IF (initial_entry=1) AND (report_entry=3) AND (updated_entry=3) AND (final_entry=2) "
                    "AND (first=12) AND (reported=11) AND (second=20) AND (final_value=20) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR payload,mailbox,initial_entry,observed,s,first,report_entry,reported,updated_entry,'
            'second,final_entry,final_value,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(parent_entry,'MAIN','payload',counter,s) "
                     "SET_VAR(mail_entry,'MAIN','mailbox',counter+1,s) PAUSE "
                     "SET_VAR(mail_entry,'MAIN','mailbox',counter+1,s) PAUSE",
            'VAR parent_entry,mail_entry,counter,s:INTEGER',
        )
        doc = self.create(main, child, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['MAIN']['values']
        self.assertEqual((values['FIRST'], values['REPORTED'], values['SECOND'], values['OK']), (12, 11, 20, True))
        self.assertEqual((values['INITIAL_ENTRY'], values['UPDATED_ENTRY'], values['FINAL_ENTRY']), (1, 3, 2))
        values = outcome['programs']['CHILD']['values']
        self.assertEqual((values['PARENT_ENTRY'], values['MAIL_ENTRY'], values['COUNTER']), (1, 2, 19))

    def test_linked_named_write_publishes_only_after_its_paused_status_selector(self):
        main = self.module(
            'MAIN', "mailbox=4 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "before=mailbox mailbox=99 CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "after=mailbox IF (before=4) AND (after=7) THEN ok=TRUE ELSE bad=unused ENDIF "
                    "CONT_TASK('CHILD',s)",
            'VAR mailbox,s,before,after,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "entries[2]=93 statuses[1]=91 statuses[2]=92 slot=1 payload=7 "
                     "SET_VAR(entries[slot],'MAIN','mailbox',payload,statuses[status_slot()]) PAUSE",
            'VAR first:BOOLEAN slot,payload:INTEGER entries,statuses:ARRAY[2] OF INTEGER',
            'ROUTINE status_slot:INTEGER BEGIN slot=2 '
            'IF first THEN PAUSE payload=81 RETURN 1 ELSE PAUSE payload=89 RETURN 2 ENDIF END status_slot',
        )
        for first, expected_statuses, payload in ((True, [0, 92], 81), (False, [91, 0], 89)):
            with self.subTest(first=first):
                target = self.folder / f'paused-named-write-{first}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['OK']), (4, 7, True))
                values = outcome['programs']['CHILD']['values']
                self.assertEqual((values['ENTRIES'], values['STATUSES'], values['PAYLOAD']),
                                 ([1, 93], expected_statuses, payload))

    def test_linked_named_handoff_leaves_a_shared_write_before_wait_unresolved(self):
        main = self.module(
            'MAIN', "mailbox=4 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) mailbox=99 WAIT FOR PAUSE PROGRAM[2] "
                    "result=mailbox CONT_TASK('CHILD',s)",
            'VAR mailbox,s,result:INTEGER',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','mailbox',observed,s) PAUSE",
            'VAR e,observed,s:INTEGER',
        )
        doc = self.create(main, child, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        self.assertEqual(outcome['programs']['MAIN']['values']['RESULT'], 99)
        self.assertIn(outcome['programs']['CHILD']['values']['OBSERVED'], (4, 99))

    def test_linked_named_aggregate_members_exchange_by_canonical_storage_address(self):
        main = self.module(
            'MAIN', "board[1,2].score=11 board[1,2].spare=86 board[2,1].score=93 "
                    "SET_VAR(seed_entry,'CHILD','parcel.counter',4,s) "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "first=board[1,2].score GET_VAR(report_entry,'CHILD','parcel.counter',reported,s) "
                    "SET_VAR(change_entry,'CHILD','parcel.counter',19,s) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "second=board[1,2].score GET_VAR(end_entry,'MAIN','board[1][2].score',received,s) "
                    "IF (seed_entry=1) AND (report_entry=1) AND (change_entry=1) AND (end_entry=2) "
                    "AND (first=12) AND (reported=11) AND (second=20) AND (received=20) "
                    "AND (board[1,2].spare=86) AND (board[2,1].score=93) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE score:INTEGER spare:INTEGER ENDSTRUCTURE VAR board:ARRAY[2,2] OF row_t '
            'seed_entry,s,first,report_entry,reported,change_entry,second,end_entry,received,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "prior=parcel.counter parcel.other=73 "
                     "GET_VAR(read_entry,'MAIN','board[1][2].score',parcel.counter,s) "
                     "GET_VAR(rejected_entry,'MAIN','board[1][99].score',prior,rejected) "
                     "IF (prior=4) AND (rejected=1) THEN "
                     "SET_VAR(write_entry,'MAIN','board[1,2].score',parcel.counter+1,s) ENDIF PAUSE "
                     "IF parcel.other=73 THEN SET_VAR(write_entry,'MAIN','board[1,2].score',parcel.counter+1,s) "
                     "ENDIF PAUSE",
            'TYPE row_t=STRUCTURE counter:INTEGER other:INTEGER ENDSTRUCTURE '
            'VAR parcel:row_t prior,read_entry,write_entry,s,rejected_entry,rejected:INTEGER',
        )
        doc = self.create(main, child, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['MAIN']['values']
        self.assertEqual((values['FIRST'], values['REPORTED'], values['SECOND'], values['OK']), (12, 11, 20, True))
        self.assertEqual(values['BOARD'][0][1], {'SCORE': 20, 'SPARE': 86})
        self.assertEqual(values['BOARD'][1][0]['SCORE'], 93)
        values = outcome['programs']['CHILD']['values']
        self.assertEqual((values['READ_ENTRY'], values['WRITE_ENTRY'], values['REJECTED_ENTRY'], values['REJECTED']),
                         (2, 3, MISSING, 1))
        self.assertEqual(values['PARCEL'], {'COUNTER': 19, 'OTHER': 73})

    def test_linked_named_aggregate_member_accepts_a_folded_name_across_a_status_pause(self):
        main = self.module(
            'MAIN', "parcel.message='ready' parcel.tag='keep' "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "before=parcel.message parcel.message='new' CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "after=parcel.message IF (before='ready') AND (after='queued') AND (parcel.tag='keep') "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE message:STRING[8] tag:STRING[8] ENDSTRUCTURE '
            'VAR parcel:row_t before,after:STRING[8] ok:BOOLEAN s,bad,unused:INTEGER',
        )
        child = self.module(
            'CHILD', "status[1]=91 status[2]=93 payload='queued' "
                     "SET_VAR(e,('MA'+'IN'),('parcel.'+field_name),payload,status[slot()]) PAUSE",
            "CONST field_name='message' VAR early:BOOLEAN payload:STRING[8] e:INTEGER status:ARRAY[2] OF INTEGER",
            "ROUTINE slot:INTEGER BEGIN IF early THEN PAUSE payload='alpha' RETURN 1 "
            "ELSE PAUSE payload='beta' RETURN 2 ENDIF END slot",
        )
        for early, statuses in ((True, [0, 93]), (False, [91, 0])):
            with self.subTest(early=early):
                target = self.folder / f'folded-named-member-{early}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['OK']), ('ready', 'queued', True))
                self.assertEqual(values['PARCEL'], {'MESSAGE': 'queued', 'TAG': 'keep'})
                self.assertEqual(outcome['programs']['CHILD']['values']['STATUS'], statuses)

    def test_linked_named_whole_record_keeps_its_snapshot_through_paused_status(self):
        record = 'TYPE row_t=STRUCTURE amount:INTEGER tag:STRING[8] ENDSTRUCTURE '
        main = self.module(
            'MAIN', "parcel.amount=11 parcel.tag='start' "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "before=parcel.amount parcel.amount=52 parcel.tag='changed' "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "after=parcel.amount IF (before=11) AND (after=21) AND (parcel.tag='start') "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            record + 'VAR parcel:row_t before,after,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "codes[1]=91 codes[2]=93 GET_VAR(e,'MAIN','parcel',payload,s) "
                     "payload.amount=payload.amount+10 "
                     "SET_VAR(e,'MAIN','parcel',payload,codes[status_slot()]) PAUSE",
            record + 'VAR payload:row_t codes:ARRAY[2] OF INTEGER e,s:INTEGER early:BOOLEAN',
            "ROUTINE status_slot:INTEGER BEGIN IF early THEN PAUSE payload.amount=88 RETURN 1 "
            "ELSE PAUSE payload.tag='late' RETURN 2 ENDIF END status_slot",
        )
        for early, codes in ((True, [0, 93]), (False, [91, 0])):
            with self.subTest(early=early):
                target = self.folder / f'whole-record-handoff-{early}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['OK']), (11, 21, True))
                self.assertEqual(values['PARCEL'], {'AMOUNT': 21, 'TAG': 'start'})
                values = outcome['programs']['CHILD']['values']
                self.assertEqual((values['E'], values['CODES']), (1, codes))

    def test_linked_named_array_prefix_exchanges_the_row_and_keeps_its_unused_tail(self):
        main = self.module(
            'MAIN', "bank[1,1]=88 bank[2,1]=7 bank[2,2]=8 bank[2,3]=91 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "first=bank[2,1] bank[2,2]=52 CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','fetched',received,s) "
                    "IF (first=31) AND (bank[1,1]=88) AND (bank[2,3]=91) AND (s=0) "
                    "AND (received[1]=31) AND (received[2]=52) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR bank:ARRAY[2,3] OF INTEGER received:ARRAY[2] OF INTEGER first,e,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "source[1]=31 source[2]=41 SET_VAR(e,'MAIN','bank[2]',source,s) PAUSE "
                     "GET_VAR(e,'MAIN','bank[2]',fetched,s) PAUSE",
            'VAR source,fetched:ARRAY[2] OF INTEGER e,s:INTEGER',
        )
        doc = self.create(main, child, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        self.assertEqual(values['BANK'], [[88, MISSING, MISSING], [31, 52, 91]])
        self.assertEqual((values['RECEIVED'], values['E']), ([31, 52], 2))
        self.assertEqual(outcome['programs']['CHILD']['values']['E'], 1)

    def test_linked_named_whole_record_preserves_a_missing_field_and_transfer_status(self):
        record = 'TYPE row_t=STRUCTURE amount:INTEGER tag:STRING[8] ENDSTRUCTURE '
        main = self.module(
            'MAIN', "parcel.amount=11 parcel.tag='start' "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',outcome,s) "
                    "IF (s=0) AND (outcome=12311) AND (parcel.amount=21) AND UNINIT(parcel.tag) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            record + 'VAR parcel:row_t s,e,outcome,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', 'publish PAUSE',
            record + 'VAR written_status:INTEGER',
            "ROUTINE publish VAR payload:row_t e:INTEGER BEGIN payload.amount=21 "
            "SET_VAR(e,'MAIN','parcel',payload,written_status) END publish",
        )
        doc = self.create(main, child, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(report['inputs'], [])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        self.assertEqual(values['PARCEL'], {'AMOUNT': 21, 'TAG': MISSING})
        self.assertEqual(values['OUTCOME'], 12311)

    def test_linked_bounded_runtime_name_selects_a_shared_record_member(self):
        main = self.module(
            'MAIN', "parcel.first=7 parcel.second=9 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(entry,'CHILD','written_status',ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE first:INTEGER second:INTEGER ENDSTRUCTURE '
            'VAR parcel:row_t entry,ack,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF early THEN suffix='first' ELSE suffix='second' ENDIF "
                     "SET_VAR(e,'MAIN','parcel.'+suffix,31,written_status) PAUSE",
            'VAR early:BOOLEAN suffix:STRING[8] e,written_status:INTEGER',
        )
        for early, values in ((True, {'FIRST': 31, 'SECOND': 9}), (False, {'FIRST': 7, 'SECOND': 31})):
            with self.subTest(early=early):
                target = self.folder / f'finite-named-member-{early}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                self.assertTrue(outcome['programs']['MAIN']['values']['OK'])
                self.assertEqual(outcome['programs']['MAIN']['values']['PARCEL'], values)
                self.assertEqual(outcome['programs']['CHILD']['values']['WRITTEN_STATUS'], 0)

    def test_linked_bounded_runtime_owner_reads_shared_values_after_the_pause(self):
        main = self.module(
            'MAIN', "IF early THEN owner_name='MAIN' ELSE owner_name='LIB' ENDIF "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,owner_name,'item',seen,s) "
                    "IF s=0 THEN result=seen ELSE result=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR owner_name:STRING[8] early:BOOLEAN item,seen,e,s,result,unused:INTEGER',
        )
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','item',31,s) SET_VAR(e,'LIB','item',43,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        lib = self.module('LIB', declarations='VAR item:INTEGER')
        for early, value, entry in ((True, 31, 1), (False, 43, 2)):
            with self.subTest(early=early):
                target = self.folder / f'finite-named-owner-{early}.run.json'
                doc = create_project_document([main, child, lib], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['E']), (value, entry))

    def test_linked_named_transfer_reserves_names_assembled_in_a_checked_loop(self):
        main = self.module(
            'MAIN', "parcel.first=7 parcel.second=9 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE first:INTEGER second:INTEGER ENDSTRUCTURE '
            'VAR parcel:row_t e,ack,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF early THEN suffix='first' ELSE suffix='second' ENDIF "
                     "FOR i=1 TO 1 DO copy_suffix=suffix target_name='parcel.'+copy_suffix ENDFOR "
                     "SET_VAR(e,'MAIN',target_name,31,written_status) PAUSE",
            'VAR early:BOOLEAN suffix,copy_suffix:STRING[8] target_name:STRING[16] i,e,written_status:INTEGER',
        )
        for early, expected in ((True, {'FIRST': 31, 'SECOND': 9}), (False, {'FIRST': 7, 'SECOND': 31})):
            with self.subTest(early=early):
                target = self.folder / f'loop-name-{early}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertTrue(result['programs']['MAIN']['values']['OK'])
                self.assertEqual(result['programs']['MAIN']['values']['PARCEL'], expected)

    def test_linked_named_transfer_reserves_global_owner_used_in_a_child_routine(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR sample,e,ack,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF early THEN owner_name='MAIN' ELSE owner_name='LIB' ENDIF publish PAUSE",
            'VAR early:BOOLEAN owner_name:STRING[8] e,written_status:INTEGER',
            "ROUTINE publish VAR local_owner:STRING[8] BEGIN local_owner=owner_name "
            "SET_VAR(e,local_owner,'sample',45,written_status) END publish",
        )
        lib = self.module('LIB', declarations='VAR sample:INTEGER')
        for early, selected in ((True, 'MAIN'), (False, 'LIB')):
            with self.subTest(early=early):
                target = self.folder / f'child-owner-{early}.run.json'
                doc = create_project_document([main, child, lib], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertTrue(result['programs']['MAIN']['values']['OK'])
                self.assertEqual(result['programs'][selected]['values']['SAMPLE'], 45)

    def test_linked_named_transfer_uses_checked_string_results_for_owner_and_path(self):
        row = 'TYPE row_t=STRUCTURE first:INTEGER second:INTEGER ENDSTRUCTURE '
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD',status_name,ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            row + 'VAR parcel:row_t e,ack,s,bad,unused:INTEGER ok:BOOLEAN',
            'ROUTINE status_name:STRING[16] FROM LIB',
        )
        child = self.module(
            'CHILD', "field_name=pick_path('parcel.',early) "
                     "SET_VAR(e,pick_owner(early),field_name,37,written_status) PAUSE",
            'VAR early:BOOLEAN field_name:STRING[16] e,written_status:INTEGER',
            'ROUTINE pick_owner(early:BOOLEAN):STRING[8] FROM LIB '
            'ROUTINE pick_path(prefix:STRING[8]; early:BOOLEAN):STRING[16] FROM LIB',
        )
        lib = self.module(
            'LIB', declarations=row + 'VAR parcel:row_t',
            routines="ROUTINE status_name:STRING[16] BEGIN RETURN 'written_status' END status_name "
                     "ROUTINE pick_owner(early:BOOLEAN):STRING[8] BEGIN "
                     "IF early THEN RETURN 'MAIN' ELSE RETURN 'LIB' ENDIF END pick_owner "
                     "ROUTINE suffix(early:BOOLEAN):STRING[8] BEGIN "
                     "IF early THEN RETURN 'first' ELSE RETURN 'second' ENDIF END suffix "
                     "ROUTINE pick_path(prefix:STRING[8]; early:BOOLEAN):STRING[16] BEGIN "
                     "RETURN prefix+suffix(early) END pick_path",
        )
        for early, owner, member in ((True, 'MAIN', 'FIRST'), (False, 'LIB', 'SECOND')):
            with self.subTest(early=early):
                target = self.folder / f'returned-name-{early}.run.json'
                doc = create_project_document([main, child, lib], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertTrue(result['programs']['MAIN']['values']['OK'])
                self.assertEqual(result['programs'][owner]['values']['PARCEL'][member], 37)

    def test_linked_variable_name_result_from_an_editable_string_stays_unresolved(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR sample,e,ack,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN',select_name(early,editable),38,written_status) PAUSE",
            'VAR early:BOOLEAN editable:STRING[8] e,written_status:INTEGER',
            'ROUTINE select_name(early:BOOLEAN; name:STRING[8]):STRING[8] FROM LIB',
        )
        lib = self.module(
            'LIB', routines='ROUTINE select_name(early:BOOLEAN; name:STRING[8]):STRING[8] BEGIN '
                            "IF early THEN RETURN 'sample' ELSE RETURN name ENDIF END select_name",
        )
        target = self.folder / 'editable-returned-name.run.json'
        doc = create_project_document([main, child, lib], target, entry='MAIN', discover=True, context={
            'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=False),
                          dict(program='CHILD', path='EDITABLE', type=['STRING', 8], value='sample')],
        })
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        result = runner.run_document(target)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['SAMPLE'], 38)

    def test_linked_named_transfer_uses_bounded_string_builtins(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','member_status',member_ack,s) "
                    "GET_VAR(e,'CHILD','label_status',label_ack,other_status) "
                    "IF (s=0) AND (other_status=0) AND (member_ack=0) AND (label_ack=0) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE first:INTEGER second:INTEGER ENDSTRUCTURE '
            'VAR parcel:row_t label_a,label_b,e,s,member_ack,label_ack,other_status,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF early THEN raw='xxparcel.first' code=65 ELSE raw='yyparcel.second' code=66 ENDIF "
                     "member_name=SUB_STR(decorated(early),INDEX(raw,'parcel.'),STR_LEN(raw)) "
                     "SET_VAR(e,'MAIN',member_name,31,member_status) "
                     "SET_VAR(e,'MAIN','label_'+CHR(ORD(CHR(code),1)),37,label_status) PAUSE",
            'VAR early:BOOLEAN raw,member_name:STRING[24] code,e,member_status,label_status:INTEGER',
            'ROUTINE decorated(early:BOOLEAN):STRING[24] FROM LIB',
        )
        lib = self.module(
            'LIB', routines="ROUTINE decorated(early:BOOLEAN):STRING[24] BEGIN "
                            "IF early THEN RETURN 'xxparcel.first' ELSE RETURN 'yyparcel.second' ENDIF END decorated",
        )
        for early, member, label in ((True, 'FIRST', 'LABEL_A'), (False, 'SECOND', 'LABEL_B')):
            with self.subTest(early=early):
                target = self.folder / f'bounded-string-call-{early}.run.json'
                doc = create_project_document([main, child, lib], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertTrue(values['OK'])
                self.assertEqual((values['PARCEL'][member], values[label]), (31, 37))

    def test_linked_name_builtin_keeps_an_editable_character_code_unresolved(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR label_a,e,ack,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','label_'+CHR(code),41,written_status) PAUSE",
            'VAR code,e,written_status:INTEGER',
        )
        target = self.folder / 'editable-character-code.run.json'
        doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
            'variables': [dict(program='CHILD', path='CODE', type='INTEGER', value=65)],
        })
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        result = runner.run_document(target)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['LABEL_A'], 41)

    def test_linked_named_array_subscripts_from_checked_integer_operations(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','slot_status',slot_ack,s) "
                    "GET_VAR(e,'CHILD','label_status',label_ack,other_status) "
                    "IF (s=0) AND (other_status=0) AND (slot_ack=0) AND (label_ack=0) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR slots:ARRAY[2] OF INTEGER label_b,label_c,e,s,slot_ack,label_ack,other_status,bad,unused:INTEGER '
            'ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF early THEN raw=22 ELSE raw=35 ENDIF "
                     "label_code=64+((raw MOD 4) AND 3) "
                     "SET_VAR(e,'MAIN','label_'+CHR(label_code),37,label_status) "
                     "SET_VAR(e,'MAIN','slots['+CHR(ORD('0',1)+(ABS(index_base(early)) DIV 6))+']',31,slot_status) "
                     "PAUSE",
            'VAR early:BOOLEAN raw,label_code,e,slot_status,label_status:INTEGER',
            'ROUTINE index_base(early:BOOLEAN):INTEGER FROM LIB',
        )
        lib = self.module(
            'LIB', routines='ROUTINE index_base(early:BOOLEAN):INTEGER BEGIN '
                            'IF early THEN RETURN -6 ELSE RETURN -12 ENDIF END index_base',
        )
        for early, label, expected in ((True, 'LABEL_B', [31, MISSING]), (False, 'LABEL_C', [MISSING, 31])):
            with self.subTest(early=early):
                target = self.folder / f'arithmetic-name-{early}.run.json'
                doc = create_project_document([main, child, lib], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['EARLY'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertTrue(values['OK'])
                self.assertEqual(values['SLOTS'], expected)
                self.assertEqual(values[label], 37)

    def test_linked_named_address_division_keeps_a_possible_fault_unresolved(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR label_b,e,ack,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF early THEN divisor=1 ELSE divisor=0 ENDIF "
                     "SET_VAR(e,'MAIN','label_'+CHR(64+(2 DIV divisor)),41,written_status) PAUSE",
            'VAR early:BOOLEAN divisor,e,written_status:INTEGER',
        )
        target = self.folder / 'fault-in-name-arithmetic.run.json'
        doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
            'variables': [dict(program='CHILD', path='EARLY', type='BOOLEAN', value=True)],
        })
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        result = runner.run_document(target)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['LABEL_B'], 41)

    def test_linked_named_member_handoff_keeps_untracked_sibling_writes_unresolved(self):
        row = 'TYPE row_t=STRUCTURE counter:INTEGER other:INTEGER ENDSTRUCTURE '
        main = self.module(
            'MAIN', "seed.counter=11 seed.other=73 SET_VAR(e,'CHILD',selected,seed,s) "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
            row + 'VAR seed:row_t e,s:INTEGER selected:STRING[8]',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'','parcel.counter',observed,s) neighbor=parcel.other PAUSE",
            row + 'VAR parcel:row_t e,observed,s,neighbor:INTEGER',
        )
        doc = self.create(main, child, discover=True, context={
            'variables': [dict(program='MAIN', path='SELECTED', type=['STRING', 8], value='parcel')],
        })
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['CHILD']['values']
        self.assertEqual((values['OBSERVED'], values['NEIGHBOR']), (11, 73))

    def test_linked_file_index_uses_offline_register_and_port_banks(self):
        signature = 'ROUTINE slot_for(early:BOOLEAN; visits:INTEGER):INTEGER'
        pick = 'ROUTINE pick(early:BOOLEAN):INTEGER BEGIN IF early THEN RETURN 1 ENDIF RETURN 2 END pick '
        receiver = 'bank[slot_for(early,visits)]'
        main = self.module(
            'MAIN', "visits=0 OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    f'SET_FILE_POS({receiver},4,s) position_after=GET_FILE_POS({receiver}) READ {receiver}(result) '
                    'CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR early:BOOLEAN bank:ARRAY[2] OF FILE visits,s,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, storage, body, context in (
            ('numeric-type-switch', 'VAR real_kind:BOOLEAN value:REAL slot,code:INTEGER ints:ARRAY[2] OF INTEGER',
             'slot=pick(early) value=9.5 SET_INT_REG(pick(early),slot,code) IF code<>0 THEN RETURN 0 ENDIF '
             'GET_REG(slot,real_kind,ints[pick(early)],value,code) '
             'IF (code<>0) OR real_kind OR (value<>9.5) THEN RETURN 0 ENDIF '
             'SET_REAL_REG(slot,ints[slot]+0.5,code) IF code<>0 THEN RETURN 0 ENDIF '
             'GET_REG(slot,real_kind,ints[slot],value,code) '
             'IF (code<>0) OR NOT real_kind OR (ints[slot]<>slot) THEN RETURN 0 ENDIF RETURN TRUNC(value)',
             {'numeric': {'count': 2, 'values': {}}}),
            ('numeric-range-failure', 'VAR real_kind:BOOLEAN value:REAL chosen,code:INTEGER',
             'chosen=pick(early) value=7.5 real_kind=TRUE SET_INT_REG(3,9,code) IF code<>2 THEN RETURN 0 ENDIF '
             'GET_REG(3,real_kind,chosen,value,code) '
             'IF (code<>2) OR NOT real_kind OR (value<>7.5) THEN RETURN 0 ENDIF RETURN chosen',
             {'numeric': {'count': 2, 'values': {}}}),
            ('string-truncation', 'VAR slot,code:INTEGER short_text:STRING[1] long_text:STRING[8]',
             "slot=pick(early) IF early THEN long_text='Alpha' ELSE long_text='Zulu' ENDIF "
             'SET_STR_REG(slot,long_text,code) IF code<>0 THEN RETURN 0 ENDIF '
             'GET_STR_REG(pick(early),short_text,code) IF code<>0 THEN RETURN 0 ENDIF '
             "IF short_text='A' THEN RETURN 1 ENDIF IF short_text='Z' THEN RETURN 2 ENDIF RETURN 0",
             {'strings': {'count': 2, 'capacity': 3, 'values': {}}}),
            ('port-simulation', 'VAR active,bit_value:BOOLEAN slot,code:INTEGER',
             'slot=pick(early) SET_PORT_SIM(10,pick(early),early,code) IF code<>0 THEN RETURN 0 ENDIF '
             'GET_PORT_SIM(10,slot,active,code) IF (code<>0) OR NOT active THEN RETURN 0 ENDIF '
             'GET_PORT_VAL(10,slot,bit_value,code) IF code<>0 THEN RETURN 0 ENDIF '
             'CLR_PORT_SIM(10,slot,code) IF code<>0 THEN RETURN 0 ENDIF '
             'SET_PORT_VAL(10,slot,TRUE,code) IF code<>4 THEN RETURN 0 ENDIF '
             'IF bit_value THEN RETURN 1 ENDIF RETURN 2',
             {'ports': {'counts': {'DIN': 2}, 'type_codes': {'10': 'DIN'}}}),
            ('direct-digital-write', 'VAR sensed:BOOLEAN slot,code,trace:INTEGER',
             'trace=0 slot=pick(early) DOUT[port_cell(slot,trace)]=port_value_for(early,trace) '
             'GET_PORT_VAL(20,slot,sensed,code) '
             'IF (code<>0) OR (trace<>12) OR (sensed<>DOUT[slot]) THEN RETURN 0 ENDIF '
             'IF sensed THEN RETURN 1 ENDIF RETURN 2',
             {'ports': {'counts': {'DOUT': 2}, 'type_codes': {'20': 'DOUT'}}}),
            ('direct-group-and-analog', 'VAR slot:INTEGER',
             'slot=pick(early) GOUT[slot]=slot AOUT[pick(early)]=GOUT[slot]+0.25 '
             'IF GOUT[slot]<>TRUNC(AOUT[slot]) THEN RETURN 0 ENDIF RETURN GOUT[slot]',
             {'ports': {'counts': {'GOUT': 2, 'AOUT': 2}}}),
            ('direct-zero-based-read', 'VAR slot,code:INTEGER',
             'slot=pick(early) SET_PORT_SIM(10,0,slot=1,code) IF code<>0 THEN RETURN 0 ENDIF '
             'IF OPIN[0] THEN RETURN 1 ENDIF RETURN 2',
             {'ports': {'counts': {'OPIN': 1}, 'type_codes': {'10': 'OPIN'}}}),
        ):
            library = self.module(
                'LIB', routines=pick + 'ROUTINE port_cell(slot,trace:INTEGER):INTEGER '
                                      'BEGIN trace=trace*10+2 RETURN slot END port_cell '
                                      'ROUTINE port_value_for(early:BOOLEAN; trace:INTEGER):BOOLEAN '
                                      'BEGIN trace=trace*10+1 RETURN early END port_value_for '
                                      f'{signature} {storage} BEGIN visits=visits+1 {body} END slot_for',
            )
            for early, expected in ((True, 73), (False, 97)):
                with self.subTest(case=case, early=early):
                    target = self.folder / f'file-selector-bank-{case}-{early}.run.json'
                    files = {'data-a': {'hex': '2900000049000000'}, 'data-z': {'hex': '5300000061000000'}}
                    variables = [dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early)]
                    doc = create_project_document(
                        [main, library], target, entry='MAIN', discover=True,
                        context=dict(context, files=files, variables=variables),
                    )
                    report = doc['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [row['code'] for row in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('EARLY', 'required')])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['VISITS'], values['POSITION_AFTER'], values['RESULT']), (3, 4, expected))

    def test_linked_file_index_uses_named_scalar_transfers_in_a_loop(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    'READ bank[pick_file(early)](result) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR bank:ARRAY[2] OF FILE early:BOOLEAN result:INTEGER',
            'ROUTINE pick_file(early:BOOLEAN):INTEGER FROM LIB',
        )
        lib = self.module(
            'LIB', declarations='VAR named_slot:INTEGER',
            routines='ROUTINE change_cell(seed,cursor:INTEGER):INTEGER '
                     'BEGIN seed=99 cursor=2 RETURN cursor END change_cell '
                     'ROUTINE pick_file(early:BOOLEAN):INTEGER '
                     'VAR entries,statuses:ARRAY[2] OF INTEGER seed,cursor,code,chosen,probe,repeat_index:INTEGER '
                     'BEGIN entries[2]=93 statuses[1]=91 cursor=1 '
                     'IF early THEN seed=1 ELSE seed=2 ENDIF '
                     'repeat_index=1 WHILE repeat_index=1 DO '
                     "SET_VAR(entries[cursor],'','named_slot',seed,statuses[change_cell(seed,cursor)]) "
                     "GET_VAR(probe,'LIB','named_slot',chosen,code) repeat_index=2 ENDWHILE "
                     'IF (code=0) AND (entries[1]=probe) AND (entries[2]=93) AND (statuses[1]=91) '
                     'AND (statuses[2]=0) AND (seed=99) THEN RETURN chosen ENDIF RETURN 0 END pick_file',
        )
        for early, expected in ((True, 41), (False, 83)):
            with self.subTest(early=early):
                target = self.folder / f'named-scalar-in-selector-{early}.run.json'
                doc = create_project_document([main, lib], target, entry='MAIN', discover=True, context={
                    'files': {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}},
                    'variables': [dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('EARLY', 'required')])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                self.assertEqual(outcome['programs']['MAIN']['values']['RESULT'], expected)
                self.assertEqual(outcome['programs']['LIB']['values']['NAMED_SLOT'], 1 if early else 2)

    def test_linked_file_index_uses_a_captured_named_array_prefix(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    'READ bank[pick_file(early)](result) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR bank:ARRAY[2] OF FILE early:BOOLEAN result:INTEGER',
            'ROUTINE pick_file(early:BOOLEAN):INTEGER FROM LIB',
        )
        lib = self.module(
            'LIB', declarations='VAR stored:ARRAY[3] OF REAL',
            routines='ROUTINE erase_first(cell:INTEGER):INTEGER BEGIN cell=99 RETURN 1 END erase_first '
                     'ROUTINE pick_file(early:BOOLEAN):INTEGER '
                     'VAR seed,received:ARRAY[2] OF INTEGER entries,statuses:ARRAY[1] OF INTEGER '
                     'code,probe:INTEGER '
                     'BEGIN stored[3]=77.25 seed[2]=31 IF early THEN seed[1]=1 ELSE seed[1]=2 ENDIF '
                     "SET_VAR(entries[1],'','stored',seed,statuses[erase_first(seed[1])]) "
                     "GET_VAR(probe,'LIB','stored',received,code) "
                     'IF (code=0) AND (statuses[1]=0) AND (entries[1]=probe) AND (seed[1]=99) '
                     'AND (received[2]=31) AND (stored[3]=77.25) THEN RETURN received[1] ENDIF RETURN 0 END pick_file',
        )
        for early, expected in ((True, 41), (False, 83)):
            with self.subTest(early=early):
                target = self.folder / f'named-array-in-selector-{early}.run.json'
                doc = create_project_document([main, lib], target, entry='MAIN', discover=True, context={
                    'files': {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}},
                    'variables': [dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('EARLY', 'required')])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                self.assertEqual(outcome['programs']['MAIN']['values']['RESULT'], expected)
                self.assertEqual(outcome['programs']['LIB']['values']['STORED'], [1.0 if early else 2.0, 31.0, 77.25])

    def test_linked_file_index_keeps_saved_string_register_editable(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    'READ bank[slot_for()](result) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR bank:ARRAY[2] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' VAR message:STRING[4] code:INTEGER '
                            "BEGIN GET_STR_REG(1,message,code) IF code<>0 THEN RETURN 0 ENDIF "
                            "IF message='A' THEN RETURN 1 ENDIF RETURN 2 END slot_for",
        )
        files = {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}
        for message, expected in (('A', 41), ('Z', 83)):
            with self.subTest(message=message):
                target = self.folder / f'file-selector-register-input-{message}.run.json'
                doc = create_project_document(
                    [main, library], target, entry='MAIN', discover=True,
                    context=dict(files=files, strings={'count': 1, 'values': {'1': message}}),
                )
                report = doc['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [row['code'] for row in report['unresolved']])
                self.assertEqual([(row['kind'], row['path'], row['certainty']) for row in report['inputs']],
                                 [('string_register', '1', 'required')])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_index_branches_on_editable_direct_ports(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    'READ bank[slot_for()](result) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR bank:ARRAY[2] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        files = {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}
        for name, storage, body, ports, inputs, expected in (
            ('short-circuit', '',
             'IF OPIN[0] AND (NOT OPIN[0] AND OPIN[3]) THEN RETURN 0 ENDIF '
             'IF OPIN[0] OR OPIN[1] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'OPIN': 1}, 'values': {'OPIN': {'0': False, '1': False}}},
             {'OPIN[0]': 'required', 'OPIN[1]': 'conditional'}, 83),
            ('computed', '',
             'IF GIN[1]>=2 THEN RETURN 2 ENDIF '
             'IF DIN[GIN[1]+1]<>DIN[GIN[1]+1] THEN RETURN 0 ENDIF '
             'IF DIN[GIN[1]+1]=TRUE THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1}, 'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 1}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 41),
            ('modulo', '',
             'IF DIN[GIN[1] MOD 2+1]<>DIN[(GIN[1] MOD 2)+1] THEN RETURN 0 ENDIF '
             'IF DIN[GIN[1] MOD 2+1] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1}, 'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 123456789}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 41),
            ('signed-modulo', '',
             'IF DIN[1-(GIN[1] MOD -2)] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1}, 'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 123456788}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 83),
            ('mask', '',
             'IF DIN[((GIN[1]-100) AND 1)+1] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1}, 'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 87}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 41),
            ('repeated-address-and', '',
             'IF (DIN[GIN[1] MOD 2+1] AND NOT DIN[(GIN[1] MOD 2)+1]) AND DIN[3] THEN RETURN 0 ENDIF '
             'IF DIN[GIN[1] MOD 2+1] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1}, 'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 123456789}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 41),
            ('repeated-address-or', '',
             'IF NOT (DIN[GIN[1] MOD 2+1] OR (DIN[(GIN[1] MOD 2)+1]=FALSE)) THEN RETURN 0 ENDIF '
             'IF DIN[GIN[1] MOD 2+1] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1}, 'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 123456788}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 83),
            ('comparison-then-test', '',
             'IF (DIN[GIN[1] MOD 2+1]=DIN[(GIN[1] MOD 2)+1]) AND '
             '(DIN[GIN[1] MOD 2+1] AND NOT DIN[GIN[1] MOD 2+1]) THEN RETURN 0 ENDIF '
             'IF DIN[GIN[1] MOD 2+1] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1}, 'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 123456789}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 41),
            ('capture-from-pair', '',
             'DOUT[1]=TRUE IF (DIN[GIN[1] MOD 2+1]=DOUT[1]) AND NOT DIN[(GIN[1] MOD 2)+1] THEN RETURN 0 ENDIF '
             'IF DIN[GIN[1] MOD 2+1] THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GIN': 1, 'DOUT': 1},
              'values': {'DIN': {'1': False, '2': True}, 'GIN': {'1': 123456789}}},
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 41),
            ('integer-then-comparison', '',
             'IF (GIN[GIN[1] MOD 2+2]<1) AND (GIN[GIN[1] MOD 2+2]<>0) THEN RETURN 0 ENDIF '
             'IF GIN[GIN[1] MOD 2+2]=0 THEN RETURN 1 ENDIF RETURN 2',
             {'counts': {'GIN': 3}, 'values': {'GIN': {'1': 123456788, '2': 0, '3': 3}}},
             {'GIN[1]': 'required', 'GIN[2]': 'conditional', 'GIN[3]': 'conditional'}, 41),
            ('reselect-after-write', 'VAR code:INTEGER',
             'SET_PORT_SIM(10,1,TRUE,code) SET_PORT_SIM(10,2,FALSE,code) '
             'IF DIN[GOUT[1] MOD 2+1] THEN GOUT[1]=1 ELSE GOUT[1]=1 ENDIF '
             'IF DIN[GOUT[1] MOD 2+1] THEN RETURN 0 ENDIF RETURN 2',
             {'counts': {'DIN': 2, 'GOUT': 1}, 'type_codes': {'10': 'DIN'}, 'values': {'GOUT': {'1': 0}}},
             {'GOUT[1]': 'required'}, 83),
            ('group-select', '',
             'SELECT GIN[1] OF CASE(-1): RETURN 0 CASE(0): RETURN 1 ELSE: RETURN 2 ENDSELECT',
             {'counts': {'GIN': 1}, 'values': {'GIN': {'1': 4}}}, {'GIN[1]': 'required'}, 83),
            ('bounded-transfer', 'VAR sampled:INTEGER',
             'IF GIN[1]>=2 THEN RETURN 2 ENDIF '
             'GOUT[GIN[1]+1]=GIN[1] sampled=GIN[GIN[1]+2] '
             'SELECT sampled OF CASE(-1): RETURN 0 CASE(0): RETURN 1 ELSE: RETURN 2 ENDSELECT',
             {'counts': {'GIN': 3, 'GOUT': 2}, 'values': {'GIN': {'1': 0, '2': 0, '3': 5}}},
             {'GIN[1]': 'required', 'GIN[2]': 'conditional', 'GIN[3]': 'conditional'}, 41),
        ):
            with self.subTest(name=name):
                library = self.module('LIB', routines=f'{signature} {storage} BEGIN {body} END slot_for')
                target = self.folder / f'file-selector-port-guard-{name}.run.json'
                doc = create_project_document(
                    [main, library], target, entry='MAIN', discover=True, context=dict(ports=ports, files=files),
                )
                report = doc['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path']: row['certainty'] for row in report['inputs']}, inputs)
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_index_leaves_invalid_direct_port_address_partial(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for()]('RB','payload') CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE', signature + ' FROM LIB',
        )
        library = self.module('LIB', routines=signature + ' BEGIN DOUT[3]=ON RETURN 1 END slot_for')
        doc = self.create(main, library, discover=True, context=dict(
            files={'payload': {'hex': '29000000'}}, ports={'counts': {'DOUT': 2}},
        ))
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('outside its explicit bank', result['error']['message'].lower())

    def test_linked_file_index_leaves_a_possible_invalid_port_address_partial(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') READ bank[slot_for()](result) CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' VAR sensed:BOOLEAN BEGIN IF GIN[1]>1 THEN RETURN 1 ENDIF '
                            'sensed=DIN[GIN[1]] IF sensed THEN RETURN 1 ENDIF RETURN 0 END slot_for',
        )
        context = dict(files={'payload': {'hex': '29000000'}},
                       ports={'counts': {'DIN': 1, 'GIN': 1}, 'values': {'DIN': {'1': True}, 'GIN': {'1': 1}}})
        doc = self.create(main, library, discover=True, context=context)
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_requires_safe_arithmetic_before_port_projection(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') READ bank[slot_for()](result) CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        context = dict(files={'payload': {'hex': '29000000'}},
                       ports={'counts': {'DIN': 25, 'GIN': 2},
                              'values': {'DIN': {'1': True, '2': True}, 'GIN': {'1': 1, '2': 1}}})
        for name, index in (
            ('overflow', '((GIN[1]+2) MOD 2)+1'),
            ('divisor', 'GIN[1] MOD (GIN[2] AND 1)+1'),
            ('address', 'GIN[1] MOD 2'),
            ('analysis-limit', 'GIN[1] MOD 25+1'),
        ):
            with self.subTest(name=name):
                library = self.module(
                    'LIB', routines=f'{signature} BEGIN IF DIN[{index}] THEN RETURN 1 ENDIF RETURN 0 END slot_for',
                )
                target = self.folder / f'port-arithmetic-{name}.run.json'
                doc = create_project_document([main, library], target, entry='MAIN', discover=True, context=context)
                self.assertFalse(doc['inputs']['template']['discovery']['complete'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_preserves_saved_port_guard_values(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    'READ bank[slot_for()](result) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR bank:ARRAY[2] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        files = {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}
        for name, storage, body, required in (
            ('short-circuit', 'VAR saved:BOOLEAN',
             'saved=DIN[GIN[1] MOD 2+1] AND (NOT DIN[(GIN[1] MOD 2)+1] AND DIN[3]) '
             'IF saved THEN RETURN 0 ENDIF saved=DIN[GIN[1] MOD 2+1] '
             'IF saved THEN RETURN 1 ENDIF RETURN 2',
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}),
            ('array-destination', 'VAR flags:ARRAY[2] OF BOOLEAN slot:INTEGER',
             'slot=GIN[1] MOD 2+1 flags[slot]=DIN[GIN[1] MOD 2+1] '
             'SELECT flags[slot] OF CASE(TRUE): RETURN 1 ELSE: RETURN 2 ENDSELECT',
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}),
            ('record-field', 'VAR cell:port_flag_t',
             'cell.ready=DIN[GIN[1] MOD 2+1] IF cell.ready THEN RETURN 1 ENDIF RETURN 2',
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}),
            ('direct-select', '',
             'SELECT (DIN[GIN[1] MOD 2+1] AND NOT DIN[(GIN[1] MOD 2)+1]) OR DIN[GIN[1] MOD 2+1] OF '
             'CASE(TRUE): RETURN 1 CASE(TRUE): RETURN 0 ELSE: RETURN 2 ENDSELECT',
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}),
            ('snapshot', 'VAR saved:BOOLEAN',
             'DOUT[1]=FALSE DOUT[2]=TRUE saved=DOUT[GOUT[1] MOD 2+1] '
             'GOUT[1]=0 DOUT[2]=FALSE IF saved THEN RETURN 1 ENDIF RETURN 2',
             {'GOUT[1]': 'required'}),
        ):
            library = self.module(
                'LIB', declarations='TYPE port_flag_t=STRUCTURE ready:BOOLEAN ENDSTRUCTURE',
                routines=f'{signature} {storage} BEGIN {body} END slot_for',
            )
            for odd, expected in ((True, 41), (False, 83)):
                with self.subTest(name=name, odd=odd):
                    ports = {
                        'counts': {'GIN': 1, 'DIN': 2, 'DOUT': 2, 'GOUT': 1},
                        'values': {'GIN': {'1': 123456788 + odd}, 'DIN': {'1': False, '2': True}, 'GOUT': {'1': int(odd)}},
                    }
                    target = self.folder / f'saved-port-{name}-{odd}.run.json'
                    doc = create_project_document(
                        [main, library], target, entry='MAIN', discover=True, context=dict(ports=ports, files=files),
                    )
                    report = doc['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], {row['code'] for row in report['unresolved']})
                    self.assertEqual({row['path']: row['certainty'] for row in report['inputs']}, required)
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_saved_port_guard_keeps_selected_file_across_child_pause(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                   "WAIT FOR PAUSE PROGRAM[2] DOUT[1]=TRUE DOUT[2]=FALSE CONT_TASK('CHILD',s)")
        child = self.module(
            'CHILD', 'ready=DOUT[GIN[1] MOD 2+1] '
                     "IF ready THEN OPEN FILE left_file('RB','data-a') "
                     "ELSE OPEN FILE right_file('RB','data-z') ENDIF PAUSE "
                     'IF ready THEN READ left_file(result) CLOSE FILE left_file '
                     'ELSE READ right_file(result) CLOSE FILE right_file ENDIF',
            'VAR ready:BOOLEAN left_file,right_file:FILE result:INTEGER',
        )
        for odd, expected in ((True, 41), (False, 83)):
            with self.subTest(odd=odd):
                target = self.folder / f'saved-port-child-{odd}.run.json'
                ports = {'counts': {'DOUT': 2, 'GIN': 1},
                         'values': {'GIN': {'1': 123456788 + odd}, 'DOUT': {'1': False, '2': True}}}
                files = {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}
                doc = create_project_document(
                    [main, child], target, entry='MAIN', discover=True, context=dict(ports=ports, files=files),
                )
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'GIN[1]', 'DOUT[1]', 'DOUT[2]'})
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_linked_saved_port_guard_does_not_prove_a_live_port_unchanged_after_pause(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                   "WAIT FOR PAUSE PROGRAM[2] DOUT[1]=FALSE CONT_TASK('CHILD',s)")
        child = self.module(
            'CHILD', "ready=DOUT[1] IF ready THEN OPEN FILE stream('RB','data') ENDIF PAUSE "
                     'IF ready THEN READ stream(result) CLOSE FILE stream ENDIF '
                     'IF ready AND NOT DOUT[1] THEN READ stream(result) ENDIF',
            'VAR ready:BOOLEAN stream:FILE result:INTEGER',
        )
        files = {'data': {'hex': '29000000'}}
        ports = {'counts': {'DOUT': 1}, 'values': {'DOUT': {'1': True}}}
        doc = self.create(main, child, discover=True, context=dict(ports=ports, files=files))
        report = doc['inputs']['template']['discovery']
        self.assertTrue(any(row['code'] in {'file-state', 'file-transport', 'input-stream'}
                            and row['location']['program'] == 'CHILD' for row in report['unresolved']),
                        report['unresolved'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('FILE is not open', result['error']['message'])

    def test_linked_saved_port_guard_keeps_possible_invalid_destination_partial(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') READ bank[slot_for()](result) CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' VAR flags:ARRAY[1] OF BOOLEAN slot:INTEGER '
                            'BEGIN slot=GIN[1] MOD 2 flags[slot]=DIN[1] '
                            'IF flags[1] THEN RETURN 1 ENDIF RETURN 0 END slot_for',
        )
        context = dict(files={'payload': {'hex': '29000000'}},
                       ports={'counts': {'DIN': 1, 'GIN': 1},
                              'values': {'DIN': {'1': True}, 'GIN': {'1': 123456789}}})
        doc = self.create(main, library, discover=True, context=context)
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_tracks_dynamic_boolean_case_labels(self):
        signature = 'ROUTINE slot_for(trace:INTEGER):INTEGER'
        main = self.module(
            'MAIN', "trace=0 OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    'READ bank[slot_for(trace)](result) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR bank:ARRAY[2] OF FILE result,trace:INTEGER', signature + ' FROM LIB',
        )
        files = {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}
        for name, helpers, body, bank_reads, expected_trace in (
            ('selector-snapshot',
             'ROUTINE first_label(trace:INTEGER):BOOLEAN '
             'BEGIN trace=trace*10+1 DOUT[1]=FALSE DOUT[2]=FALSE RETURN TRUE END first_label '
             'ROUTINE last_label(trace:INTEGER):BOOLEAN BEGIN trace=trace*10+2 RETURN TRUE END last_label',
             'SELECT (DOUT[GIN[1] MOD 2+1] AND NOT DOUT[(GIN[1] MOD 2)+1]) OR DOUT[GIN[1] MOD 2+1] OF '
             'CASE(first_label(trace)): RETURN 1 CASE(DOUT[GIN[1] MOD 2+1]): RETURN 2 '
             'CASE(last_label(trace)): RETURN 0 ELSE: RETURN 0 ENDSELECT',
             {'GIN[1]': 'required', 'DOUT[1]': 'conditional', 'DOUT[2]': 'conditional'}, 12),
            ('computed-labels',
             'ROUTINE last_label(trace:INTEGER):BOOLEAN BEGIN trace=trace*10+2 RETURN FALSE END last_label',
             'SELECT TRUE OF CASE((DIN[GIN[1] MOD 2+1] AND NOT DIN[(GIN[1] MOD 2)+1]) AND DIN[3]): RETURN 0 '
             'CASE(DIN[GIN[1] MOD 2+1]): RETURN 1 CASE(last_label(trace)): RETURN 0 ELSE: RETURN 2 ENDSELECT',
             {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'}, 2),
        ):
            library = self.module('LIB', routines=f'{helpers} {signature} BEGIN {body} END slot_for')
            for odd, expected in ((True, 41), (False, 83)):
                with self.subTest(name=name, odd=odd):
                    ports = {'counts': {'GIN': 1, 'DIN': 2, 'DOUT': 2},
                             'values': {'GIN': {'1': 123456788 + odd}, 'DIN': {'1': False, '2': True},
                                        'DOUT': {'1': False, '2': True}}}
                    target = self.folder / f'boolean-case-{name}-{odd}.run.json'
                    doc = create_project_document(
                        [main, library], target, entry='MAIN', discover=True, context=dict(ports=ports, files=files),
                    )
                    report = doc['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], {row['code'] for row in report['unresolved']})
                    self.assertEqual({row['path']: row['certainty'] for row in report['inputs']}, bank_reads)
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['RESULT'], values['TRACE']), (expected, expected_trace))

    def test_linked_entry_tracks_boolean_case_labels_through_memory_file_reads(self):
        main = self.module(
            'MAIN', "OPEN FILE left_file('RB','data-a') OPEN FILE right_file('RB','data-z') "
                    'SELECT TRUE OF CASE(DIN[GIN[1] MOD 2+1] AND NOT DIN[(GIN[1] MOD 2)+1]): result=unreachable '
                    'CASE(DIN[GIN[1] MOD 2+1]): READ left_file(result) ELSE: READ right_file(result) '
                    'ENDSELECT CLOSE FILE left_file CLOSE FILE right_file',
            'VAR left_file,right_file:FILE result,unreachable:INTEGER',
        )
        files = {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}
        for odd, expected in ((True, 41), (False, 83)):
            with self.subTest(odd=odd):
                ports = {'counts': {'GIN': 1, 'DIN': 2},
                         'values': {'GIN': {'1': 123456788 + odd}, 'DIN': {'1': False, '2': True}}}
                target = self.folder / f'entry-boolean-case-{odd}.run.json'
                doc = create_project_document([main], target, entry='MAIN', discover=True,
                                              context=dict(ports=ports, files=files))
                report = doc['inputs']['template']['discovery']
                self.assertTrue(report['complete'], {row['code'] for row in report['unresolved']})
                self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                                 {'GIN[1]': 'required', 'DIN[1]': 'conditional', 'DIN[2]': 'conditional'})
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_child_tracks_branch_continuations_without_file_operations(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        positive = 'n=17 PAUSE n=n+2'
        negative = 'n=29 PAUSE n=n+4'
        for placement, selection in (
            ('if', f'IF choose THEN {positive} ELSE {negative} ENDIF'),
            ('procedure', f'SELECT choose OF CASE(TRUE): {positive} ELSE: {negative} ENDSELECT'),
        ):
            procedure = placement == 'procedure'
            child = self.module(
                'CHILD', ('step ' if procedure else selection + ' ') +
                         'IF choose THEN result=n+left ELSE result=n+right ENDIF',
                'VAR choose:BOOLEAN n,result,left,right:INTEGER',
                f'ROUTINE step BEGIN {selection} END step' if procedure else '',
            )
            for choose, expected in ((True, 60), (False, 106)):
                with self.subTest(placement=placement, choose=choose):
                    variables = [
                        dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='CHILD', path='LEFT', type='INTEGER', value=41),
                        dict(program='CHILD', path='RIGHT', type='INTEGER', value=73),
                    ]
                    target = self.folder / f'scalar-pauses-{placement}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True,
                                                  context={'variables': variables})
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                                     {'CHOOSE': 'conditional', 'LEFT': 'conditional', 'RIGHT': 'conditional'})
                    results = runner.run_document(target)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual(results['programs']['CHILD']['values']['RESULT'], expected)

    def test_linked_child_keeps_files_through_mixed_arm_pauses(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        opened = 'early=TRUE READ left_file(first) PAUSE READ left_file(second)'
        alternate = 'early=FALSE READ right_file(first)'
        files = {'data-a': {'hex': '130000002900000049000000'}, 'data-z': {'hex': '170000003500000061000000'},
                 'gate': {'hex': ''}}
        for mode, setup, selection in (
            ('if', "IF choose THEN OPEN FILE gate('RB','gate') ENDIF ",
             f'IF NOT UNINIT(gate) THEN {opened} ELSE {alternate} ENDIF '),
            ('case', '',
             f'SELECT TRUE OF CASE(DOUT[GIN[1] MOD 2+1]): {opened} ELSE: {alternate} ENDSELECT '),
        ):
            child = self.module(
                'CHILD', "OPEN FILE left_file('RB','data-a') OPEN FILE right_file('RB','data-z') "
                         f'{setup}{selection}PAUSE '
                         'IF early THEN READ left_file(result) ELSE READ right_file(second) PAUSE '
                         'READ right_file(result) ENDIF CLOSE FILE left_file CLOSE FILE right_file '
                         'IF NOT UNINIT(gate) THEN CLOSE FILE gate ENDIF',
                'VAR choose,early:BOOLEAN left_file,right_file,gate:FILE first,second,result:INTEGER',
            )
            for odd, expected in ((True, (19, 41, 73)), (False, (23, 53, 97))):
                with self.subTest(mode=mode, odd=odd):
                    ports = {'counts': {'GIN': 1, 'DOUT': 2},
                             'values': {'GIN': {'1': 123456788 + odd}, 'DOUT': {'1': False, '2': True}}}
                    variables = [{'program': 'CHILD', 'path': 'CHOOSE', 'type': 'BOOLEAN', 'value': odd}]
                    target = self.folder / f'mixed-pause-{mode}-{odd}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True,
                                                  context=dict(ports=ports, files=files, variables=variables))
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling', 'task-wait', 'task-continuation',
                                      'task-wait', 'task-continuation'])
                    inputs = {'CHOOSE'} if mode == 'if' else {'GIN[1]', 'DOUT[1]', 'DOUT[2]'}
                    self.assertEqual({row['path'] for row in report['inputs']}, inputs)
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual(tuple(values[key] for key in ('FIRST', 'SECOND', 'RESULT')), expected)

    def test_linked_child_keeps_file_cursors_through_branch_loop_pauses(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        positive = 'FOR i=1 TO 2 DO READ left_file(samples[i]) PAUSE ENDFOR READ left_file(result)'
        negative = 'REPEAT i=i+1 READ right_file(samples[i]) PAUSE UNTIL i=2 READ right_file(result)'
        for style, selection in (
            ('if', f'IF DOUT[1] THEN {positive} ELSE {negative} ENDIF'),
            ('select', f'SELECT TRUE OF CASE(DOUT[1]): {positive} ELSE: {negative} ENDSELECT'),
        ):
            child = self.module(
                'CHILD', "OPEN FILE left_file('RB','data-a') OPEN FILE right_file('RB','data-z') "
                         f'i=0 {selection} CLOSE FILE left_file CLOSE FILE right_file',
                'VAR i,result:INTEGER samples:ARRAY[2] OF INTEGER left_file,right_file:FILE',
            )
            for choose, expected in ((True, (19, 41, 73)), (False, (23, 53, 97))):
                with self.subTest(style=style, choose=choose):
                    files = {'data-a': {'hex': '130000002900000049000000'},
                             'data-z': {'hex': '170000003500000061000000'}}
                    ports = {'counts': {'DOUT': 1}, 'values': {'DOUT': {'1': choose}}}
                    target = self.folder / f'loop-pauses-{style}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True,
                                                  context=dict(ports=ports, files=files))
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling', 'task-wait', 'task-continuation',
                                      'task-wait', 'task-continuation'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'DOUT[1]'})
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((*values['SAMPLES'], values['RESULT']), expected)

    def test_linked_child_keeps_file_cursors_and_using_bindings_across_pause(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "OPEN FILE stream('RB','data') chosen=1 "
                     'SELECT TRUE OF CASE(DOUT[1]): USING rows[chosen] DO '
                     'READ stream(first) chosen=2 PAUSE READ stream(second) total=first+second ENDUSING '
                     'ELSE: chosen=2 USING rows[chosen] DO READ stream(first) chosen=1 '
                     'PAUSE READ stream(second) total=first+second ENDUSING ENDSELECT CLOSE FILE stream',
            'TYPE reading_t=STRUCTURE first:INTEGER second:INTEGER ENDSTRUCTURE '
            'VAR chosen,total:INTEGER rows:ARRAY[2] OF reading_t stream:FILE',
        )
        for choose, index in ((True, 0), (False, 1)):
            with self.subTest(choose=choose):
                files = {'data': {'hex': '1300000029000000'}}
                ports = {'counts': {'DOUT': 1}, 'values': {'DOUT': {'1': choose}}}
                target = self.folder / f'using-pauses-{choose}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True,
                                              context=dict(ports=ports, files=files))
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'DOUT[1]'})
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['TOTAL'], 60)
                rows = values['ROWS']
                self.assertEqual(rows[index], {'FIRST': 19, 'SECOND': 41})
                self.assertEqual(rows[1 - index], {'FIRST': {'uninitialized': True},
                                                  'SECOND': {'uninitialized': True}})

    def test_linked_child_branch_loop_keeps_a_missed_pause_unresolved(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2]",
        )
        child = self.module(
            'CHILD', "OPEN FILE stream('RB','data') "
                     'IF DOUT[1] THEN FOR i=1 TO 2 DO READ stream(n) PAUSE ENDFOR '
                     'ELSE REPEAT READ stream(n) PAUSE UNTIL TRUE ENDIF CLOSE FILE stream',
            'VAR stream:FILE i,n:INTEGER',
        )
        context = dict(files={'data': {'hex': '1300000029000000'}},
                       ports={'counts': {'DOUT': 1}, 'values': {'DOUT': {'1': False}}})
        doc = self.create(main, child, discover=True, context=context)
        codes = [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']]
        self.assertIn('condition-source', codes)
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('Scheduler cycle budget exceeded', result['error']['message'])

    def test_linked_child_mixed_pauses_leave_unreachable_second_wait_partial(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2]",
        )
        child = self.module(
            'CHILD', "OPEN FILE stream('RB','data') SELECT TRUE OF CASE(DOUT[1]): PAUSE "
                     'ELSE: n=17 ENDSELECT PAUSE READ stream(n) CLOSE FILE stream',
            'VAR stream:FILE n:INTEGER',
        )
        context = dict(files={'data': {'hex': '29000000'}},
                       ports={'counts': {'DOUT': 1}, 'values': {'DOUT': {'1': False}}})
        doc = self.create(main, child, discover=True, context=context)
        codes = [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']]
        self.assertIn('condition-source', codes)
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('Scheduler cycle budget exceeded', result['error']['message'])

    def test_linked_child_keeps_boolean_case_file_choices_across_pause(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                   "WAIT FOR PAUSE PROGRAM[2] DOUT[1]=TRUE DOUT[2]=FALSE CONT_TASK('CHILD',s)")
        child = self.module(
            'CHILD', 'SELECT TRUE OF '
                     'CASE(DOUT[GIN[1] MOD 2+1] AND NOT DOUT[(GIN[1] MOD 2)+1]): result=unreachable '
                     "CASE(DOUT[GIN[1] MOD 2+1]): ready=TRUE OPEN FILE left_file('RB','data-a') "
                     "ELSE: ready=FALSE OPEN FILE right_file('RB','data-z') ENDSELECT PAUSE "
                     'IF ready THEN READ left_file(result) CLOSE FILE left_file '
                     'ELSE READ right_file(result) CLOSE FILE right_file ENDIF',
            'VAR ready:BOOLEAN left_file,right_file:FILE result,unreachable:INTEGER',
        )
        files = {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}
        for odd, expected in ((True, 41), (False, 83)):
            with self.subTest(odd=odd):
                ports = {'counts': {'GIN': 1, 'DOUT': 2},
                         'values': {'GIN': {'1': 123456788 + odd}, 'DOUT': {'1': False, '2': True}}}
                target = self.folder / f'child-boolean-case-{odd}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True,
                                              context=dict(ports=ports, files=files))
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'GIN[1]', 'DOUT[1]', 'DOUT[2]'})
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_linked_file_index_keeps_failing_boolean_case_labels_visible_after_match(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') READ bank[slot_for()](result) CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' BEGIN SELECT DIN[GIN[1] MOD 2+1] OF '
                            'CASE(TRUE): RETURN 1 CASE(DIN[3]): RETURN 1 ELSE: RETURN 1 ENDSELECT END slot_for',
        )
        context = dict(files={'payload': {'hex': '29000000'}},
                       ports={'counts': {'DIN': 2, 'GIN': 1},
                              'values': {'DIN': {'1': True, '2': True}, 'GIN': {'1': 123456789}}})
        doc = self.create(main, library, discover=True, context=context)
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('outside its bank', result['error']['message'].lower())

    def test_linked_file_index_keeps_different_computed_port_guards_independent(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') READ bank[slot_for()](result) CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' BEGIN IF DIN[GIN[1] MOD 2+1] AND '
                            'NOT DIN[(GIN[1]+1) MOD 2+1] THEN RETURN 0 ENDIF RETURN 1 END slot_for',
        )
        context = dict(files={'payload': {'hex': '29000000'}},
                       ports={'counts': {'DIN': 2, 'GIN': 1},
                              'values': {'DIN': {'1': True, '2': True}, 'GIN': {'1': 123456788}}})
        doc = self.create(main, library, discover=True, context=context)
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_uses_named_memory_operations(self):
        signature = 'ROUTINE slot_for(early:BOOLEAN; probe:FILE; visits:INTEGER):INTEGER'
        pick = 'ROUTINE pick(early:BOOLEAN):INTEGER BEGIN IF early THEN RETURN 1 ENDIF RETURN 2 END pick '
        receiver = 'bank[slot_for(early,probe,visits)]'
        main = self.module(
            'MAIN', "visits=0 OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    f'SET_FILE_POS({receiver},4,s) position_after=GET_FILE_POS({receiver}) READ {receiver}(result) '
                    'CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR early:BOOLEAN probe:FILE bank:ARRAY[2] OF FILE visits,s,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, helpers, storage, body in (
            ('copy-rename-delete', '', 'VAR code,chosen:INTEGER',
             "CHECK_NAME('source.bin',code) IF code<>2 THEN RETURN 0 ENDIF "
             "OPEN FILE probe('WB','source.bin') WRITE probe(pick(early)) CLOSE FILE probe "
             "COPY_FILE('source.bin','stage.bin',FALSE,FALSE,code) IF code<>0 THEN RETURN 0 ENDIF "
             "RENAME_FILE('stage.bin','view.bin',FALSE,code) IF code<>0 THEN RETURN 0 ENDIF "
             "OPEN FILE probe('RB','view.bin') READ probe(chosen) CLOSE FILE probe "
             "DELETE_FILE('view.bin',FALSE,code) IF code<>0 THEN RETURN 0 ENDIF RETURN chosen"),
            ('list-page', "ROUTINE get_name(early:BOOLEAN):STRING[18] BEGIN "
             "IF early THEN RETURN 'sel-first.bin' ENDIF RETURN 'sel-second.bin' END get_name ",
             'VAR chosen,code,n:INTEGER names:ARRAY[2] OF STRING[18] scratch_name:STRING[18]',
             "scratch_name=get_name(early) OPEN FILE probe('WB',scratch_name) WRITE probe(pick(early)) CLOSE FILE probe "
             "names[2]='unchanged' FILE_LIST('sel-*.bin',0,0,names,n,code) "
             "IF (code<>0) OR (n<>1) OR (names[2]<>'unchanged') THEN RETURN 0 ENDIF "
             "OPEN FILE probe('RB',names[1]) READ probe(chosen) CLOSE FILE probe "
             "DELETE_FILE(scratch_name,FALSE,code) IF code<>0 THEN RETURN 0 ENDIF RETURN chosen"),
            ('move-print', '', 'VAR code,chosen:INTEGER',
             "OPEN FILE probe('WO','RD:jobs/choice.txt') WRITE probe(pick(early)::2,CR) CLOSE FILE probe "
             "MOVE_FILE('RD:jobs/choice.txt',code) IF code<>0 THEN RETURN 0 ENDIF "
             "PRINT_FILE('FR:jobs/choice.txt',FALSE,code) IF code<>0 THEN RETURN 0 ENDIF "
             "OPEN FILE probe('RO','FR:jobs/choice.txt') READ probe(chosen::2,CR) CLOSE FILE probe "
             "DELETE_FILE('FR:jobs/choice.txt',FALSE,code) IF code<>0 THEN RETURN 0 ENDIF RETURN chosen"),
            ('compare-report', '', 'VAR count,code:INTEGER',
             "OPEN FILE probe('WB','left.bin') WRITE probe(1::2) CLOSE FILE probe "
             "OPEN FILE probe('WB','right.bin') WRITE probe(pick(early)::2) CLOSE FILE probe "
             "OPEN FILE probe('WB','report.bin') COMPARE_FILE('left.bin','right.bin',probe,FALSE,count,code) "
             'IF (code<>0) OR (GET_FILE_POS(probe)=0) THEN RETURN 0 ENDIF CLOSE FILE probe RETURN count+1'),
        ):
            library = self.module(
                'LIB', routines=f'{pick} {helpers} {signature} {storage} BEGIN visits=visits+1 {body} END slot_for',
            )
            for early, expected in ((True, 73), (False, 97)):
                with self.subTest(case=case, early=early):
                    target = self.folder / f'file-selector-named-{case}-{early}.run.json'
                    files = {'data-a': {'hex': '2900000049000000'}, 'data-z': {'hex': '5300000061000000'}}
                    variables = [dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early)]
                    doc = create_project_document(
                        [main, library], target, entry='MAIN', discover=True, context=dict(files=files, variables=variables),
                    )
                    report = doc['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [row['code'] for row in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('EARLY', 'required')])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['VISITS'], values['POSITION_AFTER'], values['RESULT']), (3, 4, expected))

    def test_linked_file_index_keeps_named_outcomes_with_their_files(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','data-a') OPEN FILE bank[2]('RB','data-z') "
                    "IF early THEN OPEN FILE seed('WB','preferred.bin') WRITE seed(1) CLOSE FILE seed ENDIF "
                    'mark=separator() READ bank[slot_for()](result) CLOSE FILE bank[1] CLOSE FILE bank[2]',
            'VAR early:BOOLEAN seed:FILE bank:ARRAY[2] OF FILE mark,result:INTEGER',
            'ROUTINE separator:INTEGER BEGIN RETURN 0 END separator ' + signature + ' FROM LIB',
        )
        for case, storage, body in (
            ('optional-copy', 'VAR code,chosen:INTEGER probe:FILE',
             "COPY_FILE('preferred.bin','selected.bin',FALSE,FALSE,code) "
             "IF code=0 THEN OPEN FILE probe('RB','selected.bin') READ probe(chosen) CLOSE FILE probe RETURN chosen ENDIF "
             'RETURN 2'),
            ('optional-list', 'VAR names:ARRAY[2] OF STRING[24] n,code,chosen:INTEGER probe:FILE',
             "FILE_LIST('preferred*.bin',0,0,names,n,code) IF code<>0 THEN RETURN 0 ENDIF "
             "IF n=1 THEN OPEN FILE probe('RB',names[1]) READ probe(chosen) CLOSE FILE probe RETURN chosen ENDIF "
             'RETURN 2'),
        ):
            library = self.module('LIB', routines=f'{signature} {storage} BEGIN {body} END slot_for')
            target = self.folder / f'file-selector-named-{case}.run.json'
            doc = create_project_document(
                [main, library], target, entry='MAIN', discover=True,
                context={'files': {'data-a': {'hex': '29000000'}, 'data-z': {'hex': '53000000'}}},
            )
            report = doc['inputs']['template']['discovery']
            self.assertTrue(report['complete'], [row['code'] for row in report['unresolved']])
            self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('EARLY', 'required')])
            for early, expected in ((True, 41), (False, 83)):
                with self.subTest(case=case, early=early):
                    runner.save_input_value(target, ('variable', 'MAIN', 'EARLY'), 'BOOLEAN', json.dumps(early),
                                            expected=target.read_bytes())
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_index_preserves_structured_selector_facts(self):
        signature = 'ROUTINE slot_for(value:STRING[4]; count:INTEGER):INTEGER'
        choose_limit = "IF value='A' THEN remaining=1 ELSE remaining=2 ENDIF"
        for kind, routine in (
            ('select', signature + " VAR first:STRING[4] selected:INTEGER BEGIN count=count+1 first='A' "
             "SELECT value OF CASE(first): selected=1 CASE('A','B'): selected=2 ELSE: selected=2 ENDSELECT "
             "RETURN selected END slot_for"),
            ('select_call', "ROUTINE mark(count:INTEGER):STRING[4] BEGIN count=count+1 RETURN 'A' END mark "
             + signature + " BEGIN SELECT value OF CASE(mark(count)): RETURN 1 CASE('A','B'): RETURN 2 "
             "ELSE: RETURN 2 ENDSELECT END slot_for"),
            ('for', signature + ' VAR remaining,selected,i:INTEGER BEGIN count=count+1 selected=0 '
             + choose_limit + ' FOR i=1 TO remaining DO selected=selected+1 ENDFOR RETURN selected END slot_for'),
            ('while', signature + ' VAR remaining,selected:INTEGER BEGIN count=count+1 selected=0 '
             + choose_limit + ' WHILE remaining>0 DO remaining=remaining-1 selected=selected+1 ENDWHILE '
             'RETURN selected END slot_for'),
            ('repeat', signature + ' VAR remaining,selected:INTEGER BEGIN count=count+1 selected=0 '
             + choose_limit + ' REPEAT remaining=remaining-1 selected=selected+1 UNTIL remaining=0 '
             'RETURN selected END slot_for'),
        ):
            receiver = 'bank[slot_for(tag,visits)]'
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                'VAR tag:STRING[4] bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module('LIB', routines=routine)
            for tag in ('A', 'Z'):
                with self.subTest(kind=kind, tag=tag):
                    doc = self.folder / f'file-index-{kind}-{tag}.run.json'
                    variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)]
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True,
                        context=dict(variables=variables, files={'payload': {'hex': '2900000049000000'}}),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_preserves_data_result_branches_in_selector(self):
        record = 'TYPE pick_t=STRUCTURE selected:INTEGER ENDSTRUCTURE'
        record_builder = ('ROUTINE make_record(value:STRING[4]; trace:INTEGER):pick_t VAR data:pick_t '
                          "BEGIN trace=trace+1 IF value='A' THEN data.selected=1 RETURN data ENDIF "
                          'data.selected=2 RETURN data END make_record')
        array_signature = 'ROUTINE make_row(value:STRING[4]; trace:INTEGER):ARRAY[2] OF INTEGER'
        array_builder = (array_signature + ' VAR data:ARRAY[2] OF INTEGER BEGIN trace=trace+1 data[2]=7 '
                         "IF value='A' THEN data[1]=1 RETURN data ENDIF data[1]=2 RETURN data END make_row")
        array_length_builder = (
            'ROUTINE make_sized(value:STRING[4]; trace:INTEGER):ARRAY OF INTEGER '
            'VAR small:ARRAY[1] OF INTEGER large:ARRAY[2] OF INTEGER BEGIN trace=trace+1 '
            "IF value='A' THEN small[1]=1 RETURN small ENDIF large[1]=1 large[2]=2 RETURN large END make_sized"
        )
        for case, types, builder, expression in (
            ('linked-array', '', array_builder, None),
            ('array-element', '', array_builder, 'make_row(value,trace)[1]'),
            ('record-field', record, record_builder, 'make_record(value,trace).selected'),
            ('record-argument', record, record_builder + ' ROUTINE get_slot(data:pick_t):INTEGER '
             'BEGIN RETURN data.selected END get_slot', 'get_slot(make_record(value,trace))'),
            ('array-length', '', array_length_builder, 'ARRAY_LEN(make_sized(value,trace))'),
        ):
            if expression is None:
                signature = array_signature
                receiver = 'bank[make_row(tag,visits)[1]]'
            else:
                signature = 'ROUTINE slot_for(value:STRING[4]; trace:INTEGER):INTEGER'
                receiver = 'bank[slot_for(tag,visits)]'
                builder += f' {signature} BEGIN RETURN {expression} END slot_for'
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                'VAR tag:STRING[4] bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module('LIB', declarations=types, routines=builder)
            for tag in ('A', 'Z'):
                with self.subTest(case=case, tag=tag):
                    doc = self.folder / f'file-selector-result-{case}-{tag}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                                   files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_tracks_path_lengths_and_node_edits(self):
        types = ('TYPE pick_t=STRUCTURE enabled:BOOLEAN ENDSTRUCTURE '
                 'TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'TYPE source_t=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'TYPE route_t=PATH NODEDATA=node_t real_route_t=PATH NODEDATA=source_t '
                 'TYPE routes_t=ARRAY[2] OF route_t')
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']]]]
        signature = 'ROUTINE slot_for(settings:pick_t; visits:INTEGER):INTEGER'
        pick = ('ROUTINE pick(settings:pick_t):INTEGER BEGIN USING settings DO '
                'IF enabled THEN RETURN 1 ENDIF RETURN 2 ENDUSING END pick')
        receiver = 'bank[slot_for(settings,visits)]'
        main = self.module(
            'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                    f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
            types + ' VAR settings:pick_t bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, helpers, locals_, body in (
            ('local-length', '', 'VAR route:route_t code:INTEGER',
             'APPEND_NODE(route,code) IF NOT settings.enabled THEN APPEND_NODE(route,code) ENDIF RETURN PATH_LEN(route)'),
            ('selected-length', pick, 'VAR items:ARRAY[2] OF route_t code:INTEGER',
             'APPEND_NODE(items[1],code) APPEND_NODE(items[2],code) APPEND_NODE(items[2],code) '
             'RETURN PATH_LEN(items[pick(settings)+0])'),
            ('insert-delete', '', 'VAR route:route_t code:INTEGER',
             'APPEND_NODE(route,code) INSERT_NODE(route,1,code) '
             'IF settings.enabled THEN DELETE_NODE(route,1,code) ENDIF RETURN PATH_LEN(route)'),
            ('edit-status', '', 'VAR route:route_t code:INTEGER',
             'APPEND_NODE(route,code) IF settings.enabled THEN INSERT_NODE(route,3,code) '
             'IF code<>2 THEN RETURN 0 ENDIF ELSE INSERT_NODE(route,2,code) '
             'IF code<>0 THEN RETURN 0 ENDIF ENDIF RETURN PATH_LEN(route)'),
            ('borrowed-edit', pick + ' ROUTINE grow(v:route_t; n:INTEGER) VAR code:INTEGER '
             'BEGIN APPEND_NODE(v,code) n=PATH_LEN(v) END grow',
             'VAR items:ARRAY[2] OF route_t code,n:INTEGER',
             'APPEND_NODE(items[2],code) grow(items[pick(settings)+0],n) RETURN n'),
            ('computed-edit', pick, 'VAR items:ARRAY[2] OF route_t code:INTEGER codes:ARRAY[2] OF INTEGER',
             'APPEND_NODE(items[2],code) APPEND_NODE(items[pick(settings)+0],codes[pick(settings)]) '
             'IF codes[pick(settings)]<>0 THEN RETURN 0 ENDIF RETURN PATH_LEN(items[pick(settings)])'),
            ('seeded-append', '', 'VAR route:route_t item:node_t code:INTEGER',
             'item.amount=1 IF NOT settings.enabled THEN item.amount=2 ENDIF '
             'APPEND_NODE(route,item,code) IF code<>0 THEN RETURN 0 ENDIF RETURN route[1].amount'),
            ('converted-insert', 'ROUTINE allow(source:source_t):BOOLEAN BEGIN source.amount=9.0 RETURN TRUE END allow',
             'VAR route:route_t seed:source_t code:INTEGER',
             'seed.amount=1.75 IF NOT settings.enabled THEN seed.amount=2.75 ENDIF '
             'INSERT_NODE(route,PATH_LEN(route)+1,seed,code,allow(seed)) '
             'IF (code<>0) OR (seed.amount<>9.0) THEN RETURN 0 ENDIF RETURN route[1].amount'),
            ('node-size', pick, 'VAR items:ARRAY[2] OF route_t slot:INTEGER',
             'slot=pick(settings) IF NODE_SIZE(items[slot])<>4 THEN RETURN 0 ENDIF RETURN slot'),
            ('reversed-copy', pick, 'VAR origin,dest:route_t item:node_t code:INTEGER',
             'item.amount=1 APPEND_NODE(origin,item,code) item.amount=2 APPEND_NODE(origin,item,code) '
             'COPY_PATH(origin,pick(settings)+0,1,dest,code) '
             'IF code<>0 THEN RETURN 0 ENDIF RETURN dest[1].amount'),
            ('borrowed-conversion', pick + ' ROUTINE move_rows(origin:real_route_t; dest:route_t; slot:INTEGER) '
             'VAR code:INTEGER BEGIN COPY_PATH(origin,slot,slot,dest,code,TRUE) END move_rows',
             'VAR origin:real_route_t dest:route_t item:source_t code:INTEGER',
             'item.amount=1.75 APPEND_NODE(origin,item,code) item.amount=2.75 APPEND_NODE(origin,item,code) '
             'move_rows(origin,dest,pick(settings)) RETURN dest[1].amount'),
            ('rejected-copy', '', 'VAR origin,dest:route_t item:node_t code:INTEGER',
             'item.amount=1 IF NOT settings.enabled THEN item.amount=2 ENDIF APPEND_NODE(dest,item,code) '
             'COPY_PATH(origin,1,1,dest,code) IF code<>2 THEN RETURN 0 ENDIF RETURN dest[1].amount'),
            ('returned-copy', pick + ' ROUTINE build(slot:INTEGER):route_t VAR rows:route_t item:node_t code:INTEGER '
             'BEGIN item.amount=slot APPEND_NODE(rows,item,code) RETURN rows END build',
             'VAR dest:route_t code:INTEGER',
             'COPY_PATH(build(pick(settings)),0,0,dest,code) '
             'IF (code<>0) OR (PATH_LEN(dest)<>1) THEN RETURN 0 ENDIF RETURN dest[1].amount'),
            ('returned-assignment', pick + ' ROUTINE build(slot:INTEGER):route_t VAR rows:route_t item:node_t code:INTEGER '
             'BEGIN item.amount=slot APPEND_NODE(rows,item,code) RETURN rows END build',
             'VAR dest:route_t',
             'dest=build(pick(settings)) '
             'IF (NODE_SIZE(build(9))<>4) OR (PATH_LEN(build(9))<>1) THEN RETURN 0 ENDIF RETURN dest[1].amount'),
            ('captured-copy-source', 'ROUTINE swap(v:route_t; replacement:route_t):INTEGER VAR code:INTEGER '
             'BEGIN COPY_PATH(replacement,0,0,v,code) IF code<>0 THEN RETURN 0 ENDIF RETURN 1 END swap',
             'VAR origin,replacement,dest:route_t item:node_t code:INTEGER',
             'item.amount=1 IF NOT settings.enabled THEN item.amount=2 ENDIF APPEND_NODE(origin,item,code) '
             'item.amount=9 APPEND_NODE(replacement,item,code) '
             'COPY_PATH(origin,swap(origin,replacement),1,dest,code) '
             'IF (code<>0) OR (origin[1].amount<>9) THEN RETURN 0 ENDIF RETURN dest[1].amount'),
            ('returned-path-bank', pick + ' ROUTINE build:routes_t VAR rows:routes_t item:node_t code:INTEGER '
             'BEGIN item.amount=1 APPEND_NODE(rows[1],item,code) item.amount=2 APPEND_NODE(rows[2],item,code) '
             'RETURN rows END build',
             'VAR rows:routes_t dest:route_t code:INTEGER',
             'rows=build() COPY_PATH(build()[pick(settings)],0,0,dest,code) '
             'IF (code<>0) OR (PATH_LEN(build()[1])<>1) OR (NODE_SIZE(rows[2])<>4) THEN RETURN 0 ENDIF '
             'IF dest[1].amount<>rows[pick(settings),1].amount THEN RETURN 0 ENDIF RETURN dest[1].amount'),
        ):
            library = self.module(
                'LIB', declarations=types,
                routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-path-{case}-{enabled}.run.json'
                    context = dict(variables=[
                        dict(program='MAIN', path='SETTINGS', type=spec, value=dict(ENABLED=enabled)),
                    ], files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('SETTINGS.ENABLED', 'required')])
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_keeps_returned_paths_on_their_branches(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t')
        signature = 'ROUTINE slot_for(early:BOOLEAN):INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for(early)]('RB','payload') "
                    'READ bank[slot_for(early)](result) CLOSE FILE bank[slot_for(early)]',
            'VAR bank:ARRAY[2] OF FILE early:BOOLEAN result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations=types,
            routines='ROUTINE build(early:BOOLEAN):route_t VAR rows:route_t item:node_t code:INTEGER '
                     'BEGIN item.amount=1 APPEND_NODE(rows,item,code) IF early THEN RETURN rows ENDIF '
                     'item.amount=2 APPEND_NODE(rows,item,code) RETURN rows END build '
                     + signature + ' VAR dest:route_t code:INTEGER '
                     'BEGIN COPY_PATH(build(early),0,0,dest,code) '
                     'IF code<>0 THEN RETURN 0 ENDIF RETURN PATH_LEN(dest) END slot_for',
        )
        doc = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        report = doc['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('EARLY', 'required')])
        for early in (False, True):
            with self.subTest(early=early):
                runner.save_input_value(self.document, ('variable', 'MAIN', 'EARLY'), 'BOOLEAN', json.dumps(early),
                                        expected=self.document.read_bytes())
                result = runner.run_document(self.document)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_leaves_incomplete_path_seed_partial(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER other:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t')
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for()]('RB','payload') "
                    'READ bank[1](result) CLOSE FILE bank[1]',
            'VAR bank:ARRAY[1] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations=types,
            routines=signature + ' VAR route:route_t seed:node_t code:INTEGER '
                                 'BEGIN seed.amount=1 APPEND_NODE(route,seed,code) RETURN PATH_LEN(route) END slot_for',
        )
        report = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        self.assertFalse(report['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertNotEqual(result['status'], 'completed')

    def test_linked_file_index_queries_saved_path_lengths_by_reference(self):
        types = 'TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t'
        signature = 'ROUTINE slot_for(early:BOOLEAN; routes:ARRAY[2] OF route_t):INTEGER'
        receiver = 'bank[slot_for(early,paths)]'
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            types + ' VAR early:BOOLEAN paths:ARRAY[2] OF route_t bank:ARRAY[2] OF FILE result:INTEGER',
            signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations=types,
            routines='ROUTINE pick(early:BOOLEAN):INTEGER BEGIN IF early THEN RETURN 1 ENDIF RETURN 2 END pick '
                     + signature + ' BEGIN RETURN PATH_LEN(routes[pick(early)]) END slot_for',
        )
        schema = ['ARRAY', 2, ['PATH', ['STRUCTURE', 'NODE_T', [['AMOUNT', ['INTEGER']]]], None]]
        paths = [dict(nodes=[{'AMOUNT': 11}], data=None),
                 dict(nodes=[{'AMOUNT': 21}, {'AMOUNT': 22}], data=None)]
        for early in (False, True):
            with self.subTest(early=early):
                doc = self.folder / f'file-selector-saved-paths-{early}.run.json'
                context = dict(variables=[
                    dict(program='MAIN', path='PATHS', type=schema, value=paths),
                    dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early),
                ], files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main, library], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'EARLY'})
                self.assertIn(dict(program='MAIN', path='PATHS', type=schema), report['path_storage'])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['PATHS']), (41, paths))

    def test_linked_file_index_leaves_invalid_path_length_receiver_partial(self):
        receiver = 'bank[slot_for(early)]'
        main = self.module(
            'MAIN', f"OPEN FILE bank[1]('RB','payload') READ {receiver}(result) CLOSE FILE bank[1]",
            'TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t '
            'VAR early:BOOLEAN bank:ARRAY[1] OF FILE result:INTEGER',
            'ROUTINE pick(early:BOOLEAN):INTEGER BEGIN IF early THEN RETURN 1 ENDIF RETURN 3 END pick '
            'ROUTINE slot_for(early:BOOLEAN):INTEGER VAR items:ARRAY[2] OF route_t '
            'BEGIN RETURN PATH_LEN(items[pick(early)])+1 END slot_for',
        )
        for early in (False, True):
            with self.subTest(early=early):
                doc = self.folder / f'file-selector-path-bounds-{early}.run.json'
                context = dict(variables=[dict(program='MAIN', path='EARLY', type='BOOLEAN', value=early)],
                               files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                if early:
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('array index 3 outside 1..2', result['error']['message'].lower())

    def test_linked_file_index_follows_queue_state(self):
        record = ('TYPE pick_t=STRUCTURE enabled:BOOLEAN ENDSTRUCTURE '
                  'TYPE queue_row_t=ARRAY[2] OF QUEUE_TYPE queue_grid_t=ARRAY[2] OF queue_row_t')
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']]]]
        signature = 'ROUTINE slot_for(settings:pick_t; visits:INTEGER):INTEGER'
        pick = ('ROUTINE pick(settings:pick_t):INTEGER BEGIN USING settings DO '
                'IF enabled THEN RETURN 1 ENDIF RETURN 2 ENDUSING END pick')
        receiver = 'bank[slot_for(settings,visits)]'
        main = self.module(
            'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                    f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
            record + ' VAR settings:pick_t bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, helpers, locals_, body in (
            ('local-init', '', 'VAR work:QUEUE_TYPE',
             'IF NOT settings.enabled THEN INIT_QUEUE(work) ENDIF '
             'IF UNINIT(work) THEN RETURN 1 ENDIF RETURN 2'),
            ('selected-query', pick, 'VAR items:ARRAY[2] OF QUEUE_TYPE',
             'INIT_QUEUE(items[2]) IF UNINIT(items[pick(settings)+0]) THEN RETURN 1 ENDIF RETURN 2'),
            ('selected-init', pick, 'VAR items:ARRAY[2] OF QUEUE_TYPE',
             'INIT_QUEUE(items[pick(settings)+0]) IF NOT UNINIT(items[1]) THEN RETURN 1 ENDIF RETURN 2'),
            ('borrowed-cell', pick + ' ROUTINE ensure(q:QUEUE_TYPE) BEGIN IF UNINIT(q) THEN INIT_QUEUE(q) ENDIF END ensure',
             'VAR items:ARRAY[2] OF QUEUE_TYPE',
             'ensure(items[pick(settings)+0]) IF NOT UNINIT(items[1]) THEN RETURN 1 ENDIF RETURN 2'),
            ('row-length', 'ROUTINE row_for(settings:pick_t; selected:INTEGER):INTEGER BEGIN USING settings DO '
             'IF enabled THEN selected=1 ELSE selected=2 ENDIF RETURN selected ENDUSING END row_for',
             'VAR items:ARRAY[2,2] OF QUEUE_TYPE selected,n:INTEGER',
             'INIT_QUEUE(items[2,1]) n=ARRAY_LEN(items[row_for(settings,selected)]) '
             'IF (n=2) AND UNINIT(items[selected,1]) THEN RETURN 1 ENDIF RETURN 2'),
            ('edit-order', pick, 'VAR q:QUEUE_TYPE buf:ARRAY[3] OF INTEGER first,key,code,item:INTEGER',
             'INIT_QUEUE(q) APPEND_QUEUE(9,q,buf,first,code) '
             'INSERT_QUEUE(7,first,q,buf,code) MODIFY_QUEUE(pick(settings),2,q,buf,code) '
             'DELETE_QUEUE(first,q,buf,code) IF code<>0 THEN RETURN 0 ENDIF '
             'GET_QUEUE(q,buf,item,key,code) IF (key<>2) OR (code<>0) THEN RETURN 0 ENDIF RETURN item'),
            ('copy-count', pick, 'VAR q:QUEUE_TYPE buf,copied:ARRAY[2] OF INTEGER key,code,n:INTEGER',
             'INIT_QUEUE(q) APPEND_QUEUE(1,q,buf,key,code) APPEND_QUEUE(2,q,buf,key,code) copied[2]=99 '
             'COPY_QUEUE(q,buf,0,pick(settings)-1,copied,n,code) '
             'IF code<>0 THEN RETURN 0 ENDIF IF (n=1) AND (copied[2]<>99) THEN RETURN 0 ENDIF RETURN copied[1]'),
            ('full-and-empty', pick, 'VAR q:QUEUE_TYPE buf:ARRAY[1] OF INTEGER first,attempt,key,code,item:INTEGER',
             'INIT_QUEUE(q) APPEND_QUEUE(pick(settings),q,buf,first,code) attempt=87 '
             'APPEND_QUEUE(9,q,buf,attempt,code) IF (code<>2) OR (attempt<>87) THEN RETURN 0 ENDIF '
             'GET_QUEUE(q,buf,item,key,code) GET_QUEUE(q,buf,item,key,code) '
             'IF (first<>1) OR (key<>1) OR (code<>61002) THEN RETURN 0 ENDIF RETURN item'),
            ('computed-queue', pick, 'VAR items:ARRAY[2] OF QUEUE_TYPE rows:ARRAY[2,2] OF INTEGER '
             'codes:ARRAY[2] OF INTEGER key,item:INTEGER',
             'INIT_QUEUE(items[pick(settings)]) APPEND_QUEUE(pick(settings),items[pick(settings)],'
             'rows[pick(settings)],key,codes[pick(settings)]) '
             'GET_QUEUE(items[pick(settings)],rows[pick(settings)],item,key,codes[pick(settings)]) '
             'IF codes[pick(settings)]<>0 THEN RETURN 0 ENDIF RETURN item'),
            ('returned-queue', pick + ' ROUTINE build(slot:INTEGER):QUEUE_TYPE VAR q:QUEUE_TYPE '
             'buf:ARRAY[1] OF INTEGER key,code:INTEGER '
             'BEGIN INIT_QUEUE(q) APPEND_QUEUE(slot,q,buf,key,code) RETURN q END build',
             'VAR q:QUEUE_TYPE buf:ARRAY[1] OF INTEGER item,key,code:INTEGER',
             'q=build(pick(settings)) IF UNINIT(q) THEN RETURN 0 ENDIF '
             'GET_QUEUE(q,buf,item,key,code) IF (key<>1) OR (code<>0) THEN RETURN 0 ENDIF RETURN item'),
            ('private-queue', pick + ' ROUTINE consume(q:QUEUE_TYPE):INTEGER VAR buf:ARRAY[1] OF INTEGER '
             'item,key,code:INTEGER BEGIN GET_QUEUE(q,buf,item,key,code) RETURN item END consume',
             'VAR q:QUEUE_TYPE buf:ARRAY[1] OF INTEGER item,key,code,chosen:INTEGER',
             'INIT_QUEUE(q) APPEND_QUEUE(pick(settings),q,buf,key,code) chosen=consume((q)) '
             'GET_QUEUE(q,buf,item,key,code) IF (code<>0) OR (item<>chosen) THEN RETURN 0 ENDIF RETURN item'),
            ('returned-queue-bank', pick + ' ROUTINE build:queue_grid_t VAR grid:queue_grid_t '
             'buf:ARRAY[1] OF INTEGER key,code:INTEGER '
             'BEGIN INIT_QUEUE(grid[1,1]) APPEND_QUEUE(1,grid[1,1],buf,key,code) '
             'INIT_QUEUE(grid[1,2]) APPEND_QUEUE(2,grid[1,2],buf,key,code) RETURN grid END build',
             'VAR row:queue_row_t q:QUEUE_TYPE buf:ARRAY[1] OF INTEGER item,key,code:INTEGER',
             'row=build()[1] q=row[pick(settings)] '
             'IF (ARRAY_LEN(build()[1],1)<>2) OR NOT UNINIT(build()[2,2]) THEN RETURN 0 ENDIF '
             'GET_QUEUE(q,buf,item,key,code) IF (key<>1) OR (code<>0) THEN RETURN 0 ENDIF RETURN item'),
            ('returned-queue-row-assignment', pick + ' ROUTINE build(slot:INTEGER):queue_row_t '
             'VAR row:queue_row_t buf:ARRAY[1] OF INTEGER key,code:INTEGER '
             'BEGIN INIT_QUEUE(row[1]) APPEND_QUEUE(slot,row[1],buf,key,code) RETURN row END build',
             'VAR grid:queue_grid_t buf:ARRAY[1] OF INTEGER item,key,code:INTEGER',
             'grid[pick(settings)]=build(pick(settings)) '
             'IF NOT UNINIT(grid[pick(settings),2]) THEN RETURN 0 ENDIF '
             'GET_QUEUE(grid[pick(settings),1],buf,item,key,code) '
             'IF (key<>1) OR (code<>0) THEN RETURN 0 ENDIF RETURN item'),
        ):
            library = self.module(
                'LIB', declarations=record,
                routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-queue-{case}-{enabled}.run.json'
                    context = dict(variables=[
                        dict(program='MAIN', path='SETTINGS', type=spec, value=dict(ENABLED=enabled)),
                    ], files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('SETTINGS.ENABLED', 'required')])
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_queries_saved_queues_by_reference(self):
        signature = 'ROUTINE slot_for(ready:BOOLEAN; items:ARRAY[2] OF QUEUE_TYPE):INTEGER'
        receiver = 'bank[slot_for(ready,queues)]'
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            'VAR ready:BOOLEAN queues:ARRAY[2] OF QUEUE_TYPE bank:ARRAY[2] OF FILE result:INTEGER',
            signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines='ROUTINE pick(ready:BOOLEAN):INTEGER BEGIN IF ready THEN RETURN 1 ENDIF RETURN 2 END pick '
                            + signature + ' BEGIN IF UNINIT(items[pick(ready)]) THEN RETURN 1 ENDIF RETURN 2 END slot_for',
        )
        schema = ['ARRAY', 2, ['QUEUE_TYPE']]
        queues = [dict(initialized=False, sequence=0, entries=[]),
                  dict(initialized=True, sequence=7, entries=[[4, 19], [7, 31]])]
        for ready in (False, True):
            with self.subTest(ready=ready):
                doc = self.folder / f'file-selector-saved-queues-{ready}.run.json'
                context = dict(variables=[
                    dict(program='MAIN', path='QUEUES', type=schema, value=queues),
                    dict(program='MAIN', path='READY', type='BOOLEAN', value=ready),
                ], files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main, library], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'READY'})
                self.assertIn(dict(program='MAIN', path='QUEUES', type=schema), report['binding_storage'])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['RESULT'], 41)
                self.assertEqual(values['QUEUES'], [
                    dict(initialized=queue['initialized'], entries=queue['entries']) for queue in queues
                ])

    def test_linked_file_index_tracks_saved_queue_order_across_branches(self):
        signature = 'ROUTINE slot_for(early:BOOLEAN; source:QUEUE_TYPE):INTEGER'
        receiver = 'bank[slot_for(early,origin)]'
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            'VAR origin:QUEUE_TYPE bank:ARRAY[2] OF FILE early:BOOLEAN result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations='TYPE bank_t=ARRAY[2] OF QUEUE_TYPE',
            routines='ROUTINE prepare(source:QUEUE_TYPE; early:BOOLEAN):bank_t '
                            'VAR items:bank_t buf:ARRAY[2] OF INTEGER item,key,code:INTEGER '
                            'BEGIN items[1]=source IF early THEN RETURN items ENDIF '
                            'GET_QUEUE(items[1],buf,item,key,code) RETURN items END prepare '
                            + signature + ' VAR q:QUEUE_TYPE buf:ARRAY[2] OF INTEGER item,key,code:INTEGER '
                            'BEGIN q=prepare(source,early)[1] GET_QUEUE(q,buf,item,key,code) '
                            'IF code<>0 THEN RETURN 0 ENDIF RETURN key END slot_for',
        )
        saved = dict(program='MAIN', path='ORIGIN', type=['QUEUE_TYPE'],
                     value=dict(initialized=True, sequence=2, entries=[[1, 41], [2, 73]]))
        doc = self.create(main, library, discover=True, context=dict(
            variables=[saved], files={'payload': {'hex': '29000000'}},
        ))
        report = doc['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertIn(dict(program='MAIN', path='ORIGIN', type=['QUEUE_TYPE']), report['binding_storage'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('EARLY', 'required')])
        for early in (False, True):
            with self.subTest(early=early):
                runner.save_input_value(self.document, ('variable', 'MAIN', 'EARLY'), 'BOOLEAN', json.dumps(early),
                                        expected=self.document.read_bytes())
                result = runner.run_document(self.document)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['ORIGIN']['entries'], [[1, 41], [2, 73]])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_leaves_queue_backing_mismatch_partial(self):
        signature = 'ROUTINE slot_for:INTEGER'
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for()]('RB','payload') CLOSE FILE bank[1]",
            'VAR bank:ARRAY[1] OF FILE', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines=signature + ' VAR q:QUEUE_TYPE buf,other:ARRAY[1] OF INTEGER item,key,code:INTEGER '
                            'BEGIN INIT_QUEUE(q) APPEND_QUEUE(1,q,buf,key,code) '
                            'GET_QUEUE(q,other,item,key,code) RETURN 1 END slot_for',
        )
        doc = self.create(main, library, discover=True, context={'files': {'payload': {'hex': '29000000'}}})
        self.assertFalse(doc['inputs']['template']['discovery']['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('original backing ARRAY', result['error']['message'])

    def test_linked_file_index_leaves_invalid_queue_selection_partial(self):
        receiver = 'bank[slot_for(enabled)]'
        for case, operation in (
            ('init', 'INIT_QUEUE(items[pick(valid)])'),
            ('query', 'IF UNINIT(items[pick(valid)]) THEN RETURN 1 ENDIF'),
            ('returned-query', 'IF UNINIT(build()[pick(valid)]) THEN RETURN 1 ENDIF'),
        ):
            main = self.module(
                'MAIN', f"OPEN FILE bank[1]('RB','payload') READ {receiver}(result) CLOSE FILE bank[1]",
                'TYPE queues_t=ARRAY[2] OF QUEUE_TYPE '
                'VAR enabled:BOOLEAN bank:ARRAY[1] OF FILE result:INTEGER',
                'ROUTINE pick(valid:BOOLEAN):INTEGER BEGIN IF valid THEN RETURN 1 ENDIF RETURN 3 END pick '
                'ROUTINE build:queues_t VAR items:queues_t BEGIN RETURN items END build '
                'ROUTINE slot_for(valid:BOOLEAN):INTEGER VAR items:ARRAY[2] OF QUEUE_TYPE '
                f'BEGIN {operation} RETURN 1 END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(operation=operation, enabled=enabled):
                    doc = self.folder / f'file-selector-queue-bounds-{case}-{enabled}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled)],
                                   files={'payload': {'hex': '29000000'}})
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertFalse(report['complete'])
                    self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                    result = runner.run_document(doc)['results']
                    if enabled:
                        self.assertEqual(result['status'], 'completed', result['error'])
                        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                    else:
                        self.assertEqual(result['status'], 'failed')
                        self.assertIn('array index 3 outside 1..2', result['error']['message'].lower())

    def test_linked_file_index_follows_record_and_joint_uninit_checks(self):
        record = 'TYPE pick_t=STRUCTURE enabled:BOOLEAN axis_value:INTEGER ENDSTRUCTURE'
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']], ['AXIS_VALUE', ['INTEGER']]]]
        signature = 'ROUTINE slot_for(settings:pick_t; visits:INTEGER):INTEGER'
        receiver = 'bank[slot_for(settings,visits)]'
        main = self.module(
            'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                    f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
            record + ' VAR settings:pick_t bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, types, helpers, locals_, body in (
            ('partial-vector', '', '', 'VAR point:VECTOR',
             'point.x=1 point.y=2 IF NOT settings.enabled THEN point.z=3 ENDIF '
             'IF UNINIT(point) THEN RETURN 1 ENDIF RETURN 2'),
            ('selected-vector', '', 'ROUTINE pick(settings:pick_t):INTEGER BEGIN USING settings DO '
             'IF enabled THEN RETURN 1 ENDIF RETURN 2 ENDUSING END pick', 'VAR points:ARRAY[2] OF VECTOR',
             'points[1].x=1 points[2].x=1 points[2].y=2 points[2].z=3 '
             'IF UNINIT(points[pick(settings)]) THEN RETURN 1 ENDIF RETURN 2'),
            ('joint-field', 'TYPE holder_t=STRUCTURE axes:JOINTPOS2 ENDSTRUCTURE',
             'ROUTINE missing(settings:pick_t):BOOLEAN VAR work:holder_t BEGIN USING work DO '
             'axes[1]=1 IF NOT settings.enabled THEN axes[2]=2 ENDIF RETURN UNINIT(axes) ENDUSING END missing', '',
             'IF missing(settings) THEN RETURN 1 ENDIF RETURN 2'),
            ('editable-axis', '', '', 'VAR axes:JOINTPOS2',
             'axes[1]=settings.axis_value IF NOT settings.enabled THEN axes[2]=2 ENDIF '
             'IF UNINIT(axes) THEN RETURN 1 ENDIF RETURN 2'),
            ('nested-config', '', '', 'VAR pose:XYZWPR',
             'pose.x=1 pose.y=2 pose.z=3 pose.w=0 pose.p=0 pose.r=0 '
             'USING pose.config_data DO cfg_turn_no1=0 cfg_turn_no2=0 cfg_turn_no3=0 '
             'cfg_flip=FALSE cfg_left=FALSE cfg_up=TRUE IF NOT settings.enabled THEN cfg_front=TRUE ENDIF ENDUSING '
             'IF UNINIT(pose) THEN RETURN 1 ENDIF RETURN 2'),
        ):
            library = self.module(
                'LIB', declarations=f'{record} {types}',
                routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-record-uninit-{case}-{enabled}.run.json'
                    axis_value = 7 if case == 'editable-axis' else {'uninitialized': True}
                    context = dict(variables=[
                        dict(program='MAIN', path='SETTINGS', type=spec,
                             value=dict(ENABLED=enabled, AXIS_VALUE=axis_value)),
                    ], files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    inputs = {'SETTINGS.ENABLED': 'required'}
                    if case == 'editable-axis':
                        inputs['SETTINGS.AXIS_VALUE'] = 'required'
                    self.assertEqual({row['path']: row['certainty'] for row in report['inputs']}, inputs)
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_keeps_invalid_record_uninit_paths_partial(self):
        receiver = 'bank[slot_for(enabled)]'
        for case, local, body, message in (
            ('bounds', 'points:ARRAY[2] OF VECTOR picked:INTEGER',
             'IF valid THEN picked=1 ELSE picked=3 ENDIF IF UNINIT(points[picked]) THEN RETURN 1 ENDIF RETURN 1',
             'Array index 3 outside 1..2'),
            ('config-domain', 'cfg:CONFIG turns:INTEGER',
             'IF valid THEN turns=0 ELSE turns=8 ENDIF cfg.cfg_turn_no1=turns '
             'IF UNINIT(cfg) THEN RETURN 1 ENDIF RETURN 1', 'CONFIG turn numbers'),
        ):
            main = self.module(
                'MAIN', f"OPEN FILE bank[1]('RB','payload') READ {receiver}(result) CLOSE FILE bank[1]",
                'VAR enabled:BOOLEAN bank:ARRAY[1] OF FILE result:INTEGER',
                f'ROUTINE slot_for(valid:BOOLEAN):INTEGER VAR {local} BEGIN {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-invalid-record-uninit-{case}-{enabled}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled)],
                                   files={'payload': {'hex': '29000000'}})
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertFalse(report['complete'])
                    self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                    result = runner.run_document(doc)['results']
                    if enabled:
                        self.assertEqual(result['status'], 'completed', result['error'])
                        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                    else:
                        self.assertEqual(result['status'], 'failed')
                        self.assertIn(message, result['error']['message'])

    def test_linked_file_index_follows_scalar_uninit_checks(self):
        record = 'TYPE pick_t=STRUCTURE enabled:BOOLEAN unused:INTEGER ENDSTRUCTURE'
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']], ['UNUSED', ['INTEGER']]]]
        signature = 'ROUTINE slot_for(settings:pick_t; visits:INTEGER):INTEGER'
        pick = ('ROUTINE pick(settings:pick_t; selected:INTEGER):INTEGER BEGIN USING settings DO '
                'IF enabled THEN selected=1 ELSE selected=2 ENDIF RETURN selected ENDUSING END pick')
        receiver = 'bank[slot_for(settings,visits)]'
        main = self.module(
            'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                    f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
            record + ' VAR settings:pick_t bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, helpers, locals_, body in (
            ('cleared-short', '', 'VAR cell:SHORT',
             'cell=7 IF settings.enabled THEN cell=32767 ENDIF IF UNINIT(cell) THEN RETURN 1 ENDIF RETURN 2'),
            ('selected-scalar', pick, 'VAR cells:ARRAY[2] OF INTEGER selected:INTEGER',
             'cells[2]=9 IF UNINIT(cells[pick(settings,selected)+0]) THEN RETURN 1 ENDIF RETURN 2'),
            ('guarded-read', pick, 'VAR cells:ARRAY[2] OF INTEGER selected:INTEGER',
             'cells[2]=-3 IF UNINIT(cells[pick(settings,selected)]) OR (cells[selected]>0) '
             'THEN RETURN 1 ENDIF RETURN 2'),
            ('using-field', 'ROUTINE is_missing(settings:pick_t):BOOLEAN VAR state:pick_t BEGIN '
             'IF NOT settings.enabled THEN state.unused=9 ENDIF '
             'USING state DO RETURN UNINIT(unused) ENDUSING END is_missing', '',
             'IF is_missing(settings) THEN RETURN 1 ENDIF RETURN 2'),
        ):
            library = self.module(
                'LIB', declarations=record,
                routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-scalar-uninit-{case}-{enabled}.run.json'
                    context = dict(variables=[
                        dict(program='MAIN', path='SETTINGS', type=spec,
                             value=dict(ENABLED=enabled, UNUSED={'uninitialized': True})),
                    ], files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('SETTINGS.ENABLED', 'required')])
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_keeps_scalar_uninit_with_invalid_address_partial(self):
        receiver = 'bank[slot_for(enabled)]'
        main = self.module(
            'MAIN', f"OPEN FILE bank[1]('RB','payload') READ {receiver}(result) CLOSE FILE bank[1]",
            'VAR enabled:BOOLEAN bank:ARRAY[1] OF FILE result:INTEGER',
            'ROUTINE pick(valid:BOOLEAN):INTEGER BEGIN IF valid THEN RETURN 1 ENDIF RETURN 3 END pick '
            'ROUTINE slot_for(valid:BOOLEAN):INTEGER VAR cells:ARRAY[2] OF INTEGER BEGIN '
            'IF UNINIT(cells[pick(valid)]) THEN RETURN 1 ELSE RETURN 1 ENDIF END slot_for',
        )
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                doc = self.folder / f'file-selector-uninit-bounds-{enabled}.run.json'
                context = dict(variables=[dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled)],
                               files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                if enabled:
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('array index 3 outside 1..2', result['error']['message'].lower())

    def test_checked_file_index_resolves_direct_uninit_in_the_containing_routine(self):
        from karel2py.input_contract import extract
        from karel2py.input_task_segments import named_file_continuation_end

        source = (
            'PROGRAM MAIN VAR shadow:FILE bank:ARRAY[2] OF FILE '
            'ROUTINE choose(missing:BOOLEAN):INTEGER BEGIN IF missing THEN RETURN 1 ENDIF RETURN 2 END choose '
            'ROUTINE transfer:INTEGER VAR shadow:SHORT result:INTEGER BEGIN '
            "OPEN FILE bank[choose(UNINIT(shadow))]('RB','payload') "
            'READ bank[choose(UNINIT(shadow))](result) CLOSE FILE bank[choose(UNINIT(shadow))] '
            'RETURN result END transfer BEGIN END MAIN'
        )
        plan = extract(translate(source, cooperative=True).python_source)
        routine = plan['routines']['TRANSFER']
        self.assertEqual(named_file_continuation_end(
            plan, {'MAIN': plan}, routine['body'], 0, tick=lambda: None, routine=routine,
        ), 3)

    def test_linked_file_index_keeps_bitwise_and_computed_array_selections(self):
        record = 'TYPE pick_t=STRUCTURE enabled:BOOLEAN unused:INTEGER ENDSTRUCTURE'
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']], ['UNUSED', ['INTEGER']]]]
        signature = 'ROUTINE slot_for(settings:pick_t; visits:INTEGER):INTEGER'
        pick = ('ROUTINE pick(settings:pick_t; selected:INTEGER):INTEGER BEGIN USING settings DO '
                'IF enabled THEN selected=1 ELSE selected=2 ENDIF RETURN selected ENDUSING END pick')
        for case, helpers, locals_, body in (
            ('bitwise', '', '', 'USING settings DO IF enabled THEN RETURN -3 ENDIF RETURN -2 ENDUSING'),
            ('eager-bitwise', 'ROUTINE mask(settings:pick_t):INTEGER BEGIN USING settings DO '
             'IF enabled THEN RETURN 0 ENDIF RETURN 1 ENDUSING END mask '
             'ROUTINE mark(visits:INTEGER):INTEGER BEGIN visits=visits+1 RETURN 1 END mark', '',
             'RETURN (mask(settings) AND mark(visits))+1'),
            ('indexed-read', pick, 'VAR data:ARRAY[2,2] OF INTEGER selected:INTEGER',
             'data[1,2]=1 data[2,2]=2 RETURN data[pick(settings,selected),2]'),
            ('indexed-write', 'ROUTINE destination(settings:pick_t; source,selected:INTEGER):INTEGER BEGIN '
             'source=99 USING settings DO IF enabled THEN selected=1 ELSE selected=2 ENDIF ENDUSING '
             'RETURN selected END destination', 'VAR data:ARRAY[2] OF INTEGER source,selected:INTEGER',
             'source=7 data[destination(settings,source,selected)]=source RETURN (data[selected]-7)+selected'),
            ('indexed-counter', pick, 'VAR counters:ARRAY[2] OF INTEGER selected,total:INTEGER',
             'selected=0 total=0 FOR counters[pick(settings,selected)]=1 TO 2 DO total=total+selected ENDFOR '
             'RETURN total DIV 2'),
            ('indexed-reference', pick + ' ROUTINE move_cursor(selected:INTEGER):INTEGER '
             'BEGIN selected=3 RETURN 0 END move_cursor '
             'ROUTINE use_cell(cell,extra,observed:INTEGER) BEGIN cell=cell+extra observed=cell END use_cell',
             'VAR data:ARRAY[3] OF INTEGER selected,observed:INTEGER',
             'data[1]=1 data[2]=2 use_cell(data[pick(settings,selected)+0],move_cursor(selected),observed) '
             'RETURN observed'),
        ):
            index = '(slot_for(settings,visits) AND 3) OR 0' if case == 'bitwise' else 'slot_for(settings,visits)'
            receiver = f'bank[{index}]'
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                record + ' VAR settings:pick_t bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module(
                'LIB', declarations=record,
                routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-data-array-{case}-{enabled}.run.json'
                    context = dict(variables=[
                        dict(program='MAIN', path='SETTINGS', type=spec,
                             value=dict(ENABLED=enabled, UNUSED={'uninitialized': True})),
                    ], files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('SETTINGS.ENABLED', 'required')])
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    visits = 10 if case == 'eager-bitwise' else 5
                    expected = dict(VISITS=visits, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_leaves_invalid_ordinary_array_subscript_partial(self):
        receiver = 'bank[slot_for(enabled)]'
        main = self.module(
            'MAIN', f"OPEN FILE bank[1]('RB','payload') READ {receiver}(result) CLOSE FILE bank[1]",
            'VAR enabled:BOOLEAN bank:ARRAY[1] OF FILE result:INTEGER',
            'ROUTINE pick(valid:BOOLEAN):INTEGER BEGIN IF valid THEN RETURN 1 ENDIF RETURN 3 END pick '
            'ROUTINE slot_for(valid:BOOLEAN):INTEGER VAR data:ARRAY[2] OF INTEGER '
            'BEGIN data[1]=1 data[2]=1 RETURN data[pick(valid)] END slot_for',
        )
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                doc = self.folder / f'file-selector-data-array-bounds-{enabled}.run.json'
                context = dict(variables=[dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled)],
                               files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                if enabled:
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('array index 3 outside 1..2', result['error']['message'].lower())

    def test_linked_file_index_retains_helper_results_in_scalar_builtins(self):
        record = 'TYPE pick_t=STRUCTURE enabled:BOOLEAN unused:INTEGER ENDSTRUCTURE'
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']], ['UNUSED', ['INTEGER']]]]
        signature = 'ROUTINE slot_for(settings:pick_t; visits:INTEGER):INTEGER'
        real_helper = ('ROUTINE measure(settings:pick_t):REAL BEGIN USING settings DO '
                       'IF enabled THEN RETURN 2.88 ENDIF RETURN 7.22 ENDUSING END measure')
        string_helper = ('ROUTINE label_for(settings:pick_t):STRING[4] BEGIN USING settings DO '
                         "IF enabled THEN RETURN 'X' ENDIF RETURN 'YY' ENDUSING END label_for")
        for case, helpers, locals_, body in (
            ('direct-abs', '', '', 'USING settings DO IF enabled THEN RETURN -1 ENDIF RETURN -2 ENDUSING'),
            ('numeric-chain', real_helper, '', 'RETURN ROUND(SQRT(measure(settings)/2.0))'),
            ('stored-numeric', real_helper, 'VAR selected:INTEGER',
             'selected=ROUND(SQRT(measure(settings)/2.0)) RETURN selected'),
            ('sampled-numeric', real_helper, 'VAR n:INTEGER',
             'n=0 REPEAT n=n+1 UNTIL n>=EVAL(ROUND(SQRT(measure(settings)/2.0))) RETURN n'),
            ('string-length', string_helper, '', 'RETURN STR_LEN(label_for(settings))'),
            ('stored-result', string_helper, 'VAR selected:INTEGER',
             'selected=STR_LEN(label_for(settings)) RETURN selected'),
            ('argument-order', 'ROUTINE haystack(settings:pick_t; saved:INTEGER):STRING[4] '
             "BEGIN USING settings DO IF enabled THEN saved=1 RETURN 'AX' ENDIF saved=2 RETURN 'YB' ENDUSING END haystack "
             "ROUTINE needle(saved:INTEGER):STRING[4] BEGIN IF saved=1 THEN RETURN 'A' ELSE RETURN 'B' ENDIF END needle",
             'VAR saved:INTEGER', 'saved=0 RETURN INDEX(haystack(settings,saved),needle(saved))'),
            ('builtin-in-if', 'ROUTINE label_for(settings:pick_t):STRING[4] BEGIN USING settings DO '
             "IF enabled THEN RETURN 'XY' ENDIF RETURN 'ABZ' ENDUSING END label_for", '',
             'IF ORD(SUB_STR(label_for(settings),2,1),1)=89 THEN RETURN 1 ENDIF RETURN 2'),
        ):
            index = 'ABS(slot_for(settings,visits))' if case == 'direct-abs' else 'slot_for(settings,visits)'
            receiver = f'bank[{index}]'
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                record + ' VAR settings:pick_t bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module(
                'LIB', declarations=record,
                routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-builtin-{case}-{enabled}.run.json'
                    context = dict(variables=[
                        dict(program='MAIN', path='SETTINGS', type=spec,
                             value=dict(ENABLED=enabled, UNUSED={'uninitialized': True})),
                    ], files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('SETTINGS.ENABLED', 'required')])
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_leaves_reachable_builtin_domain_error_partial(self):
        receiver = 'bank[ROUND(SQRT(measure(enabled)))]'
        main = self.module(
            'MAIN', f"OPEN FILE bank[1]('RB','payload') READ {receiver}(result) CLOSE FILE bank[1]",
            'VAR enabled:BOOLEAN bank:ARRAY[1] OF FILE result:INTEGER',
            'ROUTINE measure(valid:BOOLEAN):REAL BEGIN IF valid THEN RETURN 1.0 ENDIF RETURN -1.0 END measure',
        )
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                doc = self.folder / f'file-selector-sqrt-domain-{enabled}.run.json'
                context = dict(variables=[dict(program='MAIN', path='ENABLED', type='BOOLEAN', value=enabled)],
                               files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                if enabled:
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('SQRT', result['error']['message'])

    def test_linked_file_index_preserves_helper_outcomes_in_control_flow(self):
        record = 'TYPE pick_t=STRUCTURE enabled:BOOLEAN unused:INTEGER ENDSTRUCTURE'
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']], ['UNUSED', ['INTEGER']]]]
        signature = 'ROUTINE slot_for(settings:pick_t; visits:INTEGER):INTEGER'
        integer_helper = ('ROUTINE choose(settings:pick_t):INTEGER BEGIN USING settings DO '
                          'IF enabled THEN RETURN 1 ELSE RETURN 2 ENDIF ENDUSING END choose')
        receiver = 'bank[slot_for(settings,visits)]'
        main = self.module(
            'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                    f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
            record + ' VAR settings:pick_t bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, helpers, locals_, body in (
            ('boolean-return', 'ROUTINE is_enabled(settings:pick_t):BOOLEAN '
             'BEGIN USING settings DO RETURN enabled ENDUSING END is_enabled', '',
             'IF is_enabled(settings) THEN RETURN 1 ENDIF RETURN 2'),
            ('comparison', integer_helper, '',
             'IF (choose(settings)+1)>2 THEN RETURN 2 ENDIF RETURN 1'),
            ('select', integer_helper, '',
             'SELECT choose(settings) OF CASE(1): RETURN 1 ELSE: RETURN 2 ENDSELECT'),
            ('for', integer_helper, 'VAR i,n:INTEGER',
             'n=0 FOR i=1 TO choose(settings) DO n=n+1 ENDFOR RETURN n'),
            ('while', 'ROUTINE keep_going(settings:pick_t; n:INTEGER):BOOLEAN BEGIN USING settings DO '
             'IF enabled THEN RETURN n<1 ENDIF RETURN n<2 ENDUSING END keep_going', 'VAR n:INTEGER',
             'n=0 WHILE keep_going(settings,n) DO n=n+1 ENDWHILE RETURN n'),
            ('repeat', 'ROUTINE done(settings:pick_t; n:INTEGER):BOOLEAN BEGIN USING settings DO '
             'IF enabled THEN RETURN n>=1 ENDIF RETURN n>=2 ENDUSING END done', 'VAR n:INTEGER',
             'n=0 REPEAT n=n+1 UNTIL done(settings,n) RETURN n'),
            ('short-circuit', 'ROUTINE positive(n:INTEGER):BOOLEAN BEGIN RETURN n>0 END positive', '',
             'USING settings DO IF enabled AND positive(unused) THEN RETURN 1 ENDIF ENDUSING RETURN 2'),
        ):
            library = self.module(
                'LIB', declarations=record,
                routines=f'{helpers} {signature} {locals_} BEGIN visits=visits+1 {body} END slot_for',
            )
            for enabled in (False, True):
                with self.subTest(case=case, enabled=enabled):
                    doc = self.folder / f'file-selector-condition-{case}-{enabled}.run.json'
                    unused = 7 if case == 'short-circuit' and enabled else {'uninitialized': True}
                    context = dict(variables=[
                        dict(program='MAIN', path='SETTINGS', type=spec, value=dict(ENABLED=enabled, UNUSED=unused)),
                    ], files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    expected_inputs = {'SETTINGS.ENABLED': 'required'}
                    if case == 'short-circuit':
                        expected_inputs['SETTINGS.UNUSED'] = 'conditional'
                    self.assertEqual({row['path']: row['certainty'] for row in report['inputs']}, expected_inputs)
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_captures_using_records_once(self):
        signature = 'ROUTINE slot_for(value:STRING[4]; visits:INTEGER):INTEGER'
        record = 'TYPE pick_t=STRUCTURE left:INTEGER right:INTEGER ENDSTRUCTURE'
        for case, types, helpers, body in (
            ('nested-storage', record + ' TYPE wrap_t=STRUCTURE entry:pick_t ENDSTRUCTURE', '',
             'VAR data:wrap_t output:INTEGER BEGIN visits=visits+1 USING data DO USING entry DO '
             "IF value='A' THEN left=1 right=0 ELSE left=0 right=2 ENDIF output=left+right "
             'ENDUSING ENDUSING RETURN output'),
            ('indexed-storage', record, 'ROUTINE pick(value:STRING[4]; visits:INTEGER):INTEGER '
             "BEGIN visits=visits+1 IF value='A' THEN RETURN 0 ENDIF RETURN 1 END pick",
             'VAR rows:ARRAY[2] OF pick_t BEGIN rows[1].left=1 rows[1].right=0 rows[2].left=0 rows[2].right=2 '
             'USING rows[pick(value,visits)+1] DO RETURN left+right ENDUSING'),
            ('computed-record', record, 'ROUTINE make(value:STRING[4]; visits:INTEGER):pick_t VAR item:pick_t '
             "BEGIN visits=visits+1 IF value='A' THEN item.left=1 item.right=0 RETURN item ENDIF "
             'item.left=0 item.right=2 RETURN item END make',
             'VAR source:pick_t outcome:INTEGER BEGIN source.left=9 source.right=9 '
             'USING source,make(value,visits) DO left=left+1 outcome=left+right-1 ENDUSING '
             'RETURN outcome+source.left-9'),
        ):
            receiver = 'bank[slot_for(tag,visits)]'
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                'VAR tag:STRING[4] bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module(
                'LIB', declarations=types, routines=f'{helpers} {signature} {body} END slot_for',
            )
            for tag in ('A', 'Z'):
                with self.subTest(case=case, tag=tag):
                    doc = self.folder / f'file-selector-using-{case}-{tag}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                                   files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_discovers_the_field_read_through_using(self):
        record = 'TYPE pick_t=STRUCTURE enabled:BOOLEAN unused:INTEGER ENDSTRUCTURE'
        signature = 'ROUTINE slot_for(state:pick_t):INTEGER'
        receiver = 'bank[slot_for(settings)]'
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            record + ' VAR settings:pick_t bank:ARRAY[2] OF FILE result:INTEGER',
            signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations=record,
            routines=signature + ' BEGIN USING state DO IF enabled THEN RETURN 1 ELSE RETURN 2 ENDIF '
                                 'ENDUSING END slot_for',
        )
        spec = ['STRUCTURE', 'PICK_T', [['ENABLED', ['BOOLEAN']], ['UNUSED', ['INTEGER']]]]
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                doc = self.folder / f'file-selector-using-input-{enabled}.run.json'
                context = dict(variables=[
                    dict(program='MAIN', path='SETTINGS', type=spec,
                         value=dict(ENABLED=enabled, UNUSED={'uninitialized': True})),
                ], files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main, library], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('SETTINGS.ENABLED', 'required')])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_keeps_procedure_writes_on_their_branch(self):
        signature = 'ROUTINE slot_for(value:STRING[4]; visits:INTEGER):INTEGER'
        record = 'TYPE pick_t=STRUCTURE left:INTEGER right:INTEGER ENDSTRUCTURE'
        prepare_record = 'ROUTINE prepare(value:STRING[4]; visits:INTEGER; item:pick_t)'
        receiver = 'bank[slot_for(tag,visits)]'
        for case, types, helpers, selector in (
            ('scalar', '', 'ROUTINE prepare(value:STRING[4]; visits,left,right:INTEGER) BEGIN visits=visits+1 '
             "IF value='A' THEN left=1 right=0 RETURN ENDIF left=0 right=2 END prepare",
             'VAR left,right:INTEGER BEGIN prepare(value,visits,left,right) RETURN left+right'),
            ('nested-array', '', 'ROUTINE fill(value:STRING[4]; visits:INTEGER; row:ARRAY[2] OF INTEGER) '
             "BEGIN visits=visits+1 SELECT value OF CASE('A'): row[1]=1 row[2]=0 "
             'ELSE: row[1]=0 row[2]=2 ENDSELECT END fill '
             'ROUTINE prepare(value:STRING[4]; visits:INTEGER; row:ARRAY[2] OF INTEGER) '
             'BEGIN fill(value,visits,row) END prepare',
             'VAR row:ARRAY[2] OF INTEGER BEGIN prepare(value,visits,row) RETURN row[1]+row[2]'),
            ('linked-record', record, prepare_record + ' BEGIN visits=visits+1 '
             "IF value='A' THEN item.left=1 item.right=0 ELSE item.left=0 item.right=2 ENDIF END prepare",
             'VAR data:pick_t BEGIN prepare(value,visits,data) RETURN data.left+data.right'),
        ):
            local_selector = case == 'linked-record'
            routine = f'{signature} {selector} END slot_for'
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                f"{types if local_selector else ''} "
                'VAR tag:STRING[4] bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
                f'{prepare_record} FROM LIB {routine}' if local_selector else f'{signature} FROM LIB',
            )
            library = self.module('LIB', declarations=types,
                                  routines=helpers if local_selector else f'{helpers} {routine}')
            for tag in ('A', 'Z'):
                with self.subTest(case=case, tag=tag):
                    doc = self.folder / f'file-selector-procedure-{case}-{tag}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                                   files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_tracks_data_copies_and_repeat_captures(self):
        signature = 'ROUTINE slot_for(value:STRING[4]; visits:INTEGER):INTEGER'
        record = 'TYPE pick_t=STRUCTURE selected:INTEGER ENDSTRUCTURE'
        for case, types, helpers, locals_, body in (
            ('array-copy', '', '', 'row,snapshot:ARRAY[2] OF INTEGER',
             "visits=visits+1 IF value='A' THEN row[1]=1 ELSE row[1]=2 ENDIF "
             'row[2]=9 snapshot=row row[1]=3 RETURN snapshot[1]'),
            ('record-copy', record, '', 'data,snapshot:pick_t',
             "visits=visits+1 IF value='A' THEN data.selected=1 ELSE data.selected=2 ENDIF "
             'snapshot=data data.selected=3 RETURN snapshot.selected'),
            ('array-result-copy', '', 'ROUTINE from_tag(value:STRING[4]; visits:INTEGER):ARRAY[2] OF INTEGER '
             "VAR row:ARRAY[2] OF INTEGER BEGIN visits=visits+1 row[2]=9 IF value='A' THEN "
             'row[1]=1 RETURN row ENDIF row[1]=2 RETURN row END from_tag', 'snapshot:ARRAY[2] OF INTEGER',
             'snapshot=from_tag(value,visits) RETURN snapshot[1]'),
            ('record-result-copy', record, 'ROUTINE from_tag(value:STRING[4]; visits:INTEGER):pick_t '
             "VAR data:pick_t BEGIN visits=visits+1 IF value='A' THEN data.selected=1 RETURN data "
             'ENDIF data.selected=2 RETURN data END from_tag', 'snapshot:pick_t',
             'snapshot=from_tag(value,visits) RETURN snapshot.selected'),
            ('row-copy', '', 'ROUTINE row_for(row:ARRAY[2] OF INTEGER):INTEGER '
             'BEGIN row[1]=3 RETURN 1 END row_for', 'row:ARRAY[2] OF INTEGER snapshot:ARRAY[2,2] OF INTEGER',
             "visits=visits+1 IF value='A' THEN row[1]=1 ELSE row[1]=2 ENDIF "
             'row[2]=9 snapshot[row_for(row)]=row RETURN snapshot[1,1]'),
            ('repeat-capture', '', 'ROUTINE sample(value:STRING[4]; n:INTEGER; visits:INTEGER):INTEGER '
             "BEGIN visits=visits+1 IF value='A' THEN RETURN n ENDIF RETURN n+1 END sample", 'n:INTEGER',
             'n=0 REPEAT n=n+1 UNTIL n>=EVAL(sample(value,n,visits)) RETURN n'),
        ):
            receiver = 'bank[slot_for(tag,visits)]'
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                'VAR tag:STRING[4] bank:ARRAY[2] OF FILE visits,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module(
                'LIB', declarations=types, routines=f'{helpers} {signature} VAR {locals_} BEGIN {body} END slot_for',
            )
            for tag in ('A', 'Z'):
                with self.subTest(case=case, tag=tag):
                    doc = self.folder / f'file-selector-copy-{case}-{tag}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                                   files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_keeps_eager_repeat_capture_error_partial(self):
        selector = 'bank[slot_for(divisor)]'
        main = self.module(
            'MAIN', f"OPEN FILE bank[1]('RB','payload') READ {selector}(result) CLOSE FILE bank[1]",
            'VAR divisor,result:INTEGER bank:ARRAY[1] OF FILE',
            'ROUTINE slot_for(n:INTEGER):INTEGER VAR done:BOOLEAN BEGIN '
            'REPEAT done=TRUE UNTIL done OR (EVAL(8 DIV n)=4) RETURN 1 END slot_for',
        )
        for divisor, expected in ((2, 'completed'), (0, 'failed')):
            with self.subTest(divisor=divisor):
                context = dict(variables=[dict(program='MAIN', path='DIVISOR', type='INTEGER', value=divisor)],
                               files={'payload': {'hex': '29000000'}})
                doc = self.folder / f'file-selector-capture-divisor-{divisor}.run.json'
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], expected, result['error'])
                if expected == 'completed':
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertIn('divis', result['error']['message'].lower())
                    self.assertIn('zero', result['error']['message'].lower())

    def test_linked_file_index_leaves_result_subscript_partial_for_short_shape(self):
        receiver = 'bank[make_sized(tag)[2]]'
        routine = ('ROUTINE make_sized(value:STRING[4]):ARRAY OF INTEGER '
                   'VAR small:ARRAY[1] OF INTEGER large:ARRAY[2] OF INTEGER '
                   "BEGIN IF value='A' THEN small[1]=1 RETURN small ENDIF "
                   'large[1]=1 large[2]=2 RETURN large END make_sized')
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            'VAR tag:STRING[4] bank:ARRAY[2] OF FILE result:INTEGER', routine,
        )
        for tag, status in (('A', 'failed'), ('Z', 'completed')):
            with self.subTest(tag=tag):
                doc = self.folder / f'file-selector-short-result-{tag}.run.json'
                context = dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                               files={'payload': {'hex': '29000000'}})
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True, context=context,
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], status, result['error'])
                if status == 'completed':
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertIn('array index 2 outside 1..1', result['error']['message'].lower())

    def test_linked_file_index_supports_data_arguments_in_selector(self):
        record = 'TYPE pick_t=STRUCTURE selected:INTEGER ENDSTRUCTURE'
        choose = "IF value='A' THEN slot=1 ELSE slot=2 ENDIF"
        for case, types, formal, declaration, actual, initial, body in (
            ('array-reference', '', 'ARRAY[2] OF INTEGER', 'work:ARRAY[2] OF INTEGER',
             'work', 'work[1]=7 work[2]=11', choose + ' data[1]=slot RETURN data[1]'),
            ('private-row', '', 'ARRAY[2] OF INTEGER', 'work:ARRAY[2,2] OF INTEGER',
             'work[1]', 'work[1,1]=7 work[1,2]=11', choose + ' data[1]=slot RETURN data[1]'),
            ('record-reference', record, 'pick_t', 'work:pick_t', 'work', 'work.selected=7',
             choose + ' data.selected=slot RETURN data.selected'),
            ('private-record', record, 'pick_t', 'work:pick_t', '(work)', 'work.selected=7',
             choose + ' data.selected=slot RETURN data.selected'),
            ('wildcard-length', '', 'ARRAY[*] OF INTEGER', 'work:ARRAY[2] OF INTEGER', 'work', '',
             "IF value='A' THEN RETURN 1 ELSE RETURN ARRAY_LEN(data,1) ENDIF"),
        ):
            signature = f'ROUTINE slot_for(data:{formal}; value:STRING[4]; trace:INTEGER):INTEGER'
            receiver = f'bank[slot_for({actual},tag,visits)]'
            main = self.module(
                'MAIN', f"{initial} visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                f'{types} VAR {declaration} tag:STRING[4] bank:ARRAY[2] OF FILE '
                'visits,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module('LIB', declarations=types,
                                  routines=f'{signature} VAR slot:INTEGER BEGIN trace=trace+1 {body} END slot_for')
            for tag, slot in (('A', 1), ('Z', 2)):
                with self.subTest(case=case, tag=tag):
                    doc = self.folder / f'file-data-selector-{case}-{tag}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                                   files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)
                    if case == 'array-reference':
                        self.assertEqual(values['WORK'], [slot, 11])
                    elif case == 'private-row':
                        self.assertEqual(values['WORK'][0], [7, 11])
                    elif case in ('record-reference', 'private-record'):
                        self.assertEqual(values['WORK']['SELECTED'], slot if case == 'record-reference' else 7)

    def test_linked_file_index_discovers_the_input_field_of_a_record_argument(self):
        record = 'TYPE pick_t=STRUCTURE code:STRING[4] selected:INTEGER ENDSTRUCTURE'
        signature = 'ROUTINE slot_for(data:pick_t):INTEGER'
        receiver = 'bank[slot_for(work)]'
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            record + ' VAR work:pick_t bank:ARRAY[2] OF FILE result:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations=record, routines=signature + " BEGIN IF data.code='A' THEN data.selected=1 "
            'ELSE data.selected=2 ENDIF RETURN data.selected END slot_for',
        )
        spec = ['STRUCTURE', 'PICK_T', [['CODE', ['STRING', 4]], ['SELECTED', ['INTEGER']]]]
        for tag, slot in (('A', 1), ('Z', 2)):
            with self.subTest(tag=tag):
                doc = self.folder / f'file-selector-field-input-{tag}.run.json'
                variables = [dict(program='MAIN', path='WORK', type=spec,
                                  value=dict(CODE=tag, SELECTED={'uninitialized': True}))]
                report = create_project_document(
                    [main, library], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '29000000'}}),
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'WORK.CODE'})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['RESULT'], values['WORK']['SELECTED']), (41, slot))

    def test_linked_file_index_preserves_typed_cell_writes_in_selector(self):
        signature = 'ROUTINE slot_for(value:STRING[4]; trace:INTEGER):INTEGER'
        choose = "IF value='A' THEN slot=1 ELSE slot=2 ENDIF"
        record = 'TYPE pick_t=STRUCTURE selected:INTEGER ENDSTRUCTURE'
        receiver = 'bank[slot_for(tag,trace)]'
        main = self.module(
            'MAIN', f"trace=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                    f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
            'VAR tag:STRING[4] bank:ARRAY[2] OF FILE trace,status,position_after,result:INTEGER',
            signature + ' FROM LIB',
        )
        for case, declaration, routine in (
            ('matrix', '', 'ROUTINE col:INTEGER BEGIN RETURN 2 END col ' + signature
             + ' VAR work:ARRAY[2,2] OF INTEGER slot:INTEGER BEGIN trace=trace+1 ' + choose
             + ' work[slot,col()]=slot RETURN work[slot,col()] END slot_for'),
            ('field', record, signature + ' VAR work:pick_t BEGIN trace=trace+1 '
             "IF value='A' THEN work.selected=1 ELSE work.selected=2 ENDIF RETURN work.selected END slot_for"),
            ('array-field', record, signature + ' VAR work:ARRAY[2] OF pick_t slot:INTEGER BEGIN trace=trace+1 '
             + choose + ' work[slot].selected=slot RETURN work[slot].selected END slot_for'),
            ('owner-field', record + ' VAR audit:pick_t',
             'ROUTINE note(trace:INTEGER):STRING[4] BEGIN audit.selected=trace+1 trace=audit.selected '
             "RETURN 'A' END note " + signature
             + ' BEGIN SELECT value OF CASE(note(trace)): RETURN 1 ELSE: RETURN 2 ENDSELECT END slot_for'),
            ('counter', '', signature + ' VAR work:ARRAY[2] OF INTEGER slot,visited:INTEGER '
             'BEGIN trace=trace+1 visited=0 ' + choose
             + ' FOR work[2]=1 TO slot DO visited=visited+1 ENDFOR RETURN visited END slot_for'),
        ):
            library = self.module('LIB', declarations=declaration, routines=routine)
            for tag in ('A', 'Z'):
                with self.subTest(case=case, tag=tag):
                    doc = self.folder / f'file-selector-cell-{case}-{tag}.run.json'
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True,
                        context=dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                                     files={'payload': {'hex': '2900000049000000'}}),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(TRACE=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)
                    if case == 'owner-field':
                        self.assertEqual(result['programs']['LIB']['values']['AUDIT'], {'SELECTED': 5})

    def test_linked_file_index_leaves_invalid_cell_write_partial(self):
        receiver = 'bank[slot_for(tag)]'
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            'VAR tag:STRING[4] bank:ARRAY[1] OF FILE result:INTEGER',
            'ROUTINE slot_for(value:STRING[4]):INTEGER VAR work:ARRAY[1] OF INTEGER slot:INTEGER '
            "BEGIN IF value='A' THEN slot=1 ELSE slot=2 ENDIF work[slot]=1 RETURN work[slot] END slot_for",
        )
        for tag, status in (('A', 'completed'), ('Z', 'failed')):
            with self.subTest(tag=tag):
                doc = self.folder / f'file-selector-invalid-write-{tag}.run.json'
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(variables=[dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)],
                                 files={'payload': {'hex': '29000000'}}),
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], status, result['error'])
                if status == 'completed':
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertIn('array index 2 outside 1..1', result['error']['message'].lower())

    def test_linked_file_index_preserves_conditional_case_label_outcomes(self):
        for spec, tag_type, label_type, left, true_label, false_label, seeds, control in (
            (['STRING', 4], 'STRING[4]', 'STRING[4]', "'A'", "'A'", "'B'", ('A', 'Z'), 'if'),
            (['INTEGER'], 'INTEGER', 'INTEGER', '1', '1', '2', (1, 3), 'select'),
            (['INTEGER'], 'INTEGER', 'REAL', '1', '1.0', '2.0', (1, 3), 'if'),
        ):
            signature = f'ROUTINE slot_for(code:{tag_type}; trace:INTEGER):INTEGER'
            matching = f'trace=trace+1 RETURN {true_label}'
            unmatched = f'trace=trace+2 RETURN {false_label}'
            if control == 'select':
                branch = f'SELECT code OF CASE({left}): {matching} ELSE: {unmatched} ENDSELECT'
            else:
                branch = f'IF code={left} THEN {matching} ENDIF {unmatched}'
            mark = (f'ROUTINE mark(code:{tag_type}; trace:INTEGER):{label_type} '
                    f'BEGIN {branch} END mark')
            later = (f'ROUTINE later(trace:INTEGER):{label_type} '
                     f'BEGIN trace=trace*2+1 RETURN {true_label} END later')
            slot = (signature + ' BEGIN SELECT code OF CASE(mark(code,trace)): RETURN 1 '
                    'CASE(later(trace)): RETURN 2 ELSE: RETURN 2 ENDSELECT END slot_for')
            receiver = 'bank[slot_for(tag,trace)]'
            main = self.module(
                'MAIN', f"trace=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                f'VAR tag:{tag_type} bank:ARRAY[2] OF FILE trace,status,position_after,result:INTEGER',
                signature + ' FROM LIB',
            )
            library = self.module('LIB', routines=' '.join((mark, later, slot)))
            for tag, trace in zip(seeds, (93, 155), strict=True):
                with self.subTest(label_type=label_type, tag=tag):
                    doc = self.folder / f'conditional-case-{control}-{tag}.run.json'
                    variables = [dict(program='MAIN', path='TAG', type=spec, value=tag)]
                    report = create_project_document(
                        [main, library], doc, entry='MAIN', discover=True,
                        context=dict(variables=variables, files={'payload': {'hex': '2900000049000000'}}),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    completed = runner.run_document(doc)['results']
                    self.assertEqual(completed['status'], 'completed', completed['error'])
                    values = completed['programs']['MAIN']['values']
                    expected = dict(TRACE=trace, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)

    def test_linked_file_index_leaves_partial_when_conditional_label_changes_receiver(self):
        library = (
            "ROUTINE label(code:STRING[4]):STRING[4] "
            "BEGIN IF code='A' THEN code='Z' RETURN 'A' ENDIF RETURN 'B' END label "
            "ROUTINE slot_for(code:STRING[4]):INTEGER "
            "BEGIN SELECT code OF CASE(label(code)): RETURN 1 ELSE: RETURN 2 ENDSELECT END slot_for"
        )
        receiver = 'bank[slot_for(tag)]'
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            'VAR tag:STRING[4] bank:ARRAY[2] OF FILE result:INTEGER', library,
        )
        for tag, status in (('A', 'failed'), ('Z', 'completed')):
            with self.subTest(tag=tag):
                doc = self.folder / f'conditional-case-write-{tag}.run.json'
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)]
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '29000000'}}),
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], status, result['error'])
                if status == 'completed':
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertIn('not open', result['error']['message'].lower())

    def test_linked_file_index_keeps_direct_select_cell_after_label_side_effects(self):
        record_spec = ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]], ['SPARE', ['STRING', 4]]]]
        receiver = 'bank[slot_for()]'
        for name, declaration, selector, effect, spec, seed, discovered in (
            ('matrix', 'VAR choices:ARRAY[2,2] OF STRING[4]', '(choices[row,1])',
             "row=2 choices[row,1]='MARK'", ['ARRAY', [2, 2], ['STRING', 4]],
             lambda tag: [[tag, 'OLD'], ['Z', 'OLD']], 'CHOICES[1][1]'),
            ('record', 'TYPE pref_t=STRUCTURE tag:STRING[4] spare:STRING[4] ENDSTRUCTURE VAR choices:ARRAY[2] OF pref_t',
             'choices[1].tag', "choices[1].spare='MARK'", ['ARRAY', 2, record_spec],
             lambda tag: [dict(TAG=tag, SPARE='OLD'), dict(TAG='Z', SPARE='OLD')], 'CHOICES[1].TAG'),
        ):
            routines = (f'ROUTINE update_other:STRING[4] BEGIN visits=visits+1 {effect} '
                        "RETURN 'A' END update_other "
                        f'ROUTINE slot_for:INTEGER BEGIN row=1 SELECT {selector} OF '
                        'CASE(update_other()): RETURN 1 ELSE: RETURN 2 ENDSELECT END slot_for')
            main = self.module(
                'MAIN', f"visits=0 OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                        f'position_after=GET_FILE_POS({receiver}) READ {receiver}(result) CLOSE FILE {receiver}',
                declaration + ' bank:ARRAY[2] OF FILE row,visits,status,position_after,result:INTEGER', routines,
            )
            for tag in ('A', 'Z'):
                with self.subTest(case=name, tag=tag):
                    doc = self.folder / f'select-cell-{name}-{tag}.run.json'
                    variables = [dict(program='MAIN', path='CHOICES', type=spec, value=seed(tag))]
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True,
                        context=dict(variables=variables, files={'payload': {'hex': '2900000049000000'}}),
                    )['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], report['unresolved'])
                    self.assertEqual({row['path'] for row in report['inputs']}, {discovered})
                    result = runner.run_document(doc)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    expected = dict(VISITS=5, STATUS=0, POSITION_AFTER=4, RESULT=73)
                    self.assertEqual({key: values[key] for key in expected}, expected)
                    changed = values['CHOICES'][1][0] if name == 'matrix' else values['CHOICES'][0]['SPARE']
                    self.assertEqual(changed, 'MARK')

    def test_linked_file_index_preserves_select_domain_before_a_label_write(self):
        for case, kind, spec, when, marker, alternate, seeds, expected_cell, complete in (
            ('exclusion', 'STRING[4]', ['STRING', 4], "cell<>'A'", "'A'", "'B'", ('Q', 'A'), 'A', True),
            ('string-order', 'STRING[4]', ['STRING', 4], "cell<'M'", "'Z'", "'Q'", ('B', 'Q'), 'Z', True),
            ('integer-range', 'INTEGER', ['INTEGER'], 'cell<0', '0', '1', (-7, 9), 0, True),
            ('integer-window', 'INTEGER', ['INTEGER'], '(cell>=1) AND (cell<=2)', '3', '0', (2, 9), 3, True),
            ('overlap', 'STRING[4]', ['STRING', 4], "cell>='A'", "'A'", "'B'", ('A', 'Q'), 'A', False),
        ):
            routines = (
                f'ROUTINE label_for(cell:{kind}; changed:BOOLEAN):{kind} BEGIN '
                f'IF {when} THEN changed=TRUE cell={marker} RETURN {marker} ENDIF '
                f'changed=FALSE RETURN {alternate} END label_for '
                'ROUTINE slot_for(picked:INTEGER):INTEGER VAR changed:BOOLEAN BEGIN '
                'SELECT tag OF CASE(label_for(tag,changed)): '
                'IF changed THEN picked=3 ELSE picked=2 ENDIF '
                'ELSE: IF changed THEN picked=1 ELSE picked=2 ENDIF ENDSELECT RETURN picked END slot_for'
            )
            main = self.module(
                'MAIN', "OPEN FILE bank[slot_for(slot)]('RB','payload') SET_FILE_POS(bank[slot],4,status) "
                        'READ bank[slot](result) CLOSE FILE bank[slot] '
                        f'IF slot=1 THEN IF tag={marker} THEN result=result+1 ELSE result=bad ENDIF '
                        'ELSE result=result+2 ENDIF',
                f'VAR tag:{kind} bank:ARRAY[2] OF FILE slot,status,result,bad:INTEGER', routines,
            )
            for index, seed in enumerate(seeds):
                with self.subTest(case=case, seed=seed):
                    doc = self.folder / f'select-domain-{case}-{index}.run.json'
                    context = dict(variables=[dict(program='MAIN', path='TAG', type=spec, value=seed)],
                                   files={'payload': {'hex': '2900000049000000'}})
                    report = create_project_document(
                        [main], doc, entry='MAIN', discover=True, context=context,
                    )['inputs']['template']['discovery']
                    self.assertEqual(report['complete'], complete, report['unresolved'])
                    if complete:
                        self.assertEqual({row['path'] for row in report['inputs']}, {'TAG'})
                    else:
                        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
                    result = runner.run_document(doc)['results']
                    if case == 'overlap' and index == 0:
                        self.assertEqual(result['status'], 'failed')
                        self.assertIn('array index 3 outside 1..2', result['error']['message'].lower())
                    else:
                        modified = index == 0 or case == 'overlap'
                        self.assertEqual(result['status'], 'completed', result['error'])
                        values = result['programs']['MAIN']['values']
                        self.assertEqual((values['SLOT'], values['STATUS'], values['RESULT'], values['TAG']),
                                         (1, 0, 74, expected_cell) if modified else (2, 0, 75, seed))

    def test_linked_file_index_keeps_proven_select_value_after_two_label_writes(self):
        for selector, declaration, path, spec, initial, expected_cell, first, other, changed, final, later in (
            ('tags[1]', 'tags:ARRAY[2] OF STRING[4]', 'TAGS', ['ARRAY', 2, ['STRING', 4]],
             ['A', 'Q'], ['Y', 'Q'], "'A'", "'B'", "'Z'", "'Y'", "'C'"),
            ('tag', 'tag:INTEGER', 'TAG', ['INTEGER'], 1, 8, '1', '2', '9', '8', '3'),
        ):
            kind = 'STRING[4]' if path == 'TAGS' else 'INTEGER'
            routines = (
                f'ROUTINE change_label(cell:{kind}; special:BOOLEAN):{kind} BEGIN '
                f'IF cell={first} THEN special=TRUE cell={changed} RETURN {first} ENDIF '
                f'special=FALSE RETURN {other} END change_label '
                f'ROUTINE later_label(cell:{kind}):{kind} BEGIN cell={final} RETURN {later} END later_label '
                'ROUTINE slot_for(picked:INTEGER):INTEGER VAR special:BOOLEAN BEGIN '
                f'SELECT {selector} OF CASE(change_label({selector},special)): '
                'IF special THEN picked=1 ELSE picked=2 ENDIF '
                f'CASE(later_label({selector})): picked=2 '
                'ELSE: IF special THEN picked=3 ELSE picked=2 ENDIF ENDSELECT RETURN picked END slot_for'
            )
            source = (
                "OPEN FILE bank[slot_for(slot)]('RB','payload') SET_FILE_POS(bank[slot],4,status) "
                'READ bank[slot](result) CLOSE FILE bank[slot] '
                f'IF slot=1 THEN IF {selector}={final} THEN result=result+1 ELSE result=bad ENDIF ENDIF'
            )
            with self.subTest(path=path):
                main = self.module('MAIN', source, 'VAR ' + declaration
                                   + ' bank:ARRAY[2] OF FILE slot,status,result,bad:INTEGER', routines)
                doc = self.folder / f'original-selector-{path}.run.json'
                variables = [dict(program='MAIN', path=path, type=spec, value=initial)]
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '2900000049000000'}}),
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'TAGS[1]' if path == 'TAGS' else path})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['STATUS'], values['RESULT'], values[path]),
                                 (1, 0, 74, expected_cell))

    def test_linked_file_index_leaves_partial_after_direct_select_cell_overwrite(self):
        receiver = 'bank[slot_for()]'
        routines = (
            "ROUTINE rewrite(cell:STRING[4]):STRING[4] BEGIN cell='Z' RETURN 'B' END rewrite "
            "ROUTINE slot_for:INTEGER BEGIN SELECT choices[1] OF "
            "CASE('A'): RETURN 1 CASE(rewrite(choices[1])): RETURN 2 ELSE: RETURN 2 ENDSELECT END slot_for"
        )
        main = self.module(
            'MAIN', f"OPEN FILE {receiver}('RB','payload') READ {receiver}(result) CLOSE FILE {receiver}",
            'VAR choices:ARRAY[2] OF STRING[4] bank:ARRAY[2] OF FILE result:INTEGER', routines,
        )
        for tag, status in (('A', 'failed'), ('Z', 'completed')):
            with self.subTest(tag=tag):
                doc = self.folder / f'select-cell-overwrite-{tag}.run.json'
                variables = [dict(program='MAIN', path='CHOICES', type=['ARRAY', 2, ['STRING', 4]],
                                  value=[tag, 'OLD'])]
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '29000000'}}),
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], status, result['error'])
                if status == 'completed':
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)
                else:
                    self.assertIn('not open', result['error']['message'].lower())

    def test_linked_file_index_keeps_case_label_writes_to_disjoint_array_cells(self):
        signature = 'ROUTINE slot_for(value, scratch:STRING[4]):INTEGER'
        receiver = 'bank[slot_for(labels[1],labels[2])]'
        main = self.module(
            'MAIN', f"labels[2]='INIT' OPEN FILE {receiver}('RB','payload') SET_FILE_POS({receiver},4,status) "
                    f'READ {receiver}(result) CLOSE FILE {receiver}',
            'VAR labels:ARRAY[2] OF STRING[4] bank:ARRAY[2] OF FILE status,result:INTEGER',
            signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', routines="ROUTINE mark(dst:STRING[4]):STRING[4] BEGIN dst='MARK' RETURN 'A' END mark "
            + signature + ' BEGIN SELECT value OF CASE(mark(scratch)): RETURN 1 ELSE: RETURN 2 ENDSELECT END slot_for',
        )
        for tag in ('A', 'Z'):
            with self.subTest(tag=tag):
                doc = self.folder / f'case-label-disjoint-{tag}.run.json'
                variables = [dict(program='MAIN', path='LABELS', type=['ARRAY', 2, ['STRING', 4]], value=[tag, 'OLD'])]
                report = create_project_document(
                    [main, library], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '2900000049000000'}}),
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'LABELS[1]'})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['LABELS'], values['STATUS'], values['RESULT']), ([tag, 'MARK'], 0, 73))

    def test_linked_dynamic_select_discards_source_capture_after_possible_aliased_write(self):
        main = self.module(
            'MAIN', "OPEN FILE input_file('RB','payload') SELECT tag OF "
                    "CASE('A'): IF tag='Z' THEN READ input_file(result) result=result+bias ELSE result=fallback ENDIF "
                    'CASE(rewrite(tag,change)): result=17 ELSE: result=29 ENDSELECT CLOSE FILE input_file',
            'VAR input_file:FILE tag:STRING[4] change:BOOLEAN result,bias,fallback:INTEGER',
            "ROUTINE rewrite(dst:STRING[4]; change:BOOLEAN):STRING[4] "
            "BEGIN IF change THEN dst='Z' ENDIF RETURN 'B' END rewrite",
        )
        for change, expected in ((False, 19), (True, 42)):
            with self.subTest(change=change):
                variables = [dict(program='MAIN', path=path, type=spec, value=value) for path, spec, value in (
                    ('TAG', ['STRING', 4], 'A'), ('CHANGE', 'BOOLEAN', change),
                    ('BIAS', 'INTEGER', 1), ('FALLBACK', 'INTEGER', 19),
                )]
                doc = self.folder / f'case-label-alias-{change}.run.json'
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '29000000'}}),
                )['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual({row['path'] for row in report['inputs']}, {'TAG', 'CHANGE', 'BIAS', 'FALLBACK'})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['TAG'], values['RESULT']), ('Z' if change else 'A', expected))

    def test_linked_file_index_rejects_suspension_inside_structured_selector(self):
        from karel2py.input_contract import extract
        from karel2py.input_task_segments import named_file_continuation_end

        for header, pause, end in (
            ('SELECT 1 OF CASE(sample()): RETURN 1 ELSE: RETURN 1 ENDSELECT', '', 4),
            ('SELECT 1 OF CASE(1): RETURN 1 CASE(sample()): RETURN 1 ELSE: RETURN 1 ENDSELECT', 'PAUSE ', 2),
            ('FOR i=1 TO sample() DO n=n+1 ENDFOR RETURN 1', 'PAUSE ', 2),
            ('slots[sample()]=1 RETURN slots[1]', '', 4),
            ('slots[sample()]=1 RETURN slots[1]', 'PAUSE ', 2),
            ('slots[1]=1 RETURN slots[sample()]', '', 4),
            ('slots[1]=1 RETURN slots[sample()]', 'PAUSE ', 2),
            ('IF UNINIT(slots[sample()]) THEN RETURN 1 ENDIF RETURN 1', '', 4),
            ('IF UNINIT(slots[sample()]) THEN RETURN 1 ENDIF RETURN 1', 'PAUSE ', 2),
            ('IF UNINIT(points[sample()]) THEN RETURN 1 ENDIF RETURN 1', '', 4),
            ('IF UNINIT(points[sample()]) THEN RETURN 1 ENDIF RETURN 1', 'PAUSE ', 2),
            ('INIT_QUEUE(queues[sample()]) RETURN 1', '', 4),
            ('INIT_QUEUE(queues[sample()]) RETURN 1', 'PAUSE ', 2),
            ('IF UNINIT(queues[sample()]) THEN RETURN 1 ENDIF RETURN 1', '', 4),
            ('IF UNINIT(queues[sample()]) THEN RETURN 1 ENDIF RETURN 1', 'PAUSE ', 2),
            ('APPEND_QUEUE(1,queues[1],slots,n,i) RETURN 1', '', 4),
            ('APPEND_QUEUE(sample(),queues[1],slots,n,i) RETURN 1', '', 4),
            ('APPEND_QUEUE(sample(),queues[1],slots,n,i) RETURN 1', 'PAUSE ', 2),
            ('COPY_QUEUE(queues[1],slots,0,sample(),copied,n,i) RETURN 1', '', 4),
            ('COPY_QUEUE(queues[1],slots,0,sample(),copied,n,i) RETURN 1', 'PAUSE ', 2),
            ('RETURN PATH_LEN(routes[sample()])+1', '', 4),
            ('RETURN PATH_LEN(routes[sample()])+1', 'PAUSE ', 2),
            ('APPEND_NODE(route,i) RETURN PATH_LEN(route)', '', 4),
            ('APPEND_NODE(routes[sample()],i) RETURN PATH_LEN(route)+1', '', 4),
            ('APPEND_NODE(routes[sample()],i) RETURN PATH_LEN(route)+1', 'PAUSE ', 2),
            ('INSERT_NODE(route,sample(),i) RETURN 1', '', 4),
            ('INSERT_NODE(route,sample(),i) RETURN 1', 'PAUSE ', 2),
            ('COPY_PATH(route,sample(),1,routes[1],i) RETURN 1', '', 4),
            ('COPY_PATH(route,sample(),1,routes[1],i) RETURN 1', 'PAUSE ', 2),
            ('RETURN NODE_SIZE(make_path())-3', '', 4),
            ('RETURN NODE_SIZE(make_path())-3', 'PAUSE ', 2),
            ('IF UNINIT(make_queues()[1]) THEN RETURN 1 ENDIF RETURN 1', '', 4),
            ('IF UNINIT(make_queues()[1]) THEN RETURN 1 ENDIF RETURN 1', 'PAUSE ', 2),
            ('routes=make_routes() RETURN 1', '', 4),
            ('routes=make_routes() RETURN 1', 'PAUSE ', 2),
            ('DELETE_NODE(route,1,slots[sample()]) RETURN 1', '', 4),
            ('DELETE_NODE(route,1,slots[sample()]) RETURN 1', 'PAUSE ', 2),
            ('item.selected=sample() APPEND_NODE(route,item,i) RETURN 1', '', 4),
            ('item.selected=sample() APPEND_NODE(route,item,i) RETURN 1', 'PAUSE ', 2),
            ('IF UNINIT(bank[1]) THEN RETURN 1 ENDIF RETURN 1', '', 4),
            ('RETURN (GET_FILE_POS(bank[sample()]) DIV 4)+1', '', 4),
            ('RETURN (GET_FILE_POS(bank[sample()]) DIV 4)+1', 'PAUSE ', 2),
            ('BYTES_AHEAD(bank[sample()],n,i) RETURN 1', '', 4),
            ('BYTES_AHEAD(bank[sample()],n,i) RETURN 1', 'PAUSE ', 2),
            ('OPEN FILE bank[sample()](\'RB\',\'payload\') RETURN 1', '', 4),
            ('OPEN FILE bank[sample()](\'RB\',\'payload\') RETURN 1', 'PAUSE ', 2),
            ('READ bank[1](slots[sample()]) RETURN 1', '', 4),
            ('READ bank[1](slots[sample()]) RETURN 1', 'PAUSE ', 2),
            ('WRITE bank[1](sample()) RETURN 1', '', 4),
            ('WRITE bank[1](sample()) RETURN 1', 'PAUSE ', 2),
            ('READ bank[1](routes[1,sample()..0]) RETURN 1', '', 4),
            ('READ bank[1](routes[1,sample()..0]) RETURN 1', 'PAUSE ', 2),
            ('WRITE bank[1](route[1..sample()]) RETURN 1', '', 4),
            ('WRITE bank[1](route[1..sample()]) RETURN 1', 'PAUSE ', 2),
            ("COPY_FILE(make_name(),'copied',FALSE,FALSE,i) RETURN 1", '', 4),
            ("COPY_FILE(make_name(),'copied',FALSE,FALSE,i) RETURN 1", 'PAUSE ', 2),
            ('SET_INT_REG(sample(),1,i) RETURN 1', '', 4),
            ('SET_INT_REG(sample(),1,i) RETURN 1', 'PAUSE ', 2),
            ('GET_STR_REG(sample(),label_text,i) RETURN 1', '', 4),
            ('GET_STR_REG(sample(),label_text,i) RETURN 1', 'PAUSE ', 2),
            ('USING route DO IF UNINIT(selected) THEN RETURN 1 ENDIF ENDUSING RETURN 1', '', 4),
            ('IF UNINIT(route[sample()].selected) THEN RETURN 1 ENDIF RETURN 1', '', 4),
            ('IF UNINIT(route[sample()].selected) THEN RETURN 1 ENDIF RETURN 1', 'PAUSE ', 2),
            ('RETURN sample() AND 1', '', 4),
            ('RETURN sample() AND 1', 'PAUSE ', 2),
            ('FOR slots[sample()]=1 TO 2 DO n=n+1 ENDFOR RETURN 1', '', 4),
            ('FOR slots[sample()]=1 TO 2 DO n=n+1 ENDFOR RETURN 1', 'PAUSE ', 2),
            ('RETURN ARRAY_LEN(slots,sample())', '', 4),
            ('RETURN ARRAY_LEN(slots,sample())', 'PAUSE ', 2),
            ('RETURN ABS(sample())', '', 4),
            ('RETURN ABS(sample())', 'PAUSE ', 2),
            ('RETURN make_array()[1]', '', 4),
            ('RETURN make_array()[1]', 'PAUSE ', 2),
            ('slots=make_array() RETURN slots[1]', '', 4),
            ('slots=make_array() RETURN slots[1]', 'PAUSE ', 2),
            ('prepare(slots) RETURN slots[1]', '', 4),
            ('prepare(slots) RETURN slots[1]', 'PAUSE ', 2),
            ('USING rows[sample()] DO RETURN selected ENDUSING', '', 4),
            ('USING rows[sample()] DO RETURN selected ENDUSING', 'PAUSE ', 2),
            ('USING make_pick() DO RETURN selected ENDUSING', '', 4),
            ('USING make_pick() DO RETURN selected ENDUSING', 'PAUSE ', 2),
            ('USING route DO RETURN selected ENDUSING', '', 4),
            ('USING route[sample()] DO RETURN selected ENDUSING', '', 4),
            ('USING route[sample()] DO RETURN selected ENDUSING', 'PAUSE ', 2),
            ('REPEAT n=n+1 UNTIL n=EVAL(sample()) RETURN n', '', 4),
            ('REPEAT n=n+1 UNTIL n=EVAL(sample()) RETURN n', 'PAUSE ', 2),
            ('RETURN from_file(bank[1])', '', 4),
            ('RETURN from_file(bank[1])', 'PAUSE ', 2),
            ('WHILE n<1 DO n=sample() ENDWHILE RETURN 1', 'PAUSE ', 2),
            ('REPEAT n=n+1 UNTIL sample()=1 RETURN 1', 'PAUSE ', 2),
            ('IF sample()=1 THEN RETURN 1 ENDIF RETURN 1', '', 4),
            ('IF sample()=1 THEN RETURN 1 ENDIF RETURN 1', 'PAUSE ', 2),
            ('WHILE keep_going() DO n=n+1 ENDWHILE RETURN 1', '', 4),
            ('WHILE keep_going() DO n=n+1 ENDWHILE RETURN 1', 'PAUSE ', 2),
        ):
            with self.subTest(header=header, pause=pause):
                code = (
                    'PROGRAM MAIN TYPE item_t=STRUCTURE selected:INTEGER ENDSTRUCTURE '
                    'route_t=PATH NODEDATA=item_t PATHHEADER=item_t '
                    'VAR bank:ARRAY[1] OF FILE result,n:INTEGER '
                    f'ROUTINE sample:INTEGER BEGIN {pause}RETURN 1 END sample '
                    f'ROUTINE keep_going:BOOLEAN BEGIN {pause}RETURN FALSE END keep_going '
                    f'ROUTINE make_pick:item_t VAR item:item_t BEGIN {pause}item.selected=1 RETURN item END make_pick '
                    f'ROUTINE from_file(handle:FILE):INTEGER BEGIN {pause}RETURN 1 END from_file '
                    f'ROUTINE make_array:ARRAY[1] OF INTEGER VAR cell:ARRAY[1] OF INTEGER '
                    f'BEGIN {pause}cell[1]=1 RETURN cell END make_array '
                    f'ROUTINE make_path:route_t VAR v:route_t BEGIN {pause}RETURN v END make_path '
                    f"ROUTINE make_name:STRING[8] BEGIN {pause}RETURN 'payload' END make_name "
                    f'ROUTINE make_queues:ARRAY[1] OF QUEUE_TYPE VAR v:ARRAY[1] OF QUEUE_TYPE '
                    f'BEGIN {pause}RETURN v END make_queues '
                    f'ROUTINE make_routes:ARRAY[1] OF route_t VAR v:ARRAY[1] OF route_t '
                    f'BEGIN {pause}RETURN v END make_routes '
                    f'ROUTINE prepare(cells:ARRAY[1] OF INTEGER) BEGIN {pause}cells[1]=1 END prepare '
                    'ROUTINE slot_for:INTEGER VAR i:INTEGER label_text:STRING[8] slots,copied:ARRAY[1] OF INTEGER '
                    'rows:ARRAY[1] OF item_t points:ARRAY[1] OF VECTOR route:route_t '
                    'queues:ARRAY[1] OF QUEUE_TYPE routes:ARRAY[1] OF route_t item:item_t '
                    f'BEGIN n=0 {header} END slot_for '
                    "BEGIN OPEN FILE bank[1]('RB','payload') result=0 READ bank[slot_for()](result) "
                    'CLOSE FILE bank[1] END MAIN'
                )
                plan = extract(translate(code, cooperative=True).python_source)
                continuation = named_file_continuation_end(plan, {'MAIN': plan}, plan['body'], 1, tick=lambda: None)
                self.assertEqual(continuation, end)

    def test_linked_file_index_keeps_loop_over_analysis_budget_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[slot_for(tag)]('RB','payload') READ bank[slot_for(tag)](result) "
                    'CLOSE FILE bank[slot_for(tag)]',
            'VAR tag:STRING[4] bank:ARRAY[2] OF FILE result:INTEGER',
            'ROUTINE slot_for(value:STRING[4]):INTEGER VAR remaining:INTEGER '
            "BEGIN IF value='A' THEN remaining=1 ELSE remaining=33 ENDIF "
            'WHILE remaining>0 DO remaining=remaining-1 ENDWHILE '
            "IF value='A' THEN RETURN 1 ELSE RETURN 2 ENDIF END slot_for",
        )
        variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value='Z')]
        report = self.create(main, discover=True, context=dict(
            variables=variables, files={'payload': {'hex': '29000000'}},
        ))['inputs']['template']['discovery']
        self.assertFalse(report['complete'])
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_indexes_do_not_reuse_receiver_after_selector_write(self):
        selector = 'bank[slot_for(tag)]'
        main = self.module(
            'MAIN', f"OPEN FILE {selector}('RB','payload') tag='Z' READ {selector}(result) CLOSE FILE {selector}",
            'VAR tag:STRING[4] bank:ARRAY[2] OF FILE result:INTEGER',
            "ROUTINE slot_for(value:STRING[4]):INTEGER BEGIN IF value='A' THEN RETURN 1 ELSE RETURN 2 ENDIF END slot_for",
        )
        for tag, expected_status in (('A', 'failed'), ('Z', 'completed')):
            with self.subTest(tag=tag):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag)]
                doc = self.folder / f'changed-file-index-{tag}.run.json'
                report = create_project_document(
                    [main], doc, entry='MAIN', discover=True,
                    context=dict(variables=variables, files={'payload': {'hex': '29000000'}}),
                )['inputs']['template']['discovery']
                self.assertFalse(report['complete'], report)
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], expected_status, result['error'])
                if expected_status == 'completed':
                    self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_index_continuation_stops_at_suspending_selector_or_payload_call(self):
        from karel2py.input_contract import extract
        from karel2py.input_task_segments import named_file_continuation_end

        routine = 'ROUTINE index_for:INTEGER BEGIN RETURN find_index() END index_for '
        for operation, pause, end in (
            ('READ bank[index_for()](result)', '', 4),
            ('READ bank[index_for()](result)', 'PAUSE ', 2),
            ('WRITE bank[1](index_for())', '', 2),
            ('ready=UNINIT(bank[index_for()])', '', 4),
            ('ready=UNINIT(bank[index_for()])', 'PAUSE ', 2),
            ('ready=UNINIT(flags[index_for()])', '', 2),
            ('result=BYTES_LEFT(bank[index_for()])', '', 4),
            ('SET_FILE_POS(bank[index_for()],0,result)', '', 4),
            ('SET_FILE_POS(bank[index_for()],0,result)', 'PAUSE ', 2),
            ('SET_FILE_POS(bank[1],index_for(),result)', '', 2),
            ('BYTES_AHEAD(bank[index_for()],counts[1],result)', '', 4),
            ('BYTES_AHEAD(bank[1],counts[index_for()],result)', 'PAUSE ', 2),
            ('SET_FILE_ATR(standby[index_for()],ATR_REVERSE)', '', 4),
            ('CLR_IO_STAT(bank[index_for()])', '', 4),
        ):
            with self.subTest(operation=operation, pause=pause):
                code = (
                    'PROGRAM MAIN VAR bank,standby:ARRAY[1] OF FILE flags:ARRAY[1] OF BOOLEAN '
                    'counts:ARRAY[1] OF INTEGER ready:BOOLEAN visits,result:INTEGER '
                    f'ROUTINE find_index:INTEGER BEGIN {pause}RETURN 1 END find_index '
                    f"{routine} BEGIN OPEN FILE bank[1]('RW','payload') visits=0 "
                    f'{operation} CLOSE FILE bank[1] END MAIN'
                )
                plan = extract(translate(code, cooperative=True).python_source)
                self.assertEqual(named_file_continuation_end(plan, {'MAIN': plan}, plan['body'], 1, tick=lambda: None),
                                 end)

    def test_linked_file_index_routine_leaves_out_of_bounds_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') READ bank[slot_for(tag)](result) CLOSE FILE bank[1]",
            'VAR tag:STRING[4] bank:ARRAY[2] OF FILE result:INTEGER',
            "ROUTINE slot_for(value:STRING[4]):INTEGER BEGIN IF value='A' THEN RETURN 1 ELSE RETURN 3 ENDIF END slot_for",
        )
        variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value='Z')]
        report = self.create(main, discover=True, context=dict(
            variables=variables, files={'payload': {'hex': '29000000'}},
        ))['inputs']['template']['discovery']
        self.assertFalse(report['complete'], report)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('array index 3 outside 1..2', result['error']['message'].lower())

    def test_linked_string_order_discards_a_comparison_after_aliased_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF left_tag<right_tag THEN "
                    'IF change_tag THEN replace_tag(right_tag,replacement) ENDIF '
                    'IF left_tag>=right_tag THEN READ bank[1](result) result=result+adjustment '
                    'ELSE result=fallback ENDIF ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag,replacement:STRING[4] bank:ARRAY[1] OF FILE '
            'change_tag:BOOLEAN result,adjustment,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        for left, right, change, expected in (('M', 'P', True, 42), ('M', 'P', False, 17), ('P', 'M', True, 17)):
            with self.subTest(left=left, right=right, change=change):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='CHANGE_TAG', type='BOOLEAN', value=change),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 4], value='A'),
                             dict(program='MAIN', path='ADJUSTMENT', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'aliased-order-{left}-{right}-{change}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('ADJUSTMENT', 'conditional'), ('CHANGE_TAG', 'conditional'), ('FALLBACK', 'conditional'),
                    ('LEFT_TAG', 'required'), ('REPLACEMENT', 'conditional'), ('RIGHT_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_applies_a_later_upper_bound_through_a_chain(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (tags[1]<tags[2]) AND (tags[2]<=tags[3]) AND (tags[3]<='M') THEN "
                    "SELECT tags[1] OF CASE('M','N'): result=impossible "
                    "CASE('L'): READ bank[STR_LEN(tags[1])](result) ELSE: result=fallback ENDSELECT "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[3] OF STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER',
        )
        cases = ((['L', 'M', 'M'], 41), (['M', 'N', 'N'], 17), (['K', 'L', 'M'], 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 3, ['STRING', 4]], value=tags),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('late-upper-bound-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('TAGS[1]', 'required'), ('TAGS[2]', 'required'),
                    ('TAGS[3]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_later_bound_can_determine_a_file_subscript(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (tag>='B') AND (tag<upper_tag) AND (upper_tag='C') THEN "
                    'READ bank[ORD(tag,1)-65](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tag:STRING[1] upper_tag:STRING[4] bank:ARRAY[1] OF FILE result,fallback:INTEGER',
        )
        for tag, upper, expected in (('B', 'C', 41), ('C', 'C', 17), ('B', 'D', 17)):
            with self.subTest(tag=tag, upper=upper):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 1], value=tag),
                             dict(program='MAIN', path='UPPER_TAG', type=['STRING', 4], value=upper),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'late-singleton-{tag}-{upper}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('TAG', 'required'), ('UPPER_TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_does_not_apply_a_new_bound_after_alias_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF left_tag<right_tag THEN "
                    'IF change_tag THEN replace_tag(right_tag,replacement) ENDIF '
                    "IF right_tag='M' THEN SELECT left_tag OF CASE('M'): READ bank[1](result) "
                    'result=result+adjustment ELSE: result=fallback ENDSELECT '
                    'ELSE result=fallback ENDIF ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag,replacement:STRING[4] bank:ARRAY[1] OF FILE change_tag:BOOLEAN '
            'result,adjustment,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        for left, right, change, expected in (('M', 'Z', True, 42), ('M', 'Z', False, 17), ('L', 'M', False, 17)):
            with self.subTest(left=left, right=right, change=change):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='CHANGE_TAG', type='BOOLEAN', value=change),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 4], value='M'),
                             dict(program='MAIN', path='ADJUSTMENT', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'late-bound-after-write-{left}-{right}-{change}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('ADJUSTMENT', 'conditional'), ('CHANGE_TAG', 'conditional'), ('FALLBACK', 'conditional'),
                    ('LEFT_TAG', 'required'), ('REPLACEMENT', 'conditional'), ('RIGHT_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_uses_two_strict_steps_for_a_file_subscript(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (tags[1]>='A') AND (tags[1]<tags[2]) AND (tags[2]<tags[3]) AND (tags[3]='C') THEN "
                    'READ bank[ORD(tags[1],1)-64](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[3] OF STRING[1] bank:ARRAY[1] OF FILE result,fallback:INTEGER',
        )
        cases = ((['A', 'B', 'C'], 41), (['B', 'C', 'C'], 17), (['A', 'B', 'D'], 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 3, ['STRING', 1]], value=tags),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('two-strict-steps-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('TAGS[1]', 'required'), ('TAGS[2]', 'conditional'),
                    ('TAGS[3]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_uses_each_intermediate_cell_capacity(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (left_tag>='B') AND (left_tag<middle_tag) AND (middle_tag<upper_tag) AND (upper_tag='C') THEN "
                    'READ bank[ORD(left_tag,1)-65](result) ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,upper_tag:STRING[1] middle_tag:STRING[2] bank:ARRAY[1] OF FILE result,fallback:INTEGER',
        )
        for left, middle, upper, expected in (('B', 'BA', 'C', 41), ('B', 'B', 'C', 17), ('C', 'CA', 'D', 17)):
            with self.subTest(left=left, middle=middle, upper=upper):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 1], value=left),
                             dict(program='MAIN', path='MIDDLE_TAG', type=['STRING', 2], value=middle),
                             dict(program='MAIN', path='UPPER_TAG', type=['STRING', 1], value=upper),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'intermediate-width-{left}-{middle}-{upper}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'), ('MIDDLE_TAG', 'conditional'),
                    ('UPPER_TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_keeps_chain_widths_when_a_join_repairs_cells(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF choose THEN IF (tags[1]<tags[2]) AND (tags[2]<tags[3]) THEN offset=1 '
                    "ELSE tags[1]='A' tags[2]='B' tags[3]='C' offset=2 ENDIF "
                    "ELSE tags[1]='A' tags[2]='B' tags[3]='C' offset=3 ENDIF "
                    "IF (tags[1]>='A') AND (tags[3]='C') THEN "
                    'READ bank[ORD(tags[1],1)-64](result) result=result+offset '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[3] OF STRING[1] bank:ARRAY[1] OF FILE choose:BOOLEAN result,offset,fallback:INTEGER',
        )
        cases = ((True, ['A', 'B', 'C'], 42), (True, ['B', 'A', 'C'], 43), (False, ['B', 'C', 'D'], 44))
        for choose, tags, expected in cases:
            with self.subTest(choose=choose, tags=tags):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 3, ['STRING', 1]], value=tags),
                             dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / (f'joined-chain-width-{choose}-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('CHOOSE', 'required'), ('FALLBACK', 'conditional'), ('TAGS[1]', 'conditional'),
                    ('TAGS[2]', 'conditional'), ('TAGS[3]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_order_reaches_a_case_after_the_last_cell_is_written(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (tags[1]<tags[2]) AND (tags[2]<tags[3]) THEN '
                    'IF change_tag THEN replace_tag(tags[3],replacement) ENDIF '
                    "IF tags[3]='C' THEN SELECT tags[1] OF CASE('B'): READ bank[1](result) result=result+adjustment "
                    'ELSE: result=fallback ENDSELECT ELSE result=fallback ENDIF ELSE result=fallback ENDIF '
                    'CLOSE FILE bank[1]',
            'VAR tags:ARRAY[3] OF STRING[1] bank:ARRAY[1] OF FILE change_tag:BOOLEAN replacement:STRING[1] '
            'result,adjustment,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[1]; value:STRING[1]) BEGIN dst=value END replace_tag',
        )
        cases = ((['B', 'C', 'D'], True, 42), (['B', 'C', 'D'], False, 17), (['A', 'B', 'C'], False, 17))
        for tags, change, expected in cases:
            with self.subTest(tags=tags, change=change):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 3, ['STRING', 1]], value=tags),
                             dict(program='MAIN', path='CHANGE_TAG', type='BOOLEAN', value=change),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 1], value='C'),
                             dict(program='MAIN', path='ADJUSTMENT', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / (f'strict-chain-write-{change}-' + '-'.join(tags) + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('ADJUSTMENT', 'conditional'), ('CHANGE_TAG', 'conditional'), ('FALLBACK', 'conditional'),
                    ('REPLACEMENT', 'conditional'), ('TAGS[1]', 'required'), ('TAGS[2]', 'required'),
                    ('TAGS[3]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_keeps_an_unchanged_value_after_a_reference_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (left_tag=right_tag) AND (right_tag='B') THEN "
                    'replace_tag(right_tag,replacement) READ bank[ORD(left_tag,1)-65](result) '
                    "IF right_tag='STOP' THEN result=result+bonus ENDIF "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag,replacement:STRING[4] bank:ARRAY[1] OF FILE result,bonus,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        cases = (('B', 'B', 'STOP', 42), ('B', 'B', 'A', 41), ('B', 'A', 'STOP', 17))
        for left, right, replacement, expected in cases:
            with self.subTest(left=left, right=right, replacement=replacement):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 4], value=replacement),
                             dict(program='MAIN', path='BONUS', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'kept-value-{left}-{right}-{replacement}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('BONUS', 'conditional'), ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'),
                    ('REPLACEMENT', 'conditional'), ('RIGHT_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_keeps_bounded_choices_after_its_witness_changes(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (left_tag=right_tag) AND (right_tag>='A') AND (right_tag<='B') THEN "
                    'replace_tag(right_tag,replacement) SELECT left_tag OF '
                    "CASE('A'): READ bank[1](result) CASE('B'): result=23 "
                    'ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag,replacement:STRING[1] bank:ARRAY[1] OF FILE result,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[1]; value:STRING[1]) BEGIN dst=value END replace_tag',
        )
        for left, right, expected in (('A', 'A', 41), ('B', 'B', 23), ('A', 'B', 17)):
            with self.subTest(left=left, right=right):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 1], value=left),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 1], value=right),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 1], value='C'),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'kept-choices-{left}-{right}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'),
                    ('REPLACEMENT', 'conditional'), ('RIGHT_TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_keeps_an_exclusion_after_an_aggregate_write(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') IF (tag<>prefs.label) AND (prefs.label='M') THEN "
                    "replacement.label='L' replacement.weight=2 prefs=replacement "
                    "SELECT tag OF CASE('M'): result=impossible CASE('L'): READ bank[STR_LEN(tag)](result) "
                    "IF prefs.label='L' THEN result=result+bonus ENDIF "
                    'ELSE: result=fallback ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE label:STRING[4] weight:INTEGER ENDSTRUCTURE '
            'VAR prefs,replacement:pref_t tag:STRING[4] bank:ARRAY[1] OF FILE result,bonus,fallback,impossible:INTEGER',
        )
        schema = ['STRUCTURE', 'PREF_T', [['LABEL', ['STRING', 4]], ['WEIGHT', ['INTEGER']]]]
        for tag, old_label, expect in (('L', 'M', 42), ('M', 'M', 17), ('X', 'M', 17)):
            with self.subTest(tag=tag, old_label=old_label):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value=tag),
                             dict(program='MAIN', path='PREFS', type=schema, value={'LABEL': old_label, 'WEIGHT': 1}),
                             dict(program='MAIN', path='BONUS', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'kept-exclusion-{tag}-{old_label}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('BONUS', 'conditional'), ('FALLBACK', 'conditional'), ('PREFS.LABEL', 'required'),
                    ('TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expect)

    def test_linked_string_pair_keeps_equality_after_writing_the_middle_cell(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (tags[1]=tags[2]) AND (tags[2]=tags[3]) THEN replace_tag(tags[2],replacement) '
                    'SELECT tags[1] OF CASE(tags[3]): READ bank[1](result) '
                    "IF (tags[2]='STOP') AND (tags[1]='RUN') THEN result=result+bonus ENDIF "
                    'ELSE: result=impossible ENDSELECT ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR tags:ARRAY[3] OF STRING[4] replacement:STRING[4] bank:ARRAY[1] OF FILE '
            'result,bonus,impossible,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; value:STRING[4]) BEGIN dst=value END replace_tag',
        )
        cases = ((['RUN', 'RUN', 'RUN'], 'STOP', 42), (['RUN', 'RUN', 'RUN'], 'RUN', 41),
                 (['RUN', 'STOP', 'RUN'], 'STOP', 17))
        for tags, replacement, expected in cases:
            with self.subTest(tags=tags, replacement=replacement):
                variables = [dict(program='MAIN', path='TAGS', type=['ARRAY', 3, ['STRING', 4]], value=tags),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 4], value=replacement),
                             dict(program='MAIN', path='BONUS', type='INTEGER', value=1),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / ('equality-after-bridge-' + '-'.join(tags) + '-' + replacement + '.run.json')
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('BONUS', 'conditional'), ('FALLBACK', 'conditional'), ('REPLACEMENT', 'conditional'),
                    ('TAGS[1]', 'required'), ('TAGS[2]', 'required'), ('TAGS[3]', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_keeps_a_narrow_capacity_after_writing_the_bridge(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (left_tag=bridge_tag) AND (bridge_tag=right_tag) THEN replace_tag(bridge_tag,replacement) '
                    "SELECT right_tag OF CASE('AA'): result=impossible "
                    "CASE('A'): READ bank[STR_LEN(left_tag)](result) ELSE: result=fallback ENDSELECT "
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'VAR left_tag,right_tag:STRING[4] bridge_tag,replacement:STRING[1] bank:ARRAY[1] OF FILE '
            'result,impossible,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[1]; value:STRING[1]) BEGIN dst=value END replace_tag',
        )
        for left, bridge, right, expected in (('A', 'A', 'A', 41), ('AA', 'A', 'AA', 17), ('X', 'X', 'X', 17)):
            with self.subTest(left=left, bridge=bridge, right=right):
                variables = [dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='MAIN', path='BRIDGE_TAG', type=['STRING', 1], value=bridge),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='MAIN', path='REPLACEMENT', type=['STRING', 1], value='X'),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'capacity-after-bridge-{left}-{bridge}-{right}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('BRIDGE_TAG', 'required'), ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'),
                    ('REPLACEMENT', 'conditional'), ('RIGHT_TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_string_pair_keeps_inequality_after_replacing_both_bridge_fields(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'IF (left_tag=prefs.first_tag) AND (prefs.first_tag<>prefs.last_tag) AND (prefs.last_tag=right_tag) THEN '
                    "replacement.first_tag='Z' replacement.last_tag='Z' prefs=replacement "
                    'SELECT left_tag OF CASE(right_tag): result=impossible ELSE: READ bank[1](result) ENDSELECT '
                    'ELSE result=fallback ENDIF CLOSE FILE bank[1]',
            'TYPE pref_t=STRUCTURE first_tag:STRING[4] last_tag:STRING[4] ENDSTRUCTURE '
            'VAR prefs,replacement:pref_t left_tag,right_tag:STRING[4] bank:ARRAY[1] OF FILE '
            'result,impossible,fallback:INTEGER',
        )
        schema = ['STRUCTURE', 'PREF_T', [['FIRST_TAG', ['STRING', 4]], ['LAST_TAG', ['STRING', 4]]]]
        for first, last, expected in (('RUN', 'STOP', 41), ('RUN', 'RUN', 17), ('X', 'STOP', 17)):
            with self.subTest(first=first, last=last):
                variables = [dict(program='MAIN', path='PREFS', type=schema,
                                  value={'FIRST_TAG': first, 'LAST_TAG': last}),
                             dict(program='MAIN', path='LEFT_TAG', type=['STRING', 4], value='RUN'),
                             dict(program='MAIN', path='RIGHT_TAG', type=['STRING', 4], value=last),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'inequality-after-record-bridge-{first}-{last}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [(row['code'], row['message']) for row in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('LEFT_TAG', 'required'), ('PREFS.FIRST_TAG', 'required'),
                    ('PREFS.LAST_TAG', 'conditional'), ('RIGHT_TAG', 'conditional'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_select_equality_leaves_unbounded_file_index_partial(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    'SELECT tag OF CASE(tag_label): READ bank[STR_LEN(tag)-2](result) '
                    'ELSE: result=0 ENDSELECT CLOSE FILE bank[1]',
            'VAR tag,tag_label:STRING[4] bank:ARRAY[1] OF FILE result:INTEGER',
        )
        variables = [dict(program='MAIN', path=name, type=['STRING', 4], value='RUN')
                     for name in ('TAG', 'TAG_LABEL')]
        prepared = self.create(main, discover=True,
                               context=dict(files={'payload': {'hex': '29000000'}}, variables=variables))
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['complete'], report)
        self.assertEqual({row['path'] for row in report['inputs']}, {'TAG', 'TAG_LABEL'})
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_guard_forgets_string_exclusion_after_store(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (tag='RUN') AND NOT UNINIT(bank[1]) THEN READ bank[1](result) ELSE "
                    "replace_tag(tag,replacement) IF tag='RUN' THEN result=recovered ELSE result=fallback ENDIF "
                    'ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[1] OF FILE tag:STRING[4] replacement:STRING[4] result,recovered,fallback:INTEGER',
            'ROUTINE replace_tag(dst:STRING[4]; src:STRING[4]) BEGIN dst=src END replace_tag',
        )
        variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value='STOP'),
                     dict(program='MAIN', path='REPLACEMENT', type=['STRING', 4], value='RUN'),
                     dict(program='MAIN', path='RECOVERED', type='INTEGER', value=29),
                     dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
        doc = self.folder / 'editable-string-replaced.run.json'
        report = create_project_document([main], doc, entry='MAIN', discover=True,
                                         context=dict(files={'payload': {'hex': '29000000'}},
                                                      variables=variables))['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
            ('FALLBACK', 'conditional'), ('RECOVERED', 'conditional'), ('REPLACEMENT', 'conditional'),
            ('TAG', 'required'),
        ])
        result = runner.run_document(doc)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 29)

    def test_linked_file_guard_uses_string_capacity_to_exclude_an_impossible_match(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (tag<>'RUN') AND NOT UNINIT(bank[1]) THEN READ bank[1](result) "
                    'ELSE result=impossible ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[1] OF FILE tag:STRING[1] result,impossible:INTEGER',
        )
        variables = [dict(program='MAIN', path='TAG', type=['STRING', 1], value='R')]
        doc = self.folder / 'editable-string-capacity.run.json'
        report = create_project_document([main], doc, entry='MAIN', discover=True,
                                         context=dict(files={'payload': {'hex': '29000000'}},
                                                      variables=variables))['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('TAG', 'required')])
        result = runner.run_document(doc)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 41)

    def test_linked_file_guard_keeps_string_exclusion_across_merge_with_known_value(self):
        main = self.module(
            'MAIN', "OPEN FILE bank[1]('RB','payload') "
                    "IF (tag='RUN') AND NOT UNINIT(bank[1]) THEN READ bank[1](result) ELSE "
                    "IF retag THEN tag='STOP' ELSE result=0 ENDIF "
                    "IF tag='RUN' THEN result=impossible ELSE result=fallback ENDIF "
                    'ENDIF CLOSE FILE bank[1]',
            'VAR bank:ARRAY[1] OF FILE tag:STRING[4] retag:BOOLEAN result,impossible,fallback:INTEGER',
        )
        for retag in (True, False):
            with self.subTest(retag=retag):
                variables = [dict(program='MAIN', path='TAG', type=['STRING', 4], value='PAUS'),
                             dict(program='MAIN', path='RETAG', type='BOOLEAN', value=retag),
                             dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17)]
                doc = self.folder / f'editable-string-merged-{retag}.run.json'
                report = create_project_document([main], doc, entry='MAIN', discover=True,
                                                 context=dict(files={'payload': {'hex': '29000000'}},
                                                              variables=variables))['inputs']['template']['discovery']
                self.assertTrue(report['complete'], report['unresolved'])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [
                    ('FALLBACK', 'conditional'), ('RETAG', 'conditional'), ('TAG', 'required'),
                ])
                result = runner.run_document(doc)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['RESULT'], 17)

    def test_linked_unguarded_maybe_closed_file_read_stays_partial(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('RB','payload') ENDIF result=77 READ stream(result)",
            'VAR stream:FILE choose:BOOLEAN result:INTEGER',
        )
        for choose, expected in ((True, 41), (False, 77)):
            with self.subTest(choose=choose):
                context = dict(files={'payload': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'unguarded-file-read-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed' if choose else 'failed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_optional_file_guard_and_delete_keep_other_transfers_precise(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE opt('WB','opt.bin') WRITE opt(19) CLOSE FILE opt "
                    "OPEN FILE opt('RB','opt.bin') ENDIF "
                    'IF NOT UNINIT(opt) THEN READ opt(head) CLOSE FILE opt ELSE head=0 ENDIF '
                    "OPEN FILE seed('RB','steady.bin') READ seed(n) CLOSE FILE seed "
                    "DELETE_FILE('opt.bin',FALSE,gone) FILE_LIST('*.bin',0,0,names,count,s) "
                    "IF (count=1) AND (s=0) AND (names[1]='steady.bin') THEN "
                    'IF gone=0 THEN result=n+head+low ELSE result=n+high ENDIF '
                    'ELSE result=unexpected ENDIF',
            'VAR opt,seed:FILE choose:BOOLEAN names:ARRAY[2] OF STRING[16] '
            'head,n,gone,count,s,result,low,high,unexpected:INTEGER',
        )
        for choose, deleted, expected in ((True, 0, 65), (False, 1, 48)):
            with self.subTest(choose=choose):
                context = dict(files={'steady.bin': {'hex': '29000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=5),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=7),
                ])
                doc = self.folder / f'optional-file-delete-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['GONE'], values['COUNT'], values['RESULT']), (deleted, 1, expected))
                self.assertEqual(results['context']['files'], {'steady.bin': {'hex': '29000000'}})

    def test_linked_optional_file_preserves_stable_batch_plans_and_overwrite(self):
        main = self.module(
            'MAIN', "IF choose THEN DELETE_FILE('maybe.dat',FALSE,deleted) ELSE deleted=1 ENDIF "
                    "COPY_FILE('*.log','*.saved',FALSE,FALSE,copied) MOVE_FILE('RD:jobs/*.kl',moved) "
                    "FILE_LIST('*.saved',0,0,names,count,s) PRINT_FILE('maybe.dat',FALSE,printed) "
                    "COPY_FILE('steady.dat','maybe.dat',TRUE,FALSE,replaced) "
                    "OPEN FILE f('RO','maybe.dat') READ f(n) CLOSE FILE f "
                    "IF (copied=0) AND (moved=0) AND (count=1) AND (s=0) AND (replaced=0) "
                    "AND (names[1]='fixed.saved') THEN "
                    'IF printed=0 THEN result=n+old ELSE result=n+missing ENDIF ELSE result=unexpected ENDIF',
            'VAR choose:BOOLEAN f:FILE names:ARRAY[2] OF STRING[16] '
            'deleted,copied,moved,count,s,printed,replaced,n,result,old,missing,unexpected:INTEGER',
        )
        for choose, printed, expected in ((True, 1, 47), (False, 0, 44)):
            with self.subTest(choose=choose):
                context = dict(files={'fixed.log': 'log', 'RD:jobs/a.kl': 'job', 'steady.dat': '41', 'maybe.dat': 'old'},
                               variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='OLD', type='INTEGER', value=3),
                    dict(program='MAIN', path='MISSING', type='INTEGER', value=6),
                ])
                doc = self.folder / f'optional-file-batches-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('MISSING', 'conditional'), ('OLD', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['PRINTED'], values['RESULT']), (printed, expected))
                self.assertEqual(results['text_output'], '' if choose else 'old')
                files = results['context']['files']
                self.assertEqual(files['fixed.saved']['hex'], '6c6f67')
                self.assertEqual(files['FR:jobs/a.kl']['hex'], '6a6f62')
                self.assertNotIn('RD:jobs/a.kl', files)
                self.assertEqual(files['maybe.dat']['hex'], '3431')

    def test_linked_optional_file_append_creates_and_then_truncate_drops_old_bytes(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE seed('WB','maybe') WRITE seed(19) CLOSE FILE seed ENDIF "
                    "OPEN FILE f('AB','maybe') WRITE f(41) pos=GET_FILE_POS(f) CLOSE FILE f "
                    "OPEN FILE f('RB','maybe') READ f(head) CLOSE FILE f "
                    "OPEN FILE f('WB','maybe') WRITE f(7) CLOSE FILE f "
                    "OPEN FILE f('RB','maybe') READ f(last) CLOSE FILE f "
                    'IF last=7 THEN SELECT pos OF CASE(8): result=head+high CASE(4): result=head+low ENDSELECT '
                    'ELSE result=unexpected ENDIF',
            'VAR seed,f:FILE choose:BOOLEAN head,last,pos,result,high,low,unexpected:INTEGER',
        )
        for choose, head, pos, expected in ((True, 19, 8, 24), (False, 41, 4, 44)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=5),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=3),
                ])
                doc = self.folder / f'optional-file-append-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['HEAD'], values['POS'], values['RESULT']), (head, pos, expected))
                self.assertEqual(results['context']['files']['maybe']['hex'], '07000000')

    def test_linked_optional_file_copy_rename_and_move_preserve_each_effect(self):
        operations = (
            ("COPY_FILE('*.bin','*.out',FALSE,FALSE,s)", 'a.bin', 'a.out', True),
            ("RENAME_FILE('*.bin','*.out',FALSE,s)", 'a.bin', 'a.out', False),
            ("MOVE_FILE('RD:jobs/*.bin',s)", 'RD:jobs/a.bin', 'FR:jobs/a.bin', False),
            ("COPY_FILE('a.bin','a.out',FALSE,FALSE,s)", 'a.bin', 'a.out', True),
            ("RENAME_FILE('a.bin','a.out',FALSE,s)", 'a.bin', 'a.out', False),
        )
        for index, (operation, source, target, keeps_source) in enumerate(operations):
            main = self.module(
                'MAIN', f"IF choose THEN OPEN FILE seed('WB','{source}') WRITE seed(41) CLOSE FILE seed ENDIF "
                        f"{operation} IF s=0 THEN OPEN FILE f('RB','{target}') READ f(result) CLOSE FILE f "
                        'ELSE IF s=1 THEN result=missing ELSE result=unexpected ENDIF ENDIF',
                'VAR seed,f:FILE choose:BOOLEAN result,s,missing,unexpected:INTEGER',
            )
            for choose in (True, False):
                with self.subTest(operation=operation, choose=choose):
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                        dict(program='MAIN', path='MISSING', type='INTEGER', value=17),
                    ])
                    doc = self.folder / f'optional-file-operation-{index}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required'), ('MISSING', 'conditional')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    self.assertEqual((values['S'], values['RESULT']), (0, 41) if choose else (1, 17))
                    names = set(results['context']['files'])
                    self.assertEqual(names, ({source, target} if keeps_source else {target}) if choose else set())

    def test_linked_file_cursor_services_keep_handle_and_status_across_operand_pauses(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "OPEN FILE streams[1]('RB','data') OPEN FILE streams[2]('RB','other') "
                     'slot=1 status[1]=97 remaining[1]=91 remaining[2]=93 '
                     'SET_FILE_POS(streams[slot],(1+seek_pos())-1,status[slot]) '
                     'BYTES_AHEAD(streams[1],remaining[1+output_offset()],check_status) '
                     'READ streams[1](result) other_pos=GET_FILE_POS(streams[2]) '
                     'CLOSE FILE streams[1] CLOSE FILE streams[2]',
            'VAR streams:ARRAY[2] OF FILE status,remaining:ARRAY[2] OF INTEGER '
            'slot,check_status,result,other_pos:INTEGER near,first:BOOLEAN',
            'ROUTINE seek_pos:INTEGER BEGIN slot=2 IF near THEN PAUSE RETURN 4 ELSE PAUSE RETURN 8 ENDIF END seek_pos '
            'ROUTINE output_offset:INTEGER BEGIN IF first THEN PAUSE RETURN 0 ELSE PAUSE RETURN 1 ENDIF END output_offset',
        )
        files = {'data': {'hex': '0b0000001600000021000000'}, 'other': {'hex': '4d000000'}}
        for near, first in ((True, False), (False, True)):
            with self.subTest(near=near, first=first):
                doc_path = self.folder / f'paused-seek-{near}.run.json'
                doc = create_project_document([main, child], doc_path, entry='MAIN', discover=True, context={
                    'files': files, 'variables': [
                        dict(program='CHILD', path='NEAR', type='BOOLEAN', value=near),
                        dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first),
                    ],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation',
                                  'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST', 'NEAR'])
                outcome = runner.run_document(doc_path)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['CHILD']['values']
                self.assertEqual((values['STATUS'], values['CHECK_STATUS'], values['OTHER_POS']), ([97, 0], 0, 0))
                self.assertEqual((values['REMAINING'], values['RESULT']), ([91, 8], 22) if near else ([4, 93], 33))

    def test_linked_rejected_seek_keeps_cursor_after_paused_offset(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "OPEN FILE stream('RB','data') SET_FILE_POS(stream,4,s) "
                     'SET_FILE_POS(stream,target_pos(),s) cursor=GET_FILE_POS(stream) '
                     'READ stream(result) CLOSE FILE stream',
            'VAR stream:FILE allowed:BOOLEAN s,cursor,result:INTEGER',
            'ROUTINE target_pos:INTEGER BEGIN IF allowed THEN PAUSE RETURN 8 ELSE PAUSE RETURN -2 ENDIF END target_pos',
        )
        target = self.folder / 'paused-invalid-seek.run.json'
        doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
            'files': {'data': {'hex': '0b0000001600000021000000'}},
            'variables': [dict(program='CHILD', path='ALLOWED', type='BOOLEAN', value=False)],
        })
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        outcome = runner.run_document(target)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['CHILD']['values']
        self.assertEqual((values['S'], values['CURSOR'], values['RESULT']), (2, 4, 22))

    def test_linked_file_attribute_keeps_closed_handle_through_paused_value(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "slot=1 SET_FILE_ATR(streams[slot],ATR_EOL,terminator()) "
                     "SET_FILE_ATR(streams[2],ATR_REVERSE) OPEN FILE streams[1]('WO','text') "
                     "OPEN FILE streams[2]('WB','binary') WRITE streams[1]('X',CR) WRITE streams[2](258::2) "
                     'CLOSE FILE streams[1] CLOSE FILE streams[2]',
            'VAR streams:ARRAY[2] OF FILE slot:INTEGER pipe:BOOLEAN',
            'ROUTINE terminator:INTEGER BEGIN slot=2 IF pipe THEN PAUSE RETURN 124 ELSE PAUSE RETURN 58 ENDIF END terminator',
        )
        for pipe, ending in ((True, b'|'), (False, b':')):
            with self.subTest(pipe=pipe):
                target = self.folder / f'paused-file-attribute-{pipe}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'files': {}, 'variables': [dict(program='CHILD', path='PIPE', type='BOOLEAN', value=pipe)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['PIPE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['context']['files'], {
                    'text': {'hex': (b'X' + ending).hex()}, 'binary': {'hex': '0102'},
                })

    def test_linked_open_file_keeps_handle_and_mode_through_two_branch_pauses(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', 'slot=1 OPEN FILE streams[slot](access_mode(),file_name()) '
                     'WRITE streams[1](7) CLOSE FILE streams[1] '
                     'IF UNINIT(streams[2]) THEN result=slot ELSE result=unused ENDIF',
            'VAR streams:ARRAY[2] OF FILE slot,result,unused:INTEGER truncate,first:BOOLEAN',
            "ROUTINE access_mode:STRING[2] BEGIN slot=2 IF truncate THEN PAUSE RETURN 'WB' "
            "ELSE PAUSE RETURN 'AB' ENDIF END access_mode "
            "ROUTINE file_name:STRING[8] BEGIN IF first THEN PAUSE RETURN 'one' "
            "ELSE PAUSE RETURN 'two' ENDIF END file_name",
        )
        for truncate, first in ((True, True), (False, False)):
            with self.subTest(truncate=truncate, first=first):
                target = self.folder / f'paused-open-{truncate}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'files': {'one': {'hex': '01000000'}, 'two': {'hex': '02000000'}},
                    'variables': [
                        dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first),
                        dict(program='CHILD', path='TRUNCATE', type='BOOLEAN', value=truncate),
                    ],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation',
                                  'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST', 'TRUNCATE'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                self.assertEqual(outcome['programs']['CHILD']['values']['RESULT'], 2)
                self.assertEqual(outcome['context']['files'], {
                    'one': {'hex': '07000000' if truncate else '01000000'},
                    'two': {'hex': '02000000' if truncate else '0200000007000000'},
                })

    def test_linked_open_file_resumes_its_receiver_index_before_access_arguments(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "slot=1 OPEN FILE streams[choose_stream()](access_mode(),'record') "
                     'WRITE streams[selected](19) CLOSE FILE streams[selected] '
                     'IF UNINIT(streams[slot]) THEN result=selected ELSE result=unused ENDIF',
            'VAR streams:ARRAY[2] OF FILE first:BOOLEAN slot,selected,result,unused:INTEGER',
            'ROUTINE choose_stream:INTEGER BEGIN IF first THEN selected=1 PAUSE RETURN selected '
            'ELSE selected=2 PAUSE RETURN selected ENDIF END choose_stream '
            "ROUTINE access_mode:STRING[2] BEGIN slot=3-selected PAUSE RETURN 'WB' END access_mode",
        )
        for first, selected in ((True, 1), (False, 2)):
            with self.subTest(first=first):
                target = self.folder / f'paused-open-receiver-{first}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'files': {}, 'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation',
                                  'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                self.assertEqual(outcome['programs']['CHILD']['values']['RESULT'], selected)
                self.assertEqual(outcome['context']['files'], {'record': {'hex': '13000000'}})

    def test_linked_wildcard_copy_keeps_sampled_source_through_paused_destination(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "source='src/*.bin' COPY_FILE(source,destination(),FALSE,FALSE,s) "
                     "IF s=0 THEN OPEN FILE f('RB','out/a.bin') ELSE OPEN FILE f('RB','busy/b.bin') ENDIF "
                     'READ f(result) CLOSE FILE f',
            'VAR source:STRING[20] conflict:BOOLEAN f:FILE s,result:INTEGER',
            "ROUTINE destination:STRING[20] BEGIN source='absent/*.bin' "
            "IF conflict THEN PAUSE RETURN 'busy/*.bin' ELSE PAUSE RETURN 'out/*.bin' ENDIF END destination",
        )
        files = {'src/a.bin': {'hex': '0b000000'}, 'src/b.bin': {'hex': '16000000'},
                 'busy/b.bin': {'hex': '4d000000'}}
        for conflict, expected in ((False, (0, 11)), (True, (2, 77))):
            with self.subTest(conflict=conflict):
                target = self.folder / f'paused-copy-file-{conflict}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'files': files, 'variables': [
                        dict(program='CHILD', path='CONFLICT', type='BOOLEAN', value=conflict),
                    ],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CONFLICT'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['S'], values['RESULT']), expected)
                output = files if conflict else files | {'out/a.bin': files['src/a.bin'], 'out/b.bin': files['src/b.bin']}
                self.assertEqual(result['context']['files'], output)

    def test_linked_file_list_resumes_nested_skip_before_selecting_count_output(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "pattern='*.bin' slot=1 counts[1]=97 names[2]='prior' "
                     'FILE_LIST(pattern,(1+skip_count())-1,0,names,counts[slot],s)',
            'VAR pattern:STRING[20] slot,s:INTEGER counts:ARRAY[2] OF INTEGER '
            'names:ARRAY[2] OF STRING[20] first:BOOLEAN',
            "ROUTINE skip_count:INTEGER BEGIN pattern='*.out' slot=2 "
            'IF first THEN PAUSE RETURN 0 ELSE PAUSE RETURN 1 ENDIF END skip_count',
        )
        files = {'a.bin': '', 'b.bin': '', 'z.out': ''}
        for first, names, count in ((True, ['a.bin', 'b.bin'], 2), (False, ['b.bin', 'prior'], 1)):
            with self.subTest(first=first):
                target = self.folder / f'paused-list-{first}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'files': files, 'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['NAMES'], values['COUNTS'], values['S']), (names, [97, count], 0))

    def test_linked_compare_file_keeps_handle_during_paused_boolean_argument(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', "OPEN FILE seed('WO','source') WRITE seed('AX',CR) CLOSE FILE seed "
                     "OPEN FILE reports[1]('WO','left') OPEN FILE reports[2]('WO','right') slot=1 "
                     "COMPARE_FILE('source','source',reports[slot],style(),n,s) "
                     'left_pos=GET_FILE_POS(reports[1]) right_pos=GET_FILE_POS(reports[2]) '
                     'CLOSE FILE reports[1] CLOSE FILE reports[2]',
            'VAR seed:FILE reports:ARRAY[2] OF FILE use_ascii:BOOLEAN slot,n,s,left_pos,right_pos:INTEGER',
            'ROUTINE style:BOOLEAN BEGIN slot=2 '
            'IF use_ascii THEN PAUSE RETURN TRUE ELSE PAUSE RETURN FALSE ENDIF END style',
        )
        for ascii_flag in (True, False):
            with self.subTest(ascii_flag=ascii_flag):
                target = self.folder / f'paused-compare-{ascii_flag}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'files': {}, 'variables': [
                        dict(program='CHILD', path='USE_ASCII', type='BOOLEAN', value=ascii_flag),
                    ],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['USE_ASCII'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                files = result['context']['files']
                self.assertEqual((values['SLOT'], values['S'], values['N'], values['RIGHT_POS']), (2, 0, 0, 0))
                self.assertGreater(values['LEFT_POS'], 0)
                self.assertEqual(values['LEFT_POS'], len(bytes.fromhex(files['left']['hex'])))
                self.assertEqual(files['right'], {'hex': ''})

    def test_linked_optional_wildcard_collision_keeps_the_batch_atomic(self):
        main = self.module(
            'MAIN', "OPEN FILE seed('WB','src/a.bin') WRITE seed(11) CLOSE FILE seed "
                    "OPEN FILE seed('WB','src/b.bin') WRITE seed(22) CLOSE FILE seed "
                    "IF conflict THEN OPEN FILE seed('WB','out/b.bin') WRITE seed(77) CLOSE FILE seed ENDIF "
                    "COPY_FILE('src/*.bin','out/*.bin',FALSE,FALSE,s) SELECT s OF "
                    "CASE(0): OPEN FILE f('RB','out/a.bin') READ f(result) CLOSE FILE f "
                    "CASE(2): OPEN FILE f('RB','out/b.bin') READ f(result) CLOSE FILE f ENDSELECT",
            'VAR seed,f:FILE conflict:BOOLEAN s,result:INTEGER',
        )
        for conflict, code, expected in ((True, 2, 77), (False, 0, 11)):
            with self.subTest(conflict=conflict):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CONFLICT', type='BOOLEAN', value=conflict),
                ])
                doc = self.folder / f'optional-file-collision-{conflict}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['S'], values['RESULT']), (code, expected))
                files = results['context']['files']
                self.assertEqual(set(files), {'src/a.bin', 'src/b.bin', 'out/b.bin'} |
                                 (set() if conflict else {'out/a.bin'}))
                self.assertEqual(files['out/b.bin']['hex'], '4d000000' if conflict else '16000000')

    def test_linked_wildcard_delete_follows_bounded_patterns_and_rejoins_before_listing(self):
        main = self.module(
            'MAIN', "OPEN FILE f('WB','a.tmp') CLOSE FILE f "
                    "IF choose THEN mask='*.tmp' ELSE mask='none*' ENDIF DELETE_FILE(mask,FALSE,s) "
                    "FILE_LIST('*.tmp',0,0,names,count,list_status) "
                    'SELECT count OF CASE(0): result=gone CASE(1): result=kept ENDSELECT',
            'VAR f:FILE choose:BOOLEAN mask:STRING[8] names:ARRAY[2] OF STRING[16] '
            'count,s,list_status,result,gone,kept:INTEGER',
        )
        for choose, expected in ((True, 17), (False, 41)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='GONE', type='INTEGER', value=17),
                    dict(program='MAIN', path='KEPT', type='INTEGER', value=41),
                ])
                doc = self.folder / f'named-file-delete-choices-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('GONE', 'conditional'), ('KEPT', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['S'], values['COUNT'], values['RESULT']),
                                 (0, 0, expected) if choose else (1, 1, expected))

    def test_linked_optional_file_read_open_stays_partial(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE f('WB','maybe.bin') WRITE f(19) CLOSE FILE f ENDIF "
                    "OPEN FILE f('RB','maybe.bin') READ f(n) CLOSE FILE f",
            'VAR f:FILE choose:BOOLEAN n:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)])
                doc = self.folder / f'optional-file-partial-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed' if choose else 'failed', results['error'])

    def test_linked_file_list_preserves_unwritten_rows_across_varying_pages(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE f('WB','maybe.bin') CLOSE FILE f ENDIF names[2]='keep' "
                    "FILE_LIST('*.bin',0,0,names,count,s) "
                    "IF (s=0) AND (names[1]='fixed.bin') THEN SELECT names[2] OF "
                    "CASE('keep'): result=low CASE('maybe.bin'): result=high ENDSELECT ELSE result=unexpected ENDIF",
            'VAR f:FILE choose:BOOLEAN names:ARRAY[2] OF STRING[16] count,s,result,low,high,unexpected:INTEGER',
        )
        for choose, row, count, expected in ((True, 'maybe.bin', 2, 41), (False, 'keep', 1, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'fixed.bin': ''}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=17),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=41),
                ])
                doc = self.folder / f'file-list-varying-page-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': None}])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['NAMES'], values['COUNT'], values['RESULT']), (['fixed.bin', row], count, expected))

    def test_linked_file_list_uses_bounded_pattern_skip_and_form(self):
        main = self.module(
            'MAIN', "IF logs THEN mask='*.log' ELSE mask='*.dat' ENDIF "
                    'IF first_page THEN offset=0 ELSE offset=1 ENDIF '
                    "IF valid THEN style=0 ELSE style=7 ENDIF names[1]='prior' names[2]='tail' count=77 "
                    'FILE_LIST(mask,offset,style,names,count,s) '
                    'SELECT s OF CASE(0): SELECT count OF CASE(0): result=empty_page CASE(1): result=listed '
                    'ENDSELECT CASE(2): result=bad_page ENDSELECT',
            'VAR logs,first_page,valid:BOOLEAN mask:STRING[12] names:ARRAY[2] OF STRING[16] '
            'offset,style,count,s,result,empty_page,listed,bad_page:INTEGER',
        )
        for logs, first, valid, row, count, code, expected in (
                (True, True, True, 'alpha.log', 1, 0, 41), (False, True, True, 'beta.dat', 1, 0, 41),
                (True, False, True, 'prior', 0, 0, 17), (False, False, False, 'prior', 77, 2, 61)):
            with self.subTest(logs=logs, first=first, valid=valid):
                inputs = (('LOGS', 'BOOLEAN', logs), ('FIRST_PAGE', 'BOOLEAN', first), ('VALID', 'BOOLEAN', valid),
                          ('EMPTY_PAGE', 'INTEGER', 17), ('LISTED', 'INTEGER', 41), ('BAD_PAGE', 'INTEGER', 61))
                context = dict(files={'alpha.log': '', 'beta.dat': ''}, variables=[
                    dict(program='MAIN', path=name, type=kind, value=value) for name, kind, value in inputs
                ])
                doc = self.folder / f'file-list-controls-{logs}-{first}-{valid}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(item['path'], item['certainty']) for item in report['inputs']],
                                 [('BAD_PAGE', 'conditional'), ('EMPTY_PAGE', 'conditional'), ('FIRST_PAGE', 'required'),
                                  ('LISTED', 'conditional'), ('LOGS', 'required'), ('VALID', 'required')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['NAMES'], values['COUNT'], values['S'], values['RESULT']),
                                 ([row, 'tail'], count, code, expected))

    def test_linked_file_list_retains_finite_size_metadata(self):
        small = f"{'item':<8}.{'dat':<11}{1:<5}" + ' ' * 15
        large = f"{'item':<8}.{'dat':<11}{8:<5}" + ' ' * 15
        main = self.module(
            'MAIN', "OPEN FILE f('WB','item.dat') IF choose THEN WRITE f(19::1) ELSE WRITE f(23,24) ENDIF CLOSE FILE f "
                    "FILE_LIST('*.dat',0,4,names,count,s) "
                    f"SELECT names[1] OF CASE('{small}'): result=low CASE('{large}'): result=high ENDSELECT",
            'VAR f:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[40] count,s,result,low,high:INTEGER',
        )
        for choose, row, expected in ((True, small, 17), (False, large, 41)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='LOW', type='INTEGER', value=17),
                    dict(program='MAIN', path='HIGH', type='INTEGER', value=41),
                ])
                doc = self.folder / f'file-list-possible-sizes-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(item['path'], item['certainty']) for item in report['inputs']],
                                 [('CHOOSE', 'required'), ('HIGH', 'conditional'), ('LOW', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['NAMES'], values['COUNT'], values['S'], values['RESULT']), ([row], 1, 0, expected))

    def test_linked_file_list_failure_keeps_entire_buffer_and_count(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE f('WB','oversized.bin') CLOSE FILE f ENDIF "
                    "names[1]='prior' names[2]='tail' count=77 FILE_LIST('*.bin',0,0,names,count,s) "
                    "SELECT names[1] OF CASE('prior'): result=failed_case CASE('a.bin'): result=good_case ENDSELECT",
            'VAR f:FILE choose:BOOLEAN names:ARRAY[2] OF STRING[8] count,s,result,good_case,failed_case:INTEGER',
        )
        for choose, row, count, code, expected in ((True, 'prior', 77, 3, 17), (False, 'a.bin', 1, 0, 41)):
            with self.subTest(choose=choose):
                context = dict(files={'a.bin': ''}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FAILED_CASE', type='INTEGER', value=17),
                    dict(program='MAIN', path='GOOD_CASE', type='INTEGER', value=41),
                ])
                doc = self.folder / f'file-list-rejected-page-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(item['path'], item['certainty']) for item in report['inputs']],
                                 [('CHOOSE', 'required'), ('FAILED_CASE', 'conditional'), ('GOOD_CASE', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                values = results['programs']['MAIN']['values']
                self.assertEqual((values['NAMES'], values['COUNT'], values['S'], values['RESULT']),
                                 ([row, 'tail'], count, code, expected))

    def test_linked_file_list_guard_can_open_a_reported_optional_file(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE seed('WB','maybe.bin') WRITE seed(41) CLOSE FILE seed ENDIF "
                    "FILE_LIST('*.bin',0,0,names,count,s) IF (s=0) AND (count=1) THEN "
                    "OPEN FILE f('RB',names[1]) READ f(result) CLOSE FILE f ELSE result=fallback ENDIF",
            'VAR seed,f:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[16] count,s,result,fallback:INTEGER',
        )
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'file-list-guarded-open-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)

    def test_linked_file_list_keeps_rows_and_bounds_through_control_flow(self):
        transfer = "OPEN FILE f('RB',names[idx]) READ f(reading) CLOSE FILE f total=total+reading+adjustment"
        loops = {
            'for': f'FOR idx=1 TO scan_count DO {transfer} ENDFOR',
            'while': f'idx=1 WHILE idx<=scan_count DO {transfer} idx=idx+1 ENDWHILE',
            'repeat': f'idx=1 IF scan_count>0 THEN REPEAT {transfer} idx=idx+1 UNTIL idx>scan_count ENDIF',
        }
        for loop, statement in loops.items():
            main = self.module(
                'MAIN', "IF choose THEN OPEN FILE seed('WB','maybe.bin') WRITE seed(41) CLOSE FILE seed ENDIF "
                        "FILE_LIST('*.bin',0,0,names,count,s) scan_count=count total=0 "
                        f'IF s<>0 THEN scan_count=0 ENDIF {statement} result=total+bias',
                'VAR seed,f:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[16] '
                'count,s,scan_count,idx,reading,total,adjustment,result,bias:INTEGER',
            )
            for choose, expected in ((True, 53), (False, 5)):
                with self.subTest(loop=loop, choose=choose):
                    inputs = [('CHOOSE', 'BOOLEAN', choose), ('BIAS', 'INTEGER', 5)]
                    if choose:
                        inputs.append(('ADJUSTMENT', 'INTEGER', 7))
                    context = dict(files={}, variables=[
                        dict(program='MAIN', path=name, type=kind, value=value) for name, kind, value in inputs
                    ])
                    doc = self.folder / f'file-list-{loop}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('ADJUSTMENT', 'conditional'), ('BIAS', 'required'), ('CHOOSE', 'required')])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    values = results['programs']['MAIN']['values']
                    self.assertEqual((values['SCAN_COUNT'], values['RESULT']), (int(choose), expected))

    def test_linked_file_list_preserves_proved_absence_and_later_row_updates(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE seed('WB','maybe.bin') WRITE seed(41) CLOSE FILE seed ENDIF "
                    "FILE_LIST('*.bin',0,0,names,count,s) selected=count "
                    "IF selected=1 THEN names[1]='replacement.dat' ENDIF WRITE(selected) "
                    "IF selected=0 THEN DELETE_FILE('maybe.bin',FALSE,removed) "
                    'IF removed=1 THEN result=fallback ELSE result=unexpected ENDIF ELSE '
                    "OPEN FILE f('RB',names[1]) READ f(result) CLOSE FILE f ENDIF",
            'VAR seed,f:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[20] '
            'count,s,selected,removed,result,fallback,unexpected:INTEGER',
        )
        for choose, expected in ((True, 29), (False, 17)):
            with self.subTest(choose=choose):
                context = dict(files={'replacement.dat': {'hex': '1d000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='MAIN', path='FALLBACK', type='INTEGER', value=17),
                ])
                doc = self.folder / f'file-list-consequence-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertTrue(report['complete'], [item['code'] for item in report['unresolved']])
                self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                 [('CHOOSE', 'required'), ('FALLBACK', 'conditional')])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], expected)
                self.assertEqual(results['text_output'], f' {int(choose)}')

    def test_linked_file_list_does_not_reuse_presence_after_removal(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE seed('WB','maybe.bin') WRITE seed(41) CLOSE FILE seed ENDIF "
                    "FILE_LIST('*.bin',0,0,names,count,s) DELETE_FILE('maybe.bin',FALSE,removed) "
                    "result=17 IF count=1 THEN OPEN FILE f('RB',names[1]) READ f(result) CLOSE FILE f ENDIF",
            'VAR seed,f:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[16] count,s,removed,result:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={}, variables=[dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)])
                doc = self.folder / f'file-list-removed-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                self.assertEqual(results['status'], 'failed' if choose else 'completed', results['error'])
                self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 17)
                self.assertEqual(results['context']['files'], {})

    def test_linked_file_list_counts_only_matching_names_against_case_budget(self):
        create = ' '.join(f"OPEN FILE f('WB','maybe{index}.bin') CLOSE FILE f" for index in range(4))
        for pattern, complete in (('*.log', True), ('*.bin', False)):
            main = self.module(
                'MAIN', f'IF choose THEN {create} ENDIF ' + f"FILE_LIST('{pattern}',0,0,names,count,s)",
                'VAR f:FILE choose:BOOLEAN names:ARRAY[4] OF STRING[16] count,s:INTEGER',
            )
            for choose in (True, False):
                with self.subTest(pattern=pattern, choose=choose):
                    context = dict(files={'a.log': ''}, variables=[
                        dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                    ])
                    doc = self.folder / f'file-list-case-budget-{complete}-{choose}.run.json'
                    prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                    report = prepared['inputs']['template']['discovery']
                    self.assertEqual(report['complete'], complete, [item['code'] for item in report['unresolved']])
                    results = runner.run_document(doc)['results']
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual(results['programs']['MAIN']['values']['COUNT'], 1 if complete else 4 * int(choose))

    def test_linked_short_alternative_endpoint_keeps_read_partial(self):
        main = self.module(
            'MAIN', "IF choose THEN OPEN FILE stream('RB','left') ELSE OPEN FILE stream('RB','right') ENDIF "
                    'first=77 last=88 READ stream(first,last) CLOSE FILE stream',
            'VAR stream:FILE choose:BOOLEAN first,last:INTEGER',
        )
        for choose in (True, False):
            with self.subTest(choose=choose):
                context = dict(files={'left': {'hex': '1100000013000000'}, 'right': {'hex': '15000000'}}, variables=[
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose),
                ])
                doc = self.folder / f'short-endpoint-{choose}.run.json'
                prepared = create_project_document([main], doc, entry='MAIN', context=context, discover=True)
                self.assertFalse(prepared['inputs']['template']['discovery']['complete'])
                results = runner.run_document(doc)['results']
                values = results['programs']['MAIN']['values']
                if choose:
                    self.assertEqual(results['status'], 'completed', results['error'])
                    self.assertEqual((values['FIRST'], values['LAST']), (17, 19))
                else:
                    self.assertEqual(results['status'], 'failed')
                    self.assertEqual((values['FIRST'], values['LAST'], values['STREAM']['position']), (77, 88, 0))

    def test_linked_default_file_read_keeps_dependency_when_selector_is_editable(self):
        lib = self.module('LIB', declarations='\n%CRTDEVICE\nVAR status:INTEGER',
                          routines='ROUTINE receive(v:INTEGER) BEGIN READ(v) END receive')
        for case, expression in (('scalar', 'n+bias'), ('index', 'choices[n]+bias')):
            with self.subTest(case=case):
                main = self.module('MAIN', f'receive(n) result={expression}',
                                   'VAR n,bias,result:INTEGER choices:ARRAY[2] OF INTEGER',
                                   'ROUTINE receive(v:INTEGER) FROM LIB')
                context = dict(files={'seed': '1'},
                               predefined_files={'INPUT': {'name': 'seed', 'mode': 'RO'}})
                document = self.folder / (case+'.run.json')
                prepared = create_project_document([main, lib], document, entry='MAIN',
                                                   context=context, discover=True)
                report = prepared['inputs']['template']['discovery']
                self.assertEqual(report['context_requirements'],
                                 [{'service': 'predefined_files', 'address': 'INPUT'},
                                  {'service': 'files', 'address': 'seed'}])
                self.assertEqual(report['complete'], case == 'scalar')
                if case == 'scalar':
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('BIAS', 'required')])
                else:
                    self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})

    def test_linked_entry_tracks_named_file_operations_without_open(self):
        main = self.module('MAIN', 'copy_seed(code) IF code=0 THEN result=bias ELSE result=99 ENDIF',
                           'VAR code,bias,result:INTEGER', 'ROUTINE copy_seed(status:INTEGER) FROM LIB')
        lib = self.module('LIB', routines="ROUTINE copy_seed(status:INTEGER) BEGIN "
                                         "COPY_FILE('seed','output',FALSE,FALSE,status) END copy_seed")
        context = dict(files={'seed': '41'}, variables=[dict(program='MAIN', path='BIAS', type='INTEGER', value=1)])
        prepared = self.create(main, lib, context=context, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['context_requirements'], [{'service': 'files', 'address': 'seed'}])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('BIAS', 'required')])
        results = runner.run_document(self.document)['results']
        self.assertEqual(results['status'], 'completed', results['error'])
        self.assertEqual(results['programs']['MAIN']['values']['RESULT'], 1)
        self.assertEqual(results['context']['files'], {'seed': {'hex': '3431'}, 'output': {'hex': '3431'}})

    def test_linked_entry_tracks_query_on_configured_file_without_open(self):
        main = self.module('MAIN', 'cursor=GET_FILE_POS(INPUT) IF cursor=0 THEN result=bias ELSE result=99 ENDIF',
                           'VAR cursor,result,bias:INTEGER')
        prepared = self.create(main, discover=True, context={
            'files': {'seed': '41'},
            'predefined_files': {'INPUT': {'name': 'seed', 'mode': 'RO'}},
        })
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['context_requirements'], [{'service': 'predefined_files', 'address': 'INPUT'}])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']], [('BIAS', 'required')])

    def test_imported_node_counter_discovers_owner_and_replays_edited_sibling(self):
        types = ('TYPE row_t=STRUCTURE count:INTEGER weight:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t')
        main = self.module('MAIN', 'total=0 FOR routes[2,1].count=1 TO 3 DO '
                           'total=total+routes[2,1].weight ENDFOR WRITE(total,CR)',
                           types+' VAR routes FROM LIB:ARRAY[2] OF route_t total:INTEGER')
        lib = self.module('LIB', declarations=types+' VAR routes:ARRAY[2] OF route_t')
        row = ['STRUCTURE', 'ROW_T', [['COUNT', ['INTEGER']], ['WEIGHT', ['INTEGER']]]]
        seed = dict(program='LIB', path='ROUTES', type=['ARRAY', 2, ['PATH', row, row]], value=[
            {'nodes': [], 'data': {'COUNT': MISSING, 'WEIGHT': MISSING}},
            {'nodes': [{'COUNT': 17, 'WEIGHT': 5}], 'data': {'COUNT': MISSING, 'WEIGHT': MISSING}},
        ])
        created = self.create(main, lib, context={'variables': [seed]}, discover=True)
        actual = created['inputs']['template']['bindings']
        self.assertIn(('LIB', 'ROUTES[2][1].WEIGHT', 'supplied'),
                      [(item['program'], item['path'], item['status']) for item in actual])
        edited, revision = runner.save_input_value(
            self.document, ('variable', 'LIB', 'ROUTES[2][1].WEIGHT'), 'INTEGER', '7',
            expected=self.document.read_bytes())
        self.assertEqual(edited['inputs']['context']['variables'][0]['value'][1]['nodes'][0],
                         {'COUNT': 17, 'WEIGHT': 7})
        observed = runner.run_document(self.document, expected=revision)['results']
        self.assertEqual(observed['status'], 'completed', observed['error'])
        self.assertEqual(observed['text_output'], ' 21\n')
        self.assertEqual(observed['programs']['LIB']['values']['ROUTES'][1]['nodes'][0],
                         {'COUNT': MISSING, 'WEIGHT': 7})

    def test_linked_path_header_array_discovery_edits_refresh_and_replay(self):
        types = ('TYPE row_t=STRUCTURE grid:ARRAY[2,2] OF INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t')
        main = self.module('MAIN', 'picked=bank[1,2,0].grid[2] '
                           'WRITE(picked,bank[1,1,0].grid[1,1],CR)',
                           types+' VAR bank FROM LIB:ARRAY[1,2] OF route_t picked:ARRAY[2] OF INTEGER')
        lib = self.module('LIB', declarations=types+' VAR bank:ARRAY[1,2] OF route_t')
        created = self.create(main, lib, discover=True)
        scalar = ('variable', 'LIB', 'BANK[1][1][0].GRID[1][1]')
        row = ('variable', 'LIB', 'BANK[1][2][0].GRID[2]')
        self.assertEqual({(item['program'], item['path']): item['status']
                          for item in created['inputs']['template']['bindings']},
                         {scalar[1:]: 'missing', row[1:]: 'missing'})
        _, revision = runner.save_input_value(self.document, scalar, 'INTEGER', '19',
                                              expected=self.document.read_bytes())
        edited, revision = runner.save_input_structure(self.document, row, [7, 8], expected=revision)
        bank = edited['inputs']['context']['variables'][0]['value']
        self.assertEqual([path['data']['GRID'] for path in bank[0]],
                         [[19, MISSING, MISSING, MISSING], [MISSING, MISSING, 7, 8]])
        destination = self.folder / 'refreshed.json'
        refreshed = runner.refresh_project_document(self.document, destination, [main, lib], expected=revision)
        self.assertEqual(refreshed['inputs']['context'], edited['inputs']['context'])
        self.assertEqual({item['status'] for item in refreshed['inputs']['template']['bindings']}, {'supplied'})
        result = runner.run_document(destination)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['PICKED'], [7, 8])
        self.assertEqual(result['text_output'], ' 7 8 19\n')

    def test_linked_path_bank_refresh_keeps_migrated_path_count_only_storage(self):
        types = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN', 'WRITE(get_count(),CR)', routines='ROUTINE get_count:INTEGER FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE get_count:INTEGER BEGIN RETURN PATH_LEN(routes[2]) END get_count')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]
        seed = dict(program='LIB', path='ROUTES', type=['ARRAY', 2, spec],
                    value=[dict(nodes=[], data=None), dict(nodes=[{'VALUE': 31}], data=None)])
        self.create(main, lib, context={'variables': [seed]}, discover=True)
        previous = self.document.read_bytes()
        new_lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[3] OF route_t',
                              routines='ROUTINE get_count:INTEGER '
                                       'BEGIN RETURN PATH_LEN(routes[2])*10+PATH_LEN(routes[3]) END get_count')
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, new_lib])['inputs']
        self.assertEqual(self.document.read_bytes(), previous)
        report = prepared['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['inputs'], [])
        self.assertEqual(report['path_storage'], [dict(program='LIB', path='ROUTES', type=['ARRAY', 3, spec])])
        self.assertEqual(prepared['context']['variables'][0]['value'],
                         [*seed['value'], dict(nodes=[], data=None)])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 10\n')

    def test_linked_tail_edit_refresh_retains_seed_and_resolves_updated_count(self):
        types = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN',
                           'APPEND_NODE(route,s) route[PATH_LEN(route)].value=31 '
                           'WRITE(PATH_LEN(route),route)',
                           types+'VAR route FROM LIB:route_t s:INTEGER')
        lib = self.module('LIB', declarations=types+'VAR route:route_t')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]
        seed = dict(program='LIB', path='ROUTE', type=spec, value=dict(nodes=[{'VALUE': 5}], data=None))
        self.create(main, lib, context={'variables': [seed]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])['inputs']
        report = prepared['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(prepared['context']['variables'], [seed])
        self.assertEqual([row['path'] for row in report['inputs']], ['ROUTE[1]'])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 2 5 31')

    def test_linked_binary_read_uses_source_inserted_path_storage(self):
        types = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE '
        main = self.module('MAIN', 'INSERT_NODE(route,1,s) READ INPUT(route) CLOSE FILE INPUT',
                           types+'VAR route:PATH NODEDATA=row_t s:INTEGER')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]
        seed = dict(program='MAIN', path='ROUTE', type=spec, value=dict(nodes=[{'VALUE': MISSING}], data=None))
        config = dict(variables=[seed], files={'data': {'hex': '1f00000029000000'}},
                      predefined_files={'INPUT': dict(name='data', mode='RB')})
        self.create(main, context=config)
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main])['inputs']
        report = prepared['template']['discovery']
        self.assertEqual(report['inputs'], [])
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['context_requirements'],
                         [{'service': 'predefined_files', 'address': 'INPUT'},
                          {'service': 'files', 'address': 'data'}])
        self.assertEqual(prepared['context']['variables'], [seed])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        route = result['programs']['MAIN']['values']['ROUTE']
        self.assertEqual(route['nodes'], [{'VALUE': 31}, {'VALUE': 41}])

    def test_linked_copy_path_resumes_branch_bounds_and_preserves_the_original_source(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', 'slot=1 statuses[1]=90 statuses[2]=91 seed.amount=19.75 APPEND_NODE(source,seed,s) '
                     'seed.amount=25.75 APPEND_NODE(source,seed,s) seed.amount=88.0 APPEND_NODE(replacement,seed,s) '
                     'original.amount=73 APPEND_NODE(dest,original,s) '
                     'COPY_PATH(source,1+first_node(),1,dest,statuses[slot],allow_conversion()) '
                     'IF (statuses[2]=0) OR (statuses[2]=3) THEN result=dest[1].amount ELSE result=unused ENDIF',
            'TYPE source_t=STRUCTURE amount:REAL ENDSTRUCTURE target_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
            'VAR source,replacement:PATH NODEDATA=source_t dest:PATH NODEDATA=target_t '
            'seed:source_t original:target_t s,slot,result,unused:INTEGER statuses:ARRAY[2] OF INTEGER allow:BOOLEAN',
            'ROUTINE first_node:INTEGER BEGIN slot=2 COPY_PATH(replacement,0,0,source,s) '
            'IF allow THEN PAUSE RETURN 1 ELSE PAUSE RETURN 0 ENDIF END first_node '
            'ROUTINE allow_conversion:BOOLEAN BEGIN slot=1 IF allow THEN PAUSE RETURN TRUE '
            'ELSE PAUSE RETURN FALSE ENDIF END allow_conversion',
        )
        for allow, amounts, code in ((True, [25, 19], 0), (False, [73], 3)):
            with self.subTest(allow=allow):
                target = self.folder / f'paused-copy-{allow}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='ALLOW', type='BOOLEAN', value=allow)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual([row['path'] for row in report['inputs']], ['ALLOW'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['CHILD']['values']
                self.assertEqual(values['SOURCE']['nodes'], [{'AMOUNT': 88.0}])
                self.assertEqual(values['DEST']['nodes'], [{'AMOUNT': amount} for amount in amounts])
                self.assertEqual((values['STATUSES'], values['RESULT']), ([90, code], amounts[0]))

    def test_linked_path_edits_reuse_captured_index_and_seed_after_branch_pauses(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', 'slot=1 statuses[1]=90 statuses[2]=91 '
                     'seed.amount=7 APPEND_NODE(route,seed,s) '
                     'INSERT_NODE(route,1+insert_offset(),new_seed(),statuses[status_cell()]) '
                     'DELETE_NODE(route,99,s) APPEND_NODE(route,blank) '
                     'IF (s=2) AND (blank=0) AND (statuses[2]=0) THEN result=route[1].amount ELSE result=unused ENDIF',
            'TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
            'VAR route:PATH NODEDATA=node_t seed:node_t choose:BOOLEAN statuses:ARRAY[2] OF INTEGER '
            's,blank,slot,result,unused:INTEGER',
            'ROUTINE insert_offset:INTEGER BEGIN IF choose THEN PAUSE RETURN 0 '
            'ELSE PAUSE RETURN 1 ENDIF END insert_offset '
            'ROUTINE new_seed:node_t BEGIN IF choose THEN seed.amount=17 PAUSE RETURN seed '
            'ELSE seed.amount=23 PAUSE RETURN seed ENDIF END new_seed '
            'ROUTINE status_cell:INTEGER BEGIN seed.amount=99 slot=2 PAUSE RETURN slot END status_cell',
        )
        for choose, amounts in ((True, [17, 7]), (False, [7, 23])):
            with self.subTest(choose=choose):
                target = self.folder / f'paused-insert-{choose}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['CHILD']['values']
                self.assertEqual(values['ROUTE']['nodes'], [
                    *({'AMOUNT': amount} for amount in amounts), {'AMOUNT': MISSING},
                ])
                self.assertEqual((values['STATUSES'], values['RESULT'], values['SEED']),
                                 ([90, 0], amounts[0], {'AMOUNT': 99}))

    def test_linked_copy_path_resumes_a_returned_path_and_a_path_bank_selector(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module(
            'CHILD', 'seed.amount=17 APPEND_NODE(source,seed,s) seed.amount=41 APPEND_NODE(other,seed,s) '
                     'COPY_PATH(selected_path(),0,0,bank[output_index()],s) result=bank[target][1].amount',
            'TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t '
            'VAR first:BOOLEAN source,other:route_t bank:ARRAY[2] OF route_t seed:node_t s,target,result:INTEGER',
            'ROUTINE selected_path:route_t BEGIN IF first THEN PAUSE RETURN source '
            'ELSE PAUSE RETURN other ENDIF END selected_path '
            'ROUTINE output_index:INTEGER BEGIN source[1].amount=91 other[1].amount=93 '
            'IF first THEN target=1 PAUSE RETURN target ELSE target=2 PAUSE RETURN target ENDIF END output_index',
        )
        for first, target_index, amount in ((True, 1, 17), (False, 2, 41)):
            with self.subTest(first=first):
                target = self.folder / f'paused-copy-result-{first}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                outcome = runner.run_document(target)['results']
                self.assertEqual(outcome['status'], 'completed', outcome['error'])
                values = outcome['programs']['CHILD']['values']
                self.assertEqual((values['S'], values['TARGET'], values['RESULT']), (0, target_index, amount))
                self.assertEqual(values['BANK'][target_index - 1]['nodes'], [{'AMOUNT': amount}])
                self.assertEqual(values['BANK'][2 - target_index]['nodes'], [])

    def test_linked_copy_path_converts_selected_data_without_retaining_old_destination(self):
        types = ('TYPE source_t=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'path_t=PATH NODEDATA=source_t ')
        main = self.module('MAIN',
                           'source[2].amount=12.75 COPY_PATH(source,2,2,target,s,TRUE) WRITE(target,CR)',
                           types+'VAR source FROM LIB:path_t target:PATH NODEDATA=row_t s:INTEGER')
        lib = self.module('LIB', declarations=types+'VAR source:path_t')
        source_type = ['PATH', ['STRUCTURE', 'SOURCE_T', [['AMOUNT', ['REAL']]]], None]
        target_type = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        source = dict(program='LIB', path='SOURCE', type=source_type,
                      value=dict(nodes=[{'AMOUNT': MISSING}, {'AMOUNT': MISSING}], data=None))
        target = dict(program='MAIN', path='TARGET', type=target_type,
                      value=dict(nodes=[{'AMOUNT': 99}], data=None))
        self.create(main, lib, context={'variables': [source, target]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        self.assertEqual(prepared['inputs']['context']['variables'], [source])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12\n')
        self.assertEqual(result['programs']['MAIN']['values']['TARGET']['nodes'], [{'AMOUNT': 12}])

    def test_linked_copy_path_consumes_detached_result_and_uses_its_input_owner(self):
        types = ('TYPE src_n=STRUCTURE amount:REAL ENDSTRUCTURE dst_n=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'src_t=PATH NODEDATA=src_n dst_t=PATH NODEDATA=dst_n')
        main = self.module(
            'MAIN', 'COPY_PATH(build(),0,0,target,s,TRUE) '
                    'IF (s=0) AND (PATH_LEN(target)=1) THEN WRITE(target,CR) ELSE WRITE(unused) ENDIF',
            types+' VAR target:dst_t s,unused:INTEGER', 'ROUTINE build:src_t FROM LIB',
        )
        lib = self.module(
            'LIB', declarations=types+' VAR amount_input:REAL',
            routines='ROUTINE build:src_t VAR local_path:src_t s:INTEGER '
                     'BEGIN INSERT_NODE(local_path,1,s) local_path[1].amount=amount_input '
                     'RETURN local_path END build',
        )
        report = self.create(main, lib, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path'], candidate['type']),
                         ('LIB', 'AMOUNT_INPUT', ['REAL']))
        runner.save_input_value(self.document, ('variable', 'LIB', 'AMOUNT_INPUT'), 'REAL', '12.75',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12\n')

    def test_linked_variable_array_prefix_roundtrip_preserves_the_foreign_tail(self):
        main = self.module(
            'MAIN', 'source[1]=11 source[2]=12 '
                    "SET_VAR(entry,'LIB','stored[3]',99,s) SET_VAR(entry,'LIB','stored',source,s) "
                    "GET_VAR(entry,'LIB','stored',received,s) "
                    'IF (s=0) AND (received[1]=11) AND (received[2]=12) '
                    'THEN WRITE(received[2],CR) ELSE WRITE(unused) ENDIF',
            'VAR source,received:ARRAY[2] OF INTEGER entry,s,unused:INTEGER',
        )
        lib = self.module('LIB', declarations='VAR stored:ARRAY[3] OF REAL')
        report = self.create(main, lib, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12\n')
        self.assertEqual(result['programs']['LIB']['values']['STORED'], [11.0, 12.0, 99.0])

    def test_linked_named_transfer_captures_a_record_result_and_rejects_a_mismatched_get(self):
        types = ('TYPE payload_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'target_t=STRUCTURE amount:REAL ENDSTRUCTURE ')
        main = self.module(
            'MAIN',
            "seed.amount=17 cursor=1 statuses[1]=91 entries[2]=93 bad=TRUE "
            "SET_VAR(entries[cursor],'LIB','remote',payload(),statuses[move_status()]) "
            "GET_VAR(probe,'LIB','remote',received,s) "
            "GET_VAR(other_entry,'LIB','remote',bad,rejected) "
            "IF (s=0) AND (entries[1]=probe) AND (statuses[2]=0) AND (rejected=3) AND bad "
            "THEN result=TRUNC(received.amount) ELSE result=unused ENDIF",
            types + 'VAR seed:payload_t received:target_t bad:BOOLEAN '
                    'statuses,entries:ARRAY[2] OF INTEGER cursor,s,probe,rejected,other_entry,result,unused:INTEGER',
            'ROUTINE payload:payload_t BEGIN RETURN seed END payload '
            'ROUTINE move_status:INTEGER BEGIN seed.amount=99 cursor=2 RETURN cursor END move_status',
        )
        lib = self.module('LIB', declarations=types + 'VAR remote:target_t')
        doc = self.create(main, lib, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual(report['inputs'], [])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        values = outcome['programs']['MAIN']['values']
        self.assertEqual((values['STATUSES'], values['ENTRIES'], values['RESULT']), ([91, 0], [1, 93], 17))
        self.assertEqual((values['REJECTED'], values['OTHER_ENTRY'], values['BAD']), (3, MISSING, True))
        self.assertEqual(outcome['programs']['LIB']['values']['REMOTE'], {'AMOUNT': 17.0})

    def test_linked_record_variable_transfers_publish_known_values_and_status(self):
        types = ('TYPE local_t=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'remote_t=STRUCTURE amount:INTEGER ENDSTRUCTURE')
        main = self.module(
            'MAIN', "source.amount=42.75 SET_VAR(entry,'LIB','stored',source,s) "
                    "IF s<>0 THEN WRITE(unused) ENDIF "
                    "GET_VAR(entry,'LIB','stored',received,s) "
                    'IF (s=0) AND (received.amount=42) THEN WRITE(received.amount,CR) '
                    'ELSE WRITE(unused) ENDIF',
            types+' VAR source:local_t received:remote_t entry,s,unused:INTEGER',
        )
        lib = self.module('LIB', declarations=types+' VAR stored:remote_t')
        report = self.create(main, lib, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42\n')
        self.assertEqual(result['programs']['LIB']['values']['STORED'], {'AMOUNT': 42})

    def test_linked_named_path_records_cross_synchronized_task_handoffs(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=head_t ')
        main = self.module(
            'MAIN', "route[1].amount=23 replacement.amount=61 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','bank[1][1]',observed,s) "
                    "GET_VAR(e,'','route[0].total',header,hs) "
                    "IF (s=0) AND (hs=0) AND (observed.amount=24) AND (header=25) "
                    "THEN first_ready=TRUE ELSE bad=unused ENDIF "
                    "SET_VAR(e,'CHILD','bank[1,1]',replacement,s) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','resume_value',after,s) "
                    "IF (s=0) AND (after=61) THEN second_ready=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR route:route_t replacement,observed:row_t '
                  'e,s,hs,header,after,bad,unused:INTEGER first_ready,second_ready:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','route[1].amount',seen,s) "
                     "SET_VAR(e,'','bank[1,1].amount',seen+1,s) "
                     "SET_VAR(e,'MAIN','route.total',seen+2,s) PAUSE "
                     "GET_VAR(e,'','bank[1,1].amount',resume_value,s) PAUSE",
            types+'VAR bank:ARRAY[2] OF route_t e,s,seen,resume_value:INTEGER',
        )
        row = ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]]
        head = ['STRUCTURE', 'HEAD_T', [['TOTAL', ['INTEGER']]]]
        path = ['PATH', row, head]
        route = dict(program='MAIN', path='ROUTE', type=path,
                     value=dict(nodes=[{'AMOUNT': MISSING}], data={'TOTAL': MISSING}))
        bank = dict(program='CHILD', path='BANK', type=['ARRAY', 2, path], value=[
            dict(nodes=[{'AMOUNT': 5}], data={'TOTAL': 2}),
            dict(nodes=[{'AMOUNT': 99}], data={'TOTAL': 7}),
        ])
        doc = self.create(main, child, context={'variables': [route, bank]}, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        self.assertEqual({(row['program'], row['path']) for row in report['path_storage']},
                         {('MAIN', 'ROUTE'), ('CHILD', 'BANK')})
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertTrue(values['FIRST_READY'] and values['SECOND_READY'])
        self.assertEqual(values['OBSERVED'], {'AMOUNT': 24})
        self.assertEqual(values['ROUTE']['data'], {'TOTAL': 25})
        child_bank = result['programs']['CHILD']['values']['BANK']
        self.assertEqual(child_bank[0]['nodes'], [{'AMOUNT': 61}])
        self.assertEqual(child_bank[1], bank['value'][1])

    def test_linked_named_path_handoff_keeps_changed_topology_unresolved(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module(
            'MAIN', "APPEND_NODE(route,s) route[2].amount=42 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','observed',out,s) "
                    "IF (s=0) AND (out=42) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR route:route_t e,s,out,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','route[2].amount',observed,s) PAUSE",
            'VAR e,s,observed:INTEGER',
        )
        path = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        seed = dict(program='MAIN', path='ROUTE', type=path, value=dict(nodes=[{'AMOUNT': 5}], data=None))
        doc = self.create(main, child, context={'variables': [seed]}, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        self.assertEqual(values['ROUTE']['nodes'], [{'AMOUNT': 5}, {'AMOUNT': 42}])

    def test_linked_bounded_names_select_saved_path_nodes(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',ack,s) "
                    "IF (s=0) AND (ack=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR route:route_t e,s,ack,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF first THEN name='route[1].amount' ELSE name='route[2].amount' ENDIF "
                     "SET_VAR(e,'MAIN',name,37,written_status) PAUSE",
            'VAR first:BOOLEAN name:STRING[20] e,written_status:INTEGER',
        )
        path = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        seed = dict(program='MAIN', path='ROUTE', type=path,
                    value=dict(nodes=[{'AMOUNT': 5}, {'AMOUNT': 8}], data=None))
        for first, expected in ((True, [37, 8]), (False, [5, 37])):
            with self.subTest(first=first):
                target = self.folder / f'bounded-path-member-{first}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [seed, dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertTrue(values['OK'])
                self.assertEqual([node['AMOUNT'] for node in values['ROUTE']['nodes']], expected)

    def test_linked_named_path_handoff_keeps_untracked_sibling_writes_unresolved(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER seen:BOOLEAN ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module(
            'MAIN', "route[1].amount=42 route[1].seen=TRUE "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','observed',out,s) "
                    "IF (s=0) AND (out=42) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR route:route_t e,s,out,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module('CHILD', "GET_VAR(e,'MAIN','route[1].amount',observed,s) PAUSE",
                            'VAR e,s,observed:INTEGER')
        path = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']], ['SEEN', ['BOOLEAN']]]], None]
        seed = dict(program='MAIN', path='ROUTE', type=path,
                    value=dict(nodes=[{'AMOUNT': 5, 'SEEN': False}], data=None))
        doc = self.create(main, child, context={'variables': [seed]}, discover=True)
        self.assertIn('condition-source', [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        self.assertEqual(values['ROUTE']['nodes'], [{'AMOUNT': 42, 'SEEN': True}])

    def test_linked_whole_named_paths_copy_layout_and_records_across_pauses(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=head_t ')
        main = self.module(
            'MAIN', "source[1].amount=23 source[2].amount=47 source.total=100 "
                    "replacement[1].amount=61 replacement.total=77 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "IF (PATH_LEN(published[1])=2) AND (published[1,2].amount=47) "
                    "AND (published[1].total=100) THEN first_ready=TRUE ELSE bad=unused ENDIF "
                    "SET_VAR(e,'CHILD','copied',replacement,s) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','observed',after,s) GET_VAR(e,'CHILD','node_count',count,cs) "
                    "IF (s=0) AND (cs=0) AND (after=61) AND (count=1) "
                    "THEN second_ready=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR source,replacement:route_t published:ARRAY[2] OF route_t '
                  'e,s,cs,after,count,bad,unused:INTEGER first_ready,second_ready:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','source',copied,s) SET_VAR(e,'MAIN','published[1]',copied,s) PAUSE "
                     "observed=copied[1].amount node_count=PATH_LEN(copied) PAUSE",
            types+'VAR copied:route_t e,s,observed,node_count:INTEGER',
        )
        row = ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]]
        head = ['STRUCTURE', 'HEAD_T', [['TOTAL', ['INTEGER']]]]
        path = ['PATH', row, head]
        bank_seed = [dict(nodes=[{'AMOUNT': 2}], data={'TOTAL': 3}),
                     dict(nodes=[{'AMOUNT': 9}], data={'TOTAL': 11})]
        context = {'variables': [
            dict(program='MAIN', path='SOURCE', type=path,
                 value=dict(nodes=[{'AMOUNT': MISSING}, {'AMOUNT': MISSING}], data={'TOTAL': MISSING})),
            dict(program='MAIN', path='REPLACEMENT', type=path,
                 value=dict(nodes=[{'AMOUNT': MISSING}], data={'TOTAL': MISSING})),
            dict(program='MAIN', path='PUBLISHED', type=['ARRAY', 2, path], value=bank_seed),
        ]}
        doc = self.create(main, child, context=context, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        parent = result['programs']['MAIN']['values']
        self.assertTrue(parent['FIRST_READY'] and parent['SECOND_READY'])
        self.assertEqual(parent['PUBLISHED'], [
            dict(nodes=[{'AMOUNT': 23}, {'AMOUNT': 47}], data={'TOTAL': 100}), bank_seed[1],
        ])
        self.assertEqual(result['programs']['CHILD']['values']['COPIED'],
                         dict(nodes=[{'AMOUNT': 61}], data={'TOTAL': 77}))

    def test_linked_whole_path_handoff_keeps_suspended_record_borrow_unresolved(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module(
            'MAIN', "replacement[1].amount=61 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "SET_VAR(e,'CHILD','cached',replacement,s) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','observed',out,s) "
                    "IF s=0 THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR replacement:route_t e,s,out,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "cached[1].amount=12 USING cached[1] DO PAUSE observed=amount ENDUSING PAUSE",
            types+'VAR cached:route_t observed:INTEGER',
        )
        path = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        context = {'variables': [
            dict(program='MAIN', path='REPLACEMENT', type=path, value=dict(nodes=[{'AMOUNT': MISSING}], data=None)),
            dict(program='CHILD', path='CACHED', type=path, value=dict(nodes=[{'AMOUNT': 3}], data=None)),
        ]}
        doc = self.create(main, child, context=context, discover=True)
        self.assertIn('condition-source', [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['CHILD']['values']
        self.assertEqual((values['OBSERVED'], values['CACHED']['nodes']), (12, [{'AMOUNT': 61}]))

    def test_linked_whole_named_path_handoff_preserves_partial_copy_status(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ready:BOOLEAN ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module(
            'MAIN', "APPEND_NODE(source,s) source[1].ready=TRUE "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','copy_status',seen,s) GET_VAR(e,'CHILD','node_count',count,cs) "
                    "IF (s=0) AND (cs=0) AND (seen=12311) AND (count=1) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR source:route_t e,s,cs,seen,count,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','source',copied,copy_status) node_count=PATH_LEN(copied) PAUSE",
            types+'VAR copied:route_t e,copy_status,node_count:INTEGER',
        )
        doc = self.create(main, child, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertTrue(result['programs']['MAIN']['values']['OK'])
        values = result['programs']['CHILD']['values']
        self.assertEqual(values['COPY_STATUS'], 12311)
        self.assertEqual(values['COPIED']['nodes'], [{'AMOUNT': MISSING, 'READY': True}])

    def test_linked_named_path_banks_copy_all_cells_across_pauses(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module(
            'MAIN', "source[1,1].amount=23 source[2,1].amount=37 source[2,2].amount=47 "
                    "replacement[2,1].amount=61 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','wrong_status',rejected,s) "
                    "IF (s=0) AND (rejected=3) AND (PATH_LEN(published[2])=2) AND (published[2,2].amount=47) "
                    "THEN first_ready=TRUE ELSE bad=unused ENDIF "
                    "SET_VAR(e,'CHILD','copied',replacement,s) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','observed',after,s) "
                    "IF (s=0) AND (after=61) THEN second_ready=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR source,replacement,published:ARRAY[2] OF route_t e,s,rejected,after,bad,unused:INTEGER '
                  'first_ready,second_ready:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','source',copied,s) SET_VAR(e,'MAIN','published',copied,s) "
                     "GET_VAR(e,'MAIN','source',wrong,wrong_status) PAUSE observed=copied[2,1].amount PAUSE",
            types+'VAR copied:ARRAY[2] OF route_t wrong:ARRAY[1] OF route_t e,s,wrong_status,observed:INTEGER',
        )
        path = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        seed = {'variables': [
            dict(program='MAIN', path='SOURCE', type=['ARRAY', 2, path], value=[
                dict(nodes=[{'AMOUNT': MISSING}], data=None),
                dict(nodes=[{'AMOUNT': MISSING}, {'AMOUNT': MISSING}], data=None),
            ]),
            dict(program='MAIN', path='REPLACEMENT', type=['ARRAY', 2, path], value=[
                dict(nodes=[], data=None), dict(nodes=[{'AMOUNT': MISSING}], data=None),
            ]),
        ]}
        doc = self.create(main, child, context=seed, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        parent = result['programs']['MAIN']['values']
        self.assertTrue(parent['FIRST_READY'] and parent['SECOND_READY'])
        self.assertEqual(parent['PUBLISHED'], [
            dict(nodes=[{'AMOUNT': 23}], data=None),
            dict(nodes=[{'AMOUNT': 37}, {'AMOUNT': 47}], data=None),
        ])
        values = result['programs']['CHILD']['values']
        self.assertEqual(values['WRONG'], [dict(nodes=[], data=None)])
        self.assertEqual(values['COPIED'], [dict(nodes=[], data=None), dict(nodes=[{'AMOUNT': 61}], data=None)])

    def test_linked_named_path_array_prefix_copies_only_the_selected_row(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module(
            'MAIN', "grid[2,1,1].amount=23 grid[2,2,1].amount=37 grid[2,2,2].amount=47 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "IF (PATH_LEN(grid[1,2])=2) AND (grid[1,2,2].amount=47) "
                    "AND (grid[2,1,1].amount=23) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR grid:ARRAY[2,2] OF route_t s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','grid[2]',scratch[1],s) "
                     "SET_VAR(e,'MAIN','grid[1]',scratch[1],s) PAUSE",
            types+'VAR scratch:ARRAY[2,2] OF route_t e,s:INTEGER',
        )
        path = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        seed = dict(program='MAIN', path='GRID', type=['ARRAY', [2, 2], path], value=[
            [dict(nodes=[{'AMOUNT': 9}], data=None), dict(nodes=[], data=None)],
            [dict(nodes=[{'AMOUNT': MISSING}], data=None),
             dict(nodes=[{'AMOUNT': MISSING}, {'AMOUNT': MISSING}], data=None)],
        ])
        doc = self.create(main, child, context={'variables': [seed]}, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        row = [dict(nodes=[{'AMOUNT': 23}], data=None), dict(nodes=[{'AMOUNT': 37}, {'AMOUNT': 47}], data=None)]
        self.assertEqual(values['GRID'], [row, row])
        self.assertEqual(result['programs']['CHILD']['values']['SCRATCH'],
                         [row, [dict(nodes=[], data=None), dict(nodes=[], data=None)]])

    def test_linked_named_path_bank_handoff_converts_numeric_record_fields(self):
        types = ('TYPE real_n=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'int_n=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'real_path=PATH NODEDATA=real_n int_path=PATH NODEDATA=int_n ')
        main = self.module(
            'MAIN', "source[1,1].amount=2.75 source[2,1].amount=7.9 source[2,2].amount=12.2 "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','copied',received,s) "
                    "IF (s=0) AND (PATH_LEN(received[2])=2) AND (received[2,2].amount=12) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types+'VAR source:ARRAY[2] OF real_path received:ARRAY[2] OF int_path '
                  'e,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','source',copied,s) PAUSE",
            types+'VAR copied:ARRAY[2] OF int_path e,s:INTEGER',
        )
        path = ['PATH', ['STRUCTURE', 'REAL_N', [['AMOUNT', ['REAL']]]], None]
        seed = dict(program='MAIN', path='SOURCE', type=['ARRAY', 2, path], value=[
            dict(nodes=[{'AMOUNT': MISSING}], data=None),
            dict(nodes=[{'AMOUNT': MISSING}, {'AMOUNT': MISSING}], data=None),
        ])
        doc = self.create(main, child, context={'variables': [seed]}, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        self.assertEqual(values['RECEIVED'], [
            dict(nodes=[{'AMOUNT': 2}], data=None),
            dict(nodes=[{'AMOUNT': 7}, {'AMOUNT': 12}], data=None),
        ])

    def test_linked_named_queues_keep_entries_and_release_the_previous_backing(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','copied_count',count,s) GET_VAR(e,'','published',mirror,ms) "
                    "IF (s=0) AND (ms=0) AND (count=2) THEN first_ready=TRUE ELSE bad=unused ENDIF "
                    "SET_VAR(e,'CHILD','copied',replacement,s) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','observed_id',after,s) "
                    "IF (s=0) AND (after=11) THEN second_ready=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR incoming,replacement,published,mirror:QUEUE_TYPE '
            'e,s,ms,count,after,bad,unused:INTEGER first_ready,second_ready:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','incoming',copied,s) "
                     "COPY_QUEUE(copied,backing,0,0,output,copied_count,s) "
                     "SET_VAR(e,'MAIN','published',copied,s) PAUSE "
                     "GET_QUEUE(copied,replacement_backing,observed,observed_id,s) PAUSE",
            'VAR copied:QUEUE_TYPE backing,output,replacement_backing:ARRAY[3] OF INTEGER '
            'e,s,copied_count,observed,observed_id:INTEGER',
        )
        context = {'variables': [
            dict(program='MAIN', path='INCOMING', type=['QUEUE_TYPE'],
                 value=dict(initialized=True, sequence=7, entries=[[4, 19], [7, 31]])),
            dict(program='MAIN', path='REPLACEMENT', type=['QUEUE_TYPE'],
                 value=dict(initialized=True, sequence=11, entries=[[11, 61]])),
        ]}
        doc = self.create(main, child, context=context, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        self.assertTrue({('MAIN', 'INCOMING'), ('MAIN', 'REPLACEMENT')}.issubset(
            {(row['program'], row['path']) for row in report['binding_storage']}))
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        main_values = result['programs']['MAIN']['values']
        self.assertTrue(main_values['FIRST_READY'] and main_values['SECOND_READY'])
        self.assertEqual(main_values['PUBLISHED'], main_values['MIRROR'])
        self.assertEqual(main_values['MIRROR']['entries'], [[4, 19], [7, 31]])
        child_values = result['programs']['CHILD']['values']
        self.assertEqual((child_values['OBSERVED'], child_values['OBSERVED_ID']), (61, 11))
        self.assertEqual(child_values['BACKING'][:2], [19, 31])
        self.assertEqual(child_values['COPIED']['entries'], [])

    def test_linked_named_queue_banks_preserve_partial_copies_and_reject_shape_mismatch(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','copy_status',code,s) "
                    "GET_VAR(e,'CHILD','set_status',written,ws) "
                    "GET_VAR(e,'CHILD','wrong_status',wrong,rs) "
                    "GET_VAR(e,'CHILD','copied',mirrored,ms) "
                    "IF (s=0) AND (ws=0) AND (rs=0) AND (ms=12311) AND (code=12311) AND (written=12311) "
                    "AND (wrong=3) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR source,published,mirrored:ARRAY[2] OF QUEUE_TYPE e,s,ws,rs,ms,code,written,wrong,bad,unused:INTEGER '
            'ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','source',copied,copy_status) "
                     "SET_VAR(e,'MAIN','published',copied,set_status) "
                     "GET_VAR(e,'MAIN','source',wrong_bank,wrong_status) PAUSE",
            'VAR copied:ARRAY[2] OF QUEUE_TYPE wrong_bank:ARRAY[1] OF QUEUE_TYPE '
            'e,copy_status,set_status,wrong_status:INTEGER',
        )
        schema = ['ARRAY', 2, ['QUEUE_TYPE']]
        payload = [dict(initialized=True, sequence=9, entries=[[5, 17], [9, 28]]),
                   dict(initialized=False, sequence=0, entries=[])]
        seed = {'variables': [
            dict(program='MAIN', path='SOURCE', type=schema, value=payload),
            dict(program='CHILD', path='WRONG_BANK', type=['ARRAY', 1, ['QUEUE_TYPE']],
                 value=[dict(initialized=True, sequence=6, entries=[[6, 91]])]),
        ]}
        doc = self.create(main, child, context=seed, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        self.assertEqual(values['PUBLISHED'], values['MIRRORED'])
        self.assertEqual(values['MIRRORED'], [dict(initialized=row['initialized'], entries=row['entries'])
                                             for row in payload])
        self.assertEqual(result['programs']['CHILD']['values']['WRONG_BANK'],
                         [dict(initialized=True, entries=[[6, 91]])])

    def test_linked_queue_handoff_keeps_bounded_replacement_outcomes_unresolved(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','observed_id',seen,s) "
                    "IF s=0 THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR left_q,right_q:QUEUE_TYPE e,s,seen,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF earlier THEN target_name='left_q' ELSE target_name='right_q' ENDIF "
                     "SET_VAR(e,'MAIN',target_name,donor,s) PAUSE "
                     "GET_VAR(e,'MAIN','left_q',local_copy,s) "
                     "GET_QUEUE(local_copy,backing,observed,observed_id,s) PAUSE",
            'VAR earlier:BOOLEAN target_name:STRING[8] donor,local_copy:QUEUE_TYPE '
            'backing:ARRAY[2] OF INTEGER e,s,observed,observed_id:INTEGER',
        )
        context = [
            dict(program='MAIN', path='LEFT_Q', type=['QUEUE_TYPE'],
                 value=dict(initialized=True, sequence=4, entries=[[4, 19]])),
            dict(program='MAIN', path='RIGHT_Q', type=['QUEUE_TYPE'],
                 value=dict(initialized=True, sequence=7, entries=[[7, 31]])),
            dict(program='CHILD', path='DONOR', type=['QUEUE_TYPE'],
                 value=dict(initialized=True, sequence=11, entries=[[11, 61]])),
        ]
        for earlier, chosen_id in ((True, 11), (False, 4)):
            with self.subTest(earlier=earlier):
                target = self.folder / f'queue-replacement-join-{earlier}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [*context, dict(program='CHILD', path='EARLIER', type='BOOLEAN', value=earlier)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['SEEN'], chosen_id)

    def test_linked_named_queue_prefixes_copy_only_selected_rows_across_pause(self):
        main = self.module(
            'MAIN', "SET_VAR(e,'','source[2,2]',spare,s) "
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','copy_status',a,s) GET_VAR(e,'CHILD','set_status',b,t) "
                    "GET_VAR(e,'','published[2]',mirror,m) "
                    "IF (s=0) AND (t=0) AND (a=12311) AND (b=12311) AND (m=12311) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR source,published:ARRAY[2,2] OF QUEUE_TYPE mirror:ARRAY[2] OF QUEUE_TYPE '
            'spare:QUEUE_TYPE e,s,t,m,a,b,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','source[1]',scratch[2],copy_status) "
                     "SET_VAR(e,'MAIN','published[2]',scratch[2],set_status) PAUSE",
            'VAR scratch:ARRAY[2,2] OF QUEUE_TYPE e,copy_status,set_status:INTEGER',
        )
        def queue(entry, value):
            return dict(initialized=True, sequence=entry, entries=[[entry, value]])

        uninitialized = dict(initialized=False, sequence=0, entries=[])
        first_row = [queue(3, 11), uninitialized]
        second_row = [queue(8, 31), queue(9, 37)]
        untouched = [queue(5, 17), queue(6, 19)]
        spare = queue(11, 61)
        schema = ['ARRAY', [2, 2], ['QUEUE_TYPE']]
        seed = {'variables': [
            dict(program='MAIN', path='SOURCE', type=schema, value=[first_row, second_row]),
            dict(program='MAIN', path='PUBLISHED', type=schema, value=[untouched, second_row]),
            dict(program='MAIN', path='SPARE', type=['QUEUE_TYPE'], value=spare),
        ]}
        doc = self.create(main, child, context=seed, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        def shown(row):
            return [dict(initialized=value['initialized'], entries=value['entries']) for value in row]

        main_values = result['programs']['MAIN']['values']
        self.assertTrue(main_values['OK'])
        self.assertEqual(main_values['PUBLISHED'], [shown(untouched), shown(first_row)])
        self.assertEqual(main_values['SOURCE'], [shown(first_row), shown([second_row[0], spare])])
        self.assertEqual(main_values['MIRROR'], shown(first_row))
        child_values = result['programs']['CHILD']['values']
        self.assertEqual(child_values['SCRATCH'], [shown([uninitialized, uninitialized]), shown(first_row)])

    def test_linked_named_nested_queue_prefix_tracks_its_own_bank(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','written_status',code,s) "
                    "IF (s=0) AND (code=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE plate_t=ARRAY[2,2] OF QUEUE_TYPE '
            'VAR racks:ARRAY[2] OF plate_t e,s,code,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','racks[1][2]',picked,s) "
                     "SET_VAR(e,'MAIN','racks[2,1]',picked,written_status) PAUSE",
            'VAR picked:ARRAY[2] OF QUEUE_TYPE e,s,written_status:INTEGER',
        )
        def queue(entry):
            return dict(initialized=True, sequence=entry, entries=[[entry, 10 * entry]])

        payload = [[[queue(1), queue(2)], [queue(3), queue(4)]],
                   [[queue(5), queue(6)], [queue(7), queue(8)]]]
        schema = ['ARRAY', 2, ['ARRAY', [2, 2], ['QUEUE_TYPE'], 'PLATE_T']]
        seed = dict(program='MAIN', path='RACKS', type=schema, value=payload)
        doc = self.create(main, child, context={'variables': [seed]}, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertTrue(values['OK'])
        self.assertEqual([[[item['entries'][0][0] for item in row] for row in bank] for bank in values['RACKS']],
                         [[[1, 2], [3, 4]], [[3, 4], [7, 8]]])

    def test_linked_queue_prefix_leaves_unproved_neighbor_layout_unresolved(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','read_status',code,s) "
                    "IF (s=0) AND (code=0) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR source:ARRAY[2,2] OF QUEUE_TYPE e,s,code,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "IF left_side THEN selected='source[2,1]' ELSE selected='source[2,2]' ENDIF "
                     "SET_VAR(e,'MAIN',selected,spare,s) PAUSE "
                     "GET_VAR(e,'MAIN','source[1]',picked,read_status) PAUSE",
            'VAR left_side:BOOLEAN selected:STRING[20] spare:QUEUE_TYPE picked:ARRAY[2] OF QUEUE_TYPE '
            'e,s,read_status:INTEGER',
        )
        def queue(entry):
            return dict(initialized=True, sequence=entry, entries=[[entry, 10 * entry]])

        context = [
            dict(program='MAIN', path='SOURCE', type=['ARRAY', [2, 2], ['QUEUE_TYPE']],
                 value=[[queue(1), queue(2)], [queue(3), queue(4)]]),
            dict(program='CHILD', path='SPARE', type=['QUEUE_TYPE'], value=queue(8)),
        ]
        for left_side, expected in ((True, [8, 4]), (False, [3, 8])):
            with self.subTest(left_side=left_side):
                target = self.folder / f'queue-prefix-neighbor-{left_side}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [*context, dict(program='CHILD', path='LEFT_SIDE', type='BOOLEAN', value=left_side)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertTrue(values['OK'])
                self.assertEqual([item['entries'][0][0] for item in values['SOURCE'][1]], expected)
                copied = result['programs']['CHILD']['values']['PICKED']
                self.assertEqual([item['entries'][0][0] for item in copied], [1, 2])

    def test_linked_named_path_result_is_captured_before_paused_status(self):
        types = 'TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t '
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "before=PATH_LEN(received) CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "during=PATH_LEN(received) CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','codes[1]',code,s) "
                    "IF (before=0) AND (during=0) AND (PATH_LEN(received)=1) "
                    "AND (received[1].amount=23) AND (code=0) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            types + 'VAR received:route_t before,during,e,code,s,bad,unused:INTEGER ok:BOOLEAN',
        )
        child = self.module(
            'CHILD', "seed.amount=23 APPEND_NODE(source,seed,s) codes[1]=91 "
                     "SET_VAR(e,'MAIN','received',build(),codes[status_slot()]) PAUSE",
            types + 'VAR source:route_t seed:node_t codes:ARRAY[1] OF INTEGER e,s:INTEGER',
            'ROUTINE build:route_t BEGIN PAUSE RETURN source END build '
            'ROUTINE status_slot:INTEGER BEGIN PAUSE source[1].amount=99 RETURN 1 END status_slot',
        )
        doc = self.create(main, child, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
        self.assertFalse(report['inputs'])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        main_values = outcome['programs']['MAIN']['values']
        child_values = outcome['programs']['CHILD']['values']
        self.assertTrue(main_values['OK'])
        self.assertEqual(main_values['RECEIVED']['nodes'], [{'AMOUNT': 23}])
        self.assertEqual(child_values['SOURCE']['nodes'], [{'AMOUNT': 99}])
        self.assertEqual(child_values['CODES'], [0])

    def test_linked_named_path_branches_join_only_matching_topologies(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER code:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t PATHHEADER=head_t '
                 'bank_t=ARRAY[2] OF route_t ')
        for case in ('direct', 'array', 'subscript', 'different_counts'):
            as_array = case in ('array', 'subscript')
            value_type = 'bank_t' if as_array else 'route_t'
            source = 'origin[2]' if as_array else 'origin'
            receiver = 'received[2]' if as_array else 'received'
            main = self.module(
                'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        f"before=PATH_LEN({receiver}) CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"GET_VAR(e,'CHILD','sent',after,s) observed={receiver}[1].amount "
                        f"IF (before=0) AND (after=0) AND (s=0) AND (PATH_LEN({receiver})>=1) "
                        f"AND ({receiver}[1].code=5) AND ({receiver}.total=11) "
                        "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
                types + f'VAR received:{value_type} before,e,after,s,observed,bad,unused:INTEGER ok:BOOLEAN',
            )
            prepare_first = 'origin[1].total=11 ' if as_array else ''
            if case == 'subscript':
                operand = 'build()[slot_for()]'
                prepare_first += 'seed.amount=19 APPEND_NODE(origin[1],seed,s) '
                routines = (f'ROUTINE build:{value_type} BEGIN RETURN origin END build '
                            'ROUTINE slot_for:INTEGER BEGIN IF first THEN PAUSE origin[1][1].amount=97 RETURN 1 '
                            'ELSE PAUSE origin[2][1].amount=98 RETURN 2 ENDIF END slot_for')
                amounts = (19, 23)
            else:
                operand = 'build()[2]' if as_array else 'build()'
                extra = f'APPEND_NODE({source},seed,s) ' if case == 'different_counts' else ''
                routines = (f'ROUTINE build:{value_type} BEGIN IF first THEN PAUSE {source}[1].amount=27 '
                            f'ELSE PAUSE {source}[1].amount=31 {extra}ENDIF RETURN origin END build')
                amounts = (27, 31)
            child = self.module(
                'CHILD', f"seed.amount=23 seed.code=5 APPEND_NODE({source},seed,s) {source}.total=11 "
                         + prepare_first + f"SET_VAR(e,'MAIN','{receiver}',{operand},sent) PAUSE",
                types + f'VAR origin:{value_type} seed:node_t first:BOOLEAN e,s,sent:INTEGER', routines,
            )
            for first, amount in zip((True, False), amounts, strict=True):
                with self.subTest(case=case, first=first):
                    target = self.folder / f'path-join-{case}-{first}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                    })
                    report = doc['inputs']['template']['discovery']
                    reasons = [row['code'] for row in report['unresolved']]
                    if case == 'different_counts':
                        self.assertIn('path-topology', reasons)
                    else:
                        self.assertEqual(reasons, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                        self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                    outcome = runner.run_document(target)['results']
                    self.assertEqual(outcome['status'], 'completed', outcome['error'])
                    values = outcome['programs']['MAIN']['values']
                    self.assertTrue(values['OK'])
                    self.assertEqual(values['OBSERVED'], amount)
                    nodes = [{'AMOUNT': amount, 'CODE': 5}]
                    if case == 'different_counts' and not first:
                        nodes.append({'AMOUNT': 23, 'CODE': 5})
                    received = values['RECEIVED']
                    if as_array:
                        self.assertEqual(received[0]['nodes'], [])
                        received = received[1]
                    self.assertEqual(received['nodes'], nodes)
                    self.assertEqual(received['data'], {'TOTAL': 11})
                    if case == 'subscript':
                        original = outcome['programs']['CHILD']['values']['ORIGIN'][0 if first else 1]
                        self.assertEqual(original['nodes'][0]['AMOUNT'], 97 if first else 98)

    def test_linked_named_queue_from_a_selected_routine_result(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','sent',code,s) GET_VAR(e,'','received',mirror,m) "
                    "IF (s=0) AND (m=0) AND (code=0) "
                    "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR received,mirror:QUEUE_TYPE e,s,m,code,bad,unused:INTEGER ok:BOOLEAN',
        )
        signature = 'ROUTINE make_queues:bank_t'
        types = 'TYPE bank_t=ARRAY[2] OF QUEUE_TYPE'
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','received',make_queues()[2],sent) PAUSE",
            types + ' VAR e,sent:INTEGER', signature + ' FROM LIB',
        )
        library = self.module(
            'LIB', declarations=types,
            routines=signature + ' VAR rows:bank_t backing:ARRAY[1] OF INTEGER key,s:INTEGER '
                     'BEGIN INIT_QUEUE(rows[2]) APPEND_QUEUE(41,rows[2],backing,key,s) RETURN rows END make_queues',
        )
        doc = self.create(main, child, library, discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertFalse(report['inputs'])
        outcome = runner.run_document(self.document)['results']
        self.assertEqual(outcome['status'], 'completed', outcome['error'])
        main_values = outcome['programs']['MAIN']['values']
        self.assertTrue(main_values['OK'])
        self.assertEqual(main_values['RECEIVED']['entries'], [[1, 41]])
        self.assertEqual(main_values['MIRROR'], main_values['RECEIVED'])
        self.assertEqual(outcome['programs']['CHILD']['values']['SENT'], 0)

    def test_linked_named_queue_selection_resumes_producer_and_subscript_branches(self):
        types = 'TYPE bank_t=ARRAY[2] OF QUEUE_TYPE '
        choose = 'IF first THEN PAUSE picked=1 ELSE PAUSE picked=2 ENDIF '
        add_later = 'APPEND_QUEUE(99,bank[1],b1,key,s) '
        for operand in ('make_bank()', 'make_bank()[1]', 'make_bank()[slot_for()]'):
            whole_bank = operand == 'make_bank()'
            pause_in_subscript = 'slot_for' in operand
            receiver = 'received[1]' if whole_bank else 'received'
            destination_type = 'bank_t' if whole_bank else 'QUEUE_TYPE'
            main = self.module(
                'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        "GET_VAR(e,'CHILD','sent',before,s) CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"GET_VAR(e,'CHILD','sent',after,s) GET_VAR(e,'','{receiver}',mirror,m) "
                        "IF (before=91) AND (after=0) AND (s=0) AND (m=0) "
                        "THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
                types + f'VAR received:{destination_type} mirror:QUEUE_TYPE '
                        'e,s,m,before,after,bad,unused:INTEGER ok:BOOLEAN',
            )
            routines = 'ROUTINE make_bank:bank_t BEGIN ' + ('' if pause_in_subscript else choose)
            routines += 'RETURN bank END make_bank '
            if pause_in_subscript:
                routines += 'ROUTINE slot_for:INTEGER BEGIN ' + choose + add_later + 'RETURN picked END slot_for'
            child = self.module(
                'CHILD', "INIT_QUEUE(bank[1]) APPEND_QUEUE(41,bank[1],b1,key,s) "
                         "INIT_QUEUE(bank[2]) APPEND_QUEUE(41,bank[2],b2,key,s) sent=91 "
                         f"SET_VAR(e,'MAIN','received',{operand},sent) PAUSE",
                types + 'VAR bank:bank_t b1,b2:ARRAY[2] OF INTEGER '
                'first:BOOLEAN picked,e,s,sent,key:INTEGER', routines,
            )
            for first in (True, False):
                with self.subTest(operand=operand, first=first):
                    target = self.folder / f'queue-result-{whole_bank}-{pause_in_subscript}-{first}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('FIRST', 'conditional')])
                    outcome = runner.run_document(target)['results']
                    self.assertEqual(outcome['status'], 'completed', outcome['error'])
                    main_values = outcome['programs']['MAIN']['values']
                    child_values = outcome['programs']['CHILD']['values']
                    self.assertTrue(main_values['OK'])
                    self.assertEqual(main_values['MIRROR']['entries'], [[1, 41]])
                    if whole_bank:
                        self.assertEqual([q['entries'] for q in main_values['RECEIVED']], [[[1, 41]], [[1, 41]]])
                    self.assertEqual(child_values['PICKED'], 1 if first else 2)
                    entries = [[1, 41], [2, 99]] if pause_in_subscript else [[1, 41]]
                    self.assertEqual(child_values['BANK'][0]['entries'], entries)

    def test_linked_named_path_fields_keep_their_bank_cell_and_status(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t PATHHEADER=head_t')
        main = self.module(
            'MAIN', "SET_VAR(entry,'LIB','bank[1,1].amount',42,s) "
                    'IF s<>0 THEN WRITE(unused) ENDIF '
                    "GET_VAR(entry,'LIB','bank[1][1].amount',out,s) "
                    "SET_VAR(entry,'LIB','bank[1].total',out,s) "
                    "GET_VAR(entry,'LIB','bank[1,0].total',out,s) "
                    'IF (s=0) AND (out=42) THEN WRITE(out,CR) ELSE WRITE(unused) ENDIF',
            'VAR entry,s,out,unused:INTEGER',
        )
        lib = self.module('LIB', declarations=types+' VAR bank:ARRAY[2] OF route_t')
        path = ['PATH', ['STRUCTURE', 'NODE_T', [['AMOUNT', ['INTEGER']]]],
                ['STRUCTURE', 'HEAD_T', [['TOTAL', ['INTEGER']]]]]
        bank = dict(program='LIB', path='BANK', type=['ARRAY', 2, path],
                    value=[dict(nodes=[{'AMOUNT': MISSING}], data={'TOTAL': MISSING}),
                           dict(nodes=[{'AMOUNT': 19}], data={'TOTAL': 7})])
        report = self.create(main, lib, context={'variables': [bank]}, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        self.assertEqual(report['path_storage'], [dict(program='LIB', path='BANK', type=bank['type'])])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42\n')
        self.assertEqual(result['programs']['LIB']['values']['BANK'], [
            dict(nodes=[{'AMOUNT': 42}], data={'TOTAL': 42}), bank['value'][1],
        ])

    def test_linked_nested_path_fields_and_array_rows(self):
        types = ('TYPE item_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'node_t=STRUCTURE groupdata:item_t grid:ARRAY[2,2] OF INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t')
        item = ['STRUCTURE', 'ITEM_T', [['AMOUNT', ['INTEGER']]]]
        path = ['PATH', ['STRUCTURE', 'NODE_T', [
            ['GROUPDATA', item], ['GRID', ['ARRAY', [2, 2], ['INTEGER']]],
        ]], None]
        main = self.module(
            'MAIN', 'row[1]=10 row[2]=11 '
                    "SET_VAR(entry,'LIB','bank[1,1].grid[2]',row,s) "
                    "SET_VAR(entry,'LIB','bank[1][1].groupdata.amount',42,s) "
                    "GET_VAR(entry,'LIB','bank[1,1].groupdata.amount',out,s) "
                    "GET_VAR(entry,'LIB','bank[1,1].grid[2]',row,s) "
                    'IF (s=0) AND (row[1]=10) AND (row[2]=11) AND (out=42) '
                    'THEN WRITE(out,CR) ELSE WRITE(unused) ENDIF '
                    "entry=88 SET_VAR(entry,'LIB','bank[1,2].grid[1,1]',99,s) "
                    'IF (s=1) AND (entry=88) THEN WRITE(s,CR) ELSE WRITE(unused) ENDIF',
            'VAR row:ARRAY[2] OF INTEGER entry,s,out,unused:INTEGER',
        )
        lib = self.module('LIB', declarations=types+' VAR bank:ARRAY[1] OF route_t')
        seed = dict(program='LIB', path='BANK', type=['ARRAY', 1, path], value=[
            dict(nodes=[
                {'GROUPDATA': {'AMOUNT': MISSING}, 'GRID': [1, 2, 3, 4]},
                {'GROUPDATA': MISSING, 'GRID': [5, 6, 7, 8]},
            ], data=None),
        ])
        report = self.create(main, lib, context={'variables': [seed]}, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42\n 1\n')
        self.assertEqual(result['programs']['LIB']['values']['BANK'][0]['nodes'], [
            {'GROUPDATA': {'AMOUNT': 42}, 'GRID': [[1, 2], [10, 11]]},
            {'GROUPDATA': MISSING, 'GRID': [[5, 6], [7, 8]]},
        ])

    def test_linked_whole_named_path_nodes_and_headers(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER flag:BOOLEAN ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t')
        row = ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']], ['FLAG', ['BOOLEAN']]]]
        path = ['PATH', row, row]
        main = self.module(
            'MAIN', 'source.amount=42 source.flag=TRUE '
                    "SET_VAR(entry,'LIB','bank[1,1]',source,s) "
                    "GET_VAR(entry,'LIB','bank[1][1]',out,s) "
                    "SET_VAR(entry,'LIB','bank[1,0]',out,s) "
                    "GET_VAR(entry,'LIB','bank[1,0]',out,s) "
                    'IF (s=0) AND (out.amount=42) AND out.flag THEN WRITE(out.amount,CR) ELSE WRITE(unused) ENDIF '
                    "entry=88 GET_VAR(entry,'LIB','bank[1,2]',out,s) "
                    'IF (s=1) AND (entry=88) AND (out.amount=42) THEN WRITE(s,CR) ELSE WRITE(unused) ENDIF',
            types+' VAR source,out:row_t entry,s,unused:INTEGER',
        )
        lib = self.module('LIB', declarations=types+' VAR bank:ARRAY[1] OF route_t')
        seed = dict(program='LIB', path='BANK', type=['ARRAY', 1, path], value=[
            dict(nodes=[{'AMOUNT': MISSING, 'FLAG': MISSING}, MISSING],
                 data={'AMOUNT': MISSING, 'FLAG': MISSING}),
        ])
        report = self.create(main, lib, context={'variables': [seed]}, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42\n 1\n')
        self.assertEqual(result['programs']['LIB']['values']['BANK'], [
            dict(nodes=[{'AMOUNT': 42, 'FLAG': True}, MISSING], data={'AMOUNT': 42, 'FLAG': True}),
        ])

    def test_linked_whole_header_clear_keeps_borrowed_fields_on_old_storage(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t')
        declarations = ('ROUTINE clear(v:route_t;whole:row_t;held:INTEGER)')
        main = self.module(
            'MAIN', 'route.amount=7 seed.amount=42 clear(route,route[0],route.amount) WRITE(route.amount,CR)',
            types+' VAR route,empty:route_t seed:row_t',
            declarations+' FROM LIB',
        )
        lib = self.module(
            'LIB', declarations=types+' VAR entry,s:INTEGER',
            routines=declarations+' BEGIN '
                     "GET_VAR(entry,'MAIN','empty[0]',whole,s) WRITE(held,CR) held=19 "
                     "GET_VAR(entry,'MAIN','seed',whole,s) "
                     'IF (s=0) AND (held=19) AND (v.amount=42) THEN WRITE(held,CR) ENDIF END clear',
        )
        row = ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]]
        seed = dict(program='MAIN', path='EMPTY', type=['PATH', row, row], value=dict(nodes=[], data=MISSING))
        report = self.create(main, lib, context={'variables': [seed]}, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual({(row['program'], row['path']) for row in report['inputs']}, {('MAIN', 'EMPTY[0]')})
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 7\n 19\n 42\n')
        self.assertEqual(result['programs']['MAIN']['values']['ROUTE']['data'], {'AMOUNT': 42})

    def test_linked_later_argument_clear_preserves_earlier_borrowed_header_field(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t')
        main = self.module(
            'MAIN', 'route.amount=7 observe(route.amount,clear_slot()) '
                    "GET_VAR(entry,'','route.amount',out,s) IF (s=1) AND (out=88) THEN WRITE(s,CR) ENDIF",
            types+' VAR route:route_t out,entry,s:INTEGER',
            'ROUTINE clear_slot:INTEGER FROM LIB '
            'ROUTINE observe(held:INTEGER;code:INTEGER) BEGIN '
            'WRITE(held,CR) held=19 WRITE(held,CR) WRITE(code,CR) out=88 END observe',
        )
        lib = self.module(
            'LIB', declarations=types+' VAR empty:route_t entry,s:INTEGER',
            routines="ROUTINE clear_slot:INTEGER BEGIN SET_VAR(entry,'MAIN','route[0]',empty[0],s) "
                     'RETURN s END clear_slot',
        )
        row = ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]]
        blank = dict(program='LIB', path='EMPTY', type=['PATH', row, row], value=dict(nodes=[], data=MISSING))
        report = self.create(main, lib, context={'variables': [blank]}, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertEqual({(row['program'], row['path']) for row in report['inputs']}, {('LIB', 'EMPTY[0]')})
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 7\n 19\n 12311\n 1\n')
        self.assertEqual(result['programs']['MAIN']['values']['ROUTE']['data'], MISSING)

    def test_linked_status_selector_can_insert_before_a_captured_node(self):
        types = 'TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t'
        main = self.module(
            'MAIN', 'APPEND_NODE(route,s) route[1].amount=7 seed.amount=42 '
                    "GET_VAR(entry,'','seed',route[1],statuses[shift(route)]) "
                    'IF (statuses[1]=0) AND (route[1].amount=42) AND (route[2].amount=7) '
                    'THEN WRITE(route[1].amount,CR) WRITE(route[2].amount,CR) ELSE WRITE(unused) ENDIF',
            types+' VAR route:route_t seed:row_t entry,s,unused:INTEGER statuses:ARRAY[1] OF INTEGER',
            'ROUTINE shift(v:route_t):INTEGER FROM LIB',
        )
        lib = self.module(
            'LIB', declarations=types,
            routines='ROUTINE shift(v:route_t):INTEGER VAR s:INTEGER BEGIN INSERT_NODE(v,1,s) RETURN 1 END shift',
        )
        report = self.create(main, lib, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42\n 7\n')
        self.assertEqual(result['programs']['MAIN']['values']['ROUTE']['nodes'], [{'AMOUNT': 42}, {'AMOUNT': 7}])

    def test_linked_copy_path_status_selector_retains_the_prior_node_slot(self):
        types = 'TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t'
        main = self.module(
            'MAIN', 'APPEND_NODE(route,s) APPEND_NODE(replacement,s) '
                    'route[1].amount=7 replacement[1].amount=13 seed.amount=42 observe(route[1]) '
                    'WRITE(route[1].amount,CR)',
            types+' VAR route,replacement:route_t seed:row_t entry,s:INTEGER statuses:ARRAY[1] OF INTEGER',
            'ROUTINE swap(v,source:route_t):INTEGER FROM LIB '
            'ROUTINE observe(held:row_t) BEGIN '
            "GET_VAR(entry,'','seed',held,statuses[swap(route,replacement)]) "
            'IF statuses[1]=0 THEN WRITE(held.amount,CR) ENDIF END observe',
        )
        lib = self.module(
            'LIB', declarations=types,
            routines='ROUTINE swap(v,source:route_t):INTEGER VAR s:INTEGER '
                     'BEGIN COPY_PATH(source,0,0,v,s) RETURN 1 END swap',
        )
        report = self.create(main, lib, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42\n 13\n')
        self.assertEqual(result['programs']['MAIN']['values']['ROUTE']['nodes'], [{'AMOUNT': 13}])

    def test_linked_path_variable_transfers_follow_a_named_program(self):
        types = ('TYPE src_n=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'dst_n=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'src_t=PATH NODEDATA=src_n dst_t=PATH NODEDATA=dst_n')
        main = self.module(
            'MAIN', "GET_VAR(entry,'LIB','source',target,s) "
                    "SET_VAR(entry,'LIB','destination',target,s) "
                    "GET_VAR(entry,'LIB','destination',target,s) WRITE(PATH_LEN(target),CR)",
            types+' VAR target:dst_t entry,s:INTEGER',
        )
        lib = self.module('LIB', declarations=types+' VAR source:src_t destination:dst_t')
        path_type = ['PATH', ['STRUCTURE', 'SRC_N', [['AMOUNT', ['REAL']]]], None]
        source = dict(program='LIB', path='SOURCE', type=path_type,
                      value=dict(nodes=[{'AMOUNT': MISSING}], data=None))
        report = self.create(main, lib, context={'variables': [source]},
                             discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'SOURCE[1]'))
        runner.save_input_structure(self.document, ('variable', 'LIB', 'SOURCE[1]'), {'AMOUNT': 42.75},
                                    expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 1\n')
        self.assertEqual(result['programs']['LIB']['values']['DESTINATION']['nodes'], [{'AMOUNT': 42}])
        self.assertEqual(result['programs']['MAIN']['values']['TARGET']['nodes'], [{'AMOUNT': 42}])

    def test_linked_path_assignment_tracks_converted_array_cell_without_old_seed(self):
        types = ('TYPE source_t=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE from_t=PATH NODEDATA=source_t ')
        main = self.module('MAIN',
                           'source[1].amount=12.75 targets[2]=source WRITE(targets[2],CR)',
                           types+'VAR source FROM LIB:from_t targets:ARRAY[2] OF PATH NODEDATA=row_t')
        lib = self.module('LIB', declarations=types+'VAR source:from_t')
        source_type = ['PATH', ['STRUCTURE', 'SOURCE_T', [['AMOUNT', ['REAL']]]], None]
        target_type = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        source = dict(program='LIB', path='SOURCE', type=source_type,
                      value=dict(nodes=[{'AMOUNT': MISSING}], data=None))
        old = dict(program='MAIN', path='TARGETS', type=['ARRAY', 2, target_type],
                   value=[dict(nodes=[], data=None), dict(nodes=[{'AMOUNT': 99}], data=None)])
        self.create(main, lib, context={'variables': [source, old]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        self.assertEqual(prepared['inputs']['context']['variables'], [source])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12\n')
        self.assertEqual(result['programs']['MAIN']['values']['TARGETS'][1]['nodes'], [{'AMOUNT': 12}])

    def test_linked_private_path_argument_and_converted_return_replay(self):
        types = ('TYPE source_t=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'real_path=PATH NODEDATA=source_t int_path=PATH NODEDATA=row_t ')
        main = self.module('MAIN', 'source[1].amount=12.75 target=build((source)) WRITE(target,CR)',
                           types+'VAR source:real_path target:int_path',
                           'ROUTINE build(v:real_path):int_path FROM LIB')
        lib = self.module('LIB', declarations=types,
                          routines='ROUTINE build(v:real_path):int_path VAR s:INTEGER '
                                   'BEGIN APPEND_NODE(v,s) v[2].amount=21.75 RETURN v END build')
        source_type = ['PATH', ['STRUCTURE', 'SOURCE_T', [['AMOUNT', ['REAL']]]], None]
        source = dict(program='MAIN', path='SOURCE', type=source_type,
                      value=dict(nodes=[{'AMOUNT': MISSING}], data=None))
        self.create(main, lib, context={'variables': [source]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        self.assertEqual(prepared['inputs']['context']['variables'], [source])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12 21\n')
        values = result['programs']['MAIN']['values']
        self.assertEqual(values['TARGET']['nodes'], [{'AMOUNT': 12}, {'AMOUNT': 21}])
        self.assertEqual(values['SOURCE']['nodes'], [{'AMOUNT': 12.75}])

    def test_linked_path_result_range_discovers_original_input_owner(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=head_t')
        main = self.module('MAIN', 'WRITE(make_route()[1..0],CR)', types+' VAR unused:INTEGER',
                           'ROUTINE make_route:route_t FROM LIB')
        lib = self.module('LIB', declarations=types+' VAR amount_input:INTEGER',
                          routines='ROUTINE make_route:route_t VAR p:route_t s:INTEGER '
                                   'BEGIN INSERT_NODE(p,1,s) INSERT_NODE(p,2,s) p.total=41 '
                                   'p[1].amount=amount_input RETURN p END make_route')
        prepared = self.create(main, lib, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'AMOUNT_INPUT'))

        runner.save_input_value(self.document, ('variable', 'LIB', 'AMOUNT_INPUT'), 'INTEGER', '42',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42 41\n')

    def test_linked_path_bank_result_passes_through_a_private_argument(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=head_t')
        main = self.module(
            'MAIN', 'WRITE(relay(build())[1,1..0],CR)', types,
            'ROUTINE build:ARRAY OF route_t FROM LIB '
            'ROUTINE relay(routes:ARRAY OF route_t):ARRAY OF route_t FROM LIB',
        )
        lib = self.module(
            'LIB', declarations=types+' VAR amount_input:INTEGER',
            routines='ROUTINE build:ARRAY OF route_t VAR rows:ARRAY[2] OF route_t s:INTEGER '
                     'BEGIN INSERT_NODE(rows[1],1,s) rows[1].total=41 rows[1,1].amount=amount_input '
                     'RETURN rows END build '
                     'ROUTINE relay(routes:ARRAY OF route_t):ARRAY OF route_t '
                     'BEGIN routes[1,1].amount=routes[1,1].amount+1 RETURN routes END relay',
        )
        prepared = self.create(main, lib, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'AMOUNT_INPUT'))
        runner.save_input_value(self.document, ('variable', 'LIB', 'AMOUNT_INPUT'), 'INTEGER', '41',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42 41\n')

    def test_linked_path_bank_converts_private_input_at_original_owner(self):
        types = ('TYPE src_node=STRUCTURE amount:REAL ENDSTRUCTURE '
                 'dst_node=STRUCTURE amount:INTEGER ENDSTRUCTURE head_t=STRUCTURE total:INTEGER ENDSTRUCTURE '
                 'src_path=PATH NODEDATA=src_node PATHHEADER=head_t '
                 'dst_path=PATH NODEDATA=dst_node PATHHEADER=head_t')
        main = self.module(
            'MAIN', 'WRITE(forward(build())[2,1..0],CR)', types,
            'ROUTINE build:ARRAY OF src_path FROM LIB '
            'ROUTINE forward(v:ARRAY OF dst_path):ARRAY OF dst_path FROM LIB',
        )
        lib = self.module(
            'LIB', declarations=types+' VAR amount_input:REAL',
            routines='ROUTINE build:ARRAY OF src_path VAR rows:ARRAY[2] OF src_path s:INTEGER '
                     'BEGIN INSERT_NODE(rows[2],1,s) rows[2].total=41 rows[2,1].amount=amount_input '
                     'RETURN rows END build '
                     'ROUTINE forward(v:ARRAY OF dst_path):ARRAY OF dst_path BEGIN RETURN v END forward',
        )
        report = self.create(main, lib, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path'], candidate['type']),
                         ('LIB', 'AMOUNT_INPUT', ['REAL']))
        runner.save_input_value(self.document, ('variable', 'LIB', 'AMOUNT_INPUT'), 'REAL', '42.75',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42 41\n')

    def test_linked_path_joint_padding_uses_proven_shape_with_supplied_axis(self):
        types = ('TYPE src_n=STRUCTURE axes:JOINTPOS2 ENDSTRUCTURE '
                 'dst_n=STRUCTURE axes:JOINTPOS3 ENDSTRUCTURE '
                 'src_t=PATH NODEDATA=src_n dst_t=PATH NODEDATA=dst_n')
        main = self.module(
            'MAIN', 'COPY_PATH(build(),0,0,target,s,TRUE) '
                    'IF (target[1].axes[1]=11) AND (target[1].axes[3]=0) '
                    'THEN WRITE(target[1].axes[2],CR) ELSE WRITE(unused) ENDIF',
            types+' VAR target:dst_t s,unused:INTEGER', 'ROUTINE build:src_t FROM LIB',
        )
        lib = self.module(
            'LIB', declarations=types+' VAR axis_input:REAL',
            routines='ROUTINE build:src_t VAR origin:src_t s:INTEGER '
                     'BEGIN APPEND_NODE(origin,s) origin[1].axes[1]=11 origin[1].axes[2]=axis_input '
                     'RETURN origin END build',
        )
        report = self.create(main, lib, discover=True)['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'AXIS_INPUT'))
        runner.save_input_value(self.document, ('variable', 'LIB', 'AXIS_INPUT'), 'REAL', '12.5',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['TARGET']['nodes'][0]['AXES']['axes'],
                         [11.0, 12.5, 0.0])
        self.assertEqual(float(result['text_output']), 12.5)

    def test_linked_array_result_probe_preserves_operand_order(self):
        main = self.module(
            'MAIN',
            'visits=0 IF (ARRAY_LEN(make_grid()[1],dimension())=3) AND (visits=12) '
            'AND UNINIT(make_grid()[2,3]) THEN WRITE(amount,CR) ELSE WRITE(unused,CR) ENDIF',
            'VAR visits,amount,unused:INTEGER',
            'ROUTINE make_grid:ARRAY[2,3] OF INTEGER FROM LIB '
            'ROUTINE dimension:INTEGER BEGIN visits=visits*10+2 RETURN 1 END dimension',
        )
        lib = self.module(
            'LIB', declarations='VAR visits FROM MAIN:INTEGER',
            routines='ROUTINE make_grid:ARRAY[2,3] OF INTEGER VAR grid:ARRAY[2,3] OF INTEGER '
                     'BEGIN visits=visits*10+1 grid[1,1]=7 RETURN grid END make_grid',
        )
        prepared = self.create(main, lib, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('MAIN', 'AMOUNT'))

        runner.save_input_value(self.document, ('variable', 'MAIN', 'AMOUNT'), 'INTEGER', '42',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 42\n')
        self.assertEqual(result['programs']['MAIN']['values']['VISITS'], 121)

    def test_linked_header_alias_stays_live_after_copy_and_borrowed_append(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE code:INTEGER total:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t PATHHEADER=head_t ')
        main = self.module('MAIN',
                           'source[1].amount=12 source.code=99 source.total=1 COPY_PATH(source,0,0,target,s) '
                           'grow(target,target[0]) WRITE(target,CR)',
                           types+'VAR source:route_t target FROM LIB:route_t s:INTEGER',
                           'ROUTINE grow(v:route_t;head:head_t) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR target:route_t',
                          routines='ROUTINE grow(v:route_t;head:head_t) VAR s:INTEGER '
                                   'BEGIN APPEND_NODE(v,s) v[2].amount=21 head.code=s head.total=PATH_LEN(v) END grow')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]],
                ['STRUCTURE', 'HEAD_T', [['CODE', ['INTEGER']], ['TOTAL', ['INTEGER']]]]]
        source = dict(program='MAIN', path='SOURCE', type=spec,
                      value=dict(nodes=[{'AMOUNT': MISSING}], data={'CODE': MISSING, 'TOTAL': MISSING}))
        self.create(main, lib, context={'variables': [source]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        self.assertEqual(prepared['inputs']['context']['variables'], [source])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 0 2 12 21\n')
        self.assertEqual(result['programs']['LIB']['values']['TARGET']['data'], {'CODE': 0, 'TOTAL': 2})

    def test_linked_copy_detaches_a_previous_copy_header_and_node(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'head_t=STRUCTURE code:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t PATHHEADER=head_t ')
        main = self.module('MAIN', 'source.code=41 source[1].amount=12 COPY_PATH(source,0,0,target,s) '
                           'replace(target,target[0],target.code,target[1]) WRITE(target,CR)',
                           types+'VAR source:route_t target FROM LIB:route_t s:INTEGER',
                           'ROUTINE replace(v:route_t;head:head_t;status:INTEGER;held:row_t) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR target:route_t',
                          routines='ROUTINE replace(v:route_t;head:head_t;status:INTEGER;held:row_t) '
                                   'VAR s:INTEGER BEGIN COPY_PATH(v,0,0,v,s) v.code=23 '
                                   'APPEND_NODE(v,status) v[2].amount=34 held.amount=17 '
                                   'WRITE(head.code,held.amount,CR) END replace')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]],
                ['STRUCTURE', 'HEAD_T', [['CODE', ['INTEGER']]]]]
        source = dict(program='MAIN', path='SOURCE', type=spec,
                      value=dict(nodes=[{'AMOUNT': MISSING}], data={'CODE': MISSING}))
        prepared = self.create(main, lib, context={'variables': [source]}, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 0 17\n 23 12 34\n')

    def test_linked_whole_node_retires_current_slot_when_path_is_copied(self):
        types = 'TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN', 'routes[2,1].amount=29 '
                           'edit(routes[2],routes[2,1],routes[2,1].amount) WRITE(routes[2],CR)',
                           types+'VAR routes FROM LIB:ARRAY[2] OF route_t',
                           'ROUTINE edit(v:route_t;held:row_t;field:INTEGER) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE edit(v:route_t;held:row_t;field:INTEGER) VAR s:INTEGER '
                                   'unused:INTEGER BEGIN INSERT_NODE(v,1,s) held.amount=12 WRITE(held.amount,field,CR) '
                                   'COPY_PATH(v,0,0,v,s) '
                                   'IF (held.amount=12) AND (field=29) THEN '
                                   'held.amount=23 APPEND_NODE(v,held.amount) v[3].amount=34 '
                                   'WRITE(held.amount,field,CR) ELSE WRITE(unused) ENDIF END edit')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        root = dict(program='LIB', path='ROUTES', type=['ARRAY', 2, spec],
                    value=[dict(nodes=[], data=None), dict(nodes=[{'AMOUNT': MISSING}], data=None)])
        prepared = self.create(main, lib, context={'variables': [root]}, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12 29\n 0 29\n 12 29 34\n')

    def test_linked_routine_can_forward_a_missing_slot_and_restore_it(self):
        types = 'TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN', 'edit(routes[2],routes[2,1]) WRITE(routes[2],CR)',
                           types+'VAR routes FROM LIB:ARRAY[2] OF route_t',
                           'ROUTINE restore(v:route_t;held:row_t) FROM LIB '
                           'ROUTINE edit(v:route_t;held:row_t) VAR s:INTEGER '
                           'BEGIN DELETE_NODE(v,1,s) restore(v,held) END edit')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE restore(v:route_t;held:row_t) VAR s:INTEGER '
                                   'BEGIN APPEND_NODE(v,s) held.amount=19 END restore')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        root = dict(program='LIB', path='ROUTES', type=['ARRAY', 2, spec],
                    value=[dict(nodes=[], data=None), dict(nodes=[{'AMOUNT': MISSING}], data=None)])
        prepared = self.create(main, lib, context={'variables': [root]}, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 19\n')

    def test_linked_node_borrow_stays_live_when_edits_follow_its_slot(self):
        types = 'TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN', 'edit(routes[2],routes[2,1]) WRITE(routes[2],CR)',
                           types+'VAR routes FROM LIB:ARRAY[2] OF route_t',
                           'ROUTINE edit(v:route_t;held:row_t) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE edit(v:route_t;held:row_t) VAR s:INTEGER '
                                   'BEGIN INSERT_NODE(v,3,s) DELETE_NODE(v,3,s) '
                                   'APPEND_NODE(v,s) v[3].amount=21 held.amount=12 END edit')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        root = dict(program='LIB', path='ROUTES', type=['ARRAY', 2, spec],
                    value=[dict(nodes=[], data=None),
                           dict(nodes=[{'AMOUNT': MISSING}, {'AMOUNT': MISSING}], data=None)])
        prepared = self.create(main, lib, context={'variables': [root]}, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'ROUTES[2][2]'))
        runner.save_input_structure(self.document, ('variable', 'LIB', candidate['path']), {'AMOUNT': 34},
                                    expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12 34 21\n')
        self.assertEqual(result['programs']['LIB']['values']['ROUTES'][1]['nodes'],
                         [{'AMOUNT': 12}, {'AMOUNT': 34}, {'AMOUNT': 21}])

    def test_linked_node_array_field_borrow_follows_a_source_created_record(self):
        types = ('TYPE row_t=STRUCTURE cells:ARRAY[2] OF INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        main = self.module('MAIN', 'INSERT_NODE(routes[2],1,s) '
                           'shift(routes[2],routes[2,1].cells[2]) '
                           'WRITE(routes[2,2].cells[2],routes[2,3].cells[2],CR)',
                           types+'VAR routes FROM LIB:ARRAY[2] OF route_t s:INTEGER',
                           'ROUTINE shift(v:route_t;cell:INTEGER) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE shift(v:route_t;cell:INTEGER) VAR s:INTEGER '
                                   'BEGIN INSERT_NODE(v,1,s) cell=19 END shift')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['CELLS', ['ARRAY', 2, ['INTEGER']]]]], None]
        root = dict(program='LIB', path='ROUTES', type=['ARRAY', 2, spec],
                    value=[dict(nodes=[], data=None), dict(nodes=[{'CELLS': [MISSING, MISSING]}], data=None)])
        prepared = self.create(main, lib, context={'variables': [root]}, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'ROUTES[2][1].CELLS[2]'))
        runner.save_input_value(self.document, ('variable', 'LIB', candidate['path']), 'INTEGER', '34',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 19 34\n')

    def test_linked_detached_node_field_accepts_status_and_survives_replacement(self):
        types = 'TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN', 'edit(routes[2],routes[2,1].amount) WRITE(routes[2],CR)',
                           types+'VAR routes FROM LIB:ARRAY[2] OF route_t',
                           'ROUTINE edit(v:route_t;held:INTEGER) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR routes:ARRAY[2] OF route_t',
                          routines='ROUTINE edit(v:route_t;held:INTEGER) VAR s:INTEGER '
                                   'BEGIN DELETE_NODE(v,1,s) WRITE(held,CR) '
                                   'APPEND_NODE(v,held) v[2].amount=34 COPY_PATH(v,2,2,v,held) '
                                   'APPEND_NODE(v,held) v[2].amount=55 WRITE(held,PATH_LEN(v),CR) END edit')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        root = dict(program='LIB', path='ROUTES', type=['ARRAY', 2, spec],
                    value=[dict(nodes=[], data=None),
                           dict(nodes=[{'AMOUNT': MISSING}, {'AMOUNT': MISSING}], data=None)])
        prepared = self.create(main, lib, context={'variables': [root]}, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'ROUTES[2][1].AMOUNT'))
        runner.save_input_value(self.document, ('variable', 'LIB', candidate['path']), 'INTEGER', '12',
                                expected=self.document.read_bytes())
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12\n 0 2\n 34 55\n')
        route = result['programs']['LIB']['values']['ROUTES'][1]
        self.assertEqual(route['nodes'], [{'AMOUNT': 34}, {'AMOUNT': 55}])

    def test_linked_direct_procedure_copies_into_and_extends_borrowed_path(self):
        types = 'TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        main = self.module('MAIN', 'source[1].amount=12 fill(target,source) WRITE(target,CR)',
                           types+'VAR source:route_t target FROM LIB:route_t',
                           'ROUTINE fill(v:route_t;seed:route_t) FROM LIB')
        lib = self.module('LIB', declarations=types+'VAR target:route_t',
                          routines='ROUTINE fill(v:route_t;seed:route_t) VAR s:INTEGER '
                                   'BEGIN COPY_PATH(seed,0,0,v,s) APPEND_NODE(v,s) v[2].amount=21 END fill')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None]
        source = dict(program='MAIN', path='SOURCE', type=spec,
                      value=dict(nodes=[{'AMOUNT': MISSING}], data=None))
        self.create(main, lib, context={'variables': [source]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        self.assertFalse(report['inputs'])
        self.assertEqual(prepared['inputs']['context']['variables'], [source])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12 21\n')
        self.assertEqual(result['programs']['LIB']['values']['TARGET']['nodes'], [{'AMOUNT': 12}, {'AMOUNT': 21}])

    def test_linked_seed_conversion_keeps_input_owner_and_completes_inserted_record(self):
        types = ('TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'source_t=STRUCTURE amount:REAL ENDSTRUCTURE ')
        main = self.module('MAIN', 'INSERT_NODE(route,1,seed,s,TRUE) WRITE(route[1],CR)',
                           types+'VAR route:PATH NODEDATA=row_t seed FROM LIB:source_t s:INTEGER')
        lib = self.module('LIB', declarations=types+'VAR seed:source_t')
        root = dict(program='MAIN', path='ROUTE',
                    type=['PATH', ['STRUCTURE', 'ROW_T', [['AMOUNT', ['INTEGER']]]], None],
                    value=dict(nodes=[], data=None))
        seed = dict(program='LIB', path='SEED',
                    type=['STRUCTURE', 'SOURCE_T', [['AMOUNT', ['REAL']]]], value={'AMOUNT': MISSING})
        self.create(main, lib, context={'variables': [root, seed]})
        revised = self.folder/'revised.run.json'
        prepared = runner.refresh_project_document(self.document, revised, [main, lib])
        report = prepared['inputs']['template']['discovery']
        self.assertTrue(report['complete'], report['unresolved'])
        candidate, = report['inputs']
        self.assertEqual((candidate['program'], candidate['path']), ('LIB', 'SEED'))
        runner.save_input_structure(revised, ('variable', 'LIB', 'SEED'), {'AMOUNT': 12.75},
                                    expected=revised.read_bytes())
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'], ' 12\n')
        self.assertEqual(result['programs']['MAIN']['values']['ROUTE']['nodes'], [{'AMOUNT': 12}])

    def test_linked_child_after_a_shift_does_not_guess_a_saved_node_origin(self):
        decl = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE '
        main = self.module('MAIN', "DELETE_NODE(route,1,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s)",
                           decl+'VAR route:PATH NODEDATA=row_t s:INTEGER')
        child = self.module('CHILD', 'WRITE(route[1].value)', decl+'VAR route FROM MAIN:PATH NODEDATA=row_t')
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]
        context = {'variables': [dict(program='MAIN', path='ROUTE', type=spec,
                                      value=dict(nodes=[{'VALUE': 1}, {'VALUE': 2}], data=None))]}
        prepared = self.create(main, child, context=context, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertFalse(report['inputs'])
        self.assertEqual(report['path_storage'], [dict(program='MAIN', path='ROUTE', type=spec)])
        self.assertTrue(any('Saved origin of ROUTE[1] is unresolved' in row['message']
                            and row['location']['program'] == 'CHILD' for row in report['unresolved']), report)

    def test_linked_selected_path_read_retains_storage_even_without_field_inputs(self):
        decl = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE VAR route:PATH NODEDATA=row_t'
        main = self.module('MAIN', 'READ INPUT(route[2])', decl)
        spec = ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]
        seed = dict(program='MAIN', path='ROUTE', type=spec,
                    value=dict(nodes=[{'VALUE': 1}, {'VALUE': MISSING}], data=None))
        context = dict(variables=[seed], files={'data': ' 25'},
                       predefined_files={'INPUT': dict(name='data', mode='RO')})
        self.create(main, context=context)
        revised = self.folder/'revised.run.json'
        refreshed = runner.refresh_project_document(self.document, revised, [main])
        self.assertEqual(refreshed['inputs']['context']['variables'], [seed])
        self.assertFalse(refreshed['inputs']['template']['bindings'])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        route = result['programs']['MAIN']['values']['ROUTE']
        self.assertEqual(route['nodes'], [{'VALUE': 1}, {'VALUE': 25}])

    def test_linked_refresh_retains_saved_queue_used_for_file_read(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)")
        child = self.module('CHILD', "OPEN FILE f('RO','data') READ f(q) CLOSE FILE f PAUSE GET_QUEUE(q,backing,n,entry,s)",
                            'VAR q:QUEUE_TYPE backing:ARRAY[2] OF INTEGER f:FILE n,entry,s:INTEGER')
        payload = dict(initialized=True, sequence=7, entries=[[4, 9], [7, 12]])
        seed = dict(program='CHILD', path='Q', type=['QUEUE_TYPE'], value=payload)
        unused = dict(program='CHILD', path='UNUSED', type=['QUEUE_TYPE'], value=payload)
        context = dict(variables=[seed, unused], files={'data': ' 25 35'})
        original = self.create(main, child, context=context, discover=True)
        previous = self.document.read_bytes()
        revised = self.folder / 'revised.run.json'
        refreshed = runner.refresh_project_document(self.document, revised, [main, child])
        self.assertEqual(self.document.read_bytes(), previous)
        self.assertEqual(original['inputs']['context'], context)
        self.assertEqual(refreshed['inputs']['context']['variables'], [seed])
        report = refreshed['inputs']['template']['discovery']
        self.assertEqual(report['binding_storage'], [dict(program='CHILD', path='Q', type=['QUEUE_TYPE'])])
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(revised)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['CHILD']['values']
        self.assertEqual((values['N'], values['ENTRY'], values['BACKING']), (25, 4, [35, 0]))
        self.assertEqual(values['Q']['entries'], [[7, 35]])

    def test_linked_whole_path_shape_stays_unproven_after_concurrent_effects(self):
        decl = 'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE VAR route:PATH NODEDATA=row_t s:INTEGER'
        schema = ['PATH', ['STRUCTURE', 'ROW_T', [['VALUE', ['INTEGER']]]], None]
        context = {'variables': [dict(program='MAIN', path='ROUTE', type=schema,
                                      value=dict(nodes=[{'VALUE': 7}], data=None))]}
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WRITE(route)", decl)
        child = self.module('CHILD', 'DELETE_NODE(route,1,s)',
                            'TYPE row_t=STRUCTURE value:INTEGER ENDSTRUCTURE '
                            'VAR route FROM MAIN:PATH NODEDATA=row_t s:INTEGER')
        prepared = self.create(main, child, context=context, discover=True)
        report = prepared['inputs']['template']['discovery']
        self.assertNotIn('path_storage', report)
        self.assertFalse(report['inputs'])
        self.assertTrue(any(row['code'] == 'schema' and row['message'].endswith('ROUTE')
                            for row in report['unresolved']), report)

    def test_prepare_existing_linked_document_preserves_results_and_checks_revision(self):
        main = self.module('MAIN', 'WRITE(n)', 'VAR n FROM LIB:INTEGER')
        lib = self.module('LIB')
        seed = dict(program='LIB', path='N', type='INTEGER', value=3)
        self.create(main, lib, context={'variables': [seed]})
        previous = runner.run_document(self.document)
        before = self.document.read_bytes()
        saved, revision = runner.prepare_project_document(
            self.document, context={'variables': [dict(seed, value=8)]}, expected=before)
        self.assertEqual(saved['results'], previous['results'])
        self.assertEqual(saved['target'], previous['target'])
        self.assertEqual(saved['limits'], previous['limits'])
        self.assertEqual(saved['inputs']['context']['variables'], [dict(seed, value=8)])
        with self.assertRaisesRegex(ValueError, 'changed on disk'):
            runner.prepare_project_document(self.document, expected=before)
        with self.assertRaisesRegex(ValueError, 'Invalid input template context'):
            runner.prepare_project_document(self.document, context={'variables': False}, expected=revision)
        self.assertEqual(self.document.read_bytes(), revision)

        self.assertEqual(runner.run_document(self.document)['results']['text_output'].strip(), '8')
        saved, _ = runner.read_document(self.document)
        saved['inputs']['template']['target']['modules'].reverse()
        self.document.write_text(json.dumps(saved), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'stale input-template'):
            runner.read_document(self.document)

    def test_linked_template_keeps_service_requirements_and_updates_binding_status(self):
        main = self.module('MAIN', 'read_inputs()', routines='ROUTINE read_inputs FROM LIB')
        lib = self.module('LIB', declarations='VAR enabled:BOOLEAN text:STRING[8] status:INTEGER',
                          routines='ROUTINE read_inputs BEGIN enabled=DIN[1] GET_STR_REG(1,text,status) END read_inputs')
        context = {'strings': {'count': 1, 'values': {'1': 'ready'}}}
        created = self.create(main, lib, discover=True, context=context)
        self.assertEqual(created['inputs']['context'], context)
        template = created['inputs']['template']
        self.assertEqual({row['kind']: row['status'] for row in template['bindings']},
                         {'port': 'unmapped', 'string_register': 'supplied'})
        self.assertIn('ports', [row['service'] for row in template['requirements'] if row['code'] == 'service'])
        context['ports'] = {'counts': {'DIN': 1}, 'values': {'DIN': {'1': False}}}
        updated, revision = runner.save_context(self.document, json.dumps(context), expected=self.document.read_bytes())
        template = updated['inputs']['template']
        self.assertTrue(all(row['status'] == 'supplied' for row in template['bindings']))
        self.assertEqual(template['requirements'], [])
        result = runner.run_document(self.document, expected=revision)['results']
        self.assertEqual(result['status'], 'completed')
        lib_values = result['programs']['LIB']['values']
        self.assertEqual((lib_values['ENABLED'], lib_values['TEXT']), (False, 'ready'))

    def test_linked_edit_rechecks_all_modules_before_publication(self):
        main, lib = self.module('MAIN', 'WRITE(n)'), self.module('LIB')
        self.create(main, lib, discover=True)
        before = self.document.read_bytes()
        from karel2py.runner_values import scalar_slot

        def edit_and_change_pin(*args):
            with lib.open('ab') as stream:
                stream.write(b'# changed during input edit\n')
            return scalar_slot(*args)

        with patch('karel2py.runner_values.scalar_slot', side_effect=edit_and_change_pin):
            with self.assertRaisesRegex(ValueError, 'module changed during input preparation'):
                runner.save_input_value(self.document, ('variable', 'MAIN', 'N'), 'INTEGER', '5', expected=before)
        self.assertEqual(self.document.read_bytes(), before)

    def test_cli_prepares_linked_inputs_and_replays_explicit_context(self):
        main = self.module('MAIN', 'WRITE(n)', 'VAR n FROM LIB:INTEGER')
        lib = self.module('LIB')
        command = self.cli('karel2py.runner', 'create-project', self.document, main, lib, '--entry', 'MAIN', '--discover')
        self.assertEqual(command.returncode, 0, command.stderr)
        self.assertEqual(json.loads(command.stdout)['inputs'], 1)
        before = self.document.read_bytes()
        read_only = self.cli('karel2py.runner', 'discover-project', self.document)
        self.assertEqual(read_only.returncode, 0, read_only.stderr)
        self.assertEqual(json.loads(read_only.stdout)['inputs'][0]['program'], 'LIB')
        self.assertEqual(self.document.read_bytes(), before)

        context = self.folder / 'context.json'
        context.write_text(json.dumps({'variables': [dict(program='LIB', path='N', type='INTEGER', value=13)]}),
                           encoding='utf-8')
        command = self.cli('karel2py.runner', 'prepare-project', self.document, '--context', context)
        self.assertEqual(command.returncode, 0, command.stderr)
        self.assertEqual(json.loads(command.stdout)['requirements'], 0)
        command = self.cli('karel2py.runner', 'run', self.document)
        self.assertEqual(command.returncode, 0, command.stderr)
        saved, revision = runner.read_document(self.document)
        self.assertEqual(saved['results']['text_output'].strip(), '13')
        context.write_text('null', encoding='utf-8')
        command = self.cli('karel2py.runner', 'prepare-project', self.document, '--context', context)
        self.assertNotEqual(command.returncode, 0)
        self.assertEqual(self.document.read_bytes(), revision)

    def test_cli_sets_linked_array_cells_by_storage_owner(self):
        main = self.module('MAIN', 'n=read_pair()', routines='ROUTINE read_pair:INTEGER FROM LIB')
        lib = self.module('LIB', declarations='VAR slots:ARRAY[2] OF INTEGER',
                          routines='ROUTINE read_pair:INTEGER BEGIN RETURN slots[1]+slots[2] END read_pair')
        self.create(main, lib, discover=True)
        before = self.document.read_bytes()
        command = ('karel2py.runner', 'set-input', self.document, 'variable')
        wrong_owner = self.cli(*command, 'MAIN', 'SLOTS[1]', '--type', 'INTEGER', '--value', '21')
        self.assertEqual(wrong_owner.returncode, 2, wrong_owner.stderr)
        self.assertIn('no longer in the discovery report', wrong_owner.stderr)
        self.assertEqual(self.document.read_bytes(), before)

        for index, value in ((1, '21'), (2, '22')):
            changed = self.cli(*command, 'LIB', f'SLOTS[{index}]', '--root', 'SLOTS',
                               '--type', 'INTEGER', '--value', value)
            self.assertEqual(changed.returncode, 0, changed.stderr)
        completed = runner.run_document(self.document)
        self.assertEqual(completed['results']['status'], 'completed', completed['results']['error'])
        self.assertEqual(completed['results']['programs']['MAIN']['values']['N'], 43)
        self.assertEqual(completed['inputs']['context']['variables'],
                         [dict(program='LIB', path='SLOTS', type=['ARRAY', 2, ['INTEGER']], value=[21, 22])])

        edits = self.folder / 'linked-edits.json'
        rows = [dict(kind='variable', program='LIB', path=f'SLOTS[{index}]', root_path='SLOTS',
                     type='INTEGER', value=value) for index, value in ((1, 4), (2, 9))]
        edits.write_text(json.dumps(rows), encoding='utf-8')
        process = self.cli('karel2py.runner', 'set-inputs', self.document, edits)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(runner.read_document(self.document)[0]['results'], completed['results'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['programs']['MAIN']['values']['N'], 13)

    def test_refresh_project_preserves_owners_limits_and_compatible_array_cells(self):
        main = self.module('MAIN', 's=n+read_n()+gone+values[1]+values[2] n=99',
                           'VAR n,s,gone:INTEGER values:ARRAY[2] OF INTEGER', 'ROUTINE read_n:INTEGER FROM LIB')
        lib = self.module('LIB', routines='ROUTINE read_n:INTEGER BEGIN RETURN n END read_n')
        variables = [dict(program=owner, path=path, type=spec, value=value) for owner, path, spec, value in (
            ('MAIN', 'N', 'INTEGER', 4), ('LIB', 'N', 'INTEGER', 3), ('MAIN', 'GONE', 'INTEGER', 10),
            ('MAIN', 'VALUES', ['ARRAY', 2, ['INTEGER']], [5, 6]))]
        context = {'variables': variables, 'numeric': {'count': 1, 'values': {'1': 21}}}
        self.create(main, lib, context=context, discover=True, max_steps=123, max_cycles=456, max_output_chars=789)
        original = runner.run_document(self.document)
        self.assertEqual(original['results']['programs']['MAIN']['values']['N'], 99)
        before = self.document.read_bytes()
        main = self.module('MAIN', 's=n+read_n()+values[1]+values[2]',
                           'VAR n,s:INTEGER values:ARRAY[3] OF INTEGER', 'ROUTINE read_n:INTEGER FROM LIB')
        replacement_lib = self.folder / 'new_lib.py'
        lib.rename(replacement_lib)
        new_folder = self.folder / 'revised'
        new_folder.mkdir()
        destination = new_folder / 'linked.run.json'
        with patch('builtins.exec', side_effect=AssertionError('target executed during refresh')):
            refreshed = runner.refresh_project_document(self.document, destination, [replacement_lib, main], expected=before)
        self.assertEqual(self.document.read_bytes(), before)
        self.assertEqual(refreshed['limits'], original['limits'])
        self.assertIsNone(refreshed['results'])
        self.assertEqual([row['program'] for row in refreshed['target']['modules']], ['LIB', 'MAIN'])
        for pin, path in zip(refreshed['target']['modules'], (replacement_lib, main), strict=True):
            self.assertEqual((destination.parent / pin['path']).resolve(), path)
        annotations = refreshed['inputs']['template']['refresh']
        self.assertEqual(annotations['previous_target'], original['target'])
        self.assertEqual(annotations['previous_document'],
                         dict(path=str(Path('../session.run.json')), sha256=sha256(before).hexdigest()))
        self.assertTrue(annotations['comparison_complete'])
        self.assertEqual([(row['program'], row['path']) for row in annotations['changes']['removed']], [('MAIN', 'GONE')])
        self.assertEqual([(row['path'], row['status'], row['preserved_leaves']) for row in annotations['variables']],
                         [('GONE', 'not-discovered', 0), ('VALUES', 'migrated', 2)])
        inputs = refreshed['inputs']['context']
        self.assertEqual(inputs['numeric'], context['numeric'])
        self.assertEqual({(row['program'], row['path']): row['value'] for row in inputs['variables']},
                         {('MAIN', 'N'): 4, ('LIB', 'N'): 3, ('MAIN', 'VALUES'): [5, 6, MISSING]})
        result = runner.run_document(destination)['results']
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['programs']['MAIN']['values']['S'], 18)
        saved, revision = runner.prepare_project_document(destination)
        self.assertEqual(saved['inputs']['template']['refresh'], annotations)
        self.assertEqual(saved['results'], result)
        saved, _ = runner.save_input_value(destination, ('variable', 'LIB', 'N'), 'INTEGER', '9', expected=revision)
        self.assertEqual(saved['inputs']['template']['refresh'], annotations)

    def test_refresh_project_resets_incompatible_types_without_guessing_new_owners(self):
        main = self.module('MAIN', 'WRITE(n,flag)', 'VAR n,flag:INTEGER')
        context = {'variables': [dict(program='MAIN', path=path, type='INTEGER', value=value)
                                 for path, value in [('N', 7), ('FLAG', 12)]]}
        self.create(main, discover=True, context=context)
        main = self.module('MAIN', '', 'VAR flag:BOOLEAN', 'ROUTINE show_flag BEGIN WRITE(flag) END show_flag')
        other = self.module('OTHER', 'show_flag() WRITE(n)', 'VAR n:INTEGER', 'ROUTINE show_flag FROM MAIN')
        destination = self.folder / 'revised.run.json'
        before = self.document.read_bytes()
        result = self.cli('karel2py.runner', 'refresh-project', self.document, destination, other, main, '--entry', 'other')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['changes'],
                         dict(added=1, removed=1, changed=1, retained=0, unresolved=0))
        self.assertEqual(self.document.read_bytes(), before)
        saved, _ = runner.read_document(destination)
        self.assertEqual(saved['target']['program'], 'OTHER')
        refresh = saved['inputs']['template']['refresh']
        self.assertEqual([(row['program'], row['path'], row['status']) for row in refresh['variables']],
                         [('MAIN', 'N', 'not-discovered'), ('MAIN', 'FLAG', 'reset')])
        self.assertEqual({(row['program'], row['path']): row['value'] for row in saved['inputs']['context']['variables']},
                         {('MAIN', 'FLAG'): MISSING, ('OTHER', 'N'): MISSING})
        saved['inputs']['template']['refresh']['previous_target']['modules'][0]['sha256'] = 'bad'
        destination.write_text(json.dumps(saved), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Malformed previous linked refresh target'):
            runner.read_document(destination)

    def test_refresh_project_reports_unproven_removals_when_new_linkage_is_unresolved(self):
        main = self.module('MAIN', 'WRITE(read_n())', routines='ROUTINE read_n:INTEGER FROM LIB')
        lib = self.module('LIB', routines='ROUTINE read_n:INTEGER BEGIN RETURN n END read_n')
        context = {'variables': [dict(program='LIB', path='N', type='INTEGER', value=3)]}
        self.create(main, lib, discover=True, context=context)
        with lib.open('ab') as stream:
            stream.write(b'raise AssertionError("module executed during refresh")\n')
        destination = self.folder / 'revised.run.json'
        saved = runner.refresh_project_document(self.document, destination, [main, lib])
        template = saved['inputs']['template']
        self.assertFalse(template['refresh']['comparison_complete'])
        self.assertFalse(template['refresh']['changes']['removed'])
        self.assertEqual(template['refresh']['changes']['unresolved'][0]['before']['program'], 'LIB')
        self.assertEqual(template['refresh']['variables'][0]['status'], 'unresolved')
        self.assertEqual(saved['inputs']['context']['variables'], [])
        self.assertEqual([row['code'] for row in template['discovery']['unresolved']], ['contract', 'routine'])

    def test_refresh_project_context_only_source_and_fresh_provenance_on_next_refresh(self):
        main = self.module('MAIN', 'WRITE(n)')
        context = {'variables': [dict(program='MAIN', path='N', type='INTEGER', value=8)]}
        self.create(main, context=context)
        first = self.folder / 'first.run.json'
        saved = runner.refresh_project_document(self.document, first, [main])
        template = saved['inputs']['template']
        self.assertFalse(template['refresh']['baseline_known'])
        self.assertEqual(template['refresh']['changes']['unresolved'][0]['after']['path'], 'N')
        second = self.folder / 'second.run.json'
        saved = runner.refresh_project_document(first, second, [main])
        refresh = saved['inputs']['template']['refresh']
        self.assertTrue(refresh['comparison_complete'])
        self.assertEqual(refresh['previous_document']['path'], first.name)
        self.assertEqual(refresh['changes']['retained'][0]['path'], 'N')
        self.assertEqual(runner.run_document(second)['results']['text_output'].strip(), '8')

    def test_refresh_project_refuses_stale_source_and_reviewed_pins(self):
        main, lib = self.module('MAIN'), self.module('LIB')
        self.create(main, lib, discover=True)
        original = self.document.read_bytes()
        destination = self.folder / 'revised.run.json'
        with self.assertRaisesRegex(ValueError, 'changed on disk'):
            runner.refresh_project_document(self.document, destination, [main, lib], expected=b'stale')
        pins = inspect_project_modules([main, lib])
        with lib.open('ab') as stream:
            stream.write(b'# changed after module review\n')
        with self.assertRaisesRegex(ValueError, 'changed after review'):
            runner.refresh_project_document(self.document, destination, [main, lib], expected_modules=pins)
        self.assertEqual(self.document.read_bytes(), original)
        self.assertFalse(destination.exists())

    def test_refresh_project_rechecks_source_and_module_bytes_before_publication(self):
        from karel2py.input_refresh import refresh_linked_inputs

        main, lib = self.module('MAIN'), self.module('LIB')
        self.create(main, lib, discover=True)
        original = self.document.read_bytes()
        lib_bytes = lib.read_bytes()
        destination = self.folder / 'revised.run.json'
        for path, expected_error in [(lib, 'module changed during'), (self.document, 'external edits preserved')]:
            with self.subTest(path=path):
                modified = path.read_bytes() + b'\n'

                def refresh_and_change(*args):
                    prepared = refresh_linked_inputs(*args)
                    path.write_bytes(modified)
                    return prepared

                with patch('karel2py.input_refresh.refresh_linked_inputs', side_effect=refresh_and_change):
                    with self.assertRaisesRegex(ValueError, expected_error):
                        runner.refresh_project_document(self.document, destination, [main, lib])
                self.assertFalse(destination.exists())
                self.assertEqual(path.read_bytes(), modified)
                if path == lib:
                    self.assertEqual(self.document.read_bytes(), original)
                    lib.write_bytes(lib_bytes)

    def test_refresh_project_protects_existing_destinations_and_refuses_running_marker(self):
        main, lib = self.module('MAIN'), self.module('LIB')
        document = self.create(main, lib, discover=True)
        original = self.document.read_bytes()
        destination = self.folder / 'revised.run.json'
        destination.write_bytes(b'existing')
        for path, error in [(destination, FileExistsError), (self.document, ValueError), (main, ValueError)]:
            with self.subTest(path=path), self.assertRaises(error):
                runner.refresh_project_document(self.document, path, [main])
        self.assertEqual(destination.read_bytes(), b'existing')
        self.assertEqual(self.document.read_bytes(), original)
        document['results'] = {'status': 'running'}
        running = json.dumps(document).encode()
        self.document.write_bytes(running)
        with self.assertRaisesRegex(ValueError, 'running or interrupted'):
            runner.refresh_project_document(self.document, destination, [main, lib])
        self.assertEqual(self.document.read_bytes(), running)

    def test_discovery_follows_linked_reference_writes_and_transitive_global_owners(self):
        main = self.module('MAIN', 'fill(cell) w=11 WRITE(n,cell)', 'VAR n,w FROM BRIDGE:INTEGER cell:INTEGER',
                           'ROUTINE fill(x:INTEGER) FROM BRIDGE')
        bridge = self.module('BRIDGE', 'WRITE(unused)', 'VAR n,w FROM DATA:INTEGER unused:INTEGER',
                             'ROUTINE fill(dst:INTEGER) BEGIN dst=w END fill')
        data = self.module('DATA', declarations='VAR n,w:INTEGER')
        context = {'variables': [dict(program='DATA', path=name, type='INTEGER', value=value)
                                 for name, value in (('N', 2), ('W', 3))]}
        created = self.create(main, bridge, data, context=context)
        revision = self.document.read_bytes()
        with patch('builtins.exec', side_effect=AssertionError('discovery executed the target')):
            report = discover_project_document(self.document, expected=revision)
        self.assertEqual(self.document.read_bytes(), revision)
        self.assertEqual(report['target']['modules'], created['target']['modules'])
        self.assertEqual(report['target']['sha256'], sha256(revision).hexdigest())
        self.assertTrue(report['complete'])
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('DATA', 'N', 'required'), ('DATA', 'W', 'required')])
        origin = report['inputs'][1]['locations'][0]
        self.assertEqual((origin['program'], origin['routine']), ('BRIDGE', 'FILL'))
        self.assertEqual(runner.run_document(self.document)['results']['programs']['MAIN']['values']['CELL'], 3)

    def test_linked_discovery_follows_scheduled_body_and_imported_storage(self):
        main = self.module('MAIN',
                           "target='child' RUN_TASK(target,0,FALSE,FALSE,0,s) WAIT FOR EVENT[1]",
                           'VAR target:STRING[8] s:INTEGER')
        child = self.module('CHILD', 'n=4 WRITE(n+seed,CR) SIGNAL EVENT[1]',
                            'VAR n:INTEGER seed FROM DATA:INTEGER')
        data = self.module('DATA', 'WRITE(untouched)', 'VAR seed,untouched:INTEGER')
        context = {'variables': [dict(program='DATA', path='SEED', type='INTEGER', value=17)]}
        with patch('builtins.exec', side_effect=AssertionError('module executed while discovering tasks')):
            saved = self.create(main, child, data, discover=True, context=context)
            report = discover_project_document(self.document)
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('DATA', 'SEED', 'conditional')])
        self.assertEqual(report['inputs'][0]['locations'][0]['program'], 'CHILD')
        self.assertEqual([row['status'] for row in saved['inputs']['template']['bindings']], ['supplied'])
        self.assertIn('task-scheduling', [row['code'] for row in report['unresolved']])
        self.assertFalse(report['complete'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['text_output'].split(), ['21'])

    def test_linked_discovery_bounds_cyclic_dynamic_and_missing_task_targets(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) RUN_TASK(varname,0,FALSE,FALSE,0,s)",
                           'VAR varname:STRING[8] s:INTEGER')
        child = self.module('CHILD',
                            "WRITE(n) RUN_TASK('MAIN',0,FALSE,FALSE,0,s) RUN_TASK('MISSING',0,FALSE,FALSE,0,s)")
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual([(row['program'], row['path']) for row in report['inputs']],
                         [('CHILD', 'N'), ('MAIN', 'VARNAME')])
        targets = [row for row in report['unresolved'] if row['code'] == 'task-target']
        self.assertEqual([row['location']['program'] for row in targets], ['CHILD', 'CHILD', 'MAIN'])
        self.assertIn('Recursive', targets[0]['message'])
        self.assertIn('MISSING', targets[1]['message'])
        self.assertIn('dynamic', targets[2]['message'])

    def test_linked_paused_entry_does_not_require_dormant_body_inputs(self):
        main = self.module('MAIN', "target='CHILD' RUN_TASK(target,0,TRUE,FALSE,0,s) WRITE(s,CR)",
                           'VAR target:STRING[12] s:INTEGER')
        child = self.module('CHILD', 'WRITE(n,CR)')
        with patch('builtins.exec', side_effect=AssertionError('module executed during parked entry discovery')):
            saved = self.create(main, child, discover=True)
        report = saved['inputs']['template']['discovery']
        self.assertEqual(report['inputs'], [])
        self.assertEqual([row['code'] for row in report['unresolved']], ['task-scheduling'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'paused')
        self.assertEqual(result['programs']['CHILD'], {'state': 'paused', 'values': {'N': MISSING, 'S': MISSING}})
        self.assertEqual(result['text_output'].split(), ['0'])

    def test_linked_continuations_discover_the_parked_entry_after_a_signal(self):
        child = self.module('CHILD', 'WRITE(n,CR)')
        context = {'variables': [
            dict(program='MAIN', path='EVENT_NO', type='INTEGER', value=2),
            dict(program='CHILD', path='N', type='INTEGER', value=21),
        ]}
        for index, continuation in enumerate(('CONT_TASK(target,s)', 'RUN_TASK(target,9,TRUE,FALSE,0,s)',
                                               'RESUME PROGRAM[1]')):
            with self.subTest(continuation=continuation):
                main = self.module('MAIN', """
                    target='CHILD' RUN_TASK(target,0,TRUE,FALSE,0,s)
                    SIGNAL EVENT[event_no] WAIT FOR EVENT[event_no] DELAY 1
                    """ + continuation, 'VAR target:STRING[12] s,event_no:INTEGER')
                document = self.folder / f'resume-{index}.run.json'
                saved = create_project_document([child, main], document, entry='MAIN', context=context, discover=True)
                report = saved['inputs']['template']['discovery']
                self.assertEqual({(row['program'], row['path']): row['certainty'] for row in report['inputs']},
                                 {('CHILD', 'N'): 'conditional', ('MAIN', 'EVENT_NO'): 'required'})
                gaps = [row for row in report['unresolved'] if row['code'] == 'task-continuation']
                self.assertEqual(len(gaps), 1)
                self.assertIn('paused entry', gaps[0]['message'])
                replay = runner.run_document(document)['results']
                self.assertEqual(replay['status'], 'completed', replay['error'])
                self.assertEqual(replay['text_output'].split(), ['21'])

    def test_linked_first_direct_checkpoint_parks_before_for_bound_reads(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) DELAY 1")
        child = self.module('CHILD', 'FOR i=first TO 2 DO WRITE(i) ENDFOR', 'VAR i,first:INTEGER')
        self.create(main, child)
        self.assertEqual(discover_project_document(self.document)['inputs'], [])
        replay = runner.run_document(self.document)['results']
        self.assertEqual(replay['status'], 'paused', replay['error'])
        self.assertEqual(replay['programs']['CHILD']['values']['I'], MISSING)

    def test_linked_unproven_dispatch_entry_keeps_potential_body_reads(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) DELAY 1")
        child = self.module('CHILD', 'start:: WRITE(first) GOTO done done::', 'VAR first:INTEGER')
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('CHILD', 'FIRST', 'conditional')])
        self.assertIn('statement', {row['code'] for row in report['unresolved']})

    def test_linked_paused_entry_survives_structured_merge_and_wakes_on_a_known_target(self):
        main = self.module('MAIN', """
            IF choice THEN
              RUN_TASK('CHILD',0,TRUE,FALSE,0,s)
            ELSE
              RUN_TASK('CHILD',0,TRUE,FALSE,0,s)
            ENDIF
            DELAY 1 CONT_TASK('CHILD',s)
        """, 'VAR choice:BOOLEAN s:INTEGER')
        child = self.module('CHILD', 'WRITE(n,CR)')
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual({(row['program'], row['path']): row['certainty'] for row in report['inputs']},
                         {('CHILD', 'N'): 'conditional', ('MAIN', 'CHOICE'): 'required'})
        self.assertIn('paused entry', next(row for row in report['unresolved']
                                          if row['code'] == 'task-continuation')['message'])

    def test_linked_dynamic_continuation_falls_back_to_potential_child_reads(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) CONT_TASK(target,s)",
                           'VAR target:STRING[12] s:INTEGER')
        child = self.module('CHILD', 'WRITE(n,CR)')
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual({(row['program'], row['path']): row['certainty'] for row in report['inputs']},
                         {('CHILD', 'N'): 'conditional', ('MAIN', 'TARGET'): 'conditional'})
        self.assertIn('task-target', {row['code'] for row in report['unresolved']})

    def test_linked_in_body_continuation_finds_inputs_after_the_explicit_pause(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR EVENT[1] DELAY 1 CONT_TASK('CHILD',s)")
        child = self.module('CHILD', 'SIGNAL EVENT[1] PAUSE WRITE(n,CR)')
        context = {'variables': [dict(program='CHILD', path='N', type='INTEGER', value=19)]}
        self.create(main, child, context=context)
        report = discover_project_document(self.document)
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('CHILD', 'N', 'conditional')])
        self.assertIn('explicit in-body pause', next(row for row in report['unresolved']
                                                     if row['code'] == 'task-continuation')['message'])
        replay = runner.run_document(self.document)['results']
        self.assertEqual(replay['status'], 'completed', replay['error'])
        self.assertEqual(replay['text_output'].split(), ['19'])

    def test_linked_pause_keeps_later_inputs_dormant_without_a_continuation(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR EVENT[1]")
        child = self.module('CHILD', 'saved=seed SIGNAL EVENT[1] PAUSE WRITE(later,CR)',
                            'VAR saved,seed,later:INTEGER')
        context = {'variables': [dict(program='CHILD', path='SEED', type='INTEGER', value=8)]}
        with patch('builtins.exec', side_effect=AssertionError('module ran during suspension discovery')):
            saved = self.create(main, child, context=context, discover=True)
        report = saved['inputs']['template']['discovery']
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('CHILD', 'SEED', 'conditional')])
        replay = runner.run_document(self.document)['results']
        self.assertEqual(replay['status'], 'paused', replay['error'])
        self.assertEqual(replay['programs']['CHILD']['values']['SAVED'], 8)
        self.assertEqual(replay['text_output'], '')

    def test_linked_two_pauses_preserve_private_scalar_facts_across_resumes(self):
        child = self.module('CHILD', """
            saved=seed flag=TRUE SIGNAL EVENT[1] PAUSE
            IF flag THEN result=saved+first ELSE result=unused ENDIF
            SIGNAL EVENT[2] PAUSE
            WRITE(result+second,CR)
        """, 'VAR saved,seed,result,first,second,unused:INTEGER flag:BOOLEAN')
        prefix = """target='CHILD' RUN_TASK(target,0,FALSE,FALSE,0,s)
                    WAIT FOR EVENT[1] DELAY 1 CONT_TASK(target,s)
                    WAIT FOR EVENT[2] DELAY 1 """
        for finish in (False, True):
            with self.subTest(finish=finish):
                continuation = 'RUN_TASK(target,99,TRUE,FALSE,0,s)' if finish else ''
                main = self.module('MAIN', prefix+continuation, 'VAR target:STRING[12] s:INTEGER')
                context = {'variables': [
                    dict(program='CHILD', path=name, type='INTEGER', value=value)
                    for name, value in [('SEED', 5), ('FIRST', 6), ('SECOND', 7)][:3 if finish else 2]]}
                document = self.folder / f'two-pauses-{finish}.run.json'
                saved = create_project_document([main, child], document, entry='MAIN', context=context, discover=True)
                report = saved['inputs']['template']['discovery']
                self.assertEqual({row['path'] for row in report['inputs']},
                                 {'FIRST', 'SECOND', 'SEED'} if finish else {'FIRST', 'SEED'})
                self.assertTrue(all(row['program']=='CHILD' and row['certainty']=='conditional' for row in report['inputs']))
                self.assertEqual(sum(row['code']=='task-continuation' for row in report['unresolved']), 2 if finish else 1)
                replay = runner.run_document(document)['results']
                self.assertEqual(replay['status'], 'completed' if finish else 'paused', replay['error'])
                self.assertEqual(replay['programs']['CHILD']['values']['RESULT'], 11)
                self.assertEqual(replay['text_output'].strip(), '18' if finish else '')

    def test_linked_paused_entry_can_lead_to_a_separate_in_body_pause(self):
        main = self.module('MAIN', """
            RUN_TASK('CHILD',0,TRUE,FALSE,0,s) DELAY 1 CONT_TASK('CHILD',s)
            WAIT FOR EVENT[1] DELAY 1
        """)
        child = self.module('CHILD','saved=seed SIGNAL EVENT[1] PAUSE WRITE(later)',
                            'VAR saved,seed,later:INTEGER')
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual([row['path'] for row in report['inputs']], ['SEED'])
        self.assertIn('paused entry', next(row for row in report['unresolved']
                                          if row['code']=='task-continuation')['message'])

    def test_linked_dynamic_resume_recovers_reads_beyond_the_slice(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) CONT_TASK(target,s)",
                           'VAR target:STRING[12] s:INTEGER')
        child = self.module('CHILD','PAUSE WRITE(n,CR)')
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual({(row['program'], row['path']) for row in report['inputs']},
                         {('CHILD','N'), ('MAIN','TARGET')})
        self.assertIn('task-target', {row['code'] for row in report['unresolved']})

    def test_linked_conflicting_pause_cursors_keep_all_potential_reads(self):
        main = self.module('MAIN', """
            RUN_TASK('CHILD',0,FALSE,FALSE,0,s) DELAY 1
            IF choice THEN CONT_TASK('CHILD',s) ENDIF
            DELAY 1 CONT_TASK('CHILD',s)
        """, 'VAR choice:BOOLEAN s:INTEGER')
        child = self.module('CHILD', 'PAUSE WRITE(middle) PAUSE WRITE(tail)',
                            'VAR middle,tail:INTEGER')
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual({(row['program'], row['path']) for row in report['inputs']},
                         {('CHILD','MIDDLE'), ('CHILD','TAIL'), ('MAIN','CHOICE')})
        self.assertTrue(all('live suspended frame' in row['message'] for row in report['unresolved']
                            if row['code']=='task-continuation'))

    def test_linked_shared_storage_disables_private_pause_state_proof(self):
        main = self.module('MAIN', """
            RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR EVENT[1] DELAY 1
            flag=FALSE CONT_TASK('CHILD',s)
        """, 'VAR flag FROM CHILD:BOOLEAN s:INTEGER')
        child = self.module('CHILD', """
            flag=TRUE SIGNAL EVENT[1] PAUSE
            IF flag THEN WRITE(one,CR) ELSE WRITE(two,CR) ENDIF
        """, 'VAR flag:BOOLEAN one,two:INTEGER')
        context = {'variables': [dict(program='CHILD', path='TWO', type='INTEGER', value=22)]}
        self.create(main, child, context=context)
        report = discover_project_document(self.document)
        self.assertTrue({'ONE','TWO'} <= {row['path'] for row in report['inputs']})
        self.assertIn('live suspended frame', next(row for row in report['unresolved']
                                                   if row['code']=='task-continuation')['message'])
        replay = runner.run_document(self.document)['results']
        self.assertEqual(replay['status'], 'completed', replay['error'])
        self.assertEqual(replay['text_output'].split(), ['22'])

    def test_linked_discovery_finds_handler_callbacks_and_eager_captures(self):
        main = self.module('MAIN', 'install(seed)', 'VAR seed:INTEGER', 'ROUTINE install(x:INTEGER) FROM LIB')
        lib = self.module('LIB', declarations='VAR rate,captured_value,never,fallback,shadowed,out:INTEGER ready:BOOLEAN',
                          routines="""ROUTINE install(value:INTEGER)
                          BEGIN
                            CONDITION[1]: WITH $SCAN_TIME=rate
                              WHEN FALSE DO out=EVAL(captured_value)+never
                              WHEN ready DO out=value WRITE(out,CR)
                              WHEN TRUE DO WRITE(fallback,CR)
                              WHEN TRUE DO WRITE(shadowed,CR)
                            ENDCONDITION
                            ENABLE CONDITION[1]
                            never=0
                          END install""")
        entries = [('LIB', 'RATE', 'INTEGER', 0), ('LIB', 'CAPTURED_VALUE', 'INTEGER', 5),
                   ('LIB', 'READY', 'BOOLEAN', True), ('MAIN', 'SEED', 'INTEGER', 42)]
        context = {'variables': [dict(program=owner, path=path, type=spec, value=value)
                                 for owner, path, spec, value in entries]}
        self.create(main, lib, context=context, discover=True)
        report = discover_project_document(self.document)
        self.assertEqual({(row['program'], row['path']): row['certainty'] for row in report['inputs']},
                         {('LIB', 'RATE'): 'required', ('LIB', 'CAPTURED_VALUE'): 'required',
                          ('LIB', 'READY'): 'conditional', ('LIB', 'FALLBACK'): 'conditional',
                          ('MAIN', 'SEED'): 'conditional'})
        reference = next(row for row in report['inputs'] if row['path'] == 'SEED')
        self.assertEqual(reference['locations'][0]['program'], 'LIB')
        self.assertEqual(reference['locations'][0]['routine'], 'INSTALL')
        self.assertTrue(all(row['code'] == 'condition-scan' for row in report['unresolved']))
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['text_output'].split(), ['42'])

    def test_linked_discovery_keeps_async_writes_out_of_caller_flow(self):
        main = self.module('MAIN', """
            CONDITION[1]: WHEN TRUE DO from_handler=1 ENDCONDITION
            WRITE(from_handler)
            RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
            WRITE(from_child)
        """, 'VAR from_handler,from_child,s:INTEGER')
        child = self.module('CHILD', 'from_child=2', 'VAR from_child FROM MAIN:INTEGER')
        self.create(main, child)
        report = discover_project_document(self.document)
        self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                         {'FROM_HANDLER': 'required', 'FROM_CHILD': 'conditional'})

    def test_linked_discovery_preserves_capture_order_and_accepts_legacy_plans(self):
        from karel2py.input_contract import attach, extract

        main = self.module('MAIN', """
            CONDITION[1]:
              WHEN EVAL(increment())>EVAL(n) DO WRITE(selected)
            ENDCONDITION
            ENABLE CONDITION[1]
        """, 'VAR n,selected:INTEGER',
                           'ROUTINE increment:INTEGER BEGIN n=7 RETURN n END increment')
        self.create(main)
        report = discover_project_document(self.document)
        self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                         {'N': 'required', 'SELECTED': 'conditional'})
        source = main.read_text(encoding='utf-8')
        plan = extract(source)
        clauses = plan['body'][0]['body']
        self.assertEqual(len(clauses[0].pop('captures')), 2)
        lines = [line.partition(' = ')[0]+' = None' if line.startswith(
                 ('    input_analysis = ', '    input_analysis_sha256 = ')) else line for line in source.splitlines()]
        main.write_bytes(attach('\n'.join(lines)+'\n', plan).encode())
        legacy = self.folder / 'legacy.run.json'
        create_project_document([main], legacy, entry='MAIN')
        report = discover_project_document(legacy)
        self.assertIn('condition-capture', [row['code'] for row in report['unresolved']])
        self.assertFalse(report['complete'])

    def test_linked_handlers_distinguish_dormant_purged_and_replaced_definitions(self):
        main = self.module('MAIN', """
            ENABLE CONDITION[1]
            CONDITION[1]: WHEN TRUE DO WRITE(dormant) ENDCONDITION
            CONDITION[2]: WHEN TRUE DO WRITE(purged,EVAL(capture)) ENDCONDITION
            PURGE CONDITION[2]
            CONDITION[2]: WHEN TRUE DO WRITE(active,CR) ENDCONDITION
            DISABLE CONDITION[2]
            ENABLE CONDITION[2]
            result=0
        """, 'VAR dormant,purged,capture,active,result:INTEGER')
        context = {'variables': [dict(program='MAIN', path=name, type='INTEGER', value=value)
                                 for name, value in [('CAPTURE', 3), ('ACTIVE', 8)]]}
        saved = self.create(main, context=context, discover=True)
        report = saved['inputs']['template']['discovery']
        self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                         {'CAPTURE': 'required', 'ACTIVE': 'conditional'})
        self.assertEqual([row['code'] for row in report['unresolved']], ['condition-scan'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'].split(), ['8'])

    def test_linked_handler_merge_keeps_same_number_alternatives(self):
        main = self.module('MAIN', """
            IF choose THEN
              CONDITION[3]: WHEN TRUE DO WRITE(left_value,CR) ENDCONDITION
            ELSE
              CONDITION[3]: WHEN TRUE DO WRITE(right_value,CR) ENDCONDITION
            ENDIF
            ENABLE CONDITION[3]
            done=TRUE
        """, 'VAR choose,done:BOOLEAN left_value,right_value:INTEGER')
        context = {'variables': [
            dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
            dict(program='MAIN', path='RIGHT_VALUE', type='INTEGER', value=42)]}
        saved = self.create(main, context=context, discover=True)
        report = saved['inputs']['template']['discovery']
        self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                         {'CHOOSE': 'required', 'LEFT_VALUE': 'conditional', 'RIGHT_VALUE': 'conditional'})
        replay = runner.run_document(self.document)['results']
        self.assertEqual(replay['status'], 'completed', replay['error'])
        self.assertEqual(replay['text_output'].split(), ['42'])

    def test_linked_handler_activation_uses_invocation_scope_and_definition_captures(self):
        main = self.module('MAIN', """
            CONDITION[1]: WHEN TRUE DO WRITE(other) ENDCONDITION
            install()
            arm()
        """, 'VAR other:INTEGER', 'ROUTINE install FROM LIB ROUTINE arm FROM LIB')
        lib = self.module('LIB', declarations='VAR initialized,seed,output_value,expired:INTEGER', routines="""
            ROUTINE install
            BEGIN
                CONDITION[1]: WHEN TRUE DO WRITE(expired,CR) ENDCONDITION
            END install
            ROUTINE configure
            BEGIN
                CONDITION[1]: WHEN TRUE DO WRITE(initialized+EVAL(seed),CR) ENDCONDITION
            END configure
            ROUTINE arm
            BEGIN
                ENABLE CONDITION[1]
                configure()
                initialized=10
                seed=100
                ENABLE CONDITION[1]
                output_value=0
            END arm
        """)
        context = {'variables': [dict(program='LIB', path='SEED', type='INTEGER', value=17)]}
        saved = self.create(main, lib, context=context, discover=True)
        report = saved['inputs']['template']['discovery']
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('LIB', 'SEED', 'required')])
        self.assertEqual(report['inputs'][0]['locations'][0]['routine'], 'CONFIGURE')
        replay = runner.run_document(self.document)['results']
        self.assertEqual(replay['status'], 'completed', replay['error'])
        self.assertEqual(replay['text_output'].split(), ['27'])

    def test_linked_handler_dynamic_or_nested_activation_keeps_conditional_reads(self):
        for control, expected in [
            ('ENABLE CONDITION[selection]', {'SELECTION': 'required', 'PAYLOAD': 'conditional'}),
            ('ENABLE CONDITION[2]', {'PAYLOAD': 'conditional'}),
        ]:
            with self.subTest(control=control):
                main = self.module('MAIN', """
                    CONDITION[1]: WHEN TRUE DO WRITE(payload) ENDCONDITION
                    CONDITION[2]: WHEN TRUE DO ENABLE CONDITION[1] ENDCONDITION
                    """ + control, 'VAR selection,payload:INTEGER')
                path = self.folder / ('dynamic.run.json' if 'selection' in control else 'nested.run.json')
                saved = create_project_document([main], path, entry='MAIN', discover=True)
                report = saved['inputs']['template']['discovery']
                self.assertEqual({row['path']: row['certainty'] for row in report['inputs']}, expected)
                self.assertIn('condition-scan', {row['code'] for row in report['unresolved']})

    def test_linked_motion_discovery_prepares_temporal_selectors_and_callback_inputs(self):
        main = self.module('MAIN', 'ATTACH work()', 'VAR payload:INTEGER', 'ROUTINE work FROM LIB')
        lib = self.module('LIB', declarations=(
            'VAR g,accel,offset,node_id,frozen,mark:INTEGER distance:REAL payload FROM MAIN:INTEGER'),
            routines="""ROUTINE work
            VAR boost:INTEGER
            BEGIN
                boost=5
                WITH $ACCEL_OVRD[g]=accel
                MOVE AWAY distance,
                    WHEN FALSE DO WRITE(EVAL(frozen))
                    WHEN TRUE DO WRITE(mark,CR)
                    WHEN TIME offset BEFORE NODE[node_id] DO WRITE(EVAL(frozen)+payload+boost,CR)
                    WHEN AT NODE[node_id] DO WRITE(EVAL(frozen),CR)
                ENDMOVE
            END work""")
        variables = [dict(program='LIB', path=name, type='INTEGER', value=value) for name, value in (
            ('G', 1), ('ACCEL', 100), ('OFFSET', 2), ('NODE_ID', 1), ('FROZEN', 11), ('MARK', 7))]
        variables.extend([dict(program='LIB', path='DISTANCE', type='REAL', value=3.0),
                          dict(program='MAIN', path='PAYLOAD', type='INTEGER', value=20)])
        context = {
            'motion': {'groups': {'1': 2}, 'responses': [
                {'operation': 'MOVE AWAY', 'completed': True, 'delay_ms': 7, 'node_times': {'0': 0, '1': 7}}]},
            'group_locks': {'groups': [1]},
            'variables': variables,
        }
        with patch('builtins.exec', side_effect=AssertionError('module executed during motion discovery')):
            saved = self.create(main, lib, discover=True, context=context)
        report = saved['inputs']['template']['discovery']
        self.assertEqual({(row['program'], row['path']): row['certainty'] for row in report['inputs']},
                         {**{('LIB', name): 'required' for name in ('G', 'ACCEL', 'DISTANCE', 'OFFSET',
                                                                    'NODE_ID', 'FROZEN')},
                          ('LIB', 'MARK'): 'conditional', ('MAIN', 'PAYLOAD'): 'conditional'})
        self.assertEqual({row['code'] for row in report['unresolved']}, {'motion-control', 'motion-progress'})
        self.assertEqual(saved['inputs']['template']['requirements'], [])
        payload = next(row for row in report['inputs'] if row['path'] == 'PAYLOAD')
        self.assertEqual(payload['locations'][0]['program'], 'LIB')
        self.assertEqual(payload['locations'][0]['routine'], 'WORK')

        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['text_output'].split(), ['7', '36', '11'])

    def test_motion_discovery_keeps_capture_order_and_prunes_only_after_cancelling_until(self):
        main = self.module('MAIN', """
            ATTACH
            WITH $ACCEL_OVRD[group_arg()]=setting
            MOVE AWAY distance_arg(),
                WHEN FALSE DO WRITE(EVAL(frozen))
                WHEN TRUE DO WRITE(first,CR)
                UNTIL TRUE THEN result=last
                WHEN TRUE DO WRITE(unreached)
            ENDMOVE
            WRITE(result,CR)
        """, 'VAR setting,frozen,first,last,result,unreached:INTEGER', """
            ROUTINE group_arg:INTEGER BEGIN setting=100 RETURN 1 END group_arg
            ROUTINE distance_arg:REAL BEGIN frozen=20 RETURN 1.0 END distance_arg
        """)
        saved = self.create(main, discover=True)
        report = saved['inputs']['template']['discovery']
        self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                         {'FIRST': 'conditional', 'LAST': 'conditional', 'RESULT': 'conditional'})
        services = {row['service'] for row in saved['inputs']['template']['requirements']
                    if row['code'] == 'service'}
        self.assertEqual(services, {'motion', 'group_locks'})

        _, revision = runner.prepare_project_document(self.document, context={
            'motion': {'groups': {'1': 2}, 'capture_only': True},
            'group_locks': {'groups': [1]},
            'variables': [dict(program='MAIN', path=name, type='INTEGER', value=value)
                          for name, value in [('FIRST', 8), ('LAST', 26)]],
        })
        replay = runner.run_document(self.document, expected=revision)['results']
        self.assertEqual(replay['status'], 'completed', replay['error'])
        self.assertEqual(replay['text_output'].split(), ['8', '26'])

    def test_motion_discovery_keeps_path_selectors_and_nowait_action_reads(self):
        main = self.module('MAIN', """
            MOVE ALONG route[first..last] NOWAIT,
                WHEN AT NODE[node_id] DO WRITE(extra)
            ENDMOVE
        """, 'VAR route:PATH first,last,node_id,extra:INTEGER')
        self.create(main)
        report = discover_project_document(self.document)
        self.assertEqual({row['path']: row['certainty'] for row in report['inputs']},
                         {'FIRST': 'required', 'LAST': 'required', 'NODE_ID': 'required', 'EXTRA': 'conditional'})
        self.assertEqual({row['code'] for row in report['unresolved']}, {'schema', 'motion-progress'})

    def test_discovery_reads_legacy_motion_actions_with_explicit_capture_gaps(self):
        from karel2py.input_contract import attach, extract

        main = self.module('MAIN', """
            MOVE AWAY 1, WHEN FALSE AND AT NODE[node_id] DO WRITE(EVAL(captured), unseen)
                WHEN TRUE DO WRITE(live)
            ENDMOVE
        """, 'VAR node_id,captured,unseen,live:INTEGER')
        source = main.read_text(encoding='utf-8')
        plan = extract(source)
        for clause in plan['body'][0]['body']:
            for key in ('trigger', 'captures', 'selectors'):
                del clause[key]
        lines = [line.partition(' = ')[0]+' = None' if line.startswith(
                 ('    input_analysis = ', '    input_analysis_sha256 = ')) else line for line in source.splitlines()]
        main.write_bytes(attach('\n'.join(lines)+'\n', plan).encode())
        self.create(main)
        report = discover_project_document(self.document)
        self.assertEqual([row['path'] for row in report['inputs']], ['LIVE'])
        self.assertEqual({row['code'] for row in report['unresolved']},
                         {'condition-capture', 'motion-selector', 'motion-progress'})

    def test_discovery_keeps_caller_root_schema_for_reference_reads_in_linked_branches(self):
        main = self.module('MAIN', 'update(values[2]) WRITE(values[2])', 'VAR values:ARRAY[2] OF INTEGER',
                           'ROUTINE update(x:INTEGER) FROM LIB')
        lib = self.module('LIB', declarations='VAR flag:BOOLEAN',
                          routines='ROUTINE update(cell:INTEGER) BEGIN IF flag THEN cell=cell+1 ENDIF END update')
        self.create(main, lib)
        report = discover_project_document(self.document)
        self.assertTrue(report['complete'])
        inputs = {(row['program'], row['path']): row for row in report['inputs']}
        self.assertEqual(set(inputs), {('MAIN', 'VALUES[2]'), ('LIB', 'FLAG')})
        value = inputs['MAIN', 'VALUES[2]']
        self.assertEqual(value['root_type'], ['ARRAY', 2, ['INTEGER']])
        self.assertEqual(value['selectors'], [('index', 2)])
        self.assertEqual({row['program'] for row in value['locations']}, {'MAIN', 'LIB'})

    def test_discovery_skips_unavailable_contract_and_refuses_a_changed_pin(self):
        main = self.module('MAIN', 'host(n) WRITE(s)', routines='ROUTINE host(x:INTEGER) FROM LIB')
        lib = self.module('LIB', routines='ROUTINE host(x:INTEGER) BEGIN x=1 END host')
        with lib.open('ab') as stream:
            stream.write(b'raise AssertionError("discovery executed a module")\n')
        self.create(main, lib)
        revision = self.document.read_bytes()
        report = discover_project_document(self.document)
        self.assertFalse(report['complete'])
        self.assertEqual([(row['code'], row['location']['program']) for row in report['unresolved']],
                         [('contract', 'LIB'), ('routine', 'MAIN')])
        self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                         [('N', 'conditional'), ('S', 'conditional')])
        self.assertEqual(self.document.read_bytes(), revision)
        with lib.open('ab') as stream:
            stream.write(b'# different module bytes\n')
        with self.assertRaisesRegex(ValueError, 'linked Python module changed'):
            discover_project_document(self.document)
        self.assertEqual(self.document.read_bytes(), revision)

    def test_discovery_distinguishes_same_named_routines_in_different_modules(self):
        main = self.module('MAIN', 'n=step()', routines=(
            'ROUTINE relay:INTEGER FROM LIB '
            'ROUTINE step:INTEGER BEGIN RETURN relay() END step'))
        lib = self.module('LIB', declarations='VAR offset:INTEGER', routines=(
            'ROUTINE step:INTEGER BEGIN RETURN offset END step '
            'ROUTINE relay:INTEGER BEGIN RETURN step() END relay'))
        self.create(main, lib)
        report = discover_project_document(self.document)
        self.assertTrue(report['complete'])
        self.assertEqual([(row['program'], row['path']) for row in report['inputs']], [('LIB', 'OFFSET')])
        self.assertEqual(report['inputs'][0]['locations'][0]['routine'], 'STEP')

    def test_incompatible_linked_interface_stays_unresolved(self):
        main = self.module('MAIN', 'host(n)', routines='ROUTINE host(x:INTEGER) FROM LIB')
        lib = self.module('LIB', routines='ROUTINE host(x:REAL) BEGIN WRITE(x) END host')
        self.create(main, lib)
        report = discover_project_document(self.document)
        self.assertEqual([row['code'] for row in report['unresolved']], ['routine'])
        self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                         [('MAIN', 'N', 'conditional')])

    def test_reviewed_modules_keep_the_selected_order_and_refuse_changed_bytes(self):
        main, lib = self.module('MAIN'), self.module('LIB')
        with lib.open('ab') as stream:
            stream.write(b'raise AssertionError("module executed during review")\n')
        reviewed = inspect_project_modules([main, lib])
        self.assertEqual([(pin.program, pin.path) for pin in reviewed],
                         [('MAIN', main.resolve()), ('LIB', lib.resolve())])
        self.assertEqual(reviewed[1].sha256, sha256(lib.read_bytes()).hexdigest())
        with lib.open('ab') as stream:
            stream.write(b'# changed while choosing entry\n')
        with self.assertRaisesRegex(ValueError, 'changed after review'):
            self.create(main, lib, expected_modules=reviewed)
        self.assertFalse(self.document.exists())

        reordered = inspect_project_modules([lib, main])
        saved = self.create(lib, main, expected_modules=reordered)
        self.assertEqual(saved['target']['program'], 'MAIN')
        self.assertEqual([row['program'] for row in saved['target']['modules']], ['LIB', 'MAIN'])
        self.assertIsNone(saved['results'])

    def test_all_pins_must_match_before_any_module_executes(self):
        main, lib = self.module('MAIN'), self.module('LIB')
        self.create(main, lib)
        first = runner.run_document(self.document)
        before = self.document.read_bytes()
        with lib.open('ab') as stream:
            stream.write(b'# changed\n')
        with patch('builtins.exec', side_effect=AssertionError('target executed after a stale pin')):
            with self.assertRaisesRegex(ValueError, 'linked Python module changed'):
                runner.run_document(self.document)
        self.assertEqual(self.document.read_bytes(), before)
        self.assertEqual(first['results']['status'], 'completed')

    def test_editor_preserves_pins_results_and_revision_on_context_changes(self):
        main = self.module('MAIN', 'WRITE(n,CR)', declarations='VAR n FROM LIB:INTEGER')
        lib = self.module('LIB')
        context = {'variables': [{'program': 'LIB', 'path': 'N', 'type': 'INTEGER', 'value': 3}]}
        self.create(lib, main, context=context)
        previous = runner.run_document(self.document)
        opened, revision = runner.read_document(self.document)
        self.assertEqual(opened, previous)
        context['variables'][0]['value'] = 5
        with patch('builtins.exec', side_effect=AssertionError('target executed while editing inputs')):
            saved, updated = runner.save_context(self.document, json.dumps(context), expected=revision)
        self.assertEqual(updated, self.document.read_bytes())
        self.assertEqual(saved['target'], previous['target'])
        self.assertEqual(saved['limits'], previous['limits'])
        self.assertEqual(saved['results'], previous['results'])
        self.assertEqual(saved['inputs']['context'], context)
        with self.assertRaisesRegex(ValueError, 'changed on disk'):
            runner.save_context(self.document, '{}', expected=revision)
        with self.assertRaisesRegex(ValueError, 'Invalid input context'):
            runner.save_context(self.document, '{"numeric":{"count":1,"values":{"1":true}}}', expected=updated)
        self.assertEqual(self.document.read_bytes(), updated)
        replayed = runner.run_document(self.document, expected=updated)
        self.assertEqual(replayed['results']['programs']['LIB']['values']['N'], 5)
        self.assertEqual(replayed['results']['text_output'].strip(), '5')

    def test_editor_opens_saved_results_with_missing_modules_and_blocks_unsafe_writes(self):
        main, lib = self.module('MAIN'), self.module('LIB')
        self.create(main, lib)
        finished = runner.run_document(self.document)
        with lib.open('ab') as stream:
            stream.write(b'# changed\n')
        _, revision = runner.read_document(self.document)
        with self.assertRaisesRegex(ValueError, 'linked Python module changed'):
            runner.save_context(self.document, '{}', expected=revision)
        self.assertEqual(self.document.read_bytes(), revision)
        lib.unlink()
        self.assertEqual(runner.read_document(self.document), (finished, revision))
        finished['results']['status'] = 'running'
        self.document.write_bytes(json.dumps(finished).encode())
        opened, revision = runner.read_document(self.document)
        self.assertEqual(opened['results']['status'], 'running')
        with self.assertRaisesRegex(ValueError, 'running or interrupted'):
            runner.save_context(self.document, '{}', expected=revision)
        self.assertEqual(self.document.read_bytes(), revision)

    def test_prepare_rejects_synchronous_duplicate_and_missing_entry(self):
        main, lib = self.module('MAIN', cooperative=False), self.module('LIB')
        with self.assertRaisesRegex(ValueError, 'cooperative generated modules'):
            self.create(main, lib)
        with self.assertRaisesRegex(ValueError, 'Duplicate linked program'):
            self.create(lib, lib)
        with self.assertRaisesRegex(ValueError, 'entry must be one'):
            self.create(lib)
        self.assertFalse(self.document.exists())

    def test_invalid_edited_context_fails_before_the_running_marker(self):
        main, lib = self.module('MAIN'), self.module('LIB')
        document = self.create(main, lib)
        document['inputs']['context'] = {'numeric': {'count': 1, 'values': {'1': True}}}
        before = json.dumps(document).encode()
        self.document.write_bytes(before)
        with patch('builtins.exec', side_effect=AssertionError('target executed with invalid context')):
            with self.assertRaisesRegex(ValueError, 'Invalid input context'):
                runner.run_document(self.document)
        self.assertEqual(self.document.read_bytes(), before)

    def test_child_task_runs_and_shares_the_captured_output(self):
        main = self.module('MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR EVENT[1] n=7 WRITE(n,CR)")
        child = self.module('CHILD', 'n=9 WRITE(n,CR) SIGNAL EVENT[1]')
        self.create(main, child)
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['programs']['MAIN']['values']['N'], 7)
        self.assertEqual(result['programs']['CHILD']['values']['N'], 9)
        self.assertEqual(result['text_output'].split(), ['9', '7'])

    def test_no_overwrite_and_revision_conflict_protect_saved_files(self):
        main, lib = self.module('MAIN'), self.module('LIB')
        with self.assertRaisesRegex(ValueError, 'protected'):
            create_project_document([main, lib], lib, entry='MAIN')
        self.create(main, lib)
        original = self.document.read_bytes()
        with self.assertRaises(FileExistsError):
            self.create(main, lib)
        edited = original + b'\n'
        self.document.write_bytes(edited)
        with self.assertRaisesRegex(ValueError, 'changed on disk'):
            runner.run_document(self.document, expected=original)
        self.assertEqual(self.document.read_bytes(), edited)

    def test_mismatched_routine_and_type_are_checked_before_entry_body(self):
        for declaration, interface, lib_decl, lib_body in (
            ('VAR n:INTEGER', 'ROUTINE f(x:INTEGER) FROM LIB', 'VAR n:INTEGER',
             'ROUTINE f(x:REAL) BEGIN END f'),
            ('TYPE item_t FROM LIB=INTEGER VAR n:item_t', '', 'TYPE item_t=REAL VAR n:item_t', ''),
        ):
            with self.subTest(declaration=declaration):
                main = self.module('MAIN', 'n=42', declaration, interface)
                lib = self.module('LIB', declarations=lib_decl, routines=lib_body)
                self.create(main, lib)
                result = runner.run_document(self.document)['results']
                self.assertEqual(result['status'], 'failed')
                self.assertIn('mismatch', result['error']['message'])
                if 'MAIN' in result['programs']:
                    self.assertEqual(result['programs']['MAIN']['values']['N'], MISSING)
                self.document.unlink()

    def test_pause_retains_disposition_and_cleans_up_suspended_counter(self):
        main = self.module('MAIN', 'n=0 FOR i=1 TO 3 DO n=n+1 PAUSE ENDFOR', 'VAR i,n:INTEGER')
        self.create(main)
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'paused')
        self.assertEqual(result['programs']['MAIN'], {'state': 'paused', 'values': {'I': MISSING, 'N': 1}})

    def test_periodic_wait_honors_cycle_budget_and_preserves_prior_writes(self):
        main = self.module('MAIN', 'n=9 WAIT FOR FALSE n=42')
        self.create(main, max_cycles=8)
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'failed')
        self.assertIn('cycle budget', result['error']['message'])
        self.assertIn(result['programs']['MAIN']['state'], ('running', 'waiting'))
        self.assertEqual(result['programs']['MAIN']['values']['N'], 9)

    def test_cancellation_after_output_retains_completed_effects(self):
        main = self.module('MAIN', 'n=17 WRITE(n,CR) DELAY 1000 n=42')
        self.create(main)
        cancel = Event()
        original = runner._RunOutput.write

        def write(output, text):
            original(output, text)
            cancel.set()

        with patch.object(runner._RunOutput, 'write', write):
            result = runner.run_document(self.document, cancel_event=cancel)['results']
        self.assertEqual(result['status'], 'cancelled')
        self.assertEqual(result['programs']['MAIN']['values']['N'], 17)
        self.assertIn('17', result['text_output'])

    def test_step_cycle_and_output_limits_are_saved_as_failed_results(self):
        for body, limits, message in (
            ('n=7 WHILE TRUE DO n=n+1 ENDWHILE', {'max_steps': 25}, 'step budget'),
            ('n=7 DELAY 1000 n=42', {'max_cycles': 5}, 'cycle budget'),
            ("n=7 WRITE('too many')", {'max_output_chars': 3}, 'output limit'),
        ):
            with self.subTest(limits=limits):
                main = self.module('MAIN', body)
                self.create(main, **limits)
                result = runner.run_document(self.document)['results']
                self.document.unlink()
                self.assertEqual(result['status'], 'failed')
                self.assertIn(message, result['error']['message'])
                self.assertGreaterEqual(result['programs']['MAIN']['values']['N'], 7)

    def test_cli_exports_checked_modules_and_runs_existing_linked_example(self):
        example = ROOT / 'examples' / 'for_start_capture_linked'
        exported = self.cli('karel2py.project', example, '--python-out', self.folder)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        modules = json.loads(exported.stdout)['modules']
        created = self.cli('karel2py.runner', 'create-project', self.document, modules['MAIN'], modules['LIB'], '--entry', 'MAIN')
        self.assertEqual(created.returncode, 0, created.stderr)
        before_discovery = self.document.read_bytes()
        report_path = self.folder / 'project.inputs.report.json'
        discovery = self.cli('karel2py.runner', 'discover-project', self.document, '--output', report_path)
        self.assertEqual(discovery.returncode, 0, discovery.stderr)
        self.assertEqual(json.loads(report_path.read_bytes())['target']['program'], 'MAIN')
        blocked_report = self.cli('karel2py.runner', 'discover-project', self.document, '--output', modules['LIB'])
        self.assertEqual(blocked_report.returncode, 2, blocked_report.stdout)
        self.assertIn('protected', blocked_report.stderr)
        self.assertEqual(self.document.read_bytes(), before_discovery)
        replay = self.cli('karel2py.runner', 'run', self.document)
        self.assertEqual(replay.returncode, 0, replay.stderr + replay.stdout)
        result = json.loads(self.document.read_bytes())['results']
        self.assertEqual(result['programs'], json.loads((example / 'expected.json').read_bytes()))
        before = Path(modules['MAIN']).read_bytes()
        blocked = self.cli('karel2py.project', example, '--python-out', self.folder)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertEqual(Path(modules['MAIN']).read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
