# Core v1 Stabilization Acceptance Audit

Language: [日本語](../../jp/設計/Core-v1安定化.md) | English

## Summary

- Purpose: collect the conditions for declaring Core v1 stable, its compatibility contract, and its unverified items in one place, and check the completion criteria of Issues #1, #2, #3, #4, #8, #10, and #13 against evidence.
- Status: an audit record. It does not declare stability. The stable declaration and the version number are decided after administrator approval.
- Last verified: 2026-12-15 (against the code and tests at `main` commit `84ae71d`; the PR HEAD is identical within the compared scope `assam` and `tests`, since `git diff 84ae71d HEAD -- assam tests` is empty. Paths outside that scope are unverified).
- Related: [Core semantics](core-semantics.md), [Core grammar and profile contract](core-grammar-and-profile.md), [Implementation plan](implementation-plan.md), [Decision log](decision-log.md), [Assam Core Profile](../../jp/assam-core.md) (Japanese), Issue #67.

## 1. Scope and method

- Scope: the behavior of Full and Core v1, the CLI for `assam core run`, `assam json --profile core`, `analyze --profile core-v1`, and `from-c`, the return register of the C translator, the integer-width text, and the text on the old Draft.
- Method: read the actual code (`assam/`) and the existing tests, and compare them with the documents (README in both languages, the C translation spec in both languages, and the Core profile in both languages). Ran reproduction commands and checked the results.
- Verification result: `python -m pytest -q` gives 571 passed and 3 skipped (exit code 0). This audit makes no code change.

## 2. Current Core v1 contract (confirmed items)

| Item | Current contract | Basis |
| --- | --- | --- |
| Registers | `r0` to `r31`, 64 bits each. Reading `r0` always gives 0, and writes are discarded | DEC-02, `assam/core_vm.py`, `test_r0_reads_zero_and_discards_writes` |
| Integers | modulo 2^64. Signed operations read values as two's complement | DEC-03, `test_wrapping_add_and_mul` |
| Semantic widths above 64 bits | Not handled by one Core instruction. The backend lowers them | DEC-09 (see [Core semantics](core-semantics.md) for the Bitlang requirement) |
| Shift count | The low 6 bits are used | `test_bitwise_and_shifts_use_low_six_bits` |
| Traps | A fixed list such as `div_by_zero` (PRO-06). The trapping instruction itself does not change its destination (`test_div_by_zero_trap_has_no_side_effects`). Effects of instructions completed before the trap remain (confirmed by running: after `const r1, 7`, an invalid `jr` trap leaves `r1 = 7`). A semantic statement about the state after a trap is unverified against the Core semantics (PRO-06) and is kept as part of #3 in section 3 |
| String operands | Rejected in Core v1 (`core.profile.disallowed`) | Confirmed by running (2026-12-15) |
| Separators | Operands must be separated by commas. Whitespace-only separation is rejected with `core.syntax.separator` | Confirmed by running (2026-12-15) |
| Version marker | `json --profile core` writes JSON IR with version marker `1`. IR with the Draft marker is rejected with a migration notice | `test_draft_marked_ir_and_core_request_are_rejected` |
| C translator | Output is Core v1. The return value is placed in `r1` and the program ends with `halt`. This convention belongs to the C translator, not to Core semantics | `assam/c_frontend.py`, `examples/sum.core-v1.assam` (runs to `r1 = 42`) |

The Full profile (the default) keeps the register names `r0` to `r31`, and its integers are Python integers with no width limit (they do not wrap). Full integer width is a separate question from Core v1 stabilization.

## 3. Acceptance conditions for Core v1 stability

The conditions for treating Core v1 as stable (including the architecture translation acceptance conditions in [Assam Core Profile](../../jp/assam-core.md)), with their status as of 2026-12-15.

| Condition | Status | Basis and gaps |
| --- | --- | --- |
| x64 mapping JSON and passing translation fixtures | Met | `examples/targets/x86-64-sysv-v1.mapping.json`, `tests/test_target_x86_64.py` |
| ARM64 mapping JSON and passing translation fixtures | Met | `examples/targets/aarch64-a64-v1.mapping.json`, `tests/test_target_aarch64.py` |
| RISC-V mapping JSON and passing translation fixtures | Met | `examples/targets/riscv64-rv64im-v1.mapping.json`, `tests/test_target_riscv64.py` |
| Ordinary Core opcodes covered on all three architectures, or explicitly classified | Met | `tools/check_target_tables.py` (CI). `hcall` is classified as `abi_primitive` |
| CI/schema validation rejects an ordinary opcode with no coverage | Met | `.github/workflows/ci.yml`, `check_target_tables.py` |
| Equivalence between the reference VM and translated code for representative programs | Partly | x86-64 runs on real hardware. ARM64 and RISC-V run under Unicorn and Keystone (`tests/test_target_x86_64_native.py`, `tests/test_target_emulated.py`). No real-hardware run for ARM64 or RISC-V |
| Agreement with the Go VM and conformance on the Bitlang side | Unverified | The Go VM is outside this repository. Only agreement with this repository's conformance corpus is checked |

## 4. Checking the completion criteria of the Issues

Labels: completion candidate = the matching code and tests exist, and the remaining items are stated (closing is a human decision). Not met = part of the completion criteria is not satisfied.

| Issue | Judgment | Evidence | Gaps and remaining items |
| --- | --- | --- | --- |
| #1 Grammar and profile/version contract | Completion candidate | Lowercase, comma-separated operands, labels, register range, version marker (`test_core_parser.py`, `test_core_names.py`, `test_core_v1_pipeline.py`; `core.syntax.separator` and `core.profile.disallowed` confirmed by running) | Agreement with the Go side's canonical output is unverified |
| #2 Separate machine-readable schema for opcodes and operands | Completion candidate (Python side) | `assam/data/instruction_registry.json` (registry v3) and `test_registry_v3.py`. The parser, VM, C translator, and analyzer read the same table | Whether the Go VM reads it is unverified (outside this repository) |
| #3 Execution semantics of the Core ISA | Not met (partly) | `test_core_vm.py` covers arithmetic, branches, memory, jal/jr, and traps (`test_jal_and_jr_call_return`, `test_little_endian_store_and_extension`, and others) | The reason for "not met" confirmed so far is that the helper ABI table for `hcall` is undefined (v1 has no registered helper). Completeness of this reason is unverified. The arbitrary width is decided by the DEC-09 lowering policy, so it is not a Core-side gap here; the concrete lowering sequence is in section 8 |
| #4 Translate to three architectures with JSON mapping tables | Completion candidate | Three tables, plus a PowerPC64 table and a custom FPGA example; loader, expander, and coverage (`assam/translator/`); `check_target_tables.py` in CI; differential L4 checks (`tests/l4_random.py`, PRO-44) | The "target encoder boundary" checkbox in the Issue body was not checked individually in this audit (unverified) |
| #8 Branch not taken stops with unknown instruction (bug) | Completion candidate | Confirmed by running: `JumpEqual end 1 2` gives `r0 = 42`. `Je`, `JumpNotEqual`, and `Jne` give the same result. `test_conditional_branch.py`, `test_core_vm.py::test_untaken_branch_has_no_side_effect` | Adding the case to the Go VM and shared conformance is outside this repository and unverified |
| #10 Quoted strings preserved (bug) | Completion candidate (Python side) | Confirmed by running: `a;b`, `123`, and `r1` are kept as strings. `tests/test_operand_kinds.py` covers `;` and `#` inside quotes, numeric-looking and register-looking strings, and round trips | String operands are a Full feature and rejected in Core. Go-side regression tests are unverified |
| #13 CI gate | Completion candidate | `.github/workflows/ci.yml` (Python 3.10 and 3.12, pytest, compileall and import, ruff format on changed files, conformance, package smoke, bilingual document check, Core document check, repo_checks, target table check) | No linter or type checker is adopted (the optional items in the Issue). The CI result for this PR is confirmed when the PR runs |

## 5. The old Draft text

Separate the old Draft Core (the version that treated PascalCase as Core) into two kinds of text.

- Historical record (not changed): the Phase 1 record in [Roadmap](../../jp/開発予定.md), PRO-17 and PRO-46 in the [Decision log](decision-log.md) (the removal decision and its scope), and the Draft removal scope in the [Implementation plan](implementation-plan.md).
- Current contract: `json --profile core` accepts Core v1 input. `run --profile core`, `analyze --profile core`, `--core-version draft`, and IR with the Draft marker are rejected with a migration notice (`DRAFT_REMOVED_MESSAGE` in `assam/profile.py`). A Draft source must be rewritten in Core v1 syntax. There is no automatic conversion.

## 6. Compatibility contract (rules for changing Core v1)

These rules apply before stability is declared.

- A change to Core v1 instruction names, operand kinds, the trap list, or the meaning of `r0` needs a new PRO entry in the decision log, and the design documents are updated in the same PR.
- The `r1` convention of the C translator is not Core semantics. Treat it as a change to the translator alone, and record it separately from Core v1 specification changes.
- Full behavior (PascalCase, case-insensitive spellings, whitespace separation, integer width handling) is kept for compatibility. A change to Full does not change the Core v1 contract.
- The version number (the next version after `1`, and the release number) is not decided. It is decided after administrator approval.
- If a stability request is made with items still "not met", "partly", or "unverified", the administrator is the party who accepts them. The accepted items, reasons, the accepting party, the date, and the scope are added to section 7 of this document.

## 7. Preconditions for a stable declaration

- When all of the following hold, stability can be requested from the administrator: the items marked "not met", "partly", or "unverified" in sections 3 and 4 are resolved, or the remaining items are accepted with a recorded reason.
- This audit does not declare stability. The Issues are closed only after human confirmation.

## 8. Unverified items

- Whether the Bitlang Go VM reads Core v1 canonical text and JSON IR and agrees with this repository's conformance corpus (outside this repository).
- Real-hardware execution of ARM64 and RISC-V translations (currently emulation only, under Unicorn and Keystone).
- The helper ABI table for `hcall` (expected to be defined on the Bitlang Low side).
- Individual checking of the "target encoder boundary" in Issue #4.
- Whether to adopt a linter or type checker.
- The concrete lowering sequence Bitlang Low uses for semantic widths above 64 bits (only the DEC-09 policy is decided).
