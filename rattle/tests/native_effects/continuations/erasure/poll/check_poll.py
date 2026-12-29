#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check both paths through an emitted await, including the real poll dispatcher."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check import HERE, ROOT, project


def check_poll(work, kernels, fixture):
    src = project(work)
    config = work/'antt-project.json'
    mounts = json.loads(config.read_text())
    for name in ('Trees', 'Machine', 'Memory', 'Integers', 'Ieee'):
        mounts['mounts']['Rattle' + name] = str(ROOT/'logic/semantics'/name.lower())
    config.write_text(json.dumps(mounts))
    with (src/'Lib.antt').open('a') as lib:
        for module in ('Restore', 'Save', 'Tag', 'Cancel', 'Order', 'Guard'):
            lib.write(f'pub mod {module}\n')
            file = f'{module}.antt'
            (src/file).write_text((HERE/file).read_text())
        for module in ('Call', 'Poll', 'Eligible', 'Nested', 'Clear', 'Scope', 'Align', 'Coverage',
                       'FrameWorld', 'Cells', 'Replay', 'Physical', 'WorldTest',
                       'Placement', 'Geometry', 'Slots', 'CheckedSites', 'PollTypes', 'Cancellation', 'Allocated',
                       'DropHead', 'DropStore', 'DropInvoke', 'DropChain', 'DropOnce',
                       'DropRefresh', 'DropReady', 'DropCycle', 'DropSlots', 'ParkedRegion', 'Overlay'):
            lib.write(f'pub mod {module}\n')
            file = f'{module}.antt'
            (src/file).write_text((HERE/'poll'/file).read_text())
        if fixture:
            from quote.render import extract
            lib.write('pub mod Quoted\npub mod Sites\n')
            (src/'Quoted.antt').write_text(extract(HERE/'poll/nested.rt'))
            lib.write('pub mod Partial\npub mod DropCases\n')
            (src/'Partial.antt').write_text(extract(HERE/'ownership/partial.rt'))
            from check_mark import quotation
            lib.write('pub mod MarkBody\n')
            (src/'MarkBody.antt').write_text(quotation())
            for module in ('DropBounds', 'More', 'Operations', 'Cell', 'Setter', 'Digits', 'Mark', 'Child'):
                lib.write(f'pub mod {module}\n')
                file = f'{module}.antt'
                (src/file).write_text((HERE/'poll'/file).read_text())
            (src/'DropCases.antt').write_text((HERE/'poll/DropCases.antt').read_text())
            (src/'Sites.antt').write_text((HERE/'poll/Sites.antt').read_text())
    proof = src/'Poll.antt'
    cache = work/'cache'
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    cmd = [os.environ.get('ANTT', ROOT/'build/antt'), 'check', '-j', '1', src]
    subprocess.run(cmd, env=env, check=True)
    if kernels:
        checker = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
        goals = ['Rattle.Call.accept', 'Rattle.Call.invoke', 'Rattle.Eligible.retained']
        goals += ['Rattle.Poll.' + name for name in
                 ('shape', 'landing', 'first', 'resumed', 'pending_arm',
                  'ready_arm', 'early_method', 'returned', 'request', 'pending', 'ready', 'poll', 'cycle')]
        goals += ['Rattle.Nested.' + name for name in
                  ('equivalent', 'unique', 'enclosed', 'returns', 'restore', 'propagate', 'suspend',
                   'link', 'locate', 'poll', 'cycle', 'rearm', 'duplicate')]
        goals += ['Rattle.Clear.join', 'Rattle.Clear.expand', 'Rattle.Clear.simple',
                  'Rattle.Scope.hidden', 'Rattle.Scope.cleanup', 'Rattle.Align.compose',
                  'Rattle.Align.loop', 'Rattle.Align.paired', 'Rattle.Align.await',
                  'Rattle.Coverage.body', 'Rattle.Coverage.compilation', 'Rattle.Coverage.checked',
                  'Rattle.Coverage.lowered', 'Rattle.Coverage.poll']
        goals += ['Rattle.FrameWorld.' + name for name in
                  ('logged', 'padding', 'written', 'start', 'locate', 'read', 'write', 'parked')]
        goals += ['Rattle.Tag.route_as', 'Rattle.Nested.poll_as', 'Rattle.Cells.intact',
                  'Rattle.Cells.plan', 'Rattle.Cells.ready', 'Rattle.Replay.stores', 'Rattle.Replay.loads',
                  'Rattle.Physical.decode', 'Rattle.Physical.publish', 'Rattle.Physical.cycle',
                  'Rattle.Replay.reload', 'Rattle.Overlay.parked', 'Rattle.Overlay.handoff']
        goals += ['Rattle.Placement.' + name for name in
                  ('representation', 'hidden', 'first', 'placed', 'address', 'resolved')]
        goals += ['Rattle.Geometry.' + name for name in ('exclusive', 'fitting', 'valid', 'apart')]
        goals += ['Rattle.Slots.' + name for name in
                  ('nonzero', 'locate', 'disjoint', 'legal', 'shaped_slots', 'physical')]
        goals += ['Rattle.WorldTest.' + name for name in
                  ('owned', 'preserved', 'overlap', 'wrong_block', 'misaligned', 'past_end', 'narrow')]
        goals += ['Rattle.CheckedSites.body', 'Rattle.CheckedSites.eligible']
        goals += ['Rattle.PollTypes.' + name for name in
                  ('types', 'lookup', 'result', 'variable', 'temporary', 'tag', 'cursor', 'tagged', 'cancellation')]
        goals += ['Rattle.Cancellation.' + name for name in ('entries', 'linear', 'row', 'replay')]
        goals += ['Rattle.Allocated.' + name for name in ('select', 'layout', 'cycle')]
        goals += ['Rattle.DropHead.first', 'Rattle.PollTypes.flags']
        for module, names in (
                ('DropStore', ('lowers', 'tail', 'execute', 'clears', 'annotation')),
                ('DropInvoke', ('early', 'resident', 'invoke')),
                ('DropChain', ('ordered', 'run')),
                ('DropOnce', ('spent', 'scratch', 'silent', 'once')),
                ('DropRefresh', ('preserve', 'refresh')),
                ('DropReady', ('start', 'agrees', 'preserve', 'chain')),
                ('DropCycle', ('complete',)),
                ('ParkedRegion', ('selected', 'intact', 'widen', 'extend', 'recover', 'within')),
                ('DropSlots', ('direct', 'pair', 'subfield'))):
            goals.extend('Rattle.' + module + '.' + name for name in names)
        if fixture:
            goals += ['Rattle.DropBounds.' + name for name in
                      ('direct', 'projection', 'positive', 'protected', 'first', 'second')]
            goals += ['Rattle.' + name for name in
                      ('More.fetch', 'More.field', 'Cell.get', 'Cell.replace', 'Cell.again',
                       'Setter.lift', 'Setter.request', 'Setter.exchange', 'Setter.preserve',
                       'Setter.destroy', 'Setter.finish', 'Setter.sequence', 'Setter.trivial',
                       'Digits.result', 'Digits.paths', 'Mark.checked', 'Mark.execute')]
            goals += ['Rattle.Child.' + name for name in
                      ('checked', 'selected', 'supported', 'complete', 'stored', 'exclusive', 'descend', 'cancel')]
            goals += ['Rattle.DropCases.' + name for name in ('checked', 'first', 'second', 'repeated')]
            goals += ['Rattle.Sites.' + name for name in
                      ('checked', 'matched', 'ordinals', 'site1', 'site2', 'site3', 'eligible', 'covered')]
        output = subprocess.check_output(
            [checker, '--kernel', 'both', '--hashes', '--allow-native-ext', 'nat,char,string',
             *(arg for goal in goals for arg in ('--show', goal)), cache], text=True)
        rows = output.splitlines()
        names = [line.split('"')[1] for line in rows if line.startswith('-- content hash of the statement of ')]
        if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(rows) or names != goals
                or sum(s.endswith('; axioms: none') for s in rows) != len(goals)):
            raise ValueError('incomplete poll kernel evidence')
        for line in rows:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                print(line)
    mutations = [
        ('next source ≡ env source', 'next source ≡ fresh source', 'cycle'),
        ('from_label state (body +++ rest) ≡ some (loads +++ child rest)',
         'from_label state (body +++ rest) ≡ some (child rest)', 'landing'),
        ('env 1 ≡ some cx', 'env 0 ≡ some cx', 'request'),
        ('S.drain put (suc (R.reads lang c ctx types final base expected xs))',
         'S.drain put (R.reads lang c ctx types final base expected xs)', 'pending'),
        ('pure (returning (aggregate own 0 (to_values [])))\n  returned',
         'pure (returning (aggregate own 1 (to_values [])))\n  returned', 'returned'),
        ('call callee [ child_value ] ty', 'call callee [ value ] ty', 'ready'),
        ('R.advance mem (suc (R.reads lang c ctx types mem base expected xs))',
         'R.advance mem (R.reads lang c ctx types mem base expected xs)', 'poll'),
    ]
    mutations = [(proof, *change) for change in mutations]
    nested = src/'Nested.antt'
    mutations.extend([
        (src/'Placement.antt', 'types ≡ [ scalar C.u32', 'types ≡ [ scalar M.bool', 'first'),
        (src/'Placement.antt', 'm.frame.hides_niche ≡ true', 'm.frame.hides_niche ≡ std.Bool.false', 'hidden'),
        (src/'Geometry.antt', '→ eqb i j ≡ false → F.apart', '→ eqb i j ≡ true → F.apart', 'apart'),
        (src/'Slots.antt', 'result.0 + 1 ≡ i', 'result.0 + 0 ≡ i', 'nonzero'),
        (src/'Slots.antt', 'layout.size ≡ shape.size', 'layout.size ≡ shape.align', 'physical'),
        (src/'Allocated.antt', 'range base.address l.size', 'range base.address l.align', 'cycle'),
        (src/'Allocated.antt', 'known x.future xs cells keeper.0', 'known x.dest xs cells keeper.0', 'cycle'),
        (src/'WorldTest.antt', 'G.At tag (record', 'G.At value (record', 'narrow'),
        (src/'WorldTest.antt', 'target.int_max_align ≡ 8', 'target.int_max_align ≡ 2', 'narrow'),
        (src/'CheckedSites.antt', 'body b (more ++ xs) n h', 'body b xs n h', 'step'),
        (src/'CheckedSites.antt', 'step (loop b) xs n h = body b xs (n + 1) h',
         'step (loop b) xs n h = body b xs n h', 'step'),
        (src/'PollTypes.antt', 'tag = temporary 3', 'tag = temporary 2', 'tag'),
        (src/'PollTypes.antt', '[ M.non_null, M.non_null ] ++', '[ M.non_null ] ++', 'types'),
        (src/'PollTypes.antt', 'C.local_of lang c (length (C.locals lang c))',
         'C.local_of lang c (length (C.locals lang c) + 1)', 'result'),
        (src/'Allocated.antt', 'lowered scope x.polled local', 'lowered scope x.dest local', 'cycle'),
        (src/'Cancellation.antt', '→ c.is_linear ≡ true', '→ c.is_linear ≡ false', 'linear'),
        (src/'Cancellation.antt', 'get_elem? (K.sites lang c) x.state',
         'get_elem? (K.sites lang c) 0', 'row'),
        (src/'Cancellation.antt', '(C.convention lang c) x.cleanup',
         '(C.convention lang c) c.on_cancel', 'replay'),
        (src/'Cancellation.antt', 'me count later (run_body', 'me 0 later (run_body', 'replay'),
        (src/'Allocated.antt', 'region cells poll.0', 'region cells before', 'cycle'),
        (src/'DropHead.antt', 'O.decision lang c bits place', 'false', 'first'),
        (src/'DropStore.antt', 'M.constant M.bool 0)) ⨾ store', 'M.constant M.bool 1)) ⨾ store', 'lowers'),
        (src/'DropInvoke.antt', 'A.reply ctx types fresh out suffix',
         'A.reply ctx types env out suffix', 'invoke'),
        (src/'DropChain.antt', 'S.ending code) env)\n      run skip',
         'S.ending code) (λ _. std.Option.none))\n      run skip', 'run'),
        (src/'DropOnce.antt', 'dead n (S.clear lang c (n ∷ xs) env)',
         'dead n (S.clear lang c xs env)', 'spent'),
        (src/'DropRefresh.antt', 'D.after lang c resolve env place w n ≡ env n',
         'D.after lang c resolve env place w n ≡ env 0', 'preserve'),
        (src/'DropCycle.antt', 'I.observes events trace', 'I.observes std.List.[] trace', 'complete'),
        (src/'Coverage.antt', 'x.state ≡ suc i', 'x.state ≡ i', 'poll'),
        (src/'Coverage.antt', 'N.row lang c (suc i)', 'N.row lang c i', 'checked'),
        (src/'Align.antt', 'some (M.loop b ⨾ M.skip)', 'some (M.block b ⨾ M.skip)', 'loop'),
        (src/'Scope.antt', '(stack : home_of c.function x ≡ some on_stack)',
         '(stack : home_of c.function x ≡ some in_local)', 'step'),
        (src/'Eligible.antt', 'member future (C.with_flags', 'member dest (C.with_flags', 'retained'),
        (nested, 'next source ≡ env source', 'next source ≡ fresh source', 'cycle'),
        (nested, 'n ≡ index × ltb n', 'n ≡ 0 × ltb n', 'unique'),
        (nested, 'M.skip, M.loop (inner 1 body) ⨾ M.skip', 'M.skip, M.skip', 'rearm'),
        (nested, 'sample 2 M.skip))) ≡ false', 'sample 2 M.skip))) ≡ true', 'duplicate'),
        (nested, 'restore ctx types mem frames loads code changed',
         'restore ctx types mem [] loads code changed', 'poll_as'),
        (src/'ParkedRegion.antt', 'resident a cells × a.payload ≡ none',
         'resident a cells × a.payload ≡ some (λ _. RattleLanguage.Value.uninit)', 'selected'),
        (src/'ParkedRegion.antt', 'bytes (clear ∙ found)', 'bytes found', 'recover'),
        (src/'Overlay.antt', 'before memory start slot small', 'before W.empty start slot small', 'parked'),
        (src/'Overlay.antt', '× W.Owns me id (P.span child) poll.0 memory',
         '× W.Owns me id (P.span child) poll.0 W.empty', 'parked'),
        (src/'Overlay.antt', 'K.outcome lang c m lowered checked i x at ctx a.p p',
         'K.outcome lang c m lowered checked i x at ctx p p', 'handoff'),
        (src/'Physical.antt', '× next source ≡ env source', '× next source ≡ fresh source', 'cycle'),
        (src/'Physical.antt', 'steps later (run_body', '0 later (run_body', 'cycle'),
        (src/'FrameWorld.antt', 'perform_plain target me (store p n a bytes)',
         'perform_plain target me (store p n 1 bytes)', 'write'),
        (src/'FrameWorld.antt', 'done (padded n bytes, after)', 'done (bytes, after)', 'read'),
        (src/'WorldTest.antt', 'pointer_into 1 64', 'pointer_into 0 64', 'wrong_block'),
        (src/'WorldTest.antt', 'value 4 4 new tag 8 4', '(pointer_into 0 72) 4 4 new tag 8 4', 'overlap'),
    ])
    if fixture:
        mutations.extend([
            (src/'DropBounds.antt', 'active 1 19', 'active 1 12', 'second'),
            (src/'DropBounds.antt', 'active 0 12', 'active 0 6', 'first'),
            (src/'Mark.antt', '[ ptr cell, sum ] (scalar M.unit) unit',
             '[ ptr cell, old ] (scalar M.unit) unit', 'execute'),
            (src/'Mark.antt', 'field 1)) ⨾ add', 'field 0)) ⨾ add', 'checked'),
            (src/'Digits.antt', '1430 1432', '1430 1423', 'paths'),
            (src/'Cell.antt', 'some (after, pure (returning old))',
             'some (after, pure (returning fresh))', 'replace'),
            (src/'Setter.antt', 'S.drain put 1 before (replaced old) ≡ some (after, tail)',
             'S.drain put 0 before (replaced old) ≡ some (after, tail)', 'sequence'),
            (src/'Setter.antt', 'root tail ≡ op (inr (call target [ ptr p ]',
             'root tail ≡ op (inr (call target [ ptr cell ]', 'sequence'),
            (src/'Setter.antt', 'free_stack p w.layout.size', 'free_stack cell w.layout.size', 'sequence'),
            (src/'Cell.antt', 'R.advance final 1', 'R.advance before 1', 'again'),
            (src/'Child.antt', 'site.kept ≡ [ 1, 2, 5 ]', 'site.kept ≡ [ 1, 0, 5 ]', 'selected'),
            (src/'Child.antt', 'target Parent.tail) [ ptr mark.p ]',
             'target Parent.tail) [ ptr base ]', 'descend'),
            (src/'Child.antt', 'l unit ≡ pure (returning unit)',
             'k unit ≡ pure (returning unit)', 'descend'),
            (src/'DropCases.antt', 'result env 0 12 b', 'result env 0 19 b', 'first'),
            (src/'DropCases.antt', 'result env 1 19 b', 'result env 1 19 true', 'second'),
            (src/'DropCases.antt', 'tail 9) extra ≡ false', 'tail 9) extra ≡ true', 'repeated'),
        ])
        mutations.append((src/'Sites.antt', 'fragment lang walk 6 8 9 3 2', 'fragment lang walk 6 4 9 3 2', 'site2'))
    for proof, original, mutation, goal in mutations:
        text = proof.read_text()
        if text.count(original) != 1:
            raise ValueError('stale poll mutation')
        proof.write_text(text.replace(original, mutation))
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        proof.write_text(text)
        lines = (result.stdout + result.stderr).splitlines()
        if result.returncode != 1 or not any(
                f'{proof.name}:' in line and f'in `{goal}`' in line and
                ('TypeMismatch:' in line or 'RewriteNoOccurrence:' in line) for line in lines):
            raise ValueError('unexpected mutation result\n' + '\n'.join(lines[-24:]))
        print(f'PASS rejected mutation in {proof.stem}.{goal}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--fixture', action='store_true', help='quote and check nested.rt')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check_poll(Path(directory), options.kernels, options.fixture)
