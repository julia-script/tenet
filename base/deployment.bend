import Base
import ./numbers.bend as N
import ./trace.bend as F
import ./chain.bend as C

# A concrete instantiation with an invariant of kind Type. The function
# witnessing Inv cannot be copied. Deployment starts in False and sets
# the persistent bit to True. The credit rule leaves the witness intact.
def Inv(s: Bool, b: N.U256) -> Type: Unit -> {s == True{} : Bool}
def tr(s: Bool) -> Unit: Unit{}
def entry(s: Bool, b: N.U256, e: C.Env, d: F.Bytes) -> F.Run<Bool>: F.Over{s, d}
def gift(s: Bool, b: N.U256, g: N.U256, fits: N.U256.Fits(b, g), h: Inv(s, b)) -> Inv(s, N.U256.add_wrap(b, g)): h
def step(s: Bool, b: N.U256, e: C.Env, d: F.Bytes, fits: N.U256.Fits(b, C.pay(e)), h: Inv(s, b)) ->
    F.Keeps(Bool, Unit, Inv, tr, tr(s), N.U256.add_wrap(b, C.pay(e)), entry(s, N.U256.add_wrap(b, C.pay(e)), e, d)):
  (h, {==})

def init(args: F.Bytes) -> C.Tx(Bool, F.Bytes):
  env => s => b => k => F.Logged{F.Log{Nil{}, Nil{}}, k(Nil{}, True{}, b)}

def init_ok(pre: N.U256, e: C.Env, args: F.Bytes, fits: N.U256.Fits(pre, C.pay(e))) ->
    (C.LocalInit(Bool, C.Tx.run(Bool, init(args), e, False{}, N.U256.add_wrap(pre, C.pay(e))))
    & F.Keeps(Bool, Unit, Inv, tr, Unit{}, N.U256.add_wrap(pre, C.pay(e)), C.Tx.run(Bool, init(args), e, False{}, N.U256.add_wrap(pre, C.pay(e))))):
  (Unit{}, x => {==}, {==})

def proof_of_true(-s: Bool, -b: N.U256, h: C.Good(Bool, Unit, Inv, tr, Unit{}, s, b)) -> {s == True{} : Bool}:
  (invariant, restored) = h
  invariant(Unit{})

def initialized(after: C.Script<Bool>, +pre: N.U256, +e: C.Env, +args: F.Bytes, -t: Bool, -v: N.U256, fits: N.U256.Fits(pre, C.pay(e)),
                rest: C.Valid(Bool, entry, after, True{}, N.U256.add_wrap(pre, C.pay(e)), C.Batch{}, t, v)) -> {t == True{} : Bool}:
  proof_of_true(t, v, C.deployed(Bool, Unit, Inv, tr, entry, gift, step, Unit{}, False{}, init, init_ok,
    C.SkipLog{C.ReturnFrame{}}, after, pre, e, args, True{}, N.U256.add_wrap(pre, C.pay(e)), t, v, fits, ({==}, {==}), rest))
