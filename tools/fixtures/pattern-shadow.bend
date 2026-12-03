import Base
type Wrap is Data:
  Box{value: Bool}
def select(a: Wrap,b: Wrap) -> Bool:
  match a b:
    case Box{x} Box{x}: x
def is_inner() -> {select(Box{False{}},Box{True{}}) == True{} : Bool}: {==}
def suffix(a: Wrap,x: Bool) -> Bool:
  match a:
    case Box{x}: x
def suffix_inner() -> {suffix(Box{False{}},True{}) == False{} : Bool}: {==}
def prefix(x: Bool,a: Wrap) -> Bool:
  match a:
    case Box{x}: x
def prefix_inner() -> {prefix(True{},Box{False{}}) == False{} : Bool}: {==}
def between(a: Wrap,x: Bool,b: Wrap) -> Bool:
  match a b:
    case Box{x} Box{y}: x
def between_inner() -> {between(Box{False{}},True{},Box{True{}}) == False{} : Bool}: {==}
def enabled(x: Bool) -> Type:
  match x:
    case False{}: Empty
    case True{}: Unit
def preserve(+x: Bool,a: Wrap,h: enabled(x)) -> enabled(x):
  match a:
    case Box{x}: h
