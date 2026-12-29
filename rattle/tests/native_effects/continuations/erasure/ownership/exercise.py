#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise the boundary between linked cancellation code and ownership."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from placement import ROOT, modules, verdict
from quote.render import bodies, collect, quote, render

SOURCE = HERE / 'partial.rt'
HEADERS = ['--threads', '1', '--crate-name', 'app', '--library-crates', 'core',
           '--interface', 'bazel-bin/library/core/core.rti',
           '--codegen-interface', 'bazel-bin/library/core/core.rtc']


def source_checks(work):
    park = 'release(pair.0, &mut scratch).await;'
    variants = {
        'pin': ('polls -= 1;', 'let moved = task; task = moved;', "pinned value can't be moved"),
        'loan': (park, 'let child = release(pair.0, &mut scratch); scratch = 9; child.await;',
                 'assigned while it is borrowed'),
        'moved': (park, park + ' core::mem::drop(pair.0);', 'may have been moved'),
        'uninitialized': (park, 'core::mem::drop(extra); ' + park, 'may not have been assigned'),
    }
    source = SOURCE.read_text()
    for name, (before, after, why) in variants.items():
        if source.count(before) != 1:
            raise ValueError(f'stale {name} mutation')
        path = work / f'{name}.rt'
        path.write_text(source.replace(before, after))
        output = path.with_suffix('.mir')
        result = subprocess.run(['build/effects', 'mir', *HEADERS, '--output', output, path],
                                cwd=ROOT, capture_output=True, text=True)
        if not result.returncode or output.exists() or why not in result.stderr:
            raise ValueError(f'unexpected {name} result {result.stderr}')
        print(f'PASS source rejected {name}', flush=True)


def mutants(facts):
    # Locate the transfer and the two same-typed fields by identity, without
    # assuming any particular variable, place or state number.
    [parent] = [rows for rows in bodies(facts) if rows['flag']]
    [(flag,)] = parent['flag']
    points = parent['stmt']
    [taken] = [s[6] for s in points if s[4] == 'take']
    ty, projection, base, field = parent['place'][int(taken)]
    [retained] = [str(i) for i, p in enumerate(parent['place']) if p == [ty, 'field', base, '1']]
    if (projection, field) != ('field', '0') or parent['place'][int(flag)][0] != ty:
        raise ValueError('expected a moved head, retained tail and conditional Mark')
    [first, second] = [s for s in points if s[4] == 'await']
    [scratch] = [str(i) for i, var in enumerate(parent['var']) if var[-1] == '"scratch"']
    if (parent['var'][int(scratch)][3] != 'InFrame'
            or not any(set(group[1:]) == {first[6], second[6]} for group in parent['shared'])):
        raise ValueError('expected a frame-resident scratch and a reused child slot')
    cleanup = []
    for site in (first, second):
        start, stop = map(int, site[10:12])
        live = set(site[12:])
        if not {scratch, site[6]} <= live or {first[6], second[6]} <= live:
            raise ValueError('expected scratch and exactly one child in the kept set')
        drops = [i for i in range(start, stop) if points[i][4] == 'drop']
        child, extra, tail = drops
        if (parent['place'][int(points[child][5])][1:] != ['variable', site[6]]
                or points[extra][5] != flag or points[tail][5] != retained):
            raise ValueError('expected child, conditional mark, then retained tail')
        cleanup.append(drops)
    child, extra, tail = cleanup[0]
    if points[tail-1][4] != 'find' or points[tail-1][0] != str(tail):
        raise ValueError('expected a note immediately before the retained field drop')
    # Replace operations in place so that statement extents and labels stay
    # identical. The first two replacements alter only cleanup after await 1.
    edits = {
        'moved': {tail: ['drop', taken, points[tail][6]]},
        'duplicate': {tail-1: points[tail][4:]},
        'omitted': {cleanup[1][1]: ['find', parent['place'][int(flag)][2]]},
        'reordered': {child: points[extra][4:], extra: points[child][4:]},
    }
    for name, changes in edits.items():
        candidate = deepcopy(parent)
        candidate['frame'][0][0] = name
        for index, instruction in changes.items():
            candidate['stmt'][index][4:] = instruction
        yield name, parent['frame'][0][0], quote(candidate)


def check_link(work, facts):
    # All proposed bodies must pass declarative lowering. Only the original
    # participates in the positive placement check (numeric creator IDs).
    cases = list(mutants(facts))
    src = modules(work, render(facts) + ''.join(body for _, _, body in cases), proof=None)
    result = verdict(work, src, 'checked')
    if result.returncode or not (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file():
        raise ValueError('positive verdict failed\n' + result.stdout[:1800])
    subprocess.run([work / 'checked'], check=True, timeout=10)
    print('PASS linked original and eight completion/cancellation traces', flush=True)
    with (src / 'Coverage.antt').open('a') as proof:
        for name, creator, _ in cases:
            proof.write(f"""
pub reject_{name} : check crates {creator} S.lang_{name} S.typed_{name}
unfolding TreeBudget.base.specs.Item.child_id
reject_{name} = (refl, refl)
""")
    bad = verdict(work, src, 'changed')
    # The verdict prints types without locations. Require a functions-list
    # mismatch for each named lowering, ignoring secondary frame errors.
    failures = [line for line in bad.stdout.splitlines()
                if 'expected type' in line and 'TreeBudget.Locate.seek' in line]
    if (not bad.returncode or (work / 'changed').exists()
            or not all(any(f'S.lang_{name}' in line for line in failures)
                       for name, _, _ in cases)):
        raise ValueError('expected a placement failure per mutation\n' + bad.stdout[:2200])
    print('PASS linked check rejected ' + ', '.join(name for name, _, _ in cases))


def main(work):
    source_checks(work)
    facts = collect(SOURCE)
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    subprocess.run(['build/effects', 'theorem', *HEADERS, '--untracked', *logic,
                    '--contracts', 'bazel-bin/library/core/core.contracts',
                    '--antt', 'Lib.antt=effects/proofs/Lib.antt',
                    '--output', work / 'app.theorem', SOURCE], cwd=ROOT, check=True)
    check_link(work, facts)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
