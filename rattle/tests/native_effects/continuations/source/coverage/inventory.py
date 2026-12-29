#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise scoped plans and compare them to the reviewed P1 proof boundary."""
import argparse
import ast
import copy
from hashlib import sha256
import json
import os
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[2]
ROOT = TESTS.parents[1]
CLI = ROOT / 'compiler/cli/scoped'
sys.path.insert(0, str(CLI))
import combined
import lower
import replay
import source_inventory

S = TESTS / 'scoped'
R = TESTS / 'resumable'
C = HERE.parent


# A case is a dependency-ordered list of inputs, with the final one named app.
def cases():
    for names in ('clock instances higher annotations forward loop shadow generic install consumed log '
                  'provider,client pair,compare pair,aliases middleware,tails middleware,exclusive '
                  'provider,alternate,substitute modules,modules_client recur,recur_client').split():
        files = [S / (name + '.rt') for name in names.split(',')]
        yield files[-1].stem, 'D', files
    yield 'opaque', 'D', [HERE / 'opaque.rt']
    yield 'shared', 'D', [C / 'nested.rt']
    yield 'saturated', 'D', [C / 'saturated/forward.rt']
    yield 'allowances', 'I', [S / 'log.rt']
    for name in 'answers capture cleanup forward gates generator hygiene instances nested recursive search transfer'.split():
        yield 's-' + name, 'AL', [R / (name + '.rt')]
    for name in 'mixed mixed_ordinary'.split():
        yield name, 'AL', [S / (name + '.rt')]
    yield 'read', 'AL', [R / 'input.rt', R / 'handled.rt']
    yield 'override', 'AL', [R / 'input.rt', C / 'shadow.rt']
    yield 'counted', 'AL', [C / 'charged.rt', C / 'counted.rt']
    yield 'moved', 'AL', [TESTS / 'correspondence/moved_poll.rt']
    yield 'review', 'AL', [C.parent / 'mandatory/review.rt']
    yield 'freight', 'AL', [C / 'freight.rt']
    yield 'offers', 'AL', [HERE / 'offers.rt']
    yield 'where', 'AL', [HERE / 'offers.rt']
    yield 'quantity', 'AL', [HERE / 'quantity.rt']
    yield 'literal', 'D', [C / 'nested.rt']
    yield 'sum', 'D', [C / 'nested.rt']
    yield 'method', 'D', [C / 'nested.rt']
    for name in ('transformed', 'predicate', 'increment', 'multiply'):
        yield name, 'AL', [R / 'input.rt', R / 'handled.rt']
    yield 'inferred', 'B', [R / 'capture.rt']


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(text):
    return sha256(text.encode()).hexdigest()


def headers(stem):
    return ['--interface', str(stem) + '.rti', '--codegen-interface', str(stem) + '.rtc']


def compile_unit(command, name, source, full, dependencies, work):
    libs = 'core os access global alloc heap std'.split() if full else ['core']
    args = [os.environ.get('RATTLE', 'build/effects'), command, '--crate-name', name,
            '--threads', '1', '--library-crates', ','.join(libs)]
    for lib in libs:
        args += headers(ROOT / 'bazel-bin/library' / lib / lib)
    for base in dependencies:
        args += headers(base)
    args += ['--output', work / (name + ('.mir' if command == 'mir' else '.rti'))]
    if command == 'interface':
        args += ['--codegen-output', work / (name + '.rtc')]
    return subprocess.run([*args, source], cwd=ROOT, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=60)


def driver(work, case, backend, files):
    folder = work / (case + '-' + backend)
    folder.mkdir()
    full = case in ('allowances', 'log', 's-recursive')
    deps, programs, sources, outputs = [], [], [], []
    modes = []
    if backend in 'ALB':
        library = work / ('std' if full else 'core')
        if not library.exists():
            library.mkdir()
            result = compile_unit('interface', 'resumable', ROOT / 'effects/resumable/src/lib.rt',
                                  full, [], library)
            need(not result.returncode, result.stdout)
        deps.append(library / 'resumable')
    for i, path in enumerate(files):
        last = i == len(files)-1
        name = 'app' if last else {'modules': 'provider', 'charged': 'input'}.get(path.stem, path.stem)
        src = path.read_text()
        if backend == 'B':
            src = src.replace('shared let', 'infer let').replace('sequential let', 'infer let')
        if case == 'where':
            src = src.replace('offer<T: Drop>', 'offer<T>').replace(
                'units: u8) -> u8 {\n    if', 'units: u8) -> u8 where T: Drop {\n    if')
        if case in ('literal', 'sum', 'method'):
            expr = {'literal': '2', 'sum': '1u8 + 1u8', 'method': '1u8.saturating_add(1)'}[case]
            src = src.replace('get_zero() -> u8 { 0 }', 'get_zero() -> u8 { ' + expr + ' }')
        if case in ('transformed', 'predicate', 'increment', 'multiply') and last:
            expr, expected = {
                'transformed': ('Some(41), return n => n, cancel => 0', '42'),
                'predicate': ('Some(255), return n: u16 -> bool => n == 42, cancel => false', 'true'),
                'multiply': ('Some(41), return n => n.saturating_mul(2), cancel => 0', '84'),
                'increment': ('Some(41), return n => n.saturating_add(1), cancel => 0', '43')
            }[case]
            src = src.replace('=> Some(41),', '=> ' + expr + ',').replace('Some(42)', expected)
        sources.append(src)
        out = folder / (name + '.rt')
        front = {'D': lower.Program, 'I': lower.Program, 'A': combined.Program,
                 'L': combined.LocalProgram, 'B': combined.Program}[backend]
        imports = [unit.summary() for unit in programs]
        if backend == 'B':
            def probe(candidate):
                out.write_text(front(candidate, name, imports).emit())
                return compile_unit('mir', name, out, full, deps, folder)
            src, modes = replay.infer(src, probe)
        unit = front(src, name, imports)
        text = unit.emit(infer_allowances=True) if backend == 'I' else unit.emit()
        programs.append(unit)
        outputs.append(text)
        out.write_text(text)
        result = compile_unit('mir' if last else 'interface', name, out, full, deps, folder)
        need(not result.returncode, case + '/' + backend + '\n' + result.stdout)
        deps.append(folder / name)
    return programs, sources, outputs, modes


def features(units, backend, modes):
    """Read resolved calls, lexical installations and both handler environments."""
    from receivers import installations
    from allowances import explain
    found = set()

    def mark(label, evidence):
        if evidence:
            found.add(label)

    for unit in units:
        d = getattr(unit, 'direct', unit)
        mark('module', d.modules and d.effects)
        mark('import', d.aliases)
        mark('instance', d.instances)
        mark('loop', d.effects and any(t == 'while' for t in replay.tokens(lower.lex(d.source))))
        mark('explicit contract', any(fn.explicit_limit for fn in d.functions.values()))
        mark('specialization', d.arguments)
        mark('direct dependency', d.external and d.effects)
        if backend == 'I':
            mark('permission inference', any(r['kind'] == 'candidate' for r in explain(d).values()))
        for call in d.instantiated_rows():
            for pos, arg in call['arguments'].items():
                found.add(d.tails[call['callee']][pos])
                found.add('callback ' + arg['kind'])
        for fn in d.functions.values():
            bindings = list(installations(d, fn, fn.body.kids))
            mark('direct forward', any(a for _, _, a, _ in bindings))
            mark('peer installs', len({n.start for n, *_ in bindings}) < len(bindings))
            for _, _, _, expr in bindings:
                if expr:
                    mutable = expr[1] == 'mut'
                    temporary = expr[1 + mutable] == '('
                    found.add(('mutable' if mutable else 'shared') + (' temporary' if temporary else ' borrow'))
            for site in fn.sites:
                mark('direct request', site.operation)
                mark('recursive row', fn.row and site.target == fn.name)
                mark('direct call', not site.operation and d.needs(site))
                mark('bound callback', site.callback_end and any(
                    n.text == '=' and j+1 < len(fn.body.kids) and
                    fn.body.kids[j+1].start <= site.node.start < fn.body.kids[j+1].end
                    for j, n in enumerate(fn.body.kids)))
        if not hasattr(unit, 'suspended'):
            continue
        p = unit.suspended
        mark('suspended instance', p.instances)
        mark('port dependency', p.external)
        mark('counted', p.charges)
        mark('boxed edge', p.boxed)
        mark('mixed', p.effects and d.effects)
        mark('ordinary relocation', any(route.get('ordinary') for route in d.routes))
        for payload, reply in p.effects.values():
            found.add('unit input' if payload == '()' else 'payload')
            mark('unit output', reply == '()')
            mark('named output', reply != '()' and reply not in lower.PRIMITIVES)
        for plan in plans(p):
            mark('moved await', plan.invocations)
            for _, args, target in plan.calls:
                mark('port call', target not in p.effects and p.needs(target))
                if target in p.effects:
                    mark('nested payload', any(args.start < n.start < args.end and other in p.effects
                                               for n, _, other in plan.calls))
            for scope in plan.scopes:
                mark('nested handle', scope.inside.scopes)
                mark('optional', set(scope.arms) - scope.forwarded - scope.mandatory)
                mark('mandatory', scope.mandatory)
                mark('route', scope.forwarded)
                mark('multiple arms', len(scope.arms) > 1)
                mark('partial', scope.residual() - scope.forwarded)
                mark('contracts', scope.clauses.strip())
                mark('answer change', scope.exits)
                mark('direct in clause', any(d.prefix in expr for _, expr in scope.arms.values()))
                for kind, arm in scope.exits.items():
                    mark('typed answer', arm.answer_type and arm.result_type)
                    mark(kind + ' request', arm.plan.row)
        for fn in p.functions.values():
            mark('elided forwarder', backend in 'AB' and fn.elided)
            if fn.plan.row:
                signature = p.source[fn.parameters.end:fn.body.start]
                mark('where', 'where' in signature.split())
                mark('borrowed reply', '-> &' in signature)
                mark('generic helper', '<' in p.source[fn.keyword.start:fn.parameters.start])
                mark('bare return', 'return;' in p.source[fn.body.start:fn.body.end])
        for node, block in macros(lower.lex(d.source)):
            if node == 'branches':
                found.add('branches ' + block[0].text)
    for mode in modes:
        found.add('inferred ' + mode['mode'])
    return sorted(found)


def plans(program):
    def walk(plan):
        yield plan
        for scope in plan.scopes:
            yield from walk(scope.inside)
            for arm in scope.exits.values():
                yield from walk(arm.plan)
    for fn in program.functions.values():
        yield from walk(fn.plan)


def macros(nodes):
    for i, n in enumerate(nodes):
        if i >= 2 and nodes[i-1].text == '!' and n.text == '{':
            yield nodes[i-2].text, n.kids
        yield from macros(n.kids)

# Keep the proof claims narrower than the syntax the emitter accepts.
# Each entry must exercise a real solved plan, even if no theorem covers it.
FAMILIES = {
    'Loop around a direct request': ('loop', 'loop/D', 'Open'),
    'Shared request, helper and installation': ('direct request|direct call|shared temporary', 'shared/D', 'Direct'),
    'Contract and permission inference': ('explicit contract|permission inference', 'annotations/D allowances/I', 'Open'),
    'Named direct instances and parallel binds': ('instance|peer installs|shared borrow|mutable borrow', 'instances/D', 'Named'),
    'Mutable handler initializer': ('mutable temporary', 'install/D', 'Open'),
    'Specialized generic and borrowed result': ('specialization', 'generic/D', 'Open'),
    'Qualified import and module': ('module|import|direct dependency', 'modules_client/D', 'Open'),
    'Direct outer forwarding': ('direct forward', 'forward/D saturated/D', 'Swap'),
    'Recursive and mutually recursive rows': ('recursive row', 'recur_client/D', 'Open'),
    'Adapter for named function': ('Fn|callback function', 'higher/D', 'Open'),
    'Exclusive callback': ('FnMut', 'exclusive/D', 'Open'),
    'Consuming callback': ('FnOnce', 'consumed/D', 'Open'),
    'Prebound function value': ('bound callback', 'aliases/D', 'Open'),
    'Open callable argument': ('callback parameter', 'tails/D', 'Open'),
    'Opaque closure': ('callback opaque', 'opaque/D', 'Open'),
    'Imported reader and nested override': ('unit input|port dependency|port call|optional', 'read/L override/L', 'Reader'),
    'Counted request and block postconditions': ('counted|contracts', 'counted/L', 'Reader'),
    'Reply right': ('mandatory', 'review/A', 'Contract'),
    'Pure exits on a cross-crate reader': ('answer change|typed answer', 'transformed/L predicate/L increment/L', 'Exit'),
    'Return and cancel outside the delimiter': ('answer change|typed answer|return request|cancel request|unit output',
                                                's-answers/A', 'Open'),
    'Partial nested scope, instance and multi-arm': ('partial|nested handle|suspended instance|multiple arms',
                                                      's-instances/A', 'Open'),
    'Selective forwarding': ('route|payload', 's-forward/L', 'Cache'),
    'Coroutine tail helper elision': ('elided forwarder', 's-forward/A', 'Open'),
    'Boxed recursion': ('boxed edge', 's-recursive/A', 'Open'),
    'Moved future invocation': ('moved await', 'moved/A', 'Contract'),
    'Shared and sequential suffix': ('branches shared|branches sequential|named output', 's-capture/A', 'Open'),
    'Inferred suffix': ('inferred shared|inferred sequential', 'inferred/B', 'Open'),
    'Borrowed helper result and cleanup': ('borrowed reply', 's-cleanup/A', 'Open'),
    'Ordinary direct calls next to a handler': ('ordinary relocation', 'mixed_ordinary/A', 'Open'),
    'Where clause on an open generic': ('where', 'where/A', 'Open'),
    'Direct operations across a wait': ('mixed', 'freight/A', 'Freight'),
    'Direct request in the operation clause': ('direct in clause', 'offers/A offers/L', 'Open'),
    'Generic helper, bare return and nested payload': ('generic helper|bare return|nested payload',
                                                         'quantity/A quantity/L', 'Open'),
}
# Public theorem dependencies, checked for presence only. Kernel evidence is separate.
ANCHORS = {
    'Direct': [('Projection.antt', 'data Complete'), ('DirectRun.antt', 'same_trace')],
    'Named': [('Named.antt', 'data Checked'), ('Named.antt', 'copied_byte')],
    'Swap': [('SwapText.antt', 'data Checked'), ('Swap.antt', 'preserves'), ('CounterThread.antt.in', 'finished')],
    'Reader': [('StackSource.antt', 'data Pair'), ('OneShotRead.antt', 'checked')],
    'Exit': [('ExitSource.antt', 'data Pair'), ('ExitRun.antt', 'checked')],
    'Cache': [('forward/SourceText.antt', 'data Pair'), ('forward/Run.antt.in', 'source_output')],
    'Freight': [('FreightGrammar.antt', 'emitted'), ('mixed/Bridge.antt', 'agreement')],
}
DENIED = {'where/L': 'where clauses need the coroutine backend',
          's-recursive/L': 'boxed suspension needs the coroutine backend',
          'moved/L': 'an external wait needs the coroutine backend',
          'freight/L': 'early exits in open helpers need the coroutine backend'}


def stamp(data):
    return digest(json.dumps(data, sort_keys=True, separators=(',', ':')))


def language():
    # Preserve AST structure and literals, ignoring formatting and source positions.
    # Skip absent fields to tolerate additional optional fields across Python versions.
    def tree(node):
        if isinstance(node, ast.AST):
            return [type(node).__name__, {k: tree(v) for k, v in ast.iter_fields(node)
                                         if v is not None and v != []}]
        if isinstance(node, list):
            return [tree(n) for n in node]
        return node
    return {p.name: stamp(tree(ast.parse(p.read_text()))) for p in sorted(CLI.glob('*.py'))
            if not p.name.startswith('test_')}


def boundary(case, mode, sources):
    if mode == 'D' and case in ('forward', 'saturated'):
        sys.path.insert(0, str(C))
        try:
            from swap import propose
            propose(*sources)
        finally:
            sys.path.remove(str(C))
    if mode == 'D' and case == 'instances':
        sys.path.insert(0, str(C))
        try:
            from named import propose
            propose(*sources)
        finally:
            sys.path.remove(str(C))
    # These are negative probes against existing proof readers, not proofs.
    if mode == 'D' and case in ('shared', 'literal', 'sum', 'method'):
        reader = runpy.run_path(str(C / 'check.py'))['Parse']
        try:
            reader(sources[0]).program()
        except ValueError as err:
            need(case == 'method' and 'expected' in str(err), str(err))
        else:
            need(case != 'method', 'reassess direct expression coverage')
    if mode == 'L' and case == 'read':
        runpy.run_path(str(C / 'stack.py'))['generate'](*sources)
    if mode == 'L' and case in ('transformed', 'predicate', 'increment', 'multiply'):
        sys.path.insert(0, str(C))
        try:
            from exits import generate
        finally:
            sys.path.remove(str(C))
        try:
            generate(*sources)
        except ValueError as err:
            need(case == 'multiply' and str(err) == 'expected a supported exit expression', str(err))
        else:
            need(case != 'multiply', 'reassess exit expression coverage')


def scan(work):
    records = {}
    before = language()
    for name, modes, files in cases():
        for mode in modes:
            key = name + '/' + mode
            need(key not in records, 'duplicate ' + key)
            try:
                units, sources, outputs, report = driver(work, name, mode, files)
            except lower.Diagnostic as err:
                need(key in DENIED and str(err).endswith(DENIED[key]), key + ': ' + str(err))
                records[key] = {'rejection': str(err)}
                continue
            need(key not in DENIED, 'unexpected acceptance ' + key)
            boundary(name, mode, sources)
            plans = [(u.summary(), getattr(u, 'direct', u).routes) for u in units]
            if mode in 'AB':
                plans.append(source_inventory.inventory(units))
            if mode == 'L':
                origins = {}
                plans += [source_inventory.collect(u.suspended, origins) for u in units]
            records[key] = dict(input=stamp(sources), output=stamp(outputs), plans=stamp(plans),
                                features=features(units, mode, report))
    need(before == language(), 'frontend changed during scan, retry')
    return {'language': before, 'cases': records}


def report(data, anchors=ANCHORS):
    lines = ['# Scoped syntax witnesses', '',
             'Generated by `inventory.py`. See [scope and evidence](README.md) for the proof boundaries.', '',
             '| Family | Example | Closest evidence |', '| --- | --- | --- |']
    observed = data['cases']
    labels = set()
    for family, (traits, examples, proof) in FAMILIES.items():
        labels.update(traits.split('|'))
        found = set()
        for key in examples.split():
            found.update(observed[key]['features'])
        need(set(traits.split('|')) <= found, family + ' lost ' + str(set(traits.split('|')) - found))
        need(proof in ('Contract', 'Open') or proof in anchors, 'unknown proof group ' + proof)
        lines.append(f'| {family} | {examples} | {proof} |')
    need(labels == {f for rec in observed.values() for f in rec.get('features', [])}, 'unmapped feature')
    for targets in anchors.values():
        for path, decl in targets:
            need(any(line.strip().startswith('pub ' + decl + ' ') for line in (C / path).read_text().splitlines()),
                 'missing proof ' + path + ' ' + decl)
    lines += ['', '## Compiled cases', '',
              '| Key | Source files in dependency order | MIR accepted | Local rejection |', '| --- | --- | --- | --- |']
    for name, modes, files in cases():
        links = ', '.join(f'[{f.name}]({os.path.relpath(f, HERE)})' for f in files)
        accepted = ', '.join(m for m in modes if 'rejection' not in observed[name + '/' + m])
        lines.append(f'| {name} | {links} | {accepted} | {DENIED.get(name + "/L", "")} |')
    return '\n'.join(lines) + '\n'


def compare(expected, actual):
    for group in ('language', 'cases'):
        diff = [k for k in expected[group].keys() | actual[group].keys()
                if expected[group].get(k) != actual[group].get(k)]
        need(not diff, 'review ' + group + ' drift in ' + ', '.join(sorted(diff)))


def controls(data):
    bad_source = (C / 'clause/permit.rt').read_text()
    for frontend in (combined.Program, combined.LocalProgram):
        try:
            frontend(bad_source).emit()
        except lower.Diagnostic as err:
            need('cannot suspend for Risk.limit inside an operation clause' in str(err), str(err))
        else:
            raise ValueError('reassess operation clause suspension')
    for group, key, field in [('language', 'suspend.py', None), ('cases', 'read/L', 'output'),
                              ('cases', 's-answers/A', 'plans'), ('cases', 'literal/D', 'input')]:
        bad = copy.deepcopy(data)
        if field is None:
            del bad[group][key]
        else:
            bad[group][key][field] = 'wrong'
        try:
            compare(data, bad)
        except ValueError as err:
            need(key in str(err), str(err))
        else:
            raise ValueError('missed drift ' + key)
    bad = copy.deepcopy(data)
    bad['cases']['s-answers/A']['features'].remove('cancel request')
    for sample, anchors, expected in [
            (bad, ANCHORS, 'lost'),
            (data, dict(ANCHORS, Direct=[('Projection.antt', 'missing')]), 'missing proof')]:
        try:
            report(sample, anchors)
        except ValueError as err:
            need(expected in str(err), str(err))
        else:
            raise ValueError('missed ' + expected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='regenerate after reviewing changed cases')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        data = scan(Path(tmp))
    matrix = report(data)
    controls(data)
    lock, table = HERE / 'snapshot.json', HERE / 'MATRIX.md'
    if args.write:
        # Keep a diff for a modified client on one line.
        sections = []
        for group, records in data.items():
            entries = [f'    "{k}": {json.dumps(v, sort_keys=True)}' for k, v in sorted(records.items())]
            sections.append('  "' + group + '": {\n' + ',\n'.join(entries) + '\n  }')
        lock.write_text('{\n' + ',\n'.join(sections) + '\n}\n')
        table.write_text(matrix)
    else:
        compare(json.loads(lock.read_text()), data)
        need(table.read_text() == matrix, 'review syntax matrix')
    print(len(FAMILIES), 'families,', len(data['cases']) - len(DENIED), 'MIR passes,',
          len(DENIED), 'expected frontend rejections, 2 grammar boundaries, 2 clause rejections, 6 drift controls')
