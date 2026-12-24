# Feature candidates (100)

## 0. Summary

This document lists 100 candidate developer features for Assam and their status. The statuses are:
- Done: already on `main` (see the implementation records for PR numbers).
- Next: no decision is needed; can be built on the existing specification.
- Needs decision: the user must decide something; the content to decide is in parentheses.
- Done on main: an existing tool on `main` overlaps; consider merging.

Items that need a decision are not implemented until decided. Next items are built from those with the fewest dependencies, not in number order.

## 1. Core text tools

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 1 | `check` | Syntax check with counts | Done |
| 2 | `fmt` | Canonical form output | Done |
| 3 | `run` | Run on CoreVM, print observation | Done |
| 4 | `trace` | Executed pc and opcode per step | Done |
| 5 | `stats` | Counts per mnemonic and basis usage | Done |
| 6 | `lint` | Unused label and unreachable warnings | Done |
| 7 | `symbols` | List labels | Done |
| 8 | `basis` | Basis table of 29 instructions | Done |
| 9 | `explain` | Explain a code | Done |
| 10 | `diff` | Diff of canonical forms | Done |

## 2. Core text options

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 11 | `fmt --check` | Check canonical form | Done |
| 12 | `check --json-diagnostics` | All diagnostics as JSON | Done |
| 13 | `run --trace-file` | Write trace to a file | Done |
| 14 | `stats --by-category` | Counts by category | Done |
| 15 | `lint --format` | Lint output format | Done |
| 16 | `symbols --unused` | Unused labels only | Done |
| 17 | `basis --format markdown` | Basis table as Markdown | Done |
| 18 | `explain --all` | Every code | Done |
| 19 | `diff --ignore-labels` | Ignore label names | Done |
| 20 | `Basis table document check` | CI check that docs match code | Done |

## 3. Conformance tools

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 21 | `list` | List cases | Done |
| 22 | `show` | Show one case | Done |
| 23 | `stats` | Counts | Done |
| 24 | `new` | Create a case with expectation | Done |
| 25 | `diff` | Expected vs actual | Done |
| 26 | `export` | Markdown table | Done |
| 27 | `duplicates` | Same-source cases | Done |
| 28 | `coverage` | Basis usage by cases | Done |
| 29 | `validate` | Validate all cases | Done |
| 30 | `run --filter / --only-failed` | Filter and failures only | Done |

## 4. Core VM observation

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 31 | `run --dump-registers` | Print registers after the run | Done |
| 32 | `run --dump-memory START LEN` | Print a memory range in hex | Done |
| 33 | `run --memory-segment FILE` | Load a binary into memory | Done |
| 34 | `step N` | Execute N instructions and show state | Done |
| 35 | `breakpoint PC` | Stop at a pc | Done (core until, core_tools.run_until_pc) |
| 36 | `watch REG` | Record register changes | Done (core watch, core_tools.watch) |
| 37 | `Compare observations of two programs` | Diff two program observations | Done (core compare, core_tools.compare_observations) |
| 38 | `Observation schema check` | Validate observation shape | Done |
| 39 | `run --compact` | Single-line JSON | Done |
| 40 | `Trap kind summary` | Count trap kinds in cases | Done (conformance stats by_trap, conformance_tools.stats) |

## 5. Translation tables

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 41 | `targets list` | Summary of shipped tables | Done (target-list) |
| 42 | `targets show TABLE MNEMONIC` | Show the sequence for one instruction | Done (target-show --mnemonic) |
| 43 | `targets expand TABLE MNEMONIC` | Expand one instruction | Done (target-expand) |
| 44 | `targets coverage-md` | Coverage table as Markdown | Done |
| 45 | `targets diff A B` | Diff of two tables | Done (target-diff, target_tools.diff_mappings) |
| 46 | `Unsupported report` | Unsupported instructions per table | Done |
| 47 | `Print schema` | Schema version and fields | Done |
| 48 | `Table style check` | Detect notation drift | Done |
| 49 | `Per-ISA count summary` | Supported counts per ISA | Done |
| 50 | `Table change impact list` | List changed instructions | Done (impact list with `target-diff --format markdown`) |

## 6. Documents

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 51 | `PRO number check` | Sequence and duplicates | Done |
| 52 | `Heading number check` | Heading numbering | Done |
| 53 | `Broken relative link check` | Find broken links (may merge with check_links) | Done on main |
| 54 | `Stale reference check` | Find references to removed files | Done |
| 55 | `Generate document index` | Generate the index | Done |
| 56 | `Glossary term check` | Term spelling drift | Done (glossary list tools/glossary_terms.json; decision by the lead; built into CI) |
| 57 | `Update date sync` | Sync dates with content | Done (report only; update date compared with last commit date) |
| 58 | `Roadmap status view` | List WP status | Done |
| 59 | `Workflow template check` | Check PR body headings | Done |
| 60 | `Document size report` | Lines per document | Done (tools/doc_size_report.py) |

## 7. Repository and CI

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 61 | `Commit trailer check` | Detect wrong trailer lines such as Co-Authored-By: none | Done |
| 62 | `Branch name check` | Check branch naming rules | Done |
| 63 | `PR body heading check` | Template headings present | Done (tools/check_pr_body.py) |
| 64 | `Secret pattern scan` | Detect key-like strings | Done |
| 65 | `Changed-file format check` | Run ruff on changed files as CI does | Done |
| 66 | `CI duration report` | Time per job | Done (tools/ci_timing_report.py) |
| 67 | `Work-unit size history` | Keep work_unit_size results | Done (tools/work_unit_history.py) |
| 68 | `Release tag check` | Tag matches version | Needs decision (versioning policy) |
| 69 | `Dependency pin check` | Dev dependencies are pinned | Done (tools/check_pinned_deps.py) |
| 70 | `Stale branch report` | List merged branches | Done (tools/stale_branch_report.py) |

## 8. Assembler and IR

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 71 | `assemble (text to IR)` | Derived names allowed, IR out | Done (assam core to-ir) |
| 72 | `disassemble (IR to Core text)` | Canonical text from IR | Done |
| 73 | `List derived names` | Derived names and expansion | Done (core derived) |
| 74 | `Expand one derived name` | Expand one name to basis | Done (assam core expand) |
| 75 | `Derived operand kinds table` | Operand kinds per derived name | Done (core derived --format json, assam/derived.py derived_operand_kinds) |
| 76 | `IR validate command` | Check an IR JSON file | Done (assam core ir-check) |
| 77 | `IR diff` | Diff two IR files | Done (assam core ir-diff) |
| 78 | `Remove unused labels` | Prune unused labels in IR | Done (assam core unused-labels) |
| 79 | `IR stats` | Counts for IR | Done (assam core ir-stats) |
| 80 | `hcall id registry` | Table of registered helpers | Needs decision (calling convention) |

## 9. Differential checks and fuzzing

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 81 | `Random program generator` | Seeded generation | Done (core random --seed) |
| 82 | `Cases from random programs` | Turn random programs into cases | Done (core random --as-case) |
| 83 | `Python VM vs CoreVM comparison` | Compare observations | Done (tests/test_core_oracle.py) |
| 84 | `Failing case minimizer` | Minimize a failing program | Done (core shrink) |
| 85 | `Seed reproducibility report` | Same seed, same result | Done (assam core seed-repro) |
| 86 | `Step budget tuning` | Tune step limit | Needs decision (default value) |
| 87 | `Trap coverage report` | Counts per trap kind | Done (conformance stats by_trap, conformance_tools.stats) |
| 88 | `Branch coverage report` | Both paths taken | Done (assam core branch-coverage) |
| 89 | `Fuzz CI smoke job` | Short fuzzing in CI | Needs decision (CI time) |
| 90 | `Per-instruction differential matrix` | Instruction by VM agreement matrix | Done (assam target-matrix) |

## 10. Quality metrics

| No. | Feature | Purpose | Status |
| --- | --- | --- | --- |
| 91 | `Program complexity metric` | Branches and instruction count | Done (assam core complexity) |
| 92 | `Label distance report` | Jump distances | Done (assam core label-distance) |
| 93 | `Instruction density report` | Per-instruction footprint | Done (assam core density) |
| 94 | `Default step limit check` | Is the default enough | Needs decision (default value) |
| 95 | `Conformance timing report` | Time per case | Done |
| 96 | `Memory footprint estimate` | Fits default memory | Done (assam core memory) |
| 97 | `CLI help consistency check` | Every command has help | Done |
| 98 | `Error message catalogue check` | Every code has an explanation | Done |
| 99 | `JSON schema drift check` | Output matches schema | Done |
| 100 | `Release notes draft` | Draft from PR titles | Needs decision (format) |

Note: 99 is done for 3 pairs. The default `json` output and the `--profile core` output are compared with program-ir-v2, and the `conformance show` output with conformance-case-v1, by top-level keys. No drift was found. Pairs without a clear correspondence (schema-show, core derived, target-diff, target-show, conformance translate, program-ir-v1) are out of scope; the reasons are in the header of tools/check_schema_drift.py.
