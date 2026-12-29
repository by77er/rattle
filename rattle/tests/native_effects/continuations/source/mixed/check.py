#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the freight C1, local exits, dictionary calls and mixed path together."""
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from parse import kernels
from stack import ROOT, elaborate, need


def stage(work):
    src = work / 'src'
    src.mkdir(exist_ok=True)
    (work / 'antt-project.json').write_text(json.dumps({
        'name': 'Rattle',
        'mounts': {'std': str(ROOT / 'antt/lib'), 'native': str(ROOT / 'antt/lib/native')},
        'native-extensions': ['nat', 'char', 'string'],
    }))
    files = {'Orders': HERE.parent / 'Freight.antt'}
    for folder, modules in [
            (HERE.parents[2] / 'semantics/src', 'Trees Budget Source Lower Direct Suspension Mixed Continuations Observations'),
            (HERE.parent, 'Ledger ScopedFold OneShot DirectAction DirectSteps ActionMixed'),
            (HERE.parent / 'clause', 'Unwind'),
            (HERE, 'Carrier Bridge')]:
        for name in modules.split():
            files[name] = folder / (name + '.antt')
    with (src / 'Lib.antt').open('w') as lib:
        for name, path in files.items():
            text = path.read_text().replace('effects.', 'Rattle.').replace('Freight.', 'Rattle.').replace('direct.', 'Rattle.')
            if name == 'Orders':
                text += '\n' + (HERE / 'Interface.antt.in').read_text()
            (src / (name + '.antt')).write_text(text)
            lib.write('pub mod ' + name + '\n')


def run(work):
    stage(work)
    elaborate(work, check=True)
    for module, theorem, old, new in [
            ('Bridge', 'matched', 'D.send D.release b', 'D.send D.release F.start'),
            ('Bridge', 'matched', 'D.send (D.dispatch cents) b', 'D.send (D.dispatch cents) F.start'),
            ('Bridge', 'matched', 'E.canceled (F.quote g)', 'E.reply (F.quote g) 0'),
            ('Bridge', 'cost', '0) 1 3', '0) 1 2'),
            ('Carrier', 'act', 'D.value 475', 'D.value 476'),
            ('Carrier', 'wait', 'T.done b 1 0) (wait d', 'T.done b 1 1) (wait d'),
            ('Carrier', 'delay', 'suc (polls xs)', 'polls xs'),
            ('Carrier', 'stock_exact', 'E.mutation b r.1 ∷ ', ''),
            ('Carrier', 'stock_fee', '(post (i, tt) b) 1 (evaluate', '(post (i, tt) b) 0 (evaluate'),
            ('Bridge', 'pending', 'issued (open_quote n) ≡ 2', 'issued (open_quote n) ≡ 1'),
            ('Bridge', 'reserve_cut', 'resolved (reserved n) ≡ 0', 'resolved (reserved n) ≡ 1'),
            ('Carrier', 'stock_pause', 'tail changed ≡ [ E.reply (inl (i, tt)) (send i b).0 ]',
             'tail changed ≡ []'),
            ('Carrier', 'stock_pause', 'DS.changed (i, tt) T.done (send i b).0 (send i b).1',
             'DS.changed (i, tt) T.done (send i b).0 b')]:
        path = work / 'src' / (module + '.antt')
        source = path.read_text()
        need(source.count(old) == 1, 'stale control ' + old)
        try:
            path.write_text(source.replace(old, new))
            result = elaborate(work, capture_output=True, text=True)
            log = result.stdout + result.stderr
            need(result.returncode and ('TypeMismatch: in `' + theorem + '`') in log, log)
            print('Rejected', module + '.' + theorem, old, '=>', new)
        finally:
            path.write_text(source)
    elaborate(work, check=True)
    goals = ['Orders.input', 'Carrier.direct', 'Carrier.cross', 'Bridge.c1', 'Bridge.agreement',
             'Bridge.charged', 'Bridge.inventory', 'Orders.every_order', 'Mixed.verified',
             'OneShot.preserves', 'Unwind.conservative', 'Unwind.accounting',
             'DirectAction.checked', 'ActionMixed.reflect_path', 'ActionMixed.project_path',
             'ActionMixed.verified', 'Carrier.stock_exact', 'Carrier.stock_fee',
             'Carrier.prefix', 'Carrier.paused', 'Bridge.prefixes', 'Bridge.pending',
             'DirectSteps.checked', 'Carrier.stock_prefix', 'Carrier.stock_pause',
             'Bridge.reserve_cut', 'Bridge.settlement_cut']
    kernels(work, ['Rattle.' + goal for goal in goals])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
