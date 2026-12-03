# Ordered address-map reads

An independent implementation reviewer reproduced the eager projection's resource failure with a two-key lookup among 31 address parameters. Both kernels accepted the source. Its checked image exceeded the intermediate program's node limit before dead loads could be eliminated.

The reviewer examined the two-pass implementation at `0aadfec`. Both walks follow the same checked terms and derive the same ordered map versions. The second walk starts with fresh program-node identities and rejects a requested value without a matching materialized read. Each load is placed while its map version is still current. In particular, a saved value from before a callback can be reused. Reading a new unresolved map from the resumed state is outside this projection.

The reviewer independently checked and lowered the 3-, 30- and 31-parameter variants. The saved pre-call lookup passed symbolic validation and the resumed-state variant was refused. Solc 0.8.30 agreed on storage layout and all 45 Cancun receipts in the aliasing test, including nine static rollbacks. The wrong-key candidate and the differently defined nested lookup failed their respective checks. The 31-parameter result covers lowering only. The symbolic validator separately partitions address arguments under an instruction limit.
