# Original generated Cancun cases

The corpus in `tools/fixtures/anchors/generated` runs the immutable bootstrap generator at commit `cbff6f4819683cc09c234c4da162cd44449eee32`. It contains 2,445 original root inputs from all 48 projects, including 106 constructor invocations. There are 1,594 `artifact.silk::testMethod` frames covering its four variants for every method and their extra rejection probes. The remaining frames come from artifact preparation, initial model dispatch and the stateful generator in `model_cases.silk`. The latter skips stateless projects in the original compiler.

Each gzip file has the same independent py-evm frame format as the CI fixture corpus. The `cases` array holds actual Cancun outcomes, including every nested frame. Frames refer to SHA-256-addressed data blobs and account snapshots. The matching `original` row records the generator phase, method, variant, incoming balance including the entry transfer, supplied foreign responses, callback tree inputs, original receipt, callback receipts and any differences. A supplied response includes success, raw bytes and a forced balance gift. Inputs retain unconsumed responses. Handoff snapshots cover the subject's persistent storage, transient storage, balance, emitted logs and raw request/reply. Static writes are captured even when the original executor returns a host-level `WriteInStaticFrame` error.

An original `state` points to a content-addressed `logicalStates` entry. `testMethod` records its exact source data literal, with `V` as the contract module alias. `model_cases` records the actual closed source value produced by kernel reduction. Its `nodes` array is a postorder DAG. A string is a kernel label, a pair of earlier indices is a kernel tuple, and the last node is the root. The preparation cases begin with empty storage. `mappingPreimages` maps physical Keccak digests to the original key and base-slot word. Replay recomputes each digest, including intermediate nested mapping keys. ABI, storage layout and the SHA-256 of the complete original build artifact are recorded per project.

The recorder installs ordinary bytecode at the foreign addresses reached by each schedule. Calls and callbacks execute with real Cancun value transfer and static inheritance. A funded helper transfers a scripted gift with SELFDESTRUCT. Ethereum precompiles execute normally. The before/after snapshots retain foreign code and balances so the replay needs only py-evm and the recorded file. Each root gets 30 million gas, the original timestamp, height, chain ID and frame context. The original abstract generator has no gas budget for comparison.

## Two differences

The `composed-calls` generator calls a mutating entry from inside a static query under two enclosing replies. The original nested receipt reports `Revert`. Cancun reports `WriteProtection`. Both calls fail with empty output and roll back. The outer result, logs, balances, storage and transient storage agree in both cases. Each affected row records `callback[0].status` and preserves both raw observations. All other comparisons match. Kernel-entry comparisons should use the `cases` array as the independent reference.

## Replay

The CI command verifies each file against its pinned digest, checks the baseline bytecode, source states and mapping preimages, then re-executes every root and compares external calls, callbacks, snapshots, logs and original/Cancun discrepancies. Use py-evm 0.12.1b1 and eth-hash with the pycryptodome backend.

```sh
tools/model_anchors/check.py
```

## Re-record from the immutable generator

Provide the pinned Silk compiler and Bend source frontend used by the baseline, plus a directory of original JSON build artifacts named for each of the 48 example projects. The observer can be attached only to an unmodified checkout of the pinned baseline. It reads the existing generator's actual frame, state and response values. Production sources are unaffected. Each instrumented build must still finish every ordinary proof check and emit an artifact byte-for-byte equal to the reference.

```sh
git worktree add --detach /tmp/tenet-generator cbff6f4819683cc09c234c4da162cd44449eee32
python tools/model_anchors/instrument.py /tmp/tenet-generator
(cd /tmp/tenet-generator && silk build)
python tools/model_anchors/capture.py --jobs 2 /tmp/tenet-generator /path/to/baseline-artifacts /tmp/tenet-captures
python tools/model_anchors/record.py /tmp/tenet-captures /tmp/tenet-generated
```
