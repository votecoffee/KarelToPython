"""Plan checked memory FILE transfers without opening or writing a backend."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field, replace
from itertools import groupby, product
import struct

from . import runtime as rt
from .communications import message_address
from .extended import MemoryFiles
from .file_io import FileHandle, binary_format, binary_read_fields, set_file_attribute
from .fileops import (
    binary_comparison_bounds, comparison_report, memory_file_list_matches, memory_file_list_page, memory_move_plan,
)
from .input_file_patterns import memory_wildcard_plan
from .input_value_conversions import (
    INTEGER_DOMAINS, MAX_SERVICE_CASES, UNKNOWN, Value, integer_value_bounds, merge_scalar_choices, scalar_options,
)
from .serial_io import serial_address


FileKey = str | tuple
_MAX_IMAGE_BYTES = 64 * 1024
_MAX_IMAGE_SPANS = 256
_MAX_IMAGE_ALTERNATIVES = 8
_MAX_NAMESPACE_CASES = 8
_MAX_DESCRIPTOR_LOCK_CASES = 8
_MAX_DESCRIPTOR_LOCK_SEARCH = _MAX_DESCRIPTOR_LOCK_CASES * MAX_SERVICE_CASES
_MAX_CURSOR_READ_STARTS = 32
# A cursor at EOF follows its file image's length, even when that length is unknown.
_EOF = None
_FILE_ATTRIBUTES = ('eol', 'xml', 'field', 'passall', 'noecho', 'interactive',
                    'pipe_wait', 'pipe_overflow', 'read_timeout_ms')
_FULL_BINARY_WIDTH = {'BYTE': 1, 'SHORT': 2, 'BOOLEAN': 1, 'INTEGER': 4, 'REAL': 8}


@dataclass(frozen=True)
class UnknownFileBytes:
    """A binary field with a proven width and an editable value."""

    size: int
    kind: str | None = None
    code: str | None = None
    scalar_choices: tuple[int, ...] = ()
    integer_bounds: tuple[int, int] | None = None

    def __len__(self):
        return self.size

    def matches(self, target, width, code):
        if self.kind != target.spec[0] or self.size != width or self.code != code:
            return False
        if type(target) is rt.Reference:
            return True
        limits = self.scalar_choices or self.integer_bounds
        if type(target) is not rt.ConfigFieldReference or target.spec != rt.INTEGER or not limits:
            return False
        # A checked INTEGER transport may still exceed the CONFIG turn domain.
        try:
            for value in limits:
                target.validate(value)
        except rt.KarelRuntimeError:
            return False
        return True


def _binary_code(code, width, reverse):
    return '>' + code[1:] if reverse and width > 1 and code is not None else code


def editable_binary_piece(kind, formats, line, *, reverse, checked, value=None):
    if kind == 'STRING' and not formats:
        return None
    width, code = binary_format(kind, formats, line)
    if kind != 'STRING' and width != _FULL_BINARY_WIDTH.get(kind):
        return None
    # A fixed width can be tracked for an unchecked expression, but it
    # cannot prove a valid typed read (for example INTEGER's MAXINT).
    if not checked:
        return UnknownFileBytes(width)
    choices, bounds = (), None
    if kind in INTEGER_DOMAINS and value is not None:
        choices = scalar_options(value)
        bounds = integer_value_bounds(value)
        # Expressions can produce MAXINT, which an INTEGER read cannot store.
        if (kind == 'INTEGER' and (choices or value.integer_bounds is not None)
                and bounds is not None and bounds[1] == INTEGER_DOMAINS['INTEGER'][1]):
            return UnknownFileBytes(width)
    return UnknownFileBytes(width, kind, _binary_code(code, width, reverse), choices, bounds)


@dataclass(frozen=True)
class EditableAggregateWrite:
    """Captured scalar leaves of an aggregate containing editable values."""

    fields: tuple[tuple[tuple, object], ...]

    def render(self, output, formats, line):
        if output is None or not output.binary or any(type(value) is not int for value in formats):
            return None
        pieces = []
        for schema, value in self.fields:
            kind = schema[0]
            controls = (schema[1],) if kind == 'STRING' and not formats else formats
            if value is UNKNOWN:
                piece = editable_binary_piece(kind, controls, line, reverse=output.reverse, checked=True)
                if piece is None:
                    return None
            else:
                piece = rt.optional_file_piece(output, kind, value, controls, line)
            pieces.append(piece)
        return pieces


def _write_payloads(pieces, line):
    if type(pieces) not in (list, tuple) or not 1 <= len(pieces) <= 1024:
        raise rt.KarelRuntimeError('WRITE requires 1..1024 rendered items', line)
    payloads = []
    for unknown, group in groupby(pieces, key=lambda piece: type(piece) is UnknownFileBytes):
        if unknown:
            payloads.extend(group)
        else:
            payloads.append(rt._FileWritePayload(tuple(group), line))
    return payloads


def _ascii_payload(payload):
    if type(payload) is UnknownFileBytes:
        return payload.kind == 'STRING'
    return all(type(piece) is str or type(piece) is bytes and piece.isascii() for piece in payload.pieces)


def _memory_name(name):
    return (type(name) is str and not name.upper().startswith(('PIP:', 'KB:', 'WD:'))
            and not serial_address(name) and not message_address(name))


@dataclass(frozen=True)
class _CursorRange:
    minimum: int
    maximum: int
    # Pre-write bytes at the low end of the range. They are still valid
    # when read at or after this choice's actual cursor.
    unwritten: bytes = b''


def _cursor_key(cursor):
    if type(cursor) is _CursorRange:
        return cursor.minimum, cursor.maximum, cursor.unwritten
    return (-1, -1, b'') if cursor is _EOF else (cursor, cursor, b'')


@dataclass(frozen=True)
class _MemoryOutput:
    name: str
    mode: str
    binary: bool
    reverse: bool
    position: int | object
    closed: bool = False
    append_ready: bool = False
    attributes: tuple[tuple[str, int | bool | None], ...] = ()
    # One tuple of possible offsets per retained image, in image order.
    positions: tuple[tuple[int | _CursorRange | None, ...], ...] = ()

    def position_choices(self, count):
        if self.position is not UNKNOWN:
            return ((self.position,),) * count
        if len(self.positions) == count:
            return self.positions
        return None

    def at_positions(self, positions):
        rows = tuple(tuple(sorted(set(row), key=_cursor_key)) for row in positions)
        distinct = {offset for row in rows for offset in row}
        if len(distinct) == 1:
            return replace(self, position=distinct.pop(), positions=())
        if sum(map(len, rows)) > _MAX_IMAGE_ALTERNATIVES:
            rows = ()
        return replace(self, position=UNKNOWN, positions=rows)

    def with_image_positions(self, variants, choices):
        offsets = {offset for row in choices.values() for offset in row}
        if len(offsets) == 1:
            return replace(self, position=next(iter(offsets)), positions=())
        if UNKNOWN not in offsets and choices.keys() == set(variants):
            handle = self.at_positions(choices[variant] for variant in variants)
            if handle.positions:
                return handle
        # Image retention can discard the correspondence while a position
        # that is numerically the same on every path is still known.
        numeric = {variant.absolute_position(offset) for variant, row in choices.items() for offset in row}
        position = next(iter(numeric)) if len(numeric) == 1 else UNKNOWN
        return replace(self, position=position, positions=())

    def format_handle(self):
        handle = FileHandle()
        handle.binary, handle.reverse = self.binary, self.reverse
        for name, value in self.attributes:
            setattr(handle, name, value)
        return handle

    def with_attributes(self, handle):
        attributes = tuple((name, getattr(handle, name)) for name in _FILE_ATTRIBUTES)
        return replace(self, binary=handle.binary, reverse=handle.reverse, attributes=attributes)

    @property
    def appends_at_end(self):
        return self.mode in ('A', 'AP')


_FRESH_HANDLE = _MemoryOutput('', '', False, False, 0, closed=True)


@dataclass(frozen=True)
class _ByteSpan:
    start: int
    end: int
    data: bytes | None
    field: UnknownFileBytes | None = None

    def clip(self, start, end, *, tick):
        if self.start == start and self.end == end:
            return self
        data = self.data
        if data is not None:
            tick((end - start + 255) // 256)
            data = data[start - self.start:end - self.start]
        return _ByteSpan(start, end, data)

    def join(self, following, *, tick):
        if (self.end != following.start or self.field is not None or following.field is not None
                or (self.data is None) != (following.data is None)):
            return None
        data = None
        if self.data is not None:
            tick((following.end - self.start + 255) // 256)
            data = self.data + following.data
        return _ByteSpan(self.start, following.end, data)


@dataclass(frozen=True)
class _MemoryImage:
    saved_name: str | None = None
    saved_size: int | None = None
    spans: tuple[_ByteSpan, ...] = ()
    saved_available: bool = True
    uncertain_extent: tuple[int, int] = (0, 0)
    alternatives: tuple['_MemoryImage', ...] = ()
    # Text READ decodes the entire remainder. Losing byte values must not
    # also lose the distinction between ASCII and potentially binary bytes.
    ascii_only: bool = False
    # Composite images retain the dependencies even after dropping their byte variants.
    saved_origins: frozenset[str] = frozenset()

    @property
    def origins(self):
        return self.saved_origins | {self.saved_name} if self.saved_name is not None else self.saved_origins

    def variants(self):
        return self.alternatives or (self,)

    def extent(self, size):
        return self.uncertain_extent if size is UNKNOWN else (size, size)

    def sized_variants(self, size):
        if self.alternatives:
            return self.alternatives
        extent = self.extent(size)
        return (self,) if extent == self.uncertain_extent else (replace(self, uncertain_extent=extent),)

    def cursor_bounds(self, position):
        if position is _EOF:
            return self.uncertain_extent
        if type(position) is _CursorRange:
            return position.minimum, position.maximum
        return position, position

    def absolute_position(self, position):
        minimum, maximum = self.cursor_bounds(position)
        return minimum if minimum == maximum else UNKNOWN

    @property
    def retained_bytes(self):
        return sum(len(span.data) for image in self.variants() for span in image.spans if span.data is not None)

    @property
    def retained_spans(self):
        return sum(len(image.spans) for image in self.variants())

    def forget_bytes(self):
        return replace(self, spans=(), alternatives=(), saved_available=False)

    def keep_variants(self, variants, byte_budget, span_budget, *, tick):
        variants = tuple(variants)
        tick(sum(1 + len(image.origins) + image.retained_spans + (image.retained_bytes + 255) // 256
                 for image in variants))
        unique = tuple(dict.fromkeys(variants))
        fits = (len(unique) <= _MAX_IMAGE_ALTERNATIVES
                and sum(image.retained_bytes for image in unique) <= byte_budget
                and sum(image.retained_spans for image in unique) <= span_budget)
        if fits and len(unique) == 1:
            return replace(unique[0], uncertain_extent=self.uncertain_extent)
        origins = frozenset().union(*(image.origins for image in unique))
        return _MemoryImage(saved_available=False, uncertain_extent=self.uncertain_extent,
                            alternatives=unique if fits else (), ascii_only=all(image.ascii_only for image in unique),
                            saved_origins=origins)

    def with_write_extent(self, min_end, max_end):
        minimum, maximum = self.uncertain_extent
        return replace(self, uncertain_extent=(max(minimum, min_end), max(maximum, max_end)))

    def ascii_after_write(self, last_start, min_end):
        return self.ascii_only or (not self.origins and last_start == 0
                                   and min_end >= self.uncertain_extent[1])

    def _outside(self, start, end, *, tick):
        before, after = [], []
        for span in self.spans:
            if span.start < start:
                before.append(span.clip(span.start, min(span.end, start), tick=tick))
            if span.end > end:
                after.append(span.clip(max(span.start, end), span.end, tick=tick))
        return before, after

    def _replace_spans(self, before, changes, after, span_budget, *, tick):
        spans = before
        for span in (*changes, *after):
            if spans and (joined := spans[-1].join(span, tick=tick)) is not None:
                spans[-1] = joined
            else:
                spans.append(span)
        if len(spans) > span_budget:
            # A discarded write must not reveal the original saved bytes.
            recent = tuple(span for span in changes if span.data is not None or span.field is not None)[:span_budget]
            return replace(self, spans=recent, saved_available=False)
        return replace(self, spans=tuple(spans))

    def overwrite(self, start, end, payloads, handle, byte_budget, span_budget, *, tick):
        if start == end:
            return self
        before, after = self._outside(start, end, tick=tick)
        retained = sum(len(span.data) for span in (*before, *after) if span.data is not None)
        changes = []
        tick(len(payloads))
        for payload in payloads:
            if not payload.size:
                continue
            data, field = None, None
            if type(payload) is UnknownFileBytes:
                # Text publication can translate newline bytes.
                if handle.binary and payload.kind is not None:
                    field = payload
            elif span_budget and retained + payload.size <= byte_budget:
                tick((payload.size + 255) // 256)
                data = payload.to_bytes(handle)
                retained += payload.size
            stop = start + payload.size
            changes.append(_ByteSpan(start, stop, data, field))
            start = stop
        changed = self._replace_spans(before, changes, after, span_budget, tick=tick)
        return changed.with_write_extent(end, end)

    def overwrite_comparison(self, start, prefix, min_end, end, byte_budget, span_budget, *, tick):
        before, after = self._outside(start, end, tick=tick)
        retained = sum(len(span.data) for span in (*before, *after) if span.data is not None)
        if retained + len(prefix) <= byte_budget and span_budget:
            tick((len(prefix) + 255) // 256)
            split = start + len(prefix)
            changes = (_ByteSpan(start, split, prefix), _ByteSpan(split, end, None))
        else:
            changes = (_ByteSpan(start, end, None),)
        changed = self._replace_spans(before, changes, after, span_budget, tick=tick)
        return changed.with_write_extent(min_end, end)

    def overwrite_at_range(self, start, min_end, max_end, span_budget, *, tick):
        before, after = self._outside(start, max_end, tick=tick)
        # The whole possible write region shadows previous bytes. The
        # contents outside those offsets stay available for later reads.
        changed = self._replace_spans(before, (_ByteSpan(start, max_end, None),), after, span_budget, tick=tick)
        return changed.with_write_extent(min_end, max_end)

    def cursor_after_write(self, saved_files, start, min_end, max_end, *, tick):
        if start is _EOF or min_end >= self.uncertain_extent[1]:
            return _EOF
        if min_end == max_end:
            return min_end
        unwritten = b''
        if max_end <= self.uncertain_extent[0] and max_end - min_end < _MAX_CURSOR_READ_STARTS:
            unwritten = self.read_from_cursor(saved_files, start, min_end, max_end, tick=tick) or b''
        return _CursorRange(min_end, max_end, unwritten)

    def spans_in_range(self, start, end):
        left = bisect_right(self.spans, start, key=lambda span: span.end)
        right = bisect_left(self.spans, end, key=lambda span: span.start)
        return self.spans[left:right]

    def read_range(self, saved_files, start, end, *, tick):
        if start == end:
            return b""
        if self.alternatives:
            first, *others = self.alternatives
            data = first.read_range(saved_files, start, end, tick=tick)
            if data is None or any(image.read_range(saved_files, start, end, tick=tick) != data for image in others):
                return None
            return data
        length = end - start
        saved = saved_files.get(self.saved_name)
        if not self.saved_available or saved is None or len(saved) != self.saved_size:
            saved = None
        spans = self.spans_in_range(start, end)
        tick(1 + len(spans))
        chunks = []
        for span in spans:
            if span.start > start:
                if saved is None or span.start > len(saved):
                    return None
                chunks.append(memoryview(saved)[start:span.start])
                start = span.start
            if span.data is None:
                return None
            stop = min(end, span.end)
            chunks.append(memoryview(span.data)[start - span.start:stop - span.start])
            start = stop
        if start < end:
            if saved is None or end > len(saved):
                return None
            chunks.append(memoryview(saved)[start:end])
        tick(length)
        return b"".join(chunks)

    def read_from_cursor(self, saved_files, cursor, start, end, *, tick):
        if type(cursor) is _CursorRange and cursor.unwritten:
            first = start - cursor.minimum
            prefix = cursor.unwritten[first:end - cursor.minimum]
            if first >= 0 and prefix:
                tick(len(prefix))
                rest = self.read_range(saved_files, start + len(prefix), end, tick=tick)
                return None if rest is None else prefix + rest
        return self.read_range(saved_files, start, end, tick=tick)

    def known_text_end(self, saved_files, cursor, start, end, *, tick):
        if type(cursor) is _CursorRange and cursor.minimum <= start:
            start = max(start, min(end, cursor.minimum + len(cursor.unwritten)))
        saved = saved_files.get(self.saved_name)
        saved_end = self.saved_size if self.saved_available and saved is not None and len(saved) == self.saved_size else 0
        spans = self.spans_in_range(start, end)
        tick(1 + len(spans))
        for span in spans:
            if span.start > start and saved_end < span.start:
                return max(start, saved_end)
            if span.data is None:
                return max(start, span.start)
            start = min(end, span.end)
        return max(start, min(end, saved_end))

    def read_text(self, saved_files, cursor, start, *, tick):
        minimum, maximum = self.uncertain_extent
        if start > minimum:
            return None
        if minimum == maximum:
            data = self.read_from_cursor(saved_files, cursor, start, minimum, tick=tick)
            if data is not None:
                return data.decode('ascii'), True
        if not self.ascii_only:
            return None
        end = self.known_text_end(saved_files, cursor, start, minimum, tick=tick)
        data = self.read_from_cursor(saved_files, cursor, start, end, tick=tick)
        return (data.decode('ascii'), False) if data else None

    def read_binary(self, saved_files, cursor, start, end, targets, fields, reverse, *, tick):
        data = self.read_from_cursor(saved_files, cursor, start, end, tick=tick)
        editable = {}
        if data is None:
            spans = self.spans_in_range(start, end)
            tick(len(spans) + len(fields))
            window_end = cursor.minimum + len(cursor.unwritten) if type(cursor) is _CursorRange else start
            editable = {span.start: span.field for span in spans if span.field is not None and span.start >= window_end}
            if not editable:
                return None
        values = []
        position = start
        for target, (width, code) in zip(targets, fields):
            code = _binary_code(code, width, reverse)
            field = editable.get(position)
            stop = position + width
            if field is not None and field.matches(target, width, code):
                values.append(field)
            else:
                raw = (data[position - start:stop - start] if data is not None
                       else self.read_from_cursor(saved_files, cursor, position, stop, tick=tick))
                if raw is None:
                    return None
                values.append(raw.decode('ascii') if code is None else struct.unpack(code, raw)[0])
            position = stop
        return values


def join_read_values(first, second):
    joined = []
    for old, new in zip(first, second):
        if old.uninitialized != new.uninitialized:
            return None
        left, right = old.constant, new.constant
        same = type(left) is type(right) and (left.hex() == right.hex() if type(left) is float else left == right)
        if old.uninitialized or (left is not UNKNOWN and same):
            joined.append(old)
        else:
            choices = merge_scalar_choices((scalar_options(old), scalar_options(new)))
            left_bounds, right_bounds = integer_value_bounds(old), integer_value_bounds(new)
            bounds = None
            if left_bounds is not None and right_bounds is not None:
                bounds = min(left_bounds[0], right_bounds[0]), max(left_bounds[1], right_bounds[1])
            joined.append(Value(spec=old.spec, scalar_choices=choices, integer_bounds=bounds))
    return tuple(joined)


@dataclass(frozen=True)
class _OpenDescriptor:
    handle: _MemoryOutput
    size: int | object
    image: _MemoryImage


@dataclass(frozen=True)
class _DescriptorChoices:
    open_names: frozenset[str]
    may_be_closed: bool
    # Common settings retained by CLOSE, if every candidate agrees.
    after_close: _MemoryOutput | None
    opened: tuple[_OpenDescriptor, ...] = ()
    # Common settings among the candidates that are already closed.
    closed_handle: _MemoryOutput | None = None

    @property
    def definite_name(self):
        if not self.may_be_closed and len(self.open_names) == 1:
            return next(iter(self.open_names))
        return None


@dataclass(frozen=True)
class _NamespacePresence:
    present: frozenset[str] = frozenset()
    absent: frozenset[str] = frozenset()

    def intersect(self, other):
        return _NamespacePresence(self.present & other.present, self.absent & other.absent)


@dataclass(frozen=True)
class MemoryOutputs:
    """Keep descriptor lifetimes and bounded file images across synchronized slices."""

    handles: dict[FileKey, _MemoryOutput] = field(default_factory=dict)
    # None masks a deleted name. UNKNOWN preserves a live name with an unknown size.
    sizes: dict[str, int | object | None] = field(default_factory=dict)
    # Unchanged offsets can use the saved bytes. An explicit span with no
    # payload shadows those bytes when a write exceeds the retention budget.
    images: dict[str, _MemoryImage] = field(default_factory=dict)
    descriptor_choices: dict[FileKey, _DescriptorChoices] = field(default_factory=dict)
    # Sizes and images for these names describe only the states where they exist.
    maybe_missing: frozenset[str] = frozenset()

    def join(self, other, backend, *, tick):
        """Join descriptor state and the images available for each live name."""
        if self == other:
            return self
        if type(backend) is not MemoryFiles:
            return None
        compatible, choices = {}, {}
        endpoint_bytes, endpoint_spans = _MAX_IMAGE_BYTES, _MAX_IMAGE_SPANS
        keys = self.handles.keys() | other.handles.keys() | self.descriptor_choices.keys() | other.descriptor_choices.keys()
        for key in sorted(keys, key=repr):
            tick()
            first, second = self.descriptor(key), other.descriptor(key)
            # An absent predefined alias has not captured its configured binding yet.
            alias_mismatch = type(key) is str and (key in self.handles) != (key in other.handles)
            if first is not None and second is not None and not alias_mismatch:
                if first.closed and second.closed:
                    first = _FRESH_HANDLE.with_attributes(first.format_handle())
                    second = _FRESH_HANDLE.with_attributes(second.format_handle())
                if replace(first, position=second.position, positions=second.positions) == second:
                    compatible[key] = first, second
                    continue
            left, right = self.descriptor_alternatives(key), other.descriptor_alternatives(key)
            after_close = left.after_close if left.after_close == right.after_close and not alias_mismatch else None
            closed_handle = None
            if not alias_mismatch:
                if not right.may_be_closed or left.closed_handle == right.closed_handle:
                    closed_handle = left.closed_handle
                elif not left.may_be_closed:
                    closed_handle = right.closed_handle
            opened = ()
            if (not alias_mismatch and (not left.open_names or left.opened)
                    and (not right.open_names or right.opened)):
                candidates = tuple(dict.fromkeys((*left.opened, *right.opened)))
                if len(candidates) <= _MAX_IMAGE_ALTERNATIVES:
                    used_bytes = sum(case.image.retained_bytes for case in candidates)
                    used_spans = sum(case.image.retained_spans for case in candidates)
                    tick(used_spans + (used_bytes + 255) // 256)
                    if used_bytes <= endpoint_bytes and used_spans <= endpoint_spans:
                        opened = candidates
                        endpoint_bytes -= used_bytes
                        endpoint_spans -= used_spans
            choices[key] = _DescriptorChoices(left.open_names | right.open_names,
                                              left.may_be_closed or right.may_be_closed, after_close,
                                              opened, closed_handle)

        sizes, images, maybe_missing = self.join_namespace(other, backend, tick=tick)
        handles = {}
        for key, (first, second) in compatible.items():
            if first.position is not UNKNOWN and first.position == second.position:
                handles[key] = first
            elif first.closed:
                handles[key] = replace(first, position=UNKNOWN, positions=())
            else:
                name = first.name
                handles[key] = self.join_positions(first, second, other, images[name], sizes[name])
        return MemoryOutputs(handles, sizes, images, choices, maybe_missing)

    def join_namespace(self, other, backend, *, tick):
        sizes, images, maybe_missing = {}, {}, set()
        byte_budget, span_budget = _MAX_IMAGE_BYTES, _MAX_IMAGE_SPANS
        for name in sorted(self.sizes.keys() | other.sizes.keys()):
            tick()
            left, right = self.named_image(backend, name), other.named_image(backend, name)
            if left is None and right is None:
                sizes[name] = None
                continue
            if left is None or right is None or name in self.maybe_missing or name in other.maybe_missing:
                maybe_missing.add(name)
            first_size, first = left or right
            second_size, second = right or left
            lo, hi = first.extent(first_size)
            other_lo, other_hi = second.extent(second_size)
            extent = min(lo, other_lo), max(hi, other_hi)
            size = extent[0] if extent[0] == extent[1] else UNKNOWN
            image = replace(first, uncertain_extent=extent)
            if first != second or first_size != second_size:
                variants = (*first.sized_variants(first_size), *second.sized_variants(second_size))
                image = image.keep_variants(variants, byte_budget, span_budget, tick=tick)
            elif image.retained_bytes > byte_budget or image.retained_spans > span_budget:
                image = image.forget_bytes()
            byte_budget -= image.retained_bytes
            span_budget -= image.retained_spans
            sizes[name], images[name] = size, image
        return sizes, images, frozenset(maybe_missing)

    def join_positions(self, first, second, other, image, size):
        name = first.name
        candidates = {}
        unknown = replace(first, position=UNKNOWN, positions=())
        for flow, handle in ((self, first), (other, second)):
            variants = flow.images[name].sized_variants(flow.sizes[name])
            positions = handle.position_choices(len(variants))
            if positions is None:
                return unknown
            for variant, row in zip(variants, positions):
                candidates.setdefault(variant, set()).update(row)
        return first.with_image_positions(image.sized_variants(size), candidates)

    def capture(self, alias, backend, binding, line, *, tick):
        if alias in self.descriptor_choices:
            return None
        if alias in self.handles:
            return self
        return self.open(alias, backend, binding['name'], binding['mode'], line, binding.get('attributes'), tick=tick)

    def open(self, key, backend, name, mode, line, attributes=None, *, tick):
        prior = self.descriptor(key)
        if (type(backend) is not MemoryFiles or prior is None or not prior.closed or not _memory_name(name)
                or type(mode) is not str or self.busy(name) is not False):
            return None
        handle = prior.format_handle()
        for attribute, value in (attributes or {}).items():
            setattr(handle, attribute, value)
        if handle.pipe_wait is not None or handle.pipe_overflow is not None or handle.read_timeout_ms:
            return None
        backend._check(name, b'')
        mode, handle.binary = backend._access_mode(handle, mode, line)
        size = self.size_of(backend, name)
        if (size is None or name in self.maybe_missing) and mode in ('R', 'UD'):
            return None
        images = self.images
        if mode == 'W' or size is None:
            size = 0
            images = images | {name: _MemoryImage(ascii_only=True)}
        elif name in self.maybe_missing:
            present = images[name]
            maximum = present.extent(size)[1]
            empty = replace(present.forget_bytes(), uncertain_extent=(0, 0), ascii_only=True)
            image = replace(present, uncertain_extent=(0, maximum))
            image = image.keep_variants((*present.sized_variants(size), empty),
                                        *self.image_budget(name, tick=tick), tick=tick)
            size = UNKNOWN if maximum else 0
            images = images | {name: image}
        elif name not in images:
            images = images | {name: _MemoryImage(saved_name=name, saved_size=size)}
        position = _EOF if mode in ('A', 'AP') or size == 0 else 0
        output = replace(prior, name=name, mode=mode, position=position, closed=False,
                         append_ready=False, positions=()).with_attributes(handle)
        return replace(self, handles=self.handles | {key: output}, sizes=self.sizes | {name: size}, images=images,
                       maybe_missing=self.maybe_missing - {name})

    def size_of(self, backend, name):
        if name in self.sizes:
            return self.sizes[name]
        initial = backend.files.get(name)
        return len(initial) if initial is not None else None

    def named_image(self, backend, name):
        size = self.size_of(backend, name)
        if size is None:
            return None
        return size, self.images.get(name, _MemoryImage(saved_name=name, saved_size=size))

    def busy(self, name, *, excluding=None):
        """Return None when the retained descriptor states disagree about a lock."""
        if any(key != excluding and output.name == name and not output.closed
               for key, output in self.handles.items()):
            return True
        possible = False
        for key, choices in self.descriptor_choices.items():
            if key != excluding and name in choices.open_names:
                if choices.definite_name == name:
                    return True
                possible = True
        return None if possible else False

    def definite_open_names(self):
        names = {output.name for output in self.handles.values() if not output.closed}
        names.update(name for choices in self.descriptor_choices.values() if (name := choices.definite_name) is not None)
        return names

    def possible_open_names(self):
        return {name for choices in self.descriptor_choices.values() for name in choices.open_names}

    def image_budget(self, name, *, tick):
        others = [image for path, image in self.images.items() if path != name]
        used_spans = sum(image.retained_spans for image in others)
        tick(used_spans)
        used_bytes = sum(image.retained_bytes for image in others)
        return _MAX_IMAGE_BYTES - used_bytes, _MAX_IMAGE_SPANS - used_spans

    def manage_cases(self, backend, operation, operands, *, tick):
        if type(backend) is not MemoryFiles:
            return None
        direct = self.manage_known_locks(backend, operation, operands, tick=tick)
        if direct is not None or not self.descriptor_choices:
            return direct

        outcomes = []
        states = self.management_lock_states(operation, operands, tick=tick)
        for state in states:
            results = state.manage_known_locks(backend, operation, operands, tick=tick)
            if results is None or len(outcomes) + len(results) > MAX_SERVICE_CASES:
                return None
            outcomes.extend(results)
        return tuple(outcomes) or None

    def management_lock_states(self, operation, operands, *, tick):
        """Resolve retained locks by discarding assignments with duplicate owners."""
        names = operands[:1] if operation in ('DELETE_FILE', 'MOVE_FILE', 'PRINT_FILE') else operands[:2]
        if any(type(name) is not str for name in names):
            return ()
        batch = (operation == 'MOVE_FILE' or operation != 'PRINT_FILE'
                 and any('*' in name or '?' in name for name in names))
        groups = self.management_lock_groups(None if batch else names, tick=tick)
        if not groups or any(not choices.opened for _, choices in groups):
            return ()

        assignments = self.management_lock_assignments(groups, tick=tick)
        if not assignments:
            return ()
        states = []
        for assignment in assignments:
            state = self
            for key, endpoint in assignment:
                state = (state.refine_uninit(key, True) if endpoint is None
                         else state.restore_open_descriptor(key, endpoint, tick=tick))
                if state is None:
                    return ()
            states.append(state)
        return tuple(states)

    def management_lock_groups(self, names, *, tick):
        choices_by_key = {}
        keys_by_name = {}
        for key, choices in self.descriptor_choices.items():
            tick(1 + len(choices.open_names))
            if choices.open_names and choices.definite_name is None:
                choices_by_key[key] = choices
                for name in choices.open_names:
                    keys_by_name.setdefault(name, []).append(key)
        if names is None:
            return tuple(choices_by_key.items())

        # An exact-name operation also depends on descriptors competing for
        # any endpoint of a selected descriptor, even outside its operands.
        selected, visited = set(), set()
        pending = list(names)
        while pending:
            name = pending.pop()
            if name in visited:
                continue
            visited.add(name)
            for key in keys_by_name.get(name, ()):
                tick()
                if key not in selected:
                    selected.add(key)
                    pending.extend(choices_by_key[key].open_names)
        return tuple((key, choices) for key, choices in choices_by_key.items() if key in selected)

    def management_lock_assignments(self, groups, *, tick):
        # Ownership is exclusive for exact memory names. Case folding for
        # wildcard and move operations belongs to their respective planners.
        states = [((), frozenset(self.definite_open_names()))]
        examined = 0
        for key, choices in groups:
            following = []
            endpoints = (*choices.opened, None) if choices.may_be_closed else choices.opened
            for assignment, reserved in states:
                for endpoint in endpoints:
                    examined += 1
                    tick()
                    if examined > _MAX_DESCRIPTOR_LOCK_SEARCH:
                        return ()
                    if endpoint is None:
                        following.append(((*assignment, (key, None)), reserved))
                    elif endpoint.handle.name not in reserved:
                        following.append(((*assignment, (key, endpoint)), reserved | {endpoint.handle.name}))
            if not following:
                return ()
            states = following
        return tuple(assignment for assignment, _ in states) if len(states) <= _MAX_DESCRIPTOR_LOCK_CASES else ()

    def manage_known_locks(self, backend, operation, operands, *, tick):
        if operation == 'MOVE_FILE':
            return self.move_cases(backend, operands[0], tick=tick)
        if operation == 'PRINT_FILE':
            result = self.print_file(backend, *operands, tick=tick)
            return (result,) if result is not None else None
        deleting = operation == 'DELETE_FILE'
        copying = operation == 'COPY_FILE'
        names = operands[:1] if deleting else operands[:2]
        flags = operands[len(names):]
        if any(not _memory_name(name) for name in names) or any(type(flag) is not bool for flag in flags):
            return None
        if any('*' in name or '?' in name for name in names):
            return self.manage_wildcard_cases(backend, operation, operands, tick=tick)
        source = names[0]
        if not deleting:
            target = names[1]
            if copying:
                backend._check(source, b'')
            backend._check(target, b'')
        busy = [self.busy(name) for name in names]
        if any(state is True for state in busy):
            return ((self, 3, ()),)
        if any(state is None for state in busy):
            return None

        overwrite = copying and flags[0]
        optional = self.maybe_missing.intersection(names)
        if overwrite and source != target:
            optional -= {target}
        namespace = {name: self.size_of(backend, name) for name in optional}
        outcomes = []
        for visible in self.namespace_cases(namespace, tick=tick):
            present = optional.intersection(visible)
            state = self.refine_namespace_presence(_NamespacePresence(present, optional - present), tick=tick)
            outcomes.append(state.manage_exact(backend, names, copying=copying, overwrite=overwrite, tick=tick))
        return tuple(outcomes) or None

    def manage_exact(self, backend, names, *, copying, overwrite, tick):
        source = names[0]
        if self.size_of(backend, source) is None:
            return self, 1, ()
        dependencies = self.saved_dependencies(backend, names)
        target = names[1] if len(names) == 2 else None
        if target is not None and not overwrite and self.size_of(backend, target) is not None:
            return self, 2, dependencies
        changes = ((source, target),)
        updated = self.apply_file_changes(backend, changes, copying=copying, tick=tick)
        return updated, 0, dependencies

    def namespace(self, backend, *, tick):
        tick(len(backend.files) + len(self.sizes))
        namespace = {name: len(data) for name, data in backend.files.items()}
        namespace.update(self.sizes)
        return {name: size for name, size in namespace.items() if size is not None}

    def namespace_cases(self, namespace, *, tick):
        """Yield the namespaces allowed by the bounded file-presence facts."""
        optional = sorted(self.maybe_missing & namespace.keys())
        if (1 << len(optional)) > _MAX_NAMESPACE_CASES:
            return
        yield namespace
        for absent in product((False, True), repeat=len(optional)):
            if any(absent):
                missing = {name for name, omit in zip(optional, absent) if omit}
                tick(len(namespace))
                yield {name: size for name, size in namespace.items() if name not in missing}

    def list_pages(self, backend, pattern, skip, form, capacity, member, *, tick, line):
        if type(backend) is not MemoryFiles or not _memory_name(pattern) or type(skip) is not int or type(form) is not int:
            return None
        if skip < 0 or form not in (0, 1, 2, 3, 4):
            return {(2, ()): _NamespacePresence()}
        namespace = self.namespace(backend, tick=tick)
        matches = memory_file_list_matches(namespace, pattern, check=tick)
        matched = {name: namespace[name] for name in matches}
        possible = self.maybe_missing.intersection(matched)
        pages = {}
        count = 0
        for visible in self.namespace_cases(matched, tick=tick):
            page_names = tuple(visible)[skip:skip + capacity]
            present = possible.intersection(visible)
            presence = _NamespacePresence(present, possible - present)
            options = self.listing_size_choices(visible, page_names, tick=tick) if form == 4 else ()
            if options is None:
                return None
            for sizes in product(*options):
                count += 1
                if count > _MAX_NAMESPACE_CASES:
                    return None
                page = memory_file_list_page(page_names, dict(zip(page_names, sizes)), form, member, check=tick,
                                             line=line)
                pages[page] = pages.get(page, presence).intersect(presence)
        return pages or None

    def refine_namespace_presence(self, presence, *, tick):
        tick(len(presence.absent) * (len(self.handles) + len(self.descriptor_choices)))
        # Keep names with possible open handles until those handles can be refined together.
        absent = {name for name in presence.absent if self.busy(name) is False}
        remaining = self.maybe_missing - presence.present - absent
        if absent:
            tick(len(self.images))
            return replace(self, sizes=self.sizes | dict.fromkeys(absent),
                           images={name: image for name, image in self.images.items() if name not in absent},
                           maybe_missing=remaining)
        return replace(self, maybe_missing=remaining) if remaining != self.maybe_missing else self

    def listing_size_choices(self, namespace, matches, *, tick):
        choices = []
        count = 1
        for name in matches:
            tick()
            size = namespace[name]
            if type(size) is int:
                choices.append((size,))
                continue
            lengths = set()
            for image in self.images[name].sized_variants(size):
                minimum, maximum = image.uncertain_extent
                if maximum - minimum >= _MAX_NAMESPACE_CASES:
                    return None
                lengths.update(range(minimum, maximum + 1))
            count *= len(lengths)
            if count > _MAX_NAMESPACE_CASES:
                return None
            choices.append(tuple(sorted(lengths)))
        return choices

    def manage_wildcard_cases(self, backend, operation, operands, *, tick):
        tick(len(self.handles) + len(self.descriptor_choices))
        namespace = self.namespace(backend, tick=tick)
        busy = {name.casefold() for name in self.definite_open_names()}
        # The wildcard copy byte cap needs an upper bound even for unknown sizes.
        bounded_sizes = {name: backend.limit if size is UNKNOWN else size for name, size in namespace.items()}
        # Extra locks can block the plan but never change its successful destinations.
        additional = {name.casefold() for name in self.possible_open_names()} - busy

        def evaluate(namespace):
            plan = memory_wildcard_plan(operation, operands, namespace, busy, tick=tick)
            if additional and memory_wildcard_plan(operation, operands, namespace, busy | additional, tick=tick) != plan:
                return None
            return plan

        return self.file_batch_cases(backend, bounded_sizes, evaluate, copying=operation == 'COPY_FILE', tick=tick)

    def move_cases(self, backend, specification, *, tick):
        if type(specification) is not str:
            return None
        namespace = self.namespace(backend, tick=tick)
        open_names = self.definite_open_names()
        tick(len(self.handles) + len(self.descriptor_choices))
        additional = self.possible_open_names() - open_names

        def evaluate(names):
            plan = memory_move_plan(specification, names, open_names, check=tick)
            if additional and memory_move_plan(specification, names, [*open_names, *additional], check=tick) != plan:
                return None
            return plan

        return self.file_batch_cases(backend, namespace, evaluate, copying=False, tick=tick)

    def file_batch_cases(self, backend, namespace, evaluate, *, copying, tick):
        """Validate every candidate before applying the corresponding atomic batch."""
        optional = self.maybe_missing.intersection(namespace)
        plans = {}
        for visible in self.namespace_cases(namespace, tick=tick):
            result = evaluate(visible)
            if result is None:
                return None
            code, changes = result
            plan = code, tuple(changes)
            present = optional.intersection(visible)
            presence = _NamespacePresence(present, optional - present)
            plans[plan] = plans.get(plan, presence).intersect(presence)

        outcomes = []
        for (code, changes), presence in plans.items():
            state = self.refine_namespace_presence(presence, tick=tick) if len(plans) > 1 else self
            names = tuple(name for pair in changes for name in pair if name is not None)
            for name in names:
                backend._check(name, b'')
            # Each batch status depends on the whole namespace, even with no matches.
            dependencies = (None, *state.saved_dependencies(backend, names))
            if code == 0:
                state = state.apply_file_changes(backend, changes, copying=copying, tick=tick)
            outcomes.append((state, code, dependencies))
        return tuple(outcomes) or None

    def named_snapshot(self, backend, name, *, allow_missing=False):
        if not _memory_name(name):
            return None
        backend._check(name, b'')
        busy = self.busy(name)
        if busy is None:
            return None
        if busy:
            return 3, None, None
        if not allow_missing and name in self.maybe_missing:
            return None
        snapshot = self.named_image(backend, name)
        if snapshot is None:
            return 1, None, None
        size, image = snapshot
        return 0, size, image

    def print_file(self, backend, name, nowait, *, tick):
        if type(nowait) is not bool:
            return None
        snapshot = self.named_snapshot(backend, name, allow_missing=True)
        if snapshot is None:
            return None
        code, size, image = snapshot
        if code:
            return self, code, ()
        for variant in image.sized_variants(size):
            minimum, maximum = variant.uncertain_extent
            if minimum != maximum:
                return None
            data = variant.read_range(backend.files, 0, minimum, tick=tick)
            if data is None or not data.isascii():
                return None
            # Discovery validates the text without making any console or FILE writes.
            tick((len(data) + 253) // 254)
        dependencies = tuple(sorted(image.origins))
        code = Value(spec=['INTEGER'], scalar_choices=(0, 1)) if name in self.maybe_missing else 0
        return self, code, dependencies

    def compare(self, backend, left, right, file_key, ascii_flag, line, *, tick):
        if type(backend) is not MemoryFiles or type(ascii_flag) is not bool:
            return None
        output = self.descriptor(file_key)
        if output is None or output.closed or output.mode == 'R':
            return None
        sources = []
        for name in (left, right):
            snapshot = self.named_snapshot(backend, name)
            if snapshot is None:
                return None
            code, size, image = snapshot
            if code:
                return self, code, None, ()
            sources.append((size, image))
        dependencies = tuple(sorted(frozenset().union(*(image.origins for _, image in sources))))
        sites = self.write_sites(output)
        if sites is None:
            return None
        if output.mode == 'UD':
            capacity = min(max(0, variant.uncertain_extent[0] - last) for variant, _, _, last in sites)
        else:
            capacity = min(backend.limit - last for _, _, _, last in sites)
        eol = output.format_handle().eol
        if left == right and not ascii_flag:
            # A closed file compared with itself is equal for any input bytes.
            data = (b'', b'')
        else:
            data = tuple(image.read_range(backend.files, 0, length, tick=tick)
                         if length is not UNKNOWN and not image.origins else None
                         for length, image in sources)
        if None in data:
            # Editable data can invalidate ASCII decoding or the start/capacity
            # derived from a seeded destination's cursor and length.
            if ascii_flag or self.images[output.name].origins:
                return None
            max_offset = max(backend.limit if source.origins else source.extent(length)[1]
                             for length, source in sources)
            prefix, min_size, max_size = binary_comparison_bounds(left, right, max_offset, eol)
            if max_size > capacity:
                return None
            budget = self.image_budget(output.name, tick=tick)
            site_budget = tuple(limit // len(sites) for limit in budget)
            changes = []
            for variant, start, first, last in sites:
                min_end, max_end = first + min_size, last + max_size
                if first == last:
                    changed = variant.overwrite_comparison(first, prefix, min_end, max_end, *site_budget, tick=tick)
                else:
                    changed = variant.overwrite_at_range(first, min_end, max_end, site_budget[1], tick=tick)
                changed = replace(changed, ascii_only=variant.ascii_after_write(last, min_end))
                position = variant.cursor_after_write(backend.files, start, min_end, max_end, tick=tick)
                changes.append((changed, position))
            updated = self.publish_write(file_key, output, changes, bool(min_size), *budget, tick=tick)
            return updated, 0, UNKNOWN, dependencies
        count, report = comparison_report(left, right, *data, ascii_flag, capacity, eol, line, check=tick)
        updated = self.write(file_key, backend, [report], line, tick=tick)
        return None if updated is None else (updated, 0, count, dependencies)

    def saved_dependencies(self, backend, names):
        # A copy or rename keeps the original saved input address.
        dependencies = set()
        for name in names:
            image = self.images.get(name)
            if image is not None:
                dependencies.update(image.origins)
            elif name not in self.sizes and name in backend.files:
                dependencies.add(name)
        return tuple(sorted(dependencies))

    def apply_file_changes(self, backend, changes, *, copying, tick):
        sizes, images = self.sizes.copy(), self.images.copy()
        maybe_missing = set(self.maybe_missing)
        if copying:
            byte_budget, span_budget = self.image_budget(None, tick=tick)
        for source, target in changes:
            tick()
            if target is not None:
                source_size = self.size_of(backend, source)
                image = self.images.get(source)
                if image is None:
                    image = _MemoryImage(saved_name=source, saved_size=source_size)
                if copying:
                    previous = images.get(target)
                    if previous is not None:
                        byte_budget += previous.retained_bytes
                        span_budget += previous.retained_spans
                    tick(image.retained_spans)
                    retained_bytes = image.retained_bytes
                    if retained_bytes <= byte_budget and image.retained_spans <= span_budget:
                        byte_budget -= retained_bytes
                        span_budget -= image.retained_spans
                    else:
                        image = image.forget_bytes()
                images[target] = image
                sizes[target] = source_size
                maybe_missing.discard(target)
            if not copying:
                sizes[source] = None
                images.pop(source, None)
                maybe_missing.discard(source)
        return replace(self, sizes=sizes, images=images, maybe_missing=frozenset(maybe_missing))

    def descriptor(self, key):
        if key in self.descriptor_choices:
            return None
        return self.handles.get(key, _FRESH_HANDLE)

    def descriptor_alternatives(self, key):
        choices = self.descriptor_choices.get(key)
        if choices is not None:
            return choices
        handle = self.handles.get(key, _FRESH_HANDLE)
        names = frozenset() if handle.closed else frozenset((handle.name,))
        opened = () if handle.closed else (_OpenDescriptor(handle, self.sizes[handle.name], self.images[handle.name]),)
        retained = _FRESH_HANDLE.with_attributes(handle.format_handle())
        return _DescriptorChoices(names, handle.closed, retained, opened, retained if handle.closed else None)

    def open_descriptor_states(self, key, *, tick):
        """Restore each open endpoint together with its cursor and file image."""
        choices = self.descriptor_choices[key]
        if choices.may_be_closed or not choices.opened:
            return ()
        states = []
        for case in choices.opened:
            state = self.restore_open_descriptor(key, case, tick=tick)
            if state is None:
                return ()
            states.append(state)
        return tuple(states)

    def restore_open_descriptor(self, key, case, *, tick):
        name = case.handle.name
        byte_budget, span_budget = self.image_budget(name, tick=tick)
        if (self.busy(name, excluding=key) is True or case.image.retained_bytes > byte_budget
                or case.image.retained_spans > span_budget):
            return None
        remaining = self.descriptor_choices.copy()
        del remaining[key]
        return replace(self, handles=self.handles | {key: case.handle},
                       sizes=self.sizes | {name: case.size}, images=self.images | {name: case.image},
                       descriptor_choices=remaining, maybe_missing=self.maybe_missing - {name})

    def uninit(self, key):
        choices = self.descriptor_choices.get(key)
        if choices is None:
            return Value(self.descriptor(key).closed, spec=['BOOLEAN'])
        if choices.may_be_closed and choices.open_names:
            return Value(spec=['BOOLEAN'], scalar_choices=(False, True))
        return Value(choices.may_be_closed, spec=['BOOLEAN'])

    def refine_uninit(self, key, closed):
        choices = self.descriptor_choices.get(key)
        if choices is None or not choices.may_be_closed or not choices.open_names:
            return self
        remaining = self.descriptor_choices.copy()
        if closed:
            if choices.closed_handle is None:
                remaining[key] = _DescriptorChoices(frozenset(), True, None)
            else:
                del remaining[key]
                return replace(self, handles=self.handles | {key: choices.closed_handle}, descriptor_choices=remaining)
        else:
            after_close = choices.after_close
            if after_close is None and choices.opened:
                settings = {_FRESH_HANDLE.with_attributes(case.handle.format_handle()) for case in choices.opened}
                if len(settings) == 1:
                    after_close = settings.pop()
            remaining[key] = replace(choices, may_be_closed=False, after_close=after_close, closed_handle=None)
        return replace(self, descriptor_choices=remaining)

    def close(self, key):
        output = self.descriptor(key)
        if output is None:
            choices = self.descriptor_choices[key]
            if choices.may_be_closed:
                return None
            remaining = self.descriptor_choices.copy()
            if choices.after_close is None:
                remaining[key] = _DescriptorChoices(frozenset(), True, None)
                return replace(self, descriptor_choices=remaining)
            del remaining[key]
            return replace(self, handles=self.handles | {key: choices.after_close}, descriptor_choices=remaining)
        if output.closed:
            return None
        return replace(self, handles=self.handles | {key: replace(output, position=0, closed=True, positions=())})

    def write_sites(self, output):
        """Resolve the write offsets, using EOF bounds when the cursor follows the file length."""
        variants = self.images[output.name].sized_variants(self.sizes[output.name])
        positions = ((_EOF,),) * len(variants) if output.appends_at_end else output.position_choices(len(variants))
        if positions is None:
            return None
        return tuple((variant, start, *variant.cursor_bounds(start))
                     for variant, offsets in zip(variants, positions) for start in offsets)

    def publish_write(self, key, output, changes, nonempty, byte_budget, span_budget, *, tick):
        # A single image may have several cursors, and separate images may
        # become identical after a write. Coalesce by the updated image.
        positions = {}
        for variant, end in changes:
            positions.setdefault(variant, set()).add(end)
        if len(positions) == 1:
            image = next(iter(positions))
            extent = image.uncertain_extent
        else:
            extent = (min(variant.uncertain_extent[0] for variant in positions),
                      max(variant.uncertain_extent[1] for variant in positions))
            image = replace(self.images[output.name], uncertain_extent=extent)
            image = image.keep_variants(positions, byte_budget, span_budget, tick=tick)
        size = extent[0] if extent[0] == extent[1] else UNKNOWN
        name = output.name
        append_ready = output.append_ready or (output.mode == 'AP' and nonempty)
        handle = replace(output.with_image_positions(image.variants(), positions), append_ready=append_ready)
        return replace(self, handles=self.handles | {key: handle}, sizes=self.sizes | {name: size},
                       images=self.images | {name: image})

    def write(self, key, backend, pieces, line, *, tick):
        output = self.descriptor(key)
        if type(backend) is not MemoryFiles or output is None or output.closed:
            return None
        sites = self.write_sites(output)
        if sites is None:
            return None
        payloads = _write_payloads(pieces, line)
        width = sum(payload.size for payload in payloads)
        for variant, start, _, last in sites:
            # Validate capacity at the largest write offset. Only an EOF
            # start is known to move in step with this version's length.
            current_size = last if start is _EOF else variant.uncertain_extent[0]
            backend._write_start(replace(output, position=last), current_size, width, line)
        budget = self.image_budget(output.name, tick=tick)
        site_budget = tuple(limit // len(sites) for limit in budget)
        handle = output.format_handle()
        ascii_payload = all(_ascii_payload(payload) for payload in payloads)
        changes = []
        for variant, start, first, last in sites:
            min_end, max_end = first + width, last + width
            if not width:
                changed = variant
            elif first == last:
                changed = variant.overwrite(first, max_end, payloads, handle, *site_budget, tick=tick)
            else:
                changed = variant.overwrite_at_range(first, min_end, max_end, site_budget[1], tick=tick)
            if width:
                changed = replace(changed, ascii_only=ascii_payload and variant.ascii_after_write(last, min_end))
            position = variant.cursor_after_write(backend.files, start, min_end, max_end, tick=tick)
            changes.append((changed, position))
        return self.publish_write(key, output, changes, bool(width), *budget, tick=tick)

    def read(self, key, backend, targets, formats, breaks, line, *, tick):
        """Validate the whole READ for every retained image before publishing facts."""
        output = self.descriptor(key)
        if (type(backend) is not MemoryFiles or output is None or output.closed or output.mode in ('W', 'A')
                or output.mode == 'AP' and not output.append_ready or dict(output.attributes).get('xml')):
            return None
        image = self.images[output.name]
        rt._read_line_breaks(len(targets), breaks, line)
        variants = image.sized_variants(self.sizes[output.name])
        positions = output.position_choices(len(variants))
        if positions is None:
            return None
        fields = None
        if output.binary:
            if breaks:
                return None
            fields = binary_read_fields(targets, formats, line)
            width = sum(width for width, _ in fields)
        else:
            attributes = dict(output.attributes)
            terminator = attributes.get('eol')
            field_mode = attributes.get('field', False)
            target_specs = [dict(type=target.spec[0], type_spec=target.spec, format_specifiers=controls)
                            for target, controls in zip(targets, formats)]
            request = dict(targets=target_specs, line_breaks=breaks)

        def decode(variant, cursor, start):
            minimum, maximum = variant.uncertain_extent
            if fields is not None:
                end = start + width
                if end > minimum:
                    return None
                values = variant.read_binary(backend.files, cursor, start, end, targets, fields, output.reverse,
                                             tick=tick)
                if values is None:
                    return None
            else:
                capture = variant.read_text(backend.files, cursor, start, tick=tick)
                if capture is None:
                    return None
                text, final = capture
                options = dict(terminator=terminator, field_mode=field_mode, final=final)
                reader = rt.TextInput(text, **options)
                values = reader(request)
                if not final and reader.offset == len(text):
                    if terminator in (None, 10, 13) and text.endswith('\r'):
                        return None  # The consumed CR may be followed by LF.
                    if text.endswith("'"):
                        # A following quote may escape the apparent closing quote.
                        tick(len(text) + 1)
                        probe = rt.TextInput(text + "'", **options)
                        if probe(request) != values or probe.offset != reader.offset:
                            return None
                end = start + reader.offset
            for target, value in zip(targets, values):
                if type(value) is UnknownFileBytes:
                    rt._validate_read_target(target, line)
                else:
                    rt._validate_read_value(target, value, line)
            raw = [UNKNOWN if type(value) is UnknownFileBytes else value for value in values]
            prepared = rt._prepare_read_values(targets, raw, line)
            checked = []
            for target, original, value in zip(targets, values, prepared):
                spec = target.spec
                if type(original) is UnknownFileBytes:
                    checked.append(Value(spec=spec, scalar_choices=original.scalar_choices,
                                         integer_bounds=original.integer_bounds))
                else:
                    result = rt.checked(spec, value, line)
                    uninitialized = result is rt.UNINITIALIZED
                    checked.append(Value(UNKNOWN if uninitialized else result, complete=not uninitialized,
                                         spec=spec, uninitialized=uninitialized))
            return tuple(checked), end

        checked = None
        ends = []
        budget = _MAX_CURSOR_READ_STARTS
        for variant, offsets in zip(variants, positions):
            stops = []
            for offset in offsets:
                first, last = variant.cursor_bounds(offset)
                budget -= last - first + 1
                if budget < 0:
                    return None
                following = []
                for start in range(first, last + 1):
                    batch = decode(variant, offset, start)
                    if batch is None:
                        return None
                    values, stop = batch
                    checked = values if checked is None else join_read_values(checked, values)
                    if checked is None:
                        return None
                    following.append(stop)
                minimum, maximum = min(following), max(following)
                if minimum == maximum:
                    stops.append(_EOF if minimum == variant.uncertain_extent[1] else minimum)
                else:
                    unwritten = offset.unwritten[minimum - first:] if type(offset) is _CursorRange else b''
                    stops.append(_CursorRange(minimum, maximum, unwritten))
            ends.append(stops)
        handle = output.at_positions(ends)
        updated = replace(self, handles=self.handles | {key: handle})
        # Keep values from seeded files editable even after an overwrite.
        return updated, checked, tuple(sorted(image.origins))

    def set_attribute(self, key, attribute, value, line):
        output = self.descriptor(key)
        if output is None or not output.closed:
            return None
        handle = output.format_handle()
        set_file_attribute(handle, attribute, value, line=line)
        return replace(self, handles=self.handles | {key: output.with_attributes(handle)})

    def seek(self, key, requested):
        output = self.descriptor(key)
        if output is None or output.closed or dict(output.attributes).get('xml'):
            return None
        if requested < -1:
            return self, 2
        image = self.images[output.name]
        minimum, maximum = image.extent(self.sizes[output.name])
        if requested > maximum:
            return self, 2
        if requested > minimum:
            return None
        position = _EOF if requested in (-1, maximum) else requested
        handle = replace(output, position=position, positions=())
        return replace(self, handles=self.handles | {key: handle}), 0

    def query(self, key, name):
        # The modeled lifecycle and successful writes leave IO_STATUS at zero.
        if name == 'IO_STATUS':
            return Value(0, spec=['INTEGER'])
        output = self.descriptor(key)
        if output is None or output.closed:
            return None
        variants = self.images[output.name].sized_variants(self.sizes[output.name])
        positions = output.position_choices(len(variants))
        if positions is None:
            return Value(spec=['INTEGER'])
        bounds = []
        for image, offsets in zip(variants, positions):
            for offset in offsets:
                first, last = image.cursor_bounds(offset)
                if name == 'GET_FILE_POS':
                    bounds.append((first, last))
                elif offset is _EOF:
                    bounds.append((0, 0))
                else:
                    minimum, maximum = image.uncertain_extent
                    bounds.append((max(0, minimum - last), maximum - first))
        minimum = min(lo for lo, _ in bounds)
        maximum = max(hi for _, hi in bounds)
        if minimum == maximum:
            return Value(minimum, spec=['INTEGER'])
        choices = merge_scalar_choices((lo,) if lo == hi else () for lo, hi in bounds)
        return Value(spec=['INTEGER'], scalar_choices=choices, integer_bounds=(minimum, maximum))
