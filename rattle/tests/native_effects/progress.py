# SPDX-License-Identifier: Apache-2.0
"""Summarize EFFECTS.md. Passing a test does not close its parent milestone."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[3]
plan = (root / 'EFFECTS.md').read_text()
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
    count = checks.count('x')
    done += count
    total += len(checks)
    blocked = [i for i in ids if i not in closed]
    if not blocked and count == len(checks):
        closed.add(key)
    status = ','.join(blocked) if len(blocked) <= 4 else f'{len(blocked)} dependencies'
    print(f'{key}  {count}/{len(checks):<5}  {status or "-":<18}  {name}')
print(f'{done}/{total} checks recorded, {len(closed)}/24 deliverables closed')
