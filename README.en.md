# ASSAM

Language: [日本語](README.md) | English

ASSAM (Assembly Abstract Machine) is the Python reference implementation of an intermediate representation and virtual execution platform.

The current implementation includes a text parser, JSON IR, basic VM, debugger, virtual terminal bus, a small C-input translator, and static analysis tools.

## Quick start

```python
from assam import VM, parse_program

program = parse_program("Move r0 2\nAdd r1 r0 3\nHalt")
print(VM(program).run()["r1"])
```

`VM.run(max_steps=N)` and `Debugger.continue_execution(max_steps=N)` limit instructions executed per call. Halting on instruction N succeeds. Reaching the limit while still running raises `VMError` in the VM or `RuntimeError` in the debugger. With `N=0`, a running program executes nothing and exceeds the limit, while an already halted one returns its state. Negative or non-integer values (including bool) raise `ValueError` before execution.

In the current VM, `Add`, `Subtract`, and `Multiply` accept a zero immediate or zero-valued register on the right. Division or modulo by zero raises `VMError`. The Full VM does not wrap integers (they are Python integers). Core v1 integers are 64-bit modulo 2^64, and signed operations read them as two's complement (DEC-02, DEC-03). Semantic widths above 64 bits are lowered by the backend, not by a single Core instruction (DEC-09).

CLI commands, run from the repository root:

```text
python -m assam.cli run program.assam
python -m assam.cli core run core-v1.assam
python -m assam.cli json program.assam -o program.json
python -m assam.cli json core-v1.assam --profile core -o core-v1.json
python -m assam.cli run program.json --json
python -m assam.cli from-c examples/sum.c -o examples/sum.core-v1.assam
python -m assam.cli core run examples/sum.core-v1.assam
python -m assam.cli analyze examples/sum.assam
```

`core` is the Core v1 validation profile. `json --profile core` strictly checks Core v1 syntax and writes JSON IR stamped with version `1`; run it with `assam core run` and analyze it with `analyze --profile core-v1`. The former Draft Core (PascalCase treated as Core) has been removed and asking for it prints a migration notice. The parser, VM, C translator, and analyzer share the [instruction registry](assam/data/instruction_registry.json) (schema v3). Mapping tables for x86-64, ARM64, RISC-V, and PowerPC64 are in `examples/targets/`, and `python tools/check_target_tables.py` checks their coverage (it does not prove semantic equivalence). Legacy JSON without a profile marker continues to mean Full.

JSON IR loading now rejects malformed label names and out-of-range or non-integer instruction indices with `ValueError` before execution. See the [instruction-set specification](doc/en/instruction-set.md).

In the Full profile, invalid terminal operations (unknown terminals, duplicate registration, or sending without a connection) raise `VMError` with the instruction index, source line when available, opcode, and reason. A rejected operation leaves terminal-bus state unchanged. Unexpected internal `KeyError` exceptions are not disguised as terminal operation errors.

`from-c` is not a full C compiler. It translates a small subset: integer locals and assignments, `+ - * / %`, parentheses, unary signs, and a final `return` inside `int main`. Branches, loops, function calls, pointers, and casts are unsupported. `from-c` writes Core v1 canonical text. The return value is placed in register `r1`, and the program ends with `halt` (this is the C translator's convention, not part of Core semantics; `r0` is always 0 in Core v1). `examples/sum.core-v1.assam` is the output for `examples/sum.c` and runs to `r1 = 42`.

## Verifying release artifacts

The release wheel, sdist, conformance corpus (`assam-conformance-X.Y.Z.tar.gz`), and `SHA256SUMS` carry keyless GitHub Artifact Attestations issued through GitHub Actions (OIDC). No private key is used. No standalone executables, installers, or container images are distributed (only the Python packages and the conformance corpus). Verify with the GitHub CLI (`X.Y.Z` is the version):

```text
gh attestation verify assam-X.Y.Z-py3-none-any.whl --repo tomiya7688/Assam
gh attestation verify assam-X.Y.Z.tar.gz --repo tomiya7688/Assam
gh attestation verify assam-conformance-X.Y.Z.tar.gz --repo tomiya7688/Assam
gh attestation verify SHA256SUMS --repo tomiya7688/Assam
sha256sum -c SHA256SUMS
```

Download the artifacts and `SHA256SUMS` from the same Release, verify each attestation first, then run `sha256sum -c`. Do not use any artifact for which a check fails. The design is in [Distribution and supply chain](doc/en/design/supply-chain.md).

## Documentation

- [Japanese documentation](doc/jp/README.md)
- [English documentation](doc/en/README.md)
- [Assam Core profile](doc/en/assam-core.md)
- [Instruction set](doc/en/instruction-set.md)
- [C input translation](doc/en/c-input-translation.md)
- [Developer static analysis](doc/en/developer-analysis-tools.md)
