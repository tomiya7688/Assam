# Developer Static Analysis Tool

Language: [日本語](../jp/開発者評価ツール.md) | English

`ProgramAnalyzer` validates and analyzes program structure without executing it. It accepts JSON IR or ASSAM text and reports instruction totals, per-opcode counts, register read/write counts, counts of instructions that read or write guest data memory, labels, basic blocks, control-flow edges, and unreachable instructions. Register effects come from operand positions declared in the registry's `read_operands` / `write_operands`; data-memory effects come from `data_memory_effects`. VM-internal stack operations and terminal-bus effects are not counted as guest data-memory accesses.

## CLI

Run these commands from the repository root:

```text
python -m assam.cli analyze program.assam
python -m assam.cli analyze program.json --ir-json --format json
python -m assam.cli analyze core-program.assam --profile core
```

Basic-block ranges include both endpoint instruction indices. Edges refer to block IDs. Conditional branches and `Call` record both the branch target and the next instruction as successors. `Return` and `Halt` have no static successor.

Because the analyzer does not track Call/Return runtime behavior or terminal side effects, its results are structural guidance, not execution guarantees.

## Core v1 developer commands (`assam core`)

Developer commands for Core v1 text. They check, format, run, or describe the input and never rewrite files (`fmt` prints to standard output). Syntax errors are reported as diagnostics with exit code 2, not as tracebacks.

| Command | Purpose |
| --- | --- |
| `assam core check FILE` | Check syntax; print instruction and label counts as JSON |
| `assam core fmt FILE [--spelling short\|full] [--input-spelling short\|full]` | Print the canonical form; also converts to or from full names |
| `assam core run FILE [--memory-bytes N] [--max-steps N]` | Run on the Core VM; print the observation as JSON |
| `assam core trace FILE [--max-steps N]` | Print each executed pc and opcode as JSON; a trap is recorded with its pc |
| `assam core stats FILE` | Instruction counts per mnemonic, and which of the 29 basis instructions are used or unused |
| `assam core lint FILE [--strict]` | Warn about unused labels and unreachable code; `--strict` exits 1 if any warning |
| `assam core symbols FILE` | List labels with their instruction index and the line of the instruction they point to |
| `assam core basis` | List the 29 basis instructions and the kind and range of each operand |
| `assam core explain CODE` | Explain a diagnostic (`core.syntax.*`) or a lint warning (`lint.*`) |
| `assam core diff BEFORE AFTER` | Unified diff of the canonical forms of two texts; exit 0 if equal |
| `assam core assemble FILE` | Expand derived names (`sub`, `or`, `not`, ...) into basis-only canonical Core v1 text |
| `assam core random --seed N [--length L] [--as-case ID]` | Print a seeded random Core v1 program; `--as-case` writes a conformance case (JSON) with the observed expectation |
| `assam core shrink FILE --status S \| --trap K` | Keep the fewest instruction lines that preserve the observation (status or trap kind) |
| `assam core watch FILE REG [--max-steps N]` | Record each instruction that changes one register, in execution order (JSON) |
| `assam core until FILE PC [--max-steps N]` | Run until the instruction index PC is first reached (JSON) |
| `assam core compare BEFORE AFTER [--max-steps N]` | Compare the observations of two texts; exit 0 if the same |
| `assam core derived [--format text\|json]` | List the derived names and their operand kinds |

Lint warnings are not syntax diagnostics, so they use their own `lint.*` namespace. No syntax diagnostic code is added (PRO-19).

## Conformance case developer commands (`assam conformance`)

| Command | Purpose |
| --- | --- |
| `list [--category C] [--profile P]` | List cases |
| `show ID` | Print one case (by id or file name) |
| `stats` | Counts by category, profile, and expected result |
| `new ID FILE [--category parse\|execution] [--write]` | Create a case from Core v1 text. The expectation is filled from the current implementation's observation; `--write` saves it |
| `diff ID` | Expected versus actual difference ("no difference" if equal) |
| `export` | Case list as a Markdown table |
| `duplicates` | Groups of cases with the same source (whitespace ignored) |
| `coverage` | Basis instructions used and unused by execution cases |
| `validate` | Check that every case loads and ids are unique; zero cases is also a problem |
| `run [--impl CMD] [--filter TEXT] [--only-failed]` | Run cases, optionally filtered by id and showing only failures; zero cases fails |

An expectation created by `new` is the observation of the implementation at that time. Check that it is the intended behavior after creating it.

`assam conformance-case CASE.json` runs one case with the reference implementation and prints the observation JSON, in the same form other implementations follow.

## Target mapping developer commands

| Command | Purpose |
| --- | --- |
| `assam target-show MAPPING [--format text\|json]` | Show the target settings, implemented basis instructions, and unimplemented ones with their reasons |
| `assam target-expand MAPPING FILE` | Expand a basis-only Core v1 text with the mapping and list "source position, target instruction, operands" |
| `assam target-list [DIR]` | List the mapping tables in a directory (target, implemented and uncovered counts) |
| `assam target-show MAPPING --mnemonic NAME` | Show the variants of one basis instruction (when-conditions, sequences, unsupported reason) |
| `assam target-coverage-md [DIR]` | Print the coverage of the mapping tables in a directory as a Markdown table (target, implemented, uncovered, total, names of uncovered instructions; sorted by target name). Defaults to examples/targets |
| `assam target-diff BEFORE AFTER [--format markdown]` | List the basis instructions whose translation differs between two tables. The default is JSON. `--format markdown` prints a table of kind (added, removed, changed), instruction name, and detail, or a single line "no changes" when there is no difference; exit 1 if any |
| `assam target-isa-summary [DIR] [--format text\|markdown]` | Group the tables by ISA and list the table count, implemented count, and uncovered count for each |
| `assam target-unsupported [DIR] [--format text\|json]` | List, for each table, the Core v1 instructions it does not support. text prints one line per table (table: unsupported N, names); json prints a list of {table, unsupported} |
| `assam schema-show [--format text\|json]` | Show the declared version and top-level fields of each bundled JSON schema; a schema with no declared version shows an empty version |

A text that contains an unimplemented instruction stops with `UnsupportedCoreInstruction`, which names the instruction (it is never skipped silently).
