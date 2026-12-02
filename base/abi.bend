import Base
import ./numbers.bend as N

# ABI words are big-endian; Word bits are least significant first.
def Abi.width(bytes: Nat) -> Nat:
  match bytes:
    case 0n: 0n
    case 1n+p: Nat.add(Abi.width(p), 8n)

def Abi.join(n: Nat, low: Word(n), high: Word(8n)) -> Word(Nat.add(n, 8n)):
  match n:
    case 0n: high
    case 1n+p:
      match low:
        case WCon{b, tail}:
          WCon{b, Abi.join(p, tail, high)}

type Decoded<-n: Nat> is Data:
  ReadBytes{value: Word(Abi.width(n)), rest: List<&2, Word(8n)>}

def Abi.prepend(p: Nat, high: Word(8n), tail: Maybe<&2, Decoded<p>>) -> Maybe<&2, Decoded<1n+p>>:
  match tail:
    case None{}: None{}
    case Some{ReadBytes{low, rest}}:
      Some{ReadBytes{Abi.join(Abi.width(p), low, high), rest}}

def Abi.take(n: Nat, bs: List<&2, Word(8n)>) -> Maybe<&2, Decoded<n>>:
  match n:
    case 0n: Some{ReadBytes{WNil{}, bs}}
    case 1n++p:
      match bs:
        case Nil{}: None{}
        case Con{h, t}: Abi.prepend(p, h, Abi.take(p, t))

def Abi.exact(-n: Nat, decoded: Maybe<&2, Decoded<n>>) -> Maybe<&2, Word(Abi.width(n))>:
  match decoded:
    case None{}: None{}
    case Some{ReadBytes{value, Nil{}}}: Some{value}
    case Some{ReadBytes{value, Con{h, t}}}: None{}

def Abi.word(bs: List<&2, Word(8n)>) -> Maybe<&2, N.U256>:
  Abi.exact(32n, Abi.take(32n, bs))

def Abi.zeros(n: Nat) -> List<&2, Word(8n)>:
  match n:
    case 0n: Nil{}
    case 1n+p: Con{Word.zero(8n), Abi.zeros(p)}

def Abi.truncated(n: Nat) -> {Abi.take(1n+n, Abi.zeros(n)) == None{} : Maybe<&2, Decoded<1n+n>>}:
  match n:
    case 0n: {==}
    case 1n+p:
      Equal.cong(Maybe<&2, Decoded<1n+p>>, Maybe<&2, Decoded<1n+1n+p>>, x => Abi.prepend(1n+p, Word.zero(8n), x),
        Abi.take(1n+p, Abi.zeros(p)), None{}, Abi.truncated(p))
