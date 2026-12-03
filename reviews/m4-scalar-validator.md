# Scalar bytecode refinement

The initial trusted validator checks a nonpayable constructor with empty arguments and no state effects. Successful creation must return the complete supplied runtime. A runtime method takes a fixed number of ABI words and returns one word. Unknown selectors, malformed argument lengths, and disallowed payments must reach an empty REVERT. The contract passed to the validator describes the checked book's semantics. The validator reads the raw creation and runtime bytes independently of the emitter.

## Input coverage

Creation runs for zero and nonzero value, each with exactly the candidate creation bytes and with an arbitrary nonempty argument tail. CODESIZE includes the tail. CODECOPY can read the immutable candidate prefix. A reachable dependence on unknown tail bytes causes refusal.

The runtime partitions arbitrary selectors into one case per declared selector and one case containing every other selector. Length intervals cover short selectors, each exact ABI size and all intervening and trailing lengths. Zero and positive CALLVALUE are separate partitions. Arguments remain symbolic 256-bit words. A branch predicate must hold for its whole partition or be false throughout it. Interval reasoning on unsigned comparisons and the exclusion of known selectors in the default case discharge normal dispatch branches.

The symbolic stack follows Cancun operand order and refuses underflow and overflow. Jump targets must be instruction-boundary JUMPDESTs. Memory records the source word and byte position of each write, including unaligned and overlapping stores. A returned word must be the same symbolic expression as the checked result. Constant memory is also compared byte-for-byte. Successful creation must install the validated runtime exactly. A reached unimplemented instruction, loop, unresolved branch, or unverifiable memory access fails validation.

The checker assumes sufficient execution gas. Resource bounds on checker work include a maximum of eight million symbolic instructions across all partitions, 8,192 unique expressions per path, and 65,536 bytes of modeled memory. Exceeding a checker bound refuses the candidate. This slice does not yet admit storage effects, dynamic calldata, events or external calls.

## Independent controls

The Silk tests change selectors, value handling, argument lengths, loads, arithmetic, rejection and construction. For runtime mutations the constructor embeds the mutated bytes, so a mismatch between candidate files cannot account for rejection. The Python control takes a checked uniform Math book, validates its emitted binary and independently assembles the same contract with reversed selector order, a shared failure branch and unaligned memory. It checks actual deployment, returned values and malformed input under py-evm. Mutants are kept only when Cancun changes an outcome, and each kept mutant must fail refinement.

```sh
python tools/check-scalar-refinement.py --tenet /path/to/tenet --book /path/to/math.bendtt
```
