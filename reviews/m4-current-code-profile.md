# Standalone Pair and code observations

The complete guarded Pair exported by the source-only compiler uses 228 declarations from the backend's existing primitive profiles and the two new operations, including every dependency reached from their signatures and bodies. Of these, 219 match earlier authenticated definitions. The gate reads a separate historical full Pair export to check the other definitions. The earlier profiles continue to describe their original artifacts.

Both kernels check the following properties in an open book.

- The old and new restoring division loops produce equal quotient and remainder pairs for every step count, divisor width, divisor and seed. The induction passes the predecessor as an erased index to their common step.
- The two presentations of the 4,096-byte limit agree in an arbitrary context. The decoded method, entry and typed query resume the same continuation on arbitrary input, environment, state and balance.
- The code observation carries the exact target and continues with the bit returned by the current world. The continuation receives the original state and balance. The Run extension preserves each historical constructor and adds one payload consisting of an address and a Boolean continuation.
- The Solidity v1 void decoder returns Unit for arbitrary raw bytes. The caller applies its existing bounded-reply check first.

The negative controls change the restoring-division seed, discard the observed bit or return an absent void result. Each kernel rejects the corresponding open equality. This PR supplies a profile and review evidence; the backend still needs its opcode and validator rules for current-world code reads.
