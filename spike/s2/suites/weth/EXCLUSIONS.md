# DappHub WETH9

| Frozen input | Selection |
| --- | --- |
| Revision | dapphub/ds-weth `72355fbac1755331aeab354b3e4a92ca47d06b35` |
| Outside suite | Every `test*` function of `src/weth9.t.sol:WETH9Test`, including all seven `testFail*` cases |
| Excluded tests | None. All 12 run with fresh deployed contracts and funded test actors. |
| Supplemental cases | Unknown selector deposit, forced ETH, exact Deposit/Withdrawal logs, payment stipend, rollback and propagation of recipient revert bytes |

The patched setup takes the separately deployed subject. The upstream actor uses deposit and withdraw directly in place of the join/exit test-subclass aliases, preserving the actor as caller and payee. The 12 test bodies are unchanged. The upstream file comments out its event expectations. The supplemental checks assert actual log topics and data on a Cancun VM. Compilation uses solc 0.4.26 and the ds-test and erc20 gitlinks pinned by that checkout.
