import Base
import ./numbers.bend as N
import ./cancel.bend as K
import ./algebra.bend as A

# Numeric meaning of an optional incoming carry.
def carried(c: Bool,x: N.Num) -> N.Num:
  match c:
    case False{}: x
    case True{}: K.succ(x)

# A checked equality exists only for the branch selected by the guard.
def When(ok: Bool,a: N.Num,b: N.Num) -> Data:
  match ok:
    case False{}: Unit
    case True{}: {a == b : N.Num}

def flag(c: Bool,t: Cmp) -> Bool:
  match t:
    case LT{}: False{}
    case EQ{}: Bool.not(c)
    case GT{}: True{}

def digit_000(x: N.Num,y: N.Num) ->
    {N.Num.bit(False{},carried(False{},N.Num.add(x,y))) == carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_000(t: Cmp) -> {flag(False{},Word.cmp.fin(False{},False{},t)) == flag(False{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def digit_001(x: N.Num,y: N.Num) ->
    {N.Num.bit(True{},carried(False{},N.Num.add(x,y))) == carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_001(t: Cmp) -> {flag(True{},Word.cmp.fin(True{},False{},t)) == flag(False{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def digit_010(x: N.Num,y: N.Num) ->
    {N.Num.bit(True{},carried(False{},N.Num.add(x,y))) == carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_010(t: Cmp) -> {flag(False{},Word.cmp.fin(True{},False{},t)) == flag(False{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def digit_011(x: N.Num,y: N.Num) ->
    {N.Num.bit(False{},carried(True{},N.Num.add(x,y))) == carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_011(t: Cmp) -> {flag(True{},Word.cmp.fin(False{},False{},t)) == flag(True{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def digit_100(x: N.Num,y: N.Num) ->
    {N.Num.bit(True{},carried(False{},N.Num.add(x,y))) == carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_100(t: Cmp) -> {flag(False{},Word.cmp.fin(True{},True{},t)) == flag(False{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def digit_101(x: N.Num,y: N.Num) ->
    {N.Num.bit(False{},carried(True{},N.Num.add(x,y))) == carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_101(t: Cmp) -> {flag(True{},Word.cmp.fin(False{},True{},t)) == flag(True{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def digit_110(x: N.Num,y: N.Num) ->
    {N.Num.bit(False{},carried(True{},N.Num.add(x,y))) == carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_110(t: Cmp) -> {flag(False{},Word.cmp.fin(False{},True{},t)) == flag(True{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def digit_111(x: N.Num,y: N.Num) ->
    {N.Num.bit(True{},carried(True{},N.Num.add(x,y))) == carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))) : N.Num}:
  match x y:
    case N.NZero{} N.NZero{}: {==}
    case N.NZero{} N.NPos{q}: {==}
    case N.NPos{p} N.NZero{}: {==}
    case N.NPos{p} N.NPos{q}: {==}
def flag_111(t: Cmp) -> {flag(True{},Word.cmp.fin(True{},True{},t)) == flag(True{},t) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}


def lift_bit(ok: Bool,-bit: Bool,-x: N.Num,-y: N.Num,-z: N.Num,h: When(ok,x,y),eq: {N.Num.bit(bit,y) == z : N.Num}) ->
    When(ok,N.Num.bit(bit,x),z):
  match ok:
    case False{}: Unit{}
    case True{}: Equal.trans(N.Num,N.Num.bit(bit,x),N.Num.bit(bit,y),z,Equal.cong(N.Num,N.Num,t => N.Num.bit(bit,t),x,y,h),eq)

def change_flag(-f: Bool,-g: Bool,-x: N.Num,-y: N.Num,eq: {f == g : Bool},h: When(g,x,y)) -> When(f,x,y):
  %Equal.sym(Bool,f,g,eq) : When(_,x,y)
  h

def adc_sound(n: Nat,+a: Word(n),+b: Word(n),+c: Bool) ->
    When(flag(c,Word.cmp(n,Word.adc(n,a,b,False{},c),a)),N.Word.num(n,Word.adc(n,a,b,False{},c)),
         carried(c,N.Num.add(N.Word.num(n,a),N.Word.num(n,b)))):
  match n:
    case 0n:
      match c:
        case False{}: {==}
        case True{}: Unit{}
    case 1n++p:
      match a b c:
        case WCon{False{},+at} WCon{False{},+bt} False{}:
          +tail = Word.adc(p,at,bt,False{},False{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(False{},Word.cmp.fin(False{},False{},cmp)),flag(False{},cmp),N.Num.bit(False{},N.Word.num(p,tail)),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),flag_000(cmp),
            lift_bit(flag(False{},cmp),False{},N.Word.num(p,tail),carried(False{},N.Num.add(x,y)),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),adc_sound(p,at,bt,False{}),digit_000(x,y)))
        case WCon{False{},+at} WCon{False{},+bt} True{}:
          +tail = Word.adc(p,at,bt,False{},False{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(True{},Word.cmp.fin(True{},False{},cmp)),flag(False{},cmp),N.Num.bit(True{},N.Word.num(p,tail)),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),flag_001(cmp),
            lift_bit(flag(False{},cmp),True{},N.Word.num(p,tail),carried(False{},N.Num.add(x,y)),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),adc_sound(p,at,bt,False{}),digit_001(x,y)))
        case WCon{False{},+at} WCon{True{},+bt} False{}:
          +tail = Word.adc(p,at,bt,False{},False{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(False{},Word.cmp.fin(True{},False{},cmp)),flag(False{},cmp),N.Num.bit(True{},N.Word.num(p,tail)),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),flag_010(cmp),
            lift_bit(flag(False{},cmp),True{},N.Word.num(p,tail),carried(False{},N.Num.add(x,y)),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),adc_sound(p,at,bt,False{}),digit_010(x,y)))
        case WCon{False{},+at} WCon{True{},+bt} True{}:
          +tail = Word.adc(p,at,bt,False{},True{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(True{},Word.cmp.fin(False{},False{},cmp)),flag(True{},cmp),N.Num.bit(False{},N.Word.num(p,tail)),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),flag_011(cmp),
            lift_bit(flag(True{},cmp),False{},N.Word.num(p,tail),carried(True{},N.Num.add(x,y)),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),adc_sound(p,at,bt,True{}),digit_011(x,y)))
        case WCon{True{},+at} WCon{False{},+bt} False{}:
          +tail = Word.adc(p,at,bt,False{},False{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(False{},Word.cmp.fin(True{},True{},cmp)),flag(False{},cmp),N.Num.bit(True{},N.Word.num(p,tail)),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),flag_100(cmp),
            lift_bit(flag(False{},cmp),True{},N.Word.num(p,tail),carried(False{},N.Num.add(x,y)),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),adc_sound(p,at,bt,False{}),digit_100(x,y)))
        case WCon{True{},+at} WCon{False{},+bt} True{}:
          +tail = Word.adc(p,at,bt,False{},True{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(True{},Word.cmp.fin(False{},True{},cmp)),flag(True{},cmp),N.Num.bit(False{},N.Word.num(p,tail)),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),flag_101(cmp),
            lift_bit(flag(True{},cmp),False{},N.Word.num(p,tail),carried(True{},N.Num.add(x,y)),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),adc_sound(p,at,bt,True{}),digit_101(x,y)))
        case WCon{True{},+at} WCon{True{},+bt} False{}:
          +tail = Word.adc(p,at,bt,False{},True{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(False{},Word.cmp.fin(False{},True{},cmp)),flag(True{},cmp),N.Num.bit(False{},N.Word.num(p,tail)),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),flag_110(cmp),
            lift_bit(flag(True{},cmp),False{},N.Word.num(p,tail),carried(True{},N.Num.add(x,y)),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),adc_sound(p,at,bt,True{}),digit_110(x,y)))
        case WCon{True{},+at} WCon{True{},+bt} True{}:
          +tail = Word.adc(p,at,bt,False{},True{})
          +cmp = Word.cmp(p,tail,at)
          +x = N.Word.num(p,at)
          +y = N.Word.num(p,bt)
          change_flag(flag(True{},Word.cmp.fin(True{},True{},cmp)),flag(True{},cmp),N.Num.bit(True{},N.Word.num(p,tail)),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),flag_111(cmp),
            lift_bit(flag(True{},cmp),True{},N.Word.num(p,tail),carried(True{},N.Num.add(x,y)),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),adc_sound(p,at,bt,True{}),digit_111(x,y)))

def flag_false(t: Cmp) -> {flag(False{},t) == Bool.not(Cmp.is_lt(t)) : Bool}:
  match t:
    case LT{}: {==}
    case EQ{}: {==}
    case GT{}: {==}

def add_exact(+n: Nat,+a: Word(n),+b: Word(n),fit: {Bool.not(Cmp.is_lt(Word.cmp(n,Word.add(n,a,b),a))) == True{} : Bool}) ->
    {N.Word.num(n,Word.add(n,a,b)) == N.Num.add(N.Word.num(n,a),N.Word.num(n,b)) : N.Num}:
  +cmp = Word.cmp(n,Word.add(n,a,b),a)
  change_flag(True{},flag(False{},cmp),N.Word.num(n,Word.add(n,a,b)),N.Num.add(N.Word.num(n,a),N.Word.num(n,b)),
    Equal.sym(Bool,flag(False{},cmp),True{},Equal.trans(Bool,flag(False{},cmp),Bool.not(Cmp.is_lt(cmp)),True{},flag_false(cmp),fit)),adc_sound(n,a,b,False{}))

def debit_bit(ok: Bool,-bit: Bool,-x: N.Num,-y: N.Num,-z: N.Num,h: When(ok,x,y),eq: {N.Num.bit(bit,x) == z : N.Num}) ->
    When(ok,z,N.Num.bit(bit,y)):
  match ok:
    case False{}: Unit{}
    case True{}: Equal.trans(N.Num,z,N.Num.bit(bit,x),N.Num.bit(bit,y),
      Equal.sym(N.Num,N.Num.bit(bit,x),z,eq),Equal.cong(N.Num,N.Num,t => N.Num.bit(bit,t),x,y,h))

# Subtraction runs the very same ripple adder with its second input inverted.
# No incoming carry means one additional unit was borrowed.
def sbb_sound(n: Nat,+a: Word(n),+b: Word(n),+c: Bool) ->
    When(flag(Bool.not(c),Word.cmp(n,a,b)),
         carried(Bool.not(c),N.Num.add(N.Word.num(n,Word.adc(n,a,b,True{},c)),N.Word.num(n,b))),N.Word.num(n,a)):
  match n:
    case 0n:
      match c:
        case False{}: Unit{}
        case True{}: {==}
    case 1n++p:
      match a b c:
        case WCon{False{},+at} WCon{False{},+bt} False{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},False{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(True{},Word.cmp.fin(False{},False{},cmp)),flag(True{},cmp),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),N.Num.bit(False{},N.Word.num(p,at)),flag_011(cmp),
            debit_bit(flag(True{},cmp),False{},carried(True{},N.Num.add(x,y)),N.Word.num(p,at),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),sbb_sound(p,at,bt,False{}),digit_101(x,y)))
        case WCon{False{},+at} WCon{False{},+bt} True{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},True{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(False{},Word.cmp.fin(False{},False{},cmp)),flag(False{},cmp),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),N.Num.bit(False{},N.Word.num(p,at)),flag_000(cmp),
            debit_bit(flag(False{},cmp),False{},carried(False{},N.Num.add(x,y)),N.Word.num(p,at),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),sbb_sound(p,at,bt,True{}),digit_000(x,y)))
        case WCon{False{},+at} WCon{True{},+bt} False{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},False{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(True{},Word.cmp.fin(False{},True{},cmp)),flag(True{},cmp),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),N.Num.bit(False{},N.Word.num(p,at)),flag_101(cmp),
            debit_bit(flag(True{},cmp),False{},carried(True{},N.Num.add(x,y)),N.Word.num(p,at),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),sbb_sound(p,at,bt,False{}),digit_011(x,y)))
        case WCon{False{},+at} WCon{True{},+bt} True{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},False{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(False{},Word.cmp.fin(False{},True{},cmp)),flag(True{},cmp),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),N.Num.bit(False{},N.Word.num(p,at)),flag_110(cmp),
            debit_bit(flag(True{},cmp),False{},carried(True{},N.Num.add(x,y)),N.Word.num(p,at),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),sbb_sound(p,at,bt,False{}),digit_110(x,y)))
        case WCon{True{},+at} WCon{False{},+bt} False{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},True{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(True{},Word.cmp.fin(True{},False{},cmp)),flag(False{},cmp),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),N.Num.bit(True{},N.Word.num(p,at)),flag_001(cmp),
            debit_bit(flag(False{},cmp),True{},carried(False{},N.Num.add(x,y)),N.Word.num(p,at),carried(True{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(False{},y))),sbb_sound(p,at,bt,True{}),digit_001(x,y)))
        case WCon{True{},+at} WCon{False{},+bt} True{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},True{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(False{},Word.cmp.fin(True{},False{},cmp)),flag(False{},cmp),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),N.Num.bit(True{},N.Word.num(p,at)),flag_010(cmp),
            debit_bit(flag(False{},cmp),True{},carried(False{},N.Num.add(x,y)),N.Word.num(p,at),carried(False{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(False{},y))),sbb_sound(p,at,bt,True{}),digit_100(x,y)))
        case WCon{True{},+at} WCon{True{},+bt} False{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},False{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(True{},Word.cmp.fin(True{},True{},cmp)),flag(True{},cmp),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),N.Num.bit(True{},N.Word.num(p,at)),flag_111(cmp),
            debit_bit(flag(True{},cmp),True{},carried(True{},N.Num.add(x,y)),N.Word.num(p,at),carried(True{},N.Num.add(N.Num.bit(True{},x),N.Num.bit(True{},y))),sbb_sound(p,at,bt,False{}),digit_111(x,y)))
        case WCon{True{},+at} WCon{True{},+bt} True{}:
          +x = N.Word.num(p,Word.adc(p,at,bt,True{},True{}))
          +y = N.Word.num(p,bt)
          +cmp = Word.cmp(p,at,bt)
          change_flag(flag(False{},Word.cmp.fin(True{},True{},cmp)),flag(False{},cmp),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),N.Num.bit(True{},N.Word.num(p,at)),flag_100(cmp),
            debit_bit(flag(False{},cmp),True{},carried(False{},N.Num.add(x,y)),N.Word.num(p,at),carried(False{},N.Num.add(N.Num.bit(False{},x),N.Num.bit(True{},y))),sbb_sound(p,at,bt,True{}),digit_010(x,y)))

def sub_exact(+n: Nat,+a: Word(n),+b: Word(n),fits: {Bool.not(Cmp.is_lt(Word.cmp(n,a,b))) == True{} : Bool}) ->
    {N.Num.add(N.Word.num(n,Word.sub(n,a,b)),N.Word.num(n,b)) == N.Word.num(n,a) : N.Num}:
  +cmp = Word.cmp(n,a,b)
  change_flag(True{},flag(False{},cmp),N.Num.add(N.Word.num(n,Word.sub(n,a,b)),N.Word.num(n,b)),N.Word.num(n,a),
    Equal.sym(Bool,flag(False{},cmp),True{},Equal.trans(Bool,flag(False{},cmp),Bool.not(Cmp.is_lt(cmp)),True{},flag_false(cmp),fits)),sbb_sound(n,a,b,True{}))
