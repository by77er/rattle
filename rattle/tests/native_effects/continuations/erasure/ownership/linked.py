#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the drive and run quotations against the program returned by the partial.rt verdict."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from exercise import HEADERS, HERE, ROOT, SOURCE, collect, modules, render, verdict
from planner import build, callers
from placement import kernels
from source_schedule import attach, scheduler


def include(src, groups):
    with (src / 'Lib.antt').open('a') as lib:
        for folder, names in groups:
            for name in names.split():
                text = (folder / f'{name}.antt').read_text().replace('Rattle.', 'TreeBudget.')
                (src / f'{name}.antt').write_text(text)
                lib.write(f'pub mod {name}\n')


def boot_modules(src):
    include(src, (
        (HERE.parents[1] / 'source', 'Replay Return Callback Install'),
        (HERE.parent, 'Save Restore'),
        (HERE.parent / 'poll', 'Call FrameWorld Eligible'),
        (HERE, 'Methods Prefix Slice Driver First Allocate Caller Reach Task Handoff Waker'),
    ))
    proof = (HERE / 'Boot.antt').read_text()
    (src / 'Coverage.antt').write_text(proof)
    goals = re.findall(r'^pub (\w+) :', proof, re.M)
    if not {'start', 'launch', 'entered', 'handed', 'initialized', 'stored_owner'} <= set(goals):
        raise ValueError('incomplete boot proof')
    return goals


def driver_modules(src):
    include(src, (
        (HERE.parents[1] / 'local', 'Boundary Trace Steps Walk Bindings Publication Reply Execution'),
        (HERE.parents[1] / 'source', 'Parse Auto CallTree Closure World AutoWorld'),
        (HERE.parent / 'poll', 'CheckedWorld PhysicalCases EntryMemory Exchange Writes MainWrites'),
        (HERE, 'Turn Search TurnsLinked Cases CheckedDriver DriverMachine EntryThread'),
    ))
    return [f'TreeBudget.{module}.{key}' for module, keys in (
        ('Methods', 'run drive exchange noop from_waker poll'),
        ('Prefix', 'split storage'),
        ('Turn', 'lift join verified'),
        ('TurnsLinked', 'lift checked expand'),
        ('CheckedDriver', 'ordinary installed all'),
        ('PhysicalCases', 'physical ordinary installed'),
        ('Exchange', 'run machine'),
        ('Writes', 'ordinary installed'),
        ('MainWrites', 'exact totals'),
        ('DriverMachine', 'cases'),
        ('EntryMemory', 'matches physical silent'),
        ('EntryThread', 'valid thread execution'),
    ) for key in keys.split()]


def visit_modules(src):
    include(src, (
        (HERE.parents[2] / 'semantics/src', 'Permit Visits'),
        (HERE, 'VisitProof VisitLedger'),
    ))
    visits = src / 'Visits.antt'
    visits.write_text(visits.read_text().replace('effects.Permit', 'TreeBudget.Permit'))
    return [f'TreeBudget.{module}.{name}' for module, names in (
        ('VisitProof', 'balanced fresh issued'),
        ('VisitLedger', 'driver exact checked visits'),
    ) for name in names.split()]


def watch_modules(src):
    include(src, ((HERE, 'Watch WorldCuts LocalFlag Resident AtVisit'),))
    return [f'TreeBudget.{module}.{name}' for module, names in (
        ('Watch', 'untouched'),
        ('WorldCuts', 'at certified'),
        ('LocalFlag', 'isolated application'),
        ('Resident', 'during cases'),
        ('AtVisit', 'cases'),
    ) for name in names.split()]


def arm_modules(src):
    include(src, (
        (HERE.parent, 'Order'),
        (HERE, 'Flags History Route Arms'),
    ))
    return [f'TreeBudget.Arms.{name}' for name in (
        'homes', 'child_fields', 'borrows', 'accesses', 'owns', 'cases', 'replay', 'reachable',
    )]


def agreement_modules(src, original):
    include(src, (
        (HERE.parents[2] / 'semantics/src', 'Continuations'),
        (HERE.parent / 'poll', 'C1Release Agreement InputSchedule InputGrammar InputLink InputBindings'),
    ))
    attach(src, original)
    return [f'TreeBudget.{module}.{key}' for module, keys in (
        ('InputSchedule', 'shape classification'),
        ('InputGrammar', 'exact'),
        ('InputBindings', 'child_body parent_body frame destructor yielding finish driver run main'),
        ('InputLink', 'links helpers cases'),
        ('C1Release', 'fees cancel_first cancel_second completed'),
        ('Agreement', 'order preserves charged results termination correspondence'),
    ) for key in keys.split()]


def theorem_modules(work, derivation):
    # Only the theorem project can name crate.needs. Keep the baseline
    # proof files and receipt byte-for-byte unchanged unless requested.
    if not derivation:
        return ['--antt', 'Lib.antt=effects/proofs/Lib.antt'], []
    lib = work / 'Lib.antt'
    lib.write_text((ROOT / 'effects/proofs/Lib.antt').read_text() +
                   '\npub mod Loans\npub mod TransferRules\npub mod ParkedCopies\n'
                   'pub mod FirstContext\npub mod EntryRules\npub mod Reclaimed\n'
                   'pub mod ReleaseRules\npub mod Derivation\n')
    files = (lib, HERE.parent / 'Loans.antt', HERE / 'TransferRules.antt',
             HERE / 'ParkedCopies.antt', HERE / 'FirstContext.antt', HERE / 'EntryRules.antt',
             HERE / 'Reclaimed.antt', HERE / 'ReleaseRules.antt', HERE / 'Derivation.antt')
    goals = [f'Rattle-app-crate-proofs.Derivation.{name}' for name in (
        'exchange', 'scratch', 'pair', 'extra', 'flag', 'future', 'release', 'slots',
        'awaits', 'held', 'cancellation', 'instances', 'checked', 'guard',
        'owner', 'at_stop', 'permitted', 'retained', 'across', 'optional',
    )]
    goals.extend(f'Rattle-app-crate-proofs.TransferRules.{name}' for name in (
        'tested', 'dispatch', 'locals', 'suspend', 'changed', 'sibling', 'sound', 'surviving',
        'known', 'eligible', 'same_cases', 'restored', 'parked', 'saving', 'loading',
    ))
    goals.extend(f'Rattle-app-crate-proofs.ParkedCopies.{name}' for name in (
        'protect', 'publish', 'publish_frame', 'restore', 'wait', 'resume', 'cancel',
        'enter', 'poll', 'drop',
    ))
    goals.extend(f'Rattle-app-crate-proofs.FirstContext.{name}' for name in ('initial', 'call'))
    goals.extend(f'Rattle-app-crate-proofs.EntryRules.{name}' for name in (
        'initialized', 'checked', 'release-poll', 'release-drop', 'exchange-poll', 'exchange-drop',
    ))
    goals.extend(f'Rattle-app-crate-proofs.Reclaimed.{name}' for name in (
        'storage', 'within', 'claim', 'disjoint', 'tag_width', 'no_tag', 'tag_owned', 'pending',
        'occupied', 'no_child', 'nested', 'schema', 'slot_dead', 'post', 'slot_share',
    ))
    goals.extend(f'Rattle-app-crate-proofs.ReleaseRules.{name}' for name in (
        'slot', 'released', 'no_child', 'counts', 'clear', 'inner', 'cancel', 'cancel_child',
    ))
    return [arg for p in files for arg in ('--antt', f'{p.name}={p}')], goals


def check(work, stdlib, replay, boot=False, driver=False, agreement=False, arms=False,
          derivation=False, visits=False, watch=False):
    arms = arms or watch
    visits = visits or watch
    driver = driver or agreement or arms or visits
    reader = build(work, stdlib)
    original = SOURCE.read_bytes()
    ordinary = callers(reader, work)
    if agreement:
        ordinary += scheduler(SOURCE)
    quote = 'use Rattle.body.specs.Lowering as L\n' + render(collect(SOURCE)) + ordinary
    src = modules(work, quote, proof=None)
    # This verdict has its own lookup claims in place of the generic
    # per-coroutine coverage suite used by exercise.py.
    shutil.copyfile(HERE / 'Methods.antt', src / 'Coverage.antt')
    shutil.copyfile(HERE / 'Helpers.antt', src / 'Helpers.antt')
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Helpers\n')

    goals = boot_modules(src) if boot or driver else ('run', 'drive', 'exchange', 'noop', 'from_waker', 'poll')

    extra = driver_modules(src) if driver else []
    if agreement:
        extra.extend(agreement_modules(src, original))
    if arms:
        extra.extend(arm_modules(src))
    if visits:
        extra.extend(visit_modules(src))
    if watch:
        extra.extend(watch_modules(src))
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    proofs, claims = theorem_modules(work, derivation)
    subprocess.run(['build/effects', 'theorem', *HEADERS, '--untracked', *logic,
                    '--contracts', 'bazel-bin/library/core/core.contracts',
                    *proofs, '--output', work / 'app.theorem', SOURCE], cwd=ROOT, check=True)
    if claims:
        for module in ('Derivation', 'TransferRules', 'ParkedCopies', 'FirstContext', 'EntryRules',
                       'Reclaimed', 'ReleaseRules'):
            if not (work / f'app.theorem.cache/Rattle-app-crate-proofs.{module}.oantt').is_file():
                raise ValueError(f'missing checker proof module {module}')
        print('PASS checker suspension bindings, saved loans, framed suspension and cancellation rules')
    if SOURCE.read_bytes() != original:
        raise ValueError('partial.rt changed during quotation or theorem generation')
    result = verdict(work, src, 'checked')
    if result.returncode or not (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file():
        raise ValueError('caller lookup failed\n' + result.stdout[:2500])
    for module in {key.rsplit('.', 1)[0] for key in extra}:
        if not (work / 'checked.cache' / f'{module}.oantt').is_file():
            raise ValueError(f'missing proof module {module}')
    subprocess.run([work / 'checked'], check=True, timeout=10)
    for file in [reader, src / 'Source.antt', work / 'app.theorem', work / 'checked']:
        print(hashlib.sha256(file.read_bytes()).hexdigest(), file.name)
    print('PASS caller lookup and all eight completion/cancellation traces')
    if driver:
        digest = hashlib.sha256()
        for file in sorted(src.rglob('*.antt')):
            digest.update(file.relative_to(src).as_posix().encode() + b'\0')
            digest.update(hashlib.sha256(file.read_bytes()).digest())
        print(digest.hexdigest(), 'companion tree')
        print('PASS driver cases and whole main execution')
    if agreement:
        print('PASS C1 release trace and application correspondence')
    if arms:
        print("PASS parked frame ownership, saved loans and flag histories")
    if visits:
        print('PASS logical visits on child requests, completions and cancellations')
    if watch:
        print("PASS instruction-level local preservation and frame residency at all memory cuts")
    if replay:
        kernels(work, goals=(), coverage_goals=goals, extra_goals=extra + claims)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--stdlib', type=Path, help='flat bootstrap standard library interfaces and exports')
    parser.add_argument('--boot', action='store_true', help='check a concrete machine entry from initialized statics')
    parser.add_argument('--driver', action='store_true',
                        help='check the nested driver execution and memory trace, including boot')
    parser.add_argument('--agreement', action='store_true',
                        help='compare the complete application replay with the typed release model')
    parser.add_argument('--arms', action='store_true',
                        help='check physical cancellation entries and typed move histories')
    parser.add_argument('--derivation', action='store_true',
                        help='instantiate the async checker rules on the actual theorem derivations')
    parser.add_argument('--visits', action='store_true',
                        help='number child visits in the linked driver and application')
    parser.add_argument('--watch', action='store_true',
                        help='check live flag locals and storage between suspensions, including --arms and --visits')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), options.stdlib, options.kernels, options.boot, options.driver, options.agreement,
              options.arms, options.derivation, options.visits, options.watch)
