# SPDX-License-Identifier: Apache-2.0
"""CSV and terminal adapter for the two native Rattle importers."""
import argparse
import csv
from pathlib import Path
import struct
import subprocess

BIN = Path(__file__).resolve().parents[3] / 'build' / 'importer'


def delivery(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) != ['code', 'units']:
            raise ValueError('expected the header code,units')
        data = []
        for row in reader:
            if len(data) == 6:
                raise ValueError('expected exactly three rows')
            if len(row) != 2 or not all(x.isascii() and x.isdecimal() and int(x) <= 255 for x in row):
                raise ValueError(f'line {reader.line_num} needs a code and quantity from 0 to 255')
            data.extend(map(int, row))
    if len(data) != 6:
        raise ValueError('expected exactly three rows')
    return bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('policy', choices=['preview', 'strict'])
    parser.add_argument('csv', type=Path)
    parser.add_argument('--explicit', action='store_true', help='use the ordinary Rattle implementation')
    args = parser.parse_args()
    try:
        data = delivery(args.csv)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    exe = BIN / ('explicit' if args.explicit else 'effects')
    if not exe.is_file():
        parser.error('build the importers with bash tests/native_effects/importer/check.sh from rattle/')
    packet = bytes([args.policy == 'preview']) + data
    result = subprocess.run([exe], input=packet, stdout=subprocess.PIPE)
    if result.returncode or len(result.stdout) != 8 or result.stdout[0] > 1:
        parser.error(f'invalid reply from {exe.name} (exit {result.returncode})')
    accepted, cents, *codes = struct.unpack('<BI3B', result.stdout)
    print(args.policy.title(), '·', exe.name)
    print('Delivery value' if accepted else 'Delivery refused', end='')
    print(f'  ${cents // 100}.{cents % 100:02d}' if accepted else '  (no total)')
    print('Substitutions ', ', '.join(str(code) for code in codes if code) or 'none')
    return 0 if accepted else 1


if __name__ == '__main__':
    raise SystemExit(main())
