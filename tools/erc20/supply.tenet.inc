# These are the post-states used in the original transfer, mint and burn
# receipts. The domain is the invariant emitted from the frozen declaration.
def after_transfer(+s: T.Token,src: F.Address,dst: F.Address,n: N.U256) -> T.Token:
  T.Token.write.balances(L.moved(T.Token.read.balances(s),src,dst,n),s)
def after_mint(+s: T.Token,dst: F.Address,n: N.U256,after: N.U256) -> T.Token:
  T.Token.write.supply(after,T.Token.write.balances(L.credit(T.Token.read.balances(s),dst,n),s))
def after_burn(+s: T.Token,src: F.Address,+n: N.U256) -> T.Token:
  T.Token.write.supply(Word.sub(256n,T.Token.read.supply(s),n),T.Token.write.balances(L.debit(T.Token.read.balances(s),src,n),s))
def transfer_supply(+s: T.Token,+b: N.U256,+src: F.Address,+dst: F.Address,+n: N.U256,
    ok: L.covered(T.Token.read.balances(s),src,n),inv: supply_is_sum(s,b)) -> supply_is_sum(after_transfer(s,src,dst,n),b):
  match s:
    case T.Token{admin,+supply,+balances,limits}: L.transfer_total(balances,src,dst,n,supply,ok,inv)
def mint_supply(+s: T.Token,+b: N.U256,+dst: F.Address,+n: N.U256,+after: N.U256,inv: supply_is_sum(s,b),
    ok: {L.num(after) == L.plus(L.num(T.Token.read.supply(s)),L.num(n)) : N.Num}) -> supply_is_sum(after_mint(s,dst,n,after),b):
  match s:
    case T.Token{admin,+supply,+balances,limits}: L.mint_total(balances,dst,supply,n,after,inv,ok)
def burn_supply(+s: T.Token,+b: N.U256,+src: F.Address,+n: N.U256,
    ok: L.covered(T.Token.read.balances(s),src,n),inv: supply_is_sum(s,b)) -> supply_is_sum(after_burn(s,src,n),b):
  match s:
    case T.Token{admin,+supply,+balances,limits}: L.burn_total(balances,src,n,supply,ok,inv)
