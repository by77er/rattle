# Algebraic Effects in Rattle

This fork adds algebraic effects to Rattle. Functions request typed operations with `perform`. An enclosing `handle` decides what those operations mean, even across function calls.

## What this fork adds

- **Deep handlers.** Handlers stay installed on resume, nest, distinguish effect instances and forward requests.
- **Effect polymorphism.** Generic functions can inherit their callbacks’ effects, minus any they handle locally.
- **Control flow.** Return directly, suspend and resume once, or cancel with cleanup. Handlers can change the result type.
- **Async and generators.** Suspended operations, `await` and generators share Rattle’s pinned future machinery.
- **Verification.** Check which operations are allowed, what they guarantee and how often they can be requested.

## Current limits of this fork

- **Multi-shot continuations** are limited to explicit branches because copying a suspended stack could duplicate exclusive borrows.
- **Effect inference** stops at opaque callbacks because their signatures can hide which operations they request.
- **`resume`** can’t return the final answer to a suspended handler clause because the driver runs the continuation later.
- **External wakeups** need an executor because the built-in driver only services local waits.
- **Source equivalence** remains open because the proof starts after translation to Rattle.

## Pricing an invoice

An invoice has two lines. We have a recorded price for two notebooks at \$1.25 each. Three pens are missing a price. A preview can use the last known price of \$3 per pen, but posting the invoice requires a recorded price for every item. We want **\$11.50 for the preview** and **no total for posting**.

### Passing a callback

We'll store prices in cents and identify products by a stock number (`sku`). A callback takes that number and returns a price if it can find one. The preview knows a price for product 42. Posting always declines to supply a missing price.

```rattle
use core::marker::Unconditional;

#[derive(Clone, Copy)]
struct Line {
    sku: u8,
    units: u8,
    cents: Option<u16>,
}

fn unit_price<P: Fn(u8) -> Option<u16> + Unconditional>(line: Line, prices: &P) -> Option<u16> {
    match line.cents {
        Some(price) => Some(price),
        None => prices(line.sku),
    }
}

fn subtotal<P: Fn(u8) -> Option<u16> + Unconditional>(line: Line, prices: &P) -> Option<u32> {
    let price = unit_price(line, prices)?;
    Some(line.units as u32 * price as u32)
}

fn invoice<P: Fn(u8) -> Option<u16> + Unconditional>(a: Line, b: Line, prices: &P) -> Option<u64> {
    Some(subtotal(a, prices)? as u64 + subtotal(b, prices)? as u64)
}

fn main() -> u8 {
    let a = Line { sku: 10, units: 2, cents: Some(125) };
    let b = Line { sku: 42, units: 3, cents: None };
    let preview = |sku: u8| -> Option<u16> {
        if sku == 42 { Some(300) } else { None }
    };
    let post = |_sku: u8| -> Option<u16> { None };
    match (invoice(a, b, &preview), invoice(a, b, &post)) {
        (Some(1150), None) => 0,
        _ => 1,
    }
}
```

Only `unit_price` calls the callback. Still, both `invoice` and `subtotal` take a reference to it, repeat its bounds and use `?` to propagate failure. `Unconditional` lets us call it for any stock number, including one for which it returns `None`.

For a short call chain this is a good solution. You can see the dependency in each signature and the early returns in each body. Now suppose we'd like to write the arithmetic once and leave both the lookup and the decision to stop to the caller.

### Handling a missing price

Declare the operation with `suspend effect`. Its reply type is `u16` because that's what the arithmetic needs to continue. When `unit_price` reaches `perform`, it pauses until the handler supplies that value or ends the calculation.

Here's the same program in full.

```rattle
#[derive(Clone, Copy)]
struct Line {
    sku: u8,
    units: u8,
    cents: Option<u16>,
}

suspend effect MissingPrice {
    fn lookup(sku: u8) -> u16;
}

fn unit_price(line: Line) -> u16 {
    match line.cents {
        Some(price) => price,
        None => perform MissingPrice.lookup(line.sku),
    }
}

fn subtotal(line: Line) -> u32 {
    line.units as u32 * unit_price(line) as u32
}

fn invoice(a: Line, b: Line) -> u64 {
    subtotal(a) as u64 + subtotal(b) as u64
}

fn preview(a: Line, b: Line) -> Option<u64> {
    handle { invoice(a, b) } with {
        MissingPrice.lookup(sku) => if sku == 42 { Some(300) } else { None },
    }
}

fn post(a: Line, b: Line) -> Option<u64> {
    handle { invoice(a, b) } with {
        MissingPrice.lookup(_sku) => None,
    }
}

fn main() -> u8 {
    let a = Line { sku: 10, units: 2, cents: Some(125) };
    let b = Line { sku: 42, units: 3, cents: None };
    match (preview(a, b), post(a, b)) {
        (Some(1150), None) => 0,
        _ => 1,
    }
}
```

Follow the second line through `preview`. The first subtotal is already 250 cents. The second call to `unit_price` requests `MissingPrice.lookup(42)`. The handler answers `Some(300)`, so the expression at `perform` evaluates to 300. The pending work, called the *continuation*, multiplies by three and adds the saved 250. The whole `handle` expression returns `Some(1150)`.

Under `post`, the same request gets `None`. The handler cancels the pending work and `handle` returns `None`. Answering `Some(0)` would instead let the invoice finish with three free pens.

Compare the two calls to `subtotal` in `invoice`. We went from `subtotal(a, prices)?` to `subtotal(a)`. The compiler tracks the outstanding request through both functions. We still have to handle it before running the program. The benefit is that the functions doing arithmetic no longer have to pass the lookup down or carry a possible failure back up.

## Adding an independent review

Now the reviewer wants the stock number of the first free item. Can we record it in the price callback? A line with a recorded price of `Some(0)` never calls that callback. We need to look at the price *after* it has been resolved.

With explicit arguments we could pass a mutable report through `invoice` to `subtotal`, or return the first free item alongside each subtotal and combine the results in `invoice`. With effects we can put the check in `subtotal` and keep the report with the reviewer.

Start with the second program. Replace `subtotal` with the following declaration, handler and function.

```rattle
effect Review {
    fn flag(&mut self, sku: u8);
}

#[derive(Drop)]
struct Report { first_free: Option<u8> }

handler Review for Report {
    fn flag(&mut self, sku: u8) {
        if let None = self.first_free { self.first_free = Some(sku); }
    }
}

fn subtotal(line: Line) -> u32 {
    let price = unit_price(line);
    if price == 0 { perform Review.flag(line.sku); }
    line.units as u32 * price as u32
}
```

A plain `effect` makes a direct call. `Review.flag` borrows the report, records the first free item and returns immediately. It needs no decision about resuming the calculation.

Leave `invoice` and `preview` unchanged. Replace `post` and `main` with these functions.

```rattle
fn review(a: Line, b: Line) -> (Option<u64>, Option<u8>) {
    let mut report = Report { first_free: None };
    let total = handle { preview(a, b) } with { Review => &mut report };
    (total, report.first_free)
}

fn main() -> u8 {
    let free = Line { sku: 7, units: 1, cents: Some(0) };
    let cached = Line { sku: 42, units: 3, cents: None };
    let unknown = Line { sku: 99, units: 1, cents: None };
    match (review(free, cached), review(free, unknown)) {
        ((Some(900), Some(7)), (None, Some(7))) => 0,
        _ => 1,
    }
}
```

The inner handler in `preview` answers missing-price requests. A review request passes through it to the outer handler in `review`. The mutable borrow ends when that block finishes, so we can read the report. Any other caller of `preview` now has to account for `Review` too, even though the signature hasn't changed.

Both runs flag product 7. The first returns 900 cents. In the second, product 99 has no known price, so the total is `None`. **Cancellation leaves completed writes in place.** If we only want to publish reports for complete invoices, we can wait for a successful total before sharing the report.[^importer]

## Checking the examples

From the repository root, start in `rattle/` with the matching Rattle development toolchain installed. Build the driver inputs once.

```sh
cd rattle
bazel build --output_groups=default //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests
install -Dm755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --//bazel:rattle=//:native_effects //effects //tests/native_effects/app //tests/native_effects/bench:inputs
```

Run the three programs in order. Each `main` returns zero when the results match the examples.

```sh
set -e
out=$(mktemp -d)
check_invoice() {
    name=$1
    shift
    python3 -B compiler/cli/scoped/check.py --core --native "$@" \
        -o "$out/$name" app="tests/native_effects/readme/$name.rt"
    "$out/$name/checked/app"
}
check_invoice callback
check_invoice scoped --suspend
check_invoice review --suspend
```

`--suspend` enables the translation to async Rattle. `--native` requests a linked executable and an unconditional verification verdict. The checks in `main` exercise the specific invoices above.

## Verification and performance

**Verification.** Rattle checks ownership and contracts after translation. We still trust the effects pass to route each request correctly. For example, swapping the preview and posting handlers could change the invoice total while satisfying both handlers’ types.

**Executable size.** The verified invoice binaries were 78,968 bytes with callbacks and 93,280 bytes with suspension (+18.1%). The latter saves the pending calculation and polls it for a reply. We measured file size only.

**Runtime and build time.** A separate benchmark checked whether to admit a request, either by passing a gate explicitly or installing it as a direct handler. Neither version allocated during admission.

| Measurement | Explicit gate | Direct handler |
|---|---:|---:|
| Executable size | 396,264 bytes | 396,264 bytes |
| Median admissions per second | 2.06 million | 2.08 million |
| Median of per-run p95 latency | 635 ns | 657.5 ns |
| Proof generation and type checking | 7.021 s | 6.821 s |
| Code generation and linking | 3.251 s | 3.505 s |

Runtime figures cover 20 paired runs of binaries built without proofs. Each build stage was timed once, after translation. These timings exclude the effects pass itself.

## Further reading

* [Scoped syntax, inference and examples](docs/effect-design/COMPOSABLE-GUIDE.md)
* [Proofs and remaining assumptions](docs/effect-design/COMPOSABLE-VERIFICATION.md)
* [Direct-handler benchmark and methodology](docs/effect-design/evidence/composable/f730c3ca8/README.md)
* [Project plan and acceptance checks](EFFECTS.md)

[^importer]: [Warehouse importer walkthrough](rattle/tests/native_effects/importer/README.md) and [ordinary Rattle vs. effects, with measurements](rattle/tests/native_effects/importer/COMPARISON.md).
