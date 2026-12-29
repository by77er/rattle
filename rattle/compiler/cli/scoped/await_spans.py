# SPDX-License-Identifier: Apache-2.0
"""Join the suspension pass to native typed await sites by exact UTF-8 spans."""
from lower import CLOSE, Diagnostic, lex
import suspendcheck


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


def generated(program):
    """Consume the complete emitted token stream. Never zip two site lists."""
    stage = program.suspended
    suspendcheck.validate_plan(stage)
    actual = iter(positions(lex(program.code, emitted=True)))
    current = next(actual, None)
    source = offsets(stage.source)
    emitted = offsets(program.code)
    stack = []
    end = 0
    previous = None
    for event in suspendcheck.expected(stage, annotate=True):
        if event == ():
            if not stack or previous != 'await':
                raise Diagnostic('unmatched generated await end')
            (kind, start, stop, target), lo = stack.pop()
            owner, = [name for name, fn in stage.functions.items()
                      if fn.body.start < start and stop < fn.body.end]
            yield dict(crate=stage.crate, function=owner, kind=kind, target=target,
                       offset=start, end=stop, byte_start=source[start], byte_end=source[stop],
                       emitted_start=emitted[lo], emitted_end=emitted[end])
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


def bind(program, records, names=None):
    """Consume frame_binding.frames output for this crate, excluding support crates.

    Optional names map numeric IDs to qualified paths from the native projection.
    Frame shape, type and transfer checks remain separate obligations.
    """
    typed = {}
    for creator, rows in records.items():
        header, = rows['frame']
        root, poll, _, _, origin, *_ = header
        seen = set()
        for row in rows.get('await', []):
            if origin != 'source':
                raise Diagnostic(f'{program.direct.crate}: untraceable {origin} await in frame {creator}')
            label, point, lo, hi = map(int, row[:4])
            if lo >= hi or (lo, hi) in typed:
                raise Diagnostic(f'ambiguous typed await span {lo}..{hi}')
            if label <= 0 or label in seen:
                raise Diagnostic(f'invalid typed await label {creator}:{label}')
            seen.add(label)
            typed[lo, hi] = dict(root=int(root), constructor=creator, poll=int(poll),
                                 label=label, point=point)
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
