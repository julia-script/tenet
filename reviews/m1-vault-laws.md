# Vault law statement review

The integration reviewer compared the source declarations and the five kernel statements independently of the change author. The SHA-256 digests of the reviewed [source inventory](../tools/fixtures/law-visibility/vault.source) and [kernel report](../tools/fixtures/law-visibility/vault.core) are `65bc2fe50b3d5d9ff62f358f902fd943f2ee517e794be70664eb42435a9b5a38` and `b0b838c77b8867d1c4b019c1e91f6afa2a19b1bb45e8c51933532175944a4150`.

On the normal proof cutover, the independent reviewer checked the three updated kernel reports. The obligation lines and human source inventories matched the prior reports byte for byte. The dependency changes reflect the explicit call gas encoding, equivalent continuation applications, and the constructor decoder name. The forged-proof and law-argument controls still reject.

The reviewer also checked the source-only Base cutover. All 14 obligation lines and all 56 reached project definition headers across the three reports stayed byte-identical. The source closure digest covers the upstream and foundation sources and each imported library’s name and source in dependency order. Project specializations remain visible, including erased references in reached declarations. The three snapshots and adversarial law checks passed.

| Source | Kernel meaning |
| --- | --- |
| `solvent` | `WordLE` compares the stored `owed` field to the actual ETH balance parameter. |
| `owed_is_sum` | The sum of the deposit map equals the unbounded-number interpretation of `owed`. |
| `only_you_withdraw` | For every copyable address `who`, and evidence that `who` differs from the caller, its deposit before the stretch is at most its deposit after. Both lookups use that same address. |
| `pays_its_caller` | `Covered` is `Unit` for a query or an ended stretch. At a mutable call, its target equals the caller and the unbounded sum of payment and remaining deposit is at most the prior deposit. |

The reviewer traced both movement rules and the step rule through `observed_entry` and `U.run` to the vault's actual decoder and method. The gift rule preserves the same conjunction of invariants. The constructor rule invokes the vault's `init` on `empty_state` through its ABI decoder and selected action. Its transient projection is `Unit`. The separate Guarded-init proof checks a constructor that writes storage and rejects an invalid argument with a declared custom error.

These five obligations establish the listed predicates under the chain rules. An event sequence or a particular revert payload would require its own law.
