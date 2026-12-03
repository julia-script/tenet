import Base
import ../../base/numbers.bend as N
import ../../base/trace.bend as F
import ../../base/runtime.bend as R

# Executable ample-gas fragment. Unimplemented opcodes, a step cutoff, and
# EVM faults are distinct. Room is 1024 minus the actual stack height.
type Cell is Data:
  Cell{key: N.U256, value: N.U256}
def Slots() -> Data: List<&2,Cell>
def Stack() -> Data: List<&2,N.U256>
type Machine is Data:
  Running{code: F.Bytes, stack: Stack, slots: Slots, value: N.U256, room: Nat, static: Bool}
  Stopped{slots: Slots}
  Fault{}
  Unknown{}
def octet(n: U32) -> Word(8n): N.Word.low(8n,N.Word.num(32n,R.bits(n)))
def byte_word(b: Word(8n)) -> N.U256: N.Word.low(256n,N.Word.num(8n,b))
def get(s: Slots,+key: N.U256) -> N.U256:
  match s:
    case Nil{}: Word.zero(256n)
    case Con{Cell{k,v},tail}: Bool.pick(N.U256,Cmp.is_eq(Word.cmp(256n,key,k)),v,get(tail,key))
def push(remaining: Nat,x: N.U256,code: F.Bytes,stack: Stack,s: Slots,value: N.U256,ro: Bool) -> Machine:
  match remaining:
    case 0n: Fault{}
    case 1n+p: Running{code,Con{x,stack},s,value,p,ro}
def immediate(code: F.Bytes,stack: Stack,s: Slots,value: N.U256,room: Nat,ro: Bool) -> Machine:
  match code:
    case Nil{}: push(room,Word.zero(256n),Nil{},stack,s,value,ro)
    case Con{b,rest}: push(room,byte_word(b),rest,stack,s,value,ro)
def store(code: F.Bytes,stack: Stack,s: Slots,value: N.U256,room: Nat,ro: Bool) -> Machine:
  match stack ro:
    case Con{key,Con{val,tail}} False{}: Running{code,tail,Con{Cell{key,val},s},value,1n+1n+room,False{}}
    case any other: Fault{}
type Instruction is Data:
  Stop{}
  PushZero{}
  PushOne{}
  Value{}
  Store{}
  Missing{}
def matches_byte(+b: Word(8n),n: U32) -> Bool: Cmp.is_eq(Word.cmp(8n,b,octet(n)))
def decode(+b: Word(8n)) -> Instruction:
  Bool.pick(Instruction,matches_byte(b,0),Stop{},Bool.pick(Instruction,matches_byte(b,95),PushZero{},
    Bool.pick(Instruction,matches_byte(b,96),PushOne{},Bool.pick(Instruction,matches_byte(b,52),Value{},
    Bool.pick(Instruction,matches_byte(b,85),Store{},Missing{})))))
def apply(op: Instruction,c: F.Bytes,st: Stack,s: Slots,+value: N.U256,room: Nat,ro: Bool) -> Machine:
  match op:
    case Stop{}: Stopped{s}
    case PushZero{}: push(room,Word.zero(256n),c,st,s,value,ro)
    case PushOne{}: immediate(c,st,s,value,room,ro)
    case Value{}: push(room,value,c,st,s,value,ro)
    case Store{}: store(c,st,s,value,room,ro)
    case Missing{}: Unknown{}
def step(m: Machine) -> Machine:
  match m:
    case Running{Nil{},st,s,v,room,ro}: Stopped{s}
    case Running{Con{b,c},st,s,v,room,ro}: apply(decode(b),c,st,s,v,room,ro)
    case Stopped{s}: Stopped{s}
    case Fault{}: Fault{}
    case Unknown{}: Unknown{}
def run(n: Nat,m: Machine) -> Machine:
  match n:
    case 0n: m
    case 1n+p: run(p,step(m))

# Composition consumes the actual instruction steps of both prefixes.
def compose(n: Nat,+p: Nat,+m: Machine) ->
    {run(Nat.add(n,p),m) == run(p,run(n,m)) : Machine}:
  match n:
    case 0n: {==}
    case 1n+k: compose(k,p,step(m))

def code(n: U32,rest: F.Bytes) -> F.Bytes: Con{octet(n),rest}
def literal(b: Word(8n),rest: F.Bytes) -> F.Bytes: code(96,Con{b,rest})
def push_value(+tail: F.Bytes,+st: Stack,+s: Slots,+v: N.U256,+room: Nat,+ro: Bool) ->
    {step(Running{code(52,tail),st,s,v,1n+room,ro}) == Running{tail,Con{v,st},s,v,room,ro} : Machine}: {==}
def push_zero(+tail: F.Bytes,+st: Stack,+s: Slots,+v: N.U256,+room: Nat,+ro: Bool) ->
    {step(Running{code(95,tail),st,s,v,1n+room,ro}) == Running{tail,Con{Word.zero(256n),st},s,v,room,ro} : Machine}: {==}
def push_one(+x: Word(8n),+tail: F.Bytes,+st: Stack,+s: Slots,+v: N.U256,+room: Nat,+ro: Bool) ->
    {step(Running{literal(x,tail),st,s,v,1n+room,ro}) == Running{tail,Con{byte_word(x),st},s,v,room,ro} : Machine}: {==}
def write_slot(+key: N.U256,+val: N.U256,+tail: F.Bytes,+st: Stack,+s: Slots,+v: N.U256,+room: Nat) ->
    {step(Running{code(85,tail),Con{key,Con{val,st}},s,v,room,False{}}) ==
     Running{tail,st,Con{Cell{key,val},s},v,1n+1n+room,False{}} : Machine}: {==}
def stop(+tail: F.Bytes,+st: Stack,+s: Slots,+v: N.U256,+room: Nat,+ro: Bool) ->
    {step(Running{code(0,tail),st,s,v,room,ro}) == Stopped{s} : Machine}: {==}

def follow(+n: Nat,+start: Machine,+next: Machine,+end: Machine,one: {step(start) == next : Machine},tail: {run(n,next) == end : Machine}) ->
    {run(1n+n,start) == end : Machine}:
  Equal.trans(Machine,run(n,step(start)),run(n,next),end,Equal.cong(Machine,Machine,m => run(n,m),step(start),next,one),tail)

def projected(t: F.Run<Slots>) -> Machine:
  match t:
    case F.Over{s,Nil{}}: Stopped{s}
    case other: Unknown{}
def at(m: Machine,key: N.U256) -> N.U256:
  match m:
    case Stopped{s}: get(s,key)
    case other: Word.zero(256n)
def clear_bit(w: N.U256) -> Type:
  match w:
    case WCon{False{},t}: Unit
    case WCon{True{},t}: Empty
