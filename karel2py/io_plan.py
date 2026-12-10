"""Source-order READ and WRITE captures shared by Python lowering and discovery."""

from dataclasses import dataclass
from operator import attrgetter, itemgetter


@dataclass(frozen=True)
class ReadDestination:
    target: object
    formats: tuple


@dataclass(frozen=True)
class ReadPlan:
    destinations: tuple[ReadDestination, ...]
    line_breaks: tuple[int, ...]
    # Older input contracts leave PATH selection to the analyzer.
    path_destinations: tuple[int, ...] | None = None


def _plan(items, parts, path_destinations=None):
    destinations, line_breaks = [], []
    for item in items:
        kind, operands = parts(item)
        if kind == 'read_cr':
            line_breaks.append(len(destinations))
        elif kind == 'read_item':
            target, *formats = operands
            destinations.append(ReadDestination(target, tuple(formats)))
        else:
            destinations.append(ReadDestination(item, ()))
    return ReadPlan(tuple(destinations), tuple(line_breaks), path_destinations)


def source_read_plan(statement):
    return _plan(statement.args, attrgetter('kind', 'args'))


def contract_read_plan(statement):
    paths = statement.get('read_path_destinations')
    return _plan(statement['args'], itemgetter('kind', 'args'), None if paths is None else tuple(paths))


@dataclass(frozen=True)
class WriteCapture:
    data_type: str | None = None
    collection: list | tuple | None = None
    # Absent in older input contracts.
    path_selected: bool | None = None


@dataclass(frozen=True)
class WriteItem:
    source: object
    operands: tuple
    capture: WriteCapture = WriteCapture()

    @property
    def line_break(self):
        return not self.operands


def source_write_plan(statement):
    return tuple(WriteItem(item, tuple(item.args)) for item in statement.args)


def contract_write_item(item):
    capture = WriteCapture(item.get('write_type'), item.get('write_collection'), item.get('write_path_selected'))
    return WriteItem(item, tuple(item['args']), capture)


def contract_write_plan(statement):
    return tuple(contract_write_item(item) for item in statement['args'])
