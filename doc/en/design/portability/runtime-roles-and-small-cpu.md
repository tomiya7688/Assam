# Runtime Roles and Small-CPU Policy

Language: English (translation). The Japanese version ([実行系の役割と小規模CPU方針](../../../jp/設計/移植性/実行系の役割と小規模CPU方針.md)) is canonical; if the two differ, the Japanese version takes precedence.

| Item | Content |
| --- | --- |
| Purpose | Define the role each ASSAM runtime plays and the conformance it must pass, and define display rules so that fully compatible small-CPU implementations are not confused with limited experimental implementations |
| Status | Proposal (before design approval. Covers only the part of the Issue #70 acceptance criteria concerning runtime roles and the small-CPU policy) |
| Last confirmed | 2026-12-18 |
| Related | Issue #70 (portability), #14 (Java VM), #15 (Rust VM), #5 (Wasm), #6 (JVM bytecode), #73 (JS), #69 (native HW), [Additional runtimes](../additional-runtimes.md), [Overall design](../overview.md), [Core semantics](../core-semantics.md), [Registry and conformance](../registry-and-conformance.md) |

This document is a design proposal. No verification has been done on an implementation, real hardware, or an emulator. Issue #70 is a list of candidates, not a commitment to support them.

## 1. Conclusion

- There is one Core semantics. The semantics do not change per runtime.
- The canonical source of expected values is the shared conformance corpus. The Python reference implementation generates and cross-checks those expected values. The Go runtime (Bitlang VM) is the primary runtime. It must pass the entire corpus and match the differential tests against Python. Everything else is added as a compatible implementation. Only the range that passes the shared conformance is called "supported".
- On small CPUs, only an implementation that satisfies the full Core v1 semantics is called "fully compatible". The required scope is 64-bit integers and 32 registers. Anything that does not must be labeled "limited experimental implementation". Claiming conformance passes is prohibited for it.

## 2. Runtime roles

Following the existing policy ([Additional runtimes](../additional-runtimes.md)), the roles are organized as follows.

| Runtime | Role | Range that must pass | Status |
| --- | --- | --- | --- |
| Python reference implementation | Parser, reference VM, generation and cross-checking of expected values, and verification tools. The baseline for checking semantic ambiguities by execution | The entire corpus (expected-value baseline; excluded from differential tests) | This repository |
| Go (Bitlang VM) | Primary runtime. Maintained in coordination with the Bitlang side. Bootstrap until future self-hosting | The entire corpus. Differential tests against Python match | Separate repository. Coordination undecided (U1) |
| Rust VM (#15) | Native additional runtime focused on safety | The entire corpus. Differential tests match | Future |
| Java VM (#14) | Independent additional runtime (interpretive execution of Core programs) | The entire corpus. Differential tests match | Future |
| JVM bytecode translation (#6) | Not a runtime but a translator (Core to classfile). A different thing | Translation conformance (defined on the target translation side) | Future |
| JS / Wasm (#73, #5) | For execution environments such as browsers and WASI. Whether each is a runtime or a translator is decided in its own Issue | If a runtime, the entire corpus. If a translator, the translation-side conformance | Not started |

### 2.1 Common rules

1. The canonical sources of the specification are the schema, the registry, and [Core semantics](../core-semantics.md). Runtimes do not duplicate instruction definitions or semantics.
2. The condition for calling something a runtime is passing the entire shared conformance corpus. Runtimes other than the Python reference must also match its differential tests. The Python reference implementation itself is the basis of the expected values. It is therefore excluded from the differential tests. Passing only part of it is "partial support" and is not treated as a runtime pass.
3. Additional runtimes are not replacements for the Go primary runtime. They are additions of compatible implementations.
4. A runtime (the Host, where code runs), a translation target (Target), and direct execution (Native) are distinguished. The design of the support matrix is handled in a separate document.

### 2.2 Relationships between roles

```mermaid
flowchart LR
    SPEC[schema / registry / Core semantics]
    PY[Python reference implementation]
    GO[Go primary runtime]
    EXT[Rust / Java / JS / Wasm etc.]
    CORPUS[Shared conformance corpus]
    SPEC --> PY
    SPEC --> GO
    SPEC --> EXT
    PY -->|baseline expected values| CORPUS
    CORPUS -->|entire corpus passes| GO
    CORPUS -->|entire corpus passes| EXT
    PY -.differential tests.-> GO
    PY -.differential tests.-> EXT
```

## 3. Small-CPU policy

The targets are 8-bit and 16-bit CPUs and microcontrollers (AVR, MSP430, 6502, Z80, 8051, and so on). These are candidates, not a commitment to support them. Feasibility, toolchains, and licenses have not been investigated.

### 3.1 Problem

Core v1 assumes 64-bit integers (modulo 2^64) and 32 registers (based on the integer policy in [Overall design](../overview.md)). Running this as is on an 8-bit CPU requires the following.

- Represent one 64-bit value with multiple words, and perform addition, subtraction, comparison, and shifts with carry.
- Implement multiplication, division, remainder, and high multiplication (mulhu/mulhs) with multi-word arithmetic.
- Place 32 registers' worth (256 bytes) and the guest memory in the host's RAM.

Some AVR and 6502 parts have only a few KB of RAM or less. If the semantics are cut down here, the pass/fail of Core would differ per runtime.

### 3.2 Categories

| Category | Condition | Label | Conformance |
| --- | --- | --- | --- |
| Fully compatible | Executes all Core v1 instructions with 64-bit modulo 2^64 semantics. Traps and observable results match Core | Normal tier name | Passing all Core v1 cases (`core1-*` in the corpus) is required |
| Limited experimental implementation | Has a limit that changes Core semantics: a subset of instructions, a reduced integer width, a reduced register count, etc. (A resource cap alone is fully compatible. See 3.4) | `LIMITED-EXPERIMENTAL` must always be attached. It is not called a Core v1 runtime | Does not claim a "pass". Only the test results of the subset that was run are recorded |

Something that runs with changed semantics is not called a "Core v1 runtime". For example, division done in 16 bits whose result differs from the 64-bit result. This applies even as a limited experimental implementation.

### 3.3 Requirements for full compatibility

1. Hold 64-bit values in multiple words. Make all arithmetic, logic, comparison, and shift operations agree modulo 2^64.
2. Signed and unsigned comparison, division, remainder, and high multiplication behave according to the Core semantics.
3. The guest-memory access-range checks and traps match Core.
4. When resources are insufficient, do not return a wrong result. Stop with a defined resource-shortage error (fail-closed).
5. All Core v1 cases (`core1-*` in the corpus) pass on real hardware or an emulator. Cases only for the Full profile (`Move`, `Je`, etc.) are not subject to the judgment of full compatibility.

### 3.4 Handling of resource limits

Each implementation declares the following resource-limit items.

| Item | Content |
| --- | --- |
| Guest memory limit | Number of bytes. If smaller than the Core address range, state how addresses are handled |
| Register file | Whether all 32 registers are held |
| Program length limit | Number of instructions or bytes |
| Execution step limit | Presence and value |
| Instruction set | List of supported instructions |

A program that exceeds the declared values is rejected before execution. It may also be stopped with a resource-shortage error. Silent truncation is prohibited. These resource limits are within full compatibility and do not change Core semantics. An input that exceeds a limit is treated as a resource-shortage rejection. It is not a Core execution result. It is not a conformance comparison target.

### 3.5 Display rules for limited experimental implementations

To prevent confusion, all of the following are observed.

1. Include `LIMITED-EXPERIMENTAL` in the name, README, CLI banner, `--version` output, and distribution metadata.
2. At the start of execution, show the limits (the items in 3.4) once on standard error. Standard output is not used, to keep the observation JSON contract.
3. In the support matrix, place it in a dedicated tier (experimental). Do not list it in the "supported" or "fully compatible" columns.
4. Instructions that cannot be executed are rejected with diagnostics. Resources that are exceeded are rejected in the same way, without returning a result.
5. Do not publish the conformance pass rate as the runtime's support status. Subset results go in a separate column, with the target instruction names alongside.
6. When the requirements for full compatibility are met, raise the tier with a pass record for the entire corpus attached. The promotion decision is made in review.

```mermaid
flowchart TD
    A[Small-CPU implementation] --> B{Does it satisfy the Core v1 64-bit semantics<br/>for all instructions?}
    B -- Yes --> C{Entire corpus passes<br/>on real hardware or emulator}
    C -- Yes --> D[Fully compatible<br/>normal tier]
    C -- No --> E[Not passed. No tier assigned]
    B -- No --> F[LIMITED-EXPERIMENTAL<br/>experimental tier, no pass claim]
```

## 4. Open items

| No. | Content | When to decide |
| --- | --- | --- |
| U1 | The maintenance contact for the Go runtime, and the concrete procedure for coordination with the Bitlang side | After discussion with the Bitlang side |
| U2 | Classification of JS (#73) and Wasm (#5) as runtime or translator | At the design of each Issue |
| U3 | Whether to make a fully compatible small-CPU implementation a goal at all. Measurement of multi-word arithmetic execution time and required RAM has not been done | After the feasibility study of candidate CPUs |
| U4 | Diagnostic codes for resource-shortage errors, and their correspondence to the Core trap system | At conformance design |
| U5 | The exact notation of `LIMITED-EXPERIMENTAL` and the name of the experimental tier | At support-matrix design |
| U6 | The declaration format for resources (whether to use a machine-readable manifest) | At support-matrix design |
| U7 | Whether, for CPUs that cannot hold 32 registers, a scheme that places registers in memory counts as fully compatible | Together with U3 |
| U8 | Confirming that the Definition of Ready in [Additional runtimes](../additional-runtimes.md) is met for Rust/Java | At the start of each WP |

## 5. About verification

This document is a design proposal. It covers the division of roles among runtimes, the small-CPU categories, and the display rules. There is no backing from execution or measurement. The feasibility, required RAM, and execution speed of multi-word arithmetic on small CPUs have not been measured.
