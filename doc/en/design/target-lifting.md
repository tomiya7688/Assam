# Target Lifting (target instructions to Core)

Language: [日本語](../../jp/設計/ターゲット逆変換.md) | English

> Status: **Implemented (round-trip checked with the RISC-V and PowerPC64 tables)**. Implementation: `assam/translator/lifter.py`; tests: `tests/test_target_lifter.py`. Last reviewed: 2026-11-30. Related: [Target translation](target-translation.md), [Target expressiveness](target-expressiveness.md) (schema v3), [Decision log](decision-log.md) PRO-24. The Japanese page is canonical.

## 0. Summary

Derive the reverse direction (target to Core) **from the forward mapping table (Core to target)**, without writing a second table by hand. Lift a target instruction sequence back to Core only when it equals, exactly, the expansion of a Core instruction. Stop with a stated reason otherwise. Correctness is checked by round trip: lift the expansion back to Core, expand again, and compare with the original target sequence.

## 1. Problem

- The forward table maps Core to target only. Analyzing target code in Core needs the reverse.
- A hand-written reverse table can disagree with the forward table.
- Lifting arbitrary machine code is not generally sound (control-flow recovery, flags, delay slots, traps).

## 2. Goals and non-goals

| | Content |
| --- | --- |
| G1 | No second table: the reverse comes from the forward table |
| G2 | A lifted Core instruction expands to **exactly** the target window (soundness relative to the table) |
| G3 | Instructions that cannot be lifted are reported with position and reason; none are dropped silently |
| G4 | Round trip (Core to target to Core) gives back the original program |
| Non-goals | Lifting arbitrary machine code, flag or condition-code reconstruction, proving target instruction semantics (that is L4) |

## 3. Method

1. **Input:** a list of target instructions (opcode and resolved operands) and the positions where Core labels start.
2. **Candidates:** for each Core instruction M and each variant V, let n be the length of V's sequence. Match n target instructions at position p against V's items, binding Core operands (registers, immediates, labels) from target names and values.
3. **Verification:** build the Core instruction M(operands) from the bindings, expand it with the forward table, and accept it only when the expansion equals the window exactly (local-label prefixes are normalized first, since they depend on the instruction index).
4. **Longest match:** if several candidates match at a position, take the longest window.
5. **Result:** a Core program. Labels come from the label positions. A label inside a window cannot be lifted and is an error.
6. **Failure:** a position where no candidate matches raises `UnliftableTargetInstruction` (position, opcode, reason).

## 4. Soundness

- The forward translation is not necessarily injective (for example, RISC-V `brz r, L` and `beq r, r0, L` expand to the same sequence). The lifter returns one of them. Round trips are checked by equal **expansions**, not equal instructions.

- The only acceptance condition is exact equality with the forward expansion. So the meaning of a lifted instruction follows from the meaning of the forward table.
- A wrong table gives wrong lifts. The lifter does not check the table; the loader and the verification tiers do.
- Hardware meaning of target instructions is verified only at L4.

## 5. Checks

- Round trip: for a Core program P, expanding and lifting gives P (instructions and labels).
- Each in-scope Core instruction round-trips on its own.
- Failures: instructions not in the table, a label inside a window, and sequences that do not equal any expansion fail with a stated reason.

## 6. Open questions

- Q13: decoding encoded machine code into target instructions. It pairs with the encoder boundary and is outside this design.
- Q14: how far the lifted operands use the typed IR (Register, Immediate, Symbol). The first version follows the existing IR types.
