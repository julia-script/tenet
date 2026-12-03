# Cancun behavior before the frontend migration

These fixtures were recorded from all 48 source projects at `cbff6f4819683cc09c234c4da162cd44449eee32`, compiled with the unmodified baseline emitter. Each gzip file contains one JSON object. The index hashes the uncompressed bytes and counts its deployments, calls and nested frames.

`tools/replay-anchors --suite tools/fixtures/anchors` starts every root frame from its own prestate and compares all nested inputs, replies, statuses, logs and account states using py-evm 0.12.1b1. It also compares the state visible at the start of each callee, after value transfer, and the state after a failed frame rolls back. Each account snapshot records persistent and transient storage, balance, nonce and code. Missing slots denote zero. Binary data and account states are addressed by SHA-256 within the same file.

To reproduce the corpus, provide the pinned baseline Tenet executable, Bend frontend, solc 0.8.30 and the Python dependencies used in CI. Run `tools/record-anchors --tenet /absolute/path/to/baseline-tenet --output /tmp/anchors` from this revision of the test tools. `--images DIR` accepts already-built baseline artifacts named after each example. Each project runs its existing independent Cancun examples and a probe of every ABI selector under ordinary, payable and read-only invocation. Solc-backed fixtures also include foreign nodes such as factory deployments and callers.

The corpus records gas supplied and distinguishes out-of-gas outcomes. Comparison excludes exact child gas forwarding because fixture transactions can reuse an already-warm access list. This directory holds the independent Python fixtures. The generated suite adds the bootstrap compiler's original model cases and direct kernel inputs. [Generated cases and replay](../../model_anchors/README.md)

## Source receipt coverage

The Linux source-entry gate authenticates both frozen indices, all 96 corpus files, and the 52 contract and imported project sources from revision `3fbac649`. Each checked equality runs the compiled source initializer or public entry with the recorded calldata, initial storage and funded balance. For external requests it compares the handoff state and request, then supplies the recorded child reply and resumed state. The final receipt includes return or revert bytes and committed logs.

| Cohort | Roots | Subject successes | Subject reverts | Subject static write protections | Foreign frames |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 6,493 | 5,144 | 616 | 176 | 1,067 |
| Generated | 2,445 | 1,297 | 1,014 | 162 | 587 |

Each of the 48 projects has a source-receipt check for each cohort. CI verifies a contiguous sequence of checked book batches for every subject frame and a rejected output change for every cohort. Cancun replay checks foreign frames and preserves the recorded EVM termination category. The source model represents static write protection as an empty failure. Three controls invert the expected success or failure for a successful call, a revert and a static write protection, and both kernels must reject each changed receipt. [Inventory and gate](../../check-frame-inventory.py) · [Source receipt comparison](../../check-uniform-anchors.py)
