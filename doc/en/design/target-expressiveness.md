# Target Expressiveness (mapping schema v3 proposal)

Language: [日本語](../../jp/設計/ターゲット表現力.md) | English

> Status: **Approved (2026-11-29) and implemented (loader, expander, PowerPC64 table)**. Last reviewed: 2026-11-29. Related: [Target translation](target-translation.md), [Core semantics](core-semantics.md), [Decision log](decision-log.md) PRO-18 to PRO-23, Q12. The Japanese page is canonical.
>
> Changes made during implementation: no `guard` item (PRO-23). A trap is a `trap` item plus local `label`s, and the table writes the compare and the branch inline. Trap numbers are in `TRAP_IDS` (PRO-19), delay slots allow only `nop` (PRO-20), and four feature names are defined (PRO-21).

## 0. Summary

Keep the ASSAM Core instruction set small. Express target differences (delay slots, how traps are represented, alignment, byte order, optional features) in the **expressiveness of the mapping table (schema)**. The expressiveness is declarative, finite, and produces deterministic expansions only. The new schema (v3) is a superset of v2: a v2 table is read unchanged.

## 1. Problem

Mapping table v2 (C1) can express "Core instruction → target instruction sequence" with operand references and `when` predicates. It cannot express:

| Needed expression | Reason | Examples |
| --- | --- | --- |
| Delay-slot handling | The instruction after a branch always executes | MIPS, SPARC, PA-RISC |
| Local labels | Trap paths such as a zero-divisor check need a branch target | All targets |
| Trap representation | Pass a Core trap kind (such as `div_by_zero`) to the target trap helper | All targets |
| Calls and indirect jumps | Use the index-to-address table defined by the ABI adapter | All targets |
| Byte order and alignment | Choose byte-reversal or split-access sequences by target setting | PowerPC64, s390x, SPARC64, Alpha |
| Optional features | Change the sequence depending on high multiply or integer divide support | IA-64, Alpha, PA-RISC |

## 2. Goals

- G1: The expressions above can be declared in the table alone.
- G2: The Core instruction set (registry) does not change.
- G3: Expansion is deterministic and finite (no loops, variables, or arbitrary expressions).
- G4: A v2 table is read unchanged (superset).
- G5: The loader reports all violations together, as the Core checks do.

## 3. Non-goals

- Adding Core instructions (not decided here; additions require a separate ADR).
- Register-window and rotating-register ABIs (the ABI adapter's responsibility).
- Floating point and SIMD (excluded by Q5).
- Encoders (machine code) and linker details.
- Concurrency and memory ordering (Core is a single sequential execution).

## 4. Proposal (schema v3)

### 4.1 Target settings (`target` and `target.features`)

The `target` object declares the target's properties:

```jsonc
{
  "target": {
    "architecture": "powerpc64",
    "profile": "elfv2",
    "byte_order": "big",          // little | big (Core memory is always little; this decides whether byte reversal is needed)
    "unaligned_access": "trap",   // native | trap (whether unaligned access is usable directly)
    "branch_delay_slots": 0,      // 0 | 1
    "features": ["mulh", "div_native"] // feature names the table may reference
  }
}
```

- Feature names are referenced only by the `target_has` predicate. The name list is fixed in the schema; additions require a design PR.
- The same Core instruction may select different sequences by target setting, so differences between targets are expressed in one table.

### 4.2 Predicates (`when`)

| Predicate | Meaning | Example |
| --- | --- | --- |
| `imm_fits_signed` | (v2) an immediate fits a signed width | `{"operand":1,"bits":12}` |
| `same_register` | (v2) two register operands are the same | `{"operands":[0,1]}` |
| `target_has` | the target's features include a name | `{"feature":"mulh"}` |
| `target_is` | a target setting equals a value | `{"byte_order":"big"}` |

Predicates read only Core operands (`imm_fits_signed`, `same_register`) and target settings (`target_has`, `target_is`). All are evaluated as constants; no loops or variables are introduced.

### 4.3 Sequence items

Beyond the v2 instruction and `abi_helper` items, v3 adds:

| Item | Form | Expansion |
| --- | --- | --- |
| Label definition | `{"label": "ok"}` | Places a local label at this position |
| Local branch target | operand `{"kind":"local_label","name":"ok"}` | Refers to a label in the same variant |
| Trap | `{"trap": "div_by_zero"}` | A call to the ABI trap helper with the Core trap kind (Q8) |
| Guard | `{"guard": {"cond":"zero","a":{...}}, "trap":"div_by_zero"}` | Branches to a trap path when the condition holds (expands to a label and a trap) |
| Delay slot | `{"delay":"fill"}` or `{"delay":"nop"}` after a control transfer | `fill` moves the preceding instruction into the slot (Q9); `nop` is the default filler |

- `guard.cond` is limited to `zero`, `nonzero`, `eq`, `ne`, `lt`, `ge`, `ltu`, `geu`.
- Within a variant, local label names are unique. The expander makes them unique across the whole expansion by prefixing the source Core instruction index.

### 4.4 Expansion limits

- The expansion of one Core instruction is at most **32 items** (labels not counted). The loader rejects a table that exceeds this.
- A label reference must stay within the same variant.

### 4.5 Compatibility

- A schema v2 file is read unchanged as v3 (no new keys required). It keeps `schema_version` 2; tables that use new keys declare 3.
- The RISC-V table (C2) remains valid as v2. The loader supplies defaults (no delay slots, little-endian).

### 4.6 ABI-reserved resource (Q12 decision, PRO-25)

- `resources.abi` declares registers reserved by the ABI. The only key in the first version is `memory_limit` (holds the guest `memory_bytes`). The register must be in `reserved`.
- A table refers to it as `{"kind":"abi","name":"memory_limit"}`. The value is known only at run time, so the table does not contain it.
- `memory_base` (PRO-32): a reserved register holding the host address that corresponds to guest address 0. The guest address `ea` is used only for the range checks; just before the access the table adds `ea += memory_base`. The checks stay in guest space, and the access address is in host space. A table that does not declare `memory_base` uses the guest address as the host address (the older form). The ARM64, RISC-V, and PowerPC64 tables are in frame mode and declare `memory_base` (PRO-33).
- Load and store sequence: (1) compute `ea = base + off` (materialize `off` with `li` if it does not fit), (2) `end = ea + w`, (3) branch to a `memory_out_of_range` trap when `end < ea` (wraparound) or `memory_limit < end`, (4) access. The trap happens before any side effect (Core semantics §1.1).
- How the trap reports address and width follows the ABI trap helper rules; the table passes only the trap kind number.

### 4.7 Condition (cond) (PRO-26)

- Core comparison conditions are fixed to six: `eq`, `ne`, `lt`, `ge`, `ltu`, `geu`.
- `target.conditions` declares each condition's spelling on the target (for example ARM64 maps `ltu` to `lo` and `geu` to `hs`). Targets without flags need no declaration.
- A table writes a condition in one of two ways: (1) an opcode template `{"opcode":"b.{cond}","cond":"lt","operands":[...]}`, where the condition is part of the mnemonic, or (2) an operand `{"kind":"cond","name":"lt"}`, for example the condition of `cset`.
- The expander resolves the spelling. The loader rejects a table that uses a condition without `conditions`, or an unknown condition name.

### 4.8 Register shortage on x86-64 (PRO-30)

- Problem: x86-64 has only 16 general-purpose registers. `rsp` is reserved, multiplication and division use `rax` and `rdx`, and variable shifts use `cl`. ABI reservations (`memory_limit` and the frame base) add to this. Core has r1 to r26, so a one-to-one `register_map` cannot translate every Core program.
- Options:
  - A. Declare a partial `register_map`; a program that uses an unmapped Core register fails with an explicit error. This is simple, but x86-64 then cannot handle general Core programs.
  - B (default). Keep the whole Core register file in a frame that the ABI provides (an array of 8-byte slots in memory). Each instruction reads its operands into scratch registers and writes the result back to the frame. The table refers to the frame with `{"kind":"core_slot","index":p}`, where `p` is the Core operand position. From that register number `n`, the expander builds `[frame + 8*(n-1)]`.
  - C. Keep some registers in hardware and the rest in the frame, chosen by usage. This needs a predicate that branches on the register number, which makes the table complex, so it is not adopted for now.
- Decision: B. It keeps the policy that target differences are declared in the table, and the table stays uniform (no per-register branches). The frame base is declared in `resources.abi`, as for the ABI reservations in §4.6.
- Rules:
  - A table uses either register mapping (`core_reg`) or the frame (`core_slot`), never both. The table check rejects a mix.
  - The frame belongs to the ABI. The guest memory bound (`memory_limit`) does not apply to the frame.
  - A slot is 8 bytes. The frame size is the number of Core registers times 8 bytes.
  - The expansion limit (32 items) still applies, including the frame reads and writes.
  - Reverse lifting recognizes frame references as `core_slot`. Any other shape is returned as unsupported.
- x86-64 allocation (`examples/targets/x86-64-sysv-v1.mapping.json`): `rsp` is reserved; `rbp` is the frame base (the address of Core r1; r0 reads use `rbp-8`, and the sink is `rbp-16`); `r15` is memory_limit. Scratch registers are `r10`, `r11`, `rax`, `rdx`, and `rcx` (fixed uses for multiplication, division, and shifts).
- Impact: schema v4 (adds `resources.abi.frame` and the `core_slot` kind). Expander (memory-form operands). Lifter (recognizes frame slots).
- Implementation (schema v4): `resources.abi.frame` (a reserved register name) and the `core_slot` kind are implemented in the loader, expander, and lifter (`tests/test_target_frame.py`). A table that is not version 4 rejects the frame and `core_slot`. A frame-mode table leaves `register_map` empty.
- r0 (Q20, decided as PRO-31): handled by fixed frame slots. An operand that reads r0 uses `frame - 8` (the ABI initializes it to 0 and nothing writes it). An operand that writes r0 uses `frame - 16` (a sink that nothing reads). The role (read or write) comes from the `access` of the Core operand in the instruction definition, which the expander consults.
- The frame base, memory_base, and memory_limit values are received by the ABI adapter's entry stub (PRO-35). The table does not need to know the values.

## 5. Alternatives

| Option | Content | Why not chosen |
| --- | --- | --- |
| A. Add Core instructions | e.g. conditional trap or delay-slot instructions | Target concerns enter Core and the instruction set grows (violates G2) |
| B. Allow arbitrary scripts (expressions, loops) in tables | Maximum flexibility | Cannot be checked; breaks determinism and coverage checks (violates G3) |
| C. Write one expander per target in code | Target-specific Python | Tables are not validated; implementation grows per target (violates G1) |
| **D (proposed). Add finite declarative constructs to tables** | The items and predicates above | The loader can report every violation at once |

## 6. Trade-offs

- Gained: Core stays small; target differences are checked in tables; FPGA and soft cores can use the same mechanism.
- Lost: the schema has more items. The expander becomes an interpreter of finite sequences. Table volume grows with the number of targets.

## 7. Risks

- R1: Trap sequences and guards cannot be proven correct by table checks alone. L4 (execution equivalence) is required; targets without an environment are marked unverified.
- R2: Delay-slot filling (`fill`) can change branch behavior. The default is `nop`; `fill` is checked at L4.
- R3: Feature names may proliferate. Additions go through a design PR.

## 8. Open questions

- Q8 (resolved, PRO-36): ABI form of traps. The table's `assam_trap(id)` is lowered by the ABI adapter to: put the id in the first argument register and jump to the trap helper. The helper leaves the id as the result of the entry stub and ends the run. The table never names that register; it knows only the id.
- Q9: How far delay-slot `fill` is allowed (safety conditions for moving instructions). Leaning toward `nop` only in the first version.
- Q10: Initial feature-name list, derived from the existing RISC-V, ARM64, and x86-64 tables.
- Q11 (resolved, PRO-22): The ABI adapter generates the index-to-address table. The table holds only the lookup sequence. The concrete shape (instruction spelling and address unit) is decided in the jal/jr design.
- Q19 (resolved, PRO-35): The ABI adapter's entry stub receives the frame base, memory_base, and memory_limit values as the first three arguments of the target's C calling convention and moves them into the reserved registers. The adapter also allocates the frame memory (zeroed, including the -8 zero slot and the -16 sink slot).

## 9. Work after approval

1. Reflect the approved PRO-18 and Q8-Q11 decisions in the decision log.
2. Write the schema v3 JSON Schema document (remaining part of C1).
3. Add checks for `byte_order`, `features`, `target_has`, `guard`, `trap`, and `delay` to the loader.
4. Add label uniqueness, the expansion limit, and trap/guard expansion to the expander.
5. Leave the RISC-V table unchanged (superset). Use the new constructs first in new tables (e.g. PowerPC64).
