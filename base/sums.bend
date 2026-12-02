import Base
import ./numbers.bend as N
import ./algebra.bend as A
import ./storage.bend as M

def add(x: N.Num, y: N.Num) -> N.Num: N.Num.add(x, y)
def amount(v: Maybe<&2, N.Positive>) -> N.Num:
  match v:
    case None{}: N.NZero{}
    case Some{x}: N.NPos{x}

def swap_tail(+x: N.Num, +y: N.Num, +z: N.Num) -> {add(add(x, y), z) == add(add(x, z), y) : N.Num}:
  Equal.trans(N.Num, add(add(x, y), z), add(x, add(y, z)), add(add(x, z), y),
    A.Num.assoc(x, y, z),
    Equal.trans(N.Num, add(x, add(y, z)), add(x, add(z, y)), add(add(x, z), y),
      Equal.cong(N.Num, N.Num, t => add(x, t), add(y, z), add(z, y), A.Num.comm(y, z)),
      Equal.sym(N.Num, add(add(x, z), y), add(x, add(z, y)), A.Num.assoc(x, z, y))))

def left_delta(+new: N.Num, +old: N.Num, +sibling: N.Num, +have: N.Num, +want: N.Num,
               eq: {add(new, have) == add(old, want) : N.Num}) ->
    {add(add(new, sibling), have) == add(add(old, sibling), want) : N.Num}:
  Equal.trans(N.Num, add(add(new, sibling), have), add(add(new, have), sibling), add(add(old, sibling), want),
    swap_tail(new, sibling, have),
    Equal.trans(N.Num, add(add(new, have), sibling), add(add(old, want), sibling), add(add(old, sibling), want),
      Equal.cong(N.Num, N.Num, t => add(t, sibling), add(new, have), add(old, want), eq),
      swap_tail(old, want, sibling)))

def right_delta(+new: N.Num, +old: N.Num, +sibling: N.Num, +have: N.Num, +want: N.Num,
                eq: {add(new, have) == add(old, want) : N.Num}) ->
    {add(add(sibling, new), have) == add(add(sibling, old), want) : N.Num}:
  Equal.trans(N.Num, add(add(sibling, new), have), add(sibling, add(new, have)), add(add(sibling, old), want),
    A.Num.assoc(sibling, new, have),
    Equal.trans(N.Num, add(sibling, add(new, have)), add(sibling, add(old, want)), add(add(sibling, old), want),
      Equal.cong(N.Num, N.Num, t => add(sibling, t), add(new, have), add(old, want), eq),
      Equal.sym(N.Num, add(add(sibling, old), want), add(sibling, add(old, want)), A.Num.assoc(sibling, old, want))))

def total(p: Nat, m: M.Trie(p, N.Positive)) -> N.Num: M.Trie.sum(p, m)
def side(p: Nat, right: Bool, m: M.Trie(1n+p, N.Positive)) -> M.Trie(p, N.Positive):
  M.child(M.Node(p, N.Positive), right, m)
def glue(p: Nat, l: M.Trie(p, N.Positive), r: M.Trie(p, N.Positive)) -> M.Trie(1n+p, N.Positive):
  M.branch(M.Node(p, N.Positive), l, r)

def glue_sum(p: Nat, l: M.Trie(p, N.Positive), r: M.Trie(p, N.Positive)) ->
    {total(1n+p, glue(p, l, r)) == add(total(p, l), total(p, r)) : N.Num}:
  match l r:
    case None{} None{}: {==}
    case None{} Some{y}: {==}
    case Some{x} None{}:
      Equal.sym(N.Num, add(M.Trie.node_sum(p, x), N.NZero{}), M.Trie.node_sum(p, x), N.Num.add_zero(M.Trie.node_sum(p, x)))
    case Some{x} Some{y}: {==}

def split_sum(p: Nat, m: M.Trie(1n+p, N.Positive)) ->
    {total(1n+p, m) == add(total(p, side(p, False{}, m)), total(p, side(p, True{}, m))) : N.Num}:
  match m:
    case None{}: {==}
    case Some{M.OnlyLeft{x}}:
      Equal.sym(N.Num, add(M.Trie.node_sum(p, x), N.NZero{}), M.Trie.node_sum(p, x), N.Num.add_zero(M.Trie.node_sum(p, x)))
    case Some{M.OnlyRight{y}}: {==}
    case Some{M.TwoSides{x, y}}: {==}

def transport(-after: N.Num, -before: N.Num, -x: N.Num, -y: N.Num, -h: N.Num, -w: N.Num,
              e: {after == x : N.Num}, f: {before == y : N.Num}, d: {add(x, h) == add(y, w) : N.Num}) ->
    {add(after, h) == add(before, w) : N.Num}:
  Equal.trans(N.Num, add(after, h), add(x, h), add(before, w),
    Equal.cong(N.Num, N.Num, t => add(t, h), after, x, e),
    Equal.trans(N.Num, add(x, h), add(y, w), add(before, w), d,
      Equal.cong(N.Num, N.Num, t => add(t, w), y, before, Equal.sym(N.Num, before, y, f))))

# For any key and any old map, the new sum plus the old value equals the
# old sum plus the new value. None is deletion; missing balances are zero.
def sum_update(n: Nat, +m: M.Trie(n, N.Positive), +k: Word(n), +v: Maybe<&2, N.Positive>) ->
    {add(total(n, M.Trie.put(n, N.Positive, m, k, v)), amount(M.Trie.at(n, N.Positive, m, k))) == add(total(n, m), amount(v)) : N.Num}:
  match n:
    case 0n:
      match m v:
        case None{} None{}: {==}
        case Some{x} None{}: {==}
        case None{} Some{y}: {==}
        case Some{x} Some{y}: A.Num.comm(N.NPos{y}, N.NPos{x})
    case 1n++p:
      match k:
        case WCon{False{}, +tail}:
          +l = side(p, False{}, m)
          +r = side(p, True{}, m)
          +updated = M.Trie.put(p, N.Positive, l, tail, v)
          +have = amount(M.Trie.at(p, N.Positive, l, tail))
          transport(total(1n+p, glue(p, updated, r)), total(1n+p, m),
            add(total(p, updated), total(p, r)), add(total(p, l), total(p, r)), have, amount(v),
            glue_sum(p, updated, r), split_sum(p, m),
            left_delta(total(p, updated), total(p, l), total(p, r), have, amount(v), sum_update(p, l, tail, v)))
        case WCon{True{}, +tail}:
          +l = side(p, False{}, m)
          +r = side(p, True{}, m)
          +updated = M.Trie.put(p, N.Positive, r, tail, v)
          +have = amount(M.Trie.at(p, N.Positive, r, tail))
          transport(total(1n+p, glue(p, l, updated)), total(1n+p, m),
            add(total(p, l), total(p, updated)), add(total(p, l), total(p, r)), have, amount(v),
            glue_sum(p, l, updated), split_sum(p, m),
            right_delta(total(p, updated), total(p, r), total(p, l), have, amount(v), sum_update(p, r, tail, v)))
