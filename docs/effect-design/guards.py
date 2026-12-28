"""Compare scoped interpretation with a specialized explicit state machine.

Each request allocates one logical guard. Its clause either resumes once,
then emits an event and releases the guard, or cancels a pending computation.
Cancellation abandons the inner suspended continuation. We specify the set
and multiplicity of releases here, not their order. A/B have disjoint state.
"""
from collections import Counter
from dataclasses import dataclass
from itertools import product


@dataclass
class Request:
    key: tuple
    resume: object
    cancel: object


def run(word, stop, mode):
    entered, released, writes = [], [], []

    def after(k, bit):
        writes.append((k, bit))
        released.append(k)
        return bit ^ (k[1] % 2)

    def body(i):
        if i == len(word):
            writes.append(('body', 0))
            return 0
        key = word[i], i
        entered.append(key)
        return Request(key, lambda: body(i + 1), lambda: None)

    def wait(t, guard):
        if isinstance(t, int):
            return after(guard, t)
        def discard():
            t.cancel()
            released.append(guard)
        return Request(t.key, lambda: wait(t.resume(), guard), discard)

    def handle(t, name):
        if isinstance(t, int):
            return t
        def onward():
            return handle(t.resume(), name)
        if t.key[0] != name:
            return Request(t.key, onward, t.cancel)
        if t.key[1] == stop:
            t.cancel()
            released.append(t.key)
            return 0
        return wait(onward(), t.key)

    if mode == 'deep':
        answer = handle(handle(body(0), 'A'), 'B')
    else:
        pending = {'A': [], 'B': []}
        answer = 0
        for i, owner in enumerate(word):
            entered.append((owner, i))
            if i == stop:
                released.append((owner, i))
                # Stopping at A leaves earlier A and outer B clauses
                # waiting for its answer. B cancellation discards all A work.
                if owner == 'B':
                    released.extend(pending['A'])
                    pending['A'].clear()
                break
            pending[owner].append((owner, i))
        else:
            writes.append(('body', 0))
        for owner in 'AB':
            stack = pending[owner]
            while stack:
                answer = after(stack.pop(0 if mode == 'fifo' else -1), answer)
    assert Counter(entered) == Counter(released)
    return entered, writes, answer, Counter(released)


if __name__ == '__main__':
    total = mismatches = 0
    for length in range(8):
        for word in product('AB', repeat=length):
            for stop in range(-1, length):
                reference = run(word, stop, 'deep')
                assert reference == run(word, stop, 'explicit')
                total += 1
                mismatches += reference != run(word, stop, 'fifo')
    print(total, 'cases,', mismatches, 'queue errors')
    print('ABA full', run('ABA', -1, 'deep'))
    print('ABA cancel B', run('ABA', 1, 'deep'))
