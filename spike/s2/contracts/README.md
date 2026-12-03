# Contracts for the S2 design test

These files are source candidates for the post-PR-2 handoff. They precede compiler support for their syntax. Each contract has a separate outside suite under `../suites`. A reference-suite pass tests the adapter against Solidity. The M5 gate requires the frozen suite against an artifact from Tenet.

The law files use candidate A. A stretch starts at a decoded call or a resumed reply and ends at the next return, revert, state-changing call or static query. Its context carries the target, caller, call value, static status and timestamp. The explicitly named balance at call entry already includes admitted value. At a resume it is the actual returned balance, which can include gifts. A recorded handoff contains the state at the boundary. Reply histories contain only requests from this frame, in execution order, including their targets, full calldata and bounded replies. Each outgoing action applies S1’s 4,096-byte reply limit. WETH additionally needs a 2,300-gas recipient stipend on its outgoing payment.

`cases` selects the first true case. `otherwise` requires the ending it names, including success. A `when` restricts a law to its stated premise. `ends` restricts it to a specified observation. State fields omitted by `s.with(...)` keep their value. Returned, Ask and Yield carry exact ordered, frame-local logs and the post-stretch state. Reverted carries exact bytes and rolls back the frame’s effects. Explicit index updates on the same map are sequential. Typed arguments come from the indicated ABI declaration. The rows in `for method ...` represent one law per public selector. `init`, `receive` and `fallback` name their own dispatch paths. Ill-formed calldata for a recognized selector is handled by the uniform ABI dispatcher. Pure comparisons and products in laws use mathematical integers unless a machine-width operation is named.

| Source | Interface choice |
| --- | --- |
| ERC-20 | Fixed metadata, deployer as owner, owner-only mint and burn from a named holder. OpenZeppelin v5 base allowance and error rules. |
| WETH9 | Empty calldata and unknown selectors deposit ETH. Forced ETH increases `totalSupply()`. Withdrawal debits the caller before handing off ETH. |
| Pair | Direct constructor takes factory, token0 and token1 in the supplied order. Operations and fees follow v2-core. LP transfers remain callable under the reserve lock. Permit and its EIP-712 getters are outside the interface. |

The sources inventory additional lowering requirements including `Error(string)`, ABI strings and tuples, narrower packed integers, bounded square root, snapshot locals around calls, a callback receiving dynamic bytes, a successful empty ERC-20 reply, and direct reads of the account balance. Candidate transaction helpers share the contract’s state. A multi-assignment evaluates its right-hand sides in written order. The pair’s pure math uses explicit overflow behavior for each operation.
