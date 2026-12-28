# Which values survive a request?

In [the nested effect example](../resumable/nested.rt), `combine` borrows a
slot, asks for one byte, checks a gate and asks for another byte. It must
wait for the final answer before changing the slot. If the gate cancels,
the caller gets its original value back.

[The ordinary implementation](ordinary.rt) spells out the same program with
`async`, `await`, two local channels and two handlers. The verifier checks
the generated application and its runtime against core alone. The executable
checks both the successful sum of 42 and cancellation with the slot still 7.
The test needs no allocator, boxed future or external scheduler. Both channels
and the active futures have bounded inline storage.

## Reading the frame

The constructor starts at tag 0 with the slot and two ports. Each pending
poll writes a tag before returning. On the next poll, MIR's `Entry::Resume`
dispatches to the corresponding label. The active child is already there.
The entry skips the code that constructed the child and polls it again.

| Tag | Waiting for | Saved on pending and reloaded on resume | Already in place |
| --- | --- | --- | --- |
| 1 | First byte | slot, gate, sequence | byte request |
| 2 | Gate decision | slot, sequence | first byte, boolean request |
| 3 | Second byte | slot, admitted | first byte, byte request |

The first byte has an address in the frame even before its initial assignment.
Its value becomes live when the first request finishes. At tag 3 the gate
port is gone. The boolean answer survives and decides whether to add the
bytes. The last byte goes through the original loan. A ready return stores
tag 4, which has no resume label. Cancellation dispatches by the same tag
and drops the pending child. Neither a fresh nor a completed frame has an
active child to dispose of.

[The comparator](src/main.rt) runs the compiler on both programs under
the same crate name and with identical dependencies. It checks item identity
and compares complete packed functions and declarations using MIR's
`is_same`. This includes the forwarding constructor, nested scopes, closure
environments and drop bodies. Changing which byte is committed or which
payload goes to the second request type checks but changes the poll body.
Swapping ports or supplying a byte to the boolean site fails type checking.

[The state check](states.py) inspects the matched poll and drop bodies. It
follows frame addresses, local variables, request type arguments and
resolved calls to poll, finish and drop. Its negative controls damage the
printed projection to check sensitivity to changed labels, tags, fields and
cleanup targets. These changes never enter the compiler or native verdict.

The correspondence check covers this particular program. The source roles
and live sets in the table are expectations written for this fixture. The
comparison uses a separate compiler run from the native verdict. Neither
the test tool nor the surface elaborator has a general refinement proof.
A change in MIR formatting or layout can require updating the state check.

## Run

From `rattle/`, build the compiler tools before the development library
inputs. With `build/effects` and matching logic as in the native suite, run

```sh
bazel build --output_groups=default //compiler/cli/requests //tests/native_effects/correspondence
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/bench:inputs
bash tests/native_effects/correspondence/check.sh
```

Set `CORRESPONDENCE_TOOL` to use a separately built comparator. To inspect
an existing checked build of `app=tests/native_effects/resumable/nested.rt`,
pass the comparator and build directory to `compare.py`.
