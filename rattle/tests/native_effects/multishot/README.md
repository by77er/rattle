# Choosing how to run a suffix twice

Run `bash tests/native_effects/multishot/check.sh --native` from `rattle/`.
The test uses the development compiler, prebuilt core and effects
artifacts, checked logic and the MIR extractor. It proves the resumable
library and the test application in a temporary directory. The native
mode additionally requires an unconditional Linux verdict and runs the
executable.

## One request and two calls

A choice supplies two replies. The computation before the choice runs
once. A synchronous closure represents the remaining work. For example,
this suffix records a reply in an implicitly supplied handler.

```rattle
handle {
    branches! {
        infer let reply: u8 = (40u8, 2u8);
        perform History.push(reply)
    }
} with { History => &mut *log }
```

The first call observes the initial log entry and leaves 40. The second
observes 40 and leaves 2. The final log keeps that change. The contract
on `logged` proves this relation for every initial entry.

## Enabling inference

From `rattle/`, choose a fresh output directory and run the scoped driver.

```sh
python3 -B compiler/cli/scoped/check.py --core --suspend --infer-branches \
    app=tests/native_effects/multishot/main.rt -o /tmp/checked-choice
cat /tmp/checked-choice/app/branches.json
```

Add `--native` for an unconditional executable verdict. In the application,
import `use resumable::branches;` or use the qualified macro path. The
driver recognizes `branches! { infer let ... }` in flat crates without
local macros. Keep inferred sites outside arguments of other macros.
Explicit `shared` and `sequential` markers remain available.

The driver's `replay.py` replaces `infer` with `shared` or `sequential`
before the ordinary macro expands. It first asks Rattle to type-check
every inferred site as two sequential calls. This rejects a continuation
that moves a captured
ticket. It then tries shared access at each site in turn. Only Rattle's
specific diagnostic that a closure mutates its captures permits keeping
sequential access. Other failures stop inference.

Each trial lowers the enclosing program before checking MIR. This
includes captures of other closures, handler references introduced by
lowering and the loans of ordinary locals. The final program must pass
the theorem, typing and suspension route checks. Selecting an invocation
mode supplies no proof of a continuation's preconditions.

Each crate with inferred sites receives `branches.json` with source
offsets, lines and selected modes. Its `effects.json` remains tied to the
authored source. A later `--dep` check rejects a changed marker even when
the replacement would produce identical lowered code. The compiler
publishes the selected source and report only after checking the entire
bundle.

## What the checks establish

| Site | Mode | Observation |
| --- | --- | --- |
| `pure` | Shared | Each call produces a fresh linear receipt. Both are consumed. The result is proved from the shared byte and each reply. |
| `sequence` | Sequential | A captured inner closure holds mutable state. The second call requires the first write and completion of the first cleanup. |
| `logged` | Sequential | The only mutation comes from the captured handler. Both calls use that same handler. |
| `interior` | Shared | A `Cell` is writable through shared access. Execution returns (9, 40), showing that the second branch sees the first write. |
| `suspended` | Sequential | A request crosses a helper call. Success issues one request and runs two branches. Cancellation issues the same request and runs neither branch. |

The `Release` destructor increments a counter up to 255. Starting at zero,
`sequence` proves two completed releases. A dropped cleanup or a false
second-call assumption fails verification. A separate lexical `handle!`
control checks the same observed transitions. The
suspending example checks its issued, state and cleanup values by
execution. It uses one pinned future and starts the repeated work only
after that future receives the pair of alternatives.

## Limits

The supported schedule has two ordered calls. The scoped driver rejects
`independent let`. The `Cell` example explains why an `Fn` bound alone
cannot justify isolated state or parallel evaluation. A second suspension
inside the captured suffix is rejected. No caller stack or pending future
is cloned. General replay of suspended frames, a dynamic number of
resumptions and independent branch scheduling are outside this test.

The mutation suite also checks an attempted overlapping mutable capture,
loss of a linear receipt, escaping a captured mutable loan, forced shared
access to three mutable suffixes, an incorrect snapshot assumption and
an understated cleanup count.
