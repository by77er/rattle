# SPDX-License-Identifier: Apache-2.0
"""Join the suspension pass to native typed await sites by exact UTF-8 spans."""
from lower import CLOSE, Diagnostic, lex
import suspendcheck
import moved


def positions(nodes):
    for node in nodes:
        if node.text in CLOSE:
            yield node.text, node.start, node.start + 1
            yield from positions(node.kids)
            yield CLOSE[node.text], node.end - 1, node.end
        else:
            yield node.text, node.start, node.end


def offsets(text):
    byte = [0]
    for char in text:
        byte.append(byte[-1] + len(char.encode()))
    return byte


def contexts(program):
    """Active delimiters at each await, innermost first.

    Awaiting a partially handled scope drives its installed handlers.
    A request in its return or cancel arm has already left that scope.
    Parameters denote abstract ports supplied by the caller.
    """
    result = {}

    def visit(name, plan, stack):
        for start, _ in plan.invocations:
            result[start.start] = name, stack
        for site, _, target in plan.calls:
            if program.needs(target):
                result[site.start] = name, stack
        for scope in plan.scopes:
            operations = [dict(key=key, forward=key in scope.forwarded,
                               mandatory=key in scope.mandatory) for key in scope.arms]
            inner = [dict(offset=scope.start.start, operations=operations), *stack]
            result[scope.start.start] = name, inner
            visit(name, scope.inside, inner)
            for arm in scope.exits.values():
                visit(name, arm.plan, stack)

    for name, fn in program.functions.items():
        visit(name, fn.plan, [])
    return result


def moved_blocks(nodes, emitted):
    """Exact byte intervals for user-authored by-value async closure bodies."""
    for i, node in enumerate(nodes):
        end = moved.block(nodes, i)
        if end is not None:
            yield dict(closure=emitted[node.start], start=emitted[nodes[i+3].start],
                       end=emitted[nodes[end].end])
        if moved.invocation(nodes, i):
            expression = node.kids
            yield dict(closure=emitted[expression[0].start], start=emitted[expression[3].start],
                       end=emitted[expression[-1].end], invoke=[emitted[node.start], emitted[nodes[i+3].end]])
        elif node.kids:
            yield from moved_blocks(node.kids, emitted)


def generated(program):
    """Consume the complete emitted token stream. Never zip two site lists."""
    stage = program.suspended
    suspendcheck.validate_plan(stage)
    active = contexts(stage)
    nodes = lex(program.code, emitted=True)
    actual = iter(positions(nodes))
    current = next(actual, None)
    source = offsets(stage.source)
    emitted = offsets(program.code)
    stack = []
    sites = []
    end = 0
    previous = None
    for event in suspendcheck.expected(stage, annotate=True):
        if event == ():
            if not stack or previous != 'await':
                raise Diagnostic('unmatched generated await end')
            (kind, start, stop, target), lo = stack.pop()
            if start not in active:
                raise Diagnostic('await outside a resolved function')
            owner, handlers = active[start]
            sites.append(dict(
                crate=stage.crate, function=owner, kind=kind, target=target,
                handlers=handlers, parameters=sorted(stage.functions[owner].plan.row),
                offset=start, end=stop, byte_start=source[start], byte_end=source[stop],
                emitted_start=emitted[lo], emitted_end=emitted[end]))
        elif isinstance(event, tuple) and len(event) == 2:
            action, offset = event
            block = active[offset][1][0]
            if action == 'begin_block' and current and current[0] == 'async':
                block['emitted_start'] = emitted[current[1]]
            elif action == 'end_block' and previous == '}':
                block['emitted_end'] = emitted[end]
            else:
                raise Diagnostic('invalid generated handler block')
        elif isinstance(event, tuple):
            if current is None:
                raise Diagnostic('missing generated await')
            stack.append((event, current[1]))
        else:
            if current is None or current[0] != event:
                raise Diagnostic('generated await token mismatch')
            previous, _, end = current
            current = next(actual, None)
    if stack or current is not None:
        raise Diagnostic('incomplete generated await mapping')
    # A nested await can precede the closing brace of its enclosing handler.
    blocks = list(moved_blocks(nodes, emitted))
    invocations = {(s['emitted_start'], s['emitted_end']):s for s in sites if s['kind'] == 'invoke'}
    supported = set()
    for site in sites:
        matches = [b for b in blocks if b['start'] < site['emitted_start'] < site['emitted_end'] < b['end']]
        if matches:
            if len(matches) != 1 or site['kind'] == 'scope' or not site['handlers'] or (
                    site['handlers'][0]['emitted_start'] >= matches[0]['start']):
                raise Diagnostic('a moved async closure needs one direct enclosing handler chain')
            site['moved'] = matches[0]
            if 'invoke' in matches[0]:
                key = tuple(matches[0]['invoke'])
                parent = invocations.get(key)
                if not parent or parent['function'] != site['function'] or parent['handlers'] != site['handlers']:
                    raise Diagnostic('moved invocation and child disagree on active handlers')
                supported.add(key)
        yield site
    if supported != invocations.keys():
        raise Diagnostic('expected a suspending operation inside a directly awaited moved closure')


def bind(program, records, names=None):
    """Consume frame_binding.frames output for this crate, excluding support crates.

    Optional names map numeric IDs to qualified paths from the native projection.
    Frame shape, type and transfer checks remain separate obligations.
    """
    typed = {}
    for creator, rows in records.items():
        header, = rows['frame']
        root, poll, _, _, origin, *_ = header
        # Expansion offsets are local to the expanded item. Only use
        # compiler-traced parent locations, keyed by state and typed point.
        traces = {}
        for trace in rows.get('origin', []):
            state, at, start, end = map(int, trace)
            if origin != 'expansion' or (state, at) in traces or not 0 <= start < end:
                raise Diagnostic(f'ambiguous expansion origin in frame {creator}')
            traces[state, at] = (start, end)
        seen = set()
        for row in rows.get('await', []):
            label, point, lo, hi = map(int, row[:4])
            expansion = {}
            if origin != 'source':
                if origin != 'expansion' or (label, point) not in traces or not 0 <= lo < hi:
                    raise Diagnostic(f'{program.direct.crate}: untraceable {origin} await in frame {creator}')
                expansion = dict(expansion_start=lo, expansion_end=hi)
                lo, hi = traces.pop((label, point))
            if lo >= hi or (lo, hi) in typed:
                raise Diagnostic(f'ambiguous typed await span {lo}..{hi}')
            if label <= 0 or label in seen:
                raise Diagnostic(f'invalid typed await label {creator}:{label}')
            seen.add(label)
            typed[lo, hi] = dict(root=int(root), constructor=creator, poll=int(poll),
                                 label=label, point=point, **expansion)
        if traces:
            raise Diagnostic(f'unused expansion origin in frame {creator}')
    result = []
    for site in generated(program):
        span = site['emitted_start'], site['emitted_end']
        frame = typed.pop(span, None)
        if frame is None:
            raise Diagnostic(f"{site['crate']}::{site['function']}: no typed await at {span}")
        if names is not None and names.get(frame['root']) != site['crate'] + '::' + site['function']:
            raise Diagnostic(f'wrong typed await owner at {span}')
        result.append(dict(**site, **frame))
    if typed:
        raise Diagnostic(f'untraceable typed await at {min(typed)}')
    return result
