import Base
import ./abi.bend as A
import ./trace.bend as F
import ./numbers.bend as N
import ./runtime.bend as R

# Each decoder consumes exactly its own argument spine. A selector is decoded
# once, even when several source methods share the same argument types.
def selected(-T: Data,data: F.Bytes,k: @+id: Word(32n) -> @+args: F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  R.selector(Maybe<&2,T>,A.Abi.take(4n,data),k,None{})
def arm(-T: Data,id: Word(32n),other: Word(32n),yes: Maybe<&2,T>,no: Maybe<&2,T>) -> Maybe<&2,T>:
  Bool.pick(Maybe<&2,T>,Cmp.is_eq(Word.cmp(32n,id,other)),yes,no)
def split_word(-T: Data,v: A.Decoded<32n>,k: N.U256 -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match v:
    case A.ReadBytes{w,rest}: k(w,rest)
def word_result(-T: Data,v: Maybe<&2,A.Decoded<32n>>,k: N.U256 -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match v:
    case None{}: None{}
    case Some{payload}: split_word(T,payload,k)
def word(-T: Data,bs: F.Bytes,k: N.U256 -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word_result(T,A.Abi.take(32n,bs),k)
def finish(-T: Data,bs: F.Bytes,value: T) -> Maybe<&2,T>:
  match bs:
    case Nil{}: Some{value}
    case Con{h,t}: None{}
