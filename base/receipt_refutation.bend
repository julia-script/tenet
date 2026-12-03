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
type Test<-S: Data> is Type:
  Byte{index: Nat,wanted: Word(8n)}
  Return{wanted: F.Bytes}
  Revert{wanted: F.Bytes}
  Field{getter: S -> Word(256n),wanted: Word(256n)}
def same_bytes(left: F.Bytes,right: F.Bytes) -> Bool:
  match left right:
    case Nil{} Nil{}: True{}
    case Nil{} Con{h,t}: False{}
    case Con{h,t} Nil{}: False{}
    case Con{a,ta} Con{b,tb}: Bool.and(Cmp.is_eq(Word.cmp(8n,a,b)),same_bytes(ta,tb))
def matches(-S: Data,test: Test<S>,frame: F.Run<S>) -> Bool:
  match test:
    case Byte{index,wanted}: returned(S,index,wanted,frame)
    case Return{wanted}:
      match frame:
        case F.Over{s,data}: same_bytes(data,wanted)
        case other: False{}
    case Revert{wanted}:
      match frame:
        case F.Stop{data}: same_bytes(data,wanted)
        case other: False{}
    case Field{getter,wanted}:
      match frame:
        case F.Over{s,data}: Cmp.is_eq(Word.cmp(256n,getter(s),wanted))
        case other: False{}
def conflict_by(-S: Data,-actual: F.Run<S>,-specified: F.Run<S>,-test: Test<S>,eq: {actual == specified : F.Run<S>},
     miss: {matches(S,test,actual) == False{} : Bool},hit: {matches(S,test,specified) == True{} : Bool}) -> Empty:
  p = Equal.cong(F.Run<S>,Bool,matches(S,test),actual,specified,eq)
  apart(Equal.trans(Bool,True{},matches(S,test,specified),False{},Equal.sym(Bool,matches(S,test,specified),True{},hit),
    Equal.trans(Bool,matches(S,test,specified),matches(S,test,actual),False{},
      Equal.sym(Bool,matches(S,test,actual),matches(S,test,specified),p),miss)))
def conflict(-S: Data,-actual: F.Run<S>,-specified: F.Run<S>,-index: Nat,-want: Word(8n),eq: {actual == specified : F.Run<S>},
     miss: {returned(S,index,want,actual) == False{} : Bool},hit: {returned(S,index,want,specified) == True{} : Bool}) -> Empty:
  conflict_by(S,actual,specified,Byte{index,want},eq,miss,hit)
