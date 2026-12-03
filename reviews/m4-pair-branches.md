# Nested transaction branches and checked multiplication

The projector specializes a checked transaction at each Boolean decision. It follows both arms and records the actual predicate, branch direction, state actions, foreign observations and terminal result on each path. The raw Cancun validator replays every path and its guard, static and reply partitions. The emitter shares the prefix before a branch, so a store or event there executes once even when several later paths use it. A method can contain up to 63 decisions per path and 511 additional paths. Projection declines trees above these limits and paths with incompatible prefix positions.

The checked multiplication primitive admits a product when the first word is at most MAX divided by the nonzero second word, with divisor one when the second word is zero. The complete checked definition and its dependencies are pinned from the frozen Pair book. Overflow follows the checked transaction's rejection continuation, including the original revert data and rollback.

The independent test runs a source-checked nested transaction and a Solidity 0.5.16 contract using Uniswap's original SafeMath.mul. Forty Cancun executions compare output, success or revert, storage and ordered logs. The cases include zero operands, maximal words, adjacent overflow boundaries, static execution and an event preceding a rejection. Three bytecode changes affecting the product limit and the two branches produce observable differences and fail raw validation.

The full Pair mint path also uses a bounded square-root loop, mapping keys obtained from a query and additional nested state transitions. This test covers the multiplication and branching rules in isolation.
