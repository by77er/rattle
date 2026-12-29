# SPDX-License-Identifier: Apache-2.0
"""Run both verified executables against an independent catalog table."""
import hashlib
from itertools import product
from pathlib import Path
import struct
import subprocess
import sys


def expected(preview, rows):
    cents = 0
    audit = []
    for code, units in rows:
        if code in (10, 20):
            price = {10: 25, 20: 10}[code]
        elif preview and code in (91, 92):
            price = {91: 25, 92: 10}[code]
            audit.append(code)
        else:
            return struct.pack('<BI3s', 0, 0, bytes(audit))
        cents += price * units
    return struct.pack('<BI3s', 1, cents, bytes(audit))


def check(root):
    for name in ('explicit', 'effects'):
        source = Path(__file__).with_name(name + '.rt').read_text()
        lines = [line for line in source.splitlines()
                 if line.strip() and not line.lstrip().startswith('//')]
        exe = root / name / 'checked/app'
        print(f'{name} | {len(lines)} code lines | {source.count("?")} propagation sites | '
              f'{exe.stat().st_size} bytes | {hashlib.sha256(exe.read_bytes()).hexdigest()}')
    cases = 0
    for mode, codes in product((0, 1), product((10, 20, 91, 92, 99), repeat=3)):
        for units in ((4, 5, 8), (0, 255, 1)):
            rows = list(zip(codes, units))
            packet = bytes([mode]) + bytes(n for row in rows for n in row)
            want = expected(mode, rows)
            for name in ('effects', 'explicit'):
                run = subprocess.run([root / name / 'checked/app'], input=packet,
                                     capture_output=True, timeout=5, check=True)
                if run.stdout != want:
                    raise ValueError(f'{name} {mode=} {rows=} expected {want!r}, got {run.stdout!r}')
            cases += 1
    print(f'PASS {cases} deliveries per implementation, including refusals and repeated substitutions')


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
