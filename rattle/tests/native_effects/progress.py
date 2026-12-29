# SPDX-License-Identifier: Apache-2.0
"""Summarize EFFECTS.md. Passing a test does not close its parent milestone."""
import argparse
from pathlib import Path
import re

root = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--update', action='store_true', help='refresh only the summary counts in EFFECTS.md')
args = parser.parse_args()
file = root / 'EFFECTS.md'
plan = file.read_text()
counts = {}
for link in re.findall(r'\]\(([^)]+)\)', plan):
    if not link.startswith(('https://', '#')) and not (root / link.split('#')[0]).exists():
        raise SystemExit(f'Broken evidence link {link}')

sections = re.split(r'^### (E\d+) · (.+)\n', plan, flags=re.M)[1:]
if sections[::3] != [f'E{i:02}' for i in range(1, 25)]:
    raise SystemExit('Expected E01 through E24 in order')
closed = set()
done = total = 0
print('ID   Checks  Open dependencies   Deliverable')
for key, name, body in zip(sections[::3], sections[1::3], sections[2::3]):
    deps = re.match(r'Dependencies — (.+)\.', body)
    if not deps:
        raise SystemExit(f'{key} has no dependency list')
    text = deps[1]
    ids = re.findall(r'\bE\d+\b', text)
    if text == 'E01 through E23':
        ids = sections[::3][:-1]
    if (not ids and text != 'none') or any(i not in sections[::3] or i >= key for i in ids):
        raise SystemExit(f'Invalid dependencies for {key}')
    checks = re.findall(r'^- \[([ x])\] ', body, re.M)
    if not checks or len(checks) != len(re.findall(r'^- ', body, re.M)):
        raise SystemExit(f'Invalid acceptance list for {key}')
    if key == 'E24':
        parent = re.findall(r'^- \[([ x])\] \*\*E24-P\*\* ', body, re.M)
        steps = re.findall(r'^  - \[([ x])\] P(\d+) ', body, re.M)
        if len(parent) != 1 or [n for _, n in steps] != list('123456'):
            raise SystemExit('Expected E24-P and its six continuation proof steps')
        complete = sum(mark == 'x' for mark, _ in steps)
        if parent == ['x'] and complete != len(steps):
            raise SystemExit('E24-P requires all continuation proof steps')
        print(f'E24-P {complete}/{len(steps)}     continuation preservation (part of E24)')
    count = checks.count('x')
    counts[int(key[1:])] = (count, len(checks))
    done += count
    total += len(checks)
    blocked = [i for i in ids if i not in closed]
    if not blocked and count == len(checks):
        closed.add(key)
    status = ','.join(blocked) if len(blocked) <= 4 else f'{len(blocked)} dependencies'
    print(f'{key}  {count}/{len(checks):<5}  {status or "-":<18}  {name}')
print(f'{done}/{total} checks recorded, {len(closed)}/24 deliverables closed')

covered = []


def milestone(match):
    first, last = int(match[2]), int(match[3])
    keys = range(first, last + 1)
    covered.extend(keys)
    passed = sum(counts[k][0] for k in keys)
    possible = sum(counts[k][1] for k in keys)
    return f'{match[1]}{passed}/{possible} |'


summary = re.sub(r'^(\| M\d+ [^|]+\| E(\d+)–(\d+) \| )\d+/\d+ \|', milestone, plan, flags=re.M)
if covered != list(counts):
    raise SystemExit('Milestone ranges must cover the plan once in order')
summary, n = re.subn(r'^\*\*\d+/\d+ acceptance checks recorded, \d+/24 deliverables closed\.\*\*',
                     f'**{done}/{total} acceptance checks recorded, {len(closed)}/24 deliverables closed.**',
                     summary, flags=re.M)
if n != 1:
    raise SystemExit('Expected one tracker summary')
if summary != plan:
    if not args.update:
        raise SystemExit('Stale counts. Run progress.py --update and commit EFFECTS.md')
    file.write_text(summary)
