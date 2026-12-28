# SPDX-License-Identifier: Apache-2.0
"""Propose primitive limits from local scoped rows. Every proposal needs proof.

Direct calls through shared parameters can keep the actual argument.
For indirect calls a handler may service multiple operations at values
chosen inside another function. Quantify over those receivers and arguments.
The native proof checks every proposal including implicit drops.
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


def _fields(group):
    fields = []
    field = []
    for node in group.kids:
        if node.text == ',':
            fields.append(field)
            field = []
        else:
            field.append(node.text)
    if field:
        fields.append(field)
    return fields


def _project_calls(program, function, operations):
    """Keep actual receivers and scalar arguments on direct shared calls."""
    from lower import PRIMITIVES
    if not function.sites or not all(site.operation and not site.env for site in function.sites):
        return None
    if any(function.row.values()):
        return None
    tails = program.tails.get(function.name, {})
    if function.generic is not None and not tails:
        return None
    names, callbacks, scalars = [], {}, set()
    for index, param in enumerate(_fields(function.params)):
        if len(param) < 3 or param[1] != ':' or param[0] in names:
            return None
        name = param[0]
        names.append(name)
        if len(param) == 3 and param[2] in PRIMITIVES:
            scalars.add(name)
        elif len(param) == 4 and param[2] == '&' and tails.get(str(index)) == 'Fn':
            callbacks[name] = param[3]
        else:
            return None

    def actual(args):
        values = _fields(args)
        if any(len(v) != 1 or v[0] not in scalars for v in values):
            return None
        return [v[0] for v in values]

    limits = []
    for callback, args in function.invokes:
        values = actual(args)
        if callback not in callbacks or values is None or len(values) > 1:
            return None
        arg = values[0] if values else 'tt'
        limits.append(f'{callbacks[callback]}-Fn.call-allows this-call {callback} {arg}')
    ports = {}
    indices = {key: i for i, key in enumerate(sorted(function.row))}
    for key, i in indices.items():
        ports[key] = f'{program.prefix}arg{i}'
        names.append(ports[key])
    for site in function.sites:
        trait = program.instances.get(site.target, site.target)
        values = actual(site.args)
        if values is None or operations[trait][site.operation] != 1 + len(values):
            return None
        i = indices[site.target]
        method = f'{program.type_prefix}{i}-{trait}.{site.operation}-allows'
        limits.append(' '.join([method, 'this-call', ports[site.target], *values]))
    return ' '.join(names), list(dict.fromkeys(limits))


def add_candidates(program, edits):
    """Add insertions before eligible function bodies in original coordinates."""
    operations = _operations(program)
    for function in program.functions.values():
        size = _arity(function.params)
        if not function.row or size is None:
            continue
        if any(node.text in ("effects", "spec") and function.params.end <= node.start < function.body.start
               for node in program.nodes):
            continue
        traits = [program.instances.get(k, k) for k in sorted(function.row)]
        # External metadata describes mutability but lacks operation signatures.
        if any(trait not in operations for trait in traits):
            continue
        projected = _project_calls(program, function, operations)
        if projected:
            binders, limits = projected
            clause = "effects { λ this-call " + binders + ". " + " ∪ ".join(limits) + " }\n"
            pos = function.body.start
            edits[pos] = (pos, clause)
            continue
        if function.generic is not None:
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


def explain(program):
    """A missing scoped candidate says nothing about the native default."""
    edits = {}
    add_candidates(program, edits)
    report = {}
    for name, function in program.functions.items():
        position = function.body.start
        line = program.source.count('\n', 0, position) + 1
        if position in edits:
            entry = dict(kind='candidate', clause=edits[position][1].strip())
        elif any(node.text in ('effects', 'spec') and function.params.end <= node.start < position
                 for node in program.nodes):
            entry = dict(kind='explicit')
        else:
            entry = dict(kind='unknown')
        report[name] = dict(entry, line=line, handlers=function.row,
                            callbacks=program.tails.get(name, {}))
    return report
