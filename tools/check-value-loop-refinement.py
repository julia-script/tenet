#!/usr/bin/env python3
"""Lower two checked Nat loops and compare the real backedges with independent Cancun execution."""
import argparse
import json
import math
from pathlib import Path
import random
import re
import runpy
import subprocess
import tempfile

from eth.vm.message import Message
from eth_hash.auto import keccak

TOOLS = Path(__file__).resolve().parent


def run(cmd, *, ok=True, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=300)
    if r.returncode != (0 if ok else 1):
        raise AssertionError((cmd, r.returncode, r.stdout, r.stderr))
    return r.stdout + r.stderr


def instructions(runtime):
    pc = 0
    while pc < len(runtime):
        op = runtime[pc]
        width = op - 0x5f if 0x60 <= op <= 0x7f else 0
        yield pc, op
        pc += 1 + width


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('tenet', 'frontend', 'source'):
        p.add_argument('--' + name, type=Path, required=True)
    a = p.parse_args()
    tenet, frontend = a.tenet.resolve(), a.frontend.resolve()
    original = a.source.read_text()
    text = original[original.index('def sqrt('):original.index('contract LiquidityPair:')].removesuffix('@abi(solidity_v1)\n')
    adapter = 'contract Root:\n  state:\n    value: U256\n  view root(x: U256) -> U256: sqrt(x)\n'
    sequence = """import Base
def iterate(+input: U256) -> U256:
  +left = input
  +right = 1
  repeat at most 2:
    if right >= 1000: return left
    left = U256.add_wrap(left,right)
    right = U256.add_wrap(left,1)
  return left
contract Sequence:
  state:
    last: U256
  view apply(x: U256) -> U256: iterate(x)
"""
    mask = (1 << 256) - 1
    rng = random.Random(31)
    samples = [0,1,2,3,4,5,7,8,9,15,16,17,997,998,999,1000,2**128-1,2**128,mask]
    samples += [rng.getrandbits(256) for _ in range(32)]

    def sequence_answer(x, bound):
        left, right = x, 1
        for _ in range(bound):
            if right >= 1000:
                return left
            left = (left + right) & mask
            right = (left + 1) & mask
        return left

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        source, book = d/'subject.tenet', d/'subject.bendtt'
        creation, code, output = d/'creation.bin', d/'runtime.bin', d/'artifact.json'
        checked = [tenet,'validate-image','--book',book,creation,code]
        deploy = runpy.run_path(str(TOOLS/'check-cli.py'))['deploy_cancun']
        for bound in (None, 2, 1, 0):
            source.write_text('import Base\n' + text + adapter if bound is None else
                              sequence.replace('at most 2', f'at most {bound}'))
            run([frontend,'prove','--verdict',source,'-o',book], cwd=frontend.parents[3])
            run([tenet,'lower-book',book,'-o',output])
            image=json.loads(output.read_bytes())
            init, runtime = [bytes.fromhex(image[key][2:]) for key in ('bytecode','deployedBytecode')]
            assert init.endswith(runtime)
            def candidate(new):
                assert len(new) == len(runtime)
                creation.write_bytes(init[:-len(runtime)]+new)
                code.write_bytes(new)
            candidate(runtime)
            assert 'bytecode refinement checked' in run(checked)
            state, account, sender, tx, vm, _ = deploy(image)
            selector=keccak(b'root(uint256)' if bound is None else b'apply(uint256)')[:4]
            def replay(raw):
                for x in samples:
                    msg=Message(5_000_000,account,sender,0,selector+x.to_bytes(32,'big'),raw,is_static=True)
                    result=vm.apply_message(state,msg,tx)
                    expect=math.isqrt(x) if bound is None else sequence_answer(x,bound)
                    assert not result.is_error and result.output==expect.to_bytes(32,'big'), (bound,x,expect,result.output)
            replay(runtime)
            if bound == 2:
                old_body = source.read_text()
                modified = old_body.replace('right = U256.add_wrap(left,1)', 'right = U256.add_wrap(input,1)')
                assert modified != old_body
                source.write_text(modified)
                run([frontend,'prove','--verdict',source,'-o',book], cwd=frontend.parents[3])
                run(checked,ok=False)
                run([tenet,'lower-book',book,'-o',output])
                altered_image=json.loads(output.read_bytes())
                changed=bytes.fromhex(altered_image['deployedBytecode'][2:])
                msg=Message(5_000_000,account,sender,0,selector+(4).to_bytes(32,'big'),changed,is_static=True)
                result=vm.apply_message(state,msg,tx)
                assert not result.is_error and int.from_bytes(result.output,'big')==10 and sequence_answer(4,2)==11
            if bound is not None:
                continue
            ins=list(instructions(runtime))
            headers=[i for i,(at,op) in enumerate(ins) if op==0x5b and runtime[at+1:at+3]==b'\x80\x15']
            assert len(headers)==1
            h=headers[0]
            # The comparison uses two different registers; reversing their
            # evaluation order and switching LT to GT gives a second correct image.
            at=next(pc for pc,op in ins[h:] if op==0x10)
            left,right=runtime[at-2:at]
            assert 0x81<=left<0x8f and 0x81<=right<0x8f
            alternative=bytearray(runtime)
            alternative[at-2:at+1]=bytes((right-1,left+1,0x11))
            candidate(alternative)
            assert 'bytecode refinement checked' in run(checked)
            replay(bytes(alternative))
            back=next(i for i in range(h+1,len(ins)) if ins[i][1]==0x56)
            exhausted=ins[back+1][0]
            gate_jumps=[i for i in range(h,back) if ins[i][1]==0x57]
            assert len(gate_jumps)==2
            stopped=int.from_bytes(runtime[ins[gate_jumps[1]-1][0]+1:ins[gate_jumps[1]][0]],'big')
            sub=next(pc for pc,op in ins[h:back] if op==3)
            div=next(pc for pc,op in ins[h:back] if op==4)
            updates=next(pc for pc,op in ins[h:back] if 0x90<=op<=0x9f)
            corruptions=[(at,0x11),(div,0x01),(sub,0x01),(exhausted+1,0x81),
                         (stopped+1,0x81),(updates,0x92),(ins[back][0]-1,exhausted),
                         (ins[h][0]-1,0x00 if runtime[ins[h][0]-1] else 0x01)]
            for where,bad in corruptions:
                mutant=bytearray(runtime)
                assert mutant[where]!=bad
                mutant[where]=bad
                candidate(mutant)
                run(checked,ok=False)
            candidate(runtime)
            original_book=book.read_text()
            altered,count=re.subn(r'(?m)^(access_3a_div__or : [^\n]+ =\n  )[^\n]+',
                                   lambda m:m[1]+'λa => λb => λotherwise => otherwise',original_book)
            assert count==1
            book.write_text(altered)
            run([tenet,'kernel',book])
            rejection=run(checked,ok=False)
            assert 'untrusted' in rejection.lower() or 'unauthentic' in rejection.lower() or 'refinement rejected' in rejection.lower(),rejection
        # A loop in the same book as ABI casts, packed tuple results and
        # transactional helpers must preserve each of their established rules.
        lp = runpy.run_path(str(TOOLS/'check-pair-lp-refinement.py'))
        mixed = lp['source'](original).replace('@abi(solidity_v1)\ncontract LiquidityPair:',
                                               text + '@abi(solidity_v1)\ncontract LiquidityPair:')
        mixed += '\n  view root(x: U256) -> U256: sqrt(x)\n'
        source.write_text(mixed)
        run([frontend,'prove','--verdict',source,'-o',book], cwd=frontend.parents[3])
        run([tenet,'lower-book',book,'-o',output])
        image = json.loads(output.read_bytes())
        raw = bytes.fromhex(image['deployedBytecode'][2:])
        init = bytes.fromhex(image['bytecode'][2:])
        code.write_bytes(raw)
        creation.write_bytes(init)
        assert 'bytecode refinement checked' in run(checked)
        for data, expected in [(keccak(b'decimals()')[:4], 18),
                               (keccak(b'root(uint256)')[:4]+(121).to_bytes(32,'big'), 11)]:
            assert lp['invoke'](raw, data, original=False)==(False, expected.to_bytes(32,'big'))
        print(f'{len(samples)*5} independent Cancun comparisons, eight bytecode mutations and two incompatible checked source definitions rejected.')


if __name__=='__main__':
    main()
