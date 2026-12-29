# SPDX-License-Identifier: Apache-2.0
"""Link incoming operation ports to the initial poll or elided forwarder."""
from collections import defaultdict

from routeproof import lookup, match_order, qualified, sequence


class Parameters:
    def __init__(self, rows, routes):
        self.uses = [(i, route) for i, route in enumerate(routes) if route.get('parameter_use')]
        self.stops = {}
        if not self.uses:
            return
        self.arguments = defaultdict(dict)
        self.functions = {}
        for tag, *fields in rows:
            if tag == 'fn':
                self.functions[fields[1]] = str(int(fields[0]))
            elif tag == 'arg':
                owner, position, name = fields
                self.arguments[owner][name] = int(position)
        self.requests = {}
        for method in ('request', 'request_counted'):
            matches = [key for name, key in self.functions.items()
                       if name.startswith('resumable::impl-Port-') and name.endswith('::' + method)]
            if matches:
                self.requests[method], = matches
        counters = defaultdict(set)
        for _, route in self.uses:
            if route.get('counter'):
                counters[self.ids(route)[0]].add(route['counter'])
        for _, route in self.uses:
            ctor, owner = self.ids(route)
            if not route['elided']:
                # The frame pointer and task precede user arguments in poll.
                # The quoted constructor and restore equations check this layout.
                self.stops[owner] = [n + 2 for name, n in self.arguments[ctor].items()
                                     if name.startswith('rattle_scope_arg') or name in counters[ctor]]

    def ids(self, route):
        fn = qualified(route['crate'], route['function'])
        path = fn if route['elided'] else fn + '::future::impl-Future::poll'
        return self.functions[fn], self.functions[path]

    def checks(self, events, plans=None):
        if not self.uses:
            return ''
        proofs = []
        # The payload runs before its enclosing request. Group all hidden
        # arguments at a site before comparing whole calls in this order.
        sites, keys = defaultdict(dict), defaultdict(dict)
        for index, route in sorted(self.uses, key=lambda pair: pair[1]['call_end']):
            ctor, owner = self.ids(route)
            args = self.arguments[ctor]
            if route['receiver'] not in args:
                raise ValueError('missing incoming suspension port')
            term, param = lookup(route, args)
            local = param if route['elided'] else param + 2
            slot = route['slot']
            target = self.requests[route['method']] if slot == 0 else self.functions[qualified(route['crate'], route['target'])]
            destination, slots = sites[owner].setdefault(route['offset'], (target, {}))
            if destination != target or slot in slots:
                raise ValueError(f"ambiguous port {route['key']} in {route['function']}")
            slots[slot] = f'port_operand_{index}', term, local, ctor, route['elided']
            # A correct receiver cannot compensate for charging another
            # mutable byte. Match both operands at this same call site.
            if route.get('counter'):
                charge = route['counter_slot']
                counter = args.get(route['counter'])
                if counter is None or charge in slots or route['elided']:
                    raise ValueError('missing or ambiguous counter parameter')
                slots[charge] = f'charge_operand_{index}', f'some {counter}', counter + 2, ctor, False
            keys[owner][route['key']] = None

        for owner, calls in sites.items():
            layout, expected = {}, []
            for target, slots in calls.values():
                if layout.setdefault(target, tuple(slots)) != tuple(slots):
                    raise ValueError(f'inconsistent port arguments for {target} in {owner}')
                expected.append((target, tuple(f'v{local}' for _, _, local, _, _ in slots.values())))

            failure = f"wrong linked port {', '.join(keys[owner])} or call order in poll or forwarder {owner}"
            actual = {}
            for ordinal, (kind, target, inputs) in enumerate(events[owner]):
                if kind != 'call' or target not in layout:
                    continue
                if any(not -len(inputs) <= slot < len(inputs) for slot in layout[target]):
                    raise ValueError(failure)
                actual[ordinal] = target, tuple(inputs[slot] for slot in layout[target])

            plan = plans[owner] if plans is not None else range(len(events[owner]))
            ordinals = match_order(plan, actual, expected, failure)
            for ordinal, (_, slots) in zip(ordinals, calls.values(), strict=True):
                arity = len(events[owner][ordinal][2])
                for slot, (name, term, _, ctor, elided) in slots.items():
                    position = arity + slot if slot < 0 else slot
                    fn = f'(executable_program.functions {owner})'
                    if elided:
                        left = f'linked_origin [] {fn} {ordinal} {position}'
                    else:
                        stops = sequence(str(n) for n in self.stops[owner])
                        left = f'poll_port (executable_program.functions {ctor}) {fn} {stops} {ordinal} {position}'
                    proofs.append(f'pub {name} : {left} ≡ {term}\n{name} = refl\n')
        return '\n'.join(proofs)
