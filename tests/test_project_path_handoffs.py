"""Saved-project PATH handoffs across synchronized task pauses."""
from karel2py import runner
from karel2py.project_run import create_project_document
from tests import project_run_support


class SavedProjectPathHandoffTests(project_run_support.ProjectRunFixture):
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
        doc = create_project_document([main, child], self.document, entry='MAIN', discover=True)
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

    def test_linked_named_path_lengths_survive_different_branch_layouts(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t bank_t=ARRAY[2] OF route_t ')
        for owner, receiver, target_type in (
            ('MAIN', 'received', 'route_t'), ('MAIN', 'received[2]', 'bank_t'), ('CHILD', 'received[2]', 'bank_t'),
        ):
            count_slots = ('before', 'first_count', 'count')
            measurements = [f'{slot}=PATH_LEN({receiver}) ' for slot in count_slots]
            reads, child_reads = measurements, ('', '', '')
            main_path = f'received:{target_type} '
            child_path = ''
            if owner == 'CHILD':
                reads = [f"GET_VAR(e,'CHILD','{slot}',{slot},s) " for slot in count_slots]
                child_reads = measurements
                main_path, child_path = '', f"received:{target_type} {','.join(count_slots)}:INTEGER "
            main = self.module(
                'MAIN', "RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        f"{reads[0]}CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"{reads[1]}CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"{reads[2]}"
                        "IF first_count=2 THEN bad=unused ENDIF "
                        "IF (before=0) AND (count>=1) THEN ok=TRUE ELSE bad=unused ENDIF CONT_TASK('CHILD',s)",
                types + 'VAR ' + main_path + 'before,count,first_count,e,s,bad,unused:INTEGER ok:BOOLEAN',
            )
            child = self.module(
                'CHILD', f'{child_reads[0]}seed.amount=11 APPEND_NODE(origin,seed,s) '
                         f"SET_VAR(e,'{owner}','{receiver}',build(),s) "
                         f'{child_reads[1]}PAUSE {child_reads[2]}PAUSE',
                types + 'VAR ' + child_path + 'origin:route_t seed:node_t first:BOOLEAN e,s:INTEGER',
                'ROUTINE build:route_t BEGIN IF first THEN PAUSE ELSE PAUSE '
                'APPEND_NODE(origin,seed,s) APPEND_NODE(origin,seed,s) ENDIF RETURN origin END build',
            )
            for first, count in ((True, 1), (False, 3)):
                with self.subTest(owner=owner, receiver=receiver, first=first):
                    target = self.folder / f'path-length-{owner}-{target_type}-{first}.run.json'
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
                    self.assertEqual((values['BEFORE'], values['FIRST_COUNT'], values['COUNT']), (0, count, count))
                    self.assertTrue(values['OK'])

    def test_resumed_child_uses_its_branch_path_records_until_shared_storage_changes(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t bank_t=ARRAY[2] OF route_t ')
        for receiver, schema, edit in (
            ('received', 'route_t', ''), ('received[2]', 'bank_t', ''),
            ('received[2]', 'bank_t', "SET_VAR(e,'CHILD','received[2,1].amount',77,s) "),
        ):
            main = self.module(
                'MAIN', "bias=1 RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        "GET_VAR(e,'CHILD','first_count',n,s) bias=9 "
                        f"{edit}CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        "GET_VAR(e,'CHILD','last',sample,s) "
                        "IF (n=2) OR (sample=12) OR (sample=41) THEN bad=unused ENDIF "
                        "CONT_TASK('CHILD',s)",
                'VAR bias,e,s,n,sample,bad,unused:INTEGER',
            )
            child = self.module(
                'CHILD', "seed.amount=11 APPEND_NODE(origin,seed,s) "
                         f"SET_VAR(e,'CHILD','{receiver}',build(),s) first_count=PATH_LEN({receiver}) PAUSE "
                         f"GET_VAR(e,'MAIN','bias',delta,s) count=PATH_LEN({receiver}) "
                         f"last={receiver}[count].amount+delta PAUSE",
                types + f'VAR origin:route_t received:{schema} seed:node_t first:BOOLEAN '
                        'e,s,first_count,count,last,delta:INTEGER',
                'ROUTINE build:route_t BEGIN IF first THEN PAUSE ELSE PAUSE '
                'seed.amount=21 APPEND_NODE(origin,seed,s) seed.amount=40 APPEND_NODE(origin,seed,s) '
                'ENDIF RETURN origin END build',
            )
            for first, count in ((True, 1), (False, 3)):
                with self.subTest(receiver=receiver, edited=bool(edit), first=first):
                    target = self.folder / f'path-record-{schema}-{bool(edit)}-{first}.run.json'
                    doc = create_project_document([main, child], target, entry='MAIN', discover=True, context={
                        'variables': [dict(program='CHILD', path='FIRST', type='BOOLEAN', value=first)],
                    })
                    report = doc['inputs']['template']['discovery']
                    codes = [row['code'] for row in report['unresolved']]
                    if edit:
                        self.assertIn('path-topology', codes)
                    else:
                        self.assertEqual(codes, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                        self.assertEqual([row['path'] for row in report['inputs']], ['FIRST'])
                    outcome = runner.run_document(target)['results']
                    self.assertEqual(outcome['status'], 'completed', outcome['error'])
                    values = outcome['programs']['MAIN']['values']
                    last = (77 if edit else 11) if first else 40
                    self.assertEqual((values['N'], values['SAMPLE']), (count, last + 9))

    def test_resumed_child_keeps_equal_length_branch_values_until_parent_writes(self):
        types = ('TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE '
                 'route_t=PATH NODEDATA=node_t bank_t=ARRAY[2] OF route_t ')
        for receiver, schema, edit in (
            ('received', 'route_t', ''), ('received[2]', 'bank_t', ''),
            ('received[2]', 'bank_t', 'assignment'), ('received[2]', 'bank_t', 'SET_VAR'),
        ):
            if edit == 'assignment':
                parent_write = f'{receiver}[1].amount=77 changed=TRUE '
            elif edit == 'SET_VAR':
                parent_write = "SET_VAR(e,'','received[2,1].amount',77,s) changed=TRUE "
            else:
                parent_write = ''
            main = self.module(
                'MAIN', "changed=FALSE RUN_TASK('CHILD',0,FALSE,FALSE,0,s) WAIT FOR PAUSE PROGRAM[2] "
                        "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        f"n=PATH_LEN({receiver}) {parent_write}CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2] "
                        "GET_VAR(e,'CHILD','last',sample,s) CONT_TASK('CHILD',s)",
                types + f'VAR received:{schema} changed:BOOLEAN e,s,n,sample:INTEGER',
            )
            child = self.module(
                'CHILD', "seed.amount=11 APPEND_NODE(origin,seed,s) "
                         f"SET_VAR(e,'MAIN','{receiver}',build(),s) PAUSE "
                         f"GET_VAR(e,'MAIN','{receiver}',chosen,s) GET_VAR(e,'MAIN','changed',edited,s) "
                         "IF edited THEN expected=77 ENDIF "
                         "last=chosen[1].amount IF last<>expected THEN bad=unused ENDIF PAUSE",
                types + 'VAR origin,chosen:route_t seed:node_t first,edited:BOOLEAN e,s,last,expected,bad,unused:INTEGER',
                'ROUTINE build:route_t BEGIN IF first THEN PAUSE expected=11 ELSE PAUSE expected=21 ENDIF '
                'origin[1].amount=expected RETURN origin END build',
            )
            for first, original in ((True, 11), (False, 21)):
                with self.subTest(receiver=receiver, edited=edit, first=first):
                    target = self.folder / f'path-value-{schema}-{edit}-{first}.run.json'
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
                    self.assertEqual((values['N'], values['SAMPLE']), (1, 77 if edit else original))
