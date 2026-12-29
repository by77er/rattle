# Who resumes a local operation?

A caller with a suspended lookup needs to do one of two things. A reply
lets the caller continue with a value. A cancellation skips the rest of
the caller and releases the interrupted resources. The local backend can
express that choice with a tagged return value. The operation clause
never needs a pointer to the caller's continuation.

[OneShot.eval](OneShot.antt) gives this implementation a precise meaning.
An action accepts a request identity, its interrupted guards and the current
state. It returns either a reply of the type associated with the request
or an escape. The action type has no continuation parameter. Only the
caller invokes its next computation, and only on the reply branch.

Consider a cache backed by a parent handler. When the cache declines
to answer a key, it forwards the request. A cancellation in the cache
belongs to the nearest delimiter. A cancellation from the parent passes
through that delimiter. The implementation reserves one additional
tag for each enclosing scope. Leaving the scope consumes the matching
tag or removes one layer from an escape destined for an outer scope.
If an enclosing handler interrupts the clause itself, the interrupted
guards are already part of the cancellation path. Running them again
would double the cleanup.

## What the proofs establish

1. [ScopedFold.compile](ScopedFold.antt) transforms every C1 source
   computation into a return continuation and a handler dispatch function.
   It proves equality to folding the C1 reference program for any result
   carrier and any implementations of events, writes and cleanup.
2. [OneShot.correct](OneShot.antt) replaces this dispatch function with
   return-only actions. The proof works for arbitrary actions, success
   continuations and escape continuations. `OneShot.preserves` closes the
   program with an ambient handler and compares the answer, final state
   and complete ordered history, including every cleanup.
3. [OneShotRead.checked](OneShotRead.antt) applies that equality to the
   cross-crate reader grammar at any accepted depth. The [typed history
   check](TypedSites.md) independently reconstructs the returned values
   from typed bodies.

The first two results quantify over C1 source terms. The state and
guard types are parameters. The proof assumes total functions for
ambient answers and cleanup. It does not establish that every Rattle
program translates into one of these terms, or that a particular MIR
frame holds the resources represented by a guard.

## Reproduction

From `rattle/` with the development tools built, run

```sh
python3 -B tests/native_effects/continuations/source/world.py --kernels --mutations
```

[Kernel evidence](world-evidence.txt) includes the two translations and
reader specialization. The controls include repeating cleanup, inserting
a wake before resumption, restoring stale state, republishing a relay and
forgetting an enclosing cancellation.
