# Implementation Plan

Language: [日本語](../../jp/設計/実装計画.md) | English

This splits the canonical design documents ([Overall design](overview.md) and others) into 1 work unit = 1 branch = 1 PR = 1 feature. An assignee (human or AI) can start implementing by reading **only their own WP row and the linked sections**.

## 1. Common Rules

**Before starting (Definition of Ready)**

1. `git fetch`/`pull --rebase` done per the [workflow](../workflow.md).
2. The "Prerequisite" of the target WP is already in `main`. If not, do not start.
3. The open items in the "Blocked by" column ([Decision log](decision-log.md)) are settled. If undecided, decide first.
4. Read the "Design reference" and confirm the acceptance criteria can be turned into implementation and tests. If the design is insufficient or contradictory, **do not start implementing; fix it first in a design PR**.

**Completion (Definition of Done)**

1. Each acceptance criterion has a corresponding test (write the test name or `tests` path in the PR).
2. Update the relevant documents (specs, registry description, roadmap, both Japanese and English) in the same PR.
3. CI passes, self-review is done, and unverified items are stated as "unverified".
4. Design deficiencies found during work are reflected in the decision log/design documents (do not fix only the code and call it done).

**PR size**: 1 PR = 1 WP (split large WPs into a/b). Do not mix in unrelated formatting or renames.

**Assignment guideline** (follow the Issue's agent-routing note): WPs involving design decisions on grammar, semantics, ISA, or mapping tables go to the senior assignee (who leads design decisions and verification). Routine implementation with settled specs (adding tests, documentation, simple porting) may be delegated to lightweight assignees. Completion is judged by the senior assignee.

## 2. List of Work Units

| WP  | Title                                                                                  | Issue   | Prerequisite      | Blocked by            | Priority |
| --- | -------------------------------------------------------------------------------------- | ------- | ----------------- | --------------------- | -------- |
| A1  | Confirm completion of Python certificate handling                                      | #28     | —                 | —                     | P0       |
| A2  | Expand CI gates (document formatting on changed files only; schema validation partial) | #13     | —                 | —                     | P0       |
| A3  | Release signing / attestation                                                          | #29     | A1                | —                     | P0       |
| B1  | Typed operands and Full string preservation                                            | #10     | A2 (smoke only)   | —                     | High     |
| B3  | registry schema v3                                                                     | #2      | B1                | —                     | High     |
| B2  | Core v1 canonical parser/emitter                                                       | #1      | B1, B3            | —                     | High     |
| B5  | conformance corpus and runner                                                          | #8, #13 | B3                | —                     | High     |
| B4  | Core v1 reference VM                                                                   | #3      | B2, B3, B5        | —                     | High     |
| B6  | C frontend, analyzer, Draft removal                                                    | #1, #3  | B4                | Q4                    | Medium   |
| C1  | Mapping table schema v2, loader, expander                                              | #4      | B3                | —                     | Medium   |
| C2  | x64/ARM64/RISC-V v1 tables (L1-L3)                                                     | #4      | C1, B4            | —                     | Medium   |
| C3  | v1 coverage CI gate                                                                    | #4, #2  | C2                | —                     | Medium   |
| C4  | Translation execution equivalence (L4)                                                 | #4      | C2, B5            | Execution environment | Medium   |
| C5  | Custom/FPGA target example and docs                                                    | #4      | C1                | —                     | Low      |
| H1  | Registry and reference-VM helper set                                                   | #64     | B4, B5            | —                     | Medium   |
| H2  | Corpus for test helpers                                                                | #64     | H1                | —                     | Medium   |
| H3  | hcall mapping for three ISAs and harness                                               | #64     | H1, C2, C4        | —                     | Medium   |
| H4  | Translator registered-set input and PowerPC64 rejection                                | #64     | H3                | —                     | Medium   |
| D1  | Wasm translation                                                                       | #5      | C3, B5            | —                     | Later    |
| D2  | JVM bytecode translation                                                               | #6      | C3, B5            | —                     | Later    |
| D3  | Java VM                                                                                | #14     | B5, C3            | —                     | Later    |
| D4  | Rust VM                                                                                | #15     | B5, C3            | —                     | Later    |
| X1  | Issue cleanup (close #8, status updates)                                               | #7-#12  | B5 (basis for #8) | —                     | Low      |

Dependency diagram:

```text
A1 ─ A3
A2 ─ B1 ─ B3 ─ B2 ─┐
            └ B5 ──┼─ B4 ─ B6
                   │
         B3 ─ C1 ─ C2 ─ C3 ─ (D1, D2, D3, D4)
                     └ C4 (B5 also required)
                     C1 ─ C5
```

## 3. Each Work Unit

### A1 Confirm completion of Python certificate handling (#28)

- Design: [Distribution and supply chain §3](supply-chain.md)
- Current: CI bootstraps pip 26.2.2 with a pinned hash, and the CA bundle check is introduced. In progress on a separate branch.
- Done: record in the PR that the completion criteria of #28 are met (list of Python/venv, CA bundle, and versions checked). Confirm `uv`/`sigstore` are unused.
- Record (2026-12-04, local check): Python 3.13.18, pip 24.0 (system build). `tools/check_pip_ca_bundle.py` exits 0. `emSign ECC Root CA - G3` and `AAA Certificate Services` are absent from the bundle; other chains were reported as not checked. `uv` and `sigstore` are unused in the repository (`git grep` returns no matches). No PR was opened; this document is the record.
- Tests: extend `tests/test_pip_ca_bundle.py` (existing).

### A2 Expand CI gates (#13)

- Design: [Registry and conformance §4](registry-and-conformance.md)
- Deliverables: in `.github/workflows/ci.yml`, compileall and import checks, wheel build + install smoke in a separate venv, CLI smoke, malformed corpus (`tests/test_malformed_inputs.py`), deterministic replay test.
- Acceptance: confirm CI fails on intentionally broken input and a broken package, and record it in the PR. Raw `TypeError`/`KeyError` must not leak to users.
- Check (2026-12-04, local): passing a broken table (JSON without the required keys) to `tools/check_target_tables.py` exits 1 and prints `FAIL`. `tools/package_smoke.py` passes the build, the install into a separate venv, and the CLI smoke (it needs the `build` package installed). The malformed corpus (`tests/test_malformed_inputs.py`) and the deterministic replay test pass under `pytest`.
- Acceptance recheck (2027-01-02, local): reconfirmed that `tools/check_target_tables.py` exits 1 with `FAIL` for a table missing required fields. The malformed corpus passed all 47 cases, and `compileall` passed. A normal `tools/package_smoke.py` run built the wheel/sdist, installed the wheel into a separate venv, ran `assam --help`, and executed `examples/sum.assam` successfully. In an isolated copy, removing `assam/data/instruction_registry.json` made the same command exit 1 at the installed-package required-data check, confirming rejection of a broken distribution. PR CI has the target-table check, malformed corpus, and package-smoke steps.
- Notes: keep the existing Ruff formatting, pip check, and mapping table check. Document formatting (prettier) checks only the Markdown/YAML files changed from `origin/main` to `HEAD`. Existing unchanged documents (66 unformatted files) are not checked; they are fixed when touched.

### A3 Release signing / attestation (#29)

- Design: [Distribution and supply chain §2](supply-chain.md)
- Deliverables: `.github/workflows/release.yml`, `SHA256SUMS` generation, attestation, verification step, README verification steps.
- Acceptance: attestation and verification succeed in a dry run (no tag, draft release via `workflow_dispatch`). The actual release is an administrator (human) task of pushing a tag.

### B1 Typed operands and Full string preservation (#10)

- Design: [Core grammar and profile contract §2](core-grammar-and-profile.md)
- Deliverables: `Operand` type in `assam/ir.py`, quote/comment detection fix in `assam/parser.py`, `program-ir-v2.schema.json`, v1 IR load normalization, `vm.py` branching on `kind`.
- Acceptance: the acceptance criteria of #10 (4 items). All existing Full tests pass. Ambiguous v1 IR is rejected. The Full register range is widened to `r0`-`r31` (for Core -> Full syntactic compatibility).
- Tests: `tests/test_operand_kinds.py` (empty string, number-like, register-like, `;`/`#`, escapes, round trip).
- Note: minimally fix the C frontend and analyzer to handle typed operands (behavior unchanged).
- Status: implemented (PR #38). The four items of #10 are checked by `tests/test_operand_kinds.py`. One difference remains open: v1 IR normalization decides the kind from the value alone, without consulting the label table or the instruction's operand role, and does not reject ambiguous input (this differs from [Core grammar and profile contract §2.1](core-grammar-and-profile.md)).

### B3 registry schema v3 (#2)

- Design: [Registry and conformance §2](registry-and-conformance.md), [Core semantics §2](core-semantics.md)
- Prerequisite decision: Q1 is decided ([PRO-16](decision-log.md); `mulhu`/`mulhs` are included).
- Deliverables: `assam/data/instruction_registry.json` (v3), `instruction-registry-v3.schema.json`, updated loading in `assam/instruction_set.py`, consistency checks, regression tests against v2 (acceptance/rejection of Full instructions unchanged).
- Acceptance: schema validation, consistency checks, Full regression, all v1 instructions (about 45) defined. `handler` leaves the registry and becomes a Python-side table.
- Status: implemented (the frozen v2 was removed by WP-B6; see [registry and conformance §2.1](registry-and-conformance.md)).

### B2 Core v1 canonical parser/emitter (#1)

- Design: [Core grammar and profile contract §3-§5](core-grammar-and-profile.md)
- Deliverables: `assam/core_parser.py` (Core-specific, one class per file), `assam/core_emitter.py`, diagnostic classes, IR stamp `core/1`.
- Acceptance: negative cases per diagnostic code, golden round trip, Core -> Full upward-compatibility tests, `assam json --profile core` handles v1.
- Tests: `tests/test_core_parser.py`, `tests/test_core_emitter.py`, `tests/test_core_in_full.py`.
- Status: implemented (`assam/core_parser.py`, `core_emitter.py`, `core_diagnostic.py`; tests consolidated in `tests/test_core_parser.py`; `assam json --profile core-v1` handles v1; the Draft `--profile core` was removed by WP-B6; Core v1 execution awaits B4; diagnostic `core.syntax.label_dangling` added).

### B5 conformance corpus and runner (#8, #13)

- Design: [Registry and conformance §3](registry-and-conformance.md)
- Status: implemented. Cases are under `examples/conformance/cases/` (parse, Core execution, and Full execution). The format is `assam/data/conformance-case-v1.schema.json`. The legacy `conditional-branches.json` was migrated and removed. Runner: `assam conformance run [--impl CMD]`; each implementation provides `<impl> conformance-case <case.json>` (`assam conformance-case` for the reference). CI runs `conformance validate` and `conformance run`. `translation` cases are not implemented (PRO-45).
- Deliverables: new format under `examples/conformance/`, migration of existing `conditional-branches.json`, `assam conformance run`, the `conformance-case` protocol, initial corpus (build parse/Full execution first).
- Acceptance: the runner compares expected and actual, and exits non-zero on mismatch. Corpus format schema. Core v1 execution cases are added in parallel with B4 (B4 follows this via TDD).

### B4 Core v1 reference VM (#3)

- Design: [Core semantics](core-semantics.md)
- Prerequisite decision: Q1 is decided (PRO-16).
- Status: implemented (`assam/core_vm.py` and related modules; the Full VM is unchanged). The Core execution cases (`core1-*`) number 136 and cover all 29 instructions (161 cases in the whole corpus) ([Core semantics §7](core-semantics.md)).
- Deliverables: `assam/core_vm.py` (a class separate from the Full VM), observation JSON generation, trap kinds. The Full VM is not changed.
- Acceptance: [Core semantics §7](core-semantics.md). All instructions, all traps, boundary values, and no side effects on trap are verified by the corpus.
- Tests: via the corpus (`tests/test_conformance.py` runs all cases) plus unit tests.

### B6 C frontend, analyzer, Draft removal (#1, #3)

- Prerequisite decision: Q4 (PRO-17; the user approved the recommendation on 2026-11-08).
- Status (implemented, 2026-12-14): the C frontend emits Core v1, and `examples/sum.c` returns 42 on v1 (`examples/sum.core-v1.assam`). The analyzer supports v1. The Draft was removed as scoped below (PRO-46).
- Draft removal scope (PRO-46):
  - CLI: `json --profile core` handles v1. `--core-version` accepts only `1`. `run --profile core`, `analyze --profile core`, and Draft-stamped IR are rejected with a migration notice (use `core run` and `analyze --profile core-v1`; Draft PascalCase source does not run there as is, so the notice also says it must be rewritten in v1 syntax). `check-target-coverage`, `check-target-mappings`, `check-target-matrix`, and `scaffold-target-coverage` are removed (successors: `tools/check_target_tables.py` and `target-show`).
  - Registry: `draft.<name>` entries are also Full's base instructions. They are not deleted; they move to `full.<name>`, `availability` becomes Full only, and `target_mapping_id` is dropped. What Full accepts (names, aliases, operands, effects, handlers) does not change.
  - Files to delete: `assam/target_coverage.py`, `instruction_registry_v2.json`, the `instruction-registry-v2`, `target-mapping-v1`, `target-mapping-coverage-v1`, and `assam-core-profile-draft` schemas, and their tests.
  - Docs, updated in the same PR: `doc/*/assam-core.md`, the instruction-set spec, registry and conformance, the overview, the READMEs, the task context map, the roadmap, and the `assam-target-mappings` skill.
  - Acceptance: rejected options and Draft-stamped IR exit with code 2 and a migration notice. Removed commands are refused by argument parsing. A test fixed before the removal shows that Full accepts the same input before and after.
- Deliverables: v1 canonical output from `c_frontend.py` (the return value of `main` is placed in `r1` and then `halt`; `r0` cannot be used because it is the constant 0 in v1. This convention belongs to the C frontend specification, not the Core semantics. Variables -> `const`/`mov`), v1 support in `analyzer.py`, removal of Draft Core (`draft`), v1-ification of `doc/*/assam-core.md` and `instruction-set.md`, roadmap update.
- Acceptance: `examples/sum.c` is converted to v1 and returns 42 on the Python v1 VM. IR stamped Draft is rejected with a diagnostic and a migration notice.

### C1 Mapping table schema v2, loader, expander (#4)

- Design: [Target translation §1-§3](target-translation.md)
- Status (AArch64 A64 (LE, schema v3) also implemented: `examples/targets/aarch64-a64-v1.mapping.json`. 29 in scope; 0 unsupported (jal and jr are implemented in the form of PRO-39 and PRO-41; the stub table uses 4-byte `b`). halt and trap are handled by the entry convention in PRO-37. After PRO-28 coverage is against 29 Core instructions. slt/sltu use `cmp` plus `cset` with the condition operand (PRO-26). Registers: Core r1-r25 (r26 not mapped), zero register xzr, scratch x16 and x17, memory_limit x28. Division checks the zero divisor with cbnz; sdiv MIN/-1 = MIN is confirmed at L4. L4 runs under Unicorn.)
- Status (implemented through schema v5 (`index_jump`, PRO-39): the loader, expander, lifter, and schema are done. Lowering `index_jump` for each ISA (the stub table) was implemented later in the form of PRO-39 and PRO-41; implemented through schema v4 before this step; the JSON Schema document `assam/data/target-mapping-v4.schema.json` is written, covering the shape and key names of v2 to v4; the version gates and meanings are checked by the loader; the shipped tables are checked by `tests/test_target_mapping_schema.py`): `assam/translator/` has the loader (v2 and v3) (`mapping_loader.py`), the limited predicate set (`predicates.py`), the symbolic expander (`expander.py`), resource allocation (`resources.py`), and explicit unsupported reporting (`unsupported_error.py`). Checked with a fictional fixture table (`tests/test_target_expander.py`). Not done: `assam/data/target-mapping-v2.schema.json` (only the standard library is available, so validation is in the loader code and the JSON Schema document is not written), v2 support in `assam/target_coverage.py` (done with the real tables in C2/C3), and the encoder boundary (C2 onward).
- Deliverables: `assam/data/target-mapping-v4.schema.json` (written), `assam/translator/` (loader, expander, allocator, encoder-boundary interface). The legacy draft-format checker `assam/target_coverage.py` is replaced for v1 tables by `tools/check_target_tables.py`, the coverage gate of C3.
- Acceptance: unit tests of symbolic expansion, restricted set of `when` predicates, explicit diagnostics for unsupported instructions.

### C2 Three-target v1 tables (#4)

- Status (RISC-V RV64IM, PowerPC64 ELFv2 (BE, schema v3), and AArch64 A64 (LE, schema v3) implemented; schema v4 (the `frame` resource and `core_slot`, PRO-30) implemented; the x86-64 frame-mode table is implemented (`examples/targets/x86-64-sysv-v1.mapping.json`; L1-L3 in `tests/test_target_x86_64.py`; L4 in `tests/test_target_x86_64_native.py` runs part of it natively on an x86-64 host: arithmetic, division, shifts, branches, r0, and the divide-by-zero trap; memory reads and writes go through `memory_base` (PRO-32) and are checked, including out-of-range and wrap traps; hcall and jal/jr/halt/trap are out of scope; the ARM64, RISC-V, and PowerPC64 tables are in frame mode and declare `memory_base` (PRO-33); only the x86-64 table is run natively; ARM64 and RISC-V (RV64) are run under the open-source emulator Unicorn in `tests/test_target_emulated.py` (ARM64 assembled with Keystone; RISC-V encoded by a minimal encoder in the test; both optional and skipped when absent); PowerPC64 cannot run under Unicorn (even nop raises), so it is checked by a small test-only emulator that interprets the subset of instructions the table emits (`tests/ppc64_subset.py`); every program matches CoreVM in the PowerPc check in `tests/test_target_emulated.py`; this check found that guest memory above one byte was read and written big-endian, fixed by PRO-34 with byte-reversed instructions); r0 uses fixed slots (PRO-31)): `examples/targets/powerpc64-elfv2-v1.mapping.json` (29 in scope, 0 unsupported; Core r1-r26 mapped, no zero register). L1, L2, and L3 in `tests/test_target_powerpc64.py`. Division uses trap sequences and `cr0` compares. Loads and stores are expressed with PRO-25 (the ABI-reserved register `memory_limit`); both RISC-V and PowerPC64 expand them, and the lifter round-trips them. PowerPC64 guest memory uses the byte-reversed instructions of PRO-34. L4 runs through the emulator checks above (x86-64 natively; ARM64, RISC-V, and PowerPC64 under emulation). The entry-stub argument moves (PRO-35) are generated from the table resources by `assam/translator/entry.py`, and every harness uses them (`tests/test_target_entry.py`). The trap helper convention is PRO-36: the trap id is left in the return register (rax, x0, a0, r3), and every harness reads it there; the helper move comes from `entry.py` too.
- Status (RISC-V RV64IM: `examples/targets/riscv64-rv64im-v1.mapping.json` (schema v5, frame mode, PRO-30 to PRO-32, PRO-39, PRO-41)). L1: the loader accepts it. L2: all 29 Core instructions (after PRO-28) are declared as sequences; 0 are unsupported (`assam/translator/coverage.py`). jal and jr use the stub table (`auipc` and `addi` for the base, 4-byte `j`). halt and trap are handled by PRO-37. L3: the expansion of a representative program is checked against a golden (`tests/test_target_riscv64.py`). L4: runs under Unicorn (`tests/test_target_emulated.py`, including the shared jal and jr programs).
- Note: the file name follows the design's `-v1.mapping.json` pattern, but its content is v2 format. No separate coverage manifest; unsupported entries are declared in the table itself.

- Deliverables: `examples/targets/{x86-64,arm64,riscv64}-*-v1.{mapping,coverage}.json` and representative fixtures (golden). Replacement of the Draft tables.
- Acceptance: L1-L3. Target-specific difficulties ([Target translation §5](target-translation.md)) declared in the tables. State that semantic equivalence is unverified (L4 is C4).

### C3 v1 coverage CI gate (#4, #2)

- Deliverables: three-target coverage in CI, rejection of uncovered ordinary opcodes, `abi_primitive` classification.
- Acceptance: confirm and record that CI fails when one ordinary opcode is added without table entries.
- Status: implemented. `tools/check_target_tables.py` checks the coverage of the shipped tables. On the three required targets (x86-64, aarch64, riscv64) an ordinary instruction marked `unsupported` fails the check. `abi_primitive` (`hcall`) only needs to be declared. A run without arguments fails if any of the three required tables is absent. Other tables (PowerPC64, custom targets) pass when every instruction is declared.
- Acceptance record (2026-12-14): `tests/test_check_target_tables.py` confirms that adding one fictional ordinary opcode to the instruction set makes the gate exit 1. CI runs this test as part of `pytest`.

### C4 Translation execution equivalence (#4)

- Prerequisite: an execution environment (qemu etc.). If unavailable, record it as not reached with the reason, and state the skip explicitly.
- Status: jal and jr are implemented on all four tables (PRO-39 and PRO-41). x86-64 runs natively (gcc and as); ARM64 and RISC-V run under Unicorn and Keystone (RISC-V uses its own encoder); PowerPC64 runs under a test-only BE subset (`tests/ppc64_subset.py`, extended with mtctr and bcctr). Stub tables are 5 bytes on x86-64 and 4 bytes on ARM64, RISC-V, and PowerPC64. PowerPC64 uses absolute stub addresses in the test, because the emulator maps code at a fixed address; a real adapter must use relative addresses. Pinned in the dev extras and run through `pytest` in CI; no skips. halt and trap are handled on all four ISAs by PRO-37. hcall is checked at L4 for v1 as the `unknown_helper` trap (PRO-43) on all four ISAs. The call convention for registered helpers is decided when the first helper is registered.
- Status (L4 differential check): on top of the fixed shared programs, 200 fixed-seed random programs (`tests/l4_random.py`, PRO-44) are compared against CoreVM on all four ISAs. All 29 instructions are covered; a mutation check (changing ARM64 `umulh` to `smulh`) confirmed that the check fails.
- Deliverables: a job/script that executes translation results on the target and compares with the observation JSON.
- Acceptance: observations of representative programs match the reference VM (to the extent the environment is available).

### C5 Custom/FPGA targets (#4)

- Deliverables: a minimal custom target table example, a "how to write" guide in `doc`, tests for diagnostic examples of unsupported instructions.
- Status: the minimal custom target table `examples/targets/custom-fpga-mini-v1.mapping.json` (4 instructions expanded; 25 declared unsupported with reasons), the guide [Writing a target mapping table](../target-mapping-guide.md), and `tests/test_custom_target_example.py` (coverage, expansion, unmapped and unsupported diagnostics) are written.

### D1-D4 Future

- Design: [Target translation §7-§8](target-translation.md), [Additional runtimes](additional-runtimes.md).
- At the start, confirm the Definition of Ready in the first PR, and precede with detailed design PRs (scheme, location, language version).
- Status (D1): the proposed scheme is written in [Target translation §7.1](target-translation.md) (not approved; covers structuring, trap, division, jal/jr, hcall, determinism, and the open items). D1 is not implemented until approval.

### H1-H4 Runtime helper contract implementation (#64)

- Design: [runtime helper contract](runtime-helper-contract.md) (work units in §11)
- H1: machine-readable registry and the `helpers` input. It includes reference implementations of H-1 (`assam.test.add_carry`) and H-2 (`assam.test.copy_checked`). An empty set keeps today's behaviour.
- H2: the corpus cases of contract §7.1 and the schema addition for `environment.helpers` (Q18).
- H3: the x86-64, ARM64 and RISC-V mapping of contract §8, the test-harness helper implementations, and additions to L4. PowerPC64 is out of scope.
- H4: Q16 (pass the registered set to the translator; a target without an adapter rejects with `unsupported`). Update the wording of PRO-43.
- Acceptance: H1 and H2 pass all `tests` and corpus cases. H3 matches the reference VM under L4 on x86-64, ARM64 and RISC-V. It covers unregistered identifiers, invalid arguments (status 1-3) and zero-payload.
- Open: Q15 (numbers for Bitlang semantic helpers) and Q17 (trap mapping) are separate Issues.

### X1 Issue cleanup

- #8: In the current main, fallthrough for conditional branches is already fixed, and `tests/test_conditional_branch.py` and shared cases exist. Close with justification once migrated to the new-format corpus in B5 (closing requires human confirmation).
- #7, #9, #11, #12: Already closed. Regression prevention is covered by A2's malformed corpus and B5.

## 4. Operating Rules to Prevent Rework

1. When unsure, read the [decision log](decision-log.md) -> design documents -> Issue, in that order. Judgments not in the decision log are left in the PR as a "decision memo", and the decision log is updated if needed.
2. If design and implementation conflict, submit a PR fixing the design (reviewed by a human) before fixing the implementation.
3. Do not change several of registry, IR, VM, and mapping tables in one PR. Proceed in the order contract (registry/schema) -> parser -> VM -> translation, landing each prerequisite in `main` before moving on.
4. Changes to compatibility contracts (trap kind, diagnostic code, registry `id`, observation JSON, IR schema) go design PR -> implementation PR.
5. Completion reports must state the check tier (L1-L4, structure/semantics) and unverified items.
