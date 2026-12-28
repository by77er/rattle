# SPDX-License-Identifier: Apache-2.0
"""Measure executable artifacts separately from the verified source checks."""
import hashlib
import re
import statistics
import subprocess as sp
import time


# Spell out core where the dependency would otherwise be added by the Bazel rules.
STANDARD = [
    "core=library/core/src/lib.rt",
    "os=library/os/src/lib.rt,core",
    "access=library/access/src/lib.rt,core,os",
    "global=library/global/src/lib.rt,core",
    "alloc=library/alloc/src/lib.rt,core,global",
    "heap=library/heap/src/lib.rt,core,os,access",
    "std=library/std/src/lib.rt,core,os,access,global,alloc,heap",
]


def dependencies(root):
    return [
        *STANDARD,
        f"rattle_service={root}/service/src/lib.rt,core,std",
        f"async_core={root}/core/src/lib.rt,core,std",
        f"rattle_async={root}/runtime/src/lib.rt,core,std,async_core",
        f"async_kit={root}/kit/src/lib.rt,core,std,async_core",
    ]


def sample(root, rattle, compiler, flags):
    """Build only after both clients pass proof checks. Timings have no native verdict."""
    from allocator import probe
    common = dependencies(root)
    binaries = {}
    result = {}
    for name, file in (("explicit", "explicit.rt"), ("scoped", "generated.rt")):
        executable = root / name
        # Benchmark the codegen path in isolation. It cannot issue a proof verdict.
        begin = time.monotonic()
        sp.run([compiler, "build", "--unproved", "--baseline", "--crate-name", "bench",
                *flags, "--output", executable, *common,
                f"bench={root / file},core,rattle_service,async_core,rattle_async,async_kit,std"],
               cwd=rattle, check=True)
        result[name] = {
            "build_s": round(time.monotonic() - begin, 3),
            "elf_bytes": executable.stat().st_size,
            "elf_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
            "process_us": [],
        }
        # Observe OS allocation requests separately to keep tracing out of the timings.
        traced = sp.run(["strace", "-e", "trace=mmap,brk,munmap", executable],
                        check=True, text=True, stderr=sp.PIPE)
        result[name]["os_allocation_calls"] = [
            re.sub(r"0x[0-9a-f]+", "<address>", line)
            for line in traced.stderr.splitlines() if line.startswith(("mmap(", "brk(", "munmap("))
        ]
        binaries[name] = executable
        for _ in range(3):
            sp.run([executable], check=True)

    # Alternate which executable runs first. Both process 128 admissions per invocation.
    for pair in range(20):
        order = list(binaries)
        if pair % 2:
            order.reverse()
        for name in order:
            begin = time.monotonic_ns()
            sp.run([binaries[name]], check=True)
            result[name]["process_us"].append((time.monotonic_ns() - begin) // 1000)

    for data in result.values():
        data["median_process_us"] = statistics.median(data["process_us"])
        data["median_admissions_per_s"] = round(128_000_000 / data["median_process_us"])
    for name, file in (("explicit", "explicit.rt"), ("scoped", "generated.rt")):
        result[name]["allocator_calls"] = probe(root, root / file, compiler, flags, common, rattle)
    return result
