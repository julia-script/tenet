# OpenZeppelin ERC-20 behavior

| Frozen input | Selection |
| --- | --- |
| Revision | OpenZeppelin/openzeppelin-contracts v5.4.0, `c64a1edb67b6e3f4a15cca8909c9482ad33a02b0` |
| Outside suite | `test/token/ERC20/ERC20.behavior.js`, invoking `shouldBehaveLikeERC20(100n)` and its transfer and approve groups |
| Excluded behavioral tests | None. All 27 base-token cases run. |
| Supplemental cases | Metadata/constructor owner, authorization plus mint/burn supply and logs, self-transfer plus ordered receiver error |

The added Mocha fixture deploys the input bytecode and owner-mints 100 units. The upstream behavior module and its assertions are byte-identical. The pinned `forcedApproval` option selects an alternative token subclass that emits Approval on spending a finite allowance. This suite selects the standard ERC-20 branch (no Approval). Internal Solidity method wrappers in `ERC20.test.js` and other token extensions are separate test subjects. The Solidity control inherits the pinned ERC20 implementation and adds the same owner operations.
