# ERC-20 address fields and guards

An independent reviewer examined the checked projection at `21815ce` and reran the ERC-20 and address-slot gates at `4414b2f`. All 40 OpenZeppelin Cancun frames and all 48 solc address-slot controls matched. Swapping the equal-typed balance and needed amount in a custom error changed the observed revert bytes and failed symbolic validation.

The reviewer also compiled a fresh `who == old && next != old` guard with a typed `Denied{who,old}` error in Tenet and Solidity. The 48 independent Cancun cases varied caller, stored and proposed owner, static status, malformed input and nonzero upper storage bits. Both runtimes agreed on status, exact error bytes and the complete slot after execution.

Initial state symbols, parameters, the caller and resumed records have distinct identities. Reads narrow physical storage to the checked 160-bit field. Writes preserve the upper 96 bits from the current physical slot. Strict and modern ABI inputs enforce clean address heads, and the legacy decoder masks them. The current mapping projection refuses stored address fields used as keys. No blocking soundness finding remained in this domain.
