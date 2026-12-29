#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the full state machines and their placement in the loans.rt verdict.

Run from rattle/ with the checked core, build/effects and typed_body_quote.
Pass --kernels to recheck the application and its dependencies. The empty
main permits linking. No execution of choose is needed for these equations.
The typed quotation and its language-item map remain source-side inputs.
"""
import argparse
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

from check import HERE, ROOT, project
from quote.render import extract

sys.path.insert(0, str(ROOT/'compiler/cli/requests'))
from enforce import linux_logic


def identifiers(quote):
    creators = re.findall(r'^abbrev pub typed_([0-9]+) :', quote, re.M)
    if not creators or len(set(creators)) != len(creators):
        raise ValueError('missing or duplicate typed coroutine')
    return creators


def coverage(quote):
    source = """from RequestInput use crates
from package.Program use theorem as compiled_program
from TreeBudget.Locate use check, complete_for, fully_linked
use TreeBudget.Source as S
use TreeBudget.Cleanup as D
use TreeBudget.Entry as E
use TreeBudget.Dispatch as A
use TreeBudget.Labels as L
from std.Path use refl
"""
    for creator in identifiers(quote):
        args = f'crates {creator} S.lang_{creator} S.typed_{creator}'
        source += f"""
pub placed_{creator} : check {args}
unfolding TreeBudget.base.specs.Item.child_id
placed_{creator} = (refl, refl)

pub bound_{creator} : complete_for {args} (compiled_program {{0}})
bound_{creator} = fully_linked {args} _ _ _ (compiled_program {{0}}) placed_{creator}

pub cleanup_{creator} : D.claim_for {args} (compiled_program {{0}}) bound_{creator}
cleanup_{creator} = D.from_verdict {args} (compiled_program {{0}}) bound_{creator}

pub entry_{creator} : E.claim_for {args} (compiled_program {{0}}) bound_{creator}
entry_{creator} = E.linked {args} (compiled_program {{0}}) bound_{creator}

pub dispatch_{creator} : A.claim_for {args} (compiled_program {{0}}) bound_{creator}
dispatch_{creator} = A.linked {args} (compiled_program {{0}}) bound_{creator}

pub labels_{creator} : L.claim_for {args} (compiled_program {{0}}) bound_{creator}
labels_{creator} = L.linked {args} (compiled_program {{0}}) bound_{creator} (refl, refl)
"""
    return source


def modules(work, quote, *, proof='Placement.antt'):
    src = project(work)
    # A companion is one library. Keep the spec definitions in their
    # original modules relative to its new root.
    for path in src.rglob('*.antt'):
        path.write_text(path.read_text().replace('Rattle.', 'TreeBudget.')
                        .replace('RattleLemmas.Text', 'TreeBudget.Codes'))
    text = (ROOT/'compiler/lemmas/src/Text.antt').read_text()
    (src/'Codes.antt').write_text(text)
    lib = src/'Lib.antt'
    lib.write_text(lib.read_text() + "pub mod Codes\npub mod Source\n"
                   + ("pub mod Placement\n" if proof else "") + "pub mod Coverage\n")
    (src/"Source.antt").write_text(quote.replace("Rattle.", "TreeBudget.").replace(
        "RattleLemmas.Text", "TreeBudget.Codes"))
    if proof:
        (src/'Placement.antt').write_text((HERE/proof).read_text())
    (src/'Coverage.antt').write_text(coverage(quote))
    return src


def verdict(work, src, name, theorems=None, *, crate='app'):
    args = [a for path in sorted(src.rglob('*.antt'))
            for a in ('--antt', f'{path.relative_to(src)}={path}')]
    return subprocess.run(['build/effects', 'verdict', '--output', work/name, *args,
                           '--threads', '1', '--crate-name', crate, *linux_logic(),
                           'bazel-bin/library/core/core.theorem', *(theorems or [work/'app.theorem'])],
                          text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def kernels(work, *, goals=('same_verdict', 'placement', 'lowered_tick', 'lowered_choose',
                          'linked_tick', 'linked_choose'), caches=None, coverage_goals=None, extra_goals=()):
    statements = ['Program.theorem', *['TreeBudget.Placement.' + key for key in goals]]
    if coverage_goals is None:
        coverage_goals = [f'{name}_{key}'
                          for key in identifiers((work/'src/Source.antt').read_text())
                          for name in ('bound', 'cleanup', 'entry', 'dispatch', 'labels')]
    if not coverage_goals or len(coverage_goals) != len(set(coverage_goals)):
        raise ValueError('empty or duplicate coverage goals')
    statements.extend(f'TreeBudget.Coverage.{name}' for name in coverage_goals)
    statements.extend(extra_goals)
    replay_statements(statements, [
        'bazel-bin/bazel/checked_linux_logic', 'bazel-bin/library/core/core.contracts.cache',
        'bazel-bin/library/core/core.theorem.cache', *(caches or [work/'app.theorem.cache']),
        work/'checked.cache'])


def replay_statements(statements, inputs):
    if not statements or any(not key for key in statements) or len(set(statements)) != len(statements):
        raise ValueError('empty or duplicate kernel statement')
    cmd = [os.environ.get('ANTT_CORE', 'build/cargo/release/antt-core'),
           '--kernel', 'both', '--hashes', '-j', '1', '--process-memory', '6GiB',
           '--step-limit', '400000000000', '--memory-limit', '256GiB',
           '--arena-nodes', '4000000000', '--allow-native-ext', 'nat,char,string',
           '--allow-axioms', 'Prim.Axiom.lem,Prim.Axiom.ac',
           *(a for name in statements for a in ('--show', name)), *inputs]
    lines = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as child:
        for line in child.stdout:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')) or 'not checked:' in line:
                lines.append(line.rstrip())
                print(line.rstrip(), flush=True)
    hashes = [s.split('"')[1] for s in lines if s.startswith('-- content hash of the statement of "')]
    if (child.returncode or hashes != statements or not {'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
            or any('not checked:' in s and 'not checked: 0 ' not in s for s in lines)
            or sum(s.endswith('; axioms: none') for s in lines) != len(statements)):
        raise ValueError('incomplete or axiomatic kernel evidence')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        source = work/'app.rt'
        source.write_text((HERE.parents[1]/'correspondence/loans.rt').read_text()
                          + '\nfn main() {}\n')
        quote = extract(source)
        src = modules(work, quote)
        subprocess.run(['build/effects', 'theorem', '--crate-name', 'app', '--threads', '1',
                        '--library-crates', 'core', '--interface', 'bazel-bin/library/core/core.rti',
                        '--codegen-interface', 'bazel-bin/library/core/core.rtc', '--untracked',
                        *(ROOT/'compiler/cli/requests/tests/logic.args').read_text().splitlines(),
                        '--contracts', 'bazel-bin/library/core/core.contracts',
                        '--output', work/'app.theorem', source], check=True)
        result = verdict(work, src, 'checked')
        if result.returncode or not (work/'checked.cache/TreeBudget.Placement.oantt').is_file():
            raise ValueError('missing placement verdict\n' + result.stdout)
        subprocess.run([work/'checked'], check=True, timeout=10)
        print('PASS typed tick and choose lower to the full linked state machines', flush=True)
        if options.kernels:
            kernels(work)

        # Keep the accepted Rattle program and verdict inputs, except for
        # the second resume label in the separately generated typed term.
        path = src/'Source.antt'
        before = path.read_text()
        label = 'S.await 9 11 12 3 2 '
        if before.count(label) != 1:
            raise ValueError('stale resume-label control')
        path.write_text(before.replace(label, 'S.await 9 11 12 3 1 '))
        bad = verdict(work, src, 'changed')
        if not bad.returncode or 'lower_coroutine' not in bad.stdout or 'some choose' not in bad.stdout:
            raise ValueError('unexpected mutation result\n' + bad.stdout)
        print('PASS rejected a changed typed recovery label at the lowering equation')


if __name__ == '__main__':
    main()
