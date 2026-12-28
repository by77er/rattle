#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pin two warmed admission clients to the same logical CPU and alternate runs."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess as sp
import tempfile

import measure as m
import perf


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def instrument(source):
    text = source.read_text()
    prefix, original = text.split("#[unconfined]\nfn main() -> u8 {")
    initialization = "requests: Slots::new(1) };"
    body = original.split(initialization)[1].split("if server.connections.free()")[0].strip()
    branch, = [line for line in body.splitlines() if "if !serve(" in line]
    timed = body.replace(branch, """            let i = block * 128 + tick as usize;
            let before = Instant::now();
""" + branch + """
            calls[i] = before.elapsed().as_nanos() as u64;""")
    template = m.HERE.joinpath("steady.rt").read_text()
    return prefix + template.replace("// WARM", body).replace("// BULK", body).replace("// SINGLE", timed)


def build(root, variant, report):
    source = m.write_client(root, variant)
    checked = report["consumer"][variant]["counts"]
    if digest(source) != checked["checked_source_sha256"]:
        raise RuntimeError(f"source mismatch for {variant}")
    harness = root / f"{variant}_steady.rt"
    harness.write_text(instrument(source))
    binary = root / f"{variant}_steady"
    sp.run([m.COMPILER, "build", "--unproved", "--baseline", "--crate-name", "bench",
            *m.FLAGS, "--output", binary, *perf.dependencies(root),
            f"bench={harness},core,rattle_service,async_core,rattle_async,async_kit,std"],
           cwd=m.RATTLE, check=True)
    return binary


def run(binary, cpu):
    lines = sp.check_output(["taskset", "-c", str(cpu), binary], timeout=30, text=True)
    bulk, calls, timer = map(json.loads, lines.splitlines())
    if bulk <= 0 or len(calls) != 512 or len(timer) != 512 or min(calls + timer) <= 0:
        raise RuntimeError("incomplete or invalid timing samples")
    return bulk, calls, timer


def percentile(values, p):
    return sorted(values)[math.ceil(len(values) * p / 100) - 1]


def cohort(binary, cpu):
    bulk, calls, timer = run(binary, cpu)
    return {"bulk_ns": bulk, "admissions_per_s": round(128 * 1024 * 1e9 / bulk),
            "call_p50_ns": percentile(calls, 50), "call_p95_ns": percentile(calls, 95),
            "call_p99_ns": percentile(calls, 99), "timer_p50_ns": percentile(timer, 50)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", type=Path, help="parent of rattle-service and rattle-async")
    parser.add_argument("--cpu", type=int, default=max(os.sched_getaffinity(0)))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, default=m.HERE / "baseline.json",
                        help="completed measure.py report from this compiler")
    args = parser.parse_args()
    if args.cpu not in os.sched_getaffinity(0):
        parser.error("CPU outside this process's affinity mask")
    baseline = args.baseline
    report = json.loads(baseline.read_text())
    compiler = digest(m.COMPILER)
    if not report["complete"] or report["library_revisions"] != m.PINS or report["compiler_sha256"] != compiler:
        raise RuntimeError("recheck the baseline for this compiler and these library revisions first")
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    data = {"compiler_sha256": compiler, "baseline_sha256": digest(baseline), "library_revisions": m.PINS,
            "model": cpu, "cpu": args.cpu, "warmup": 8192, "bulk_count": 131072,
            "latency_count": 512, "starting_variant": "explicit", "alternate": True, "results": {}}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        m.snapshot(args.repos, root)
        binaries = {}
        for name in ("explicit", "scoped"):
            binary = build(root, name, report)
            binaries[name] = binary
            data["results"][name] = {"instrumented_sha256": digest(binary.with_suffix(".rt")),
                                     "samples": []}
        for i in range(20):
            for name in list(binaries)[::(-1 if i % 2 else 1)]:
                data["results"][name]["samples"].append(cohort(binaries[name], args.cpu))
    for group in data["results"].values():
        rows = group["samples"]
        group["median"] = {key: statistics.median(r[key] for r in rows) for key in rows[0]}
    if digest(m.COMPILER) != compiler:
        raise RuntimeError("compiler changed during measurement")
    args.output.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
