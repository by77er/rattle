#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay stack accesses with the physical memory and history semantics."""
import argparse
import json
from pathlib import Path
import tempfile

from parse import kernels
from stack import ROOT, HERE, elaborate, need


def prepare(root):
    src = root / 'src'
    src.mkdir()
    mounts = {'Rattle' + name: str(ROOT / 'logic/semantics' / name.lower())
              for name in ('Trees', 'Machine', 'Denotation', 'Integers', 'Language', 'Memory')}
    mounts.update(std=str((ROOT / 'antt/lib').resolve()),
                  native=str((ROOT / 'antt/lib/native').resolve()))
    (root / 'antt-project.json').write_text(json.dumps({
        'name': 'Rattle', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']
    }))
    modules = [HERE.parent / 'erasure/poll/Call.antt', HERE.parent / 'local/Steps.antt',
               HERE / 'Callback.antt', HERE / 'Install.antt', HERE / 'World.antt',
               HERE.parent / 'local/Execution.antt', HERE.parent / 'local/Forced.antt', HERE.parent / 'local/Recorded.antt',
               HERE / 'Legal.antt', HERE / 'Choices.antt',
               HERE / 'Limit.antt', HERE.parent / 'local/Meter.antt', HERE / 'AutoWorld.antt',
               HERE / 'Counter.antt', HERE / 'Protocol.antt', HERE / 'Monitor.antt', HERE / 'Cut.antt',
               HERE / 'Ledger.antt', HERE / 'MachineLedger.antt', HERE / 'ScopedFold.antt', HERE / 'OneShot.antt',
               HERE / 'OneShotRead.antt', HERE / 'ActionPath.antt',
               HERE / 'ReadProtocol.antt', HERE / 'Preservation.antt',
               HERE / 'Grammar.antt', HERE / 'Projection.antt', HERE / 'StackSource.antt',
               HERE / 'Parse.antt', HERE.parents[1] / 'semantics/src/Continuations.antt',
               *(HERE.parent / 'local' / f'{name}.antt'
                 for name in ('SourceRun', 'Reply', 'Publication', 'Boundary', 'Bindings'))]
    for path in modules:
        (src / path.name).write_text(path.read_text().replace('TreeBudget.', 'Rattle.').replace('direct.', 'Rattle.'))
    (src / 'Lib.antt').write_text(''.join(f'pub mod {p.stem}\n' for p in modules))


def mutations(root):
    source = root / 'src/World.antt'
    original = source.read_text()
    invalid = {'aliased allocation': '8192', 'unaligned allocation': '12289',
               'null allocation': '0', 'past address space': str(2**64 - 8)}
    for label, before, after in [
            *((label, '12288', address) for label, address in invalid.items()),
            ('stale action read', 'load q 8 8, from_offset 0 (padded inner)',
             'load q 8 8, from_offset 0 (padded outer)'),
            ('wrong provenance', 'let r = pointer_into 2 z', 'let r = pointer_into 1 z'),
            ('double free', 'free_stack q 8', 'free_stack r 8'),
            ('missing zero-size free', ',\n        (free_stack p 0, tt)', '')]:
        # Move the entire third block, including the requested allocation
        # address and expected pointer, so the allocation itself must fail.
        count = original.count(before)
        need(count > 1 if label in invalid else count == 1, 'stale mutation ' + label)
        altered = original.replace(before, after)
        if label == "double free":
            # A dead block fails before bounds checking.
            altered = altered.replace("rw (inside y 8, full y) refl", "refl")
        if label == 'missing zero-size free':
            # Remove the witness for the omitted step too. The remaining
            # steps must still establish the same final world.
            step = '(tt, finished, rw (inside x 0, empty x) refl, refl)'
            need(altered.count(step) == 1, 'missing free witness')
            altered = altered.replace(step, 'refl')
        source.write_text(altered)
        result = elaborate(root, capture_output=True, text=True)
        log = result.stdout + result.stderr
        claim = 'example' if label in invalid else 'run'
        need(result.returncode and f'TypeMismatch: in `{claim}`' in log,
             f'expected a replay failure for {label}\n{log[:1200]}')
        print('rejected', label)
    source.write_text(original)

    for module, label, before, after, claim in [
            ('ActionPath', 'ignore recorded observation', '≡ xs → observe xs ≡ some action →', '≡ xs → observe [] ≡ some action →', 'recorded'),
            ('OneShot', 'suppress publication', 'next (op i gs (push (E.publish i) q))', 'next (op i gs q)', 'correct'),
            ('OneShot', 'insert a wake before resuming', 'next (inl a, q) k = k a q',
             'next (inl a, q) k = k a (push (E.wake 0) q)', 'resumes'),
            ('OneShot', 'repeat interrupted cleanup', 'drain gs (push (E.canceled i) q)',
             'drain gs (drain gs (push (E.canceled i) q))', 'decided'),
            ('OneShot', 'forget enclosing cancellation', 'arm refl (extend op gs) q',
             'arm refl op q', 'selected'),
            ('OneShot', 'restore stale state', 'change f q = (f q.0,', 'change f q = (q.0,', 'history'),
            ('ScopedFold', 'reverse guard order', 'op i (inner ++ outer)', 'op i (outer ++ inner)', 'through'),
            ('ScopedFold', 'skip interrupted cleanup', 'drain gs (ret b)', 'ret b', 'decision'),
            ('ScopedFold', 'republish forwarded operation', 'pick i false _ gs k = note (E.relay i)',
             'pick i false _ gs k = note (E.publish i)', 'clause'),
            ('ScopedFold', 'lose interrupted guards', 'arm refl (decide i gs k) (extend op gs)',
             'arm refl (decide i gs k) op', 'clause'),
            ('ScopedFold', 'replace post-mutation state', '(k (f s) (f s))', '(k (f s) s)', 'read'),
            ('Ledger', 'erase publication', 'credit (E.publish i) = price i', 'credit (E.publish i) = 0', 'source'),
            ('Ledger', 'double relay credit', 'credit (E.relay i) = price i', 'credit (E.relay i) = price i + price i', 'balance'),
            ('Ledger', 'skip refusal charge', 'debit (E.canceled i) = price i', 'debit (E.canceled i) = 0', 'decision'),
            ('MachineLedger', 'swap prefix and suffix', 'F.history p v cut.1 []) in', 'F.history p v cut.2 []) in', 'every'),
            ('Cut', 'drop prefix at split', 'cut.1 (F.history p v cut.2 [])', 'cut.1 []', 'stitch'),
            ('Monitor', 'forget monitor state', 'let h = split (step s x).0 xs ys', 'let h = split s xs ys', 'split'),
            ('Recorded', 'erase history', 'F.history p v path [] ≡ xs', 'F.history p v path [] ≡ []', 'run'),
            ('Forced', 'missing invocation', '= T.invoke c ∷ xs', '= xs', 'recorded'),
            ('Forced', 'missing reply', '= T.reply u ∷ xs', '= xs', 'recorded'),
            ('Forced', 'charge scheduler pause', 'cost (pauses _) = 0', 'cost (pauses _) = 1', 'advance'),
            ('Forced', 'missing physical access', '= T.access m a ∷ xs', '= xs', 'accept'),
            ('Legal', 'unaligned fallback', 'inr bad ↦ (8,', 'inr bad ↦ (9,', 'second'),
            ('Legal', 'colliding fallback', 'range 24 8', 'range 8 8', 'spare'),
            ('Legal', 'reject before stores', 'bad (W.d', 'bad (W.a', 'third'),
            ('Choices', 'reuse consumed address', 'let two = later one', 'let two = one', 'replay'),
            ('Steps', 'unconstrained internal choice', 'fixed (chooses _ _ _ _) = ⊥',
             'fixed (chooses _ _ _ _) = Unit', 'earlier'),
            ('Preservation', 'ignore actual tape', 'n xs tape start ×', 'n xs [] start ×', 'establish'),
            ('Preservation', 'erase source responses', 'R.observe select xs ≡ letters',
             'R.observe select xs ≡ []', 'establish'),
            ('Preservation', 'add a phantom request', 'run []) ≡ (X.source input).quantity)',
             'run []) ≡ (X.source input).quantity + 1)', 'establish'),
            ('SourceRun', 'accept counter overflow', 'initial ≤ 254', 'initial ≤ 255', 'charged'),
            ('SourceRun', 'read back for wrong reply', 'eqb reply 41', 'eqb reply 42', 'charged'),
            ('SourceRun', 'truncate widened result', '(run h).0 ≤ 256 ×', '(run h).0 ≤ 255 ×', 'charged'),
            ('ReadProtocol', 'charge again on reply', 'fee _ = 0',
             'fee (answer depth _) = rate depth\n  fee _ = 0', 'reply'),
            ('ReadProtocol', 'ignore handler depth', 'fee (request depth) = rate depth',
             'fee (request depth) = rate 1', 'debit'),
            ('Meter', 'forget subsequent requests', 'price c + charge xs', 'price c', 'thread'),
            ('Limit', 'drop upper endpoint', 'f 0 + prev.0, step', 'prev.0, step', 'bound'),
            ('Forced', 'allow live stack on exit', 'clean w × pending', 'idle w × pending', 'retired'),
            ('Choices', 'ignore first address', 'first (x ∷ _) = x', 'first (x ∷ _) = 0', 'select')]:
        source = root / f'src/{module}.antt'
        original = source.read_text()
        need(original.count(before) == 1, 'stale mutation ' + label)
        source.write_text(original.replace(before, after))
        result = elaborate(root, capture_output=True, text=True)
        log = result.stdout + result.stderr
        need(result.returncode and f'in `{claim}`' in log,
             f'expected a path failure for {label}\n{log[:1200]}')
        print('rejected', label)
        source.write_text(original)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        prepare(root)
        elaborate(root, check=True)
        if args.kernels:
            kernels(root, ['Rattle.World.run', 'Rattle.World.retired', 'Rattle.World.addresses',
                           'Rattle.World.verified', 'Rattle.World.released',
                           'Rattle.Execution.visible', 'Rattle.Execution.execution',
                           'Rattle.Preservation.establish', 'Rattle.Preservation.all_starts', 'Rattle.Preservation.total',
                           'Rattle.Protocol.metered', 'Rattle.Protocol.exact_cost',
                           'Rattle.Protocol.remaining', 'Rattle.Protocol.within',
                           'Rattle.ReadProtocol.lexical', 'Rattle.ReadProtocol.receipt', 'Rattle.ReadProtocol.counted',
                           'Rattle.ReadProtocol.conserved', 'Rattle.SourceRun.charged',
                           'Rattle.ActionPath.recorded', 'Rattle.ActionPath.returns',
                           'Rattle.OneShotRead.exact', 'Rattle.OneShotRead.checked',
                           'Rattle.OneShot.correct', 'Rattle.OneShot.preserves',
                           'Rattle.ScopedFold.through', 'Rattle.ScopedFold.installed',
                           'Rattle.ScopedFold.compile', 'Rattle.ScopedFold.preserves',
                           'Rattle.Ledger.seq', 'Rattle.Ledger.delimiter', 'Rattle.Ledger.source',
                           'Rattle.Ledger.execute', 'Rattle.Ledger.split', 'Rattle.Ledger.prefixes',
                           'Rattle.MachineLedger.every', 'Rattle.MachineLedger.covered',
                           'Rattle.Cut.stitch', 'Rattle.Cut.every',
                           'Rattle.Monitor.split', 'Rattle.Monitor.prefix', 'Rattle.Monitor.covered',
                           'Rattle.Protocol.split', 'Rattle.Protocol.prefix', 'Rattle.Protocol.complete',
                           'Rattle.Recorded.run', 'Rattle.Forced.extends_visible', 'Rattle.Forced.extends',
                           'Rattle.Counter.split',
                           'Rattle.Forced.exact', 'Rattle.Forced.certify', 'Rattle.Forced.projected',
                           'Rattle.Forced.released', 'Rattle.Forced.advance', 'Rattle.Forced.bounded',
                           'Rattle.Forced.all_paths', 'Rattle.Forced.projection',
                           'Rattle.Legal.choose', 'Rattle.Choices.replay', 'Rattle.Choices.clean',
                           'Rattle.Legal.normalize', 'Rattle.Limit.adapt', 'Rattle.Limit.uniform',
                           'Rattle.Meter.split', 'Rattle.Meter.prefix',
                           'Rattle.AutoWorld.verified'])
        if args.mutations:
            mutations(root)
