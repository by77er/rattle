#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a native Rattle application and enforce a reviewed request policy."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from certify import generate_tree, join_crates, natural, unique
from tap import AUDIT, HERE, LIBRARIES, digest, linux_logic

COMPILER = Path("build/effects")
EXTRACTOR = Path("bazel-bin/compiler/cli/requests/requests")
NAME = r"[a-zA-Z_][a-zA-Z_0-9]*"


def distinct(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate policy field {key}")
        result[key] = value
    return result


def parse(text):
    spec = json.loads(text, object_pairs_hook=distinct)
    if not isinstance(spec, dict) or set(spec) != {"root", "scope", "limits"}:
        raise ValueError("expected root, scope and limits")
    if spec["scope"] not in ("initial", "all"):
        raise ValueError("scope must be initial or all")
    if not isinstance(spec["root"], str) or not re.fullmatch(NAME + "::main", spec["root"]):
        raise ValueError("expected an executable crate::main")
    limits = spec["limits"]
    if not isinstance(limits, dict) or not limits:
        raise ValueError("expected at least one operation bound")
    for operation, cap in limits.items():
        if not re.fullmatch(NAME + "(?:::" + NAME + "){2,}", operation):
            raise ValueError(f"invalid trait operation {operation}")
        natural(cap)
    return spec


def resolve(rows, spec):
    root = unique([r for r in rows if r[0] == "fn" and r[2] == spec["root"]], spec["root"])
    entry = natural(int(root[1]))
    local = {int(i) for r in rows if r[0] == "local_impl" for i in r[3:]}
    operations = {}
    for name in spec["limits"]:
        _, _, trait, slot = unique([r for r in rows if r[:2] == ["op", name]], name)
        if any(r[0] == "op" and r[2:] == [trait, slot] and r[1] != name for r in rows):
            raise ValueError(f"ambiguous trait slot for {name}")
        ids = sorted({int(r[1]) for r in rows if r[0] == "impl" and r[2] == name
                      and int(r[1]) in local})
        for key in ids:
            if any(r[0] == "impl" and int(r[1]) == key and r[2] != name for r in rows):
                raise ValueError(f"conflicting implementation metadata for {key}")
        operations[name] = dict(trait=natural(int(trait)), slot=natural(int(slot)), endpoints=ids)
    return entry, operations


def obligations(spec, entry, operations):
    """Specialize the final types from the policy and resolution, independently of proof search."""
    guards = [f"pub policy_root : executable_entry ≡ {entry}\npolicy_root = refl"]
    for i, (name, cap) in enumerate(spec["limits"].items()):
        op = operations[name]
        tag = f"rule{i}"
        meter = tag + "_rates_global" if spec["scope"] == "all" else f"({tag}_rates (λ _. 0))"
        guards.append(f"""abbrev pub meter{i} : Rates
meter{i} = {meter}

pub selector{i} : meter{i}.slot ≡ slot_price {op['trait']} {op['slot']}
selector{i} = refl""")
        for j, key in enumerate(op["endpoints"]):
            guards.append(f"pub charge{i}_{j} : meter{i}.direct {key} ≡ 1\ncharge{i}_{j} = refl")
        if spec["scope"] == "all":
            guards.append(f"""pub survey{i} : (p : Program) → EntrySurvey meter{i} {cap} (specialized p)
survey{i} = {tag}_check

pub linux{i} : ConcurrentNative meter{i} {cap}
linux{i} = {tag}_all_threads""")
        else:
            guards.append(f"""pub prefix{i} : (more : List Static) →
    MachineBound meter{i} {tag}_bodies (with_statics more executable_program) executable_entry {cap}
prefix{i} = {tag}_verdict executable_program.declarations.limits executable_program.foreign

pub witness{i} : SeenBound meter{i} {tag}_bodies executable_program executable_entry {cap}
witness{i} = {tag}_seen executable_program.declarations.limits executable_program.foreign

pub linux{i} : NativeBound meter{i} {tag}_bodies executable_program executable_entry {cap}
linux{i} = {tag}_native""")
    return "\n\n" + "\n\n".join(guards) + "\n"


def modules(src, folder, flag):
    if src.parent.name != "src":
        return []
    root = src.parent.parent / folder
    return [word for path in sorted(root.rglob("*.antt"))
            for word in (flag, f"{path.relative_to(root)}={path}")]


def build(work, sources, libraries, *, bind_frames=False):
    interfaces, contracts, theorems, projections = [], [], [], []

    def add(base):
        interfaces.extend(["--interface", base.with_suffix(".rti"),
                           "--codegen-interface", base.with_suffix(".rtc")])
        contracts.extend(["--contracts", base.with_suffix(".contracts")])
        theorems.append(base.with_suffix(".theorem"))

    for n in libraries:
        add(Path(f"bazel-bin/library/{n}/{n}"))
    logic = (HERE / "tests/logic.args").read_text().splitlines()
    for index, (name, path) in enumerate(sources):
        base = work / name
        common = ["--crate-name", name, "--threads", "2", "--library-crates",
                  ",".join(libraries), *interfaces]
        src = path.resolve(strict=True)
        ir = base.with_suffix(".ir")
        options = ["--coroutines", base.with_suffix(".frames")] if bind_frames else []
        subprocess.run([EXTRACTOR, *options, "mir", *common, "--output", ir, src], check=True)
        projections.append([row.split("\t") for row in ir.read_text().splitlines()])
        proof = [*common, "--untracked", *logic, *contracts]
        if index == len(sources) - 1:
            proof.extend(modules(src, "specs", "--spec"))
        else:
            subprocess.run([COMPILER, "interface", *common, "--output", base.with_suffix(".rti"),
                            "--codegen-output", base.with_suffix(".rtc"), src], check=True)
            own = base.with_suffix(".contracts")
            subprocess.run([COMPILER, "contracts", *proof, *modules(src, "specs", "--antt"),
                            "--output", own, src], check=True)
            proof.extend(["--contracts", own])
        subprocess.run([COMPILER, "theorem", *proof, *modules(src, "proofs", "--antt"),
                        "--output", base.with_suffix(".theorem"),
                        src], check=True)
        add(base)
    return join_crates(projections), theorems


def enforce(output, policy, source, dependencies, core, emit_mir=False, routes=None, bind_frames=False):
    if output.exists() or output.is_symlink():
        raise ValueError("choose an unused output directory")
    spec = parse(policy.read_text())
    libraries = ["core"] if core else LIBRARIES
    crate = spec["root"].split("::")[0]
    sources = []
    for item in dependencies:
        name, sep, path = item.partition("=")
        if not sep or not path:
            raise ValueError("expected --dep name=path")
        sources.append((name, Path(path)))
    sources.append((crate, source))
    names = set(libraries)
    for name, _ in sources:
        if not re.fullmatch(NAME, name) or name in names:
            raise ValueError(f"invalid or repeated crate {name}")
        names.add(name)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp).resolve()
        if bind_frames and not emit_mir:
            raise ValueError("frame binding requires MIR evidence")
        rows, theorems = build(work, sources, libraries, bind_frames=bind_frames)
        entry, ops = resolve(rows, spec)
        rules = {f"rule{i}": dict(root=spec["root"], operation=name, maximum=cap)
                 for i, (name, cap) in enumerate(spec["limits"].items())}
        guard = obligations(spec, entry, ops)
        proof = generate_tree(rows, rules, verdict=True, all_threads=spec["scope"] == "all")
        bundle = work / "published"
        bundle.mkdir()
        module = bundle / "Lib.antt"
        if emit_mir:
            from calls import checks
            import frame_binding
            typed = frame_binding.load([work / f'{n}.ir' for n, _ in sources]) if bind_frames else None
            proof += "\n" + checks(rows, json.loads(routes.read_text()) if routes else (), typed=typed)
        elif routes:
            raise ValueError("scope routes require MIR evidence")
        module.write_text(proof + guard)
        binary = bundle / "app"
        result = subprocess.run(["bash", HERE / "verdict.sh", binary, module, "--threads", "2",
                                 "--crate-name", crate, *linux_logic(), *theorems],
                                stderr=subprocess.PIPE)
        log = result.stderr.decode(errors="replace")
        if result.returncode or AUDIT not in log.splitlines() or binary.with_suffix(".axioms").exists():
            raise ValueError(f"no unconditional audited verdict\n{log}")
        (bundle / "audit.log").write_text(log)
        receipt = dict(policy=spec, entry=entry, operations=ops,
                       sha256={p.name: digest(p) for p in [binary, module, COMPILER, EXTRACTOR]})
        (bundle / "policy.json").write_text(json.dumps(receipt, indent=2) + "\n")
        if emit_mir:
            projections = bundle / 'projections'
            projections.mkdir()
            for name, _ in sources:
                if bind_frames:
                    (work / f'{name}.frames').rename(projections / f'{name}.frames')
                (work / f'{name}.ir').rename(projections / f'{name}.ir')
        bundle.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("policy", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dep", action="append", default=[], help="crate=path in dependency order")
    parser.add_argument("--core", action="store_true", help="link core only")
    parser.add_argument("--routes", type=Path, help="check direct receiver projections")
    parser.add_argument("--bind-frames", action="store_true", help="compare typed coroutine layouts with linked polls")
    parser.add_argument("--emit-mir", action="store_true", help="include the raw request projections used by the policy")
    args = parser.parse_args()
    try:
        enforce(args.output, args.policy, args.source, args.dep, args.core, args.emit_mir, args.routes, args.bind_frames)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
