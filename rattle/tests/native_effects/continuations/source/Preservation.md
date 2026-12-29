# From a read program to machine paths

[Preservation.antt](Preservation.antt) takes a checked pair of source
and emitted units, a linked program, its main invocation and a function
that identifies handler calls by lexical depth. It interprets the source
to obtain the expected exit status, ordered requests, replies and cost.

A caller of `establish` supplies three proofs.

1. For each sequence of allocator choices, give a complete event list
   with a [machine certificate](../local/Forced.antt) for those choices.
   The [observation](ReadProtocol.antt) of that list must equal the
   source trace. A list of expected replies alone cannot satisfy this
   premise. The certificate must account for the actual machine steps.
2. Exhibit a legal execution reaching the source exit status. This
   prevents a program that always exhausts resources from passing on
   the strength of a conditional return claim.
3. Bound the number of active steps uniformly across runs. Scheduler
   pauses are excluded. A separate bound per allocation would not
   establish this requirement.

For each actual execution the proof takes the allocator choices from
that execution. The events already seen must be a prefix of the source
trace. The same remaining suffix accounts for unspent requests under
any choice of fees by depth. The machine may run out of stack or table
space. On normal return it must have the full trace, exact cost and
expected exit status. At the last return node the stack blocks are
dead and there is no thread-local cleanup left to run. The proof also
excludes platform events on halted paths.

`all_starts` transports these results to every legal start when the
client proves uniqueness. This restriction matters for programs with
static data that can have several legal placements.

## Scope

The grammar here has synchronous cross-crate reads. A client must
connect its source to the linked code, identify the adapters and prove
the three premises above. The generic theorem alone cannot show that
an arbitrary frontend emitted the right program or chose the right
adapters. The memory observations and the parser's internal return
value are additional client checks. A suspended computation needs a
separate account of cancellation, retained loans and wakeups.

The compiler and the source reader remain responsible for supplying
the actual quoted inputs. Independent kernels check the statements
over those inputs. Run the focused checks from `rattle/` with the
kernel checker configured as in the [source checks](README.md).

```sh
python3 -B tests/native_effects/continuations/source/world.py --kernels --mutations
```
