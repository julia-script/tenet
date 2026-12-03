# Prove a selected raw call for every environment, state, balance and byte string.
# Each row's answer comes from the frozen getter table.
def zero_env() -> C.Env:
  C.Env{Word.zero(160n),Word.zero(256n),Word.zero(256n),Word.zero(256n),Word.zero(160n),Word.zero(256n),False{}}

def row_name() -> R.row(W.WrappedEther,W.Call,W.method,W.Call.name{},answer.name):
  +e => +s => +b => R.nonpayable(W.WrappedEther,RT.zero(C.pay(e)),R.body(W.WrappedEther,W.method(W.Call.name{})),e,s,b,
    answer.name(zero_env(),s,b),{==})
def raw_name() -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.name{},answer.name):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.name{},answer.name,row_name())

def row_symbol() -> R.row(W.WrappedEther,W.Call,W.method,W.Call.symbol{},answer.symbol):
  +e => +s => +b => R.nonpayable(W.WrappedEther,RT.zero(C.pay(e)),R.body(W.WrappedEther,W.method(W.Call.symbol{})),e,s,b,
    answer.symbol(zero_env(),s,b),{==})
def raw_symbol() -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.symbol{},answer.symbol):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.symbol{},answer.symbol,row_symbol())

def row_decimals() -> R.row(W.WrappedEther,W.Call,W.method,W.Call.decimals{},answer.decimals):
  +e => +s => +b => R.nonpayable(W.WrappedEther,RT.zero(C.pay(e)),R.body(W.WrappedEther,W.method(W.Call.decimals{})),e,s,b,
    answer.decimals(zero_env(),s,b),{==})
def raw_decimals() -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.decimals{},answer.decimals):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.decimals{},answer.decimals,row_decimals())

def row_totalSupply() -> R.row(W.WrappedEther,W.Call,W.method,W.Call.totalSupply{},answer.totalSupply):
  +e => +s => +b => R.nonpayable(W.WrappedEther,RT.zero(C.pay(e)),R.body(W.WrappedEther,W.method(W.Call.totalSupply{})),e,s,b,
    answer.totalSupply(zero_env(),s,b),{==})
def raw_totalSupply() -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.totalSupply{},answer.totalSupply):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.totalSupply{},answer.totalSupply,row_totalSupply())

def row_balanceOf(+who: F.Address) -> R.row(W.WrappedEther,W.Call,W.method,W.Call.balanceOf{who},answer.balanceOf(who)):
  +e => +s => +b => R.nonpayable(W.WrappedEther,RT.zero(C.pay(e)),R.body(W.WrappedEther,W.method(W.Call.balanceOf{who})),e,s,b,
    answer.balanceOf(who,zero_env(),s,b),{==})
def raw_balanceOf(+who: F.Address) -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.balanceOf{who},answer.balanceOf(who)):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.balanceOf{who},answer.balanceOf(who),row_balanceOf(who))

def row_allowance(+src: F.Address,+guy: F.Address) -> R.row(W.WrappedEther,W.Call,W.method,W.Call.allowance{src,guy},answer.allowance(src,guy)):
  +e => +s => +b => R.nonpayable(W.WrappedEther,RT.zero(C.pay(e)),R.body(W.WrappedEther,W.method(W.Call.allowance{src,guy})),e,s,b,
    answer.allowance(src,guy,zero_env(),s,b),{==})
def raw_allowance(+src: F.Address,+guy: F.Address) -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.allowance{src,guy},answer.allowance(src,guy)):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.allowance{src,guy},answer.allowance(src,guy),row_allowance(src,guy))
