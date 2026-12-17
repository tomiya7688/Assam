# L4 verification hardening (#66)

Language: [日本語（正本）](../../jp/設計/L4検証の強化.md) | English

Last reviewed: 2026-12-15. Issue: #66 (additional verification for #4 and #13). Decisions: PRO-44 (random L4), PRO-45 (translation case).

> The Japanese document is canonical. This English page is a translation; if they differ, the Japanese wins.

## Summary

- **Purpose**: Keep the existing WP-C4 results (fixed common programs, all 29 instructions, 200 fixed random seeds) and add checks for the full register range, branches and indirect jumps, and memory boundaries and side effects at traps.
- **Status**: The added cases (`GAP_PROGRAMS`) and the check against an independent reference are being implemented. The PRO-45 translation case is implemented as fixed in §6 (PRO-54). QEMU is not available on this host, so it is not reached (§5).
- **Related**: [Target translation §4](target-translation.md) (verification tiers), [Registry and conformance](registry-and-conformance.md) (corpus and runner), [Implementation plan](implementation-plan.md) C4.

## 1. Current state and independence

| Aspect | Current state | Remaining gap |
| --- | --- | --- |
| Reference | Observations of the four ISAs are compared with `assam/core_vm.py` (CoreVM) | A mistake in CoreVM can be missed if a target repeats it |
| Independent reference | `tests/core_oracle.py` is a separate implementation. `test_core_oracle.py` checks agreement on 300 random programs | The L4 comparison path (fixed programs and 200 random programs) did not go through this check |
| Random | `tests/l4_random.py` (PRO-44) mixes in-range and out-of-range memory, forward branches and rare traps | Only r1–r7 and r9 are used, so r8 and r10–r26 are not reached |
| Branches | Forward branches, and fixed jal/jr programs | No nested calls, no jump to an unlabelled instruction index (`jr` takes an instruction index, so it never lands mid-instruction), no label at the end, no branch on r0 |
| Memory | In-range and out-of-range traps, and wrap-around | No last-byte boundary, no check that a trapping instruction does not write partially, no check that writes before a trap remain |

## 2. Added fixed programs (GAP_PROGRAMS)

`GAP_PROGRAMS` in `tests/l4_programs.py` groups the following. They run on the same path as the existing common programs in the four-ISA L4 (native x86-64, emulated ARM64 and RISC-V, PowerPC64 subset).

| Group | Purpose | Examples |
| --- | --- | --- |
| Full register range | Write and read r1–r26 with distinct values | `register_range_all` |
| Scratch collisions | Use high registers (r22–r26) as operands and destinations of division, multiplication and shifts | `scratch_high_registers`, `scratch_all_destinations` |
| Shift boundary | Shift amounts 63 and 64 | `shift_boundary_63_64` |
| Division boundary (high registers) | Minimum value divided by −1 in high registers | `division_min_by_minus_one_high` |
| Indirect jumps and branches | Jump to an unlabelled instruction index (`jump_into_middle`), nested jal/jr, label at the end, branch on r0 | `jump_into_middle`, `jump_chain`, `branch_to_end_label`, `branch_on_r0_not_taken` |
| Side effects at traps | Writes before a trap remain; the trapping instruction's writes do not | `store_then_divide_trap`, `store_then_out_of_range_load`, `store_straddles_end_64`, `store_straddles_end_32` |
| Memory boundary | Last valid byte, first out-of-range byte, wrap from a negative base | `last_byte_access`, `first_byte_past_end_load`, `address_wrap_negative_base` |
| State after trap and hcall | Register values remain observable after a trap | `trap_after_writes`, `unknown_helper_keeps_registers` |

### 2.1 Non-vacuity

`tests/test_l4_gap.py` checks that:

1. `GAP_PROGRAMS` includes a halt and reaches every trap kind (`div_by_zero`, `memory_out_of_range`, `invalid_jump_target`, `unknown_helper`, `explicit`).
2. Every program (`GAP_PROGRAMS` and the 200 random programs) agrees with the independent `core_oracle`. This finds mistakes in CoreVM, the L4 reference, by comparing it with the independent reference.

## 3. Recording failures and minimal reproduction

- A random failure is recorded with its seed in the subtest name (`random_<seed>`). To reproduce it minimally, call `random_program(seed)` in `tests/l4_random.py` to get the Core text.
- A fixed-program failure is recorded by its name (for example `store_straddles_end_64`) and its Core text, pasted into the PR description.
- Automatic minimisation (removing instructions while keeping the failure) is out of scope for this work; it is done by hand when a failure appears.

## 4. Mutation check

Use the existing method (change the ARM64 `mulhu` mapping to `smulh`) and confirm that the added programs fail. The mapping is changed temporarily and restored after the check. The result is recorded in a verification record.

## 5. QEMU and other independent execution environments

- Result: `qemu-riscv64`, `qemu-aarch64`, and `qemu-ppc64` are not present on this Windows host (`where` finds none).
- Decision: not installed in this work unit (a large OS-level tool that needs the user's confirmation). CI (ubuntu-latest) could install `qemu-user` with apt, but the workflow change is a separate work unit.
- PowerPC64: a QEMU user-mode run would be an independent execution. For now the check uses only `tests/ppc64_subset.py`, a small interpreter for tests. **Limit**: this subset is not a real CPU; a mistake in the subset that matches a mistake in the reference would not be caught. An independent PowerPC64 check (real hardware or QEMU) is not done.

## 6. PRO-45 translation case design (fixed, implemented)

Purpose: fix the expanded symbolic instruction sequence of a mapping (L3 golden) as one corpus entry, so that changes are noticed. It is a tier separate from execution (L4). Execution equivalence stays with the existing L4 (`tests/test_target_*.py`); a translation case compares only the expansion.

- Location: `examples/conformance/translation/<name>.json`. It is kept apart from `examples/conformance/cases/` (parse and execution); `conformance run` does not read it.
- Format (schema name `assam.conformance.translation.v1`, JSON Schema `assam/data/conformance-translation-v1.schema.json`): keys are `schema`, `id`, `category` (`translation`), `description` (optional), `target`, `source` (`{"text"}` only), `helpers` (optional list of registered helper numbers), and `expected`. Unknown keys and wrong types are rejected. Schema v1 (parse and execution) is unchanged.
- `target`: only `examples/targets/*.mapping.json`, resolved from the repository root. A path containing `..` is checked after resolution and rejected.
- `helpers`: empty when omitted. Numbers are passed to `MappingExpander` (PRO-53).
- `expected`: the observed expansion.
  - Success: `{"status": "expanded", "instructions": [{"opcode", "operands", "source_index"}]}`. An operand is a string, an integer (bool is not allowed), or `{"frame", "offset"}` (a frame slot). Any other type stops the run; it is never silently stringified.
  - Failure: `{"status": "error", "kind": ...}`, where kind is `unsupported` (with `source_index` and `opcode`), `translation_error`, or `invalid_program`. Exception messages and class names are not written.
- Runner: `assam conformance translate` (`--cases` defaults to the directory above, `--update`, `--format {text,json}`). Exit 0 when every case matches; exit 1 if any case fails. Zero cases is a failure (PRO-45).
- Comparison: exact JSON match, including order, arguments, and types.
- `--update`: rewrites `expected` only for failing cases, using the actual expansion. Passing case files are not written. Without `--update` nothing is written. A rewritten case gets status `updated` and the report carries an updated count (passed + failed + updated = total). If anything was rewritten the exit code is 1; a re-run without `--update` that matches every case and exits 0 confirms the update. Updating an expectation is an explicit step after the difference has been reviewed.
- Status: implemented ([decision PRO-54](decision-log.md)). The corpus is described in §7.

## 7. Open questions

- Corpus: 50 cases in `examples/conformance/translation/` (10 for each of the 5 shipped tables). Each table covers arithmetic, multiply and divide, branch, load and store, trap, halt, and hcall (helper not registered and registered). Representative Core programs come from the existing cases in `examples/conformance/cases/`, and each description names its source case. A test checks that the corpus covers all 29 Core instructions.
- Note: `custom-fpga-mini-v1` declares `hcall` as `unsupported`. So even without a registered helper, `hcall` becomes `unsupported`, not the `unknown_helper` trap (an exception to PRO-43; see PRO-53).
- The expected values are the current expander's output, not a proof of correctness. Manually checked against the mapping: x86-64 const and add, riscv64 branch, and aarch64 hcall-helper only. A full check of all cases has not been done.
- Whether to add QEMU user mode to CI (§5). Whether to build a shrinker for failing cases.
