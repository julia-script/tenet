# Cold native vault proof

Linux x86-64, AMD EPYC 9V74, Silk `0.1.0-dev.109+17bfab96ada9`, default dev executable. An external process launched Tenet with a fresh home, an empty tool search path, and no Bend environment. Each measurement started a new process and included reading and elaborating the source plus checking every declaration. The operating system could retain file pages.

| Command | Baseline elapsed / user CPU | Open-term reuse elapsed / user CPU |
| --- | --- | --- |
| `tenet prove --check-only examples/vault/PROOF.tenet` | 50.593 s / 49.952 s | 1.594 s / 1.514 s |
| `tenet build examples/vault/PROOF.tenet` | 55.164 s / 53.886 s | 5.399 s / 5.230 s |

Peak RSS for the proof process was 35,688 KiB before and 35,672 KiB after. Full build includes bytecode translation, model-case execution and comparisons. The performance gate times the proof that M2 retains.

A separate external sampling run used Linux ptrace and libunwind to stop the child, unwind at most 18 machine frames, and symbolize return addresses against its executable. Baseline sampled every 43 ms, the shorter optimized proof every 5 ms. Each count includes a function at most once per sample. The stored profile contains every Tenet function seen in five or more samples in either run. [Inclusive stack counts](vault-proof-linux.tsv)

On the baseline, 97.5% of 1,334 proof samples were in weak-head reduction, 61.2% in case-tree traversal, and 30.9% in substitution. Conversion repeatedly tried the same projections, applications and eliminations in open terms. The existing per-check reduction table admitted only closed terms. The type checker substitutes local let values before reduction. An open term’s remaining de Bruijn indices are inert until a later substitution produces a new term. Reusing the result for the identical term ID and evaluation mode avoids repeated work.

The table belongs to one immutable kernel arena. The checker keeps transparency and open/closed evaluation in separate tables, bypasses them in rigid mode and spends a reduction tick on hits. Lowerers that change definition opacity use a separate arena with reuse disabled. An independent reviewer traced the reduction, zeta substitution and mutation paths. Regression tests exercise the same open application across opacity modes and with two distinct substituted values.

The Linux and macOS jobs run three independent checks with fresh homes, scratch directories and empty tool paths. The **median wall-clock budget is 5.0 s**, including process launch. Each run must produce the successful native verdict. A run exceeding 15 s fails immediately. On a locally contended runner the three cold times were 3.714, 4.045 and 2.139 s.

Run the gate with `python3 tools/check-cold-vault.py --tenet /absolute/path/to/tenet`. For external sampling with Linux perf, use `perf record --call-graph dwarf -- /absolute/path/to/tenet prove --check-only examples/vault/PROOF.tenet` in the same clean environment, then inspect `perf report`.
