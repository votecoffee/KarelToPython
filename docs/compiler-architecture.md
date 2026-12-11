# Compiler architecture

`karel2py.translate` delegates to `compiler.py`, which expands includes,
coordinates the compiler passes, and attaches source origins and the checked
input-discovery contract to the result.

| Stage | Modules | Interface |
| --- | --- | --- |
| Syntax | `lexer.py`, `parser.py`, `syntax.py` | `Parser.parse()` returns a source AST. The linked-project loader uses the same parser for declaration discovery. |
| Declaration analysis | `declarations.py`, `compiler_language.py` | `DeclarationPasses` checks declaration names and resolves type schemas. |
| Constant analysis | `constant_analysis.py` | Evaluates scoped scalar expressions and bounded built-ins. An iterative dependency walk folds constants before their values enter schemas and generated code. |
| Named TYPE analysis | `named_type_analysis.py`, `declaration_dependencies.py` | Resolves named schemas, preserves ARRAY and STRUCTURE identity, and checks expanded leaf count and depth. TYPE and CONST share the iterative dependency walk. |
| ARRAY schemas | `array_schema_analysis.py` | Resolves storage, formal parameters, and results with their own dimension and capacity rules. Applies explicit wildcard sizes to direct global VAR declarations. |
| Source normalization | `source_normalization.py`, `using_analysis.py` | Joins adjacent ARRAY subscript groups, resolves lexical USING fields, and rewrites bare function values into calls. |
| Routine declarations | `routine_declarations.py` | Registers routine results, resolves parameter schemas in module scope, and checks local names and constants before resolving local storage. |
| Routine effects | `routine_effects.py`, `retained_aliases.py` | Collects direct effects and propagates them through routine calls. Records retained writable aliases used by the FOR storage checks. |
| Type queries | `type_checking.py` | `TypeQueries` inspects schemas, resolves scoped references and FILE prefixes, and checks storage for BYNAME and service operands. Declaration analysis and lowering share these queries. |
| Operators | `operator_types.py`, `operator_codegen.py` | Type rules check operand schemas. Operator generation applies source order, Boolean short-circuiting, and vector and pose capture. |
| Call analysis | `call_analysis.py` | Plans routine arguments and results, including conversion, storage, and collection rules. Validates bindings and protected counter use, resolves service signatures, and checks PATH node compatibility. |
| SELECT | `select_analysis.py`, `select_codegen.py` | `check_select()` returns a checked selector and typed CASE rows in source order. The shared generator emits the match and uses the control-flow engine to emit each branch. |
| Control flow | `control_flow.py`, `flow_codegen.py` | `validate_labels()` checks scope entry and `FlowGraph` builds dispatch nodes. `ControlFlowLowering.emit_body()` emits the validated body, its source checkpoints, and FOR scope cleanup. |
| Loop and USING generation | `loop_analysis.py`, `loop_codegen.py`, `using_codegen.py` | Checks FOR counter ownership and schema. Both control-flow engines share counter initialization, inclusive range generation, and USING entry capture. |
| Expression generation | `expression_codegen.py`, `python_codegen.py` | `ExpressionLowering` lowers expression values. `Emitter.emit()` drives validation and emits Python. |
| Storage and subscripts | `reference_codegen.py` | Emits storage loads, writable references, checked subscripts, and borrowed FILE prefixes. Keeps copied ARRAY prefixes and captured targets distinct. |
| Program generation | `program_codegen.py`, `program_cli_codegen.py` | Emits class metadata, runtime state construction, synchronous and cooperative entry points, and the standalone CLI for supplied adapters. |
| Routine generation | `routine_codegen.py` | Emits routine frames, captures arguments in source order, and emits calls and checked RETURN values. |
| Assignment | `assignment_analysis.py`, `assignment_codegen.py`, `schema_conversion.py` | Checks declared or concrete receiver schemas and emits scalar, ARRAY prefix, and collection writes. Assignments and routines share conversion selection with distinct ARRAY policies. |
| Robot system access | `robot_system_analysis.py`, `robot_system_codegen.py` | Checks writable pose paths and source schemas. Emits system reads and captures write values before frame/tool selectors. |
| Statement I/O | `io_plan.py`, `statement_io_analysis.py`, `statement_io_codegen.py` | Shares ordered READ destinations, WRITE values, formats, and record breaks with input discovery. Checks I/O formats and emits FILE capture, transfer, lifecycle, and cancellation calls. |
| Statement timing | `timing_codegen.py` | Checks and emits DELAY, WAIT, and PULSE using the existing scheduler and polling calls. |
| Built-in functions | `builtin_codegen.py` | Emits checked scalar and geometry operands, initialization queries, ARRAY lengths, and microsecond timer calls. |
| Typed output procedures | `output_procedure_codegen.py` | Checks writable outputs and emits conversion, register, joint, and UNPOS procedures with their existing reference and capture rules. |
| Call dispatch | `function_codegen.py`, `procedure_codegen.py` | Selects function and procedure lowering using the active source mode and routine namespace. |
| Schema conversion generation | `conversion_codegen.py` | Shares direct conversion calls and emits CONFIG word, PATH layout, and routine interface conversions from checked schemas. |
| Motion | `motion_analysis.py`, `motion_codegen.py` | Checks motion operand types and PATH selectors. Captures settings, operands, and local callbacks for the offline runtime. |
| Task control | `task_codegen.py` | Lowers local and addressed task transitions, ABORT, and event/semaphore signals with the existing scheduler checkpoints. |
| Conditions and timers | `handler_analysis.py`, `handler_codegen.py` | Validates handler actions and timer storage, checks asynchronous FOR counter writes, and emits EVAL and USING captures for condition and motion callbacks. |
| Service generation | `service_codegen.py` | Lowers storage references, bounded ARRAY operands, and captured values in source order. Records checked signatures in the input contract for discovery. |
| Reports | `call_reporting.py`, `report_base.py`, `report_services.py`, `report_language.py`, `report_interfaces.py`, `reporting.py` | Call reporting records argument binding and conversions as the call is lowered. Report builders collect this evidence and describe the policies applied to the translation. |

Relative geometry checks still use scoped frame rules. For routine arguments,
`RoutineArgumentPlan` carries the bound schema, passing mode, conversion, and
deferred ARRAY and STRING forwarding checks. The emitter supplies the operand
schema and whether the selected reference touches an active FOR counter.
BYNAME validation preserves source order across the program, path, and entry
operands. FILE prefix emission uses the selected schema from type queries.
Collection capture plans indicate whether to convert a PATH layout or copy
the existing logical value. Lowering emits the runtime calls in source order.
The reporting module records the chosen bindings, conversions, forwarding
guards, and source locations. `RoutineResultPlan` carries the declared
result, operand schema, and conversion. RETURN analysis checks ARRAY source
shape and identity before generation emits an independent result.
`AssignmentPlan` records the source and destination schemas and the conversion
to emit. Anonymous ARRAY formals and prefixes can check against the concrete
receiver at runtime. Pythonic assignment lowering captures the source value
before evaluating destination selectors, including when an ARRAY result is
assigned through a routine formal. System pose writes use the same ordering
with separately checked frame/tool selectors. READ and WRITE retain separate
capture and publication steps for scalar and aggregate data.
FOR lowering initializes the captured counter before evaluating the final
bound. Structured loops clear it on exit, and labelled bodies track it in the
dispatcher scope stack. USING entry generation consumes the capture kinds
recorded by declaration analysis and uses the shared PATH node type query.
Constant analysis folds each declaration after its dependencies and preserves
source declaration order for the generated values. Dependency and fold order
are recorded separately. Both declaration checks and schema expressions use
the same scalar evaluator. Named TYPE declarations use the same dependency
walk, with separate checks for predefined structures, missing types, and
recursive schema limits.
ARRAY storage resolution applies explicit context only to direct global
wildcards. Parameter schemas retain the fixed dimensions and defer unknown
dimensions to caller storage. Routine results preserve declared named ARRAY
identity and check anonymous shape constraints separately.
Routine declaration validation runs after module declarations. It registers
result schemas first, then checks each routine's parameters before entering
its local scope. Local constants can define local storage bounds.
ARRAY subscript normalization runs before receiver typing. After declarations
are resolved, USING normalization binds the enclosing fields and checks selector
schemas, including selectors that are bare function values. The general bare
function pass then resolves remaining value positions.
Routine effect propagation runs after source reference normalization. It keeps
timer-formal writes alongside ordinary parameter and global writes. Retained
alias checks use those effects and the reference-binding rules to identify
private USING roots, borrowed timer roots, and PATH roots that may still be
writable after a routine returns.
Program setup emits the checked schemas and runtime constructor before routine
frames and the program body. Source checkpoints and local counter roots are
emitted after the bodies have been checked. The standalone CLI adds options
from the features discovered during generation.
Keep label validation independent of Python emission. The report modules are
applied in order because later policies extend earlier entries.

Generated FILE calls still use the runtime interface. `file_io.py` owns the
FILE descriptor, binary field plans and finite READ publication. `extended.py`
provides service bindings and dispatch, and `communications.py` owns pending
cooperative stream operations.

READ and WRITE planning is independent of the enclosing block. The compiler
and input discovery use the same source order for destinations, values,
format expressions, and `CR` markers. The input contract records which
operands require PATH header or range capture. Contracts from earlier builds
infer those selections from their saved AST. Each WRITE captures the value
before evaluating its formats. Both modes publish the prepared transfer
after the whole batch passes its checks. Concrete and abstract reads also
share the binary field planner and the expansion of `CR` positions after
aggregate captures.

Discovery executes admitted child branches with the same statement executor
it uses for checked entry bodies. A feasible path can carry its own next
statement, loop state, `USING` binding, and procedure frame to a synchronized
pause. A direct integral result can return to a captured WRITE value or
format, or to a READ format with ordinary captured references. The handoff
refreshes shared state before each path continues. A claimed wait requires
a pause on every feasible path.

Numeric-register lowering, callback counter checks, routine effect analysis,
and discovery use one signature table for argument roles and types. The input
contract preserves the checked signatures for numeric registers and generic
services, including string registers and indirect ports. Discovery uses the
same order in entry bodies, loops, and synchronized child slices. A pending
bank call retains the arguments it already evaluated when an input routine
pauses. The signature admits checked STRING, REAL, and BOOLEAN inputs
alongside integral ones. The shared numeric and string banks carry their
latest values and numeric type tags across the synchronized handoff.

The compiler and runtime use one signature table for QUEUE_TYPE procedures.
Queue and bank calls share discovery's operand capture loop. Bounded
continuations retain already sampled values and references when an integral
function pauses inside an expression or an ordinary service output subscript.
The resumed call checks the selected storage before publishing its effects.

Named FILE calls use the same capture loop and a shared checked signature
table. A STRING or BOOLEAN argument routine can pause across a handoff
while the call retains earlier file names, patterns, and handles. File
operations validate the completed arguments before publishing a directory
page, comparison report, or batch mutation.

FILE handle procedures share the service operand capture step and retain
the selected descriptor while later inputs or writable outputs pause.
Discovery checks cursor operations against the descriptor after argument
capture. The compiler records the supplied operands of `SET_FILE_ATR`
and discovery also accepts earlier contracts that include its defaulted
value slot. Runtime and discovery share that default. The compiler and
discovery also share the OPEN FILE operand order. A branch pause in a FILE
array index retains the pending selection. A later pause in the access mode
or filename keeps the selected handle and any arguments already evaluated.

COPY_PATH, APPEND_NODE, INSERT_NODE, and DELETE_NODE share a staged frame
that follows the compiler's checked operand roles. Resumed calls retain
captured PATH values, bounds, node seeds, and status addresses in source
order. COPY_PATH retains a raw source descriptor if a later routine replaces
it. A PATH returned by a routine keeps its captured value while the
destination is selected.

GET_VAR and SET_VAR use the service capture loop in a synchronous entry
task, including pinned routines called by FILE selectors. Both discovery
paths use the same named lookup, overlap checks, conversion, and status
publication. SET_VAR captures source data before evaluating the status
reference. Array prefix transfers read the required cells from that
snapshot and retain the unused destination tail. Checked child pauses
exchange declared scalar globals and bounded regions of fixed arrays and
user records. A region can be a scalar member, a whole ordinary aggregate,
or an array prefix. Its scalar footprint must fit the shared-storage
analysis budget. The analyzer copies checked container facts with their
cells. The named storage pass reserves possible addresses from bounded STRING
expressions. It follows copies, concatenations, and arguments and returns
across checked routine signatures. Address discovery and both evaluation
paths use the same Pythonic runtime operators and built-ins to fold bounded
integer and string choices. Integer results can feed a string built-in
before a named transfer, including results returned from a linked routine.
A named service can finish separately on each checked return path,
keeping the selected address and effects together.
Unrestricted values remain unresolved. Named PATH headers and nodes
exchange proven record and field facts when saved positions are stable.
Whole named PATH copies share the complete layout and record facts of
a standalone PATH, a fixed PATH array, or a bounded prefix of that array.
Each prefix checks the containing bank and publishes only its selected cells.
The transfer uses the
same layout validation, numeric conversion, and status logic, including
for uninitialized fields. Changing a layout while its record is borrowed
leaves the resume unresolved.
Field-only PATH handoffs still require stable positions and tracked writes.
Named QUEUE_TYPE copies, fixed queue arrays, and bounded prefixes share
logical queue facts. The transfer snapshots entries and sequence state,
then publishes a fresh receiver without a backing array association.
Prefix checks include neighboring cells in the containing component.
When replacement branches disagree on a queue, discovery keeps that queue
unresolved across the pause.
Equivalent index spellings share cell facts while the variable-entry cache
keeps the program's requested spelling. A shared access between the
request and its pause wait leaves the ordering unresolved, as does a parent
write to an untracked child member.

For behavior-preserving moves, compare generated Python, diagnostics, source
maps, and report content at a fixed version. Run the tests for the affected
passes and the authored examples that exercise their interfaces. Runtime and
extended service decomposition can follow their existing ownership boundaries
in separate changes.
