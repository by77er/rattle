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


def compose(records, operation, roots, prefix, output):
    """Suggest a topological proof plan. AnTT checks each suggested bound."""
    from collections import defaultdict
    names, blocks, impls = {}, defaultdict(lambda: defaultdict(list)), defaultdict(set)
    for kind, key, *fields in records:
        if kind == "fn":
            names[natural(int(key))] = fields[0]
        elif kind == "impl":
            impls[natural(int(key))].add(fields[0])
        elif kind == "flow":
            blocks[int(key)][fields[0]].append(fields[1].split())
    _, _, trait, slot = unique([r for r in records if r[:2] == ["op", operation]], operation)
    order, bounds, active, terminals = [], {}, set(), {}

    def visit(key):
        if key in bounds:
            return bounds[key]
        if key in active:
            raise ValueError(f"recursive helper {names[key]}")
        active.add(key)

        def estimate(index):
            total = 0
            for instr, *args in blocks[key][index]:
                if instr == "request":
                    total += int(args[1] == operation)
                elif instr == "call":
                    target = natural(int(args[1]))
                    if target in impls:
                        if "?" in impls[target]:
                            raise ValueError(f"unresolved implementation {target}")
                        terminals[target] = int(operation in impls[target])
                        total += terminals[target]
                    elif target in names:
                        total += visit(target)
                    else:
                        raise ValueError(f"missing helper body {target} in {names[key]}")
                elif instr in ("block", "storage"):
                    total += estimate(args[-1])
                elif instr == "if":
                    total += max(estimate(i) for i in args[1:])
                elif instr == "switch":
                    total += max(estimate(i.split(":")[1]) for i in args[1:])
                elif instr == "opaque":
                    raise ValueError(f"unsupported control flow in {names[key]}")
            return total

        bounds[key] = estimate("0")
        active.remove(key)
        order.append(key)
        return bounds[key]

    for key in roots:
        visit(key)
    # Include a root as a summary only when another body actually calls it.
    called = {int(inst[2]) for k in order for block in blocks[k].values()
              for inst in block if inst[0] == "call"}
    known = "(suc cap)"
    for key, weight in sorted(terminals.items()):
        known = f"(choose (eqb id {key}) {weight} {known})"
    ends = prefix + "_ends"
    output.append(f"""
-- {operation}
abbrev pub {ends} : ℕ → FunctionRef → ℕ
{ends} cap = endpoint {natural(int(trait))} {natural(int(slot))} (λ id. {known}) cap
""")
    plan, proof = "base_plan", "record {}"
    for k in order:
        if k not in called:
            continue
        body = body_name(names[k])
        name = f"{prefix}_helper_{k}"
        bound = bounds[k]
        output.append(f"""
-- {names[k]}
abbrev pub {name} : Plan
{name} = bind_helper {plan} {k} {body} {bound}
pub {name}_valid : Valid {ends} {name}
{name}_valid = ({proof}, λ s. certify (priced {plan} ({ends} {bound})) 0 {body} {bound} (λ _ _. ⊥) s grind)
""")
        plan, proof = name, name + "_valid"
    return ends, plan, proof


def body_name(root):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(::[A-Za-z0-9_-]+)+", root):
        raise ValueError(f"unsupported function path {root}")
    return "src." + root.split("::", 1)[1].replace("::", "-") + ".body"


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
    plans = {}
    for title, rule in rules.items():
        root = rule["root"]
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", title):
            raise ValueError("invalid certificate name")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(::[A-Za-z0-9_-]+)+", root) or not root.startswith(crate + "::"):
            raise ValueError("expected one crate with simple names")
        owner = func(root)
        args = select("arg", 1, str(owner))
        body = body_name(root)
        theorem = title + "_budget"
        if "compose" in rule:
            if rule["compose"] is not True or set(rule) - {"root", "operation", "maximum", "compose"}:
                raise ValueError("composition supports named upper bounds only")
            cap = natural(rule.get("maximum", 1))
            op = rule["operation"]
            if op not in plans:
                roots = [func(r["root"]) for r in rules.values()
                         if r.get("compose") and r["operation"] == op]
                plans[op] = compose(records, op, roots, title, output)
            ends, plan, proof = plans[op]
            cost = f"(priced {plan} ({ends} {cap}))"
            output.append(f"""
pub {theorem} : Valid {ends} {plan} × ((s : State) → safe_for {cost} 0 {body} {cap} s)
{theorem} = ({proof}, λ s. certify {cost} 0 {body} {cap} (λ _ _. ⊥) s grind)

pub {title}_expanded : unfold_body (expand {ends} {plan} {cap}) {body} (λ n. n ≤ {cap})
{title}_expanded = expanded_bound {ends} {plan} {body} {cap} {theorem}
""")
            continue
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


def generate_tree(records, rules):
    """Prove direct call bounds against run_function without the scalar model."""
    if not rules:
        raise ValueError("no rules")
    crate = next(iter(rules.values()))["root"].split("::")[0]
    template = Path(__file__).with_name("Tree.antt.in").read_text()
    output = [template.replace("CRATENAME", crate)]
    for title, rule in rules.items():
        if set(rule) != {"root", "operation", "maximum"} or rule["operation"] != "*":
            raise ValueError("tree proofs require an all-call maximum")
        root = rule["root"]
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", title):
            raise ValueError("invalid certificate name")
        if not root.startswith(crate + "::"):
            raise ValueError("expected a single crate")
        unique([row for row in records if row[0] == "fn" and row[2] == root], root)
        fn = body_name(root).removesuffix(".body")
        cap = natural(rule["maximum"])
        output.append(f"""
-- {root}
pub {title}_tree : FunctionLimit {fn} {cap}
{title}_tree = prove_function {fn} {cap} grind
""")
    return "".join(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path)
    parser.add_argument("rules", type=Path)
    parser.add_argument("--tree", action="store_true", help="emit TreeBudget.antt for run_function")
    args = parser.parse_args()
    emit = generate_tree if args.tree else generate
    print(emit([row.split("\t") for row in args.ir.read_text().splitlines()],
                   json.loads(args.rules.read_text())), end="")
