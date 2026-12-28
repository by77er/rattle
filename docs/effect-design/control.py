"""Finite comparison of three ways to implement the same restricted program.

Run with Python 3.10+. No dependency on Rattle. This is a model check of a
family of programs with two total, deterministic deep handlers, not a proof
that any Rattle lowering is correct or that arbitrary handlers are equivalent.
"""
from dataclasses import dataclass
from itertools import product
from collections import Counter


@dataclass(frozen=True)
class Done:
    answer: int


@dataclass(frozen=True)
class Ask:
    owner: str
    resume: object


def deep(word, replies):
    """Reference interpreter. Inner A handles first, then outer B."""
    log = []

    def body(i, bit):
        if i == len(word):
            log.append(('body', bit))
            return Done(bit)
        return Ask(word[i], lambda reply: body(i + 1, bit ^ reply))

    def bind(tree, f):
        if isinstance(tree, Done):
            return f(tree.answer)
        return Ask(tree.owner, lambda r: bind(tree.resume(r), f))

    def handle(tree, owner):
        if isinstance(tree, Done):
            return tree
        # Reinstall this handler both on matching and forwarded resumptions.
        def resume(reply):
            return handle(tree.resume(reply), owner)

        if tree.owner != owner:
            return Ask(tree.owner, resume)

        def after(bit):
            log.append((owner, bit))
            return Done(1 - bit)
        return bind(resume(replies[owner]), after)

    result = handle(handle(body(0, 0), 'A'), 'B')
    assert isinstance(result, Done)
    return result.answer, tuple(log)


def specialized(word, replies, mode):
    """Explicit control. Only valid for these two handlers and this body."""
    bit = 0
    pending = {'A': [], 'B': []}
    for owner in word:
        bit ^= replies[owner]
        pending[owner].append(owner)
    events = [('body', bit)]
    if mode == 'flat':
        order = reversed(word)
    elif mode == 'direct':
        # For these identical clauses we need only counts per delimiter.
        order = 'A' * word.count('A') + 'B' * word.count('B')
    else:
        order = pending['A'][::-1] + pending['B'][::-1]
    for owner in order:
        events.append((owner, bit))
        bit = 1 - bit
    return bit, tuple(events)


def check():
    total = differences = 0
    for n in range(8):
        for seq in product('AB', repeat=n):
            word = ''.join(seq)
            for a, b in product((0, 1), repeat=2):
                replies = {'A': a, 'B': b}
                expected = deep(word, replies)
                for mode in ('direct', 'per delimiter'):
                    assert expected == specialized(word, replies, mode)
                ans, events = specialized(word, replies, 'flat')
                assert ans == expected[0]
                assert Counter(e[0] for e in events) == Counter(e[0] for e in expected[1])
                total += 1
                if events != expected[1]:
                    differences += 1
                    if differences == 1:
                        print('First difference', word, replies, expected, (ans, events))
    print(total, 'cases,', differences, 'flat trace mismatches')
    assert (total, differences) == (1020, 876)


if __name__ == '__main__':
    check()
