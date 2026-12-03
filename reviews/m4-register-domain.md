# Checked fixed-slot refinement

The fixed-slot target accepts a single-constructor state record whose fields have independent types definitionally equal to `Word(256n)`. Each field maps in declaration order to a full persistent slot. The empty state must contain a zero in every field. The initializer must reject value and trailing bytes, return empty bytes on success, and preserve that state. The projector accepts the authenticated default initializer and checks the actual decoder, method and completion of an explicit empty initializer.

Method projection uses distinct symbolic calldata arguments, environment fields, original storage words, balance and continuation. User-defined accessors and binds reduce through their actual bodies. The projector interprets only the pinned `uniform.write` operation as a storage action. It applies the real updater to the current symbolic record and requires exactly one changed full word. At completion the state and balance must still equal the accumulated state and original balance. An action can return a word or empty bytes. The checker refuses an unchanged or multi-field write within a single updater, arbitrary storage keys, field widths requiring packing and source actions requiring calls or logs.

The emitter stores live intermediate words in private EVM memory, including an old field needed after a write. The independent symbolic validator checks successful final persistent and transient stores for arbitrary prestates. It also checks static-restriction failures separately. The current book projector determines consecutive persistent word layout. Projecting transient declarations requires checked storage-class information. The raw validator already distinguishes the two storage banks.

## Reproduce the Register comparison

Use the stateful uniform compiler from M2 to export `examples/register/register.tenet`, then supply the M4 CLI and the directory containing the baseline and generated M2 anchor corpora.

```sh
/path/to/m2/tenet prove --verdict examples/register/register.tenet -o /tmp/register.bendtt
python tools/check-register-refinement.py --tenet /path/to/m4/tenet --book /tmp/register.bendtt --anchors tools/fixtures/anchors
```

The checked Register export used in this run has SHA-256 `a77f851554c56dfb4fd17d7a1011aebe262ce6ba157cdb7abd8e506a768a674f`. The candidate's creation and runtime hashes are `77c9595ab6fc3840314e12e8c9ee24ca5edb69c6eb8470fcaca306e00be2cd9d` and `3ef31950b93ef825e46add94604b519c338f9212abeaae36067512cafe9254a4`. All 33 original independent and 41 original generated roots reproduce the frozen Cancun observations after substituting the candidate bytes. Four load mutations and three store mutations changed an independent observation. All seven failed symbolic refinement.

Additional books retain valid kernel typing while changing the static semantics, returning data from the constructor, introducing a nonzero empty field, or reading a different field in a getter. Both image commands reject the first three. The changed getter produces its own image, and validation rejects the original against that book. The new primitive pin set adds five declarations from the checked dependency closure. Regenerating it from both reviewed Math and Register exports rejects conflicting shared declarations.

The independent stateful domain review covered generator and verifier commits `73836af` and `a321b26` and their equivalent stacked changes `a70b029` and `31f0444`. The reviewer inspected symbolic separation of environment, arguments and state, write continuations, snapshots, rollback, and static failure. They reproduced the 74 frozen roots and seven observable mutations. The M2 frontend used here rejects transient source fields. A future source model that admits transient fields must preserve their storage class in its checked representation before using this projection.

CI exports Register using the dual-kernel frontend at `c0a7b1a90d6cff1ca5a390cd88458f71720751aa`, producing book SHA-256 `546fdbc78657d46444994a87a314029ac36ab61002eb8bf483936daa8fab2b54`. It loads the two frozen Cancun cohorts from `0f11f75e66925f7a9e004c5a83e64e4261c0cfdf`. A hand-assembled implementation uses different dispatch order, stack-held pre-write state, unaligned memory and independent initialization. Both images pass all 74 observations, and all seven observable storage mutations in each layout fail symbolic validation.
