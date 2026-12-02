import Base
import ./numbers.bend as N

# All inductions here descend through binary digits. No balance is ever
# converted to a unary number to establish commutativity or associativity.
def P() -> Data: N.Positive
def plus(a: P, b: P) -> P: N.Positive.add(a, b)
def inc(a: P) -> P: N.Positive.inc(a)

def one_right(a: P) -> {plus(a, N.OneBit{}) == inc(a) : P}:
  match a:
    case N.OneBit{}: {==}
    case N.EvenBit{x}: {==}
    case N.OddBit{x}: {==}

def comm(a: P, +b: P) -> {plus(a, b) == plus(b, a) : P}:
  match a b:
    case N.OneBit{} z: Equal.sym(P, plus(z, N.OneBit{}), inc(z), one_right(z))
    case N.EvenBit{x} N.OneBit{}: {==}
    case N.OddBit{x} N.OneBit{}: {==}
    case N.EvenBit{x} N.EvenBit{y}: Equal.cong(P, P, t => N.EvenBit{t}, plus(x, y), plus(y, x), comm(x, y))
    case N.EvenBit{x} N.OddBit{y}: Equal.cong(P, P, t => N.OddBit{t}, plus(x, y), plus(y, x), comm(x, y))
    case N.OddBit{x} N.EvenBit{y}: Equal.cong(P, P, t => N.OddBit{t}, plus(x, y), plus(y, x), comm(x, y))
    case N.OddBit{x} N.OddBit{y}: Equal.cong(P, P, t => N.EvenBit{inc(t)}, plus(x, y), plus(y, x), comm(x, y))

def inc_left(a: P, b: P) -> {plus(inc(a), b) == inc(plus(a, b)) : P}:
  match a b:
    case N.OneBit{} N.OneBit{}: {==}
    case N.OneBit{} N.EvenBit{y}: {==}
    case N.OneBit{} N.OddBit{y}: {==}
    case N.EvenBit{x} N.OneBit{}: {==}
    case N.EvenBit{x} N.EvenBit{y}: {==}
    case N.EvenBit{x} N.OddBit{y}: {==}
    case N.OddBit{x} N.OneBit{}: {==}
    case N.OddBit{x} N.EvenBit{y}: Equal.cong(P, P, t => N.EvenBit{t}, plus(inc(x), y), inc(plus(x, y)), inc_left(x, y))
    case N.OddBit{x} N.OddBit{y}: Equal.cong(P, P, t => N.OddBit{t}, plus(inc(x), y), inc(plus(x, y)), inc_left(x, y))

def inc_right(+a: P, +b: P) -> {plus(a, inc(b)) == inc(plus(a, b)) : P}:
  Equal.trans(P, plus(a, inc(b)), plus(inc(b), a), inc(plus(a, b)), comm(a, inc(b)),
    Equal.trans(P, plus(inc(b), a), inc(plus(b, a)), inc(plus(a, b)), inc_left(b, a),
      Equal.cong(P, P, inc, plus(b, a), plus(a, b), comm(b, a))))

def switch_inc(+a: P, +b: P) -> {plus(inc(a), b) == plus(a, inc(b)) : P}:
  Equal.trans(P, plus(inc(a), b), inc(plus(a, b)), plus(a, inc(b)), inc_left(a, b),
    Equal.sym(P, plus(a, inc(b)), inc(plus(a, b)), inc_right(a, b)))

# Carry propagation when the lower bits of two adjacent summands are odd.
def carry_left(+x: P, +y: P, +z: P, eq: {plus(plus(x, y), z) == plus(x, plus(y, z)) : P}) ->
    {plus(inc(plus(x, y)), z) == inc(plus(x, plus(y, z))) : P}:
  Equal.trans(P, plus(inc(plus(x, y)), z), inc(plus(plus(x, y), z)), inc(plus(x, plus(y, z))),
    inc_left(plus(x, y), z), Equal.cong(P, P, inc, plus(plus(x, y), z), plus(x, plus(y, z)), eq))

def carry_right(+x: P, +y: P, +z: P, eq: {plus(plus(x, y), z) == plus(x, plus(y, z)) : P}) ->
    {inc(plus(plus(x, y), z)) == plus(x, inc(plus(y, z))) : P}:
  Equal.trans(P, inc(plus(plus(x, y), z)), inc(plus(x, plus(y, z))), plus(x, inc(plus(y, z))),
    Equal.cong(P, P, inc, plus(plus(x, y), z), plus(x, plus(y, z)), eq),
    Equal.sym(P, plus(x, inc(plus(y, z))), inc(plus(x, plus(y, z))), inc_right(x, plus(y, z))))

def assoc(a: P, +b: P, +c: P) -> {plus(plus(a, b), c) == plus(a, plus(b, c)) : P}:
  match a b c:
    case N.OneBit{} y z: inc_left(y, z)
    case N.EvenBit{x} N.OneBit{} z: switch_inc(N.EvenBit{x}, z)
    case N.OddBit{x} N.OneBit{} z: switch_inc(N.OddBit{x}, z)
    case N.EvenBit{+x} N.EvenBit{+y} N.OneBit{}:
      Equal.sym(P, plus(N.EvenBit{x}, inc(N.EvenBit{y})), inc(plus(N.EvenBit{x}, N.EvenBit{y})), inc_right(N.EvenBit{x}, N.EvenBit{y}))
    case N.EvenBit{+x} N.OddBit{+y} N.OneBit{}:
      Equal.sym(P, plus(N.EvenBit{x}, inc(N.OddBit{y})), inc(plus(N.EvenBit{x}, N.OddBit{y})), inc_right(N.EvenBit{x}, N.OddBit{y}))
    case N.OddBit{+x} N.EvenBit{+y} N.OneBit{}:
      Equal.sym(P, plus(N.OddBit{x}, inc(N.EvenBit{y})), inc(plus(N.OddBit{x}, N.EvenBit{y})), inc_right(N.OddBit{x}, N.EvenBit{y}))
    case N.OddBit{+x} N.OddBit{+y} N.OneBit{}:
      Equal.sym(P, plus(N.OddBit{x}, inc(N.OddBit{y})), inc(plus(N.OddBit{x}, N.OddBit{y})), inc_right(N.OddBit{x}, N.OddBit{y}))
    case N.EvenBit{+x} N.EvenBit{+y} N.EvenBit{+z}:
      Equal.cong(P, P, t => N.EvenBit{t}, plus(plus(x, y), z), plus(x, plus(y, z)),
        assoc(x, y, z))
    case N.EvenBit{+x} N.EvenBit{+y} N.OddBit{+z}:
      Equal.cong(P, P, t => N.OddBit{t}, plus(plus(x, y), z), plus(x, plus(y, z)),
        assoc(x, y, z))
    case N.EvenBit{+x} N.OddBit{+y} N.EvenBit{+z}:
      Equal.cong(P, P, t => N.OddBit{t}, plus(plus(x, y), z), plus(x, plus(y, z)),
        assoc(x, y, z))
    case N.EvenBit{+x} N.OddBit{+y} N.OddBit{+z}:
      Equal.cong(P, P, t => N.EvenBit{t}, inc(plus(plus(x, y), z)), plus(x, inc(plus(y, z))),
        carry_right(x, y, z, assoc(x, y, z)))
    case N.OddBit{+x} N.EvenBit{+y} N.EvenBit{+z}:
      Equal.cong(P, P, t => N.OddBit{t}, plus(plus(x, y), z), plus(x, plus(y, z)),
        assoc(x, y, z))
    case N.OddBit{+x} N.EvenBit{+y} N.OddBit{+z}:
      Equal.cong(P, P, t => N.EvenBit{inc(t)}, plus(plus(x, y), z), plus(x, plus(y, z)),
        assoc(x, y, z))
    case N.OddBit{+x} N.OddBit{+y} N.EvenBit{+z}:
      Equal.cong(P, P, t => N.EvenBit{t}, plus(inc(plus(x, y)), z), inc(plus(x, plus(y, z))),
        carry_left(x, y, z, assoc(x, y, z)))
    case N.OddBit{+x} N.OddBit{+y} N.OddBit{+z}:
      Equal.cong(P, P, t => N.OddBit{t}, plus(inc(plus(x, y)), z), plus(x, inc(plus(y, z))),
        Equal.trans(P, plus(inc(plus(x, y)), z), inc(plus(x, plus(y, z))), plus(x, inc(plus(y, z))), carry_left(x, y, z, assoc(x, y, z)),
          Equal.sym(P, plus(x, inc(plus(y, z))), inc(plus(x, plus(y, z))), inc_right(x, plus(y, z)))))

def Num.comm(a: N.Num, +b: N.Num) -> {N.Num.add(a, b) == N.Num.add(b, a) : N.Num}:
  match a b:
    case N.NZero{} y: Equal.sym(N.Num, N.Num.add(y, N.NZero{}), y, N.Num.add_zero(y))
    case N.NPos{x} N.NZero{}: {==}
    case N.NPos{x} N.NPos{y}: Equal.cong(P, N.Num, t => N.NPos{t}, plus(x, y), plus(y, x), comm(x, y))

def Num.assoc(a: N.Num, b: N.Num, c: N.Num) -> {N.Num.add(N.Num.add(a, b), c) == N.Num.add(a, N.Num.add(b, c)) : N.Num}:
  match a b c:
    case N.NZero{} y z: {==}
    case N.NPos{x} N.NZero{} z: {==}
    case N.NPos{x} N.NPos{y} N.NZero{}: {==}
    case N.NPos{x} N.NPos{y} N.NPos{z}:
      Equal.cong(P, N.Num, t => N.NPos{t}, plus(plus(x, y), z), plus(x, plus(y, z)), assoc(x, y, z))
