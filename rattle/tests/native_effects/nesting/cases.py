# SPDX-License-Identifier: Apache-2.0
"""Check independent nesting, nonlocal control flow and escaping loans."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
DRIVER = HERE.parents[2] / "compiler/cli/scoped/check.py"

ORDER = """perform Audit.record(old);
                old
            } with { Store"""

CASES = {
    "permutation": (ORDER, ORDER.replace("record(old)", "record(next)"),
                    "`ordered` has goals", "goal returns-clause-logged,", "journal.new.entry ≡ slot.old.byte"),
    "swap_law": ("self.byte = next;", "self.byte = old;",
                 "`impl-Store-for-Slot-swap` has goals", "saved : contents self.new ≡ next"),
    "audit_law": ("self.entry = value;", "self.entry = 0;",
                  "`impl-Audit-for-Journal-record` has goals", "logged : last self.new ≡ value"),
    "short_return": ("return previous;", "return 0;",
                     "`exits` has goals", "goal returns-then-stop-clause-answer,", "result = 0"),
    "late_write": ("if skip { break 'done; }", "if skip { perform Store.swap(23); break 'done; }",
                   "`exits` has goals", "goal returns-clause-saved,"),
    "restore": ("perform Store.swap(99)",
                "handle { perform Store.swap(99) } with { Store => &mut *inner }",
                "`exits` has goals", "goal returns-clause-restored,"),
    "alias": ("Store => &mut *inner", "Store => &mut *outer",
              "mutably borrowed while it is already borrowed"),
    "escape": ("Store => &*slot", "Store => Slot { byte: slot.byte }",
               "a borrowed value doesn't live long enough"),
    "live_loan": ("first.entry = 1;", "first.entry = 1; left.byte = 0;",
                  "assigned while it is borrowed"),
}


def build(source, output, native=False):
    args = [sys.executable, "-B", DRIVER, "--core", f"app={source}", "-o", output]
    if native:
        args.append("--native")
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def sites(bundle):
    report = json.loads((bundle / "app/resolved.json").read_text())
    expected = Counter({
        ("app::ordered", "app::Store::swap"): 2,
        ("app::ordered", "app::Audit::record"): 2,
        ("app::exits", "app::Store::swap"): 4,
        ("app::exits", "app::Audit::record"): 1,
        ("app::borrowed", "app::Store::view"): 1,
        ("app::borrowed", "app::Audit::record"): 1,
    })
    actual = Counter((s["caller"], s["operation"]) for s in report["sites"])
    if actual != expected or report["handler_parameters"]:
        sys.exit(f"unexpected request sites or residual handlers: {report}")
    print(f"PASS all {actual.total()} static request sites locally handled", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", help="require a native verdict and run the client")
    args = parser.parse_args()
    source = HERE / "main.rt"
    text = source.read_text()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        bundle = root / "checked"
        good = build(source, bundle, args.native)
        if good.returncode:
            sys.exit(good.stdout)
        print(good.stdout, end="", flush=True)
        sites(bundle)
        if args.native:
            subprocess.run([bundle / "checked/app"], check=True, timeout=15)
        for name, (before, after, *reasons) in CASES.items():
            if text.count(before) != 1 or before == after:
                sys.exit(f"invalid edit for {name}")
            edited = root / f"{name}.rt"
            edited.write_text(text.replace(before, after))
            out = root / name
            check = build(edited, out)
            if check.returncode != 1 or out.exists() or any(r not in check.stdout for r in reasons):
                sys.exit(f"unexpected outcome for {name}, expected {reasons}\n{check.stdout}")
            print(f"PASS rejected {name} at {reasons[0]}", flush=True)


if __name__ == "__main__":
    main()
