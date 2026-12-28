# SPDX-License-Identifier: Apache-2.0
"""Small-step reference machine. Host functions construct syntax one step at a time."""

from collections import Counter
from dataclasses import dataclass
from typing import Callable


class Rejected(Exception):
    """A dynamic premise of the reference semantics did not hold."""


@dataclass(frozen=True)
class Operation:
    name: str
    response: type
    mode: str = "once"  # once, optional, sequential
    pre: Callable = lambda arg: True
    post: Callable = lambda arg, reply: True

    def __post_init__(self):
        if self.mode not in ("once", "optional", "sequential"):
            raise ValueError(self.mode)


@dataclass(frozen=True)
class Request:
    operation: Operation
    arg: object = None
    instance: str = "default"

    @property
    def key(self):
        return self.instance, self.operation.name

    def validate(self, value):
        if type(value) is not self.operation.response or not self.operation.post(self.arg, value):
            raise Rejected(f"invalid response to {self.key}")


@dataclass(frozen=True)
class Done:
    value: object


@dataclass(frozen=True)
class Call:
    body: Callable  # delayed computation
    then: Callable = Done


@dataclass(frozen=True)
class Handle:
    body: object
    clauses: dict  # (instance, name) -> (arg, continuation) -> term
    returns: Callable = Done


@dataclass(frozen=True)
class Resource:
    """Install a linear obligation. Both disposers produce computations."""

    body: object
    finish: Callable
    cancel: Callable


@dataclass(frozen=True)
class Resume:
    continuation: object
    response: object


@dataclass(frozen=True)
class Cancel:
    continuation: object
    answer: object


@dataclass(eq=False)
class _Clause:
    request: Request
    frames: tuple
    state: str = "fresh"


@dataclass(frozen=True)
class _Back:
    clause: _Clause


@dataclass(frozen=True)
class _Cleanup:
    after: object


@dataclass(frozen=True)
class _Unwind:
    # The target delimiter is included. Skip its return clause on cancellation.
    delimiter: Handle
    value: object


@dataclass(frozen=True)
class Suspended:
    request: Request


@dataclass(frozen=True)
class OutOfFuel:
    pass


class Machine:
    def __init__(self, term, *, expose=(), limits=None):
        self.term = term
        self.stack = []
        self.expose = set(expose)
        self.limits = {} if limits is None else dict(limits)
        self.counts = Counter()
        self.events = []
        self.signatures = {}

    def run(self, fuel=1000):
        for _ in range(fuel):
            if self.stopped():
                break
            self.step()
        return self.term if self.stopped() else OutOfFuel()

    def stopped(self):
        return isinstance(self.term, Suspended) or (isinstance(self.term, Done) and not self.stack)

    def supply(self, ticket, reply):
        if not isinstance(ticket, Suspended) or self.term is not ticket:
            raise Rejected("stale suspension")
        ticket.request.validate(reply)
        self.events.append(("supply", ticket.request.key, reply))
        self.term = Done(reply)

    def step(self):
        term = self.term
        if self.stopped():
            raise Rejected("no transition")
        if isinstance(term, Done):
            self._return(self.stack.pop(), term.value)
        elif isinstance(term, Call):
            self.stack.append(term.then)
            self.term = term.body()
        elif isinstance(term, (Handle, Resource)):
            self.stack.append(term)
            self.term = term.body
        elif isinstance(term, Request):
            self._dispatch(term)
        elif isinstance(term, (Resume, Cancel)):
            self._use(term)
        elif isinstance(term, _Unwind):
            self._unwind(term)
        else:
            raise Rejected(f"unknown term {type(term)}")

    def _return(self, frame, value):
        if isinstance(frame, Handle):
            self.term = frame.returns(value)
        elif isinstance(frame, Resource):
            self.stack.append(_Cleanup(Done(value)))
            self.term = frame.finish()
        elif isinstance(frame, _Cleanup):
            self.term = frame.after
        elif isinstance(frame, _Back):
            frame.clause.state = "used"
            self.term = Done(value)
        elif isinstance(frame, _Clause):
            if frame.state not in ("used", "cancelled"):
                raise Rejected("continuation left undisposed")
            frame.state = "closed"
            frame.frames = ()
            self.term = Done(value)
        else:
            self.term = frame(value)

    def _dispatch(self, request):
        key = request.key
        op = request.operation
        if self.signatures.setdefault(op.name, op) != op:
            raise Rejected("inconsistent operation signature")
        if not op.pre(request.arg):
            raise Rejected(f"precondition failed for {key}")
        self.counts[key] += 1
        self.events.append(("request", key, request.arg))
        if key in self.limits and self.counts[key] > self.limits[key]:
            raise Rejected(f"over budget for {key}")
        for j in reversed(range(len(self.stack))):
            frame = self.stack[j]
            if isinstance(frame, Handle) and key in frame.clauses:
                k = _Clause(request, tuple(self.stack[j:]))
                # Handler code executes outside its delimiter. Re-performing
                # the operation therefore delegates to the next outer scope.
                del self.stack[j:]
                self.stack.append(k)
                self.term = frame.clauses[key](request.arg, k)
                return
        if key not in self.expose:
            raise Rejected(f"unhandled {key}")
        self.events.append(("suspend", key))
        self.term = Suspended(request)

    def _use(self, term):
        k = term.continuation
        if not isinstance(k, _Clause) or k not in self.stack:
            raise Rejected("continuation outside its clause")
        mode = k.request.operation.mode
        if isinstance(term, Cancel):
            if k.state != "fresh" or mode == "once":
                raise Rejected("cannot cancel")
            k.state = "cancelled"
            self.events.append(("cancel", k.request.key))
            self.stack.extend(k.frames)
            self.term = _Unwind(k.frames[0], term.answer)
            return
        if k.state != "fresh" and not (k.state == "used" and mode == "sequential"):
            raise Rejected("cannot resume")
        if mode == "sequential" and any(
            isinstance(f, (Resource, _Clause, _Back, _Cleanup)) for f in k.frames
        ):
            raise Rejected("linear capture in repeatable continuation")
        k.request.validate(term.response)
        k.state = "running"
        self.events.append(("resume", k.request.key, term.response))
        self.stack.append(_Back(k))
        self.stack.extend(k.frames)
        self.term = Done(term.response)

    def _unwind(self, term):
        frame = self.stack.pop()
        if frame is term.delimiter:
            self.term = Done(term.value)
        elif isinstance(frame, Resource):
            self.stack.append(_Cleanup(term))
            self.term = frame.cancel()
        elif isinstance(frame, (_Clause, _Back, _Cleanup)):
            raise Rejected("cancellation crosses a live continuation")
        # Otherwise, discard an ordinary caller or bypass the return clause.


def direct(interpret):
    return lambda arg, k: Resume(k, interpret(arg))


def key(op, instance="default"):
    return instance, op.name


def bind(term, then):
    return Call(lambda: term, then)
