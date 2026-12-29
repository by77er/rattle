# SPDX-License-Identifier: Apache-2.0
"""Repack typed facts in the compiler model's flat tables, without renumbering types.

Only the backing arrays of names and slices are repacked. None of the
renderer’s normalized term order, body traversal or place expansion is used.
"""
import json


IMPORTS = '''from Rattle.body.specs.Storage use is_built, is_planned, stored, awaits_in
from Rattle.body.specs.Types.Function use Function
from Rattle.body.specs.Types.FunctionCoroutine use Coroutine
from Rattle.body.specs.Writer.Keeping use holds_kept
from Rattle.body.specs.Meaning use body_at, place_of
from Rattle.body.types use
    function-Tables as Tables, function-Home as Home, place-Step as Step,
    statement-Operand as Operand, statement-Statement as Statement, statement-Rvalue as Rvalue,
    statement-Callee as Callee, statement-Note as Note, statement-BinaryOp as BinaryOp,
    statement-UnaryOp as UnaryOp
from Rattle.typed_link.specs.Build use extent, node, points, ty, var, place
from Rattle.typed_link.specs.Known use Known
from Rattle.typed_link.specs.Lowers use typed_coroutine_with, listing
from Rattle.typed_link.specs.Order use reads, visit
from Rattle.typed_link.specs.Terms use is_marker, number, shows, term_of
from Rattle.types.specs.Layout.Storage use Table, no_levels
from Rattle.types.specs.Table use node_at
from Rattle.types.types use head-Head as Head, head-Scalar as Scalar, head-IntTy as IntTy,
    head-Lifetime as Lifetime, head-Access as Access, item-parameters-Outlives as Outlives,
    item-parameters-Parameter as Parameter,
    lang-LangItem as LangItem, definition-Variance as Variance
use Rattle.typed_link.specs.Quoted as Q
from native.Bool use eqb
from std.Bool use false, true, ◌||◌, cond
from std.List use [], ◌∷◌
from std.Option use none, some
from std.Path use refl, ◌≡◌
'''


def listing(values):
    return '(' + ' ∷ '.join([*values, '[]']) + ')'


def text(name):
    return list(map(str, json.loads(name).encode('ascii')))


def lifetimes(token):
    return ['Lifetime.Inferred' if s == '_' else 'Lifetime.Declared ' + str(int(s))
            for s in token[1:-1].split(',')[:-1]]


def push(buffer, values):
    first = len(buffer)
    buffer.extend(values)
    return f'extent {first} {len(buffer)}'


def operand(xs):
    kind = xs.pop(0)
    index = xs.pop(0)
    if kind == 'constant':
        return f'Operand.Constant (ty {index}) {xs.pop(0)}'
    return f'Operand.{kind.title()} (var {index})'


def type_table(entries):
    children, lives, terms = [], [], []
    for kind, value, life, *args in entries:
        c, l = len(children), len(lives)
        children.extend('ty ' + n for n in args)
        lives.extend(lifetimes(life))
        if kind == 'scalar':
            scalar = {'Unit':'Scalar.Unit', 'Bool':'Scalar.Bool',
                      'Int(U8)':'(Scalar.Int IntTy.U8)', 'Int(U16)':'(Scalar.Int IntTy.U16)',
                      'Int(U32)':'(Scalar.Int IntTy.U32)', 'Int(U64)':'(Scalar.Int IntTy.U64)',
                      'Int(Usize)':'(Scalar.Int IntTy.Usize)'}[value]
            head = f'Head.Scalar {scalar}'
        elif kind == 'bound':
            head = f'Head.Bound true 0 {value}'
        elif kind in ('parameter', 'number', 'part', 'apply', 'binding'):
            head = f'Head.{kind.title()} {value}'
        elif kind == 'tuple':
            head = 'Head.Tuple'
        elif kind == 'function':
            head = f'Head.Function {value} false'
        elif kind == 'reference':
            head = f'Head.Reference Access.{value}'
        else:
            name = {'named':'Named', 'marker':'BuiltIn', 'impl':'Impl'}[kind]
            head = f'Head.{name} {value}'
        terms.append(f'record {{ head = {head}; children_start = {c}; children_end = {len(children)}; '
                     f'lifetimes_start = {l}; lifetimes_end = {len(lives)} }}')
    return (f'record {{ entries = {listing(terms)}; children = {listing(children)}; '
            f'lifetimes = {listing(lives)}; levels = no_levels }}')


def places(rows):
    roots, variables, children, earlier = {}, {}, {}, {}
    flags = {p:i for i, (p,) in enumerate(rows['flag'])}
    for i, (_, kind, parent, *_) in enumerate(rows['place']):
        if kind == 'variable':
            variables[str(i)] = parent
            roots[int(parent)] = f'place {i}'
        else:
            variables[str(i)] = variables[parent]
            if parent in children:
                earlier[i] = children[parent]
            children[parent] = i
    entries = []
    for i, (ty, kind, parent, *args) in enumerate(rows['place']):
        if kind == 'field':
            step = f'(Step.Field {args[0]})'
        elif kind == 'payload':
            step = f'(Step.Payload {args[0]} {args[1]})'
        else:
            step = 'Step.Deref'
        sibling = f'some (place {earlier[i]})' if i in earlier else 'none'
        via = 'none' if kind == 'variable' else f'some (place {parent}, {step})'
        last = f'some (place {children[str(i)]})' if str(i) in children else 'none'
        flag = f'some {flags[str(i)]}' if str(i) in flags else 'none'
        entries.append(f'record {{ root = var {variables[str(i)]}; ty = ty {ty}; from = {via}; '
                       f'last_child = {last}; earlier_sibling = {sibling}; flag = {flag} }}')
    return (f'record {{ entries = {listing(entries)}; '
            f'roots = {listing(roots[i] for i in range(len(roots)))} }}')


def body_tables(rows):
    variables, names, lives, callees, operands, types = [], [], [], [], [], []

    arms, keys = [], []

    def site(start, size, label):
        name = push(names, text(label))
        return f'record {{ span = record {{ start = {start}; len = {size} }}; name = {name} }}'

    def vars_of(xs):
        return 'record { field-0 = ' + push(variables, ('var ' + x for x in xs)) + ' }'

    def operands_of(args):
        words = []
        while args:
            words.append(operand(args))
        return 'record { field-0 = ' + push(operands, words) + ' }'

    def statement(op, x=None, *args):
        args = list(args)
        if op in ('block', 'loop'):
            return f'{op.title()} (points {x} {args[0]})'
        if op == 'exit':
            return f'Exit {x}'
        if op == 'unpack':
            return f'Unpack (place {x}) {args[0]}'
        if op == 'freeze':
            return f'Note (Note.Freeze (var {x}) (place {args[0]}))'
        if op == 'unreachable':
            return 'Unreachable'
        if op == 'switch':
            start, end, *rest = args
            entries = []
            while rest:
                first, last, values, *rest = rest
                extent = push(keys, values[1:-1].split(',')[:-1])
                entries.append(f'record {{ keys = {extent}; body = points {first} {last} }}')
            return (f'Switch (place {x}) (record {{ field-0 = {push(arms, entries)} }}) '
                    f'(points {start} {end})')
        if op == 'ascribe':
            variance, ty = args
            return f'Note (Note.Ascribe (place {x}) Variance.{variance} (ty {ty}))'
        if op == 'scope':
            return f'Scope ({vars_of(args[1:])}) (points {x} {args[0]})'
        if op == 'branch':
            y, z, end, *cond = args
            return f'Branch ({operand(cond)}) (points {x} {y}) (points {z} {end})'
        if op == 'borrow':
            access, p = args
            return f'Assign (var {x}) (Rvalue.Borrow Access.{access} (place {p}))'
        if op in ('read', 'take'):
            return f'Assign (var {x}) (Rvalue.{op.title()} (place {args[0]}))'
        if op == 'operand':
            return f'Assign (var {x}) (Rvalue.Operand ({operand(args)}))'
        if op == 'construct':
            return f'Assign (var {x}) (Rvalue.Construct {args[0]} ({operands_of(args[1:])}))'
        if op == 'static':
            return f'Assign (var {x}) (Rvalue.BorrowStatic {args[0]})'
        if op == 'cast':
            return f'Assign (var {x}) (Rvalue.Cast ({operand(args)}))'
        if op == 'unary':
            return f'Assign (var {x}) (Rvalue.Unary UnaryOp.{args.pop(0)} ({operand(args)}))'
        if op in ('binary', 'add'):
            operation = 'Add' if op == 'add' else args.pop(0)
            return (f'Assign (var {x}) (Rvalue.Binary BinaryOp.{operation} '
                    f'({operand(args)}) ({operand(args)}))')
        if op in ('call', 'method'):
            if op == 'method':
                witness, trait, index, lifetimes_arg, *rest = args
                target = f'Method (ty {witness}) {trait} {index}'
            else:
                function, lifetimes_arg, *rest = args
                target = f'Function {function}'
            caller = push(lives, lifetimes(lifetimes_arg))
            callee = len(callees)
            terms = []
            if rest and rest[0].startswith('['):
                terms = rest.pop(0)[1:-1].split(',')[:-1]
            term_slice = push(types, ('ty ' + t for t in terms))
            callees.append(f'Callee.{target} (record {{ lifetimes = {caller}; terms = {term_slice} }})')
            return f'Call (var {x}) (record {{ field-0 = {callee} }}) ({operands_of(rest)})'
        if op == 'return':
            return f'Return ({operand([x, *args])})'
        if op == 'write':
            return f'Write (place {x}) ({operand(args)})'
        if op == 'drop':
            return f'Drop (place {x}) (ty {args[0]})'
        if op == 'reserve':
            return f'Note (Note.Reserve (var {x}) (place {args[0]}))'
        if op == 'mention':
            return f'Note (Note.Mention (place {x}))'
        if op == 'find':
            return f'Note (Note.Find (var {x}))'
        if op == 'ends':
            return f'Note (Note.Ends (var {x}))'
        if op == 'await':
            child, polled, witness, state, start, end, *kept = args
            return (f'Await (record {{ destination = var {x}; future = var {child}; polled = var {polled}; '
                    f'witness = ty {witness}; state = {state}; kept = {vars_of(kept)} }}) (points {start} {end})')
        raise ValueError(op)

    declarations = listing(
        f'record {{ site = {site(*at)}; ty = ty {t}; is_mutable = {m}; is_pinned = {p}; home = Home.{h} }}'
        for t, m, p, h, *at in rows['var'])
    nodes = listing(f'node {n} (Statement.{statement(*args)})' for n, _, _, _, *args in rows['stmt'])
    sites = listing(site(*row[1:4]) for row in rows['stmt'])
    return f'''record {{
  nodes = {nodes}; sites = {sites}; declarations = {declarations};
  places = {places(rows)}; arms = {listing(arms)}; keys = {listing(keys)};
  operands = {listing(operands)}; variables = {listing(variables)}; types = {listing(types)};
  lifetimes = {listing(lives)}; callees = {listing(callees)}; written_levels = no_levels;
  names = {listing(names)}; flagged = {listing('place ' + p for p, in rows['flag'])};
  must_move = {listing('place ' + p for p, in rows['linear'])}; has_freezes = {rows['freezes'][0][0] if rows['freezes'] else 'false'}
}}'''


def raw(rows, *, impl_shows=None, own_method='λ _ _ _. none'):
    stack = bool(rows.get('stack'))
    if stack:
        [(id, count, result, lo, hi, cancel, end)] = rows['stack']
        if cancel != end:
            raise ValueError('unexpected cancellation body')
    else:
        [(id, count, result, frame, poll, linear, lo, hi, cancel, end)] = rows['frame']
    if hi != cancel or int(end) != len(rows['stmt']):
        raise ValueError('expected cancellation immediately after the body')
    # For type numbering the supported fragment uses the bare-pointer IDs
    # and marker predicate, including explicit impls of marker traits.
    markers = {x for kind, x, *_ in rows['type'] if kind == 'marker'}
    markers.update(trait for trait, in rows['marker_trait'])
    if impl_shows is None:
        shows = 'none'
        for impl, trait in dict(rows['implements']).items():
            shows = f'(cond (eqb x {impl}) (some {trait}) {shows})'
        impl_shows = 'λ x. ' + shows
    marker = ' || '.join([*(f'eqb x {m}' for m in sorted(markers)), 'false'])
    lang = ' '.join(f'LangItem.{key} ↦ some {value} |' for key,value in rows['lang'])
    parameters = listing(f'Parameter.«Type» {listing(text(value))}' if kind == 'type'
                         else f'Parameter.Witness (ty {value})' for kind, value in rows['parameter'])
    inherited = rows['inherited'][0][0] if rows['inherited'] else '0'
    bounds = listing(f'Outlives.Lifetime (Lifetime.Declared {a}) (Lifetime.Declared {b})'
                     for a,b in rows['outlives'])
    common = f'''
abbrev pub known_{id} : Known
known_{id} = record {{
  lang = λ x. elim x [ {lang} _ ↦ none ];
  is_marker = λ x. {marker}; part_shows = λ _ _. none;
  impl_shows = {impl_shows}; own_method = {own_method};
  has_item = λ _. false; implementation = λ _. none
}}

abbrev pub tables_{id} : Tables
tables_{id} = {body_tables(rows)}

abbrev pub function_{id} : Function
unfolding is_built
function_{id} = record {{
  table = {type_table(rows['type'])};
  generics = record {{
    lifetimes = {listing(listing(text(name)) for name, in rows['lifetime'])};
    parameters = {parameters}; outlives = {bounds}; defaults = []; inherited = {inherited};
    imported = []; unwritten = []; maybe_sized = []; levels = record {{ bound = none }}; const_types = []
  }};
  parameter_count = {count}; result = ty {result}; body = points {lo} {hi}; tables = tables_{id};
  is_built = refl
}}

'''
    if stack:
        return common + f'''
pub link_{id} : typed known_{id} function_{id} ≡ Q.typed_{id}
unfolding listing reads visit number shows is_marker term_of node_at body_at place_of function_{id} Rattle.base.specs.Item.child_id
link_{id} = refl
'''
    return common + f'''abbrev pub raw_{id} : Coroutine
unfolding is_planned holds_kept function_{id}
raw_{id} = record {{
  function = function_{id}; frame = ty {frame}; poll = ty {poll};
  shared = {listing(f'(ty {t}, {listing("var " + x for x in xs)})' for t,*xs in rows['shared'])};
  is_linear = {linear}; fields = {listing('var ' + x for x in rows['fields'][0])};
  awaits = awaits_in tables_{id}.nodes;
  is_planned = refl; lists_awaits = refl; holds_kept = refl
}}

pub link_{id} : typed_coroutine_with known_{id} raw_{id} [] ≡ Q.typed_{id}
unfolding listing reads visit number shows is_marker term_of node_at body_at place_of raw_{id} function_{id} Rattle.base.specs.Item.child_id
link_{id} = refl
'''
