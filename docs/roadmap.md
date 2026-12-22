# Roadmap

Functional Pythonic conversion remains the implementation priority. The
compiler now separates parsing, schema validation, control-flow analysis, and
Python generation. Remaining Pythonic source forms and offline overloads take
priority. See the [coverage backlog](unsupported.md) for gaps by feature.
Strict compatibility follows functional coverage.
Current behavior and restrictions are documented in the [support guide](language-support.md)
and [desktop guide](desktop.md).

## Compiler decomposition

The first extraction separates parsing, AST data, declaration analysis, type
queries, control-flow validation and lowering, Python generation, and reports.
Unary and binary operator rules return schemas independently of emission.
SELECT checking returns typed CASE rows before dispatch generation. Call
analysis checks routine binding plans, BYNAME operands, collection capture,
and service operand schemas. Scoped type queries identify borrowable FILE
prefixes and check service storage. Routine and service generation have dedicated
modules. Routine argument and result plans share conversion selection while
keeping their distinct ARRAY and collection checks. Assignment analysis and
generation now cover ordinary writes, ARRAY prefixes, collection copies, and
routine result receivers. Robot system access and staged READ and WRITE have
dedicated analysis and generation modules. Motion and task-control lowering
now have their own modules. Condition handlers and connected timers share
dedicated compiler modules for capture, storage checks, and lowering. Both
control-flow engines share FOR counter checks, bound emission, and USING
entry capture. Dedicated control-flow and SELECT generators handle label
dispatch, CASE emission, and FOR scope unwinding. The FOR storage module shares
owned-root validation, argument overlap, and timer checks for ordinary data and
PATH counters. Routine effect propagation
and retained-alias analysis run after source normalization. ARRAY subscript,
bare routine call, and USING reference normalization have dedicated modules.
Constant evaluation and dependency ordering have their own compiler module.
Named TYPE resolution checks expanded schema size and depth and shares the
dependency walk with CONST. ARRAY storage, parameter, and result schemas
have a dedicated resolver. Routine interface and local scope validation run
after module declarations. Program initialization, execution entry points,
and standalone CLI bindings have dedicated generators. Procedure dispatch,
FILE operations, and timing statements are owned by their generators.
Built-in function and typed output procedure generation are also separate.
Storage references, subscript checks, and ARRAY prefix lowering have a
dedicated generator, as do unary, binary, and relative pose operators.
Function-call dispatch and shared schema conversions have dedicated modules.
`file_io.py` now owns FILE descriptors, portable field formats, PATH
record selection and finite READ execution. READ uses one plan for ordered
destinations, format operands, and record breaks across Python lowering and
input discovery. The compiler records its checked PATH selections in the
input contract. Discovery runs supported branch paths to their actual
synchronized pause, including scalar-only branches and procedure frames.
WRITE now shares its ordered values, formats, and record breaks with
discovery. Both transfers use the compiler's checked PATH capture choice.
Pending READ and WRITE operands carry direct integral function results
through branch pauses. Typed register and indirect port calls now share
their checked input and output roles with discovery. Synchronized child
slices exchange numeric and string register state with the parent.
Queue, bank, and named FILE calls share staged argument capture. Checked
pauses can resume integral calls nested in expressions and ordinary service
output subscripts, and STRING or BOOLEAN arguments to named FILE services.
FILE handle procedures share operand capture and keep their selected
descriptor across pauses in later inputs or outputs. The checked OPEN
FILE plan can resume its receiver index, mode, or filename. STRING, REAL,
and BOOLEAN arguments to the checked register and indirect port calls
can also resume from branch pauses. COPY_PATH and node edits use one
checked capture path for PATH operands, bounds, seeds, status references,
and conversion flags. They follow bounded indices and ranges across pauses
and keep PATH sources or node seeds selected from detached results.
Live PATH bank sources and destinations and integer status outputs in
ordinary arrays share staged reference selection with FILE operands.
Queue procedures use that selection for queue cells, backing and copy rows,
and integer outputs that are resolved across child pauses.
Register, port, and named variable transfers share that bounded selection
for ordinary array references, including output fields and SET_VAR sources.
GET_VAR destinations and SET_VAR source snapshots also follow bounded cells
and row selections in live PATH and queue banks.
GET_VAR and SET_VAR use checked operand capture in
synchronous entry flow and linked FILE selector routines. Synchronized
child slices exchange declared scalar slots and bounded ordinary records
and arrays, along with the variable-entry cache. Named array prefixes
preserve their unused destination cells. Address discovery accepts literal
strings, declared string constants, and bounded names assembled through
STRING copies and concatenation in checked flow, including values passed
to or returned from routines with matching linked signatures. The completed
call uses its captured owner and path to apply each feasible transfer.
Bounded calls to SUB_STR, STR_LEN, INDEX, CHR, and ORD can compute
addresses from checked integer calculations, including return values
from linked routines. Synchronized transfers also share named PATH headers
and nodes, including records in fixed PATH arrays, when saved storage and
record positions are proven. Whole named PATH copies carry their layouts
and record facts across synchronized pauses. This includes fixed PATH
arrays and bounded prefixes, numeric field conversions, and copies with
uninitialized fields. Replacing a layout during a suspended record borrow
leaves resume unresolved. Named QUEUE_TYPE values, fixed queue arrays, and
bounded prefixes carry entry IDs and initialization state across synchronized
pauses. A prefix copy checks the containing bank and releases backing array
associations only for the selected receiver cells. SET_VAR captures checked
PATH and queue routine results, including cells selected from returned
collection arrays. The call holds the captured value while later status
selectors run or pause. PATH and queue producers and subscripts of returned
collection arrays can pause in bounded branches and resume with their
transfer still pending. Assignments and PATH_LEN, NODE_SIZE, and queue
UNINIT queries share this checked selection. ARRAY_LEN follows bounded
prefixes of returned arrays and bounded dimension expressions across pauses.
PATH_LEN, NODE_SIZE, and queue UNINIT also follow bounded live bank cells,
and ARRAY_LEN does the same for live prefixes without reading their elements.
PATH_LEN and ARRAY_LEN results can select FILE, queue, and PATH bank cells
while later indexes pause.
Routine calls can use those bounded selections for private value arguments
and writable references to scalar and aggregate result cells while later
arguments pause. Scalar references retain initialization and STRING capacity.
Bounded ordinary array arguments can also keep scalar and record references
and private array rows through selector and argument pauses in linked calls.
Bounded selectors can also return ordinary records or array rows. A returned
copy survives later assignment subscripts or arguments, including when another
routine forwards the result.
Nested fields of returned records and PATH headers or nodes reuse these
bounded selections for references, scalar reads, and `UNINIT`.
Bounded subscripts can also select a record from a direct or forwarded PATH
result while later operands pause.
WRITE can resume a branched PATH or queue producer and keep its returned
snapshot through bounded range and format evaluation.
Matching detached queue layouts keep their entry IDs after the branches join.
A child resuming from the
same handoff can recover its branch's queue payloads while the caller still
holds the same queue snapshot. Replacing a queue or an array cell makes the
child use the new value for that cell. When initialized detached queues have
different entry layouts, the caller can use UNINIT or copy the queue through
GET_VAR and SET_VAR. This includes bounded banks and array prefixes. Copies retain
initialization, status and a bound on entry count. If only some branches
initialize a cell, UNINIT keeps both outcomes and a copy can return
either 0 or 12311. A cell known to be uninitialized makes its containing
copy return 12311. Checked caller and child segments preserve these queue
snapshots through assignments, private routine calls, and selected result
cells. Copies made in different branches can join when they came from
the same paused snapshot. A resumed child recovers its branch's entries
from such copies, including across a synchronized handoff through another
child. Replacing the copy makes the child use the replacement. Entry operations
such as GET_QUEUE and queue WRITE still require proven entries.
Caller analysis follows requests with a proven numbered pause wait in the
same block or after leaving a statically selected IF or SELECT arm. This
also works inside a bounded loop or a pinned routine when the path to the
wait stays inside that loop body or routine. A common numbered wait can
observe a child parked at entry by every feasible arm, including a child
launched in a routine that has returned. Repeated waits retain a synchronized
in-body pause and its continuation, including after a handoff to another
child. Bounded arithmetic, array lookups, and read-only routines can select
a task for a later wait when every result identifies a proven current pause.
An initial computed wait uses the caller's status and assignment effects
before the wait, and requires one stable result matching the requested task.
Checked assignments to private scalars, array cells, and record fields carry
correlated values through the wait. Private IF and SELECT branches can prepare
the number when all reachable assignments agree on the requested child.
Bounded private FOR, WHILE, and REPEAT loops can also prepare the wait.
FOR captures a private integral scalar, array cell, or record field before
evaluating the bounds and clears that cell even when the loop has no
iterations. REPEAT evaluates checked scalar EVAL captures after the first
body and retains them for that activation. Aggregate or unproved captures,
shared storage accesses, and loops beyond the iteration budget still require
review. Preparation inside checked local and linked procedures can set the
wait number through a writable parameter bound to ordinary private storage.
A caller's wait can synchronize a launch or resume in a local or linked
procedure after implicit or explicit procedure returns. Discovery checks
preparation on both sides of each return in its original scope. Checked
scalar function results can feed assignments, IF tests, SELECT selectors,
and CASE labels before a common caller wait or a wait inside the selected
IF or SELECT arm. Standalone launches and resumes can also reach nested
arms or an arm in a caller after a checked procedure returns. A branch
wait requires every feasible path to reach the same statement for the
same child. SELECT retains the captured
selector and earlier known labels, and checks later labels even after a
match. Checked child tasks can also retain a bounded CASE label result
returned after a pause and follow the possible first matches through later
labels and arm bodies. Calls in scalar EVAL captures inside a pause-wait
selector can launch or resume the child once per wait activation. A separate
request can also synchronize with a later wait whose captures and live
selector can be proved read-only. Explicit returns can unwind loops and
clear private FOR counters before a caller waits. A wait can also follow
the final known FOR iteration or a checked WHILE or REPEAT exit test.
Discovery can also reach a pause wait inside a newly entered loop. It
preserves the iteration, the captured FOR counter and bounds, and any
REPEAT EVAL samples already taken. Ambiguous loop state before the same
wait remains unresolved.
Discovery can enter or leave a USING scope over a borrowed record or
private computed copy before a pause wait. Borrowed captures include live
private PATH headers and nodes. Computed captures include checked record
builders, VEC and POS values, and headers or selected nodes from private
PATH results. Editable constructor inputs can carry proven component ranges,
CONFIG turns, and external axes. APPROACH and ORIENT project checked pose
axes, and UNPOS can extract a captured pose into disjoint private outputs.
INV, FRAME, MIRROR, and pose composition carry common results from checked
finite combinations. Inversion and composition also preserve editable
coordinates through a fixed rotation and offset when each affected
coordinate is a signed copy or its bounds prove the arithmetic finite. FRAME
preserves an editable explicit origin with known defining points.
Builders can edit their own PATH storage and convert compatible layouts without
a robot model. Unchanged fields can remain
editable. Changed fields can use known values, finite choices, bounded
integer or REAL ranges, and initialized STRING data with a different capacity.
Scalar assignments, private arguments, and returns carry proven REAL-to-integral
ranges. Selected math builtins preserve bounds through scalar calculations
that feed private PATH data and pause guards.
Checked scalar returns also carry bounds from local and linked launch or resume
routines through caller assignments, branches, loops, and EVAL. The wait must
still resolve to the same pause site and task on all checked paths.
Staged aggregate arguments, returns, and assignments can preserve checked
editable fields through child pauses. Numeric narrowing uses the captured
range, STRING conversion keeps the receiver capacity, and known missing fields
remain missing when the conversion permits them.
Checked UNINIT queries follow selected built-in records, joints, and scalar
fields through pauses in linked results and subscripts. File guards split
proven REAL ranges from converted fields and preserve feasible bounds
across pauses. Checked selectors can track several FILE elements when each
index maps back to a proven REAL range through a rounding or narrowing operation.
Joint conversions preserve editable axes and require known zero for dropped
axes. Cartesian conversions carry editable translation, checked CONFIG, and
Euler angles from XYZWPR and XYZWPREXT. Small sets of Euler choices carry
converted orientation facts into guards. POSITION conversions can also carry
validated bases across branches and round-trip through PATH records.
Local record and array assignments, by-value arguments, and returns share
the PATH conversion checks. They preserve the receiver layout when the
logical dimensions agree and retain proof for independent editable fields.
User-defined records can convert to and from compatible built-in records.
POSITION destinations require complete data and a validated basis, and
CONFIG checks initialized turns in both directions.
CONFIG word decoding carries proven
flags and turn choices through wait guards. Encoding carries editable data
to INTEGER, BYTE, and SHORT when bounds guarantee initialized storage.
The same conversion checks apply at assignment, by-value argument, and
return boundaries. A wait inside the
scope retains its binding for the rest of the block. Early returns
restore enclosing bindings. Writes to caller storage, model-backed
conversions, unproved source values, detached records, shared or
unresolved PATH topology, resource-bearing bindings, and shared accesses
while the child runs still require review.
A terminal resume can also complete through nested procedure returns.
At a statement boundary,
whole PATH replacements with the same header identity and node count can
be joined by node position. Reads retain the node facts common to the branches.
When replacements contain different node counts, PATH_LEN retains the
possible lengths across synchronized handoffs. Integer comparisons can
rule out branches outside those choices. A child resuming from the same
handoff can recover its branch's exact records whether the shared state
holds a single layout or several possible lengths. A caller write to
the PATH invalidates that recovery and the child uses the current shared
state. The resume also refreshes other shared storage from the caller.
Caller record lookups still require proven positions, and live record
references still require review.
Extend handoff tracking to model-backed conversions and additional
resource-backed aggregates.
Continue extracting service
families from `runtime.py` and
`extended.py` behind their existing runtime interfaces with focused
regressions. See
[compiler architecture](compiler-architecture.md).

## Python runner and parameter editor

The [desktop runner](desktop.md#discover-inputs-and-run-python) and CLI share
standalone run documents. The desktop lists discovered input paths and source
locations, validates scalar and structured edits, and runs the selected Python
with cancellation and saved results. The field editor covers shaped data and
explicitly grouped position registers. Both entry points can carry compatible
inputs to a new document on refresh.

The desktop and CLI create pinned linked runs with an explicit entry and module
order. Both prepare owner-qualified input templates, and the desktop edits
discovered scalar and structured inputs and shows each saved program snapshot.
Input saves check the document revision and module pins and keep prior results.
Discovery follows synchronous linked calls, known child task bodies, and
global and motion-local condition callbacks. Child and scan-time reads are
conditional. Linked discovery follows known paused entries and explicit
child pauses at the top level, in known `IF` and `SELECT` arms, and in
bounded `FOR`, `WHILE`, and `REPEAT` iterations. A child can retain an
integral `FOR` counter in an owned variable, ordinary ARRAY cell, STRUCTURE
field, or known PATH header or node field. Bounded counter selectors retain
their captured cell through later bound and body pauses. This includes
multidimensional ordinary arrays, nested array fields, and PATH banks. Saved
contexts support discovery and edits of multidimensional ARRAY fields inside
PATH headers and nodes,
including selected rows and planes. `USING` retains borrowed and private
records across pauses and nested scopes. Bounded pausing selectors can bind
nested records reached through ordinary multidimensional arrays or array
fields, and records from live and returned PATHs. Direct PATH selections
keep their records through known edits and `COPY_PATH` replacement. Bindings from forwarded
whole-record formals follow the captured slot. Scalar reads, assignment
targets, and `UNINIT` share bounded ordinary array selection, including
multidimensional record arrays and nested array fields.
Remaining discovery work includes preserving relationships between subscripts
returned from separate pauses when intervening writes leave those relationships intact.
`ARRAY_LEN` can feed a `FOR` bound while selectors or dimensions pause.
Bounded array reads and `UNINIT` can feed live loop tests. `REPEAT` can also
capture ordinary records and array rows through pausing selectors or
pinned routine results. Later captures and live tests see the private
snapshots, including missing fields. Bounded resource-array selectors can
also pause while capturing live FILE descriptors or private PATH and queue
contents.
Procedure calls, scalar expressions, and ordinary aggregate
arguments can retain nested frames across pauses, including calls to pinned
linked modules. Ordinary aggregate results can feed another call, console
`WRITE`, an assignment, or a field or array selection. Checked data conversions
follow the declared argument, return, or concrete ARRAY receiver schema.
Ordinary ARRAY subscripts, pure scalar built-ins, `ARRAY_LEN`, and console
`WRITE` keep evaluated operands across a pause. Bounded ordinary record and
row selectors can supply console, text-file, and binary-file output. A
selected aggregate is captured before any later format pauses. Console output
includes bounded PATH transfers and source-initialized queue entries. PATH and queue
ARRAY selectors and PATH bounds can pause before the output captures its
records or entries. Queue calls retain evaluated operands through pauses and
track edits, removals, and copies, including entry IDs and partial output writes.
Linked entries also follow checked queue operations without a FILE backend.
Editable INTEGER payloads retain their positions and queue IDs through
insertion, modification, copy, and retrieval. An editable `MODIFY_QUEUE`
selector keeps per-entry value facts and ordered IDs without enumerating its
matches. Discovery uses BYTE and SHORT limits for entry ID edits. It tracks
guaranteed and conditional `COPY_QUEUE` writes when many start positions are
possible from known choices, editable BYTE controls, or signed values with
nonnegative ranges proved by expressions or checked `IF` guards. The synchronous
entry model follows short-circuit Boolean guards, including equality tests,
into pinned routines and retains compatible queue state across the join.
Checked `SELECT` follows queue and memory FILE cases with editable selectors
and fixed or computed labels. It handles wide integer ranges as intervals,
preserves selector capture before label effects, and keeps first-match order
and conditional inputs.
Synchronous branch joins retain compatible memory FILE contents for checked
reads, copies, seeks, and overwrites. Binary reads can use a shared prefix
across different lengths. Text reads keep values when all versions validate
and advance to the same cursor.
Predefined memory FILE aliases and declared FILE cells support text and binary
output in checked child slices. Declaration-based OPEN captures the receiver
before its mode and name. Attribute, seek, and availability calls retain
the selected descriptor and completed operands across pauses. Direct scalar
FILE and FILE ARRAY parameters keep their original cells through pinned
routine calls and forwarding, including borrowed rows and planes.
Text and binary reads from memory files can capture scalar and ordinary
aggregate destinations and update the cursor across pauses. Bounded byte
ranges track published bytes through overwrites, truncation, and reopen.
Fixed-width binary writes from editable scalars retain cursor and size
facts, mask the affected bytes, and preserve neighboring known ranges.
Checked aggregate writes also capture fixed-width editable fields in ordinary
arrays, records, PATH records, and queue entries before format calls.
Reads with a matching scalar format can initialize their destinations from
intact editable fields and continue tracking the cursor. Reads can also use
a known range in a large file or recover a range after a later overwrite. Memory file copies, renames and deletions track status and update
the names visible to later opens, including checked wildcard batches. Copies
and renames retain the original saved byte dependency. Memory `FILE_LIST`
uses the live namespace for pages in formats 0 through 4, preserving
unused output cells and captured ARRAY rows across pauses. RD/FR moves and
ASCII `PRINT_FILE` use the current memory namespace. `COMPARE_FILE` tracks
the report, count, and cursor for known program-written sources. For
editable binary sources, discovery uses a capacity proof, retains the fixed
report header and unaffected ranges, and tracks file size bounds for later
seeks, fixed-width reads, and writes. Editable report fields and end-relative
operations with uncertain offsets remain open.
PATH reads cover whole PATHs, headers, nodes, ordered ranges, and bank
selections with scalar, vector, joint, configuration, and pose fields.
Checked memory FILE reads share execution's CONFIG and POSITION validation,
including batches with multiple positions. Idle cancellation on open memory
FILEs preserves the descriptor and cursor through bounded child execution.
Pinned calls preserve borrowed PATHs and bank components. Whole node and
header arguments retain their slots through pausing calls and later operands,
including bounded direct and bank record indexes. Field arguments retain
the selected records. A forwarded vacant node slot can be used again when
its original list grows. Bounded node and header value arguments preserve
private record snapshots, including uninitialized fields, through later
pauses and in calls that mix values with live references. Grouped storage
and flat slices keep private snapshots for matching schemas. PATH count and
bank shape queries use the selected storage.
Bounded selectors bind live PATH and queue cells and declared rows in pinned
calls, retaining those references across pauses in selectors and later arguments.
The same selection can snapshot a PATH or queue cell or a flat bank prefix
for a value argument before later operands modify the live storage.
Calls can retain both live collection references and private collection
values across the same pause, in either argument order.
PATH assignment and same-schema `COPY_PATH` retain their respective
snapshots and descriptors across pauses. PATH and queue assignments follow
bounded selections on both sides and preserve the source copy while the
destination selector pauses. Bounded PATH `WRITE` follows
descriptors replaced while its bounds run. Bounded direct PATH subscripts
retain the loaded descriptor for field reads and `UNINIT` across pauses.
Record selection follows in-place node edits and checks the original list
when a checked `COPY_PATH` replaces the descriptor.
Bounded live PATH bank indexes also reach scalar header and node fields,
including chained accesses normalized to comma indexes.
Bounded indexes into ordinary ARRAY fields of headers and nodes keep the
selected record across pauses, including known deletion, PATH replacement,
and in-place ARRAY edits. This also works after bounded bank selection.
Scalar field and whole record assignments retain the computed value while
direct and bank selectors pause, including when a routine produces the
source record. Whole record copies preserve uninitialized fields.
Routines with scalar parameters keep selected writable
fields through later argument pauses and descriptor replacement. Bounded
subscripts inside an ordinary ARRAY field also support scalar assignments,
writable arguments, and `UNINIT` on the retained record.
Detached PATH and PATH ARRAY results feed checked assignments, value
arguments, selectors, shape queries, and bounded transfers across pauses.
A bounded selection of a returned node or header also feeds whole-record
assignments and value arguments in calls with live references. Checked
PATH edits retain bounded node or header seeds and captured PATH status
fields through later arguments.
Queue reads cover existing entries in initialized queues and bank selections,
preserving IDs and releasing the previous backing ARRAY. Discovery follows
saved queue topology through edits and copies and retains the saved root
through project refresh.
Pinned routine calls preserve borrowed queues and named bank components.
Grouped queue arguments and flat bank slices keep private snapshots across
pauses. Queue initialization and bank shape queries use the bound storage.
Detached queue and queue-bank results feed assignments, value arguments,
selectors, shape queries, and bounded output across pauses.
Scalar, ordinary aggregate, PATH, and queue `REPEAT UNTIL` captures run
once before the live test and carry their values across pauses and iterations.
Caller preparation and numbered pause waits share one evaluator for bounded
private record and array snapshots, including selections from earlier captures.
Checked local and linked routines can return those values. They can take an
earlier snapshot by value or keep ordinary snapshots in their own
`REPEAT UNTIL` loops. Ordinary data selected from a PATH result can also
feed a capture.
`ARRAY_LEN` uses the captured array shape, including bounded dimensions and
selected rows. `UNINIT` can read missing-field facts in captured data. Both
queries check their selectors only when evaluation reaches them.
Numbered pause handoffs follow private PATH and PATH ARRAY captures in caller
preparation and wait selectors. Captured topology supplies node and header
reads, `PATH_LEN`, and `NODE_SIZE`, including when a checked routine returns
the PATH.
Caller preparation and numbered pause waits also follow private queue and
queue array snapshots from declared storage, restored bindings, and checked
builders. `INIT_QUEUE` in the caller acts on the live queue. Earlier
snapshots retain their initialization state.
Caller FILE captures keep a declared memory descriptor address through
bounded array selection and `SET_FILE_POS`. Discovery checks the live cursor
for each path reaching a numbered wait. Follow-up waits reuse the same
preparation checks for assignments, seeks, branches, bounded loops, and
`USING` scopes. Discovery preserves path facts through confirmed follow-up
waits and exhausted branch blocks. Ordinary branch arms can reach different
waits or skip a wait, then rejoin with their FILE facts. Each reachable wait
must select a current pause, and the rest of each arm must be verifiable.
After a launch or resume, distinct first wait sites in the request's
statement list can establish the handoff when all reachable arms wait for
the requested child. A path that bypasses the first wait or selects a
different task leaves that handoff unresolved.
Common and divergent wait continuations can finish bounded loops and
`USING` scopes while preserving path facts for later waits. They reuse
saved `FOR` bounds and `REPEAT UNTIL` captures, clear completed counters,
and release private `USING` copies. Unproved loop termination keeps the
handoff unresolved.
PATH and queue ARRAY captures retain their shape and cell contents.
FILE descriptors and selected FILE ARRAY rows retain their identities across
pauses. Discovery tracks their live memory FILE state when it can verify the
operations. Checked entry programs follow memory FILE operations across
reachable synchronous calls, including linked routines, selected rows,
configured default routes, and supported file-name operations. Text and binary
transfers after a branch use the cursor and length of each retained file version,
including mixed absolute and EOF cursors during updates, bounded appends, and
comparison report writes. Interior comparison reports retain cursor ranges for
later writes and integer guards. Reads can follow those ranges through verified
untouched bytes. Text reads can also consume complete records and fields with
known boundaries before an untracked tail in a file proven ASCII. Discovery
preserves finite selector choices from memory file reads and integer bounds
through matching binary fields. Ordinary scalar array reads and assignments
can use these choices and bounds directly. Memory FILE READ can also use them
to select scalar cells, ordinary rows and planes, and data record elements.
Discovery validates complete POSITION values and checked CONFIG turn fields.
Checked routines can receive bounded scalar cells, data records, and named
ARRAY elements by reference, and capture private ARRAY prefixes passed by value.
Discovery joins compatible scalar and data aggregate returns.
Bounded FILE array selectors can bind reference arguments or direct memory-file
operations. Checked child operations and reference calls retain rounded REAL
selector cases when later formats, arguments, or output selectors pause.
File comparisons, catalog listings, and cursor procedures preserve bounded
report and output selections across the same handoffs.
Multidimensional file addresses retain bounded indexes across a pausing index
in the same address, including queries in scalar expressions and FILE cells or
rows borrowed by linked routines. Scalar expressions can carry evaluated values
through query pauses into assignments, conditions, `SELECT`, `WRITE`, and
scalar calls. A scalar call also preserves live references through its argument
pauses.
Linked scalar routines can carry query results through a pause and return them
through local wrappers to assignments, expressions, and control flow.
A `SELECT` can retain a known value or a small set of possible values while
`CASE` labels and arm bodies pause, including FILE queries in labels.
Discovery tracks compatible file effects and cursor alternatives,
keeps unrelated descriptors across diverging lifecycles, and can recover common
format settings after closing. FILE array interfaces borrow descriptors.
Transfers and cursor operations can follow retained alternative open endpoints
with their own file images and positions.
Bounded PATH and queue references retain their selected storage during calls.
`PATH_LEN` and queue `UNINIT` can use their possible results directly.
Private PATH and queue arguments and returns join when the selected layouts
and entry histories are compatible.
Memory FILE READ follows bounded PATH and queue destinations and joins their
possible cursor positions after checking each complete transfer.
Discovery also tracks disjoint outputs for guarded ordinary FOR counters.
Discovery tracks numbered handler activation within
each invocation and follows emitted motion capture order.
Refreshing a module set carries compatible owner-qualified values into a new
document and reports changed, omitted and unresolved inputs.
[Linked input discovery](input-discovery.md#linked-project-discovery)

### Remaining linked-run work

1. **Expand linked discovery.** Extend child pause tracking to additional
   resource arguments and selectors, model-backed or unproven aggregate
   conversions, FILE reads of untracked data, wildcard file management on
   additional backends, additional FILE transports, and unresolved FILE capture
   selectors. For entry programs, retain more file state across unsupported
   operations. Checked `UNINIT` guards now refine open and closed FILE states
   for declared descriptors and bounded array selections. Conditional file
   existence preserves unrelated transfers. Bounded `FILE_LIST` pages retain
   their status, count, and file presence across a short checked sequence
   with branches and loops. Synchronized child tasks retain the page cases
   at direct pauses and check resumed file operations against the shared
   view. Extend that tracking across computed or diverging pause points and
   longer sequences. Memory-file mutations now follow bounded alternative
   plans. Joined paths keep bounded byte and cursor alternatives from
   different saved sources. Named file plans also follow bounded lock
   alternatives across competing endpoints with exclusive ownership.
   Saved Boolean `UNINIT` results retain their descriptor cases through
   bounded sequences and synchronized pauses, including array and structure
   destinations selected by bounded subscripts. Direct guards and saved
   results evaluate bounded subscript expressions together, including
   checked scalar built-ins and routines with scalar temporaries, `IF` and
   `SELECT` branches, bounded `FOR`, `WHILE`, and `REPEAT` loops, early returns,
   and checked helper calls. Checked `REPEAT` helpers also retain scalar `EVAL`
   captures across iterations. Subscripts and checked calls retain scalar
   fields and array cells reached through nested lookups with bounded variable
   indexes. Short-circuit Boolean expressions only read the operands used
   by each case. Saved port conditions carry the selected Boolean and FILE
   state through checked assignments and synchronized child pauses.
   Boolean `SELECT` retains the value captured before dynamic label writes.
   Checked read-only Boolean labels keep the chosen FILE state through
   synchronized child pauses. FILE guards compare Boolean and bounded INTEGER or STRING
   cells, including aliases, and known REAL values. Equality with a known
   STRING narrows an editable cell and retains exclusions across pauses.
   A fractional REAL bound can constrain an integer subscript.
   Checked FILE `IF` and constant-label `SELECT` arms retain their file
   and variable state through
   bounded continuations and synchronized child pauses. An arm can pause
   before rejoining while another reaches the shared `PAUSE` after the
   join. Each path keeps its own continuation and file cursor, including
   loop state and captured `USING` references in checked bodies.
   Extend tracking to more complex routine bodies, wider input domains,
   longer sequences, relationships
   among handles beyond exclusive ownership, and reads beyond byte
   retention limits.
   Retain more collection states after topology changes.
   Model shared storage in called library
   modules, track retained `USING` aliases in deferred callbacks, and model
   additional synchronization and handler rearming where order and targets
   can be determined. Track effects between motion
   callbacks and keep dynamic selections and external effects visible. Extend
   TP discovery to unsynchronized task interleavings, external pause and abort
   requests, and correlations across intervening service calls or between
   several catalog operands.
   Known child pause handoffs carry TP handle ownership, reject masks, shared
   bank writes, and header edits across continuations. A parent can launch or
   resume the child and wait for its pause from a synchronous routine.
2. **Export linked sources from the desktop.** Reuse linked-project validation
   and cooperative Python export so the desktop workflow can begin with KAREL
   source files. Keep the existing output and source-file protections.

### Discover inputs from Python

The first CLI/API discovery slice now reports supported source-flow candidates,
typed selectors, known routine aliases and explicit unresolved dependencies.
`runner create --discover` now prepares whole-root shapes and annotations in the
run document; users still supply initial values and explicit service configuration.
It does not claim to analyze every source form.
The requirements below describe the complete milestone.

Analyze the generated Python without importing or running it. An input is a
register, variable or other state value that a reachable execution path reads
before that value has been written or initialized on that path. Use Python AST
analysis plus translation metadata where available to recover KAREL names,
types and source locations; ignore compiler temporaries and runtime plumbing.

Discovery must follow control flow and known routine calls. A write in only one
branch, a loop that may run zero times, or a write after the first read must not
hide an input. Distinguish required inputs from conditional inputs and explain
unresolved requirements instead of inventing initial values.

| State | Planned discovery behavior |
| --- | --- |
| Variables, parameters and globals | Include values read before initialization; exclude constants and values definitely initialized first. |
| Arrays, records and positions | Track elements and fields so a partial write does not initialize unrelated content. Preserve type, shape and group information. |
| Numeric, string and position registers | Identify the bank, index and group read before a matching write. |
| Digital, group and analog ports; system/external variables | Identify port addresses and variable paths, with the offline context needed to supply them. |
| Linked routines and reference arguments | Propagate known read/write effects, including aliases. Flag unknown callback effects for explicit configuration. |
| Dynamic addresses, file reads and other external inputs | Use known address ranges and declared input contracts where possible; request explicit mappings or context for unresolved dependencies. |

The editor should show each input's name/address, type, discovery reason and
source location, with validated editable values. Preserve saved values when
rediscovering compatible inputs and flag removed, changed or unresolved inputs.

### Save inputs and results together

The CLI foundation now uses one versioned JSON run document containing separate `inputs` and `results`
sections. Record the selected Python target and source hash so stale saved
parameters can be identified when the code changes. Keep this format distinct
from the existing [ExecutionContext JSON](offline-services.md#register-port-and-variable-context)
through the explicit `inputs.context` and `results.context` adapter.

- Save edited inputs before starting a run and allow the document to be reopened
  for repeat runs. Do not overwrite input values with final output values.
- Write final variables, registers, I/O and other observable state into `results`,
  together with captured text output and completion, failure or cancellation
  status. Report unavailable or uninitialized results explicitly.
- Preserve the original inputs and any valid partial results on failure. Replace
  the JSON file only after a complete temporary write succeeds.
- Keep run documents and generated output local, outside tracked public source;
  the ignored `.local/` directory is available for checkout-local runs.

### Execution and acceptance

Run only after an explicit user action, in a worker that keeps the GUI responsive
and supports cancellation and execution limits. Use the existing offline runtime
and explicit context providers. Discovery must never execute the selected code.

The milestone is complete when:

- CLI and GUI discover and edit the same inputs and produce the same JSON result
  contract for authored examples.
- Tests cover read-before-write ordering, branches, zero-iteration loops, routine
  calls, aliases, partial aggregates and register/port reads and writes.
- Dynamic or unsupported dependencies remain visible with actionable diagnostics.
- A saved document can be edited and replayed, and success, failure and
  cancellation all retain the inputs and write results to that document.
- Changed source is detected, malformed inputs are rejected before execution,
  and a failed JSON save preserves the previous file.

## Strict mode

Strict mode remains a later milestone, after functional Pythonic coverage. Keep
the earlier exactness work and regression evidence available as a starting point.
The [numeric mode roadmap](numeric-modes.md#compatibility-and-the-strict-milestone)
describes its current status and compatibility boundaries.
