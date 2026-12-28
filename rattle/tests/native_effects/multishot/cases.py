# SPDX-License-Identifier: Apache-2.0
"""Mutations of the checked fragment. Each edit must fail at a specific stage."""
INNER = "let mut inner = |value: u8| -> u8 { leaf(slot, count, value) };"
MIR = {
    "consume": (INNER, "let ticket = Receipt { value: 9 }; " + INNER,
                "inner(reply)", "let Receipt { value: _ } = ticket; inner(reply)"),
    "reenter": (INNER, INNER + " let mut alias = |x: u8| -> u8 { leaf(slot, count, x) }; let _old = alias(9);"),
    "lose": ("Receipt { value: b }", "_", "(a, b)", "(a, a)"),
    "wait": ("let _release = Release { count: &mut cleaned };", "let _again = ask();"),
    "escape": ("fn interior() -> (u8, u8) {", """fn duplicate(input: &mut u8) -> (&mut u8, &mut u8) {
        branches! { infer let reply: u8 = (40u8, 2u8); *input = reply; &mut *input }
    }
    fn interior() -> (u8, u8) {"""),
}
PROOF = {
    "stale": ("slot.old ≡ 40", "slot.old ≡ 41"),
    "unclean": ("count.old ≡ 1", "count.old ≡ 0"),
    "leak": ("let _release = Release { count };", ""),
    "snapshot": ("(log.old.written, 40)", "(log.old.written, log.old.written)"),
    "missing_second": ("count.new ≡ 2 }", "count.new ≡ 1 }"),
}


def change(source, edits):
    for before, after in zip(edits[::2], edits[1::2], strict=True):
        if source.count(before) != 1 or before == after:
            raise ValueError(f"invalid mutation {before}")
        source = source.replace(before, after)
    return source


MIR_ERRORS = {
    "consume": "is only `FnOnce`",
    "reenter": "mutably borrowed while it is already borrowed",
    "lose": "a value that can't be dropped is lost",
    "wait": "`await` needs an `async` function or block",
    "escape": "a lifetime may not live long enough",
}
PROOF_ERRORS = {
    "stale": ("goal branches!sequential-requires,", "middle.inner.old.slot.old 41"),
    "unclean": ("goal branches!sequential-requires,", "middle.inner.old.count.old 0"),
    "leak": ("`leaf` has goals", "count.new ≡ cond (leb count.old 254)"),
    "snapshot": ("`logged` has goals", "(log.old.written, log.old.written)"),
    "missing_second": ("`sequence` has goals", "count.new ≡ 1"),
}


def negatives(app, original, selected):
    from replay import infer
    for name, edits in MIR.items():
        try:
            infer(change(original, edits), app.mir)
        except ValueError as error:
            if MIR_ERRORS[name] not in str(error):
                raise
        else:
            raise ValueError(f"accepted invalid captures: {name}")
        print(f"PASS rejected {name} at {MIR_ERRORS[name]}", flush=True)

    for function in ("sequence", "logged", "suspended"):
        prefix, separator, tail = selected.partition("fn " + function + "(")
        if not separator or "sequential let" not in tail:
            raise ValueError(f"missing sequential choice in {function}")
        shared = prefix + separator + tail.replace("sequential let", "shared let", 1)
        result = app.mir(shared)
        if result.returncode != 1 or "changes what it captures" not in result.stdout:
            raise ValueError(f"unexpected shared verdict in {function}: {result.stdout}")
        print(f"PASS rejected forced shared access in {function}", flush=True)

    prefix, _, tail = original.partition("fn interior()")
    try:
        infer(prefix + "fn interior()" + tail.replace("infer let", "independent let", 1), app.mir)
    except ValueError as error:
        if str(error) != "independent replay requires evidence of disjoint state":
            raise
    else:
        raise ValueError("inferred independent replay from shared access")
    print("PASS refused independent replay", flush=True)

    for name, edits in PROOF.items():
        result = app.theorem(change(selected, edits), name)
        if (result.returncode != 1 or (app.stage / "app" / f"{name}.theorem").exists()
                or any(msg not in result.stdout for msg in PROOF_ERRORS[name])):
            raise ValueError(f"unexpected proof outcome for {name}: {result.stdout}")
        print(f"PASS rejected {name} at {PROOF_ERRORS[name][0]}", flush=True)
