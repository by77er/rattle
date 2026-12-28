#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check smaller private interpretations without changing public callers or ceilings."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

import measure as m
import rewrites as r


# These independent callers are the ones checked at 55d488331.
CLIENTS = {
    "service": "2775c72cca44c532b41757a1c197ea19b707eb0e680410ca7071b34542aa4bf7",
    "async": "dc6ec251ae1ab12981096d93e067e1c18931e7df5721a50e547f5fab74ffd1a4",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact(package, additions):
    # Remove only forwarding functions which restate the exact same postconditions.
    # Count the lost forwarding boundary separately from attribute removal.
    if package == "service":
        first = additions.index("#[total]\nfn open_slot(")
        last = additions.index("#[total]\nfn admits(")
        return (additions[:first] + additions[last:]).replace(
            "handle { open_slot(used, limit) }", "handle { perform Admission.room(used, limit) }")
    if package == "core":
        first = additions.index("fn charge(poll:")
        last = additions.index("fn begin(poll:")
        return (additions[:first] + additions[last:]).replace(
            "handle { charge(poll) }", "handle { perform Quota.charge(poll) }")
    # The runtime and kit do not set #![total]. Keep all original marks, and
    # remove added #[partial] annotations on private code. In kit also test
    # whether the batch helper needs the caller's unconfined mark.
    if package == "kit":
        additions = additions.replace("#[unconfined]\nfn release_all", "fn release_all")
    return re.sub(r"^ *#\[partial\]\n", "", additions, flags=re.M)


def lower(root, package, source):
    name, _ = r.CHANGES[package]
    authored = root / name
    target = root / package / "src" / name
    authored.write_text(source)
    sp.run([sys.executable, "-B", "compiler/cli/scoped/lower.py", "--crate", m.CRATES[package],
            authored, "-o", target], cwd=m.RATTLE, check=True)
    return target.read_text()


def counts(authored, compiled, additions):
    return {
        "module_lines": len(authored.splitlines()),
        "private_lines": len(additions.splitlines()),
        "free_helpers": len(re.findall(r"^fn ", additions, re.M)),
        "total": additions.count("#[total]"),
        "partial": additions.count("#[partial]"),
        "unconfined": additions.count("#[unconfined]"),
        "ensures": additions.count("ensures {"),
        "generated_handler_parameters": compiled.count("rattle_scope_arg0:"),
        "requests": authored.count("perform "),
        "installations": authored.count("handle {"),
    }


def edit(root, package):
    name, _ = r.CHANGES[package]
    target = root / package / "src" / name
    lines = len(target.read_text().splitlines())
    r.rewrite(root, package)
    original = (root / name).read_text()
    extra = (m.HERE / "rewrites" / f"{package}.rt").read_text()
    if not original.endswith(extra):
        raise RuntimeError(f"rewrite no longer appends {package} handlers")
    prefix = original[:-len(extra)]
    candidate = compact(package, extra)
    if "#![total]" in (root / package / "src/lib.rt").read_text() and "#[partial]" in extra:
        raise RuntimeError("implicit partial default no longer holds")
    before = counts(original, target.read_text(), extra)
    compiled = lower(root, package, prefix + candidate)
    after = counts(prefix + candidate, compiled, candidate)
    if before["requests"] != after["requests"] or before["installations"] != after["installations"]:
        raise RuntimeError("a request or installation disappeared")
    return {"upstream_lines": lines, "forwarding": before, "compact": after,
            "checked_module_sha256": sha(target)}


def check_package(root, package, published):
    data = edit(root, package)
    data["seconds"] = m.verify(root, package)
    expected = published["identical_interfaces"][package]
    actual = {ext: sha(root / f"{m.CRATES[package]}.{ext}") for ext in ("rti", "rtc")}
    if actual != expected:
        raise RuntimeError(f"public interface changed in {package}")
    data["matching_interfaces"] = actual
    return data


def independent_laws(root):
    source = m.HERE / "clients/laws.rt"
    deps = m.STD + [root / "async_core", root / "rattle_service"]
    proof = [*m.LOGIC, *m.contracts(deps)]
    args = [*m.interfaces(deps), *proof, "--untracked",
            "--antt", "Lib.antt=tests/native_effects/frames/proofs/Lib.antt"]
    theorem = root / "laws.theorem"
    m.invoke("theorem", "laws", theorem, *args, source)
    m.invoke("typing", "laws", root / "laws.typing", *proof, theorem)
    for old, new, fn in [("Slots::new(limit)", "Slots::new(0)", "initialized"),
                         ("    admitted\n", "    false\n", "first_turn")]:
        changed = root / "wrong.rt"
        changed.write_text(source.read_text().replace(old, new))
        invocation = [m.COMPILER, "theorem", "--crate-name", "laws", *m.FLAGS,
                      "--output", root / f"{fn}.theorem", *args, changed]
        outcome = sp.run(invocation, text=True, cwd=m.RATTLE, capture_output=True)
        if not outcome.returncode or f"error: `{fn}` has goals" not in outcome.stderr:
            raise RuntimeError(f"unexpected result for {fn}: {outcome.stderr}")
    return {"checked_source_sha256": sha(source), "wrong_limit_rejected": True,
            "wrong_turn_rejected": True}


def omission(root, package, old, new):
    """Only negative controls use a focused trial. No theorem from it is reused."""
    crate = m.CRATES[package]
    item = r.CHANGES[package][0]
    source = root / package / "src" / item
    saved = source.read_text()
    if saved.count(old) != 1:
        raise ValueError(f"omission no longer applies to {item}")
    deps = m.STD + ([root / "async_core"] if package in ("runtime", "kit") else [])
    try:
        source.write_text(saved.replace(old, new))
        run = sp.run([m.COMPILER, "theorem", "--crate-name", crate, *m.FLAGS,
                      *m.interfaces(deps), *m.LOGIC, *m.contracts([*deps, root / crate]),
                      *m.files(root / package / "proofs", "--antt"), "--untracked", "--sliced",
                      "--trial", "--only", source.stem, "--output", root / f"{package}-trial.theorem",
                      source.parent / "lib.rt"], text=True, capture_output=True, cwd=m.RATTLE)
    finally:
        source.write_text(saved)
    return run


def ceilings(root):
    deps = m.STD + [root / "async_core", root / "rattle_service"]
    src = m.HERE / "clients/ceilings.fail.rt"
    command = [m.COMPILER, "theorem", "--crate-name", "laws", *m.FLAGS,
               "--output", root / "quiet.theorem", *m.interfaces(deps), *m.LOGIC,
               *m.contracts(deps), "--untracked", "--antt",
               "Lib.antt=tests/native_effects/frames/proofs/Lib.antt", src]
    out = sp.run(command, text=True, cwd=m.RATTLE, capture_output=True)
    markers = ["goal ask-allowed", "goal new-allowed"]
    if not out.returncode or not all(marker in out.stderr for marker in markers):
        raise RuntimeError(f"unexpected public ceiling result: {out.stderr}")
    return markers


def controls(root):
    rows = [
        ("service", "#[total]\nfn admits(", "fn admits(", "goal admits-ends"),
        ("core", "fn begin(poll: Budget) -> (Budget, bool)\n    ensures { Asked result.1 poll.left result.0.left }",
         "fn begin(poll: Budget) -> (Budget, bool)", "goal returns"),
    ]
    outcomes = {}
    for package, old, new, marker in rows:
        check = omission(root, package, old, new)
        if not check.returncode or marker not in check.stderr:
            raise RuntimeError(f"unexpected {package} omission result: {check.stderr}")
        outcomes[package] = marker
    return outcomes


def report(reference=m.HERE / "rewrites.json"):
    published = json.loads(reference.read_text())
    compiler = sha(m.COMPILER)
    for name, digest in CLIENTS.items():
        if sha(m.HERE / f"clients/{name}.rt") != digest:
            raise ValueError(f"the independent {name} caller has changed")
    if not published["complete"] or m.PINS != published["library_revisions"]:
        raise ValueError("need a matching checked library comparison")
    return {
        "complete": False,
        "library_revisions": m.PINS,
        "compiler_sha256": compiler,
        "reference_sha256": sha(reference),
        "library": {},
        "clients": {},
    }, published


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path, default=m.HERE / "rewrites.json",
                        help="completed rewrites.py report for the interface and binary comparison")
    args = parser.parse_args()
    result, published = report(args.reference)

    def save():
        args.output.write_text(json.dumps(result, indent=2) + "\n")

    save()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        m.snapshot(args.repos, root)
        for package in m.CRATES:
            print("Checking", package, flush=True)
            result["library"][package] = check_package(root, package, published)
            save()
        for case in ("service", "async"):
            print("Checking caller", case, flush=True)
            checked = r.caller(root, case)
            checked["native"] = r.executable(root, case)
            checked["source_sha256"] = CLIENTS[case]
            reference = published["rewritten"]["clients"][case]["native"]
            checked["matching_binary"] = checked["native"]["elf_sha256"] == reference["elf_sha256"]
            result["clients"][case] = checked
            save()
        result["laws"] = independent_laws(root)
        result["rejected_ownership"] = r.ownership(root)
        result["rejected_omissions"] = controls(root)
        result["rejected_empty_ceilings"] = ceilings(root)
        result["complete"] = True
        save()


if __name__ == "__main__":
    main()
