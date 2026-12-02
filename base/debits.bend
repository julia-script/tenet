import Base
import ./numbers.bend as N
import ./algebra.bend as A
import ./cancel.bend as K
import ./sums.bend as S

def plus(a: N.Num,b: N.Num) -> N.Num: N.Num.add(a,b)
type LE<-a: N.Num,-b: N.Num> is Data:
  Gap{extra: N.Num,correct: {plus(a,extra) == b : N.Num}}

def refl(+a: N.Num) -> LE<a,a>: Gap{N.NZero{},N.Num.add_zero(a)}
def of_equal(-a: N.Num,-b: N.Num,eq: {a == b : N.Num},h: LE<a,a>) -> LE<a,b>:
  %eq : LE<a,_>
  h

def lift(-A: Data,-B: Data,-f: A -> B,-a: A,-b: A,m: Maybe<&2,{a == b : A}>) -> Maybe<&2,{f(a) == f(b) : B}>:
  match m:
    case None{}: None{}
    case Some{p}: Some{Equal.cong(A,B,f,a,b,p)}

def pos_eq(a: N.Positive,b: N.Positive) -> Maybe<&2,{a == b : N.Positive}>:
  match a b:
    case N.OneBit{} N.OneBit{}: Some{{==}}
    case N.EvenBit{+x} N.EvenBit{+y}: lift(N.Positive,N.Positive,z => N.EvenBit{z},x,y,pos_eq(x,y))
    case N.OddBit{+x} N.OddBit{+y}: lift(N.Positive,N.Positive,z => N.OddBit{z},x,y,pos_eq(x,y))
    case x y: None{}

def num_eq(a: N.Num,b: N.Num) -> Maybe<&2,{a == b : N.Num}>:
  match a b:
    case N.NZero{} N.NZero{}: Some{{==}}
    case N.NPos{+x} N.NPos{+y}: lift(N.Positive,N.Num,z => N.NPos{z},x,y,pos_eq(x,y))
    case x y: None{}

def num(w: N.U256) -> N.Num: N.U256.num(w)
def minus(a: N.U256,b: N.U256) -> N.U256: Word.sub(256n,a,b)

# A live certificate that the EVM subtraction has its unbounded meaning.
# The decider computes the wrapping result and confirms its exact binary
# decomposition. The deployed spelling with a proof needs just SUB.
def WordLE(lo: N.U256,hi: N.U256) -> Data:
  {plus(num(minus(hi,lo)),num(lo)) == num(hi) : N.Num}

def check_le(+lo: N.U256,+hi: N.U256) -> Maybe<&2,WordLE(lo,hi)>:
  num_eq(plus(num(minus(hi,lo)),num(lo)),num(hi))

def sub(a: N.U256,b: N.U256,ok: WordLE(b,a)) -> N.U256: minus(a,b)
def checked_go(a: N.U256,b: N.U256,m: Maybe<&2,WordLE(b,a)>) -> Maybe<&2,N.U256>:
  match m:
    case None{}: None{}
    case Some{ok}: Some{sub(a,b,ok)}
def checked_sub(+a: N.U256,+b: N.U256) -> Maybe<&2,N.U256>: checked_go(a,b,check_le(b,a))

def survives_credit(+a: N.Num,+b: N.Num,+d: N.Num,h: LE<a,b>) -> LE<a,plus(b,d)>:
  match h:
    case Gap{+extra,eq}:
      Gap{plus(extra,d),Equal.trans(N.Num,plus(a,plus(extra,d)),plus(plus(a,extra),d),plus(b,d),
        Equal.sym(N.Num,plus(plus(a,extra),d),plus(a,plus(extra,d)),A.Num.assoc(a,extra,d)),
        Equal.cong(N.Num,N.Num,z => plus(z,d),plus(a,extra),b,eq))}

def both_credit(+a: N.Num,+b: N.Num,+d: N.Num,h: LE<a,b>) -> LE<plus(a,d),plus(b,d)>:
  match h:
    case Gap{+extra,eq}:
      Gap{extra,Equal.trans(N.Num,plus(plus(a,d),extra),plus(plus(a,extra),d),plus(b,d),
        S.swap_tail(a,d,extra),Equal.cong(N.Num,N.Num,z => plus(z,d),plus(a,extra),b,eq))}

def both_debit(+a: N.Num,+b: N.Num,+ar: N.Num,+br: N.Num,+d: N.Num,h: LE<a,b>,
               da: {plus(ar,d) == a : N.Num},db: {plus(br,d) == b : N.Num}) -> LE<ar,br>:
  match h:
    case Gap{+extra,eq}:
      Gap{extra,K.cancel_right(d,plus(ar,extra),br,
        Equal.trans(N.Num,plus(plus(ar,extra),d),plus(plus(ar,d),extra),plus(br,d),S.swap_tail(ar,extra,d),
          Equal.trans(N.Num,plus(plus(ar,d),extra),plus(a,extra),plus(br,d),
            Equal.cong(N.Num,N.Num,z => plus(z,extra),plus(ar,d),a,da),
            Equal.trans(N.Num,plus(a,extra),b,plus(br,d),eq,Equal.sym(N.Num,plus(br,d),b,db)))))}
