import Base
import ./trace.bend as F

# A single observed byte can distinguish the specified return from a
# different return or a revert.
def byte_is(index: Nat,want: Word(8n),xs: F.Bytes) -> Bool:
  match index xs:
    case Zero{} Nil{}: False{}
    case Zero{} Con{h,t}: Cmp.is_eq(Word.cmp(8n,h,want))
    case Succ{n} Nil{}: False{}
    case Succ{n} Con{h,t}: byte_is(n,want,t)
def returned(-S: Data,index: Nat,want: Word(8n),frame: F.Run<S>) -> Bool:
  match frame:
    case F.Over{s,x}: byte_is(index,want,x)
    case F.Stop{reason}: False{}
    case F.Logged{event,rest}: False{}
    case F.Yield{s,req,k}: False{}
    case F.Ask{s,req,k}: False{}
def accepts(flag: Bool) -> Type:
  match flag:
    case True{}: Unit
    case False{}: Empty
def apart(h: {True{} == False{} : Bool}) -> Empty:
  %h : accepts(_)
  Unit{}
def conflict(-S: Data,-actual: F.Run<S>,-specified: F.Run<S>,-index: Nat,-want: Word(8n),eq: {actual == specified : F.Run<S>},
     miss: {returned(S,index,want,actual) == False{} : Bool},hit: {returned(S,index,want,specified) == True{} : Bool}) -> Empty:
  p = Equal.cong(F.Run<S>,Bool,returned(S,index,want),actual,specified,eq)
  apart(Equal.trans(Bool,True{},returned(S,index,want,specified),False{},Equal.sym(Bool,returned(S,index,want,specified),True{},hit),
    Equal.trans(Bool,returned(S,index,want,specified),returned(S,index,want,actual),False{},
      Equal.sym(Bool,returned(S,index,want,actual),returned(S,index,want,specified),p),miss)))
