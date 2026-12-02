import Base
import ./numbers.bend as N

# Nonempty subtrees have three possible branch shapes. No constructor
# represents two empty children; deleting the last leaf collapses the prefix.
type Fork<-A: Data> is Data:
  OnlyLeft{left: A}
  OnlyRight{right: A}
  TwoSides{left: A, right: A}

def Node(n: Nat, V: Data) -> Data:
  match n:
    case 0n:
      V
    case 1n+p:
      Fork<Node(p, V)>

def Trie(n: Nat, V: Data) -> Data:
  Maybe<&2, Node(n, V)>

def branch(-A: Data, left: Maybe<&2, A>, right: Maybe<&2, A>) -> Maybe<&2, Fork<A>>:
  match left right:
    case None{} None{}:
      None{}
    case Some{a} None{}:
      Some{OnlyLeft{a}}
    case None{} Some{b}:
      Some{OnlyRight{b}}
    case Some{a} Some{b}:
      Some{TwoSides{a, b}}

def child(-A: Data, right: Bool, m: Maybe<&2, Fork<A>>) -> Maybe<&2, A>:
  match right m:
    case False{} Some{OnlyLeft{x}}: Some{x}
    case False{} Some{TwoSides{x, y}}: Some{x}
    case False{} m0: None{}
    case True{} Some{OnlyRight{y}}: Some{y}
    case True{} Some{TwoSides{x, y}}: Some{y}
    case True{} m0: None{}

def Trie.at(n: Nat, -V: Data, m: Trie(n, V), k: Word(n)) -> Maybe<&2, V>:
  match n:
    case 0n:
      m
    case 1n+p:
      match k:
        case WCon{bit, tail}:
          Trie.at(p, V, child(Node(p, V), bit, m), tail)

def Trie.put(n: Nat, -V: Data, +m: Trie(n, V), k: Word(n), v: Maybe<&2, V>) -> Trie(n, V):
  match n:
    case 0n:
      v
    case 1n+p:
      match k:
        case WCon{False{}, tail}:
          branch(Node(p, V), Trie.put(p, V, child(Node(p, V), False{}, m), tail, v), child(Node(p, V), True{}, m))
        case WCon{True{}, tail}:
          branch(Node(p, V), child(Node(p, V), False{}, m), Trie.put(p, V, child(Node(p, V), True{}, m), tail, v))

def branch.left(-A: Data, l: Maybe<&2, A>, r: Maybe<&2, A>) -> {child(A, False{}, branch(A, l, r)) == l : Maybe<&2, A>}:
  match l r:
    case None{} None{}: {==}
    case None{} Some{y}: {==}
    case Some{x} None{}: {==}
    case Some{x} Some{y}: {==}

def branch.right(-A: Data, l: Maybe<&2, A>, r: Maybe<&2, A>) -> {child(A, True{}, branch(A, l, r)) == r : Maybe<&2, A>}:
  match l r:
    case None{} None{}: {==}
    case None{} Some{y}: {==}
    case Some{x} None{}: {==}
    case Some{x} Some{y}: {==}

def Trie.at_put(n: Nat, -V: Data, +m: Trie(n, V), +k: Word(n), +v: Maybe<&2, V>) -> {Trie.at(n, V, Trie.put(n, V, m, k, v), k) == v : Maybe<&2, V>}:
  match n:
    case 0n:
      {==}
    case 1n++p:
      match k:
        case WCon{False{}, +tail}:
          +l = child(Node(p, V), False{}, m)
          +r = child(Node(p, V), True{}, m)
          +updated = Trie.put(p, V, l, tail, v)
          %Equal.sym(Trie(p, V), child(Node(p, V), False{}, branch(Node(p, V), updated, r)), updated,
            branch.left(Node(p, V), updated, r)) : {Trie.at(p, V, _, tail) == v : Maybe<&2, V>}
          Trie.at_put(p, V, l, tail, v)
        case WCon{True{}, +tail}:
          +l = child(Node(p, V), False{}, m)
          +r = child(Node(p, V), True{}, m)
          +updated = Trie.put(p, V, r, tail, v)
          %Equal.sym(Trie(p, V), child(Node(p, V), True{}, branch(Node(p, V), l, updated)), updated,
            branch.right(Node(p, V), l, updated)) : {Trie.at(p, V, _, tail) == v : Maybe<&2, V>}
          Trie.at_put(p, V, r, tail, v)

# A balance map stores positive balances; zero is the absent value. The
# sum visits populated branches only, independently of the address space.
def Trie.node_sum(n: Nat, m: Node(n, N.Positive)) -> N.Num:
  match n:
    case 0n:
      N.NPos{m}
    case 1n++p:
      match m:
        case OnlyLeft{x}:
          Trie.node_sum(p, x)
        case OnlyRight{y}:
          Trie.node_sum(p, y)
        case TwoSides{x, y}:
          N.Num.add(Trie.node_sum(p, x), Trie.node_sum(p, y))

def Trie.sum(n: Nat, m: Trie(n, N.Positive)) -> N.Num:
  match m:
    case None{}:
      N.NZero{}
    case Some{x}:
      Trie.node_sum(n, x)

def choose(-V: Data, same: Bool, fresh: Maybe<&2, V>, old: Maybe<&2, V>) -> Maybe<&2, V>:
  match same:
    case True{}: fresh
    case False{}: old

def same_key(n: Nat, x: Word(n), y: Word(n)) -> Bool:
  match n:
    case 0n: True{}
    case 1n+p:
      match x y:
        case WCon{False{}, a} WCon{True{}, b}: False{}
        case WCon{True{}, a} WCon{False{}, b}: False{}
        case WCon{False{}, a} WCon{False{}, b}: same_key(p, a, b)
        case WCon{True{}, a} WCon{True{}, b}: same_key(p, a, b)

# Lookup at an arbitrary key, including a different account with a long
# shared prefix. Both replacement and deletion are covered.
def lookup_left(p: Nat, -V: Data, l: Trie(p, V), r: Trie(p, V), k: Word(p)) ->
    {Trie.at(p, V, child(Node(p, V), False{}, branch(Node(p, V), l, r)), k) == Trie.at(p, V, l, k) : Maybe<&2, V>}:
  Equal.cong(Trie(p, V), Maybe<&2, V>, x => Trie.at(p, V, x, k),
    child(Node(p, V), False{}, branch(Node(p, V), l, r)), l, branch.left(Node(p, V), l, r))

def lookup_right(p: Nat, -V: Data, l: Trie(p, V), r: Trie(p, V), k: Word(p)) ->
    {Trie.at(p, V, child(Node(p, V), True{}, branch(Node(p, V), l, r)), k) == Trie.at(p, V, r, k) : Maybe<&2, V>}:
  Equal.cong(Trie(p, V), Maybe<&2, V>, x => Trie.at(p, V, x, k),
    child(Node(p, V), True{}, branch(Node(p, V), l, r)), r, branch.right(Node(p, V), l, r))

def Trie.lookup_update(n: Nat, -V: Data, +m: Trie(n, V), +key: Word(n), +query: Word(n), +v: Maybe<&2, V>) ->
    {Trie.at(n, V, Trie.put(n, V, m, key, v), query) == choose(V, same_key(n, key, query), v, Trie.at(n, V, m, query)) : Maybe<&2, V>}:
  match n:
    case 0n: {==}
    case 1n++p:
      match key query:
        case WCon{False{}, +u} WCon{False{}, +q}:
          +l = child(Node(p, V), False{}, m)
          +r = child(Node(p, V), True{}, m)
          +fresh = Trie.put(p, V, l, u, v)
          Equal.trans(Maybe<&2, V>,
            Trie.at(p, V, child(Node(p, V), False{}, branch(Node(p, V), fresh, r)), q),
            Trie.at(p, V, fresh, q), choose(V, same_key(p, u, q), v, Trie.at(p, V, l, q)),
            lookup_left(p, V, fresh, r, q), Trie.lookup_update(p, V, l, u, q, v))
        case WCon{False{}, +u} WCon{True{}, +q}:
          +l = child(Node(p, V), False{}, m)
          +r = child(Node(p, V), True{}, m)
          +fresh = Trie.put(p, V, l, u, v)
          lookup_right(p, V, fresh, r, q)
        case WCon{True{}, +u} WCon{False{}, +q}:
          +l = child(Node(p, V), False{}, m)
          +r = child(Node(p, V), True{}, m)
          +fresh = Trie.put(p, V, r, u, v)
          lookup_left(p, V, l, fresh, q)
        case WCon{True{}, +u} WCon{True{}, +q}:
          +l = child(Node(p, V), False{}, m)
          +r = child(Node(p, V), True{}, m)
          +fresh = Trie.put(p, V, r, u, v)
          Equal.trans(Maybe<&2, V>,
            Trie.at(p, V, child(Node(p, V), True{}, branch(Node(p, V), l, fresh)), q),
            Trie.at(p, V, fresh, q), choose(V, same_key(p, u, q), v, Trie.at(p, V, r, q)),
            lookup_right(p, V, l, fresh, q), Trie.lookup_update(p, V, r, u, q, v))
