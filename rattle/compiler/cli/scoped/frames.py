# SPDX-License-Identifier: Apache-2.0
"""Compare structural suspension obligations to native call targets, including poll bodies."""

from collections import Counter, defaultdict
from dataclasses import asdict
import json
import re
from pathlib import Path

from resolution import check_policy, extract, qualified


def terminal(program, target):
    # A transparent constructor returns a child's future. The caller polls
    # and finishes the concrete child, even through a chain of forwarders.
    while target in program.functions and program.functions[target].elided:
        target = program.functions[target].plan.calls[0][2]
    return program.request_method(target) if target in program.effects else qualified(program.crate, target)


def expected_edges(program, plan, *, elided=False):
    for site, _, target in plan.calls:
        if not program.needs(target):
            continue
        yield program.request_method(target) if target in program.effects else qualified(program.crate, target)
        if elided:
            continue
        if site.start in program.boxed:
            yield 'Box::pin'
            name = 'PinBox'
        else:
            name = terminal(program, target)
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
                         ('Handler','relay'),('Port','request'),('Port','request_counted')]:
        matches = [name for name in functions if name.startswith('resumable::impl-' + stem + '-')
                   and name.endswith('::' + method)]
        if len(matches) != 1:
            raise ValueError(f'expected one runtime {stem}.{method}')
        if stem == 'Port':
            future(targets, functions, matches[0], method)
        else:
            register(targets, functions[matches[0]], method)
    register(targets, functions['resumable::run'], 'run')
    return targets


def check_frames(program, file, targets, known):
    functions, arguments, implementations, slots, calls = read_mir(file)
    suspended, direct = program.suspended, program.direct
    crate = suspended.crate
    frames, elided = {}, {}
    expected, observed = Counter(), Counter()
    for name, fn in suspended.functions.items():
        path = f'{crate}::{name}'
        if fn.plan.row:
            if fn.elided:
                if path not in functions or any(k.startswith(path + '::future::') for k in functions):
                    raise ValueError(f'{path}: expected a forwarder without a coroutine frame')
                register(targets, functions[path], path)
                frame = dict(constructor=int(functions[path]),
                             child=terminal(suspended, fn.plan.calls[0][2]))
                elided[path] = frame
            else:
                frame = future(targets, functions, path, path)
                frames[path] = frame
            parameters = arguments[functions[path]]
            labels = [f'rattle_scope_arg{i}' for i in range(len(fn.plan.row))]
            if sorted(parameters, key=parameters.get) != labels:
                raise ValueError(f'{path}: suspended port ABI disagrees with MIR')
            frame['ports'] = {op:parameters[label] for op,label in zip(sorted(fn.plan.row), labels)}
        for edge in expected_edges(suspended, fn.plan, elided=fn.elided):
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
    return dict(crate=crate, frames=frames, elided=elided, direct_operations=operations,
                edges=[dict(caller=f, target=t, sites=n) for (f,t),n in sorted(expected.items())])


def closure_owner(rows, caller, names, root, offset):
    """Check a synchronous closure's *definition*, independent of its invocation."""
    owners = rows.get('closure_owner', [])
    if len(owners) != 1:
        raise ValueError(f'missing or duplicate closure owner at {offset}')
    owner, lo, hi, start, end, path, shared, mutable, once = owners[0]
    lo, hi, start, end = map(int, (lo, hi, start, end))
    methods = [(shared, 'Fn::call'), (mutable, 'FnMut::call_mut'), (once, 'FnOnce::call_once')]
    # The compiler reports both native spans before macro origin tracing.
    # On an unexpanded item, the constructor interval is the emitted one.
    if (not 0 <= lo <= start < end <= hi or (lo, hi) == (start, end)
            or (rows['frame'][0][4] == 'source'
                and (start, end) != tuple(map(int, rows['creation'][0][2:])))
            or not re.fullmatch(re.escape(names[int(root)]) + r'::closure-\d+', path)
            or (caller, names.get(int(caller))) not in
                [(method, f'{path}::{suffix}') for method, suffix in methods]):
        raise ValueError(f'wrong lexical closure owner at {offset}')
    return dict(struct=int(owner), path=path, native_start=lo, native_end=hi,
                block_start=start, block_end=end)


def check_delimiters(sites, records, calls, names):
    """Each handle body is one async block constructed in its parent.

    A partial handler's own .await is in the parent, even though the
    installed handler is active while it polls the child. Use actual
    constructor edges, not closure ordinals or source traversal order.
    """
    polls = {str(rows['frame'][0][1]): str(creator) for creator, rows in records.items()}
    parents = defaultdict(list)
    for caller, kind, target in calls:
        if kind == 'call':
            parents[target].append(caller)

    # A closure boundary ends the dynamic call chain. Lexical membership
    # remains independently checkable from typed constructor intervals,
    # including outer handlers shadowed by a closure-local installation.
    intervals = defaultdict(list)
    for rows in records.values():
        for _, _, lo, hi in rows.get('creation', []):
            intervals[rows['frame'][0][0]].append((int(lo), int(hi)))
    invoked = {(site['emitted_start'], site['emitted_end']):site
               for site in sites if site['kind'] == 'invoke'}
    witnessed = set()
    blocks, scopes, closures, creations = {}, {}, {}, {}
    points = set()
    for site in sites:
        root = str(site['root'])
        ctor = str(site['constructor'])
        active = site['handlers'][1:] if site['kind'] == 'scope' else site['handlers']
        if 'moved' in site:
            # Only a unique, direct FnOnce invocation in a poll transports
            # a moved port. Match both user-written spans before ascending.
            moved = site['moved']
            rows = records[int(ctor)]
            if len(parents[ctor]) != 1 or len(rows.get('creation', [])) != 1:
                raise ValueError('missing or ambiguous moved future constructor')
            method, = parents[ctor]
            parent, point, lo, hi = map(int, rows['creation'][0])
            owner = closure_owner(rows, method, names, root, site['offset'])
            if (not names[int(method)].endswith('::FnOnce::call_once') or parent != int(method)
                    or rows['frame'][0][4] != 'source' or point < 0
                    or (lo, hi) != (moved['start'], moved['end'])
                    or (owner['native_start'], owner['native_end']) != (moved['closure'], hi)
                    or len(parents[method]) != 1 or parents[method][0] not in polls):
                raise ValueError('expected an exact moved FnOnce block called directly by its parent poll')
            caller, = parents[method]
            if 'invoke' in moved:
                span = tuple(moved['invoke'])
                outer = invoked.get(span)
                if (not outer or outer['handlers'] != active or outer['root'] != site['root']
                        or str(outer['poll']) != caller or not span[0] < moved['closure'] < hi < span[1]):
                    raise ValueError('wrong handler frame for moved invocation')
                witnessed.add(span)
            ctor = polls[caller]
        for handler in active:
            offset = handler['offset']
            if (ctor == root or len(parents[ctor]) != 1
                    or blocks.setdefault(offset, ctor) != ctor
                    or scopes.setdefault(ctor, offset) != offset):
                raise ValueError(f'wrong handler frame for {site["function"]} at {offset}')
            caller, = parents[ctor]
            if offset not in creations:
                rows = records[int(ctor)].get('creation', [])
                if len(rows) != 1:
                    raise ValueError(f'missing or duplicate handler creation at {offset}')
                parent, point, lo, hi = map(int, rows[0])
                if (point < 0 or (parent, point) in points or polls.get(caller, caller) != str(parent)
                        or (lo, hi) != (handler['emitted_start'], handler['emitted_end'])):
                    raise ValueError(f'wrong handler frame creation at {offset}')
                points.add((parent, point))
                creations[offset] = dict(parent=parent, point=point, emitted_start=lo, emitted_end=hi)
            # A closure can escape or run repeatedly. Its method owns
            # this block but has no statically determined calling stack.
            rows = records[int(ctor)]
            if rows.get('closure_owner') or (caller not in polls and caller != root):
                closures[offset] = closure_owner(rows, caller, names, root, offset)
                break
            ctor = polls.get(caller, caller)
        else:
            if ctor != root:
                raise ValueError(f'wrong delimiter ancestry at {site["function"]}:{site["offset"]}')

    if witnessed != invoked.keys():
        raise ValueError('moved invocation without a typed child')
    for site in sites:
        lexical = sorted(((lo, hi) for lo, hi in intervals[str(site['root'])]
                          if lo < site['emitted_start'] and site['emitted_end'] < hi), reverse=True)
        handlers = site['handlers'][1:] if site['kind'] == 'scope' else site['handlers']
        expected = [(h['emitted_start'], h['emitted_end']) for h in handlers]
        if 'moved' in site:
            expected.insert(0, (site['moved']['start'], site['moved']['end']))
        if lexical != expected:
            raise ValueError('wrong lexical handler frame ancestry')
        if site['kind'] == 'scope':
            child = blocks.get(site['offset'])
            if child is None or parents[child] != [str(site['poll'])]:
                raise ValueError(f'wrong partial handler parent at {site["offset"]}')

    return [dict(offset=offset, constructor=int(ctor), caller=int(parents[ctor][0]),
                 closure_boundary=offset in closures, creation=creations[offset],
                 closure_owner=closures.get(offset))
            for offset, ctor in sorted(blocks.items())]


def allocation(stage, targets):
    """Resolve the exact allocation shim and its Future impl from alloc MIR."""
    root = Path(__file__).resolve().parents[3]
    projection = stage / 'alloc-frames.ir'
    args = ['--crate-name', 'alloc', '--threads', '1', '--library-crates', 'core,os,access,global,alloc']
    for name in ('core', 'os', 'access', 'global'):
        base = f'bazel-bin/library/{name}/{name}'
        args.extend(['--interface', base+'.rti', '--codegen-interface', base+'.rtc'])
    extract(root, args, root/'library/alloc/src/lib.rt', projection)
    functions = read_mir(projection)[0]
    projection.unlink()
    for key, label in [('impl-Box-T::pin', 'Box::pin'),
                       ('impl-Future-for-PinBox-F::poll', 'poll PinBox'),
                       ('impl-Future-for-PinBox-F::finish', 'finish PinBox')]:
        name = 'alloc::pin::' + key
        if name not in functions:
            raise ValueError(f'missing allocation target {name}')
        register(targets, functions[name], label)


def audit(stage, programs, projections, policy=None):
    import await_spans
    import frame_binding
    targets = runtime(read_mir(projections[0])[0])
    if any(program.suspended.boxed for program in programs):
        allocation(stage, targets)
    known = {}
    for program, file in zip(programs, projections[1:], strict=True):
        report = check_frames(program, file, targets, known)
        records = frame_binding.frames(file.with_suffix('.frames').read_text())
        functions, _, _, _, calls = read_mir(file)
        names = {int(key): name for name, key in functions.items()}
        plans = frame_binding.checked_frames(records, names)
        report['awaits'] = await_spans.bind(program, records, names)
        report['delimiters'] = check_delimiters(report['awaits'], records, calls, names)
        report['plans'] = {str(poll): dict(asdict(frame), completed=frame.completed)
                           for poll, frame in plans.items()}
        path = stage/program.direct.crate/'frames.json'
        path.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    check_policy(policy, known)
