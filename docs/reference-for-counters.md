# Captured integral FOR counters

[Computed USING records](computed-using.md) can now supply isolated private
integral counters under the [private counter contract](private-using-counters.md).
They use internal whole-root protection identities without inventing declared
storage or copying back. Named record fields retain the contract below.

Pythonic mode accepts INTEGER, BYTE or SHORT scalar storage as a FOR counter: a declared
variable, STRUCTURE field, ARRAY element, indexed record field or bare field
resolved through USING. The converter captures one writable reference before
evaluating the initial value. Iteration and cleanup keep that reference even if
index variables change.

```karel
counters[2]=99
slot=1
total=0
FOR counters[slot]=1 TO 3 DO
  slot=2
  total=total+counters[1]
ENDFOR
```

The loop totals six. It clears `counters[1]`, while `counters[2]` remains 99.
Changing `slot` does not move the loop counter or clear a different element.

This is a portable Pythonic extension. The reference FOR syntax restricts native
counters to INTEGER variables and specifically excludes system variables and
ARRAY elements. Field/element behavior here follows the explicit capture and
write-proof policy below, without claiming native compiler/controller support.
The historical strict parser retains its previous bare-variable restrictions;
public strict mode remains future work.

## Selectors, order and storage

Headers support dotted fields and ordinary comma-separated ARRAY indexes,
including up to the existing three logical dimensions. Index expressions may
call typed source functions and run once, in ordinary left-to-right reference
evaluation order. Whole aggregate, grouped/computed root and function-result
counters are unavailable. The selected leaf must be INTEGER, BYTE or SHORT;
[narrow counters](narrow-for.md) retain checked initialized bounds and restore
their own missing marker. REAL and BOOLEAN counters remain unavailable.

On normal entry:

1. Capture the selector's ordinary scalar reference once.
2. Evaluate the initial expression and assign its checked value to that reference.
3. Evaluate the final expression once, then capture the resulting counter/start
   and inclusive stop for the ordinary TO/DOWNTO iterator.
4. Write each iterator value through the captured reference.
5. Clear only that scalar on loop completion or scope unwinding.

The initial/final expression can observe or change index variables without
retargeting the reference. Existing Pythonic header rules still permit the final
expression to observe or update the newly initialized counter before the start
is captured. Bounds are not re-evaluated by same-loop GOTO transfers.

USING resolves a bare counter field to its captured record storage. A global
variable with the same spelling remains a separate cell. Nested/rightmost USING
priority and existing selector capture rules remain unchanged. Record siblings
may remain uninitialized: only the counter's ordinary INTEGER leaf needs storage.
[PATH header, node and bank counters](path-for-counters.md) extend this contract
with logical-root checks. FILE and QUEUE_TYPE roots, CONFIG-domain subfields,
readonly POSITION descendants, and acquired controller or port storage remain
excluded as counter targets.

## Conservative write proof

While a counter is active, its entire declared storage root is protected. This
keeps aliases safe without pretending every dynamic index is disjoint:

```karel
FOR item.count=1 TO 3 DO
  item.other=9       -- rejected: same protected root ITEM
ENDFOR
```

The same guard applies to other ARRAY elements, whole-root assignments, READ and
service outputs, conversion outputs, indirect variable writes and potentially
writable routine arguments. Nested counters cannot share a root, even if their
fields or constant indexes differ. Counters on independent roots may nest.

Routine analysis tracks direct and transitive writes, including FOR initialization
through fields/elements. Bare references into an active root are allowed only
when the formal is proved readonly. Grouped value copies are detached and may
be edited privately under the existing aggregate rules. Ordinary readonly
observations, expressions and writes to independent roots remain usable.

Global aggregate counter roots reject direct or transitive external routine
calls whose global writes are unknown. Fresh local and private roots can call
an external routine without passing it a writable reference to that root.

Parameterized routines can use a fresh local, a private capture, or an owned
global INTEGER, BYTE, SHORT, data ARRAY, or STRUCTURE with an integral counter
leaf. The same whole-root protection applies to
[global PATH counters](path-for-counters.md#whole-root-and-alias-proof).
A read-only parameter can observe the counter through an alias. The bounds and
loop body can write ordinary data, PATH, QUEUE_TYPE, and FILE parameters,
including eligible arrays, when their actual storage is disjoint from the
entire counter root. Entry checks include writable argument slots,
descendant cells, live queue backing cells, and timers claimed anywhere in
the same root.

A selector can write an eligible parameter if its actual storage is disjoint
from the counter root. When a selector writes through a parameter, the guard
checks that parameter and every named global the selector can write before
running the selector. The selector runs once. The runtime then verifies that
the selected cell belongs to the same root and checks destinations used by
either bound or the body. An alias in the final bound prevents the initial
bound from running. Effects from the completed selector are retained.

[Borrowed timer operations](formal-timers.md#counter-effects-and-retained-aliases)
follow the same output checks in selectors, bounds, and bodies. A timer
target must be disjoint from the full root. A timer on the protected root
must be disconnected before entry. A helper's timer on a borrowed parameter
expires on return. Retained writable aliases, unproved effects, and deferred
parameter writes remain excluded.

Explicit FILE operations and descriptor-mutating services count as writes to
the named handle. A writable FILE output can be a scalar descriptor or an
exact FILE ARRAY, including an existing borrowed row or plane. The guard
validates the selected bank and checks its original cells without copying or
opening the descriptors. FILE input destinations such as scalar or PATH
fields are checked separately from the cursor. Typed FILE I/O then follows
its usual backend, cursor, and format rules.

### Counters in formal arguments

A routine can use an INTEGER, BYTE or SHORT formal, or an integral leaf of
formal ARRAY, STRUCTURE, PATH or PATH ARRAY storage. A bare reference captures
the caller's cell, including across a linked source call. A grouped value
retains its private argument storage. Ordinary cleanup clears the captured
cell in either case.

The compiler tracks writes through built-ins and transitive routine calls.
The selector, either bound, and the body can write other parameters and named
globals when those outputs are disjoint from the whole formal root. The runtime
checks tracked selector outputs before evaluating the selector. It checks
bound and body outputs after cell selection and before the initial bound.
Live timers on the root, enabled condition handlers in the current task's
call chain, and pending local motion callbacks block entry. Unproved
external, indirect, and deferred effects remain outside this proof.

### Counters in imported variables

A linked module can use an integral leaf of an imported PATH or PATH ARRAY
directly as a counter. Parameterized routines can also use imported INTEGER,
BYTE and SHORT variables and integral leaves of imported data ARRAYs and
STRUCTUREs. Entry verifies that the import points to the declared module's
exact storage. It applies the same effect and runtime overlap checks as a
formal counter. Iteration and cleanup update the owner’s selected cell,
including when the import passes through another module. Ordinary imported
data counters in a program body or parameter-free routine follow the ordinary
reference-counter rules.

Condition actions and connected timers that can write any part of the root also
block the counter. These are conservative source proofs, without a claim that
arbitrary host callbacks or other independently driven programs cannot change
supplied storage. Explicit source calls must still satisfy the transitive and
reference checks.

## Jumps, failures and cooperative lifetime

Both ordinary structured Python and the [FOR label dispatcher](for-jumps.md) use
the same captured references. Same-active-loop jumps retain the selected cell,
current value and iterator. Exiting loops clears their captured scalars from
inner to outer before the target executes. Direct entry into new FOR or USING
scopes remains rejected.

Selector failure makes no initial assignment. Initial-expression/assignment
failure preserves the selected leaf's previous storage and earlier effects.
After initial assignment succeeds, final-bound failure, RETURN, ABORT, body or
callback errors, budget/call-depth exhaustion and stop clear that scalar. Other
record fields and ARRAY elements are retained. RETURN values and aggregate
snapshots are captured before cleanup, so a returned independent record can
retain the final observed counter value.

Pause/resume keeps the live reference and iterator. If a selected ARRAY index
changes before a pause, resume and stop still use the original selected cell.
A pause during the initial expression has not registered cleanup; a pause during
the final expression has. These rules also apply in typed source routines.

Context JSON retains ordinary scalar/aggregate values, including a currently
initialized leaf. It does not serialize the captured Python reference, iterator,
routine stack or paused dispatcher as an executable checkpoint.

## Reports and evidence

`reference_for_counters` records each counter's selector text, declared root,
source line/column, selector kind and capture/cleanup/root-protection policy.
The optional fields `selector_writable_formals` and `selector_writable_globals`
identify outputs checked before selector evaluation.
Dispatcher `for_scopes.counter` retains the full selector description rather than
only its final field name. Pure type inspection does not duplicate selector calls.
`reference_for_counter_policy` describes the accepted domains and remaining
proof boundaries; the current FOR/USING policies identify the same behavior.

The [authored regressions](../tests/test_reference_for_counters.py) cover both
execution engines, selector/bound order, USING, readonly/writable aliases,
transitive/handler/timer guards, partial records, RETURN snapshots, GOTO,
pause/resume/stop and JSON values. These establish the documented offline
Pythonic interpretation, separately from native compiler and controller evidence.
