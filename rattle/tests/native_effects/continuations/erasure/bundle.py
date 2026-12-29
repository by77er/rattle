#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check every typed coroutine in a native scoped bundle in one linked verdict."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile

from correspondence import bodies, census_ids, check_facts, collect
from placement import ROOT
import frame_binding
import frame_methods
import routeproof
import typed_sites


def sources(bundle):
    index = json.loads((bundle/'suspensions.json').read_text())
    if index['format'] != 'rattle-suspension-source-1' or not index['crates']:
        raise ValueError('unsupported or empty source inventory')
    records = index['crates']
    if any(not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]*', key) for key in records):
        raise ValueError('invalid crate name')
    if 'resumable' in records or {p.stem for p in bundle.glob('*.frames')} != {*records, 'resumable'}:
        raise ValueError('incomplete crate inventory')
    yield 'resumable', ROOT/'effects/resumable/src/lib.rt'
    previous = []
    # Each scoped crate sees the summaries of all earlier arguments.
    for crate in sorted(records, key=lambda k: len(records[k]['imports'])):
        record = records[crate]
        if record['imports'] != previous:
            raise ValueError(f'{crate}: stale or unordered imports')
        source, = (bundle/crate/'src').glob('*.rt')
        if sha256(source.read_bytes()).hexdigest() != record['emitted_sha256']:
            raise ValueError(f'{crate}: emitted source changed')
        summary = json.loads((bundle/crate/'effects.json').read_text())
        data = json.dumps(summary, sort_keys=True, separators=(',', ':'), allow_nan=False)
        previous.append(dict(crate=crate, sha256=sha256(data.encode()).hexdigest()))
        yield crate, source


def inventory(bundle):
    creators = []
    facts = []
    link = []
    inputs = json.loads((bundle/'suspensions.json').read_text())['crates']
    for crate, source in list(sources(bundle)):
        raw = collect(source, crate=crate, dependencies=link)
        ids = census_ids(raw, bundle/f'{crate}.frames')
        groups = bodies(raw) if raw else []
        if crate == 'resumable':
            methods = typed_sites.runtime(groups)
        else:
            records = frame_binding.frames((bundle/f'{crate}.frames').read_text())
            typed_sites.check(groups, records, inputs[crate], methods)
        if set(creators).intersection(ids):
            raise ValueError(f'{crate}: duplicate creator across crates')
        creators.extend(ids)
        if ids:
            facts.append(raw.rstrip('\n')+'\n')
        link.append(bundle/crate/crate)
    if not creators:
        raise ValueError('no typed coroutine')
    return ''.join(facts), creators, link


def route_module(bundle):
    """Replay native route equations on the exact same compiled_program."""
    text = (bundle/'checked/Lib.antt').read_text()
    header = 'mod TreeBudget where\n'
    if text.count(header) != 1:
        raise ValueError('expected the native scoped verdict')
    routes = json.loads((bundle/'routes.json').read_text())
    if len(re.findall(r'^pub lexical_receiver_[0-9]+ :', text, re.M)) != len(routes):
        raise ValueError('incomplete source receiver proofs')
    if routeproof.checks(routes) not in text:
        raise ValueError('stale source receiver proof')
    files = sorted(bundle.glob('*.frames'))
    polls = set()
    for path in files:
        for rows in frame_binding.frames(path.read_text()).values():
            plan = frame_binding.reconstruct(rows)
            if plan.poll in polls:
                raise ValueError('repeated poll in frame inventory')
            polls.add(plan.poll)
            proof = frame_binding.certificate(plan.poll, plan)
            binding = proof[proof.index('pub binding_'):]
            if binding not in text:
                raise ValueError('stale linked frame binding')
    if set(map(int, re.findall(r'^pub binding_([0-9]+) :', text, re.M))) != polls:
        raise ValueError('incomplete linked frame bindings')
    ids = ''.join(frame_methods._claims(files))
    imports = ('from TreeBudget.base.specs.Item use child_id\n'
               'from TreeBudget.Codes use codes\n')
    return text.replace(header, imports) + '\n' + ids


def check(bundle, headers, kernels):
    facts, creators, link = inventory(bundle)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        check_facts(work, facts, creators, link, kernels, headers, routes=route_module(bundle))
        binary = (work/'checked').read_bytes()
        if binary != (bundle/'checked/app').read_bytes():
            raise ValueError('linked executable changed')
        print(f'PASS {len(creators)} creators across {len(link)} crates, executable {sha256(binary).hexdigest()}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--headers', type=Path)
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    check(args.bundle.resolve(), args.headers.resolve() if args.headers else None, args.kernels)
