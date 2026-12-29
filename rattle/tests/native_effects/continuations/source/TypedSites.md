# Which typed operation belongs to this handler?

Two nested arms can have the same argument type, answer type and literal.
Even the same bytes can occur at both declarations. The check has to
distinguish their owners after lowering.

Run `python3 -B reader_sites.py --kernels --mutations` in this directory
with the typed quotation tool and compiler configured as for
[the receiver check](README.md#following-the-typed-receiver).
To check a single supported pair, use
`python3 -B reader_sites.py --provider ../../resumable/input.rt --client shadow.rt`.

[TypedSites](TypedSites.antt) takes the [source witness](StackSource.antt)
as an index. That witness reconstructs the entire source and both emitted
files, the lexical action at each call and the byte ranges of those calls.
It supplies the syntax and the two inventories. The typed quotation supplies
every function in both files.

The checker keeps the existing [receiver proof](Receivers.antt) and checks
three additional properties.

* The provider and parser declare and borrow the expected action. A charged
  reader writes the counter at the increment before the request.
* Each installation, shared adapter, mutable shim and caller has the expected
  byte ranges. For each scope the checker works back from the final parser
  call and the emitted body's length. This works when the earlier child
  contains more handlers and when the contracts include multibyte text.
  It compares every borrow, write and call in the relevant bodies in
  statement order, including nested control flow.
* Each arm constructs the exact `Some(u8)` literal and returns that local.
  The nominal method path and both closure parameter ranges must match
  the owner of the arm.

[TypedHistory](TypedHistory.antt) also recovers the nested replies
from the typed client alone. It follows the local writes that install the
arm and wrapper, resolves their methods using the destination types, and
reads the returned constructor. The wrapper must invoke its child before
calling the parser. Source ranges, names, nesting depth and reply values
are absent from the inputs to this projection.

The certificate checks both the site proof and equality of this decoded
tree with the syntax of the original program. The `agrees` lemma relates
the predicted reply sequence, request count, result and exit status to
the continuation semantics for any certified pair. This is a static
prediction for a successful read at each scope.

The `dispatched` theorem compares that prediction to the
[one-shot action](OneShotRead.antt) which returns a tagged result to
its caller. It uses the general preservation proof for this action and
the same certificate as the source comparison. The negative control
changes a hidden reply and retains the outer result. Both history
comparisons must fail.

The [independent replay](typed-sites.txt) covers uncharged depths 1, 2,
3 and 6, plus the charged depth 1. The six layers include replies of
different widths and three copies of `Some(41)`. Both kernels checked
7,274 items. All 20 selected statements reported no axiom dependencies.
Twelve controls retain the original receiver proof and fail the stronger
one. They include a changed reply, moving the charge site by one byte
and moving one identical arm's locations onto another arm.

The recursive check handles the closed reader grammar, with a single
scope in the charged variant. These are static checks over a typed
quotation. They do not establish execution order, prove the frontend
parser correct or prove preservation for arbitrary Rattle programs.

## Checking the linked program

[The linked driver](site_link.py) starts from the original files. It
checks the grammar before building either crate, generates fresh contracts
and native theorems, then quotes the typed bodies from the emitted files.
The linked verdict checks that each function is present, that its lowering
matches the corresponding linked definition and that the site and history
proofs use the same typed bodies. Static initializers have separate claims.

Run from `rattle/` with the compiler and typed quotation tool configured.

```sh
dir=tests/native_effects/continuations/source
python3 -B "$dir/site_link.py" --mutations
python3 -B "$dir/site_link.py" --provider tests/native_effects/resumable/input.rt \
    --client "$dir/shadow.rt"
```

### What happens at a parser call?

For an uncharged reader, [NativeRead](NativeRead.antt) requires an
execution proof for every scope. The proof generator proposes method
identifiers. The checker starts at the typed writes in the client and
follows each wrapper into its body. It checks the arm, action and wrapper
types at those writes, resolves the parser's actual type arguments, and
looks up the reader's `FnMut` method in the linked program. The number of
scopes comes from the source tree. There is no table of accepted depths.

The linked wrapper must load field zero of its own receiver, reborrow
that value and pass the resulting local as the parser's sole argument.
[The wrapper proof](Wrapper.antt) starts at that load in the linked MIR
with arbitrary values in the other locals. Given the bytes produced by
storing a valid action pointer, it decodes that pointer, executes the
reborrow and reaches the actual parser call with that same pointer.
The `complete_read` claim joins these proofs to the parser executions.
It also requires every typed function in both crates to lower to a
present definition in that same linked program.

For example, two adjacent scopes in the default fixture both answer 41.
At each call the parser reborrows the action pointer and the reader
passes it together with the operation tag and payload to the selected
adapter. The shared method loads the captured arm pointer, the arm
returns `Some(41)`, and the parser returns `Ok(42)`. The proof checks
the linked thread steps through all of those calls and returns. The two
calls have different method identities even though they return the same
value.

The linked control-flow check expands calls from `main` to the selected
adapters and requires all returning paths to visit them in reverse
installation order. The certificate concatenates the parser subtraces in
that order. Two independent decoders check their result, publication and
reply history, and the handler depth of each event against the source.

## From client entry to retirement

The [frame check](ReadFrames.antt) starts at the linked `main` entry.
For each installed scope the client or an enclosing wrapper allocates
an arm, an action and a wrapper. It stores the arm pointer in the action
and the action pointer in the wrapper. The child runs before its parent
asks the parser to read. The enclosing call frees the three blocks in
reverse order after the wrapper returns. A discarded result still needs
a complete trace through its own parser and method calls.

For every legal placement of those blocks, the `guaranteed_read` claim
requires all of the following for the same executable and typed bodies.

* The complete linked thread starts at `main` and returns the predicted
  exit code. Both decoders now inspect this full trace.
* Each allocation succeeds at the chosen address, each load sees the
  expected bytes and provenance, and every free succeeds under
  `World.perform_plain`. The proof checks the complete memory history.
* For `n` scopes the final world has `3n` dead blocks, `11n` recorded
  accesses, no sleeping threads and no platform events. Each scope
  accounts for three allocations, three stores, two loads and three frees.

The proposed placements must satisfy the target address, alignment,
size and non-overlap checks at each allocation. The driver also checks
a concrete placement, so impossible preconditions cannot establish the
claim.

### Interruptions and allocator choices

A successful execution alone would leave open what happens when the
allocator chooses different addresses or execution stops between a
request and its reply. The [schedule proof](ReadForced.antt) uses the
allocation choices of each actual finite execution. For every legal
start it proves that the entire observed history, including memory
operations, is a prefix of a complete checked run. At an ordinary return
there is no omitted suffix. The result, ordered replies, charges and
retirement checks therefore apply to the actual trace.

This argument allows replacement of an address only when that choice
has no machine transition. [ReadSpace](ReadSpace.antt) proves that
adding an occupied block of at most eight bytes excludes at most two
candidates from an increasing sequence of aligned slots. The checker
verifies space for the remaining candidates at each allocation. This
matters when the trace stops before the innermost frame has been built.

[ReadLimit](ReadLimit.antt) gives a uniform finite bound on active steps
over these choices. The bound need not be tight.
The executable does not enumerate addresses. The proof permits the
machine's stack and table overflow outcomes. Even an interrupted computation
must respect the source prefix and request bound, including any
outstanding delivery. Retirement of all frames is required on normal
return.

The generated proof uses the 64-bit little-endian stack representation
and the uncharged reader grammar above. The checked depth comes from
the source. The generator creates a finite proof for each input, subject
to the available address space and compiler resources. Charged readers
still use the static check in this driver. Their separate machine proof
handles the counter accesses.

Without file arguments the driver uses the six-scope example. The
[native verdict](site-link-native.txt) checks 28 typed items, 18 retired
blocks and 66 accesses. It checks that adding these proofs leaves the
executable byte-identical. Use `--kernels` for independent replay. The
earlier independent results above cover only the standalone typed
history proof.
