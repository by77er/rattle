# Substituting an operation with an exclusive loan

Run `bash tests/native_effects/substitution/check.sh --native` from `rattle/`
with the development compiler, core contracts, MIR extractor and checked
Linux logic already built. The native comparison uses GNU `nm` and
`objdump`. Omit `--native` to skip the final executable verdict and
execution. Both modes check the positive proofs and mutations.

A caller redeems a ticket by replacing a byte in a borrowed slot. It gets
the previous byte back. The ticket has neither `Copy` nor `Drop`. It moves
into the request and the handler must account for it on every normal path.

```rattle
pub effect Replace {
    fn swap(&mut self, ticket: Ticket, slot: &mut u8) -> u8
        ensures { slot.new ≡ ticket.value }
        ensures { result ≡ slot.old };

    fn view<'a>(&self, slot: &'a u8) -> &'a u8
        ensures { result.now ≡ slot.now };
}
```

The provider proves `redeem` against this signature before either handler
is compiled. The direct implementation always writes. The guarded one
can skip a write when the byte already matches. The client substitutes
both into the same generic function, reads the slot after every call and
proves a zero exit status. It takes the guarded early return and the normal
write path in sequence. The scoped driver also compares request identities
and forwarded arguments with the MIR projection.

The last call reads the slot by reference. The result passes through
`view` and `observe` and survives the handler block. Its lifetime follows
the slot. The client can change the handler before reading through the
returned reference. Writing to the slot at that point fails.

The generic function's `#[total]` guarantee depends on its bound methods.
Each handler establishes its own termination and panic conditions. In a
second build the direct handler promises only `#[never_panics]`. The
guarded handler retains termination but allows panic. Both implementations
still pass theorem and typing checks. The total client must now fail
the progress obligation for the first redemption and the panic
obligations for both guarded redemptions. It also loses the panic
guarantee at `observe`, even though only `swap` was weakened. The generic
mark assumes all methods of the bound, including unused methods.

## Comparing explicit and scoped passing

`explicit/` contains a separate four-crate program. The provider takes a
trait parameter on every helper and the client supplies concrete
references. It uses the qualified call `Replace::view(handler, slot)`.
Spelling that call `handler.view(slot)` in the helper also named `view`
left a `view-allowed` goal with this compiler. Both variants use the same
behavior clauses, implementation bodies and inputs. The test checks these
clauses and bodies for drift and checks that elaboration leaves the
explicit sources untouched.

With constant inputs the optimizer can reduce the whole client to a
zero return. Both clients use `core::hint::black_box` on selected inputs
to retain the work while preserving their values in proofs. The native
run compares the actual linked bytes and reports the sizes and SHA-256
digests. It checks the exit status and requires identical `app::main`
bytes. The executable and `.text` measurements include the runtime.

| Region | Explicit bytes | Scoped bytes | Matching SHA-256 in the development run |
| --- | ---: | ---: | --- |
| `app::main` | 210 | 210 | `1f6b24d6b6f9a4ae33a039153dd7e6db5f753f38f546f42eed6ee61e32e80728` |
| `.text` | 44,416 | 44,416 | `ee491db2048b7af291024a4fb12b3683ddb8c4b4ef1f209a913abc2febfaf200` |
| Executable | 79,064 | 79,064 | `72666e7b93d4887a4e327e4f1b32a0831da5af6a983faa72eb6dcb2fa5ce5ff6` |

The Linux x86-64 development compiler had SHA-256
`7dc6c5ac38c66ef2ab1375c87dc6c7b1833734944ae881728f1d9ea022078783`.
These measurements apply to this fixture. The test does not count allocations.

The generic caller cannot discard `swap`'s permission bound. The suite
checks this by attempting to impose an empty bound on `redeem`. The
successful client uses the inferred permissions. Proving an explicit
`effects {}` at the application boundary would require further work.
Even marking both implementations' methods with empty bounds left
permission obligations on the four calls with this compiler.

## What the mutations check

The driver applies each mutation to both versions. It also rechecks
the unchanged guarded implementation against the published provider. Each failed proof must produce
the expected diagnostic and leave no theorem for that candidate.

| Edit | Expected failure |
| --- | --- |
| Add `effects {}` to generic `redeem` | The caller must account for `Replace.swap`. |
| Require a ticket worth 42 | Implementations inherit the operation precondition. |
| Return zero on the equal branch | The returned value must equal the old slot. |
| Clear the slot on the equal branch | The final slot must equal the ticket value. |
| Write through the slot while a reborrow is live | The loan is exclusive. |
| Return before consuming the ticket | A linear ticket cannot be discarded. |
| Take the ticket twice | The second use follows a move. |
| Loop forever on the early path | The total implementation owes a decreasing loop measure. |
| Assert the ticket is below 255 | A panic on an admissible input violates the panic bound. |
| Change the installed receiver before the client calls `redeem` | The handler installation holds a mutable loan. |
| Redeem one ticket twice in the client | The first call consumed it. |
| Overwrite the slot before reading `seen` | The returned reference keeps the slot borrowed. |
| Return a reference to a block-local slot | The temporary slot dies too early. |

The panic mutation uses an input outside the executable example. Checking
the implementation itself covers that input even when the client only
supplies 42 and 11.
