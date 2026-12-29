# SPDX-License-Identifier: Apache-2.0
"""Compose direct handler borrowing with the coroutine backend."""

from lower import Diagnostic, Program as Direct
from suspend import Program as Suspended
import mixed


class Program:
    def __init__(self, source, crate="app", deps=()):
        suspending = set()
        for dep in deps:
            if dep.get('format') != 'rattle-combined-1':
                raise Diagnostic("expected a combined dependency")
            for op in dep['suspended']['operations']:
                suspending.add(dep['crate'] + '::' + op.split('.')[0])
        self.direct = Direct(source, crate, [dep['direct'] for dep in deps],
                             suspending=suspending)
        self.suspended = Suspended(self.direct.emit(),crate,
                                   [dep['suspended'] for dep in deps])
        # Branch inference may replace the executable plan. Export the
        # original source fingerprint to dependencies in either case.
        self._declared = self.suspended
        self.code = self.suspended.emit()
        mixed.link(self.direct, self.suspended, self.code)

    def summary(self):
        return dict(format='rattle-combined-1',crate=self.direct.crate,
                    direct=self.direct.summary(),suspended=self._declared.summary())

    def emit(self):
        return self.code
