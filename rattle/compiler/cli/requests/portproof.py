# SPDX-License-Identifier: Apache-2.0
"""Link incoming operation ports to the initial poll or elided forwarder."""
from collections import defaultdict
from pathlib import Path

from routeproof import lookup, qualified, sequence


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
        for _, route in self.uses:
            ctor, owner = self.ids(route)
            if not route['elided']:
                # The frame pointer and task precede user arguments in poll.
                # The quoted constructor and restore equations check this layout.
                self.stops[owner] = [n + 2 for name, n in self.arguments[ctor].items()
                                     if name.startswith('rattle_scope_arg')]

    def ids(self, route):
        fn = qualified(route['crate'], route['function'])
        path = fn if route['elided'] else fn + '::future::impl-Future::poll'
        return self.functions[fn], self.functions[path]

    def checks(self, events):
        if not self.uses:
            return ''
        proofs = [Path(__file__).with_name('Ports.antt.in').read_text()]
        # A nested payload runs before its enclosing call. Select calls
        # by evaluation order, never by the receiver we want to prove.
        # All hidden arguments at one site must belong to the same call.
        cursor = defaultdict(int)
        sites = {}
        used = set()
        for index, route in sorted(self.uses, key=lambda pair: pair[1]['call_end']):
            ctor, owner = self.ids(route)
            args = self.arguments[ctor]
            if route['receiver'] not in args:
                raise ValueError('missing incoming suspension port')
            term, param = lookup(route, args)
            local = param if route['elided'] else param + 2
            slot = route['slot']
            target = self.requests[route['method']] if slot == 0 else self.functions[qualified(route['crate'], route['target'])]
            site = owner, route['offset']
            if site not in sites:
                while cursor[owner] < len(events[owner]):
                    ordinal = cursor[owner]
                    cursor[owner] += 1
                    kind, destination, inputs = events[owner][ordinal]
                    if kind == 'call' and destination == target:
                        sites[site] = ordinal, destination, inputs
                        break
                else:
                    raise ValueError(f"missing linked call to {route['target']} in {route['function']}")
            ordinal, destination, inputs = sites[site]
            position = len(inputs) + slot if slot < 0 else slot
            key = owner, ordinal, position
            if (destination != target or key in used or not 0 <= position < len(inputs)
                    or inputs[position] != f'v{local}'):
                raise ValueError(f"wrong linked port {route['key']} in {route['function']}")
            used.add(key)
            name = f'port_operand_{index}'
            fn = f'(executable_program.functions {owner})'
            if route['elided']:
                left = f'linked_origin [] {fn} {ordinal} {position}'
            else:
                stops = sequence(str(n) for n in self.stops[owner])
                left = f'poll_port (executable_program.functions {ctor}) {fn} {stops} {ordinal} {position}'
            proofs.append(f'pub {name} : {left} ≡ {term}\n{name} = refl\n')
        return '\n'.join(proofs)
