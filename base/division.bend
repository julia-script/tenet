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
