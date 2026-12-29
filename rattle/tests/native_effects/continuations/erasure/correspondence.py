#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check all quoted coroutines of one crate against a verified app link.

For a checked scoped bundle in $B, run from rattle/ with typed_body_quote built:

  python3 -B tests/native_effects/continuations/erasure/correspondence.py \
    --source "$B/input/src/input.rt" --crate input --frames "$B/input.frames" \
    --dependency "$B/resumable/resumable" --link "$B/resumable/resumable" \
    "$B/input/input" "$B/app/app"

--dependency supplies the interface stems needed to type the source. --link
lists all non-core theorem stems in dependency order, ending in the executable crate.
The compiler checks its storage equations and the verdict reads the same
quotation. Both rely on the typed reader and reconstructed compiler inputs.
"""
import argparse
from pathlib import Path
import tempfile

import sys
from placement import HERE, identifiers, modules, verdict, kernels
sys.path.insert(0, str(HERE/'quote'))
import lang_link
from render import collect, bodies
from frame_binding import frames
from tap import AUDIT


def compare(rows, plan):
    """Compare the two independent readers before normalizing any type indices."""
    (creator, n, _, frame, poll, linear, _, _, start, end), = rows['frame']
    (_, _, _, drop, _, *layout, drop_id), = plan['frame']
    if layout != [frame, poll, n, start, end] or drop != ('-' if linear == 'true' else drop_id):
        raise ValueError(f'{creator}: stale frame header')
    variables = [[ty, mode, mutable, pinned] for ty, mutable, pinned, mode, *_ in rows['var']]
    fields, = rows['fields']
    for key, expected in [('var', variables), ('field', [[v] for v in fields]),
                          ('shared', rows['shared']), ('flag', rows['flag'])]:
        if plan[key] != [[str(i), *row] for i, row in enumerate(expected)]:
            raise ValueError(f'{creator}: stale {key} table')
    sites = []
    for point, (_, lo, size, _, op, *args) in enumerate(rows['stmt']):
        if op == 'await':
            dest, child, polled, witness, label, *cleanup = args
            sites.append([label, str(point), lo, str(int(lo)+int(size)),
                          dest, child, polled, witness, *cleanup])
    if plan['await'] != sites:
        raise ValueError(f'{creator}: stale await inventory')


def census_ids(facts, census):
    groups = bodies(facts) if facts else []
    creators = [rows['frame'][0][0] for rows in groups]
    records = frames(census.read_text())
    if len(set(creators)) != len(creators) or set(map(int, creators)) != set(records):
        raise ValueError('quoted creators differ from compiler frame inventory')
    for rows, creator in zip(groups, creators, strict=True):
        compare(rows, records[int(creator)])
    return creators


def check(work, source, crate, census, dependencies, link, recheck, headers=None):
    facts = collect(source, crate=crate, dependencies=dependencies)
    creators = census_ids(facts, census)
    check_facts(work, facts, creators, link, recheck, headers)


def check_facts(work, facts, creators, link, recheck, headers, *, routes=None):
    storage = work/'storage'
    storage.mkdir()
    quote = lang_link.check(storage, headers, False, recheck, facts=facts)
    if identifiers(quote) != creators:
        raise ValueError('missing, duplicate or reordered quotation')
    src = modules(work, quote, proof=None)
    if routes is not None:
        (src/'Routes.antt').write_text(routes)
        with (src/'Lib.antt').open('a') as library:
            library.write('pub mod Routes\n')
    proofs = [stem.with_suffix('.theorem') for stem in link]
    result = verdict(work, src, 'checked', proofs, crate=link[-1].name)
    if (result.returncode or AUDIT not in result.stdout.splitlines()
            or (work/'checked.axioms').exists() or not (work/'checked').is_file()
            or not (work/'checked.cache/TreeBudget.Coverage.oantt').is_file()):
        raise ValueError('missing correspondence verdict\n' + result.stdout)
    if routes is not None and not (work/'checked.cache/TreeBudget.Routes.oantt').is_file():
        raise ValueError('missing linked route proofs')
    print(f'PASS {link[-1].name} linked frame and methods for {", ".join(creators)}', flush=True)
    if recheck:
        caches = [stem.with_suffix(ext) for stem in link[:-1]
                  for ext in ('.contracts.cache', '.theorem.cache')]
        caches.append(link[-1].with_suffix('.theorem.cache'))
        kernels(work, goals=(), caches=caches)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--crate', required=True)
    parser.add_argument('--frames', required=True, type=Path)
    parser.add_argument('--dependency', action='append', default=[], type=Path)
    parser.add_argument('--link', required=True, nargs='+', type=Path)
    parser.add_argument('--headers', type=Path, help='flat directory of compiler interfaces')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), args.source, args.crate, args.frames,
              args.dependency, args.link, args.kernels, args.headers.resolve() if args.headers else None)


if __name__ == '__main__':
    main()
