#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check all quoted coroutines of one crate against a verified app link.

For a checked scoped bundle in $B, run from rattle/ with typed_body_quote built:

  python3 -B tests/native_effects/continuations/erasure/correspondence.py \
    --source "$B/input/src/input.rt" --crate input --frames "$B/input.frames" \
    --dependency "$B/resumable/resumable" --link "$B/resumable/resumable" \
    "$B/input/input" "$B/app/app"

--dependency supplies the interface stems needed to type the source. --link
lists all non-core theorem stems in dependency order, ending in app. The
source quotation, language items and .frames census are external inputs.
The checked claim starts at the typed quotation, after any scoped lowering.
"""
import argparse
from pathlib import Path
import tempfile

from placement import extract, identifiers, modules, verdict, kernels
from frame_binding import frames


def check(work, source, crate, census, dependencies, link, recheck):
    quote = extract(source, crate=crate, dependencies=dependencies)
    creators = identifiers(quote)
    if set(map(int, creators)) != set(frames(census.read_text())):
        raise ValueError('quoted creators differ from compiler frame inventory')
    src = modules(work, quote, proof=None)
    proofs = [stem.with_suffix('.theorem') for stem in link]
    result = verdict(work, src, 'checked', proofs)
    if result.returncode or not (work/'checked.cache/TreeBudget.Coverage.oantt').is_file():
        raise ValueError('missing correspondence verdict\n' + result.stdout)
    print(f'PASS {crate} linked frame and methods for {", ".join(creators)}', flush=True)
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
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), args.source, args.crate, args.frames,
              args.dependency, args.link, args.kernels)


if __name__ == '__main__':
    main()
