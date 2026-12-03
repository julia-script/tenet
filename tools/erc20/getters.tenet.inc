# Prove a selected raw call for every environment, state, balance and byte string.
# Each row's answer comes from the frozen getter table.
def zero_env() -> C.Env:
  C.Env{Word.zero(160n),Word.zero(256n),Word.zero(256n),Word.zero(256n),Word.zero(160n),Word.zero(256n),False{}}

def row_name() -> R.row(T.Token,T.Call,T.method,T.Call.name{},answer.name):
  +e => +s => +b => R.nonpayable(T.Token,RT.zero(C.pay(e)),R.body(T.Token,T.method(T.Call.name{})),e,s,b,
    answer.name(zero_env(),s,b),{==})
def raw_name() -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.name{},answer.name):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.name{},answer.name,row_name())

def row_symbol() -> R.row(T.Token,T.Call,T.method,T.Call.symbol{},answer.symbol):
  +e => +s => +b => R.nonpayable(T.Token,RT.zero(C.pay(e)),R.body(T.Token,T.method(T.Call.symbol{})),e,s,b,
    answer.symbol(zero_env(),s,b),{==})
def raw_symbol() -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.symbol{},answer.symbol):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.symbol{},answer.symbol,row_symbol())

def row_decimals() -> R.row(T.Token,T.Call,T.method,T.Call.decimals{},answer.decimals):
  +e => +s => +b => R.nonpayable(T.Token,RT.zero(C.pay(e)),R.body(T.Token,T.method(T.Call.decimals{})),e,s,b,
    answer.decimals(zero_env(),s,b),{==})
def raw_decimals() -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.decimals{},answer.decimals):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.decimals{},answer.decimals,row_decimals())

def row_owner() -> R.row(T.Token,T.Call,T.method,T.Call.owner{},answer.owner):
  +e => +s => +b => R.nonpayable(T.Token,RT.zero(C.pay(e)),R.body(T.Token,T.method(T.Call.owner{})),e,s,b,
    answer.owner(zero_env(),s,b),{==})
def raw_owner() -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.owner{},answer.owner):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.owner{},answer.owner,row_owner())

def row_totalSupply() -> R.row(T.Token,T.Call,T.method,T.Call.totalSupply{},answer.totalSupply):
  +e => +s => +b => R.nonpayable(T.Token,RT.zero(C.pay(e)),R.body(T.Token,T.method(T.Call.totalSupply{})),e,s,b,
    answer.totalSupply(zero_env(),s,b),{==})
def raw_totalSupply() -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.totalSupply{},answer.totalSupply):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.totalSupply{},answer.totalSupply,row_totalSupply())

def row_balanceOf(+who: F.Address) -> R.row(T.Token,T.Call,T.method,T.Call.balanceOf{who},answer.balanceOf(who)):
  +e => +s => +b => R.nonpayable(T.Token,RT.zero(C.pay(e)),R.body(T.Token,T.method(T.Call.balanceOf{who})),e,s,b,
    answer.balanceOf(who,zero_env(),s,b),{==})
def raw_balanceOf(+who: F.Address) -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.balanceOf{who},answer.balanceOf(who)):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.balanceOf{who},answer.balanceOf(who),row_balanceOf(who))

def row_allowance(+src: F.Address,+spender: F.Address) -> R.row(T.Token,T.Call,T.method,T.Call.allowance{src,spender},answer.allowance(src,spender)):
  +e => +s => +b => R.nonpayable(T.Token,RT.zero(C.pay(e)),R.body(T.Token,T.method(T.Call.allowance{src,spender})),e,s,b,
    answer.allowance(src,spender,zero_env(),s,b),{==})
def raw_allowance(+src: F.Address,+spender: F.Address) -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.allowance{src,spender},answer.allowance(src,spender)):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.allowance{src,spender},answer.allowance(src,spender),row_allowance(src,spender))
