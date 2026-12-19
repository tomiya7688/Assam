# Support Matrix and Tiers

Language: English (translation). The Japanese version ([対応マトリクスとtier](../../../jp/設計/移植性/対応マトリクスとtier.md)) is canonical; if the two differ, the Japanese version takes precedence.

| Item           | Content                                                                                                                  |
| -------------- | ------------------------------------------------------------------------------------------------------------------------ |
| Purpose        | Define the format for recording where the ASSAM implementation can be ported, split into Host, Target, and Native, and the grading (tier) of support |
| Status         | Design proposal (not approved). Does not include implementation or CI changes                                            |
| Last confirmed | 2026-12-18                                                                                                               |
| Related        | Issues #70, #14, #15, #64, #65, #66, #68, #69. [Additional runtimes](../additional-runtimes.md), [Target translation](../target-translation.md), [L4 verification hardening](../l4-verification-hardening.md), [Decision log](../decision-log.md) (DEC-14, DEC-16) |

## 1. Conclusion

- "Where it runs" is recorded along three axes: Host, Target, and Native.
- Support status is recorded in a table with OS as rows and CPU/runtime environment as columns. Not every combination is guaranteed.
- Each cell is given exactly one tier (grade). For each tier, the entry conditions, the demotion conditions, and the CI requirements are defined.
- Only facts that can be confirmed in the current repository are written in the initial table. Anything not confirmed is written as "unverified".

## 2. Terms

The three concepts are not mixed. Even if the same CPU name appears, it is a separate record if the axis differs.

| Axis   | Meaning                                                                 | Example (this repository)                                                    |
| ------ | ----------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| Host   | The environment where the ASSAM implementation (parser, VM, translator, etc.) runs | An OS that runs Python 3.10 or later. Works with the standard library only   |
| Target | The environment where code generated from ASSAM runs (#68)              | The mapping tables for x86-64, ARM64, RISC-V, and PowerPC64 (`examples/targets/`) |
| Native | Hardware or an implementation that executes ASSAM instructions directly (#69) | Not applicable (no implementation at present)                           |

```mermaid
flowchart LR
    S[ASSAM source] --> H[Host: implementation]
    H -->|run on VM| R[Result on Host]
    H -->|translate| T[Code for Target]
    T -->|run on Target| TR[Result on Target]
    S -.direct execution.-> N[Native: ASSAM native implementation]
```

The distinction rules are as follows.

1. Host support means that the implementation itself runs in that environment. It is not support for generated code.
2. Target support means that generated code runs as intended in that environment. The Host returns the same result anywhere.
3. Native support is managed in a separate Issue (#69). This table holds only a reference row.
4. "Could be executed on the host" and "could be cross-compiled (built)" are different results. They are distinguished by tier.

## 3. Target features

The Host is recorded by dividing the implementation into features, because support status may differ per feature.

| Feature ID | Feature                         | Current implementation                       |
| ---------- | ------------------------------- | -------------------------------------------- |
| `vm`       | Core VM (instruction execution) | `assam/core_vm.py`, `assam/vm.py`            |
| `parse`    | parser, assembler               | `assam/core_parser.py`, `assam/assembler.py` |
| `xlate`    | translator (Target translation) | `assam/translator/`                          |
| `dbg`      | debugger, terminal              | `assam/debugger.py`, `assam/terminal.py`     |
| `conf`     | conformance runner              | `assam/conformance_runner.py`                |

The implementations are listed in the table as separate column groups. They are the Python reference implementation, the Go primary runtime, and the future Java VM and Rust VM. The role of each implementation follows [Additional runtimes](../additional-runtimes.md) and DEC-14.

## 4. Format of the support matrix

### 4.1 Policy

- The canonical source is a single machine-readable file (proposal: `doc/data/portability-matrix.json`). The human-readable table is generated from it.
- Rows are OS (or an OS-equivalent execution environment); columns are CPU or execution environment (runtime).
- Only what is written in a cell is a claim of support. An empty cell means "no claim" and is read as neither unsupported nor supported.
- The full cross product is not guaranteed. The only cells placed in the table are those for which confirmation was actually planned or carried out.

### 4.2 Cell fields

| Field          | Content                                                                                                      |
| -------------- | ------------------------------------------------------------------------------------------------------------ |
| `axis`         | One of `host`, `target`, `native`                                                                            |
| `impl`         | Implementation (`python`, `go`, `java`, `rust`). Omitted for Target                                          |
| `os`           | Row. OS name and version range                                                                               |
| `cpu`          | Column. CPU or runtime name (e.g. `x86-64`, `aarch64`, `wasi`, `jvm`)                                        |
| `features`     | Target feature IDs (section 3). Multiple allowed. If the tier differs per feature, split the cell            |
| `tier`         | The tier from section 5                                                                                      |
| `toolchain`    | Versioned implementation, compiler, or emulator name                                                         |
| `evidence`     | Evidence: CI job name, SHA256 of the execution log, date of confirmation. Required items per tier are in section 5 |
| `verified_on`  | Date of last confirmation and the target commit                                                              |
| `limits`       | Known constraints (resource limits, multi-word arithmetic approach, presence of a terminal, etc.)            |
| `compat`       | `full` (fully compatible with Core v1) or `limited` (limited implementation; constraints must be written in `limits`) |

### 4.3 Versioning

- The table itself carries `matrix_version` (an integer). It is incremented when the format changes.
- Adding or removing rows and changing a tier are done by PR. The reason for a tier change is written in one line in the PR description.
- The semantics of Core v1 are not changed for porting. A limited implementation for a small CPU is stated explicitly as `compat: limited`.

## 5. Tiers

### 5.1 Overview

| Tier                | Meaning                                                              | What can be claimed                              |
| ------------------- | -------------------------------------------------------------------- | ------------------------------------------------ |
| Real-hardware verified | The shared conformance run passed on real hardware and OS         | It works. Regressions are detected only while records continue through CI or periodic re-runs (5.4) |
| Emulator verified   | The shared conformance run passed on an emulator                     | It works (differences from real hardware are unconfirmed) |
| build-only          | The build or cross-compilation succeeded. Execution was not confirmed | It builds. No claim about operation              |
| Experimental        | There is an ad hoc attempt. There is no continuous checking          | It might work. No guarantee                      |
| Candidate           | Subject of investigation. No implementation or attempt               | No claim                                         |

### 5.2 Entry conditions

| Tier                | Entry conditions                                                                                                                         |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Real-hardware verified | The shared conformance corpus for the target feature was run in full on real hardware, and all cases behaved as expected. The execution log and its SHA256 are kept as evidence |
| Emulator verified   | The same corpus was run in full on an emulator whose name and version are known, and all cases behaved as expected. The emulator version is kept as evidence |
| build-only          | An artifact could be generated with a version-pinned toolchain. The build log is kept as evidence                                        |
| Experimental        | There is one record stating the person who tried it, the date, the procedure, and the result. If any cases do not pass, they are listed  |
| Candidate           | The candidate list states the name and the investigation viewpoints (toolchain, license, feasibility)                                    |

### 5.3 Demotion conditions

| Tier                | Demotion conditions                                                                                                          | Demoted to                                   |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| Real-hardware verified | The re-confirmation deadline in the maintenance conditions (5.5) has passed, or the conformance for the target feature failed | Experimental (cause under investigation). If the real hardware is lost, Experimental |
| Emulator verified   | The re-confirmation deadline has passed, or the emulator can no longer be obtained or reproduced, or conformance failed      | Experimental (build-only is not a demotion target, because it is a tier that does not run conformance) |
| build-only          | The build failed and could not be fixed twice in a row, or the toolchain can no longer be obtained                           | Experimental                                 |
| Experimental        | The recorded procedure cannot be reproduced and there is no maintainer                                                       | Candidate                                    |
| Candidate           | Investigation showed it is infeasible. The reason is recorded                                                                | Removed (the reason is kept)                 |

Detection of demotion is automatic (by a periodic CI job or a deadline-check script). When a demotion is detected, the effective tier is lowered to the demotion target. A PR that demotes the tier in the table is also created, to record the change and for approval. That PR is not reflected in the table until a person approves and merges it. While the PR is unmerged, the table notes "demoted (PR pending)".

### 5.4 CI requirements

| Tier                | CI requirements                                                                                                                                    |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Real-hardware verified | A job that runs the shared conformance on real hardware, periodically or on every change. If real hardware cannot be placed in CI, the requirement is a record of manual runs plus a deadline-bound re-confirmation |
| Emulator verified   | CI runs the conformance on the emulator on every change. For CI that cannot run it, run it periodically                                            |
| build-only          | CI runs the build on every change                                                                                                                  |
| Experimental        | CI is not required. However, the table's format check must pass so that PRs do not break it                                                        |
| Candidate           | Not required                                                                                                                                       |

CI jobs are given names that can be traced from the table's `evidence`. A tier claim to which no CI corresponds is not accepted.

### 5.5 Maintenance conditions

| Tier                | Maintenance conditions                                                                                                           |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Real-hardware verified | The table states the owner and how the real hardware is obtained. The re-confirmation deadline is 180 days (provisional decision. Re-confirmation per release is not done; judged by the deadline only) |
| Emulator verified   | State the emulator version pin and the update policy. The re-confirmation deadline is 180 days (provisional decision)         |
| build-only          | Pin the toolchain version. A build failure is fixed or demoted by the next release. Kept only in CI and not distributed (5.6)    |
| Experimental        | No maintenance obligation. However, while listed in the table, the procedure is kept in a reproducible form                      |
| Candidate           | No maintenance obligation                                                                                                        |

The deadline is provisionally set at 180 days (U2 in section 8). It will be reviewed after the first cycle of operation.

### 5.6 Relationship to distribution

- Signing and attestation of distribution artifacts follow [Distribution and supply chain](../supply-chain.md).
- Signed distribution artifacts may be issued only for cells that are Real-hardware verified or Emulator verified. Artifacts at build-only or below are not signed as distribution artifacts. They remain only as CI artifacts (decided together with 5.5).

## 6. Initial matrix

Only facts that can be confirmed from the current contents of this repository are listed. The method of confirmation was reading files. The files were `.github/workflows/ci.yml`, `pyproject.toml`, `tests/test_target_emulated.py`, and `examples/targets/`. Nothing was executed (no environment was newly run in creating this document).

### 6.1 Host (Python reference implementation)

| OS / runtime           | CPU / version          | Features               | Tier                          | Basis                                                                                                                                  |
| ---------------------- | ---------------------- | ---------------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| Linux (ubuntu-latest)  | CPython 3.10 and 3.12  | vm, parse, xlate, conf | Unverified (evidence not provided) | `ci.yml` runs `python -m pytest` on `ubuntu-latest`, and the same job also runs `conformance run` (shared corpus) (lines 58 to 61). No tier is given until the execution log and SHA256 record are linked to the table. The CI CPU is a GitHub-provided runner, and the CPU name cannot be confirmed from the files |
| Windows                | Unconfirmed            | All features           | Unverified                    | No corresponding job in CI. It is written with the standard library only, but there is no evidence of execution                        |
| macOS                  | Unconfirmed            | All features           | Unverified                    | No corresponding job in CI                                                                                                             |
| Other OSes             | -                      | -                      | Candidate                     | Only in the candidate list of Issue #70                                                                                                |

Note 1 (decided): Cloud virtual runners are not included in "real hardware". Their verification is treated under the "Emulator verified" conditions (version and evidence) when a tier is given. Until the evidence is complete, this row is unverified. The Real-hardware tier is given only when the CPU name and the acquisition route of the real hardware can be written.

For `dbg` (debugger, terminal), the CI coverage has not been confirmed. This table treats it as unverified.

### 6.2 Host (Go primary runtime, Java VM, Rust VM)

| Implementation        | Tier       | Basis                                                                                                                                      |
| --------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| Go (Bitlang VM)       | Unverified | DEC-14 designates it as the primary runtime, but there is no implementation in this repository, so the support status cannot be confirmed. Coordination with the Bitlang side is needed |
| Java VM (#14)         | Candidate  | Start conditions are not met ([Additional runtimes](../additional-runtimes.md))                                                            |
| Rust VM (#15)         | Candidate  | Same as above                                                                                                                              |

### 6.3 Target

| Target             | Tier                                | Basis                                                                                                                                                                                                 |
| ------------------ | ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ARM64              | Experimental (corpus not fully run) | `tests/test_target_emulated.py` runs the expansion of the mapping table with Unicorn 2.1.4 and Keystone 0.9.2 (dev dependencies in `pyproject.toml`) and compares against CoreVM. The full shared conformance corpus is not used, so it does not meet the Emulator verified conditions (5.2). Once the full corpus is run and all the conditions in 5.2 (versions, evidence, records) are met, the tier is reviewed |
| RISC-V             | Experimental (corpus not fully run) | The same check runs it with Unicorn. Because there is no assembler, only the necessary instructions are encoded within the check. The full corpus is not used. Once the full corpus is run and all the conditions in 5.2 (versions, evidence, records) are met, the tier is reviewed |
| PowerPC64          | Experimental                        | Unicorn cannot execute 64-bit PowerPC. It is run on a small test-only emulator (only some instructions). It is not a complete emulator                                                                |
| x86-64             | Experimental | There is a mapping table in `examples/targets/`. `tests/test_target_x86_64_native.py` runs it against CoreVM in an environment with x86-64 and gcc/as (skipped if absent). `tools/check_target_tables.py` checks coverage but does not prove semantic equivalence |
| Other CPUs         | Candidate                           | Only in the candidate list of Issue #70                                                                                                                                                               |

The x86-64 mapping table has an execution check (`tests/test_target_x86_64_native.py`). It runs only in an environment with x86-64 and gcc/as, and is skipped otherwise. No CI execution record has been presented yet. So the tier is "Experimental", and it will be reviewed together with the record (U3).

The ARM64 and RISC-V above are Target verification, not Host.

### 6.4 Native

| Item                          | Tier      | Basis                                                      |
| ----------------------------- | --------- | ---------------------------------------------------------- |
| ASSAM native implementation   | Candidate | Issue #69. There is currently no implementation or attempt |

## 7. Relationship to other designs

- The shared conformance corpus and the runtime protocol follow [Registry and conformance](../registry-and-conformance.md). "Passing all cases" in a tier is measured against this corpus.
- In Host porting, OS-dependent features (files, terminal, time) are separated into adapters. Core semantics are not changed. The adapter design is handled in a separate design document (other documents under portability/).
- Integer width (32/64 bit), endianness, and alignment are handled in separate design documents. Memory constraints, `no_std` equivalents, and multi-word arithmetic on small CPUs are also handled there. Here, only the form of recording the results in the `compat` and `limits` fields is decided.

## 8. Open items

| ID  | Content                                                                                                         | When to decide                                      |
| --- | --------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| U1  | (Decided) A cloud virtual runner is not called "real hardware" and is treated as Emulator verified (note 1)      | Decided                                             |
| U2  | (Provisional decision) The re-confirmation deadline is 180 days. Reviewed after the first cycle of operation     | After one operation cycle                           |
| U3  | (Provisional decision) x86-64 is Experimental. Review after execution records in an environment with gcc/as are attached | When creating the WP |
| U4  | (Decided) The existing ARM64 and RISC-V checks do not use the full shared corpus, so they are Experimental (6.3) | Decided                                             |
| U5  | Whether to add Host CI for Windows and macOS. The cost when added (CI time, billing)                            | When creating the WP                                |
| U6  | How to investigate the support status of the Go primary runtime (Bitlang side), and the scope to list in this repository's table | After coordination with the Bitlang side |
| U7  | The location of the machine-readable format of the matrix (`doc/data/` is a proposal), and how to generate the human-readable table | When creating the implementation WP    |
| U8  | Whether to include `dbg` (debugger, terminal) in the tier scope. If included, the checks                        | When creating the WP                                |
| U9  | (Decided) The tier of a limited implementation (`compat: limited`) is fixed at Experimental (the tier is capped at experimental) | Decided |
| U10 | Whether the conditions for signed distribution (5.6) are consistent with the distribution design               | When cross-checking with the distribution design    |
| U11 | Priorities, and the WP split for each port                                                                      | After approval of this design (per the Issue acceptance conditions) |

## 9. Method of confirmation

The facts in this document were confirmed by reading the following files. They were not confirmed by execution.

- `.github/workflows/ci.yml` (OS and Python versions)
- `pyproject.toml` (dependencies, `requires-python`)
- `tests/test_target_emulated.py` (scope of Unicorn and Keystone use)
- `examples/targets/`, `tools/check_target_tables.py` (mapping tables)
- `doc/jp/設計/追加実行系.md`, `doc/jp/設計/決定ログ.md` (DEC-14, DEC-16)
