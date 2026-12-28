# A checkout with two interpretations

A checkout reads the clock and reserves an order. If the caller cancels or
the deadline has passed, the checkout consumes the reservation in `release`
and returns `None`. The original journal is restored. Otherwise `settle`
consumes the reservation to obtain an approval, logs a borrow of the approval
and consumes it to save a receipt. Neither the reservation nor the approval
can be copied or implicitly dropped.

The contracts are checked for arbitrary orders, ticks and cancellation flags
with an initially empty journal. The operation laws constrain every handler.
For example, `Payment.authorize` must account for exactly one attempt and the
order's actual amount. `Storage.save` needs that attempt and its amount.
A successful checkout returns the original ID and amount and leaves the
journal saved. The journal cannot be copied. Every refund draws from the same journal. For a charge of 25,
the example accepts 20, rejects 6, then accepts 5.

The deterministic entry point has an empty primitive permission set.
The driver asks for permission inference with `--infer-allowances`.
This proposes a union over each operation at every possible input. For
example `settle` gets the union for logging, payment and storage. Once all
three handlers provide `effects {}`, that union is empty. In `proofs/Lib.antt`
four witnesses show where a particular call belongs in the union and how
each callee's panic condition is covered by the caller. Each must check
again if any relevant operation or borrow changes.

The Linux adapter also runs the same checkout with an exclusive inner
`Audit` handler shadowing the silent default. Only the outer adapter may
write on descriptor 2. It checks the audited ID against the receipt and
emits that single byte. The clock is explicit input and the payment and
storage handlers are in memory in both cases. No remote payment, crash
recovery, concurrent journals or cancellation during an in-flight operation
is modeled. Cancellation here is an explicit decision before settlement.

## Check the example

From `rattle/` with the native effects compiler at `build/effects`, matching
standard library artifacts, the requests extractor and checked logic, run

```sh
bash tests/native_effects/checkout/check.sh --native
```

Omit `--native` to check local theorems, typing and mutations without linking
executables. The script lowers scoped source, extracts MIR, generates AnTT
for the four bounds in `bounds.json` and checks it with the function proofs.
Each limit is one per invocation of `checkout` in the helper expansion model.
A second silent log request still satisfies the state contracts. Rebuilding
the quantitative proof must reject it. Other mutations exercise approval
ordering, ownership, payment amount, cancellation, expiry, the cumulative
refund limit and the descriptor restriction.

The duplicate audit mutation supplies a witness for the second call and
splits the log handler's exclusive borrow in the first witness. This lets
the ordinary proof pass before testing the stronger numerical obligation.

The native checks link the same crate theorems with their dependencies and
execute the resulting programs. The request bounds only describe the checked
MIR expansion of the generic computation. They do not count operations inside
arbitrary concrete handler code or establish a whole-executable bound.
