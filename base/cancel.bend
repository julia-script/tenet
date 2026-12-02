import Base
import ./numbers.bend as N
import ./algebra.bend as A

def succ(n: N.Num) -> N.Num:
  match n:
    case N.NZero{}: N.NPos{N.OneBit{}}
    case N.NPos{x}: N.NPos{N.Positive.inc(x)}

def pred_pos(x: N.Positive) -> N.Num:
  match x:
    case N.OneBit{}: N.NZero{}
    case N.EvenBit{half}: N.Num.bit(True{},pred_pos(half))
    case N.OddBit{half}: N.NPos{N.EvenBit{half}}

def pred(n: N.Num) -> N.Num:
  match n:
    case N.NZero{}: N.NZero{}
    case N.NPos{x}: pred_pos(x)

def pred_inc(p: N.Positive) -> {pred_pos(N.Positive.inc(p)) == N.NPos{p} : N.Num}:
  match p:
    case N.OneBit{}: {==}
    case N.EvenBit{x}: {==}
    case N.OddBit{+x}:
      Equal.cong(N.Num,N.Num,z => N.Num.bit(True{},z),pred_pos(N.Positive.inc(x)),N.NPos{x},pred_inc(x))

def pred_succ(n: N.Num) -> {pred(succ(n)) == n : N.Num}:
  match n:
    case N.NZero{}: {==}
    case N.NPos{x}: pred_inc(x)

def low_join(b: Bool,n: N.Num) -> {N.Num.low(N.Num.bit(b,n)) == b : Bool}:
  match b n:
    case False{} N.NZero{}: {==}
    case False{} N.NPos{x}: {==}
    case True{} N.NZero{}: {==}
    case True{} N.NPos{x}: {==}

def high_join(b: Bool,n: N.Num) -> {N.Num.high(N.Num.bit(b,n)) == n : N.Num}:
  match b n:
    case False{} N.NZero{}: {==}
    case False{} N.NPos{x}: {==}
    case True{} N.NZero{}: {==}
    case True{} N.NPos{x}: {==}

def addp(p: N.Positive,n: N.Num) -> N.Num: N.Num.add(N.NPos{p},n)

def add_even(+p: N.Positive,+n: N.Num) ->
    {addp(N.EvenBit{p},n) == N.Num.bit(N.Num.low(n),addp(p,N.Num.high(n))) : N.Num}:
  match n:
    case N.NZero{}: {==}
    case N.NPos{N.OneBit{}}: {==}
    case N.NPos{N.EvenBit{x}}: {==}
    case N.NPos{N.OddBit{x}}: {==}

def add_odd(+p: N.Positive,n: N.Num) -> {addp(N.OddBit{p},n) == succ(addp(N.EvenBit{p},n)) : N.Num}:
  match n:
    case N.NZero{}: {==}
    case N.NPos{+x}:
      Equal.cong(N.Positive,N.Num,z => N.NPos{z}, A.plus(N.OddBit{p},x), A.inc(A.plus(N.EvenBit{p},x)), A.inc_left(N.EvenBit{p},x))

def undo_digit(f: N.Num -> N.Num,+n: N.Num) -> N.Num:
  N.Num.bit(N.Num.low(n),f(N.Num.high(n)))

# Subtract a positive binary addend. This inverse is used only on exact
# sums. Its recursion depth is the number of bits, even for a 256-bit word.
def undo(p: N.Positive,n: N.Num) -> N.Num:
  match p:
    case N.OneBit{}: pred(n)
    case N.EvenBit{half}: undo_digit(z => undo(half,z),n)
    case N.OddBit{half}: undo_digit(z => undo(half,z),pred(n))

def undo_join(-f: N.Num -> N.Num,+b: Bool,+n: N.Num,+x: N.Num,e: {f(n) == x : N.Num}) ->
    {undo_digit(f,N.Num.bit(b,n)) == N.Num.bit(b,x) : N.Num}:
  % Equal.sym(Bool,N.Num.low(N.Num.bit(b,n)),b,low_join(b,n)) : {N.Num.bit(_,f(N.Num.high(N.Num.bit(b,n)))) == N.Num.bit(b,x) : N.Num};
  % Equal.sym(N.Num,N.Num.high(N.Num.bit(b,n)),n,high_join(b,n)) : {N.Num.bit(b,f(_)) == N.Num.bit(b,x) : N.Num};
  Equal.cong(N.Num,N.Num,z => N.Num.bit(b,z),f(n),x,e)

def undo_even(+p: N.Positive,+n: N.Num,ih: {undo(p,addp(p,N.Num.high(n))) == N.Num.high(n) : N.Num}) ->
    {undo_digit(z => undo(p,z),addp(N.EvenBit{p},n)) == n : N.Num}:
  % Equal.sym(N.Num,addp(N.EvenBit{p},n),N.Num.bit(N.Num.low(n),addp(p,N.Num.high(n))),add_even(p,n)) : {undo_digit(z => undo(p,z),_) == n : N.Num};
  Equal.trans(N.Num,undo_digit(z => undo(p,z),N.Num.bit(N.Num.low(n),addp(p,N.Num.high(n)))),N.Num.bit(N.Num.low(n),N.Num.high(n)),n,
    undo_join(z => undo(p,z),N.Num.low(n),addp(p,N.Num.high(n)),N.Num.high(n),ih),N.Num.join(n))

def one_add(n: N.Num) -> {addp(N.OneBit{},n) == succ(n) : N.Num}:
  match n:
    case N.NZero{}: {==}
    case N.NPos{x}: {==}

def left_inverse(p: N.Positive,+n: N.Num) -> {undo(p,addp(p,n)) == n : N.Num}:
  match p:
    case N.OneBit{}:
      Equal.trans(N.Num,pred(addp(N.OneBit{},n)),pred(succ(n)),n,Equal.cong(N.Num,N.Num,pred,addp(N.OneBit{},n),succ(n),one_add(n)),pred_succ(n))
    case N.EvenBit{+x}: undo_even(x,n,left_inverse(x,N.Num.high(n)))
    case N.OddBit{+x}:
      % Equal.sym(N.Num,addp(N.OddBit{x},n),succ(addp(N.EvenBit{x},n)),add_odd(x,n)) : {undo_digit(z => undo(x,z),pred(_)) == n : N.Num};
      % Equal.sym(N.Num,pred(succ(addp(N.EvenBit{x},n))),addp(N.EvenBit{x},n),pred_succ(addp(N.EvenBit{x},n))) : {undo_digit(z => undo(x,z),_) == n : N.Num};
      undo_even(x,n,left_inverse(x,N.Num.high(n)))

def cancel_left(+c: N.Num,+x: N.Num,+y: N.Num,eq: {N.Num.add(c,x) == N.Num.add(c,y) : N.Num}) -> {x == y : N.Num}:
  match c:
    case N.NZero{}: eq
    case N.NPos{+p}:
      Equal.trans(N.Num,x,undo(p,addp(p,x)),y,Equal.sym(N.Num,undo(p,addp(p,x)),x,left_inverse(p,x)),
        Equal.trans(N.Num,undo(p,addp(p,x)),undo(p,addp(p,y)),y,
          Equal.cong(N.Num,N.Num,z => undo(p,z),addp(p,x),addp(p,y),eq),left_inverse(p,y)))

def cancel_right(+c: N.Num,+x: N.Num,+y: N.Num,eq: {N.Num.add(x,c) == N.Num.add(y,c) : N.Num}) -> {x == y : N.Num}:
  cancel_left(c,x,y,Equal.trans(N.Num,N.Num.add(c,x),N.Num.add(x,c),N.Num.add(c,y),A.Num.comm(c,x),
    Equal.trans(N.Num,N.Num.add(x,c),N.Num.add(y,c),N.Num.add(c,y),eq,A.Num.comm(y,c))))
