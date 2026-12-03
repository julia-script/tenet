# Vault law statement review

The integration reviewer compared the source declarations and the five kernel statements independently of the change author. The SHA-256 digests of the reviewed [source inventory](../tools/fixtures/law-visibility/vault.source) and [kernel report](../tools/fixtures/law-visibility/vault.core) are `65bc2fe50b3d5d9ff62f358f902fd943f2ee517e794be70664eb42435a9b5a38` and `d50cd6b9a117a526e8132e0e41c2e91f31fb5f19a57bf41decda68c53cf69076`.

| Source | Kernel meaning |
| --- | --- |
| `solvent` | `WordLE` compares the stored `owed` field to the actual ETH balance parameter. |
| `owed_is_sum` | The sum of the deposit map equals the unbounded-number interpretation of `owed`. |
| `only_you_withdraw` | For every copyable address `who`, and evidence that `who` differs from the caller, its deposit before the stretch is at most its deposit after. Both lookups use that same address. |
| `pays_its_caller` | `Covered` is `Unit` for a query or an ended stretch. At a mutable call, its target equals the caller and the unbounded sum of payment and remaining deposit is at most the prior deposit. |

Both movement rules use the compiled vault’s `entry`. Forced gifts and ordinary entry steps use the same conjunction of the two invariants. The constructor rule uses the generic `RT.init` and the transient projection returns `Unit`. This vault’s authored constructor does nothing and its state has no transient fields. M3 must test that a contract with a custom initializer actually binds that initializer in its generated deployment theorem.

These five obligations establish the listed predicates under the chain rules. An event sequence or a particular revert payload would require its own law.
