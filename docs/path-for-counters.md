# Integral FOR counters in PATH data

Pythonic mode accepts INTEGER, BYTE and SHORT counter leaves in PATH headers,
nodes and PATH ARRAY cells. Global, routine-local and USING selectors retain
their storage. Parameterized routines can use an owned global PATH, a
[checked formal PATH or bank](reference-for-counters.md#counters-in-formal-arguments),
or a [linked import](reference-for-counters.md#counters-in-imported-variables).
These are offline Pythonic rules.

```karel
TYPE data_t=STRUCTURE count:INTEGER other:INTEGER ENDSTRUCTURE
VAR route:PATH NODEDATA=data_t PATHHEADER=data_t total:INTEGER
BEGIN
  route.other=9 total=0
  FOR route.count=1 TO 3 DO
    total=total+route.count
  ENDFOR
END
```

TOTAL becomes six, COUNT becomes uninitialized, and OTHER remains nine. The
runtime never appends a node or invents missing container storage for a counter.

## Capture, domains and cleanup

Evaluate the scalar selector once, then preflight the exact logical root
before initial-bound effects. Validate known data, schemas, capacities and
PATH or collection cells, keeping the existing 32,767 logical-leaf/collection-unit
and 64-level data-schema limits. The selected reference must identify a matching
integral leaf in that current root. Unrelated, forged-domain, readonly and
previously detached leaves cannot claim its ownership. Loop entry checks the
whole PATH or PATH ARRAY for live timer claims in the shared execution context
and for writable arguments used by the loop body. The overlap check covers
argument slots and aggregate descendants, including ARRAY elements, joint
axes and live queue backing cells. Any overlap blocks entry before the initial
bound runs. This includes timer claims held by another active frame or linked
program and arguments that share a sibling field, node or array cell. Retranslate existing
Python modules to pick up the entry checks.

Capture precedes initial expression evaluation and assignment. Evaluate the final
expression once after successful initial assignment; it can observe or update the
initialized counter before the range start is captured. For an owned PATH, index or node changes performed by an allowed bound
expression do not retarget an already captured scalar.
TO/DOWNTO remain inclusive. A zero-iteration loop still initializes and clears its
selected counter.

[BYTE/SHORT domains and cleanup](narrow-for.md) remain unchanged: BYTE 0..255
restores its unknown marker, SHORT -32768..32766 restores uninitialized state, and
INTEGER follows the existing checked range and uninitialized cleanup. Initial or
selector failure preserves previous storage; after initialization, final/body
failure and ordinary exits clear only the selected scalar. Pause/resume, stop,
abort, return and loop jumps retain existing counter-frame behavior and prior
outside effects. Generic reference/data helpers are unchanged.

## Whole-root and alias proof

During the loop, protect the complete declared PATH or bank root. Reject writes
to sibling fields, other nodes/cells, whole-root assignments, node editing, READ,
conversion/service outputs, indirect variable writes, same-root nested counters
and potentially writable routine arguments. Proven readonly observations and
independent grouped values remain usable. Independent roots may own nested loops.

Retained writable aliases from direct/transitive handler-retaining routines or
opaque external calls block later counters on that root. A mutable retained
BYNAME argument cannot prove its global target disjoint, so it conservatively
blocks owned global PATH counters; fresh local roots remain independently checked.
Readonly retained arguments and detached/promoted values do not claim a writable
alias. Ordinary frame-scoped timers still clean up at return; retained timer and
handler writes keep existing root protection.

A parameterized routine can use its module's own global PATH or PATH ARRAY.
Parameters may be written before the loop or after its cleanup, including
through a routine call or FILE input. A parameter can observe the counter
through another reference to the same PATH. Either bound and the body may
write ordinary scalar and data-only aggregate parameters, as well as logical
PATH and QUEUE_TYPE parameters and their arrays, when their storage is
disjoint from the full protected root. The entry check uses the concrete argument schema, including
when the formal has open ARRAY dimensions. It checks argument slots and
descendant cells, including
PATH descriptors and node lists, before the initial bound runs. An independent
PATH parameter can receive `APPEND_NODE` updates. Passing another element of
the protected PATH bank as that parameter fails the entry check.

A queue can receive `APPEND_QUEUE` updates or FILE input inside the loop.
The entry check follows each existing queue buffer to its actual INTEGER ARRAY
cells, including a row selected from a multidimensional array. A queue backed
by a field of the protected root blocks entry. An unbound queue can acquire a new backing array
through the usual checked routine argument or source reference. Direct
assignments and queue operations preserve their normal borrowing and copy
rules, including private flat slices and explicitly borrowed BYNAME prefixes.

The disjoint-output check covers direct assignments, checked routine calls,
and FILE input into eligible parameters. If an owned PATH selector writes
through a parameter, the runtime checks its parameter and named global
destinations against the whole root before evaluating the selector.
The selector runs once and the selected cell is verified before either bound.
CONNECT and DISCONNECT through a parameter follow the same output checks.
A timer already connected on the PATH root must be disconnected before entry.
Explicit FILE handles and live FILE ARRAY arguments, including borrowed rows
and planes, also use the disjoint-output check. FILE input destinations have
their own overlap check. Unproved external, indirect, or deferred effects
remain outside this proof. A conditional disconnect is
checked against the live claim on the path actually taken. An unrelated live timer can continue running. A source helper's
frame-scoped timer is released when the helper returns. These rules also apply
to compiled linked routines. Named timer operations that directly target the
PATH root still follow the compiler's whole-root effect checks.
Imported PATHs and PATHs supplied through formals follow the additional
checks for writable globals, selector and bound effects, and pending
callbacks. Imported counters also verify the linked owner before setting the
initial value. Global aggregate counters retain the guard against unknown
external effects.
FILE/QUEUE descriptors, CONFIG/association domains, readonly POSITION descendants,
REAL/BOOLEAN counters and direct computed counter roots remain excluded. Explicit
host mutation and independently driven program interference are outside this
source proof; it is not a runtime controller lock.

## Stable PATH node USING captures

A named/grouped/indexed PATH node selector now retains the selected node object,
including complete combined bank/node subscripts. Deleting or replacing the PATH
list cannot retarget unqualified fields to a different node or invalid list index.
Ordinary reads/writes, pause and retained callbacks keep that original object.
This also keeps USING reads consistent with a counter captured before a bound
expression removes its node.

A node detached before counter entry cannot claim membership in the current root
and is rejected before initialization. A node removed after successful capture by
an allowed bound effect retains its counter reference and normal cleanup. Source
body mutations of an active root remain rejected. Existing data-record selectors,
private computed copies, POSITION/CONFIG protections and lexical lookup retain
their normal rules.

## Data and evidence

Typed JSON and logical archives store ordinary PATH values and scalar missing
markers; counter frames, node captures, retained callbacks and suspended execution
are not persisted. Authored examples use DONE guards for exact value replay.

`path_for_policy` records the extension. `reference_for_counters` adds
`path_counter`, `root_type_spec` and `root_ownership`; USING capture rows add
`path_node` for frozen node selectors. For an owned global PATH loop with
writable arguments, `disjoint_writable_formals` names the arguments checked
at entry. The optional `selector_writable_formals` and `selector_writable_globals`
fields identify outputs checked before the selector runs. The [semantics ledger](semantics/path_for_semantics.json)
links authored offline evidence separately from native acceptance.
