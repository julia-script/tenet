"""Tenet's adapter to the pinned Ethereum execution specification."""
import json
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def replay(path):
    from ethereum_spec_tools.evm_tools.statetest import read_test_cases, run_test_case
    from ethereum_spec_tools.evm_tools.t8n import ForkCache

    results = []
    with ForkCache() as forks:
        for case in read_test_cases(path):
            if case.fork_name != "Cancun":
                continue
            result = run_test_case(case, forks)
            state = "0x" + result.state_root.hex()
            logs = "0x" + result.logs_hash.hex()
            passed = (state == case.post["hash"] and logs == case.post["logs"]
                      and bool(result.rejected) == bool(case.post.get("expectException")))
            results.append(dict(name=case.key, index=case.index, stateRoot=state, logsHash=logs,
                                gasUsed=int(result.gas_used), passed=passed))
    if not results:
        raise ValueError("fixture contains no Cancun post-states")
    print(json.dumps(results))
    return 0 if all(case["passed"] for case in results) else 1


def native_tool(options, source, scratch, require_native):
    """Use the usual t8n parser and trie/receipt serialization."""
    import os
    import subprocess
    from ethereum.exceptions import EthereumException
    from ethereum.forks.cancun import fork
    from ethereum.forks.cancun.blocks import Log
    from ethereum.forks.cancun.fork_types import Account, Address
    from ethereum.forks.cancun.state import destroy_account, set_account, set_account_balance, set_storage
    from ethereum.forks.cancun.vm.exceptions import ExceptionalHalt
    from ethereum_rlp import rlp
    from ethereum_spec_tools.evm_tools.loaders.fork_loader import ForkLoad
    from ethereum_spec_tools.evm_tools.t8n import ForkCache, T8N
    from ethereum_types.bytes import Bytes32
    from ethereum_types.numeric import U64, U256, Uint

    def hx(x):
        return "0x" + x.hex()

    def raw(x):
        return bytes.fromhex(x[2:])

    def install(state, before, after, coinbase=None):
        # Commit changed accounts and slots only. Transient storage and warmth
        # have transaction lifetime and are absent from the persistent trie.
        for key in before.keys() - after.keys():
            destroy_account(state, Address(raw(key)))
        for key, item in after.items():
            addr = Address(raw(key))
            old = before.get(key, {})
            account = Account(Uint(item["nonce"]), U256(int(item["balance"], 16)), raw(item["code"]))
            if addr == coinbase and not (account.nonce or account.balance or account.code):
                destroy_account(state, addr)
                continue
            if (key not in before or int(account.balance) != int(old.get("balance", "0"), 16)
                    or int(account.nonce) != int(old.get("nonce", "0"), 16) or account.code != raw(old.get("code", "0x"))):
                set_account(state, addr, account)
            prev, new = old.get("storage", {}), item["storage"]
            for slot in prev.keys() | new.keys():
                value = int(new.get(slot, "0"), 16)
                if value != int(prev.get(slot, "0"), 16):
                    set_storage(state, addr, Bytes32(raw(slot)), U256(value))

    def block_context(env):
        return dict(timestamp=hex(env.time), number=hex(env.number), coinbase=hx(env.coinbase),
                    gasLimit=hex(env.block_gas_limit), baseFee=hex(env.base_fee_per_gas),
                    prevRandao=hx(env.prev_randao), chainId=hex(env.chain_id),
                    blobBaseFee=hex(fork.calculate_blob_gas_price(env.excess_blob_gas)),
                    blockHashes=[hx(x) if x is not None else None for x in env.block_hashes])

    def native_frame(frame):
        message_file = Path(scratch) / "native-message.json"
        message_file.write_text(json.dumps(frame))
        execution = subprocess.run([sys.argv[3], "frame", "--world", str(message_file)], capture_output=True,
                                   env=dict(os.environ, TENET_PYTHON=sys.executable))
        if execution.returncode == 3:
            raise ValueError(execution.stderr.decode(errors="replace").strip())
        if execution.returncode:
            if require_native:
                raise ValueError("native execution failed: " + execution.stderr.decode(errors="replace"))
            return None
        return json.loads(execution.stdout)

    class NativeFork(ForkLoad):
        def process_unchecked_system_transaction(self, block_env, target_address, data):
            if target_address != fork.BEACON_ROOTS_ADDRESS:
                raise ValueError("unexpected Cancun system contract")
            before = tool.alloc.to_json()
            result = native_frame(dict(alloc=before, parentBeaconBlockRoot=hx(data), **block_context(block_env)))
            if result is None:
                return super().process_unchecked_system_transaction(block_env, target_address, data)
            # This unchecked system operation has no block receipt, logs or gas charge.
            install(block_env.state, before, result["accounts"])

        def process_withdrawals(self, block_env, block_output, withdrawals):
            if not withdrawals:
                return
            payout = [dict(address=hx(wd.address), amount=hex(wd.amount)) for wd in withdrawals]
            balances = native_frame(dict(alloc=tool.alloc.to_json(), withdrawals=payout))
            if balances is None:
                return super().process_withdrawals(block_env, block_output, withdrawals)
            for index, (withdrawal, balance) in enumerate(zip(withdrawals, balances, strict=True)):
                fork.trie_set(block_output.withdrawals_trie, rlp.encode(Uint(index)), rlp.encode(withdrawal))
                set_account_balance(block_env.state, withdrawal.address, U256(int(balance, 16)))

        def process_transaction(self, block_env, block_output, tx, index):
            env, out = block_env, block_output
            if int(tx.gas) >= 2**64 or int(env.block_gas_limit) >= 2**64:
                if require_native:
                    raise ValueError("native signed execution requires a uint64 block gas limit")
                return super().process_transaction(env, out, tx, index)
            # The transaction trie includes parsed but rejected transactions, just as in pinned t8n.
            key = rlp.encode(index)
            fork.trie_set(out.transactions_trie, key, fork.encode_transaction(tx))
            try:
                sender = fork.recover_sender(env.chain_id, tx)
            except EthereumException:
                # Intrinsic gas and block limits can take precedence over a bad signature.
                fork.validate_transaction(tx)
                fork.check_transaction(env, out, tx)
                raise
            before = tool.alloc.to_json()
            envelope = dict(nonce=hex(tx.nonce), blockGasRemaining=hex(env.block_gas_limit - out.block_gas_used))
            if not tx.to:
                envelope["create"] = True
            frame = dict(transaction=envelope, alloc=before, to=hx(tx.to or bytes(20)), caller=hx(sender), gas=hex(tx.gas),
                         value=hex(tx.value), data=hx(tx.data), **block_context(env))
            if isinstance(tx, (fork.FeeMarketTransaction, fork.BlobTransaction)):
                envelope.update(maxFeePerGas=hex(tx.max_fee_per_gas), maxPriorityFeePerGas=hex(tx.max_priority_fee_per_gas))
            else:
                frame["gasPrice"] = hex(tx.gas_price)
            if isinstance(tx, fork.BlobTransaction):
                envelope.update(maxFeePerBlobGas=hex(tx.max_fee_per_blob_gas),
                                blobGasRemaining=hex(fork.MAX_BLOB_GAS_PER_BLOCK - out.blob_gas_used))
                frame["blobHashes"] = [hx(h) for h in tx.blob_versioned_hashes]
            if hasattr(tx, "access_list"):
                frame["accessList"] = [dict(address=hx(x.account), storageKeys=[hx(k) for k in x.slots])
                                       for x in tx.access_list]
            native = native_frame(frame)
            if native is None:
                return super().process_transaction(env, out, tx, index)
            if "rejected" in native:
                # Preserve the exact pinned t8n diagnostic for the rejected index.
                fork.validate_transaction(tx)
                fork.check_transaction(env, out, tx)
                raise ValueError("unexpected native rejection: " + native["rejected"])
            receipt = native["receipt"]
            install(env.state, before, receipt["accounts"], env.coinbase)
            out.block_gas_used += Uint(native["gasUsed"])
            out.blob_gas_used += U64(native["blobGasUsed"])
            logs = tuple(Log(Address(raw(log["address"])), tuple(Bytes32(raw(t)) for t in log["topics"]),
                             raw(log["data"])) for log in receipt["logs"])
            error = None if receipt["status"] == "success" else ExceptionalHalt()
            encoded = fork.make_receipt(tx, error, out.block_gas_used, logs)
            fork.trie_set(out.receipts_trie, key, encoded)
            out.receipt_keys += (key,)
            out.block_logs += logs

    with ForkCache() as cache:
        tool = T8N(options, sys.stdout, source, cache)
        tool.fork = NativeFork(tool.fork.hardfork)
        return tool.run()


def execute(path):
    from tempfile import TemporaryDirectory
    from ethereum_spec_tools.evm_tools import create_parser

    with open(path) as source, TemporaryDirectory(prefix="tenet-transition-") as scratch:
        block = json.load(source)
        if not isinstance(block, dict) or not {"alloc", "env", "txs"}.issubset(block):
            raise ValueError("expected alloc, env and txs in the transition file")
        chain_id = block.get("chainId", 1)
        if isinstance(chain_id, str):
            chain_id = int(chain_id, 0)
        if type(chain_id) is not int or not 0 <= chain_id < 2**64:
            raise ValueError("chainId must be an unsigned 64-bit integer")
        source.seek(0)
        options = create_parser().parse_args(["t8n", "--state.fork", "Cancun", "--state.chainid", str(chain_id),
                        "--input.alloc", "stdin", "--input.env", "stdin", "--input.txs", "stdin",
                        "--output.alloc", "stdout", "--output.result", "stdout", "--output.body", "stdout",
                        "--output.basedir", scratch])
        return native_tool(options, source, scratch, sys.argv[1] == "execute-native")


def precompile(path):
    import resource
    from types import SimpleNamespace

    from ethereum.forks.cancun.vm.exceptions import ExceptionalHalt
    from ethereum.forks.cancun.vm.precompiled_contracts.mapping import PRE_COMPILED_CONTRACTS
    from ethereum_types.numeric import Uint

    # The Silk simulator abstracts available gas. Bound host work separately
    # when a caller forwards that abstract maximum to a costly precompile.
    for category, ceiling in [(resource.RLIMIT_CPU, 15), (resource.RLIMIT_AS, 768 << 20)]:
        soft, hard = resource.getrlimit(category)
        limits = [n for n in (soft, hard, ceiling) if n != resource.RLIM_INFINITY]
        resource.setrlimit(category, (min(limits), hard))
    raw = Path(path).read_bytes()
    target = raw[:1].rjust(20, b"\0")
    gas = Uint(int.from_bytes(raw[1:33], "big") + int.from_bytes(raw[33:35], "big"))
    frame = SimpleNamespace(message=SimpleNamespace(data=raw[35:]), gas_left=gas, output=b"")
    try:
        PRE_COMPILED_CONTRACTS[target](frame)
    except ExceptionalHalt:
        return 3
    except (MemoryError, OverflowError):
        return 4
    sys.stdout.buffer.write((int(gas) - int(frame.gas_left)).to_bytes(32, "big"))
    sys.stdout.buffer.write(frame.output)
    return 0


def main():
    try:
        installed = version("ethereum-execution")
    except PackageNotFoundError:
        installed = None
    if installed != "2.20.0":
        print("Tenet needs ethereum-execution==2.20.0 in its Python environment", file=sys.stderr)
        return 2
    if sys.argv[1] == "precompile":
        return precompile(sys.argv[2])
    try:
        return execute(sys.argv[2]) if sys.argv[1] in ("execute", "execute-native") else replay(sys.argv[2])
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Invalid Cancun input: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
