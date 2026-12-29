# SPDX-License-Identifier: Apache-2.0
"""Source obligations for the scoped suspension pass, before native frame layout.

The spans below address the direct-elaborated input to the suspension pass,
in characters as in ports.py and also in UTF-8 bytes. They are not MIR labels.
Rebuild dependency summaries from all producer sources in dependency order.
The lexer, direct resolver, replay mode selection and imported native types
remain trusted. Ordinary Rust-style await sites, live loans, unexpanded macros
and concrete recovery/cleanup labels require separate native evidence.
"""
from hashlib import sha256
import json

import combined
from lower import Diagnostic, lex
import ports
import await_spans
import replay
import suspend


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(text):
    return sha256(text.encode()).hexdigest()


def check_replay(original, actual):
    """After inference only the recorded branch mode tokens may have changed."""
    if original == actual:
        return
    start = cursor = 0
    for marker in replay.markers(lex(original, emitted=True), imported=True):
        part = original[start:marker.start]
        if not actual.startswith(part, cursor):
            raise Diagnostic('unexpected change before replay marker')
        cursor += len(part)
        mode = next((m for m in ('shared', 'sequential') if actual.startswith(m, cursor)), None)
        if not mode:
            raise Diagnostic('unexpected replay mode')
        cursor += len(mode)
        start = marker.end
    if original[start:] != actual[cursor:]:
        raise Diagnostic('unexpected change to suspension input')


def qualify(crate, name):
    return name if '::' in name else crate + '::' + name


def collect(program, origins):
    """Retain nominal identities even when signatures and charges coincide."""
    source = program.source
    crate = program.crate
    byte = [0]
    for char in source:
        byte.append(byte[-1] + len(char.encode()))

    def span(start, end):
        return dict(offset=start, end=end, byte_start=byte[start], byte_end=byte[end])

    effects = {}
    for key, (payload, reply) in program.effects.items():
        owner, method = key.split('.')
        operation = qualify(crate, key)
        origin = []
        if owner in program.instances:
            declared, node = program.instances[owner]
            base = qualify(crate, declared + '.' + method)
            origin = [dict(instance=operation, declaration=base, byte=byte[node.start])]
            if '::' in declared:
                origin += origins[base]
        elif '::' in owner:
            origin = origins[operation]
        effects[key] = dict(operation=operation, provenance=origin, payload=payload,
                            reply=reply, counter=program.charges.get(key))
        if '::' not in owner:
            origins[operation] = origin

    def body(plan):
        sites = []
        for node, args, target in plan.calls:
            if not program.needs(target):
                continue
            request = target in effects
            row = program.external[target] if target in program.external else sorted(program.needs(target))
            sites.append(dict(**span(node.start, args.end), kind='request' if request else 'call',
                              target=target, keys=list(row), boxed=node.start in program.boxed))
        scopes = []
        for scope in plan.scopes:
            arms = [dict(key=key, forward=key in scope.forwarded, mandatory=key in scope.mandatory)
                    for key in scope.arms]
            exits = {name: dict(**span(arm.start, arm.end), plan=body(arm.plan),
                                result_type=arm.result_type, answer_type=arm.answer_type)
                     for name, arm in scope.exits.items()}
            scopes.append(dict(**span(scope.start.start, scope.end.end), arms=arms,
                               inside=body(scope.inside), exits=exits,
                               awaits=bool(scope.residual())))
        return dict(row=sorted(plan.row), sites=sites, scopes=scopes)

    functions = {name: dict(**span(fn.keyword.start, fn.body.end), elided=fn.elided,
                            plan=body(fn.plan)) for name, fn in program.functions.items()}
    return dict(operations=effects, functions=functions)


def inventory(programs):
    """Snapshot a topologically ordered list of combined.Program objects."""
    summaries, records, origins = [], {}, {}
    for program in programs:
        stage = program.suspended
        crate = program.direct.crate
        if stage.crate != crate or crate in records:
            raise Diagnostic(f'{crate}: inconsistent or duplicate source crate')
        rebuilt = combined.Program(program.direct.source, crate, summaries)
        expected = rebuilt.summary()
        if canonical(expected) != canonical(program.summary()):
            raise Diagnostic(f'{crate}: stale source summary')
        base = rebuilt.suspended
        check_replay(base.source, stage.source)
        if canonical(base.imports) != canonical(stage.imports):
            raise Diagnostic(f'{crate}: stale suspension imports')
        if base.source != stage.source:
            base = suspend.Program(stage.source, crate, base.imports)
        if base.instances != stage.instances:
            raise Diagnostic(f'{crate}: changed suspension instance provenance')
        if base.emit() != program.code:
            raise Diagnostic(f'{crate}: suspension output differs from reconstructed source')
        routes = ports.validate(base, program.code)
        if base.boxed != stage.boxed or any(fn.elided != stage.functions[name].elided
                                          for name, fn in base.functions.items()):
            raise Diagnostic(f'{crate}: inconsistent suspension storage')
        # Join by the source expression. Multiple operation arguments at
        # one call share an await and can have distinct receivers.
        spans = {(s['function'], s['offset'], s['target']): s for s in await_spans.generated(program)}
        used = set()
        for route in routes:
            if route['elided'] or route['target'] is None:
                continue
            key = route['function'], route['offset'], route['target']
            if key not in spans or spans[key]['end'] != route['call_end']:
                raise Diagnostic(f'{crate}: no generated await for suspension operand')
            site = spans[key]
            stack = [[op['key'] for op in h['operations']] for h in site['handlers']]
            actual = [[k for k, _, _ in entries] for entries in route['frames']]
            if actual != [*stack, site['parameters']]:
                raise Diagnostic(f'{crate}: await and port handler stacks disagree')
            route['await_bytes'] = [site['emitted_start'], site['emitted_end']]
            if 'moved' in site:
                route['moved'] = site['moved']
            used.add(key)
        if any(s['kind'] not in ('scope', 'invoke') and key not in used for key,s in spans.items()):
            raise Diagnostic(f'{crate}: await without a suspension operand')
        records[crate] = dict(source_sha256=digest(program.direct.source),
                              suspension_input_sha256=digest(stage.source),
                              emitted_sha256=digest(program.code),
                              imports=[dict(crate=s['crate'], sha256=digest(canonical(s))) for s in summaries],
                              routes=routes, **collect(base, origins))
        summaries.append(expected)
    return json.loads(canonical(dict(format='rattle-suspension-source-1', crates=records)))


def validate(programs, records):
    """Check records against fresh sources, treating the records as untrusted."""
    if canonical(inventory(programs)) != canonical(records):
        raise Diagnostic('source suspension inventory mismatch')
