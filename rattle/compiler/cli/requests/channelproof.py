# SPDX-License-Identifier: Apache-2.0
"""Check split, capture and handler operands on the linked coroutine bodies."""
from collections import defaultdict
from pathlib import Path
import re

from routeproof import lookup, qualified


POLL = '::future::impl-Future::poll'


def closure_roots(routes, functions, names, events, typed_owners):
    """Locate independent, closed channel trees built in ordinary closures.

    Walk constructor edges from each typed poll up to its outermost split.
    Never follow calls to an ordinary closure or infer its invocation order.
    """
    parents = defaultdict(list)
    for caller, body in events.items():
        for kind, key, _ in body:
            if kind == 'call' and names.get(key, '').endswith('::async-block'):
                parents[functions[names[key] + POLL]].append(caller)

    roots = {}
    for index, owner in typed_owners.items():
        route = routes[index]
        stack = route['frames'][:-1]
        if not stack:
            continue
        root = qualified(route['crate'], route['function'])
        method = re.escape(root) + r'::closure-\d+::(Fn::call|FnMut::call_mut|FnOnce::call_once)'
        local = []
        for frame in stack:
            if re.fullmatch(method, names[owner]):
                break
            local.append(tuple(label for _, _, label in frame))
            if len(parents[owner]) != 1:
                raise ValueError(f'no unique channel constructor in {root} for {route["key"]}')
            owner, = parents[owner]
        if owner != functions.get(root + POLL, functions[root]) and not re.fullmatch(method, names[owner]):
            raise ValueError(f'unexpected channel constructor owner in {root}')
        # Relay uses have no await of their own. Record the entire
        # subchain up to the closure so they use the same boundary.
        for depth, labels in enumerate(reversed(local), 1):
            if roots.setdefault((root, labels), (owner, depth)) != (owner, depth):
                raise ValueError(f'inconsistent channel tree in {root}')
    return roots


def moved_calls(routes, names, functions, events, typed_owners):
    """Find a unique direct call of a moved closure, then its async constructor."""
    owners, moved = dict(typed_owners), {}
    if not any(r.get('moved') for r in routes):
        return owners, moved
    calls = defaultdict(list)
    for caller, body in events.items():
        for ordinal, (kind, key, _) in enumerate(body):
            if kind == 'call':
                calls[key].append((caller, ordinal))
    for index, route in enumerate(routes):
        if not route.get('moved'):
            continue
        if index not in owners or len(route['frames']) < 2:
            raise ValueError('missing handler or typed poll for moved closure')
        child = owners[index]
        ctor = functions[names[child].removesuffix(POLL)]
        if len(calls[ctor]) != 1:
            raise ValueError('expected a unique moved future constructor')
        method, build = calls[ctor][0]
        root = qualified(route['crate'], route['function'])
        if (not re.fullmatch(re.escape(root) + r'::closure-\d+::FnOnce::call_once', names[method])
                or len(calls[method]) != 1):
            raise ValueError('expected a unique direct FnOnce call')
        parent, invocation = calls[method][0]
        if not names[parent].endswith(POLL):
            raise ValueError('moved port requires a parent poll')
        # A route cannot relabel an awaited child as an unpolled one to
        # suppress its linked poll/finish obligation.
        finish = functions[names[child].removesuffix('::poll') + '::finish']
        expected = [parent] if 'invoke' in route['moved'] else []
        for target in (child, finish):
            if [caller for caller, _ in calls[target]] != expected:
                raise ValueError('moved future polling disagrees with source invocation')
        owners[index] = parent
        moved[index] = child, method, ctor, invocation, build
    return owners, moved


def checks(rows, routes, events, typed_owners=None, typed=None):
    # Each generated async block corresponds to one nonempty handler
    # frame. A use nested inside it also supplies all its ancestors.
    functions = {row[2]: row[1] for row in rows if row[0] == 'fn'}
    names = {key: name for name, key in functions.items()}
    typed_owners, moved = moved_calls(routes, names, functions, events, typed_owners or {})
    roots = closure_roots(routes, functions, names, events, typed_owners) if typed_owners else {}
    traced = set()
    scopes = defaultdict(dict)
    uses = defaultdict(list)
    for index, route in enumerate(routes):
        if not route.get('suspension'):
            continue
        root = qualified(route['crate'], route['function'])
        default = functions.get(root + POLL, functions[root])
        first = default
        stack = route['frames'][:-1]
        if stack:
            inner = tuple(local for _, _, local in stack[0])
            first, depth = roots.get((root, inner), (default, len(stack)))
            if first != default:
                # Source lookup still sees the entire lexical stack.
                # Linked evidence starts with no known captured endpoints.
                stack = stack[:depth]
                if route['receiver'] not in {local for frame in stack for _, _, local in frame}:
                    raise ValueError(f'cannot certify a port captured across an ordinary closure in {root}')
        parent = None
        for frame in reversed(stack):
            ports = tuple(local for _, _, local in frame)
            if scopes[root, first].setdefault(ports, parent) != parent:
                raise ValueError('inconsistent enclosing handler')
            parent = ports
        uses[first, parent].append((index, route))
    if not scopes:
        return ''
    parameters = defaultdict(dict)
    for row in rows:
        if row[0] == 'arg':
            parameters[row[1]][row[3]] = int(row[2])

    def runtime(stem, method):
        result, = [key for name, key in functions.items()
                   if name.startswith(f'resumable::impl-{stem}-') and name.endswith('::'+method)]
        return result

    split = runtime('Channel', 'split')
    handle = runtime('Handler', 'handle')
    relay = runtime('Handler', 'relay')
    proof = [Path(__file__).with_name('Channels.antt.in').read_text()]

    if any('invoke' in route.get('moved', {}) for route in routes):
        proof.append(Path(__file__).with_name('Moved.antt.in').read_text())

    def trace(owner, expression):
        proof.append(f'abbrev pub wiring_{owner} : List (List ChannelValue)\nwiring_{owner} = {expression}\n')

    def call(owner, site, slot):
        return f'(channel_call wiring_{owner} {site} {slot})'

    for (root, first), parents in scopes.items():
        poll = names[first] == root + POLL
        mode = 'channel_poll_root' if poll else 'channel_root'
        ctor_arg = f'(executable_program.functions {functions[root]}) ' if poll else ''
        trace(first, f'{mode} {first} {split} {ctor_arg}(executable_program.functions {first})')
        owners = {None: first}
        bindings = {}
        # Iterating parents before their children also makes each generated
        # trace depend only on a previously declared capture.
        for parent in [None, *parents]:
            owner = owners[parent]
            targets = [(n, key) for n, (kind, key, _) in enumerate(events[owner]) if kind == 'call']
            starts = [n for n, key in targets if key == split]
            handlers = [n for n, key in targets if key in (handle, relay)]
            children = [(n, key) for n, key in targets if names.get(key, '').endswith('::async-block')]
            frames = [f for f, outer in parents.items() if outer == parent]
            labels = [label for frame in frames for label in frame]
            if len(children) != len(frames) or len(starts) != len(labels) or len(handlers) != len(labels):
                raise ValueError(f'incomplete channel wiring in {names[owner]}')
            for label, start, end in zip(labels, starts, handlers):
                bindings[label] = owner, call(owner, start, 0), call(owner, end, 1)
            for frame, (ordinal, ctor) in zip(frames, children):
                child = functions[names[ctor] + POLL]
                owners[frame] = child
                trace(child, f'channel_child {child} {split} (executable_program.functions {ctor}) '
                             f'(executable_program.functions {child}) {call(owner, ordinal, 1)}')

            sites = {}
            cursors = defaultdict(int)
            for index, route in sorted(uses[first, parent], key=lambda p: p[1]['call_end'] or p[1]['offset']):
                if typed_owners and index in typed_owners and typed_owners[index] != owner:
                    raise ValueError('handler operand is used outside its typed poll')
                body, body_targets = owner, targets
                if index in moved:
                    body, method, ctor, invocation, build = moved[index]
                    if body not in traced:
                        trace(method, f'channel_once {method} {split} (executable_program.functions {method}) '
                                      f'{call(owner, invocation, 1)}')
                        trace(body, f'channel_child {body} {split} (executable_program.functions {ctor}) '
                                    f'(executable_program.functions {body}) {call(method, build, 1)}')
                        if 'invoke' in route['moved']:
                            span = route['moved']['invoke']
                            labels = [s.label for s in typed[int(owner)].sites if list(s.span) == span]
                            if len(labels) != 1:
                                raise ValueError('no unique moved invocation label in the parent poll')
                            finish = typed[int(body)].finish
                            proof.append(f'pub moved_{body} : moved_labels (executable_program.functions {owner}) '
                                         f'{method} {body} {finish} ≡ ({labels[0]} ∷ [])\nmoved_{body} = refl\n')
                        traced.add(body)
                    body_targets = [(n, k) for n, (kind, k, _) in enumerate(events[body]) if kind == 'call']
                slot = route['slot']
                if slot == 0:
                    target = runtime('Port', route['method'])
                elif slot == 2:
                    target = relay
                else:
                    target = functions[qualified(route['crate'], route['target'])]
                site = route['offset'], route['method'], route['key'] if slot == 2 else None
                if site not in sites:
                    cursor = cursors[body]
                    while cursor < len(body_targets) and body_targets[cursor][1] != target:
                        cursor += 1
                    if cursor == len(body_targets):
                        raise ValueError(f"missing channel use for {route['key']} in {names[owner]}")
                    sites[site] = body_targets[cursor][0]
                    cursors[body] = cursor + 1
                ordinal = sites[site]
                args = events[body][ordinal][2]
                position = slot if slot >= 0 else len(args) + slot
                if not 0 <= position < len(args):
                    raise ValueError('missing channel argument')
                if route.get('parameter_use'):
                    continue  # already checked by portproof
                if not route['receiver'].endswith('_borrow'):
                    args_by_name = parameters[functions[root]]
                    if route['receiver'] not in args_by_name:
                        raise ValueError('missing outer port parameter')
                    term, _ = lookup(route, args_by_name)
                    name = f'channel_input_{index}'
                    proof.append(f'pub {name} : incoming_end {call(body, ordinal, position+1)} '
                                 f'≡ {term}\n{name} = refl\n')
                    continue
                installer, source, sink = bindings[route['receiver']]
                if not poll and names[first] != root:
                    proof.append(f'pub closure_local_{index} : local_send {installer} '
                                 f'{call(body, ordinal, position+1)} ≡ true\nclosure_local_{index} = refl\n')
                name = f'channel_pair_{index}'
                proof.append(f'pub {name} : paired_ends {source} {call(body, ordinal, position+1)} '
                             f'{sink} ≡ true\n{name} = refl\n')
    return '\n'.join(proof)
