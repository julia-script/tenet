import Base

# The outermost bit is the least significant. High zeroes cannot be built.
type Positive is Data:
  OneBit{}
  EvenBit{half: Positive}
  OddBit{half: Positive}

type Num is Data:
  NZero{}
  NPos{bits: Positive}

def Positive.inc(p: Positive) -> Positive:
  match p:
    case OneBit{}:
      EvenBit{OneBit{}}
    case EvenBit{half}:
      OddBit{half}
    case OddBit{half}:
      EvenBit{Positive.inc(half)}

def Positive.add(a: Positive, b: Positive) -> Positive:
  match a b:
    case OneBit{} y:
      Positive.inc(y)
    case EvenBit{x} OneBit{}:
      OddBit{x}
    case OddBit{x} OneBit{}:
      EvenBit{Positive.inc(x)}
    case EvenBit{x} EvenBit{y}:
      EvenBit{Positive.add(x, y)}
    case EvenBit{x} OddBit{y}:
      OddBit{Positive.add(x, y)}
    case OddBit{x} EvenBit{y}:
      OddBit{Positive.add(x, y)}
    case OddBit{x} OddBit{y}:
      EvenBit{Positive.inc(Positive.add(x, y))}

def Num.add(a: Num, b: Num) -> Num:
  match a b:
    case NZero{} y:
      y
    case NPos{x} NZero{}:
      NPos{x}
    case NPos{x} NPos{y}:
      NPos{Positive.add(x, y)}

def Num.bit(low: Bool, high: Num) -> Num:
  match low high:
    case False{} NZero{}:
      NZero{}
    case True{} NZero{}:
      NPos{OneBit{}}
    case False{} NPos{bits}:
      NPos{EvenBit{bits}}
    case True{} NPos{bits}:
      NPos{OddBit{bits}}

def Word.num(n: Nat, w: Word(n)) -> Num:
  match n:
    case 0n:
      NZero{}
    case 1n+p:
      match w:
        case WCon{bit, rest}:
          Num.bit(bit, Word.num(p, rest))

def U256() -> Data:
  Word(256n)

def U256.num(w: U256) -> Num:
  Word.num(256n, w)

def Word.num_zero(n: Nat) -> {Word.num(n, Word.zero(n)) == NZero{} : Num}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      Equal.cong(Num, Num, x => Num.bit(False{}, x), Word.num(p, Word.zero(p)), NZero{}, Word.num_zero(p))

def Num.add_zero(a: Num) -> {Num.add(a, NZero{}) == a : Num}:
  match a:
    case NZero{}:
      {==}
    case NPos{bits}:
      {==}

def Num.low(a: Num) -> Bool:
  match a:
    case NZero{}:
      False{}
    case NPos{OneBit{}}:
      True{}
    case NPos{EvenBit{half}}:
      False{}
    case NPos{OddBit{half}}:
      True{}

def Num.high(a: Num) -> Num:
  match a:
    case NZero{}:
      NZero{}
    case NPos{OneBit{}}:
      NZero{}
    case NPos{EvenBit{half}}:
      NPos{half}
    case NPos{OddBit{half}}:
      NPos{half}

def Num.join(a: Num) -> {Num.bit(Num.low(a), Num.high(a)) == a : Num}:
  match a:
    case NZero{}:
      {==}
    case NPos{OneBit{}}:
      {==}
    case NPos{EvenBit{half}}:
      {==}
    case NPos{OddBit{half}}:
      {==}

def Word.low(n: Nat, +a: Num) -> Word(n):
  match n:
    case 0n:
      WNil{}
    case 1n+p:
      WCon{Num.low(a), Word.low(p, Num.high(a))}

# Structural bound: all bits above the width must be zero.
def FitsIn(n: Nat, a: Num) -> Data:
  match n:
    case 0n:
      {a == NZero{} : Num}
    case 1n+p:
      FitsIn(p, Num.high(a))

def FitsIn.check(n: Nat, a: Num) -> Maybe<&2, FitsIn(n, a)>:
  match n:
    case 0n:
      match a:
        case NZero{}:
          Some{{==}}
        case NPos{bits}:
          None{}
    case 1n+p:
      FitsIn.check(p, Num.high(a))

def Word.roundtrip(n: Nat, +a: Num, ok: FitsIn(n, a)) -> {Word.num(n, Word.low(n, a)) == a : Num}:
  match n:
    case 0n:
      Equal.sym(Num, a, NZero{}, ok)
    case 1n+p:
      Equal.trans(Num,
        Num.bit(Num.low(a), Word.num(p, Word.low(p, Num.high(a)))),
        Num.bit(Num.low(a), Num.high(a)), a,
        Equal.cong(Num, Num, x => Num.bit(Num.low(a), x),
          Word.num(p, Word.low(p, Num.high(a))), Num.high(a),
          Word.roundtrip(p, Num.high(a), ok)), Num.join(a))

def U256.Fits(a: U256, b: U256) -> Data:
  FitsIn(256n, Num.add(U256.num(a), U256.num(b)))

def U256.add(a: U256, b: U256, fits: U256.Fits(a, b)) -> U256:
  Word.low(256n, Num.add(U256.num(a), U256.num(b)))

def U256.add_num(+a: U256, +b: U256, +fits: U256.Fits(a, b)) -> {U256.num(U256.add(a, b, fits)) == Num.add(U256.num(a), U256.num(b)) : Num}:
  Word.roundtrip(256n, Num.add(U256.num(a), U256.num(b)), fits)

def U256.check_fits(a: U256, b: U256) -> Maybe<&2, U256.Fits(a, b)>:
  FitsIn.check(256n, Num.add(U256.num(a), U256.num(b)))

def U256.checked_go(a: U256, b: U256, witness: Maybe<&2, U256.Fits(a, b)>) -> Maybe<&2, U256>:
  match witness:
    case None{}: None{}
    case Some{ok}: Some{U256.add(a, b, ok)}

def U256.checked_add(+a: U256, +b: U256) -> Maybe<&2, U256>:
  U256.checked_go(a, b, U256.check_fits(a, b))

def U256.add_wrap(a: U256, b: U256) -> U256:
  Word.low(256n, Num.add(U256.num(a), U256.num(b)))

def U256.max() -> U256:
  Word.not(256n, Word.zero(256n))

def U256.one() -> U256:
  Word.inc(256n, Word.zero(256n))
