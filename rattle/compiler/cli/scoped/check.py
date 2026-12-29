#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a fresh set of scoped crates. Publish artifacts only after all checks pass."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys

from lower import Diagnostic, Program, NAME, validate_export
import resolution
import frames

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'compiler/cli/requests'))
from calls import standalone
from tap import AUDIT

DEFAULT_PROOF = ROOT / 'tests/native_effects/frames/proofs/Lib.antt'


class CheckedSupport:
    """One frozen toolchain and core, in one process. No persistent cache."""

    def __init__(self):
        self._files = None

    @property
    def ready(self):
        return self._files is not None

    @staticmethod
    def _snapshot(folder):
        return {path.relative_to(folder): path.read_bytes()
                for path in folder.rglob('*') if path.is_file()}

    def _keep(self, folder):
        self._source = self._snapshot(ROOT/'effects/resumable')
        self._files = self._snapshot(folder)

    def _restore(self, folder):
        if self._snapshot(ROOT/'effects/resumable') != self._source:
            raise ValueError('resumable sources changed during repeated checks')
        for relative, data in self._files.items():
            dest = folder/relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)


def check(output, inputs, policy, core, suspend=False, native=False, infer_allowances=False, deps=(),
          infer_branches=False, *, emit_mir=False, _support=None):
    # Internal hook for same-process repeated builds with fixed dependencies.
    # The CLI always builds support from source.
    if _support is not None and not (core and suspend and native and not policy):
        raise ValueError('prebuilt support requires native core suspension checks')
    if infer_branches and not suspend:
        raise ValueError('--infer-branches requires --suspend')
    if suspend and infer_allowances:
        raise ValueError('allowance candidates support direct handlers only')
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('choose a new output directory')
    libs = ['core'] if core else 'core os access global alloc heap std'.split()
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        summaries = []
        programs = []
        names = set(libs) | {"checked"}
        sources = []
        frontend = Program
        if suspend:
            from combined import Program as CombinedProgram
            frontend = CombinedProgram
            names.add('resumable')
            (stage/'resumable').mkdir()
            sources.append(('resumable', ROOT/'effects/resumable/src/lib.rt'))
        origins = {}
        entries = [(f'{name}={src}', export) for name, src, export in deps]
        entries.extend((spec, None) for spec in inputs)
        for spec, export in entries:
            name, eq, path = spec.partition('=')
            if not eq or not NAME.fullmatch(name) or name in names:
                raise ValueError(f'expected unique crate=source, got {spec}')
            names.add(name)
            src = Path(path).resolve(strict=True)
            origins[name] = src
            folder = stage / name
            (folder/'src').mkdir(parents=True)
            try:
                program = frontend(src.read_text(), name, summaries)
                summary = program.summary()
                if export is not None:
                    summary = validate_export(summary, export)
            except Diagnostic as error:
                owner = str(error).partition(':')[0]
                raise Diagnostic(f'{origins.get(owner, src)}: {error}') from error
            summaries.append(summary)
            programs.append(program)
            (folder/'effects.json').write_text(json.dumps(summary, indent=2, sort_keys=True)+'\n')
            dest = folder/'src'/src.name
            dest.write_text(program.emit(infer_allowances=True) if infer_allowances else program.emit())
            if infer_allowances:
                from allowances import explain
                report = explain(program)
                (folder/'inference.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
                for fn, info in report.items():
                    if info['kind'] == 'candidate':
                        print(f"{src}:{info['line']}: checking {name}::{fn} {info['clause']}", file=sys.stderr)
            for kind in ('proofs','specs'):
                orig = src.parent.parent/kind
                if src.parent.name == 'src' and orig.is_dir():
                    shutil.copytree(orig, folder/kind)
            if not (folder/'proofs').exists():
                (folder/'proofs').mkdir()
                shutil.copyfile(DEFAULT_PROOF,folder/'proofs/Lib.antt')
            sources.append((name,dest))
        projections = []
        if not policy or infer_branches:
            projections = prove(stage,sources,libs,programs,suspend,infer_branches, _support)
        routes = [r for p in programs for r in (p.direct if suspend else p).routes]
        if suspend:
            import source_inventory
            sites = source_inventory.inventory(programs)
            for p, (_, src) in zip(programs, sources[1:], strict=True):
                if src.read_text() != p.code:
                    raise Diagnostic(f'{src}: staged suspension output changed')
                routes.extend(sites['crates'][p.direct.crate]['routes'])
            (stage/'suspensions.json').write_text(json.dumps(sites, indent=2)+'\n')
        (stage/'routes.json').write_text(json.dumps(routes, indent=2)+'\n')
        if policy:
            if json.loads(policy.read_text())['root'] != sources[-1][0]+'::main':
                raise ValueError('policy root must match the last crate')
            cmd = ['python3','-B','compiler/cli/requests/enforce.py',policy.absolute(),
                   sources[-1][1],stage/'checked']
            for name,path in sources[:-1]:
                cmd += ['--dep',f'{name}={path}']
            cmd.extend(['--emit-mir', '--routes', stage/'routes.json'])
            if suspend:
                cmd.append("--bind-frames")
            subprocess.run(cmd+(['--core'] if core else []),cwd=ROOT,check=True)
            folder = stage/'checked/projections'
            policy_files = [folder/f'{name}.ir' for name,_ in sources]
            receipt = json.loads((stage/'checked/policy.json').read_text())
            (frames if suspend else resolution).audit(stage, programs, policy_files, receipt)
            if suspend:
                for name, _ in sources:
                    (folder/f'{name}.frames').replace(stage/f'{name}.frames')
            if emit_mir:
                for file in policy_files:
                    file.replace(stage/file.name)
            shutil.rmtree(folder)
        elif native:
            verdict(stage,sources,libs,projections,bind_frames=suspend)
        if _support is not None and not _support.ready:
            # Populate only after a complete, audited native verdict.
            _support._keep(stage/'resumable')
        if not emit_mir:
            for file in projections:
                file.unlink()
        stage.rename(output)


def verdict(stage, sources, libs, projections=None, *, bind_frames=False):
    compiler = os.environ.get('RATTLE','build/effects')
    logic = (ROOT/'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    if logic[0] != '--logic-hashes' or logic[-2] != '--checked-logic':
        raise ValueError("unexpected logic input layout")
    logic[1] = 'bazel-bin/bazel/linux_logic.hashes'
    host = logic[:-2] + ['--logic','RattleLinuxHost=logic/linux/host/src',
                         '--checked-logic','bazel-bin/bazel/checked_linux_logic']
    proofs = [ROOT/'bazel-bin/library'/lib/(lib+'.theorem') for lib in libs]
    proofs.extend(stage/name/(name+'.theorem') for name,_ in sources)
    folder = stage/'checked'
    folder.mkdir()
    companion = []
    if projections is not None:
        module = folder/'Lib.antt'
        routes = json.loads((stage/'routes.json').read_text())
        module.write_text(standalone(projections, routes, bind_frames=bind_frames))
        companion = ['--antt', f'Lib.antt={module}']
    elif all(src is not None for _, src in sources):
        raise ValueError('missing scoped call projections')
    result = subprocess.run([compiler,'verdict','--threads','1','--crate-name',sources[-1][0],
                    '--output',folder/'app',*companion,*host,*proofs],
                    cwd=ROOT,stderr=subprocess.PIPE,text=True)
    if result.returncode or (companion and AUDIT not in result.stderr.splitlines()):
        raise ValueError(f'no audited linked call proof\n{result.stderr}')
    (folder/'audit.log').write_text(result.stderr)
    if (folder/'app.axioms').exists() or not (folder/'app').is_file():
        raise ValueError('no unconditional executable verdict')
    print('native verdict passed',flush=True)


def prove(stage,sources,libs,programs,suspend,infer_branches=False, support=None):
    compiler = os.environ.get('RATTLE','build/effects')
    logic = (ROOT/'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    headers, contracts = [], []
    projections = []

    def include(base):
        headers.extend(['--interface',base.with_suffix('.rti'),
                        '--codegen-interface',base.with_suffix('.rtc')])
        contracts.extend(['--contracts',base.with_suffix('.contracts')])

    for name in libs:
        include(Path('bazel-bin/library')/name/name)

    for index,(name,src) in enumerate(sources):
        base = stage/name/name
        common = ['--threads','1','--crate-name',name,'--library-crates',','.join(libs),*headers]
        if support is not None and support.ready and index == 0:
            if name != 'resumable' or src != ROOT/'effects/resumable/src/lib.rt':
                raise ValueError('unexpected support crate')
            # Only reuse the checked library. Extract the projection again,
            # audit all frames, and link the same theorem into each verdict.
            support._restore(base.parent)
            include(base)
            projection = stage/f'{name}.ir'
            resolution.extract(ROOT, common, src, projection, coroutines=suspend)
            projections.append(projection)
            print('resumable: reused checked dependency', flush=True)
            continue
        if infer_branches and index:
            # sources[0] is the resumable runtime, without a scoped program.
            import replay
            replay.elaborate(ROOT, compiler, common, src, programs[index-1], programs[:index-1])
        def modules(kind,flag='--antt'):
            folder = src.parent.parent/kind
            return [arg for p in sorted(folder.rglob('*.antt'))
                    for arg in (flag,f'{p.relative_to(folder)}={p}')]
        def run(step, suffix, *args):
            subprocess.run([compiler,step,*common,'--output',base.with_suffix(suffix),*args],
                           cwd=ROOT,check=True)
        proof = [*logic,*contracts,'--untracked']
        if (name,src) != sources[-1]:
            run('interface','.rti','--codegen-output',base.with_suffix('.rtc'),src)
            run('contracts','.contracts',*proof,*modules('specs'),src)
            proof += ['--contracts',base.with_suffix('.contracts')]
        else:
            proof += modules('specs','--spec')
        run('theorem','.theorem',*proof,*modules('proofs'),src)
        run('typing','.typing',*logic,*contracts,base.with_suffix('.theorem'))
        if (name,src) != sources[-1]:
            include(base)
        projection = stage/f'{name}.ir'
        resolution.extract(ROOT, common, src, projection, coroutines=suspend)
        projections.append(projection)
        print(f'{name}: theorem and typing passed', flush=True)

    (frames if suspend else resolution).audit(stage, programs, projections)
    return projections


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('crates',nargs='+',help='crate=source, dependencies first, application last')
    p.add_argument('-o','--output',type=Path,required=True)
    p.add_argument('--dep', action='append', nargs=3, default=[],
                   metavar=('CRATE', 'SOURCE', 'EXPORT'),
                   help='check a previously exported dependency against its source before use')
    p.add_argument('--policy',type=Path,help='require a native request verdict')
    p.add_argument('--core',action='store_true')
    p.add_argument('--suspend',action='store_true',help='lower typed single-shot requests via Rattle futures')
    p.add_argument('--native',action='store_true',help='require an unconditional executable verdict')
    p.add_argument('--emit-mir',action='store_true',help='retain the audited MIR projections in the output')
    p.add_argument('--infer-allowances',action='store_true',help='check inferred direct handler limits')
    p.add_argument('--infer-branches',action='store_true',
                   help='infer shared or sequential access for branches! { infer let ... } with --suspend')
    args = p.parse_args()
    try:
        check(args.output,args.crates,args.policy,args.core,args.suspend,args.native,args.infer_allowances,args.dep,
              args.infer_branches, emit_mir=args.emit_mir)
    except (KeyError,ValueError,OSError,subprocess.CalledProcessError) as error:
        p.exit(1,f'error: {error}\n')
