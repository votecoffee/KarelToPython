"""Saved-project QUEUE_TYPE handoffs across synchronized task pauses."""
from dataclasses import replace

from karel2py import input_discovery, runner
from karel2py.project_run import create_project_document
from tests import project_run_support


class SavedProjectQueueHandoffTests(project_run_support.ProjectRunFixture):
    def test_queue_join_keeps_identity_only_when_all_branches_share_the_snapshot(self):
        key = ('variable', 'MAIN', 'PUBLISHED', ())
        queue = input_discovery._TaskQueue(1, ((1, input_discovery.UNKNOWN),), 1)
        first = input_discovery._Flow(task_queues={key: queue})
        second = first.copy()
        self.assertIs(input_discovery._merge([first, second]).task_queues[key], queue)

        second.task_queues[key] = replace(queue)
        joined = input_discovery._merge([first, second]).task_queues[key]
        self.assertEqual(joined, queue)
        self.assertIsNot(joined, queue)

    def test_queue_output_requires_a_proven_entry_layout(self):
        analyzer = input_discovery._Analyzer({'program': 'MAIN'})
        key = ('variable', 'MAIN', 'PUBLISHED', ())
        origin = input_discovery._QueueBranchOrigin(key)
        snapshot = input_discovery._JoinedQueue(2, origin, generation=1, may_be_uninitialized=True)
        fields = []
        with self.assertRaises(input_discovery._TaskOrderUnknown):
            analyzer.collect_task_queue_fields([snapshot], fields, allow_editable=True)
        self.assertEqual(fields, [])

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
        doc = create_project_document([main, child, library], self.document, entry='MAIN', discover=True)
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

    def test_resumed_child_keeps_queue_payloads_until_the_captured_cell_is_replaced(self):
        types = 'TYPE bank_t=ARRAY[2] OF QUEUE_TYPE '
        for receiver, schema, replacement_target in (
            ('published', 'QUEUE_TYPE', ''),
            ('published[2]', 'bank_t', ''),
            ('published[2]', 'bank_t', 'published[1]'),
            ('published[2]', 'bank_t', 'published[2]'),
        ):
            replacing_source = replacement_target == receiver
            parent_write = f"SET_VAR(e,'','{replacement_target}',replacement,s) " if replacement_target else ''
            if replacing_source:
                parent_write += 'changed=TRUE '
            main = self.module(
                'MAIN', "changed=FALSE RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"GET_VAR(e,'','{receiver}',mirror,s) {parent_write}"
                        "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        "GET_VAR(e,'CHILD','observed',sample,s) CONT_TASK('CHILD',s)",
                types + f'VAR published:{schema} mirror,replacement:QUEUE_TYPE changed:BOOLEAN e,s,sample:INTEGER',
            )
            child = self.module(
                'CHILD', "INIT_QUEUE(spare) APPEND_QUEUE(77,spare,spare_buffer,key,s) "
                         "SET_VAR(e,'MAIN','replacement',spare,s) INIT_QUEUE(origin) "
                         f"SET_VAR(e,'MAIN','{receiver}',build(),s) PAUSE "
                         f"GET_VAR(e,'MAIN','{receiver}',copied,s) GET_QUEUE(copied,read_buffer,observed,key,s) "
                         "GET_VAR(e,'MAIN','changed',edited,s) IF edited THEN expected=77 ENDIF "
                         "IF (observed<>expected) OR (key<>1) THEN bad=unused ENDIF PAUSE",
                'VAR origin,spare,copied:QUEUE_TYPE first,edited:BOOLEAN '
                'origin_buffer,spare_buffer,read_buffer:ARRAY[1] OF INTEGER e,s,key,expected,observed,bad,unused:INTEGER',
                'ROUTINE build:QUEUE_TYPE BEGIN IF first THEN PAUSE expected=11 '
                'ELSE PAUSE expected=21 ENDIF APPEND_QUEUE(expected,origin,origin_buffer,key,s) RETURN origin END build',
            )
            for first, original in ((True, 11), (False, 21)):
                with self.subTest(receiver=receiver, replacement_target=replacement_target, first=first):
                    target = self.folder / f'queue-payload-{schema}-{replacement_target}-{first}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                    self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                    outcome = runner.run_document(target)['results']
                    self.assertEqual(outcome['status'], 'completed', outcome['error'])
                    values = outcome['programs']['MAIN']['values']
                    self.assertEqual(values['MIRROR']['entries'], [[1, original]])
                    self.assertEqual(values['SAMPLE'], 77 if replacing_source else original)
                    if replacement_target == 'published[1]':
                        self.assertEqual(values['PUBLISHED'][0]['entries'], [[1, 77]])

    def test_divergent_queue_layouts_allow_named_copies_and_resume_the_original_entries(self):
        types = 'TYPE bank_t=ARRAY[2] OF QUEUE_TYPE grid_t=ARRAY[2,2] OF QUEUE_TYPE '
        for receiver, schema, action in (
            ('published', 'QUEUE_TYPE', ''),
            ('published[2]', 'bank_t', ''),
            ('published[2]', 'bank_t', 'replace'),
            ('published[2]', 'bank_t', 'copy'),
            ('published[2]', 'bank_t', 'bank'),
            ('published[2,1]', 'grid_t', 'row'),
            ('published[2]', 'bank_t', 'consume_copy'),
            ('published[2,1]', 'grid_t', 'consume_row'),
            ('published[2]', 'bank_t', 'after_other_task'),
            ('published[2]', 'bank_t', 'other_writes_source'),
            ('published[2]', 'bank_t', 'other_writes_copy'),
        ):
            row_copy = action in ('row', 'consume_row')
            bank_copy = action == 'bank'
            copying = action not in ('', 'replace')
            mirror_type = 'ARRAY[2] OF QUEUE_TYPE' if row_copy else 'bank_t' if bank_copy else 'QUEUE_TYPE'
            duplicate_type = schema if row_copy or bank_copy else 'QUEUE_TYPE'
            if action == 'replace':
                parent_action = f"SET_VAR(e,'','{receiver}',replacement,s) changed=TRUE "
            elif copying:
                source = 'published[2]' if row_copy else 'published' if bank_copy else receiver
                destination = 'duplicate[1]' if row_copy else 'duplicate'
                code = 0 if mirror_type == 'QUEUE_TYPE' else 12311
                parent_action = (f"GET_VAR(e,'','{source}',mirror,g) SET_VAR(e,'','{destination}',mirror,t) "
                                 f"IF (g<>{code}) OR (t<>{code}) THEN bad=unused ENDIF ")
                if action == 'consume_row':
                    parent_action += f"SET_VAR(e,'','{receiver}',replacement,s) IF s<>0 THEN bad=unused ENDIF "
            else:
                parent_action = ''
            child_source = {'consume_copy': 'duplicate', 'consume_row': 'duplicate[1,1]',
                            'after_other_task': 'duplicate', 'other_writes_source': 'duplicate',
                            'other_writes_copy': 'duplicate'}.get(action, receiver)
            intervening_task = action in ('after_other_task', 'other_writes_source', 'other_writes_copy')
            if intervening_task:
                parent_action += "RUN_TASK('OTHER',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] "
            main = self.module(
                'MAIN', "changed=FALSE RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"ready=NOT UNINIT({receiver}) IF NOT ready THEN bad=unused ENDIF {parent_action}"
                        "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        "GET_VAR(e,'CHILD','observed',sample,s) GET_VAR(e,'CHILD','entry_id',key,s) "
                        "CONT_TASK('CHILD',s)",
                types + f'VAR published:{schema} mirror:{mirror_type} duplicate:{duplicate_type} '
                        'replacement:QUEUE_TYPE changed,ready:BOOLEAN e,s,g,t,sample,key,bad,unused:INTEGER',
            )
            child = self.module(
                'CHILD', "INIT_QUEUE(spare) APPEND_QUEUE(77,spare,spare_buffer,entry_id,s) "
                         "SET_VAR(e,'MAIN','replacement',spare,s) INIT_QUEUE(origin) "
                         f"SET_VAR(e,'MAIN','{receiver}',build(),s) PAUSE "
                         f"GET_VAR(e,'MAIN','{child_source}',copied,s) GET_QUEUE(copied,read_buffer,observed,entry_id,s) "
                         "GET_VAR(e,'MAIN','changed',edited,s) IF edited THEN expected=77 expected_id=1 ENDIF "
                         "IF (observed<>expected) OR (entry_id<>expected_id) THEN bad=unused ENDIF PAUSE",
                'VAR origin,spare,copied:QUEUE_TYPE first,edited:BOOLEAN '
                'origin_buffer,spare_buffer,read_buffer:ARRAY[2] OF INTEGER '
                'e,s,entry_id,expected,expected_id,observed,discard,bad,unused:INTEGER',
                'ROUTINE build:QUEUE_TYPE BEGIN IF first THEN PAUSE expected=11 '
                'ELSE PAUSE APPEND_QUEUE(99,origin,origin_buffer,entry_id,s) '
                'GET_QUEUE(origin,origin_buffer,discard,entry_id,s) expected=21 ENDIF '
                'APPEND_QUEUE(expected,origin,origin_buffer,expected_id,s) '
                'IF expected=21 THEN APPEND_QUEUE(31,origin,origin_buffer,entry_id,s) ENDIF RETURN origin END build',
            )
            modules = [main, child]
            if intervening_task:
                other_destination = {'other_writes_source': receiver, 'other_writes_copy': 'duplicate'}.get(action)
                other_body = ''
                if other_destination:
                    other_body = ("GET_VAR(e,'MAIN','replacement',spare,s) "
                                  f"SET_VAR(e,'MAIN','{other_destination}',spare,s) ")
                    if action == 'other_writes_copy':
                        other_body += "SET_VAR(e,'MAIN','changed',TRUE,s) "
                modules.append(self.module('OTHER', other_body + 'PAUSE', 'VAR spare:QUEUE_TYPE e,s:INTEGER'))
            for first, entries in ((True, [[1, 11]]), (False, [[2, 21], [3, 31]])):
                with self.subTest(receiver=receiver, action=action, first=first):
                    target = self.folder / f'queue-layout-{schema}-{action}-{first}.run.json'
                    doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [row['code'] for row in report['unresolved']]
                    if intervening_task:
                        self.assertEqual(set(codes), {'task-scheduling', 'task-wait', 'task-continuation'})
                        self.assertEqual((codes.count('task-scheduling'), codes.count('task-wait')), (2, 4))
                    else:
                        self.assertEqual(codes, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                    self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                    outcome = runner.run_document(target)['results']
                    self.assertEqual(outcome['status'], 'paused' if intervening_task else 'completed', outcome['error'])
                    if intervening_task:
                        self.assertEqual(outcome['programs']['OTHER']['state'], 'paused')
                    values = outcome['programs']['MAIN']['values']
                    self.assertTrue(values['READY'])
                    first_entry = [1, 77] if action in ('replace', 'other_writes_copy') else entries[0]
                    self.assertEqual([values['KEY'], values['SAMPLE']], first_entry)
                    if action == 'consume_row':
                        self.assertEqual(values['PUBLISHED'][1][0]['entries'], [[1, 77]])
                    if copying:
                        self.assertEqual((values['G'], values['T']), (code, code))
                        mirror, duplicate = values['MIRROR'], values['DUPLICATE']
                        if row_copy:
                            self.assertFalse(duplicate[1][0]['initialized'])
                            duplicate = duplicate[0]
                        if bank_copy or row_copy:
                            copied_index = 1 if bank_copy else 0
                            self.assertFalse(mirror[1 - copied_index]['initialized'])
                            self.assertFalse(duplicate[1 - copied_index]['initialized'])
                            mirror, duplicate = mirror[copied_index], duplicate[copied_index]
                        self.assertEqual(mirror['entries'], entries)
                        self.assertEqual(duplicate['entries'], [[1, 77]] if action == 'other_writes_copy' else entries)
                    if action == 'other_writes_source':
                        self.assertEqual(values['PUBLISHED'][1]['entries'], [[1, 77]])

    def test_caller_copies_queues_after_a_task_wait_inside_checked_scopes(self):
        launch = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) number=2 WAIT FOR PAUSE PROGRAM[number] "
        capture = "copied=echo((published)) "
        operation = launch + capture
        parked = "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
        echo = 'ROUTINE echo(value:QUEUE_TYPE):QUEUE_TYPE BEGIN RETURN value END echo '
        child = self.module(
            'CHILD', "INIT_QUEUE(origin) APPEND_QUEUE(21,origin,backing,key,s) "
                     "SET_VAR(e,'MAIN','published',origin,s) PAUSE "
                     "GET_VAR(e,'MAIN','copied',received,s) GET_QUEUE(received,reader,sample,key,s) PAUSE",
            'VAR origin,received:QUEUE_TYPE backing,reader:ARRAY[1] OF INTEGER e,key,s,sample:INTEGER',
        )
        library = self.module(
            'LIB', '',
            routines=echo + 'ROUTINE launch_and_copy(target:QUEUE_TYPE) VAR number,e,s:INTEGER current:QUEUE_TYPE '
                            f"BEGIN {launch}GET_VAR(e,'MAIN','published',current,s) "
                            "target=echo((current)) END launch_and_copy",
        )
        scopes = (
            ('if', f'IF TRUE THEN {operation}ELSE bad=unused ENDIF ', ''),
            ('select', f'SELECT 2 OF CASE(2): {operation}ELSE: bad=unused ENDSELECT ', ''),
            ('for', f'FOR counter=1 TO 1 DO {operation}ENDFOR ', ''),
            ('while', f'counter=0 WHILE counter<1 DO {operation}counter=counter+1 ENDWHILE ', ''),
            ('repeat', f'REPEAT {operation}UNTIL TRUE ', ''),
            ('routine', 'launch_and_copy ',
             f'ROUTINE launch_and_copy VAR number:INTEGER BEGIN {operation}END launch_and_copy'),
            ('linked', 'launch_and_copy(copied) ', 'ROUTINE launch_and_copy(target:QUEUE_TYPE) FROM LIB'),
            ('editable', f"IF choose THEN {parked}ELSE {parked}ENDIF "
                         "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] " + capture, ''),
        )
        for scope, body, routine in scopes:
            for choose in (False, True) if scope == 'editable' else (True,):
                with self.subTest(scope=scope, choose=choose):
                    main = self.module(
                        'MAIN', body + "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                                       "GET_VAR(e,'CHILD','sample',sample,s) "
                                       "IF sample<>21 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        'VAR published,copied:QUEUE_TYPE choose:BOOLEAN bad,unused,e,s,number,counter,sample:INTEGER',
                        echo + routine,
                    )
                    target = self.folder / f'caller-scope-{scope}-{choose}.run.json'
                    modules = [main, child, library] if scope == 'linked' else [main, child]
                    doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [row['code'] for row in report['unresolved']]
                    self.assertEqual(set(codes), {'task-scheduling', 'task-wait', 'task-continuation'})
                    self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'] if scope == 'editable' else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual(values['SAMPLE'], 21)
                    self.assertEqual(values['COPIED']['entries'], [[1, 21]])

    def test_caller_waits_in_an_enclosing_block_for_a_branch_task_request(self):
        child = self.module(
            'CHILD', "INIT_QUEUE(origin) APPEND_QUEUE(21,origin,backing,key,s) "
                     "SET_VAR(e,'MAIN','published',origin,s) PAUSE "
                     "GET_VAR(e,'MAIN','copied',received,s) GET_QUEUE(received,reader,sample,key,s) PAUSE",
            'VAR origin,received:QUEUE_TYPE backing,reader:ARRAY[1] OF INTEGER e,key,s,sample:INTEGER',
        )
        launch = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) first=2 "
        wait_and_copy = "number=first WAIT FOR PAUSE PROGRAM[number] copied=echo((published)) "
        echo = 'ROUTINE echo(value:QUEUE_TYPE):QUEUE_TYPE BEGIN RETURN value END echo '
        library = self.module(
            'LIB', '',
            routines=echo + 'ROUTINE launch_and_copy(target:QUEUE_TYPE) '
                            'VAR first,number,e,s:INTEGER current:QUEUE_TYPE '
                            f"BEGIN IF TRUE THEN {launch}ENDIF number=first WAIT FOR PAUSE PROGRAM[number] "
                            "GET_VAR(e,'MAIN','published',current,s) target=echo((current)) END launch_and_copy",
        )
        cases = (
            ('if', f'IF TRUE THEN {launch}ELSE bad=unused ENDIF {wait_and_copy}', ''),
            ('select', f'SELECT 2 OF CASE(2): {launch}ELSE: bad=unused ENDSELECT {wait_and_copy}', ''),
            ('nested', f'IF TRUE THEN SELECT 2 OF CASE(2): {launch}ELSE: bad=unused ENDSELECT '
                       f'ELSE bad=unused ENDIF {wait_and_copy}', ''),
            ('inside-loop', f'FOR i=1 TO 1 DO IF TRUE THEN {launch}ENDIF {wait_and_copy}ENDFOR ', ''),
            ('routine', 'launch_and_copy number=2 ',
             f'ROUTINE launch_and_copy VAR first,number:INTEGER BEGIN IF TRUE THEN {launch}ENDIF '
             f'{wait_and_copy}END launch_and_copy'),
            ('linked', 'launch_and_copy(copied) number=2 ', 'ROUTINE launch_and_copy(target:QUEUE_TYPE) FROM LIB'),
        )
        for scope, body, routine in cases:
            with self.subTest(scope=scope):
                main = self.module(
                    'MAIN', body + "IF TRUE THEN CONTINUE PROGRAM[number] ELSE bad=unused ENDIF "
                                   "WAIT FOR PAUSE PROGRAM[number] GET_VAR(e,'CHILD','sample',sample,s) "
                                   "IF sample<>21 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'VAR published,copied:QUEUE_TYPE bad,unused,e,s,i,first,number,sample:INTEGER',
                    echo + routine,
                )
                target = self.folder / f'enclosing-wait-{scope}.run.json'
                modules = [main, child, library] if scope == 'linked' else [main, child]
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['SAMPLE'], 21)
                self.assertEqual(values['COPIED']['entries'], [[1, 21]])

    def test_enclosing_pause_wait_still_requires_proven_task_order(self):
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','mailbox',sent,s) PAUSE",
            'VAR e,s,sent:INTEGER',
        )
        launch = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)"
        cases = (
            ('editable', f'IF choose THEN {launch} ENDIF ', '', 2),
            ('loop', f'FOR i=1 TO 2 DO {launch} ENDFOR ', '', 2),
            ('routine-effect', 'launch_child ', f'ROUTINE launch_child BEGIN {launch} DELAY 1 END launch_child', 2),
            ('shared-write', f'IF TRUE THEN {launch} ENDIF mailbox=9 ', '', 2),
            ('shared-read', f'IF TRUE THEN {launch} ENDIF snapshot=mailbox ', '', 2),
            ('wrong-number', f'IF TRUE THEN {launch} ENDIF ', '', 1),
        )
        for label, body, routines, number in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f"mailbox=7 {body}WAIT FOR PAUSE PROGRAM[{number}] "
                            "GET_VAR(e,'CHILD','sent',sample,s)",
                    'VAR choose:BOOLEAN i,e,s,mailbox,sample,snapshot:INTEGER',
                    routines,
                )
                target = self.folder / f'enclosing-wait-unresolved-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                self.assertFalse(any(row['message'] == 'The child pause depends on scheduler admission'
                                     for row in report['unresolved']))

    def test_common_wait_observes_a_parked_entry_before_queue_copy(self):
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','mailbox',payload,s) INIT_QUEUE(origin) "
                     "APPEND_QUEUE(payload,origin,backing,key,s) SET_VAR(e,'MAIN','published',origin,s) PAUSE",
            'VAR origin:QUEUE_TYPE backing:ARRAY[1] OF INTEGER e,s,key,payload:INTEGER',
        )
        launch = "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) "
        library = self.module('LIB', routines=f'ROUTINE park_child VAR s:INTEGER BEGIN {launch}END park_child')
        cases = (
            ('if', f"IF choose THEN {launch}ELSE {launch}ENDIF ", ''),
            ('select', f"SELECT TRUE OF CASE(choose): {launch}ELSE: {launch}ENDSELECT ", ''),
            ('routine', 'park_child ', f'ROUTINE park_child BEGIN {launch}END park_child'),
            ('linked', 'park_child ', 'ROUTINE park_child FROM LIB'),
            ('function', 'target=park_child() ',
             f'ROUTINE park_child:INTEGER BEGIN {launch}mailbox=21 RETURN 2 END park_child'),
        )
        for label, body, routines in cases:
            preparation = '' if label == 'function' else 'mailbox=21 target=2 '
            main = self.module(
                'MAIN', body + preparation + "WAIT FOR PAUSE PROGRAM[target] WAIT FOR PAUSE PROGRAM[target] "
                               "parked=UNINIT(published) CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[target] "
                               "copied=published IF NOT parked THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                'VAR choose,parked:BOOLEAN published,copied:QUEUE_TYPE e,s,mailbox,target,bad,unused:INTEGER',
                routines,
            )
            editable = label in ('if', 'select')
            for choose in (False, True) if editable else (True,):
                with self.subTest(label=label, choose=choose):
                    target = self.folder / f'common-parked-wait-{label}-{choose}.run.json'
                    modules = [main, child, library] if label == 'linked' else [main, child]
                    doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [row['code'] for row in report['unresolved']]
                    self.assertEqual(set(codes), {'task-scheduling', 'task-wait', 'task-continuation'})
                    self.assertEqual(codes.count('task-wait'), 3)
                    self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'] if editable else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertTrue(values['PARKED'])
                    self.assertEqual(values['COPIED']['entries'], [[1, 21]])

    def test_common_wait_keeps_a_plain_scalar_child_dormant(self):
        launch = "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) "
        child = self.module('CHILD', 'WRITE(dormant)', 'VAR dormant:INTEGER')
        for delay in ('', 'DELAY 1 '):
            with self.subTest(delay=delay):
                main = self.module(
                    'MAIN', f"IF choose THEN {launch}ELSE {launch}ENDIF {delay}WAIT FOR PAUSE PROGRAM[2] reached=TRUE",
                    'VAR choose,reached:BOOLEAN s:INTEGER',
                )
                target = self.folder / ('parked-with-delay.run.json' if delay else 'parked.run.json')
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] * 2 + ['task-wait'] * (2 if delay else 1))
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'paused', result['error'])
                self.assertTrue(result['programs']['MAIN']['values']['REACHED'])
                self.assertEqual(result['programs']['CHILD']['values']['DORMANT'], {'uninitialized': True})

    def test_common_wait_requires_a_proven_entry_checkpoint(self):
        launch = "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) "
        main = self.module(
            'MAIN', f"IF choose THEN {launch}ELSE {launch}ENDIF WAIT FOR PAUSE PROGRAM[2] reached=TRUE",
            'VAR choose,reached:BOOLEAN s:INTEGER',
        )
        child = self.module('CHILD', 'start:: WRITE(dormant) GOTO done done::', 'VAR dormant:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual({row['path'] for row in report['inputs']}, {'CHOOSE', 'DORMANT'})
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_common_wait_requires_the_same_task_to_be_parked_on_every_path(self):
        child = self.module('CHILD', 'WRITE(dormant)', 'VAR dormant:INTEGER')
        other = self.module('OTHER', 'WRITE(dormant)', 'VAR dormant:INTEGER')
        launch = "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) "
        for label, alternative in (('missing', ''), ('other', "ELSE RUN_TASK('OTHER',0,TRUE,FALSE,0,s) ")):
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f"IF choose THEN {launch}{alternative}ENDIF WAIT FOR PAUSE PROGRAM[2] reached=TRUE",
                    'VAR choose,reached:BOOLEAN s:INTEGER',
                )
                target = self.folder / f'unresolved-parked-wait-{label}.run.json'
                doc = create_project_document([main, child, other], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_repeat_wait_preserves_the_in_body_file_and_queue_handoff(self):
        child = self.module(
            'CHILD', "OPEN FILE stream('RB','payload') INIT_QUEUE(outbox) "
                     "IF first THEN READ stream(initial) PAUSE ELSE READ stream(initial) "
                     "READ stream(initial) PAUSE ENDIF READ stream(sample) "
                     "remaining=BYTES_LEFT(stream) IF first THEN IF remaining<>4 THEN bad=unused ENDIF "
                     "ELSE IF remaining<>0 THEN bad=unused ENDIF ENDIF "
                     "APPEND_QUEUE(sample,outbox,backing,key,s) SET_VAR(e,'MAIN','published',outbox,s) "
                     "CLOSE FILE stream PAUSE",
            'VAR stream:FILE outbox:QUEUE_TYPE first:BOOLEAN backing:ARRAY[1] OF INTEGER '
            'e,s,key,initial,sample,remaining,bad,unused:INTEGER',
        )
        other = self.module('OTHER', 'n=99 PAUSE')
        for another_task in (False, True):
            intervening = ("RUN_TASK('OTHER',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] "
                           if another_task else '')
            main = self.module(
                'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        "IF recheck THEN WAIT FOR PAUSE PROGRAM[2] ELSE WAIT FOR PAUSE PROGRAM[2] ENDIF "
                        "untouched=UNINIT(published) CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"{intervening}WAIT FOR PAUSE PROGRAM[2] copied=published "
                        "IF NOT untouched OR UNINIT(copied) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                'VAR published,copied:QUEUE_TYPE recheck,untouched:BOOLEAN s,bad,unused:INTEGER',
            )
            for first in (False, True):
                with self.subTest(another_task=another_task, first=first):
                    target = self.folder / f'repeat-pause-{another_task}-{first}.run.json'
                    modules = [main, child, other] if another_task else [main, child]
                    doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                        'files': {'payload': {'hex': '130000002900000049000000'}},
                        'variables': [
                            dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first),
                            dict(program='MAIN', path='RECHECK', type='BOOLEAN', value=first),
                        ],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [row['code'] for row in report['unresolved']]
                    self.assertEqual(set(codes), {'task-scheduling', 'task-wait', 'task-continuation'})
                    self.assertEqual(codes.count('task-wait'), 6 if another_task else 5)
                    self.assertEqual({row['path'] for row in report['inputs']}, {'FIRST', 'RECHECK'})
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'paused' if another_task else 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertTrue(values['UNTOUCHED'])
                    self.assertEqual(values['COPIED']['entries'], [[1, 41 if first else 73]])

    def test_repeat_wait_accepts_finite_task_choices_when_each_task_is_paused(self):
        left = self.module('LEFT', 'n=11 PAUSE n=12')
        right = self.module('RIGHT', 'n=21')
        for right_parked in (False, True):
            park = "RUN_TASK('RIGHT',0,TRUE,FALSE,0,s) " if right_parked else ''
            for choose in (False, True) if right_parked else (True,):
                with self.subTest(right_parked=right_parked, choose=choose):
                    main = self.module(
                        'MAIN', "RUN_TASK('LEFT',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                                f"{park}IF choose THEN target=2 ELSE target=3 ENDIF "
                                "WAIT FOR PAUSE PROGRAM[target] CONT_TASK('LEFT',s)",
                        'VAR target,s:INTEGER choose:BOOLEAN',
                    )
                    target = self.folder / f'pause-targets-{right_parked}-{choose}.run.json'
                    doc = create_project_document([main, left, right], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [row['code'] for row in report['unresolved']]
                    if not right_parked:
                        self.assertIn('condition-source', codes)
                        continue
                    self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-scheduling',
                                             'task-wait', 'task-continuation'])
                    self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'paused', result['error'])
                    self.assertEqual(result['programs']['LEFT']['values']['N'], 12)
                    self.assertEqual(result['programs']['RIGHT']['state'], 'paused')
                    self.assertEqual(result['programs']['RIGHT']['values']['N'], {'uninitialized': True})

    def test_repeat_wait_checks_bounded_computed_task_targets(self):
        left = self.module('LEFT', 'n=11 PAUSE n=12')
        right = self.module('RIGHT', 'n=21')
        routine = ('ROUTINE get_target(slot_arg:INTEGER):INTEGER VAR selected:INTEGER '
                   'BEGIN selected=slot_arg+1 RETURN selected END get_target')
        library = self.module('LIB', '', routines=routine)
        effect = ('ROUTINE get_target(slot_arg:INTEGER):INTEGER BEGIN evaluations=evaluations+1 '
                  'RETURN slot_arg+1 END get_target')
        cases = (
            ('arithmetic', 'slot+1', '', True, 2),
            ('array', 'targets[slot]', '', True, 2),
            ('routine', 'get_target(slot)', routine, True, 2),
            ('linked', 'get_target(slot)', 'ROUTINE get_target(slot_arg:INTEGER):INTEGER FROM LIB', True, 2),
            ('missing-target', 'slot+1', '', False, 2),
            ('out-of-bounds', 'targets[slot]', '', True, 3),
            ('effectful-routine', 'get_target(slot)', effect, True, 2),
        )
        for label, expression, routines, park_right, upper in cases:
            checked = label in ('arithmetic', 'array', 'routine', 'linked')
            park = "RUN_TASK('RIGHT',0,TRUE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] " if park_right else ''
            main = self.module(
                'MAIN', "RUN_TASK('LEFT',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        f"{park}targets[1]=2 targets[2]=3 evaluations=0 "
                        f"IF choose THEN slot=1 ELSE slot={upper} ENDIF "
                        f"WAIT FOR PAUSE PROGRAM[{expression}] CONT_TASK('LEFT',s)",
                'VAR targets:ARRAY[2] OF INTEGER slot,s,evaluations:INTEGER choose:BOOLEAN',
                routines,
            )
            for choose in (False, True) if checked else (True,):
                with self.subTest(label=label, choose=choose):
                    target = self.folder / f'computed-pause-{label}-{choose}.run.json'
                    modules = [main, left, right, library] if label == 'linked' else [main, left, right]
                    doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [row['code'] for row in report['unresolved']]
                    if not checked:
                        self.assertIn('condition-source', codes)
                        continue
                    self.assertEqual(codes, ['task-scheduling', 'task-wait'] * 2 + ['task-wait', 'task-continuation'])
                    self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'paused', result['error'])
                    self.assertEqual(result['programs']['LEFT']['values']['N'], 12)
                    self.assertEqual(result['programs']['RIGHT']['state'], 'paused')
                    self.assertEqual(result['programs']['RIGHT']['values']['N'], {'uninitialized': True})

    def test_initial_pause_wait_cannot_use_a_selector_the_running_child_can_change(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','target',1,s) PAUSE", 'VAR e,s:INTEGER')
        for paused in (False, True):
            with self.subTest(paused=paused):
                flag = 'TRUE' if paused else 'FALSE'
                continuation = "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)" if paused else ''
                main = self.module(
                    'MAIN', f"target=2 RUN_TASK('CHILD',0,{flag},FALSE,0,s) WAIT FOR PAUSE PROGRAM[target] {continuation}",
                    'VAR target,s:INTEGER',
                )
                target = self.folder / f'shared-pause-target-{paused}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                codes = [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']]
                if not paused:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['TARGET'], 1)

    def test_initial_pause_wait_accepts_a_stable_computed_task_number(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','targets[1]',1,s) SET_VAR(e,'MAIN','published',21,s) "
                     "PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        routine = 'ROUTINE get_target(slot_arg:INTEGER):INTEGER BEGIN RETURN slot_arg+1 END get_target'
        library = self.module('LIB', '', routines=routine)
        cases = (
            ('assignment', '', 'slot=1 ', 'slot+1', ''),
            ('private-array-cell', 'targets[2]=2 ', 'slot=2 ', 'targets[slot]', ''),
            ('routine', 'slot=1 ', '', 'get_target(slot)', routine),
            ('linked', 'slot=1 ', '', 'get_target(slot)', 'ROUTINE get_target(slot_arg:INTEGER):INTEGER FROM LIB'),
            ('finite-index', 'bank[2,1]=2 bank[2,2]=2 IF choose THEN slot=1 ELSE slot=2 ENDIF ',
             '', 'bank[2,slot]', ''),
        )
        for label, setup, preparation, expression, routines in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f"{setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) {preparation} "
                            f"WAIT FOR PAUSE PROGRAM[{expression}] before=published "
                            f"CONTINUE PROGRAM[{expression}] WAIT FOR PAUSE PROGRAM[{expression}] after=published "
                            "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'VAR targets:ARRAY[2] OF INTEGER bank:ARRAY[2,2] OF INTEGER '
                    'published,slot,s,before,after,bad,unused:INTEGER choose:BOOLEAN',
                    routines,
                )
                target = self.folder / f'initial-computed-{label}.run.json'
                modules = [main, child, library] if label == 'linked' else [main, child]
                doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                    'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)],
                })
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'] if label == 'finite-index' else [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER']), (21, 42))

    def test_initial_computed_wait_rejects_mutable_or_ambiguous_targets(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','targets[1]',1,s) SET_VAR(e,'MAIN','index_no',2,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('mutable-cell', 'targets[1]=2 ', 'targets[1]'),
            ('mutable-index', 'bank[1]=2 bank[2]=3 index_no=1 ', 'bank[index_no]'),
            ('request-status', 's=2 ', 'ABS(s)'),
            ('different-targets', 'bank[1]=2 bank[2]=3 IF choose THEN slot=1 ELSE slot=2 ENDIF ', 'bank[slot]'),
        )
        for label, setup, expression in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f"{setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[{expression}]",
                    'VAR targets,bank:ARRAY[2] OF INTEGER index_no,slot,s:INTEGER choose:BOOLEAN',
                )
                target = self.folder / f'unproved-initial-computed-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_task_handoff_previews_and_replays_checked_computed_assignments(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                     "SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        routine = 'ROUTINE task_id(slot_arg:INTEGER):INTEGER BEGIN RETURN slot_arg+1 END task_id'
        library = self.module('LIB', '', routines=routine)
        cases = (
            ('arithmetic', 'slot=1 ', 'number=slot+1 ', ''),
            ('array', 'slots[1]=2 slot=1 ', 'number=slots[slot] ', ''),
            ('routine', 'slot=1 ', 'number=task_id(slot) ', routine),
            ('linked', 'slot=1 ', 'number=task_id(slot) ', 'ROUTINE task_id(slot_arg:INTEGER):INTEGER FROM LIB'),
            ('correlated', 'IF choose THEN slot=1 ELSE slot=2 ENDIF ',
             'offset=slot+3 number=offset-slot-1 ', ''),
        )
        for label, setup, assignments, routines in cases:
            for choose in (False, True) if label == 'correlated' else (False,):
                with self.subTest(label=label, choose=choose):
                    main = self.module(
                        'MAIN', f"{setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) {assignments}"
                                f"WAIT FOR PAUSE PROGRAM[number] before=published CONT_TASK('CHILD',s) "
                                f"{assignments}WAIT FOR PAUSE PROGRAM[number] after=published "
                                "IF (before<>21) OR (after<>42) OR (number<>2) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        'VAR slots:ARRAY[1] OF INTEGER slot,offset,number,published,s,before,after,bad,unused:INTEGER '
                        'choose:BOOLEAN',
                        routines,
                    )
                    target = self.folder / f'handoff-assignments-{label}-{choose}.run.json'
                    modules = [main, child, library] if label == 'linked' else [main, child]
                    doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'] if label == 'correlated' else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER'], values['NUMBER']), (21, 42, 2))
                    if label == 'correlated':
                        self.assertEqual(values['OFFSET'], 4 if choose else 5)

    def test_task_handoff_keeps_unsafe_intervening_computed_assignments_unresolved(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','shared_no',4,s) PAUSE", 'VAR e,s:INTEGER')
        effect = 'ROUTINE task_id:INTEGER BEGIN calls=calls+1 RETURN 2 END task_id'
        cases = (
            ('shared-source', 'number=shared_no+1 ', ''),
            ('shared-destination', 'shared_no=1+1 number=2 ', ''),
            ('effectful-call', 'number=task_id() ', effect),
            ('zero-divisor', 'number=2 DIV divisor ', ''),
            ('request-status', 'number=ABS(s) ', ''),
        )
        for label, assignments, routines in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "shared_no=1 calls=0 divisor=0 s=2 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f"{assignments}WAIT FOR PAUSE PROGRAM[number]",
                    'VAR shared_no,calls,divisor,number,s:INTEGER',
                    routines,
                )
                target = self.folder / f'unsafe-handoff-assignments-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_task_handoffs_use_private_array_cells_and_record_fields(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','box.marker',7,s) SET_VAR(e,'MAIN','boxes[1].marker',8,s) "
                     "SET_VAR(e,'MAIN','slots[1]',11,s) SET_VAR(e,'MAIN','published',21,s) PAUSE "
                     "SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        schema = ('TYPE box_t=STRUCTURE task_no:INTEGER marker:INTEGER ENDSTRUCTURE '
                  'VAR box:box_t boxes:ARRAY[2] OF box_t slots:ARRAY[2] OF INTEGER '
                  'slot,published,before,after,bad,unused,s:INTEGER choose:BOOLEAN')
        cases = (
            ('array', '', 'slots[2]=2 ', 'slots[2]'),
            ('computed-subscript', 'slot=1 ', 'slots[slot+1]=2 ', 'slots[2]'),
            ('field', '', 'box.task_no=1+1 ', 'box.task_no'),
            ('indexed-field', 'IF choose THEN slot=1 ELSE slot=2 ENDIF ',
             'boxes[slot].task_no=slot-slot+2 ', 'boxes[slot].task_no'),
        )
        for label, setup, assignment, selector in cases:
            for choose in (False, True) if label == 'indexed-field' else (False,):
                with self.subTest(label=label, choose=choose):
                    main = self.module(
                        'MAIN', f"box.marker=0 boxes[1].marker=0 slots[1]=0 {setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                f"{assignment}WAIT FOR PAUSE PROGRAM[{selector}] before=published "
                                f"CONT_TASK('CHILD',s) {assignment}WAIT FOR PAUSE PROGRAM[{selector}] "
                                "after=published IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        schema,
                    )
                    target = self.folder / f'private-destination-{label}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'] if label == 'indexed-field' else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER']), (21, 42))
                    self.assertEqual(values['BOX']['MARKER'], 7)
                    self.assertEqual(values['BOXES'][0]['MARKER'], 8)
                    self.assertEqual(values['SLOTS'][0], 11)
                    if label in ('array', 'computed-subscript'):
                        self.assertEqual(values['SLOTS'][1], 2)
                    elif label == 'field':
                        self.assertEqual(values['BOX']['TASK_NO'], 2)
                    else:
                        self.assertEqual(values['BOXES'][0 if choose else 1]['TASK_NO'], 2)

    def test_task_handoffs_leave_unsafe_array_destinations_unresolved(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','slots[1]',1,s) SET_VAR(e,'MAIN','slot',2,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        effect = 'ROUTINE target_slot:INTEGER BEGIN calls=calls+1 RETURN 1 END target_slot'
        cases = (
            ('shared-cell', 'slots[1]=2 ', '2', ''),
            ('shared-subscript', 'private_slots[slot]=2 ', '2', ''),
            ('out-of-bounds', 'private_slots[3]=2 ', '2', ''),
            ('effectful-subscript', 'private_slots[target_slot()]=2 ', 'private_slots[1]', effect),
        )
        for label, assignment, selector, routines in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "slots[1]=7 slot=1 calls=0 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f"{assignment}WAIT FOR PAUSE PROGRAM[{selector}]",
                    'VAR slots,private_slots:ARRAY[2] OF INTEGER slot,calls,s:INTEGER',
                    routines,
                )
                target = self.folder / f'unsafe-destination-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                codes = [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']]
                self.assertIn('condition-source', codes)

    def test_task_handoffs_follow_private_branches_before_the_wait(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('if', '', 'IF choose THEN offset=1 ELSE offset=2 ENDIF number=offset-offset+2 '),
            ('select', '', 'SELECT TRUE OF CASE(choose): number=1+1 ELSE: number=2 ENDSELECT '),
            ('nested', '', 'IF choose THEN slot=1 ELSE slot=2 ENDIF '
             'SELECT slot OF CASE(1): IF choose THEN row[1]=2 ELSE row[1]=3 ENDIF '
             'CASE(2): row[2]=2 ENDSELECT number=row[slot] '),
            ('unreached-action', '', 'IF TRUE THEN number=2 ELSE DELAY 1 ENDIF '),
        )
        for label, setup, preparation in cases:
            for choose in (False, True) if label != 'unreached-action' else (False,):
                with self.subTest(label=label, choose=choose):
                    main = self.module(
                        'MAIN', f"{setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                f"{preparation}WAIT FOR PAUSE PROGRAM[number] before=published "
                                f"CONT_TASK('CHILD',s) {preparation}WAIT FOR PAUSE PROGRAM[number] after=published "
                                "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        'VAR row:ARRAY[2] OF INTEGER choose:BOOLEAN '
                        'offset,slot,number,published,before,after,bad,unused,s:INTEGER',
                    )
                    target = self.folder / f'branch-handoff-{label}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([item['code'] for item in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([item['path'] for item in report['inputs']],
                                     [] if label == 'unreached-action' else ['CHOOSE'])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER'], values['NUMBER']), (21, 42, 2))

    def test_task_handoffs_leave_unproved_preparation_branches_unresolved(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','shared_choice',4,s) PAUSE", 'VAR e,s:INTEGER',
        )
        cases = (
            ('shared-guard', 'IF shared_choice=1 THEN number=2 ELSE number=3 ENDIF '),
            ('later-shared-case', 'SELECT 1 OF CASE(1): number=2 CASE(shared_choice): number=3 ELSE: number=2 ENDSELECT '),
            ('different-task', 'IF choose THEN number=2 ELSE number=3 ENDIF '),
            ('reached-action', 'IF choose THEN number=2 ELSE DELAY 1 ENDIF '),
        )
        for label, preparation in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "shared_choice=1 number=2 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f"{preparation}WAIT FOR PAUSE PROGRAM[number]",
                    'VAR choose:BOOLEAN shared_choice,number,s:INTEGER',
                )
                target = self.folder / f'unsafe-branch-handoff-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                codes = [item['code'] for item in doc['inputs']['template']['discovery']['unresolved']]
                self.assertIn('condition-source', codes)

    def test_task_handoffs_follow_bounded_private_loops_before_the_wait(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('for', 'total=0 FOR counter=2 TO counter+2 DO total=total+counter ENDFOR number=total-7 '),
            ('downward', 'number=-3 FOR counter=3 DOWNTO 2 DO number=number+counter ENDFOR '),
            ('zero-for', 'number=2 FOR counter=2 TO 1 DO DELAY 1 ENDFOR '),
            ('max-for', 'number=0 FOR counter=1 TO 32 DO number=number+1 ENDFOR number=number-30 '),
            ('while', 'number=0 WHILE number<2 DO number=number+1 ENDWHILE '),
            ('repeat', 'number=0 REPEAT number=number+1 UNTIL number=2 '),
            ('max-repeat', 'number=0 REPEAT number=number+1 UNTIL number=32 number=number-30 '),
            ('bounded-paths', 'IF choose THEN number=1 ELSE number=0 ENDIF '
                              'WHILE number<2 DO number=number+1 ENDWHILE '),
        )
        for label, preparation in cases:
            cleanup = ('cleared=UNINIT(counter) IF NOT cleared THEN bad=unused ENDIF '
                       if label in ('for', 'downward', 'zero-for', 'max-for') else 'cleared=TRUE ')
            for choose in (False, True) if label == 'bounded-paths' else (True,):
                with self.subTest(label=label, choose=choose):
                    main = self.module(
                        'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                f"{preparation}WAIT FOR PAUSE PROGRAM[number] before=published "
                                f"CONT_TASK('CHILD',s) {preparation}WAIT FOR PAUSE PROGRAM[number] after=published "
                                "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF "
                                f"{cleanup}CONT_TASK('CHILD',s)",
                        'VAR choose,cleared:BOOLEAN number,counter,total,published,before,after,bad,unused,s:INTEGER',
                    )
                    target = self.folder / f'loop-handoff-{label}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'] if label == 'bounded-paths' else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER'], values['NUMBER']), (21, 42, 2))
                    self.assertTrue(values['CLEARED'])

    def test_task_handoffs_leave_unsafe_preparation_loops_unresolved(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','shared_no',4,s) PAUSE", 'VAR e,s:INTEGER',
        )
        cases = (
            ('shared-counter', 'FOR shared_no=1 TO 1 DO number=2 ENDFOR '),
            ('shared-predicate', 'WHILE (shared_no=1) AND (counter<1) DO counter=counter+1 ENDWHILE '),
            ('loop-budget', 'FOR counter=1 TO 33 DO number=2 ENDFOR '),
            ('nonterminating', 'WHILE TRUE DO number=2 ENDWHILE '),
            ('reached-action', 'REPEAT DELAY 1 UNTIL TRUE '),
        )
        for label, preparation in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "shared_no=1 number=2 counter=0 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f"{preparation}WAIT FOR PAUSE PROGRAM[number]",
                    'VAR shared_no,counter,number,s:INTEGER',
                )
                target = self.folder / f'unsafe-handoff-loop-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                codes = [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']]
                self.assertIn('condition-source', codes)

    def test_task_handoffs_follow_private_member_for_counters(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','slots[2]',11,s) SET_VAR(e,'MAIN','box.marker',7,s) "
                     "SET_VAR(e,'MAIN','boxes[1,2].marker',8,s) SET_VAR(e,'MAIN','published',21,s) PAUSE "
                     "SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        schema = ('TYPE box_t=STRUCTURE tally:SHORT byte_ix:BYTE marker:INTEGER ENDSTRUCTURE '
                  'VAR box:box_t boxes:ARRAY[2,2] OF box_t slots:ARRAY[2] OF INTEGER '
                  'slot,active,number,published,before,after,bad,unused,s:INTEGER choose:BOOLEAN')
        cases = (
            ('array', 'slot=1 number=0 FOR slots[slot]=1 TO slots[slot]+1 DO '
                      'number=slots[1] slot=2 ENDFOR '),
            ('byte-field', 'number=0 FOR box.byte_ix=255 DOWNTO 254 DO number=number+1 ENDFOR '),
            ('indexed-short', 'IF choose THEN slot=1 ELSE slot=2 ENDIF active=slot number=0 '
                              'FOR boxes[pick(slot),2].tally=-32767 DOWNTO -32768 DO '
                              'IF boxes[active,2].tally=-32767 THEN number=1 ELSE number=number+1 ENDIF '
                              'slot=3-slot ENDFOR '),
            ('zero-iterations', 'number=2 FOR slots[1]=3 TO 1 DO number=unused ENDFOR '),
        )
        for label, preparation in cases:
            for choose in (False, True) if label == 'indexed-short' else (False,):
                with self.subTest(label=label, choose=choose):
                    main = self.module(
                        'MAIN', "slots[1]=5 slots[2]=0 box.byte_ix=17 box.marker=0 "
                                "boxes[1,2].tally=75 boxes[2,2].tally=76 boxes[1,2].marker=0 "
                                "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                f"{preparation}WAIT FOR PAUSE PROGRAM[number] before=published "
                                f"CONT_TASK('CHILD',s) {preparation}WAIT FOR PAUSE PROGRAM[number] "
                                "after=published IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        schema,
                        'ROUTINE pick(n:INTEGER):INTEGER BEGIN RETURN n END pick',
                    )
                    target = self.folder / f'member-counter-handoff-{label}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required')] if label == 'indexed-short' else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER'], values['NUMBER']), (21, 42, 2))
                    self.assertEqual(values['SLOTS'][1], 11)
                    self.assertEqual(values['BOX']['MARKER'], 7)
                    self.assertEqual(values['BOXES'][0][1]['MARKER'], 8)
                    if label in ('array', 'zero-iterations'):
                        self.assertEqual(values['SLOTS'][0], {'uninitialized': True})
                    elif label == 'byte-field':
                        self.assertEqual(values['BOX']['BYTE_IX'], {'unknown_byte': True})
                    else:
                        picked = 0 if choose else 1
                        self.assertEqual(values['BOXES'][picked][1]['TALLY'], {'uninitialized': True})
                        self.assertEqual(values['BOXES'][1 - picked][1]['TALLY'], 76 - int(not choose))

    def procedure_return_handoff(self, *, linked, request, actual='pending',
                                 preparation='number=pending+offset ', release=None, selector='number'):
        task_number = 3 if linked else 2
        if release is None:
            release = f'offset={task_number - 1} {request} out=offset '
        routine = f'ROUTINE release_child(out:INTEGER) VAR offset,st:INTEGER BEGIN {release} END release_child'
        wrapper = ('ROUTINE relay(out:INTEGER) VAR offset:INTEGER BEGIN '
                   'offset=7 release_child(out) out=out+offset-7 END relay')
        prefix = '' if 'RUN_TASK' in request else (
            f"RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[{task_number}] before=published "
        )
        call = f'relay({actual})'
        body = ("offset=1 pending=11 box.selected=11 " + prefix
                + f"{call} {preparation}WAIT FOR PAUSE PROGRAM[{selector}] after=published "
                + "IF after<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)")
        if linked:
            library = self.module('LIB', declarations='VAR n:INTEGER', routines=routine)
            routine = 'ROUTINE release_child(out:INTEGER) FROM LIB'
        main = self.module(
            'MAIN', body,
            'TYPE box_t=STRUCTURE selected:INTEGER ENDSTRUCTURE '
            'VAR box:box_t offset,pending,number,published,s,before,after,bad,unused,count:INTEGER choose:BOOLEAN',
            f'{routine} {wrapper}',
        )
        first = '' if 'RUN_TASK' in request else "SET_VAR(e,'MAIN','published',21,s) PAUSE "
        child = self.module(
            'CHILD', first + "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER',
        )
        return [main, library, child] if linked else [main, child]

    def test_task_handoff_waits_after_local_and_linked_procedure_returns(self):
        cases = (
            ('launch-local', False, "RUN_TASK('CHILD',0,FALSE,FALSE,0,st)", 'pending', 'number=pending+offset '),
            ('resume-local', False, "CONT_TASK('CHILD',st)", 'pending', 'number=pending+offset '),
            ('resume-return', False, "CONT_TASK('CHILD',st)", 'pending', 'number=pending+offset '),
            ('resume-direct', False, "CONT_TASK('CHILD',st)", 'pending', ''),
            ('resume-linked', True, 'CONTINUE PROGRAM[offset+1]', 'box.selected',
             'FOR count=1 TO 1 DO number=box.selected+offset ENDFOR '),
            ('resume-linked-captured', True, 'CONTINUE PROGRAM[offset+1]', 'box.selected',
             'number=box.selected+offset '),
            ('resume-linked-loop-exit', True, 'CONTINUE PROGRAM[offset+1]', 'box.selected',
             'number=box.selected+offset '),
            ('launch-linked', True, "RUN_TASK('CHILD',0,FALSE,FALSE,0,st)", 'box.selected',
             'IF choose THEN number=box.selected+offset ELSE number=2+offset ENDIF '),
        )
        for label, linked, request, actual, preparation in cases:
            for choose in (False, True) if label == 'launch-linked' else (False,):
                with self.subTest(label=label, choose=choose):
                    releases = {
                        'resume-return': f'offset=1 IF TRUE THEN {request} out=offset RETURN ENDIF published=0 ',
                        'resume-linked-loop-exit': f'offset=2 WHILE offset=2 DO {request} out=offset offset=3 ENDWHILE ',
                    }
                    release = releases.get(label)
                    selectors = {'resume-direct': '2', 'resume-linked-captured': 'EVAL(EVAL(number))'}
                    modules = self.procedure_return_handoff(
                        linked=linked, request=request, actual=actual, preparation=preparation,
                        release=release, selector=selectors.get(label, 'number'),
                    )
                    target = self.folder / f'caller-wait-{label}-{choose}.run.json'
                    doc = create_project_document(modules, target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    pairs = 2 if label.startswith('resume') else 1
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * pairs)
                    self.assertEqual([(row['program'], row['path'], row['certainty']) for row in report['inputs']],
                                     [('MAIN', 'CHOOSE', 'required')] if label == 'launch-linked' else [])
                    waits = [row['location'] for row in report['unresolved'] if row['code'] == 'task-wait']
                    self.assertEqual([(site['program'], site['routine']) for site in waits], [('MAIN', None)] * pairs)
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['OFFSET'], values['AFTER']), (1, 42))
                    if label != 'resume-direct':
                        self.assertEqual(values['NUMBER'], 3 if linked else 2)
                    if pairs == 2:
                        self.assertEqual(values['BEFORE'], 21)

    def test_task_handoff_keeps_unproved_procedure_return_waits_unresolved(self):
        request = "CONT_TASK('CHILD',st)"
        cases = (
            ('shared-read', True, 'number=published+offset ', None),
            ('callee-only-number', False, 'number=1 ', 'offset=2 ' + request + ' out=offset '),
            ('request-status', True, 'number=pending+offset ', 'offset=2 ' + request + ' out=st+offset '),
            ('shared-write', False, 'published=42 number=pending+offset ', None),
            ('loop-fallthrough', False, 'number=pending+offset ',
             "offset=1 FOR st=1 TO 2 DO CONT_TASK('CHILD',offset) out=1 ENDFOR "),
        )
        for label, linked, preparation, release in cases:
            with self.subTest(label=label):
                modules = self.procedure_return_handoff(
                    linked=linked, request=request, preparation=preparation, release=release,
                )
                target = self.folder / f'unproved-caller-wait-{label}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_follows_procedure_return_through_loop_cleanup(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        resume = "CONT_TASK('CHILD',s) wanted=2 RETURN "
        cases = (
            ('while', f'WHILE TRUE DO {resume}ENDWHILE ', ''),
            ('repeat', f'REPEAT {resume}UNTIL EVAL(unused)>0 ', ''),
            ('nested-counter', 'FOR outer=2 TO 3 DO FOR rows[slot].tally=250 TO 255 DO '
                               f'slot=2 {resume}ENDFOR ENDFOR ',
             'IF NOT UNINIT(outer) THEN bad=unused ENDIF '),
        )
        for label, loop, after in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "slot=1 outer=9 rows[1].tally=44 rows[2].tally=77 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            "WAIT FOR PAUSE PROGRAM[2] before=published release_child() "
                            f"WAIT FOR PAUSE PROGRAM[EVAL(wanted)] after=published {after}"
                            "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE tally:BYTE ENDSTRUCTURE '
                    'VAR rows:ARRAY[2] OF row_t outer:SHORT slot,wanted,published,before,after,bad,unused,s:INTEGER',
                    f'ROUTINE release_child BEGIN {loop}END release_child',
                )
                target = self.folder / f'loop-return-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER']), (21, 42))
                if label == 'nested-counter':
                    self.assertEqual(values['OUTER'], {'uninitialized': True})
                    self.assertEqual(values['ROWS'], [{'TALLY': {'unknown_byte': True}}, {'TALLY': 77}])

    def test_pause_wait_captures_function_result_before_loop_cleanup(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        for linked in (False, True):
            with self.subTest(linked=linked):
                task_number = 3 if linked else 2
                owner = 'LIB' if linked else 'MAIN'
                routine = ('ROUTINE resume_number:INTEGER VAR st:INTEGER BEGIN '
                           f"FOR counter={task_number} TO 5 DO CONT_TASK('CHILD',st) RETURN counter ENDFOR "
                           'RETURN 1 END resume_number')
                declarations = 'VAR published,before,after,s,bad,unused:INTEGER'
                if linked:
                    library = self.module('LIB', declarations='VAR counter:SHORT', routines=routine)
                    routine = 'ROUTINE resume_number:INTEGER FROM LIB'
                else:
                    declarations += ' counter:SHORT'
                main = self.module(
                    'MAIN', f"RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[{task_number}] before=published "
                            'WAIT FOR PAUSE PROGRAM[EVAL(resume_number())] after=published '
                            "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    declarations,
                    routine,
                )
                target = self.folder / f'loop-result-wait-{linked}.run.json'
                modules = [main, library, child] if linked else [main, child]
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER']), (21, 42))
                self.assertEqual(result['programs'][owner]['values']['COUNTER'], {'uninitialized': True})

    def test_pause_wait_follows_the_final_for_iteration(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('only-iteration', 'FOR counter=2 TO 2 DO {request} wanted=counter ENDFOR '),
            ('last-iteration', 'FOR counter=1 TO 2 DO IF counter=2 THEN {request} wanted=counter ENDIF ENDFOR '),
            ('nested-last', 'slot=1 FOR counter=1 TO 2 DO FOR cells[slot]=2 TO 2 DO '
                            'IF counter=2 THEN {request} wanted=cells[1] slot=2 ENDIF ENDFOR ENDFOR '),
        )
        for label, loop in cases:
            with self.subTest(label=label):
                launch = loop.format(request="RUN_TASK('CHILD',0,FALSE,FALSE,0,s)")
                resume = loop.format(request='RESUME PROGRAM[2]')
                main = self.module(
                    'MAIN', f'cells[2]=17 {launch}WAIT FOR PAUSE PROGRAM[EVAL(wanted)] before=published '
                            f'{resume}WAIT FOR PAUSE PROGRAM[EVAL(wanted)] after=published '
                            'IF (before<>21) OR (after<>42) OR NOT UNINIT(counter) THEN bad=unused ENDIF '
                            "CONT_TASK('CHILD',s)",
                    'VAR cells:ARRAY[2] OF SHORT counter:SHORT slot,wanted,published,before,after,bad,unused,s:INTEGER',
                )
                target = self.folder / f'final-iteration-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['COUNTER']),
                                 (21, 42, {'uninitialized': True}))
                self.assertEqual(values['CELLS'], [{'uninitialized': True}, 17])

    def test_parked_child_waits_after_shared_for_counter_cleanup(self):
        main = self.module(
            'MAIN', "FOR counter=2 TO 2 DO RUN_TASK('CHILD',0,TRUE,FALSE,0,s) ENDFOR "
                    "WAIT FOR PAUSE PROGRAM[EVAL(2)] cleared=UNINIT(counter) counter=9 "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "IF NOT cleared OR (published<>9) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR cleared:BOOLEAN counter,published,bad,unused,s:INTEGER',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','counter',sample,s) SET_VAR(e,'MAIN','published',sample,s) PAUSE",
            'VAR e,s,sample:INTEGER',
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['CLEARED'], values['PUBLISHED']), (True, 9))

    def test_pause_wait_follows_proven_while_and_repeat_exits(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','limit_no',7,s) SET_VAR(e,'MAIN','published',21,s) PAUSE "
                     "SET_VAR(e,'MAIN','limit_no',8,s) SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('while', 'step_no=0 WHILE step_no<2 DO step_no=step_no+1 '
                      'IF step_no=2 THEN {request} wanted=step_no ENDIF ENDWHILE '),
            ('repeat-first', 'step_no=0 REPEAT step_no=step_no+1 {request} '
                             'wanted=step_no+1 UNTIL wanted=EVAL(EVAL(step_no)+1) '),
            ('repeat-retained', 'step_no=0 limit_no=2 REPEAT step_no=step_no+1 '
                                'IF step_no=2 THEN limit_no=0 {request} wanted=step_no ENDIF '
                                'UNTIL step_no=EVAL(limit_no) '),
            ('nested-exits', 'step_no=0 WHILE step_no<1 DO REPEAT {request} '
                             'wanted=2 step_no=step_no+1 UNTIL step_no=1 ENDWHILE '),
            ('repeat-correlated', 'REPEAT {request} IF choose THEN step_no=1 goal_no=1 '
                                  'ELSE step_no=3 goal_no=3 ENDIF wanted=2 UNTIL step_no=EVAL(goal_no) '),
        )
        for label, loop in cases:
            choices = (False, True) if label == 'repeat-correlated' else (False,)
            for choose in choices:
                with self.subTest(label=label, choose=choose):
                    launch = loop.format(request="RUN_TASK('CHILD',0,FALSE,FALSE,0,s)")
                    resume = loop.format(request='CONTINUE PROGRAM[2]')
                    main = self.module(
                        'MAIN', f'{launch}WAIT FOR PAUSE PROGRAM[EVAL(wanted)] before=published '
                                f'{resume}WAIT FOR PAUSE PROGRAM[EVAL(wanted)] after=published '
                                "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        'VAR choose:BOOLEAN step_no,limit_no,goal_no,wanted,published,before,after,bad,unused,s:INTEGER',
                    )
                    target = self.folder / f'predicate-exit-wait-{label}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required')] if label == 'repeat-correlated' else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER'], values['WANTED']), (21, 42, 2))
                    self.assertEqual(values['LIMIT_NO'], 8)

    def test_parked_child_waits_after_shared_loop_predicate(self):
        main = self.module(
            'MAIN', "shared_no=2 step_no=0 WHILE (step_no=0) OR (shared_no<>2) DO "
                    "step_no=1 RUN_TASK('CHILD',0,TRUE,FALSE,0,s) ENDWHILE "
                    "WAIT FOR PAUSE PROGRAM[EVAL(2)] shared_no=9 "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "IF published<>9 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR shared_no,step_no,published,bad,unused,s:INTEGER',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','shared_no',sample,s) SET_VAR(e,'MAIN','published',sample,s) PAUSE",
            'VAR e,s,sample:INTEGER',
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], 9)

    def test_pause_wait_keeps_unproved_loop_predicate_exits_unresolved(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','shared_no',4,s) SET_VAR(e,'MAIN','shared_no',2,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        request = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)"
        cases = (
            ('while-continues', f'WHILE TRUE DO {request} ENDWHILE '),
            ('repeat-continues', f'REPEAT {request} UNTIL FALSE '),
            ('possible-continuation', f'REPEAT {request} UNTIL choose '),
            ('shared-test', f'WHILE (step_no=0) OR (shared_no<>2) DO step_no=1 {request} ENDWHILE '),
            ('eager-shared-sample', f'REPEAT {request} UNTIL TRUE OR EVAL(shared_no=2) '),
            ('eager-domain-error', f'REPEAT {request} UNTIL TRUE OR EVAL((1 DIV count)=1) '),
            ('effectful-test', f'REPEAT {request} UNTIL ready() '),
        )
        for label, loop in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f'count=0 step_no=0 shared_no=2 {loop}WAIT FOR PAUSE PROGRAM[2]',
                    'VAR choose:BOOLEAN count,step_no,shared_no,s:INTEGER',
                    'ROUTINE ready:BOOLEAN BEGIN count=count+1 RETURN TRUE END ready',
                )
                target = self.folder / f'unproved-predicate-exit-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_crosses_ordinary_using_scopes(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','rows[1].detail.marker',7,s) SET_VAR(e,'MAIN','published',21,s) PAUSE "
                     "SET_VAR(e,'MAIN','rows[1].detail.marker',8,s) SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('borrowed-row', 'USING rows[slot].detail DO {request} slot=2 tally=tally+1 '
                             'wanted=tally ENDUSING {wait} '),
            ('nested-outer-wait', 'USING rows[slot] DO USING detail DO {request} slot=2 wanted=tally '
                                  'ENDUSING wanted=wanted+bonus {wait} ENDUSING '),
            ('private-copy', 'USING snapshot((rows[slot].detail)) DO {request} slot=2 tally=tally+1 '
                             'wanted=tally ENDUSING {wait} '),
        )
        for label, body in cases:
            with self.subTest(label=label):
                initialize = 'slot=1 rows[1].detail.tally=1 rows[1].detail.marker=0 rows[2].detail.tally=17 rows[1].bonus=1 '
                wait = 'WAIT FOR PAUSE PROGRAM[EVAL(wanted)]'
                launch = body.format(request="RUN_TASK('CHILD',0,FALSE,FALSE,0,s)", wait=wait)
                resume = body.format(request='RESUME PROGRAM[2]', wait=wait)
                main = self.module(
                    'MAIN', f'{initialize}{launch}before=published {initialize}{resume}after=published '
                            "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE tally:INTEGER marker:INTEGER ENDSTRUCTURE '
                    'wrap_t=STRUCTURE detail:row_t bonus:INTEGER ENDSTRUCTURE '
                    'VAR rows:ARRAY[2] OF wrap_t slot,wanted,before,after,published,bad,unused,s:INTEGER',
                    'ROUTINE snapshot(value:row_t):row_t BEGIN RETURN value END snapshot',
                )
                target = self.folder / f'using-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['SLOT']), (21, 42, 2))
                first, second = values['ROWS']
                expected = 2 if label == 'borrowed-row' else 1
                self.assertEqual(first['DETAIL'], {'TALLY': expected, 'MARKER': 8})
                self.assertEqual(second['DETAIL']['TALLY'], 17)

    def test_pause_wait_preserves_outer_using_after_function_return(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        types = 'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE '
        for linked, sampled in ((False, False), (True, False), (True, True)):
            with self.subTest(linked=linked, sampled=sampled):
                number = 3 if linked else 2
                release = "CONT_TASK('CHILD',st) RETURN tally "
                if sampled:
                    release = f'FOR tally={number} TO {number} DO {release}ENDFOR '
                routine = ('ROUTINE release_child:INTEGER VAR source:row_t st:INTEGER BEGIN '
                           f'source.tally={number} USING source DO {release}ENDUSING RETURN 1 END release_child')
                if linked:
                    library = self.module('LIB', declarations=types + 'VAR n:INTEGER', routines=routine)
                    routine = 'ROUTINE release_child:INTEGER FROM LIB'
                wait = ('tally=1 WAIT FOR PAUSE PROGRAM[EVAL(release_child()+tally-1)] ' if sampled
                        else 'tally=release_child() WAIT FOR PAUSE PROGRAM[EVAL(tally)] ')
                main = self.module(
                    'MAIN', f"RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[{number}] before=published "
                            f'USING answer DO {wait}after=published ENDUSING '
                            "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    types + 'VAR answer:row_t before,after,published,bad,unused,s:INTEGER',
                    routine,
                )
                target = self.folder / f'using-return-wait-{linked}-{sampled}.run.json'
                modules = [main, library, child] if linked else [main, child]
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['ANSWER']['TALLY']),
                                 (21, 42, 1 if sampled else number))

    def test_pause_wait_follows_early_return_from_private_using(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        main = self.module(
            'MAIN', "source.tally=1 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] before=published "
                    "release_child() WAIT FOR PAUSE PROGRAM[EVAL(wanted)] after=published "
                    "IF (before<>21) OR (after<>42) OR (source.tally<>1) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE '
            'VAR source:row_t wanted,before,after,published,bad,unused,s:INTEGER',
            'ROUTINE snapshot(value:row_t):row_t BEGIN RETURN value END snapshot '
            'ROUTINE release_child BEGIN USING snapshot((source)) DO '
            "CONT_TASK('CHILD',s) tally=tally+1 wanted=tally RETURN ENDUSING wanted=unused END release_child",
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['BEFORE'], values['AFTER'], values['WANTED'], values['SOURCE']['TALLY']),
                         (21, 42, 2, 1))

    def test_parked_child_waits_after_shared_using_write(self):
        main = self.module(
            'MAIN', "USING box DO RUN_TASK('CHILD',0,TRUE,FALSE,0,s) tally=9 ENDUSING "
                    "WAIT FOR PAUSE PROGRAM[EVAL(2)] CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "IF published<>9 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE VAR box:row_t published,bad,unused,s:INTEGER',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','box.tally',sample,s) SET_VAR(e,'MAIN','published',sample,s) PAUSE",
            'VAR e,s,sample:INTEGER',
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], 9)

    def test_pause_wait_crosses_live_private_path_using_scopes(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                     "SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        types = ('TYPE detail_t=STRUCTURE tally:INTEGER ENDSTRUCTURE '
                 'node_t=STRUCTURE tally:INTEGER detail:detail_t ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t PATHHEADER=detail_t '
                 'bank_t=ARRAY[2] OF route_t ')
        cases = (
            ('node', 'APPEND_NODE(route,s) route[1].tally=1 ', 'route[1].tally',
             'USING route[1] DO {request} tally=tally+1 wanted=tally ENDUSING {wait} '),
            ('bank-header', 'slot=1 routes[1].tally=1 routes[2].tally=17 ', 'routes[1].tally',
             'USING routes[slot] DO {request} slot=2 tally=tally+1 wanted=tally ENDUSING {wait} '),
            ('nested-node', 'APPEND_NODE(routes[1],s) routes[1,1].detail.tally=1 ', 'routes[1,1].detail.tally',
             'USING routes[1,1] DO USING detail DO {request} tally=tally+1 ENDUSING '
             'wanted=detail.tally {wait} ENDUSING '),
        )
        for label, init, field, body in cases:
            with self.subTest(label=label):
                wait = 'WAIT FOR PAUSE PROGRAM[EVAL(wanted)]'
                launch = body.format(request="RUN_TASK('CHILD',0,FALSE,FALSE,0,s)", wait=wait)
                resume = body.format(request="CONT_TASK('CHILD',s)", wait=wait)
                reselect = 'slot=1 ' if label == 'bank-header' else ''
                main = self.module(
                    'MAIN', f'{init}{launch}before=published first={field} {field}=1 {reselect}'
                            f'{resume}after=published last={field} '
                            "IF (first<>2) OR (last<>2) OR (before<>21) OR (after<>42) "
                            "THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    types + 'VAR route:route_t routes:bank_t slot,wanted,first,last,before,after,'
                    'published,bad,unused,s:INTEGER',
                )
                target = self.folder / f'path-using-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['FIRST'], values['LAST']),
                                 (21, 42, 2, 2))
                if label == 'bank-header':
                    self.assertEqual(values['SLOT'], 2)
                    self.assertEqual(values['ROUTES'][1]['data']['TALLY'], 17)

    def test_pause_wait_reads_the_private_node_after_its_position_shifts(self):
        main = self.module(
            'MAIN', 'APPEND_NODE(route,s) APPEND_NODE(route,s) route[1].tally=19 route[2].tally=2 '
                    "USING route[2] DO DELETE_NODE(route,1,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    'WAIT FOR PAUSE PROGRAM[tally] observed=tally ENDUSING '
                    "IF (observed<>2) OR (published<>43) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE node_t=STRUCTURE tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t '
            'VAR route:route_t observed,published,bad,unused,s:INTEGER',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',43,s) PAUSE", 'VAR e,s:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['OBSERVED'], values['PUBLISHED']), (2, 43))
        self.assertEqual(values['ROUTE']['nodes'], [{'TALLY': 2}])

    def test_linked_path_using_return_supplies_pause_wait_sample(self):
        types = ('TYPE detail_t=STRUCTURE tally:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=detail_t PATHHEADER=detail_t ')
        lib = self.module(
            'LIB', declarations=types + 'VAR unused:INTEGER',
            routines=('ROUTINE release_child:INTEGER VAR local_route:route_t s:INTEGER BEGIN '
                      "local_route.tally=3 USING local_route DO CONT_TASK('CHILD',s) "
                      "RETURN tally ENDUSING RETURN 1 END release_child"),
        )
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] before=published "
                    'WAIT FOR PAUSE PROGRAM[EVAL(release_child())] after=published '
                    "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR before,after,published,bad,unused,s:INTEGER',
            'ROUTINE release_child:INTEGER FROM LIB',
        )
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                     "SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        doc = create_project_document([main, lib, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['BEFORE'], values['AFTER']), (21, 42))

    def test_pause_wait_keeps_detached_and_shared_path_using_unresolved(self):
        types = 'TYPE node_t=STRUCTURE tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=node_t '
        request = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)"
        cases = (
            ('detached', f'DELETE_NODE(route,1,s) {request}', ''),
            ('shared-path', request, "SET_VAR(e,'MAIN','route',replacement,s) "),
            ('shared-member', f'{request} wanted=tally', "SET_VAR(e,'MAIN','route[1].tally',2,s) "),
        )
        for label, body, write in cases:
            with self.subTest(label=label):
                child = self.module('CHILD', f'{write}PAUSE', types + 'VAR replacement:route_t e,s:INTEGER')
                wait = 'wanted' if label == 'shared-member' else '2'
                main = self.module(
                    'MAIN', f'APPEND_NODE(route,s) route[1].tally=2 USING route[1] DO {body} '
                            f'ENDUSING WAIT FOR PAUSE PROGRAM[{wait}]',
                    types + 'VAR route:route_t wanted,s:INTEGER',
                )
                target = self.folder / f'unproved-path-using-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_keeps_unsafe_using_boundaries_unresolved(self):
        request = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)"
        cases = (
            ('shared-read', f'box.tally=2 USING box DO {request} wanted=tally ENDUSING ', 'wanted'),
            ('shared-write', f'box.tally=2 USING box DO {request} tally=2 ENDUSING ', '2'),
        )
        for label, body, selector in cases:
            with self.subTest(label=label):
                write = "SET_VAR(e,'MAIN','box.tally',4,s) SET_VAR(e,'MAIN','box.tally',2,s) "
                child = self.module('CHILD', write + 'PAUSE', 'VAR e,s:INTEGER')
                main = self.module(
                    'MAIN', f'{body}WAIT FOR PAUSE PROGRAM[{selector}]',
                    'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE VAR box:row_t wanted,s:INTEGER',
                )
                target = self.folder / f'unsafe-using-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_does_not_use_unsafe_loop_return_cleanup(self):
        cases = (
            ('shared-counter', "SET_VAR(e,'MAIN','counter',9,s) PAUSE", '2', 'RETURN ', 3),
            ('shared-final-iteration', "SET_VAR(e,'MAIN','counter',9,s) PAUSE", '2', '', 2),
            ('cleared-selector', 'PAUSE', 'counter', 'RETURN ', 3),
            ('remaining-iterations', 'PAUSE', '2', '', 3),
        )
        for label, child_body, selector, exiting, stop in cases:
            with self.subTest(label=label):
                child = self.module('CHILD', child_body, 'VAR e,s:INTEGER')
                main = self.module(
                    'MAIN', f'release_child() WAIT FOR PAUSE PROGRAM[{selector}]',
                    'VAR counter,s:INTEGER',
                    f"ROUTINE release_child BEGIN FOR counter=2 TO {stop} DO RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    f'{exiting}ENDFOR END release_child',
                )
                target = self.folder / f'unproved-loop-return-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def function_return_handoff(self, *, linked, request, destination='number', wrapper=False,
                                returned=None, selector=None, local_effect='', expression='request_number(slot)'):
        task_number = 3 if linked else 2
        if returned is None:
            returned = 'base+1'
        function = ('ROUTINE request_number(edit:INTEGER):INTEGER VAR base,status:INTEGER BEGIN '
                    f'base={task_number - 1} {request} edit=edit+1 RETURN {returned} END request_number')
        child_first = '' if 'RUN_TASK' in request else "SET_VAR(e,'MAIN','published',21,s) PAUSE "
        caller_first = '' if 'RUN_TASK' in request else (
            f"RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[{task_number}] before=published "
        )
        if linked:
            lib = self.module('LIB', declarations='VAR n:INTEGER', routines=function + ' ' + local_effect)
            function = 'ROUTINE request_number(edit:INTEGER):INTEGER FROM LIB'
        else:
            function += ' ' + local_effect
        if wrapper:
            function += ' ROUTINE relay(out,slot:INTEGER) BEGIN out=request_number(slot) END relay'
            assignment = f'relay({destination},slot)'
        else:
            assignment = f'{destination}={expression}'
        caller = (f'slot=1 divisor=0 count=0 {caller_first}{assignment} '
                  f'WAIT FOR PAUSE PROGRAM[{selector or destination}] after=published '
                  "IF after<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)")
        main = self.module(
            'MAIN', caller,
            'TYPE task_t=STRUCTURE number:INTEGER ENDSTRUCTURE '
            'VAR box:task_t slots:ARRAY[2] OF INTEGER number,slot,before,after,published,s,divisor,count,bad,unused:INTEGER',
            function,
        )
        child = self.module(
            'CHILD', child_first + "SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        return [main, lib, child] if linked else [main, child]

    def test_task_handoff_waits_on_private_function_results(self):
        cases = (
            ('launch-local', False, "RUN_TASK('CHILD',0,FALSE,FALSE,0,status)", 'number', False),
            ('resume-local', False, "CONT_TASK('CHILD',status)", 'slots[slot]', False),
            ('resume-linked', True, 'CONTINUE PROGRAM[base+1]', 'box.number', False),
            ('resume-nested', True, "CONT_TASK('CHILD',status)", 'box.number', True),
            ('resume-expression', True, "CONT_TASK('CHILD',status)", 'box.number', False),
            ('resume-shared-prefix', False, "CONT_TASK('CHILD',status)", 'number', False),
        )
        expressions = {
            'resume-expression': 'slot+(request_number(slot))-slot+1',
            'resume-shared-prefix': 'published+request_number(slot)-21',
        }
        for label, linked, request, destination, wrapper in cases:
            with self.subTest(label=label):
                expression = expressions.get(label, 'request_number(slot)')
                modules = self.function_return_handoff(
                    linked=linked, request=request, destination=destination, wrapper=wrapper, expression=expression,
                )
                target = self.folder / f'function-wait-{label}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                pairs = 1 if label == 'launch-local' else 2
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * pairs)
                self.assertEqual(report['inputs'], [])
                waits = [row['location'] for row in report['unresolved'] if row['code'] == 'task-wait']
                self.assertEqual([(site['program'], site['routine']) for site in waits], [('MAIN', None)] * pairs)
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['AFTER']), (2, 42))
                if destination == 'slots[slot]':
                    self.assertEqual(values['SLOTS'], [{'uninitialized': True}, 2])
                elif destination == 'box.number':
                    self.assertEqual(values['BOX']['NUMBER'], 3)
                else:
                    self.assertEqual(values['NUMBER'], 2)
                if pairs == 2:
                    self.assertEqual(values['BEFORE'], 21)

    def test_task_handoff_follows_function_results_into_branch_preparation(self):
        cases = (
            ('if', False, 'IF (request_number(slot)+1=3) AND (slot=2) THEN wanted=2 '
                          'ELSE wanted=unused ENDIF'),
            ('if-else', False, 'IF (request_number(slot)=1) AND (unused=0) THEN wanted=unused '
                               'ELSE wanted=2 ENDIF'),
            ('fixed-select', False, 'SELECT request_number(slot) OF CASE(2): wanted=2 '
                                    'CASE(7): wanted=unused ENDSELECT'),
            ('select-else', False, 'SELECT request_number(slot) OF CASE(1,7): wanted=unused '
                                   'ELSE: wanted=2 ENDSELECT'),
            ('linked-select', True, 'SELECT request_number(slot)+1 OF CASE(label+slot): wanted=slot+1 '
                                    'CASE(label+slot+1): wanted=unused ENDSELECT'),
            ('matched-before-label', True, 'SELECT slot OF CASE(1,7): wanted=3 '
                                           'CASE(request_number(slot)): wanted=unused '
                                           'CASE(slot+7): wanted=unused ENDSELECT'),
            ('match-returned-label', False, 'SELECT 2 OF CASE(9): wanted=unused '
                                            'CASE((request_number(slot)+1)-1): wanted=2 '
                                            'CASE(2): wanted=unused ENDSELECT'),
        )
        for label, linked, control in cases:
            with self.subTest(label=label):
                number = 3 if linked else 2
                request = ("CONT_TASK('CHILD',status)" if linked
                           else "RUN_TASK('CHILD',0,FALSE,FALSE,0,status)")
                return_value = 1 if label == 'matched-before-label' else number
                routine = ('ROUTINE request_number(edit:INTEGER):INTEGER VAR status:INTEGER BEGIN '
                           f'{request} edit=edit+1 RETURN {return_value} END request_number')
                prepare = ''
                child_prefix = ''
                if linked:
                    library = self.module('LIB', declarations='VAR n:INTEGER', routines=routine)
                    routine = 'ROUTINE request_number(edit:INTEGER):INTEGER FROM LIB'
                    prepare = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] before=published "
                    child_prefix = "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                main = self.module(
                    'MAIN', f'slot=1 label=2 {prepare}{control} WAIT FOR PAUSE PROGRAM[EVAL(wanted)] after=published '
                            "IF after<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'VAR slot,label,wanted,before,after,published,bad,unused,s:INTEGER',
                    routine,
                )
                child = self.module('CHILD', child_prefix + "SET_VAR(e,'MAIN','published',42,s) PAUSE",
                                    'VAR e,s:INTEGER')
                target = self.folder / f'branch-return-wait-{label}.run.json'
                modules = [main, library, child] if linked else [main, child]
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * (2 if linked else 1))
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['WANTED'], values['AFTER']), (2, number, 42))
                if linked:
                    self.assertEqual(values['BEFORE'], 21)

    def test_task_handoff_preserves_numeric_return_ranges_until_the_wait(self):
        source = '((supplied AND 63)/4.0)+1.0'
        cases = (
            ('call-expression', False, 'REAL', 'RETURN value', '',
             f'IF start({source})+1.0<19.0 THEN {{wait}} first=published ELSE first=unused ENDIF', True),
            ('linked-expression', True, 'REAL', 'RETURN value', '',
             f'IF scale+start({source})<21.0 THEN {{wait}} first=published ELSE first=unused ENDIF', True),
            ('assignment', False, 'REAL', 'RETURN value', f'saved=start({source}) ',
             'IF (saved>=1) AND (saved<17) THEN {wait} first=published ELSE first=unused ENDIF', True),
            ('returned-short', False, 'SHORT', 'RETURN value', f'saved=start({source}) ',
             'IF (saved>=1) AND (saved<17) THEN {wait} first=published ELSE first=unused ENDIF', True),
            ('select-else', False, 'REAL', 'RETURN value', '',
             f'SELECT start({source}) OF CASE(0.5,17.0): first=unused ELSE: {{wait}} first=published ENDSELECT', True),
            ('while', False, 'REAL', 'RETURN value', f'working=start({source}) ',
             'WHILE working<18.0 DO working=working+20.0 ENDWHILE {wait} first=published', True),
            ('repeat', False, 'REAL', 'RETURN value', f'working=start({source}) ',
             'REPEAT working=working+20.0 UNTIL EVAL(working)>20.0 {wait} first=published', True),
            ('for-bound', False, 'REAL', 'RETURN value', 'working=start((supplied AND 63)/128.0+2.0) ',
             'FOR counter=TRUNC(working) TO TRUNC(working) DO wanted=counter ENDFOR '
             'WAIT FOR PAUSE PROGRAM[wanted] first=published', True),
            ('sampled-wait', False, 'REAL', 'RETURN value', '',
             'WAIT FOR PAUSE PROGRAM[TRUNC(EVAL(start((supplied AND 63)/128.0+2.0)))] first=published', True),
            ('overlapping-guard', False, 'REAL', 'RETURN value', '',
             f'IF start({source})<9.0 THEN {{wait}} first=published ELSE first=unused ENDIF', False),
            ('overlapping-case', False, 'REAL', 'RETURN value', '',
             f'SELECT start({source}) OF CASE(3.0): first=unused ELSE: {{wait}} first=published ENDSELECT', False),
            ('ambiguous-task', False, 'REAL', 'RETURN value', '',
             'WAIT FOR PAUSE PROGRAM[TRUNC(EVAL(start((supplied AND 63)/32.0+2.0)))] first=published', False),
            ('no-else', False, 'REAL', 'RETURN value', '',
             f'SELECT start({source}) OF CASE(7.0): {{wait}} first=published ENDSELECT', False),
            ('possible-preparation-error', False, 'REAL', 'RETURN value',
             f'working=start({source}) adjusted=1.0/(working-1.0) ',
             '{wait} first=published', False),
            ('possible-sentinel', False, 'SHORT', 'RETURN value',
             'saved=start((supplied AND 1)+32766.9) ',
             'IF saved>=0 THEN {wait} first=published ELSE first=unused ENDIF', False),
            ('possible-maxint', False, 'INTEGER', 'RETURN TRUNC(value)+1',
             'first=start((supplied AND 1)+2147483645.5) ',
             '{wait} first=published', False),
        )
        for label, linked, schema, returning, preparation, control, safe in cases:
            with self.subTest(label=label):
                number = 3 if linked else 2
                request = "CONT_TASK('CHILD',st)" if linked else "RUN_TASK('CHILD',0,FALSE,FALSE,0,st)"
                routine = (f'ROUTINE start(value:REAL):{schema} VAR st:INTEGER BEGIN '
                           f'{request} {returning} END start')
                modules = []
                before = ''
                first_pause = ''
                if linked:
                    modules.append(self.module('LIB', declarations='VAR n:INTEGER', routines=routine))
                    routine = f'ROUTINE start(value:REAL):{schema} FROM LIB'
                    before = f"RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[{number}] prior=published "
                    first_pause = "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                child = self.module('CHILD', first_pause + "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
                branch = control.format(wait=f'WAIT FOR PAUSE PROGRAM[{number}]')
                main = self.module(
                    'MAIN', f'scale=(supplied AND 255)/64.0 {before}{preparation}{branch} '
                            "IF first<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'VAR supplied,prior,first,published,bad,unused,s,counter,wanted:INTEGER '
                    'scale,working,adjusted:REAL saved:SHORT',
                    routine,
                )
                target = self.folder / f'return-range-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=24)]}
                doc = create_project_document([main, *modules, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                expected = ['task-scheduling'] + ['task-wait', 'task-continuation'] * (1 + int(linked))
                if not safe:
                    self.assertIn('condition-source', codes)
                else:
                    self.assertEqual(codes, expected)
                    self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['FIRST'], 42)
                if label in ('assignment', 'returned-short'):
                    self.assertEqual(values['SAVED'], 7)
                if label in ('while', 'repeat'):
                    self.assertEqual(values['WORKING'], 27.0)
                if label == 'for-bound':
                    self.assertEqual(values['WANTED'], 2)
                if linked:
                    self.assertEqual(values['PRIOR'], 21)

    def test_task_handoff_reaches_pause_wait_inside_returned_branch(self):
        cases = (
            ('if-then', False, 'IF request_number(slot)=2 THEN wanted=slot {wait} first=published '
                               'ELSE first=unused ENDIF', False),
            ('if-else', False, 'IF (request_number(slot)=1) AND (unused=0) THEN first=unused '
                               'ELSE wanted=slot {wait} first=published ENDIF', True),
            ('select-nested', True, 'SELECT request_number(slot) OF CASE(3): '
                                    'IF slot=2 THEN wanted=slot+1 {wait} first=published '
                                    'ELSE first=unused ENDIF CASE(1): first=unused ENDSELECT', True),
            ('later-label', True, 'SELECT slot OF CASE(1,7): wanted=slot+1 {wait} first=published '
                                  'CASE((request_number(slot)+1)-1): first=unused '
                                  'CASE(slot+7): first=unused ENDSELECT', False),
        )
        for label, linked, control, common in cases:
            with self.subTest(label=label):
                number = 3 if linked else 2
                request = "CONT_TASK('CHILD',status)" if linked else "RUN_TASK('CHILD',0,FALSE,FALSE,0,status)"
                routine = ('ROUTINE request_number(edit:INTEGER):INTEGER VAR status:INTEGER BEGIN '
                           f'{request} edit=edit+1 RETURN {number} END request_number')
                before = ''
                child_prefix = ''
                if linked:
                    library = self.module('LIB', declarations='VAR n:INTEGER', routines=routine)
                    routine = 'ROUTINE request_number(edit:INTEGER):INTEGER FROM LIB'
                    before = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] prior=published "
                    child_prefix = "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                tail = ''
                child_tail = ''
                if common:
                    child_tail = " SET_VAR(e,'MAIN','published',73,s) PAUSE"
                    tail = (f"CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[{number}] "
                            'last=published IF last<>73 THEN bad=unused ENDIF ')
                branch = control.format(wait='WAIT FOR PAUSE PROGRAM[EVAL(wanted)]')
                main = self.module(
                    'MAIN', f'slot=1 {before}{branch} IF first<>42 THEN bad=unused ENDIF '
                            f"{tail}CONT_TASK('CHILD',s)",
                    'VAR slot,wanted,prior,first,last,published,bad,unused,s:INTEGER', routine,
                )
                child = self.module(
                    'CHILD', child_prefix + "SET_VAR(e,'MAIN','published',42,s) PAUSE" + child_tail,
                    'VAR e,s:INTEGER',
                )
                modules = [main, library, child] if linked else [main, child]
                target = self.folder / f'in-arm-pause-wait-{label}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                pauses = 1 + int(linked) + int(common)
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['WANTED'], values['FIRST']), (2, number, 42))
                if linked:
                    self.assertEqual(values['PRIOR'], 21)
                if common:
                    self.assertEqual(values['LAST'], 73)

    def test_task_handoff_accepts_branch_paths_rejoining_at_the_same_inner_wait(self):
        main = self.module(
            'MAIN', 'IF request_number()=2 THEN IF choose THEN wanted=1 offset=1 ELSE wanted=3 offset=-1 ENDIF '
                    'WAIT FOR PAUSE PROGRAM[EVAL(wanted+offset)] observed=published ENDIF '
                    "IF observed<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR choose:BOOLEAN wanted,offset,observed,published,bad,unused,s:INTEGER',
            "ROUTINE request_number:INTEGER BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) RETURN 2 END request_number",
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        for choose in (True, False):
            with self.subTest(choose=choose):
                target = self.folder / f'rejoined-in-arm-wait-{choose}.run.json'
                context = {'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['WANTED'], values['OBSERVED']), (1 if choose else 3, 42))

    def test_task_handoff_visits_selected_branch_wait_before_the_common_wait(self):
        main = self.module(
            'MAIN', 'IF request_number()=2 THEN WAIT FOR PAUSE PROGRAM[2] observed=published ENDIF '
                    "WAIT FOR PAUSE PROGRAM[2] IF observed<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR observed,published,bad,unused,s:INTEGER',
            "ROUTINE request_number:INTEGER BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) RETURN 2 END request_number",
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        gaps = report['unresolved']
        self.assertEqual([row['code'] for row in gaps],
                         ['task-scheduling', 'task-wait', 'task-wait', 'task-continuation'])
        inner, outer = [row['location']['column'] for row in gaps if row['code'] == 'task-wait']
        self.assertLess(inner, outer)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['OBSERVED'], 42)

    def test_standalone_requests_reach_waits_in_selected_branches(self):
        cases = (
            ('if-then', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)", '',
             'IF enabled THEN wanted=2 WAIT FOR PAUSE PROGRAM[EVAL(wanted)] observed=published ENDIF', False),
            ('select-resume', 'RESUME PROGRAM[2]', '',
             'SELECT wanted OF CASE(1): bad=unused CASE(wanted): '
             'IF enabled THEN WAIT FOR PAUSE PROGRAM[wanted] observed=published ENDIF ENDSELECT', True),
            ('later-branch', "CONT_TASK('CHILD',s)", '',
             'IF NOT enabled THEN WAIT FOR PAUSE PROGRAM[1] ENDIF '
             'IF enabled THEN wanted=2 WAIT FOR PAUSE PROGRAM[EVAL(wanted)] observed=published ENDIF', True),
            ('private-path', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)",
             'APPEND_NODE(route,s) route[1].tally=1 ',
             'USING route[1] DO {request} IF enabled THEN tally=tally+1 '
             'WAIT FOR PAUSE PROGRAM[EVAL(tally)] observed=published ENDIF ENDUSING', False),
            ('private-path-exit', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)",
             'APPEND_NODE(route,s) route[1].tally=1 ',
             'USING route[1] DO {request} tally=tally+1 wanted=tally ENDUSING '
             'IF enabled THEN WAIT FOR PAUSE PROGRAM[EVAL(wanted)] observed=published ENDIF', False),
            ('common-wait', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)", '',
             'IF enabled THEN wanted=2 ELSE WAIT FOR PAUSE PROGRAM[1] ENDIF '
             'WAIT FOR PAUSE PROGRAM[wanted] observed=published', False),
            ('shared-after-wait', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)", '',
             'IF enabled THEN WAIT FOR PAUSE PROGRAM[2] observed=published ENDIF '
             'wanted=published WAIT FOR PAUSE PROGRAM[published]', False),
        )
        for label, request, setup, control, resumed in cases:
            with self.subTest(label=label):
                release = control.format(request=request) if '{request}' in control else f'{request} {control}'
                caller_prefix = ''
                child_prefix = ''
                expected = 2 if label == 'shared-after-wait' else 42
                if resumed:
                    caller_prefix = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] before=published "
                    child_prefix = "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                main = self.module(
                    'MAIN', f'enabled=TRUE wanted=2 {setup}{caller_prefix}{release} '
                            f"IF observed<>{expected} THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR enabled:BOOLEAN route:route_t wanted,observed,before,published,bad,unused,s:INTEGER',
                )
                child = self.module(
                    'CHILD', child_prefix + f"SET_VAR(e,'MAIN','published',{expected},s) PAUSE", 'VAR e,s:INTEGER',
                )
                target = self.folder / f'standalone-arm-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                gaps = ['task-scheduling'] + ['task-wait', 'task-continuation'] * (2 if resumed else 1)
                if label == 'shared-after-wait':
                    gaps.insert(-1, 'task-wait')
                self.assertEqual([row['code'] for row in report['unresolved']], gaps)
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['OBSERVED'], expected)
                if resumed:
                    self.assertEqual(values['BEFORE'], 21)
                if label in ('private-path', 'private-path-exit'):
                    self.assertEqual(values['ROUTE']['nodes'], [{'TALLY': 2}])

    def test_standalone_request_returns_through_linked_procedure_to_branch_wait(self):
        library = self.module(
            'LIB', declarations='VAR spare:INTEGER',
            routines="ROUTINE release(edit:INTEGER) VAR status:INTEGER BEGIN CONT_TASK('CHILD',status) "
                     'edit=3 RETURN END release',
        )
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] before=published "
                    'USING box DO wanted=1 release(wanted) '
                    'IF wanted=3 THEN WAIT FOR PAUSE PROGRAM[EVAL(wanted)] seen=published ENDIF ENDUSING '
                    "IF box.seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE wanted:INTEGER seen:INTEGER ENDSTRUCTURE '
            'VAR box:row_t before,published,bad,unused,s:INTEGER',
            'ROUTINE release(edit:INTEGER) FROM LIB',
        )
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        doc = create_project_document([main, library, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['BEFORE'], values['BOX']), (21, {'WANTED': 3, 'SEEN': 42}))

    def test_standalone_paused_entry_allows_shared_branch_preparation(self):
        main = self.module(
            'MAIN', "enabled=TRUE RUN_TASK('CHILD',0,TRUE,FALSE,0,s) "
                    'IF enabled THEN seed=9 WAIT FOR PAUSE PROGRAM[EVAL(2)] ENDIF '
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "IF published<>9 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR enabled:BOOLEAN seed,published,bad,unused,s:INTEGER',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','seed',sample,s) SET_VAR(e,'MAIN','published',sample,s) PAUSE",
            'VAR e,s,sample:INTEGER',
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], 9)

    def test_pause_wait_enters_using_and_keeps_its_captured_records(self):
        cases = (
            ('direct', '', '{request} USING box DO tally=2 {wait} seen=published ENDUSING ', 'box.seen', False),
            ('indexed', 'slot=1 rows[2].seen=17 ',
             '{request} IF TRUE THEN USING rows[slot+0] DO slot=2 tally=2 '
             '{wait} seen=published ENDUSING ENDIF ', 'rows[1].seen', True),
            ('path-node', 'slot=1 APPEND_NODE(routes[1],s) routes[2].spare=17 ',
             '{request} USING routes[slot,1] DO USING detail DO slot=2 tally=2 '
             '{wait} seen=published ENDUSING ENDUSING ', 'routes[1,1].detail.seen', False),
            ('path-header', 'slot=1 routes[1].spare=1 routes[2].spare=17 ',
             '{request} USING routes[slot] DO slot=2 spare=2 '
             'WAIT FOR PAUSE PROGRAM[EVAL(spare)] spare=published ENDUSING ', 'routes[1].spare', True),
            ('exits-before-wait', '', '{request} USING box DO tally=1 wanted=tally+1 ENDUSING '
             'WAIT FOR PAUSE PROGRAM[EVAL(wanted)] seen=published ', 'seen', False),
        )
        for label, initialize, control, observed, resumed in cases:
            with self.subTest(label=label):
                if resumed:
                    prepare = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] before=published "
                    request = 'RESUME PROGRAM[2]'
                    child_prefix = "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                else:
                    prepare = child_prefix = ''
                    request = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)"
                body = control.format(request=request, wait='WAIT FOR PAUSE PROGRAM[EVAL(tally)]')
                main = self.module(
                    'MAIN', f'{initialize}{prepare}{body} observed={observed} '
                            "IF observed<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE tally:INTEGER seen:INTEGER ENDSTRUCTURE '
                    'node_t=STRUCTURE detail:row_t ENDSTRUCTURE header_t=STRUCTURE spare:INTEGER ENDSTRUCTURE '
                    'route_t=PATH NODEDATA=node_t PATHHEADER=header_t bank_t=ARRAY[2] OF route_t '
                    'VAR box:row_t rows:ARRAY[2] OF row_t routes:bank_t '
                    'slot,before,seen,wanted,observed,published,bad,unused,s:INTEGER',
                )
                child = self.module(
                    'CHILD', child_prefix + "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER',
                )
                target = self.folder / f'enter-using-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * (2 if resumed else 1))
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['OBSERVED'], 42)
                if resumed:
                    self.assertEqual(values['BEFORE'], 21)
                if label == 'indexed':
                    self.assertEqual((values['SLOT'], values['ROWS'][1]['SEEN']), (2, 17))
                if label in ('path-node', 'path-header'):
                    self.assertEqual((values['SLOT'], values['ROUTES'][1]['data']['SPARE']), (2, 17))

    def test_pause_wait_enters_using_in_a_branch_selected_by_a_function_result(self):
        main = self.module(
            'MAIN', 'IF request_number()=2 THEN USING box DO tally=2 WAIT FOR PAUSE PROGRAM[tally] '
                    "seen=published ENDUSING ENDIF IF box.seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE tally:INTEGER seen:INTEGER ENDSTRUCTURE '
            'VAR box:row_t published,bad,unused,s:INTEGER',
            "ROUTINE request_number:INTEGER BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) RETURN 2 END request_number",
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['BOX'], {'TALLY': 2, 'SEEN': 42})

    def test_parked_entry_can_prepare_a_shared_record_in_new_using_before_waiting(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,TRUE,FALSE,0,s) USING box DO tally=9 WAIT FOR PAUSE PROGRAM[2] "
                    "ENDUSING CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "IF published<>9 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE VAR box:row_t published,bad,unused,s:INTEGER',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','box.tally',sample,s) SET_VAR(e,'MAIN','published',sample,s) PAUSE",
            'VAR e,s,sample:INTEGER',
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], 9)

    def test_pause_wait_enters_using_with_a_private_computed_copy(self):
        cases = (
            ('value', 'snapshot((source))', False),
            ('read-only-reference', 'snapshot(source)', False),
            ('path-node-copy', 'snapshot((route[1]))', False),
            ('linked-builder', 'snapshot((source))', True),
        )
        types = ('TYPE row_t=STRUCTURE tally:INTEGER seen:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t ')
        for label, operand, linked in cases:
            with self.subTest(label=label):
                number = 3 if linked else 2
                routine = 'ROUTINE snapshot(value:row_t):row_t BEGIN RETURN value END snapshot'
                if linked:
                    library = self.module(
                        'LIB', declarations=types + 'VAR n:INTEGER',
                        routines='ROUTINE snapshot(value:row_t):row_t VAR copy:row_t BEGIN '
                                 'copy=value IF copy.tally=1 THEN copy.tally=2 ELSE copy.tally=0 ENDIF '
                                 'RETURN copy END snapshot',
                    )
                    routine = 'ROUTINE snapshot(value:row_t):row_t FROM LIB'
                setup = 'source.tally=1 source.seen=7 '
                if label == 'path-node-copy':
                    setup += 'APPEND_NODE(route,s) route[1].tally=1 route[1].seen=7 '
                main = self.module(
                    'MAIN', f"{setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING {operand} DO tally=tally+1 WAIT FOR PAUSE PROGRAM[EVAL(tally)] '
                            f'seen=published saved=seen final_no=tally ENDUSING '
                            f"IF (source.tally<>1) OR (source.seen<>7) OR (saved<>42) OR (final_no<>{number}) "
                            "THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    types + 'VAR source:row_t route:route_t published,saved,final_no,bad,unused,s:INTEGER',
                    routine,
                )
                child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
                target = self.folder / f'computed-using-wait-{label}.run.json'
                modules = [main, library, child] if linked else [main, child]
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SAVED'], values['FINAL_NO']), (42, number))
                self.assertEqual(values['SOURCE'], {'TALLY': 1, 'SEEN': 7})
                if label == 'path-node-copy':
                    self.assertEqual(values['ROUTE']['nodes'], [{'TALLY': 1, 'SEEN': 7}])

    def test_pause_wait_merges_paths_into_the_same_computed_using_copy(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) IF choose THEN source.tally=11 ELSE source.tally=13 ENDIF "
                    'USING snapshot((source)) DO WAIT FOR PAUSE PROGRAM[2] saved=tally tally=9 seen=published '
                    "ENDUSING IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE '
            'VAR source:row_t choose:BOOLEAN saved,seen,published,bad,unused,s:INTEGER',
            'ROUTINE snapshot(value:row_t):row_t BEGIN RETURN value END snapshot',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        for choose in (True, False):
            with self.subTest(choose=choose):
                target = self.folder / f'computed-using-choice-wait-{choose}.run.json'
                context = {'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                expected = 11 if choose else 13
                self.assertEqual((values['SAVED'], values['SEEN'], values['SOURCE']), (expected, 42, {'TALLY': expected}))

    def test_pause_wait_preserves_computed_geometry_in_a_new_loop_scope(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('vector', '', 'VEC(counter,2,3)'),
            ('pose', "CNV_STR_CONF('N',cfg,s) ", 'POS(counter,2,3,0,0,0,cfg)'),
        )
        for label, setup, constructor in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f"{setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) FOR counter=1 TO 2 DO "
                            f'USING {constructor} DO IF counter=1 THEN WAIT FOR PAUSE PROGRAM[EVAL(ROUND(x+1))] '
                            'observed=published x=42 ELSE IF x<>2 THEN bad=unused ENDIF ENDIF '
                            "total=x+y+z ENDUSING ENDFOR IF (observed<>42) OR (total<>7) THEN bad=unused "
                            "ENDIF CONT_TASK('CHILD',s)",
                    'VAR total:REAL cfg:CONFIG counter,observed,published,bad,unused,s:INTEGER',
                )
                target = self.folder / f'computed-geometry-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['OBSERVED'], values['TOTAL']), (42, 7.0))

    def test_pause_wait_keeps_computed_captures_with_shared_reads_or_external_writes_unresolved(self):
        cases = (
            ('aggregate-read', 'snapshot((source))', 'RETURN value',
             "SET_VAR(e,'MAIN','source.tally',2,s) "),
            ('reference-read', 'snapshot(source)', 'RETURN value',
             "SET_VAR(e,'MAIN','source.tally',2,s) "),
            ('shared-scalar', 'snapshot((source))', 'value.tally=published RETURN value',
             "SET_VAR(e,'MAIN','published',2,s) "),
            ('global-write', 'snapshot((source))', 'source.tally=2 RETURN value', ''),
            ('reference-write', 'snapshot(source)', 'value.tally=2 RETURN value', ''),
            ('procedure-call', 'snapshot((source))', 'update() RETURN value', ''),
        )
        types = 'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE '
        for label, selector, helper, child_write in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "source.tally=1 published=2 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING {selector} DO WAIT FOR PAUSE PROGRAM[2] ENDUSING',
                    types + 'VAR source:row_t published,s:INTEGER',
                    'ROUTINE update BEGIN source.tally=2 END update '
                    f'ROUTINE snapshot(value:row_t):row_t BEGIN {helper} END snapshot',
                )
                child = self.module('CHILD', child_write + 'PAUSE', 'VAR e,s:INTEGER')
                target = self.folder / f'unproved-computed-using-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_enters_computed_using_from_a_returned_path(self):
        types = ('TYPE row_t=STRUCTURE tally:INTEGER seen:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t bank_t=ARRAY[2] OF route_t ')
        cases = (
            ('returned-header', 'build()', False, 'RETURN source', ''),
            ('zero-header', 'build()[0]', False, 'RETURN source', ''),
            ('by-value-header', 'build((source))', False, 'RETURN incoming', ''),
            ('read-only-reference', 'build(source)', False, 'RETURN incoming', ''),
            ('copied-node', 'build()[1]', False, 'COPY_PATH(source,0,0,made,st,FALSE) RETURN made', ''),
            ('exact-copy-with-flag', 'build()', False, 'COPY_PATH(source,0,0,made,st,TRUE) RETURN made', ''),
            ('assigned-header', 'build()', False, 'made=source RETURN made', ''),
            ('locally-edited-node', 'build()[1]', False,
             'seed.tally=19 seed.seen=5 APPEND_NODE(made,seed,st) seed.tally=7 '
             'INSERT_NODE(made,1,seed,st) DELETE_NODE(made,2,st) '
             'IF PATH_LEN(made)=1 THEN made[1].tally=1 ENDIF RETURN made', ''),
            ('linked-bank-header', 'build()[slot]', True,
             'bank[2].tally=2 bank[2].seen=5 RETURN bank', 'slot=2 '),
        )
        for label, selector, linked, builder, initial in cases:
            with self.subTest(label=label):
                number = 3 if linked else 2
                if linked:
                    library = self.module(
                        'LIB', declarations=types + 'VAR spare:INTEGER',
                        routines=f'ROUTINE build:bank_t VAR bank:bank_t BEGIN {builder} END build',
                    )
                    routine = 'ROUTINE build:bank_t FROM LIB'
                elif label in ('by-value-header', 'read-only-reference'):
                    routine = f'ROUTINE build(incoming:route_t):route_t BEGIN {builder} END build'
                else:
                    routine = f'ROUTINE build:route_t VAR made:route_t seed:row_t st:INTEGER BEGIN {builder} END build'
                request = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)"
                child_prefix = ''
                if linked:
                    request += " WAIT FOR PAUSE PROGRAM[3] prior=published CONT_TASK('CHILD',s)"
                    child_prefix = "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                main = self.module(
                    'MAIN', f'{initial}source.tally=1 source.seen=7 APPEND_NODE(source,s) '
                            f'source[1].tally=1 source[1].seen=9 {request} '
                            f'USING {selector} DO tally=tally+1 WAIT FOR PAUSE PROGRAM[EVAL(tally)] '
                            'seen=published saved=seen final_no=tally ENDUSING '
                            f"IF (source.tally<>1) OR (source[1].seen<>9) OR (saved<>42) OR (final_no<>{number}) "
                            "THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    types + 'VAR source:route_t slot,published,prior,saved,final_no,bad,unused,s:INTEGER',
                    routine,
                )
                child = self.module('CHILD', child_prefix + "SET_VAR(e,'MAIN','published',42,s) PAUSE",
                                    'VAR e,s:INTEGER')
                target = self.folder / f'computed-path-result-wait-{label}.run.json'
                modules = [main, library, child] if linked else [main, child]
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * (2 if linked else 1))
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SAVED'], values['FINAL_NO']), (42, number))
                if linked:
                    self.assertEqual(values['PRIOR'], 21)
                self.assertEqual(values['SOURCE'], {'data': {'TALLY': 1, 'SEEN': 7},
                                                    'nodes': [{'TALLY': 1, 'SEEN': 9}]})

    def test_pause_wait_rejects_shared_or_effectful_computed_path_captures(self):
        types = ('TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE empty_t=PATH NODEDATA=row_t '
                 'route_t=PATH NODEDATA=row_t PATHHEADER=row_t ')
        cases = (
            ('shared-source', 'build()', 'RETURN source', "SET_VAR(e,'MAIN','source',incoming,s) "),
            ('shared-topology-query', 'build()', 'made.tally=2+PATH_LEN(empty_source) RETURN made',
             "APPEND_NODE(other,s) SET_VAR(e,'MAIN','empty_source',other,s) "),
            ('shared-empty-snapshot', 'build()[1]',
             'COPY_PATH(empty_source,0,0,empty_local,st) made.tally=2 '
             'IF st=0 THEN APPEND_NODE(made,st) ENDIF RETURN made',
             "SET_VAR(e,'MAIN','empty_source',other,s) "),
            ('caller-path-edit', 'build(source)', 'APPEND_NODE(source_ref,st) RETURN source_ref', ''),
            ('caller-path-replace', 'build()', 'source=made RETURN source', ''),
            ('caller-status-write', 'build()', 'APPEND_NODE(made,s) RETURN made', ''),
            ('missing-returned-node', 'build()[2]', 'APPEND_NODE(made,st) RETURN made', ''),
        )
        for label, selector, builder, child_write in cases:
            with self.subTest(label=label):
                parameter = '(source_ref:route_t)' if label == 'caller-path-edit' else ''
                routine = (f'ROUTINE build{parameter}:route_t VAR made:route_t empty_local:empty_t st:INTEGER '
                           f'BEGIN {builder} END build')
                main = self.module(
                    'MAIN', "source.tally=2 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING {selector} DO WAIT FOR PAUSE PROGRAM[2] ENDUSING',
                    types + 'VAR source:route_t empty_source:empty_t s:INTEGER',
                    routine,
                )
                child = self.module('CHILD', child_write + 'PAUSE',
                                    types + 'VAR incoming:route_t other:empty_t e,s:INTEGER')
                target = self.folder / f'unproved-computed-path-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_uses_context_free_path_conversions_in_a_computed_capture(self):
        types = ('TYPE src_row=STRUCTURE tally:REAL mark:INTEGER ENDSTRUCTURE '
                 'dst_row=STRUCTURE tally:INTEGER mark:INTEGER ENDSTRUCTURE '
                 'src_t=PATH NODEDATA=src_row PATHHEADER=src_row '
                 'dst_t=PATH NODEDATA=dst_row PATHHEADER=dst_row '
                 'src_bank_t=ARRAY[2] OF src_t dst_bank_t=ARRAY[2] OF dst_t ')
        cases = (
            ('append-seed', 'build()[1]', '', 'dst_t',
             'APPEND_NODE(made,origin[1],st,TRUE) RETURN made', 11),
            ('insert-seed', 'build()[1]', '', 'dst_t',
             'APPEND_NODE(made,st) INSERT_NODE(made,1,origin[2],st,TRUE) RETURN made', 13),
            ('reverse-copy', 'build()[1]', '', 'dst_t',
             'COPY_PATH(origin,2,1,made,st,TRUE) RETURN made', 13),
            ('scalar-assignment', 'build()', '', 'dst_t', 'made=origin RETURN made', 17),
            ('scalar-return', 'build()[1]', '', 'dst_t', 'RETURN origin', 11),
            ('scalar-argument', 'build((origin))[2]', '(data:dst_t)', 'dst_t', 'RETURN data', 13),
            ('array-assignment', 'build()[2]', '', 'dst_bank_t', 'made_bank=bank RETURN made_bank', 19),
            ('array-return', 'build()[2]', '', 'dst_bank_t', 'RETURN bank', 19),
            ('array-argument', 'build((bank))[2]', '(data:dst_bank_t)', 'dst_bank_t', 'RETURN data', 19),
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        for label, selector, parameters, result_type, builder, expected_mark in cases:
            with self.subTest(label=label):
                helper = (f'ROUTINE build{parameters}:{result_type} '
                          f'VAR made:dst_t made_bank:dst_bank_t st:INTEGER BEGIN {builder} END build')
                main = self.module(
                    'MAIN', 'origin.tally=2.5 origin.mark=17 APPEND_NODE(origin,s) '
                            'origin[1].tally=2.25 origin[1].mark=11 APPEND_NODE(origin,s) '
                            'origin[2].tally=2.75 origin[2].mark=13 bank[1].tally=1.5 bank[1].mark=23 '
                            'bank[2].tally=2.5 bank[2].mark=19 '
                            "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING {selector} DO WAIT FOR PAUSE PROGRAM[EVAL(tally)] '
                            "seen=published chosen=mark tally=7 ENDUSING "
                            f"IF (seen<>42) OR (chosen<>{expected_mark}) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    types + 'VAR origin:src_t bank:src_bank_t published,seen,chosen,bad,unused,s:INTEGER',
                    helper,
                )
                target = self.folder / f'converted-path-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['CHOSEN']), (42, expected_mark))
                self.assertEqual(values['ORIGIN']['nodes'], [{'TALLY': 2.25, 'MARK': 11}, {'TALLY': 2.75, 'MARK': 13}])
                self.assertEqual(values['BANK'][1]['data'], {'TALLY': 2.5, 'MARK': 19})

    def test_pause_wait_preserves_editable_fields_through_proven_path_casts(self):
        cases = (
            ('unchanged-field', 'tally:REAL spare:INTEGER', 'tally:INTEGER spare:INTEGER',
             'VAR supplied:INTEGER', 'supplied', 'INTEGER', 19,
             'seed.tally=2.5 seed.spare=supplied', 'tally', 'saved=spare', 19),
            ('integer-widening', 'tally:SHORT', 'tally:INTEGER',
             'VAR supplied:SHORT', 'supplied', 'SHORT', -170,
             'seed.tally=supplied', '2', 'saved=tally', -170),
            ('bounded-narrowing', 'tally:INTEGER', 'tally:SHORT',
             'VAR supplied:INTEGER', 'supplied', 'INTEGER', 71,
             'IF supplied<0 THEN seed.tally=0 ELSE IF supplied>100 THEN seed.tally=100 '
             'ELSE seed.tally=supplied ENDIF ENDIF', '2', 'saved=tally', 71),
            ('finite-string-cast', 'tag:STRING[5]', 'tag:STRING[2]',
             'VAR supplied:BOOLEAN', 'supplied', 'BOOLEAN', False,
             "IF supplied THEN seed.tag='GOabc' ELSE seed.tag='GOxyz' ENDIF",
             "wanted", 'saved=STR_LEN(tag)', 2),
            ('unchanged-choices', 'tally:INTEGER spare:REAL', 'tally:INTEGER spare:INTEGER',
             'VAR supplied:BOOLEAN', 'supplied', 'BOOLEAN', False,
             'seed.spare=7.5 IF supplied THEN seed.tally=2 ELSE seed.tally=4 ENDIF',
             '(tally MOD 2)+2', 'saved=spare', 7),
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        for label, src_fields, dst_fields, declaration, name, kind, supplied, seed, selector, post, expected in cases:
            with self.subTest(label=label):
                types = (f'TYPE src_row=STRUCTURE {src_fields} ENDSTRUCTURE '
                         f'dst_row=STRUCTURE {dst_fields} ENDSTRUCTURE dst_t=PATH NODEDATA=dst_row ')
                prepare = "IF tag='GO' THEN wanted=2 ELSE wanted=1 ENDIF " if label == 'finite-string-cast' else ''
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO {prepare}WAIT FOR PAUSE PROGRAM[EVAL({selector})] '
                            f"{post} seen=published ENDUSING "
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    types + declaration + ' saved,seen,wanted,published,bad,unused,s:INTEGER',
                    f'ROUTINE build:dst_t VAR made:dst_t seed:src_row st:INTEGER BEGIN '
                    f'{seed} APPEND_NODE(made,seed,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'bounded-path-cast-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path=name.upper(), type=kind, value=supplied)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], [name.upper()])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_allows_editable_string_truncation_in_copy_path(self):
        main = self.module(
            'MAIN', 'APPEND_NODE(origin,s) origin[1].tally=2.75 origin[1].note=supplied '
                    "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    'USING build()[1] DO WAIT FOR PAUSE PROGRAM[tally] saved=note seen=published ENDUSING '
                    "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE src_row=STRUCTURE tally:REAL note:STRING[12] ENDSTRUCTURE '
            'dst_row=STRUCTURE tally:INTEGER note:STRING[5] ENDSTRUCTURE '
            'src_t=PATH NODEDATA=src_row dst_t=PATH NODEDATA=dst_row '
            'VAR origin:src_t supplied:STRING[12] saved:STRING[5] seen,published,bad,unused,s:INTEGER',
            'ROUTINE build:dst_t VAR copy:dst_t st:INTEGER BEGIN '
            'COPY_PATH(origin,0,0,copy,st,TRUE) RETURN copy END build',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        context = {'variables': [dict(program='MAIN', path='SUPPLIED', type=['STRING', 12], value='sequence9')]}
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True, context=context)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['SEEN'], values['SAVED'], values['ORIGIN']['nodes']),
                         (42, 'seque', [{'TALLY': 2.75, 'NOTE': 'sequence9'}]))

    def test_pause_wait_converts_editable_joint_axes_in_private_paths(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('pad', 'JOINTPOS1', 'JOINTPOS2', '', 'point[2]', True),
            ('zero-discard', 'JOINTPOS2', 'JOINTPOS1', 'origin[1].point[2]=0.0', 'point[1]', True),
            ('editable-discard', 'JOINTPOS2', 'JOINTPOS1', 'origin[1].point[2]=supplied', 'point[1]', False),
            ('nonzero-discard', 'JOINTPOS2', 'JOINTPOS1', 'origin[1].point[2]=1.0', 'point[1]', False),
            ('missing-discard', 'JOINTPOS2', 'JOINTPOS1', '', 'point[1]', False),
            ('outside-target-width', 'JOINTPOS1', 'JOINTPOS2', '', 'point[axis]', False),
        )
        for label, source_type, target_type, prepare, selected_axis, safe in cases:
            with self.subTest(label=label):
                if label == 'outside-target-width':
                    test_axis = 'axis=3 IF point[axis]<>0.0 THEN task=unused ENDIF '
                elif label == 'pad':
                    test_axis = 'IF point[2]<>0.0 THEN task=unused ENDIF '
                else:
                    test_axis = ''
                main = self.module(
                    'MAIN', 'APPEND_NODE(origin,s) origin[1].point[1]=supplied origin[1].tally=2 '
                            f"{prepare} RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO task=tally {test_axis}WAIT FOR PAUSE PROGRAM[task] '
                            f'seen=published kept=point[1] sampled={selected_axis} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE src_row=STRUCTURE point:{source_type} tally:INTEGER ENDSTRUCTURE '
                    f'dst_row=STRUCTURE point:{target_type} tally:INTEGER ENDSTRUCTURE '
                    'src_t=PATH NODEDATA=src_row dst_t=PATH NODEDATA=dst_row '
                    'VAR origin:src_t supplied,kept,sampled:REAL axis,task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t BEGIN RETURN origin END build',
                )
                target = self.folder / f'joint-field-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=12.25)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['KEPT'], values['SAMPLED']),
                                 (42, 12.25, 0.0 if label == 'pad' else 12.25))

    def test_pause_wait_converts_cartesian_fields_with_editable_translation(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('extend', 'XYZWPR', 'XYZWPREXT', 'point.x', '', 'point.x', 'point.ext1=0.0', True),
            ('to-position', 'XYZWPREXT', 'POSITION', 'point.x',
             'origin[1].point.ext1=supplied origin[1].point.ext2=0.0 origin[1].point.ext3=0.0',
             'point.location.x', 'point.location.y=2.0', True),
            ('from-position', 'POSITION', 'XYZWPR', 'point.location.x', '', 'point.x', 'point.r=90.0', True),
            ('missing-external-axis', 'XYZWPREXT', 'XYZWPR', 'point.x',
             'origin[1].point.ext1=supplied', 'point.x', 'point.r=90.0', False),
            ('missing-rotation', 'XYZWPR', 'XYZWPREXT', 'point.x', '', 'point.x', 'point.ext1=0.0', False),
        )
        for label, source_type, target_type, source_x, prepare, target_x, gate, safe in cases:
            with self.subTest(label=label):
                if label in ('missing-external-axis', 'missing-rotation'):
                    init = ('origin[1].point.y=2.0 origin[1].point.z=3.0 origin[1].point.w=0.0 '
                            'origin[1].point.p=0.0 origin[1].point.config_data=cfg')
                    if label == 'missing-external-axis':
                        init += ' origin[1].point.r=90.0'
                else:
                    init = 'origin[1].point=POS(1,2,3,0,0,90,cfg)'
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) APPEND_NODE(origin,s) "
                            f'{init} origin[1].{source_x}=supplied {prepare} origin[1].tally=2 '
                            "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {gate} THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved={target_x} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE src_row=STRUCTURE point:{source_type} tally:INTEGER ENDSTRUCTURE '
                    f'dst_row=STRUCTURE point:{target_type} tally:INTEGER ENDSTRUCTURE '
                    'src_t=PATH NODEDATA=src_row dst_t=PATH NODEDATA=dst_row '
                    'VAR origin:src_t cfg:CONFIG supplied,saved:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t VAR made:dst_t st:INTEGER BEGIN '
                    'COPY_PATH(origin,0,0,made,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'cartesian-field-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=-5.75)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, -5.75))

    def test_pause_wait_converts_initialized_editable_pose_angles(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('extend-yaw', 'XYZWPR', 'XYZWPREXT', 'r', 'point.ext3=0.0', 'point.r', 450.0, 90.0),
            ('to-basis', 'XYZWPREXT', 'POSITION', 'r', 'point.location.y=2.0', 'point.normal.y', -450.0, -1.0),
            ('from-extended', 'XYZWPREXT', 'XYZWPR', 'p', 'point.x=1.0', 'point.p', 450.0, 90.0),
            ('ambiguous-pitch', 'XYZWPR', 'XYZWPREXT', 'p', 'point.p=0.0', 'point.p', 450.0, None),
            ('ambiguous-basis', 'XYZWPR', 'POSITION', 'r', 'point.normal.y=0.0', 'point.normal.y', 450.0, None),
        )
        for label, source_type, target_type, angle, gate, sample, supplied, expected in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) APPEND_NODE(origin,s) "
                            'origin[1].point=POS(1,2,3,0,0,0,cfg) origin[1].tally=2 '
                            f'origin[1].point.{angle}=supplied '
                            "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {gate} THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved={sample} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE src_row=STRUCTURE point:{source_type} tally:INTEGER ENDSTRUCTURE '
                    f'dst_row=STRUCTURE point:{target_type} tally:INTEGER ENDSTRUCTURE '
                    'src_t=PATH NODEDATA=src_row dst_t=PATH NODEDATA=dst_row '
                    'VAR origin:src_t cfg:CONFIG supplied,saved:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t VAR made:dst_t st:INTEGER BEGIN '
                    'COPY_PATH(origin,0,0,made,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'editable-pose-angle-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=supplied)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if expected is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_projects_finite_pose_angle_choices(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('wrap', 'XYZWPREXT', '0', 'IF choose THEN seed.point.r=0.0 ELSE seed.point.r=360.0 ENDIF',
             'point.r=0.0', 'point.r', 0.0),
            ('basis', 'POSITION', '0', 'IF choose THEN angle=90 ELSE angle=-90 ENDIF seed.point.r=angle',
             '(point.normal.y=1.0) OR (point.normal.y=-1.0)', 'point.normal.y', -1.0),
            ('gimbal', 'XYZWPREXT', '90', 'IF choose THEN seed.point.r=90.0 ELSE seed.point.r=270.0 ENDIF',
             '(point.w=0.0) AND (point.p=90.0)', 'point.r', -90.0),
            ('varying-roll-and-yaw', 'XYZWPREXT', '0',
             'IF choose THEN seed.point.w=90.0 seed.point.r=90.0 '
             'ELSE seed.point.w=-90.0 seed.point.r=-90.0 ENDIF',
             'point.p=0.0', 'point.r', -90.0),
            ('different-yaws', 'XYZWPREXT', '0', 'IF choose THEN seed.point.r=0.0 ELSE seed.point.r=90.0 ENDIF',
             'point.r=0.0', 'point.r', None),
        )
        for label, target_type, pitch, prepare, gate, sample, expected in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {gate} THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved={sample} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE src_row=STRUCTURE point:XYZWPR tally:INTEGER ENDSTRUCTURE '
                    f'dst_row=STRUCTURE point:{target_type} tally:INTEGER ENDSTRUCTURE '
                    'dst_t=PATH NODEDATA=dst_row VAR cfg:CONFIG choose:BOOLEAN saved:REAL '
                    'task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t VAR made:dst_t seed:src_row st,angle:INTEGER BEGIN '
                    f'seed.point=POS(1,2,3,0,{pitch},0,cfg) seed.tally=2 {prepare} '
                    'APPEND_NODE(made,seed,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'finite-pose-angle-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if expected is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_round_trips_validated_position_with_editable_angles(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('translation', 'point.y=2.0', 90.0),
            ('ambiguous-yaw', 'point.r=0.0', None),
        )
        for label, gate, expected in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {gate} THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=point.r ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE src_row=STRUCTURE point:XYZWPR tally:INTEGER ENDSTRUCTURE '
                    'basis_row=STRUCTURE point:POSITION tally:INTEGER ENDSTRUCTURE '
                    'dst_row=STRUCTURE point:XYZWPREXT tally:INTEGER ENDSTRUCTURE '
                    'basis_t=PATH NODEDATA=basis_row dst_t=PATH NODEDATA=dst_row '
                    'VAR cfg:CONFIG supplied,saved:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t VAR seed:src_row mid:basis_t out:dst_t st:INTEGER BEGIN '
                    'seed.point=POS(1,2,3,0,0,0,cfg) seed.point.r=supplied seed.tally=2 '
                    'APPEND_NODE(mid,seed,st,TRUE) mid[1].point.location.x=5.0 '
                    'COPY_PATH(mid,0,0,out,st,TRUE) RETURN out END build',
                )
                target = self.folder / f'position-round-trip-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=450.0)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if expected is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_uses_correlated_position_bases_at_path_return(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        accepted = '(point.r=90.0) OR (point.r=-90.0)'
        cases = (
            ('both-yaws', False, accepted, True),
            ('both-local-yaws', True, accepted, True),
            ('one-yaw', False, 'point.r=90.0', False),
        )
        for label, local, gate, safe in cases:
            with self.subTest(label=label):
                record = 'seed' if local else 'mid[1]'
                select_basis = (
                    f'IF choose THEN {record}.point=POS(1,2,3,0,0,90,cfg) '
                    f'ELSE {record}.point=POS(1,2,3,0,0,-90,cfg) ENDIF '
                    f'{record}.point.config_data.cfg_flip=TRUE {record}.tally=2 '
                )
                init = '' if local else 'APPEND_NODE(mid,s) ' + select_basis
                builder = (
                    'ROUTINE build:dst_t VAR mid:basis_t seed:basis_row st:INTEGER BEGIN '
                    + select_basis + 'APPEND_NODE(mid,seed,st) RETURN mid END build'
                    if local else 'ROUTINE build:dst_t BEGIN RETURN mid END build'
                )
                main = self.module(
                    'MAIN', f"CNV_STR_CONF('N',cfg,s) {init} RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {gate} THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE basis_row=STRUCTURE point:POSITION tally:INTEGER ENDSTRUCTURE '
                    'dst_row=STRUCTURE point:XYZWPR tally:INTEGER ENDSTRUCTURE '
                    'basis_t=PATH NODEDATA=basis_row dst_t=PATH NODEDATA=dst_row '
                    'VAR mid:basis_t cfg:CONFIG choose:BOOLEAN task,seen,published,bad,unused,s:INTEGER',
                    builder,
                )
                target = self.folder / f'position-basis-choices-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['SEEN'], 42)

    def test_pause_wait_converts_local_pose_and_joint_assignments_before_path_append(self):
        main = self.module(
            'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    'USING build()[1] DO IF (point.x=5.0) AND (axes[2]=0.0) THEN task=tally '
                    'ELSE task=unused ENDIF WAIT FOR PAUSE PROGRAM[task] '
                    'seen=published yaw=point.r kept=axes[1] ENDUSING '
                    "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE point:XYZWPREXT axes:JOINTPOS2 tally:INTEGER ENDSTRUCTURE '
            'route_t=PATH NODEDATA=row_t VAR cfg:CONFIG supplied,yaw,kept:REAL '
            'task,seen,published,bad,unused,s:INTEGER',
            'ROUTINE build:route_t VAR pose:XYZWPR frame:POSITION joints:JOINTPOS1 '
            'seed:row_t out:route_t st:INTEGER BEGIN '
            'pose=POS(1,2,3,0,0,0,cfg) pose.r=supplied frame=pose frame.location.x=5.0 '
            'joints[1]=supplied seed.point=frame seed.axes=joints seed.tally=2 '
            'APPEND_NODE(out,seed,st) RETURN out END build',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=-450.0)]}
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True, context=context)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['SEEN'], values['YAW'], values['KEPT']), (42, -90.0, -450.0))

    def test_pause_wait_converts_editable_record_array_arguments_and_returns(self):
        cases = (
            ('argument', 'normalize', '1,2', '1,2', True),
            ('return', 'retype', '1,2', '1,2', True),
            ('mismatched-shape', 'retype', '2,1', '2,1', False),
        )
        for label, routine, shape, second, safe in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            "USING build()[1] DO IF tag='GO' THEN task=tally ELSE task=unused ENDIF "
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=sample ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE input_row=STRUCTURE tally:REAL tag:STRING[8] sample:INTEGER ENDSTRUCTURE '
                    'output_row=STRUCTURE sample:INTEGER tag:STRING[2] tally:SHORT ENDSTRUCTURE '
                    'output_line=ARRAY[2] OF output_row route_t=PATH NODEDATA=output_row '
                    'VAR supplied,seen,task,saved,published,bad,unused,s:INTEGER',
                    'ROUTINE normalize(rows:ARRAY OF output_line):ARRAY OF output_line BEGIN RETURN rows END normalize '
                    'ROUTINE retype(rows:ARRAY[*,*] OF input_row):ARRAY OF output_line BEGIN RETURN rows END retype '
                    f'ROUTINE build:route_t VAR incoming:ARRAY[{shape}] OF input_row '
                    'ready:ARRAY[1] OF output_line out:route_t st:INTEGER BEGIN '
                    "incoming[1,1].tally=1.5 incoming[1,1].tag='BAD' incoming[1,1].sample=9 "
                    f"incoming[{second}].tally=2.75 incoming[{second}].tag='GO tail' incoming[{second}].sample=supplied "
                    f'ready={routine}(incoming) APPEND_NODE(out,ready[1,2],st) RETURN out END build',
                )
                child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=24)]}
                target = self.folder / f'checked-record-array-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, 24))


    def test_pause_wait_converts_positional_arrays_in_local_builders(self):
        main = self.module(
            'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    'USING build()[1] DO IF point.ext1=0.0 THEN task=tally ELSE task=unused ENDIF '
                    'WAIT FOR PAUSE PROGRAM[task] seen=published saved=point.r ENDUSING '
                    "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE point:XYZWPREXT tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
            'VAR cfg:CONFIG supplied,saved:REAL task,seen,published,bad,unused,s:INTEGER',
            'ROUTINE build:route_t VAR incoming:ARRAY[2] OF XYZWPR bases:ARRAY[2] OF POSITION '
            'outgoing:ARRAY[2] OF XYZWPREXT seed:row_t out:route_t st:INTEGER BEGIN '
            'incoming[1]=POS(1,2,3,0,0,0,cfg) incoming[2]=incoming[1] incoming[2].r=supplied '
            'bases=incoming bases[2].location.y=5.0 outgoing=bases '
            'seed.point=outgoing[2] seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=-450.0)]}
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True, context=context)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['SEEN'], values['SAVED']), (42, -90.0))

    def test_pause_wait_checks_numeric_and_string_arrays_in_local_builders(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('bounded', '(supplied AND 7)', True),
            ('unchecked', 'supplied', False),
            ('short-sentinel', '(supplied AND 1)+32766', False),
        )
        for label, operand, safe in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            "USING build()[1] DO IF tag='REA' THEN task=tally ELSE task=unused ENDIF "
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=sample saved_text=note ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE tag:STRING[3] note:STRING[3] tally:SHORT sample:SHORT ENDSTRUCTURE '
                    'route_t=PATH NODEDATA=row_t VAR supplied,task,seen,published,bad,unused,s,saved:INTEGER '
                    'supplied_text:STRING[8] saved_text:STRING[3]',
                    'ROUTINE build:route_t VAR incoming:ARRAY[2] OF INTEGER small:ARRAY[2] OF SHORT '
                    'texts:ARRAY[2] OF STRING[8] trimmed:ARRAY[2] OF STRING[3] '
                    'seed:row_t out:route_t st:INTEGER BEGIN '
                    f'incoming[1]=2 incoming[2]={operand} small=incoming '
                    "texts[1]='READY' texts[2]=supplied_text trimmed=texts "
                    'seed.tally=small[1] seed.sample=small[2] seed.tag=trimmed[1] seed.note=trimmed[2] '
                    'APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'checked-array-cast-{label}.run.json'
                context = {'variables': [
                    dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=11),
                    dict(program='MAIN', path='SUPPLIED_TEXT', type=['STRING', 8], value='sample7'),
                ]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED', 'SUPPLIED_TEXT'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED'], values['SAVED_TEXT']), (42, 3, 'sam'))

    def test_pause_wait_checks_unchanged_config_fields_during_record_conversion(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                turn = '(supplied AND 7)' if bounded else 'supplied'
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO WAIT FOR PAUSE PROGRAM[tally] '
                            'seen=published saved=orientation.cfg_turn_no1 ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE source_t=STRUCTURE orientation:CONFIG tally:REAL ENDSTRUCTURE '
                    'destination_t=STRUCTURE orientation:CONFIG tally:INTEGER ENDSTRUCTURE '
                    'route_t=PATH NODEDATA=destination_t VAR cfg:CONFIG '
                    'supplied,seen,published,saved,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR src:source_t dst:destination_t out:route_t st:INTEGER BEGIN '
                    f'src.orientation=cfg src.orientation.cfg_turn_no1={turn} src.tally=2.5 '
                    'dst=src APPEND_NODE(out,dst,st) RETURN out END build',
                )
                target = self.folder / f'checked-config-copy-{bounded}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=3)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not bounded:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, 3))

    def test_pause_wait_bridges_editable_extended_pose_records_in_both_directions(self):
        main = self.module(
            'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    'USING build()[1] DO IF point.y=2.0 THEN task=tally ELSE task=unused ENDIF '
                    'WAIT FOR PAUSE PROGRAM[task] seen=published saved=point.x external=point.ext1 ENDUSING '
                    "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE pose_record=STRUCTURE ext3:REAL x:REAL y:REAL z:REAL w:REAL p:REAL r:REAL '
            'config_data:CONFIG ext1:REAL ext2:REAL ENDSTRUCTURE '
            'row_t=STRUCTURE point:XYZWPREXT tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
            'VAR cfg:CONFIG supplied,saved,external:REAL task,seen,published,bad,unused,s:INTEGER',
            'ROUTINE build:route_t VAR pose:XYZWPREXT raw:pose_record seed:row_t out:route_t st:INTEGER BEGIN '
            'pose=POS(1,2,3,0,0,0,cfg) pose.x=supplied pose.ext1=supplied raw=pose '
            'seed.point=raw seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=-6.5)]}
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True, context=context)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['SEEN'], values['SAVED'], values['EXTERNAL']), (42, -6.5, -6.5))

    def test_pause_wait_bridges_position_records_only_with_a_valid_basis(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('editable-translation', '', 1.25, False, True, True),
            ('bounded-basis', 'IF choose THEN raw.normal.x=1.0 ELSE raw.normal.x=1.0000000001 ENDIF',
             1.25, True, True, True),
            ('editable-basis', 'raw.normal.x=supplied', 1.0, False, False, False),
            ('reflection', 'raw.normal.x=-1.0', 1.25, False, False, False),
            ('possible-reflection', 'IF choose THEN raw.normal.x=-1.0 ELSE raw.normal.x=1.0 ENDIF',
             1.25, True, False, False),
            ('missing-basis', 'raw.approach=blank', 1.25, False, False, False),
        )
        for label, change, supplied, uses_choice, round_trip, safe in cases:
            with self.subTest(label=label):
                result_type = 'route_t' if round_trip else 'basis_t'
                finish = 'COPY_PATH(mid,0,0,out,st,TRUE) RETURN out' if round_trip else 'RETURN mid'
                gate = 'point.r=0.0' if round_trip else 'point.location.y=2.0'
                saved_x = 'point.x' if round_trip else 'point.location.x'
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {gate} THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved={saved_x} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE xyz_row=STRUCTURE x:REAL y:REAL z:REAL ENDSTRUCTURE '
                    'position_row=STRUCTURE normal:xyz_row orient:xyz_row approach:xyz_row '
                    'location:xyz_row config_data:CONFIG ENDSTRUCTURE '
                    'basis_row=STRUCTURE point:POSITION tally:INTEGER ENDSTRUCTURE '
                    'euler_row=STRUCTURE point:XYZWPR tally:INTEGER ENDSTRUCTURE '
                    'basis_t=PATH NODEDATA=basis_row route_t=PATH NODEDATA=euler_row '
                    'VAR cfg:CONFIG choose:BOOLEAN supplied,saved:REAL task,seen,published,bad,unused,s:INTEGER',
                    f'ROUTINE build:{result_type} VAR frame:POSITION raw:position_row blank:xyz_row '
                    'seed:basis_row mid:basis_t out:route_t st:INTEGER BEGIN '
                    f'frame=POS(1,2,3,0,0,0,cfg) raw=frame raw.location.x=supplied {change} '
                    'seed.point=raw seed.tally=2 APPEND_NODE(mid,seed,st) '
                    f'{finish} END build',
                )
                target = self.folder / f'checked-position-bridge-{label}.run.json'
                inputs = [dict(program='MAIN', path='SUPPLIED', type='REAL', value=supplied)]
                if uses_choice:
                    inputs.append(dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False))
                context = {'variables': inputs}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']],
                                 ['CHOOSE', 'SUPPLIED'] if uses_choice else ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, supplied))

    def test_pause_wait_checks_config_turns_in_both_record_bridge_directions(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('bounded', 'raw=cfg raw.cfg_turn_no1=(supplied AND 7) built=raw raw=built', True),
            ('unproved-destination', 'raw=cfg raw.cfg_turn_no1=supplied built=raw raw=built', False),
            ('unproved-source', 'built=cfg built.cfg_turn_no1=supplied raw=built', False),
        )
        for label, prepare, safe in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO WAIT FOR PAUSE PROGRAM[tally] '
                            'seen=published saved=orientation.cfg_turn_no1 ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE config_row=STRUCTURE cfg_turn_no1:INTEGER cfg_turn_no2:INTEGER cfg_turn_no3:INTEGER '
                    'cfg_flip:BOOLEAN cfg_left:BOOLEAN cfg_up:BOOLEAN cfg_front:BOOLEAN ENDSTRUCTURE '
                    'row_t=STRUCTURE orientation:config_row tally:INTEGER ENDSTRUCTURE '
                    'route_t=PATH NODEDATA=row_t VAR cfg:CONFIG supplied,seen,published,saved,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR raw:config_row built:CONFIG seed:row_t out:route_t st:INTEGER BEGIN '
                    f'{prepare} seed.orientation=raw seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'checked-config-bridge-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=13)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, 5))

    def test_pause_wait_captures_editable_vec_constructor_components(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('editable', 'sample=supplied', 'point.y=2.0', -1.75, ['SUPPLIED']),
            ('finite', 'IF choose THEN sample=1.0 ELSE sample=2.0 ENDIF',
             '(point.x=1.0) OR (point.x=2.0)', 2.0, ['CHOOSE']),
        )
        for label, init, guard, saved, inputs in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {guard} THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published kept=point.x ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE point:VECTOR tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR choose:BOOLEAN supplied,kept:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR sample:REAL seed:row_t out:route_t st:INTEGER BEGIN '
                    f'{init} seed.point=VEC(sample,2,3) seed.tally=2 '
                    'APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'vec-operands-{label}.run.json'
                context = {'variables': [
                    dict(program='MAIN', path='SUPPLIED', type='REAL', value=-1.75),
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
                ]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], inputs)
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['KEPT']), (42, saved))

    def test_pause_wait_checks_editable_pos_constructor_operands(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('standard', '(supplied AND 255)', '(supplied AND 7)', '(supplied AND 7)-8', False, True),
            ('external-axes', '(supplied AND 255)', '(supplied AND 7)', '(supplied AND 7)-8', True, True),
            ('unproved-translation', 'supplied', '(supplied AND 7)', '(supplied AND 7)-8', False, False),
            ('unproved-angle', '(supplied AND 255)', '(supplied AND 255)', '(supplied AND 7)-8', True, False),
            ('unproved-config', '(supplied AND 255)', '(supplied AND 7)', 'supplied', True, False),
        )
        for label, x, yaw, turn, extended, safe in cases:
            with self.subTest(label=label):
                schema = 'XYZWPREXT' if extended else 'XYZWPR'
                axes = ',external,0,0' if extended else ''
                save_axis = 'kept_axis=point.ext1 ' if extended else ''
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO IF (point.y=2.0) AND (point.config_data.cfg_turn_no1<0) '
                            'THEN task=tally ELSE task=unused ENDIF WAIT FOR PAUSE PROGRAM[task] '
                            f'seen=published kept_x=point.x kept_yaw=point.r {save_axis}'
                            'kept_flip=point.config_data.cfg_flip ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE row_t=STRUCTURE point:{schema} tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR cfg:CONFIG toggle,kept_flip:BOOLEAN external,kept_x,kept_yaw,kept_axis:REAL '
                    'supplied,task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR pose_cfg:CONFIG seed:row_t out:route_t st:INTEGER BEGIN '
                    f'pose_cfg=cfg pose_cfg.cfg_turn_no1={turn} pose_cfg.cfg_flip=toggle '
                    f'seed.point=POS({x},2,3,0,0,{yaw},pose_cfg{axes}) seed.tally=2 '
                    'APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'pos-operands-{label}.run.json'
                context = {'variables': [
                    dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=5),
                    dict(program='MAIN', path='EXTERNAL', type='REAL', value=-640.5),
                    dict(program='MAIN', path='TOGGLE', type='BOOLEAN', value=True),
                ]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                expected_inputs = ['EXTERNAL', 'SUPPLIED', 'TOGGLE'] if extended else ['SUPPLIED', 'TOGGLE']
                self.assertEqual([row['path'] for row in report['inputs']], expected_inputs)
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['KEPT_X'], values['KEPT_YAW'], values['KEPT_FLIP']),
                                 (42, 5.0, 5.0, True))
                if extended:
                    self.assertEqual(values['KEPT_AXIS'], -640.5)

    def test_pause_wait_reads_orientation_vectors_with_editable_pose_fields(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('approach', 'seed.axis=APPROACH(pose)', 'axis.z=1.0', 'axis.z', 1.0),
            ('orient', 'frame=pose seed.axis=ORIENT(frame)',
             '(axis.x=-1.0) OR (axis.x=1.0)', 'axis.x', 1.0),
            ('uncertain-orient', 'frame=pose seed.axis=ORIENT(frame)', 'axis.x=1.0', 'axis.x', None),
            ('invalid-config', 'pose.config_data.cfg_turn_no1=9 seed.axis=APPROACH(pose)',
             'axis.z=1.0', 'axis.z', None),
        )
        for label, compute, guard, sample, expected in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {guard} THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved={sample} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE axis:VECTOR tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR cfg:CONFIG choose:BOOLEAN supplied,saved:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR pose:XYZWPREXT frame:POSITION seed:row_t out:route_t st:INTEGER BEGIN '
                    'pose=POS(1,2,3,0,0,0,cfg,supplied,0,0) pose.x=supplied '
                    f'IF choose THEN pose.r=90.0 ELSE pose.r=270.0 ENDIF {compute} '
                    'seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'checked-axis-{label}.run.json'
                context = {'variables': [
                    dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False),
                    dict(program='MAIN', path='SUPPLIED', type='REAL', value=5.5),
                ]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if expected is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE', 'SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_extracts_editable_unpos_components_in_a_private_builder(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('dropping-axes', 'XYZWPREXT', 'pose=POS(1,2,3,0,0,0,cfg,external,0,0) pose.r=supplied',
             'pose', False, -450.0, 0.0),
            ('padding-axes', 'XYZWPR', 'pose=POS(1,2,3,0,0,0,cfg) pose.r=supplied',
             'pose', True, -450.0, 0.0),
            ('using-axes', 'XYZWPREXT', 'pose=POS(1,2,3,0,0,0,cfg,external,0,0) pose.r=supplied',
             'pose', True, -450.0, 7.5),
            ('basis', 'XYZWPR', 'pose=POS(1,2,3,0,0,0,cfg) pose.r=supplied frame=pose',
             'frame', True, -90.0, 0.0),
            ('missing-axis', 'XYZWPREXT', 'pose.x=1.0 pose.y=2.0 pose.z=3.0 pose.w=0.0 pose.p=0.0 '
             'pose.r=supplied pose.config_data=cfg pose.ext1=external pose.ext2=0.0',
             'pose', False, None, 0.0),
            ('overlapping-outputs', 'XYZWPR', 'pose=POS(1,2,3,0,0,0,cfg) pose.r=supplied i=1 j=1',
             'pose', False, None, 0.0),
        )
        for label, schema, setup, operand, axes, yaw, external in cases:
            with self.subTest(label=label):
                axis_outputs = ',seed.ext,other1,other2' if axes else ''
                set_axis = '' if axes else 'seed.ext=0.0'
                if label == 'overlapping-outputs':
                    first_outputs = 'xy[i],xy[j]'
                    set_axis += ' seed.marker=2.0'
                else:
                    first_outputs = 'x,seed.marker'
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO IF marker=2.0 THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published kept_yaw=yaw kept_axis=ext ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE marker:REAL yaw:REAL ext:REAL setting:CONFIG tally:INTEGER ENDSTRUCTURE '
                    'route_t=PATH NODEDATA=row_t VAR cfg:CONFIG supplied,external,kept_yaw,kept_axis:REAL '
                    'task,seen,published,bad,unused,s:INTEGER',
                    f'ROUTINE build:route_t VAR pose:{schema} frame:POSITION seed:row_t out:route_t st,i,j:INTEGER '
                    f'xy:ARRAY[2] OF REAL x,z,w,p,other1,other2:REAL BEGIN {setup} '
                    f'UNPOS({operand},{first_outputs},z,w,p,seed.yaw,seed.setting{axis_outputs}) '
                    f'{set_axis} seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'checked-unpos-{label}.run.json'
                context = {'variables': [
                    dict(program='MAIN', path='SUPPLIED', type='REAL', value=-450.0),
                    dict(program='MAIN', path='EXTERNAL', type='REAL', value=7.5),
                ]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if yaw is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                expected = ['EXTERNAL', 'SUPPLIED'] if schema == 'XYZWPREXT' else ['SUPPLIED']
                self.assertEqual([row['path'] for row in report['inputs']], expected)
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['KEPT_YAW'], values['KEPT_AXIS']), (42, yaw, external))

    def test_pause_wait_evaluates_finite_inverse_composition_and_mirror(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('inverse-position', 'XYZWPR',
             'left_pose=POS(1,2,3,0,0,0,cfg) IF choose THEN left_pose.r=90.0 ELSE left_pose.r=270.0 ENDIF '
             'basis=left_pose seed.point=INV(basis)', '(point.r=90.0) OR (point.r=-90.0)', 'point.r', 90.0),
            ('compose', 'XYZWPR',
             'left_pose=POS(1,2,3,0,0,90,cfg) right_pose=POS(0,0,0,0,0,0,cfg) '
             'IF choose THEN right_pose.x=20.0 ELSE right_pose.x=40.0 ENDIF seed.point=left_pose:right_pose',
             '(point.y=22.0) OR (point.y=42.0)', 'point.y', 42.0),
            ('compose-possible-overflow', 'XYZWPR',
             'left_pose=POS(0,2,3,0,0,0,cfg) right_pose=POS(0,0,0,0,0,0,cfg) '
             'left_pose.x=1.7E+308 IF choose THEN right_pose.x=1.7E+308 ELSE right_pose.x=-1.7E+308 ENDIF '
             'seed.point=left_pose:right_pose',
             'point.y=2.0', 'point.y', None),
            ('mirror', 'XYZWPREXT',
             'left_pose=POS(1,2,3,0,0,90,cfg) right_pose=POS(0,0,0,0,0,0,cfg) '
             'seed.point=MIRROR(left_pose,right_pose,choose)',
             '(point.y=-2.0) AND ((point.r=90.0) OR (point.r=-90.0))', 'point.r', 90.0),
            ('mirror-unknown-guard', 'XYZWPREXT',
             'left_pose=POS(1,2,3,0,0,90,cfg) right_pose=POS(0,0,0,0,0,0,cfg) '
             'seed.point=MIRROR(left_pose,right_pose,choose)',
             'point.r=90.0', 'point.r', None),
        )
        for label, schema, build, guard, sample, expected in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {guard} THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved={sample} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE row_t=STRUCTURE point:{schema} tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR cfg:CONFIG choose:BOOLEAN saved:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR left_pose,right_pose:XYZWPR basis:POSITION '
                    f'seed:row_t out:route_t st:INTEGER BEGIN {build} '
                    'seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'checked-transform-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if expected is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_checks_all_finite_frame_constructor_points(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (('valid', '20.0', True), ('possible-degeneracy', '0.0', False))
        for label, alternate, safe in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO IF point.r=0.0 THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=point.x ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE row_t=STRUCTURE point:XYZWPR tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR cfg:CONFIG choose:BOOLEAN saved:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR first,second,third:VECTOR span:REAL seed:row_t out:route_t st:INTEGER BEGIN '
                    f'IF choose THEN span={alternate} ELSE span=40.0 ENDIF '
                    'first=VEC(3,0,0) second=VEC(3,0,0) second.x=span third=VEC(3,20,0) '
                    'seed.point=FRAME(first,second,third,cfg) seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'checked-frame-points-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=False)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['CHOOSE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, 3.0))

    def test_pause_wait_inverts_a_vector_with_an_editable_component(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    'USING build()[1] DO IF shift.y=-2.0 THEN task=tally ELSE task=unused ENDIF '
                    'WAIT FOR PAUSE PROGRAM[task] seen=published saved=shift.x ENDUSING '
                    "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE shift:VECTOR tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
            'VAR supplied,saved:REAL task,seen,published,bad,unused,s:INTEGER',
            'ROUTINE build:route_t VAR seed:row_t out:route_t st:INTEGER BEGIN '
            'seed.shift=INV(VEC(supplied,2,3)) seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=-2.5)]}
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True, context=context)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['SEEN'], values['SAVED']), (42, 2.5))

    def test_pause_wait_projects_safe_editable_pose_translations(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('inverse', 'XYZWPREXT',
             'first=POS(1,2,3,0,0,90,cfg,supplied,0,0) first.x=supplied seed.point=INV(first)',
             'point.x=-2.0', 'point.y', 'point.ext1', True),
            ('compose', 'XYZWPREXT',
             'first=POS(0,0,0,0,0,90,cfg,0,0,0) second=POS(0,2,3,0,0,0,cfg,supplied,0,0) '
             'second.x=supplied seed.point=first:second',
             'point.x=-2.0', 'point.y', 'point.ext1', True),
            ('vector-frame', 'XYZWPREXT',
             'offset=VEC(supplied,0,0) second=POS(0,2,3,0,0,0,cfg,supplied,0,0) '
             'seed.point=offset:second',
             'point.y=2.0', 'point.x', 'point.ext1', True),
            ('position-and-vector', 'VECTOR',
             'first=POS(0,0,0,0,0,90,cfg,0,0,0) basis=first offset=VEC(supplied,2,3) '
             'seed.point=basis:offset',
             'point.x=-2.0', 'point.y', 'point.y', True),
            ('possible-addition-overflow', 'XYZWPREXT',
             'first=POS(0,0,0,0,0,90,cfg,0,0,0) first.y=1.0E+308 '
             'second=POS(0,2,3,0,0,0,cfg,supplied,0,0) second.x=supplied seed.point=first:second',
             'point.x=-2.0', 'point.y', 'point.ext1', False),
            ('possible-inverse-overflow', 'XYZWPREXT',
             'first=POS(1,2,3,0,0,45,cfg,supplied,0,0) first.x=supplied first.y=supplied '
             'seed.point=INV(first)',
             'point.z=-3.0', 'point.y', 'point.ext1', False),
        )
        for label, schema, build, guard, sample, axis, safe in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {guard} THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved={sample} saved_axis={axis} ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE row_t=STRUCTURE point:{schema} tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR cfg:CONFIG supplied,saved,saved_axis:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR first,second:XYZWPREXT basis:POSITION offset:VECTOR '
                    'seed:row_t out:route_t st:INTEGER '
                    f'BEGIN {build} seed.tally=2 APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'editable-translation-{label}.run.json'
                supplied = 1.7976931348623157e308 if safe else 5.5
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=supplied)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED'], values['SAVED_AXIS']),
                                 (42, supplied, supplied))

    def test_pause_wait_uses_bounded_pose_translations_and_real_record_casts(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('rotation', 45, '', '(combined.y-2.0)*0.5', '(point.x<200.0) AND (-point.x<50.0)', 27),
            ('inverse', 90, 'combined=INV(combined)', 'combined.y', 'point.x/2.0<0.0', -36),
            ('joined-range', 90, '', 'combined.y', 'point.x<0.0', 13),
            ('overlapping-guard', 45, '', 'combined.y', 'point.x<3.0', None),
            ('possible-zero-divisor', 90, '', 'combined.y/(supplied AND 1)', 'point.x<0.0', None),
            ('possible-product-overflow', 90, '', 'combined.y', 'point.x*1.0E+308<0.0', None),
            ('possible-short-sentinel', 45, '', '(supplied AND 1)+32766', 'point.x<200.0', None),
            ('possible-short-overflow', 90, '', '(supplied AND 3)+32765', 'point.x<0.0', None),
        )
        for label, angle, extra, sample, guard, expected in cases:
            with self.subTest(label=label):
                branch = 'IF (supplied AND 1)=1 THEN x_val=11.0 ENDIF ' if label == 'joined-range' else ''
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {guard} THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=sample ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE source_row=STRUCTURE point:XYZWPR sample:REAL tally:INTEGER ENDSTRUCTURE '
                    'target_row=STRUCTURE point:XYZWPR sample:SHORT tally:INTEGER ENDSTRUCTURE '
                    'route_t=PATH NODEDATA=target_row '
                    'VAR cfg:CONFIG supplied,task,seen,published,saved,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR left_pose,right_pose,combined:XYZWPR x_val,y_val:REAL '
                    'seed:source_row out:route_t st:INTEGER BEGIN '
                    f'x_val=(supplied AND 255)+5 y_val=(supplied AND 63)+2 {branch}'
                    f'left_pose=POS(1,2,3,0,0,{angle},cfg) right_pose=POS(x_val,y_val,0,0,0,0,cfg) '
                    f'combined=left_pose:right_pose {extra} seed.point=combined seed.sample={sample} seed.tally=2 '
                    'APPEND_NODE(out,seed,st,TRUE) RETURN out END build',
                )
                target = self.folder / f'bounded-translation-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=35)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if expected is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_uses_checked_numeric_functions_and_scalar_narrowing(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('root', 'SQRT((supplied AND 255)+1)*10.0', 'converted=narrow(raw)', 'SHORT',
             '(sample>=10) AND (sample<=160)', 31, 9),
            ('log', 'LN((supplied AND 255)+1.0)*10.0', 'converted=raw', 'SHORT',
             '(sample>=0) AND (sample<56)', 23, 9),
            ('exp', 'EXP(((supplied AND 63)+1)/100.0)', 'converted=adapt(raw)', 'SHORT', 'sample=1', 1, 9),
            ('sine-choices', 'SIN(supplied AND 1)*1000.0', 'converted=raw', 'SHORT',
             '(sample>=0) AND (sample<=18)', 17, 9),
            ('round', 'ROUND((supplied AND 255)+0.5)', 'converted=ROUND(raw+0.5)', 'INTEGER',
             '(sample>=0) AND (sample<=256)', 10, 9),
            ('truncate', '(supplied AND 255)/10.0-0.75', 'converted=TRUNC(raw)', 'INTEGER',
             '(sample>=0) AND (sample<25)', 0, 9),
            ('byte', '(supplied AND 255)-0.75', 'converted=raw', 'BYTE',
             '(sample>=0) AND (sample<255)', 8, 9),
            ('negative-root', 'SQRT((supplied AND 255)-1)', 'converted=raw', 'SHORT', 'sample>=0', None, 9),
            ('nonpositive-log', 'LN(supplied AND 255)', 'converted=raw', 'SHORT', 'sample>=0', None, 9),
            ('exp-overflow', 'EXP(supplied AND 1023)', 'converted=raw', 'SHORT', 'sample>=0', None, 9),
            ('possible-tangent-pole', 'TAN((supplied AND 1)+89)', 'converted=raw', 'SHORT', 'sample>=0', None, 8),
            ('reserved-round', '(supplied AND 1)+2147483646.5', 'converted=ROUND(raw)', 'INTEGER',
             'sample>=0', None, 8),
            ('short-sentinel', '(supplied AND 1)+32766.9', 'converted=adapt(raw)', 'SHORT',
             'sample>=0', None, 8),
            ('byte-overflow', '(supplied AND 1)+255.75', 'converted=raw', 'BYTE', 'sample>=0', None, 8),
        )
        for label, expression, convert, schema, guard, expected, supplied in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {guard} THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=sample ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE row_t=STRUCTURE sample:{schema} tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR supplied,task,seen,published,saved,bad,unused,s:INTEGER',
                    'ROUTINE narrow(value:SHORT):SHORT BEGIN RETURN value END narrow '
                    'ROUTINE adapt(value:REAL):SHORT BEGIN RETURN value END adapt '
                    f'ROUTINE build:route_t VAR raw:REAL converted:{schema} seed:row_t out:route_t st:INTEGER BEGIN '
                    f'raw={expression} {convert} seed.sample=converted seed.tally=2 '
                    'APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'numeric-range-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if expected is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, expected))

    def test_pause_wait_preserves_an_editable_explicit_frame_origin(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('vector-origin', 'XYZWPR', 'origin=VEC(supplied,4,5)', 'origin,cfg', True),
            ('extended-origin', 'XYZWPREXT', 'origin_pose=POS(0,4,5,0,0,0,cfg,supplied,0,0) origin_pose.x=supplied',
             'origin_pose', True),
            ('degenerate-frame', 'XYZWPR', 'second=VEC(1,0,0) origin=VEC(supplied,4,5)', 'origin,cfg', False),
        )
        for label, schema, prepare, arguments, safe in cases:
            with self.subTest(label=label):
                read_axis = 'saved_axis=point.ext1 ' if schema == 'XYZWPREXT' else ''
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO IF (point.y=4.0) AND (point.r=0.0) '
                            'THEN task=tally ELSE task=unused ENDIF '
                            f'WAIT FOR PAUSE PROGRAM[task] seen=published saved=point.x {read_axis}ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    f'TYPE row_t=STRUCTURE point:{schema} tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
                    'VAR cfg:CONFIG supplied,saved,saved_axis:REAL task,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:route_t VAR first,second,third,origin:VECTOR origin_pose:XYZWPREXT '
                    'seed:row_t out:route_t st:INTEGER BEGIN '
                    f'first=VEC(0,0,0) second=VEC(20,0,0) third=VEC(0,20,0) {prepare} '
                    f'seed.point=FRAME(first,second,third,{arguments}) seed.tally=2 '
                    'APPEND_NODE(out,seed,st) RETURN out END build',
                )
                target = self.folder / f'editable-frame-origin-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='REAL', value=-6.25)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, -6.25))
                if schema == 'XYZWPREXT':
                    self.assertEqual(values['SAVED_AXIS'], -6.25)

    def test_pause_wait_converts_only_in_range_config_word_fields(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('bounded-both', '(supplied AND 255)', '(supplied AND 7)', True),
            ('unproved-word', 'supplied', '(supplied AND 7)', False),
            ('unproved-turn', '(supplied AND 255)', 'supplied', False),
        )
        for label, word, turn, safe in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO WAIT FOR PAUSE PROGRAM[tally] '
                            'seen=published encoded=cfg decoded=word.cfg_turn_no1 ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE src_row=STRUCTURE word:INTEGER cfg:CONFIG tally:INTEGER ENDSTRUCTURE '
                    'dst_row=STRUCTURE word:CONFIG cfg:INTEGER tally:INTEGER ENDSTRUCTURE '
                    'dst_t=PATH NODEDATA=dst_row '
                    'VAR supplied,seen,published,encoded,decoded,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t VAR made:dst_t seed:src_row st:INTEGER BEGIN '
                    f'seed.tally=2 seed.word={word} seed.cfg.cfg_turn_no1={turn} '
                    'seed.cfg.cfg_turn_no2=0 seed.cfg.cfg_turn_no3=0 seed.cfg.cfg_flip=FALSE '
                    'seed.cfg.cfg_left=FALSE seed.cfg.cfg_up=FALSE seed.cfg.cfg_front=FALSE '
                    'APPEND_NODE(made,seed,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'config-field-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=255)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not safe:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['ENCODED'], values['DECODED']), (42, 7, -1))

    def test_pause_wait_uses_decoded_config_fields_in_guards(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('fixed-flags', 'seed.word=(supplied AND 255)', '(NOT word.cfg_flip) AND (NOT word.cfg_front)', -1),
            ('signed-nibble', 'seed.word=(supplied AND 1)+7',
             '(word.cfg_turn_no1=7) OR (word.cfg_turn_no1=-8)', -8),
            ('separate-word-choices', 'IF (supplied AND 1)=1 THEN seed.word=15 ELSE seed.word=7 ENDIF',
             '(word.cfg_turn_no1=7) OR (word.cfg_turn_no1=-1)', -1),
        )
        for label, prepare, gate, decoded in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF {gate} THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=word.cfg_turn_no1 ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE src_row=STRUCTURE word:INTEGER tally:INTEGER ENDSTRUCTURE '
                    'dst_row=STRUCTURE word:CONFIG tally:INTEGER ENDSTRUCTURE '
                    'dst_t=PATH NODEDATA=dst_row VAR supplied,task,saved,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t VAR made:dst_t seed:src_row st:INTEGER BEGIN '
                    f'{prepare} seed.tally=2 APPEND_NODE(made,seed,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'decoded-config-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=255)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, decoded))

    def test_pause_wait_encodes_config_to_proven_byte_and_short_words(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        cases = (
            ('byte', 'BYTE', '(supplied AND 7)-8', -1, 0, 'FALSE', 255, 255),
            ('byte-interval', 'BYTE', '(supplied AND 7)', '(supplied AND 7)', 0, 'FALSE', 119, 119),
            ('byte-interval-ambiguous', 'BYTE', '(supplied AND 7)', '(supplied AND 7)', 0, 'FALSE', 118, None),
            ('short', 'SHORT', '(supplied AND 7)-8', -1, -1, 'FALSE', 32767, 4095),
            ('short-high-bits', 'SHORT', '(supplied AND 7)', -1, -1, 'TRUE', 32766, 32759),
            ('short-sentinel', 'SHORT', '(supplied AND 7)-8', -1, -1, 'TRUE', 32766, None),
            ('byte-overflow', 'BYTE', '(supplied AND 7)-8', -1, 1, 'FALSE', 255, None),
        )
        for label, word_type, low_turn, middle_turn, high_turn, flags, upper, encoded in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'USING build()[1] DO IF (tally=2) AND (word<={upper}) THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=word ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE src_row=STRUCTURE word:CONFIG tally:INTEGER ENDSTRUCTURE '
                    f'dst_row=STRUCTURE word:{word_type} tally:INTEGER ENDSTRUCTURE '
                    'dst_t=PATH NODEDATA=dst_row VAR supplied,task,saved,seen,published,bad,unused,s:INTEGER',
                    'ROUTINE build:dst_t VAR made:dst_t seed:src_row st:INTEGER BEGIN '
                    f'seed.word.cfg_turn_no1={low_turn} seed.word.cfg_turn_no2={middle_turn} '
                    f'seed.word.cfg_turn_no3={high_turn} seed.word.cfg_flip={flags} '
                    f'seed.word.cfg_left={flags} seed.word.cfg_up={flags} seed.word.cfg_front=FALSE '
                    'seed.tally=2 APPEND_NODE(made,seed,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'encoded-config-{label}.run.json'
                context = {'variables': [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=255)]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if encoded is None:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED']), (42, encoded))

    def test_pause_wait_preserves_editable_config_in_cartesian_conversion(self):
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                turn = '(supplied AND 7)-8' if bounded else 'supplied'
                main = self.module(
                    'MAIN', "CNV_STR_CONF('N',cfg,s) APPEND_NODE(origin,s) "
                            'origin[1].point=POS(1,2,3,0,0,90,cfg) origin[1].tally=2 '
                            f'origin[1].point.config_data.cfg_turn_no1={turn} '
                            'origin[1].point.config_data.cfg_flip=toggle '
                            "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO IF point.config_data.cfg_turn_no1<0 '
                            'THEN task=tally ELSE task=unused ENDIF '
                            'WAIT FOR PAUSE PROGRAM[task] seen=published saved=point.config_data.cfg_turn_no1 '
                            'saved_flip=point.config_data.cfg_flip ENDUSING '
                            "IF seen<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'TYPE src_row=STRUCTURE point:XYZWPR tally:INTEGER ENDSTRUCTURE '
                    'dst_row=STRUCTURE point:POSITION tally:INTEGER ENDSTRUCTURE '
                    'src_t=PATH NODEDATA=src_row dst_t=PATH NODEDATA=dst_row '
                    'VAR origin:src_t cfg:CONFIG supplied,task,seen,saved,published,bad,unused,s:INTEGER '
                    'toggle,saved_flip:BOOLEAN',
                    'ROUTINE build:dst_t VAR made:dst_t st:INTEGER BEGIN '
                    'COPY_PATH(origin,0,0,made,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'cartesian-config-{bounded}.run.json'
                context = {'variables': [
                    dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=255),
                    dict(program='MAIN', path='TOGGLE', type='BOOLEAN', value=True),
                ]}
                doc = create_project_document([main, child], target, entry='MAIN', discover=True, context=context)
                report = doc['inputs']['template']['discovery']
                codes = [row['code'] for row in report['unresolved']]
                if not bounded:
                    self.assertIn('condition-source', codes)
                    continue
                self.assertEqual(codes, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual([row['path'] for row in report['inputs']], ['SUPPLIED', 'TOGGLE'])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SEEN'], values['SAVED'], values['SAVED_FLIP']), (42, -1, True))

    def test_pause_wait_keeps_possible_narrowing_errors_and_partial_seeds_unresolved(self):
        cases = (
            ('interval-includes-sentinel', 'tally:INTEGER', 'tally:SHORT',
             'IF supplied<0 THEN seed.tally=0 ELSE IF supplied>32767 THEN seed.tally=32767 '
             'ELSE seed.tally=supplied ENDIF ENDIF'),
            ('finite-choice-overflow', 'tally:INTEGER', 'tally:SHORT',
             'IF choose THEN seed.tally=2 ELSE seed.tally=40000 ENDIF'),
            ('partial-seed', 'tally:REAL other:BYTE', 'tally:INTEGER other:BYTE', 'seed.tally=2.5'),
        )
        child = self.module('CHILD', 'PAUSE', 'VAR s:INTEGER')
        for label, src_fields, dst_fields, seed in cases:
            with self.subTest(label=label):
                types = (f'TYPE src_row=STRUCTURE {src_fields} ENDSTRUCTURE '
                         f'dst_row=STRUCTURE {dst_fields} ENDSTRUCTURE dst_t=PATH NODEDATA=dst_row ')
                main = self.module(
                    'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO WAIT FOR PAUSE PROGRAM[2] ENDUSING',
                    types + 'VAR supplied,s:INTEGER choose:BOOLEAN',
                    f'ROUTINE build:dst_t VAR made:dst_t seed:src_row st:INTEGER BEGIN '
                    f'{seed} APPEND_NODE(made,seed,st,TRUE) RETURN made END build',
                )
                target = self.folder / f'unproved-bounded-path-cast-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_keeps_unsafe_path_conversions_unresolved_in_a_computed_capture(self):
        numeric_types = ('TYPE original=STRUCTURE tally:REAL ENDSTRUCTURE narrowed=STRUCTURE tally:SHORT ENDSTRUCTURE '
                         'src_t=PATH NODEDATA=original dst_t=PATH NODEDATA=narrowed ')
        model_types = ('TYPE original=STRUCTURE point:JOINTPOS1 ENDSTRUCTURE '
                       'narrowed=STRUCTURE point:XYZWPREXT ENDSTRUCTURE '
                       'src_t=PATH NODEDATA=original dst_t=PATH NODEDATA=narrowed ')
        cases = (
            ('editable-narrowing', False, 'seed.tally=supplied APPEND_NODE(made,seed,st,TRUE) RETURN made'),
            ('out-of-range', False, 'seed.tally=40000.0 APPEND_NODE(made,seed,st,TRUE) RETURN made'),
            ('narrow-missing-marker', False, 'seed.tally=32767.0 INSERT_NODE(made,1,seed,st,TRUE) RETURN made'),
            ('unknown-flag', False, 'seed.tally=2.5 APPEND_NODE(made,seed,st,choose) RETURN made'),
            ('model-seed', True, 'seed.point[1]=0.0 APPEND_NODE(made,seed,st,TRUE) RETURN made'),
            ('model-copy', True, 'COPY_PATH(origin,0,0,made,st,TRUE) RETURN made'),
            ('model-assignment', True, 'made=origin RETURN made'),
        )
        child = self.module('CHILD', 'PAUSE', 'VAR s:INTEGER')
        for label, model, body in cases:
            with self.subTest(label=label):
                setup = 'APPEND_NODE(origin,s) origin[1].point[1]=0.0 ' if model else ''
                main = self.module(
                    'MAIN', f"{setup}RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            'USING build()[1] DO WAIT FOR PAUSE PROGRAM[2] ENDUSING',
                    (model_types if model else numeric_types) +
                    'VAR origin:src_t choose:BOOLEAN supplied:REAL s:INTEGER',
                    f'ROUTINE build:dst_t VAR seed:original made:dst_t st:INTEGER BEGIN {body} END build',
                )
                target = self.folder / f'unproved-converted-path-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_keeps_new_using_with_unsafe_captures_unresolved(self):
        cases = (
            ('different-records', 'IF choose THEN slot=1 ELSE slot=2 ENDIF USING rows[slot]',
             "SET_VAR(e,'MAIN','published',2,s) "),
            ('shared-index', 'USING rows[slot]', "SET_VAR(e,'MAIN','slot',2,s) "),
            ('shared-record', 'USING rows[1]',
             "replacement.tally=2 SET_VAR(e,'MAIN','rows[1]',replacement,s) "),
            ('shared-path', 'USING route[1]', "SET_VAR(e,'MAIN','route',empty_route,s) "),
            ('effectful-capture', 'USING snapshot(rows[1])', "SET_VAR(e,'MAIN','published',2,s) "),
        )
        types = 'TYPE row_t=STRUCTURE tally:INTEGER ENDSTRUCTURE route_t=PATH NODEDATA=row_t '
        for label, selector, write in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "slot=1 APPEND_NODE(route,s) RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'{selector} DO WAIT FOR PAUSE PROGRAM[2] ENDUSING',
                    types + 'VAR route:route_t rows:ARRAY[2] OF row_t choose:BOOLEAN slot,published,s:INTEGER',
                    'ROUTINE snapshot(value:row_t):row_t BEGIN value.tally=2 RETURN value END snapshot',
                )
                child = self.module('CHILD', write + 'PAUSE',
                                    types + 'VAR empty_route:route_t replacement:row_t e,s:INTEGER')
                target = self.folder / f'unproved-enter-using-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_pause_wait_enters_new_loops_and_resumes_with_the_original_iteration_state(self):
        cases = (
            ('for-up', False, 'FOR counter=1 TO 3 DO trace=trace*10+counter '
                              'IF counter=2 THEN wanted=counter {wait} seen=published ENDIF ENDFOR ', 123),
            ('for-down-indexed', True, 'FOR counters[slot]=3 DOWNTO 1 DO slot=2 trace=trace*10+counters[1] '
                                       'IF counters[1]=2 THEN wanted=counters[1] {wait} seen=published ENDIF ENDFOR ', 321),
            ('while', False, 'WHILE counter<3 DO counter=counter+1 trace=trace*10+counter '
                             'IF counter=2 THEN wanted=counter {wait} seen=published ENDIF ENDWHILE ', 123),
            ('repeat-first-body', False, 'limit=1 REPEAT counter=counter+1 trace=trace*10+counter '
                                         'IF counter=1 THEN {wait} seen=published limit=3 ENDIF '
                                         'UNTIL counter>=EVAL(limit) ', 123),
            ('repeat-captured-test', True, 'limit=3 REPEAT counter=counter+1 trace=trace*10+counter '
                                          'IF counter=2 THEN {wait} seen=published limit=2 ENDIF '
                                          'UNTIL counter>=EVAL(limit) ', 123),
            ('empty-for', False, 'FOR counter=2 TO 1 DO WAIT FOR PAUSE PROGRAM[1] ENDFOR '
                                 '{wait} seen=published ', 0),
        )
        for label, resumed, loop, expected in cases:
            with self.subTest(label=label):
                if resumed:
                    request = ("RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] prior=published "
                               "CONT_TASK('CHILD',s)")
                    child_prefix = "SET_VAR(e,'MAIN','published',21,s) PAUSE "
                else:
                    request = "RUN_TASK('CHILD',0,FALSE,FALSE,0,s)"
                    child_prefix = ''
                body = loop.format(wait='WAIT FOR PAUSE PROGRAM[EVAL(wanted)]')
                checks = ''
                if label in ('for-up', 'empty-for'):
                    checks = 'IF NOT UNINIT(counter) THEN bad=unused ENDIF '
                if label == 'for-down-indexed':
                    checks = 'IF (NOT UNINIT(counters[1])) OR (counters[2]<>88) THEN bad=unused ENDIF '
                main = self.module(
                    'MAIN', f'counter=0 trace=0 slot=1 counters[2]=88 wanted=2 {request} {body}{checks}'
                            f"IF (seen<>42) OR (trace<>{expected}) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                    'VAR counters:ARRAY[2] OF INTEGER '
                    'counter,trace,slot,wanted,seen,published,prior,limit,bad,unused,s:INTEGER',
                )
                child = self.module(
                    'CHILD', child_prefix + "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER',
                )
                target = self.folder / f'enter-loop-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * (2 if resumed else 1))
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['TRACE'], values['SEEN']), (expected, 42))
                if resumed:
                    self.assertEqual(values['PRIOR'], 21)
                if label == 'for-down-indexed':
                    self.assertEqual((values['SLOT'], values['COUNTERS']),
                                     (2, [{'uninitialized': True}, 88]))

    def test_pause_wait_keeps_new_loop_and_using_frames_from_a_returned_branch(self):
        main = self.module(
            'MAIN', 'IF request_number()=2 THEN FOR counter=1 TO 2 DO '
                    'USING box DO tally=tally+counter IF counter=1 THEN WAIT FOR PAUSE PROGRAM[2] '
                    'seen=published ENDIF ENDUSING ENDFOR ENDIF '
                    "IF (box.seen<>42) OR (box.tally<>3) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'TYPE row_t=STRUCTURE tally:INTEGER seen:INTEGER ENDSTRUCTURE '
            'VAR box:row_t counter,published,bad,unused,s:INTEGER',
            "ROUTINE request_number:INTEGER BEGIN box.tally=0 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
            'RETURN 2 END request_number',
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['BOX'], {'TALLY': 3, 'SEEN': 42})

    def test_pause_wait_keeps_ambiguous_or_unsafe_new_loops_unresolved(self):
        cases = (
            ('different-iterations', 'IF choose THEN wanted=1 ELSE wanted=2 ENDIF '
                                     'FOR counter=1 TO 2 DO IF wanted=counter THEN '
                                     'WAIT FOR PAUSE PROGRAM[2] ENDIF ENDFOR', ''),
            ('different-repeat-samples', 'IF choose THEN limit=3 ELSE limit=4 ENDIF '
                                          'REPEAT counter=counter+1 IF counter=2 THEN '
                                          'WAIT FOR PAUSE PROGRAM[2] ENDIF UNTIL counter>=EVAL(limit)', ''),
            ('unknown-for-bound', 'FOR counter=1 TO bound DO WAIT FOR PAUSE PROGRAM[2] ENDFOR', ''),
            ('shared-for-counter', 'FOR counter=1 TO 2 DO WAIT FOR PAUSE PROGRAM[2] ENDFOR',
                                   "SET_VAR(e,'MAIN','counter',1,s) "),
            ('shared-while-test', 'WHILE published=2 DO WAIT FOR PAUSE PROGRAM[2] ENDWHILE',
                                  "SET_VAR(e,'MAIN','published',2,s) "),
            ('repeat-eager-error', 'REPEAT counter=counter+1 IF counter=2 THEN WAIT FOR PAUSE PROGRAM[2] '
                                   'ENDIF UNTIL TRUE OR EVAL((1 DIV divisor)=1)', ''),
        )
        for label, loop, child_body in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f"counter=0 divisor=0 published=2 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) {loop}",
                    'VAR choose:BOOLEAN bound,counter,wanted,limit,divisor,published,s:INTEGER',
                )
                child = self.module('CHILD', child_body + 'PAUSE', 'VAR e,s:INTEGER')
                target = self.folder / f'unproved-enter-loop-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_standalone_request_rejects_ambiguous_or_shared_branch_waits(self):
        cases = (
            ('split-sites', 'IF choose THEN WAIT FOR PAUSE PROGRAM[2] ELSE WAIT FOR PAUSE PROGRAM[2] ENDIF'),
            ('different-targets', 'IF choose THEN wanted=1 ELSE wanted=2 ENDIF '
                                  'IF TRUE THEN WAIT FOR PAUSE PROGRAM[wanted] ENDIF'),
            ('shared-test', 'IF published=2 THEN WAIT FOR PAUSE PROGRAM[2] ENDIF'),
            ('shared-write', 'IF TRUE THEN published=2 WAIT FOR PAUSE PROGRAM[2] ENDIF'),
            ('shared-preparation', 'wanted=published IF TRUE THEN WAIT FOR PAUSE PROGRAM[wanted] ENDIF'),
            ('other-wait', 'IF TRUE THEN WAIT FOR DIN[1]+ WAIT FOR PAUSE PROGRAM[2] ENDIF'),
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',2,s) PAUSE", 'VAR e,s:INTEGER')
        for label, control in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f"published=2 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) {control}",
                    'VAR choose:BOOLEAN wanted,published,s:INTEGER',
                )
                target = self.folder / f'unproved-standalone-arm-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_task_handoff_only_uses_a_reachable_and_checked_branch_wait(self):
        cases = (
            ('unselected', 'IF request_number()=1 THEN WAIT FOR PAUSE PROGRAM[2] ENDIF'),
            ('wrong-task', 'IF request_number()=2 THEN WAIT FOR PAUSE PROGRAM[1] ENDIF'),
            ('mismatched-arms', 'IF request_number()=2 THEN IF choose THEN WAIT FOR PAUSE PROGRAM[2] '
                                'ELSE WAIT FOR PAUSE PROGRAM[2] ENDIF ENDIF'),
            ('missing-arm', 'IF request_number()=2 THEN IF choose THEN WAIT FOR PAUSE PROGRAM[2] ENDIF ENDIF'),
            ('other-wait', 'IF request_number()=2 THEN WAIT FOR DIN[1]+ WAIT FOR PAUSE PROGRAM[2] ENDIF'),
            ('shared-write', 'IF request_number()=2 THEN published=9 WAIT FOR PAUSE PROGRAM[2] ENDIF'),
            ('shared-selector', 'IF request_number()=2 THEN WAIT FOR PAUSE PROGRAM[published] ENDIF'),
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',2,s) PAUSE", 'VAR e,s:INTEGER')
        for label, control in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f'published=2 {control} IF published<>2 THEN bad=unused ENDIF',
                    'VAR choose:BOOLEAN published,bad,unused,s:INTEGER',
                    "ROUTINE request_number:INTEGER BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) RETURN 2 END request_number",
                )
                target = self.folder / f'unproved-in-arm-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                gaps = [row['code'] for row in report['unresolved']]
                if label == 'unselected':
                    self.assertIn('statement', gaps)
                    self.assertNotIn('task-wait', gaps)
                else:
                    self.assertIn('condition-source', gaps)

    def test_task_handoff_skips_an_unselected_branch_wait_before_the_common_wait(self):
        main = self.module(
            'MAIN', 'IF request_number()=1 THEN WAIT FOR PAUSE PROGRAM[1] ELSE wanted=2 ENDIF '
                    "WAIT FOR PAUSE PROGRAM[wanted] IF published<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR wanted,published,bad,unused,s:INTEGER',
            "ROUTINE request_number:INTEGER BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) RETURN 2 END request_number",
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['WANTED'], values['PUBLISHED']), (2, 42))

    def test_task_handoff_keeps_shared_branch_preparation_and_later_case_labels_unresolved(self):
        cases = (
            ('shared-branch', 'IF request_number()=2 THEN published=2 ENDIF'),
            ('shared-suffix', 'IF (request_number()=2) AND (published=1) THEN wanted=2 ENDIF'),
            ('shared-label-after-match', 'SELECT 2 OF CASE(2): wanted=2 CASE(request_number()): wanted=2 '
                                         'CASE(published): wanted=2 ENDSELECT'),
            ('failing-label-after-match', 'SELECT 2 OF CASE(2): wanted=2 CASE(request_number()): wanted=2 '
                                          'CASE(2 DIV divisor): wanted=2 ENDSELECT'),
            ('effectful-label-after-match', 'SELECT request_number() OF CASE(2): wanted=2 '
                                            'CASE(next_label()): wanted=2 ENDSELECT'),
        )
        child = self.module('CHILD', "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER')
        for label, control in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', f'published=1 wanted=2 divisor=0 {control} WAIT FOR PAUSE PROGRAM[wanted]',
                    'VAR published,wanted,divisor,counter,s:INTEGER',
                    "ROUTINE request_number:INTEGER BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    'RETURN 2 END request_number '
                    'ROUTINE next_label:INTEGER BEGIN counter=1 RETURN 3 END next_label',
                )
                target = self.folder / f'unproved-branch-return-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_task_handoff_keeps_unproved_function_results_unresolved(self):
        request = "CONT_TASK('CHILD',status)"
        effect = 'ROUTINE pick:INTEGER BEGIN count=count+1 RETURN 2 END pick'
        cases = (
            ('wrong-task', False, 'number', '1', None, ''),
            ('shared-return', False, 'number', 'published-published+2', None, ''),
            ('shared-destination', False, 'published', '2', '2', ''),
            ('unknown-status', True, 'number', 'status+base+1', None, ''),
            ('zero-divisor', False, 'number', '1 DIV divisor', None, ''),
            ('out-of-bounds-destination', False, 'slots[slot+1]', '2', '2', ''),
            ('effectful-return', False, 'number', 'pick()', None, effect),
            ('shared-suffix', False, 'number', '2', None, ''),
        )
        for label, linked, destination, returned, selector, routines in cases:
            with self.subTest(label=label):
                expression = ('request_number(slot)+published-published'
                              if label == 'shared-suffix' else 'request_number(slot)')
                modules = self.function_return_handoff(
                    linked=linked, request=request, destination=destination,
                    returned=returned, selector=selector, local_effect=routines, expression=expression,
                )
                target = self.folder / f'unproved-function-wait-{label}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_separate_task_requests_use_read_only_pause_wait_captures(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('literal', '', 'EVAL(2)', False),
            ('simple-prep', 'number=2 ', 'EVAL(number)', False),
            ('indexed', 'slot=1 values[2]=2 ', 'EVAL(values[EVAL(slot+1)])', False),
            ('live-offset', 'slot=1 ', 'EVAL(next_number(slot))-slot+1', False),
            ('branch', 'IF choose THEN number=2 adjust=0 ELSE number=3 adjust=1 ENDIF ',
             'EVAL(number)-EVAL(adjust)', False),
            ('repeat-wait', 'number=2 ', 'EVAL(number)', True),
        )
        for label, preparation, selector, repeated in cases:
            for choose in (False, True) if label == 'branch' else (False,):
                with self.subTest(label=label, choose=choose):
                    wait = f'WAIT FOR PAUSE PROGRAM[{selector}] '
                    if repeated:
                        wait += f'WAIT FOR PAUSE PROGRAM[{selector}] '
                    main = self.module(
                        'MAIN', f"RUN_TASK('CHILD',0,FALSE,FALSE,0,s) {preparation}{wait}before=published "
                                f"CONTINUE PROGRAM[2] {preparation}{wait}after=published "
                                "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        'VAR values:ARRAY[2] OF INTEGER choose:BOOLEAN number,adjust,slot,published,before,after,bad,unused,s:INTEGER',
                        'ROUTINE next_number(n:INTEGER):INTEGER BEGIN RETURN n+1 END next_number',
                    )
                    target = self.folder / f'separate-captured-wait-{label}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    pause_codes = ['task-wait', 'task-wait'] if repeated else ['task-wait']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + (pause_codes + ['task-continuation']) * 2)
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required')] if label == 'branch' else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER']), (21, 42))

    def test_separate_parked_launch_can_sample_shared_selector(self):
        main = self.module(
            'MAIN', "target=2 RUN_TASK('CHILD',0,TRUE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[EVAL(target)] "
                    "mailbox=42 CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[EVAL(2)] "
                    "IF published<>42 THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR target,mailbox,published,unused,bad,s:INTEGER',
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','target',id_no,s) GET_VAR(e,'MAIN','mailbox',message,s) "
                     "SET_VAR(e,'MAIN','published',message,s) PAUSE",
            'VAR e,s,id_no,message:INTEGER',
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], 42)

    def test_separate_requests_keep_unproved_pause_wait_captures_unresolved(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','shared_no',4,s) PAUSE", 'VAR e,s:INTEGER',
        )
        routines = ('ROUTINE pick:INTEGER BEGIN count=count+1 RETURN 2 END pick '
                    'ROUTINE task_no(n:INTEGER; flag:BOOLEAN):INTEGER BEGIN RETURN n END task_no')
        cases = (
            ('shared-capture', 'EVAL(shared_no)'),
            ('shared-live', 'EVAL(number)+shared_no-2'),
            ('eager-shared', 'EVAL(task_no(number,TRUE OR (EVAL(shared_no)=2)))'),
            ('effectful-capture', 'EVAL(pick())'),
            ('launch-status', 'EVAL(s+2)'),
            ('wrong-number', 'EVAL(1)'),
            ('zero-divisor', 'EVAL(1 DIV divisor)'),
            ('out-of-bounds', 'EVAL(values[EVAL(number+1)])'),
        )
        for label, selector in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "number=2 shared_no=2 divisor=0 count=0 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f'WAIT FOR PAUSE PROGRAM[{selector}]',
                    'VAR values:ARRAY[2] OF INTEGER number,shared_no,divisor,count,s:INTEGER',
                    routines,
                )
                target = self.folder / f'unproved-separate-captured-wait-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def captured_pause_wait(self, *, linked, request, selector, result):
        task_number = 3 if linked else 2
        function = ('ROUTINE task_number(edit,visits:INTEGER):INTEGER VAR status:INTEGER BEGIN '
                    f'{request} visits=visits+1 edit=edit+1 RETURN {result} END task_number')
        side_effect = 'ROUTINE revise:INTEGER BEGIN calls=calls+1 RETURN 0 END revise'
        if linked:
            library = self.module('LIB', declarations='VAR n:INTEGER', routines=function)
            function = 'ROUTINE task_number(edit,visits:INTEGER):INTEGER FROM LIB'
        launch = '' if 'RUN_TASK' in request else (
            f"RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[{task_number}] before=published "
        )
        main = self.module(
            'MAIN', f'slot=1 calls=0 bias=1 {launch}WAIT FOR PAUSE PROGRAM[{selector}] after=published '
                    "IF (after<>42) OR (calls<>1) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR slot,calls,bias,s,before,after,bad,unused,published:INTEGER',
            f'{function} {side_effect}',
        )
        first = '' if 'RUN_TASK' in request else "SET_VAR(e,'MAIN','published',21,s) PAUSE "
        child = self.module(
            'CHILD', first + "SET_VAR(e,'MAIN','published',42,s) PAUSE", 'VAR e,s:INTEGER',
        )
        return [main, library, child] if linked else [main, child]

    def test_eval_in_pause_wait_launches_or_resumes_once(self):
        named_resume = "CONT_TASK('CHILD',status)"
        cases = (
            ('launch', False, "RUN_TASK('CHILD',0,FALSE,FALSE,0,status)", 'EVAL(task_number(slot,calls))', 2),
            ('ordered', False, named_resume, 'EVAL(slot)+EVAL(task_number(slot,calls))-EVAL(slot)', 3),
            ('shared-prefix', False, named_resume, 'EVAL(published)+EVAL(task_number(slot,calls))-21', 2),
            ('nested', True, 'CONTINUE PROGRAM[3]', 'EVAL(EVAL(task_number(slot,calls))+1)', 2),
            ('live-offset', True, named_resume, 'EVAL(task_number(slot,calls))+bias', 2),
            ('capture-expression', False, named_resume, 'EVAL(slot+task_number(slot,calls)-slot+1)', 2),
        )
        for label, linked, request, selector, returned in cases:
            with self.subTest(label=label):
                modules = self.captured_pause_wait(linked=linked, request=request, selector=selector, result=returned)
                target = self.folder / f'captured-wait-{label}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                pairs = 1 if label == 'launch' else 2
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling'] + ['task-wait', 'task-continuation'] * pairs)
                self.assertEqual(report['inputs'], [])
                waits = [row['location'] for row in report['unresolved'] if row['code'] == 'task-wait']
                self.assertEqual([(site['program'], site['routine']) for site in waits], [('MAIN', None)] * pairs)
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['SLOT'], values['CALLS'], values['AFTER']), (2, 1, 42))
                if pairs == 2:
                    self.assertEqual(values['BEFORE'], 21)

    def test_effectful_or_unproved_pause_wait_selectors_stay_unresolved(self):
        cases = (
            ('live-call', 'task_number(slot,calls)', 2),
            ('wrong-number', 'EVAL(task_number(slot,calls))', 1),
            ('shared-capture', 'EVAL(task_number(slot,calls))+EVAL(published)-21', 2),
            ('shared-live', 'EVAL(task_number(slot,calls))+published-21', 2),
            ('second-effect', 'EVAL(task_number(slot,calls))+EVAL(revise())', 2),
            ('bad-capture', 'EVAL(task_number(slot,calls))+EVAL(1 DIV (bias-1))', 2),
        )
        for label, selector, returned in cases:
            with self.subTest(label=label):
                modules = self.captured_pause_wait(
                    linked=False, request="CONT_TASK('CHILD',status)", selector=selector, result=returned,
                )
                target = self.folder / f'unproved-captured-wait-{label}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])

    def test_eval_launches_a_parked_child_before_shared_preparation(self):
        main = self.module(
            'MAIN', "published=0 WAIT FOR PAUSE PROGRAM[EVAL(park_child())] parked=(published=0) "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] after=published "
                    "IF NOT parked THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
            'VAR parked:BOOLEAN published,mailbox,after,bad,unused,s:INTEGER',
            "ROUTINE park_child:INTEGER VAR st:INTEGER BEGIN RUN_TASK('CHILD',0,TRUE,FALSE,0,st) mailbox=42 RETURN 2 END park_child",
        )
        child = self.module(
            'CHILD', "GET_VAR(e,'MAIN','mailbox',message,s) SET_VAR(e,'MAIN','published',message,s) PAUSE",
            'VAR e,s,message:INTEGER',
        )
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
        self.assertEqual(report['inputs'], [])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['MAIN']['values']
        self.assertEqual((values['PARKED'], values['AFTER']), (True, 42))

    def routine_member_counter_handoff(self, *, linked, actual, resume, invocation='invoke()'):
        owner = 'LIB' if linked else 'MAIN'
        selector = 'out+1' if linked else 'out'
        routine = ("ROUTINE handoff(out:INTEGER) BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                   'FOR slots[1]=1 TO 2 DO out=slots[1] ENDFOR '
                   f'WAIT FOR PAUSE PROGRAM[{selector}] before=published {resume} END handoff')
        wrapper = f'ROUTINE invoke BEGIN handoff({actual}) END invoke'
        entry_body = f'slots[1]=5 slots[2]=7 picks[1]=9 box.number=9 {invocation}'
        types = 'TYPE box_t=STRUCTURE number:INTEGER ENDSTRUCTURE '
        main_declarations = 'VAR slots:ARRAY[2] OF INTEGER number,published,before,s:INTEGER '
        if linked:
            main_declarations = 'VAR slots FROM LIB:ARRAY[2] OF INTEGER number:INTEGER '
            library = self.module(
                'LIB', declarations='VAR slots:ARRAY[2] OF INTEGER published,before,s:INTEGER', routines=routine,
            )
            routine = 'ROUTINE handoff(out:INTEGER) FROM LIB'
        main = self.module(
            'MAIN', entry_body,
            types + main_declarations + 'picks:ARRAY[1] OF INTEGER box:box_t turn,observed,fallback:INTEGER',
            f'{routine} {wrapper}',
        )
        child = self.module(
            'CHILD', f"SET_VAR(e,'{owner}','published',21,s) PAUSE SET_VAR(e,'{owner}','published',42,s)",
            'VAR e,s:INTEGER',
        )
        return [main, library, child] if linked else [main, child]

    def test_terminal_routine_task_resume_uses_prepared_writable_parameter(self):
        cases = (
            (False, 'number', "CONT_TASK('CHILD',s)"),
            (False, 'picks[1]', 'CONTINUE PROGRAM[out]'),
            (True, 'number', 'RESUME PROGRAM[out+1]'),
            (True, 'box.number', 'UNPAUSE PROGRAM[out+1]'),
        )
        for linked, actual, resume in cases:
            with self.subTest(linked=linked, actual=actual):
                modules = self.routine_member_counter_handoff(linked=linked, actual=actual, resume=resume)
                target = self.folder / f'terminal-routine-{linked}-{actual}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertEqual([row['code'] for row in report['unresolved']],
                                 ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(report['inputs'], [])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'completed', result['error'])
                owner = result['programs']['LIB' if linked else 'MAIN']['values']
                self.assertEqual((owner['BEFORE'], owner['PUBLISHED']), (21, 42))
                self.assertEqual(owner['SLOTS'], [{'uninitialized': True}, 7])
                values = result['programs']['MAIN']['values']
                outputs = {'picks[1]': values['PICKS'][0], 'box.number': values['BOX']['NUMBER'],
                           'number': values['NUMBER']}
                self.assertEqual(outputs[actual], 2)

    def test_routine_task_resume_does_not_assume_terminal_when_caller_has_work(self):
        invocations = (
            'invoke() IF published=42 THEN observed=fallback ENDIF',
            'FOR turn=1 TO 2 DO invoke() IF published=42 THEN observed=fallback ENDIF ENDFOR',
        )
        for index, invocation in enumerate(invocations):
            with self.subTest(invocation=invocation):
                modules = self.routine_member_counter_handoff(
                    linked=False, actual='number', resume="CONT_TASK('CHILD',s)", invocation=invocation,
                )
                target = self.folder / f'nonterminal-routine-{index}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                self.assertIn(('FALLBACK', 'conditional'), [(row['path'], row['certainty']) for row in report['inputs']])

    def test_routine_task_resume_keeps_overlapping_formals_unresolved(self):
        for linked in (False, True):
            with self.subTest(linked=linked):
                modules = self.routine_member_counter_handoff(linked=linked, actual='slots[2]',
                                                              resume="CONT_TASK('CHILD',s)")
                target = self.folder / f'overlapping-routine-{linked}.run.json'
                doc = create_project_document(modules, target, entry='MAIN', discover=True)
                report = doc['inputs']['template']['discovery']
                self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                result = runner.run_document(target)['results']
                self.assertEqual(result['status'], 'failed')
                self.assertIn('FOR root overlaps writable parameter OUT', result['error']['message'])
                self.assertEqual(result['programs']['MAIN']['values']['SLOTS'], [5, 7])

    def test_task_handoffs_keep_unsafe_member_for_counters_unresolved(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','slots[2]',4,s) SET_VAR(e,'MAIN','shared_no',1,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        effect = 'ROUTINE pick:INTEGER BEGIN calls=calls+1 RETURN 1 END pick'
        cases = (
            ('shared-counter', 'FOR slots[2]=1 TO 2 DO number=2 ENDFOR ', ''),
            ('shared-subscript', 'FOR slots[shared_no]=1 TO 2 DO number=2 ENDFOR ', ''),
            ('shared-bound', 'FOR slots[1]=shared_no TO 2 DO number=2 ENDFOR ', ''),
            ('effectful-subscript', 'FOR slots[pick()]=1 TO 2 DO number=2 ENDFOR ', effect),
            ('out-of-bounds', 'FOR slots[3]=1 TO 2 DO number=2 ENDFOR ', ''),
            ('over-budget', 'FOR slots[1]=1 TO 33 DO number=2 ENDFOR ', ''),
            ('after-cleanup', 'FOR slots[1]=1 TO 2 DO number=2 ENDFOR number=slots[1] ', ''),
        )
        for label, preparation, routine in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "slots[1]=7 slots[2]=8 shared_no=1 calls=0 number=2 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f"{preparation}WAIT FOR PAUSE PROGRAM[number]",
                    'VAR slots:ARRAY[2] OF INTEGER shared_no,calls,number,s:INTEGER',
                    routine,
                )
                target = self.folder / f'unsafe-member-counter-handoff-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                codes = [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']]
                self.assertIn('condition-source', codes)

    def test_repeat_captures_prepare_a_task_wait_once_per_activation(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','published',21,s) PAUSE SET_VAR(e,'MAIN','published',42,s) PAUSE",
            'VAR e,s:INTEGER',
        )
        cases = (
            ('after-first-body', 'number=0 REPEAT number=number+1 UNTIL number=EVAL(number+1) ', False),
            ('nested', 'number=0 REPEAT number=number+1 UNTIL number=EVAL(EVAL(number)+1) ', False),
            ('subscript', 'limits[2]=2 slot=0 number=0 REPEAT slot=slot+1 number=number+1 '
                          'UNTIL number=limits[EVAL(slot+1)] ', False),
            ('reentered', 'FOR pass_no=0 TO 1 DO number=0 REPEAT number=number+1 '
                          'UNTIL number=EVAL(next_number(pass_no)) ENDFOR ', False),
            ('correlated', 'IF choose THEN bias=1 ELSE bias=2 ENDIF limit=bias number=0 '
                           'REPEAT limit=limit+1 number=number+1 UNTIL number=EVAL(limit) '
                           'number=number-bias+1 ', True),
            ('eager', 'number=0 REPEAT number=number+2 UNTIL (number=2) OR EVAL(choose) ', True),
        )
        for label, preparation, editable in cases:
            for choose in (False, True) if editable else (False,):
                with self.subTest(label=label, choose=choose):
                    main = self.module(
                        'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                                f"{preparation}WAIT FOR PAUSE PROGRAM[number] before=published "
                                f"CONT_TASK('CHILD',s) {preparation}WAIT FOR PAUSE PROGRAM[number] after=published "
                                "IF (before<>21) OR (after<>42) THEN bad=unused ENDIF CONT_TASK('CHILD',s)",
                        'VAR limits:ARRAY[2] OF INTEGER choose:BOOLEAN '
                        'number,slot,pass_no,bias,limit,published,before,after,bad,unused,s:INTEGER',
                        'ROUTINE next_number(n:INTEGER):INTEGER BEGIN RETURN n+1 END next_number',
                    )
                    target = self.folder / f'capture-handoff-{label}-{choose}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='MAIN', path='CHOOSE', type='BOOLEAN', value=choose)],
                    })
                    report = doc['inputs']['template']['discovery']
                    self.assertEqual([row['code'] for row in report['unresolved']],
                                     ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual([(row['path'], row['certainty']) for row in report['inputs']],
                                     [('CHOOSE', 'required')] if editable else [])
                    result = runner.run_document(target)['results']
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual((values['BEFORE'], values['AFTER'], values['NUMBER']), (21, 42, 2))

    def test_repeat_captures_keep_unsafe_handoffs_unresolved(self):
        child = self.module(
            'CHILD', "SET_VAR(e,'MAIN','shared_no',4,s) PAUSE", 'VAR e,s:INTEGER',
        )
        effect = 'ROUTINE change_flag:BOOLEAN BEGIN calls=calls+1 RETURN TRUE END change_flag'
        cases = (
            ('shared-eager-capture', 'REPEAT number=2 UNTIL TRUE OR EVAL(shared_no=1) ', ''),
            ('eager-domain-error', 'REPEAT number=2 UNTIL TRUE OR EVAL((1 DIV divisor)=1) ', ''),
            ('over-budget', 'number=0 REPEAT number=number+1 UNTIL number=EVAL(-1) ', ''),
            ('effectful-capture', 'REPEAT number=2 UNTIL TRUE OR EVAL(change_flag()) ', effect),
        )
        for label, preparation, routines in cases:
            with self.subTest(label=label):
                main = self.module(
                    'MAIN', "shared_no=1 divisor=0 calls=0 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                            f"{preparation}WAIT FOR PAUSE PROGRAM[number]",
                    'VAR shared_no,divisor,calls,number,s:INTEGER',
                    routines,
                )
                target = self.folder / f'unproved-capture-handoff-{label}.run.json'
                doc = create_project_document([main, child], target, entry='MAIN', discover=True)
                codes = [row['code'] for row in doc['inputs']['template']['discovery']['unresolved']]
                self.assertIn('condition-source', codes)

    def test_repeat_wait_preserves_the_observed_pause_in_the_fallback_scan(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                    "DELAY 1 WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module('CHILD', 'n=7 PAUSE n=9')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertEqual([row['code'] for row in report['unresolved']],
                         ['task-scheduling', 'task-wait', 'task-wait', 'task-wait', 'task-continuation'])
        result = runner.run_document(self.document)['results']
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['N'], 9)

    def test_repeat_wait_requires_an_observed_in_body_pause(self):
        main = self.module(
            'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) DELAY 1 WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)",
        )
        child = self.module('CHILD', 'n=7 PAUSE WRITE(later)', 'VAR n,later:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        self.assertFalse(any(row['message'] == 'The child pause depends on scheduler admission'
                             for row in report['unresolved']))

    def test_caller_keeps_a_conditionally_parked_entry_unresolved(self):
        main = self.module(
            'MAIN', "IF choose THEN RUN_TASK('CHILD',0,TRUE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] ENDIF "
                    "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                    "GET_VAR(e,'CHILD','sent',sample,s)",
            'VAR choose:BOOLEAN e,s,sample:INTEGER',
        )
        child = self.module('CHILD', 'sent=21 PAUSE', 'VAR sent:INTEGER')
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
        report = doc['inputs']['template']['discovery']
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        self.assertFalse(any('may resume a paused entry' in row['message'] for row in report['unresolved']))

    def test_queue_initialization_and_copy_status_can_vary_by_branch(self):
        for row, seed_sibling, route in (
            (False, False, 'named'), (True, True, 'named'), (True, False, 'named'),
            (False, False, 'direct'), (True, True, 'direct'),
            (False, False, 'routine'), (True, True, 'routine'),
            (False, False, 'caller'), (True, True, 'caller'),
            (False, False, 'caller_routine'), (True, True, 'caller_routine'),
        ):
            types = 'TYPE grid_t=ARRAY[2,2] OF QUEUE_TYPE ' if row else ''
            schema = 'grid_t' if row else 'QUEUE_TYPE'
            mirror_type = 'ARRAY[2] OF QUEUE_TYPE' if row else 'QUEUE_TYPE'
            cell = 'published[2,1]' if row else 'published'
            source = 'published[2]' if row else 'published'
            destination = 'duplicate[1]' if row else 'duplicate'
            readback = 'duplicate[1,1]' if row else 'duplicate'
            sibling = ("INIT_QUEUE(spare) APPEND_QUEUE(88,spare,spare_buffer,key,s) "
                       "SET_VAR(e,'MAIN','published[2,2]',spare,s) ") if seed_sibling else ''
            status_check = ("IF g<>12311 THEN bad=unused ENDIF IF t<>12311 THEN bad=unused ENDIF "
                            if row and not seed_sibling else
                            "IF g=3 THEN bad=unused ENDIF IF t=3 THEN bad=unused ENDIF ")
            modules = []
            main_routines = ''
            on_empty = on_ready = ''
            resume = "CONT_TASK('CHILD',s)"
            if route == 'named':
                copy = f"GET_VAR(e,'','{source}',mirror,g) SET_VAR(e,'','{destination}',mirror,t) "
            elif route in ('caller', 'caller_routine'):
                copy = f"mirror={source} "
                if route == 'caller_routine':
                    main_routines = 'ROUTINE echo(value:QUEUE_TYPE):QUEUE_TYPE BEGIN RETURN value END echo'
                    on_empty = copy + (f"mirror[1]=echo(({cell})) " if row else f"mirror=echo(({cell})) ")
                    on_ready = copy
                    copy = ''
                    resume = 'CONTINUE PROGRAM[task]'
                copy += f"{destination}=mirror GET_VAR(e,'','{destination}',mirror,t) g=t "
            else:
                copy = ("RUN_TASK('WORKER',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[3] "
                        "GET_VAR(e,'WORKER','g',g,s) GET_VAR(e,'WORKER','t',t,s) ")
                routines = ''
                assignment = 'mirror=original '
                queried = 'mirror[1]' if row else 'mirror'
                if route == 'routine':
                    if row:
                        routines = ('ROUTINE echo(value:QUEUE_TYPE):grid_t VAR grid:grid_t '
                                    'BEGIN grid[1,1]=value RETURN grid END echo')
                        queried = 'echo((original[1]))[1,1]'
                        assignment += f'mirror[1]={queried} '
                    else:
                        routines = 'ROUTINE echo(value:QUEUE_TYPE):QUEUE_TYPE BEGIN RETURN value END echo'
                        assignment = 'mirror=echo((original)) '
                modules.append(self.module(
                    'WORKER', f"GET_VAR(e,'MAIN','{source}',original,g) {assignment}checked=UNINIT({queried}) "
                              "IF checked THEN marker=empty_marker ELSE marker=ready_marker ENDIF "
                              f"SET_VAR(e,'MAIN','{destination}',mirror,t) PAUSE",
                    types + f'VAR original,mirror:{mirror_type} checked:BOOLEAN '
                            'e,g,t,marker,empty_marker,ready_marker:INTEGER',
                    routines,
                ))
            main = self.module(
                'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) task=2 WAIT FOR PAUSE PROGRAM[task] "
                        "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"IF UNINIT({cell}) THEN seen=empty_value {on_empty}ELSE seen=ready_value {on_ready}ENDIF "
                        f"{copy}{status_check}"
                        f"{resume} WAIT FOR PAUSE PROGRAM[2] "
                        "GET_VAR(e,'CHILD','observed',sample,s) GET_VAR(e,'CHILD','copied_status',received,s) "
                        "CONT_TASK('CHILD',s)",
                types + f'VAR published,duplicate:{schema} mirror:{mirror_type} '
                        'task,e,s,g,t,seen,empty_value,ready_value,sample,received,bad,unused:INTEGER',
                main_routines,
            )
            child = self.module(
                'CHILD', sibling + "IF first THEN PAUSE INIT_QUEUE(source) "
                         "APPEND_QUEUE(21,source,backing,key,s) ELSE PAUSE ENDIF "
                         f"SET_VAR(e,'MAIN','{cell}',source,s) PAUSE "
                         f"GET_VAR(e,'MAIN','{cell}',original,original_status) "
                         f"GET_VAR(e,'MAIN','{readback}',copy,copied_status) "
                         "IF original_status<>copied_status THEN bad=unused ENDIF "
                         "IF UNINIT(copy) THEN observed=-1 "
                         "ELSE GET_QUEUE(copy,read_buffer,observed,key,s) ENDIF PAUSE",
                'VAR source,copy,spare,original:QUEUE_TYPE first:BOOLEAN '
                'backing,read_buffer,spare_buffer:ARRAY[1] OF INTEGER e,s,key,observed,copied_status,original_status,bad,unused:INTEGER',
            )
            for first in (False, True):
                with self.subTest(row=row, seed_sibling=seed_sibling, route=route, first=first):
                    target = self.folder / f'queue-initialization-{row}-{seed_sibling}-{route}-{first}.run.json'
                    doc = create_project_document([main, child, *modules], target, entry='MAIN', discover=True, context={
                        'variables': [
                            dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first),
                            dict(program='MAIN', path='EMPTY_VALUE', type='INTEGER', value=10),
                            dict(program='MAIN', path='READY_VALUE', type='INTEGER', value=20),
                            *([dict(program='WORKER', path='EMPTY_MARKER', type='INTEGER', value=30),
                               dict(program='WORKER', path='READY_MARKER', type='INTEGER', value=40)] if modules else []),
                        ],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [item['code'] for item in report['unresolved']]
                    if not modules:
                        self.assertEqual(codes, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                    else:
                        self.assertEqual(set(codes), {'task-scheduling', 'task-wait', 'task-continuation'})
                        self.assertEqual((codes.count('task-scheduling'), codes.count('task-wait')), (2, 4))
                    expected_inputs = {'FIRST', 'EMPTY_VALUE', 'READY_VALUE'}
                    if modules:
                        expected_inputs.update(('EMPTY_MARKER', 'READY_MARKER'))
                    self.assertEqual({item['path'] for item in report['inputs']}, expected_inputs)
                    outcome = runner.run_document(target)['results']
                    self.assertEqual(outcome['status'], 'paused' if modules else 'completed', outcome['error'])
                    if modules:
                        worker = outcome['programs']['WORKER']['values']
                        self.assertIs(worker['CHECKED'], not first)
                        self.assertEqual(worker['MARKER'], 40 if first else 30)
                    values = outcome['programs']['MAIN']['values']
                    code = 0 if first else 12311
                    copy_code = 12311 if row and not seed_sibling else code
                    self.assertEqual((values['G'], values['T'], values['RECEIVED']), (copy_code, copy_code, code))
                    self.assertEqual((values['SEEN'], values['SAMPLE']), (20, 21) if first else (10, -1))
                    copied = values['DUPLICATE']
                    if row:
                        self.assertEqual(copied[0][1]['entries'], [[1, 88]] if seed_sibling else [])
                        copied = copied[0][0]
                    self.assertEqual(copied['initialized'], first)
                    self.assertEqual(copied['entries'], [[1, 21]] if first else [])
