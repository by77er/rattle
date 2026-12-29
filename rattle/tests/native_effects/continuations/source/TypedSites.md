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

Without file arguments the driver uses the six-scope example.
The [native verdict](site-link-native.txt) checked 28 typed items and
67 public claims. The executable was byte-identical with and without
the supplemental proof and exited with the status predicted by the source.
The controls rejected an extra function outside the grammar, a stale
emission and a changed inner reply paired with the original theorem.
Use `--kernels` to replay the linked proof independently.

The native compiler theorem and the separate typed history certificate
do not establish a dynamic trace for all programs in this grammar.
[The nested machine proof](README.md#from-nested-handlers-to-machine-execution)
checks that stronger condition for the two three-scope clients.
