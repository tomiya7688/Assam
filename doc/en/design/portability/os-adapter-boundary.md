# OS Adapter Boundary (Portability of the Implementation)

Language: English (translation). The Japanese version (`doc/jp/設計/移植性/OSアダプタ境界.md`) is canonical; if the two differ, the Japanese version takes precedence.

## 0. Summary

- **Purpose**: Porting the ASSAM implementation to many OSes, CPUs, and runtime environments. Separate OS-dependent functionality behind an "adapter". Define a boundary that does not change the Core semantics.
- **Status**: Proposal (before design review). No implementation or code changes are included.
- **Last confirmed**: 2026-12-18
- **Related**: Issue #70 (acceptance criterion "separate OS-dependent functionality into adapters"). Related issues: #14, #15, #64, #65, #66, #68, #69. See also [Core semantics](../core-semantics.md), [Runtime helper contract](../runtime-helper-contract.md), [Additional runtimes](../additional-runtimes.md).
- **Out of scope**: The support matrix, tiers, CI, and distribution signing are handled in separate documents. Evaluation of small CPUs and the priority of each porting WP are also handled separately.

## 1. Problem and Goals

When the implementation is moved to another environment, OS-touching code may be scattered through it. OS functionality here means files, terminal, clock, environment variables, and child processes. If such code is scattered, the meaning may change from environment to environment. The goals are the following three.

1. List the OS-dependent places and gather them behind a single interface (the adapter).
2. Make a configuration in which Core execution alone works. This must work even in environments with neither files nor a terminal (no-std equivalent).
3. State as an invariant that any adapter implementation yields the same observable result from the same program and input.

## 2. Core Semantics Invariants

These are matters the adapter must not change. The canonical source is [Core semantics](../core-semantics.md); this is a restatement from the portability viewpoint.

| Item | Invariant |
| --- | --- |
| Integers | Registers are 64-bit unsigned bit strings. Add, subtract, and multiply are modulo 2^64. Signed instructions use two's complement. Independent of the host word width (32/64-bit) |
| Endianness | Multi-byte values in memory are little-endian. Independent of the host endianness |
| Alignment | Unaligned access is permitted. Even if the host requires alignment, the result must be the same |
| Memory | Byte-addressed, zero-initialized, size is `memory_bytes` (an instance parameter). Out-of-range access is a trap |
| Trap | A trapped instruction leaves no side effects (check, then commit) |
| Hidden state | None. Time, randomness, environment variables, and the like obtained through an adapter are not implicitly mixed into instruction semantics |
| Determinism | The same (program, input, `memory_bytes`, step limit, registered helpers) yields the same observable result (registers, memory, stop reason). However, executions that use the capabilities of `Clock`, `Environment`, or `ToolRunner` are excluded from this guarantee and are not subject to conformance (§7) |

The adapter's responsibility is limited to the "outside of Core". The adapter does not own the definition of instruction semantics, trap kinds, or register conventions.

## 3. Inventory of OS-Dependent Functionality

This is the result of examining the Python reference implementation with `grep` as of 2026-12-18. Nothing was executed.

| Functionality | Current location | Finding |
| --- | --- | --- |
| File read/write | `assam/cli.py` (`Path.read_text`, `write_text`, `read` of IR JSON), `assam/target_coverage.py` (reads the bundled registry JSON relative to `Path(__file__)`) | Limited to the CLI and data loading; none in `vm.py` |
| Standard output / standard error | `assam/cli.py` (`print`, `sys.stderr`) | Same as above |
| Terminal | `assam/terminal.py`, `TerminalBus` in `vm.py` | Named terminal, but it is actually in-memory message delivery and does not touch the OS terminal |
| Child processes, clock, environment variables | `_observe` in `assam/conformance_runner.py` (`subprocess.run` used when an external implementation is specified). No match for clock or environment variables | Currently used for conformance runs of external implementations. Will also be needed for target tool integration (§4) |
| Integer width / memory | `assam/core_vm.py` | `MODULO = 2**64` is applied to all results (confirmed as P-1 in §9). Memory is a dictionary (§6.4) |

Running target tools (external compilers and assemblers) is a feature on the target translation side. It is separate from the Core of the implementation itself. Here it is treated as "functionality that works only on the host OS".

## 4. Layer Structure

```mermaid
flowchart TB
    subgraph Core["Core (no adapter, pure)"]
        Parser["parser / assembler"]
        VM["VM (instruction semantics)"]
        Analyzer["analyzer / translator"]
    end
    subgraph Port["Adapter interface (outside Core)"]
        Mem["MemoryProvider"]
        Src["SourceStore / ArtifactStore"]
        Con["Console"]
        Clk["Clock"]
        Env["Environment"]
        Proc["ToolRunner"]
        Hc["HelperProvider"]
    end
    subgraph Impl["Adapter implementations (per environment)"]
        Posix["POSIX / Windows"]
        Wasi["WASI / browser"]
        Rtos["RTOS / bare metal"]
        Nostd["no-std (none of the above)"]
    end
    Core --> Port
    Port --> Posix
    Port --> Wasi
    Port --> Rtos
    Port --> Nostd
```

- The **Core layer** takes and returns only byte strings, numbers, and strings, and does not call the OS. The parser, VM, analyzer, and translator belong here.
- The **adapter interface** is the abstraction through which Core requests functionality from outside. It is defined per capability, and a missing capability can be declared as "absent".
- **Adapter implementations** are provided per environment. Core does not know which implementation is attached.

## 5. Adapter Interface

No code is written; operations are defined in prose. The names are provisional design names.

### 5.1 Common Rules

- Every operation returns either a success value or a "failure reason". The exception type is not specified. Failure reasons are one of a fixed enumeration. The values are `unsupported`, `not_found`, `permission`, `io_error`, `limit_exceeded`, and `invalid_argument`.
- The presence of a capability is queried with `capabilities()`. An unsupported operation returns `unsupported` and is never silently replaced by different behavior.
- An adapter operation failure is distinct from a Core instruction trap. It is reported outside Core (CLI, loading) and does not change the Core state during instruction execution.
- Secrets (environment variables, personal information in paths) are not automatically included in logs. Secrets are also not automatically included in observable results.

### 5.2 Operations

| Capability | Operation (arguments → return value) | Role |
| --- | --- | --- |
| Overall | `capabilities()` → set of capability names | Returns the available capabilities (`memory`, `source_store`, `artifact_store`, `console`, `clock`, `environment`, `tool_runner`, `helpers`) |
| Overall | `host_info()` → `{word_bits, byte_order, page_size?}` | For diagnostics only. Not used for Core semantics (§7) |
| MemoryProvider | `allocate(size)` → region or error | Allocates a contiguous zero-initialized region of `memory_bytes`. If it cannot be allocated, `limit_exceeded` |
| MemoryProvider | `read(region, offset, length)` → byte string | Returns raw bytes, assuming range checking has already been done on the Core side |
| MemoryProvider | `write(region, offset, bytes)` → none | Same as above. The caller (Core) performs endian conversion of multi-byte values |
| MemoryProvider | `release(region)` → none | Releases the region |
| SourceStore | `read_bytes(locator)` → byte string | Reads source, IR JSON, and bundled data (registry, etc.). `locator` is an opaque identifier and is not necessarily a path |
| ArtifactStore | `write_bytes(locator, bytes)` → none | Writes generated artifacts (translation results, reports). `unsupported` in environments without it |
| Console | `write(stream, bytes)` → none | `stream` is `out` or `err`. If there is no terminal, return `unsupported` or choose an implementation that accumulates into a buffer |
| Console | `read_line(max_bytes)` → byte string or EOF | Used only by features that need interactive input. Core instructions do not use it |
| Clock | `monotonic_ns()` → integer | Only for measuring elapsed time (timeouts, performance measurement). Not used for instruction semantics |
| Clock | `wall_time()` → integer | Only for displaying timestamps in records. Tests that need determinism plug in a fixed-value implementation |
| Environment | `get(name)` → string or none | Read-only configuration access. Returns only a set of permitted names and does not enumerate |
| ToolRunner | `run(argv, stdin_bytes, limits)` → `{exit_code, stdout, stderr}` | Runs target tools. `limits` are upper bounds on time and output size. Executables outside the allowlist are rejected |
| HelperProvider | `lookup(number)` → helper implementation or none | Looks up the registered helpers of the [Runtime helper contract](../runtime-helper-contract.md). If none, it is the basis for an `unknown_helper` trap |

`HelperProvider` is the entry point that lets the adapter side plug in the resolution target of `hcall`. The helper calling convention, clobber, and status rules remain fixed on the Core side as in the contract. The adapter does not change them.

### 5.3 Connection Points with Core

- The VM's inputs are `memory_bytes`, initial memory (`memory.segments`), registered helpers, and the step limit. The VM uses only `MemoryProvider` and `HelperProvider`.
- The parser, analyzer, and translator read byte strings obtained from `SourceStore`. They return their results as return values. Operations that write to files are placed in the CLI layer and use `ArtifactStore`.
- The current `TerminalBus` is an in-memory mechanism, not an OS terminal. Whether to keep it in Core or treat it as an extension outside the adapter is an open issue (§9).

## 6. Numeric and Memory Portability Rules

### 6.1 Endianness and Alignment

- The Core memory representation is defined as little-endian. Even on big-endian hosts (s390x, some PPC, SPARC, etc.), Core composes and decomposes multi-byte values bytewise. This applies to `read`/`write` as well. Host native types are not cast directly onto memory.
- **Atomicity of instructions (decided)**: For memory instructions, Core first checks the effective address. It then checks the entire byte range, from `ea` to `ea + width - 1`. If the range is out of bounds, Core traps without calling the adapter's `read`/`write` even once. If it is in bounds, Core writes all bytes with a single `write`. `MemoryProvider.write` either succeeds completely or fails without changing state, and partial writes are prohibited. `read` likewise either returns the full result or fails; it never returns a partial result.
- Because unaligned access is always permitted, hosts that require alignment (some ARM, MIPS, SPARC) need a workaround. Implementations realize it by composing bytes or aligned small pieces. Performance degradation is tolerated; the result must not change.

### 6.2 Word Width (32/64-bit)

- Registers are 64-bit. On 32-bit hosts, 64-bit values are held as two words (high and low). Add, subtract, multiply, comparison, and shifts are implemented as multi-word operations. `mulhu`/`mulhs` (the high half of the 128-bit product) follow the same policy.
- Addresses are the 64-bit effective address `ea = (rbase + sext(off)) mod 2^64`.
- The range check is an unsigned comparison (`0 <= ea < memory_bytes`). It does not depend on the sign rules of the language's remainder operation. On 32-bit hosts, if `ea` is `memory_bytes` or more, it is a trap.
- If `memory_bytes` itself exceeds the host address space, `MemoryProvider.allocate` returns `limit_exceeded`.
- Truncating the address for host convenience and wrapping to a different location is prohibited.

### 6.3 Integer Arithmetic

- Add, subtract, and multiply are modulo 2^64, and the shift amount is `rs2 & 63`. In languages where overflow is undefined or raises an exception, use wrapping operations and explicit masks. Examples are C and debug builds of Rust.
- In languages with arbitrary-precision integers (such as Python), the invariant is to reduce each result modulo 2^64. The Python reference implementation is `assam/core_vm.py`. It uses `MODULO = 2**64` to reduce results and effective addresses (confirmed as P-1).
- Division traps on division by zero and implements the signed rules, including `MIN / -1 = MIN`, as in the Core semantics. It does not depend on the host's `/` and `%` behavior (round toward zero or floor).

### 6.4 Memory Constraints

- `memory_bytes` is an instance parameter, and the adapter decides the upper limit. If a request exceeds the limit, it is rejected before execution.
- Exhaustion during execution does not corrupt the Core state.
- **Adapter failure during execution (decided)**: If `read`/`write` fails after execution has started, the instance is stopped. Causes include I/O errors and out-of-memory. The stop reason is `host_failure`, not an instruction trap. Registers and memory after this stop are not observable results. They are excluded from conformance comparison. The stop reason and the failure reason (enumeration in §5.1) are always returned. Even if a failure occurs in the middle of an instruction, that instruction's writes are not applied. This is the all-or-nothing rule in §6.1. However, for regions already reserved by `allocate`, implementations are recommended to ensure `write` does not fail. Under normal conditions, `write` should not fail during execution.
- `TerminalBus` and similar terminal equivalents do not add Core instructions. They are treated as extensions outside the adapter (§9 P-2).
- Implementations that use a sparse memory representation (such as a dictionary) are permitted. Unwritten locations must read as zero. Out-of-range access is a trap.
- Resource limits such as the step limit and output size limit are treated as inputs to the execution instance. They are placed outside the Core semantics. Reaching a limit is a "stop reason" and is distinguished from an instruction trap.

## 7. Separating Diagnostics from Semantics

`host_info()` (word width, byte order) is for display in logs and diagnostics only. It must not be used to branch instruction semantics, traps, or observable results. Branching would introduce semantic differences between environments. Conformance is confirmed by obtaining the same observable results across multiple adapter implementations (§8).

## 8. Environment Categories and Expected Configuration

| Category | Examples | Available capabilities | Notes |
| --- | --- | --- | --- |
| Full | Windows, Linux, macOS, BSD | All | Includes CLI and tool integration |
| Restricted host | WASI, browser, Android, iOS | Partial (files and child processes are restricted) | `ToolRunner` may be `unsupported` |
| RTOS / embedded | FreeRTOS, Zephyr, NuttX, etc. | Mostly `MemoryProvider`, `HelperProvider`, and part of `Console` | If there is no dynamic allocation, `allocate` returns a static region |
| no-std equivalent | bare metal, UEFI, in-kernel | `MemoryProvider` and `HelperProvider` (the registry may be empty). No files, terminal, clock, environment variables, or child processes | The program is given as an embedded byte string, and the result is returned via memory or return values |

The minimal no-std-equivalent configuration is only a VM (`HelperProvider` may have an empty registry). It receives a program (byte string) and initial memory. It returns the stop reason, memory, and registers. Passing the shared conformance execution tests in this configuration is the minimum condition for porting. The parser, analyzer, and translator need string processing or large auxiliary data. They are provided only in environments where the adapters are available. Whether they are provided is recorded in the subsequent support matrix (a separate WP of #70).

## 9. Open Issues

| ID | Content | Current handling |
| --- | --- | --- |
| P-1 | (Resolved) The mask handling of the Python reference implementation | Confirmed that `MODULO = 2**64` in `assam/core_vm.py` is applied at every point where results and effective addresses are computed (`grep -n MODULO assam/core_vm.py`, lines 128 to 250). `assam/vm.py` holds no instruction semantics. |
| P-2 | (Decided) Position of `TerminalBus` | Core v1 has no terminal instructions, so `TerminalBus` is not included in Core and is treated as an extension outside the adapter (a user of the Console capability). Reason: so that Core semantics do not depend on whether a terminal exists. |
| P-3 | Adapter granularity (subdivision per capability, or a single host interface) | This document proposes subdivision per capability. Decide after checking naturalness per language (Go, Rust, Java) |
| P-4 | How to manage the `ToolRunner` allowlist (who, in what format, and how to associate it with signatures) | Decide together with the target tool design of #66 and #68 |
| P-5 | Acceptable range of performance and code size for multi-word arithmetic on 32-bit hosts | Decide based on the results of the small-CPU evaluation (a separate item of #70) |
| P-6 | Finalizing the enumeration of adapter failure reasons (subdividing `io_error`, etc.) | Record in the decision log before the implementation WP |
| P-7 | Creating the English version (`doc/en/design/`) | This document was Japanese only. Per project rules, add it in the same change after design approval |
| P-8 | Running the document check (`Check-Docs.ps1`) | Not run when this document was written. Run it together with adding this to the table of contents (`設計/README.md`) |

## 10. Related

- [Core semantics](../core-semantics.md): the canonical source of the invariants.
- [Runtime helper contract](../runtime-helper-contract.md): the calling convention for `HelperProvider`.
- [Additional runtimes](../additional-runtimes.md): common design constraints for the Java VM and Rust VM.
- [Implementation plan](../implementation-plan.md): WP selection and prerequisites.
