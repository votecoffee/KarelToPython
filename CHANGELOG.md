# Changelog

## 26.1210.183141 - 2026-12-10

- Publish a standalone Windows x64 workbench on GitHub Releases with a SHA-256 checksum.
- Add a workbench screenshot, a 22-second translation and replay demo, and project artwork.

## 26.1123.140638 - 2026-11-23

- Follow grouped current robot snapshots and masks through CURPOS and CURJPOS.
  Use explicit joint limits and the portable DH model for known range checks.
- Carry known fields through VEC, POS and Cartesian MIRROR. Decline model
  results when operands, frame selection, task ordering or solver budget
  prevent a proof.

## 26.1123.135359 - 2026-11-23

- Track grouped position-register writes, clears, type queries, and getter
  results in discovery. Preserve Cartesian fields and joint padding through
  portable readbacks.
- Use the caller's group for linked routines and refresh status-dependent
  inputs when a saved position register is first supplied.

## 26.1123.133329 - 2026-11-23

- Follow source-written numeric and string registers through discovery,
  including numeric kind, string capacity, and status-only range failures.
- Resolve indirect port values and simulation through saved type-code
  mappings. Share input and write tracking with direct port syntax.

## 26.1123.132444 - 2026-11-23

- Follow offline SET_ATTR_PRG writes and activity guards during input
  discovery, including later metadata reads and branch-dependent changes.
- Resolve explicit saved system-variable rows for GET_VAR, SET_VAR and
  VAR_INFO. Preserve backing rows and input addresses on refresh.

## 26.1123.125653 - 2026-11-23

- Follow PROG_LIST pages and cursors, LOAD_STATUS flags, and GET_ATTR_PRG
  outputs during Pythonic input discovery with pinned programs and saved context.
- Use the compiler's predefined constants when resolving source control flow.

## 26.1121.155843 - 2026-11-21

- Follow VAR_INFO and VAR_LIST outputs during Pythonic input discovery. Model
  resolved type metadata, initialization checks, and filtered pages from
  declared, saved, and source-created storage.
- Preserve existing outputs on known catalog failures. Keep saved bindings
  that affect a catalog result when refreshing linked inputs.

## 26.1121.154816 - 2026-11-21

- Follow resolved RENAME_VAR and RENAME_VARS operations during Pythonic input
  discovery. Keep named transfers, existing lookup entries and borrowed
  references bound to their storage across a move or name reuse.
- Preserve original saved-row addresses and retain rows needed to replay a
  rename when refreshing linked inputs.

## 26.1121.153030 - 2026-11-21

- Track statically resolved CREATE_VAR storage and status in Pythonic input
  discovery. Follow created fields, ARRAY cells and PATH records through
  GET_VAR, SET_VAR and BYNAME, including types from pinned linked modules.
- Retain saved variable rows on refresh when they determine name collisions
  or consume creation capacity.

## 26.1121.152145 - 2026-11-21

- Distinguish same-name saved-run inputs by their backing roots. Save scalar
  values and structured fields to the selected row, including exact saved
  paths and fields reached through a root binding.
- Refresh discovery after edits to an external saved binding so readiness and
  later input requirements reflect the new initialization state.

## 26.1121.150639 - 2026-11-21

- Resolve BYNAME, GET_VAR and SET_VAR against typed saved bindings in
  standalone and linked discovery, including exact paths and external PATH
  records.
- Follow declared-root precedence and keep input pointers attached to the
  actual saved rows. Check ordinary container presence before field or
  subscript selection. Retain write-only bindings and distinct saved roots
  when refreshing a run.

## 26.1121.145714 - 2026-11-21

- Discover direct BYNAME arguments for declared data and PATH storage. Preserve
  borrowed ARRAY prefixes, PATH slots, and fields across later argument edits.
- Share BYNAME entry allocation with GET_VAR and SET_VAR, and resolve a blank
  BYNAME owner against the task root during synchronous linked calls.

## 26.1121.145018 - 2026-11-21

- Track offline GET_VAR and SET_VAR entry numbers through successful transfers,
  synchronous linked calls, and branches with provable allocation counts.
- Preserve known entries across unresolved named transfers and keep new numbers
  uncertain when admission or cache order cannot be established.

## 26.1121.144159 - 2026-11-21

- Resolve invalid named field and subscript selections on declared storage
  as status 1 across records, ordinary ARRAYs, and PATH banks.
- Resolve proved incompatible GET_VAR layouts as status 3 without listing
  unused source fields. Keep SET_VAR captures before named lookup.

## 26.1121.143414 - 2026-11-21

- Follow direct owner, path, and scalar-array status selectors in named
  variable transfers. Keep SET_VAR snapshots and borrowed outputs stable
  through checked PATH edits.
- Check GET_VAR receiver overlap before lookup and SET_VAR destination overlap
  after lookup. Distinguish live PATH cells from detached records and rebuilt
  retired slots.

## 26.1121.142723 - 2026-11-21

- Follow PATH edits by direct index, seed, status selector, and conversion
  routines. Apply node edits to the receiver resolved after operand evaluation.
- Detect proven live PATH status overlap before applying a service. Follow a
  captured status field when a conversion operand detaches its record.

## 26.1121.141849 - 2026-11-21

- Follow PATH range bounds and direct selector routines that edit the source
  or replace its descriptor. Preserve the PATH captured by WRITE and resolve
  the current descriptor for READ.
- Preserve selected PATH fields across READ format evaluation and later
  destination selectors.

## 26.1121.140424 - 2026-11-21

- Follow evaluated raw PATH descriptors through checked replacements during
  `COPY_PATH` argument evaluation and node indexing. Preserve writes through
  borrowed slots and count records from the captured descriptor.
  Follow the lowered lookup order for PATH ARRAY subscripts and selected I/O.

## 26.1121.135451 - 2026-11-21

- Follow COPY_PATH descriptor replacements in direct argument routines and
  status selectors. Preserve earlier node, header and field references.

## 26.1121.134718 - 2026-11-21

- Follow captured PATH node slots through bounded in-place edits performed by
  later argument routines and direct status selectors.

## 26.1121.134053 - 2026-11-21

- Preserve earlier borrowed PATH fields when a later call argument clears
  their record, including named-transfer receivers and status selectors.

## 26.1121.133345 - 2026-11-21

- Preserve borrowed PATH fields when a whole-record transfer clears their
  original slot. Whole header and node references follow their respective slots.

## 26.1121.132500 - 2026-11-21

- Discover transfers of wholly uninitialized PATH node and header records.
  Track the missing marker and later initialization separately from lookup
  failures.

## 26.1121.131527 - 2026-11-21

- Discover whole PATH header and node transfers with proven record storage,
  including partial scalar data and captured node slots after edits.

## 26.1121.130219 - 2026-11-21

- Discover nested PATH record fields, joint axes and array selections in named
  variable transfers. Distinguish missing containers from missing scalar data
  and keep uncertain aggregate replacements explicit.

## 26.1121.122851 - 2026-11-21

- Track scalar transfers to and from named PATH header and node fields, including
  PATH ARRAY cells. Preserve the original saved node address after edits and
  track status 1 when the named PATH record is provably unavailable.
- Restore structured input editing for discovered rows of multidimensional arrays.

## 26.1121.121708 - 2026-11-21

- Discover row-major GET_VAR and SET_VAR transfers between ordinary arrays
  of the same rank with different extents.
- Use only the transferred source prefix, preserve the receiver tail, and
  stage all selected conversions before publishing writes or status.

## 26.1121.120921 - 2026-11-21

- Follow statically named GET_VAR and SET_VAR for scalar, record, and
  equal-dimension ordinary array transfers across current and linked programs.
- Retain known converted fields and raw missing data, and stop at proved
  conversion failures before publishing receiver or status changes.

## 26.1121.115825 - 2026-11-21

- Follow GET_VAR and SET_VAR for statically named PATH storage, including
  linked programs, bank rows and context-free layout conversions.
- Preserve known fields and missing data status across variable transfers.
  Keep SET and GET capture order and reject unproved receiver updates.

## 26.1120.200639 - 2026-11-20

- Preserve facts through mixed PATH record conversions, including scalar
  fields, nested ARRAY layouts, CONFIG words, joint widths, and known
  Cartesian representations.
- Move bounded value conversion out of the input-discovery analyzer.

## 26.1120.195644 - 2026-11-20

- Follow detached PATH results passed to COPY_PATH and preserve checked
  conversion facts for selected nodes and the header.
- Preserve known converted fields in seeded PATH edits and follow source
  capture, selector and publication order when a seed or conversion fails.

## 26.1120.194415 - 2026-11-20

- Follow compatible context-free PATH ARRAY conversions in input discovery,
  including assignments, private routine arguments, and returned values.
- Preserve known checked scalar conversions and missing markers. Check the
  converted snapshot budget and report conversions that need robot model results.
- Track failures in static PATH ARRAY conversion before destination selectors run.

## 26.1120.193158 - 2026-11-20

- Track PATH ARRAY cells through matching-layout assignments, private arguments
  and routine returns. Carry their node counts and known fields into selection,
  range WRITE and metadata queries.
- Validate the combined field count for whole returned PATH ARRAY WRITE items.

## 26.1120.192013 - 2026-11-20

- Follow selected array cells, record fields and joint axes on detached routine
  results in standalone and linked input discovery.
- Resolve `ARRAY_LEN` and `UNINIT` on computed selectors when analysis proves
  the shape or initialization state, preserving operand evaluation order.

## 26.1120.190633 - 2026-11-20

- Track selected records and fields of scalar PATH routine results during
  input discovery, including results returned by linked modules.
- Validate the scalar field budget for PATH ranges before listing editable inputs.

## 26.1120.190004 - 2026-11-20

- Accept header-only PATH ranges and reverse ranges ending at the header
  in Pythonic READ and WRITE, with formats checked against selected records.
- Share PATH range validation with discovery so invalid known bounds yield
  no partial input candidates.

## 26.1120.183741 - 2026-11-20

- Retain saved PATH nodes through additive header changes and compatible PATH
  ARRAY resizing in refreshed runs.
- Discover node counts and transfers against the migrated shape before
  publishing the refreshed document.

## 26.1120.183153 - 2026-11-20

- Prepare bounded empty PATH and PATH ARRAY roots so discovered headers can
  be edited without supplying nodes in the run context.
- Preserve exact saved roots through refresh and report fresh header
  templates as resets when the old PATH layout is incompatible.

## 26.1120.182511 - 2026-11-20

- Model empty initial PATH lists for unseeded globals and PATH ARRAY cells
  during saved-run discovery, including linked and refreshed runs.
- Discover edits and transfers against that shape and report READ selections
  that have no header or node records.

## 26.1120.181838 - 2026-11-20

- Reuse whole-node PATH references when the same list grows back to a
  temporarily missing slot, including through linked routine forwarding.
- Report accesses to missing slots and preserve a missing slot when a list
  replacement detaches it.

## 26.1120.181017 - 2026-11-20

- Follow whole-node PATH borrows at their captured slots through checked
  in-place inserts and deletes, including nested and linked calls.
- Retain the last occupant of a borrowed slot when assignment or COPY_PATH
  replaces the list, independently of the new records.

## 26.1120.180351 - 2026-11-20

- Follow borrowed headers through PATH assignment and retain references to
  the previous node list.
- Keep proved header and node borrows from the old descriptor across
  COPY_PATH, including disjoint status fields for later node edits.

## 26.1120.175650 - 2026-11-20

- Discover fields borrowed from proved deleted PATH nodes at their original
  saved addresses and keep their writes separate from the current records.
- Allow those detached fields to receive statuses from later node edits and
  COPY_PATH replacements.

## 26.1120.175032 - 2026-11-20

- Follow borrowed PATH node fields and nested elements through insertions and
  deletions that move the underlying record.
- Retain original saved input addresses through nested and linked routine calls.

## 26.1120.173646 - 2026-11-20

- Discover PATH node edits that preserve the slots of live borrowed nodes.
- Track rejected COPY_PATH calls with known layouts or bounds while preserving
  the destination and its borrowed references.

## 26.1120.171137 - 2026-11-20

- Preserve borrowed PATH header references across in-place node edits in
  Pythonic discovery.
- Model known rejected edits with disjoint status outputs while keeping
  the original shape and live references intact.

## 26.1120.170522 - 2026-11-20

- Follow edits and replacements of borrowed PATHs through checked direct
  procedures, including forwarded calls and linked programs.
- Flag captured node and header references whose origins become uncertain
  after an unmodeled structural effect.

## 26.1120.165829 - 2026-11-20

- Discover private scalar PATH arguments, locally owned edits and detached
  results in standalone and linked routines.
- Preserve borrowed field writes and partial record facts, and use proved
  routine results in PATH assignments and PATH_LEN.

## 26.1120.165140 - 2026-11-20

- Discover whole scalar PATH assignments and selected PATH ARRAY cells,
  preserving source capture before destination selector effects.
- Track independent destination shapes for exact and context-free
  assignments, including destinations without saved seeds.

## 26.1120.164516 - 2026-11-20

- Discover Pythonic COPY_PATH inputs from the selected saved records and
  header, including reverse ranges and previously shifted nodes.
- Track detached destination shapes for exact and context-free copies,
  preserving partial data and allowing destinations without saved seeds.

## 26.1120.163804 - 2026-11-20

- Discover seeded Pythonic PATH appends and inserts in capture order.
  Preserve the seed's saved address and carry successful copies into
  later node reads and transfers.
- Follow exact and context-free seed layouts and report known conversion
  rejections. Keep model-dependent outcomes unresolved.

## 26.1120.163156 - 2026-11-20

- Track Pythonic PATH inserts and deletions that shift nodes. Preserve each
  surviving record's saved input address and its earlier source writes.
- Keep source-created nodes separate from saved inputs, and report unknown
  node origins after uncertain edits or scheduling effects.

## 26.1120.162350 - 2026-11-20

- Track provable Pythonic PATH appends, end inserts, tail deletions and
  rejected indexes during input discovery. Carry the updated shape into
  PATH_LEN and FILE transfers.
- Keep earlier saved inputs distinct from new nodes initialized by source
  writes or FILE input. Retain seed storage on linked refresh.

## 26.1120.161733 - 2026-11-20

- Use known PATH_LEN and NODE_SIZE results in Pythonic input discovery.
  Resolve selectors and branches from the saved node count or checked schema,
  preserving separately evaluated subscript inputs and effects.
- Retain linked PATH roots needed solely for PATH_LEN when refreshing a run.

## 26.1120.160947 - 2026-11-20

- Discover whole PATH and PATH ARRAY inputs in pinned linked runs, using the
  exact storage owner through imported variables and reference arguments.
- Preserve saved PATH roots needed by linked FILE transfers on refresh,
  including READ destinations with no initial field inputs.

## 26.1120.160323 - 2026-11-20

- Discover editable records for whole PATH and PATH ARRAY transfers during
  standalone run preparation and refresh when saved topology still applies.
- Use saved PATH topology to track READ destinations while keeping
  input-stream requirements and unknown topology explicit.

## 26.1120.155439 - 2026-11-20

- Discover PATH header, node and range inputs in Pythonic code, including
  selected PATH ARRAY cells and implicit node schemas.
- Bind discovered PATH fields and records to saved storage for scalar or
  structured input edits. Report missing PATH roots and unavailable nodes.

## 26.1120.154356 - 2026-11-20

- Discover source inputs in explicit FILE transfers, including handle
  selection, OPEN operands, PATH bounds, formats and WRITE data.
- Report required predefined FILE bindings and retain READ destination
  capture order when identifying inputs.

## 26.1120.153141 - 2026-11-20

- Select a declared PATH header with index zero in typed source expressions,
  assignment, routine calls and USING.
- Support named PATH headers and their fields in GET_VAR, SET_VAR, VAR_INFO
  and BYNAME, including headers in PATH ARRAY cells.

## 26.1120.152218 - 2026-11-20

- Resolve computed PATH READ and WRITE indexes to the header or an existing
  node. Validate formats against the selected records.
- Move PATH I/O record selection from the core runtime into the FILE module.

## 26.1120.151252 - 2026-11-20

- Add Pythonic PATH header and inclusive node-range READ and WRITE, including
  descending order and selected PATH array cells. READ fills existing records
  using the shared portable scalar format.

## 26.1120.150429 - 2026-11-20

- Capture the configured serial port ATR_EOL as the default terminator for
  Pythonic text FILEs. Explicit FILE and predefined EOL settings take priority.
- Move SET_FILE_ATR validation to the FILE runtime.

## 26.1120.145853 - 2026-11-20

- Apply explicit serial ATR_READAHD settings to BYTES_AHEAD on Pythonic FILEs.
  Capture the read-ahead window at OPEN and preserve the full supplied RX queue.
- Accept binary mode suffixes and serial AO in saved predefined FILE bindings.

## 26.1120.145016 - 2026-11-20

- Generate waiting-capable Pythonic READ statements for default FILE bindings.
  Unbound input still uses the existing callback path.

## 26.1120.144402 - 2026-11-20

- Support KB:CRKB and WD:name/CRKB for typed READ and READ_KB. Route supplied
  keys, suspension tokens and saved history by device and pane. Untagged
  events continue to select the teach-pendant queue.

## 26.1120.141946 - 2026-11-20

- Support BYTES_LEFT on keyboard FILEs and predefined bindings, including the
  current edited record's unread spaces and terminator.
- Extract FILE descriptors, portable field formats and finite READ execution
  from extended.py into file_io.py while retaining the existing runtime interface.

## 26.1120.141401 - 2026-11-20

- Enable offline socket AP reads after the original open FILE commits its first
  nonempty write. Immediate and queued writes share the same read gate.
  Cancelled writes and reopening leave reads disabled.

## 26.1120.140916 - 2026-11-20

- Extend ATR_TIMEOUT to waiting socket and plain pipe FILE reads. Timed-out
  reads return IO_STATUS 4 and preserve partial input. Serial, socket and
  pipe reads share the same deadline calculation.

## 26.1120.140339 - 2026-11-20

- Extend ATR_PASSALL fixed ASCII reads to offline socket and plain pipe FILEs.
  Preserve socket receive queues and pipe snapshot and overflow rules, with
  atomic publication for both finite and waiting reads.

## 26.1120.135825 - 2026-11-20

- Support ATR_PASSALL fixed ASCII fields on finite and waiting serial FILEs.
  Use the same field planning and typed decoding as raw keyboard input.
  Preserve partial input and destinations through incomplete reads,
  cancellation, and timeout.

## 26.1120.135235 - 2026-11-20

- Enable reads on serial and plain pipe AP FILEs after the first successful
  nonempty write. Serial reads use the separate RX queue; pipe reads start
  at the retained end and respect snapshot, waiting and overflow attributes.

## 26.1120.134457 - 2026-11-20

- Accept ATR_TIMEOUT for typed READ on offline waiting serial and keyboard
  FILEs, including PASSALL and declarative predefined bindings. Incomplete
  reads return with IO_STATUS 4 and retain destinations and buffered input.

## 26.1120.133646 - 2026-11-20

- Apply separate UD and AP access rules to ordinary offline FILE backends.
  UD replaces bytes within the existing file. AP always appends and allows
  reads after the first successful nonempty write on each open.

## 26.1120.132717 - 2026-11-20

- Add WDI and WDO Boolean source banks, port edges, explicit digital
  assignments, and local/peer indirect access.
- Recognize channel zero in panel port input discovery and saved-run
  preparation using the runtime address rules.

## 26.1120.132015 - 2026-11-20

- Recognize inline statement boundaries after bare RETURN, trailing WAIT FOR
  port edges, and bare CANCEL FILE. Keep function result expressions and
  explicit indexed FILE selectors intact.

## 26.1120.131308 - 2026-11-20

- Translate EVAL in REPEAT UNTIL in both structured and labelled control flow.
  Capture at the first test, retain values through iterations and same-loop
  jumps, and discard captures when leaving the loop.
- Follow the first reachable body and eager capture reads during input discovery.

## 26.1120.130621 - 2026-11-20

- Translate WAIT FOR ERROR with a numeric code or wildcard and WAIT FOR
  CONTINUE or POWERUP. Observe new notifications per wait and preserve error
  scope and ordinary terminal task control.
- Include error selectors and notification dependencies in input discovery.

## 26.1120.125942 - 2026-11-20

- Translate global PAUSE PROGRAM conditions and WAIT FOR PAUSE with an
  optional registered task number. Track suspensions in the offline drivers
  and preserve self-pause suppression for qualified global handlers.
- Isolate pause observation per wait or handler activation. Include task
  selectors in input discovery and leave past pauses behind on handler rearm.

## 26.1120.125146 - 2026-11-20

- Capture EVAL operands once per WAIT FOR entry, before live checks and port
  edge sampling. Preserve explicit EVAL routine calls and discover capture
  inputs even when the live Boolean branch is skipped.
- Support blocking and NOWAIT standalone PULSE RDO per the reference
  statement diagram.

## 26.1120.124509 - 2026-11-20

- Translate unparenthesized relative pose and VECTOR expressions in WRITE data
  items, including explicit FILE output and formats introduced with ::.
- Support blocking PULSE RDO in global and motion-local condition actions
  using the existing timed-output model and a separate logical bank.

## 26.1120.123855 - 2026-11-20

- Support rising and falling digital port transitions in Pythonic WAIT FOR.
  Sample each edge once per poll and establish fresh baselines on wait entry
  or address changes. Include edge subscript reads in input discovery.
- Accept port edge predicates before THEN and ENDMOVE in local UNTIL clauses.

## 26.1120.122652 - 2026-11-20

- Translate bare main-program RETURN in Pythonic mode. Finish normally after
  FOR counter cleanup in both structured and labelled execution, and return
  control to the caller of a linked program.
- Report RETURN as terminal in labelled control flow and account for paths
  ended by main-program RETURN during input discovery.

## 26.1120.121835 - 2026-11-20

- Bind wildcard dimensions and repeated bare ARRAY layers in Pythonic
  `CREATE_VAR` type strings using explicit dimension slots from inner to outer.
- Normalize mixed fixed and slot-bound shapes for data, FILE, PATH, queues,
  and named components under the existing allocation and persistence rules.

## 26.1120.120945 - 2026-11-20

- Follow explicit top-level `PAUSE` in linked child bodies limited to
  private scalar storage. A known continuation starts at the saved source
  position and keeps the child's prior initialization facts.
- Leave later reads dormant until a possible continuation. Retain conservative
  candidates when a shared variable, unsupported body, or unresolved task
  effect makes the suspended state uncertain.

## 26.1120.120029 - 2026-11-20

- Defer linked paused-on-entry child discovery when generated Python has
  a verified checkpoint before its first source action. Follow named and
  numbered continuations to the parked entry as possible reads.
- Track task entry requests through structured branches and simple waits.
  Keep dynamic targets, in-body suspension, and unknown synchronization
  effects explicit.

## 26.1120.113144 - 2026-11-20

- Track known numbered conditions from registration through enable and purge
  in linked input discovery. Preserve possible definitions across branches
  and captures across local calls within a linked invocation.
- Evaluate definition operands eagerly. Discover possible callback reads
  at modeled enables and keep conservative candidates when activation order
  depends on a dynamic selection or unmodeled effect.

## 26.1120.112330 - 2026-11-20

- Discover linked motion settings, operands, path bounds, and local handler
  captures in their generated evaluation order. Report possible `WHEN` and
  `UNTIL` reads in blocking and `NOWAIT` motion.
- Report missing motion and group-lock services during linked preparation.
  Keep motion timing, control effects and legacy capture gaps explicit.

## 26.1120.111236 - 2026-11-20

- Discover possible inputs in pinned child bodies reached by a known `RUN_TASK`
  target and in condition predicates and actions. Keep scheduler and scan
  effects unresolved where execution order is unknown.
- Record handler `EVAL` operands in the generated analysis plan and discover
  their reads at definition time, in emitted capture order.

## 26.1120.015327 - 2026-11-20

- Add `runner refresh-project` and **Revise linked** to carry compatible
  owner-qualified inputs to a new linked run and preserve the original results.
- Report changed schemas, missing inputs, omitted variable values, and
  uncertain comparisons. Carry compatible leaves when a shape changes.

## 26.1120.014523 - 2026-11-20

- Prepare owner-qualified input templates when creating or opening pinned linked
  runs. Edit discovered scalars and structured fields in the desktop runner.
- Add `runner create-project --discover` and `runner prepare-project` for CLI
  preparation. Preserve saved results on input edits and verify module pins
  and document revisions before publishing changes.

## 26.1120.013431 - 2026-11-20

- Separate function-call lookup and shared schema conversion emission from the
  expression driver. Share direct conversion calls across assignments,
  arguments, and returns while preserving their capture and binding rules.

## 26.1120.012844 - 2026-11-20

- Move unary, binary, and relative pose operator emission into its own
  module. Preserve short-circuit discovery, operand capture order, and
  model-backed geometry checks.

## 26.1120.012328 - 2026-11-20

- Separate storage loads, writable references, and ARRAY index generation
  from expression lowering. Preserve selector order, named subarray identity,
  and separate handling for captured prefixes and borrowed FILE storage.

## 26.1120.011741 - 2026-11-20

- Give built-in functions and typed output procedures dedicated generators.
  Preserve checked argument order, register and conversion output storage,
  and pose source capture before UNPOS writes.

## 26.1120.011128 - 2026-11-20

- Move procedure dispatch, FILE operations, and DELAY, WAIT, and PULSE
  generation out of the statement driver. Preserve source checkpoints,
  one-time operand capture, and procedure lookup order.

## 26.1120.010454 - 2026-11-20

- Separate generated Program setup, execution entry points, and standalone
  CLI bindings from the compiler driver. Emit routine frames with the routine
  generator and preserve runtime state, checkpoints, and output.

## 26.1120.005844 - 2026-11-20

- Separate routine interface and local declaration checks from module
  validation. Preserve module-scope interface bounds, routine-local
  constants, and declaration diagnostic order.

## 26.1120.005405 - 2026-11-20

- Separate ARRAY schema resolution for declared storage, routine parameters,
  and results. Preserve named identity, fixed and wildcard dimensions, and
  capacity checks for nested and resource arrays.

## 26.1120.004815 - 2026-11-20

- Separate named TYPE resolution and expanded schema checks from declaration
  validation. Share the iterative dependency walk with CONST resolution while
  preserving source order and cycle diagnostics.

## 26.1120.004338 - 2026-11-20

- Separate scalar constant evaluation, bounded built-in calls, and CONST
  dependency ordering from declaration validation. Preserve lexical scope,
  fold order, and diagnostic locations.

## 26.1120.003902 - 2026-11-20

- Separate source reference normalization from declaration resolution.
  Preserve chained ARRAY index order, lexical USING capture, and bare
  routine call resolution before routine effect analysis.

## 26.1120.003340 - 2026-11-20

- Run routine effect analysis after declaration resolution. Separate direct
  effect collection, call propagation, and retained-alias checks that protect
  FOR counter storage.

## 26.1120.002847 - 2026-11-20

- Give body dispatch and FOR scope unwinding a dedicated Python generator.
  Share SELECT case emission between structured and labelled bodies while
  preserving source checkpoints and counter lifetime.

## 26.1120.002515 - 2026-11-20

- Share FOR counter checks, capture, and bounds between structured Python and
  label dispatch. Move USING entry generation into its own module and keep
  PATH node classification in the shared type queries.

## 26.1120.002038 - 2026-11-20

- Separate condition-handler and connected-timer compilation from the statement
  dispatcher. Preserve callback capture, timer ownership, and checks for
  asynchronous writes to active FOR counters.

## 26.1119.235739 - 2026-11-19

- Separate offline motion operand checks and request generation from the
  general statement dispatcher. Preserve setting, selector, and callback
  capture order.
- Generate task control, event/semaphore signals, and ABORT through a
  dedicated module while preserving local and addressed task behavior.

## 26.1119.235207 - 2026-11-19

- Check robot frame, tool, and pose write targets separately from generation.
  Stage source capture before selectors and keep system reads in the same
  generation module.
- Move staged READ and WRITE generation and format checks out of the statement
  dispatcher. Preserve default FILE bindings and aggregate capture order.

## 26.1119.234539 - 2026-11-19

- Check assignment schemas before emitting scalar, aggregate, and collection
  writes. Share conversion selection with routine arguments and returns while
  preserving concrete ARRAY receiver checks and source-before-destination order.

## 26.1119.233726 - 2026-11-19

- Generate routine calls and RETURN values in a dedicated module. Use checked
  result plans for scalar, ARRAY, and collection returns, and share conversion
  selection and report recording with routine arguments.

## 26.1119.233044 - 2026-11-19

- Collect routine binding, conversion, and service call records in a dedicated
  reporting module. Generate service references, bounded arrays, and captured
  values through separate operand handlers.

## 26.1119.232343 - 2026-11-19

- Check direct BYNAME operands and plan logical collection argument capture
  before emitting calls. Move FILE prefix selection, routine reference
  queries, and service storage checks into scoped type analysis.

## 26.1119.231711 - 2026-11-19

- Plan routine argument binding and forwarding checks in call analysis. Check
  parameter compatibility and active FOR counter restrictions before emitting
  the call. Validate service operand schemas and PATH NODEDATA in the same
  module.

## 26.1119.230858 - 2026-11-19

- Separate routine argument conversion, fixed ARRAY forwarding and service
  signature checks from Python emission. Use the same conversion rules for
  reference analysis and emitted routine calls.
- Record the remaining linked runner milestones and the current implementation
  order in the roadmap.

## 26.1119.230039 - 2026-11-19

- Discover read-before-write candidates in saved linked projects through the
  CLI and desktop. Trace matching synchronous calls, reference parameters,
  and imported global aliases across pinned modules. Report unresolved effects
  and retain the saved inputs and results.

## 26.1119.225206 - 2026-11-19

- Create linked run documents from the desktop. Select cooperative Python
  modules, choose a declared entry program, and set the scheduler tie-break
  order. Validate the reviewed module hashes again before saving.

## 26.1119.224734 - 2026-11-19

- Open pinned linked runs from the desktop, edit and save their offline context,
  and replay or cancel using the shared scheduler. Show module pins and saved
  snapshots by program. Retain the last result on input saves and reject edits
  after a module or the document has changed.

## 26.1119.223627 - 2026-11-19

- Export cooperative Python modules from an explicitly selected linked source
  project with `project --python-out`.
- Prepare and replay a CLI saved run that pins every generated module and
  starts one named program. Reuse the source linker and scheduler, capture
  each program's state, and preserve explicit inputs on replay and failure.

## 26.1119.222702 - 2026-11-19

- Edit record, array, joint and pose fields in a paged desktop draft. Save
  the selected input together, retaining unrelated context and the last run.
  Position registers require complete data and preserve existing types and groups.
- Check SELECT selectors and CASE expressions in a typed pass before emitting
  the dispatch call. Preserve evaluation order, source diagnostics, and reports.

## 26.1119.221310 - 2026-11-19

- Edit discovered scalar variables, array cells, record fields, joint axes,
  numeric and string registers, and configured logical ports from the desktop
  input list. Validate the value against the pinned target and preserve other
  inputs and the last result.
- Separate unary and binary operator type rules from Python emission.
  Preserve operand evaluation order, source diagnostics, and report metadata.

## 26.1119.214847 - 2026-11-19

- Extract the KAREL parser, AST, declaration and type resolution, control-flow
  validation, expression lowering, Python generation, and report assembly.
- Put installation and the first conversion near the top of the README. Move
  the detailed feature history and service reference into the feature guide.
- Add desktop discovery, validated context editing, saved input refresh,
  execution, cancellation, and result inspection for standalone Pythonic runs.

## 26.1116.161602 - 2026-11-16

- Recognize STR_LEN as a pure discovery operation rather than an unknown service.
  Retain known results from all 17 existing checked scalar math/text builtins,
  including nested calls used in branches, FOR bounds, ARRAY/register addresses
  and own-program GET_VAR paths.
- Evaluate arguments once in source order, retaining internal routine effects
  and snapshots before later arguments. Nonreturning arguments skip remaining
  arguments; unknown values remain inputs without guessed initial data.
- Use only bounded known scalars and the existing pure helpers in a temporary
  Pythonic numeric scope. Known domain failures are explicit scalar-call gaps;
  unavailable scalar storage cannot contribute stale constant facts. Target code,
  services and callbacks are never executed by folding.
- Retain the floating category of known INTEGER-to-REAL storage promotions,
  including internal function results, so ABS and later arithmetic use the
  existing REAL domain rather than falsely applying INTEGER overflow rules.
- Add authored standalone discovery/execution examples, a linked runtime project,
  focused regressions and current guides. Existing emitted execution, persistence
  formats and historical strict behavior remain unchanged.

## 26.1116.155331 - 2026-11-16

- Correct FOR-loop input discovery to read the captured counter after final-bound
  effects, matching existing Pythonic execution. Changed starts no longer hide
  reachable inputs or retain reads from proven empty ranges.
- Preserve selector capture, one-time bound evaluation, TO/DOWNTO order, typed
  reference versus private argument effects, early returns and counter cleanup.
  Unknown starts widen conservatively; unproven initialized starts are explicit
  gaps, including SHORT missing-state and external routine effects.
- Add authored discovery/execution fixtures and linked reference-bound execution,
  focused regressions, current guides and a semantic ledger. Runtime generation,
  saved JSON formats and historical strict behavior remain unchanged.

## 26.1114.151852 - 2026-11-14

- Preserve independent per-leaf availability and exact-schema constant facts
  across partial data assignments, private arguments and function results.
  Known cells no longer disappear when unrelated fields remain missing.
- Permit legal partial copies of fresh local data without inventing local
  inputs. Merge return-path facts conservatively and retain captures before
  later selector/argument effects, with no private copyback.
- Keep reads of unproven leaves, full-value consumers, geometric conversion and
  CONFIG packing preconditions explicit. Drop uncast constants across schema
  conversions; unknown SHORT casts retain possible missing-state gaps while
  proven safe leaves remain available.
- Add two authored standalone discovery/execution examples and a linked result
  project, focused flow/conversion/budget checks, and current README/guides.
  Existing runtime copies and persistence formats remain unchanged.

## 26.1114.144849 - 2026-11-14

- Correct input discovery for Boolean AND/OR: skipped right operands contribute
  no reads or writes; optional right-hand effects merge with the skipped path.
  A skipped routine can no longer hide a later read-before-write input.
- Record the checked emitted evaluation category in generated source contracts.
  Keep INTEGER bitwise operations eager, left operands evaluated once, source
  locations intact and existing runtime execution unchanged.
- Preserve required effects, decisive Boolean results and nonreturning branches.
  Older contracts use proven operand facts or report an explicit operator-mode
  gap without assuming right-hand writes. No target execution is introduced.
- Add authored Boolean/INTEGER discovery examples and a linked project, plus
  focused side-effect, alias, loop, service, template and integrity checks.
  Update the README and guide; existing persistence formats remain unchanged.

## 26.1114.142854 - 2026-11-14

- Add direct bounded STRING scalar and ARRAY-element parameter syntax to
  Pythonic source, including module constants, pure calls and inline ARRAY layers.
  Reuse the existing alias-based capacity, borrowing and private-value rules.
- Forward borrowed generic scalar STRINGs into bounded direct/alias interfaces
  with the unchanged concrete routine-entry check before callee frame/body.
  Preserve aliases, earlier argument effects, pause/stop behavior and write proofs.
- Keep known mismatched bare scalar references rejected, ARRAY capacity changes
  private, linked signatures exact and internal strict parsing unchanged.
- Record bounded-formal and guarded-forwarding metadata with physical origins;
  discovery reports conflicting concrete borrowed capacities explicitly.
- Add two authored standalone examples and a linked project; update the README,
  guides and targeted regressions without changing JSON persistence formats.

## 26.1114.140436 - 2026-11-14

- Retain concrete ARRAY shape and element-capacity facts through private
  parameters and internal function results during input discovery. Known
  ARRAY_LEN metadata can bound existing small-loop analysis without reading cells.
- Preserve borrowed aliases and private-copy isolation. Conflicting concrete
  constraints, unknown return shapes, partial values and possible converted
  SHORT missing sentinels retain explicit analysis gaps.
- Apply conservative scalar storage facts at function returns as well as writes,
  preventing uncast result constants from hiding reachable initial reads.
- Add two authored execution/discovery examples and targeted shape, lifetime,
  metadata-order and no-execution checks. Keep the README and guides current.

## 26.1114.132158 - 2026-11-14

- Add fixed and mixed fixed/wildcard ARRAY formal dimensions in Pythonic source,
  including inline layers, module constants and pure compile-time expressions.
  Validate rank, size and minimum storage without allocating parameter containers.
- Preserve borrowed aliases when forwarding unknown ARRAY sizes to a constrained
  anonymous interface; keep concrete routine-entry checks before the callee body.
  Generic runtime compatibility, value conversions and exact linked interfaces remain unchanged.
- Retain FILE/PATH/queue ownership, BYNAME row constraints, missing data, STRING
  capacity inheritance, pause/stop behavior and active-counter write proofs.
- Keep input discovery conservative across clipped STRING/integral values and
  REAL-to-SHORT missing sentinels so uncast constants cannot hide initial reads.
- Add scoped formal/forwarding metadata, three authored standalone examples and
  one linked project, with focused shape, alias, resource and failure checks.
  Update the README; native acceptance and strict extensions remain unclaimed.

## 26.1113.190359 - 2026-11-13

- Add checked compile-time evaluation for 17 pure scalar math/string built-ins
  in Pythonic CONST expressions and static schemas. Support nested calls,
  forward dependencies, local declarations and linked-module interfaces.
- Reuse the existing runtime numeric/string domains, enforce arity, nesting and
  evaluation limits, and emit resolved scalar values without runtime calls.
  Keep user/external routines, services, storage and geometry/resource reads blocked.
- Record scoped call/type/source origins and policy metadata. Preserve internal
  strict call rejection, existing namespace/cycle checks and exact linked schemas.
- Add three standalone authored examples, one linked project and focused value,
  shape, nonexecution, diagnostics and compatibility checks. Update the README.

## 26.1113.184321 - 2026-11-13

- Add `runner refresh old.run.json new.run.json [--target converted-v2.py]`.
  Rediscover without target execution, keep the original document/results and
  limits, and prepare a fresh result section from edited inputs rather than outputs.
- Preserve compatible record fields, same-rank/identity array coordinates, joint
  axes and fitting strings across changed root schemas. Leave incompatible or
  new data explicitly missing; retain removed/unrelated context and bank settings.
- Record added, removed, changed and retained source inputs, root migration
  counts, remaining requirements and immediate source-document/hash provenance.
  Keep incomplete comparisons unresolved and plain-context baselines explicitly
  unknown; avoid accumulating history.
- Reject interrupted running markers, malformed annotations, input/output aliases,
  changed source documents and target races before publication. Keep compatible
  saved-run and input-template contracts available to CLI/host callers.
- Add focused migration, nonexecution, publication, CLI and replay checks.
  Complete discovery, graphical editing and linked execution remain planned.

## 26.1113.182520 - 2026-11-13

- Add `runner create --discover` to prepare editable whole-root variable shapes,
  including arrays, records, joints and explicit unknown BYTE markers. Save
  source-bound discovery, edit pointers and remaining requirements alongside
  the original context and separate execution results in one run document.
- Preserve supplied context values and services, reject conflicting root types,
  and keep register capacities, port configuration and missing values explicit.
  Treat preparation annotations as a snapshot; edited inputs replay independently.
- Check source identity during preparation and validate optional annotation
  envelopes before execution. Keep old context-only run documents compatible.
- Correct integer NOT/AND/OR constant folding in input discovery so branch and
  selected-address analysis follows Pythonic bitwise behavior.
- Add focused context-shape, CLI, preservation, stale-data and replay checks.
  GUI editing, complete discovery and linked execution remain future work.

## 26.1113.180825 - 2026-11-13

- Add nonexecuting Python input discovery through the runner CLI/API. Follow
  source assignments, branches, loops, SELECT and known routine reference/value
  arguments; retain typed field/element paths and original include locations.
- Identify direct ports, numeric/string/position register reads and own-program
  static GET_VAR paths, separating required and conditional source candidates.
  Keep dynamic addresses, unknown effects, local/derived missing data and limits explicit.
- Embed bounded literal source contracts with payload and Python AST fingerprints;
  reject stale execution syntax or metadata without importing the target.
  Leave unavailable analysis explicit without blocking source conversion.
- Add authored discovery/execution fixtures, CLI/report protection and focused
  regressions; keep automatic value population, full discovery and GUI work planned.

## 26.1113.170837 - 2026-11-13

- Add the standalone Pythonic run-document API and CLI. Prepare versioned JSON
  without importing/executing the target, then explicitly run pinned Python
  from a fresh supplied ExecutionContext while retaining original inputs.
- Save variables, available context, bounded WRITE text and distinct completion,
  error, abort, stop, pause and cancellation results. Clean interrupted
  continuations; preserve partial results and identify unavailable captures.
- Protect target/context aliases and old reports, publish JSON atomically,
  detect stale code and document edits, and retain an unresolved running marker
  after interrupted publication. Add lifecycle, failure and runtime-only CLI tests.
- Ignore recommended .run.json files and reject run-document instances from
  public source while allowing the semantic contract documentation.
- Mark the runner foundation released; automatic input discovery, the GUI
  parameter editor and workbench execution remain planned.

## 26.1113.163833 - 2026-11-13

- Preserve an enclosing REPEAT's UNTIL after an inline MOVE, using the nearest
  parsed block. Accept a following WITH MOVE as a separate statement, with its
  settings applied only to that following request.
- Keep comma-led motion clauses independent of loop termination. Diagnose
  orphan WHEN/UNTIL clauses and missing ENDMOVE/ENDCONDITION explicitly, with source
  locations, while retaining malformed-source and handler-action restrictions.
- Add all-form, nested-loop, pause/resume, linked and diagnostic regressions,
  a runnable example with independent fixtures and current documentation.

## 26.1113.161626 - 2026-11-13

- Preserve Pythonic COMMENT metadata up to 254 decoded ASCII characters,
  reporting source locations and lengths beyond the reference's 16-character
  native attribute limit. Retain full text, quote scanning and existing checks.
- Add a read-only compatibility audit for explicitly selected source trees:
  byte hashes, distinct/duplicate counts, Python 3.11 syntax checks, grouped
  diagnostics and pinned-manifest baseline comparisons. Never execute inputs
  or translations; preserve old reports and skip child links/junctions.
- Add authored metadata and audit API/CLI regressions and update public guides.

## 26.1113.145430 - 2026-11-13

- Add Pythonic model-backed JOINTPOS inputs to SET_POS_REG/SET_EPOS_REG and
  Cartesian inputs to SET_JPOS_REG. Use the selected register group model,
  preserving typed input snapshots before later status/group selectors.
- Stage complete XYZWPREXT or JOINTPOS9 values before one destination update
  and zero status. Retain destination presence/data, bank/domain/model/status
  bindings through charged preparation, callbacks and numerical solving.
- Share read/write guards and protect aliases before failure statuses too.
  Preserve matching input paths and conservative types; add all-setter, linked,
  handler, callback, budget and JSON checks plus current reports/documentation.

## 26.1113.143256 - 2026-11-13

- Add model-backed GET_POS_REG reads of stored joints and GET_JPOS_REG reads
  of stored Cartesian poses. Use the selected register group's explicit model,
  active frame/tool and inverse seed, preserving original stored types/widths.
- Retain bank/domain/source/model/status bindings and data through charged
  preparation and numerical solving. Reject callback conflicts and source/bank
  status aliases before result/status publication, with sticky abort preserved.
- Share bounded model-value publication snapshots, including joint-axis
  addresses, with system transfers. Add model/callback/group/budget and linked
  CLI/replay checks, independent fixtures and current documentation.

## 26.1113.140913 - 2026-11-13

- Add explicit model-backed whole frame/tool GET_VAR row-to-JOINTPOS and
  JOINTPOS SET_VAR-to-XYZWPREXT transfers using the calling root group model,
  selected frame/tool and supplied inverse seed. Retain CONFIG/external axes.
- Retain endpoint bank/group/table/row/selection, resolver/cache, source state
  and output locations/data/containers through preparation. Reject conflicting
  callback or checkpoint edits before publication, preserving completed effects.
- Keep modeled writes limited to absent numbered or complete existing rows;
  Cartesian repairs, field contracts and explicit binding precedence remain.
  Add linked/handler, callback, budget and saved JSON checks plus current docs.

## 26.1113.135123 - 2026-11-13

- Accept complete JOINTPOS source values for whole numbered and active frame/
  tool assignments. Reuse independent XYZWPREXT conversion with the calling
  root group's explicit model and selected frame/tool before target selectors.
- Preserve CONFIG/external axes, one-time evaluation, destination publication,
  prior callback effects and sticky abort. Destination groups choose storage;
  linked routines and handlers keep caller conversion context.
- Add capture/failure/ownership/model checks, a linked external-axis example,
  saved JSON replay and current report, README and semantic contracts.

## 26.1113.133642 - 2026-11-13

- Give prismatic DH solver rows a 100 mm update cap, retaining 10 degrees for
  revolute rows. Add positive finite per-row `ik_step_limit` overrides in each
  joint's units, with a common direction-preserving scale for free-axis updates.
- Support long linear travel through existing inverse conversions, ARRAY and
  variable transfers, IN_RANGE and CHECK_EPOS. Preserve explicit joint limits,
  fixed external axes, per-seed iterations, execution budgets and failed outputs.
- Add authored mixed-axis, long-travel, invalid-setting, persistence and atomic
  failure checks, a CLI example and current report/documentation contracts.

## 26.1113.131556 - 2026-11-13

- Add KCL edits of owned paused-local PATH header/node data, including PATH-bank
  selections, scalar literals, named records/ARRAY rows, poses, CONFIG fields and
  joint/external-axis values. Preserve exact selected data rules and SHORT clearing.
- Select bank NODEDATA through metadata before admission. Charge complete local
  scopes, retain frame/context/owner protections, and stage each data edit in an
  independent containing PATH before validating known data and complete POSITIONs.
- Publish only the selected original cell/container, keeping live header/node
  objects and unselected data. Add linked worker/library continuation, geometry,
  ownership, budget, alias and failure checks plus current report/documentation.

## 26.1113.123928 - 2026-11-13

- Add exact KCL named copies into owned PATH/QUEUE_TYPE locals in paused routines,
  including banks, selected components and final rows/planes. Read local or
  borrowed formal sources before module-global fallback; add local prefix SHOW.
- Charge complete receiver/source local scopes and validate retained task/run/
  continuation/frame/root/target, contexts/stores and compiler metadata after
  checkpoints. Whole-root aliases and timer claims still protect the receiver.
- Preserve partial PATH data, queue state and receiver identities while copying
  independent payloads. Keep borrowed destinations, FILE/literal/data-field edits
  and suspended-frame persistence excluded. Add linked worker/library execution,
  source-scope, budgeting, ownership and continuation checks.

## 26.1113.121848 - 2026-11-13

- Extend detached KCL logical copies to final PATH/queue ARRAY rows and planes,
  including comma/chained indexes and named components. SHOW VAR reports their
  remaining dimensions and typed selected values.
- Locate cells through bounded metadata, then charge and validate complete
  containing banks for prefix sides. Prepare independent source data after the
  final charge; preserve receiver cells, headers and unselected queue links.
- Reject changed target owners/backing storage, malformed or oversized siblings,
  and changed admitted counts before publication. Keep generic data codecs and
  FILE/local collection-prefix guards. Add standalone/linked replay examples and
  focused ownership, budgeting, inspection and failure regressions.

## 26.1113.115951 - 2026-11-13

- Extend opt-in KCL named copies to exact detached scalar PATH/QUEUE_TYPE
  values, whole collection banks and complete indexed or named components.
  Preserve valid partial PATH data and uninitialized queue state.
- Charge descriptor/content units for both source and receiver before copying.
  Recheck the original target location/store, whole-owner protection and admitted
  counts after checkpoints, then validate both selections before publication.
- Keep receiver cells/headers live, replace PATH nodes independently and reset
  only copied queue buffer links. Add standalone/linked examples, exact replay,
  ownership/budget regressions and the public logical-copy policy.

## 26.1113.114732 - 2026-11-13

- Check captured dynamic-display scalar/label locations and label ARRAY layout
  on every sample. Whole missing label arrays display stars; malformed or
  retargeted storage displays question marks and can recover when repaired.
- Validate every due window before polling publishes fields, and every affected
  window before ordinary cancellation clears fields or removes bindings. Failed
  explicit polls preserve grids, history, clock and deadlines. Interrupted
  cleanup still releases bindings when a surface cannot paint.
- Validate initial window storage and recheck the status location after sampling
  before initial paint/registration. Document the offline recovery contract and
  add focused recovery, multiwindow failure, cleanup and saved-state checks.

## 26.1113.053732 - 2026-11-13

- Extend opt-in KCL SET VAR and SET LOCAL VAR named data copies to final
  ordinary ARRAY rows/planes, including chained static indexes, record fields
  and exact named components. SHOW VAR/SHOW LOCAL VAR report selected data.
- Defer prefix payload copies until copy budget admission. Re-resolve target
  prefixes against original cells after charges and retain whole-owner alias,
  timer, FOR, paused-frame and lifecycle checks. Guard detached root bindings
  against retargeting to another location holding the same value.
- Keep complete source validation, exact schemas, independent copied data
  and stable receiver identities. Add standalone/linked examples and focused
  row/plane, ownership, budgeting, callback-change, listing and replay checks.

## 26.1113.050704 - 2026-11-13

- Extend shared dictionary/form/table value paths to chained static indexes
  and final ordinary ARRAY rows. Dictionary formats retain scalar inputs;
  form choices/function labels and table columns accept matching STRING or
  typed data rows with existing bounds and owner rules.
- Reuse ordinary live prefix capture and complete containing-data validation.
  Retain original cells across root/list replacement, preserve real-cell
  overlap checks and reject resized table-row storage before cell reads/writes.
- Add headless refresh/edit/cleanup, source ownership, system binding and
  saved-state checks plus an authored chained dictionary-path example.
- Refresh runtime-only test copies for the shared reference helper and align
  older malformed-ARRAY/PASSALL CONFIG expectations with supported syntax/input.

## 26.1113.045148 - 2026-11-13

- Extend Pythonic DAQ_REGPIPE/DAQ_WRITE named paths to selected PATH nodes,
  node/header data and ordinary ARRAY rows/planes, including comma/chained
  indexes, named components, foreign roots and linked source owners.
- Register selected schemas without copying values. Charge selected leaves
  and packed/pending bytes before encoding; preserve exact record identity,
  existing portable binary layouts and original selected-cell ownership.
- Check captured source/status reference locations across record and flush
  preparation. Retargeting or retained-list resizing raises before publication
  while preserving completed host edits, ring/pending bytes and start counts.
- Add a row/PATH-node binary FILE example and focused encoding, budgeting,
  linkage, replay, alias, source/status binding and flush-conflict checks.

## 26.1113.044103 - 2026-11-13

- Extend Pythonic ADD_BYNAMEPC to named ordinary ARRAY rows and planes,
  including comma/chained indexes, named components, record and PATH-node
  fields, explicit foreign roots and linked source owners.
- Capture original selected cells without copying the containing ARRAY.
  Admit schema/capacity and charge each scalar before copying selected data;
  retain existing typed items, data checks and atomic buffer/index updates.
- Keep original cells when host code replaces the root list; reject resizing
  retained storage before packet/status publication. Preserve default
  GET_VAR/SET_VAR and ordinary prefix validation.
- Add a row/plane packet example and focused encoding, ownership, budget,
  linkage, replay, invalid-data and containing-storage regressions.

## 26.1113.043110 - 2026-11-13

- Extend Pythonic ADD_BYNAMEPC to selected PATH nodes, fields and headers,
  including PATH ARRAY cells, explicit foreign roots and linked source owners.
  Reuse existing typed data items; whole resource serialization stays excluded.
- Defer selected PATH-bank data copying until schema/capacity and scalar
  budget admission. Keep default ordinary node validation and lookup guards.
- Check captured buffer/index/status and expanded-source reference locations
  across preparation. A changed binding raises before packet writes or send
  publication, preserving completed host edits and the prior status value.
- Add a runnable PATH-node packet example and focused lookup, replay,
  budgeting, linkage, removal and reference-retargeting regressions.

## 26.1113.041016 - 2026-11-13

- Fix XML_SETVAR overwriting callback edits made after target copying. Retain
  bounded data/storage witnesses and captured target/status bindings, then verify
  the target before publishing any valid staged XML update.
- Preserve completed edits, status, FILE position/status and current event on a
  publication conflict. Keep pre-copy edits, same-value scalar writes, unrelated
  data changes and ordinary status-value completion behavior.
- Add nested record/ARRAY/joint, live-view, builtin/PATH, signed-zero, binding,
  linked-source and pause/resume regressions; retain existing XML root/path guards.

## 26.1113.034417 - 2026-11-13

- Extend Pythonic ADD_BYNAMEPC to complete ordinary ARRAY, record and joint
  values plus BYTE/SHORT/BOOLEAN scalars. Expand ordered existing typed items,
  promote narrow/Boolean data to INTEGER and append one final marker atomically.
- Preflight schema/capacity before expansion, charge scalar capture before
  copying and retain source-schema and destination buffer/index contracts.
  Data/capacity failures preserve the old packet; budget or changed-target
  failures propagate without overwriting status or completed callback effects.
- Add an authored mixed-data packet example and wire, lookup, linkage, replay,
  initialization, capacity, budget and callback-mutation regressions.

## 26.1113.032956 - 2026-11-13

- Add optional RGB555/RGB565 BMP export preferences to supplied grayscale/RGB
  8/16-bit vision rasters used by V_SAVE_IMREG. Emit checked little-endian words,
  header/mask variants and padded bottom-up rows with direct sample quantization.
- Preserve original samples, capture/register metadata and JSON replay; PNG
  output and default BMP bytes retain their existing behavior. Reject alpha or
  palette combinations and retain size, budget and whole-file publication guards.
- Add independent wire-format/quantization checks, transport and linked-source
  regressions, plus an authored grayscale/RGB/PNG export example.

## 26.1113.031802 - 2026-11-13

- Accept fixed literal ARRAY type strings in Pythonic CREATE_VAR, including
  comma-separated dimensions and normalized inline layers for data, FILE,
  PATH and QUEUE_TYPE banks. Supplied dimension slots add outer dimensions;
  named components keep their identities and explicit owner resolution.
- Retain schema, quota, group/pool, collision, budget and checkpoint guards.
  Add an authored example and allocation, data/resource, linkage, archive,
  JSON replay and failed-publication regressions. Repeated bare layers,
  wildcard/expression dimensions and anonymous nested runtime schemas remain blocked.

## 26.1113.030641 - 2026-11-13

- Accept inline ARRAY OF ARRAY source spellings in globals, locals, TYPEs,
  record fields, wildcard parameters and fixed/wildcard function results.
  Normalize adjacent anonymous layers to existing comma-separated dimensions
  before resolution, preserving named component identities and resource rules.
- Retain rank, shape, capacity, wildcard, initialization, ownership and exact
  linkage checks. Add source-origin report metadata, a runnable example and
  focused data/resource, linked-interface and saved-schema regressions.

## 26.1113.024622 - 2026-11-13

- Accept uniform WRITE formats on empty headerless PATHs, initialized queues and
  all-empty banks/selected rows or planes. Validate declared scalar text or binary
  domains, then retain one empty item without field padding or dummy payloads.
- Preserve capture-before-format effects, FILE-open checks, initialization,
  schema, input, operation and budget guards. Add authored empty/populated output
  examples and text/binary, transport and linked routine regressions.

## 26.1113.022600 - 2026-11-13

- Build public report limitations from current Pythonic policies instead of
  filtering legacy strict prose. Remove false restrictions on forward types,
  nested/sibling jumps, partial aggregate copies, conversions and formatted output.
- Keep the existing limitations string list and add stable category IDs, policy
  references and guide paths through limitation_details/limitation_policy.
  Align positional/record/ARRAY policy descriptions with executable source forms;
  retain the internal legacy report and public strict-mode milestone.

## 26.1113.015600 - 2026-11-13

- Accept fixed-width source-directory question captures in Pythonic COPY_FILE and
  RENAME_FILE destinations, independently of final-filename captures. Combine
  captures with repeated whole-component stars and one destination globstar.
- Check all source globstar alignments with bounded, precharged match grids.
  Missing, ambiguous or count-mismatched captures use status 2 before publication.
  Preserve complete-batch path, alias, collision, busy, quota and rescan checks.

## 26.1113.014008 - 2026-11-13

- Extend Pythonic SET LOCAL VAR to checked static field/element destinations and
  named data copies, including complete local ARRAYs and records. Prefer selected
  frame sources, then module globals, with explicit cross-program lookup available.
- Precharge containing-root leaves for new edits and retain task, continuation,
  frame, root and target identities across checkpoints. Recheck whole-root alias,
  timer and FOR guards; preserve read-only pose columns and bounded CONFIG fields.
  Add a linked pause/copy/edit/resume example with independent expected results.

## 26.1113.012240 - 2026-11-13

- Extend Pythonic KCL SET VAR named-value copies to exact initialized ARRAYs and
  user records, including nested data and complete selected components. Retain
  receiver storage, precharge declared leaves, and recheck captured targets and
  protection after checkpoints before copying and publishing.
- Accept VECTOR, CONFIG, POSITION, XYZWPR, XYZWPREXT and JOINTPOS literals in
  paused owned SET LOCAL VAR roots. Preserve retained field/axis references,
  timer claims, borrowed storage and compiler FOR protections.

## 26.1113.010346 - 2026-11-13

- Accept adjacent destination stars in Pythonic COPY_FILE and RENAME_FILE.
  Repeat complete directory names, filename stems and optional extensions at
  every star, including `pre_**`, `***` and `**.**`. A whole-directory `**` retains its
  distinct depth-preserving role and remains limited to one component.
- Preserve complete-batch depth, collision, alias, busy, path, quota and budget
  checks across memory, virtual-volume, rooted and configured plain-PIP routes.
  Include authored regressions and a runnable adjacent-star/globstar example.

## 26.1113.004611 - 2026-11-13

- Retain edited and PASSALL keyboard FILE read bindings across waits and pauses.
  Check descriptor, pane/history/echo, registry, calling-root and cursor ownership
  before continuing or accepting cancellation; direct host generators also check.
- Keep foreign or missing owner slots reserved during cleanup. Block reuse and
  preflight predefined cleanup before releasing other handles. Record failures
  using captured request/root/pane metadata when live job metadata changes.

## 26.1113.002947 - 2026-11-13

- Accept explicit CR markers in PASSALL keyboard reads, including leading,
  repeated and CR-only forms. Discard through one supplied raw terminator between
  fixed fields; literal controls inside fixed STRING fields remain data.
- Stage fields and discard regions as one bounded transaction. Count discarded
  bytes in position/history, preflight minimum space, and retain pending input
  on missing terminators, invalid later data, pause or cancellation.

## 26.1113.001944 - 2026-11-13

- Accept quoted STRING format 2 in PASSALL keyboard reads with explicit widths
  in 2..254. Count encoded quotes/padding, decode doubled apostrophes and consume
  complete fields before truncating. Mixed numeric fields and STRING ARRAYs use
  the same checked input transaction.
- Preserve raw prefixes and destinations on malformed quotes, pause and
  cancellation. Unquoted fields retain literal quotes/control bytes.

## 26.1113.001101 - 2026-11-13

- Accept fixed-width INTEGER, BYTE, SHORT, REAL and BOOLEAN text in PASSALL
  keyboard FILE reads, mixed with literal STRING fields without ENTER. Reuse
  checked numeric formats and ordinary ARRAY/queue input expansion.
- Retain the complete raw prefix and every destination on malformed numeric
  input. Preserve pause, cancellation, input recovery and single capture of
  selectors and formats; raw binary keyboard transfer remains unsupported.

## 26.1112.221401 - 2026-11-12

- Keep waiting serial READs on their original buffers, port registration,
  calling root and capacities across polls and pauses. Reject replacement
  sources before input publication or cancellation, retaining foreign slots.
- Use targeted tests and CLI smoke checks for routine iterations; run broader
  validation about every 20 iterations or sooner when scope/risk warrants it.

## 26.1112.215507 - 2026-11-12

- Add per-port serial `reclaim_input` opt-in. Successful finite and waiting READs
  release consumed RX bytes, preserve the unread suffix and reset the relative
  cursor, freeing capacity for later feeds and TX without closing the FILE.
- Budget retained-suffix movement before reclaiming serial and socket binary
  reads publish values. Failed, canceled and budget-exhausted reads retain input.
- Validate finite serial/socket read registrations during preparation and
  cancellation. Reject changed connections and wait-policy reclassification.

## 26.1112.213252 - 2026-11-12

- Preserve a CRLF separator split across successful text READ requests on
  pipes, sockets and serial streams, including finite reads after host feeds.
  Lone CR records still complete immediately.
- Keep optional LF consumption atomic with the next successful READ. Reset
  continuation on seek, reopen, truncation or lost pipe input; preserve it when
  a circular pipe discards only previously consumed history.

## 26.1108.041442 - 2026-11-08

- Locate text record boundaries on demand. Retain one current record boundary
  and restore the complete cursor when a text queue read rolls back.
- Wait for an opening quote after a whitespace-only stream fragment. Require
  a record separator for CR markers preceding a destination field.

## 26.1108.035759 - 2026-11-08

- Let waiting PIP reads follow authorized circular cursor adjustments between
  polls. Reject arbitrary cursor changes and overwrites during byte capture.
- Honor pipe snapshot boundaries in direct typed reads. Prevent direct reads
  from consuming a pending operation's input and preserve cancellation after
  authorized cursor movement.

## 26.1108.034130 - 2026-11-08

- Budget DAQ record encoding, pending batch copies and frozen FILE views
  before staging them. Recheck the pipe before publishing a stream batch.
- Detect ring changes during live FILE READ preparation, including same-size
  record replacement. Frozen readers keep their captured data.

## 26.1108.032524 - 2026-11-08

- Check PC BYTE buffer and remote attachment ARRAY bounds before copying.
  Capture only the selected cells of rows and nested selections before later
  output-selector effects.
- Budget PC buffer builders and packet preparation. Preserve the original
  buffer, index, status and outbox when preparation exhausts the budget.

## 26.1108.030730 - 2026-11-08

- Validate RMCN_SEND XML incrementally and budget parsing, final source
  verification and hex expansion. Recheck the original XML and current
  outbox capacity before deleting the source.
- Count retained payload hex by length. Check attachment and saved-row
  quotas before encoding or decoding their payloads.

## 26.1108.024726 - 2026-11-08

- Check the XML input limit before copying bytes. Budget snapshot capture,
  mutable-buffer comparisons and block validation. Reuse the snapshot across
  calls and store physical line offsets in a compact index.
- Stage SCAN results and XML_SETVAR updates until the final input binding and
  byte check. Preserve destinations and the scanner cursor on failure.

## 26.1108.023026 - 2026-11-08

- Charge rooted OPEN for retained bytes before loading and recheck the host file
  and handle binding. Truncating OPEN skips the old file contents.
- Charge rooted CLOSE and interactive writes for the complete outgoing file
  image. Stage interactive changes and replace the disk file before updating
  the buffer or cursor. Leave a failed CLOSE open for retry.

## 26.1108.021329 - 2026-11-08

- Charge typed FILE WRITE payload bytes before joining fields or replacing text
  EOL. Verify the destination and cursor before immediate publication.
- Register waiting serial and socket writes before assembly. Honor cancellation
  during byte accounting and reuse the assembled payload across TX polls.

## 26.1108.015707 - 2026-11-08

- Charge socket, serial and attributed pipe READ snapshots before copying or
  decoding. Recheck cancellation, source registration and byte extent before
  parsing so interrupted accounting leaves the input and destinations intact.
- Wait for complete binary fields before copying their exact requested prefix.
  Leave later bytes available for the next READ.

## 26.1108.014246 - 2026-11-08

- Preflight every binary FILE field before reading and fetch the planned
  finite payload in one batch.
- Charge finite FILE READ bytes before copying or decoding and verify the
  captured binding, byte storage and cursor. Honor cancellation before input.

## 26.1107.185504 - 2026-11-07

- Stage every queue READ replacement pair before publishing any destination.
  Reuse captured entry IDs and verify the original queue reference and values
  without re-encoding payloads during response preparation or publication.

## 26.1107.184316 - 2026-11-07

- Charge queue entry IDs, values and backing slots before copying or staging
  FIFO mutations. Recheck queue storage and array mappings before publication.
- Charge the full COPY_QUEUE output array before staging a nonempty page.
  Reject changed queue entries or destination mappings during preparation.

## 26.1107.182721 - 2026-11-07

- Charge queue READ and WRITE for descriptors, entry IDs and values before
  payload validation, including containing banks for flat rows or planes.
- Capture queue WRITE rows from checked views and reject a READ destination
  or queue storage that changes during budget preparation.

## 26.1107.180931 - 2026-11-07

- Charge PATH READ and WRITE capture before validating payloads, including
  containing-bank validation for selected rows and planes.
- Snapshot WRITE row and plane scalars directly from a checked view and
  enforce the combined field bound before preparing bank payloads.
- Keep SET_VAR snapshot budget callbacks synchronous inside cooperative programs.

## 26.1107.175325 - 2026-11-07

- Charge shifted PATH node references before source insertions and deletions.
  Recheck the receiver and selected node before deleting.
- Charge COPY_PATH before gathering selected nodes and verify source and
  destination storage for exact and converted range copies.

## 26.1107.172006 - 2026-11-07

- Charge detached KCL PATH edits for existing data and any new node before
  validating the payload. Reject changes to the binding or selected node
  made during preparation.
- Recheck the PATH receiver and insertion anchor before a source append or
  insert publishes a node, including after an explicit model conversion.

## 26.1107.170638 - 2026-11-07

- Charge PATH node seed capture before copying the seed and evaluating the
  status selector. Unseeded node edits charge before allocating fields.
- Charge the complete INTSCT_VL_PL input before staging geometry and verify
  that the destination and PATH node lists stayed in place.

## 26.1107.164938 - 2026-11-07

- Normalize chained and mixed MOVE ALONG array subscripts before separating
  PATH coordinates and node ranges. Keep original node IDs in motion timelines.
- Read only NODE_POS for direct PATH node destinations and via points while
  preserving array shape, node bounds and position validation.

## 26.1107.163341 - 2026-11-07

- Accept selected PATH array cells and PATH-valued routine results in MOVE
  ALONG, with whole paths, start nodes or inclusive ranges.
- Capture the selected PATH before evaluating range expressions, including
  compact combined array and node subscripts.

## 26.1107.161501 - 2026-11-07

- Capture only NODE_POS for MOVE ALONG and charge the PATH snapshot before
  evaluating range expressions.
- Accept direct Cartesian PATH nodes for MOVE NEAR and VIA, including nodes in
  PATH arrays and parenthesized operands.

## 26.1107.155541 - 2026-11-07

- Support compatible PATH layouts in GET_VAR and SET_VAR for scalar paths,
  whole banks, and selected rows or planes, including model-backed fields.
- Keep receiver and cache publication atomic across validation, budget and
  model failures.

## 26.1107.153941 - 2026-11-07

- Convert compatible PATH cells across whole arrays and selected rows or
  planes at source assignments, private arguments and function returns.
- Charge both snapshots and preflight every cell before calling the model.

## 26.1107.152647 - 2026-11-07

- Convert compatible scalar PATH layouts at assignment, private argument and
  function-return boundaries, including explicit model-backed pose fields.
- Bound and charge the source and target snapshots before conversion. Reuse
  the same staging logic as COPY_PATH.

## 26.1107.151150 - 2026-11-07

- Allow explicit model-backed joint and Cartesian conversions for seeded PATH
  node edits and COPY_PATH node/header batches. Validate the whole copy before
  invoking any robot adapter.

## 26.1107.145538 - 2026-11-07

- Let COPY_FILE and RENAME_FILE destination filenames reuse single-character
  captures from fixed-width source filename patterns.
- Check wildcard COPY_FILE names, per-file sizes and the full snapshot budget
  before reading any source payload.

## 26.1107.144050 - 2026-11-07

- Add opt-in active group reverse masks to GIN/GOUT projection and one-shot
  JSON input loading.
- Preflight virtual volume capacity for KCL APPEND and read each planned
  payload once before publishing the combined bytes.

## 26.1107.142407 - 2026-11-07

- Charge numerical inverse and reachability evaluations for configured DH
  models during source execution, including fallback seed searches.
- Charge exact pipe COPY, PRINT, COMPARE and KCL APPEND inputs before copying
  their payloads. Rooted sources for pipe COPY now use checked read plans.

## 26.1107.140840 - 2026-11-07

- Check DAQ stream sinks without reading them at start, and charge the retained
  prefix and new batch before automatic writes or final flushes.
- Charge RMCN_SEND before copying, validating or deleting its XML source.
- Defer ordinary in-memory FILE snapshots for PRINT, COMPARE and KCL APPEND
  until their input budgets pass.

## 26.1107.040930 - 2026-11-07

- Charge portable VR archive reads and writes against the execution budget.
- Include the PB manifest and each TP/VR member in mixed archive transfer
  charges. Interrupted source and KCL batches publish no staged changes.

## 26.1107.035429 - 2026-11-07

- Charge external case arguments before copying or matching snapshots.
- Charge portable TP reads before copying bytes and writes before publishing
  archives. Budget failures preserve staged TP batches and status outputs.

## 26.1107.033429 - 2026-11-07

- Charge standalone typed data and logical external callback results before
  decoding or copying them.
- Charge KCL dictionary and form inputs before reading. Portable TX text
  also counts against the budget after expansion and before parsing.

## 26.1107.031659 - 2026-11-07

- Charge RUNCF and its includes by source bytes before reading and verify
  rooted procedure inputs against their planned metadata.
- Charge structured external replies and their existing output targets
  against the execution step budget before decoding or publishing the batch.

## 26.1107.030357 - 2026-11-07

- Plan rooted COMPARE_FILE and KCL APPEND inputs before reading payloads.
  Check file identity and size while consuming the planned snapshots.
- Wake blocking motion waits for eligible timed conditions and account for
  the completed part of a shortened motion interval.

## 26.1107.024245 - 2026-11-07

- Park scheduled semaphore waits on grants, timeouts and timed condition
  deadlines. Pending pause and abort requests take priority over grant consumption.
- Charge rooted COPY_FILE and PRINT_FILE inputs before reading, and check that
  the source is still the same file with the expected size and metadata.

## 26.1107.022706 - 2026-11-07

- Charge the complete captured input size for binary FILE comparison and
  printing. Recheck the comparison report FILE before publishing it.
- Run eligible timed conditions during scheduled legacy and VT vision queue
  waits.

## 26.1107.020313 - 2026-11-07

- Charge resource-free aggregate GET_VAR and SET_VAR preparation by declared
  scalar leaves, including array rows, records and joints.
- Run eligible timed conditions during scheduled group lock, keyboard and
  scripted controller reset waits.

## 26.1107.014517 - 2026-11-07

- Run eligible timed conditions during KCL task-state waits, including through
  KCL_STATUS.
- Charge the full model conversion batch for GET_VAR and SET_VAR before any
  adapter calls.

## 26.1107.012830 - 2026-11-07

- Charge GET_VAR and SET_VAR for selected PATH and queue ARRAY snapshots,
  including row and plane transfers.
- Scan eligible timed conditions during scheduled scripted KCL delays and
  between cooperative serial, socket and pipe FILE polls.

## 26.1107.011058 - 2026-11-07

- Scan eligible timed conditions while a blocking PULSE waits in the offline
  scheduler.
- Charge whole PATH and QUEUE_TYPE GET_VAR/SET_VAR preparation against the step
  budget. Exhaustion preserves the receiver, transfer outputs and entry cache.

## 26.1107.005351 - 2026-11-07

- Refresh scheduled DELAY wake times when KCL enables or disables a timed
  condition on a parked task.
- Let SET_VAR write named CONFIG fields through checked scalar storage.
  Turn bounds, missing markers and output overlap checks apply.

## 26.1107.003555 - 2026-11-07

- Let scheduled source DELAY wake at positive condition scan deadlines inside
  the wait. Ordinary checkpoint ordering and task budgets apply.
- Let GET_VAR read named POSITION orientation and CONFIG fields as detached
  values with the ordinary missing-data and domain checks.

## 26.1107.001613 - 2026-11-07

- Resolve named PATH nodes and their fields in GET_VAR and SET_VAR using the
  ordinary typed transfer and overlap checks.
- Accept CLR_POS_REG without a group argument. Clear the caller's group, or
  group 1 when the caller has no configured group.

## 26.1106.235842 - 2026-11-06

- Keep scheduled NOWAIT pulses on their original clock after replacing a
  completed task's binding. Release the old bank after its scheduled pulses
  expire or are cancelled.
- Treat rooted hard links to open files as busy for exact file calls and
  batch move preparation.

## 26.1106.233654 - 2026-11-06

- Add an explicit conversion flag to seeded APPEND_NODE and INSERT_NODE.
  Compatible record fields convert to the destination NODEDATA schema before
  insertion.
- Charge XML_SETVAR for the complete target schema before staging or checking
  overlapping outputs. Budget exhaustion preserves the record and status.

## 26.1106.231719 - 2026-11-06

- Accept complete JOINTPOS inputs that fit all configured axes in Pythonic
  model conversions, range checks and current-state queries. Extra slots must
  contain zeros, so padded results can be reused as model inputs.
- Charge rooted MOVE_FILE for all planned payload bytes before the first rename.
  Reject changes to selected source metadata detected during preparation or read.

## 26.1106.225928 - 2026-11-06

- Let DH-backed JOINT2POS write smaller REAL arrays that fit all configured
  external axes, while preserving all three XYZWPREXT metadata fields.
- Let model-backed POS2JOINT and source conversions write any JOINTPOS width
  that fits the modeled axes. Pad additional slots with zeros.
- Charge ASCII COMPARE_FILE for both input byte counts before decoding, in
  addition to the per-record cost.

## 26.1106.223519 - 2026-11-06

- Apply dotted XML_SETVAR attributes to individual JOINTPOS axes inside record
  and ARRAY fields. Validate axis bounds and finite REAL values before updating
  the existing target.
- Charge the execution budget before publishing exact ordinary COPY_FILE
  destinations and complete KCL APPEND results.

## 26.1106.221243 - 2026-11-06

- Accept JOINTPOS targets in Pythonic CHECK_EPOS. Convert with the selected
  forward model and supplied frame and tool, then check the detached pose.
- Accept an explicit conversion flag in COPY_PATH for compatible node and
  header schemas. Stage the complete selected copy before publishing it.

## 26.1106.215414 - 2026-11-06

- Accept complete typed node values in Pythonic APPEND_NODE and INSERT_NODE.
  Capture the node before later argument effects and charge the copy before
  publishing it.
- Decode group-profile CONFIG text with the explicit fourth argument to
  CNV_STR_CONF. Omitted flags and turns receive neutral defaults.

## 26.1106.213713 - 2026-11-06

- Match XML tags by namespace URI with an explicit `{uri}local` registration.
  Return expanded names for matching tags and qualified attributes.
- Charge the complete MOVE_FILE batch before its first rename. Budget
  exhaustion preserves every source, destination and the status output.

## 26.1106.211645 - 2026-11-06

- Construct XYZWPREXT with Pythonic POS and three explicit trailing external
  axes. Capture CONFIG before evaluating the axis expressions.
- Query the concrete dimensions of a selected FILE row or plane with ARRAY_LEN
  through the existing checked descriptor view.

## 26.1106.205758 - 2026-11-06

- Read closed plain PIP files through COMPARE_FILE and PRINT_FILE. Comparison
  supports mixed ordinary file and PIP inputs with an ordinary report FILE.
- Charge COPY_PATH for the header and selected node data, and validate the
  detached copy before replacing the destination.

## 26.1106.204143 - 2026-11-06

- Query a selected one-based dimension with Pythonic ARRAY_LEN, including
  flat matrices, named nested arrays and concrete wildcard shapes.
- Extract EXT1 through EXT3 with Pythonic UNPOS in the same validated batch as
  the six Cartesian components and CONFIG.

## 26.1106.202434 - 2026-11-06

- Write JOINT2POS results directly into POSITION, XYZWPR or XYZWPREXT storage.
  Extended pose fields take the first three returned external-axis values.
- Accept a separate VECTOR origin in Pythonic FRAME with explicit CONFIG
  as the fifth argument.

## 26.1106.200528 - 2026-11-06

- Accept an explicit fourth CONFIG argument in Pythonic FRAME when the first
  point is a VECTOR. The first VECTOR supplies the origin.
- Charge VAR_INFO initialization scans to the execution budget before
  publishing metadata outputs.

## 26.1106.194737 - 2026-11-06

- Stage FIFO edits, backing slots and outputs for APPEND_QUEUE, INSERT_QUEUE,
  MODIFY_QUEUE, DELETE_QUEUE and GET_QUEUE before publishing any change.
- Charge program metadata scans and LOAD_STATUS global inspection to the
  execution budget, including entries visited after finding initialized data.
- Require positive finite numeric DH position and orientation tolerances.

## 26.1106.192915 - 2026-11-06

- At a numerical half-turn, try the opposite IK rotation direction if the first
  cannot improve within the joint limits.
- Stage COPY_QUEUE backing and output writes before binding or publishing.
  Charge preparation to the step budget and preserve outputs on exceptions.
- Validate the scheduler's paused-start flag before launching the task.

## 26.1106.191116 - 2026-11-06

- Preserve the signed rotation direction near a half-turn in numerical DH
  inverse kinematics.
- Charge COPY_PATH for each selected node and clone only the requested range.
  Budget exhaustion preserves the destination and status.
- Clear scheduler deadlines and notify KCL waiters when a scheduled Program
  is stopped directly.

## 26.1106.185134 - 2026-11-06

- Bound KCL variable, system, program and task catalog scans and charge inspected
  entries to the execution budget before output. Catalog-backed SET DEFAULT
  keeps its previous selection if the scan exceeds the limit.
- Stream rooted wildcard directory scans so an oversized directory cannot be
  fully enumerated before the scan limit is checked.
- Reject duplicate string and position register addresses and duplicate position
  group IDs in offline contexts.

## 26.1106.182847 - 2026-11-06

- Keep the cooperative scheduler active for eligible NOWAIT motion deadlines
  when the owner is parked waiting for another task.
- Bound flat MOVE_FILE source and destination scans, including nonmatching
  entries, before publishing any move.
- Require exact INTEGER active frame and tool selections in DH model contexts.

## 26.1106.180113 - 2026-11-06

- Seed model-backed IN_RANGE and CHECK_EPOS with compatible current joints when
  supplied. Keep target external axes fixed in each search attempt.
- Reject duplicate logical port counts, initial values and comments after
  normalization.
- Count each configured pipe scanned by FILE_LIST against the execution budget,
  including nonmatching names.

## 26.1106.174426 - 2026-11-06

- Accept single-character `?` wildcards in Pythonic `PROG_LIST` name patterns
  and `VAR_LIST` program and variable patterns.
- Bound catalog scans and charge inspected entries and prepared output slots
  to the execution step budget. Preserve listing outputs if either limit fails.

## 26.1106.172823 - 2026-11-06

- Let offline output sampling derive mapped even Boolean outputs from their
  active complementary odd source.
- Bound flat FILE_LIST scans and charge visited entries to the execution step
  budget before publishing a page.

## 26.1106.170832 - 2026-11-06

- Let UNINIT query the initialization flag of a QUEUE_TYPE variable or
  selected queue cell, including borrowed queues.
- Apply active Boolean reverse masks on request when sampling mapped
  inputs or outputs. Context JSON can opt in for one-shot input samples.

## 26.1106.164647 - 2026-11-06

- Capture descending MOVE ALONG ranges and validate supplied arrivals in
  travel order for blocking and NOWAIT requests.
- Reject serial and pipe READs that would block inside a condition handler.
  Ready input remains available to handler routines.

## 26.1106.154934 - 2026-11-06

- Translate direct EXT1 through EXT3 reads and assignments on numbered and
  active frame/tool rows configured as XYZWPREXT.
- Fail a waiting serial or socket READ when retained input fills the receive
  capacity and even finalization cannot complete the request.

## 26.1106.153241 - 2026-11-06

- Reject duplicate JSON keys and nonfinite numbers when loading an execution
  context. Both Pythonic CLIs report invalid contexts before execution.
- Validate project run limits and scheduler ownership before starting the
  selected entry task.
- Keep finite-difference IK probes inside the supplied joint limits.

## 26.1106.151804 - 2026-11-06

- Sample active mapped outputs as detached digital and analog point values.
  Expand group words into bits and reject conflicting overlaps.
- Reject duplicate numeric IDs in supplied robot group, frame and tool tables.
- Guard scheduler entry during task execution and service polling.

## 26.1106.150342 - 2026-11-06

- Accept linked task completion on the last allowed scheduler cycle.
- Reject waiting serial and socket reads when their fixed fields and required
  record separators exceed receive capacity. Finalized input can still complete
  a last unterminated record.
- Accept DH solutions found on the last allowed iteration and use supplied
  fallback seeds in model-backed reachability checks.

## 26.1106.144648 - 2026-11-06

- Project supplied physical input samples through active digital, group and
  analog mappings. Apply each sample as one batch and save its logical values.
- Reject waiting pipe reads whose fixed fields and record boundaries already
  exceed the buffer capacity.
- Set the execution step limit from generated and linked project CLIs with
  `--max-steps`.

## 26.1106.142514 - 2026-11-06

- Support grouped STOP and RESUME for owned offline motion. Retain supplied
  progress and queued work across a stop, and let CNCL_STP_MTN discard them.
- Accept controller-style FILE paths in RMCN_SEND and QUEUE_ATTACH. Normalize
  names before checking for duplicates and XML self-attachments.

## 26.1106.134322 - 2026-11-06

- Let VAR_INFO describe selected ARRAY rows and planes, including FILE and
  PATH banks.
- Add metadata inspection for explicitly supplied robot frame and tool paths.
- Allow an explicit default result or output batch for unmatched external
  cases. Bound the read of external-value JSON before decoding.

## 26.1106.132341 - 2026-11-06

- Add explicit `--filesystem-device` mappings to generated and linked CLIs.
- Preserve cached bytes after a failed rooted OPEN and restore bytes, cursor
  and status after a failed interactive WRITE. Bound disk reads for OPEN and
  exact COPY_FILE.
- Keep NOWAIT pulses tied to their owning run so a later failed run cannot
  cancel an earlier completed run's deadline.

## 26.1106.121505 - 2026-11-06

- Release keyboard suspension tokens owned by a stopped, aborted or failed
  task run. Keep other tokens and resume eligible readers.
- Reject junction components in exact rooted FILE operations and skip linked
  subtrees in flat listings.
- Accept optional ordered fallback seeds for offline DH inverse kinematics
  when the primary seed fails.

## 26.1106.023853 - 2026-11-06

- Accept controller-style separators in exact rooted and virtual FILE paths.
  Use the resolved key for access and busy checks.
- Map external position slots to explicit one-based DH rows for forward,
  inverse and reachability calculations.
- Add opt-in dynamic display watch cleanup on task stop, abort or failure.

## 26.1106.021106 - 2026-11-06

- Offer opt-in UTC modification times for closed rooted files in FILE_LIST
  format 4 through the Python API, generated CLI and linked project CLI.
- Accept controller-style separators in ordinary wildcard file batches and
  directory-component listings while preserving flat in-memory key matching.
- Release table sessions created by interrupted task runs and preserve
  sessions from other tasks and normally completed runs.

## 26.1106.015246 - 2026-11-06

- Add table function-key enums, Boolean function keys and submenu selection.
  Preserve numeric entry and enforce existing writable-cell and range checks.
- Accept explicit system value paths with or without a separator dot in
  formatted dictionary reads and writes, forms, and table backing arrays.
- Include the live condition breakpoint flag in SHOW CONDITION with debugging enabled.

## 26.1106.012656 - 2026-11-06

- Add dictionary `.kl` directives, checked named-element CONST fragments and
  atomic publication with the portable dictionary or form package.
- Accept named and bare implicit dictionary elements, positioned table headers,
  function-key labels and help in both table execution forms.
- Accept explicitly supplied `[*SYSTEM*]` variable paths in headless forms
  with the existing type, writable storage and overlap checks.

## 26.1106.010332 - 2026-11-06

- Add KCL SKIP and SHOW CHECKPOINT for a retained pre-statement debugger pause,
  including linked routines. Publish eligible lines in the translation report.
- Add KCL COMPRESS FORM and LOAD FORM for portable TX and VR pairs. Validate
  the full output batch and verify the TX hash and form identities before load.

## 26.1106.004307 - 2026-11-06

- Add KCL SAVE ALL and LOAD ALL for portable mixed TP/VR batches and guarded
  CLEAR ALL YES for logical TP records and detached variable namespaces.
- Route blocking KCL RESET through scripted ControllerServices, including
  activation-owned waits, cancellation and RUNCF execution.
- Load bounded ASCII UTX, TX and FTX dictionaries from offline FILE backends.
  COMPRESS DICT writes validated portable TX streams to new files.

## 26.1106.000654 - 2026-11-06

- Extend detached KCL SET VAR to checked named values and positional literals.
  Add RECORD for current pose and joint data from the selected robot group.
- Add KCL HOLD and UNHOLD over registered tasks and their owned logical motion
  groups. Reuse full-batch validation and existing pause request masks.
- Add SHOW SYSTEM, SHOW MEMORY and SHOW BUILTINS for explicit system bindings,
  CREATE_VAR reservations and registered service calls.

## 26.1105.233428 - 2026-11-05

- Add opt-in KCL source breakpoints with pause, JSON display, and trace
  actions. Persist numbered definitions and validate lines against compiler
  checkpoint metadata.
- Add one-shot breaks before live root condition actions and step mode for
  a selected cooperative task, including linked source frames.

## 26.1105.230208 - 2026-11-05

- Add checked KCL SET LOCAL VAR for owned scalar roots in paused routines.
  Use compiler FOR metadata and retained alias and timer checks.
- Add SHOW TYPES with optional declared record fields and SHOW data-type
  filters over ordinary variable roots.

## 26.1105.223042 - 2026-11-05

- Add opt-in blocking KCL RUNCF with bounded ASCII input, preflighted
  relative includes, task waits and optional success-only listing files.
- Add SET VERIFY and preserve the first nonzero child status. Hold the
  channel busy through the procedure and release private waits on stop.
- Use atomic no-overwrite publication for new rooted listing files.

## 26.1105.215618 - 2026-11-05

- Add saved KCL program and robot-group defaults with checked selectors.
  Use the program default for omitted task and variable names, and the group
  default for KCL current pose inspection.
- Add SHOW PROGRAM, SHOW HISTORY, SHOW LOCAL VAR and SHOW LOCAL VARS over
  offline registries and retained source frames, including linked routines.

## 26.1105.213022 - 2026-11-05

- Add named KCL WAIT DONE and WAIT PAUSE over captured cooperative task
  runs. Support scheduler waiting and no-wait acceptance without repeated
  virtual-time polling.
- Add ASCII TYPE and rooted CHDIR, MKDIR and RMDIR. Scope unqualified KCL
  file operands to a saved relative directory and protect open or nonempty
  directories.

## 26.1105.210506 - 2026-11-05

- Add KCL SHOW VAR and SHOW VARS for ordinary variable metadata, typed values,
  complete array and PATH selectors, and signed integer radix formatting.
- Add virtual SHOW DEVICE, offline SET LANGUAGE, and SHOW LANG, SHOW LANGS
  and SHOW DICTS. Preserve the pendant's role as the effective language source.
- Add KCL SHOW CURPOS over the existing robot context and group selection,
  including modeled external-axis values.

## 26.1105.200311 - 2026-11-05

- Add opt-in KCL SET PORT, SIMULATE and UNSIMULATE over the existing logical
  port bank, and SET CLOCK and SHOW CLOCK over the supplied calendar.
- Extend registered KCL task commands with priority, trace length and trace
  switches, plus JSON-line trace inspection.
- Add KCL enable, disable and inspection of live root-task global condition
  handlers. Include a CLI example that fires a handler through simulated input.

## 26.1105.194615 - 2026-11-05

- Add opt-in KCL SAVE TP, LOAD TP and CLEAR PROGRAM over portable logical
  TP archives, preserving archive identity and existing write guards.
- Route KCL TRANSLATE with optional LIST through the stored-source service
  and keep its Python artifact publication and status rules.
- Add deterministic JSON-line SHOW PROGRAMS, SHOW TASKS and SHOW TASK output.
  Include a CLI example that saves, clears, restores and lists a logical program.

## 26.1105.192643 - 2026-11-05

- Add opt-in KCL MOUNT, DISMOUNT, FORMAT and PURGE over explicit virtual volumes.
  Retain the source device busy, capacity and reclamation rules.
- Add opt-in LOAD DICT and CLEAR DICT over decoded text catalogs, with default
  and explicit language selection and all-language clearing.
- Extend KCL PRINT to closed unformatted ASCII pipes and add a CLI example
  covering volume, dictionary and pipe state.

## 26.1105.191108 - 2026-11-05

- Add opt-in KCL SET VAR, DELETE VAR and CLEAR VARS with detached storage,
  typed literal, alias and FILE lifetime checks.
- Add portable SAVE VARS and LOAD VARS over the existing VR archive services.
  Check the decoded namespace and all destination references before restoring.
- Keep surviving variable lookup IDs distinct after removal. Add a generated
  CLI example that saves, removes and reloads a typed variable.

## 26.1105.185436 - 2026-11-05

- Add opt-in KCL variable creation, root and namespace renaming, and detached
  PATH append, insert and delete commands.
- Reuse dynamic type, allocation and namespace policies. Guard node edits
  against compiled, borrowed and overlapping bindings.
- Recheck rename bindings after its checkpoint before committing new names.
  Add a CLI example that can replay the same PATH result from saved context.

## 26.1105.161331 - 2026-11-05

- Add opt-in KCL COPY, RENAME, MOVE, DELETE, APPEND, PRINT and DIRECTORY over
  explicit offline backends. Reuse the existing FILE batch and ownership checks.
- Append complete closed byte snapshots with virtual quota, rooted publication
  and plain pipe capacity checks.
- Keep scripted reply precedence and report file completion separately from
  KCL_NO_WAIT acceptance. Add a linked file and pipe replay example.

## 26.1105.155238 - 2026-11-05

- Add opt-in KCL RUN, CONTINUE, PAUSE and ABORT for explicitly registered offline
  tasks. Fresh KCL launches are independent of the caller.
- Coalesce aliases and paused RUN_TASK descendants in CONTINUE ALL. Support
  named and broadcast FORCE for pause and abort.
- Keep exact scripted replies and busy-channel ordering. Add a linked CLI
  example and saved-context coverage.

## 26.1105.152956 - 2026-11-05

- Add opt-in RUN_TASK pendant launch and atomic transfer of idle logical group
  grants. Validate the child's automatic startup requirements before handoff.
- Report the live launch setting through TSK_TPMOTION and retain the current
  ownership when continuing a paused child.
- Add a linked handoff example and persist the explicit pendant-enable policy
  in offline context JSON.

## 26.1105.150241 - 2026-11-05

- Continue paused RUN_TASK descendants with their parent in both task drivers.
  Match live launch runs, follow paused paths and deduplicate aliases.
- Preserve each continuation and its owned resources. POWERUP recovery sends
  the recovery notification to the selected root and CONTINUE to its children.
- Document synchronous ordering and add a linked CLI example for parent
  continuation through CONT_TASK.

## 26.1105.144141 - 2026-11-05

- Track live RUN_TASK parent and child executions for GET_TSK_INFO. Preserve
  relationships across pause, continuation, alias lookup and rename.
- Expose TSK_LOCKGRP and TSK_MCTL as checked logical ownership masks. A mask
  equal to the reserved MAXINT value returns unavailable status.
- Retain supplied metadata when no live value is available under the documented
  policy. Add linked lineage and ownership examples with saved-state replay.

## 26.1105.141837 - 2026-11-05

- Use explicit shared motion and group banks for the PAUSE_TASK and ABORT_TASK
  motion flags. Apply HOLD or CANCEL only to eligible live targets' owned groups.
- Validate all target scopes and history capacity before publishing a named
  request or broadcast. Reuse the existing logical control transitions.
- Retain holds through continuation until UNHOLD. Keep motion effects committed
  if a later handler clears the task request.
- Add authored queue, ownership, broadcast, and saved-state replay coverage.

## 26.1105.135242 - 2026-11-05

- Apply the documented PAUSE_TASK and ABORT_TASK force switches to named
  targets. A forced named request bypasses the corresponding command mask.
- Add case-insensitive *ALL* broadcasts to eligible live registered tasks.
  Broadcasts honor command masks and queue each execution once.
- Drive each Program once per scheduler round even when several bindings name
  it. Keep wait and error records with the first binding, including on rename
  and stop through an alias. Check ownership before driving or stopping a task.
- Add authored pause, abort, force and alias regressions and two replay projects.

## 26.1105.133215 - 2026-11-05

- Continue paused KAREL tasks through RUN_TASK in both task drivers and accept
  nonnegative line hints for fresh main entry.
- Preserve routine frames, pending delays and owned groups through continuation.
  Require the owning scheduler to resume a live scheduled task.
- Restore the prior pause request if a standalone start is rejected before
  entry. Add linked continuation and pause-on-entry replay examples.

## 26.1105.130929 - 2026-11-05

- Add independent GroupLocks limits for waiting on logical acquisition and
  release. A positive limit applies the complete manual mask atomically.
- Preserve captured status references, validate original unlock grants and
  unwind pending requests on terminal execution.
- Exercise acquisition after another task releases a group and release after a
  linked routine's handler clears a stopped label.

## 26.1105.124610 - 2026-11-05

- Add independent Messaging RX and TX wait options, explicit input completion,
  and atomic typed FILE operations across text, binary and aggregate fields.
- Share complete READ probing across socket, serial and plain-pipe transports.
- Support CANCEL FILE, pause/resume and terminal cleanup for pending socket I/O.
  Connection loss invalidates pending operations, including after reconnection.
- Verify linked and bound FILE operations with authored CLI replay examples.

## 26.1104.192803 - 2026-11-04

- Add exact-BOOLEAN SerialStreams wait_output for cooperative writes that wait
  for host-drained TX space, preserving default immediate capacity checks.
- Generate cooperative scalar, aggregate, binary and bound-default WRITE paths
  with one-time rendering, complete-payload publication and explicit wait drivers.
- Extend CANCEL FILE to exact pending serial writes with status 6, preserving
  prior TX and source continuation, pause/resume and owned terminal cleanup.
- Guard pending handle/root/registration/buffer identities and overlapping I/O;
  add authored tests, four examples and two linked cancellation/replay projects.

## 26.1104.184423 - 2026-11-04

- Support extensionless and leading-dot files in COPY_FILE/RENAME_FILE batches,
  including stem-only destination templates and independent optional extensions.
- Preserve standalone-star filenames, treat a lone leading dot as part of the
  stem, and omit the separator when a substituted extension becomes empty.
- Use the same checked expansion across ordinary, virtual-volume and plain-PIP
  routes; retain complete-batch collisions, aliases, busy checks and quotas.
- Add authored regressions, four examples and two linked replay projects;
  keep portable path rules, adjacent-star restrictions and native boundaries.

## 26.1104.181600 - 2026-11-04

- Support repeated, nonadjacent destination stars in COPY_FILE and RENAME_FILE
  directory components, filename stems and extensions, reusing each full source part.
- Consume one source directory level per component containing stars, preserving
  globstar suffix reservation, source case and independent filename substitutions.
- Retain complete path/depth, collision, busy, quota and publication checks across
  ordinary, virtual-volume and configured plain-PIP copy/rename routes.
- Add authored regressions, four CLI examples and two linked replay projects;
  retain adjacent-star, question/bracket and ambiguous stem-only restrictions.

## 26.1104.174903 - 2026-11-04

- Add an exact-BOOLEAN cross_group_settings opt-in for detached WITH values on
  other configured groups owned by the calling task, across all seven MOVE forms.
- Allow each of 21 settings once per group, up to 651 rows; preserve ordered
  capture, duplicate-pair checks, value domains and validation before publication.
- Keep only the MOVE group active or queued; other groups remain metadata and do
  not acquire execution, holds or synchronized timing from these settings.
- Persist the enabled flag and checked terminal history, with default behavior
  unchanged; add authored regressions, four CLI examples and two linked projects.

## 26.1104.171454 - 2026-11-04

- Let blocking MOVE statements with local WHEN/UNTIL and supplied temporal clauses
  join enabled FIFOs on all seven forms and VIA, retaining their synchronous flag.
- Target the next supplied breakpoint when waiting on a blocking handler head,
  preserving NOWAIT checkpoint observation and late-clock crossed-event handling.
- Keep defining callers and borrowed/private/USING references live through waits,
  retain pause/stop/abort, cancellation, grant checks and active-counter protections.
- Preserve idle/default execution and terminal-only persistence; add authored
  regressions, four single-file examples and two linked replay projects.

## 26.1104.163903 - 2026-11-04

- Enable queued NOWAIT WHEN/UNTIL and supplied temporal handlers on all seven MOVE
  forms and VIA, observed only after promotion at owning task checkpoints.
- Let callback-free blocking barriers wait behind handler jobs; preserve entry
  scans and drain zero-duration successors without artificial host sleeps.
- Validate active and queued task/frame/grant/clock identities before and after
  clock samples; expire queued frame captures without discarding a live predecessor.
- Retain one-shot/source order, callback-time exclusion, batch cancellation,
  whole-root counter proofs and terminal-only persistence; add authored CLI fixtures.

## 26.1104.160616 - 2026-11-04

- Let newly generated callback-free blocking MOVE statements join enabled
  motion FIFOs and wait for their own supplied terminal result across all seven forms.
- Keep response/operand/settings admission checks, shared capacity, ownership
  grants, fractional head deadlines and independent groups; preserve idle defaults.
- Honor handler cancellation, hold/pause, stop/abort and linked routine/timer
  lifetimes during waits; fail on lost scopes, failed results and clock/grant errors.
- Add regression coverage, four single-file examples and two linked projects
  with complete expected motion history, globals and saved-state replay guards.

## 26.1104.152749 - 2026-11-04

- Add explicit MotionRequests queue_limit for bounded callback-free NOWAIT FIFOs
  across all seven MOVE forms and VIA, preserving disabled defaults and old JSON.
- Capture operands/settings and consume validated replies at admission; advance
  each group from supplied delays with fractional progress and poll overshoot.
- Retain holds, pause/resume, scheduler deadlines, root-task/ownership identity,
  whole-group cancellation, terminal cleanup and active-state save guards.
- Keep local-callback batches and synchronous queueing outside the supported
  boundary; add regressions, four CLI examples and two linked replay projects.

## 26.1104.143945 - 2026-11-04

- Add full source-relative directory substitutions with one star per destination
  component, literal prefix/suffix tags and one optional globstar for remaining levels.
- Require complete relative depth, preserve filename template rules and anchor
  recursive preflight before the first destination directory substitution.
- Retain source/target rescans, collisions, aliases, busy/overwrite checks,
  virtual accounting and rooted per-file publication/error behavior.
- Add memory/device/directory regressions, four runnable examples and two linked
  projects with complete expected file/accounting snapshots and saved replay guards.

## 26.1104.140601 - 2026-11-04

- Extend stored-source TRANSLATE with explicit FILE include bindings and canonical
  saved ARRAY schema metadata, retaining lazy compiler availability and old configs.
- Snapshot bounded primary/include inputs, retain actual dependency paths/hashes,
  protect input aliases and recheck bytes/resolutions before every product write.
- Preserve listing-first/Python-last publication, source diagnostics, ordinary
  callback effects, abort/budget boundaries and explicit child execution.
- Extend runtime-only packaging inventories and add memory/device/directory,
  schema, replay and dependency-publication regressions with six authored fixtures.

## 26.1104.132555 - 2026-11-04

- Specialize direct global wildcard ARRAYs from explicitly supplied saved JSON
  root schemas through the API and converter/project CLI `--array-context` option.
- Route program-qualified metadata and imported-variable owner/reexport chains;
  reject conflicting dimensions, nominal layouts and unresolved source interfaces.
- Preserve existing rank, fixed-dimension and allocation bounds while keeping
  schema selection separate from payload/service restoration and source execution.
- Protect schema files from output aliases; add schema, CLI, collection/joint and
  linked replay regressions plus four authored examples and two linked projects.

## 26.1104.125804 - 2026-11-04

- Extend external-values JSON to logical PATH/QUEUE_TYPE results, exact argument
  cases and atomic scalar/collection-bank output batches.
- Preserve root/header/cell identities, detach replaced nodes and queue buffers,
  and reject malformed old/new state, protected headers and overlapping writes.
- Count complete data and logical descriptor/content budgets before decoding or
  copying; retain existing explicit callback, linked and execution lifetime rules.
- Add logical response regressions, four CLI examples and two linked projects
  with independent expected snapshots and saved-context replay.

## 26.1104.110331 - 2026-11-04

- Add explicit typed argument outputs to fixed/case JSON responses and direct
  Python callback replies through the existing external-values protocol.
- Stage the declared result, every exact data output and complete destination
  overlap checks before publication; preserve field, ARRAY/prefix and joint aliases.
- Retain source borrowed/private argument rules, partial data, ordinary callback
  effects, linked/handler execution and pause/stop/abort frame lifetimes.
- Bound outputs/arguments and combined result/output storage; reject protected
  references, implicit casts, malformed data, resource replies and overlapping writes.
- Add 125 regressions, four CLI examples and two linked projects with independent
  complete expected snapshots and explicit response files for saved-context replay.

## 26.1104.102405 - 2026-11-04

- Accept exact typed JSON callback data for scalars, records, arrays and pose/joint
  results, retaining ordinary raw callback and supplied-source interfaces.
- Add explicit fixed data, no-op procedures and exact argument/result case tables
  through --external-values in generated and project CLIs.
- Validate canonical shapes, missing markers, names and shared storage budgets;
  preserve independent data, source capture, frame cleanup and failed receivers.
- Compose disjoint legacy collection bindings after complete input validation,
  protect input/output aliases and omit adapters from saved context/VR/DRAM.
- Add 147 regressions, four CLI examples and two linked projects with independent
  complete expected data and binding fixtures for saved-context replay.

## 26.1104.093249 - 2026-11-04

- Extend explicit GET_VAR/SET_VAR to supplied frame/tool tables and active IDs
  through bounded literal paths, preserving existing explicit binding precedence.
- Retain Cartesian representations/external axes on whole-row transfers; stage
  location, CONFIG and extended-axis edits through checked atomic publication.
- Preserve private source values and reject system BYNAME/output aliases, invalid
  geometry, overlapping host metadata and inferred joint/model conversions.
- Add 106 regressions, four CLI examples and two linked projects with independent
  complete state/table fixtures and saved-context replay.

## 26.1104.085319 - 2026-11-04

- Borrow incomplete FILE ARRAY rows/planes directly in typed user routines using
  existing validated original-cell resource views, without descriptor allocation.
- Cover globals, locals, wildcard formals, named components, nested forwarding,
  supplied linked sources and explicit callbacks with one-time source selection.
- Retain text/binary I/O, cursor/attributes, pending-read cancellation and pause/stop
  lifetimes. Reject malformed banks, resource copies and interface mismatches.
- Preserve ordinary data/PATH/QUEUE prefix private values and BYNAME borrowing.
- Add source capture/origin reports, 76 regressions, four CLI examples and two
  linked projects with independent descriptor, variable and service snapshots.

## 26.1104.081722 - 2026-11-04

- Add eleven unshadowed predefined FILE names through explicit context/JSON
  endpoint bindings, with lazy ordinary handles and existing checked attributes.
- Route omitted READ/WRITE once through TPDISPLAY or CRTDEVICE INPUT/OUTPUT;
  preserve callbacks for unbound defaults and normal declaration/USING priority.
- Support bare CANCEL FILE for bound default input, including typed reads and
  READ_KB editors with existing pause/stop/abort and status-6 rules.
- Retain exact cached/registered ownership, reject retargeting and pending cleanup,
  and save binding intent only after handles close; loading opens nothing.
- Add 100 regressions, four CLI examples and two linked projects with authored
  variable/service snapshots, text/binary transport and context replay.

## 26.1104.075842 - 2026-11-04

- Resolve acyclic forward CONST chains across module and routine sections with an
  iterative dependency walk, source-located unknown names and bounded cycle paths.
- Resolve routine constants before local VAR schemas, including earlier ARRAY
  dimensions, STRING capacities and group annotations; interfaces remain module-only.
- Preserve checked scalar operators, immutable values, lexical namespaces and
  internal legacy ordering. Reject calls, runtime reads and unused invalid graphs.
- Report source-order values, scoped dependency origins and actual resolution order.
- Add 90 regressions, four standalone examples and two linked projects with typed
  expected data and generated CLI/context replay.

## 26.1104.072519 - 2026-11-04

- Resolve acyclic forward TYPE references across aliases, ARRAY elements,
  STRUCTURE fields, PATH layouts and routine interfaces before allocation.
- Use an iterative dependency walk for long chains, preserve nominal identities
  and source-order metadata, and report actual dependency order and reference origins.
- Reject unknown names and explicit cycle paths. Memoize resolved schema costs
  within 32767 scalar leaves and 64 levels before Python literal generation.
- Retain exact external ownership/schema checks, resource/interface boundaries,
  data-copy behavior and internal legacy declaration ordering.
- Add 79 regressions, four standalone examples and two linked projects with
  independent typed data expectations and generated CLI/context replay.

## 26.1104.064339 - 2026-11-04

- Add one whole-directory ** destination placeholder to COPY_FILE and RENAME_FILE,
  preserving actual paths relative to the selected source's literal scan root.
- Keep literal destination flattening and basename templates; exact extensionless
  renames retain their literal target behavior, including plain PIP exports.
- Preflight the complete expanded destination tree for rooted parents, bounded
  names, collisions, busy handles, source overlap, source/target changes and quotas.
- Preserve byte identities on rename and virtual-device garbage accounting;
  retain per-file host publication and explicit late-failure boundaries.
- Add 104 regressions, four standalone examples and two linked projects with
  independent typed-data/file/accounting snapshots and CLI saved-state replay.

## 26.1104.062349 - 2026-11-04

- Add NOWAIT local WHEN/UNTIL/THEN clauses to all seven MOVE forms and VIA.
  Scan at admission and owner checkpoints; observe crossed supplied AT NODE/TIME
  events in source order without inferring native arrival execution.
- Retain exact live defining frames and USING/formal captures, with cancellation
  before defining routine/invocation exit. Keep callback-free launch lifetimes.
- Preserve one-shot actions, holds, pause/resume, counter effects and logical
  grants; revalidate after clock callbacks and protect replacement scopes.
- Validate terminal callback metadata without restoring closures or active jobs.
- Add 90 regressions, four examples and two linked projects, including independent
  typed data/history expectations and generated CLI/context replay.

## 26.1104.054813 - 2026-11-04

- Add DISCONNECT TIMER through exact helper references to an existing connection
  owned by the same task, including active caller frames and linked states.
- Validate owner/record/storage/member identities and live frame bindings before
  releasing the original claim; preserve unrelated, foreign and uncertain slots.
- Keep connection clocks, defining-frame cleanup, formal lifetimes, private actuals
  and existing counter-effect guards. Control adds no clock sample or data update.
- Add 70 regressions, four examples and two linked projects with independent
  typed snapshots and exact generated-CLI/context replay.

## 26.1104.050939 - 2026-11-04

- Add delayed/scheduled NOWAIT jobs for all seven MOVE forms, retaining one
  pending request per owned group while source and linked routines continue.
- Poll captured task clocks at checkpoints, standalone DELAY return and scheduler
  boundaries; preserve fractional time, pause/hold freezing and explicit deadlines.
- Integrate cancellation, terminal cleanup, task renaming, ownership-grant checks,
  scheduler failure routing and checked terminal history without local callbacks.
- Add 73 regressions, four authored examples and two linked projects with typed
  saved variables, explicit motion histories and exact CLI context replay.

## 26.1104.043724 - 2026-11-04

- Add checked scalar PATH/QUEUE_TYPE and collection-bank results from explicit
  callbacks, accepting exact runtime storage or canonical typed JSON.
- Detach bounded results before receiver selection, retaining partial data and
  queue IDs/order/counters while dropping buffer links and callback ownership.
- Add generated-program and project --external-collections CLI bindings for fixed
  logical results, with strict JSON, bounded names/count/size and input protection.
- Preserve compiled linked types, private lifetimes, source-effect and generic
  resource guards. Add 101 regressions, four examples and two linked projects
  with authored typed variables and exact context replay.

## 26.1104.035458 - 2026-11-04

- Add scalar QUEUE_TYPE and whole-bank/row/plane READ/WRITE as initialized
  INTEGER entry streams, including created storage and compiled linked routines.
- Stage complete input cohorts, validate IDs/order and buffer mappings, reject
  overlaps/stale captures, and retain entry-list identity across publication.
- Detach prior buffer links on input without changing ARRAY cells; subsequent
  queue operations rebind explicitly. Retain atomic POSITION/input validation,
  text/binary byte order, cancellation, pause/resume and stop behavior.
- Add 87 regressions, four examples and two linked projects with independent
  expected values, file bytes, typed variables and exact saved-context replay.

## 26.1104.030946 - 2026-11-04

- Add INTEGER/BYTE/SHORT FOR counters in owned PATH headers/nodes and PATH banks,
  including USING aliases, fresh local storage and compiled linked routines.
- Preflight exact bounded roots and selected scalar ownership before bound
  effects; retain captured references, narrow domains and scalar cleanup.
- Extend complete-root proof to retained writable references and unknown retained
  BYNAME aliases; imported/formal/nonlocal and descriptor roots stay guarded.
- Fix PATH node USING captures to retain node objects across deletion, replacement,
  pause and retained handlers. Add 101 regressions, four examples and two projects.

## 26.1104.023812 - 2026-11-04

- Add PATH-header USING selectors for named/grouped/indexed storage and private
  computed PATH results, including compiled linked results and created storage.
- Capture exact existing headers once, preserving lexical priority, source-root
  effects, retained handlers, pause/resume and independent computed values.
- Apply private integral counter/escape proofs and connected-timer ownership to
  private headers; retain named resource-root and POSITION/CONFIG protections.
- Add 78 regressions, four standalone examples and two linked projects with
  authored snapshots and complete typed saved-variable expectations.

## 26.1104.021339 - 2026-11-04

- Add whole PATH ARRAY and selected row/plane READ/WRITE, including named,
  created, borrowed and compiled linked storage plus computed output values.
- Preflight matching owned banks and existing node/header data before I/O;
  preserve original input cells across later selectors, formats and node changes.
- Reuse uniform scalar formats, text/binary byte ordering, complete POSITION
  cohorts, cooperative cancellation and pause/stop cleanup with existing bounds.
- Add 70 regressions, four examples and two linked projects with authored state,
  file bytes and typed saved-variable fixtures; retain FILE/queue bank guards.

## 26.1104.015211 - 2026-11-04

- Add scalar QUEUE_TYPE source assignments and private arguments; add PATH and
  queue internal/compiled linked function results with exact logical schemas.
- Bound source snapshots before destination selectors/later arguments; preserve
  receiver roots/PATH headers, detach old nodes and copied queue buffer links.
- Retain partial PATH data, queue sequence/order, borrowed bare/BYNAME arguments
  and private lifetimes through handlers, pause/resume and stop/failure cleanup.
- Add 81 authored regressions, four examples and two linked projects with typed
  saved-variable expectations and exact context replay; keep generic guards.

## 26.1104.012044 - 2026-11-04

- Add logical PATH/QUEUE_TYPE ARRAY source assignments, private arguments,
  function results and independent row/plane values over owned offline data.
- Preserve destination containers/cells/headers, detach copied PATH nodes and
  reset receiver queue buffers under exact schemas and bounded preflight.
- Retain bare/BYNAME borrowing, pause/handler lifetime, declared source checks,
  FILE and generic codec guards; compiled linked results use explicit validation.
- Add 88 regressions, four examples and two linked projects with authored
  snapshots, complete typed saved-variable fixtures and exact JSON replay.

## 26.1104.003347 - 2026-11-04

- Add checked Pythonic finite REAL truncation toward zero into INTEGER/BYTE/SHORT
  at scalar source, private routine, ARRAY/record and GET_VAR/SET_VAR boundaries.
- Preserve receiver ranges, MAXINT exclusion, SHORT missing state, private alias
  ownership, complete aggregate publication and variable cache/status atomicity.
- Retain exact generic helpers, BYNAME, linked declarations, callback results,
  typed service/address inputs, FOR controls and input parsing.
- Add 110 regressions, four standalone examples and two linked projects with
  independent expected snapshots and typed saved-variable fixtures.

## 26.1104.001000 - 2026-11-04

- Extend MOVE_FILE and FILE_LIST with bounded directory star/question and
  whole-directory globstar matching over explicit offline file backends.
- Preserve RD/FR relative paths, complete busy/collision/quota preflight and
  ordered per-file moves; retain listing formats, pagination and atomic outputs.
- Share bounded rooted traversal with COPY/DELETE/RENAME, reject encountered
  links/junctions and retain existing flat-pattern behavior for each call.
- Add 95 authored regressions, four examples and two linked projects with complete
  expected saved-variable and service state; validate through the CLI.

## 26.1103.232947 - 2026-11-03

- Add ordinary source directory star/question and whole-directory globstar
  matching to bounded COPY_FILE, DELETE_FILE and RENAME_FILE batches.
- Retain literal root/device scope, final-name destination templates, complete
  collision/busy/alias/quota checks and synchronous backend publication rules.
- Bound rooted traversal and matching work; reject links/junctions and unsafe
  paths, recheck nested source changes, and preserve flat pipe/MOVE_FILE contracts.
- Add 86 regressions, four runnable examples and two linked projects with
  independent snapshots, typed saved-variable rows and backend service fixtures.

## 26.1103.225840 - 2026-11-03

- Add explicit logical GET_VAR/SET_VAR copies for whole PATH/QUEUE_TYPE ARRAYs
  and selected rows/planes across static, created, borrowed and linked storage.
- Capture independent inputs in source order, preserve receiver cells/headers,
  detach old nodes and reset copied queue buffer links under exact schemas.
- Retain partial-data statuses, bounded snapshot/ownership checks, output/cache
  publication rules and ordinary resource-value, FILE and FOR guards.
- Add 84 regressions, four runnable examples and two linked projects with
  independent snapshots and complete selected typed saved-variable expectations.

## 26.1103.222911 - 2026-11-03

- Include owned PATH/QUEUE_TYPE ARRAY roots in logical VR save/load/clear,
  variable/mixed recursive batches and explicit DRAM snapshot/restore.
- Preserve existing ARRAY/cell/header identities, detach old PATH nodes and reset
  queue buffer links after complete schema, quota, overlap and ownership preflight.
- Allocate restored collection arrays without discarded constructor-created cells;
  retain FILE/import/live-window exclusions and earlier excluded-row compatibility.
- Add 73 regressions, four runnable examples and two linked projects with
  independent state, typed-variable and archive/file service expectations.

## 26.1103.215506 - 2026-11-03

- Accept writable Pythonic data ARRAY rows/planes in explicit typed service
  interfaces, reusing original-cell captures and existing service validation.
- Cover queue buffers, file/program/variable listings, dictionaries, XML, PC
  packets, forms/tables, display labels, geometry and supplied vision arrays.
- Preserve capture order, overlap/type guards, static labels, private nullable
  snapshots, ordinary routine values and logical saved-state boundaries.
- Add 82 regressions, four runnable examples and two linked projects with
  independent snapshots, typed saved-variable rows and optional service fixtures.

## 26.1103.211222 - 2026-11-03

- Add explicit BYNAME FILE/PATH/QUEUE_TYPE row and plane borrowing with exact
  schemas, original resource cells and no replacement descriptor allocation.
- Support existing FILE reads/cancellation, PATH nodes/headers, queues, forwarding,
  linked calls, dynamic allocation/rename and cooperative pause/resume.
- Guard containing storage/content limits and entry overlap, including queue
  backing cells; preserve resource value/copy/codec and lifetime restrictions.
- Add 94 regressions, four runnable examples and two linked projects with
  independent snapshots, saved-variable rows and FILE service-state fixtures.

## 26.1103.202454 - 2026-11-03

- Add private Pythonic bridges between matching user structures and seven builtin
  data-record types across assignments, routines, arrays and variable transfers.
- Preserve receiver schemas/descendants, exact same-type references, BYNAME and
  linkage/callback boundaries, CONFIG domains and POSITION orientation protection.
- Require complete proper POSITION construction and preflight mixed model plans
  before adapters run; retain explicit robot context and logical JSON/VR formats.
- Add 90 regressions, four runnable examples and two linked projects with
  independent snapshots and saved-variable rows; strict mode remains deferred.

## 26.1103.161505 - 2026-11-03

- Add exact and bounded wildcard RENAME_FILE between explicit plain pipes and
  memory, virtual-device or rooted directory file backends.
- Require empty configured pipe destinations and preserve their settings; remove
  exported source pipe configuration and release its reservation.
- Preflight whole batches, retain mutable byte identities, account for final
  device quotas/garbage and preserve existing busy, path and budget guards.
- Keep host publication per file with explicit late-failure boundaries; no
  cross-file host transaction, native/controller or strict-mode claim.
- Add 96 regressions, four runnable examples and two linked projects with
  independent file, pipe and saved-variable fixtures.

## 26.1103.153429 - 2026-11-03

- Add COMMON_ASSOC and GROUP_ASSOC checked data records across declarations,
  aliases, arrays, routines and custom PATH node/header structures.
- Preserve private scalar-field routine arguments and explicit writable READ or
  named variable transfers; reject live field aliases and retain existing guards.
- Integrate dynamic creation, type inspection, XML input, logical JSON/VR archives
  and collection arrays, with group annotations retained as metadata only.
- Keep default STD_PTH_NODE schemas compatible and native packed association data,
  automatic environment recording and motion-option application out of scope.
- Add 120 regression tests, four runnable examples and two linked projects with
  independent saved-variable and input fixtures.


## 26.1103.150203 - 2026-11-03

- Add a documented portable 16-bit CONFIG/integral value codec across source
  assignment, private routine arguments/results, data ARRAYs and user records.
- Extend explicit GET_VAR/SET_VAR conversions, preserving shaped missing CONFIG,
  receiver tails, status/cache rules, atomic failures and ordinary saved values.
- Retain exact reference/link/callback/builtin contracts, CONFIG field domains,
  BYTE unknown contents, SHORT missing sentinels and existing FILE layouts.
- Add 106 regression tests, including exhaustive word round trips, plus four
  runnable examples and two linked projects with independent saved-state fixtures.


## 26.1103.143351 - 2026-11-03

- Add explicit live ARRAY row/plane BYNAME arguments, retaining independent
  ordinary prefix values, exact schemas and captured original-cell ownership.
- Integrate linked calls, dynamic renames, pause/resume, whole-data assignments
  and I/O, timer identity, overlap guards and repeated same-cell queue buffers.
- Save ordinary values without live aliases or suspended frames; retain resource,
  FOR, POSITION orientation, CONFIG domain and bounded data-schema restrictions.
- Add 89 regression tests, four runnable examples and two linked projects with
  independent complete saved-variable fixtures.


## 26.1103.140418 - 2026-11-03

- Add reference-only PATH/QUEUE_TYPE arrays with independent cells, named/nested
  and wildcard shapes, borrowed routines/BYNAME and following PATH-node selectors.
- Extend CREATE_VAR with collection-array shapes/aliases and checked descriptor
  and header reservations, preserving checkpoint, rename and lifetime guards.
- Save bounded logical array contents and queue sequence state through context
  JSON; restore independent cells without backing buffers; exclude VR array copies.
- Add 124 regression tests, four runnable examples and two linked projects, with
  optional independent saved-variable row fixtures in the example runner.

## 26.1102.215003 - 2026-11-02

- Add whole POSITION READ inside arrays, records, prefix targets, borrowed routines
  and existing PATH headers/nodes, using complete captured 19-field cohorts.
- Validate all response data and poses before publication; normalize bounded
  transport roundoff while retaining direct orientation-field protections.
- Reuse text/binary FILE, callbacks and cooperative serial/pipe/keyboard input,
  including failure cursor guards, pause retention and cancellation cleanup.
- Add 83 regression tests, four runnable examples and two linked projects; update
  portable-runtime test bundles for the new input module.

## 26.1102.211651 - 2026-11-02

- Expand Pythonic local WITH metadata to 21 settings with acceleration/accuracy,
  signed continuous-axis velocity, segment/shift times and five Boolean options.
- Validate scalar domains before request publication and on JSON restoration;
  retain existing explicit timing, ownership, local scopes and pause/resume rules.
- Preserve physical source origins for motion requests and their setting rows;
  leave REF_POS unresolved and native option application outside the offline model.
- Add 61 regression tests, four runnable examples and two linked projects.

## 26.1102.205619 - 2026-11-02

- Add Pythonic $MNUFRAMENUM/$MNUTOOLNUM reads and dedicated assignments with
  explicit group/row validation, private INTEGER values and staged ID publication.
- Share selections with active pose views/edits, linked routines/handlers and
  existing model-backed CURPOS, conversions and range checks; retain current state.
- Preserve selections through existing robot JSON; keep writable aliases, implicit
  rows, native special-number handling and controller execution excluded.
- Add 77 regression tests, four runnable examples and two linked projects.

## 26.1102.203514 - 2026-11-02

- Add dedicated offline numbered/active frame and tool assignments for complete
  Cartesian poses and staged LOCATION/CONFIG_DATA fields, preserving external axes.
- Capture RHS before selectors; validate complete geometry/config data before one
  independent row publication; preserve read snapshots and writable-alias guards.
- Retain table JSON, grouped/model contexts, identity overrides, linked routines
  and handler use; leave current robot state and active selection IDs unchanged.
- Add 76 regression tests, four runnable examples, two linked projects and optional
  independent robot-table fixtures in the example runner.

## 26.1102.201426 - 2026-11-02

- Add Pythonic CREATE_VAR FILE/ARRAY OF FILE, aliases and named ARRAY components
  with shared descriptor quotas, bounded shapes and checkpoint publication guards.
- Borrow created arrays/cells through BYNAME and linked routines; retain renames,
  text/binary I/O, inspection and cooperative cancellation/pause/stop behavior.
- Add creation-tagged closed allocation markers with full storage preflight and
  fresh independent descriptors on restore; keep generic codecs and VR exclusions.
- Add 75 regression tests, four runnable examples and two linked projects.

## 26.1102.195453

- Add Pythonic fixed FILE ARRAY storage with independent descriptors, named and
  multidimensional components, supplied wildcard shapes and fresh local arrays.
- Borrow ARRAY/FILE cells through generic/named formals, BYNAME and linked
  routines/imports; preserve indexed I/O capture, cancellation and pause/resume.
- Exclude static FILE ARRAY roots from context/VR data and reject value copies,
  grouped arguments, resource fields, results, codecs and dynamic creation.
- Add 80 regression tests, four runnable examples and two linked projects;
  correct stale whole-FILE UNINIT exclusions in the current support guide.

## 26.1102.171841 - 2026-11-02

- Add Pythonic whole-PATH WRITE and captured in-place READ. Expand the optional
  header before existing nodes through ordinary declaration/row-major/joint-axis
  scalar order, without node allocation or implicit framing.
- Validate exact PATH/component storage and known data before formats/transport.
  Detach complete output values and retain original input cells through later
  selector effects, node deletion, borrowed routines and cooperative transports.
- Reuse uniform aggregate formats, typed callbacks and text/binary FILE rules,
  including scalar encodings, capacities, cursor rollback and publication checks.
  Retain component schema and 1024-field/CR limits; POSITION input stays excluded.
- Support unformatted empty PATH output as one empty item. Reject formatted empty
  output and headerless empty input; native PATH layouts remain unclaimed.
- Add exact FILE UNINIT open-state queries across aliases and ordinary descriptors.
  Opening/closing ownership controls the result without backend I/O or metadata
  changes; retain BYTE and other whole-resource query exclusions.
- Add 83 regressions, four examples, two linked projects, compiler-free execution
  and saved-context replay. Update legacy exclusions, README and semantic guides.

## 26.1102.163727 - 2026-11-02

- Add Pythonic handler WITH $PRIORITY and combined $SCAN_TIME options. Capture
  number/options once in source order, validate before registration, and scan
  stably by portable priority 1..99 with default 50 and definition-order ties.
- Preserve namespace boundaries, caller-before-callee scans, one-shot/rearm,
  due intervals, captured frames, pause/resume and deferred control delivery.
  Native preemption/interrupt ordering and handler checkpoint persistence remain excluded.
- Add explicit $MNUFRAME/$MNUTOOL and active $GROUP UFRAME/UTOOL source reads.
  Return independent checked POSITION values, with private routine/USING values,
  normal field access, typed variable transfers and source-located observations.
- Reject direct system pose writes and writable aliases. Keep generic system
  discovery, unknown dollar roots and implicit frame/model inference excluded.
- Load/save standalone typed frame/tool contexts without DH parameters, retaining
  explicit selections, identity entries, values and groups. Preserve existing DH
  behavior and keep callbacks, kinematic math and live system state separate.
- Add 100 regressions, four examples, two linked projects, compiler-free execution
  and saved-context replay. Update README, support guides and semantic contracts.

## 26.1102.160516 - 2026-11-02

- Accept Pythonic global/routine VAR IN CMOS and IN DRAM clauses as placement
  intent. Retain declaration owner, name, pool and location, physical include
  provenance and an independent immutable generated metadata tuple.
- Keep existing missing globals and fresh routine locals; native allocation,
  automatic reboot retention and placement on borrowed imports remain excluded.
- Add checked Boolean unary + as an identity, preserving category and once-only
  evaluation without enabling Boolean arithmetic or numeric assignments.
- Let GET_PORT_SIM write exact Boolean flags or existing INTEGER 0/1 values.
  Preserve explicit type mappings, disjoint ordinary outputs, failure behavior,
  shared simulation state and the remote Boolean signature.
- Accept Cartesian and joint inputs in both range predicates using a shared
  portable policy: supplied Cartesian reachability adapters or inclusive joint
  limits. Retain calling-root groups, zero-padding checks, copied poses and
  synchronous Boolean callback results; no robot discovery or native equivalence.
- Add 84 regressions, four examples, two linked projects, compiler-free execution
  and saved-context replay. Update README, support guides and semantic contracts.

## 26.1102.153623 - 2026-11-02

- Extend Pythonic CREATE_VAR with ARRAY OF supported data types/aliases and extra
  outer dimensions around named ARRAYs. Preserve resolved child identities,
  capacities, physical component boundaries and total logical rank at most three.
- Validate every data creation schema to 64 levels and 32767 scalar leaves before
  collection checks, reservation and restore decoding. Reject empty/malformed
  records, cycles, anonymous nested components and nonconcrete layouts.
- Retain fresh missing/unknown defaults, direct positional group and pool intent,
  combined creation quotas, collisions and post-checkpoint bank/lifetime guards.
  Capture the immutable supplied type before checkpoint callbacks can change maps.
- Reuse exact BYNAME references, aggregate I/O, VAR_INFO and prefix variable
  transfers. Preserve child aliases and creation policy through rename, pause,
  JSON, portable VR archives and explicit DRAM restoration.
- Keep inline nested type grammar, resource ARRAYs, runtime wildcards, ragged
  layouts, native allocation/controller equivalence and strict mode excluded.
- Add 60 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and semantic contracts.

## 26.1102.150334 - 2026-11-02

- Add Pythonic GET_VAR/SET_VAR row/plane data transfers through selected named
  paths, captured SET source expressions and original-cell GET data outputs.
  Retain declared/attached/explicit/dynamic namespace lookup rules and schemas.
- Normalize adjacent numeric path index groups for these two transfers, including
  complete element and joint-axis paths. Keep general resolver/BYNAME references
  complete and preserve supplied binding precedence and cache-key spellings.
- Reuse same-rank row-major prefix counts, receiver tails, STRING capacities,
  numeric/record/positional and explicit-model conversions. Retain scalar missing
  markers and BYTE domains; shaped prefix receivers reject missing containers.
- Check selected output addresses and recheck destination overlap after model
  effects. Publish data before cache/entry/status, so rejected prefix writes
  allocate no cache ID. Preserve captured cells and prior callback effects.
- Keep resource data, live/persisted views, general service/BYNAME prefix aliases,
  implicit discovery, native/controller equivalence and strict mode excluded.
- Add 66 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and semantic contracts.

## 26.1102.142849 - 2026-11-02

- Add statement-only Pythonic row/plane assignment and READ destinations inside
  flat ARRAYs, named components and concrete generic formals. Capture original
  suffix cells without exposing generic references, live views or copyback.
- Copy the RHS before target effects, capture the actual receiver schema, then
  convert and preflight the selected storage before publication. Reuse numeric,
  STRING, record, positional and explicit-model conversions; retain element,
  record, nested ARRAY and joint aliases.
- Expand original READ cells before own format functions. Reuse scalar callback,
  text/binary/rooted FILE, serial, pipe and keyboard input contracts, CR mapping,
  complete-response validation, cooperative waits, pauses and cancellation.
- Preserve source/index/adapter effects on late failure and captured old-cell
  lifetimes after root replacement. Propagate model service effects through
  routine calls before emission; retain FOR, CONFIG, POSITION and resource guards.
- Keep service/BYNAME prefix aliases, persistent views, POSITION input,
  native/controller equivalence and strict mode outside the supported contract.
- Add 65 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and semantic contracts.

## 26.1102.140143 - 2026-11-02

- Add independent Pythonic row/plane values from incomplete flat ARRAY source
  selections, including named components and concrete generic formals. Retain
  suffix dimensions, declared child schemas and concrete STRING capacities.
- Support assignment, private ordinary/linked routine arguments, RETURN,
  ARRAY_LEN and aggregate text/binary WRITE through existing source conversions.
  Normalize generic caller layouts into the declared independent suffix schema.
- Evaluate the receiver and indexes once in source order, then copy selected
  data after index effects. Preserve snapshots before later argument, format
  and destination-index effects, including cooperative pause/resume.
- Validate the entire data source and known leaves before exposing a suffix.
  Retain missing scalar markers, unknown BYTE contents, POSITION protection,
  CONFIG bounds and existing source allocation/schema limits.
- Keep complete element/named-boundary references unchanged. Partial assignment,
  READ and service outputs, resource data, writable views, native/controller
  equivalence and public strict mode remain unavailable.
- Add 44 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and semantic contracts.

## 26.1102.133628 - 2026-11-02

- Add uniform Pythonic aggregate READ/WRITE formats for complete arrays, records,
  CONFIG, Cartesian data and joint values within existing input/output domains.
  Evaluate each format once, then apply it using every expanded scalar's rules.
- Capture all READ leaf references and detach complete WRITE scalar values before
  format functions run. Preserve captured selections/values through source
  mutations, cooperative waits, pause/resume and linked routine calls.
- Check literal formats against every member kind; validate dynamic controls
  before input or output publication. Keep single-batch output, CR remapping,
  flat typed callback responses, bounded CONFIG input and existing schema limits.
- Extend text and binary FILE paths with uniform controls. Binary formats remain
  width-only; explicit STRING widths override the default declared capacity.
  Retain padding, cancellation, cursor and backend failure contracts.
- Preserve unformatted generated entry points. Keep per-field mapping syntax,
  partial/unknown output, resource I/O, POSITION input, native packed layout and
  controller acceptance excluded; strict mode remains deferred.
- Add 64 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and formatting contracts.

## 26.1102.125701 - 2026-11-02

- Add Pythonic whole-data WRITE for complete ARRAY, user STRUCTURE, VECTOR,
  CONFIG, Cartesian/POSITION and JOINTPOS values through existing text/FILE sinks.
  Capture, validate, detach and render each item before later source effects.
- Expand declaration fields, row-major ARRAY components and joint axes into
  default scalar formats without extra separators. Publish one complete output
  batch; retain nested/source effects and existing callback failure behavior.
- Bound schemas to 64 levels and statements to 1024 expanded scalar items/CR.
  Retain the omitted-file 254-character limit and existing FILE capacity rules.
  Binary STRING fields occupy declared capacity with retained NUL padding.
- Support computed/function values, generic/BYNAME/linked formals, pause/resume,
  binary WRITE/READ roundtrips and explicit memory/rooted/serial/pipe/window sinks.
  POSITION is readable data without relaxing orientation-write guards.
- Keep partial/unknown and resource output excluded, aggregate formats requiring
  scalar selection, native packed layout/controller acceptance unverified and
  strict mode deferred.
- Add 64 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and output contracts.

## 26.1102.122646 - 2026-11-02

- Add whole-data READ as a Pythonic extension for ARRAY, user STRUCTURE, VECTOR,
  CONFIG, XYZWPR/XYZWPREXT and JOINTPOS storage. Capture declaration/row-major/axis
  leaves once and reuse existing scalar callback, text and FILE transports.
- Remap source CR offsets after complete aggregate items; retain scalar formats,
  flat typed response batches, repeated-alias ordering and exact CONFIG domains.
  Aggregate items use default scalar formats with a 1024-total-field/CR limit.
- Preserve shaped root/child storage and validate complete responses before any
  output assignment. Support finite/binary files, rooted/device backends,
  cooperative serial/pipe/keyboard reads, cancellation and linked reference formals.
- Retain POSITION orientation/resource exclusions, missing-container rejection,
  FOR/constant guards and deferred strict mode. Do not infer native aggregate
  source acceptance, packed record layout, robot context or controller input.
- Add 64 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and input semantic contracts.

## 26.1031.125547 - 2026-10-31

- Include exact logical PATH roots in portable VR SAVE/LOAD/CLEAR, recursive
  variable-only and mixed PBR batches, SAVE_DRAM and explicit host DRAM restore.
  Preserve partial node/header data, BYTE markers and dynamic creation policy.
- Preflight all record schemas, node/leaf totals and creation metadata before
  typed decode. Count each PATH descriptor, header and node against the snapshot
  limit while keeping dynamic creation reservation independent.
- Preserve existing PATH roots and compatible header aliases; install detached
  nodes on restore and clear. Fresh roots publish decoded storage directly.
- Extend archive overlap checks to empty PATH/list identities, node/index cells
  and nested joint aliases. Retain foreign active-owner, timer, status, FOR,
  protection and complete recursive/mixed publication guards.
- Keep legacy excluded-PATH v1 rows readable without replacing those roots.
  Retain FILE/embedded-resource exclusions, native VR/association boundaries,
  explicit-only flash restoration and deferred strict mode.
- Add 64 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory and archive contracts.

## 26.1031.123221 - 2026-10-31

- Add exact whole-PATH GET_VAR/SET_VAR copies as a Pythonic extension beyond the
  reviewed KAREL manual exclusion. Support declared/supplied/created roots,
  BYNAME reference formals, linked programs and context JSON replay.
- Preserve partial node/header data and unknown BYTE markers, with checked known
  values and status 12311 for initialization-tracked missing data. Bound each
  side to 64 data-schema levels and 32767 total header-plus-node scalar leaves.
- Preserve receiver root and compatible header aliases, install independent
  nodes, and keep captured old node aliases on detached old storage. Validate
  before data/cache/output publication; retain source-order selector effects,
  pause/resume, overlap and active-FOR guards.
- Keep exact node/header schemas, whole missing-root rejection, embedded-resource
  and whole FILE exclusions, PATH VR archive boundaries and deferred strict mode.
  Do not infer robot context, native source acceptance or controller behavior.
- Add 75 regressions, four CLI examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory, API and semantic guides.

## 26.1030.210436 - 2026-10-30

- Add Pythonic CREATE_VAR root FILE descriptors and supplied aliases, costing one
  reserved unit with zero extra dimensions. Reuse name/type/quota, terminal owner
  and post-checkpoint bank/root/capacity guards without opening a backend.
- Carry exact BYNAME FILE formals through text/binary I/O, attributes, linked
  routines, live renames, pause/abort and cooperative typed/READ_KB cancellation.
- Add creation-tagged closed-descriptor context rows with exact closed: true
  payloads. Validate metadata/schema/quota before fresh closed allocation on
  restore; reset handle state/aliases while retaining existing backend snapshots.
- Reject open/pending created-handle saves, generic typed FILE values, resource
  ARRAYs/fields and FILE VR archives. Keep declared FILE save policy, native
  allocation/ABI/controller boundaries and deferred strict mode.
- Add 75 regressions, four examples, two linked projects and compiler-free runtime
  coverage. Update README, support inventory, API, guides and semantic ledgers.

## 26.1030.203037 - 2026-10-30

- Add Pythonic CREATE_VAR root PATH/QUEUE_TYPE storage and supplied transparent
  aliases, with checked named data-only node/header layouts and no implicit
  resource arrays, FILE handles or robot-context discovery.
- Preserve the 32767-unit combined creation budget: ordinary data scalar leaves,
  queue descriptors, and PATH descriptors plus allocated headers. Validate node
  prototypes and data-schema depth before allocation and saved-row decoding.
- Recheck terminal ABORT/stop, bank identity, collisions and capacity after the creation
  checkpoint. Retain earlier callback writes without overwriting competing roots
  or exceeding a changed budget; account shared schemas once per pass.
- Carry existing BYNAME/live aliases, linked routines, rename/cache identities,
  pause/abort behavior, partial PATH/joint data, logical queue transfers, context
  replay and portable queue archives through created collection roots.
- Add 75 regressions, four examples, two linked projects and compiler-free runtime
  coverage. Update README, support inventory, API and semantic ledgers. Dynamic
  FILE/embedded resources, native queue type codes, PATH VR archives, native
  allocation/controller behavior and strict mode retain their existing boundaries.

## 26.1030.200022 - 2026-10-30

- Expand MOVE WITH capture to eleven settings with checked DECELTOL INTEGER
  0..99 and exact BOOLEAN USEMAXACCEL. Retain zero as unspecified default intent,
  ordered group/value capture, scope lifetimes and validated saved history.
- Export supplied 16-bit grayscale/GA/RGB/RGBA samples as ordinary 24-bit RGB or
  32-bit alpha BMP, rounding each component with (sample+128)//257. Keep exact
  source samples, captures, registers, saved context and lossless PNG output.
- Preserve complete raw/encoded-size preflight, per-row execution checkpoints,
  file busy/read-only/capacity guards and atomic publication. Retain existing
  8-bit/palette artifact bytes, supplied motion timing and explicit robot context.
- Add sixty regressions, four examples, two linked projects and compiler-free
  runtime coverage. Update README, support inventory, API, guides and ledgers.
  Native motion, packed 16-bit BMP pixels and strict mode remain separate boundaries.

## 26.1030.192713 - 2026-10-30

- Add checked one-based JOINTPOS axis subscripts as a Pythonic input extension.
  Select finite REAL cells within declared widths 1..9, including nested records,
  named/generic ARRAY components and complete chained indexes without row views.
- Validate declared schemas and selected containers before capture; retain base/
  index evaluation order, ordinary REAL aliases, private grouped values, whole-
  joint storage identity and pause/resume without selector replay.
- Extend READ, scalar conversion outputs and GET_VAR/SET_VAR/BYNAME paths through
  those cells, retaining complete-response/file-cursor preflight, cancellation,
  missing-data/cache rules and protected INTEGER/status/FOR boundaries.
- Keep complete geometry and width-conversion guards, explicit robot context,
  legacy ARRAY-only indexing, native syntax/unit boundaries and deferred strict mode.
- Add joint_axis_accesses/joint_axis_policy reports, 72 regressions, four examples,
  two linked projects and compiler-free runtime coverage. Update README, API,
  source support guides and the semantic ledger.

## 26.1030.185500 - 2026-10-30

- Expand MOVE WITH from six to nine settings: TERMTYPE/SEGTERMTYPE termination
  choices and ORIENT_TYPE orientation choices use checked INTEGER domains and
  contextual names. Accept STRAIGHT as the LINEAR interpolation alias.
- Accept explicit $GROUP[index].$NAME inputs alongside NAME[index], capturing
  one group expression then its value once before MOVE operands/local conditions.
  Reject duplicate canonical names, invalid groups, unsupported domains and
  cross-group settings before MOVE publication or response consumption.
- Preserve detached values through immediate, delayed and local/temporal motion
  scopes. Save canonical enum strings, including STRAIGHT as LINEAR; retain old
  history compatibility, VIA guards, ownership and pause/abort cleanup rules.
- Keep settings as offline request metadata without changing robot context,
  trajectories, settling or native controller behavior; strict mode remains future.
- Add motion_setting_policy reports, 60 regressions, four examples, two linked
  projects and compiler-free runtime coverage. Update README, API, support guides
  and the manual-backed semantic ledger.

## 26.1030.183431 - 2026-10-30

- Extend GET_VAR/SET_VAR through explicitly supplied joint/Cartesian models for
  scalar values, same-rank ARRAY prefixes and compatible nested user records.
  Retain receiver schemas, storage aliases and unused tails without robot discovery.
- Preflight all copied original data and model geometry before adapter calls;
  stage complete results before data, entry, cache or status publication. Preserve
  missing record containers, partial ordinary data and copied-prefix status rules.
- Use root-caller groups, selected frame/tool and current inverse seeds for each
  synchronous scalar conversion, without hidden seed chaining or state updates.
  Sticky ABORT prevents later calls/publication; explicit prior callback effects remain.
- Keep model pairs incompatible with status 3 when no robot service is supplied.
  Generic transfer helpers remain context-free; protected aliases, source schema
  constraints, native/controller boundaries and deferred strict mode remain.
- Add kinematic_variable_transfer_policy reports, 75 regressions, four examples,
  two linked projects and compiler-free runtime coverage. Update README, API,
  current support guides and the semantic ledger.

## 26.1030.180659 - 2026-10-30

- Accept explicit CONFIG turn and BOOLEAN fields in Pythonic READ, including
  nested records/ARRAYs, POSITION.CONFIG_DATA, exact routine formals and captured
  USING values. Validate canonical parent schemas and retain turn bounds -8..7.
- Preflight every typed response before any destination or committed FILE cursor
  changes, preserving ordinary scalar formats and BYTE/SHORT normalization.
  Apply the policy across callbacks/JSON/TextInput, memory/rooted/virtual/shared
  FILEs, serial streams, pipes and injected keyboard line input.
- Preserve captured selectors/formats through waiting reads and pause/resume;
  retain cancellation, stop/abort, budget cleanup, readonly/counter guards and
  existing portable failure/status rules. Whole CONFIG READ and generic output
  aliases remain protected; native CONFIG binary layout is unverified.
- Add config_field_reads and config_field_read_policy reports, 72 regressions,
  four examples, two linked projects and compiler-free runtime coverage. Update
  README, API, semantic ledger and remaining-support inventory; defer strict mode.

## 26.1030.154410 - 2026-10-30

- Extend GET_VAR/SET_VAR to compatible context-free user STRUCTURE schemas and
  same-rank record ARRAY prefixes. Match identical field-name sets in receiver
  order; support nested record/ARRAY layouts, bounded STRING, checked numeric
  domains and context-free Cartesian/joint-width fields while retaining receiver tails.
- Validate copied original data before conversion and stage the complete selected
  result before data, entry, cache or status publication. Preserve missing record/
  ARRAY containers, partial data, distinct BYTE unknown values, SHORT sentinels,
  stable known child storage and existing capture/overlap/protected-field/FOR guards.
- Keep model-backed record variable transfers incompatible with status 3; supplied
  robot models are never inferred. Generic transfer helpers retain their exact
  record default unless explicitly opted into this Pythonic policy.
- Add record_variable_transfer_policy reports, 72 authored regressions, four
  examples, two linked projects and compiler-free runtime coverage. Update README,
  API and remaining-support inventory; preserve native cache/status/ABI boundaries
  and defer strict mode.

## 26.1030.151821 - 2026-10-30

- Extend explicit joint/Cartesian model conversion through compatible user
  STRUCTURE trees, nested records/ARRAY fields and whole record ARRAYs at source
  assignment, private ordinary arguments and RETURN boundaries.
- Preflight declared source schemas, all known data, context-free conversions,
  complete model operands and proper POSITION matrices before adapter calls.
  Retain receiver schemas, logical layouts, partial ordinary data and allocation
  bounds; stage the entire converted output before publication.
- Run models in receiver field order and row-major ARRAY order using current
  root-caller group/frame/tool/seed context at each scalar call. Preserve prior
  explicit host effects on failure, private lifetimes, RETURN cleanup ordering,
  stable receiver children and sticky ABORT without replay or implicit state updates.
- Add kinematic_record_policy/provenance reports, 72 authored regressions, four
  examples, two linked projects and compiler-free runtime coverage. Refresh README,
  API and remaining-support inventory. Context-free helpers, BYNAME, declared
  links, raw callback results and GET_VAR/SET_VAR remain exact; native motion,
  inferred robot context, controller ABI equivalence and strict mode stay excluded.

## 26.1030.145630 - 2026-10-30

- Convert compatible user STRUCTURE schemas and record ARRAY terminals at
  Pythonic source assignment, ordinary argument and RETURN boundaries. Match
  identical field-name sets in receiver order, including nested records, ARRAY
  names/layouts, integral/REAL fields, STRING capacities and context-free geometry.
- Keep receiver schemas and stable child storage. Validate declared source specs,
  original data and complete independent output before publication; preserve
  partial data and existing domain, schema-depth and allocation guards.
- Give schema-changing arguments private writable values without copy-back;
  retain compatible references, actual generic ARRAY receiver schemas and RETURN
  capture before frame/counter/timer cleanup. Keep exact BYNAME, generic helpers,
  linked signatures and raw callback results.
- Add record_schema_policy/provenance reports, 72 authored regressions, four
  examples and two linked projects. Replace obsolete source exclusions with
  execution and source-isolation checks; refresh README, API and remaining-support
  inventory. Model-backed record-field conversion, field-set changes, native ABI
  or controller equivalence and public strict mode remain outside this change.

## 26.1030.141231 - 2026-10-30

- Support same-terminal ARRAY names, bounded STRING capacities and flat/nested
  layouts with matching logical dimensions at source assignment, ordinary
  argument and RETURN boundaries. Preserve receiver schemas and source data.
- Keep compatible generic arguments borrowed; otherwise converted named/bounded
  interfaces receive private writable values without copy-back. Generic source
  assignments use the actual borrowed receiver schema after RHS capture.
- Validate source domains and ASCII capacity before output truncation/widening;
  preserve missing/unknown markers, child identities, existing effect ordering
  and exact BYNAME/helper/callback/linkage contracts. Numeric, positional and
  explicit-model ARRAY changes also support matching logical layouts.
- Add array_schema_policy/provenance reports, 72 authored regressions, four
  examples and two linked projects. Update existing source exclusions with
  positive execution checks and preserve legacy/native boundaries. Refresh
  README, API, support backlog and semantic notes. No native ARRAY ABI,
  inferred robot context, physical motion or public strict-mode claim is added.

## 26.1030.131923 - 2026-10-30

- Extend numeric, Cartesian, joint-width and explicit-model ARRAY source
  conversions to named outer types and matching separately named nested
  components at assignment, ordinary argument and RETURN boundaries.
- Preserve receiver schemas, component names and existing child identities.
  Converted bare arguments remain private without copy-back; shape boundaries,
  numeric domains, missing data, positional completeness and allocation checks
  still run before publication. Model adapters retain explicit caller context.
- Keep exact-type aliases, same-terminal nominal checks, BYNAME, raw callback
  results, generic helpers and linked declaration signatures intact. Add named
  conversion provenance/policy reports and transitive private-alias classification.
- Add 60 authored regressions, four standalone examples and two typed linked
  projects, including nested counters and caller-group model conversions.
  Update README, API, support backlog and semantic notes. Strict mode,
  native ARRAY ABI/controller equivalence and physical motion remain future work.

## 26.1030.124630 - 2026-10-30

- Support CONNECT/DISCONNECT TIMER on exact INTEGER routine parameters,
  record fields, ARRAY leaves and named USING aliases. Bare exact arguments
  borrow caller storage; grouped/computed and ordinary numeric conversions
  retain private value cells. Connections belong to the live callee frame.
- Coordinate timer cell claims across linked/concurrent states in a shared
  ExecutionContext. Validate original endpoints, records and frame ownership,
  recheck after clock callbacks, release exact claims and retain uncertain ones.
  Protect claimed cells from variable-archive restores, including transient owners.
- Propagate direct/transitive timer writes through routine aliases and reject
  unsafe active or handler-retained FOR counters while allowing detached values.
  Preserve checkpoint timing, caller timers, pause/resume and exact unwind cleanup.
- Add formal_timer_policy reports, 64 authored regressions, four standalone
  examples and two linked projects. Update README, API, support backlog and
  semantic notes. Context JSON retains data without live timer ownership;
  strict mode and native/controller timing remain future work.

## 26.1030.120651 - 2026-10-30

- Support CONNECT/DISCONNECT TIMER for fresh routine-local INTEGER scalars,
  record fields, ARRAY leaves and captured named/grouped USING aliases.
  Bind connections to actual live defining frames; retain them across pause/nested
  calls and release exact owned registrations on RETURN and terminal unwind.
- Keep retained handler data readable after return while rejecting timer control
  through inactive frames. Preserve caller/global/private connections, recursive
  and concurrent invocation ownership, and changed-registration evidence.
- Distinguish local timer roots in other routines and globals with the same name
  for counter interference; retain conservative whole-root and handler/call guards.
- Add routine_local_timer_policy and frame-lifetime/provenance reports, 49 authored
  regressions, four standalone examples and two linked projects. Update README,
  API, support backlog and semantic notes. Formal timer roots and strict remain
  separate work; no native timer/controller equivalence is implied.

## 26.1030.114424 - 2026-10-30

- Support anonymous numeric ARRAY assignment, ordinary routine arguments and
  RETURN: checked INTEGER/BYTE/SHORT family changes and integral-to-REAL promotion
  retain matching rank/dimensions and concrete wildcard shapes.
- Stage all elements before destination publication, target selectors or later
  arguments. Preserve missing data, SHORT sentinels and unknown-BYTE restrictions;
  reject malformed source domains and narrowing overflow without partial writes.
- Give converted arguments private writable storage without copy-back, including
  retained handlers, forwarding, pause/resume and failure. Preserve exact aliases,
  named ARRAY identity, counter effects, linked signatures and raw callback results.
- Add numeric_array_conversions reports and numeric_array_policy, 54 regressions,
  four standalone examples and two linked projects. Refresh README, API, support
  and semantic guides; legacy and generic runtime ARRAY guards remain exact.

## 26.1030.111646 - 2026-10-30

- Support CONNECT/DISCONNECT TIMER on ordinary INTEGER leaves in computed USING
  captures, including nested reference aliases, indexed leaves, retained handlers,
  ordinary routine returns and pause/resume. Preserve independent copies and the
  existing whole-root counter protections without source copy-back.
- Validate initial timer data before clock acquisition; keep unknown initialization
  and multi-timer updates atomic on errors. Release timer registrations at terminal
  task cleanup and linked invocation exit, preserving pause and caller lifetimes.
- Add connected_timers source/provenance reports and connected_timer_policy,
  42 authored regressions, two standalone examples and two linked projects.
  Refresh README, API, support backlog and semantic notes. Declared routine-local
  and formal timer roots, native timing and public strict mode remain separate.

## 26.1030.031942 - 2026-10-30

- Extend explicit CANCEL FILE to pending READ_KB editors. Return procedure/IO
  status 6 without publishing text/count/key outputs or adding completed history.
  Preserve consumed events and queued suffixes for explicit retry.
- Give blocking reads per-key checkpoints and inclusive positive deadlines;
  keep cancellation precedence and atomic zero-time polling. Preserve echo/noecho,
  pane selection, explicit window output, pause/resume and suspension-frame rules.
- Retain independent FILE/binding/editor identities, validate metadata and preserve
  foreign registration replacements during owned cleanup. Stop/abort and budget
  failures keep their precedence; live handles/frames still prevent context save.
- Add 45 regressions, two standalone examples and three linked timer/window/
  suspension projects. Verify installed execution and saved-context replay.
- Refresh README, API and support/semantic guidance. Fileless menus, direct typed
  backend reads, default aliases, native keyboard/status/timing and strict remain separate.

## 26.1030.023712 - 2026-10-30

- Convert anonymous whole joint/Cartesian ARRAYs in assignments, private source
  arguments and RETURN with explicit scalar robot models/adapters and root groups.
- Preflight complete source geometry and output allocation before adapters, then
  stage row-major results before publication. Preserve current seed/frame/tool
  rules, external axes, model limits, independent values and zero-copyback behavior.
- Keep prior explicit host effects without retry or rollback; sticky abort stops
  further elements and prevents output. Preserve pause, stop and frame/counter
  cleanup. Record one value-free outcome per requested ARRAY conversion.
- Add 49 regressions, three standalone examples and a linked caller-group project;
  verify model JSON round trips, generated execution, installed CLI and saved replay.
- Update README, API and support/semantic guidance. Named source interfaces,
  storage-only GET_VAR/SET_VAR, raw callbacks and legacy guards retain their contracts;
  physical motion, native ABI and strict mode remain separate.

## 26.1030.020945 - 2026-10-30

- Convert anonymous positional ARRAY values across Cartesian representations or
  checked JOINTPOS widths in assignments, private source arguments and RETURN.
  Capture complete data once before later arguments, targets and frame cleanup.
- Extend GET_VAR/SET_VAR same-rank prefixes to these checked leaf conversions,
  including named ARRAY components, while preserving receiver schema, aliases,
  untouched tails and atomic data/cache/status publication.
- Keep exact bare aliases, partial same-type copies, named source interfaces,
  BYNAME, linked signatures and raw callback results under existing contracts.
  Preserve complete geometry, zero-only joint narrowing and allocation guards.
- Add 44 regressions, three standalone examples and a linked project, including
  independent ownership, failure ordering, pause, persistence and installed replay.
- Refresh README, API and support/semantic guidance. Whole-array joint/Cartesian
  kinematics, inferred robot context, native ABI and strict mode remain separate.

## 26.1030.014130 - 2026-10-30

- Translate explicit CANCEL FILE selectors in Pythonic source, handler actions
  and typed linked routines. Interrupt cooperative serial, plain-pipe and keyboard
  line/PASSALL typed reads without publishing partial destinations or cursor progress.
- Return portable IO_STATUS 6 and continue after a canceled READ. Preserve unread
  input and committed writes; idle registered FILEs succeed without discarding data.
- Validate captured handle identity and backend registrations before cancellation;
  retain pause/resume, sticky abort, stop/failure precedence and owned cleanup.
  Keep direct host/READ_KB jobs, default FILE aliases and native writes separate.
- Add 44 regressions, an idle read/write example and three timer-driven linked
  serial/pipe/keyboard projects. Verify installed CLI execution and saved replay.
- Refresh README, API, support boundaries and semantic guidance. Physical I/O,
  native status/timing and strict mode remain outside this offline model.

## 26.1030.011911 - 2026-10-30

- Translate local AT NODE and TIME BEFORE/AFTER NODE conditions, including
  wildcard destinations and one-time integer selector capture, using complete
  explicit node_times response schedules. Preserve original selected path indexes.
- Scan exact declared/event progress breakpoints; clamp BEFORE to segment starts,
  exclude start from wildcard destinations and preserve final-node AFTER rules.
  Keep holds, pause/resume, cancellation and caller ownership in existing scopes.
- Validate schedule shape, range, temporal references and saved history before
  admission. Preserve old response behavior and reject unsupplied/inferred arrivals
  or unsupported NOWAIT schedules without consuming responses.
- Keep MOVE clause/condition report metadata on its request when handler actions
  append their own uses. Add 40 regressions, three standalone examples and a linked
  project, with fresh installed CLI and saved-context replay checks.
- Refresh current README/API/backlog. Native timing, trajectory inference,
  asynchronous queues, multi-group synchronization and strict remain outside this model.

## 26.1030.004838 - 2026-10-30

- Translate motion-local Boolean WHEN/DO and UNTIL/optional THEN clauses with
  independent one-shot state, private EVAL captures, routine/USING storage and
  scoped unqualified controls. Preserve global condition numbers and consumers.
- Add explicit finite delay_ms responses and cooperative progress, active hold
  polling, pause/resume and current-group cancellation. Retain immediate output
  behavior and reject unsupported NOWAIT combinations before response consumption.
- Track root-owned active scopes with opaque grant identities; honor deferred
  abort/pause requests before completion and clean up stop/failure paths without
  overwriting foreign or externally stopped work labels.
- Persist validated progress, local trigger metadata and terminal outcomes; block
  active saves and pending reloads. Add 51 regressions, three standalone examples
  and a linked project, with fresh package and saved-context replay checks.
- Refresh current README/API/backlog. Queued/native motion, node/time conditions,
  trajectory calculation and strict mode remain outside the released model.

## 26.1030.001439 - 2026-10-30

- Add logical HOLD/UNHOLD/CANCEL statements and global handler actions with
  atomic explicit group selection, source-order capture and caller-owned state.
  Preserve stopped work and keep hold flags independent from work labels.
- Retain hold flags across canceled work and task termination, block new moves
  and automatic acquisition while held, and allow logical hand actions during
  held/active work. Keep stopped cancellation in CNCL_STP_MTN distinct.
- Capture six local WITH settings before MOVE operands, including checked
  interpolation types, finite speed values, Boolean configuration and detached
  Cartesian frame/tool data. Preserve global environments and robot feedback.
- Persist validated control transitions and typed settings, retaining old empty
  hold output. Add 41 regressions, three standalone examples and a linked project;
  update current README, API, backlog and legacy-only HOLD rejection coverage.
  Queued motion, remaining WITH variables, local handlers and strict remain future work.

## 26.1029.234813 - 2026-10-29

- Translate all seven basic MOVE forms, VIA, direct PATH-node destinations and
  inclusive PATH ranges into an explicit offline MotionRequests service.
  Capture validated detached operands or consume immediate scripted completions;
  retain NOWAIT intent without simulating queued motion, trajectories or feedback.
- Add logical OPEN/CLOSE/RELAX HAND and atomic ATTACH/RELEASE ownership over
  explicit banks. Preserve caller ownership across linked source calls and clear
  released-task bindings on completion, stop, abort and failure.
- Persist bounded typed request history, logical hands and remaining responses;
  validate restored data and retain source-located rejection evidence.
- Add 47 regressions, three standalone examples and a linked project; update
  isolated runtime distributions, current README, API and remaining-support notes.
  Motion-local clauses and strict mode remain future work.

## 26.1029.231800 - 2026-10-29

- Convert complete individual Cartesian representations and checked joint widths
  in GET_VAR/SET_VAR before atomic data/cache/status publication, preserving exact
  partial copies, ARRAY boundaries and destination storage identities.
- Add private synchronous bodies to ordinary Pythonic output and support nested
  CALL_PROG/CALL_PROGLIN execution under caller-owned budgets, state and resources.
  Preserve standalone run behavior, failure cleanup and sticky ABORT handling.
- Retain explicit 16-bit grayscale/GA/RGB/RGBA samples through supplied vision
  images and PNG export, with big-endian bytes, matching headers, byte-aware quotas
  and unsupported 16-bit BMP status. Preserve existing 8-bit artifact bytes.
- Add 66 regressions, three standalone examples and one linked project, refresh
  public support notes and correct variable-transfer formatting. Strict stays future work.

## 26.1029.224626 - 2026-10-29

- Add typed dynamic SELECT case expressions with selector-first capture, eager
  once-only label evaluation in source order and first-match dispatch after
  complete validation. Retain category, effect, counter and cleanup checks.
- Add checked integral-family and integral-to-REAL scalar/ARRAY prefix transfers
  in GET_VAR and SET_VAR, preserving source domains, receiver bounds, missing
  markers, atomic outputs, concrete types and stable storage identities.
- Allow explicit VECTOR/CONFIG/XYZWPR/XYZWPREXT/POSITION XML_SETVAR roots while
  retaining staged updates, readonly POSITION roots/descendants and CONFIG bounds.
- Add 73 regressions, three standalone examples and one linked project, with
  refreshed support notes, reports and semantic guides. Strict stays future work.

## 26.1029.222104 - 2026-10-29

- Add complete joint-width changes for whole assignments, private source routine
  arguments and RETURN values, with zero padding and zero-only narrowing. Retain
  exact same-type aliases and exact whole-array/BYNAME/linkage contracts.
- Apply XML attributes atomically through nested record and complete ARRAY paths,
  including BYTE/SHORT leaves. Preserve canonical duplicate checks, missing
  values, POSITION protection, CONFIG limits and retained storage identities.
- Accept single-character question matching in COPY/DELETE/RENAME/MOVE source
  basenames across existing explicit file backends, preserving star destination
  substitution, complete preflight and ordinary publication failure boundaries.
- Add 63 regressions, three standalone examples and one linked project, with
  updated reports, guides and remaining-support notes. Strict stays future work.

## 26.1029.000454 - 2026-10-29

- Add complete chained ARRAY subscripts across storage and returned values,
  normalizing to existing comma access while preserving evaluation/capture order,
  named boundaries, concrete shape/capacity and counter/alias protection.
- Add private model-backed joint/Cartesian source routine arguments and RETURN
  conversions with explicit robot, root group, frame/tool and inverse-seed context.
  Preserve exact linkage/BYNAME/width contracts, failure effects and current state.
- Add supplied RGBA palettes on indexed vision rasters, palette-inclusive quota
  preflight, indexed PNG and alpha-preserving BMP export. Keep existing grayscale,
  RGB and alpha artifacts unchanged without native acquisition or processing.
- Add 170 regressions, three standalone examples and two linked projects,
  current reports, public guides and semantic notes. Strict remains future work.

## 26.1028.234706 - 2026-10-28

- Add checked BYTE/SHORT FOR counters across supported storage and execution
  forms, with initialized-domain bounds, stable captures, whole-root protection
  and type-specific cleanup. Keep ordinary references and legacy guards intact.
- Convert differing POSITION/XYZWPR/XYZWPREXT source routine arguments into
  checked private values, and convert source RETURN expressions before cleanup.
  Preserve exact bare aliases, linkage/BYNAME/callback contracts and complete-input
  orientation/configuration checks without acquiring robot context.
- Allow anonymous STRING-array results to inherit concrete returned element
  capacity, preserving checked copies, missing markers, nominal identity and
  exact downstream capacity checks without defaulting or truncation.
- Add 165 regressions, three standalone examples and two linked projects,
  current reports, public guides and semantic notes. Strict remains future work.

## 26.1028.232505 - 2026-10-28

- Extend Pythonic SELECT to BOOLEAN, bounded ASCII STRING and finite numeric
  categories, with checked constant cases, single selector evaluation and first
  match across structured, labelled and cooperative execution. Keep BOOLEAN
  distinct from numbers and preserve legacy INTEGER-only behavior.
- Add direct BYTE/SHORT CREATE_VAR forms and supplied transparent narrow aliases,
  preserving exact BYNAME references, unknown/missing markers, allocation guards,
  rename metadata and saved context/archive behavior.
- Add wildcard renames between configured virtual volumes in one DeviceFiles
  bank, with complete destination capacity and source garbage preflight before
  publishing file keys and accounting; retain no-overwrite and alias guards.
- Add 158 regressions, three standalone examples and two linked projects,
  current support reports, public guides and semantic notes. Strict remains future work.

## 26.1028.231128 - 2026-10-28

- Add isolated private computed-USING INTEGER counters with whole-root protection,
  retained-alias checks and cleanup across structured, labelled and cooperative
  execution, without source copy-back or invented public variables.
- Add Pythonic BYTE/SHORT variables, aliases and typed routine interfaces, with
  exact references, checked private numeric conversions and initialized results.
  Preserve unknown/missing markers and legacy aggregate-only restrictions.
- Add preflighted wildcard renames within ordinary banks/volumes and plain pipe
  banks, preserving bytes/configuration and rejecting overwrite or alias overlap.
  Retain the explicit partial-publication boundary for late directory failures.
- Fix atomic binary SHORT sentinel publication in ordinary, pipe and serial FILE
  readers. Validate every decoded field before publishing the original raw values.
- Add 175 regressions, three standalone examples and two linked projects,
  current support reports, public guides and semantic notes. Strict remains future work.

## 26.1028.223057 - 2026-10-28

- Add computed USING selectors with independent checked record temporaries,
  left-to-right capture, nested selections and no copy-back. Named storage stays
  live; private-counter/timer and ordinary schema/readonly guards remain explicit.
- Add opt-in cooperative serial READ waits, host feed and explicit EOF, atomic
  typed publication, pending guards and cancellation cleanup. Preserve finite
  defaults and explicit FILE close semantics.
- Preserve supplied grayscale/RGB alpha in PNG and 32-bit V4 BMP exports,
  without premultiplication. Keep legacy image bytes unchanged and strengthen
  raw/combined quota preflight and encoder validation.
- Add 147 regressions, three standalone examples and two linked projects,
  current reports, support guides and semantic notes; strict remains future work.

## 26.1028.215956 - 2026-10-28

- Add captured writable INTEGER fields, ARRAY elements and USING fields as
  Pythonic FOR counters, with stable selection, aggregate-root protection and
  cleanup in both structured and labelled/cooperative execution.
- Add VECTOR translation-left operands, independent VECTOR inversion and FRAME
  point inputs with explicit pose origins. Preserve complete-value checks and
  right-pose representation, CONFIG and external metadata.
- Add finite serial FILE streams with supplied RX/TX data, text/binary transfer,
  close-time input consumption, bounded persistence and exclusive handles.
  No host device is opened and SerialPorts metadata remains independent.
- Add 169 regressions, three standalone examples and two linked projects,
  current support guides and semantic notes; preserve historical strict behavior.

## 26.1028.213122 - 2026-10-28

- Add Pythonic labels/GOTO within active FOR loops, retained captured bounds,
  nested-loop exits and counter cleanup across return, suspension, stop and
  errors. Reject entry into new FOR or uncaptured USING scopes.
- Add opt-in callee group scopes for called programs and defining routines,
  preserving caller ownership, recursive grants and manual unlock/reacquisition.
  Keep root-only directive behavior as the default.
- Extend wildcard COPY_FILE/DELETE_FILE to configured plain PIP endpoints with
  finite snapshots, complete preflight and no implicit configuration or circular
  truncation. Keep socket/DAQ and wildcard rename boundaries explicit.
- Add 168 regressions, two standalone examples and two linked projects, current
  reports, support guides and semantic notes; retain historical strict restrictions.

## 26.1028.211044 - 2026-10-28

- Add opt-in stored-source TRANSLATE over explicit file backends, producing
  sibling Python and optional listings with source protection, overwrite/quota/
  alias guards and bounded artifact history. Never load or execute products;
  runtime-only imports remain independent of the compiler.
- Add nonrecursive star COPY_FILE/DELETE_FILE batches, portable destination
  templates, complete snapshot/preflight and backend-specific publication.
  Retain wildcard RENAME, PIP/socket/DAQ and native file boundaries.
- Add opt-in atomic root LOCKGROUP/NOLOCKGROUP acquisition, scheduler contention
  checks, retained pause ownership and terminal cleanup; callee directive scopes
  and native waits remain deferred.
- Add 149 regressions, three standalone examples and a linked directive-lock
  project. Update reports, public guides and remaining-support inventory:
  all 334 audited built-in names now have a registered Pythonic form, with
  overload and native behavior restrictions still explicit.

## 26.1028.202845 - 2026-10-28

- Preserve missing scalar leaves in Pythonic resource-free ARRAY, STRUCTURE,
  built-in record and JOINTPOS copies, private arguments and function results.
  Validate complete storage/schema and known contents before publishing outputs;
  retain scalar-read, geometry/kinematics/vision and internal strict guards.
- Add bounded PASSALL ASCII STRING fields and printable keyboard record
  delimiters, with explicit control-byte mappings, atomic output, retained pending
  prefixes, shared-pane arbitration and ordinary cooperative cleanup.
- Route COPY_FILE/DELETE_FILE/RENAME_FILE/FILE_LIST for explicit plain PIP names.
  Cross-backend copies use finite closed-file snapshots, configured capacities,
  ordinary quota/path checks and atomic destination replacement without ring loss.
- Add 160 regressions, three standalone examples and a linked partial-value
  project. Preserve historical strict cases and per-feature ledger versions;
  update current reports, README, support guides and semantic notes.

## 26.1028.200539 - 2026-10-28

- Enable cooperative FILE READ with captured destinations/formats. Add typed
  injected-keyboard line reads, editing/echo, buffered suffixes, multirecord
  transactions and cleanup; READ_KB keeps its existing masked-key contract.
- Add opted-in plain-pipe wait/snapshot and overflow attributes, staged text and
  binary reads, snapshot-aware cursor queries and explicit host feeding. Retain
  legacy behavior without attributes and require explicit standalone wait callbacks.
- Distinguish unfinished streaming text from complete invalid fields, including
  tokens, fixed widths, quoted strings and CR. Keep ordinary final-input defaults.
- Expand configured VT trays into supplied cell transforms with independent
  internal IDs, per-cell models/routing/allocation, portable sequence order and
  checked context persistence. Unconfigured trays retain their single-part tags.
- Add 177 regressions, three standalone CLI examples and an input pipeline
  project combining keyboard input, a delayed producer and a waiting pipe reader.
  Refresh README, reports and semantic notes; no native timing, motion or strict
  mode equivalence is claimed.

## 26.1028.194447 - 2026-10-28

- Add FILE_LIST formats 1 through 4 while retaining format 0 backend keys.
  Return stems, extensions, basenames or portable 40-column size records with
  blank timestamps. Validate complete pages before changing names/counts;
  capacity errors now preserve outputs instead of truncating format 0 names.
- Compose complete FTX form fragments through dictionary references, including
  explicit .tree inheritance, shared data/selection indices and root-owned
  attributes. A new tree now remains selectable when its predecessor is collapsed;
  nested groups retain the documented language prohibition.
- Route common and program-qualified wildcard ARRAY shapes in linked projects.
  Add project CLI --array-shape and normalized per-program metadata; preserve
  compiler rank/fixed-size/linkage checks and reject ambiguous/unused shapes.
- Add 101 regressions, two authored CLI examples and a linked ARRAY project.
  Refresh reports, README, support guides and semantic notes. All behavior is
  offline; strict mode, native widgets and controller acceptance remain future work.

## 26.1028.191850 - 2026-10-28

- Add nested and sibling GOTO entry into IF, WHILE, REPEAT and SELECT bodies.
  Direct transfers skip intervening statements and header dispatch, then follow
  the target suffix and normal loop back edges without fabricated initialization.
- Validate entry scope explicitly: retain FOR-body and routine boundaries,
  condition-action restrictions and a USING capture-prefix proof. Entering a
  new capture remains rejected even for identical selected storage.
- Add source/target block paths and entry classification to control-flow reports;
  retain ordinary type checks, budgets, errors, cleanup and pause/resume state.
- Add 54 regressions, two replayable CLI examples and a linked source project;
  refresh README, API/support guides and semantic ledger. Historical strict
  entry restrictions remain unchanged; no native/controller equivalence claim.

## 26.1028.184931 - 2026-10-28

- Enable the existing --help/--context/--state-out argument handling for every
  generated Pythonic script, including pure arithmetic and Cartesian geometry.
  Previously those programs ran a minimal entrypoint that ignored arguments.
- Restore explicit global inputs, preserve supplied banks and save successful
  state consistently; reject unknown flags and invalid context before execution.
- Add nine runtime-only CLI regressions, including saved-state replay, and update
  README and the VECTOR example commands. Legacy strict entrypoints are unchanged.

## 26.1028.183029 - 2026-10-28

- Add pose:VECTOR affine point transforms for POSITION, XYZWPR, XYZWPREXT and
  model-backed JOINTPOS frames, with exact VECTOR results and independent storage.
- Support result fields, routine arguments/returns, named types and array elements;
  retain one-time left-to-right capture, joint conversion records, failure/target
  ordering, ordinary aliases, protected orientations and FOR-effect checks.
- Preserve complete finite pose/vector inputs, proper matrix/CONFIG/external
  metadata validation and existing frame math. Document the explicit point
  interpretation and direction-only subtraction form; VECTOR left frames and
  INV/FRAME vector arguments remain rejected.
- Add 53 regressions, two CLI examples and a linked source project. Refresh README,
  support guides and report policies; native/controller equivalence remains unverified.

## 26.1028.181511 - 2026-10-28

- Add mixed PBR_ALLTYPE backup/clear and manifest-based restore over explicit
  TP and KAREL variable stores, including variable-only ALLTYPE batches.
- Traverse combined supplied dependency graphs with cycles/shared nodes, macro
  exclusions and bounded bridge-edge persistence into fresh contexts.
- Write a versioned .PB manifest with member SHA-256 hashes; preflight complete
  TP/VR/file/quota batches and reject stale, missing or incompatible members
  before committing. Retain existing TP records and overwrite compatible VR data.
- Preserve ordinary aliases, unlisted roots and resources, active-task/timer/
  output guards, protection overlays and direct/transitive/handler FOR checks.
- Add 50 regressions, two replayable CLI examples and a linked source project;
  update README, support guides and semantic policies. Native binaries, physical
  storage, code unloading and strict equivalence remain outside this model.

## 26.1028.175803 - 2026-10-28

- Add twelve VT queue calls over explicit ordered lines/areas: put, duplicate
  detection, get/acknowledge, clear, time/flow estimates, PATH read/write/delete,
  flags and deterministic weighted routing with per-model profiles and bypass.
- Preserve distinct caller work IDs and internal PATH indexes; copy adjusted
  results downstream, reserve allocated registers, support cooperative waits
  and release pending ownership on stop/abort/budget failure.
- Capture typed nullable selectors and sparse input arrays only for declared
  optional parameters. Preserve unknown fields and preallocated PATH tails;
  retain generic initialization, alias and active-FOR guards.
- Persist checked clocks, profiles, nullable results and receipts; reject active
  saves. Document portable statuses, tray/geometry/flow limits and the manual's
  conflicting WRITE_PQ example argument order.
- Add 60 regressions, two CLI examples and a linked VT project. Refresh README
  and support audit: 333 registered inventory names, one unregistered native
  TRANSLATE call; registration does not imply every native form or behavior.

## 26.1028.172050 - 2026-10-28

- Add twelve legacy vision/tracking calls: cooperative queue get/init/reallocate,
  process start/stop flags, explicit area/line/tray IDs and VT_GET_FOUND.
- Preserve allocation receipts and logical encoder triggers, timed arrivals,
  per-queue clocks and pending-register ownership; pause/resume retains the
  request and stop/abort/budget failures release reservations without replay.
- Add supplied point-cloud map acquisition/clearing and a bounded portable
  iRConnect outbox with optional supplied images; no hardware/network effects.
- Keep VT_GET_FOUND's exact 4/10-element outputs and shared result cursor;
  retain native library-wrapper lowering only for the three documented IRVU calls.
- Add 51 regressions, two CLI examples and a linked tracking project. Update
  README/support guides: 321 registered built-in names, 13 remaining.

## 26.1028.165003 - 2026-10-28

- Add ten vision calls for explicit captures/image registers, image-bound finds,
  reader output, view-line PATHs, camera queries, calibration replies and
  headless display/LED state. All 27 modern inventory vision names now have
  registered offline forms; undocumented overloads and native effects stay open.
- Encode supplied grayscale/RGB pixels as PNG/BMP through bounded file backends,
  with busy/quota/path checks and atomic rooted-file replacement.
- Retain once-consumed capture/calibration replies, image ownership/coverage,
  reader/line batches and logical state in context JSON; stage outputs before
  consumption and preserve files/lengths/PATHs on failure.
- Document the three-argument Pythonic V_SAVE_IMREG form and reject unexplained
  compression/iPC overloads. Keep image processing and physical I/O separate.
- Add 58 regressions, two CLI examples and a linked vision-I/O project; update
  README/support guides: 309 registered built-in names, 25 remaining.

## 26.1028.163240 - 2026-10-28

- Let generated CLI numeric-register calls use the explicit numeric bank in
  --context. Keep --registers as an override and share the chosen bank with
  vision/extended services and saved state; absent banks still fail explicitly.
- Add six isolated CLI regressions for combined contexts, READ, overrides,
  shared vision results and saved numeric state.

## 26.1028.162050 - 2026-10-28

- Add 19 offline iRVision calls for supplied completed runs, vision-register
  reads/transfers, result cursors, inspection flags, counts and reference data.
- Add checked sparse XYZWPR/REAL array outputs, detached register values,
  finite X/Y adjustments and calling-root position-register group selection.
- Add CSAPI editing/reset/save, captured test parameters and explicit one-shot
  override bindings; persist unconsumed batches, cursors, edits and history.
- Recognize exact IRVUTILVR wrapper declarations without native library loading;
  retain output/alias/FOR guards and document the NUMSET direction discrepancy.
- Add 55 regressions, two CLI examples and a linked vision project. Update
  README/support guides: 299 registered built-in names, 35 remaining.

## 26.1028.154448 - 2026-10-28

- Add MOTION_CTL and CNCL_STP_MTN over explicit calling-root group ownership,
  plus SET_PERCH with detached checked six-axis references/tolerances.
- Add cooperative scripted RESET with independent acknowledgement/fault results,
  pending-state guards, once-only response consumption and interruption cleanup.
- Add configured MIXBG_RUN/MIXBG_STOP slots for attached cooperative tasks,
  preserving renamed identities and honoring pause masks and terminal states.
- Add explicit OPIN/OPOUT/TPIN/TPOUT Boolean banks, including address zero in
  indirect I/O, metadata, form/table fields and reset fault observations.
- Add 55 regressions, two CLI examples and a linked background project; update
  README/support guides: 280 registered built-in names, 54 remaining.

## 26.1028.151355 - 2026-10-28

- Add DISCTRL_FORM over supplied .form/.endform FTX source, typed scalar/global
  paths and explicit port banks, with USER2 selection and headless windows.
- Add editable/display/selectable items, numeric bounds/retry, strings, program
  names, Boolean/port/simulation and function/subwindow/variable enum choices.
- Add help/function metadata, choice overlays, paging, continuous default items,
  nonnested tree groups, live repainting and robust session/interruption cleanup.
- Accept native enum bell terminators; keep ordinary dictionary rendering guarded
  against form metadata. Add 50 regressions, two CLI examples and a linked project.
- Update README/support guides: 274 registered inventory names, 60 remaining;
  all screen/window/keyboard/dictionary inventory names now have registered forms.

## 26.1028.144536 - 2026-10-28

- Add DISCTRL_LIST resident paging and all three table calls: INIT_TBL, ACT_TBL
  and DISCTRL_TBL, with explicit headless windows and injected key events.
- Add portable COL_DESC_T/XWORK_T records, static array and typed port cells,
  numeric/string/enum/Boolean editing, range/format checks and change grids.
- Add session ownership, cancellation, save guards, cursor preservation and
  conservative indirect-write checks through active FOR scopes.
- Add 56 focused regressions, two CLI examples and a linked project; refresh
  the README and audit 273 registered built-in names with 61 remaining.

## 26.1028.140226 - 2026-10-28

- Add READ_KB, PUSH_KEY_RD and POP_KEY_RD with explicit key events, pane capture,
  masked input, bounded editing/history, cooperative timeouts and suspension tokens.
- Add KB:TPKB and combined WD:name/TPKB text FILEs, echo/no-echo, PASSALL intent,
  ordinary window output, cursor forwarding and explicit lifetime/save guards.
- Add DISCTRL_ALPH plus dictionary-backed DISCTRL_SBMN/DISCTRL_PLMN navigation;
  preserve typed output/counter guards and persist only unconsumed input/history.
- Add 67 regressions, two CLI examples and a linked project; update README and
  audit 269 registered built-in names with 65 remaining.

## 26.1028.133057 - 2026-10-28

- Add all twelve dynamic display initiation/cancellation calls for static scalar
  variables, enum labels and supplied BOOLEAN/INTEGER ports.
- Capture typed read-only storage once; support unknown-value markers, live labels,
  bounded formatting, field padding/clipping and deterministic checkpoint intervals.
- Paint fields atomically without moving FILE cursors; cancel by storage identity,
  restore overlapping survivors and retain cleanup at exhausted display limits.
- Reject active-binding context saves; retain closed logical clock/settings and
  visual state. Add 62 regressions, two CLI examples and a linked project.
- Refresh README/support inventory: 263 registered built-in names, 71 remaining.

## 26.1026.195318 - 2026-10-26

- Add all seven dictionary calls over supplied ASCII text catalogs and persisted
  per-language loaded snapshots, with explicit CHECK_DICT signature compatibility.
- Parse numbered/named elements, automatic numbering, comments, escapes and bounded
  nesting; format static scalar variable paths with widths, precision and reordering.
- Add ARRAY reads with last-row/truncation statuses and atomic window writes with
  cursor positioning, clearing and control tokens; preserve failed-request state.
- Add 63 regressions, two CLI examples and a linked project; refresh README and
  audit 251 registered built-in names with 83 remaining.

## 26.1026.193506 - 2026-10-26

- Add ten offline pendant calls for links, menus, language labels, screens,
  windows, attachments, activation and cursor positioning.
- Add WD:name text FILE output with common/per-handle cursors, wrapping, scrolling,
  screen composition and explicit closed-handle context persistence.
- Support STRING-valued predefined language constants while retaining typed
  argument/output guards and portable status/ID boundaries.
- Add 61 regressions, two CLI examples and a linked project; audit 244 registered
  built-in names with 90 remaining. No GUI or live-controller operations are added.

## 26.1026.185812 - 2026-10-26

- Add CHECK_STACK, SET_DEBUG and SET_DB_EVENT with explicit logical stack costs,
  low-water tracking, per-task enable flags and bounded portable event records.
- Add scripted KCL/KCL_NO_WAIT/KCL_STATUS acceptance and completion, shared busy
  handling, scheduler/standalone waits and terminal-only context persistence.
- Retain accepted commands after caller stop/failure without resubmission; keep
  pending state reviewable and require collection before saving context.
- Add 58 regressions, two CLI examples and one linked project; refresh runtime-only
  distribution checks and audit 234 registered built-in names with 100 remaining.

## 26.1026.182837 - 2026-10-26

- Add PATHDATA as a PATHHEADER compatibility spelling, clause order/whitespace
  flexibility and physical newline reflow with duplicate and dangling-comma guards.
- Add documented DISP_DAT_T data and explicit portable STD_PTH_NODE aliases across
  declarations, arrays, structures, routine interfaces and dynamic CREATE_VAR.
- Canonicalize explicit default nodes to the existing implicit PATH schema; retain
  typed storage, SHORT limits, POSITION protection and context/VR persistence.
- Record clause/type-use provenance and add 51 regressions, two standalone CLI
  examples and a linked project with typed PATH and predefined-record interfaces.

## 26.1026.180251 - 2026-10-26

- Add indexed and grouped USING storage selectors, including index calls and
  supported built-in VECTOR, CONFIG, XYZWPR, XYZWPREXT and POSITION records.
- Capture references once left-to-right at block entry; retain selections across
  index changes, internal jumps and pause/resume, with fresh captures on reentry.
- Freeze enclosing references in condition callbacks; retain source-root effects,
  exact output interfaces and POSITION/CONFIG/active-counter protection.
- Add 51 focused regressions, two standalone CLI examples and one linked project
  combining external types, shared variables and indexed routine parameters.

## 26.1026.174213 - 2026-10-26

- Add complete TYPE name FROM owner definitions for supported aliases, structures,
  arrays and resource schemas; preserve declared owner and physical source metadata.
- Validate linked-project type layouts before global allocation; support self-owned
  declarations and transitive source reexports with missing-owner/schema/cycle errors.
- Retain exact STRING capacities, array identities, nested field order and existing
  variable/routine interface checks without changing persisted storage schemas.
- Add 40 regressions, one standalone CLI example and one linked source project;
  update the README, support guide and remaining-feature inventory.

## 26.1026.170848 - 2026-10-26

- Add portable VR SAVE/LOAD/CLEAR for owned KAREL globals and explicit roots,
  retaining partial/unknown typed data, aggregate aliases and creation metadata.
- Add variable-only recursive backup/clear/restore using archived dependency
  graphs, complete batch preflight and the existing memory/device file policies.
- Add SAVE_DRAM snapshots with persisted offline flash state and explicit guarded
  host restoration; keep native power-up behavior and mixed TP/VR batches deferred.
- Guard status/root overlaps, sparse bindings, callback storage, foreign active
  tasks, timers and metadata; preserve FOR write proof for known TP forms.
- Add 52 regressions and two authored CLI examples; update guides and audit
  228 registered built-in names with 106 still unregistered.

## 26.1026.162834 - 2026-10-26

- Add %INCLUDE expansion for declaration, routine, executable and whole-program
  fragments, with explicit text libraries, ordered directories and device maps.
- Support three nested files, case-insensitive relative lookup, cycle detection,
  bounded snapshots/expansions and source-preserving UTF-8/BOM file reads.
- Record original/expanded/dependency hashes, compact physical source spans and
  enriched source maps; remap compiler/lexer errors to included source locations.
- Protect CLI outputs and project state/trace files from replacing any input or
  hard-link alias; exclude referenced fragments from linked program entries.
- Add 41 regressions, one CLI example and one linked project. Keep routine-local
  TYPE prohibited under documented KAREL rules; built-in counts stay 227/107.

## 26.1026.155345 - 2026-10-26

- Add TP forms of SAVE/LOAD/CLEAR and PROG_BACKUP/PROG_RESTORE/PROG_CLEAR
  using versioned portable archives with positions, headers and TP-local registers.
- Add explicit bounded dependency graphs with cycle-safe recursive traversal,
  kind filters, macro exclusion and detached COPY_TPE graph metadata.
- Preflight full batches over memory/virtual-device files, including shared quota,
  retained garbage, unchanged backups and free-space hints; retain failed batches.
- Guard selected/open/bound/protected/source targets, preserve existing restore
  records and refresh explicit load flags; native PC/VR/IO forms stay unsupported.
- Add 43 regressions and two CLI examples; update guides and audit 227 registered
  built-in names with 107 still unregistered.

## 26.1026.153257 - 2026-10-26

- Add RMCN_ALERT/RMCN_SEND and QUEUE_ATTACH over a bounded offline message
  outbox with explicit defaults, type catalog, priorities and deferred files.
- Validate XML and publication limits before deleting the source XML; preflight
  whole attachment collections, retain current MD files and preserve failures.
- Support exact in-memory/device file backends with busy/access/quota accounting;
  provide detached host collection and explicit opaque ZDT publication.
- Persist checked alerts, XML/opaque bytes, pending selections and monotonic
  sequences; keep SET_VAR behavior and source/counter/reference checks explicit.
- Add 40 regressions and two authored CLI examples; update guides and audit
  221 registered built-in names with 113 still unregistered.

## 26.1026.151124 - 2026-10-26

- Add MSG_CONNECT/MSG_DISCO/MSG_PING over configured offline endpoints, with
  distinct RX/TX buffers, scripted ping results and socket-tag mount forms.
- Route ordinary text/binary FILE I/O to connected endpoints; preserve input
  on failed reads, enforce limits and support explicit host feed/output draining.
- Add PIPE_CONFIG and circular PIP histories with concurrent readers/writers,
  sector bounds, truncation/append modes and retained formatting/CMOS metadata.
- Persist checked socket/pipe state while refusing live FILE saves; protect
  separate plain/DAQ namespaces and preserve existing source/counter guards.
- Add 40 focused regressions and two authored CLI examples; update guides and
  audit 218 registered built-in names with 116 still unregistered.

## 26.1026.143509 - 2026-10-26

- Add ADD_INTPC/ADD_REALPC/ADD_STRINGPC/ADD_BYNAMEPC with documented big-endian
  typed BYTE buffers, explicit string/end markers and atomic cursor updates.
- Add SEND_DATAPC/SEND_EVENTPC over a bounded offline PcExchange outbox, with
  checked typed-prefix sends, fully initialized raw payloads and event bounds.
- Capture send buffers before later output-selector effects; preserve read-only
  effect analysis, reference/counter guards, unknown unused tails and named types.
- Persist checked outbox messages and sequence history; expose detached snapshots
  and host draining without network access, callbacks or automatic delivery.
- Add 40 focused regressions and two authored CLI examples; update guides and
  audit 214 registered built-in names with 120 still unregistered.

## 26.1026.140703 - 2026-10-26

- Add all six DAQ calls over explicit bounded typed acquisition pipes, with
  reference-counted start/stop, forced shutdown, status flags and ring overflow.
- Add binary read-only PIP FILEs, independent consuming stream cursors, frozen
  snapshot views and complete-record reclamation when lagging readers close.
- Stream whole batches through explicit memory, virtual-device or rooted disk
  backends; preserve pipe state on failure and flush partial batches at final stop.
- Persist validated pipe schemas, lifecycle and pending bytes; reject live-reader
  saves, retain current module scope and expose logical FILE names in snapshots.
- Add 40 focused regressions and two authored CLI examples; update guides and
  audit 208 registered built-in names with 126 still unregistered.

## 26.1026.133752 - 2026-10-26

- Add CALL_PROG/CALL_PROGLIN for attached cooperative KAREL main bodies, with
  isolated cursors/stacks, shared globals and caller-root budgets and lifecycle.
- Preserve nested pauses, runtime-selected targets, combined depth guards,
  entry hints, task inspection and linked-routine/caller-parameter scope.
- Add explicit GroupLocks for LOCK_GROUP/UNLOCK_GROUP, including partial
  acquisition, contention, busy labels, task identity and terminal cleanup.
- Persist configured groups/motion labels while refusing live-ownership saves;
  keep compiled/TP execution, native locks and automatic source locks excluded.
- Add 40 focused regressions, two CLI examples and a linked project; update
  documentation and audit 202 registered built-ins with 132 still unregistered.

## 26.1026.131437 - 2026-10-26

- Add CREATE_VAR over bounded portable data and attached user types, with typed
  context persistence and retained group/DRAM/CMOS intent metadata.
- Add RENAME_VAR and RENAME_VARS for explicit variable roots/namespaces; preserve
  references and caches while protecting compiled identities and system bindings.
- Add BYNAME as a typed routine alias, including linked calls and pause/resume;
  retain exact named types, disjoint entry outputs and indirect FOR/effect guards.
- Normalize current-program variable cache keys, reject duplicate saved bindings,
  add 42 focused regressions and two authored CLI examples; update support docs
  and audit 198 registered built-in names with 136 still unregistered.

## 26.1026.124620 - 2026-10-26

- Add all six device/storage calls over an explicit virtual DeviceFiles backend,
  with mount state, closed-file guards, labels and supplied device information.
- Share ordinary FILE operations with per-volume byte quotas and retained obsolete
  storage; purge reclaims garbage without deleting live files, including MF batches.
- Preflight writes/copies/moves and complete MOVE_FILE batch growth before mutation;
  preserve all format targets on budget failure or newly opened FILE guards.
- Persist virtual contents, mount/read-only flags, labels and reclamation counters
  in device_files JSON; management never targets host drives or DirectoryFiles.
- Add 30 focused regressions and two authored CLI examples; refresh guides and
  audit 194 registered built-in names with 140 still unregistered.

## 26.1026.121648 - 2026-10-26

- Add all five XML input calls with checked registered-tag events, attribute and
  text chunks, continuations, scan limits and atomic flat structure field updates.
- Bound ASCII XML parsing over explicit text RO FILE backends; reject DTD/entity
  declarations, malformed data, output aliases and indirect FOR-counter writes.
- Preserve live scanning across pause, release it on close/reopen and retain
  complete output/cursor state for capacity retries; omit scanners from JSON.
- Add GET_PORT_ATR/SET_PORT_ATR with an explicit persisted SerialPorts bank,
  seven checked attributes and portable constants, independent of physical I/O.
- Add 39 focused regressions, two authored examples and runtime-only dependency
  coverage; refresh guides and audit 188 registered built-in names, 146 remaining.

## 26.1024.153206 - 2026-10-24

- Accept nine additional checked source directives; apply DEFGROUP to caller-root
  defaults and CRTDEVICE labels to omitted-file READ/WRITE requests.
- Expose detached source settings for storage, locks, periodic-delay and stack
  intent without adding native side effects or clearing restored values.
- Make ordinary position-register calls honor the calling root's default group
  when omitted, consistently with TP register and robot-context operations.
- Add portable NODE_SIZE and staged INTSCT_VL_PL over documented structural PATH
  data, preserving model IDs, projected polarity and explicit frame/group metadata.
- Add 35 regressions and two authored CLI examples; refresh guides and the gap
  inventory to 181 registered built-in names with 153 still unregistered.

## 26.1024.151618 - 2026-10-24

- Add all twelve TP caller-local numeric, string, grouped position, frame and
  representation APIs with explicit KAREL-root to TP-program bindings.
- Keep local banks independent from global registers, program points and call
  parameters; preserve linked-root scope, external axes and exact joint widths.
- Persist limits, bindings and typed values; deep-copy local banks with programs
  while retaining caller associations and values across task lifecycle changes.
- Apply foreign TP handle rejection, selected numeric outputs, complete string
  destination checks, optional groups and retained failure/counter protections.
- Add an all-call CLI example and 32 regressions, refresh public guides and audit
  the inventory to 179 registered built-in names with 155 still unregistered.

## 26.1024.144946 - 2026-10-24

- Add 17 TP program management, position, frame/type and comment calls over an
  explicit shared TeachPrograms logical store, with bounded typed JSON data.
- Apply root-owned access/reject handles, independent copies, selected/open
  guards, retained pause state and automatic cleanup on terminal execution.
- Preserve grouped Cartesian/joint data, external axes, frame/tool identifiers,
  comment capacity rules and one-based opaque instruction deletion.
- Integrate program listing, load status and four writable header fields; retain
  native TP formats, execution, embedded registers and motion as explicit gaps.
- Add an authored all-call CLI example, saved-context replay, runtime-only
  dependency checks and access/lifecycle/metadata/serialization regressions.

## 26.1024.141821 - 2026-10-24

- Add SET_TSK_ATTR with nine checked task settings and seven source directives
  for priority, slices, request masks and readable capability flags.
- Apply stable priority ordering and bounded checkpoint budgets in cooperative
  rounds while retaining virtual time, task IDs, rename state and step limits.
- Distinguish command/error/explicit pendant and shift requests; retain bare
  PAUSE/ABORT, runtime failures, pending-request and error-history behavior.
- Add bounded caller-rooted source tracing, detached host observations and atomic
  project CLI --trace-out export, including partial traces on failures.
- Add a linked policy example and scheduling, mask, source, tracing and CLI
  regressions; refresh the remaining-support inventory and current guides.

## 26.1024.135943 - 2026-10-24

- Publish a comprehensive remaining-support inventory, including every audited
  unimplemented built-in and partial language/service boundaries.
- Add SET_TSK_NAME and host rename APIs with stable task numbers, caller-rooted
  self lookup, collision preflight and preserved module/linkage identity.
- Retain paused/waiting execution, deadlines, metadata and failure records across
  scheduler renames, including changes during the current cooperative round.
- Add an authored CLI project and registry, linked-call, scheduler, argument-order
  and counter-protection regressions.

## 26.1024.133929 - 2026-10-24

- Add CHECK_EPOS with complete Cartesian operands, explicit frame/tool values,
  optional groups and portable success/failure statuses over supplied models.
- Provide a synchronous check_position callback and check_pose host API; loaded
  DH contexts restore framed reachability with limits and external-axis checks.
- Preserve source operands, current robot state, group selection, status outputs
  and active FOR counters; reject asynchronous or non-Boolean adapter results.
- Add an authored grouped/external-axis CLI example and focused mathematical,
  callback, persistence, source-order and linked-root regressions.

## 26.1023.152301 - 2026-10-23

- Add ERR_DATA queries over shared offline error history: oldest/next traversal,
  latest-record MAXINT selector, output preflight and retained notification cursors.
- Preserve optional error/cause text and packed timestamps in JSON history;
  source error posting samples an explicitly supplied calendar when available.
- Keep ordinary MAXINT storage guarded, reject sequence exhaustion before append,
  and document missing messages, unknown time and native log-timing boundaries.
- Add authored CLI execution, handler, persistence and output-protection checks.

## 26.1023.140206 - 2026-10-23

- Use the supplied transparent icon artwork in the workbench header and window
  icon, with eight original sizes from 16 to 256 pixels and Windows taskbar identity.
- Package the PNG assets unchanged in wheels and source distributions; retain
  image references and apply the default icon to future application windows.
- Add headless resource/window-wiring checks and a narrowly hashed binary-artwork
  exception to repository validation; routine checks continue to open no windows.

## 26.1023.134348 - 2026-10-23

- Add numeric and position register receive/send between explicit local/peer
  banks, with value/comment options, explicit groups and RPREG/RPOSREG aliases.
- Preserve numeric kinds, Cartesian/joint representations and external axes;
  snapshot and preflight selected values/comments before publishing transfers.
- Add authored CLI execution, persistence, copy isolation, malformed-source,
  destination-preflight and counter-protection regressions.
- Make native GUI/editor tests opt-in and move desktop CI to a manual workflow.
  Routine conversion tests and package acceptance open no windows.

## 26.1023.132259 - 2026-10-23

- Add 17 RGET/RSET procedures over explicit PeerBanks for numeric/string
  registers, register/port comments, port values and BOOLEAN simulation queries.
- Preserve numeric kinds, selected outputs, bank capacities, ordinary port rules
  and argument/counter protections; require each peer's own banks/type codes.
- Persist detached peer snapshots and completed updates without networking,
  controller discovery or local-bank fallback. Document manual signature conflicts.
- Add an authored example covering all remote procedures, fresh CLI execution,
  linked-source sharing, isolation, failure guards and runtime-only delivery checks.

## 26.1023.130323 - 2026-10-23

- Add LOAD_STATUS for attached Programs and explicit load snapshots, counting
  any known global content including partial aggregates and imported references.
- Add GET_ATTR_PRG with selected outputs, portable AT/PT constants, derived
  identity/type/comment and explicit metadata for sizes/times/task settings.
- Add SET_ATTR_PRG for owner, comment, source name and source version; persist
  checked metadata and block writes to active/paused Programs and linked frames.
- Track plain run activity through failure cleanup and reject recursive driving.
  Add authored CLI execution, runtime-only packaging and metadata regressions.

## 26.1023.123045 - 2026-10-23

- Add CNV_CNF_STRG with status output and optional caller-rooted group selection.
  Explicit ConfigTextFormats profiles select flags and turns; persist them in
  ExecutionContext JSON without inferring native robot masks.
- Preserve complete CONFIG capture, source-order evaluation, output capacity and
  counter protections; add an authored example and CLI execution checks.
- Protect CLI source/output/report hard-link aliases and reject symbolic-link
  outputs. Share source protection and complete-file replacement with the GUI;
  failed forced replacement retains the previous output.
- Add subprocess CLI regressions for translation, generated-script execution,
  report hashes, exit codes, source preservation and operation without GUI imports.

## 26.1023.115555 - 2026-10-23

- Add line numbers, bounded KAREL/Python syntax coloring, cursor position,
  Go to Line and font zoom to the desktop workbench.
- Add literal Find/Replace with case selection, forward/backward wrapping and
  search across source, Python and report views. Source replacements support
  grouped Undo/Redo and check the UTF-8 size limit before editing.
- Navigate both ways between source statements and generated Python using exact
  compiler source-map entries; leave unmapped generated scaffolding explicit.
- Preserve Unicode match boundaries and prioritize application shortcuts over
  native text navigation bindings. Add native editor and headless helper checks.
- Match literal queries in Python to avoid native multi-line Unicode search
  crashes on Linux Tk builds; keep Find and Replace All case rules consistent.

## 26.1023.110723 - 2026-10-23

- Add a Tkinter desktop workbench and karel2py-gui windowed launcher, with the
  timestamp version in the title bar, header and About dialog.
- Open/edit/save KAREL sources, validate or translate in a background worker,
  review generated Python and located diagnostics, and export Python/JSON.
- Check linked-project construction without running source bodies; share the
  existing translator, linkage and literal ARRAY-shape parsing behavior.
- Invalidate results after edits/options changes, protect source aliases during
  export, confirm unsaved/overwrite choices and detect external source edits.
- Add headless document/export tests and native Tk workflow tests, with explicit
  display requirements and virtual-display coverage on Linux CI.

## 26.1022.232239 - 2026-10-22

- Switch release versions to fixed UTC build timestamps in YY.MMDD.HHmmss format.
  Preserve historical feature/release versions in their original documentation.
- Display the version in translator and linked-project command banners and help;
  add --version to the linked-project command. Keep banners on stderr so stdout
  summaries and JSON remain parseable.
- Read package version metadata from karel2py.__version__ as the single source.

## 0.101.0 - 2026-10-22

- Add GET_PORT_ASG, SET_PORT_ASG, GET_PORT_MOD, SET_PORT_MOD and IO_MOD_TYPE
  over explicit PortBank topology, physical capacities and module metadata.
- Validate complete assignment spans before staging: direction-compatible
  BOOLEAN batches of 1..8 points, group widths of 1..32 and analog single points.
  Bound mode masks and require valid odd BOOLEAN output pairs for complementary mode.
- Keep active and pending settings separate. SET stages and GET reads active
  settings; the host's apply_configuration applies all pending rows. Task POWERUP
  notifications do not apply shared I/O settings.
- Persist active/pending configuration with detached snapshots. Preserve logical
  values, simulation/comments and pulse ownership/deadlines independently;
  configuration does not simulate physical wiring, inversion or complementary signals.
- Add 55 tests, two runnable examples, documented configuration/status policies,
  runtime-only and installed-package checks. Native enums/alarms, physical signal
  adapters, controller acceptance and strict mode remain future work.

## 0.100.0 - 2026-10-22

- Add CHECK_NAME with a documented portable base-name grammar and status 0/2;
  no file backend or existence lookup is required.
- Add MOVE_FILE for closed RD/FR files over explicit MemoryFiles namespaces or
  mapped DirectoryFiles roots. Support case-insensitive star filename/type
  patterns, device-root separators and literal nonrecursive subdirectories.
- Preflight complete batches for rooted paths, busy handles, destination/case/
  alias collisions, duplicate targets, size and 32767-file limits. Preserve
  exact bytes and filename case, and refresh moved directory cache data.
- Move synchronously in sorted order with normal budget checks. Late OS, status
  or budget failures retain completed per-file moves without automatic retry or
  rollback; directory roots/mappings remain explicit host configuration.
- Add 45 tests, two runnable examples, installed/runtime-only checks and public
  selection/status/failure policies. Native name/flash behavior and strict mode
  remain future work.

## 0.99.0 - 2026-10-22

- Allow whole QUEUE_TYPE logical values through GET_VAR/SET_VAR. Copy FIFO
  order, sequence gaps/counter and initialization state using the checked
  collection codec; retain receiver object identity with independent entries.
- Release the receiver's old buffer binding without synchronizing any ARRAY.
  Its next queue operation binds an adequate explicit INTEGER ARRAY; normal
  capacity/identity guards then apply. Self-copy also releases binding.
- Snapshot SET queues before later selectors and GET queues after selectors.
  Copy an uninitialized queue with portable status 12311; type mismatch writes
  status 3 only. Validate both sides before publishing state or cache outputs.
- Accept detached queue snapshots in VariableStore.define and retain typed
  save/load continuation. Reject malformed queue/buffer state, embedded resources
  and whole FILE/PATH transfers; ordinary resource value interfaces stay guarded.
- Add 44 tests, two runnable examples and documented source/ownership/status
  policies. Native copy semantics and strict mode remain future work.

## 0.98.0 - 2026-10-22

- Extend GET_VAR/SET_VAR to same-rank ARRAY prefix transfers across different
  extents and outer identities. Preserve receiver tails, retain terminal type
  checks and truncate STRING elements to receiver capacity.
- Capture typed SET sources once before later selectors, including missing
  references. Propagate partial record/joint/ARRAY data with status 12311;
  preserve unknown BYTE contents distinctly and check types before clearing.
- Prepare complete replacements before writes; retain exact/disjoint/protected
  output guards, earlier argument effects and stable cache IDs on success.
  Incompatible GET/SET types or ARRAY ranks return status 3 without data changes.
- Fix nested multidimensional ARRAY state reloads while retaining existing flat
  configurations. Preserve protected POSITION orientation children on restore.
- Add 70 tests, two runnable examples, portable/installed-package checks and
  public transfer policies. Ordinary assignment/routine type rules remain;
  strict mode and native/controller equivalence remain future work.

## 0.97.0 - 2026-10-22

- Include PATH and QUEUE_TYPE globals and explicit bindings in typed context
  snapshots. Preserve nominal PATH schemas, headers, node order, partial data
  and unknown BYTE markers; preserve queue FIFO order, sequence IDs and counter.
- Restore queues without their former buffer reference/capacity; the first
  explicitly supplied queue-operation ARRAY binds when it can hold the saved
  entries. Retain within-run buffer identity and deliberate INIT_QUEUE reset.
- Validate schemas, host shapes, known values, capacities, CONFIG domains and
  canonical markers before state-file writes. Keep FILE handles, native layouts
  and task checkpoints outside snapshots.
- Add 54 tests, two runnable examples, installed/runtime-only verification and
  documented portable state/rebinding policies. Strict mode remains future work.

## 0.96.0 - 2026-10-22

- Extend Pythonic UNPOS to pose values, POSITION/XYZWPREXT, constructors, geometry
  and typed routine/service results; decompose JOINTPOS through existing supplied
  forward kinematics and selected root group/frame/tool.
- Capture and validate the source before output selectors, permit source/output
  aliases through an independent snapshot and retain exact, protected, disjoint
  output guards. Preserve direct XYZWPR/XYZWPREXT components; POSITION uses the
  established matrix/Euler convention. Validate external fields without adding
  external-axis outputs or changing robot snapshots.
- Support bare and zero-argument CURPOS/CURJPOS with both masks discarded,
  preserving declared-name priorities and explicit mask/group forms.
- Add 54 tests, two examples, policies and runtime-only coverage. Preserve the
  conservative strict compiler/runtime contract and document Pythonic choices.

## 0.95.0 - 2026-10-22

- Add PROG_LIST over attached KAREL Programs and explicit ProgramCatalog metadata
  with all six program types, type filters, star patterns, sorted bounded pages,
  checked name/type formats and optional Pythonic cursor pagination.
- Preserve complete output batches on capacity/option failures, clear unused
  slots on success and persist explicit catalog metadata without loading code
  or inferring program identities from files, variable bindings or callbacks.
- Add 48 tests, two examples, report policies and runtime-only coverage. Document
  the manual syntax/table discrepancy and portable directory/index choices;
  retain older minimal runtime bundles. Strict mode remains future work.

## 0.94.0 - 2026-10-22

- Accept JOINTPOS operands in colon, INV, FRAME, MIRROR, APPROACH, ORIENT and
  approximate comparison through supplied forward kinematics and selected
  root-task group/frame/tool. Joint frame results use Cartesian XYZWPREXT.
- Snapshot and convert each joint once before later operands/arguments or target
  selectors; retain exact interfaces, limits/padding, external metadata rules,
  explicit tolerances and sticky abort without changing current robot state.
- Add source/report policies, transitive service-effect reporting, 50 tests,
  two modeled examples and runtime-only coverage. Document portable result/context
  choices and retained native/strict boundaries.

## 0.93.0 - 2026-10-22

- Add VAR_INFO over explicit static globals, fields, ARRAY elements and PATH
  nodes/headers: canonical types/codes, logical dimensions, STRING capacity and
  read-only initialization metadata with documented aggregate/resource choices.
- Add VAR_LIST with case-insensitive star filters, canonical type selection,
  sorted pagination, four formats and capacity checks. Keep output batches atomic
  on portable status failures and preserve source initialization and protection.
- Add source/report policies, 63 tests, two examples, runtime-only coverage and
  documented native-evidence boundaries. Strict mode remains future work.

## 0.92.0 - 2026-10-22

- Add read-only whole CONFIG, VECTOR, POSITION, XYZWPR and XYZWPREXT UNINIT
  queries. Any missing leaf or complete nested record returns TRUE, with checked
  schemas and known scalar values; geometry validity remains a separate check.
- Support record fields, individual ARRAY elements and parenthesized storage;
  evaluate computed selectors once. Retain scalar/joint behavior, copy guards,
  BYTE distinction and whole ARRAY/PATH/user STRUCTURE/resource exclusions.
- Add source-located report facts, 36 tests, two examples, runtime-only coverage
  and documentation of the portable partial-record choice. Strict remains future.

## 0.91.0 - 2026-10-22

- Add PULSE DOUT statements and handler actions with checked INTEGER operands,
  eight-millisecond duration rounding, blocking waits and NOWAIT deadlines.
- Integrate host polling, port reads/snapshots and scheduler virtual time; drain
  pending pulses after task completion/pause. Linked pulses belong to the caller.
- Preserve terminal output state, reject overlapping pulses and cancel deadlines
  on successful writes. Keep pending work out of serialized context values.
- Add 42 tests, two root examples, a linked pulse project, runtime-only coverage
  and documented portable timing/lifecycle choices. Strict/native work remains future.

## 0.90.0 - 2026-10-22

- Add JOINTPOS to/from POSITION, XYZWPR and XYZWPREXT whole assignments through
  supplied robot adapters/models, selected frame/tool and calling task group.
- Reuse explicit kinematic checks, padding and limits. Inverse assignments require
  supplied current joints as seed; source CONFIG/external metadata flows through.
- Preserve destinations on failure, detach values before target selectors, retain
  sticky abort and exact routine/RETURN/whole-array interfaces. Add source-located
  service/report records, 37 tests, two examples and runtime-only coverage.
- Document portable context/seed choices; strict/native behavior remains future.

## 0.89.0 - 2026-10-22

- Add COMPARE_FILE over memory and rooted directory backends: ASCII differing
  records or binary first-difference offsets, with bounded JSON reports written
  through existing FILE cursor, append, terminator and flush semantics.
- Add PRINT_FILE through the WRITE recorder/callback, preserving ASCII bytes
  in bounded synchronous chunks. Validate before output; retain completed effects
  on callback failure, budget exhaustion or abort.
- Add closed named-file reads, fresh directory input, busy-file alias checks,
  40 authored tests, two runnable examples and runtime-only portability checks.
- Document portable statuses, comparison/report choices and native boundaries;
  strict mode remains a future milestone.

## 0.88.0 - 2026-10-22

- Add GET_TSK_INFO over explicit task registries and schedulers, including
  directional name/number lookup and selected INTEGER/STRING output preservation.
- Expose live task/program states, active module/routine, latest checkpoint,
  logical frame count and scheduler quantum. Keep linked callers and concurrent
  library stacks separate; clean inspection frames on return, stop and failure.
- Accept explicit informational metadata for the other documented attributes.
  Publish portable TSK_/PG_ identifiers and additional existing-runtime states.
- Add 40 integration tests, a runtime-only check, a two-task example project,
  report policy and manual-backed semantic notes. Strict/native behavior remains future.

## 0.87.0 - 2026-10-22

- Add GET_TIME and SET_TIME on an explicit CalendarClock, frozen or advanced by a
  supplied elapsed-microsecond callback. Reuse packed calendar conversion helpers;
  zero sets are no-ops and no operating-system clock is changed.
- Preserve complete datetime microseconds in snapshots and restore frozen clocks.
  Validate samples, backward observations and calendar bounds before output/anchor
  changes; retain shared linked context and ordinary output/counter protections.
- Add two authored examples, 45 integration tests, runtime-only portability checks,
  report policy and manual-backed semantic notes. Strict mode remains future work.

## 0.86.0 - 2026-10-22

- Add POS_REG_TYPE with stored representation/axis reporting and optional group
  selection rooted in the caller, including linked routines. Share optional-middle
  argument mapping with routine and handler write analysis.
- Add CLR_POS_REG for one group or all groups, retaining other register values,
  comments and independent copies; valid absent clearing is idempotent.
- Add CLR_PORT_SIM for logical flags, retaining last supplied values/comments
  while restoring ordinary input-write restrictions. Existing JSON persists results.
- Add two authored examples, 37 integration tests, report policy and source-backed
  semantic notes. Native hardware modes, alarms and strict remain future work.

## 0.85.0 - 2026-10-22

- Accept exact model/limit width or JOINTPOS9 with zero-only unused slots across
  forward/inverse conversion and joint range checks. Reject discarded nonzero,
  partial or invalid axes. Model inverse outputs support model width or nine slots.
- Pad narrow joint-register reads without changing stored representation, so
  current queries, registers, conversion and range checks work together.
- Persist explicit limits-only contexts and latest valid model frame/tool maps,
  removals and selections. Reachability follows current selections, and linked
  conversions/range checks use the caller's group consistently.
- Add two authored examples, 33 integration tests, report policy and semantic
  notes. Native unused-axis encoding, physical motion and strict remain future.

## 0.84.0 - 2026-10-22

- Add RobotState with complete supplied pose/joints, defensive copies, atomic host
  updates and persistence for current snapshots in state-only or modeled groups.
- Add CURPOS and CURJPOS with optional groups, checked mask outputs or literal
  zero discard. CURPOS can use configured DH/frame/tool math; CURJPOS pads unused
  result slots to JOINTPOS9. Current-state math can observe outside-limit joints.
- Add bare/explicit CURR_PROG reporting the executing module as STRING[12], with
  ordinary declaration precedence and linked caller group behavior for queries.
- Reject unconfigured groups in flat contexts and preserve latest state/active
  group during serialization. Keep normal model conversion limit checks.
- Add two authored examples, 41 integration tests, report policy and source-backed
  semantic notes. Strict mode and physical acquisition/motion remain future.

## 0.83.0 - 2026-10-22

- Add indirect port value/comment/simulation procedures with explicit port-type
  mappings, checked scalar conversions and shared direct-port storage. Simulated
  input values can be updated through SET_PORT_VAL; physical modes stay outside.
- Add independent numeric, position and string register comments, constructor
  metadata and JSON persistence without initializing absent register values.
- Add per-task CallParameters and GET_TPE_PRM, selected output preservation,
  missing argument status 17042 and linked caller identity.
- Add three authored examples, 39 integration tests, public API/report policy
  and source-backed semantic notes. Strict and native I/O/TP execution remain future.

## 0.82.0 - 2026-10-22

- Add POST_ERR_L with eleven named portable ERSEV constants, explicit local/global
  task scope, normalized offline effects and persistent source/severity metadata.
- Deliver named/numeric pause and abort requests through target checkpoints,
  including paused ABORT handlers and linked caller identity. Intentional child
  ABORT/STOP in synchronous TaskRegistry calls returns control to the caller;
  runtime failures still propagate. Final CONTINUE notifies handlers.
- Implement ATR_FIELD capacity-sized STRING reads, custom ASCII EOL input and
  exact byte cursors across mixed newlines. Failed text transfers preserve all
  targets and the cursor; binary and write field conventions remain unchanged.
- Add two authored examples, 43 integration tests and public semantic boundaries.
  Native severity encodings, physical motion/servo effects and strict remain future.

## 0.81.0 - 2026-10-22

- Add explicit FIFO counting semaphores, POST/CLEAR/COUNT/PEND procedures,
  semaphore conditions and SIGNAL, timed/indefinite waits and cancellation cleanup.
- Add POST_ERR, scoped bounded error history, ERROR/wildcard conditions and
  NOMESSAGE/NOPAUSE/NOABORT handler actions. Invalid runtime values still fail
  after notifying handlers with a documented portable error category.
- Add explicit POWERUP continuation for live paused Programs/scheduled tasks,
  shared pending control requests across library calls and EVAL action capture.
- Scan after final signal statements, wake delayed tasks for pending aborts,
  preserve semaphore reservations and reject persistence of active waits.
- Add authored notification examples, integration regressions and source-backed
  semantic notes. Native priorities, motion, POST_ERR_L and strict remain future.

## 0.80.0 - 2026-10-22

- Add typed JSON save/load for service banks and attached program globals, with
  partial initialization and explicit system/foreign variable namespaces.
- Add caller-rooted DirectoryFiles, atomic close/flush, file management/listing,
  reverse byte order and ASCII EOL. Correct ATR_IA to interactive flushing;
  use ATR_UF for binary fields. Existing RB/WB modes continue to work.
- Add deterministic cooperative scheduling with virtual time, parked delays,
  EVENT signals, port edges, EVAL capture, scan intervals and local lifetimes.
- Add typed source-project linkage, shared FROM globals and independent stacks
  for concurrent library calls, with caller budgets and sticky abort cleanup.
- Add configurable standard-DH kinematics, bounded numerical IK/reachability,
  external kinematic joints, groups/frames/tools and extended-pose tolerances.
- Add authored programs, a three-module project, public setup/mapping guide and
  integration regressions. Keep strict mode and native behavior gaps explicit.

## 0.79.0 - 2026-10-22

- Add explicit offline string/position registers, digital/group/analog ports,
  GET_VAR/SET_VAR and shared checked service context.
- Add in-memory text/binary FILE transfers, cursor/status procedures, typed PATH
  nodes/headers and copies, and initialized FIFO QUEUE_TYPE operations.
- Add cooperative handlers with multiple WHEN clauses, connected timers, retained
  pause/resume frames, terminal task stop, explicit task registry and external
  Python routine bindings. `--cooperative` also enables host control.
- Add MIRROR, XYZWPREXT frame/conversion metadata and explicit robot-model
  conversion/reachability adapters. No robot model or native behavior is inferred.
- Add authored examples, service equivalence matrix, semantic evidence, portable
  distribution checks and integration regressions. Preserve the strict milestone.

## 0.78.0 - 2026-10-21

- Add Pythonic GET_REG, SET_INT_REG and SET_REAL_REG on an explicit in-memory
  NumericRegisters bank. Preserve INTEGER/REAL kinds, selected-output behavior,
  unused output state, shared bank ownership and portable missing/range statuses.
- Add generated-script JSON context, defensive value-free operation records,
  transitive read/write effects and source-located reports. Check all output types
  and aliases before bank access, retain source order, prior effects, FOR guards
  and cleanup, and preserve user routines. Add an authored example, guide and
  bank/ownership/CLI regressions. Real controller access and native status/count
  equivalence remain unsupported; strict is future work.

## 0.77.0 - 2026-10-21

- Add Pythonic GET_USEC_TIM and GET_USEC_SUB for host elapsed time, with a
  documented two-minute counter ring and optional synchronous clock injection.
  Accept unshadowed bare clock syntax and preserve user routines/declarations.
- Add defensive clock observations, transitive routine effects and source-located
  timer reports. Preserve short circuiting, source order, pending assignments,
  step/FOR guards, sticky ABORT and frame cleanup on clock failures. Include
  rollover, adapter and ownership checks, an authored example and a guide.
  Native timing/encoding and calendar clock access remain unsupported; strict
  remains future work.

## 0.76.0 - 2026-10-21

- Add Pythonic CNV_STR_TIME and CNV_TIME_STR for supplied packed date/time data,
  using documented bit fields, Gregorian calendar checks, two-second precision
  and signed 32-bit patterns. Parse optional seconds and write zero for invalid
  text; emit complete fixed English text with checked output capacity.
- Preserve argument order, prior effects, output state on errors, internal routine
  precedence, transitive FOR protections and frame cleanup. Add independent bit
  pattern checks, an authored example, a guide and explicit report policies.
  Clock access and native equivalence remain unsupported; strict is future work.

## 0.75.0 - 2026-10-21

- Add Pythonic WAIT FOR on supported BOOLEAN expressions, including internal
  function results and ordinary short-circuit operators. Recheck until true,
  yield through the existing sleeper with zero seconds after false checks and
  apply the normal step budget even to a constant-false wait.
- Preserve condition/callback effects, transitive host-delay reports, source
  diagnostics, FOR protections, sticky ABORT and frame cleanup. Add polling,
  typed-input, error and ownership regressions, an authored example and a guide.
  Native event/handler syntax and controller scheduling remain unsupported;
  strict remains future work.

## 0.74.0 - 2026-10-21

- Add Pythonic approximate POSITION/XYZWPR comparison (`>=<`) with explicit
  per-instance location/angle tolerances and CONFIG checking. Use Euclidean
  distance and shortest rotation angle with stable behavior near zero/180 degrees.
- Add required context flags to generated scripts and a read-only defensive
  tolerance tuple. Capture complete operands before later effects, retain existing
  failure/FOR protections and keep exact/ordered pose relations blocked.
- Add independent quaternion, context, effect and CLI checks, an authored example,
  documentation and report policies. Strict remains future work; native tolerance
  metrics and controller acceptance remain unverified.

## 0.73.0 - 2026-10-21

- Add Pythonic APPROACH and ORIENT axis queries on POSITION and XYZWPR, returning
  independent writable VECTOR copies of positive Z and Y. Use POSITION columns
  directly and the existing portable rotation convention for XYZWPR.
- Require complete checked poses, retain protected source orientation, capture
  once before later effects and preserve user routines with the same names. Add
  source-located query reports, independent quaternion and ownership checks, an
  authored offset example, a guide and semantic notes. Strict remains future work;
  these checks establish offline behavior, without native/controller acceptance.

## 0.72.0 - 2026-10-21

- Add Pythonic POSITION and mixed POSITION/XYZWPR operands to colon, INV and
  FRAME. INV preserves its operand representation; colon and FRAME return
  POSITION when any input is POSITION, retaining XYZWPR-only results.
- Calculate POSITION results directly as checked matrices with protected
  orientation columns and independent location/CONFIG data. Capture and validate
  each operand before later effects; retain exact routine interfaces and guards.
- Add independent quaternion, evaluation-order and ownership checks, a complete
  authored example, a geometry guide and explicit report policies. These establish
  offline behavior; strict mode and native/controller acceptance remain future work.

## 0.71.0 - 2026-10-21

- Add Pythonic whole-value POSITION/XYZWPR assignment conversion, initializing
  protected matrix columns from explicit XYZWPR and extracting canonical Euler
  values from complete proper POSITION matrices. Copy location/CONFIG data and
  retain read-only orientation, independent values and stable target storage.
- Validate finite complete shapes, unit/orthogonal columns and determinant +1
  with an explicit 1e-9 tolerance. Convert before destination evaluation; retain
  prior effects, skip target effects on failure and preserve FOR/frame cleanup.
  Add source-located conversion entries and a current conversion policy.
- Add 47 regressions, independent quaternion checks, an authored conversion/copy
  example, runtime-only portability and a representation guide. Routine interfaces,
  whole arrays, geometry operands and other positional types retain their checks.
  Strict remains future work; no native/controller or kinematic equivalence claim.

## 0.70.0 - 2026-10-21

- Add Pythonic FRAME with three or four complete XYZWPR points, right-handed
  orthogonal axes, checked 10 mm spacing and optional fourth origin/CONFIG.
  Use stable norms and the existing portable Euler convention; reject degenerate
  or non-finite geometry with source-located offline errors.
- Capture each complete argument before later effects and copy result CONFIG.
  Preserve internal FRAME routines, ordinary names, private result fields,
  arrays/structures, RETURN, stable references and FOR/cleanup protections.
  Extend frame reports with constructor arity and selected origin.
- Add 45 regressions, independent quaternion basis checks, an authored
  construction/transform example, runtime-only portability and a construction
  guide. Other positional/VECTOR inputs and native/controller behavior remain
  unsupported; strict remains future work.

## 0.69.0 - 2026-10-21

- Add Pythonic XYZWPR colon composition and INV inversion using explicit portable
  Z-Y-X rigid transforms, canonical Euler angles and a bounded gimbal-lock policy.
  Copy right CONFIG on composition and input CONFIG on inversion without solving
  robot configuration. Retain internal INV routines and ordinary declarations.
- Capture complete operands once in source order; preserve independent results,
  stable destination storage, field/array/value/RETURN composition, FOR effect
  checks, failure preservation and cleanup. Add source-located frame reports.
- Add 53 regressions, independent quaternion checks, an authored round-trip example,
  runtime-only portability and a transform guide. Other positional/VECTOR operands,
  external axes, implicit frame discovery and kinematics remain blocked. Strict
  remains future work; no native Euler/configuration or controller claim.

## 0.68.0 - 2026-10-21

- Accept Pythonic ENVIRONMENT, COMMENT and ALPHABETIZE as syntax-checked metadata,
  retaining NOLOCKGROUP. Preserve raw/source-located and decoded report entries,
  environment requirements and generated Program.source_directives tuple pairs.
- Scan directive quotes before recognizing trailing comments or continuations.
  Preserve literal ampersands, comment markers and doubled apostrophes; enforce
  COMMENT's length/header rules and explicit duplicate/name/form guards.
- Add 49 regressions, an authored helper/output example, runtime-only portability
  and a directive guide. No implicit environment definitions, extra calls,
  controller attributes or offline storage reordering. Runtime directives remain
  blocked; strict remains future work.

## 0.67.0 - 2026-10-21

- Add Pythonic CNV_STR_CONF/CNV_CONF_STR fallbacks with portable CONFIG flag/turn
  grammar and complete canonical text. Preserve explicit user routines, source
  order, concrete capacities, stable aggregate storage and both output effects.
- Parse success writes status zero; portable invalid-text status one preserves
  CONFIG. Guard failures raise before conversion writes. Formatting snapshots
  initialized CONFIG before target effects and rejects insufficient capacity
  without truncation. Retain overlap, FOR, type, field and cleanup protections.
- Add 60 regressions, an authored CONFIG/POS example, runtime-only portability,
  reports and a grammar/status guide. Omitted values and nonzero status are
  explicit offline choices; no robot/group mask, native error or controller
  validity is inferred. Strict and group-specific CNV_CNF_STRG remain future work.

## 0.66.0 - 2026-10-21

- Add Pythonic POS(x,y,z,w,p,r,c) construction of fresh XYZWPR values with six
  finite numeric components and a copied complete CONFIG. Retain documented
  coordinate/angle bounds, existing CONFIG checks and explicit robot-validity
  limits. Preserve internal POS routines and ordinary declarations of that name.
- Support routine results/value arguments, arrays, structures and constructor
  fields with chosen left-to-right evaluation, checked copies and failure
  cleanup. Extend constructor receiver type lookup without duplicate call reports;
  preserve POSITION protections and UNPOS's source/output constraints.
- Add source-located constructor reports, current policies, 54 regressions, an
  authored POS/UNPOS example, runtime-only portability and a construction guide.
  Strict remains future work; no implicit geometry, group/frame context or
  robot configuration validity is inferred.

## 0.65.0 - 2026-10-21

- Add Pythonic READ widths, integral bases and quoted STRING input, with up to
  two ordered dynamic INTEGER format expressions per scalar. Capture each target
  once before its formats, validate before later captures and retain concrete
  storage/capacities, nested requests, transitive effects and FOR protections.
- Extend TextInput with exact single-line fields, Python numeric whitespace and
  base grammar, documented BOOLEAN abbreviations and doubled-apostrophe decoding.
  Keep short/malformed fields consumed without later input or response stores;
  preserve metadata preflight, complete-response checks and ordinary cleanup.
- Add optional per-target format metadata without changing plain scalar requests.
  Typed host/JSON responses remain already decoded. Fix multiline CR list items,
  add 59 format regressions, an authored example and a format guide; remove the
  stale example count from the root README. Strict remains future work.

## 0.64.0 - 2026-10-21

- Add runtime.TextInput for explicit ASCII input with persistent line/column/EOF
  observations. Parse checked Python decimal integers/floats, documented BOOLEAN
  tokens and STRING line remainders; preserve storage ranges and capacity limits.
- Support leading/repeated/CR-only READ markers, with optional line_breaks
  metadata and no extra response values. Keep scalar metadata compatible and
  bound the combined scalar/marker count to 1024. Retain target capture, complete
  response validation, prior effects and FOR/frame cleanup.
- Add mutually exclusive generated-script --read-text/--read-values adapters,
  explicit UTF-8 paths with optional BOM and joint-axis context composition.
  Add 62 text/CR regressions, an authored text example with independent fixtures,
  runtime-only portability and a text-input guide. Native parser/status/device
  semantics remain outside this Pythonic contract; strict is future work.

## 0.63.0 - 2026-10-21

- Support Pythonic omitted-file scalar READ through an explicit synchronous
  typed host callback. Capture writable targets once in source order, validate
  the complete response, then assign in destination order; preserve ordinary
  scalar/STRING/narrow checks, captured storage, prior effects and cleanup.
- Add defensive input metadata/outcome observations, source-located input sites
  and transitive input-request/global/formal-write effects. Keep active FOR
  counters, constants, temporary/aggregate targets, CONFIG subfields and
  POSITION orientation writes protected. No implicit stdin or callback retry.
- Add JSON response batches through generated-script --read-values, composing
  with explicit joint-axis context. Add 77 input/CLI regressions, runtime-only
  portability coverage, an authored example with input/trace/output fixtures and
  an input guide. Native file/device parsing, CR, formats, status/error clearing
  and controller input remain outside this offline contract; strict is future work.

## 0.62.0 - 2026-10-21

- Interpret VEC(x,y,z) as a Pythonic expression constructor for fresh checked
  VECTOR values. Support numeric components, function/value composition and
  explicit component access. Preserve existing internal VEC routines and
  ordinary declaration names; explicit internal routines keep precedence.
- Support unary VECTOR plus/minus as independent checked values and same-level
  cross/dot chains with chosen left association and existing precedence.
  Preserve rounded arithmetic, captured operands, initialized finite components,
  intermediate type checks, storage ownership and POSITION protections.
- Add constructor report metadata, current vector policies, 71 execution/runtime
  regressions, an authored example with independent fixtures and a vector guide.
  Preserve conservative constructor/sign/chain guards internally for the future
  strict milestone; no frame transforms, kinematics or native constructor ABI claim.

## 0.61.0 - 2026-10-21

- Support Pythonic transparent TYPE aliases for supported scalars, bounded STRINGs,
  records, joints and prior named types, including chains and routine interfaces.
  Preserve original aggregate identities, component types, dimensions, capacities
  and joint widths; new ARRAY/STRUCTURE definitions remain distinct nominal types.
- Support bounded STRING alias formals with matching-capacity references or
  private writable value copies. Validate initialized ASCII input <=254 characters,
  then truncate to the alias capacity before the routine body; preserve that
  capacity on later writes and report the actual temporary capacity.
- Retain source-located forward/self/cyclic/duplicate checks, storage and ownership
  rules, leaf completeness for aggregate values/results, and BYTE/SHORT element
  and field restrictions. Keep conservative alias rejections internally for the
  future strict milestone. Add an alias guide, 76 execution/runtime regressions and an
  authored example with independent fixtures; no native type ABI/runtime claim.

## 0.60.0 - 2026-10-21

- Support Pythonic nested USING scopes and dotted named STRUCTURE selectors.
  Inner/right-most fields take precedence; unmatched outer fields remain
  available and enclosing bindings are restored after the block. Resolve selector
  lists against enclosing aliases only, without chaining aliases within one list.
- Define field priority over constants in expressions/targets, explicit function
  calls and procedure call context over field names, and bare field priority over
  zero-argument function names. Keep CASE labels compile-time constants.
- Expand aliases to independent absolute paths before type, effect and control-flow
  checks; preserve original storage roots, reference/value behavior and callee
  lexical isolation. Keep indexed/call/grouped selectors, field FOR counters,
  builtin record selectors and unsupported jumps blocked.
- Add parent/depth/selector metadata, 52 execution regressions, an authored example
  with independent fixtures and a USING guide. Preserve conservative checks
  internally for the future strict milestone; no native namespace/lifetime claim.

## 0.59.0 - 2026-10-21

- Permit Pythonic global-counter FOR bodies to call helpers when transitive
  potential global writes exclude active counters. Track global roots through
  recursive calls, writable formal actuals, assignments, FOR initialization and
  built-in outputs; preserve local shadowing and conservative dead-branch checks.
- Permit bare active-counter references to transitively read-only formals.
  Keep writable references blocked; grouped/expression actuals and INTEGER-to-REAL
  forwarding remain independent values. Formal/nonlocal counters in parameterized
  routines still require fresh locals; direct writes and loop jumps remain blocked.
- Clear initialized FOR counters with finally on normal/empty completion,
  RETURN, ABORT, final-bound/body errors, callback failure/interruption and resource
  exhaustion. Capture checked return values first; keep prior non-counter effects.
  Initial-expression/initial-store failures retain prior counter state/effects.
- Add global-write report metadata, current FOR policies, 72 execution/runtime
  regressions, an authored example with independent fixtures and a FOR guide.
  Preserve conservative rejection/error-state tests internally for the future
  strict milestone; no native counter-state, scheduling or runtime-equivalence claim.

## 0.58.0 - 2026-10-21

- Define Pythonic SUB_STR with positive one-based starts, nonnegative counts,
  clipping at the source end and a 254-character result cap before consumption.
  Accept zero counts as initialized empty strings; bound slicing before allocation
  even for MAXINT counts. Smaller destination/result capacities still truncate.
- Define INDEX empty search as position 1, including an empty source, using
  Python find plus the existing one-based offset. Preserve exact case-sensitive
  first matches, zero for absence, ASCII, initialization and character-domain checks.
- Add STRING operation policy metadata and remove superseded public limitations.
  Preserve one-time argument order, earlier effects and assignment destinations
  on failures, and routine cleanup. Retain conservative guards internally for
  the future strict milestone; no native substring/search edge-behavior claim.
- Add 56 execution/runtime regressions, an authored example with independent
  fixtures, runtime portability coverage and a STRING operation guide.

## 0.57.0 - 2026-10-21

- Accept bounded KAREL INTEGER expressions for WRITE widths, alignment, base and
  precision. Evaluate each value, width and second format once in source order;
  validate/render each item before the next, preserving prior effects on failure.
  Include format calls in routine-effect analysis and retain existing FOR guards.
- Add Pythonic quoted STRING escaping and truncation, preserving paired quotes
  and complete doubled-apostrophe escapes. Tiny widths preserve the wrapper;
  zero/large widths use bounded natural length. Keep combined output <=254.
- Support negative CNV_REAL_STR precision for uppercase scientific output with
  Python rounding, preserving caller capacity and blank/asterisk overflow markers.
- Add dynamic format metadata, a public guide, 65 execution/runtime regressions
  and an authored example with independent fixtures. Keep conservative tests
  internally for the future strict milestone; no native formatting equivalence
  claim. Bound oversized INTEGER tokens before Python integer parsing.

## 0.56.0 - 2026-10-21

- Add Pythonic named ARRAY results and anonymous fixed, wildcard or mixed result
  dimensions, including flat matrices and cubes. Resolve fixed sizes from global
  constants and check wildcard sizes against concrete returned storage.
- Preserve exact nominal identity, outer representation, component types,
  initialized leaves and independent RETURN copies. Enforce three logical
  dimensions and the 32767-leaf bound; fail known mismatches during translation
  and generic runtime mismatches before destination assignment.
- Define Pythonic ARRAY_LEN on matrices and nested arrays as the first concrete
  dimension, like Python len, without requiring initialized scalar leaves.
- Add result declaration/RETURN metadata, 89 execution/runtime regressions,
  a complete authored example and a result-shape guide. Retain earlier result-form
  and multidimensional-length rejections internally for the future strict milestone;
  no native compiler, call ABI or controller-runtime equivalence claim.

## 0.55.0 - 2026-10-21

- Add Pythonic ARRAY value arguments as checked independent writable copies.
  Grouped whole arrays, array fields, named subarrays and ARRAY function results
  retain concrete shape, nominal identity, element capacities and protection.
  Require every scalar leaf known/initialized; preserve the 32767-leaf bound.
  Bare actuals remain references, with no copy-back from value temporaries.
- Compose ARRAY results in grouping, compatible user-routine arguments, direct
  RETURN forwarding, logical-rank-one ARRAY_LEN and aggregate access. Accept
  subscripts/fields after explicit calls or grouped aggregate expressions.
  Preserve one-time left-to-right evaluation and detached result ownership.
- Add copy/call-site metadata and report policies, 88 execution/runtime
  regressions and an authored example with independent fixtures. Preserve
  conservative rejection tests internally for the future strict milestone.
  ARRAY declaration forms, nominal identity, initialization, POSITION protection,
  conversion argument and FOR-counter boundaries remain; no native ABI claim.

## 0.54.0 - 2026-10-21

- Enable Pythonic function composition in operators, multi-argument calls,
  comma-separated subscripts, assignment targets, conversions and FOR bounds.
  Evaluate ordinary operands and actuals once from left to right; bare actuals
  keep live references while value actuals capture independent copies.
- Change BOOLEAN AND/OR to Python short circuiting. Capture assignment values
  before resolving targets, including checked independent aggregate copies.
  Capture VECTOR operands before later calls can mutate their source storage.
  These chosen rules can change behavior when retranslating older programs.
- Preserve earlier effects and frame cleanup on errors/ABORT, along with type,
  initialization, shape, ownership, output-overlap and FOR-body counter checks.
  Document conversion input/reference evaluation and one-time FOR bounds.
- Add the evaluation policy report, 80 execution regressions, an authored example
  and compatibility guide. Retain conservative ordering tests internally for
  the future strict milestone; no native evaluation-order equivalence claim.

## 0.53.0 - 2026-10-21

- Add Pythonic internal STRING function results: plain `STRING` chooses capacity
  254, while `STRING[n]` accepts a global constant capacity in 1..254. RETURN
  validates initialized ASCII and right-truncates before routine-frame cleanup.
  Results compose as ordinary string values under existing type/effect guards.
- Allow writable STRING value arguments using independent capacity-254
  temporaries. Bare ordinary storage retains caller identity and capacity;
  grouping, literals, constants, expressions and function results use private
  copies. Preserve input bounds, normal assignment truncation and conversion
  output behavior, with no copy-back after completion or failure.
- Add result/copy metadata, 59 regression tests and a complete authored example.
  Document the chosen policy and conflicting manual statements. Preserve the
  previous conservative STRING tests for the future strict milestone; no native
  controller acceptance or STRING ABI claim.

## 0.52.0 - 2026-10-21

- Extend Pythonic `WRITE` to mixed STRING, BOOLEAN, signed INTEGER, BYTE, SHORT
  and finite REAL items, plus CR mapped to LF. Evaluate and format items once,
  left to right; send one complete request to the recorder or callback.
- Add numeric minimum widths, integer bases 2..16 and REAL fixed/scientific
  precision using Python rounding. Preserve scalar initialization/type guards,
  STRING formatting, output observations and callback/error cleanup behavior.
- Bound combined output to 254 ASCII characters and statements to 1024 items.
  Rendering or length failure emits no outer request; prior expression effects
  and nested requests remain visible. Keep files/devices, READ and dynamic format
  expressions unsupported. Strict mode remains a future milestone.
- Add 52 regression tests, a runnable mixed-output example, a public output guide
  and source-page semantic notes. Preserve earlier conservative WRITE tests
  internally; validation remains offline.

## 0.51.0 - 2026-10-21

- Make Pythonic numeric behavior the public default, selectable through
  `translate(..., mode="pythonic")` and `--mode pythonic`. Embed the selected mode
  in generated programs and hashed report context. Strict mode is reserved for a
  future milestone; preserve the previous exactness runtime and regression tests.
- Accept ordinary finite floats, rounded arithmetic, general SQRT and degree
  trigonometry, all ATAN2 quadrants, EXP and LN. ROUND now uses Python ties to even;
  signed MOD follows Python remainder. Retain checked INTEGER storage and domain,
  initialization, shape, ownership and effect guards.
- Use Python numeric text parsing, rounded fixed-decimal output, signed integer
  bases 2..16 and bounded minimum-width padding. Preserve output capacities,
  overflow markers and failure-before-assignment checks.
- Add public numeric mode documentation, a runnable Pythonic example and API/CLI,
  storage, math-domain and nested/threaded-policy tests. Update existing example
  fixtures for changed ROUND and underflow results. Validation remains offline.

## 0.50.0 - 2026-10-21

- Extend `CNV_INT_STR` length-1 output to nonnegative values in bases 2..9, using
  minimal positional numeric digits and exactly one leading blank. Signed decimal
  bases 0/10 and the existing INTEGER expression range remain supported.
- Preserve caller capacities, blank/asterisk overflow markers, output references,
  invalid-base clearing and existing effect/cleanup checks. Negative nondecimal
  values, alphabetic-digit bases 11..16 and other widths remain blocked.
- Add 30 regression checks for base/value/capacity boundaries, independent binary
  and octal oracles, numeric roundtrips, aliasing, failure preservation and effect
  guards, plus a runnable authored example. Validation remains offline.

## 0.49.0 - 2026-10-21

- Extend exact `CNV_REAL_STR` fixed formatting from 0/1/2 to 0..254 fractional
  digits, with a bounded rational calculation and no host decimal rounding.
- Preserve strict REAL/INTEGER inputs, positive minimum widths requiring no extra
  padding, caller STRING capacities and blank/asterisk overflow markers. Rounding,
  scientific notation and precision outside the explicit prototype bound remain
  blocked before output mutation; no native validity range is inferred.
- Add 30 regression checks using independent Decimal formatting oracles, range
  endpoints, long expansions, capacity thresholds and existing effect/reference
  guards, plus a runnable authored example. Validation remains offline.

## 0.48.0 - 2026-10-21

- Add `ARRAY OF STRING[capacity]` function results with constant capacities 1..254,
  plus named ARRAY rows/planes whose terminal elements are bounded STRINGs.
- Keep exact capacity/type/shape checks and independent initialized ASCII copies.
  Reference formals retain caller capacity, which is checked at RETURN; no result
  truncation or inferred temporary capacity. Existing context/effect/cleanup
  checks and direct STRING result rejection remain.
- Add 45 regression checks and a runnable authored STRING ARRAY example. The
  combined result forms are an offline interpretation of the documented ARRAY
  and STRING rules, without native compiler or controller validation.

## 0.47.0 - 2026-10-21

- Resolve unshadowed zero-parameter internal function names as calls in value
  expressions, including scalar conditions and direct ARRAY result assignments.
- Resolve after USING fields and before effect analysis. Keep local storage
  bindings, storage receiver roots and all existing call, argument-order, effect,
  ARRAY-context, recursion and frame-cleanup checks. Explicit calls remain accepted.
- Report bare-call source locations and exact result specifications. Add 54
  regression checks, a runnable authored example and a manual-backed semantic
  contract. Validation remains offline, without native compiler/controller claims.

## 0.46.0 - 2026-10-21

- Add prior named fixed ARRAY elements to unsized anonymous ARRAY function
  results, supporting two or three logical dimensions with one outer dimension.
- Preserve each component's declared identity, shape and terminal element type
  through recursive checked copies and stable destination references. Return
  reports include logical rank and the exact resolved element specification.
- Keep direct-assignment-only use, full known initialization, scalar-leaf limits
  and existing effect/cleanup guards. Named outer results, flat multidimensional
  sources, terminal STRING arrays and whole ARRAY value arguments remain blocked.
- Add 40 regression checks and an authored named-component ARRAY example.
  Validation remains offline, without native compiler or controller claims.

## 0.45.0 - 2026-10-21

- Add unsized anonymous one-dimensional ARRAY function results with prior named
  STRUCTURE, CONFIG/VECTOR/XYZWPR/XYZWPREXT/POSITION and exact-width JOINTPOS elements.
- Reuse recursive checked copies that retain nominal types, nested shapes, STRING
  field capacities, joint widths and POSITION orientation protection. Every scalar
  leaf must be known and initialized; the 32767 scalar-leaf limit still applies.
- Retain direct-assignment-only use, exact destination type/length and existing
  effect, alias and frame-cleanup guards. Broader result forms remain blocked.
- Add 46 regression checks and an authored aggregate ARRAY example. Evidence is
  offline; no controller defaults, native ABI or runtime equivalence is inferred.

## 0.44.0

- Support checked BYTE/SHORT ARRAY function results alongside the earlier scalar
  ARRAY result subset.
- Establish the public package layout, portable tests/examples, semantic notes,
  repository hygiene checks and wheel/source distribution metadata.
