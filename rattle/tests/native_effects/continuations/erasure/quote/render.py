# SPDX-License-Identifier: Apache-2.0
"""Quote a small fragment of the typed body, before erasure."""
from collections import defaultdict
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
TOOL = ROOT / 'bazel-bin' / HERE.relative_to(ROOT) / 'typed_body_quote'


PRELUDE = '''use Rattle.body.specs.Syntax as S
use Rattle.body.specs.Types as T
use Rattle.body.specs.Coroutines as C
from Rattle.body.specs.Erasure use LangItems
use RattleLanguage.Syntax as M
from native.Bool use eqb
from std.List use [], ◌∷◌
from std.Bool use true, false, cond, ◌&&◌
from std.Option use some, none
from std.Path use ◌≡◌, refl
'''


def seq(values):
    return '(' + ' ∷ '.join([*values, '[]']) + ')'


def access_name(kind):
    return {'Shared': 'shared', 'Unique': 'unique', 'Pinned': 'pinned',
            'Owning': 'owning', 'OwningPinned': 'owning_pinned'}[kind]


def site(start, length, name):
    if not re.fullmatch(r'"(?:\w*!?|\?)"', name):
        raise ValueError('unsupported site name')
    return f'record {{ start = {start}; length = {length}; name = {name} }}'


def lifetimes(encoded):
    if not re.fullmatch(r'\[(?:(?:_|[0-9]+),)*\]', encoded):
        raise ValueError('unsupported lifetime encoding')
    return ['T.inferred' if n == '_' else f'(T.declared {n})'
            for n in encoded[1:-1].split(',')[:-1]]


def quote(rows, *, decoder=False):
    stack = bool(rows.get('stack'))
    if stack:
        [(creator, count, result, lo, hi, start, end)] = rows['stack']
        if start != end:
            raise ValueError('ordinary function has a cancellation body')
    else:
        [(creator, count, result, frame, poll, linear, lo, hi, start, end)] = rows['frame']
    table = rows['type']
    lang = dict(rows['lang'])
    bare = [lang[k] for k in ('NonNull', 'Table') if k in lang]
    unused = str(2**64 + sum(int(r[1]) for r in table if r[0] == 'named'))
    fields = ['drop', 'future', 'ref_slice', 'mut_slice', 'ref_dyn', 'mut_dyn', 'box_dyn']
    names = ['Drop', 'Future', 'RefSlice', 'MutSlice', 'RefDyn', 'MutDyn', 'BoxDyn']
    constants = ''.join(f'{k} = {lang.get(n, unused)}; ' for k, n in zip(fields, names))
    methods = 'none'
    for impl, index, member in rows['method']:
        methods = f'(cond (eqb x {impl} && eqb i {index}) (some {member}) {methods})'

    # Order.antt lists distinct source terms, including those that erase alike.
    # A marker stays in the typed table but needs no MIR term.
    # It also contributes no edges to the traversal.
    marker_traits = {trait for trait, in rows['marker_trait']}
    marker_impls = {impl for impl, trait in rows['implements'] if trait in marker_traits}
    used = []
    def visit(t):
        if t in used or table[int(t)][0] in ('marker', 'parameter'):
            return
        head, ident, _, *children = table[int(t)]
        if head == 'impl' and ident in marker_impls:
            return
        if head in ('impl', 'tuple', 'part', 'apply') or (head == 'named' and ident not in bare):
            for child in children:
                visit(child)
        used.append(t)

    def value(t):
        if table[int(t)][0] not in ('reference', 'scalar'):
            visit(t)

    def call_args(args):
        target, params, *args = args
        terms = []
        if args and args[0].startswith('['):
            terms = args.pop(0)[1:-1].split(',')[:-1]
        return target, params, terms, args

    # Bounds on the generated frame contribute their argument types before
    # any use in the ordinary function.
    params = rows['parameter']
    for kind, index in ([] if stack else params):
        if kind == 'witness':
            head, trait, lives, *children = table[int(index)]
            if head != 'bound' or not children:
                raise ValueError('expected direct witness')
            for child in children:
                visit(child)
    value(result)
    for t, *_ in rows['place']:
        value(t)
    for _, _, _, _, op, *args in rows['stmt']:
        if op == 'await':
            visit(args[3])
        elif op in ('call', 'method'):
            if op == 'method':
                visit(args[1])
            for t in call_args(args[3:] if op == 'method' else args[1:])[2]:
                visit(t)
        elif op == 'drop':
            visit(args[1])
    if not stack:
        visit(frame)
        visit(poll)
    for t, *_ in rows['shared']:
        value(t)
    # Parameter handles name the parameter directly, with no table entry.
    parameter_ids = {str(i): x for i, (head, x, *_) in enumerate(table) if head == 'parameter'}
    if any(int(x) >= len(params) for x in parameter_ids.values()):
        raise ValueError('parameter index outside generics')
    order = used + [str(i) for i in range(len(table)) if str(i) not in used and str(i) not in parameter_ids]
    num = {**parameter_ids, **{t:str(i) for i, t in enumerate(order, len(params))}}.__getitem__

    def parameter(kind, x):
        if kind == 'type':
            return f'(T.type_parameter {x})'
        if kind == 'witness':
            _, trait, life, *args = table[int(x)]
            ordinary, bindings = [], []
            for arg in args:
                child = table[int(arg)]
                if child[0] == 'binding':
                    _, index, _, target = child
                    if table[int(target)][0] != 'binding':
                        bindings.append(f'({index}, {num(target)})')
                else:
                    ordinary.append(num(arg))
            kind = 'marker' if trait in marker_traits else 'witness'
            return (f'(T.{kind}_parameter (record {{ binds = 0; trait = {trait}; '
                    f'lifetimes = {seq(lifetimes(life))}; arguments = {seq(ordinary)}; bindings = {seq(bindings) if bindings else "[]"} }}))')
        raise ValueError(kind)

    def term(t):
        head, name, lifetime, *children = table[int(t)]
        lives = lifetimes(lifetime)
        if head in ('bound', 'binding'):
            # Bound entries are consumed by parameter_of. On their own
            # Terms.plain_term_of maps them to the no_type sentinel.
            return '(T.dyn [] T.static)'
        if head == 'marker':
            first, *rest = children
            return f'(T.built_in_marker {name} {num(first)} {seq(map(num, rest))})'
        if head == 'number':
            return f'(T.number {name})'
        if head == 'part':
            [witness] = children
            return f'(T.part {num(witness)} {name})'
        if head == 'apply':
            witness, *arguments = children
            return (f'(T.apply {num(witness)} {name} (record {{ lifetimes = {seq(lives)}; '
                    f'terms = {seq(map(num, arguments))} }}))')
        if head == 'function':
            result, *args = children
            return f'(T.function_type {name} {seq(map(num, args))} {num(result)})'
        if head == 'scalar':
            scalar = {'Unit':'M.unit', 'Int(U8)':'(M.int M.u8)', 'Int(U16)':'(M.int M.u16)',
                      'Int(U32)':'(M.int M.u32)', 'Int(U64)':'(M.int M.u64)',
                      'Int(Usize)':'M.usize', 'Bool':'M.bool'}[name]
            return f'(T.scalar {scalar})'
        if head == 'reference':
            [life], [child] = lives, children
            return f'(T.reference {life} T.{access_name(name)} {num(child)})'
        if head == 'tuple':
            head = 'named'
        if head not in ('named', 'impl'):
            raise ValueError(head)
        if head == 'impl' and name in marker_impls:
            head = 'impl_marker'
        return f'(T.{head} {name} (record {{ lifetimes = {seq(lives)}; terms = {seq(map(num, children))} }}))'

    home = {'InLocal':'in_local', 'InFrame':'in_frame', 'OnStack':'on_stack'}
    variables = seq(f'(record {{ site = {site(*at)}; ty = {num(t)}; is_mutable = {mutable}; '
                    f'is_pinned = {pinned}; home = S.{home[h]} }})'
                    for t, mutable, pinned, h, *at in rows['var'])
    places = {}
    for i, (t, kind, index, *args) in enumerate(rows['place']):
        if kind == 'variable':
            places[str(i)] = f'(S.variable {index})'
        elif kind == 'field':
            [field] = args
            places[str(i)] = f'(S.field {places[index]} {field} {num(t)})'
        elif kind == 'payload':
            variant, field = args
            places[str(i)] = f'(S.payload {places[index]} {variant} {field} {num(t)})'
        elif kind == 'deref':
            places[str(i)] = f'(S.deref {places[index]} {num(t)})'
        else:
            raise ValueError(kind)

    def operand(op, index, *rest):
        if op == 'constant':
            [bits] = rest
            return f'(S.constant {num(index)} {bits})'
        return f'(S.{op} {index})'

    def operands(words):
        while words:
            width = 3 if words[0] == 'constant' else 2
            yield operand(*words[:width])
            words = words[width:]

    def statement(op, x=None, *a):
        a = list(a)
        if op in ('block', 'loop'):
            return f'S.{op} {body(x,a[0])}'
        if op == 'exit':
            return f'S.exit {x}'
        if op == 'unpack':
            return f'S.unpack {places[x]} {a[0]}'
        if op == 'freeze':
            return f'S.note (S.freeze {x} {places[a[0]]})'
        if op == 'unreachable':
            return 'S.unreachable'
        if op == 'switch':
            arms = f'(S.otherwise {body(*a[:2])})'
            for i in reversed(range(2, len(a), 3)):
                first, last, keys = a[i:i+3]
                arms = f'(S.arm {seq(keys[1:-1].split(",")[:-1])} {body(first,last)} {arms})'
            return f'S.switch {places[x]} {arms}'
        if op == 'ascribe':
            variance, ty = a
            return f'S.note (S.ascribe {places[x]} T.{variance.lower()} {num(ty)})'
        if op == 'scope':
            return f'S.scope {seq(a[1:])} {body(x,a[0])}'
        if op == 'borrow':
            access, p = a
            return f'S.assign {x} (S.borrow T.{access_name(access)} {places[p]})'
        if op == 'return':
            return f'S.return {operand(x,*a)}'
        if op in ('read', 'take'):
            return f'S.assign {x} (S.{op} {places[a[0]]})'
        if op == 'operand':
            return f'S.assign {x} (S.operand {operand(*a)})'
        if op == 'construct':
            return f'S.assign {x} (S.construct {a[0]} {seq(operands(a[1:]))})'
        if op == 'static':
            return f'S.assign {x} (S.borrow_static {a[0]})'
        if op == 'cast':
            return f'S.assign {x} (S.cast {operand(*a)})'
        if op == 'unary':
            operation, *args = a
            unary = {'Not':'M.UnaryOp.not', 'Neg':'M.neg'}[operation]
            return f'S.assign {x} (S.unary {unary} {operand(*args)})'
        if op in ('binary', 'add'):
            operation = 'Add' if op == 'add' else a.pop(0)
            left, right = operands(a)
            if operation in ('Add', 'Sub', 'Mul', 'Div', 'Rem', 'Shl', 'Shr'):
                binary = f'(M.{operation.lower()} M.strict)'
            else:
                binary = 'M.' + operation.replace('Bit', 'Bit_').lower()
            return f'S.assign {x} (S.binary {binary} {left} {right})'
        if op == 'write':
            return f'S.write {places[x]} {operand(*a)}'
        if op in ('call', 'method'):
            target, params, terms, args = call_args(a[2:] if op == 'method' else a)
            callee = f'S.method {num(a[0])} {a[1]} {target}' if op == 'method' else f'S.function {target}'
            lives = lifetimes(params)
            return (f'S.call {x} ({callee} (record {{ lifetimes = {seq(lives) if lives else "[]"}; '
                    f'terms = {seq(map(num, terms)) if terms else "[]"} }})) {seq(operands(args)) if args else "[]"}')
        if op == 'branch':
            return f'S.branch {operand(*a[3:])} {body(x,a[0])} {body(*a[1:3])}'
        if op == 'await':
            future, polled, witness, state, first, last, *kept = a
            return f'S.await {x} {future} {polled} {num(witness)} {state} {seq(kept)} {body(first,last)}'
        if op == 'drop':
            return f'S.drop {places[x]} {num(a[0])}'
        if op == 'find':
            return f'S.note (S.finds {x})'
        if op == 'reserve':
            return f'S.note (S.reserves {x} {places[a[0]]})'
        if op == 'mention':
            return f'S.note (S.mention {places[x]})'
        if op == 'ends':
            return f'S.note (S.ends {x})'
        raise ValueError(op)

    def body(first, last):
        i, stop = int(first), int(last)
        prefix = []
        while i < stop:
            nxt, pos, size, name, *args = rows['stmt'][i]
            if not i < int(nxt) <= stop:
                raise ValueError('inconsistent statement extent')
            prefix.append(f'(S.seq ({site(pos,size,name)}) ({statement(*args)}) ')
            i = int(nxt)
        return '\n      '.join(prefix) + 'S.skip' + ')' * len(prefix)

    language = f'''
abbrev pub lang_{creator} : LangItems
lang_{creator} = record {{
  {constants}
  bare_pointers = {seq(bare)};
  vectors = {seq([lang['Simd']] if 'Simd' in lang else [])};
  free_dyn = {lang.get('DynFree',unused)};
  own_method = λ x i. {methods};
  intrinsics = λ _. none
}}

'''
    function = f'''record {{
    table = record {{
      lifetimes = {seq(x for x, in rows['lifetime'])};
      parameters = {seq(parameter(*row) for row in params) if params else '[]'}; outlives = {seq(f'(T.lifetime_outlives (T.declared {a}) (T.declared {b}))' for a,b in rows['outlives']) if rows['outlives'] else '[]'};
      terms = {seq(map(term,order))};
      in_mir = {len(used)}
    }};
    parameter_count = {count};
    result = {num(result)};
    variables = {variables};
    flagged = {seq(places[p] for p, in rows['flag'])};
    must_move = {seq(places[p] for p, in rows['linear'])};
    body = {body(lo,hi)}
  }}'''
    if stack:
        if decoder:
            record = re.sub(r'"(?:\w*!?|\?)"', r'(decode \g<0>)', function)
            language += f'''
abbrev pub named_{creator} : (String → String) → S.Function
named_{creator} decode = {record}
'''
            function = f'named_{creator} (λ s. text_of (codes s))'
        return language + f'''
abbrev pub typed_{creator} : S.Function
typed_{creator} = {function}

pub lowers_{creator} : (elim (L.lower_function lang_{creator} typed_{creator}) [
    none ↦ false | some _ ↦ true ]) ≡ true
lowers_{creator} = refl
'''
    return language + f'''abbrev pub typed_{creator} : S.Coroutine
typed_{creator} = record {{
  function = {function};
  frame = {num(frame)}; poll = {num(poll)};
  fields = {seq(rows['fields'][0])};
  shared = {seq(f'({num(t)}, {seq(vs)})' for t,*vs in rows['shared'])};
  is_linear = {linear};
  on_cancel = {body(start,end)}
}}

pub lowers_{creator} : (elim (C.lower_coroutine lang_{creator} typed_{creator}) [
    none ↦ false | some _ ↦ true ]) ≡ true
lowers_{creator} = refl
'''


def bodies(text, *, header='frame'):
    groups = []
    for line in text.splitlines():
        kind, *row = line.split()
        if kind == header:
            groups.append(defaultdict(list))
        groups[-1][kind].append(row)
    if not groups:
        raise ValueError('no coroutine' if header == 'frame' else 'no stack body')
    return groups


def render(text):
    return PRELUDE + ''.join(map(quote, bodies(text)))


def collect(source, *, tool=None, crate="app", dependencies=(), std=False, stack=False):
    """Read one crate using the specified .rti/.rtc stems and return its raw records."""
    binary = tool or os.environ.get('TYPED_QUOTE', TOOL)
    libs = ['core', 'os', 'access', 'global', 'alloc', 'heap', 'std'] if std else ['core']
    headers = []
    for stem in [*(ROOT / 'bazel-bin/library' / lib / lib for lib in libs), *dependencies]:
        headers.extend(['--interface', f'{stem}.rti', '--codegen-interface', f'{stem}.rtc'])
    with tempfile.TemporaryDirectory(prefix='quote-body-') as directory:
        facts = Path(directory) / 'body'
        subprocess.run([binary, *(['--stack'] if stack else []), 'mir', '--threads', '1', '--crate-name', crate,
                        '--library-crates', ','.join(libs), *headers, '--output', facts, source],
                       check=True)
        return facts.read_text()


def extract(source, *, tool=None, crate="app", dependencies=()):
    return render(collect(source, tool=tool, crate=crate, dependencies=dependencies))
