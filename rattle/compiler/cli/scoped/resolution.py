# SPDX-License-Identifier: Apache-2.0
"""Cross-check direct operation identities against the compiler's MIR projection."""

from collections import Counter, defaultdict
import json
import re
from pathlib import Path
import subprocess

from lower import Forward


EXTRACTOR = Path('bazel-bin/compiler/cli/requests/requests')


def extract(root, common, source, output, *, coroutines=False):
    options = ['--coroutines', output.with_suffix('.frames')] if coroutines else []
    subprocess.run([EXTRACTOR, *options, 'mir', *common, '--output', output, source],
                   cwd=root, check=True)


def qualified(crate, name):
    if name.startswith('crate::'):
        return crate + name[5:]
    return name if '::' in name else f'{crate}::{name}'


def validate(program, lines, known, exports):
    """Compare static request sites, not the number of dynamic invocations."""
    crate = program.crate
    slots, paths, methods, functions = {}, {}, {}, {}
    arguments = defaultdict(dict)
    calls = []
    copies = {}
    owners = {}
    for line in lines:
        tag, *data = line.rstrip('\n').split('\t')
        if tag == 'op':
            path, trait, slot = data
            key = int(trait), int(slot)
            if (path in slots and slots[path] != key) or (key in paths and paths[key] != path):
                raise ValueError(f'ambiguous operation identity for {path}')
            slots[path] = key
            paths[key] = path
        elif tag == 'impl':
            target, path = data
            if target in methods and methods[target] != path:
                raise ValueError(f'conflicting implementation identity for {target}')
            methods[target] = path
        elif tag == 'fn':
            target, path = data
            if target in functions or path in owners:
                raise ValueError(f'ambiguous function identity for {path}')
            functions[target] = path
            owners[path] = target
        elif tag == 'arg':
            owner, index, label = data
            if label.startswith(program.prefix + 'arg'):
                if label in arguments[owner]:
                    raise ValueError(f'duplicate handler parameter in {owner}')
                arguments[owner][label] = int(index)
        elif tag == 'flow':
            owner, body, instruction = data
            words = instruction.split()
            # Within one straight-line body follow ordinary copies and
            # compiler-inserted reborrows. Never infer across control joins.
            if words[0] == 'body':
                copies.clear()
            elif words[0] == 'set' and len(words) == 3:
                copies[words[1]] = copies.get(words[2], words[2])
            elif words[0] in ('call', 'request'):
                args = [copies.get(arg, arg) for arg in words[3:]]
                calls.append((owner, words[0], words[2], args))
                copies.pop(words[1], None)
            elif words[0] in ('kill', 'set'):
                copies.pop(words[1], None)
            else:
                copies.clear()

    declared = {}
    for typ, ops in program.effects.items():
        for op in ops:
            path = qualified(crate, typ) + '::' + op
            if path not in slots:
                if '::' in typ and not typ.startswith('crate::'):
                    # An interface can hide a dependency's private items.
                    continue
                raise ValueError(f'missing operation in MIR: {path}')
            key = slots[path]
            if path in known and known[path] != key:
                raise ValueError(f'{crate}: imported operation changed identity: {path}')
            declared[path] = key

    parameters = {}
    expected = Counter()
    forwarded = Counter()
    callbacks = defaultdict(list)
    sites = []
    for fn in program.functions.values():
        name = qualified(crate, fn.name)
        owner = owners.get(name)
        if fn.row:
            labels = [program.prefix + 'arg' + str(i) for i in range(len(fn.row))]
            actual = arguments.get(owner, {})
            if sorted(actual, key=actual.get) != labels or len(set(actual.values())) != len(labels):
                raise ValueError(f'{name}: handler parameter order disagrees with MIR')
            parameters[name] = {qualified(crate, instance): actual[label]
                                for label, instance in zip(labels, sorted(fn.row))}
            if owner in exports:
                raise ValueError(f'{name}: duplicate scoped caller identity')
            exports[owner] = name, len(labels)

        def source_arg(instance, bindings):
            binding = bindings.get(instance)
            if isinstance(binding, Forward):
                instance = binding.instance
            elif binding is not None:
                return None
            return parameters[name][qualified(crate, instance)]

        for site in fn.sites:
            if not site.operation:
                row = program.needs(site)
                if row and site.callback_end is not None:
                    callbacks[name].append((site.node.start, qualified(crate, site.target)))
                elif row:
                    order = row if site.target in program.external else sorted(row)
                    route = tuple(source_arg(key, site.env) for key in order)
                    forwarded[name,qualified(crate, site.target),route] += 1
                continue
            instance = site.target
            typ = program.instances.get(instance, instance)
            path = qualified(crate, typ) + '::' + site.operation
            if path not in declared or owner is None:
                raise ValueError(f'{name}: missing MIR identity for {path}')
            expected[name, path, source_arg(instance, site.env)] += 1
            sites.append(dict(caller=name, caller_id=int(owner), offset=site.node.start,
                              instance=qualified(crate, instance), operation=path,
                              parameter=source_arg(instance, site.env), arguments=program.arguments.get(instance, [])))

    observed = Counter()
    direct = {qualified(crate, fn) for fn in program.functions}
    actual_routes = Counter()
    captures = defaultdict(dict)
    inputs = {name: {f'v{index}': index for index in row.values()}
              for name, row in parameters.items()}
    for owner, kind, target, args in calls:
        name = functions.get(owner)
        if name is None:
            raise ValueError(f'unknown MIR caller {owner}')
        if name not in direct:
            # The MIR projection resolves closure methods, but erases the
            # fields holding their captured references. Check the target
            # and order of generated adapters without guessing their loans.
            match = re.fullmatch(r'(.+)::closure-(\d+)::(Fn(?:Mut|Once)?)::call(?:_mut|_once)?', name)
            if match and match[1] in direct and kind == 'call' and target in exports:
                parent, ordinal, mode = match.groups()
                if int(ordinal) in captures[parent]:
                    raise ValueError(f'{name}: expected one scoped call per adapter')
                captures[parent][int(ordinal)] = (exports[target][0], mode)
            continue
        hidden = inputs.get(name, {})
        if kind == 'call' and target in exports:
            destination, count = exports[target]
            actual_routes[name, destination, tuple(hidden.get(a) for a in args[-count:])] += 1
        path = target if kind == 'request' else methods.get(target)
        if path not in declared:
            continue
        if not args:
            raise ValueError(f'missing receiver in {name}')
        observed[name, path, hidden.get(args[0])] += 1
    adapters = []
    for parent in sorted(callbacks.keys() | captures.keys()):
        source = sorted(callbacks[parent])
        native = sorted(captures[parent].items())
        if [dest for _, dest in source] != [dest for _, (dest, _) in native]:
            raise ValueError(f'{parent}: callback routes disagree with MIR')
        for (offset, target), (ordinal, (_, mode)) in zip(source, native, strict=True):
            adapters.append(dict(caller=parent, target=target, offset=offset,
                                 closure=ordinal, access=mode))
    if forwarded != actual_routes:
        raise ValueError(f'{crate}: scoped call routes disagree with MIR; '
                         f'missing {dict(forwarded-actual_routes)}, extra {dict(actual_routes-forwarded)}')
    if expected != observed:
        raise ValueError(f'{crate}: scoped requests disagree with MIR; '
                         f'missing {dict(expected-observed)}, extra {dict(observed-expected)}')
    known.update(declared)
    routes = [dict(caller=caller, target=destination, forwarded_parameters=list(route), sites=count)
              for (caller, destination, route), count in forwarded.items()]
    return dict(crate=crate, routes=routes, callbacks=adapters, operations={p:dict(trait=t, slot=s) for p,(t,s) in declared.items()},
                handler_parameters=parameters, sites=sites)


def audit(stage, programs, projections, policy=None):
    known, exports = {}, {}
    for program, file in zip(programs, projections, strict=True):
        with file.open() as lines:
            result = validate(program, lines, known, exports)
        (stage/program.crate/'resolved.json').write_text(json.dumps(result, indent=2, sort_keys=True)+'\n')
    check_policy(policy, known)


def check_policy(policy, known):
    if policy:
        for path, op in policy['operations'].items():
            if path in known and known[path] != (op['trait'], op['slot']):
                raise ValueError(f'policy operation changed identity: {path}')
