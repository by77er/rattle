# SPDX-License-Identifier: Apache-2.0
"""Immediate, stack-resident one-shot transfers for synchronous handlers.

Each operation has its own typed action. The remainder is the caller's
ordinary stack frame. A successful call resumes by returning. Refusal takes
the checked Result exit, dropping the same owned locals on the way out.
"""
from textwrap import dedent, indent

from lower import CONTRACT, Diagnostic, NAME, lex, signature, word
from suspend import Program as Reference

RESULT = '::core::result::Result'
OK, ERR = RESULT + '::Ok', RESULT + '::Err'
OPTION = '::core::option::Option'
SOME, NONE = OPTION + '::Some', OPTION + '::None'
NEVER = '::core::convert::Infallible'
ROUTE = '::resumable::Route'
CANCEL = 'RattleScopeCancel'


def tag(key):
    """A distinct zero-sized type for every instance and operation.

    Encode the split so that a_b.c and a.b_c cannot name the same type.
    """
    prefix, _, local = key.rpartition('::')
    owner, member = local.split('.')
    path = f'::{prefix}::' if prefix else ''
    return f'{path}RattleScopeOp{len(owner)}_{owner}_{member}'


def contracts(text):
    """Retain the normal and cancellation postconditions on distinct exits."""
    tokens = lex(text, emitted=True)
    edits = []
    for i, token in enumerate(tokens):
        if token.text not in ('ensures', 'canceled'):
            continue
        j = i + 1
        if word(tokens, j) != '{':
            j += 1
        if word(tokens, j) != '{':
            raise Diagnostic('expected a braced transfer contract')
        group = tokens[j]
        body = text[group.start+1:group.end-1]
        if token.text == 'ensures':
            cases = f'Ok result ↦ ({body}) | Err _ ↦ ⊤'
        else:
            cases = f'Ok _ ↦ ⊤ | Err _ ↦ ({body})'
        if '\n' in body:
            margin = ' ' * (token.start - text.rfind('\n', 0, token.start) - 1)
            clause = ('{\n' + margin + '    elim result [ ' + cases.replace(
                body, '\n' + indent(dedent(body).strip('\n'), margin + '        ') +
                '\n' + margin + '    ') + ' ]\n' + margin + '}')
        else:
            clause = '{ elim result [ ' + cases + ' ] }'
        edits.extend([(token.start, token.end, 'ensures'), (group.start, group.end, clause)])
    for a, b, value in reversed(edits):
        text = text[:a] + value + text[b:]
    return text


def descendants(nodes):
    for node in nodes:
        yield node
        yield from descendants(node.kids)


def mutable_parameters(fn, counters):
    """Recover simple exclusive inputs for reborrowing in a contracted block."""
    nodes = fn.parameters.kids
    bindings = {}
    for i, n in enumerate(nodes):
        if ([t.text for t in nodes[i+1:i+4]] == [':', '&', 'mut']
                and NAME.fullmatch(word(nodes, i+4))
                and (i+5 == len(nodes) or word(nodes, i+5) == ',')):
            bindings[n.text] = nodes[i+4].text
    bindings.update(dict.fromkeys(counters, 'u8'))
    return bindings


class Program(Reference):
    """A separate dependency ABI. Never import an async helper as a transfer."""

    def __init__(self, source, crate='app', deps=()):
        inputs = []
        for dep in deps:
            if dep.get('format') != 'rattle-local-1' or dep['crate'] != dep['row']['crate']:
                raise Diagnostic('expected a local transfer dependency')
            inputs.append(dep['row'])
        super().__init__(source, crate, inputs)

    def summary(self):
        return dict(format='rattle-local-1', crate=self.crate, row=super().summary())

    def emit(self):
        edits = list(self.edits)
        nodes = lex(self.source)
        indices = {n.start: i for i, n in enumerate(nodes)}
        self.index = 0
        for fn in self.functions.values():
            keys = sorted(fn.plan.row)
            env = {op: f'rattle_scope_arg{i}' for i, op in enumerate(keys)}
            self.mutable = mutable_parameters(fn, self.counters(keys))
            if keys:
                self.early_exits(fn, edits)
                pos = indices[fn.keyword.start]
                p, b = signature(nodes, pos)
                types = [CANCEL]
                params = [f'{name}: &mut u8' for name in self.counters(keys)]
                for i, key in enumerate(keys):
                    q, r = self.effects[key]
                    typ = f'RattleScopeAction{i}'
                    types.append(f'{typ}: ::core::ops::FnMut({tag(key)}, {q}) -> {RESULT}<{r}, {CANCEL}>'
                                 ' + ::core::marker::Unconditional + ::core::ops::Drop')
                    params.append(f'{env[key]}: &mut {typ}')
                if p == pos + 2:
                    point = fn.parameters.start
                    edits.append((point, point, '<' + ', '.join(types) + '>'))
                else:
                    point = nodes[p-1].start
                    sep = '' if nodes[p-2].text == ',' else ', '
                    edits.append((point, point, sep + ', '.join(types)))
                point = fn.parameters.end - 1
                sep = ', ' if fn.parameters.kids and fn.parameters.kids[-1].text != ',' else ''
                edits.append((point, point, sep + ', '.join(params)))
                end = next((i for i in range(p+1, b) if nodes[i].text in CONTRACT), b)
                if any(n.text == 'where' for n in nodes[p+1:end]):
                    self.fail(fn.keyword, 'where clauses need the coroutine backend')
                output = '()'
                if end != p+1:
                    if word(nodes, p+1) != '->':
                        self.fail(fn.keyword, 'unknown transfer signature')
                    output = self.source[nodes[p+1].end:nodes[end].start].strip()
                clauses = contracts(self.source[nodes[end].start:fn.body.start])
                edits.append((fn.parameters.end, fn.body.start,
                              f' -> {RESULT}<{output}, {CANCEL}> {clauses}'))
                edits.append((fn.body.start, fn.body.start+1, '{ ' + OK + '({'))
                edits.append((fn.body.end-1, fn.body.end, '}) }'))
            self.transfer(fn.plan, env, CANCEL if keys else None, edits)
        self.output_edits = sorted(edits)
        tags = ''.join(f'\n#[derive(Drop)]\npub struct {tag(key)};\n'
                       for key in sorted(self.effects) if '::' not in key)
        return self.render(edits, 0, len(self.source)) + tags

    def early_exits(self, fn, edits):
        # Only rewrite bare returns whose target is the open helper.
        # Refuse ambiguous contexts, including nested functions and callbacks.
        scopes = fn.plan.scopes
        def tokens(nodes):
            for i, n in enumerate(nodes):
                if any(s.start.start <= n.start < s.end.end for s in scopes):
                    continue
                yield n, word(nodes, i+1)
                yield from tokens(n.kids)

        items = list(tokens(fn.body.kids))
        ambiguous = any(n.text in ('fn', '|', 'async') or
                        (n.text == '!' and following in ('(', '[', '{'))
                        for n, following in items)
        for node, following in items:
            if node.text == 'return' and not ambiguous and following == ';':
                edits.append((node.start, node.end, f'return {OK}(())'))
            elif node.text in ('return', '?'):
                self.fail(node, 'early exits in open helpers need the coroutine backend')

    def transfer(self, body, env, cancel, edits):
        if body.invocations:
            self.fail(body.invocations[0][0], 'an external wait needs the coroutine backend')
        for n, args, target in body.calls:
            if n.start in self.boxed:
                self.fail(n, 'boxed suspension needs the coroutine backend')
            if target in self.effects:
                charge = ''
                if target in self.charges:
                    charge = f'*{self.charges[target]} += 1; '
                if args.kids and args.kids[-1].text == ',':
                    comma = args.kids[-1]
                    edits.append((comma.start, comma.end, ''))
                prefix = '({ let rattle_scope_payload = ' + ('(' if args.kids else '(()')
                edits.append((n.start, args.start+1, prefix))
                edits.append((args.end-1, args.end,
                              f'); {charge}{env[target]}({tag(target)}, rattle_scope_payload) }})?'))
            elif self.needs(target):
                order = self.external[target] if target in self.external else sorted(self.needs(target))
                extra = ', '.join(self.counters(order) + [env[key] for key in order])
                sep = ', ' if args.kids and args.kids[-1].text != ',' else ''
                edits.append((args.end-1, args.end, sep + extra + ')?'))
        for scope in body.scopes:
            self.boundary(scope, env, cancel, edits)

    def boundary(self, scope, env, cancel, edits):
        self.check_counters(scope.body, scope.inside.row)
        residual = scope.residual()
        if residual and not cancel:
            self.fail(scope.start, 'unhandled outer transfer')
        # Each nested boundary adds one layer of Option to the error.
        # None selects this boundary. Some walks past it to the parent.
        required = set(scope.arms) == scope.mandatory
        error = f'{OPTION}<{cancel}>' if residual else (NEVER if required else '()')
        refuse = NONE if residual else '()'
        pre, installed = [], {}
        for key in scope.arms:
            if key not in scope.inside.row:
                self.fail(scope.start, f'no request for {key} in handled block')
        for key in [*scope.arms, *sorted(residual - scope.arms.keys())]:
            self.index += 1
            var = f'rattle_scope_site{self.index}'
            q, r = self.effects[key]
            forward = ''
            if key in residual:
                forward = (f'match {env[key]}({tag(key)}, rattle_scope_arg) {{ {OK}(v) => {OK}(v), '
                           f'{ERR}(e) => {ERR}({SOME}(e)) }}')
            if key not in scope.arms:
                dispatch = forward
            else:
                name, expr = scope.arms[key]
                ret = f'{ROUTE}<{q}, {r}>' if key in scope.forwarded else f'{OPTION}<{r}>'
                if key in scope.mandatory:
                    # The scanner constructs the entire receipt expression.
                    prefix = SOME + '('
                    if not expr.startswith(prefix) or not expr.endswith(')'):
                        self.fail(scope.start, 'invalid mandatory receipt')
                    pre.append(f'let mut {var}_arm = |{name}: {q}| -> {r} {{ {expr[len(prefix):-1]} }}; ')
                    dispatch = f'{OK}({var}_arm(rattle_scope_arg))'
                else:
                    pre.append(f'let mut {var}_arm = |{name}: {q}| -> {ret} {{ {expr} }}; ')
                    if key in scope.forwarded:
                        cases = (f'{ROUTE}::Reply(v) => {OK}(v), {ROUTE}::Cancel => {ERR}({refuse}), '
                                 f'{ROUTE}::Forward(rattle_scope_arg) => {forward}')
                    else:
                        cases = f'{SOME}(v) => {OK}(v), {NONE} => {ERR}({refuse})'
                    dispatch = f'match {var}_arm(rattle_scope_arg) {{ {cases} }}'
            pre.append(f'let mut {var} = |_: {tag(key)}, rattle_scope_arg: {q}| -> {RESULT}<{r}, {error}> '
                       f'{{ {dispatch} }}; let {var}_ref = &mut {var}; ')
            installed[key] = var + '_ref'
        self.transfer(scope.inside, installed, error, edits)
        value = 'rattle_scope_value'
        yes, no = f'{SOME}({value})', NONE
        annotation = ''
        if scope.exits:
            success = scope.exits['return']
            def render(arm):
                local = []
                self.transfer(arm.plan, env, cancel, local)
                return self.render(local, arm.start, arm.end)
            yes = render(success)
            no = render(scope.exits['cancel'])
            ty = ': ' + success.result_type if success.result_type else ''
            yes = f'let {success.name}{ty} = {value}; {yes}'
            annotation = ': ' + success.answer_type if success.answer_type else ''
        if residual:
            refusal = (f'{ERR}({NONE}) => {{ {no} }}, '
                       f'{ERR}({SOME}(e)) => return {ERR}(e)')
        elif required:
            refusal = f'{ERR}(never) => match never {{}}'
        else:
            refusal = f'{ERR}(()) => {{ {no} }}'
        # End handler borrows before executing the exit clauses.
        # A closure capture's .new denotes the end of the original borrow.
        # Reborrow explicit inputs so .new denotes this boundary's return.
        names = {n.text for n in descendants(lex(scope.clauses))}
        inputs = [name for name in self.mutable if name in names]
        params = ', '.join(f'{name}: &mut {self.mutable[name]}' for name in inputs)
        args = ', '.join(inputs)
        start = ('{ let rattle_scope_result = { ' + ''.join(pre) +
                 f'(|{params}| -> {RESULT}<_, {error}> {contracts(scope.clauses)} {{ {OK}({{')
        end = ('}) })(' + args + ') }; ' + f'let rattle_scope_answer{annotation} = match rattle_scope_result {{ '
               f'{OK}({value}) => {{ {yes} }}, {refusal} }}; rattle_scope_answer }}')
        edits.extend([(scope.start.start, scope.body.start+1, start),
                      (scope.body.end-1, scope.end.end, end)])
