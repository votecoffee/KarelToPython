"""Shared fixtures for saved-project translation and replay tests."""
from pathlib import Path
import tempfile
import unittest

from karel2py import translate


class ProjectRunFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.document = self.folder / 'session.run.json'

    def module(self, program, body='', declarations='VAR n,s:INTEGER', routines='', *, cooperative=True):
        source = f'PROGRAM {program} {declarations} {routines} BEGIN {body} END {program}'
        path = self.folder / (program.lower() + '.py')
        path.write_bytes(translate(source, cooperative=cooperative).python_source.encode())
        return path
