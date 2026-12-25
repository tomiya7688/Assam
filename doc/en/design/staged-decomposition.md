# Staged Decomposition (Core basis and derived instructions)

Language: [日本語](../../jp/設計/段階的分解.md) | English

> Status: **Proposal (not approved)**. Last reviewed: 2026-12-01. Related: [Core semantics](core-semantics.md), [Target expressiveness](target-expressiveness.md), [Decision log](decision-log.md) PRO-27, PRO-28. The Japanese page is canonical.

## 0. Summary

Core has only a **basis (L0)** as instructions. The basis is the smallest set of primitive operations, each bounded in cost on every target. Useful operations that the basis cannot express cheaply (comparisons, conditional branches, `mov` and so on) are not Core instructions. They are **derived (L1)** operations, decomposed stage by stage into basis sequences. Derivations are expanded before the table; the table sees only L0.

PRO-27 (remove what three Core instructions can express) is one part of this idea. This proposal re-defines the removed instructions as derived operations.

## 1. Criteria

- **L0**: each instruction has a bounded target cost on every target (each ALU operation is one instruction; a conditional branch is at most two instructions on flag-based ISAs), and it cannot be built from other basis instructions.
- **L1**: a finite basis sequence equal to the Core meaning. Each derivation is checked against the spec in tests.

## 2. Basis proposal

| Group | Instructions | Reason |
| --- | --- | --- |
| Constant and move | `const` `mov` | one instruction on every target |
| Arithmetic | `add` `sub` `mul` `mulhu` `mulhs` | one instruction on every target (PRO-16) |
| Logic | `and` `or` `xor` `not` | one instruction on every target |
| Shifts | `shl` `shr` `sar` | count uses the low six bits (PRO-03, DEC-04). PowerPC64 needs a second instruction for the mask |
| Division | `divu` `remu` `divs` `rems` | primitive with the zero-divisor and MIN/-1 meaning (PRO-03); the trap sequence is chosen by the target |
| Memory | `ld*` `st*` | primitive with the bounds check (PRO-25) |
| Control | `brz` `brnz` `jump` `jal` `jr` | branch on zero is the smallest conditional branch; `jal` and `jr` belong to the ABI |
| Halt and calls | `halt` `trap` `hcall` | ABI convention |

L0 has 33 instructions, including `mov`. `slt`, `sltu`, `beq`, `bne`, and `seq` move to L1.
(Note: "34 instructions" is the count at planning time, kept as a historical record. The current Core v1 has 29 instructions (`assam/data/instruction_registry.json`), and that file is the current contract.)

## 3. Derived operations (L1)

| Derived | Definition in L0 | Check |
| --- | --- | --- |
| `beq a, b, L` | `sub t, a, b` then `brz t, L` | VM equality with spec |
| `bne a, b, L` | `sub t, a, b` then `brnz t, L` | same |
| `sltu d, a, b` | `d = ((~a & b) \| (~(a^b) & (a-b))) >> 63` | VM equality with spec |
| `slt d, a, b` | invert the top bit of both sides, then `sltu` | VM equality |
| `blt`, `bge`, `bltu`, `bgeu` | `slt` or `sltu` then `brnz` or `brz` | same |
| `seq d, a, b` | zero test of `x = a^b` | VM equality |

Derived operations never appear as Core v1 instructions. A text that uses them is expanded to basis sequences when read (before the table).

## 4. Relation to the tables

- Tables cover **L0 only**. Derived operations have no table entries, because they are expanded first.
- Derivations do not depend on the target. Target-specific parts come from the L0 tables.
- On flag-based ISAs (x86, ARM64, s390x), `brz` is a compare and a branch, two instructions. The table declares this ([Target expressiveness §4.7](target-expressiveness.md)).

## 5. Checks

- Each derivation is checked against its Python spec on the Core VM (extending `tests/test_derived.py`).
- Each basis instruction is checked to have a bounded target cost in the tables.

## 5.1 Verified derivations (VM, basis only)

The table below checks, on the Core VM against the Python spec, the sequences written only with basis instructions. It is not a `/tmp` check script; it will move into `tests/` later.

| Derived | Basis sequence | Result |
| --- | --- | --- |
| `sub` | `const -1`, `mul`, `add` | match |
| `or` | `xor`, `and`, `add` (`a\|b = (a^b)+(a&b)`) | match |
| `not` | `const -1`, `xor` | match |
| `mov` | `const 0`, `add` | match |
| `sar` | `shr`, sign fill (`mul`), `or` equivalent | match |
| `seq` | `xor`, `mul -1`, `or` equivalent, `shr 63`, `xor 1` | match |
| `sltu` | `and`, `xor`, `sub`, `or` equivalent, `shr 63` | match |
| `slt` | invert the top bit of both sides, then `sltu` | match |
| `remu` / `rems` | `divu`/`divs`, `mul`, `sub` | match |
| `xor` | `add`, `and`, `const -2`, `mul`, `add` (`a^b = (a+b)-2(a&b)`) | match |

This shows that `xor` can also be taken out of the basis. `mulhs` (`mulhu` with a sign correction) and `divs` (`divu` with sign and MIN/-1 corrections) probably can be derived from the basis too (not verified yet).

## 6. Decisions (approved)

- Q15: `mov` is derived (`add rd, rs, r0`). Removed from Core.
- Q16: Division (`divu`, `divs`) stays in the basis. `remu` and `rems` are derived.
- Q17: Derived names are accepted in assembler text and expanded to the basis sequence. Core text rejects them.
- Q18: The basis level is the practical minimum (PRO-29): `xor`, `mulhs`, and `divs` can be derived but stay in the basis.

## 7. Open questions (none)

- Q15 to Q18 are settled in section 6. No open questions remain.
