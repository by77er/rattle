#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Match the ordinary typed functions to the MIR in a native verdict."""
import argparse
import re
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'erasure'))
import placement
from quote import render
from tap import AUDIT


def coverage(groups, libraries=()):
    proof = (HERE/'Stack.antt').read_text()
    static = set()
    for name, records in [*libraries, ('app', groups)]:
        if not re.fullmatch(r'[a-zA-Z_]\w*', name):
            raise ValueError('invalid crate name')
        if name != 'app':
            proof = proof.replace('use Quoted.app as App', f'use Quoted.{name} as Lib_{name}\nuse Quoted.app as App')
        alias = 'App' if name == 'app' else 'Lib_'+name
        suffix = '' if name == 'app' else '_'+name
        promoted = {row[6] for group in records for row in group['stmt'] if row[4] == 'static'}
        ids = [group['stack'][0][0] for group in records]
        if not promoted <= set(ids):
            raise ValueError('unquoted external static')
        static.update(promoted)
        functions = render.seq(key for key in ids if key not in promoted)
        statics = render.seq(key for key in ids if key in promoted) if promoted else '[]'
        proof += f"""
pub functions{suffix} : map (λ (item : ℕ × M.Function). item.0) {alias}.code.functions ≡ {functions}
functions{suffix} = refl

pub statics{suffix} : map (λ (item : M.Static). item.id) {alias}.code.statics ≡ {statics}
statics{suffix} = refl
"""
    groups = [g for _, records in libraries for g in records] + groups
    for group in groups:
        key = group['stack'][0][0]
        if key in static:
            # Only promoted nullary constructors have this shape. Both the
            # exact initializer and the linked static are checked by reduction.
            _, _, result, *_ = group['stack'][0]
            head, ty, life = group['type'][int(result)]
            if (head, life) != ('named', '[]'):
                raise ValueError('unsupported promoted initializer')
            proof += f'''pub constant_{key} : lower_function S.lang_{key} S.typed_{key} ≡ some (provider {ty})
constant_{key} = refl
pub linked_{key} : find_static {key} linked.statics ≡ some (promoted {key} {ty})
linked_{key} = refl
'''
        else:
            proof += f'''pub linked_{key} : lower_function S.lang_{key} S.typed_{key} ≡ linked.functions {key}
linked_{key} = refl
'''
    return proof


def with_source(src, originals, emitted, libraries, groups):
    sys.path.insert(0, str(HERE.parent/'source'))
    from stack import generate, LocalProgram
    if [n for n, _ in libraries] != ['input']:
        raise ValueError('source witness requires input and app')
    provider, app = [p.read_text() for p in originals]
    program = LocalProgram(provider, 'input')
    client = LocalProgram(app, 'app', [program.summary()])
    if [program.emit().encode(), client.emit().encode()] != [p.read_bytes() for p in emitted]:
        raise ValueError('lowered units changed before source verification')
    modules = generate(provider, app, namespace='TreeBudget')
    modules['Spans'] = (HERE/'Spans.antt').read_text()
    with (src/'Lib.antt').open('a') as lib:
        for name, body in modules.items():
            (src/(name+'.antt')).write_text(body)
            lib.write('pub mod '+name+'\n')

    def units(records):
        return render.seq(f'({key}, S.typed_{key})' for key in
                          (record['stack'][0][0] for record in records))

    return f"""
pub spans : covers checked {units(libraries[0][1])} {units(groups)}
unfolding TreeBudget.base.specs.Item.child_id
spans = (refl, refl)
"""


def linked(work, source, theorem, binary, deps=(), *, kernels=False, providers=(), originals=()):
    libraries = []
    for stem in providers:
        raw = render.collect(stem.with_suffix('.rt'), crate=stem.name, stack=True, dependencies=deps)
        libraries.append((stem.name, render.bodies(raw, header='stack')))
        deps = [*deps, stem]
    raw = render.collect(source, stack=True, dependencies=deps)
    groups = render.bodies(raw, header='stack')
    text = render.PRELUDE + 'use Rattle.body.specs.Lowering as L\n'
    all_groups = [g for _, records in libraries for g in records] + groups
    text += ''.join(map(render.quote, all_groups))
    src = placement.modules(work, text, proof=None)
    proof = coverage(groups, libraries)
    if originals:
        emitted = [p.with_suffix('.rt') for p in providers] + [source]
        proof = ('from TreeBudget.Spans use covers\n'
                 'from TreeBudget.StackWitness use checked\n' + proof)
        proof += with_source(src, originals, emitted, libraries, groups)
    (src/'Coverage.antt').write_text(proof)
    proofs = [p.with_suffix('.theorem') for p in deps] + [theorem]
    result = placement.verdict(work, src, 'checked', proofs)
    if (result.returncode or AUDIT not in result.stdout.splitlines()
            or (work/'checked.axioms').exists()
            or not (work/'checked.cache/TreeBudget.Coverage.oantt').is_file()):
        raise ValueError('unverified stack correspondence\n' + result.stdout)
    if (work/'checked').read_bytes() != binary.read_bytes():
        raise ValueError('proof changed the binary')
    if kernels:
        caches = [p.with_suffix(ext) for p in deps for ext in ('.contracts.cache', '.theorem.cache')]
        caches.append(theorem.with_suffix('.theorem.cache'))
        goals = re.findall(r'^pub (\w+) :', proof, re.M)
        if len(goals) < 2 * (1+len(libraries)) + len(all_groups):
            raise ValueError('missing linked statements')
        placement.kernels(work, goals=(), caches=caches, coverage_goals=goals)
    print(f'PASS {len(all_groups)} ordinary typed bodies, unchanged executable', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('--dep', action='append', type=Path, default=[])
    parser.add_argument('--provider', action='append', type=Path, default=[])
    parser.add_argument('--work', type=Path)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--source', nargs=2, metavar=('INPUT', 'APP'), type=Path)
    args = parser.parse_args()
    stem = args.binary.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        work = args.work or Path(tmp)
        if args.work:
            work.mkdir()
        linked(work, stem.with_suffix('.rt'), stem.with_suffix('.theorem'), stem, args.dep,
               kernels=args.kernels, providers=args.provider, originals=args.source)
