#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Cross-check an unpacked GitHub Actions report. No bootstrap is implied."""
import argparse
import json
from pathlib import Path
import re
import shlex

from release import PINS, commands, library_evidence, require, summarize

STATEMENTS = {
    'abstract': ['effects.Lower.correct', 'effects.Suspension.exact',
                 'effects.Suspension.verified', 'effects.Suspension.cancel_all',
                 'effects.Direct.checked', 'effects.Mixed.resume_checked', 'effects.Mixed.verified',
                 'effects.Mixed.no_spin', 'effects.Mixed.cancel_trace', 'effects.Mixed.unpolled',
                 'effects.Continuations.fresh',
                 'effects.Continuations.delimiter',
                 'effects.Continuations.transformed',
                 'effects.Continuations.shadowed',
                 'effects.Continuations.interrupted_clause',
                 'effects.Continuations.reversed_guards',
                 'effects.Continuations.silent',
                 'effects.Continuations.silent_cost',
                 'effects.Continuations.relayed',
                 'effects.Continuations.refusal',
                 'effects.Delimiters.shadow',
                 'effects.Delimiters.fallback',
                 'effects.Delimiters.outside',
                 'effects.Delimiters.reinstated',
                 'effects.Delimiters.single_publication',
                 'effects.Delimiters.resume_lookup',
                 'effects.Delimiters.bypass_sibling',
                 'effects.Delimiters.distinct_instances',
                 'effects.Delimiters.resumed_shadow',
                 'effects.Delimiters.served',
                 'effects.Observations.cleanup_log',
                 'effects.Observations.polls',
                 'effects.Observations.silent',
                 'effects.Observations.order',
                 'effects.Observations.project',
                 'effects.Observations.direct_releases',
                 'effects.FramePlan.initial',
                 'effects.FramePlan.example',
                 'effects.FrameCheck.sound',
                 'effects.FrameCheck.accepted',
                 'effects.FrameCheck.missing_site',
                 'effects.FrameCheck.unknown_local',
                 'effects.FrameCheck.aliased_home',
                 'effects.FrameCheck.overwritten_reply',
                 'effects.FrameCheck.bad_reply',
                 'effects.FrameCheck.reused_label',
                 'effects.FrameCheck.changed_instance'],
    'erasure': ['Rattle.FrameTypes.machine_local', 'Rattle.FrameTypes.witness_targets',
                'Rattle.Published.verified_local', 'Rattle.Locate.sound',
                'Rattle.Locate.fully_linked', 'Rattle.Cleanup.linked',
                'Rattle.Entry.linked', 'Rattle.Dispatch.linked',
                'Rattle.Numbering.ordered', 'Rattle.Labels.linked'],
    'application': ['Program.theorem', 'Rattle-app-crate-proofs.Bridge.match_tree',
                    'Rattle-app-crate-proofs.Bridge.bounded', 'TreeBudget.sites_8531378633731166868',
                    'TreeBudget.port_operand_2', 'TreeBudget.channel_pair_4',
                    'TreeBudget.typed_8531378633731166868',
                    'TreeBudget.resumes_8531378633731166868',
                    'TreeBudget.binding_8531378633731166868',
                    'TreeBudget.entry_8531378633731166868',
                    'TreeBudget.cancel_storage_8531378633731166868'],
    'reservation': ['Program.theorem', 'Rattle-refinement-crate-proofs.Endpoint.refine',
                    'Rattle-refinement-crate-proofs.admission-returns',
                    'Rattle-refinement-crate-proofs.transaction-returns',
                    'TreeBudget.port_operand_0', 'TreeBudget.channel_pair_1',
                    'TreeBudget.charge_operand_0', 'Rattle-refinement-crate-proofs.mandatory-returns',
                    'TreeBudget.typed_6179645482965663227',
                    'TreeBudget.resumes_6179645482965663227',
                    'TreeBudget.binding_6179645482965663227',
                    'TreeBudget.entry_6179645482965663227',
                    'TreeBudget.cancel_storage_6179645482965663227'],
    'checkout': ['Program.theorem', *(f'TreeBudget.linux{i}' for i in range(4))],
}


def kernels(folder, revision):
    for marker in ('revision', 'passed'):
        require((folder/marker).read_text() == revision + '\n', f'wrong kernel {marker}')
    summaries = {}
    for case, expected in STATEMENTS.items():
        summary = (folder/f'{case}.summary').read_text()
        lines = summary.splitlines()
        require(len(lines) == 4 + 2 * len(expected) and lines[:2] == ['kernel: new', 'kernel: proved']
                and re.fullmatch('checked: [1-9][0-9]* items', lines[2]) and lines[-1] == 'passed',
                f'{case}: incomplete kernel check')
        names = []
        for statement, evidence in zip(lines[3:-1:2], lines[4:-1:2], strict=True):
            match = re.fullmatch(r'-- content hash of the statement of "([^"]+)": [0-9a-f]{64}; [0-9]+ level parameters?', statement)
            require(match and re.fullmatch(r'-- it rests on [0-9]+ other items?; items that took an answer from native code: [0-9]+; axioms: none', evidence),
                    f'{case}: invalid statement or axiom report')
            names.append(match[1])
        require(names == expected, f'{case}: unexpected statements {names}')
        summaries[case] = summary
    return summaries


def verify(report, revision, local=None):
    project = report/'results'
    receipt = summarize(project)
    require(receipt['revision'] == revision, 'unexpected hosted revision')
    require(json.dumps(receipt, indent=2) + '\n' == (report/'receipt.json').read_text(),
            'receipt differs from retained evidence')
    require((report/'library-revisions').read_text().splitlines() ==
            [f'{name} {pin}' for name, pin in PINS.items()], 'library pins differ')
    # Extract the runner's path prefix as text. Read only the local copy.
    last = shlex.split((project/'commands').read_text().splitlines()[-1])
    root = Path(last[-1]).parents[2]
    commands(project, root/'effects-libraries', recorded_output=root/'effects-report/results')
    library_evidence(project, receipt['tool_sha256']['effects'])
    folder = report/'kernels'
    summaries = kernels(folder, revision)
    tools = (folder/'tools').read_text()
    expected = ['antt', 'antt-core', 'effects', 'requests', 'app', 'app', 'effects',
                'requests', 'checkout', 'Lib.antt']
    for name, line in zip(expected, tools.splitlines(), strict=True):
        digest, path = line.split('  ', 1)
        key = Path(path).name
        require(name == key and re.fullmatch('[0-9a-f]{64}', digest), 'bad tool or output hash')
        if key in ('effects', 'requests', 'antt'):
            require(digest == receipt['tool_sha256'][key], f'inconsistent {key}')
    if local:
        require(kernels(local, revision) == summaries, 'local and hosted kernel summaries differ')
    return revision + '\n' + tools + ''.join(f'\n{name}\n{summary}' for name, summary in summaries.items())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('revision', help='full SHA of the dispatched commit')
    parser.add_argument('--local', type=Path, help='same-revision recheck.sh --all directory')
    args = parser.parse_args()
    print(verify(args.report, args.revision, args.local), end='')
