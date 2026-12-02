import Base

# Process the high bits of the dividend first. The extra carry from shifting
# the remainder decides the subtraction even when its low 256 bits wrap.
def finish(-p: Nat,q: Word(p),s: Word(256n),b: Word(256n),take: Bool) -> Word(1n+p) & Word(256n):
  match take:
    case True{}: (WCon{True{},q},Word.sub(256n,s,b))
    case False{}: (WCon{False{},q},s)

def shifted(-p: Nat,q: Word(p),+b: Word(256n),pair: Bool & Word(256n)) -> Word(1n+p) & Word(256n):
  (carry,+s) = pair
  finish(p,q,s,b,Bool.or(carry,Cmp.is_ge(Word.cmp(256n,s,b))))

def bit(-p: Nat,lo: Bool,b: Word(256n),pair: Word(p) & Word(256n)) -> Word(1n+p) & Word(256n):
  (q,r) = pair
  shifted(p,q,b,Word.shl.out(256n,lo,r))

def divide(n: Nat,a: Word(n),+b: Word(256n)) -> Word(n) & Word(256n):
  match n a:
    case 0n WNil{}: (WNil{},Word.zero(256n))
    case 1n+p WCon{lo,hi}: bit(p,lo,b,divide(p,hi,b))

def first(pair: Word(256n) & Word(256n)) -> Word(256n):
  (q,r) = pair
  q

def above(c: Cmp,a: Word(256n),b: Word(256n)) -> Word(256n):
  match c:
    case LT{}: Word.zero(256n)
    case EQ{}: Word.inc(256n,Word.zero(256n))
    case GT{}: first(divide(256n,a,b))

def nonzero(b: Word(256n)) -> Bool: Cmp.is_lt(Word.cmp(256n,Word.zero(256n),b))

def small(flag: Bool,+a: Word(256n),+b: Word(256n)) -> Word(256n):
  match flag:
    case True{}: a
    case False{}: above(Word.cmp(256n,a,b),a,b)

def checked(ok: Bool,a: Word(256n),+b: Word(256n)) -> Word(256n):
  match ok:
    case False{}: Word.zero(256n)
    case True{}: small(Cmp.is_eq(Word.cmp(256n,b,Word.inc(256n,Word.zero(256n)))),a,b)

def quotient(a: Word(256n),+b: Word(256n)) -> Word(256n): checked(nonzero(b),a,b)

# Restoring division of the all-ones numerator needs only as many remainder
# bits as the divisor. Trim leading zeroes before checking product bounds.
type Divisor is Data:
  ZeroDivisor{}
  PositiveDivisor{width: Nat, bits: Word(width)}

def extend_divisor(bit: Bool, d: Divisor) -> Divisor:
  match bit d:
    case False{} ZeroDivisor{}: ZeroDivisor{}
    case True{} ZeroDivisor{}: PositiveDivisor{1n,WCon{True{},WNil{}}}
    case flag PositiveDivisor{p,v}: PositiveDivisor{1n+p,WCon{flag,v}}

def trim(n: Nat, w: Word(n)) -> Divisor:
  match n w:
    case 0n WNil{}: ZeroDivisor{}
    case 1n+p WCon{lo,hi}: extend_divisor(lo,trim(p,hi))

def ones_finish(-p: Nat,+k: Nat,q: Word(p),s: Word(k),b: Word(k),take: Bool) -> Word(1n+p) & Word(k):
  match take:
    case True{}: (WCon{True{},q},Word.sub(k,s,b))
    case False{}: (WCon{False{},q},s)

def ones_shifted(-p: Nat,+k: Nat,q: Word(p),+b: Word(k),pair: Bool & Word(k)) -> Word(1n+p) & Word(k):
  (carry,+s) = pair
  ones_finish(p,k,q,s,b,Bool.or(carry,Cmp.is_ge(Word.cmp(k,s,b))))

def ones_step(-p: Nat,+k: Nat,+b: Word(k),pair: Word(p) & Word(k)) -> Word(1n+p) & Word(k):
  (q,r) = pair
  ones_shifted(p,k,q,b,Word.shl.out(k,True{},r))

def ones_divide(n: Nat,+k: Nat,+b: Word(k),seed: Word(k)) -> Word(n) & Word(k):
  match n:
    case 0n: (WNil{},seed)
    case 1n++p: ones_step(p,k,b,ones_divide(p,k,b,seed))

def pad_quotient(n: Nat,k: Nat,w: Word(k)) -> Word(n):
  match n k:
    case 0n _: WNil{}
    case 1n+p 0n: Word.zero(1n+p)
    case 1n+p 1n+h:
      match w:
        case WCon{bit,rest}: WCon{bit,pad_quotient(p,h,rest)}

def ones_first(+n: Nat,-p: Nat,pair: Word(n) & Word(p)) -> Word(256n):
  (q,r) = pair
  pad_quotient(256n,n,q)

# A k-bit divisor exceeds the initial k-1 one bits. Start after this
# known-zero quotient prefix with those bits already in the remainder.
def max_with(d: Divisor) -> Word(256n):
  match d:
    case ZeroDivisor{}: Word.zero(256n)
    case PositiveDivisor{+k,v}:
      +steps = Nat.sub(257n,k)
      seed = Word.shr(k,Word.not(k,Word.zero(k)))
      ones_first(steps,k,ones_divide(steps,k,v,seed))

def max_quotient(b: Word(256n)) -> Word(256n): max_with(trim(256n,b))
