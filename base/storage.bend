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
