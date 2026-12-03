# Uniswap v2 pair and LP token

| Frozen input | Selection |
| --- | --- |
| Revision | Uniswap/v2-core v1.0.1, `4dd59067c76dea4a0e8e4bfdda41877a6b16dedc` |
| Outside suites | `test/UniswapV2Pair.spec.ts` and `test/UniswapV2ERC20.spec.ts` |
| Excluded test | `UniswapV2Pair / swap:gas` requires an exact instruction-dependent gas count for the original Istanbul bytecode. |
| Excluded test | `UniswapV2ERC20 / permit` exercises the EIP-2612 signature interface, absent from this pair. |
| Excluded assertions | The first LP metadata test also asserts `DOMAIN_SEPARATOR()` and `PERMIT_TYPEHASH()`. Both are permit-specific. Its other five assertions run. |
| Run count | 24 upstream cases pass, two named cases are pending. One independent callback/observation case also runs. |

Direct deployment takes the fee factory and two ordered assets. The fee stub supports the original fee-off and fee-on cases. Factory creation, CREATE2 and factory administration belong to a separate upstream suite. The LP tests transact in actual shares minted by the deployed pair. Initial funding covers the 1,000 permanently locked shares, so the holder starts with the original test amount and total supply includes the additional 1,000. The cumulative-price assertions retain their original expected timestamps and values. The Cancun adapter sets the next mined block’s timestamp directly. The added probe supplies two different balances, checks callback calldata and old reserves, tests the live lock and exercises empty, false, short and noncanonical token replies.
