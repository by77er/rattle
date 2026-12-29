#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Opt-in elaboration of scoped effects into Rattle's checked generic calls."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sys


# Only closed primitive arguments have the same meaning in every crate.
PRIMITIVES = set("bool char i8 i16 i32 i64 i128 isize u8 u16 u32 u64 u128 usize".split())


class Diagnostic(ValueError):
    pass


# All edits use original spans. Trivia is skipped for matching but retained in output.
TOKEN = re.compile(r'''//[^\n]*|/\*|\s+|(?:br|r)(?P<hash>\#*)".*?"(?P=hash)
    |b?"(?:\\.|[^"\\])*"|b?'(?:\\.|[^'\\\n])'|'\w+|\w+|::|=>|->|.''', re.S | re.X)
NAME = re.compile(r'[A-Za-z_]\w*')
CLOSE = {'(': ')', '[': ']', '{': '}'}
CONTRACT = {'ensures','requires','always','spec','effects','total_if','panics_only_if','canceled','ghost'}


@dataclass
class Node:
    text: str
    start: int
    end: int
    kids: list[Node] = field(default_factory=list)


def lex(source, *, emitted=False):
    root = Node('', 0, len(source))
    stack = [root]
    i = 0
    while i < len(source):
        match = TOKEN.match(source, i)
        token = match[0]
        begin, i = i, match.end()
        if token.isspace() or token.startswith('//'):
            continue
        if token == '/*':
            depth = 1
            while depth:
                more = re.search(r'/\*|\*/', source[i:])
                if more is None:
                    raise Diagnostic('unterminated comment')
                depth += 1 if more[0] == '/*' else -1
                i += more.end()
            continue
        if token in CLOSE.values():
            if len(stack) == 1 or token != CLOSE[stack[-1].text]:
                raise Diagnostic(f'unbalanced {token} at offset {begin}')
            stack.pop().end = i
            continue
        if token == '"' or (not emitted and token.startswith(("RattleScope", "rattle_scope_"))):
            raise Diagnostic(f'invalid or reserved token {token} at offset {begin}')
        node = Node(token, begin, i)
        stack[-1].kids.append(node)
        if token in CLOSE:
            stack.append(node)
    if len(stack) != 1:
        raise Diagnostic('unclosed group')
    return root.kids


def word(nodes, i):
    return nodes[i].text if 0 <= i < len(nodes) else ''


def path(nodes, i):
    if not NAME.fullmatch(word(nodes, i)):
        raise Diagnostic('expected an effect or function path')
    j = i + 1
    while word(nodes, j) == '::' and NAME.fullmatch(word(nodes, j+1)):
        j += 2
    return ''.join(n.text for n in nodes[i:j]), j


def signature(nodes, i):
    """Indices of parameter list and body, skipping generics and proof clauses."""
    j = i + 2
    if word(nodes, j) == '<':
        depth = 1
        while depth:
            j += 1
            token = word(nodes, j)
            if not token:
                raise Diagnostic('unterminated generic parameter list')
            depth += (token == '<') - (token == '>')
        j += 1
    if word(nodes, j) != '(':
        raise Diagnostic(f'expected parameters on {word(nodes, i+1)}')
    k = j + 1
    while k < len(nodes):
        if nodes[k].text in CONTRACT:
            while k < len(nodes) and nodes[k].text not in ('{',';'):
                k += 1
        elif nodes[k].text in ('{',';'):
            return j, k
        k += 1
    raise Diagnostic(f'missing body on {word(nodes, i+1)}')


@dataclass(frozen=True)
class Binding:
    var: str
    mutable: bool


@dataclass(frozen=True)
class Forward:
    # The residual instance in the enclosing function's argument list.
    # No recursive lookup in the child environment.
    instance: str


@dataclass
class Site:
    node: Node
    args: Node
    target: str
    env: dict[str, Binding | Forward]
    operation: str = ''
    callback_end: int | None = None


@dataclass
class Function:
    name: str
    params: Node
    body: Node
    generic: int | None
    explicit_limit: bool = False
    generic_separator: bool = False
    sites: list[Site] = field(default_factory=list)
    invokes: list[tuple[str, Node]] = field(default_factory=list)
    row: dict[str, bool] = field(default_factory=dict)


class Program:
    def __init__(self, source, crate='app', dependencies=(), *, suspending=None):
        self.mixed = suspending is not None
        self.prefix = 'rattle_scope_'
        self.type_prefix = 'RattleScope'
        self.suspending = set(suspending or ())
        if self.mixed:
            if 'rattle_direct_' in source or 'RattleDirect' in source:
                raise Diagnostic('reserved direct handler prefix')
            self.prefix = 'rattle_direct_'
            self.type_prefix = 'RattleDirect'
        self.source = source
        self.crate = crate
        self.nodes = lex(source)
        self.edits = {}
        self.functions = {}
        self.effects = {}
        self.external = {}
        self.reasons = {}
        self.instances = {}
        self.arguments = {}
        self.counter = 0
        self.callables = {}
        self.tails = {}
        self.formals = {}
        self.applications = []
        self.aliases = {}
        self.modules = set()
        self.import_spans = {}
        self.dependencies = set()
        if not NAME.fullmatch(crate):
            raise Diagnostic('invalid crate name')
        for summary in dependencies:
            dep = summary['crate']
            if (summary.get('format') != 'rattle-scoped-1' or not NAME.fullmatch(dep)
                    or dep == crate or dep in self.dependencies):
                raise Diagnostic(f'invalid or duplicate dependency {dep}')
            self.dependencies.add(dep)
            prefix = dep + '::'
            def imported(name):
                if not all(NAME.fullmatch(piece) for piece in name.split('::')):
                    raise Diagnostic('invalid imported name')
                if name.startswith('crate::'):
                    return prefix + name[7:]
                return name if '::' in name else prefix + name
            def local(name):
                return '::' not in name or (name.startswith('crate::') and name.count('::') > 1)
            for name, ops in summary['effects'].items():
                if not local(name) or any(not NAME.fullmatch(op) or type(m) is not bool
                                                    for op,m in ops.items()):
                    raise Diagnostic('invalid effect declaration')
                self.effects[imported(name)] = ops
            for instance,typ in summary['instances'].items():
                if not local(instance):
                    raise Diagnostic('invalid imported instance')
                self.instances[imported(instance)] = imported(typ)
            for key, args in summary.get('arguments', {}).items():
                if (key not in summary['instances'] or type(args) is not list or not args
                        or any(a not in PRIMITIVES for a in args)):
                    raise Diagnostic('invalid imported effect arguments')
                self.arguments[imported(key)] = args
            for name, tail in summary.get('callbacks',{}).items():
                self.tails[imported(name)] = tail
            for name, arglist in summary.get('callables',{}).items():
                self.callables[imported(name)] = arglist
            for name, row in summary['rows'].items():
                if not local(name) or any(type(m) is not bool for m in row.values()):
                    raise Diagnostic('invalid function row')
                # Sort BEFORE qualifying names. The generated ABI uses the
                # supplying crate's order, which can differ from ours.
                self.external[imported(name)] = {imported(k):row[k] for k in sorted(row)}
                for key, reason in summary.get('reasons', {}).get(name, {}).items():
                    if key not in row or not isinstance(reason, list):
                        raise Diagnostic('invalid requirement origin')
                    self.reasons[imported(name), imported(key)] = reason
        for i,n in enumerate(self.nodes):
            if n.text == 'suspend' and word(self.nodes,i+1) == 'effect':
                if not self.mixed:
                    self.fail(n,'suspending declaration needs the suspension backend')
                self.suspending.add(word(self.nodes,i+2))
        self.headers(self.nodes, "")
        self.resolve_headers()
        if set(self.effects) & self.suspending:
            raise Diagnostic('conflicting suspension and direct effect declarations')
        for f in self.functions.values():
            args = f.params.kids
            bound = {n.text for i,n in enumerate(args)
                     if NAME.fullmatch(n.text) and word(args,i+1) == ':'
                     and (not i or word(args,i-1) in (',','mut'))}
            scope = {n:self.formals.get(f.name, {}).get(n) for n in bound}
            self.scan(f, f.body.kids, {}, scope)
        self.solve()
        for f in self.functions.values():
            for key in f.row:
                if self.instances.get(key,key) not in self.effects:
                    self.fail(f.body,f'missing declaration for {key}')

    def fail(self, node, message):
        line = self.source.count('\n', 0, node.start) + 1
        raise Diagnostic(f'{self.crate}:{line}: {message}')

    def edit(self, a, b, text):
        if a in self.edits:
            raise Diagnostic(f'overlapping elaboration at {a}')
        self.edits[a] = (b, text)

    def record_signature(self,name,nodes,i,p,b):
        # Functions used as callback arguments can be eta expanded without
        # inventing types if their parameters are simple named values.
        parameters = nodes[p].kids
        args = []
        start = 0
        for j in range(len(parameters)+1):
            if j != len(parameters) and word(parameters,j) != ',':
                continue
            if start < j:
                args.append(parameters[start:j])
            start = j+1
        generics = {}
        for j in range(i+2,p):
            if word(nodes,j) in ('Fn','FnOnce','FnMut') and word(nodes,j-1) == ':':
                generics[word(nodes,j-2)] = word(nodes,j)
        tails = {}
        types = []
        for position,arg in enumerate(args):
            if word(arg,1) != ':' or len(arg) < 3:
                return
            if arg[-1].text in generics:
                tails[str(position)] = generics[arg[-1].text]
            types.append(self.source[arg[2].start:arg[-1].end])
        if tails:
            self.tails[name] = tails
            self.formals[name] = {args[int(k)][0].text:k for k in tails}
        # Generic argument types are scoped to the original declaration.
        # Bind fresh closure parameters at the call and let Rattle instantiate
        # them from the higher-order function's callable bounds.
        self.callables[name] = types if p == i+2 else [None] * len(types)

    def callback_sites(self,f,call,args,env,bound):
        # Capture the current lexical interpretation in a closure. The regular
        # Fn/FnMut/FnOnce contract still checks multiplicity and the precondition.
        tails = self.tails.get(call.target,{})
        if not tails:
            return
        assignments = dict.fromkeys(tails)
        self.applications.append((f.name,call,assignments))
        pos = start = 0
        for j in range(len(args)+1):
            if j != len(args) and word(args,j) != ',':
                continue
            k = start
            start = j+1
            pos += 1
            formal = str(pos-1)
            if formal not in tails:
                continue
            if word(args,k) == '&':
                k += 1
                if word(args,k) == 'mut':
                    k += 1
            if k >= j or not NAME.fullmatch(word(args,k)):
                continue
            target,end = path(args,k)
            if target in bound:
                if end == j:
                    assignments[formal] = bound[target]
                continue
            target = self.resolve(f.name, target)
            if end == j and target in self.callables:
                actual = Site(args[k],args[k],target,env,callback_end=args[end-1].end)
                assignments[formal] = actual
                f.sites.append(actual)

    def resolve(self, owner, path):
        # Keep top-level keys backward compatible. Nested declarations have
        # an explicit crate root so a dependency import cannot capture them.
        namespace = owner.rpartition('::')[0]
        if path.startswith('crate::'):
            return path if path.count('::') > 1 else path[7:]
        if path.split('::')[0] in self.dependencies and '::' in path:
            return path
        if namespace:
            path = namespace + '::' + path
        elif '::' in path:
            path = 'crate::' + path
        return self.aliases.get(path, path)

    def trait_path(self, owner, key):
        name = self.instances.get(key, key)
        if '::' in owner and '::' not in name:
            return 'crate::' + name
        return name

    def headers(self, nodes, namespace):
        for index, token in enumerate(nodes):
            if token.text == 'mod' and word(nodes,index+2) == '{':
                mod = word(nodes,index+1)
                if mod in self.dependencies:
                    self.fail(token, f'module conflicts with dependency {mod}')
                self.modules.add(namespace + mod)
        i = 0
        while i < len(nodes):
            tok = nodes[i].text
            name = word(nodes, i+1)
            if tok == 'mod' and word(nodes,i+2) == '{':
                self.headers(nodes[i+2].kids, (namespace or 'crate::') + name + '::')
                i += 3
                continue
            if tok == 'effect' and word(nodes,i-1) == 'suspend':
                i += 3
                continue
            if tok == 'use' and (name in self.dependencies or name == 'crate'
                                 or namespace+name in self.modules):
                imported, end = path(nodes,i+1)
                if name == 'crate' and word(nodes,end) == '::' and word(nodes,end+1) in ('{','*'):
                    # A module file can import ordinary items from a sibling
                    # outside this input. Leave those imports to Rattle.
                    root = imported.split('::')[1:2]
                    if root and root[0] not in self.modules:
                        i = end+2
                        continue
                if word(nodes,end) == 'as':
                    alias = word(nodes,end+1)
                    end += 2
                else:
                    alias = imported.split('::')[-1]
                if word(nodes,end) != ';' or not NAME.fullmatch(alias):
                    self.fail(nodes[i], 'use one qualified import per scoped declaration')
                alias = namespace + alias
                if alias in self.aliases or alias in self.modules:
                    self.fail(nodes[i],f'duplicate scoped import {alias}')
                self.aliases[alias] = self.resolve(alias, imported)
                self.import_spans[alias] = nodes[i].start, nodes[end].end, word(nodes,i-1) == 'pub'
                i = end
            elif tok == 'fn' and NAME.fullmatch(name):
                name = namespace + name
                p,b = signature(nodes,i)
                if name in self.functions:
                    self.fail(nodes[i], f'duplicate function {name}')
                self.record_signature(name,nodes,i,p,b)
                self.functions[name] = Function(name,nodes[p],nodes[b],
                    nodes[p-1].start if p != i+2 else None,
                    any(n.text in ("effects", "spec") for n in nodes[p+1:b]),
                    generic_separator=p != i+2 and nodes[p-2].text not in (",", "<"))
                i = b
            elif tok in ('effect','handler') and NAME.fullmatch(name):
                b = i+2
                while b < len(nodes) and nodes[b].text != '{':
                    b += 1
                if b == len(nodes):
                    self.fail(nodes[i], 'expected declaration body')
                methods = nodes[b].kids
                ops = {}
                j = 0
                while j < len(methods):
                    if methods[j].text != 'fn':
                        j += 1
                        continue
                    op = word(methods,j+1)
                    p,end = signature(methods,j)
                    args = methods[p]
                    if word(args.kids,0) != '&' or word(args.kids,1) not in ('mut','self'):
                        self.edit(args.start,args.start+1,'(&self' + (', ' if args.kids else ''))
                        ops[op] = False
                    else:
                        ops[op] = word(args.kids,1) == 'mut'
                    j = end+1
                if tok == 'effect':
                    name = namespace + name
                    if name in self.effects:
                        self.fail(nodes[i], f'duplicate effect {name}')
                    self.effects[name] = ops
                i = b
            elif tok == 'instance' and NAME.fullmatch(name) and word(nodes,i+2) == ':':
                name = namespace + name
                typ, end = path(nodes,i+3)
                if typ in self.suspending:
                    i = end+1
                    continue
                if word(nodes,end) == '<':
                    args = []
                    while True:
                        end += 1
                        if word(nodes,end) not in PRIMITIVES:
                            self.fail(nodes[i], 'expected primitive instance type argument')
                        args.append(word(nodes,end))
                        end += 1
                        if word(nodes,end) != ',':
                            break
                    if word(nodes,end) != '>':
                        self.fail(nodes[i], 'expected > after instance arguments')
                    self.arguments[name] = args
                    end += 1
                if word(nodes,end) != ';' or name in self.instances or word(nodes,i-1) == 'pub':
                    self.fail(nodes[i], 'invalid effect instance')
                self.instances[name] = typ
                self.edit(nodes[i].start,nodes[end].end,'')
                i = end
            i += 1

    def resolve_headers(self):
        for key in self.aliases:
            if self.aliases[key] in self.instances:
                start, end, public = self.import_spans[key]
                if public:
                    raise Diagnostic('public re-export of an erased instance is unsupported')
                self.edit(start, end, '')
            if key in self.effects or key in self.functions or key in self.instances:
                raise Diagnostic(f'ambiguous scoped name {key}')
        for name,typ in self.instances.items():
            if '::' not in name or name.startswith('crate::'):
                typ = self.resolve(name, typ)
            self.instances[name] = typ
            if typ not in self.effects or name in self.effects:
                raise Diagnostic(f'invalid instance {name} of {typ}')

    def bind(self, f, group, env):
        scope = env.copy()
        installed = set()
        bindings = []
        nodes = group.kids
        i = 0
        while i < len(nodes):
            name, j = path(nodes,i)
            name = self.resolve(f.name, name)
            if self.instances.get(name,name) not in self.effects:
                self.fail(nodes[i],f'unknown effect {name}')
            if name in installed:
                self.fail(nodes[i],f'duplicate handler for {name}')
            installed.add(name)
            if word(nodes,j) != '=>':
                self.fail(nodes[i], 'expected =>')
            j += 1
            end = j
            while end < len(nodes) and nodes[end].text != ',':
                end += 1
            if end == j:
                self.fail(nodes[i], 'missing handler expression')
            if word(nodes,j) == 'forward' and NAME.fullmatch(word(nodes,j+1)):
                target, after = path(nodes,j+1)
                target = self.resolve(f.name, target)
                if after != end or self.instances.get(target,target) not in self.effects:
                    self.fail(nodes[j], f'invalid forwarding target {target}')
                if (self.instances.get(name,name) != self.instances.get(target,target)
                        or self.arguments.get(name) != self.arguments.get(target)):
                    self.fail(nodes[j], f'incompatible forwarding from {name} to {target}')
                # All right-hand sides see the outer scope, even if a sibling
                # binds the same name. Outer forwarding was already resolved.
                scope[name] = env.get(target, Forward(target))
                i = end+1
                continue
            self.counter += 1
            var = f'{self.prefix}{self.counter}'
            expr = self.source[nodes[j].start:nodes[end-1].end]
            if any(n.text in ('perform','handle') for n in nodes[j:end]):
                self.fail(nodes[j],'bind an effectful handler initializer before the block')
            # Installation evaluates each handler exactly once. A borrowed handler
            # remains borrowed for as long as the checked body needs it.
            borrowed = word(nodes,j) == '&'
            mut = word(nodes,j+1) == 'mut' if borrowed else word(nodes,j) == 'mut'
            if not borrowed:
                if mut:
                    expr = expr[len('mut'):]
                expr = ('&mut ' if mut else '&') + '(' + expr + ')'
            bindings.append(f'let {var} = {expr}; ')
            scope[name] = Binding(var,mut)
            i = end+1
        return scope, ''.join(bindings)

    def local_callable(self, f, nodes, start, env, bound):
        # A named function used as a value captures the environment *here*.
        # Later calls may be under a different interpretation. Do not build
        # a fresh adapter at each use, especially for exclusive captures.
        if word(nodes, start) == '&':
            start += 1
            if word(nodes, start) == 'mut':
                start += 1
        if not NAME.fullmatch(word(nodes, start)):
            return None
        target, end = path(nodes, start)
        if word(nodes, end) != ';':
            return None
        if target in bound:
            return bound[target]
        target = self.resolve(f.name, target)
        if target not in self.callables:
            return None
        site = Site(nodes[start], nodes[start], target, env, callback_end=nodes[end-1].end)
        f.sites.append(site)
        return site

    def scan(self, f, nodes, env, outer):
        # Simple let declarations take effect after their initializer, and
        # bindings inside a child group do not escape to its parent.
        bound = dict(outer)
        pending = None
        i = 0
        while i < len(nodes):
            n = nodes[i]
            if n.text == 'let' and word(nodes,i-1) not in ('if','while'):
                k = i + (2 if word(nodes,i+1) == 'mut' else 1)
                if NAME.fullmatch(word(nodes,k)) and word(nodes,k+1) in ('=',':',';'):
                    value = self.local_callable(f, nodes, k+2, env, bound) if word(nodes,k+1) == '=' else None
                    pending = nodes[k].text, value
            elif n.text == ';' and pending is not None:
                bound[pending[0]] = pending[1]
                pending = None
            if n.text == 'handle' and word(nodes,i+1) == '{' and word(nodes,i+2) == 'with':
                if word(nodes,i+3) != '{':
                    self.fail(n,'expected handlers')
                block, handlers = nodes[i+1], nodes[i+3]
                if self.mixed and handlers.kids:
                    start = int(word(handlers.kids,0) == 'forward' and
                                bool(NAME.fullmatch(word(handlers.kids,1))))
                    head,j = path(handlers.kids,start)
                    if word(handlers.kids,j) == '.' or head in ('return','cancel'):
                        # Direct requests in a suspending scope and in its arms
                        # reference the enclosing direct-handler environment.
                        self.scan(f,block.kids,env,bound)
                        self.scan(f,handlers.kids,env,bound)
                        i += 4
                        continue
                child, intro = self.bind(f, handlers, env)
                self.edit(n.start,block.start+1,'{ '+intro+'{')
                self.edit(block.end-1,handlers.end,'} }')
                self.scan(f,block.kids,child,bound)
                i += 4
                continue
            if n.text == 'perform' and NAME.fullmatch(word(nodes,i+1)):
                name,j = path(nodes,i+1)
                name = self.resolve(f.name, name)
                typ = self.instances.get(name,name)
                if typ in self.effects:
                    op = word(nodes,j+1)
                    if word(nodes,j) != '.' or word(nodes,j+2) != '(' or op not in self.effects[typ]:
                        self.fail(n,f'unknown operation {name}.{op}')
                    f.sites.append(Site(n,nodes[j+2],name,env,op))
                    i = j+2
                    continue
                if not self.mixed:
                    self.fail(n, f'unknown effect {name}')
            if NAME.fullmatch(n.text) and word(nodes,i-1) not in ('.','::'):
                name,j = path(nodes,i)
                name = self.resolve(f.name, name)
                if word(nodes,j) == '(' and n.text in bound and j == i+1:
                    if isinstance(bound[n.text], str):
                        f.invokes.append((n.text, nodes[j]))
                    # A local callable masks both free functions and imports.
                    i += 1
                    continue
                if name in self.functions or name in self.external:
                    if word(nodes,j) == '(':
                        f.sites.append(Site(n,nodes[j],name,env))
                        self.callback_sites(f,f.sites[-1],nodes[j].kids,env,bound)
                    elif word(nodes,j) == '::':
                        self.fail(n,'explicit generic arguments on scoped calls are unsupported')
            if n.kids:
                self.scan(f,n.kids,env,bound)
            i += 1

    def needs(self, site):
        if site.operation:
            key = site.target
            return {key:self.effects[self.instances.get(key,key)][site.operation]}
        if site.target in self.functions:
            return self.functions[site.target].row
        return self.external[site.target]

    def solve(self):
        # Positive equations over a finite lattice: absent < shared < exclusive.
        # Scopes subtract a constant set. Cycles therefore reach a least fixed point.
        changed = True
        while changed:
            changed = False
            for f in self.functions.values():
                for site in f.sites:
                    for requested,mut in list(self.needs(site).items()):
                        binding = site.env.get(requested)
                        if isinstance(binding, Binding):
                            if mut and not binding.mutable:
                                self.fail(site.node,f'{requested} needs an exclusive handler')
                            continue
                        key = binding.instance if binding else requested
                        if key not in f.row or (mut and not f.row[key]):
                            if key not in f.row:
                                node = site.node
                                line = self.source.count('\n', 0, node.start) + 1
                                column = node.start - self.source.rfind('\n', 0, node.start)
                                edge = dict(crate=self.crate, function=f.name,
                                            target=f'{requested}.{site.operation}' if site.operation else site.target,
                                            line=line, column=column, start=node.start, end=site.args.end)
                                tail = [] if site.operation else self.reasons.get((site.target,requested),[])
                                self.reasons[f.name,key] = [edge, *tail]
                            f.row[key] = mut
                            changed = True
        if 'main' in self.functions and self.functions['main'].row:
            key = sorted(self.functions['main'].row)[0]
            path = self.reasons['main',key]
            chain = ['main', *(edge['target'] for edge in path)]
            origin = path[-1]
            location = f"{origin['crate']}:{origin['line']}:{origin['column']}"
            raise Diagnostic(f"{location}: unhandled {key} via " + ' -> '.join(chain))

    def residual(self, site):
        # The row is relative to the binding site, which may precede a
        # narrower interpretation around a use of the captured callback.
        row = {}
        for key, exclusive in self.needs(site).items():
            binding = site.env.get(key)
            if isinstance(binding, Binding):
                continue
            residual = binding.instance if binding else key
            row[residual] = exclusive or row.get(residual, False)
        return row

    def instantiated_rows(self):
        # Normalize finite unions of handler requirements, caller variables
        # and opaque expressions. Separate formal positions are independent
        # even when their callable types have identical spellings.
        for owner, call, bindings in self.applications:
            actuals = {}
            required = self.residual(call)
            parameters, opaque = set(), []
            for formal, value in bindings.items():
                if value is None:
                    term = dict(kind='opaque')
                    opaque.append(int(formal))
                elif isinstance(value, str):
                    term = dict(kind='parameter', position=int(value))
                    parameters.add(int(value))
                else:
                    row = self.residual(value)
                    term = dict(kind='function', name=value.target, residual=row)
                    for key, exclusive in row.items():
                        required[key] = exclusive or required.get(key, False)
                actuals[formal] = term
            # Validate each substitution against the simultaneously solved
            # caller, including recursive edges and renamed instances.
            caller = self.functions[owner].row
            for key, exclusive in required.items():
                if key not in caller or (exclusive and not caller[key]):
                    self.fail(call.node, f'{owner} cannot supply callback requirement {key}')
            if any(str(i) not in self.tails.get(owner, {}) for i in parameters):
                self.fail(call.node, 'callback escapes its row parameter scope')
            yield dict(caller=owner, callee=call.target, offset=call.node.start,
                       arguments=actuals, required=dict(handlers=required,
                           parameters=sorted(parameters), opaque=sorted(opaque)))

    def summary(self):
        return dict(format='rattle-scoped-1', crate=self.crate,
                    source_sha256=hashlib.sha256(self.source.encode()).hexdigest(),
                    instances={n:v for n,v in self.instances.items() if '::' not in n or n.startswith('crate::')},
                    arguments={n:v for n,v in self.arguments.items() if '::' not in n or n.startswith('crate::')},
                    effects={n:v for n,v in self.effects.items() if '::' not in n or n.startswith('crate::')},
                    applications=list(self.instantiated_rows()),
                    callbacks={n:v for n,v in self.tails.items() if n in self.functions},
                    callables={n:v for n,v in self.callables.items() if n in self.functions},
                    reasons={n:{k:self.reasons[n,k] for k in f.row} for n,f in self.functions.items()},
                    rows={n:f.row for n,f in self.functions.items()},
                    requests=[dict(function=f.name,instance=s.target,operation=s.operation,
                                    offset=s.node.start) for f in self.functions.values()
                              for s in f.sites if s.operation])

    def emit(self, *, infer_allowances=False):
        edits = dict(self.edits)
        if infer_allowances:
            from allowances import add_candidates
            add_candidates(self, edits)
        for f in self.functions.values():
            env = {}
            types,params = [],[]
            for idx,key in enumerate(sorted(f.row)):
                var = f'{self.prefix}arg{idx}'
                typ = self.trait_path(f.name, key)
                if key in self.arguments:
                    typ += '<' + ', '.join(self.arguments[key]) + '>'
                types.append(f'{self.type_prefix}{idx}: {typ}')
                env[key] = Binding(var,f.row[key])
                borrow = '&mut ' if f.row[key] else '&'
                params.append(f'{var}: {borrow}{self.type_prefix}{idx}')
            if types:
                args = ', '.join(types)
                if f.generic is None:
                    edits[f.params.start] = (f.params.start+1, '<'+args+'>(')
                else:
                    sep = ', ' if f.generic_separator else ''
                    edits[f.generic] = (f.generic,sep+args)
                end = f.params.end-1
                sep = ', ' if f.params.kids and f.params.kids[-1].text != ',' else ''
                edits[end] = (end,sep+', '.join(params))
            for site in f.sites:
                bindings = dict(env)
                for key in self.needs(site):
                    selected = site.env.get(key)
                    if selected is not None:
                        bindings[key] = env[selected.instance] if isinstance(selected, Forward) else selected
                if site.operation:
                    key = site.target
                    typ = self.trait_path(f.name, key)
                    ref = bindings[key].var
                    sep = ', ' if site.args.kids else ''
                    edits[site.node.start] = (site.args.start+1, f'{typ}::{site.operation}({ref}{sep}')
                elif self.needs(site):
                    end = site.args.end-1
                    sep = ', ' if site.args.kids and site.args.kids[-1].text != ',' else ''
                    row = self.needs(site)
                    order = row if site.target in self.external else sorted(row)
                    refs = [bindings[k].var for k in order]
                    if site.callback_end is None:
                        edits[end] = (end,sep+', '.join(refs))
                    else:
                        parameters = self.callables[site.target]
                        names = [f'{self.prefix}p{i}' for i in range(len(parameters))]
                        params = ', '.join(n if not t or site.target in self.external else f'{n}: {t}'
                                           for n,t in zip(names,parameters))
                        actual = ', '.join(names + refs)
                        target = self.source[site.node.start:site.callback_end]
                        edits[site.node.start] = (site.callback_end,
                            f'(|{params}| {{ {target}({actual}) }})')
        output = []
        pos = 0
        for start,(end,text) in sorted(edits.items()):
            if start < pos:
                raise Diagnostic('overlapping scopes')
            output.extend((self.source[pos:start],text))
            pos = end
        code = ''.join(output)+self.source[pos:]
        from receivers import validate
        self.routes = validate(self, code, infer_allowances=infer_allowances)
        return code


def validate_export(current, export):
    # Canonical serialization distinguishes booleans from integers and
    # rejects duplicate keys, including in nested callback requirements.
    raw = Path(export).read_text()
    if raw != json.dumps(current, indent=2, sort_keys=True) + '\n':
        raise Diagnostic(f"stale or altered scoped export for {current['crate']}: {export}")
    return json.loads(raw)


def checked_imports(entries, frontend=Program):
    """Recompute scoped rows in order. Never emit code from a raw JSON type."""
    dependencies = []
    for crate, source, export in entries:
        current = frontend(Path(source).read_text(), crate, dependencies).summary()
        dependencies.append(validate_export(current, export))
    return dependencies


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('-o','--output',type=Path,required=True)
    parser.add_argument('--crate',default='app')
    parser.add_argument('--summary',type=Path)
    parser.add_argument('--dep',action='append',nargs=3,default=[],
                        metavar=('CRATE','SOURCE','SUMMARY'))
    parser.add_argument('--infer-allowances', action='store_true',
                        help='emit proof obligations for candidate operation limits')
    args = parser.parse_args()
    try:
        program = Program(args.input.read_text(),args.crate,checked_imports(args.dep))
        code = program.emit(infer_allowances=args.infer_allowances)
        if args.summary:
            args.summary.write_text(json.dumps(program.summary(),indent=2,sort_keys=True)+'\n')
        args.output.write_text(code)
    except (ValueError,OSError,KeyError) as error:
        sys.exit(f'error: {error}')


if __name__ == '__main__':
    main()
