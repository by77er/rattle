# Nested direct handlers

Run `bash tests/native_effects/nesting/check.sh --native` from `rattle/`
with the development compiler, core contracts, MIR extractor and checked
Linux logic available. Both modes check the theorem, typing, static
request sites and mutations. The native mode also obtains an
unconditional verdict and runs the executable.

## Which order matters?

A store exchanges a byte and returns its previous value. An audit journal
records that previous value. Each operation has a contract over a ghost
projection of the handler's state. A `Slot` projects its `byte` and a
`Journal` projects its `entry`. Neither implementation needs primitive
effects.

`ordered` installs these handlers in either order. For every initial slot,
initial journal and replacement byte, the result and both final states
are specified independently of the order flag. The operation sequence
stays fixed. Recording before exchanging would require a different
argument about where the old value came from.

## Leaving the inner scope

`exits` first writes 17 through the outer store. Then it shadows that
store, installs a journal, saves 22 in the inner store and records the
inner store's old byte. The postconditions distinguish all three paths.

| Path | Result | Final outer byte | Final inner byte | Final journal |
| --- | --- | ---: | ---: | --- |
| Fall through | 17 | 99 | 23 | Old inner byte |
| Break out of both inner handlers | 17 | 99 | 22 | Old inner byte |
| Return through all three handlers | Old inner byte | 17 | 22 | Old inner byte |

The break skips the final inner write. The next request again addresses
the outer store, returning its saved 17 and replacing it with 99.
Writes through the inner handler persist. The early return skips the
outer exchange as well. The caller reads all three objects after the
function returns. This example checks lexical exits from direct handlers.
It makes no claim about unwinding a suspended continuation.

## Returning a loan

`borrowed` returns a reference from the inner store after the enclosing
journal has recorded its value. The caller can change the journal while
that reference is live. It can change the slot after its last use.
The escape mutation constructs a temporary slot from the caller's byte.
That value still satisfies the operation's law, but the new storage does
not live long enough for the returned reference.

The suite checks eleven static request sites against the MIR projection.
The executable uses optimizer barriers on its inputs. Nine edits check
the reversed branch, both mutable operation laws, the early result, an
extra inner write, an incorrectly reinstalled inner handler, overlapping
mutable loans, escape of the temporary and a write through a live loan.
Each must fail for its expected reason before the driver publishes a
bundle.
