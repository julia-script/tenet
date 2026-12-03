import Base
import ./refinement.bend as S
import ../../base/trace.bend as F
import ../../base/numbers.bend as N

def zero() -> N.U256: Word.zero(256n)
def all_bits() -> N.U256: Word.not(256n,zero())
def shared(p: S.Logical) -> S.Physical: S.Physical{zero(),all_bits()}
def location(path: F.Bytes,t: Bool) -> S.Logical: S.Logical{Word.zero(160n),t,path}
def a() -> F.Bytes: Nil{}
def b() -> F.Bytes: Con{Word.zero(8n),Nil{}}
def collision() ->
    {S.separated(shared,Con{location(a(),False{}),Con{location(b(),False{}),Nil{}}}) == False{} : Bool}: {==}
def separate_store_classes() ->
    {S.separated(shared,Con{location(a(),False{}),Con{location(b(),True{}),Nil{}}}) == True{} : Bool}: {==}
def disjoint_masks() ->
    {S.distinct_bits(S.Physical{zero(),Word.inc(256n,zero())},S.Physical{zero(),Word.shl(256n,Word.inc(256n,zero()))}) == True{} : Bool}: {==}

def empty_slots(s: Unit,owner: F.Address,t: Bool,slot: N.U256) -> N.U256: zero()
def cannot_certify_unknown(h: S.simulates(Unit,Unit,empty_slots,empty_slots,Nil{},S.Unresolved{})) -> Empty: h
def cannot_skip_return(h: S.simulates(Unit,Unit,empty_slots,empty_slots,Con{S.Seen{S.Returning{0n,Nil{}},Unit{},zero(),Nil{}},Nil{}},S.Finished{Nil{}})) -> Empty: h
