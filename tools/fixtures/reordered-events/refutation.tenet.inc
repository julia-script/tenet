def z() -> N.U256: Word.zero(256n)
def wallet() -> C.Env:
  C.Env{Word.zero(160n),z(),z(),z(),Word.zero(160n),z(),False{}}
def indexed(topics: List<&2,N.U256>) -> Bool:
  match topics:
    case Con{x,Con{y,ys}}: True{}
    case other: False{}
def first(tree: F.Run<J.Journal>) -> Bool:
  match tree:
    case F.Logged{F.Log{topics,data},rest}: indexed(topics)
    case other: False{}
def actual() -> F.Run<J.Journal>:
  U.run(J.Journal,U.step(J.Journal,J.Call,J.method,J.Call.record{z()}),wallet(),J.empty_state(),z())
def claimed() -> F.Run<J.Journal>:
  R.tree(J.Journal,answer.record(z(),wallet(),J.empty_state(),z()))
def observed() -> {first(actual()) == True{} : Bool}: {==}
def swapped() -> {first(claimed()) == False{} : Bool}: {==}
def impossible(x: Bool) -> Type:
  match x:
    case True{}: Empty
    case False{}: Unit
def contradiction(h: {True{} == False{} : Bool}) -> Empty:
  %Equal.sym(Bool,True{},False{},h) : impossible(_)
  Unit{}
def Ordered() -> Type:
  @+delta: N.U256 -> R.row(J.Journal,J.Call,J.method,J.Call.record{delta},answer.record(delta))
def refuted(h: Ordered) -> Empty:
  seen = Equal.cong(F.Run<J.Journal>,Bool,first,actual(),claimed(),h(z(),wallet(),J.empty_state(),z()))
  wanted = Equal.trans(Bool,first(actual()),first(claimed()),False{},seen,swapped())
  contradiction(Equal.trans(Bool,True{},first(actual()),False{},Equal.sym(Bool,first(actual()),True{},observed()),wanted))
