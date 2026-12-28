"""Finite counterexamples for language.md. Run with python3 language_model.py.

Tests set inference against trace enumeration for straight-line callback bodies.
The clock example compares lookup policies against explicit references.
No Rattle code is compiled or verified by these tests.
"""
from collections import Counter
from itertools import product


def callbacks():
    # All words up to length three over a two-operation alphabet.
    words = [w for size in range(4) for w in product('xy', repeat=size)]
    pairs = different = lost_counts = 0
    for f, g in product(words, repeat=2):
        pairs += 1
        trace = f + g + f
        assert set(trace) == set(f) | set(g)
        assert Counter(trace) == Counter(f) + Counter(g) + Counter(f)
        different += set(f) != set(g)
        # The *same* demand union, counted once per callback, misses f's repeat.
        lost_counts += Counter(trace) != Counter(f) + Counter(g)
    print(f'{pairs} pairs, {different} with unequal exact rows, '
          f'{lost_counts} undercounts if repeated f is omitted')


def clocks():
    # Interface, source binder, activation, returned time.
    outer = ('Clock', 'install', 0, 91)
    inner = ('Clock', 'install', 1, 42)
    scopes = [outer, inner]
    requests = [inner, outer, inner]
    expected = tuple(c[-1] for c in requests)
    for fields in (1, 2, 3):
        replies = tuple(next(c[-1] for c in reversed(scopes)
                             if c[:fields] == q[:fields]) for q in requests)
        assert (replies == expected) == (fields == 3)
        print(('interface', 'binder', 'activation')[fields - 1], replies)
    # Two role names, one authority. Per-role maxima cannot be used as
    # an upper bound on the total against the shared authority.
    roles = {'audit': outer, 'sim': outer}
    trace = ['sim', 'audit', 'sim']
    by_role = Counter(trace)
    by_authority = Counter(roles[r] for r in trace)
    assert max(by_role.values()) == 2 and by_authority[outer] == 3
    print('alias', dict(by_role), 'shared authority', by_authority[outer])


if __name__ == '__main__':
    callbacks()
    clocks()
