# SPDX-License-Identifier: Apache-2.0
"""Deterministic workloads. Expected observations are independent of the machine."""
from dataclasses import dataclass
from itertools import zip_longest
from machine import (Call, Cancel, Done, Handle, Machine, Operation, Request, Resource,
                     Resume, Suspended, bind, direct, key)


def same(actual, expected):
    # Python treats booleans as integers. Rattle replies distinguish them.
    if type(actual) is not type(expected):
        return False
    if type(expected) is tuple:
        return len(actual) == len(expected) and all(same(a, b) for a, b in zip(actual, expected))
    return actual == expected


class TraceMismatch(ValueError):
    def __init__(self, index, expected, observed):
        self.divergence = index, expected, observed
        super().__init__(f"event {index}: expected {expected}, got {observed}")


@dataclass
class Case:
    term: object
    result: object
    trace: tuple
    replies: tuple = ()

    def run(self, limits=None):
        machine = Machine(self.term, expose={k for k, _ in self.replies}, limits=limits)
        for expected, reply in self.replies:
            ticket = machine.run()
            if not isinstance(ticket, Suspended) or ticket.request.key != expected:
                raise ValueError(f"expected suspension at {expected}, got {ticket}")
            machine.supply(ticket, reply)
        answer = machine.run()
        for index, (expected, observed) in enumerate(zip_longest(self.trace, machine.events)):
            if not same(expected, observed):
                raise TraceMismatch(index, expected, observed)
        if not isinstance(answer, Done) or not same(answer.value, self.result):
            raise ValueError(f"expected {self.result}, got {answer}")
        return answer.value


def exchange(name, arg=None, reply=None, instance="default"):
    """A literal expected pair of observations, one request then one resumption."""
    k = instance, name
    return ("request", k, arg), ("resume", k, reply)


def stop(name, arg=None):
    k = "default", name
    return ("request", k, arg), ("cancel", k)


def pending(name, arg, reply):
    k = "default", name
    return ("request", k, arg), ("suspend", k), ("supply", k, reply)


def clock(shadow=True):
    now = Operation("Clock.now", int)

    def read():
        return Request(now)

    inner = Handle(Call(read), {key(now): direct(lambda _: 5)}) if shadow else Call(read)
    body = Call(read, lambda a: bind(inner, lambda b: Call(read, lambda c: Done(a + b + c))))
    return Case(Handle(body, {key(now): direct(lambda _: 20)}), 45, (
        *exchange("Clock.now", None, 20),
        *exchange("Clock.now", None, 5),
        *exchange("Clock.now", None, 20),
    ))


def mixed(clock_value=1):
    read = Operation("Input.read", int, "optional")
    now = Operation("Clock.now", int)

    def total():
        return bind(Request(read), lambda a: bind(Request(now), lambda b: Done(a + b)))

    parse = Call(lambda: Call(total))
    # Drive the suspended input from the harness, just as Some(41) does
    # at the handler boundary. The outer clock must still be available.
    return Case(Handle(parse, {key(now): direct(lambda _: clock_value)}), 42, (
        *pending("Input.read", None, 41),
        *exchange("Clock.now", None, 1),
    ), ((key(read), 41),))


def logging(increment=1):
    note = Operation("Log.note", type(None))
    log = []

    def forward(n, k):
        return bind(Request(note, n + increment), lambda _: Resume(k, None))

    inner = Handle(Request(note, 4), {key(note): forward})
    outer = Handle(inner, {key(note): direct(log.append)})
    return Case(bind(outer, lambda _: Done(tuple(log))), (5,), (
        ("request", ("default", "Log.note"), 4),
        *exchange("Log.note", 5),
        ("resume", ("default", "Log.note"), None),
    ))


def storage(write_value=9):
    write = Operation("Store.write", type(None))
    read = Operation("Store.read", int)
    store = {}
    body = bind(Request(write, ("k", write_value)), lambda _: Request(read, "k"))
    return Case(Handle(body, {
        key(write): direct(lambda pair: store.update([pair])),
        key(read): direct(store.__getitem__),
    }), 9, (*exchange("Store.write", ("k", 9)), *exchange("Store.read", "k", 9)))


def instances(target="Destination"):
    read = Operation("Store.read", int)
    write = Operation("Store.put", type(None))
    destination = []
    body = bind(Request(read, instance="Source"), lambda n: Request(write, n, target))
    h = Handle(Call(lambda: body), {
        key(read, "Source"): direct(lambda _: 42),
        key(write, "Destination"): direct(destination.append),
    })
    return Case(bind(h, lambda _: Done(destination[0])), 42, (
        *exchange("Store.read", None, 42, "Source"),
        *exchange("Store.put", 42, None, "Destination"),
    ))


def recovery(resume=False):
    fail = Operation("Recover.fail", int, "optional")
    body = bind(Call(lambda: Request(fail, 7)), lambda n: Done(n + 1))

    def recover(code, k):
        return Resume(k, code) if resume else Cancel(k, ("err", code))

    return Case(Handle(body, {key(fail): recover}, lambda n: Done(("ok", n))),
                ("err", 7), stop("Recover.fail", 7))


def retries(limit=3):
    attempt = Operation("Retry.attempt", bool)
    responses = iter((False, False, True))

    def retry(n):
        return bind(Request(attempt), lambda ok:
                    Done((n, ok)) if ok or n == limit else Call(lambda: retry(n + 1)))

    return Case(Handle(retry(1), {key(attempt): direct(lambda _: next(responses))}), (3, True), (
        *exchange("Retry.attempt", None, False),
        *exchange("Retry.attempt", None, False),
        *exchange("Retry.attempt", None, True),
    ))


def choice(second=True):
    choose = Operation("Choice.pick", bool, "sequential")
    mark = Operation("Mark.record", int)

    def explore(_, k):
        return bind(Resume(k, False), lambda a: bind(Resume(k, second), lambda b: Done(a + b)))

    body = bind(Request(choose), lambda b: Request(mark, 2 if b else 1))
    return Case(Handle(body, {key(choose): explore, key(mark): direct(lambda n: n)}), 3, (
        *exchange("Choice.pick", None, False),
        *exchange("Mark.record", 1, 1),
        ("resume", ("default", "Choice.pick"), True),
        *exchange("Mark.record", 2, 2),
    ))


def generator(cancel=False, second=2, ignore_stop=False):
    offset = Operation("Stream.offset", int)
    emit = Operation("Stream.emit", type(None), "optional")
    values = []

    def produce():
        return bind(Request(offset), lambda first:
                    bind(Request(emit, first), lambda _:
                         bind(Request(emit, second), lambda _: Done(first + 2))))

    def output(value, k):
        values.append(value)
        return Cancel(k, ("err", 1)) if cancel and not ignore_stop else Resume(k, None)

    h = Handle(Call(produce), {key(offset): direct(lambda _: 40), key(emit): output},
               lambda value: Done(("ok", value)))
    body = bind(h, lambda answer: Done((answer, sum(values))))
    if cancel:
        return Case(body, (("err", 1), 40), (
            *exchange("Stream.offset", None, 40), *stop("Stream.emit", 40),
        ))
    return Case(body, (("ok", 42), 42), (
        *exchange("Stream.offset", None, 40),
        *exchange("Stream.emit", 40),
        *exchange("Stream.emit", 2),
    ))


def asynchronous(second_index=1):
    wait = Operation("Async.wait", int)
    body = Call(lambda: Request(wait, 0), lambda first:
                Call(lambda: Request(wait, second_index), lambda second: Done(first + second)))
    return Case(body, 42, (*pending("Async.wait", 0, 40), *pending("Async.wait", 1, 2)),
                ((key(wait), 40), (key(wait), 2)))


def guard(reverse=False):
    pause = Operation("Guard.pause", int, "optional")
    release = Operation("Guard.release", type(None))

    def hold(rank, body):
        return Resource(body, lambda: Request(release, (rank, False)),
                        lambda: Request(release, (rank, True)))

    outer, inner = (0, 1) if reverse else (1, 0)
    nested = hold(outer, Call(lambda: hold(inner, Request(pause))))
    h = Handle(nested, {key(pause): lambda _, k: Cancel(k, 0)})
    return Case(h, 0, (
        *stop("Guard.pause"),
        *pending("Guard.release", (0, True), None),
        *pending("Guard.release", (1, True), None),
    ), ((key(release), None), (key(release), None)))


def transaction(commit, invert=False):
    decide = Operation("Transaction.decide", bool, "optional")
    finish = Operation("Transaction.finish", type(None))
    body = Resource(Request(decide), lambda: Request(finish, "rollback" if invert else "commit"),
                    lambda: Request(finish, "commit" if invert else "rollback"))
    inner = Handle(body, {key(decide): lambda _, k:
                          Resume(k, True) if commit else Cancel(k, False)})
    term = Handle(inner, {key(finish): direct(lambda _: None)})
    if commit:
        return Case(term, True, (
            *exchange("Transaction.decide", None, True), *exchange("Transaction.finish", "commit"),
        ))
    return Case(term, False, (
        *stop("Transaction.decide"), *exchange("Transaction.finish", "rollback"),
    ))


def checkout(tick=8, cancel=False, ignore_expiry=False, ignore_cancel=False, log_field=0):
    now = Operation("Clock.now", int)
    approve = Operation("Payment.authorize", tuple)
    log = Operation("Log.approved", int)
    save = Operation("Storage.save", tuple)

    def settle():
        return bind(Request(approve, (42, 25)), lambda approval:
                    bind(Request(log, approval), lambda _: Request(save, approval)))

    def check(n):
        if (n > 8 and not ignore_expiry) or (cancel and not ignore_cancel):
            return Done(None)
        return Call(settle)

    body = bind(Request(now, tick), check)
    term = Handle(body, {
        key(now): direct(lambda n: n), key(approve): direct(lambda order: order),
        key(log): direct(lambda approval: approval[log_field]), key(save): direct(lambda receipt: receipt),
    })
    if cancel or tick > 8:
        return Case(term, None, exchange("Clock.now", tick, tick))
    return Case(term, (42, 25), (
        *exchange("Clock.now", 8, 8),
        *exchange("Payment.authorize", (42, 25), (42, 25)),
        *exchange("Log.approved", (42, 25), 42),
        *exchange("Storage.save", (42, 25), (42, 25)),
    ))


CASES = {
    "clock": clock, "logging": logging, "storage": storage, "instances": instances,
    "recovery": recovery, "retries": retries, "choice": choice, "generator": generator,
    "generator-stop": lambda: generator(True), "async": asynchronous, "guard": guard,
    "transaction": lambda: transaction(True), "rollback": lambda: transaction(False),
    "checkout": checkout, "expired": lambda: checkout(9), "cancel": lambda: checkout(cancel=True),
    "mixed": mixed,
}
