# Whole PATH variable transfers

Scalar source assignments, private arguments and function results now follow the
[logical source-value policy](scalar-collection-values.md). GET_VAR/SET_VAR retain
the transfer-specific cache/status and output-overlap rules below.

Pythonic GET_VAR and SET_VAR copy whole logical PATH values with exact or
compatible resolved NODEDATA and PATHHEADER schemas. This is an authored Pythonic extension: the
reviewed KAREL manual excludes whole PATH from these calls. Offline translation
and execution do not establish native source acceptance or controller behavior.
Strict mode remains a future milestone.

## Copying a path

```karel
PROGRAM path_copy
TYPE node_t = STRUCTURE value: INTEGER ENDSTRUCTURE
     header_t = STRUCTURE count: INTEGER ENDSTRUCTURE
     route_t = PATH NODEDATA=node_t PATHHEADER=header_t
VAR source,target: route_t
    entry,status: INTEGER
BEGIN
  APPEND_NODE(source,status)
  source[1].value=7
  source.count=1
  SET_VAR(entry,'','TARGET',source,status)
END path_copy
```

GET_VAR uses the named path as its source and its fourth argument as the
receiver. SET_VAR reverses those roles. Empty program names select the executing
module's globals. Declared globals, explicit context bindings, dynamically created
roots, exact BYNAME reference formals and supplied linked programs use the same
copy rules. See the [copy example](../examples/path_transfer.kl),
[dynamic example](../examples/path_dynamic_transfer.kl) and
[linked example](../examples/path_transfer_project/main.kl).

Compatible PATH layouts match field names and follow the
[scalar PATH conversion rules](scalar-collection-values.md). Both layouts must
have a header or both must omit it. Default NODEDATA canonicalizes to STD_PTH_NODE.
Joint and Cartesian conversion uses the calling task's explicit robot context.
A missing context for a model-dependent conversion returns status 3. A model
or data error raises before publishing the result or its cache entry.

[Collection ARRAY transfers](collection-array-transfers.md) cover whole banks
and selected rows or planes with matching component dimensions.
Resource fields and FILE ARRAYs remain excluded.
Whole FILE transfer and ordinary generic ANY acceptance remain excluded.

## Selecting a header, node or field

A named variable path can select a declared header at zero or an existing node
at a positive index. Either can be followed by field names and ARRAY selectors.
For example, `ROUTE[0].COUNT` and `ROUTE.COUNT` address the same field.
For PATH ARRAY cells, `ROUTES[1,0]` and `ROUTES[1][0]` select the same header.

In Pythonic source, when NODEDATA and PATHHEADER resolve to the same declared
record type, an INTEGER expression can select index zero or a positive node
index. For example, `route[slot].count` can read or write either record,
and `edit(routes[1,slot])` can borrow either through an exact routine formal.
When NODEDATA and PATHHEADER have different record types, a runtime subscript
can still select a field with the same name and declared type in both records.
For example, `route[slot].count` can read or write the common INTEGER field.
A dotted path can pass through differently declared STRUCTURE fields. For
example, `route[slot].detail.count` can select the header at zero when both
`detail` records contain a COUNT of the same type. A matching record or ARRAY
at the end of the path supports its ordinary field access or subscripts.
Built-in records along the path must have the same type on both sides, so
POSITION and CONFIG field protection follows the normal rules. Selecting the
whole header, or a field path without a matching declared type, requires a
static zero.

Comma-separated and chained PATH ARRAY indexes follow the same rules. The
receiver and indexes keep their normal evaluation order. PATH I/O retains its
own rules for selecting differently typed records.

```karel
GET_VAR(entry,'LIB','ROUTE[1].VALUE',amount,status)
SET_VAR(entry,'LIB','ROUTE[1].VALUE',amount,status)
GET_VAR(entry,'LIB','ROUTE[0]',header,status)
SET_VAR(entry,'LIB','ROUTES[1,0]',header,status)
```

These selections use ordinary typed data conversion and output checks. SET_VAR
preserves an existing compatible header or node record and its field aliases.
A missing selected record can be copied with status 12311. An absent header,
invalid index or mismatched record storage returns status 1 without allocating
a cache entry. An exact typed routine formal can also borrow selected header
storage through BYNAME.

## Identity and aliases

Publication retains the existing PathValue root. A compatible existing header
uses stable data replacement, preserving header container and field aliases.
A missing header replaces that container using the ordinary missing-data rules.
The receiver gets a fresh nodes list with independent node data, even for a
self-copy. Captured aliases to the old node list, node records or node fields
continue to refer to detached old storage; they are not retargeted to new nodes.
A distinct source and its aliases remain independent. See the
[alias example](../examples/path_transfer_alias.kl).

SET_VAR validates and captures its source once at the fourth argument, before
later output-selector effects. GET_VAR resolves and snapshots its named source
after output selectors finish. Expressions run once in source order, including
cooperative pause/resume. Earlier completed selector and statement effects remain
visible if later validation fails.

## Partial data and bounds

Known values and missing scalar, node and header markers are copied. Status 12311
means the copy included initialization-tracked missing data. Unknown BYTE contents
keep the existing no-initialization-tracking policy and alone yield status 0.
An empty headerless PATH succeeds with status 0. A whole missing PATH root is
invalid storage, rather than an empty PATH. See the
[partial-data example](../examples/path_transfer_partial.kl).

Before payload allocation, each side must have at most 32767 nodes, data schemas
of at most 64 levels, and at most 32767 scalar leaves across its header and all
nodes. Missing containers still count their declared width. The complete source
and existing receiver are checked before publication: malformed known values,
nonfinite REALs, invalid CONFIG turns, SHORT/BYTE ranges, wrong fields and invalid
storage are rejected. These transfer bounds are independent of the existing
collection persistence and ordinary PATH operation limits.

A whole PATH transfer charges one execution step per scalar leaf in the source
and in the existing receiver. A layout conversion also charges its source and
output snapshots before calling the model. Budget exhaustion leaves the receiver, entry,
status and entry cache as they were before the transfer. A SET source budget
failure occurs before evaluating the status selector.

| Status | Portable meaning |
| --- | --- |
| 0 | Copied without initialization-tracked missing data |
| 1 | Named program/path unavailable; status only |
| 3 | Incompatible schemas or missing robot context for a model conversion. Status only. |
| 12311 | Copied initialization-tracked missing data |

Malformed or over-limit state raises a source-located runtime error before data,
cache entry or transfer outputs are published. Output entry/status references
must be exact and disjoint from each other and the receiver; SET also checks its
dynamically resolved target. Active FOR guards remain in force.

## Saved state and evidence

Existing typed context JSON preserves logical copied nodes/header and partial
markers. It restores data, without captured aliases or suspended execution.
[Logical PATH archives](path-archives.md) now support portable VR and explicit DRAM
save/restore with exact schemas, complete snapshot accounting and the same alias
lifetime choices. Native VR binaries remain unverified.
Native association records, byte layouts, cache/status equivalence and controller
execution remain unverified. See [collection persistence](collection-persistence.md).

The compiler's `path_transfer_policy` describes schemas, limits, alias lifetime,
ordering and evidence boundaries. Service records keep ordinary value-free
operation/line/outcome observations. The [semantic ledger](semantics/path_transfer_semantics.json)
links authored regressions and examples separately from the reviewed manual
exclusion.
