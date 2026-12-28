# Bootstrapping

The Rattle compiler is written in Rattle, so something else has to compile it first. We use AnTT for this, which means that you can build the whole toolchain from source without a prebuilt Rattle binary. See [building from source](../README.md#building-from-source) for the commands.

## Stages

`bootstrap.sh` runs a fixed schedule, similar to rustc's.

| Stage | Built by | Result |
|---|---|---|
| 0 | Cargo | AnTT |
| 1 | AnTT | A slow compiler without the prover |
| 2 | Stage 1 | The full compiler |
| 3 | Stage 2 | A dev build, which is fast enough to run O3 |
| 4 | Stage 3 | An O3 build |
| 5 | Stage 4 | Another O3 build, which must match stage 4 byte for byte |

For stage 1, AnTT runs a small Rattle compiler that is itself written in AnTT. [The reference front end](../reference/README.md) lowers source to MIR, and a simple backend in `backend/` turns that MIR into an executable. This backend is verified against [the same theorem](../compiler/backend/refinement/README.md) as the main compiler, and AnTT checks its proof directly. That theorem assumes that the reference's MIR never faults, which we don't prove.

## Rechecking proofs

The `rattle` executable normally checks proofs itself, so a buggy compiler could accept a bad proof. For a program without `async`, assembly, or foreign code, you can instead [recheck its proofs](recheck/README.md) with AnTT alone and then compile it with the bootstrap backend.

## What is trusted

- AnTT and the Rust toolchain that builds it.
- The reference front end, which is not verified.
- The semantics of MIR and the model of x86 and Linux.
- The shell scripts that drive the build.

The final `rattle` executable is not verified, since it statically links AnTT (written in Rust) and `bootstrap.sh` builds it without checking proofs. [BACKEND.md](BACKEND.md) has the precise theorem, the full trusted base and the backend's design.

## Checking a composable effects release

Use a trusted, committed checkout. Run from `rattle/` with the normal
bootstrap prerequisites, Python 3, strace and taskset. Reserve enough
space to keep the checkout and its build outputs. The independent
two-kernel check alone requires about 41 GB of memory. The output path
must be new, outside the repository and free of whitespace.

```sh
out=/var/tmp/rattle-candidate
python3 -B bootstrap/release.py --check-inputs /workspace
bash bootstrap/check-composable.sh "$out" /workspace
python3 -B "$out/compiler/source/rattle/bootstrap/release.py" "$out"
```

Replace `/workspace` with a directory containing Git repositories named
`rattle-service` and `rattle-async`. The preflight verifies the pinned
commits and required subtrees. Local branch tips are irrelevant. The
wrapper repeats the preflight before starting an isolated bootstrap.
`JOBS` defaults to four.

The wrapper retains the detached worktree under `compiler/source`.
It compares stages 4 and 5, runs regression and compiler proof targets
with prechecked proofs disabled, then rechecks the verified compiler's
MIR with both AnTT kernels. The subsequent project checks use the
development compiler and matching inputs built in that same tree.
`project/start` records those inputs before the first suite. The library
comparisons consume the current run's admission and rewrite reports.

After validating these results, the wrapper writes `release.json` and
finally `checks-passed`. Preserve the worktree and its Bazel outputs in
place for the last command above. It revalidates the evidence against
the recorded revision and checks the original logs, listings, tools and
reports against the manifest. If the command fails, treat the directory
as individual results only. A project receipt alone cannot stand in for
the compiler and kernel checks.

This is an integrity check within a trusted workspace. An adversary
able to replace the entire directory could fabricate evidence. The
validator does not rerun the proofs. The independent kernel checks
cover the claim for `compiler/cli/verified`. They confer no theorem on
the development compiler or on the scoped source translation.
