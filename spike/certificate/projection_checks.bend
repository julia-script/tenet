import Base
import ./targets.bend as T
import ../../base/keccak.bend as K
import ../../base/runtime.bend as R
import ../../base/map_words.bend as M
import ../../base/numbers.bend as N
import ../../base/trace.bend as F

# Solidity's location for deposits[0x2a], for map declaration slot 1.
def mapping_slot() -> N.U256: K.digest(R.bytes(T.w(42),R.bytes(T.w(1),Nil{})))
def expected_slot() -> N.U256:
  T.word_or_zero(R.prefix(3652088712,R.prefix(3523755054,R.prefix(546049533,R.prefix(4189129671,R.prefix(733982733,R.prefix(1675135804,R.prefix(2144846613,R.prefix(3217149760,Nil{})))))))))
def concrete_location() -> {mapping_slot() == expected_slot() : N.U256}: {==}
def distinct_from_owed() -> {Cmp.is_eq(Word.cmp(256n,expected_slot(),T.zero())) == False{} : Bool}: {==}
