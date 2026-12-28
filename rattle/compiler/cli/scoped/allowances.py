# SPDX-License-Identifier: Apache-2.0
"""Propose primitive limits from local scoped rows. Every proposal needs proof.

An installed handler may service several operations, each at values chosen
inside another function. Take the union over all its methods, receivers and
arguments. This deliberately forgets argument refinements. Each operation
retains the actual generic implementation's primitive allowance.
"""


def _arity(group):
    # Commas in parenthesized or bracketed arguments are already grouped by
    # the lexer. A bare angle bracket may hide a generic argument list.
    if any(node.text in ("<", ">") for node in group.kids):
        return None
    if not group.kids:
        return 0
    return sum(node.text == "," for node in group.kids) + (group.kids[-1].text != ",")


def _operations(program):
    local = {}
    for i, token in enumerate(program.nodes[:-2]):
        if token.text != "effect" or program.nodes[i + 2].text != "{":
            continue
        name = program.nodes[i + 1].text
        methods = program.nodes[i + 2].kids
        arities = {}
        for j, node in enumerate(methods[:-2]):
            if node.text != "fn":
                continue
            op, params = methods[j + 1].text, methods[j + 2]
            if params.text != "(" or _arity(params) is None:
                break
            # A missing receiver is inserted by the scoped elaborator.
            head = [arg.text for arg in params.kids[:3]]
            receiver = head[:2] == ["&", "self"] or head == ["&", "mut", "self"]
            arities[op] = _arity(params) + (not receiver)
        else:
            if arities and arities.keys() == program.effects.get(name, {}).keys():
                local[name] = arities
    return local


def _some(method, arity):
    args = [f"v{i}" for i in range(arity)]
    term = " ".join([method, "this-call", *args])
    for arg in reversed(args):
        term = f"(at_some _ (λ {arg}. {term}))"
    return term


def add_candidates(program, edits):
    """Add insertions before eligible function bodies in original coordinates."""
    operations = _operations(program)
    for function in program.functions.values():
        size = _arity(function.params)
        if not function.row or function.generic is not None or size is None:
            continue
        if any(node.text in ("effects", "spec") and function.params.end <= node.start < function.body.start
               for node in program.nodes):
            continue
        traits = [program.instances.get(k, k) for k in sorted(function.row)]
        # External metadata describes mutability but lacks operation signatures.
        if any(trait not in operations for trait in traits):
            continue
        # With only shared, nullary methods the actual receiver is already
        # in scope and has exactly the type each method expects. Preserve it.
        exact = [not any(program.effects[t].values()) and set(operations[t].values()) == {1}
                 for t in traits]
        limits = [f"{program.type_prefix}{i}-{trait}.{op}-allows this-call {program.prefix}arg{i}" if exact[i]
                  else _some(f"{program.type_prefix}{i}-{trait}.{op}-allows", count)
                  for i, trait in enumerate(traits)
                  for op, count in sorted(operations[trait].items())]
        binders = " _" * size + "".join(f" {program.prefix}arg{i}" if direct else " _"
                                        for i,direct in enumerate(exact))
        clause = "effects { λ this-call" + binders + ". " + " ∪ ".join(limits) + " }\n"
        pos = function.body.start
        edits[pos] = (pos, clause)
