# Four acquisitions, one shared history

Two workers take the same mutex twice each. A successful attempt creates a linear permit and dispatches it to an echo callback after unlocking. The fourth attempt returns zero. No worker knows in advance whether it will get one or two permits.

The contract of [race](src/counters.rt) requires [Answer](specs/Counters.antt). The four returned values are bounded by three and pairwise distinct. Consequently they are exactly a permutation of 0, 1, 2 and 3. Within each worker the ranks strictly increase, where zero has rank four. These order constraints allow the six possible interleavings of two ordered pairs. They do not constrain the relative timing of callbacks after unlocking.

## Why the history is needed

The [generic queue](../credits/src/lib.rt) proves one debit per critical section, but the standard mutex hides its contents across acquisitions. Here the protected value uses an ordinal counter and two ghost histories, following the [branded counter](../../programs/counter/src/counters.rt). This is a separate implementation for the same three-credit policy.

* Initialization allocates two fresh ghost names. The proof uses a private instantiation of the brand to bind those names to the tally and both worker shares. The shares have no runtime data. Both are linear and each travels with one worker.
* [History](specs/Counters.antt) says that the number of recorded events equals the physical count. Each worker records at most two positive ordinals in increasing order, and neither history can contain a nonzero ordinal from the other. Zero marks an unused history slot. Ordinal four records a refusal.
* The tally owns half of each ghost variable. A worker owns the other half of its own variable. [The separation proof](proofs/Sums.antt) uses agreement of those halves, updates the complete variable and reestablishes the invariant. [The MIR proof](proofs/Counters.antt) ties the update to the physical increment and the exact value read by that worker.
* [After joining](src/lib.rt), consuming the tally and both shares exposes the history relation for the returned values. The compiler proves that four attempts occurred. There is no runtime sorting, filtering, retry or repair of the results.

These claims apply on normal return. The plain mutex supplies no progress theorem. The contract covers this process and these two workers. It gives no recovery guarantee after a process exit. No new axioms, unchecked ownership rules or changes to std are required.

## Reproduce

Run from rattle/ with the [matching native compiler and standard library](../../../compiler/cli/requests/README.md#enforce-the-reviewed-tap-policy) built first.

~~~sh
bash tests/native_effects/history/variants.sh
bash tests/native_effects/history/native.sh
~~~

The first script checks sliced theorem and typing and then changes one thing per run. It duplicates a worker result, reverses the order of attempts, grants a fourth credit, dispatches twice and changes the physical increment. Each failure must reach the expected proof or ownership check.

The second script includes a [client](src/main.rt) whose exit status is the sum of all four answers. Its postcondition fixes that value at six. It checks the unsliced application and the native verdict, refuses conditional output, and runs the binary twenty times. Executions are smoke tests. The theorem covers possible schedules on returning paths.

## Recorded run

On x86_64-linux the development compiler with SHA-256 `7dc6c5ac38c66ef2ab1375c87dc6c7b1833734944ae881728f1d9ea022078783` passed the sliced theorem and typing checks and rejected all five mutations. The unsliced theorem, native verdict without an axiom sidecar, and twenty executions with exit status six also passed.
