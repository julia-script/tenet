# Mapping keys obtained during execution

The checked Pair share operations use four classes of address beyond public inputs and the caller. A factory query supplies the fee recipient, the contract owns LP tokens presented for burning, the zero address receives minimum liquidity and a state field can hold a recipient.

The projector records each address when its checked value becomes available. A map version records which addresses existed at that point. Nested keys preserve their outer and inner indices as independent values. A static query may return a new address, after which the current logical maps can be sampled at that address. A mutable handoff gives the continuation a new logical state. Earlier map versions cannot be sampled at addresses first learned after the handoff. The existing prefix non-overlap storage premise still applies.

The regression imports the frozen issue and destroy actions and compares them to the unmodified Solidity _mint and _burn implementations. Forty ordinary/static Cancun executions cover distinct and aliasing recipients, zero addresses, short and dirty factory replies, reverts and overflow rollback. Receipts, output bytes, child calls and the sampled storage cells agree. Replacing the contract address with the caller changes an observed balance and fails bytecode validation.
