# Frozen outside suites

Use Node 22.14.0 with npm, Git and Python 3.11. The runner fetches the exact commits from `pins.json`, checks each patch against that commit, and installs the two upstream JavaScript projects with their original locks. The Solidity controls use solc 0.8.30, 0.4.26 and 0.5.16. WETH runs in py-evm 0.12.1b1. The JS suites use the Cancun Hardhat network pinned by OpenZeppelin’s package lock. The v2-core matcher and test versions come from its original Yarn lock. The network binds to loopback on a free port and stops at the end of the run.

Install the Python test dependency and run all independent Solidity controls from the Tenet root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install 'py-evm==0.12.1b1' 'eth-hash[pycryptodome]'
tools/test-s2-contracts --reference
```

Run one control with `--suite erc20`, `--suite weth` or `--suite pair`. To exercise Tenet’s bytecode at M5, build the corresponding project with `tenet build --release` and pass the resulting artifact. The runner deploys creation bytecode independently and calls the deployed contract.

```sh
tools/test-s2-contracts --suite erc20 --artifact /path/to/erc20-artifact.json
tools/test-s2-contracts --suite weth  --artifact /path/to/weth-artifact.json
tools/test-s2-contracts --suite pair  --artifact /path/to/pair-artifact.json
```

| Suite | Outside cases running | Outside cases marked pending | Supplemental |
| --- | ---: | ---: | --- |
| ERC-20 | 27 | 0 | Three tests of metadata, authorization and transfer behavior |
| WETH9 | 12 | 0 | Fallback, forced ETH, logs and recipient behavior |
| v2-core | 24 | 2 | Independent balance observations, callback, lock and token returns |

Each directory contains its `suite.patch` and `EXCLUSIONS.md`. The S2 CI gate runs the controls while the candidate sources await compilation. A successful control run validates the adapter and its test inventory. The Tenet artifact runs are a separate M5 gate.
