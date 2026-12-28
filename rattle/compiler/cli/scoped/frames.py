# SPDX-License-Identifier: Apache-2.0
"""Compare structural suspension obligations to native call targets, including poll bodies."""

from collections import Counter, defaultdict
import json

from resolution import check_policy, qualified


def expected_edges(program, plan):
    for _, _, target in plan.calls:
        if target in program.effects:
            yield 'request'
            yield 'poll request'
            yield 'finish request'
        elif program.needs(target):
            name = qualified(program.crate, target)
            yield name
            yield 'poll ' + name
            yield 'finish ' + name
    for scope in plan.scopes:
        for op in scope.arms:
            yield 'new'
            yield 'split'
            yield 'relay' if op in scope.forwarded else 'handle'
        if not scope.residual():
            yield 'run'
        yield from expected_edges(program, scope.inside)
        for arm in scope.exits.values():
            yield from expected_edges(program, arm.plan)


def read_mir(file):
    functions, arguments, implementations, slots, calls = {}, defaultdict(dict), {}, {}, []
    with file.open() as lines:
        for line in lines:
            tag, *fields = line.rstrip('\n').split('\t')
            if tag == 'fn':
                key, name = fields
                if name in functions:
                    raise ValueError(f'duplicate function {name}')
                functions[name] = key
            elif tag == 'arg':
                key, index, label = fields
                if label.startswith('rattle_scope_arg'):
                    arguments[key][label] = int(index)
            elif tag == 'impl':
                key, op = fields
                implementations[key] = op
            elif tag == 'op':
                name, trait, slot = fields
                slots[name] = int(trait), int(slot)
            elif tag == 'flow':
                key, _, instruction = fields
                words = instruction.split()
                if words[0] in ('call', 'request'):
                    calls.append((key, words[0], words[2]))
    return functions, arguments, implementations, slots, calls


def register(targets, key, name):
    if key in targets and targets[key] != name:
        raise ValueError(f'conflicting frame identity for {name}')
    targets[key] = name


def future(targets, functions, path, label):
    frame = {}
    for role, suffix in [('', ''), ('poll ', '::future::impl-Future::poll'),
                         ('finish ', '::future::impl-Future::finish')]:
        key = functions.get(path + suffix)
        if key is None:
            raise ValueError(f'missing {role or "constructor "}{path}')
        register(targets, key, role + label)
        frame[role.strip() or 'constructor'] = int(key)
    return frame


def runtime(functions):
    targets = {}
    for stem, method in [('Channel','new'),('Channel','split'),('Handler','handle'),
                         ('Handler','relay'),('Port','request')]:
        matches = [name for name in functions if name.startswith('resumable::impl-' + stem + '-')
                   and name.endswith('::' + method)]
        if len(matches) != 1:
            raise ValueError(f'expected one runtime {stem}.{method}')
        if method == 'request':
            future(targets, functions, matches[0], method)
        else:
            register(targets, functions[matches[0]], method)
    register(targets, functions['resumable::run'], 'run')
    return targets


def check_frames(program, file, targets, known):
    functions, arguments, implementations, slots, calls = read_mir(file)
    suspended, direct = program.suspended, program.direct
    crate = suspended.crate
    frames = {}
    expected, observed = Counter(), Counter()
    for name, fn in suspended.functions.items():
        path = f'{crate}::{name}'
        if fn.plan.row:
            frame = future(targets, functions, path, path)
            parameters = arguments[functions[path]]
            labels = [f'rattle_scope_arg{i}' for i in range(len(fn.plan.row))]
            if sorted(parameters, key=parameters.get) != labels:
                raise ValueError(f'{path}: suspended port ABI disagrees with MIR')
            frame['ports'] = {op:parameters[label] for op,label in zip(sorted(fn.plan.row), labels)}
            frames[path] = frame
        for edge in expected_edges(suspended, fn.plan):
            expected[path, edge] += 1

    operations = {}
    for effect, methods in direct.effects.items():
        for method in methods:
            op = qualified(crate, effect) + '::' + method
            if op not in slots and '::' in effect and not effect.startswith('crate::'):
                continue
            if op not in slots or known.setdefault(op, slots[op]) != slots[op]:
                raise ValueError(f'{crate}: direct operation identity mismatch for {op}')
            operations[op] = slots[op]
    for fn in direct.functions.values():
        for site in fn.sites:
            if site.operation:
                op = qualified(crate, direct.instances.get(site.target, site.target)) + '::' + site.operation
                expected[qualified(crate,fn.name), 'direct ' + op] += 1

    # Nested async blocks, poll methods and answer closures belong to their
    # enclosing free function. The projection does not expose frame offsets.
    owners = {key: '::'.join(name.split('::')[:2]) for name,key in functions.items()}
    for owner, kind, key in calls:
        path = owners[owner]
        if path.removeprefix(crate+'::') not in suspended.functions:
            continue
        if kind == 'call' and key in targets:
            observed[path, targets[key]] += 1
        op = key if kind == 'request' else implementations.get(key)
        if op in operations:
            observed[path, 'direct ' + op] += 1
    if expected != observed:
        raise ValueError(f'{crate}: suspension routes disagree with MIR; '
                         f'missing {dict(expected-observed)}, extra {dict(observed-expected)}')
    return dict(crate=crate, frames=frames, direct_operations=operations,
                edges=[dict(caller=f, target=t, sites=n) for (f,t),n in sorted(expected.items())])


def audit(stage, programs, projections, policy=None):
    targets = runtime(read_mir(projections[0])[0])
    known = {}
    for program, file in zip(programs, projections[1:], strict=True):
        report = check_frames(program, file, targets, known)
        path = stage/program.direct.crate/'frames.json'
        path.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    check_policy(policy, known)
