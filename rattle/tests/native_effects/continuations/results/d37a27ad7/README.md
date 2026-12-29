# Cost of guarding a completed handler

The [original controls](../../README.md) run one ordinary future and one
handled settlement for each workload. This follow-up also runs the earlier
and current **channel** executables in alternating order. Only the latter
pair estimates the change to the handler adapter.

## Results

Times are median nanoseconds per case. Ratios are medians of paired ratios,
which can differ from dividing the two time columns.

| Workload | Reference | Candidate | Candidate / reference | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| [Cancellation, future vs new channel](samples-4.json) | 29.88 | 52.49 | 1.705× | 1.597–1.809 |
| [Refunds, future vs new channel](samples-5.json) | 32.97 | 54.01 | 1.675× | 1.539–1.742 |
| [Cancellation, old vs new channel](terminal-4.json) | 49.69 | 52.69 | 1.012× | 0.985–1.094 |
| [Refunds, old vs new channel](terminal-5.json) | 51.28 | 54.23 | 1.063× | 1.034–1.133 |

The refund comparison shows a slowdown in this run. Its interval and the
cancellation interval both cross the 5% regression threshold, so neither
clears or conclusively fails that gate. No sample was below 50 ms.
The intervals assume independent pairs under stable conditions. This was
a shared Linux worker with a four-CPU quota. [Cgroup counters](noise.txt)
recorded throttling in 14 of 1,266 periods over the full run. They cover
all jobs and cannot attribute a delay to an individual sample.

## Inputs and checks

The new controls used a clean sparse checkout of `d37a27ad7` on main.
[Source and tool hashes](reference.json) match [C0](../a223f9ddd/reference.json)
for all eight inputs, the development compiler, core, checked proof
dependencies and library pins. The request extractor changed to support
typed frame checks. The generated timed application sources were identical
under both frontend revisions. Changes to the resumable runtime since
`a223f9ddd` were confined to the terminal state and its proofs.

The [build record](builds.json) includes instrumented and timed variants.
The instrumented clients check the ordered checkpoint decisions. Timed
clients check settlement outcomes. The timing harness runs the binaries
as separate processes on CPU 0. It alternates which executable starts
first and excludes one warmup pair per run. Each comparison has three
runs of ten pairs, each process executing 9,437,184 cases.

All eight builds passed application theorem, typing and linked native
checks. The ordinary binaries matched C0 byte for byte. All four channel
binaries changed but remained 102,208 bytes each. The application proof
answer names matched for all eight clients. The comparison used prebuilt
tools and did not rerun release verification.

## Layout

A separate [probe](layout.py) takes `size_of_val` immediately before
constructing and driving the handler. The probes used the same lowered
applications with each runtime on x86-64 and checked that the two
providers agreed. These builds used `--unproved` solely to observe
layout. The [measurements](layout.json) cover the inline value, excluding
the separately allocated channel local and unrelated driver stack space.

| Value in both stages | Before | After |
| --- | ---: | ---: |
| Pinned child | 152 B | 152 B |
| Scope including that child | 168 B | 176 B |

The new boolean adds eight bytes including alignment in this instantiation.
Neither workload instantiates a forwarding `Relay`.

## Reproduction

Follow the [C0 preparation steps](../../README.md#reproduction) at both
revisions. Keep the old and new control output directories as `old` and
`new`. Use a current extractor supporting `--coroutines` for the new
revision. Run `control.py measure` on the new directory. From the newer
pinned checkout's `rattle/` directory, with `evidence` pointing to this
directory in the checkout containing the measurements, run

```sh
dir=tests/native_effects/continuations
for stage in 4 5; do
    python3 -B "$dir/samples.py" "$old/$stage-channel" "$new/$stage-channel" \
        "$new/terminal-$stage.json" --gate regression --workload "terminal-$stage" \
        --cases 9437184
done
python3 -B "$evidence/layout.py"
python3 -B "$evidence/validate.py"
```

The validator uses the two checked-in build records to verify the exact
executable hashes in each timing file and recomputes both sets of statistics.
