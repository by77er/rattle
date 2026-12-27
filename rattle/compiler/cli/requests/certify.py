# SPDX-License-Identifier: Apache-2.0
"""Generate obligations. Acceptance requires the Rattle theorem and typing steps."""
import argparse
import json
import re
from pathlib import Path


def unique(values, label):
    if len(values) != 1:
        raise ValueError(f"expected one {label}, found {len(values)}")
    return values[0]


def natural(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative integer")
    return value


def generate(records, rules):
    def select(kind, column, value):
        return [row for row in records if row[0] == kind and row[column] == value]

    def func(name):
        return natural(int(unique(select("fn", 2, name), name)[1]))

    def price(op):
        if op == "*":
            return "(λ _. 1)"
        _, _, trait, slot = unique(select("op", 1, op), op)
        term = f"(charge {natural(int(trait))} {natural(int(slot))})"
        for key in sorted({int(row[1]) for row in select("impl", 2, op)}):
            term = f"(include_direct {natural(key)} {term})"
        return term

    if not rules:
        raise ValueError("no rules")
    crate = next(iter(rules.values()))["root"].split("::")[0]
    template = Path(__file__).with_name("Budget.antt.in").read_text()
    output = [template.replace("CRATENAME", crate)]
    for title, rule in rules.items():
        root = rule["root"]
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", title):
            raise ValueError("invalid certificate name")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(::[A-Za-z0-9_-]+)+", root) or not root.startswith(crate + "::"):
            raise ValueError("expected one crate with simple names")
        owner = func(root)
        args = select("arg", 1, str(owner))
        body = "src." + root.split("::", 1)[1].replace("::", "-") + ".body"
        theorem = title + "_budget"
        output.append(f"\n-- {root}\n")
        if "when_set" in rule:
            if set(rule) != {"root", "when_set"}:
                raise ValueError("when_set forbids all direct calls")
            base, field = map(natural, rule["when_set"])
            output.append(f"""pub {theorem} : (s : State) → flag {base} {field} {body}
    (λ b d. safe_for (λ _. 1) 0 b 0 (put s d 1))
{theorem} s = (refl, refl, certify (λ _. 1) 0 _ 0 (λ _ _. ⊥) (put s _ 1) grind)
""")
            continue
        if set(rule) - {"root", "operation", "minimum", "maximum", "only_some", "only_none"}:
            raise ValueError("unsupported policy field")
        if "only_none" in rule:
            if set(rule) != {"root", "operation", "only_none"}:
                raise ValueError("only_none excludes calls outside the selected arm")
            guard = rule["only_none"]
            _, _, trait, slot = unique(select("op", 1, guard), guard)
            body = f"(allow_none {natural(int(trait))} {natural(int(slot))} 40 {body})"
        if "only_some" in rule:
            if "maximum" in rule or "minimum" in rule:
                raise ValueError("only_some excludes calls outside the selected arm")
            key = func(rule["only_some"])
            body = f"(allow_some {key} 40 {body})"
        lo = natural(rule.get("minimum", 0))
        cap = rule.get("maximum", 0 if "only_some" in rule or "only_none" in rule else 1)
        inv = "(λ _ _. ⊥)"
        if isinstance(cap, str):
            index = unique([int(r[2]) for r in args if r[3] == cap], cap)
            cap = f"(s {natural(index)})"
            inv = f"(infer {body} {index} {cap})"
        else:
            natural(cap)
        cost = price(rule["operation"])
        output.append(f"""pub {theorem} : (s : State) → safe_for {cost} {lo} {body} {cap} s
{theorem} s = certify {cost} {lo} {body} {cap} {inv} s grind
""")
    return "".join(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path)
    parser.add_argument("rules", type=Path)
    args = parser.parse_args()
    print(generate([row.split("\t") for row in args.ir.read_text().splitlines()],
                   json.loads(args.rules.read_text())), end="")
