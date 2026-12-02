import Base
import ./numbers.bend as N
import ./algebra.bend as A
import ./cancel.bend as K
import ./storage.bend as M
import ./sums.bend as S

def plus(a: N.Num,b: N.Num) -> N.Num: N.Num.add(a,b)
def encode(v: N.Num) -> Maybe<&2,N.Positive>:
  match v:
    case N.NZero{}: None{}
    case N.NPos{x}: Some{x}
def decode_encode(v: N.Num) -> {S.amount(encode(v)) == v : N.Num}:
  match v:
    case N.NZero{}: {==}
    case N.NPos{x}: {==}

def get(n: Nat,m: M.Trie(n,N.Positive),k: Word(n)) -> N.Num: S.amount(M.Trie.at(n,N.Positive,m,k))
def put(n: Nat,m: M.Trie(n,N.Positive),k: Word(n),v: N.Num) -> M.Trie(n,N.Positive): M.Trie.put(n,N.Positive,m,k,encode(v))

def balance_update(+n: Nat,+m: M.Trie(n,N.Positive),+k: Word(n),+v: N.Num) ->
    {plus(S.total(n,put(n,m,k,v)),get(n,m,k)) == plus(S.total(n,m),v) : N.Num}:
  Equal.trans(N.Num,plus(S.total(n,put(n,m,k,v)),get(n,m,k)),plus(S.total(n,m),S.amount(encode(v))),plus(S.total(n,m),v),
    S.sum_update(n,m,k,encode(v)),Equal.cong(N.Num,N.Num,x => plus(S.total(n,m),x),S.amount(encode(v)),v,decode_encode(v)))

def reverse_pair(+t: N.Num,+x: N.Num,+y: N.Num) -> {plus(t,plus(x,y)) == plus(plus(t,y),x) : N.Num}:
  Equal.trans(N.Num,plus(t,plus(x,y)),plus(t,plus(y,x)),plus(plus(t,y),x),
    Equal.cong(N.Num,N.Num,z => plus(t,z),plus(x,y),plus(y,x),A.Num.comm(x,y)),
    Equal.sym(N.Num,plus(plus(t,y),x),plus(t,plus(y,x)),A.Num.assoc(t,y,x)))

# Total liabilities increase by exactly the deposit, even when the caller
# already has a nonzero balance or shares a trie prefix with other keys.
def credit_total(+n: Nat,+m: M.Trie(n,N.Positive),+k: Word(n),+delta: N.Num) ->
    {S.total(n,put(n,m,k,plus(get(n,m,k),delta))) == plus(S.total(n,m),delta) : N.Num}:
  +old = get(n,m,k)
  +new = plus(old,delta)
  +total = S.total(n,m)
  +after = S.total(n,put(n,m,k,new))
  K.cancel_right(old,after,plus(total,delta),Equal.trans(N.Num,plus(after,old),plus(total,new),plus(plus(total,delta),old),
    balance_update(n,m,k,new), reverse_pair(total,old,delta)))

# Removing a whole balance deletes the leaf. The theorem covers an
# arbitrary residual with live evidence licensing that exact subtraction.
def debit_total(+n: Nat,+m: M.Trie(n,N.Positive),+k: Word(n),+rest: N.Num,+pay: N.Num,
                exact: {plus(rest,pay) == get(n,m,k) : N.Num}) ->
    {plus(S.total(n,put(n,m,k,rest)),pay) == S.total(n,m) : N.Num}:
  +old = get(n,m,k)
  +after = S.total(n,put(n,m,k,rest))
  +before = S.total(n,m)
  K.cancel_right(rest,plus(after,pay),before,
    Equal.trans(N.Num,plus(plus(after,pay),rest),plus(after,plus(rest,pay)),plus(before,rest),
      Equal.sym(N.Num,plus(after,plus(rest,pay)),plus(plus(after,pay),rest),reverse_pair(after,rest,pay)),
      Equal.trans(N.Num,plus(after,plus(rest,pay)),plus(after,old),plus(before,rest),
        Equal.cong(N.Num,N.Num,z => plus(after,z),plus(rest,pay),old,exact),balance_update(n,m,k,rest))))

def unchanged(+n: Nat,+m: M.Trie(n,N.Positive),+who: Word(n),+other: Word(n),+v: N.Num,
              different: {M.same_key(n,who,other) == False{} : Bool}) ->
    {get(n,put(n,m,who,v),other) == get(n,m,other) : N.Num}:
  +old = M.Trie.at(n,N.Positive,m,other)
  Equal.cong(Maybe<&2,N.Positive>,N.Num,S.amount,M.Trie.at(n,N.Positive,put(n,m,who,v),other),old,
    Equal.trans(Maybe<&2,N.Positive>,M.Trie.at(n,N.Positive,put(n,m,who,v),other),M.choose(N.Positive,M.same_key(n,who,other),encode(v),old),old,
      M.Trie.lookup_update(n,N.Positive,m,who,other,encode(v)),
      Equal.cong(Bool,Maybe<&2,N.Positive>,b => M.choose(N.Positive,b,encode(v),old),M.same_key(n,who,other),False{},different)))

def updated(+n: Nat,+m: M.Trie(n,N.Positive),+who: Word(n),+v: N.Num) ->
    {get(n,put(n,m,who,v),who) == v : N.Num}:
  Equal.trans(N.Num,get(n,put(n,m,who,v),who),S.amount(encode(v)),v,
    Equal.cong(Maybe<&2,N.Positive>,N.Num,S.amount,M.Trie.at(n,N.Positive,put(n,m,who,v),who),encode(v),M.Trie.at_put(n,N.Positive,m,who,encode(v))),
    decode_encode(v))
