import Base
import ./numbers.bend as N
import ./debits.bend as D

def max_minus_max() -> {D.checked_sub(N.U256.max(),N.U256.max()) == Some{Word.zero(256n)} : Maybe<&2,N.U256>}: {==}
def reject_underflow() -> {D.checked_sub(Word.zero(256n),N.U256.one()) == None{} : Maybe<&2,N.U256>}: {==}
def max_minus_one() -> {D.checked_sub(N.U256.max(),N.U256.one()) == Some{Word.not(256n,N.U256.one())} : Maybe<&2,N.U256>}: {==}
