# SPDX-License-Identifier: Apache-2.0
"""Compose direct handler borrowing with coroutine or local one-shot dispatch."""

from lower import Diagnostic, Program as Direct
from suspend import Program as Suspended
from local_transfer import Program as Local
import mixed


class Program:
    backend = Suspended
    format = 'rattle-combined-1'

    def __init__(self, source, crate="app", deps=()):
        suspending = set()
        for dep in deps:
            if dep.get('format') != self.format:
                raise Diagnostic("expected a combined dependency")
            for op in self.row(dep)['operations']:
                suspending.add(dep['crate'] + '::' + op.split('.')[0])
        self.direct = Direct(source, crate, [dep['direct'] for dep in deps],
                             suspending=suspending)
        self.suspended = self.backend(self.direct.emit(), crate,
                                      [dep['suspended'] for dep in deps])
        # Branch inference may replace the executable plan. Export the
        # original source fingerprint to dependencies in either case.
        self._declared = self.suspended
        self.code = self.suspended.emit()
        mixed.link(self.direct, self.suspended, self.code)

    @staticmethod
    def row(dep):
        return dep['suspended']

    def summary(self):
        return dict(format=self.format, crate=self.direct.crate,
                    direct=self.direct.summary(),suspended=self._declared.summary())

    def emit(self):
        return self.code


class LocalProgram(Program):
    backend = Local
    format = 'rattle-combined-local-1'

    @staticmethod
    def row(dep):
        return dep['suspended']['row']
