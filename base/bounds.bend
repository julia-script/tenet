import Base
import ./numbers.bend as N

def max_plus_one() -> {N.U256.checked_add(N.U256.max(), N.U256.one()) == None{} : Maybe<&2, N.U256>}:
  {==}

def wrap_max_plus_one() -> {N.U256.add_wrap(N.U256.max(), N.U256.one()) == Word.zero(256n) : N.U256}:
  {==}
