"""Replay the four frozen Pair arithmetic helpers against independent Cancun executions."""
import argparse
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

HERE = Path(__file__).resolve().parent
tools = runpy.run_path(str(HERE / "check-pair-queries.py"))
anchors = tools["anchors"]
word, data, apps = tools["word"], tools["data"], tools["apps"]
SOLIDITY = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
contract MathSample {
  uint256 value;
  function add(uint x,uint y) internal pure returns (uint z) { unchecked { z=x+y; } require(z>=x,"ds-math-add-overflow"); }
  function sub(uint x,uint y) internal pure returns (uint z) { require(y<=x,"ds-math-sub-underflow"); unchecked { z=x-y; } }
  function mul(uint x,uint y) internal pure returns (uint z) { unchecked { z=x*y; } require(y==0 || z/y==x,"ds-math-mul-overflow"); }
  function sum(uint x,uint y) external returns (uint) { return value=add(x,y); }
  function product(uint x,uint y) external pure returns (uint) { return mul(x,y); }
  function decreased(uint x,uint y) external pure returns (uint) { return sub(x,y); }
  function nested(uint x,uint y) external pure returns (uint) {
    uint a=add(x,y); uint b=sub(x,y); require(b!=0); return a/b;
  }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet","solc","source"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    original = args.source.read_text()
    helpers = original[original.index("def add<"):original.index("def sqrt(")]
    entries = {"sum":"add(x,y)", "product":"mul(x,y)", "decreased":"sub(x,y)", "nested":"quotient(add(x,y),sub(x,y))"}
    source = "import Base\n" + helpers + "contract MathSample:\n  state:\n    value: U256\n"
    for name, computation in entries.items():
        q = "+" if name == "nested" else ""
        destination = "self.value" if name == "sum" else "n"
        assignment = ":=" if name == "sum" else "="
        source += (f"  entry {name}({q}x: U256, {q}y: U256) -> U256:\n    do Tx<MathSample,U256>:\n"
                   f"      {destination} {assignment} {computation}\n      return {destination}\n")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        tenet = args.tenet.resolve()
        subject, book = work / "arithmetic.tenet", work / "arithmetic.bendtt"
        env = dict(os.environ, PATH="/nonexistent")
        env.pop("TENET_BEND", None)
        subject.write_text(source)
        subprocess.run([tenet,"prove","--check-only",subject],env=env,check=True)
        subprocess.run([tenet,"prove","--verdict",subject,"-o",book],check=True)
        code = tools["runtime"](args.solc.resolve(),work,SOLIDITY,"MathSample")
        c = ExecutionContext(bytes(20),0,1,0,bytes(32),30_000_000,[],1,0,0)
        pool = anchors["BytePool"]()
        zero = word(0,256)
        frame = data("chain_3a_Env",word(0x200,160),zero,zero,word(1,256),word(0x425,160),word(1,256),data("False"))
        max_word = 2**256-1
        cases = [("sum",7,9),("sum",max_word,1),("decreased",1,9),("decreased",10,6),
                 ("product",3,7),("product",2**255,2),("nested",9,3),("nested",1,1),("nested",max_word,1)]
        with book.open("a") as out:
            for i,(method,x,y) in enumerate(cases):
                encoded = keccak(f"{method}(uint256,uint256)".encode())[:4]+x.to_bytes(32)+y.to_bytes(32)
                state = CancunVM.get_state_class()(AtomicDB(),c,BLANK_ROOT_HASH)
                state.set_code(tools["account"],code)
                state.set_storage(tools["account"],0,45)
                msg = Message(2_000_000,tools["account"],tools["caller"],0,encoded,code)
                receipt = state.computation_class.apply_message(state,msg,BaseTransactionContext(0,tools["caller"]))
                initial = data("MathSample",word(45,256))
                after = data("MathSample",word(state.get_storage(tools["account"],0),256))
                output = pool.bytes(receipt.output)
                want = data("trace_3a_Stop",output) if receipt.is_error else data("trace_3a_Over",after,output)
                got = apps("observed__entry",initial,zero,frame,pool.bytes(encoded))
                pool.flush(out)
                out.write(f"Arithmetic{i} : {{{got} == {want} : (trace_3a_Run -MathSample)}} = {{==}}\n")
        subprocess.run([tenet,"kernel",book],check=True)
        official = subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()
        subprocess.run([official, book], check=True)
        for a,b in [("return U256.div_floor(x,y)","return U256.div_floor(x,x)"),
                    ("x -? y","recipient -? y"),("Tx<A,U256>: Tx.fit_or","Tx<B,U256>: Tx.fit_or")]:
            subject.write_text(source.replace(a,b))
            invalid = subprocess.run([tenet,"prove","--check-only",subject],env=env,capture_output=True)
            assert invalid.returncode, b
    print("Nine Solidity and py-evm outcomes checked by both kernels. Three invalid helper declarations rejected.")


if __name__ == "__main__":
    main()
