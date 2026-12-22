"""Regression coverage for linked pause handoffs and checked child segments."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
import unittest

from karel2py import runner, translate
from karel2py.project_run import create_project_document


class TaskHandoffTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)

    def prepare(self, sources, *, replay=True, callers=None, predefined_files=None, files=None, variables=None,
                service_context=None):
        case_folder=Path(mkdtemp(dir=self.root))
        paths=[]
        for name, source in sources:
            path=case_folder/(name.lower()+'.py')
            result=translate(source,cooperative=True)
            path.write_bytes(result.python_source.encode('utf-8'))
            paths.append(path)
        document=case_folder/'linked.run.json'
        context={**(service_context or {}), 'teach_programs':{
            'programs':{'Shared':{'string_registers':{'1':'ready'}}},
            'callers':{'MAIN':'Shared', **(callers or {})},
        }}
        if predefined_files is not None:
            context['predefined_files']=predefined_files
        if files is not None:
            context['files']=files
        if variables is not None:
            context['variables']=variables
        saved=create_project_document(paths,document,entry='MAIN',context=context,max_cycles=100,discover=True)
        result=runner.run_document(document)['results'] if replay else None
        return saved['inputs']['template']['discovery'],result

    def assert_inputs(self, report, expected):
        values=[(row['kind'],row['program'],row['path'],row['certainty']) for row in report['inputs']]
        self.assertCountEqual(values,expected)

    def assert_task_gaps(self, report, expected):
        self.assertEqual([row['code'] for row in report['unresolved']],list(expected),report['unresolved'])

    def test_paused_prefix_is_checked_without_scanning_unreached_tail(self):
        main="""PROGRAM MAIN
VAR s,selected,number:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  selected=2
  number=selected
  WAIT FOR PAUSE PROGRAM[number]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END MAIN
"""
        child="""PROGRAM CHILD
VAR s,h,duration,late:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  DELAY duration
  WRITE(late)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        status,text=result['text_output'].split(':')
        self.assertEqual((int(status),text),(4,'prior'))

    def test_external_synchronous_routine_can_launch_and_wait_with_local_selector(self):
        main="""PROGRAM MAIN
ROUTINE check_child(who:INTEGER) FROM LIB
BEGIN
  check_child(3)
END MAIN
"""
        library="""PROGRAM LIB
ROUTINE check_child(who:INTEGER)
VAR s,number:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  number=who
  WAIT FOR PAUSE PROGRAM[number]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END check_child
BEGIN
END LIB
"""
        child="""PROGRAM CHILD
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('LIB',library),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        status,text=result['text_output'].split(':')
        self.assertEqual((int(status),text),(4,'prior'))

    def test_numbered_resume_checks_the_next_pause_before_the_unsupported_tail(self):
        main="""PROGRAM MAIN
CONST child_id=2
VAR s,wait_for_child:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[child_id]
  CONTINUE PROGRAM[child_id]
  wait_for_child=child_id
  WAIT FOR PAUSE PROGRAM[wait_for_child]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s,duration,late:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  CLOSE_TPE(h,s)
  PAUSE
  DELAY duration
  WRITE(late)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation','task-wait'])
        self.assertEqual(result['status'],'paused')
        status,text=result['text_output'].split(':')
        self.assertEqual((int(status),text),(0,'ready'))

    def test_resume_leaves_if_arm_and_reaches_next_top_level_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s,skipped,late:INTEGER take_arm:BOOLEAN
BEGIN
  take_arm=TRUE
  IF take_arm THEN
    OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
    take_arm=FALSE
    PAUSE
    CLOSE_TPE(h,s)
  ELSE
    DELAY skipped
  ENDIF
  PAUSE
  WRITE(late)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation','task-wait'])
        self.assertEqual(result['status'],'paused')
        values=[line.split(':') for line in result['text_output'].splitlines()]
        self.assertEqual([(int(status),text) for status,text in values],[(4,'prior'),(0,'ready')])

    def test_selected_case_and_else_resume_inside_nested_if_to_completion(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        for selector, selected in ((11,'case'),(99,'else')):
            with self.subTest(selector=selector):
                child=f"""PROGRAM CHILD
VAR h,s,choice,wanted,skipped:INTEGER label:STRING[8]
BEGIN
  choice={selector}
  wanted=11
  SELECT choice OF
    CASE(10,wanted): label='case'
                 IF choice=11 THEN
                   OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
                   choice=99
                   PAUSE
                   CLOSE_TPE(h,s)
                   PAUSE
                 ENDIF
    CASE(0): DELAY skipped
    ELSE: label='else'
          IF choice=99 THEN
            OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
            choice=11
            PAUSE
            CLOSE_TPE(h,s)
            PAUSE
          ENDIF
  ENDSELECT
  WRITE(label)
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
                self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                             'task-wait','task-continuation'])
                self.assertEqual(result['status'],'completed')
                blocked,opened,text=result['text_output'].splitlines()
                first_status,previous=blocked.split(':')
                next_status,current=opened.split(':')
                self.assertEqual((int(first_status),previous,int(next_status),current,text),
                                 (4,'prior',0,'ready',selected))

    def test_unknown_branch_preserves_conditional_reads_and_unresolved_wait(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
END MAIN
"""
        branches=(
            'IF choice=1 THEN WRITE(early) PAUSE WRITE(late) ELSE WRITE(other) ENDIF',
            'SELECT choice OF CASE(1): WRITE(early) PAUSE WRITE(late) ELSE: WRITE(other) ENDSELECT',
        )
        for branch in branches:
            with self.subTest(branch=branch):
                child=f"""PROGRAM CHILD
VAR choice,early,late,other:INTEGER
BEGIN
  {branch}
END CHILD
"""
                report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
                variables=[(row['path'],row['certainty']) for row in report['inputs'] if row['program']=='CHILD']
                self.assertCountEqual(variables,[(name,'conditional') for name in ('CHOICE','EARLY','LATE','OTHER')])
                codes=[row['code'] for row in report['unresolved']]
                self.assertIn('condition-source',codes)
                self.assertIn('teach-register',codes)

    def test_unselected_pause_does_not_satisfy_parent_wait(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s:INTEGER
BEGIN
  IF FALSE THEN
    PAUSE
  ELSE
    OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        codes=[row['code'] for row in report['unresolved']]
        self.assertIn('condition-source',codes)
        self.assertEqual(result['status'],'failed')
        self.assertIn('Scheduler cycle budget exceeded',result['error']['message'])
        self.assertEqual(result['text_output'],'')

    def test_downward_for_keeps_captured_bounds_and_clears_counter_after_two_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s,i,last,unused:INTEGER
BEGIN
  last=2
  FOR i=3 DOWNTO last DO
    IF i=3 THEN
      OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
      last=1
    ELSE
      CLOSE_TPE(h,s)
    ENDIF
    PAUSE
    WRITE(i,CR)
  ENDFOR
  IF UNINIT(i) THEN WRITE('clear') ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,first,opened,second,cleanup=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=opened.split(':')
        self.assertEqual((int(first_status),previous,int(first),int(next_status),current,int(second),cleanup),
                         (4,'prior',3,0,'ready',2,'clear'))

    def test_while_retests_and_repeat_reuses_eval_sample_after_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        cases=(
            ('WHILE n<2 DO n=n+1 PAUSE ENDWHILE',2),
            ('REPEAT n=n+1 IF n<3 THEN PAUSE ENDIF UNTIL (n=3) OR (EVAL(n)=2)',3),
        )
        for loop,final in cases:
            with self.subTest(loop=loop):
                child=f"""PROGRAM CHILD
VAR n,unused:INTEGER
BEGIN
  n=0
  {loop}
  IF n={final} THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assert_inputs(report,[])
                self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                             'task-wait','task-continuation'])
                self.assertEqual(result['status'],'completed')
                self.assertEqual(int(result['text_output']),final)

    def test_empty_loops_skip_unreached_pauses_and_reads(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(text)
END MAIN
"""
        child="""PROGRAM CHILD
VAR i,unused,late:INTEGER
BEGIN
  FOR i=3 TO 2 DO
    WRITE(unused)
    PAUSE
  ENDFOR
  WHILE FALSE DO
    WRITE(unused)
    PAUSE
  ENDWHILE
  PAUSE
  WRITE(late)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'ready')

    def test_paused_loop_prefix_does_not_require_all_iterations_or_later_repeat_test(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END MAIN
"""
        body="OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s) PAUSE WRITE(late)"
        loops=(f'FOR i=1 TO 1000000 DO {body} ENDFOR', f'REPEAT {body} UNTIL later()')
        for loop in loops:
            with self.subTest(loop=loop):
                child=f"""PROGRAM CHILD
VAR i,h,s,late:INTEGER
ROUTINE later:BOOLEAN
BEGIN
  RETURN late=0
END later
BEGIN
  {loop}
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assert_inputs(report,[])
                self.assert_task_gaps(report,['task-scheduling','task-wait'])
                self.assertEqual(result['status'],'paused')
                blocked,text=result['text_output'].split(':')
                self.assertEqual((int(blocked),text),(4,'prior'))

    def test_dynamic_and_over_budget_loop_keep_reads_and_wait_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        for bound, has_input in (('limit',True),('33',False)):
            with self.subTest(bound=bound):
                child=f"""PROGRAM CHILD
VAR i,limit,payload:INTEGER
BEGIN
  FOR i=1 TO {bound} DO
    IF i=33 THEN
      WRITE(payload)
      PAUSE
    ENDIF
  ENDFOR
END CHILD
"""
                report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
                required=[('variable','CHILD','PAYLOAD','conditional')]
                if has_input:
                    required.append(('variable','CHILD','LIMIT','conditional'))
                self.assert_inputs(report,required)
                self.assertIn('condition-source',[row['code'] for row in report['unresolved']])

    def test_narrow_counters_reach_domain_endpoints_and_restore_their_cleanup_markers(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        cases=(('BYTE','254 TO 255',[254,255],{'unknown_byte':True}),
               ('SHORT','-32767 DOWNTO -32768',[-32767,-32768],{'uninitialized':True}))
        for kind,bounds,expected,marker in cases:
            with self.subTest(kind=kind):
                child=f"""PROGRAM CHILD
VAR i:{kind}
BEGIN
  FOR i={bounds} DO
    PAUSE
    WRITE(i,CR)
  ENDFOR
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assert_inputs(report,[])
                self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                             'task-wait','task-continuation'])
                self.assertEqual(result['status'],'completed')
                self.assertEqual([int(line) for line in result['text_output'].splitlines()],expected)
                self.assertEqual(result['programs']['CHILD']['values']['I'],marker)

    def test_indexed_record_counter_preserves_captured_leaf_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_type=STRUCTURE tally:SHORT ENDSTRUCTURE
VAR items:ARRAY[2,2] OF row_type slot,h,s,unused:INTEGER
BEGIN
  slot=1
  items[2,2].tally=55
  FOR items[slot,1].tally=1 TO items[slot,1].tally+1 DO
    IF items[1,1].tally=1 THEN
      OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
      slot=2
    ELSE
      CLOSE_TPE(h,s)
    ENDIF
    PAUSE
    WRITE(items[1,1].tally,CR)
  ENDFOR
  IF UNINIT(items[1,1].tally) AND (items[2,2].tally=55) THEN
    WRITE('clear')
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,first,ready,second,cleanup=result['text_output'].splitlines()
        blocked_status,previous=blocked.split(':')
        ready_status,current=ready.split(':')
        self.assertEqual((int(blocked_status),previous,int(first),int(ready_status),current,int(second),cleanup),
                         (4,'prior',1,0,'ready',2,'clear'))

    def test_out_of_domain_narrow_bounds_do_not_establish_a_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        cases=(('BYTE','256 DOWNTO 254',7),('BYTE','254 TO 256',{'unknown_byte':True}),
               ('SHORT','32767 DOWNTO 32765',7),('SHORT','32765 TO 32767',{'uninitialized':True}))
        for kind,bounds,value_after_error in cases:
            with self.subTest(kind=kind,bounds=bounds):
                child=f"""PROGRAM CHILD
VAR i:{kind}
BEGIN
  i=7
  FOR i={bounds} DO
    PAUSE
  ENDFOR
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'],'failed')
                self.assertIn('FOR bounds require initialized values',result['error']['message'])
                self.assertEqual(result['programs']['CHILD']['values']['I'],value_after_error)

    def test_unknown_composite_selection_keeps_the_parent_wait_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
END MAIN
"""
        loops=(
            ('FOR cells[slot]=1 TO 1 DO PAUSE ENDFOR','dynamic-address'),
            ('FOR i=1 TO 1 DO cells[slot]=i PAUSE ENDFOR','dynamic-address'),
            ('FOR i=1 TO 1 DO WRITE(cells[3]) PAUSE ENDFOR','selection'),
        )
        for loop,problem in loops:
            with self.subTest(loop=loop):
                child=f"""PROGRAM CHILD
VAR cells:ARRAY[2] OF INTEGER slot,i,h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  {loop}
END CHILD
"""
                report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
                inputs=[('variable','CHILD','SLOT','conditional')] if problem=='dynamic-address' else []
                self.assert_inputs(report,inputs)
                codes=[row['code'] for row in report['unresolved']]
                self.assertIn(problem,codes)
                self.assertIn('condition-source',codes)
                self.assertIn('teach-register',codes)

    def test_nested_child_procedures_keep_locals_and_captured_arguments_at_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR slot,seed,unused,duration:INTEGER cells:ARRAY[2] OF INTEGER
ROUTINE inner(amount:INTEGER; output:INTEGER)
VAR h,s:INTEGER i:SHORT
BEGIN
  FOR i=1 TO 1 DO
    OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
    slot=2
    seed=90
    PAUSE
    CLOSE_TPE(h,s)
    output=amount+i
    RETURN
  ENDFOR
  DELAY duration
END inner
ROUTINE outer(value:INTEGER; output:INTEGER)
CONST addend=2
VAR local_value:INTEGER
BEGIN
  local_value=value+addend
  inner(local_value+1,output)
  output=output+local_value
  PAUSE
  output=output+1
END outer
BEGIN
  slot=1
  seed=3
  cells[2]=99
  outer((seed),cells[slot])
  IF (cells[1]=13) AND (cells[2]=99) THEN
    WRITE(cells[1],':',cells[2])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(tuple(map(int,output.split(':'))),(13,99))

    def test_procedure_return_clears_a_captured_global_counter_before_caller_resumes(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR i:SHORT unused:INTEGER
ROUTINE work
BEGIN
  FOR i=1 TO 2 DO
    PAUSE
    RETURN
  ENDFOR
END work
BEGIN
  work()
  IF UNINIT(i) THEN WRITE('clear') ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'clear')
        self.assertEqual(result['programs']['CHILD']['values']['I'],{'uninitialized':True})

    def test_recursive_child_procedure_keeps_conditional_inputs_and_wait_gap(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR needed:INTEGER
ROUTINE chain
BEGIN
  WRITE(needed)
  chain()
  PAUSE
END chain
BEGIN
  chain()
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        self.assert_inputs(report,[('variable','CHILD','NEEDED','conditional')])
        codes=[row['code'] for row in report['unresolved']]
        self.assertIn('routine',codes)
        self.assertIn('condition-source',codes)

    def test_reentered_child_procedure_starts_with_fresh_locals(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR unused:INTEGER
ROUTINE park(label_no:INTEGER)
VAR prior_value:INTEGER
BEGIN
  IF UNINIT(prior_value) THEN WRITE(label_no,CR) ELSE WRITE(unused) ENDIF
  prior_value=label_no
  PAUSE
END park
BEGIN
  park(1)
  park(2)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual([int(line) for line in result['text_output'].splitlines()],[1,2])

    def test_paused_procedure_reports_only_the_reached_input_with_its_routine_location(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR payload,late:INTEGER
ROUTINE take_input
BEGIN
  WRITE(payload)
  PAUSE
  WRITE(late)
END take_input
BEGIN
  take_input()
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        self.assert_inputs(report,[('variable','CHILD','PAYLOAD','conditional')])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        locations=report['inputs'][0]['locations']
        self.assertEqual([(row['program'],row['routine']) for row in locations],[('CHILD','TAKE_INPUT')])

    def test_linked_child_procedures_resume_in_their_pinned_modules(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR slot,unused:INTEGER cells:ARRAY[2] OF INTEGER
ROUTINE bridge(seed:INTEGER; output:INTEGER; selected:INTEGER) FROM LIBA
BEGIN
  slot=1
  cells[2]=99
  bridge(3,cells[slot],slot)
  IF (cells[1]=13) AND (cells[2]=99) THEN
    WRITE(cells[1],':',cells[2])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library_a="""PROGRAM LIBA
ROUTINE work(amount:INTEGER; output:INTEGER; selected:INTEGER) FROM LIBB
ROUTINE bridge(seed:INTEGER; output:INTEGER; selected:INTEGER)
CONST offset=2
VAR intermediate:INTEGER
BEGIN
  intermediate=seed+offset
  work(intermediate+1,output,selected)
  output=output+intermediate
  PAUSE
  output=output+1
END bridge
BEGIN
END LIBA
"""
        library_b="""PROGRAM LIBB
ROUTINE bridge(output:INTEGER)
BEGIN
  output=output+1
END bridge
ROUTINE work(amount:INTEGER; output:INTEGER; selected:INTEGER)
VAR h,s:INTEGER text:STRING[8]
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  selected=2
  PAUSE
  GET_TPE_STR_REG(1,text,s)
  WRITE(text,CR)
  CLOSE_TPE(h,s)
  output=amount
  bridge(output)
  RETURN
END work
BEGIN
END LIBB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIBA',library_a),('LIBB',library_b)],
                                   callers={'CHILD':'Shared'})
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        locations=report['inputs'][0]['locations']
        self.assertCountEqual([(row['program'],row['routine']) for row in locations],
                              [('MAIN',None),('LIBB','WORK')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,inside,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,inside,int(next_status),current),(4,'prior','ready',0,'ready'))
        self.assertEqual(tuple(map(int,output.split(':'))),(13,99))

    def test_shared_library_globals_only_widen_reached_segments(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
END MAIN
"""
        child="""PROGRAM CHILD
ROUTINE work FROM LIB
BEGIN
  work()
END CHILD
"""
        for body,reached in (('WRITE(shared_value) PAUSE',True),('PAUSE WRITE(shared_value)',False)):
            with self.subTest(body=body):
                library=f"""PROGRAM LIB
VAR shared_value:INTEGER
ROUTINE work
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  {body}
END work
BEGIN
END LIB
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)],replay=not reached)
                if reached:
                    self.assert_inputs(report,[('variable','LIB','SHARED_VALUE','conditional')])
                    codes=[row['code'] for row in report['unresolved']]
                    self.assertIn('condition-source',codes)
                    self.assertIn('teach-register',codes)
                else:
                    self.assert_inputs(report,[])
                    self.assert_task_gaps(report,['task-scheduling','task-wait'])
                    self.assertEqual(result['status'],'paused')
                    values=result['programs']['MAIN']['values']
                    self.assertEqual((values['S'],values['TEXT']),(4,'prior'))

    def test_missing_or_mismatched_external_procedure_keeps_wait_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR payload:INTEGER
ROUTINE work(amount:INTEGER) FROM LIB
BEGIN
  work(payload)
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE work(amount:REAL)
BEGIN
  PAUSE
END work
BEGIN
END LIB
"""
        for additional in ([],[('LIB',library)]):
            with self.subTest(modules=len(additional)):
                report,_=self.prepare([('MAIN',main),('CHILD',child),*additional],replay=False)
                self.assert_inputs(report,[('variable','CHILD','PAYLOAD','conditional')])
                codes=[row['code'] for row in report['unresolved']]
                self.assertIn('routine',codes)
                self.assertIn('condition-source',codes)

    def test_function_resume_assigns_to_the_cell_selected_after_forwarded_return(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR cells:ARRAY[2] OF INTEGER slot,unused:INTEGER
ROUTINE relay(selected:INTEGER):REAL FROM LIB
BEGIN
  slot=1
  cells[1]=99
  cells[2]=88
  cells[slot]=(relay(slot))
  PAUSE
  IF (cells[1]=99) AND (cells[2]=6) THEN
    WRITE(cells[1],':',cells[2])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE work(selected:INTEGER):REAL
VAR h,s:INTEGER i:SHORT
BEGIN
  FOR i=3 TO 3 DO
    OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
    PAUSE
    CLOSE_TPE(h,s)
    selected=2
    RETURN i+3.75
  ENDFOR
  RETURN 0.0
END work
ROUTINE relay(selected:INTEGER):REAL
BEGIN
  RETURN (work(selected))
END relay
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(tuple(map(int,output.split(':'))),(99,6))

    def test_invalid_narrow_function_return_cannot_establish_a_later_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR n:SHORT
ROUTINE work:SHORT
BEGIN
  PAUSE
  RETURN 32767
END work
BEGIN
  n=17
  n=work()
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('uninitialized',result['error']['message'].lower())
        self.assertEqual(result['programs']['CHILD']['values']['N'],17)

    def test_compound_assignment_stops_before_the_unreached_function_suffix(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR before_pause,after_pause,n:INTEGER
ROUTINE work:INTEGER
BEGIN
  WRITE(before_pause)
  PAUSE
  RETURN after_pause
END work
BEGIN
  n=1+work()
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        self.assert_inputs(report,[('variable','CHILD','BEFORE_PAUSE','conditional')])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])

    def test_if_uses_the_completed_function_value_then_resumes_in_the_selected_arm(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s,unused:INTEGER chosen:BOOLEAN
ROUTINE check_handle(opened:INTEGER):BOOLEAN FROM LIB
BEGIN
  IF (check_handle(h)) THEN
    CLOSE_TPE(h,s)
    chosen=FALSE
    PAUSE
    IF NOT chosen THEN WRITE('branch') ELSE WRITE(unused) ENDIF
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE check_handle(opened:INTEGER):BOOLEAN
VAR s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,opened,s)
  PAUSE
  RETURN s=0
END check_handle
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,branch=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current,branch),(4,'prior',0,'ready','branch'))

    def test_select_retains_selector_and_first_match_across_later_label_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s,choice,trace,unused:INTEGER
ROUTINE pick:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  RETURN choice
END pick
ROUTINE first_label:INTEGER
BEGIN
  trace=trace*10+1
  choice=99
  PAUSE
  RETURN 7
END first_label
ROUTINE later_label:INTEGER
BEGIN
  trace=trace*10+2
  CLOSE_TPE(h,s)
  PAUSE
  RETURN 7
END later_label
BEGIN
  trace=0
  choice=7
  SELECT (pick()) OF
    CASE((first_label()),choice):
      IF (trace=12) AND (choice=99) THEN WRITE('first') ELSE WRITE(unused) ENDIF
    CASE(later_label()): WRITE(unused)
    ELSE: WRITE(unused)
  ENDSELECT
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation','task-wait',
                                     'task-continuation','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        first,second,third,branch=result['text_output'].splitlines()
        pairs=[line.split(':') for line in (first,second,third)]
        self.assertEqual([(int(status),text) for status,text in pairs],[(4,'prior'),(4,'prior'),(0,'ready')])
        self.assertEqual(branch,'first')

    def test_select_still_pauses_in_later_label_after_earlier_match(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END MAIN
"""
        child="""PROGRAM CHILD
VAR late,skipped:INTEGER
ROUTINE hold_label:INTEGER
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  RETURN 2
END hold_label
ROUTINE later_label:INTEGER
BEGIN
  RETURN late
END later_label
BEGIN
  SELECT 1 OF
    CASE(1): WRITE(skipped)
    CASE(hold_label()): WRITE(skipped)
    CASE(1+later_label()): WRITE(skipped)
  ENDSELECT
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        status,text=result['text_output'].split(':')
        self.assertEqual((int(status),text),(4,'prior'))

    def test_unresolved_case_value_keeps_possible_arm_reads_and_wait_gap(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR supplied,chosen,otherwise:INTEGER
ROUTINE dynamic_label:INTEGER
BEGIN
  PAUSE
  RETURN supplied
END dynamic_label
BEGIN
  SELECT 7 OF
    CASE(dynamic_label()): WRITE(chosen) PAUSE
    ELSE: WRITE(otherwise)
  ENDSELECT
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        self.assert_inputs(report,[('variable','CHILD',name,'conditional')
                                   for name in ('SUPPLIED','CHOSEN','OTHERWISE')])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])

    def test_paused_for_bounds_keep_the_original_counter_and_use_its_post_bound_value(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR cells:ARRAY[2] OF INTEGER slot,h,s,trace,unused:INTEGER
ROUTINE seed_value(selected:INTEGER):INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  selected=2
  PAUSE
  RETURN 2
END seed_value
ROUTINE end_value(counter:INTEGER):INTEGER
VAR initialized:INTEGER
BEGIN
  initialized=counter
  counter=1
  CLOSE_TPE(h,s)
  PAUSE
  RETURN initialized
END end_value
BEGIN
  slot=1
  cells[1]=77
  cells[2]=99
  trace=0
  FOR cells[slot]=(seed_value(slot)) TO end_value(cells[1]) DO
    trace=trace*10+cells[1]
  ENDFOR
  IF UNINIT(cells[1]) AND (trace=12) AND (cells[2]=99) THEN
    WRITE(trace,':',cells[2])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(tuple(map(int,output.split(':'))),(12,99))
        self.assertEqual(result['programs']['CHILD']['values']['CELLS'],[{'uninitialized':True},99])

    def test_pausing_while_and_repeat_functions_run_on_their_respective_sides_of_the_body(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        cases=(('WHILE (check_test(n)) DO n=n+1 ENDWHILE','value<1',12,1),
               ('REPEAT n=n+1 UNTIL check_test(n)','value>=2',23,2))
        for loop,predicate,trace,count in cases:
            with self.subTest(loop=loop):
                child=f"""PROGRAM CHILD
VAR n,recorded,unused:INTEGER
ROUTINE check_test(value:INTEGER):BOOLEAN
BEGIN
  recorded=recorded*10+value+1
  PAUSE
  RETURN {predicate}
END check_test
BEGIN
  n=0
  recorded=0
  {loop}
  IF (recorded={trace}) AND (n={count}) THEN
    WRITE(recorded,':',n)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assert_inputs(report,[])
                self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                             'task-wait','task-continuation'])
                self.assertEqual(result['status'],'completed')
                self.assertEqual(tuple(map(int,result['text_output'].split(':'))),(trace,count))

    def test_bounded_array_operands_feed_pausing_loop_bounds_tests_and_samples(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
VAR grid:ARRAY[2,1,2] OF INTEGER flags:ARRAY[2] OF INTEGER
    supplied,index_value,dimension,picks,axes,idx,total,runs,reached,unused:INTEGER
ROUTINE pick:INTEGER VAR saved:INTEGER BEGIN
  saved=index_value picks=picks+1
  PAUSE
  RETURN saved
END pick
ROUTINE axis:INTEGER VAR saved:INTEGER BEGIN
  saved=dimension axes=axes+1 index_value=99
  PAUSE
  RETURN saved
END axis
BEGIN
  index_value=(supplied AND 1)+{index_offset}
  dimension=(supplied AND 1)+{axis_offset}
  flags[1]=1 flags[2]=1
  picks=0 axes=0 idx=90 total=0 runs=0
  {statement}
  IF {accepted} THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'for': ("""FOR idx=ARRAY_LEN(grid[pick()],axis()) TO 2 DO
    total=total+idx
    runs=runs+1
    IF runs=1 THEN PAUSE ENDIF
  ENDFOR""", '((total=2) OR (total=3)) AND UNINIT(idx)', 3, 1, 1, 2),
            'while': ('WHILE flags[pick()]>total DO total=total+1 ENDWHILE', 'total=1', 2, 2, 0, 1),
            'repeat': ("""REPEAT
    total=total+1
    IF total=2 THEN
      FOR flags[1]=2 TO 1 DO ENDFOR
      FOR flags[2]=2 TO 1 DO ENDFOR
    ENDIF
  UNTIL UNINIT(flags[pick()])""", 'total=2', 2, 2, 0, 2),
            'repeat-sample': ("""REPEAT
    total=total+1
    IF total=2 THEN flags[1]=0 flags[2]=0 ENDIF
  UNTIL (total>=2) AND EVAL(flags[pick()]>0)""", '(total=2) AND (picks=1)', 1, 1, 0, 2),
        }

        def run(case, *, invalid=None):
            statement, accepted, pauses, picks, axes, total = cases[case]
            if invalid:
                pauses = 1 if invalid == 'index' else 2
            handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * pauses)
            body = child.format(statement=statement, accepted=accepted, index_offset=2 if invalid == 'index' else 1,
                                axis_offset=2 if invalid == 'axis' else 1)
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=81),
            ])
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            if invalid:
                expected = 'Array index 3 outside 1..2' if invalid == 'index' else 'ARRAY_LEN dimension 3 outside 1..2'
                self.assertIn(expected, result['error']['message'])
                expected_total = 1 if case == 'repeat-sample' else 0
                self.assertEqual((values['TOTAL'], values['PICKS'], values['AXES'], values['IDX']),
                                 (expected_total, 1, int(invalid == 'axis'), 90))
                return
            self.assertEqual(result['text_output'], ' 81')
            self.assertEqual((values['TOTAL'], values['PICKS'], values['AXES']), (total, picks, axes))
            if case == 'for':
                self.assertEqual(values['IDX'], {'uninitialized': True})
            elif case == 'repeat':
                self.assertEqual(values['FLAGS'], [{'uninitialized': True}] * 2)
            elif case == 'repeat-sample':
                self.assertEqual(values['FLAGS'], [0, 0])
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case in cases:
            with self.subTest(case=case):
                run(case)
        for case, invalid in (('for', 'axis'), ('while', 'index'), ('repeat-sample', 'index')):
            with self.subTest(case=case, invalid=invalid):
                run(case, invalid=invalid)

    def test_invalid_resumed_narrow_final_bound_keeps_the_next_wait_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR count:BYTE
ROUTINE end_value:INTEGER
BEGIN
  PAUSE
  RETURN 256
END end_value
BEGIN
  FOR count=254 TO end_value() DO
    PAUSE
  ENDFOR
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('BYTE FOR bounds',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['COUNT'],{'unknown_byte':True})

    def test_unresolved_resumed_loop_function_preserves_possible_body_reads(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR payload:INTEGER supplied:BOOLEAN
ROUTINE check_test:BOOLEAN
BEGIN
  PAUSE
  RETURN supplied
END check_test
BEGIN
  WHILE check_test() DO
    WRITE(payload)
    PAUSE
  ENDWHILE
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        self.assert_inputs(report,[('variable','CHILD','PAYLOAD','conditional'),
                                   ('variable','CHILD','SUPPLIED','conditional')])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])

    def test_compound_assignment_captures_left_values_and_keeps_integer_and_eager(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR prior,h,s,answer,unused:INTEGER
ROUTINE first_value:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  prior=70
  PAUSE
  RETURN 2
END first_value
ROUTINE second_value:INTEGER
BEGIN
  CLOSE_TPE(h,s)
  prior=90
  PAUSE
  RETURN 255
END second_value
BEGIN
  prior=4
  answer=(prior+first_value())*10+(0 AND second_value())+(6 DIV 2)
  IF (answer=63) AND (prior=90) THEN WRITE(answer) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,answer=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(int(answer),63)

    def test_paused_boolean_short_circuits_a_routine_and_continues_at_the_next_operand(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR trace,unused:INTEGER
ROUTINE gate:BOOLEAN
BEGIN
  trace=trace*10+1
  PAUSE
  RETURN TRUE
END gate
ROUTINE unused_operand:BOOLEAN
BEGIN
  WRITE(unused)
  PAUSE
  RETURN FALSE
END unused_operand
ROUTINE last_test:BOOLEAN
BEGIN
  trace=trace*10+2
  PAUSE
  RETURN FALSE
END last_test
BEGIN
  trace=0
  IF (gate() OR unused_operand()) AND NOT last_test() THEN WRITE(trace) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(int(result['text_output']),12)

    def test_unknown_boolean_keeps_the_possible_pausing_operand_visible(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR supplied:BOOLEAN optional:INTEGER
ROUTINE gate:BOOLEAN
BEGIN
  PAUSE
  RETURN supplied
END gate
ROUTINE alternate:BOOLEAN
BEGIN
  WRITE(optional)
  PAUSE
  RETURN TRUE
END alternate
BEGIN
  IF gate() OR alternate() THEN WRITE('done') ENDIF
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        self.assert_inputs(report,[('variable','CHILD','SUPPLIED','conditional'),
                                   ('variable','CHILD','OPTIONAL','conditional')])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])

    def test_compound_repeat_test_resumes_at_the_call_each_iteration(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR n,unused:INTEGER
ROUTINE endpoint:INTEGER
BEGIN
  PAUSE
  RETURN 3
END endpoint
BEGIN
  n=0
  REPEAT
    n=n+1
  UNTIL (n+1=endpoint()) AND (n>=2)
  IF n=2 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(int(result['text_output']),2)

    def test_repeat_eval_sample_preceding_a_pausing_operand_stays_visible(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR sampled:INTEGER
ROUTINE gate:BOOLEAN
BEGIN
  PAUSE
  RETURN TRUE
END gate
BEGIN
  REPEAT
    WRITE('begin')
  UNTIL gate() OR (EVAL(sampled)=1)
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        self.assert_inputs(report,[('variable','CHILD','SAMPLED','conditional')])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])

    def test_nested_repeat_captures_finish_before_live_test_and_are_reused(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR n,h,s,trace,unused:INTEGER
ROUTINE first_term:INTEGER
BEGIN
  trace=trace*10+1
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  RETURN 1
END first_term
ROUTINE second_term:INTEGER
BEGIN
  trace=trace*10+2
  CLOSE_TPE(h,s)
  PAUSE
  RETURN 1
END second_term
ROUTINE live_gate:BOOLEAN
BEGIN
  trace=trace*10+3
  PAUSE
  RETURN TRUE
END live_gate
BEGIN
  n=0
  trace=0
  REPEAT
    n=n+1
  UNTIL live_gate() AND (n>=EVAL(EVAL(first_term())+EVAL(second_term())))
  IF trace=1233 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(int(output),2)
        self.assertEqual(result['programs']['CHILD']['values']['TRACE'],1233)

    def test_repeat_reentry_takes_a_fresh_capture_through_a_linked_routine(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR i,trace:INTEGER
ROUTINE sample(value:INTEGER; trace:INTEGER):BOOLEAN FROM LIBA
BEGIN
  trace=0
  FOR i=1 TO 2 DO
    REPEAT
      WRITE(i)
    UNTIL TRUE OR EVAL(sample((i),trace))
  ENDFOR
END CHILD
"""
        library="""PROGRAM LIBA
ROUTINE sample(value:INTEGER; trace:INTEGER):BOOLEAN
BEGIN
  trace=trace*10+value
  PAUSE
  RETURN FALSE
END sample
BEGIN
END LIBA
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIBA',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'].split(),['1','2'])
        self.assertEqual(result['programs']['CHILD']['values']['TRACE'],12)

    def test_invalid_repeat_capture_prevents_a_later_capture_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
VAR zero,reached:INTEGER routes:ARRAY[1] OF route_t
ROUTINE later_sample:REAL
BEGIN
  reached=1
  PAUSE
  RETURN 1.0
END later_sample
BEGIN
  reached=0
  REPEAT
    {body}
  UNTIL TRUE OR (EVAL({sample})=EVAL(later_sample()))
END CHILD
"""
        cases=(
            ('zero=0','SQRT(zero-1)','SQRT argument must not be negative'),
            ('FOR zero=1 TO 1 DO reached=0 ENDFOR','SQRT(zero)','uninitialized'),
            ('reached=0','PATH_LEN(EVAL(routes[2]))','Array index 2 outside 1..1'),
        )
        for body,sample,error in cases:
            with self.subTest(sample=sample):
                source=child.format(body=body,sample=sample)
                report,result=self.prepare([('MAIN',main),('CHILD',source)])
                self.assert_inputs(report,[])
                self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'],'failed')
                self.assertIn(error,result['error']['message'])
                self.assertEqual(result['programs']['CHILD']['values']['REACHED'],0)

    def test_repeat_captures_selected_path_before_live_edits_and_reuses_it(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER unused_field:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE limit:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR routes:ARRAY[2] OF route_t iterations,s,unused:INTEGER
ROUTINE choose_route:INTEGER
BEGIN
  PAUSE
  RETURN 1
END choose_route
ROUTINE gate:BOOLEAN
BEGIN
  routes[1].limit=99
  APPEND_NODE(routes[1],s)
  PAUSE
  RETURN TRUE
END gate
BEGIN
  routes[1].limit=2
  APPEND_NODE(routes[1],s)
  routes[1,1].amount=7
  iterations=0
  REPEAT
    iterations=iterations+1
  UNTIL gate() AND (PATH_LEN(EVAL(routes[choose_route()]))=1) AND (iterations>=EVAL(EVAL(routes[1]).limit)) AND (EVAL(routes[1])[1].amount=7)
  IF iterations=2 THEN WRITE(iterations) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 2')
        route=result['programs']['CHILD']['values']['ROUTES'][0]
        self.assertEqual((route['data']['LIMIT'],len(route['nodes'])),(99,3))

    def test_repeat_captures_path_result_from_pinned_routine_for_pausing_live_selector(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        path_types="""TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
"""
        child=f"""PROGRAM CHILD
{path_types}VAR n,unused:INTEGER
ROUTINE route:route_t FROM LIB
ROUTINE choose_node:INTEGER
BEGIN
  PAUSE
  RETURN 1
END choose_node
BEGIN
  REPEAT
    n=7
  UNTIL EVAL(route())[choose_node()].amount=n
  IF n=7 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library=f"""PROGRAM LIB
{path_types}ROUTINE route:route_t
VAR local_path:route_t s:INTEGER
BEGIN
  APPEND_NODE(local_path,s)
  local_path[1].amount=7
  PAUSE
  RETURN local_path
END route
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 7')

    def test_using_forwarded_path_slot_follows_live_node_while_nested_using_keeps_its_record(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        types="""TYPE detail_t=STRUCTURE mark:INTEGER ENDSTRUCTURE
     row_t=STRUCTURE amount:INTEGER detail:detail_t ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
"""
        child=f"""PROGRAM CHILD
{types}VAR route:route_t s,result,unused:INTEGER
ROUTINE edit(item:route_t; slot:row_t):INTEGER FROM LIB
BEGIN
  APPEND_NODE(route,s)
  APPEND_NODE(route,s)
  route[1].amount=11
  route[1].detail.mark=101
  route[2].amount=22
  route[2].detail.mark=202
  result=edit(route,route[1])
  IF (result=128) AND (route[1].amount=23) AND (route[1].detail.mark=202) THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library=f"""PROGRAM LIB
{types}ROUTINE edit(item:route_t; slot:row_t):INTEGER
VAR s:INTEGER
BEGIN
  USING slot DO
    USING detail DO
      DELETE_NODE(item,1,s)
      PAUSE
      mark=mark+4
      amount=amount+1
      RETURN mark+amount
    ENDUSING
  ENDUSING
  RETURN 0
END edit
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 128')
        self.assertEqual(result['programs']['CHILD']['values']['ROUTE']['nodes'],
                         [{'AMOUNT':23,'DETAIL':{'MARK':202}}])

    def test_using_vacant_path_slot_and_pausing_uninit_selector_follow_the_original_list(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        types="""TYPE row_t=STRUCTURE samples:ARRAY[2] OF INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
"""
        child=f"""PROGRAM CHILD
{types}VAR route:route_t s,result,unused:INTEGER
ROUTINE fill(item:route_t; slot:row_t):INTEGER FROM LIB
BEGIN
  APPEND_NODE(route,s)
  route[1].samples[2]=77
  result=fill(route,route[1])
  IF (result=19) AND (route[1].samples[2]=19) THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
        for replace_list in (False, True):
            with self.subTest(replace_list=replace_list):
                before_append='COPY_PATH(item,0,0,item,s)' if replace_list else ''
                library=f"""PROGRAM LIB
{types}ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick
ROUTINE fill(item:route_t; slot:row_t):INTEGER
VAR s:INTEGER
BEGIN
  DELETE_NODE(item,1,s)
  USING slot DO
    PAUSE
    {before_append}
    APPEND_NODE(item,s)
    IF UNINIT(samples[pick()]) THEN samples[2]=19 ENDIF
    IF NOT UNINIT(samples[2]) THEN RETURN samples[2] ENDIF
  ENDUSING
  RETURN 0
END fill
BEGIN
END LIB
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
                if replace_list:
                    self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
                    self.assertEqual(result['status'],'failed')
                    self.assertEqual(result['text_output'],'')
                else:
                    self.assert_inputs(report,[])
                    self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
                    self.assertEqual(result['status'],'completed',result['error'])
                    self.assertEqual(result['text_output'],' 19')

    def test_scalar_uninit_keeps_path_field_receiver_during_pausing_subscript(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE samples:ARRAY[2] OF INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR route:route_t s,unused:INTEGER
ROUTINE choose_sample:INTEGER
BEGIN
  PAUSE
  DELETE_NODE(route,1,s)
  RETURN 1
END choose_sample
BEGIN
  APPEND_NODE(route,s)
  APPEND_NODE(route,s)
  route[2].samples[1]=12
  IF UNINIT(route[1].samples[choose_sample()]) THEN
    WRITE(route[1].samples[1])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 12')

    def test_path_slot_and_field_arguments_survive_a_later_pausing_path_edit(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR routes:ARRAY[2] OF route_t s,result,unused:INTEGER
ROUTINE edit(slot:row_t; cell,delta:INTEGER):INTEGER FROM LIB
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick
ROUTINE discard:INTEGER
BEGIN
  PAUSE
  DELETE_NODE(routes[2],1,s)
  RETURN 3
END discard
BEGIN
  APPEND_NODE(routes[2],s)
  APPEND_NODE(routes[2],s)
  routes[2,1].amount=11
  routes[2,2].amount=22
  result=edit(routes[pick(),1],routes[2][1].amount,discard())
  IF (result=37) AND (PATH_LEN(routes[2])=1) AND (routes[2,1].amount=25) THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library="""PROGRAM LIB
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
ROUTINE inspect(sample:row_t):INTEGER
BEGIN
  sample.amount=sample.amount+1
  RETURN sample.amount-1
END inspect
ROUTINE edit(slot:row_t; cell,delta:INTEGER):INTEGER
BEGIN
  PAUSE
  slot.amount=slot.amount+delta
  cell=cell+1
  RETURN inspect((slot))+cell
END edit
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 37')
        self.assertEqual(result['programs']['CHILD']['values']['ROUTES'][1]['nodes'],[{'AMOUNT':25}])

    def test_path_slot_arguments_keep_old_header_and_shifted_node_when_pinned_call_replaces_path(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        types="""TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
"""
        child=f"""PROGRAM CHILD
{types}VAR route,replacement:route_t s,result,unused:INTEGER
ROUTINE edit(live,source:route_t; node,header:row_t; cell:INTEGER):INTEGER FROM LIB
BEGIN
  route.amount=7
  APPEND_NODE(route,s)
  APPEND_NODE(route,s)
  route[1].amount=11
  route[2].amount=22
  replacement.amount=30
  APPEND_NODE(replacement,s)
  replacement[1].amount=40
  result=edit(route,replacement,route[1],route[0],route.amount)
  IF (result=32) AND (route.amount=30) AND (route[1].amount=40) THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library=f"""PROGRAM LIB
{types}ROUTINE edit(live,source:route_t; node,header:row_t; cell:INTEGER):INTEGER
VAR s:INTEGER
BEGIN
  DELETE_NODE(live,1,s)
  PAUSE
  COPY_PATH(source,0,0,live,s)
  header.amount=header.amount+1
  node.amount=node.amount+2
  RETURN node.amount+cell
END edit
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 32')
        self.assertEqual(result['programs']['CHILD']['values']['ROUTE'],
                         {'data':{'AMOUNT':30},'nodes':[{'AMOUNT':40}]})

    def test_vacant_path_slot_forwards_through_pause_and_recovers_only_in_its_own_list(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        types="""TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
"""
        child=f"""PROGRAM CHILD
{types}VAR route:route_t s,unused:INTEGER
ROUTINE fill(item:route_t; slot:row_t) FROM LIB
ROUTINE drop_first(slot:row_t)
BEGIN
  DELETE_NODE(route,1,s)
  fill(route,slot)
END drop_first
BEGIN
  APPEND_NODE(route,s)
  route[1].amount=17
  drop_first(route[1])
  IF route[1].amount=29 THEN WRITE(route[1].amount) ELSE WRITE(unused) ENDIF
END CHILD
"""
        for replace_list in (False, True):
            with self.subTest(replace_list=replace_list):
                before_append='COPY_PATH(item,0,0,item,s)' if replace_list else ''
                library=f"""PROGRAM LIB
{types}ROUTINE fill(item:route_t; slot:row_t)
VAR s:INTEGER
BEGIN
  PAUSE
  {before_append}
  APPEND_NODE(item,s)
  slot.amount=29
END fill
BEGIN
END LIB
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
                if replace_list:
                    codes=[row['code'] for row in report['unresolved']]
                    self.assertIn('condition-source',codes)
                    self.assertEqual(result['status'],'failed')
                    self.assertEqual(result['text_output'],'')
                else:
                    self.assert_inputs(report,[])
                    self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
                    self.assertEqual(result['status'],'completed',result['error'])
                    self.assertEqual(result['text_output'],' 29')

    def test_argument_subscript_pause_keeps_descendant_of_loaded_path_slot(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE samples:ARRAY[2] OF INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR route:route_t s,result,unused:INTEGER
ROUTINE select_sample:INTEGER
BEGIN
  PAUSE
  DELETE_NODE(route,1,s)
  RETURN 2
END select_sample
ROUTINE update(cell:INTEGER)
BEGIN
  cell=cell+1
  result=cell
END update
ROUTINE forward(slot:row_t)
BEGIN
  update(slot.samples[select_sample()])
END forward
BEGIN
  APPEND_NODE(route,s)
  APPEND_NODE(route,s)
  route[1].samples[2]=11
  route[2].samples[2]=22
  forward(route[1])
  IF (result=12) AND (route[1].samples[2]=22) THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 12')

    def test_using_path_bank_node_survives_deletion_during_later_selector_and_pinned_call(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
     option_t=STRUCTURE bonus:INTEGER ENDSTRUCTURE
VAR routes:ARRAY[2] OF route_t options:ARRAY[1] OF option_t
    s,result,unused:INTEGER
ROUTINE bump(cell:INTEGER) FROM LIB
ROUTINE choose_option:INTEGER
BEGIN
  PAUSE
  DELETE_NODE(routes[2],1,s)
  RETURN 1
END choose_option
BEGIN
  APPEND_NODE(routes[2],s)
  APPEND_NODE(routes[2],s)
  routes[2,1].amount=11
  routes[2,2].amount=22
  options[1].bonus=3
  USING routes[2,1],options[choose_option()] DO
    bump(amount)
    result=amount+bonus
  ENDUSING
  IF (result=19) AND (routes[2,1].amount=22) THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE bump(cell:INTEGER)
BEGIN
  PAUSE
  cell=cell+5
END bump
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 19')
        self.assertEqual(result['programs']['CHILD']['values']['ROUTES'][1]['nodes'],[{'AMOUNT':22}])

    def test_bounded_using_selectors_retain_live_and_computed_path_records(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE detail_t=STRUCTURE note:INTEGER ENDSTRUCTURE
     row_t=STRUCTURE amount:INTEGER detail:detail_t ENDSTRUCTURE
     option_t=STRUCTURE bonus:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR source,replacement,last:route_t bank:ARRAY[2] OF route_t seed:row_t options:ARRAY[2] OF option_t
    supplied,row_index,node_index,option_index,visits,option_visits,answer,status,reached,unused:INTEGER
    alternate:BOOLEAN
ROUTINE pick_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=row_index row_index=99
  {bank_edit}
  visits=visits+1
  PAUSE
  RETURN saved
END pick_bank
ROUTINE pick_node:INTEGER VAR saved:INTEGER BEGIN
  saved=node_index node_index=99
  {node_edit}
  visits=visits+1
  PAUSE
  RETURN saved
END pick_node
ROUTINE pick_option:INTEGER VAR saved:INTEGER BEGIN
  saved=option_index option_index=99
  COPY_PATH(last,0,0,source,status)
  COPY_PATH(last,0,0,bank[1],status) COPY_PATH(last,0,0,bank[2],status)
  visits=visits+1 option_visits=option_visits+1
  PAUSE
  RETURN saved
END pick_option
ROUTINE make_bank:ARRAY OF route_t BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN bank ENDIF
  PAUSE
  RETURN bank
END make_bank
ROUTINE make_route:route_t BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN bank[2] ENDIF
  PAUSE
  RETURN bank[1]
END make_route
BEGIN
  source.amount=7 source.detail.note=1
  bank[1].amount=31 bank[1].detail.note=2 bank[2].amount=41 bank[2].detail.note=3
  replacement.amount=70 replacement.detail.note=4 last.amount=91 last.detail.note=9
  seed.amount=11 seed.detail.note=101 APPEND_NODE(source,seed,status)
  seed.amount=12 seed.detail.note=102 APPEND_NODE(source,seed,status)
  seed.detail.note=8
  seed.amount=32 APPEND_NODE(bank[1],seed,status)
  seed.amount=33 APPEND_NODE(bank[1],seed,status)
  seed.amount=42 APPEND_NODE(bank[2],seed,status)
  seed.amount=43 APPEND_NODE(bank[2],seed,status)
  seed.amount=71 APPEND_NODE(replacement,seed,status)
  seed.amount=72 APPEND_NODE(replacement,seed,status)
  seed.amount=92 APPEND_NODE(last,seed,status)
  options[1].bonus=4 options[2].bonus=6
  row_index=(supplied AND 1)+1
  node_index=(supplied AND 1)+{node_offset}
  option_index=(supplied AND 1)+{option_offset}
  visits=0 option_visits=0 answer=99
  USING {record}, options[pick_option()] DO
    {field}={field}+bonus
    PAUSE
    answer={field}
  ENDUSING
  IF (visits<>{selector_pauses}) OR ({bad_answer}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        cases = {
            'direct-node': ('source[pick_node()]', 2, 1, (11, 12)),
            'direct-header': ('source[pick_node()]', 2, 0, (7, 11)),
            'direct-field': ('source[pick_node()].detail', 2, 1, (101, 102)),
            'bank-header': ('bank[pick_bank()]', 2, 1, (31, 70)),
            'bank-node': ('bank[pick_bank(),pick_node()]', 3, 1, (32, 33, 71, 72)),
            'computed-bank': ('make_bank()[pick_bank()]', 3, 1, (31, 41)),
            'computed-path': ('make_route()', 2, 1, (31, 41)),
        }

        def run(case, supplied, *, invalid=None):
            record, selector_pauses, offset, amounts = cases[case]
            bank_edit = 'COPY_PATH(replacement,0,0,bank[2],status)' if case in ('bank-header', 'computed-bank') else ''
            node_edit = ''
            if case.startswith('direct-'):
                node_edit = 'COPY_PATH(replacement,0,0,source,status)'
            elif case == 'bank-node':
                node_edit = 'COPY_PATH(replacement,0,0,bank[2],status)'
            legal = {amount + bonus for amount in amounts for bonus in (4, 6)}
            field = 'note' if case == 'direct-field' else 'amount'
            body = child.format(record=record, field=field, node_offset=2 if invalid == 'node' else offset,
                                option_offset=2 if invalid == 'option' else 1, selector_pauses=selector_pauses,
                                bank_edit=bank_edit, node_edit=node_edit,
                                bad_answer=' AND '.join(f'(answer<>{value})' for value in sorted(legal)))
            pauses = selector_pauses + 1 if not invalid else selector_pauses - int(invalid == 'node')
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                         dict(program='CHILD', path='REACHED', type='INTEGER', value=73)]
            inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional'), ('variable', 'CHILD', 'REACHED', 'conditional')]
            if case.startswith('computed-'):
                variables.append(dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)))
                inputs.append(('variable', 'CHILD', 'ALTERNATE', 'conditional'))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=variables)
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], selector_pauses - int(invalid == 'node'))
            self.assertEqual(values['OPTION_VISITS'], int(invalid != 'node'))
            if invalid:
                self.assertIn('PATH node index out of range' if invalid == 'node' else 'Array index 3', result['error']['message'])
                self.assertEqual(values['ANSWER'], 99)
                return
            self.assertEqual(result['text_output'], ' 73')
            selected = amounts[-1] if supplied else amounts[0]
            self.assertEqual(values['ANSWER'], selected + (6 if supplied else 4))
            last = {'data': {'AMOUNT': 91, 'DETAIL': {'NOTE': 9}},
                    'nodes': [{'AMOUNT': 92, 'DETAIL': {'NOTE': 8}}]}
            self.assertEqual(values['SOURCE'], last)
            self.assertEqual(values['BANK'], [last, last])
            self.assert_inputs(report, inputs)
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for invalid in ('node', 'option'):
            with self.subTest(invalid=invalid):
                run('direct-node', 1, invalid=invalid)


    def test_bounded_using_ordinary_array_selectors_keep_nested_record_binding(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE detail_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     row_t=STRUCTURE detail:detail_t cells:ARRAY[2] OF detail_t ENDSTRUCTURE
VAR grid:ARRAY[2,2] OF row_t rows:ARRAY[2] OF row_t
    supplied,column,first,second,visits,observed,reached,unused:INTEGER
ROUTINE pick(which:INTEGER):INTEGER VAR saved:INTEGER BEGIN
  IF which=1 THEN saved=first ELSE saved=second ENDIF
  visits=visits+1
  PAUSE
  RETURN saved
END pick
BEGIN
  {initialize}
  first=(supplied AND 1)+1 second=(column AND 1)+1
  visits=0 observed=0
  USING {record} DO
    first=99 second=99
    amount=amount+10
    PAUSE
    observed=amount
  ENDUSING
  IF (visits=2) AND (observed>=31) AND (observed<=34) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'matrix': ('grid[pick(1),pick(2)].detail', 'grid[{row},{col}].detail.amount'),
            'nested': ('rows[pick(1)].cells[pick(2)]', 'rows[{row}].cells[{col}].amount'),
        }
        handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * 3)
        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                record, cell = cases[case]
                indexes = ((1, 1), (1, 2), (2, 1), (2, 2))
                initialize = ' '.join(
                    f'{cell.format(row=row, col=col)}={amount}'
                    for amount, (row, col) in enumerate(indexes, 21)
                )
                body = child.format(record=record, initialize=initialize)
                report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                    dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                    dict(program='CHILD', path='COLUMN', type='INTEGER', value=1 - supplied),
                    dict(program='CHILD', path='REACHED', type='INTEGER', value=75),
                ])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['text_output'], ' 75')
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['FIRST'], values['SECOND'], values['VISITS']), (99, 99, 2))
                selected = 1 + supplied
                self.assertEqual(values['OBSERVED'], 31 + selected)
                if case == 'matrix':
                    observed = [item['DETAIL']['AMOUNT'] for row in values['GRID'] for item in row]
                else:
                    observed = [item['AMOUNT'] for row in values['ROWS'] for item in row['CELLS']]
                expected = [21, 22, 23, 24]
                expected[selected] += 10
                self.assertEqual(observed, expected)
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                            ('variable', 'CHILD', 'COLUMN', 'conditional'),
                                            ('variable', 'CHILD', 'REACHED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)

    def test_using_path_header_follows_assignment_and_keeps_old_record_after_copy_path(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        for selector in ('route', '(route[0])'):
            with self.subTest(selector=selector):
                child=f"""PROGRAM CHILD
TYPE node_t=STRUCTURE mark:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR route,replacement:route_t observed,total,result,s,unused:INTEGER
BEGIN
  route.amount=11
  replacement.amount=7
  total=0
  USING {selector} DO
    route=replacement
    observed=amount
    FOR amount=1 TO 2 DO
      total=total+amount
      IF amount=1 THEN PAUSE ENDIF
    ENDFOR
    amount=observed
    COPY_PATH(replacement,0,0,route,s)
    amount=amount+1
    result=amount
  ENDUSING
  IF (observed=7) AND (total=3) AND (result=8) AND (route.amount=7) THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assert_inputs(report,[])
                self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
                self.assertEqual(result['status'],'completed',result['error'])
                self.assertEqual(result['text_output'],' 8')
                self.assertEqual(result['programs']['CHILD']['values']['ROUTE']['data'],{'AMOUNT':7})

    def test_using_header_from_pinned_path_bank_result_is_private_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        types="""TYPE node_t=STRUCTURE mark:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE amount:INTEGER missing:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
"""
        child=f"""PROGRAM CHILD
{types}VAR total,selected,unused:INTEGER
ROUTINE make_bank:ARRAY OF route_t FROM LIB
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick
BEGIN
  total=0
  USING make_bank()[pick()] DO
    selected=amount
    FOR amount=1 TO 2 DO
      total=total+amount
      IF amount=1 THEN PAUSE ENDIF
    ENDFOR
  ENDUSING
  IF (selected=55) AND (total=3) THEN WRITE(selected,total) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library=f"""PROGRAM LIB
{types}ROUTINE make_bank:ARRAY OF route_t
VAR routes:ARRAY[2] OF route_t
BEGIN
  routes[2].amount=55
  PAUSE
  RETURN routes
END make_bank
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 55 3')

    def test_detached_using_path_node_cannot_establish_a_for_bound_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
VAR route:route_t s,reached:INTEGER
ROUTINE lower_bound:INTEGER
BEGIN
  reached=1
  PAUSE
  RETURN 1
END lower_bound
BEGIN
  reached=0
  APPEND_NODE(route,s)
  USING route[1] DO
    DELETE_NODE(route,1,s)
    FOR amount=lower_bound() TO 2 DO ENDFOR
  ENDUSING
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('current owned root',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['REACHED'],0)

    def test_nested_using_borrows_each_selected_record_once_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     wrapper_t=STRUCTURE inner:row_t ENDSTRUCTURE
     options_t=STRUCTURE bonus:INTEGER ENDSTRUCTURE
VAR rows:ARRAY[2] OF wrapper_t options:ARRAY[2] OF options_t
    chosen,total,trace,unused:INTEGER
ROUTINE pick_row:INTEGER
BEGIN
  trace=trace*10+1
  PAUSE
  RETURN chosen
END pick_row
ROUTINE pick_option:INTEGER
BEGIN
  trace=trace*10+2
  chosen=2
  PAUSE
  RETURN chosen
END pick_option
BEGIN
  chosen=1
  total=0
  trace=0
  rows[2].inner.amount=79
  options[2].bonus=3
  USING rows[pick_row()],options[pick_option()] DO
    USING inner DO
      FOR amount=1 TO 2 DO
        total=total+amount+bonus
        IF amount=1 THEN PAUSE ENDIF
      ENDFOR
    ENDUSING
  ENDUSING
  IF (total=9) AND (trace=12) AND (rows[2].inner.amount=79) THEN WRITE(total) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 9')
        first,second=result['programs']['CHILD']['values']['ROWS']
        self.assertEqual(first['INNER']['AMOUNT'],{'uninitialized':True})
        self.assertEqual(second['INNER']['AMOUNT'],79)

    def test_using_private_pinned_result_survives_return_from_paused_for(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        types="TYPE row_t=STRUCTURE amount:INTEGER bonus:INTEGER unused_field:INTEGER ENDSTRUCTURE"
        child=f"""PROGRAM CHILD
{types}
VAR origin:row_t first,second,unused:INTEGER
ROUTINE snapshot(item:row_t):row_t FROM LIB
ROUTINE evaluate:INTEGER
BEGIN
  USING snapshot((origin)) DO
    FOR amount=1 TO 2 DO
      PAUSE
      RETURN amount+bonus
    ENDFOR
  ENDUSING
  RETURN 0
END evaluate
BEGIN
  origin.amount=77
  origin.bonus=10
  origin.unused_field=1
  first=evaluate()
  origin.bonus=20
  second=evaluate()
  IF (first=11) AND (second=21) AND (origin.amount=77) THEN WRITE(first,second) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library=f"""PROGRAM LIB
{types}
ROUTINE snapshot(item:row_t):row_t
VAR captured:row_t
BEGIN
  USING item DO
    captured.amount=amount
    captured.bonus=bonus
    PAUSE
  ENDUSING
  RETURN captured
END snapshot
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*4)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 11 21')
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['ORIGIN']['AMOUNT'],values['ORIGIN']['BONUS']),(77,20))

    def test_using_computed_vector_follows_the_same_fields_after_a_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR number,unused:INTEGER
BEGIN
  USING VEC(1,2,3) DO
    x=x+5
    PAUSE
    IF (x+y+z)=11 THEN number=11 ELSE WRITE(unused) ENDIF
  ENDUSING
  WRITE(number)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 11')

    def test_for_path_counter_keeps_selected_storage_across_selector_bounds_and_body_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        for selector, first, second, storage in (
                ('routes[pick(),1].amount', 'routes[1,1].amount', 'routes[2,1].amount', 'nodes'),
                ('routes[pick()].amount', 'routes[1].amount', 'routes[2].amount', 'data')):
            with self.subTest(selector=selector):
                child=f"""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR routes:ARRAY[2] OF route_t selected,total,s,unused:INTEGER
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN selected
END pick
ROUTINE initial_bound:INTEGER
BEGIN
  selected=2
  PAUSE
  RETURN 1
END initial_bound
ROUTINE final_bound:INTEGER
BEGIN
  PAUSE
  RETURN {first}+2
END final_bound
BEGIN
  APPEND_NODE(routes[1],s)
  APPEND_NODE(routes[2],s)
  {second}=79
  selected=1
  total=0
  FOR {selector}=initial_bound() TO final_bound() DO
    total=total+{first}
    IF total=1 THEN PAUSE ENDIF
  ENDFOR
  IF (total=6) AND (selected=2) AND ({second}=79) THEN WRITE(total) ELSE WRITE(unused) ENDIF
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assert_inputs(report,[])
                self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*4)
                self.assertEqual(result['status'],'completed',result['error'])
                self.assertEqual(result['text_output'],' 6')
                first_route,second_route=result['programs']['CHILD']['values']['ROUTES']
                first_record=first_route[storage][0] if storage=='nodes' else first_route[storage]
                second_record=second_route[storage][0] if storage=='nodes' else second_route[storage]
                self.assertEqual(first_record['AMOUNT'],{'uninitialized':True})
                self.assertEqual(second_record['AMOUNT'],79)

    def test_bounded_for_path_counters_remain_captured_during_later_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER slots:ARRAY[2] OF INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR source,replacement:route_t bank:ARRAY[2] OF route_t seed:row_t
    supplied,bank_index,node_index,picks,initial_visits,final_visits,total,status,reached,unused:INTEGER
    alternate:BOOLEAN
ROUTINE pick_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index
  picks=picks+1
  PAUSE
  RETURN saved
END pick_bank
ROUTINE pick_node:INTEGER VAR saved:INTEGER BEGIN
  saved=node_index
  {replace_source}
  picks=picks+1
  PAUSE
  RETURN saved
END pick_node
ROUTINE initial_bound:INTEGER BEGIN
  bank_index=99 node_index=99
  initial_visits=initial_visits+1
  IF alternate THEN PAUSE RETURN 1 ENDIF
  PAUSE
  RETURN 1
END initial_bound
ROUTINE final_bound:INTEGER BEGIN
  final_visits=final_visits+1
  PAUSE
  RETURN 3
END final_bound
BEGIN
  bank[1].amount=31 bank[2].amount=41 replacement.amount=90
  replacement.slots[1]=21 replacement.slots[2]=22
  seed.slots[1]=21 seed.slots[2]=22
  seed.amount=11 APPEND_NODE(source,seed,status)
  seed.amount=12 APPEND_NODE(source,seed,status)
  seed.amount=51 APPEND_NODE(bank[1],seed,status)
  seed.amount=52 APPEND_NODE(bank[1],seed,status)
  seed.amount=61 APPEND_NODE(bank[2],seed,status)
  seed.amount=62 APPEND_NODE(bank[2],seed,status)
  seed.amount=91 APPEND_NODE(replacement,seed,status)
  bank_index=(supplied AND 1)+1 node_index=(supplied AND 1)+{offset}
  total=0 picks=0 initial_visits=0 final_visits=0
  FOR {counter}=initial_bound() TO final_bound() DO
    total=total+1
    IF total=1 THEN PAUSE ENDIF
  ENDFOR
  IF (total=3) AND ({counter_cleared}) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'direct-node': ('source[pick_node()].amount', 1, ('source[1].amount', 'source[2].amount')),
            'array-field': ('source[1].slots[pick_node()]', 1, ('source[1].slots[1]', 'source[1].slots[2]')),
            'bank-header': ('bank[pick_bank()].amount', 1, ('bank[1].amount', 'bank[2].amount')),
            'bank-node': ('bank[pick_bank(),pick_node()].amount', 2,
                          ('bank[1,1].amount', 'bank[1,2].amount', 'bank[2,1].amount', 'bank[2,2].amount')),
        }

        def run(case, supplied, *, invalid=None):
            counter, picks, cells = cases[case]
            body = child.format(counter=counter, offset=2 if invalid == 'bounds' else 1,
                                replace_source='COPY_PATH(replacement,0,0,source,status)' if invalid == 'retired' else '',
                                counter_cleared=' OR '.join(f'UNINIT({cell})' for cell in cells))
            pauses = picks if invalid else picks + 3
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ])
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['PICKS'], picks)
            if invalid:
                message = 'PATH node index out of range' if invalid == 'bounds' else 'current owned root'
                self.assertIn(message, result['error']['message'])
                self.assertEqual((values['INITIAL_VISITS'], values['FINAL_VISITS'], values['TOTAL']), (0, 0, 0))
                return
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual((values['INITIAL_VISITS'], values['FINAL_VISITS'], values['TOTAL']), (1, 1, 3))
            self.assertEqual((values['BANK_INDEX'], values['NODE_INDEX']), (99, 99))
            cleared = {'uninitialized': True}
            if case == 'direct-node':
                observed = [node['AMOUNT'] for node in values['SOURCE']['nodes']]
                expected = [11, 12]
            elif case == 'array-field':
                observed = values['SOURCE']['nodes'][0]['SLOTS']
                expected = [21, 22]
            elif case == 'bank-header':
                observed = [route['data']['AMOUNT'] for route in values['BANK']]
                expected = [31, 41]
            else:
                observed = [node['AMOUNT'] for route in values['BANK'] for node in route['nodes']]
                expected = [51, 52, 61, 62]
            expected[-1 if supplied else 0] = cleared
            self.assertEqual(observed, expected)
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'ALTERNATE', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for invalid in ('bounds', 'retired'):
            with self.subTest(invalid=invalid):
                run('direct-node', 1, invalid=invalid)


    def test_bounded_for_ordinary_array_counters_across_task_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:SHORT slots:ARRAY[2] OF INTEGER ENDSTRUCTURE
VAR values:ARRAY[2] OF INTEGER grid:ARRAY[2,2] OF row_t rows:ARRAY[2] OF row_t
    supplied,first,second,picks,starts,stops,total,reached,unused:INTEGER
    alternate:BOOLEAN
ROUTINE pick(which:INTEGER):INTEGER VAR saved:INTEGER BEGIN
  IF which=1 THEN saved=first ELSE saved=second ENDIF
  picks=picks+1
  PAUSE
  RETURN saved
END pick
ROUTINE initial_bound:INTEGER BEGIN
  first=99 second=99 starts=starts+1
  IF alternate THEN PAUSE RETURN {start} ENDIF
  PAUSE
  RETURN {start}
END initial_bound
ROUTINE final_bound:INTEGER BEGIN
  stops=stops+1
  PAUSE
  RETURN {stop}
END final_bound
BEGIN
  {initialize}
  first=(supplied AND 1)+1 second=(supplied AND 1)+{offset}
  picks=0 starts=0 stops=0 total=0
  FOR {counter}=initial_bound() {direction} final_bound() DO
    total=total+1
    IF total=1 THEN PAUSE ENDIF
  ENDFOR
  IF (total={expected}) AND ({cleared}) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'scalar': ('values[pick(2)]', ('values[1]', 'values[2]'), 1, 'TO', 1, 3, (0, 1)),
            'matrix-field': ('grid[pick(1),pick(2)].amount',
                             tuple(f'grid[{row},{col}].amount' for row, col in product((1, 2), repeat=2)),
                             2, 'DOWNTO', 3, 1, (0, 3)),
            'nested-array': ('rows[pick(1)].slots[pick(2)]',
                             tuple(f'rows[{row}].slots[{col}]' for row, col in product((1, 2), repeat=2)),
                             2, 'TO', 1, 3, (0, 3)),
            'empty': ('values[pick(2)]', ('values[1]', 'values[2]'), 1, 'TO', 3, 1, (0, 1)),
        }

        def run(case, supplied, *, invalid=False):
            counter, cells, picks, direction, start, stop, selected = cases[case]
            count = 0 if case == 'empty' else 3
            pauses = picks if invalid else picks + 2 + bool(count)
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            body = child.format(counter=counter, direction=direction, start=start, stop=stop, expected=count,
                                offset=2 if invalid else 1,
                                initialize=' '.join(f'{cell}={10 + index}' for index, cell in enumerate(cells)),
                                cleared=' OR '.join(f'UNINIT({cell})' for cell in cells))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=74),
            ])
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['PICKS'], picks)
            if invalid:
                self.assertIn('Array index 3 outside 1..2', result['error']['message'])
                self.assertEqual((values['STARTS'], values['STOPS'], values['TOTAL']), (0, 0, 0))
                return
            self.assertEqual(result['text_output'], ' 74')
            self.assertEqual((values['STARTS'], values['STOPS'], values['TOTAL']), (1, 1, count))
            self.assertEqual((values['FIRST'], values['SECOND']), (99, 99))
            if case == 'matrix-field':
                observed = [item['AMOUNT'] for row in values['GRID'] for item in row]
            elif case == 'nested-array':
                observed = [item for row in values['ROWS'] for item in row['SLOTS']]
            else:
                observed = values['VALUES']
            expected = list(range(10, 10 + len(cells)))
            expected[selected[supplied]] = {'uninitialized': True}
            self.assertEqual(observed, expected)
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'ALTERNATE', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('scalar', 'nested-array'):
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)

    def test_bounded_ordinary_array_scalar_accesses_keep_selector_order(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:SHORT cells:ARRAY[2] OF INTEGER ENDSTRUCTURE
VAR slots:ARRAY[2] OF INTEGER grid:ARRAY[2,2] OF row_t rows:ARRAY[2] OF row_t
    supplied,column,row_index,col_index,visits,prepared,observed,reached,unused:INTEGER
ROUTINE pick(axis:INTEGER):INTEGER VAR saved:INTEGER BEGIN
  IF axis=1 THEN saved=row_index ELSE saved=col_index ENDIF
  visits=visits+1 prepared=99
  PAUSE
  RETURN saved
END pick
BEGIN
  {initialize}
  row_index=(supplied AND 1)+1 col_index=(column AND 1)+{offset}
  visits=0 prepared=0 observed=0
  IF UNINIT({probe}) THEN prepared=30 ELSE prepared=40 ENDIF
  {fill}
  {receiver}=prepared
  observed={readback}+1
  IF (observed=22) OR (observed=31) OR (observed=41) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'scalar': ('slots[pick(2)]', ('slots[1]', 'slots[2]')),
            'matrix': ('grid[pick(1),pick(2)].amount',
                       tuple(f'grid[{row},{col}].amount' for row, col in product((1, 2), repeat=2))),
            'nested': ('rows[pick(1)].cells[pick(2)]',
                       tuple(f'rows[{row}].cells[{col}]' for row, col in product((1, 2), repeat=2))),
        }

        def run(case, supplied, *, invalid=False):
            selected, cells = cases[case]
            probe_pauses = 2 if case == 'matrix' else 1
            write_pauses = 2 if case == 'nested' else 1
            pauses = probe_pauses if invalid else probe_pauses + write_pauses + 1
            handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * pauses)
            initialize = f'{cells[0]}=21 ' + ' '.join(f'FOR {cell}=2 TO 1 DO ENDFOR' for cell in cells[1:])
            fill = ' '.join(f'{cell}=21' for cell in cells)
            fixed_row = selected.replace('pick(1)', '1')
            probe = selected if case == 'matrix' else fixed_row
            receiver = selected if case == 'nested' else fixed_row
            body = child.format(probe=probe, receiver=receiver, readback=fixed_row,
                                initialize=initialize, fill=fill, offset=2 if invalid else 1)
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='COLUMN', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=76),
            ])
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual((values['VISITS'], values['PREPARED']), (pauses, 99))
            if invalid:
                self.assertIn('Array index 3 outside 1..2', result['error']['message'])
                self.assertEqual(values['OBSERVED'], 0)
                return
            stored = 30 if supplied else 40
            self.assertEqual(values['OBSERVED'], 22 if case == 'nested' and supplied else stored + 1)
            self.assertEqual(result['text_output'], ' 76')
            if case == 'matrix':
                observed = [item['AMOUNT'] for row in values['GRID'] for item in row]
            elif case == 'nested':
                observed = [item for row in values['ROWS'] for item in row['CELLS']]
            else:
                observed = values['SLOTS']
            expected = [21] * len(cells)
            destination = supplied * (3 if case == 'nested' else 1)
            expected[destination] = stored
            self.assertEqual(observed, expected)
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'COLUMN', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('scalar', 'nested'):
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)

    def test_repeat_file_capture_keeps_selected_descriptor_across_close_reopen_and_seek(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[2] OF FILE chosen,n,s,unused:INTEGER
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN chosen
END pick
ROUTINE gate:BOOLEAN
BEGIN
  chosen=2
  CLOSE FILE streams[1]
  OPEN FILE streams[1]('UD','new')
  SET_FILE_POS(streams[1],2,s)
  PAUSE
  RETURN TRUE
END gate
BEGIN
  chosen=1
  n=0
  OPEN FILE streams[1]('UD','old')
  REPEAT
    n=n+1
  UNTIL gate() AND (n>=EVAL(GET_FILE_POS(streams[1])+2)) AND (GET_FILE_POS(EVAL(streams[pick()]))=2) AND (IO_STATUS(EVAL(streams[1]))=0)
  CLOSE FILE streams[1]
  IF n=2 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'old':'xy','new':'abcd'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 2')

    def test_repeat_file_bank_and_nested_row_captures_query_live_cells_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[2,2] OF FILE chosen,n,unused:INTEGER
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN chosen
END pick
ROUTINE gate:BOOLEAN
BEGIN
  chosen=1
  OPEN FILE streams[2,2]('RO','data')
  PAUSE
  RETURN TRUE
END gate
BEGIN
  chosen=2
  n=0
  REPEAT
    n=n+1
  UNTIL gate() AND (ARRAY_LEN(EVAL(streams),2)=2) AND (ARRAY_LEN(EVAL(streams)[2])=2) AND NOT UNINIT(EVAL(EVAL(streams[pick()]))[2]) AND UNINIT(EVAL(streams)[1,1]) AND (BYTES_LEFT(EVAL(streams)[2,2])=4)
  CLOSE FILE streams[2,2]
  IF n=1 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'data':'abcd'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 1')

    def test_repeat_predefined_file_capture_sees_live_output_position_after_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR n,unused:INTEGER
ROUTINE gate:BOOLEAN
BEGIN
  WRITE OUTPUT('abc')
  PAUSE
  RETURN TRUE
END gate
BEGIN
  n=0
  REPEAT
    n=n+1
  UNTIL gate() AND (GET_FILE_POS(EVAL(OUTPUT))=3)
  CLOSE FILE OUTPUT
  IF n=1 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={},
                                   predefined_files={'OUTPUT':{'name':'out','mode':'WO'}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 1')

    def test_repeat_captures_path_bank_and_nested_path_before_live_edits(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE limit:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR routes:ARRAY[2] OF route_t iterations,s,unused:INTEGER
ROUTINE gate:BOOLEAN
BEGIN
  routes[2].limit=99
  APPEND_NODE(routes[2],s)
  PAUSE
  RETURN TRUE
END gate
BEGIN
  routes[1].limit=7
  routes[2].limit=2
  APPEND_NODE(routes[2],s)
  routes[2,1].amount=17
  iterations=0
  REPEAT
    iterations=iterations+1
  UNTIL gate() AND (PATH_LEN(EVAL(routes)[2])=1) AND (iterations>=EVAL(EVAL(routes)[2]).limit)
  IF iterations=2 THEN WRITE(iterations) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 2')
        live=result['programs']['CHILD']['values']['ROUTES'][1]
        self.assertEqual((live['data']['LIMIT'],len(live['nodes'])),(99,3))

    def test_repeat_queue_bank_capture_keeps_rows_shape_and_initialization_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR queues:ARRAY[2,2] OF QUEUE_TYPE iterations,unused:INTEGER
ROUTINE choose_row:INTEGER
BEGIN
  PAUSE
  RETURN 2
END choose_row
ROUTINE gate:BOOLEAN
BEGIN
  INIT_QUEUE(queues[2,2])
  PAUSE
  RETURN TRUE
END gate
BEGIN
  INIT_QUEUE(queues[2,1])
  iterations=0
  REPEAT
    iterations=iterations+1
  UNTIL gate() AND (ARRAY_LEN(EVAL(EVAL(queues)[2]))=2) AND NOT UNINIT(EVAL(queues)[2,1]) AND UNINIT(EVAL(queues[choose_row()])[2])
  IF iterations=1 THEN WRITE(iterations) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 1')
        self.assertTrue(result['programs']['CHILD']['values']['QUEUES'][1][1]['initialized'])

    def test_repeat_captures_queue_banks_returned_from_a_pausing_pinned_routine(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE bank_t=ARRAY[2] OF QUEUE_TYPE
VAR n,unused:INTEGER
ROUTINE make_bank:bank_t FROM LIB
BEGIN
  n=0
  REPEAT
    n=n+1
  UNTIL (ARRAY_LEN(EVAL(make_bank()))=2) AND UNINIT(EVAL(make_bank())[2])
  IF n=1 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library="""PROGRAM LIB
TYPE bank_t=ARRAY[2] OF QUEUE_TYPE
ROUTINE make_bank:bank_t
VAR slots:bank_t
BEGIN
  INIT_QUEUE(slots[1])
  PAUSE
  RETURN slots
END make_bank
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 1')

    def test_repeat_captures_queue_entries_and_sequence_for_a_pinned_value_call(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR item:QUEUE_TYPE live_buffer:ARRAY[2] OF INTEGER
    entry,s,n,unused:INTEGER
ROUTINE peek(sample:QUEUE_TYPE):INTEGER FROM LIB
ROUTINE replace_live:BOOLEAN
BEGIN
  INIT_QUEUE(item)
  APPEND_QUEUE(99,item,live_buffer,entry,s)
  PAUSE
  RETURN TRUE
END replace_live
BEGIN
  INIT_QUEUE(item)
  APPEND_QUEUE(7,item,live_buffer,entry,s)
  APPEND_QUEUE(13,item,live_buffer,entry,s)
  n=0
  REPEAT
    n=n+1
  UNTIL replace_live() AND (peek(EVAL(item))=37) AND (n=2)
  IF live_buffer[1]=99 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE peek(sample:QUEUE_TYPE):INTEGER
VAR private_buffer:ARRAY[2] OF INTEGER number,entry,s,next_id:INTEGER
BEGIN
  GET_QUEUE(sample,private_buffer,number,entry,s)
  APPEND_QUEUE(21,sample,private_buffer,next_id,s)
  RETURN 10*next_id+number
END peek
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 2')
        self.assertEqual(result['programs']['CHILD']['values']['ITEM']['entries'],[[1,99]])

    def test_bounded_repeat_resource_captures_keep_live_files_and_private_collections(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{declarations}
VAR supplied,chosen,picks,marks,gates,total,reached,unused,status:INTEGER
{imports}
ROUTINE pick:INTEGER VAR saved:INTEGER BEGIN
  saved=chosen picks=picks+1
  PAUSE
  RETURN saved
END pick
ROUTINE mark_capture:INTEGER BEGIN
  marks=marks+1
  PAUSE
  RETURN 1
END mark_capture
ROUTINE gate:BOOLEAN BEGIN
  chosen=99 gates=gates+1
  {change_live}
  PAUSE
  RETURN TRUE
END gate
BEGIN
  {initialize}
  chosen=(supplied AND 1)+{offset} picks=0 marks=0 gates=0 total=0
  REPEAT total=total+1 UNTIL gate() AND (total>=2) AND ({query}) AND (EVAL(mark_capture())=1)
  {finish}
  IF (total=2) AND (picks=1) AND (marks=1) AND (gates=2) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        library = """PROGRAM LIB
TYPE bank_t=ARRAY[2,2] OF QUEUE_TYPE
ROUTINE make(data:bank_t):bank_t BEGIN
  PAUSE
  RETURN data
END make
BEGIN
END LIB"""
        files = {f'{phase}{index}': 'abcd' for phase in ('old', 'new') for index in (1, 2)}
        queue_init = 'INIT_QUEUE(queues[1,1]) INIT_QUEUE(queues[2,1])'
        queue_edit = 'INIT_QUEUE(queues[1,2]) INIT_QUEUE(queues[2,2])'
        cases = {
            'file-row': dict(
                declarations='VAR streams:ARRAY[2,2] OF FILE',
                initialize="OPEN FILE streams[1,2]('UD','old1') OPEN FILE streams[2,2]('UD','old2')",
                change_live="""CLOSE FILE streams[1,2]
  CLOSE FILE streams[2,2]
  OPEN FILE streams[1,2]('UD','new1')
  OPEN FILE streams[2,2]('UD','new2')
  SET_FILE_POS(streams[1,2],2,status)
  SET_FILE_POS(streams[2,2],2,status)""",
                query='GET_FILE_POS(EVAL(streams[pick()])[2])=2',
                finish='CLOSE FILE streams[1,2] CLOSE FILE streams[2,2]', imports='',
            ),
            'path': dict(
                declarations="""TYPE node_t=STRUCTURE mark:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
VAR routes:ARRAY[2] OF route_t""",
                initialize='APPEND_NODE(routes[1],status) APPEND_NODE(routes[2],status)',
                change_live='APPEND_NODE(routes[1],status) APPEND_NODE(routes[2],status)',
                query='PATH_LEN(EVAL(routes[pick()]))=1', finish='', imports='',
            ),
            'queue-row': dict(
                declarations='VAR queues:ARRAY[2,2] OF QUEUE_TYPE',
                initialize=queue_init, change_live=queue_edit,
                query='UNINIT(EVAL(queues[pick()])[2])', finish='', imports='',
            ),
            'returned-queue-row': dict(
                declarations='TYPE bank_t=ARRAY[2,2] OF QUEUE_TYPE VAR queues:bank_t',
                initialize=queue_init, change_live=queue_edit,
                query='UNINIT(EVAL(make(queues)[pick()])[2])', finish='',
                imports='ROUTINE make(data:bank_t):bank_t FROM LIB',
            ),
        }

        def run(case, *, invalid=False):
            detached = case == 'returned-queue-row'
            pauses = int(detached) + (1 if invalid else 4)
            handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * pauses)
            body = child.format(offset=2 if invalid else 1, **cases[case])
            sources = [('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)]
            if detached:
                sources.append(('LIB', library))
            report, result = self.prepare(sources, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=83),
            ], files=files if case == 'file-row' else None)
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            if invalid:
                self.assertIn('Array index 3 outside 1..2', result['error']['message'])
                self.assertEqual((values['TOTAL'], values['PICKS'], values['MARKS'], values['GATES']), (1, 1, 0, 0))
                return
            self.assertEqual(result['text_output'], ' 83')
            self.assertEqual((values['TOTAL'], values['PICKS'], values['MARKS'], values['GATES']), (2, 1, 1, 2))
            if case == 'path':
                self.assertEqual([len(route['nodes']) for route in values['ROUTES']], [3, 3])
            elif case.endswith('queue-row'):
                self.assertTrue(all(row[1]['initialized'] for row in values['QUEUES']))
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case in cases:
            with self.subTest(case=case):
                run(case)
        for case in ('file-row', 'returned-queue-row'):
            with self.subTest(case=case, invalid=True):
                run(case, invalid=True)

    def test_repeat_keeps_record_capture_across_live_test_pauses_and_iterations(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE limit:INTEGER ENDSTRUCTURE
VAR data:row_t n,unused:INTEGER
ROUTINE gate:BOOLEAN
BEGIN
  data.limit=99
  PAUSE
  RETURN TRUE
END gate
BEGIN
  n=0
  data.limit=2
  REPEAT
    n=n+1
  UNTIL gate() AND (n>=EVAL(data).limit)
  IF n=2 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 2')
        self.assertEqual(result['programs']['CHILD']['values']['DATA'],{'LIMIT':99})

    def test_bounded_repeat_data_captures_keep_private_snapshots_and_capture_order(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        types = "TYPE row_t=STRUCTURE limit:INTEGER spare:INTEGER ENDSTRUCTURE"
        child = """PROGRAM CHILD
{types}
VAR source:{storage}
    supplied,chosen,picks,stamps,gates,sequence,total,reached,unused:INTEGER
{imports}
ROUTINE pick:INTEGER VAR saved:INTEGER BEGIN
  saved=chosen picks=picks+1 sequence=sequence*10+1
  PAUSE
  {during_pick}
  RETURN saved
END pick
ROUTINE stamp:INTEGER BEGIN
  stamps=stamps+1 sequence=sequence*10+2
  PAUSE
  RETURN 7
END stamp
ROUTINE gate:BOOLEAN BEGIN
  gates=gates+1 sequence=sequence*10+3 chosen=99
  {first}=99 {second}=100
  {fill_live}
  PAUSE
  RETURN TRUE
END gate
BEGIN
  {first}=1 {second}=2
  FOR {first_spare}=2 TO 1 DO ENDFOR
  FOR {second_spare}=2 TO 1 DO ENDFOR
  chosen=(supplied AND 1)+{offset}
  picks=0 stamps=0 gates=0 sequence=0 total=0
  REPEAT total=total+1 UNTIL gate() AND (total>=2) AND ({condition})
  IF (total=2) AND (sequence={expected}) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        library = """PROGRAM LIB
{types}
ROUTINE make(data:ARRAY[2] OF row_t):ARRAY OF row_t BEGIN
  PAUSE
  RETURN data
END make
ROUTINE grab(data:ARRAY[2] OF row_t; slot,picks,sequence:INTEGER):row_t
VAR saved:INTEGER
BEGIN
  saved=slot picks=picks+1 sequence=sequence*10+1
  PAUSE
  RETURN data[saved]
END grab
BEGIN
END LIB"""
        cases = {
            'live-record': ('source[pick()]', '', 0, False),
            'live-row': ('source[pick()]', '', 0, True),
            'detached': ('make(source)[pick()]', 'ROUTINE make(data:ARRAY[2] OF row_t):ARRAY OF row_t FROM LIB', 1, False),
            'pinned-record': ('grab(source,chosen,picks,sequence)',
                              'ROUTINE grab(data:ARRAY[2] OF row_t; slot,picks,sequence:INTEGER):row_t FROM LIB', 0, False),
        }

        def run(case, *, invalid=False):
            capture, imports, extra_pause, row = cases[case]
            if row:
                storage = 'ARRAY[2,2] OF INTEGER'
                first, second, first_spare, second_spare = ('source[1,1]', 'source[2,1]', 'source[1,2]', 'source[2,2]')
                condition = (f'(EVAL(stamp())=7) AND (total>=EVAL({capture})[1]) '
                             f'AND UNINIT(EVAL({capture})[2])')
            else:
                storage = 'ARRAY[2] OF row_t'
                first, second = 'source[1].limit', 'source[2].limit'
                first_spare, second_spare = 'source[1].spare', 'source[2].spare'
                condition = f'(total>=EVAL({capture}).limit) AND (EVAL(stamp())=7)'
            pauses = extra_pause + (1 if invalid else 4 + int(row))
            handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * pauses)
            expected = 21133 if row else 1233
            during_pick = f'{first}=70 {second}=71' if case == 'detached' else ''
            body = child.format(types=types, storage=storage, imports=imports, first=first, second=second,
                                first_spare=first_spare, second_spare=second_spare, condition=condition,
                                expected=expected, during_pick=during_pick, offset=2 if invalid else 1,
                                fill_live=f'{first_spare}=41 {second_spare}=42' if row else '')
            sources = [('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)]
            if imports:
                sources.append(('LIB', library.format(types=types)))
            report, result = self.prepare(sources, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=82),
            ])
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            if invalid:
                self.assertIn('Array index 3 outside 1..2', result['error']['message'])
                self.assertEqual((values['TOTAL'], values['PICKS'], values['STAMPS'], values['GATES']), (1, 1, 0, 0))
                return
            self.assertEqual(result['text_output'], ' 82')
            self.assertEqual((values['TOTAL'], values['PICKS'], values['STAMPS'], values['GATES']), (2, 1 + int(row), 1, 2))
            self.assertEqual(values['SEQUENCE'], expected)
            self.assertEqual(values['CHOSEN'], 99)
            missing = {'uninitialized': True}
            if row:
                self.assertEqual(values['SOURCE'], [[99, 41], [100, 42]])
            else:
                self.assertEqual(values['SOURCE'], [{'LIMIT': 99, 'SPARE': missing}, {'LIMIT': 100, 'SPARE': missing}])
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case in cases:
            with self.subTest(case=case):
                run(case)
        for case in ('live-record', 'detached'):
            with self.subTest(case=case, invalid=True):
                run(case, invalid=True)

    def test_nested_array_capture_and_length_survive_pauses_without_reading_missing_leaves(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR n,calls,unused:INTEGER
ROUTINE make:ARRAY[1,2] OF INTEGER
VAR row:ARRAY[1,2] OF INTEGER
BEGIN
  row[1,1]=2
  calls=calls+1
  PAUSE
  RETURN row
END make
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 1
END pick
BEGIN
  n=0
  calls=0
  REPEAT
    n=n+1
  UNTIL (n>=EVAL(EVAL(make())[1,pick()])) AND (ARRAY_LEN(EVAL(make()),2)=2)
  IF (n=2) AND (calls=2) THEN WRITE(n,':',calls) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(tuple(map(int,result['text_output'].split(':'))),(2,2))

    def test_array_length_resumes_its_selector_and_dimension_without_array_cell_reads(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR grid:ARRAY[2,3,4] OF INTEGER n,unused:INTEGER
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 1
END pick
ROUTINE axis:INTEGER
BEGIN
  PAUSE
  RETURN 2
END axis
BEGIN
  n=ARRAY_LEN(grid[pick()],axis())
  IF n=4 THEN WRITE(n) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 4')
        invalid_main=main.replace('END MAIN','  WAIT FOR PAUSE PROGRAM[2]\nEND MAIN')
        invalid_child=child.replace('RETURN 2','RETURN 3')
        report,result=self.prepare([('MAIN',invalid_main),('CHILD',invalid_child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('ARRAY_LEN dimension 3 outside 1..2',result['error']['message'])

    def test_missing_leaf_in_a_captured_array_fails_after_the_live_subscript_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child="""PROGRAM CHILD
VAR attempts,selected:INTEGER
ROUTINE make:ARRAY OF INTEGER
VAR row:ARRAY[2] OF INTEGER
BEGIN
  row[1]=7
  RETURN row
END make
ROUTINE choose:INTEGER
BEGIN
  selected=1
  PAUSE
  RETURN 2
END choose
BEGIN
  selected=0
  attempts=0
  REPEAT attempts=attempts+1 UNTIL EVAL(make())[choose()]=7
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')

        main=main.replace("  WRITE('waiting')", """  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]""")
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('uninitialized',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['SELECTED'],1)

    def test_builtin_keeps_earlier_arguments_across_two_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR source,result:STRING[8] origin,unused:INTEGER
ROUTINE start_at:INTEGER
BEGIN
  source='wxyz'
  PAUSE
  RETURN origin
END start_at
ROUTINE count_for:INTEGER
BEGIN
  origin=4
  PAUSE
  RETURN 2
END count_for
BEGIN
  source='abcd'
  origin=2
  result=SUB_STR(source,start_at(),count_for())
  IF result='bc' THEN WRITE(result) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'bc')
        self.assertEqual(result['programs']['CHILD']['values']['ORIGIN'],4)

    def test_pausing_arguments_keep_the_original_reference_and_earlier_scalar_value(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR cells:ARRAY[2] OF INTEGER slot,seed,h,s,answer,unused:INTEGER
ROUTINE finish(result_cell:INTEGER; baseline:INTEGER; extra:INTEGER; last:INTEGER):INTEGER FROM LIB
ROUTINE mutate(index_cell:INTEGER; seed_cell:INTEGER):INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  index_cell=2
  seed_cell=55
  PAUSE
  RETURN 3
END mutate
ROUTINE tail_value:INTEGER
BEGIN
  CLOSE_TPE(h,s)
  PAUSE
  RETURN seed
END tail_value
BEGIN
  slot=1
  seed=4
  cells[1]=1
  cells[2]=99
  answer=finish(cells[slot],(seed),2+mutate(slot,seed),tail_value())
  IF (cells[1]=64) AND (cells[2]=99) AND (answer=65) THEN
    WRITE(cells[1],':',cells[2],':',answer)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE finish(result_cell:INTEGER; baseline:INTEGER; extra:INTEGER; last:INTEGER):INTEGER
BEGIN
  result_cell=baseline+extra+last
  RETURN result_cell+1
END finish
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(tuple(map(int,output.split(':'))),(64,99,65))

    def test_bounded_ordinary_array_arguments_keep_reference_and_value_across_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER cells:ARRAY[2] OF INTEGER ENDSTRUCTURE
VAR slots:ARRAY[2] OF INTEGER grid:ARRAY[2,2] OF row_t rows:ARRAY[2] OF row_t
    snapshots:ARRAY[2] OF INTEGER
    supplied,row_index,col_index,picks,late_visits,answer,reached,unused:INTEGER
ROUTINE edit(target,snapshot,delta,result:INTEGER) FROM LIB
ROUTINE pick(axis:INTEGER):INTEGER VAR saved:INTEGER BEGIN
  IF axis=1 THEN saved=row_index ELSE saved=col_index ENDIF
  picks=picks+1
  PAUSE
  RETURN saved
END pick
ROUTINE late:INTEGER BEGIN
  row_index=99 col_index=99
  late_visits=late_visits+1
  snapshots[1]=99 snapshots[2]=99
  {after}
  PAUSE
  RETURN 10
END late
BEGIN
  row_index=(supplied AND 1)+1 col_index=(supplied AND 1)+{offset}
  picks=0 late_visits=0 answer=0
  snapshots[1]=21 snapshots[2]=22
  {before}
  edit({target},(snapshots[pick(2)]),late(),answer)
  IF (answer>=61) AND (answer<=65) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        library = """PROGRAM LIB
ROUTINE edit(target,snapshot,delta,result:INTEGER) BEGIN
  target=target+snapshot+delta
  snapshot=100
  PAUSE
  result=target
END edit
BEGIN
END LIB"""
        cases = {
            'scalar': ('slots[pick(2)]', ('slots[1]', 'slots[2]'), 1),
            'matrix': ('grid[pick(1),pick(2)].amount',
                       tuple(f'grid[{row},{col}].amount' for row, col in product((1, 2), repeat=2)), 2),
            'nested': ('rows[pick(1)].cells[pick(2)]',
                       tuple(f'rows[{row}].cells[{col}]' for row, col in product((1, 2), repeat=2)), 2),
        }

        def run(case, supplied, *, invalid=False):
            target, cells, coordinates = cases[case]
            pauses = coordinates if invalid else coordinates + 3
            handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * pauses)
            before = ' '.join(f'{cell}={11 + index}' for index, cell in enumerate(cells))
            after = ' '.join(f'{cell}={30 + index}' for index, cell in enumerate(cells))
            body = child.format(target=target, before=before, after=after, offset=2 if invalid else 1)
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body), ('LIB', library)],
                                          variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=77),
            ])
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['PICKS'], coordinates + int(not invalid))
            if invalid:
                self.assertIn('Array index 3 outside 1..2', result['error']['message'])
                self.assertEqual((values['LATE_VISITS'], values['ANSWER']), (0, 0))
                self.assertEqual(values['SNAPSHOTS'], [21, 22])
                return
            self.assertEqual(result['text_output'], ' 77')
            self.assertEqual((values['ROW_INDEX'], values['COL_INDEX'], values['LATE_VISITS']), (99, 99, 1))
            self.assertEqual(values['SNAPSHOTS'], [99, 99])
            if case == 'matrix':
                observed = [item['AMOUNT'] for row in values['GRID'] for item in row]
            elif case == 'nested':
                observed = [item for row in values['ROWS'] for item in row['CELLS']]
            else:
                observed = values['SLOTS']
            expected = list(range(30, 30 + len(cells)))
            destination = len(cells) - 1 if supplied else 0
            expected[destination] += 31 + supplied
            self.assertEqual(observed, expected)
            self.assertEqual(values['ANSWER'], expected[destination])
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('scalar', 'nested'):
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)

    def test_bounded_ordinary_aggregate_arguments_keep_rows_and_private_copies(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        declarations = "TYPE row_t=STRUCTURE amount:INTEGER done:INTEGER ENDSTRUCTURE"
        child = """PROGRAM CHILD
{declarations}
VAR {storage}
    supplied,selected_index,picks,answer,reached,unused:INTEGER
ROUTINE edit(snapshot:{formal}; target:{formal}; delta,result:INTEGER) FROM LIB
ROUTINE pick:INTEGER VAR saved:INTEGER BEGIN
  saved=selected_index picks=picks+1
  PAUSE
  RETURN saved
END pick
ROUTINE late:INTEGER BEGIN
  selected_index=99
  {replace}
  PAUSE
  RETURN 10
END late
BEGIN
  {initialize}
  selected_index=(supplied AND 1)+1 picks=0 answer=0
  edit((source[pick()]),target[pick()],late(),answer)
  IF {accepted} THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        library = """PROGRAM LIB
{declarations}
ROUTINE edit(snapshot:{formal}; target:{formal}; delta,result:INTEGER) BEGIN
  target{amount}=target{amount}+snapshot{amount}+delta
  snapshot{amount}=100
  PAUSE
  target{done}=delta
  result=target{amount}
END edit
BEGIN
END LIB"""
        cases = {
            'record': ('source,target:ARRAY[2] OF row_t replacement:row_t', 'row_t', '.amount', '.done'),
            'array-row': ('source,target:ARRAY[2,2] OF INTEGER replacement:ARRAY[2] OF INTEGER',
                          'ARRAY OF INTEGER', '[1]', '[2]'),
        }
        handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * 4)
        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                private_target = case == 'array-row'
                accepted = '(answer>=42) AND (answer<=44)' if private_target else '(answer=61) OR (answer=62)'
                storage, formal, amount, done = cases[case]
                initial = ' '.join(f'{name}[{index}]{amount}={value} {name}[{index}]{done}=0'
                                   for name, values in (('source', (21, 22)), ('target', (11, 12)))
                                   for index, value in enumerate(values, 1))
                replace = (f'replacement{amount}=30 replacement{done}=8 '
                           f'source[1]{amount}=99 source[2]{amount}=99 '
                           'target[1]=replacement target[2]=replacement')
                sources = [
                    ('MAIN', main.format(handoffs=handoffs)),
                    ('CHILD', child.format(declarations=declarations, storage=storage, formal=formal,
                                           initialize=initial, replace=replace, accepted=accepted)),
                    ('LIB', library.format(declarations=declarations, formal=formal, amount=amount, done=done)),
                ]
                report, result = self.prepare(sources, variables=[
                    dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                    dict(program='CHILD', path='REACHED', type='INTEGER', value=78),
                ])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['text_output'], ' 78')
                values = result['programs']['CHILD']['values']

                def fields(items):
                    if case == 'record':
                        return [(item['AMOUNT'], item['DONE']) for item in items]
                    return [tuple(item) for item in items]

                answer = 42 + 2 * supplied if private_target else 61 + supplied
                self.assertEqual((values['SELECTED_INDEX'], values['PICKS'], values['ANSWER']), (99, 2, answer))
                self.assertEqual(fields(values['SOURCE']), [(99, 0), (99, 0)])
                expected = [(30, 8), (30, 8)]
                if not private_target:
                    expected[supplied] = (answer, 10)
                self.assertEqual(fields(values['TARGET']), expected)
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                            ('variable', 'CHILD', 'REACHED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 4)

    def test_linked_aggregate_arguments_keep_private_data_and_the_original_reference(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER done:INTEGER ENDSTRUCTURE
VAR source:ARRAY[2] OF INTEGER rows:ARRAY[2] OF row_t
    slot,h,s,unused:INTEGER
ROUTINE work(snapshot:ARRAY OF INTEGER; target:row_t; increment:INTEGER) FROM LIBA
ROUTINE advance:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  source[1]=99
  slot=2
  PAUSE
  CLOSE_TPE(h,s)
  RETURN 5
END advance
BEGIN
  source[1]=7
  rows[2].amount=22
  slot=1
  work((source),rows[slot],advance())
  IF (rows[1].amount=12) AND (rows[1].done=5) AND (rows[2].amount=22) THEN
    WRITE(rows[1].amount,':',rows[1].done,':',source[1],CR)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIBA
TYPE row_t=STRUCTURE amount:INTEGER done:INTEGER ENDSTRUCTURE
ROUTINE work(snapshot:ARRAY OF INTEGER; target:row_t; increment:INTEGER)
BEGIN
  target.amount=snapshot[1]+increment
  snapshot[2]=increment
  PAUSE
  target.done=snapshot[2]
END work
BEGIN
END LIBA
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIBA',library)])
        self.assert_inputs(report,[('variable','CHILD','SOURCE','conditional'),
                                   ('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(tuple(map(int,output.split(':'))),(12,5,99))
        self.assertEqual(result['programs']['CHILD']['values']['SOURCE'],[99,{'uninitialized':True}])

    def test_pausing_array_prefix_is_a_private_argument_with_concrete_shape(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR grid:ARRAY[2,2] OF STRING[4] unused:INTEGER
ROUTINE choose_row:INTEGER
BEGIN
  PAUSE
  RETURN 2
END choose_row
ROUTINE use(row:ARRAY OF STRING)
BEGIN
  row[1]='private'
  PAUSE
  IF row[2]='read' THEN WRITE(row[1],row[2]) ELSE WRITE(unused) ENDIF
END use
BEGIN
  grid[2,1]='keep'
  grid[2,2]='read'
  use(grid[choose_row()])
  WRITE(grid[2,1])
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'privreadkeep')

    def test_pausing_array_result_flows_into_a_private_argument_and_write(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
ROUTINE make:ARRAY OF INTEGER
VAR values:ARRAY[2] OF INTEGER
BEGIN
  values[1]=7
  PAUSE
  RETURN values
END make
ROUTINE complete(snapshot:ARRAY OF INTEGER):ARRAY OF INTEGER
BEGIN
  snapshot[2]=9
  PAUSE
  RETURN snapshot
END complete
ROUTINE width_value:INTEGER
BEGIN
  PAUSE
  RETURN 3
END width_value
BEGIN
  WRITE(complete(make())::width_value())
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'  7  9')

    def test_bad_forwarded_array_shape_rejects_entry_after_later_argument_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child="""PROGRAM CHILD
VAR data:ARRAY[3] OF INTEGER entered:INTEGER
ROUTINE gate:INTEGER
BEGIN
  PAUSE
  RETURN 1
END gate
ROUTINE take(values:ARRAY[2] OF INTEGER; step:INTEGER)
BEGIN
  entered=step
  PAUSE
END take
ROUTINE forward(values:ARRAY OF INTEGER)
BEGIN
  take(values,gate())
END forward
BEGIN
  entered=0
  forward(data)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')
        main=main.replace("  WRITE('waiting')", """  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]""")
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('Parameter binding type mismatch',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)

    def test_aggregate_result_assignment_captures_rhs_before_a_pausing_prefix_target(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR grid:ARRAY[2,2] OF INTEGER source:ARRAY[2] OF INTEGER
    h,s,unused:INTEGER
ROUTINE make:ARRAY OF INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  RETURN source
END make
ROUTINE pick:INTEGER
BEGIN
  CLOSE_TPE(h,s)
  source[1]=98
  PAUSE
  RETURN 1
END pick
ROUTINE change(saved:INTEGER)
BEGIN
  grid[pick()]=make()
  saved=99
END change
BEGIN
  source[1]=7
  source[2]=9
  grid[2,1]=11
  change(grid[1,2])
  IF (grid[1,1]=7) AND (grid[1,2]=99) THEN
    WRITE(grid[1,1],':',grid[1,2],':',source[1],CR)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(tuple(map(int,output.split(':'))),(7,99,98))
        self.assertEqual(result['programs']['CHILD']['values']['GRID'][0],[7,99])

    def test_record_result_assignment_preserves_known_and_missing_fields(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER pending:INTEGER ENDSTRUCTURE
VAR target:row_t unused:INTEGER
ROUTINE make:row_t
VAR local:row_t
BEGIN
  local.amount=7
  PAUSE
  RETURN local
END make
BEGIN
  target.pending=9
  target=make()
  IF target.amount=7 THEN WRITE(target.amount) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 7')
        self.assertEqual(result['programs']['CHILD']['values']['TARGET'],
                         {'AMOUNT':7,'PENDING':{'uninitialized':True}})

    def test_bounded_ordinary_results_keep_the_copy_through_a_pausing_destination(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        types = "TYPE row_t=STRUCTURE amount:INTEGER extra:INTEGER ENDSTRUCTURE"
        child = """PROGRAM CHILD
{types}
VAR source,target:{storage}
    supplied,chosen,recipient,visits,reached,unused:INTEGER
ROUTINE capture(data:{storage}; selector:INTEGER):{result} FROM LIB
ROUTINE forward(data:{storage}; selector:INTEGER):{result} FROM LIB
ROUTINE destination:INTEGER VAR saved:INTEGER BEGIN
  saved=recipient chosen=99 recipient=99
  visits=visits+1
  {source_first}=90 {source_second}=91
  PAUSE
  RETURN saved
END destination
{receiver}
BEGIN
  {source_first}=11 {source_second}=22 {source_second_extra}=8
  FOR {source_first_extra}=2 TO 1 DO ENDFOR
  {target_first}=31 {target_second}=32 {target_first_extra}=3 {target_second_extra}=4
  chosen=(supplied AND 1)+{source_offset} recipient=(supplied AND 1)+{target_offset}
  visits=0
  {transfer}
  IF ({target_first}=11) OR ({target_first}=22) OR ({target_second}=11) OR ({target_second}=22) THEN
    WRITE(reached)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD"""
        library = """PROGRAM LIB
{types}
ROUTINE pick(selector:INTEGER):INTEGER VAR saved:INTEGER BEGIN
  saved=selector
  PAUSE
  RETURN saved
END pick
ROUTINE capture(data:{storage}; selector:INTEGER):{result} BEGIN
  RETURN data[pick(selector)]
END capture
ROUTINE forward(data:{storage}; selector:INTEGER):{result} BEGIN
  RETURN capture(data,selector)
END forward
BEGIN
END LIB"""
        cases = {
            'record': ('ARRAY[2] OF row_t', 'row_t', 'capture', '[{index}].amount', '[{index}].extra'),
            'record-argument': ('ARRAY[2] OF row_t', 'row_t', 'forward', '[{index}].amount', '[{index}].extra'),
            'row': ('ARRAY[2,2] OF INTEGER', 'ARRAY OF INTEGER', 'forward', '[{index},1]', '[{index},2]'),
        }

        def run(case, supplied, *, invalid=None):
            storage, result_type, call, value_ref, extra_ref = cases[case]
            addresses = {}
            for array in ('source', 'target'):
                for index, label in enumerate(('first', 'second'), 1):
                    key = f'{array}_{label}'
                    addresses[key] = array + value_ref.format(index=index)
                    addresses[key + '_extra'] = array + extra_ref.format(index=index)
            pauses = 1 if invalid == 'source' else 2
            handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * pauses)
            invoke = f'{call}(source,chosen)'
            if case == 'record-argument':
                receiver = "ROUTINE put(snapshot:row_t; receiving:row_t) BEGIN receiving=snapshot END put"
                transfer = f'put({invoke},target[destination()])'
            else:
                receiver = ''
                transfer = f'target[destination()]={invoke}'
            body = child.format(types=types, storage=storage, result=result_type, receiver=receiver, transfer=transfer,
                                source_offset=2 if invalid == 'source' else 1,
                                target_offset=2 if invalid == 'target' else 1, **addresses)
            lib = library.format(types=types, storage=storage, result=result_type)
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body), ('LIB', lib)],
                                          variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=79),
            ])
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']

            def pairs(items):
                if result_type == 'row_t':
                    return [(item['AMOUNT'], item['EXTRA']) for item in items]
                return [tuple(item) for item in items]

            missing = {'uninitialized': True}
            expected_source = [(90, missing), (91, 8)]
            expected_target = [(31, 3), (32, 4)]
            if invalid:
                self.assertIn('Array index 3 outside 1..2', result['error']['message'])
                if invalid == 'source':
                    expected_source = [(11, missing), (22, 8)]
                self.assertEqual(values['VISITS'], int(invalid == 'target'))
            else:
                self.assertEqual(result['text_output'], ' 79')
                self.assertEqual((values['VISITS'], values['CHOSEN'], values['RECIPIENT']), (1, 99, 99))
                expected_target[supplied] = (22, 8) if supplied else (11, missing)
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                            ('variable', 'CHILD', 'REACHED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)
            self.assertEqual(pairs(values['SOURCE']), expected_source)
            self.assertEqual(pairs(values['TARGET']), expected_target)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case, invalid in product(cases, ('source', 'target')):
            with self.subTest(case=case, invalid=invalid):
                run(case, 1, invalid=invalid)

    def test_computed_array_keeps_its_fields_and_earlier_indices_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
VAR source:ARRAY[2,2] OF row_t selected,seen,unused:INTEGER
ROUTINE make:ARRAY[2,2] OF row_t
BEGIN
  PAUSE
  RETURN source
END make
ROUTINE first_index:INTEGER
BEGIN
  PAUSE
  RETURN selected
END first_index
ROUTINE second_index:INTEGER
BEGIN
  selected=2
  source[1,2].amount=99
  PAUSE
  RETURN 2
END second_index
BEGIN
  selected=1
  source[1,1].amount=1
  source[1,2].amount=7
  source[2,1].amount=2
  source[2,2].amount=15
  seen=make()[first_index(),second_index()].amount
  IF seen=7 THEN WRITE(seen) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 7')
        self.assertEqual(result['programs']['CHILD']['values']['SOURCE'][0][1]['AMOUNT'],99)

    def test_bad_flat_result_index_is_checked_after_the_later_subscript_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child="""PROGRAM CHILD
VAR bad,seen,entered:INTEGER
ROUTINE make:ARRAY[1,2] OF INTEGER
VAR source:ARRAY[1,2] OF INTEGER
BEGIN
  source[1,1]=7
  RETURN source
END make
ROUTINE later:INTEGER
BEGIN
  entered=1
  PAUSE
  RETURN 1
END later
BEGIN
  bad=0
  entered=0
  seen=make()[bad,later()]
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')
        main=main.replace("  WRITE('waiting')", """  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]""")
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('outside',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],1)

    def test_incompatible_result_shape_leaves_the_selected_target_unchanged(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child="""PROGRAM CHILD
VAR target:ARRAY[2,2] OF INTEGER
ROUTINE make:ARRAY OF INTEGER
VAR source:ARRAY[3] OF INTEGER
BEGIN
  source[1]=7
  RETURN source
END make
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 1
END pick
BEGIN
  target[1,1]=50
  target[1,2]=60
  target[pick()]=make()
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')
        main=main.replace("  WRITE('waiting')", """  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]""")
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('matching logical dimensions',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['TARGET'][0],[50,60])

    def test_receiver_conversion_uses_the_array_prefix_selected_after_a_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR grid:ARRAY[2,2] OF STRING[3] source:ARRAY[2] OF STRING[6] unused:INTEGER
ROUTINE make:ARRAY OF STRING[6]
BEGIN
  PAUSE
  RETURN source
END make
ROUTINE pick:INTEGER
BEGIN
  source[1]='new'
  PAUSE
  RETURN 2
END pick
BEGIN
  source[1]='apple'
  source[2]='plum'
  grid[1,1]='old'
  grid[pick()]=make()
  IF grid[2,1]='app' THEN WRITE(grid[2,1],grid[2,2]) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'appplu')
        self.assertEqual(result['programs']['CHILD']['values']['GRID'][0][0],'old')

    def test_static_array_conversion_precedes_the_pausing_destination_selector(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
TYPE box_t=STRUCTURE cells:ARRAY[2] OF BYTE ENDSTRUCTURE
VAR boxes:ARRAY[1] OF box_t entered:INTEGER
ROUTINE make:ARRAY OF INTEGER
VAR source:ARRAY[2] OF INTEGER
BEGIN
  source[1]=7
  source[2]=256
  PAUSE
  RETURN source
END make
ROUTINE pick:INTEGER
BEGIN
  entered=1
  PAUSE
  RETURN 1
END pick
BEGIN
  boxes[1].cells[1]=10
  boxes[1].cells[2]=20
  entered=0
  boxes[pick()].cells=make()
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('BYTE value outside',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)
        self.assertEqual(result['programs']['CHILD']['values']['BOXES'][0]['CELLS'],[10,20])

        good_main=main.replace('END MAIN','  CONT_TASK(\'CHILD\',s)\nEND MAIN')
        good_child=child.replace('source[2]=256','source[2]=255')
        report,result=self.prepare([('MAIN',good_main),('CHILD',good_child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],1)
        self.assertEqual(result['programs']['CHILD']['values']['BOXES'][0]['CELLS'],[7,255])

    def test_converted_argument_is_private_before_a_later_argument_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR source:ARRAY[2] OF INTEGER unused:INTEGER
ROUTINE advance:INTEGER
BEGIN
  source[1]=99
  PAUSE
  RETURN 5
END advance
ROUTINE take(snapshot:ARRAY OF REAL; step:INTEGER)
BEGIN
  snapshot[1]=snapshot[1]+step
  PAUSE
  IF snapshot[1]=12.0 THEN WRITE(snapshot[1]::0::1) ELSE WRITE(unused) ENDIF
END take
BEGIN
  source[1]=7
  source[2]=9
  take(source,advance())
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 12.0')
        self.assertEqual(result['programs']['CHILD']['values']['SOURCE'],[99,9])

    def test_converted_record_return_preserves_a_known_field_and_partial_storage(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE source_t=STRUCTURE amount:INTEGER note:STRING[8] ENDSTRUCTURE
     target_t=STRUCTURE amount:REAL note:STRING[4] ENDSTRUCTURE
VAR result:target_t unused:INTEGER
ROUTINE make:target_t
VAR local:source_t
BEGIN
  local.amount=7
  PAUSE
  RETURN local
END make
ROUTINE width_value:INTEGER
BEGIN
  PAUSE
  RETURN 0
END width_value
BEGIN
  result=make()
  IF result.amount=7.0 THEN WRITE(result.amount::width_value()::1) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 7.0')
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'],
                         {'AMOUNT':7.0,'NOTE':{'uninitialized':True}})

    def test_editable_aggregate_conversions_keep_checked_fields_across_pauses(self):
        main = """PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        argument = """PROGRAM CHILD
VAR supplied,unused,saved:INTEGER
ROUTINE advance(value:INTEGER):INTEGER
BEGIN
  value=99
  PAUSE
  RETURN 5
END advance
ROUTINE take(snapshot:ARRAY OF REAL; step:INTEGER)
BEGIN
  snapshot[1]=snapshot[1]+step
  PAUSE
  IF (snapshot[1]>=6.0) AND (snapshot[1]<=261.0) AND UNINIT(snapshot[2]) THEN
    saved=snapshot[1]
    WRITE('ready')
  ELSE WRITE(unused) ENDIF
END take
ROUTINE start
VAR source:ARRAY[2] OF INTEGER
BEGIN
  source[1]=(supplied AND 255)+1
  take(source,advance(source[1]))
END start
BEGIN
  start()
END CHILD
"""
        records = """PROGRAM CHILD
TYPE source_t=STRUCTURE amount:REAL title:STRING[8] note:STRING[8] ENDSTRUCTURE
     target_t=STRUCTURE amount:SHORT title:STRING[4] note:STRING[4] ENDSTRUCTURE
VAR result:target_t supplied,unused,saved:INTEGER caption:STRING[8]
ROUTINE make:target_t
VAR local:source_t
BEGIN
  local.amount=(supplied AND 255)+0.75
  local.title=caption
  PAUSE
  RETURN local
END make
BEGIN
  result=make()
  PAUSE
  IF (result.amount>=0) AND (result.amount<=255) AND UNINIT(result.note) AND NOT UNINIT(result.title) THEN
    saved=result.amount
    WRITE('ready')
  ELSE WRITE(unused) ENDIF
END CHILD
"""
        receiver = """PROGRAM CHILD
{declarations}
VAR source:ARRAY[2] OF REAL supplied,unused,saved:INTEGER
ROUTINE make:ARRAY OF REAL
BEGIN
  PAUSE
  RETURN source
END make
ROUTINE pick:INTEGER
BEGIN
  source[1]=99.0
  PAUSE
  RETURN {row}
END pick
BEGIN
  source[1]=7.0
  source[2]={editable}
  {selection}=make()
  IF {first}=7 THEN
    saved={second}
    WRITE('ready')
  ELSE WRITE(unused) ENDIF
END CHILD
"""
        boxed = dict(declarations='TYPE box_t=STRUCTURE cells:ARRAY[2] OF BYTE ENDSTRUCTURE\n'
                     'VAR boxes:ARRAY[1] OF box_t', row=1,
                     selection='boxes[pick()].cells', first='boxes[1].cells[1]', second='boxes[1].cells[2]')
        prefix = dict(declarations='VAR grid:ARRAY[2,2] OF BYTE', row=2,
                      selection='grid[pick()]', first='grid[2,1]', second='grid[2,2]')
        editable = '(supplied AND 255)+0.75'
        cases = (
            ('argument', argument, 24, True),
            ('return', records, 18, True),
            ('overlapping-guard', records.replace('result.amount<=255', 'result.amount<=100'), 18, None),
            ('receiver', receiver.format(**boxed, editable=editable), 18, True),
            ('prefix', receiver.format(**prefix, editable=editable), 18, True),
            ('possible-overflow', receiver.format(**boxed, editable='(supplied AND 1)+255.75'), 255, False),
        )
        for label, child, expected, safe in cases:
            with self.subTest(label=label):
                context = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=18)]
                inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
                if label in ('return', 'overlapping-guard'):
                    context.append(dict(program='CHILD', path='CAPTION', type=['STRING', 8], value='apple'))
                    inputs.append(('variable', 'CHILD', 'CAPTION', 'conditional'))
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=context)
                if safe is True:
                    self.assert_inputs(report, inputs)
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation',
                                                  'task-wait', 'task-continuation'])
                elif safe is None:
                    self.assert_inputs(report, [*inputs, ('variable', 'CHILD', 'UNUSED', 'conditional')])
                else:
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['text_output'], 'ready')
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['SAVED'], expected)
                if label == 'return':
                    self.assertEqual(values['RESULT']['NOTE'], {'uninitialized': True})
                    self.assertEqual(values['RESULT']['TITLE'], 'appl')
                if label in ('receiver', 'possible-overflow'):
                    self.assertEqual(values['SOURCE'][0], 99.0)
                    self.assertEqual(values['BOXES'][0]['CELLS'], [7, expected])
                if label == 'prefix':
                    self.assertEqual(values['SOURCE'][0], 99.0)
                    self.assertEqual(values['GRID'][1], [7, expected])

    def test_uninit_proves_editable_builtin_fields_across_pauses(self):
        main = """PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        source = """PROGRAM CHILD
VAR supplied,unused:INTEGER missing:BOOLEAN
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 1
END pick
ROUTINE inspect
VAR vectors:ARRAY[1] OF VECTOR configs:ARRAY[1] OF CONFIG
BEGIN
  {prepare}
  missing=UNINIT({selected})
  IF {check} THEN WRITE('ready') ELSE WRITE(unused) ENDIF
END inspect
BEGIN
  inspect()
END CHILD
"""
        vector = 'vectors[1].x=(supplied AND 255)+0.75 vectors[1].y=9.0'
        cases = (
            ('editable-missing', vector, 'vectors[pick()]', True, True),
            ('editable-complete', vector + ' vectors[1].z=0.0', 'vectors[pick()]', False, True),
            ('config-turn', 'configs[1].cfg_turn_no1=(supplied AND 7)-4', 'configs[pick()]', True, True),
            ('possibly-invalid-turn', 'configs[1].cfg_turn_no1=(supplied AND 7)+1', 'configs[pick()]', True, False),
        )
        for label, prepare, selected, missing, safe in cases:
            with self.subTest(label=label):
                child = source.format(prepare=prepare, selected=selected, check='missing' if missing else 'NOT missing')
                variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=18)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=variables)
                if safe:
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                else:
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['text_output'], 'ready')
                self.assertEqual(result['programs']['CHILD']['values']['MISSING'], missing)

    def test_uninit_keeps_missing_members_of_detached_results_across_pauses(self):
        main = """PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,unused,marker:INTEGER missing:BOOLEAN
ROUTINE take_rows(value:INTEGER):ARRAY OF {schema} FROM LIB
ROUTINE pick:INTEGER
BEGIN
  marker=2
  PAUSE
  RETURN {index}
END pick
BEGIN
  marker=1
  missing=UNINIT(take_rows(supplied)[pick()]{member})
  IF {check} AND (marker=2) THEN WRITE('ready') ELSE WRITE(unused) ENDIF
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE take_rows(value:INTEGER):ARRAY OF {schema}
VAR rows:ARRAY[2] OF {schema}
BEGIN
  {prepare}
  PAUSE
  RETURN rows
END take_rows
BEGIN END LIB
"""
        vectors = 'rows[1].x=(value AND 255)+0.75 rows[1].y=3.0 rows[2].x=1.0 rows[2].y=2.0 rows[2].z=3.0'
        joints = 'rows[1][1]=(value AND 255)+0.75'
        cases = (
            ('partial-vector', 'VECTOR', vectors, 1, '', True),
            ('missing-vector-field', 'VECTOR', vectors, 1, '.z', True),
            ('complete-vector', 'VECTOR', vectors, 2, '', False),
            ('partial-joint', 'JOINTPOS2', joints, 1, '', True),
            ('missing-joint-axis', 'JOINTPOS2', joints, 1, '[2]', True),
        )
        for label, schema, prepare, index, member, missing in cases:
            with self.subTest(label=label):
                variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=18)]
                child_source = child.format(schema=schema, index=index, member=member,
                                            check='missing' if missing else 'NOT missing')
                report, result = self.prepare(
                    [('MAIN', main), ('CHILD', child_source), ('LIB', library.format(schema=schema, prepare=prepare))],
                    variables=variables,
                )
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation',
                                              'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['text_output'], 'ready')
                self.assertEqual(result['programs']['CHILD']['values']['MISSING'], missing)

    def test_nested_value_argument_resumes_before_entering_its_callee_and_procedure(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR answer,trace,unused:INTEGER
ROUTINE inner:INTEGER
BEGIN
  trace=trace*10+1
  PAUSE
  RETURN 3
END inner
ROUTINE middle(value:INTEGER):INTEGER
BEGIN
  trace=trace*10+2
  RETURN value+1
END middle
ROUTINE finish(output:INTEGER; value:INTEGER)
BEGIN
  trace=trace*10+3
  output=value
END finish
BEGIN
  trace=0
  finish(answer,middle(inner()))
  IF (trace=123) AND (answer=4) THEN WRITE(answer) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(int(result['text_output']),4)

    def test_paused_argument_leaves_an_unsupported_later_argument_dormant(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END MAIN
"""
        child="""PROGRAM CHILD
VAR late:INTEGER
ROUTINE park:INTEGER
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  RETURN 1
END park
ROUTINE finish(first_value:INTEGER; last_value:INTEGER)
BEGIN
  WRITE(first_value,last_value)
END finish
BEGIN
  finish(park(),ABS(late))
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        blocked,text=result['text_output'].split(':')
        self.assertEqual((int(blocked),text),(4,'prior'))

    def test_failed_argument_does_not_establish_a_pause_in_a_later_argument(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        cases=(('seed+2','INTEGER overflow'),('MAXINT','INTEGER storage excludes MAXINT'))
        for argument,message in cases:
            with self.subTest(argument=argument):
                child=f"""PROGRAM CHILD
VAR seed:INTEGER
ROUTINE park:INTEGER
BEGIN
  PAUSE
  RETURN 1
END park
ROUTINE finish(first_value:INTEGER; last_value:INTEGER)
BEGIN
  WRITE(first_value,last_value)
END finish
BEGIN
  seed=2147483646
  finish({argument},park())
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'],'failed')
                self.assertIn(message,result['error']['message'])
                self.assertEqual(result['text_output'],'')

    def test_multidimensional_read_retains_the_first_subscript_across_the_second(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_type=STRUCTURE amount:INTEGER ENDSTRUCTURE
VAR items:ARRAY[2,2] OF row_type row,answer,unused:INTEGER
ROUTINE select_column(changed:INTEGER):INTEGER
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  changed=2
  PAUSE
  CLOSE_TPE(h,s)
  RETURN 2
END select_column
BEGIN
  row=1
  items[1,2].amount=42
  items[2,2].amount=99
  answer=items[row,select_column(row)].amount
  PAUSE
  IF (answer=42) AND (row=2) THEN WRITE(answer) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,answer=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(int(answer),42)

    def test_assignment_captures_rhs_before_pausing_in_the_target_subscript(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR cells:ARRAY[2] OF SHORT source_value:REAL unused:INTEGER
ROUTINE select_target:INTEGER
BEGIN
  source_value=90.5
  PAUSE
  RETURN 2
END select_target
BEGIN
  source_value=7.75
  cells[1]=99
  cells[select_target()]=source_value
  IF (cells[2]=7) AND (cells[1]=99) THEN WRITE(cells[2]) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(int(result['text_output']),7)
        self.assertEqual(result['programs']['CHILD']['values']['CELLS'],[99,7])

    def test_pausing_subscripts_capture_for_and_reference_argument_cells(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR counters,cells:ARRAY[2] OF INTEGER slot,trace,unused:INTEGER
ROUTINE select_cell(selected:INTEGER):INTEGER
VAR captured:INTEGER
BEGIN
  captured=selected
  selected=2
  PAUSE
  RETURN captured
END select_cell
ROUTINE assign_cell(output:INTEGER; value:INTEGER)
BEGIN
  output=value
END assign_cell
BEGIN
  slot=1
  trace=0
  counters[2]=99
  cells[2]=88
  FOR counters[select_cell(slot)]=1 TO 2 DO
    trace=trace*10+counters[1]
  ENDFOR
  slot=1
  assign_cell(cells[select_cell(slot)],trace)
  IF UNINIT(counters[1]) AND (counters[2]=99) AND (cells[1]=12) AND (cells[2]=88) THEN
    WRITE(cells[1])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(int(result['text_output']),12)

    def test_flat_subscripts_pause_before_bounds_check_and_keep_unknown_addresses_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text)
END MAIN
"""
        child_template="""PROGRAM CHILD
VAR cells:ARRAY[2,2] OF INTEGER n,unknown_index:INTEGER
ROUTINE select_column:INTEGER
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
  RETURN {column}
END select_column
BEGIN
  n=cells[{row},select_column()]
  PAUSE
END CHILD
"""
        first=child_template.format(row=3,column=1)
        report,result=self.prepare([('MAIN',main),('CHILD',first)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        blocked,text=result['text_output'].split(':')
        self.assertEqual((int(blocked),text),(4,'prior'))

        main=main.replace("  text='prior'", """  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'""")
        unknown=child_template.format(row=1,column='unknown_index')
        report,_=self.prepare([('MAIN',main),('CHILD',unknown)],replay=False)
        candidates=[row for row in report['inputs'] if row['program']=='CHILD']
        self.assertEqual([(row['path'],row['certainty']) for row in candidates],
                         [('UNKNOWN_INDEX','conditional')])
        codes=[row['code'] for row in report['unresolved']]
        self.assertIn('condition-source',codes)
        self.assertIn('dynamic-address',codes)

    def test_scalar_write_retains_the_value_across_width_and_base_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONTINUE PROGRAM[2]
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR n,h,s,trace:INTEGER
ROUTINE width_value:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  n=32
  trace=trace*10+1
  PAUSE
  RETURN 4
END width_value
ROUTINE base_value:INTEGER
BEGIN
  CLOSE_TPE(h,s)
  n=99
  trace=trace*10+2
  PAUSE
  RETURN 16
END base_value
BEGIN
  n=10
  trace=0
  WRITE('V=',n::width_value()::base_value(),'/',n,CR)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(output,'V= 00A/ 99')
        self.assertEqual(result['programs']['CHILD']['values']['TRACE'],12)

    def test_failed_write_item_format_does_not_reach_the_following_item(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR reached:INTEGER
ROUTINE invalid_width:INTEGER
BEGIN
  PAUSE
  RETURN 255
END invalid_width
ROUTINE later_item:INTEGER
BEGIN
  reached=1
  PAUSE
  RETURN 42
END later_item
BEGIN
  reached=0
  WRITE('earlier',7::invalid_width(),later_item())
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('WRITE width',result['error']['message'])
        self.assertEqual(result['text_output'],'')
        self.assertEqual(result['programs']['CHILD']['values']['REACHED'],0)

    def test_aggregate_write_captures_nested_record_fields_before_two_pausing_formats(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  text='prior'
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  GET_TPE_STR_REG(1,text,s)
  WRITE(s,':',text,CR)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE pair_t=STRUCTURE first:INTEGER second:ARRAY[1] OF INTEGER ENDSTRUCTURE
VAR numbers:pair_t h,s:INTEGER
ROUTINE width_value:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  numbers.first=88
  PAUSE
  RETURN 4
END width_value
ROUTINE base_value:INTEGER
BEGIN
  CLOSE_TPE(h,s)
  numbers.second[1]=99
  PAUSE
  RETURN 16
END base_value
BEGIN
  numbers.first=10
  numbers.second[1]=15
  WRITE('V=',numbers::width_value()::base_value(),'/',numbers.second[1],CR)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('teach_string_register','SHARED','1','required')])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        blocked,ready,output=result['text_output'].splitlines()
        first_status,previous=blocked.split(':')
        next_status,current=ready.split(':')
        self.assertEqual((int(first_status),previous,int(next_status),current),(4,'prior',0,'ready'))
        self.assertEqual(output,'V= 00A 00F/ 99')
        self.assertEqual(result['programs']['CHILD']['values']['NUMBERS'],{'FIRST':88,'SECOND':[99]})

    def test_pausing_aggregate_selector_finishes_before_the_fields_are_captured(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR grid:ARRAY[2,2] OF INTEGER
ROUTINE choose_row:INTEGER
BEGIN
  PAUSE
  grid[1,1]=7
  RETURN 1
END choose_row
ROUTINE width_value:INTEGER
BEGIN
  grid[1,1]=55
  grid[1,2]=66
  PAUSE
  RETURN 3
END width_value
BEGIN
  grid[1,1]=1
  grid[1,2]=9
  WRITE(grid[choose_row()]::width_value(),'|',VEC(1,2,3)::0::1)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                     'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'  7  9| 1.0 2.0 3.0')

    def test_bounded_ordinary_write_captures_aggregate_before_pausing_formats(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        types = "TYPE row_t=STRUCTURE first:INTEGER rest:ARRAY[1] OF INTEGER ENDSTRUCTURE"
        child = """PROGRAM CHILD
{types}
VAR source:{storage}
    supplied,selected,width_hits,base_hits,reached,unused:INTEGER
{imports}
ROUTINE pick:INTEGER VAR saved:INTEGER BEGIN
  saved=selected
  PAUSE
  {first}=10 {second}=11
  RETURN saved
END pick
ROUTINE field_width:INTEGER BEGIN
  width_hits=width_hits+1 selected=99
  {first}=88 {second}=99
  PAUSE
  RETURN {width}
END field_width
ROUTINE field_base:INTEGER BEGIN
  base_hits=base_hits+1
  {first_rest}=77 {second_rest}=78
  PAUSE
  RETURN 16
END field_base
BEGIN
  {first}=1 {first_rest}=15 {second}=2 {second_rest}=16
  {missing}
  selected=(supplied AND 1)+{offset} width_hits=0 base_hits=0
  {operation}
  {close}
  IF (width_hits=1) AND (base_hits={base_count}) THEN WRITE(reached) ELSE WRITE(unused) ENDIF
END CHILD"""
        library = """PROGRAM LIB
{types}
ROUTINE capture(data:ARRAY[2] OF row_t; selected:INTEGER):row_t
VAR saved:INTEGER
BEGIN
  saved=selected
  PAUSE
  data[1].first=10 data[2].first=11
  RETURN data[saved]
END capture
ROUTINE make(data:ARRAY[2] OF row_t):ARRAY OF row_t BEGIN
  PAUSE
  RETURN data
END make
BEGIN
END LIB"""
        cases = {
            'console-row': ('source[pick()]', 'ARRAY[2,2] OF INTEGER', None, False),
            'console-result': ('capture(source,selected)', 'ARRAY[2] OF row_t', None, False),
            'file-detached': ('make(source)[pick()]', 'ARRAY[2] OF row_t', 'WO', True),
            'file-binary': ('source[pick()]', 'ARRAY[2] OF row_t', 'WB', False),
        }

        def run(case, supplied, *, invalid=None):
            operand, storage, mode, detached = cases[case]
            if case == 'console-row':
                first, second, first_rest, second_rest = ('source[1,1]', 'source[2,1]', 'source[1,2]', 'source[2,2]')
            else:
                first, second, first_rest, second_rest = (
                    'source[1].first', 'source[2].first', 'source[1].rest[1]', 'source[2].rest[1]',
                )
            if mode == 'WB':
                operation = f'WRITE OUTPUT({operand}::field_width())'
                width, base_count = 2, 0
            else:
                stream = ' OUTPUT' if mode else ''
                operation = f"WRITE{stream}('V=',{operand}::field_width()::field_base(),CR)"
                width, base_count = 4, 1
            imports = ''
            if case == 'console-result':
                imports = 'ROUTINE capture(data:ARRAY[2] OF row_t; selected:INTEGER):row_t FROM LIB'
            elif detached:
                imports = 'ROUTINE make(data:ARRAY[2] OF row_t):ARRAY OF row_t FROM LIB'
            missing = f'FOR {second_rest}=2 TO 1 DO ENDFOR' if invalid == 'missing' else ''
            pauses = 1 + int(detached)
            if not invalid:
                pauses += 1 + base_count
            handoffs = '\n  '.join(["WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"] * pauses)
            body = child.format(types=types, storage=storage, imports=imports, first=first, second=second,
                                first_rest=first_rest, second_rest=second_rest, missing=missing, width=width,
                                offset=2 if invalid == 'index' else 1, operation=operation, base_count=base_count,
                                close='CLOSE FILE OUTPUT' if mode else '')
            sources = [('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)]
            if imports:
                sources.append(('LIB', library.format(types=types)))
            report, result = self.prepare(sources, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=80),
            ], predefined_files={'OUTPUT': {'name': 'out', 'mode': mode}} if mode else None,
                files={} if mode else None)
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            if invalid:
                self.assertIn('Array index 3' if invalid == 'index' else 'uninitialized', result['error']['message'])
                self.assertEqual((values['WIDTH_HITS'], values['BASE_HITS']), (0, 0))
                self.assertEqual(result['text_output'], '')
                return
            self.assertEqual((values['SELECTED'], values['WIDTH_HITS'], values['BASE_HITS']), (99, 1, base_count))
            prefix = 1 if detached else 10
            rendered = f'V= {prefix + supplied:03X} {15 + supplied:03X}\n'
            if mode:
                self.assertEqual(result['text_output'], ' 80')
                expected = (bytes((10 + supplied, 0, 15 + supplied, 0)) if mode == 'WB' else rendered.encode('ascii'))
                self.assertEqual(bytes.fromhex(result['context']['files']['out']['hex']), expected)
            else:
                self.assertEqual(result['text_output'], rendered + ' 80')
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case, invalid in (('console-row', 'missing'), ('console-result', 'missing'), ('file-detached', 'index')):
            with self.subTest(case=case, invalid=invalid):
                run(case, 1, invalid=invalid)

    def test_missing_aggregate_field_prevents_a_pause_in_the_format(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE number:INTEGER label:STRING[8] ENDSTRUCTURE
VAR row:row_t entered:INTEGER
ROUTINE width_value:INTEGER
BEGIN
  entered=1
  PAUSE
  RETURN 4
END width_value
BEGIN
  entered=0
  row.number=7
  WRITE(row::width_value())
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[('variable','CHILD','ROW','conditional')])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('uninitialized',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)

    def test_plain_aggregate_write_can_precede_a_top_level_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR row:ARRAY[2] OF INTEGER
BEGIN
  row[1]=7
  row[2]=9
  WRITE(row)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],' 7 9')

    def test_aggregate_write_checks_expanded_batch_count_after_the_last_item(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        items=','.join(['letters']*32+['last_item()'])
        child=f"""PROGRAM CHILD
VAR letters:ARRAY[32] OF STRING[1] i:INTEGER
ROUTINE last_item:STRING[1]
BEGIN
  PAUSE
  RETURN ''
END last_item
BEGIN
  FOR i=1 TO 32 DO letters[i]='' ENDFOR
  WRITE({items})
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')

        main=main.replace("  WRITE('waiting')", """  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]""")
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('1024 expanded scalar items',result['error']['message'])
        self.assertEqual(result['text_output'],'')

    def test_write_batch_length_is_checked_after_pausing_in_a_later_item(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child=f"""PROGRAM CHILD
ROUTINE last_item:INTEGER
BEGIN
  PAUSE
  RETURN 1
END last_item
BEGIN
  WRITE('{'a'*130}','{'b'*130}',last_item())
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')

        main=main.replace("  WRITE('waiting')", """  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]""")
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('WRITE combined output',result['error']['message'])
        self.assertEqual(result['text_output'],'')

    def test_path_range_write_captures_reverse_nodes_and_header_before_a_pausing_edit(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR route:PATH NODEDATA=node_t PATHHEADER=header_t seed:node_t s:INTEGER
ROUTINE width_value:INTEGER
BEGIN
  route[1].amount=44
  DELETE_NODE(route,2,s)
  PAUSE
  RETURN 3
END width_value
BEGIN
  route.total=2
  seed.amount=7
  APPEND_NODE(route,seed,s)
  seed.amount=9
  APPEND_NODE(route,seed,s)
  WRITE(route[2..0]::width_value(),'|',route)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'  9  7  2| 2 44')
        route=result['programs']['CHILD']['values']['ROUTE']
        self.assertEqual(route,{'data':{'TOTAL':2},'nodes':[{'AMOUNT':44}]})

    def test_path_write_keeps_bounded_endpoints_and_captured_values_across_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        template = """PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=header_t
VAR source,replacement:route_t bank:ARRAY[2] OF route_t stream:FILE seed:node_t
    supplied,choice,status,visits,unused,first,last,tail:INTEGER
ROUTINE first_bound:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  COPY_PATH(replacement,0,0,source,status)
  visits=visits+1
  PAUSE
  RETURN saved
END first_bound
ROUTINE saved_route:route_t BEGIN
  visits=visits+1
  PAUSE
  RETURN source
END saved_route
ROUTINE width_value:INTEGER BEGIN
  source.total=10
  bank[1,1].amount=77
  bank[2,1].amount=88
  choice=99
  visits=visits+1
  PAUSE
  RETURN {width}
END width_value
BEGIN
  visits=0
  choice=(supplied AND 1)+{offset}
  source.total=3
  replacement.total=9
  bank[1].total=70
  bank[2].total=80
  seed.amount=17
  APPEND_NODE(source,seed,status)
  APPEND_NODE(bank[1],seed,status)
  seed.amount=19
  APPEND_NODE(source,seed,status)
  APPEND_NODE(bank[1],seed,status)
  seed.amount=41
  APPEND_NODE(bank[2],seed,status)
  seed.amount=43
  APPEND_NODE(bank[2],seed,status)
  seed.amount=88
  APPEND_NODE(replacement,seed,status)
  {body}
  IF visits<>{pauses} THEN WRITE(unused) ENDIF
END CHILD"""
        archived = "WRITE(source[first_bound()..0]::width_value(),'|',source)"
        detached = "WRITE(saved_route()[0..choice]::width_value(),'|',source)"
        binary = """OPEN FILE stream('RWB','out')
  WRITE stream(bank[choice,choice..3-choice]::width_value(),23)
  SET_FILE_POS(stream,0,status)
  READ stream(first,last,tail)
  IF ((first=17) AND (last=19)) OR ((first=43) AND (last=41)) THEN
    IF (tail<>23) OR (GET_FILE_POS(stream)<>12) THEN WRITE(unused) ENDIF
  ELSE
    WRITE(unused)
  ENDIF
  CLOSE FILE stream"""
        cases = {'archived': (archived, 3, 2), 'detached': (detached, 3, 2), 'bank': (binary, 4, 1)}

        def run(shape, supplied, *, offset=1):
            body, width, pauses = cases[shape]
            handoffs = "\n  ".join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            child = template.format(body=body, width=width, offset=offset, pauses=pauses)
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            return self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', child)],
                                variables=values, files={})

        for shape, (_, _, pauses) in cases.items():
            for supplied in (0, 1):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(shape, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['VISITS'], values['CHOICE']), (pauses, 99))
                    if shape == 'bank':
                        expected = (17, 19) if supplied == 0 else (43, 41)
                        self.assertEqual((values['FIRST'], values['LAST'], values['TAIL']), (*expected, 23))
                    else:
                        emitted, live = (part.split() for part in result['text_output'].split('|'))
                        if shape == 'archived':
                            self.assertEqual(emitted, ['17', '3'] if supplied == 0 else ['19', '17', '3'])
                            self.assertEqual(live, ['10', '88'])
                        else:
                            self.assertEqual(emitted, ['3', '17'] if supplied == 0 else ['3', '17', '19'])
                            self.assertEqual(live, ['10', '17', '19'])
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for supplied, expected in ((0, 'completed'), (1, 'failed')):
            report, result = run('archived', supplied, offset=2)
            self.assertIn('path-topology', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], expected, result['error'])
            if expected == 'failed':
                self.assertEqual(result['text_output'], '')
                self.assertEqual(result['programs']['CHILD']['values']['VISITS'], 1)
            else:
                self.assertEqual(result['text_output'].split('|')[0].split(), ['19', '17', '3'])

    def test_path_range_retains_selected_bank_cell_across_pausing_bounds(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR routes:ARRAY[2] OF PATH NODEDATA=node_t PATHHEADER=header_t
    seed:node_t bank,upper,s,unused:INTEGER
ROUTINE first_bound:INTEGER
BEGIN
  bank=2
  seed.amount=9
  APPEND_NODE(routes[1],seed,s)
  PAUSE
  RETURN upper
END first_bound
ROUTINE last_bound:INTEGER
BEGIN
  upper=1
  routes[1,1].amount=8
  PAUSE
  RETURN 0
END last_bound
ROUTINE width_value:INTEGER
BEGIN
  DELETE_NODE(routes[1],2,s)
  PAUSE
  RETURN 3
END width_value
BEGIN
  bank=1
  upper=2
  routes[1].total=4
  routes[2].total=88
  seed.amount=7
  APPEND_NODE(routes[1],seed,s)
  WRITE(routes[bank,first_bound()..last_bound()]::width_value(),'|',routes[bank])
  IF s<>0 THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'  9  8  4| 88')
        self.assertEqual(result['programs']['CHILD']['values']['ROUTES'][0],
                         {'data':{'TOTAL':4},'nodes':[{'AMOUNT':8}]})

    def test_dynamic_path_header_index_can_pause_after_bank_selection(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR routes:ARRAY[2] OF PATH PATHHEADER=header_t selected:INTEGER
ROUTINE pick_bank:INTEGER
BEGIN
  PAUSE
  RETURN selected
END pick_bank
ROUTINE pick_record:INTEGER
BEGIN
  selected=2
  routes[1].total=13
  PAUSE
  RETURN 0
END pick_record
BEGIN
  selected=1
  routes[1].total=11
  routes[2].total=22
  WRITE(routes[pick_bank(),pick_record()]::3,'|',routes[selected])
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 13| 22')

    def test_path_range_checks_bounds_after_the_second_bound_resumes(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child="""PROGRAM CHILD
TYPE header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR route:PATH PATHHEADER=header_t
ROUTINE invalid_first:INTEGER
BEGIN
  RETURN -1
END invalid_first
ROUTINE last_bound:INTEGER
BEGIN
  PAUSE
  RETURN 0
END last_bound
BEGIN
  route.total=4
  WRITE(route[invalid_first()..last_bound()])
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')

        main=main.replace("WRITE('waiting')", "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2]")
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('PATH I/O range',result['error']['message'])
        self.assertEqual(result['text_output'],'')

    def test_pausing_queue_row_selector_captures_current_values_before_formats(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR queues:ARRAY[2,2] OF QUEUE_TYPE backing:ARRAY[2] OF INTEGER
    first,last,s,unused:INTEGER
ROUTINE bank_row:INTEGER
BEGIN
  APPEND_QUEUE(9,queues[2,1],backing,last,s)
  PAUSE
  RETURN 2
END bank_row
ROUTINE width_value:INTEGER
BEGIN
  MODIFY_QUEUE(77,first,queues[2,1],backing,s)
  PAUSE
  RETURN 3
END width_value
BEGIN
  INIT_QUEUE(queues[2,1])
  INIT_QUEUE(queues[2,2])
  APPEND_QUEUE(7,queues[2,1],backing,first,s)
  WRITE(queues[bank_row()]::width_value(),'|',queues[2,1])
  IF s<>0 THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'  7  9| 77 9')
        self.assertEqual(result['programs']['CHILD']['values']['BACKING'],[77,9])

    def test_missing_path_leaf_prevents_the_format_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
VAR route:PATH NODEDATA=node_t s,entered:INTEGER
ROUTINE width_value:INTEGER
BEGIN
  entered=1
  PAUSE
  RETURN 3
END width_value
BEGIN
  entered=0
  APPEND_NODE(route,s)
  WRITE(route::width_value())
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('uninitialized',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)

    def test_queue_array_capture_preserves_entry_order_across_a_pausing_append(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR queues:ARRAY[2] OF QUEUE_TYPE left_buf,right_buf:ARRAY[2] OF INTEGER
    entry,s,unused:INTEGER
ROUTINE width_value:INTEGER
BEGIN
  APPEND_QUEUE(11,queues[2],right_buf,entry,s)
  PAUSE
  RETURN 3
END width_value
BEGIN
  INIT_QUEUE(queues[1])
  INIT_QUEUE(queues[2])
  APPEND_QUEUE(7,queues[1],left_buf,entry,s)
  APPEND_QUEUE(9,queues[1],left_buf,entry,s)
  APPEND_QUEUE(88,queues[1],left_buf,entry,s)
  IF (s=2) AND (entry=2) THEN
    WRITE(queues::width_value(),'|',queues[2])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'  7  9| 11')
        self.assertEqual(result['programs']['CHILD']['values']['LEFT_BUF'],[7,9])
        self.assertEqual(result['programs']['CHILD']['values']['RIGHT_BUF'],[11,0])

    def test_write_captures_whole_collections_selected_from_bounded_banks(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        template = """PROGRAM CHILD
{types}
VAR bank:ARRAY[2,2] OF {storage} stream:FILE
    left_buf,right_buf:ARRAY[3] OF INTEGER
    supplied,choice,visits,status,left_id,right_id,extra,first,second,tail,unused:INTEGER
ROUTINE row_number:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  visits=visits+1
  PAUSE
  RETURN saved
END row_number
ROUTINE column_number:INTEGER BEGIN
  choice=99
  visits=visits+1
  PAUSE
  RETURN 1
END column_number
ROUTINE format_width:INTEGER BEGIN
  {edit}
  visits=visits+1
  PAUSE
  RETURN {width}
END format_width
BEGIN
  choice=(supplied AND 1)+1
  visits=0
  {prepare}
  {body}
  IF visits<>{pauses} THEN WRITE(unused) ENDIF
END CHILD"""
        queue_prepare = """INIT_QUEUE(bank[1,2])
  INIT_QUEUE(bank[2,1])
  INIT_QUEUE(bank[2,2])
  {left}
  APPEND_QUEUE(8,bank[2,1],right_buf,right_id,status)
  APPEND_QUEUE(9,bank[2,1],right_buf,extra,status)"""
        queue_body = """OPEN FILE stream('RWB','out')
  WRITE stream(bank[{index}]::format_width(),23)
  IF GET_FILE_POS(stream)=8 THEN
    SET_FILE_POS(stream,0,status)
    READ stream(first,tail)
    IF (first<>7) OR (tail<>23) THEN WRITE(unused) ENDIF
  ELSE
    SET_FILE_POS(stream,0,status)
    READ stream(first,second,tail)
    IF (first<>8) OR (second<>9) OR (tail<>23) THEN WRITE(unused) ENDIF
  ENDIF
  IF BYTES_LEFT(stream)<>0 THEN WRITE(unused) ENDIF
  CLOSE FILE stream"""
        path_prepare = """bank[1,1].total=70
  bank[1,2].total=71
  bank[2,1].total=80
  bank[2,2].total=81
  APPEND_NODE(bank[2,2],status)
  bank[2,2,1].amount=42"""
        path_body = """WRITE(bank[row_number()]::format_width(),'|',bank[1],'|',bank[2])
  IF (bank[1,1].total<>77) OR (bank[2,2,1].amount<>88) THEN WRITE(unused) ENDIF"""

        def run(shape, supplied, *, initialize_left=True):
            path = shape == 'path-row'
            pauses = {'queue-row': 1, 'queue-cell': 3, 'path-row': 2}[shape]
            handoffs = "\n  ".join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            types = ("TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE\n"
                     "     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE") if path else ''
            storage = 'PATH NODEDATA=node_t PATHHEADER=header_t' if path else 'QUEUE_TYPE'
            left = 'INIT_QUEUE(bank[1,1]) APPEND_QUEUE(7,bank[1,1],left_buf,left_id,status)' if initialize_left else ''
            left_edit = 'MODIFY_QUEUE(77,left_id,bank[1,1],left_buf,status)' if initialize_left else ''
            queue_edit = left_edit + ' MODIFY_QUEUE(88,right_id,bank[2,1],right_buf,status)'
            edit = 'bank[1,1].total=77 bank[2,2,1].amount=88' if path else queue_edit
            body = path_body if path else queue_body.format(index='choice' if shape == 'queue-row'
                                                             else 'row_number(),column_number()')
            child = template.format(types=types, storage=storage, edit=edit, body=body, pauses=pauses,
                                    width=3 if path else 4,
                                    prepare=path_prepare if path else queue_prepare.format(left=left))
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            return self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', child)],
                                variables=values, files={})

        for shape in ('queue-row', 'queue-cell', 'path-row'):
            for supplied in (0, 1):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(shape, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    if shape == 'path-row':
                        emitted, live_left, live_right = (part.split() for part in result['text_output'].split('|'))
                        self.assertEqual(emitted, ['70', '71'] if supplied == 0 else ['80', '81', '42'])
                        self.assertEqual((live_left, live_right), (['77', '71'], ['80', '81', '88']))
                    else:
                        expected = (7, 23) if supplied == 0 else (8, 9, 23)
                        self.assertEqual(result['context']['files']['out']['hex'],
                                         ''.join(value.to_bytes(4, 'little').hex() for value in expected))
                        self.assertEqual(values['LEFT_BUF'][0], 77)
                        self.assertEqual(values['RIGHT_BUF'][:2], [88, 9])
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * values['VISITS'])

        for supplied, expected_status in ((0, 'failed'), (1, 'completed')):
            report, result = run('queue-row', supplied, initialize_left=False)
            self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], expected_status, result['error'])
            if expected_status == 'failed':
                self.assertEqual(result['programs']['CHILD']['values']['STREAM']['position'], 0)
                self.assertEqual(result['programs']['CHILD']['values']['VISITS'], 0)
            else:
                self.assertEqual(result['context']['files']['out']['hex'], '080000000900000017000000')

    def test_queue_write_captures_entries_before_pausing_edits(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE backing:ARRAY[3] OF INTEGER
    first,second,last,item,removed,s,unused:INTEGER
ROUTINE edit_queue:INTEGER
BEGIN
  INSERT_QUEUE(11,second,q,backing,s)
  MODIFY_QUEUE(77,first,q,backing,s)
  DELETE_QUEUE(second,q,backing,s)
  GET_QUEUE(q,backing,item,removed,s)
  PAUSE
  APPEND_QUEUE(23,q,backing,last,s)
  RETURN 3
END edit_queue
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(7,q,backing,first,s)
  APPEND_QUEUE(9,q,backing,second,s)
  WRITE(q::edit_queue(),'|',q)
  IF (item=77) AND (removed=1) AND (last=4) AND (s=0) THEN
    WRITE('|',backing)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'  7  9| 11 23| 11 23 0')
        self.assertEqual(result['programs']['CHILD']['values']['BACKING'],[11,23,0])

    def test_queue_call_retains_scalar_arguments_before_a_pausing_reference(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR queues:ARRAY[2] OF QUEUE_TYPE backing:ARRAY[2] OF INTEGER
    stored,handle,s,unused:INTEGER
ROUTINE anchor:INTEGER
BEGIN
  stored=99
  PAUSE
  RETURN handle
END anchor
ROUTINE target_queue:INTEGER
BEGIN
  PAUSE
  RETURN 2
END target_queue
BEGIN
  INIT_QUEUE(queues[2])
  APPEND_QUEUE(8,queues[2],backing,handle,s)
  stored=5
  INSERT_QUEUE(stored,anchor(),queues[target_queue()],backing,s)
  IF (stored=99) AND (backing[1]=5) AND (backing[2]=8) AND (s=0) THEN
    WRITE(queues[2])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 5 8')

    def test_queue_services_keep_bounded_references_through_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE reply_t=STRUCTURE result_value:INTEGER sequence_number:INTEGER result_code:INTEGER ENDSTRUCTURE
VAR queues:ARRAY[2] OF QUEUE_TYPE buffers,copies:ARRAY[2,2] OF INTEGER replies:ARRAY[2] OF reply_t
    supplied,queue_slot,buffer_slot,note_slot,status_slot,visits,unused:INTEGER
ROUTINE make_queue(payload:INTEGER):QUEUE_TYPE
VAR q:QUEUE_TYPE backing:ARRAY[2] OF INTEGER seq,code:INTEGER
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(payload,q,backing,seq,code)
  RETURN q
END make_queue
ROUTINE pick_queue:INTEGER VAR captured:INTEGER BEGIN
  captured=queue_slot
  queue_slot=99
  visits=visits+1
  PAUSE
  RETURN captured
END pick_queue
ROUTINE pick_buffer:INTEGER VAR captured:INTEGER BEGIN
  captured=buffer_slot
  buffer_slot=99
  queue_slot=99
  visits=visits+1
  PAUSE
  RETURN captured
END pick_buffer
ROUTINE pick_status:INTEGER VAR captured:INTEGER BEGIN
  captured=status_slot
  note_slot=99
  buffer_slot=99
  visits=visits+1
  PAUSE
  RETURN captured
END pick_status
BEGIN
  queue_slot=1+(supplied AND 1)
  buffer_slot=2-(supplied AND 1)
  note_slot=1+(supplied AND 1)
  status_slot={status_limit}-(supplied AND 1)
  visits=0
  buffers[1,1]=71 buffers[1,2]=72 buffers[2,1]=81 buffers[2,2]=82
  copies[1,1]=171 copies[1,2]=172 copies[2,1]=181 copies[2,2]=182
  replies[1].result_value=33 replies[2].result_value=43
  replies[1].sequence_number=77 replies[2].sequence_number=78
  replies[1].result_code=91 replies[2].result_code=92
  {setup}
  {operation}
  IF visits<>{pauses} THEN WRITE(unused) ENDIF
  IF (replies[1].result_code<>91) AND (replies[1].result_code<>0) THEN WRITE(unused) ENDIF
  IF (replies[2].result_code<>92) AND (replies[2].result_code<>0) THEN WRITE(unused) ENDIF
  IF UNINIT(queues[1]) AND UNINIT(queues[2]) THEN WRITE(unused) ENDIF
END CHILD"""
        operations = {
            'init': "INIT_QUEUE(queues[pick_queue()])",
            'append': "APPEND_QUEUE(12,queues[pick_queue()],buffers[pick_buffer()],"
                      "replies[note_slot].sequence_number,replies[pick_status()].result_code)",
            'insert': "INSERT_QUEUE(12,1,queues[pick_queue()],buffers[pick_buffer()],replies[pick_status()].result_code)",
            'modify': "MODIFY_QUEUE(12,1,queues[pick_queue()],buffers[pick_buffer()],replies[pick_status()].result_code)",
            'delete': "DELETE_QUEUE(1,queues[pick_queue()],buffers[pick_buffer()],replies[pick_status()].result_code)",
            'copy': "COPY_QUEUE(queues[pick_queue()],buffers[pick_buffer()],0,0,copies[note_slot],"
                    "replies[note_slot].result_value,replies[pick_status()].result_code)",
            'get': "GET_QUEUE(queues[pick_queue()],buffers[pick_buffer()],replies[note_slot].result_value,"
                   "replies[note_slot].sequence_number,replies[pick_status()].result_code)",
        }
        payloads_before = [18, 28]

        def run(case, supplied, *, invalid_status=False):
            pauses = 1 if case == 'init' else 3
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)" for _ in range(pauses))
            setup = {'init': '', 'append': 'INIT_QUEUE(queues[1]) INIT_QUEUE(queues[2])'}.get(
                case, 'queues[1]=make_queue(18) queues[2]=make_queue(28)',
            )
            source = child.format(status_limit=3 if invalid_status else 2, setup=setup,
                                  operation=operations[case], pauses=pauses)
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)],
                                          variables=variables)
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            buffers = [[71, 72], [81, 82]]
            copies = [[171, 172], [181, 182]]
            payloads, numbers, codes = [33, 43], [77, 78], [91, 92]
            entries = [[], []] if case in ('init', 'append') else [[[1, item]] for item in payloads_before]
            previous = payloads_before[supplied]
            if invalid_status:
                self.assertNotEqual(result['status'], 'completed')
                self.assertIn('Array index 3', str(result['error']))
            else:
                self.assertEqual(result['status'], 'completed', result['error'])
                if case != 'init':
                    codes[1 - supplied] = 0
                if case == 'append':
                    entries[supplied] = [[1, 12]]
                    buffers[1 - supplied] = [12, 0]
                    numbers[supplied] = 1
                elif case == 'copy':
                    buffers[1 - supplied] = [previous, 0]
                    copies[supplied][0] = previous
                    payloads[supplied] = 1
                elif case == 'get':
                    numbers[supplied], payloads[supplied] = 1, previous
                if case in ('insert', 'modify', 'delete', 'get'):
                    changed = {'insert': [[2, 12], [1, previous]], 'modify': [[1, 12]], 'delete': [], 'get': []}[case]
                    entries[supplied] = changed
                    buffers[1 - supplied] = [item for _, item in changed] + [0] * (2 - len(changed))
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)
            self.assertEqual([queue['initialized'] for queue in values['QUEUES']],
                             [supplied == 0, supplied == 1] if case == 'init' else [True, True])
            self.assertEqual([queue['entries'] for queue in values['QUEUES']], entries)
            self.assertEqual(values['BUFFERS'], buffers)
            self.assertEqual(values['COPIES'], copies)
            self.assertEqual([reply['RESULT_VALUE'] for reply in values['REPLIES']], payloads)
            self.assertEqual([reply['SEQUENCE_NUMBER'] for reply in values['REPLIES']], numbers)
            self.assertEqual([reply['RESULT_CODE'] for reply in values['REPLIES']], codes)

        for case in operations:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    run(case, supplied)
        with self.subTest(reference='out-of-range status'):
            run('append', 0, invalid_status=True)

    def test_bank_and_named_variable_services_keep_bounded_references_through_pauses(self):
        main = """PROGRAM MAIN VAR status,published:INTEGER BEGIN
  published=63
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)
  WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)
END MAIN"""
        child = """PROGRAM CHILD
TYPE result_t=STRUCTURE int_value:INTEGER real_value:REAL text_value:STRING[3]
    is_real:BOOLEAN is_sim:BOOLEAN var_entry:INTEGER result_code:INTEGER ENDSTRUCTURE
VAR rows:ARRAY[2] OF result_t supplied,first_slot,value_slot,status_slot,visits,status,unused:INTEGER
ROUTINE pick_value:INTEGER VAR captured:INTEGER BEGIN
  captured=first_slot
  first_slot=99
  visits=visits+1
  PAUSE
  RETURN captured
END pick_value
ROUTINE pick_status:INTEGER VAR captured:INTEGER BEGIN
  captured=status_slot
  value_slot=99
  {before_status}
  visits=visits+1
  PAUSE
  RETURN captured
END pick_status
BEGIN
  first_slot=1+(supplied AND 1)
  value_slot=1+(supplied AND 1)
  status_slot={status_limit}-(supplied AND 1)
  visits=0
  rows[1].int_value=51 rows[2].int_value=52
  rows[1].real_value=8.5 rows[2].real_value=9.5
  rows[1].text_value='old' rows[2].text_value='end'
  rows[1].is_real=TRUE rows[2].is_real=TRUE
  rows[1].is_sim=FALSE rows[2].is_sim=FALSE
  rows[1].var_entry=71 rows[2].var_entry=72
  rows[1].result_code=91 rows[2].result_code=92
  {setup}
  {operation}
  IF visits<>2 THEN WRITE(unused) ENDIF
  IF (rows[1].result_code<>91) AND (rows[1].result_code<>{code}) THEN WRITE(unused) ENDIF
  IF (rows[2].result_code<>92) AND (rows[2].result_code<>{code}) THEN WRITE(unused) ENDIF
END CHILD"""
        status_ref = 'rows[pick_status()].result_code'
        numeric_get = ('GET_REG(1,rows[pick_value()].is_real,rows[value_slot].int_value,'
                       'rows[value_slot].real_value,' + status_ref + ')')
        entry_ref = 'rows[value_slot].var_entry'
        value_ref = 'rows[pick_value()].int_value'
        operations = {
            'integer': ('SET_INT_REG(1,42,status)', numeric_get),
            'real': ('SET_REAL_REG(1,2.25,status)', numeric_get),
            'string': ("SET_STR_REG(1,'ALPHA',status)", f'GET_STR_REG(1,rows[pick_value()].text_value,{status_ref})'),
            'range': ('', f'GET_STR_REG(2,rows[pick_value()].text_value,{status_ref})'),
            'port': ('SET_PORT_VAL(20,1,TRUE,status)', f'GET_PORT_VAL(20,1,{value_ref},{status_ref})'),
            'simulation': ('SET_PORT_SIM(10,1,TRUE,status)', f'GET_PORT_SIM(10,1,rows[pick_value()].is_sim,{status_ref})'),
            'get-var': ('', f"GET_VAR({entry_ref},'MAIN','published',{value_ref},{status_ref})"),
            'set-var': ('', f"SET_VAR({entry_ref},'MAIN','published',{value_ref},{status_ref})"),
        }
        service_context = {
            'numeric': {'count': 1, 'values': {}},
            'strings': {'count': 1, 'capacity': 8, 'values': {}},
            'ports': {'counts': {'DIN': 1, 'DOUT': 1}, 'type_codes': {'10': 'DIN', '20': 'DOUT'}},
        }

        def run(case, supplied, *, invalid_status=False):
            setup, operation = operations[case]
            before_status = 'rows[1].int_value=888 rows[2].int_value=999' if case == 'set-var' else ''
            code = 2 if case == 'range' else 0
            source = child.format(setup=setup, operation=operation, before_status=before_status, code=code,
                                  status_limit=3 if invalid_status else 2)
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=variables,
                                          service_context=service_context)
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], 2)
            expected = [dict(INT_VALUE=51, REAL_VALUE=8.5, TEXT_VALUE='old', IS_REAL=True, IS_SIM=False,
                             VAR_ENTRY=71, RESULT_CODE=91),
                        dict(INT_VALUE=52, REAL_VALUE=9.5, TEXT_VALUE='end', IS_REAL=True, IS_SIM=False,
                             VAR_ENTRY=72, RESULT_CODE=92)]
            published = 63
            if invalid_status:
                self.assertNotEqual(result['status'], 'completed')
                self.assertIn('Array index 3', str(result['error']))
            else:
                self.assertEqual(result['status'], 'completed', result['error'])
                expected[1 - supplied]['RESULT_CODE'] = code
                updates = {
                    'integer': {'INT_VALUE': 42, 'IS_REAL': False},
                    'real': {'REAL_VALUE': 2.25},
                    'string': {'TEXT_VALUE': 'ALP'},
                    'range': {},
                    'port': {'INT_VALUE': 1},
                    'simulation': {'IS_SIM': True},
                    'get-var': {'INT_VALUE': 63, 'VAR_ENTRY': 1},
                    'set-var': {'VAR_ENTRY': 1},
                }
                if case == 'set-var':
                    published = expected[supplied]['INT_VALUE']
                    expected[0]['INT_VALUE'], expected[1]['INT_VALUE'] = 888, 999
                expected[supplied].update(updates[case])
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation',
                                              'task-wait', 'task-continuation'])
            self.assertEqual(values['ROWS'], expected)
            self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], published)

        for case in operations:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    run(case, supplied)
        with self.subTest(reference='out-of-range status'):
            run('integer', 0, invalid_status=True)

    def test_queue_copy_and_empty_get_preserve_unwritten_outputs(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE backing,dest:ARRAY[3] OF INTEGER
    first,last,count,s,item,removed,unused:INTEGER
ROUTINE skip_one:INTEGER
BEGIN
  PAUSE
  RETURN 1
END skip_one
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(31,q,backing,first,s)
  APPEND_QUEUE(32,q,backing,last,s)
  dest[2]=55
  dest[3]=66
  COPY_QUEUE(q,backing,first,skip_one(),dest,count,s)
  IF (count=1) AND (s=0) THEN
    COPY_QUEUE(q,backing,99,0,dest,count,s)
    IF (count=0) AND (s=1) THEN
      DELETE_QUEUE(first,q,backing,s)
      GET_QUEUE(q,backing,item,removed,s)
      GET_QUEUE(q,backing,item,removed,s)
      IF (item=32) AND (removed=2) AND (s=61002) THEN
        WRITE(dest,'|',backing)
      ELSE
        WRITE(unused)
      ENDIF
    ELSE
      WRITE(unused)
    ENDIF
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],' 32 55 66| 0 0 0')
        self.assertEqual(result['programs']['CHILD']['values']['DEST'],[32,55,66])

    def test_resumed_queue_call_declines_a_different_backing_array(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE backing,other:ARRAY[2] OF INTEGER
    entry,s:INTEGER item:ARRAY[1] OF INTEGER
ROUTINE target:INTEGER
BEGIN
  PAUSE
  RETURN 1
END target
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(7,q,backing,entry,s)
  GET_QUEUE(q,other,item[target()],entry,s)
  WRITE(item[1])
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('original backing ARRAY',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['BACKING'],[7,0])
        self.assertEqual(result['programs']['CHILD']['values']['ENTRY'],1)

    def test_empty_queue_validates_its_format_before_the_later_item(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR data:QUEUE_TYPE entered:INTEGER
ROUTINE width_value:INTEGER
BEGIN
  PAUSE
  RETURN 255
END width_value
ROUTINE later:INTEGER
BEGIN
  entered=1
  PAUSE
  RETURN 7
END later
BEGIN
  entered=0
  INIT_QUEUE(data)
  WRITE(data::width_value(),later())
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('WRITE width',result['error']['message'])
        self.assertEqual(result['text_output'],'')
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)

    def test_pausing_write_uses_the_default_route_from_its_own_module(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
%CRTDEVICE
ROUTINE value_now:INTEGER
BEGIN
  PAUSE
  RETURN 1
END value_now
BEGIN
  WRITE(value_now())
END CHILD
"""
        for alias in ('TPDISPLAY','OUTPUT'):
            with self.subTest(alias=alias):
                report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False,
                                      predefined_files={alias:{'name':'out','mode':'WO'}})
                if alias=='OUTPUT':
                    self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
                else:
                    self.assert_task_gaps(report,['task-scheduling','task-wait'])

    def test_pausing_default_memory_file_write_can_exceed_the_console_limit(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child=f"""PROGRAM CHILD
%CRTDEVICE
ROUTINE value_now:INTEGER
BEGIN
  PAUSE
  RETURN 7
END value_now
BEGIN
  WRITE('{'a'*130}','{'b'*130}',value_now(),CR)
  CLOSE FILE OUTPUT
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],
                                   predefined_files={'OUTPUT':{'name':'out','mode':'WO',
                                                               'attributes':{'eol':13}}},
                                   files={'out':'old'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'predefined_files','address':'OUTPUT'},report['context_requirements'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'')
        self.assertEqual(result['context']['files']['out']['hex'],(b'a'*130+b'b'*130+b' 7\r').hex())

    def test_explicit_binary_file_preserves_queue_capture_across_format_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE backing:ARRAY[2] OF INTEGER first,last,s,unused:INTEGER
ROUTINE word_width:INTEGER
BEGIN
  MODIFY_QUEUE(42,first,q,backing,s)
  PAUSE
  RETURN 2
END word_width
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(258,q,backing,first,s)
  APPEND_QUEUE(-2,q,backing,last,s)
  WRITE OUTPUT(q::word_width(),CR)
  WRITE OUTPUT(q::2)
  CLOSE FILE OUTPUT
  WRITE TPDISPLAY(9::1)
  CLOSE FILE TPDISPLAY
  IF s<>0 THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],
                                   predefined_files={'OUTPUT':{'name':'out','mode':'WB',
                                                               'attributes':{'reverse':True}},
                                                     'TPDISPLAY':{'name':'out','mode':'APB'}},files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'')
        self.assertEqual(result['context']['files']['out']['hex'],'0102fffe0a002afffe09')

    def test_invalid_binary_format_prevents_later_item_from_reaching_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR entered:INTEGER
ROUTINE bad_width:INTEGER
BEGIN
  PAUSE
  RETURN 3
END bad_width
ROUTINE later:INTEGER
BEGIN
  entered=1
  PAUSE
  RETURN 7
END later
BEGIN
  entered=0
  WRITE OUTPUT(9::bad_width(),later())
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],
                                   predefined_files={'OUTPUT':{'name':'out','mode':'WB'}},files={})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('binary field type/width',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)
        self.assertIn('Close predefined FILE handles',result['capture_errors']['context']['message'])

    def test_competing_predefined_file_alias_cannot_open_during_a_write_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  RUN_TASK('PEER',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[3]
END MAIN
"""
        child="""PROGRAM CHILD
ROUTINE value_now:INTEGER
BEGIN
  PAUSE
  RETURN 17
END value_now
BEGIN
  WRITE OUTPUT(value_now())
END CHILD
"""
        peer="""PROGRAM PEER
VAR entered:INTEGER
ROUTINE value_now:INTEGER
BEGIN
  entered=1
  PAUSE
  RETURN 19
END value_now
BEGIN
  entered=0
  WRITE TPDISPLAY(value_now())
END PEER
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('PEER',peer)],
                                   predefined_files={'OUTPUT':{'name':'out','mode':'WO'},
                                                     'TPDISPLAY':{'name':'out','mode':'WO'}},files={})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('already open',result['error']['message'])
        self.assertEqual(result['programs']['PEER']['values']['ENTERED'],0)
        self.assertIn('Close predefined FILE handles',result['capture_errors']['context']['message'])

    def test_pending_memory_write_rechecks_shared_update_cursor_on_resume(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  RUN_TASK('PEER',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[3]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR entered:INTEGER
ROUTINE value_now:INTEGER
BEGIN
  PAUSE
  RETURN 17
END value_now
BEGIN
  entered=0
  WRITE OUTPUT(value_now()::2)
  entered=1
  PAUSE
END CHILD
"""
        peer="""PROGRAM PEER
BEGIN
  WRITE OUTPUT(9::2,11::1)
  PAUSE
END PEER
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('PEER',peer)],
                                   predefined_files={'OUTPUT':{'name':'out','mode':'UDB'}},
                                   files={'out':'0000'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('UD FILE WRITE must replace bytes',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)

    def test_declared_file_array_retains_open_selector_through_pausing_operands(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[2] OF FILE chosen,unused:INTEGER
ROUTINE select_cell:INTEGER
BEGIN
  PAUSE
  RETURN chosen
END select_cell
ROUTINE file_mode:STRING[4]
BEGIN
  chosen=2
  PAUSE
  RETURN 'WB'
END file_mode
ROUTINE file_name:STRING[8]
BEGIN
  PAUSE
  RETURN 'first'
END file_name
BEGIN
  chosen=1
  OPEN FILE streams[select_cell()](file_mode(),file_name())
  WRITE streams[1](258::2,CR)
  IF (GET_FILE_POS(streams[1])=3) AND (BYTES_LEFT(streams[1])=0) THEN
    chosen=1
    CLOSE FILE streams[select_cell()]
  ELSE
    WRITE(unused)
  ENDIF
  OPEN FILE streams[2]('WO','second')
  WRITE streams[2]('text')
  CLOSE FILE streams[2]
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['context']['files'],{'first':{'hex':'02010a'},
                                                    'second':{'hex':'74657874'}})

    def test_write_captures_declared_handle_before_the_operand_opens_it(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE unused:INTEGER
ROUTINE open_now:INTEGER
BEGIN
  OPEN FILE stream('WB','out')
  PAUSE
  RETURN 258
END open_now
BEGIN
  WRITE stream(open_now()::2)
  CLOSE FILE stream
  OPEN FILE stream('AP','out')
  WRITE stream(9)
  CLOSE FILE stream
  IF IO_STATUS(stream)<>0 THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['text_output'],'')
        self.assertEqual(result['context']['files']['out']['hex'],'020109000000')

    def test_unclosed_routine_file_stays_busy_after_return(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR other:FILE entered:INTEGER
ROUTINE open_local
VAR stream:FILE
BEGIN
  OPEN FILE stream('WO','out')
  PAUSE
END open_local
BEGIN
  entered=0
  open_local
  OPEN FILE other('WO','out')
  entered=1
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('already open',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)

    def test_closed_declared_file_query_respects_a_pausing_selector(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[2] OF FILE unused:INTEGER
ROUTINE pick_cell:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick_cell
BEGIN
  OPEN FILE streams[2]('WO','out')
  CLOSE FILE streams[2]
  IF IO_STATUS(streams[pick_cell()])=0 THEN
    OPEN FILE streams[2]('WO','out')
    WRITE streams[2](17)
    CLOSE FILE streams[2]
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['context']['files']['out']['hex'],'203137')

    def test_file_attributes_keep_the_selected_handle_across_a_pause_and_reopen(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[2] OF FILE selected:INTEGER
ROUTINE pick_stream:INTEGER
BEGIN
  PAUSE
  RETURN selected
END pick_stream
ROUTINE end_code:INTEGER
BEGIN
  selected=2
  PAUSE
  RETURN 124
END end_code
BEGIN
  selected=1
  SET_FILE_ATR(streams[pick_stream()],ATR_EOL,end_code())
  OPEN FILE streams[1]('WO','text')
  WRITE streams[1]('A',CR)
  CLOSE FILE streams[1]
  SET_FILE_ATR(streams[2],ATR_UF)
  SET_FILE_ATR(streams[2],ATR_REVERSE)
  OPEN FILE streams[2]('WO','binary')
  WRITE streams[2](258::2)
  CLOSE FILE streams[2]
  OPEN FILE streams[1]('A','text')
  WRITE streams[1]('B',CR)
  CLOSE FILE streams[1]
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files'],{'text':{'hex':'417c427c'},'binary':{'hex':'0102'}})

    def test_file_seek_and_availability_keep_captured_outputs_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE statuses:ARRAY[2] OF INTEGER
    inner,remaining,s,unused:INTEGER accepted:BOOLEAN
ROUTINE target_pos:INTEGER
BEGIN
  PAUSE
  RETURN 2
END target_pos
ROUTINE status_cell:INTEGER
BEGIN
  SET_FILE_POS(stream,5,inner)
  PAUSE
  RETURN 2
END status_cell
BEGIN
  statuses[1]=77
  OPEN FILE stream('UD','out')
  SET_FILE_POS(stream,target_pos(),statuses[status_cell()])
  BYTES_AHEAD(stream,remaining,s)
  accepted=(statuses[1]=77) AND (statuses[2]=0) AND (inner=0) AND (s=0) AND (remaining=4)
  WRITE stream('xy')
  SET_FILE_POS(stream,7,s)
  accepted=accepted AND (s=2) AND (GET_FILE_POS(stream)=4)
  SET_FILE_POS(stream,-1,s)
  accepted=accepted AND (s=0) AND (BYTES_LEFT(stream)=0)
  CLR_IO_STAT(stream)
  IF accepted AND (IO_STATUS(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'out':'ABCDEF'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files']['out']['hex'],'414278794546')

    def test_file_availability_validates_output_overlap_after_selector_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE cells:ARRAY[1] OF INTEGER
ROUTINE same_cell:INTEGER
BEGIN
  PAUSE
  RETURN 1
END same_cell
BEGIN
  cells[1]=77
  OPEN FILE stream('RO','out')
  BYTES_AHEAD(stream,cells[1],cells[same_cell()])
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'out':'ABC'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')

        main=main.replace("WRITE('waiting')", "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2]")
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'out':'ABC'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('references must not overlap',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['CELLS'],[77])

    def test_file_attribute_change_can_pause_before_rejecting_an_open_handle(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE entered:INTEGER
ROUTINE ending:INTEGER
BEGIN
  PAUSE
  RETURN 124
END ending
BEGIN
  entered=0
  OPEN FILE stream('WO','out')
  SET_FILE_ATR(stream,ATR_EOL,ending())
  entered=1
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('attributes must be set before OPEN',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)

    def test_borrowed_file_plane_survives_pause_and_forwarding_into_a_pinned_module(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2,2,3] OF FILE selected,unused:INTEGER
ROUTINE relay(plane:ARRAY[*,*] OF FILE; amount:INTEGER) FROM LIB
ROUTINE choose_plane:INTEGER
BEGIN
  PAUSE
  RETURN selected
END choose_plane
ROUTINE next_amount:INTEGER
BEGIN
  selected=2
  PAUSE
  RETURN 17
END next_amount
BEGIN
  selected=1
  relay(bank[choose_plane()],next_amount())
  IF (NOT UNINIT(bank[1,2,3])) OR (NOT UNINIT(bank[2,2,3])) THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE emit(stream:FILE; amount:INTEGER)
BEGIN
  IF UNINIT(stream) THEN
    OPEN FILE stream('WO','out')
    PAUSE
    IF NOT UNINIT(stream) THEN
      WRITE stream(amount)
      CLOSE FILE stream
    ENDIF
  ENDIF
END emit
ROUTINE write_row(row:ARRAY OF FILE; amount:INTEGER)
BEGIN
  IF ARRAY_LEN(row)=3 THEN
    emit(row[3],amount)
  ENDIF
END write_row
ROUTINE relay(plane:ARRAY[*,*] OF FILE; amount:INTEGER)
BEGIN
  IF (ARRAY_LEN(plane)=2) AND (ARRAY_LEN(plane,2)=3) THEN
    write_row(plane[2],amount)
  ENDIF
END relay
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files']['out']['hex'],'203137')
        bank=result['programs']['CHILD']['values']['BANK']
        self.assertEqual(bank[0][1][2]['file'],'out')
        self.assertIsNone(bank[1][1][2]['file'])
        self.assertFalse(bank[0][1][2]['open'])

    def test_whole_file_bank_retains_named_row_identity_through_forwarding(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=ARRAY[2] OF FILE bank_t=ARRAY[2] OF row_t
VAR streams:bank_t
ROUTINE work(row:row_t)
BEGIN
  OPEN FILE row[1]('WO','out')
  PAUSE
  WRITE row[1]('named row')
  CLOSE FILE row[1]
END work
ROUTINE forward(whole:bank_t)
BEGIN
  work(whole[2])
END forward
BEGIN
  forward(streams)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files']['out']['hex'],b'named row'.hex())
        streams=result['programs']['CHILD']['values']['STREAMS']
        self.assertIsNone(streams[0][0]['file'])
        self.assertEqual(streams[1][0]['file'],'out')

    def test_predefined_file_reference_keeps_its_alias_through_a_linked_function(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR length_now,unused:INTEGER
ROUTINE send(stream:FILE):INTEGER FROM LIB
BEGIN
  length_now=send(OUTPUT)
  IF UNINIT(OUTPUT) AND (length_now=3) THEN
    WRITE(length_now)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE emit(stream:FILE)
BEGIN
  WRITE stream(42)
END emit
ROUTINE send(stream:FILE):INTEGER
VAR pos:INTEGER
BEGIN
  emit(stream)
  PAUSE
  pos=GET_FILE_POS(stream)
  CLOSE FILE stream
  RETURN pos
END send
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)],files={},
                                   predefined_files={'OUTPUT':{'name':'out','mode':'WO'}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'predefined_files','address':'OUTPUT'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files']['out']['hex'],'203432')
        self.assertEqual(result['text_output'],' 3')

    def test_borrowed_file_formal_checks_concrete_shape_after_later_operand_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  WRITE('waiting')
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[3] OF FILE entered:INTEGER
ROUTINE later:INTEGER
BEGIN
  PAUSE
  RETURN 17
END later
ROUTINE fixed(row:ARRAY[2] OF FILE; amount:INTEGER)
BEGIN
  entered=1
  OPEN FILE row[1]('WO','out')
  WRITE row[1](amount)
  CLOSE FILE row[1]
  PAUSE
END fixed
ROUTINE forward(generic:ARRAY OF FILE)
BEGIN
  fixed(generic,later())
END forward
BEGIN
  entered=0
  forward(streams)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['text_output'],'waiting')

        main=main.replace("WRITE('waiting')", "CONT_TASK('CHILD',s) WAIT FOR PAUSE PROGRAM[2]")
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('Parameter binding type mismatch',result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['ENTERED'],0)
        self.assertEqual(result['context']['files'],{})

    def test_file_prefix_length_keeps_its_shape_across_a_pausing_axis(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[2,3,4] OF FILE count_now,unused:INTEGER
ROUTINE pick_plane:INTEGER
BEGIN
  PAUSE
  RETURN 1
END pick_plane
ROUTINE pick_axis:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick_axis
BEGIN
  count_now=ARRAY_LEN(streams[pick_plane()],pick_axis())
  IF UNINIT(streams[1,1,1]) AND (count_now=4) THEN
    WRITE(count_now)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 4')
        self.assertNotIn('files',result['context'])

    def test_binary_file_read_retains_original_destination_through_format_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE cells:ARRAY[2] OF INTEGER selected,last,unused:INTEGER
ROUTINE pick_cell:INTEGER
BEGIN
  PAUSE
  RETURN selected
END pick_cell
ROUTINE byte_width:INTEGER
BEGIN
  selected=2
  PAUSE
  RETURN 1
END byte_width
BEGIN
  selected=1
  cells[2]=77
  OPEN FILE stream('RB','in')
  READ stream(cells[pick_cell()]::byte_width(),last::2)
  IF (NOT UNINIT(cells[1])) AND (cells[2]=77) AND (GET_FILE_POS(stream)=3) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':{'hex':'070901'}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'in'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['CELLS'],[7,77])
        self.assertEqual(values['LAST'],265)
        self.assertEqual(result['context']['files'],{'in':{'hex':'070901'}})

    def test_file_read_keeps_bounded_nested_destinations_across_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        template = """PROGRAM CHILD
TYPE row_t=STRUCTURE numbers:ARRAY[2] OF INTEGER ENDSTRUCTURE
VAR rows:ARRAY[2] OF row_t flat:ARRAY[2] OF INTEGER stream:FILE
    cursor:REAL supplied,first,last,selected,unused,visits:INTEGER
    wrote_first,wrote_second:BOOLEAN
ROUTINE row_number:INTEGER VAR captured:INTEGER BEGIN
  captured=TRUNC(cursor)
  visits=visits+1
  PAUSE
  RETURN captured
END row_number
ROUTINE column_number:INTEGER BEGIN
  cursor=2.75
  rows[1].numbers[1]=55
  visits=visits+1
  PAUSE
  RETURN 2
END column_number
ROUTINE byte_width:INTEGER BEGIN
  cursor=1.75
  rows[2].numbers[1]=66
  visits=visits+1
  PAUSE
  RETURN 1
END byte_width
BEGIN
  cursor=(supplied AND 255)/256.0+{offset}
  visits=0
  {first_cell}=77
  {second_cell}=77
  OPEN FILE stream('{write_mode}','input')
  WRITE stream({payload})
  CLOSE FILE stream
  OPEN FILE stream('{mode}','input')
  READ stream({fields})
  wrote_first=({first_cell}=7) AND ({second_cell}=77)
  wrote_second=({first_cell}=77) AND ({second_cell}=7)
  IF wrote_first AND NOT wrote_second THEN
    selected=1
  ELSE
    IF wrote_second AND NOT wrote_first THEN selected=2 ELSE selected=unused ENDIF
  ENDIF
  IF visits<>{pauses} THEN selected=unused ENDIF
  {check_position}
  CLOSE FILE stream
END CHILD"""
        capture = ('RB', 'first::1,rows[row_number()].numbers[column_number()]::byte_width(),last::2',
                   'rows[1].numbers[2]', 'rows[2].numbers[2]', 3)
        flat = ('RB', 'first::1,flat[row_number()]::byte_width(),last::2', 'flat[1]', 'flat[2]', 2)
        text = ('RO', 'first,rows[TRUNC(cursor)].numbers[column_number()],last',
                'rows[1].numbers[2]', 'rows[2].numbers[2]', 1)

        def run(case, supplied, offset='1.5'):
            mode, fields, first_cell, second_cell, pauses = case
            handoffs = "\n  ".join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            binary = mode == 'RB'
            check_position = 'IF GET_FILE_POS(stream)<>4 THEN selected=unused ENDIF' if binary else ''
            child = template.format(mode=mode, fields=fields, first_cell=first_cell, second_cell=second_cell,
                                    offset=offset, pauses=pauses, check_position=check_position,
                                    write_mode='WB' if binary else 'WO',
                                    payload='9::1,7::1,265::2' if binary else "'9 7 265',CR")
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            return self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', child)],
                                variables=variables, files={})

        for shape, case in (('binary-record', capture), ('binary-array', flat), ('text-record', text)):
            for supplied, selected in ((64, 1), (192, 2)):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(case, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['FIRST'], values['LAST'], values['SELECTED'], values['VISITS']),
                                     (9, 265, selected, case[-1]))
                    if shape == 'binary-array':
                        cell = values['FLAT'][selected-1]
                    else:
                        cell = values['ROWS'][selected-1]['NUMBERS'][1]
                        self.assertEqual(values['ROWS'][0]['NUMBERS'][0], 55)
                    self.assertEqual(cell, 7)
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * case[-1])

        for supplied, status in ((64, 'failed'), (192, 'completed')):
            report, result = run(capture, supplied, offset='0.5')
            self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], status, result['error'])
            if status == 'failed':
                self.assertIn('Array index 0', result['error']['message'])
            else:
                self.assertEqual(result['programs']['CHILD']['values']['SELECTED'], 1)

    def test_default_text_file_read_captures_record_and_selects_saved_cursor(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
%CRTDEVICE
TYPE record_t=STRUCTURE amount:INTEGER tag:STRING[4] ENDSTRUCTURE
VAR row:record_t last,unused:INTEGER
ROUTINE field_width:INTEGER
BEGIN
  PAUSE
  RETURN 2
END field_width
BEGIN
  READ(row,CR,last::field_width())
  IF (NOT UNINIT(row.amount)) AND (NOT UNINIT(row.tag)) AND (GET_FILE_POS(INPUT)=8) THEN
    CLOSE FILE INPUT
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':'7 tag|42'},
                                   predefined_files={'INPUT':{'name':'in','mode':'RO','attributes':{'eol':124}}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['ROW'],{'AMOUNT':7,'TAG':' tag'})
        self.assertEqual(values['LAST'],42)
        self.assertEqual(result['context']['files'],{'in':{'hex':b'7 tag|42'.hex()}})

    def test_short_binary_read_batch_does_not_publish_the_first_destination(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE first,last,entered:INTEGER
ROUTINE word_width:INTEGER
BEGIN
  PAUSE
  RETURN 2
END word_width
BEGIN
  entered=0
  first=77
  last=88
  OPEN FILE stream('RB','in')
  READ stream(first::1,last::word_width())
  entered=1
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':{'hex':'07'}})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('End of memory file',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['LAST'],values['ENTERED']),(77,88,0))
        self.assertEqual(values['STREAM']['position'],0)

    def test_saved_file_value_does_not_prove_a_branch_after_read(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE value,chosen,other:INTEGER
BEGIN
  OPEN FILE stream('RB','in')
  READ stream(value::1)
  IF value=7 THEN
    WRITE(chosen)
  ELSE
    WRITE(other)
  ENDIF
  PAUSE
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],files={'in':{'hex':'07'}},replay=False)
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assert_inputs(report,[('variable','CHILD','CHOSEN','conditional'),
                                   ('variable','CHILD','OTHER','conditional')])

    def test_read_of_malformed_written_file_keeps_the_pause_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE value,s,entered:INTEGER
BEGIN
  entered=0
  value=77
  OPEN FILE stream('RW','out')
  WRITE stream('bad')
  SET_FILE_POS(stream,0,s)
  READ stream(value)
  entered=1
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'out':'007'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('invalid INTEGER',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['VALUE'],values['ENTERED']),(77,0))
        self.assertEqual(result['context']['files'],{'out':{'hex':b'bad'.hex()}})

    def test_text_file_round_trip_keeps_written_value_across_pausing_formats(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE value,s,unused:INTEGER
ROUTINE field_width(width:INTEGER):INTEGER
BEGIN
  PAUSE
  RETURN width
END field_width
BEGIN
  SET_FILE_ATR(stream,ATR_EOL,124)
  OPEN FILE stream('RW','out')
  WRITE stream(17::field_width(2),CR)
  SET_FILE_POS(stream,0,s)
  READ stream(value::field_width(3),CR)
  IF (value=17) AND (s=0) AND (GET_FILE_POS(stream)=4) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertNotIn({'service':'files','address':'out'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['VALUE'],17)
        self.assertEqual(result['context']['files'],{'out':{'hex':b' 17|'.hex()}})

    def test_binary_file_round_trip_follows_truncate_reopen_and_append(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR original,appender:FILE first,last,s,unused:INTEGER
BEGIN
  SET_FILE_ATR(original,ATR_REVERSE)
  OPEN FILE original('WB','out')
  WRITE original(258::2)
  CLOSE FILE original
  SET_FILE_ATR(appender,ATR_REVERSE)
  OPEN FILE appender('APB','out')
  WRITE appender(-3::2)
  PAUSE
  SET_FILE_POS(appender,0,s)
  READ appender(first::2,last::2)
  IF (first=258) AND (last=-3) AND (BYTES_LEFT(appender)=0) THEN
    CLOSE FILE appender
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'out':'obsolete'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertNotIn({'service':'files','address':'out'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['LAST']),(258,-3))
        self.assertEqual(result['context']['files'],{'out':{'hex':'0102fffd'}})

    def test_editable_binary_file_fields_keep_lengths_and_known_neighbors_across_pause(self):
        main = """PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR stream:FILE first,last,pos,s,unused:INTEGER
    code,read_code:BYTE small,read_small:SHORT flag,read_flag:BOOLEAN
    number,read_number:REAL tag,read_tag:STRING[8]
BEGIN
  OPEN FILE stream('RWB','out')
  WRITE stream(77,code,small,flag,number::8,tag::4,41)
  pos=GET_FILE_POS(stream)
  PAUSE
  SET_FILE_POS(stream,0,s)
  READ stream(first,read_code,read_small,read_flag,read_number::8,read_tag::4,last)
  IF (first=77) AND (last=41) AND (pos=24) AND (GET_FILE_POS(stream)=24) AND (NOT UNINIT(read_small)) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        variables = [dict(program='CHILD', path=path, type=schema, value=value)
                     for path, schema, value in (
                         ('CODE', 'BYTE', 201), ('SMALL', 'SHORT', -2), ('FLAG', 'BOOLEAN', True),
                         ('NUMBER', 'REAL', 1.5), ('TAG', ['STRING', 8], 'XY'),
                     )]
        report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={}, variables=variables)
        self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                    for path in ('CODE', 'SMALL', 'FLAG', 'NUMBER', 'TAG')])
        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'], values['LAST'], values['POS']), (77, 41, 24))
        self.assertEqual((values['READ_CODE'], values['READ_SMALL'], values['READ_FLAG'],
                          values['READ_NUMBER'], values['READ_TAG']), (201, -2, True, 1.5, 'XY\0\0'))
        self.assertEqual(result['context']['files'],
                         {'out': {'hex': '4d000000c9feff01000000000000f83f5859000029000000'}})

    def test_editable_binary_file_array_is_captured_before_pausing_format(self):
        main = """PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR stream:FILE samples,received:ARRAY[3] OF INTEGER supplied,pos,unused:INTEGER
ROUTINE field_width:INTEGER
BEGIN
  PAUSE
  samples[1]=99 samples[2]=100
  RETURN 4
END field_width
BEGIN
  samples[1]=11 samples[2]=supplied samples[3]=41
  OPEN FILE stream('WB','out')
  WRITE stream(samples::field_width())
  CLOSE FILE stream
  OPEN FILE stream('RB','out')
  READ stream(received)
  pos=GET_FILE_POS(stream)
  IF (received[1]=11) AND (received[3]=41) AND (NOT UNINIT(received[2])) AND (pos=12) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=21)]
        report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={}, variables=variables)
        self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['CHILD']['values']
        self.assertEqual((values['SAMPLES'], values['RECEIVED'], values['POS']), ([99, 100, 41], [11, 21, 41], 12))
        self.assertEqual(result['context']['files'], {'out': {'hex': '0b0000001500000029000000'}})

    def test_partial_overwrite_preserves_saved_bytes_without_folding_the_value(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE value,s,chosen,other:INTEGER
BEGIN
  OPEN FILE stream('RW','out')
  WRITE stream('09')
  SET_FILE_POS(stream,0,s)
  READ stream(value::4)
  IF value=934 THEN
    WRITE(chosen)
  ELSE
    WRITE(other)
  ENDIF
  CLOSE FILE stream
  PAUSE
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],files={'out':'1234'},replay=False)
        self.assert_inputs(report,[('variable','CHILD','CHOSEN','conditional'),
                                   ('variable','CHILD','OTHER','conditional')])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertIn({'service':'files','address':'out'},report['context_requirements'])

    def test_path_range_file_read_uses_live_bounds_then_keeps_captured_fields(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR routes:ARRAY[2] OF PATH NODEDATA=node_t PATHHEADER=header_t
    stream:FILE seed:node_t bank,tail,s,unused:INTEGER valid:BOOLEAN
ROUTINE first_bound:INTEGER
BEGIN
  bank=2
  APPEND_NODE(routes[1],seed,s)
  PAUSE
  RETURN 2
END first_bound
ROUTINE field_width:INTEGER
BEGIN
  DELETE_NODE(routes[1],2,s)
  PAUSE
  RETURN 3
END field_width
BEGIN
  bank=1
  routes[1].total=4
  routes[2].total=88
  seed.amount=7
  APPEND_NODE(routes[1],seed,s)
  OPEN FILE stream('RW','out')
  WRITE stream(' 19 17 14',CR,'23')
  SET_FILE_POS(stream,0,s)
  READ stream(routes[bank,first_bound()..0]::field_width(),CR,tail)
  valid=(routes[1,1].amount=17) AND (routes[1].total=14) AND (routes[2].total=88)
  IF valid AND (tail=23) AND (BYTES_LEFT(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation',
                                      'task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['ROUTES'],[
            {'data':{'TOTAL':14},'nodes':[{'AMOUNT':17}]},
            {'data':{'TOTAL':88},'nodes':[]},
        ])
        self.assertEqual(values['TAIL'],23)

    def test_file_read_keeps_selected_path_across_range_and_format_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        template = """PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR routes:ARRAY[2] OF PATH NODEDATA=node_t PATHHEADER=header_t
    stream:FILE seed:node_t supplied,choice,tail,selected,visits,status,unused:INTEGER
ROUTINE row_number:INTEGER VAR captured:INTEGER BEGIN
  captured=choice
  visits=visits+1
  PAUSE
  RETURN captured
END row_number
ROUTINE first_bound:INTEGER BEGIN
  choice=2
  {grow}
  visits=visits+1
  PAUSE
  RETURN {first}
END first_bound
ROUTINE field_width:INTEGER BEGIN
  {shrink}
  visits=visits+1
  PAUSE
  RETURN 4
END field_width
BEGIN
  visits=0
  choice=(supplied AND 1)+1
  routes[1].total=70
  routes[2].total=80
  seed.amount=7
  APPEND_NODE(routes[1],seed,status)
  seed.amount=8
  APPEND_NODE(routes[2],seed,status)
  OPEN FILE stream('RWB','out')
  WRITE stream({payload})
  SET_FILE_POS(stream,0,status)
  READ stream(routes[{selector}]::field_width(),tail)
  IF (routes[1].total=14) AND (routes[2].total=80) THEN
    selected=1
  ELSE
    IF (routes[1].total=70) AND (routes[2].total=14) THEN selected=2 ELSE selected=unused ENDIF
  ENDIF
  IF (tail<>23) OR (BYTES_LEFT(stream)<>0) OR (visits<>{pauses}) THEN selected=unused ENDIF
  CLOSE FILE stream
END CHILD"""

        def run(shape, supplied, *, grow_first=True):
            header = shape == 'header'
            captured = shape == 'captured-range'
            pauses = 3 if captured else 2
            handoffs = "\n  ".join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            first = 'APPEND_NODE(routes[1],seed,status)' if grow_first else ''
            grow = first + ' APPEND_NODE(routes[2],seed,status)' if not header else ''
            first = 'DELETE_NODE(routes[1],2,status)' if grow_first else ''
            shrink = first + ' DELETE_NODE(routes[2],2,status)' if not header else ''
            selector = 'row_number()' if captured else 'choice'
            selector += ',first_bound()' if header else ',first_bound()..0'
            child = template.format(grow=grow, shrink=shrink, first=0 if header else 2, selector=selector,
                                    pauses=pauses, payload='14,23' if header else '19,17,14,23')
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            return self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', child)],
                                variables=values, files={})

        for shape in ('captured-range', 'live-range', 'header'):
            for supplied in (0, 1):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(shape, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['CHOICE'], values['SELECTED'], values['TAIL']), (2, supplied + 1, 23))
                    amounts = [7, 8]
                    if shape != 'header':
                        amounts[supplied] = 17
                    self.assertEqual([path['nodes'] for path in values['ROUTES']],
                                     [[{'AMOUNT': amount}] for amount in amounts])
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * values['VISITS'])

        for supplied, expected_status in ((0, 'failed'), (1, 'completed')):
            report, result = run('live-range', supplied, grow_first=False)
            self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], expected_status, result['error'])
            if supplied == 1:
                self.assertEqual(result['programs']['CHILD']['values']['SELECTED'], 2)
            else:
                self.assertEqual(result['programs']['CHILD']['values']['STREAM']['position'], 0)

    def test_path_read_keeps_bounded_ends_in_source_order(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        template = """PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR route:PATH NODEDATA=node_t PATHHEADER=header_t
    seed:node_t stream:FILE
    supplied,choice,tail,selected,unused,status,visits,cursor:INTEGER
ROUTINE start_bound:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  visits=visits+1
  PAUSE
  RETURN saved
END start_bound
ROUTINE end_bound:INTEGER BEGIN
  APPEND_NODE(route,seed,status)
  visits=visits+1
  PAUSE
  RETURN 0
END end_bound
ROUTINE width_value:INTEGER BEGIN
  {edit}
  choice=99
  visits=visits+1
  PAUSE
  RETURN 4
END width_value
BEGIN
  visits=0
  choice=(supplied AND 1)+{offset}
  route.total=70
  seed.amount=7
  APPEND_NODE(route,seed,status)
  {second}
  OPEN FILE stream('RWB','out')
  WRITE stream(19,17,14,23)
  SET_FILE_POS(stream,0,status)
  READ stream(route[{index}]::width_value(),tail)
  cursor=GET_FILE_POS(stream)
  {check}
  IF visits<>{pauses} THEN selected=unused ENDIF
  CLOSE FILE stream
END CHILD"""
        captured_check = """IF (route.total=17) AND (route[1].amount=19) AND (tail=14) AND (cursor=12) THEN
    selected=1
  ELSE
    IF (route.total=14) AND (route[1].amount=17) AND (tail=23) AND (cursor=16) THEN
      selected=2
    ELSE
      selected=unused
    ENDIF
  ENDIF"""
        ending_check = """IF (route.total<>19) OR (route[1].amount<>17) THEN selected=unused ENDIF
  IF (route[2].amount=7) AND (tail=14) AND (cursor=12) THEN
    selected=1
  ELSE
    IF (route[2].amount=14) AND (tail=23) AND (cursor=16) THEN selected=2 ELSE selected=unused ENDIF
  ENDIF"""
        correlated_check = """IF (route.total<>70) OR (tail<>14) OR (cursor<>12) THEN selected=unused ENDIF
  IF (route[1].amount=19) AND (route[2].amount=17) THEN
    selected=1
  ELSE
    IF (route[1].amount=17) AND (route[2].amount=19) THEN selected=2 ELSE selected=unused ENDIF
  ENDIF"""
        header_check = """IF (tail<>17) OR (cursor<>8) THEN selected=unused ENDIF
  IF (route.total=19) AND (route[1].amount=7) THEN
    selected=1
  ELSE
    IF (route.total=70) AND (route[1].amount=19) THEN selected=2 ELSE selected=unused ENDIF
  ENDIF"""
        cases = {
            'captured': ('start_bound()..end_bound()', '', 'DELETE_NODE(route,2,status)', captured_check, 3, 1),
            'ending': ('0..start_bound()', 'APPEND_NODE(route,seed,status)', '', ending_check, 2, 1),
            'correlated': ('choice..3-choice', 'APPEND_NODE(route,seed,status)', '', correlated_check, 1, 1),
            'header': ('choice', '', '', header_check, 1, 0),
        }

        def run(shape, supplied, *, offset=None):
            index, second, edit, check, pauses, default = cases[shape]
            handoffs = "\n  ".join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            child = template.format(index=index, second=second, edit=edit, check=check, pauses=pauses,
                                    offset=default if offset is None else offset)
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            return self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', child)],
                                variables=values, files={})

        for shape, (_, _, _, _, pauses, _) in cases.items():
            for supplied in (0, 1):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(shape, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['SELECTED'], values['VISITS'], values['CHOICE']), (supplied + 1, pauses, 99))
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for supplied, expected in ((0, 'completed'), (1, 'failed')):
            report, result = run('captured', supplied, offset=2)
            self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], expected, result['error'])
            values = result['programs']['CHILD']['values']
            if expected == 'failed':
                self.assertEqual(values['STREAM']['position'], 0)
                self.assertEqual(values['VISITS'], 2)
            else:
                self.assertEqual(values['SELECTED'], 2)

    def test_path_bank_binary_file_read_keeps_selected_row_and_dynamic_header(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR routes:ARRAY[2,2] OF PATH NODEDATA=node_t PATHHEADER=header_t
    stream:FILE s,which,unused:INTEGER valid:BOOLEAN
ROUTINE row_index:INTEGER
BEGIN
  PAUSE
  RETURN 2
END row_index
BEGIN
  which=0
  routes[1,1].total=99
  APPEND_NODE(routes[2,2],s)
  OPEN FILE stream('RWB','out')
  WRITE stream(11,12,13,14)
  SET_FILE_POS(stream,0,s)
  READ stream(routes[row_index()],routes[2,1,which])
  valid=(routes[1,1].total=99) AND (routes[2,1].total=14) AND (routes[2,2].total=12)
  IF valid AND (routes[2,2,1].amount=13) AND (GET_FILE_POS(stream)=16) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        second=result['programs']['CHILD']['values']['ROUTES'][1]
        self.assertEqual(second,[{'data':{'TOTAL':14},'nodes':[]},
                                 {'data':{'TOTAL':12},'nodes':[{'AMOUNT':13}]}])

    def test_path_range_file_read_tracks_vector_and_joint_fields(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE axes:JOINTPOS3 ENDSTRUCTURE
     header_t=STRUCTURE offset:VECTOR ENDSTRUCTURE
VAR route:PATH NODEDATA=node_t PATHHEADER=header_t stream:FILE s,unused:INTEGER
ROUTINE bound:INTEGER
BEGIN
  PAUSE
  RETURN 1
END bound
BEGIN
  APPEND_NODE(route,s)
  OPEN FILE stream('RW','data')
  WRITE stream('1.25 2.5 3.75 4.5 5.25 6.75')
  SET_FILE_POS(stream,0,s)
  READ stream(route[bound()..0])
  IF (route[1].axes[2]=2.5) AND (route.offset.Z=6.75) AND (BYTES_LEFT(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']['ROUTE']
        self.assertEqual(values['nodes'],[{'AXES':{'axes':[1.25,2.5,3.75]}}])
        self.assertEqual(values['data'],{'OFFSET':{'X':4.5,'Y':5.25,'Z':6.75}})

    def test_binary_file_read_keeps_vector_row_and_banked_joint_axis_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR vectors:ARRAY[2,2] OF VECTOR joints:ARRAY[2] OF JOINTPOS3
    stream:FILE s,unused:INTEGER
ROUTINE axis:INTEGER
BEGIN
  PAUSE
  RETURN 2
END axis
BEGIN
  OPEN FILE stream('RWB','data')
  WRITE stream(1.25,2.5,3.75,4.5,5.25,6.75,7.5)
  SET_FILE_POS(stream,0,s)
  READ stream(vectors[2],joints[1,axis()])
  IF (vectors[2,2].Y=5.25) AND (joints[1,2]=7.5) AND (GET_FILE_POS(stream)=28) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['VECTORS'][1],[{'X':1.25,'Y':2.5,'Z':3.75},{'X':4.5,'Y':5.25,'Z':6.75}])
        missing={'uninitialized':True}
        self.assertEqual(values['JOINTS'][0]['axes'],[missing,7.5,missing])

    def test_malformed_vector_file_read_keeps_batch_and_cursor_unpublished(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR v:VECTOR stream:FILE n:INTEGER
BEGIN
  n=77
  v=VEC(4.0,5.0,6.0)
  OPEN FILE stream('RO','data')
  READ stream(n,v)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'data':'9 1.25 2.5 bad'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('invalid REAL',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['N'],values['V'],values['STREAM']['position']),
                         (77,{'X':4.0,'Y':5.0,'Z':6.0},0))

    def test_path_range_file_read_validates_position_and_extended_pose_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE pose:XYZWPREXT ENDSTRUCTURE
     header_t=STRUCTURE frame:POSITION ENDSTRUCTURE
VAR route:PATH NODEDATA=node_t PATHHEADER=header_t stream:FILE s,unused:INTEGER valid:BOOLEAN
ROUTINE bound:INTEGER
BEGIN
  PAUSE
  RETURN 1
END bound
BEGIN
  APPEND_NODE(route,s)
  OPEN FILE stream('RW','data')
  WRITE stream('1 2 3 4 5 6 -8 0 7 T F T F 11 12 13',CR)
  WRITE stream('1.0000001 0 0 0 1 0 0 0 1 14 15 16 1 2 3 F T F T')
  SET_FILE_POS(stream,0,s)
  READ stream(route[bound()..0])
  valid=(route[1].pose.ext3=13.0) AND (route[1].pose.config_data.cfg_turn_no1=-8)
  IF valid AND (route.frame.NORMAL.X=1.0) AND (route.frame.location.Z=16.0) AND (BYTES_LEFT(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        route=result['programs']['CHILD']['values']['ROUTE']
        self.assertEqual(route['nodes'][0]['POSE']['EXT3'],13.0)
        frame=route['data']['FRAME']
        self.assertEqual(frame['NORMAL'],{'X':1.0,'Y':0.0,'Z':0.0})
        self.assertEqual(frame['LOCATION'],{'X':14.0,'Y':15.0,'Z':16.0})

    def test_binary_file_read_checks_captured_config_field_after_format_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR poses:ARRAY[2] OF XYZWPR stream:FILE slot,first,last,s,unused:INTEGER valid:BOOLEAN
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN slot
END pick
ROUTINE width:INTEGER
BEGIN
  slot=1
  PAUSE
  RETURN 1
END width
BEGIN
  slot=2
  poses[1].config_data.cfg_turn_no2=4
  OPEN FILE stream('RWB','data')
  WRITE stream(24::2,-8::1,31::2)
  SET_FILE_POS(stream,0,s)
  READ stream(first::2,poses[pick()].config_data.cfg_turn_no2::width(),last::2)
  valid=(first=24) AND (last=31) AND (poses[2].config_data.cfg_turn_no2=-8)
  IF valid AND (poses[1].config_data.cfg_turn_no2=4) AND (GET_FILE_POS(stream)=5) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        poses=result['programs']['CHILD']['values']['POSES']
        self.assertEqual([pose['CONFIG_DATA']['CFG_TURN_NO2'] for pose in poses],[4,-8])

    def test_binary_file_read_keeps_position_cohorts_separate_in_selected_row(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2,2] OF POSITION stream:FILE valid:BOOLEAN s,tail,unused:INTEGER
ROUTINE row:INTEGER
BEGIN
  PAUSE
  RETURN 2
END row
BEGIN
  bank[1,1].location.X=99.0
  OPEN FILE stream('RWB','data')
  WRITE stream(1.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0,11.0,12.0,13.0,0,1,2,TRUE,FALSE,TRUE,FALSE)
  WRITE stream(0.0,1.0,0.0,-1.0,0.0,0.0,0.0,0.0,1.0,21.0,22.0,23.0,-8,0,7,FALSE,TRUE,FALSE,TRUE)
  WRITE stream(55::2)
  SET_FILE_POS(stream,0,s)
  READ stream(bank[row()],tail::2)
  valid=(bank[2,1].NORMAL.X=1.0) AND (bank[2,2].NORMAL.Y=1.0) AND (bank[2,2].ORIENT.X=-1.0)
  IF valid AND (bank[1,1].location.X=99.0) AND (tail=55) AND (BYTES_LEFT(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        first,second=result['programs']['CHILD']['values']['BANK'][1]
        self.assertEqual((first['LOCATION']['X'],second['LOCATION']['X']),(11.0,21.0))
        self.assertEqual((first['CONFIG_DATA']['CFG_TURN_NO1'],second['CONFIG_DATA']['CFG_TURN_NO1']),(0,-8))

    def test_invalid_file_config_turn_keeps_prior_destination_and_cursor(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR pose:XYZWPR stream:FILE first:INTEGER
BEGIN
  first=77
  pose.config_data.cfg_turn_no1=2
  OPEN FILE stream('RO','data')
  READ stream(first,pose.config_data.cfg_turn_no1)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'data':'9 8'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('CONFIG turn numbers',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['POSE']['CONFIG_DATA']['CFG_TURN_NO1'],
                          values['STREAM']['position']),(77,2,0))

    def test_invalid_file_position_cohort_keeps_prior_destination_and_cursor(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR pose:POSITION stream:FILE first:INTEGER
BEGIN
  first=77
  pose.location.X=4.0
  OPEN FILE stream('RO','data')
  READ stream(first,pose)
  PAUSE
END CHILD
"""
        bad_pose='9 1 0 0 0 1 0 0 0 -1 13 14 15 0 0 0 F F F F'
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'data':bad_pose})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('right-handed orientation',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['POSE']['LOCATION']['X'],values['STREAM']['position']),
                         (77,4.0,0))

    def test_idle_file_cancel_retains_selected_descriptor_through_pinned_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR streams:ARRAY[2] OF FILE n,s,unused:INTEGER
ROUTINE stop_stream(bank:ARRAY[2] OF FILE) FROM LIB
BEGIN
  OPEN FILE streams[2]('RW','data')
  WRITE streams[2]('17 24')
  SET_FILE_POS(streams[2],3,s)
  stop_stream(streams)
  READ streams[2](n)
  IF (n=24) AND (GET_FILE_POS(streams[2])=5) AND (IO_STATUS(streams[2])=0) THEN
    CLOSE FILE streams[2]
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE chosen:INTEGER
BEGIN
  PAUSE
  RETURN 2
END chosen
ROUTINE stop_stream(bank:ARRAY[2] OF FILE)
BEGIN
  CANCEL FILE bank[chosen()]
END stop_stream
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['N'],24)

    def test_idle_default_input_cancel_can_reach_pause_and_resume(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
%CRTDEVICE
VAR n,unused:INTEGER
BEGIN
  CANCEL FILE
  PAUSE
  READ(n)
  IF (IO_STATUS(INPUT)=0) AND (GET_FILE_POS(INPUT)=2) THEN
    CLOSE FILE INPUT
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'data':'17'},
                                   predefined_files={'INPUT':{'name':'data','mode':'RO'}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'predefined_files','address':'INPUT'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['N'],17)

    def test_closed_file_cancel_keeps_following_pause_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE
BEGIN
  CANCEL FILE stream
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('FILE is not open',result['error']['message'])

    def test_incomplete_path_file_read_keeps_batch_unpublished(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR route:PATH NODEDATA=node_t PATHHEADER=header_t
    stream:FILE seed:node_t s,entered:INTEGER
BEGIN
  entered=0
  route.total=4
  seed.amount=7
  APPEND_NODE(route,seed,s)
  OPEN FILE stream('RB','in')
  READ stream(route)
  entered=1
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':{'hex':'09000000'}})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('End of memory file',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['ROUTE'],{'data':{'TOTAL':4},'nodes':[{'AMOUNT':7}]})
        self.assertEqual(values['ENTERED'],0)

    def test_default_file_read_initializes_whole_path_from_saved_text(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
%CRTDEVICE
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
VAR route:PATH NODEDATA=node_t PATHHEADER=header_t s,total,amount,unused:INTEGER
BEGIN
  APPEND_NODE(route,s)
  READ(route)
  PAUSE
  total=route.total
  amount=route[1].amount
  IF GET_FILE_POS(INPUT)=5 THEN
    CLOSE FILE INPUT
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':'17 29'},
                                   predefined_files={'INPUT':{'name':'in','mode':'RO'}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'in'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['ROUTE'],{'data':{'TOTAL':17},'nodes':[{'AMOUNT':29}]})
        self.assertEqual((values['TOTAL'],values['AMOUNT']),(17,29))

    def test_output_keeps_cursor_facts_when_the_modified_image_is_large(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE unused:INTEGER
BEGIN
  OPEN FILE stream('UD','out')
  WRITE stream('B')
  IF (GET_FILE_POS(stream)=1) AND (BYTES_LEFT(stream)=65536) THEN
    CLOSE FILE stream
    PAUSE
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'out':'A'*65537})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertEqual(result['status'],'paused',result['error'])
        self.assertEqual(result['context']['files']['out']['hex'],(b'B'+b'A'*65536).hex())

    def test_named_file_operations_keep_arguments_and_wait_for_status_selector(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE codes:ARRAY[2] OF INTEGER value,s,unused:INTEGER
    destination:STRING[20] valid:BOOLEAN
ROUTINE source_name:STRING
BEGIN
  PAUSE
  RETURN 'source'
END source_name
ROUTINE status_cell:INTEGER
BEGIN
  destination='changed'
  OPEN FILE stream('RW','source')
  WRITE stream('24')
  CLOSE FILE stream
  PAUSE
  RETURN 2
END status_cell
BEGIN
  destination='backup'
  codes[1]=77
  OPEN FILE stream('WO','source')
  WRITE stream('17')
  CLOSE FILE stream
  COPY_FILE(source_name(),destination,FALSE,FALSE,codes[status_cell()])
  OPEN FILE stream('UD','source')
  WRITE stream('31')
  CLOSE FILE stream
  RENAME_FILE('backup','rotated',FALSE,s)
  valid=(codes[2]=0) AND (s=0) AND (codes[1]=77)
  DELETE_FILE('source',FALSE,s)
  valid=valid AND (s=0)
  OPEN FILE stream('RO','rotated')
  READ stream(value)
  IF valid AND (value=24) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['CODES'],[77,0])
        self.assertEqual(result['context']['files'],{'rotated':{'hex':'3234'}})

    def test_named_file_copy_and_rename_keep_original_saved_dependency_after_recreation(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE s,first,second,unused:INTEGER valid:BOOLEAN
BEGIN
  OPEN FILE stream('UD','seed')
  WRITE stream('42')
  CLOSE FILE stream
  RENAME_FILE('seed','moved',FALSE,s)
  valid=(s=0)
  COPY_FILE('moved','snapshot',FALSE,FALSE,s)
  valid=valid AND (s=0)
  DELETE_FILE('moved',FALSE,s)
  valid=valid AND (s=0)
  OPEN FILE stream('RW','seed')
  WRITE stream('1')
  CLOSE FILE stream
  PAUSE
  OPEN FILE stream('RO','snapshot')
  READ stream(first,second)
  IF valid AND (GET_FILE_POS(stream)=5) AND NOT UNINIT(second) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'seed':'17 29'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual([row for row in report['context_requirements'] if row['service']=='files'],
                         [{'service':'files','address':'seed'}])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['SECOND']),(42,29))
        self.assertEqual(result['context']['files'],{'seed':{'hex':'31'},'snapshot':{'hex':'3432203239'}})

    def test_exact_file_status_precedence_and_overwrite_preserve_the_namespace(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE codes:ARRAY[9] OF INTEGER s,value,unused:INTEGER valid:BOOLEAN
BEGIN
  OPEN FILE stream('WB','target')
  WRITE stream(11::1)
  COPY_FILE('missing','target',FALSE,FALSE,codes[1])
  DELETE_FILE('target',FALSE,codes[2])
  CLOSE FILE stream
  COPY_FILE('missing','target',TRUE,FALSE,codes[3])
  OPEN FILE stream('WB','source')
  WRITE stream(23::1)
  CLOSE FILE stream
  RENAME_FILE('source','target',FALSE,codes[4])
  COPY_FILE('source','target',FALSE,FALSE,codes[5])
  COPY_FILE('source','target',TRUE,FALSE,codes[6])
  DELETE_FILE('source',FALSE,codes[7])
  DELETE_FILE('source',FALSE,codes[8])
  CHECK_NAME('bad.ext',codes[9])
  valid=(codes[1]=3) AND (codes[2]=3) AND (codes[3]=1) AND (codes[4]=2) AND (codes[5]=2)
  valid=valid AND (codes[6]=0) AND (codes[7]=0) AND (codes[8]=1) AND (codes[9]=2)
  PAUSE
  OPEN FILE stream('RB','target')
  READ stream(value::1)
  IF valid AND (value=23) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['CODES'],[3,3,1,2,2,0,0,1,2])
        self.assertEqual(result['context']['files'],{'target':{'hex':'17'}})

    def test_named_file_copy_respects_byte_budget_without_dropping_source(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        payload=','.join(['chunk']*170)
        child=f"""PROGRAM CHILD
VAR stream:FILE chunk:STRING[254] s,original,value:INTEGER
BEGIN
  chunk='{'A'*254}'
  OPEN FILE stream('WB','source')
  WRITE stream({payload})
  CLOSE FILE stream
  COPY_FILE('source','copy',FALSE,FALSE,s)
  OPEN FILE stream('RB','source')
  READ stream(original::1)
  CLOSE FILE stream
  IF (s=0) AND (original=65) THEN
    PAUSE
  ENDIF
  OPEN FILE stream('RB','copy')
  READ stream(value::1)
  CLOSE FILE stream
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assertIn('task-wait',[row['code'] for row in report['unresolved']])
        self.assertIn('task-continuation',[row['code'] for row in report['unresolved']])
        self.assertIn('file-transport',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['ORIGINAL'],values['VALUE']),(65,65))

    def test_wildcard_copy_retains_saved_origin_and_resumes_into_a_read(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE s,value,unused:INTEGER valid:BOOLEAN
BEGIN
  COPY_FILE('*.KL','*.saved',FALSE,FALSE,s)
  valid=(s=0)
  PAUSE
  OPEN FILE stream('RO','one.saved')
  READ stream(value)
  IF valid AND NOT UNINIT(value) AND (GET_FILE_POS(stream)=2) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'one.kl':'17'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'one.kl'},report['context_requirements'])
        self.assertIn({'service':'files','address':None},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['VALUE'],17)
        self.assertEqual(result['context']['files'],{'one.kl':{'hex':'3137'},'one.saved':{'hex':'3137'}})

    def test_copied_file_origins_and_text_cursors_survive_synchronized_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE choose:BOOLEAN s,first,tail,remaining,result,bias,unused:INTEGER
BEGIN
  IF choose THEN
    COPY_FILE('left','view',FALSE,FALSE,s)
  ELSE
    COPY_FILE('right','view',FALSE,FALSE,s)
  ENDIF
  OPEN FILE stream('RO','view')
  READ stream(first)
  PAUSE
  READ stream(tail,CR)
  remaining=BYTES_LEFT(stream)
  CLOSE FILE stream
  IF remaining=0 THEN result=tail+bias ELSE result=unused ENDIF
END CHILD
"""
        for choose, first, expected in ((True, 1, 42), (False, 12, 20)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='BIAS', type='INTEGER', value=1)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'left': '1 41\n', 'right': '12 19\n'}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', 'CHOOSE', 'conditional'),
                                            ('variable', 'CHILD', 'BIAS', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertCountEqual(report['context_requirements'],
                                      [{'service': 'files', 'address': name} for name in ('left', 'right')])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['FIRST'], values['RESULT'], values['REMAINING']), (first, expected, 0))

    def test_wildcard_copy_keeps_status_and_destination_across_synchronized_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR seed,f:FILE choose:BOOLEAN status,result,fallback,unexpected:INTEGER
BEGIN
  IF choose THEN
    OPEN FILE seed('WB','a.bin')
    WRITE seed(41)
    CLOSE FILE seed
  ENDIF
  COPY_FILE('*.bin','*.out',FALSE,FALSE,status)
  PAUSE
  IF status=0 THEN
    OPEN FILE f('RB','a.out')
    READ f(result)
    CLOSE FILE f
  ELSE
    IF status=1 THEN result=fallback ELSE result=unexpected ENDIF
  ENDIF
END CHILD
"""
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', 'CHOOSE', 'conditional'),
                                            ('variable', 'CHILD', 'FALLBACK', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)
                expected_files = {'a.bin': {'hex': '29000000'}, 'a.out': {'hex': '29000000'}} if choose else {}
                self.assertEqual(result['context']['files'], expected_files)

    def test_file_flag_assignment_retains_matching_descriptor_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream,unused_file:FILE choose,ready,saved,unused_closed:BOOLEAN result,fallback,unexpected:INTEGER
BEGIN
  IF choose THEN OPEN FILE stream('RB','payload') ENDIF
  unused_closed=UNINIT(unused_file)
  ready=NOT UNINIT(stream)
  saved=ready
  PAUSE
  IF unused_closed THEN
    IF saved THEN READ stream(result) CLOSE FILE stream ELSE result=fallback ENDIF
  ELSE
    result=unexpected
  ENDIF
END CHILD
"""
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['SAVED'], values['UNUSED_CLOSED'], values['RESULT']),
                                 (choose, True, expected))

    def test_saved_file_flag_in_structure_retains_computed_selector_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE flag_t=STRUCTURE ready:BOOLEAN ENDSTRUCTURE
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF flag_t choose:BOOLEAN slot,result,fallback:INTEGER
BEGIN
  OPEN FILE bank[2]('RB','payload')
  IF choose THEN slot=1 ELSE slot=2 ENDIF
  flags[2].ready=NOT UNINIT(bank[slot+1])
  PAUSE
  IF flags[2].ready THEN
    READ bank[slot+1](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[2]
END CHILD
"""
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['FLAGS'][1]['READY'], values['RESULT']), (choose, expected))

    def test_file_flag_in_dynamic_structure_cell_retains_selected_storage_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE flag_t=STRUCTURE ready:ARRAY[2] OF BOOLEAN ENDSTRUCTURE
VAR bank:ARRAY[2] OF FILE flags:ARRAY[2] OF flag_t choose:BOOLEAN slot,result,fallback,other,unexpected:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  flags[1].ready[2]=FALSE
  flags[2].ready[1]=FALSE
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  flags[slot+1].ready[2-slot]=NOT UNINIT(bank[slot+1])
  PAUSE
  IF flags[slot+1].ready[2-slot] THEN
    READ bank[slot+1](result)
  ELSE
    result=fallback
  ENDIF
  slot=1-slot
  IF flags[slot+1].ready[2-slot] THEN other=unexpected ELSE other=23 ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                row, column = (0, 1) if choose else (1, 0)
                self.assertEqual(values['FLAGS'][row]['READY'][column], choose)
                self.assertEqual(values['FLAGS'][1-row]['READY'][1-column], False)
                self.assertEqual((values['RESULT'], values['OTHER']), (expected, 23))

    def test_file_flag_retains_two_index_inputs_for_computed_cells_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[4] OF FILE flags:ARRAY[3] OF BOOLEAN choose_lane,choose_side:BOOLEAN
    lane,side,result,fallback:INTEGER
BEGIN
  OPEN FILE bank[3]('RB','payload')
  IF choose_lane THEN lane=1 ELSE lane=0 ENDIF
  IF choose_side THEN side=1 ELSE side=0 ENDIF
  flags[(2*lane+side) MOD 3+1]=NOT UNINIT(bank[2*lane+side+1])
  PAUSE
  IF flags[(2*lane+side) MOD 3+1] THEN
    READ bank[2*lane+side+1](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[3]
END CHILD
"""
        for lane, side in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(lane=lane, side=side):
                variables = [dict(program='CHILD', path='CHOOSE_LANE', type='BOOLEAN', value=lane),
                             dict(program='CHILD', path='CHOOSE_SIDE', type='BOOLEAN', value=side),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE_LANE', 'CHOOSE_SIDE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                ready = lane and not side
                self.assertEqual(values['FLAGS'][(2*lane+side) % 3], ready)
                self.assertEqual(values['RESULT'], 41 if ready else 17)

    def test_file_flag_tracks_scalar_builtin_source_and_destination_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2] OF FILE flags:ARRAY[2] OF BOOLEAN choose,short_tag:BOOLEAN tag:STRING[2]
    extent,result,fallback:INTEGER bias:REAL
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN extent=0 ELSE extent=1 ENDIF
  IF short_tag THEN tag='a' ELSE tag='bb' ENDIF
  bias=0.5
  flags[STR_LEN(tag)]=NOT UNINIT(bank[1+TRUNC(SQRT(extent)+bias)])
  PAUSE
  IF flags[STR_LEN(tag)] THEN
    READ bank[1+TRUNC(SQRT(extent)+bias)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        for choose in (True, False):
            for short_tag in (True, False):
                with self.subTest(choose=choose, short_tag=short_tag):
                    variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                                 dict(program='CHILD', path='SHORT_TAG', type='BOOLEAN', value=short_tag),
                                 dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                                  files={'payload': {'hex': '29000000'}}, variables=variables)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                                for name in ('CHOOSE', 'FALLBACK', 'SHORT_TAG')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual(values['FLAGS'][0 if short_tag else 1], choose)
                    self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_pinned_routine_subscripts_through_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
CONST offset=99
VAR bank:ARRAY[2] OF FILE flags:ARRAY[2] OF BOOLEAN choose:BOOLEAN slot,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(v:INTEGER):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  flags[flag_cell(slot+0)]=NOT UNINIT(bank[file_cell(slot)])
  PAUSE
  IF flags[flag_cell(slot)] THEN
    READ bank[file_cell(slot+0)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library="""PROGRAM LIB
CONST offset=1
ROUTINE file_cell(v:INTEGER):INTEGER
BEGIN
  RETURN v+offset
END file_cell
ROUTINE flag_cell(v:INTEGER):INTEGER
CONST reverse_index=2
BEGIN
  RETURN reverse_index-v
END flag_cell
BEGIN
END LIB
"""
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child), ('LIB', library)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][1 if choose else 0], choose)
                self.assertEqual(values['RESULT'], expected)

    def test_file_flag_tracks_composed_routines_across_pinned_modules_and_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2] OF FILE flags:ARRAY[2] OF BOOLEAN choose:BOOLEAN slot,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(v:INTEGER):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  flags[flag_cell(slot)]=NOT UNINIT(bank[file_cell(slot)])
  PAUSE
  IF flags[flag_cell(slot)] THEN
    READ bank[file_cell(slot)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library="""PROGRAM LIB
CONST offset=99
ROUTINE base_cell(v:INTEGER):INTEGER FROM SCALE_CALC
ROUTINE file_cell(v:INTEGER):INTEGER
VAR selected:INTEGER
BEGIN
  selected=base_cell(v)
  RETURN selected
END file_cell
ROUTINE flag_cell(v:INTEGER):INTEGER
VAR selected:INTEGER
BEGIN
  selected=base_cell(v+0)
  RETURN 3-selected
END flag_cell
BEGIN
END LIB
"""
        calculator="""PROGRAM SCALE_CALC
CONST offset=1
ROUTINE base_cell(v:INTEGER):INTEGER
VAR computed:INTEGER
BEGIN
  computed=ABS(v)+offset
  RETURN computed
END base_cell
BEGIN
END SCALE_CALC
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library), ('SCALE_CALC', calculator)]
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][1 if choose else 0], choose)
                self.assertEqual(values['RESULT'], expected)

    def test_file_flag_tracks_pinned_conditional_helpers_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN choose,right_side:BOOLEAN slot,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(right_side:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=-1 ELSE slot=0 ENDIF
  flags[flag_cell(right_side)]=NOT UNINIT(bank[file_cell(slot)])
  PAUSE
  IF flags[flag_cell(right_side)] THEN
    READ bank[file_cell(slot)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER
VAR selected:INTEGER
BEGIN
  IF v<0 THEN RETURN 1 ENDIF
  IF v=0 THEN selected=2 ELSE selected=3 ENDIF
  RETURN selected
END file_cell
ROUTINE flag_cell(right_side:BOOLEAN):INTEGER
VAR selected:INTEGER
BEGIN
  IF right_side THEN selected=2 ELSE selected=1 ENDIF
  RETURN selected
END flag_cell
BEGIN
END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose in (True, False):
            for right_side in (True, False):
                with self.subTest(choose=choose, right_side=right_side):
                    variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                                 dict(program='CHILD', path='RIGHT_SIDE', type='BOOLEAN', value=right_side),
                                 dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                    report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}},
                                                  variables=variables)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                                for name in ('CHOOSE', 'FALLBACK', 'RIGHT_SIDE')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual(values['FLAGS'][1 if right_side else 0], choose)
                    self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_pinned_select_helpers_with_numeric_and_string_cases(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2] OF FILE flags:ARRAY[2] OF BOOLEAN choose,left_side:BOOLEAN side:STRING[1]
    slot,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(key:STRING[1]):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=-1 ELSE slot=0 ENDIF
  IF left_side THEN side='L' ELSE side='R' ENDIF
  flags[flag_cell(side)]=NOT UNINIT(bank[file_cell(slot)])
  PAUSE
  IF flags[flag_cell(side)] THEN READ bank[file_cell(slot)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER
BEGIN
  SELECT v OF
    CASE(-1): RETURN 1
    CASE(0): RETURN 2
  ENDSELECT
END file_cell
ROUTINE flag_cell(key:STRING[1]):INTEGER
VAR selected:INTEGER
BEGIN
  SELECT key OF
    CASE('L'): selected=1
    ELSE: selected=2
  ENDSELECT
  RETURN selected
END flag_cell
BEGIN
END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, left_side in ((True, True), (True, False), (False, True), (False, False)):
            with self.subTest(choose=choose, left_side=left_side):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='LEFT_SIDE', type='BOOLEAN', value=left_side),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK', 'LEFT_SIDE')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if left_side else 1], choose)
                self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_pinned_repeat_helpers_through_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN choose,left_side:BOOLEAN slot,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(right_side:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  flags[flag_cell(left_side)]=NOT UNINIT(bank[file_cell(slot)])
  PAUSE
  IF flags[flag_cell(left_side)] THEN READ bank[file_cell(slot)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER
VAR count,selected:INTEGER
BEGIN
  count=v
  REPEAT
    count=count+1
    selected=count
    IF v=0 THEN RETURN selected ENDIF
  UNTIL ((8 DIV v)>0) AND (count>=3)
  RETURN selected
END file_cell
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER
VAR selected:INTEGER
BEGIN
  REPEAT
    IF left_side THEN selected=1 ELSE selected=2 ENDIF
  UNTIL TRUE
  RETURN selected
END flag_cell
BEGIN
END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, left_side in ((True, True), (True, False), (False, True), (False, False)):
            with self.subTest(choose=choose, left_side=left_side):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='LEFT_SIDE', type='BOOLEAN', value=left_side),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK', 'LEFT_SIDE')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if left_side else 1], choose)
                self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_narrow_for_helpers_and_early_return_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN
    choose,left_side:BOOLEAN slot,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  flags[flag_cell(left_side)]=NOT UNINIT(bank[file_cell(slot)])
  PAUSE
  IF flags[flag_cell(left_side)] THEN READ bank[file_cell(slot)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER
VAR counter:BYTE
BEGIN
  FOR counter=255 DOWNTO v DO
    IF v=0 THEN RETURN 256-counter ENDIF
    IF counter=254 THEN RETURN 3 ENDIF
  ENDFOR
  RETURN 2
END file_cell
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER
VAR counter:SHORT selected:INTEGER
BEGIN
  IF left_side THEN selected=2 ELSE selected=3 ENDIF
  FOR counter=-32768 TO counter DO
    selected=selected-1
  ENDFOR
  RETURN selected
END flag_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, left_side in ((True, False), (False, True)):
            with self.subTest(choose=choose, left_side=left_side):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='LEFT_SIDE', type='BOOLEAN', value=left_side),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE', 'FALLBACK', 'LEFT_SIDE')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if left_side else 1], choose)
                self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_pinned_repeat_captures_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN
    choose,left_side:BOOLEAN slot,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  flags[flag_cell(left_side)]=NOT UNINIT(bank[file_cell(slot)])
  PAUSE
  IF flags[flag_cell(left_side)] THEN READ bank[file_cell(slot)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER
VAR count:INTEGER
BEGIN
  count=v
  REPEAT
    count=count+1
    IF v=0 THEN RETURN 1 ENDIF
  UNTIL count>=EVAL(count+(1 DIV v))
  RETURN count
END file_cell
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER
VAR selected:INTEGER
BEGIN
  selected=0
  REPEAT selected=selected+1 UNTIL (selected>=2) OR EVAL(left_side)
  RETURN selected
END flag_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, left_side in ((True, True), (True, False), (False, True), (False, False)):
            with self.subTest(choose=choose, left_side=left_side):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='LEFT_SIDE', type='BOOLEAN', value=left_side),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE', 'FALLBACK', 'LEFT_SIDE')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if left_side else 1], choose)
                self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_pinned_helpers_with_fixed_scalar_leaf_arguments(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE left_side:BOOLEAN unused:BOOLEAN ENDSTRUCTURE
TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN
    prefs:pref_t routes:ARRAY[2] OF route_t choose:BOOLEAN result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN routes[1].cell=1 ELSE routes[1].cell=3 ENDIF
  flags[flag_cell(prefs.left_side)]=NOT UNINIT(bank[file_cell(routes[1].cell)])
  PAUSE
  IF flags[flag_cell(prefs.left_side)] THEN
    READ bank[file_cell(routes[1].cell)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER BEGIN RETURN v END file_cell
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER
BEGIN
  IF left_side THEN RETURN 1 ELSE RETURN 2 ENDIF
END flag_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, left_side in ((True, True), (True, False), (False, True), (False, False)):
            with self.subTest(choose=choose, left_side=left_side):
                variables = [
                    dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                    dict(program='CHILD', path='PREFS',
                         type=['STRUCTURE', 'PREF_T', [['LEFT_SIDE', ['BOOLEAN']], ['UNUSED', ['BOOLEAN']]]],
                         value={'LEFT_SIDE': left_side, 'UNUSED': {'uninitialized': True}}),
                    dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17),
                ]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE', 'PREFS.LEFT_SIDE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if left_side else 1], choose)
                self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_projected_cells_using_routine_local_constants(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
CONST offset=1
TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN
    routes:ARRAY[2] OF route_t side:ARRAY[2] OF BOOLEAN choose:BOOLEAN result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER FROM LIB
ROUTINE visit
CONST route_row=offset+1
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN routes[route_row].cell=1 ELSE routes[route_row].cell=3 ENDIF
  side[route_row]=NOT choose
  flags[flag_cell(side[route_row])]=NOT UNINIT(bank[file_cell(routes[route_row].cell)])
  PAUSE
  IF flags[flag_cell(side[ABS(-route_row)])] THEN
    READ bank[file_cell(routes[route_row].cell)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END visit
BEGIN visit END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER BEGIN RETURN v END file_cell
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER
BEGIN IF left_side THEN RETURN 1 ELSE RETURN 2 ENDIF END flag_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, expected in ((True, 41), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][1 if choose else 0], choose)
                self.assertEqual(values['RESULT'], expected)

    def test_file_flag_tracks_bounded_operand_cells_through_a_child_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN
    routes:ARRAY[2] OF route_t side:ARRAY[2] OF BOOLEAN choose:BOOLEAN row_id,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  routes[1].cell=1
  routes[2].cell=3
  IF choose THEN row_id=1 ELSE row_id=2 ENDIF
  flags[flag_cell(side[row_id])]=NOT UNINIT(bank[file_cell(routes[row_id].cell)])
  PAUSE
  IF flags[flag_cell(side[row_id])] THEN
    READ bank[file_cell(routes[row_id].cell)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER BEGIN RETURN v END file_cell
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER
BEGIN IF left_side THEN RETURN 1 ELSE RETURN 2 ENDIF END flag_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, side in ((True, [True, False]), (False, [False, True]),
                             (True, [False, True]), (False, [True, False])):
            with self.subTest(choose=choose, side=side):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='SIDE', type=['ARRAY', 2, ['BOOLEAN']], value=side),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE', 'FALLBACK', 'SIDE[1]', 'SIDE[2]')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                selected_side = side[0 if choose else 1]
                self.assertEqual(values['FLAGS'][0 if selected_side else 1], choose)
                self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_short_circuit_addresses_through_a_child_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE route_t=STRUCTURE cell:INTEGER ENDSTRUCTURE
VAR bank:ARRAY[3] OF FILE flags:ARRAY[2] OF BOOLEAN
    routes:ARRAY[2] OF route_t checks:ARRAY[2] OF BOOLEAN
    choose,enabled:BOOLEAN row_id,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  routes[1].cell=1 routes[2].cell=3
  IF choose THEN row_id=1 ELSE row_id=2 ENDIF
  flags[flag_cell(enabled AND checks[row_id])]=NOT UNINIT(bank[file_cell(routes[row_id].cell)])
  PAUSE
  IF flags[flag_cell(enabled AND checks[row_id])] THEN
    READ bank[file_cell(routes[row_id].cell)](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER BEGIN RETURN v END file_cell
ROUTINE flag_cell(left_side:BOOLEAN):INTEGER
BEGIN IF left_side THEN RETURN 1 ELSE RETURN 2 ENDIF END flag_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, enabled in ((True, True), (True, False), (False, True), (False, False)):
            with self.subTest(choose=choose, enabled=enabled):
                checks = [True, True] if enabled else [{'uninitialized': True}, {'uninitialized': True}]
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='ENABLED', type='BOOLEAN', value=enabled),
                             dict(program='CHILD', path='CHECKS', type=['ARRAY', 2, ['BOOLEAN']], value=checks),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHECKS[1]', 'CHECKS[2]', 'CHOOSE', 'ENABLED', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if enabled else 1], choose)
                self.assertEqual(values['RESULT'], 41 if choose else 17)

    def test_file_flag_tracks_projected_scalar_guards_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE enabled:BOOLEAN slot_id:INTEGER ENDSTRUCTURE
VAR prefs:ARRAY[2] OF pref_t bank:ARRAY[2] OF FILE flags:ARRAY[2] OF BOOLEAN
    choose:BOOLEAN row_id,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN row_id=1 ELSE row_id=2 ENDIF
  flags[row_id]=FALSE <> (prefs[row_id].enabled AND (prefs[row_id].slot_id>=1) AND
                        (2>=prefs[row_id].slot_id) AND NOT UNINIT(bank[file_cell(prefs[row_id].slot_id)]))
  PAUSE
  IF flags[row_id] THEN READ bank[file_cell(prefs[row_id].slot_id)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER BEGIN RETURN v END file_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        for choose, enabled, slot_id, expected in ((True, True, 1, 41), (False, True, 2, 17),
                                                   (False, False, None, 17)):
            with self.subTest(choose=choose, enabled=enabled, slot_id=slot_id):
                missing = {'uninitialized': True}
                record = {'ENABLED': enabled, 'SLOT_ID': slot_id if slot_id is not None else missing}
                unused = {'ENABLED': missing, 'SLOT_ID': missing}
                records = [record, unused] if choose else [unused, record]
                schema = ['STRUCTURE', 'PREF_T', [['ENABLED', ['BOOLEAN']], ['SLOT_ID', ['INTEGER']]]]
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='PREFS', type=['ARRAY', 2, schema], value=records),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional') for name in (
                    'CHOOSE', 'FALLBACK', 'PREFS[1].ENABLED', 'PREFS[1].SLOT_ID',
                    'PREFS[2].ENABLED', 'PREFS[2].SLOT_ID',
                )])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if choose else 1], expected == 41)
                self.assertEqual(values['RESULT'], expected)

    def test_file_flag_tracks_cell_comparisons_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE enabled:BOOLEAN slot_id:INTEGER ENDSTRUCTURE
TYPE bounds_t=STRUCTURE enabled:BOOLEAN low:INTEGER high:INTEGER ENDSTRUCTURE
VAR prefs:ARRAY[2] OF pref_t bounds:bounds_t bank:ARRAY[2] OF FILE flags:ARRAY[2] OF BOOLEAN
    choose:BOOLEAN row_id,result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  bounds.enabled=FALSE bounds.low=1 bounds.high=2
  IF choose THEN row_id=1 ELSE row_id=2 ENDIF
  flags[row_id]=(prefs[row_id].enabled<>bounds.enabled) AND (prefs[row_id].slot_id>=bounds.low) AND (bounds.high>=prefs[row_id].slot_id) AND NOT UNINIT(bank[file_cell(prefs[row_id].slot_id)])
  PAUSE
  IF flags[row_id] THEN READ bank[file_cell(prefs[row_id].slot_id)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER BEGIN RETURN v END file_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['ENABLED', ['BOOLEAN']], ['SLOT_ID', ['INTEGER']]]]]
        for choose, enabled, slot_id, expected in ((True, True, 1, 41), (False, True, 2, 17),
                                                   (False, False, None, 17)):
            with self.subTest(choose=choose, enabled=enabled, slot_id=slot_id):
                missing = {'uninitialized': True}
                active = {'ENABLED': enabled, 'SLOT_ID': missing if slot_id is None else slot_id}
                inactive = {'ENABLED': missing, 'SLOT_ID': missing}
                records = [active, inactive] if choose else [inactive, active]
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='PREFS', type=schema, value=records),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional') for name in (
                    'CHOOSE', 'FALLBACK', 'PREFS[1].ENABLED', 'PREFS[1].SLOT_ID',
                    'PREFS[2].ENABLED', 'PREFS[2].SLOT_ID',
                )])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAGS'][0 if choose else 1], expected == 41)
                self.assertEqual(values['RESULT'], expected)

    def test_file_flag_tracks_string_and_real_comparisons_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] slot_id:INTEGER ENDSTRUCTURE
TYPE span_t=STRUCTURE low:REAL high:REAL ENDSTRUCTURE
VAR prefs:pref_t span:span_t bank:ARRAY[1] OF FILE flag:BOOLEAN
    enabled:BOOLEAN result,fallback:INTEGER
ROUTINE file_cell(v:INTEGER):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  span.low=0.5
  span.high=1.5
  IF enabled THEN prefs.tag='RUN' ELSE prefs.tag='STOP' ENDIF
  flag=(prefs.tag='RUN') AND (prefs.slot_id>span.low) AND (prefs.slot_id<=span.high) AND NOT UNINIT(bank[file_cell(prefs.slot_id)])
  PAUSE
  IF flag THEN READ bank[file_cell(prefs.slot_id)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_cell(v:INTEGER):INTEGER BEGIN RETURN v END file_cell
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        schema = ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]], ['SLOT_ID', ['INTEGER']]]]
        for enabled, slot_id, expected in ((True, 1, 41), (True, 2, 17), (False, None, 17)):
            with self.subTest(enabled=enabled, slot_id=slot_id):
                missing = {'uninitialized': True}
                record = {'TAG': missing, 'SLOT_ID': missing if slot_id is None else slot_id}
                variables = [dict(program='CHILD', path='ENABLED', type='BOOLEAN', value=enabled),
                             dict(program='CHILD', path='PREFS', type=schema, value=record),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('ENABLED', 'FALLBACK', 'PREFS.SLOT_ID')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAG'], expected == 41)
                self.assertEqual(values['RESULT'], expected)

    def test_file_guards_use_real_ranges_from_converted_records(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE source_t=STRUCTURE low:INTEGER high:INTEGER ENDSTRUCTURE
     target_t=STRUCTURE low:REAL high:REAL ENDSTRUCTURE
VAR source:source_t span:target_t stream:FILE flag:BOOLEAN
    supplied,result,fallback,ceiling:INTEGER
BEGIN
  OPEN FILE stream('RB','payload')
  source.low=(supplied AND 63)+4
  source.high=(supplied AND 63)+68
  ceiling=(supplied AND 31)+68
  span=source
  flag=({guard}) AND NOT UNINIT(stream)
  PAUSE
  IF flag THEN READ stream(result) ELSE result=fallback ENDIF
  CLOSE FILE stream
END CHILD
"""
        cases = (
            ('literal', 'span.low>=4.0', 41),
            ('ordered-fields', 'span.low<span.high', 41),
            ('integer-and-real', 'ceiling>span.low', 41),
            ('same-field', 'span.low=span.low', 41),
            ('decisive-false', 'span.low>100.0', 17),
            ('overlapping', 'span.low<10.0', 41),
        )
        for label, guard, expected in cases:
            with self.subTest(label=label):
                variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=5),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(
                    [('MAIN', main), ('CHILD', child.format(guard=guard))],
                    files={'payload': {'hex': '29000000'}}, variables=variables,
                )
                inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
                if label in ('decisive-false', 'overlapping'):
                    inputs.append(('variable', 'CHILD', 'FALLBACK', 'conditional'))
                self.assert_inputs(report, inputs)
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_real_guard_ranges_keep_file_selectors_correlated_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE raw_t=STRUCTURE cursor:REAL edge:REAL pivot:INTEGER ENDSTRUCTURE
     span_t=STRUCTURE cursor:REAL edge:REAL pivot:REAL ENDSTRUCTURE
VAR source:raw_t span:span_t bank:ARRAY[2] OF FILE flag:BOOLEAN
    supplied,result,fallback,slot:INTEGER
ROUTINE file_slot(value:REAL):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[{opened}]('RB','payload')
  {before_guard}
  source.cursor=(supplied AND 255)/256.0+{start_value}
  source.edge=(supplied AND 31)/64.0+2.0
  source.pivot=2
  slot={slot_value}
  span=source
  flag=({guard}) AND NOT UNINIT(bank[file_slot(span.cursor)])
  PAUSE
  {after_pause}
  IF flag THEN READ bank[file_slot(span.cursor)](result) ELSE result=fallback ENDIF
  {close_second}
  CLOSE FILE bank[{opened}]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_slot(value:REAL):INTEGER {routine}
BEGIN END LIB
"""
        cases = (
            ('strict-low', 'span.cursor<2.0', 1, 64, 41, True),
            ('inclusive-low', 'span.cursor<=1.9999999999999998', 1, 64, 41, True),
            ('inclusive-high', 'span.cursor>=2.0', 2, 128, 41, True),
            ('strict-high', 'span.cursor>1.9999999999999998', 2, 128, 41, True),
            ('equal', 'span.cursor=2.0', 2, 128, 41, True),
            ('unequal-low', 'span.cursor<>2.0', 1, 64, 41, True),
            ('unequal-equal', 'span.cursor<>2.0', 1, 128, 17, True),
            ('unequal-high', 'span.cursor<>2.0', 1, 192, 17, True),
            ('fixed-real-cell', 'span.cursor<span.pivot', 1, 64, 41, True),
            ('fixed-integer-cell', 'span.cursor>=slot', 2, 128, 41, True),
            ('overlapping-integer-cell', 'span.cursor>=slot', 2, 128, 41, True),
            ('overlapping-real-cells', 'span.cursor>=span.edge', 2, 192, 41, True),
            ('overlapping-real-cells-false', 'span.cursor>=span.edge', 2, 64, 17, True),
            ('overlapping-real-equality', 'span.cursor=span.edge', 2, 128, 41, True),
            ('edited-after-pause', 'span.cursor<2.0', 1, 64, 73, True),
            ('bounded-file-index', 'span.cursor>=1.75', 1, 64, 41, True),
            ('both-open-first', 'span.cursor>=1.75', 1, 64, 41, True),
            ('both-open-second', 'span.cursor>=1.75', 1, 128, 73, True),
            ('bounded-edit-after-pause', 'span.cursor>=1.75', 1, 64, 73, True),
            ('round-odd-side', 'span.cursor>=1.0', 1, 127, 41, True),
            ('round-even-tie', 'span.cursor>=1.0', 2, 128, 41, True),
            ('implicit-truncation', 'span.cursor>=1.75', 2, 128, 41, True),
            ('offset-through-local', 'span.cursor>=0.75', 2, 128, 41, True),
            ('index-may-be-outside', 'span.cursor>=1.75', 2, 64, 41, False),
            ('unproved-modulo-index', 'span.cursor>=1.75', 2, 64, 41, False),
        )
        for label, guard, opened, supplied, expected, safe in cases:
            with self.subTest(label=label):
                variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                files = {'payload': {'hex': '29000000'}}
                slot_value = '(supplied AND 31)+2' if label == 'overlapping-integer-cell' else '2'
                before_guard = after_pause = close_second = ''
                start_value = '1.5'
                routine = 'BEGIN RETURN TRUNC(value) END file_slot'
                if label.startswith('both-open'):
                    before_guard = "OPEN FILE bank[2]('RB','replacement')"
                    close_second = 'CLOSE FILE bank[2]'
                    files['replacement'] = {'hex': '49000000'}
                if label in ('edited-after-pause', 'bounded-edit-after-pause'):
                    after_pause = "span.cursor=2.75 OPEN FILE bank[2]('RB','replacement')"
                    close_second = 'CLOSE FILE bank[2]'
                    files['replacement'] = {'hex': '49000000'}
                if label.startswith('round-'):
                    start_value = '1.0'
                    routine = 'BEGIN RETURN ROUND(value) END file_slot'
                if label == 'implicit-truncation':
                    routine = 'BEGIN RETURN value END file_slot'
                if label == 'offset-through-local':
                    start_value = '0.5'
                    routine = 'VAR idx:INTEGER BEGIN idx=TRUNC(value) RETURN idx+1 END file_slot'
                if label == 'index-may-be-outside':
                    routine = 'BEGIN RETURN TRUNC(value)+1 END file_slot'
                if label == 'unproved-modulo-index':
                    routine = 'BEGIN RETURN (TRUNC(value) MOD 2)+1 END file_slot'
                report, result = self.prepare(
                    [('MAIN', main), ('CHILD', child.format(guard=guard, opened=opened,
                                                          slot_value=slot_value, before_guard=before_guard,
                                                          start_value=start_value, after_pause=after_pause,
                                                          close_second=close_second)),
                     ('LIB', library.format(routine=routine))], files=files, variables=variables,
                )
                if safe:
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                                ('variable', 'CHILD', 'FALLBACK', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                else:
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_real_selector_cases_share_source_across_dimensions_and_projected_fields(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2,2] OF FILE allow_read:ARRAY[2] OF BOOLEAN
    cursor:REAL supplied,result,unexpected:INTEGER ready:BOOLEAN
BEGIN
  OPEN FILE bank[1,1]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  allow_read[1]=TRUE
  allow_read[2]=TRUE
  cursor=(supplied AND 255)/256.0+1.5
  ready={guard}NOT UNINIT(bank[TRUNC(cursor),TRUNC(cursor)])
  PAUSE
  IF ready THEN READ bank[TRUNC(cursor),TRUNC(cursor)](result) ELSE result=unexpected ENDIF
  CLOSE FILE bank[1,1]
  CLOSE FILE bank[2,2]
END CHILD
"""
        files = {'first': {'hex': '29000000'}, 'second': {'hex': '49000000'}}
        for guard in ('', 'allow_read[TRUNC(cursor)] AND '):
            for supplied, expected in ((64, 41), (128, 73)):
                with self.subTest(guard=guard, supplied=supplied):
                    variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', child.format(guard=guard))], files=files, variables=variables,
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_correlated_file_subscripts_budget_only_feasible_coordinates(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[{shape}] OF FILE cursor,peer:REAL
    supplied,other,result,fallback:INTEGER ready:BOOLEAN
ROUTINE map_slot(first:REAL):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[{first}]('RB','first')
  OPEN FILE bank[{last}]('RB','last')
  cursor=(supplied AND 127)/16.0+1.0
  {prepare}
  ready=NOT UNINIT(bank[{indexes}])
  PAUSE
  IF ready THEN READ bank[{indexes}](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[{first}]
  CLOSE FILE bank[{last}]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE map_slot(first:REAL):INTEGER BEGIN
  SELECT TRUNC(first) OF
    CASE(1): RETURN 8
    CASE(2): RETURN 7
    CASE(3): RETURN 6
    CASE(4): RETURN 5
    CASE(5): RETURN 4
    CASE(6): RETURN 3
    CASE(7): RETURN 2
    CASE(8): RETURN 1
    ELSE: RETURN 9
  ENDSELECT
END map_slot
BEGIN END LIB"""
        files = {'first': {'hex': '29000000'}, 'last': {'hex': '49000000'}}

        def run(shape, first, last, indexes, supplied, *, other=None):
            prepare = 'peer=(other AND 127)/16.0+1.0' if other is not None else ''
            inputs = [('SUPPLIED', supplied), ('FALLBACK', 17)]
            if other is not None:
                inputs.append(('OTHER', other))
            variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                         for path, value in inputs]
            source = child.format(shape=shape, first=first, last=last, prepare=prepare, indexes=indexes)
            return self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)], files=files, variables=variables)

        index = 'TRUNC(cursor)'
        cases = (
            ('8,8', '1,1', '8,8', f'{index},{index}'),
            ('8,8', '1,8', '8,1', f'{index},9-{index}'),
            ('8,8', '1,8', '8,1', f'{index},map_slot((cursor))'),
            ('8,8,8', '1,8,1', '8,1,8', f'{index},9-{index},{index}'),
        )
        for shape, first, last, indexes in cases:
            for supplied, expected in ((0, 41), (48, 17), (112, 73)):
                with self.subTest(shape=shape, indexes=indexes, supplied=supplied):
                    report, result = run(shape, first, last, indexes, supplied)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        report, result = run('8,8', '1,1', '8,8', f'{index},TRUNC(peer)', 0, other=0)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 41)

        report, result = run('8,8', '1,2', '8,8', f'{index},{index}+1', 112)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 9', result['error']['message'])

    def test_file_helper_keeps_correlated_rounding_differences_in_subscripts(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE labels:ARRAY[3] OF INTEGER cursor,peer:REAL
    supplied,other,result,fallback:INTEGER ready:BOOLEAN
ROUTINE reflected(value:REAL):INTEGER FROM LIB
ROUTINE choose(label_code:INTEGER; value:REAL):INTEGER FROM LIB
ROUTINE take_selected(stream:FILE; destination,backup:INTEGER) FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','first')
  OPEN FILE bank[3]('RB','last')
  labels[1]=1
  labels[2]=2
  labels[3]=3
  cursor=(supplied AND 1023)/16.0-32.0
  {prepare}
  {action}
  CLOSE FILE bank[1]
  CLOSE FILE bank[3]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE reflected(value:REAL):INTEGER BEGIN
  RETURN (5-ROUND(value))+(TRUNC(value)-3)
END reflected
ROUTINE choose(label_code:INTEGER; value:REAL):INTEGER VAR code_copy:INTEGER BEGIN
  code_copy=label_code
  IF ROUND(value)<TRUNC(value) THEN RETURN 1 DIV (2-code_copy) ENDIF
  IF ROUND(value)>TRUNC(value) THEN RETURN 3 DIV (code_copy-2) ENDIF
  RETURN 2
END choose
ROUTINE take_selected(stream:FILE; destination,backup:INTEGER) BEGIN
  PAUSE
  IF UNINIT(stream) THEN destination=backup ELSE READ stream(destination) ENDIF
END take_selected
BEGIN END LIB"""
        files = {'first': {'hex': '29000000'}, 'last': {'hex': '49000000'}}

        def run(index, supplied, *, other=None, captured=True):
            prepare = 'peer=(other AND 1023)/16.0-32.0' if other is not None else ''
            if captured:
                action = f'take_selected(bank[{index}],result,fallback)'
            else:
                action = f"""ready=NOT UNINIT(bank[{index}])
  PAUSE
  IF ready THEN READ bank[1](result) ELSE result=fallback ENDIF"""
            inputs = [('SUPPLIED', supplied), ('FALLBACK', 17)]
            if other is not None:
                inputs.append(('OTHER', other))
            variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                         for path, value in inputs]
            source = child.format(action=action, prepare=prepare)
            return self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)], files=files,
                                variables=variables)

        delta = '2+ROUND(cursor)-TRUNC(cursor)'
        cases = (
            ('difference', delta, (41, 73, 17)),
            ('reflected-addition', 'reflected((cursor))', (73, 41, 17)),
            ('earlier-indexed-argument', f'choose(labels[{delta}],(cursor))', (41, 41, 17)),
            ('same-operation', '(ROUND(cursor)+5)-(ROUND(cursor)+4)', (41, 41, 41)),
        )
        for shape, index, outcomes in cases:
            paths = ('SUPPLIED', 'FALLBACK') if 17 in outcomes else ('SUPPLIED',)
            for supplied, expected in zip((488, 536, 552), outcomes, strict=True):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(index, supplied, captured=shape != 'earlier-indexed-argument')
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional') for path in paths])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        report, result = run('2+ROUND(cursor)-TRUNC(peer)', 536, other=536)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 73)

        report, result = run('ROUND(cursor)-TRUNC(cursor)', 488)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index -1', result['error']['message'])

        report, result = run('(ROUND(cursor)+2147483646)-(TRUNC(cursor)+2147483644)', 536)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('INTEGER overflow', result['error']['message'])

    def test_file_helper_reselects_rounded_receivers_after_pause(self):
        main = """PROGRAM MAIN VAR s,entry_id:INTEGER replacement:REAL BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  {parent_write}
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE cursor,peer:REAL supplied,other,result,fallback:INTEGER ready,decision:BOOLEAN
ROUTINE reflected(value:REAL):INTEGER FROM LIB
ROUTINE reset_cursor(target:REAL; source:INTEGER) FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','first')
  OPEN FILE bank[3]('RB','last')
  cursor=(supplied AND 1023)/16.0-32.0
  ready=NOT UNINIT(bank[{index}])
  PAUSE
  {update}
  IF {guard} THEN READ bank[{index}](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
  CLOSE FILE bank[3]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE reflected(value:REAL):INTEGER BEGIN
  RETURN (5-ROUND(value))+(TRUNC(value)-3)
END reflected
ROUTINE reset_cursor(target:REAL; source:INTEGER) BEGIN
  target=(source AND 1023)/16.0-32.0
END reset_cursor
BEGIN END LIB"""
        files = {'first': {'hex': '29000000'}, 'last': {'hex': '49000000'}}
        delta = '2+ROUND(cursor)-TRUNC(cursor)'

        def run(index, supplied, *, update='', guard='ready', other=None, decision=None, parent_write=''):
            inputs = [('SUPPLIED', supplied), ('FALLBACK', 17)]
            if other is not None:
                inputs.append(('OTHER', other))
            variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                         for path, value in inputs]
            if decision is not None:
                variables.append(dict(program='CHILD', path='DECISION', type='BOOLEAN', value=decision))
            source = child.format(index=index, update=update, guard=guard)
            return self.prepare([('MAIN', main.format(parent_write=parent_write)), ('CHILD', source), ('LIB', library)],
                                files=files, variables=variables)

        cases = (
            ('unchanged', delta, '', 'ready', None, (41, 73, 17)),
            ('unrelated-write', 'reflected((cursor))', 'peer=2.5', 'ready', None, (73, 41, 17)),
            ('branch-merge', delta, 'IF decision THEN peer=1.5 ELSE peer=2.5 ENDIF', 'ready', True, (41, 73, 17)),
            ('source-test', delta, '', 'ready AND (cursor<0.0)', None, (41, 17, 17)),
            ('known-replacement', delta, 'cursor=1.5', 'ready', None, (73, 73, 17)),
        )
        for shape, index, update, guard, decision, outcomes in cases:
            for supplied, expected in zip((488, 536, 552), outcomes, strict=True):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(index, supplied, update=update, guard=guard, decision=decision)
                    paths = ('SUPPLIED', 'FALLBACK') if decision is None else ('SUPPLIED', 'FALLBACK', 'DECISION')
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in paths])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        for update in ('cursor=(other AND 1023)/16.0-32.0', 'reset_cursor(cursor,other)'):
            with self.subTest(update=update):
                report, result = run(delta, 488, update=update, other=552)
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('FILE is not open', result['error']['message'])

        report, result = run(delta, 488, parent_write="replacement=2.5 SET_VAR(entry_id,'CHILD','cursor',replacement,s)")
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('FILE is not open', result['error']['message'])

    def test_file_helper_resumes_with_several_feasible_rounded_receivers(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[{shape}] OF FILE gate:ARRAY[2] OF FILE
    cursor:REAL supplied,result,next_value,file_pos,fallback,wrong:INTEGER ready:BOOLEAN
ROUTINE row_number(value:REAL):INTEGER FROM LIB
BEGIN
  OPEN FILE gate[1]('RB','gate')
  {opened}
  cursor=(supplied AND 127)/16.0+1.0
  ready=NOT UNINIT(gate[1+ROUND(cursor)-TRUNC(cursor)])
  PAUSE
  {before_read}
  IF ready THEN
    READ bank[{indexes}](result)
    READ bank[{indexes}](next_value)
    file_pos=GET_FILE_POS(bank[{indexes}])
    IF file_pos<>8 THEN result=wrong ENDIF
  ELSE
    result=fallback
  ENDIF
  {closed}
  CLOSE FILE gate[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE row_number(value:REAL):INTEGER BEGIN RETURN TRUNC(value) END row_number
BEGIN END LIB"""
        files = {f'row{i}': {'hex': '4900000005000000' if i == 8 else '2900000005000000'}
                 for i in range(1, 9)}
        files['gate'] = {'hex': '00'}

        def run(shape, indexes, coordinates, supplied, *, before_read=''):
            opened = '\n  '.join(f"OPEN FILE bank[{cell}]('RB','{name}')" for cell, name in coordinates)
            closed = '\n  '.join(f'CLOSE FILE bank[{cell}]' for cell, _ in coordinates)
            source = child.format(shape=shape, indexes=indexes, opened=opened, closed=closed, before_read=before_read)
            variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                         for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
            return self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)], files=files,
                                variables=variables)

        rows = [(str(i), f'row{i}') for i in range(1, 9)]
        reflected_rows = [(f'{i},{9-i}', f'row{i}') for i in range(1, 9)]
        cases = (
            ('8', 'TRUNC(cursor)', rows),
            ('8', 'row_number((cursor))', rows),
            ('8,8', 'TRUNC(cursor),9-TRUNC(cursor)', reflected_rows),
        )
        for shape, indexes, coordinates in cases:
            for supplied, expected in ((0, 41), (112, 73), (8, 17)):
                with self.subTest(shape=shape, indexes=indexes, supplied=supplied):
                    report, result = run(shape, indexes, coordinates, supplied)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        report, result = run('8', 'TRUNC(cursor)+1', rows, 112)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 9', result['error']['message'])

        report, result = run('8', 'TRUNC(cursor)', rows[:2] + rows[3:], 32)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('FILE is not open', result['error']['message'])

        report, result = run('8', 'TRUNC(cursor)', rows, 0, before_read='cursor=9.0')
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 9', result['error']['message'])

    def test_file_helper_resumes_with_projected_rounding_sources(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
END MAIN"""
        child = """PROGRAM CHILD
TYPE sample_t=STRUCTURE reading:REAL ENDSTRUCTURE
VAR sample:sample_t samples:ARRAY[4] OF sample_t
    bank:ARRAY[4,4] OF FILE gate:ARRAY[2] OF FILE
    supplied,result,again,cursor,fallback,wrong:INTEGER ready:BOOLEAN
ROUTINE row_number(value:REAL):INTEGER FROM LIB
BEGIN
  OPEN FILE gate[1]('RB','gate')
  {opened}
  {projection}=(supplied AND 63)/16.0+1.0
  {prepare}
  ready=NOT UNINIT(gate[1+ROUND({projection})-TRUNC({projection})])
  PAUSE
  {update}
  IF ready THEN
    READ bank[{index},5-TRUNC({projection})](result)
    READ bank[{index},5-TRUNC({projection})](again)
    cursor=GET_FILE_POS(bank[{index},5-TRUNC({projection})])
    IF cursor<>8 THEN result=wrong ENDIF
  ELSE
    result=fallback
  ENDIF
  {closed}
  CLOSE FILE gate[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE row_number(value:REAL):INTEGER BEGIN RETURN TRUNC(value) END row_number
BEGIN END LIB"""
        files = {f'row{i}': {'hex': f'{i:02x}00000005000000'} for i in range(1, 5)}
        files['gate'] = {'hex': '00'}
        opened = '\n  '.join(f"OPEN FILE bank[{i},{5-i}]('RB','row{i}')" for i in range(1, 5))
        closed = '\n  '.join(f'CLOSE FILE bank[{i},{5-i}]' for i in range(1, 5))

        def run(projection, index, supplied, *, prepare='', update=''):
            variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                         for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
            source = child.format(projection=projection, index=index, prepare=prepare, update=update,
                                  opened=opened, closed=closed)
            return self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)], files=files,
                                variables=variables)

        rows = '\n  '.join(f'samples[{i}].reading={i}.0' for i in range(1, 5))
        cases = (
            ('sample.reading', 'TRUNC(sample.reading)', ''),
            ('samples[1].reading', 'row_number((samples[1].reading))', ''),
            ('sample.reading', 'TRUNC(samples[TRUNC(sample.reading)].reading)', rows),
        )
        for projection, index, prepare in cases:
            for supplied, expected in ((0, 1), (48, 4), (8, 17)):
                with self.subTest(index=index, supplied=supplied):
                    report, result = run(projection, index, supplied, prepare=prepare)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        failed = (
            ('TRUNC(samples[TRUNC(sample.reading)+1].reading)', '', 'Array index 5'),
            ('TRUNC(sample.reading)', 'sample.reading=5.0', 'Array index 5'),
        )
        for index, update, error in failed:
            with self.subTest(index=index, update=update):
                report, result = run('sample.reading', index, 48, prepare=rows, update=update)
                self.assertTrue({'dynamic-address', 'selection', 'file-transport'} &
                                {row['code'] for row in report['unresolved']}, report['unresolved'])
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn(error, result['error']['message'])

    def test_file_helper_reuses_bounded_numeric_selectors_after_pause(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
END MAIN"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[{shape}] OF FILE gate:ARRAY[2] OF FILE mapping:ARRAY[8] OF INTEGER
    cursor:{kind} supplied,result,next_value,file_pos,fallback,wrong:INTEGER ready:BOOLEAN
ROUTINE choose_gate(value:{kind}):INTEGER FROM LIB
ROUTINE take_value(stream:FILE; value:INTEGER) FROM LIB
BEGIN
  OPEN FILE gate[1]('RB','gate')
  {opened}
  cursor={source}
  {prepare}
  ready=NOT UNINIT(gate[choose_gate((cursor))])
  PAUSE
  IF ready THEN
    {read}
    READ bank[{index}](next_value)
    file_pos=GET_FILE_POS(bank[{index}])
    IF file_pos<>8 THEN result=wrong ENDIF
  ELSE
    result=fallback
  ENDIF
  {closed}
  CLOSE FILE gate[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE choose_gate(value:{kind}):INTEGER BEGIN
  IF value<9 THEN RETURN 1 ELSE RETURN 2 ENDIF
END choose_gate
ROUTINE take_value(stream:FILE; value:INTEGER) BEGIN READ stream(value) END take_value
BEGIN END LIB"""
        files = {f'row{i}': {'hex': f'{i:02x}00000005000000'} for i in range(1, 9)}
        files['gate'] = {'hex': '00'}

        def run(kind, source, index, supplied, *, rank=1, linked=False, prepare='', missing=None):
            coords = [(str(i) if rank == 1 else f'{i},{9-i}', f'row{i}')
                      for i in range(1, 9) if i != missing]
            opened = '\n  '.join(f"OPEN FILE bank[{cell}]('RB','{name}')" for cell, name in coords)
            closed = '\n  '.join(f'CLOSE FILE bank[{cell}]' for cell, _ in coords)
            read = f'take_value(bank[{index}],result)' if linked else f'READ bank[{index}](result)'
            program = child.format(shape='8' if rank == 1 else '8,8', kind=kind, source=source, index=index,
                                   prepare=prepare, read=read, opened=opened, closed=closed)
            variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                         for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
            return self.prepare([('MAIN', main), ('CHILD', program), ('LIB', library.format(kind=kind))],
                                files=files, variables=variables)

        real_source = '(supplied AND 255)/16.0+1.0'
        int_source = '(supplied AND 15)+1'
        mapping = '\n  '.join(f'mapping[{i}]={i}' for i in range(1, 9))
        cases = (
            ('REAL', real_source, 'TRUNC(cursor)', 1, False, '', (0, 112, 128)),
            ('INTEGER', int_source, 'cursor,9-cursor', 2, False, '', (0, 7, 8)),
            ('REAL', real_source, 'TRUNC(cursor),9-TRUNC(cursor)', 2, True, '', (0, 112, 128)),
            ('REAL', real_source, 'mapping[TRUNC(cursor)],9-TRUNC(cursor)', 2, False, mapping, (0, 112, 128)),
        )
        for kind, source, index, rank, linked, prepare, samples in cases:
            for supplied, expected in zip(samples, (1, 8, 17), strict=True):
                with self.subTest(index=index, supplied=supplied):
                    report, result = run(kind, source, index, supplied, rank=rank, linked=linked, prepare=prepare)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])

        for index, supplied, missing, error in (
            ('TRUNC(cursor)+1', 112, None, 'Array index 9'),
            ('TRUNC(cursor)', 32, 3, 'FILE is not open'),
        ):
            with self.subTest(index=index, invalid=error):
                report, result = run('REAL', real_source, index, supplied, missing=missing)
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn(error, result['error']['message'])
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})

    def test_direct_rounded_file_receivers_survive_pausing_operands(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2] OF FILE cursor:REAL
    supplied,result,first_pos,second_pos,status,unused:INTEGER
ROUTINE file_slot(value:REAL):INTEGER FROM LIB
ROUTINE take(handle:FILE; destination:INTEGER; field_size:INTEGER) FROM LIB
ROUTINE take_paused(handle:FILE; destination:INTEGER) FROM LIB
ROUTINE later:INTEGER
BEGIN
  cursor=2.75
  PAUSE
  RETURN {width}
END later
BEGIN
  cursor=(supplied AND 255)/256.0+{offset}
  OPEN FILE bank[1]('{mode}','first')
  OPEN FILE bank[2]('{mode}','second')
  {operation}
  first_pos=GET_FILE_POS(bank[1])
  second_pos=GET_FILE_POS(bank[2])
  IF ((first_pos={width}) AND (second_pos=0)) OR ((first_pos=0) AND (second_pos={width})) THEN
    CLOSE FILE bank[1]
    CLOSE FILE bank[2]
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE file_slot(value:REAL):INTEGER BEGIN RETURN TRUNC(value) END file_slot
ROUTINE take(handle:FILE; destination:INTEGER; field_size:INTEGER)
BEGIN
  READ handle(destination::field_size)
END take
ROUTINE take_paused(handle:FILE; destination:INTEGER)
BEGIN
  READ handle(destination)
  PAUSE
END take_paused
BEGIN END LIB
"""
        cases = (
            ('read', 'RB', 'READ bank[file_slot(cursor)](result::later())', 4),
            ('write', 'WB', 'WRITE bank[file_slot(cursor)](41::later()) result=41', 4),
            ('seek', 'RB', 'SET_FILE_POS(bank[file_slot(cursor)],later(),status) result=status', 3),
            ('reference-callee-pause', 'RB', 'take_paused(bank[file_slot(cursor)],result) cursor=2.75', 4),
            ('reference-argument-pause', 'RB', 'take(bank[file_slot(cursor)],result,later())', 4),
            ('possible-out-of-range', 'RB', 'READ bank[file_slot(cursor)](result::later())', 4),
            ('effectful-selector', 'RB', 'READ bank[file_slot(cursor)](result::later())', 4),
        )
        for label, mode, operation, width in cases:
            offsets = ((0, 2, 2.5),) if label == 'possible-out-of-range' else ((64, 1, 1.5), (128, 2, 1.5))
            for supplied, slot, offset in offsets:
                with self.subTest(label=label, slot=slot):
                    source = child.format(mode=mode, operation=operation, width=width, offset=offset)
                    variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    linked = library
                    if label == 'effectful-selector':
                        linked = library.replace(
                            'ROUTINE file_slot(value:REAL):INTEGER BEGIN RETURN TRUNC(value)',
                            'VAR visits:INTEGER\nROUTINE file_slot(value:REAL):INTEGER '
                            'BEGIN visits=visits+1 RETURN TRUNC(value)',
                        )
                        variables.append(dict(program='LIB', path='VISITS', type='INTEGER', value=0))
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', source), ('LIB', linked)],
                        files={'first': {'hex': '29000000'}, 'second': {'hex': '49000000'}}, variables=variables,
                    )
                    if label in ('possible-out-of-range', 'effectful-selector'):
                        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                    else:
                        self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    expected = 0 if label == 'seek' else 41 if slot == 1 or label == 'write' else 73
                    self.assertEqual(values['RESULT'], expected)
                    self.assertEqual(values['CURSOR'], 2.75)
                    self.assertEqual((values['FIRST_POS'], values['SECOND_POS']), (width, 0) if slot == 1 else (0, width))
                    if label == 'write':
                        files = result['context']['files']
                        self.assertEqual((files['first']['hex'], files['second']['hex']),
                                         ('29000000', '') if slot == 1 else ('', '29000000'))
                    if label == 'effectful-selector':
                        self.assertEqual(result['programs']['LIB']['values']['VISITS'], 1)

    def test_file_indices_keep_their_values_on_both_sides_of_a_pausing_index(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        template = """PROGRAM CHILD
TYPE row_t=ARRAY[2] OF FILE bank_t=ARRAY[2] OF row_t
VAR bank:bank_t handle:FILE counts:ARRAY[2,2] OF INTEGER
    cursor:REAL supplied,s,outcome,unused:INTEGER
ROUTINE later:INTEGER
BEGIN
  {change}
  PAUSE
  RETURN 2
END later
BEGIN
  cursor=(supplied AND 255)/256.0+{offset}
  {body}
END CHILD
"""
        open_body = """OPEN FILE bank{index}('WB','selected')
  IF (NOT UNINIT(bank{first})) AND UNINIT(bank[2,2]) THEN
    outcome=1
    CLOSE FILE bank{first}
  ELSE
    IF UNINIT(bank{first}) AND (NOT UNINIT(bank[2,2])) THEN
      outcome=2
      CLOSE FILE bank[2,2]
    ELSE
      outcome=unused
    ENDIF
  ENDIF"""
        count_body = """counts[1,2]=77
  counts[2,2]=77
  OPEN FILE handle('RO','data')
  BYTES_AHEAD(handle,counts[TRUNC(cursor)][later()],s)
  IF (s=0) AND (counts[1,2]=6) AND (counts[2,2]=77) THEN
    outcome=1
  ELSE
    IF (s=0) AND (counts[1,2]=77) AND (counts[2,2]=6) THEN
      outcome=2
    ELSE
      outcome=unused
    ENDIF
  ENDIF
  CLOSE FILE handle"""
        write_body = """OPEN FILE bank[1,2]('WB','first')
  OPEN FILE bank[2,2]('WB','second')
  WRITE bank[TRUNC(cursor)][later()](41::4)
  IF (GET_FILE_POS(bank[1,2])=4) AND (GET_FILE_POS(bank[2,2])=0) THEN
    outcome=1
  ELSE
    IF (GET_FILE_POS(bank[1,2])=0) AND (GET_FILE_POS(bank[2,2])=4) THEN
      outcome=2
    ELSE
      outcome=unused
    ENDIF
  ENDIF
  CLOSE FILE bank[1,2]
  CLOSE FILE bank[2,2]"""
        for label, body, change in (
            ('earlier', open_body.format(index='[TRUNC(cursor)][later()]', first='[1,2]'), 'cursor=2.75'),
            ('later', open_body.format(index='[later()][TRUNC(cursor)]', first='[2,1]'), 's=9'),
            ('output', count_body, 'cursor=2.75'),
            ('write', write_body, 'cursor=2.75'),
        ):
            for supplied, selected in ((64, 1), (192, 2)):
                with self.subTest(label=label, selected=selected):
                    child = template.format(change=change, offset='1.5', body=body)
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', child)], variables=values, files={'data': 'ABCDEF'},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], selected)
                    if label == 'output':
                        self.assertEqual([row[1] for row in actual['COUNTS']], [6, 77] if selected == 1 else [77, 6])
                    elif label == 'write':
                        files = result['context']['files']
                        self.assertEqual((files['first']['hex'], files['second']['hex']),
                                         ('29000000', '') if selected == 1 else ('', '29000000'))
                    else:
                        address = (1, selected - 1) if label == 'later' else (selected - 1, 1)
                        self.assertEqual(actual['BANK'][address[0]][address[1]]['file'], 'selected')

        child = template.format(change='cursor=2.75', offset='0.5', body=open_body.format(
            index='[TRUNC(cursor)][later()]', first='[1,2]',
        ))
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=192)]
        report, result = self.prepare(
            [('MAIN', main), ('CHILD', child)], variables=values, files={'data': 'ABCDEF'},
        )
        self.assertIn('dynamic-address', [item['code'] for item in report['unresolved']])
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['OUTCOME'], 1)

    def test_file_indices_use_captured_results_of_effectful_helpers(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
END MAIN"""
        template = """PROGRAM CHILD
VAR bank:ARRAY[2,2] OF FILE handle:FILE counts:ARRAY[2,2] OF INTEGER
    cursor:REAL supplied,result,visits,unused,status,available:INTEGER
ROUTINE take_value(stream:FILE; value:INTEGER) FROM LIB
ROUTINE row_number:INTEGER VAR captured:INTEGER BEGIN
  captured=TRUNC(cursor)
  cursor=2.75
  visits=visits+1
  PAUSE
  RETURN captured
END row_number
ROUTINE column_number:INTEGER BEGIN
  visits=visits+1
  PAUSE
  RETURN 2
END column_number
BEGIN
  visits=0
  cursor=(supplied AND 255)/256.0+{offset}
  {body}
  IF visits<>2 THEN result=unused ENDIF
END CHILD"""
        library = """PROGRAM LIB
ROUTINE take_value(stream:FILE; value:INTEGER) BEGIN READ stream(value) END take_value
BEGIN END LIB"""
        read = """OPEN FILE bank[1,2]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  READ bank[row_number(),column_number()](result)
  CLOSE FILE bank[1,2]
  CLOSE FILE bank[2,2]"""
        query = """OPEN FILE bank[2,1]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  available=BYTES_LEFT(bank[column_number()][row_number()])
  IF available=4 THEN
    result=41
  ELSE
    IF available=8 THEN result=73 ELSE result=unused ENDIF
  ENDIF
  CLOSE FILE bank[2,1]
  CLOSE FILE bank[2,2]"""
        output = """counts[1,2]=77
  counts[2,2]=77
  OPEN FILE handle('RB','first')
  BYTES_AHEAD(handle,counts[row_number(),column_number()],status)
  IF (status=0) AND (counts[1,2]=4) AND (counts[2,2]=77) THEN
    result=41
  ELSE
    IF (status=0) AND (counts[1,2]=77) AND (counts[2,2]=4) THEN result=73 ELSE result=unused ENDIF
  ENDIF
  CLOSE FILE handle"""
        files = {'first': {'hex': '29000000'}, 'second': {'hex': '4900000001000000'}}

        def run(body, supplied, offset='1.5'):
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            child = template.format(body=body, offset=offset)
            return self.prepare([('MAIN', main), ('CHILD', child), ('LIB', library)], variables=values, files=files)

        borrowed = read.replace('READ bank[row_number(),column_number()](result)',
                                'take_value(bank[row_number(),column_number()],result)')
        for operation, body in (('read', read), ('query', query), ('output', output), ('borrowed', borrowed)):
            for supplied, expected in ((64, 41), (192, 73)):
                with self.subTest(operation=operation, supplied=supplied):
                    report, result = run(body, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['RESULT'], expected)
                    self.assertEqual(actual['VISITS'], 2)
                    self.assertEqual(actual['CURSOR'], 2.75)
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)

        report, result = run(read, 64, offset='0.5')
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 0', result['error']['message'])

        report, result = run(read, 192, offset='0.5')
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 41)

    def test_file_outputs_keep_nested_record_addresses_across_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
  {second}
END MAIN"""
        template = """PROGRAM CHILD
TYPE row_t=STRUCTURE counts:ARRAY[2] OF INTEGER names:ARRAY[2] OF STRING[20] ENDSTRUCTURE
VAR rows:ARRAY[2] OF row_t states:ARRAY[2] OF INTEGER handle:FILE
    cursor:REAL supplied,result,visits,unused,status,total:INTEGER dest:STRING[16]
ROUTINE row_number:INTEGER VAR captured:INTEGER BEGIN
  captured=TRUNC(cursor)
  visits=visits+1
  PAUSE
  RETURN captured
END row_number
ROUTINE column_number:INTEGER BEGIN
  cursor=2.75
  dest='changed'
  rows[1].counts[1]=55
  visits=visits+1
  PAUSE
  RETURN 2
END column_number
BEGIN
  visits=0
  dest='original'
  cursor=(supplied AND 255)/256.0+{offset}
  rows[1].counts[2]=77
  rows[2].counts[2]=77
  {body}
  IF visits<>{visits} THEN result=unused ENDIF
END CHILD"""
        count = """OPEN FILE handle('RB','source')
  BYTES_AHEAD(handle,rows[row_number()].counts[column_number()],status)
  IF status<>0 THEN result=unused ENDIF
  CLOSE FILE handle"""
        copy = """COPY_FILE('source',dest,FALSE,FALSE,rows[row_number()].counts[column_number()])"""
        outcomes = """
  IF (rows[1].counts[2]={code}) AND (rows[2].counts[2]=77) THEN
    result=1
  ELSE
    IF (rows[1].counts[2]=77) AND (rows[2].counts[2]={code}) THEN result=2 ELSE result=unused ENDIF
  ENDIF"""
        listing = """rows[1].names[1]='first'
  rows[2].names[1]='second'
  states[1]=77
  FILE_LIST('jobs/*.kl',0,3,rows[TRUNC(cursor)].names,total,states[column_number()])
  IF (total<>1) OR (states[1]<>77) OR (states[2]<>0) THEN result=unused ENDIF
  IF (rows[1].names[1]='a.kl') AND (rows[2].names[1]='second') THEN
    result=1
  ELSE
    IF (rows[1].names[1]='first') AND (rows[2].names[1]='a.kl') THEN result=2 ELSE result=unused ENDIF
  ENDIF"""
        files = {'source': {'hex': '29000000'}, 'jobs/a.kl': 'a'}

        def run(body, supplied, *, visits=2, offset='1.5'):
            second = "WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" if visits == 2 else ''
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            child = template.format(offset=offset, body=body, visits=visits)
            return self.prepare([('MAIN', main.format(second=second)), ('CHILD', child)],
                                variables=values, files=files)

        count += outcomes.format(code=4)
        for operation, body, visits in (('count', count, 2), ('copy', copy + outcomes.format(code=0), 2),
                                         ('listing', listing, 1)):
            for supplied, expected in ((64, 1), (192, 2)):
                with self.subTest(operation=operation, supplied=supplied):
                    report, result = run(body, supplied, visits=visits)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['RESULT'], actual['VISITS'], actual['CURSOR']), (expected, visits, 2.75))
                    self.assertEqual(actual['ROWS'][0]['COUNTS'][0], 55)
                    if operation == 'copy':
                        self.assertEqual(result['context']['files']['original'], files['source'])
                        self.assertNotIn('changed', result['context']['files'])
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * visits)

        for supplied, status in ((64, 'failed'), (192, 'completed')):
            report, result = run(count, supplied, offset='0.5')
            self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], status, result['error'])
            if status == 'failed':
                self.assertIn('Array index 0', result['error']['message'])
            else:
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 1)

    def test_rounded_file_query_index_survives_a_later_pausing_index(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2,2] OF FILE cursor:REAL supplied,available,outcome,unused:INTEGER missing:BOOLEAN
ROUTINE column_number:INTEGER
BEGIN
  cursor=2.75
  PAUSE
  RETURN 2
END column_number
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  {body}
END CHILD
"""
        lengths = """OPEN FILE bank[1,2]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  available=BYTES_LEFT(bank[TRUNC(cursor)][column_number()])
  IF available=4 THEN
    outcome=1
  ELSE
    IF available=6 THEN outcome=2 ELSE outcome=unused ENDIF
  ENDIF
  CLOSE FILE bank[1,2]
  CLOSE FILE bank[2,2]"""
        initialization = """OPEN FILE bank[2,2]('RB','second')
  missing=UNINIT(bank[TRUNC(cursor)][column_number()])
  IF missing THEN outcome=1 ELSE outcome=2 ENDIF
  CLOSE FILE bank[2,2]"""
        for query, body in (('BYTES_LEFT', lengths), ('UNINIT', initialization)):
            for supplied, outcome in ((64, 1), (192, 2)):
                with self.subTest(query=query, outcome=outcome):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', child.format(body=body))],
                        variables=values, files={'first': 'ABCD', 'second': 'ABCDEF'},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], outcome)
                    self.assertEqual(actual['CURSOR'], 2.75)

    def test_rounded_file_query_keeps_scalar_expression_operands_across_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  {more}
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2,2] OF FILE target:FILE cursor:REAL supplied,prefix,value,outcome,unused:INTEGER
ROUTINE column_number:INTEGER
BEGIN
  prefix=50
  cursor=2.75
  PAUSE
  RETURN 2
END column_number
ROUTINE following:INTEGER
BEGIN
  prefix=90
  PAUSE
  RETURN 1
END following
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  prefix=10
  {body}
END CHILD
"""
        arithmetic = """OPEN FILE bank[1,2]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  value=prefix+BYTES_LEFT(bank[TRUNC(cursor)][column_number()])+following()
  IF value=15 THEN
    outcome=1
  ELSE
    IF value=17 THEN outcome=2 ELSE outcome=unused ENDIF
  ENDIF
  CLOSE FILE bank[1,2]
  CLOSE FILE bank[2,2]"""
        condition = """OPEN FILE bank[2,2]('RB','second')
  IF FALSE AND (BYTES_LEFT(bank[TRUNC(cursor)][following()])=4) THEN
    outcome=unused
  ENDIF
  IF TRUE AND NOT UNINIT(bank[TRUNC(cursor)][column_number()]) THEN
    outcome=2
  ELSE
    outcome=1
  ENDIF
  CLOSE FILE bank[2,2]"""
        write = """OPEN FILE bank[1,2]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  OPEN FILE target('WB','answer')
  WRITE target((prefix+BYTES_LEFT(bank[TRUNC(cursor)][column_number()]))::4)
  CLOSE FILE target
  CLOSE FILE bank[1,2]
  CLOSE FILE bank[2,2]"""
        for mode, body, more, final_prefix in (
            ('arithmetic', arithmetic, "WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)", 90),
            ('condition', condition, '', 50),
            ('write', write, '', 50),
        ):
            for supplied, outcome in ((64, 1), (192, 2)):
                with self.subTest(mode=mode, outcome=outcome):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main.format(more=more)), ('CHILD', child.format(body=body))],
                        variables=values, files={'first': 'ABCD', 'second': 'ABCDEF'},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    pauses = 2 if more else 1
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['PREFIX'], final_prefix)
                    if mode == 'write':
                        self.assertEqual(result['context']['files']['answer']['hex'],
                                         '0e000000' if outcome == 1 else '10000000')
                    else:
                        self.assertEqual(actual['OUTCOME'], outcome)
                        if mode == 'arithmetic':
                            self.assertEqual(actual['VALUE'], 15 if outcome == 1 else 17)

    def test_file_query_results_reach_scalar_calls_and_select_after_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2,2] OF FILE cursor:REAL supplied,preset,live,total,outcome,unused,s:INTEGER
ROUTINE combine(original:INTEGER; copied:INTEGER; amount:INTEGER; extra:INTEGER):INTEGER FROM LIB
ROUTINE column_number:INTEGER
BEGIN
  preset=40
  cursor=2.75
  PAUSE
  RETURN 2
END column_number
ROUTINE following:INTEGER
BEGIN
  live=9
  preset=90
  {later_effect}
  PAUSE
  RETURN 100
END following
ROUTINE record_seen(ready:BOOLEAN; extra:INTEGER; destination:INTEGER)
BEGIN
  IF extra=100 THEN
    IF ready THEN destination=2 ELSE destination=1 ENDIF
  ELSE
    destination=unused
  ENDIF
END record_seen
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  live=7
  preset=4
  {body}
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE combine(original:INTEGER; copied:INTEGER; amount:INTEGER; extra:INTEGER):INTEGER
BEGIN
  RETURN original+copied+amount+extra
END combine
BEGIN
END LIB
"""
        numeric = """OPEN FILE bank[1,2]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  total=combine(live,preset+1,BYTES_LEFT(bank[TRUNC(cursor)][column_number()])+1,following())
  IF total=119 THEN
    outcome=1
  ELSE
    IF total=121 THEN outcome=2 ELSE outcome=unused ENDIF
  ENDIF
  CLOSE FILE bank[1,2]
  CLOSE FILE bank[2,2]"""
        boolean = """OPEN FILE bank[2,2]('RB','second')
  record_seen(NOT UNINIT(bank[TRUNC(cursor)][column_number()]),following(),outcome)"""
        selection = """OPEN FILE bank[1,2]('RB','first')
  OPEN FILE bank[2,2]('RB','second')
  SELECT BYTES_LEFT(bank[TRUNC(cursor)][column_number()])*2+following() OF
    CASE(108): outcome=1
    CASE(112): outcome=2
    ELSE: outcome=unused
  ENDSELECT
  CLOSE FILE bank[1,2]
  CLOSE FILE bank[2,2]"""
        for mode, body, later_effect in (
            ('function', numeric, 'SET_FILE_POS(bank[1,2],3,s) SET_FILE_POS(bank[2,2],5,s)'),
            ('procedure', boolean, 'CLOSE FILE bank[2,2]'),
            ('select', selection, 'SET_FILE_POS(bank[1,2],3,s) SET_FILE_POS(bank[2,2],5,s)'),
        ):
            for supplied, outcome in ((64, 1), (192, 2)):
                with self.subTest(mode=mode, outcome=outcome):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    source = child.format(body=body, later_effect=later_effect)
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', source), ('LIB', library)],
                        variables=values, files={'first': 'ABCD', 'second': 'ABCDEF'},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], outcome)
                    self.assertEqual(actual['LIVE'], 9)
                    self.assertEqual(actual['PRESET'], 90)
                    if mode == 'function':
                        self.assertEqual(actual['TOTAL'], 119 if outcome == 1 else 121)

    def test_file_queries_keep_select_value_and_first_match_through_label_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2,2] OF FILE cursor:REAL supplied,visits,outcome,s,unused:INTEGER
ROUTINE column_number:INTEGER
BEGIN
  visits=visits*10+1
  cursor=2.75
  PAUSE
  RETURN 2
END column_number
ROUTINE next_label:INTEGER
BEGIN
  visits=visits*10+2
  cursor=1.75
  {effect}
  PAUSE
  RETURN {label}
END next_label
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  visits=0
  {setup}
  {body}
  {cleanup}
END CHILD
"""
        selector = """SELECT BYTES_LEFT(bank[TRUNC(cursor)][column_number()]) OF
    CASE(4): outcome=1
    CASE(next_label(),4): outcome=2
    ELSE: outcome=unused
  ENDSELECT"""
        label = """SELECT 6 OF
    CASE(4): outcome=unused
    CASE(BYTES_LEFT(bank[TRUNC(cursor)][column_number()])+next_label()): outcome=2
    CASE(6): outcome=1
    ELSE: outcome=unused
  ENDSELECT"""
        boolean_label = """SELECT TRUE OF
    CASE(NOT UNINIT(bank[TRUNC(cursor)][column_number()])): outcome=2
    CASE(next_label()=0): outcome=1
    ELSE: outcome=unused
  ENDSELECT"""
        for mode, body, label_value in (('selector', selector, 6), ('label', label, 0), ('boolean', boolean_label, 0)):
            setup = "OPEN FILE bank[2,2]('RB','second')"
            if mode == 'boolean':
                effect, cleanup = 'CLOSE FILE bank[2,2]', ''
            else:
                setup = "OPEN FILE bank[1,2]('RB','first') " + setup
                effect = 'SET_FILE_POS(bank[1,2],3,s) SET_FILE_POS(bank[2,2],5,s)'
                cleanup = 'CLOSE FILE bank[1,2] CLOSE FILE bank[2,2]'
            source = child.format(body=body, label=label_value, setup=setup, effect=effect, cleanup=cleanup)
            for supplied, outcome in ((64, 1), (192, 2)):
                with self.subTest(mode=mode, outcome=outcome):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', source)],
                        variables=values, files={'first': 'ABCD', 'second': 'ABCDEF'},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], outcome)
                    self.assertEqual(actual['VISITS'], 12)
                    self.assertEqual(actual['CURSOR'], 1.75)
                    if mode == 'boolean':
                        self.assertFalse(actual['BANK'][1][1]['open'])
                    else:
                        self.assertEqual((actual['BANK'][0][1]['position'], actual['BANK'][1][1]['position']), (3, 5))

    def test_bounded_case_labels_preserve_first_match_through_later_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR stream:FILE supplied,selector,label_value,visits,outcome,unused,tail,tail_seen:INTEGER
ROUTINE first_label:INTEGER
BEGIN
  visits=1
  PAUSE
  RETURN {label_result}
END first_label
ROUTINE later_label:INTEGER
BEGIN
  visits=visits*10+2
  selector=99
  PAUSE
  RETURN BYTES_LEFT(stream)
END later_label
BEGIN
  visits=0
  selector=5
  OPEN FILE stream('RO','data')
  {setup}
  SELECT selector{offset} OF
    CASE({first}):
      PAUSE
      IF (selector=99) AND (visits=12){match_guard} THEN outcome=1 ELSE outcome=unused ENDIF
    CASE(later_label(){offset}):
      PAUSE
      IF (selector=99) AND (visits=12){miss_guard} THEN outcome=2 ELSE outcome=unused ENDIF
      {tail_read}
    ELSE: outcome=unused
  ENDSELECT
  CLOSE FILE stream
END CHILD
"""
        callback = dict(setup='', first='first_label()+0', match_guard='', miss_guard='', offset='', tail_read='')
        variable = dict(callback, setup='label_value={expression} visits=1 PAUSE', first='label_value',
                        match_guard=' AND (label_value=5)', miss_guard=' AND (label_value=4)')
        wide_variable = dict(variable, miss_guard=' AND (label_value<>5)',
                             tail_read='IF label_value=1027 THEN tail_seen=tail ENDIF')
        cases = (
            ('routine', callback, 1, ((1, 1), (0, 2))),
            ('variable', variable, 1, ((1, 1), (0, 2))),
            ('wide-routine', callback, 1023, ((1, 1), (512, 2))),
            ('wide-variable', wide_variable, 1023, ((1, 1), (0, 2), (1023, 2))),
            ('fractional-selector', dict(callback, offset='+0.5'), 1023, ((1, 2),)),
        )
        for mode, arguments, mask, inputs in cases:
            expression = f'(supplied AND {mask})+4'
            source = child.format(label_result=expression,
                                  **dict(arguments, setup=arguments['setup'].format(expression=expression)))
            for supplied, outcome in inputs:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                              dict(program='CHILD', path='TAIL', type='INTEGER', value=45)]
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', source)], variables=values, files={'data': 'ABCDE'},
                    )
                    expected = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
                    if arguments['tail_read']:
                        expected.append(('variable', 'CHILD', 'TAIL', 'conditional'))
                    self.assert_inputs(report, expected)
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['OUTCOME'], actual['SELECTOR'], actual['VISITS']), (outcome, 99, 12))
                    if supplied == 1023:
                        self.assertEqual(actual['TAIL_SEEN'], 45)

        source = child.format(label_result='supplied', **callback)
        for supplied, outcome in ((5, 1), (-2147483648, 2), (2147483646, 2)):
            with self.subTest(mode='declared-integer-range', supplied=supplied):
                values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare(
                    [('MAIN', main), ('CHILD', source)], variables=values, files={'data': 'ABCDE'},
                )
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['OUTCOME'], outcome)

    def test_computed_case_labels_refine_the_live_source_before_later_writes(self):
        child = """PROGRAM CHILD
VAR supplied,label_value,outcome,unused,edge,seen:INTEGER
ROUTINE rewrite:INTEGER
BEGIN
  label_value=99
  PAUSE
  RETURN 1
END rewrite
ROUTINE choose_later:INTEGER
BEGIN
  label_value=label_value+10
  PAUSE
  RETURN 5
END choose_later
BEGIN
  label_value=(supplied AND 1023)+4
  SELECT 5 OF
    CASE({first}):
      PAUSE
      IF label_value={hit} THEN outcome=1 ELSE outcome=unused ENDIF
    CASE({repeat}):
      PAUSE
      outcome=unused
    CASE(choose_later()):
      PAUSE
      IF label_value{miss} THEN outcome=2 ELSE outcome=unused ENDIF
      IF label_value=1037 THEN seen=edge ENDIF
    ELSE: outcome=unused
  ENDSELECT
END CHILD
"""
        cases = (
            ('offset', 'label_value+(1)', 0, 14),
            ('reversed', '11-(label_value-1)', 3, 17),
            ('signed', '-(-label_value)-1', 2, 16),
            ('effectful', 'label_value+rewrite()', 0, 109),
        )
        wait = "WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s) "
        for mode, expression, matching_input, hit in cases:
            effectful = mode == 'effectful'
            extra_cycles = 1 if effectful else 0
            main = ("PROGRAM MAIN VAR s:INTEGER BEGIN RUN_TASK('CHILD',0,FALSE,FALSE,0,s) "
                    + wait * (2 + extra_cycles) + "END MAIN")
            source = child.format(first=expression, repeat='0' if effectful else expression,
                                  hit=hit, miss='=109' if effectful else f'<>{hit}')
            inputs = (matching_input, 1) if effectful else (matching_input, 1, 1023)
            for supplied in inputs:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                              dict(program='CHILD', path='EDGE', type='INTEGER', value=45)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=values)
                    expected = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
                    if not effectful:
                        expected.append(('variable', 'CHILD', 'EDGE', 'conditional'))
                    self.assert_inputs(report, expected)
                    self.assert_task_gaps(report, ['task-scheduling']
                                          + ['task-wait', 'task-continuation'] * (2 + extra_cycles))
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], 1 if supplied == matching_input else 2)
                    self.assertEqual(actual['LABEL_VALUE'], 109 if effectful else supplied + 14)
                    if supplied == 1023:
                        self.assertEqual(actual['SEEN'], 45)

    def test_bounded_select_snapshots_selector_before_pausing_labels_and_arms(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR stream:FILE supplied,selector,outcome,unused:INTEGER choose_run:BOOLEAN tag:STRING[5]
ROUTINE next_number:INTEGER
BEGIN
  {change_number}
  PAUSE
  RETURN BYTES_LEFT(stream)
END next_number
ROUTINE next_text:STRING
BEGIN
  tag='OTHER'
  PAUSE
  RETURN 'STOP'
END next_text
BEGIN
  OPEN FILE stream('RO','data')
  {body}
  CLOSE FILE stream
END CHILD
"""
        numeric = """selector={value}
  SELECT selector OF
    CASE(4):
      PAUSE
      IF selector={first_live} THEN outcome=1 ELSE outcome=unused ENDIF
    CASE(next_number(),4):
      PAUSE
      IF selector={second_live} THEN outcome=2 ELSE outcome=unused ENDIF
    ELSE: outcome=unused
  ENDSELECT"""
        text = """IF choose_run THEN tag='RUN' ELSE tag='STOP' ENDIF
  SELECT tag OF
    CASE('RUN'):
      PAUSE
      IF tag='OTHER' THEN outcome=1 ELSE outcome=unused ENDIF
    CASE(next_text(),'RUN'):
      PAUSE
      IF tag='OTHER' THEN outcome=2 ELSE outcome=unused ENDIF
    ELSE: outcome=unused
  ENDSELECT"""
        for mode, body, change in (
            ('changed', numeric.format(value='(supplied AND 1)+4', first_live=99, second_live=99), 'selector=99'),
            ('retained', numeric.format(value='(supplied AND 1)+4', first_live=4, second_live=5), ''),
            ('text', text, ''),
        ):
            for supplied, outcome in ((0, 1), (1, 2)):
                with self.subTest(mode=mode, outcome=outcome):
                    path, kind, value = ('CHOOSE_RUN', 'BOOLEAN', supplied == 0) if mode == 'text' else (
                        'SUPPLIED', 'INTEGER', supplied,
                    )
                    variables = [dict(program='CHILD', path=path, type=kind, value=value)]
                    source = child.format(body=body, change_number=change)
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', source)], variables=variables, files={'data': 'ABCDE'},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], outcome)
                    if mode == 'text':
                        self.assertEqual(actual['TAG'], 'OTHER')
                    else:
                        self.assertEqual(actual['SELECTOR'], 99 if mode == 'changed' else supplied + 4)

        unbounded = numeric.format(value='supplied', first_live=99, second_live=99)
        variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=5)]
        report, result = self.prepare(
            [('MAIN', main), ('CHILD', child.format(body=unbounded, change_number='selector=99'))],
            variables=variables, files={'data': 'ABCDE'},
        )
        self.assertIn('condition-source', [item['code'] for item in report['unresolved']])
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['OUTCOME'], 2)

    def test_additive_selectors_refine_the_source_before_case_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,source,outcome,unused:INTEGER
ROUTINE rewrite:INTEGER
BEGIN
  source=99
  RETURN 1
END rewrite
ROUTINE later_label:INTEGER
BEGIN
  {update}
  PAUSE
  RETURN 6
END later_label
BEGIN
  source=(supplied AND 1)+4
  SELECT {expression} OF
    CASE({first}):
      PAUSE
      IF source={first_live} THEN outcome=1 ELSE outcome=unused ENDIF
    CASE(later_label()):
      PAUSE
      IF source={second_live} THEN outcome=2 ELSE outcome=unused ENDIF
    ELSE: outcome=unused
  ENDSELECT
END CHILD
"""
        cases = (
            ('offset', 'source+1', 5, '', 4, 5),
            ('reflected', '11-source', 7, 'source=source+10', 14, 15),
            ('effectful', 'source+rewrite()', 5, '', 99, 99),
        )
        for mode, expression, first, update, first_live, second_live in cases:
            source = child.format(expression=expression, first=first, update=update,
                                  first_live=first_live, second_live=second_live)
            for supplied, live in ((0, first_live), (1, second_live)):
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=values)
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['OUTCOME'], actual['SOURCE']), (supplied + 1, live))

    def test_caller_select_refines_wide_additive_selector_before_wait(self):
        main = """PROGRAM MAIN
VAR supplied,source,outcome,unused,s:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  SELECT 11-source OF
    CASE(7): IF source=4 THEN outcome=1 ELSE outcome=unused ENDIF
    CASE(6): IF source=5 THEN outcome=2 ELSE outcome=unused ENDIF
    ELSE: IF source>5 THEN outcome=3 ELSE outcome=unused ENDIF
  ENDSELECT
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        for supplied, outcome in ((0, 1), (1, 2), (1023, 3)):
            with self.subTest(supplied=supplied):
                values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=values)
                self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['OUTCOME'], outcome)

    def test_bounded_select_prepares_common_pause_wait_after_launch_and_resume(self):
        prepare = """SELECT 11-source OF
    CASE(7): wanted=source-2
    CASE(6): wanted=source-3
    CASE(6): wanted=unused
    ELSE: IF source>5 THEN wanted=2 ELSE wanted=unused ENDIF
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[wanted]"""
        main = f"""PROGRAM MAIN
VAR supplied,source,wanted,published,before,after,unused,bad,s:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {prepare}
  before=published
  CONT_TASK('CHILD',s)
  {prepare}
  after=published
  IF (before<>21) OR (after<>42) THEN bad=unused ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
  SET_VAR(entry,'MAIN','published',42,s)
  PAUSE
END CHILD
"""
        for supplied in (0, 1, 1023):
            with self.subTest(supplied=supplied):
                values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=values)
                self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                self.assertEqual(result['status'], 'completed', result['error'])
                actual = result['programs']['MAIN']['values']
                self.assertEqual((actual['WANTED'], actual['BEFORE'], actual['AFTER']), (2, 21, 42))

    def test_repeat_private_data_snapshots_prepare_numbered_pause_wait(self):
        main = """PROGRAM MAIN
TYPE row_t=STRUCTURE limit:INTEGER spare:INTEGER ENDSTRUCTURE
VAR source:{schema}
    supplied,slot,axis,turns,wanted,published,seen,unused,s:INTEGER
BEGIN
  slot=(supplied AND 1)+{offset}
  axis=2-(supplied AND 1)
  {seed}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  turns=0
  REPEAT
    turns=turns+1
    IF turns=2 THEN
      slot=99
      {overwrite}
    ENDIF
  UNTIL (turns>=2) AND ({condition})
  wanted=turns
  WAIT FOR PAUSE PROGRAM[wanted]
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        seed_records = """source[1].limit=1 source[2].limit=2
  FOR source[1].spare=2 TO 1 DO ENDFOR
  FOR source[2].spare=2 TO 1 DO ENDFOR"""
        cases = (
            ('record', 'ARRAY[2] OF row_t', seed_records,
             'source[1].limit=99 source[2].limit=99',
             '(EVAL(source[slot]).limit<=turns) OR (EVAL(source[slot]).spare=0)'),
            ('row', 'ARRAY[2,2] OF INTEGER',
             'source[1,1]=1 source[1,2]=2 source[2,1]=2 source[2,2]=1',
             'source[1,2]=99 source[2,1]=99',
             '(EVAL(source[slot])[axis]<=turns) OR (EVAL(source[slot])[99]=0)'),
            ('nested', 'ARRAY[2] OF row_t', seed_records,
             'source[1].limit=99 source[2].limit=99',
             'EVAL(EVAL(source)[slot]).limit<=turns'),
        )
        for name, schema, seed, overwrite, condition in cases:
            for supplied, offset in ((0, 1), (1, 1), (1, 2)):
                with self.subTest(name=name, supplied=supplied, offset=offset):
                    source = main.format(schema=schema, seed=seed, overwrite=overwrite,
                                         offset=offset, condition=condition)
                    variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=variables)
                    actual = result['programs']['MAIN']['values']
                    if offset == 2:
                        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                        self.assertEqual(result['status'], 'failed')
                        self.assertEqual(actual['TURNS'], 1)
                        continue
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual((actual['TURNS'], actual['WANTED'], actual['SEEN']), (2, 2, 21))
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])

    def test_numbered_pause_wait_reads_private_data_snapshots(self):
        main = """PROGRAM MAIN
TYPE row_t=STRUCTURE number:INTEGER spare:INTEGER ENDSTRUCTURE
VAR records:ARRAY[2] OF row_t grid:ARRAY[2,2] OF INTEGER
    supplied,slot,axis,published,seen,unused,s:INTEGER
BEGIN
  slot=(supplied AND 1)+1
  axis=3-slot
  records[1].number=2 records[1].spare=0
  records[2].number=2 records[2].spare=0
  grid[1,1]=2 grid[1,2]=2 grid[2,1]=2 grid[2,2]=2
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[{selector}]
  WAIT FOR PAUSE PROGRAM[{selector}]
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  {shared_write}
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        cases = (
            ('record', 'EVAL(records[slot]).number', ''),
            ('nested-row', 'EVAL(EVAL(grid)[slot])[axis]', ''),
            ('shared-member', 'EVAL(records[slot]).number', "SET_VAR(entry,'MAIN','records[1].spare',17,s)"),
        )
        for name, selector, shared_write in cases:
            with self.subTest(name=name):
                source = main.format(selector=selector)
                target = child.format(shared_write=shared_write)
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=0)]
                report, result = self.prepare([('MAIN', source), ('CHILD', target)], variables=variables)
                self.assertEqual(result['status'], 'completed', result['error'])
                actual = result['programs']['MAIN']['values']
                self.assertEqual(actual['SEEN'], 21)
                if shared_write:
                    self.assertEqual(actual['RECORDS'][0]['SPARE'], 17)
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                else:
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-wait', 'task-continuation'])

    def test_computed_data_eval_snapshots_at_task_handoffs(self):
        types = 'TYPE row_t=STRUCTURE number:INTEGER spare:INTEGER ENDSTRUCTURE'
        main = """PROGRAM MAIN
{types}
VAR source:row_t supplied,slot,turns,published,seen,unused,s:INTEGER
{routine}
BEGIN
  source.number={number} source.spare=0 slot=(supplied AND 1)+1
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {preparation}
  {waits}
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  {shared_write}
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        library = f"""PROGRAM LIB
{types}
VAR seed:INTEGER
ROUTINE make_bank(item:row_t):ARRAY OF row_t
VAR bank:ARRAY[2] OF row_t
BEGIN
  bank[1]=item bank[2]=item
  bank[2].spare=seed
  RETURN bank
END make_bank
BEGIN END LIB
"""
        reader = 'ROUTINE snapshot(item:row_t):row_t BEGIN RETURN item END snapshot'
        writer = 'ROUTINE snapshot(item:row_t):row_t BEGIN item.spare=19 RETURN item END snapshot'
        suspender = 'ROUTINE snapshot(item:row_t):row_t BEGIN PAUSE RETURN item END snapshot'
        repeat_builder = """ROUTINE snapshot(item:row_t):row_t
VAR saved:row_t turns:INTEGER
BEGIN
  saved=item turns=0
  REPEAT
    turns=turns+1
    IF turns=2 THEN saved.number=99 ENDIF
  UNTIL (turns>=2) AND (EVAL(saved).number=item.number)
  saved.number=item.number+turns-2
  RETURN saved
END snapshot
"""
        external = 'ROUTINE make_bank(item:row_t):ARRAY OF row_t FROM LIB'
        path_builder = """ROUTINE make_route(item:row_t):route_t
VAR route:route_t status:INTEGER
BEGIN
  APPEND_NODE(route,item,status)
  RETURN route
END make_route
"""
        cases = (
            ('record', reader, 'EVAL(snapshot(source)).number', False, True, ''),
            ('value-copy', writer, 'EVAL(snapshot((source))).number', False, False, ''),
            ('nested-value', reader, 'EVAL(snapshot(EVAL(source))).number', False, False, ''),
            ('repeat-builder', repeat_builder, 'EVAL(snapshot(source)).number', False, False, ''),
            ('bank-row', external, 'EVAL(make_bank(source)[slot]).number', True, True, ''),
            ('bank', external, 'EVAL(make_bank(source))[slot].number', True, False, ''),
            ('path-record', path_builder, 'EVAL(make_route(source)[1]).number', False, False, ''),
            ('caller-write', writer, 'EVAL(snapshot(source)).number', False, False, ''),
            ('shared-read', reader, 'EVAL(snapshot(source)).number', False, False,
             "SET_VAR(entry,'MAIN','source.spare',17,s)"),
            ('suspending-call', suspender, 'EVAL(snapshot(source)).number', False, False, ''),
            ('invalid-axis', external, 'EVAL(make_bank(source)[slot+1]).number', True, False, ''),
        )
        for name, routine, selector, linked, repeat, shared_write in cases:
            with self.subTest(name=name):
                number = 3 if linked else 2
                preparation = (f'turns=0 REPEAT turns=turns+1 IF turns=2 THEN source.number=99 ENDIF '
                               f'UNTIL (turns>=2) AND ({selector}={number})') if repeat else ''
                wait = f'WAIT FOR PAUSE PROGRAM[{number if repeat else selector}]'
                source = main.format(types=types + ' route_t=PATH NODEDATA=row_t', routine=routine,
                                     number=number, preparation=preparation, waits=wait if repeat else f'{wait} {wait}')
                sources = [('MAIN', source)]
                if linked:
                    sources.append(('LIB', library))
                sources.append(('CHILD', child.format(shared_write=shared_write)))
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=1)]
                if linked:
                    variables.append(dict(program='LIB', path='SEED', type='INTEGER', value=12))
                unsafe = name in ('caller-write', 'shared-read', 'suspending-call', 'invalid-axis')
                report, result = self.prepare(sources, variables=variables, replay=name != 'suspending-call')
                if unsafe:
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                if name == 'suspending-call':
                    continue
                if name == 'invalid-axis':
                    self.assertEqual(result['status'], 'failed')
                    continue
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['SEEN'], 21)
                self.assertEqual(values['SOURCE']['SPARE'], {'caller-write': 19, 'shared-read': 17}.get(name, 0))
                if repeat:
                    self.assertEqual((values['TURNS'], values['SOURCE']['NUMBER']), (2, 99))
                if not unsafe:
                    self.assert_inputs(report, [('variable', entry['program'], entry['path'], 'required')
                                                for entry in variables])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * (1 if repeat else 2)
                                          + ['task-continuation'])

    def test_snapshot_metadata_at_numbered_task_handoffs(self):
        main = """PROGRAM MAIN
TYPE row_t=STRUCTURE payload:INTEGER spare:INTEGER ENDSTRUCTURE
VAR records:ARRAY[2] OF row_t grid:ARRAY[2,3] OF INTEGER vectors:ARRAY[2] OF VECTOR
    supplied,slot,axis,turns,published,seen,unused,s:INTEGER
BEGIN
  slot=(supplied AND 1)+1
  axis=slot
  records[1].payload=11 records[2].payload=22
  FOR records[1].spare=2 TO 1 DO ENDFOR
  FOR records[2].spare=2 TO 1 DO ENDFOR
  grid[1,1]=1 grid[1,2]=2 grid[1,3]=3
  grid[2,1]=4 grid[2,2]=5
  FOR grid[2,3]=2 TO 1 DO ENDFOR
  vectors[1]=VEC(1,2,3) vectors[2]=VEC(4,5,6)
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {preparation}
  {waits}
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        cases = (
            ('field-uninit', 'UNINIT(EVAL(records)[slot].spare)', '2'),
            ('capture-uninit', 'EVAL(UNINIT(EVAL(records)[slot].spare))', '2'),
            ('record-uninit', '(NOT UNINIT(EVAL(vectors)[slot])) OR UNINIT(EVAL(records)[99].spare)', '2'),
            ('short-circuit-axis', '(ARRAY_LEN(EVAL(grid)[slot])=3) OR (ARRAY_LEN(EVAL(grid),99)=1)', '2'),
            ('row-length', None, 'ARRAY_LEN(EVAL(grid)[slot])-1'),
            ('dynamic-axis', None, 'ARRAY_LEN(EVAL(grid),axis)-axis+1'),
            ('capture-axis-length', None, 'EVAL(ARRAY_LEN(EVAL(grid),axis))-axis+1'),
            ('length-as-subscript', None, 'EVAL(grid)[ARRAY_LEN(EVAL(records)),2]-3'),
            ('first-axis', None, 'ARRAY_LEN(EVAL(grid))'),
            ('invalid-axis', None, 'ARRAY_LEN(EVAL(grid),axis+1)'),
        )
        for name, condition, selector in cases:
            for supplied in (1,) if name == 'invalid-axis' else (0, 1):
                with self.subTest(name=name, supplied=supplied):
                    preparation = ('turns=0 REPEAT turns=turns+1 '
                                   'IF turns=2 THEN records[1].spare=3 records[2].spare=4 ENDIF '
                                   f'UNTIL (turns>=2) AND ({condition})') if condition else ''
                    wait = f'WAIT FOR PAUSE PROGRAM[{selector}]'
                    source = main.format(preparation=preparation, waits=wait if condition else f'{wait} {wait}')
                    variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=variables)
                    if name == 'invalid-axis':
                        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                        self.assertEqual(result['status'], 'failed')
                        self.assertIn('ARRAY_LEN dimension 3 outside 1..2', result['error']['message'])
                        continue
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual(values['SEEN'], 21)
                    if condition:
                        self.assertEqual(values['TURNS'], 2)
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * (1 if condition else 2)
                                          + ['task-continuation'])

    def test_path_snapshots_at_numbered_task_handoffs(self):
        main = """PROGRAM MAIN
TYPE step_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE task_no:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=step_t PATHHEADER=header_t
VAR routes:ARRAY[2] OF route_t supplied,slot,turns,published,seen,unused,s:INTEGER
ROUTINE local_route:route_t
VAR route:route_t status:INTEGER
BEGIN
  route.task_no=2
  APPEND_NODE(route,status)
  route[1].amount=7
  RETURN route
END local_route
ROUTINE empty_route:route_t
VAR route:route_t
BEGIN
  route.task_no=17
  RETURN route
END empty_route
BEGIN
  slot=(supplied AND 1)+1
  routes[1].task_no=2 routes[2].task_no=2
  APPEND_NODE(routes[1],s)
  APPEND_NODE(routes[2],s)
  APPEND_NODE(routes[2],s)
  routes[1,1].amount=7 routes[2,1].amount=7 routes[2,2].amount=10
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {preparation}
  {waits}
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  {shared_write}
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        cases = (
            ('selected-route', '(PATH_LEN(EVAL(routes[slot]))>0) AND '
             '((EVAL(routes[slot])[1].amount=7) OR (EVAL(routes[slot])[99].amount=0))', '2'),
            ('nested-route', 'PATH_LEN(EVAL(EVAL(routes)[slot]))>0', '2'),
            ('bank-length', None, 'ARRAY_LEN(EVAL(routes))'),
            ('route-length', None, 'PATH_LEN(EVAL(routes)[slot])-slot+2'),
            ('node-size', None, 'NODE_SIZE(EVAL(routes)[slot]) DIV 2'),
            ('header', None, 'EVAL(routes[slot])[0].task_no'),
            ('implicit-header', None, 'EVAL(EVAL(routes)[slot].task_no)'),
            ('computed', None, 'PATH_LEN(EVAL(local_route()))+1'),
            ('empty', None, 'PATH_LEN(EVAL(empty_route()))+2'),
            ('shared-route', None, 'PATH_LEN(EVAL(routes)[slot])-slot+2'),
            ('invalid-node', None, 'EVAL(routes[slot])[slot+1].amount'),
        )
        for name, condition, selector in cases:
            for supplied in (0,) if name in ('invalid-node', 'shared-route') else (0, 1):
                with self.subTest(name=name, supplied=supplied):
                    preparation = ('turns=0 REPEAT turns=turns+1 IF turns=2 THEN slot=99 ENDIF '
                                   f'UNTIL (turns>=2) AND ({condition})') if condition else ''
                    wait = f'WAIT FOR PAUSE PROGRAM[{selector}]'
                    source = main.format(preparation=preparation, waits=wait if condition else f'{wait} {wait}')
                    shared_write = ("SET_VAR(entry,'MAIN','routes[1][1].amount',17,s)"
                                    if name == 'shared-route' else '')
                    variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', source), ('CHILD', child.format(shared_write=shared_write))], variables=variables)
                    if name in ('invalid-node', 'shared-route'):
                        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                    if name == 'invalid-node':
                        self.assertEqual(result['status'], 'failed')
                        continue
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['MAIN']['values']
                    self.assertEqual(values['SEEN'], 21)
                    if condition:
                        self.assertEqual((values['TURNS'], values['SLOT']), (2, 99))
                    if name == 'shared-route':
                        self.assertEqual(values['ROUTES'][0]['nodes'][0]['AMOUNT'], 17)
                    else:
                        self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                        self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * (1 if condition else 2)
                                              + ['task-continuation'])

    def test_queue_snapshots_at_numbered_task_handoffs(self):
        main = """PROGRAM MAIN
TYPE row_t=ARRAY[2] OF QUEUE_TYPE
     bank_t=ARRAY[2,2] OF QUEUE_TYPE
VAR bank:bank_t single:QUEUE_TYPE
    supplied,slot,turns,published,seen,unused,s:INTEGER
ROUTINE make_row:row_t
VAR row_data:row_t
BEGIN
  INIT_QUEUE(row_data[1])
  RETURN row_data
END make_row
ROUTINE forward_bank(items:bank_t):bank_t
BEGIN
  RETURN items
END forward_bank
ROUTINE reset(q:QUEUE_TYPE):QUEUE_TYPE
BEGIN
  INIT_QUEUE(q)
  RETURN q
END reset
BEGIN
  slot=(supplied AND 1)+1
  {seed}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {preparation}
  {waits}
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER replacement:QUEUE_TYPE
BEGIN
  {shared_write}
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        cases = (
            ('selected-row', '(NOT UNINIT(EVAL(bank[slot])[1])) AND '
             '(UNINIT(EVAL(bank[slot])[2]) OR UNINIT(EVAL(bank[slot])[99]))', '2'),
            ('nested-row', 'UNINIT(EVAL(EVAL(bank)[slot])[2])', '2'),
            ('scalar', 'EVAL(UNINIT(EVAL(single)))', '2'),
            ('restored', '(NOT UNINIT(EVAL(bank[slot,1]))) AND UNINIT(EVAL(bank[slot,2]))', '2'),
            ('built', '(NOT UNINIT(EVAL(make_row())[1])) AND UNINIT(EVAL(make_row())[2])', '2'),
            ('private-copy', 'NOT UNINIT(EVAL(reset((single))))', '2'),
            ('live-init', 'UNINIT(EVAL(bank[slot,2]))', '2'),
            ('row-length', None, 'ARRAY_LEN(EVAL(bank)[slot])'),
            ('prepare-init', None, 'ARRAY_LEN(EVAL(bank)[slot])'),
            ('forwarded', None, 'ARRAY_LEN(EVAL(forward_bank(EVAL(bank))),slot)'),
            ('shared-cell', None, 'ARRAY_LEN(EVAL(bank))'),
            ('shared-init', None, '2'),
            ('caller-write', 'NOT UNINIT(EVAL(reset(single)))', '2'),
            ('invalid-axis', None, 'ARRAY_LEN(EVAL(bank),slot+1)'),
        )
        for name, condition, selector in cases:
            with self.subTest(name=name):
                seed = 'INIT_QUEUE(bank[1,1]) INIT_QUEUE(bank[2,1])' if name != 'restored' else ''
                reinitialize = 'INIT_QUEUE(bank[slot,2]) ' if name == 'live-init' else ''
                preparation = ('turns=0 REPEAT turns=turns+1 '
                               f'IF turns=2 THEN {reinitialize}slot=99 ENDIF '
                               f'UNTIL (turns>=2) AND ({condition})') if condition else ''
                if name in ('prepare-init', 'shared-init'):
                    preparation = 'INIT_QUEUE(bank[slot,2])'
                wait = f'WAIT FOR PAUSE PROGRAM[{selector}]'
                source = main.format(seed=seed, preparation=preparation, waits=wait if condition else f'{wait} {wait}')
                shared_write = ("INIT_QUEUE(replacement) SET_VAR(entry,'MAIN','bank[1][2]',replacement,s)"
                                if name in ('shared-cell', 'shared-init') else '')
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=1)]
                if name == 'restored':
                    empty = dict(initialized=False, sequence=0, entries=[])
                    occupied = dict(initialized=True, sequence=4, entries=[[4, 8]])
                    variables.append(dict(program='MAIN', path='BANK', type=['ARRAY', [2, 2], ['QUEUE_TYPE'], 'BANK_T'],
                                          value=[[occupied, empty], [occupied, empty]]))
                report, result = self.prepare(
                    [('MAIN', source), ('CHILD', child.format(shared_write=shared_write))], variables=variables)
                unresolved = name in ('invalid-axis', 'shared-cell', 'shared-init', 'caller-write')
                if unresolved:
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                if name == 'invalid-axis':
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('ARRAY_LEN dimension 3 outside 1..2', result['error']['message'])
                    continue
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['SEEN'], 21)
                if condition:
                    self.assertEqual((values['TURNS'], values['SLOT']), (2, 99))
                if name in ('shared-cell', 'shared-init'):
                    self.assertTrue(values['BANK'][0][1]['initialized'])
                elif name == 'caller-write':
                    self.assertTrue(values['SINGLE']['initialized'])
                else:
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * (1 if condition else 2)
                                          + ['task-continuation'])
                if name == 'restored':
                    self.assertEqual(values['BANK'][1][0]['entries'], [[4, 8]])
                elif name == 'private-copy':
                    self.assertFalse(values['SINGLE']['initialized'])
                elif name in ('live-init', 'prepare-init'):
                    self.assertTrue(values['BANK'][1][1]['initialized'])

    def test_file_captures_at_numbered_task_handoffs(self):
        main = """PROGRAM MAIN
VAR bank:ARRAY[2,2] OF FILE supplied,slot,next_slot,turns,touches,published,seen,unused,s:INTEGER
ROUTINE counted:INTEGER
BEGIN
  touches=touches+1
  RETURN 2
END counted
BEGIN
  slot=(supplied AND 1)+1
  touches=0
  OPEN FILE bank[1,1]('RB','first')
  OPEN FILE bank[2,1]('RB','second')
  SET_FILE_POS(bank[1,1],2,s)
  SET_FILE_POS(bank[2,1],2,s)
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {preparation}
  {waits}
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CLOSE FILE bank[1,1]
  CLOSE FILE bank[2,1]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR stream:FILE entry,s:INTEGER
BEGIN
  OPEN FILE stream('RB','{name}')
  CLOSE FILE stream
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        cases = (
            ('selected-handle', 'GET_FILE_POS(EVAL(bank[slot,1]))=2', '2'),
            ('live-seek', 'GET_FILE_POS(EVAL(bank[slot,1]))=3', '2'),
            ('closed-handle', 'UNINIT(EVAL(bank[slot,2])) OR (GET_FILE_POS(EVAL(bank[slot,2]))=0)', '2'),
            ('row-length', None, 'ARRAY_LEN(EVAL(bank[slot]))'),
            ('nested-row', None, 'BYTES_LEFT(EVAL(EVAL(bank)[slot])[1])'),
            ('prepare-seek', None, 'BYTES_LEFT(EVAL(bank[slot,1]))-1'),
            ('prepare-seek-fixed', None, 'BYTES_LEFT(EVAL(bank[2,1]))-1'),
            ('prepare-seek-repeated', None, 'BYTES_LEFT(EVAL(bank[slot,1]))-1'),
            ('prepare-seek-between-waits', None, 'BYTES_LEFT(EVAL(bank[slot,1]))-1'),
            ('prepare-seek-nested', None, 'BYTES_LEFT(EVAL(bank[slot,1]))-1'),
            ('prepare-seek-invalid-later', None, 'BYTES_LEFT(EVAL(bank[slot,1]))-1'),
            ('prepare-seek-effectful-later', None, 'BYTES_LEFT(EVAL(bank[slot,1]))-1'),
            ('prepare-seek-unpaused-later', None, 'BYTES_LEFT(EVAL(bank[slot,1]))-1'),
            ('status', None, 'GET_FILE_POS(EVAL(bank)[slot,1])+IO_STATUS(EVAL(bank[slot,2]))'),
            ('out-of-bounds', None, 'GET_FILE_POS(EVAL(bank)[slot,3])'),
            ('same-endpoint', None, 'GET_FILE_POS(EVAL(bank[slot,1]))'),
        )
        files = {'first': 'abcd', 'second': 'efgh', 'other': 'ijkl'}
        for name, condition, selector in cases:
            with self.subTest(name=name):
                seek = 'SET_FILE_POS(bank[slot,1],3,s) ' if name == 'live-seek' else ''
                preparation = ('turns=0 REPEAT turns=turns+1 '
                               f'IF turns=2 THEN {seek}slot=99 ENDIF '
                               f'UNTIL (turns>=2) AND ({condition})') if condition else ''
                if name.startswith('prepare-seek') and name != 'prepare-seek-fixed':
                    preparation = 'SET_FILE_POS(bank[slot,1],1,s)'
                elif name == 'prepare-seek-fixed':
                    preparation = 'SET_FILE_POS(bank[2,1],1,s)'
                wait = f'WAIT FOR PAUSE PROGRAM[{selector}]'
                wait_count = 1 if condition or name == 'prepare-seek' else 2
                waits = ' '.join([wait] * wait_count)
                if name == 'prepare-seek-between-waits':
                    waits = (f'{wait} next_slot=slot SET_FILE_POS(bank[next_slot,1],2,s) '
                             'WAIT FOR PAUSE PROGRAM[GET_FILE_POS(EVAL(bank[next_slot,1]))] '
                             'WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(bank[slot,1]))]')
                    wait_count = 3
                elif name == 'prepare-seek-nested':
                    preparation, waits = '', f'IF slot>0 THEN {preparation} {waits} ENDIF'
                elif name == 'prepare-seek-invalid-later':
                    waits = f'{wait} WAIT FOR PAUSE PROGRAM[GET_FILE_POS(EVAL(bank)[slot,3])]'
                elif name == 'prepare-seek-effectful-later':
                    waits = f'{wait} WAIT FOR PAUSE PROGRAM[EVAL(counted())]'
                elif name == 'prepare-seek-unpaused-later':
                    waits = f'{wait} WAIT FOR PAUSE PROGRAM[3]'
                source = main.format(preparation=preparation, waits=waits)
                child_name = 'first' if name == 'same-endpoint' else 'other'
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=1)]
                report, result = self.prepare(
                    [('MAIN', source), ('CHILD', child.format(name=child_name))], files=files, variables=variables)
                if name in ('out-of-bounds', 'same-endpoint', 'prepare-seek-invalid-later', 'prepare-seek-unpaused-later'):
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                    self.assertEqual(result['status'], 'failed')
                    message = {'same-endpoint': 'already open',
                               'prepare-seek-unpaused-later': 'Task number is not registered'}.get(
                                   name, 'Array index 3 outside 1..2')
                    self.assertIn(message, result['error']['message'])
                    if name.startswith('prepare-seek-'):
                        self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], 21)
                    continue
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual(values['SEEN'], 21)
                if condition:
                    self.assertEqual((values['TURNS'], values['SLOT']), (2, 99))
                self.assertEqual(values['TOUCHES'], int(name == 'prepare-seek-effectful-later'))
                self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * wait_count
                                      + ['task-continuation'])

    def test_structured_followup_waits_keep_selected_file_cursors(self):
        main = """PROGRAM MAIN
TYPE slot_t=STRUCTURE held_slot:INTEGER ENDSTRUCTURE
VAR bank:ARRAY[2] OF FILE supplied,slot,next_slot,turn,published,seen,unused,visits,s:INTEGER
    holder:slot_t
ROUTINE counted:INTEGER
BEGIN
  visits=visits+1
  RETURN visits
END counted
BEGIN
  slot=(supplied AND 1)+1
  visits=0
  OPEN FILE bank[1]('RB','first')
  OPEN FILE bank[2]('RB','second')
  SET_FILE_POS(bank[1],2,s)
  SET_FILE_POS(bank[2],2,s)
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SET_FILE_POS(bank[slot],1,s)
  WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(bank[slot]))-1]
  {followups}
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CLOSE FILE bank[1]
  CLOSE FILE bank[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        wait = 'WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(bank[next_slot]))-1]'
        cases = (
            ('if', f'IF slot=1 THEN next_slot=1 ELSE next_slot=2 ENDIF {wait}', 1),
            ('select', f'SELECT slot OF CASE(1): next_slot=1 ELSE: next_slot=2 ENDSELECT {wait}', 1),
            ('for', f'FOR turn=1 TO slot DO next_slot=turn ENDFOR {wait}', 1),
            ('while', f'next_slot=0 WHILE next_slot<slot DO next_slot=next_slot+1 ENDWHILE {wait}', 1),
            ('repeat', f'next_slot=0 REPEAT next_slot=next_slot+1 UNTIL next_slot=EVAL(slot) {wait}', 1),
            ('nested-branch', f'IF slot>0 THEN next_slot=slot {wait} {wait} ENDIF', 2),
            ('after-branch', f'IF slot>0 THEN next_slot=slot {wait} ENDIF {wait}', 2),
            ('nested-loop', f'FOR turn=1 TO 1 DO next_slot=slot {wait} {wait} ENDFOR', 2),
            ('using', f'holder.held_slot=slot USING holder DO next_slot=held_slot {wait} {wait} ENDUSING', 2),
            ('different-sites', f'next_slot=slot IF slot=1 THEN {wait} ELSE {wait} ENDIF {wait}', 3),
            ('select-sites', f'next_slot=slot SELECT slot OF CASE(1): {wait} ELSE: {wait} ENDSELECT {wait}', 3),
            ('optional-arm-wait', f'next_slot=slot IF slot=1 THEN {wait} ENDIF {wait}', 2),
            ('longer-arm', f'next_slot=slot IF slot=1 THEN {wait} ELSE {wait} '
             f'IF next_slot>0 THEN {wait} ENDIF ENDIF {wait}', 4),
            ('seek-after-arm-wait', f'next_slot=slot IF slot=1 THEN {wait} SET_FILE_POS(bank[1],2,s) '
             f'ELSE {wait} SET_FILE_POS(bank[2],2,s) ENDIF '
             'WAIT FOR PAUSE PROGRAM[GET_FILE_POS(EVAL(bank[next_slot]))]', 3),
            ('invalid-arm', f'next_slot=slot IF slot=1 THEN {wait} ELSE '
             'WAIT FOR PAUSE PROGRAM[GET_FILE_POS(EVAL(bank)[3])] ENDIF', 0),
            ('effectful-arm-tail', f'next_slot=slot IF slot=1 THEN {wait} ELSE {wait} turn=counted() ENDIF {wait}', 0),
            ('loop-arm-cleanup', f'next_slot=slot IF slot=1 THEN FOR turn=1 TO 1 DO {wait} '
             f'ENDFOR ELSE {wait} ENDIF', 2),
        )
        for name, followups, wait_count in cases:
            with self.subTest(name=name):
                files = {'first': 'abcd', 'second': 'efgh'}
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=1)]
                report, result = self.prepare([('MAIN', main.format(followups=followups)), ('CHILD', child)],
                                              files=files, variables=variables)
                if name == 'invalid-arm':
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('Array index 3 outside 1..2', result['error']['message'])
                    self.assertEqual(result['programs']['MAIN']['values']['PUBLISHED'], 21)
                    continue
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['NEXT_SLOT'], values['SEEN']), (2, 21))
                self.assertEqual(values['VISITS'], int(name == 'effectful-arm-tail'))
                if name == 'effectful-arm-tail':
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                else:
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * (wait_count + 1)
                                          + ['task-continuation'])

    def test_divergent_numbered_waits_finish_loop_and_using_frames(self):
        main = """PROGRAM MAIN
TYPE slot_t=STRUCTURE held_slot:INTEGER ENDSTRUCTURE
VAR bank:ARRAY[2] OF FILE supplied,slot,turn,total,limit,published,seen,unused,s:INTEGER
    holder:slot_t cleared:BOOLEAN
ROUTINE copy_slot(item:slot_t):slot_t
BEGIN
  RETURN item
END copy_slot
BEGIN
  slot=(supplied AND 1)+1 total=0 limit=2
  holder.held_slot=23
  OPEN FILE bank[1]('RB','first')
  OPEN FILE bank[2]('RB','second')
  SET_FILE_POS(bank[1],2,s)
  SET_FILE_POS(bank[2],2,s)
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SET_FILE_POS(bank[slot],1,s)
  {wait}
  IF slot=1 THEN {arm} ELSE {wait} ENDIF
  {wait}
  cleared=UNINIT(turn)
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CLOSE FILE bank[1]
  CLOSE FILE bank[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        wait = 'WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(bank[slot]))-1]'
        cases = (
            ('for', f'FOR turn=1 TO limit DO total=total*10+turn limit=99 {wait} ENDFOR', 12),
            ('descending-for', f'FOR turn=2 DOWNTO limit-1 DO total=total*10+turn limit=99 {wait} ENDFOR', 21),
            ('while', f'WHILE total<2 DO total=total+1 {wait} ENDWHILE', 2),
            ('repeat', f'REPEAT total=total+1 IF total=2 THEN limit=99 ENDIF {wait} '
             'UNTIL total=EVAL(limit)', 2),
            ('using', f'USING copy_slot((holder)) DO held_slot=7 {wait} total=held_slot ENDUSING', 7),
            ('borrowed-using', f'USING holder DO held_slot=9 {wait} total=held_slot ENDUSING', 9),
            ('using-for', f'USING copy_slot((holder)) DO FOR turn=1 TO 2 DO '
             f'total=total*10+turn {wait} ENDFOR held_slot=99 ENDUSING', 12),
            ('over-budget', f'WHILE TRUE DO {wait} ENDWHILE', 0),
        )
        for name, arm, expected in cases:
            with self.subTest(name=name):
                files = {'first': 'abcd', 'second': 'efgh'}
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=int(name == 'over-budget'))]
                report, result = self.prepare([('MAIN', main.format(arm=arm, wait=wait)), ('CHILD', child)],
                                              files=files, variables=variables)
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['TOTAL'], values['SEEN'], values['CLEARED']), (expected, 21, True))
                self.assertEqual(values['HOLDER']['HELD_SLOT'], 9 if name == 'borrowed-using' else 23)
                if name in ('for', 'descending-for', 'repeat'):
                    self.assertEqual(values['LIMIT'], 99)
                if name == 'over-budget':
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                else:
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * 4 + ['task-continuation'])

    def test_common_numbered_waits_keep_file_cursors_across_scope_cleanup(self):
        main = """PROGRAM MAIN
TYPE slot_t=STRUCTURE held_slot:INTEGER ENDSTRUCTURE
VAR bank:ARRAY[2] OF FILE supplied,slot,turn,total,limit,published,seen,unused,s:INTEGER
    holder:slot_t cleared:BOOLEAN
ROUTINE copy_slot(item:slot_t):slot_t
BEGIN
  RETURN item
END copy_slot
BEGIN
  slot=(supplied AND 1)+1 total=0 limit=2 holder.held_slot=23
  OPEN FILE bank[1]('RB','first')
  OPEN FILE bank[2]('RB','second')
  SET_FILE_POS(bank[1],3,s)
  SET_FILE_POS(bank[2],3,s)
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SET_FILE_POS(bank[slot],1,s)
  {first_wait}
  {scope}
  WAIT FOR PAUSE PROGRAM[GET_FILE_POS(EVAL(bank[slot]))]
  cleared=UNINIT(turn)
  seen=published
  IF seen<>21 THEN WRITE(unused) ENDIF
  CLOSE FILE bank[1]
  CLOSE FILE bank[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        wait = 'WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(bank[slot]))-1]'
        seek = 'SET_FILE_POS(bank[slot],2,s)'
        iteration = f'SET_FILE_POS(bank[slot],1,s) {wait} {seek}'
        cases = (
            ('first-for', '', f'FOR turn=1 TO limit DO {iteration} total=total*10+turn limit=99 ENDFOR', 12, 23),
            ('followup-for', wait, f'FOR turn=2 DOWNTO limit-1 DO {iteration} total=total*10+turn ENDFOR', 21, 23),
            ('while', wait, f'WHILE total<2 DO {iteration} total=total+1 ENDWHILE', 2, 23),
            ('repeat', wait, f'REPEAT {iteration} total=total+1 IF total=2 THEN limit=99 ENDIF '
             'UNTIL total=EVAL(limit)', 2, 23),
            ('copied-using', '', f'USING copy_slot((holder)) DO {wait} {seek} held_slot=9 '
             'total=held_slot ENDUSING', 9, 23),
            ('borrowed-using', wait, f'USING holder DO {wait} {seek} held_slot=7 total=held_slot ENDUSING', 7, 7),
            ('nested', wait, f'USING copy_slot((holder)) DO FOR turn=1 TO limit DO '
             f'IF turn>0 THEN {iteration} ENDIF total=total*10+turn ENDFOR held_slot=99 ENDUSING', 12, 23),
            ('over-budget', wait, f'WHILE (total<2) OR (slot=1) DO {iteration} total=total+1 ENDWHILE', 2, 23),
            ('unproved-wait', wait, f'USING holder DO {wait} {seek} '
             'IF slot=1 THEN WAIT FOR PAUSE PROGRAM[3] ENDIF total=2 ENDUSING', 2, 23),
        )
        for name, first_wait, scope, total, held_slot in cases:
            with self.subTest(name=name):
                files = {'first': 'abcd', 'second': 'efgh'}
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=1)]
                project = [('MAIN', main.format(first_wait=first_wait, scope=scope)), ('CHILD', child)]
                report, result = self.prepare(project, files=files, variables=variables)
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['TOTAL'], values['SEEN'], values['CLEARED']), (total, 21, True))
                self.assertEqual(values['HOLDER']['HELD_SLOT'], held_slot)
                if name in ('first-for', 'repeat'):
                    self.assertEqual(values['LIMIT'], 99)
                if name in ('over-budget', 'unproved-wait'):
                    self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
                else:
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * (2 + bool(first_wait))
                                          + ['task-continuation'])

    def test_bounded_case_labels_prepare_common_pause_wait(self):
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
  SET_VAR(entry,'MAIN','published',42,s)
  PAUSE
END CHILD
"""
        exact = """SELECT 7 OF
    CASE(11-source): wanted=source-2 chosen=1
    CASE(7): wanted=2 chosen=2
  ENDSELECT"""
        ranged = """SELECT source OF
    CASE(label_value):
      IF (source>=100) AND (source<=611) THEN wanted=2 chosen=1 ELSE wanted=unused ENDIF
    ELSE: wanted=2 chosen=2
  ENDSELECT"""
        cases = (
            ('known-selector', '', exact, ((0, 0, 1), (1023, 0, 2))),
            ('ranged-selector', 'label_value=(needle AND 511)+100', ranged,
             ((96, 0, 1), (607, 511, 1), (97, 0, 2), (0, 0, 2))),
        )
        for mode, setup, select, scenarios in cases:
            main = f"""PROGRAM MAIN
VAR supplied,source,needle,label_value,chosen,wanted,published,before,after,unused,bad,s:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  {setup}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  before=published
  CONT_TASK('CHILD',s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  after=published
  IF (before<>21) OR (after<>42) THEN bad=unused ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
            for supplied, needle, chosen in scenarios:
                with self.subTest(mode=mode, supplied=supplied, needle=needle):
                    values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    expected = [('variable', 'MAIN', 'SUPPLIED', 'required')]
                    if setup:
                        values.append(dict(program='MAIN', path='NEEDLE', type='INTEGER', value=needle))
                        expected.append(('variable', 'MAIN', 'NEEDLE', 'required'))
                    report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=values)
                    self.assert_inputs(report, expected)
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['MAIN']['values']
                    self.assertEqual((actual['CHOSEN'], actual['BEFORE'], actual['AFTER']), (chosen, 21, 42))

    def test_bounded_case_label_miss_refines_source_before_pause_wait(self):
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
  SET_VAR(entry,'MAIN','published',42,s)
  PAUSE
END CHILD
"""
        for label, fallback in (('12-source', 'ELSE'), ('source+2', 'CASE(7)')):
            select = f"""SELECT 7 OF
    CASE({label}): wanted=source-3 chosen=1
    CASE(99): wanted=unused
    {fallback}:
      IF source<>5 THEN wanted=2 chosen=2 ELSE wanted=unused ENDIF
      SELECT source OF
        CASE(1027): seen=(edge AND 255)
        ELSE: seen=0
      ENDSELECT
  ENDSELECT"""
            main = f"""PROGRAM MAIN
VAR supplied,source,chosen,wanted,published,before,after,unused,bad,seen,edge,s:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  before=published
  CONT_TASK('CHILD',s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  after=published
  IF (before<>21) OR (after<>42) THEN bad=unused ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
            for supplied, chosen in ((1, 1), (0, 2), (1023, 2)):
                with self.subTest(fallback=fallback, supplied=supplied):
                    values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied),
                              dict(program='MAIN', path='EDGE', type='INTEGER', value=67)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=values)
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required'),
                                                ('variable', 'MAIN', 'EDGE', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['MAIN']['values']
                    self.assertEqual((actual['CHOSEN'], actual['WANTED'], actual['BEFORE'], actual['AFTER']),
                                     (chosen, 2, 21, 42))
                    if supplied == 1023:
                        self.assertEqual(actual['SEEN'], 67)

    def test_multiple_bounded_case_label_misses_refine_sources_before_pause_wait(self):
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
  SET_VAR(entry,'MAIN','published',42,s)
  PAUSE
END CHILD
"""
        independent = """SELECT 7 OF
    CASE(source+2): wanted=source-3 chosen=1
    CASE(12-other):
      IF source<>5 THEN wanted=other-3 chosen=2 ELSE wanted=unused ENDIF
    ELSE:
      IF (source<>5) AND (other<>5) THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF
  ENDSELECT"""
        related = """SELECT 7 OF
    CASE(12-source): wanted=source-3 chosen=1
    CASE(source+2): wanted=unused
    CASE(source+1):
      IF source<>5 THEN wanted=source-4 chosen=2 ELSE wanted=unused ENDIF
    ELSE:
      IF (source<>5) AND (source<>6) THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF
  ENDSELECT"""
        cases = (
            ('independent', 'other=(incoming AND 1023)+4', independent, ((1, 1, 1), (0, 1, 2), (1023, 0, 3))),
            ('one-source', '', related, ((1, 0, 1), (2, 0, 2), (0, 0, 3), (1023, 0, 3))),
        )
        for mode, setup, select, scenarios in cases:
            main = f"""PROGRAM MAIN
VAR supplied,incoming,source,other,chosen,wanted,published,before,after,unused,bad,s:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  {setup}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  before=published
  CONT_TASK('CHILD',s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  after=published
  IF (before<>21) OR (after<>42) THEN bad=unused ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
            for supplied, incoming, chosen in scenarios:
                with self.subTest(mode=mode, supplied=supplied, incoming=incoming):
                    values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    inputs = [('variable', 'MAIN', 'SUPPLIED', 'required')]
                    if setup:
                        values.append(dict(program='MAIN', path='INCOMING', type='INTEGER', value=incoming))
                        inputs.append(('variable', 'MAIN', 'INCOMING', 'required'))
                    report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=values)
                    self.assert_inputs(report, inputs)
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['MAIN']['values']
                    self.assertEqual((actual['CHOSEN'], actual['WANTED'], actual['BEFORE'], actual['AFTER']),
                                     (chosen, 2, 21, 42))

    def test_varying_selector_and_bounded_case_labels_prepare_pause_wait(self):
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
  SET_VAR(entry,'MAIN','published',42,s)
  PAUSE
END CHILD
"""
        finite = """SELECT (pick AND 1)+5 OF
    CASE(source+1):
      IF (source>=4) AND (source<=5) THEN wanted=2 chosen=1 ELSE wanted=unused ENDIF
    CASE(5):
      IF source<>4 THEN wanted=2 chosen=2 ELSE wanted=unused ENDIF
    ELSE:
      IF source<>5 THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF
  ENDSELECT"""
        shared = """SELECT source+1 OF
    CASE(source+2): wanted=unused
    CASE(12-source): wanted=unused
    CASE(11-source): wanted=source-3 chosen=1
    CASE(8): wanted=source-5 chosen=2
    CASE(source+1):
      IF (source<>5) AND (source<>7) THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF
    CASE(source-1): wanted=unused
    ELSE: wanted=unused
  ENDSELECT"""
        cases = (
            ('finite-selector', finite, ((0, 0, 1), (1, 1, 1), (1, 0, 2), (0, 1, 3))),
            ('shared-source', shared, ((1, 0, 1), (3, 0, 2), (1023, 0, 3))),
        )
        for mode, select, scenarios in cases:
            main = f"""PROGRAM MAIN
VAR supplied,pick,source,chosen,wanted,published,before,after,unused,bad,s:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  before=published
  CONT_TASK('CHILD',s)
  {select}
  WAIT FOR PAUSE PROGRAM[wanted]
  after=published
  IF (before<>21) OR (after<>42) THEN bad=unused ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
            for supplied, pick, chosen in scenarios:
                with self.subTest(mode=mode, supplied=supplied, pick=pick):
                    values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    inputs = [('variable', 'MAIN', 'SUPPLIED', 'required')]
                    if mode == 'finite-selector':
                        values.append(dict(program='MAIN', path='PICK', type='INTEGER', value=pick))
                        inputs.append(('variable', 'MAIN', 'PICK', 'required'))
                    report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=values)
                    self.assert_inputs(report, inputs)
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['MAIN']['values']
                    self.assertEqual((actual['CHOSEN'], actual['WANTED'], actual['BEFORE'], actual['AFTER']),
                                     (chosen, 2, 21, 42))

    def test_wide_shared_select_operands_survive_child_arm_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,source,unused,edge,seen,chosen,outcome:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  SELECT {selector} OF
    CASE(({selector})+1): chosen=unused
    CASE({fractional}): chosen=unused
    CASE({reflected}):
      chosen=1
      PAUSE
      IF source=5 THEN outcome=source ELSE outcome=unused ENDIF
    CASE({fixed}):
      chosen=2
      PAUSE
      IF source=7 THEN outcome=source ELSE outcome=unused ENDIF
    CASE({selector}):
      chosen=3
      PAUSE
      IF (source<>5) AND (source<>7) THEN outcome=source ELSE outcome=unused ENDIF
    CASE(source-1): chosen=unused
    {alternate}
  ENDSELECT
  IF outcome=1027 THEN seen=edge ENDIF
  PAUSE
END CHILD
"""
        cases = (
            ('source', '11-source', '10-source', 7, 'ELSE: chosen=unused'),
            ('source+1', '12-source', '11-source', 8, 'ELSE: chosen=unused'),
            ('13-source', 'source+2', 'source+3', 6, ''),
        )
        for selector, fractional, reflected, fixed, alternate in cases:
            source = child.format(selector=selector, fractional=fractional, reflected=reflected,
                                  fixed=fixed, alternate=alternate)
            for supplied, chosen in ((1, 1), (3, 2), (1023, 3)):
                with self.subTest(selector=selector, supplied=supplied):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                              dict(program='CHILD', path='EDGE', type='INTEGER', value=45)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=values)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                                for name in ('SUPPLIED', 'EDGE')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['CHOSEN'], actual['OUTCOME']), (chosen, supplied + 4))
                    if supplied == 1023:
                        self.assertEqual(actual['SEEN'], 45)

    def test_wide_child_select_literal_labels_preserve_source_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
CONST upper_label=6
VAR supplied,source,unused,outcome:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  SELECT 10-source OF
    CASE(upper_label,5.0):
      PAUSE
      IF (source>=4) AND (source<=5) THEN outcome=1 ELSE outcome=unused ENDIF
    CASE(5): outcome=unused
    CASE(4):
      PAUSE
      IF source=6 THEN outcome=2 ELSE outcome=unused ENDIF
    ELSE:
      PAUSE
      IF source>6 THEN outcome=3 ELSE outcome=unused ENDIF
  ENDSELECT
END CHILD
"""
        for supplied, outcome in ((0, 1), (1, 1), (2, 2), (1023, 3)):
            with self.subTest(supplied=supplied):
                values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=values)
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['OUTCOME'], outcome)

    def test_wide_child_select_keeps_captured_value_across_effectful_labels(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  {extra_wait}
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,pick,source,visits,outcome,bad,unused:INTEGER
ROUTINE later_label:INTEGER
BEGIN
  source=99
  visits=visits+1
  PAUSE
  RETURN {returned}
END later_label
ROUTINE last_label:INTEGER
BEGIN
  source=101
  visits=visits*10+2
  PAUSE
  RETURN 7
END last_label
BEGIN
  source=(supplied AND 1023)+4
  visits=0
  SELECT {selector} OF
    {prefix}
    CASE(later_label()): PAUSE outcome=2
    {extra_label}
    CASE(6): PAUSE outcome=3
    CASE(7): PAUSE outcome=4
    CASE(source+1): PAUSE outcome=5
    ELSE: PAUSE outcome=6
  ENDSELECT
  IF (source<>{final_source}) OR (visits<>{visits}) THEN bad=unused ENDIF
END CHILD
"""
        wide_prefix = """CASE(source+2): outcome=unused
    CASE(12-source): outcome=unused
    CASE(11-source): PAUSE outcome=1"""
        reflected_prefix = """CASE(14-source): outcome=unused
    CASE(source+2): outcome=unused
    CASE(source+3): PAUSE outcome=1"""
        cases = (
            ('guaranteed', 'source+1', 'CASE(source+1): PAUSE outcome=1', '8', ((3, 0, 1),)),
            ('split-prefix', 'source+1', wide_prefix, '8',
             ((1, 0, 1), (3, 0, 2), (2, 0, 4), (95, 0, 5), (1023, 0, 6))),
            ('reflected-prefix', '13-source', reflected_prefix, '8', ((1, 0, 1), (3, 0, 3), (1023, 0, 6))),
            ('effectful-first', 'source+1', '', '(pick AND 1)+7', ((1, 0, 3), (2, 0, 2), (2, 1, 4), (3, 1, 2))),
            ('two-effectful-labels', 'source+1', wide_prefix, '8',
             ((1, 0, 1), (3, 0, 2), (2, 0, 7), (97, 0, 5), (1023, 0, 6))),
        )
        for mode, selector, prefix, returned, scenarios in cases:
            extended = mode == 'two-effectful-labels'
            extra_wait = "WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)" if extended else ''
            extra_label = 'CASE(last_label()): PAUSE outcome=7' if extended else ''
            final_source, visits = (101, 12) if extended else (99, 1)
            source = child.format(selector=selector, prefix=prefix, returned=returned, extra_label=extra_label,
                                  final_source=final_source, visits=visits)
            for supplied, pick, outcome in scenarios:
                with self.subTest(mode=mode, supplied=supplied, pick=pick):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
                    if mode == 'effectful-first':
                        values.append(dict(program='CHILD', path='PICK', type='INTEGER', value=pick))
                        inputs.append(('variable', 'CHILD', 'PICK', 'conditional'))
                    sources = [('MAIN', main.format(extra_wait=extra_wait)), ('CHILD', source)]
                    report, result = self.prepare(sources, variables=values)
                    self.assert_inputs(report, inputs)
                    waits = 3 if extended else 2
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * waits)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['OUTCOME'], actual['SOURCE'], actual['VISITS']),
                                     (outcome, final_source, visits))

        unchecked = child.format(selector='source+1', prefix='CASE(source+1): PAUSE outcome=1',
                                 returned='supplied+1', extra_label='', final_source=99, visits=1)
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=3)]
        report, result = self.prepare([('MAIN', main.format(extra_wait='')), ('CHILD', unchecked)], variables=values)
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'], 'completed', result['error'])

    def test_declared_case_label_domain_refines_common_pause_wait(self):
        main = """PROGRAM MAIN
VAR supplied:{kind} s,wanted,unused:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT {selector} OF
    CASE(supplied):
      IF supplied={selector} THEN wanted=2 ELSE wanted=unused ENDIF
    CASE({selector}):
      IF supplied<>{selector} THEN wanted=2 ELSE wanted=unused ENDIF
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[wanted]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        for kind, selector, values in (
                ('BYTE', 7, (0, 7, 255)), ('SHORT', -7, (-32768, -7, 32766)),
                ('INTEGER', 2147483647, (-2147483648, 2147483646))):
            for supplied in values:
                with self.subTest(kind=kind, supplied=supplied):
                    source = main.format(kind=kind, selector=selector)
                    context = [dict(program='MAIN', path='SUPPLIED', type=kind, value=supplied)]
                    report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=context)
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['WANTED'], 2)

    def test_declared_selector_range_clips_pausing_case_label_domain(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied:{kind} entered:BYTE outcome,visits,unused:INTEGER
ROUTINE later_label:INTEGER
BEGIN
  visits=visits+1
  PAUSE
  RETURN entered
END later_label
BEGIN
  visits=0
  SELECT {selector} OF
    CASE(later_label()): {match}
    CASE(MAXINT): outcome=unused
    CASE({fixed}): PAUSE outcome=2
    ELSE: PAUSE outcome=3
  ENDSELECT
  IF visits<>1 THEN outcome=unused ENDIF
END CHILD
"""
        cases = (
            ('BYTE', 'supplied+300', 'outcome=unused', 555, ((0, 0, 3), (255, 255, 2))),
            ('INTEGER', 'supplied', 'PAUSE outcome=1', 'MININT',
             ((7, 7, 1), (7, 8, 3), (-2147483648, 0, 2), (2147483646, 255, 3))),
        )
        for kind, selector, match, fixed, scenarios in cases:
            source = child.format(kind=kind, selector=selector, match=match, fixed=fixed)
            for supplied, entered, outcome in scenarios:
                with self.subTest(kind=kind, supplied=supplied, entered=entered):
                    context = [dict(program='CHILD', path='SUPPLIED', type=kind, value=supplied),
                               dict(program='CHILD', path='ENTERED', type='BYTE', value=entered)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=context)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                                for name in ('SUPPLIED', 'ENTERED')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['OUTCOME'], actual['VISITS']), (outcome, 1))

    def test_declared_selector_domain_refines_common_pause_wait(self):
        main = """PROGRAM MAIN
VAR supplied,s,wanted,unused:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT supplied OF
    CASE(MAXINT): wanted=unused
    CASE(0):
      IF supplied=0 THEN wanted=2 ELSE wanted=unused ENDIF
    ELSE:
      IF supplied<>0 THEN wanted=2 ELSE wanted=unused ENDIF
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[wanted]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        for supplied in (-2147483648, 0, 2147483646):
            with self.subTest(supplied=supplied):
                context = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=context)
                self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['WANTED'], 2)

    def test_bounded_real_select_arms_prepare_common_pause_wait(self):
        main = """PROGRAM MAIN
VAR supplied,entered,s,wanted,chosen,unused,whole:INTEGER source,choice:REAL
BEGIN
  source=(supplied AND 1023)/256.0-1.0
  {setup}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT {selector} OF
    {arms}
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[wanted]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        exact = """CASE(-0.0):
      IF source=0.0 THEN wanted=2 chosen=1 ELSE wanted=unused ENDIF
    CASE(0): wanted=unused
    CASE(0.5):
      IF source=0.5 THEN wanted=2 chosen=2 ELSE wanted=unused ENDIF
    ELSE:
      IF (source<>0.0) AND (source<>0.5) THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF"""
        label = """CASE(source):
      IF source=0.5 THEN wanted=2 chosen=1 ELSE wanted=unused ENDIF
    CASE(0.5):
      IF source<>0.5 THEN wanted=2 chosen=2 ELSE wanted=unused ENDIF"""
        varying = """CASE(choice):
      IF (source>=0.25) AND (source<=0.74609375) THEN wanted=2 chosen=1 ELSE wanted=unused ENDIF
    CASE(0.5):
      IF source=0.5 THEN wanted=2 chosen=2 ELSE wanted=unused ENDIF
    ELSE:
      IF source<>0.5 THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF"""
        adjacent = """CASE(1.0): wanted=2 chosen=1
    CASE(1.0000000000000002): wanted=2 chosen=2
    ELSE: wanted=unused"""
        mixed = """CASE(choice):
      IF whole=1 THEN wanted=2 chosen=1 ELSE wanted=unused ENDIF
    CASE(1):
      IF whole=1 THEN wanted=2 chosen=2 ELSE wanted=unused ENDIF
    ELSE:
      IF whole<>1 THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF"""
        cases = (
            ('source', exact, '', ((256, 0, 1), (384, 0, 2), (0, 0, 3), (1023, 0, 3))),
            ('0.5', label, '', ((384, 0, 1), (383, 0, 2), (385, 0, 2))),
            ('source', varying, 'choice=(entered AND 127)/256.0+0.25',
             ((384, 64, 1), (384, 63, 2), (0, 0, 3), (1023, 127, 3))),
            ('1.0+(supplied AND 1)/4503599627370496.0', adjacent, '', ((0, 0, 1), (1, 0, 2))),
            ('whole', mixed, 'whole=supplied AND 1023 choice=(entered AND 255)/256.0+0.5',
             ((1, 128, 1), (1, 127, 2), (0, 0, 3), (1023, 255, 3))),
        )
        for selector, arms, setup, inputs in cases:
            source = main.format(selector=selector, arms=arms, setup=setup)
            for supplied, entered, chosen in inputs:
                with self.subTest(selector=selector, varying=bool(setup), supplied=supplied, entered=entered):
                    context = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    expected = [('variable', 'MAIN', 'SUPPLIED', 'required')]
                    if setup:
                        context.append(dict(program='MAIN', path='ENTERED', type='INTEGER', value=entered))
                        expected.append(('variable', 'MAIN', 'ENTERED', 'required'))
                    report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=context)
                    self.assert_inputs(report, expected)
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['CHOSEN'], chosen)

    def test_bounded_real_select_operands_survive_child_case_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,entered,visits,outcome,unused:INTEGER source,choice:REAL
ROUTINE later_label:REAL
BEGIN
  source=99.0
  visits=visits+1
  PAUSE
  RETURN choice
END later_label
BEGIN
  visits=0
  {setup}
  choice=(entered AND 127)/256.0+0.25
  {prepare}
  SELECT {selector} OF
    {arms}
  ENDSELECT
  {check}
END CHILD
"""
        effectful = """CASE(-0.0): PAUSE outcome=1
    CASE(0): outcome=unused
    CASE(later_label()): PAUSE outcome=2
    CASE(0.5): PAUSE outcome=3
    CASE(source): outcome=unused
    ELSE: PAUSE outcome=4"""
        read_only = """CASE(choice):
      PAUSE
      IF choice=0.5 THEN outcome=1 ELSE outcome=unused ENDIF
    CASE(0.5):
      PAUSE
      IF choice<>0.5 THEN outcome=2 ELSE outcome=unused ENDIF"""
        cases = (
            ('source', effectful, 'source=(supplied AND 1023)/256.0-1.0', '',
             'IF (visits<>1) OR (source<>99.0) THEN outcome=unused ENDIF',
             ((256, 0, 1), (384, 64, 2), (384, 65, 3), (1023, 127, 4))),
            ('0.5', read_only, '', 'PAUSE', '', ((0, 64, 1), (0, 63, 2), (0, 65, 2))),
        )
        for selector, arms, setup, prepare, check, inputs in cases:
            source = child.format(selector=selector, arms=arms, setup=setup, prepare=prepare, check=check)
            for supplied, entered, outcome in inputs:
                with self.subTest(selector=selector, supplied=supplied, entered=entered):
                    context = [dict(program='CHILD', path='ENTERED', type='INTEGER', value=entered)]
                    expected = [('variable', 'CHILD', 'ENTERED', 'conditional')]
                    if setup:
                        context.append(dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied))
                        expected.append(('variable', 'CHILD', 'SUPPLIED', 'conditional'))
                    report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=context)
                    self.assert_inputs(report, expected)
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['OUTCOME'], outcome)

    def test_wide_integer_label_prepares_wait_for_bounded_real_selector(self):
        main = """PROGRAM MAIN
VAR supplied,entered,label_value,s,wanted,chosen,unused:INTEGER selector:REAL
BEGIN
  selector={selector}
  label_value={label}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT selector OF
    CASE(label_value): {match}
    CASE(4.5):
      IF selector=4.5 THEN wanted=2 chosen=2 ELSE wanted=unused ENDIF
    CASE(5):
      IF selector=5.0 THEN wanted=2 chosen=3 ELSE wanted=unused ENDIF
    ELSE:
      IF (selector<>4.5) AND (selector<>5.0) THEN wanted=2 chosen=4 ELSE wanted=unused ENDIF
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[wanted]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        cases = (
            ('(supplied AND 1)/4.0+4.25', 'entered', 'wanted=unused', ((0, 4, 4), (1, 5, 2))),
            ('(supplied AND 1073741823)/2.0-8.0', '(entered AND 1023)+4',
             'IF (selector>=4.0) AND (selector<=1027.0) THEN wanted=2 chosen=1 ELSE wanted=unused ENDIF',
             ((26, 1, 1), (26, 2, 3), (25, 0, 2), (0, 0, 4), (1073741823, 1023, 4))),
            ('(supplied AND 1073741823)/2.0-8.0', 'entered', 'wanted=2 chosen=1',
             ((0, -8, 1), (16, 0, 1), (17, 0, 4), (1073741822, 536870903, 1))),
        )
        for selector, label, match, scenarios in cases:
            source = main.format(selector=selector, label=label, match=match)
            for supplied, entered, chosen in scenarios:
                with self.subTest(selector=selector, label=label, supplied=supplied, entered=entered):
                    values = [dict(program='MAIN', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('ENTERED', entered))]
                    report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=values)
                    self.assert_inputs(report, [('variable', 'MAIN', path, 'required')
                                                for path in ('SUPPLIED', 'ENTERED')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['CHOSEN'], chosen)

    def test_wide_integer_label_keeps_real_selector_through_child_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,entered,leading,visits,outcome,unused:INTEGER selector:REAL
ROUTINE later_label:INTEGER
BEGIN
  selector=99.0
  visits=visits+1
  PAUSE
  RETURN entered
END later_label
BEGIN
  visits=0
  selector={selector}
  SELECT selector OF
    {prefix}
    CASE(later_label()): {match}
    CASE(4.5): PAUSE outcome=2
    CASE(5): PAUSE outcome=3
    CASE(selector): PAUSE outcome=5
    ELSE: PAUSE outcome=4
  ENDSELECT
  IF (selector<>99.0) OR (visits<>1) THEN outcome=unused ENDIF
END CHILD
"""
        cases = (
            ('(supplied AND 1)/4.0+4.25', '', 'outcome=unused', ((0, 4, 0, 4), (1, 5, 0, 2))),
            ('(supplied AND 1073741823)/2.0-8.0', '', 'PAUSE outcome=1',
             ((26, 5, 0, 1), (26, 6, 0, 3), (25, 5, 0, 2), (214, 100, 0, 5),
              (0, 4, 0, 4), (1073741822, 536870903, 0, 1))),
            ('(supplied AND 63)/2.0-8.0', 'CASE(leading): PAUSE outcome=6', 'PAUSE outcome=1',
             ((26, 6, 5, 6), (26, 5, 7, 1), (25, 5, 5, 2))),
        )
        for selector, prefix, match, scenarios in cases:
            source = child.format(selector=selector, prefix=prefix, match=match)
            for supplied, entered, leading, outcome in scenarios:
                with self.subTest(selector=selector, supplied=supplied, entered=entered, leading=leading):
                    parameters = [('SUPPLIED', supplied), ('ENTERED', entered)]
                    if prefix:
                        parameters.append(('LEADING', leading))
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value) for path, value in parameters]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=values)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path, _ in parameters])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['OUTCOME'], actual['SELECTOR'], actual['VISITS']), (outcome, 99.0, 1))

    def test_equivalent_numeric_case_labels_prepare_common_pause_wait(self):
        main = """PROGRAM MAIN
VAR supplied,entered,other,whole,integer_label,s,wanted,chosen,unused:INTEGER
    selector,real_label:REAL
BEGIN
  {setup}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT {selector} OF
    CASE({first}): wanted=2 chosen=1
    CASE({repeat}): wanted=unused
    CASE(({selector})): wanted=2 chosen=2
    CASE(other): wanted=unused
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[wanted]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        real_selector = 'selector=(supplied AND 1023)/2.0-8.0'
        integer_label = 'integer_label=(entered AND 1023)+4'
        cases = (
            ('whole', f'whole=(supplied AND 1023)+4 {integer_label}', 'integer_label+1', '2-(1-integer_label)',
             ((1, 0, 1), (2, 0, 2))),
            ('selector', f'{real_selector} {integer_label}', 'integer_label+1', '2-(1-integer_label)',
             ((26, 0, 1), (25, 0, 2), (26, 1, 2))),
            ('selector', f'{real_selector} real_label=(entered AND 63)/4.0-1.0', 'real_label', '(real_label)',
             ((14, 0, 1), (15, 1, 2))),
        )
        for selector, setup, first, repeat, inputs in cases:
            source = main.format(selector=selector, setup=setup, first=first, repeat=repeat)
            for supplied, entered, chosen in inputs:
                with self.subTest(selector=selector, first=first, supplied=supplied, entered=entered):
                    values = [dict(program='MAIN', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('ENTERED', entered), ('OTHER', 11))]
                    report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=values)
                    self.assert_inputs(report, [('variable', 'MAIN', name, 'required')
                                                for name in ('SUPPLIED', 'ENTERED', 'OTHER')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['CHOSEN'], chosen)

    def test_equivalent_numeric_case_labels_are_reconsidered_after_a_write(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,entered,integer_label,visits,outcome,unused:INTEGER selector,real_label:REAL
ROUTINE rewrite:REAL
BEGIN
  selector=99.0
  integer_label=4
  real_label=5.5
  visits=visits+1
  PAUSE
  RETURN 2048.0
END rewrite
BEGIN
  visits=0
  selector=(supplied AND 1023)/2.0-8.0
  {setup}
  SELECT selector OF
    CASE({first}): PAUSE outcome=1
    CASE({repeat}): outcome=unused
    CASE(rewrite()): outcome=unused
    CASE({first}): PAUSE outcome=2
    ELSE: PAUSE outcome=3
  ENDSELECT
  IF (selector<>99.0) OR (visits<>1) THEN outcome=unused ENDIF
END CHILD
"""
        cases = (
            ('integer_label=(entered AND 1023)+4', 'integer_label+1', '2-(1-integer_label)',
             ((26, 0, 1), (26, 1, 2), (25, 0, 3))),
            ('real_label=(entered AND 63)/4.0-1.0', 'real_label', '(real_label)',
             ((27, 26, 1), (27, 27, 2), (26, 27, 3))),
            ('', 'selector', '(selector)', ((26, 0, 1), (25, 0, 1))),
        )
        for setup, first, repeat, inputs in cases:
            source = child.format(setup=setup, first=first, repeat=repeat)
            for supplied, entered, outcome in inputs:
                with self.subTest(first=first, supplied=supplied, entered=entered):
                    parameters = [('SUPPLIED', supplied)]
                    if setup:
                        parameters.append(('ENTERED', entered))
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value) for path, value in parameters]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=values)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional') for name, _ in parameters])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual((actual['OUTCOME'], actual['SELECTOR'], actual['VISITS']), (outcome, 99.0, 1))

    def test_equivalent_numeric_case_labels_share_staged_entry_dispatch(self):
        main = """PROGRAM MAIN
VAR work:QUEUE_TYPE backing,result:ARRAY[1] OF INTEGER
    supplied,entered,other,label_value,entry,status,count,unused:INTEGER selector:REAL
BEGIN
  selector=(supplied AND 1023)/2.0-8.0
  label_value=(entered AND 1023)+4
  INIT_QUEUE(work)
  SELECT selector OF
    CASE(label_value+1): APPEND_QUEUE(7,work,backing,entry,status)
    CASE(2-(1-label_value)): count=unused
    CASE(selector): APPEND_QUEUE(9,work,backing,entry,status)
    CASE(other): count=unused
  ENDSELECT
  COPY_QUEUE(work,backing,0,0,result,count,status)
END MAIN
"""
        for supplied, entered, expected in ((26, 0, 7), (26, 1, 9), (25, 0, 9)):
            with self.subTest(supplied=supplied, entered=entered):
                values = [dict(program='MAIN', path=path, type='INTEGER', value=value)
                          for path, value in (('SUPPLIED', supplied), ('ENTERED', entered), ('OTHER', 11))]
                report, result = self.prepare([('MAIN', main)], variables=values)
                self.assert_inputs(report, [('variable', 'MAIN', name, 'required')
                                            for name in ('SUPPLIED', 'ENTERED', 'OTHER')])
                self.assertEqual(report['unresolved'], [])
                self.assertEqual(result['status'], 'completed', result['error'])
                actual = result['programs']['MAIN']['values']
                self.assertEqual((actual['COUNT'], actual['RESULT'][0]), (1, expected))

    def test_scalar_selector_helpers_share_correlated_case_dispatch(self):
        main = """PROGRAM MAIN
VAR supplied,entered,ticket,candidate,wanted,s:INTEGER value:REAL
ROUTINE slot_for(arg:REAL; choice:INTEGER):INTEGER {implementation}
BEGIN
  value=(supplied AND 63)/32.0
  ticket=(supplied AND 1023)+4
  candidate=(entered AND 255)
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  wanted=slot_for(value,{actual})
  WAIT FOR PAUSE PROGRAM[wanted]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        cases = (
            (False, 'candidate', """VAR chosen:INTEGER BEGIN
   SELECT arg OF
     CASE(0.25,choice): chosen=2
     CASE((arg)): chosen=2
     CASE(0): chosen=701
   ENDSELECT
   RETURN chosen
 END slot_for""", ((8, 0), (41, 12))),
            (True, 'candidate', """BEGIN
   SELECT arg OF
     CASE(choice+1): RETURN 2
     CASE(2-(1-choice)): RETURN 701
     CASE(arg): RETURN 2
   ENDSELECT
 END slot_for""", ((32, 0), (32, 1), (25, 0))),
            (True, 'ticket', """BEGIN
   SELECT 13-choice OF
     CASE(choice+2): RETURN 701
     CASE(12-choice): RETURN 702
     CASE(13-choice): RETURN 2
     CASE(arg): RETURN 703
   ENDSELECT
 END slot_for""", ((1, 0), (3, 12), (1023, 0))),
        )
        for linked, actual, implementation, scenarios in cases:
            caller = main.format(implementation='FROM LIB' if linked else implementation, actual=actual)
            sources = [('MAIN', caller), ('CHILD', child)]
            if linked:
                library = 'PROGRAM LIB ROUTINE slot_for(arg:REAL; choice:INTEGER):INTEGER ' + implementation
                sources.append(('LIB', library + ' BEGIN END LIB'))
            for supplied, entered in scenarios:
                with self.subTest(linked=linked, actual=actual, supplied=supplied, entered=entered):
                    values = [dict(program='MAIN', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('ENTERED', entered))]
                    report, result = self.prepare(sources, variables=values)
                    self.assert_inputs(report, [('variable', 'MAIN', name, 'required')
                                                for name in ('SUPPLIED', 'ENTERED')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['WANTED'], 2)

        unsafe = """BEGIN SELECT arg OF
    CASE(arg): RETURN 2
    CASE(4 DIV choice): RETURN 701
  ENDSELECT END slot_for"""
        source = main.format(implementation=unsafe, actual='candidate')
        for entered in (0, 1):
            with self.subTest(late_label=True, entered=entered):
                values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=8),
                          dict(program='MAIN', path='ENTERED', type='INTEGER', value=entered)]
                report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=values)
                self.assertIn('condition-source', {row['code'] for row in report['unresolved']})
                self.assertEqual(result['status'], 'completed' if entered else 'failed', result['error'])

        divergent = """VAR chosen:INTEGER BEGIN
    SELECT arg OF CASE(0.25,choice): chosen=2 CASE(arg): chosen=701 ENDSELECT
    RETURN chosen
  END slot_for"""
        source = main.format(implementation=divergent, actual='candidate')
        values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=8),
                  dict(program='MAIN', path='ENTERED', type='INTEGER', value=0)]
        report, result = self.prepare([('MAIN', source), ('CHILD', child)], variables=values)
        self.assertIn('condition-source', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])

    def test_file_selector_helper_keeps_correlated_case_branches(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,result,unused:INTEGER cursor:REAL bank:ARRAY[1] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:REAL):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor=(supplied AND 255)/256.0+1.0
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=unused ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        lib = """PROGRAM LIB
ROUTINE slot_for(arg:REAL):INTEGER
BEGIN
  SELECT arg OF
    CASE(1.5): RETURN 1
    CASE(arg): RETURN 1
    CASE(1.0): RETURN 2
  ENDSELECT
END slot_for
BEGIN END LIB
"""
        for supplied in (0, 128, 255):
            with self.subTest(supplied=supplied):
                values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child), ('LIB', lib)],
                                              variables=values, files={'data': {'hex': '29000000'}})
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 41)

    def test_finite_selector_helper_results_prepare_a_common_wait(self):
        main = """PROGRAM MAIN
VAR supplied,s,wanted:INTEGER table:ARRAY[3] OF INTEGER value:REAL
ROUTINE slot_for(arg:REAL):INTEGER FROM LIB
BEGIN
  value=(supplied AND 255)/32.0
  table[1]=2
  table[3]={other_wait}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  wanted={assignment}
  WAIT FOR PAUSE PROGRAM[{wait_target}]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        library = """PROGRAM LIB
ROUTINE slot_for(arg:REAL):INTEGER {implementation}
BEGIN END LIB
"""
        local_choice = ('VAR chosen:INTEGER BEGIN SELECT arg OF CASE(0.25): chosen=1 CASE(arg): chosen=3 '
                        'ENDSELECT RETURN chosen END slot_for')
        cases = (
            ('arithmetic', 'slot_for(value)', '(wanted MOD 2)+1',
             'BEGIN SELECT arg OF CASE(0.25): RETURN 1 CASE(arg): RETURN 3 ENDSELECT END slot_for',
             ((8, 1), (127, 3))),
            ('projected-read', 'table[slot_for(value)]', 'wanted', local_choice, ((8, 2), (127, 2))),
            ('mixed-return', 'slot_for(value)', '(wanted MOD 2)+1',
             'VAR chosen:INTEGER BEGIN SELECT arg OF CASE(0.25): RETURN 1 CASE(arg): chosen=3 ENDSELECT '
             'RETURN chosen END slot_for',
             ((8, 1), (127, 3))),
        )
        for name, assignment, wait_target, implementation, scenarios in cases:
            source = main.format(assignment=assignment, wait_target=wait_target, other_wait=2)
            lib = library.format(implementation=implementation)
            for supplied, wanted in scenarios:
                with self.subTest(name=name, supplied=supplied):
                    values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare([('MAIN', source), ('CHILD', child), ('LIB', lib)], variables=values)
                    self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['MAIN']['values']['WANTED'], wanted)

        source = main.format(assignment='table[slot_for(value)]', wait_target='wanted', other_wait=3)
        lib = library.format(implementation=local_choice)
        values = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=8)]
        report, result = self.prepare([('MAIN', source), ('CHILD', child), ('LIB', lib)], variables=values)
        self.assertIn('condition-source', {item['code'] for item in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])

    def test_finite_selector_helper_results_keep_sparse_file_cells(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,result,unused:INTEGER cursor:REAL bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:REAL):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','first')
  OPEN FILE bank[3]('RB','last')
  cursor=(supplied AND 255)/256.0+1.0
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=unused ENDIF
  CLOSE FILE bank[1]
  CLOSE FILE bank[3]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:REAL):INTEGER
BEGIN SELECT arg OF CASE(1.5): RETURN 1 CASE(arg): RETURN {other} ENDSELECT END slot_for
BEGIN END LIB
"""
        files = {'first': {'hex': '29000000'}, 'last': {'hex': '49000000'}}
        for supplied, expected in ((0, 73), (128, 41), (255, 73)):
            with self.subTest(supplied=supplied):
                values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                sources = [('MAIN', main), ('CHILD', child), ('LIB', library.format(other=3))]
                report, result = self.prepare(sources, variables=values, files=files)
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=128)]
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library.format(other=4))]
        report, result = self.prepare(sources, variables=values, files=files)
        self.assertIn('dynamic-address', {item['code'] for item in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])

    def test_correlated_file_helper_results_keep_guarded_cell_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback,unused:INTEGER
    cursor:{kind} bank:ARRAY[4] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[{opened}]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor){offset}])
  PAUSE
  {after_pause}
  IF ready THEN READ bank[slot_for(cursor){offset}](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[{opened}]
  {close}
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
BEGIN END LIB
"""
        real = 'BEGIN SELECT arg OF CASE(1.5): RETURN 1 CASE(arg): RETURN 3 ENDSELECT END slot_for'
        integer = """VAR chosen:INTEGER BEGIN
    SELECT arg+1 OF
      CASE(10-arg): chosen=99
      CASE(6): chosen=1
      CASE(arg+1): chosen=3
    ENDSELECT
    RETURN chosen
  END slot_for"""
        rounded = 'BEGIN SELECT TRUNC(arg) OF CASE(2): RETURN 1 ELSE: RETURN 3 ENDSELECT END slot_for'
        real_cursor = '(supplied AND 255)/256.0+1.0'
        cases = (
            ('real-match', 'REAL', real, real_cursor, 1, '', '', '', ((128, 41), (0, 17), (255, 17))),
            ('real-miss', 'REAL', real, real_cursor, 3, '', '', '', ((128, 17), (0, 41), (255, 41))),
            ('integer-offset', 'INTEGER', integer, '(supplied AND 1023)+4', 2, '+1', '', '',
             ((1, 41), (0, 17), (1023, 17))),
            ('rounded', 'REAL', rounded, '(supplied AND 255)/256.0+1.5', 3, '', '', '',
             ((0, 41), (127, 41), (128, 17))),
            ('edited-after-pause', 'REAL', real, real_cursor, 1, '',
             "cursor=1.0 OPEN FILE bank[3]('RB','replacement')", 'CLOSE FILE bank[3]',
             ((128, 73), (0, 17))),
        )
        for mode, kind, body, cursor, opened, offset, after_pause, close, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor, opened=opened, offset=offset,
                                  after_pause=after_pause, close=close)
            lib = library.format(kind=kind, body=body)
            files = {'data': {'hex': '29000000'}}
            if close:
                files['replacement'] = {'hex': '49000000'}
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        changed = child.format(kind='REAL', cursor=real_cursor, opened=1, offset='',
                               after_pause='cursor=1.0', close='')
        sources = [('MAIN', main), ('CHILD', changed), ('LIB', library.format(kind='REAL', body=real))]
        values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                  for path, value in (('SUPPLIED', 128), ('FALLBACK', 17))]
        report, result = self.prepare(sources, variables=values, files={'data': {'hex': '29000000'}})
        self.assertIn('file-transport', {item['code'] for item in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])

    def test_file_helper_ranges_survive_early_and_later_returns(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[{opened}]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  {after_pause}
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[{opened}]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
BEGIN END LIB
"""
        early = """BEGIN
    SELECT arg OF CASE(1.5): RETURN 1 ELSE: ENDSELECT
    RETURN 3
  END slot_for"""
        nested = """VAR chosen:INTEGER BEGIN
    SELECT arg OF
      CASE(1.5):
        SELECT arg OF CASE(1.5): RETURN 1 ENDSELECT
      ELSE: chosen=2
    ENDSELECT
    RETURN chosen+1
  END slot_for"""
        sequential = """VAR chosen:INTEGER BEGIN
    SELECT arg OF CASE(1.5): RETURN 1 ELSE: chosen=1 ENDSELECT
    SELECT arg OF
      CASE(1.5): RETURN 99
      CASE(1.25): RETURN 2
      ELSE: chosen=chosen+2
    ENDSELECT
    RETURN chosen
  END slot_for"""
        nested_continuation = """BEGIN
    SELECT arg OF
      CASE(1.25,1.5):
        SELECT arg OF CASE(1.5): RETURN 1 ELSE: ENDSELECT
      CASE(arg): RETURN 3
    ENDSELECT
    RETURN 2
  END slot_for"""
        loop = """VAR i,count:INTEGER BEGIN
    SELECT arg+1 OF CASE(6): RETURN 1 ELSE: count=1 ENDSELECT
    FOR i=1 TO count DO
      IF i=1 THEN RETURN 3 ENDIF
    ENDFOR
    RETURN 99
  END slot_for"""
        comparisons = """BEGIN
    SELECT arg OF CASE(1.5):
      IF arg=1.5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE: ENDSELECT
    IF arg<>1.5 THEN RETURN 3 ELSE RETURN 99 ENDIF
  END slot_for"""
        for_bound = """VAR i,shifted:INTEGER BEGIN
    shifted=arg+2
    SELECT arg+1 OF CASE(6):
      FOR i=1 TO shifted-6 DO
        RETURN shifted-6
      ENDFOR
      RETURN 99
    ELSE: RETURN 3 ENDSELECT
  END slot_for"""
        rounded = """VAR slot_number:INTEGER BEGIN
    slot_number=TRUNC(arg)
    SELECT slot_number OF CASE(2):
      WHILE arg>=2.0 DO RETURN 1 ENDWHILE
      RETURN 99
    ELSE:
      IF slot_number=1 THEN RETURN 3 ELSE RETURN 99 ENDIF
    ENDSELECT
  END slot_for"""
        round_ties = """VAR slot_number:INTEGER BEGIN
    slot_number=ROUND(arg)
    SELECT slot_number OF CASE(-2):
      IF arg>=-2.5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE:
      IF slot_number=-3 THEN RETURN 3 ELSE RETURN 99 ENDIF
    ENDSELECT
  END slot_for"""
        repeat_label = """VAR turns:INTEGER BEGIN
    SELECT arg OF CASE(5):
      turns=0
      REPEAT turns=turns+1 UNTIL turns=EVAL(arg-4)
      SELECT turns OF CASE(arg-4): RETURN 1 ELSE: RETURN 99 ENDSELECT
    ELSE: RETURN 3 ENDSELECT
  END slot_for"""
        joined = """VAR chosen:INTEGER BEGIN
    SELECT arg OF
      CASE(5): chosen=1
      CASE(6): chosen=2
      ELSE: chosen=3
    ENDSELECT
    SELECT arg OF CASE(5):
      IF chosen=1 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE:
      IF chosen<>1 THEN RETURN 3 ELSE RETURN 99 ENDIF
    ENDSELECT
  END slot_for"""
        derived_local = """VAR chosen:INTEGER BEGIN
    SELECT arg OF CASE(1.25,1.75): chosen=2 ELSE: chosen=3 ENDSELECT
    SELECT chosen+1 OF CASE(3):
      IF arg<>1.5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE:
      IF (arg<>1.25) AND (arg<>1.75) THEN RETURN 3 ELSE RETURN 99 ENDIF
    ENDSELECT
  END slot_for"""
        derived_call = """BEGIN
    SELECT classify(arg)+1 OF CASE(3):
      IF arg=5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE:
      IF arg<>5 THEN RETURN 3 ELSE RETURN 99 ENDIF
    ENDSELECT
  END slot_for
  ROUTINE classify(arg:INTEGER):INTEGER
  BEGIN SELECT arg OF CASE(5): RETURN 2 CASE(6): RETURN 4 ELSE: RETURN 8 ENDSELECT
  END classify"""
        reflected = """VAR chosen:INTEGER BEGIN
    chosen=classify(arg)
    SELECT 10-chosen OF CASE(8):
      IF arg=5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE:
      IF arg<>5 THEN RETURN 3 ELSE RETURN 99 ENDIF
    ENDSELECT
  END slot_for
  ROUTINE classify(arg:INTEGER):INTEGER
  BEGIN SELECT arg OF CASE(5): RETURN 2 CASE(6): RETURN 4 ELSE: RETURN 8 ENDSELECT
  END classify"""
        reassigned = """VAR shifted:INTEGER BEGIN
    shifted=arg+2
    SELECT arg OF CASE(5):
      shifted=8
      IF shifted=7 THEN RETURN 99 ELSE RETURN 1 ENDIF
    ELSE: RETURN 3 ENDSELECT
  END slot_for"""
        real_cursor = '(supplied AND 255)/256.0+1.0'
        integer_cursor = '(supplied AND 1023)+4'
        cases = (
            ('early-match', 'REAL', early, real_cursor, 1, ((128, 41), (0, 17), (255, 17))),
            ('early-miss', 'REAL', early, real_cursor, 3, ((128, 17), (0, 41), (255, 41))),
            ('nested', 'REAL', nested, real_cursor, 1, ((128, 41), (64, 17))),
            ('sequential', 'REAL', sequential, real_cursor, 2, ((64, 41), (128, 17), (0, 17))),
            ('nested-continuation', 'REAL', nested_continuation, real_cursor, 2,
             ((64, 41), (128, 17), (0, 17))),
            ('loop', 'INTEGER', loop, integer_cursor, 3, ((1, 17), (0, 41), (1023, 41))),
            ('comparisons', 'REAL', comparisons, real_cursor, 1, ((128, 41), (0, 17), (255, 17))),
            ('for-bound', 'INTEGER', for_bound, integer_cursor, 1, ((1, 41), (2, 17))),
            ('truncated', 'REAL', rounded, '(supplied AND 255)/256.0+1.5', 1, ((128, 41), (127, 17))),
            ('round-ties', 'REAL', round_ties, '(supplied AND 255)/256.0-3.0', 1, ((128, 41), (127, 17))),
            ('repeat-label', 'INTEGER', repeat_label, integer_cursor, 1, ((1, 41), (2, 17))),
            ('joined-local', 'INTEGER', joined, integer_cursor, 1, ((1, 41), (2, 17), (0, 17))),
            ('derived-local', 'REAL', derived_local, real_cursor, 1, ((64, 41), (192, 41), (128, 17), (0, 17))),
            ('derived-call', 'INTEGER', derived_call, integer_cursor, 1, ((1, 41), (2, 17), (0, 17))),
            ('reflected', 'INTEGER', reflected, integer_cursor, 1, ((1, 41), (2, 17), (0, 17))),
            ('reassigned', 'INTEGER', reassigned, integer_cursor, 1, ((1, 41), (2, 17))),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, kind, body, cursor, opened, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor, opened=opened, after_pause='')
            lib = library.format(kind=kind, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        source = child.format(kind='REAL', cursor=real_cursor, opened=1, after_pause='cursor=1.0')
        lib = library.format(kind='REAL', body=early)
        values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                  for path, value in (('SUPPLIED', 128), ('FALLBACK', 17))]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)], variables=values, files=files)
        self.assertIn('file-transport', {item['code'] for item in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])

    def test_file_helper_if_keeps_argument_ranges_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
END slot_for
BEGIN END LIB"""
        real_compare = """BEGIN
  IF 1.5>arg THEN
    IF arg>=1.5 THEN RETURN 99 ELSE RETURN 1 ENDIF
  ENDIF
  IF arg>=1.5 THEN RETURN 3 ELSE RETURN 99 ENDIF"""
        rounded = """BEGIN
  IF NOT (TRUNC(arg)<>2) THEN
    IF arg>=2.0 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ELSE RETURN 3 ENDIF"""
        finite = """VAR chosen:INTEGER BEGIN
  SELECT arg OF CASE(5,7): chosen=2 ELSE: chosen=3 ENDSELECT
  IF chosen=2 THEN
    IF arg<>6 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ELSE RETURN 3 ENDIF"""
        lazy = """BEGIN
  IF (arg<>5) OR (10 DIV (arg-4)=10) THEN
    IF (4.5<arg) AND (arg<5.5) THEN RETURN 1 ELSE RETURN 3 ENDIF
  ELSE RETURN 99 ENDIF"""
        int_cursor = '(supplied AND 1023)+4'
        cases = (
            ('reversed-real', 'REAL', '(supplied AND 255)/256.0+1.0', real_compare, ((64, 41), (128, 17))),
            ('truncated-real', 'REAL', '(supplied AND 255)/256.0+1.5', rounded, ((128, 41), (127, 17))),
            ('finite-map', 'INTEGER', int_cursor, finite, ((1, 41), (3, 41), (2, 17))),
            ('short-circuit', 'INTEGER', int_cursor, lazy, ((1, 41), (0, 17))),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, kind, cursor, body, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor)
            lib = library.format(kind=kind, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        # The right operand runs when arg is 5. Its error must remain visible.
        bad = lazy.replace('arg-4', 'arg-5')
        source = child.format(kind='INTEGER', cursor=int_cursor)
        lib = library.format(kind='INTEGER', body=bad)
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('zero', result['error']['message'].lower())

    def test_file_helper_keeps_integer_ranges_through_real_widening(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
BEGIN END LIB"""
        forwarded = """BEGIN RETURN choose_slot((arg)) END slot_for
  ROUTINE choose_slot(wide:REAL):INTEGER BEGIN
    IF wide=5.5 THEN RETURN 99 ENDIF
    IF wide=5.0 THEN RETURN 1 ELSE RETURN 3 ENDIF
  END choose_slot"""
        returned = """BEGIN
    SELECT as_real(arg) OF
      CASE(5.5): RETURN 99
      CASE(5.0): RETURN 1
      ELSE: RETURN 3
    ENDSELECT
  END slot_for
  ROUTINE as_real(narrow:INTEGER):REAL BEGIN RETURN narrow END as_real"""
        rounded = """VAR wide:REAL BEGIN
    wide=ROUND(arg)
    IF wide=1.5 THEN RETURN 99 ENDIF
    IF TRUNC(wide)=2 THEN
      IF arg>=1.5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE RETURN 3 ENDIF
  END slot_for"""
        mapped = """VAR picked:INTEGER wide:REAL BEGIN
    SELECT arg OF CASE(5,7): picked=1 ELSE: picked=3 ENDSELECT
    wide=picked
    RETURN TRUNC(wide)
  END slot_for"""
        int_cursor = '(supplied AND 1023)+4'
        cases = (
            ('by-value', 'INTEGER', int_cursor, forwarded, ((1, 41), (2, 17))),
            ('return', 'INTEGER', int_cursor, returned, ((1, 41), (2, 17))),
            ('round-trip', 'REAL', '(supplied AND 255)/256.0+1.0', rounded, ((128, 41), (127, 17))),
            ('finite-map', 'INTEGER', int_cursor, mapped, ((1, 41), (3, 41), (2, 17))),
        )
        for mode, kind, cursor, body, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor)
            lib = library.format(kind=kind, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files={'data': {'hex': '29000000'}})
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        source = child.format(kind='INTEGER', cursor=int_cursor).replace('  PAUSE\n', '  PAUSE\n  cursor=6\n')
        lib = library.format(kind='INTEGER', body=forwarded)
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)], variables=values,
                                      files={'data': {'hex': '29000000'}})
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])

    def test_file_helper_keeps_argument_ranges_from_while_and_repeat(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
END slot_for
BEGIN END LIB"""
        while_exits = """VAR turns:INTEGER BEGIN
  turns=0
  WHILE ((arg<>5) OR (turns=0)) AND (turns<2) DO
    turns=turns+1
  ENDWHILE
  RETURN turns"""
        while_return = """BEGIN
  WHILE arg=1.5 DO
    IF arg>1.25 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ENDWHILE
  RETURN 3"""
        repeat_exits = """VAR turns,pinned:INTEGER BEGIN
  turns=0
  pinned=2
  REPEAT
    turns=turns+1
    IF turns=2 THEN pinned=4 ENDIF
  UNTIL ((arg=5) AND (turns=EVAL(pinned))) OR (turns=3)
  RETURN turns-1"""
        int_cursor = '(supplied AND 1023)+4'
        cases = (
            ('while-exits', 'INTEGER', int_cursor, while_exits, ((1, 41), (0, 17), (2, 17))),
            ('while-return', 'REAL', '(supplied AND 255)/256.0+1.0', while_return, ((128, 41), (127, 17))),
            ('repeat-capture', 'INTEGER', int_cursor, repeat_exits, ((1, 41), (0, 17), (2, 17))),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, kind, cursor, body, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor)
            lib = library.format(kind=kind, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        unbounded = """VAR turns:INTEGER BEGIN
  turns=0
  WHILE arg<>5 DO turns=turns+1 ENDWHILE
  RETURN 1"""
        source = child.format(kind='INTEGER', cursor=int_cursor)
        lib = library.format(kind='INTEGER', body=unbounded)
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=2)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('budget', result['error']['message'].lower())

    def test_file_helper_keeps_argument_ranges_through_for_bounds(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
END slot_for
BEGIN END LIB"""
        finite_stop = """VAR i,length,turns:INTEGER BEGIN
  SELECT arg OF CASE(5): length=1 ELSE: length=2 ENDSELECT
  turns=0
  FOR i=1 TO length DO turns=turns+1 ENDFOR
  RETURN turns"""
        descending = """VAR i,edge,chosen,scratch:INTEGER BEGIN
  SELECT arg OF CASE(5): edge=3 ELSE: edge=4 ENDSELECT
  chosen=3
  FOR i=edge DOWNTO i+edge-3 DO
    scratch=i-2
    chosen=scratch
  ENDFOR
  RETURN chosen"""
        small_range = """VAR i,turns:INTEGER BEGIN
  IF arg<7 THEN
    turns=0
    FOR i=4 TO arg DO turns=turns+1 ENDFOR
    RETURN turns
  ENDIF
  RETURN 3"""
        rounded_stop = """VAR i:INTEGER BEGIN
  FOR i=2 TO ROUND(arg) DO RETURN 1 ENDFOR
  RETURN 3"""
        int_cursor = '(supplied AND 1023)+4'
        cases = (
            ('finite-stop', 'INTEGER', int_cursor, finite_stop, ((1, 41), (2, 17))),
            ('descending', 'INTEGER', int_cursor, descending, ((1, 41), (2, 17))),
            ('small-range', 'INTEGER', int_cursor, small_range, ((0, 41), (1, 17), (3, 17))),
            ('rounded-stop', 'REAL', '(supplied AND 255)/256.0+1.0', rounded_stop, ((128, 41), (127, 17))),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, kind, cursor, body, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor)
            lib = library.format(kind=kind, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        invalid_stop = """VAR i:BYTE last:INTEGER BEGIN
  SELECT arg OF CASE(5): last=2 ELSE: last=256 ENDSELECT
  FOR i=3 TO last DO RETURN 1 ENDFOR
  RETURN 3"""
        reserved = """VAR i,saved:INTEGER BEGIN
  saved=arg
  FOR i=MAXINT-1 TO MAXINT DO
    IF saved=5 THEN RETURN 1 ENDIF
  ENDFOR
  RETURN 3"""
        reserved_start = """VAR i,saved:INTEGER BEGIN
  saved=arg
  FOR i=MAXINT TO 1 DO RETURN 1 ENDFOR
  IF saved=5 THEN RETURN 1 ELSE RETURN 3 ENDIF"""
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=2)]
        source = child.format(kind='INTEGER', cursor=int_cursor)
        failures = (('byte-stop', invalid_stop, 'BYTE FOR bounds'), ('reserved-step', reserved, 'MAXINT'),
                    ('reserved-start', reserved_start, 'MAXINT'))
        for mode, body, error in failures:
            with self.subTest(mode=mode):
                lib = library.format(kind='INTEGER', body=body)
                report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                              variables=values, files=files)
                self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn(error, result['error']['message'])

    def test_file_helper_keeps_argument_ranges_through_integer_reflection(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
END slot_for
BEGIN END LIB"""
        reflected = """VAR mirrored:INTEGER BEGIN
  mirrored=10-arg
  IF mirrored=5 THEN
    IF arg=5 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ELSE
    IF arg<>5 THEN RETURN 3 ELSE RETURN 99 ENDIF
  ENDIF"""
        composed = """VAR shifted,negated,mirrored:INTEGER BEGIN
  shifted=arg+2
  negated=-shifted
  mirrored=100-negated
  IF mirrored=107 THEN
    IF arg=5 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ELSE RETURN 3 ENDIF"""
        finite_map = """VAR chosen:INTEGER BEGIN
  SELECT arg OF CASE(5,7): chosen=1 ELSE: chosen=3 ENDSELECT
  RETURN 4-chosen"""
        reflected_bound = """VAR i:INTEGER BEGIN
  FOR i=2 TO 3-TRUNC(arg) DO RETURN 3 ENDFOR
  RETURN 1"""
        int_cursor = '(supplied AND 1023)+4'
        real_cursor = '(supplied AND 255)/256.0+1.5'
        cases = (
            ('reflected-local', 'INTEGER', int_cursor, reflected, ((1, 41), (0, 17), (2, 17))),
            ('composed', 'INTEGER', int_cursor, composed, ((1, 41), (2, 17))),
            ('finite-map', 'INTEGER', int_cursor, finite_map, ((1, 17), (3, 17), (2, 41))),
            ('rounded-reflection', 'REAL', real_cursor, 'BEGIN RETURN 3-TRUNC(arg)', ((128, 41), (127, 17))),
            ('reflected-bound', 'REAL', real_cursor, reflected_bound, ((128, 41), (127, 17))),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, kind, cursor, body, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor)
            lib = library.format(kind=kind, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        source = child.format(kind='INTEGER', cursor='(supplied AND 255)+(-2147483647-1)')
        lib = library.format(kind='INTEGER', body='VAR negated:INTEGER BEGIN negated=-arg RETURN negated')
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=0)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('overflow', result['error']['message'].lower())

    def test_file_helper_keeps_shared_argument_comparisons_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,other,peer,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for({formals}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  {setup}
  ready=NOT UNINIT(bank[slot_for({actuals})])
  PAUSE
  IF ready THEN READ bank[slot_for({actuals})](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for({formals}):INTEGER {body}
END slot_for
BEGIN END LIB"""
        parallel = """VAR low,high:INTEGER BEGIN
  low=arg+1
  high=arg+2
  IF low>=high THEN RETURN 99 ENDIF
  IF arg=5 THEN RETURN 1 ELSE RETURN 3 ENDIF"""
        crossing = """VAR reflected:INTEGER BEGIN
  reflected=11-arg
  IF arg<reflected THEN
    IF arg<=5 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ELSE
    IF arg>5 THEN RETURN 3 ELSE RETURN 99 ENDIF
  ENDIF"""
        rounded = """VAR left_value,right_value:INTEGER BEGIN
  left_value=ROUND(arg)+1
  right_value=4-ROUND(arg)
  IF left_value<right_value THEN RETURN 1 ELSE RETURN 3 ENDIF"""
        mixed_rounding = """BEGIN
  IF ROUND(arg)<>TRUNC(arg) THEN RETURN 3 ENDIF
  IF arg<1.5 THEN RETURN 1 ENDIF
  IF arg>=2.0 THEN RETURN 3 ENDIF
  RETURN 99"""
        ordered_rounding = """BEGIN
  IF ROUND(arg)<TRUNC(arg) THEN RETURN 3 ENDIF
  IF arg<= -2.0 THEN RETURN 3 ENDIF
  IF arg> -1.5 THEN RETURN 1 ENDIF
  RETURN 99"""
        wide_rounding = """BEGIN
  IF ROUND(arg)<TRUNC(arg) THEN RETURN 99 ENDIF
  IF ROUND(arg)>=TRUNC(arg)+2 THEN RETURN 99 ENDIF
  IF 4-TRUNC(arg)<=ROUND(arg) THEN
    IF arg>=2.0 THEN RETURN 3 ELSE RETURN 99 ENDIF
  ENDIF
  IF arg<2.0 THEN RETURN 1 ELSE RETURN 99 ENDIF"""
        alternating_rounding = """VAR equal:BOOLEAN BEGIN
  equal=ROUND(arg)=TRUNC(arg)
  IF equal THEN
    IF (arg>=1.5) AND (arg<2.0) THEN RETURN 99 ENDIF
    IF arg<1.5 THEN RETURN 1 ENDIF
  ELSE
    IF arg=2.5 THEN RETURN 99 ENDIF
  ENDIF
  RETURN 3"""
        mapped = """VAR left_value,right_value:INTEGER BEGIN
  SELECT arg OF
    CASE(5,7): left_value=1 right_value=2
    ELSE: left_value=2 right_value=1
  ENDSELECT
  IF left_value<right_value THEN
    IF arg<>6 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ELSE RETURN 3 ENDIF"""
        int_cursor = '(supplied AND 1023)+4'
        cases = (
            ('parallel', 'INTEGER', int_cursor, parallel, ((1, 41), (2, 17))),
            ('crossing', 'INTEGER', int_cursor, crossing, ((0, 41), (1, 41), (2, 17))),
            ('rounded', 'REAL', '(supplied AND 255)/256.0+1.0', rounded, ((127, 41), (128, 17))),
            ('mixed-rounding', 'REAL', '(supplied AND 511)/256.0+1.0', mixed_rounding,
             ((127, 41), (128, 17), (384, 17))),
            ('ordered-rounding', 'REAL', '(supplied AND 511)/256.0-3.0', ordered_rounding, ((384, 17), (385, 41))),
            ('wide-rounding', 'REAL', '(supplied AND 1023)/16.0+1.0', wide_rounding, ((15, 41), (16, 17))),
            ('alternating-rounding', 'REAL', '(supplied AND 1023)/16.0+1.0', alternating_rounding,
             ((7, 41), (8, 17), (24, 17))),
            ('mapped', 'INTEGER', int_cursor, mapped, ((1, 41), (3, 41), (2, 17))),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, kind, cursor, body, scenarios in cases:
            formals = 'arg:' + kind
            source = child.format(kind=kind, formals=formals, cursor=cursor, setup='', actuals='cursor')
            lib = library.format(formals=formals, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        formals = 'arg,second:INTEGER'
        source = child.format(kind='INTEGER', formals=formals, cursor=int_cursor,
                              setup='peer=(other AND 1023)+4', actuals='cursor,peer')
        lib = library.format(formals=formals, body='BEGIN IF arg=second THEN RETURN 99 ELSE RETURN 1 ENDIF')
        values = [dict(program='CHILD', path=path, type='INTEGER', value=1) for path in ('SUPPLIED', 'OTHER')]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 99', result['error']['message'])

    def test_file_helper_keeps_boolean_result_ranges_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(arg:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(arg:{kind}):INTEGER {body}
BEGIN END LIB"""
        branch_returns = """BEGIN
  IF matches(arg) THEN
    IF arg=5 THEN RETURN 1 ELSE RETURN 99 ENDIF
  ELSE RETURN 3 ENDIF
END slot_for
ROUTINE matches(n:INTEGER):BOOLEAN BEGIN
  IF n=5 THEN RETURN TRUE ELSE RETURN FALSE ENDIF
END matches"""
        boolean_select = """VAR choice:BOOLEAN BEGIN
  choice=matches(arg)
  SELECT choice OF
    CASE(TRUE): IF arg>=1.5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE: RETURN 3
  ENDSELECT
END slot_for
ROUTINE matches(n:REAL):BOOLEAN BEGIN RETURN n>=1.5 END matches"""
        forwarded_flag = """VAR choice:BOOLEAN BEGIN
  choice=(arg>=5) AND (arg<6)
  IF NOT relay((choice)) THEN RETURN 3 ENDIF
  IF arg=5 THEN RETURN 1 ELSE RETURN 99 ENDIF
END slot_for
ROUTINE relay(flag:BOOLEAN):BOOLEAN BEGIN RETURN flag END relay"""
        lazy_return = """BEGIN
  IF TRUE=matches(arg) THEN
    IF arg=5 THEN RETURN 1 ELSE RETURN 3 ENDIF
  ELSE RETURN 99 ENDIF
END slot_for
ROUTINE matches(n:INTEGER):BOOLEAN BEGIN RETURN (n<>5) OR (10 DIV (n-4)=10) END matches"""
        int_cursor = '(supplied AND 1023)+4'
        cases = (
            ('branch-returns', 'INTEGER', int_cursor, branch_returns, ((1, 41), (2, 17))),
            ('boolean-select', 'REAL', '(supplied AND 255)/256.0+1.0', boolean_select, ((128, 41), (127, 17))),
            ('forwarded-flag', 'INTEGER', int_cursor, forwarded_flag, ((1, 41), (0, 17), (2, 17))),
            ('lazy-return', 'INTEGER', int_cursor, lazy_return, ((1, 41), (0, 17))),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, kind, cursor, body, scenarios in cases:
            source = child.format(kind=kind, cursor=cursor)
            lib = library.format(kind=kind, body=body)
            for supplied, expected in scenarios:
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        source = child.format(kind='INTEGER', cursor=int_cursor)
        lib = library.format(kind='INTEGER', body=lazy_return.replace('n-4', 'n-5'))
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('zero', result['error']['message'].lower())

    def test_file_helper_preserves_affine_case_labels_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(value:{kind}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(value:{kind}):INTEGER BEGIN
  {dispatch}
END slot_for
ROUTINE shift(value:INTEGER):INTEGER BEGIN RETURN value+1 END shift
ROUTINE rounded(value:REAL):REAL BEGIN RETURN ROUND(value)+1 END rounded
ROUTINE truncated(value:REAL):INTEGER BEGIN RETURN TRUNC(value)+1 END truncated
ROUTINE pick(value:INTEGER):INTEGER BEGIN
  IF value=5 THEN RETURN 6 ELSE RETURN 5000 ENDIF
END pick
ROUTINE pick_real(value:REAL):INTEGER BEGIN
  IF value<1.75 THEN RETURN 2 ELSE RETURN 5000 ENDIF
END pick_real
BEGIN END LIB"""
        reflected = """SELECT shift(value) OF
    CASE(value+2,10-value): RETURN 99
    CASE(11-value): RETURN value-4
    CASE(6): RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        fixed = """SELECT 6.0 OF
    CASE(shift(value)): RETURN value-4
    CASE(11-value): RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        rounded = """SELECT rounded(value) OF
    CASE(ROUND(value)+2,4-ROUND(value),2.5): RETURN 99
    CASE(3-ROUND(value)): IF value<1.5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE: RETURN 3
  ENDSELECT"""
        truncated = """SELECT truncated(value) OF
    CASE(-1-TRUNC(value)): IF value> -2.0 THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE: RETURN 3
  ENDSELECT"""
        mapped_label = """SELECT shift(value) OF
    CASE(value+2): RETURN 99
    CASE(pick(value)): RETURN value-4
    CASE(11-value): RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        mapped_selector = """SELECT pick(value) OF
    CASE(shift(value)): RETURN value-4
    CASE(6): RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        mapped_rounded = """SELECT rounded(value) OF
    CASE(pick_real(value)): IF value<1.5 THEN RETURN 1 ELSE RETURN 99 ENDIF
    CASE(2): RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        mixed_rounding = """SELECT rounded(value) OF
    CASE(pick_real(value)): RETURN 1
    CASE(TRUNC(value)+1): IF value>=2.0 THEN RETURN 3 ELSE RETURN 99 ENDIF
    ELSE: RETURN 3
  ENDSELECT"""
        reflected_rounding = """SELECT 2-ROUND(value) OF
    CASE(2-TRUNC(value)):
      IF value> -1.5 THEN RETURN 1 ENDIF
      IF value<= -2.0 THEN RETURN 3 ENDIF
      RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        wide_positive = """SELECT rounded(value) OF
    CASE(TRUNC(value)): RETURN 99
    CASE(4-TRUNC(value)):
      IF (value>=1.5) AND (value<2.0) THEN RETURN 1 ELSE RETURN 99 ENDIF
    CASE(4-TRUNC(value)): RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        wide_negative = """SELECT 2-ROUND(value) OF
    CASE(1-TRUNC(value)): RETURN 99
    CASE(5+TRUNC(value)):
      IF (value> -2.0) AND (value<= -1.5) THEN RETURN 1 ELSE RETURN 99 ENDIF
    ELSE: RETURN 3
  ENDSELECT"""
        alternating_positive = """SELECT rounded(value) OF
    CASE(TRUNC(value)+1):
      IF (value>=1.5) AND (value<2.0) THEN RETURN 99 ENDIF
      IF value<1.5 THEN RETURN 1 ELSE RETURN 3 ENDIF
    CASE(3): IF value=2.5 THEN RETURN 99 ELSE RETURN 3 ENDIF
    ELSE: RETURN 3
  ENDSELECT"""
        alternating_negative = """SELECT 2-ROUND(value) OF
    CASE(2-TRUNC(value)):
      IF (value> -2.0) AND (value<= -1.5) THEN RETURN 99 ENDIF
      IF value> -1.5 THEN RETURN 1 ELSE RETURN 3 ENDIF
    CASE(4): IF value= -2.5 THEN RETURN 99 ELSE RETURN 3 ENDIF
    ELSE: RETURN 3
  ENDSELECT"""
        int_cursor = '(supplied AND 1023)+4'
        real_cursor = '(supplied AND 255)/256.0+1.0'
        mixed_cursor = '(supplied AND 511)/256.0+1.0'
        files = {'data': {'hex': '29000000'}}
        cases = (
            ('INTEGER', int_cursor, reflected, ((0, 17), (1, 41), (2, 17))),
            ('INTEGER', int_cursor, fixed, ((1, 41), (2, 17))),
            ('REAL', real_cursor, rounded, ((127, 41), (128, 17))),
            ('REAL', '(supplied AND 255)/256.0-2.0', truncated, ((0, 17), (1, 41))),
            ('INTEGER', int_cursor, mapped_label, ((1, 41), (2, 17))),
            ('INTEGER', int_cursor, mapped_selector, ((1, 41), (2, 17))),
            ('REAL', real_cursor, mapped_rounded, ((127, 41), (128, 17), (224, 17))),
            ('REAL', mixed_cursor, mixed_rounding, ((127, 41), (128, 17), (384, 17))),
            ('REAL', '(supplied AND 511)/256.0-3.0', reflected_rounding, ((128, 17), (384, 17), (385, 41))),
            ('REAL', '(supplied AND 1023)/16.0+1.0', wide_positive, ((7, 17), (8, 41), (15, 41), (16, 17))),
            ('REAL', '(supplied AND 1023)/16.0-64.0', wide_negative, ((992, 17), (993, 41), (1000, 41), (1001, 17))),
            ('REAL', '(supplied AND 1023)/16.0+1.0', alternating_positive, ((7, 41), (8, 17), (24, 17))),
            ('REAL', '(supplied AND 1023)/16.0-64.0', alternating_negative, ((984, 17), (1000, 17), (1001, 41))),
        )
        for kind, cursor, dispatch, samples in cases:
            source = child.format(kind=kind, cursor=cursor)
            lib = library.format(kind=kind, dispatch=dispatch)
            for supplied, expected in samples:
                with self.subTest(selector=dispatch.splitlines()[0], supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        dispatch = 'SELECT ROUND(value) OF CASE(TRUNC(value)): RETURN 99 ELSE: RETURN 1 ENDSELECT'
        source = child.format(kind='REAL', cursor=real_cursor)
        lib = library.format(kind='REAL', dispatch=dispatch)
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=0)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 99', result['error']['message'])

        dispatch = """SELECT rounded(value) OF
    CASE(pick_real(value)): RETURN 1
    CASE(TRUNC(value)+1): RETURN 99
    ELSE: RETURN 3
  ENDSELECT"""
        source = child.format(kind='REAL', cursor=mixed_cursor)
        lib = library.format(kind='REAL', dispatch=dispatch)
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 41)

        source = child.format(kind='REAL', cursor='(supplied AND 1023)/16.0+1.0')
        lib = library.format(kind='REAL', dispatch=mixed_rounding)
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 41)

        dispatch = 'SELECT rounded(value) OF CASE(TRUNC(value)+1): RETURN 99 ELSE: RETURN 1 ENDSELECT'
        lib = library.format(kind='REAL', dispatch=dispatch)
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=8)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 41)

    def test_file_helper_preserves_mapped_case_labels_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,cursor,result,fallback:INTEGER bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(value:INTEGER):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor=(supplied AND 1023)+4
  ready=NOT UNINIT(bank[slot_for(cursor)])
  PAUSE
  IF ready THEN READ bank[slot_for(cursor)](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(value:INTEGER):INTEGER BEGIN
  {dispatch}
END slot_for
ROUTINE pick(value:INTEGER):INTEGER BEGIN
  IF value=5 THEN RETURN 1 ELSE RETURN 2 ENDIF
END pick
BEGIN END LIB"""
        boolean_labels = """SELECT TRUE OF
    CASE(value=5): RETURN value-4
    CASE((value>=5) AND (value<8)): IF value=5 THEN RETURN 99 ELSE RETURN 3 ENDIF
    ELSE: RETURN 3
  ENDSELECT"""
        shared_boolean = """SELECT value=5 OF
    CASE(value<>5): RETURN 99
    CASE(value=5): IF value=5 THEN RETURN 1 ELSE RETURN 3 ENDIF
    ELSE: RETURN 99
  ENDSELECT"""
        shared_integer = """SELECT pick(value) OF
    CASE(3-pick(value)): RETURN 99
    CASE(1): RETURN value-4
    ELSE: RETURN 3
  ENDSELECT"""
        files = {'data': {'hex': '29000000'}}
        for dispatch, samples in ((boolean_labels, ((0, 17), (1, 41), (2, 17), (4, 17))),
                                  (shared_boolean, ((1, 41), (2, 17))),
                                  (shared_integer, ((1, 41), (2, 17)))):
            lib = library.format(dispatch=dispatch)
            for supplied, expected in samples:
                with self.subTest(selector=dispatch.splitlines()[0], supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', child), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        late_failure = """SELECT TRUE OF
    CASE(TRUE): RETURN 1
    CASE(10 DIV (value-5)=10): RETURN 3
    ELSE: RETURN 3
  ENDSELECT"""
        lib = library.format(dispatch=late_failure)
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1)]
        report, result = self.prepare([('MAIN', main), ('CHILD', child), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('zero', result['error']['message'].lower())

    def test_file_helper_keeps_by_value_boolean_expressions_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,cursor,result,fallback:INTEGER bank:ARRAY[3] OF FILE ready,enabled:BOOLEAN
ROUTINE slot_for({formals}):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for({actual})])
  PAUSE
  IF ready THEN READ bank[slot_for({actual})](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for({formals}):INTEGER {body}
BEGIN END LIB"""
        nested = """BEGIN RETURN choose_slot((arg=5)) END slot_for
ROUTINE choose_slot(flag:BOOLEAN):INTEGER BEGIN
  IF flag THEN RETURN 1 ELSE RETURN 3 ENDIF
END choose_slot"""
        pick = """BEGIN
  SELECT flag OF CASE(TRUE): RETURN 1 ELSE: RETURN 3 ENDSELECT
END slot_for"""
        cursor = '(supplied AND 1023)+4'
        staged = '((cursor=5) AND (10 DIV (cursor-4)=10))'
        files = {'data': {'hex': '29000000'}}
        cases = (
            ('nested', 'arg:INTEGER', 'cursor', nested),
            ('direct', 'flag:BOOLEAN', '(cursor=5)', pick),
            ('short-circuit', 'flag:BOOLEAN', staged, pick),
        )
        for mode, formals, actual, body in cases:
            source = child.format(formals=formals, cursor=cursor, actual=actual)
            lib = library.format(formals=formals, body=body)
            for supplied, expected in ((1, 41), (0, 17)):
                with self.subTest(mode=mode, supplied=supplied):
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        lib = library.format(formals='flag:BOOLEAN', body=pick)
        optional_guard = '((cursor=5) AND enabled)'
        source = child.format(formals='flag:BOOLEAN', cursor='4', actual=optional_guard)
        values = [dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assert_inputs(report, [('variable', 'CHILD', 'FALLBACK', 'conditional')])
        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 17)

        source = child.format(formals='flag:BOOLEAN', cursor='5', actual=optional_guard)
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=[*values, dict(program='CHILD', path='ENABLED',
                                                              type='BOOLEAN', value=True)], files=files)
        self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional') for path in ('ENABLED', 'FALLBACK')])
        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 41)

        source = child.format(formals='flag:BOOLEAN', cursor=cursor, actual=optional_guard)
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=[*values, dict(program='CHILD', path='SUPPLIED',
                                                              type='INTEGER', value=0)], files=files)
        self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                    for path in ('SUPPLIED', 'ENABLED', 'FALLBACK')])
        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 17)

        source = child.format(formals='flag:BOOLEAN', cursor=cursor, actual=staged.replace('cursor-4', 'cursor-5'))
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=[dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1)],
                                      files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('zero', result['error']['message'].lower())

    def test_file_helper_splits_staged_short_circuit_addresses_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,other,cursor,peer,result,fallback:INTEGER
    gates:ARRAY[5] OF BOOLEAN bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(flag:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor=(supplied AND 1023)+4
  peer=(other AND 1023)+4
  ready=NOT UNINIT(bank[slot_for({predicate})])
  PAUSE
  {after_pause}
  IF ready THEN READ bank[slot_for({predicate})](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(flag:BOOLEAN):INTEGER BEGIN
  IF flag THEN RETURN 1 ELSE RETURN 3 ENDIF
END slot_for
BEGIN END LIB"""
        and_test = '((cursor=5) AND ((peer=5) AND gates[peer]))'
        or_test = '((cursor<>5) OR ((peer=5) AND gates[peer]))'
        cases = (
            ('skip-outer-and', and_test, 0, 1023, None, 17),
            ('skip-inner-and', and_test, 1, 1023, None, 17),
            ('reached-true', and_test, 1, 1, True, 41),
            ('reached-false', and_test, 1, 1, False, 17),
            ('skip-outer-or', or_test, 0, 1023, None, 41),
            ('skip-inner-or', or_test, 1, 1023, None, 17),
            ('skip-wrapped-equality', f'({and_test}=TRUE)', 0, 1023, None, 17),
            ('reach-wrapped-inequality', f'(FALSE<>{or_test})', 1, 1, True, 41),
            ('invert-wrapped-equality', f'(FALSE={and_test})', 0, 1023, None, 41),
            ('invert-wrapped-inequality', f'({or_test}<>TRUE)', 1, 1, True, 17),
        )
        files = {'data': {'hex': '29000000'}}
        missing_gates = [{'uninitialized': True} for _ in range(4)]
        for mode, predicate, supplied, other, enabled, expected in cases:
            with self.subTest(mode=mode):
                source = child.format(predicate=predicate, after_pause='')
                values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                          for path, value in (('SUPPLIED', supplied), ('OTHER', other), ('FALLBACK', 17))]
                if enabled is not None:
                    values.append(dict(program='CHILD', path='GATES', type=['ARRAY', 5, ['BOOLEAN']],
                                       value=[*missing_gates, enabled]))
                report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                              variables=values, files=files)
                self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                            for path in ('SUPPLIED', 'OTHER', 'GATES[5]', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        lib = """PROGRAM LIB
ROUTINE slot_for(value:INTEGER):INTEGER BEGIN
  SELECT (value=5) AND (value<6) OF
    CASE(TRUE): RETURN value-4
    ELSE: RETURN 3
  ENDSELECT
END slot_for
BEGIN END LIB"""
        source = child.format(predicate='(cursor)', after_pause='').replace(
            'slot_for(flag:BOOLEAN)', 'slot_for(value:INTEGER)')
        for supplied, expected in ((0, 17), (1, 41)):
            with self.subTest(select_argument=supplied):
                values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                          for path, value in (('SUPPLIED', supplied), ('OTHER', 1023), ('FALLBACK', 17))]
                report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                              variables=values, files=files)
                self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                            for path in ('SUPPLIED', 'OTHER', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        source = child.format(predicate=and_test, after_pause='peer=6')
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=1),
                  dict(program='CHILD', path='OTHER', type='INTEGER', value=1),
                  dict(program='CHILD', path='GATES', type=['ARRAY', 5, ['BOOLEAN']],
                       value=[*missing_gates, True])]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                      variables=values, files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('FILE is not open', result['error']['message'])

        source = child.format(predicate='(matches((cursor),(peer)) AND gates[5])', after_pause='')
        source = source.replace('ROUTINE slot_for(flag:BOOLEAN):INTEGER FROM LIB',
                                'ROUTINE slot_for(flag:BOOLEAN):INTEGER FROM LIB\n'
                                'ROUTINE matches(first,second:INTEGER):BOOLEAN FROM LIB')
        lib = library.replace('BEGIN END LIB', """ROUTINE matches(first,second:INTEGER):BOOLEAN BEGIN
  IF first=5 THEN
    IF second=5 THEN RETURN TRUE ELSE RETURN FALSE ENDIF
  ELSE RETURN FALSE ENDIF
END matches
BEGIN END LIB""")
        values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                  for path, value in (('SUPPLIED', 1), ('OTHER', 2), ('FALLBACK', 17))]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        for row in report['inputs']:
            if row['path'] == 'GATES[5]':
                self.assertEqual(row['certainty'], 'conditional')
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 17)

    def test_file_helper_splits_staged_rounding_reads_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,other,result,fallback:INTEGER cursor,peer:REAL
    gates:ARRAY[5] OF BOOLEAN bank:ARRAY[3] OF FILE ready:BOOLEAN
ROUTINE slot_for(flag:BOOLEAN):INTEGER FROM LIB
ROUTINE gate_cell(value:REAL):INTEGER FROM LIB
ROUTINE forward_gate(value:REAL):INTEGER FROM LIB
ROUTINE both_gate(first,second:REAL):INTEGER FROM LIB
ROUTINE forward_pair(first,second:REAL):INTEGER FROM LIB
ROUTINE loop_gate(first,second:REAL):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor=(supplied AND 1023)/16.0+1.0
  peer=(other AND 1023)/16.0+1.0
  ready=NOT UNINIT(bank[slot_for({predicate})])
  PAUSE
  IF ready THEN READ bank[1](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(flag:BOOLEAN):INTEGER BEGIN
  IF flag THEN RETURN 1 ELSE RETURN 3 ENDIF
END slot_for
ROUTINE gate_cell(value:REAL):INTEGER BEGIN
  IF ROUND(value)=TRUNC(value) THEN RETURN 5 ELSE RETURN 6 ENDIF
END gate_cell
ROUTINE forward_gate(value:REAL):INTEGER BEGIN RETURN gate_cell(value) END forward_gate
ROUTINE both_gate(first,second:REAL):INTEGER BEGIN
  IF ROUND(first)<>TRUNC(first) THEN RETURN 6 ENDIF
  SELECT ROUND(second) OF
    CASE(TRUNC(second)): RETURN 5
    ELSE: RETURN 6
  ENDSELECT
END both_gate
ROUTINE forward_pair(first,second:REAL):INTEGER BEGIN RETURN both_gate((first),(second)) END forward_pair
ROUTINE loop_gate(first,second:REAL):INTEGER VAR chosen,counter:INTEGER BEGIN
  chosen=5
  WHILE ROUND(first)<>TRUNC(first) DO RETURN 6 ENDWHILE
  FOR counter=1 TO gate_cell(second)-5 DO chosen=6 ENDFOR
  RETURN chosen
END loop_gate
BEGIN END LIB"""
        and_test = '((ROUND(cursor)=TRUNC(cursor)) AND gates[5])'
        or_test = '((ROUND(cursor)<>TRUNC(cursor)) OR gates[5])'
        two_sources = '((ROUND(cursor)=TRUNC(cursor)) AND ((ROUND(peer)=TRUNC(peer)) AND gates[5]))'
        projected = '((ROUND(cursor)=TRUNC(cursor)) AND ((cursor<2.0) AND gates[TRUNC(cursor)+4]))'
        nested_flag = '((ROUND(cursor)=TRUNC(cursor)) AND gates[slot_for(ROUND(cursor)=TRUNC(cursor))+4])'
        nested_helper = '((ROUND(cursor)=TRUNC(cursor)) AND gates[gate_cell(cursor)])'
        forwarded = nested_helper.replace('gate_cell(cursor)', 'forward_gate(cursor)')
        nested_sources = two_sources.replace('gates[5]', 'gates[gate_cell(cursor)+gate_cell(peer)-5]')
        joined_sources = two_sources.replace('gates[5]', 'gates[both_gate((cursor),(peer))]')
        forwarded_sources = joined_sources.replace('both_gate(', 'forward_pair(')
        loop_sources = joined_sources.replace('both_gate(', 'loop_gate(')
        cases = (
            ('skip-and-at-tie', and_test, 8, 0, None, 17),
            ('skip-or-at-tie', or_test, 8, 0, None, 41),
            ('reach-and-true', and_test, 7, 0, True, 41),
            ('reach-and-false', and_test, 7, 0, False, 17),
            ('reach-or-false', or_test, 7, 0, False, 17),
            ('skip-inner-periodic', two_sources, 7, 8, None, 17),
            ('reach-inner-periodic', two_sources, 7, 7, True, 41),
            ('skip-projected', projected, 16, 0, None, 17),
            ('reach-projected', projected, 7, 0, True, 41),
            ('nested-boolean-address', nested_flag, 7, 0, True, 41),
            ('skip-nested-helper', nested_helper, 8, 0, None, 17),
            ('reach-nested-helper', nested_helper, 7, 0, True, 41),
            ('forwarded-helper', forwarded, 7, 0, True, 41),
            ('nested-address-two-sources', nested_sources, 7, 7, True, 41),
            ('single-helper-two-sources', joined_sources, 7, 7, True, 41),
            ('skip-single-helper-two-sources', joined_sources, 7, 8, None, 17),
            ('forward-two-sources', forwarded_sources, 7, 7, False, 17),
            ('loop-two-sources', loop_sources, 7, 7, True, 41),
        )
        files = {'data': {'hex': '29000000'}}
        for mode, predicate, supplied, other, enabled, expected in cases:
            with self.subTest(mode=mode):
                values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                          for path, value in (('SUPPLIED', supplied), ('OTHER', other), ('FALLBACK', 17))]
                if enabled is not None:
                    values.append(dict(program='CHILD', path='GATES', type=['ARRAY', 5, ['BOOLEAN']],
                                       value=[{'uninitialized': True} for _ in range(4)] + [enabled]))
                source = child.format(predicate=predicate)
                report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                              variables=values, files=files)
                self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                            for path in ('SUPPLIED', 'OTHER', 'GATES[5]', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        source = child.format(predicate=and_test.replace('gates[5]', 'gates[TRUNC(cursor)+4]'))
        values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                  for path, value in (('SUPPLIED', 16), ('OTHER', 0), ('FALLBACK', 17))]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 6', result['error']['message'])

        source = child.format(predicate=nested_helper.replace('ROUND(cursor)=', 'ROUND(cursor)<>'))
        values[0] = dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=8)
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 6', result['error']['message'])

        source = child.format(predicate=joined_sources.replace('ROUND(peer)=', 'ROUND(peer)<>'))
        values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                  for path, value in (('SUPPLIED', 7), ('OTHER', 8), ('FALLBACK', 17))]
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                      variables=values, files=files)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 6', result['error']['message'])

        source = child.format(predicate=and_test).replace(
            '  IF ready THEN READ bank[1]', f'  cursor=1.5\n  IF ready THEN READ bank[slot_for({and_test})]')
        values[0] = dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=7)
        values.append(dict(program='CHILD', path='GATES', type=['ARRAY', 5, ['BOOLEAN']],
                           value=[{'uninitialized': True} for _ in range(4)] + [True]))
        report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                      variables=values, files=files)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('FILE is not open', result['error']['message'])

    def test_file_helper_defers_optional_named_reference_reads(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:REAL gate,ready:BOOLEAN bank:ARRAY[3] OF FILE
ROUTINE guarded_slot(flag,enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE early_slot(flag,enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE case_slot(flag,enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE forward_slot(flag,enabled:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor=(supplied AND 1023)/16.0+1.0
  ready=NOT UNINIT(bank[{routine}(ROUND(cursor)=TRUNC(cursor),{gate})])
  PAUSE
  IF ready THEN READ bank[1](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE guarded_slot(flag,enabled:BOOLEAN):INTEGER BEGIN
  IF flag THEN IF enabled THEN RETURN 1 ENDIF ENDIF
  RETURN 3
END guarded_slot
ROUTINE early_slot(flag,enabled:BOOLEAN):INTEGER BEGIN
  IF NOT flag THEN RETURN 3 ENDIF
  IF enabled THEN RETURN 1 ELSE RETURN 3 ENDIF
END early_slot
ROUTINE case_slot(flag,enabled:BOOLEAN):INTEGER BEGIN
  SELECT flag OF
    CASE(TRUE): IF enabled THEN RETURN 1 ELSE RETURN 3 ENDIF
    ELSE: RETURN 3
  ENDSELECT
END case_slot
ROUTINE forward_slot(flag,enabled:BOOLEAN):INTEGER BEGIN
  RETURN guarded_slot(flag,enabled)
END forward_slot
BEGIN END LIB"""
        files = {'data': {'hex': '29000000'}}
        for routine in ('guarded_slot', 'early_slot', 'case_slot', 'forward_slot'):
            source = child.format(routine=routine, gate='gate')
            for supplied, enabled, expected in ((8, None, 17), (7, True, 41), (7, False, 17)):
                with self.subTest(routine=routine, supplied=supplied, enabled=enabled):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                              dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                    if enabled is not None:
                        values.append(dict(program='CHILD', path='GATE', type='BOOLEAN', value=enabled))
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'GATE', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        source = child.format(routine='guarded_slot', gate='(gate)')
        values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=8),
                  dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
        _, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                 variables=values, files=files)
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('uninitialized', result['error']['message'].lower())

    def test_nested_file_subscript_defers_optional_named_reference(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,other,result,fallback:INTEGER cursor,peer:REAL
    gate,ready:BOOLEAN gates:ARRAY[5] OF BOOLEAN bank:ARRAY[3] OF FILE
ROUTINE slot_for(flag:BOOLEAN):INTEGER FROM LIB
ROUTINE route(first,second:REAL; enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE forward_route(first,second:REAL; enabled:BOOLEAN):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','data')
  cursor=(supplied AND 1023)/16.0+1.0
  peer=(other AND 1023)/16.0+1.0
  ready=NOT UNINIT(bank[slot_for((ROUND(cursor)=TRUNC(cursor)) AND
          ((ROUND(peer)=TRUNC(peer)) AND gates[{routine}((cursor),(peer),gate)]))])
  PAUSE
  IF ready THEN READ bank[1](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(flag:BOOLEAN):INTEGER BEGIN
  IF flag THEN RETURN 1 ELSE RETURN 3 ENDIF
END slot_for
ROUTINE route(first,second:REAL; enabled:BOOLEAN):INTEGER VAR i,turns,edge:INTEGER BEGIN
  IF (ROUND(first)<>TRUNC(first)) OR (ROUND(second)<>TRUNC(second)) THEN RETURN 6 ENDIF
  {body}
  RETURN 3
END route
ROUTINE forward_route(first,second:REAL; enabled:BOOLEAN):INTEGER BEGIN
  RETURN route((first),(second),enabled)
END forward_route
ROUTINE stop_at(start:INTEGER; enabled:BOOLEAN):INTEGER BEGIN
  IF start=1 THEN IF enabled THEN RETURN 1 ENDIF ENDIF
  RETURN 0
END stop_at
BEGIN END LIB"""
        bodies = (
            ('early-return', """IF first>=2.0 THEN RETURN 3 ENDIF
  IF enabled THEN RETURN 5 ENDIF"""),
            ('while-exit', """turns=0
  WHILE (turns=0) OR ((first<2.0) AND (turns=1)) DO
    turns=turns+1
    IF turns=2 THEN IF enabled THEN RETURN 5 ENDIF ENDIF
  ENDWHILE"""),
            ('while-test', """turns=0
  WHILE (turns=0) OR ((first<2.0) AND (turns=1)) OR ((turns=2) AND enabled) DO
    turns=turns+1
    IF turns=3 THEN RETURN 5 ENDIF
  ENDWHILE"""),
            ('repeat-return', """turns=0
  REPEAT
    turns=turns+1
    IF turns=1 THEN
      IF first>=2.0 THEN RETURN 3 ENDIF
    ELSE
      IF enabled THEN RETURN 5 ENDIF
    ENDIF
  UNTIL turns=2"""),
            ('repeat-capture', """turns=0
  REPEAT
    IF first>=2.0 THEN RETURN 3 ENDIF
    turns=turns+1
  UNTIL (turns=2) OR EVAL(enabled)
  IF turns=1 THEN RETURN 5 ENDIF"""),
            ('for-body', """IF first>=2.0 THEN edge=0 ELSE edge=1 ENDIF
  FOR i=1 TO edge DO IF enabled THEN RETURN 5 ENDIF ENDFOR"""),
            ('for-final-bound', """IF first>=2.0 THEN edge=2 ELSE edge=1 ENDIF
  FOR i=edge TO stop_at((i),enabled) DO RETURN 5 ENDFOR"""),
        )
        files = {'data': {'hex': '29000000'}}
        gates = [{'uninitialized': True}, {'uninitialized': True}, False, {'uninitialized': True}, True]
        cases = (('route', 16, None, 17), ('route', 7, True, 41),
                 ('forward_route', 16, None, 17), ('forward_route', 7, False, 17))
        for shape, body in bodies:
            lib = library.format(body=body)
            for routine, supplied, gate, expected in cases:
                with self.subTest(shape=shape, routine=routine, supplied=supplied, gate=gate):
                    source = child.format(routine=routine)
                    values = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                              for path, value in (('SUPPLIED', supplied), ('OTHER', 7), ('FALLBACK', 17))]
                    values.append(dict(program='CHILD', path='GATES', type=['ARRAY', 5, ['BOOLEAN']], value=gates))
                    if gate is not None:
                        values.append(dict(program='CHILD', path='GATE', type='BOOLEAN', value=gate))
                    report, result = self.prepare([('MAIN', main), ('CHILD', source), ('LIB', lib)],
                                                  variables=values, files=files)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                                for path in ('SUPPLIED', 'OTHER', 'GATE', 'GATES[3]', 'GATES[5]', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_nested_file_subscript_captures_optional_projected_reference(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE enabled:BOOLEAN unused_flag:BOOLEAN ENDSTRUCTURE
VAR supplied,other,seed,result,fallback,index_calls:INTEGER cursor,peer:REAL
    ready:BOOLEAN gates:ARRAY[5] OF BOOLEAN bank:ARRAY[3] OF FILE
    prefs:pref_t flags:ARRAY[2] OF BOOLEAN rows:ARRAY[2] OF pref_t
ROUTINE slot_for(flag:BOOLEAN):INTEGER FROM LIB
ROUTINE route(first,second:REAL; enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE forward_route(first,second:REAL; enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE next_index:INTEGER BEGIN
  index_calls=index_calls+1
  RETURN 1
END next_index
BEGIN
  index_calls=0
  OPEN FILE bank[1]('RB','data')
  cursor=(supplied AND 1023)/16.0+1.0
  peer=(other AND 1023)/16.0+1.0
  ready=NOT UNINIT(bank[slot_for((ROUND(cursor)=TRUNC(cursor)) AND
          ((ROUND(peer)=TRUNC(peer)) AND gates[{routine}((cursor),(peer),{argument})]))])
  PAUSE
  IF ready THEN READ bank[1](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(flag:BOOLEAN):INTEGER BEGIN
  IF flag THEN RETURN 1 ELSE RETURN 3 ENDIF
END slot_for
ROUTINE route(first,second:REAL; enabled:BOOLEAN):INTEGER VAR i:INTEGER BEGIN
  IF (ROUND(first)<>TRUNC(first)) OR (ROUND(second)<>TRUNC(second)) THEN RETURN 6 ENDIF
  IF first>=2.0 THEN RETURN 3 ENDIF
  FOR i=1 TO 1 DO IF enabled THEN RETURN 5 ENDIF ENDFOR
  RETURN 3
END route
ROUTINE forward_route(first,second:REAL; enabled:BOOLEAN):INTEGER BEGIN
  RETURN route((first),(second),enabled)
END forward_route
BEGIN END LIB"""
        files = {'data': {'hex': '29000000'}}
        missing = {'uninitialized': True}
        gates = [missing, missing, False, missing, True]
        record = ['STRUCTURE', 'PREF_T', [['ENABLED', ['BOOLEAN']], ['UNUSED_FLAG', ['BOOLEAN']]]]

        def variable(path, spec, value):
            return dict(program='CHILD', path=path, type=spec, value=value)

        def run(argument, supplied, seed=None, extras=(), routine='route'):
            source = child.format(routine=routine, argument=argument)
            values = [variable(path, 'INTEGER', value)
                      for path, value in (('SUPPLIED', supplied), ('OTHER', 7), ('FALLBACK', 17))]
            values.append(variable('GATES', ['ARRAY', 5, ['BOOLEAN']], gates))
            if seed is not None:
                values.append(variable('SEED', 'INTEGER', seed))
            return self.prepare([('MAIN', main), ('CHILD', source), ('LIB', library)],
                                variables=values + list(extras), files=files)

        selections = (
            ('prefs.enabled', ('PREFS.ENABLED',), None, [
                variable('PREFS', record, {'ENABLED': True, 'UNUSED_FLAG': missing})]),
            ('flags[(seed AND 1)+1]', ('SEED', 'FLAGS[1]', 'FLAGS[2]'), 1, [
                variable('FLAGS', ['ARRAY', 2, ['BOOLEAN']], [missing, True])]),
            ('rows[(seed AND 1)+1].enabled', ('SEED', 'ROWS[1].ENABLED', 'ROWS[2].ENABLED'), 1, [
                variable('ROWS', ['ARRAY', 2, record], [
                    {'ENABLED': missing, 'UNUSED_FLAG': missing}, {'ENABLED': True, 'UNUSED_FLAG': missing}])]),
        )
        for argument, inputs, seed, extras in selections:
            for supplied, given, routine, expected in ((16, (), 'route', 17),
                                                        (7, extras, 'forward_route', 41)):
                with self.subTest(argument=argument, supplied=supplied, routine=routine):
                    report, result = run(argument, supplied, seed, given, routine)
                    self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional')
                                               for path in ('SUPPLIED', 'OTHER', *inputs,
                                                            'GATES[3]', 'GATES[5]', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

        argument = 'flags[(seed AND 1)+1]'
        _, result = run(argument, 16)
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('uninitialized', result['error']['message'].lower())
        _, result = run(argument, 8)
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 17)

        _, result = run('(prefs.enabled)', 16)
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('uninitialized', result['error']['message'].lower())

        report, result = run('flags[(seed AND 1)+2]', 16, 1)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 3', result['error']['message'])

        report, result = run('flags[next_index()]', 16)
        self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['INDEX_CALLS'], 1)
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 17)

    def test_projected_file_helper_arguments_keep_shared_selector_ranges(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:{kind} ready:BOOLEAN
    labels:ARRAY[2] OF INTEGER flags:ARRAY[2] OF BOOLEAN
    gates:ARRAY[5] OF BOOLEAN bank:ARRAY[3] OF FILE
ROUTINE slot_for(flag:BOOLEAN):INTEGER FROM LIB
ROUTINE label_index(first:REAL):INTEGER FROM LIB
ROUTINE route(first:REAL; label_code:INTEGER; enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE forward_route(first:REAL; enabled:BOOLEAN; label_code:INTEGER):INTEGER FROM LIB
ROUTINE route_read(first:REAL; label_code:INTEGER):INTEGER FROM LIB
BEGIN
  labels[1]=1
  labels[2]=2
  OPEN FILE bank[1]('RB','data')
  cursor={cursor}
  ready=NOT UNINIT(bank[slot_for(gates[{call}])])
  PAUSE
  IF ready THEN READ bank[1](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE slot_for(flag:BOOLEAN):INTEGER BEGIN
  IF flag THEN RETURN 1 ELSE RETURN 3 ENDIF
END slot_for
ROUTINE label_index(first:REAL):INTEGER BEGIN
  IF first>={boundary} THEN RETURN 2 ELSE RETURN 1 ENDIF
END label_index
ROUTINE route(first:REAL; label_code:INTEGER; enabled:BOOLEAN):INTEGER VAR code_copy:INTEGER BEGIN
  code_copy=label_code
  IF first>={boundary} THEN RETURN 3 DIV (code_copy-1) ENDIF
  IF enabled THEN RETURN 5 ELSE RETURN 3 ENDIF
END route
ROUTINE forward_route(first:REAL; enabled:BOOLEAN; label_code:INTEGER):INTEGER BEGIN
  RETURN route((first),label_code,enabled)
END forward_route
ROUTINE route_read(first:REAL; label_code:INTEGER):INTEGER VAR code_copy:INTEGER BEGIN
  code_copy=label_code
  IF first>={boundary} THEN RETURN 3 DIV (code_copy-1) ENDIF
  RETURN 5
END route_read
BEGIN END LIB"""
        files = {'data': {'hex': '29000000'}}
        missing = {'uninitialized': True}
        cases = (
            ('linked-index', 'REAL', '(supplied AND 1023)/16.0+1.0', '2.0', 'label_index((cursor))', 7, 16),
            ('rounded-index', 'REAL', '(supplied AND 31)/32.0+1.0', '1.5', 'ROUND(cursor)', 15, 16),
            ('widened-integer', 'INTEGER', '(supplied AND 1023)+1', '2.0', 'label_index((cursor))', 0, 1),
        )
        for shape, kind, cursor, boundary, index, low, high in cases:
            label, flag = f'labels[{index}]', f'flags[{index}]'
            calls = ((f'route((cursor),{label},{flag})', True),
                     (f'forward_route((cursor),{flag},{label})', True),
                     (f'route_read((cursor),{label})', False))
            for call, reads_flag in calls:
                for supplied, enabled, expected in ((low, True, 41), (high, None, 17)):
                    with self.subTest(shape=shape, call=call, supplied=supplied):
                        variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                                     for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                        variables.append(dict(program='CHILD', path='GATES', type=['ARRAY', 5, ['BOOLEAN']],
                                              value=[missing, missing, False, missing, True]))
                        if reads_flag and enabled is not None:
                            variables.append(dict(program='CHILD', path='FLAGS', type=['ARRAY', 2, ['BOOLEAN']],
                                                  value=[enabled, missing]))
                        project = [('MAIN', main), ('CHILD', child.format(kind=kind, cursor=cursor, call=call)),
                                   ('LIB', library.format(boundary=boundary))]
                        report, result = self.prepare(project, variables=variables, files=files)
                        paths = ('SUPPLIED', 'GATES[3]', 'GATES[5]', 'FALLBACK')
                        if reads_flag:
                            paths += ('FLAGS[1]',)
                        self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional') for path in paths])
                        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                        self.assertEqual(result['status'], 'completed', result['error'])
                        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_helper_keeps_exact_windows_from_earlier_array_arguments(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN"""
        child = """PROGRAM CHILD
VAR supplied,result,fallback:INTEGER cursor:REAL ready,probe:BOOLEAN
    labels:ARRAY[3] OF INTEGER grid:ARRAY[2,2] OF INTEGER
    flags:ARRAY[2] OF BOOLEAN gates:ARRAY[5] OF BOOLEAN bank:ARRAY[3] OF FILE
ROUTINE file_slot(flag:BOOLEAN):INTEGER FROM LIB
ROUTINE label_index(first:REAL):INTEGER FROM LIB
ROUTINE probe_index(first:REAL; allow:BOOLEAN):INTEGER FROM LIB
ROUTINE route(label_code:INTEGER; first:REAL; enabled:BOOLEAN):INTEGER FROM LIB
ROUTINE route_read(label_code:INTEGER; first:REAL):INTEGER FROM LIB
BEGIN
  labels[1]=1
  labels[2]=2
  labels[3]=1
  grid[1,1]=1
  grid[2,2]=2
  OPEN FILE bank[1]('RB','data')
  cursor={sign}((supplied AND 1023)/16.0+1.0)
  ready=NOT UNINIT(bank[file_slot(gates[{call}])])
  PAUSE
  IF ready THEN READ bank[1](result) ELSE result=fallback ENDIF
  CLOSE FILE bank[1]
END CHILD"""
        library = """PROGRAM LIB
ROUTINE file_slot(flag:BOOLEAN):INTEGER BEGIN
  IF flag THEN RETURN 1 ELSE RETURN 3 ENDIF
END file_slot
ROUTINE label_index(first:REAL):INTEGER BEGIN
  IF ROUND(first)=TRUNC(first) THEN RETURN 1 ELSE RETURN 2 ENDIF
END label_index
ROUTINE probe_index(first:REAL; allow:BOOLEAN):INTEGER BEGIN
  IF ROUND(first)<>TRUNC(first) THEN RETURN 2 ENDIF
  IF allow THEN RETURN 1 ELSE RETURN 3 ENDIF
END probe_index
ROUTINE route(label_code:INTEGER; first:REAL; enabled:BOOLEAN):INTEGER VAR code_copy:INTEGER BEGIN
  code_copy=label_code
  IF ROUND(first)<>TRUNC(first) THEN RETURN 3 DIV (code_copy-1) ENDIF
  IF enabled THEN RETURN 5 ELSE RETURN 3 ENDIF
END route
ROUTINE route_read(label_code:INTEGER; first:REAL):INTEGER VAR code_copy:INTEGER BEGIN
  code_copy=label_code
  IF ROUND(first)<>TRUNC(first) THEN RETURN 3 DIV (code_copy-1) ENDIF
  RETURN 5
END route_read
BEGIN END LIB"""
        missing = {'uninitialized': True}
        files = {'data': {'hex': '29000000'}}
        index = 'label_index((cursor))'
        shapes = (
            ('value-and-reference', f'route(labels[{index}],(cursor),flags[{index}])', ('FLAGS[1]',)),
            ('deferred-index', 'route(labels[probe_index((cursor),probe)],(cursor),flags[1])', ('PROBE', 'FLAGS[1]')),
            ('two-subscripts', f'route_read(grid[{index},{index}],(cursor))', ()),
        )
        for shape, call, extra_paths in shapes:
            for sign in ('', '-'):
                for supplied, reads_cell, expected in ((7, True, 41), (8, False, 17), (24, True, 41)):
                    with self.subTest(shape=shape, sign=sign, supplied=supplied):
                        variables = [dict(program='CHILD', path=path, type='INTEGER', value=value)
                                     for path, value in (('SUPPLIED', supplied), ('FALLBACK', 17))]
                        variables.append(dict(program='CHILD', path='GATES', type=['ARRAY', 5, ['BOOLEAN']],
                                              value=[missing, missing, False, missing, True]))
                        if reads_cell and 'FLAGS[1]' in extra_paths:
                            variables.append(dict(program='CHILD', path='FLAGS', type=['ARRAY', 2, ['BOOLEAN']],
                                                  value=[True, missing]))
                        if reads_cell and 'PROBE' in extra_paths:
                            variables.append(dict(program='CHILD', path='PROBE', type='BOOLEAN', value=False))
                        project = [('MAIN', main), ('CHILD', child.format(sign=sign, call=call)), ('LIB', library)]
                        report, result = self.prepare(project, variables=variables, files=files)
                        paths = ('SUPPLIED', 'GATES[3]', 'GATES[5]', 'FALLBACK', *extra_paths)
                        self.assert_inputs(report, [('variable', 'CHILD', path, 'conditional') for path in paths])
                        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                        self.assertEqual(result['status'], 'completed', result['error'])
                        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_unproved_case_label_before_pause_wait_stays_unresolved(self):
        main = """PROGRAM MAIN
VAR supplied,s,wanted:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT 7 OF
    {labels}
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[wanted]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        for labels in ('CASE(supplied*supplied): wanted=2 CASE(7): wanted=2',
                       'CASE(7): wanted=2 CASE(supplied*supplied): wanted=2'):
            with self.subTest(labels=labels):
                report, _ = self.prepare([('MAIN', main.format(labels=labels)), ('CHILD', child)], replay=False)
                self.assertIn('condition-source', [item['code'] for item in report['unresolved']])

    def test_launch_and_resume_when_each_branch_waits_for_the_requested_child(self):
        main = """PROGRAM MAIN
TYPE slot_t=STRUCTURE number:INTEGER ENDSTRUCTURE
VAR supplied,source,published,before,after,mark,total,turn,bad,unused,s:INTEGER
    slot:slot_t cleared:BOOLEAN
BEGIN
  source=(supplied AND 1)+4
  slot.number=2 total=0
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT source+1 OF
    CASE(5): WAIT FOR PAUSE PROGRAM[EVAL(source-2)] mark=6
    ELSE: WAIT FOR PAUSE PROGRAM[EVAL(source-3)] mark=7
  ENDSELECT
  WAIT FOR PAUSE PROGRAM[mark-source]
  before=published
  CONT_TASK('CHILD',s)
  IF source=4 THEN
    USING slot DO
      FOR turn=1 TO 2 DO
        WAIT FOR PAUSE PROGRAM[EVAL(number)]
        total=total*10+turn
      ENDFOR
    ENDUSING
  ELSE
    WAIT FOR PAUSE PROGRAM[EVAL(source-3)]
    total=34
  ENDIF
  cleared=UNINIT(turn)
  after=published
  IF (before<>21) OR (after<>42) THEN bad=unused ENDIF
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
  SET_VAR(entry,'MAIN','published',42,s)
  PAUSE
END CHILD
"""
        for supplied, total in ((0, 12), (1, 34)):
            with self.subTest(supplied=supplied):
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=variables)
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['MAIN']['values']
                self.assertEqual((values['BEFORE'], values['AFTER'], values['TOTAL'], values['CLEARED']),
                                 (21, 42, total, True))
                self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * 3
                                      + ['task-continuation'] + ['task-wait'] * 2 + ['task-continuation'])

    def test_launch_stays_unresolved_when_any_branch_lacks_the_requested_wait(self):
        main = """PROGRAM MAIN
VAR supplied,source,s,mark:INTEGER
BEGIN
  source=(supplied AND 1023)+4
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  SELECT source+1 OF
    CASE(5): WAIT FOR PAUSE PROGRAM[2]
    ELSE: {alternate}
  ENDSELECT
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = "PROGRAM CHILD BEGIN PAUSE END CHILD"
        for alternate in ('mark=7', 'WAIT FOR PAUSE PROGRAM[3]'):
            with self.subTest(alternate=alternate):
                project = [('MAIN', main.format(alternate=alternate)), ('CHILD', child)]
                report, _ = self.prepare(project, replay=False)
                self.assertIn('condition-source', [item['code'] for item in report['unresolved']])

    def test_first_branch_waits_keep_private_file_cursor_correlated_after_launch(self):
        main = """PROGRAM MAIN
VAR stream:FILE supplied,choice,marker,published,unused,s:INTEGER
BEGIN
  choice=supplied AND 1
  OPEN FILE stream('RB','sample')
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  IF choice=0 THEN
    SET_FILE_POS(stream,1,s)
    WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(stream))-1]
    marker=1
  ELSE
    SET_FILE_POS(stream,2,s)
    WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(stream))]
    marker=0
  ENDIF
  WAIT FOR PAUSE PROGRAM[BYTES_LEFT(EVAL(stream))-marker]
  IF published<>21 THEN WRITE(unused) ENDIF
  CLOSE FILE stream
  CONTINUE PROGRAM[2]
END MAIN
"""
        child = """PROGRAM CHILD
VAR entry,s:INTEGER
BEGIN
  SET_VAR(entry,'MAIN','published',21,s)
  PAUSE
END CHILD
"""
        for supplied in (0, 1):
            with self.subTest(supplied=supplied):
                variables = [dict(program='MAIN', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], variables=variables,
                                              files={'sample': 'abcd'})
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['MAIN']['values']['MARKER'], 1 - supplied)
                self.assert_inputs(report, [('variable', 'MAIN', 'SUPPLIED', 'required')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait'] * 3 + ['task-continuation'])

    def test_file_query_returns_through_linked_and_forwarding_routines(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  {more}
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2,2] OF FILE cursor:REAL supplied,bias,score,outcome,unused:INTEGER
ROUTINE tally(handles:ARRAY[*,*] OF FILE; row:REAL; amount:INTEGER):INTEGER FROM LIB
ROUTINE opened(handles:ARRAY[*,*] OF FILE; row:REAL; amount:INTEGER):BOOLEAN FROM LIB
ROUTINE score_now:INTEGER
BEGIN
  RETURN tally(bank,cursor,bias)
END score_now
ROUTINE ready:BOOLEAN
BEGIN
  RETURN opened(bank,cursor,bias)
END ready
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  bias=5
  {setup}
  {use_result}
  {close}
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE column_number(row:REAL; amount:INTEGER):INTEGER
BEGIN
  row=2.75
  amount=40
  PAUSE
  RETURN 2
END column_number
ROUTINE later(amount:INTEGER):INTEGER
BEGIN
  amount=90
  PAUSE
  RETURN 100
END later
ROUTINE tally(handles:ARRAY[*,*] OF FILE; row:REAL; amount:INTEGER):INTEGER
BEGIN
  RETURN amount+BYTES_LEFT(handles[TRUNC(row)][column_number(row,amount)])+later(amount)
END tally
ROUTINE opened(handles:ARRAY[*,*] OF FILE; row:REAL; amount:INTEGER):BOOLEAN
BEGIN
  RETURN NOT UNINIT(handles[TRUNC(row)][column_number(row,amount)])
END opened
BEGIN
END LIB
"""
        score = """score={expression}
  IF score={low} THEN
    outcome=1
  ELSE
    IF score={high} THEN outcome=2 ELSE outcome=unused ENDIF
  ENDIF"""
        selection = """SELECT score_now() OF
    CASE(109): outcome=1
    CASE(111): outcome=2
    ELSE: outcome=unused
  ENDSELECT"""
        second_only = "OPEN FILE bank[2,2]('RB','second')"
        close_second = 'CLOSE FILE bank[2,2]'
        for mode, use_result, scores in (
            ('assignment', score.format(expression='score_now()', low=109, high=111), (109, 111)),
            ('expression', score.format(expression='bias+score_now()', low=114, high=116), (114, 116)),
            ('select', selection, ()),
            ('condition', 'IF ready() THEN outcome=2 ELSE outcome=1 ENDIF', ()),
        ):
            conditional = mode == 'condition'
            setup = second_only if conditional else "OPEN FILE bank[1,2]('RB','first') " + second_only
            close = close_second if conditional else 'CLOSE FILE bank[1,2] ' + close_second
            more = '' if conditional else "WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)"
            source = child.format(setup=setup, use_result=use_result, close=close)
            for supplied, outcome in ((64, 1), (192, 2)):
                with self.subTest(mode=mode, outcome=outcome):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main.format(more=more)), ('CHILD', source), ('LIB', library)],
                        variables=values, files={'first': 'ABCD', 'second': 'ABCDEF'},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    pauses = 1 if conditional else 2
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], outcome)
                    self.assertEqual(actual['BIAS'], 40 if conditional else 90)
                    self.assertEqual(actual['CURSOR'], 2.75)
                    if scores:
                        self.assertEqual(actual['SCORE'], scores[outcome - 1])

    def test_linked_file_argument_keeps_a_rounded_index_through_two_pauses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[{dimensions}] OF FILE cursor:REAL supplied,outcome,unused:INTEGER
ROUTINE emit(prefix:INTEGER; stream:{formal}; amount:INTEGER) FROM LIB
ROUTINE column_number:INTEGER
BEGIN
  cursor=2.75
  PAUSE
  RETURN 2
END column_number
ROUTINE next_amount:INTEGER
BEGIN
  cursor=1.75
  PAUSE
  RETURN 35
END next_amount
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  OPEN FILE bank[1,2{column}]('WB','first')
  OPEN FILE bank[2,2{column}]('WB','second')
  emit(5+1,bank[TRUNC(cursor)][column_number()],next_amount())
  IF (GET_FILE_POS(bank[1,2{column}])=4) AND (GET_FILE_POS(bank[2,2{column}])=0) THEN
    outcome=1
  ELSE
    IF (GET_FILE_POS(bank[1,2{column}])=0) AND (GET_FILE_POS(bank[2,2{column}])=4) THEN
      outcome=2
    ELSE
      outcome=unused
    ENDIF
  ENDIF
  CLOSE FILE bank[1,2{column}]
  CLOSE FILE bank[2,2{column}]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE emit(prefix:INTEGER; stream:{formal}; amount:INTEGER)
BEGIN
  WRITE stream{element}((prefix+amount)::4)
END emit
BEGIN
END LIB
"""
        for formal, dimensions, column, element in (
            ('FILE', '2,2', '', ''), ('ARRAY[*] OF FILE', '2,2,2', ',2', '[2]'),
        ):
            caller = child.format(formal=formal, dimensions=dimensions, column=column)
            callee = library.format(formal=formal, element=element)
            for supplied, outcome in ((64, 1), (192, 2)):
                with self.subTest(formal=formal, outcome=outcome):
                    values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', caller), ('LIB', callee)], variables=values, files={},
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    actual = result['programs']['CHILD']['values']
                    self.assertEqual(actual['OUTCOME'], outcome)
                    self.assertEqual(actual['CURSOR'], 1.75)
                    files = result['context']['files']
                    self.assertEqual((files['first']['hex'], files['second']['hex']),
                                     ('29000000', '') if outcome == 1 else ('', '29000000'))

    def test_direct_rounded_file_open_and_query_keep_the_selected_slot(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2] OF FILE cursor:REAL supplied,result,unused:INTEGER
ROUTINE filename:STRING[8]
BEGIN
  cursor=2.75
  PAUSE
  RETURN 'first'
END filename
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  {body}
END CHILD
"""
        open_body = """OPEN FILE bank[TRUNC(cursor)]('RB',filename())
  IF (NOT UNINIT(bank[1])) AND UNINIT(bank[2]) THEN
    result=1
    CLOSE FILE bank[1]
  ELSE
    IF UNINIT(bank[1]) AND (NOT UNINIT(bank[2])) THEN
      result=2
      CLOSE FILE bank[2]
    ELSE
      result=unused
    ENDIF
  ENDIF"""
        query_body = """OPEN FILE bank[1]('RB','first')
  OPEN FILE bank[2]('RB','second')
  result=BYTES_LEFT(bank[TRUNC(cursor)])
  PAUSE
  IF ((cursor<2.0) AND (result=4)) OR ((cursor>=2.0) AND (result=8)) THEN
    CLOSE FILE bank[1]
    CLOSE FILE bank[2]
  ELSE
    result=unused
  ENDIF"""
        files = {'first': {'hex': '29000000'}, 'second': {'hex': '4900000000000000'}}
        for label, body, expected in (('open', open_body, (1, 2)), ('query', query_body, (4, 8))):
            for supplied, value in zip((64, 128), expected, strict=True):
                with self.subTest(label=label, supplied=supplied):
                    variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                    report, result = self.prepare(
                        [('MAIN', main), ('CHILD', child.format(body=body))], files=files, variables=variables,
                    )
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(result['programs']['CHILD']['values']['RESULT'], value)

    def test_file_flag_retains_editable_string_comparison_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE
VAR prefs:pref_t bank:ARRAY[1] OF FILE flag:BOOLEAN result,fallback,impossible:INTEGER
ROUTINE slot_for(n:INTEGER):INTEGER FROM LIB
BEGIN
  OPEN FILE bank[1]('RB','payload')
  flag=(prefs.tag='RUN') AND NOT UNINIT(bank[slot_for(STR_LEN(prefs.tag)-2)])
  PAUSE
  IF flag THEN
    READ bank[slot_for(STR_LEN(prefs.tag)-2)](result)
  ELSE
    IF (prefs.tag='RUN') THEN result=impossible ELSE result=fallback ENDIF
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE slot_for(n:INTEGER):INTEGER BEGIN RETURN n END slot_for
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        schema = ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]
        for tag, expected in (('RUN', 41), ('X', 17), ('STOP', 17)):
            with self.subTest(tag=tag):
                variables = [dict(program='CHILD', path='PREFS', type=schema, value={'TAG': tag}),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'PREFS.TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['FLAG'], tag == 'RUN')
                self.assertEqual(values['RESULT'], expected)

    def test_string_select_keeps_projected_match_and_else_exclusions_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE
VAR prefs:pref_t bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
ROUTINE slot_for(n:INTEGER):INTEGER FROM LIB
BEGIN
  SELECT prefs.tag OF
  CASE('RUN'):
    OPEN FILE bank[1]('RB','payload')
    PAUSE
    READ bank[slot_for(STR_LEN(prefs.tag)-2)](result)
    CLOSE FILE bank[1]
  CASE('STOP'):
    PAUSE
    result=STR_LEN(prefs.tag)
  ELSE:
    PAUSE
    IF ((prefs.tag='RUN') OR (prefs.tag='STOP')) AND UNINIT(bank[1]) THEN
      result=impossible
    ELSE
      result=fallback
    ENDIF
  ENDSELECT
END CHILD
"""
        library = """PROGRAM LIB
ROUTINE slot_for(n:INTEGER):INTEGER BEGIN RETURN n END slot_for
BEGIN END LIB
"""
        sources = [('MAIN', main), ('CHILD', child), ('LIB', library)]
        schema = ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]
        for tag, expected in (('RUN', 41), ('X', 17), ('STOP', 4)):
            with self.subTest(tag=tag):
                variables = [dict(program='CHILD', path='PREFS', type=schema, value={'TAG': tag}),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare(sources, files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'PREFS.TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_computed_string_select_keeps_projected_label_and_selector_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE
VAR prefs:ARRAY[2] OF pref_t policy:pref_t bank:ARRAY[2] OF FILE
    choose_run,choose_first:BOOLEAN row_id,result,fallback,impossible:INTEGER
BEGIN
  IF choose_run THEN policy.tag='RUN' ELSE policy.tag='STOP' ENDIF
  IF choose_first THEN row_id=1 ELSE row_id=2 ENDIF
  SELECT policy.tag OF
  CASE(prefs[row_id].tag):
    OPEN FILE bank[STR_LEN(policy.tag)-2]('RB','payload')
    PAUSE
    READ bank[STR_LEN(prefs[row_id].tag)-2](result)
    CLOSE FILE bank[STR_LEN(policy.tag)-2]
  ELSE:
    PAUSE
    IF (prefs[row_id].tag=policy.tag) AND UNINIT(bank[1]) THEN
      result=impossible
    ELSE
      result=fallback
    ENDIF
  ENDSELECT
END CHILD
"""
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        cases = ((True, True, 'RUN', 41), (False, False, 'STOP', 41), (True, False, 'STOP', 17))
        for run, first, tag, expected in cases:
            with self.subTest(run=run, first=first, tag=tag):
                active, unused = {'TAG': tag}, {'TAG': {'uninitialized': True}}
                records = [active, unused] if first else [unused, active]
                variables = [dict(program='CHILD', path='PREFS', type=schema, value=records),
                             dict(program='CHILD', path='CHOOSE_RUN', type='BOOLEAN', value=run),
                             dict(program='CHILD', path='CHOOSE_FIRST', type='BOOLEAN', value=first),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE_FIRST', 'CHOOSE_RUN', 'FALLBACK',
                                                        'PREFS[1].TAG', 'PREFS[2].TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_computed_string_select_narrows_editable_selector_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE
VAR prefs:ARRAY[2] OF pref_t policy:pref_t bank:ARRAY[2] OF FILE
    choose_run,choose_first:BOOLEAN row_id,result,fallback,impossible:INTEGER
BEGIN
  IF choose_run THEN policy.tag='RUN' ELSE policy.tag='STOP' ENDIF
  IF choose_first THEN row_id=1 ELSE row_id=2 ENDIF
  SELECT prefs[row_id].tag OF
  CASE(policy.tag):
    OPEN FILE bank[STR_LEN(prefs[row_id].tag)-2]('RB','payload')
    PAUSE
    READ bank[STR_LEN(policy.tag)-2](result)
    CLOSE FILE bank[STR_LEN(prefs[row_id].tag)-2]
  CASE('HALT'):
    PAUSE
    result=STR_LEN(prefs[row_id].tag)
  ELSE:
    PAUSE
    IF (prefs[row_id].tag=policy.tag) OR (prefs[row_id].tag='HALT') THEN
      result=impossible
    ELSE
      result=fallback
    ENDIF
  ENDSELECT
END CHILD
"""
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        cases = ((True, True, 'RUN', 41), (False, False, 'STOP', 41), (True, False, 'STOP', 17),
                 (False, True, 'HALT', 4))
        for run, first, tag, expected in cases:
            with self.subTest(run=run, first=first, tag=tag):
                active, unused = {'TAG': tag}, {'TAG': {'uninitialized': True}}
                records = [active, unused] if first else [unused, active]
                variables = [dict(program='CHILD', path='PREFS', type=schema, value=records),
                             dict(program='CHILD', path='CHOOSE_RUN', type='BOOLEAN', value=run),
                             dict(program='CHILD', path='CHOOSE_FIRST', type='BOOLEAN', value=first),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE_FIRST', 'CHOOSE_RUN', 'FALLBACK',
                                                        'PREFS[1].TAG', 'PREFS[2].TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_keeps_relation_between_editable_strings_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE
VAR prefs:ARRAY[2] OF pref_t bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (prefs[1].tag<>prefs[2].tag) OR UNINIT(bank[1]) THEN
    PAUSE
    IF prefs[2].tag=prefs[1].tag THEN result=impossible ELSE result=fallback ENDIF
  ELSE
    PAUSE
    IF prefs[2].tag<>prefs[1].tag THEN result=impossible ELSE READ bank[1](result) ENDIF
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        for first, second, expected in (('RUN', 'RUN', 41), ('', 'STOP', 17), ('', '', 41)):
            with self.subTest(first=first, second=second):
                variables = [dict(program='CHILD', path='PREFS', type=schema,
                                  value=[{'TAG': first}, {'TAG': second}]),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'PREFS[1].TAG', 'PREFS[2].TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_uses_equal_string_value_in_file_subscript_after_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE
VAR prefs:ARRAY[2] OF pref_t bank:ARRAY[1] OF FILE result,fallback:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (prefs[1].tag=prefs[2].tag) AND (prefs[1].tag='RUN') AND NOT UNINIT(bank[1]) THEN
    PAUSE
    READ bank[STR_LEN(prefs[2].tag)-2](result)
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        schema = ['ARRAY', 2, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        cases = (('RUN', 'RUN', 41), ('RUN', 'STOP', 17), ('STOP', 'STOP', 17))
        for first, second, expected in cases:
            with self.subTest(first=first, second=second):
                variables = [dict(program='CHILD', path='PREFS', type=schema,
                                  value=[{'TAG': first}, {'TAG': second}]),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'PREFS[1].TAG', 'PREFS[2].TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_uses_unequal_string_exclusion_for_select_after_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
TYPE pref_t=STRUCTURE tag:STRING[4] ENDSTRUCTURE
VAR prefs:ARRAY[3] OF pref_t bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (prefs[1].tag<>prefs[2].tag) AND (prefs[2].tag=prefs[3].tag) AND (prefs[3].tag='RUN') AND NOT UNINIT(bank[1]) THEN
    PAUSE
    SELECT prefs[1].tag OF
    CASE('RUN'):
      result=impossible
    CASE('ALT'):
      READ bank[STR_LEN(prefs[1].tag)-2](result)
    ELSE:
      result=fallback
    ENDSELECT
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        schema = ['ARRAY', 3, ['STRUCTURE', 'PREF_T', [['TAG', ['STRING', 4]]]]]
        cases = ((('ALT', 'RUN', 'RUN'), 41), (('X', 'RUN', 'RUN'), 17),
                 (('RUN', 'RUN', 'RUN'), 17), (('ALT', 'STOP', 'RUN'), 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='CHILD', path='PREFS', type=schema, value=[{'TAG': tag} for tag in tags]),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'PREFS[1].TAG', 'PREFS[2].TAG', 'PREFS[3].TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_keeps_merged_string_inequality_across_shared_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tags:ARRAY[4] OF STRING[4] bank:ARRAY[1] OF FILE choose:BOOLEAN
    result,offset,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN
    IF (tags[1]=tags[2]) AND (tags[2]<>tags[4]) THEN
      offset=1
    ELSE
      tags[1]='ALT'
      tags[4]='RUN'
      offset=2
    ENDIF
  ELSE
    IF (tags[1]=tags[3]) AND (tags[3]<>tags[4]) THEN
      offset=3
    ELSE
      tags[1]='ALT'
      tags[4]='RUN'
      offset=4
    ENDIF
  ENDIF
  PAUSE
  IF (tags[4]='RUN') AND NOT UNINIT(bank[1]) THEN
    SELECT tags[1] OF
    CASE('RUN'):
      result=impossible
    CASE('ALT'):
      READ bank[STR_LEN(tags[1])-2](result)
      result=result+offset
    ELSE:
      result=fallback
    ENDSELECT
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        cases = ((True, ['ALT', 'ALT', '', 'RUN'], 42), (False, ['ALT', '', 'ALT', 'RUN'], 44),
                 (False, ['RUN', '', 'RUN', 'RUN'], 45), (True, ['X', 'X', '', 'RUN'], 17))
        for choose, tags, expected in cases:
            with self.subTest(choose=choose, tags=tags):
                variables = [dict(program='CHILD', path='TAGS', type=['ARRAY', 4, ['STRING', 4]], value=tags),
                             dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE', 'FALLBACK', 'TAGS[1]', 'TAGS[2]',
                                                        'TAGS[3]', 'TAGS[4]')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_ordered_string_select_preserves_joined_range_across_shared_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tag:STRING[4] bank:ARRAY[1] OF FILE choose:BOOLEAN result,offset,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN
    IF tag>='M' THEN offset=1 ELSE tag='M' offset=2 ENDIF
  ELSE
    IF tag>'M' THEN offset=3 ELSE tag='N' offset=4 ENDIF
  ENDIF
  PAUSE
  SELECT tag OF
  CASE('L'):
    result=impossible
  CASE('M','N'):
    READ bank[STR_LEN(tag)](result)
    result=result+offset
  ELSE:
    result=fallback
  ENDSELECT
  CLOSE FILE bank[1]
END CHILD
"""
        cases = ((True, 'M', 42), (True, 'L', 43), (False, 'L', 45), (False, 'Z', 17))
        for choose, tag, expected in cases:
            with self.subTest(choose=choose, tag=tag):
                variables = [dict(program='CHILD', path='TAG', type=['STRING', 4], value=tag),
                             dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('CHOOSE', 'FALLBACK', 'TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_keeps_inequality_from_false_order_comparison_across_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR left_tag,right_tag:STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (left_tag>=right_tag) AND NOT UNINIT(bank[1]) THEN
    PAUSE
    result=fallback
  ELSE
    PAUSE
    SELECT left_tag OF
    CASE(right_tag):
      result=impossible
    CASE('ALT'):
      READ bank[STR_LEN(left_tag)-2](result)
    ELSE:
      result=fallback
    ENDSELECT
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        for left, right, expected in (('ALT', 'STOP', 41), ('ALT', 'ALT', 17), ('STOP', 'ALT', 17),
                                       ('BAD', 'STOP', 17)):
            with self.subTest(left=left, right=right):
                variables = [dict(program='CHILD', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='CHILD', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'LEFT_TAG', 'RIGHT_TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_preserves_transitive_string_order_through_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tags:ARRAY[3] OF STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (tags[1]<=tags[2]) AND (tags[2]<tags[3]) AND NOT UNINIT(bank[1]) THEN
    PAUSE
    IF tags[3]<=tags[1] THEN result=impossible ELSE READ bank[1](result) ENDIF
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        cases = ((['ALT', 'ALT', 'STOP'], 41), (['ALT', 'RUN', 'STOP'], 41),
                 (['STOP', 'ALT', 'STOP'], 17), (['ALT', 'STOP', 'STOP'], 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='CHILD', path='TAGS', type=['ARRAY', 3, ['STRING', 4]], value=tags),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'TAGS[1]', 'TAGS[2]', 'TAGS[3]')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_applies_late_string_bound_through_order_after_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tags:ARRAY[4] OF STRING[4] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (tags[1]>=tags[2]) AND (tags[2]>tags[3]) AND (tags[3]=tags[4]) AND NOT UNINIT(bank[1]) THEN
    PAUSE
    IF tags[4]='M' THEN
      SELECT tags[1] OF
      CASE('L','M'):
        result=impossible
      CASE('N'):
        READ bank[STR_LEN(tags[1])](result)
      ELSE:
        result=fallback
      ENDSELECT
    ELSE
      result=fallback
    ENDIF
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        cases = ((['N', 'N', 'M', 'M'], 41), (['M', 'N', 'M', 'M'], 17),
                 (['N', 'M', 'L', 'L'], 17), (['P', 'N', 'M', 'M'], 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='CHILD', path='TAGS', type=['ARRAY', 4, ['STRING', 4]], value=tags),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'TAGS[1]', 'TAGS[2]', 'TAGS[3]', 'TAGS[4]')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_uses_two_strict_string_steps_after_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tags:ARRAY[3] OF STRING[1] bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (tags[1]>tags[2]) AND (tags[2]>tags[3]) AND NOT UNINIT(bank[1]) THEN
    PAUSE
    IF (tags[3]='A') AND (tags[1]<='C') THEN
      SELECT tags[1] OF
      CASE('A','B'):
        result=impossible
      CASE('C'):
        READ bank[ORD(tags[1],1)-66](result)
      ELSE:
        result=impossible
      ENDSELECT
    ELSE
      result=fallback
    ENDIF
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        cases = ((['C', 'B', 'A'], 41), (['B', 'A', 'A'], 17), (['D', 'C', 'A'], 17))
        for tags, expected in cases:
            with self.subTest(tags=tags):
                variables = [dict(program='CHILD', path='TAGS', type=['ARRAY', 3, ['STRING', 1]], value=tags),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'TAGS[1]', 'TAGS[2]', 'TAGS[3]')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_keeps_an_unchanged_string_range_after_resume_and_write(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tags:ARRAY[2] OF STRING[4] replacement:STRING[4]
    bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
ROUTINE replace_tag(dst:STRING[4]; value:STRING[4])
BEGIN
  dst=value
END replace_tag
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (tags[1]<tags[2]) AND (tags[2]='M') AND NOT UNINIT(bank[1]) THEN
    PAUSE
    replace_tag(tags[2],replacement)
    SELECT tags[1] OF
    CASE('M','N'):
      result=impossible
    CASE('L'):
      READ bank[STR_LEN(tags[1])](result)
    ELSE:
      result=fallback
    ENDSELECT
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        cases = ((['L', 'M'], 'A', 41), (['L', 'M'], 'Z', 41), (['M', 'M'], 'A', 17),
                 (['J', 'M'], 'Z', 17))
        for tags, replacement, expected in cases:
            with self.subTest(tags=tags, replacement=replacement):
                variables = [dict(program='CHILD', path='TAGS', type=['ARRAY', 2, ['STRING', 4]], value=tags),
                             dict(program='CHILD', path='REPLACEMENT', type=['STRING', 4], value=replacement),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'REPLACEMENT', 'TAGS[1]', 'TAGS[2]')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_keeps_string_order_after_resuming_and_replacing_the_bridge(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tags:ARRAY[3] OF STRING[4] replacement:STRING[4]
    bank:ARRAY[1] OF FILE result,bonus,fallback,impossible:INTEGER
ROUTINE replace_tag(dst:STRING[4]; value:STRING[4])
BEGIN
  dst=value
END replace_tag
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (tags[1]<=tags[2]) AND (tags[2]<tags[3]) AND NOT UNINIT(bank[1]) THEN
    PAUSE
    replace_tag(tags[2],replacement)
    IF tags[3]<=tags[1] THEN
      result=impossible
    ELSE
      READ bank[1](result)
      IF tags[2]<tags[1] THEN result=result+bonus ENDIF
    ENDIF
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        cases = ((['RUN', 'RUN', 'STOP'], 'A', 42), (['RUN', 'RUN', 'STOP'], 'Z', 41),
                 (['STOP', 'RUN', 'STOP'], 'A', 17))
        for tags, replacement, expected in cases:
            with self.subTest(tags=tags, replacement=replacement):
                variables = [dict(program='CHILD', path='TAGS', type=['ARRAY', 3, ['STRING', 4]], value=tags),
                             dict(program='CHILD', path='REPLACEMENT', type=['STRING', 4], value=replacement),
                             dict(program='CHILD', path='BONUS', type='INTEGER', value=1),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('BONUS', 'FALLBACK', 'REPLACEMENT',
                                                        'TAGS[1]', 'TAGS[2]', 'TAGS[3]')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_shares_string_order_cycle_exclusions_after_pause_and_write(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR left_tag,right_tag:STRING[4] bridge_tag,replacement:STRING[1]
    bank:ARRAY[1] OF FILE result,bonus,fallback,impossible:INTEGER
ROUTINE replace_tag(dst:STRING[1]; value:STRING[1])
BEGIN
  dst=value
END replace_tag
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF (left_tag<=bridge_tag) AND (bridge_tag<=right_tag) AND (right_tag<=left_tag) AND (bridge_tag<>'X') AND NOT UNINIT(bank[1]) THEN
    PAUSE
    replace_tag(bridge_tag,replacement)
    SELECT right_tag OF
    CASE('AA','X'): result=impossible
    CASE('Z'):
      READ bank[STR_LEN(left_tag)](result)
      IF bridge_tag='X' THEN result=result+bonus ENDIF
    ELSE: result=fallback
    ENDSELECT
  ELSE
    PAUSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        for left, bridge, right, replacement, expected in (
            ('Z', 'Z', 'Z', 'X', 42), ('Z', 'Z', 'Z', 'A', 41),
            ('X', 'X', 'X', 'Z', 17), ('AA', 'A', 'AA', 'Z', 17),
        ):
            with self.subTest(left=left, bridge=bridge, right=right, replacement=replacement):
                variables = [dict(program='CHILD', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='CHILD', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='CHILD', path='BRIDGE_TAG', type=['STRING', 1], value=bridge),
                             dict(program='CHILD', path='REPLACEMENT', type=['STRING', 1], value=replacement),
                             dict(program='CHILD', path='BONUS', type='INTEGER', value=1),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('BONUS', 'BRIDGE_TAG', 'FALLBACK', 'LEFT_TAG',
                                                        'REPLACEMENT', 'RIGHT_TAG')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_preserves_string_order_after_resumed_predicate_returns(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
END MAIN
"""
        child = """PROGRAM CHILD
VAR seed:STRING[1] left_tag,right_tag:STRING[4]
    bank:ARRAY[1] OF FILE result,fallback,impossible:INTEGER
ROUTINE ordered(seed:STRING[1]; left_tag,right_tag:STRING[4]):BOOLEAN
VAR local_tag:STRING[1]
BEGIN
  local_tag=seed
  PAUSE
  IF (left_tag<=local_tag) AND (local_tag<right_tag) THEN
    RETURN TRUE
  ELSE
    RETURN FALSE
  ENDIF
END ordered
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF ordered(seed,left_tag,right_tag) THEN
    IF right_tag<=left_tag THEN
      result=impossible
    ELSE
      READ bank[1](result)
    ENDIF
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
  result=result+1
END CHILD
"""
        wrapped = child.replace('END ordered\nBEGIN', """END ordered
ROUTINE forward(seed:STRING[1]; left_tag,right_tag:STRING[4]):BOOLEAN
BEGIN
  RETURN ordered(seed,left_tag,right_tag)
END forward
ROUTINE relay(seed:STRING[1]; left_tag,right_tag:STRING[4]):BOOLEAN
BEGIN
  RETURN forward(seed,left_tag,right_tag)
END relay
BEGIN""").replace('IF ordered(', 'IF relay(')
        cases = (('A', 'A', 'Z', 42), ('X', 'Z', 'A', 18), ('Z', 'A', 'Z', 18))
        for source, (seed, left, right, expected) in product((child, wrapped), cases):
            with self.subTest(wrapped=source is wrapped, seed=seed, left=left, right=right):
                variables = [dict(program='CHILD', path='SEED', type=['STRING', 1], value=seed),
                             dict(program='CHILD', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='CHILD', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', source)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                           for name in ('FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_uses_assigned_string_predicate_after_pause(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
END MAIN
"""
        child = """PROGRAM CHILD
VAR seed:STRING[1] left_tag,right_tag:STRING[4] accepted:BOOLEAN
    bank:ARRAY[1] OF FILE result,fallback,extra:INTEGER
ROUTINE ordered(seed:STRING[1]; left_tag,right_tag:STRING[4]):BOOLEAN
VAR local_tag:STRING[1]
BEGIN
  local_tag=seed
  IF (left_tag<=local_tag) AND (local_tag<right_tag) THEN
    RETURN TRUE
  ELSE
    RETURN FALSE
  ENDIF
END ordered
BEGIN
  OPEN FILE bank[1]('RB','payload')
  accepted=ordered(seed,left_tag,right_tag)
  PAUSE
  IF accepted THEN
    IF right_tag<=left_tag THEN
      result=extra
    ELSE
      READ bank[1](result)
    ENDIF
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        early_child = child.replace(
            """  IF (left_tag<=local_tag) AND (local_tag<right_tag) THEN
    RETURN TRUE
  ELSE
    RETURN FALSE
  ENDIF""",
            """  IF left_tag>local_tag THEN RETURN FALSE ENDIF
  RETURN local_tag<right_tag""",
        )
        cases = (
            (False, 'A', 'A', 'Z', 41), (False, 'X', 'Z', 'A', 17), (False, 'Z', 'A', 'Z', 17),
            (True, 'X', 'Z', 'A', 83),
        )
        combined = early_child.replace('accepted:BOOLEAN', 'accepted,enabled:BOOLEAN').replace(
            'END ordered\nBEGIN', """END ordered
ROUTINE gate(flag_value:BOOLEAN):BOOLEAN
BEGIN
  RETURN flag_value
END gate
BEGIN""",
        ).replace('accepted=ordered(seed,left_tag,right_tag)', 'accepted=ordered(seed,left_tag,right_tag) AND gate(enabled)')
        procedure = combined.replace('END gate\nBEGIN', """END gate
ROUTINE save_accepted(flag_value:BOOLEAN)
BEGIN
  accepted=flag_value
END save_accepted
BEGIN""").replace('accepted=ordered(seed,left_tag,right_tag) AND gate(enabled)',
                   'save_accepted(ordered(seed,left_tag,right_tag) AND gate(enabled))')
        variants = ((child, None), (early_child, None), (combined, True), (combined, False),
                    (procedure, True), (procedure, False))
        for (base, enabled), (overwrite, seed, left, right, expected) in product(variants, cases):
            with self.subTest(early=base is early_child, enabled=enabled, overwrite=overwrite,
                              seed=seed, left=left, right=right):
                variables = [dict(program='CHILD', path='SEED', type=['STRING', 1], value=seed),
                             dict(program='CHILD', path='LEFT_TAG', type=['STRING', 4], value=left),
                             dict(program='CHILD', path='RIGHT_TAG', type=['STRING', 4], value=right),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                source = base
                inputs = {'FALLBACK', 'LEFT_TAG', 'RIGHT_TAG', 'SEED'}
                if enabled is not None:
                    variables.append(dict(program='CHILD', path='ENABLED', type='BOOLEAN', value=enabled))
                    inputs.add('ENABLED')
                    if enabled is False and not overwrite:
                        expected = 17
                if overwrite:
                    source = base.replace('  PAUSE', '  PAUSE\n  accepted=TRUE')
                    variables.append(dict(program='CHILD', path='EXTRA', type='INTEGER', value=83))
                    inputs = (inputs - {'FALLBACK'}) | {'EXTRA'}
                report, result = self.prepare([('MAIN', main), ('CHILD', source)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional') for name in sorted(inputs)])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_keeps_predicate_open_index_after_pause(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
END MAIN
"""
        child = """PROGRAM CHILD
VAR tag:STRING[4] bank:ARRAY[2] OF FILE result,visits:INTEGER
ROUTINE is_first(value:STRING[4]):BOOLEAN
BEGIN
  RETURN value='A'
END is_first
ROUTINE slot_for(flag_value:BOOLEAN; count:INTEGER):INTEGER
BEGIN
  count=count+1
  IF flag_value THEN RETURN 1 ELSE RETURN 2 ENDIF
END slot_for
BEGIN
  visits=0
  OPEN FILE bank[slot_for(is_first(tag),visits)]('RB','payload')
  PAUSE
  IF tag='A' THEN
    READ bank[1](result)
    CLOSE FILE bank[1]
  ELSE
    READ bank[2](result)
    CLOSE FILE bank[2]
  ENDIF
END CHILD
"""
        original = """  PAUSE
  IF tag='A' THEN
    READ bank[1](result)
    CLOSE FILE bank[1]
  ELSE
    READ bank[2](result)
    CLOSE FILE bank[2]
  ENDIF"""
        receiver = 'bank[slot_for(is_first(tag),visits)]'
        variants = (
            (child, 1, 41),
            (child.replace(original, f'  PAUSE\n  READ {receiver}(result)\n  CLOSE FILE {receiver}'), 3, 41),
            (child.replace(original, f'  READ {receiver}(result)\n  PAUSE\n  CLOSE FILE {receiver}'), 3, 41),
            (child.replace(original, f'  READ {receiver}(result)\n  PAUSE\n'
                           f'  result=result+GET_FILE_POS({receiver})+BYTES_LEFT({receiver})\n'
                           f'  CLOSE FILE {receiver}'), 5, 45),
            (child.replace('result,visits:INTEGER', 'result,visits,status,ahead:INTEGER')
                  .replace(original, f'  READ {receiver}(result)\n  SET_FILE_POS({receiver},0,status)\n'
                           f'  PAUSE\n  BYTES_AHEAD({receiver},ahead,status)\n  READ {receiver}(result)\n'
                           f'  result=result+ahead+status\n  CLOSE FILE {receiver}'), 6, 45),
        )
        for (source, visits, expected), tag in product(variants, ('A', 'B')):
            with self.subTest(tag=tag, before_pause='\n  PAUSE\n  CLOSE' in source, visits=visits):
                variables = [dict(program='CHILD', path='TAG', type=['STRING', 4], value=tag)]
                report, result = self.prepare([('MAIN', main), ('CHILD', source)],
                                              files={'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', 'TAG', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['RESULT'], expected)
                self.assertEqual(values['VISITS'], visits)

    def test_file_guard_arms_keep_descriptor_and_selector_through_common_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE choose,ready,saved:BOOLEAN slot,result,fallback:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  {branch}
  saved=ready
  PAUSE
  IF saved THEN
    READ bank[2*slot+1](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        branches = (
            'IF NOT UNINIT(bank[2*slot+1]) THEN ready=TRUE ELSE ready=FALSE ENDIF',
            'SELECT UNINIT(bank[2*slot+1]) OF CASE(FALSE): ready=TRUE CASE(TRUE): ready=FALSE ENDSELECT',
            'SELECT NOT UNINIT(bank[2*slot+1]) OF CASE(TRUE): ready=TRUE ELSE: ready=FALSE ENDSELECT',
        )
        for branch in branches:
            for choose, expected in ((True, 41), (False, 17)):
                with self.subTest(branch=branch, choose=choose):
                    variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                                 dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', child.format(branch=branch))],
                                                  files={'payload': {'hex': '29000000'}}, variables=variables)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                                for name in ('CHOOSE', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['SAVED'], values['SLOT'], values['RESULT']),
                                     (choose, 0 if choose else 1, expected))

    def test_file_guard_arm_tail_pauses_keep_cursor_through_next_common_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE choose,ready,copied:BOOLEAN slot,first,result,fallback:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  {branch}
  copied=ready
  PAUSE
  IF copied THEN
    READ bank[2*slot+1](result)
  ELSE
    result=fallback
  ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        opened = 'READ bank[1](first) ready=TRUE PAUSE'
        closed = 'first=0 ready=FALSE PAUSE'
        direct_if = f'IF NOT UNINIT(bank[2*slot+1]) THEN {opened} ELSE {closed} ENDIF'
        direct_select = f'SELECT UNINIT(bank[2*slot+1]) OF CASE(FALSE): {opened} ELSE: {closed} ENDSELECT'
        branches = (direct_if, direct_select, f'IF TRUE THEN {direct_select} ENDIF')
        for branch in branches:
            for choose, expected in ((True, (19, 41)), (False, (0, 17))):
                with self.subTest(branch=branch, choose=choose):
                    variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                                 dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', child.format(branch=branch))],
                                                  files={'payload': {'hex': '1300000029000000'}}, variables=variables)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                                for name in ('CHOOSE', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation',
                                                  'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['FIRST'], values['RESULT']), expected)

    def test_file_guard_arms_resume_their_own_file_operations_after_two_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[3] OF FILE choose,ready:BOOLEAN slot,first,second,result,fallback:INTEGER
BEGIN
  OPEN FILE bank[1]('RB','payload')
  IF choose THEN slot=0 ELSE slot=1 ENDIF
  {branch}
  {shared_pause}
  IF ready THEN READ bank[2*slot+1](result) ELSE result=second+1 ENDIF
  CLOSE FILE bank[1]
END CHILD
"""
        for separate_second_pause in (False, True):
            where = 'PAUSE' if separate_second_pause else ''
            opened = f'READ bank[1](first) PAUSE READ bank[2*slot+1](second) {where} ready=TRUE'
            closed = f'first=0 PAUSE second=fallback {where} ready=FALSE'
            direct_select = f'SELECT UNINIT(bank[2*slot+1]) OF CASE(FALSE): {opened} ELSE: {closed} ENDSELECT'
            branch = (f'IF TRUE THEN {direct_select} ENDIF' if separate_second_pause else
                      f'IF NOT UNINIT(bank[2*slot+1]) THEN {opened} ELSE {closed} ENDIF')
            child_source = child.format(branch=branch, shared_pause='' if separate_second_pause else 'PAUSE')
            for choose, expected in ((True, (19, 41, 73)), (False, (0, 17, 18))):
                with self.subTest(separate_second_pause=separate_second_pause, choose=choose):
                    variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                                 dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', child_source)],
                                                  files={'payload': {'hex': '130000002900000049000000'}},
                                                  variables=variables)
                    self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                                for name in ('CHOOSE', 'FALLBACK')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation',
                                                  'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['FIRST'], values['SECOND'], values['RESULT']), expected)

    def test_file_guard_arm_resume_reads_file_replaced_by_another_task(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  RUN_TASK('MUTATOR',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[3]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR gate,f:FILE choose:BOOLEAN n,result,fallback,fresh,stale:INTEGER
BEGIN
  IF choose THEN OPEN FILE gate('RO','gate') ENDIF
  SELECT UNINIT(gate) OF
    CASE(FALSE):
      CLOSE FILE gate
      PAUSE
      OPEN FILE f('RB','payload')
      READ f(n)
      CLOSE FILE f
      IF n=77 THEN result=fresh ELSE result=stale ENDIF
    ELSE:
      PAUSE
      result=fallback
  ENDSELECT
  PAUSE
END CHILD
"""
        mutator="""PROGRAM MUTATOR
VAR f:FILE
BEGIN
  OPEN FILE f('WB','payload')
  WRITE f(77)
  CLOSE FILE f
  PAUSE
END MUTATOR
"""
        for choose, expected in ((True, 29), (False, 17)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='FRESH', type='INTEGER', value=29),
                             dict(program='CHILD', path='FALLBACK', type='INTEGER', value=17)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child), ('MUTATOR', mutator)],
                                              files={'gate': '1', 'payload': {'hex': '29000000'}}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'FALLBACK', 'FRESH')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-scheduling', 'task-wait',
                                              'task-continuation', 'task-wait'])
                self.assertEqual(result['status'], 'paused', result['error'])
                self.assertEqual(result['programs']['CHILD']['values']['RESULT'], expected)

    def test_file_guard_resumed_arm_can_miss_a_later_requested_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE choose:BOOLEAN n:INTEGER
BEGIN
  IF choose THEN OPEN FILE stream('RB','payload') ENDIF
  IF NOT UNINIT(stream) THEN
    PAUSE
    READ stream(n)
    PAUSE
  ELSE
    PAUSE
    n=17
  ENDIF
END CHILD
"""
        report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={'payload': {'hex': '29000000'}},
                                      variables=[dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=False)])
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'], 'failed')
        self.assertIn('Scheduler cycle budget exceeded', result['error']['message'])

    def test_file_guard_arm_without_tail_pause_keeps_parent_wait_unresolved(self):
        main="""PROGRAM MAIN
VAR s,n:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  n=1
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE choose:BOOLEAN result:INTEGER
BEGIN
  IF choose THEN OPEN FILE stream('RB','payload') ENDIF
  SELECT UNINIT(stream) OF
    CASE(FALSE): READ stream(result) PAUSE
    ELSE: result=17
  ENDSELECT
END CHILD
"""
        report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={'payload': {'hex': '29000000'}},
                                      variables=[dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=False)])
        self.assertIn('condition-source', [row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'], 'failed')
        self.assertIn('Scheduler cycle budget exceeded', result['error']['message'])

    def test_wildcard_delete_keeps_selected_lock_and_cursor_across_synchronized_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream,other:FILE choose:BOOLEAN status,first,tail,pos,result,held,freed:INTEGER
BEGIN
  IF choose THEN
    OPEN FILE stream('RB','left')
    OPEN FILE other('RB','right')
  ELSE
    OPEN FILE stream('RB','right')
    OPEN FILE other('RB','idle')
  ENDIF
  READ stream(first)
  DELETE_FILE('le*',FALSE,status)
  PAUSE
  READ stream(tail)
  pos=GET_FILE_POS(stream)
  CLOSE FILE stream
  CLOSE FILE other
  SELECT status OF
    CASE(0): result=tail+freed
    CASE(3): result=tail+held
  ENDSELECT
END CHILD
"""
        files = {'left': {'hex': '0100000011000000'}, 'right': {'hex': '0200000029000000'}, 'idle': ''}
        for choose, expected in ((True, 18), (False, 43)):
            with self.subTest(choose=choose):
                variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                             dict(program='CHILD', path='HELD', type='INTEGER', value=1),
                             dict(program='CHILD', path='FREED', type='INTEGER', value=2)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], files=files, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'HELD', 'FREED')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['STATUS'], values['POS'], values['RESULT']),
                                 (3 if choose else 0, 8, expected))
                self.assertEqual('left' in result['context']['files'], choose)

    def test_wildcard_directory_captures_copy_rename_and_delete_live_namespace(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE s,value,unused:INTEGER valid:BOOLEAN
ROUTINE source_mask:STRING
BEGIN
  PAUSE
  RETURN 'src/Cell??/*.kl'
END source_mask
BEGIN
  OPEN FILE stream('WO','src/Cell01/a.KL')
  WRITE stream('17')
  CLOSE FILE stream
  OPEN FILE stream('WO','src/Cell02/b.kl')
  WRITE stream('29')
  CLOSE FILE stream
  COPY_FILE(source_mask(),'dst/line_??/*.bin',FALSE,FALSE,s)
  valid=(s=0)
  RENAME_FILE('dst/*/*.BIN','rotated/*/*-done.dat',FALSE,s)
  valid=valid AND (s=0)
  DELETE_FILE('SRC/*/*.KL',FALSE,s)
  valid=valid AND (s=0)
  OPEN FILE stream('RO','rotated/line_02/b-done.dat')
  READ stream(value)
  IF valid AND (value=29) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files'],{
            'rotated/line_01/a-done.dat':{'hex':'3137'},
            'rotated/line_02/b-done.dat':{'hex':'3239'},
        })

    def test_wildcard_conflict_and_busy_statuses_keep_batch_unpublished(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE busy,collision,missing,ambiguous,value,unused:INTEGER
BEGIN
  OPEN FILE stream('RO','dst/B.NEW')
  COPY_FILE('src/*.kl','dst/*.new',TRUE,FALSE,busy)
  CLOSE FILE stream
  RENAME_FILE('src/*.kl','dst/*.new',FALSE,collision)
  COPY_FILE('missing/*.kl','dst/*.new',TRUE,FALSE,missing)
  DELETE_FILE('dupes/*.kl',FALSE,ambiguous)
  PAUSE
  OPEN FILE stream('RO','src/a.kl')
  READ stream(value)
  IF (busy=3) AND (collision=2) AND (missing=1) AND (ambiguous=2) AND NOT UNINIT(value) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        seed={'src/a.kl':'17','src/b.kl':'29','dst/B.NEW':'old','dupes/a.kl':'a','dupes/A.KL':'A'}
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files=seed)
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['BUSY'],values['COLLISION'],values['MISSING'],values['AMBIGUOUS']),(3,2,1,2))
        self.assertEqual(result['context']['files'],{key:{'hex':data.encode('ascii').hex()} for key,data in seed.items()})

    def test_wildcard_pipe_operand_keeps_following_pause_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR s:INTEGER
BEGIN
  COPY_FILE('PIP:*.kl','*.saved',FALSE,FALSE,s)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'one.kl':'A'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('file_pipes',result['error']['message'])
        self.assertEqual(result['context']['files'],{'one.kl':{'hex':'41'}})


    def test_file_list_keeps_selected_row_while_status_selector_changes_namespace(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR names:ARRAY[2,3] OF STRING[20] states:ARRAY[2] OF INTEGER slot,n,s,unused:INTEGER valid:BOOLEAN
ROUTINE row:INTEGER
BEGIN
  PAUSE
  RETURN slot
END row
ROUTINE status_cell:INTEGER
BEGIN
  slot=1
  names[2,3]='tail'
  RENAME_FILE('draft/c.kl','jobs/Cell00/c.kl',FALSE,s)
  PAUSE
  RETURN 2
END status_cell
BEGIN
  slot=2
  names[1,1]='original'
  states[1]=77
  FILE_LIST('jobs/*/*.kl',1,3,names[row()],n,states[status_cell()])
  valid=(n=2) AND (states[1]=77) AND (states[2]=0) AND (s=0)
  valid=valid AND (names[2,1]='a.kl') AND (names[2,2]='b.kl') AND (names[2,3]='tail')
  IF valid AND (names[1,1]='original') THEN
    WRITE(n)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        files={'jobs/Cell01/a.kl':'17','jobs/Cell02/b.kl':'29','draft/c.kl':'3'}
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files=files)
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertIn({'service':'files','address':None},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['NAMES'][1],values['STATES']),(['a.kl','b.kl','tail'],[77,0]))
        self.assertEqual(result['text_output'],' 2')

    def test_file_list_keeps_rounded_row_before_a_pausing_status_selector(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR names:ARRAY[2,2] OF STRING[20] states:ARRAY[2] OF INTEGER
    supplied,n,outcome,unused:INTEGER cursor:REAL
ROUTINE status_cell:INTEGER
BEGIN
  cursor=2.75
  PAUSE
  RETURN 2
END status_cell
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  names[1,1]='first'
  names[2,1]='second'
  states[1]=77
  FILE_LIST('jobs/*.kl',0,3,names[TRUNC(cursor)],n,states[status_cell()])
  IF (n=1) AND (states[1]=77) AND (states[2]=0) AND
     (((names[1,1]='a.kl') AND (names[2,1]='second')) OR
      ((names[1,1]='first') AND (names[2,1]='a.kl'))) THEN
    outcome=0
  ELSE
    outcome=unused
  ENDIF
END CHILD
"""
        for supplied, expected in ((64, ('a.kl', 'second')), (192, ('first', 'a.kl'))):
            with self.subTest(supplied=supplied):
                values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare(
                    [('MAIN', main), ('CHILD', child)], variables=values, files={'jobs/a.kl': '17'},
                )
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                actual = result['programs']['CHILD']['values']
                self.assertEqual(tuple(row[0] for row in actual['NAMES']), expected)
                self.assertEqual(actual['OUTCOME'], 0)
                self.assertEqual(actual['CURSOR'], 2.75)

    def test_file_list_format_four_tracks_size_and_deleted_names_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        row='new     .dat        2                   '
        child=f"""PROGRAM CHILD
VAR names:ARRAY[2] OF STRING[40] stream:FILE n,s,unused:INTEGER
BEGIN
  names[2]='keep'
  DELETE_FILE('drop.dat',FALSE,s)
  OPEN FILE stream('WB','new.dat')
  WRITE stream(19::1,23::1)
  PAUSE
  FILE_LIST('*.dat',0,4,names,n,s)
  IF (n=1) AND (s=0) AND (names[1]='{row}') AND (names[2]='keep') THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'drop.dat':'old'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['NAMES'],[row,'keep'])
        self.assertEqual(result['context']['files'],{'new.dat':{'hex':'1317'}})

    def test_file_list_keeps_bounded_pages_and_loop_results_across_two_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR seed,f:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[16]
    count,s,bound,idx,reading,total,extra,fallback,result:INTEGER
BEGIN
  IF choose THEN
    OPEN FILE seed('WB','maybe.bin')
    WRITE seed(41)
    CLOSE FILE seed
  ENDIF
  FILE_LIST('*.bin',0,0,names,count,s)
  bound=count
  PAUSE
  total=0
  FOR idx=1 TO bound DO
    OPEN FILE f('RB',names[idx])
    READ f(reading)
    CLOSE FILE f
    total=total+reading
  ENDFOR
  PAUSE
  IF count=1 THEN
    result=total+extra
  ELSE
    result=fallback
  ENDIF
  WRITE(result)
END CHILD
"""
        for choose, expected in ((True, 46), (False, 17)):
            with self.subTest(choose=choose):
                supplied = [('CHOOSE', 'BOOLEAN', choose)]
                supplied.append(('EXTRA', 'INTEGER', 5) if choose else ('FALLBACK', 'INTEGER', 17))
                variables = [dict(program='CHILD', path=name, type=kind, value=value) for name, kind, value in supplied]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={}, variables=variables)
                self.assert_inputs(report, [('variable', 'CHILD', name, 'conditional')
                                            for name in ('CHOOSE', 'EXTRA', 'FALLBACK')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation',
                                              'task-wait', 'task-continuation'])
                self.assertIn({'service': 'files', 'address': None}, report['context_requirements'])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['COUNT'], values['TOTAL'], values['RESULT']),
                                 (int(choose), 41 if choose else 0, expected))

    def test_file_list_keeps_local_pages_but_reads_live_files_after_other_task(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  RUN_TASK('MUTATOR',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[3]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR seed,f:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[16]
    count,s,n,result,fresh,stale:INTEGER
BEGIN
  IF choose THEN
    OPEN FILE seed('WB','maybe.bin')
    WRITE seed(41)
    CLOSE FILE seed
  ENDIF
  FILE_LIST('*.bin',0,0,names,count,s)
  PAUSE
  result=17
  IF count=1 THEN
    OPEN FILE f('RB',names[1])
    READ f(n)
    CLOSE FILE f
    IF n=77 THEN
      result=fresh
    ELSE
      result=stale
    ENDIF
  ENDIF
  PAUSE
END CHILD
"""
        for replace_file, mutation in (
                (True, "OPEN FILE f('WB','maybe.bin') WRITE f(77) CLOSE FILE f"),
                (False, "DELETE_FILE('maybe.bin',FALSE,s)")):
            mutator = f'PROGRAM MUTATOR VAR f:FILE s:INTEGER BEGIN {mutation} PAUSE END MUTATOR'
            for choose in (True, False):
                with self.subTest(replace_file=replace_file, choose=choose):
                    variables = [dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=choose),
                                 dict(program='CHILD', path='FRESH', type='INTEGER', value=29)]
                    report, result = self.prepare([('MAIN', main), ('CHILD', child), ('MUTATOR', mutator)],
                                                  files={}, variables=variables)
                    if replace_file:
                        self.assert_inputs(report, [('variable', 'CHILD', 'CHOOSE', 'conditional'),
                                                    ('variable', 'CHILD', 'FRESH', 'conditional')])
                        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-scheduling',
                                                      'task-wait', 'task-continuation', 'task-wait'])
                        self.assertEqual(result['status'], 'paused', result['error'])
                        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 29 if choose else 17)
                    else:
                        self.assertTrue(any(item['code'] == 'file-state' for item in report['unresolved']),
                                        report['unresolved'])
                        self.assertEqual(result['status'], 'failed' if choose else 'paused', result['error'])
                        self.assertEqual(result['context']['files'], {})

    def test_file_list_paused_outputs_are_unresolved_after_cross_program_write(self):
        main="""PROGRAM MAIN
VAR s,entry_id,clear_count:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  clear_count=0
  SET_VAR(entry_id,'CHILD','count',clear_count,s)
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR seed:FILE choose:BOOLEAN names:ARRAY[1] OF STRING[16] count,s,result:INTEGER
BEGIN
  IF choose THEN
    OPEN FILE seed('WB','maybe.bin')
    CLOSE FILE seed
  ENDIF
  FILE_LIST('*.bin',0,0,names,count,s)
  PAUSE
  IF count=0 THEN result=17 ELSE result=41 ENDIF
END CHILD
"""
        report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={}, variables=[
            dict(program='CHILD', path='CHOOSE', type='BOOLEAN', value=True),
        ])
        self.assertIn('file-state', {item['code'] for item in report['unresolved']})
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['programs']['MAIN']['values']['S'], 0)
        self.assertEqual(result['programs']['CHILD']['values']['RESULT'], 17)

    def test_file_list_bad_page_keeps_count_and_names_then_accepts_empty_page(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR names:ARRAY[3] OF STRING[3] n,s,unused:INTEGER valid:BOOLEAN
BEGIN
  names[1]='old'
  names[2]='end'
  n=77
  FILE_LIST('*',0,3,names,n,s)
  valid=(s=3) AND (n=77) AND (names[1]='old') AND (names[2]='end')
  FILE_LIST('*',-1,0,names,n,s)
  valid=valid AND (s=2) AND (n=77)
  PAUSE
  FILE_LIST('missing*',0,0,names,n,s)
  IF valid AND (s=0) AND (n=0) AND (names[1]='old') AND (names[2]='end') THEN
    WRITE(n)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'a.b':'1','long.dat':'2'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['NAMES'],['old','end',{'uninitialized':True}])
        self.assertEqual(result['text_output'],' 0')

    def test_file_list_overlapping_outputs_keep_following_pause_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR names:ARRAY[2] OF STRING[20] s:INTEGER
BEGIN
  names[1]='old'
  s=77
  FILE_LIST('*',0,0,names,s,s)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'one.kl':'1'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('overlap',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['NAMES'][0],values['S']),('old',77))


    def test_move_file_recursive_batch_feeds_listing_and_print_after_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE names:ARRAY[2] OF STRING[40] n,s,printed,unused:INTEGER
ROUTINE move_mask:STRING
BEGIN
  PAUSE
  RETURN 'RD:jobs/**/?.dat'
END move_mask
BEGIN
  OPEN FILE stream('WO','RD:jobs/Cell01/a.dat')
  WRITE stream('17')
  CLOSE FILE stream
  MOVE_FILE(move_mask(),s)
  FILE_LIST('FR:jobs/**/*.dat',0,0,names,n,printed)
  IF (s=0) AND (n=2) AND (printed=0) AND (names[2]='FR:jobs/Cell02/b.DAT') THEN
    PRINT_FILE(names[2],FALSE,printed)
  ELSE
    WRITE(unused)
  ENDIF
  IF printed<>0 THEN WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'rd:jobs/Cell02/b.DAT':'29'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'rd:jobs/Cell02/b.DAT'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files'],{
            'FR:jobs/Cell01/a.dat':{'hex':'3137'},'FR:jobs/Cell02/b.DAT':{'hex':'3239'},
        })
        self.assertEqual(result['text_output'],'29')

    def test_move_file_busy_precedes_collision_and_failed_batch_keeps_sources(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child=r"""PROGRAM CHILD
VAR stream:FILE busy,collision,missing,invalid,value,unused:INTEGER
BEGIN
  OPEN FILE stream('RO','fr:\sub\b.KL')
  MOVE_FILE('RD:sub/*.KL',busy)
  CLOSE FILE stream
  MOVE_FILE('RD:sub/*.KL',collision)
  MOVE_FILE('RD:absent/*.KL',missing)
  MOVE_FILE('UD1:*.KL',invalid)
  PAUSE
  OPEN FILE stream('RO','RD:sub/a.KL')
  READ stream(value)
  IF (busy=3) AND (collision=2) AND (missing=1) AND (invalid=4) AND NOT UNINIT(value) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        seed={'RD:sub/a.KL':'17','RD:sub/b.KL':'29',r'fr:\sub\b.KL':'old'}
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files=seed)
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['BUSY'],values['COLLISION'],values['MISSING'],values['INVALID']),(3,2,1,4))
        self.assertEqual(result['context']['files'],{key:{'hex':data.encode('ascii').hex()} for key,data in seed.items()})

    def test_compare_file_captures_result_handle_before_pausing_count_selector(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR tmp:FILE reports:ARRAY[2] OF FILE chosen:INTEGER
    differences:ARRAY[2] OF INTEGER s,unused:INTEGER prefix:STRING[7]
ROUTINE count_cell:INTEGER
BEGIN
  chosen=1
  PAUSE
  RETURN 2
END count_cell
BEGIN
  chosen=2
  differences[1]=77
  OPEN FILE tmp('WO','left')
  WRITE tmp('same',CR,'before',CR)
  CLOSE FILE tmp
  OPEN FILE tmp('WO','right')
  WRITE tmp('same',CR,'after',CR)
  CLOSE FILE tmp
  SET_FILE_ATR(reports[2],ATR_EOL,124)
  OPEN FILE reports[2]('RW','comparison')
  COMPARE_FILE('left','right',reports[chosen],TRUE,differences[count_cell()],s)
  IF (s=0) AND (differences[2]=1) AND (differences[1]=77) THEN
    SET_FILE_POS(reports[2],0,s)
    READ reports[2](prefix::7)
    IF prefix='{"mode"' THEN CLOSE FILE reports[2] ELSE WRITE(unused) ENDIF
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['DIFFERENCES'],values['PREFIX']),([77,1],'{"mode"'))
        data=bytes.fromhex(result['context']['files']['comparison']['hex'])
        self.assertEqual(data,b'{"mode":"ascii","left":"left","right":"right","different_lines":1}|'
                              b'{"line":2,"left":"before","right":"after"}|')

    def test_rounded_compare_file_keeps_its_report_and_count_addresses(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR source:FILE reports:ARRAY[2] OF FILE differences:ARRAY[2] OF INTEGER statuses:ARRAY[1] OF INTEGER
    supplied,s,first_pos,second_pos,unused:INTEGER cursor:REAL
ROUTINE last_status:INTEGER
BEGIN
  cursor=2.75
  PAUSE
  RETURN 1
END last_status
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  differences[1]=77
  differences[2]=77
  OPEN FILE source('WO','left')
  WRITE source('same',CR,'before',CR)
  CLOSE FILE source
  OPEN FILE source('WO','right')
  WRITE source('same',CR,'after',CR)
  CLOSE FILE source
  OPEN FILE reports[1]('WO','report_a')
  OPEN FILE reports[2]('WO','report_b')
  COMPARE_FILE('left','right',reports[TRUNC(cursor)],TRUE,differences[TRUNC(cursor)],statuses[last_status()])
  first_pos=GET_FILE_POS(reports[1])
  second_pos=GET_FILE_POS(reports[2])
  IF (statuses[1]=0) AND (((first_pos>0) AND (second_pos=0) AND
     (differences[1]=1) AND (differences[2]=77)) OR ((first_pos=0) AND
     (second_pos>0) AND (differences[1]=77) AND (differences[2]=1))) THEN
    s=0
  ELSE
    s=unused
  ENDIF
  CLOSE FILE reports[1]
  CLOSE FILE reports[2]
END CHILD
"""
        for supplied, selected in ((64, 1), (192, 2)):
            with self.subTest(selected=selected):
                values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare(
                    [('MAIN', main), ('CHILD', child)], variables=values, files={},
                )
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assertEqual(result['status'], 'completed', result['error'])
                actual = result['programs']['CHILD']['values']
                self.assertEqual(actual['S'], 0)
                self.assertEqual(actual['DIFFERENCES'], [1, 77] if selected == 1 else [77, 1])
                self.assertEqual(actual['CURSOR'], 2.75)
                files = result['context']['files']
                for index, name in enumerate(('report_a', 'report_b'), 1):
                    data = bytes.fromhex(files[name]['hex'])
                    if index == selected:
                        self.assertIn(b'"different_lines":1', data)
                    else:
                        self.assertEqual(data, b'')

    def test_rounded_file_availability_captures_output_before_a_pause(self):
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR handle:FILE cursor:REAL counts,statuses:ARRAY[2] OF INTEGER supplied,unused:INTEGER
    outcome:INTEGER
ROUTINE status_cell:INTEGER
BEGIN
  cursor=2.75
  PAUSE
  RETURN 2
END status_cell
BEGIN
  cursor=(supplied AND 255)/256.0+1.5
  counts[1]=77
  counts[2]=77
  statuses[1]=88
  OPEN FILE handle('RO','data')
  BYTES_AHEAD(handle,counts[TRUNC(cursor)],{status}[status_cell()])
  IF (statuses[2]=0) AND (statuses[1]=88) AND
     (((counts[1]=6) AND (counts[2]=77)) OR ((counts[1]=77) AND (counts[2]=6))) THEN
    outcome=0
  ELSE
    outcome=unused
  ENDIF
  CLOSE FILE handle
END CHILD
"""
        for status, supplied, selected in (('statuses', 64, 1), ('statuses', 192, 2), ('counts', 192, 2)):
            with self.subTest(status=status, selected=selected):
                values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
                report, result = self.prepare(
                    [('MAIN', main), ('CHILD', child.format(status=status))],
                    variables=values, files={'data': 'ABCDEF'},
                )
                actual = result['programs']['CHILD']['values']
                if status == 'counts':
                    self.assertIn('condition-source', [item['code'] for item in report['unresolved']])
                    self.assertEqual(result['status'], 'failed')
                    self.assertIn('references must not overlap', result['error']['message'])
                    self.assertEqual(actual['COUNTS'], [77, 77])
                else:
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                    self.assertEqual(result['status'], 'completed', result['error'])
                    self.assertEqual(actual['COUNTS'], [6, 77] if selected == 1 else [77, 6])
                    self.assertEqual(actual['STATUSES'], [88, 0])
                    self.assertEqual(actual['OUTCOME'], 0)

    def test_binary_compare_file_keeps_report_and_count_when_next_source_is_missing(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE n,s,cursor,unused:INTEGER
BEGIN
  OPEN FILE stream('WB','left')
  WRITE stream(1::1,2::1,3::1)
  CLOSE FILE stream
  OPEN FILE stream('WB','right')
  WRITE stream(1::1,4::1,3::1)
  CLOSE FILE stream
  OPEN FILE stream('WO','report')
  COMPARE_FILE('left','right',stream,FALSE,n,s)
  cursor=GET_FILE_POS(stream)
  PAUSE
  COMPARE_FILE('left','missing',stream,FALSE,n,s)
  IF (n=2) AND (s=1) AND (GET_FILE_POS(stream)=cursor) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        data=bytes.fromhex(result['context']['files']['report']['hex'])
        self.assertEqual(data,b'{"mode":"binary","left":"left","right":"right","first_difference":2,'
                              b'"left_byte":2,"right_byte":4}\n')


    def test_compare_file_predefined_output_keeps_cursor_through_another_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE n,s,cursor,unused:INTEGER
BEGIN
  OPEN FILE stream('WB','source')
  WRITE stream(7::1)
  CLOSE FILE stream
  COPY_FILE('source','copy',FALSE,FALSE,s)
  COMPARE_FILE('source','copy',OUTPUT,FALSE,n,s)
  cursor=GET_FILE_POS(OUTPUT)
  PAUSE
  IF (s=0) AND (n=0) AND (cursor=GET_FILE_POS(OUTPUT)) AND (cursor>0) THEN
    CLOSE FILE OUTPUT
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={},
                                   predefined_files={'OUTPUT':{'name':'report','mode':'WO'}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'predefined_files','address':'OUTPUT'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        data=bytes.fromhex(result['context']['files']['report']['hex'])
        self.assertEqual(data,b'{"mode":"binary","left":"source","right":"copy","first_difference":0,'
                              b'"left_byte":null,"right_byte":null}\n')

    def test_binary_saved_comparison_keeps_lifecycle_and_name_facts_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR f:FILE names:ARRAY[2] OF STRING[40]
    n,s,avail,cursor,listed,unused:INTEGER valid:BOOLEAN
BEGIN
  OPEN FILE f('WO','RD:diff.log')
  COMPARE_FILE('left','right',f,FALSE,n,s)
  cursor=GET_FILE_POS(f)
  valid=(s=0) AND NOT UNINIT(n) AND NOT UNINIT(cursor)
  BYTES_AHEAD(f,avail,s)
  valid=valid AND (s=0) AND NOT UNINIT(avail)
  CLOSE FILE f
  MOVE_FILE('RD:diff.log',s)
  valid=valid AND (s=0)
  COPY_FILE('FR:diff.log','copy.log',FALSE,FALSE,s)
  valid=valid AND (s=0)
  PAUSE
  FILE_LIST('*.log',0,0,names,listed,s)
  valid=valid AND (s=0) AND (listed=2) AND (names[1]='FR:diff.log')
  OPEN FILE f('RO','copy.log')
  SET_FILE_POS(f,-1,s)
  valid=valid AND (s=0)
  SET_FILE_POS(f,0,s)
  valid=valid AND (s=0) AND (GET_FILE_POS(f)=0)
  CLOSE FILE f
  OPEN FILE f('WO','copy.log')
  WRITE f('new')
  IF valid AND (GET_FILE_POS(f)=3) THEN WRITE(listed) ELSE WRITE(unused) ENDIF
  CLOSE FILE f
END CHILD
"""
        seed={'left':{'hex':'0102'},'right':{'hex':'0103'}}
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files=seed)
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'left'},report['context_requirements'])
        self.assertIn({'service':'files','address':'right'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 2')
        self.assertEqual(result['context']['files']['copy.log'],{'hex':'6e6577'})

    def test_binary_saved_comparison_preserves_size_for_bounded_update(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        row='frame   .dat        200                 '
        child=f"""PROGRAM CHILD
VAR f:FILE names:ARRAY[1] OF STRING[40] n,s,listed,unused:INTEGER valid:BOOLEAN
BEGIN
  OPEN FILE f('WO','frame.dat')
  WRITE f('{'x'*200}')
  CLOSE FILE f
  OPEN FILE f('UD','frame.dat')
  COMPARE_FILE('left','right',f,FALSE,n,s)
  valid=(s=0) AND NOT UNINIT(n)
  CLOSE FILE f
  PAUSE
  FILE_LIST('frame.dat',0,4,names,listed,s)
  IF valid AND (s=0) AND (listed=1) AND (names[1]='{row}') THEN WRITE(listed) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'left':'a','right':'b'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 1')
        self.assertEqual(len(bytes.fromhex(result['context']['files']['frame.dat']['hex'])),200)

    def test_binary_saved_comparison_tracks_fixed_offsets_after_copy(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child=f"""PROGRAM CHILD
VAR f:FILE n,s,unused:INTEGER header:STRING[8] valid:BOOLEAN
BEGIN
  OPEN FILE f('RWB','report')
  WRITE f('X')
  COMPARE_FILE('left','right',f,FALSE,n,s)
  CLOSE FILE f
  COPY_FILE('report','copy',FALSE,FALSE,s)
  OPEN FILE f('RWB','copy')
  PAUSE
  SET_FILE_POS(f,1000,s)
  valid=(s=2) AND (GET_FILE_POS(f)=0)
  READ f(header::8)
  valid=valid AND (header='X{{"mode"')
  SET_FILE_POS(f,1,s)
  WRITE f('AB')
  valid=valid AND (s=0) AND (GET_FILE_POS(f)=3)
  SET_FILE_POS(f,0,s)
  READ f(header::8)
  WRITE f('{'x'*120}')
  SET_FILE_POS(f,-1,s)
  IF valid AND (header='XABmode"') AND (GET_FILE_POS(f)=128) THEN WRITE(header) ELSE WRITE(unused) ENDIF
  CLOSE FILE f
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'left':'a','right':'b'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],'XABmode"')
        original=bytes.fromhex(result['context']['files']['report']['hex'])
        copied=bytes.fromhex(result['context']['files']['copy']['hex'])
        self.assertEqual(copied,original[:1]+b'AB'+original[3:8]+b'x'*120)

    def test_binary_saved_comparison_retains_outer_ranges_for_update_reads(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child=f"""PROGRAM CHILD
VAR f:FILE n,s,unused:INTEGER head,tail:STRING[4] avail:INTEGER
BEGIN
  OPEN FILE f('WO','report')
  WRITE f('HEAD', '{'x'*192}', 'TAIL')
  CLOSE FILE f
  OPEN FILE f('UDB','report')
  SET_FILE_POS(f,4,s)
  COMPARE_FILE('left','right',f,FALSE,n,s)
  PAUSE
  SET_FILE_POS(f,0,s)
  READ f(head::4)
  SET_FILE_POS(f,196,s)
  BYTES_AHEAD(f,avail,s)
  READ f(tail::4)
  IF (head='HEAD') AND (avail=4) AND (tail='TAIL') THEN WRITE(tail) ELSE WRITE(unused) ENDIF
  CLOSE FILE f
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'left':'a','right':'b'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],'TAIL')

    def test_binary_saved_comparison_leaves_payload_dependent_bytes_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR f:FILE n,s:INTEGER digit:STRING[1]
BEGIN
  OPEN FILE f('RWB','report')
  COMPARE_FILE('left','right',f,FALSE,n,s)
  SET_FILE_POS(f,66,s)
  READ f(digit::1)
  IF digit='1' THEN PAUSE ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'left':'a','right':'b'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'paused',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['DIGIT'],'1')

    def test_binary_saved_comparison_does_not_promote_difference_count_to_constant(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR f:FILE n,s:INTEGER
BEGIN
  OPEN FILE f('WO','report')
  COMPARE_FILE('left','right',f,FALSE,n,s)
  CLOSE FILE f
  IF n=1 THEN PAUSE ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'left':'a','right':'b'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'paused',result['error'])

    def test_binary_saved_self_comparison_keeps_report_content_and_exact_cursor(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR f:FILE n,s,unused:INTEGER header:STRING[7]
BEGIN
  OPEN FILE f('RW','report')
  COMPARE_FILE('seed','seed',f,FALSE,n,s)
  PAUSE
  IF (n=0) AND (s=0) AND (GET_FILE_POS(f)>0) THEN
    SET_FILE_POS(f,0,s)
    READ f(header::7)
    IF header='{"mode"' THEN WRITE(n) ELSE WRITE(unused) ENDIF
    CLOSE FILE f
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'seed':{'hex':'00fffe'}})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'seed'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 0')

    def test_binary_saved_comparison_rejects_insufficient_report_space(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR f:FILE n,s:INTEGER
BEGIN
  OPEN FILE f('WO','report')
  WRITE f('tiny')
  CLOSE FILE f
  OPEN FILE f('UD','report')
  n=77
  s=66
  COMPARE_FILE('left','right',f,FALSE,n,s)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'left':'a','right':'b'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('capacity',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['N'],values['S']),(77,66))
        self.assertEqual(result['context']['files']['report'],{'hex':'74696e79'})

    def test_compare_file_with_saved_content_keeps_following_pause_unresolved(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE n,s:INTEGER
BEGIN
  OPEN FILE stream('WO','report')
  COMPARE_FILE('left','right',stream,TRUE,n,s)
  CLOSE FILE stream
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'left':'a','right':'b'})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'paused',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['N'],1)

    def test_large_seeded_binary_file_reads_overlay_and_saved_neighbors_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE before,value,after,s,unused:INTEGER
ROUTINE width:INTEGER
BEGIN
  PAUSE
  RETURN 2
END width
BEGIN
  OPEN FILE stream('UDB','data')
  SET_FILE_POS(stream,70000,s)
  WRITE stream(258::2)
  SET_FILE_POS(stream,70001,s)
  WRITE stream(3::1)
  SET_FILE_POS(stream,69999,s)
  READ stream(before::1,value::width(),after::1)
  IF (GET_FILE_POS(stream)=70003) AND NOT UNINIT(value) AND NOT UNINIT(after) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'data':'A'*70010})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'data'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['BEFORE'],values['VALUE'],values['AFTER']),(65,770,65))

    def test_binary_overwrite_recovers_known_window_in_large_source_file_after_reopen(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        payload=','.join(['chunk']*260)
        child=f"""PROGRAM CHILD
VAR stream:FILE chunk:STRING[254] first,second,s,unused:INTEGER
BEGIN
  chunk='{'A'*254}'
  OPEN FILE stream('RWB','data')
  WRITE stream({payload})
  SET_FILE_POS(stream,64000,s)
  WRITE stream(258::2,-19::2)
  SET_FILE_POS(stream,64001,s)
  WRITE stream(3::1)
  CLOSE FILE stream
  PAUSE
  OPEN FILE stream('RB','data')
  SET_FILE_POS(stream,64000,s)
  READ stream(first::2,second::2)
  IF (first=770) AND (second=-19) AND (GET_FILE_POS(stream)=64004) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertNotIn({'service':'files','address':'data'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['SECOND']),(770,-19))

    def test_large_unretained_write_shadows_original_saved_bytes(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        payload=','.join(['chunk']*260)
        child=f"""PROGRAM CHILD
VAR stream:FILE chunk:STRING[254] value,s:INTEGER
BEGIN
  chunk='{'B'*254}'
  OPEN FILE stream('UDB','data')
  WRITE stream({payload})
  SET_FILE_POS(stream,0,s)
  READ stream(value::1)
  CLOSE FILE stream
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'data':'A'*66041})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'paused',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['VALUE'],66)

    def test_large_text_file_read_can_use_known_suffix_after_unretained_prefix(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        payload=','.join(['chunk']*260)
        child=f"""PROGRAM CHILD
VAR stream:FILE chunk:STRING[254] first,second,s,unused:INTEGER
BEGIN
  chunk='{'A'*254}'
  OPEN FILE stream('RW','data')
  WRITE stream({payload})
  WRITE stream('17 29')
  SET_FILE_POS(stream,66040,s)
  PAUSE
  READ stream(first,second)
  IF (first=17) AND (second=29) AND (BYTES_LEFT(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['SECOND']),(17,29))

    def test_editable_queue_edits_feed_binary_file_across_pause(self):
        main = """PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR queue:QUEUE_TYPE backing:ARRAY[2] OF INTEGER
    stream:FILE supplied,updated,entry,status,first,last,unused:INTEGER
BEGIN
  INIT_QUEUE(queue)
  APPEND_QUEUE(supplied,queue,backing,entry,status)
  PAUSE
  INSERT_QUEUE(11,entry,queue,backing,status)
  MODIFY_QUEUE(updated,entry,queue,backing,status)
  OPEN FILE stream('WB','out')
  WRITE stream(queue)
  CLOSE FILE stream
  OPEN FILE stream('RB','out')
  READ stream(first,last)
  IF (entry=1) AND (first=11) AND (GET_FILE_POS(stream)=8) AND (NOT UNINIT(last)) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=7),
                     dict(program='CHILD', path='UPDATED', type='INTEGER', value=21)]
        report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={}, variables=variables)
        self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
        self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                    ('variable', 'CHILD', 'UPDATED', 'conditional')])
        self.assertEqual(result['status'], 'completed', result['error'])
        values = result['programs']['CHILD']['values']
        self.assertEqual(values['QUEUE']['entries'], [[2, 11], [1, 21]])
        self.assertEqual((values['FIRST'], values['LAST']), (11, 21))
        self.assertEqual(result['context']['files'], {'out': {'hex': '0b00000015000000'}})

    def test_editable_modify_queue_keeps_topology_through_binary_file_and_pause(self):
        main = """PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child = """PROGRAM CHILD
VAR queue:QUEUE_TYPE backing:ARRAY[2] OF INTEGER
    stream:FILE selector,updated,entry,status,first,last,unused:INTEGER
BEGIN
  INIT_QUEUE(queue)
  APPEND_QUEUE(17,queue,backing,entry,status)
  APPEND_QUEUE(41,queue,backing,entry,status)
  MODIFY_QUEUE(updated,selector,queue,backing,status)
  PAUSE
  OPEN FILE stream('WB','out')
  WRITE stream(queue)
  CLOSE FILE stream
  OPEN FILE stream('RB','out')
  READ stream(first,last)
  IF (GET_FILE_POS(stream)=8) AND (NOT UNINIT(first)) AND (NOT UNINIT(last)) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        for selector, expected in ((1, [[1, 21], [2, 41]]), (3, [[1, 17], [2, 41]])):
            with self.subTest(selector=selector):
                variables = [dict(program='CHILD', path='SELECTOR', type='INTEGER', value=selector),
                             dict(program='CHILD', path='UPDATED', type='INTEGER', value=21)]
                report, result = self.prepare([('MAIN', main), ('CHILD', child)], files={}, variables=variables)
                self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])
                self.assert_inputs(report, [('variable', 'CHILD', 'SELECTOR', 'conditional'),
                                            ('variable', 'CHILD', 'UPDATED', 'conditional')])
                self.assertEqual(result['status'], 'completed', result['error'])
                values = result['programs']['CHILD']['values']
                self.assertEqual(values['QUEUE']['entries'], expected)
                self.assertEqual((values['FIRST'], values['LAST']), (expected[0][1], expected[1][1]))

    def test_queue_file_read_keeps_ids_and_allows_rebinding_after_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE original,rebound:ARRAY[3] OF INTEGER
    stream:FILE first,last,entry,item,tail,next_id,s,unused:INTEGER valid:BOOLEAN
ROUTINE field_width:INTEGER
BEGIN
  PAUSE
  RETURN 3
END field_width
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(7,q,original,first,s)
  APPEND_QUEUE(9,q,original,last,s)
  OPEN FILE stream('RW','out')
  WRITE stream(' 42 43',CR,'99')
  SET_FILE_POS(stream,0,s)
  READ stream(q::field_width(),CR,tail)
  GET_QUEUE(q,rebound,item,entry,s)
  valid=(item=42) AND (entry=first) AND (tail=99) AND (s=0)
  APPEND_QUEUE(51,q,rebound,next_id,s)
  IF valid AND (next_id=last+1) AND (original[2]=9) AND (rebound[1]=43) AND (BYTES_LEFT(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['ITEM'],values['ENTRY'],values['TAIL']),(42,1,99))
        self.assertEqual((values['ORIGINAL'],values['REBOUND']),([7,9,0],[43,51,0]))
        self.assertEqual(values['Q'],{'initialized':True,'entries':[[2,43],[3,51]]})

    def test_queue_bank_binary_read_keeps_order_and_explicit_backing_write(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2,3] OF QUEUE_TYPE left_buf,right_buf:ARRAY[2] OF INTEGER
    stream:FILE entry,s,unused:INTEGER
ROUTINE pick_row:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick_row
BEGIN
  INIT_QUEUE(bank[2,1])
  INIT_QUEUE(bank[2,2])
  INIT_QUEUE(bank[2,3])
  APPEND_QUEUE(7,bank[2,1],left_buf,entry,s)
  APPEND_QUEUE(8,bank[2,3],right_buf,entry,s)
  OPEN FILE stream('RWB','out')
  WRITE stream(17,19,23)
  SET_FILE_POS(stream,0,s)
  READ stream(bank[pick_row()],left_buf[1])
  IF (left_buf[1]=23) AND (right_buf[1]=8) AND (GET_FILE_POS(stream)=12) THEN
    CLOSE FILE stream
    WRITE(bank[2])
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual([queue['entries'] for queue in values['BANK'][1]],[[[1,17]],[],[[1,19]]])
        self.assertEqual((values['LEFT_BUF'],values['RIGHT_BUF']),([23,0],[8,0]))
        self.assertEqual(result['text_output'],' 17 19')

    def test_file_read_keeps_bounded_collection_layouts_across_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        template = """PROGRAM CHILD
{types}
VAR bank:ARRAY[2,2] OF {storage} stream:FILE
    left_buf,right_buf:ARRAY[3] OF INTEGER
    supplied,choice,visits,status,entry,tail,cursor,selected,unused:INTEGER
ROUTINE row_index:INTEGER VAR captured:INTEGER BEGIN
  captured=choice
  visits=visits+1
  PAUSE
  RETURN captured
END row_index
ROUTINE field_width:INTEGER BEGIN
  choice=2
  visits=visits+1
  PAUSE
  {mutation}
  RETURN 4
END field_width
BEGIN
  visits=0
  tail=77
  choice=(supplied AND 1)+{offset}
  {prepare}
  OPEN FILE stream('RWB','out')
  WRITE stream(17,19,23,29)
  SET_FILE_POS(stream,0,status)
  READ stream(bank[{selector}]::field_width(),tail)
  cursor=GET_FILE_POS(stream)
  IF (cursor={first_pos}) AND (tail={first_tail}) THEN
    selected=1
  ELSE
    IF (cursor={second_pos}) AND (tail={second_tail}) THEN selected=2 ELSE selected=unused ENDIF
  ENDIF
  IF visits<>{pauses} THEN selected=unused ENDIF
  CLOSE FILE stream
END CHILD"""
        queues = """INIT_QUEUE(bank[1,1])
  INIT_QUEUE(bank[1,2])
  INIT_QUEUE(bank[2,1])
  INIT_QUEUE(bank[2,2])
  APPEND_QUEUE(7,bank[1,1],left_buf,entry,status)
  APPEND_QUEUE(8,bank[2,1],right_buf,entry,status)
  APPEND_QUEUE(9,bank[2,1],right_buf,entry,status)"""
        paths = """bank[1,1].total=70
  bank[1,2].total=71
  bank[2,1].total=80
  bank[2,2].total=81
  APPEND_NODE(bank[2,2],status)
  bank[2,2,1].amount=9"""

        def run(shape, supplied, *, mutation='', offset=1):
            path = shape == 'path-row'
            cell = shape == 'queue-cell'
            pauses = 1 if cell else 2
            handoffs = "\n  ".join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            types = ("TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE\n"
                     "     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE") if path else ''
            storage = 'PATH NODEDATA=node_t PATHHEADER=header_t' if path else 'QUEUE_TYPE'
            endpoints = (12, 23, 16, 29) if path else (8, 19, 12, 23)
            child = template.format(types=types, storage=storage, mutation=mutation, offset=offset, pauses=pauses,
                                    prepare=paths if path else queues, selector='choice,1' if cell else 'row_index()',
                                    first_pos=endpoints[0], first_tail=endpoints[1],
                                    second_pos=endpoints[2], second_tail=endpoints[3])
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            return self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', child)],
                                variables=values, files={})

        for shape in ('queue-row', 'queue-cell', 'path-row'):
            for supplied in (0, 1):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(shape, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['CHOICE'], values['SELECTED']), (2, supplied+1))
                    left, right = values['BANK']
                    if shape == 'path-row':
                        self.assertEqual([item['data']['TOTAL'] for item in left], [17, 19] if supplied == 0 else [70, 71])
                        self.assertEqual([item['data']['TOTAL'] for item in right], [80, 81] if supplied == 0 else [17, 19])
                        self.assertEqual(right[1]['nodes'], [{'AMOUNT': 9 if supplied == 0 else 23}])
                    else:
                        self.assertEqual(left[0]['entries'], [[1, 17 if supplied == 0 else 7]])
                        self.assertEqual(right[0]['entries'], [[1, 8], [2, 9]] if supplied == 0 else [[1, 17], [2, 19]])
                        self.assertEqual((values['LEFT_BUF'][:2], values['RIGHT_BUF'][:2]), ([7, 0], [8, 9]))
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * values['VISITS'])

        mutation = 'INIT_QUEUE(bank[1,1]) APPEND_QUEUE(7,bank[1,1],left_buf,entry,status)'
        for supplied, expected_status in ((0, 'failed'), (1, 'completed')):
            report, result = run('queue-row', supplied, mutation=mutation)
            self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], expected_status, result['error'])
            if supplied == 0:
                self.assertIn('Queue READ capture changed', result['error']['message'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['TAIL'], values['STREAM']['position']), (77, 0))
            else:
                self.assertEqual(result['programs']['CHILD']['values']['SELECTED'], 2)

        report, result = run('path-row', 0, offset=0)
        self.assertIn('dynamic-address', {row['code'] for row in report['unresolved']})
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 0', result['error']['message'])

    def test_queue_format_reinitialization_invalidates_batch_even_with_equal_entries(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE backing:ARRAY[2] OF INTEGER stream:FILE entry,s,value,entered:INTEGER
ROUTINE changing_width:INTEGER
BEGIN
  PAUSE
  INIT_QUEUE(q)
  APPEND_QUEUE(7,q,backing,entry,s)
  RETURN 4
END changing_width
BEGIN
  entered=0
  value=77
  INIT_QUEUE(q)
  APPEND_QUEUE(7,q,backing,entry,s)
  OPEN FILE stream('RB','in')
  READ stream(value,q::changing_width())
  entered=1
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':{'hex':'090000002a000000'}})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('Queue READ capture changed',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['VALUE'],values['ENTERED'],values['STREAM']['position']),(77,0,0))
        self.assertEqual(values['Q']['entries'],[[1,7]])

    def test_saved_file_queue_values_stay_editable_through_copy_and_get(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE original,rebound,copy_buf:ARRAY[2] OF INTEGER
    stream:FILE first,last,entry,item,copied,count,s,unused:INTEGER valid:BOOLEAN
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(7,q,original,first,s)
  APPEND_QUEUE(9,q,original,last,s)
  OPEN FILE stream('RO','in')
  READ stream(q)
  CLOSE FILE stream
  PAUSE
  COPY_QUEUE(q,rebound,first,1,copy_buf,count,s)
  copied=copy_buf[1]
  GET_QUEUE(q,rebound,item,entry,s)
  valid=(entry=first) AND (count=1) AND (s=0)
  IF NOT valid THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':'42 43'})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertIn({'service':'files','address':'in'},report['context_requirements'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['ITEM'],values['COPIED'],values['ENTRY']),(42,43,1))
        self.assertEqual((values['ORIGINAL'],values['REBOUND']),([7,9],[43,0]))

        child=child.replace('s,unused:INTEGER','s,unused,other:INTEGER').replace(
            'IF NOT valid THEN\n    WRITE(unused)\n  ENDIF',
            'IF item=42 THEN\n    WRITE(unused)\n  ELSE\n    WRITE(other)\n  ENDIF')
        report,_=self.prepare([('MAIN',main),('CHILD',child)],files={'in':'42 43'},replay=False)
        self.assert_inputs(report,[('variable','CHILD','UNUSED','conditional'),
                                   ('variable','CHILD','OTHER','conditional')])

    def test_queue_read_rejects_duplicate_and_truncated_destinations_atomically(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        for operands, message in (('value,q,q','must be disjoint'),('value,q','End of memory file')):
            with self.subTest(operands=operands):
                child=f"""PROGRAM CHILD
VAR q:QUEUE_TYPE backing:ARRAY[2] OF INTEGER stream:FILE entry,s,value:INTEGER
BEGIN
  value=77
  INIT_QUEUE(q)
  APPEND_QUEUE(7,q,backing,entry,s)
  OPEN FILE stream('RB','in')
  READ stream({operands})
  PAUSE
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':{'hex':'09000000'}})
                self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'],'failed')
                self.assertIn(message,result['error']['message'])
                values=result['programs']['CHILD']['values']
                self.assertEqual((values['VALUE'],values['STREAM']['position']),(77,0))
                self.assertEqual((values['Q']['entries'],values['BACKING']),([[1,7]],[7,0]))

    def test_restored_queue_keeps_entry_order_and_sequence_through_linked_edits(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE backing,output_values:ARRAY[3] OF INTEGER
    item,entry,next_id,count,copied,s,unused:INTEGER
BEGIN
  output_values[2]=55
  COPY_QUEUE(q,backing,7,1,output_values,count,s)
  PAUSE
  copied=output_values[1]
  GET_QUEUE(q,backing,item,entry,s)
  APPEND_QUEUE(88,q,backing,next_id,s)
  IF (entry=7) AND (next_id=10) AND (count=1) AND (s=0) AND (output_values[2]=55) THEN
    WRITE(next_id)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        queue=dict(initialized=True,sequence=9,entries=[[7,41],[2,53]])
        seed=dict(program='CHILD',path='Q',type=['QUEUE_TYPE'],value=queue)
        report,result=self.prepare([('MAIN',main),('CHILD',child)],variables=[seed])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(report['binding_storage'],[dict(program='CHILD',path='Q',type=['QUEUE_TYPE'])])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['ITEM'],values['COPIED'],values['ENTRY'],values['NEXT_ID']),(41,53,7,10))
        self.assertEqual(values['Q']['entries'],[[2,53],[10,88]])
        self.assertEqual(values['BACKING'],[53,88,0])

        child=child.replace('s,unused:INTEGER','s,unused,other:INTEGER').replace(
            "IF (entry=7) AND (next_id=10) AND (count=1) AND (s=0) AND (output_values[2]=55) THEN\n    WRITE(next_id)",
            'IF item=41 THEN\n    WRITE(other)')
        report,_=self.prepare([('MAIN',main),('CHILD',child)],variables=[seed],replay=False)
        self.assert_inputs(report,[('variable','CHILD','OTHER','conditional'),
                                   ('variable','CHILD','UNUSED','conditional')])

    def test_restored_queue_bank_file_read_tracks_selected_row_only(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2,2] OF QUEUE_TYPE backing:ARRAY[2] OF INTEGER
    stream:FILE entry,item,s,unused:INTEGER
ROUTINE pick_row:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick_row
BEGIN
  OPEN FILE stream('RWB','out')
  WRITE stream(23,29)
  SET_FILE_POS(stream,0,s)
  READ stream(bank[pick_row()])
  GET_QUEUE(bank[2,1],backing,item,entry,s)
  IF (entry=2) AND (item=23) AND (backing[1]=29) AND (BYTES_LEFT(stream)=0) THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        uninitialized=dict(initialized=False,sequence=0,entries=[])
        occupied=dict(initialized=True,sequence=4,entries=[[2,9],[4,8]])
        empty=dict(initialized=True,sequence=3,entries=[])
        schema=['ARRAY',[2,2],['QUEUE_TYPE']]
        seed=dict(program='CHILD',path='BANK',type=schema,value=[[uninitialized,uninitialized],[occupied,empty]])
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={},variables=[seed])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(report['binding_storage'],[dict(program='CHILD',path='BANK',type=schema)])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['ITEM'],values['ENTRY'],values['BACKING']),(23,2,[29,0]))
        self.assertEqual([queue['entries'] for queue in values['BANK'][1]],[[[4,29]],[]])
        self.assertEqual(result['context']['files'],{'out':{'hex':'170000001d000000'}})

        uninitialized_row=dict(seed,value=[[uninitialized,uninitialized],[occupied,uninitialized]])
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={},variables=[uninitialized_row])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('INIT_QUEUE',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['BANK'][1][0]['entries'],[[2,9],[4,8]])
        self.assertEqual(values['STREAM']['position'],0)

    def test_init_queue_replaces_saved_topology_before_first_use(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR q:QUEUE_TYPE backing:ARRAY[2] OF INTEGER entry,s,unused:INTEGER
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(3,q,backing,entry,s)
  IF (entry=1) AND (s=0) THEN
    PAUSE
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        queue=dict(initialized=True,sequence=9,entries=[[7,41]])
        seed=dict(program='CHILD',path='Q',type=['QUEUE_TYPE'],value=queue)
        report,result=self.prepare([('MAIN',main),('CHILD',child)],variables=[seed])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait'])
        self.assertNotIn('binding_storage',report)
        self.assertEqual(result['status'],'paused',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['Q']['entries'],[[1,3]])

    def test_named_queue_components_keep_original_cells_through_pinned_forwarding(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=ARRAY[2] OF QUEUE_TYPE
     plane_t=ARRAY[2] OF row_t
VAR bank:ARRAY[2] OF plane_t backing:ARRAY[3] OF INTEGER
    selected,entry,item,s,unused:INTEGER
ROUTINE relay(plane:plane_t; backing:ARRAY[3] OF INTEGER; amount,entry:INTEGER) FROM LIB
ROUTINE pick_plane:INTEGER
BEGIN
  PAUSE
  RETURN selected
END pick_plane
ROUTINE next_amount:INTEGER
BEGIN
  selected=2
  PAUSE
  RETURN 23
END next_amount
BEGIN
  selected=1
  relay(bank[pick_plane()],backing,next_amount(),entry)
  GET_QUEUE(bank[1,2,1],backing,item,entry,s)
  IF (item=23) AND (entry=1) AND (backing[1]=19) AND UNINIT(bank[2,2,1]) THEN
    WRITE(item)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
TYPE row_t=ARRAY[2] OF QUEUE_TYPE
     plane_t=ARRAY[2] OF row_t
ROUTINE fill(q:QUEUE_TYPE; backing:ARRAY[3] OF INTEGER; amount,entry:INTEGER)
VAR stream:FILE s:INTEGER
BEGIN
  IF UNINIT(q) THEN
    INIT_QUEUE(q)
  ENDIF
  APPEND_QUEUE(0,q,backing,entry,s)
  OPEN FILE stream('RWB','out')
  WRITE stream(amount)
  SET_FILE_POS(stream,0,s)
  PAUSE
  IF NOT UNINIT(q) THEN
    READ stream(q)
    APPEND_QUEUE(19,q,backing,entry,s)
    CLOSE FILE stream
  ENDIF
END fill
ROUTINE forward(row:ARRAY OF QUEUE_TYPE; backing:ARRAY[3] OF INTEGER; amount,entry:INTEGER)
BEGIN
  IF ARRAY_LEN(row)=2 THEN
    fill(row[1],backing,amount,entry)
  ENDIF
END forward
ROUTINE relay(plane:plane_t; backing:ARRAY[3] OF INTEGER; amount,entry:INTEGER)
BEGIN
  IF (ARRAY_LEN(plane)=2) AND (ARRAY_LEN(plane,2)=2) THEN
    forward(plane[2],backing,amount,entry)
  ENDIF
END relay
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['BANK'][0][1][0]['entries'],[[2,19]])
        self.assertFalse(values['BANK'][1][1][0]['initialized'])
        self.assertEqual(values['BACKING'],[19,0,0])
        self.assertEqual(result['text_output'],' 23')
        self.assertEqual(result['context']['files'],{'out':{'hex':'17000000'}})

    def test_queue_prefix_and_grouped_scalar_snapshot_before_later_arguments(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2,2] OF QUEUE_TYPE backing:ARRAY[2] OF INTEGER
    first,s,found,unused:INTEGER
ROUTINE change_original:INTEGER
BEGIN
  MODIFY_QUEUE(41,first,bank[1,1],backing,s)
  PAUSE
  RETURN 1
END change_original
ROUTINE take_private(q:QUEUE_TYPE; found:INTEGER)
VAR other:ARRAY[2] OF INTEGER entry,status:INTEGER
BEGIN
  PAUSE
  GET_QUEUE(q,other,found,entry,status)
END take_private
ROUTINE inspect(row:ARRAY OF QUEUE_TYPE; changed,found:INTEGER)
BEGIN
  IF UNINIT(row[2]) AND (ARRAY_LEN(row)=2) AND (changed=1) THEN
    INIT_QUEUE(row[2])
    take_private((row[1]),found)
  ENDIF
END inspect
BEGIN
  INIT_QUEUE(bank[1,1])
  APPEND_QUEUE(7,bank[1,1],backing,first,s)
  inspect(bank[1],change_original(),found)
  IF (found=7) AND (backing[1]=41) AND UNINIT(bank[1,2]) THEN
    WRITE(found)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['BANK'][0][0]['entries'],[[1,41]])
        self.assertFalse(values['BANK'][0][1]['initialized'])
        self.assertEqual(values['FOUND'],7)
        self.assertEqual(result['text_output'],' 7')

    def test_borrowed_queue_shape_is_checked_after_pausing_later_argument(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR bank:ARRAY[2] OF QUEUE_TYPE entered:INTEGER
ROUTINE later_argument:INTEGER
BEGIN
  PAUSE
  RETURN 1
END later_argument
ROUTINE fixed(q:ARRAY[3] OF QUEUE_TYPE; flag:INTEGER)
BEGIN
  entered=flag
  INIT_QUEUE(q[1])
  PAUSE
END fixed
ROUTINE relay(q:ARRAY OF QUEUE_TYPE)
BEGIN
  fixed(q,later_argument())
END relay
BEGIN
  entered=0
  relay(bank)
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('parameter binding type mismatch',result['error']['message'].lower())
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['ENTERED'],0)
        self.assertFalse(values['BANK'][0]['initialized'])

    def test_borrowed_path_bank_component_survives_pinned_forwarding_and_file_read(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
     row_t=ARRAY[2] OF route_t
VAR bank:ARRAY[2] OF row_t selected,unused:INTEGER valid:BOOLEAN
ROUTINE relay(row:row_t; amount:INTEGER) FROM LIB
ROUTINE pick_row:INTEGER
BEGIN
  PAUSE
  RETURN selected
END pick_row
ROUTINE next_amount:INTEGER
BEGIN
  selected=2
  PAUSE
  RETURN 23
END next_amount
BEGIN
  selected=1
  relay(bank[pick_row()],next_amount())
  valid=(PATH_LEN(bank[1,2])=1) AND (PATH_LEN(bank[2,2])=0) AND (bank[1,2].total=9)
  IF valid AND (bank[1,2,1].amount=23) THEN
    WRITE(bank[1,2,1].amount)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
     row_t=ARRAY[2] OF route_t
ROUTINE fill(route:route_t; amount:INTEGER)
VAR stream:FILE s:INTEGER
BEGIN
  IF PATH_LEN(route)=0 THEN
    route.total=9
    APPEND_NODE(route,s)
  ENDIF
  OPEN FILE stream('RWB','out')
  WRITE stream(amount)
  SET_FILE_POS(stream,0,s)
  PAUSE
  READ stream(route[1])
  CLOSE FILE stream
END fill
ROUTINE relay(row:row_t; amount:INTEGER)
BEGIN
  IF ARRAY_LEN(row)=2 THEN
    fill(row[2],amount)
  ENDIF
END relay
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['BANK'][0][1],{'data':{'TOTAL':9},'nodes':[{'AMOUNT':23}]})
        self.assertEqual(values['BANK'][1][1]['nodes'],[])
        self.assertEqual(result['context']['files'],{'out':{'hex':'17000000'}})

    def test_path_prefix_and_grouped_scalar_keep_private_partial_records(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR bank:ARRAY[2,2] OF route_t s,found,unused:INTEGER valid:BOOLEAN
ROUTINE change_original:INTEGER
BEGIN
  bank[1,1].total=41
  bank[1,1,1].amount=42
  PAUSE
  RETURN 1
END change_original
ROUTINE fill_private(route:route_t; found:INTEGER)
VAR stream:FILE s:INTEGER
BEGIN
  OPEN FILE stream('RWB','out')
  WRITE stream(23)
  SET_FILE_POS(stream,0,s)
  PAUSE
  READ stream(route[1])
  found=route[1].amount+route.total
  route.total=99
  CLOSE FILE stream
END fill_private
ROUTINE inspect(row:ARRAY OF route_t; changed,found:INTEGER)
BEGIN
  IF (PATH_LEN(row[1])=1) AND (ARRAY_LEN(row)=2) AND (changed=1) THEN
    fill_private((row[1]),found)
    IF row[1].total<>7 THEN
      found=0
    ENDIF
  ENDIF
END inspect
BEGIN
  bank[1,1].total=7
  bank[1,2].total=0
  APPEND_NODE(bank[1,1],s)
  inspect(bank[1],change_original(),found)
  valid=(found=30) AND (bank[1,1].total=41) AND (bank[1,1,1].amount=42)
  IF valid THEN
    WRITE(found)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['BANK'][0][0],{'data':{'TOTAL':41},'nodes':[{'AMOUNT':42}]})
        self.assertEqual(values['FOUND'],30)
        self.assertEqual(result['text_output'],' 30')

    def test_path_len_retains_pausing_selector_and_checks_current_count(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
VAR bank:ARRAY[2] OF route_t count,s,unused:INTEGER
ROUTINE pick:INTEGER
BEGIN
  APPEND_NODE(bank[2],s)
  PAUSE
  RETURN 2
END pick
BEGIN
  APPEND_NODE(bank[2],s)
  count=PATH_LEN(bank[pick()])
  IF count=2 THEN
    WRITE(count)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['COUNT'],2)
        self.assertEqual(result['text_output'],' 2')

    def test_path_assignment_snapshots_source_before_pausing_destination_selector(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR source:route_t dest:ARRAY[2] OF route_t seed:node_t s,unused:INTEGER valid:BOOLEAN
ROUTINE choose_dest:INTEGER
BEGIN
  source.total=77
  source[1].amount=88
  PAUSE
  RETURN 2
END choose_dest
BEGIN
  source.total=3
  seed.amount=17
  APPEND_NODE(source,seed,s)
  dest[choose_dest()]=source
  valid=(PATH_LEN(dest[1])=0) AND (PATH_LEN(dest[2])=1) AND (dest[2].total=3)
  IF valid AND (dest[2,1].amount=17) AND (source[1].amount=88) THEN
    WRITE(dest[2,1].amount)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['DEST'][1],{'data':{'TOTAL':3},'nodes':[{'AMOUNT':17}]})
        self.assertEqual(values['SOURCE'],{'data':{'TOTAL':77},'nodes':[{'AMOUNT':88}]})

    def test_path_array_assignment_keeps_private_row_across_pause(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
VAR bank:ARRAY[2,2] OF route_t seed:node_t s,unused:INTEGER
ROUTINE choose_row:INTEGER
BEGIN
  seed.amount=94
  APPEND_NODE(bank[2,1],seed,s)
  PAUSE
  RETURN 1
END choose_row
BEGIN
  seed.amount=43
  APPEND_NODE(bank[2,1],seed,s)
  bank[choose_row()]=bank[2]
  IF (PATH_LEN(bank[1,1])=1) AND (PATH_LEN(bank[2,1])=2) AND (bank[1,1,1].amount=43) THEN
    WRITE(bank[1,1,1].amount)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['BANK'][0][0]['nodes'],[{'AMOUNT':43}])
        self.assertEqual(values['BANK'][1][0]['nodes'],[{'AMOUNT':43},{'AMOUNT':94}])

    def test_live_collection_assignments_keep_bounded_source_and_destination(self):
        types = """TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=header_t"""
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{types}
VAR source,target:ARRAY[2,2] OF {storage}
    supplied,source_slot,target_slot,cycle,visits,after_copy,unused:INTEGER alternate:BOOLEAN
ROUTINE build(payload:INTEGER):{storage}
VAR {builder_vars}
BEGIN
  {initialize}
  RETURN item
END build
ROUTINE source_for:INTEGER VAR saved:INTEGER BEGIN
  saved=source_slot
  source_slot=99
  source[1,1]=build(41)
  visits=visits+1
  IF alternate THEN PAUSE RETURN saved ENDIF
  PAUSE
  RETURN saved
END source_for
ROUTINE target_for:INTEGER VAR saved:INTEGER BEGIN
  saved=target_slot
  target_slot=99
  source_slot=99
  source[1,1]=build(91)
  source[2,1]=build(99)
  visits=visits+1
  IF alternate THEN PAUSE RETURN saved ENDIF
  PAUSE
  RETURN saved
END target_for
BEGIN
  source[1,1]=build(11) source[1,2]=build(12)
  source[2,1]=build(21) source[2,2]=build(22)
  source_slot=(supplied AND 1)+{offset}
  target_slot={limit}-(supplied AND 1)
  visits=0
  FOR cycle=1 TO 1 DO
    {assignment}
  ENDFOR
  IF (visits={pauses}) AND ({guard}) THEN WRITE(after_copy) ELSE WRITE(unused) ENDIF
END CHILD"""

        def run(kind, prefix, supplied, *, bad=None):
            path = kind == 'path'
            storage = 'route_t' if path else 'QUEUE_TYPE'
            if path:
                builder_vars = 'item:route_t seed:node_t status:INTEGER'
                initialize = 'item.total=payload seed.amount=payload APPEND_NODE(item,seed,status)'
                guard = 'PATH_LEN(target[1,1])+PATH_LEN(target[2,1])=1'
            else:
                builder_vars = 'item:QUEUE_TYPE backing:ARRAY[2] OF INTEGER number,status:INTEGER'
                initialize = 'INIT_QUEUE(item) APPEND_QUEUE(payload,item,backing,number,status)'
                guard = '(UNINIT(target[1,1]) AND NOT UNINIT(target[2,1])) OR (NOT UNINIT(target[1,1]) AND UNINIT(target[2,1]))'
            assignment = ('target[target_for()]=source[source_slot]' if prefix
                          else 'target[target_for(),1]=source[source_for(),1]')
            pauses = 1 if prefix or bad == 'source' else 2
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            source = child.format(types=types, storage=storage, builder_vars=builder_vars, initialize=initialize,
                                  offset=2 if bad == 'source' else 1, limit=3 if bad == 'target' else 2,
                                  assignment=assignment, pauses=pauses, guard=guard)
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)),
                dict(program='CHILD', path='AFTER_COPY', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            original = [[[11 if prefix else 41], [12]], [[21], [22]]]
            expected_source = original if bad == 'source' else [[[91], [12]], [[99], [22]]]
            expected_target = [[[], []], [[], []]]
            if bad:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
            else:
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(result['text_output'], ' 73')
                selected = original[supplied]
                expected_target[1 - supplied] = selected if prefix else [selected[0], []]
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                            ('variable', 'CHILD', 'ALTERNATE', 'conditional'),
                                            ('variable', 'CHILD', 'AFTER_COPY', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

            def contents(item):
                if path:
                    payloads = [node['AMOUNT'] for node in item['nodes']]
                    if payloads:
                        self.assertEqual(item['data']['TOTAL'], payloads[0])
                    return payloads
                self.assertEqual(item['initialized'], bool(item['entries']))
                return [value for _, value in item['entries']]

            self.assertEqual([[contents(item) for item in row] for row in values['SOURCE']], expected_source)
            self.assertEqual([[contents(item) for item in row] for row in values['TARGET']], expected_target)

        for kind, prefix, supplied in product(('path', 'queue'), (False, True), (0, 1)):
            with self.subTest(kind=kind, prefix=prefix, supplied=supplied):
                run(kind, prefix, supplied)
        with self.subTest(reference='out-of-range source'):
            run('path', False, 1, bad='source')
        with self.subTest(reference='out-of-range target'):
            run('queue', True, 0, bad='target')

    def test_copy_path_keeps_replaced_descriptor_and_reverse_bounds_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR source,replacement,dest:route_t seed:node_t
    codes:ARRAY[2] OF INTEGER s,unused:INTEGER valid:BOOLEAN
ROUTINE first_bound:INTEGER
BEGIN
  COPY_PATH(replacement,0,0,source,s)
  PAUSE
  RETURN 2
END first_bound
ROUTINE pick_status:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick_status
BEGIN
  source.total=3
  replacement.total=9
  seed.amount=17
  APPEND_NODE(source,seed,s)
  seed.amount=19
  APPEND_NODE(source,seed,s)
  seed.amount=88
  APPEND_NODE(replacement,seed,s)
  COPY_PATH(source,first_bound(),1,dest,codes[pick_status()],FALSE)
  COPY_PATH(source,99,1,dest,codes[1])
  valid=(codes[1]=2) AND (codes[2]=0) AND (PATH_LEN(source)=1) AND (PATH_LEN(dest)=2)
  IF valid AND (dest.total=3) AND (dest[1].amount=19) AND (dest[2].amount=17) THEN
    WRITE(dest[1].amount)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['DEST'],{'data':{'TOTAL':3},'nodes':[{'AMOUNT':19},{'AMOUNT':17}]})
        self.assertEqual(values['SOURCE'],{'data':{'TOTAL':9},'nodes':[{'AMOUNT':88}]})
        self.assertEqual(values['CODES'],[2,0])

    def test_path_range_write_keeps_descriptor_replaced_by_pausing_bound(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR source,replacement:route_t seed:node_t s,unused:INTEGER
ROUTINE first_bound:INTEGER
BEGIN
  COPY_PATH(replacement,0,0,source,s)
  PAUSE
  RETURN 2
END first_bound
BEGIN
  source.total=3
  replacement.total=9
  seed.amount=17
  APPEND_NODE(source,seed,s)
  seed.amount=19
  APPEND_NODE(source,seed,s)
  seed.amount=88
  APPEND_NODE(replacement,seed,s)
  WRITE(source[first_bound()..0])
  IF (source.total<>9) OR (PATH_LEN(source)<>1) THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 19 17 3')
        self.assertEqual(result['programs']['CHILD']['values']['SOURCE'],
                         {'data':{'TOTAL':9},'nodes':[{'AMOUNT':88}]})

    def test_scalar_path_selector_uses_original_descriptor_after_pausing_replacement(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
VAR source,replacement:route_t seed:node_t s:INTEGER
ROUTINE replace_source:INTEGER
BEGIN
  COPY_PATH(replacement,0,0,source,s)
  PAUSE
  RETURN 1
END replace_source
BEGIN
  seed.amount=17
  APPEND_NODE(source,seed,s)
  seed.amount=88
  APPEND_NODE(replacement,seed,s)
  WRITE(source[replace_source()].amount)
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation','task-wait'])
        self.assertEqual(result['status'],'paused',result['error'])
        self.assertEqual(result['text_output'],' 17')
        self.assertEqual(result['programs']['CHILD']['values']['SOURCE']['nodes'],[{'AMOUNT':88}])

    def test_path_bank_argument_and_flat_subscripts_follow_their_receiver_capture_order(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR routes:ARRAY[2] OF route_t replacement:route_t seed:row_t s,old_value,new_value,chained_value,unused:INTEGER
ROUTINE swap(cell:INTEGER):INTEGER
BEGIN
  COPY_PATH(replacement,0,0,routes[cell],s)
  PAUSE
  RETURN 1
END swap
ROUTINE capture_path(path_cell:route_t):INTEGER
BEGIN
  RETURN path_cell[swap(1)].amount
END capture_path
BEGIN
  seed.amount=17
  APPEND_NODE(routes[1],seed,s)
  seed.amount=23
  APPEND_NODE(routes[2],seed,s)
  seed.amount=88
  APPEND_NODE(replacement,seed,s)
  old_value=capture_path(routes[1])
  new_value=routes[2,swap(2)].amount
  replacement[1].amount=99
  chained_value=routes[1][swap(1)].amount
  IF (old_value=17) AND (new_value=88) AND (chained_value=99) THEN WRITE(old_value,new_value,chained_value) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 17 88 99')

    def test_borrowed_and_assigned_path_records_keep_their_descriptor_through_two_replacements(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR source,replacement:route_t seed:row_t s,result,observed,unused:INTEGER
ROUTINE bump(before,after:row_t):INTEGER FROM LIB
ROUTINE swap:INTEGER
BEGIN
  COPY_PATH(replacement,0,0,source,s)
  PAUSE
  RETURN 1
END swap
ROUTINE assign_old(held:row_t)
BEGIN
  source[swap()].amount=held.amount+5
  observed=held.amount
END assign_old
BEGIN
  seed.amount=17
  APPEND_NODE(source,seed,s)
  seed.amount=88
  APPEND_NODE(replacement,seed,s)
  result=bump(source[1],source[swap()])
  assign_old(source[1])
  IF (result=18) AND (observed=93) AND (source[1].amount=88) THEN WRITE(result,observed) ELSE WRITE(unused) ENDIF
END CHILD
"""
        library="""PROGRAM LIB
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
ROUTINE bump(before,after:row_t):INTEGER
BEGIN
  after.amount=after.amount+1
  RETURN before.amount
END bump
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 18 93')

    def test_retired_path_selection_checks_original_bounds_and_for_counter_ownership(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        cases = (
            (2, 'WRITE(source[swap()].amount) PAUSE', 'PATH node index out of range'),
            (1, 'FOR source[swap()].amount=lower_bound() TO 2 DO ENDFOR', 'current owned root'),
        )
        for selected,body,error in cases:
            with self.subTest(selected=selected):
                child=f"""PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR source,replacement:route_t seed:row_t s,reached:INTEGER
ROUTINE swap:INTEGER
BEGIN
  COPY_PATH(replacement,0,0,source,s)
  PAUSE
  RETURN {selected}
END swap
ROUTINE lower_bound:INTEGER
BEGIN
  reached=1
  PAUSE
  RETURN 1
END lower_bound
BEGIN
  reached=0
  seed.amount=17
  APPEND_NODE(source,seed,s)
  seed.amount=88
  APPEND_NODE(replacement,seed,s)
  APPEND_NODE(replacement,seed,s)
  {body}
END CHILD
"""
                report,result=self.prepare([('MAIN',main),('CHILD',child)])
                self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
                self.assertEqual(result['status'],'failed')
                self.assertIn(error,result['error']['message'])
                self.assertEqual(result['programs']['CHILD']['values']['REACHED'],0)

    def test_ordinary_path_field_read_keeps_record_during_a_later_pausing_array_index(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE row_t=STRUCTURE samples:ARRAY[2] OF INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR source:route_t s,observed,unused:INTEGER
ROUTINE choose_sample:INTEGER
BEGIN
  PAUSE
  DELETE_NODE(source,1,s)
  RETURN 2
END choose_sample
BEGIN
  APPEND_NODE(source,s)
  APPEND_NODE(source,s)
  source[1].samples[2]=17
  source[2].samples[2]=88
  observed=source[1].samples[choose_sample()]
  IF (observed=17) AND (source[1].samples[2]=88) THEN WRITE(observed) ELSE WRITE(unused) ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 17')

    def test_copy_path_accepts_pausing_pinned_path_result(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR target:route_t s,unused:INTEGER
ROUTINE make_route:route_t FROM LIB
ROUTINE first_bound:INTEGER
BEGIN
  PAUSE
  RETURN 2
END first_bound
BEGIN
  COPY_PATH(make_route(),first_bound(),1,target,s)
  IF (s=0) AND (PATH_LEN(target)=2) AND (target.total=7) AND (target[1].amount=19) THEN
    WRITE(target[2].amount)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
ROUTINE make_route:route_t
VAR route:route_t seed:node_t s:INTEGER
BEGIN
  route.total=7
  seed.amount=17
  APPEND_NODE(route,seed,s)
  PAUSE
  seed.amount=19
  APPEND_NODE(route,seed,s)
  RETURN route
END make_route
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*2)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 17')
        self.assertEqual(result['programs']['CHILD']['values']['TARGET'],
                         {'data':{'TOTAL':7},'nodes':[{'AMOUNT':19},{'AMOUNT':17}]})

    def test_returned_path_bank_flows_through_call_assignment_and_pausing_selection(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR target:ARRAY[2] OF route_t picked,unused:INTEGER valid:BOOLEAN
ROUTINE make_bank:ARRAY OF route_t
VAR local_bank:ARRAY[2] OF route_t seed:node_t s:INTEGER
BEGIN
  seed.amount=23
  local_bank[1].total=7
  local_bank[2].total=9
  APPEND_NODE(local_bank[2],seed,s)
  PAUSE
  RETURN local_bank
END make_bank
ROUTINE forward(bank:ARRAY OF route_t):ARRAY OF route_t
BEGIN
  RETURN bank
END forward
ROUTINE choose_cell:INTEGER
BEGIN
  PAUSE
  RETURN 2
END choose_cell
BEGIN
  target=forward(make_bank())
  picked=make_bank()[choose_cell(),1].amount
  valid=(ARRAY_LEN(forward(target))=2) AND (PATH_LEN(forward(target)[2])=1)
  IF valid AND (target[2].total=9) AND (picked=23) THEN
    WRITE(picked)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['TARGET'],[{'data':{'TOTAL':7},'nodes':[]},
                                          {'data':{'TOTAL':9},'nodes':[{'AMOUNT':23}]}])
        self.assertEqual(values['PICKED'],23)

    def test_path_return_assignment_preserves_partial_record_for_binary_read(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR target:route_t stream:FILE s,unused:INTEGER
ROUTINE make_route:route_t
VAR route:route_t status:INTEGER
BEGIN
  route.total=7
  APPEND_NODE(route,status)
  PAUSE
  RETURN route
END make_route
BEGIN
  target=make_route()
  OPEN FILE stream('RWB','out')
  WRITE stream(31)
  SET_FILE_POS(stream,0,s)
  READ stream(target[1])
  CLOSE FILE stream
  IF (PATH_LEN(target)=1) AND (target.total=7) AND (target[1].amount=31) THEN
    WRITE(target[1].amount)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['TARGET'],
                         {'data':{'TOTAL':7},'nodes':[{'AMOUNT':31}]})
        self.assertEqual(result['context']['files'],{'out':{'hex':'1f000000'}})

    def test_write_path_result_range_and_bank_keep_detached_values_across_pauses(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR visits,unused:INTEGER
ROUTINE make_route:route_t
VAR route:route_t seed:node_t s:INTEGER
BEGIN
  route.total=3
  seed.amount=17
  APPEND_NODE(route,seed,s)
  seed.amount=19
  APPEND_NODE(route,seed,s)
  PAUSE
  RETURN route
END make_route
ROUTINE first_bound:INTEGER
BEGIN
  visits=visits+1
  PAUSE
  RETURN 2
END first_bound
ROUTINE make_bank:ARRAY OF route_t
VAR bank:ARRAY[2] OF route_t s:INTEGER
BEGIN
  bank[1].total=8
  bank[2].total=9
  APPEND_NODE(bank[2],s)
  bank[2,1].amount=42
  PAUSE
  RETURN bank
END make_bank
BEGIN
  visits=0
  WRITE(make_route()[first_bound()..0],'|',make_bank())
  IF visits<>1 THEN
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['text_output'],' 19 17 3| 8 9 42')
        self.assertEqual(result['programs']['CHILD']['values']['VISITS'],1)

    def test_pinned_queue_result_releases_buffer_and_keeps_entry_sequence(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR target:QUEUE_TYPE old_buf,new_buf:ARRAY[3] OF INTEGER
    entry,copied,next_id,s,unused:INTEGER valid:BOOLEAN
ROUTINE make_queue:QUEUE_TYPE FROM LIB
BEGIN
  INIT_QUEUE(target)
  APPEND_QUEUE(7,target,old_buf,entry,s)
  target=make_queue()
  GET_QUEUE(target,new_buf,copied,entry,s)
  valid=(copied=17) AND (entry=1) AND (s=0)
  APPEND_QUEUE(29,target,new_buf,next_id,s)
  IF valid AND (next_id=3) AND (old_buf[1]=7) AND (new_buf[1]=19) THEN
    WRITE(copied)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        library="""PROGRAM LIB
ROUTINE make_queue:QUEUE_TYPE
VAR local_queue:QUEUE_TYPE backing:ARRAY[2] OF INTEGER entry,s:INTEGER
BEGIN
  INIT_QUEUE(local_queue)
  APPEND_QUEUE(17,local_queue,backing,entry,s)
  PAUSE
  APPEND_QUEUE(19,local_queue,backing,entry,s)
  RETURN local_queue
END make_queue
BEGIN
END LIB
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child),('LIB',library)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertEqual(values['TARGET']['entries'],[[2,19],[3,29]])
        self.assertEqual((values['OLD_BUF'],values['NEW_BUF']),([7,0,0],[19,29,0]))
        self.assertEqual(result['text_output'],' 17')

    def test_returned_queue_bank_flows_through_value_call_row_assignment_and_query(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR target:ARRAY[2,2] OF QUEUE_TYPE backing:ARRAY[3] OF INTEGER
    entry,item,s,unused:INTEGER valid:BOOLEAN
ROUTINE make_bank:ARRAY OF QUEUE_TYPE
VAR bank:ARRAY[2] OF QUEUE_TYPE scratch:ARRAY[2] OF INTEGER entry,s:INTEGER
BEGIN
  INIT_QUEUE(bank[1])
  APPEND_QUEUE(23,bank[1],scratch,entry,s)
  PAUSE
  RETURN bank
END make_bank
ROUTINE forward(bank:ARRAY OF QUEUE_TYPE):ARRAY OF QUEUE_TYPE
BEGIN
  RETURN bank
END forward
ROUTINE pick:INTEGER
BEGIN
  PAUSE
  RETURN 2
END pick
BEGIN
  target[pick()]=forward(make_bank())
  valid=UNINIT(make_bank()[pick()])
  valid=valid AND (ARRAY_LEN(forward(target[2]))=2) AND UNINIT(target[2,2])
  GET_QUEUE(target[2,1],backing,item,entry,s)
  IF valid AND (item=23) AND (entry=1) AND (s=0) THEN
    WRITE(item)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*4)
        self.assertEqual(result['status'],'completed',result['error'])
        values=result['programs']['CHILD']['values']
        self.assertTrue(values['VALID'])
        self.assertEqual(values['TARGET'][1][0],{'initialized':True,'entries':[]})
        self.assertFalse(values['TARGET'][1][1]['initialized'])
        self.assertEqual(result['text_output'],' 23')

    def test_write_keeps_bounded_selections_of_returned_collection_banks(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        template = """PROGRAM CHILD
{types}
VAR stream:FILE supplied,choice,seed_value,visits,status,first,second,tail,unused:INTEGER
ROUTINE make_bank:ARRAY[*,*] OF {storage}
VAR bank:ARRAY[2,2] OF {storage} left_buf,right_buf:ARRAY[3] OF INTEGER entry,local_status:INTEGER
BEGIN
  {prepare}
  visits=visits+1
  PAUSE
  RETURN bank
END make_bank
ROUTINE row_number:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  seed_value=88
  visits=visits+1
  PAUSE
  RETURN saved
END row_number
ROUTINE column_number:INTEGER BEGIN
  visits=visits+1
  PAUSE
  RETURN 1
END column_number
ROUTINE format_width:INTEGER BEGIN
  choice=99
  seed_value=99
  visits=visits+1
  PAUSE
  RETURN {width}
END format_width
BEGIN
  choice=(supplied AND 1)+{offset}
  visits=0
  seed_value=42
  {body}
  IF visits<>{pauses} THEN WRITE(unused) ENDIF
END CHILD"""
        queue_prepare = """INIT_QUEUE(bank[1,1])
  INIT_QUEUE(bank[1,2])
  INIT_QUEUE(bank[2,1])
  INIT_QUEUE(bank[2,2])
  APPEND_QUEUE(7,bank[1,1],left_buf,entry,local_status)
  APPEND_QUEUE(8,bank[2,1],right_buf,entry,local_status)
  APPEND_QUEUE(9,bank[2,1],right_buf,entry,local_status)"""
        queue_body = """OPEN FILE stream('RWB','out')
  WRITE stream(make_bank()[{index}]::format_width(),23)
  IF GET_FILE_POS(stream)=8 THEN
    SET_FILE_POS(stream,0,status)
    READ stream(first,tail)
    IF (first<>7) OR (tail<>23) THEN WRITE(unused) ENDIF
  ELSE
    SET_FILE_POS(stream,0,status)
    READ stream(first,second,tail)
    IF (first<>8) OR (second<>9) OR (tail<>23) THEN WRITE(unused) ENDIF
  ENDIF
  IF BYTES_LEFT(stream)<>0 THEN WRITE(unused) ENDIF
  CLOSE FILE stream"""
        path_prepare = """bank[1,1].total=70
  bank[1,2].total=71
  bank[2,1].total=80
  bank[2,2].total=81
  APPEND_NODE(bank[2,2],local_status)
  bank[2,2,1].amount=seed_value"""
        path_body = "WRITE(make_bank()[row_number()]::format_width(),'|',seed_value)"

        def run(shape, supplied, *, offset=1):
            path = shape == 'path-row'
            pauses = {'queue-row': 2, 'queue-cell': 4, 'path-row': 3}[shape]
            handoffs = "\n  ".join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            types = ("TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE\n"
                     "     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE\n"
                     "     route_t=PATH NODEDATA=node_t PATHHEADER=header_t") if path else ''
            storage = 'route_t' if path else 'QUEUE_TYPE'
            body = path_body if path else queue_body.format(index='choice' if shape == 'queue-row'
                                                             else 'row_number(),column_number()')
            child = template.format(types=types, storage=storage, body=body, pauses=pauses, offset=offset,
                                    width=3 if path else 4, prepare=path_prepare if path else queue_prepare)
            values = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            return self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', child)],
                                variables=values, files={})

        for shape in ('queue-row', 'queue-cell', 'path-row'):
            for supplied in (0, 1):
                with self.subTest(shape=shape, supplied=supplied):
                    report, result = run(shape, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['CHOICE'], values['SEED_VALUE']), (99, 99))
                    if shape == 'path-row':
                        emitted, after = (part.split() for part in result['text_output'].split('|'))
                        self.assertEqual(emitted, ['70', '71'] if supplied == 0 else ['80', '81', '42'])
                        self.assertEqual(after, ['99'])
                    else:
                        expected = (7, 23) if supplied == 0 else (8, 9, 23)
                        self.assertEqual(result['context']['files']['out']['hex'],
                                         ''.join(value.to_bytes(4, 'little').hex() for value in expected))
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * values['VISITS'])

        for supplied, expected_status in ((0, 'completed'), (1, 'failed')):
            report, result = run('queue-cell', supplied, offset=2)
            self.assertIn('file-transport', {row['code'] for row in report['unresolved']})
            self.assertEqual(result['status'], expected_status, result['error'])
            if expected_status == 'failed':
                self.assertIn('Array index 3', result['error']['message'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['STREAM']['position'], values['VISITS']), (0, 3))
            else:
                self.assertEqual(result['context']['files']['out']['hex'], '080000000900000017000000')

    def test_set_var_keeps_bounded_selections_of_returned_collection_banks(self):
        types = ("TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE\n"
                 "     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE\n"
                 "     route_t=PATH NODEDATA=node_t PATHHEADER=header_t")
        main = """PROGRAM MAIN
{types}
VAR received:{storage} status:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{types}
VAR bank:ARRAY[2] OF {storage} supplied,choice,entry,s,unused:INTEGER
    b1,b2:ARRAY[2] OF INTEGER codes:ARRAY[2] OF INTEGER
ROUTINE make_bank:ARRAY OF {storage} BEGIN
  PAUSE
  RETURN bank
END make_bank
ROUTINE slot_for:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  {change_bank}
  PAUSE
  RETURN saved
END slot_for
ROUTINE status_slot:INTEGER BEGIN
  PAUSE
  RETURN 2
END status_slot
BEGIN
  {prepare}
  choice=(supplied AND 1)+{offset}
  codes[2]=91
  SET_VAR(entry,'MAIN','received',make_bank()[{selector}],codes[status_slot()])
  IF codes[2]<>0 THEN WRITE(unused) ENDIF
END CHILD"""
        queue_setup = """INIT_QUEUE(bank[1])
  INIT_QUEUE(bank[2])
  APPEND_QUEUE(7,bank[1],b1,entry,s)
  APPEND_QUEUE(8,bank[2],b2,entry,s)"""
        path_setup = """bank[1].total=70
  bank[2].total=80
  APPEND_NODE(bank[2],s)
  bank[2,1].amount=42"""

        def run(storage, selector, supplied, *, offset=1):
            path = storage == 'route_t'
            pauses = 2 if selector == 'choice' else 3
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            declarations = types if path else ''
            prepare = path_setup if path else queue_setup
            change_bank = 'bank[2].total=99' if path else 'APPEND_QUEUE(99,bank[2],b2,entry,s)'
            programs = [
                ('MAIN', main.format(types=declarations, storage=storage, handoffs=handoffs)),
                ('CHILD', child.format(types=declarations, storage=storage, prepare=prepare,
                                       offset=offset, selector=selector, change_bank=change_bank)),
            ]
            report, result = self.prepare(programs, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
            ])
            return report, result, pauses

        for storage, selector in (('QUEUE_TYPE', 'choice'), ('QUEUE_TYPE', 'slot_for()'), ('route_t', 'slot_for()')):
            for supplied in (0, 1):
                with self.subTest(storage=storage, selector=selector, supplied=supplied):
                    report, result, pauses = run(storage, selector, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    received = result['programs']['MAIN']['values']['RECEIVED']
                    values = result['programs']['CHILD']['values']
                    self.assertEqual(values['CODES'][1], 0)
                    if storage == 'QUEUE_TYPE':
                        self.assertEqual(received['entries'], [[1, 7 + supplied]])
                        if selector == 'slot_for()':
                            self.assertEqual(values['BANK'][1]['entries'], [[1, 8], [2, 99]])
                    else:
                        self.assertEqual(received['data']['TOTAL'], 70 + 10 * supplied)
                        self.assertEqual(received['nodes'], [{'AMOUNT': 42}] if supplied else [])
                        self.assertEqual(values['BANK'][1]['data']['TOTAL'], 99)
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        report, result, _ = run('QUEUE_TYPE', 'slot_for()', 1, offset=2)
        self.assertEqual(result['status'], 'failed', result['error'])
        self.assertIn('Array index 3', result['error']['message'])
        self.assertEqual(result['programs']['CHILD']['values']['CODES'][1], 91)
        self.assertTrue(report['unresolved'])

    def test_named_transfers_keep_bounded_references_to_live_collection_banks(self):
        path_types = ("TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE\n"
                      "     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE\n"
                      "     route_t=PATH NODEDATA=node_t PATHHEADER=header_t")
        builders = {
            'path': """ROUTINE build(payload:INTEGER):route_t
VAR item:route_t seed:node_t status:INTEGER BEGIN
  item.total=payload*10
  seed.amount=payload
  APPEND_NODE(item,seed,status)
  RETURN item
END build""",
            'queue': """ROUTINE build(payload:INTEGER):QUEUE_TYPE
VAR item:QUEUE_TYPE backing:ARRAY[2] OF INTEGER number,status:INTEGER BEGIN
  INIT_QUEUE(item)
  APPEND_QUEUE(payload,item,backing,number,status)
  RETURN item
END build""",
        }
        main = """PROGRAM MAIN
{types}
VAR exchanged:{shape} status:INTEGER
{builder}
BEGIN
  {seed}
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{types}
VAR bank:ARRAY[2,2] OF {storage} scratch:ARRAY[2] OF INTEGER codes:ARRAY[2] OF INTEGER
    supplied,choice,visits,entry,status,number,unused:INTEGER
{builder}
ROUTINE pick_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  visits=visits+1
  PAUSE
  RETURN saved
END pick_bank
ROUTINE pick_status:INTEGER VAR saved:INTEGER BEGIN
  saved={status_limit}-(supplied AND 1)
  choice=99
  {mutate}
  visits=visits+1
  PAUSE
  RETURN saved
END pick_status
BEGIN
  bank[1,1]=build(11) bank[1,2]=build(12)
  bank[2,1]=build(21) bank[2,2]=build(22)
  choice=(supplied AND 1)+{offset}
  visits=0 entry=71 codes[1]=91 codes[2]=92
  {service}(entry,'MAIN','exchanged',bank[{selector}],codes[pick_status()])
  IF (visits<>{pauses}) OR (entry<>1) THEN WRITE(unused) ENDIF
  IF (codes[1]<>91) AND (codes[1]<>0) THEN WRITE(unused) ENDIF
  IF (codes[2]<>92) AND (codes[2]<>0) THEN WRITE(unused) ENDIF
END CHILD"""

        def run(kind, service, prefix, supplied, *, bad=None):
            path = kind == 'path'
            storage = 'route_t' if path else 'QUEUE_TYPE'
            fields = dict(types=path_types if path else '', builder=builders[kind])
            pauses = 1 if prefix or bad == 'source' else 2
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            seed = 'exchanged[1]=build(71) exchanged[2]=build(72)' if prefix else 'exchanged=build(71)'
            shape = f'ARRAY[2] OF {storage}' if prefix else storage
            mutate = ('bank[2,1].total=990 bank[2,1,1].amount=99' if path
                      else 'APPEND_QUEUE(99,bank[2,1],scratch,number,status)')
            programs = [
                ('MAIN', main.format(shape=shape, seed=seed, handoffs=handoffs, **fields)),
                ('CHILD', child.format(storage=storage, service=service, mutate=mutate, pauses=pauses,
                                       selector='choice' if prefix else 'pick_bank(),1',
                                       offset=2 if bad == 'source' else 1,
                                       status_limit=3 if bad == 'status' else 2, **fields)),
            ]
            report, result = self.prepare(programs, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
            ])
            owner = result['programs']['MAIN']['values']
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            expected_bank = [[[11], [12]], [[21], [22]]]
            snapshot = [item.copy() for item in expected_bank[supplied]]
            exchanged, codes = [[71], [72]] if prefix else [[71]], [91, 92]
            if bad != 'source':
                expected_bank[1][0] = [99] if path else [21, 99]
            if bad:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                self.assertEqual(values['ENTRY'], 71)
            else:
                self.assertEqual(result['status'], 'completed', result['error'])
                self.assertEqual(values['ENTRY'], 1)
                codes[1 - supplied] = 0
                if service == 'SET_VAR':
                    exchanged = snapshot if prefix else snapshot[:1]
                else:
                    expected_bank[supplied][:len(exchanged)] = exchanged
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

            def contents(item):
                if path:
                    payloads = [node['AMOUNT'] for node in item['nodes']]
                    self.assertEqual(item['data']['TOTAL'], payloads[0] * 10)
                    return payloads
                self.assertTrue(item['initialized'])
                self.assertEqual([entry[0] for entry in item['entries']], list(range(1, len(item['entries']) + 1)))
                return [entry[1] for entry in item['entries']]

            self.assertEqual(values['CODES'], codes)
            actual_exchange = owner['EXCHANGED'] if prefix else [owner['EXCHANGED']]
            self.assertEqual([contents(item) for item in actual_exchange], exchanged)
            self.assertEqual([[contents(item) for item in row] for row in values['BANK']], expected_bank)

        for kind, service, prefix, supplied in product(builders, ('GET_VAR', 'SET_VAR'), (False, True), (0, 1)):
            with self.subTest(kind=kind, service=service, prefix=prefix, supplied=supplied):
                run(kind, service, prefix, supplied)
        with self.subTest(reference='out-of-range source'):
            run('path', 'SET_VAR', False, 1, bad='source')
        with self.subTest(reference='out-of-range status'):
            run('queue', 'GET_VAR', True, 0, bad='status')

    def test_live_collection_queries_resume_bounded_selectors(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t
VAR routes:ARRAY[2] OF route_t empty_route:route_t queues:ARRAY[2] OF QUEUE_TYPE
    grid:ARRAY[2,3,4] OF INTEGER
    supplied,choice,axis_slot,answer,visits,cycle,status,after_query,unused:INTEGER
    alternate,was_uninit:BOOLEAN
ROUTINE pick_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  APPEND_NODE(routes[2],status)
  INIT_QUEUE(queues[2])
  visits=visits+1
  IF alternate THEN PAUSE RETURN saved ENDIF
  PAUSE
  RETURN saved
END pick_bank
ROUTINE later:INTEGER BEGIN
  COPY_PATH(empty_route,0,0,routes[1],status)
  COPY_PATH(empty_route,0,0,routes[2],status)
  INIT_QUEUE(queues[1])
  INIT_QUEUE(queues[2])
  visits=visits+1
  PAUSE
  RETURN 10
END later
ROUTINE axis_for:INTEGER VAR saved:INTEGER BEGIN
  saved=axis_slot
  axis_slot=99
  choice=99
  visits=visits+1
  PAUSE
  RETURN saved
END axis_for
BEGIN
  APPEND_NODE(routes[1],status)
  APPEND_NODE(routes[2],status) APPEND_NODE(routes[2],status)
  choice=(supplied AND 1)+{offset}
  axis_slot=2-(supplied AND 1)
  answer=91 visits=0
  FOR cycle=1 TO 1 DO
    {operation}
  ENDFOR
  IF (visits={pauses}) AND ((answer={first}) OR (answer={second})) THEN
    WRITE(after_query)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD"""
        cases = {
            'path-length': ('answer=PATH_LEN(routes[pick_bank()])+later()', (11, 13)),
            'node-size': ('answer=NODE_SIZE(routes[pick_bank()])+later()', (14, 14)),
            'node-size-direct': ('answer=NODE_SIZE(routes[choice])+later()', (14, 14)),
            'queue-uninit': ('was_uninit=UNINIT(queues[pick_bank()]) answer=later()\n'
                             '    IF was_uninit THEN answer=answer+1 ENDIF', (11, 10)),
            'array-length': ('answer=ARRAY_LEN(grid[pick_bank()],axis_for())', (4, 3)),
        }

        def run(case, supplied, *, invalid=False):
            operation, expected = cases[case]
            direct = case == 'node-size-direct'
            pauses = 1 if direct or invalid else 2
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            source = child.format(offset=2 if invalid else 1, operation=operation, pauses=pauses,
                                  first=expected[0], second=expected[1])
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)),
                dict(program='CHILD', path='AFTER_QUERY', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            if invalid:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                self.assertEqual(values['ANSWER'], 91)
                self.assertEqual(len(values['ROUTES'][1]['nodes']), 3)
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            if case == 'queue-uninit':
                self.assertEqual(values['WAS_UNINIT'], not supplied)
                self.assertTrue(all(queue['initialized'] for queue in values['QUEUES']))
            inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                      ('variable', 'CHILD', 'AFTER_QUERY', 'conditional')]
            if not direct:
                inputs.append(('variable', 'CHILD', 'ALTERNATE', 'conditional'))
            self.assert_inputs(report, inputs)
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('path-length', 'queue-uninit', 'array-length'):
            with self.subTest(case=case, reference='out of range'):
                run(case, 1, invalid=True)

    def test_collection_queries_feed_later_pausing_bank_selectors(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR routes:ARRAY[2] OF route_t empty_route,donor:route_t seed:node_t targets:ARRAY[2,2] OF route_t
    streams:ARRAY[2,2] OF FILE queues:ARRAY[2,2] OF QUEUE_TYPE scratch:ARRAY[2] OF INTEGER
    grid:ARRAY[2,3,4] OF INTEGER
    supplied,choice,axis_slot,answer,visits,status,entry,after_query,unused:INTEGER alternate:BOOLEAN
ROUTINE make_queue(payload:INTEGER):QUEUE_TYPE VAR q:QUEUE_TYPE buffer:ARRAY[2] OF INTEGER seq,code:INTEGER BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(payload,q,buffer,seq,code)
  RETURN q
END make_queue
ROUTINE pick_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  APPEND_NODE(routes[1],status)
  APPEND_NODE(routes[2],status)
  {extra_node}
  visits=visits+1
  IF alternate THEN PAUSE RETURN saved ENDIF
  PAUSE
  RETURN saved
END pick_bank
ROUTINE axis_for:INTEGER VAR saved:INTEGER BEGIN
  saved=axis_slot
  axis_slot=99
  visits=visits+1
  PAUSE
  RETURN saved
END axis_for
ROUTINE column_for:INTEGER BEGIN
  COPY_PATH(empty_route,0,0,routes[1],status)
  COPY_PATH(empty_route,0,0,routes[2],status)
  donor.total=99
  donor[1].amount=98
  axis_slot=1
  visits=visits+1
  PAUSE
  RETURN 2
END column_for
BEGIN
  choice=(supplied AND 1)+{offset}
  axis_slot=(supplied AND 1)+1
  answer=91 visits=0
  APPEND_NODE(routes[2],status)
  empty_route.total=0
  donor.total=51 seed.amount=58 APPEND_NODE(donor,seed,status)
  {operation}
  IF (visits={pauses}) AND ((answer={first}) OR (answer={second})) THEN
    WRITE(after_query)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD"""
        file_setup = "OPEN FILE streams[1,2]('RB','first')\n  OPEN FILE streams[2,2]('RB','second')\n  "
        close_files = '\n  CLOSE FILE streams[1,2]\n  CLOSE FILE streams[2,2]'
        cases = {
            'file-length': (file_setup + 'answer=BYTES_LEFT(streams[PATH_LEN(routes[pick_bank()]),column_for()])'
                            + close_files, (4, 6)),
            'file-shape': (file_setup + 'answer=BYTES_LEFT(streams[ARRAY_LEN(grid[pick_bank()],axis_for())-2,column_for()])'
                           + close_files, (4, 6)),
            'queue-shape': ('queues[1,2]=make_queue(41) queues[2,2]=make_queue(63)\n  '
                            'GET_QUEUE(queues[ARRAY_LEN(grid[pick_bank()],axis_slot)-2,column_for()],'
                            'scratch,answer,entry,status)', (41, 63)),
            'path-target': ('targets[PATH_LEN(routes[pick_bank()]),column_for()]=donor\n  '
                            'answer=PATH_LEN(targets[1,2])+PATH_LEN(targets[2,2])', (1, 1)),
        }

        def run(case, supplied, *, bad=None):
            operation, expected = cases[case]
            pauses = 1 if bad == 'inner' else 3 if case == 'file-shape' else 2
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            source = child.format(offset=2 if bad == 'inner' else 1, operation=operation, pauses=pauses,
                                  extra_node='APPEND_NODE(routes[2],status)' if bad == 'outer' else '',
                                  first=expected[0], second=expected[1])
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)],
                                          files={'first': 'ABCD', 'second': 'ABCDEF'}, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)),
                dict(program='CHILD', path='AFTER_QUERY', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            self.assertEqual(values['DONOR']['data']['TOTAL'], 51 if bad == 'inner' else 99)
            if bad:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                self.assertEqual(values['ANSWER'], 91)
                self.assertTrue(all(not path['nodes'] for row in values['TARGETS'] for path in row))
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            if case == 'queue-shape':
                self.assertEqual((values['ENTRY'], values['STATUS']), (1, 0))
                self.assertEqual(values['QUEUES'][supplied][1]['entries'], [])
                self.assertEqual(values['QUEUES'][1 - supplied][1]['entries'], [[1, expected[1 - supplied]]])
            elif case == 'path-target':
                self.assertEqual(values['TARGETS'][supplied][1], {'data': {'TOTAL': 51}, 'nodes': [{'AMOUNT': 58}]})
                self.assertEqual(values['TARGETS'][1 - supplied][1]['nodes'], [])
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'ALTERNATE', 'conditional'),
                                        ('variable', 'CHILD', 'AFTER_QUERY', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        with self.subTest(reference='invalid inner index'):
            run('file-length', 1, bad='inner')
        with self.subTest(reference='invalid outer index'):
            run('path-target', 1, bad='outer')

    def test_bounded_path_bank_field_reads_keep_evaluation_order(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)
  WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)
END MAIN"""
        child = """PROGRAM CHILD
TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=head_t
VAR bank:ARRAY[2] OF route_t replacement:route_t seed:node_t
    supplied,choice,visits,answer,status,after_select,unused:INTEGER alternate:BOOLEAN
ROUTINE choose_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  visits=visits+1
  IF alternate THEN PAUSE RETURN saved ENDIF
  PAUSE
  RETURN saved
END choose_bank
ROUTINE change_bank:INTEGER BEGIN
  COPY_PATH(replacement,0,0,bank[2],status)
  visits=visits+1
  PAUSE
  RETURN 1
END change_bank
BEGIN
  bank[1].total=11 seed.amount=11 APPEND_NODE(bank[1],seed,status)
  bank[2].total=21 seed.amount=21 APPEND_NODE(bank[2],seed,status)
  replacement.total=99 seed.amount=97 APPEND_NODE(replacement,seed,status)
  choice=(supplied AND 1)+{offset}
  visits=0 answer=91
  answer={expression}
  IF (visits=2) AND ((answer={first}) OR (answer={second})) THEN WRITE(after_select) ELSE WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'chained-node': ('bank[choose_bank()][change_bank()].amount', (11, 97)),
            'flat-node': ('bank[choose_bank(),change_bank()].amount', (11, 97)),
            'header': ('bank[choose_bank()].total+change_bank()', (12, 22)),
        }

        def run(case, supplied, *, invalid=False):
            expression, expected = cases[case]
            source = child.format(offset=2 if invalid else 1, expression=expression,
                                  first=expected[0], second=expected[1])
            report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)),
                dict(program='CHILD', path='AFTER_SELECT', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], 2)
            self.assertEqual(values['BANK'][1], {'data': {'TOTAL': 99}, 'nodes': [{'AMOUNT': 97}]})
            if invalid:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                self.assertEqual(values['ANSWER'], 91)
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'ALTERNATE', 'conditional'),
                                        ('variable', 'CHILD', 'AFTER_SELECT', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('chained-node', 'flat-node'):
            with self.subTest(case=case, invalid_bank=True):
                run(case, 1, invalid=True)

    def test_bounded_path_field_destinations_keep_write_and_call_order(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)
  {resume}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t {header_type}
VAR source,replacement:route_t bank:ARRAY[2] OF route_t seed:row_t
    supplied,choice,payload,visits,answer,status,reached,unused:INTEGER
ROUTINE choose:INTEGER VAR saved:INTEGER BEGIN
  saved=choice choice=99 payload=99
  {first_edit}
  visits=visits+1
  PAUSE
  RETURN saved
END choose
ROUTINE make_value:INTEGER VAR saved:INTEGER BEGIN
  saved=payload
  visits=visits+1
  PAUSE
  RETURN saved
END make_value
ROUTINE late:INTEGER BEGIN
  {late_edit}
  visits=visits+1
  PAUSE
  RETURN 50
END late
ROUTINE edit(cell,delta,result:INTEGER) BEGIN
  cell=cell+delta
  result=cell
END edit
ROUTINE assign_direct(first,second:INTEGER) BEGIN
  source[choose()].amount=make_value()
  answer=first+second
END assign_direct
BEGIN
  seed.amount=11 APPEND_NODE(source,seed,status) APPEND_NODE(bank[1],seed,status)
  seed.amount=22 APPEND_NODE(source,seed,status) APPEND_NODE(bank[2],seed,status)
  seed.amount=82 APPEND_NODE(replacement,seed,status)
  {headers}
  choice=(supplied AND 1)+{offset}
  payload=50 visits=0 answer=91
  {operation}
  IF (visits<>2) OR ((answer<>{first}) AND (answer<>{second})) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        cases = {
            'direct-assignment': ('assign_direct(source[1].amount,source[2].amount)', (72, 61)),
            'direct-argument': ('edit(source[choose()].amount,late(),answer)', (61, 72)),
            'direct-header-argument': ('edit(source[choose()].amount,late(),answer)', (57, 61)),
            'bank-assignment': ('bank[choose(),1].amount=make_value()\n  answer=bank[1,1].amount+bank[2,1].amount',
                                (132, 61)),
            'bank-argument': ('edit(bank[choose()][1].amount,late(),answer)', (61, 132)),
        }
        copy_source = 'COPY_PATH(replacement,0,0,source,status)'
        copy_bank = 'COPY_PATH(replacement,0,0,bank[2],status)'

        def run(case, supplied, *, invalid=False):
            operation, expected = cases[case]
            direct = case.startswith('direct-')
            header = case == 'direct-header-argument'
            offset = 2 if invalid else int(not header)
            body = child.format(
                operation=operation, offset=offset, first=expected[0], second=expected[1],
                header_type='PATHHEADER=row_t' if header else '',
                headers='source.amount=7 replacement.amount=8' if header else '',
                first_edit=copy_source if direct else copy_bank,
                late_edit=copy_source if direct else f'COPY_PATH(replacement,0,0,bank[1],status) {copy_bank}',
            )
            resumes = '' if invalid else "WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)"
            report, result = self.prepare([('MAIN', main.format(resume=resumes)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['CHOICE'], 99)
            self.assertEqual(values['PAYLOAD'], 99)
            if invalid:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('PATH node index out of range' if direct else 'Array index 3', result['error']['message'])
                self.assertEqual((values['VISITS'], values['ANSWER']), (1, 91))
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual((values['VISITS'], values['ANSWER']), (2, expected[supplied]))
            if direct:
                self.assertEqual(values['SOURCE']['nodes'], [{'AMOUNT': 82}])
                if header:
                    self.assertEqual(values['SOURCE']['data'], {'AMOUNT': 8})
            else:
                bank = [path['nodes'][0]['AMOUNT'] for path in values['BANK']]
                expected_bank = ([50, 82], [11, 50])[supplied] if case == 'bank-assignment' else [82, 82]
                self.assertEqual(bank, expected_bank)
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 2)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('direct-argument', 'bank-argument'):
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)


    def test_bounded_whole_path_arguments_keep_their_slots_during_later_pauses(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR source,replacement,last:route_t bank:ARRAY[2] OF route_t seed:row_t
    supplied,bank_index,node_index,visits,late_visits,answer,status,reached,unused:INTEGER
ROUTINE edit(slot:row_t; delta,answer:INTEGER) FROM LIB
ROUTINE choose_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index bank_index=99
  visits=visits+1
  PAUSE
  RETURN saved
END choose_bank
ROUTINE choose_node:INTEGER VAR saved:INTEGER BEGIN
  saved=node_index node_index=99
  {first_edit}
  visits=visits+1
  PAUSE
  RETURN saved
END choose_node
ROUTINE later:INTEGER BEGIN
  late_visits=late_visits+1 visits=visits+1
  {before_pause}
  PAUSE
  {after_pause}
  RETURN 5
END later
BEGIN
  source.amount=7 replacement.amount=70 last.amount=90
  seed.amount=11 APPEND_NODE(source,seed,status)
  seed.amount=22 APPEND_NODE(source,seed,status)
  seed.amount=31 APPEND_NODE(bank[1],seed,status)
  seed.amount=32 APPEND_NODE(bank[1],seed,status)
  seed.amount=41 APPEND_NODE(bank[2],seed,status)
  seed.amount=42 APPEND_NODE(bank[2],seed,status)
  seed.amount=71 APPEND_NODE(replacement,seed,status)
  seed.amount=72 APPEND_NODE(replacement,seed,status)
  seed.amount=91 APPEND_NODE(last,seed,status)
  bank_index=(supplied AND 1)+1 node_index=(supplied AND 1)+{offset}
  visits=0 late_visits=0 answer=99
  {operation}
  IF (visits<>{pauses}) OR ({bad_answer}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        library = """PROGRAM LIB
TYPE row_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
ROUTINE edit(slot:row_t; delta,answer:INTEGER) BEGIN
  slot.amount=slot.amount+delta
  answer=slot.amount
END edit
BEGIN END LIB"""
        cases = {
            'direct-archived': ('source[choose_node()]', 2, 1, (16, 27), (16, 27)),
            'direct-header': ('source[choose_node()]', 2, 0, (12, 16), (12, 16)),
            'direct-shift': ('source[choose_node()]', 2, 1, (27, 96), (27, 96)),
            'bank-node': ('bank[1,choose_node()]', 2, 1, (76, 77), (76, 77)),
            'bank-header': ('bank[1,choose_node()]', 2, 0, (75, 76), (75, 76)),
            'bank-field': ('bank[1,choose_node()]', 2, 1, (76, 77), (76, 77)),
            'bank-both': ('bank[choose_bank()][choose_node()]', 3, 1, (36, 77), (36, 37, 76, 77)),
        }

        def run(case, supplied, *, invalid=False):
            slot, total, offset, expected, possible = cases[case]
            first_edit = 'COPY_PATH(replacement,0,0,source,status)'
            before_pause = 'COPY_PATH(last,0,0,source,status)'
            after_pause = ''
            if case == 'direct-shift':
                first_edit = ''
                before_pause = 'DELETE_NODE(source,1,status)'
                after_pause = 'APPEND_NODE(source,seed,status)'
            elif case in ('bank-node', 'bank-header', 'bank-field'):
                first_edit = 'COPY_PATH(replacement,0,0,bank[1],status)'
                before_pause = 'COPY_PATH(last,0,0,bank[1],status)'
            elif case == 'bank-both':
                first_edit = 'COPY_PATH(replacement,0,0,bank[2],status)'
                before_pause = 'COPY_PATH(last,0,0,bank[1],status) COPY_PATH(last,0,0,bank[2],status)'
            operation = f'answer={slot}.amount+later()' if case == 'bank-field' else f'edit({slot},later(),answer)'
            body = child.format(
                operation=operation, offset=2 if invalid else offset, first_edit=first_edit, before_pause=before_pause,
                after_pause=after_pause, pauses=total, bad_answer=' AND '.join(f'(answer<>{v})' for v in possible),
            )
            pauses = total - int(invalid)
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body), ('LIB', library)],
                                          variables=[
                                              dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                                              dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
                                          ])
            values = result['programs']['CHILD']['values']
            self.assertEqual((values['VISITS'], values['LATE_VISITS'], values['NODE_INDEX']), (pauses, int(not invalid), 99))
            if invalid:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('PATH node index out of range', result['error']['message'])
                self.assertEqual(values['ANSWER'], 99)
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            if case == 'direct-shift':
                self.assertEqual([node['AMOUNT'] for node in values['SOURCE']['nodes']], ([27, 91], [22, 96])[supplied])
            elif case.startswith('direct-'):
                self.assertEqual(values['SOURCE'], {'data': {'AMOUNT': 90}, 'nodes': [{'AMOUNT': 91}]})
            else:
                self.assertEqual(values['BANK'][0], {'data': {'AMOUNT': 90}, 'nodes': [{'AMOUNT': 91}]})
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('direct-archived', 'bank-both'):
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)


    def test_bounded_path_value_arguments_keep_private_records_during_later_edits(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER probe:SHORT ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR source,replacement,last:route_t bank:ARRAY[2] OF route_t seed:row_t
    supplied,bank_index,node_index,visits,late_visits,answer,status,reached,unused:INTEGER
ROUTINE inspect(sample:row_t; extra,answer:INTEGER) FROM LIB
ROUTINE ref_first(live,sample:row_t; extra,answer:INTEGER) FROM LIB
ROUTINE value_first(sample,live:row_t; extra,answer:INTEGER) FROM LIB
ROUTINE choose_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index bank_index=99
  visits=visits+1
  PAUSE
  RETURN saved
END choose_bank
ROUTINE choose_node:INTEGER VAR saved:INTEGER BEGIN
  saved=node_index node_index=99
  {first_edit}
  visits=visits+1
  PAUSE
  RETURN saved
END choose_node
ROUTINE later:INTEGER BEGIN
  late_visits=late_visits+1 visits=visits+1
  {before_pause}
  PAUSE
  {after_pause}
  RETURN 5
END later
BEGIN
  source.amount=7 source.probe=32767
  replacement.amount=70 replacement.probe=3 last.amount=90 last.probe=3
  APPEND_NODE(source,status) source[1].amount=11
  seed.amount=12 seed.probe=3 APPEND_NODE(source,seed,status)
  seed.amount=31 APPEND_NODE(bank[1],seed,status)
  seed.amount=32 APPEND_NODE(bank[1],seed,status)
  seed.amount=41 APPEND_NODE(bank[2],seed,status)
  seed.amount=42 APPEND_NODE(bank[2],seed,status)
  seed.amount=71 APPEND_NODE(replacement,seed,status)
  seed.amount=72 APPEND_NODE(replacement,seed,status)
  seed.amount=91 APPEND_NODE(last,seed,status)
  bank_index=(supplied AND 1)+1 node_index=(supplied AND 1)+{offset}
  visits=0 late_visits=0 answer=99
  {operation}
  IF (visits<>{pauses}) OR ({bad_answer}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        library = """PROGRAM LIB
TYPE row_t=STRUCTURE amount:INTEGER probe:SHORT ENDSTRUCTURE
ROUTINE inspect(sample:row_t; extra,answer:INTEGER) BEGIN
  sample.amount=sample.amount+extra
  answer=sample.amount
  IF UNINIT(sample.probe) THEN answer=answer+100 ENDIF
END inspect
ROUTINE ref_first(live,sample:row_t; extra,answer:INTEGER) BEGIN
  live.amount=live.amount+extra
  sample.amount=sample.amount+1
  answer=live.amount*100+sample.amount
END ref_first
ROUTINE value_first(sample,live:row_t; extra,answer:INTEGER) BEGIN
  ref_first(live,sample,extra,answer)
END value_first
BEGIN END LIB"""
        cases = {
            'direct-node': ('inspect((source[choose_node()]),later(),answer)', 2, 1, (116, 17), (116, 17)),
            'direct-header': ('inspect((source[choose_node()]),later(),answer)', 2, 0, (112, 116), (112, 116)),
            'ref-first': ('ref_first(source[1],(source[choose_node()]),later(),answer)', 2, 1, (4612, 4613), (4612, 4613)),
            'value-first': ('value_first((source[choose_node()]),source[1],later(),answer)', 2, 1,
                            (4612, 4613), (4612, 4613)),
            'bank-value': ('inspect((bank[choose_bank(),choose_node()]),later(),answer)', 3, 1,
                           (36, 77), (36, 37, 76, 77)),
        }

        def run(case, supplied, *, invalid=False):
            operation, total, offset, expected, possible = cases[case]
            first_edit = 'COPY_PATH(replacement,0,0,source,status)'
            before_pause = ''
            after_pause = 'COPY_PATH(last,0,0,source,status)'
            if case in ('ref-first', 'value-first'):
                first_edit = ''
                before_pause = 'source[1].amount=41 source[2].amount=42 source[1].probe=3'
            elif case == 'bank-value':
                first_edit = 'COPY_PATH(replacement,0,0,bank[2],status)'
                before_pause = 'bank[1,1].amount=65 bank[2,2].amount=66'
                after_pause = 'COPY_PATH(last,0,0,bank[1],status) COPY_PATH(last,0,0,bank[2],status)'
            source = child.format(operation=operation, offset=2 if invalid else offset, first_edit=first_edit,
                                  before_pause=before_pause, after_pause=after_pause, pauses=total,
                                  bad_answer=' AND '.join(f'(answer<>{value})' for value in possible))
            pauses = total - int(invalid)
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source),
                                           ('LIB', library)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            self.assertEqual((values['VISITS'], values['LATE_VISITS'], values['NODE_INDEX']), (pauses, int(not invalid), 99))
            if invalid:
                self.assertIn('PATH node index out of range', result['error']['message'])
                self.assertEqual(values['ANSWER'], 99)
                return
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            last = {'data': {'AMOUNT': 90, 'PROBE': 3}, 'nodes': [{'AMOUNT': 91, 'PROBE': 3}]}
            if case == 'bank-value':
                self.assertEqual(values['BANK'], [last, last])
            else:
                self.assertEqual(values['SOURCE'], last)
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('direct-node', 'bank-value'):
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)


    def test_bounded_path_record_assignments_keep_the_captured_source(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER probe:SHORT ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR source,destination,replacement:route_t bank:ARRAY[2] OF route_t seed:row_t
    supplied,bank_index,source_index,dest_index,visits,dest_visits,answer,status,reached,unused:INTEGER
    alternate:BOOLEAN
ROUTINE choose_source:INTEGER VAR saved:INTEGER BEGIN
  saved=source_index source_index=99
  COPY_PATH(replacement,0,0,source,status)
  visits=visits+1
  PAUSE
  RETURN saved
END choose_source
ROUTINE make_record:row_t VAR saved:row_t BEGIN
  visits=visits+1
  IF alternate THEN
    saved.amount=33 saved.probe=3
    PAUSE
    RETURN saved
  ENDIF
  saved.amount=21
  PAUSE
  RETURN saved
END make_record
ROUTINE choose_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index bank_index=99
  visits=visits+1
  PAUSE
  RETURN saved
END choose_bank
ROUTINE choose_dest:INTEGER VAR saved:INTEGER BEGIN
  saved=dest_index dest_index=99
  source[1].amount=81 source[2].amount=82
  {replace_target}
  visits=visits+1 dest_visits=dest_visits+1
  PAUSE
  RETURN saved
END choose_dest
ROUTINE assign_direct(first,second:row_t) BEGIN
  destination[choose_dest()]={rhs}
  answer=first.amount*100+second.amount
  IF UNINIT(first.probe) OR UNINIT(second.probe) THEN answer=answer+10000 ENDIF
END assign_direct
BEGIN
  source.amount=7 source.probe=32767 destination.amount=41 destination.probe=3
  replacement.amount=90 replacement.probe=3
  APPEND_NODE(source,status) source[1].amount=11
  seed.amount=12 seed.probe=3 APPEND_NODE(source,seed,status)
  seed.amount=51 APPEND_NODE(destination,seed,status)
  seed.amount=52 APPEND_NODE(destination,seed,status)
  seed.amount=61 APPEND_NODE(bank[1],seed,status)
  seed.amount=62 APPEND_NODE(bank[1],seed,status)
  seed.amount=71 APPEND_NODE(bank[2],seed,status)
  seed.amount=72 APPEND_NODE(bank[2],seed,status)
  seed.amount=91 APPEND_NODE(replacement,seed,status)
  seed.amount=92 APPEND_NODE(replacement,seed,status)
  bank_index=(supplied AND 1)+1
  source_index=(supplied AND 1)+{source_offset}
  dest_index=(supplied AND 1)+{dest_offset}
  visits=0 dest_visits=0 answer=99
  {operation}
  IF (visits<>{total}) OR ({bad_answer}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        cases = {
            'direct-node': (2, 1, (11152, 5112), (11152, 1252, 15111, 5112)),
            'direct-header': (2, 0, (10751, 14111), (10751, 11151, 14107, 14111)),
            'bank-record': (3, 1, (10256, 226), (10256, 257, 10255, 256, 10226, 227, 10225, 226)),
            'returned-record': (2, 1, (12152, 5133), (12152, 3352, 15121, 5133)),
        }

        def run(case, supplied, *, invalid=None):
            total, offset, expected, possible = cases[case]
            rhs = 'make_record()' if case == 'returned-record' else 'source[choose_source()]'
            replace_target = 'COPY_PATH(replacement,0,0,destination,status)'
            if case == 'bank-record':
                replace_target = 'COPY_PATH(replacement,0,0,bank[2],status)'
                operation = (f'bank[choose_bank(),choose_dest()]={rhs}\n'
                             '  answer=bank[1,1].amount+bank[1,2].amount+bank[2,1].amount+bank[2,2].amount\n'
                             '  IF UNINIT(bank[1,1].probe) OR UNINIT(bank[1,2].probe) OR UNINIT(bank[2,1].probe) OR UNINIT(bank[2,2].probe) THEN\n'
                             '    answer=answer+10000\n  ENDIF')
            else:
                first, second = (0, 1) if case == 'direct-header' else (1, 2)
                operation = f'assign_direct(destination[{first}],destination[{second}])'
            source = child.format(rhs=rhs, operation=operation, replace_target=replace_target, total=total,
                                  source_offset=2 if invalid == 'source' else offset,
                                  dest_offset=2 if invalid == 'destination' else offset,
                                  bad_answer=' AND '.join(f'(answer<>{value})' for value in possible))
            pauses = 1 if invalid == 'source' else total
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            variables = [
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ]
            inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional'), ('variable', 'CHILD', 'REACHED', 'conditional')]
            if case == 'returned-record':
                variables.append(dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)))
                inputs.append(('variable', 'CHILD', 'ALTERNATE', 'conditional'))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)], variables=variables)
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual((values['VISITS'], values['DEST_VISITS']), (pauses, int(invalid != 'source')))
            if invalid:
                self.assertIn('PATH node index out of range', result['error']['message'])
                self.assertEqual(values['ANSWER'], 99)
                return
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            if case == 'bank-record':
                self.assertEqual([[node['AMOUNT'] for node in path['nodes']] for path in values['BANK']],
                                 ([[11, 62], [91, 92]], [[61, 62], [91, 12]])[supplied])
            else:
                self.assertEqual(values['DESTINATION'], {'data': {'AMOUNT': 90, 'PROBE': 3},
                                                         'nodes': [{'AMOUNT': 91, 'PROBE': 3}, {'AMOUNT': 92, 'PROBE': 3}]})
            self.assert_inputs(report, inputs)
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case, invalid in (('direct-node', 'source'), ('bank-record', 'destination')):
            with self.subTest(case=case, invalid=invalid):
                run(case, 1, invalid=invalid)


    def test_returned_path_records_feed_assignments_and_mixed_value_calls(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER probe:SHORT ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR source,destination:route_t bank:ARRAY[2] OF route_t seed,snapshot:row_t
    supplied,bank_index,node_index,dest_index,visits,later_visits,answer,status,reached,unused:INTEGER
    alternate:BOOLEAN
ROUTINE make_route:route_t BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN source ENDIF
  PAUSE
  RETURN source
END make_route
ROUTINE make_bank:ARRAY OF route_t BEGIN
  visits=visits+1
  PAUSE
  RETURN bank
END make_bank
ROUTINE choose_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index bank_index=99
  visits=visits+1
  PAUSE
  RETURN saved
END choose_bank
ROUTINE choose_node:INTEGER VAR saved:INTEGER BEGIN
  saved=node_index node_index=99
  source[1].amount=91 source[1].probe=3 source[2].amount=92
  bank[1].amount=97 bank[2,1].amount=98
  visits=visits+1
  PAUSE
  RETURN saved
END choose_node
ROUTINE later:INTEGER BEGIN
  source[1].amount=81 bank[2,2].amount=82
  later_visits=later_visits+1 visits=visits+1
  PAUSE
  RETURN 5
END later
ROUTINE choose_dest:INTEGER VAR saved:INTEGER extra:INTEGER BEGIN
  saved=dest_index dest_index=99
  extra=later()
  destination[1].amount=75 destination[2].amount=76
  RETURN saved
END choose_dest
ROUTINE ref_first(live,copy:row_t; delta,answer:INTEGER) BEGIN
  live.amount=live.amount+delta
  copy.amount=copy.amount+1
  answer=live.amount*100+copy.amount
  IF UNINIT(copy.probe) THEN answer=answer+10000 ENDIF
END ref_first
ROUTINE value_first(copy,live:row_t; delta,answer:INTEGER) BEGIN
  ref_first(live,copy,delta,answer)
END value_first
BEGIN
  APPEND_NODE(source,status) source[1].amount=11
  seed.amount=12 seed.probe=3 APPEND_NODE(source,seed,status)
  source.amount=7 source.probe=3
  seed.amount=51 APPEND_NODE(destination,seed,status)
  seed.amount=52 APPEND_NODE(destination,seed,status)
  bank[1].amount=17 bank[1].probe=32767
  bank[2].amount=18 bank[2].probe=3
  seed.amount=31 APPEND_NODE(bank[1],seed,status)
  seed.amount=32 APPEND_NODE(bank[1],seed,status)
  seed.amount=41 APPEND_NODE(bank[2],seed,status)
  seed.amount=42 APPEND_NODE(bank[2],seed,status)
  bank_index=(supplied AND 1)+1
  node_index=(supplied AND 1)+{offset}
  dest_index=(supplied AND 1)+1
  visits=0 later_visits=0 answer=99
  {operation}
  IF (visits<>{pauses}) OR ({bad_answer}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        cases = {
            'direct-assignment': (
                'destination[choose_dest()]=make_route()[choose_node()]\n'
                '  answer=destination[1].amount+destination[2].amount\n'
                '  IF UNINIT(destination[1].probe) OR UNINIT(destination[2].probe) THEN answer=answer+100 ENDIF',
                3, 1, (187, 87), (187, 88, 186, 87),
            ),
            'bank-assignment': (
                'snapshot=make_bank()[choose_bank(),choose_node()]\n'
                '  answer=snapshot.amount\n  IF UNINIT(snapshot.probe) THEN answer=answer+100 ENDIF',
                3, 0, (117, 41), (117, 31, 18, 41),
            ),
            'ref-first': (
                'ref_first(source[1],(make_route()[choose_node()]),later(),answer)',
                3, 1, (18612, 8613), (18612, 8613),
            ),
            'value-first': (
                'value_first((make_bank()[choose_bank(),choose_node()]),source[1],later(),answer)',
                4, 1, (8632, 8643), (8632, 8633, 8642, 8643),
            ),
        }

        def run(case, supplied, *, invalid=False):
            operation, pauses, offset, expected, possible = cases[case]
            source = child.format(operation=operation, offset=2 if invalid else offset, pauses=pauses,
                                  bad_answer=' AND '.join(f'(answer<>{amount})' for amount in possible))
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses - int(invalid)))
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                         dict(program='CHILD', path='REACHED', type='INTEGER', value=73)]
            inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional'), ('variable', 'CHILD', 'REACHED', 'conditional')]
            if case in ('direct-assignment', 'ref-first'):
                variables.append(dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)))
                inputs.append(('variable', 'CHILD', 'ALTERNATE', 'conditional'))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)], variables=variables)
            self.assertEqual(result['status'], 'failed' if invalid else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses - int(invalid))
            self.assertEqual(values['LATER_VISITS'], int(not invalid and case != 'bank-assignment'))
            if invalid:
                self.assertIn('PATH node index out of range', result['error']['message'])
                self.assertEqual(values['ANSWER'], 99)
                return
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            if case == 'direct-assignment':
                self.assertEqual([node['AMOUNT'] for node in values['DESTINATION']['nodes']],
                                 ([11, 76], [75, 12])[supplied])
            if case.endswith('first'):
                self.assertEqual(values['SOURCE']['nodes'][0], {'AMOUNT': 86, 'PROBE': 3})
            self.assert_inputs(report, inputs)
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in ('direct-assignment', 'value-first'):
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)


    def test_bounded_path_array_field_destinations_keep_the_selected_record(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE samples:ARRAY[2,2] OF INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t
VAR source,replacement:route_t bank:ARRAY[2] OF route_t seed:row_t
    supplied,bank_index,row_index,payload,visits,answer,status,reached,unused:INTEGER
ROUTINE select_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index bank_index=99
  COPY_PATH(replacement,0,0,bank[2],status)
  visits=visits+1
  PAUSE
  RETURN saved
END select_bank
ROUTINE select_row:INTEGER VAR saved:INTEGER BEGIN
  saved=row_index row_index=99 payload=99
  DELETE_NODE(source,1,status)
  DELETE_NODE(bank[1],1,status)
  DELETE_NODE(bank[2],1,status)
  visits=visits+1
  PAUSE
  RETURN saved
END select_row
ROUTINE col:INTEGER BEGIN
  visits=visits+1
  PAUSE
  RETURN 1
END col
ROUTINE rhs:INTEGER BEGIN
  visits=visits+1
  PAUSE
  RETURN payload
END rhs
ROUTINE late:INTEGER BEGIN
  COPY_PATH(replacement,0,0,bank[1],status)
  COPY_PATH(replacement,0,0,bank[2],status)
  visits=visits+1
  PAUSE
  RETURN 50
END late
ROUTINE edit(cell,delta,result:INTEGER) BEGIN
  cell=cell+delta
  result=cell
END edit
ROUTINE assign_direct(first,second:INTEGER) BEGIN
  source[1].samples[select_row(),col()]=rhs()
  answer=first+second
END assign_direct
BEGIN
  seed.samples[1,2]=1 seed.samples[2,2]=2
  seed.samples[1,1]=11 seed.samples[2,1]=12 APPEND_NODE(source,seed,status)
  seed.samples[1,1]=71 seed.samples[2,1]=72 APPEND_NODE(source,seed,status)
  seed.samples[1,1]=21 seed.samples[2,1]=22
  {first_bank}
  seed.samples[1,1]=31 seed.samples[2,1]=32 APPEND_NODE(bank[2],seed,status)
  seed.samples[1,1]=91 seed.samples[2,1]=92 APPEND_NODE(replacement,seed,status)
  bank_index=(supplied AND 1)+1
  row_index=(supplied AND 1)+{offset}
  payload=50 visits=0 answer=90
  {operation}
  IF (visits<>{normal_pauses}) OR ({bad_answer}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        cases = {
            'direct-assignment': ('assign_direct(source[1].samples[1,1],source[1].samples[2,1])',
                                  3, (62, 61), (61, 62)),
            'bank-argument': ('edit(bank[select_bank(),1].samples[select_row(),col()],late(),answer)',
                              4, (71, 142), (71, 72, 141, 142)),
            'bank-uninit': ('IF UNINIT(bank[select_bank(),1].samples[select_row(),col()]) THEN answer=1 ELSE answer=0 ENDIF',
                            3, (1, 0), (0, 1)),
        }

        def run(case, supplied, *, invalid=False):
            operation, normal_pauses, expected, possible = cases[case]
            bad_answer = ' AND '.join(f'(answer<>{value})' for value in possible)
            first_bank = ('APPEND_NODE(bank[1],status) bank[1,1].samples[2,1]=22' if case == 'bank-uninit'
                          else 'APPEND_NODE(bank[1],seed,status)')
            body = child.format(operation=operation, offset=2 if invalid else 1, first_bank=first_bank,
                                normal_pauses=normal_pauses, bad_answer=bad_answer)
            pauses = 3 if invalid else normal_pauses
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual((values['ROW_INDEX'], values['PAYLOAD'], values['VISITS']), (99, 99, pauses))
            self.assertEqual(values['SOURCE']['nodes'], [{'SAMPLES': [[71, 1], [72, 2]]}])
            if invalid:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                self.assertEqual(values['ANSWER'], 90)
                self.assertEqual([path['nodes'] for path in values['BANK']], [[], []])
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            if case == 'bank-argument':
                self.assertEqual([path['nodes'] for path in values['BANK']],
                                 [[{'SAMPLES': [[91, 1], [92, 2]]}]] * 2)
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in cases:
            with self.subTest(case=case, invalid=True):
                run(case, 1, invalid=True)


    def test_bounded_direct_path_indexes_follow_the_loaded_descriptor(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)
END MAIN"""
        child = """PROGRAM CHILD
TYPE item_t=STRUCTURE amount:INTEGER probe:SHORT ENDSTRUCTURE
     route_t=PATH NODEDATA=item_t {header_type}
VAR source,replacement:route_t seed:item_t
    supplied,choice,visits,answer,status,reached,unused:INTEGER
ROUTINE change_path:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  {edit}
  visits=visits+1
  PAUSE
  RETURN {result_index}
END change_path
BEGIN
  {headers}
  seed.probe=3 seed.amount=17 APPEND_NODE(source,seed,status)
  seed.amount=18 APPEND_NODE(source,seed,status)
  seed.amount=19 APPEND_NODE(source,seed,status)
  seed.amount=88 APPEND_NODE(replacement,seed,status)
  choice=(supplied AND 1)+{offset}
  visits=0 answer=91
  {operation}
  IF (visits<>1) OR ((answer<>{first}) AND (answer<>{second})) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        copy = 'COPY_PATH(replacement,0,0,source,status)'
        cases = {
            'replaced-node': (copy, 'answer=source[change_path()].amount', 1, (17, 18), True, [88]),
            'replaced-header': (copy, 'answer=source[change_path()].amount', 0, (7, 17), True, [88]),
            'replaced-uninit': (copy, 'IF UNINIT(source[change_path()].probe) THEN answer=1 ELSE answer=0 ENDIF',
                                0, (1, 0), True, [88]),
            'deleted-node': ('DELETE_NODE(source,1,status)', 'answer=source[change_path()].amount',
                             1, (18, 19), False, [18, 19]),
            'captured-scalar': (copy, 'answer=source[choice].amount+change_path()', 1, (27, 28), False, [88]),
        }

        def run(case, supplied, *, bad_index=None):
            edit, operation, offset, expected, header, live_nodes = cases[case]
            if bad_index == 0:
                header = False
            headers = 'source.amount=7 source.probe=32767 replacement.amount=8 replacement.probe=3' if header else ''
            source = child.format(
                edit=edit, result_index=10 if case == 'captured-scalar' else 'saved',
                operation=operation, offset=offset if bad_index is None else bad_index - supplied,
                first=expected[0], second=expected[1], header_type='PATHHEADER=item_t' if header else '', headers=headers,
            )
            report, result = self.prepare([('MAIN', main), ('CHILD', source)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], 1)
            self.assertEqual(values['CHOICE'], 99)
            self.assertEqual([node['AMOUNT'] for node in values['SOURCE']['nodes']], live_nodes)
            if bad_index is not None:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('out of range', result['error']['message'])
                self.assertEqual(values['ANSWER'], 91)
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling', 'task-wait', 'task-continuation'])

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case, supplied, bad_index in (('replaced-node', 1, 4), ('replaced-node', 0, 0), ('deleted-node', 1, 3)):
            with self.subTest(case=case, bad_index=bad_index):
                run(case, supplied, bad_index=bad_index)


    def test_bounded_array_fields_keep_selected_path_records_through_pausing_indexes(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE values_t=STRUCTURE samples:ARRAY[2] OF INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=values_t PATHHEADER=values_t
VAR direct:route_t bank:ARRAY[2] OF route_t replacement:route_t seed:values_t
    supplied,bank_index,sample_index,visits,answer,status,reached,unused:INTEGER
    edited:ARRAY[2] OF INTEGER
ROUTINE choose_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index
  bank_index=99
  visits=visits+1
  PAUSE
  RETURN saved
END choose_bank
ROUTINE choose_sample:INTEGER VAR saved:INTEGER BEGIN
  saved=sample_index
  sample_index=99
  {edit_record}
  DELETE_NODE(direct,1,status)
  COPY_PATH(replacement,0,0,bank[1],status)
  COPY_PATH(replacement,0,0,bank[2],status)
  visits=visits+1
  PAUSE
  RETURN saved
END choose_sample
BEGIN
  seed.samples[1]=11 seed.samples[2]=12 APPEND_NODE(direct,seed,status)
  seed.samples[1]=81 seed.samples[2]=82 APPEND_NODE(direct,seed,status)
  bank[1].samples[1]=31 bank[1].samples[2]=32
  bank[2].samples[1]=41 bank[2].samples[2]=42
  seed.samples[1]=21 seed.samples[2]=22 APPEND_NODE(bank[1],seed,status)
  seed.samples[1]=51 seed.samples[2]=52 APPEND_NODE(bank[2],seed,status)
  replacement.samples[1]=91 replacement.samples[2]=92
  seed.samples[1]=93 seed.samples[2]=94 APPEND_NODE(replacement,seed,status)
  bank_index=(supplied AND 1)+1
  sample_index=(supplied AND 1)+{offset}
  visits=0 answer=91
  answer={expression}
  IF ({bad_answer}) OR (visits<>{pauses}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        cases = {
            'direct-node': ('direct[1].samples[choose_sample()]', 1, (11, 12), (11, 12)),
            'bank-node': ('bank[choose_bank(),1].samples[choose_sample()]', 2, (21, 52), (21, 22, 51, 52)),
            'bank-header': ('bank[choose_bank()].samples[choose_sample()]', 2, (31, 42), (31, 32, 41, 42)),
            'bank-edited-array': ('bank[choose_bank()][1].samples[choose_sample()]', 2, (61, 72), (61, 62, 71, 72)),
        }

        def run(case, supplied, *, offset=1):
            expression, pauses, expected, possible = cases[case]
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            bad_answer = ' AND '.join(f'(answer<>{value})' for value in possible)
            edit_record = """edited[1]=61 edited[2]=62 bank[1,1].samples=edited
  edited[1]=71 edited[2]=72 bank[2,1].samples=edited""" if case == 'bank-edited-array' else ''
            source = child.format(offset=offset, expression=expression, bad_answer=bad_answer, pauses=pauses,
                                  edit_record=edit_record)
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            self.assertEqual(values['SAMPLE_INDEX'], 99)
            self.assertEqual(values['DIRECT']['nodes'], [{'SAMPLES': [81, 82]}])
            self.assertEqual(values['BANK'][0], {'data': {'SAMPLES': [91, 92]}, 'nodes': [{'SAMPLES': [93, 94]}]})
            if offset == 2:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                self.assertEqual(values['ANSWER'], 91)
                return
            self.assertEqual(result['status'], 'completed', result['error'])
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], expected[supplied])
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case in cases:
            with self.subTest(case=case, invalid_array_index=True):
                run(case, 1, offset=2)


    def test_queries_and_assignments_keep_bounded_selections_of_returned_collection_banks(self):
        path_types = ("TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE\n"
                      "     head_t=STRUCTURE total:INTEGER ENDSTRUCTURE\n"
                      "     route_t=PATH NODEDATA=node_t PATHHEADER=head_t")
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{types}
VAR bank:ARRAY[2] OF {storage} target:{storage}
    supplied,choice,answer,cycle,entry,s,unused:INTEGER backing:ARRAY[2] OF INTEGER
ROUTINE make_bank:ARRAY OF {storage} BEGIN
  PAUSE
  RETURN bank
END make_bank
ROUTINE slot_for:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  {change_bank}
  PAUSE
  RETURN saved
END slot_for
BEGIN
  {prepare}
  choice=(supplied AND 1)+{offset}
  {body}
END CHILD"""
        path_setup = """bank[1].total=70
  bank[2].total=80
  APPEND_NODE(bank[2],s)
  bank[2,1].amount=42"""
        path_mutation = """APPEND_NODE(bank[1],s)
  bank[1,1].amount=99
  bank[2].total=99"""
        queue_setup = """INIT_QUEUE(target)
  INIT_QUEUE(bank[1])
  APPEND_QUEUE(7,bank[1],backing,entry,s)"""
        cases = {
            'path-length': ('answer=PATH_LEN(make_bank()[slot_for()])\n'
                            '  IF (answer<0) OR (answer>1) THEN WRITE(unused) ENDIF'),
            'path-length-loop': ('answer=0\n'
                                 '  FOR cycle=1 TO 2 DO\n'
                                 '    choice=(supplied AND 1)+1\n'
                                 '    answer=answer+PATH_LEN(make_bank()[slot_for()])\n'
                                 '  ENDFOR\n'
                                 '  IF (answer<1) OR (answer>2) THEN WRITE(unused) ENDIF'),
            'path-node-size': ('answer=NODE_SIZE(make_bank()[choice])\n'
                               '  IF answer<>4 THEN WRITE(unused) ENDIF'),
            'path-assignment': ('target=make_bank()[slot_for()]\n'
                                '  IF (target.total<>70) AND (target.total<>80) THEN WRITE(unused) ENDIF'),
            'queue-uninit': ('IF UNINIT(make_bank()[slot_for()]) THEN answer=1 ELSE answer=0 ENDIF\n'
                             '  IF (answer<>0) AND (answer<>1) THEN WRITE(unused) ENDIF'),
            'queue-assignment': ('target=make_bank()[slot_for()]\n'
                                 '  IF UNINIT(target) THEN answer=1 ELSE answer=0 ENDIF\n'
                                 '  IF (answer<>0) AND (answer<>1) THEN WRITE(unused) ENDIF'),
        }

        def run(case, supplied, *, offset=1):
            path = case.startswith('path-')
            pauses = {'path-node-size': 1, 'path-length-loop': 4}.get(case, 2)
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            body = child.format(types=path_types if path else '', storage='route_t' if path else 'QUEUE_TYPE',
                                prepare=path_setup if path else queue_setup,
                                change_bank=path_mutation if path else 'INIT_QUEUE(bank[2])',
                                offset=offset, body=cases[case])
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
            ])
            return report, result, pauses

        for case in cases:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    report, result, pauses = run(case, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    if case == 'path-assignment':
                        self.assertEqual(values['TARGET']['data']['TOTAL'], 70 + 10 * supplied)
                        self.assertEqual(values['TARGET']['nodes'], [{'AMOUNT': 42}] if supplied else [])
                    elif case == 'path-length-loop':
                        self.assertEqual(values['ANSWER'], 1 + supplied)
                    else:
                        self.assertEqual(values['ANSWER'], 4 if case == 'path-node-size' else supplied)
                    if case == 'queue-assignment':
                        self.assertEqual(values['TARGET']['initialized'], not supplied)
                        self.assertEqual(values['TARGET']['entries'], [] if supplied else [[1, 7]])
                    self.assertEqual(values['CHOICE'], supplied + 1 if case == 'path-node-size' else 99)
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for supplied, status in ((0, 'completed'), (1, 'failed')):
            with self.subTest(case='out-of-bounds candidate', supplied=supplied):
                report, result, _ = run('queue-assignment', supplied, offset=2)
                self.assertIn('UNUSED', {row['path'] for row in report['inputs']})
                self.assertEqual(result['status'], status, result['error'])
                target = result['programs']['CHILD']['values']['TARGET']
                self.assertEqual(target['initialized'], status == 'failed')
                if status == 'failed':
                    self.assertIn('Array index 3', result['error']['message'])

    def test_array_len_keeps_bounded_returned_array_selections_and_dimensions(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{types}
VAR supplied,choice,dimension,answer,visits,unused:INTEGER wide:BOOLEAN
    streams:ARRAY[3,4] OF FILE
ROUTINE make_bank:ARRAY[*,*,*] OF {storage}
VAR bank:ARRAY[2,3,4] OF {storage} alternate:ARRAY[2,3,6] OF {storage}
BEGIN
  visits=visits+1
  {alternate}
  PAUSE
  RETURN bank
END make_bank
ROUTINE pick_row:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  visits=visits+1
  PAUSE
  RETURN saved
END pick_row
ROUTINE pick_axis:INTEGER VAR saved:INTEGER BEGIN
  saved=dimension
  dimension=99
  visits=visits+1
  PAUSE
  RETURN saved
END pick_axis
BEGIN
  visits=0
  choice=(supplied AND 1)+{row_offset}
  dimension=(supplied AND 1)+{axis_offset}
  answer=91
  answer=ARRAY_LEN({operands})
  IF (answer<3) OR (answer>6) THEN WRITE(unused) ENDIF
END CHILD"""
        path_types = ("TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE\n"
                      "     route_t=PATH NODEDATA=node_t")
        cases = {
            'path-prefix': ('route_t', 'make_bank()[choice]', 1),
            'queue-prefix': ('QUEUE_TYPE', 'make_bank()[pick_row()],pick_axis()', 3),
            'integer-prefix': ('INTEGER', 'make_bank()[pick_row()],dimension', 2),
            'variable-return-shape': ('QUEUE_TYPE', 'make_bank(),3', 1),
            'file-dimension': ('INTEGER', 'streams,pick_axis()', 1),
        }

        def run(case, supplied, *, row_offset=1, axis_offset=1):
            storage, operands, pauses = cases[case]
            variable_shape = case == 'variable-return-shape'
            types = path_types if storage == 'route_t' else ''
            alternate = 'IF wide THEN PAUSE RETURN alternate ENDIF' if variable_shape else ''
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            source = child.format(types=types, storage=storage, alternate=alternate, operands=operands,
                                  row_offset=row_offset, axis_offset=axis_offset)
            inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            if variable_shape:
                inputs.append(('variable', 'CHILD', 'WIDE', 'conditional'))
                variables.append(dict(program='CHILD', path='WIDE', type='BOOLEAN', value=bool(supplied)))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)],
                                          variables=variables)
            return report, result, pauses, inputs

        for case in cases:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    report, result, pauses, inputs = run(case, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    expected = {'path-prefix': 3, 'variable-return-shape': 4 + 2 * supplied}
                    self.assertEqual(values['ANSWER'], expected.get(case, 3 + supplied))
                    self.assertEqual(values['VISITS'], pauses)
                    if case == 'file-dimension':
                        self.assertNotIn('files', result['context'])
                    self.assert_inputs(report, inputs)
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, offsets, message, visits in (
            ('queue-prefix', {'row_offset': 2}, 'Array index 3', 2),
            ('integer-prefix', {'axis_offset': 2}, 'ARRAY_LEN dimension 3 outside 1..2', 2),
        ):
            for supplied, status in ((0, 'completed'), (1, 'failed')):
                with self.subTest(case=case, offsets=offsets, supplied=supplied):
                    report, result, _, _ = run(case, supplied, **offsets)
                    self.assertIn('UNUSED', {row['path'] for row in report['inputs']})
                    self.assertEqual(result['status'], status, result['error'])
                    if status == 'failed':
                        self.assertIn(message, result['error']['message'])
                        values = result['programs']['CHILD']['values']
                        self.assertEqual((values['ANSWER'], values['VISITS']), (91, visits))

    def test_routine_calls_keep_bounded_live_collection_references(self):
        self.check_routine_calls_with_bounded_collection_arguments(peer_by_value=False, bank_by_value=False)

    def test_routine_calls_snapshot_bounded_live_collection_values(self):
        self.check_routine_calls_with_bounded_collection_arguments(peer_by_value=True, bank_by_value=True)

    def test_routine_calls_mix_live_and_private_collection_arguments(self):
        for peer_by_value in (False, True):
            with self.subTest(peer_by_value=peer_by_value):
                self.check_routine_calls_with_bounded_collection_arguments(peer_by_value=peer_by_value,
                                                                           bank_by_value=not peer_by_value)

    def check_routine_calls_with_bounded_collection_arguments(self, *, peer_by_value, bank_by_value):
        path_types = """TYPE node_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     header_t=STRUCTURE total:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=node_t PATHHEADER=header_t"""
        main = """PROGRAM MAIN VAR s:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{types}
VAR bank:{bank_schema} peer:{storage}
    supplied,choice,visits,observed,unused:INTEGER alternate:BOOLEAN
{signature} FROM LIB
ROUTINE build(payload:INTEGER):{storage}
VAR {builder_vars}
BEGIN
  {initialize}
  RETURN item
END build
ROUTINE pick_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  visits=visits+1
  IF alternate THEN PAUSE RETURN saved ENDIF
  PAUSE
  RETURN saved
END pick_bank
ROUTINE later:INTEGER BEGIN
  choice=99
  peer=build(55)
  bank[2,1]=build(99)
  visits=visits+1
  IF alternate THEN PAUSE RETURN 23 ENDIF
  PAUSE
  RETURN 7
END later
BEGIN
  bank[1,1]=build(11) bank[1,2]=build(12)
  bank[2,1]=build(21) bank[2,2]=build(22)
  peer=build(3)
  choice=(supplied AND 1)+{offset}
  visits=0 observed=91
  inspect({peer_argument},{bank_argument},observed,later())
  IF visits<>{visits} THEN WRITE(unused) ENDIF
  IF {unexpected} THEN WRITE(unused) ENDIF
END CHILD"""
        library = """PROGRAM LIB
{types}
{signature}
VAR left_item,right_item,status,number:INTEGER scratch,peer_buffer:ARRAY[2] OF INTEGER
BEGIN
  {body}
  PAUSE
  answer=left_item+right_item+extra
END inspect
BEGIN END LIB"""

        def run(kind, prefix, supplied, *, invalid=False):
            path = kind == 'path'
            storage = 'route_t' if path else 'QUEUE_TYPE'
            types = f'{path_types}\n     row_t=ARRAY[2] OF {storage}'
            bank_schema = 'ARRAY[2] OF row_t'
            formal = 'row_t' if prefix else storage
            if bank_by_value and prefix:
                bank_schema = f'ARRAY[2,2] OF {storage}'
                formal = f'ARRAY OF {storage}'
            signature = f'ROUTINE inspect(peer:{storage}; sample:{formal}; answer:INTEGER; extra:INTEGER)'
            selected = 'sample[1]' if prefix else 'sample'
            if path:
                builder_vars = 'item:route_t seed:node_t status:INTEGER'
                initialize = 'item.total=payload seed.amount=payload APPEND_NODE(item,seed,status)'
                body = f'left_item=peer.total right_item={selected}.total {selected}.total=right_item+extra'
            else:
                builder_vars = 'item:QUEUE_TYPE store:ARRAY[2] OF INTEGER number,status:INTEGER'
                initialize = 'INIT_QUEUE(item) APPEND_QUEUE(payload,item,store,number,status)'
                body = (f'GET_QUEUE(peer,peer_buffer,left_item,number,status)\n'
                        f'  GET_QUEUE({selected},scratch,right_item,number,status)')
            pauses = 1 if invalid else 2 if prefix else 3
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',s)" for _ in range(pauses))
            visits = 1 if prefix or invalid else 2
            peer_argument = '(peer)' if peer_by_value else 'peer'
            bank_argument = 'bank[choice]' if prefix else 'bank[pick_bank(),1]'
            if bank_by_value and not prefix:
                bank_argument = f'({bank_argument})'
            peer_value = 3 if peer_by_value else 55
            bank_values = (11, 21) if bank_by_value else (11, 99)
            unexpected = ' AND '.join(f'(observed<>{peer_value + payload + extra})'
                                      for payload in bank_values for extra in (7, 23))
            programs = [
                ('MAIN', main.format(handoffs=handoffs)),
                ('CHILD', child.format(types=types, storage=storage, bank_schema=bank_schema, signature=signature,
                                       builder_vars=builder_vars, initialize=initialize, offset=2 if invalid else 1,
                                       visits=visits, peer_argument=peer_argument, bank_argument=bank_argument,
                                       unexpected=unexpected)),
                ('LIB', library.format(types=types, signature=signature, body=body)),
            ]
            report, result = self.prepare(programs, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)),
            ])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], visits)
            payloads = [[11, 12], [21, 22]]
            expected = [[[11], [12]], [[21], [22]]]
            expected_peer = [3]
            if invalid:
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                self.assertEqual(values['OBSERVED'], 91)
            else:
                self.assertEqual(result['status'], 'completed', result['error'])
                extra = 23 if supplied else 7
                saved = payloads[supplied][0]
                payloads[1][0] = 99
                selected_value = saved if bank_by_value else payloads[supplied][0]
                self.assertEqual(values['OBSERVED'], peer_value + selected_value + extra)
                expected = [[[payload] for payload in row] for row in payloads]
                expected_peer = [55] if path or peer_by_value else []
                if path:
                    if not bank_by_value:
                        payloads[supplied][0] += extra
                    self.assertEqual([[item['data']['TOTAL'] for item in row] for row in values['BANK']], payloads)
                    self.assertEqual(values['PEER']['data']['TOTAL'], 55)
                elif not bank_by_value:
                    expected[supplied][0] = []
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                            ('variable', 'CHILD', 'ALTERNATE', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

            def contents(item):
                return [node['AMOUNT'] for node in item['nodes']] if path else [value for _, value in item['entries']]

            self.assertEqual([[contents(item) for item in row] for row in values['BANK']], expected)
            self.assertEqual(contents(values['PEER']), expected_peer)

        for kind, prefix, supplied in product(('path', 'queue'), (False, True), (0, 1)):
            with self.subTest(kind=kind, prefix=prefix, supplied=supplied):
                run(kind, prefix, supplied)
        for kind in ('path', 'queue'):
            with self.subTest(kind=kind, reference='out of range'):
                run(kind, False, 1, invalid=True)

    def test_routine_arguments_keep_bounded_returned_array_selections(self):
        datum_types = "TYPE datum_t=STRUCTURE number:INTEGER ENDSTRUCTURE"
        path_types = "\n     route_t=PATH NODEDATA=datum_t PATHHEADER=datum_t"
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
{types}
VAR bank:ARRAY[{dimensions}] OF {storage} earlier:datum_t
    supplied,choice,answer,visits,entry,status,probe,unused:INTEGER flag:BOOLEAN
    b1,b2:ARRAY[2] OF INTEGER
{signature} FROM LIB
ROUTINE make_bank:ARRAY[{wildcards}] OF {storage} BEGIN
  visits=visits+1
  PAUSE
  RETURN bank
END make_bank
ROUTINE forward_value(chosen:datum_t):datum_t BEGIN
  visits=visits+1
  PAUSE
  RETURN chosen
END forward_value
ROUTINE slot_for:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=99
  {change_second}
  visits=visits+1
  PAUSE
  RETURN saved
END slot_for
ROUTINE later:INTEGER BEGIN
  earlier.number=99
  {change_first}
  visits=visits+1
  IF flag THEN
    PAUSE
    RETURN 20
  ENDIF
  PAUSE
  RETURN 10
END later
BEGIN
  earlier.number=5
  visits=0
  answer=91
  choice=(supplied AND 1)+{offset}
  {prepare}
  inspect((earlier),answer,{selected},later())
  {verify_source}
  IF (answer<>22) AND (answer<>23) AND (answer<>32) AND (answer<>33) THEN WRITE(unused) ENDIF
END CHILD"""
        library = """PROGRAM LIB
{types}
{signature}
VAR scratch:ARRAY[2] OF INTEGER item,entry,status:INTEGER
BEGIN
  {inspect}
END inspect
BEGIN
END LIB"""
        setups = {
            'route_t': ("bank[1].number=7\n  bank[2].number=8", 'bank[1].number=98', 'bank[2].number=89'),
            'QUEUE_TYPE': ("INIT_QUEUE(bank[1,1])\n  INIT_QUEUE(bank[2,1])\n"
                           "  APPEND_QUEUE(7,bank[1,1],b1,entry,status)\n"
                           "  APPEND_QUEUE(8,bank[2,1],b2,entry,status)",
                           'INIT_QUEUE(bank[1,1])', 'INIT_QUEUE(bank[2,1])'),
            'datum_t': ("bank[1].number=7\n  bank[2].number=8", 'bank[1].number=98', 'bank[2].number=89'),
        }

        def run(case, supplied, flag, *, offset=1):
            queue = case.startswith('queue')
            path = case.startswith('path')
            storage = 'QUEUE_TYPE' if queue else 'route_t' if path else 'datum_t'
            types = datum_types + (path_types if path else '')
            formal = 'ARRAY OF QUEUE_TYPE' if case == 'queue-row' else storage
            signature = f'ROUTINE inspect(before:datum_t; answer:INTEGER; sample:{formal}; extra:INTEGER)'
            inspect = 'answer=before.number+sample.number+extra'
            verify_source = ''
            if case == 'queue-row':
                inspect = ("GET_QUEUE(sample[1],scratch,item,entry,status)\n"
                           "  IF (status=0) AND (entry=1) AND (ARRAY_LEN(sample)=2) AND UNINIT(sample[2]) THEN\n"
                           "    answer=before.number+item+extra\n  ENDIF")
            elif case == 'queue-ref':
                inspect = ("GET_QUEUE(sample,scratch,item,entry,status)\n"
                           "  IF (status=0) AND (entry=1) THEN answer=before.number+item+extra ENDIF\n"
                           "  INIT_QUEUE(sample)\n  APPEND_QUEUE(77,sample,scratch,entry,status)")
                verify_source = ("GET_QUEUE(bank[1,1],b1,probe,entry,status)\n"
                                 "  IF status<>61002 THEN WRITE(unused) ENDIF\n"
                                 "  GET_QUEUE(bank[2,1],b2,probe,entry,status)\n"
                                 "  IF status<>61002 THEN WRITE(unused) ENDIF")
            elif case.endswith('-ref'):
                inspect += '\n  sample.number=777\n  IF sample.number<>777 THEN answer=111 ENDIF'
                verify_source = 'IF (bank[1].number<>98) OR (bank[2].number<>89) THEN WRITE(unused) ENDIF'
            prepare, first, second = setups[storage]
            selected = '(make_bank()[choice])' if case == 'path' else '(make_bank()[slot_for()])'
            if case == 'queue-ref':
                selected = 'make_bank()[slot_for(),1]'
            elif case.endswith('-ref'):
                selected = 'make_bank()[slot_for()]'
            elif case == 'forwarded-record':
                selected = f'forward_value({selected})'
            pauses = {'path': 2, 'forwarded-record': 4}.get(case, 3)
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            sources = [
                ('MAIN', main.format(handoffs=handoffs)),
                ('CHILD', child.format(types=types, dimensions='2,2' if queue else '2', storage=storage,
                                       signature=signature, wildcards='*,*' if queue else '*',
                                       change_first=first, change_second=second, offset=offset, prepare=prepare,
                                       selected=selected, verify_source=verify_source)),
                ('LIB', library.format(types=types, signature=signature, inspect=inspect)),
            ]
            report, result = self.prepare(sources, variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='FLAG', type='BOOLEAN', value=flag),
            ])
            return report, result, pauses

        for case in ('path', 'queue-row', 'record', 'forwarded-record', 'path-ref', 'queue-ref', 'record-ref'):
            for supplied, flag in product((0, 1), (False, True)):
                with self.subTest(case=case, supplied=supplied, flag=flag):
                    report, result, pauses = run(case, supplied, flag)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['ANSWER'], values['VISITS']), (22 + supplied + 10 * flag, pauses))
                    self.assertEqual(values['EARLIER']['NUMBER'], 99)
                    if case == 'queue-ref':
                        self.assertEqual([row[0]['entries'] for row in values['BANK']], [[], []])
                    elif case == 'path-ref':
                        self.assertEqual([cell['data']['NUMBER'] for cell in values['BANK']], [98, 89])
                    elif case == 'record-ref':
                        self.assertEqual([cell['NUMBER'] for cell in values['BANK']], [98, 89])
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                                ('variable', 'CHILD', 'FLAG', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case in ('queue-row', 'queue-ref'):
            for supplied, status in ((0, 'completed'), (1, 'failed')):
                with self.subTest(case=case, bounds='possibly invalid', supplied=supplied):
                    report, result, _ = run(case, supplied, False, offset=2)
                    self.assertIn('UNUSED', {row['path'] for row in report['inputs']})
                    self.assertEqual(result['status'], status, result['error'])
                    values = result['programs']['CHILD']['values']
                    if status == 'failed':
                        self.assertIn('Array index 3', result['error']['message'])
                        self.assertEqual((values['ANSWER'], values['VISITS'], values['EARLIER']['NUMBER']), (91, 2, 5))
                    else:
                        self.assertEqual((values['ANSWER'], values['VISITS']), (23, 3))

    def test_scalar_references_keep_returned_cell_initialization_and_capacity(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',status)
END MAIN"""
        child = """PROGRAM CHILD
VAR bank:ARRAY[2] OF {storage}
    supplied,choice,answer,visits,entered,unused:INTEGER flag:BOOLEAN
ROUTINE make_bank:ARRAY OF {result_type} {local_declaration}
BEGIN
  {capture}
  visits=visits+1
  PAUSE
  RETURN {returned}
END make_bank
ROUTINE slot_for:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=0
  bank[1]={first_changed}
  visits=visits+1
  PAUSE
  RETURN saved
END slot_for
ROUTINE later:INTEGER BEGIN
  bank[2]={second_changed}
  visits=visits+1
  IF flag THEN PAUSE RETURN 20 ENDIF
  PAUSE
  RETURN 10
END later
ROUTINE edit(cell:{formal}; extra,answer:INTEGER) BEGIN
  entered=1
  {edit}
END edit
BEGIN
  entered=0
  visits=0
  answer=91
  choice=(supplied AND 1)+1
  {setup}
  edit({argument},later(),answer)
  IF ({bad_answer}) OR (bank[1]<>{first_changed}) OR (bank[2]<>{second_changed}) THEN
    WRITE(unused)
  ENDIF
END CHILD"""
        numeric_edit = """IF UNINIT(cell) THEN cell=extra ELSE cell=cell+extra ENDIF
  answer=cell"""
        text_edit = """cell=cell+'cdef'
  answer=STR_LEN(cell)+extra
  IF (cell<>'aac') AND (cell<>'bbc') THEN answer=91 ENDIF"""

        def run(case, supplied, flag):
            text = case.startswith('string')
            storage = 'STRING[5]' if case == 'string-mismatch' else 'STRING[3]' if text else case.upper()
            if case == 'by-value':
                storage = 'INTEGER'
            result_type = 'STRING' if text else storage
            formal = 'STRING[3]' if case == 'string-mismatch' else result_type
            argument = 'make_bank()[slot_for()]'
            if case == 'by-value':
                argument = f'({argument})'
            legal = (13, 23) if text else (10, 20, 51, 61)
            bad_answer = ' AND '.join(f'(answer<>{answer})' for answer in legal)
            program = child.format(storage=storage, result_type=result_type, formal=formal, argument=argument,
                                   first_changed="'xx'" if text else 99, second_changed="'yy'" if text else 88,
                                   edit=text_edit if text else numeric_edit, bad_answer=bad_answer,
                                   setup="bank[1]='aa' bank[2]='bb'" if text else 'bank[1]=7 bank[2]=41',
                                   local_declaration='' if text else f'VAR temporary:ARRAY[2] OF {storage}',
                                   capture='' if text else 'temporary[2]=bank[2]',
                                   returned='bank' if text else 'temporary')
            return self.prepare([('MAIN', main), ('CHILD', program)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='FLAG', type='BOOLEAN', value=flag),
            ])

        for case in ('integer', 'short', 'string'):
            for supplied, flag in product((0, 1), (False, True)):
                with self.subTest(case=case, supplied=supplied, flag=flag):
                    report, result = run(case, supplied, flag)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    expected = 10 + 10 * flag + (3 if case == 'string' else 41 * supplied)
                    self.assertEqual((values['ANSWER'], values['VISITS'], values['ENTERED']), (expected, 3, 1))
                    self.assertEqual(values['BANK'], ['xx', 'yy'] if case == 'string' else [99, 88])
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                                ('variable', 'CHILD', 'FLAG', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * 3)

        for case, visits, final_cell in (('string-mismatch', 3, 'yy'), ('by-value', 2, 41)):
            with self.subTest(case=case):
                report, result = run(case, 0, False)
                self.assertEqual(result['status'], 'failed', result['error'])
                error = 'Parameter binding type mismatch' if case == 'string-mismatch' else 'uninitialized'
                self.assertIn(error.lower(), result['error']['message'].lower())
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['ANSWER'], values['VISITS'], values['ENTERED']), (91, visits, 0))
                self.assertEqual(values['BANK'][1], final_cell)
                self.assertIn('UNUSED', {row['path'] for row in report['inputs']})

    def test_nested_returned_array_fields_keep_captured_subscripts(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE metrics_t=STRUCTURE amount:INTEGER slots:ARRAY[2] OF INTEGER probe:SHORT ENDSTRUCTURE
     record_t=STRUCTURE metrics:metrics_t ENDSTRUCTURE
{path_type}
VAR bank:ARRAY[2] OF {storage} seed:record_t
    supplied,choice,answer,visits,status,unused:INTEGER
ROUTINE make_bank:ARRAY OF {storage} BEGIN
  visits=visits+1
  PAUSE
  RETURN bank
END make_bank
ROUTINE slot_for:INTEGER VAR saved:INTEGER BEGIN
  saved=choice
  choice=0
  bank[1].metrics.amount=99
  {change_first_node}
  visits=visits+1
  PAUSE
  RETURN saved
END slot_for
ROUTINE nested_index:INTEGER VAR saved:INTEGER BEGIN
  saved=(supplied AND 1)+{inner_offset}
  visits=visits+1
  PAUSE
  RETURN saved
END nested_index
ROUTINE later:INTEGER BEGIN
  bank[2].metrics.amount=98
  {change_second_node}
  visits=visits+1
  PAUSE
  RETURN 10
END later
ROUTINE edit(cell,extra,answer:INTEGER) BEGIN
  cell=cell+extra
  answer=cell
END edit
BEGIN
  visits=0
  answer=91
  choice=(supplied AND 1)+{offset}
  bank[1].metrics.amount=7
  bank[2].metrics.amount=8
  bank[1].metrics.slots[1]=11
  bank[1].metrics.slots[2]=12
  bank[2].metrics.slots[1]=21
  bank[2].metrics.slots[2]=22
  bank[1].metrics.probe=32767
  bank[2].metrics.probe=3
  {nodes}
  {operation}
  {verify_second}
  IF ({bad_answer}) OR (bank[1].metrics.amount<>99) THEN WRITE(unused) ENDIF
END CHILD"""
        nodes = """seed.metrics.amount=37
  seed.metrics.slots[1]=1
  seed.metrics.slots[2]=2
  seed.metrics.probe=3
  APPEND_NODE(bank[1],seed,status)
  seed.metrics.amount=38
  APPEND_NODE(bank[2],seed,status)"""
        field = 'make_bank()[slot_for()].metrics.amount'
        cases = {
            'record-ref': (f'edit({field},later(),answer)', 3, (17, 18)),
            'path-header-ref': (f'edit({field},later(),answer)', 3, (17, 18)),
            'path-node-ref': ('edit(make_bank()[slot_for(),1].metrics.amount,later(),answer)', 3, (47, 48)),
            'array-member-ref': ('edit(make_bank()[slot_for()].metrics.slots[nested_index()],later(),answer)',
                                 4, (21, 32)),
            'record-read': (f'answer={field}', 2, (7, 8)),
            'uninit': ('IF UNINIT(make_bank()[slot_for()].metrics.probe) THEN answer=1 ELSE answer=0 ENDIF',
                       2, (1, 0)),
        }

        def run(case, supplied, *, offset=1, inner_offset=1):
            path = case.startswith('path-')
            operation, pauses, expected = cases[case]
            legal = (21, 22, 31, 32) if case == 'array-member-ref' else expected
            bad_answer = ' AND '.join(f'(answer<>{answer})' for answer in legal)
            source = child.format(
                path_type='     route_t=PATH NODEDATA=record_t PATHHEADER=record_t' if path else '',
                storage='route_t' if path else 'record_t', nodes=nodes if path else '',
                change_first_node='bank[1,1].metrics.amount=199' if path else '',
                change_second_node='bank[2,1].metrics.amount=198' if path else '',
                offset=offset, inner_offset=inner_offset, operation=operation, bad_answer=bad_answer,
                verify_second='IF bank[2].metrics.amount<>98 THEN WRITE(unused) ENDIF' if case.endswith('-ref') else '',
            )
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
            ])
            return report, result, pauses, expected[supplied]

        for case in cases:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    report, result, pauses, expected = run(case, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['ANSWER'], values['VISITS']), (expected, pauses))
                    if case == 'path-header-ref':
                        self.assertEqual([item['data']['METRICS']['AMOUNT'] for item in values['BANK']], [99, 98])
                    if case == 'path-node-ref':
                        self.assertEqual([item['nodes'][0]['METRICS']['AMOUNT'] for item in values['BANK']], [199, 198])
                    if case == 'array-member-ref':
                        self.assertEqual([item['METRICS']['SLOTS'] for item in values['BANK']], [[11, 12], [21, 22]])
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for offsets, visits in (({'offset': 2}, 2), ({'inner_offset': 2}, 3)):
            with self.subTest(offsets=offsets):
                report, result, _, _ = run('array-member-ref', 1, **offsets)
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('Array index 3', result['error']['message'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['ANSWER'], values['VISITS']), (91, visits))
                self.assertIn('UNUSED', {row['path'] for row in report['inputs']})

    def test_bounded_path_record_selection_keeps_the_returned_snapshot(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE item_t=STRUCTURE amount:INTEGER probe:SHORT ENDSTRUCTURE
     route_t=PATH NODEDATA=item_t {header_type}
VAR routes:ARRAY[2] OF route_t seed:item_t
    supplied,row_choice,node_choice,answer,visits,status,unused:INTEGER other:BOOLEAN
ROUTINE make_route:route_t BEGIN
  visits=visits+1
  IF other THEN PAUSE RETURN routes[2] ENDIF
  PAUSE
  RETURN routes[1]
END make_route
ROUTINE make_bank:ARRAY OF route_t BEGIN
  visits=visits+1
  PAUSE
  RETURN routes
END make_bank
ROUTINE forward(route:route_t):route_t BEGIN
  RETURN route
END forward
ROUTINE row_number:INTEGER VAR saved:INTEGER BEGIN
  saved=row_choice
  row_choice=99
  visits=visits+1
  PAUSE
  RETURN saved
END row_number
ROUTINE record_number:INTEGER VAR saved:INTEGER BEGIN
  saved=node_choice
  node_choice=99
  routes[1,1].amount=99
  routes[2,1].amount=98
  visits=visits+1
  PAUSE
  RETURN saved
END record_number
ROUTINE later:INTEGER BEGIN
  routes[2,2].amount=909
  visits=visits+1
  PAUSE
  RETURN 10
END later
ROUTINE edit(cell,extra,answer:INTEGER) BEGIN
  cell=cell+extra
  answer=cell
END edit
BEGIN
  visits=0
  answer=91
  row_choice=(supplied AND 1)+{row_offset}
  node_choice=(supplied AND 1)+{node_offset}
  {headers}
  seed.probe=4
  seed.amount=37
  APPEND_NODE(routes[1],seed,status)
  seed.amount=38
  APPEND_NODE(routes[1],seed,status)
  seed.amount=47
  APPEND_NODE(routes[2],seed,status)
  seed.amount=48
  APPEND_NODE(routes[2],seed,status)
  {operation}
  IF (answer<{minimum}) OR (answer>{maximum}) THEN WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'direct-read': ('answer=make_route()[record_number()].amount', 2, 1, (37, 48)),
            'direct-ref': ('edit(make_route()[record_number()].amount,later(),answer)', 3, 0, (17, 57)),
            'direct-uninit': ('IF UNINIT(make_route()[record_number()].probe) THEN answer=1 ELSE answer=0 ENDIF',
                              2, 0, (1, 0)),
            'flat-bank': ('edit(make_bank()[row_number(),record_number()].amount,later(),answer)', 4, 1, (47, 58)),
            'chained-bank': ('edit((make_bank()[row_number()])[record_number()].amount,later(),answer)', 4, 1, (47, 58)),
            'forwarded-bank': ('edit(forward((make_bank()[row_number()]))[record_number()].amount,later(),answer)',
                               4, 1, (47, 58)),
        }

        def run(case, supplied, *, row_offset=1, node_offset=None, header=True):
            operation, pauses, start, expected = cases[case]
            headers = ("routes[1].amount=7\n  routes[1].probe=32767\n"
                       "  routes[2].amount=8\n  routes[2].probe=32767") if header else ''
            source = child.format(header_type='PATHHEADER=item_t' if header else '', headers=headers,
                                  row_offset=row_offset, node_offset=start if node_offset is None else node_offset,
                                  operation=operation, minimum=min(expected), maximum=max(expected))
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
            if case.startswith('direct-'):
                variables.append(dict(program='CHILD', path='OTHER', type='BOOLEAN', value=bool(supplied)))
                inputs.append(('variable', 'CHILD', 'OTHER', 'conditional'))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)],
                                          variables=variables)
            return report, result, pauses, expected[supplied], inputs

        for case in cases:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    report, result, pauses, expected, inputs = run(case, supplied)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual((values['ANSWER'], values['VISITS']), (expected, pauses))
                    self.assertEqual([route['nodes'][0]['AMOUNT'] for route in values['ROUTES']], [99, 98])
                    self.assertEqual(values['ROUTES'][0]['data']['AMOUNT'], 7)
                    self.assert_inputs(report, inputs)
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied, offsets, message, visits in (
            ('flat-bank', 1, {'row_offset': 2}, 'Array index 3', 3),
            ('chained-bank', 1, {'node_offset': 2}, 'PATH node index out of range', 3),
            ('direct-read', 0, {'node_offset': 0, 'header': False}, 'PATH node index out of range', 2),
        ):
            with self.subTest(case=case, offsets=offsets):
                report, result, _, _, _ = run(case, supplied, **offsets)
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn(message, result['error']['message'])
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['ANSWER'], values['VISITS']), (91, visits))
                self.assertIn('UNUSED', {row['path'] for row in report['inputs']})

    def test_collection_write_resumes_branched_return_and_bounded_path_range(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE item_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=item_t PATHHEADER=item_t
VAR routes,spare:ARRAY[2] OF route_t stream:FILE seed:item_t
    queues:ARRAY[2] OF QUEUE_TYPE left_buf,right_buf:ARRAY[3] OF INTEGER
    supplied,row_choice,first,last,visits,status,entry,unused:INTEGER alternate:BOOLEAN
ROUTINE make_route:route_t BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN routes[2] ENDIF
  PAUSE
  RETURN routes[1]
END make_route
ROUTINE make_bank:ARRAY OF route_t BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN spare ENDIF
  PAUSE
  RETURN routes
END make_bank
ROUTINE make_queue:QUEUE_TYPE BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN queues[2] ENDIF
  PAUSE
  RETURN queues[1]
END make_queue
ROUTINE row_number:INTEGER BEGIN
  visits=visits+1
  PAUSE
  RETURN row_choice
END row_number
ROUTINE first_bound:INTEGER VAR saved:INTEGER BEGIN
  saved=first
  first=99
  routes[1,1].amount=99
  spare[2,1].amount=98
  visits=visits+1
  PAUSE
  RETURN saved
END first_bound
ROUTINE last_bound:INTEGER VAR saved:INTEGER BEGIN
  saved=last
  last=99
  routes[2].amount=88
  spare[1].amount=87
  visits=visits+1
  PAUSE
  RETURN saved
END last_bound
ROUTINE width_value:INTEGER BEGIN
  routes[2,2].amount=909
  spare[2,2].amount=908
  INIT_QUEUE(queues[1])
  INIT_QUEUE(queues[2])
  visits=visits+1
  PAUSE
  RETURN {width}
END width_value
BEGIN
  visits=0
  row_choice=(supplied AND 1)+1
  first=(supplied AND 1)+{offset}
  last=2-(supplied AND 1)
  routes[1].amount=7
  routes[2].amount=8
  seed.amount=17
  APPEND_NODE(routes[1],seed,status)
  seed.amount=19
  APPEND_NODE(routes[1],seed,status)
  seed.amount=41
  APPEND_NODE(routes[2],seed,status)
  seed.amount=43
  APPEND_NODE(routes[2],seed,status)
  spare=routes
  spare[1].amount=27
  spare[2].amount=28
  INIT_QUEUE(queues[1])
  INIT_QUEUE(queues[2])
  APPEND_QUEUE(31,queues[1],left_buf,entry,status)
  APPEND_QUEUE(51,queues[2],right_buf,entry,status)
  APPEND_QUEUE(53,queues[2],right_buf,entry,status)
  {operation}
  IF visits<>{pauses} THEN WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'direct-path': ("WRITE(make_route()[first_bound()..last_bound()]::width_value(),'|',23)", 4, 3),
            'path-bank': ("make_bank()[row_number(),first_bound()..last_bound()]", 5, 4),
            'whole-path-bank': ('make_bank()', 2, 4),
            'queue': ("make_queue()", 2, 4),
        }

        def run(case, supplied, alternate, *, offset=None):
            operation, pauses, width = cases[case]
            if case != 'direct-path':
                bounds_check = ('GET_FILE_POS(stream)<>28' if case == 'whole-path-bank'
                                else '(GET_FILE_POS(stream)<8) OR (GET_FILE_POS(stream)>16)')
                operation = ("OPEN FILE stream('RWB','out')\n"
                             f"  WRITE stream({operation}::width_value(),23)\n"
                             f"  IF {bounds_check} THEN WRITE(unused) ENDIF\n"
                             "  CLOSE FILE stream")
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            source = child.format(width=width, offset=int(case == 'path-bank') if offset is None else offset,
                                  operation=operation, pauses=pauses)
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=alternate),
            ], files={})
            return report, result, pauses

        for case in cases:
            for supplied, alternate in product((0, 1), (False, True)):
                with self.subTest(case=case, supplied=supplied, alternate=alternate):
                    report, result, pauses = run(case, supplied, alternate)
                    self.assertEqual(result['status'], 'completed', result['error'])
                    values = result['programs']['CHILD']['values']
                    self.assertEqual(values['VISITS'], pauses)
                    if case == 'queue':
                        expected = (51, 53, 23) if alternate else (31, 23)
                    elif case == 'whole-path-bank':
                        expected = (27, 17, 19, 28, 41, 43, 23) if alternate else (7, 17, 19, 8, 41, 43, 23)
                    else:
                        row = int(alternate) if case == 'direct-path' else supplied
                        records = (7, 17, 19) if row == 0 else (8, 41, 43)
                        if case == 'path-bank' and alternate:
                            records = (records[0] + 20, *records[1:])
                        first = supplied + int(case == 'path-bank')
                        last = 2 - supplied
                        step = 1 if first <= last else -1
                        expected = (*(records[index] for index in range(first, last + step, step)), 23)
                    if case == 'direct-path':
                        self.assertEqual(tuple(map(int, result['text_output'].replace('|', ' ').split())), expected)
                    else:
                        self.assertEqual(result['context']['files']['out']['hex'],
                                         ''.join(item.to_bytes(4, 'little').hex() for item in expected))
                    self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                                ('variable', 'CHILD', 'ALTERNATE', 'conditional')])
                    self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, visits in (('direct-path', 3), ('path-bank', 4)):
            with self.subTest(case=case, bounds='possible invalid endpoint'):
                report, result, _ = run(case, 1, False, offset=2)
                self.assertEqual(result['status'], 'failed', result['error'])
                self.assertIn('PATH I/O range is outside the existing nodes', result['error']['message'])
                self.assertEqual(result['text_output'], '')
                values = result['programs']['CHILD']['values']
                self.assertEqual((values['VISITS'], values['FIRST'], values['LAST']), (visits, 99, 99))
                if case == 'path-bank':
                    self.assertEqual(values['STREAM']['position'], 0)
                self.assertIn('path-topology', {row['code'] for row in report['unresolved']})

    def test_path_services_resume_bounded_operands_and_detached_results(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE item_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=item_t PATHHEADER=item_t
VAR bank,spare:ARRAY[2] OF route_t target:route_t seed:item_t codes:ARRAY[2] OF INTEGER
    supplied,row,first,last,visits,status,unused:INTEGER alternate:BOOLEAN
ROUTINE make_route:route_t BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN bank[2] ENDIF
  PAUSE
  RETURN bank[1]
END make_route
ROUTINE make_bank:ARRAY OF route_t BEGIN
  visits=visits+1
  IF alternate THEN PAUSE RETURN spare ENDIF
  PAUSE
  RETURN bank
END make_bank
ROUTINE row_for:INTEGER VAR saved:INTEGER BEGIN
  saved=row
  row=99
  visits=visits+1
  PAUSE
  RETURN saved
END row_for
ROUTINE first_bound:INTEGER VAR saved:INTEGER BEGIN
  saved=first
  first=99
  bank[1].amount=77
  spare[2].amount=88
  visits=visits+1
  PAUSE
  RETURN saved
END first_bound
ROUTINE last_bound:INTEGER VAR saved:INTEGER BEGIN
  saved=last
  last=99
  bank[2,1].amount=98
  visits=visits+1
  PAUSE
  RETURN saved
END last_bound
ROUTINE status_for:INTEGER BEGIN
  target.amount=92
  bank[1,1].amount=99
  spare[2,1].amount=89
  visits=visits+1
  PAUSE
  RETURN 2
END status_for
BEGIN
  visits=0
  row=(supplied AND 1)+1
  first=(supplied AND 1)+{offset}
  last=3-first
  bank[1].amount=7
  bank[2].amount=8
  target.amount=91
  seed.amount=17
  APPEND_NODE(bank[1],seed,status)
  seed.amount=19
  APPEND_NODE(bank[1],seed,status)
  seed.amount=41
  APPEND_NODE(bank[2],seed,status)
  seed.amount=43
  APPEND_NODE(bank[2],seed,status)
  seed.amount=5
  APPEND_NODE(target,seed,status)
  spare=bank
  spare[1].amount=27
  spare[2].amount=28
  spare[1,1].amount=27
  spare[2,1].amount=51
  {operation}
  IF (codes[2]<>0) AND (codes[2]<>2) THEN WRITE(unused) ENDIF
  IF (codes[2]=2) AND ((target.amount<>92) OR (PATH_LEN(target)<>1)) THEN WRITE(unused) ENDIF
  IF visits<>{pauses} THEN WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'copy-path': ('COPY_PATH(make_route(),first_bound(),last_bound(),target,codes[status_for()])', 4),
            'copy-bank': ('COPY_PATH(make_bank()[row_for()],first_bound(),last_bound(),target,codes[status_for()])', 5),
            'insert': ('INSERT_NODE(target,first_bound(),make_bank()[row_for(),1],codes[status_for()])', 4),
            'append': ('APPEND_NODE(target,make_bank()[row_for(),1],codes[status_for()])', 3),
            'delete': ('DELETE_NODE(target,first_bound(),codes[status_for()])', 2),
        }
        expected = {
            'copy-path': ((7, [17, 19], 0), (8, [43, 41], 0)),
            'copy-bank': ((7, [17, 19], 0), (28, [43, 51], 0)),
            'insert': ((92, [17, 5], 0), (92, [5, 51], 0)),
            'append': ((92, [5, 17], 0), (92, [5, 51], 0)),
            'delete': ((92, [], 0), (92, [5], 2)),
        }

        def run(case, supplied, *, offset=1):
            operation, pauses = cases[case]
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            source = child.format(offset=offset, pauses=pauses, operation=operation)
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            inputs = [('variable', 'CHILD', 'SUPPLIED', 'conditional')]
            if case != 'delete':
                variables.append(dict(program='CHILD', path='ALTERNATE', type='BOOLEAN', value=bool(supplied)))
                inputs.append(('variable', 'CHILD', 'ALTERNATE', 'conditional'))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)],
                                          variables=variables)
            self.assertEqual(result['status'], 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            self.assert_inputs(report, inputs)
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)
            target = values['TARGET']
            return target['data']['AMOUNT'], [node['AMOUNT'] for node in target['nodes']], values['CODES'][1]

        for case in cases:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    self.assertEqual(run(case, supplied), expected[case][supplied])
        for case in ('copy-path', 'insert', 'delete'):
            with self.subTest(case=case, index='out of range'):
                self.assertEqual(run(case, 1, offset=2), (92, [5], 2))

    def test_bounded_path_node_services_keep_seed_values_and_status_fields(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE row_t=STRUCTURE amount:INTEGER probe:SHORT ENDSTRUCTURE
     route_t=PATH NODEDATA=row_t PATHHEADER=row_t
VAR source,target,logbook,replacement:route_t bank,codes:ARRAY[2] OF route_t seed:row_t
    supplied,bank_index,seed_index,status_index:INTEGER
    visits,status_visits,flag_visits,answer,status,reached,unused:INTEGER
ROUTINE choose_bank:INTEGER VAR saved:INTEGER BEGIN
  saved=bank_index bank_index=99
  visits=visits+1
  PAUSE
  RETURN saved
END choose_bank
ROUTINE choose_seed:INTEGER VAR saved:INTEGER BEGIN
  saved=seed_index seed_index=99
  {replace_source}
  visits=visits+1
  PAUSE
  RETURN saved
END choose_seed
ROUTINE choose_status:INTEGER VAR saved:INTEGER BEGIN
  saved=status_index status_index=99
  source[1].amount=98 bank[2,2].amount=99
  {replace_log}
  visits=visits+1 status_visits=status_visits+1
  PAUSE
  RETURN saved
END choose_status
ROUTINE allow_conversion:BOOLEAN BEGIN
  {replace_output}
  visits=visits+1 flag_visits=flag_visits+1
  PAUSE
  RETURN FALSE
END allow_conversion
ROUTINE run_edit(first,second:INTEGER) BEGIN
  {operation}
  answer=first*100+second
END run_edit
BEGIN
  source.amount=7 source.probe=3
  replacement.amount=70 replacement.probe=3
  {source_first}
  seed.amount=12 seed.probe=3 APPEND_NODE(source,seed,status)
  seed.amount=5 APPEND_NODE(target,seed,status)
  seed.amount=6 APPEND_NODE(target,seed,status)
  seed.amount=31 APPEND_NODE(bank[1],seed,status)
  seed.amount=32 APPEND_NODE(bank[1],seed,status)
  seed.amount=21 APPEND_NODE(bank[2],seed,status)
  seed.amount=22 APPEND_NODE(bank[2],seed,status)
  seed.amount=41 APPEND_NODE(logbook,seed,status) APPEND_NODE(codes[1],seed,status)
  seed.amount=42 APPEND_NODE(logbook,seed,status) APPEND_NODE(codes[1],seed,status)
  seed.amount=81 APPEND_NODE(replacement,seed,status)
  seed.amount=82 APPEND_NODE(replacement,seed,status)
  bank_index=(supplied AND 1)+1
  seed_index=(supplied AND 1)+{seed_offset}
  status_index=(supplied AND 1)+1
  visits=0 status_visits=0 flag_visits=0 answer=99
  run_edit({watch}[1].amount,{watch}[2].amount)
  IF (visits<>{pauses}) OR ({bad_answer}) OR ({bad_seed}) THEN WRITE(unused) ELSE WRITE(reached) ENDIF
END CHILD"""
        cases = {
            'append-node': ('source[choose_seed()]', 3, 1, (11, 12), (11, 12)),
            'append-header': ('source[choose_seed()]', 3, 0, (7, 11), (7, 11)),
            'insert-bank': ('bank[choose_bank(),choose_seed()]', 4, 1, (31, 82), (31, 32, 81, 82)),
            'copy-status': ('source', 2, 1, (98, 98), (98,)),
        }

        def run(case, supplied, *, invalid=None):
            operand, pauses, start, expected, possible = cases[case]
            inserting = case == 'insert-bank'
            copying = case == 'copy-status'
            if invalid in ('seed-index', 'missing-seed'):
                pauses = 1
            log = 'codes[1]' if inserting else 'logbook'
            output = 'codes[1,choose_status()]' if inserting else 'logbook[choose_status()]'
            if invalid == 'overlap':
                output = 'target[choose_status()]'
            receiver = f'{output}.amount'
            if copying:
                operation = f'COPY_PATH(source,0,0,target,{receiver},allow_conversion())'
            elif inserting:
                position = 4 if invalid == 'insert-position' else 1
                operation = f'INSERT_NODE(target,{position},{operand},{receiver},allow_conversion())'
            else:
                operation = f'APPEND_NODE(target,{operand},{receiver},allow_conversion())'
            status = 2 if invalid == 'insert-position' else 0
            status_values = (status*100+42, 4100+status)
            bad_answer = ' AND '.join(f'(answer<>{value})' for value in status_values)
            position = 1 if inserting or copying else 3
            bad_seed = ('PATH_LEN(target)<>2' if status == 2 else
                        ' AND '.join(f'(target[{position}].amount<>{value})' for value in possible))
            body = child.format(
                operation=operation, watch=log, pauses=pauses, bad_answer=bad_answer, bad_seed=bad_seed,
                seed_offset=2 if invalid == 'seed-index' else start,
                source_first='APPEND_NODE(source,status) source[1].amount=11' if invalid == 'missing-seed'
                else 'seed.amount=11 seed.probe=3 APPEND_NODE(source,seed,status)',
                replace_source='COPY_PATH(replacement,0,0,bank[2],status)' if inserting
                else 'COPY_PATH(replacement,0,0,source,status)',
                replace_log='' if inserting else 'COPY_PATH(replacement,0,0,logbook,status)',
                replace_output=(f'COPY_PATH(replacement,0,0,{log},status)'
                                + (' COPY_PATH(replacement,0,0,source,status)' if copying else '')),
            )
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', body)], variables=[
                dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied),
                dict(program='CHILD', path='REACHED', type='INTEGER', value=73),
            ])
            early_error = invalid in ('seed-index', 'missing-seed')
            error = {'missing-seed': 'Read of an uninitialized value', 'seed-index': 'PATH node index out of range',
                     'overlap': 'Service output/resource references must not overlap'}.get(invalid)
            self.assertEqual(result['status'], 'failed' if error else 'completed', result['error'])
            values = result['programs']['CHILD']['values']
            self.assertEqual((values['VISITS'], values['STATUS_VISITS'], values['FLAG_VISITS']),
                             (pauses, int(not early_error), int(not early_error)))
            nodes = [node['AMOUNT'] for node in values['TARGET']['nodes']]
            if error:
                self.assertIn(error, result['error']['message'])
                self.assertEqual((values['ANSWER'], nodes), (99, [5, 6]))
                return
            self.assertEqual(result['text_output'], ' 73')
            self.assertEqual(values['ANSWER'], status_values[supplied])
            expected_nodes = [98, 12] if copying else [5, 6]
            if status == 0 and not copying:
                expected_nodes.insert(0 if inserting else 2, expected[supplied])
            self.assertEqual(nodes, expected_nodes)
            self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional'),
                                        ('variable', 'CHILD', 'REACHED', 'conditional')])
            self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)

        for case, supplied in product(cases, (0, 1)):
            with self.subTest(case=case, supplied=supplied):
                run(case, supplied)
        for case, supplied, invalid in (
                ('append-node', 1, 'seed-index'), ('append-node', 0, 'missing-seed'),
                ('append-node', 0, 'overlap'), ('insert-bank', 1, 'insert-position')):
            with self.subTest(case=case, invalid=invalid):
                run(case, supplied, invalid=invalid)


    def test_path_services_keep_bounded_source_destination_and_status_references(self):
        main = """PROGRAM MAIN VAR status:INTEGER BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,status)
  {handoffs}
END MAIN"""
        child = """PROGRAM CHILD
TYPE item_t=STRUCTURE amount:INTEGER ENDSTRUCTURE
     route_t=PATH NODEDATA=item_t PATHHEADER=item_t
     code_t=STRUCTURE result_code:INTEGER ENDSTRUCTURE
VAR sources,targets:ARRAY[2] OF route_t replacement:route_t seed:item_t codes:ARRAY[2] OF code_t
    supplied,source_slot,target_slot,status_slot,status,visits,unused:INTEGER
ROUTINE pick_source:INTEGER VAR saved:INTEGER BEGIN
  saved=source_slot
  source_slot=99
  visits=visits+1
  PAUSE
  RETURN saved
END pick_source
ROUTINE pick_target:INTEGER VAR saved:INTEGER BEGIN
  saved=target_slot
  target_slot=99
  COPY_PATH(replacement,0,0,sources[2],status)
  visits=visits+1
  PAUSE
  RETURN saved
END pick_target
ROUTINE pick_status:INTEGER VAR saved:INTEGER BEGIN
  saved=status_slot
  status_slot=99
  target_slot=99
  seed.amount=811
  visits=visits+1
  PAUSE
  RETURN saved
END pick_status
BEGIN
  visits=0
  source_slot=(supplied AND 1)+1
  target_slot=(supplied AND 1)+{target_offset}
  status_slot={status_limit}-(supplied AND 1)
  codes[1].result_code=91
  codes[2].result_code=92
  sources[1].amount=7
  sources[2].amount=8
  targets[1].amount=1
  targets[2].amount=2
  replacement.amount=98
  seed.amount=17
  APPEND_NODE(sources[1],seed,status)
  seed.amount=41
  APPEND_NODE(sources[2],seed,status)
  seed.amount=88
  APPEND_NODE(replacement,seed,status)
  seed.amount=5
  APPEND_NODE(targets[1],seed,status)
  seed.amount=6
  APPEND_NODE(targets[2],seed,status)
  seed.amount=7
  APPEND_NODE(targets[2],seed,status)
  seed.amount=81
  {operation}
  IF (codes[1].result_code<>91) AND (codes[1].result_code<>0) AND (codes[1].result_code<>2) THEN
    WRITE(unused)
  ENDIF
  IF (codes[2].result_code<>92) AND (codes[2].result_code<>0) AND (codes[2].result_code<>2) THEN
    WRITE(unused)
  ENDIF
  IF visits<>{pauses} THEN WRITE(unused) ENDIF
END CHILD"""
        cases = {
            'copy': ('COPY_PATH(sources[pick_source()],0,0,targets[pick_target()],codes[pick_status()].result_code)', 3),
            'insert': ('INSERT_NODE(targets[pick_target()],1,seed,codes[pick_status()].result_code)', 2),
            'delete': ('DELETE_NODE(targets[pick_target()],2,codes[pick_status()].result_code)', 2),
            'append': ('visits=1 PAUSE APPEND_NODE(targets[target_slot],seed,codes[status_slot].result_code)', 1),
        }
        initial = [(1, [5]), (2, [6, 7])]
        expected = {
            'copy': [(7, [17]), (8, [41])],
            'insert': [(1, [81, 5]), (2, [81, 6, 7])],
            'delete': [(1, [5]), (2, [6])],
            'append': [(1, [5, 81]), (2, [6, 7, 81])],
        }

        def describe(path):
            return path['data']['AMOUNT'], [node['AMOUNT'] for node in path['nodes']]

        def run(case, supplied, *, target_offset=1, status_limit=2, error=None):
            operation, pauses = cases[case]
            if error:
                pauses = 2
            handoffs = '\n  '.join("WAIT FOR PAUSE PROGRAM[2] CONT_TASK('CHILD',status)" for _ in range(pauses))
            source = child.format(target_offset=target_offset, status_limit=status_limit,
                                  pauses=pauses, operation=operation)
            variables = [dict(program='CHILD', path='SUPPLIED', type='INTEGER', value=supplied)]
            report, result = self.prepare([('MAIN', main.format(handoffs=handoffs)), ('CHILD', source)],
                                          variables=variables)
            values = result['programs']['CHILD']['values']
            self.assertEqual(values['VISITS'], pauses)
            self.assertEqual(describe(values['SOURCES'][1]), (8, [41]) if case == 'append' else (98, [88]))
            self.assertEqual(values['SEED']['AMOUNT'], 81 if case == 'append' or target_offset == 2 else 811)
            targets = initial.copy()
            codes = [91, 92]
            if error:
                self.assertNotEqual(result['status'], 'completed')
                self.assertIn(error, str(result['error']))
            else:
                self.assertEqual(result['status'], 'completed', result['error'])
                targets[supplied] = expected[case][supplied]
                codes[1 - supplied] = 2 if case == 'delete' and supplied == 0 else 0
                self.assert_inputs(report, [('variable', 'CHILD', 'SUPPLIED', 'conditional')])
                self.assert_task_gaps(report, ['task-scheduling'] + ['task-wait', 'task-continuation'] * pauses)
            self.assertEqual([describe(path) for path in values['TARGETS']], targets)
            self.assertEqual([code['RESULT_CODE'] for code in values['CODES']], codes)

        for case in cases:
            for supplied in (0, 1):
                with self.subTest(case=case, supplied=supplied):
                    run(case, supplied)
        with self.subTest(reference='out-of-range destination'):
            run('copy', 1, target_offset=2, error='Array index 3')
        with self.subTest(reference='out-of-range status'):
            run('insert', 0, status_limit=3, error='Array index 3')

    def test_returned_queue_and_bank_write_binary_after_pausing_format(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR stream:FILE unused:INTEGER
ROUTINE make_queue:QUEUE_TYPE
VAR q:QUEUE_TYPE backing:ARRAY[2] OF INTEGER entry,s:INTEGER
BEGIN
  INIT_QUEUE(q)
  APPEND_QUEUE(23,q,backing,entry,s)
  PAUSE
  RETURN q
END make_queue
ROUTINE make_bank:ARRAY OF QUEUE_TYPE
VAR bank:ARRAY[2] OF QUEUE_TYPE backing:ARRAY[2] OF INTEGER entry,s:INTEGER
BEGIN
  INIT_QUEUE(bank[1])
  INIT_QUEUE(bank[2])
  APPEND_QUEUE(42,bank[2],backing,entry,s)
  PAUSE
  RETURN bank
END make_bank
ROUTINE byte_width:INTEGER
BEGIN
  PAUSE
  RETURN 2
END byte_width
BEGIN
  OPEN FILE stream('WB','out')
  WRITE stream(make_queue()::byte_width(),make_bank())
  IF GET_FILE_POS(stream)=6 THEN
    CLOSE FILE stream
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={})
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling']+['task-wait','task-continuation']*3)
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['context']['files'],{'out':{'hex':'17002a000000'}})

    def test_uninitialized_queue_result_overrides_saved_entries(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR target:QUEUE_TYPE backing:ARRAY[2] OF INTEGER entry,s,unused:INTEGER
ROUTINE empty_queue:QUEUE_TYPE
VAR local_queue:QUEUE_TYPE
BEGIN
  PAUSE
  RETURN local_queue
END empty_queue
BEGIN
  target=empty_queue()
  IF UNINIT(target) THEN
    INIT_QUEUE(target)
    APPEND_QUEUE(31,target,backing,entry,s)
    WRITE(entry)
  ELSE
    WRITE(unused)
  ENDIF
END CHILD
"""
        seed=dict(program='CHILD',path='TARGET',type=['QUEUE_TYPE'],
                  value=dict(initialized=True,sequence=7,entries=[[7,42]]))
        report,result=self.prepare([('MAIN',main),('CHILD',child)],variables=[seed])
        self.assert_inputs(report,[])
        self.assert_task_gaps(report,['task-scheduling','task-wait','task-continuation'])
        self.assertEqual(result['status'],'completed',result['error'])
        self.assertEqual(result['programs']['CHILD']['values']['TARGET']['entries'],[[1,31]])
        self.assertEqual(result['text_output'],' 1')

    def test_queue_assignment_replaces_entry_storage_held_by_pending_read(self):
        main="""PROGRAM MAIN
VAR s:INTEGER
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  WAIT FOR PAUSE PROGRAM[2]
  CONT_TASK('CHILD',s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR target,replacement:QUEUE_TYPE old_buf,new_buf:ARRAY[2] OF INTEGER
    stream:FILE first,entry,s:INTEGER
ROUTINE width:INTEGER
BEGIN
  target=replacement
  PAUSE
  RETURN 4
END width
BEGIN
  first=77
  INIT_QUEUE(target)
  APPEND_QUEUE(7,target,old_buf,entry,s)
  INIT_QUEUE(replacement)
  APPEND_QUEUE(7,replacement,new_buf,entry,s)
  OPEN FILE stream('RB','in')
  READ stream(first,target::width())
  PAUSE
END CHILD
"""
        report,result=self.prepare([('MAIN',main),('CHILD',child)],files={'in':{'hex':'090000002a000000'}})
        self.assertIn('condition-source',[row['code'] for row in report['unresolved']])
        self.assertEqual(result['status'],'failed')
        self.assertIn('Queue READ capture changed',result['error']['message'])
        values=result['programs']['CHILD']['values']
        self.assertEqual((values['FIRST'],values['STREAM']['position']),(77,0))
        self.assertEqual(values['TARGET']['entries'],[[1,7]])

    def test_request_status_is_not_reused_as_prelaunch_task_number(self):
        main="""PROGRAM MAIN
VAR task_no,s:INTEGER text:STRING[8]
BEGIN
  task_no=2
  RUN_TASK('CHILD',0,FALSE,FALSE,0,task_no)
  WAIT FOR PAUSE PROGRAM[task_no]
  GET_TPE_STR_REG(1,text,s)
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        codes=[row['code'] for row in report['unresolved']]
        self.assertIn('condition-source',codes)
        self.assertIn('teach-handle',codes)

    def test_shared_service_between_launch_and_wait_stays_conservative(self):
        main="""PROGRAM MAIN
VAR s:INTEGER text:STRING[8]
BEGIN
  RUN_TASK('CHILD',0,FALSE,FALSE,0,s)
  GET_TPE_STR_REG(1,text,s)
  WAIT FOR PAUSE PROGRAM[2]
END MAIN
"""
        child="""PROGRAM CHILD
VAR h,s:INTEGER
BEGIN
  OPEN_TPE('Shared',TPE_RDACC,TPE_ALLREJ,h,s)
  PAUSE
END CHILD
"""
        report,_=self.prepare([('MAIN',main),('CHILD',child)],replay=False)
        codes=[row['code'] for row in report['unresolved']]
        self.assertIn('condition-source',codes)
        self.assertIn('teach-register',codes)
