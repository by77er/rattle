# SPDX-License-Identifier: Apache-2.0
"""Match each source suspension use to a borrow in the emitted Rattle."""
from itertools import count, zip_longest
import re

from bodycheck import bodies
from lower import Diagnostic, lex, word
from receivers import flatten
import suspendcheck


PORT = re.compile(r'rattle_scope_(?:arg[0-9]+|[0-9]+_borrow)')
CHANNEL = re.compile(r'rattle_scope_[0-9]+')


def expected(program, fn, plan, stack, numbers):
    # Calls consume extra arguments after evaluating their ordinary arguments.
    # A request selects its port before evaluating the payload.
    actions = []
    for site, args, target in plan.calls:
        if program.needs(target):
            offset = site.start if target in program.effects else args.end - 1
            actions.append((offset, site, target))
    actions.extend((scope.start.start, scope, None) for scope in plan.scopes)

    ends = {site.start: args.end for site, args, _ in plan.calls}

    def use(key, method, slot, offset, target=None):
        receiver = next(local for frame in stack for k, _, local in frame if k == key)
        route = dict(crate=program.crate, function=fn, offset=offset, key=key,
                     method=method, slot=slot, receiver=receiver, frames=stack,
                     mixed=True, callback=False, suspension=True,
                     parameter_use=target is not None and plan is program.functions[fn].plan,
                     target=target, call_end=ends.get(offset), elided=program.functions[fn].elided)
        if key in program.charges:
            counter = program.charges[key]
            if target in program.effects:
                # Receiver first, followed by the counter and payload.
                position = 1
            else:
                row = program.external[target] if target in program.external else sorted(program.needs(target))
                counters = program.counters(row)
                position = counters.index(counter) - len(counters) - len(row)
            route.update(counter=counter, counter_slot=position)
        return (method, slot, receiver), route

    for _, item, target in sorted(actions, key=lambda entry: entry[0]):
        if target in program.effects:
            yield use(target, program.request_method(target), 0, item.start, target)
        elif target is not None:
            keys = program.external[target] if target in program.external else sorted(program.needs(target))
            for i, key in enumerate(keys):
                yield use(key, target.split('::')[-1], i-len(keys), item.start, target)
        else:
            scope = item
            frame = []
            for key in scope.arms:
                channel = f'rattle_scope_{next(numbers)}'
                frame.append((key, None, channel + '_borrow'))
                yield ('install', channel), None
            yield from expected(program, fn, scope.inside, [frame, *stack], numbers)
            child = 'rattle_scope_body'
            for key, _, borrow in frame:
                channel = borrow.removesuffix('_borrow')
                action = 'relay' if key in scope.forwarded else 'handle'
                payload, expr = scope.arms[key]
                arm = tuple(flatten(lex(expr, emitted=True)))
                yield (action, channel, child, payload, arm), None
                if action == 'relay':
                    # Forwarding crosses the current delimiter. The outer
                    # port may itself belong to a surrounding handler.
                    # MIR counts the handler receiver before the child and outer port.
                    yield use(key, 'relay', 2, scope.start.start)
                child = channel + '_future'
            for arm in ('return', 'cancel'):
                if arm in scope.exits:
                    yield from expected(program, fn, scope.exits[arm].plan, stack, numbers)


def observed(nodes, owner=None, relay=False):
    for i, node in enumerate(nodes):
        name = node.text
        if PORT.fullmatch(name):
            if word(nodes, i-1) == 'let':
                channel = name.removesuffix('_borrow')
                if not CHANNEL.fullmatch(channel):
                    raise Diagnostic('unexpected suspension port binding')
                start = i-9
                if start < 0 or list(flatten(nodes[start:i+6])) != [
                        'let', '(', 'mut', channel+'_port', ',', channel+'_handler', ')',
                        '=', channel, '.', 'split', '(', ')', ';',
                        'let', name, '=', '&', 'mut', channel+'_port', ';']:
                    raise Diagnostic('invalid suspension channel split')
                yield ('install', channel), None
            elif word(nodes, i+1) == '.' and word(nodes, i+2) in ('request', 'request_counted'):
                if word(nodes, i+3) != '(':
                    raise Diagnostic('missing suspension request arguments')
                yield (word(nodes, i+2), 0, name), nodes[i+3].kids
            elif relay and i == 2:
                yield ('relay', 2, name), None
            else:
                if (i and word(nodes, i-1) != ',') or (i+1 < len(nodes) and word(nodes, i+1) != ','):
                    raise Diagnostic('misplaced suspension port')
                yield (owner, -((len(nodes)-i+1)//2), name), nodes
        elif name.endswith('_handler') and CHANNEL.fullmatch(name[:-8]) and word(nodes, i+1) == '.':
            channel = name[:-8]
            if (word(nodes, i-2) != channel+'_future' or word(nodes, i+3) != '('
                    or word(nodes[i+3].kids, 1) != ','):
                raise Diagnostic('invalid suspension handler')
            action = word(nodes, i+2)
            args = nodes[i+3].kids
            start = 4 if action == 'relay' else 2
            if word(args, start) != '|' or args[-1].text != '{':
                raise Diagnostic('invalid suspension clause')
            yield (action, channel, args[0].text, word(args, start+1), tuple(flatten(args[-1].kids))), None
        if node.kids:
            method = word(nodes, i-1)
            relay_call = method == 'relay' and word(nodes, i-3).endswith('_handler')
            yield from observed(node.kids, method, relay_call)


def check_charge(program, route, args):
    # A counted publication takes its counter first. Helpers take all
    # counters in row order immediately before their trailing ports.
    target = route['target']
    if target in program.effects:
        counters = program.counters([target])
        start = 0
    else:
        row = program.external[target] if target in program.external else sorted(program.needs(target))
        if route['slot'] != -len(row):
            return
        counters = program.counters(row)
        start = len(args) - 2 * (len(row) + len(counters)) + 1
    if counters:
        expected = [token for counter in counters for token in (counter, ',')]
        if (start < 0 or (start and word(args, start-1) != ',')
                or [n.text for n in args[start:start+len(expected)]] != expected):
            raise Diagnostic(f"suspension counter mismatch for {target}")


def validate(program, code):
    suspendcheck.validate_plan(program)
    result = []
    numbers = count(1)
    nodes = lex(code, emitted=True)
    emitted = dict(bodies(nodes))
    if not program.functions.keys() <= emitted.keys():
        raise Diagnostic(f"{program.crate}: changed suspension functions")
    for name, function in program.functions.items():
        params = [(key, None, f'rattle_scope_arg{i}') for i, key in enumerate(sorted(function.plan.row))]
        want = expected(program, name, function.plan, [params], numbers)
        got = observed(emitted[name].kids)
        for pair, observed_use in zip_longest(want, got):
            actual, args = observed_use or (None, None)
            if pair is None or pair[0] != actual:
                raise Diagnostic(f'{program.crate}::{name}: suspension port mismatch, '
                                 f'expected {pair and pair[0]}, got {actual}')
            if pair[1]:
                if args is not None and program.charges:
                    check_charge(program, pair[1], args)
                result.append(pair[1])
    suspendcheck.validate(program, nodes)
    return result
