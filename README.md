# KarelToPython

<img src="docs/media/project-logo.png" alt="KarelToPython project logo" width="344">

KarelToPython translates a supported subset of FANUC KAREL into Python for
offline inspection and execution. The current source build is **26.1222.193412**.

[Download for Windows x64](https://github.com/votecoffee/KarelToPython/releases/latest/download/KarelToPython-Windows-x64.exe) · [Release files and checksums](https://github.com/votecoffee/KarelToPython/releases/latest)

![KarelToPython workbench showing a KAREL program and its generated Python side by side](docs/media/workbench.png)

## Table of Contents

- [Background](#background)
- [Install](#install)
- [Usage](#usage)
- [Supported Features](#supported-features)
- [Development](#development)
- [Maintainers](#maintainers)
- [Contributing](#contributing)
- [License](#license)

## Background

The translator checks KAREL types, storage, and control flow before generating
Python. The offline runtime models variables, I/O, files, and other services
using supplied data. See the [language support guide](docs/language-support.md)
and [remaining support inventory](docs/unsupported.md).

## Install

### Windows app

[Download KarelToPython for Windows x64](https://github.com/votecoffee/KarelToPython/releases/latest/download/KarelToPython-Windows-x64.exe) and open the executable. It bundles Python and Tk so you can run the desktop workbench directly.

### Install from source

Requires **Python 3.11 or later**. The desktop workbench also requires Tkinter.
From a virtual environment:

```sh
git clone https://github.com/votecoffee/KarelToPython.git
cd KarelToPython
python -m pip install .
```

## Usage

### CLI

Validate, translate, and run the sample. The final snapshot has `TOTAL=200`.

```sh
python -m karel2py examples/control_flow.kl --check
python -m karel2py examples/control_flow.kl -o converted.py
python converted.py
```

Add `--report translation.json` to save diagnostics and the source map. The CLI
requires new output paths by default. Use `--force` to replace selected outputs
and `--version` to check the installed build. For linked sources, see the
[project CLI](docs/portable-projects.md).

### Desktop GUI

Launch the Windows executable or run `python -m karel2py.gui` from a Python installation.

![22-second demonstration of translating KAREL, discovering and setting an input, and running the generated Python to produce Batch total 42](docs/media/pipeline-demo.gif)

Open KAREL, choose **Translate to Python**, then **Save Python**. Choose
**Run Python**, then **New from Python** to select the generated file and
create a saved run. Select a discovered input and choose **Edit value** or
**Edit fields**. Use **Edit context** to configure services. **Run** executes
the saved inputs, and **Last result** shows termination status and saved state.
**WRITE output** shows the captured text. Choose **New linked** to pin several
cooperative Python modules, select an entry program, and edit discovered inputs
by owner and path. Choose **Prepare inputs** to add editable inputs to an
existing linked run. Choose **Revise linked** to carry compatible inputs to a
new module set.
See the [desktop guide](docs/desktop.md).

### Python

```python
from karel2py import translate

result = translate("PROGRAM DEMO VAR n:INTEGER BEGIN n=6*7 END DEMO")
print(result.python_source)
```

See the [API guide](docs/api.md) for generated Program instances, context
providers, execution limits, and linked projects.

### Saved runs from the CLI

```sh
python -m karel2py.runner create converted.py session.run.json --discover
python -m karel2py.runner run session.run.json
```

Use `runner set-input` for a discovered array cell, record field, or other
input, and `runner set-inputs` to save a batch from JSON.
Discovered inputs include caller-local TP registers, grouped TP program
positions, position comments and writable TP headers. Discovery follows bounded
choices for TP programs, handles and bank addresses, including reads across
child pause handoffs in entry programs and synchronous routines. Known
branches, bounded loops, and routine calls can pause and resume across a
pinned task wait. Discovery keeps scalar and ordinary aggregate routine
arguments across pauses, including private copies and references. Ordinary
aggregate results can feed another call, `WRITE`, an assignment, or a field
or array selection. Console and memory-file output keep the selected data
while a format expression pauses. Discovery follows checked data schema
conversions across calls and assignments. Bounded array selectors can pause in
`ARRAY_LEN` loop bounds, live `WHILE` and `REPEAT` tests, and `EVAL` captures
of scalars, records, or array rows. `FOR` retains selected counters in ordinary
arrays and PATH fields across pauses. `USING`
retains borrowed and private records, including nested records selected from
ordinary arrays, PATH headers, and PATH nodes. A direct PATH selector binds
the record, and a forwarded whole-record formal keeps its slot. Saved runs
can discover and edit multidimensional ARRAY cells, rows, and planes inside
PATH headers and nodes. Scalar reads, assignments, and `UNINIT` follow bounded
subscripts in ordinary arrays across pauses. Pythonic `EVAL` snapshots PATH and
queue contents in `WAIT FOR` and `REPEAT UNTIL`. In linked `REPEAT` loops,
bounded selectors into FILE, PATH, and queue arrays can pause before capture.
FILE captures keep a live descriptor address. PATH and queue captures
keep private snapshots. When a caller prepares for a numbered task pause,
discovery follows bounded private record and array snapshots in its
`REPEAT UNTIL` condition and in the wait's task number expression. Checked
local and linked routines can supply those snapshots, including array rows
and ordinary records selected from PATH results. Discovery follows
`ARRAY_LEN` on captured arrays and `UNINIT` on supported fields and
records selected from snapshots. It preserves short-circuit evaluation.
Numbered pause handoffs also follow private PATH snapshots and PATH arrays.
They can read captured nodes and headers, query `PATH_LEN` or `NODE_SIZE`,
and use `ARRAY_LEN` on the captured array.
Discovery follows private `QUEUE_TYPE` snapshots in the same handoffs,
including saved queue state and checked routine results. `UNINIT` checks
the captured queue, and `ARRAY_LEN` reads the shape of a captured queue array.
Caller preparation can initialize a private live queue while a snapshot
continues to reflect its earlier state.
For declared memory FILE variables and arrays, handoff discovery preserves
the captured descriptor address. `UNINIT`, `GET_FILE_POS`, `BYTES_LEFT`,
and `IO_STATUS` query the live handle, including after a checked caller seek.
`ARRAY_LEN` reads the shape of a captured FILE array or row.
Discovery can keep the selected handle and its cursor together through
bounded branches, loops, and `USING` scopes around repeated numbered waits.
`RUN_TASK` and `CONT_TASK` can synchronize at different numbered wait sites
in the same statement list when every reachable arm waits for the requested child.
`IF` and `SELECT` arms can check different waits before rejoining when
the selected tasks are already paused and each arm's remaining statements
can be checked. Common and separate wait sites both preserve path facts
while bounded loops and `USING` scopes finish, including clearing a finished
`FOR` counter.
Linked discovery follows edits and copies of queues initialized in the
source or restored from the saved context of a pinned program. An editable
INTEGER payload can flow through append, insert, modify, copy, and retrieval
while discovery tracks entry IDs, ordering, and status. It also follows
editable selectors for queue modifications and copies, including BYTE
controls and signed values proven nonnegative by expressions or short-circuit
`IF` guards. For large copies, it tracks which destination cells every possible
copy writes. Linked discovery also follows queue and memory FILE operations
in `SELECT` cases with fixed or computed labels, including wide integer ranges. PATH and queue arguments
keep their borrowed cells or private values across pauses in pinned routines.
Whole PATH record parameters retain their slots, and field parameters keep
their selected records through known edits. PATH assignment and same-schema
`COPY_PATH` retain their operands across pauses. PATH and queue results, including banks, can feed assignments,
routine calls, selectors, and output.
Queue assignments and private routine calls preserve branch-dependent
initialization in checked child tasks and in the caller between synchronized
pause waits in checked branches, loops, and linked routines. A wait in an
enclosing block can follow a request in a statically selected branch. A common
wait can observe a child that every feasible arm parked at entry. Checked
assignments, private branches, and bounded loops can prepare the task number
between a request and its first wait when every reachable path selects the
requested child. A resumed producer can recover its entries from those copies.
Console `WRITE` follows pausing PATH and queue selectors and PATH range bounds.
Direct subscripts retain a PATH already selected before a pausing index.
The analyzer also preserves captured records and entries while format
routines run.
Linked discovery follows text and binary `READ` and `WRITE` on memory files
in checked entry programs, their linked routines, and child task segments.
After a checked branch joins, text and binary reads and writes can follow each
possible memory file's contents, length, and cursor. Discovery checks writes
at both fixed offsets and EOF when a branch leaves those choices. An append
can proceed when the file length has a safe upper bound. Bounded comparison
reports written inside a file retain cursor ranges for later writes and
integer guards. Reads can continue from those cursors when discovery can
verify the untouched bytes after every possible report end. For a file proven
ASCII, text reads can also use complete records and fields with known boundaries
before an untracked tail.
Memory file reads can carry finite selector choices into `SELECT`, and
matching binary fields can carry integer bounds established before a write.
Those choices and bounds can also drive scalar reads, assignments, and memory
FILE `READ` destinations on ordinary arrays when every possible cell is in
range. FILE `READ` also supports selecting an array row, plane, or data record
this way, including whole `POSITION` and `CONFIG` values. Discovery keeps prior
values as conditional inputs when a write can select another destination.
Checked routines can also take bounded array selections as references or
private values according to the call's passing rules. In linked tasks, discovery
can keep scalar and record references or private array rows while a selector or
a later argument pauses. Returned records and array rows stay captured while
later destinations or arguments are evaluated, including through linked
routine calls.
Bounded FILE array selectors also work for checked memory-file operations and
for FILE cells or rows passed by reference. Discovery retains possible cursor
positions when descriptor states can be joined. Diverging lifecycles can keep
unrelated descriptors and recover common settings after a close.
When a descriptor is open on every path, discovery can follow reads, writes,
and seeks through its retained endpoints with their own bytes and cursors.
Direct `UNINIT` tests in `IF` and read-only `SELECT` cases distinguish open and
closed states for declared FILE cells and bounded FILE array selections.
Those guards can compare Boolean cells, bounded INTEGER and STRING values,
and known REAL values. Equality with a known STRING can constrain an
editable input for a later FILE subscript. Fractional REAL bounds can
also narrow an integer subscript. Subscripts can call scalar built-ins
and checked routines when their inputs are bounded. Subscripts can use scalar structure fields,
bounded array lookups, and short-circuit Boolean expressions. A routine
can use scalar temporaries, call other checked helpers, and use `IF` or
`SELECT` branches and bounded `FOR`, `WHILE`, or `REPEAT` loops with
scalar `EVAL` captures. Saving the test in a Boolean
variable, array cell, or structure field keeps the file state through the next
bounded sequence and synchronized child pause.
Discovery can follow a destination chosen by the same kinds of subscripts.
It also retains separate `IF` or constant-label `SELECT` branches through
a bounded sequence and a synchronized child pause. Each branch can pause
and resume at its own statement before rejoining the shared code.
Conditional file creation and deletion preserve discovery for other files.
Memory `FILE_LIST` tracks bounded variations in pages and metadata. Checked
statements and loops can use the corresponding count, rows, and file
presence. Copy, rename, move, and delete also track bounded alternative
plans and their status codes. A synchronized child can retain these file
outcomes through explicit pauses and use the live shared files on resume.
When paths bring different source files to the same name, discovery can
keep their separate contents, sizes, and cursors.
Named file operations can follow bounded alternatives for open handles,
including overlapping choices with distinct owners in each feasible case.
A busy batch leaves every file unchanged.
Bounded selectors can pass PATH and queue storage by reference and retain
possible results from `PATH_LEN` and queue `UNINIT`.
Private collection arguments and detached returns can join when PATH layouts
or queue entry histories match across the choices.
Memory-file `READ` also follows bounded PATH and queue destinations, including
choices that consume different numbers of fields.
It tracks predefined routes, including default input and output, and
source-declared FILE cells through attributes, open, seek, availability
queries, idle cancellation, close, and reopen. Direct FILE arguments retain
their original descriptors across calls to pinned routines. Reads retain selected destinations across pauses, including PATH
headers, nodes, ranges, and bank selections. Discovery checks CONFIG turn
limits and whole POSITION orientation before publishing any field or cursor
facts. Reads also cover existing entries in initialized queues and queue banks.
Discovery retains modified byte ranges so bounded reads can use known
bytes in large files. An intact editable binary field can be read with its
matching format. Discovery tracks the cursor and initialized destination
while leaving the value editable. Binary writes can capture checked arrays,
records, PATH records, and queue entries with a mix of known and editable
values. `COPY_FILE`, `RENAME_FILE`, and `DELETE_FILE`
track exact names and wildcard batches on in-memory files across pauses.
`FILE_LIST` follows the current file names and sizes and fills only the
returned cells of the selected array row. Discovery follows `MOVE_FILE`
between in-memory RD and FR names, `PRINT_FILE` on readable ASCII snapshots,
and `COMPARE_FILE` reports from known program-written bytes. Bounded binary
comparisons of editable inputs can retain the fixed report header, unaffected
bytes, and enough size information for fixed-offset reads and writes. Copied,
renamed, and moved saved files retain their original input address.
Input discovery also tracks the status and handle for each possible TP open
outcome. Inputs and results share one JSON file.
Use `runner refresh` to carry compatible inputs to a new translation.
See [saved runs](docs/run-documents.md) and [input discovery](docs/input-discovery.md).
For multiple linked modules, export cooperative Python and pin the set with
`runner create-project --discover`. Use `runner prepare-project` to add or update
a saved linked run's input template and `runner refresh-project` to carry
compatible saved inputs into a new linked document. Discovery includes possible
reads from known child tasks, supported task continuations, numbered handlers,
and local motion callbacks. Uncertain activation and scheduling stay visible in the
report.
See [linked project runs](docs/run-documents.md#linked-project-runs).

## Supported Features

- Structured control flow, labels and jumps, routines, and reference parameters.
- Checked scalar types, arrays and records, and common math and string builtins.
- Fixed and slot-bound [dynamic ARRAY allocation](docs/dynamic-fixed-arrays.md).
- Offline registers, ports, files, PATH and queues, task control, and timers.
  [PATH record indexing](docs/path-transfers.md#selecting-a-header-node-or-field)
  supports runtime selection of records or nested fields with the same declared type.
  Routines can use [data counters](docs/reference-for-counters.md) and
  [PATH counters](docs/path-for-counters.md) from owned storage, formal
  arguments, or linked imports. Entry checks cover writable aliases from
  selectors, bounds, and bodies. [Borrowed timers](docs/formal-timers.md)
  can connect or disconnect there when their targets are disjoint from the
  counter root. [FILE operations](docs/reference-for-counters.md#conservative-write-proof)
  can also use separate descriptors and borrowed FILE rows.
- Position and joint operations with explicit models for kinematics.

Pythonic mode uses practical Python numeric behavior. The [feature guide](docs/feature-guide.md)
covers translation options, offline services, and the detailed feature history.
See the [roadmap](docs/roadmap.md) for the compiler decomposition, remaining
linked runner work, and the future strict mode.

## Development

Install with `python -m pip install -e .`. Run focused tests near each change.
The full local checks cover unit tests, 609 standalone examples, and 250 linked
projects:

```sh
python -m unittest discover -s tests
python tools/run_examples.py
python tools/check_repository.py
```

Native GUI checks are opt-in. GitHub Actions workflows run by manual dispatch.
See the [developer tools](tools/README.md), [compiler architecture](docs/compiler-architecture.md),
and [changelog](CHANGELOG.md). Keep private research and generated artifacts
outside tracked source or in `.local/`.

## Maintainers

[@votecoffee](https://github.com/votecoffee).

## Contributing

Questions and bug reports are welcome in
[GitHub issues](https://github.com/votecoffee/KarelToPython/issues).
Pull requests are welcome. Include a small authored reproducer and meaningful
tests for changed behavior; keep unresolved semantics explicit and exclude
private or proprietary inputs. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © 2026 votecoffee.
