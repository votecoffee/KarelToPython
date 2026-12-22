# Input discovery

The CLI identifies initial values read before a definite source write in newly
generated Pythonic modules. Discovery reads a checked literal analysis contract;
it never imports or executes the selected Python. It produces candidates and
explicit gaps without inventing values. `runner create --discover` can also
prepare an editable input template in a new run document.

## CLI workflow

Create an ignored `.local/` directory, then run from the repository root:

```console
python -m karel2py examples/discovery_inputs.kl -o .local/discovery.py
python -m karel2py.runner discover .local/discovery.py --output .local/inputs.report.json
python -m karel2py.runner create .local/discovery.py .local/session.run.json --context examples/discovery_inputs.services.initial.json
python -m karel2py.runner run .local/session.run.json
```

The authored example reads `SELECTOR` and conditionally reads `SOURCE.B`.
It writes `SOURCE.A` before reading it. Its supplied context selects the branch
that returns 41. Review the report, then supply your own values in the context
format described in [saved runs](run-documents.md). Execution uses the explicit
context, independently of the discovery report.

Without `--output`, discovery prints the full JSON report. With `--output`, it
creates a new report and prints counts. Existing files and the selected Python
are protected from replacement. Exit code 0 includes partial reports; inspect
`complete` and `unresolved`. Invalid, stale or unmarked targets and publication
errors return 2. Reports belong in ignored `.local/` or outside public source.
The repository check also rejects full report instances under other JSON names.

## Linked project discovery

Start with the JSON from `runner create-project` or the desktop **New linked**
workflow. Use the following command for a read-only report.

```console
python -m karel2py.runner discover-project .local/linked.run.json
```

The report identifies the saved run revision and ordered module pins. Discovery
starts at the entry and follows synchronous calls with matching linked
signatures. It tracks reference arguments and resolves imported globals to the
program that owns their storage. A candidate's `program` gives that owner.
Each source location's `program` identifies the module containing the read.

With a configured memory backend, discovery follows checked FILE operations
in the entry and its reachable synchronous routines, including routines
defined in another pinned module. The entry can delegate all its FILE work.
Supported operations include explicit transfers, configured default
`READ`/`WRITE`, descriptor queries and file-name operations such as `COPY_FILE`.
Default routes follow the settings of the module that issues the I/O. The analyzer
tracks scalar descriptors and borrowed FILE rows by their original cells,
including rows imported from another module.

Reads can fill PATHs and PATH banks with known topology, consume
source-written bytes for selectors, and preserve cursor state across calls.
Reads of saved bytes record the file dependency and leave the value editable.
If that value selects a counter or another address, the report remains
partial and identifies the known file and configured alias.

The entry model follows the emitted output checks on guarded ordinary
`FOR` counters. Selector outputs are checked before selection and bound and
body outputs before initialization. A known overlapping output reports
`for-output-overlap` at the loop. The entry uses conservative discovery
when execution order, values, or the storage proof are uncertain. Re-translate
older modules to include the counter output checks.

A known `RUN_TASK` target with a checked pinned body contributes conditional
candidates. Discovery follows nested launches within its analysis budget. A
known first launch with the pause flag set can leave the child at entry if
its generated Python has a checkpoint before the first source action. In
that case, discovery examines the body when a known `CONT_TASK`, later
`RUN_TASK`, or numbered `CONTINUE`, `RESUME`, or `UNPAUSE` can release it.
Task numbers refer to the saved module order. A task parked at entry
contributes no body reads until a possible continuation. When every feasible
arm parks the same task at entry, a numbered wait after the join observes that
pause. Repeated waits can observe the same entry pause, and a wait can observe
an entry pause set up by a routine that has returned. Potential reads remain
visible if discovery cannot verify a leading checkpoint, including entries
that use a label dispatcher.

Discovery can also stop at an explicit top-level `PAUSE` in a child body
limited to private scalar assignments, simple IF blocks, WRITE and event
signals. A known continuation resumes at the next statement and keeps
initialization and scalar value facts from earlier statements in that child.
Several such pauses can be tracked. For supported TP operations,
`WAIT FOR PAUSE PROGRAM[n]` can establish the child boundary after a launch
or continuation. The staged caller can find the wait in the same block or
in an enclosing block after a statically selected `IF` or `SELECT` arm.
Assignments to private caller scalars, array cells, and record fields can
run between the request and the wait. Discovery evaluates the source before
the destination subscripts and keeps related values together so it can prove
which task the wait selects. A child can update a neighboring cell or field
when the selected destination and the expressions used to reach it are private.
Checked `IF` and `SELECT` blocks can also prepare the wait. Discovery
checks the predicates, selector, and every CASE label, then follows the
reachable assignments until every path identifies the requested child.
Private `FOR`, `WHILE`, and `REPEAT` loops can prepare the wait when they
finish within 32 iterations. A `FOR` can use an integral scalar, array cell,
or record field whose address and bounds can be proved from private storage.
Discovery captures the reference before evaluating the first bound, initializes
the counter before evaluating the final bound, and clears the same cell on
exit even with zero iterations or when a subscript changes in the body.
After the first `REPEAT` body, discovery evaluates checked scalar `EVAL`
operands in source order, including nested captures and captures the live
test would short-circuit. It retains each path's samples for the rest of that
activation, including samples used in subscripts. Aggregate captures, shared
reads, and captures whose value or effects cannot be proved keep the handoff
unresolved.
For a child running toward an in-body pause, shared accesses or unsupported
actions between the request and wait require review. A launch or resume
inside a checked local or linked procedure can synchronize with a wait
in a caller after one or more procedure returns. Discovery checks preparation
in each procedure's own scope and preserves writes through parameters
backed by private scalars, array cells, or record fields. Falling through
the end of a procedure and an explicit `RETURN` without a value are supported.
A checked scalar function can also launch or resume the child and return
a value for an assignment, an `IF` test, a `SELECT` selector, or a
`CASE` label before a pause wait. Discovery retains operands
already evaluated before the call, including the captured `SELECT`
selector and any earlier labels with known values. It checks the remaining
scalar expression, destination subscripts, or later labels in the caller.
Proven numeric return ranges can pass through private assignments, caller
expressions, and loop preparation. After a launch or resume, a bounded
`SELECT` can prepare a common numbered wait through multiple feasible arms.
With read-only private operands, each arm can narrow the integer source of
the selector before computing its private values. Computed integer selectors
built from one cell and offsets retain this relationship.
Caller `CASE` labels can use finite choices, narrowed integer ranges, or
the declared range of an initialized integral value. The same ranges can
bound the caller's selector. Bounded `REAL` selectors and labels can also
prepare a common wait. Discovery splits the selector range at possible
matches and uses adjacent floating-point values to retain the miss ranges.
When an arm has a single label and all operands are read-only and private,
a match can also narrow the integer cell behind that label, including a
label computed from one cell and offsets.
With a known numeric selector or a small finite set of integer selector
values, discovery carries misses from bounded private integer labels into
later `CASE` arms and `ELSE`. When several labels read the same cell, each
comparison uses the range established by the previous misses. If the
selector and all varying labels use the same private integer cell with
literal additions or subtractions, discovery can solve the comparisons
over that cell's range without enumerating its values.
All `CASE` labels are checked in order before the selected arm, even
after a match. Repeated numeric labels from the same private cell can
match only at their first comparison while the cell stays stable. This
includes equivalent integer additions and subtractions. A label that
reads the captured selector's unchanged source guarantees a match if
earlier labels miss. A label that may write to storage ends that proof
for subsequent comparisons in a staged task.
Discovery can reach a pause wait inside a selected `IF` or `SELECT` arm
after either a function result or a standalone
launch or resume. This includes a nested arm and a caller's arm reached
after a checked procedure returns. All feasible paths must reach the same
wait for the same child. Discovery continues at the next statement in
that arm, where the caller can read the child's published values.
Unproved labels, shared accesses before synchronization while the child
runs, and an earlier unsupported wait still require review.
A selector such as `WAIT FOR PAUSE PROGRAM[EVAL(resume_child())]` can
synchronize a checked launch or resume from inside the capture. Discovery
follows scalar captures in evaluation order, including nested captures,
and preserves them across polling. Numeric `EVAL` captures can retain a range
when the resulting pause selector still identifies one task. After a separate launch or resume, it
can also prove the target from read-only captures and the live selector.
Both can read private values while the child runs or shared values while
it stays parked at entry. An effectful live selector can run
again on each poll and remains unresolved. An explicit `RETURN` can
leave active `FOR`, `WHILE`, and `REPEAT` loops before a caller waits.
Discovery evaluates a scalar return value before clearing the private
counters captured by active `FOR` loops. It can also clear those counters
after the final known iteration of a `FOR` and observe a wait beyond the
loop. A `WHILE` or `REPEAT` can finish normally when the next checked
test exits on every feasible path. A request can also reach a pause wait
inside a newly entered `FOR`, `WHILE`, or `REPEAT`. Discovery preserves
the iteration and the captured `FOR` counter and bounds. A first `REPEAT`
test evaluates its scalar `EVAL` captures in order after the first body.
If it runs before the wait, the same samples carry through to later tests.
Paths that reach the wait with different loop state still require review.
After a task request, discovery can enter a `USING` scope over a
borrowed ordinary record, a live private PATH record, or a private computed
copy. It checks subscripts during entry and keeps the binding through an
in-scope pause wait and subsequent statements. Feasible paths must
capture the same borrowed storage. A computed copy can hold different
values along those paths. Checked record-returning routines can build
the copy using private inputs and their own local storage. `VEC` preserves
editable numeric components and finite choices. `POS` also preserves editable
XYZ and WPR when their ranges fit the constructor limits, with a checked
CONFIG and finite external axes when present. `APPROACH` and `ORIENT` carry
proven axis components from a checked pose. A builder can use `UNPOS` with
private, disjoint outputs. It captures the complete source before evaluating
output selectors, preserves stored XYZWPR and XYZWPREXT angles, and converts a
validated POSITION basis to Euler angles. External-axis outputs are copied or
zero-padded according to the source type. `INV`, `FRAME`, `MIRROR`, and `:`
evaluate small combinations of complete candidate operands. Discovery keeps a
validated POSITION basis together and carries common or finite result fields
forward only when every checked combination succeeds. A possible overflow or
degenerate frame requires review. `INV` on a VECTOR can also negate editable
components without enumerating them. Under a known rotation, pose inversion
and composition carry editable coordinates through copies and sign changes.
They also carry bounded coordinates through weighted sums and offsets when
the full input ranges prove the arithmetic finite. The resulting REAL ranges
can settle scalar guards before a pause wait. `FRAME` preserves an editable
explicit origin when the defining points are known. A checked PATH result can supply its header or
a selected node, including from a returned PATH array.
A builder can edit local PATH storage and convert compatible layouts
without a robot model. Discovery retains unchanged fields and checks
changed fields using known values, finite choices, or numeric ranges. A
REAL-to-integral field conversion must fit the destination after truncation
toward zero and avoid reserved storage values. Initialized STRING data can
be resized with ordinary truncation.
Joint-width conversions preserve editable axes, add zero axes when widening,
and require every discarded axis to be known zero when narrowing. Bounded
joint subscripts can also participate in the wait guard. Cartesian conversions
preserve editable translation and CONFIG when source axes and flags are
initialized and each turn fits −8 through 7. Conversions from XYZWPR or
XYZWPREXT also accept editable Euler angles. Discovery evaluates small sets
of angle choices with the runtime conversion. With wider choices, it
retains independent fields and leaves the converted orientation unknown.
A converted POSITION can carry proof that its whole basis is valid through
copies, branch joins, and changes to translation or CONFIG. Converting back
uses each retained matrix as a unit. If only validity is known, discovery
keeps the independent fields and leaves the Euler angles unknown.
Local data conversions inside the builder share these checks. Assignments,
by-value arguments, and returns can convert records and compatible numeric,
STRING, and positional arrays. Wildcard dimensions use the captured array's
shape. Conversions preserve the receiver's component layout and require the
same logical dimensions. Conversions between user-defined and built-in
records match fields by name and preserve independent editable fields.
Building a POSITION from a user record requires a complete value and a
valid basis for every checked combination. Copying the basis into a
writable user record requires validation again on conversion to POSITION.
Validation also checks each initialized CONFIG turn when copying it into
or out of a user record.
Decoding a CONFIG word in 0–65535 preserves fixed components, finite choices, and
turn ranges. Encoding can target INTEGER, BYTE, or SHORT when the packed
word fits, with SHORT limited to 32766 to preserve initialization. An IF
guard can use a range that proves the outcome of its comparison.
These checks apply to node seeds, `COPY_PATH`, and PATH or PATH ARRAY
assignments, by-value arguments, and returns inside the builder.
Appending or inserting a node still requires an initialized seed. Discovery restores enclosing bindings and
discards temporary records at scope exit, including on an early `RETURN`.
It retains a live borrowed PATH node if its position shifts.
Shared topology or other shared accesses while the child runs, writes
from a capture routine to caller storage, model-backed conversions,
and unproved conversion inputs or record selections still prevent
the proof.
A child launched already paused stays parked while the caller completes
the call or loop and prepares the wait.
A final resume inside nested procedures can follow a checked child to
completion when the remaining caller frames only return. An unsynchronized
resume with caller work still pending requires review. Queue value assignments
and by-value routine calls after the wait use the published state. Later waits can observe the
same synchronized in-body pause without advancing the continuation or its
FILE cursor. A later numbered wait can use finite scalar choices or a checked
expression, including arithmetic, array lookups, and read-only local or
linked routines, when every possible target is parked at entry or at a
synchronized pause. For an initial computed wait, discovery accounts for the
request's status write and intervening scalar assignments. Every result must
identify the requested task. Reads of cells or array indices that can change
while the child runs still require review. The wait can follow a child pause
inside a statically chosen `IF` or `SELECT` branch.
A continuation resumes within
the same arm without reevaluating its condition or selector and rejoins the
surrounding body when that arm ends. The wait can also follow pauses in
`FOR`, `WHILE`, and `REPEAT` loops. Discovery follows `INTEGER`,
`BYTE`, and `SHORT` counters in child-owned variables, ordinary ARRAY cells,
and STRUCTURE fields. The captured reference and inclusive bounds survive
continuation even if the source index changes. Loop exit clears the same
cell, using the unknown BYTE marker for `BYTE` and the uninitialized marker
for `INTEGER` and `SHORT`.
`WHILE` reevaluates its predicate before the next iteration. `REPEAT`
evaluates its predicate after the body and keeps its first `EVAL` sample
until that loop exits. Discovery follows up to 32 iterations per loop
activation and examines only the reached segment through each pause.
A child can also pause within a call in its own module or a pinned
linked module. This includes procedure statements and scalar calls in
assignments, `RETURN`, `IF` conditions, `SELECT` selectors, `CASE` labels,
`FOR` bounds, and `WHILE` and `REPEAT` tests. Grouped, unary, and binary
scalar expressions keep evaluated operands across a pause and evaluate the
rest left to right. A known Boolean `AND` or `OR` can skip its right-hand
operand. Integer `AND` and `OR` evaluate both operands.
For checked scalar and ordinary aggregate arguments, discovery evaluates
arguments once, left to right. Grouped data values and ARRAY prefixes keep
private copies, including their concrete shape, STRING capacities, and
missing fields. Bare references keep the originally selected storage.
In a checked linked task, bounded subscripts can select a by-value argument
from a routine's returned PATH, QUEUE_TYPE, or ordinary array. Discovery
keeps earlier private values and checked scalar or FILE references while later
arguments branch or pause. This includes a private value passed through an
intermediate routine before it reaches the callee.
An unparenthesized scalar or aggregate selection on a returned array can bind a
writable reference to that result's temporary cell. Discovery uses the
cell's concrete schema at call entry. Writes through the formal affect only
the temporary, including after a later argument pauses or edits the source array.
An uninitialized scalar can be initialized through the reference. A STRING
formal inherits the cell's capacity, and known ASCII writes keep the value
after truncation to that width.
Nested plain record fields and PATH header or node fields use the same
selection path for writable arguments, scalar reads, and `UNINIT`.
An ARRAY field inside the selected record retains its receiver while a
later subscript runs or pauses.
The callee starts after all arguments finish, and reference shape constraints
are checked on entry. The tracker preserves each live invocation, including
its locals, the defining module's source scope, and the child task's TP
ownership. Ordinary aggregate returns preserve their fields before frame
cleanup. They can feed a supported routine, console `WRITE`, an assignment,
or a field or array selection. Pure scalar math and string built-ins also keep
earlier arguments while later arguments pause. `ARRAY_LEN` saves the selected
array's shape before evaluating an optional dimension expression. In a
checked linked task, bounded subscripts on returned ordinary, PATH, and
QUEUE_TYPE arrays can select a prefix. Discovery follows each valid bounded
dimension even when its expression pauses, including on captured FILE shapes.
If an index or dimension can be out of bounds, discovery leaves the query
unresolved. A shape query on ordinary storage adds no array cell reads.
Calls in ordinary ARRAY subscripts can pause during scalar reads, assignments,
reference arguments, and `FOR` counter selection. Discovery saves
the receiver and earlier subscripts while later ones evaluate, including
subscripts on a detached aggregate result. A flat subscript list checks bounds
after all its indices finish. An aggregate assignment captures its right-hand
value before selecting the target and retains partial field facts. Supported
data conversions include numeric arrays, STRING capacities, array layouts,
compatible records, and context-free pose and joint conversions. Declared
conversions run before a destination selector or later argument. An ARRAY
prefix or generic ARRAY assignment uses the concrete receiver schema after
selection. A converted return is checked before frame cleanup. Discovery uses
the generated conversion metadata and the same checked helpers as execution
for known values and proven missing fields. When a source includes editable
fields, discovery can also retain bounded numeric fields, compatible STRING
fields, and known missing leaves if every checked conversion can succeed.
Numeric guards use the resulting bounds to settle a branch or keep both paths.
A conversion whose bounds admit an overflow stays unresolved. Re-translate
older modules to add the conversion metadata. Console `WRITE` retains each
scalar value while width, base, precision, or alignment expressions run.
For ordinary arrays, data records, and joint positions, discovery captures
known scalar leaves after any supported subscripts finish and before evaluating
formats. Bounded selectors can pause while choosing live or returned data for
console or memory-file output. A selected item with an invalid index or a
missing field fails before that item's formats run. This also covers checked
values from pure constructors such as `VEC`. Items format left to right. The
expanded piece count and combined length are checked after the last item.
Console `WRITE` also captures known PATH and queue contents before formats
run. PATH and queue ARRAY selectors can pause while choosing a cell or subarray.
A PATH range keeps its selected receiver while the two bounds run left to right.
Discovery validates the bounds after both have finished and captures the records
from the receiver's current topology. A dynamic single index can select the
header by returning zero. Whole PATHs follow record order, and ranges follow
their requested direction. Discovery follows supported `APPEND_NODE`,
`INSERT_NODE`, and `DELETE_NODE` operations and reads the captured records
before any later edit. Queue writes preserve entry order for queues and queue
arrays initialized in the child source with `INIT_QUEUE`. Discovery follows
`APPEND_QUEUE`, `INSERT_QUEUE`, `MODIFY_QUEUE`, `DELETE_QUEUE`, `GET_QUEUE`, and
`COPY_QUEUE` with known inputs and checked storage. It retains evaluated scalar
arguments and selected references while later operands pause. Queue entry IDs,
the backing ARRAY, and status outputs carry across pauses. An empty get
preserves its value and ID outputs, and a copy writes just the copied prefix
and its count and status. Checked child segments follow bounded selectors for
queue bank cells, backing and copy ARRAY rows, and integer outputs, including
record fields. A later selector can change an index variable while the call
keeps the reference already captured. The same capture order applies when a checked
`WRITE` targets a predefined memory FILE. Saved queue contents and queue
transfers through FILE `READ` still use conservative discovery.
Discovery uses the emitted item types and does not produce output. Re-translate
older modules to add any missing item types or collection schemas for
paused `WRITE` discovery.
A `SELECT` keeps its captured selector across pauses and evaluates every
label once, left to right. The
first matching arm begins only after the last label finishes. A `FOR` captures
its counter before the initial-bound call, initializes that cell before the
final-bound call, and reads the start from the same cell after that call
returns. Bounded selectors into fixed ordinary arrays, live PATHs, and PATH
banks can pause before the bounds run. A counter can be a selected array
element, a field reached through a multidimensional array, or a cell in a
nested array field. Normal loop cleanup clears the originally selected cell,
including when the bounds make the loop empty.
In a checked child, `USING` evaluates selectors once, from left to right.
Borrowed ordinary data records retain their selected storage. Computed
records occupy private writable storage, including partially initialized
results from pinned routines. Nested scopes retain their lexical bindings
through pauses, and an integral field may serve as a `FOR` counter. A return
clears active counters before releasing private bindings. Re-translate
existing modules to include the selector capture modes.

`USING` also binds known PATH headers, nodes, and nested record fields.
Bounded selectors can pause while choosing these records, including through
a PATH bank. The same selection handles records reached through ordinary
multidimensional arrays and array fields nested inside other records.
Discovery can consider extra candidate cells when it loses the correlation
between coordinates returned from separate pausing helpers.
A captured node retains its identity when a later selector, a routine, or the
body shifts or deletes that node. A PATH assignment updates a captured header
in place. `COPY_PATH` publishes a replacement header and keeps earlier aliases
on the original record. A computed PATH from a pinned routine supplies a
private header, including one selected by a bounded subscript into a returned
PATH bank. When `USING` receives a bare whole-record formal, it keeps
that formal's slot, including a vacant node slot. Each field access uses the
record then in that slot. A nested `USING` can bind a record field from the
current node and keep that field's storage when the outer slot moves to
another record. Starting a `FOR` on a borrowed PATH field requires that the
selected field still belong to the live owned PATH.

`UNINIT` can evaluate pausing subscripts on a borrowed record, a
`USING` field, ordinary storage, or a detached routine result. It keeps
the receiver selected before the subscript ran. A selected scalar can be
checked without loading its value, and a built-in record can be checked
when its editable fields have proven initialization and valid contents.
Bounded subscripts in fixed ordinary arrays can pause during scalar reads,
assignments, and `UNINIT`. This includes multidimensional arrays of records
and arrays nested inside record fields. Assignments keep the evaluated
right-hand side while the destination subscripts run. Discovery stays
partial when a candidate index can fail or the paused paths exceed the
analysis budget. An uncertain initialization state or a possibly invalid
CONFIG turn keeps the query unresolved.

A pausing test runs before each `WHILE` body or after each `REPEAT` body.
Those tests can use scalar reads and `UNINIT` through bounded array selectors.
`ARRAY_LEN` with a pausing selector or dimension can supply a `FOR` bound
without reading array elements.
At the first `REPEAT` test, scalar, ordinary aggregate, PATH, and queue `EVAL`
operands run in source order, with nested captures evaluated before their
enclosing capture. Captures include PATH and queue banks, selected rows,
and checked routine results. They finish before the live test, including
captures on a side of a Boolean expression the live test later skips.
In synchronized children, bounded selectors can pause while sampling live
ordinary storage or a detached routine result. The captured scalars,
records, and rows retain their values, shape, and missing fields during
later captures and loop iterations. Field, subscript, shape, and `UNINIT`
queries see the snapshot. A PATH can come from storage or a pinned routine. Its `PATH_LEN`, header,
and node selections use the captured records even when the live PATH changes
while a later operand pauses. Queue snapshots retain initialization state,
entry IDs, and sequence numbers. Queue ARRAY shape and cell initialization
queries use the capture, and a pinned value call can bind a new backing ARRAY
to its own copy. A bounded selector can pause while choosing a PATH or
queue cell, or a row from a queue bank, including a returned bank. FILE
captures retain the selected descriptor, bank, or row even when a bounded
subscript pauses. Later FILE queries follow open, close, and cursor changes
at that captured address for checked memory FILEs.
FILE `UNINIT`, `GET_FILE_POS`, `IO_STATUS`, `BYTES_LEFT`, and ARRAY shape
queries can use those captures. A fresh loop activation takes fresh samples.
Re-translate earlier modules to add the capture schemas. Calls can nest within the
ordinary routine-depth limit.

The analysis carries TP handles and bank effects across that wait and uses
the current shared bank when the child resumes. An eligible final launch or
continuation can also reach natural completion when cleanup of the entry task's
handles cannot race with the child. Shared operations between the request
and wait, unresolved branches and loop tests, unsupported or unresolved
`FOR` targets or bounds, and ambiguous suspended positions still use
conservative analysis. Checked handoffs also leave recursive calls,
other resource arguments and selectors, model-backed or unproven
data conversions, and additional FILE transports and selectors unresolved.
Unproven PATH topology or descriptor history, and untracked queue
contents, use conservative analysis. Shared globals in called
library modules and retained `USING` aliases in deferred callbacks still
require review.

Discovery evaluates signal and wait selectors and can track known pauses
across a delay or simple event wait. A signal or delay alone does not
continue a paused task. Delivery, admission, and timing remain unresolved.
Dynamic or missing targets, recursion, and unmodeled effects from concurrent
tasks remain explicit gaps. A potentially runnable child with uncertain
ordering still contributes conditional reads. Without an established handoff,
a child's writes do not establish that a parent read is initialized.

Discovery evaluates condition numbers, options and captured `EVAL` operands
when it reaches a definition. In modeled structured linked flow, a known
`ENABLE CONDITION[n]` selects the possible definitions in its invocation. A
`PURGE` removes the matching definition. `DISABLE` preserves its definition for
a later enable. Branches can contribute different definitions under the same
number. Local routines share the current registry, and each external routine
call gets a separate registry. A dormant definition contributes its eager
reads at registration.

Predicates follow source order, and possible predicate and action reads stay
conditional. A handler write cannot establish a definite write in the caller
because the checkpoint may run later. If dynamic numbers, callback rearming,
unbounded loops, or other unmodeled effects prevent tracking activation, the
report includes possible reads from reachable definitions and flags the gap.

Linked motion discovery reads group-qualified `WITH` settings, movement
operands and PATH bounds before callback capture. Each local clause evaluates
its `EVAL` operands and then its `AT NODE` or `TIME` selector operands before
submission. Predicate and action reads for blocking and `NOWAIT` moves are
conditional. Multiple `WHEN` actions can run. A proven true `UNTIL` ends the scan,
so later clauses contribute no action reads. Timing, motion admission, PATH
contents, and effects across callbacks remain unresolved.

Earlier generated plans can lack original `EVAL` or temporal selector operands
and report a capture gap. Re-translate those modules to include the operands.

Missing or invalid analysis contracts, mismatched routine interfaces and
unmodeled effects remain visible in the report. Changed pinned Python bytes
prevent discovery. The report leaves saved inputs and results intact. Enter
values in `inputs.context` using the reported owner and root schema. Add
`--output` to save the report to a new private JSON file.

**New linked** and `runner create-project --discover` save an editable template
as part of the run document. Use **Prepare inputs** or `runner prepare-project`
to prepare inputs in an existing document. The saved template identifies the
entry and ordered module pins, so its identity remains stable as you edit
inputs and replay the run. Same-named variables are separate inputs when their
owners differ. Bank capacities and values still come from explicit context.
[Linked project runs](run-documents.md#linked-project-runs)

## Report and values

The `karel2py.inputs.v1` report contains target byte identity, `inputs`,
`context_requirements`, `unresolved` and `complete`. Each input identifies its
logical kind, owner, selected path, type when known, certainty and source
locations. Include locations retain their physical file/line; `python_lines`
points into the generated module. When a FILE transfer, `PATH_LEN`, or
bounded node edit depends on existing PATH storage, `path_storage` lists the
exact owner, root path and type of each saved root used. A shape dependency
can exist without a field input. The `binding_storage` list identifies saved
rows used for named lookup, renaming, variable catalogs, collision checks and
reserved creation capacity. Refresh retains these rows even when the program
never reads their values.

- `required`: a modeled unconditional read has no proven prior source write.
- `conditional`: the read depends on a branch, a potentially empty loop, a
  possible prior write or an uncertain effect.

These labels describe source accesses. They do not assert that every missing
runtime marker fails immediately: aggregate copies can preserve missing leaves.
An overwritten destination whose complete value remains unproven is reported
as an unresolved derived value, rather than an initial value to seed.

Variable candidates include `root_path`, `root_type` and `selectors`. A selected
path such as `SOURCE.B` explains the needed part of the value. For a declared
global, supply a `SOURCE` row with its root schema and shaped value, retaining
uninitialized markers where appropriate. Input-template preparation can build
that root shape with missing markers. For a named lookup resolved to an
existing saved binding, the input points to the actual saved row, even when
that row has a field or subscript in its name. Supplied leaves can establish
that a copy initializes its receiver. Their values remain editable inputs. The [desktop runner](desktop.md#discover-inputs-and-run-python)
lists the candidates and provides scalar and structured field editors alongside
the JSON context editor.

Linked motion reports include the `motion` and `group_locks` offline services.
Preparation lists each absent service as a requirement. Configure execution
groups and motion responses explicitly in the context. The presence of these
services alone cannot establish that any request will succeed.
[Offline motion services](offline-services.md)

Port and register candidates retain known indexes and position groups. An
initial numeric register read still offers INTEGER and REAL as editable
alternatives. With a configured bank, discovery follows source writes into
`GET_REG` and `GET_STR_REG`, including the selected numeric receiver and
string truncation. A known range failure updates only status.
In checked child tasks, bounded subscripts can select register and port
outputs, including fields in ordinary array records. Each reference stays
bound while later selectors pause. `GET_VAR` uses the same selection for
ordinary array destinations, entry IDs, and status cells. `SET_VAR` also
captures a selected source value before the status selector runs.

`GET_PORT_VAL`, `SET_PORT_VAL` and the simulation calls use the saved
`ports.type_codes` mapping. Direct and indirect accesses share one address in
the input template. Discovery follows known value conversions and simulation
changes. A supplied bank value can establish that a compatible getter
initializes its receiver while the value itself remains editable. Saving the
first value for a bank input refreshes the reachable inputs. Comment, routing,
and live port effects still require review.

With a configured position bank, discovery resolves an omitted group from the
calling task's source group, the active robot group, or the runtime default of
group 1. An unresolved caller group retains a marker.
`POS_REG_TYPE` uses the stored schema and reports the joint width or
external-axis count without requiring a value input. `CLR_POS_REG` follows
single-group clears and group 0 clears across the configured groups.

Discovery follows compatible source writes into `GET_POS_REG` and
`GET_JPOS_REG`, including direct result selectors and joint padding. A
getter after a proven clear reports the failed read without adding a value to
seed. For a read from the initial context, the getter schema describes the
logical result and the editor uses the actual saved representation. Supplying
a missing register refreshes type-dependent inputs. With known source-written
values, discovery follows both pose-to-joint and joint-to-pose conversions
using the register's group and its selected frame and tool. A model-backed
write records the converted representation for later reads and `POS_REG_TYPE`.
Editable saved values and conversions that exceed the solver budget remain
open during discovery.

### Teach-pendant data

Caller-local TP numeric, string and position registers use the calling task's
explicit `teach_programs.callers` binding. Discovery follows the active numeric
output of `GET_TPE_REG`, the saved string capacity and the destination capacity,
and the TP position getters, setters and metadata queries. An early read points
to the physical TP program and register in the context editor. Editing a scalar
TP register refreshes discovery because the numeric kind or string length can
change which outputs the getter writes.

Discovery follows `OPEN_TPE` and `CLOSE_TPE` in the entry task and synchronous
linked routines. When a read through a handle can reach several saved programs,
the input template lists the possible positions or comments under their owning
programs. Positions addressed through a handle have separate edit locations
from caller-local position registers. Position getters require the matching
Cartesian or joint representation. Source writes preserve saved frame and
tool identifiers, and `AVL_POS_NUM` considers all configured groups. Adding a missing position refreshes discovery.

Discovery follows known `CREATE_TPE`, `COPY_TPE` and `SELECT_TPE` calls,
including catalog membership and the instruction count after
`DEL_INST_TPE`. Copying captures the source values and prior writes at the
time of the call. An early read of a copied position, register, comment or
writable header points back to its original saved program. A program created by
the source starts empty, and its positions must be written before they can be
read.

`GET_ATTR_PRG` and `SET_ATTR_PRG` follow the TP owner, comment, source name
and source version through edits, copies and known linked pause handoffs.
Copies carry the TP header values present at the time of copying. Explicit
`program_attributes` records remain attached to their own program names and
take precedence for those fields when configured. Editing a discovered TP header
refreshes discovery because its value can select a different branch.

Discovery follows small sets of literal alternatives for catalog operands and
header lookups, including choices assigned in branches or returned by routines.
With a known program and an unrestricted attribute selector, it considers the
supported attributes and the invalid-selector status. The inactive output of
a header getter stays intact when all possible selectors use the other output.

A copy with an unresolved source and a known destination leaves unrelated TP
programs available for discovery. An unrestricted overwrite destination
preserves the known source, selected programs, protected programs, and
programs with known open handles. Other eligible destinations may change.
Unrestricted creates and copies with overwriting disabled can make listing
results uncertain while preserving reads and exact-name listings for existing
programs.

`GET_TPE_CMT` and `SET_TPE_CMT` follow the addressed position across groups,
the comment's 16-character capacity and the receiver's capacity. A saved
position comment can be added or edited as a scalar. Edits refresh discovery
when the new length can change the getter's status. In a linked pause handoff,
the owning task keeps its handles while paused. The analysis follows reject
masks, rejects foreign handle operations, and releases the child's handles
at natural completion when the boundary is known. Discovery follows bounded
choices of handle, register number and position group. It also follows bounded
addresses for ordinary numeric, string and position registers and indirect
ports. A close using an unrestricted handle number can obscure which of the
task's handles closed, while keeping foreign handles and the allocation
sequence. With a runtime-selected open, discovery considers the valid access
modes and reject flags. It considers each saved target when the catalog is
small and known. A large or incomplete catalog can leave the new target
unresolved while preserving earlier handles. If possible allocation numbers
exceed the analysis budget, the new number remains unresolved. A nearby
`IF` or `SELECT` on the open status or handle keeps the new allocation on
successful paths and the previous handle on failure paths. A short sequence
of plain copies or literal assignments may precede the check. Later
correlations and unsynchronized access still use conservative analysis.

### Robot snapshots and range checks

`CURPOS` and `CURJPOS` can use the saved position or joint snapshot for the
calling group or an explicit group. Discovery follows supplied mask outputs,
joint padding and pose fields. With the portable DH model, `CURPOS` can also
derive a pose from saved joints and the selected frame and tool.

`IN_RANGE`, `J_IN_RANGE` and `CHECK_EPOS` use known source data, explicit
joint limits, or the saved DH model. Discovery bounds the solver work and
considers both branches when a result depends on run-time inputs or exceeds
that budget. Known `VEC`, `POS` and `MIRROR` values can feed these checks.
Discovery also follows `INV`, `FRAME`, frame composition with `:`,
`ORIENT`, `APPROACH` and `UNPOS`. A joint operand uses the portable DH
model and the frame and tool selected when that operand is evaluated.
`UNPOS` captures the converted pose before evaluating its output
selectors. For `>=<`, discovery and execution use the saved
`pose_tolerance` and any required `external_tolerance`. Missing
tolerances or unknown operands leave both branches open.

`JOINT2POS` and `POS2JOINT` use known operands and the calling task's
saved portable DH model. Discovery follows the pose, CONFIG, external-axis
array, joint and status outputs, including selected ARRAY rows and padded
joint widths. `POS2JOINT` can use an unset external-axis array when the
model has zero external axes. CONFIG text parsing and formatting supply
known values using the default format or an explicit saved group profile.

Direct Cartesian and model-backed conversions preserve known results in
assignments, routine value arguments and returns. This includes ARRAY and
STRUCTURE conversions, concrete shapes behind wildcard parameters, and known
missing non-geometry fields. Discovery uses the frame and tool selected at
each conversion. A direct assignment converts before selecting its
destination. A borrowed ARRAY receiver or ARRAY row uses its captured
destination shape. Converted routine arguments are private values, and
discovery follows their conversion before evaluating later arguments.

Retranslate existing generated Python to include the conversion metadata.
Discovery shares a solver budget across the elements of each aggregate.
Unknown operands and conversions that exceed the budget remain visible.

Discovery follows direct `$MNUFRAMENUM` and `$MNUTOOLNUM` assignments,
numbered and active frame/tool pose assignments, and subsequent reads in the
same group. It tracks whole rows, writable pose fields and JOINTPOS writes
with a saved portable DH model. Later `CURPOS` and Cartesian `IN_RANGE`
queries use the updated selection and rows. Where branches disagree or
selectors depend on unknown inputs, discovery reports affected reads and
keeps both possible branches. Independent groups and rows can still supply
known values. The editor retains the original saved robot configuration.

`GET_VAR`, `SET_VAR` and `VAR_INFO` can also use literal frame, tool
and selection paths in the empty, `SYSTEM` and `*SYSTEM*` namespaces.
They follow the same rows and selections as direct source assignments. Saved
variable bindings take precedence. Discovery follows transfer status and cache
entries, and `VAR_INFO` reports the stored pose representation without
allocating a transfer entry. Whole-pose JOINTPOS transfers use the calling
task's portable DH model and a bounded inverse solve. Dynamic paths, uncertain
bindings and conversions that exceed the solver budget remain review items.

`context_requirements` separately identifies services/addresses used even when
the source writes before reading. Bank sizes, routes, initial values, robot
models and successful runtime service statuses are never inferred from that list.

## Prepare an editable run document

```console
python -m karel2py.runner create .local/discovery.py .local/editable.run.json --discover
```

This saves the usual `inputs.context` and `results`, plus `inputs.template` with
the discovery report, input bindings and requirements. Variable bindings point
to whole-root values through `context_pointer` (a JSON Pointer relative to
`inputs.context`) and retain `root_path` and logical `selectors` for the
required fields or one-based KAREL indexes. An exact saved row and a field or
element selected through a different root can share a displayed path. The
editor labels their backing roots and applies each edit to its selected row.
Fill the values in `inputs.context`, then run the document normally. For the authored example set SELECTOR to true and SOURCE.B
to 41; SOURCE.A may retain its missing marker because the program writes it.

Preparation builds concrete scalar, ARRAY, STRUCTURE, built-in record and
JOINTPOS shapes. Missing scalars use `{"uninitialized": true}`; BYTE uses
`{"unknown_byte": true}`. Fields and cells remain independent. Whole roots are
deduplicated across selected inputs. No numeric zeros, Boolean choices, strings,
poses, register capacities or port configuration are invented.

Combine `--discover --context existing-context.json` to retain supplied values,
partial data, comments and unrelated services. Compatible root bindings keep
their original spelling and representation; conflicting root types reject
preparation before publication. Bank/port bindings point to existing or proposed
value locations, while absent services/counts, out-of-range addresses and
caller-default position groups require explicit review. Bank values remain
omitted until supplied. Physical-input adapters can supply port values without
an explicit logical `values` entry; such a pointer identifies the logical value
to edit if overriding it, rather than the physical sample row.

Binding status is `supplied`, `missing` or `unmapped` at preparation time.
Requirements and statuses are snapshots and do not refresh after JSON edits;
they never authorize execution or assert that a program is ready. Conditional
inputs may remain missing when their branch is not taken. Unsupported discovery
effects remain in `inputs.template.discovery.unresolved`. Actual runtime reads
and services keep their existing checks and failure behavior.

Preparation adds at most 32767 scalar leaves across new roots. Unsupported or
oversized roots stay unmapped with explicit requirements. Source bytes are
checked against the run document's pin during preparation; stale annotation
envelopes are rejected before running. Inputs and annotations survive failures
and replay unchanged. Preparation still never imports or executes the target.

## Refresh edited inputs

```console
python -m karel2py.runner refresh .local/editable.run.json .local/refreshed.run.json
python -m karel2py.runner refresh .local/editable.run.json .local/refreshed-v2.run.json --target .local/converted-v2.py
```

Refresh always creates a new run document. It reads `inputs.context`, preserves
the execution limits, pins the selected Python and starts with `results: null`.
It never uses final results as new inputs or imports/executes the target. The
original document, edited values and results remain intact. By default it reads
the saved target path, even if that Python has been regenerated. `--target`
selects a different module and can be used when the old Python is unavailable.

The refreshed `inputs.template` recomputes binding status and requirements from
the edited context. Its `refresh` section lists added, removed, changed and
retained source inputs. Source locations and binding status alone do not count
as an input-schema change. A changed type, root schema or certainty does.
Old context-only documents are supported, with `baseline_known: false` because
their prior source input catalog is unavailable.

`comparison_complete` requires complete catalogs on both sides. An entry missing
from incomplete current discovery is an unresolved comparison, rather than a
proven removal. An entry absent from an unknown/incomplete prior catalog is
similarly unproven as an addition. These appear in `refresh.changes.unresolved`,
separately from current discovery gaps. Retained context is preserved in either case.

Exact-schema roots retain their original values, spelling and representation.
Changed roots receive a checked new shape, then copy compatible data:

| Changed storage | Values retained |
| --- | --- |
| Same nominal STRUCTURE | Matching field names, recursively checked by type. |
| ARRAY | Overlapping logical coordinates when physical rank and ARRAY identity match; nested named components follow the same rule. |
| JOINTPOS | Common axis indexes; additional axes remain missing. |
| STRING capacity | An existing string that fits the new capacity; no truncation during migration. |
| Other scalar/kind/name changes | Missing markers, with the old value retained in the original document. |

PATH refresh can carry saved nodes through an added header or added fields
in the same nominal header. The node schema and existing header field types
must match. PATH ARRAY resizing also preserves overlapping coordinates when
the array ranks and identities match. New cells have empty node lists, and
new header fields use missing markers. Discovery uses the migrated shape
when evaluating node counts and transfers. Incompatible layouts can receive
fresh empty header templates for discovered header inputs. The earlier
document retains the old header and nodes.

New fields/cells remain missing. Removed inputs and unrelated context bindings,
services, bank capacities, values and comments are retained. A changed root's new
row carries its new schema; prior creation metadata remains in the original
document. No variable-owner rename, numeric conversion, bank allocation or robot
model is inferred. Unsupported schemas and storage limits remain explicit.

Root migration rows report preserved/missing leaf counts, the old source value
pointer and the new context pointer. Source pointers address the original whole
run document; context pointers are relative to the refreshed `inputs.context`.
Immediate previous-target identity and source-document path/hash provide
provenance without nesting older refresh histories. These checks do not
authenticate code or prove runtime readiness.

Existing outputs and source/target aliases are refused. Refresh detects source
document edits and target changes during preparation before publication. A prior
`running` marker must be resolved explicitly before refresh, as for replay.
Failed preparation or publication preserves the original; no execution is retried.
Review missing values and unresolved discovery effects before running the new
document. Conditional inputs can still remain missing on untaken paths.

### Refresh a linked run

Use `runner refresh-project` or desktop **Revise linked** with an explicitly
ordered set of replacement Python modules. The linked refresh reads the original
run's context and prior annotations, so it can work even if the old modules are
unavailable. The new module pins are checked before publication.
[Refresh a linked module set](run-documents.md#refresh-a-linked-module-set)

Linked refresh uses the same schema compatibility rules and keys storage by
the owning program and root path. Saved PATH roots with an exact or compatible
layout carry forward when needed by a whole or selected FILE transfer,
`PATH_LEN`, or a proved node edit. This includes READ destinations with no
initial fields to edit. A context variable without a matching discovered root
or PATH storage dependency is omitted from the new context. The `refresh.variables` row
points to its original value and marks it `not-discovered` if discovery finished,
or `unresolved` if discovery was incomplete. Even an omitted variable may be
needed by a path that analysis cannot model. Use the discovery report and
`refresh.changes` to review those gaps and supply values explicitly.

Shared offline service configuration, including saved bank values and file
fixtures, carries forward as explicit starting context. Newly discovered
requirements still need review. The refresh receipt records the prior entry and
ordered module pins, whose paths are relative to the prior document when possible,
plus the path and SHA-256 of that document. Editing or preparing the new run's
inputs preserves the receipt.

## Supported analysis

The analyzer follows source evaluation order for assignments, scalar/aggregate
reads, fields and bounded array/joint indexes, WRITE items, IF, WHILE, REPEAT,
FOR, SELECT and routine returns. It intersects definite writes across branches,
allows zero loop iterations where needed and tracks partial aggregate writes.
Small constant FOR ranges are expanded; uncertain loops widen address facts.
Internal calls preserve reference aliases and private value arguments, while
uncalled routines do not contribute inputs. `ARRAY_LEN` returns a static fact
when the selected logical dimension is known, including private wildcard ARRAY
parameters, returned arrays and array fields selected from routine results. This
can bound the existing small FOR expansion without reading missing cells.
`UNINIT` can resolve a branch when the selected fields are known initialized or
a leaf is known missing, including an unwritten routine local, a source-created
PATH record or a known SHORT sentinel. Initial values that can come from saved
context and conditional writes can leave the result unknown. A computed receiver
runs once before any dimension expression. Selectors are evaluated in source order.

Selections on detached array, joint and record results preserve known selected
fields in standalone and linked analysis. Selecting a known field can drive a
branch even when other fields in the result lack values. Consuming an unproven
scalar result is reported as a derived-value gap.

Private ARRAY calls retain known source dimensions and inherited STRING element
capacities while using the declared receiver's component layout and converted
terminal types. Reference calls keep their original locations. Private writes
never initialize caller storage. Matching concrete result shapes survive return
merges; disagreeing shapes retain only their declared constraints. No wildcard
size is invented. Conflicting known argument/result constraints remain explicit
shape gaps rather than publishing callee write facts.

Partial aggregate copies remain conservative: a later read of an unproven
private leaf is a derived-value gap, not a seedable local input. Conversions to
SHORT from another terminal type may create its missing sentinel and therefore
keep unproven leaves incomplete. Known-safe conversions and available BYTE/SHORT
sources retain their leaf availability. Scalar storage/result conversions also
invalidate uncast constants when truncation can change branch truth. Direct
private STRING arguments use their existing 254-character temporary capacity.

The [private ARRAY](../examples/discovery_private_arrays.kl) and
[ARRAY result](../examples/discovery_array_shape_results.kl) examples have
independent execution and discovery expectations; their
[regressions](../tests/test_input_discovery_arrays.py) require discovery without
target execution. These facts use the existing contract and report schemas.

Literal and propagated addresses support direct ports, numeric, string and
position registers, and statically named GET_VAR/SET_VAR data paths in the current or a
pinned linked program. For whole PATHs, PATH arrays and bounded row or plane
selections, discovery follows the captured source data and retains the
receiver's updated topology. SET_VAR captures its value before resolving the
status destination, so those reads can appear even if the named target is
unknown. In a checked linked task, discovery also follows bounded subscripts
of a returned PATH or QUEUE_TYPE array used as the SET_VAR source. The
returned array stays detached while subscripts run, and the selected value
stays captured while the status destination is evaluated. GET_VAR reads the
named source after its arguments have run.
Exact and compatible context-free layouts preserve known fields and missing
markers. Discovery can resolve status 0 for complete data, 12311 for
proved missing data and 3 for rejected layouts. For a fresh offline context,
discovery follows entry allocation and reuse across successful named transfers
and synchronous linked calls. The requested owner and path are case-insensitive.
Equivalent subscript spellings can have separate entry numbers. A transfer with
status 1 or 3 leaves the entry and allocation order intact. Branches can retain
the next number when they allocated the same number of entries, and retain a
specific entry when its number agrees across all continuing branches. New entry
numbers remain unknown when earlier operations could have changed the cache.
Discovery reports unproved topology and model dependencies and stops at a
proven output overlap. It checks the `GET_VAR` receiver before
looking up the named source and checks the `SET_VAR` destination after the name
resolves. A declared root with an invalid field or subscript yields status 1
without a transfer. An invalid `SET_VAR` destination still yields status 1
after source capture. Discovery can resolve typed bindings in the supplied
context. Declared globals take precedence. For an undeclared name, an exact
saved path takes precedence over traversal of a saved root. Missing external
bindings and unproved container shapes remain open for review. A field in a
retained old record or rebuilt retired slot can receive
status when its storage is disjoint from the live destination.

For fields of PATH headers and nodes, including PATH ARRAY cells, discovery
follows `GET_VAR` and `SET_VAR` through proven nested records, joint axes and
bounded array selections. It follows aggregate-field transfers when the
selected containers are present. After a node edit, a read-before-write
dependency retains the node's original saved address. A missing intermediate
container, invalid named PATH subscript or undeclared header yields status 1
and leaves the entry and destination untouched. A PATH ARRAY node lookup also
requires the node's other aggregate fields to be present. A missing scalar can
transfer with status 12311. Discovery follows whole selected headers and nodes
when their aggregate containers are present, preserving known fields and
missing scalar markers. Whole-node outputs follow captured list slots through
modeled edits. A wholly uninitialized record in a scalar PATH, or a wholly
uninitialized PATH header, can transfer with status 12311. Its whole-record
address also accepts a compatible replacement. A missing node record in a PATH
ARRAY rejects named lookup with status 1. When a whole-record transfer clears a
PATH slot, borrowed fields keep their original storage and whole-record
references follow the slot. Earlier reference arguments keep their captured
storage during evaluation of later arguments, including a named transfer's
status selector. Discovery follows checked PATH edits in direct routines
used for the owner, variable path, and scalar-array status subscript of
`GET_VAR` and `SET_VAR` when the starting topology and affected references
are known. A captured node slot follows the current list position.
A borrowed field keeps its original storage even when its node is removed.
A checked `COPY_PATH` in the same argument positions can replace the descriptor.
Previously captured slots and fields retain the old descriptor's storage.
Discovery also follows the already evaluated raw source of `COPY_PATH` and
the separately evaluated PATH base of a node subscript through a checked
replacement. The retained descriptor sees edits made before replacement and
writes through its borrowed slots afterward. A flattened ARRAY and node
subscript resolves the cell after evaluating both subscripts. A selected
aggregate READ with a PATHHEADER follows its writable PATH reference when
resolving the node. Initializing an uninitialized PATH record in the saved-run
editor refreshes the reachable inputs. Discovery reports unresolved compound
selectors, ambiguous edits, and unproved record storage.

In checked child tasks, bounded selectors can choose whole PATH or
QUEUE_TYPE cells and array prefixes in live banks. `GET_VAR` keeps its
selected destination through later status evaluation, and `SET_VAR`
preserves the source contents it captured before the status selector ran.

Discovery also tracks statically named scalar, record, and ordinary array
transfers. Equal-rank arrays copy the leading elements in row-major order,
up to the smaller element count. Discovery reports reads from only those
elements for a statically located source. A computed source can also read
inputs while constructing its result. The destination tail is preserved, and
only selected elements determine the missing-data status. A proved rank or
layout mismatch produces status 3. Discovery checks the source topology for a
rejected `GET_VAR` on a PATH or PATH bank and omits unused payload inputs. An
earlier `SET_VAR` source capture stays visible. A proved conversion failure
stops discovery before any receiver, entry, or status update. Destination fields
with special write guards remain conservative. A saved portable DH model
allows named joint and Cartesian transfers, including compatible records and
the selected ARRAY prefix. Discovery retains the cache entry and missing-data
status from the prepared transfer. A saved context with no robot returns
status 3 for a transfer that requires a model.

### Named routine arguments

Discovery follows direct `BYNAME` arguments with a known owner and path to
declared, saved or source-created data and PATH storage. The called routine
borrows scalar fields,
whole records, and proven ARRAY rows or planes. A whole PATH node or header
keeps its captured slot across later argument evaluation. A selected field
keeps its captured record storage. A blank owner selects the calling task
root, including inside a synchronous linked routine.

A successful `BYNAME` writes the lookup entry before evaluating later
arguments, using the same offline cache as `GET_VAR` and `SET_VAR`. Proven
invalid selections, type mismatches, and entry overlap stop discovery at
the argument. Targets with unsupplied external bindings, unsupported resource
storage, or unproved addresses retain an explicit discovery gap.

When an input template is prepared against a validated context, discovery
can follow `CREATE_VAR` with known names, schema, dimensions and pool.
Declared types are available from the executing module and pinned linked
modules. A successful creation makes the new data available to `GET_VAR`,
`SET_VAR` and direct `BYNAME` calls. Discovery follows known creation status
codes and carries matching storage through branch joins. Freshly created
values follow their runtime initialization rules and stay out of the input
template. Analysis reports a gap when creation depends on unresolved values,
repeat or callback order, or unknown capacity. Resource use continues to
require review.

With a validated context, discovery can follow `RENAME_VAR` and
`RENAME_VARS` when the names and bindings are known. A renamed saved value
keeps its original input pointer because the source run performs the move.
Subsequent named transfers use the new spelling and retain the lookup entry.
Existing routine aliases keep their captured storage, including when the
source creates a new variable under the old name. Branches with different
binding layouts leave affected lookups unresolved.

Discovery follows `VAR_INFO` for known ordinary variable paths, including
ARRAY prefixes and supported PATH fields and records. It publishes the type,
dimensions, string capacity and status, using known initialization facts
when available. When initialization is unknown, both flag-dependent branches
are considered. A metadata check alone creates no value input.
`GET_VAR`, `SET_VAR` and `VAR_INFO` can also follow explicit saved
`$` bindings. Discovery uses an exact saved path first, then the longest
matching saved prefix and its stored order. Values point to their backing
rows, including rows reached through a different system owner spelling.
Lookups that depend on a robot model or resource state may still need review.

With a validated context, `VAR_LIST` follows known program selectors, name
patterns, type filters, pagination, and output formats. It uses the current
names after source creation or renaming. On success it writes the page,
including empty tail elements. A known failure writes only the status.
Discovery retains the saved roots that may affect the page on refresh.
Dynamic selectors and unproved namespace or output storage are reported as gaps.

### Program metadata

With a validated context, `PROG_LIST` follows known patterns, type filters,
and offsets across the attached modules and saved program catalogs. A
successful page clears unused buffer slots and advances the optional cursor.
A cursor read before a source write remains an input. Failed pages preserve
the buffer, count and cursor.

`LOAD_STATUS` follows known loaded and initialization flags from saved
records and checked programs. When an attached program has globals whose
initialization cannot be proved, discovery considers both flag-dependent
branches. `GET_ATTR_PRG` follows known saved attributes, attached program names
and types, and source comments. Successful lookups write only the selected
attribute output and status. Discovery follows `SET_ATTR_PRG` writes to
supported offline attributes when the target and its activity state are
known. Activity and read-only checks preserve the prior attribute. If a
branch might add a previously absent attribute, the next read may return
either success or the missing-attribute status and preserves its receiver on
failure. Task activity with unresolved ordering still requires review.

Dynamic addresses, unsupported schemas/resources/services, host or linked
routine effects, handlers, nonstructured jumps, recursion, fresh uninitialized
routine locals and analysis limits produce explicit `unresolved` entries.
Unsupported effects invalidate strong write facts so later writes cannot hide
potential initial reads. Reports can remain useful when partial; review the
listed gaps before deciding which context values to supply.

`complete: true` means the bounded supported source-access analysis found no
unresolved forms. It does not prove successful execution, termination, arbitrary
Python coverage, complete host callback dependencies or native controller
equivalence. READ requires an explicit input provider and remains a reported gap.

Limits are 16 MiB of Python, 100000 analysis steps, 32767 storage facts, 2048
catalog entries, 32 routine frames and 32 iterations for constant `FOR`
expansion or a checked linked loop activation.
Contract construction has a separate 50000-node/100-depth budget; an oversized
contract is marked unavailable without rejecting an otherwise valid translation.
Limit exhaustion returns an explicit partial report.

### FILE operands

Explicit FILE statements expose the inputs used to select a FILE, evaluate
OPEN mode and endpoint strings, select PATH bounds and READ destinations, and
format or supply WRITE values. Discovery follows those operands in source order.
It finishes capturing a READ's destinations and formats before recording
possible writes from that READ.

An explicit predefined name such as `READ INPUT(n)` or `WRITE OUTPUT(n)`
reports the matching alias under `predefined_files`. Context preparation checks
whether that alias is bound. A declared FILE with the same name uses its normal
scope.

In checked linked child segments, `WRITE` resolves an explicit predefined
alias or the module's default alias through the saved `files` memory backend.
It resolves the alias before evaluating items and keeps it across pauses in
item and format routines. Text and binary formatting use the configured
attributes. Discovery tracks written bytes, the shared cursor, and explicit
`CLOSE FILE` for those aliases in its analysis state.
The file's byte capacity applies at publication, including the existing
length restriction for update mode. Close the predefined FILE in the source
to include its bytes in the saved run results.

A checked child also follows declared FILE variables and FILE ARRAY cells
through `OPEN FILE`, `WRITE`, and `CLOSE FILE` on the same memory backend.
OPEN captures the selected cell before its mode and endpoint run. Each of
those expressions can pause. A WRITE uses the captured cell's current
format while its items run, so an operand can open that same cell before
the batch is written. Explicit CLOSE releases the endpoint for another
handle. `GET_FILE_POS`, `BYTES_LEFT`, and `IO_STATUS` use the modeled
descriptor and cursor, including when selecting the FILE cell pauses.

For those memory FILEs, discovery also follows `SET_FILE_ATR`,
`SET_FILE_POS`, `BYTES_AHEAD`, and `CLR_IO_STAT`. A declared handle retains
its attributes across close and reopen. A seek to `-1` selects the end, and a seek
outside the file returns status `2` and preserves the cursor.
`BYTES_AHEAD` checks that the two output cells are distinct before writing
the available byte count and status. FILE selection, scalar arguments, and
output selectors can pause. Each completed operand is retained for the call.

`COPY_FILE`, `RENAME_FILE`, and `DELETE_FILE` also run in checked child
slices with a configured memory bank. The analyzer evaluates all inputs
and the status selector before applying the operation. It follows success,
missing source, destination conflict, and open-file status codes.
Wildcard batches use the supplied file namespace, including names added
or removed earlier in the run. Matching is case-insensitive and supports
the runtime's directory and filename substitutions. The analyzer checks
every match and destination before updating any names. An open file or
ambiguous match can reject the entire batch.

Later opens see the updated names, and copies keep the bytes from the time
of the copy. If retaining a copy would exceed the analysis budget, its size
remains known. Reads through a copied or renamed saved file retain the
original input address and keep the saved values editable. `CHECK_NAME`
uses the runtime's portable name validation. Wildcard operations on other
backends still require conservative discovery.

`FILE_LIST` uses the live in-memory namespace after the last selector
finishes. It supports formats 0 through 4 and applies the page offset to
sorted full names before formatting. Memory metadata rows use the current
byte count and a blank timestamp. The chosen STRING ARRAY or row stays
bound while later count and status selectors run. A short page fills only
the returned cells. An empty page sets count to zero, and a rejected page
preserves the count and the array. Overlapping count and status outputs
leave the handoff unresolved.

`MOVE_FILE` follows exact and wildcard moves between RD and FR names in the
memory bank. It checks the complete batch for open files and destination
collisions before changing any names. Subsequent opens, listings, and
`PRINT_FILE` calls see the moved files under their new names, with saved
dependencies on the original inputs. `PRINT_FILE` verifies the readable
ASCII snapshot and tracks status without producing output during discovery.

`COMPARE_FILE` captures its result FILE before later operands select the
count and status. When both closed sources contain known program-written
bytes, discovery uses the runtime's ASCII or binary report formatter. It
tracks the report bytes, difference count, and output cursor. A missing or
busy source updates only status.

For binary comparisons of editable or untracked bytes, discovery can
establish success when the largest possible report fits at a known cursor
in a program-controlled destination. The fixed JSON header and ranges
outside the possible overwrite stay available to binary reads. Discovery
retains file size bounds through closes, moves, and copies. These bounds
support fixed-offset seeks and writes, including updates within the minimum
file length. The size becomes exact when a write reaches the upper bound.
A binary comparison of one closed file with itself has a known zero
difference and a known report. For comparisons of distinct editable files,
the difference count, variable report fields, and resulting cursor remain
unknown. ASCII comparisons that depend on editable bytes still use
conservative discovery.

A checked routine can borrow a scalar FILE, a whole FILE bank, or a selected
row or plane, including through pinned source linkage. Argument selection
captures the original descriptor or cells before later arguments run.
Open ARRAY formals inherit concrete dimensions, and fixed or named formals
are checked at call entry. Forwarding retains the same descriptor state and
cursor. A predefined alias passed directly to a FILE formal retains its
configured binding. `ARRAY_LEN` can inspect a FILE bank or view without a
backend, and `UNINIT` tests whether the selected FILE is closed.

A checked `READ` from a memory file can capture scalar,
ordinary ARRAY, and named STRUCTURE destinations. The FILE selection,
destination subscripts, and format expressions can pause. Each destination
is retained before its format expressions run. Discovery validates the
complete text or binary batch before recording destination initialization
and the new cursor. Modified file images follow seeks, overwrites, truncation,
and close and reopen. In append/read mode (`AP`), reading is available after
a successful nonempty write. Files created or truncated by the program can
supply known values to subsequent branches. Saved bytes remain editable,
so values read from a file that still depends on saved bytes stay unknown
during discovery.

With known PATH storage, memory FILE `READ` also accepts whole PATHs, selected
headers or nodes, ranges in either direction, and PATH banks or rows. The
transfer uses ordinary scalar, ARRAY, and STRUCTURE fields in declaration
order. Range bounds can pause and run before the current PATH records are
selected. Discovery keeps those records' captured fields while formats and
later destinations run. A format routine can remove a node without changing
which storage receives the previously captured values.

Bare PATHs, whole PATH banks, and named ARRAY components passed by reference
retain the caller's storage through pauses and pinned routine forwarding.
Grouped PATHs and flat row or plane arguments with matching schemas capture
private copies before later operands run. Discovery retains shaped records
with uninitialized scalar fields so later reads can fill them. `PATH_LEN`
uses the selected PATH's current node count after its selectors finish.
`ARRAY_LEN` uses the bound bank's concrete dimensions.

For matching schemas, assignment snapshots a PATH, bank, or bank slice before
the destination selectors run. `COPY_PATH` retains the selected source
descriptor while bounds, destination and status selectors, and the optional
flag are evaluated. It follows whole copies and inclusive ranges in either
direction, including a known out-of-range status. A bounded PATH `WRITE` also
keeps the source descriptor selected before its bounds ran. These transfers
can follow a descriptor replaced by another checked `COPY_PATH`.

A direct PATH subscript keeps the descriptor loaded before its index runs.
Discovery follows bounded index results into scalar field reads and
`UNINIT`, including header index zero where the schema allows it. An
in-place node edit changes the loaded list. If the index pauses and a
checked `COPY_PATH` replaces the descriptor, discovery checks bounds and
selects the record from the original list. A routine can borrow a whole
node or header through a bounded direct or bank subscript. A borrowed node
slot keeps its original list and position through later arguments, even if
that position becomes vacant and a later append fills it. Passing a selected
record by value captures a private copy before evaluating later arguments.
The copy preserves uninitialized fields, including in calls that also take
a live record reference. Reads and assignments through an old field use that
record's storage. A bounded index into an ordinary ARRAY field can pause
while the selected node is deleted or its PATH is replaced.
Discovery reads the selected record, including in-place edits to that ARRAY.
This also applies to headers and nodes selected by bounded bank coordinates.
Flat bank coordinates, including chained coordinates normalized to a flat
list, select the PATH cell after all their index expressions run. For
scalar field and whole record assignments, discovery keeps the value
evaluated before the destination indexes run. The source can come from a
bounded PATH subscript or a routine that returns a record after pausing.
When assignment copies a shaped record, discovery retains uninitialized
leaves so `UNINIT` can check the copied cells. A routine with scalar parameters
can keep a bounded PATH field as a writable argument across later pauses and known
descriptor replacements. This includes scalar elements of an ordinary
ARRAY field. `UNINIT` can follow the same saved record through bounded
subscripts and check the selected element without reading its value.

Checked routines can return detached PATHs and PATH ARRAYs with matching
schemas. The return captures records before the routine's local storage is
released. These results can feed assignments, value arguments, `COPY_PATH`
sources, and bounded `WRITE` transfers. Selectors and `PATH_LEN` or
`ARRAY_LEN` use the returned records and concrete dimensions, including
after another pause. Assignments and `PATH_LEN` or `NODE_SIZE` queries
can select a cell from a detached PATH array with bounded subscripts,
including inside a checked loop. A returned PATH can carry shaped records
whose scalar fields are filled later by a FILE read.
A routine's returned PATH can also supply a header or node selected by a
bounded, pausing subscript. This works for scalar reads, `UNINIT`, writable
references, and whole-record assignments. Discovery retains the PATH snapshot
before running the subscript, including when the PATH came from a forwarded
array cell. A record selected from that snapshot can also be passed by value
alongside a live record reference while later arguments pause. Header index
zero requires the checked header layout.
`WRITE` can wait for a PATH, PATH array, or queue producer that pauses in
different checked branches. It captures the returned value before evaluating
range endpoints or formats. A PATH range keeps its forward or reverse order
and checks both endpoints before evaluating a later format.

Checked memory FILE reads cover writable CONFIG fields, VECTOR components,
JOINTPOS axes, XYZWPR and XYZWPREXT records, and complete POSITION records.
They can appear in standalone variables, ARRAY selections, or PATH headers
and nodes. Whole values consume fields in declaration or axis order. A
destination captured before a selector or format expression pauses keeps its
original cells. Discovery applies the runtime's CONFIG turn limits and checks
each POSITION orientation together, including in a batch with multiple poses.
It tracks the same normalized orientation for values read from
program-written bytes. Values from saved bytes stay editable. A failed decode
or validation leaves the cursor and all destinations intact.

In a checked child, `CANCEL FILE` can target an idle, open memory descriptor,
including a cell selected by a pausing expression or a configured predefined
input. Discovery keeps the existing cursor and follows subsequent operations
through the same descriptor. Cancellation of a pending transport operation
continues to require execution-order evidence.

Memory FILE `READ` can also replace values in initialized queues and selected
queue banks. Banks are visited in row-major order, and initialized
queues with no entries consume no fields. A batch needs at least one existing
entry per queue transfer. Each queue capture must still match at publication.
A successful read preserves entry IDs and sequence, releases the previous
backing ARRAY binding, and leaves that ARRAY's contents available for ordinary
reads and writes. Later queue operations can bind a different backing ARRAY.
Values read from saved files stay editable through queue copies and removals.

Initialization can come from the source or a matching typed queue in the run
context. A synchronous linked entry can restore an imported queue from its
pinned owner's context. Discovery uses saved entry IDs, order, and sequence
for queue operations and keeps entry values editable. Project refresh retains the
compatible queue or bank root when discovery uses that saved state.

Linked entries and checked child segments follow queue edits with editable
initialized INTEGER payloads. With known storage and entry IDs,
`APPEND_QUEUE`, `INSERT_QUEUE`, and `MODIFY_QUEUE` keep the value editable
while tracking ordering, IDs, status, and the backing ARRAY. A full queue
still returns its capacity status and preserves the entry output.
`COPY_QUEUE` and `GET_QUEUE` carry editable values to their output cells.
Programs can use these checks without a FILE backend. For an editable
`MODIFY_QUEUE` selector, discovery tracks the old and replacement values
for each reachable entry. It retains the ordered IDs and sequence and
records both the success and miss statuses when either can occur. This
works without enumerating all possible selected entries. Edits with BYTE or SHORT selectors exclude IDs outside the
selector's initialized type range. An edit that can only miss preserves the
original entries and reports a miss. `COPY_QUEUE` follows known alternatives and
editable BYTE controls. Signed controls can use proven nonnegative ranges
from expressions such as `n MOD 256`, `n AND 255`, or `ABS` of an initialized
SHORT. These ranges survive checked scalar assignments, linked INTEGER
results, and branches that all establish a range. Synchronous entries and
linked routines follow checked `IF` guards built from Boolean variables,
integer comparisons with constants, short-circuit `AND` and `OR`, and Boolean `NOT`.
A guard can use captured ordinary ARRAY cells passed by reference to a routine.
For example, `IF (selector >= 0) AND (skip >= 0) THEN` permits a guarded copy.
If the first comparison can fail, a skip read confined to the second
comparison is conditional. A branch that assigns zero only for negative
values permits a later copy. Discovery follows a bounded number of guard
paths and preserves queue state across the join when entry IDs, sequence,
and backing storage agree. A later use of a queue whose state diverged
remains partial. Copy discovery considers
only matching queue IDs and the possible miss, even when the integer range
is much larger than the queue. It groups combinations that start at the same entry.
When many starts are possible, it combines the shortest and longest prefixes
to determine which cells are always written and which can retain their
earlier values. The count and status reflect the possible outcomes. A copied
cell keeps a known value if its possible sources span a run of that value.
Copy controls that could be negative, differing queue IDs or order after an
edit, and unproven storage or capacity still yield partial reports.

Synchronous linked discovery also follows queue and memory FILE statements
in `SELECT` cases with fixed or computed labels. Discovery uses known values,
finite choices, and integer ranges. For wide integer selectors and labels it
splits the selector range where possible first matches change. Discovery
captures the selector once, then evaluates every label in source order before
choosing the first match. A label routine can update the live selector while
dispatch still uses the captured value. With read-only labels, a named
integer selector and a case's single named integer label retain the bounds
of a possible match. An integer selector built from one cell and integer
offsets also narrows that cell when discovery follows the matched arm or
`ELSE`. A checked STRING selector uses earlier equality and
inequality tests to rule out cases. A match supplies the exact value for the
selected cell and, for a single named STRING label, that label. The `ELSE`
arm excludes values guaranteed to match while allowing a computed label to
miss. Fixed labels allow the same analysis for checked record fields and
array cells in linked child tasks, including through a synchronized pause.
Discovery can compare checked STRING variables, fields, and array cells.
When either operand has bounded values, it narrows both cells on a match
and excludes incompatible values on a miss. Discovery retains equality
between editable cells. Equal cells share bounded values, excluded strings,
and the smallest declared capacity, including through a chain of equality
comparisons. One proven inequality also rules out matches between the two
groups of equal cells. If one group later has a single known value, discovery
can exclude that value from the other group, including in literal `CASE`
labels. An operation requiring a concrete value can still leave discovery
partial when no equal cell has a bounded value.
A selector and label that address the same cell always match. A later
label is still read after an earlier match, so an invalid late address can
leave discovery partial. Linked child arms can retain the comparison facts
across a synchronized pause.
STRING labels longer than the selector's capacity cannot match.
`ELSE` follows the remaining integer ranges. Exhaustive Boolean cases can omit `ELSE`. A possible unmatched selector
without `ELSE`, a label whose possibilities cannot be narrowed, or too many
feasible paths can leave a partial report. The general staged analysis considers computed
label options independently when their values are correlated.

When synchronous `IF` or `SELECT` arms rejoin, discovery can keep bounded
alternative contents for memory files with compatible descriptors, names,
and saved-file origins. Later binary and text reads validate each retained
version at its possible cursors. Common values stay known and differing
initialized values stay editable. Each version keeps its length and its
resulting cursors so that sequential reads can continue even when token
widths or lengths differ. Availability queries retain a common count when
all versions have the same bytes left, and a checked seek can reset the
cursor. Discovery keeps up to eight file versions and up to eight paired
positions per open descriptor. A read stays partial if any possible cursor
can run past the end or if only some versions yield an uninitialized value.

Text and binary writes use each retained cursor and check capacity before
updating the images. A branch can leave a mix of fixed offsets and EOF
positions, with each EOF tied to the length of its file version. Append modes
use that version's EOF even after a seek. A write after
`SET_FILE_POS(file,-1,status)` can also use EOF in a writable non-append
mode. When the length is only bounded, discovery checks capacity at the upper
bound and preserves the known prefix. Bytes written at a variable offset
remain unresolved for absolute reads. `BYTES_AHEAD` and `BYTES_LEFT` return
zero when every retained cursor is at EOF, even when `GET_FILE_POS` is unknown.

`UD` updates must fit within every version at its own cursor. `COMPARE_FILE`
reports also follow the retained destination offsets when their exact size
or upper bound fits. If a variable-length report ends inside a file, discovery
keeps the cursor's possible range. Follow-up writes and reports check capacity
at the latest possible starting offset. Bytes outside the possible write
region keep their previous values. `GET_FILE_POS`, `BYTES_AHEAD`, and
`BYTES_LEFT` supply integer bounds for supported guards on those values.
Discovery can also retain the original bytes around a variable cursor.
Those bytes are available from the end of the actual write, so a binary or
text read can proceed when every possible start yields a valid read.
Discovery checks up to 32 starts per read. It keeps matching values and
can recover an exact cursor when reads reach the same record boundary.
An absolute seek uses the absolute file image. Discovery stays partial if
any candidate read needs untracked bytes or exceeds the file length.

For a file proven ASCII, text discovery can read complete records and fields
with known boundaries before a tail with untracked contents or length. A
number can end at known whitespace, and a fixed-width field can end at its
declared width. Discovery checks that a possible escaped quote cannot extend
a quoted field. A requested `CR` still requires a known record terminator
and a known cursor after it, including the LF in a possible CRLF pair.
A potentially non-ASCII tail keeps discovery partial because runtime text
reads decode the entire remainder.

Memory file reads can carry up to eight distinct Boolean, string, or integer
values into later `SELECT` cases. Discovery can keep bounds when there are
more integer values. An integer guard can also constrain a later write and
reread of the same checked binary field, including after a named copy. A
partial overwrite discards that field's bounds. Bytes from an editable
saved file remain editable, so discovery cannot use the saved sample alone
to narrow a selector.

In a checked entry program, ordinary scalar array reads, assignments, and
memory FILE `READ` destinations can use finite index choices or small integer
ranges, including flat multidimensional subscripts. Discovery checks up to 24
index combinations per selector.
A read can need any of the candidate cells. A write to multiple possible
destinations keeps each cell's prior value on the paths that select a
different destination. A later read can therefore still need the prior
value as a conditional input. A selection stays partial if any possible
index is out of range or the number of combinations exceeds the limit.
For FILE `READ`, discovery captures possible destinations before evaluating
format operands. The decoder consumes one field per destination and publishes
the abstract writes in field order after validating the transfer. A bounded
selector can also choose a row or plane of an ordinary array or an element
that holds a data record. The decoder consumes one instance of the aggregate's
fields and updates those fields together in each possible destination. Each
whole `POSITION` still needs a valid orientation in every retained file
variant. An editable binary `CONFIG` turn field needs proven values or bounds
within the supported turn range.

A checked routine can take a bounded scalar cell, data record, or named ARRAY
element by reference. Discovery captures the location before evaluating later
arguments and follows the rest of the call for each possible selection. Direct
index variables retain their captured values on each path until source code
changes them. This lets repeated references use the same selected storage and
keeps read-before-write inputs conditional when only some choices need them.
Flat ARRAY row and plane arguments passed by value capture private data before
later arguments run. Discovery joins checked memory FILE effects and scalar or
data aggregate results after the call. Aggregate results must have the same
concrete schema across the possibilities. In a checked child, a routine
can pause while selecting an ordinary record or array row to return.
Discovery keeps the returned copy, including missing scalar fields, while a
later destination selector or routine argument pauses. A forwarding routine
uses the same return checks. Checked integer addition and subtraction can
retain small sets of field values for later selectors and `SELECT` cases.

A bounded FILE array selector can bind a FILE cell or row passed by reference.
Direct memory-file operations also follow each possible FILE cell. Discovery
captures the descriptor before evaluating later arguments or transfer operands.
In a checked child, a read-only selector that rounds or narrows a bounded REAL
can keep multiple descriptors on separate paths for direct file operations
and reference arguments. Each path keeps the selected descriptor if a later
argument, format operand, or output subscript changes the index source or pauses.
When a checked `SELECT` helper maps the argument's numeric ranges to
different FILE cells, a guard can retain the argument range for each cell
through a pause. A later read can use that range while the argument stays
unchanged. A write makes discovery use the new argument for the next lookup.
Checked helpers retain ranges for both early returns and paths that continue
to a later return. They can intersect ranges through nested or sequential
`SELECT` statements and keep the range when a return occurs inside a checked
loop.
Inside a checked helper, the active `CASE` range also constrains comparisons,
arithmetic, nested labels, and loop tests and bounds. Discovery can carry the
constraint through a local copy, a checked integer offset, or a rounded or
truncated value. It tests disjoint ranges separately. A reassigned local uses
the proof for its new value.
A later `SELECT` can also dispatch on a finite integer result from an earlier
`SELECT` assignment or a checked helper call. Each arm recovers the original
argument ranges for that result, including separate ranges that produce the
same result. Checked integer offsets and reflected expressions such as
`10-chosen` can use the same proof through local assignments, returns,
and loop bounds. Unary negation and subtraction from a constant preserve
the case mapping for rounded or truncated values, with integer overflow
checked before discovery uses that mapping.
Numeric `IF` comparisons can split the same argument ranges and carry
them through either branch or an early return. They can compare the argument,
a rounded or truncated value, or a finite result from an earlier branch
with a known number. Boolean `AND` and `OR` test the right operand only on
paths where Pythonic execution reaches it.
An `IF` can also compare two values derived from the same argument.
Discovery tracks integer offsets and reflections, values produced by the
same rounding operation, and finite `CASE` results whose argument ranges
overlap.
Checked Boolean helpers can return the argument ranges for `TRUE` and
`FALSE`. Assigning or forwarding that result preserves those ranges,
so an `IF` or `SELECT` can use them to narrow the FILE selection.
Passing a Boolean expression directly by value preserves the same ranges.
When the short-circuit decisions have disjoint ranges for the same source,
discovery splits the ranges before requesting a new read. Skipped paths
keep their input state, and reached paths use the narrowed range to resolve
the address. Discovery keeps each source's exact condition while evaluating
the staged expression. Reached and skipped paths can have overlapping
scalar bounds when their rounding conditions make them disjoint. A fresh
expression reads the current values, including writes after a pause.
Computed subscripts can use the captured conditions. A checked helper can
use proven ranges from several by-value arguments in its branches and loop bounds,
and forward those ranges to another checked helper.
When resolving a later indexed argument narrows a source shared with an
earlier scalar argument, discovery applies the narrower range to both.
This also applies when passing the indexed argument by reference or
forwarding the arguments to another checked routine.
A subscript selected earlier in the expression also passes its exact
source windows to later subscripts and scalar arguments. For example,
if `ROUND(x)=TRUNC(x)` selects an array element, a later test on that
path keeps the rounding condition across the full range of `x`.
For checked multidimensional selectors, discovery applies shared-source
constraints one dimension at a time. It counts feasible paths toward the
case limit and keeps any reachable out-of-range coordinate unresolved.
Checked integer expressions also preserve the relationship in
`ROUND(x)-TRUNC(x)` and its offset or reflected forms. The difference
selects from at most three values and carries the corresponding input
ranges into later arguments. Each operand must pass its own range checks.
When a checked FILE guard narrows a REAL with a rounding condition, the
condition stays with that value across a synchronized pause. A later
read-only subscript can use that condition or ordinary INTEGER and REAL
bounds from a scalar variable, record field, or array element to resolve
a bounded set of indices. A nested lookup carries the bounds used to
reach its cell into the remaining FILE subscripts.
Discovery follows each selected file and its cursor through the current
continuation, including when passing the selected file to a linked
routine. Writes to the source, including through a reference, replace
its facts before the next subscript is evaluated.
Read-only selector helpers can also bind a scalar variable, array element,
or record field by reference. Discovery checks the address at the call
site, including computed subscripts, and reads the selected value only
when control reaches a use. Checked `IF`, `SELECT`,
early returns and bounded `WHILE`, `REPEAT`, and `FOR` loops can defer reads
when proven argument ranges separate the reached and skipped paths.
The analysis also preserves the capture order of `EVAL` in a `REPEAT` test
and makes the initialized counter available to the final `FOR` bound.
When the paths overlap or the loop cannot be bounded, the analysis leaves
the selector unresolved.
Comparing a Boolean expression with a Boolean literal preserves those
decisions, including when the comparison reverses the result. A checked
`SELECT` can dispatch directly on a short-circuit expression and use
its narrowed argument ranges in the selected arm.
When a varying Boolean or finite numeric `CASE` label shares the selector's
argument ranges, discovery follows the first matching arm for each feasible
combination. This also works with a constant selector and labels that share
one source. Every label is still checked, including labels after a match.
Checked integer offsets and reflections can also be compared in their shared
source coordinates, including values returned by helpers and integers widened
to `REAL`. Operands derived from the same `ROUND` or `TRUNC` result are
compared in that integer domain, then converted back to argument ranges for
the selected arm. When `ROUND` and `TRUNC` use the same argument, a
comparison in `IF` or `SELECT` can intersect their source ranges if both
sets of results fit the analysis budget. For wider ranges, matching signs
can rule out comparisons using the one-unit difference between the
operations. Opposite signs compare the sum of the two rounded values
against a threshold and recover its argument bounds without enumerating
the whole range. This preserves ties in `ROUND` and truncation toward zero.
Alternating matches retain their allowed rounding difference through
Boolean assignments. Later comparisons and `CASE` labels can narrow
those ranges without expanding every interval.
Finite helper results can be compared with these offsets, reflections, or
rounded values in the same `SELECT`. A match narrows the shared source for
the selected arm, and a miss passes the remaining ranges to the next label.
Checked `WHILE` and `REPEAT` tests can split those ranges as well.
Each exit keeps its local values and argument range while other paths
continue. Branches that return from the loop retain the same proof.
`REPEAT` keeps its first `EVAL` samples for later tests. Discovery leaves
a loop unresolved when a feasible path exceeds the analysis iteration limit.
Checked `FOR` loops follow bounded alternatives for the first and final
values in either direction. The final bound sees the initialized counter,
including on paths that run zero iterations. After the loop, discovery keeps
locals initialized on every continuing path and relates their values to the
argument ranges at those exits.
Widening an integer to `REAL` in a checked helper keeps its connection to the
original argument through by-value calls, local copies, and return values.
Fractional `CASE` labels cannot match a widened integer. Converting that
value back to an integer preserves any earlier rounding or finite case mapping.
The same proof applies to file service operands. `COMPARE_FILE` can retain a
selected report descriptor and its count destination, `FILE_LIST` can retain a
selected catalog row, and file procedures such as `BYTES_AHEAD` can retain a
selected output cell. Output references are checked for overlap before results
are written.
For checked file operations with multidimensional addresses, discovery can
retain a bounded index before the next index calls a routine that pauses or
changes its source. It resolves the full address after all indexes run.
This includes FILE queries in scalar assignments, `IF` tests, `SELECT` values,
scalar `WRITE` items, and value arguments to local and linked scalar routines.
Previously evaluated operands retain their values during pauses, and Boolean
operators still skip a right operand when short-circuiting applies. In scalar
calls, captured reference arguments still point to live storage while value
arguments retain the values observed at evaluation.
Scalar routines can also return query results through local forwarding routines
after a pause. The caller retains earlier operands and receives the checked
return value when the routine completes.
Checked read-only scalar helpers used in subscripts or wait preparation
apply the same first-match rules to their parameters and locals. Equivalent
numeric labels and same-cell integer offsets rule out impossible arms. If
several arms are feasible, analysis keeps their common scalar facts and
small sets of differing integer return or local values. An arm can return
while other arms continue to a later return in the same block. Discovery checks every label before
dispatch. It validates each possible subscript and requires every feasible
path to reach the same numbered pause wait.
A `SELECT` with a known scalar value can retain that value and its first match
across a pausing `CASE` label. FILE queries in a label can pause during index
evaluation. Later labels still run in source order before the selected arm.
In checked child tasks, discovery can also follow small finite sets of
selector values through pausing labels and arm bodies. Discovery narrows
the source cell of an additive integer selector before the first label runs.
A label can update the live selector variable while matching still uses the
earlier value.
For a wider bounded integer range, the child can use a private cell and
literal additions or subtractions as the selector. Numeric constant labels
and labels built from the same cell partition the range in first-match
order. Discovery keeps each arm's source constraints through its pause and
checks that all feasible arms agree on whether the task pauses or finishes.
Discovery can also carry the captured integer range through labels that
pause or update the live source. It applies first-match rules as each
checked label returns a known value or a bounded set of integer values.
Earlier read-only labels can narrow the source before the first effectful
label runs. Later labels still run in order after a match. A checked read
of `BYTE`, `SHORT`, or `INTEGER` storage can supply its declared range to
either operand. The range excludes reserved storage values. Computed
labels without proven bounds still require review.
The captured selector, a label result, or both can also carry a bounded
`REAL` range across a pause. Two signed zeros compare as equal in
`SELECT`; discovery keeps both signs possible for a range narrowed to zero.
A `REAL` label against an integer selector matches only at integers inside
the label's range. For a bounded `REAL` selector and a wide integer label,
discovery separates the integral and fractional selector values where the
label could match. Both subsets continue through later labels, including
labels that pause, without enumerating the integer values.
If a `CASE` label has a small set of possible values, discovery branches on
the captured result when it could change the first match. This also works
when the value comes from a routine that pauses before returning. For a
known selector and a narrowed integer label range, discovery splits the range
at the matching value. A named label retains the applicable match or miss
range on each path. Discovery can also use a label built from one integer
cell, integer literals, and addition or subtraction to narrow that cell.
Later labels still execute once per path before the matching arm. A later
write updates the live cell while preserving the earlier match.
A linked call keeps borrowed FILE cells or rows and evaluated scalar arguments
through later pauses. Bounded selectors can also bind PATH and QUEUE_TYPE
cells or declared bank rows by reference. The caller keeps those references
through pauses in selectors and later arguments. The callee uses the live
contents of the selected cells when it starts.
For PATH and QUEUE_TYPE cells and flat ARRAY prefixes passed by value, a
bounded selector takes the private snapshot before the next argument runs.
Pauses in the selector and later arguments preserve that evaluation order.
One call can hold live collection references and private collection values
in either order. On resumption, each argument keeps its original passing mode.
Selectors that can have side effects continue through staged evaluation in
source order.
Compatible descriptor states can join with distinct file images and cursor
positions. `GET_FILE_POS` and `BYTES_LEFT` retain finite results when each
retained cursor or remaining length is exact. A later operation remains partial
when discovery cannot prove its descriptor state on every path.
Different descriptor lifecycles can retain unrelated handles and file images.
Direct `UNINIT` tests in checked `IF` guards and `SELECT` with read-only labels
refine the descriptor for each branch. Guards can combine the test with
Boolean fields or array cells and scalar comparisons. Guards can compare
Boolean cells, bounded STRING choices, and known finite REAL values.
STRING equality and inequality also work with editable operands. Discovery
keeps the matched value or rules it out when an operand has bounded values.
For two editable cells it can retain equality or inequality across a
synchronized pause. A later guard can narrow one cell and another cell
proved equal to it can supply that value to a FILE subscript or an
aggregate read. A known value on the unequal side rules out the same
value in the other cell. The comparison survives a branch join when all
continuing paths prove it, including proofs through different equal cells
or known values. For equal cells, the joined length limit covers the
longest value allowed on any continuing path. A write to either cell
discards the relation, including a write through a routine reference or
enclosing aggregate.
An ordered comparison of an editable STRING cell with a literal narrows its
ASCII lexicographic range. Discovery accounts for STRING capacity, inclusive
and exclusive endpoints, and equal cells that share the range. A small range
can supply concrete values for an exhaustive `SELECT`, and a larger one can
rule out labels outside the range. The range can survive a branch join and
a synchronized pause. Writes to the cell discard its previous range.
For ordered comparisons between cells, a finite operand is split into
its possible values so the guard result stays associated with the value
that led to it. With two ranges, discovery narrows each operand using the
other operand's endpoints. Disjoint ranges can settle the comparison,
and a strict outcome establishes inequality for later `CASE` dispatch.
Later guards can reuse the proven order, including reversed comparisons
and comparisons across a chain of cells. A bound learned later can narrow
another cell through the retained order. Each strict comparison advances
to the next representable value in its direction, using the capacity of
the cell it narrows. For example, between `'B'` and `'C'` a
`STRING[2]` cell can take `'BA'`, while a `STRING[1]` cell has
no intermediate value. These bounds can rule out `CASE` labels or give
a singleton STRING value for a FILE subscript. Cells connected by a
cycle of inclusive comparisons must all hold the same value. Discovery
shares bounded choices, literal exclusions, and the smallest known
STRING capacity across those cells. A branch join retains the order
proved on every path and uses the inclusive bound if any path permits
equality. The order is available after a synchronized pause. A write to
either compared cell, including through a routine reference, discards
the relation. Discovery preserves values, lexical bounds, exclusions, and
comparisons already proved between unchanged cells before applying the
write. This includes comparisons proved through an intermediate cell
that the write replaces. Those facts can also survive a routine returning
and discarding its local STRING cells. Checked Boolean routines can return
from an IF, fall through to a default return, or return a supported Boolean
expression directly. A checked wrapper can forward a call's result in
its return expression, including through NOT or a short-circuit AND or OR.
These operators can also combine routine results directly in the caller.
Discovery keeps each outcome associated with its facts, evaluates operands
in source order, and skips later operands when a short-circuit result is
known. A routine result can also be passed by value to a checked call.
Discovery keeps each outcome through the remaining arguments and the
callee, including procedures that write to the caller's storage. It follows
the caller's IF or SELECT before joining the paths. A checked integer routine
can also supply a FILE array subscript, including when its result depends on
a Boolean argument or participates in checked integer arithmetic. Discovery
evaluates multidimensional subscripts in source order and keeps the chosen
descriptor with that path through the FILE operation. Within a short checked
continuation, later FILE statements and `UNINIT`, `BYTES_LEFT`,
`GET_FILE_POS`, or `IO_STATUS` queries can recompute that receiver with
scalar routines that cannot suspend. The first FILE argument to
`SET_FILE_POS`, `BYTES_AHEAD`, `SET_FILE_ATR`, or `CLR_IO_STAT` can use
the same selectors. Discovery keeps the descriptor and cursor associated
with each path, including when a query feeds a checked comparison or a
synchronized pause falls between a seek and a read. Each selector runs in
source order using current values. A selector helper can itself borrow
a FILE, a FILE bank, or a row by reference. It can query initialization,
position, status, and available bytes on those handles. Checked memory
FILEs also support seeks, read-ahead counts, status resets, and setting
attributes before open from inside a selector. Later arguments preserve
the identity of any already selected FILE cell. Nested FILE operations
retain their branch-specific outputs through the outer selector. For
example, a guard can compare a `BYTES_AHEAD` result with a later
`BYTES_LEFT` query through the same recomputed subscript. A position
query on a closed descriptor leaves discovery partial.

A checked subscript helper that writes or pauses can return a bounded
integer result. Discovery uses the captured result when checking the
remaining subscripts, including for queries, output arguments and
borrowed FILE references. A possible out-of-range result leaves the
address unresolved even when a particular replay chooses a valid cell.
For ordinary arrays of records, FILE output arguments also retain the
selected record while later field and array selectors run. This covers
scalar destinations such as a byte count or copy status and array
destinations such as a `FILE_LIST` buffer.
Text and binary `READ` also keep bounded ordinary array and record
destinations with the earlier fields of the same transfer. A later
subscript or binary format expression can pause after that destination
has been selected.
Bounded PATH and QUEUE_TYPE bank destinations keep the selected cell or
row and its field count together while later `READ` formats run or pause.
The decoded fields and cursor position follow that layout, including
when different rows consume different numbers of values. A queue that
changes after capture still prevents the transfer.
For a ranged or dynamically indexed PATH `READ`, discovery retains the
selected bank cell while the bounds run or pause. It selects records
using that cell's live topology after the bounds finish and retains the
selected records while the format expressions run.
The start and end can each have a bounded set of integer values.
Read-only bounds can narrow the inputs used by later expressions.
A bound returned by a routine that writes or pauses keeps its captured
value even if the routine changed the source variable.
PATH `WRITE` uses the same bounded endpoint evaluation for the console
and explicit FILEs. It keeps the original descriptor if a bound replaces
the live PATH. Selected fields and detached PATH results keep their
values through later format expressions, including pauses.
Whole PATH and QUEUE_TYPE cells and rows selected by bounded bank
subscripts also keep their evaluated indexes across pauses. After the
selection completes, `WRITE` captures the PATH fields or queue entries
before formats run. A reachable uninitialized queue leaves the transfer
unresolved.
`WRITE` also supports a bounded cell or row selection from a detached
PATH or QUEUE_TYPE array returned by a routine. Discovery keeps the
returned array while later subscripts run or pause, then captures fields
or entries from the selected value.

Selector helpers can open, read, write, and close explicit memory-backed
FILEs, including local and borrowed handles. Discovery uses bytes
written by the program to follow later selector reads. It tracks
formatted text, binary values, and checked STRUCTURE, PATH, and QUEUE
transfers. A read through a borrowed handle advances the caller's
cursor. A helper that reaches an unavailable endpoint or can suspend
during a transfer leaves discovery partial.

Selector helpers can also use the checked named-file services, including
copy, rename, delete, move, listing, and comparison. When a file can be
present or absent, discovery keeps each result code, listing page, and
file update with its branch through the outer FILE operation. A helper
can open the copied file after a successful copy, or choose a fallback
when the source is absent. Existing memory-file and case budgets apply.

Checked scalar selectors can use
`SELECT` and bounded `FOR`, `WHILE`, or `REPEAT` loops. Scalar assignments
can target typed array cells and record fields. A bounded `FOR` can use an
integral cell as its counter. A helper's result can select an ordinary
array cell for a read, an assignment, a `FOR` counter, or a reference
argument. Discovery captures an assignment source before evaluating its
destination and holds a selected reference while evaluating later
arguments. Scalar selector routines can take ordinary arrays and
records by reference or as private copies. They can call local
or pinned linked procedures that cannot suspend and that operate on
checked ordinary data. Discovery follows writes through reference
parameters and keeps the writes from each branch together when the
selector computes the FILE index. A selector can use `USING` with an
ordinary record, including a selected array element or a private record
returned from a helper. Each record is captured once, and nested blocks
resolve fields against the active aliases. Discovery follows checked
conditions on those fields and routine results used in `IF` comparisons,
`SELECT`, `FOR` bounds, `WHILE`, and `REPEAT`. It retains the facts and writes from each
helper outcome through the selector's return. In a short-circuit test, a
helper runs only on paths that reach its operand. Selector routines can
also read elements and fields from a helper's returned value or query a returned
array's length with `ARRAY_LEN`. Discovery keeps each returned value and
shape with the branch that produced it, including when the caller assigns
the result to an ordinary array or record of the matching type. A copy
captures its source before evaluating destination subscripts. A checked
`REPEAT` samples scalar `EVAL` expressions on the first test of each
activation, including calls to helpers that cannot suspend. Discovery stays
partial when it cannot prove a sample's value, even if the live test would
skip that operand. A child slice still leaves access to another module's
globals partial. A checked
`CASE` label routine can write to other scalar cells while discovery
keeps the captured selector associated with its source cell. For an
array element or record field, discovery retains the address used by
the original read even if a label changes a subscript variable.
When a label returns different values through checked branches,
discovery keeps each result and its facts through later labels and the
FILE index routine's return. A possible write to the source ends that
association, including a write through a reference passed to a label
routine. Discovery retains the proven original value, integer bounds,
or STRING range and exclusions for first-match selection, even if a
later label overwrites the same cell again. These facts can rule out a
label before entering its case. Reads in the case body use the current
value. Discovery keeps guard and case
outcomes separate until the selector returns, so subsequent operations
can recompute the same descriptor. A possible out-of-range subscript or
a loop that exceeds the analysis budget leaves discovery partial.
Selectors can also test `UNINIT` on ordinary scalar storage, built-in data
records, and `JOINTPOS` values. This includes array cells chosen by a
helper and fields accessed through `USING`. Discovery checks the selected
storage without recording a value read. For a record, it checks initialized
fields against the runtime's rules even when another field is missing.
For `JOINTPOS`, known axis initialization states are enough even when
the axis values are editable inputs. A checked file guard can use proven
REAL ranges in comparisons against literals, other REAL cells, or integral
cells. It follows both feasible outcomes and retains each outcome's bounds
across pauses. Strict comparisons use the adjacent representable REAL
values at the boundary. A comparison between two ranges retains a bound for
each cell. When a checked subscript still permits several FILE elements,
discovery can follow each one if its index can be traced to a bounded REAL
read through `TRUNC`, `ROUND`, or implicit integer narrowing. A checked
linked helper can carry the conversion through value arguments, local
copies, returns, and constant integer offsets. If two subscripts read
the same source, discovery intersects their ranges before visiting the cell.
The selected descriptor and its narrowed source range stay together across
pauses. Discovery follows Boolean short-circuiting and stays partial when the address,
initialization state, or validity of the record cannot be established.
A selector can also use `INIT_QUEUE` and check `UNINIT` on a declared
queue or a queue array cell. It can append, insert, modify, delete, get,
and copy entries using the checked queue services. Discovery follows
entry IDs, status outputs, and backing-array updates, including when
non-suspending helpers choose their subscripts. It keeps the destination
cells that an empty or full operation leaves untouched.
Helpers can borrow queues and queue arrays by reference or accept private
copies. A returned queue can be assigned and used with a new backing
array. A helper can also return a queue bank. A selector can assign a
returned row, check the shape with `ARRAY_LEN`, or use `UNINIT` on a
returned cell. Assignments and `UNINIT` use the detached array if bounded
subscripts pause. Discovery leaves a selection unresolved if a subscript
can be out of bounds. Initialized and uninitialized cells retain their own
state.
Discovery keeps saved queue order when the selector uses entry IDs.
A call with a mismatched backing array leaves discovery partial.
A selector can query `PATH_LEN` or `NODE_SIZE` on a declared path or
path array cell, including storage borrowed by reference from a linked
caller. Discovery follows `APPEND_NODE`, `INSERT_NODE`, and
`DELETE_NODE` on checked storage. Non-suspending helpers can compute
the path, index, or status subscript. An appended or inserted node can
come from a complete seed, including an opted-in compatible record
conversion. Discovery captures the seed before evaluating the status
reference and conversion flag. `PATH_LEN` keeps node counts separate by
branch and preserves saved path bindings. `NODE_SIZE` uses the declared
node layout. Neither query reads node fields when applied to storage.
In checked child tasks, `PATH_LEN`, `NODE_SIZE`, and queue `UNINIT` use
the live cell selected after its bounded indexes finish. Their results
stay available to the enclosing expression across later pauses.
`ARRAY_LEN` follows bounded selections of live ARRAY prefixes and evaluates
the dimension argument afterward. Discovery reads the shape without
requesting element values.
A `PATH_LEN` or `ARRAY_LEN` result can also supply an index into another
bank. The enclosing selection retains that result while later indexes
pause or change the collection queried by the earlier index.
Scalar header and node field reads from live PATH banks follow bounded
bank indexes across pauses. A complete bank and node access evaluates all
its indexes before reading the record in either bracket spelling. The read
sees a PATH replaced by a later index routine.
A selector can also copy a whole path or a forward or reversed range
with `COPY_PATH`. Compatible record conversions are checked when they
can run without a robot model. Rejected bounds leave the destination
intact and set status 2. Discovery preserves the captured source when a
later argument replaces it. A non-suspending helper can return a path
for copying, assignment to a path of the same type, or a metadata query.
A helper can also return a PATH bank. Selectors can assign the bank or
select a cell from it for `COPY_PATH`, `PATH_LEN`, or `NODE_SIZE`.
Out-of-range result subscripts leave discovery partial.

A selector can edit typed PATH node and header fields and transfer them
individually or as a range through a memory FILE. Ranges include forward
and reverse order and header record zero when declared. The transfer keeps
the selected PATH cell while its bounds run left to right. Helpers can
take a private PATH value, edit it, and return it for a ranged WRITE.
Invalid bounds leave discovery partial.

`USING` in a selector can bind a PATH header, a selected node, or a
private header returned by a helper. A captured node stays bound to its
original record if the node is deleted. Replacing a PATH with
`COPY_PATH` likewise preserves existing header bindings. `UNINIT`
can check scalar fields and supported record fields such as VECTORs
without reading their values. Guarded `FOR` loops can use live integral
PATH fields as counters and clear them on exit. Discovery stays partial
when the required record or counter storage cannot be proved.

Selectors can use numeric and string register procedures with configured
offline banks. Discovery tracks the numeric type selected by a source
write, string truncation, and range failures that update only the status.
An initial string register remains editable when a checked comparison
uses it to select a FILE. Indirect port reads, writes, and simulation
changes use the configured offline type-code mapping. Direct port
accesses use the same offline bank. Discovery checks analog and group
values, zero-based addresses, and the order of value and subscript
evaluation for output assignments. Checked guards follow editable
digital inputs in short-circuit order and account for nonnegative
group values. Computed subscripts with a small proven domain can
read or write multiple possible port cells. Range checks for integer
`MOD` and bit masks can narrow a wide editable input before discovery
enumerates the resulting addresses. Identical read-only port subscripts
keep the same address across comparisons and short-circuit operands
within one guard. A later guard evaluates the subscript again, including
after the branch writes a value it depends on. Each runtime access
uses one cell, so the input template marks reads from
alternative cells as conditional. Discovery stays partial when any
reachable calculation can fail, any address may fall outside the bank,
or the address set exceeds the analysis limit.
A checked port condition can also be saved to a Boolean variable,
array cell, or record field. Discovery keeps its possible values with
the corresponding file state through a bounded sequence or synchronized
child pause. The condition is evaluated before selecting its destination.
On resume, the saved Boolean keeps its value and discovery treats live
port values and simulation state as potentially changed by another task.
Boolean `SELECT` can capture a checked port condition before evaluating
dynamic `CASE` labels. Checked label routines run in source order and can
write ports or variables. Discovery keeps the original selector for the
first matching arm, even when later labels change port values.
Checked read-only Boolean labels can also retain the selected FILE
state through a synchronized child pause.
A checked memory-FILE branch can pause inside one arm and at a shared
`PAUSE` after another arm. Discovery resumes each path from its own
statement and keeps its descriptor and cursor. If a later requested
pause is reachable on only some paths, the wait remains unresolved.
Pauses inside checked loop and `USING` bodies also keep each path's
continuation. The resumed child uses the captured loop state and record
reference, even if the record's original selector changed before the pause.
If the caller stores the result, discovery can also carry it and its STRING
facts through a short sequence of checked statements or a synchronized
pause. The assignment resolves its target after the routine returns, and a
later write to that target replaces the saved Boolean.
Two integer cells can be compared when at least one has a bounded set of
alternatives. A known fractional REAL bound narrows the integer cell to
the values that satisfy the comparison. A successful range check narrows
the selected cell for later subscripts. Repeated
references to the same cell share a value, including when the right-hand
address depends on the left-hand operand. The same checks apply when a
Boolean variable or cell saves the FILE state across a pause. The operand can be a declared FILE cell
or a fixed FILE array cell selected by bounded subscripts. Each subscript
must evaluate to an integer. Discovery follows helper results through
arithmetic and integer bitwise expressions, with both operands of integer
`AND` and `OR` evaluated in source order. It supports checked scalar
built-ins such as `ABS`, `ROUND`, `TRUNC`,
`SQRT`, and `STR_LEN`. Built-ins can consume branch-dependent helper
results, including REAL and STRING results. Discovery evaluates arguments
in source order, so later arguments see writes made by earlier helpers.
The result can supply the subscript directly, be saved in a local, or be
sampled by `EVAL` in a checked `REPEAT`. Calls use the same checks as
Pythonic execution, including rounding and numeric domain checks.
A reachable domain error leaves discovery partial.

An index can also call a local routine or a routine in a pinned linked
module with a matching interface. Discovery checks assignments to scalar
locals, `IF` and `SELECT` branches, bounded `FOR`, `WHILE`, and `REPEAT`
loops, and early returns. Every checked path must return a scalar, and a
local must be assigned before its value is read. A `FOR` loop uses a
local `INTEGER`, `BYTE`, or `SHORT` counter and inclusive `TO` or `DOWNTO`
bounds. The final bound can read the initialized counter. The loop
clears that counter on exit, including when it executes zero iterations.
A `WHILE` loop may skip its body, while a `REPEAT` loop runs the body
before testing `UNTIL`. An early `RETURN` exits the helper immediately.
Discovery evaluates scalar `EVAL` captures after the first body execution
that reaches the test. Nested captures are evaluated before the captures
that use them. Each sample is reused until the loop exits, and every
capture runs before the live `UNTIL` test can short-circuit. Discovery
follows up to 32 iterations for each loop invocation and stays partial
when a reachable case exceeds that limit or a capture can fail. Helpers
can use Boolean parameters and locals, comparisons, and short-circuit
conditions. For `SELECT`, discovery checks the selector
first and every label in source order before taking the first matching
case. A reachable label error or unmatched selector without `ELSE` leaves
discovery partial. Expressions can call checked built-ins and other routines
that meet the same rules. Recursive calls and writes through parameters or
to shared variables require further analysis. A reference argument can be
a scalar variable, structure field, or array cell that every return path
reads. A field or array cell used as an operand or argument must come from
ordinary declared storage. Its array indexes can use literals, visible
declared constants, bounded variable values, and checked scalar operators,
built-ins, or helpers. Discovery evaluates those indexes only when the
guard reaches the operand. Nested lookups resolve the index before reading
the selected cell. In short-circuit Boolean expressions, discovery reads
the right operand only when the left operand requires it. Different cases
can produce different conditional inputs. Discovery reports inputs and
address errors only for lookups reached during evaluation. A value argument
is evaluated at the call even when the routine does not use it.
Discovery uses the same scalar conversions as execution for arguments,
local assignments, and results.

Discovery checks up to 24 combinations of input values across all
subscripts, including dependent lookups. Repeated reads of the same cell
share one value in each combination. For example, `bank[slot + 1, 2 * (slot + 1)]` follows only
compatible index pairs. Each branch retains the values for its selected cell.
Discovery stays partial when a reachable calculation can fail, an index can be out of bounds,
or the input choices exceed the analysis limit. An open branch keeps the
possible endpoints and their cursors. A closed branch can reopen the cell
when its possible closed states agree on the retained format settings.
A descriptor that is open on every path can close and reopen when all
paths agree on the settings retained by CLOSE. Named operations leave discovery
partial if a possibly open handle could change their status or output.

When a checked FILE guard selects an `IF` arm or a `SELECT` arm with constant
labels, discovery can carry each arm's file and variable state through up to
eight following statements in the same block and a common synchronized
child `PAUSE`. The selector can compare `UNINIT` with a Boolean or combine it
with other checked tests using short-circuit evaluation. This lets assignments
inside the arms guide later file transfers after resume.

A synchronized child can also pause at separate statements inside feasible
`IF` or constant-label `SELECT` arms. Discovery checks that each arm
reaches its direct `PAUSE` without an earlier suspension or failure. It
retains each arm's descriptor, cursor, variables, and next statement.
On resume the arm continues from its own statement. File operations use
the current shared file state if another task changed it while the child
was paused. A later handoff can reach a shared `PAUSE` or another direct
`PAUSE` in every feasible arm. If a feasible arm skips the requested pause
or the pauses cannot be matched to the same handoff, discovery leaves the
wait unresolved.

When a descriptor is open on every path, discovery can retain up to eight
endpoint states with their file images, format settings, and cursors within
the memory-file analysis budget. `READ`, `WRITE`, seeks, and cursor queries
follow those states separately and join their effects after each operation.
Any candidate that cannot complete a transfer leaves discovery partial.

Conditional creation or deletion keeps the file image and size for the paths
where the file exists. Checks on unrelated names can continue after the join.
A successful create-capable open makes the target present on every path.
Append modes keep the contents and cursor for the existing and newly created
file cases. An unlocked exact-name `DELETE_FILE` makes the target absent on
every path and can report either success or missing-file status. An eligible
exact-name `PRINT_FILE` also retains both statuses. An overwriting copy from a
known source can establish a definite destination.

Assigning a checked FILE `UNINIT` test to a Boolean variable, array cell,
or structure field can keep the result with the corresponding descriptor
state through the next bounded sequence. Destination subscripts can be
constant expressions or use the bounded integer calculations above.
Discovery evaluates the test before selecting the destination.
Each path updates the selected cell and keeps the other cells' values.
Any possible out-of-bounds destination leaves discovery partial.

The test can use negation, comparisons with Boolean literals, and
short-circuit evaluation. A later branch can use the stored result or a
copy after a direct synchronized child pause. Changes to the descriptor
take effect in source order while the Boolean keeps its captured value.

`FILE_LIST` tracks bounded choices for the pattern, skip, and format. For
each set of arguments, discovery checks up to eight combinations of matching
file presence and relevant metadata sizes. Each successful page updates its
written rows and count. A failed page leaves both unchanged.
In a checked entry program, discovery can keep each page with its status,
count, and file presence for up to eight successive statements in the same
block. This covers assignments, file operations, and checked branches and
loops. A loop can use the count as its bound and open each listed file. A
branch can also use a name proved absent if no retained handle may be open
on that name. Writes and file changes take effect in source order within
each case. The cases normally merge before another listing, a user routine
call, an unsupported operation, or the end of the block.
A synchronized child can retain these alternatives at a direct `PAUSE`
reached at the end of a checked sequence. On continuation, each page still
has its matching rows, count, status, and child-local values. Per-case file
state carries over when the shared view is unchanged and no other checked
task slice ran. After an intervening slice, resumed file operations use the
current shared view. A cross-program write to the paused child's variables
leaves discovery partial. Scheduler admission remains unresolved in the report.
Checked `COPY_FILE`, `RENAME_FILE`, `DELETE_FILE`, and `MOVE_FILE` can follow
bounded choices for operands and file presence. Wildcard and move plans
check up to eight possible namespaces per set of operands. A failed plan
preserves the files in that case. A successful plan carries its changed
files with the matching status through the same checked sequence or direct
synchronized pause. Named file operations can check up to eight
feasible combinations of retained open and closed descriptor states when
the open handles affect the outcome. Only one open handle can own an exact
memory filename in each case. Discovery follows competing descriptor
choices through overlapping filenames and excludes combinations with
duplicate owners. Each case keeps its handles, cursors, and file images.
A descriptor that always owns one name keeps its lock fact even if its
cursor or byte alternatives exceed the retention budget. Discovery remains
partial when the needed endpoint or search budget is exceeded, or when a
read-only open may target a missing name.

Copies, renames, moves, and replacements can bring different images to
the same name. Discovery retains each image's saved source, bytes, length,
and cursor within the memory-file budgets. Reads and appends use the
corresponding image. A checked `PRINT_FILE` accepts different known
lengths if every possible image is ASCII. Each saved source stays in the
context requirements, and values read from it stay editable. If the byte
budget is exceeded, discovery can keep sizes and source dependencies while
leaving reads that need discarded bytes partial.

In a synchronized child task, bounded subscripts into fixed ordinary
arrays can pause while selecting scalar or record reference arguments.
A selected reference still points to the same cell when a later argument
reassigns the index or updates that cell. Value arguments capture the
selected data before later arguments run. Ordinary partial subscripts,
such as a row from a multidimensional array, use the existing private
value passing rules. Pinned linked routines use the same capture order.

Checked routines can also borrow PATH or queue cells and supported bank
components selected by a bounded index. The reference stays bound while
later arguments run. Direct `PATH_LEN` and queue `UNINIT` keep the results
from each verified candidate. A later collection operation remains partial
if the possible node layouts or queue topologies cannot be joined.
Bounded selectors also work for private PATH and queue arguments and detached
results from checked routines. PATH snapshots need matching schemas and node
counts for every cell. Queue snapshots need matching initialization, entry IDs
and sequence numbers. They retain common values and can move to a fresh
backing buffer. The original storage keeps its own values and bindings.

A memory FILE `READ` can target a bounded PATH or queue selection, including
supported bank components and PATH ranges. Discovery captures the selected
receiver before evaluating later bounds or format operands. It validates the
entire batch for each possible layout and retains the resulting cursor options.
A candidate with an invalid layout or insufficient data leaves discovery
partial. The runtime validates the batch before applying transfer writes or
advancing the cursor.

Checked routine calls preserve queue argument passing across pauses and
forwarding to pinned modules. Bare queues, whole banks, and separately named
ARRAY components passed by reference keep their caller's cells. Grouped
storage and flat row or plane arguments capture private queue values before
later operands run. Those copies keep initialization, entry IDs, and
sequence, with their own backing ARRAY binding. `UNINIT` inspects the selected
queue and `ARRAY_LEN` uses the bound bank's concrete shape.

Checked routines can return detached queues and queue banks with matching
schemas. These values can feed assignments, value arguments, selectors,
`UNINIT`, `ARRAY_LEN`, and bounded `WRITE`. A queue assignment preserves
entry order, IDs, and the sequence counter and releases the receiver's backing
ARRAY binding. An uninitialized result clears the receiver's queue state,
including any entries it started with in the saved context.

Discovery retains up to 64 KiB of modified bytes across 256 tracked ranges
per flow. Untouched offsets can use the saved file, and an oversized write
still establishes size and cursor facts. A binary `WRITE` can also use an
editable initialized scalar when its encoding accepts the full declared
range at a known width. This includes INTEGER at four bytes, REAL at eight,
BYTE, SHORT, BOOLEAN, and STRING with an explicit width. The field advances
the cursor and masks its previous bytes. Known fields on either side remain
available for later fixed-width reads. If the source value has a checked
scalar type, discovery can read the intact field back with the same type,
width, and byte order. The destination becomes initialized and its value
remains editable. This also applies when a read combines known fields and
intact editable fields, or follows a memory file copy. Unknown byte ranges
with no matching field, clipped fields, and destinations with extra domain
checks such as CONFIG turn numbers remain unresolved. An INTEGER expression
that can produce the reserved `MAXINT` value retains its output width, but
reading it into INTEGER storage remains unresolved. A later overwrite can
make such a range readable again.

A binary aggregate `WRITE` can capture known and editable initialized
fields in ordinary arrays and records, including checked PATH headers and
nodes. It can also capture editable values in existing queue entries.
Discovery preserves declaration, array, and entry order and captures the
fields before any format routine runs. An unformatted STRING field inside
an aggregate uses its declared capacity. The capture needs a proven shape
and a supported binary width for every editable field. Editable records
that need additional layout checks, such as CONFIG and POSITION, remain
outside the partial capture.

Variable-width strings, editable text output, and narrower numeric encodings
still use conservative analysis. Binary reads need the requested byte range.
Text reads need the remaining suffix because the runtime decodes it as a unit. Values from a file seeded by the run context remain editable,
including when a read overlaps a program overwrite.
Reads that reach an untracked range, unresolved PATH shapes, queues without
proven initialization, other backends, and FILE arguments obtained through
`BYNAME` still use conservative analysis.
Configure the endpoint and supply any PATH storage and input stream data
through the run context.

### PATH records

Discovery supports statically located PATH headers, nodes and their fields,
including PATH ARRAY cells. `ROUTE.COUNT` and `ROUTE[0].COUNT` share the
same input address, `ROUTE[0].COUNT`. READ and WRITE can also use a computed
selector when analysis proves its value. An inclusive range with known bounds
visits the records in range order, including a declared header at either
zero endpoint. The known saved or source-created node count validates the
entire range before discovery lists its inputs. Discovery also checks the
scalar field limit before listing range inputs. If a statically tracked bound
routine replaces the descriptor, WRITE still reads the descriptor captured
before the bounds ran. READ resolves the writable PATH reference after both
bounds run, then captures its selected fields before evaluating formats or
later destinations. Direct selectors and `COPY_PATH` bounds can also call
routines with tracked PATH effects. Unknown selectors remain explicit in the
discovery report. Retranslate older output to add the header-selector and
default-node metadata.

A selector on a scalar PATH routine result, such as `build_route()[1..0]`
or `build_route().total`, uses the returned records and their known fields.
Discovery follows reads in the routine and only checks the selected result data
for completeness. A selected result with unproven data requires review in the
discovery report.

For PATH ARRAYs with known topology, discovery tracks each cell's node count
and known fields through assignments, selected rows and planes, private
arguments and routine results. It follows compatible context-free layout
conversions and retains known values and missing markers through nested
records and array components. It can prove joint padding and track fields
from checked CONFIG word and Cartesian conversions when their inputs are known.
Whole returned-bank WRITE checks the combined scalar field limit.
With the calling task's saved portable DH model, discovery also follows
joint and Cartesian conversions in a PATH ARRAY. It checks every captured
cell before publishing any model results, with a shared solver budget across
the bank. Retranslate older targets to include the order of static
conversions before destination index expressions.

A discovered header in a fresh PATH or fixed PATH ARRAY can be edited directly.
The template builds an empty node list and the declared header with missing
field markers. This consumes the shared template allocation budget. To edit
an existing node, provide the exact typed PATH root in `inputs.context.variables`.
The template preserves supplied records and node counts. Multidimensional ARRAY
fields inside PATH headers and nodes use flat row-major storage in saved
context. For example, a two-by-two INTEGER field uses four consecutive values.
Discovery and the field editor retain the declared coordinates for individual
cells, rows, and planes. Saving a selected row or plane updates only that
selection. Refresh preserves compatible fields in their saved layout. An input
with no editable node storage is reported as a `path-storage` requirement.
Standalone and linked saved-run discovery can use the offline runtime's
empty initial node list for a declared PATH or PATH ARRAY cell with no
context override. An exact saved root supplies its own initial node count.
Imports and borrowed calls use the owning program's context. A conflicting
saved type leaves the initial shape unresolved.

A known shape lets discovery expand a whole PATH, selected PATH ARRAY cell,
or whole bank into header and node records. READ requires at least one
existing record and explicit stream data. An empty headerless selection
contributes no fields to WRITE. WRITE adds editable records when their fields
are read before a definite source write. Each whole transfer item is limited
to 1,024 scalar fields. A conditionally reached transfer or possible topology
change can leave the transfer unresolved. The initial defaults apply to
saved-run analysis with a validated context. A conservative linked pass
after a task or handler ordering gap leaves the initial shape unresolved.

`PATH_LEN` uses the known initial or updated node count. This can resolve
branch decisions, node selectors and FILE range bounds without treating any
record field as an input. An unknown shape or unmodeled intervening node
edit produces a `path-topology` gap. `NODE_SIZE`
uses the translator's portable NODEDATA schema size, independently of node
count or values. Subscript expressions still contribute their own inputs
and effects. Retranslate older Python to attach the schema when an unresolved
subscript prevents finding it through the selected location.

With a known shape, discovery follows `APPEND_NODE`, `INSERT_NODE` and
`DELETE_NODE` with known indexes in definite program-body flow. Known invalid
indexes report status 2 and preserve the shape.
Successful edits set status 0 and update later `PATH_LEN`, named data selectors
and FILE transfers. Earlier write facts stay with the records as they move.
If a source statement reads `ROUTE[1]` after deleting the first node, its
candidate can be `ROUTE[2]`, the location to edit in the saved context.

Unseeded records begin with missing data owned by the source, so their
fields must be written or read from a stream before use. A deleted record's
values do not become facts for the record now at that index. A range
outside the edited shape reports a gap for the transfer.

A seeded append or insert discovers reads of the seed before the edit.
The capture precedes evaluation of the status selector and conversion flag.
Discovery follows checked direct routines in the index, seed, scalar-array
status selector, and conversion operands. Node edits resolve the current PATH
through the receiver reference after those operands run. `COPY_PATH` also
follows a direct scalar-array status selector while retaining its earlier
raw source descriptor.
In checked linked tasks, `COPY_PATH`, `INSERT_NODE`, and `DELETE_NODE`
follow bounded integer operands across pauses. Discovery captures a PATH
selected from a returned array for copying, or a detached node for
`INSERT_NODE` or `APPEND_NODE`. A seed can also come from a bounded subscript
into a live PATH or PATH bank. Each feasible index or range keeps its
captured operands through the status selector, including when an
out-of-range candidate returns status 2.
The same reference selection used by checked FILE operands resolves bounded
cells in a live PATH source or destination bank, bounded integer status
cells in ordinary arrays, and status fields in selected PATH records.
Each reference is captured before later operands run. For example, a pausing status selector
can change the destination index variable while the edit still targets the
previously selected PATH cell.
An exact NODEDATA seed carries its known field values into the new record.
A compatible context-free conversion with explicit TRUE tracks known
converted values as well as initialized fields. A known missing seed fails at
capture, before the status selector and conversion flag. A known invalid
conversion or missing converted field fails before the node edit or status
write. A statically rejected layout sets status 3 before the index check.
A shifted PATH record used as a seed retains its original saved input address.
Node edits and `COPY_PATH` stop discovery at a proven overlap between the
live receiver and its status reference, after discovering any earlier
operand reads. If a conversion operand has already detached the captured
status field from the receiver, the status write reaches that original field.

A known model-backed seed is converted using the frame and tool selected
after the other operands have been evaluated. Unknown seeds, conversion
choices for different layouts, unproved alias origins, and uncertain or
potentially repeated edits leave the topology unresolved.
When discovery loses the order of a tracked PATH, it reports unknown saved
origins for its node selectors.

`COPY_PATH` follows a checked whole copy `(0,0)` or an inclusive forward or
reverse range. Discovery reads the selected source nodes and declared
header after evaluating the call operands. It preserves their saved
addresses after prior node edits. A returned PATH is captured when the
source routine runs, and the copy uses that detached value after later
operands run. A proved copy replaces the destination shape with independent
records and preserves checked scalar conversion facts. Later `PATH_LEN`,
data accesses and FILE transfers use that shape. The destination can be a
declared PATH with no saved seed.

A copy preserves missing leaves. Reading an incompletely proven copied
value later can report a `derived-value` gap. For a REAL field copied to
integral storage, discovery needs bounds that fit the converted destination.
Known rejected layouts or bounds produce status 3 or 2 before reading the
source records. A known conversion failure prevents publication and the
success status write.
Unknown bounds, unproved destination references, and unavailable model
results leave the destination effect unresolved.

Discovery also follows whole scalar PATH assignments between declared
variables or selected PATH ARRAY cells in definite program-body flow.
It captures the source header and nodes before evaluating the destination
selector. Later writes to the source leave the copied values independent.
Exact and context-free conversions preserve partial data, and the destination
can start without a saved seed. Retranslate older Python to include the
checked assignment schema. A saved portable DH model also enables conversion
of compatible NODEDATA and PATHHEADER records. Uncertain receiver selection
and unavailable model results produce a discovery gap.

In checked child tasks, bounded selectors can choose source and destination
cells or ARRAY prefixes for PATH and QUEUE_TYPE assignments. Discovery
captures the selected source after its indexes finish and before the
destination selector runs. Pauses in either selector preserve this order
and keep the surrounding loop or block active.

Grouped scalar PATH arguments capture private values before later arguments
are evaluated. Bare reference arguments retain the caller's storage and
ordinary field writes. Fresh routine-local PATHs begin empty. Definite
assignments and node edits on the routine's own local or private PATHs can
establish their shape. Returning a checked PATH snapshot preserves partial
data and detaches it from the routine frame. Model-backed layout conversion
uses the calling task's saved model. The caller can
assign that result or use its node count in `PATH_LEN`. These rules also apply
across pinned linked routines with matching interfaces.

A direct synchronous procedure can edit, copy into, or replace a borrowed
PATH when all active argument references are resolved and the operation
preserves any references into its storage. The updated shape belongs to
the caller, so later queries and transfers use the moved records' original
saved addresses. These calls can be nested or linked.

In-place node edits preserve borrowed header references. A whole-node borrow
follows the contents of its captured list slot through a proved insertion or
deletion. A field or nested element borrow stays with its record when that
record moves or is deleted. Discovery uses the original or source-created
record identity to find saved inputs and keep writes with the correct record.
These borrows also survive checked child pauses in earlier or later
arguments and across pinned calls. They include indexed headers and nodes,
flat or chained PATH ARRAY selections, and nested fields whose indexes can
pause. A grouped value argument loads the record currently in the slot and
takes a private copy.
A captured slot can be forwarded even while it is out of bounds. If the same
list grows to that slot again, discovery can follow later reads and writes.
An access while the slot is out of bounds reports the unavailable position.

Whole assignment updates the existing destination header and replaces the
node list. A whole-header borrow sees the assigned header, and a nested
header borrow can follow a complete replacement header. A checked COPY_PATH
replaces the descriptor, leaving proved borrows of its old header and node
list accessible. In both cases, a whole-node borrow keeps the contents of
its slot in the old list, including any shifts before replacement. Later
writes through old references leave the new nodes independent. A slot that
was missing when the list was replaced stays missing when the new list grows.

The status output must use storage disjoint from the edited PATH at the start
of the service call. A field from a previously deleted or replaced record can
provide this storage. A known rejection of a node edit or COPY_PATH updates
the status and preserves the shape and live references.

Outside checked task slices, some structural edits in operand routines
remain unresolved while the caller holds earlier captured references.
Discovery reports the lost origin before reading or writing an affected
captured record.

### Boolean and INTEGER operators

WAIT FOR entry captures are read before the live predicate. Their inputs can
be required even when a Boolean branch of the predicate is skipped. Port
edge subscripts are then read at the polling stage. REPEAT UNTIL captures
read after the first reachable execution of the body and before the Boolean
test. A body that returns before UNTIL contributes no capture inputs.

Discovery follows the translator's existing Pythonic Boolean short-circuit
execution. `FALSE AND right` and `TRUE OR right` skip right-hand reads, routines
and service requirements. `TRUE AND right` and `FALSE OR right` require them.
With an unknown Boolean left operand, right-hand inputs are conditional and
write facts merge with the skipped path. Optional writes cannot initialize a
later input definitively. The left operand and each reachable right operand are
analyzed once in source order, including nested operations and routine aliases.

Decisive right-side constants may prove the Boolean result, but their optional
side effects remain conditional. Nonreturning right-hand paths retain only live
continuation facts. INTEGER AND/OR are eager bitwise operations, including when
the left operand is zero; they do not use Boolean truthiness. Static translation
still checks skipped source for valid names/types. Execution rules are unchanged.

Generated contracts record each checked AND/OR evaluation category. Existing
payload and module fingerprints protect those annotations from stale edits.
Older contracts without the category use proven Boolean/INTEGER operand facts;
otherwise discovery reports `operator-mode` and treats right-hand effects
conservatively. Retranslation supplies the checked category. No target import,
execution, callback or runtime coercion is used during analysis.

The [Boolean](../examples/discovery_boolean_short_circuit.kl) example identifies
SOURCE as an initial input, supplied as 11 by its context fixture. Its skipped
routine leaves CALLS at zero. The [INTEGER](../examples/discovery_integer_eager.kl)
example calls the right-hand routine twice and needs no initial SOURCE value.
[Linked calls](../examples/boolean_short_circuit_linked/main.kl) keep the same
execution order. Independent snapshots, discovery expectations,
[regressions](../tests/test_input_short_circuit.py) and the
[semantic ledger](semantics/input_short_circuit_semantics.json) record offline evidence.

### Partial data copies

The analyzer retains independent availability facts for each scalar field/cell
in legal ARRAY, STRUCTURE, built-in record and joint data copies. Assignments,
private arguments and internal function results preserve known leaves even when
unrelated leaves remain missing. Matching return schemas merge only facts proved
on every live return path. Exact-schema constants survive; schema conversions
discard uncast constant facts and apply conservative leaf availability rules.

Fresh local partial data may be copied or returned without becoming a seedable
input. Reading an unproven copied scalar still produces a derived-value gap.
Scalar reads and complete-value consumers keep their initialization checks;
computed partial results, geometric conversions and CONFIG-word packing also
retain explicit complete-data preconditions. Unknown numeric SHORT conversions
may produce its missing sentinel; known-safe leaves and available BYTE/SHORT
sources are treated separately.

Snapshots precede later target selectors and arguments. Private writes do not
initialize caller storage, and return facts survive normal frame cleanup without
retaining live references. Facts obey the existing storage/step/schema budgets
and stay internal to analysis; JSON plans, reports and saved-run formats do not
gain value snapshots, callbacks or frame objects. No target execution is used.

Whole global aggregate reads remain input candidates when they access leaves
before source writes. A candidate describes the source access; it does not mean
every missing field must be filled. Legal partial copies can execute with unused
markers unchanged. In the [ARRAY example](../examples/discovery_partial_arrays.kl),
SOURCE is such a candidate, SOURCE[1] is set by code, and the second cells remain
missing while RESULT becomes 7. The [local result/private-call example](../examples/discovery_partial_values.kl)
needs no initial inputs and preserves DATA.UNUSED as a missing marker.
[Linked results](../examples/partial_discovery_values_linked/main.kl),
[regressions](../tests/test_input_partial_facts.py) and the
[semantic ledger](semantics/input_partial_fact_semantics.json) provide independent
offline execution and analysis evidence. Complete discovery retains its usual
source-access boundary; it does not certify runtime success or controller behavior.

### Captured FOR starts

Discovery follows the existing [captured-counter execution order](reference-for-counters.md#selectors-order-and-storage).
The counter reference is selected once before the initializer; the final bound
is evaluated once after initialization. The start is then read from that same
counter, including effects from an internal routine or a matching reference
argument. Grouped/private values do not write back into the counter.

Known starts and stops use the existing bounded inclusive TO/DOWNTO analysis.
A changed start may reveal an input on an additional iteration or prove the
body unreachable. Unknown but initialized starts retain conditional body reads.
An unproven initialized start reports `for-start`; it does not invent a seedable
counter input or reuse the original initializer. SHORT missing-state writes,
unproven external effects and paused routines retain explicit analysis gaps.
Existing loop budgets, unwinding and captured scalar cleanup still apply.

The [changed-start example](../examples/discovery_for_start.kl) requires SOURCE
on counter zero even though its initializer is one; supplied SOURCE=11 produces
TOTAL=11 over two iterations. The [empty-range example](../examples/discovery_for_empty.kl)
changes the start to four with stop three, leaves SOURCE missing and returns
TOTAL=7 without reading it. [Linked reference-bound execution](../examples/for_start_capture_linked/main.kl)
checks runtime order; linked static effect discovery remains incomplete.
[Regressions](../tests/test_input_for_capture.py) and the
[semantic ledger](semantics/input_for_capture_semantics.json) record offline evidence.
Discovery never executes the selected target or certifies runtime readiness.

### Checked scalar calls

Discovery retains known results from the same 17 [pure scalar builtins](constant-builtins.md#accepted-functions)
accepted by compile-time evaluation: ABS, ROUND, TRUNC, SQRT, EXP, LN, SIN, COS,
TAN, ASIN, ACOS, ATAN2, STR_LEN, SUB_STR, INDEX, CHR and ORD. STR_LEN no longer
invalidates prior writes as an unknown service. Nested known calls can resolve
branches, bounded FOR ranges, ARRAY/register addresses and own-program variable
paths. For example, `samples[ROUND(SQRT(4))]` identifies `SAMPLES[2]`.

Arguments are analyzed once, left to right. Earlier values are captured before
later argument effects. Internal routine writes still affect following source.
A nonreturning argument skips the remaining arguments and continuation.
`SQRT`, `LN`, `EXP`, `ROUND`, and `TRUNC` can carry proven numeric ranges.
The unary trigonometric calls can evaluate small sets of possible operands.
An unknown argument without enough bounds still contributes its input reads.
INTEGER-to-REAL promotion retains the floating category through internal
results and arithmetic. A scalar assignment, private parameter, or routine
return can retain the converted integer range when every possible result is
an initialized value in the destination type. Unavailable storage, including
the SHORT missing sentinel, supplies no scalar fact.

Only known scalars and bounded operand cases enter the fixed whitelist of pure
runtime helpers, under a temporary Pythonic numeric scope that restores the
caller's mode on success or failure. Existing finite math domains, ties-to-even
rounding, degree-based trig and bounded ASCII rules apply. A domain failure in
a checked case produces a `scalar-call` gap. Existing step, contract
and storage budgets remain. Geometry constructors, services, external callbacks
and target Python code are never executed by scalar folding.

The [scalar-call example](../examples/discovery_scalar_calls.kl) identifies SOURCE
and produces TOTAL=14 with SOURCE=11, preserving an unused missing ARRAY cell.
The [address example](../examples/discovery_scalar_addresses.kl) identifies only
SAMPLES[2] and computes its own GET_VAR path; the supplied whole-root context
leaves the other cells missing. The [linked call example](../examples/scalar_discovery_calls_linked/main.kl)
provides offline runtime evidence. [Regressions](../tests/test_input_scalar_calls.py) and the
[semantic ledger](semantics/input_scalar_call_semantics.json) record the offline
contract. This is source-access analysis, without runtime-readiness or native
compiler/controller equivalence claims.

## Contract identity and Python API

The compiler attaches inert literal source-flow metadata to Pythonic output.
Discovery checks its payload SHA-256 and a fingerprint of the entire Python AST
that excludes only that payload. Executable syntax or metadata edits require
retranslation. Comments/formatting preserve the semantic fingerprint, while the
report's raw SHA-256 and saved-run byte pin still reflect those edits. Older
generated modules must be retranslated. Strict-mode discovery is a future task.

The fingerprints detect stale metadata; they provide no authenticity or security
boundary. Deliberately regenerated contracts are not authenticated. Running a
module still executes trusted Python with ordinary process permissions.

`karel2py.input_discovery.discover_inputs(source, filename=...)` accepts text or
bytes. `discover_file(path)` performs a bounded file read. Both return a report;
invalid inputs raise `InputDiscoveryError`. Neither API imports the target.
The [semantic ledger](semantics/input_discovery_semantics.json) records this
contract. `karel2py.input_template.prepare_inputs(source, context=...)` returns
independent `context` and `template` objects for CLI/host reuse; invalid contexts
raise `InputTemplateError`. The [template ledger](semantics/input_template_semantics.json)
records its contract. `karel2py.project_input_discovery.discover_project_document(path)`
returns a linked report. `karel2py.runner.prepare_project_document(path)` saves
the linked template and returns the updated document and its exact JSON bytes.
It uses the existing context unless a caller supplies a replacement `context`.
Both functions accept `expected` with the saved JSON bytes to check the caller's
open revision. The scalar and structured save APIs use the same
`(kind, program, path)` key for linked and standalone inputs.

`karel2py.input_refresh.refresh_inputs(source, inputs, filename=...)` returns fresh
context and template objects without changing the supplied inputs. Invalid
previous metadata/context raises `InputTemplateError`; invalid target contracts
retain discovery errors. The [refresh ledger](semantics/input_refresh_semantics.json)
records the compatible migration and preservation boundaries.
