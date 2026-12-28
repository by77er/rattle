"""Compare observable claims on one conceptual Then installation.

The universe is a deliberately permissive generator of candidate histories,
including faulty implementations. It is not a model of all Rust or Rattle
programs, and its events have been specified by hand.
"""
from itertools import product


def histories():
    for pending, saved_copy, invoked, exit_kind in product(
        range(3), (False, True), range(3), ('ready', 'stop', 'cancel')
    ):
        # A saved duplicate allows a second invocation with the same origin.
        if invoked == 2 and not saved_copy:
            continue
        if exit_kind == 'cancel' and invoked:
            continue
        yield (('pending',) * pending + ('take',)
               + ('call',) * invoked + (exit_kind,))


def check(trace):
    slot, local, spent, released = 1, 0, 0, 0
    prefix_safe = True
    for event in trace:
        if event == 'take':
            slot, local = 0, 1
        elif event == 'call':
            local = 0
            spent += 1
        elif event == 'cancel':
            local, released = 0, 1
        prefix_safe &= (slot + local + spent + released == 1)
    normal = trace[-1] == 'ready'
    empty_on_ready = not normal or not slot
    dispatched_on_ready = not normal or spent == 1
    return empty_on_ready, prefix_safe, dispatched_on_ready


if __name__ == '__main__':
    cases = set(histories())
    # A diverging callback can only be observed by its finite prefixes.
    examples = {
        ('take','ready'): (True, True, False),
        ('take','call','call','stop'): (True, False, True),
        ('pending','take','cancel'): (True, True, True),
        ('take','call','stop'): (True, True, True),
        ('pending','take','call','ready'): (True, True, True),
    }
    for trace, expected in examples.items():
        assert trace in cases and check(trace) == expected
    for trace in cases:
        empty, safe, exact = check(trace)
        assert empty
        assert safe == (trace.count('call') <= 1)
        assert exact == (trace[-1] != 'ready' or trace.count('call') == 1)
    print(len(cases), 'distinct event sequences')
    print(sum(not check(t)[1] for t in cases), 'prefix violations')
    print(sum(check(t)[1] and not check(t)[2] for t in cases),
          'safe prefixes with a missing dispatch on Ready')
