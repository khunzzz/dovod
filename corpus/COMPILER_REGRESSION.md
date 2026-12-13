# Noir regression: uniqueness of an array-dependent return

[Noir #12581](https://github.com/noir-lang/noir/issues/12581) is a regression
for `scan`, not a test of the output of one execution. Both parameters are
public, so `--fixed public` holds every parameter equal in the two copies.

`bash corpus/check_compiler_regression.sh` compiles the package, sanitizes
the artifact and checks the return status against `compiler_regression_manifest.tsv`.
The source and version of the original observation are recorded in
`compiler_regression_provenance.tsv`.

## Why Picus Initially Missed #12581

The symbolic-array-index PoC compiled to this ACIR shape:

```text
BRILLIG CALL ... outputs: [w3]
INIT b0 = [w3, w0, w0, w0]
READ w4 = b0[w1]
ASSERT w4 = w0
ASSERT w2 = w3
```

Before this pass the adapter marked `MemoryInit` and `MemoryOp` as unsupported,
so the return target was `unsupported` instead of `unsafe`.

The adapter now translates ACIR memory reads and writes:

- `MemoryInit` creates symbolic memory-block state.
- `READ value = block[index]` becomes one-hot selector constraints:
  selector booleanity, exactly-one selector, `index = sum(i * selector_i)`, and
  `value = sum(cell_i * selector_i)`.
- `WRITE block[index] = value` updates the symbolic block state with fresh cell
  wires so later reads depend on the write.

With this support, the #12581 case scans `unsafe` with `--solver cvc5 --theory
nia`. The finite-field query is currently much slower on this memory/selectors
shape, so the compiler-regression manifest records the solver/theory per scan
case.

