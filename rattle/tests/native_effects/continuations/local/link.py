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
    from walk import entries
    if [n for n, _ in libraries] != ['input']:
        raise ValueError('source witness requires input and app')
    provider, app = [p.read_bytes().decode() for p in originals]
    program = LocalProgram(provider, 'input')
    client = LocalProgram(app, 'app', [program.summary()])
    if [program.emit().encode(), client.emit().encode()] != [p.read_bytes() for p in emitted]:
        raise ValueError('lowered units changed before source verification')
    modules = generate(provider, app, namespace='TreeBudget', transparent=True)
    modules['Spans'] = (HERE/'Spans.antt').read_text()
    modules['Continuations'] = (HERE.parents[1]/'semantics/src/Continuations.antt').read_text()
    for module in ('Receivers', 'TypedSites', 'TypedHistory'):
        modules[module] = (HERE.parent/'source'/(module+'.antt')).read_text()
    modules['Call'] = (HERE.parent/'erasure/poll/Call.antt').read_text()
    for module in ('ScopedFold', 'OneShot', 'OneShotRead', 'ActionPath', 'ReadPath', 'Parse', 'Callback', 'Install', 'Frame', 'Return', 'World', 'Choices', 'Legal', 'Limit'):
        modules[module] = (HERE.parent/'source'/(module+'.antt')).read_text().replace('Rattle.', 'TreeBudget.')
    for module in ('Reply', 'Publication', 'Boundary', 'Bindings', 'Walk', 'Witness', 'Steps', 'Trace', 'Execution', 'Forced', 'Meter', 'SourceRun', 'Observation'):
        modules[module] = (HERE/(module+'.antt')).read_text().replace('Rattle.', 'TreeBudget.')
    with (src/'Lib.antt').open('a') as lib:
        for name, body in modules.items():
            (src/(name+'.antt')).write_text(body)
            lib.write('pub mod '+name+'\n')

    # Keep text_of opaque, as it is in the compiler contracts. Abstract
    # only the name decoder and transport the literal check along its path.
    codes = src/'Codes.antt'
    codes.write_text('from std.Path use refl, ◌≡◌\nfrom text.TextEquality use Char-path\n'
                     + codes.read_text() + '\n' + (HERE/'Roundtrip.antt.in').read_text())

    def units(records, names=False):
        return render.seq(f'({key}, S.named_{key} decode)' if names else f'({key}, S.typed_{key})'
                          for key in (record['stack'][0][0] for record in records))

    provider = libraries[0][1]
    calls = entries(lambda key: f'linked.functions {key}')
    return f"""
abbrev route_test : (String → String) → Type 0
route_test decode = paths checked {units(provider, True)} {units(groups, True)}

literal : route_test (λ s. s)
unfolding TreeBudget.base.specs.Item.child_id
literal = ((refl, refl), refl)

pub routes : paths checked {units(provider)} {units(groups)}
routes = subst⁻¹ route_test (λ i s. roundtrip s i) literal

abbrev site_test : (String → String) → Type 0
site_test decode = Sites.verified checked {units(provider, True)} {units(groups, True)}

positions : site_test (λ s. s)
unfolding TreeBudget.base.specs.Item.child_id
positions = (literal, refl)

pub typed_sites : Sites.verified checked {units(provider)} {units(groups)}
typed_sites = subst⁻¹ site_test (λ i s. roundtrip s i) positions

pub typed_tree : Prediction.certificate checked {units(provider)} {units(groups)}
unfolding TreeBudget.base.specs.Item.child_id
typed_tree = (typed_sites, refl)

pub typed_history : Prediction.predict {units(groups)} ≡ some (X.source checked)
typed_history = Prediction.agrees checked {units(provider)} {units(groups)} typed_tree

pub typed_action : Prediction.predict {units(groups)} ≡ some (Prediction.action checked)
typed_action = Prediction.dispatched checked {units(provider)} {units(groups)} typed_tree

pub dispatch : P.installed linked.declarations
dispatch = refl

pub publication : P.publishes linked.declarations (linked.functions reader)
unfolding TreeBudget.base.specs.Item.child_id
publication = P.verified linked.declarations dispatch (linked.functions reader) refl

pub parse_result : Q.parses (linked.functions parser)
unfolding TreeBudget.base.specs.Item.child_id
parse_result = Q.verified (linked.functions parser) (refl, refl, refl)

pub main_environment : H.entry linked.declarations (linked.functions 12930405624297993497)
main_environment = refl

pub install : I.starts (linked.functions 12930405624297993497)
install = I.verified (linked.functions 12930405624297993497) (refl, refl, refl)

pub wrapper : I.enters (linked.functions 14704648383345694918)
wrapper = I.wrapper_verified (linked.functions 14704648383345694918) (refl, refl, refl)

pub layouts : H.Layouts linked.declarations
layouts = record {{
    tag = refl; tuple = refl; from_handler = refl; from_reader = refl; final = refl
}}

pub environments : B.instantiated linked
environments = (refl, refl, refl, refl)

pub entries : B.connected linked
entries = B.connect linked environments

pub callback : C.chain (linked.functions 210305414965559801)
    (linked.functions 347262102031846756) (linked.functions 10294421056709116343)
callback = C.verified (linked.functions 210305414965559801)
    (linked.functions 347262102031846756) (linked.functions 10294421056709116343)
    (refl, refl, refl)

pub bodies : W.checks linked.declarations {calls}
bodies = ((refl, refl, refl), (refl, refl, refl), tt, tt, tt)

pub walk : W.success linked.declarations {calls}
walk = W.verified linked.declarations {calls} bodies dispatch callback
""" + (HERE/'Client.antt.in').read_text() + (HERE/'Thread.antt.in').read_text() + (HERE/'Machine.antt.in').read_text()


def linked(work, source, theorem, binary, deps=(), *, kernels=False, providers=(), originals=(),
           storage_check=False, headers=None):
    libraries = []
    for stem in providers:
        raw = render.collect(stem.with_suffix('.rt'), crate=stem.name, stack=True, dependencies=deps)
        libraries.append((stem.name, render.bodies(raw, header='stack')))
        deps = [*deps, stem]
    raw = render.collect(source, stack=True, dependencies=deps)
    groups = render.bodies(raw, header='stack')
    from storage import quotation, check
    all_groups = [g for _, records in libraries for g in records] + groups
    text = quotation(all_groups)
    if storage_check:
        compiler = work/'compiler'
        compiler.mkdir()
        check(compiler, headers, all_groups, kernels=kernels, quote=text)
    src = placement.modules(work, text, proof=None)
    proof = coverage(groups, libraries)
    if originals:
        emitted = [p.with_suffix('.rt') for p in providers] + [source]
        proof = ('from Prim.Native.String use String\n'
                 'from Prim.Native.Nat use ℕ, ◌+◌\n'
                 'from TreeBudget.Codes use roundtrip\n'
                 'from std.Path use subst⁻¹\n'
                 'from TreeBudget.Spans use reader, parser\n'
                 'use TreeBudget.Parse as Q\n'
                 'use TreeBudget.Bindings as B\n'
                 'use TreeBudget.Walk as W\n'
                 'use TreeBudget.Install as I\n'
                 'use TreeBudget.Frame as F\n'
                 'from RattleLanguage.Value use Pointer, Callee\n'
                 'use TreeBudget.ReadPath as ReadPath\n'
                 'use TreeBudget.ReadProtocol as RP\n'
                 'use TreeBudget.Preservation as Preserve\n'
                 'use TreeBudget.Witness as H\n'
                 'use TreeBudget.Return as R\n'
                 'use TreeBudget.Trace as T\n'
                 'use TreeBudget.Steps as Steps\n'
                 'use TreeBudget.World as World\n'
                 'use TreeBudget.Execution as E\n'
                 'use TreeBudget.Meter as Meter\n'
                 'use TreeBudget.SourceRun as X\n'
                 'from RattleDenotation.Operations use Invocation, call\n'
                 'use TreeBudget.Forced as Paths\n'
                 'from Prim.Native.Nat use ◌≤◌\n'
                 'from RattleTrees.Node use ret\n'
                 'use TreeBudget.Limit as Limit\n'
                 'use TreeBudget.Legal as Legal\n'
                 'from RattleMachine.Statics use initial_memory\n'
                 'use TreeBudget.Choices as Choices\n'
                 'from RattleMachine.Thread use new_thread, at_node\n'
                 'from RattleDenotation.Platform use Event as Platform\n'
                 'from RattleLanguage.Value use Value\n'
                 'from std.Logic use inl, inr\n'
                 'from std.Path use ap, sym, ◌∙◌\n'
                 'from RattleMachine.Machine use MayEnd, returned, running, halted, Outcome, State, Starts, start as boot, Steps as Run\n'
                 'from RattleMachine.World use World as FinalState\n'
                 'from RattleMemory.Memory use pointer_into, Block\n'
                 'from native.List use length\n'
                 'from RattleLanguage.Bytes use Bytes, from_offset\n'
                 'use TreeBudget.Observation as O\n'
                 'from RattleDenotation.Denotation use run_function\n'
                 'from std.Option use get, some-injective\n'
                 'use TreeBudget.Boundary as D\n'
                 'from RattleLanguage.Value use ptr\n'
                 'from RattleLanguage.Types use instance_of, to_args\n'
                 'use TreeBudget.Callback as C\n'
                 'use TreeBudget.TypedHistory as Prediction\n'
                 'use TreeBudget.TypedSites as Sites\n'
                 'from TreeBudget.Receivers use paths\n'
                 'use TreeBudget.Publication as P\n'
                 'from TreeBudget.StackWitness use checked\n' + proof)
        proof += with_source(src, originals, emitted, libraries, groups)
        with (src/'Lib.antt').open('a') as lib:
            for module in ('Protocol', 'ReadProtocol', 'Preservation'):
                path = HERE.parent / 'source' / (module + '.antt')
                (src/path.name).write_text(path.read_text().replace('Rattle.', 'TreeBudget.'))
                lib.write('pub mod ' + module + '\n')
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
        if originals and not {'typed_sites', 'typed_tree', 'typed_history', 'typed_action', 'action_returns'} <= set(goals):
            raise ValueError('missing typed site proof')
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
    parser.add_argument('--storage', action='store_true', help='also check compiler storage against the same terms')
    parser.add_argument('--headers', type=Path)
    parser.add_argument('--source', nargs=2, metavar=('INPUT', 'APP'), type=Path)
    args = parser.parse_args()
    stem = args.binary.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        work = args.work or Path(tmp)
        if args.work:
            work.mkdir()
        linked(work, stem.with_suffix('.rt'), stem.with_suffix('.theorem'), stem, args.dep,
               kernels=args.kernels, providers=args.provider, originals=args.source,
               storage_check=args.storage, headers=args.headers)
