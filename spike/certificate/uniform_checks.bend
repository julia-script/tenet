import Base
import ./uniform.bend as U
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N

def zero() -> N.U256: Word.zero(256n)
def frozen() -> C.Env:
  C.Env{Word.zero(160n),zero(),zero(),zero(),Word.zero(160n),zero(),True{}}

def after_write() -> C.Tx(Unit,F.Bytes):
  C.Tx.bind(Unit,Unit,F.Bytes,U.write(Unit,s => Unit{}),v => C.Tx.pure(Unit,F.Bytes,Nil{}))

def frozen_refuses_a_write() ->
    {U.run(Unit,after_write(),frozen(),Unit{},zero()) == F.Stop{Nil{}} : F.Run<Unit>}: {==}

def reject_unknown(data: F.Bytes) ->
    {U.run(Unit,U.entry(Unit,Unit,d => None{},v => C.Tx.pure(Unit,F.Bytes,Nil{}),data),frozen(),Unit{},zero()) == F.Stop{Nil{}} : F.Run<Unit>}: {==}
