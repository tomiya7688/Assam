# Assam Core Profile

Language: [日本語](../jp/assam-core.md) | English

Status: Core v1 is implemented and verified. Stability is not declared ([Core v1 stabilization audit](design/core-v1-stabilization.md))

Assam Core is the strict low-level profile of ASSAM used by execution targets such as Bitlang VM.

It is **not a separate language**. Full ASSAM may grow higher-level conveniences, pseudo-instructions, generators, debugger directives, or transformation features, while Assam Core remains the stable assembly boundary that machines and backends can generate and consume directly.

## Primary consumer

Bitlang VM uses Assam Core as the syntax and instruction-profile basis of Bitlang VM Assembly.

The normal Bitlang VM path is:

```text
Bitlang Low
    -> Bitlang VM Backend
    -> Assam Core / Bitlang VM Assembly
    -> Bitlang VM
    -> x64 / ARM64 / RISC-V architecture translation
```

Because Bitlang Low is a primary producer, Core must be easy to generate deterministically and must not require a backend to synthesize human-oriented high-level ASSAM features.

## Required architecture portability

Assam Core is intentionally designed as a small common instruction layer that can be translated mechanically to multiple real ISAs.

The mandatory initial architecture targets are:

- x64 / x86-64
- ARM64 / AArch64
- RISC-V

The mapping for these targets must be described primarily by **JSON translation tables**. A mapping entry may expand one Core instruction into multiple target instructions when necessary, but the meaning of the Core operation must remain small enough that translation is mechanical rather than a second high-level compiler.

Additional targets are intentionally open-ended. Assam does not need first-party code for every custom CPU or FPGA design. A developer may add support for an FPGA-oriented ISA, soft-core CPU, experimental processor, or other custom target by writing a compatible JSON mapping table for that target.

The intended extension model is therefore **data-driven**: if the target can express Assam Core operations, the developer supplies the correspondence table directly. Such community/custom targets are not part of the mandatory x64 / ARM64 / RISC-V acceptance gate unless they are later promoted to first-party supported targets.

## Future official bytecode targets

After the mandatory x64 / ARM64 / RISC-V architecture translators are stable, Assam should also provide official translation paths for:

- WebAssembly (Wasm)
- JVM bytecode

These are **later-phase targets** and are not part of the initial Assam Core stability/acceptance gate.

Wasm and JVM bytecode are not treated as ordinary native-ISA JSON mappings. Both are stack-oriented execution formats, and Wasm additionally requires structured control flow while JVM bytecode has verifier/type-stack and class/method constraints.

The intended translation model is:

```text
Assam Core
    -> target-specific normalization / CFG + stack lowering
    -> Wasm or JVM bytecode mapping/emission
```

The generic JSON mapping data may still describe simple arithmetic, comparison, conversion, and other opcode correspondences where useful. However, target-specific lowering is permitted for structural requirements that cannot be represented safely as a simple instruction table.

This does not weaken the Core simplicity rule. The Wasm/JVM translators must adapt the simple Core program to the target model; Assam Core must not grow Wasm-specific or JVM-specific compound instructions merely to simplify those translators.

### WebAssembly

The future Wasm translator must handle, at minimum:

- Core register/value flow to Wasm locals/operand stack;
- arbitrary Core CFG to valid structured Wasm control flow or another semantics-preserving lowering;
- linear-memory mapping for guest memory;
- calls, returns, traps, and runtime helpers;
- deterministic integer-width semantics required by the selected Assam/Bitlang profile.

### JVM bytecode

The future JVM-bytecode translator must handle, at minimum:

- Core register/value flow to JVM locals/operand stack;
- JVM verifier-compatible stack and type states;
- labels, branches, calls, and returns;
- guest memory through an explicit runtime representation rather than pretending JVM object references are raw guest pointers;
- generated class/method structure and runtime helper boundaries;
- semantics-preserving lowering for operations not directly represented by JVM bytecode.

Neither target translator may reconstruct Bitlang source-level ownership, borrow, class, or other high-level semantics.

## Core design rules

1. One instruction has one explicit low-level effect.
2. Control flow is explicit.
3. Memory effects are explicit.
4. Runtime failures use defined trap/error behavior rather than host-language accidents.
5. No implicit ownership, cleanup, allocation, dynamic dispatch, closure capture, or other high-level language behavior exists in Core.
6. Pseudo-instructions and convenience syntax may exist in full ASSAM only when they lower deterministically to Core.
7. Core instruction semantics are versioned and machine-readable.
8. Parsers, VMs, and translators should consume the same canonical instruction definition rather than maintaining unrelated opcode tables.
9. Target translators may map one Core operation to multiple target instructions when the target ISA cannot express the required semantics directly.
10. A new Core instruction must be simple enough to define mappings for x64, ARM64, and RISC-V, unless it is an explicitly specified runtime/VM ABI primitive.
11. If a proposed operation requires substantial architecture-specific semantic lowering, it must normally be decomposed into simpler Core instructions before architecture translation.
12. Core must not contain an instruction merely because it is convenient for the ASSAM interpreter or for one particular CPU architecture.

## Instruction simplicity gate

Assam Core is deliberately closer to a portable micro-operation / RISC-like layer than to a feature-rich assembly language.

Before an instruction is admitted to Core, its design review must answer:

- Can its operands and effects be stated without hidden high-level state?
- Can x64, ARM64, and RISC-V mappings be expressed in JSON as a small instruction sequence plus explicit operand adaptation?
- Are all memory effects visible?
- Are all control-flow effects visible?
- Are failure/trap conditions explicit?
- Would a target translator need to reconstruct source-language concepts to implement it?

If the final answer is no for the mapping questions or yes for the reconstruction question, the operation should normally be lowered into smaller Core operations instead.

Examples of functionality that belongs outside Core unless reduced to primitives include high-level terminal/device commands, implicit object operations, compound resource management, closure operations, language-level allocation policy, or complex convenience instructions. Full ASSAM may expose such features as pseudo-instructions, but they must lower before Core translation.

## JSON architecture mapping contract

The architecture mapping data must be machine-readable and versioned.

Mapping tables cover the Core v1 basis instructions (29 instructions). Their schemas are [target-mapping-v5.schema.json](../../assam/data/target-mapping-v5.schema.json) and [target-mapping-v4.schema.json](../../assam/data/target-mapping-v4.schema.json), and the shipped tables are in `examples/targets/`.

`python tools/check_target_tables.py` checks the coverage of the shipped tables. The three required targets (x86-64, AArch64, RISC-V) fail when an ordinary instruction is `unsupported`. Use `assam target-show` and `assam target-diff` for a table, and `assam target-expand` for expansion results. See the [mapping guide](target-mapping-guide.md).

At minimum, each target mapping must be able to describe:

- Core opcode/profile version;
- target architecture/profile;
- operand correspondence and constraints;
- one-to-one or one-to-many target instruction templates;
- immediate/register restrictions;
- required temporary/scratch resources when expressible declaratively;
- condition-code or branch relation mapping;
- width/signedness variants;
- unsupported combinations that require prior Core decomposition;
- target ABI/helper call identifiers where a defined runtime boundary is required.

The mapping table is not a place to embed an unrestricted programming language. If a mapping requires complex semantic code, Core should first be simplified or decomposed.

### Custom / FPGA target extension

The generic mapping system must allow developers to author additional target tables without modifying Assam Core itself.

For example, an FPGA developer defining a custom instruction set should be able to write a target mapping JSON that directly states how Core operations map to that instruction set. Assam does not require that such a target be upstreamed or implemented as a dedicated built-in architecture module merely to use it.

Custom mappings are responsible for declaring their own target/profile identity and supported Core coverage. Unsupported Core operations are diagnosed explicitly rather than silently approximated.

## Requirements inherited from Bitlang Low lowering

Assam Core must be sufficient for a Bitlang Low backend to preserve:

- arbitrary semantic integer widths and signedness, either directly or through explicit lowering sequences;
- preserve `Int<Radix>x*` / `Uint<Radix>x*` as arbitrary-precision integers, lowering explicitly to dynamic limbs/runtime helpers where needed; do not substitute a fixed-width register, invented finite width, or truncation. Numeric `x0` is invalid, not an alias for `x*`. Reject `Float<Radix>x*` until its semantics are defined; never substitute a host float;
- distinguish zero-payload semantic validity from physical storage size. A zero-length array has zero elements; an array of N zero-payload elements retains N logical elements and normal bounds checks. Do not substitute physical address arithmetic for logical indexing when stride is zero. Preserve observable identity/Ref/borrow/lifetime rules, do not assume heap allocation or unique physical addresses, and keep any required descriptor/helper explicit;
- checked overflow behavior;
- deterministic logical/arithmetic shifts with validated shift counts;
- comparisons and explicit conditional/unconditional branches;
- function calls/returns and an explicit calling convention;
- byte-addressable or otherwise precisely specified memory access;
- bounds/check/trap sequences;
- deterministic load/store widths and endianness;
- explicit helper calls when a semantic operation cannot be represented by one instruction.

Bitlang ownership, borrow, Ref, cleanup, class, and closure semantics should already be validated/lowered before Core. Core executes the resulting explicit operations and control flow; it does not reimplement those high-level analyses.

These type semantics are inherited rather than redefined by Assam. See Bitlang Low's [numeric types](https://github.com/tomiya7688/Bitlang_low/blob/main/docs/numeric-types.md), [language specification](https://github.com/tomiya7688/Bitlang_low/blob/main/docs/language-spec.md), [exact layout](https://github.com/tomiya7688/Bitlang_low/blob/main/docs/exact-layout.md), and [runtime-helper ABI](https://github.com/tomiya7688/Bitlang_low/blob/main/docs/runtime-helper-abi.md). These requirements constrain backend lowering and explicit ABIs; they do not add Core opcodes.

## Syntax baseline

The existing ASSAM text form remains the starting point:

- labels identify branch/call targets;
- instructions contain an opcode followed by explicit operands;
- registers, immediates, and symbols are lexically distinguishable;
- comments and whitespace are non-semantic;
- one canonical spelling should be emitted by generators even if the parser accepts compatible aliases.

The exact grammar, operand kinds, opcode set, profile/version marker, and error rules are to be formalized before the profile is considered stable.

The versioned [JSON registry](../../assam/data/instruction_registry.json) (schema v3, [format](../../assam/data/instruction-registry-v3.schema.json)) defines the Core v1 and Full instructions in separate namespaces. The parser, C translator, VM, and analyzer read it.

JSON IR may carry an optional `profile` marker containing the selected profile name, profile version, and instruction-registry schema version. The contracts are [program-ir-v1.schema.json](../../assam/data/program-ir-v1.schema.json) and [program-ir-v2.schema.json](../../assam/data/program-ir-v2.schema.json). Legacy JSON without a marker stays valid and is treated as Full.

Core v1 canonical text goes through the strict Core parser with `assam json <source> --profile core` and becomes JSON IR stamped with version `1`, described by the [schema](../../assam/data/assam-core-profile-v1.schema.json). Violations are written to stderr as JSON lines with [diagnostic codes](design/core-grammar-and-profile.md), and the exit code is 2. Run it with `assam core run` and analyze it with `assam analyze --profile core-v1`.

The former Draft Core (the version that treated PascalCase such as `Move` as Core) has been removed. `run --profile core`, `analyze --profile core`, `--core-version draft`, and Draft-stamped IR are rejected with a migration notice. Draft source must be rewritten in Core v1 syntax.

## Architecture translation acceptance criteria

Assam Core is not considered stable until:

- x64 mapping JSON exists and passes translation fixtures;
- ARM64 mapping JSON exists and passes translation fixtures;
- RISC-V mapping JSON exists and passes translation fixtures;
- every ordinary Core opcode has required mapping coverage for all three architectures or is explicitly classified as a runtime/VM ABI primitive;
- CI/schema validation rejects an uncovered ordinary Core opcode;
- representative programs produce semantically equivalent results in the reference VM and translated target executions/tests where the target test environment is available.

## Compatibility rule

A valid Assam Core program must also be a valid ASSAM program of the corresponding language version.

The reverse is not required: a full ASSAM program may use features that are intentionally unavailable to Bitlang VM.
