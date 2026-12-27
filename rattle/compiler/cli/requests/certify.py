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


def discover(records, operation, roots, *, checked_roots=False):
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
    opaque = set()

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
                    # The lossy flow export treats a loop as opaque. A tree
                    # root uses the policy cap and rechecks the quoted MIR.
                    # Never use this estimate as a helper summary.
                    opaque.add(key)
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
    helpers = [k for k in order if k in called]
    for key in order:
        if key in opaque and (not checked_roots or key in called):
            raise ValueError(f"unsupported control flow in {names[key]}")
    return natural(int(trait)), natural(int(slot)), names, helpers, bounds, terminals


def compose(records, operation, roots, prefix, output):
    trait, slot, names, helpers, bounds, terminals = discover(records, operation, roots)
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
    for k in helpers:
        body = body_name(names[k])
        name = f"{prefix}_helper_{k}"
        bound = bounds[k]
        output.append(f"""
-- {names[k]}
abbrev pub {name} : Plan
{name} = bind_helper {plan} {k} {body} {bound}
pub {name}_valid : Valid {ends} {name}
{name}_valid = ({proof}, λ s. certify (priced {plan} ({ends} {bound})) 0 {body} {bound} (λ _ _ _. ⊥) s grind)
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
{theorem} = ({proof}, λ s. certify {cost} 0 {body} {cap} (λ _ _ _. ⊥) s grind)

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
{theorem} s = (refl, refl, certify (λ _. 1) 0 _ 0 (λ _ _ _. ⊥) (put s _ 1) grind)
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
        if isinstance(cap, str):
            index = unique([int(r[2]) for r in args if r[3] == cap], cap)
            cap = f"(s {natural(index)})"
        else:
            natural(cap)
        exact = "true" if lo else "false"
        cost = price(rule["operation"])
        inv = f"(infer {cost} {exact} {cap})"
        output.append(f"""pub {theorem} : (s : State) → safe_for {cost} {lo} {body} {cap} s
{theorem} s = certify {cost} {lo} {body} {cap} {inv} s grind
""")
    return "".join(output)


def function_term(name, key, verdict):
    if verdict:
        return f"(require_body (bodies {key}) grind)"
    return body_name(name).removesuffix(".body")


def emit_linked(records, op, roots, title, output, verdict=False):
    """Share one runtime price map and one proof per helper per operation."""
    trait, slot, names, helpers, bounds, terminals = discover(records, op, roots, checked_roots=True)
    # Every referenced concrete implementation and every local implementation
    # gets a fixed price. Other linked functions are universally quantified.
    local_ids = {int(k) for r in records if r[0] == "local_impl" for k in r[3:]}
    for row in records:
        if row[0] == "impl" and (int(row[1]) in names or int(row[1]) in local_ids):
            key = natural(int(row[1]))
            if row[2] == "?" or terminals.setdefault(key, int(row[2] == op)) != int(row[2] == op):
                raise ValueError(f"ambiguous local method {key}")
    direct = "(external id)"
    known = "false"
    for key, cost in sorted(list(terminals.items()) + [(k, bounds[k]) for k in helpers]):
        direct = f"(cond (eqb id {key}) {cost} {direct})"
        known = f"(cond (eqb id {key}) true {known})"
    prices, plan = title + "_rates", title + "_bodies"
    bindings, proofs = "[]", "record {}"
    for key in reversed(helpers):
        fn = function_term(names[key], key, verdict)
        bindings = f"({key}, {fn}) ∷ {bindings}"
        proofs = f"(certify_tree ({prices} external) {fn} {bounds[key]} grind, {proofs})"
    output.append(f"""
-- {op}
abbrev pub {prices} : (ℕ → ℕ) → Rates
{prices} external = record {{
    direct = λ id. {direct};
    slot = slot_price {trait} {slot};
    indirect_cost = 0;
    known = λ id. {known};
}}
abbrev pub {plan} : Helpers
{plan} = {bindings}

pub {plan}_checked : (external : ℕ → ℕ) → Verified ({prices} external) {plan}
{plan}_checked external = {proofs}
""")
    if verdict:
        # A global meter sees every call, even inside helpers. Charge only
        # the operation endpoints, never their containing helper summaries.
        endpoints = "0"
        for key, cost in sorted(terminals.items()):
            if cost:
                endpoints = f"(cond (eqb id {key}) 1 {endpoints})"
        output.append(f"""
abbrev pub {prices}_global : Rates
{prices}_global = record ({prices} (λ _. 0)) {{ direct = λ id. {endpoints} }}

pub {prices}_global_prices : Prices {prices}_global [] (all_code crates).impls
{prices}_global_prices = grind
""")
    return prices, plan


def local_fragment(records):
    """One local MIR fragment, with explicit lists for Rattle's linker."""
    def items(kind):
        result = []
        for row in records:
            if row[0] != kind:
                continue
            path = body_name(row[2]).removesuffix(".body")
            if kind != "fn" and "::closure-" not in row[2]:
                path = "mir." + path.removeprefix("src.")
            result.append(f"({natural(int(row[1]))}, {path})")
        return " ∷ ".join(result + ["[]"])

    if not any(row[0] == "local_impl" for row in records):
        raise ValueError("local link needs implementation records from the requests binary")
    return f"""
-- Explicit local fragment only. No imported code, statics or TLS.
abbrev pub local_code : CrateCode
local_code = record {{
    functions = {items("fn")};
    impls = {items("local_impl")};
    types = {items("local_type")};
    statics = [];
    thread_locals = [];
}}

abbrev pub local_program : Target → CompilationConfig → Program
local_program target config = link target config (λ _. none) (local_code ∷ [])
"""


def join_crates(projections):
    """Combine scoped bodies while preserving each call site and its order."""
    result, metadata, functions = [], set(), set()
    for rows in projections:
        for row in rows:
            if row[0] in ("op", "impl"):
                key = tuple(row)
                if key in metadata:
                    continue
                metadata.add(key)
            elif row[0] == "fn":
                key = natural(int(row[1]))
                if key in functions:
                    raise ValueError(f"duplicate function ID {key}")
                functions.add(key)
            result.append(row)
    return result


def generate_tree(records, rules, local=False, verdict=False, all_threads=False):
    """Check direct or linked call bounds on Rattle execution trees."""
    if all_threads and not verdict:
        raise ValueError("all-thread inference requires a verdict")
    if not rules:
        raise ValueError("no rules")
    crate = next(iter(rules.values()))["root"].split("::")[0]
    template = Path(__file__).with_name("Tree.antt.in").read_text()
    template += "\n" + Path(__file__).with_name("Threads.antt.in").read_text()
    output = [template.replace("CRATENAME", crate)]
    if verdict:
        if any(rule["root"] != crate + "::main" for rule in rules.values()):
            raise ValueError("verdict proofs require the application's main")
        if local:
            raise ValueError("cannot combine local and verdict proofs")
        template = template.replace(" ⦃this_target : ThisTarget⦄", "")
        imports, definitions = Path(__file__).with_name("Verdict.antt.in").read_text().split("\n\n", 1)
        if all_threads:
            # Imported implementation metadata can name unrelated crates.
            # Index only bodies in the supplied projections. Runtime allocator
            # shims named global::extern-* are emitted in the app itself.
            scopes = [crate] + sorted({
                row[2].split("::")[0] for row in records
                if row[0] == "fn" and not row[2].startswith("global::extern-")
            } - {crate})
            entries = []
            for index, scope in enumerate(scopes):
                if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", scope):
                    raise ValueError("invalid quoted crate name")
                imports += f"\nfrom Quoted.{scope} use code as indexed_{index}"
                entries.append(f"indexed_{index}")
            definitions += "\nabbrev pub app_code : CrateCode\napp_code = all_code (" + " ∷ ".join(entries) + " ∷ [])\n"
            definitions += Path(__file__).with_name("Index.antt.in").read_text()
        template = template.replace("use Rattle.CRATENAME.crate.src", imports)
        output = [template, definitions]
    if local:
        output[0] = output[0].replace("use Rattle." + crate + ".crate.src",
            f"use Rattle.{crate}.crate.src\nuse Rattle.{crate}.mir")
        output.append(local_fragment(records))
    plans = {}

    def lookup(name):
        row = unique([r for r in records if r[0] == "fn" and r[2] == name], name)
        return natural(int(row[1]))

    for title, rule in rules.items():
        if set(rule) != {"root", "operation", "maximum"}:
            raise ValueError("tree proofs require a root, operation and maximum")
        root = rule["root"]
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", title):
            raise ValueError("invalid certificate name")
        if not root.startswith(crate + "::"):
            raise ValueError("expected a single crate")
        owner = lookup(root)
        fn = function_term(root, owner, verdict)
        cap = natural(rule["maximum"])
        op = rule["operation"]
        if verdict and op == "*":
            raise ValueError("verdict proofs require a named operation")
        if op != "*":
            if op not in plans:
                roots = [lookup(r["root"]) for r in rules.values() if r["operation"] == op]
                # Global accounting follows actual dispatch from the entry
                # point. No helper summaries or syntactic call graph needed.
                plans[op] = emit_linked(records, op, [] if all_threads else roots, title, output, verdict)
            prices, plan = plans[op]
            if all_threads:
                output.append(f"""
pub {title}_entry : executable_entry ≡ {owner}
{title}_entry = refl

pub {title}_check : (p : Program) → EntrySurvey {prices}_global {cap} (specialized p)
{title}_check p = grind (pure-bind, root-bind, root-node, conditional_path)

pub {title}_all_threads : ConcurrentNative {prices}_global {cap}
{title}_all_threads = indexed_transfer {prices}_global {cap} {title}_check
""")
                continue
            rate = f"({prices} external)"
            output.append(f"""
-- {root}
pub {title}_tree : (external : ℕ → ℕ) → Checked {rate} {fn} {cap}
{title}_tree external = certify_tree {rate} {fn} {cap} grind

pub {title}_linked : (external : ℕ → ℕ) (p : Program)
    → Table {rate} {plan} p.declarations → Entries (({owner}, {fn}) ∷ {plan}) p
    → Expanded {rate} p {plan} {owner} {cap}
{title}_linked external p = expand_checked {rate} p {plan} {owner} {fn} {cap}
    ({title}_tree external) ({plan}_checked external)

pub {title}_machine : (external : ℕ → ℕ) (p : Program)
    → Table {rate} {plan} p.declarations → Entries (({owner}, {fn}) ∷ {plan}) p
    → MachineBound {rate} {plan} p {owner} {cap}
{title}_machine external p = machine_checked {rate} {plan} p {owner} {fn} {cap}
    ({title}_tree external) ({plan}_checked external)
""")
            if verdict:
                fixed = f"({prices} (λ _. 0))"
                output.append(f"""
pub {title}_prices : Prices {fixed} {plan} (all_code crates).impls
{title}_prices = grind

pub {title}_verdict : (config : CompilationConfig) (foreign : Foreign) (more : List Static)
    → MachineBound {fixed} {plan} (with_statics more (linked_linux config foreign)) {owner} {cap}
{title}_verdict config foreign more =
    {title}_machine (λ _. 0) (with_statics more (linked_linux config foreign))
      (priced_table {fixed} {plan} (all_code crates).impls {title}_prices) grind

pub {title}_seen : (config : CompilationConfig) (foreign : Foreign)
    → SeenBound {fixed} {plan} (linked_linux config foreign) {owner} {cap}
{title}_seen config foreign =
    on_linux {fixed} {plan} (linked_linux config foreign) {owner} {cap} ({title}_verdict config foreign)

pub {title}_native : NativeBound {fixed} {plan} executable_program executable_entry {cap}
{title}_native =
    transfer {fixed} {plan} executable_program executable_entry {cap}
      ({title}_seen executable_program.declarations.limits executable_program.foreign)

pub {title}_concurrent : (ticket : Thread → ℕ → Type 0)
    → ((input : Inputs) → Closed {prices}_global (with_statics (linux_loader.statics input) executable_program) ticket)
    → ticket (new_thread (main_call executable_entry)) {cap} → ConcurrentNative {prices}_global {cap}
{title}_concurrent = concurrent_transfer {prices}_global {cap}
""")
            if local:
                output.append(f"""
pub {title}_prices : (external : ℕ → ℕ) → Prices {rate} {plan} local_code.impls
{title}_prices external = grind

pub {title}_local : (external : ℕ → ℕ) (target : Target) (config : CompilationConfig) →
    Expanded {rate} (local_program target config) {plan} {owner} {cap}
{title}_local external target config =
    {title}_linked external (local_program target config)
      (priced_table {rate} {plan} local_code.impls ({title}_prices external)) grind

pub {title}_local_machine : (external : ℕ → ℕ) (target : Target) (config : CompilationConfig) →
    MachineBound {rate} {plan} (local_program target config) {owner} {cap}
{title}_local_machine external target config =
    {title}_machine external (local_program target config)
      (priced_table {rate} {plan} local_code.impls ({title}_prices external)) grind
""")
            continue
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
    parser.add_argument("--local-link", action="store_true", help="also check a local MIR fragment")
    parser.add_argument("--verdict", action="store_true", help="check against the native verdict's quoted MIR")
    parser.add_argument("--all-threads", action="store_true", help="infer a global bound from the verdict entry")
    parser.add_argument("--dependency", type=Path, action="append", default=[], help="dependency MIR projection")
    args = parser.parse_args()
    if args.all_threads and not args.verdict:
        parser.error("--all-threads requires --verdict")
    if args.dependency and not args.verdict:
        parser.error("--dependency requires --verdict")
    if args.verdict:
        args.tree = True
    if args.local_link and not args.tree:
        parser.error("--local-link requires --tree")
    records = [row.split("\t") for row in args.ir.read_text().splitlines()]
    if args.verdict:
        records = join_crates([records] + [
            [row.split("\t") for row in path.read_text().splitlines()] for path in args.dependency])
    rules = json.loads(args.rules.read_text())
    print(generate_tree(records, rules, args.local_link, args.verdict, args.all_threads) if args.tree else generate(records, rules), end="")
